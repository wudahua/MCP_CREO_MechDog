"""FEAT-306: Offline unit tests for emblem_helpers & PS5 DualSense V9.2 realism plans."""

from __future__ import annotations

import json
import math
import unittest

from creo_mechdog.emblem_helpers import (
    light_blocker_baffle_ops,
    staggered_micro_hole_array_entities,
    vector_emblem_loops_entities,
)
from creo_mechdog.schema import validate_operations
from examples.ps5_dualsense import v8_parts as v8
from examples.ps5_dualsense import v91_parts as v91
from examples.ps5_dualsense import v92_parts as v92


class EmblemHelpersTests(unittest.TestCase):
    def test_vector_emblem_multi_loop_and_fillet(self):
        outer = [[0, 0], [6, 0], [6, 6], [0, 6]]
        hole = [[2, 2], [4, 2], [4, 4], [2, 4]]
        ents = vector_emblem_loops_entities(
            "em", [outer, hole], offset_xy=(1.0, -2.0), scale=1.0, corner_radius_mm=0.25
        )
        self.assertTrue(any(e["type"] == "arc" for e in ents))
        self.assertTrue(any(e["type"] == "line" for e in ents))

    def test_vector_emblem_rejects_invalid_inputs(self):
        sq = [[0, 0], [4, 0], [4, 4], [0, 4]]
        cases = [
            ("1bad", [sq], {}),
            ("ok", [], {}),
            ("ok", [[[0, 0], [1, 0], [2, 0]]], {}),  # zero area
            ("ok", [[[0, 0], [0.02, 0], [0.02, 1], [0, 1]]], {}),  # short edge
            ("ok", [[[0, 0], [4, 4], [4, 0], [0, 4]]], {}),  # self-intersecting bowtie
            ("ok", [sq, [[3, 1], [7, 1], [7, 3], [3, 3]]], {}),  # overlapping loops
            ("ok", [sq], {"scale": 0}),
            ("ok", [sq], {"scale": True}),
            ("ok", [sq], {"corner_radius_mm": -0.5}),
            ("ok", [sq], {"min_edge_mm": 0.0}),
        ]
        for prefix, loops, kwargs in cases:
            with self.subTest(prefix=prefix, kwargs=kwargs), self.assertRaises(ValueError):
                vector_emblem_loops_entities(prefix, loops, **kwargs)

    def test_staggered_micro_hole_array(self):
        ents = staggered_micro_hole_array_entities(
            "spk", [(5, 2.4), (4, 0.2)], radius_mm=0.58, pitch_x_mm=2.55, center_xy=(0.0, 0.0)
        )
        self.assertEqual(len(ents), 9)
        top_xs = sorted(e["center"][0] for e in ents if e["name"].startswith("spk_0_"))
        bot_xs = sorted(e["center"][0] for e in ents if e["name"].startswith("spk_1_"))
        self.assertEqual(len(top_xs), 5)
        self.assertEqual(len(bot_xs), 4)
        self.assertAlmostEqual(sum(top_xs), 0.0, places=4)
        self.assertAlmostEqual(sum(bot_xs), 0.0, places=4)
        self.assertAlmostEqual(bot_xs[0], 0.5 * (top_xs[0] + top_xs[1]), places=4)

    def test_staggered_micro_hole_rejects_overlap_and_bad_args(self):
        with self.assertRaises(ValueError):
            staggered_micro_hole_array_entities(
                "spk", [(3, 0.0)], radius_mm=0.6, pitch_x_mm=1.3, min_web_mm=0.2
            )
        with self.assertRaises(ValueError):
            staggered_micro_hole_array_entities("spk", [(True, 0.0)], radius_mm=0.5)
        with self.assertRaises(ValueError):
            staggered_micro_hole_array_entities("spk", [], radius_mm=0.5)
        with self.assertRaises(ValueError):
            staggered_micro_hole_array_entities("spk", [(2, 0.0)], radius_mm=0.0)

    def test_light_blocker_baffle_ops(self):
        ops = light_blocker_baffle_ops(
            "bfl",
            [[-10, -10], [10, -10], [10, 10], [-10, 10]],
            z_bottom_mm=5.15,
            thickness_mm=0.75,
            corner_radii=1.5,
            circular_cutouts=[(-5, 0, 1.5), {"center": [5, 0], "radius": 1.5}],
        )
        validate_operations(ops)
        self.assertEqual(len(ops), 4)
        self.assertEqual(ops[1]["depth"], 0.75)
        self.assertEqual(ops[3]["mode"], "cut")

    def test_light_blocker_rejects_overlapping_cutouts(self):
        with self.assertRaises(ValueError):
            light_blocker_baffle_ops(
                "bfl",
                [[-10, -10], [10, -10], [10, 10], [-10, 10]],
                z_bottom_mm=5.0,
                thickness_mm=0.8,
                circular_cutouts=[(0, 0, 2.0), (2.5, 0, 2.0)],
            )


