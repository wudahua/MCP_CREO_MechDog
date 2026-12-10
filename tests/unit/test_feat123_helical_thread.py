"""Unit tests for FEAT-123: HelicalSweepOp and CosmeticThreadOp."""

from __future__ import annotations

import math
import unittest

from pydantic import ValidationError

from creo_mechdog.schema import CosmeticThreadOp, HelicalSweepOp, validate_operations


class TestHelicalSweepOp(unittest.TestCase):
    def test_expands_spring_into_helix_curve_and_sweep(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "helical_sweep",
                    "label": "coil_spring",
                    "origin": [0.0, 0.0, 0.0],
                    "axis": [0.0, 0.0, 1.0],
                    "radius": 10.0,
                    "pitch": 10.0,
                    "turns": 5.0,
                    "points_per_turn": 16,
                    "profile": [
                        {"type": "circle", "name": "wire", "center": [0.0, 0.0], "radius": 2.0}
                    ],
                }
            ]
        )
        self.assertEqual(len(ops), 2)
        curve_op, sweep_op = ops[0], ops[1]
        self.assertEqual(curve_op["op"], "curve_from_points")
        self.assertEqual(sweep_op["op"], "sweep")
        self.assertEqual(sweep_op["trajectory"], curve_op["label"])
        pts = curve_op["points"]
        self.assertEqual(len(pts), 5 * 16 + 1)
        # First point at (10, 0, 0), last point at (10, 0, 50)
        self.assertAlmostEqual(pts[0][0], 10.0, places=9)
        self.assertAlmostEqual(pts[0][2], 0.0, places=9)
        self.assertAlmostEqual(pts[-1][0], 10.0, places=9)
        self.assertAlmostEqual(pts[-1][2], 50.0, places=9)
        # Every point sits on cylinder of radius 10
        for p in pts:
            self.assertAlmostEqual(math.hypot(p[0], p[1]), 10.0, places=9)

    def test_height_form_and_validation_errors(self) -> None:
        op = HelicalSweepOp(
            op="helical_sweep",
            label="h1",
            radius=10.0,
            pitch=5.0,
            height=25.0,
            profile=[{"type": "circle", "name": "w", "center": [0, 0], "radius": 1.0}],
        )
        self.assertEqual(op.height, 25.0)
        with self.assertRaises(ValidationError):
            HelicalSweepOp(
                op="helical_sweep",
                label="bad1",
                radius=10.0,
                pitch=5.0,
                turns=5.0,
                height=25.0,
                profile=[{"type": "circle", "name": "w", "center": [0, 0], "radius": 1.0}],
            )
        with self.assertRaises(ValidationError):
            HelicalSweepOp(
                op="helical_sweep",
                label="bad2",
                radius=10.0,
                pitch=5.0,
                profile=[{"type": "circle", "name": "w", "center": [0, 0], "radius": 1.0}],
            )


class TestCosmeticThreadOp(unittest.TestCase):
    def test_blind_and_to_selected_forms(self) -> None:
        op1 = CosmeticThreadOp(
            op="cosmetic_thread",
            label="th1",
            surface={"kind": "surface", "id": 12},
            start_ref={"kind": "datum_plane", "plane": "XY"},
            thread_diameter=8.5,
            depth=20.0,
        )
        self.assertEqual(op1.depth, 20.0)
        op2 = CosmeticThreadOp(
            op="cosmetic_thread",
            label="th2",
            surface={"kind": "surface", "id": 12},
            start_ref={"kind": "datum_plane", "plane": "XY"},
            thread_diameter=8.5,
            end_ref={"kind": "datum_feature", "label": "stop_pl"},
        )
        self.assertIsNotNone(op2.end_ref)
        with self.assertRaises(ValidationError):
            CosmeticThreadOp(
                op="cosmetic_thread",
                label="bad",
                surface={"kind": "surface", "id": 12},
                start_ref={"kind": "datum_plane", "plane": "XY"},
                thread_diameter=8.5,
                depth=20.0,
                end_ref={"kind": "datum_feature", "label": "stop_pl"},
            )


if __name__ == "__main__":
    unittest.main()
