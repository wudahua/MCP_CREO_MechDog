"""Synthetic ordered boundary walks and matched parallel sections."""

import copy
import json
import math
import unittest
from unittest.mock import patch

from creo_mechdog import generic_bridge
from creo_mechdog.stl_sections import build_section_loft_plan, classify_boundary


def ring(z, bump=0):
    return [(0, 0, z), (5, -bump, z), (10, 0, z), (10, 6, z), (0, 6, z), (0, 0, z)]


def plan(*rings, tol=0.01, budget=64):
    return build_section_loft_plan(rings, chord_tolerance_mm=tol, max_segments=budget)


class BoundaryTests(unittest.TestCase):
    def test_small_gap_remains_open(self):
        path = ring(0)
        path[-1] = (0, 0.00001, 0)
        d = classify_boundary(path, planarity_tolerance=1)
        self.assertEqual(d["kind"], "open_chain")
        self.assertAlmostEqual(d["endpoint_gap"], 0.00001)

    def test_oblique_plane_and_reversal(self):
        path = [(x + 10, y - 17, 3 * x - 2 * y) for x, y, _ in ring(0)]
        a, b = [classify_boundary(p, planarity_tolerance=0.001) for p in (path, path[::-1])]
        self.assertEqual(a["kind"], "planar_loop")
        self.assertLess(a["max_plane_distance"], 1e-10)
        self.assertAlmostEqual(a["length"], b["length"])
        self.assertLess(math.dist(a["normal"], [-x for x in b["normal"]]), 1e-10)

    def test_spatial_loop_and_cancelled_normal(self):
        path = ring(0)
        path[2] = (10, 0, 1)
        self.assertEqual(classify_boundary(path, planarity_tolerance=0.01)["kind"], "spatial_loop")
        line = [(0, 0, 0), (1, 1, 1), (2, 2, 2), (0, 0, 0)]
        self.assertEqual(
            classify_boundary(line, planarity_tolerance=0.01)["kind"], "indeterminate_loop"
        )

    def test_bad_paths(self):
        for bad in (
            [],
            [(0, 0, 0)] * 3,
            ring(0) + [(1, 2, 3)],
            ring(math.inf),
            ring(True),
            [(0, 0), (1, 1)],
        ):
            with self.assertRaises(ValueError):
                classify_boundary(bad, planarity_tolerance=0.001)
        for tol in (math.nan, 0, True):
            with self.assertRaises(ValueError):
                classify_boundary(ring(0), planarity_tolerance=tol)


class LoftTests(unittest.TestCase):
    def test_shared_splits_and_frame(self):
        levels = [ring(-5), ring(0, 0.2), ring(3)]
        before = copy.deepcopy(levels)
        result = plan(*levels)
        self.assertEqual(levels, before)
        self.assertTrue(result["local_envelope_only"] and result["artificial_end_caps"])
        self.assertEqual(result["first_z_mm"], -5)
        self.assertEqual(result["retained_indices"], list(range(5)))
        sections = result["loft_args"]["sections"]
        self.assertEqual([s["offset"] for s in sections], [0, 5, 8])
        self.assertTrue(all(len(s["entities"]) == 5 for s in sections))
        self.assertFalse(result["loft_args"]["replace_if_exists"])
        self.assertTrue(result["loft_args"]["assertions"]["require_solid"])
        self.assertNotIn("model_name", result["loft_args"])
        json.dumps(result, allow_nan=False)

    def test_sample_error(self):
        result = plan(ring(0), ring(1, 0.005))
        self.assertEqual(result["retained_indices"], [0, 2, 3, 4])
        self.assertAlmostEqual(result["max_sample_error_mm"], 0.005)

    def test_budget_and_tolerance_rejection(self):
        for kw in (
            dict(budget=3),
            dict(tol=0),
            dict(tol=math.inf),
            dict(tol=100),
            dict(budget=True),
        ):
            with self.assertRaises(ValueError):
                plan(ring(0), ring(2), **kw)

    def test_inconsistent_sections(self):
        warped = ring(2)
        warped[1] = (5, 0, 2.01)
        crossing = ring(2)
        crossing[2], crossing[3] = crossing[3], crossing[2]
        for bad in (
            ring(0),
            ring(-1),
            ring(2)[:-1],
            ring(2)[::-1],
            ring(2, 0.1)[1:],
            warped,
            crossing,
        ):
            with self.assertRaises(ValueError):
                plan(ring(0), bad)
        for n in (1, 7):
            with self.assertRaises(ValueError):
                plan(*(ring(z) for z in range(n)))

    def test_bad_correspondence_collapses_midpoint(self):
        a = [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0), (0, 0, 0)]
        b = [(4 - x, 4 - y, 1) for x, y, _ in a]
        with self.assertRaisesRegex(ValueError, "intermediate"):
            plan(a, b)

    def test_five_matched_sections(self):
        levels = []
        for i in range(5):
            loop = [
                ((12 + i) * math.cos(j * math.tau / 96), 8 * math.sin(j * math.tau / 96), i * 4)
                for j in range(96)
            ]
            levels.append(loop + [loop[0]])
        with patch.object(generic_bridge, "submit", side_effect=AssertionError):
            result = plan(*levels, tol=0.1)
        self.assertLessEqual(result["max_sample_error_mm"], 0.1)
        self.assertLess(len(result["retained_indices"]), 96)
        self.assertEqual(len(result["loft_args"]["sections"]), 5)
