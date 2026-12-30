"""Unit tests for v0.122.0 Tier-1 freeform surface & quilt editing features."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.capabilities import (
    REGISTERED_OPERATIONS,
    UNAVAILABLE_OPERATIONS,
    require_available,
)
from creo_mechdog.crosscad.compiler import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.profile import (
    PROFILE_VERSION,
    load_mapping_matrix,
    validate_profile,
)
from creo_mechdog.schema import validate_operations


class SurfaceTier1SchemaTests(unittest.TestCase):
    def test_surface_extend_valid_variants(self):
        ops = validate_operations(
            [
                {
                    "op": "surface_extend",
                    "label": "ext1",
                    "quilt": {"kind": "quilt_feature", "label": "q1"},
                    "edge_near": [20.0, 0.0, 15.0],
                    "distance": 10.0,
                    "extend_type": "tangent",
                },
                {
                    "op": "surface_extend",
                    "label": "ext2",
                    "quilt": {"kind": "quilt", "id": 63},
                    "all_boundary_edges": True,
                    "distance": 5.0,
                },
                {
                    "op": "surface_extend",
                    "label": "ext3",
                    "edges": [{"kind": "edge", "id": 56}],
                    "distance": 8.0,
                    "extend_type": "same",
                },
            ]
        )
        self.assertEqual([o["op"] for o in ops], ["surface_extend"] * 3)

    def test_surface_extend_rejects_invalid_modes_and_targets(self):
        bad_cases = [
            # unverified extend_type
            {
                "op": "surface_extend",
                "label": "e1",
                "quilt": {"kind": "quilt", "id": 1},
                "all_boundary_edges": True,
                "distance": 5.0,
                "extend_type": "approx",
            },
            # missing target
            {"op": "surface_extend", "label": "e2", "distance": 5.0},
            # edge_near without quilt
            {
                "op": "surface_extend",
                "label": "e3",
                "edge_near": [0, 0, 0],
                "distance": 5.0,
            },
            # conflicting explicit + quilt selector
            {
                "op": "surface_extend",
                "label": "e4",
                "quilt": {"kind": "quilt", "id": 1},
                "edges": [{"kind": "edge", "id": 10}],
                "all_boundary_edges": True,
                "distance": 5.0,
            },
            # non-positive distance
            {
                "op": "surface_extend",
                "label": "e5",
                "quilt": {"kind": "quilt", "id": 1},
                "all_boundary_edges": True,
                "distance": 0.0,
            },
        ]
        for case in bad_cases:
            with self.subTest(label=case["label"]):
                with self.assertRaises(ValueError):
                    validate_operations([case])

    def test_delete_body_and_delete_quilt_validation(self):
        ops = validate_operations(
            [
                {"op": "delete_body", "label": "db1", "body_label": "b2"},
                {"op": "delete_body", "label": "db2", "body_id": 90},
                {"op": "delete_body", "label": "db3", "bodies": ["b2", {"id": 91}]},
                {
                    "op": "delete_quilt",
                    "label": "dq1",
                    "reference": {"kind": "quilt_feature", "label": "q2"},
                },
                {
                    "op": "delete_quilt",
                    "label": "dq2",
                    "reference": {"kind": "quilt", "id": 127},
                },
            ]
        )
        self.assertEqual(len(ops), 5)

        for bad in (
            {"op": "delete_body", "label": "db_bad1"},
            {"op": "delete_body", "label": "db_bad2", "body_id": -1},
            {"op": "delete_body", "label": "db_bad3", "bodies": []},
            {"op": "delete_body", "label": "db_bad4", "bodies": [True]},
            {
                "op": "delete_quilt",
                "label": "dq_bad",
                "reference": {"kind": "datum_plane", "label": "top"},
            },
        ):
            with self.subTest(label=bad["label"]):
                with self.assertRaises(ValueError):
                    validate_operations([bad])

    def test_extrude_surface_allows_draft_and_blind_depth2(self):
        ops = validate_operations(
            [
                {
                    "op": "extrude",
                    "label": "se1",
                    "sketch": "sk1",
                    "mode": "surface",
                    "depth_type": "blind",
                    "depth": 20.0,
                    "draft_angle": 10.0,
                },
                {
                    "op": "extrude",
                    "label": "se2",
                    "sketch": "sk1",
                    "mode": "surface",
                    "depth_type": "blind",
                    "depth": 15.0,
                    "depth2_type": "blind",
                    "depth2": 5.0,
                },
                {
                    "op": "extrude",
                    "label": "se3",
                    "sketch": "sk1",
                    "mode": "surface",
                    "depth_type": "blind",
                    "depth": 10.0,
                    "start_offset": 5.0,
                },
            ]
        )
        self.assertEqual(ops[0]["draft_angle"], 10.0)
        self.assertEqual(ops[1]["depth2_type"], "blind")

        # depth2_type='to_next' remains solid-only
        with self.assertRaises(ValueError):
            validate_operations(
                [
                    {
                        "op": "extrude",
                        "label": "se_bad",
                        "sketch": "sk1",
                        "mode": "surface",
                        "depth_type": "blind",
                        "depth": 10.0,
                        "depth2_type": "to_next",
                    }
                ]
            )

    def test_capabilities_and_boundary_fill_gate(self):
        for name in ("surface_extend", "delete_body", "delete_quilt"):
            self.assertIn(name, REGISTERED_OPERATIONS)
            self.assertNotIn(name, UNAVAILABLE_OPERATIONS)
        self.assertIn("surface_boundary_fill", UNAVAILABLE_OPERATIONS)
        with self.assertRaisesRegex(ValueError, "ProFeatureElemtreeExtract returns -18"):
            require_available([{"op": "surface_boundary_fill", "label": "bf"}])


class CrossCADProfile120Tests(unittest.TestCase):
    def test_matrix_and_profile_version_120(self):
        matrix = load_mapping_matrix()
        self.assertEqual(PROFILE_VERSION, "1.2.0")
        self.assertGreaterEqual(len(matrix["nodes"]), 38)
        self.assertIn("crosscad-ir/1.2", matrix["ir_schema_versions"])
        self.assertIn("surface_cut", matrix["by_type"])
        self.assertIn("var_fillet", matrix["by_type"])

    def test_cascaded_trim_surface_to_thicken(self):
        graph = {
            "schema_version": "crosscad-ir/1.2",
            "extrude_direction_basis": "sketch_frame",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.02,
                            "cy": 0.015,
                            "width": 0.04,
                            "height": 0.03,
                        }
                    ],
                },
                {"id": "q1", "type": "surface_planar", "sketch": "sk1"},
                {
                    "id": "t1",
                    "type": "trim_surface",
                    "surface_bodies": ["q1"],
                    "trim_tool": {"datum": "right", "offset": 0.03},
                    "pick_points": [[0.01, 0.015, 0.0]],
                    "keep": True,
                    "mutual": False,
                },
                {
                    "id": "t2",
                    "type": "trim_surface",
                    "surface_bodies": ["t1"],
                    "trim_tool": {"datum": "top", "offset": 0.02},
                    "pick_points": [[0.01, 0.01, 0.0]],
                    "keep": True,
                    "mutual": False,
                },
                {
                    "id": "th1",
                    "type": "thicken",
                    "surface": "t2",
                    "thickness": 0.002,
                    "side": "side1",
                },
            ],
        }
        rep = validate_profile(graph)
        self.assertTrue(rep.ok, rep.errors + rep.gaps)
        compiled = compile_sw_graph(graph)
        self.assertEqual(compiled.profile_version, "1.2.0")
        ops = [o["op"] for o in compiled.operations]
        self.assertEqual(
            ops,
            [
                "sketch",
                "surface_fill",
                "datum_plane",
                "surface_trim",
                "datum_plane",
                "surface_trim",
                "thicken",
            ],
        )
        # Validate downstream out-of-bounds pick after cascaded trim is rejected
        bad_graph = {**graph, "nodes": list(graph["nodes"])}
        bad_graph["nodes"][3] = {
            **bad_graph["nodes"][3],
            "trim_tool": {"datum": "right", "offset": 0.035},
        }
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(bad_graph)

    def _cut_and_fillet_graph(self):
        return {
            "schema_version": "crosscad-ir/1.2",
            "extrude_direction_basis": "sketch_frame",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.02,
                            "cy": 0.015,
                            "width": 0.04,
                            "height": 0.03,
                        }
                    ],
                },
                {
                    "id": "b1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "depth": 0.02,
                },
                {
                    "id": "sk2",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0.01], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.02,
                            "cy": 0.015,
                            "width": 0.06,
                            "height": 0.05,
                        }
                    ],
                },
                {"id": "q_cut", "type": "surface_planar", "sketch": "sk2"},
                {"id": "sc1", "type": "surface_cut", "surface": "q_cut", "side": "negative"},
                {
                    "id": "vf1",
                    "type": "var_fillet",
                    "control_points": [
                        {"ratio": 0.0, "radius": 0.001},
                        {"ratio": 1.0, "radius": 0.003},
                    ],
                    "edges": [{"near": [0.04, 0.03, 0.005]}],
                },
            ],
        }

    def test_cut_direction_fields(self):
        for fields, expected in (
            ({}, "positive"),
            ({"side": "positive"}, "positive"),
            ({"side": "negative"}, "negative"),
        ):
            with self.subTest(fields=fields):
                graph = self._cut_and_fillet_graph()
                cut = graph["nodes"][-2]
                cut.pop("side", None)
                cut.update(fields)
                ops = compile_sw_graph(graph).operations
                self.assertEqual(next(o for o in ops if o.get("label") == "sc1")["side"], expected)
        for fields in (
            {"flip_side": False},
            {"flip_side": True},
            {"flip": True},
            {"side": "side1"},
            {"side": "side2"},
            {"side": "flip"},
            {"side": "up"},
            {"flip_side": 1},
        ):
            with self.subTest(fields=fields):
                graph = self._cut_and_fillet_graph()
                cut = graph["nodes"][-2]
                cut.pop("side", None)
                cut.update(fields)
                self.assertFalse(validate_profile(graph).ok)

    def test_var_fillet_radius_forms(self):
        controls = [{"point": [0.04, 0.03, 0], "radius": 0.001}, {"ratio": 1, "radius": 0.003}]
        for fields in (
            {"control_points": controls},
            {"start_radius": 0.001, "end_radius": 0.003},
        ):
            with self.subTest(fields=fields):
                graph = self._cut_and_fillet_graph()
                blend = graph["nodes"][-1]
                del blend["control_points"]
                blend.update(fields)
                ops = compile_sw_graph(graph).operations
                radii = next(o for o in ops if o.get("label") == "vf1")["variable_radii"]
                if "start_radius" in fields:
                    first = {"ratio": 0.0}
                else:
                    # BUG-390: 3D point lowers to preceding datum_points + datum_point_feature ref.
                    dp = next(o for o in ops if o.get("op") == "datum_points")
                    self.assertEqual(dp["points"][0]["position"], [40.0, 30.0, 0.0])
                    first = {"point": {"kind": "datum_point_feature", "label": dp["label"]}}
                self.assertEqual(radii, [dict(first, radius=1.0), {"ratio": 1.0, "radius": 3.0}])
        for fields in (
            {},
            {"radii": controls},
            {"radii": [0.001, 0.002]},
            {"control_points": controls, "start_radius": 0.001, "end_radius": 0.003},
            {"start_radius": 0.001},
            {"control_points": []},
            {"control_points": controls, "edges": []},
        ):
            with self.subTest(fields=fields):
                graph = self._cut_and_fillet_graph()
                blend = graph["nodes"][-1]
                del blend["control_points"]
                blend.update(fields)
                self.assertFalse(validate_profile(graph).ok)
        # Missing edges and global edge_index must be rejected offline.
        g_no_edges = self._cut_and_fillet_graph()
        del g_no_edges["nodes"][-1]["edges"]
        self.assertFalse(validate_profile(g_no_edges).ok)
        g_idx = self._cut_and_fillet_graph()
        g_idx["nodes"][-1]["edge_index"] = 0
        rep_idx = validate_profile(g_idx)
        self.assertFalse(rep_idx.ok)
        self.assertIn("TOPOLOGY_INDEX_IN_EXCHANGE", [e["code"] for e in rep_idx.errors])

    def test_box_default_datum_is_front_and_explicit_top_preserved(self):
        for ref, expected_u, expected_v in (
            (None, [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]),
            ({"datum": "top"}, [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]),
        ):
            with self.subTest(ref=ref):
                box = {"id": "b1", "type": "box", "width": 0.08, "depth": 0.06, "height": 0.02}
                if ref is not None:
                    box["ref"] = ref
                graph = {
                    "schema_version": "crosscad-ir/1.2",
                    "extrude_direction_basis": "sketch_frame",
                    "units": "meters",
                    "nodes": [box],
                }
                compiled = compile_sw_graph(graph)
                sk = next(o for o in compiled.operations if o["op"] == "sketch")
                self.assertEqual(sk["plane"]["u_axis"], expected_u)
                self.assertEqual(sk["plane"]["v_axis"], expected_v)

    def test_surface_cut_and_var_fillet_lowering(self):
        graph = self._cut_and_fillet_graph()
        rep = validate_profile(graph)
        self.assertTrue(rep.ok, rep.errors + rep.gaps)
        compiled = compile_sw_graph(graph)
        sc = next(o for o in compiled.operations if o.get("label") == "sc1")
        self.assertEqual(sc["op"], "solidify")
        self.assertEqual(sc["mode"], "cut")
        self.assertEqual(sc["side"], "negative")
        vf = next(o for o in compiled.operations if o.get("label") == "vf1")
        self.assertEqual(vf["op"], "round")
        self.assertEqual(
            vf["variable_radii"], [{"radius": 1.0, "ratio": 0.0}, {"radius": 3.0, "ratio": 1.0}]
        )

    def test_surface_extrude_draft_and_profile_compat(self):
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "profile_version": "1.1.0",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.02,
                            "cy": 0.015,
                            "width": 0.04,
                            "height": 0.03,
                        }
                    ],
                },
                {
                    "id": "se1",
                    "type": "surface_extrude",
                    "sketch": "sk1",
                    "depth": 0.02,
                    "draft_angle": math.radians(10.0),
                    "draft_outward": True,
                },
            ],
        }
        compiled = compile_sw_graph(graph)
        self.assertEqual(compiled.profile_version, "1.1.0")
        se = next(o for o in compiled.operations if o.get("label") == "se1")
        self.assertEqual(se["mode"], "surface")
        self.assertAlmostEqual(se["draft_angle"], 10.0, places=6)

        # Profile 1.0.0 rejects surface_cut / var_fillet as GAP
        g_old = {
            "schema_version": "crosscad-ir/1.0",
            "profile_version": "1.0.0",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.02,
                            "cy": 0.015,
                            "width": 0.04,
                            "height": 0.03,
                        }
                    ],
                },
                {"id": "q1", "type": "surface_planar", "sketch": "sk1"},
                {"id": "sc1", "type": "surface_cut", "surface": "q1"},
            ],
        }
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g_old)
        self.assertEqual(ctx.exception.code, "CROSSCAD_GAP_REJECTED")
