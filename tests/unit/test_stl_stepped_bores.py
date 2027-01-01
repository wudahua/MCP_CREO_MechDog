"""Synthetic sections listed as (radius, height) from the upper face down."""

import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.stl_inspection import inspect_stl
from creo_mechdog.stl_stepped_bores import build_stepped_bore_plan
from tests.unit.test_stl_recognition import binary, part

CENTERS = ((16, 4), (-17, -6))
DUAL = (
    ((8, 20), (8, 18), (6, 18), (6, 14), (3, 14), (3, 7), (5, 7), (5, 3), (7, 3), (7, 0)),
    ((7, 20), (7, 17), (4, 17), (4, 11), (0, 11), (0, 6), (3, 6), (3, 2), (6, 2), (6, 0)),
)
SPLIT = (
    ((3, 20), (3, 9), (5, 9), (5, 4), (8, 4), (8, 0)),
    ((8, 20), (8, 17), (6, 17), (6, 13), (4, 13), (4, 7), (0, 7), (0, 0)),
)


def plate(profiles=DUAL):
    """Two half-discs sharing the vertical diameter, each with a profiled bore."""
    faces = []
    rim = [
        (
            40 * math.cos(math.tau * i / 96 - math.pi / 2),
            40 * math.sin(math.tau * i / 96 - math.pi / 2),
        )
        for i in range(96)
    ]
    seam = [(0, y) for y in range(38, -40, -2)]

    def strip(a, b):
        for i in range(len(a)):
            for tri in ((a[i - 1], a[i], b[i]), (a[i - 1], b[i], b[i - 1])):
                if len(set(tri)) == 3:
                    faces.append(tri)

    def at(ring, z):
        return [(*p, z) for p in ring]

    strip(at(rim, 0), at(rim, 20))
    for q, ((x, y), profile) in enumerate(zip(CENTERS, profiles, strict=True)):
        border = [rim[i % 96] for i in range(q * 48, q * 48 + 49)] + (seam if not q else seam[::-1])
        angles = [math.atan2(v - y, u - x) for u, v in border]
        prev = at(border, 20)
        for radius, z in profile:
            ring = [(x + radius * math.cos(a), y + radius * math.sin(a), z) for a in angles]
            strip(prev, ring)
            prev = ring
        strip(prev, at(border, 0))
    return faces


def scan(mesh, unit="mm"):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder).resolve() / "steps.stl"
        data = binary(mesh)
        path.write_bytes(data)
        return inspect_stl(
            str(path),
            length_unit=unit,
            recognize_geometry=True,
            expected_sha256=hashlib.sha256(data).hexdigest(),
        )


def plan(data):
    return build_stepped_bore_plan(data, expected_sha256=data["sha256"])


def cuts(result):
    return [
        (o["placement"]["face"], round(o["diameter"], 4), o.get("depth"))
        for o in result["execute_args"]["operations"][2:]
    ]


class BoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = scan(plate())

    def test_opposed_and_double_ended(self):
        before = copy.deepcopy(self.sample)
        result = plan(self.sample)
        self.assertEqual(self.sample, before)
        left, right = result["sites"]
        self.assertEqual((left["kind"], left["web_mm"]), ("opposed_blind", 5))
        self.assertEqual((right["kind"], right["web_mm"]), ("through", None))
        self.assertEqual(
            cuts(result),
            [
                ("bottom", 6, 6),
                ("bottom", 12, 2),
                ("top", 8, 9),
                ("top", 14, 3),
                ("top", 6, None),
                ("bottom", 10, 7),
                ("bottom", 14, 3),
                ("top", 12, 6),
                ("top", 16, 2),
            ],
        )
        flat = [c for s in result["sites"] for c in s["cuts"]]
        self.assertEqual(len({c["wall_face"] for c in flat}), 9)
        self.assertEqual(len({c["plane_face"] for c in flat if c["plane_face"] is not None}), 8)
        self.assertEqual(
            [c["label"] for c in flat],
            [op["label"] for op in result["execute_args"]["operations"][2:]],
        )

    def test_three_level_blind_and_lower_entry(self):
        result = plan(scan(plate(SPLIT)))
        self.assertEqual(
            cuts(result),
            [
                ("top", 8, 13),
                ("top", 12, 7),
                ("top", 16, 3),
                ("top", 6, None),
                ("bottom", 10, 9),
                ("bottom", 16, 4),
            ],
        )

    def test_separate_opposite_blind_holes(self):
        profiles = (((4, 20), (4, 12), (0, 12), (0, 0)), ((0, 20), (0, 6), (3, 6), (3, 0)))
        self.assertEqual(cuts(plan(scan(plate(profiles)))), [("bottom", 6, 6), ("top", 8, 8)])

    def test_flat_opposed_keeps_web_even_at_same_diameter(self):
        result = plan(scan(part(((3, 10), (3, 6), (0, 6), (0, 3), (3, 3), (3, 0)))))
        self.assertEqual(cuts(result), [("bottom", 6, 3), ("top", 6, 4)])
        self.assertEqual(result["sites"][0]["web_mm"], 3)

    def test_pose_and_units(self):
        faces = [
            tuple(((z + 17) / 10, (x - 3) / 10, (y + 6) / 10) for x, y, z in tri) for tri in plate()
        ]
        result = plan(scan(faces, "cm"))
        self.assertEqual(result["scale_to_mm"], 10)
        self.assertAlmostEqual(result["sites"][0]["web_mm"], 5, places=4)
        for site, (x, y) in zip(result["sites"], reversed(CENTERS), strict=True):
            matrix = result["registration"]["model_mm_to_source_mm"]
            p = [*site["center_mm"], 20, 1]
            back = [sum(a * b for a, b in zip(row, p)) for row in matrix[:3]]
            self.assertLess(math.dist(back, [37, x - 3, y + 6]), 0.001)

    def test_stable_under_receipt_order_and_json(self):
        data = json.loads(json.dumps(self.sample))
        for name in ("planes", "walls"):
            data["recognition"][name].reverse()
        self.assertEqual(plan(data), plan(self.sample))

    def test_defaults_and_input_scope(self):
        args = plan(self.sample | dict(dry_run=False, model_id="old", replace_if_exists=True))[
            "execute_args"
        ]
        self.assertTrue(args["dry_run"])
        self.assertFalse(args["replace_if_exists"])
        self.assertNotIn("model_id", args)
        self.assertEqual(args["verify_mode"], "final_reload")
        self.assertEqual(args["assertions"], {"require_solid": True})
        with self.assertRaises(ValueError):
            build_stepped_bore_plan(self.sample, expected_sha256="0" * 64)
        for data in (
            self.sample | dict(offset=1),
            scan(plate(), None),
            scan(plate()[1:]),
            scan(part()),
        ):
            with self.assertRaises(ValueError):
                plan(data)

    def test_undercut_cone_or_unresolved_web(self):
        for profile in (
            ((3, 10), (3, 8), (6, 8), (6, 2), (4, 2), (4, 0)),
            ((4, 10), (4, 6), (5, 6), (5, 3), (0, 3), (0, 0)),
            ((5, 10), (3, 8), (3, 0)),
            ((3, 10), (3, 6), (0, 6), (0, 5.995), (3, 5.995), (3, 0)),
        ):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                plan(scan(part(profile)))

    def test_untrusted_or_incomplete_bands(self):
        for fault in (
            "center",
            "shoulder",
            "overlap",
            "span",
            "gap",
            "role",
            "axis",
            "partial",
            "nan",
        ):
            data = copy.deepcopy(self.sample)
            r = data["recognition"]
            wall = next(w for w in r["walls"] if abs(w["height"] - 7) < 0.001)
            if fault == "center":
                for p in wall["centers"]:
                    p[0] += 0.02
            elif fault == "shoulder":
                p = next(p for p in r["planes"] if abs(p["point"][2] - 14) < 0.001)
                p["point"] = [0, 0, 14]
            elif fault == "overlap":
                wall["centers"][1][2] += 1
                wall["height"] += 1
            elif fault == "span":
                r["axial_span"] += 1
            elif fault == "gap":
                wall["centers"][1][2] -= 1
                wall["height"] -= 1
            elif fault == "role":
                wall["kind"] = "through_bore"
            elif fault == "axis":
                r["axis"] = [0, 0, 0]
            elif fault == "partial":
                r["truncated"] = True
            else:
                wall["diameters"][0] = math.nan
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                plan(data)
