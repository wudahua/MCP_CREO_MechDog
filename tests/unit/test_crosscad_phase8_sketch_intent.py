"""Phase 8 sketch design-intent export, consumption, rollback sandbox & verify_export tests."""

from __future__ import annotations

import copy
import unittest
from unittest import mock

import crosscad_ir

from creo_mechdog.crosscad.compiler import compile_sw_graph
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source
from creo_mechdog.crosscad.sketch_map import (
    PHASE8_ROLLBACK_TOL_MM,
    aggregate_design_intent_metrics,
)


def _link_arm_ir_graph() -> dict:
    """Standard Phase 8 contract example: double-hole link arm (8Bar_Elevator_joint_arm_big)."""
    return {
        "schema_version": "crosscad-ir/1.4",
        "profile_version": "1.4.0",
        "source_cad": "solidworks",
        "extrude_direction_basis": "sketch_frame",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_arm_outer",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "sketch_mode": "hybrid",
                "profile": [
                    {"eid": "c_left", "kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.012},
                    {"eid": "c_right", "kind": "circle", "cx": 0.12, "cy": 0.0, "diameter": 0.012},
                    {
                        "eid": "a_left",
                        "kind": "arc",
                        "cx": 0.0,
                        "cy": 0.0,
                        "x1": 0.0,
                        "y1": 0.015,
                        "x2": 0.0,
                        "y2": -0.015,
                        "dir": 1,
                    },
                    {
                        "eid": "a_right",
                        "kind": "arc",
                        "cx": 0.12,
                        "cy": 0.0,
                        "x1": 0.12,
                        "y1": -0.015,
                        "x2": 0.12,
                        "y2": 0.015,
                        "dir": 1,
                    },
                    {
                        "eid": "l_top",
                        "kind": "line",
                        "x1": 0.0,
                        "y1": 0.015,
                        "x2": 0.12,
                        "y2": 0.015,
                    },
                    {
                        "eid": "l_bot",
                        "kind": "line",
                        "x1": 0.12,
                        "y1": -0.015,
                        "x2": 0.0,
                        "y2": -0.015,
                    },
                    {
                        "eid": "axis_mid",
                        "kind": "line",
                        "x1": -0.02,
                        "y1": 0.0,
                        "x2": 0.14,
                        "y2": 0.0,
                        "construction": True,
                    },
                ],
                "constraints": [
                    {
                        "type": "symmetric",
                        "refs": [
                            {"eid": "l_top", "point": "mid"},
                            {"eid": "l_bot", "point": "mid"},
                            {"eid": "axis_mid"},
                        ],
                    },
                    {"type": "equal_radius", "refs": [{"eid": "a_left"}, {"eid": "a_right"}]},
                    {"type": "tangent", "refs": [{"eid": "l_top"}, {"eid": "a_left"}]},
                    {"type": "tangent", "refs": [{"eid": "l_top"}, {"eid": "a_right"}]},
                    {"type": "horizontal", "refs": [{"eid": "axis_mid"}]},
                    {
                        "type": "concentric",
                        "refs": [
                            {"eid": "c_left", "point": "center"},
                            {"eid": "a_left", "point": "center"},
                        ],
                    },
                    {
                        "type": "coincident",
                        "refs": [
                            {"eid": "c_left", "point": "center"},
                            {"eid": "@origin", "point": "center"},
                        ],
                    },
                    {
                        "type": "coincident",
                        "refs": [
                            {"eid": "l_top", "point": "start"},
                            {"eid": "a_left", "point": "start"},
                        ],
                    },
                    {
                        "type": "coincident",
                        "refs": [
                            {"eid": "l_top", "point": "end"},
                            {"eid": "a_right", "point": "end"},
                        ],
                    },
                ],
                "dimensions": [
                    {
                        "name": "D_hole_pitch",
                        "type": "horizontal_distance",
                        "value": 0.12,
                        "unit": "m",
                        "driving": True,
                        "refs": [
                            {"eid": "c_left", "point": "center"},
                            {"eid": "c_right", "point": "center"},
                        ],
                    },
                    {
                        "name": "D_pin_dia",
                        "type": "diameter",
                        "value": 0.012,
                        "unit": "m",
                        "driving": True,
                        "refs": [{"eid": "c_left"}],
                    },
                    {
                        "name": "D_outer_r",
                        "type": "radius",
                        "value": 0.015,
                        "unit": "m",
                        "driving": True,
                        "refs": [{"eid": "a_left"}],
                    },
                    {
                        "name": "D_left_tan",
                        "type": "horizontal_distance",
                        "value": 0.132,
                        "unit": "m",
                        "driving": True,
                        "refs": [
                            {"eid": "c_left", "point": "left_tangent"},
                            {"eid": "c_right", "point": "right_tangent"},
                        ],
                    },
                ],
                "intent_summary": {
                    "source_is_fully_defined": True,
                    "source_constraint_count": 9,
                    "source_dimension_count": 4,
                    "exported_constraint_count": 9,
                    "exported_dimension_count": 4,
                    "dropped_external_relations": 0,
                    "dropped_drift_constraints": 0,
                    "dropped_drift_dimensions": 0,
                    "dropped_unsupported_anchors": 0,
                },
            },
            {
                "id": "ext_arm",
                "type": "extrude",
                "sketch": "sk_arm_outer",
                "operation": "boss",
                "end": "blind",
                "depth": 0.01,
                "reversed": False,
            },
        ],
    }


