import copy
import json
import math
import unittest

from creo_mechdog.stl_regions import plan_section_runs


def ring(dx=0):
    return [(dx, 0), (dx + 4, 0), (dx + 4, 3), (dx, 3), (dx, 0)]


def level(z, dx=0):
    return [z, [ring(dx)]]


def plan(rows, **kw):
    options = dict(max_gap_mm=2, max_shift_mm=1)
    return plan_section_runs(rows, **(options | kw))


def spans(p):
    return [(r["first"], r["last"]) for r in p["regions"]]


class SectionRunsTest(unittest.TestCase):
    def test_intermediate_collision(self):
        a = [(3, 4), (0, 1), (1, 1), (3, 0), (3, 3), (3, 4)]
        b = [(1, 4), (2, 0), (3, 1), (2, 1), (3, 4), (1, 4)]
        p = plan([(0, [a]), (1, [b])], max_shift_mm=10)
        self.assertFalse(p["regions"])
        self.assertEqual(p["breaks"], [dict(index=1, reason="intermediate_polygon")])

    def test_no_bridge_or_fill(self):
        open_path = ring()[:-1] + [(0, 1e-12)]
        p = plan(
            [
                level(1),
                level(2),
                [3, []],
                level(4),
                [5, [open_path]],
                [6, [ring(), ring(8)]],
                level(7),
                level(8),
            ]
        )
        self.assertEqual(spans(p), [(0, 1), (6, 7)])
        self.assertEqual(
            [(s["index"], s["reason"]) for s in p["skipped"]],
            [(2, "empty"), (3, "isolated"), (4, "open"), (5, "multiple_paths")],
        )

    def test_geometric_breaks_keep_both_sides(self):
        p = plan([level(-2), level(0, 1), level(1, 2.1), level(3, 2.1), level(6), level(7)])
        self.assertEqual(spans(p), [(0, 1), (2, 3), (4, 5)])
        self.assertEqual(
            p["breaks"], [dict(index=2, reason="point_shift"), dict(index=4, reason="level_gap")]
        )

    def test_changes_in_sampling(self):
        tri = [(0, 0), (2, 0), (1, 2), (0, 0)]
        p = plan([level(0), level(1), [2, [tri]], [3, [tri]]])
        self.assertEqual(spans(p), [(0, 1), (2, 3)])
        self.assertEqual(p["breaks"], [dict(index=2, reason="sample_count")])

    def test_align_reversed_and_cyclic_seams(self):
        rev = ring()[:-1][::-1]
        rev = rev[2:] + rev[:2]
        rows = [level(-4), [-3, [rev + rev[:1]]]]
        before = copy.deepcopy(rows)
        p = plan(rows, max_shift_mm=1e-8)
        self.assertEqual(rows, before)
        seg = p["regions"][0]["segments"][0]
        self.assertEqual(seg["base_z_mm"], -4)
        args = seg["loft_args"]
        a, b = args["sections"]
        self.assertEqual(a["entities"], b["entities"])
        self.assertEqual([a["offset"], b["offset"]], [0, 1])
        self.assertTrue(args["assertions"]["require_solid"])
        self.assertFalse(args["replace_if_exists"])
        self.assertNotIn("model_name", args)
        json.dumps(p, allow_nan=False)

    def test_balanced_shared_profiles(self):
        p = plan([level(i, i / 10) for i in range(12)])
        self.assertTrue(p["independent_parts"] and p["artificial_end_caps"])
        a, b, c = p["regions"][0]["segments"]
        self.assertEqual([(x["first"], x["last"]) for x in [a, b, c]], [(0, 3), (3, 7), (7, 11)])
        for left, right in [(a, b), (b, c)]:
            end = left["loft_args"]["sections"][-1]
            start = right["loft_args"]["sections"][0]
            self.assertEqual(end["entities"], start["entities"])
            self.assertEqual(left["base_z_mm"] + end["offset"], right["base_z_mm"])
            self.assertEqual(start["offset"], 0)
            self.assertIsNot(end["entities"][0]["start"], start["entities"][0]["start"])

    def test_every_interval_once(self):
        for n in range(2, 20):
            for limit in range(2, 7):
                p = plan([level(i) for i in range(n)], max_sections=limit)
                segs = p["regions"][0]["segments"]
                covered = []
                for s in segs:
                    length = len(s["loft_args"]["sections"])
                    self.assertTrue(2 <= length <= limit)
                    self.assertEqual(length, s["last"] - s["first"] + 1)
                    covered.extend(range(s["first"], s["last"]))
                self.assertEqual(covered, list(range(n - 1)))

    def test_bad_polygon_separates_runs(self):
        for bad in (
            [(0, 0), (3, 3), (0, 4), (4, 0), (0, 0)],
            [(0, 0), (4, 0), (2, 0), (2, 3), (0, 0)],
            [(0, 0), (4, 0), (3, 3), (1, 0), (0, 2), (0, 0)],
            [(0, 0), (0, 0), (1, 2), (0, 0)],
        ):
            p = plan([level(0), [1, [bad]], level(2)])
            self.assertFalse(p["regions"])
            self.assertEqual(p["skipped"][1]["reason"], "invalid_polygon")

    def test_bad_input_and_limits(self):
        for rows in (
            [level(0)],
            [level(0)] * 257,
            [level(0), level(0)],
            [level(1), level(0)],
            [level(1), [math.inf, []]],
            [level(0), [True, []]],
            [level(0), [1, None]],
            [level(0), [1, [[[0, 0]] * 130]]],
            [level(0), [1, [[(0, 0), (math.nan, 0)]]]],
            [level(0), [1, [[(0, 0), (False, 0)]]]],
        ):
            with self.assertRaises(ValueError):
                plan(rows)
        for kw in [dict(max_sections=x) for x in (1, 7, True, 3.0)] + [
            dict(max_gap_mm=0),
            dict(max_shift_mm=math.inf),
            dict(max_shift_mm=True),
        ]:
            with self.assertRaises(ValueError):
                plan([level(0), level(1)], **kw)
