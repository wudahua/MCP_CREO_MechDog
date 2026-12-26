"""Offline unit tests for FEAT-257 Stage 4B parameter linkage expansion (v0.121.0)."""

from __future__ import annotations

import copy
import unittest

from creo_mechdog.crosscad import (
    apply_graph_parameter_edit,
    build_dimension_edit_request,
    canonical_payload_sha256,
    resolve_graph_parameter_pointer,
    resolve_rebuilt_parameter_target,
    verify_pattern_edit_topology,
)


def _wrap_graph_as_doc(
    graph: dict,
    *,
    doc_key: str = "part_4b",
    baseline: dict | None = None,
    feature_map: list[dict] | None = None,
) -> dict:
    from creo_mechdog.crosscad.analysis_doc import _extract_parameters

    bl = baseline or {
        "bbox": {"min_m": [0.0, 0.0, 0.0], "max_m": [0.06, 0.04, 0.03]},
        "volume_m3": 7.2e-5,
    }
    params = _extract_parameters(graph, bl, feature_map, executable=True)
    payload = {
        "root": doc_key,
        "documents": {
            doc_key: {
                "kind": "part",
                "geometry_kind": "part",
                "ir": {"schema_version": graph["schema_version"], "graph": graph},
                "baseline": bl,
                "parameters": params,
                "feature_map": feature_map or [],
                "checks": [],
            }
        },
    }
    return {
        "schema_version": "creo-analysis/1",
        "kind": "single_file_package",
        "payload": payload,
        "integrity": {"payload_sha256": canonical_payload_sha256(payload)},
    }


def _rect_sketch(
    node_id: str,
    width_m: float = 0.06,
    height_m: float = 0.04,
    *,
    dimensions: list[dict] | None = None,
    oblique: bool = False,
) -> dict:
    if oblique:
        profile = [
            {"eid": "l1", "kind": "line", "x1": 0.0, "y1": 0.0, "x2": width_m, "y2": 0.01},
            {"eid": "l2", "kind": "line", "x1": width_m, "y1": 0.01, "x2": width_m, "y2": height_m},
            {"eid": "l3", "kind": "line", "x1": width_m, "y1": height_m, "x2": 0.0, "y2": height_m},
            {"eid": "l4", "kind": "line", "x1": 0.0, "y1": height_m, "x2": 0.0, "y2": 0.0},
        ]
    else:
        profile = [
            {"eid": "l1", "kind": "line", "x1": 0.0, "y1": 0.0, "x2": width_m, "y2": 0.0},
            {"eid": "l2", "kind": "line", "x1": width_m, "y1": 0.0, "x2": width_m, "y2": height_m},
            {"eid": "l3", "kind": "line", "x1": width_m, "y1": height_m, "x2": 0.0, "y2": height_m},
            {"eid": "l4", "kind": "line", "x1": 0.0, "y1": height_m, "x2": 0.0, "y2": 0.0},
        ]
    sk: dict = {
        "id": node_id,
        "type": "sketch",
        "frame": {
            "origin": [0.0, 0.0, 0.0],
            "xdir": [1.0, 0.0, 0.0],
            "ydir": [0.0, 1.0, 0.0],
            "normal": [0.0, 0.0, 1.0],
        },
        "profile": profile,
    }
    if dimensions is not None:
        sk["dimensions"] = dimensions
    return sk


