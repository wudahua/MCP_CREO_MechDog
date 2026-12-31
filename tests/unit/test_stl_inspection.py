"""Local mesh reads and default MCP discovery, without a Creo process."""

import asyncio
import hashlib
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import server, stl_inspection
from creo_mechdog.open_file import select_file
from creo_mechdog.stl_inspection import inspect_stl

FACE = b"""facet normal 0 0 1
  outer loop
    vertex -2 0 0
    vertex 0 5.0e+0 0
    vertex 0 0 3
  endloop
endfacet
"""
ASCII = b"solid test\n" + FACE + b"endsolid test\n"


def binary(count=1, z=3.0):
    record = struct.pack("<12fH", 0, 0, 1, -2, 0, 0, 0, 5, 0, 0, 0, z, 0)
    return b"solid binary".ljust(80, b"\0") + struct.pack("<I", count) + record * count


class StlInspectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "mesh.STL"

    def put(self, data):
        self.path.write_bytes(data)
        return str(self.path)

    def test_bounds_and_unknown_units_match_for_both_encodings(self):
        for fmt, data in (("ascii", b"\xef\xbb\xbf" + ASCII), ("binary", binary())):
            with self.subTest(fmt=fmt):
                result = inspect_stl(self.put(data))
                self.assertEqual(result["format"], fmt)
                self.assertEqual(result["bounding_box"], {"min": [-2, 0, 0], "max": [0, 5, 3]})
                self.assertEqual(result["triangle_count"], 1)
                self.assertEqual(result["triangles"], [])
                self.assertIsNone(result["next_offset"])
                self.assertIsNone(result["model_id"])
                self.assertEqual(result["units"], "unspecified")
                self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
                self.assertEqual(self.path.read_bytes(), data)

    def test_paging_checks_identity_and_scans_beyond_page(self):
        data = b"solid\n" + FACE + FACE.replace(b"0 0 3", b"0 0 9") + b"endsolid\n"
        path = self.put(data)
        first = inspect_stl(path, limit=1)
        self.assertEqual(first["bounding_box"]["max"][2], 9)
        self.assertEqual(first["next_offset"], 1)
        self.assertEqual(first["triangles"][0][2], [0, 0, 3])
        last = inspect_stl(path, 1, 1, first["sha256"])
        self.assertIsNone(last["next_offset"])
        self.assertEqual(last["triangles"][0][2], [0, 0, 9])
        self.put(data.replace(b"0 0 9", b"0 0 8"))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            inspect_stl(path, 1, 1, first["sha256"])

    def test_strict_files_no_partial_results(self):
        for data in (
            b"",
            b"solid\nendsolid",
            ASCII * 2,
            ASCII + b"junk",
            ASCII[:-16],
            ASCII.replace(b"vertex", b"point", 1),
            ASCII.replace(b"5.0e+0", b"1e999"),
            ASCII.replace(b"endloop", b"endloop junk"),
            ASCII.replace(b"0 0 3", b"0 0 NaN"),
            binary(0),
            binary()[:-1],
            binary() + b"\0",
            binary(z=float("inf")),
            b"solid\n" + b" " * 4097 + ASCII,
        ):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                inspect_stl(self.put(data), limit=1)

    def test_bounds_and_page_validation(self):
        path = self.put(binary(65))
        first = inspect_stl(path, limit=64)
        self.assertLess(len(json.dumps(first)), 32768)
        self.assertEqual(len(first["triangles"]), 64)
        for args in ((0, 65), (-1, 1), (1, 1), (0, True), (0, 1, "abc"), (65, 1, first["sha256"])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                inspect_stl(path, *args)
        for key in ("MAX_BYTES", "MAX_FACETS"):
            with patch.object(stl_inspection, key, 1), self.assertRaises(ValueError):
                inspect_stl(path)

    def test_file_change_while_reading(self):
        path = self.put(binary())
        original = stl_inspection._read_mesh

        def change(*args):
            result = original(*args)
            with self.path.open("ab") as stream:
                stream.write(b"!")
            return result

        with (
            patch.object(stl_inspection, "_read_mesh", change),
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            inspect_stl(path)

    def test_no_relative_unc_or_native_file_and_native_open_routes_stl(self):
        for path in (
            "part.stl",
            r"\\host\share\mesh.stl",
            str(self.path.with_suffix(".prt")),
            str(self.path),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                inspect_stl(path)
        if os.name == "nt":
            with self.assertRaisesRegex(ValueError, "creo_inspect_stl"):
                select_file(self.put(ASCII))

    def test_both_profiles_expose_the_same_read_and_adoption_routes(self):
        for profile in ("compact", "full"):
            with (
                self.subTest(profile=profile),
                patch.dict(os.environ, CREO_MCP_TOOL_PROFILE=profile),
            ):
                tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
                self.assertTrue(
                    {"creo_list_session_models", "creo_adopt_current_model", "creo_inspect_stl"}
                    <= tools.keys()
                )
                self.assertTrue(tools["creo_inspect_stl"].annotations.read_only_hint)
                self.assertFalse(tools["creo_adopt_current_model"].annotations.read_only_hint)
                self.assertEqual(tools["creo_inspect_stl"].input_schema["required"], ["file_path"])
                self.assertEqual(
                    server._support_status()["stl_inspection"]["tool"], "creo_inspect_stl"
                )

    def test_mcp_handler_uses_no_toolkit(self):
        with (
            patch.object(server.startup, "require_ready", side_effect=AssertionError),
            patch.object(server.bridge, "toolkit_lock", side_effect=AssertionError),
        ):
            result = asyncio.run(server.creo_inspect_stl(self.put(binary(2)), limit=1))
            self.assertEqual(result["triangle_count"], 2)
            self.assertEqual(result["next_offset"], 1)
