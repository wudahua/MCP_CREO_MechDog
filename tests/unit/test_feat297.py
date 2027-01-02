"""Unit tests for FEAT-297: PS5 DualSense V7 generator & multi-edge variable_radii contract."""

from __future__ import annotations

import unittest

from creo_mechdog.schema import validate_operations
from examples.ps5_dualsense.v6_parts import all_v6_part_plans
from examples.ps5_dualsense.v61_parts import all_v61_part_plans
from examples.ps5_dualsense.v62_parts import all_v62_part_plans
from examples.ps5_dualsense.v7_parts import (
    V7_CIRCLE_SEGMENTS,
    all_v7_part_plans,
    v7_assembly_stages,
    v7_clearance_pairs,
    v7_focused_views,
    v7_grip_constant_round,
    v7_grip_variable_round,
    v7_parting_contour_pts,
    v7_recolor_op,
    v7_white_shell_post_a1_stages,
)


class Feat297Tests(unittest.TestCase):
    def test_v7_all_23_part_plans_validate(self):
        plans = all_v7_part_plans()
        self.assertEqual(len(plans), 23)
        for name, stages in plans.items():
            self.assertGreaterEqual(len(stages), 1, name)
            for idx, stage in enumerate(stages):
                with self.subTest(part=name, stage=idx):
                    validate_operations(stage)

    def test_v7_preserves_v6_v61_v62_and_uses_48_gon_circle(self):
        v6 = all_v6_part_plans()
        v61 = all_v61_part_plans()
        v62 = all_v62_part_plans()
        v7 = all_v7_part_plans()
        self.assertEqual(len(v6), 23)
        self.assertEqual(len(v61), 23)
        self.assertEqual(len(v62), 23)
        # V6.1 keeps 2 native circle entities; V7 emits 2 * 48 line segments via parting_helpers.
        self.assertEqual(len(v61["btn_cir"][0][-2]["entities"]), 2)
        cir_ents = v7["btn_cir"][0][-2]["entities"]
        self.assertEqual(len(cir_ents), 2 * V7_CIRCLE_SEGMENTS)
        self.assertTrue(all(e["type"] == "line" for e in cir_ents))

    def test_v7_curved_parting_wraps_outside_joysticks(self):
        pts = v7_parting_contour_pts()
        self.assertEqual(pts[0][0], 0.0)
        max_x = max(p[0] for p in pts)
        min_x = min(p[0] for p in pts)
        # Joystick bores are at (|X|=21, r=9.7 -> outer 30.7 mm). Curved parting clears them.
        self.assertGreater(max_x, 31.5)
        self.assertAlmostEqual(max_x, -min_x, places=4)

    def test_v7_variable_radii_uses_native_propagate_chain(self):
        vr = v7_grip_variable_round()
        validate_operations([vr])
        self.assertEqual(vr["propagate"], "chain")
        self.assertEqual(len(vr["variable_radii"]), 3)
        self.assertEqual(vr["references"][0]["edge"]["expected_count"], 2)
        self.assertNotIn("propagate_tangent_chain", vr["references"][0]["edge"])
        validate_operations([v7_grip_constant_round()])

    def test_v7_assembly_clearances_and_6_views_validate(self):
        plans = all_v7_part_plans()
        frames = [
            {
                "hit": True,
                "tangent_u": [1, 0, 0],
                "tangent_v": [0, 1, 0],
                "normal": [0, 0, 1],
                "point_mm": [0, 0, 0],
            }
        ] * 10
        post = v7_white_shell_post_a1_stages(frames)
        self.assertEqual(len(post), 1)
        self.assertEqual(len(validate_operations(post[0])), 20)

        colors = v7_recolor_op()
        validate_operations([colors])
        covered = {n for names in colors["families"].values() for n in names}
        self.assertEqual(
            set(plans) - covered,
            {"btn_tri", "btn_cir", "btn_crs", "btn_sqr", "btn_ps"},
        )

        stages = v7_assembly_stages({n: f"{i:032x}" for i, n in enumerate(plans)}, frames)
        self.assertEqual([len(validate_operations(s)) for s in stages], [18, 1, 5])
        self.assertEqual({op["label"] for op in stages[0]}, covered)

        pairs = v7_clearance_pairs()
        self.assertEqual(len(pairs), 24)
        stick_targets = {p["b"] for p in pairs if p["a"] in ("stick_l", "stick_r")}
        self.assertEqual(stick_targets, {"black_core"})

        views = v7_focused_views()
        self.assertEqual(
            set(views),
            {"iso", "front", "right", "icons", "grip_shoulder", "dpad_chin"},
        )
        for opts in views.values():
            validate_operations([{"op": "export", "format": "jpeg", "jpeg_options": opts}])


if __name__ == "__main__":
    unittest.main()
