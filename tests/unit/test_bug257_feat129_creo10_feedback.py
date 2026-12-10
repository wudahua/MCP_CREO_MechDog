"""Regression unit tests for 2026-12-09 Creo 10 feedback fixes (BUG-257..259, FEAT-129)."""

from __future__ import annotations

import unittest

from creo_mechdog import (
    bridge,
    compact_sections,
    cut_geometry_context,
    feature_state,
    schema,
    server,  # noqa: F401 - initialize facade before importing server_parts
    update_check,
)
from creo_mechdog.server_parts import tools_inspection, tools_model, tools_sketch_solid


class CutGeometryContextSuggestionTests(unittest.TestCase):
    def _base_block(self, **overrides):
        block = {
            "status": "no_material_removed",
            "operation": "extrude",
            "mode": "cut",
            "direction": "symmetric",
            "direction_sign": 1,
            "sketch_frame": {
                "available": True,
                "source": "sketch_alias",
                "origin_mm": [-70.0, 0.0, 0.0],
                "normal": [1.0, 0.0, 0.0],
                "u_axis": [0.0, 1.0, 0.0],
                "v_axis": [0.0, 0.0, 1.0],
                "surface_id": 1600,
                "section_normal_sign": 1,
            },
            "depth_interval_mm": {
                "available": True,
                "source": "feature_tree_and_sketch_alias",
                "axis": [1.0, 0.0, 0.0],
                "origin_mm": [-70.0, 0.0, 0.0],
                "start_offset_mm": -52.22,
                "end_offset_mm": 52.22,
                "start_point_mm": [-122.22, 0.0, 0.0],
                "end_point_mm": [-17.78, 0.0, 0.0],
                "effective_depth_type": "symmetric",
                "effective_depth_mm": 104.44,
                "direction_sign": 1,
            },
            "volume_mm3": {
                "before": 5114596.95,
                "after": 5114596.95,
                "removed": 0.0,
                "zero_material_threshold": 5.1e-6,
            },
        }
        block.update(overrides)
        return block

    def test_symmetric_direction_does_not_emit_contradictory_suggestion(self):
        entry = cut_geometry_context.normalize_cut_geometry_context(self._base_block())
        suggestions = entry["suggestions"]
        self.assertFalse(any("not positive or negative" in s for s in suggestions), suggestions)
        self.assertFalse(any('depth_type="symmetric"' in s for s in suggestions), suggestions)
        self.assertTrue(
            any('direction="symmetric" already sweeps both sides' in s for s in suggestions),
            suggestions,
        )

    def test_feature_regeneration_failed_is_surfaced(self):
        entry = cut_geometry_context.normalize_cut_geometry_context(
            self._base_block(feature_regeneration_failed=True, created_feature_status=6)
        )
        self.assertTrue(entry.get("feature_regeneration_failed"))
        self.assertEqual(entry.get("created_feature_status"), 6)
        self.assertTrue(
            any("did not regenerate cleanly (ProFeatStatus=6)" in s for s in entry["suggestions"]),
            entry["suggestions"],
        )


class ProbePointsSchemaTests(unittest.TestCase):
    def test_probe_points_valid_with_and_without_direction(self):
        ops = schema.validate_operations(
            [
                {
                    "op": "probe_points",
                    "points": [[0, 0, 0], [-70.0, 2.0, 90.0]],
                    "direction": [1.0, 0.0, 0.0],
                }
            ]
        )
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["op"], "probe_points")
        self.assertEqual(ops[0]["direction"], [1.0, 0.0, 0.0])

        ops2 = schema.validate_operations([{"op": "probe_points", "points": [[1, 2, 3]]}])
        self.assertIsNone(ops2[0].get("direction"))

    def test_probe_points_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            schema.validate_operations([{"op": "probe_points", "points": []}])
        with self.assertRaises(ValueError):
            schema.validate_operations(
                [{"op": "probe_points", "points": [[0, 0, 0]], "direction": [0, 0, 0]}]
            )
        with self.assertRaises(ValueError):
            schema.validate_operations([{"op": "probe_points", "points": [[True, 0, 0]]}])