class TestExtrudeDepthLinkage(unittest.TestCase):
    def _dual_extrude_doc(self, d1: float = 0.02, d2: float = 0.01, ec: str = "blind") -> dict:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                _rect_sketch("sk1"),
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "depth": d1,
                    "depth2": d2,
                    "end_condition": ec,
                    "end_condition2": "blind",
                    "operation": "boss",
                },
            ],
        }
        return _wrap_graph_as_doc(graph)

    def test_unequal_dual_sided_extrude_resolves_and_builds_request(self) -> None:
        doc = self._dual_extrude_doc(0.02, 0.01)
        insp = {
            "model_id": "m1",
            "revision": 3,
            "features": [
                {
                    "id": 11,
                    "name": "ext1",
                    "dimensions": [
                        {"id": 101, "symbol": "d1", "type": 9, "value": 20.0},
                        {"id": 102, "symbol": "d2", "type": 9, "value": 10.0},
                    ],
                }
            ],
        }
        r1 = resolve_rebuilt_parameter_target(
            doc, "ext1_depth", insp, expected_model_id="m1", expected_revision=3
        )
        self.assertTrue(r1["ok"], r1)
        self.assertTrue(r1["native_write_allowed"])
        self.assertEqual(r1["semantic"], "extrude_depth")
        req1 = build_dimension_edit_request(r1, 30.0)
        self.assertEqual(req1["values"][0]["id"], 101)
        self.assertAlmostEqual(req1["values"][0]["value"], 30.0)

        r2 = resolve_rebuilt_parameter_target(
            doc, "ext1_depth2", insp, expected_model_id="m1", expected_revision=3
        )
        self.assertTrue(r2["ok"], r2)
        self.assertEqual(r2["semantic"], "extrude_depth2")
        req2 = build_dimension_edit_request(r2, 15.0)
        self.assertEqual(req2["values"][0]["id"], 102)
        self.assertAlmostEqual(req2["values"][0]["value"], 15.0)

    def test_equal_dual_sided_extrude_fails_closed(self) -> None:
        doc = self._dual_extrude_doc(0.015, 0.015)
        insp = {
            "model_id": "m1",
            "revision": 1,
            "features": [
                {
                    "id": 11,
                    "name": "ext1",
                    "dimensions": [
                        {"id": 101, "symbol": "d1", "type": 9, "value": 15.0},
                        {"id": 102, "symbol": "d2", "type": 9, "value": 15.0},
                    ],
                }
            ],
        }
        res = resolve_rebuilt_parameter_target(doc, "ext1_depth", insp)
        self.assertFalse(res["ok"])
        self.assertFalse(res["native_write_allowed"])
        self.assertEqual(res["error_code"], "AMBIGUOUS_EXTRUDE_DEPTH_SIDES")

    def test_through_all_extrude_fails_closed(self) -> None:
        doc = self._dual_extrude_doc(0.02, 0.01, ec="through_all")
        insp = {
            "model_id": "m1",
            "revision": 1,
            "features": [
                {"id": 11, "name": "ext1", "dimensions": [{"id": 101, "type": 9, "value": 20.0}]}
            ],
        }
        res = resolve_rebuilt_parameter_target(doc, "ext1_depth", insp)
        self.assertFalse(res["native_write_allowed"])
        self.assertEqual(res["error_code"], "PARAM_NOT_DRIVABLE")
        ed = apply_graph_parameter_edit(doc, "ext1_depth", 25.0, run_compile_preflight=False)
        self.assertFalse(ed["native_write_allowed"])

    def test_node_reorder_fails_closed(self) -> None:
        doc = self._dual_extrude_doc(0.02, 0.01)
        doc_reordered = copy.deepcopy(doc)
        nodes = doc_reordered["payload"]["documents"]["part_4b"]["ir"]["graph"]["nodes"]
        nodes[0], nodes[1] = nodes[1], nodes[0]
        doc_reordered["integrity"]["payload_sha256"] = canonical_payload_sha256(
            doc_reordered["payload"]
        )
        res = resolve_rebuilt_parameter_target(doc_reordered, "ext1_depth", {"features": []})
        self.assertFalse(res["native_write_allowed"])
        self.assertEqual(res["error_code"], "POINTER_NODE_MISMATCH")


