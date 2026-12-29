import math
import unittest

from creo_mechdog.bspline_periodic import periodic_bspline_to_clamped
from creo_mechdog.schemas.entities import Polyline


class ClosedProfiles(unittest.TestCase):
    def test_single_seam(self):
        points = [[0, 0], [2, 0], [1, 3]]
        for supplied in (points, points + points[:1]):
            model = Polyline(type="spline", name="rim", points=supplied, closed=True)
            self.assertEqual(model.points, points)
        with self.assertRaises(ValueError):
            Polyline(type="spline", name="rim", points=points[:2] + points[:1], closed=True)

    def test_open_keeps_endpoint(self):
        points = [[0, 0], [2, 0], [1, 3], [0, 0]]
        self.assertEqual(Polyline(type="spline", name="rim", points=points).points, points)

    def test_periodic_bspline_83_exact_closure_and_uniform_weights(self):
        n = 83
        pts = [
            [
                23.12345 * math.cos(t) + 2.1 * math.cos(3 * t),
                18.23456 * math.sin(t) + 1.1 * math.sin(2 * t),
            ]
            for t in [i * 2.0 * math.pi / n for i in range(n)]
        ]
        # Default weights=None: exact closure
        cp_def, kn_def, w_def, _ = periodic_bspline_to_clamped(pts, 3, None, None)
        self.assertEqual(len(cp_def), n + 3)
        self.assertEqual(len(kn_def), n + 7)
        self.assertIsNone(w_def)
        self.assertEqual(cp_def[0], cp_def[-1])

        # Uniform weights=1.0: normalized to None, exact closure
        cp_ones, kn_ones, w_ones, _ = periodic_bspline_to_clamped(pts, 3, None, [1.0] * n)
        self.assertIsNone(w_ones)
        self.assertEqual(cp_ones, cp_def)
        self.assertEqual(kn_ones, kn_def)
        self.assertEqual(cp_ones[0], cp_ones[-1])

        # Non-uniform rational weights: preserved and exact endpoint equality
        weights = [1.0 + 0.1 * (i % 3) for i in range(n)]
        cp_rat, _, w_rat, _ = periodic_bspline_to_clamped(pts, 3, None, weights)
        self.assertIsNotNone(w_rat)
        self.assertEqual(cp_rat[0], cp_rat[-1])
        self.assertEqual(w_rat[0], w_rat[-1])
