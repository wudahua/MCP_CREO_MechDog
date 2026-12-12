"""Live Creo 10 verification for FEAT-155 & BUG-277 (2026-12-12 frigate build feedback).

Verifies end-to-end on real Creo 10:
1. P0-3 + P1-1 + P1-6: Single-plan multibody creation -> scoped cut via body_labels ->
   symmetric drafted extrude (with expansion_map) -> boolean_bodies union via body label ->
   recolor_part via body label RGB -> feature_extent_mm on extrude ->
   bounding_box_extremes.feature_label ownership -> inspect_model(section='features', include_extent=True)
   and bodies[].label / created_by_feature_id.
2. P0-4: Shorthand sketch.plane={'kind': 'datum_feature', 'label': 'tilt_plane'} on an
   oblique datum plane with normal (0.683, -0.683, -0.259) (frigate bridge corner window).
3. P1-5 + P2-1: Ellipse sketch closed-form profile area (area_status='complete') +
   creo_get_job(sections=['failure']) on a failing overlapping-contour sketch.
"""

from __future__ import annotations

import json
import math
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from creo_mechdog import generic_bridge as gb  # noqa: E402
from tools.test_feedback0358_pattern_scope import wait_job  # noqa: E402


def main() -> int:
    suffix = uuid.uuid4().hex[:6]
    evidence: dict[str, object] = {}

    # ------------------------------------------------------------------
    # Scenario A: body_labels + feature_extent_mm + expansion_map + RGB
    # ------------------------------------------------------------------
    sub_a = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_base",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r_base", "min": [0, 0], "max": [60, 40]},
                ],
            },
            {
                "op": "extrude",
                "label": "base",
                "sketch": "sk_base",
                "mode": "add",
                "depth": 20.0,
            },
            {
                "op": "sketch",
                "label": "sk_wing",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r_wing", "min": [0, 40], "max": [20, 120]},
                ],
            },
            {
                "op": "extrude",
                "label": "wing",
                "sketch": "sk_wing",
                "mode": "add",
                "depth": 15.0,
                "new_body": True,
            },
            {
                "op": "sketch",
                "label": "sk_cut",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r_cut", "min": [5, 50], "max": [15, 60]},
                ],
            },
            {
                "op": "extrude",
                "label": "cut_wing",
                "sketch": "sk_cut",
                "mode": "cut",
                "depth": 25.0,
                "scope": {"kind": "bodies", "body_labels": ["wing"]},
            },
            {
                "op": "sketch",
                "label": "sk_boss",
                "plane": "XY",
                "offset": 10.0,
                "entities": [
                    {"type": "rectangle", "name": "r_boss", "min": [25, 10], "max": [35, 20]},
                ],
            },
            {
                "op": "extrude",
                "label": "boss_sym",
                "sketch": "sk_boss",
                "mode": "add",
                "depth": 10.0,
                "direction": "symmetric",
                "draft_angle": 5.0,
            },
            {
                "op": "boolean_bodies",
                "label": "merge_all",
                "method": "union",
                "targets": [{"kind": "body", "label": "base"}],
                "tools": [{"kind": "body", "label": "wing"}],
            },
            {
                "op": "recolor_part",
                "assignments": [
                    {"target": {"kind": "body", "label": "base"}, "rgb": [0.3, 0.4, 0.5]}
                ],
            },
        ],
        model_name=f"feat155_a_{suffix}",
    )
    assert isinstance(sub_a.get("expansion_map"), list) and len(sub_a["expansion_map"]) == 1, (
        f"missing expansion_map on submission: {sub_a}"
    )
    assert sub_a["expansion_map"][0]["expanded_labels"] == ["boss_sym", "boss_sym_neg"]

    job_a = wait_job(sub_a["job_id"])
    assert job_a["status"] == "succeeded", f"Scenario A failed: {job_a}"
    res_a = job_a["result"]
    assert res_a.get("saved_file_reloaded_and_verified") is True
    ops_by_label = {
        op.get("label"): op for op in res_a.get("operations", []) if isinstance(op, dict)
    }
    wing_op = ops_by_label["wing"]
    assert wing_op.get("body_label") == "wing", f"wing missing body_label: {wing_op}"
    assert isinstance(wing_op.get("body_id"), int), f"wing missing body_id: {wing_op}"
    wing_ext = wing_op.get("feature_extent_mm")
    assert isinstance(wing_ext, dict), f"wing missing feature_extent_mm: {wing_op}"
    assert abs(wing_ext["max"][1] - 120.0) < 0.05, f"unexpected wing y_max: {wing_ext}"

    cut_op = ops_by_label["cut_wing"]
    assert cut_op.get("scope_applied", {}).get("requested_body_labels") == ["wing"]
    assert abs(cut_op.get("material_removed_mm3", 0.0) - 1500.0) < 1.0, f"bad cut volume: {cut_op}"

    mid_a = job_a["model_id"]
    insp_a_compact = gb.inspect_model(mid_a, detail="compact")
    y_max_ext = insp_a_compact["inspection"]["bounding_box_extremes"]["y"]["max"]
    assert abs(y_max_ext["value_mm"] - 120.0) < 0.05
    assert y_max_ext.get("feature_id") is not None, f"missing feature_id on y_max: {y_max_ext}"
    assert y_max_ext.get("feature_label"), f"missing feature_label on y_max: {y_max_ext}"

    feats_page = gb.inspect_model(
        mid_a, detail="full", section="features", include_extent=True, limit=50
    )
    feats_by_name = {
        (f.get("label") or f.get("name") or "").lower(): f for f in feats_page["data"]["features"]
    }
    assert "merge_all" in feats_by_name and feats_by_name["merge_all"].get("extent_mm") is not None
    assert abs(feats_by_name["merge_all"]["extent_mm"]["max"][1] - 120.0) < 0.05
    assert "base" in feats_by_name and feats_by_name["base"].get("extent_mm") is not None

    bodies_page = gb.inspect_model(mid_a, detail="full", section="bodies")
    active_bodies = [b for b in bodies_page["data"]["bodies"] if b.get("state_name") == "active"]
    assert len(active_bodies) == 1, f"expected 1 merged body, got {active_bodies}"
    assert active_bodies[0].get("label") == "base", f"expected body label 'base': {active_bodies}"

    evidence["scenario_a"] = {
        "job_id": sub_a["job_id"],
        "model_id": mid_a,
        "wing_body_id": wing_op["body_id"],
        "wing_extent_mm": wing_ext,
        "y_max_extreme": y_max_ext,
        "expansion_map": sub_a["expansion_map"],
        "merged_body": {
            "id": active_bodies[0]["id"],
            "label": active_bodies[0]["label"],
            "feature_labels": active_bodies[0].get("feature_labels"),
        },
        "saved_file_reloaded_and_verified": True,
    }

    # ------------------------------------------------------------------
    # Scenario B: Oblique datum plane (0.683, -0.683, -0.259) + shorthand plane ref
    # ------------------------------------------------------------------
    # Three points spanning plane with normal n = (0.683, -0.683, -0.259):
    # p0 = (0, 0, 0), u = (1, 1, 0) -> n.u = 0, v = (0.259, -0.259, 1.366) -> n.v = 0
    sub_b = gb.submit(
        [
            {
                "op": "datum_points",
                "label": "pt0",
                "reference": {"kind": "default_csys"},
                "points": [{"name": "p", "position": [0.0, 0.0, 0.0]}],
            },
            {
                "op": "datum_points",
                "label": "pt1",
                "reference": {"kind": "default_csys"},
                "points": [{"name": "p", "position": [100.0, 100.0, 0.0]}],
            },
            {
                "op": "datum_points",
                "label": "pt2",
                "reference": {"kind": "default_csys"},
                "points": [{"name": "p", "position": [25.9, -25.9, 136.6]}],
            },
            {
                "op": "datum_plane",
                "label": "tilt_plane",
                "reference": {
                    "kind": "through_points",
                    "points": ["pt0", "pt1", "pt2"],
                },
            },
            {
                "op": "sketch",
                "label": "sk_win_tilt",
                "plane": {"kind": "datum_feature", "label": "tilt_plane"},
                "entities": [
                    {"type": "rectangle", "name": "win", "min": [0, 0], "max": [30, 20]},
                ],
            },
            {
                "op": "extrude",
                "label": "win_tilt",
                "sketch": "sk_win_tilt",
                "mode": "add",
                "depth": 5.0,
            },
        ],
        model_name=f"feat155_b_{suffix}",
    )
    job_b = wait_job(sub_b["job_id"])
    assert job_b["status"] == "succeeded", f"Scenario B failed: {job_b}"
    res_b = job_b["result"]
    assert res_b.get("saved_file_reloaded_and_verified") is True
    insp_b = gb.inspect_model(job_b["model_id"], detail="compact")
    vol_b = insp_b["inspection"]["volume_mm3"]
    assert abs(float(vol_b) - 3000.0) < 0.5, f"expected 3000 mm3, got {vol_b}"
    evidence["scenario_b"] = {
        "job_id": sub_b["job_id"],
        "model_id": job_b["model_id"],
        "volume_mm3": vol_b,
        "saved_file_reloaded_and_verified": True,
    }

    # ------------------------------------------------------------------
    # Scenario C: Ellipse closed-form area + sections=['failure']
    # ------------------------------------------------------------------
    sub_c = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_ell",
                "plane": "XY",
                "entities": [
                    {
                        "type": "ellipse",
                        "name": "e1",
                        "center": [0, 0],
                        "x_radius": 20.0,
                        "y_radius": 10.0,
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "ext_ell",
                "sketch": "sk_ell",
                "mode": "add",
                "depth": 10.0,
            },
        ],
        model_name=f"feat155_c_{suffix}",
    )
    job_c = wait_job(sub_c["job_id"])
    assert job_c["status"] == "succeeded", f"Scenario C failed: {job_c}"
    res_c = job_c["result"]
    assert res_c.get("saved_file_reloaded_and_verified") is True
    sk_ell_op = res_c["operations"][0]
    assert sk_ell_op.get("profile", {}).get("area_status") == "complete", (
        f"ellipse profile area not complete: {sk_ell_op.get('profile')}"
    )
    insp_c = gb.inspect_model(job_c["model_id"], detail="compact")
    vol_c = insp_c["inspection"]["volume_mm3"]
    expected_c = 10.0 * math.pi * 20.0 * 10.0
    assert abs(float(vol_c) - expected_c) < 2.0, f"expected {expected_c}, got {vol_c}"

    # Verify SKETCH_CONTOUR_INTERSECTION warning on standalone overlapping sketch submission.
    from creo_mechdog import schema as _schema

    overlap_validated = _schema.validate_operations(
        [
            {
                "op": "sketch",
                "label": "sk_overlap_warn",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [0, 0], "max": [20, 20]},
                    {"type": "circle", "name": "c1", "center": [20, 10], "radius": 10.0},
                ],
            }
        ]
    )
    warn_codes = [w.get("code") for w in (overlap_validated[0].get("sketch_warnings") or [])]
    assert "SKETCH_CONTOUR_INTERSECTION" in warn_codes, (
        f"missing SKETCH_CONTOUR_INTERSECTION warning: {overlap_validated[0].get('sketch_warnings')}"
    )

    # Trigger a native failure via unknown body_label on mid_a to verify rollback + sections=['failure'].
    sub_fail = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_bad_scope",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r_bad", "min": [5, 5], "max": [10, 10]},
                ],
            },
            {
                "op": "extrude",
                "label": "cut_bad_scope",
                "sketch": "sk_bad_scope",
                "mode": "cut",
                "depth": 10.0,
                "scope": {"kind": "bodies", "body_labels": ["ghost_body"]},
            },
        ],
        model_id=mid_a,
        expected_revision=job_a["revision"],
    )
    job_fail = wait_job(sub_fail["job_id"])
    assert job_fail["status"] == "failed", f"expected unknown body_label to fail: {job_fail}"
    assert job_fail["result"].get("rollback_succeeded") is True, f"rollback failed: {job_fail}"
    from creo_mechdog import bridge as _bridge

    fail_view = _bridge.get_job(sub_fail["job_id"], detail="compact", sections=["failure"])
    assert fail_view.get("sections_applied") == ["failure"]
    assert "preview" not in (fail_view.get("result") or {})
    assert fail_view.get("result", {}).get("operations"), (
        f"missing failed ops in failure view: {fail_view}"
    )

    evidence["scenario_c"] = {
        "ellipse_job_id": sub_c["job_id"],
        "ellipse_volume_mm3": vol_c,
        "ellipse_area_status": sk_ell_op.get("profile", {}).get("area_status"),
        "overlap_warning_codes": warn_codes,
        "unknown_body_label_fail_job_id": sub_fail["job_id"],
        "rollback_succeeded": job_fail["result"].get("rollback_succeeded"),
        "failure_section_ops": len(fail_view["result"]["operations"]),
    }

    out_path = ROOT / "build" / "feat155_bug277_live_evidence.json"
    out_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(evidence, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
