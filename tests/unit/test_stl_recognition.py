"""Independent generated mesh controls for the opt-in STL reader."""

import asyncio
import hashlib
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import server, stl_inspection
from creo_mechdog.stl_inspection import inspect_stl
from creo_mechdog.stl_recognition import _pattern, recognize


def part(profile=((4, 10), (4, 0)), *, n=32, offset=0, aspect=1):
    # Sweep the outer wall, top, inner section and bottom in that order.
    def ring(r, z):
        x = 0 if r == 20 else offset
        k = 1 if r == 20 else aspect
        return [
            (x + r * math.cos(math.tau * i / n), k * r * math.sin(math.tau * i / n), z)
            for i in range(n)
        ]

    loops = [ring(r, z) for r, z in ((20, 0), (20, 10), *profile)]
    faces = []
    for a, b in zip(loops, loops[1:] + loops[:1]):
        for i in range(n):
            for tri in ((a[i - 1], a[i], b[i]), (a[i - 1], b[i], b[i - 1])):
                if len(set(tri)) == 3:
                    faces.append(tri)
    return faces


def binary(faces):
    return struct.pack("<80sI", b"synthetic", len(faces)) + b"".join(
        struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0) for a, b, c in faces
    )


def internal(data):
    return [w for w in data["walls"] if w["internal"]]


def flange(plug=False):
    """Four quadrant patches with shared radial seams, optionally one solid quadrant."""
    faces = []
    rim = [(20 * math.cos(i * math.tau / 64), 20 * math.sin(i * math.tau / 64)) for i in range(64)]

    def strip(a, b):
        for i in range(len(a)):
            for face in ((a[i - 1], a[i], b[i]), (a[i - 1], b[i], b[i - 1])):
                if len(set(face)) == 3:
                    faces.append(face)

    strip([(*p, 0) for p in rim], [(*p, 6) for p in rim])
    for q, (x, y) in enumerate(((7, 7), (-7, 7), (-7, -7), (7, -7))):
        first, last = rim[q * 16], rim[(q * 16 + 16) % 64]

        def radial(pt):
            return [(pt[0] * i / 16, pt[1] * i / 16) for i in range(1, 16)]

        border = [
            (0, 0),
            *radial(first),
            *[rim[i % 64] for i in range(q * 16, q * 16 + 17)],
            *reversed(radial(last)),
        ]
        radius = 0 if plug and q == 0 else 2
        center = (x + 1, y - 1)
        hole = []
        for u, v in border:
            a = math.atan2(v - center[1], u - center[0])
            hole.append((center[0] + radius * math.cos(a), center[1] + radius * math.sin(a)))
        strip([(*p, 6) for p in border], [(*p, 6) for p in hole])
        strip([(*p, 6) for p in hole], [(*p, 0) for p in hole])
        strip([(*p, 0) for p in hole], [(*p, 0) for p in border])
    return faces


