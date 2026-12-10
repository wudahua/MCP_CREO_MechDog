"""Unit tests for FEAT-032 (curve_pattern + skip_instances) and 2D linear_pattern."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from creo_mechdog.schema import CurvePatternOp, LinearPatternOp


class TestCurveAnd2DLinearPattern(unittest.TestCase):
    def test_2d_linear_pattern_with_skip_instances(self) -> None:
        op = LinearPatternOp(
            op="linear_pattern",
            label="grid_pat",
            leader="hole1",
            direction=[1.0, 0.0, 0.0],
            spacing=15.0,
            count=3,
            direction2=[0.0, 1.0, 0.0],
            spacing2=20.0,
            count2=2,
            skip_instances=[4],
        )
        self.assertEqual(op.count2, 2)
        self.assertEqual(op.skip_instances, [4])

    def test_2d_linear_pattern_rejects_partial_dir2(self) -> None:
        with self.assertRaises(ValidationError):
            LinearPatternOp(
                op="linear_pattern",
                label="bad_grid",
                leader="hole1",
                direction=[1.0, 0.0, 0.0],
                spacing=15.0,
                count=3,
                direction2=[0.0, 1.0, 0.0],
            )

    def test_curve_pattern_spacing_and_count_modes(self) -> None:
        op1 = CurvePatternOp(
            op="curve_pattern",
            label="cp1",
            leader="boss1",
            curve="track_crv",
            spacing=86.1056,
            skip_instances=[3, 12],
        )
        self.assertAlmostEqual(op1.spacing, 86.1056)
        op2 = CurvePatternOp(
            op="curve_pattern", label="cp2", leader="boss1", curve="track_crv", count=63
        )
        self.assertEqual(op2.count, 63)
        with self.assertRaises(ValidationError):
            CurvePatternOp(
                op="curve_pattern",
                label="bad1",
                leader="boss1",
                curve="track_crv",
                spacing=10.0,
                count=5,
            )
        with self.assertRaises(ValidationError):
            CurvePatternOp(op="curve_pattern", label="bad2", leader="boss1", curve="track_crv")


if __name__ == "__main__":
    unittest.main()
