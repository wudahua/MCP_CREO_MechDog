"""Creo 10 live verification for v0.110.0 Phase 2 (FEAT-114, FEAT-098, FEAT-101, FEAT-094)."""

from __future__ import annotations

import asyncio
import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.loft_append import (  # noqa: E402
    CallbackFreeLoftLimitError,
    append_loft_callback_free,
    validate_callback_free_loft_limits,
)


async def _wait_job(sub: dict, name: str, *, detail: str = "summary", timeout: int = 180) -> dict:
    if not isinstance(sub, dict):
        raise AssertionError(f"{name} rejected: {sub}")
    job_id = sub.get("job_id")
    if sub.get("status") == "running" and job_id:
        final = await server.creo_get_job(job_id=job_id, detail=detail, wait_seconds=timeout)
    else:
        final = sub
    assert final.get("status") == "succeeded", (
        f"{name} failed: {json.dumps(final, ensure_ascii=False)[:1000]}"
    )
    await asyncio.sleep(0.4)
    return final


async def _run_plan(
    name: str,
    ops: list[dict],
    *,
    model_name: str | None = None,
    model_id: str | None = None,
    detail: str = "summary",
    verify_mode: str = "final_reload",
) -> dict:
    with tempfile.TemporaryDirectory() as td:
        pf = Path(td) / f"{model_name or 'plan'}.json"
        pf.write_text(json.dumps(ops, ensure_ascii=False), encoding="utf-8")
        kwargs: dict = {
            "plan_file": str(pf),
            "verify_mode": verify_mode,
            "response_detail": detail,
            "wait_seconds": 30,
        }
        if model_id is not None:
            kwargs["model_id"] = model_id
            insp = await server.creo_inspect_model(model_id=model_id, include_summary=True)
            if isinstance(insp, dict) and insp.get("revision") is not None:
                kwargs["expected_revision"] = insp["revision"]
        else:
            kwargs["model_name"] = model_name
            kwargs["replace_if_exists"] = True
        sub = await server.creo_execute_plan(**kwargs)
    final = await _wait_job(sub, name, detail=detail)
    res = final.get("result") or {}
    if verify_mode == "final_reload":
        assert res.get("saved_file_reloaded_and_verified") is True, f"{name} not reloaded/verified"
    vol = res.get("volume_mm3")
    vol_s = f"{vol:.2f}" if isinstance(vol, (int, float)) else "N/A"
    print(
        f"[PASS] {name}: job_id={final['job_id']} model_id={final.get('model_id')} "
        f"V={vol_s} mm3 reloaded={res.get('saved_file_reloaded_and_verified')}"
    )
    return final


