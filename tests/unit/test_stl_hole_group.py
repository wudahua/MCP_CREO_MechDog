"""Independent receipt fixtures for rigid registration and measured hole groups."""

import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.stl_hole_group import build_registered_hole_group_plan
from creo_mechdog.stl_inspection import inspect_stl
from tests.unit.test_stl_recognition import binary, flange

_SHA = "ed" * 32
_POSE = ((0.8, 0, -0.6), (0.36, 0.8, 0.48), (0.48, -0.6, 0.64))
_ORIGIN = (18, -20, 37)
_SITES = [(12, 9, 6), (-13, 5, 5.2), (-8, -11, 8), (15, -6, 4)]


def source(x, y, z, pose):
    return [v + sum(p * q for p, q in zip((x, y, z), row)) for v, row in zip(_ORIGIN, zip(*pose))]


def receipt(sites=None, pose=_POSE):
    if sites is None:
        sites = _SITES
    surfaces = []

    def region():
        item = dict(first_face=len(surfaces) * 48, face_count=48)
        surfaces.append(item)
        return item

    for z in (0, 10):
        region().update(point=source(23, 0, z, pose), max_deviation=0)
    for i, (x, y, d) in enumerate([(0, 0, 50), *sites]):
        region().update(
            kind="through_bore" if i else "cylinder",
            internal=bool(i),
            centers=[source(x, y, z, pose) for z in (0, 10)],
            diameters=[d, d],
            height=10,
            max_gap_deg=15,
            max_vertex_fit_error=0,
            center_offset=0,
        )
    r = dict(
        axis=pose[2],
        axial_span=10,
        source_unit="mm",
        coordinate_unit="mm",
        scale_to_mm=1,
        status="candidates",
        candidates_only=True,
        unclassified_faces=0,
        topology=dict(
            boundary_edges=0, boundary_components=0, nonmanifold_edges=0, inconsistent_edges=0
        ),
        planes=surfaces[:2],
        walls=surfaces[2:],
    )
    return dict(
        sha256=_SHA,
        source_kind="stl_file",
        offset=0,
        triangles=[],
        next_offset=None,
        triangle_count=len(surfaces) * 48,
        recognition=r,
    )


def build(data):
    return build_registered_hole_group_plan(data, expected_sha256=_SHA)


def apply(matrix, p):
    return [sum(a * b for a, b in zip(row, [*p, 1], strict=True)) for row in matrix[:3]]


