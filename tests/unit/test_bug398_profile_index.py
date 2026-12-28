"""Deterministic geometry and work counters for periodic sketch preflight."""

import math
import unittest
from unittest.mock import patch

from creo_mechdog import endpoint_welding as weld
from creo_mechdog import profile_diagnostics as diag
from creo_mechdog.schemas.entities import BSpline


class ProfileIndex(unittest.TestCase):
    def test_periodic_weight_equivalence_and_bounded_candidates(self):
        pts = [
            [25 * math.cos(i * math.pi / 40), 25 * math.sin(i * math.pi / 40)] for i in range(80)
        ]
        reports = []
        diag._sample_bspline.cache_clear()
        for weights in (None, [1.0] * 80):
            entity = BSpline(
                type="b_spline",
                name="ring",
                degree=3,
                periodic=True,
                control_points=pts,
                weights=weights,
            ).model_dump(exclude_none=True)
            with (
                patch.object(weld, "_distance", wraps=weld._distance) as distance,
                patch.object(diag, "_intersections", wraps=diag._intersections) as intersect,
            ):
                curves, candidates, _, _ = weld._plan([entity], None)
                self.assertEqual(len(curves), 5312)
                self.assertFalse(candidates)
                self.assertLess(distance.call_count, 10 * len(curves))
                reports.append(diag.analyze_profile([entity]))
                self.assertLess(intersect.call_count, 25 * len(curves))
        self.assertEqual(diag._sample_bspline.cache_info().misses, 1)
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(reports[0]["closed_contour_count"], 1)

    def test_first_representative_and_negative_cells(self):
        nodes = diag._Nodes(1.0)
        self.assertEqual([nodes.add((x, 0)) for x in (-1.1, 0.4, -0.65)], [0, 1, 0])
        grid = diag._PointGrid(1)
        grid.insert((0, 0), 0)
        grid.remaining = 0
        with self.assertRaises(diag.ProfileBudgetExceeded):
            grid.nearby((0, 0))

    def test_bounds_keep_all_crossings_and_overlaps(self):
        lines = [
            diag.Curve(str(i), "line", start=(float(i), -1.0), end=(float(32 - i), 1.0))
            for i in range(33)
        ]
        lines.append(lines[4])
        index = diag._IntersectionIndex(lines)
        for i, line in enumerate(lines):
            expected = {j for j in range(i + 1, len(lines)) if diag._intersections(line, lines[j])}
            self.assertTrue(expected.issubset(index.candidates(line, i + 1)))
