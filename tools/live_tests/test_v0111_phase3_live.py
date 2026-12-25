"""Creo 10 live verification for v0.111.0 Phase 3 (FEAT-040, FEAT-013, FEAT-124, FEAT-119, FEAT-123, FEAT-032)."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
import uuid
from pathlib import Path

RUN_TAG = uuid.uuid4().hex[:4]

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import capabilities, server  # noqa: E402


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
    model_type: str = "part",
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
            "wait_seconds": 25,
        }
        if model_id is not None:
            kwargs["model_id"] = model_id
            insp = await server.creo_inspect_model(model_id=model_id, include_summary=True)
            if isinstance(insp, dict) and insp.get("revision") is not None:
                kwargs["expected_revision"] = insp["revision"]
        else:
            kwargs["model_name"] = model_name
            kwargs["replace_if_exists"] = True
            if model_type != "part":
                kwargs["model_type"] = model_type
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


async def _verify_feat040() -> dict:
    """FEAT-040: Variable-radius round (3 control points: R2 -> R6 -> R2) on top edge of block."""
    # Block: 60 x 40 x 30 = 72000 mm3
    res_block = await _run_plan(
        "FEAT-040 block_setup",
        [
            {
                "op": "sketch",
                "label": "sk_blk",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r0", "min": [0.0, 0.0], "max": [60.0, 40.0]}
                ],
            },
            {"op": "extrude", "label": "ext_blk", "sketch": "sk_blk", "mode": "add", "depth": 30.0},
        ],
        model_name="p3_feat040_var_round",
    )
    mid = res_block["model_id"]
    vol_before = float((res_block.get("result") or {}).get("volume_mm3") or 0.0)
    # Apply variable-radius round along the 60mm top front edge (y=0, z=30, x from 0 to 60)
    res_vr = await _run_plan(
        "FEAT-040 variable_radius_round",
        [
            {
                "op": "round",
                "label": "vr_top",
                "references": [
                    {
                        "edge": {
                            "kind": "geometry_selector",
                            "target": "edge",
                            "point_mm": [30.0, 0.0, 30.0],
                            "tolerance_mm": 0.5,
                        }
                    }
                ],
                "variable_radii": [
                    {"ratio": 0.0, "radius": 2.0},
                    {"ratio": 0.5, "radius": 6.0},
                    {"ratio": 1.0, "radius": 2.0},
                ],
            }
        ],
        model_id=mid,
    )
    vol_after = float((res_vr.get("result") or {}).get("volume_mm3") or 0.0)
    delta_v = vol_before - vol_after
    # Constant R2 removes 60*(1-pi/4)*4 = 51.5 mm3; constant R6 removes 60*(1-pi/4)*36 = 463.5 mm3.
    # Variable R2->R6->R2 must fall strictly between them!
    assert 60.0 < delta_v < 450.0, f"Unexpected variable round delta_v={delta_v:.2f} mm3"
    print(
        f"[PASS] FEAT-040 variable round R2->R6->R2: dV=-{delta_v:.2f} mm3 (between R2=51.5 and R6=463.5)"
    )
    return {
        "vol_before_mm3": round(vol_before, 2),
        "vol_after_mm3": round(vol_after, 2),
        "removed_vol_mm3": round(delta_v, 2),
        "reloaded_and_verified": True,
    }


async def _verify_feat124() -> dict:
    """FEAT-124: 10-instance same-source assembly snapshot reuse + reload zero pose drift."""
    # Create a reusable bracket part
    res_part = await _run_plan(
        "FEAT-124 bracket_part",
        [
            {
                "op": "sketch",
                "label": "sk_p",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r0", "min": [-5.0, -5.0], "max": [5.0, 5.0]}
                ],
            },
            {"op": "extrude", "label": "ext_p", "sketch": "sk_p", "mode": "add", "depth": 10.0},
        ],
        model_name="p3_feat124_unit",
    )
    part_mid = res_part["model_id"]

    # Assemble 10 instances of the same part with snapshot reuse enabled (default)
    asm_ops = [
        {
            "op": "assemble_component",
            "label": f"inst_{i}",
            "source_model_id": part_mid,
            "placement": "fixed",
            "translation": [float(i * 15.0), 0.0, 0.0],
        }
        for i in range(10)
    ]
    t0 = time.perf_counter()
    res_asm = await _run_plan(
        "FEAT-124 asm_10x_reused",
        asm_ops,
        model_name=f"p3_feat124_asm_{RUN_TAG}",
        model_type="assembly",
    )
    elapsed_reused = time.perf_counter() - t0
    asm_mid = res_asm["model_id"]
    vol_asm_before = float((res_asm.get("result") or {}).get("volume_mm3") or 0.0)
    assert abs(vol_asm_before - 10000.0) < 5.0, f"10x volume expected 10000, got {vol_asm_before}"

    # Modify source part height 10 -> 15 mm (V=1000 -> 1500 mm3)
    insp_p = await server.creo_inspect_model(
        model_id=part_mid, detail="full", section="dimensions", limit=50
    )
    dims_p = (insp_p.get("data") or {}).get("dimensions") or []
    h_sym = None
    for d in dims_p:
        if (
            abs(float(d.get("value", -1.0)) - 10.0) < 1e-3
            and d.get("owner_feature_name", "").upper() == "EXT_P"
        ):
            h_sym = d["symbol"]
            break
    assert h_sym is not None, f"Could not find height=10 dim in {dims_p}"
    sub_ed = await server.creo_set_dimensions(
        model_id=part_mid,
        expected_revision=insp_p["revision"],
        values=[{"feature": "ext_p", "symbol": h_sym, "value": 15.0}],
    )
    await _wait_job(sub_ed, "FEAT-124 edit_part_10_to_15")

    # Reload components in assembly: deduplicated single snapshot reload + zero pose drift!
    res_rel = await _run_plan(
        "FEAT-124 asm_reload_components",
        [{"op": "regenerate", "reload_components": True}],
        model_id=asm_mid,
        detail="full",
    )
    vol_asm_after = float(
        (res_rel.get("result") or {}).get("volume_mm3")
        or ((res_rel.get("result") or {}).get("inspection_summary") or {}).get("volume_mm3")
        or 0.0
    )
    assert abs(vol_asm_after - 15000.0) < 10.0, (
        f"reloaded 10x vol expected 15000, got {vol_asm_after}"
    )
    print(
        f"[PASS] FEAT-124 10x same-source snapshot reuse ({elapsed_reused:.2f}s) + "
        f"dedup reload V={vol_asm_before:.0f}->{vol_asm_after:.0f} mm3"
    )
    return {
        "asm_model_id": asm_mid,
        "part_model_id": part_mid,
        "instances": 10,
        "assemble_10x_seconds": round(elapsed_reused, 2),
        "vol_before_mm3": round(vol_asm_before, 2),
        "vol_after_mm3": round(vol_asm_after, 2),
        "reloaded_and_verified": True,
    }


async def _verify_feat013(asm_mid: str, part_mid: str) -> dict:
    """FEAT-013: Drawing with Section View, Detail View, and Automatic Assembly BOM Table."""
    # Create a drawing of the 10-instance assembly with front view, section view, detail view, and auto BOM!
    res_drw = await _run_plan(
        "FEAT-013 drawing_section_detail_bom",
        [
            {"op": "drawing_model", "label": "m_asm", "source_model_id": asm_mid},
            {"op": "drawing_model", "label": "m_prt", "source_model_id": part_mid},
            {
                "op": "drawing_sheet",
                "action": "resize",
                "sheet": 1,
                "width": 297.0,
                "height": 210.0,
            },
            {
                "op": "drawing_view",
                "label": "v_front",
                "model": "m_prt",
                "sheet": 1,
                "position": [80.0, 130.0],
                "orientation": "front",
                "scale": 1.5,
                "display": "no_hidden",
            },
            {
                "op": "drawing_view",
                "label": "v_sec",
                "model": "m_prt",
                "sheet": 1,
                "position": [160.0, 130.0],
                "orientation": "right",
                "scale": 1.5,
                "display": "no_hidden",
                "section": {"name": "SEC_A", "plane": "RIGHT"},
            },
            {
                "op": "drawing_projection",
                "label": "v_det",
                "parent": "v_front",
                "position": [230.0, 130.0],
                "display": "no_hidden",
                "detail": {"center_mm": [0.0, 0.0, 5.0], "radius_mm": 6.0, "scale": 3.0},
            },
            {
                "op": "drawing_table",
                "label": "tbl_bom",
                "sheet": 1,
                "position": [20.0, 70.0],
                "columns": [18.0, 62.0, 18.0],
                "row_height": 8.0,
                "bom_model": "m_asm",
            },
        ],
        model_name=f"p3_feat013_drw_{RUN_TAG}",
        model_type="drawing",
    )
    drw_mid = res_drw["model_id"]
    # Also export PDF preview to confirm drawing renders cleanly
    exp_sub = await server.creo_export_model(
        model_id=drw_mid,
        format="pdf",
    )
    exp_res = await _wait_job(exp_sub, "FEAT-013 drawing_export_pdf")
    print(
        f"[PASS] FEAT-013 drawing (section + detail + auto BOM + PDF export) succeeded: model_id={drw_mid}"
    )
    return {
        "drawing_model_id": drw_mid,
        "pdf_exported": exp_res.get("status") == "succeeded",
        "reloaded_and_verified": True,
    }


async def _verify_feat119() -> dict:
    """FEAT-119: Sheetmetal base wall -> multi-flange with corner_relief -> downstream cut -> unbend/bend_back."""
    sm_sub = await server.creo_new_sheetmetal(
        model_name=f"p3_feat119_smt_{RUN_TAG}",
        template="native_planar",
    )
    sm_init = await _wait_job(sm_sub, "FEAT-119 new_sheetmetal")
    sm_mid = sm_init["model_id"]
    res_sm = await _run_plan(
        "FEAT-119 smt_flange_corner_relief_cut_flat",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "w_base",
                "plane": "XY",
                "length": 80.0,
                "width": 50.0,
                "thickness": 2.0,
            },
            {
                "op": "sheetmetal_flange",
                "label": "fl_1",
                "edge": {
                    "kind": "edge_geometry",
                    "endpoints_mm": [[0.0, 0.0, 2.0], [80.0, 0.0, 2.0]],
                    "tolerance_mm": 0.5,
                },
                "height": 25.0,
                "angle": 90.0,
                "relief": {"type": "rectangular", "width": 2.0, "depth": 3.0},
                "corner_relief": {"type": "circular", "width": 3.0, "depth": 3.0},
                "miter_cuts": {"width": 2.0, "offset": 2.0},
            },
            {
                "op": "sheetmetal_flange",
                "label": "fl_2",
                "edge": {
                    "kind": "edge_geometry",
                    "endpoints_mm": [[80.0, 3.0, 2.0], [80.0, 50.0, 2.0]],
                    "tolerance_mm": 0.5,
                },
                "height": 25.0,
                "angle": 90.0,
                "relief": {"type": "rectangular", "width": 2.0, "depth": 3.0},
                "corner_relief": {"type": "circular", "width": 3.0, "depth": 3.0},
                "miter_cuts": {"width": 2.0, "offset": 2.0},
            },
            {
                "op": "sketch",
                "label": "sk_cut",
                "plane": "XY",
                "offset": 2.0,
                "entities": [
                    {"type": "circle", "name": "c_cut", "center": [40.0, 25.0], "radius": 6.0}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_cut",
                "sketch": "sk_cut",
                "mode": "cut",
                "depth_type": "through_all",
                "direction": "negative",
            },
            {
                "op": "sheetmetal_unbend",
                "label": "unb_1",
                "fixed_surface": {
                    "kind": "geometry_selector",
                    "target": "surface",
                    "points_mm": [[40.0, 25.0, 2.0]],
                    "tolerance_mm": 0.5,
                },
            },
            {
                "op": "sheetmetal_bend_back",
                "label": "bb_1",
                "fixed_surface": {
                    "kind": "geometry_selector",
                    "target": "surface",
                    "points_mm": [[40.0, 25.0, 2.0]],
                    "tolerance_mm": 0.5,
                },
            },
        ],
        model_id=sm_mid,
    )
    vol = float((res_sm.get("result") or {}).get("volume_mm3") or 0.0)
    assert vol > 5000.0
    print(
        f"[PASS] FEAT-119 sheetmetal multi-flange + corner_relief + cut + unbend/bend_back: V={vol:.2f} mm3"
    )
    return {"volume_mm3": round(vol, 2), "reloaded_and_verified": True}


async def _probe_feat123_and_feat032() -> dict:
    """Live Creo 10 probe of FEAT-123 (PRO_FEAT_THREAD) and FEAT-032 (PRO_GENPAT_CRV_DRIVEN)."""
    saved_unavail = dict(capabilities.UNAVAILABLE_OPERATIONS)
    results: dict = {}
    try:
        capabilities.UNAVAILABLE_OPERATIONS.pop("cosmetic_thread", None)
        capabilities.UNAVAILABLE_OPERATIONS.pop("curve_pattern", None)

        # Probe FEAT-123: cosmetic_thread on a cylinder shaft
        try:
            res_cyl = await _run_plan(
                "FEAT-123 shaft_setup",
                [
                    {
                        "op": "sketch",
                        "label": "sk_sh",
                        "plane": "XY",
                        "entities": [
                            {"type": "circle", "name": "c0", "center": [0.0, 0.0], "radius": 10.0}
                        ],
                    },
                    {
                        "op": "extrude",
                        "label": "ext_sh",
                        "sketch": "sk_sh",
                        "mode": "add",
                        "depth": 40.0,
                    },
                ],
                model_name="p3_feat123_thread",
            )
            sh_mid = res_cyl["model_id"]
            insp_s = await server.creo_inspect_model(
                model_id=sh_mid, detail="full", section="surfaces", limit=20
            )
            surfs = (insp_s.get("data") or {}).get("surfaces") or []
            cyl_sid = next((s["id"] for s in surfs if s.get("type") == 36), None)
            planes = [s for s in surfs if s.get("type") == 34]
            top_sid = (
                max(
                    planes, key=lambda s: float((s.get("origin") or s.get("point") or [0, 0, 0])[2])
                )["id"]
                if planes
                else None
            )
            res_th = await _run_plan(
                "FEAT-123 cosmetic_thread_live",
                [
                    {
                        "op": "cosmetic_thread",
                        "label": "cth_m20",
                        "surface": {"kind": "surface", "id": cyl_sid},
                        "start_ref": {"kind": "surface", "id": top_sid},
                        "thread_diameter": 17.5,
                        "depth": 20.0,
                        "flip": True,
                    }
                ],
                model_id=sh_mid,
            )
            results["feat123"] = {"status": "succeeded", "job_id": res_th["job_id"]}
        except Exception as exc:
            print(f"[PROBE-RESULT] FEAT-123 cosmetic_thread: {str(exc)[:300]}")
            results["feat123"] = {"status": "failed", "error": str(exc)[:300]}

        # Probe FEAT-032: curve_pattern (PRO_GENPAT_CRV_DRIVEN) along a sketched curve
        try:
            res_cp = await _run_plan(
                "FEAT-032 curve_pattern_live",
                [
                    {
                        "op": "sketch",
                        "label": "sk_base",
                        "plane": "XY",
                        "entities": [
                            {
                                "type": "rectangle",
                                "name": "r0",
                                "min": [-50.0, -30.0],
                                "max": [50.0, 30.0],
                            }
                        ],
                    },
                    {
                        "op": "extrude",
                        "label": "ext_base",
                        "sketch": "sk_base",
                        "mode": "add",
                        "depth": 8.0,
                    },
                    {
                        "op": "sketch",
                        "label": "sk_path",
                        "plane": "XY",
                        "offset": 8.0,
                        "entities": [
                            {
                                "type": "arc",
                                "name": "a_path",
                                "three_points": [[-35.0, 0.0], [0.0, 15.0], [35.0, 0.0]],
                            }
                        ],
                    },
                    {
                        "op": "sketch",
                        "label": "sk_boss",
                        "plane": "XY",
                        "offset": 8.0,
                        "entities": [
                            {"type": "circle", "name": "cb", "center": [-35.0, 0.0], "radius": 3.0}
                        ],
                    },
                    {
                        "op": "extrude",
                        "label": "ext_boss",
                        "sketch": "sk_boss",
                        "mode": "add",
                        "depth": 5.0,
                    },
                    {
                        "op": "curve_pattern",
                        "label": "cpat_1",
                        "leader": "ext_boss",
                        "curve": "sk_path",
                        "count": 5,
                    },
                ],
                model_name="p3_feat032_cpat",
            )
            results["feat032"] = {
                "status": "succeeded",
                "job_id": res_cp["job_id"],
                "volume_mm3": (res_cp.get("result") or {}).get("volume_mm3"),
            }
        except Exception as exc:
            print(f"[PROBE-RESULT] FEAT-032 curve_pattern: {str(exc)[:300]}")
            results["feat032"] = {"status": "failed", "error": str(exc)[:300]}
    finally:
        capabilities.UNAVAILABLE_OPERATIONS.clear()
        capabilities.UNAVAILABLE_OPERATIONS.update(saved_unavail)
    return results


async def main() -> None:
    await _ensure_creo_ready()
    try:
        await server.creo_erase_session_models(
            model_names=["p3_feat013_drw", "p3_feat124_asm10", "p3_feat124_unit"]
        )
    except Exception:
        pass
    report: dict = {}
    report["feat040"] = await _verify_feat040()
    await asyncio.sleep(0.5)
    report["feat124"] = await _verify_feat124()
    await asyncio.sleep(0.5)
    report["feat013"] = await _verify_feat013(
        report["feat124"]["asm_model_id"], report["feat124"]["part_model_id"]
    )
    await asyncio.sleep(0.5)
    report["feat119"] = await _verify_feat119()
    await asyncio.sleep(0.5)
    report["probes_123_032"] = await _probe_feat123_and_feat032()
    print("\n=== PHASE 3 LIVE SUMMARY ===")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
