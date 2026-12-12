"""Regression tests for FEAT-155 & BUG-277 (2026-12-12 frigate build feedback)."""

from __future__ import annotations

import asyncio
import math
import unittest
from unittest import mock

from creo_mechdog import compact_sections, f08_contract, model_queries, profile_diagnostics, schema
from creo_mechdog import server as mcp_server
from creo_mechdog.plan_mirror import adapt_symmetric_draft_extrudes
from creo_mechdog.schemas.recolor import RecolorPartOp
from creo_mechdog.schemas.sketch import SketchOp
from creo_mechdog.schemas.solid import BooleanOp
from creo_mechdog.server_parts import tools_server


class TestFeat155Bug277FrigateFixes(unittest.TestCase):
    def test_f08_scope_accepts_body_labels_and_rejects_bad_shapes(self) -> None:
        v_labels = f08_contract.validate_scope(
            {"op": "extrude", "mode": "cut", "scope": {"kind": "bodies", "body_labels": ["hull"]}}
        )
        self.assertTrue(v_labels["accepted"])
        self.assertEqual(v_labels["body_labels"], ["hull"])
        self.assertIsNone(v_labels["body_ids"])

        v_mixed = f08_contract.validate_scope(
            {
                "op": "extrude",
                "mode": "cut",
                "scope": {"kind": "bodies", "body_ids": [-5778], "body_labels": ["bulb"]},
            }
        )
        self.assertTrue(v_mixed["accepted"])
        self.assertEqual(v_mixed["body_ids"], [-5778])
        self.assertEqual(v_mixed["body_labels"], ["bulb"])

        v_dup = f08_contract.validate_scope(
            {
                "op": "extrude",
                "mode": "cut",
                "scope": {"kind": "bodies", "body_labels": ["bulb", "bulb"]},
            }
        )
        self.assertFalse(v_dup["accepted"])
        self.assertEqual(v_dup["code"], "F08_SCOPE_DUPLICATE_BODY_ID")

        v_empty = f08_contract.validate_scope(
            {"op": "extrude", "mode": "cut", "scope": {"kind": "bodies"}}
        )
        self.assertFalse(v_empty["accepted"])
        self.assertEqual(v_empty["code"], "F08_SCOPE_INVALID_SHAPE")

    def test_boolean_and_recolor_accept_body_labels(self) -> None:
        op = BooleanOp(
            op="boolean_bodies",
            label="merge_bulb",
            method="union",
            targets=[{"kind": "body", "label": "hull"}],
            tools=[{"kind": "body", "label": "bulb"}],
        )
        self.assertEqual(op.targets[0]["label"], "hull")
        self.assertEqual(op.tools[0]["label"], "bulb")

        with self.assertRaises(ValueError):
            BooleanOp(
                op="boolean_bodies",
                label="bad_dup",
                method="union",
                targets=[{"kind": "body", "label": "hull"}],
                tools=[{"kind": "body", "label": "hull"}],
            )

        recolor = RecolorPartOp(
            op="recolor_part",
            assignments=[{"target": {"kind": "body", "label": "hull"}, "rgb": [0.4, 0.45, 0.5]}],
        )
        self.assertEqual(recolor.assignments[0].target.label, "hull")

    def test_sketch_plane_normalizes_shorthand_datum_reference(self) -> None:
        op = SketchOp(
            op="sketch",
            label="sk_window",
            plane={"kind": "datum_feature", "label": "tilt_plane"},
            entities=[{"type": "rectangle", "name": "r1", "min": [0, 0], "max": [10, 10]}],
        )
        self.assertEqual(op.plane, {"reference": {"kind": "datum_feature", "label": "tilt_plane"}})

        op_surf = SketchOp(
            op="sketch",
            label="sk_face",
            plane={"kind": "surface", "id": 42},
            entities=[{"type": "rectangle", "name": "r1", "min": [0, 0], "max": [10, 10]}],
        )
        self.assertEqual(op_surf.plane, {"reference": {"kind": "surface", "id": 42}})

    def test_feature_extent_and_extremes_feature_owner(self) -> None:
        inspection = {
            "healthy": True,
            "has_solid": True,
            "model_type": "part",
            "length_unit": {"name": "mm", "scale_to_mm": 1.0},
            "features": [
                {
                    "id": 101,
                    "name": "HULL",
                    "label": "hull",
                    "type_name": "PRO_FEAT_PROTRUSION",
                    "geometry_items": [{"id": 10, "type": 5}],
                },
                {
                    "id": 205,
                    "name": "RAIL_ST",
                    "label": "rail_st",
                    "type_name": "PRO_FEAT_PROTRUSION",
                    "geometry_items": [{"id": 20, "type": 5}],
                },
            ],
            "surfaces": [
                {"id": 10, "bbox": [[0.0, -6900.0, -6600.0], [81500.0, 6900.0, 0.0]]},
                {"id": 20, "bbox": [[5000.0, 4855.0, 1000.0], [5050.0, 15855.25, 1050.0]]},
            ],
            "bounding_box_extremes": {
                "y": {
                    "min": {"value_mm": -6900.0, "point_mm": [0.0, -6900.0, 0.0], "surface_id": 10},
                    "max": {
                        "value_mm": 15855.25,
                        "point_mm": [5000.0, 15855.25, 1000.0],
                        "surface_id": 20,
                    },
                }
            },
        }
        summary = model_queries.inspection_summary(inspection)
        y_max = summary["bounding_box_extremes"]["y"]["max"]
        self.assertEqual(y_max["feature_id"], 205)
        self.assertEqual(y_max["feature_label"], "rail_st")

        model = {
            "model_id": "a" * 32,
            "model_name": "frigate",
            "model_type": "part",
            "status": "ready",
            "revision": 2,
            "inspection": inspection,
        }
        page = model_queries.inspect_page(
            model, detail="full", section="features", include_extent=True
        )
        feats = {f["id"]: f for f in page["data"]["features"]}
        self.assertEqual(feats[205]["extent_mm"]["max"], [5050.0, 15855.25, 1050.0])
        self.assertEqual(feats[205]["extent_mm"]["surface_count"], 1)

        with self.assertRaises(ValueError):
            model_queries.inspect_page(
                model, detail="full", section="surfaces", include_extent=True
            )

    def test_ellipse_closed_form_area_and_open_gap_hint(self) -> None:
        report = profile_diagnostics.analyze_profile(
            [
                {
                    "type": "ellipse",
                    "name": "e1",
                    "center": [0.0, 0.0],
                    "x_radius": 10.0,
                    "y_radius": 4.0,
                    "rotation_deg": 25.0,
                }
            ]
        )
        self.assertEqual(report["analysis"], "complete")
        self.assertEqual(report["area_status"], "complete")
        self.assertEqual(report["unsupported_entities"], [])
        self.assertAlmostEqual(report["material_area_mm2"], math.pi * 40.0, places=6)

        open_report = profile_diagnostics.analyze_profile(
            [
                {"type": "line", "name": "l1", "start": [0.0, 0.0], "end": [10.0, 0.0]},
                {"type": "line", "name": "l2", "start": [10.0, 0.0], "end": [10.0, 10.0]},
                {"type": "line", "name": "l3", "start": [10.0, 10.0], "end": [0.0, 10.0]},
                {"type": "line", "name": "l4", "start": [0.0, 10.0], "end": [0.0, 0.0005]},
            ]
        )
        open_items = open_report["categories"]["open"]["items"]
        self.assertEqual(len(open_items), 1)
        self.assertAlmostEqual(open_items[0]["min_open_gap_mm"], 0.0005, places=6)
        self.assertIn("snap_endpoints=true", open_items[0]["hint"])

    def test_cross_contour_intersection_warning(self) -> None:
        ops = schema.validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_overlap",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [0, 0], "max": [10, 10]},
                        {"type": "rectangle", "name": "r2", "min": [5, 5], "max": [15, 15]},
                    ],
                }
            ]
        )
        warnings = ops[0].get("sketch_warnings") or []
        codes = [w["code"] for w in warnings]
        self.assertIn("SKETCH_CONTOUR_INTERSECTION", codes)

    def test_symmetric_draft_expansion_map(self) -> None:
        expanded, adaptations = adapt_symmetric_draft_extrudes(
            [
                {"op": "sketch", "label": "sk1", "plane": "XY", "entities": []},
                {
                    "op": "extrude",
                    "label": "nose",
                    "sketch": "sk1",
                    "depth": 20.0,
                    "direction": "symmetric",
                    "draft_angle": 24.0,
                },
            ]
        )
        self.assertEqual(len(expanded), 3)
        self.assertEqual(len(adaptations), 1)
        self.assertEqual(adaptations[0]["input_index"], 1)
        self.assertEqual(adaptations[0]["expanded_indices"], [1, 2])
        self.assertEqual(adaptations[0]["expanded_labels"], ["nose", "nose_neg"])

    def test_compact_sections_failure_preset_and_extent_keys(self) -> None:
        self.assertEqual(compact_sections.resolve_sections(["failure"]), ["failure"])
        self.assertIn("feature_extent_mm", compact_sections.OPERATION_KEYS)
        self.assertIn("body_label", compact_sections.OPERATION_KEYS)
        summary = {
            "status": "failed",
            "result": {
                "success": False,
                "message": "sketch solve failed",
                "feature_errors": [{"feature_id": 9, "error": "regen failed"}],
                "preview": {"file": "p.jpg"},
                "operations": [
                    {"op": "sketch", "index": 0, "label": "ok_sk", "succeeded": True},
                    {
                        "op": "sketch",
                        "index": 1,
                        "label": "bad_sk",
                        "succeeded": False,
                        "solver": {"code": -1},
                        "message": "ProSectionSolve failed -1",
                    },
                ],
            },
        }
        projected = compact_sections.apply_sections(summary, ["failure"])
        self.assertIn("feature_errors", projected["result"])
        self.assertNotIn("preview", projected["result"])
        self.assertEqual(len(projected["result"]["operations"]), 1)
        self.assertEqual(projected["result"]["operations"][0]["label"], "bad_sk")
        self.assertEqual(projected["result"]["operations"][0]["solver"], {"code": -1})

    def test_server_info_emits_warning_when_source_changed(self) -> None:
        fake_mcp = mock.AsyncMock()
        fake_mcp.list_tools.return_value = []
        with (
            mock.patch.object(mcp_server, "mcp", fake_mcp),
            mock.patch.object(mcp_server, "_source_fingerprints", return_value={"a": "1"}),
            mock.patch.object(mcp_server, "_LOADED_FINGERPRINTS", {"a": "2"}),
            mock.patch.object(tools_server, "_read_source_version", return_value="0.69.0"),
        ):
            info = asyncio.run(tools_server.creo_server_info())
        self.assertTrue(info["source_changed_since_startup"])
        self.assertIn("warnings", info)
        self.assertEqual(info["warnings"][0]["code"], "SERVICE_SOURCE_CHANGED_SINCE_STARTUP")

    def test_job_compact_and_inline_wait_preserve_expansion_map_and_warnings(self) -> None:
        from creo_mechdog import bridge, inline_wait
        from creo_mechdog.bridge_parts import job_compact

        manifest = {
            "job_id": "a" * 32,
            "status": "succeeded",
            "operations": [{"op": "sketch", "label": "sk1"}],
            "expansion_map": [
                {
                    "input_index": 1,
                    "source_extrude": "boss",
                    "expanded_indices": [1, 2],
                    "expanded_labels": ["boss", "boss_neg"],
                }
            ],
            "warnings": [{"code": "SKETCH_CONTOUR_INTERSECTION", "label": "sk1"}],
            "result": {"success": True},
        }
        compact = job_compact.compact_job(bridge.runtime(), manifest)
        self.assertEqual(compact.get("expansion_map"), manifest["expansion_map"])
        self.assertEqual(compact.get("warnings"), manifest["warnings"])

        merged = inline_wait._merge_terminal_receipt(
            {
                "job_id": "a" * 32,
                "expansion_map": manifest["expansion_map"],
                "warnings": manifest["warnings"],
            },
            {"job_id": "a" * 32, "status": "succeeded", "result": {"success": True}},
            elapsed_ms=120,
        )
        self.assertEqual(merged.get("expansion_map"), manifest["expansion_map"])
        self.assertEqual(merged.get("warnings"), manifest["warnings"])


if __name__ == "__main__":
    unittest.main()
