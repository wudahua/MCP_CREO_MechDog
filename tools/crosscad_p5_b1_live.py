"""P5-B1 live SW 2026 <-> Creo 10 acceptance runner for C1 loft / sweep (MIT).

Strictly serial execution: all SolidWorks native build + reload + precision-9
baseline measurements run in one blocking SW worker batch first; the SW worker
subprocess has exited before any Creo MCP stdio session performs modeling.
Source graphs/IR files are never mutated (SHA-256 verified before/after).
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import crosscad_p3_live_interop as p3  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.client.stdio import StdioServerParameters  # noqa: E402

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph  # noqa: E402
from creo_mechdog.crosscad.baseline import (  # noqa: E402
    DEFAULT_CORE_TOLERANCES,
    extract_creo_measurement,
    extract_sw_baseline,
)
from creo_mechdog.source_provenance import local_provenance  # noqa: E402

MECHDOG_PARTS_DIR = Path(r"C:\Users\Administrator\Downloads\out_IR_小小机器狗\parts")
AYAKXYZ_IR_PATH = MECHDOG_PARTS_DIR / "AyakXYZ.SLDPRT.ir.json"
CORE_REGRESSION_FIXTURES = (
    p3.POS_FIXTURES_DIR / "01_extrude_boss_cut_midplane.json",
    p3.POS_FIXTURES_DIR / "02_revolve_shaft.json",
)
DEFAULT_SW_REPO_V0174 = Path(r"D:\crosscad_p3_runtime\sw_src_0_17_4")
DEFAULT_SW_PYTHON = Path(r"D:\my\MCP_Solidworks_Mechdog\.venv\Scripts\python.exe")
DEFAULT_REPORT_DIR = p3.BRIDGE_ROOT / "reports" / "p5" / "b1"
DEFAULT_WORK_ROOT = Path(r"D:\crosscad_p5_runtime\b1_work")


def _frame(origin: list[float], xdir: list[float], ydir: list[float]) -> dict[str, Any]:
    return {"origin": origin, "xdir": xdir, "ydir": ydir}


def _rect_loop(x0: float, y0: float, x1: float, y1: float) -> list[dict[str, Any]]:
    return [
        {"kind": "line", "x1": x0, "y1": y0, "x2": x1, "y2": y0},
        {"kind": "line", "x1": x1, "y1": y0, "x2": x1, "y2": y1},
        {"kind": "line", "x1": x1, "y1": y1, "x2": x0, "y2": y1},
        {"kind": "line", "x1": x0, "y1": y1, "x2": x0, "y2": y0},
    ]


def _sk(
    nid: str,
    datum: str,
    offset_m: float,
    frame_origin_m: list[float],
    xdir: list[float],
    ydir: list[float],
    profile: list[dict[str, Any]],
) -> dict[str, Any]:
    """Canonical crosscad sketch with explicit datum ref + matching plane frame."""
    return {
        "id": nid,
        "type": "sketch",
        "ref": {"datum": datum, "offset": offset_m, "prefer_plane": True},
        "frame": _frame(frame_origin_m, xdir, ydir),
        "profile": profile,
    }


def build_target_cases() -> list[dict[str, Any]]:
    """Return positive SW->Creo test cases (pure; no filesystem writes)."""
    cases: list[dict[str, Any]] = []

    # 1. Two parallel circular sections -> truncated cone loft.
    cases.append(
        {
            "key": "loft_2sec_cone",
            "category": "loft",
            "target_node_type": "loft",
            "source_path": None,
            "graph": {
                "schema_version": "0.8.0-mechdog-draft",
                "units": "meters",
                "nodes": [
                    _sk(
                        "s1",
                        "front",
                        0.0,
                        [0, 0, 0],
                        [1, 0, 0],
                        [0, 1, 0],
                        [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.024}],
                    ),
                    _sk(
                        "s2",
                        "front",
                        0.04,
                        [0, 0, 0.04],
                        [1, 0, 0],
                        [0, 1, 0],
                        [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.012}],
                    ),
                    {"id": "lf", "type": "loft", "profiles": ["s1", "s2"], "merge_result": True},
                ],
            },
        }
    )

    # 2. Two coaxial circles in descending offset order (2-section straight loft, descending monotonic).
    cases.append(
        {
            "key": "loft_2sec_descending_coaxial",
            "category": "loft",
            "target_node_type": "loft",
            "source_path": None,
            "graph": {
                "schema_version": "0.8.0-mechdog-draft",
                "units": "meters",
                "nodes": [
                    _sk(
                        "s1",
                        "front",
                        0.04,
                        [0, 0, 0.04],
                        [1, 0, 0],
                        [0, 1, 0],
                        [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.022}],
                    ),
                    _sk(
                        "s2",
                        "front",
                        0.0,
                        [0, 0, 0],
                        [1, 0, 0],
                        [0, 1, 0],
                        [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.03}],
                    ),
                    {
                        "id": "lf",
                        "type": "loft",
                        "profiles": ["s1", "s2"],
                        "interpolation": "straight",
                    },
                ],
            },
        }
    )

    # 3. Circular profile along L + fillet arc planar path in XY plane (start tangent +X).
    cases.append(
        {
            "key": "sweep_circle_elbow",
            "category": "sweep",
            "target_node_type": "sweep",
            "source_path": None,
            "graph": {
                "schema_version": "0.8.0-mechdog-draft",
                "units": "meters",
                "nodes": [
                    _sk(
                        "path",
                        "front",
                        0.0,
                        [0, 0, 0],
                        [1, 0, 0],
                        [0, 1, 0],
                        [
                            {"kind": "line", "x1": 0, "y1": 0, "x2": 0.05, "y2": 0},
                            {
                                "kind": "arc",
                                "x1": 0.05,
                                "y1": 0,
                                "x2": 0.06,
                                "y2": 0.01,
                                "cx": 0.05,
                                "cy": 0.01,
                                "dir": 1,
                            },
                            {"kind": "line", "x1": 0.06, "y1": 0.01, "x2": 0.06, "y2": 0.045},
                        ],
                    ),
                    _sk(
                        "ps",
                        "right",
                        0.0,
                        [0, 0, 0],
                        [0, 0, -1],
                        [0, 1, 0],
                        [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.01}],
                    ),
                    {
                        "id": "sw",
                        "type": "sweep",
                        "sketch": "ps",
                        "path": "path",
                        "merge_result": True,
                    },
                ],
            },
        }
    )

    # 4. Rectangular bar along simple planar L path in XY plane (start tangent +X).
    cases.append(
        {
            "key": "sweep_rect_l_bar",
            "category": "sweep",
            "target_node_type": "sweep",
            "source_path": None,
            "graph": {
                "schema_version": "0.8.0-mechdog-draft",
                "units": "meters",
                "nodes": [
                    _sk(
                        "path",
                        "front",
                        0.0,
                        [0, 0, 0],
                        [1, 0, 0],
                        [0, 1, 0],
                        [
                            {"kind": "line", "x1": 0, "y1": 0, "x2": 0.06, "y2": 0},
                            {"kind": "line", "x1": 0.06, "y1": 0, "x2": 0.06, "y2": 0.04},
                        ],
                    ),
                    _sk(
                        "ps",
                        "right",
                        0.0,
                        [0, 0, 0],
                        [0, 0, -1],
                        [0, 1, 0],
                        _rect_loop(-0.006, -0.004, 0.006, 0.004),
                    ),
                    {"id": "sw", "type": "sweep", "sketch": "ps", "path": "path"},
                ],
            },
        }
    )

    # 5. Native circular_diameter sweep (no profile sketch node) along straight path.
    cases.append(
        {
            "key": "sweep_circular_diameter_pin",
            "category": "sweep",
            "target_node_type": "sweep",
            "source_path": None,
            "graph": {
                "schema_version": "0.8.0-mechdog-draft",
                "units": "meters",
                "nodes": [
                    _sk(
                        "path",
                        "front",
                        0.0,
                        [0, 0, 0],
                        [1, 0, 0],
                        [0, 1, 0],
                        [{"kind": "line", "x1": 0, "y1": 0, "x2": 0.05, "y2": 0}],
                    ),
                    {"id": "sw", "type": "sweep", "circular_diameter": 0.008, "path": "path"},
                ],
            },
        }
    )

    # 6. Swept cut groove into an extruded block (mode=cut; groove center 2 mm below top surface).
    cases.append(
        {
            "key": "sweep_cut_groove_block",
            "category": "sweep",
            "target_node_type": "sweep",
            "source_path": None,
            "graph": {
                "schema_version": "0.8.0-mechdog-draft",
                "units": "meters",
                "nodes": [
                    _sk(
                        "bs",
                        "front",
                        0.0,
                        [0, 0, 0],
                        [1, 0, 0],
                        [0, 1, 0],
                        _rect_loop(-0.03, -0.02, 0.03, 0.02),
                    ),
                    {
                        "id": "be",
                        "type": "extrude",
                        "sketch": "bs",
                        "operation": "boss",
                        "end": "blind",
                        "depth": 0.02,
                        "reversed": False,
                    },
                    _sk(
                        "path",
                        "front",
                        0.018,
                        [0, 0, 0.018],
                        [1, 0, 0],
                        [0, 1, 0],
                        [{"kind": "line", "x1": -0.015, "y1": 0, "x2": 0.015, "y2": 0}],
                    ),
                    _sk(
                        "ps",
                        "right",
                        -0.015,
                        [-0.015, 0, 0.018],
                        [0, 0, -1],
                        [0, 1, 0],
                        [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.006}],
                    ),
                    {
                        "id": "sw",
                        "type": "sweep",
                        "sketch": "ps",
                        "path": "path",
                        "operation": "cut",
                    },
                ],
            },
        }
    )

    # 7-8. P3 Core regression sanity fixtures (Core pass rate must not regress).
    for fp in CORE_REGRESSION_FIXTURES:
        raw = json.loads(fp.read_text(encoding="utf-8-sig"))
        graph = p3.extract_mechdog_graph(raw)
        cases.append(
            {
                "key": f"core_reg_{fp.stem}",
                "category": "core_regression",
                "target_node_type": None,
                "source_path": str(fp),
                "graph": graph,
            }
        )
    return cases


def build_negative_gap_cases() -> list[dict[str, Any]]:
    """Offline and live fail-closed GAP checks for unsupported loft/sweep options."""
    loft_guide = build_target_cases()[0]["graph"]
    loft_guide = copy.deepcopy(loft_guide)
    loft_guide["nodes"][-1]["guide_curves"] = ["s1"]

    sweep_twist = copy.deepcopy(build_target_cases()[3]["graph"])
    sweep_twist["nodes"][-1]["twist_angle"] = 1.5707963

    loft_cut = copy.deepcopy(build_target_cases()[1]["graph"])
    loft_cut["nodes"][-1]["operation"] = "cut"

    loft_three = copy.deepcopy(build_target_cases()[1]["graph"])
    loft_three["nodes"].insert(
        -1,
        _sk(
            "s3",
            "front",
            0.08,
            [0.01, 0, 0.08],
            [1, 0, 0],
            [0, 1, 0],
            [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.012}],
        ),
    )
    loft_three["nodes"][-1]["profiles"] = ["s1", "s2", "s3"]
    loft_three["nodes"][-1]["interpolation"] = "straight"

    return [
        {
            "key": "neg_loft_guide_curves",
            "graph": loft_guide,
            "expected_code": "GAP_EXT_PRECONDITION_FAILED",
        },
        {
            "key": "neg_sweep_twist_angle",
            "graph": sweep_twist,
            "expected_code": "GAP_EXT_PRECONDITION_FAILED",
        },
        {
            "key": "neg_loft_cut_operation",
            "graph": loft_cut,
            "expected_code": "GAP_EXT_PRECONDITION_FAILED",
        },
        {
            "key": "neg_loft_three_section_straight",
            "graph": loft_three,
            "expected_code": "GAP_EXT_PRECONDITION_FAILED",
        },
        {
            "key": "neg_ayakxyz_real_eccentric_loft",
            "graph": p3.extract_mechdog_graph(
                json.loads(AYAKXYZ_IR_PATH.read_text(encoding="utf-8-sig"))
            ),
            "expected_code": "GAP_EXT_PRECONDITION_FAILED",
            "source_path": str(AYAKXYZ_IR_PATH),
        },
    ]


def find_receipt_blocks(obj: Any, key: str, limit: int = 8) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    stack = [obj]
    while stack and len(found) < limit:
        cur = stack.pop(0)
        if isinstance(cur, dict):
            if isinstance(cur.get(key), dict):
                found.append(cur[key])
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return found


def _sha256_file(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _select_creo_input_ir(
    sw_it: dict[str, Any], input_graph: dict[str, Any]
) -> tuple[dict[str, Any], str, str | None]:
    """Prefer SW native re-exported graph when it compiles offline; otherwise input graph."""
    export_ir = sw_it.get("export_ir")
    label = (
        "sw_save_analysis_reexported_graph"
        if sw_it.get("ir_source_kind") == "save_analysis_artifact_ir"
        else "input_profile_graph"
    )
    if isinstance(export_ir, dict) and export_ir.get("nodes"):
        try:
            compile_sw_graph(export_ir)
            return copy.deepcopy(export_ir), label, None
        except CrossCADCompilationError as exc:
            return (
                copy.deepcopy(input_graph),
                "input_profile_graph_fallback",
                f"sw export_ir failed offline C1 compile ({exc.code}, {len(exc.gaps)} gaps): "
                + "; ".join(f"{g.get('node_type')}:{g.get('code')}" for g in exc.gaps[:4]),
            )
    return (
        copy.deepcopy(input_graph),
        "input_profile_graph_fallback",
        "sw export_ir missing or empty",
    )


async def run_live(
    *,
    report_dir: Path = DEFAULT_REPORT_DIR,
    work_root: Path = DEFAULT_WORK_ROOT,
    sw_python: Path = DEFAULT_SW_PYTHON,
    sw_repo: Path = DEFAULT_SW_REPO_V0174,
    sw_exe: Path | None = p3.DEFAULT_SW_EXE,
    only_keys: set[str] | None = None,
) -> dict[str, Any]:
    t_all = time.monotonic()
    report_dir.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)
    input_dir = work_root / "input_graphs"
    input_dir.mkdir(parents=True, exist_ok=True)

    cases = build_target_cases()
    neg_cases = build_negative_gap_cases()
    if only_keys:
        cases = [c for c in cases if c["key"] in only_keys]
        neg_cases = [c for c in neg_cases if c["key"] in only_keys]

    prov = local_provenance(REPO_ROOT)
    tolerances = DEFAULT_CORE_TOLERANCES.to_dict()

    source_files: list[Path] = [
        Path(p)
        for p in ([c.get("source_path") for c in cases] + [n.get("source_path") for n in neg_cases])
        if p
    ]
    source_sha_before = {str(p): _sha256_file(p) for p in source_files}

    # Offline compilation gate before touching any CAD software.
    offline_precheck: dict[str, Any] = {}
    for c in cases:
        comp = compile_sw_graph(c["graph"])
        target_ops = [
            op
            for op in comp.operations
            if c["target_node_type"] and op["op"] == c["target_node_type"]
        ]
        offline_precheck[c["key"]] = {
            "compiled": True,
            "operation_count": len(comp.operations),
            "target_op_count": len(target_ops),
        }
        if c["target_node_type"] and not target_ops:
            raise RuntimeError(
                f"{c['key']}: expected plan op {c['target_node_type']} was not emitted"
            )

    neg_offline: dict[str, Any] = {}
    for nc in neg_cases:
        try:
            compile_sw_graph(nc["graph"])
        except CrossCADCompilationError as exc:
            neg_offline[nc["key"]] = {
                "rejected_offline": True,
                "error_code": exc.code,
                "native_called": bool(exc.payload.get("native_called")),
                "gap_codes": sorted({str(g.get("code")) for g in exc.gaps}),
                "expected_gap_seen": nc["expected_code"] in {str(g.get("code")) for g in exc.gaps},
            }
        else:
            raise RuntimeError(f"{nc['key']}: negative case unexpectedly compiled offline")

    # Write standalone graph files for SW worker (never touch original source paths).
    graph_files: dict[str, Path] = {}
    input_file_sha_before: dict[str, str] = {}
    for c in cases:
        fp = input_dir / f"{c['key']}.graph.json"
        fp.write_text(json.dumps(c["graph"], ensure_ascii=False, indent=2), encoding="utf-8")
        graph_files[c["key"]] = fp
        input_file_sha_before[str(fp)] = _sha256_file(fp)

    # PHASE 1: SolidWorks strictly serial native build + reload + precision-9 measurement.
    sw_work_dir = work_root / "sw_phase"
    sw_out_dir = sw_work_dir / "sources"
    sw_out_dir.mkdir(parents=True, exist_ok=True)
    sw_items_cmd = [
        {
            "key": c["key"],
            "part_key": c["key"],
            "source_name": f"{c['key']}.SLDPRT",
            "graph_path": str(graph_files[c["key"]]),
            "saved_sldprt_path": str(sw_out_dir / f"{c['key']}.SLDPRT"),
            "sketch_mode": "frozen",
        }
        for c in cases
    ]
    t_sw0 = time.monotonic()
    sw_out, sw_ready = p3._ensure_sw_ready_in_batch(
        sw_python,
        sw_repo,
        sw_exe,
        [
            {
                "action": "build_and_export_sources",
                "package_dir": str(sw_work_dir / "packages"),
                "sketch_mode": "frozen",
                "items": sw_items_cmd,
            }
        ],
        work_root=sw_work_dir,
        report_dir=report_dir,
        timeout_s=3600.0,
        tag="p5_b1_sw_sources",
    )
    sw_phase_elapsed_s = round(time.monotonic() - t_sw0, 3)
    sw_cmd_res = (sw_out.get("command_results") or [{}])[0] or {}
    sw_by_key = {
        str(r.get("key")): r for r in (sw_cmd_res.get("items") or []) if isinstance(r, dict)
    }

    sw_phase_summary = {
        "ready_status": (sw_ready or {}).get("status"),
        "sw_version": (sw_ready or {}).get("sw_version") or sw_out.get("sw_version"),
        "elapsed_s": sw_phase_elapsed_s,
        "items_total": len(cases),
        "items_ok": sum(1 for c in cases if (sw_by_key.get(c["key"]) or {}).get("status") == "ok"),
        "ir_source_kind_counts": {},
    }
    for c in cases:
        kind = str((sw_by_key.get(c["key"]) or {}).get("ir_source_kind"))
        sw_phase_summary["ir_source_kind_counts"][kind] = (
            sw_phase_summary["ir_source_kind_counts"].get(kind, 0) + 1
        )

    # PHASE 2: Creo strictly serial (SW worker subprocess has already exited above).
    creo_env = dict(os.environ)
    creo_env["PYTHONDONTWRITEBYTECODE"] = "1"
    creo_env["PYTHONPATH"] = (
        str(REPO_ROOT / "src") + os.pathsep + str(creo_env.get("PYTHONPATH") or "")
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=["-u", "server.py"],
        cwd=str(REPO_ROOT),
        env=creo_env,
    )

    records: list[dict[str, Any]] = []
    neg_live: list[dict[str, Any]] = []
    server_info: dict[str, Any] = {}
    runtime_capability: dict[str, Any] = {}
    callback_status: dict[str, Any] = {}

    async with Client(params) as raw_client:
        client = p3._CreoClientAdapter(raw_client)
        await p3._wait_creo_ready(client, timeout_s=300.0)
        _e_si, server_info = await client.call_tool("creo_server_info", {})
        _e_rt, runtime_capability = await client.call_tool(
            "creo_capabilities", {"detail": "full", "section": "runtime"}
        )
        _e_cb, callback_status = await client.call_tool("creo_callback_status", {})

        for c in cases:
            t_case = time.monotonic()
            sw_it = sw_by_key.get(c["key"]) or {}
            rec: dict[str, Any] = {
                "key": c["key"],
                "category": c["category"],
                "target_node_type": c["target_node_type"],
                "source_path": c.get("source_path"),
                "source_sha256_unchanged": (
                    _sha256_file(Path(c["source_path"])) == source_sha_before.get(c["source_path"])
                    if c.get("source_path")
                    else True
                ),
                "input_graph_file_sha256_unchanged": (
                    _sha256_file(graph_files[c["key"]])
                    == input_file_sha_before[str(graph_files[c["key"]])]
                ),
                "sw_status": sw_it.get("status"),
                "sw_error": sw_it.get("error"),
                "sw_native_executed": bool(sw_it.get("native_executed")),
                "sw_saved_reloaded": bool(sw_it.get("saved_reloaded")),
                "sw_version": sw_it.get("sw_version"),
                "ir_source_kind": sw_it.get("ir_source_kind"),
                "verdict": "failed",
                "native_executed": False,
                "saved_reloaded": False,
                "saved_file_reloaded_and_verified": False,
            }
            analysis_doc = sw_it.get("analysis_doc")
            if sw_it.get("status") != "ok" or not isinstance(analysis_doc, dict):
                rec["error"] = (
                    f"SW source build/measure failed: {sw_it.get('error') or sw_it.get('status')}"
                )
                rec["elapsed_s"] = round(time.monotonic() - t_case, 3)
                records.append(rec)
                continue

            try:
                sw_gb = extract_sw_baseline(analysis_doc)
            except Exception as ex:
                rec["error"] = f"extract_sw_baseline failed: {type(ex).__name__}: {ex}"
                rec["elapsed_s"] = round(time.monotonic() - t_case, 3)
                records.append(rec)
                continue

            creo_ir, ir_choice, fallback_reason = _select_creo_input_ir(sw_it, c["graph"])
            rec["creo_input_ir_choice"] = ir_choice
            rec["creo_input_fallback_reason"] = fallback_reason

            bres = await p3._build_creo_from_ir(client, ir_dict=creo_ir, timeout_s=420.0)
            rec["native_executed"] = bool(bres.get("native_executed"))
            rec["saved_reloaded"] = bool(bres.get("saved_reloaded"))
            rec["saved_file_reloaded_and_verified"] = bool(
                bres.get("saved_file_reloaded_and_verified")
            )
            rec["creo_model_id"] = bres.get("model_id")
            rec["creo_job_id"] = bres.get("job_id")
            rec["creo_build_elapsed_s"] = bres.get("elapsed_s")
            if not bres["status_ok"]:
                rec["error"] = str(bres.get("error"))[:1200]
            gap_blocks = find_receipt_blocks(bres.get("job_full"), "sweep_geometry")
            if gap_blocks:
                rec["sweep_geometry_receipt_count"] = len(gap_blocks)

            creo_gb = None
            if bres.get("status_ok") and bres.get("model_id"):
                try:
                    mp, insp = await p3._measure_creo_part(client, bres["model_id"])
                    creo_gb = extract_creo_measurement(mp, insp)
                except Exception as ex:
                    rec["creo_measurement_error"] = f"{type(ex).__name__}: {ex}"

            comp_res = p3._compare_sw_gb_to_creo_gb(
                sw_gb,
                creo_gb,
                native_executed=bool(bres["native_executed"]),
                saved_reloaded=bool(bres["saved_reloaded"]),
                has_approximated=bool(getattr(sw_gb, "has_approximated_nodes", False)),
                omitted=list(getattr(sw_gb, "omitted_features", None) or []),
                gap_blocked=False if bres["status_ok"] else bool(rec.get("error")),
            )
            rec["verdict"] = comp_res.get("verdict")
            rec["reason_code"] = comp_res.get("reason_code")
            rec["comparison"] = comp_res
            rec["geometry_equivalent_or_better"] = rec["verdict"] in p3.GEOMETRY_EQUIVALENT_VERDICTS
            rec["elapsed_s"] = round(time.monotonic() - t_case, 3)
            records.append(rec)

        # Live fail-closed GAP checks on real Creo MCP server.
        for nc in neg_cases:
            t_neg = time.monotonic()
            is_err, payload = await client.call_tool(
                "creo_execute_ir",
                {
                    "ir": nc["graph"],
                    "verify_mode": "final_reload",
                    "wait_seconds": 5,
                    "replace_if_exists": True,
                },
            )
            native_flag = payload.get("native_called")
            if native_flag is None and isinstance(payload.get("result"), dict):
                native_flag = payload["result"].get("native_called")
            err_code = payload.get("error_code") or payload.get("code")
            gaps_list = payload.get("gaps") or []
            neg_live.append(
                {
                    "key": nc["key"],
                    "expected_gap_code": nc["expected_code"],
                    "is_error": bool(is_err),
                    "status": payload.get("status"),
                    "error_code": err_code,
                    "native_called": native_flag,
                    "model_id_created": payload.get("model_id"),
                    "gap_codes": [g.get("code") for g in gaps_list if isinstance(g, dict)],
                    "fail_closed_live_verified": bool(
                        is_err
                        and native_flag is not True
                        and not payload.get("model_id")
                        and (
                            err_code == "CROSSCAD_GAP_REJECTED"
                            or payload.get("status") == "rejected"
                        )
                    ),
                    "elapsed_s": round(time.monotonic() - t_neg, 3),
                    "payload_excerpt": {
                        k: payload.get(k)
                        for k in ("error_code", "message", "status")
                        if k in payload
                    },
                }
            )

    (report_dir / "p5_b1_live_checkpoint.json").write_text(
        json.dumps(
            {
                "records": records,
                "negative_live": neg_live,
                "creo_runtime_capability": runtime_capability,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    source_files_unchanged = all(
        _sha256_file(Path(p)) == sha for p, sha in source_sha_before.items() if Path(p).is_file()
    )
    input_files_unchanged = all(
        _sha256_file(Path(p)) == sha for p, sha in input_file_sha_before.items()
    )

    def _stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(rows)
        ge = sum(1 for r in rows if r.get("geometry_equivalent_or_better"))
        return {
            "total": total,
            "geometry_equivalent_or_better": ge,
            "pass_rate": round(ge / total, 6) if total else None,
            "native_executed_true": sum(1 for r in rows if r.get("native_executed")),
            "saved_reloaded_true": sum(1 for r in rows if r.get("saved_reloaded")),
            "saved_file_reloaded_and_verified_true": sum(
                1 for r in rows if r.get("saved_file_reloaded_and_verified")
            ),
        }

    target_rows = [r for r in records if r["category"] in ("loft", "sweep")]
    summary = {
        "overall": _stats(records),
        "target_loft_sweep_cases": _stats(target_rows),
        "by_category": {
            cat: _stats([r for r in records if r["category"] == cat])
            for cat in ("loft", "sweep", "core_regression")
        },
        "negative_live_fail_closed_passed": sum(
            1 for n in neg_live if n["fail_closed_live_verified"]
        ),
        "negative_live_total": len(neg_live),
        "source_files_sha256_unchanged": source_files_unchanged,
        "written_input_graphs_sha256_unchanged": input_files_unchanged,
        "all_positive_native_executed": all(r["native_executed"] for r in records)
        if records
        else False,
        "all_positive_saved_reloaded": all(r["saved_reloaded"] for r in records)
        if records
        else False,
    }

    report = {
        "batch": "P5-B1",
        "work_items": ["FEAT-229", "FEAT-230"],
        "profile_vocab_count": 32,
        "c1_compiled_node_count": 20,
        "created_at_utc": __import__("datetime")
        .datetime.now(__import__("datetime").UTC)
        .isoformat(),
        "provenance": prov,
        "worktree_root": str(REPO_ROOT),
        "python_executable": sys.executable,
        "sw_repo_source": str(sw_repo),
        "sw_python": str(sw_python),
        "sw_exe": str(sw_exe) if sw_exe else None,
        "tolerances": tolerances,
        "frozen_tolerances_unchanged_from_p3": tolerances == p3._active_tolerances_dict(),
        "creo_server_info": server_info,
        "creo_runtime_capability": runtime_capability,
        "creo_callback_status": callback_status,
        "sw_phase_summary": sw_phase_summary,
        "offline_precheck": offline_precheck,
        "offline_negative_checks": neg_offline,
        "summary": summary,
        "cases": records,
        "negative_live_checks": neg_live,
        "elapsed_s": round(time.monotonic() - t_all, 3),
    }

    # Strip bulky embedded job_full after evidence metrics extracted? Keep job_full on disk evidence
    # for traceability (saved in reports/p5/b1 only, never in git repo).
    out_path = report_dir / "p5_b1_live_report.json"
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    exit_ok = bool(
        source_files_unchanged
        and input_files_unchanged
        and summary["all_positive_native_executed"]
        and summary["all_positive_saved_reloaded"]
        and summary["overall"]["pass_rate"] == 1.0
        and summary["negative_live_fail_closed_passed"] == summary["negative_live_total"]
        and len(neg_live) > 0
    )
    report["exit_ok"] = exit_ok
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(
        json.dumps(
            {"report": str(out_path), "exit_ok": exit_ok, "summary": summary},
            ensure_ascii=False,
            indent=2,
        )
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    parser.add_argument("--work-root", type=Path, default=DEFAULT_WORK_ROOT)
    parser.add_argument("--only-key", action="append", default=None)
    args = parser.parse_args(argv)
    only_keys = set(args.only_key) if args.only_key else None
    rep = asyncio.run(
        run_live(
            report_dir=args.report_dir.resolve(),
            work_root=args.work_root.resolve(),
            only_keys=only_keys,
        )
    )
    return 0 if rep.get("exit_ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