async def _verify_feat114() -> dict:
    """FEAT-114: 2D analytic line+arc outer-loop union + orphan companion datum cleanup."""
    # Part A: Overlapping rectangle [0,20]x[-5,5] + circle center=(20,0), r=8 -> depth=10
    # Analytic area = rect(20*10=200) + circle(pi*64) - left_cap_inside_rect
    # Circle intersects x=20 at y=+-8, and y=+-5 at x=20 - sqrt(64-25) = 20 - sqrt(39)
    # Wait: the rectangle ends at x=20, so the overlap is the left half of the circle clipped to |y|<=5.
    # Half-angle alpha = asin(5/8). Area inside both = 2 * [0.5*64*alpha + 0.5*5*sqrt(39)] ?
    # Exact integral of sqrt(64 - y^2) dy from -5 to 5:
    #   = [0.5*y*sqrt(64-y^2) + 32*asin(y/8)]_{-5}^{5} = 5*sqrt(39) + 64*asin(5/8)
    overlap_lug = 5.0 * math.sqrt(39.0) + 64.0 * math.asin(5.0 / 8.0)
    expected_lug_area = 200.0 + math.pi * 64.0 - overlap_lug
    expected_lug_vol = expected_lug_area * 10.0

    res_lug = await _run_plan(
        "FEAT-114a lug_circle_rect_union",
        [
            {
                "op": "sketch",
                "label": "sk_lug",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [0.0, -5.0], "max": [20.0, 5.0]},
                    {"type": "circle", "name": "c1", "center": [20.0, 0.0], "radius": 8.0},
                ],
            },
            {"op": "extrude", "label": "ext_lug", "sketch": "sk_lug", "mode": "add", "depth": 10.0},
        ],
        model_name="p2_feat114_lug",
    )
    lug_vol = float((res_lug.get("result") or {}).get("volume_mm3") or 0.0)
    lug_err = abs(lug_vol - expected_lug_vol) / expected_lug_vol
    assert lug_err < 1e-3, f"lug vol mismatch: got={lug_vol:.3f} exp={expected_lug_vol:.3f}"

    # Part B: Two overlapping circles center=(-6,0) and (6,0), r=10 -> depth=10
    # Lens area = 2 * (r^2 * acos(d/(2r)) - (d/2)*sqrt(r^2 - (d/2)^2)) where d=12, r=10
    lens = 2.0 * (100.0 * math.acos(0.6) - 6.0 * 8.0)
    expected_fig8_vol = (2.0 * math.pi * 100.0 - lens) * 10.0
    res_fig8 = await _run_plan(
        "FEAT-114b two_circles_union",
        [
            {
                "op": "sketch",
                "label": "sk_fig8",
                "plane": "XY",
                "entities": [
                    {"type": "circle", "name": "c1", "center": [-6.0, 0.0], "radius": 10.0},
                    {"type": "circle", "name": "c2", "center": [6.0, 0.0], "radius": 10.0},
                ],
            },
            {
                "op": "extrude",
                "label": "ext_fig8",
                "sketch": "sk_fig8",
                "mode": "add",
                "depth": 10.0,
            },
        ],
        model_name="p2_feat114_fig8",
    )
    fig8_vol = float((res_fig8.get("result") or {}).get("volume_mm3") or 0.0)
    fig8_err = abs(fig8_vol - expected_fig8_vol) / expected_fig8_vol
    assert fig8_err < 1e-3, f"fig8 vol mismatch: got={fig8_vol:.3f} exp={expected_fig8_vol:.3f}"

    # Part C: Companion datum plane auto-cleanup on feature_state(action="delete")
    # Create base + dp_orphan (only used by sk_orphan/ext_orphan) + dp_shared (used by two extrudes).
    res_build = await _run_plan(
        "FEAT-114c datum_cleanup_setup",
        [
            {
                "op": "sketch",
                "label": "sk_base",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r0", "min": [-20.0, -20.0], "max": [20.0, 20.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_base",
                "sketch": "sk_base",
                "mode": "add",
                "depth": 5.0,
            },
            {
                "op": "datum_plane",
                "label": "dp_orphan",
                "reference": {"kind": "datum_plane", "axis": "z"},
                "offset": 15.0,
            },
            {
                "op": "sketch",
                "label": "sk_orphan",
                "plane": {"kind": "datum_feature", "label": "dp_orphan"},
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-5.0, -5.0], "max": [5.0, 5.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_orphan",
                "sketch": "sk_orphan",
                "mode": "add",
                "depth": 5.0,
                "new_body": True,
            },
            {
                "op": "datum_plane",
                "label": "dp_shared",
                "reference": {"kind": "datum_plane", "axis": "z"},
                "offset": 30.0,
            },
            {
                "op": "sketch",
                "label": "sk_sh_a",
                "plane": {"kind": "datum_feature", "label": "dp_shared"},
                "entities": [
                    {"type": "rectangle", "name": "r2", "min": [-15.0, -5.0], "max": [-5.0, 5.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_sh_a",
                "sketch": "sk_sh_a",
                "mode": "add",
                "depth": 5.0,
                "new_body": True,
            },
            {
                "op": "sketch",
                "label": "sk_sh_b",
                "plane": {"kind": "datum_feature", "label": "dp_shared"},
                "entities": [
                    {"type": "rectangle", "name": "r3", "min": [5.0, -5.0], "max": [15.0, 5.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_sh_b",
                "sketch": "sk_sh_b",
                "mode": "add",
                "depth": 5.0,
                "new_body": True,
            },
        ],
        model_name="p2_feat114_datum_cleanup",
    )
    mid = res_build["model_id"]
    # Delete ext_orphan + sk_orphan (dp_orphan becomes orphan -> must be auto-cleaned)
    # and delete ext_sh_a + sk_sh_a (dp_shared is STILL used by sk_sh_b -> must be PRESERVED).
    res_del = await _run_plan(
        "FEAT-114c datum_cleanup_delete",
        [
            {
                "op": "feature_state",
                "action": "delete",
                "targets": ["ext_orphan", "sk_orphan", "ext_sh_a", "sk_sh_a"],
                "clean_orphan_datums": True,
            }
        ],
        model_id=mid,
    )
    insp_after = await server.creo_inspect_model(
        model_id=mid, detail="full", section="features", limit=100
    )
    feats = (insp_after.get("data") or {}).get("features") or insp_after.get("features") or []
    feat_names = [f.get("name", "") for f in feats]
    # Check dp_orphan removed and dp_shared preserved
    has_dp_orphan = any("DP_ORPHAN" in n.upper() for n in feat_names)
    has_dp_shared = any("DP_SHARED" in n.upper() for n in feat_names)
    assert not has_dp_orphan, f"dp_orphan was not cleaned! features={feat_names}"
    assert has_dp_shared, f"dp_shared was mistakenly deleted! features={feat_names}"
    print(
        f"[PASS] FEAT-114c datum cleanup verified: dp_orphan_removed=True, "
        f"dp_shared_preserved=True, remaining_features={len(feat_names)}"
    )
    return {
        "lug_vol_mm3": round(lug_vol, 3),
        "lug_rel_err": round(lug_err, 6),
        "fig8_vol_mm3": round(fig8_vol, 3),
        "fig8_rel_err": round(fig8_err, 6),
        "dp_orphan_removed": not has_dp_orphan,
        "dp_shared_preserved": has_dp_shared,
        "delete_job_id": res_del["job_id"],
    }


async def _verify_feat098() -> dict:
    """FEAT-098: Associative feature mirror + creo_set_dimensions parametric update."""
    # Base plate: 80x40x5 = 16000 mm3
    # Source boss on +X side: [15, 25] x [-5, 5] = 10x10, depth=12 -> 1200 mm3
    # Associative mirror across YZ (axis='x') -> mirrored boss on -X side: 1200 mm3
    # Total initial volume = 16000 + 2400 = 18400 mm3
    res_init = await _run_plan(
        "FEAT-098 associative_mirror_create",
        [
            {
                "op": "sketch",
                "label": "sk_plate",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r0", "min": [-40.0, -20.0], "max": [40.0, 20.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_plate",
                "sketch": "sk_plate",
                "mode": "add",
                "depth": 5.0,
            },
            {
                "op": "sketch",
                "label": "sk_boss",
                "plane": "XY",
                "offset": 5.0,
                "entities": [
                    {"type": "rectangle", "name": "rb", "min": [15.0, -5.0], "max": [25.0, 5.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_boss",
                "sketch": "sk_boss",
                "mode": "add",
                "depth": 12.0,
            },
            {
                "op": "mirror",
                "label": "mir_boss",
                "plane": {"kind": "datum_plane", "axis": "x"},
                "references": [{"kind": "feature", "label": "ext_boss"}],
                "associative": True,
            },
        ],
        model_name="p2_feat098_assoc_mirror",
    )
    mid = res_init["model_id"]
    vol_before = float((res_init.get("result") or {}).get("volume_mm3") or 0.0)
    assert abs(vol_before - 18400.0) < 5.0, f"init vol expected 18400, got {vol_before}"

    # Inspect features and dimensions to find ext_boss depth (value == 12.0)
    insp_f = await server.creo_inspect_model(
        model_id=mid, detail="full", section="features", limit=100
    )
    feats = (insp_f.get("data") or {}).get("features") or insp_f.get("features") or []
    boss_feat_id = None
    for f in feats:
        if (f.get("name") or "").upper() == "EXT_BOSS":
            boss_feat_id = f.get("id")
            break
    assert boss_feat_id is not None, f"EXT_BOSS feature not found: {feats}"

    insp_d = await server.creo_inspect_model(
        model_id=mid, detail="full", section="dimensions", limit=100
    )
    dims = (insp_d.get("data") or {}).get("dimensions") or insp_d.get("dimensions") or []
    depth_sym = None
    for d in dims:
        if d.get("feature_id") == boss_feat_id and abs(float(d.get("value", -1.0)) - 12.0) < 1e-3:
            depth_sym = d.get("symbol")
            break
    assert depth_sym is not None, f"EXT_BOSS depth=12.0 dim not found in {dims}"

    # Edit source boss depth from 12.0 -> 24.0 via creo_set_dimensions
    # If associative relations work, BOTH source and mirrored boss become 24.0 mm!
    # New volume = 16000 + 2 * (10 * 10 * 24) = 20800 mm3
    sub_edit = await server.creo_set_dimensions(
        model_id=mid,
        values=[{"feature": "ext_boss", "symbol": depth_sym, "value": 24.0}],
        expected_revision=insp_f.get("revision"),
    )
    final_edit = await _wait_job(sub_edit, "FEAT-098 set_dimensions 12->24", detail="summary")
    res_edit = final_edit.get("result") or {}
    assert res_edit.get("saved_file_reloaded_and_verified") is True
    mp = await server.creo_get_mass_properties(model_id=mid)
    mp_data = mp.get("mass_properties") or mp.get("result") or mp
    vol_after = float(
        res_edit.get("volume_mm3") or mp_data.get("volume_mm3") or mp.get("volume_mm3") or 0.0
    )
    cg = (
        mp_data.get("center_of_gravity_mm")
        or mp_data.get("cog_mm")
        or mp.get("center_of_gravity_mm")
        or [0.0, 0.0, 0.0]
    )
    cg_x = float(cg[0]) if isinstance(cg, list) and cg else 999.0
    assert abs(vol_after - 20800.0) < 5.0, (
        f"associative mirror did not follow! expected 20800.0, got {vol_after:.2f}"
    )
    assert abs(cg_x) < 1e-2, f"symmetry broken after dim edit! cg_x={cg_x}"
    print(
        f"[PASS] FEAT-098 associative mirror: {depth_sym} 12->24 mm, "
        f"V={vol_before:.1f}->{vol_after:.1f} mm3 (both sides updated!), cg_x={cg_x:.4f} mm"
    )
    return {
        "depth_symbol": depth_sym,
        "vol_before_mm3": round(vol_before, 2),
        "vol_after_mm3": round(vol_after, 2),
        "cg_x_mm": round(cg_x, 5),
        "reloaded_and_verified": True,
    }


async def _verify_feat101() -> dict:
    """FEAT-101: Boundary Blend surface_loft continuity + curvature check + solidify."""
    cb = await server.creo_callback_status()
    readiness = cb.get("readiness") if isinstance(cb, dict) else "unknown"
    print(f"[INFO] FEAT-101 callback_status readiness={readiness}")

    if readiness == "ready":
        res_loft = await _run_plan(
            "FEAT-101 boundary_blend_resident_panel_and_thicken",
            [
                {
                    "op": "sketch",
                    "label": "sk_s1",
                    "plane": "XY",
                    "offset": 0.0,
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a1",
                            "three_points": [[-20.0, 0.0], [0.0, 8.0], [20.0, 0.0]],
                        }
                    ],
                },
                {
                    "op": "sketch",
                    "label": "sk_s2",
                    "plane": "XY",
                    "offset": 30.0,
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a2",
                            "three_points": [[-15.0, 0.0], [0.0, 12.0], [15.0, 0.0]],
                        }
                    ],
                },
                {
                    "op": "surface_loft",
                    "label": "sl_blend",
                    "creation_route": "resident_panel",
                    "sections": ["sk_s1", "sk_s2"],
                    "interpolation": "smooth",
                },
                {
                    "op": "thicken",
                    "label": "th_blend",
                    "reference": {"kind": "quilt_feature", "label": "sl_blend"},
                    "thickness": 2.0,
                },
            ],
            model_name="p2_feat101_blend",
        )
        vol = float((res_loft.get("result") or {}).get("volume_mm3") or 0.0)
        assert vol > 100.0
        mid_101 = res_loft["model_id"]
        insp_s = await server.creo_inspect_model(
            model_id=mid_101, detail="full", section="surfaces", limit=20
        )
        surfs = (insp_s.get("data") or {}).get("surfaces") or insp_s.get("surfaces") or []
        curv_checked = False
        if surfs:
            sid = surfs[0]["id"]
            curv = await server.creo_measure_surface_curvature(
                model_id=mid_101,
                surface={"kind": "surface", "id": sid},
            )
            curv_checked = isinstance(curv, dict) and bool(curv)
        return {
            "callback_readiness": readiness,
            "route_tested": "resident_panel",
            "thickened_blend_vol_mm3": round(vol, 2),
            "curvature_measured": curv_checked,
            "reloaded_and_verified": True,
        }

    # Resident callback not loaded: verify Fail-Closed guard on Creo 10 element_tree
    # AND live-verify surface sweep + creo_measure_surface_curvature + thicken solidify!
    refused_ok = False
    try:
        await _run_plan(
            "FEAT-101 fail_closed_check",
            [
                {
                    "op": "sketch",
                    "label": "sk_fc1",
                    "plane": "XY",
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a1",
                            "three_points": [[-10.0, 0.0], [0.0, 4.0], [10.0, 0.0]],
                        }
                    ],
                },
                {
                    "op": "sketch",
                    "label": "sk_fc2",
                    "plane": "XY",
                    "offset": 20.0,
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a2",
                            "three_points": [[-10.0, 0.0], [0.0, 6.0], [10.0, 0.0]],
                        }
                    ],
                },
                {
                    "op": "surface_loft",
                    "label": "sl_fc",
                    "sections": ["sk_fc1", "sk_fc2"],
                    "interpolation": "smooth",
                },
            ],
            model_name="p2_feat101_fc",
        )
    except Exception as exc:
        if "resident_panel" in str(exc) or "element_tree" in str(exc):
            refused_ok = True
    assert refused_ok, "Expected Creo 10 element_tree surface_loft to fail closed"

    res_surf = await _run_plan(
        "FEAT-101 freeform_surface_quilt",
        [
            {
                "op": "sketch",
                "label": "sk_arc",
                "plane": "XY",
                "entities": [
                    {
                        "type": "arc",
                        "name": "a1",
                        "three_points": [[-20.0, 0.0], [0.0, 10.0], [20.0, 0.0]],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "quilt_arc",
                "sketch": "sk_arc",
                "mode": "surface",
                "depth": 30.0,
            },
        ],
        model_name="p2_feat101_surf_curv",
    )
    mid_101 = res_surf["model_id"]
    insp_s = await server.creo_inspect_model(
        model_id=mid_101, detail="full", section="surfaces", limit=20
    )
    surfs = (insp_s.get("data") or {}).get("surfaces") or insp_s.get("surfaces") or []
    curv_checked = False
    if surfs:
        sid = surfs[0]["id"]
        curv = await server.creo_measure_surface_curvature(
            model_id=mid_101,
            target={"kind": "quilt_feature", "label": "quilt_arc"},
            faces=[{"kind": "surface", "id": sid}],
        )
        curv_checked = isinstance(curv, dict) and bool(curv)
        print(f"[PASS] FEAT-101 Fail-Closed guard + surface curvature (sid={sid}) measured")
    res_th = await _run_plan(
        "FEAT-101 freeform_surface_thicken",
        [
            {
                "op": "thicken",
                "label": "th_arc",
                "reference": {"kind": "quilt_feature", "label": "quilt_arc"},
                "thickness": 2.0,
            },
        ],
        model_id=mid_101,
    )
    vol = float((res_th.get("result") or {}).get("volume_mm3") or 0.0)
    assert vol > 1000.0
    return {
        "callback_readiness": readiness,
        "fail_closed_guard_verified": refused_ok,
        "thickened_surface_vol_mm3": round(vol, 2),
        "curvature_measured": curv_checked,
        "reloaded_and_verified": True,
    }


async def _verify_feat094() -> dict:
    """FEAT-094: Callback-free 7-section smooth loft append onto an existing solid part."""
    # Verify Fail-Closed limits first
    try:
        validate_callback_free_loft_limits(
            [{"offset": float(i * 5), "entities": []} for i in range(9)], interpolation="smooth"
        )
        raise AssertionError("9 smooth sections should have failed closed")
    except CallbackFreeLoftLimitError as exc:
        assert exc.code == "LOFT_CALLBACK_FREE_LIMIT_EXCEEDED"

    # Build an existing solid base block: 60x60x10 = 36000 mm3
    res_base = await _run_plan(
        "FEAT-094 base_block",
        [
            {
                "op": "sketch",
                "label": "sk_base",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r0", "min": [-30.0, -30.0], "max": [30.0, 30.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_base",
                "sketch": "sk_base",
                "mode": "add",
                "depth": 10.0,
            },
        ],
        model_name="p2_feat094_existing_part",
    )
    base_mid = res_base["model_id"]
    base_vol = float((res_base.get("result") or {}).get("volume_mm3") or 0.0)
    assert abs(base_vol - 36000.0) < 5.0

    # Append a 7-section smooth loft (Z=8..68, overlapping base top Z=10 by 2mm for clean boolean union)
    radii = [18.0, 15.0, 13.0, 12.0, 13.0, 15.0, 10.0]
    sections = [
        {
            "offset": 8.0 + i * 10.0,
            "entities": [{"type": "circle", "name": f"c{i}", "center": [0.0, 0.0], "radius": r}],
        }
        for i, r in enumerate(radii)
    ]
    append_res = await append_loft_callback_free(
        target_model_id=base_mid,
        sections=sections,
        interpolation="smooth",
        mode="add",
        label="loft7_append",
        wait_seconds=40,
    )
    assert append_res["status"] == "succeeded", f"append failed: {append_res}"
    assert append_res["section_count"] == 7
    assert append_res["saved_file_reloaded_and_verified"] is True
    final_vol = float(append_res.get("volume_after_mm3") or 0.0)
    assert final_vol > base_vol + 10000.0, (
        f"final volume {final_vol} did not increase meaningfully over base {base_vol}"
    )
    print(
        f"[PASS] FEAT-094 7-section callback-free loft append: "
        f"base={base_vol:.1f} -> final={final_vol:.1f} mm3 "
        f"(+{final_vol - base_vol:.1f} mm3), reloaded=True"
    )
    return {
        "base_vol_mm3": round(base_vol, 2),
        "final_vol_mm3": round(final_vol, 2),
        "added_vol_mm3": round(final_vol - base_vol, 2),
        "section_count": 7,
        "reloaded_and_verified": True,
    }


async def _ensure_creo_ready() -> None:
    st = await server.creo_startup_status(retry=True)
    for _ in range(90):
        if st.get("state") == "ready" and not st.get("coordinator_running"):
            return
        if st.get("state") in ("failed", "timed_out", "error"):
            raise AssertionError(f"Creo startup failed: {st}")
        await asyncio.sleep(1.0)
        st = await server.creo_startup_status(retry=False)
    raise AssertionError(f"Creo startup timed out: {st}")


async def main() -> None:
    await _ensure_creo_ready()
    report = {}
    report["feat114"] = await _verify_feat114()
    await asyncio.sleep(0.5)
    report["feat098"] = await _verify_feat098()
    await asyncio.sleep(0.5)
    report["feat101"] = await _verify_feat101()
    await asyncio.sleep(0.5)
    report["feat094"] = await _verify_feat094()
    print("\n=== PHASE 2 LIVE SUMMARY ===")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