class TestFilletAndChamferLinkage(unittest.TestCase):
    def _fillet_chamfer_doc(self, *, d1: float = 0.002, d2: float = 0.004) -> dict:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                _rect_sketch("sk1"),
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "depth": 0.02,
                    "operation": "boss",
                },
                {
                    "id": "fil1",
                    "type": "fillet",
                    "radius": 0.004,
                    "edges": [{"near": [0.06, 0.04, 0.01]}],
                },
                {
                    "id": "ch1",
                    "type": "chamfer",
                    "distance": d1,
                    "distance2": d2,
                    "angle_deg": 30.0,
                    "edges": [{"near": [0.0, 0.0, 0.01]}],
                },
            ],
        }
        return _wrap_graph_as_doc(graph)

    def test_fillet_with_matching_edge_anchor_resolves(self) -> None:
        doc = self._fillet_chamfer_doc()
        insp = {
            "model_id": "m2",
            "revision": 2,
            "edges": [{"id": 7, "midpoint_mm": [60.0, 40.0, 10.0]}],
            "features": [
                {
                    "id": 21,
                    "name": "fil1",
                    "dimensions": [{"id": 201, "symbol": "r5", "type": 3, "value": 4.0}],
                }
            ],
        }
        res = resolve_rebuilt_parameter_target(doc, "fil1_radius", insp)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["locator_verified"])
        req = build_dimension_edit_request(res, 6.0)
        self.assertAlmostEqual(req["values"][0]["value"], 6.0)
        with self.assertRaisesRegex(ValueError, "INVALID_POSITIVE_VALUE"):
            build_dimension_edit_request(res, -1.0)

    def test_fillet_edge_anchor_mismatch_fails_closed(self) -> None:
        doc = self._fillet_chamfer_doc()
        insp = {
            "edges": [{"id": 7, "midpoint_mm": [0.0, 0.0, 10.0]}],
            "features": [
                {
                    "id": 21,
                    "name": "fil1",
                    "dimensions": [{"id": 201, "symbol": "r5", "type": 3, "value": 4.0}],
                }
            ],
        }
        res = resolve_rebuilt_parameter_target(doc, "fil1_radius", insp)
        self.assertFalse(res["native_write_allowed"])
        self.assertEqual(res["error_code"], "EDGE_ANCHOR_MISMATCH")

    def test_fillet_post_rebuild_consumed_corner_cylinder_fallback(self) -> None:
        doc = self._fillet_chamfer_doc()
        # Sharp corner [60, 40, 10] consumed by R=4 cylinder centered at [56, 36, *]
        # (distance = 4*sqrt(2) = 5.657 mm)
        insp_ok = {
            "edges": [{"id": 7, "midpoint_mm": [56.0, 40.0, 10.0]}],
            "surfaces": [
                {
                    "type": 36,
                    "surface_type": "CYLINDER",
                    "origin": [56.0, 36.0, 0.0],
                    "axis": [0.0, 0.0, 1.0],
                    "radius": 4.0,
                }
            ],
            "features": [
                {
                    "id": 21,
                    "name": "fil1",
                    "dimensions": [{"id": 201, "symbol": "r5", "type": 3, "value": 4.0}],
                }
            ],
        }
        r_ok = resolve_rebuilt_parameter_target(doc, "fil1_radius", insp_ok)
        self.assertTrue(r_ok["ok"], r_ok)
        self.assertTrue(r_ok["locator_verified"])

        # Wrong radius or distant cylinder MUST still fail closed
        insp_bad_r = copy.deepcopy(insp_ok)
        insp_bad_r["surfaces"][0]["radius"] = 8.0
        r_bad_r = resolve_rebuilt_parameter_target(doc, "fil1_radius", insp_bad_r)
        self.assertFalse(r_bad_r["native_write_allowed"])
        self.assertEqual(r_bad_r["error_code"], "EDGE_ANCHOR_MISMATCH")

        insp_far = copy.deepcopy(insp_ok)
        insp_far["surfaces"][0]["origin"] = [0.0, 0.0, 0.0]
        r_far = resolve_rebuilt_parameter_target(doc, "fil1_radius", insp_far)
        self.assertFalse(r_far["native_write_allowed"])
        self.assertEqual(r_far["error_code"], "EDGE_ANCHOR_MISMATCH")

    def test_chamfer_distance_distance2_angle_and_equal_ambiguity(self) -> None:
        doc = self._fillet_chamfer_doc(d1=0.002, d2=0.004)
        insp = {
            "edges": [{"id": 9, "midpoint_mm": [0.0, 0.0, 10.0]}],
            "features": [
                {
                    "id": 31,
                    "name": "ch1",
                    "dimensions": [
                        {"id": 301, "symbol": "d10", "type": 9, "value": 2.0},
                        {"id": 302, "symbol": "d11", "type": 9, "value": 4.0},
                        {"id": 303, "symbol": "d12", "type": 21, "value": 30.0},
                    ],
                }
            ],
        }
        r_d1 = resolve_rebuilt_parameter_target(doc, "ch1_distance", insp)
        r_d2 = resolve_rebuilt_parameter_target(doc, "ch1_distance2", insp)
        r_ang = resolve_rebuilt_parameter_target(doc, "ch1_angle", insp)
        self.assertTrue(r_d1["ok"] and r_d2["ok"] and r_ang["ok"])
        self.assertEqual(r_d2["dimension_selector"]["id"], 302)
        self.assertEqual(r_ang["dimension_selector"]["id"], 303)
        with self.assertRaisesRegex(ValueError, "INVALID_ANGLE_VALUE"):
            build_dimension_edit_request(r_ang, 95.0)

        # Equal D1 == D2 ambiguity -> fail closed
        eq_doc = self._fillet_chamfer_doc(d1=0.003, d2=0.003)
        eq_insp = {
            "edges": [{"id": 9, "midpoint_mm": [0.0, 0.0, 10.0]}],
            "features": [
                {
                    "id": 31,
                    "name": "ch1",
                    "dimensions": [
                        {"id": 301, "symbol": "d10", "type": 9, "value": 3.0},
                        {"id": 302, "symbol": "d11", "type": 9, "value": 3.0},
                    ],
                }
            ],
        }
        res_eq = resolve_rebuilt_parameter_target(eq_doc, "ch1_distance", eq_insp)
        self.assertFalse(res_eq["native_write_allowed"])
        self.assertEqual(res_eq["error_code"], "AMBIGUOUS_DIMENSION_TARGET")