class SamePlanFeatureStateTests(unittest.TestCase):
    def _managed_model(self):
        return {
            "model_type": "part",
            "inspection": {"features": [{"id": 1, "name": "RIGHT", "status": 0}]},
            "aliases": {},
        }

    def test_allows_deleting_same_plan_feature(self):
        ops = [
            {"op": "sketch", "label": "sk_probe", "plane": "XY", "entities": []},
            {"op": "extrude", "label": "probe_cut", "sketch": "sk_probe", "depth": 10.0},
            {"op": "feature_state", "action": "delete", "targets": ["probe_cut"]},
        ]
        feature_state.validate_plan(self._managed_model(), ops)
        # Also allowed on a brand-new model when all targets come from earlier ops in the same plan
        feature_state.validate_plan(None, ops)

    def test_rejects_double_delete_and_un_suppressed_resume_in_same_plan(self):
        ops_double = [
            {"op": "extrude", "label": "probe_cut", "sketch": "sk", "depth": 10.0},
            {"op": "feature_state", "action": "delete", "targets": ["probe_cut"]},
            {"op": "feature_state", "action": "delete", "targets": ["probe_cut"]},
        ]
        with self.assertRaisesRegex(ValueError, "already deleted"):
            feature_state.validate_plan(self._managed_model(), ops_double)

        ops_resume = [
            {"op": "extrude", "label": "probe_cut", "sketch": "sk", "depth": 10.0},
            {"op": "feature_state", "action": "resume", "targets": ["probe_cut"]},
        ]
        with self.assertRaisesRegex(ValueError, "not suppressed"):
            feature_state.validate_plan(self._managed_model(), ops_resume)

    def test_allows_suppress_then_resume_in_same_plan(self):
        ops = [
            {"op": "extrude", "label": "probe_cut", "sketch": "sk", "depth": 10.0},
            {"op": "feature_state", "action": "suppress", "targets": ["probe_cut"]},
            {"op": "feature_state", "action": "resume", "targets": ["probe_cut"]},
        ]
        feature_state.validate_plan(self._managed_model(), ops)


class CompactPollAndUpdateCheckTests(unittest.TestCase):
    def test_poll_view_deduplicates_identical_inspection_and_summary(self):
        manifest = {
            "job_id": "j1",
            "status": "succeeded",
            "result": {
                "success": True,
                "inspection_summary": {
                    "inspection_available": True,
                    "healthy": True,
                    "has_solid": True,
                    "volume_mm3": 100.0,
                    "counts": {"features": 2, "surfaces": 6, "edges": 12, "bodies": 1},
                },
                "operations": [],
            },
        }
        polled = bridge.poll_job(manifest)
        self.assertIn("inspection_summary", polled["result"])
        self.assertNotIn("inspection", polled["result"])

    def test_compact_sections_guides_operations_result_to_operations(self):
        with self.assertRaisesRegex(ValueError, 'sections=\\["operations"\\]'):
            compact_sections.resolve_sections(["operations_result"])

    def test_update_check_local_ahead_message_names_both_versions(self):
        releases = [
            {
                "tag_name": "v0.61.5",
                "draft": False,
                "prerelease": False,
                "published_at": "2026-12-08T00:00:00+00:00",
                "html_url": "https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.5",
                "assets": [],
            }
        ]
        res = update_check.select_release(releases, "0.61.6")
        self.assertEqual(res["status"], "up_to_date")
        self.assertIn("0.61.6", res["message"])
        self.assertIn("0.61.5", res["message"])
        self.assertIn("无需降级", res["message"])


class ToolDocstringAlignmentTests(unittest.TestCase):
    def test_docstrings_cover_round_mirror_loft_and_bbox(self):
        self.assertIn("semicircular arcs", tools_sketch_solid.creo_round.__doc__ or "")
        self.assertIn("automatically expanded", tools_model.creo_execute_plan.__doc__ or "")
        from creo_mechdog import recipe_loader

        self.assertIn(
            "tangent",
            (tools_model.creo_new_loft_part.__doc__ or "")
            + "\n"
            + recipe_loader.get_recipe("solid_blend_and_seeds")["content_markdown"],
        )
        self.assertIn("native_outline_mm", tools_inspection.creo_inspect_model.__doc__ or "")
        self.assertIn(
            "ProSolidRayIntersectionCompute", tools_inspection.creo_probe_points.__doc__ or ""
        )


if __name__ == "__main__":
    unittest.main()
