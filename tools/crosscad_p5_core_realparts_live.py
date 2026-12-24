"""P5 Core real-part hardening re-run: all 21 MechDog IR parts, strictly serial.

Phase 0 (offline): offline C1 classification for every part (PASS / GAP with codes).
Phase 1 (SolidWorks 2026): native build + reload + precision-9 baseline for C1-PASS parts and SW index resolution.
Phase 2 (Creo 10): native IR build + save/reload + measurement, then strict comparison.

The SW worker subprocess exits before any Creo modeling starts. Dataset IR files are
never mutated (SHA-256 verified before/after).
"""

from __future__ import annotations

import argparse
import asyncio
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
    CALIBRATION_METADATA,
    DEFAULT_CORE_TOLERANCES,
    extract_creo_measurement,
    extract_sw_baseline,
)
from creo_mechdog.source_provenance import local_provenance  # noqa: E402

MECHDOG_PARTS_DIR = p3.MECHDOG_PARTS_DIR
DEFAULT_SW_REPO_V0174 = Path(r"D:\crosscad_p3_runtime\sw_src_0_17_4")
DEFAULT_SW_PYTHON = Path(r"D:\my\MCP_Solidworks_Mechdog\.venv\Scripts\python.exe")
DEFAULT_REPORT_DIR = p3.BRIDGE_ROOT / "reports" / "p5" / "core_realparts"
DEFAULT_WORK_ROOT = Path(r"D:\crosscad_p5_runtime\core_realparts_work")


def _sha256_file(path: Path) -> str:
    return p3._sha256_file(path)


def _ascii_key(name: str) -> str:
    """ASCII-safe case key (SW packaging failed when the key carried Turkish characters)."""
    import re
    import unicodedata

    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^0-9a-zA-Z]+", "_", folded).strip("_").lower()
    return slug or "part"


def build_part_cases() -> list[dict[str, Any]]:
    """Every dataset part with its offline C1 classification (no CAD calls)."""
    cases: list[dict[str, Any]] = []
    used_keys: set[str] = set()
    for fp in sorted(MECHDOG_PARTS_DIR.glob("*.ir.json")):
        raw = json.loads(fp.read_text(encoding="utf-8-sig"))
        graph = p3.extract_mechdog_graph(raw)
        if not isinstance(graph, dict) or not graph.get("nodes"):
            continue
        base_key = _ascii_key(fp.name.replace(".SLDPRT.ir.json", ""))
        key = base_key
        suffix = 1
        while key in used_keys:
            suffix += 1
            key = f"{base_key}_{suffix}"
        used_keys.add(key)
        case: dict[str, Any] = {
            "key": key,
            "part_name": fp.name.replace(".SLDPRT.ir.json", ""),
            "source_path": str(fp),
            "graph": graph,
            "node_types": [n.get("type") for n in graph["nodes"] if isinstance(n, dict)],
            "c1_status": "PASS",
            "gap_details": [],
        }
        try:
            compiled = compile_sw_graph(graph)
            case["operation_count"] = len(compiled.operations)
        except CrossCADCompilationError as exc:
            case["c1_status"] = "GAP"
            case["gap_details"] = [
                {
                    "node_id": g.get("node_id"),
                    "node_type": g.get("node_type"),
                    "code": g.get("code"),
                    "message": str(g.get("message") or "")[:400],
                }
                for g in exc.gaps
            ] or [
                {
                    "node_id": exc.payload.get("node_id"),
                    "node_type": None,
                    "code": exc.code,
                    "message": str(exc.payload.get("message") or "")[:400],
                    "validation_errors": [
                        {
                            "code": e.get("code"),
                            "path": e.get("path"),
                            "message": str(e.get("message"))[:240],
                        }
                        for e in (exc.payload.get("errors") or [])
                    ],
                }
            ]
        cases.append(case)
    return cases


