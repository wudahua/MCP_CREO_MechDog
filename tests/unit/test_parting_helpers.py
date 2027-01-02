"""Unit tests for FEAT-300 parting & sculpting helpers."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.parting_helpers import (
    conformal_dish_cut_ops,
    curved_parting_loop_entities,
    high_density_circle_ring_entities,
    symmetric_arc_parting_points,
)
from creo_mechdog.schema import validate_operations


class PartingHelpersTests(unittest.TestCase):
    def test_symmetric_arc_and_offset_loop_validates(self):
        pts = symmetric_arc_parting_points(
            [[26.0, 10.0], [31.5, -2.0], [32.2, -9.0], [28.0, -18.0]],
            close_y_top=12.0,
            close_y_bot=-22.0,
        )
        self.assertEqual(pts[0], [0.0, 12.0])
        self.assertEqual(len(pts), 10)
        outer = curved_parting_loop_entities("uc", pts, offset_mm=0.0)
        inner = curved_parting_loop_entities("ic", pts, offset_mm=-0.55)
        self.assertEqual(len(outer), 10)
        self.assertEqual(len(inner), 10)
        # Inner shrunk contour must stay strictly closer to origin in X at cheek peak.
        max_x_outer = max(e["start"][0] for e in outer)
        max_x_inner = max(e["start"][0] for e in inner)
        self.assertAlmostEqual(max_x_outer - max_x_inner, 0.55, delta=0.08)
        validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "parting_sk",
                    "plane": "XY",
                    "offset": 0.0,
                    "entities": outer,
                }
            ]
        )

    def test_curved_parting_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            symmetric_arc_parting_points(
                [[-1.0, 0.0], [2.0, -5.0]], close_y_top=5.0, close_y_bot=-6.0
            )
        with self.assertRaises(ValueError):
            curved_parting_loop_entities("bad", [[0, 0], [1, 0]])
        with self.assertRaises(ValueError):
            curved_parting_loop_entities("1bad", [[0, 0], [1, 0], [0, 1]])

    def test_conformal_dish_cut_ops_validates(self):
        ops = conformal_dish_cut_ops(
            "dpad_dish",
            center_xy=(0.0, 0.0),
            z_top=1.4,
            dish_radius_mm=3.6,
            dish_depth_mm=0.45,
        )
        self.assertEqual(len(ops), 2)
        self.assertEqual(ops[1]["op"], "revolve")
        self.assertEqual(ops[1]["mode"], "cut")
        validate_operations(ops)
        with self.assertRaises(ValueError):
            conformal_dish_cut_ops(
                "bad", center_xy=(0.0, 0.0), z_top=1.4, dish_radius_mm=1.0, dish_depth_mm=1.0
            )

    def test_high_density_circle_ring_entities_validates(self):
        ents = high_density_circle_ring_entities(0.0, 0.0, 1.9305, 1.254, segments=48)
        self.assertEqual(len(ents), 96)
        r_first = math.hypot(*ents[0]["start"])
        self.assertAlmostEqual(r_first, 1.9305, places=4)
        validate_operations(
            [{"op": "sketch", "label": "ring_sk", "plane": "XY", "offset": 0.0, "entities": ents}]
        )
        with self.assertRaises(ValueError):
            high_density_circle_ring_entities(0.0, 0.0, 1.0, 1.0, segments=48)
        with self.assertRaises(ValueError):
            high_density_circle_ring_entities(0.0, 0.0, 2.0, 1.0, segments=8)


if __name__ == "__main__":
    unittest.main()
