"""Offline pattern checks use an independent design, never a fitted center."""

import math
import unittest
from copy import deepcopy

from creo_mechdog.hole_pattern_check import compare_hole_pattern

DESIGN = [(10, 0), (0, 10), (-10, 0), (0, -10)]


def circle(x, y, diameter=6.4):
    return dict(kind="circle", xy_mm=[x, y], diameter_mm=diameter)


def check(items, **changes):
    spec = dict(
        expected_xy_mm=DESIGN,
        origin_mm=(0, 0),
        diameter_mm=6.4,
        search_radius_mm=3,
        position_tol_mm=0.01,
        diameter_tol_mm=0.01,
        angle_tol_deg=0.01,
    )
    return compare_hole_pattern(items, **(spec | changes))


class PatternTests(unittest.TestCase):
    def setUp(self):
        self.items = [circle(*p) for p in DESIGN]

    def test_permuted_and_read_only(self):
        items = self.items[::-1]
        before = deepcopy(items)
        result = check(items)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual([r["candidates"] for r in result["rows"]], [[3], [2], [1], [0]])
        self.assertEqual(items, before)

    def test_equal_area_square(self):
        self.items[0] = dict(kind="square", xy_mm=[10, 0], side_mm=3.2 * math.sqrt(math.pi))
        result = check(self.items)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["rows"][0]["issues"], ["WRONG_SHAPE"])

    def test_single_offset_and_wrong_diameter(self):
        self.items[0] = circle(11, 0, 6.7)
        result = check(self.items)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["rows"][0]["issues"], ["WRONG_DIAMETER", "OFFSET"])
        self.assertNotIn("translation_mm", result)
        self.assertTrue(all(not r["issues"] for r in result["rows"][1:]))

    def test_translation_keeps_every_error(self):
        result = check([circle(x + 1, y) for x, y in DESIGN])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["translation_mm"], [1, 0])
        self.assertEqual(result["residual_max_mm"], 0)
        self.assertTrue(all("OFFSET" in r["issues"] for r in result["rows"]))

    def test_different_offsets(self):
        items = [circle(x + 1, y) for x, y in DESIGN]
        items[2] = circle(-9.1, 0)
        self.assertNotIn("translation_mm", check(items))

    def test_wrap_around_design_origin(self):
        result = check([circle(12, 2.999)], expected_xy_mm=[(12, 3)], origin_mm=(2, 3))
        self.assertEqual(result["status"], "PASS")
        self.assertAlmostEqual(result["rows"][0]["azimuth_error_deg"], -0.00573, places=5)
        result = check([circle(10, -0.005)], expected_xy_mm=[(10, 0)])
        self.assertEqual(result["rows"][0]["issues"], ["ANGLE"])

    def test_missing_and_extra(self):
        result = check(self.items[1:] + [circle(30, 10)])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["extra_indices"], [3])
        self.assertEqual(result["rows"][0]["issues"], ["NO_MATCH"])
        self.assertEqual(check([])["status"], "FAIL")

    def test_inclusive_limits_and_search_boundary(self):
        self.items[0] = circle(10.5, 0, 6.5)
        self.items[1] = circle(0, 10, 6.3)
        result = check(self.items, position_tol_mm=0.5, diameter_mm=6, diameter_tol_mm=0.5)
        self.assertEqual(result["status"], "PASS")
        self.items[0] = circle(13, 0)
        result = check(self.items)
        self.assertEqual(result["rows"][0]["issues"], ["OFFSET"])
        self.assertEqual(result["extra_indices"], [])
        self.items[0] = circle(13.01, 0)
        result = check(self.items)
        self.assertEqual(result["rows"][0]["issues"], ["NO_MATCH"])
        self.assertEqual(result["extra_indices"], [0])

    def test_decimal_diameter_tolerance(self):
        self.items[0] = circle(10, 0, 6.3)
        self.assertEqual(check(self.items, diameter_tol_mm=0.1)["status"], "PASS")
        self.items[0] = circle(10, 0, 6.29999)
        self.assertEqual(check(self.items, diameter_tol_mm=0.1)["status"], "FAIL")

    def test_decimal_position_and_search_limits(self):
        result = check([circle(6.4, 0)], expected_xy_mm=[(6.3, 0)], position_tol_mm=0.1)
        self.assertEqual(result["status"], "PASS")
        result = check([circle(6.4, 0)], expected_xy_mm=[(6.3, 0)], search_radius_mm=0.1)
        self.assertEqual(result["rows"][0]["issues"], ["OFFSET"])

    def test_unexpected_opening_alone_fails(self):
        result = check(self.items + [circle(40, 0)])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["extra_indices"], [4])
        self.assertFalse(any(r["issues"] for r in result["rows"]))

    def test_observed_at_origin_has_no_azimuth(self):
        result = check([circle(0, 0)], expected_xy_mm=[(1, 0)], position_tol_mm=2)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["rows"][0]["issues"], ["UNDEFINED_ANGLE"])

    def test_multiple_candidates_or_shared_hole(self):
        result = check(self.items + [circle(11, 0)])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["rows"][0]["issues"], ["AMBIGUOUS"])
        result = check([circle(10, 0)], expected_xy_mm=[(9, 0), (11, 0)])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertTrue(all(r["issues"] == ["AMBIGUOUS"] for r in result["rows"]))

    def test_invalid_measurement(self):
        for item in (
            circle(True, 0),
            circle(10, math.inf),
            circle(10, 0, math.nan),
            circle(10, 0, 0),
            circle(10**500, 0),
            circle(10, 0) | {"side_mm": 5},
            dict(kind="square", xy_mm=[10, 0], diameter_mm=6, side_mm=5),
            {},
            dict(kind="square", xy_mm=[10, 0]),
        ):
            with self.subTest(item=item):
                self.assertEqual(check([item])["status"], "UNKNOWN")

    def test_invalid_design(self):
        for change in (
            dict(expected_xy_mm=[]),
            dict(expected_xy_mm=10),
            dict(origin_mm=(math.inf, 0)),
            dict(diameter_mm=True),
            dict(expected_xy_mm=DESIGN * 2),
            dict(expected_xy_mm=[(0, 0)]),
            dict(position_tol_mm=3),
            dict(angle_tol_deg=math.nan),
            dict(diameter_tol_mm=-1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(self.items, **change)