def _select_creo_input_ir(
    sw_it: dict[str, Any], input_graph: dict[str, Any]
) -> tuple[dict[str, Any], str, str | None]:
    export_ir = sw_it.get("export_ir")
    label = (
        "sw_save_analysis_reexported_graph"
        if sw_it.get("ir_source_kind") == "save_analysis_artifact_ir"
        else "input_profile_graph"
    )
    if isinstance(export_ir, dict) and export_ir.get("nodes"):
        try:
            compile_sw_graph(export_ir)
            return export_ir, label, None
        except CrossCADCompilationError as exc:
            return (
                input_graph,
                "input_profile_graph_fallback",
                f"{exc.code}: {len(exc.gaps)} gap(s)",
            )
    return input_graph, "input_profile_graph_fallback", "SW export_ir missing"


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

    all_cases = build_part_cases()
    if only_keys:
        all_cases = [c for c in all_cases if c["key"] in only_keys]
    original_pass = sum(c["c1_status"] == "PASS" for c in all_cases)
    # SW owns its region enumeration. Only SW may turn those indices into geometry.
    sw_cases = [
        c
        for c in all_cases
        if c["c1_status"] == "PASS"
        or (c["gap_details"] and all("region_indices" in g["message"] for g in c["gap_details"]))
    ]

    source_sha_before = {c["source_path"]: _sha256_file(Path(c["source_path"])) for c in all_cases}

    # PHASE 1: SolidWorks native build of C1-PASS real parts (strictly before any Creo call).
    sw_work_dir = work_root / "sw_phase"
    sw_out_dir = sw_work_dir / "sources"
    sw_out_dir.mkdir(parents=True, exist_ok=True)
    sw_items = [
        {
            "key": c["key"],
            "part_key": c["key"],
            "ir_json_path": c["source_path"],
            "saved_sldprt_path": str(sw_out_dir / f"{c['key']}.SLDPRT"),
            "sketch_mode": "frozen",
        }
        for c in sw_cases
    ]
    t_sw0 = time.monotonic()
    sw_out, sw_ready = p3._ensure_sw_ready_in_batch(
        sw_python,
        sw_repo,
        sw_exe,
        [
            {
                "action": "analyze_real_ir_part",
                "package_dir": str(sw_work_dir / "packages"),
                "sketch_mode": "frozen",
                "items": sw_items,
            }
        ],
        work_root=sw_work_dir,
        report_dir=report_dir,
        timeout_s=7200.0,
        tag="p5_core_realparts_sw",
    )
    sw_elapsed_s = round(time.monotonic() - t_sw0, 3)
    sw_cmd_res = (sw_out.get("command_results") or [{}])[0] or {}
    sw_by_key = {
        str(r.get("key")): r for r in (sw_cmd_res.get("items") or []) if isinstance(r, dict)
    }

    # PHASE 2: Creo strictly serial (SW worker subprocess already exited).
    gate_cases = []
    for case in sw_cases:
        if case["c1_status"] == "PASS":
            gate_cases.append(case)
            continue
        item = sw_by_key.get(case["key"], {})
        graph = item.get("export_ir") or {}
        case["source_gap_details"] = case["gap_details"]
        indexed = [n for n in case["graph"]["nodes"] if n.get("region_indices") is not None]
        exported = {n["id"]: n for n in graph.get("nodes", [])}
        if (
            item.get("status") != "ok"
            or item.get("ir_source_kind") != "save_analysis_artifact_ir"
            or not indexed
            or any(
                not exported.get(n["id"], {}).get("region_anchors")
                or exported[n["id"]].get("type") != "extrude"
                or exported[n["id"]].get("sketch") != n.get("sketch")
                or len(exported[n["id"]]["region_anchors"]) != len(n["region_indices"])
                or exported[n["id"]].get("operation") != n.get("operation")
                for n in indexed
            )
        ):
            case["reexport_error"] = item.get("error") or "Missing SW region anchors"
            continue
        try:
            compile_sw_graph(graph)
        except CrossCADCompilationError as exc:
            case["reexport_error"] = exc.gaps or exc.code
            continue
        case.update(c1_status="PASS", gap_details=[], resolved_by_sw_reexport=True)
        gate_cases.append(case)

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
    runtime_capability: dict[str, Any] = {}
    callback_status: dict[str, Any] = {}

    async with Client(params) as raw_client:
        client = p3._CreoClientAdapter(raw_client)
        await p3._wait_creo_ready(client, timeout_s=300.0)
        _e_rt, runtime_capability = await client.call_tool(
            "creo_capabilities", {"detail": "full", "section": "runtime"}
        )
        _e_cb, callback_status = await client.call_tool("creo_callback_status", {})

        for c in gate_cases:
            t_case = time.monotonic()
            sw_it = sw_by_key.get(c["key"]) or {}
            rec: dict[str, Any] = {
                "key": c["key"],
                "part_name": c["part_name"],
                "category": "real_part_core",
                "node_types": c["node_types"],
                "source_path": c["source_path"],
                "source_sha256_unchanged": True,
                "sw_status": sw_it.get("status"),
                "sw_error": str(sw_it.get("error"))[:900] if sw_it.get("error") else None,
                "sw_native_executed": bool(sw_it.get("native_executed")),
                "sw_saved_reloaded": bool(sw_it.get("saved_reloaded")),
                "ir_source_kind": sw_it.get("ir_source_kind"),
                "explicit_boss_defaults": sw_it.get("explicit_boss_defaults", []),
                "native_depths": sw_it.get("native_depths", []),
                "depth_readback_error": sw_it.get("depth_readback_error"),
                "verdict": "failed",
                "native_executed": False,
                "saved_reloaded": False,
                "saved_file_reloaded_and_verified": False,
            }
            if (
                sw_it.get("status") != "ok"
                or not isinstance(sw_it.get("analysis_doc"), dict)
                or sw_it.get("native_executed") is not True
                or sw_it.get("saved_reloaded") is not True
                or sw_it.get("sldprt_unchanged_by_save_analysis") is not True
            ):
                rec["error"] = (
                    f"SW build/measure failed: {sw_it.get('error') or sw_it.get('status')}"
                )
                rec["failure_stage"] = "solidworks"
                rec["elapsed_s"] = round(time.monotonic() - t_case, 3)
                records.append(rec)
                continue

            try:
                sw_gb = extract_sw_baseline(sw_it["analysis_doc"])
            except Exception as ex:  # noqa: BLE001
                rec["error"] = f"extract_sw_baseline failed: {type(ex).__name__}: {ex}"
                rec["failure_stage"] = "solidworks_baseline"
                rec["elapsed_s"] = round(time.monotonic() - t_case, 3)
                records.append(rec)
                continue

            creo_ir, ir_choice, fallback_reason = _select_creo_input_ir(sw_it, c["graph"])
            rec["creo_input_ir_choice"] = ir_choice
            rec["creo_input_fallback_reason"] = fallback_reason

            bres = await p3._build_creo_from_ir(client, ir_dict=creo_ir, timeout_s=600.0)
            rec["native_executed"] = bool(bres.get("native_executed"))
            rec["saved_reloaded"] = bool(bres.get("saved_reloaded"))
            rec["saved_file_reloaded_and_verified"] = bool(
                bres.get("saved_file_reloaded_and_verified")
            )
            rec["creo_model_id"] = bres.get("model_id")
            rec["creo_job_id"] = bres.get("job_id")
            rec["creo_build_elapsed_s"] = bres.get("elapsed_s")
            if not bres.get("status_ok"):
                rec["error"] = str(bres.get("error"))[:1200]
                rec["failure_stage"] = "creo_native"
                job = bres.get("job") or {}
                rec["creo_failure_evidence"] = {
                    k: job.get(k)
                    for k in ("status", "error", "failed_operation", "failed_label", "message")
                    if isinstance(job, dict) and k in job
                }

            creo_gb = None
            if bres.get("status_ok") and bres.get("model_id"):
                try:
                    mp, insp = await p3._measure_creo_part(client, bres["model_id"])
                    creo_gb = extract_creo_measurement(mp, insp)
                except Exception as ex:  # noqa: BLE001
                    rec["creo_measurement_error"] = f"{type(ex).__name__}: {ex}"

            comp_res = p3._compare_sw_gb_to_creo_gb(
                sw_gb,
                creo_gb,
                native_executed=bool(bres["native_executed"]),
                saved_reloaded=bool(
                    bres["saved_reloaded"] and rec["saved_file_reloaded_and_verified"]
                ),
                has_approximated=bool(getattr(sw_gb, "has_approximated_nodes", False)),
                omitted=list(getattr(sw_gb, "omitted_features", None) or []),
                gap_blocked=False,
            )
            rec["verdict"] = comp_res.get("verdict")
            rec["reason_code"] = comp_res.get("reason_code")
            rec["comparison"] = comp_res
            rec["geometry_equivalent_or_better"] = rec["verdict"] in p3.GEOMETRY_EQUIVALENT_VERDICTS
            rec["elapsed_s"] = round(time.monotonic() - t_case, 3)
            records.append(rec)

    source_unchanged = all(_sha256_file(Path(p)) == sha for p, sha in source_sha_before.items())

    for rec in records:
        path = rec["source_path"]
        rec["source_sha256_unchanged"] = _sha256_file(Path(path)) == source_sha_before[path]
        if not rec["source_sha256_unchanged"]:
            rec.update(
                geometry_equivalent_or_better=False, verdict="failed", reason_code="SOURCE_CHANGED"
            )

    (report_dir / "p5_core_realparts_checkpoint.json").write_text(
        json.dumps(
            {
                "records": records,
                "offline": [{k: v for k, v in c.items() if k != "graph"} for c in all_cases],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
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
        }

    gap_hist: dict[str, int] = {}
    for c in all_cases:
        for g in c["gap_details"]:
            k = f"{g.get('node_type')}:{g.get('code')}"
            gap_hist[k] = gap_hist.get(k, 0) + 1

    report = {
        "batch": "P5-core-realparts",
        "work_items": ["FEAT-237", "FEAT-238", "FEAT-239"],
        "created_at_utc": __import__("datetime")
        .datetime.now(__import__("datetime").UTC)
        .isoformat(),
        "provenance": local_provenance(REPO_ROOT),
        "worktree_root": str(REPO_ROOT),
        "python_executable": sys.executable,
        "sw_repo_source": str(sw_repo),
        "sw_python": str(sw_python),
        "tolerances": DEFAULT_CORE_TOLERANCES.to_dict(),
        "frozen_tolerances_unchanged_from_p3": DEFAULT_CORE_TOLERANCES.to_dict()
        == CALIBRATION_METADATA["frozen_strict_tolerances"],
        "creo_runtime_capability": runtime_capability,
        "creo_callback_status": callback_status,
        "sw_phase_summary": {
            "ready_status": (sw_ready or {}).get("status"),
            "sw_version": (sw_ready or {}).get("sw_version") or sw_out.get("sw_version"),
            "elapsed_s": sw_elapsed_s,
            "items_total": len(sw_cases),
            "items_ok": sum(
                1 for c in sw_cases if (sw_by_key.get(c["key"]) or {}).get("status") == "ok"
            ),
        },
        "dataset_total": len(all_cases),
        "offline_c1_summary": {
            "original_input_pass": original_pass,
            "pass": len(gate_cases),
            "gap": len(all_cases) - len(gate_cases),
            "gap_histogram": gap_hist,
        },
        "offline_parts": [{k: v for k, v in c.items() if k != "graph"} for c in all_cases],
        "summary": {
            "live_gated": _stats(records),
            "all_parts": _stats(records + [{} for c in all_cases if c["c1_status"] != "PASS"]),
            "sw_reexported": _stats(
                [
                    row
                    for row in records
                    if row.get("creo_input_ir_choice") == "sw_save_analysis_reexported_graph"
                ]
            ),
            "live_failed": sum(1 for r in records if not r.get("geometry_equivalent_or_better")),
            "source_files_sha256_unchanged": source_unchanged,
        },
        "cases": records,
        "elapsed_s": round(time.monotonic() - t_all, 3),
    }
    report["exit_ok"] = bool(
        source_unchanged
        and records
        and report["frozen_tolerances_unchanged_from_p3"]
        and all(
            r.get("sw_status") == "ok"
            and r.get("native_executed")
            and r.get("saved_file_reloaded_and_verified")
            and r.get("comparison")
            and r.get("reason_code") in (None, "METRIC_OUT_OF_TOLERANCE")
            for r in records
        )
    )
    out_path = report_dir / "p5_core_realparts_live_report.json"
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="P5 core real-part 21-part serial re-run")
    ap.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    ap.add_argument("--work-root", default=str(DEFAULT_WORK_ROOT))
    ap.add_argument("--only-key", action="append", default=None)
    args = ap.parse_args(argv)
    rep = asyncio.run(
        run_live(
            report_dir=Path(args.report_dir),
            work_root=Path(args.work_root),
            only_keys=set(args.only_key) if args.only_key else None,
        )
    )
    print(
        json.dumps(
            {
                "exit_ok": rep["exit_ok"],
                "dataset_total": rep["dataset_total"],
                "offline_c1_summary": rep["offline_c1_summary"],
                "summary": rep["summary"],
                "report": str(Path(args.report_dir) / "p5_core_realparts_live_report.json"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if rep["exit_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
