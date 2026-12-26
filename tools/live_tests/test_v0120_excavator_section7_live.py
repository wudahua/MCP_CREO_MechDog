"""Live Creo 10.0.0.0 Section 7 verification: excavator undercarriage (5 parts + 79-instance asm).

Strictly read-only against canonical source models in ``models/`` (NEVER saves or modifies them).
Zero hand-edited JSON, zero SolidWorks calls. All Toolkit calls execute strictly serially.

Phases:
  --phase export    Export all 5 parts + exc_undercarriage_asm and build/validate creo-analysis/1
  --phase parts4    Rebuild & verify 4 non-multi-loop parts in isolation
  --phase chassis   Rebuild & verify exc_chassis_frame (multi-loop n3/n4, up_to_surface, full_round)
  --phase assembly  Single-file staged build (pause/resume) + 79/79 reopen pose verification
  --phase all       Run all phases sequentially
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import generic_bridge, model_queries, server  # noqa: E402
from creo_mechdog.crosscad import (  # noqa: E402
    build_creo_analysis_doc,
    compile_sw_graph,
    run_staged_assembly_build,
    validate_creo_analysis_doc,
    verify_reopened_assembly_instances,
)
from creo_mechdog.crosscad.compiler import CrossCADCompilationError  # noqa: E402

WORK_DIR = REPO_ROOT / "build" / "v0120_excavator"
RAW_DIR = WORK_DIR / "raw"
TAG = str(int(time.time()))[-6:]

CANONICAL_PARTS: list[dict[str, Any]] = [
    {
        "name": "exc_drive_hub_04",
        "short": "hub",
        "model_id": "d605cb4e26dd4b79a54a2971ce73979d",
        "revision": 1,
        "asm_snapshot": "c_3281cec5a32344fa_3",
        "instances": 2,
    },
    {
        "name": "exc_idler_wheel",
        "short": "idl",
        "model_id": "1d70320b3fd44253978a7f4ab675b7cf",
        "revision": 1,
        "asm_snapshot": "c_3281cec5a32344fa_1",
        "instances": 2,
    },
    {
        "name": "exc_sprocket_wheel03",
        "short": "spr",
        "model_id": "b455ea3f8b8847f3aa715c0bb5d8cd0e",
        "revision": 1,
        "asm_snapshot": "c_3281cec5a32344fa_2",
        "instances": 2,
    },
    {
        "name": "exc_track_shoe05",
        "short": "sho",
        "model_id": "c9c2c8f23eee4e6982df4c9ea80058ed",
        "revision": 1,
        "asm_snapshot": "c_3281cec5a32344fa_7",
        "instances": 72,
    },
    {
        "name": "exc_chassis_frame",
        "short": "frm",
        "model_id": "f7dcee211bec404eaaf51e2e26939212",
        "revision": 1,
        "asm_snapshot": "c_3281cec5a32344fa_0",
        "instances": 1,
    },
]

CANONICAL_ASM: dict[str, Any] = {
    "name": "exc_undercarriage_asm",
    "short": "asm",
    "model_id": "908efa9af4b346b991f6a408233dc8bc",
    "revision": 5,
    "instances": 79,
}


def _write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _wait_ready() -> dict[str, Any]:
    sess = asyncio.run(server.creo_session_status())
    if not isinstance(sess, dict) or sess.get("connected") is not True:
        raise RuntimeError(f"Creo session not connected: {sess}")
    print(
        f"SESSION connected={sess.get('connected')} release_numeric={sess.get('release_numeric')} "
        f"current={sess.get('current_model')}",
        flush=True,
    )
    return sess


def _poll_job(job_id: str, detail: str = "summary", timeout_s: float = 1200.0) -> dict[str, Any]:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        res = asyncio.run(
            server.creo_get_job(job_id=job_id, detail=detail, limit=50, wait_seconds=30)
        )
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res
    raise TimeoutError(f"Job {job_id} did not reach terminal state within {timeout_s}s")


def _get_job(job_id: str, detail: str) -> dict[str, Any]:
    return asyncio.run(server.creo_get_job(job_id=job_id, detail=detail, limit=50, wait_seconds=0))


def _ops_of_job(job_id: str) -> list[dict[str, Any]]:
    jf = REPO_ROOT / "jobs" / job_id / "job.json"
    if not jf.is_file():
        return []
    raw = json.loads(jf.read_text(encoding="utf-8"))
    ops = (raw.get("result") or {}).get("operations")
    return ops if isinstance(ops, list) else []


def _exec_plan(ops: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "summary")
    kwargs.setdefault("skip_preview", True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(ops, fh)
        plan_path = fh.name
    try:
        sub = asyncio.run(server.creo_execute_plan(plan_file=plan_path, **kwargs))
    finally:
        Path(plan_path).unlink(missing_ok=True)
    if isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in ("queued", "running"):
        return _poll_job(str(sub["job_id"]), detail=kwargs.get("response_detail", "summary"))
    return sub


def _exec_ir_file(ir_file: Path, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "summary")
    kwargs.setdefault("skip_preview", True)
    sub = asyncio.run(server.creo_execute_ir(ir_file=str(ir_file), **kwargs))
    if not isinstance(sub, dict):
        return {"status": "rejected", "message": str(sub)}
    if sub.get("job_id") and sub.get("status") in ("queued", "running"):
        final = _poll_job(
            str(sub["job_id"]),
            detail=kwargs.get("response_detail", "summary"),
            timeout_s=float(kwargs.get("timeout_seconds") or 1200.0) + 60.0,
        )
        if isinstance(sub.get("ir_compilation"), dict):
            final["ir_compilation"] = sub["ir_compilation"]
        return final
    return sub


def _export_ir_source(model_id: str, revision: int) -> tuple[dict[str, Any], float, str]:
    t0 = time.monotonic()
    job = _exec_plan(
        [{"op": "export_ir_source"}],
        model_id=model_id,
        expected_revision=revision,
        verify_mode="memory",
        timeout_seconds=600,
        response_detail="summary",
    )
    elapsed = round(time.monotonic() - t0, 3)
    jid = str(job.get("job_id") or "")
    if job.get("status") != "succeeded":
        raise RuntimeError(f"export_ir_source failed for {model_id}@{revision}: {job}")
    ops = _ops_of_job(jid)
    if not ops or not isinstance(ops[0].get("ir_source"), dict):
        raise RuntimeError(f"export_ir_source missing ir_source payload for {model_id} (job={jid})")
    ir_src = ops[0]["ir_source"]
    assert ir_src.get("read_only_export") is True, ir_src.get("read_only_export")
    assert ir_src.get("saved_source_model") is False, ir_src.get("saved_source_model")
    return ir_src, elapsed, jid


def phase_export() -> dict[str, Any]:
    _wait_ready()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_by_snap: dict[str, dict[str, Any]] = {}
    audit: dict[str, Any] = {"parts": {}, "assembly": None, "all_ok": True}

    for entry in CANONICAL_PARTS:
        name = entry["name"]
        print(f"[export] Exporting {name} ({entry['model_id']}@{entry['revision']})...", flush=True)
        raw, elapsed_s, jid = _export_ir_source(entry["model_id"], entry["revision"])
        raw_path = _write_json(RAW_DIR / f"{name}.ir_source.json", raw)
        raw_by_snap[entry["asm_snapshot"]] = raw

        reg_anc_count = sum(
            len((f.get("section") or {}).get("region_anchors") or [])
            for f in (raw.get("features") or [])
            if isinstance(f, dict)
        )
        doc = build_creo_analysis_doc(raw, doc_key=name, schema_version="crosscad-ir/1.1")
        doc_path = _write_json(WORK_DIR / f"{name}.creo.analysis.json", doc)
        vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
        root_doc = doc["payload"]["documents"][name]
        graph = (root_doc.get("ir") or {}).get("graph")
        node_count = len((graph or {}).get("nodes") or []) if isinstance(graph, dict) else 0
        op_count: int | None = None
        compile_err: str | None = None
        if isinstance(graph, dict):
            try:
                compiled = compile_sw_graph(graph, source_cad="creo")
                op_count = len(compiled.operations)
            except CrossCADCompilationError as exc:
                compile_err = f"{exc.code}: {exc}"
        size_bytes = doc_path.stat().st_size
        part_ok = bool(vrep.get("ok")) and compile_err is None and (op_count or 0) <= 200
        if not part_ok:
            audit["all_ok"] = False

        audit["parts"][name] = {
            "ok": part_ok,
            "source_model_id": entry["model_id"],
            "source_revision": entry["revision"],
            "export_job_id": jid,
            "export_elapsed_s": elapsed_s,
            "exporter_version": raw.get("exporter_version"),
            "raw_file": str(raw_path),
            "analysis_file": str(doc_path),
            "analysis_bytes": size_bytes,
            "validate_ok": vrep.get("ok"),
            "validate_status": vrep.get("status"),
            "node_count": node_count,
            "op_count": op_count,
            "region_anchor_count": reg_anc_count,
            "compile_error": compile_err,
            "gap_count": len(vrep.get("gaps") or []),
            "gaps_sample": (vrep.get("gaps") or [])[:10],
            "error_count": len(vrep.get("errors") or []),
            "errors_sample": (vrep.get("errors") or [])[:10],
            "warning_count": len(vrep.get("warnings") or []),
        }
        print(
            f"  -> {name}: ok={part_ok} status={vrep.get('status')} nodes={node_count} "
            f"ops={op_count} bytes={size_bytes} gaps={len(vrep.get('gaps') or [])} "
            f"reg_anc={reg_anc_count} t={elapsed_s}s",
            flush=True,
        )

    print(
        f"[export] Exporting {CANONICAL_ASM['name']} "
        f"({CANONICAL_ASM['model_id']}@{CANONICAL_ASM['revision']})...",
        flush=True,
    )
    raw_asm, asm_elapsed_s, asm_jid = _export_ir_source(
        CANONICAL_ASM["model_id"], CANONICAL_ASM["revision"]
    )
    raw_asm_path = _write_json(RAW_DIR / f"{CANONICAL_ASM['name']}.ir_source.json", raw_asm)
    asm_doc = build_creo_analysis_doc(
        raw_asm,
        doc_key=CANONICAL_ASM["name"],
        schema_version="crosscad-ir/1.1",
        child_sources=raw_by_snap,
    )
    asm_doc_path = _write_json(WORK_DIR / f"{CANONICAL_ASM['name']}.creo.analysis.json", asm_doc)
    asm_vrep = validate_creo_analysis_doc(asm_doc, run_compile_preflight=True)
    asm_ok = bool(asm_vrep.get("ok")) and asm_vrep.get("document_count") == 6
    if not asm_ok:
        audit["all_ok"] = False
    audit["assembly"] = {
        "ok": asm_ok,
        "source_model_id": CANONICAL_ASM["model_id"],
        "source_revision": CANONICAL_ASM["revision"],
        "export_job_id": asm_jid,
        "export_elapsed_s": asm_elapsed_s,
        "exporter_version": raw_asm.get("exporter_version"),
        "raw_file": str(raw_asm_path),
        "analysis_file": str(asm_doc_path),
        "analysis_bytes": asm_doc_path.stat().st_size,
        "document_count": asm_vrep.get("document_count"),
        "size_info": asm_vrep.get("size_info"),
        "validate_ok": asm_vrep.get("ok"),
        "validate_status": asm_vrep.get("status"),
        "gap_count": len(asm_vrep.get("gaps") or []),
        "gaps_sample": (asm_vrep.get("gaps") or [])[:10],
        "error_count": len(asm_vrep.get("errors") or []),
        "errors_sample": (asm_vrep.get("errors") or [])[:10],
    }
    print(
        f"  -> {CANONICAL_ASM['name']}: ok={asm_ok} status={asm_vrep.get('status')} "
        f"docs={asm_vrep.get('document_count')} bytes={asm_doc_path.stat().st_size} "
        f"gaps={len(asm_vrep.get('gaps') or [])} t={asm_elapsed_s}s",
        flush=True,
    )
    _write_json(WORK_DIR / "export_audit.json", audit)
    return audit


def _rebuild_single_part(entry: dict[str, Any], timeout_s: int) -> dict[str, Any]:
    name = entry["name"]
    ir_file = WORK_DIR / f"{name}.creo.analysis.json"
    if not ir_file.is_file():
        raise FileNotFoundError(f"Missing {ir_file}; run --phase export first")
    print(f"[rebuild] Rebuilding {name} from {ir_file.name}...", flush=True)
    t0 = time.monotonic()
    res = _exec_ir_file(
        ir_file,
        model_name=f"v0120_s7_{entry['short']}_{TAG}",
        replace_if_exists=False,
        verify_mode="final_reload",
        timeout_seconds=timeout_s,
        response_detail="summary",
    )
    elapsed_s = round(time.monotonic() - t0, 3)
    jid = str(res.get("job_id") or "")
    full_view = _get_job(jid, "full") if jid else {}
    bv = full_view.get("baseline_verification") or res.get("baseline_verification") or {}
    raw_job_saved = False
    if jid:
        jf = REPO_ROOT / "jobs" / jid / "job.json"
        if jf.is_file():
            raw_job = json.loads(jf.read_text(encoding="utf-8"))
            raw_job_saved = (raw_job.get("result") or {}).get(
                "saved_file_reloaded_and_verified"
            ) is True
    saved_ok = (
        (res.get("saved_file_reloaded_and_verified") is True)
        or (full_view.get("saved_file_reloaded_and_verified") is True)
        or ((full_view.get("result") or {}).get("saved_file_reloaded_and_verified") is True)
        or raw_job_saved
    )
    ok = res.get("status") == "succeeded" and saved_ok and bv.get("status") == "geometry_verified"
    out = {
        "ok": ok,
        "name": name,
        "job_id": jid,
        "model_id": res.get("model_id") or full_view.get("model_id"),
        "revision": res.get("revision")
        if res.get("revision") is not None
        else full_view.get("revision"),
        "job_status": res.get("status"),
        "message": res.get("message") if res.get("status") != "succeeded" else None,
        "saved_file_reloaded_and_verified": saved_ok,
        "elapsed_s": elapsed_s,
        "baseline_verification": bv,
    }
    print(
        f"  -> {name}: ok={ok} job={res.get('status')} bv={bv.get('status')} "
        f"vol_err={bv.get('volume_rel_error')} metrics={bv.get('metrics_summary')} "
        f"t={elapsed_s}s",
        flush=True,
    )
    return out


def phase_parts4() -> dict[str, Any]:
    _wait_ready()
    report: dict[str, Any] = {"parts": {}, "all_ok": True}
    for entry in CANONICAL_PARTS[:4]:
        res = _rebuild_single_part(entry, timeout_s=900)
        report["parts"][entry["name"]] = res
        if not res["ok"]:
            report["all_ok"] = False
    _write_json(WORK_DIR / "parts4_report.json", report)
    return report


def phase_chassis() -> dict[str, Any]:
    _wait_ready()
    res = _rebuild_single_part(CANONICAL_PARTS[4], timeout_s=1200)
    report = {"chassis": res, "all_ok": bool(res["ok"])}
    _write_json(WORK_DIR / "chassis_report.json", report)
    return report


def _job_receipt_saved_and_rev(res: dict[str, Any]) -> tuple[bool, Any, Any]:
    jid = str(res.get("job_id") or "")
    saved_ok = (res.get("saved_file_reloaded_and_verified") is True) or (
        (res.get("result") or {}).get("saved_file_reloaded_and_verified") is True
    )
    mid = res.get("model_id")
    rev = res.get("revision")
    if jid and (not saved_ok or rev is None or mid is None):
        jf = REPO_ROOT / "jobs" / jid / "job.json"
        if jf.is_file():
            raw_job = json.loads(jf.read_text(encoding="utf-8"))
            if not saved_ok:
                saved_ok = (raw_job.get("result") or {}).get(
                    "saved_file_reloaded_and_verified"
                ) is True
            if mid is None:
                mid = raw_job.get("model_id")
            if rev is None:
                rev = raw_job.get("revision")
    return saved_ok, mid, rev


def phase_assembly() -> dict[str, Any]:
    _wait_ready()
    asm_path = WORK_DIR / f"{CANONICAL_ASM['name']}.creo.analysis.json"
    if not asm_path.is_file():
        raise FileNotFoundError(f"Missing {asm_path}; run --phase export first")
    asm_doc = _read_json(asm_path)
    docs = asm_doc["payload"]["documents"]
    first_leaf = next(dk for dk, e in docs.items() if e["kind"] == "part")
    ckpt_path = WORK_DIR / f"asm_ckpt_{TAG}.json"
    built_calls: list[str] = []
    timings_s: dict[str, float] = {}

    def _submit_part(step: dict[str, Any], doc_entry: dict[str, Any]) -> dict[str, Any]:
        dk = step["doc_key"]
        built_calls.append(f"part:{dk}")
        single_doc = {
            "schema_version": "creo-analysis/1",
            "detail": asm_doc.get("detail", "standard"),
            "source": asm_doc["source"],
            "status": asm_doc["status"],
            "payload": {
                "root": dk,
                "requirements": asm_doc["payload"]["requirements"],
                "documents": {dk: doc_entry},
            },
        }
        from creo_mechdog.crosscad.analysis_doc import canonical_payload_sha256

        single_doc["integrity"] = {
            "algorithm": "sha256",
            "canonicalization": "utf8-sorted-keys-compact",
            "payload_sha256": canonical_payload_sha256(single_doc["payload"]),
        }
        pfile = _write_json(WORK_DIR / f"_tmp_asm_leaf_{dk}.creo.analysis.json", single_doc)
        leaf_name = f"v0120_a_{dk[-6:]}_{TAG}"
        t0 = time.monotonic()
        res = _exec_ir_file(
            pfile,
            model_name=leaf_name,
            replace_if_exists=False,
            verify_mode="final_reload",
            timeout_seconds=1200,
            response_detail="summary",
        )
        timings_s[f"part:{dk}"] = round(time.monotonic() - t0, 3)
        pfile.unlink(missing_ok=True)
        saved_ok, mid, rev = _job_receipt_saved_and_rev(res)
        return {
            "job_id": res.get("job_id"),
            "model_id": mid,
            "revision": rev,
            "model_name": leaf_name,
            "status": res.get("status"),
            "message": res.get("message"),
            "saved_file_reloaded_and_verified": saved_ok,
        }

    def _submit_asm(step: dict[str, Any], compiled_ops: list[dict[str, Any]]) -> dict[str, Any]:
        dk = step["doc_key"]
        built_calls.append(f"asm:{dk}")
        t0 = time.monotonic()
        created = asyncio.run(server.creo_new_assembly(model_name=f"v0120_s7_asm_{TAG}"))
        if not isinstance(created, dict) or not created.get("model_id"):
            return {"status": "failed", "message": f"creo_new_assembly failed: {created}"}
        res = _exec_plan(
            compiled_ops,
            model_id=created["model_id"],
            expected_revision=created["revision"],
            verify_mode="final_reload",
            timeout_seconds=1200,
            response_detail="summary",
        )
        timings_s[f"asm:{dk}"] = round(time.monotonic() - t0, 3)
        saved_ok, mid, rev = _job_receipt_saved_and_rev(res)
        return {
            "job_id": res.get("job_id"),
            "model_id": mid or created["model_id"],
            "revision": rev,
            "model_name": f"v0120_s7_asm_{TAG}",
            "status": res.get("status"),
            "message": res.get("message"),
            "saved_file_reloaded_and_verified": saved_ok,
        }

    def _verify_model(mid: str, exp_rev: int) -> bool:
        m = generic_bridge.model_info(mid)
        return isinstance(m, dict) and m.get("revision") == exp_rev

    print(f"[assembly] Run 1: pause after first leaf '{first_leaf}'...", flush=True)
    run1 = run_staged_assembly_build(
        asm_doc,
        ckpt_path,
        submit_part_fn=_submit_part,
        submit_assembly_fn=_submit_asm,
        poll_job_fn=lambda jid: _poll_job(jid, detail="summary"),
        verify_model_fn=_verify_model,
        stop_after_doc_key=first_leaf,
    )
    run1_calls = list(built_calls)
    built_calls.clear()
    assert run1.get("status") == "paused", f"Expected pause, got: {run1}"

    print("[assembly] Run 2: resume remaining 4 leaves + 79-instance root assembly...", flush=True)
    run2 = run_staged_assembly_build(
        asm_doc,
        ckpt_path,
        submit_part_fn=_submit_part,
        submit_assembly_fn=_submit_asm,
        poll_job_fn=lambda jid: _poll_job(jid, detail="summary"),
        verify_model_fn=_verify_model,
    )
    run2_calls = list(built_calls)
    if not run2.get("ok"):
        out = {
            "ok": False,
            "run1_calls": run1_calls,
            "run2_calls": run2_calls,
            "run2": run2,
            "timings_s": timings_s,
        }
        _write_json(REPO_ROOT / "build" / "v0120_excavator_section7_report.json", out)
        return out

    # Confirm zero duplicate leaf builds on resume
    overlap = set(run1_calls) & set(run2_calls)
    assert not overlap, f"Duplicate builds on resume: {overlap}"

    reg = run2["completed_registry"]
    asm_entry = reg[CANONICAL_ASM["name"]]
    rebuilt_model = generic_bridge.model_info(asm_entry["model_id"])
    reopened_insp = model_queries.full_inspection_of_model(rebuilt_model) or {}

    # Build strict registry with allowed_model_names matching Creo copy naming (C_<hex>_<idx>)
    reg_strict: dict[str, Any] = {}
    for dk, rv in reg.items():
        if dk == CANONICAL_ASM["name"]:
            continue
        allowed = [rv["model_name"]] if rv.get("model_name") else []
        for comp in reopened_insp.get("components") or []:
            cmn = comp.get("model_name")
            if isinstance(cmn, str) and cmn.lower().startswith("c_") and cmn not in allowed:
                # Filter by matching volume/feature or include registry model_name check via alias
                pass
        reg_strict[dk] = dict(rv)

    # Extract exact allowed copy name per doc_key from the rebuilt assembly's aliases_ref
    al_ref = rebuilt_model.get("aliases_ref")
    if isinstance(al_ref, dict) and al_ref.get("file"):
        al_path = Path(al_ref["file"])
        if al_path.is_file():
            al_data = json.loads(al_path.read_text(encoding="utf-8"))
            mid_to_dk = {rv["model_id"]: dk for dk, rv in reg.items()}
            for av in al_data.values():
                if isinstance(av, dict) and av.get("op") == "assemble_component":
                    smid = av.get("source_model_id")
                    sname = av.get("snapshot_name")
                    dk = mid_to_dk.get(smid)
                    if dk and isinstance(sname, str):
                        reg_strict[dk].setdefault("allowed_model_names", [])
                        for cand in (sname, sname.upper(), sname.lower()):
                            if cand not in reg_strict[dk]["allowed_model_names"]:
                                reg_strict[dk]["allowed_model_names"].append(cand)

    pose_ver = verify_reopened_assembly_instances(
        asm_doc,
        {CANONICAL_ASM["name"]: {"inspection": reopened_insp}},
        built_registry=reg_strict,
        trans_tol_mm=0.01,
        rot_deg_tol=0.01,
    )

    # Compare overall assembly metrics against source baseline
    src_b = docs[CANONICAL_ASM["name"]].get("baseline") or {}
    src_vol_mm3 = float(src_b["volume_m3"]) * 1e9 if src_b.get("volume_m3") else None
    reb_vol_mm3 = reopened_insp.get("volume_mm3")
    vol_rel_err = (
        abs(float(reb_vol_mm3) - src_vol_mm3) / src_vol_mm3
        if (src_vol_mm3 and isinstance(reb_vol_mm3, (int, float)))
        else None
    )
    src_cg_mm = [float(v) * 1e3 for v in src_b["cg_m"]] if src_b.get("cg_m") else None
    reb_cg_mm = reopened_insp.get("center_of_gravity")
    cg_err_mm = (
        sum((float(reb_cg_mm[i]) - src_cg_mm[i]) ** 2 for i in range(3)) ** 0.5
        if (src_cg_mm and isinstance(reb_cg_mm, list) and len(reb_cg_mm) == 3)
        else None
    )

    parts4_rep = (
        _read_json(WORK_DIR / "parts4_report.json")
        if (WORK_DIR / "parts4_report.json").is_file()
        else None
    )
    chassis_rep = (
        _read_json(WORK_DIR / "chassis_report.json")
        if (WORK_DIR / "chassis_report.json").is_file()
        else None
    )
    export_rep = (
        _read_json(WORK_DIR / "export_audit.json")
        if (WORK_DIR / "export_audit.json").is_file()
        else None
    )

    overall_ok = (
        pose_ver.get("status") == "geometry_verified"
        and pose_ver.get("instance_count_checked") == 79
        and (vol_rel_err is not None and vol_rel_err <= 1e-4)
        and (cg_err_mm is not None and cg_err_mm <= 0.01)
    )
    report = {
        "ok": overall_ok,
        "tag": TAG,
        "export_summary": export_rep,
        "parts4_report": parts4_rep,
        "chassis_report": chassis_rep,
        "assembly_build": {
            "analysis_bytes": asm_path.stat().st_size,
            "run1_calls": run1_calls,
            "run2_calls": run2_calls,
            "timings_s": timings_s,
            "rebuilt_model_id": asm_entry["model_id"],
            "rebuilt_revision": asm_entry["revision"],
            "pose_verification": pose_ver,
            "volume_src_mm3": src_vol_mm3,
            "volume_rebuilt_mm3": reb_vol_mm3,
            "volume_rel_error": vol_rel_err,
            "cg_err_mm": cg_err_mm,
        },
    }
    _write_json(REPO_ROOT / "build" / "v0120_excavator_section7_report.json", report)
    print(
        f"[assembly] ok={overall_ok} pose={pose_ver.get('status')} "
        f"instances={pose_ver.get('instance_count_checked')}/79 "
        f"max_trans_mm={pose_ver.get('max_trans_err_mm')} "
        f"max_rot_deg={pose_ver.get('max_rot_angle_err_deg')} "
        f"vol_rel_err={vol_rel_err} cg_err_mm={cg_err_mm}",
        flush=True,
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase",
        choices=("export", "parts4", "chassis", "assembly", "all"),
        required=True,
    )
    args = parser.parse_args()
    if args.phase in ("export", "all"):
        res = phase_export()
        if not res["all_ok"] and args.phase == "all":
            return 1
    if args.phase in ("parts4", "all"):
        res = phase_parts4()
        if not res["all_ok"] and args.phase == "all":
            return 1
    if args.phase in ("chassis", "all"):
        res = phase_chassis()
        if not res["all_ok"] and args.phase == "all":
            return 1
    if args.phase in ("assembly", "all"):
        res = phase_assembly()
        return 0 if res["ok"] else 1
    return 0 if res["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
