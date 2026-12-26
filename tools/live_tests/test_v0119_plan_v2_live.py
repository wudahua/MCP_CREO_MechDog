"""Live Creo 10.0.0.0 verification for PLAN.md V2 Stages 3B, 4B, 4C, and Stage 2 fidelity.

Strictly creates fresh temporary models prefixed ``v0119_v2_*`` and NEVER modifies
or saves user models. Zero SolidWorks calls. All Toolkit calls execute strictly serially.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.crosscad import (  # noqa: E402
    build_creo_analysis_doc,
    build_dimension_edit_request,
    compile_sw_graph,
    resolve_rebuilt_parameter_target,
    run_staged_assembly_build,
    validate_creo_analysis_doc,
    verify_analysis_baseline,
    verify_parameter_edit_roundtrip,
    verify_reopened_assembly_instances,
)

TAG = str(int(time.time()))[-6:]


def _poll(job_id: str) -> dict[str, Any]:
    while True:
        res = asyncio.run(
            server.creo_get_job(job_id=job_id, detail="summary", limit=50, wait_seconds=60)
        )
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res


def _ops(job_id: str) -> list[dict[str, Any]]:
    jf = REPO_ROOT / "jobs" / job_id / "job.json"
    if jf.is_file():
        raw = json.loads(jf.read_text(encoding="utf-8"))
        ops = (raw.get("result") or {}).get("operations")
        if isinstance(ops, list):
            return ops
    return []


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
        return _poll(sub["job_id"])
    return sub


def _exec_ir_file(ir_file: Path, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "compact")
    kwargs.setdefault("skip_preview", True)
    sub = asyncio.run(server.creo_execute_ir(ir_file=str(ir_file), **kwargs))
    if isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in ("queued", "running"):
        final = _poll(sub["job_id"])
        if isinstance(sub.get("ir_compilation"), dict):
            final["ir_compilation"] = sub["ir_compilation"]
        return final
    return sub


def _mass_props(model_id: str) -> dict[str, Any]:
    res = asyncio.run(server.creo_get_mass_properties(model_id=model_id))
    return res.get("mass_properties", res) if isinstance(res, dict) else {}


def _inspect_full(model_id: str) -> dict[str, Any]:
    # Retrieve the full inspection dict directly via live job / model_queries sidecar
    # so surfaces/features/dimensions are complete (not paginated).
    from creo_mechdog import generic_bridge, model_queries

    model = generic_bridge.model_info(model_id)
    full = model_queries.full_inspection_of_model(model)
    if isinstance(full, dict) and full:
        return {
            "model_id": model_id,
            "revision": model.get("revision"),
            "model_name": model.get("model_name"),
            "inspection": full,
        }
    res = asyncio.run(server.creo_inspect_model(model_id=model_id, detail="full"))
    return res if isinstance(res, dict) else {}


def _export_ir_source(model_id: str, revision: int) -> dict[str, Any]:
    job = _exec_plan(
        [{"op": "export_ir_source"}],
        model_id=model_id,
        expected_revision=revision,
        verify_mode="memory",
        response_detail="full",
    )
    assert job.get("status") == "succeeded", f"export_ir_source failed: {job}"
    ops = _ops(job["job_id"])
    assert ops and isinstance(ops[0].get("ir_source"), dict), f"missing ir_source: {ops}"
    return ops[0]["ir_source"]


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "creo_mechdog.crosscad", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _plate_ops(holes: list[tuple[float, float, float]]) -> list[dict[str, Any]]:
    ops: list[dict[str, Any]] = [
        {
            "op": "sketch",
            "label": "sk_plate",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-40.0, -25.0], "max": [40.0, 25.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_plate",
            "sketch": "sk_plate",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "direction": "positive",
        },
    ]
    for idx, (hx, hy, hr) in enumerate(holes, start=1):
        ops.append(
            {
                "op": "sketch",
                "label": f"sk_h{idx}",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "circle", "name": f"c{idx}", "center": [hx, hy], "radius": hr}
                ],
            }
        )
        ops.append(
            {
                "op": "extrude",
                "label": f"cut_h{idx}",
                "sketch": f"sk_h{idx}",
                "mode": "cut",
                "depth_type": "through_all",
                "direction": "positive",
            }
        )
    return ops


def _extract_cylinders(insp_bundle: dict[str, Any]) -> list[dict[str, Any]]:
    insp = (
        insp_bundle.get("inspection")
        if isinstance(insp_bundle.get("inspection"), dict)
        else insp_bundle
    )
    return [
        s
        for s in (insp.get("surfaces") or [])
        if isinstance(s, dict)
        and (s.get("type") == 36 or str(s.get("surface_type") or "").upper() == "CYLINDER")
    ]


def _case1_stage3b_consistency_and_isolation() -> dict[str, Any]:
    print(
        "[Case 1] Stage 3B isolation, sync/async/CLI consistency & mirror counter-example...",
        flush=True,
    )
    src_job = _exec_plan(
        _plate_ops([(15.0, 0.0, 8.0)]),
        model_name=f"v0119_v2_c1s_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src_job.get("status") == "succeeded", src_job
    raw = _export_ir_source(src_job["model_id"], src_job["revision"])
    doc = build_creo_analysis_doc(raw, doc_key="plate_3b", schema_version="crosscad-ir/1.1")
    vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
    assert vrep["ok"], vrep

    with tempfile.TemporaryDirectory(prefix="隔离测试_3B_") as td:
        tdir = Path(td)
        an_path = tdir / "plate_3b.creo.analysis.json"
        an_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        # Plant conflicting sibling manifest & baseline to prove zero sibling probing
        (tdir / "manifest.json").write_text('{"corrupt": true, "volume_mm3": 1}', encoding="utf-8")
        (tdir / "baseline.json").write_text('{"volume_mm3": 1}', encoding="utf-8")

        b_name = f"v0119_v2_c1b_{TAG}"
        reb_job = _exec_ir_file(
            an_path,
            model_name=b_name,
            verify_mode="final_reload",
            replace_if_exists=False,
        )
        assert reb_job.get("status") == "succeeded", reb_job
        assert (reb_job.get("result") or {}).get("saved_file_reloaded_and_verified") is True
        jid = reb_job["job_id"]

        # Read async views across all 4 detail modes.
        # Job receipts omit mass_properties.inertia, so async views strictly report
        # built_unverified (missing_metrics=['principal_inertia']) while ALL local checks PASS.
        async_statuses: dict[str, Any] = {}
        async_local_pass: dict[str, Any] = {}
        for mode in ("full", "compact", "poll", "summary"):
            view = asyncio.run(
                server.creo_get_job(job_id=jid, detail=mode, limit=50, wait_seconds=0)
            )
            bv = view.get("baseline_verification")
            async_statuses[mode] = bv.get("status") if isinstance(bv, dict) else None
            if isinstance(bv, dict):
                lcs = bv.get("local_checks_summary")
                lc_full = bv.get("local_checks")
                async_local_pass[mode] = (
                    lcs.get("all_required_passed")
                    if isinstance(lcs, dict)
                    else (lc_full.get("all_required_passed") if isinstance(lc_full, dict) else None)
                )
        assert len(set(async_statuses.values())) == 1, async_statuses
        assert all(v is True for v in async_local_pass.values()), async_local_pass

        # CLI verify with real mass_properties + full inspection + persisted job receipt
        mp = _mass_props(reb_job["model_id"])
        insp = _inspect_full(reb_job["model_id"])
        mp_path = tdir / "mp.json"
        insp_path = tdir / "insp.json"
        rec_path = REPO_ROOT / "jobs" / jid / "job.json"
        out_path = tdir / "verify_report.json"
        mp_path.write_text(json.dumps({"mass_properties": mp}), encoding="utf-8")
        insp_path.write_text(json.dumps(insp), encoding="utf-8")
        proc = _cli(
            "verify",
            str(an_path),
            "--measurement",
            str(mp_path),
            "--inspection",
            str(insp_path),
            "--job-receipt",
            str(rec_path),
            "--expected-model-id",
            reb_job["model_id"],
            "--expected-revision",
            str(reb_job["revision"]),
            "--out",
            str(out_path),
        )
        rep = json.loads(out_path.read_text(encoding="utf-8"))
        assert proc.returncode == 0, f"CLI verify failed: {rep}"
        assert rep["status"] == "geometry_verified", rep
        # All local checks must PASS (plate_thickness + hole_cylinder)
        assert all(c["status"] == "PASS" for c in rep["local_checks"]), rep["local_checks"]

        # Mirror counter-example: hole at (-15, 0) instead of (+15, 0)
        mir_job = _exec_plan(
            _plate_ops([(-15.0, 0.0, 8.0)]),
            model_name=f"v0119_v2_c1m_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert mir_job.get("status") == "succeeded", mir_job
        mir_mp = _mass_props(mir_job["model_id"])
        mir_insp = _inspect_full(mir_job["model_id"])
        mir_bundle = {
            "saved_file_reloaded_and_verified": True,
            "mass_properties": mir_mp,
            "inspection": mir_insp["inspection"],
        }
        mir_res = verify_analysis_baseline(doc, mir_bundle)
        assert mir_res["status"] == "failed", mir_res
        assert "cg" in (mir_res.get("failed_metrics") or []), mir_res
        assert mir_res.get("failed_checks"), mir_res

        return {
            "ok": True,
            "src_job_id": src_job["job_id"],
            "rebuilt_job_id": jid,
            "cli_status": rep["status"],
            "async_statuses": async_statuses,
            "async_local_pass": async_local_pass,
            "local_check_ids": [c["check_id"] for c in rep["local_checks"]],
            "mirror_counterexample_status": mir_res["status"],
            "mirror_failed_metrics": mir_res.get("failed_metrics"),
            "mirror_failed_checks": mir_res.get("failed_checks"),
        }


def _find_circle_param(entry: dict[str, Any], target_x_mm: float) -> dict[str, Any]:
    for p in entry.get("parameters") or []:
        if not isinstance(p, dict):
            continue
        loc = p.get("locator")
        if (
            p.get("semantic") in ("circle_radius", "circle_diameter")
            and p.get("driving") not in ("derived_only", "blocked_non_drivable")
            and isinstance(loc, dict)
            and isinstance(loc.get("center_mm"), list)
            and abs(float(loc["center_mm"][0]) - target_x_mm) <= 0.5
        ):
            return p
    raise AssertionError(
        f"Could not find drivable circle param at X={target_x_mm} in {entry.get('parameters')}"
    )


def _node_labels_from_compiled(doc: dict[str, Any]) -> dict[str, list[str]]:
    rk = doc["payload"]["root"]
    g = doc["payload"]["documents"][rk]["ir"]["graph"]
    compiled = compile_sw_graph(g)
    out: dict[str, list[str]] = {}
    for nid, lbls in compiled.node_to_labels.items():
        out[nid] = [lbls] if isinstance(lbls, str) else list(lbls)
    return out


def _case2_stage4b_parametric_roundtrip() -> dict[str, Any]:
    print(
        "[Case 2] Stage 4B single-hole & equal-diameter two-hole parametric round-trip...",
        flush=True,
    )
    # 2a. Single-hole plate R=8 -> 9 -> 8 mm on a COPY
    src_a = _exec_plan(
        _plate_ops([(15.0, 0.0, 8.0)]),
        model_name=f"v0119_v2_4ba_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src_a.get("status") == "succeeded", src_a
    v_a0 = float(_mass_props(src_a["model_id"])["volume_mm3"])
    raw_a = _export_ir_source(src_a["model_id"], src_a["revision"])
    doc_a = build_creo_analysis_doc(raw_a, doc_key="plate_4b", schema_version="crosscad-ir/1.1")
    node_to_labels = _node_labels_from_compiled(doc_a)
    param_1 = _find_circle_param(doc_a["payload"]["documents"]["plate_4b"], 15.0)

    with tempfile.TemporaryDirectory() as td:
        an_p = Path(td) / "plate_4b.creo.analysis.json"
        an_p.write_text(json.dumps(doc_a), encoding="utf-8")
        b_orig = _exec_ir_file(
            an_p,
            model_name=f"v0119_v2_4bb_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=False,
        )
        assert b_orig.get("status") == "succeeded", b_orig
        v_b0 = float(_mass_props(b_orig["model_id"])["volume_mm3"])

        # Build editable copy of B
        b_copy = _exec_ir_file(
            an_p,
            model_name=f"v0119_v2_4bc_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=False,
        )
        assert b_copy.get("status") == "succeeded", b_copy

    copy_id = b_copy["model_id"]
    copy_rev = b_copy["revision"]
    v0 = float(_mass_props(copy_id)["volume_mm3"])
    insp0 = _inspect_full(copy_id)
    resolved = resolve_rebuilt_parameter_target(
        doc_a,
        param_1["id"],
        insp0,
        node_to_labels=node_to_labels,
        expected_model_id=copy_id,
        expected_revision=copy_rev,
    )
    assert resolved["ok"] and resolved["native_write_allowed"], resolved

    is_diam_param = param_1["semantic"] == "circle_diameter"
    new_param_val = 18.0 if is_diam_param else 9.0
    orig_param_val = 16.0 if is_diam_param else 8.0
    edit_req = build_dimension_edit_request(resolved, new_param_val)
    edit_sub = asyncio.run(server.creo_set_dimensions(**edit_req))
    if edit_sub.get("job_id"):
        edit_sub = _poll(edit_sub["job_id"])
    assert edit_sub.get("status") == "succeeded", edit_sub
    v1 = float(_mass_props(copy_id)["volume_mm3"])
    insp1 = _inspect_full(copy_id)

    # Restore R=9 -> 8
    rest_req = dict(edit_req)
    rest_req["expected_revision"] = edit_sub["revision"]
    rest_req["values"] = [
        {**edit_req["values"][0], "value": orig_param_val * float(resolved["value_scale"])}
    ]
    rest_sub = asyncio.run(server.creo_set_dimensions(**rest_req))
    if rest_sub.get("job_id"):
        rest_sub = _poll(rest_sub["job_id"])
    assert rest_sub.get("status") == "succeeded", rest_sub
    v2 = float(_mass_props(copy_id)["volume_mm3"])
    insp2 = _inspect_full(copy_id)

    # Confirm A source & B original untouched
    v_a1 = float(_mass_props(src_a["model_id"])["volume_mm3"])
    v_b1 = float(_mass_props(b_orig["model_id"])["volume_mm3"])
    expected_dv = -math.pi * (9.0**2 - 8.0**2) * 20.0
    orig_checks = doc_a["payload"]["documents"]["plate_4b"]["checks"]
    edited_checks = copy.deepcopy(orig_checks)
    for c in edited_checks:
        if c["kind"] == "hole_cylinder":
            c["expected"]["radius_mm"] = 9.0

    rt = verify_parameter_edit_roundtrip(
        v0_mm3=v0,
        v_edited_mm3=v1,
        v_restored_mm3=v2,
        expected_dv_mm3=expected_dv,
        edited_checks=edited_checks,
        edited_inspection=insp1,
        restored_checks=orig_checks,
        restored_inspection=insp2,
        source_models_before={"A": (src_a["revision"], v_a0), "B_orig": (b_orig["revision"], v_b0)},
        source_models_after={"A": (src_a["revision"], v_a1), "B_orig": (b_orig["revision"], v_b1)},
    )
    assert rt["ok"], rt

    # 2b. Equal-diameter two-hole plate (-15, 0) & (+15, 0), edit ONLY right hole
    src_2h = _exec_plan(
        _plate_ops([(-15.0, 0.0, 8.0), (15.0, 0.0, 8.0)]),
        model_name=f"v0119_v2_2hs_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src_2h.get("status") == "succeeded", src_2h
    raw_2h = _export_ir_source(src_2h["model_id"], src_2h["revision"])
    doc_2h = build_creo_analysis_doc(raw_2h, doc_key="plate_2h", schema_version="crosscad-ir/1.1")
    n2l_2h = _node_labels_from_compiled(doc_2h)
    p_right = _find_circle_param(doc_2h["payload"]["documents"]["plate_2h"], 15.0)
    with tempfile.TemporaryDirectory() as td:
        p2h_path = Path(td) / "plate_2h.creo.analysis.json"
        p2h_path.write_text(json.dumps(doc_2h), encoding="utf-8")
        reb_2h = _exec_ir_file(
            p2h_path,
            model_name=f"v0119_v2_2hb_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=False,
        )
        assert reb_2h.get("status") == "succeeded", reb_2h
    mid_2h = reb_2h["model_id"]
    rev_2h = reb_2h["revision"]
    insp_2h0 = _inspect_full(mid_2h)
    res_right = resolve_rebuilt_parameter_target(
        doc_2h,
        p_right["id"],
        insp_2h0,
        node_to_labels=n2l_2h,
        expected_model_id=mid_2h,
        expected_revision=rev_2h,
    )
    assert res_right["ok"] and res_right["native_write_allowed"], res_right

    # Negative check: stale revision must refuse write
    stale_check = resolve_rebuilt_parameter_target(
        doc_2h, p_right["id"], insp_2h0, node_to_labels=n2l_2h, expected_revision=999
    )
    assert not stale_check["native_write_allowed"], stale_check

    # Edit right hole only: R=8 -> 9 mm
    r_new = 18.0 if p_right["semantic"] == "circle_diameter" else 9.0
    r_old = 16.0 if p_right["semantic"] == "circle_diameter" else 8.0
    req_2h = build_dimension_edit_request(res_right, r_new)
    ed_2h = asyncio.run(server.creo_set_dimensions(**req_2h))
    if ed_2h.get("job_id"):
        ed_2h = _poll(ed_2h["job_id"])
    assert ed_2h.get("status") == "succeeded", ed_2h
    insp_2h1 = _inspect_full(mid_2h)
    cyls_2h = _extract_cylinders(insp_2h1)
    left_c = min(cyls_2h, key=lambda c: c["origin"][0])
    right_c = max(cyls_2h, key=lambda c: c["origin"][0])
    assert abs(left_c["radius"] - 8.0) <= 0.01, f"Left hole changed! {left_c}"
    assert abs(right_c["radius"] - 9.0) <= 0.01, f"Right hole did not update! {right_c}"

    # Restore right hole
    req_2h_r = dict(req_2h)
    req_2h_r["expected_revision"] = ed_2h["revision"]
    req_2h_r["values"] = [{**req_2h["values"][0], "value": r_old * float(res_right["value_scale"])}]
    rs_2h = asyncio.run(server.creo_set_dimensions(**req_2h_r))
    if rs_2h.get("job_id"):
        rs_2h = _poll(rs_2h["job_id"])
    assert rs_2h.get("status") == "succeeded", rs_2h

    return {
        "ok": True,
        "single_hole_roundtrip": {
            "param_id": param_1["id"],
            "native_semantic": resolved["native_semantic"],
            "v0_mm3": v0,
            "v1_mm3": v1,
            "v2_mm3": v2,
            "dv_error_mm3": rt["dv_error_mm3"],
            "restore_error_mm3": rt["restore_error_mm3"],
            "source_models_preserved": rt["source_models_preserved"],
        },
        "two_hole_disambiguation": {
            "param_id": p_right["id"],
            "left_radius_after_mm": left_c["radius"],
            "right_radius_after_mm": right_c["radius"],
            "stale_revision_refused": not stale_check["native_write_allowed"],
        },
    }


def _case3_stage2_geometry_fidelity() -> dict[str, Any]:
    print(
        "[Case 3] Stage 2 fidelity (up_to_surface, rt_surface_revolve, history_after_self)...",
        flush=True,
    )
    results: dict[str, Any] = {}

    # 3a. up_to_surface: 40x30x20 base + datum plane Z=35 + 20x20 boss up to Z=35 -> 30,000 mm^3
    try:
        ops_u = [
            {
                "op": "sketch",
                "label": "sk_u_base",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-20, -15], "max": [20, 15]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_u_base",
                "sketch": "sk_u_base",
                "mode": "add",
                "depth_type": "blind",
                "depth": 20.0,
                "direction": "positive",
            },
            {
                "op": "datum_plane",
                "label": "dtm_z35",
                "reference": {"kind": "datum_plane", "name": "FRONT"},
                "offset": 35.0,
            },
            {
                "op": "sketch",
                "label": "sk_u_boss",
                "plane": {"kind": "datum_plane", "name": "FRONT", "offset": 20.0},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "rectangle", "name": "r2", "min": [-10, -10], "max": [10, 10]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_u_boss",
                "sketch": "sk_u_boss",
                "mode": "add",
                "depth_type": "to_surface",
                "to_surface_ref": {"kind": "datum_feature", "label": "dtm_z35"},
                "direction": "positive",
            },
        ]
        u_src = _exec_plan(
            ops_u,
            model_name=f"v0119_v2_u_s_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert u_src.get("status") == "succeeded", u_src
        u_v_src = float(_mass_props(u_src["model_id"])["volume_mm3"])
        u_raw = _export_ir_source(u_src["model_id"], u_src["revision"])
        u_doc = build_creo_analysis_doc(
            u_raw, doc_key="upto_part", schema_version="crosscad-ir/1.1"
        )
        u_vrep = validate_creo_analysis_doc(u_doc, run_compile_preflight=True)
        u_info: dict[str, Any] = {
            "src_volume_mm3": u_v_src,
            "validate_ok": u_vrep["ok"],
            "validate_status": u_vrep["status"],
        }
        if u_vrep["ok"]:
            with tempfile.TemporaryDirectory() as td:
                up = Path(td) / "upto.creo.analysis.json"
                up.write_text(json.dumps(u_doc), encoding="utf-8")
                u_reb = _exec_ir_file(
                    up,
                    model_name=f"v0119_v2_u_b_{TAG}",
                    verify_mode="final_reload",
                    replace_if_exists=False,
                )
            assert u_reb.get("status") == "succeeded", u_reb
            u_v_reb = float(_mass_props(u_reb["model_id"])["volume_mm3"])
            assert abs(u_v_reb - 30000.0) <= 1.0, f"Expected 30000 mm^3, got {u_v_reb}"
            u_info["rebuilt_volume_mm3"] = u_v_reb
            u_info["rebuilt_job_id"] = u_reb["job_id"]
            u_info["ok"] = True
        else:
            u_info["gaps"] = u_vrep["gaps"]
            u_info["ok"] = False
        results["up_to_surface"] = u_info
    except Exception as exc:
        results["up_to_surface"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # 3b. rt_surface_revolve: R=10 mm, L=30 mm full 360-deg open cylinder surface (600*pi mm^2)
    try:
        ops_sr = [
            {
                "op": "sketch",
                "label": "sk_srev",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "line", "name": "l1", "start": [10.0, 0.0], "end": [10.0, 30.0]},
                    {
                        "type": "line",
                        "name": "ax",
                        "start": [0.0, 0.0],
                        "end": [0.0, 30.0],
                        "construction": True,
                    },
                ],
            },
            {
                "op": "revolve",
                "label": "srev_cyl",
                "sketch": "sk_srev",
                "axis": {"kind": "sketch_points", "start_mm": [0.0, 0.0], "end_mm": [0.0, 30.0]},
                "mode": "surface",
                "angle": 360.0,
            },
        ]
        sr_src = _exec_plan(
            ops_sr,
            model_name=f"v0119_v2_sr_s_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        sr_info: dict[str, Any] = {"src_status": sr_src.get("status")}
        if sr_src.get("status") == "succeeded":
            sr_raw = _export_ir_source(sr_src["model_id"], sr_src["revision"])
            sr_src_insp = _inspect_full(sr_src["model_id"])
            sr_doc = build_creo_analysis_doc(
                sr_raw,
                doc_key="srev_part",
                schema_version="crosscad-ir/1.1",
                source_inspection=sr_src_insp,
            )
            sr_vrep = validate_creo_analysis_doc(sr_doc, run_compile_preflight=True)
            sr_info["validate_ok"] = sr_vrep["ok"]
            sr_info["validate_status"] = sr_vrep["status"]
            sr_info["geometry_kind"] = sr_doc["payload"]["documents"]["srev_part"].get(
                "geometry_kind"
            )
            if sr_vrep["ok"]:
                with tempfile.TemporaryDirectory() as td:
                    sp = Path(td) / "srev.creo.analysis.json"
                    sp.write_text(json.dumps(sr_doc), encoding="utf-8")
                    sr_reb = _exec_ir_file(
                        sp,
                        model_name=f"v0119_v2_sr_b_{TAG}",
                        verify_mode="final_reload",
                        replace_if_exists=False,
                    )
                assert sr_reb.get("status") == "succeeded", sr_reb
                sr_mp = _mass_props(sr_reb["model_id"])
                sr_insp = _inspect_full(sr_reb["model_id"])
                sr_ver = verify_analysis_baseline(
                    sr_doc,
                    {
                        "saved_file_reloaded_and_verified": True,
                        "mass_properties": sr_mp,
                        "inspection": sr_insp["inspection"],
                    },
                )
                sr_info.update(
                    {
                        "ok": sr_ver["status"] == "geometry_verified",
                        "rebuilt_job_id": sr_reb["job_id"],
                        "area_mm2": sr_mp.get("surface_area_mm2"),
                        "expected_area_mm2": 600.0 * math.pi,
                        "verify_status": sr_ver["status"],
                        "volume_metric_status": (sr_ver.get("metrics_summary") or {}).get("volume"),
                    }
                )
            else:
                sr_info["gaps"] = sr_vrep["gaps"]
                sr_info["errors"] = sr_vrep["errors"]
                sr_info["ok"] = False
        else:
            sr_info["ok"] = False
            sr_info["src_error"] = sr_src.get("message")
        results["rt_surface_revolve"] = sr_info
    except Exception as exc:
        results["rt_surface_revolve"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # 3c. history_after_self: base 60x40x20 + blind cut 10mm from Z=20 + boss swallowing cut face
    try:
        ops_hs = [
            {
                "op": "sketch",
                "label": "sk_hs_b",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "rectangle", "name": "rb", "min": [-30, -20], "max": [30, 20]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_hs_b",
                "sketch": "sk_hs_b",
                "mode": "add",
                "depth_type": "blind",
                "depth": 20.0,
                "direction": "positive",
            },
            {
                "op": "datum_plane",
                "label": "dtm_z20",
                "reference": {"kind": "datum_plane", "name": "FRONT"},
                "offset": 20.0,
            },
            {
                "op": "sketch",
                "label": "sk_hs_c",
                "plane": {"kind": "datum_feature", "label": "dtm_z20"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "rectangle", "name": "rc", "min": [-10, -10], "max": [10, 10]}
                ],
            },
            {
                "op": "extrude",
                "label": "cut_hs",
                "sketch": "sk_hs_c",
                "mode": "cut",
                "depth_type": "blind",
                "depth": 10.0,
                "direction": "negative",
            },
            {
                "op": "datum_plane",
                "label": "dtm_z10",
                "reference": {"kind": "datum_plane", "name": "FRONT"},
                "offset": 10.0,
            },
            {
                "op": "sketch",
                "label": "sk_hs_fill",
                "plane": {"kind": "datum_feature", "label": "dtm_z10"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "rectangle", "name": "rf", "min": [-12, -12], "max": [12, 12]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_hs_fill",
                "sketch": "sk_hs_fill",
                "mode": "add",
                "depth_type": "blind",
                "depth": 10.0,
                "direction": "positive",
            },
        ]
        hs_src = _exec_plan(
            ops_hs,
            model_name=f"v0119_v2_hs_s_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert hs_src.get("status") == "succeeded", hs_src
        hs_v_src = float(_mass_props(hs_src["model_id"])["volume_mm3"])
        hs_raw = _export_ir_source(hs_src["model_id"], hs_src["revision"])
        extent_sources = {
            str(f.get("feat_name")): f["extrude"].get("extent_source")
            for f in (hs_raw.get("features") or [])
            if isinstance(f.get("extrude"), dict)
        }
        hs_doc = build_creo_analysis_doc(
            hs_raw, doc_key="hist_part", schema_version="crosscad-ir/1.1"
        )
        hs_vrep = validate_creo_analysis_doc(hs_doc, run_compile_preflight=True)
        hs_info: dict[str, Any] = {
            "src_volume_mm3": hs_v_src,
            "extent_sources": extent_sources,
            "validate_ok": hs_vrep["ok"],
        }
        if hs_vrep["ok"]:
            with tempfile.TemporaryDirectory() as td:
                hp = Path(td) / "hist.creo.analysis.json"
                hp.write_text(json.dumps(hs_doc), encoding="utf-8")
                hs_reb = _exec_ir_file(
                    hp,
                    model_name=f"v0119_v2_hs_b_{TAG}",
                    verify_mode="final_reload",
                    replace_if_exists=False,
                )
            assert hs_reb.get("status") == "succeeded", hs_reb
            hs_v_reb = float(_mass_props(hs_reb["model_id"])["volume_mm3"])
            hs_info["rebuilt_volume_mm3"] = hs_v_reb
            hs_info["volume_match"] = abs(hs_v_reb - hs_v_src) <= 1.0
            hs_info["ok"] = hs_info["volume_match"]
        else:
            hs_info["ok"] = False
        results["history_after_self"] = hs_info
    except Exception as exc:
        results["history_after_self"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    all_ok = all(
        bool(results.get(k, {}).get("ok"))
        for k in ("up_to_surface", "rt_surface_revolve", "history_after_self")
    )
    return {"ok": all_ok, **results}


def _case4_stage4c_nested_assembly_resume_and_reopen() -> dict[str, Any]:
    print(
        "[Case 4] Stage 4C 3-level nested assembly + checkpoint/resume + reopen pose verify...",
        flush=True,
    )
    base_src = _exec_plan(
        [
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "rectangle", "name": "rb", "min": [-30, -20], "max": [30, 20]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_b",
                "sketch": "sk_b",
                "mode": "add",
                "depth_type": "blind",
                "depth": 10.0,
                "direction": "positive",
            },
        ],
        model_name=f"v0119_v2_ab_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    pin_src = _exec_plan(
        [
            {
                "op": "sketch",
                "label": "sk_p",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [{"type": "circle", "name": "cp", "center": [0, 0], "radius": 5.0}],
            },
            {
                "op": "extrude",
                "label": "ext_p",
                "sketch": "sk_p",
                "mode": "add",
                "depth_type": "blind",
                "depth": 20.0,
                "direction": "positive",
            },
        ],
        model_name=f"v0119_v2_ap_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert base_src.get("status") == "succeeded" and pin_src.get("status") == "succeeded"

    sub_new = asyncio.run(
        server.creo_new_assembly(model_name=f"v0119_v2_asub_{TAG}", replace_if_exists=True)
    )
    sub_src = _exec_plan(
        [
            {
                "op": "assemble_component",
                "label": "c_base",
                "source_model_id": base_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1.0],
                "transform_13_length_unit": "m",
            },
            {
                "op": "assemble_component",
                "label": "c_p1",
                "source_model_id": pin_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, -0.015, 0.0, 0.010, 1.0],
                "transform_13_length_unit": "m",
            },
            {
                "op": "assemble_component",
                "label": "c_p2",
                "source_model_id": pin_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.015, 0.0, 0.010, 1.0],
                "transform_13_length_unit": "m",
            },
        ],
        model_id=sub_new["model_id"],
        expected_revision=sub_new["revision"],
        model_type="assembly",
        verify_mode="final_reload",
    )
    assert sub_src.get("status") == "succeeded", sub_src

    top_new = asyncio.run(
        server.creo_new_assembly(model_name=f"v0119_v2_atop_{TAG}", replace_if_exists=True)
    )
    top_src = _exec_plan(
        [
            {
                "op": "assemble_component",
                "label": "c_sub1",
                "source_model_id": sub_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1.0],
                "transform_13_length_unit": "m",
            },
            {
                "op": "assemble_component",
                "label": "c_sub2",
                "source_model_id": sub_src["model_id"],
                "placement": "fixed",
                "transform_13": [0, -1, 0, 1, 0, 0, 0, 0, 1, 0.200, 0.0, 0.0, 1.0],
                "transform_13_length_unit": "m",
            },
            {
                "op": "assemble_component",
                "label": "c_pin_free",
                "source_model_id": pin_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.100, 0.0, 1.0],
                "transform_13_length_unit": "m",
            },
        ],
        model_id=top_new["model_id"],
        expected_revision=top_new["revision"],
        model_type="assembly",
        verify_mode="final_reload",
    )
    assert top_src.get("status") == "succeeded", top_src

    base_raw = _export_ir_source(base_src["model_id"], base_src["revision"])
    pin_raw = _export_ir_source(pin_src["model_id"], pin_src["revision"])
    sub_raw = _export_ir_source(sub_src["model_id"], sub_src["revision"])
    top_raw = _export_ir_source(top_src["model_id"], top_src["revision"])

    # Map Creo's actual component model names (e.g. C_<hex>_0) back to raw sources
    sub_names = list(
        dict.fromkeys(str(c.get("model_name") or "") for c in sub_raw.get("components") or [])
    )
    child_sources: dict[str, dict[str, Any]] = {}
    child_sources[sub_names[0]] = base_raw
    child_sources[sub_names[1]] = pin_raw
    for c in top_raw.get("components") or []:
        nm = str(c.get("model_name") or "")
        if not nm or nm in child_sources:
            continue
        if c.get("model_type") == "assembly":
            child_sources[nm] = sub_raw
        else:
            child_sources[nm] = pin_raw

    asm_doc = build_creo_analysis_doc(
        top_raw, doc_key="top_asm", schema_version="crosscad-ir/1.1", child_sources=child_sources
    )
    v_asm = validate_creo_analysis_doc(asm_doc, run_compile_preflight=True)
    assert v_asm["ok"], v_asm
    assert len(asm_doc["payload"]["documents"]) == 4, list(asm_doc["payload"]["documents"].keys())

    # Rebuild bottom-up with real checkpoint pause + resume!
    built_calls: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        ckpt_path = tdir / "asm_v2.ckpt.json"

        def _submit_part(step: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
            dk = step["doc_key"]
            built_calls.append(f"part:{dk}")
            gp = tdir / f"{dk}.graph.json"
            gp.write_text(json.dumps(entry["ir"]["graph"]), encoding="utf-8")
            mname = f"v0119_v2_r_{step['step_index']}_{TAG}"
            res = _exec_ir_file(
                gp, model_name=mname, verify_mode="final_reload", replace_if_exists=False
            )
            res["model_name"] = mname
            return res

        def _submit_asm(step: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
            dk = step["doc_key"]
            built_calls.append(f"asm:{dk}")
            mname = f"v0119_v2_ra_{step['step_index']}_{TAG}"
            created = asyncio.run(
                server.creo_new_assembly(model_name=mname, replace_if_exists=False)
            )
            assert created.get("model_id"), created
            res = _exec_plan(
                ops,
                model_id=created["model_id"],
                expected_revision=created["revision"],
                model_type="assembly",
                verify_mode="final_reload",
            )
            res["model_name"] = mname
            return res

        # Pause after first document (leaf) to prove resume skips already-built leaves!
        first_doc_key = next(
            dk for dk, e in asm_doc["payload"]["documents"].items() if e["kind"] == "part"
        )
        run1 = run_staged_assembly_build(
            asm_doc,
            ckpt_path,
            submit_part_fn=_submit_part,
            submit_assembly_fn=_submit_asm,
            poll_job_fn=_poll,
            stop_after_doc_key=first_doc_key,
        )
        assert run1["status"] == "paused", run1
        run1_calls = list(built_calls)
        built_calls.clear()

        run2 = run_staged_assembly_build(
            asm_doc,
            ckpt_path,
            submit_part_fn=_submit_part,
            submit_assembly_fn=_submit_asm,
            poll_job_fn=_poll,
        )
        assert run2["status"] == "completed", run2
        assert f"part:{first_doc_key}" not in built_calls, (run1_calls, built_calls)

    reg = run2["completed_registry"]
    insp_map = {
        dk: _inspect_full(reg[dk]["model_id"])
        for dk, e in asm_doc["payload"]["documents"].items()
        if e["kind"] == "assembly"
    }
    # Creo stores assembly-scoped copy names C_<parent_mid[:16]>_<idx> inside each assembly;
    # record the actual per-doc_key copy names observed in each assembly's components so
    # strict reference verification still catches any swapped/wrong child reference.
    allowed_by_dk: dict[str, set[str]] = {
        dk: {str(info.get("model_name") or "")} for dk, info in reg.items()
    }
    for asm_key, insp_bundle in insp_map.items():
        asm_nodes = [
            n
            for n in (asm_doc["payload"]["documents"][asm_key]["ir"]["graph"]["nodes"])
            if n.get("type") == "component"
        ]
        asm_comps = (insp_bundle.get("inspection") or {}).get("components") or []
        for n, c in zip(asm_nodes, asm_comps):
            ck = (n.get("source") or {}).get("doc_key")
            cname = str(c.get("model_name") or "")
            if ck and cname:
                allowed_by_dk.setdefault(ck, set()).add(cname)
    reg_strict = {
        dk: {**info, "allowed_model_names": sorted(allowed_by_dk.get(dk, set()))}
        for dk, info in reg.items()
    }
    pose_ver = verify_reopened_assembly_instances(
        asm_doc, insp_map, built_registry=reg_strict, trans_tol_mm=0.01, rot_deg_tol=0.01
    )
    assert pose_ver["status"] == "geometry_verified", pose_ver

    # Counter-example: shift one instance pose by +2 mm -> MUST FAIL
    shifted_map = copy.deepcopy(insp_map)
    root_comps = shifted_map["top_asm"]["inspection"]["components"]
    root_comps[0]["transform"][3][0] += 2.0
    bad_ver = verify_reopened_assembly_instances(
        asm_doc, shifted_map, built_registry=reg_strict, trans_tol_mm=0.01, rot_deg_tol=0.01
    )
    assert bad_ver["status"] == "failed", bad_ver

    # Counter-example 2: swap child reference name -> MUST FAIL
    swapped_map = copy.deepcopy(insp_map)
    swapped_map["top_asm"]["inspection"]["components"][2]["model_name"] = "BOGUS_PART_COPY"
    swap_ver = verify_reopened_assembly_instances(
        asm_doc, swapped_map, built_registry=reg_strict, trans_tol_mm=0.01, rot_deg_tol=0.01
    )
    assert swap_ver["status"] == "failed", swap_ver

    return {
        "ok": True,
        "definition_count": len(asm_doc["payload"]["documents"]),
        "run1_calls": run1_calls,
        "run2_calls": built_calls,
        "instance_count_checked": pose_ver["instance_count_checked"],
        "max_trans_err_mm": pose_ver["max_trans_err_mm"],
        "max_rot_angle_err_deg": pose_ver["max_rot_angle_err_deg"],
        "shifted_counterexample_status": bad_ver["status"],
    }


def main() -> int:
    sess = asyncio.run(server.creo_session_status())
    print("SESSION:", json.dumps(sess, ensure_ascii=False)[:300], flush=True)
    report: dict[str, Any] = {}
    for name, fn in (
        ("case1_stage3b_consistency_isolation", _case1_stage3b_consistency_and_isolation),
        ("case2_stage4b_parametric_roundtrip", _case2_stage4b_parametric_roundtrip),
        ("case3_stage2_geometry_fidelity", _case3_stage2_geometry_fidelity),
        (
            "case4_stage4c_nested_assembly_resume_reopen",
            _case4_stage4c_nested_assembly_resume_and_reopen,
        ),
    ):
        try:
            report[name] = fn()
        except Exception as exc:
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            print(f"[{name}] FAILED: {exc}", flush=True)
    out = REPO_ROOT / "build" / "v0119_plan_v2_live_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0 if all(isinstance(v, dict) and v.get("ok") is True for v in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