class TestPatternLinkageAndTopology(unittest.TestCase):
    def _linear_pattern_doc(self) -> dict:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                _rect_sketch("sk_base", 0.12, 0.05),
                {
                    "id": "ext_base",
                    "type": "extrude",
                    "sketch": "sk_base",
                    "depth": 0.01,
                    "operation": "boss",
                },
                {
                    "id": "sk_hole",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.01],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                        "normal": [0.0, 0.0, 1.0],
                    },
                    "profile": [
                        {"eid": "c1", "kind": "circle", "cx": 0.02, "cy": 0.025, "radius": 0.005}
                    ],
                },
                {
                    "id": "cut_hole",
                    "type": "extrude",
                    "sketch": "sk_hole",
                    "depth": 0.01,
                    "operation": "cut",
                },
                {
                    "id": "pat_lin",
                    "type": "linear_pattern",
                    "feature": "cut_hole",
                    "direction": "x",
                    "spacing": 0.025,
                    "count": 3,
                    "flip": False,
                },
            ],
        }
        return _wrap_graph_as_doc(graph)

    def _circular_pattern_doc(self, *, full_circle: bool) -> dict:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                _rect_sketch("sk_base", 0.1, 0.1),
                {
                    "id": "ext_base",
                    "type": "extrude",
                    "sketch": "sk_base",
                    "depth": 0.01,
                    "operation": "boss",
                },
                {
                    "id": "pat_cir",
                    "type": "circular_pattern",
                    "feature": "ext_base",
                    "axis": {"origin": [0.0, 0.0, 0.0], "dir": [0.0, 0.0, 1.0]},
                    "count": 4,
                    "angle_deg": 360.0 if full_circle else 180.0,
                    "full_circle": full_circle,
                },
            ],
        }
        return _wrap_graph_as_doc(graph)

    def test_linear_pattern_edit_and_compile_preflight(self) -> None:
        doc = self._linear_pattern_doc()
        e_cnt = apply_graph_parameter_edit(doc, "pat_lin_count", 4)
        self.assertTrue(e_cnt["ok"], e_cnt)
        self.assertTrue(e_cnt["native_write_allowed"])
        self.assertEqual(e_cnt["updated_graph"]["nodes"][4]["count"], 4)

        e_sp = apply_graph_parameter_edit(e_cnt["updated_doc"], "pat_lin_spacing", 20.0)
        self.assertTrue(e_sp["ok"], e_sp)
        self.assertAlmostEqual(e_sp["updated_graph"]["nodes"][4]["spacing"], 0.020)

        # Invalid counts rejected fail-closed
        for bad in (1, 0, -2, 2.5, True, 600):
            with self.subTest(bad_count=bad):
                r = apply_graph_parameter_edit(doc, "pat_lin_count", bad)
                self.assertFalse(r["native_write_allowed"])
                self.assertIn(r["error_code"], ("INVALID_PATTERN_COUNT", "INVALID_POSITIVE_VALUE"))

    def test_circular_pattern_full_circle_blocks_angle_edit(self) -> None:
        full_doc = self._circular_pattern_doc(full_circle=True)
        r_blk = apply_graph_parameter_edit(
            full_doc, "pat_cir_angle", 180.0, run_compile_preflight=False
        )
        self.assertFalse(r_blk["native_write_allowed"])
        self.assertEqual(r_blk["error_code"], "PARAM_NOT_DRIVABLE")

        part_doc = self._circular_pattern_doc(full_circle=False)
        r_ok = apply_graph_parameter_edit(
            part_doc, "pat_cir_angle", 120.0, run_compile_preflight=False
        )
        self.assertTrue(r_ok["ok"], r_ok)
        self.assertAlmostEqual(r_ok["updated_graph"]["nodes"][2]["angle_deg"], 120.0)
        r_bad = apply_graph_parameter_edit(
            part_doc, "pat_cir_angle", 400.0, run_compile_preflight=False
        )
        self.assertFalse(r_bad["native_write_allowed"])
        self.assertEqual(r_bad["error_code"], "INVALID_ANGLE_VALUE")

    def test_verify_pattern_edit_topology_pass_and_fail(self) -> None:
        before = {
            "bounding_box_mm": {"min": [0, 0, 0], "max": [120, 50, 10]},
            "surfaces": [
                {"surface_type": "PLANE"},
                {"surface_type": "CYLINDER"},
                {"surface_type": "CYLINDER"},
                {"surface_type": "CYLINDER"},
            ],
        }
        after = {
            "bounding_box_mm": {"min": [0, 0, 0], "max": [120, 50, 10]},
            "surfaces": [
                {"surface_type": "PLANE"},
                {"surface_type": "CYLINDER"},
                {"surface_type": "CYLINDER"},
                {"surface_type": "CYLINDER"},
                {"surface_type": "CYLINDER"},
            ],
        }
        ok = verify_pattern_edit_topology(
            before,
            after,
            semantic="linear_pattern_count",
            old_value=3,
            new_value=4,
            expected_bbox_span_delta_mm=[0, 0, 0],
            expected_cylinder_count_delta=1,
            expected_face_count_delta=1,
        )
        self.assertTrue(ok["ok"], ok)
        fail = verify_pattern_edit_topology(
            before,
            after,
            semantic="linear_pattern_count",
            old_value=3,
            new_value=4,
            expected_cylinder_count_delta=2,
        )
        self.assertFalse(fail["ok"])
        self.assertIn("cylinder_count_delta", fail["failed_checks"])