class MeshGeometry(unittest.TestCase):
    def test_observed_array_translation_and_plug(self):
        data = recognize(flange(), "mm")
        self.assertEqual(len(internal(data)), 4)
        pattern = data["circular_pattern"]
        self.assertLess(math.dist(pattern["center"], (1, -1, 0)), 1e-7)
        self.assertAlmostEqual(pattern["radius"], math.hypot(7, 7))
        self.assertEqual(pattern["step_deg"], 90)
        plugged = recognize(flange(plug=True), "mm")
        self.assertEqual(len(internal(plugged)), 3)
        self.assertNotIn("circular_pattern", plugged)

    def test_through_bore_in_source_frame(self):
        data = recognize(part(offset=3), "mm")
        self.assertEqual(data["status"], "candidates")
        self.assertEqual(len(data["planes"]), 2)
        self.assertEqual(data["unclassified_faces"], 0)
        (hole,) = internal(data)
        self.assertEqual(hole["kind"], "through_bore")
        self.assertAlmostEqual(hole["centers"][0][0], 3)
        self.assertAlmostEqual(hole["diameters"][1], 8)
        self.assertAlmostEqual(hole["height"], 10)
        self.assertEqual(hole["face_count"], 64)
        self.assertTrue(data["candidates_only"])
        self.assertNotIn("circular_pattern", data)

    def test_blind_with_floor(self):
        data = recognize(part(((4, 10), (4, 6), (0, 6), (0, 0))), None)
        (hole,) = internal(data)
        self.assertEqual(hole["kind"], "flat_bottom_bore")
        self.assertAlmostEqual(hole["height"], 4)
        self.assertEqual(data["coordinate_unit"], "unspecified")

    def test_two_opposing_blind_holes_are_not_joined(self):
        data = recognize(part(((4, 10), (4, 7), (0, 7), (0, 3), (4, 3), (4, 0))), "mm")
        self.assertEqual([w["kind"] for w in internal(data)], ["flat_bottom_bore"] * 2)
        for w in internal(data):
            self.assertAlmostEqual(w["height"], 3)

    def test_counterbore_keeps_separate_levels(self):
        data = recognize(part(((6, 10), (6, 8), (4, 8), (4, 0))), "mm")
        self.assertEqual([w["kind"] for w in internal(data)], ["cylinder"] * 2)
        self.assertEqual(sorted(round(w["height"]) for w in internal(data)), [2, 8])
        self.assertEqual(len(data["planes"]), 3)

    def test_conical_entry_is_not_a_cylinder(self):
        data = recognize(part(((6, 10), (4, 8), (4, 0))), "mm")
        cone, bore = internal(data)
        self.assertEqual(cone["kind"], "frustum")
        self.assertAlmostEqual(cone["diameters"][0], 8)
        self.assertAlmostEqual(cone["diameters"][1], 12)
        self.assertEqual(bore["kind"], "cylinder")

    def test_unequal_rim_sampling_at_countersink(self):
        # Split the shared rim on both sides of the junction. The pilot now
        # has 56 vertices at the cone and only 28 at the opposite opening.
        mesh = []
        for tri in part(((5, 10), (2.5, 7.5), (2.5, 0)), n=28):
            for i, a in enumerate(tri):
                b, c = tri[(i + 1) % 3], tri[(i + 2) % 3]
                if a[2] == b[2] == 7.5:
                    x, y = a[0] + b[0], a[1] + b[1]
                    scale = 2.5 / math.hypot(x, y)
                    mid = (x * scale, y * scale, 7.5)
                    mesh.extend(((a, mid, c), (mid, b, c)))
                    break
            else:
                mesh.append(tri)
        result = recognize(mesh, "mm")
        self.assertEqual(result["status"], "candidates")
        self.assertEqual(result["unclassified_faces"], 0)
        self.assertCountEqual(
            [(w["kind"], w["face_count"]) for w in internal(result)],
            [("cylinder", 84), ("frustum", 84)],
        )

    def test_arbitrary_rigid_pose_and_reversed_winding(self):
        def pose(p):
            x, y, z = p
            return (11 + x, 4 + 0.8 * y - 0.6 * z, 30 + 0.6 * y + 0.8 * z)

        faces = [tuple(pose(p) for p in reversed(f)) for f in reversed(part())]
        data = recognize(faces, "mm")
        (hole,) = internal(data)
        self.assertLess(math.dist(data["axis"], (0, -0.6, 0.8)), 1e-8)
        self.assertLess(math.dist(hole["centers"][0], (11, 4, 30)), 1e-8)
        self.assertLess(math.dist(hole["centers"][1], (11, -2, 38)), 1e-8)

    def test_no_guess_for_ellipse_or_sparse_polygon(self):
        for mesh in (part(aspect=0.7), part(n=4), part(n=8)):
            result = recognize(mesh, None)
            self.assertEqual(internal(result), [])
            self.assertGreater(result["unclassified_faces"], 0)

    def test_missing_facets_duplicate_facets_and_bad_winding(self):
        mesh = part()
        for faces, field in [
            (mesh[1:], "boundary_edges"),
            (mesh + [mesh[0]], "nonmanifold_edges"),
            ([mesh[0][::-1]] + mesh[1:], "inconsistent_edges"),
        ]:
            data = recognize(faces, None)
            self.assertEqual(data["status"], "unsupported")
            self.assertGreater(data["topology"][field], 0)
            self.assertEqual(data["walls"], [])
        open_mesh = recognize(mesh[1:], None)
        self.assertEqual(len(open_mesh["boundary_sample"]), 3)
        self.assertEqual(open_mesh["topology"]["boundary_components"], 1)
        missing_two = recognize(mesh[1:32] + mesh[33:], None)
        self.assertEqual(missing_two["topology"]["boundary_components"], 2)

    def test_truncation_does_not_claim_complete_pattern(self):
        with patch("creo_mechdog.stl_recognition._MAX_RESULTS", 2):
            result = recognize(flange(), "mm")
        self.assertEqual(len(result["walls"]), 2)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["status"], "partial")
        self.assertNotIn("circular_pattern", result)

    def test_unsafe_coordinate_range_does_not_produce_nan(self):
        extreme = [((-1e308, 0, 0), (1e308, 0, 0), (0, 1, 0))]
        result = recognize(extreme, "m")
        self.assertEqual(result["reason"], "unsupported_coordinate_range")
        json.dumps(result, allow_nan=False)

    def test_multiple_shells_and_degenerate_triangles(self):
        mesh = part()
        other = [tuple((x + 100, y, z) for x, y, z in f) for f in mesh]
        self.assertEqual(recognize(mesh + other, None)["reason"], "multiple_shells")
        self.assertEqual(recognize(mesh + [(mesh[0][0],) * 3], None)["reason"], "degenerate_facet")

    def test_pattern_center_is_measured_not_forced_to_origin(self):
        holes = [((x + 3, y - 2), 1.0) for x, y in ((5, 0), (0, 5), (-5, 0), (0, -5))]
        center, r, _ = _pattern(holes)
        self.assertLess(math.dist(center, (3, -2)), 1e-9)
        self.assertAlmostEqual(r, 5)
        self.assertIsNone(_pattern(holes[:-1]))
        self.assertIsNone(_pattern(holes[:-1] + [((3, -7), 2.0)]))
        self.assertIsNone(_pattern(holes[:-1] + [((3.5, -7), 1.0)]))