class DualSenseV92Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plans = v92.all_v92_part_plans()

    def test_all_27_parts_valid_and_zero_hardcoded_ids(self):
        self.assertEqual(set(self.plans), set(v92.V92_PART_ORDER))
        self.assertEqual(len(self.plans), 27)
        for name, stages in self.plans.items():
            for stage in stages:
                with self.subTest(name=name):
                    validate_operations(stage)
                    text = json.dumps(stage, sort_keys=True)
                    self.assertNotRegex(text, r'"(?:edge_id|quilt_id)": *[0-9]')
                    self.assertNotRegex(text, r'"id": *[0-9]+, "kind": "(?:edge|quilt)"')

    def test_preserves_v91_master_shell_and_split(self):
        v91_plans = v91.all_v91_part_plans()
        for name in (
            "upper_shell",
            "lower_shell",
            "l1_bumper",
            "r1_bumper",
            "touchpad",
            "lightbar_l",
            "lightbar_r",
            "main_pcb",
            "battery_pack",
            "btn_create",
            "btn_options",
        ):
            self.assertEqual(self.plans[name], v91_plans[name])
        self.assertEqual(self.plans[v91.CORE][:-1], v91_plans[v91.CORE][:-1])

    def test_action_buttons_pearl_white_fine_icons(self):
        for sym in ("tri", "cir", "crs", "sqr"):
            ops, finish = self.plans[f"btn_{sym}"]
            self.assertEqual(ops[-2]["dimensioning"], "coordinates")
            assigns = finish[0]["assignments"]
            self.assertEqual(assigns[0]["rgb"], [0.94, 0.955, 0.98])
            self.assertEqual(assigns[0]["material"], "satin")
            self.assertEqual(assigns[1]["target"], {"kind": "feature", "label": "sym_cut"})
            self.assertEqual(assigns[1]["rgb"], [0.20, 0.22, 0.26])
        cir_ents = self.plans["btn_cir"][0][-2]["entities"]
        self.assertEqual(len(cir_ents), 96)  # 48 outer + 48 inner

    def test_dpad_rounded_shields_and_concentric_pockets(self):
        for d in ("up", "down", "left", "right"):
            ops, finish = self.plans[f"dpad_{d}"]
            self.assertTrue(any(e["type"] == "arc" for e in ops[0]["entities"]))
            self.assertEqual(ops[2]["references"][0]["edge"]["expected_count"], 10)
            self.assertEqual(finish[0]["assignments"][0]["rgb"], [0.94, 0.955, 0.98])
            pocket = v92.v92_dpad_pocket_entities(f"pk_{d}", d, clearance_mm=0.30)
            for key_e, pk_e in zip(ops[0]["entities"], pocket, strict=True):
                if key_e["type"] == "arc":
                    self.assertAlmostEqual(pk_e["radius"] - key_e["radius"], 0.30, places=5)
        up = self.plans["dpad_up"][0]
        self.assertAlmostEqual(up[0]["offset"], -1.8)
        self.assertAlmostEqual(up[0]["offset"] + up[1]["depth"], 1.65)

    def test_center_console_ps_emblem_mute_and_5plus4_speaker(self):
        ps_ops, ps_fin = self.plans["btn_ps"]
        emblem_sk = next(op for op in ps_ops if op["label"] == "ps_emblem_sk")
        self.assertGreater(len(emblem_sk["entities"]), 20)
        self.assertEqual(
            ps_fin[0]["assignments"][1]["target"], {"kind": "feature", "label": "ps_emblem_add"}
        )
        core_ops = self.plans[v91.CORE][-1]
        spk_sk = next(op for op in core_ops if op["label"] == "chin_spk_sk")
        self.assertEqual(len(spk_sk["entities"]), 9)
        self.assertTrue(any(op.get("label") == "chin_mled_cut" for op in core_ops))
        cav_sk = next(op for op in core_ops if op["label"] == "core_cavity_sk")
        self.assertAlmostEqual(cav_sk["offset"], 6.2)
        recolor = v92.v92_recolor_op()
        self.assertIn("btn_mute", recolor["families"]["v92_mute"])
        self.assertIn(v92.LIGHT_BLOCKER, recolor["families"]["v92_baffle"])

    def test_compact_thumbsticks_profile(self):
        for name, cx in (("stick_l", -21.0), ("stick_r", 21.0)):
            ents = {e["name"]: e for e in self.plans[name][0][0]["entities"]}
            stalk_r0 = abs(ents["stalk"]["start"][0] - cx)
            stalk_r1 = abs(ents["stalk"]["end"][0] - cx)
            self.assertTrue(3.6 <= stalk_r0 <= 3.9 and 3.6 <= stalk_r1 <= 3.9)
            max_ctrl_z = max(p[1] for p in ents["outer_lip"]["control_points"])
            self.assertTrue(24.5 <= max_ctrl_z <= 25.2)

    def test_light_blocker_encloses_pcb_height_and_boss_cutouts(self):
        ops = self.plans[v92.LIGHT_BLOCKER][0]
        self.assertAlmostEqual(ops[0]["offset"], 5.15)
        self.assertAlmostEqual(ops[1]["depth"], 0.75)
        self.assertEqual(len(ops[2]["entities"]), 4)
        self.assertGreater(ops[0]["offset"], 4.80)

    def test_assembly_pockets_clearances_and_7_views(self):
        frames = [
            dict(
                hit=True,
                point_mm=[x, y, 17.0],
                normal=[0.0, 0.0, 1.0],
                tangent_u=[1.0, 0.0, 0.0],
                tangent_v=[0.0, 1.0, 0.0],
            )
            for _, x, y in v8.V8_FRONT_KEY_CENTERS
        ]
        validate_operations(v92.v92_upper_shell_normal_pockets_ops(frames))
        stages = v92.v92_assembly_stages({k: f"{i:032x}" for i, k in enumerate(self.plans)}, frames)
        self.assertEqual([len(s) for s in stages], [18, 1, 9])
        for stage in stages:
            validate_operations(stage)
        pairs = v92.v92_clearance_pairs()
        self.assertEqual(len(pairs), 38)
        self.assertEqual(len({frozenset((p["a"], p["b"])) for p in pairs}), 38)
        self.assertEqual({p[k] for p in pairs for k in ("a", "b")}, set(self.plans))
        views = v92.v92_focused_views()
        self.assertEqual(
            set(views),
            {"front", "iso", "right", "back", "touchpad_chin", "icons", "dpad_closeup"},
        )
        for view in views.values():
            self.assertEqual((view["width_px"], view["height_px"]), (1920, 1080))
            self.assertTrue(math.isfinite(view["padding_ratio"]))


if __name__ == "__main__":
    unittest.main()
