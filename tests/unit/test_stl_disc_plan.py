"""Contract fixtures generated independently of any STL files or Creo session."""

import copy
import json
import math
import unittest

from creo_mechdog.stl_disc_plan import build_stl_disc_plan

_SHA = "ab" * 32


def receipt(kind="through", n=4):
    walls = []
    levels = [0, 8]

    def wall(name, start, end, d, xy=(13, 2), *, upper=None, internal=True):
        walls.append(
            dict(
                kind=name,
                internal=internal,
                centers=[[*xy, start], [*xy, end]],
                height=end - start,
                diameters=[d, d if upper is None else upper],
                max_vertex_fit_error=0.00001,
                max_gap_deg=15,
                center_offset=0,
            )
        )

    wall("cylinder", 0, 8, 60, (0, 0), internal=False)
    r = dict(
        candidates_only=True,
        status="candidates",
        axis=[0, 0, 1],
        axial_span=8,
        source_unit="mm",
        coordinate_unit="mm",
        scale_to_mm=1,
        unclassified_faces=0,
        topology=dict(
            boundary_edges=0, boundary_components=0, nonmanifold_edges=0, inconsistent_edges=0
        ),
        walls=walls,
    )
    if kind == "pattern":
        for i in range(n):
            a = math.tau * i / n
            wall(
                "through_bore",
                0,
                8,
                5,
                (13 * math.cos(a) - 2 * math.sin(a), 13 * math.sin(a) + 2 * math.cos(a)),
            )
        r["circular_pattern"] = dict(
            count=n,
            center=[0, 0, 0],
            radius=math.hypot(13, 2),
            step_deg=360 / n,
            max_radial_error=0,
        )
    elif kind == "through":
        wall("through_bore", 0, 8, 5)
    else:
        wall("cylinder", 0, 6, 5)
        if kind == "flat":
            wall("cylinder", 6, 8, 10)
            levels.append(6)
        else:
            wall("frustum", 6, 8, 5, upper=10)
    r["planes"] = [dict(point=[16, 2, z], max_deviation=0) for z in levels]
    regions = walls + r["planes"]
    for i, region in enumerate(regions):
        region.update(first_face=i * 48, face_count=48)
    return dict(
        source_kind="stl_file",
        sha256=_SHA,
        triangle_count=len(regions) * 48,
        offset=0,
        triangles=[],
        next_offset=None,
        recognition=r,
    )


def args(data):
    return build_stl_disc_plan(data, expected_sha256=_SHA)["execute_args"]


