"""Regression tests for BUG-272, FEAT-144, FEAT-145 (2026-12-11 wheel/tire feedback)."""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from creo_mechdog import model_queries, schema, server, submission_receipts
from creo_mechdog.server_parts import tools_feature


class Feedback20261211FixesTest(unittest.TestCase):
    def test_revolve_thin_side_validation(self) -> None:
        ops = schema.validate_operations(
            [
                {
                    "op": "revolve",
                    "label": "rev_one",
                    "sketch": "sk1",
                    "angle": 360.0,
                    "thin": 3.0,
                    "thin_side": "side_one",
                }
            ]
        )
        self.assertEqual(ops[0]["thin_side"], "side_one")
        with self.assertRaisesRegex(ValueError, "thin_side requires thin thickness"):
            schema.validate_operations(
                [
                    {
                        "op": "revolve",
                        "label": "rev_bad",
                        "sketch": "sk1",
                        "angle": 360.0,
                        "thin_side": "side_two",
                    }
                ]
            )

    def test_creo_delete_feature_wraps_feature_state(self) -> None:
        self.assertIn("creo_delete_feature", [fn.__name__ for fn, _ in server._TOOL_REGISTRY])
        mock_invoke = AsyncMock(return_value={"job_id": "j1", "status": "queued"})
        with patch.object(tools_feature._facade, "invoke", mock_invoke):
            res = asyncio.run(
                tools_feature.creo_delete_feature(
                    model_id="m1",
                    expected_revision=3,
                    targets="obod_rim",
                )
            )
        self.assertEqual(res["job_id"], "j1")
        args = mock_invoke.await_args.args
        self.assertEqual(
            args[1],
            [
                {
                    "op": "feature_state",
                    "action": "delete",
                    "targets": ["obod_rim"],
                    "include_dependencies": True,
                }
            ],
        )

    def test_inline_plan_sketch_microgap_matches_standalone(self) -> None:
        eps = 1.75e-7
        entities = [
            {"type": "line", "name": "l1", "start": [10.0, 0.0], "end": [20.0 + eps, 0.0]},
            {"type": "line", "name": "l2", "start": [20.0, 0.0], "end": [20.0, 10.0]},
            {"type": "line", "name": "l3", "start": [20.0, 10.0], "end": [10.0, 10.0]},
            {"type": "line", "name": "l4", "start": [10.0, 10.0], "end": [10.0, 0.0]},
        ]
        # Default microgap snap allows inline sketch + revolve without explicit snap_endpoints
        ops = schema.validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_micro",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": entities,
                },
                {
                    "op": "revolve",
                    "label": "rev_micro",
                    "sketch": "sk_micro",
                    "angle": 360.0,
                    "axis": {
                        "kind": "sketch_points",
                        "start_mm": [0.0, 0.0],
                        "end_mm": [0.0, 10.0],
                    },
                },
            ]
        )
        self.assertEqual(len(ops), 2)

        # Explicit opt-out (max_endpoint_move_mm=0) still rejects and mentions snap_endpoints=true
        with self.assertRaisesRegex(ValueError, "snap_endpoints=true"):
            schema.validate_operations(
                [
                    {
                        "op": "sketch",
                        "label": "sk_optout",
                        "plane": "XY",
                        "dimensioning": "coordinates",
                        "max_endpoint_move_mm": 1e-9,
                        "entities": entities,
                    },
                    {
                        "op": "revolve",
                        "label": "rev_optout",
                        "sketch": "sk_optout",
                        "angle": 360.0,
                        "axis": {
                            "kind": "sketch_points",
                            "start_mm": [0.0, 0.0],
                            "end_mm": [0.0, 10.0],
                        },
                    },
                ]
            )

    def test_datum_axis_normalizes_datum_plane_label_ref(self) -> None:
        ops = schema.validate_operations(
            [
                {
                    "op": "datum_axis",
                    "label": "ax_y",
                    "references": [
                        {"kind": "datum_plane", "label": "FRONT"},
                        {"kind": "datum_plane", "label": "RIGHT"},
                    ],
                }
            ]
        )
        self.assertEqual(
            ops[0]["references"],
            [
                {"kind": "datum_feature", "label": "FRONT"},
                {"kind": "datum_feature", "label": "RIGHT"},
            ],
        )

    def test_shell_remove_surfaces_cylinder_selector_validation(self) -> None:
        ops = schema.validate_operations(
            [
                {
                    "op": "shell",
                    "label": "sh1",
                    "thickness": 2.0,
                    "remove_surfaces": [
                        {"kind": "cylinder", "radius_mm": 113.85, "axis": [0.0, 1.0, 0.0]}
                    ],
                }
            ]
        )
        self.assertEqual(ops[0]["remove_surfaces"][0]["kind"], "cylinder")

        with self.assertRaisesRegex(ValueError, "only supported in shell.remove_surfaces"):
            schema.validate_operations(
                [
                    {
                        "op": "datum_axis",
                        "label": "ax_bad",
                        "references": [{"kind": "cylinder", "radius_mm": 10.0}],
                    }
                ]
            )

    def test_inspect_page_surface_filter_and_primary_envelope(self) -> None:
        model = {
            "model_id": "a" * 32,
            "model_name": "wheel",
            "model_type": "part",
            "status": "ready",
            "revision": 1,
            "inspection": {
                "healthy": True,
                "has_solid": True,
                "volume_mm3": 1000.0,
                "total_surface_area_mm2": 600.0,
                "bounding_box_mm": {"min": [-50, -50, 0], "max": [50, 50, 10]},
                "native_outline_mm": {"min": [-50.1, -50.1, 0], "max": [50.1, 50.1, 10]},
                "surfaces": [
                    {"id": 10, "type": 34, "body_id": 1, "normal": [0, 0, 1], "origin": [0, 0, 0]},
                    {
                        "id": 130,
                        "type": 36,
                        "body_id": 1,
                        "radius": 113.85,
                        "axis": [0, 1, 0],
                        "origin": [0, 0, 0],
                    },
                    {
                        "id": 204,
                        "type": 36,
                        "body_id": 1,
                        "radius": 113.8499,
                        "axis": [0, -1, 0],
                        "origin": [0, 0, 0],
                    },
                    {
                        "id": 205,
                        "type": 36,
                        "body_id": 1,
                        "radius": 88.65,
                        "axis": [0, 1, 0],
                        "origin": [0, 0, 0],
                    },
                ],
            },
        }
        compact = model_queries.inspect_page(model, detail="compact")
        self.assertEqual(compact["inspection"]["primary_envelope_key"], "native_outline_mm")

        page = model_queries.inspect_page(
            model,
            detail="full",
            section="surfaces",
            surface_filter={"type": "cylinder", "radius_mm": 113.85, "axis": [0, 1, 0]},
        )
        self.assertEqual([s["id"] for s in page["data"]["surfaces"]], [130, 204])
        self.assertEqual(page["surface_filter"]["matched_total"], 2)

        with self.assertRaisesRegex(ValueError, "section=surfaces"):
            model_queries.inspect_page(
                model, detail="full", section="edges", surface_filter={"type": "cylinder"}
            )

    def test_compact_submission_receipt_includes_operations_summary(self) -> None:
        receipt = {
            "job_id": "j123",
            "status": "queued",
            "operations_received": 2,
            "operations_accepted": 2,
            "operations": [
                {
                    "op": "sketch",
                    "label": "sk1",
                    "dimensioning": "coordinates",
                    "snap_endpoint_receipt": {"applied_by": "python_default_microgap"},
                    "entities": [{"type": "line", "start": [0, 0], "end": [1, 0]}],
                },
                {
                    "op": "revolve",
                    "label": "rev1",
                    "thin": 3.0,
                    "thin_side": "side_one",
                    "axis": {"kind": "sketch_points", "start_mm": [0, 0], "end_mm": [0, 10]},
                },
            ],
        }
        compact = submission_receipts.project_receipt(receipt, "compact")
        self.assertNotIn("operations", compact)
        self.assertEqual(len(compact["operations_summary"]), 2)
        self.assertEqual(
            compact["operations_summary"][0]["snap_applied_by"], "python_default_microgap"
        )
        self.assertEqual(compact["operations_summary"][1]["thin_side"], "side_one")
        self.assertEqual(compact["operations_summary"][1]["axis_kind"], "sketch_points")

    def test_appearance_header_uses_inline_not_static_for_cross_tu_globals(self) -> None:
        import re
        from pathlib import Path

        header = (Path(__file__).resolve().parents[2] / "native" / "appearance.h").read_text(
            encoding="utf-8"
        )
        for decl in (
            "inline RecolorState g_recolor;",
            "inline J g_recolor_admission = J::object();",
            "inline J g_recolor_admission_components = J::array();",
            "inline std::string g_recolor_baseline_source;",
            "inline bool g_recolor_readonly = false;",
        ):
            self.assertIn(decl, header)
        self.assertIsNone(re.search(r"^\s*static\s+[^(\n]*\bg_recolor\w*\b", header, re.MULTILINE))

    def test_compact_operations_section_preserves_pattern_revolve_shell_keys(self) -> None:
        from creo_mechdog import compact_sections
        from creo_mechdog.results import limits

        required = (
            "thin_side",
            "sketch_points_axis_drift_mm",
            "instance_count",
            "angles_deg",
            "axis_origin_mm",
            "axis_direction",
            "leader_has_cut",
            "unexpected_volume_sign",
            "resolved_remove_surface_ids",
        )
        for key in required:
            self.assertIn(key, limits.OUTCOME_OPERATION_KEYS)
            self.assertIn(key, compact_sections.OPERATION_KEYS)


if __name__ == "__main__":
    unittest.main()
