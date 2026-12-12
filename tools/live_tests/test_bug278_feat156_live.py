"""Live Creo 10 verification for BUG-278 & FEAT-156 (2026-12-11/12 nail-clipper feedback).

Verifies end-to-end on real Creo 10:
1. Scenario A (BUG-278 §1.1 / §1.2): Exact 11-point P03.S1 interpolating `spline`
   passes precheck (0 false self-intersections) and solves with <1e-4 mm deviation
   (no 0.683 mm autodim drift), extruding cleanly with saved_file_reloaded_and_verified=True.
2. Scenario B (BUG-278 §2 & FEAT-156 §3): Exact 11-point P03.S1 `b_spline(through_points)`
   with default `parametrization="centripetal"` in `dimensioning="auto"` routes to
   `coordinates`, solves with <1e-4 mm deviation, reports `bspline_fit` + `bspline_fairness`,
   and extrudes cleanly with saved_file_reloaded_and_verified=True.
3. Scenario C (FEAT-156 §5): `extrude(mode="cut", cut_side="outside")` removes material
   OUTSIDE a 20x20 contour from a 40x40x10 block -> remaining volume = 4000.0 mm^3,
   with `material_side_readback.applied_cut_side == "outside"` and `matches_request == True`.
4. Scenario D (FEAT-156 §6/§18.4 & BUG-278 §6): `edge_filter(curve_type="any",
   expected_count="all", exclude_tangent_edges=True)` excludes G1 tangent fillet seams,
   and `round(single_feature, skip_failed)` surfaces `degraded=True`,
   `applied_feature_count`, and `degradation_reason` in compact job receipts.
5. Scenario E (BUG-278 §19.3): 6-decimal high-precision arc centers in
   `dimensioning="coordinates"` solve with <1e-4 mm deviation (no 0.102 mm drift).
"""

from __future__ import annotations

import json
import math
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from creo_mechdog import bridge  # noqa: E402
from creo_mechdog import generic_bridge as gb
from tools.test_feedback0358_pattern_scope import wait_job  # noqa: E402

P03_UPPER_POINTS = [
    [0.183, 1.75],
    [12.707, 1.095],
    [31.432, 0.461],
    [37.866, 0.62],
    [59.241, 2.907],
    [70.415, 4.509],
    [71.282, 4.659],
    [72.33, 4.539],
    [73.317, 3.851],
    [73.975, 2.924],
    [74.304, 2.176],
    [74.395, 1.339],
]


def _assert_job_ok(job: dict, tag: str) -> dict:
    assert job.get("status") == "succeeded", (
        f"{tag} failed: {json.dumps(job, ensure_ascii=False)[:1500]}"
    )
    res = job.get("result") or {}
    assert res.get("saved_file_reloaded_and_verified") is True, f"{tag} reload not verified"
    return res


def _volume_mm3(res: dict) -> float | None:
    if res.get("volume_mm3") is not None:
        return float(res["volume_mm3"])
    insp = res.get("inspection_summary") or res.get("inspection") or {}
    if insp.get("volume_mm3") is not None:
        return float(insp["volume_mm3"])
    mp = insp.get("mass_properties") or {}
    if mp.get("volume_mm3") is not None:
        return float(mp["volume_mm3"])
    ops = res.get("operations") or []
    for op in reversed(ops):
        if isinstance(op, dict) and op.get("volume_after_mm3") is not None:
            return float(op["volume_after_mm3"])
    return None


