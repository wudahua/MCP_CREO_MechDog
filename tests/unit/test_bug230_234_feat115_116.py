"""Regression tests for BUG-230..234 and FEAT-115..116 (0.54.2 drone feedback)."""

from __future__ import annotations

import asyncio
import unittest

from creo_mechdog import generic_bridge, rotation_admission, submission_receipts
from creo_mechdog.schema import (
    AssembleOp,
    AxisPatternOp,
    ComponentPlacementOp,
    RoundOp,
    validate_operations,
)
from creo_mechdog.server import mcp


class Bug230To234Feat115To116Tests(unittest.TestCase):
    def test_bug230_axis_pattern_regen_method_doc_warns_identical_overlap(self) -> None:
        field = AxisPatternOp.model_fields["regen_method"]
        desc = (field.description or "").lower()
        self.assertIn("general", desc)
        self.assertIn("identical", desc)
        self.assertIn("intersect", desc)

    def test_bug231_round_reference_mode_schema_and_tool(self) -> None:
        op = RoundOp.model_validate(
            {
                "op": "round",
                "label": "r1",
                "size": 2.0,
                "references": [{"edge": {"kind": "edge", "id": 1}}],
                "reference_mode": "sequential",
            }
        )
        self.assertEqual(op.reference_mode, "sequential")
        with self.assertRaises(Exception):
            RoundOp.model_validate(
                {
                    "op": "round",
                    "label": "r1",
                    "size": 2.0,
                    "references": [{"edge": {"kind": "edge", "id": 1}}],
                    "reference_mode": "invalid_mode",
                }
            )
        tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
        self.assertIn("reference_mode", tools["creo_round"].input_schema["properties"])

    def test_bug233_revolve_axis_missing_preflight_in_plan_and_alias(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk_no_cl",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l1", "start": [0, 0], "end": [10, 0]},
                    {"type": "line", "name": "l2", "start": [10, 0], "end": [10, 5]},
                    {"type": "line", "name": "l3", "start": [10, 5], "end": [0, 5]},
                    {"type": "line", "name": "l4", "start": [0, 5], "end": [0, 0]},
                ],
            },
            {"op": "revolve", "label": "rev1", "sketch": "sk_no_cl", "mode": "add", "angle": 360},
        ]
        with self.assertRaises(ValueError) as ctx:
            generic_bridge._check_revolve_axis_missing(ops, {})
        self.assertIn("REVOLVE_AXIS_MISSING", str(ctx.exception))
        self.assertIn("sk_no_cl", str(ctx.exception))

        # With explicit axis, preflight passes
        ops_explicit = [
            ops[0],
            {
                "op": "revolve",
                "label": "rev1",
                "sketch": "sk_no_cl",
                "mode": "add",
                "angle": 360,
                "axis": {"kind": "sketch_points", "points": [[0, 0], [10, 0]]},
            },
        ]
        generic_bridge._check_revolve_axis_missing(ops_explicit, {})

        # With centerline in sketch, preflight passes
        ops_with_cl = [
            {
                "op": "sketch",
                "label": "sk_cl",
                "plane": "XY",
                "entities": [
                    {"type": "centerline", "name": "cl", "start": [0, 0], "end": [10, 0]},
                    {"type": "line", "name": "l1", "start": [0, 0], "end": [10, 0]},
                ],
            },
            {"op": "revolve", "label": "rev1", "sketch": "sk_cl", "mode": "add", "angle": 360},
        ]
        generic_bridge._check_revolve_axis_missing(ops_with_cl, {})

        # Existing alias without centerline is caught
        aliases = {"old_sk": {"op": "sketch", "geometry": [{"type": "line", "name": "l1"}]}}
        with self.assertRaises(ValueError) as ctx2:
            generic_bridge._check_revolve_axis_missing(
                [{"op": "revolve", "label": "r2", "sketch": "old_sk", "mode": "add"}],
                aliases,
            )
        self.assertIn("REVOLVE_AXIS_MISSING", str(ctx2.exception))

    def test_bug234_compact_receipt_keeps_operations_received_and_accepted(self) -> None:
        receipt = {
            "job_id": "a" * 32,
            "kind": "generic",
            "model_id": "b" * 32,
            "status": "queued",
            "operations": [{"op": "sketch"}, {"op": "extrude"}, {"op": "round"}],
            "operations_received": 3,
            "operations_accepted": 3,
        }
        compact = submission_receipts.project_receipt(receipt, "compact")
        self.assertEqual(compact["operations_received"], 3)
        self.assertEqual(compact["operations_accepted"], 3)
        self.assertEqual(compact["operation_count"], 3)

        # execute_plan docstring mentions 200 limit and feature_state example
        tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
        desc = tools["creo_execute_plan"].description or ""
        self.assertIn("200", desc)
        self.assertIn("feature_state", desc)
        self.assertIn("linear_pattern", desc)

    def test_feat115_orthonormalize_rotation_matrix_opt_in_and_strict_default(self) -> None:
        # 6-decimal rounded rotation matrix (residual ~1e-5 > 1e-7, <= 1e-3)
        rounded = [
            [0.861633, 0.0, 0.507533],
            [0.0, 1.0, 0.0],
            [-0.507533, 0.0, 0.861633],
        ]
        raw_res = rotation_admission.orthogonality_residual(rounded)
        self.assertGreater(raw_res, 1e-7)
        self.assertLess(raw_res, 1e-3)

        # Default (as_given) MUST still reject
        with self.assertRaises(Exception):
            AssembleOp.model_validate(
                {
                    "op": "assemble_component",
                    "label": "c1",
                    "source_model_id": "a" * 32,
                    "rotation_matrix": rounded,
                }
            )

        # Explicit rotation_input="orthonormalize" succeeds and populates receipt
        op = AssembleOp.model_validate(
            {
                "op": "assemble_component",
                "label": "c1",
                "source_model_id": "a" * 32,
                "rotation_matrix": rounded,
                "rotation_input": "orthonormalize",
            }
        )
        self.assertIsNotNone(op.orthonormalized)
        self.assertTrue(op.orthonormalized["applied"])
        self.assertLess(op.orthonormalized["final_residual"], 1e-14)
        self.assertGreater(op.orthonormalized["original_residual"], 1e-7)
        self.assertLess(op.orthonormalized["max_angle_deg"], 0.01)

        # Re-validating dumped op (second pass in submit) preserves receipt
        dumped = validate_operations([op.model_dump(exclude_none=True)])
        self.assertEqual(len(dumped), 1)
        self.assertAlmostEqual(
            dumped[0]["orthonormalized"]["original_residual"],
            op.orthonormalized["original_residual"],
            places=12,
        )

        # ComponentPlacementOp supports rotation_input too
        cp = ComponentPlacementOp.model_validate(
            {
                "op": "component_placement",
                "component": "c1",
                "translation": [0, 0, 0],
                "rotation_matrix": rounded,
                "rotation_input": "orthonormalize",
            }
        )
        self.assertTrue(cp.orthonormalized["applied"])

        # Wildly non-orthogonal or left-handed matrix is STILL rejected even with orthonormalize
        bad_scale = [[1.05, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        with self.assertRaises(Exception):
            AssembleOp.model_validate(
                {
                    "op": "assemble_component",
                    "label": "c1",
                    "source_model_id": "a" * 32,
                    "rotation_matrix": bad_scale,
                    "rotation_input": "orthonormalize",
                }
            )
        left_handed = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, -1.0]]
        with self.assertRaises(Exception):
            AssembleOp.model_validate(
                {
                    "op": "assemble_component",
                    "label": "c1",
                    "source_model_id": "a" * 32,
                    "rotation_matrix": left_handed,
                    "rotation_input": "orthonormalize",
                }
            )

    def test_feat116_creo_linear_pattern_tool_exposed(self) -> None:
        tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
        self.assertIn("creo_linear_pattern", tools)
        props = tools["creo_linear_pattern"].input_schema["properties"]
        for key in (
            "model_id",
            "expected_revision",
            "label",
            "leader",
            "direction",
            "spacing",
            "count",
            "flip",
        ):
            self.assertIn(key, props)

    def test_bug235_arc_and_plane_field_suggestions(self) -> None:
        with self.assertRaises(Exception) as ctx1:
            validate_operations(
                [
                    {
                        "op": "sketch",
                        "label": "sk1",
                        "plane": "XY",
                        "entities": [
                            {
                                "type": "arc",
                                "name": "a1",
                                "center": [0, 0],
                                "radius": 10,
                                "start_deg": 0,
                                "end_deg": 180,
                                "direction": "ccw",
                            }
                        ],
                    }
                ]
            )
        msg1 = str(ctx1.exception)
        self.assertIn("start_angle", msg1)
        self.assertIn("end_angle", msg1)
        self.assertIn("dir", msg1)

        with self.assertRaises(Exception) as ctx2:
            validate_operations(
                [
                    {
                        "op": "sketch",
                        "label": "sk2",
                        "plane": {"axis": "y", "offset": 0},
                        "entities": [
                            {"type": "circle", "name": "c1", "center": [0, 0], "radius": 5}
                        ],
                    }
                ]
            )
        msg2 = str(ctx2.exception)
        self.assertIn("requires a {kind:...} support selection", msg2)
        self.assertIn('plane="XY"|"XZ"|"YZ"', msg2)

    def test_bug236_get_job_sections_recommends_inspection_summary(self) -> None:
        tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
        desc = tools["creo_get_job"].input_schema["properties"]["sections"]["description"]
        self.assertIn('sections=["inspection_summary"]', desc)


if __name__ == "__main__":
    unittest.main()
