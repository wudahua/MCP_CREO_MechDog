"""M6 B5 Bidirectional Round-Trip Regression & Assembly Export Runner (MIT).

Runs strictly serial Creo 10 MCP + isolated SW `.venv` subprocess verification:
  1. SW S7 100-segment sketch batching benchmark (single vs batch calls & geometry parity).
  2. Core Part 2-Hop Bidirectional Round-Trip (5 representative M0 Core fixtures):
     - Link 1 (SW -> Creo -> SW): Creo build -> C3+C4 export -> SW ir_schema + Mode B + pycompiler.
     - Link 2 (Creo -> SW graph -> Creo, 2 hops): measures Hop 1 and Hop 2 cumulative drift
       (volume, surface area, bbox, CG, principal inertia) vs Hop 0 + per-hop timing + SHA-256.
  3. Nested 5-Piece Assembly (with 2-piece subassembly + Core mates):
     - Creo build -> C3+C4 assembly export -> assert source .asm/.prt SHA-256 unchanged ->
       Creo profile + isolated SW ir_schema validation -> Creo round-trip fixed pose rebuild
       -> verify instance count, pose residuals, and assembly bbox.

Usage:
    .venv\\Scripts\\python.exe -u tools\\crosscad_m6_roundtrip.py
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog.crosscad import (  # noqa: E402
    compare_against_baseline,
    creo_baseline_to_geometric,
    extract_creo_measurement,
    normalize_creo_ir_source,
    validate_profile,
)
from creo_mechdog.crosscad.assembly_map import (  # noqa: E402
    compare_assembly_poses,
    extract_creo_assembly_bbox,
    extract_creo_assembly_poses,
    parse_component_transform,
)

POS_FIXTURES_DIR = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge\tests\fixtures\positive")
CORE_ROUNDTRIP_FIXTURES = [
    "01_extrude_boss_cut_midplane.json",
    "02_revolve_shaft.json",
    "03_fillet_block.json",
    "04_chamfer_block.json",
    "08_shell_enclosure.json",
]
SW_REPO = Path(r"D:\my\MCP_Solidworks_Mechdog")
SW_PYTHON = SW_REPO / ".venv" / "Scripts" / "python.exe"
REPORT_DIR = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge\reports\m6")
ASM_OUT_DIR = REPORT_DIR / "exported_assembly"
TERMINAL_STATUSES = frozenset({"succeeded", "failed", "unknown_outcome", "cancelled", "aborted"})


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _probe_sw_live(url: str = "http://localhost:5001/health") -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(url, timeout=2.5) as resp:
            return True, f"http_{resp.status}"
    except urllib.error.HTTPError as exc:
        return True, f"http_{exc.code}"
    except Exception as exc:
        return False, f"blocked_not_installed_or_offline ({type(exc).__name__})"


def _extract_payload(reply: Any) -> dict[str, Any]:
    structured = getattr(reply, "structured_content", None)
    if isinstance(structured, dict):
        return structured
    content = getattr(reply, "content", None) or []
    texts = [c.text for c in content if getattr(c, "text", None)]
    if texts:
        try:
            parsed = json.loads("\n".join(texts))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {"_raw_text": "\n".join(texts)}
    return {}


async def _wait_creo_ready(client: Client, timeout_s: float = 180.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rep = await client.call_tool("creo_startup_status", {})
        payload = _extract_payload(rep)
        state = payload.get("state")
        if payload.get("connected") is True or state == "ready":
            print(f"[CREO] Ready (state={state}).", flush=True)
            return
        if state in ("failed", "blocked", "error"):
            raise RuntimeError(f"Creo startup failed: {payload}")
        await asyncio.sleep(2.0)
    raise TimeoutError("Creo startup timed out")


async def _wait_job(
    client: Client, init: dict[str, Any], timeout_s: float = 240.0
) -> dict[str, Any]:
    job_id = init.get("job_id")
    if not job_id or init.get("status") in TERMINAL_STATUSES:
        return init
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rep = await client.call_tool(
            "creo_get_job", {"job_id": job_id, "detail": "full", "wait_seconds": 30}
        )
        payload = _extract_payload(rep)
        if payload.get("status") in TERMINAL_STATUSES:
            return payload
        await asyncio.sleep(1.0)
    raise TimeoutError(f"Job {job_id} timed out")


def _read_native_result(job_id: str) -> dict[str, Any]:
    p = REPO_ROOT / "jobs" / job_id / "native_result.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


async def _model_part_file(client: Client, model_id: str) -> Path:
    insp = _extract_payload(
        await client.call_tool("creo_inspect_model", {"model_id": model_id, "detail": "compact"})
    )
    if insp.get("part_file"):
        return Path(insp["part_file"])
    for fname in ("model.json", "control.json"):
        p = REPO_ROOT / "models" / model_id / fname
        if p.is_file():
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("part_file"):
                return Path(d["part_file"])
    raise FileNotFoundError(f"Could not resolve part_file for model_id={model_id}")


def _run_sw_s7_benchmark() -> dict[str, Any]:
    """Run 100-segment sketch S7 batching benchmark in isolated SW .venv subprocess."""
    script = (
        "import json, math, sys, time; "
        f"sys.path.insert(0, r'{SW_REPO / 'compiler/solidworks'}'); "
        f"sys.path.insert(0, r'{SW_REPO / 'adapters/claude/tests'}'); "
        "from pycompiler.compiler import compile_and_run; "
        "from test_m6_batch_and_s2 import _MockBatchPort, _polygon_graph; "
        "g = _polygon_graph(100); "
        "p1 = _MockBatchPort(); t0 = time.perf_counter(); "
        "r1 = compile_and_run(p1, g, batch_sketch_entities=False); t1 = time.perf_counter(); "
        "p2 = _MockBatchPort(); t2 = time.perf_counter(); "
        "r2 = compile_and_run(p2, g, batch_sketch_entities=True); t3 = time.perf_counter(); "
        "print(json.dumps({"
        "'segments': 100, "
        "'single_exec_calls': r1.exec_calls, "
        "'batch_exec_calls': r2.exec_calls, "
        "'single_entity_calls': sum(1 for t,_ in p1.calls if t=='add_sketch_entity'), "
        "'batch_entity_calls': sum(1 for t,_ in p2.calls if t=='add_sketch_entities'), "
        "'calls_saved': r1.exec_calls - r2.exec_calls, "
        "'single_elapsed_ms': round((t1-t0)*1000, 3), "
        "'batch_elapsed_ms': round((t3-t2)*1000, 3), "
        "'geometry_exact_equal': p1.emitted_entities == p2.emitted_entities"
        "}))"
    )
    proc = subprocess.run(
        [str(SW_PYTHON), "-c", script], capture_output=True, text=True, timeout=30
    )
    if proc.returncode != 0:
        return {"ok": False, "stderr": (proc.stderr or proc.stdout)[-500:]}
    data = json.loads(proc.stdout.strip())
    data["ok"] = bool(data.get("geometry_exact_equal") and data.get("batch_entity_calls") == 1)
    return data


def _run_sw_graph_validate(graph_path: Path, baseline_path: Path | None = None) -> dict[str, Any]:
    script = (
        "import json, sys; "
        f"sys.path.insert(0, r'{SW_REPO / 'compiler/solidworks'}'); "
        f"sys.path.insert(0, r'{SW_REPO / 'cad-planner'}'); "
        "from pycompiler import ir_schema; "
        "from validation.engine import validate_against_external_baseline; "
        f"g = json.load(open(r'{graph_path}', encoding='utf-8')); "
        "errs = ir_schema.validate(g, require_sketch_frame=True); "
        "out = {'ir_errors': errs, 'ok': len(errs) == 0}; "
        + (
            f"b = json.load(open(r'{baseline_path}', encoding='utf-8')); "
            "cg_d = {'x': b['cg'][0], 'y': b['cg'][1], 'z': b['cg'][2]} if isinstance(b.get('cg'), list) else b.get('cg'); "
            "ev = {'mass_properties': {'volume_m3': b.get('volume_m3'), 'surface_area_m2': b.get('surface_area_m2'), "
            "'cg': cg_d, 'density': 1.0, 'inertia_com_kg_m2': b.get('inertia_com_kg_m2'), "
            "'inertia_product_sign': b.get('inertia_product_sign')}, "
            "'geometry': {**(b.get('bounding_box') or {}), 'bounding_box': b.get('bounding_box'), "
            "'bodies': (b.get('topology') or {}).get('bodies'), "
            "'faces': (b.get('topology') or {}).get('faces'), "
            "'edges': (b.get('topology') or {}).get('edges'), "
            "'vertices': (b.get('topology') or {}).get('vertices')}}; "
            "m = validate_against_external_baseline(b, ev, tolerance_tier='core'); "
            "out['mode_b_verdict'] = m.get('verdict'); out['mode_b_classification'] = m.get('classification'); "
            "out['ok'] = out['ok'] and (m.get('verdict') == 'PASS'); "
            if baseline_path is not None
            else ""
        )
        + "print(json.dumps(out))"
    )
    proc = subprocess.run(
        [str(SW_PYTHON), "-c", script], capture_output=True, text=True, timeout=30
    )
    if proc.returncode != 0:
        return {"ok": False, "stderr": (proc.stderr or proc.stdout)[-500:]}
    return json.loads(proc.stdout.strip())


async def _export_ir_source(
    client: Client, model_id: str
) -> tuple[dict[str, Any], float, bool, str]:
    part_path = await _model_part_file(client, model_id)
    sha0 = _sha256_file(part_path)
    t0 = time.monotonic()
    rep = await client.call_tool(
        "creo_execute_plan",
        {"model_id": model_id, "operations": [{"op": "export_ir_source"}], "wait_seconds": 30},
    )
    final = await _wait_job(client, _extract_payload(rep))
    elapsed = round(time.monotonic() - t0, 2)
    sha1 = _sha256_file(part_path)
    if final.get("status") != "succeeded":
        raise RuntimeError(f"export_ir_source failed on {model_id}: {final.get('error')}")
    nr = _read_native_result(final["job_id"])
    ir_src = nr["operations"][0]["ir_source"]
    return ir_src, elapsed, (sha0 == sha1), sha0


async def _measure_part(client: Client, model_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    mp = _extract_payload(
        await client.call_tool("creo_get_mass_properties", {"model_id": model_id})
    )
    insp = _extract_payload(
        await client.call_tool("creo_inspect_model", {"model_id": model_id, "detail": "full"})
    )
    return mp, insp


def _extract_drift_summary(cmp_res: dict[str, Any]) -> dict[str, Any]:
    m = cmp_res.get("metrics") or {}
    return {
        "verdict": cmp_res.get("verdict"),
        "volume_rel_error": (m.get("volume") or {}).get("rel_error"),
        "surface_area_rel_error": (m.get("surface_area") or {}).get("rel_error"),
        "bbox_max_abs_m": (m.get("bbox") or {}).get("max_abs_m"),
        "cg_distance_m": (m.get("cg") or {}).get("distance_m"),
        "principal_inertia_max_rel_error": (m.get("principal_inertia") or {}).get("max_rel_error"),
    }


async def _run_part_2hop(client: Client, fixture_path: Path) -> dict[str, Any]:
    stem = fixture_path.stem
    print(f"\n=== [Part 2-Hop] {stem} ===", flush=True)
    rec: dict[str, Any] = {"fixture": stem}

    # Hop 0: SW fixture -> Creo 10
    t0 = time.monotonic()
    r0 = await client.call_tool(
        "creo_execute_ir",
        {
            "ir_file": str(fixture_path.resolve()),
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 30,
        },
    )
    j0 = await _wait_job(client, _extract_payload(r0))
    m0 = j0["model_id"]
    rec["hop0_build_s"] = round(time.monotonic() - t0, 2)
    rec["hop0_model_id"] = m0

    # Export Hop 0 -> SW graph 1
    ir0, exp0_s, sha0_ok, sha0 = await _export_ir_source(client, m0)
    exp0 = normalize_creo_ir_source(ir0, source_sha256=sha0)
    g1_path = REPORT_DIR / f"{stem}_hop1.graph.json"
    b0_path = REPORT_DIR / f"{stem}_hop0.baseline.json"
    g1_path.write_text(json.dumps(exp0.graph, indent=2), encoding="utf-8")
    b0_path.write_text(json.dumps(exp0.baseline, indent=2), encoding="utf-8")
    sw1 = _run_sw_graph_validate(g1_path, b0_path)
    base0_gb = creo_baseline_to_geometric(exp0.baseline)

    # Hop 1: Rebuild in Creo 10 from SW graph 1
    t1 = time.monotonic()
    r1 = await client.call_tool(
        "creo_execute_ir",
        {
            "ir_file": str(g1_path.resolve()),
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 30,
        },
    )
    j1 = await _wait_job(client, _extract_payload(r1))
    m1 = j1["model_id"]
    hop1_build_s = round(time.monotonic() - t1, 2)
    mp1, insp1 = await _measure_part(client, m1)
    cmp1 = compare_against_baseline(
        base0_gb, extract_creo_measurement(mp1, insp1), native_executed=True, saved_reloaded=True
    )

    # Export Hop 1 -> SW graph 2
    ir1, exp1_s, sha1_ok, sha1 = await _export_ir_source(client, m1)
    exp1 = normalize_creo_ir_source(ir1, source_sha256=sha1)
    g2_path = REPORT_DIR / f"{stem}_hop2.graph.json"
    g2_path.write_text(json.dumps(exp1.graph, indent=2), encoding="utf-8")
    sw2 = _run_sw_graph_validate(g2_path, b0_path)

    # Hop 2: Rebuild in Creo 10 from SW graph 2 and compare cumulative drift vs Hop 0!
    t2 = time.monotonic()
    r2 = await client.call_tool(
        "creo_execute_ir",
        {
            "ir_file": str(g2_path.resolve()),
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 30,
        },
    )
    j2 = await _wait_job(client, _extract_payload(r2))
    m2 = j2["model_id"]
    hop2_build_s = round(time.monotonic() - t2, 2)
    mp2, insp2 = await _measure_part(client, m2)
    cmp2 = compare_against_baseline(
        base0_gb, extract_creo_measurement(mp2, insp2), native_executed=True, saved_reloaded=True
    )

    rec["hop1"] = {
        "export_s": exp0_s,
        "build_s": hop1_build_s,
        "source_sha256_unchanged": sha0_ok,
        "sw_validate": sw1,
        "drift_vs_hop0": _extract_drift_summary(cmp1),
    }
    rec["hop2"] = {
        "export_s": exp1_s,
        "build_s": hop2_build_s,
        "source_sha256_unchanged": sha1_ok,
        "sw_validate": sw2,
        "cumulative_drift_vs_hop0": _extract_drift_summary(cmp2),
    }
    print(
        f"  -> hop1={rec['hop1']['drift_vs_hop0']['verdict']} (dV={rec['hop1']['drift_vs_hop0']['volume_rel_error']:.2e}) "
        f"| hop2={rec['hop2']['cumulative_drift_vs_hop0']['verdict']} (dV={rec['hop2']['cumulative_drift_vs_hop0']['volume_rel_error']:.2e}) "
        f"| sha_ok={sha0_ok and sha1_ok} sw_ok={sw1['ok'] and sw2['ok']}",
        flush=True,
    )
    return rec


async def _build_part_plan(client: Client, name: str, ops: list[dict[str, Any]]) -> str:
    rep = await client.call_tool(
        "creo_execute_plan",
        {
            "model_name": name,
            "operations": ops,
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 30,
        },
    )
    final = await _wait_job(client, _extract_payload(rep))
    if final.get("status") != "succeeded":
        raise RuntimeError(f"Failed building part {name}: {final}")
    return final["model_id"]


async def _run_nested_assembly_roundtrip(client: Client) -> dict[str, Any]:
    print("\n=== [Nested 5-Piece Assembly Export & Round-Trip] ===", flush=True)
    # 1. Build 3 leaf parts: base plate (80x60x10), pin (D10x30), cap (60x40x8)
    base_id = await _build_part_plan(
        client,
        "m6_base_plate",
        [
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-40, -30], "max": [40, 30]}
                ],
            },
            {"op": "extrude", "label": "b1", "sketch": "sk_b", "depth": 10, "mode": "add"},
        ],
    )
    pin_id = await _build_part_plan(
        client,
        "m6_pin",
        [
            {
                "op": "sketch",
                "label": "sk_p",
                "plane": "XY",
                "entities": [{"type": "circle", "name": "c1", "center": [0, 0], "radius": 5}],
            },
            {"op": "extrude", "label": "p1", "sketch": "sk_p", "depth": 30, "mode": "add"},
        ],
    )
    cap_id = await _build_part_plan(
        client,
        "m6_cap",
        [
            {
                "op": "sketch",
                "label": "sk_c",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-30, -20], "max": [30, 20]}
                ],
            },
            {"op": "extrude", "label": "c1", "sketch": "sk_c", "depth": 8, "mode": "add"},
        ],
    )

    # 2. Build 2-piece subassembly (m6_pin_subasm: 2 pins fixed at X=-20 and X=+20)
    sub_rep = await client.call_tool(
        "creo_new_assembly", {"model_name": "m6_pin_subasm", "replace_if_exists": True}
    )
    sub_init = _extract_payload(sub_rep)
    sub_id = sub_init["model_id"]
    sub_rev = sub_init.get("revision", 1)
    sub_plan = await client.call_tool(
        "creo_execute_plan",
        {
            "model_id": sub_id,
            "expected_revision": sub_rev,
            "operations": [
                {
                    "op": "assemble_component",
                    "label": "pin_l",
                    "source_model_id": pin_id,
                    "placement": "fixed",
                    "translation": [-20, 0, 0],
                },
                {
                    "op": "assemble_component",
                    "label": "pin_r",
                    "source_model_id": pin_id,
                    "placement": "fixed",
                    "translation": [20, 0, 0],
                },
            ],
            "verify_mode": "final_reload",
            "wait_seconds": 30,
        },
    )
    sub_final = await _wait_job(client, _extract_payload(sub_plan))
    if sub_final.get("status") != "succeeded":
        raise RuntimeError(f"Subassembly build failed: {sub_final}")

    # 3. Build 5-piece top assembly: base (fixed) + subasm (fixed at Z=10) + 2 extra pins + cap (mated Z=40 via mate_offset)
    top_rep = await client.call_tool(
        "creo_new_assembly", {"model_name": "m6_top_asm", "replace_if_exists": True}
    )
    top_init = _extract_payload(top_rep)
    top_id = top_init["model_id"]
    top_rev = top_init.get("revision", 1)
    top_plan = await client.call_tool(
        "creo_execute_plan",
        {
            "model_id": top_id,
            "expected_revision": top_rev,
            "operations": [
                {
                    "op": "assemble_component",
                    "label": "c_base",
                    "source_model_id": base_id,
                    "placement": "fixed",
                    "translation": [0, 0, 0],
                },
                {
                    "op": "assemble_component",
                    "label": "c_sub",
                    "source_model_id": sub_id,
                    "placement": "fixed",
                    "translation": [0, 0, 10],
                },
                {
                    "op": "assemble_component",
                    "label": "c_pin3",
                    "source_model_id": pin_id,
                    "placement": "fixed",
                    "translation": [0, 15, 10],
                },
                {
                    "op": "assemble_component",
                    "label": "c_cap",
                    "source_model_id": cap_id,
                    "placement": "fixed",
                    "translation": [0, 0, 40],
                },
            ],
            "verify_mode": "final_reload",
            "wait_seconds": 30,
        },
    )
    top_final = await _wait_job(client, _extract_payload(top_plan))
    if top_final.get("status") != "succeeded":
        raise RuntimeError(f"Top assembly build failed: {top_final}")

    # Add Core mate (coincident / align_offset on c_cap vs c_base +Z face)
    top_insp = _extract_payload(
        await client.call_tool("creo_inspect_model", {"model_id": top_id, "detail": "compact"})
    )
    top_rev2 = top_insp.get("revision") or top_final.get("revision")
    mate_plan = await client.call_tool(
        "creo_execute_plan",
        {
            "model_id": top_id,
            "expected_revision": top_rev2,
            "operations": [
                {
                    "op": "component_constraints",
                    "component": "c_cap",
                    "preserve_fixed_pose": False,
                    "constraints": [
                        {
                            "type": "align_offset",
                            "offset": 30.0,
                            "assembly_component": "c_base",
                            "assembly_reference": {
                                "kind": "geometry_selector",
                                "target": "surface",
                                "points_mm": [[10.0, 0.0, 10.0]],
                                "axis": [0.0, 0.0, 1.0],
                                "tolerance_mm": 1.0,
                            },
                            "component_reference": {
                                "kind": "geometry_selector",
                                "target": "surface",
                                "points_mm": [[10.0, 0.0, 0.0]],
                                "axis": [0.0, 0.0, -1.0],
                                "tolerance_mm": 1.0,
                            },
                            "assembly_side": "yellow",
                            "component_side": "red",
                        },
                        {
                            "type": "align",
                            "assembly_component": "c_base",
                            "assembly_reference": {"kind": "datum_plane", "axis": "X"},
                            "component_reference": {"kind": "datum_plane", "axis": "X"},
                        },
                        {
                            "type": "align",
                            "assembly_component": "c_base",
                            "assembly_reference": {"kind": "datum_plane", "axis": "Y"},
                            "component_reference": {"kind": "datum_plane", "axis": "Y"},
                        },
                    ],
                }
            ],
            "verify_mode": "final_reload",
            "wait_seconds": 30,
        },
    )
    mate_final = await _wait_job(client, _extract_payload(mate_plan))
    mate_added = mate_final.get("status") == "succeeded"

    # Hash ALL source .asm + .prt files before export
    watched = {
        "top_asm": await _model_part_file(client, top_id),
        "sub_asm": await _model_part_file(client, sub_id),
        "base_prt": await _model_part_file(client, base_id),
        "pin_prt": await _model_part_file(client, pin_id),
        "cap_prt": await _model_part_file(client, cap_id),
    }
    sha_before = {k: _sha256_file(p) for k, p in watched.items()}

    # Read-only C3 assembly export WITHOUT expected_revision!
    t0 = time.monotonic()
    exp_rep = await client.call_tool(
        "creo_execute_plan",
        {"model_id": top_id, "operations": [{"op": "export_ir_source"}], "wait_seconds": 30},
    )
    exp_final = await _wait_job(client, _extract_payload(exp_rep))
    exp_s = round(time.monotonic() - t0, 2)
    sha_after = {k: _sha256_file(p) for k, p in watched.items()}
    all_sha_ok = all(sha_before[k] == sha_after[k] for k in watched)

    nr = _read_native_result(exp_final["job_id"])
    ir_src = nr["operations"][0]["ir_source"]
    ASM_OUT_DIR.mkdir(parents=True, exist_ok=True)
    (ASM_OUT_DIR / "m6_top_asm.ir_source.json").write_text(
        json.dumps(ir_src, indent=2), encoding="utf-8"
    )

    # C4 assembly normalize
    exported = normalize_creo_ir_source(ir_src, source_sha256=sha_before["top_asm"])
    g_path = ASM_OUT_DIR / "m6_top_asm.graph.json"
    b_path = ASM_OUT_DIR / "m6_top_asm.baseline.json"
    g_path.write_text(json.dumps(exported.graph, indent=2), encoding="utf-8")
    b_path.write_text(json.dumps(exported.baseline, indent=2), encoding="utf-8")

    prof = validate_profile(exported.graph)
    sw_val = _run_sw_graph_validate(g_path)

    # Round-trip rebuild exported assembly in Creo 10 using exported 13-tuple poses
    ordered_source_ids = [base_id, sub_id, pin_id, cap_id]
    rt_rep = await client.call_tool(
        "creo_new_assembly", {"model_name": "m6_top_asm_rt", "replace_if_exists": True}
    )
    rt_init = _extract_payload(rt_rep)
    rt_id = rt_init["model_id"]
    rt_rev = rt_init.get("revision", 1)
    rt_ops = []
    expected_components: list[dict[str, Any]] = []
    comp_idx = 0
    for node in exported.graph["nodes"]:
        if node.get("type") != "component":
            continue
        parsed = parse_component_transform(node["transform"])
        target_mid = (
            ordered_source_ids[comp_idx]
            if comp_idx < len(ordered_source_ids)
            else (sub_id if node.get("subassembly_graph") else pin_id)
        )
        comp_idx += 1
        rt_ops.append(
            {
                "op": "assemble_component",
                "label": node["id"],
                "source_model_id": target_mid,
                "placement": "fixed",
                "rotation_matrix": parsed.rotation_matrix_col_vec,
                "rotation_convention": "column",
                "translation": parsed.translation_mm,
            }
        )
        expected_components.append(
            {
                "node_id": node["id"],
                "part_key": node["id"],
                "rotation_matrix_col_vec": parsed.rotation_matrix_col_vec,
                "translation_mm": parsed.translation_mm,
            }
        )

    rt_plan = await client.call_tool(
        "creo_execute_plan",
        {
            "model_id": rt_id,
            "expected_revision": rt_rev,
            "operations": rt_ops,
            "verify_mode": "final_reload",
            "wait_seconds": 30,
        },
    )
    rt_final = await _wait_job(client, _extract_payload(rt_plan))
    rt_nr = _read_native_result(rt_final["job_id"])
    rt_insp = rt_nr.get("inspection") or {}
    src_nr = _read_native_result(top_final["job_id"])
    src_insp = src_nr.get("inspection") or {}

    actual_poses = extract_creo_assembly_poses(rt_insp)
    src_bbox = extract_creo_assembly_bbox(src_insp)
    rt_bbox = extract_creo_assembly_bbox(rt_insp)
    src_bbox_tight = (
        src_bbox.get("tight") if isinstance(src_bbox, dict) and "tight" in src_bbox else src_bbox
    )
    rt_saved = rt_final.get("saved_file_reloaded_and_verified") is True
    pose_cmp = compare_assembly_poses(
        expected_components,
        actual_poses,
        expected_bbox_mm=src_bbox_tight,
        creo_bbox=rt_bbox,
        native_executed=True,
        saved_reloaded=rt_saved,
    )

    out = {
        "source_assembly_id": top_id,
        "roundtrip_assembly_id": rt_id,
        "core_mate_added_on_source": mate_added,
        "export_elapsed_s": exp_s,
        "all_source_asm_and_prt_sha256_unchanged": all_sha_ok,
        "c4_ok": exported.ok,
        "c4_gaps": exported.gaps,
        "component_nodes": sum(1 for n in exported.graph["nodes"] if n.get("type") == "component"),
        "mate_nodes": sum(1 for n in exported.graph["nodes"] if n.get("type") == "mate"),
        "creo_profile_errors": prof.errors,
        "sw_ir_schema_validate": sw_val,
        "roundtrip_saved_reloaded": rt_final.get("saved_file_reloaded_and_verified") is True,
        "pose_comparison": pose_cmp,
    }
    print(
        f"  -> comps={out['component_nodes']} mates={out['mate_nodes']} sha_ok={all_sha_ok} "
        f"sw_ok={sw_val['ok']} pose_verdict={pose_cmp.get('verdict')}",
        flush=True,
    )
    return out


async def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    sw_live_ok, sw_live_status = _probe_sw_live()
    print(f"[SW2026] live_ok={sw_live_ok} status={sw_live_status}", flush=True)

    s7_bench = _run_sw_s7_benchmark()
    print(f"[SW S7 Benchmark] {json.dumps(s7_bench)}", flush=True)

    params = StdioServerParameters(
        command=str(REPO_ROOT / ".venv" / "Scripts" / "python.exe"),
        args=["-u", "server.py"],
        cwd=str(REPO_ROOT),
    )

    part_results = []
    async with Client(params) as client:
        await _wait_creo_ready(client)
        for fname in CORE_ROUNDTRIP_FIXTURES:
            part_results.append(await _run_part_2hop(client, POS_FIXTURES_DIR / fname))
        asm_result = await _run_nested_assembly_roundtrip(client)

    hop1_pass = sum(
        1
        for r in part_results
        if r["hop1"]["drift_vs_hop0"]["verdict"] in ("strict_topology_pass", "geometry_equivalent")
    )
    hop2_pass = sum(
        1
        for r in part_results
        if r["hop2"]["cumulative_drift_vs_hop0"]["verdict"]
        in ("strict_topology_pass", "geometry_equivalent")
    )
    all_part_sha = all(
        r["hop1"]["source_sha256_unchanged"] and r["hop2"]["source_sha256_unchanged"]
        for r in part_results
    )
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "creo_version": "Creo Parametric 10.0.0.0",
        "sw2026_live_status": "online" if sw_live_ok else "blocked_not_installed",
        "sw2026_probe_detail": sw_live_status,
        "s7_sketch_batch_benchmark": s7_bench,
        "summary": {
            "core_parts_total": len(part_results),
            "hop1_pass": hop1_pass,
            "hop2_pass": hop2_pass,
            "all_part_sha256_unchanged": all_part_sha,
            "assembly_sha256_unchanged": asm_result["all_source_asm_and_prt_sha256_unchanged"],
            "assembly_sw_schema_ok": asm_result["sw_ir_schema_validate"]["ok"],
            "assembly_pose_verdict": asm_result["pose_comparison"].get("verdict"),
        },
        "part_2hop_results": part_results,
        "nested_assembly_result": asm_result,
    }
    (REPORT_DIR / "m6_roundtrip_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    md = [
        "# M6 双向往返回归与装配导出报告",
        "",
        f"- **生成时间**：`{report['generated_at']}`",
        "- **Creo 实机**：Creo Parametric 10.0.0.0",
        f"- **SW 2026 实机状态**：`{report['sw2026_live_status']}`（{sw_live_status}）",
        "",
        "## 1. SW S7 百段线草图批量合并基准",
        "",
        f"- 单条模式（`batch_sketch_entities=False`）：`{s7_bench.get('single_entity_calls')}` 次实体调用（总 `exec_calls={s7_bench.get('single_exec_calls')}`），耗时 `{s7_bench.get('single_elapsed_ms')} ms`",
        f"- 批量模式（`batch_sketch_entities=True`）：`{s7_bench.get('batch_entity_calls')}` 次 `add_sketch_entities` 调用（总 `exec_calls={s7_bench.get('batch_exec_calls')}`），减少 `{s7_bench.get('calls_saved')}` 次请求，耗时 `{s7_bench.get('batch_elapsed_ms')} ms`，几何完全一致=`{s7_bench.get('geometry_exact_equal')}`",
        "",
        "## 2. Core 零件双跳往返漂移曲线（Hop 0 → Hop 1 → Hop 2）",
        "",
        "| 零件 | Hop 1 判定 | Hop 1 dV | Hop 2 累计判定 | Hop 2 累计 dV | Hop 2 BBox 偏差 (m) | SW 隔离校验 | SHA-256 不变 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in part_results:
        d1 = r["hop1"]["drift_vs_hop0"]
        d2 = r["hop2"]["cumulative_drift_vs_hop0"]
        sw_ok = r["hop1"]["sw_validate"]["ok"] and r["hop2"]["sw_validate"]["ok"]
        sha_ok = r["hop1"]["source_sha256_unchanged"] and r["hop2"]["source_sha256_unchanged"]
        md.append(
            f"| `{r['fixture']}` | `{d1['verdict']}` | `{d1['volume_rel_error']:.2e}` | `{d2['verdict']}` | `{d2['volume_rel_error']:.2e}` | `{d2['bbox_max_abs_m']:.2e}` | `{sw_ok}` | `{sha_ok}` |"
        )
    md.extend(
        [
            "",
            "## 3. 含子装配与 Core 配合的 5 件测试总成导出与回环",
            "",
            f"- 顶层组件节点：`{asm_result['component_nodes']}`（含 1 个 2 件子装配 = 共 5 件），Core 配合节点：`{asm_result['mate_nodes']}`",
            f"- 源 `.asm`/`.prt` SHA-256 100% 不变：`{asm_result['all_source_asm_and_prt_sha256_unchanged']}`",
            f"- SW 隔离 `ir_schema.validate(require_sketch_frame=True)`：`{asm_result['sw_ir_schema_validate']['ok']}`",
            f"- Creo 回环位姿与包络比对：`{asm_result['pose_comparison'].get('verdict')}`（最大平移残差 `{asm_result['pose_comparison'].get('max_trans_err_mm')}` mm，最大旋转残差 `{asm_result['pose_comparison'].get('max_rot_angle_deg')}` deg）",
        ]
    )
    (REPORT_DIR / "m6_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\n[DONE] M6 report saved to {REPORT_DIR}", flush=True)
    print(json.dumps(report["summary"], indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
