import copy
import json
import math
import unittest

from creo_mechdog.stl_adaptive import check_section_errors, plan_adaptive_lofts


def level(z, shift=0):
    points = [(shift, 0), (shift + 8, 0), (shift + 8, 8), (shift, 8), (shift, 0)]
    return z, [points]


def plan(rows, **kw):
    options = dict(max_gap_mm=4, max_shift_mm=3, tolerance_mm=0.1)
    return plan_adaptive_lofts(rows, **(options | kw))


class AdaptiveTests(unittest.TestCase):
    def test_linear_nonuniform_and_pinned(self):
        rows = [level(z, z / 4) for z in (-3, -2, -1, 0, 2, 3)]
        old = copy.deepcopy(rows)
        result = plan(rows)
        self.assertEqual(result["selected_indices"], [0, 3, 5])
        self.assertEqual(result["linear_peak_mm"], 0)
        self.assertTrue(result["requires_measurement"])
        self.assertEqual(plan(rows, required_indices=[1])["selected_indices"], [0, 1, 3, 5])
        self.assertEqual(rows, old)

    def test_local_peak_inserts_sections_and_reports_residual(self):
        rows = [level(i, x) for i, x in enumerate([0, 0, 1, 0, 0, 0.05, 0])]
        result = plan(rows)
        self.assertIn(2, result["selected_indices"])
        self.assertAlmostEqual(result["linear_peak_mm"], 0.05)
        self.assertLessEqual(plan(rows, tolerance_mm=0.01)["linear_peak_mm"], 0.01)

    def test_shared_rings_and_stable_alignment(self):
        rows = [level(i, i % 2) for i in range(11)]
        p = rows[5][1][0]
        p[:] = p[2:] + p[1:3]
        result = plan(rows, max_sections=4)
        self.assertEqual(result["selected_indices"], list(range(11)))
        parts = result["segments"]
        self.assertEqual(len(parts), 4)
        for part in parts:
            args = part["loft_args"]
            self.assertEqual(args["interpolation"], "smooth")
            self.assertFalse(args["replace_if_exists"])
            self.assertTrue(3 <= len(args["sections"]) <= 4)
            self.assertEqual(args["sections"][0]["offset"], 0)
        for a, b in zip(parts, parts[1:]):
            self.assertEqual(a["indices"][-1], b["indices"][0])
            end = a["loft_args"]["sections"][-1]
            self.assertEqual(a["base_z_mm"] + end["offset"], b["base_z_mm"])
            self.assertEqual(end["entities"], b["loft_args"]["sections"][0]["entities"])
        json.dumps(result, allow_nan=False)

    def test_retained_shift_limit(self):
        result = plan([level(i, i) for i in range(5)], max_shift_mm=1)
        self.assertEqual(result["selected_indices"], list(range(5)))

    def test_never_span_a_barrier(self):
        for bad in [(1, []), (1, level(1)[1] * 2), (1, [[(0, 0), (1, 1)]]), level(1, 4)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan([level(0), bad, level(2)])
        with self.assertRaises(ValueError):
            plan([level(0), level(1), level(6)])

    def test_bad_options(self):
        for kw in [
            dict(tolerance_mm=math.nan),
            dict(tolerance_mm=0),
            dict(tolerance_mm=True),
            dict(max_sections=3),
            dict(max_sections=7),
            dict(required_indices=[False]),
            dict(required_indices=[3]),
            dict(required_indices=None),
        ]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                plan([level(i) for i in range(3)], **kw)


class MeasurementTests(unittest.TestCase):
    def test_peak_not_mean_and_distinct_joint_sides(self):
        measurements = [(0, 0, 0), (0, 1, 0.1), (1, 1, 0.11), (1, 2, 0)]
        result = check_section_errors([0, 1, 1, 2], measurements, tolerance_mm=0.1)
        self.assertFalse(result["samples_passed"])
        self.assertEqual(result["failed_indices"], [2])
        self.assertEqual(result["worst_index"], 2)
        self.assertEqual(result["peak_mm"], 0.11)
        self.assertTrue(
            check_section_errors([0, 1], measurements[:2], tolerance_mm=0.1)["samples_passed"]
        )
        measurements[2] = measurements[1]
        with self.assertRaises(ValueError):
            check_section_errors([0, 1, 1, 2], measurements, tolerance_mm=0.1)

    def test_invalid_evidence(self):
        for bad in [(0, 2, 0), (False, 1, 0), (0, 1, -1), (0, 1, math.inf), (0, 1)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_section_errors([0, 1], [(0, 0, 0), bad], tolerance_mm=1)
        for schedule in [[], [0], [1, 0], [0, 1, 1], [0, 0, 1], [0, 1, 1, 1, 2]]:
            with self.assertRaises(ValueError):
                check_section_errors(schedule, [(0, z, 0) for z in schedule], tolerance_mm=1)
        with self.assertRaises(ValueError):
            check_section_errors([0, 1], [(0, 0, 0)], tolerance_mm=1)
