"""M5 Live Two-Step Verification Runner: Creo 10 -> SW Graph Export & Rebuild (MIT).

Executes strictly serial Creo 10 MCP calls + isolated SW venv subprocess checks:
  - Suite A (Core exam suite): 10 M0 Core positive fixtures + 1 native `draft` GAP fixture.
  - Suite B (Real MechDog parts, separately tabulated): 5 real MechDog parts that
    built cleanly in M2.

For each part:
  1. Build authentic source `.prt` in Creo 10 (`verify_mode="final_reload"`).
  2. Hash source `.prt` before export (SHA-256).
  3. Call read-only `export_ir_source` WITHOUT `expected_revision`.
  4. Hash source `.prt` after export and assert SHA-256 unchanged.
  5. Run C4 `normalize_creo_ir_source()` -> save `.graph.json` and `.baseline.json`.
  6. Step 1 (Creo round-trip): `validate_profile` -> `creo_execute_ir` -> `final_reload`
     -> `compare_against_baseline` against Creo's own exported SI baseline.
  7. Step 2 (Cross-end Creo -> SW via isolated SW `.venv` subprocess):
     `ir_schema.validate(graph, require_sketch_frame=True)` + M5-SW Mode B
     `validate_against_external_baseline` handshake check + live `localhost:5001` probe.

Usage:
    .venv\\Scripts\\python.exe tools\\crosscad_m5_runner.py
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

POS_FIXTURES_DIR = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge\tests\fixtures\positive")
MECHDOG_PARTS_DIR = Path(r"C:\Users\Administrator\Downloads\out_IR_小小机器狗\parts")
MECHDOG_SAMPLE_PARTS = [
    "Donusturucu.SLDPRT.ir.json",
    "Cpu1 SMT.SLDPRT.ir.json",
    "HC-SR04 Kristal.SLDPRT.ir.json",
    "3lu pin Pin 90 Derece Pin bağlantısı.SLDPRT.ir.json",
    "OrtaBacakXYZ.SLDPRT.ir.json",
]
SW_REPO = Path(r"D:\my\MCP_Solidworks_Mechdog")
SW_PYTHON = SW_REPO / ".venv" / "Scripts" / "python.exe"
REPORT_DIR = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge\reports\m5")
EXPORT_DIR = REPORT_DIR / "exported_graphs"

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
        print(f"  [CREO] Waiting for startup (state={state})...", flush=True)
        await asyncio.sleep(2.0)
    raise TimeoutError(f"Creo startup did not become ready within {timeout_s}s")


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
    raise TimeoutError(f"Job {job_id} did not reach terminal state within {timeout_s}s")


async def _get_full_job(client: Client, job_id: str) -> dict[str, Any]:
    rep = await client.call_tool("creo_get_job", {"job_id": job_id, "detail": "full"})
    return _extract_payload(rep)


def _find_ir_source(
    job_payload: dict[str, Any], job_id: str | None = None
) -> dict[str, Any] | None:
    if job_id:
        nr_path = REPO_ROOT / "jobs" / job_id / "native_result.json"
        if nr_path.is_file():
            try:
                nr = json.loads(nr_path.read_text(encoding="utf-8"))
                for op in nr.get("operations") or []:
                    if isinstance(op, dict) and isinstance(op.get("ir_source"), dict):
                        return op["ir_source"]
            except Exception:
                pass
    for key in ("operations_result", "operations"):
        ops = job_payload.get(key)
        if isinstance(ops, list):
            for op in ops:
                if isinstance(op, dict) and isinstance(op.get("ir_source"), dict):
                    return op["ir_source"]
    res = job_payload.get("result")
    if isinstance(res, dict):
        return _find_ir_source(res)
    return None


def _run_sw_subprocess_checks(graph_path: Path, baseline_path: Path) -> dict[str, Any]:
    if not SW_PYTHON.is_file():
        return {"available": False, "error": f"SW Python not found: {SW_PYTHON}"}
    script = (
        "import json, sys; "
        f"sys.path.insert(0, r'{SW_REPO / 'compiler/solidworks'}'); "
        f"sys.path.insert(0, r'{SW_REPO / 'cad-planner'}'); "
        "from pycompiler import ir_schema; "
        "from validation.engine import validate_against_external_baseline; "
        f"g = json.load(open(r'{graph_path}', encoding='utf-8')); "
        f"b = json.load(open(r'{baseline_path}', encoding='utf-8')); "
        "errs = ir_schema.validate(g, require_sketch_frame=True); "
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
        "print(json.dumps({'ir_errors': errs, 'mode_b_verdict': m.get('verdict'), "
        "'mode_b_classification': m.get('classification')}))"
    )
    proc = subprocess.run(
        [str(SW_PYTHON), "-c", script], capture_output=True, text=True, timeout=30
    )
    if proc.returncode != 0:
        return {
            "available": True,
            "ok": False,
            "returncode": proc.returncode,
            "stderr": (proc.stderr or proc.stdout)[-800:],
        }
    data = json.loads(proc.stdout.strip())
    return {
        "available": True,
        "ok": data["ir_errors"] == [] and data["mode_b_verdict"] == "PASS",
        **data,
    }


def _short_model_name(prefix: str, idx: int, stem: str) -> str:
    clean = "".join(ch if ch.isalnum() else "_" for ch in stem.lower()).strip("_")
    name = f"{prefix}_{idx:02d}_{clean}"[:28].rstrip("_")
    return name


async def _measure_model(client: Client, model_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    mp_rep = await client.call_tool("creo_get_mass_properties", {"model_id": model_id})
    mp = _extract_payload(mp_rep)
    insp_rep = await client.call_tool(
        "creo_inspect_model", {"model_id": model_id, "detail": "full"}
    )
    insp = _extract_payload(insp_rep)
    return mp, insp


async def _build_source_from_ir(client: Client, ir_path: Path, model_name: str) -> dict[str, Any]:
    del model_name  # creo_execute_ir assigns a unique managed model name
    rep = await client.call_tool(
        "creo_execute_ir",
        {
            "ir_file": str(ir_path.resolve()),
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 30,
        },
    )
    is_err = bool(getattr(rep, "is_error", False))
    payload = _extract_payload(rep)
    if is_err:
        return {"ok": False, "error": payload}
    final = await _wait_job(client, payload)
    ok = (
        final.get("status") == "succeeded" and final.get("saved_file_reloaded_and_verified") is True
    )
    return {"ok": ok, "job": final, "model_id": final.get("model_id")}


async def _build_draft_gap_source(client: Client, model_name: str) -> dict[str, Any]:
    base_ops = [
        {
            "op": "sketch",
            "label": "sk_d",
            "plane": "XY",
            "entities": [{"type": "rectangle", "name": "r1", "min": [-20, -15], "max": [20, 15]}],
        },
        {"op": "extrude", "label": "b_d", "sketch": "sk_d", "depth": 30, "mode": "add"},
    ]
    rep = await client.call_tool(
        "creo_execute_plan",
        {
            "model_name": model_name,
            "operations": base_ops,
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 30,
        },
    )
    if bool(getattr(rep, "is_error", False)):
        return {"ok": False, "error": _extract_payload(rep)}
    base_final = await _wait_job(client, _extract_payload(rep))
    mid = base_final.get("model_id")
    if base_final.get("status") != "succeeded" or not mid:
        return {"ok": False, "error": base_final}

    insp_rep = await client.call_tool("creo_inspect_model", {"model_id": mid, "detail": "full"})
    insp = _extract_payload(insp_rep)
    rev = insp.get("revision") or base_final.get("revision")
    # Locate +X face from native_result.json inspection or full inspect payload
    surfaces = insp.get("surfaces") or (insp.get("inspection") or {}).get("surfaces") or []
    if not surfaces and base_final.get("job_id"):
        nr_path = REPO_ROOT / "jobs" / base_final["job_id"] / "native_result.json"
        if nr_path.is_file():
            nr = json.loads(nr_path.read_text(encoding="utf-8"))
            surfaces = (nr.get("inspection") or {}).get("surfaces") or []
    side_id = None
    for s in surfaces:
        n = s.get("normal")
        if isinstance(n, list) and len(n) == 3 and n[0] > 0.99:
            side_id = s.get("id")
            break
    if side_id is None:
        return {
            "ok": False,
            "error": f"Could not find +X planar face for draft (surfaces={len(surfaces)})",
        }

    draft_ops = [
        {
            "op": "draft",
            "label": "drf_1",
            "angle": 5.0,
            "neutral_plane": {"kind": "datum_plane", "axis": "z"},
            "surfaces": [{"kind": "surface", "id": int(side_id)}],
        },
    ]
    drep = await client.call_tool(
        "creo_execute_plan",
        {
            "model_id": mid,
            "expected_revision": rev,
            "operations": draft_ops,
            "verify_mode": "final_reload",
            "wait_seconds": 30,
        },
    )
    if bool(getattr(drep, "is_error", False)):
        return {"ok": False, "error": _extract_payload(drep)}
    final = await _wait_job(client, _extract_payload(drep))
    ok = (
        final.get("status") == "succeeded" and final.get("saved_file_reloaded_and_verified") is True
    )
    return {"ok": ok, "job": final, "model_id": mid}


async def _run_case(
    client: Client,
    *,
    case_name: str,
    src_model_id: str,
    rt_model_name: str,
    expect_gap_code: str | None = None,
) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "case": case_name,
        "source_model_id": src_model_id,
        "expect_gap_code": expect_gap_code,
    }
    insp_rep = await client.call_tool(
        "creo_inspect_model", {"model_id": src_model_id, "detail": "compact"}
    )
    insp_src = _extract_payload(insp_rep)
    part_file_raw = insp_src.get("part_file")
    if not part_file_raw:
        # fallback read from control json
        ctrl_path = REPO_ROOT / "models" / src_model_id / "control.json"
        if ctrl_path.is_file():
            ctrl = json.loads(ctrl_path.read_text(encoding="utf-8"))
            part_file_raw = ctrl.get("part_file")
    if not part_file_raw or not Path(part_file_raw).is_file():
        rec["status"] = "failed"
        rec["error"] = f"Source .prt not found: {part_file_raw}"
        return rec

    part_path = Path(part_file_raw)
    sha_before = _sha256_file(part_path)
    rec["source_part_file"] = part_path.name
    rec["sha256_before"] = sha_before

    # Read-only export_ir_source WITHOUT expected_revision!
    t0 = time.monotonic()
    exp_rep = await client.call_tool(
        "creo_execute_plan",
        {
            "model_id": src_model_id,
            "operations": [{"op": "export_ir_source"}],
            "wait_seconds": 30,
        },
    )
    is_err = bool(getattr(exp_rep, "is_error", False))
    exp_init = _extract_payload(exp_rep)
    if is_err:
        sha_after = _sha256_file(part_path)
        rec["sha256_after"] = sha_after
        rec["source_sha256_unchanged"] = sha_before == sha_after
        rec["status"] = "export_failed"
        rec["error"] = exp_init
        return rec

    exp_final = await _wait_job(client, exp_init)
    rec["export_job_id"] = exp_final.get("job_id")
    rec["export_elapsed_s"] = round(time.monotonic() - t0, 2)
    sha_after = _sha256_file(part_path)
    rec["sha256_after"] = sha_after
    rec["source_sha256_unchanged"] = sha_before == sha_after
    if sha_before != sha_after:
        rec["status"] = "SHA256_VIOLATION"
        return rec

    if exp_final.get("status") != "succeeded":
        rec["status"] = "export_failed"
        rec["error"] = exp_final.get("error") or exp_final.get("message")
        return rec

    # Retrieve full job payload (prefer native_result.json for uncompacted ir_source)
    jid = exp_final.get("job_id")
    ir_source = _find_ir_source(exp_final, job_id=jid)
    if ir_source is None and jid:
        full_job = await _get_full_job(client, jid)
        ir_source = _find_ir_source(full_job, job_id=jid)
    if ir_source is None:
        rec["status"] = "export_missing_payload"
        return rec

    # Save raw ir_source for auditability
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = EXPORT_DIR / f"{case_name}.ir_source.json"
    raw_path.write_text(json.dumps(ir_source, ensure_ascii=False, indent=2), encoding="utf-8")

    # C4 normalize
    exported = normalize_creo_ir_source(ir_source, source_sha256=sha_before)
    graph_path = EXPORT_DIR / f"{case_name}.graph.json"
    base_path = EXPORT_DIR / f"{case_name}.baseline.json"
    graph_path.write_text(
        json.dumps(exported.graph, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    base_path.write_text(
        json.dumps(exported.baseline, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rec["c4_node_count"] = len(exported.graph.get("nodes") or [])
    rec["c4_gaps"] = exported.gaps
    rec["c4_omitted_count"] = len(exported.omitted_features)
    rec["c4_warnings"] = exported.warnings

    if expect_gap_code is not None:
        gap_codes = [g["code"] for g in exported.gaps]
        has_draft_ext = bool(
            ((exported.graph.get("extensions") or {}).get("creo") or {}).get("unmapped_drafts")
        )
        rec["status"] = (
            "gap_verified"
            if (expect_gap_code in gap_codes and has_draft_ext)
            else "gap_check_failed"
        )
        rec["has_draft_extension"] = has_draft_ext
        return rec

    if not exported.ok:
        rec["status"] = "gap_blocked"
        return rec

    # Profile validation
    prof = validate_profile(exported.graph)
    rec["profile_errors"] = prof.errors
    rec["profile_gaps"] = prof.gaps
    if prof.errors or prof.gaps:
        rec["status"] = "profile_rejected"
        return rec

    # Step 2: isolated SW venv subprocess checks (ir_schema + Mode B handshake)
    rec["sw_subprocess"] = _run_sw_subprocess_checks(graph_path, base_path)

    # Step 1: Creo round-trip (C1 compile -> Creo rebuild -> final_reload -> compare)
    del rt_model_name  # creo_execute_ir assigns a unique managed model name
    rt_rep = await client.call_tool(
        "creo_execute_ir",
        {
            "ir_file": str(graph_path.resolve()),
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 30,
        },
    )
    rt_is_err = bool(getattr(rt_rep, "is_error", False))
    rt_init = _extract_payload(rt_rep)
    if rt_is_err:
        rec["status"] = "roundtrip_compile_or_submit_failed"
        rec["roundtrip_error"] = rt_init
        return rec

    rt_final = await _wait_job(client, rt_init)
    rec["roundtrip_job_id"] = rt_final.get("job_id")
    rec["roundtrip_model_id"] = rt_final.get("model_id")
    rec["roundtrip_saved_reloaded"] = rt_final.get("saved_file_reloaded_and_verified") is True
    if rt_final.get("status") != "succeeded" or not rec["roundtrip_saved_reloaded"]:
        rec["status"] = "roundtrip_exec_failed"
        rec["roundtrip_error"] = rt_final.get("error") or rt_final.get("message")
        return rec

    mp, insp = await _measure_model(client, rt_final["model_id"])
    gb = creo_baseline_to_geometric(exported.baseline)
    meas = extract_creo_measurement(mp, insp)
    cmp_res = compare_against_baseline(gb, meas, native_executed=True, saved_reloaded=True)
    rec["roundtrip_verdict"] = cmp_res.get("verdict")
    rec["roundtrip_reason_code"] = cmp_res.get("reason_code")
    rec["roundtrip_metrics"] = cmp_res.get("metrics")
    rec["roundtrip_topology"] = cmp_res.get("topology")
    rec["status"] = cmp_res.get("verdict")
    return rec


async def main() -> int:
    sw_live_ok, sw_live_status = _probe_sw_live()
    print(f"[SW2026] live_ok={sw_live_ok} status={sw_live_status}", flush=True)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    params = StdioServerParameters(
        command=str(REPO_ROOT / ".venv" / "Scripts" / "python.exe"),
        args=["-u", "server.py"],
        cwd=str(REPO_ROOT),
    )

    core_results: list[dict[str, Any]] = []
    mechdog_results: list[dict[str, Any]] = []

    async with Client(params) as client:
        await _wait_creo_ready(client)

        # Suite A: 10 Core fixtures
        core_files = sorted(POS_FIXTURES_DIR.glob("*.json"))
        for idx, fpath in enumerate(core_files, 1):
            stem = fpath.stem
            print(f"\n=== [Suite A {idx}/{len(core_files)}] {stem} ===", flush=True)
            src_name = _short_model_name("m5s", idx, stem)
            rt_name = _short_model_name("m5r", idx, stem)
            built = await _build_source_from_ir(client, fpath, src_name)
            if not built["ok"]:
                core_results.append(
                    {"case": stem, "status": "source_build_failed", "error": built.get("error")}
                )
                print(f"  SOURCE BUILD FAILED: {built.get('error')}", flush=True)
                continue
            res = await _run_case(
                client, case_name=stem, src_model_id=built["model_id"], rt_model_name=rt_name
            )
            core_results.append(res)
            print(
                f"  -> status={res['status']} sha_ok={res.get('source_sha256_unchanged')} "
                f"nodes={res.get('c4_node_count')} sw_ok={(res.get('sw_subprocess') or {}).get('ok')}",
                flush=True,
            )

        # Suite A extra: 11_draft_gap_check
        print("\n=== [Suite A GAP] 11_draft_gap_check ===", flush=True)
        built_d = await _build_draft_gap_source(client, "m5s_11_draft_gap")
        if built_d["ok"]:
            res_d = await _run_case(
                client,
                case_name="11_draft_gap_check",
                src_model_id=built_d["model_id"],
                rt_model_name="m5r_11_draft_gap",
                expect_gap_code="GAP_UNSUPPORTED_NODE_DRAFT",
            )
        else:
            res_d = {
                "case": "11_draft_gap_check",
                "status": "source_build_failed",
                "error": built_d.get("error"),
            }
        print(
            f"  -> status={res_d['status']} sha_ok={res_d.get('source_sha256_unchanged')}",
            flush=True,
        )

        # Suite B: 5 Real MechDog parts (separately tabulated)
        for idx, ir_name in enumerate(MECHDOG_SAMPLE_PARTS, 1):
            fpath = MECHDOG_PARTS_DIR / ir_name
            if not fpath.is_file():
                print(f"[Suite B] SKIP missing {ir_name}", flush=True)
                continue
            stem = f"md_{idx:02d}_{fpath.name.split('.SLDPRT')[0]}"
            safe_stem = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in stem.lower())[
                :28
            ]
            print(f"\n=== [Suite B {idx}/{len(MECHDOG_SAMPLE_PARTS)}] {ir_name} ===", flush=True)
            built = await _build_source_from_ir(
                client, fpath, _short_model_name("m5ms", idx, safe_stem)
            )
            if not built["ok"]:
                mechdog_results.append(
                    {"case": ir_name, "status": "source_build_failed", "error": built.get("error")}
                )
                print("  SOURCE BUILD FAILED", flush=True)
                continue
            res = await _run_case(
                client,
                case_name=safe_stem,
                src_model_id=built["model_id"],
                rt_model_name=_short_model_name("m5mr", idx, safe_stem),
            )
            res["source_ir_file"] = ir_name
            mechdog_results.append(res)
            print(
                f"  -> status={res['status']} sha_ok={res.get('source_sha256_unchanged')} "
                f"nodes={res.get('c4_node_count')} sw_ok={(res.get('sw_subprocess') or {}).get('ok')}",
                flush=True,
            )

    core_pass = sum(
        1
        for r in core_results
        if r.get("status") in ("strict_topology_pass", "geometry_equivalent")
    )
    core_sw_pass = sum(1 for r in core_results if (r.get("sw_subprocess") or {}).get("ok") is True)
    md_pass = sum(
        1
        for r in mechdog_results
        if r.get("status") in ("strict_topology_pass", "geometry_equivalent")
    )
    md_sw_pass = sum(1 for r in mechdog_results if (r.get("sw_subprocess") or {}).get("ok") is True)
    all_rows = core_results + [res_d] + mechdog_results
    all_sha_ok = all(
        r.get("source_sha256_unchanged") is True for r in all_rows if "sha256_before" in r
    )

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "creo_version": "Creo Parametric 10.0.0.0",
        "sw2026_live_status": "online" if sw_live_ok else "blocked_not_installed",
        "sw2026_probe_detail": sw_live_status,
        "all_source_sha256_unchanged": all_sha_ok,
        "summary": {
            "core_total": len(core_results),
            "core_roundtrip_pass": core_pass,
            "core_roundtrip_rate": core_pass / len(core_results) if core_results else 0.0,
            "core_sw_ir_and_mode_b_pass": core_sw_pass,
            "core_sw_ir_and_mode_b_rate": core_sw_pass / len(core_results) if core_results else 0.0,
            "draft_gap_check": res_d.get("status"),
            "mechdog_total": len(mechdog_results),
            "mechdog_roundtrip_pass": md_pass,
            "mechdog_roundtrip_rate": md_pass / len(mechdog_results) if mechdog_results else 0.0,
            "mechdog_sw_ir_and_mode_b_pass": md_sw_pass,
        },
        "core_results": core_results,
        "draft_gap_check": res_d,
        "mechdog_results": mechdog_results,
    }
    report_path = REPORT_DIR / "m5_conversion_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write concise markdown summary
    lines = [
        "# M5 验收报告：Creo 10 → SW 零件逆向导出与重建闭环",
        "",
        f"- **生成时间**：`{report['generated_at']}`",
        "- **Creo 实机**：Creo Parametric 10.0.0.0",
        f"- **SW 2026 实机状态**：`{report['sw2026_live_status']}`（{sw_live_status}）",
        f"- **源 `.prt` SHA-256 100% 不变**：`{all_sha_ok}`",
        "",
        "## 汇总指标",
        "",
        f"- **Suite A（Core 10 件）Creo 回环通过**：**{core_pass}/{len(core_results)}** ({report['summary']['core_roundtrip_rate'] * 100:.1f}%)",
        f"- **Suite A（Core 10 件）SW 隔离校验 + Mode B 握手通过**：**{core_sw_pass}/{len(core_results)}** ({report['summary']['core_sw_ir_and_mode_b_rate'] * 100:.1f}%)",
        f"- **Suite A（`11_draft_gap_check` 拔模 GAP 拒收检查）**：`{res_d.get('status')}`",
        f"- **Suite B（真实 MechDog 零件 {len(mechdog_results)} 件，单独统计）Creo 回环通过**：**{md_pass}/{len(mechdog_results)}**",
        f"- **Suite B SW 隔离校验 + Mode B 握手通过**：**{md_sw_pass}/{len(mechdog_results)}**",
        "",
        "## Suite A 明细",
        "",
        "| 考题 | 状态 | SHA-256 不变 | C4 节点数 | SW `ir_schema` + Mode B |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in core_results:
        sw = r.get("sw_subprocess") or {}
        lines.append(
            f"| `{r['case']}` | `{r['status']}` | `{r.get('source_sha256_unchanged')}` | {r.get('c4_node_count')} | `{sw.get('ok')}` |"
        )
    lines.append(
        f"| `11_draft_gap_check` | `{res_d.get('status')}` | `{res_d.get('source_sha256_unchanged')}` | {res_d.get('c4_node_count')} | N/A (GAP expected) |"
    )
    lines.extend(
        [
            "",
            "## Suite B（真实 MechDog 零件）明细",
            "",
            "| 零件 | 状态 | SHA-256 不变 | C4 节点数 | SW `ir_schema` + Mode B |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for r in mechdog_results:
        sw = r.get("sw_subprocess") or {}
        lines.append(
            f"| `{r.get('source_ir_file', r['case'])}` | `{r['status']}` | `{r.get('source_sha256_unchanged')}` | {r.get('c4_node_count')} | `{sw.get('ok')}` |"
        )
    (REPORT_DIR / "m5_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n[DONE] Report written to {report_path}", flush=True)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
