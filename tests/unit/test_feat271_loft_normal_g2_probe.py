"""Unit tests for FEAT-271 Task 1.2 Loft Normal/G2 probe baselines, judges and Fail-Closed guards."""

from __future__ import annotations

import math
import unittest

from tools.live_tests import test_feat271_loft_normal_g2_probe as probe


class TestFeat271LoftNormalG2Probe(unittest.TestCase):
    def test_offline_driver_passes(self) -> None:
        report = probe.run_offline()
        self.assertTrue(report["passed"], msg=report)
        self.assertEqual(len(report["checks"]), 10)

    def test_analytic_baselines_exact(self) -> None:
        expected_crease = 2.0 * math.degrees(math.atan2(10.0, 20.0))
        self.assertAlmostEqual(probe.SCENE_A_FREE_MIRROR_CREASE_DEG, expected_crease, places=12)
        self.assertAlmostEqual(probe.SCENE_B_CURVATURE_PER_MM, 0.05, places=12)

    def test_normal_judge_enforces_complete_coverage_and_0p1_deg_limit(self) -> None:
        self.assertTrue(
            probe.judge_normal_mirrored_seam(
                {
                    "g1_status": "passed",
                    "max_g1_angle_deg": 0.099,
                    "measured_stations": 33,
                    "total_stations": 33,
                }
            )["passed"]
        )
        self.assertFalse(
            probe.judge_normal_mirrored_seam(
                {
                    "g1_status": "passed",
                    "max_g1_angle_deg": 0.1,
                    "measured_stations": 33,
                    "total_stations": 33,
                }
            )["passed"]
        )
        self.assertFalse(
            probe.judge_normal_mirrored_seam(
                {
                    "g1_status": "passed",
                    "max_g1_angle_deg": 0.01,
                    "measured_stations": 32,
                    "total_stations": 33,
                }
            )["passed"]
        )

    def test_g2_judge_enforces_g1_and_abs_curvature_diff(self) -> None:
        self.assertTrue(
            probe.judge_g2_curvature_seam(
                {
                    "g1_status": "passed",
                    "sampled_g2": {"status": "passed", "max_abs_curvature_diff_per_mm": 0.0049},
                }
            )["passed"]
        )
        self.assertFalse(
            probe.judge_g2_curvature_seam(
                {
                    "g1_status": "passed",
                    "sampled_g2": {"status": "passed", "max_abs_curvature_diff_per_mm": 0.0051},
                }
            )["passed"]
        )
        self.assertFalse(
            probe.judge_g2_curvature_seam(
                {
                    "g1_status": "failed",
                    "sampled_g2": {"status": "passed", "max_abs_curvature_diff_per_mm": 0.0},
                }
            )["passed"]
        )


if __name__ == "__main__":
    unittest.main()
