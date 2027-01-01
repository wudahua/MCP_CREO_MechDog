"""Offline unit tests for v0.120.1 (BUG-371 / Q-04 & BUG-372 / Q-05)."""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from creo_mechdog import recipe_loader, server
from creo_mechdog import update_check as updates

ROOT = Path(__file__).resolve().parents[2]


def _make_skeleton_ir(node_count: int = 552) -> dict:
    """Build a synthetic non-executable feature-skeleton IR matching PS5 shape."""
    categories = (
        "trim_surface",
        "knit_surface",
        "surface_extrude",
        "surface_extend",
        "fillet",
        "surface_boundary",
    )
    nodes = [
        {
            "id": f"n{i}",
            "ir_category": categories[i % len(categories)],
            "params": {"sample": i} if i % 25 != 0 else {},
            "source_feature": f"Feat_{i}",
            "source_type": "SWFeature",
        }
        for i in range(node_count)
    ]
    return {
        "schema_version": "0.8.0-mechdog-draft",
        "sketch_count": 358,
        "geometric_features_total": node_count,
        "nodes": nodes,
    }


def _make_multi_gap_ir(gap_count: int = 40) -> dict:
    """Build a valid-profile IR producing >20 GAPs (CROSSCAD_GAP_REJECTED)."""
    nodes = [
        {
            "id": f"hem_{i}",
            "type": "hem",
            "edges": [{"near": [0.01 * (i + 1), 0.0, 0.0], "kind": "line"}],
        }
        for i in range(gap_count)
    ]
    return {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "nodes": nodes,
    }


class IrCompactRejectionTests(unittest.TestCase):
    def test_skeleton_553_errors_compact_and_summary_bounded_under_8kb(self) -> None:
        skeleton = _make_skeleton_ir(552)
        for detail, dry_run in (("compact", True), ("summary", True), ("compact", False)):
            with self.subTest(detail=detail, dry_run=dry_run):
                result = asyncio.run(
                    server.creo_execute_ir(ir=skeleton, dry_run=dry_run, response_detail=detail)
                )
                self.assertTrue(result.is_error)
                payload = result.structured_content
                self.assertIsInstance(payload, dict)
                text_bytes = len(result.content[0].text.encode("utf-8"))
                struct_bytes = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                self.assertLess(text_bytes, 8192, f"{detail} text payload too big: {text_bytes} B")
                self.assertLess(
                    struct_bytes, 8192, f"{detail} structured payload too big: {struct_bytes} B"
                )
                self.assertEqual(payload["status"], "rejected")
                self.assertEqual(payload["error_code"], "CROSSCAD_PROFILE_INVALID")
                self.assertFalse(payload["native_called"])
                self.assertEqual(payload["response_detail"], detail)
                self.assertEqual(
                    payload["error_summary"],
                    {"INVALID_UNITS": 1, "UNKNOWN_NODE_TYPE": 552},
                )
                self.assertEqual(payload["total_error_count"], 553)
                self.assertLessEqual(len(payload["errors"]), 20)
                self.assertEqual(payload["truncated_error_count"], 553 - len(payload["errors"]))
                self.assertTrue(payload["compatibility_truncated"])
                self.assertEqual(payload["total_compatibility_count"], 552)
                self.assertNotIn("compatibility", payload)
                self.assertTrue(payload["suspected_skeleton_ir"])
                self.assertIn("skeleton", payload["hint"].lower())
                self.assertIn("crosscad-ir/1.0", payload["hint"])
                self.assertIn("crosscad-ir/1.1", payload["hint"])

    def test_skeleton_full_mode_preserves_complete_details(self) -> None:
        skeleton = _make_skeleton_ir(552)
        result = asyncio.run(
            server.creo_execute_ir(ir=skeleton, dry_run=True, response_detail="full")
        )
        self.assertTrue(result.is_error)
        payload = result.structured_content
        self.assertEqual(payload["error_code"], "CROSSCAD_PROFILE_INVALID")
        self.assertEqual(len(payload["errors"]), 553)
        self.assertEqual(len(payload["compatibility"]), 552)
        self.assertTrue(payload["suspected_skeleton_ir"])
        self.assertIn("hint", payload)
        self.assertNotIn("truncated_error_count", payload)

    def test_multi_gap_compact_aggregates_without_skeleton_flag(self) -> None:
        gap_ir = _make_multi_gap_ir(40)
        result = asyncio.run(
            server.creo_execute_ir(ir=gap_ir, dry_run=True, response_detail="compact")
        )
        self.assertTrue(result.is_error)
        payload = result.structured_content
        self.assertEqual(payload["error_code"], "CROSSCAD_GAP_REJECTED")
        self.assertFalse(payload["native_called"])
        self.assertNotIn("suspected_skeleton_ir", payload)
        self.assertEqual(payload["total_gap_count"], 40)
        self.assertLessEqual(len(payload["gaps"]), 20)
        self.assertEqual(payload["truncated_gap_count"], 40 - len(payload["gaps"]))
        self.assertTrue(payload["gap_summary"])
        self.assertLess(len(result.content[0].text.encode("utf-8")), 8192)

    def test_normal_invalid_ir_does_not_flag_skeleton(self) -> None:
        normal_bad = {
            "schema_version": "crosscad-ir/1.0",
            "nodes": [{"id": "b1", "type": "box", "width": 0.01, "depth": 0.01, "height": 0.01}],
        }
        result = asyncio.run(
            server.creo_execute_ir(ir=normal_bad, dry_run=True, response_detail="compact")
        )
        self.assertTrue(result.is_error)
        payload = result.structured_content
        self.assertEqual(payload["error_code"], "CROSSCAD_PROFILE_INVALID")
        self.assertNotIn("suspected_skeleton_ir", payload)
        self.assertEqual(payload["error_summary"], {"INVALID_UNITS": 1})
        self.assertEqual(payload["total_error_count"], 1)
        self.assertEqual(payload["truncated_error_count"], 0)


class UpdateCheckProfileGuidanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_message_compact_vs_full_profile(self) -> None:
        with patch.object(updates, "fetch_releases", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.side_effect = updates.UpdateFailure(
                "GitHub 更新检查失败：HTTP 403（可能限流）。"
            )
            with patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
                checker = updates.UpdateChecker("0.120.1")
                res_compact = await checker.check()
                self.assertEqual(res_compact["status"], "failed")
                self.assertIn("compact", res_compact["message"])
                self.assertIn("CREO_MCP_TOOL_PROFILE=full", res_compact["message"])
                self.assertIn("后台缓存自动刷新", res_compact["message"])
                self.assertNotIn(
                    "也可用 creo_check_update(force=true) 立即重试", res_compact["message"]
                )
                await checker.stop()

            with patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "full"}):
                checker_full = updates.UpdateChecker("0.120.1")
                res_full = await checker_full.check()
                self.assertEqual(res_full["status"], "failed")
                self.assertIn("也可用 creo_check_update(force=true) 立即重试", res_full["message"])
                self.assertNotIn("当前工具面为 compact", res_full["message"])
                await checker_full.stop()


class DocsAndRecipeSyncTests(unittest.TestCase):
    def test_recipe_index_ir_summary_is_current(self) -> None:
        listing = recipe_loader.list_recipes()
        by_topic = {item["topic"]: item for item in listing["recipes"]}
        summary = by_topic["ir_and_semantic_refs"]["summary"]
        # FEAT-261 (0.126.0) promoted constrained mirror_body into C1: 34/38 -> 35/38.
        self.assertIn("35/38", summary)
        self.assertIn("0.112.0", summary)
        self.assertNotIn("C1 18-Node", summary)
        self.assertNotIn("legacy creo-ir/1.0 (deprecated", summary)
        self.assertNotIn("deprecation warning retained per D19", summary)
        self.assertIn("creo_execute_plan", by_topic["surface_merge_solidify"]["summary"])

    def test_skills_and_capability_matrix_aligned_to_01201(self) -> None:
        skill = recipe_loader.get_recipe("skill:SKILL.md")["content_markdown"]
        interop = recipe_loader.get_recipe("skill:references/crosscad_interop.md")[
            "content_markdown"
        ]
        matrix = (ROOT / "docs" / "CAPABILITY_MATRIX.md").read_text(encoding="utf-8")
        self.assertIn("0.120.1", skill)
        self.assertIn("ir_skeleton.json", skill)
        self.assertIn("0.120.1", interop)
        self.assertIn("ir_skeleton.json", interop)
        self.assertIn("0.120.1", matrix)
        self.assertIn("[1 项](BACKLOG.md#mcp-协议ir-与工程治理)", matrix)


if __name__ == "__main__":
    unittest.main()