class TestSketchExplicitDimensionLinkage(unittest.TestCase):
    def _sketch_dim_doc(
        self,
        width_m: float = 0.06,
        height_m: float = 0.04,
        *,
        dims: list[dict] | None = None,
        oblique: bool = False,
    ) -> dict:
        if dims is None:
            dims = [
                {"type": "length", "value": width_m, "unit": "m", "refs": [{"eid": "l1"}]},
                {
                    "type": "distance",
                    "value": height_m,
                    "unit": "m",
                    "refs": [{"eid": "l1"}, {"eid": "l3"}],
                },
            ]
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                _rect_sketch("sk1", width_m, height_m, dimensions=dims, oblique=oblique),
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "depth": 0.015,
                    "operation": "boss",
                },
            ],
        }
        return _wrap_graph_as_doc(graph)

    def test_pointer_semantic_check_for_sketch_dims(self) -> None:
        doc = self._sketch_dim_doc()
        graph = doc["payload"]["documents"]["part_4b"]["ir"]["graph"]
        self.assertTrue(
            resolve_graph_parameter_pointer(
                graph,
                "/nodes/0/dimensions/0/value",
                expected_node_id="sk1",
                expected_semantic="sketch_length",
            )["ok"]
        )
        bad = resolve_graph_parameter_pointer(
            graph,
            "/nodes/0/dimensions/0/value",
            expected_node_id="sk1",
            expected_semantic="sketch_angle",
        )
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["code"], "POINTER_SEMANTIC_MISMATCH")

    def test_rect_length_and_distance_sync_and_recompile(self) -> None:
        doc = self._sketch_dim_doc(0.06, 0.04)
        e_len = apply_graph_parameter_edit(doc, "sk1_dim0_length", 80.0)
        self.assertTrue(e_len["ok"], e_len)
        sk_after = e_len["updated_graph"]["nodes"][0]
        self.assertAlmostEqual(sk_after["dimensions"][0]["value"], 0.08)
        self.assertAlmostEqual(sk_after["profile"][0]["x2"], 0.08)
        self.assertAlmostEqual(sk_after["profile"][1]["x1"], 0.08)

        e_dist = apply_graph_parameter_edit(e_len["updated_doc"], "sk1_dim1_distance", 50.0)
        self.assertTrue(e_dist["ok"], e_dist)
        sk_after2 = e_dist["updated_graph"]["nodes"][0]
        self.assertAlmostEqual(sk_after2["dimensions"][1]["value"], 0.05)
        self.assertAlmostEqual(sk_after2["profile"][2]["y1"], 0.05)
        self.assertAlmostEqual(sk_after2["profile"][2]["y2"], 0.05)

    def test_non_driving_unbound_conflict_and_oblique_fail_closed(self) -> None:
        # Non-driving
        d_nd = self._sketch_dim_doc(
            dims=[
                {
                    "type": "length",
                    "value": 0.06,
                    "unit": "m",
                    "driving": False,
                    "refs": [{"eid": "l1"}],
                }
            ]
        )
        r_nd = apply_graph_parameter_edit(d_nd, "sk1_dim0_length", 70.0)
        self.assertFalse(r_nd["native_write_allowed"])
        self.assertEqual(r_nd["error_code"], "PARAM_NOT_DRIVABLE")

        # Unbound eid
        d_ub = self._sketch_dim_doc(
            dims=[{"type": "length", "value": 0.06, "unit": "m", "refs": [{"eid": "missing"}]}]
        )
        r_ub = apply_graph_parameter_edit(d_ub, "sk1_dim0_length", 70.0)
        self.assertFalse(r_ub["native_write_allowed"])

        # Duplicate conflicting driving dims
        d_cf = self._sketch_dim_doc(
            dims=[
                {"type": "length", "value": 0.06, "unit": "m", "refs": [{"eid": "l1"}]},
                {"type": "length", "value": 0.06, "unit": "m", "refs": [{"eid": "l1"}]},
            ]
        )
        r_cf = apply_graph_parameter_edit(d_cf, "sk1_dim0_length", 70.0)
        self.assertFalse(r_cf["native_write_allowed"])

        # Oblique line geometry sync ambiguous
        d_ob = self._sketch_dim_doc(oblique=True)
        r_ob = apply_graph_parameter_edit(
            d_ob, "sk1_dim0_length", 70.0, run_compile_preflight=False
        )
        self.assertFalse(r_ob["native_write_allowed"])
        self.assertEqual(r_ob["error_code"], "SKETCH_GEOMETRY_SYNC_AMBIGUOUS")

        # Square 40x40 native dim ambiguity & stale revision
        sq = self._sketch_dim_doc(0.04, 0.04)
        insp_sq = {
            "model_id": "msq",
            "revision": 5,
            "features": [
                {
                    "id": 1,
                    "name": "sk1",
                    "dimensions": [
                        {"id": 11, "symbol": "d1", "type": 9, "value": 40.0},
                        {"id": 12, "symbol": "d2", "type": 9, "value": 40.0},
                    ],
                }
            ],
        }
        r_sq = resolve_rebuilt_parameter_target(
            sq, "sk1_dim0_length", insp_sq, expected_model_id="msq", expected_revision=5
        )
        self.assertFalse(r_sq["native_write_allowed"])
        self.assertEqual(r_sq["error_code"], "AMBIGUOUS_DIMENSION_TARGET")

        r_stale = resolve_rebuilt_parameter_target(
            sq, "sk1_dim0_length", insp_sq, expected_model_id="msq", expected_revision=4
        )
        self.assertFalse(r_stale["native_write_allowed"])
        self.assertEqual(r_stale["error_code"], "STALE_REVISION")


if __name__ == "__main__":
    unittest.main()