class RegisteredGroupTests(unittest.TestCase):
    def check_pose(self, pose):
        data = receipt(pose=pose)
        result = build(data)
        ops = result["execute_args"]["operations"]
        self.assertEqual([v["op"] for v in ops], ["sketch", "extrude"] + ["hole"] * 4)
        self.assertEqual(ops[0]["entities"][0]["radius"], 25)
        self.assertEqual(ops[1]["depth"], 10)
        frame = result["registration"]
        f = frame["source_mm_to_model_mm"]
        b = frame["model_mm_to_source_mm"]
        for m in (f, b):
            self.assertEqual(m[3], [0, 0, 0, 1])
        x, y, z = (v[:3] for v in f[:3])
        self.assertAlmostEqual(
            sum(
                a * b
                for a, b in zip(
                    z,
                    (
                        x[1] * y[2] - x[2] * y[1],
                        x[2] * y[0] - x[0] * y[2],
                        x[0] * y[1] - x[1] * y[0],
                    ),
                )
            ),
            1,
        )
        self.assertLess(math.dist(apply(b, [0, 0, 0]), _ORIGIN), 1e-9)
        by_face = {w["first_face"]: w for w in data["recognition"]["walls"] if w["internal"]}
        for op, ref in zip(ops[2:], result["hole_sources"], strict=True):
            self.assertEqual(op["label"], ref["label"])
            w = by_face.pop(ref["first_face"])
            self.assertEqual(op["diameter"], w["diameters"][0])
            for point, height in zip(w["centers"], (0, 10)):
                target = [op["offset1"], op["offset2"], height]
                self.assertLess(math.dist(apply(f, point), target), 1e-9)
                self.assertLess(math.dist(apply(b, target), point), 1e-9)
        self.assertFalse(by_face)

    def test_tilted_translated_and_clocked(self):
        self.check_pose(_POSE)

    def test_axis_parallel_to_source_x(self):
        self.check_pose(((0, 1, 0), (0, 0, 1), (1, 0, 0)))

    def test_reversed_axis_no_reflection(self):
        self.check_pose(((1, 0, 0), (0, -1, 0), (0, 0, -1)))

    def test_safe_defaults_input_unmodified(self):
        data = receipt()
        data.update(model_id="other", replace_if_exists=True, operations=[], dry_run=False)
        snapshot = copy.deepcopy(data)
        result = build(data)
        self.assertEqual(result["source_sha256"], _SHA)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        args = result["execute_args"]
        self.assertEqual(data, snapshot)
        self.assertEqual(
            set(args), {"operations", "assertions", "verify_mode", "dry_run", "replace_if_exists"}
        )
        self.assertTrue(args["dry_run"])
        self.assertFalse(args["replace_if_exists"])
        self.assertEqual(args["verify_mode"], "final_reload")
        self.assertTrue(args["assertions"]["require_solid"])

    def test_order_independent_and_no_missing_hole_inference(self):
        data = receipt()
        original = build(data)
        data["recognition"]["walls"].reverse()
        data["recognition"]["planes"].reverse()
        self.assertEqual(build(data), original)
        smaller = receipt(_SITES[1:])
        plan = build(smaller)
        self.assertEqual(len(plan["hole_sources"]), 3)
        self.assertEqual(plan["registration"], original["registration"])
        self.assertEqual(
            sorted(x["diameter"] for x in plan["execute_args"]["operations"][2:]), [4, 5.2, 8]
        )

    def test_already_scaled_units(self):
        data = receipt()
        data["recognition"].update(source_unit="in", scale_to_mm=25.4)
        result = build(data)
        self.assertEqual(result["scale_to_mm"], 25.4)
        self.assertEqual(result["execute_args"], build(receipt())["execute_args"])

    def test_binary_stl_to_individual_bores(self):
        # The same off-center pitch circle, with and without one actual opening.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "fixture.stl"
            for plug, count in ((False, 4), (True, 3)):
                data = binary([tuple(source(*p, _POSE) for p in tri) for tri in flange(plug=plug)])
                path.write_bytes(data)
                report = inspect_stl(str(path), recognize_geometry=True, length_unit="mm")
                plan = build_registered_hole_group_plan(
                    report, expected_sha256=hashlib.sha256(data).hexdigest()
                )
                self.assertEqual("circular_pattern" in report["recognition"], not plug)
                ops = plan["execute_args"]["operations"][2:]
                self.assertEqual([op["op"] for op in ops], ["hole"] * count)
                frame = plan["registration"]["model_mm_to_source_mm"]
                measured = [apply(frame, [o["offset1"], o["offset2"], 0]) for o in ops]
                for x, y in [(8, 6), (-6, 6), (-6, -8), (8, -8)][int(plug) :]:
                    self.assertLess(
                        min(math.dist(source(x, y, 0, _POSE), p) for p in measured), 0.001
                    )

    def test_count_limits(self):
        for n in (1, 2, 15, 16):
            data = receipt(
                [
                    (18 * math.cos(i * math.tau / n), 18 * math.sin(i * math.tau / n), 2)
                    for i in range(n)
                ]
            )
            if n in (2, 15):
                self.assertEqual(len(build(data)["hole_sources"]), n)
            else:
                with self.assertRaises(ValueError):
                    build(data)

    def test_no_merging_overlaps_or_edge_breakout(self):
        for x in (0, 4.99, 5, 20, 23):
            with self.subTest(x=x), self.assertRaises(ValueError):
                build(receipt([(0, 0, 4), (x, 0, 6 if x != 20 else 10)]))

    def test_stale_or_paged_report(self):
        for change in (
            dict(sha256="f" * 64),
            dict(offset=1),
            dict(source_kind="part"),
            dict(next_offset=1),
            dict(triangles=[[]]),
            dict(triangle_count=42),
        ):
            with self.assertRaises(ValueError):
                build(receipt() | change)

    def reject(self, *changes):
        for change in changes:
            data = receipt()
            change(data["recognition"])
            with self.subTest(line=change.__code__.co_firstlineno), self.assertRaises(ValueError):
                build(data)

    def test_reject_incomplete_evidence(self):
        self.reject(
            lambda r: r.update(coordinate_unit="unspecified"),
            lambda r: r.update(source_unit="cm"),
            lambda r: r.update(truncated=True),
            lambda r: r.update(unclassified_faces=1),
            lambda r: r.update(status="partial"),
            lambda r: r["topology"].update(boundary_edges=1),
            lambda r: r["walls"][2].update(first_face=0),
            lambda r: r["walls"][1].update(kind="flat_bottom_bore"),
            lambda r: r["walls"][1].update(internal=False),
        )

    def test_refuse_inconsistent_geometry(self):
        self.reject(
            lambda r: r.update(axis=[0, 0, 0]),
            lambda r: r.update(axis=[0, 1, 0]),
            lambda r: r.update(axial_span=11),
            lambda r: r["planes"][1].update(point=[0, 0, 0]),
            lambda r: r["walls"][1].update(diameters=[5, 6]),
            lambda r: r["walls"][2].update(height=8),
            lambda r: r["walls"][1]["centers"][0].__setitem__(0, 24),
            lambda r: r["walls"][1].update(max_vertex_fit_error=1),
        )

    def test_nonfinite_and_coercion(self):
        self.reject(
            lambda r: r.update(axis=[0, 0, True]),
            lambda r: r["walls"][2].update(height="10"),
            lambda r: r["walls"][1].update(diameters=[math.inf, 6]),
            lambda r: r["planes"][0].update(point=[0, math.nan, 5]),
        )
