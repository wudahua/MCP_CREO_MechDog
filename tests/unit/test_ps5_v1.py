import json
import math
import unittest
from copy import deepcopy
from itertools import product
from pathlib import Path

from examples.ps5_dualsense.v1_checks import complete, grip, right_extent, risk, validate_chain

BASE = Path(__file__).resolve().parents[2] / "examples" / "ps5_dualsense"
REF = json.loads((BASE / "reference_geometry.json").read_text())
PLAN = json.loads((BASE / "v1_frozen_assertions.json").read_text())


class FrozenTests(unittest.TestCase):
    def test_linkage(self):
        for width, major, drop in product((155, 160, 165), (34, 35), (34, 38, 42)):
            data = grip(REF, width, major, drop)
            dx = width / 2 - PLAN["linkage"]["x_right_nominal_max"]
            for key, (x, y, z) in data["spine_points_mm"].items():
                orig = REF["grip"]["spine_points_mm"][key]
                self.assertAlmostEqual(x - orig[0], dx)
                self.assertEqual((y, z), (orig[1], -drop if key == "P3" else orig[2]))
            self.assertEqual(data["sections"][1]["semi_major_mm"] * 2, major)
            bounds = []
            for s in data["sections"]:
                bounds.append(
                    max(
                        s["origin_mm"][0]
                        + s["major_axis_dir"][0] * s["semi_major_mm"] * math.cos(t)
                        + s["minor_axis_dir"][0] * s["semi_minor_mm"] * math.sin(t)
                        for t in (i * math.tau / 1024 for i in range(1024))
                    )
                )
                self.assertLessEqual(bounds[-1], width / 2 + 1e-9)
            self.assertAlmostEqual(max(bounds), width / 2)
        with self.assertRaises(ValueError):
            grip(REF, 160, 50, 38)

    def test_degenerate(self):
        s = deepcopy(REF["grip"]["sections"][0])
        s.update(normal=[1, 0, 0], major_axis_dir=[0, 1, 0], minor_axis_dir=[0, 0, 1])
        with self.assertRaises(ValueError):
            right_extent(s)

    def test_thresholds(self):
        self.assertEqual(
            [risk(r) for r in (None, math.nan, 2, 2.001, 2.4999, 2.5)],
            ["incomplete", "incomplete", "hard_fail", "warning", "warning", "pass"],
        )

    def test_plans(self):
        ops = PLAN["operations"]
        for keys in (("drop",), ("seam", "mirror", "join", "v1_shell"), ("tip", "tip_shell")):
            validate_chain([ops[key] for key in keys])
        with self.assertRaisesRegex(ValueError, "broken alias"):
            validate_chain([ops["join"]])
        for kind in ("edge", "quilt"):
            bad = deepcopy(ops["mirror"])
            bad[0]["references"] = [{"kind": kind, "id": 22}]
            with self.assertRaises(ValueError):
                validate_chain([bad])

    def test_incomplete(self):
        e = dict(
            PLAN["required"],
            width=160,
            depth=106,
            height=66,
            min_z=-44,
            wall_mm=[2] * 4,
            coverage=[1, 1],
            max_g1_angle_deg=0.099,
            sampled_g2=0.01,
            all_faces_complete=True,
            draft_both_complete=True,
            local_min_concave_radius_mm=2.5,
        )
        self.assertTrue(complete(PLAN, e))
        for k in e:
            self.assertFalse(complete(PLAN, {**e, k: None}), k)
        for change in (
            dict(coverage=[1, 0.99]),
            dict(max_g1_angle_deg=0.1),
            dict(wall_mm=[2] * 3),
            dict(open_edges=1),
            dict(width=161),
        ):
            self.assertFalse(complete(PLAN, e | change))

    def test_positions_do_not_prove_seam_continuity(self):
        from examples.ps5_dualsense.v1_checks import seam_evidence

        seam = dict(
            edge_ids=[1, 2],
            samples_total=66,
            angle_samples=66,
            angle_failures=0,
            max_normal_angle_deg=0,
            sampled_g1=dict(status="passed"),
            sampled_g2=dict(
                status="passed",
                expected_stations=66,
                measured_stations=66,
                max_abs_curvature_diff_per_mm=0,
            ),
            coverage=[
                dict(edge_id=i, paired_samples=33, evaluated_samples=33, coverage_ratio=1.0)
                for i in (1, 2)
            ],
        )
        receipt = dict(model_id="m", revision=2, readonly=True, seam=seam)
        self.assertIsNotNone(seam_evidence(PLAN, receipt, "m", 2))
        self.assertIsNone(seam_evidence(PLAN, receipt, "m", 3))
        seam["sampled_g2"]["measured_stations"] = 0
        self.assertIsNone(seam_evidence(PLAN, receipt, "m", 2))
        seam.update(
            angle_samples=0,
            angle_failures=66,
            max_normal_angle_deg=None,
            sampled_g1=dict(status="incomplete"),
            sampled_g2=dict(status="incomplete"),
        )
        self.assertIsNone(seam_evidence(PLAN, receipt, "m", 2))
