"""Read-only mesh diagnostics using only procedurally generated triangles."""

import asyncio
import hashlib
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import server
from creo_mechdog import stl_diagnostics as diagnostics
from creo_mechdog.stl_inspection import inspect_stl
from tests.unit.test_stl_recognition import binary

A, B, C, D = (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)
TETRA = [(A, C, B), (A, B, D), (B, C, D), (C, A, D)]


def grid(width, height):
    for i in range(width):
        for j in range(height):
            a, b, c, d = (i, j, 0), (i + 1, j, 0), (i + 1, j + 1, 0), (i, j + 1, 0)
            yield a, b, c
            yield a, c, d


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "sample.stl"
        self.path.write_bytes(binary(TETRA))

    def result(self, **kw):
        return inspect_stl(str(self.path), diagnose_mesh=True, **kw)

    def summary(self, faces):
        self.path.write_bytes(binary(faces))
        return self.result()["mesh_diagnostics"]

    def test_closed_tetrahedron_and_projection(self):
        d = self.summary(TETRA)
        self.assertEqual((d["vertices"], d["edges"], d["indexed_faces"]), (4, 6, 4))
        self.assertEqual(d["edge_connected_components"], 1)
        self.assertEqual(d["boundary_edges"], 0)
        self.assertEqual(d["inconsistent_edges"], 0)
        self.assertEqual(d["nonmanifold_edges"], 0)
        self.assertEqual(d["boundary_graph"]["simple_loops"], 0)
        self.assertAlmostEqual(d["surface_area_raw_squared"], (3 + math.sqrt(3)) / 2)
        self.assertEqual(d["absolute_projected_area_raw_squared"], [1, 1, 1])
        self.assertNotIn("solid", d)

    def test_shared_vertex_is_not_an_edge(self):
        d = self.summary([(A, B, C), (A, (-1, 0, 0), (0, -1, 0))])
        self.assertEqual(d["edge_connected_components"], 2)
        self.assertEqual(d["boundary_edges"], 6)
        self.assertEqual(d["boundary_graph"]["simple_loops"], 0)
        self.assertEqual(d["boundary_graph"]["other_components"], 1)

    def test_winding_and_third_owner(self):
        d = self.summary([TETRA[0][::-1], *TETRA[1:]])
        self.assertEqual(d["inconsistent_edges"], 3)
        self.assertEqual(d["nonmanifold_edges"], 0)
        d = self.summary([*TETRA, TETRA[0], TETRA[0]])
        self.assertEqual(d["nonmanifold_edges"], 3)
        self.assertEqual(d["inconsistent_edges"], 0)
        self.assertEqual(d["edge_connected_components"], 1)

    def test_multiple_loops_no_snapping(self):
        clone = [tuple((x - 1.00001, y, z) for x, y, z in f) for f in TETRA[1:]]
        d = self.summary([*TETRA[1:], *clone])
        self.assertEqual(d["edge_connected_components"], 2)
        self.assertEqual(d["boundary_edges"], 6)
        self.assertEqual(d["boundary_graph"]["simple_loops"], 2)
        self.assertEqual(d["boundary_graph"]["largest_loop_edges"], 3)

    def test_degenerate_exclusion(self):
        d = self.summary([(A, A, B), (A, B, (2, 0, 0))])
        self.assertEqual(d["excluded_zero_area_faces"], 2)
        self.assertEqual((d["indexed_faces"], d["edges"], d["vertices"]), (0, 0, 0))
        self.assertEqual(d["edge_connected_components"], 0)

    def test_large_grid_does_not_bypass_recognition_limit(self):
        d = self.summary(list(grid(160, 160)))
        self.assertEqual(d["indexed_faces"], 51200)
        self.assertEqual(d["edge_connected_components"], 1)
        self.assertEqual(d["boundary_edges"], 640)
        self.assertEqual(d["boundary_graph"]["simple_loops"], 1)
        self.assertEqual(d["surface_area_raw_squared"], 25600)
        self.assertLess(len(json.dumps(d, allow_nan=False)), 2048)
        with self.assertRaisesRegex(ValueError, "50000 facets"):
            inspect_stl(str(self.path), recognize_geometry=True)

    def test_boundary_budget_preserves_counts(self):
        with patch.object(diagnostics, "MAX_BOUNDARY_GRAPH", 3):
            d = self.summary(list(grid(1, 1)))
        self.assertEqual(d["boundary_edges"], 4)
        self.assertEqual(d["boundary_graph"]["status"], "skipped_limit")
        self.assertNotIn("simple_loops", d["boundary_graph"])

    def test_independent_caps_and_default_reader(self):
        for name in ("MAX_DIAGNOSTIC_FACETS", "MAX_VERTICES", "MAX_EDGES"):
            with self.subTest(name=name), patch.object(diagnostics, name, 2):
                with self.assertRaisesRegex(ValueError, "limit exceeded"):
                    self.result()
                page = inspect_stl(str(self.path), limit=1)
                self.assertNotIn("mesh_diagnostics", page)
                self.assertEqual(page["next_offset"], 1)

    def test_no_combined_modes_or_stale_digest(self):
        for opts in (
            dict(diagnose_mesh=1),
            dict(diagnose_mesh=True, limit=1),
            dict(diagnose_mesh=True, recognize_geometry=True),
            dict(diagnose_mesh=True, length_unit="cm"),
            dict(diagnose_mesh=True, expected_sha256="0" * 64),
        ):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                inspect_stl(str(self.path), **opts)

    def test_ascii_and_extreme_coordinates(self):
        data = b"solid\nfacet normal 0 0 0\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid\n"
        self.path.write_bytes(data)
        self.assertEqual(self.result()["mesh_diagnostics"], self.summary([(A, B, C)]))
        self.path.write_bytes(data.replace(b"vertex 1 ", b"vertex 1e180 "))
        with self.assertRaisesRegex(ValueError, "too large"):
            self.result()

    def test_compact_full_and_no_toolkit(self):
        raw = self.path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        with (
            patch.object(server.startup, "require_ready", side_effect=AssertionError),
            patch.object(server.bridge, "toolkit_lock", side_effect=AssertionError),
        ):
            for profile in ("compact", "full"):
                with patch.dict(os.environ, CREO_MCP_TOOL_PROFILE=profile):
                    tools = asyncio.run(server.mcp.list_tools())
                    tool = next(t for t in tools if t.name == "creo_inspect_stl")
                    self.assertTrue(tool.annotations.read_only_hint)
                    self.assertFalse(tool.input_schema["properties"]["diagnose_mesh"]["default"])
                    result = asyncio.run(
                        server.creo_inspect_stl(
                            str(self.path), diagnose_mesh=True, expected_sha256=digest
                        )
                    )
                    self.assertEqual(result["mesh_diagnostics"]["edges"], 6)
                    self.assertEqual(result["sha256"], digest)
                    self.assertEqual(result["triangles"], [])
                    self.assertNotIn("recognition", result)
        self.assertEqual(raw, self.path.read_bytes())
