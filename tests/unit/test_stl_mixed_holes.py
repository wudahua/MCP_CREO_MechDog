"""Synthetic mixed profiles, with a blind floor and shoulder at the same height."""

import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.stl_disc_plan import build_stl_disc_plan
from creo_mechdog.stl_inspection import inspect_stl
from creo_mechdog.stl_mixed_holes import build_mixed_hole_plan
from tests.unit.test_stl_recognition import binary

# Top to bottom meridians (radius, z). A zero radius closes one end of a cavity.
PROFILES = (
    ((3, 12), (3, 0)),
    ((3.5, 12), (3.5, 9), (0, 9), (0, 0)),
    ((6, 12), (6, 9), (4, 9), (4, 0)),
    ((5, 12), (2.5, 9.5), (2.5, 0)),
)
CENTERS = ((19, 14), (-15, 21), (-23, -12), (18, -16))


def mesh(profiles=PROFILES):
    faces = []
    n = 24
    rim = [
        (45 * math.cos(math.tau * i / (4 * n)), 45 * math.sin(math.tau * i / (4 * n)))
        for i in range(4 * n)
    ]

    def strip(a, b):
        for i in range(len(a)):
            for tri in ((a[i - 1], a[i], b[i]), (a[i - 1], b[i], b[i - 1])):
                if len(set(tri)) == 3:
                    faces.append(tri)

    def at(loop, z):
        return [(*p, z) for p in loop]

    def radial(pt):
        return [(pt[0] * i / n, pt[1] * i / n) for i in range(1, n)]

    strip(at(rim, 0), at(rim, 12))
    for q, ((x, y), profile) in enumerate(zip(CENTERS, profiles, strict=True)):
        arc = [rim[i % len(rim)] for i in range(q * n, (q + 1) * n + 1)]
        border = [(0, 0), *radial(arc[0]), *arc, *reversed(radial(arc[-1]))]
        angles = [math.atan2(v - y, u - x) for u, v in border]
        previous = at(border, 12)
        for radius, z in profile:
            ring = [(x + radius * math.cos(a), y + radius * math.sin(a), z) for a in angles]
            strip(previous, ring)
            previous = ring
        strip(previous, at(border, 0))
    return faces


def scan(faces, unit="mm"):
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder).resolve() / "mixed.stl"
        buf = binary(faces)
        p.write_bytes(buf)
        digest = hashlib.sha256(buf).hexdigest()
        return inspect_stl(
            str(p), recognize_geometry=True, length_unit=unit, expected_sha256=digest
        )


def build(data):
    return build_mixed_hole_plan(data, expected_sha256=data["sha256"])


class MixedPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = scan(mesh())

    def test_independent_native_holes(self):
        original = copy.deepcopy(self.sample)
        p = build(self.sample)
        self.assertEqual(original, self.sample)
        self.assertEqual(json.loads(json.dumps(p, allow_nan=False)), p)
        self.assertEqual(p["entry_side"], "upper")
        self.assertEqual(p["source_sha256"], original["sha256"])
        ops = p["execute_args"]["operations"]
        self.assertEqual([o["op"] for o in ops], ["sketch", "extrude"] + ["hole"] * 4)
        self.assertEqual([o["label"] for o in ops[2:]], [s["label"] for s in p["hole_sources"]])
        seen = {s["kind"]: o for s, o in zip(p["hole_sources"], ops[2:])}
        for (x, y), d, kind in zip(
            CENTERS,
            [6, 7, 8, 5],
            ["through_bore", "flat_bottom_bore", "counterbore", "countersink"],
        ):
            h = seen[kind]
            self.assertLess(
                math.dist([h["offset1"], h["offset2"], h["diameter"]], [x, y, d]), 0.001
            )
            self.assertEqual("depth" in h, kind == "flat_bottom_bore")
        self.assertAlmostEqual(seen["flat_bottom_bore"]["depth"], 3)
        seat = seen["counterbore"]["counterbore"]
        self.assertAlmostEqual(seat["diameter"], 12, places=4)
        self.assertAlmostEqual(seat["depth"], 3)
        sink = seen["countersink"]["countersink"]
        self.assertAlmostEqual(sink["diameter"], 10, places=4)
        self.assertAlmostEqual(sink["angle"], 90, places=3)

    def test_same_height_faces_are_bound_by_location(self):
        p = build(self.sample)
        floors = [s["plane_face"] for s in p["hole_sources"] if "plane_face" in s]
        self.assertEqual(len(set(floors)), 2)
        traced = [i for s in p["hole_sources"] for i in s["wall_faces"]]
        actual = [w["first_face"] for w in self.sample["recognition"]["walls"] if w["internal"]]
        self.assertCountEqual(traced, actual)

    def test_flipped_disc_swaps_entry_and_rims(self):
        v = scan([tuple((x + 7, -y + 5, 60 - z) for x, y, z in f) for f in mesh()])
        p = build(v)
        self.assertEqual(p["entry_side"], "lower")
        for a, b in zip(
            p["execute_args"]["operations"][2:],
            build(self.sample)["execute_args"]["operations"][2:],
            strict=True,
        ):
            for key in ("offset1", "offset2", "diameter"):
                self.assertAlmostEqual(a[key], b[key], places=4)
        self.assertLess(
            math.dist(
                [row[3] for row in p["registration"]["model_mm_to_source_mm"][:3]], [7, 5, 60]
            ),
            0.001,
        )

    def test_two_opposing_blind_holes_not_a_through_bore(self):
        profile = ((3, 12), (3, 9), (0, 9), (0, 5), (3, 5), (3, 0))
        with self.assertRaises(ValueError):
            build(scan(mesh((profile, *PROFILES[1:]))))

    def test_mixed_entrance_sides_rejected(self):
        bottom = ((0, 12), (0, 4), (3, 4), (3, 0))
        with self.assertRaises(ValueError):
            build(scan(mesh((bottom, *PROFILES[1:]))))

    def test_no_angle_snapping(self):
        profile = ((6, 12), (3, 10), (3, 0))
        p = build(scan(mesh((*PROFILES[:3], profile))))
        (sink,) = [o["countersink"] for o in p["execute_args"]["operations"] if "countersink" in o]
        self.assertAlmostEqual(sink["angle"], math.degrees(2 * math.atan(1.5)), places=3)

    def test_pure_through_group_is_out_of_scope(self):
        with self.assertRaises(ValueError):
            build(scan(mesh((PROFILES[0],) * 4)))

    def test_receipt_and_legacy_boundaries(self):
        with self.assertRaises(ValueError):
            build_stl_disc_plan(self.sample, expected_sha256=self.sample["sha256"])
        with self.assertRaises(ValueError):
            build_mixed_hole_plan(self.sample, expected_sha256="0" * 64)
        for change in (
            dict(offset=1),
            dict(next_offset=1),
            dict(triangle_count=1),
            dict(sha256="x"),
        ):
            with self.assertRaises(ValueError):
                build(self.sample | change)
        for v in (scan(mesh(), None), scan(mesh()[1:]), scan(mesh() + mesh()[:1])):
            with self.assertRaises(ValueError):
                build(v)

    def test_dry_run_no_caller_operations(self):
        data = self.sample | dict(
            model_id="other", operations=[{}], replace_if_exists=True, dry_run=False
        )
        args = build(data)["execute_args"]
        self.assertEqual(
            set(args), {"operations", "verify_mode", "assertions", "replace_if_exists", "dry_run"}
        )
        self.assertTrue(args["dry_run"])
        self.assertFalse(args["replace_if_exists"])
        self.assertEqual(args["verify_mode"], "final_reload")
        self.assertEqual(args["assertions"], {"require_solid": True})

    def test_face_order_independence(self):
        data = copy.deepcopy(self.sample)
        data["recognition"]["walls"].reverse()
        data["recognition"]["planes"].reverse()
        self.assertEqual(build(data), build(self.sample))

    def test_bad_floor_and_wall_geometry(self):
        for issue in (
            "wrong_floor",
            "absent_cap",
            "lost_step",
            "moved_cone",
            "depth",
            "near_rim",
            "overlap",
            "bad_diameter",
            "not_finite",
            "partial",
        ):
            data = copy.deepcopy(self.sample)
            r = data["recognition"]
            wall = {w["kind"]: w for w in r["walls"]}
            blind = wall["flat_bottom_bore"]
            if issue == "wrong_floor":
                for p in r["planes"]:
                    if abs(p["point"][2] - 9) < 0.001:
                        p["point"] = [0, 0, 9]
            elif issue == "absent_cap":
                blind["kind"] = "cylinder"
            elif issue == "lost_step":
                for w in r["walls"]:
                    if w["internal"] and w["kind"] == "cylinder" and w["height"] < 4:
                        w["diameters"] = [7, 7]
            elif issue == "moved_cone":
                wall["frustum"]["centers"] = [[15, -16, 9.5], [15, -16, 12]]
            elif issue == "depth":
                blind["height"] = 7
            elif issue == "near_rim":
                wall["through_bore"]["centers"] = [[43, 0, 0], [43, 0, 12]]
            elif issue == "overlap":
                wall["through_bore"]["centers"] = [[-15, -12, 0], [-15, -12, 12]]
            elif issue == "bad_diameter":
                wall["frustum"]["diameters"] = [5.4, 10]
            elif issue == "not_finite":
                r["axis"] = [math.inf, 0, 0]
            else:
                r["unclassified_faces"] = 3
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                build(data)
