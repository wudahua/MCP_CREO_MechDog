"""FEAT-304 analytic parting and V9.1 regression checks."""

import json
import math
import unittest

from creo_mechdog.parting_helpers import (
    complementary_dual_tone_cut_ops,
    conformal_bay_and_cap_entities,
    rounded_polygon_entities,
)
from creo_mechdog.schema import validate_operations
from examples.ps5_dualsense import v8_parts as v8
from examples.ps5_dualsense import v91_parts as v91

BOX = [[0, 0], [20, 0], [20, 10], [0, 10]]


class PartingTests(unittest.TestCase):
    def test_concentric_offsets_both_windings(self):
        for sign in (1, -1):
            bay, cap = conformal_bay_and_cap_entities(
                "bay", BOX[::sign], corner_radii=[4, 4, 2, 2], clearance_mm=0.4
            )
            for a, b in zip(bay[::2], cap[::2], strict=True):
                self.assertEqual(a["dir"], sign)
                self.assertEqual(a["center"], b["center"])
                self.assertAlmostEqual(a["radius"] - b["radius"], 0.4)
            self.assertAlmostEqual(math.dist(bay[1]["start"], cap[1]["start"]), 0.4)

    def test_concave_pair(self):
        cuts = complementary_dual_tone_cut_ops(
            "trim",
            [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]],
            gap_mm=0.38,
            corner_radii=2,
            z_top_mm=30,
            z_bottom_mm=-50,
        )
        for ops in cuts:
            validate_operations(ops)
            self.assertEqual(ops[1]["depth"], 80)
        self.assertEqual(cuts[1][1]["cut_side"], "outside")
        for a, b in zip(cuts[0][0]["entities"][::2], cuts[1][0]["entities"][::2], strict=True):
            self.assertAlmostEqual((a["radius"] - b["radius"]) * a["dir"], 0.38)

    def test_invalid_geometry(self):
        for points, radius, offset in [
            (BOX, 5, 0),
            (BOX, 2, -2),
            (BOX, 0, -6),
            (BOX, [1, 2], 0),
            (BOX, True, 0),
            (BOX, math.inf, 0),
            (BOX, -1, 0),
            (BOX, 1, math.nan),
            (BOX + [BOX[0]], 1, 0),
            (BOX[:2] + BOX[3:] + BOX[2:3], 1, 0),
            ([[1, 0], [2, 0], [3, 0]], 0, 0),
        ]:
            with (
                self.subTest(points=points, radius=radius, offset=offset),
                self.assertRaises(ValueError),
            ):
                rounded_polygon_entities("cut", points, radius, offset_mm=offset)

    def test_invalid_arguments(self):
        for gap in (0, -1, True, math.nan):
            with self.assertRaises(ValueError):
                complementary_dual_tone_cut_ops("gap", BOX, gap_mm=gap, z_top_mm=3, z_bottom_mm=-3)
            with self.assertRaises(ValueError):
                conformal_bay_and_cap_entities("cap", BOX, clearance_mm=gap, corner_radii=2)
        for segments in (0, 1.5, True, 65):
            with self.assertRaises(ValueError):
                rounded_polygon_entities("test", BOX, 1, arc_segments=segments)


class SilhouetteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plans = v91.all_v91_part_plans()

    def test_every_stage(self):
        self.assertEqual(set(self.plans), set(v8.V8_PART_ORDER) - {"black_chin"} | {v91.CORE})
        for name, stages in self.plans.items():
            for stage in stages:
                with self.subTest(name=name):
                    validate_operations(stage)
                    text = json.dumps(stage, sort_keys=True)
                    self.assertNotRegex(text, r'"(?:edge_id|quilt_id)": *[0-9]')
                    self.assertNotRegex(text, r'"id": *[0-9]+, "kind": "(?:edge|quilt)"')

    def test_shared_master_and_silhouette(self):
        upper = self.plans["upper_shell"]
        for name in ("lower_shell", v91.CORE):
            self.assertEqual(self.plans[name][:5], upper[:5])
        sections = v91.BODY_SECTIONS
        self.assertEqual(sections[0][1:], sections[1][1:])
        self.assertGreater(sections[3][1], -24)
        self.assertEqual(sorted(s[1] for s in sections), [s[1] for s in sections])
        rings, _, tip, _ = v91.build_v91_oblique_grip_stations()
        self.assertEqual(len(rings), 6)
        self.assertLess(v91.PARTING_RIGHT[-1][1], tip[1])
        jacket, liner = v91.v91_parting_ops()
        for a, b in zip(jacket[0]["entities"], liner[0]["entities"], strict=True):
            if a["type"] == "arc":
                self.assertEqual(a["center"], b["center"])
                gap = abs(a["radius"] - b["radius"])
            else:
                gap = math.dist(a["start"], b["start"])
            self.assertAlmostEqual(gap, 0.38)

    def test_pad_and_lights(self):
        pad = next(op for op in v91.v91_touchpad_ops() if op["label"] == "tp_sk")
        for arc, radius in zip(pad["entities"][::2], [4.5, 4.5, 2, 2], strict=True):
            self.assertAlmostEqual(arc["radius"], radius)
        for side in (-1, 1):
            light = v91.v91_lightbar_ops(side)[0]
            self.assertAlmostEqual(16 - light["plane"]["origin"][2], 0.4)
            a, b = light["entities"][3], light["entities"][7]
            x, y = a["start"]
            u, v = a["end"]
            w, z = b["start"]
            width = abs((u - x) * (z - y) - (v - y) * (w - x)) / math.hypot(u - x, v - y)
            self.assertTrue(0.50 <= width <= 0.60)

    def test_assembly_queries_pairs_views(self):
        frames = [
            dict(
                hit=True,
                point_mm=[x, y, 17],
                normal=[0, 0, 1],
                tangent_u=[1, 0, 0],
                tangent_v=[0, 1, 0],
            )
            for _, x, y in v8.V8_FRONT_KEY_CENTERS
        ]
        validate_operations(v8.v8_upper_shell_normal_pockets_ops(frames))
        stages = v91.v91_assembly_stages({k: f"{i:032x}" for i, k in enumerate(self.plans)}, frames)
        self.assertEqual([len(s) for s in stages], [17, 1, 9])
        for stage in stages:
            validate_operations(stage)
        pairs = v91.v91_clearance_pairs()
        self.assertEqual(len({frozenset((p["a"], p["b"])) for p in pairs}), 33)
        self.assertEqual({p[k] for p in pairs for k in ("a", "b")}, set(self.plans))
        views = v91.v91_focused_views()
        self.assertEqual(
            set(views), {"front", "back", "right", "iso", "grip_shoulder", "touchpad_chin"}
        )
        for view in views.values():
            self.assertEqual((view["width_px"], view["height_px"]), (1920, 1080))

    def test_shoulder_return_and_rear_locator(self):
        for side in (-1, 1):
            bay, cap = v91._shoulder(side)
            # The inner return rises towards the pad to avoid a broad triangular cap.
            self.assertGreater(cap[1]["start"][1], 36)
            self.assertLess(cap[3]["end"][1], 31)
            for a, b in zip(bay[::2], cap[::2], strict=True):
                self.assertAlmostEqual(abs(a["radius"] - b["radius"]), 0.38)
        stop, add = self.plans["lower_shell"][-1]
        self.assertEqual(add["mode"], "add")
        self.assertLess(stop["offset"] - add["depth"], -10.2)
        self.assertAlmostEqual(stop["entities"][1]["start"][1] - 9.5, 3)

    def test_skirt_keeps_dpad_crown_height(self):
        up = self.plans["dpad_up"][0]
        self.assertGreater(up[0]["offset"], -2.2)
        self.assertAlmostEqual(up[0]["offset"] + up[1]["depth"], 1.65)