def main() -> int:
    suffix = uuid.uuid4().hex[:6]
    evidence: dict[str, object] = {}

    # ------------------------------------------------------------------
    # Scenario A: 11-point interpolating spline (precheck + zero drift)
    # ------------------------------------------------------------------
    sub_a = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_p03_sp",
                "plane": "XY",
                "geometry_tolerance_mm": 0.001,
                "entities": [
                    {"type": "line", "name": "l1", "start": [0.183, 0.0], "end": [0.183, 1.75]},
                    {"type": "spline", "name": "sp_upper", "points": P03_UPPER_POINTS},
                    {"type": "line", "name": "l2", "start": [74.395, 1.339], "end": [74.395, 0.0]},
                    {"type": "line", "name": "l3", "start": [74.395, 0.0], "end": [0.183, 0.0]},
                ],
            },
            {"op": "extrude", "label": "ext_sp", "sketch": "sk_p03_sp", "depth": 10.0},
        ],
        model_id=None,
        model_name=f"t278_spline_{suffix}",
        expected_revision=None,
    )
    job_a = wait_job(sub_a["job_id"], timeout=120)
    res_a = _assert_job_ok(job_a, "Scenario A (spline)")
    sk_a = res_a["operations"][0]
    dev_a = (sk_a.get("geometry_deviation") or {}).get("max_deviation_mm")
    vol_a = _volume_mm3(res_a)
    assert dev_a is not None and dev_a < 1e-4, f"Scenario A spline drifted: {dev_a}"
    assert vol_a is not None and vol_a > 1000.0, f"Scenario A unexpected volume: {vol_a}"
    evidence["scenario_a"] = {
        "job_id": sub_a["job_id"],
        "max_deviation_mm": dev_a,
        "volume_mm3": vol_a,
        "reloaded": res_a["saved_file_reloaded_and_verified"],
    }
    print(f"[PASS] Scenario A (spline): dev={dev_a:.3e} mm, V={vol_a:.3f} mm^3")

    # ------------------------------------------------------------------
    # Scenario B: b_spline(through_points, centripetal) in auto mode
    # ------------------------------------------------------------------
    sub_b = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_p03_bs",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l1", "start": [0.183, 0.0], "end": [0.183, 1.75]},
                    {
                        "type": "b_spline",
                        "name": "bs_upper",
                        "degree": 3,
                        "through_points": P03_UPPER_POINTS,
                    },
                    {"type": "line", "name": "l2", "start": [74.395, 1.339], "end": [74.395, 0.0]},
                    {"type": "line", "name": "l3", "start": [74.395, 0.0], "end": [0.183, 0.0]},
                ],
            },
            {"op": "extrude", "label": "ext_bs", "sketch": "sk_p03_bs", "depth": 10.0},
        ],
        model_id=None,
        model_name=f"t278_bspline_{suffix}",
        expected_revision=None,
    )
    job_b = wait_job(sub_b["job_id"], timeout=120)
    res_b = _assert_job_ok(job_b, "Scenario B (b_spline)")
    sk_b = res_b["operations"][0]
    solver_b = (sk_b.get("solver") or {}).get("used")
    dev_b = (sk_b.get("geometry_deviation") or {}).get("max_deviation_mm")
    vol_b = _volume_mm3(res_b)
    assert solver_b == "coordinates", f"Scenario B expected coordinates solver, got {solver_b}"
    assert dev_b is not None and dev_b < 1e-4, f"Scenario B b_spline drifted: {dev_b}"
    assert sk_b.get("bspline_fit"), "Scenario B missing bspline_fit receipt"
    assert sk_b.get("bspline_fairness"), "Scenario B missing bspline_fairness receipt"
    evidence["scenario_b"] = {
        "job_id": sub_b["job_id"],
        "solver_used": solver_b,
        "max_deviation_mm": dev_b,
        "volume_mm3": vol_b,
        "bspline_fit": sk_b["bspline_fit"],
        "bspline_fairness": sk_b["bspline_fairness"],
        "reloaded": res_b["saved_file_reloaded_and_verified"],
    }
    print(
        f"[PASS] Scenario B (b_spline): solver={solver_b}, dev={dev_b:.3e} mm, V={vol_b:.3f} mm^3"
    )

    # ------------------------------------------------------------------
    # Scenario C: extrude mode='cut', cut_side='outside' (keep='inside')
    # ------------------------------------------------------------------
    sub_c = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_blk",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r0", "min": [-20, -20], "max": [20, 20]}
                ],
            },
            {"op": "extrude", "label": "blk", "sketch": "sk_blk", "depth": 10.0},
            {
                "op": "sketch",
                "label": "sk_keep",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-10, -10], "max": [10, 10]}
                ],
            },
            {
                "op": "extrude",
                "label": "trim_outer",
                "sketch": "sk_keep",
                "mode": "cut",
                "cut_side": "outside",
                "depth_type": "through_all",
            },
        ],
        model_id=None,
        model_name=f"t156_cutout_{suffix}",
        expected_revision=None,
    )
    job_c = wait_job(sub_c["job_id"], timeout=120)
    res_c = _assert_job_ok(job_c, "Scenario C (cut_side=outside)")
    cut_op = res_c["operations"][3]
    vol_c = _volume_mm3(res_c)
    assert abs(vol_c - 4000.0) < 0.05, f"Scenario C expected V=4000.0 mm^3, got {vol_c}"
    readback = cut_op.get("material_side_readback") or {}
    assert readback.get("applied_cut_side") == "outside", f"Scenario C bad readback: {readback}"
    assert readback.get("matches_request") is True, f"Scenario C mismatch readback: {readback}"
    evidence["scenario_c"] = {
        "job_id": sub_c["job_id"],
        "volume_mm3": vol_c,
        "material_removed_mm3": cut_op.get("material_removed_mm3"),
        "material_side_readback": readback,
        "reloaded": res_c["saved_file_reloaded_and_verified"],
    }
    print(f"[PASS] Scenario C (cut_side=outside): V={vol_c:.3f} mm^3, readback={readback}")

    # ------------------------------------------------------------------
    # Scenario D: edge_filter exclude_tangent_edges + round skip_failed degradation
    # ------------------------------------------------------------------
    sub_d1 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_d",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r0", "min": [0, 0], "max": [30, 20]}],
            },
            {"op": "extrude", "label": "blk_d", "sketch": "sk_d", "depth": 4.0},
            {
                "op": "round",
                "label": "r_corner",
                "size": 2.0,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "line",
                            "x_range_mm": [29.5, 30.5],
                            "y_range_mm": [19.5, 20.5],
                            "expected_count": 1,
                        }
                    }
                ],
            },
        ],
        model_id=None,
        model_name=f"t156_edges_{suffix}",
        expected_revision=None,
    )
    job_d1 = wait_job(sub_d1["job_id"], timeout=120)
    _assert_job_ok(job_d1, "Scenario D1 (setup corner fillet)")
    mid_d = sub_d1["model_id"]
    rev_d = job_d1["revision"]

    # Dry-run with exclude_tangent_edges=False vs True
    sub_d2 = gb.submit(
        [
            {
                "op": "round",
                "label": "dry_all",
                "size": 0.5,
                "dry_run": True,
                "references": [
                    {"edge": {"kind": "edge_filter", "curve_type": "any", "expected_count": "all"}}
                ],
            },
            {
                "op": "round",
                "label": "dry_sharp",
                "size": 0.5,
                "dry_run": True,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "any",
                            "expected_count": "all",
                            "exclude_tangent_edges": True,
                        }
                    }
                ],
            },
        ],
        model_id=mid_d,
        model_name=None,
        expected_revision=rev_d,
    )
    job_d2 = wait_job(sub_d2["job_id"], timeout=120)
    assert job_d2.get("status") == "succeeded", f"Scenario D2 failed: {job_d2}"
    cnt_all = job_d2["result"]["operations"][0]["resolved_count"]
    cnt_sharp = job_d2["result"]["operations"][1]["resolved_count"]
    assert cnt_sharp < cnt_all, (
        f"Expected exclude_tangent_edges to drop tangent seams: all={cnt_all}, sharp={cnt_sharp}"
    )

    # Single-feature + skip_failed with oversized R=3.0 on a 4mm-thick block (vertical edges pass, horizontal edges fail)
    sub_d3 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_salvage",
                "size": 3.0,
                "reference_mode": "single_feature",
                "on_reference_failure": "skip_failed",
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "any",
                            "expected_count": "all",
                        }
                    }
                ],
            }
        ],
        model_id=mid_d,
        model_name=None,
        expected_revision=rev_d,
    )
    job_d3 = wait_job(sub_d3["job_id"], timeout=120)
    res_d3 = _assert_job_ok(job_d3, "Scenario D3 (round salvage)")
    compact_d3 = bridge.compact_job(job_d3)
    op_d3 = compact_d3["result"]["operations"][0]
    assert op_d3.get("degraded") is True, f"Expected degraded=True in compact op: {op_d3}"
    assert op_d3.get("degraded_to_per_edge") is True, f"Expected degraded_to_per_edge=True: {op_d3}"
    assert (op_d3.get("applied_feature_count") or 0) >= 1, (
        f"Expected applied_feature_count>=1: {op_d3}"
    )
    assert op_d3.get("degradation_reason"), f"Expected degradation_reason: {op_d3}"
    assert op_d3.get("material_delta_mm3") is not None, (
        f"Expected material_delta_mm3 in compact op: {op_d3}"
    )
    evidence["scenario_d"] = {
        "job_id_dry": sub_d2["job_id"],
        "all_edges_count": cnt_all,
        "sharp_edges_count": cnt_sharp,
        "job_id_salvage": sub_d3["job_id"],
        "compact_op": {
            k: op_d3.get(k)
            for k in (
                "degraded",
                "degraded_to_per_edge",
                "applied_feature_count",
                "skipped_reference_count",
                "degradation_reason",
                "material_delta_mm3",
            )
        },
        "reloaded": res_d3["saved_file_reloaded_and_verified"],
    }
    print(
        f"[PASS] Scenario D (edge_filter + salvage): all={cnt_all}, sharp={cnt_sharp}, "
        f"degraded={op_d3.get('degraded')}, applied={op_d3.get('applied_feature_count')}"
    )

    # ------------------------------------------------------------------
    # Scenario E: 6-decimal high-precision arc centers in coordinates mode
    # ------------------------------------------------------------------
    cx, cy = -32.375966, 41.138588
    r = 40.0
    a1_deg, a2_deg = -45.0, -35.0
    p1 = [cx + r * math.cos(math.radians(a1_deg)), cy + r * math.sin(math.radians(a1_deg))]
    p2 = [cx + r * math.cos(math.radians(a2_deg)), cy + r * math.sin(math.radians(a2_deg))]
    sub_e = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_6dec",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "arc",
                        "name": "arc6",
                        "center": [cx, cy],
                        "radius": r,
                        "start": p1,
                        "end": p2,
                        "dir": 1,
                    },
                    {"type": "line", "name": "l1", "start": p2, "end": [p2[0], 0.0]},
                    {"type": "line", "name": "l2", "start": [p2[0], 0.0], "end": [p1[0], 0.0]},
                    {"type": "line", "name": "l3", "start": [p1[0], 0.0], "end": p1},
                ],
            },
            {"op": "extrude", "label": "ext_6dec", "sketch": "sk_6dec", "depth": 5.0},
        ],
        model_id=None,
        model_name=f"t278_6dec_{suffix}",
        expected_revision=None,
    )
    job_e = wait_job(sub_e["job_id"], timeout=120)
    res_e = _assert_job_ok(job_e, "Scenario E (6-decimal arc)")
    dev_e = (res_e["operations"][0].get("geometry_deviation") or {}).get("max_deviation_mm")
    assert dev_e is not None and dev_e < 1e-4, f"Scenario E 6-decimal arc drifted: {dev_e}"
    vol_e = _volume_mm3(res_e)
    evidence["scenario_e"] = {
        "job_id": sub_e["job_id"],
        "max_deviation_mm": dev_e,
        "volume_mm3": vol_e,
        "reloaded": res_e["saved_file_reloaded_and_verified"],
    }
    print(f"[PASS] Scenario E (6-decimal arc): dev={dev_e:.3e} mm, V={vol_e:.3f} mm^3")

    out_path = ROOT / "build" / f"bug278_feat156_live_{suffix}.json"
    out_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"ALL 5 LIVE SCENARIOS PASSED. Evidence written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