def _raw_creo_sketch_source(
    *,
    extra_constraints: list[dict] | None = None,
    extra_secdims: list[dict] | None = None,
) -> dict:
    """Minimal raw export_ir_source payload with coord_sys, lines, constraints, and secdims."""
    constraints = [
        {
            "id": 100,
            "type_name": "SAME_POINT",
            "status_enabled": True,
            "entity_ids": [10, 1],
            "point_types": [2, 4],  # e1.start -> @origin.center
        },
        {
            "id": 101,
            "type_name": "HORIZONTAL_ENT",
            "status_enabled": True,
            "entity_ids": [10],
            "point_types": [1],
        },
        {
            "id": 102,
            "type_name": "VERTICAL_ENT",
            "status_enabled": True,
            "entity_ids": [11],
            "point_types": [1],
        },
    ]
    if extra_constraints:
        constraints.extend(extra_constraints)

    secdims = [
        {
            "id": 201,
            "type_name": "DIM_LINE",
            "is_angle": False,
            "value": 80.0,
            "entity_ids": [10],
            "point_types": [1],
            "location_2d_mm": [40.0, -10.0],
        },
        {
            "id": 202,
            "type_name": "DIM_LINE",
            "is_angle": False,
            "value": 50.0,
            "entity_ids": [11],
            "point_types": [1],
            "location_2d_mm": [90.0, 25.0],
        },
    ]
    if extra_secdims:
        secdims.extend(extra_secdims)

    return {
        "model_type": "part",
        "model_name": "phase8_plate",
        "baseline": {
            "volume_mm3": 40000.0,
            "surface_area_mm2": 10600.0,
            "center_of_volume_mm": [40.0, 25.0, 5.0],
            "bbox_mm": {"min_mm": [0.0, 0.0, 0.0], "max_mm": [80.0, 50.0, 10.0]},
        },
        "features": [
            {
                "feat_id": 49,
                "feat_name": "EXTRUDE_1",
                "feat_type_name": "PRO_FEAT_PROTRUSION",
                "extrude": {
                    "is_cut": False,
                    "is_surface": False,
                    "depth_to_type": 1 << 18,
                    "depth_to_value_mm": 10.0,
                    "depth_from_type": 1 << 12,
                    "depth_from_value_mm": 0.0,
                },
                "section": {
                    "is_fully_defined": True,
                    "frame": {
                        "origin_mm": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "entities": [
                        {"id": 1, "kind": "coord_sys"},
                        {
                            "id": 10,
                            "kind": "line",
                            "end1_2d_mm": [0.0, 0.0],
                            "end2_2d_mm": [80.0, 0.0],
                        },
                        {
                            "id": 11,
                            "kind": "line",
                            "end1_2d_mm": [80.0, 0.0],
                            "end2_2d_mm": [80.0, 50.0],
                        },
                        {
                            "id": 12,
                            "kind": "line",
                            "end1_2d_mm": [80.0, 50.0],
                            "end2_2d_mm": [0.0, 50.0],
                        },
                        {
                            "id": 13,
                            "kind": "line",
                            "end1_2d_mm": [0.0, 50.0],
                            "end2_2d_mm": [0.0, 0.0],
                        },
                    ],
                    "constraints": constraints,
                    "secdims": secdims,
                },
            }
        ],
    }


class Phase8SketchIntentTests(unittest.TestCase):
    def test_dependency_locked_to_v144(self) -> None:
        self.assertEqual(crosscad_ir.__version__, "1.4.6")

    def test_exporter_emits_hybrid_origin_intent_summary_and_full_verify_export(self) -> None:
        raw = _raw_creo_sketch_source()
        real_verify = crosscad_ir.verify_export
        captured_calls: list[dict] = []

        def _spy_verify(graph, **kwargs):
            captured_calls.append(kwargs)
            return real_verify(graph, **kwargs)

        with mock.patch("crosscad_ir.verify_export", side_effect=_spy_verify):
            exp = normalize_creo_ir_source(raw, schema_version="crosscad-ir/1.4")

        self.assertTrue(exp.ok, msg=exp.gaps)
        self.assertEqual(len(captured_calls), 1)
        call_kw = captured_calls[0]
        # Hard redline #3: full-featured verify_export call (never bare verify_export(graph))
        self.assertEqual(call_kw.get("profile"), "1.4")
        self.assertIsNotNone(call_kw.get("source_summary"))
        self.assertIs(call_kw.get("strict_intent"), True)
        self.assertIs(call_kw.get("strict_fields"), True)
        self.assertIsNotNone(exp.export_verification)
        self.assertTrue(exp.export_verification["ok"])

        sk = exp.graph["nodes"][0]
        self.assertEqual(sk["sketch_mode"], "hybrid")
        self.assertEqual([p["eid"] for p in sk["profile"]], ["e1", "e2", "e3", "e4"])
        # Verify @origin exported without conflicting entity_index2
        c0 = sk["constraints"][0]
        self.assertEqual(c0["type"], "coincident")
        self.assertEqual(
            c0["refs"], [{"eid": "e1", "point": "start"}, {"eid": "@origin", "point": "center"}]
        )
        self.assertEqual(c0["entity_index1"], 0)
        self.assertNotIn("entity_index2", c0)
        # Hard redline #2: no fabricated fix constraints
        self.assertFalse(any(c["type"] == "fix" for c in sk["constraints"]))

        summary = sk["intent_summary"]
        self.assertTrue(summary["source_is_fully_defined"])
        self.assertEqual(summary["source_constraint_count"], 3)
        self.assertEqual(summary["exported_constraint_count"], 3)
        self.assertEqual(summary["source_dimension_count"], 2)
        self.assertEqual(summary["exported_dimension_count"], 2)
        self.assertEqual(summary["dropped_external_relations"], 0)
        self.assertEqual(summary["dropped_unsupported_anchors"], 0)

    def test_exporter_never_approximates_unsupported_anchor_and_closes_accounting(self) -> None:
        # Hard redline #1: Virtual Sharp / unsupported point_type=99 must be dropped & accounted
        raw = _raw_creo_sketch_source(
            extra_constraints=[
                {
                    "id": 199,
                    "type_name": "SAME_POINT",
                    "status_enabled": True,
                    "entity_ids": [10, 11],
                    "point_types": [99, 2],  # 99 = unsupported anchor (e.g. virtual sharp)
                },
                {
                    "id": 198,
                    "type_name": "HORIZONTAL_ENT",
                    "status_enabled": True,
                    "entity_ids": [11],  # vertical line -> drifted > 1e-5 m
                    "point_types": [1],
                },
            ],
            extra_secdims=[
                {
                    "id": 299,
                    "type_name": "DIM_PNT_PNT",
                    "is_angle": False,
                    "value": 50.0,
                    "entity_ids": [10, 999],  # 999 = external projected reference
                    "point_types": [2, 2],
                }
            ],
        )
        exp = normalize_creo_ir_source(raw, schema_version="crosscad-ir/1.4")
        self.assertTrue(exp.ok, msg=exp.gaps)
        summary = exp.graph["nodes"][0]["intent_summary"]
        self.assertEqual(summary["source_constraint_count"], 5)
        self.assertEqual(summary["exported_constraint_count"], 3)
        self.assertEqual(summary["dropped_drift_constraints"], 1)
        self.assertEqual(summary["dropped_unsupported_anchors"], 1)
        # dropped_external_relations includes both unsupported anchor (1) + external dim ref (1) = 2
        self.assertEqual(summary["dropped_external_relations"], 2)
        self.assertEqual(summary["source_dimension_count"], 3)
        self.assertEqual(summary["exported_dimension_count"], 2)
        # Strict intent verification must pass with zero silent drops
        self.assertEqual(exp.export_verification["intent_audit"]["silent_drop_sketch_ids"], [])

    def test_consumer_lowers_link_arm_in_priority_order_with_rollback_sandbox(self) -> None:
        graph = _link_arm_ir_graph()
        vrep = crosscad_ir.verify_export(
            graph,
            profile="1.4",
            source_summary={
                "source_roots": ["arm"],
                "exported_roots": ["arm"],
                "accounted_gap_roots": [],
            },
            strict_intent=True,
        )
        self.assertTrue(vrep["ok"], msg=vrep["errors"])

        compiled = compile_sw_graph(graph, apply_sketch_intent=True)
        sk_op = next(op for op in compiled.raw_operations if op["op"] == "sketch")
        self.assertTrue(sk_op["intent_sandbox"])
        self.assertEqual(sk_op["intent_rollback_tol_mm"], PHASE8_ROLLBACK_TOL_MM)
        self.assertAlmostEqual(sk_op["intent_rollback_tol_mm"], 0.001, places=9)
        self.assertTrue(sk_op["disable_autodim"])
        self.assertEqual(sk_op["dimensioning"], "auto")

        # Priority order: coincident -> horizontal/vertical -> tangent -> concentric/equal_radius/symmetric
        ctypes = [c["type"] for c in sk_op["constraints"]]
        # Note: concentric lowers to center-to-center coincident at priority 4
        self.assertEqual(ctypes[:3], ["coincident", "coincident", "coincident"])
        self.assertEqual(ctypes[3], "horizontal")
        self.assertEqual(ctypes[4:6], ["tangent", "tangent"])
        self.assertIn("symmetric", ctypes[6:])
        self.assertIn("equal_radius", ctypes[6:])

        # @origin and *_tangent point roles preserved
        origin_refs = [
            r for c in sk_op["constraints"] for r in c["refs"] if r["entity"] == "@origin"
        ]
        self.assertEqual(len(origin_refs), 1)
        self.assertEqual(origin_refs[0]["point"], "center")

        dim_by_name = {d["name"]: d for d in sk_op["dimensions"]}
        self.assertAlmostEqual(dim_by_name["d_hole_pitch"]["value"], 120.0, places=6)
        self.assertEqual(dim_by_name["d_hole_pitch"]["type"], "horizontal")
        self.assertAlmostEqual(dim_by_name["d_pin_dia"]["value"], 12.0, places=6)
        self.assertAlmostEqual(dim_by_name["d_outer_r"]["value"], 15.0, places=6)
        self.assertEqual(dim_by_name["d_left_tan"]["refs"][0]["point"], "left_tangent")
        self.assertEqual(dim_by_name["d_left_tan"]["refs"][1]["point"], "right_tangent")

    def test_stripping_iron_law_and_apply_sketch_intent_false(self) -> None:
        graph = _link_arm_ir_graph()
        # Fast read-only playback switch preserves exchange package untouched
        compiled_fast = compile_sw_graph(graph, apply_sketch_intent=False)
        sk_fast = next(op for op in compiled_fast.raw_operations if op["op"] == "sketch")
        self.assertFalse(sk_fast.get("intent_sandbox", False))
        self.assertEqual(sk_fast.get("constraints", []), [])
        self.assertEqual(sk_fast.get("dimensions", []), [])
        self.assertIn("constraints", graph["nodes"][0])

        # Stripping iron law: removing eid/constraints/dimensions/intent_summary still compiles 100%
        stripped = copy.deepcopy(graph)
        sk = stripped["nodes"][0]
        sk.pop("constraints", None)
        sk.pop("dimensions", None)
        sk.pop("intent_summary", None)
        sk.pop("sketch_mode", None)
        for p in sk["profile"]:
            p.pop("eid", None)
        compiled_stripped = compile_sw_graph(stripped)
        self.assertGreaterEqual(len(compiled_stripped.operations), 2)

    def test_design_intent_metrics_aggregation_with_native_rollback_receipt(self) -> None:
        graph = _link_arm_ir_graph()
        fake_job_result = {
            "status": "succeeded",
            "result": {
                "operations": [
                    {
                        "op": "sketch",
                        "label": "sk_arm_outer",
                        "design_intent_receipt": {
                            "sandbox_enabled": True,
                            "rollback_tol_mm": 0.001,
                            "fully_defined": True,
                            "constraints_exported": 9,
                            "constraints_retained": 8,
                            "constraints_rolled_back": 1,
                            "dimensions_exported": 4,
                            "dimensions_retained": 4,
                            "dimensions_rolled_back": 0,
                            "auxiliary_added": 0,
                        },
                    }
                ]
            },
        }
        metrics = aggregate_design_intent_metrics(graph, fake_job_result)
        self.assertEqual(metrics["sketches_total"], 1)
        self.assertEqual(metrics["fully_defined_sketches"], 1)
        self.assertEqual(metrics["constraints_source"], 9)
        self.assertEqual(metrics["constraints_exported"], 9)
        self.assertEqual(metrics["constraints_retained"], 8)
        self.assertEqual(metrics["constraints_rolled_back"], 1)
        self.assertEqual(metrics["dimensions_source"], 4)
        self.assertEqual(metrics["dimensions_exported"], 4)
        self.assertEqual(metrics["dimensions_retained"], 4)
        self.assertEqual(metrics["dimensions_rolled_back"], 0)
        self.assertEqual(metrics["dropped_external_relations"], 0)
        self.assertEqual(metrics["dropped_unsupported_anchors"], 0)
        self.assertEqual(metrics["auxiliary_added"], 0)


if __name__ == "__main__":
    unittest.main()
