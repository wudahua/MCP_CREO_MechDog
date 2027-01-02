import copy
import json
import math
import unittest

from creo_mechdog.stl_seam import plan_seam_blend


def level(z, dx=0):
    path = [(dx, 0), (dx + 8, 0), (dx + 8, 6), (dx, 6), (dx, 0)]
    return [z, [path]]


def plan(rows, **overrides):
    options = dict(seam_index=1, max_gap_mm=3, max_shift_mm=3, max_angle_deg=60)
    return plan_seam_blend(rows, **(options | overrides))


class SeamBlendTest(unittest.TestCase):
    def test_angle_and_seed_inputs(self):
        rows = [level(-2), level(0), level(1, 1)]
        original = copy.deepcopy(rows)
        result = plan(rows)
        self.assertEqual(rows, original)
        self.assertEqual(result["base_z_mm"], -2)
        self.assertEqual(result["blocked_indices"], [])
        self.assertTrue(result["local_envelope_only"] and result["artificial_end_caps"])
        args = result["loft_args"]
        self.assertEqual(args["interpolation"], "smooth")
        self.assertFalse(args["replace_if_exists"])
        self.assertTrue(args["assertions"]["require_solid"])
        self.assertEqual([s["offset"] for s in args["sections"]], [0, 2, 3])
        samples = result["straight_estimates"][0]["samples"]
        self.assertEqual(len(samples), 12)
        for j, s in enumerate(samples):
            self.assertEqual(s["edge"], j // 3)
            self.assertEqual(s["fraction"], (j % 3) / 2)
            self.assertAlmostEqual(s["angle_deg"], 45 if s["edge"] % 2 else 0)
        json.dumps(result, allow_nan=False)

    def test_aligned_unequal_spans(self):
        rows = [level(0), level(2, 1), level(3, 1.5)]
        rows[1][1][0].reverse()
        p = rows[2][1][0]
        rows[2][1][0] = p[2:] + p[1:3]
        self.assertAlmostEqual(plan(rows)["straight_estimates"][0]["peak_deg"], 0)

    def test_obtuse_changes_do_not_fold_to_acute(self):
        result = plan([level(0), level(1, 2), level(2)], max_angle_deg=90)
        self.assertAlmostEqual(
            result["straight_estimates"][0]["peak_deg"], math.degrees(2 * math.atan(2))
        )
        self.assertEqual(result["blocked_indices"], [1])
        self.assertIsNone(result["loft_args"])

    def test_protect_other_sections_in_window(self):
        result = plan([level(i, int(i == 5)) for i in range(6)], max_angle_deg=10)
        self.assertEqual(result["straight_estimates"][0]["peak_deg"], 0)
        self.assertEqual(result["blocked_indices"], [4])
        self.assertIsNone(result["loft_args"])

    def test_block_disconnected_levels(self):
        for middle in ([1, []], [1, level(1)[1] * 2], [1, [[(0, 0), (0, 1)]]], level(1, 5)):
            with self.subTest(middle=middle), self.assertRaises(ValueError):
                plan([level(0), middle, level(2)])
        for heights in ((0, 1), range(7), (0, 4, 5), (0, 1, 1)):
            with self.subTest(heights=heights), self.assertRaises(ValueError):
                plan([level(i) for i in heights])

    def test_invalid_limits(self):
        rows = [level(0), level(1), level(2)]
        for index in (0, 2, True, 1.0):
            with self.assertRaises(ValueError):
                plan(rows, seam_index=index)
        for angle in (True, 0, -1, 180, math.nan, math.inf):
            with self.assertRaises(ValueError):
                plan(rows, max_angle_deg=angle)
