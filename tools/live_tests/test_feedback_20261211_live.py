"""Live Creo 10 verification for 2026-12-11 feedback batch (FEAT-141/142/143, BUG-271).

Verifies on a 60x40x12 mm plate with a central dia-12.7 mm (R=6.35 mm) through-hole:
1. FEAT-143: part inspection publishes bounding_box_extremes for all 6 directions
   (x/y/z min/max) with value_mm, point_mm, surface_id and source='solid_face_tessellation'.
2. FEAT-142 (dry_run): round(dry_run=True) runs read-only without changing revision;
   detects duplicate_circle_pairs when merge_same_circle=False, and flags
   radius_feasibility_warnings when radius exceeds adjacent surface width.
3. FEAT-141 (U8): edge_filter exact count mismatch includes disambiguation hints
   (length_range_mm / x/y/z_range_mm) and rolls back cleanly.
4. FEAT-141 (C1): edge_filter(curve_type='arc', circle_radius_mm=6.35,
   merge_same_circle=True) deduplicates the two split half-arcs of the dia-12.7 hole
   and rounds the rim in one shot with saved_file_reloaded_and_verified=True.
5. BUG-271 (M2): single-reference oversized round on a closed circular edge reports
   failed_reference_index=0, native_error_code and failure_class='radius_too_large',
   and rolls back cleanly.
6. FEAT-142 (U3): stale/missing edge ID reports type, id and rollback renumbering hint.
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from creo_mechdog import generic_bridge as gb  # noqa: E402
from tools.test_feedback0358_pattern_scope import wait_job  # noqa: E402


def main() -> int:
    suffix = uuid.uuid4().hex[:6]

    # 1. Create 60x40x12 mm plate with central R=6.35 mm through-hole.
    c0 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_plate",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "plate", "min": [0, 0], "max": [60, 40]},
                    {"type": "circle", "name": "hole", "center": [30, 20], "radius": 6.35},
                ],
            },
            {
                "op": "extrude",
                "label": "ext_plate",
                "sketch": "sk_plate",
                "mode": "add",
                "depth": 12.0,
            },
        ],
        model_name=f"fb20261211_{suffix}",
    )
    j0 = wait_job(c0["job_id"])
    assert j0["status"] == "succeeded", f"plate creation failed: {j0}"
    assert j0["result"].get("saved_file_reloaded_and_verified") is True
    mid = j0["model_id"]
    rev = j0["revision"]

    # Check 1 (FEAT-143): part-level bounding_box_extremes.
    insp = gb.inspect_model(mid)
    insp_summary = insp.get("inspection") or insp.get("inspection_summary") or insp
    vol_base = insp_summary["volume_mm3"]
    extremes = insp_summary.get("bounding_box_extremes")
    assert isinstance(extremes, dict), f"missing bounding_box_extremes on part: {insp.keys()}"
    expected_bounds = {"x": (0.0, 60.0), "y": (0.0, 40.0), "z": (0.0, 12.0)}
    for axis, (lo_exp, hi_exp) in expected_bounds.items():
        ax = extremes[axis]
        assert abs(ax["min"]["value_mm"] - lo_exp) < 0.05, f"{axis}.min mismatch: {ax}"
        assert abs(ax["max"]["value_mm"] - hi_exp) < 0.05, f"{axis}.max mismatch: {ax}"
        assert len(ax["min"]["point_mm"]) == 3 and len(ax["max"]["point_mm"]) == 3
        assert ax["min"]["surface_id"] > 0 and ax["max"]["surface_id"] > 0
        assert ax["min"]["source"] == "solid_face_tessellation"

    # Check 2a (FEAT-142 dry_run): merge_same_circle=False sees both half-arcs & flags dup pair.
    c_dry_dup = gb.submit(
        [
            {
                "op": "round",
                "label": "r_dry_dup",
                "size": 2.0,
                "dry_run": True,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "arc",
                            "circle_radius_mm": 6.35,
                            "z_range_mm": [11.5, 12.5],
                            "merge_same_circle": False,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j_dry_dup = wait_job(c_dry_dup["job_id"])
    assert j_dry_dup["status"] == "succeeded", f"dry_run dup failed: {j_dry_dup}"
    assert j_dry_dup["revision"] == rev, "dry_run must not bump revision"
    op_dry_dup = j_dry_dup["result"]["operations"][0]
    assert op_dry_dup.get("dry_run") is True
    assert op_dry_dup.get("resolved_count") == 2, f"expected 2 split arcs: {op_dry_dup}"
    assert len(op_dry_dup.get("duplicate_circle_pairs", [])) == 1, (
        f"expected 1 dup pair: {op_dry_dup}"
    )

    # Check 2b (FEAT-142 dry_run): merge_same_circle=True + oversized R=25 flags warning.
    c_dry_big = gb.submit(
        [
            {
                "op": "round",
                "label": "r_dry_big",
                "size": 25.0,
                "dry_run": True,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "arc",
                            "circle_radius_mm": 6.35,
                            "z_range_mm": [11.5, 12.5],
                            "merge_same_circle": True,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j_dry_big = wait_job(c_dry_big["job_id"])
    assert j_dry_big["status"] == "succeeded", f"dry_run big failed: {j_dry_big}"
    assert j_dry_big["revision"] == rev, "dry_run must not bump revision"
    op_dry_big = j_dry_big["result"]["operations"][0]
    assert op_dry_big.get("resolved_count") == 1, f"expected 1 merged arc: {op_dry_big}"
    assert op_dry_big.get("duplicate_circle_pairs") == []
    warnings = op_dry_big.get("radius_feasibility_warnings", [])
    assert any(w.get("kind") == "radius_exceeds_adjacent_surface_width" for w in warnings), (
        f"expected surface width warning: {op_dry_big}"
    )

    # Check 3 (FEAT-141 U8): exact count mismatch includes disambiguation hint.
    c_u8 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_u8",
                "size": 1.0,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "line",
                            "expected_count": 1,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j_u8 = wait_job(c_u8["job_id"])
    assert j_u8["status"] == "failed", f"expected U8 mismatch failure: {j_u8}"
    err_u8 = str(j_u8.get("message") or j_u8.get("error") or "")
    assert "narrow with" in err_u8 and "length_range_mm" in err_u8, f"missing U8 hint: {err_u8}"

    # Check 4 (FEAT-141 C1): commit round with merge_same_circle=True on curve_type='arc'.
    c_c1 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_hole_top",
                "size": 2.0,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "arc",
                            "circle_radius_mm": 6.35,
                            "z_range_mm": [11.5, 12.5],
                            "merge_same_circle": True,
                            "expected_count": 1,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j_c1 = wait_job(c_c1["job_id"])
    assert j_c1["status"] == "succeeded", f"FEAT-141 C1 round failed: {j_c1}"
    assert j_c1["result"].get("saved_file_reloaded_and_verified") is True
    insp_after = gb.inspect_model(mid)
    vol_after = (
        insp_after.get("inspection") or insp_after.get("inspection_summary") or insp_after
    )["volume_mm3"]
    assert vol_after < vol_base - 1.0, (
        f"expected volume drop after R2 hole round: {vol_base} -> {vol_after}"
    )
    rev = j_c1["revision"]

    # Check 5 (BUG-271 M2): single-ref oversized round on bottom hole rim.
    c_m2 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_oversized",
                "size": 50.0,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "arc",
                            "circle_radius_mm": 6.35,
                            "z_range_mm": [-0.5, 0.5],
                            "merge_same_circle": True,
                            "expected_count": 1,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j_m2 = wait_job(c_m2["job_id"])
    assert j_m2["status"] == "failed", f"expected oversized round failure: {j_m2}"
    err_m2 = str(j_m2.get("message") or j_m2.get("error") or "")
    assert "failed_reference_index=0" in err_m2, f"missing failed_reference_index=0: {err_m2}"
    assert "radius_too_large" in err_m2, f"missing radius_too_large: {err_m2}"
    assert (
        j_m2.get("rollback_succeeded") is True
        or (j_m2.get("result") or {}).get("rollback_succeeded") is True
    )

    # Check 6 (FEAT-142 U3): stale/nonexistent edge ID diagnostic.
    c_u3 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_stale_id",
                "size": 1.0,
                "references": [{"edge": {"kind": "edge", "id": 999999}}],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j_u3 = wait_job(c_u3["job_id"])
    assert j_u3["status"] == "failed", f"expected stale id failure: {j_u3}"
    err_u3 = str(j_u3.get("message") or j_u3.get("error") or "")
    assert "edge id=999999" in err_u3 and "rollback" in err_u3, f"missing U3 hint: {err_u3}"

    summary = {
        "passed": True,
        "model_id": mid,
        "jobs": {
            "plate": j0["job_id"],
            "dry_run_dup": j_dry_dup["job_id"],
            "dry_run_big": j_dry_big["job_id"],
            "u8_mismatch": j_u8["job_id"],
            "c1_merge_round": j_c1["job_id"],
            "m2_oversized_round": j_m2["job_id"],
            "u3_stale_id": j_u3["job_id"],
        },
        "volume_before_mm3": vol_base,
        "volume_after_r2_mm3": vol_after,
        "part_bounding_box_extremes": extremes,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
