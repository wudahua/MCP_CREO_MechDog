"""Regression tests for 2026-12-11 feedback batch (FEAT-141, FEAT-142, FEAT-143, BUG-271)."""

from __future__ import annotations

import unittest
from unittest import mock

from creo_mechdog import geometry_selectors, model_queries, schema, server
from creo_mechdog.results.limits import OUTCOME_OPERATION_KEYS
from creo_mechdog.server_parts import capabilities as server_capabilities
from creo_mechdog.server_parts import tools_model_io


class Feat141EdgeFilterAndSelectorGuidanceTests(unittest.TestCase):
    def test_merge_same_circle_accepted_and_validated(self) -> None:
        normalized = geometry_selectors.validate_edge_filter(
            {
                "kind": "edge_filter",
                "curve_type": "arc",
                "circle_radius_mm": 6.35,
                "merge_same_circle": True,
            }
        )
        self.assertIs(normalized["merge_same_circle"], True)
        self.assertEqual(normalized["curve_type"], "arc")

        normalized_false = geometry_selectors.validate_edge_filter(
            {
                "kind": "edge_filter",
                "curve_type": "circle",
                "merge_same_circle": False,
            }
        )
        self.assertIs(normalized_false["merge_same_circle"], False)

        with self.assertRaisesRegex(ValueError, "merge_same_circle must be a boolean"):
            geometry_selectors.validate_edge_filter(
                {
                    "kind": "edge_filter",
                    "curve_type": "arc",
                    "merge_same_circle": "yes",
                }
            )

    def test_u1_unknown_edge_filter_fields_include_rename_hints(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            geometry_selectors.validate_edge_filter(
                {
                    "kind": "edge_filter",
                    "edge_types": ["line"],
                    "min_length_mm": 10.0,
                    "max_length_mm": 20.0,
                }
            )
        msg = str(ctx.exception)
        self.assertIn("curve_type", msg)
        self.assertIn("length_range_mm", msg)
        self.assertIn("allowed fields:", msg)

    def test_u2_unwrapped_edge_filter_gives_exact_wrapper_guidance(self) -> None:
        with self.assertRaises(ValueError) as ctx1:
            geometry_selectors.validate_reference_list(
                [{"kind": "edge_filter", "curve_type": "arc"}], "round.references"
            )
        self.assertIn('{"edge": {"kind": "edge_filter", ...}}', str(ctx1.exception))

        with self.assertRaises(ValueError) as ctx2:
            geometry_selectors.validate_reference_list(
                [{"edge_filter": {"curve_type": "arc"}}], "round.references"
            )
        self.assertIn('{"edge": {"kind": "edge_filter", ...}}', str(ctx2.exception))

    def test_u7_circular_edge_kind_gives_selector_guidance(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            schema.validate_operations(
                [
                    {
                        "op": "round",
                        "label": "r_hole",
                        "size": 2.54,
                        "references": [{"edge": {"kind": "circular_edge", "radius_mm": 6.35}}],
                    }
                ]
            )
        msg = str(ctx.exception)
        self.assertIn("Unsupported model reference kind: circular_edge", msg)
        self.assertIn("geometry_selector", msg)
        self.assertIn("edge_filter", msg)


class Feat142RoundChamferDryRunTests(unittest.TestCase):
    def test_round_and_chamfer_dry_run_schema(self) -> None:
        ops = schema.validate_operations(
            [
                {
                    "op": "round",
                    "label": "r_preview",
                    "size": 2.0,
                    "references": [{"edge": {"kind": "edge_filter", "curve_type": "line"}}],
                    "dry_run": True,
                },
                {
                    "op": "chamfer",
                    "label": "c_preview",
                    "size": 1.0,
                    "references": [{"edge": {"kind": "edge", "id": 10}}],
                    "dry_run": True,
                },
            ]
        )
        self.assertIs(ops[0]["dry_run"], True)
        self.assertIs(ops[1]["dry_run"], True)

        with self.assertRaises(ValueError):
            schema.validate_operations(
                [
                    {
                        "op": "round",
                        "label": "r_bad",
                        "size": 2.0,
                        "references": [{"edge": {"kind": "edge", "id": 10}}],
                        "dry_run": "true",
                    }
                ]
            )

    def test_dry_run_keys_protected_in_outcome_keys(self) -> None:
        for key in (
            "dry_run",
            "resolved_count",
            "resolved_references",
            "duplicate_circle_pairs",
            "radius_feasibility_warnings",
        ):
            self.assertIn(key, OUTCOME_OPERATION_KEYS)


class Feat143PartBoundingBoxExtremesTests(unittest.TestCase):
    def test_part_inspection_summary_preserves_bounding_box_extremes(self) -> None:
        extremes = {
            "x": {
                "min": {
                    "value_mm": -23.22,
                    "point_mm": [-23.22, 0.0, 10.0],
                    "surface_id": 41,
                    "source": "solid_face_tessellation",
                },
                "max": {
                    "value_mm": 23.22,
                    "point_mm": [23.22, 0.0, -10.0],
                    "surface_id": 42,
                    "source": "solid_face_tessellation",
                },
            }
        }
        summary = model_queries.inspection_summary(
            {
                "model_type": "part",
                "has_solid": True,
                "healthy": True,
                "bounding_box_mm": {
                    "min": [-23.22, -8.3, -158.75],
                    "max": [23.22, 8.3, 158.75],
                    "size": [46.44, 16.6, 317.5],
                },
                "bounding_box_extremes": extremes,
                "surfaces": [],
                "edges": [],
                "features": [],
            }
        )
        self.assertEqual(summary.get("bounding_box_extremes"), extremes)


class Bug271CallbackReadinessAndDocsTests(unittest.TestCase):
    def test_capabilities_direct_blend_callback_exposes_loft_callable_now(self) -> None:
        with mock.patch.object(
            server_capabilities.bridge,
            "callback_admission_status",
            return_value={
                "readiness": "not_loaded",
                "reason": "recorded_application_not_active",
                "next_action": "start_or_register_application_manually",
            },
        ):
            payload = server._capabilities_payload([])
        dbc = payload["direct_blend_callback"]
        self.assertIs(dbc["loft_callable_now"], False)
        self.assertEqual(dbc["callback_free_alternative"], "creo_new_loft_part")
        self.assertEqual(dbc["autostart_config_key"], "allow_resident_callback_autostart")

        with mock.patch.object(
            server_capabilities.bridge,
            "callback_admission_status",
            return_value={
                "readiness": "ready",
                "reason": "verified",
            },
        ):
            payload_ready = server._capabilities_payload([])
        self.assertIs(payload_ready["direct_blend_callback"]["loft_callable_now"], True)

    def test_creo_regenerate_documents_assembly_snapshot_semantics(self) -> None:
        doc = tools_model_io.creo_regenerate.__doc__ or ""
        self.assertIn("snapshot", doc.lower())
        self.assertIn("creo_remove_component", doc)
        self.assertIn("creo_assemble_component", doc)


if __name__ == "__main__":
    unittest.main()