class DiscPlanTests(unittest.TestCase):
    def test_defaults_are_dry_run_new_part_only(self):
        data = receipt()
        data.update(model_id="ignored", dry_run=False, replace_if_exists=True, operations=[{}])
        snapshot = copy.deepcopy(data)
        plan = build_stl_disc_plan(data, expected_sha256=_SHA.upper())
        self.assertEqual(plan["source_sha256"], _SHA)
        self.assertEqual(plan["units"], "mm")
        out = plan["execute_args"]
        self.assertEqual(
            set(out), {"operations", "dry_run", "assertions", "verify_mode", "replace_if_exists"}
        )
        self.assertTrue(out["dry_run"])
        self.assertFalse(out["replace_if_exists"])
        self.assertEqual(out["verify_mode"], "final_reload")
        self.assertEqual(out["assertions"], {"require_solid": True})
        self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)
        self.assertEqual(snapshot, data)
        sketch, base, hole = out["operations"]
        self.assertEqual(sketch["entities"][0]["radius"], 30)
        self.assertEqual(base["depth"], 8)
        self.assertEqual(
            (hole["op"], hole["offset1"], hole["offset2"], hole["diameter"]), ("hole", 13, 2, 5)
        )
        self.assertNotIn("depth", hole)

    def test_confirmed_units_not_scaled_twice(self):
        for unit, factor in (("cm", 10), ("m", 1000), ("in", 25.4)):
            data = receipt()
            data["recognition"].update(source_unit=unit, scale_to_mm=factor, axis=(0, 0, 1))
            self.assertEqual(args(data), args(receipt()))

    def test_counterbore_preserves_measured_values(self):
        data = receipt("flat")
        data["recognition"]["walls"][1]["diameters"] = [4.9996, 5]
        data["recognition"]["walls"].reverse()
        hole = args(data)["operations"][-1]
        self.assertEqual(hole["counterbore"], {"diameter": 10, "depth": 2})
        self.assertAlmostEqual(hole["diameter"], 4.9998)

    def test_countersink_included_angle(self):
        hole = args(receipt("sink"))["operations"][-1]
        self.assertAlmostEqual(hole["countersink"]["angle"], math.degrees(2 * math.atan(1.25)))
        self.assertEqual(hole["countersink"]["diameter"], 10)

    def test_pattern_is_native_and_independent_of_face_order(self):
        for n in (3, 4, 5, 7):
            data = receipt("pattern", n)
            before = args(data)
            data["recognition"]["walls"].reverse()
            self.assertEqual(args(data), before)
            axis, hole, pattern = before["operations"][2:]
            self.assertEqual(axis["op"], "datum_axis")
            self.assertEqual(pattern["op"], "axis_pattern")
            self.assertEqual(pattern["leader"], hole["label"])
            self.assertEqual(pattern["axis"]["label"], axis["label"])
            self.assertEqual((pattern["count"], pattern["increment_deg"]), (n, 360 / n))
            self.assertEqual((hole["offset1"], hole["offset2"]), (13, 2))

    def test_requires_matching_digest_and_complete_scan(self):
        for digest in (None, "", _SHA[:-1], "f" * 64, "g" * 64):
            with self.assertRaises(ValueError):
                build_stl_disc_plan(receipt(), expected_sha256=digest)
        for change in (
            dict(source_kind="session"),
            dict(triangle_count=87),
            dict(offset=1),
            dict(next_offset=1),
            dict(triangles=[[]]),
            dict(recognition=None),
        ):
            with self.assertRaises(ValueError):
                args(receipt() | change)

    def reject(self, kind, *changes):
        for change in changes:
            data = receipt(kind)
            change(data["recognition"])
            with self.subTest(line=change.__code__.co_firstlineno), self.assertRaises(ValueError):
                args(data)

    def test_ambiguous_topology_or_units(self):
        for key in receipt()["recognition"]["topology"]:
            self.reject("through", lambda r: r["topology"].update({key: 1}))
        self.reject(
            "through",
            lambda r: r.update(source_unit="unspecified"),
            lambda r: r.update(scale_to_mm=1000),
            lambda r: r.update(coordinate_unit="in"),
            lambda r: r.update(status="partial"),
            lambda r: r.update(truncated=True),
            lambda r: r.update(unclassified_faces=1),
            lambda r: r.update(candidates_only=False),
            lambda r: r["planes"][0].update(first_face=0),
            lambda r: r["walls"][0].update(first_face=999),
        )

    def test_nonfinite_values_and_malformed_fields(self):
        self.reject(
            "through",
            lambda r: r["walls"][1].update(diameters=[math.nan, 5]),
            lambda r: r["planes"][0].update(point=[0, 0, math.inf]),
            lambda r: r["walls"][1].update(internal=1),
            lambda r: r["walls"][1].update(centers=[[1, 2]]),
            lambda r: r["walls"][0].update(height="8"),
            lambda r: r.update(axis=[False, 0, 1]),
            lambda r: r["walls"][1].update(max_vertex_fit_error=0.1),
        )

    def test_reject_unregistered_or_incomplete_disc(self):
        self.reject(
            "through",
            lambda r: r.update(axis=[0, 1, 0]),
            lambda r: r["walls"][0].update(centers=[[1, 0, 0], [1, 0, 8]]),
            lambda r: r["walls"][0].update(kind="frustum"),
            lambda r: r["walls"][0].update(diameters=[60, 61]),
            lambda r: r["walls"][1].update(centers=[[29, 0, 0], [29, 0, 8]]),
            lambda r: r["walls"][1].update(centers=[[13, 2, 1], [13, 2, 8]], height=7),
            lambda r: r["walls"][1].update(kind="flat_bottom_bore"),
            lambda r: r["walls"][1].update(internal=False),
        )

    def test_no_invented_seat_or_missing_shoulder(self):
        self.reject(
            "flat",
            lambda r: r["planes"][2].update(point=[0, 0, 5]),
            lambda r: r["walls"][2].update(centers=[[12, 2, 6], [12, 2, 8]]),
            lambda r: r["walls"][2].update(centers=[[13, 2, 7], [13, 2, 8]], height=1),
            lambda r: r["walls"][2].update(diameters=[4, 4]),
        )
        self.reject(
            "sink",
            lambda r: r["walls"][2].update(diameters=[6, 10]),
            lambda r: r["walls"][2].update(diameters=[5, 3]),
            lambda r: r["walls"][2].update(kind="through_bore"),
        )

    def test_no_pattern_fabrication(self):
        self.reject(
            "pattern",
            lambda r: r.pop("circular_pattern"),
            lambda r: r["circular_pattern"].update(center=[1, 0, 0]),
            lambda r: r["circular_pattern"].update(step_deg=60),
            lambda r: r["circular_pattern"].update(count=5),
            lambda r: r["circular_pattern"].update(radius=15),
            lambda r: r["walls"][3].update(diameters=[5.2, 5.2]),
            lambda r: r["walls"][3].update(centers=r["walls"][1]["centers"]),
            lambda r: r["walls"][2].update(centers=[[0, 13, 0], [0, 13, 8]]),
        )
        data = receipt("pattern")
        for w in data["recognition"]["walls"][1:]:
            w["diameters"] = [20, 20]
        with self.assertRaises(ValueError):
            args(data)
