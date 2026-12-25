"""Creo 10 live verification for FEAT-101 with resident callback DLL loaded.

Verifies against a live Creo Parametric 10.0.0.0 (release_numeric=42) session
with ``creo_callback_status().readiness == "ready"``:

1. Scenario 1 (multi-boundary resident_panel loft + tangent/stretch admission & boundary):
   - 2-section ruled vs 2-section + 2 outward curved guides (verifies guides
     pass FEAT-101 3A mesh precheck and measurably change area/envelope);
   - 3-section smooth + 2 curved guides multi-boundary blend (saved & reloaded);
   - Schema acceptance for ``first_section``/``last_section`` ``tangent`` with
     distinct ``stretch`` in ``(0, 5]`` (0.5, 1.5, 3.0), plus live Creo 10
     boundary confirmation: ``creo_dump_feature_tree`` on a completed
     ``resident_panel`` blend returns ``toolkit_code=-18`` (PRO_TK_INVALID_TYPE),
     and both ``resident_panel`` (no ODUI Constraints macro) and ``element_tree``
     (release 42 extract unsupported) refuse pre-submission with zero new jobs.
2. Scenario 2 (curvature inspection + solidify loop):
   - ``creo_measure_surface_curvature`` on the ``resident_panel`` quilt returns
     numeric principal curvature summary (``max_abs_curvature_per_mm``,
     ``min_curvature_radius_mm``);
   - ``thicken`` solidifies the quilt into a solid body with verified volume and
     ``saved_file_reloaded_and_verified=True``.
3. Scenario 3 (G2 curvature Fail-Closed refusal):
   - ``curvature`` (and ``normal``, guide ``tangent``, out-of-range ``stretch``)
     are rejected pre-submission by both ``validate_operations`` and public MCP
     tools with zero new jobs created.

Usage (PowerShell, repo root):
  .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feat101_resident_panel_live.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from pydantic import ValidationError  # noqa: E402

from creo_mechdog import server  # noqa: E402
from creo_mechdog.schema import validate_operations  # noqa: E402

RUN_TAG = uuid.uuid4().hex[:6]


def _get_op(job: dict[str, Any], op_name: str) -> dict[str, Any]:
    ops = (job.get("result") or {}).get("operations") or []
    for item in ops:
        if isinstance(item, dict) and item.get("op") == op_name:
            return item
    data = job.get("data") or {}
    for item in data.get("operations_result") or []:
        if isinstance(item, dict) and item.get("op") == op_name:
            return item
    return {}


def _is_saved_verified(job: dict[str, Any]) -> bool:
    return bool(
        (job.get("result") or {}).get("saved_file_reloaded_and_verified")
        or job.get("saved_file_reloaded_and_verified")
    )


async def _wait_job(
    sub: dict[str, Any],
    name: str,
    *,
    detail: str = "compact",
    sections: list[str] | None = None,
    timeout: int = 180,
) -> dict[str, Any]:
    if not isinstance(sub, dict):
        raise AssertionError(f"{name} returned non-dict: {sub!r}")
    job_id = sub.get("job_id")
    if sub.get("status") in ("queued", "running") and job_id:
        final = await server.creo_get_job(
            job_id=job_id,
            detail=detail,
            section=None,
            limit=50,
            cursor=None,
            sections=sections,
            wait_seconds=timeout,
            response_detail=None,
        )
    elif job_id and detail == "compact" and not (sub.get("result") or {}).get("operations"):
        final = await server.creo_get_job(
            job_id=job_id,
            detail=detail,
            section=None,
            limit=50,
            cursor=None,
            sections=sections,
            wait_seconds=timeout,
            response_detail=None,
        )
    else:
        final = sub
    assert final.get("status") == "succeeded", (
        f"{name} failed: {json.dumps(final, ensure_ascii=False)[:1200]}"
    )
    await asyncio.sleep(0.3)
    return final


async def _run_plan(
    name: str,
    ops: list[dict[str, Any]],
    *,
    model_name: str | None = None,
    model_id: str | None = None,
    detail: str = "summary",
    sections: list[str] | None = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as td:
        plan_path = Path(td) / "plan.json"
        plan_path.write_text(json.dumps(ops, ensure_ascii=False), encoding="utf-8")
        kwargs: dict[str, Any] = {
            "plan_file": str(plan_path),
            "verify_mode": "final_reload",
            "response_detail": detail,
            "wait_seconds": 30,
        }
        if model_id is not None:
            insp = await server.creo_inspect_model(model_id=model_id, include_summary=True)
            kwargs["model_id"] = model_id
            kwargs["expected_revision"] = insp["revision"]
        else:
            kwargs["model_name"] = model_name
            kwargs["replace_if_exists"] = True
        sub = await server.creo_execute_plan(**kwargs)
    final = await _wait_job(sub, name, detail=detail, sections=sections)
    assert _is_saved_verified(final), f"{name} not reloaded/verified: keys={sorted(final.keys())}"
    return final


async def _job_count() -> int:
    data = await server.creo_list_jobs(limit=50)
    return len(data.get("jobs") or [])


async def _verify_callback_ready() -> dict[str, Any]:
    sess = await server.creo_session_status(detail="compact")
    assert sess.get("connected") is True, f"Creo session not connected: {sess}"
    cb = await server.creo_callback_status(detail="full")
    assert cb.get("readiness") == "ready", f"Callback not ready: {cb.get('readiness')} ({cb.get('reason')})"
    assert cb.get("reason") == "live_identity_verified", f"Unexpected callback reason: {cb.get('reason')}"
    caps = await server.creo_capabilities(detail="full", category="surface", keyword="surface_loft")
    rp = (
        ((caps.get("matching_families") or {}).get("surface_loft") or {})
        .get("routes", {})
        .get("resident_panel", {})
    )
    assert rp.get("compiled") is True and rp.get("runtime_ready") is True, (
        f"resident_panel not runtime_ready: {rp}"
    )
    print(
        f"[PASS] callback_ready: readiness=ready reason=live_identity_verified "
        f"dll_sha256={cb.get('dll_sha256')[:12]}... resident_panel.runtime_ready=True"
    )
    return {
        "readiness": cb.get("readiness"),
        "reason": cb.get("reason"),
        "protocol": cb.get("protocol"),
        "contract": cb.get("contract"),
        "dll_sha256": cb.get("dll_sha256"),
        "loader_sha256": cb.get("loader_sha256"),
        "resident_panel_runtime_ready": True,
    }


async def _scenario_1_multiboundary_and_boundary_conditions() -> tuple[dict[str, Any], str, float]:
    # 1A-i: 2-section ruled baseline (no guides) vs 2-section + 2 outward curved guides
    # On XZ plane: u=+X, v=+Z, normal=-Y (offset=0 -> Y=0 plane).
    # Sections at Z=0 and Z=50 run from (-20,0) through (0,6) to (20,0).
    # Guides on XZ (Y=0) run from (-20,0) through (-30,25) to (-20,50) and (+20,0)->(+30,25)->(+20,50).
    base2 = await _run_plan(
        "S1a_2sec_setup",
        [
            {
                "op": "sketch",
                "label": "sk_b1",
                "plane": "XY",
                "offset": 0.0,
                "entities": [
                    {"type": "arc", "name": "a1", "three_points": [[-20.0, 0.0], [0.0, 6.0], [20.0, 0.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_b2",
                "plane": "XY",
                "offset": 50.0,
                "entities": [
                    {"type": "arc", "name": "a2", "three_points": [[-20.0, 0.0], [0.0, 6.0], [20.0, 0.0]]}
                ],
            },
        ],
        model_name=f"feat101_s1a_free_{RUN_TAG}",
    )
    mid_free = base2["model_id"]
    sub_free = await server.creo_surface_loft(
        model_id=mid_free,
        expected_revision=base2["revision"],
        label="sl_2sec_free",
        sections=[
            {"label": "sk_b1", "open_confirmed": True},
            {"label": "sk_b2", "open_confirmed": True},
        ],
        interpolation="straight",
        creation_route="resident_panel",
    )
    res_free = await _wait_job(sub_free, "S1a_2sec_free", detail="compact", sections=["operations"])
    assert _is_saved_verified(res_free)
    op_free = _get_op(res_free, "surface_loft")
    area_free = float(op_free.get("surface_area_mm2") or 0.0)
    assert area_free > 1000.0, f"Unexpected 2-sec free area: {area_free}"

    guided2_setup = await _run_plan(
        "S1a_2sec_guided_setup",
        [
            {
                "op": "sketch",
                "label": "sk_b1",
                "plane": "XY",
                "offset": 0.0,
                "entities": [
                    {"type": "arc", "name": "a1", "three_points": [[-20.0, 0.0], [0.0, 6.0], [20.0, 0.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_b2",
                "plane": "XY",
                "offset": 50.0,
                "entities": [
                    {"type": "arc", "name": "a2", "three_points": [[-20.0, 0.0], [0.0, 6.0], [20.0, 0.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_gl",
                "plane": "XZ",
                "offset": 0.0,
                "entities": [
                    {"type": "arc", "name": "gl", "three_points": [[-20.0, 0.0], [-30.0, 25.0], [-20.0, 50.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_gr",
                "plane": "XZ",
                "offset": 0.0,
                "entities": [
                    {"type": "arc", "name": "gr", "three_points": [[20.0, 0.0], [30.0, 25.0], [20.0, 50.0]]}
                ],
            },
        ],
        model_name=f"feat101_s1a_guid_{RUN_TAG}",
    )
    mid_g2 = guided2_setup["model_id"]
    sub_g2 = await server.creo_surface_loft(
        model_id=mid_g2,
        expected_revision=guided2_setup["revision"],
        label="sl_2sec_guided",
        sections=[
            {"label": "sk_b1", "open_confirmed": True},
            {"label": "sk_b2", "open_confirmed": True},
        ],
        guides=[
            {"label": "sk_gl", "open_confirmed": True},
            {"label": "sk_gr", "open_confirmed": True},
        ],
        interpolation="straight",
        creation_route="resident_panel",
    )
    res_g2 = await _wait_job(sub_g2, "S1a_2sec_guided", detail="compact", sections=["operations"])
    assert _is_saved_verified(res_g2)
    op_g2 = _get_op(res_g2, "surface_loft")
    area_g2 = float(op_g2.get("surface_area_mm2") or 0.0)
    precheck_g2 = op_g2.get("precheck") or {}
    assert precheck_g2.get("blocking") is False, f"Guided precheck blocked: {precheck_g2}"
    assert area_g2 > area_free + 300.0, (
        f"Outward curved guides did not expand surface area as expected: free={area_free:.2f}, guided={area_g2:.2f}"
    )
    print(
        f"[PASS] S1a_2sec_guides_delta: free={area_free:.2f} mm2 -> guided={area_g2:.2f} mm2 "
        f"(+{area_g2 - area_free:.2f} mm2), precheck.blocking=False"
    )

    # 1A-ii: 3-section smooth + 2 curved guides multi-boundary blend
    mb_setup = await _run_plan(
        "S1a_3sec_guided_setup",
        [
            {
                "op": "sketch",
                "label": "sk_s1",
                "plane": "XY",
                "offset": 0.0,
                "entities": [
                    {"type": "arc", "name": "a1", "three_points": [[-20.0, 0.0], [0.0, 8.0], [20.0, 0.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_s2",
                "plane": "XY",
                "offset": 25.0,
                "entities": [
                    {"type": "arc", "name": "a2", "three_points": [[-26.0, 0.0], [0.0, 14.0], [26.0, 0.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_s3",
                "plane": "XY",
                "offset": 50.0,
                "entities": [
                    {"type": "arc", "name": "a3", "three_points": [[-20.0, 0.0], [0.0, 8.0], [20.0, 0.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_gl",
                "plane": "XZ",
                "offset": 0.0,
                "entities": [
                    {"type": "arc", "name": "gl", "three_points": [[-20.0, 0.0], [-26.0, 25.0], [-20.0, 50.0]]}
                ],
            },
            {
                "op": "sketch",
                "label": "sk_gr",
                "plane": "XZ",
                "offset": 0.0,
                "entities": [
                    {"type": "arc", "name": "gr", "three_points": [[20.0, 0.0], [26.0, 25.0], [20.0, 50.0]]}
                ],
            },
        ],
        model_name=f"feat101_s1a_mb_{RUN_TAG}",
    )
    mid_mb = mb_setup["model_id"]
    sub_mb = await server.creo_surface_loft(
        model_id=mid_mb,
        expected_revision=mb_setup["revision"],
        label="sl_3sec_guided",
        sections=[
            {"label": "sk_s1", "open_confirmed": True},
            {"label": "sk_s2", "open_confirmed": True},
            {"label": "sk_s3", "open_confirmed": True},
        ],
        guides=[
            {"label": "sk_gl", "open_confirmed": True},
            {"label": "sk_gr", "open_confirmed": True},
        ],
        interpolation="smooth",
        creation_route="resident_panel",
    )
    res_mb = await _wait_job(sub_mb, "S1a_3sec_guided", detail="compact", sections=["operations"])
    assert _is_saved_verified(res_mb)
    op_mb = _get_op(res_mb, "surface_loft")
    area_mb = float(op_mb.get("surface_area_mm2") or 0.0)
    precheck_mb = op_mb.get("precheck") or {}
    assert precheck_mb.get("blocking") is False, f"3-sec guided precheck blocked: {precheck_mb}"
    assert area_mb > 2000.0, f"Unexpected 3-sec guided area: {area_mb}"
    print(
        f"[PASS] S1a_3sec_guided: job_id={res_mb['job_id']} feature_id={op_mb.get('feature_id')} "
        f"quilt_id={op_mb.get('quilt_id')} area={area_mb:.2f} mm2 reloaded=True"
    )

    # 1B: tangent + distinct stretch ∈ (0, 5] schema checks + Creo 10 kernel extract boundary probe
    validated_stretches = []
    for stretch_val in (0.5, 1.5, 3.0):
        ops_ok = validate_operations(
            [
                {
                    "op": "surface_loft",
                    "label": "sl_tan",
                    "sections": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
                    "boundary_conditions": [
                        {"boundary": "first_section", "condition": "tangent", "stretch": stretch_val},
                        {"boundary": "last_section", "condition": "tangent", "stretch": stretch_val},
                    ],
                }
            ]
        )
        bcs = ops_ok[0]["boundary_conditions"]
        assert bcs[0]["stretch"] == stretch_val and bcs[1]["stretch"] == stretch_val
        validated_stretches.append(stretch_val)

    # Confirm creo_dump_feature_tree on completed resident_panel feature returns -18 on Creo 10
    dump_sub = await server.creo_dump_feature_tree(model_id=mid_mb, feature="sl_3sec_guided")
    dump_jid = dump_sub.get("job_id")
    dump_final = (
        await server.creo_get_job(
            job_id=dump_jid,
            detail="full",
            section=None,
            limit=50,
            cursor=None,
            sections=None,
            wait_seconds=60,
            response_detail=None,
        )
        if dump_jid and dump_sub.get("status") in ("queued", "running")
        else dump_sub
    )
    dump_code = (dump_final.get("result") or {}).get("toolkit_code")
    assert dump_final.get("status") == "failed" and dump_code == -18, (
        f"Unexpected dump_tree result on completed Creo 10 blend: {dump_final}"
    )

    # Confirm resident_panel rejects boundary_conditions pre-submission (0 new jobs)
    before_jobs = await _job_count()
    rp_bc_rejected = False
    try:
        await server.creo_surface_loft(
            model_id=mid_mb,
            expected_revision=res_mb["revision"],
            label="sl_rp_tan",
            sections=[
                {"label": "sk_s1", "open_confirmed": True},
                {"label": "sk_s2", "open_confirmed": True},
            ],
            boundary_conditions=[{"boundary": "first_section", "condition": "tangent", "stretch": 1.5}],
            creation_route="resident_panel",
        )
    except Exception as exc:
        if "boundary_conditions" in str(exc) and "resident_panel" in str(exc):
            rp_bc_rejected = True
    assert rp_bc_rejected, "Expected resident_panel to refuse boundary_conditions pre-submission"

    # Confirm element_tree refuses on Creo 10 (release_numeric=42) pre-submission (0 new jobs)
    et_rejected = False
    try:
        await server.creo_surface_loft(
            model_id=mid_mb,
            expected_revision=res_mb["revision"],
            label="sl_et_tan",
            sections=["sk_s1", "sk_s2"],
            creation_route="element_tree",
        )
    except Exception as exc:
        if "release_numeric=42" in str(exc) or "element_tree" in str(exc):
            et_rejected = True
    assert et_rejected, "Expected element_tree to fail closed on Creo 10 release_numeric=42"
    after_jobs = await _job_count()
    assert after_jobs == before_jobs, f"Expected 0 new jobs on refusals, got {after_jobs - before_jobs}"
    print(
        f"[PASS] S1b_tangent_stretch_and_creo10_boundary: stretches={validated_stretches} ok, "
        f"dump_tree_toolkit_code={dump_code}, rp_bc_rejected=True, et_rejected=True, new_jobs=0"
    )

    return (
        {
            "job_2sec_free": res_free["job_id"],
            "area_2sec_free_mm2": round(area_free, 3),
            "job_2sec_guided": res_g2["job_id"],
            "area_2sec_guided_mm2": round(area_g2, 3),
            "guide_area_delta_mm2": round(area_g2 - area_free, 3),
            "job_3sec_guided": res_mb["job_id"],
            "model_3sec_guided": mid_mb,
            "feature_id_3sec_guided": op_mb.get("feature_id"),
            "quilt_id_3sec_guided": op_mb.get("quilt_id"),
            "area_3sec_guided_mm2": round(area_mb, 3),
            "precheck_blocking": False,
            "tangent_stretches_validated": validated_stretches,
            "creo10_dump_tree_job": dump_final.get("job_id"),
            "creo10_dump_tree_toolkit_code": dump_code,
            "resident_panel_boundary_conditions_refused": rp_bc_rejected,
            "element_tree_release42_refused": et_rejected,
        },
        mid_mb,
        area_mb,
    )


async def _scenario_2_curvature_and_solidify(mid_mb: str, area_mb: float) -> dict[str, Any]:
    # Measure principal curvature on the resident_panel multi-boundary quilt (face index 0)
    curv_sub = await server.creo_measure_surface_curvature(
        model_id=mid_mb,
        target={"kind": "quilt_feature", "label": "sl_3sec_guided"},
        faces=[0],
        samples_per_direction=12,
        include_samples=False,
    )
    if curv_sub.get("status") in ("queued", "running"):
        curv_final = await _wait_job(curv_sub, "S2_surface_curvature", detail="full", sections=None)
    elif "faces" in curv_sub:
        curv_final = curv_sub
    else:
        curv_final = await _wait_job(curv_sub, "S2_surface_curvature", detail="full", sections=None)
    curv_op = curv_final if "faces" in curv_final else _get_op(curv_final, "surface_curvature")
    if not curv_op.get("faces"):
        curv_full = await server.creo_get_job(
            job_id=curv_final["job_id"],
            detail="full",
            section="operations_result",
            limit=50,
            cursor=None,
            sections=None,
            wait_seconds=10,
            response_detail=None,
        )
        curv_op = _get_op(curv_full, "surface_curvature")
    face_summaries = curv_op.get("faces") or []
    summary = (
        (face_summaries[0].get("summary") or face_summaries[0]) if face_summaries else None
    ) or curv_op.get("summary") or {}
    max_k = summary.get("max_abs_curvature_per_mm")
    min_r = summary.get("min_curvature_radius_mm")
    assert isinstance(max_k, (int, float)) and max_k > 0.0, (
        f"Expected positive max_abs_curvature_per_mm, got: {json.dumps(curv_op, ensure_ascii=False)[:800]}"
    )
    assert isinstance(min_r, (int, float)) and min_r > 0.0, (
        f"Expected positive min_curvature_radius_mm, got: {summary}"
    )

    # Thicken 2.0 mm symmetric to solidify the boundary blend quilt
    res_th = await _run_plan(
        "S2_thicken_solidify",
        [
            {
                "op": "thicken",
                "label": "th_mb",
                "reference": {"kind": "quilt_feature", "label": "sl_3sec_guided"},
                "thickness": 2.0,
                "side": "symmetric",
            }
        ],
        model_id=mid_mb,
        detail="compact",
        sections=["operations"],
    )
    th_op = _get_op(res_th, "thicken")
    vol_after = float(
        th_op.get("volume_after_mm3") or (res_th.get("result") or {}).get("volume_mm3") or 0.0
    )
    expected_vol = area_mb * 2.0
    rel_err = abs(vol_after - expected_vol) / expected_vol if expected_vol > 0 else 1.0
    assert vol_after > 3000.0 and rel_err < 0.05, (
        f"Unexpected thickened volume: got={vol_after:.2f}, expected~{expected_vol:.2f} (rel_err={rel_err:.4f})"
    )
    print(
        f"[PASS] S2_curvature_and_solidify: curv_job={curv_final['job_id']} "
        f"max_abs_k={max_k:.5f}/mm min_R={min_r:.3f} mm | "
        f"thicken_job={res_th['job_id']} V={vol_after:.2f} mm3 (area*2={expected_vol:.2f}) reloaded=True"
    )
    return {
        "curvature_job_id": curv_final["job_id"],
        "max_abs_curvature_per_mm": round(float(max_k), 6),
        "min_curvature_radius_mm": round(float(min_r), 4),
        "sample_count": summary.get("sample_count"),
        "thicken_job_id": res_th["job_id"],
        "solidified_volume_mm3": round(vol_after, 3),
        "expected_area_x2_mm3": round(expected_vol, 3),
        "volume_rel_err": round(rel_err, 5),
        "saved_file_reloaded_and_verified": True,
    }


async def _scenario_3_g2_curvature_fail_closed(mid_mb: str) -> dict[str, Any]:
    insp = await server.creo_inspect_model(model_id=mid_mb, include_summary=True)
    rev = insp["revision"]
    before_jobs = await _job_count()

    cases = [
        (
            "curvature_g2",
            [{"boundary": "first_section", "condition": "curvature"}],
            "curvature",
        ),
        (
            "normal_unmeasured",
            [{"boundary": "first_section", "condition": "normal"}],
            "normal",
        ),
        (
            "guide_tangent_unmeasured",
            [{"boundary": "first_guide", "condition": "tangent"}],
            "guide",
        ),
        (
            "stretch_zero",
            [{"boundary": "first_section", "condition": "tangent", "stretch": 0.0}],
            "stretch",
        ),
        (
            "stretch_above_5",
            [{"boundary": "first_section", "condition": "tangent", "stretch": 5.5}],
            "stretch",
        ),
    ]
    results: dict[str, str] = {}
    for label, bcs, expected_token in cases:
        schema_rejected = False
        try:
            validate_operations(
                [
                    {
                        "op": "surface_loft",
                        "label": "sl_bad",
                        "sections": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
                        "guides": [{"kind": "edge", "id": 12}, {"kind": "edge", "id": 13}],
                        "boundary_conditions": bcs,
                    }
                ]
            )
        except ValidationError as exc:
            msg = str(exc)
            assert expected_token.lower() in msg.lower(), (
                f"{label} message missing {expected_token!r}: {msg}"
            )
            schema_rejected = True
            results[label] = msg.splitlines()[0][:180]
        assert schema_rejected, f"validate_operations should have rejected {label}"

    # Also test public MCP entry point creo_surface_loft for G2 curvature (with float stretch check!)
    mcp_g2_rejected = False
    try:
        await server.creo_surface_loft(
            model_id=mid_mb,
            expected_revision=rev,
            label="sl_mcp_g2",
            sections=[{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
            boundary_conditions=[{"boundary": "first_section", "condition": "curvature"}],
        )
    except Exception as exc:
        msg = str(exc)
        assert "curvature" in msg.lower() and ("90 deg" in msg.lower() or "not available" in msg.lower()), (
            f"Unexpected MCP G2 rejection message: {msg}"
        )
        mcp_g2_rejected = True
    assert mcp_g2_rejected, "Expected creo_surface_loft to reject G2 curvature pre-submission"

    # Also confirm float stretch survives creo_surface_loft Pydantic arg check (fixed dict[str, Any])
    mcp_float_stretch_bad_rejected = False
    try:
        await server.creo_surface_loft(
            model_id=mid_mb,
            expected_revision=rev,
            label="sl_mcp_stretch",
            sections=[{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
            boundary_conditions=[{"boundary": "first_section", "condition": "tangent", "stretch": 6.0}],
        )
    except Exception as exc:
        msg = str(exc)
        assert "stretch" in msg.lower() or "less_than_equal" in msg.lower(), (
            f"Unexpected float stretch rejection: {msg}"
        )
        mcp_float_stretch_bad_rejected = True
    assert mcp_float_stretch_bad_rejected, "Expected float stretch=6.0 to fail domain validation"

    after_jobs = await _job_count()
    assert after_jobs == before_jobs, f"Fail-Closed refusals created {after_jobs - before_jobs} job(s)"
    print(
        f"[PASS] S3_g2_fail_closed: all {len(cases)} schema cases + MCP G2 + MCP float stretch "
        f"rejected pre-submission, new_jobs=0"
    )
    return {
        "schema_refusals": list(results.keys()),
        "curvature_message": results["curvature_g2"],
        "mcp_g2_curvature_rejected": mcp_g2_rejected,
        "mcp_float_stretch_accepted_by_signature": mcp_float_stretch_bad_rejected,
        "new_jobs_created": after_jobs - before_jobs,
    }


async def main() -> int:
    report: dict[str, Any] = {"run_tag": RUN_TAG}
    report["callback"] = await _verify_callback_ready()
    s1, mid_mb, area_mb = await _scenario_1_multiboundary_and_boundary_conditions()
    report["scenario_1"] = s1
    report["scenario_2"] = await _scenario_2_curvature_and_solidify(mid_mb, area_mb)
    report["scenario_3"] = await _scenario_3_g2_curvature_fail_closed(mid_mb)

    out_path = ROOT / "build" / "feat101_resident_panel_live_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n=== FEAT-101 RESIDENT PANEL LIVE REPORT ===")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"report={out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