class RecognitionRoute(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.path = Path(base.name) / "generated.stl"
        self.raw = binary(part())
        self.path.write_bytes(self.raw)

    def inspect(self, **options):
        return inspect_stl(str(self.path), recognize_geometry=True, **options)

    def test_raw_default_and_explicit_scales(self):
        plain = inspect_stl(str(self.path))
        self.assertNotIn("recognition", plain)
        for unit, scale in [(None, None), ("mm", 1.0), ("cm", 10.0), ("m", 1000.0), ("in", 25.4)]:
            result = self.inspect(length_unit=unit, expected_sha256=plain["sha256"])
            data = result.pop("recognition")
            self.assertEqual(result, plain)
            self.assertEqual(data["scale_to_mm"], scale)
            self.assertEqual(data["coordinate_unit"], "mm" if unit else "unspecified")
            self.assertAlmostEqual(internal(data)[0]["height"], 10 * (scale or 1))
        self.assertEqual(plain["sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_ascii_binary_parity(self):
        mesh = part()
        text = "solid fixture\n"
        for face in mesh:
            text += "facet normal 1 2 3\nouter loop\n"
            text += "".join("vertex %r %r %r\n" % p for p in face)
            text += "endloop\nendfacet\n"
        self.path.write_text(text + "endsolid fixture\n", encoding="ascii")
        result = self.inspect()
        self.assertEqual(result["format"], "ascii")
        (hole,) = internal(result["recognition"])
        self.assertAlmostEqual(hole["diameters"][0], 8)

    def test_stale_digest_rejected_before_fitting(self):
        digest = self.inspect()["sha256"]
        self.path.write_bytes(binary(part(offset=2)))
        with (
            patch.object(stl_inspection, "recognize", side_effect=AssertionError),
            self.assertRaisesRegex(ValueError, "digest mismatch"),
        ):
            self.inspect(expected_sha256=digest)

    def test_recognition_limit_does_not_change_default_reader(self):
        with patch.object(stl_inspection, "MAX_RECOGNITION_FACETS", 8):
            with self.assertRaisesRegex(ValueError, "Recognition supports"):
                self.inspect()
            self.assertEqual(len(inspect_stl(str(self.path), limit=2)["triangles"]), 2)

    def test_invalid_requests(self):
        for opt in (
            dict(length_unit="inch"),
            dict(recognize_geometry=1),
            dict(recognize_geometry=True, limit=1),
            dict(recognize_geometry=True, length_unit="parsecs"),
            dict(length_unit="mm"),
        ):
            with self.assertRaises(ValueError):
                inspect_stl(str(self.path), **opt)

    def test_mcp_profiles_no_creo_and_no_file_write(self):
        with (
            patch.object(server.startup, "require_ready", side_effect=AssertionError),
            patch.object(server.bridge, "toolkit_lock", side_effect=AssertionError),
        ):
            for profile in ("compact", "full"):
                with patch.dict("os.environ", CREO_MCP_TOOL_PROFILE=profile):
                    tools = asyncio.run(server.mcp.list_tools())
                    tool = next(t for t in tools if t.name == "creo_inspect_stl")
                    self.assertTrue(tool.annotations.read_only_hint)
                    self.assertIn("recognize_geometry", tool.input_schema["properties"])
                    result = asyncio.run(
                        server.creo_inspect_stl(
                            str(self.path), recognize_geometry=True, length_unit="mm"
                        )
                    )
                    self.assertEqual(internal(result["recognition"])[0]["kind"], "through_bore")
                    self.assertLess(len(json.dumps(result, allow_nan=False)), 32768)
        self.assertEqual(self.path.read_bytes(), self.raw)
