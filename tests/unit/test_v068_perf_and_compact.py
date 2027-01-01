"""Unit tests for v0.68.0 performance & token optimizations:

- Phase 1: tiered verify_mode ('memory' | 'final_reload' | 'every_step_reload')
- Phase 2: RAII ScopedDisplayFreeze native header & wiring
- Phase 3: tool_profile ('compact' | 'full') & creo_capabilities(category=...)
- Phase 4: lazy-loaded surface recipes & mcp_gate token benchmark
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import config as md_config
from creo_mechdog import generic_bridge, recipe_loader, schema, server

REPO_ROOT = Path(__file__).resolve().parents[2]


class VerifyModeContractTests(unittest.TestCase):
    def test_normalize_verify_mode_valid_and_default(self):
        self.assertEqual(schema.normalize_verify_mode(None), "final_reload")
        self.assertEqual(schema.normalize_verify_mode("memory"), "memory")
        self.assertEqual(schema.normalize_verify_mode("final_reload"), "final_reload")
        self.assertEqual(schema.normalize_verify_mode("every_step_reload"), "every_step_reload")

    def test_normalize_verify_mode_rejects_invalid(self):
        with self.assertRaises(ValueError):
            schema.normalize_verify_mode("skip_all")
        with self.assertRaises(ValueError):
            schema.normalize_verify_mode(123)  # type: ignore[arg-type]

    def test_submit_rejects_invalid_verify_mode_before_job(self):
        with self.assertRaises(ValueError):
            generic_bridge.submit(
                [{"op": "sketch", "label": "sk1", "plane": "XY", "entities": []}],
                verify_mode="bogus_mode",
            )

    def test_execute_plan_and_ir_expose_verify_mode_param(self):
        with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
            tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
        for tool_name in (
            "creo_execute_plan",
            "creo_execute_ir",
            "creo_set_dimensions",
            "creo_set_sketch_dimensions",
        ):
            self.assertIn(tool_name, tools)
            props = tools[tool_name].input_schema.get("properties", {})
            self.assertIn("verify_mode", props, f"{tool_name} missing verify_mode")
            self.assertEqual(props["verify_mode"].get("default"), "final_reload")


class DisplayFreezeContractTests(unittest.TestCase):
    def test_display_freeze_header_and_wiring_present(self):
        header = (REPO_ROOT / "native" / "display_freeze.h").read_text(encoding="utf-8")
        self.assertIn("class ScopedDisplayFreeze", header)
        self.assertIn("PRO_FEAT_CR_DO_NOT_DISPLAY", header)
        self.assertIn("ProWindowRepaint", header)
        self.assertIn("ProTreetoolRefresh", header)

        generic_run = (REPO_ROOT / "native" / "generic_run.cpp").read_text(encoding="utf-8")
        self.assertIn("ScopedDisplayFreeze", generic_run)
        self.assertIn('request.value("verify_mode", "final_reload")', generic_run)
        self.assertIn('verify_mode == "every_step_reload"', generic_run)
        self.assertIn('verify_mode == "memory"', generic_run)


class ToolProfileCompactTests(unittest.TestCase):
    def test_bom_config_preserves_explicit_tool_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"tool_profile": "full"}), encoding="utf-8-sig")
            with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": ""}):
                self.assertEqual(
                    md_config.resolve_tool_profile(config_path=path),
                    ("full", "config:tool_profile"),
                )

    def test_resolve_tool_profile_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            cfg_file.write_text(json.dumps({"tool_profile": "full"}), encoding="utf-8")

            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CREO_MCP_TOOL_PROFILE", None)
                profile, source = md_config.resolve_tool_profile(config_path=cfg_file)
                self.assertEqual(profile, "full")
                self.assertEqual(source, "config:tool_profile")

            with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
                profile, source = md_config.resolve_tool_profile(config_path=cfg_file)
                self.assertEqual(profile, "compact")
                self.assertEqual(source, "env:CREO_MCP_TOOL_PROFILE")

            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CREO_MCP_TOOL_PROFILE", None)
                profile, source = md_config.resolve_tool_profile(
                    config_path=Path(tmp) / "missing.json"
                )
                self.assertEqual(profile, "compact")
                self.assertEqual(source, "default")

    def test_compact_profile_exposes_whitelist_and_cuts_schema_tokens_over_80pct(self):
        with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "full"}):
            full_tools = asyncio.run(server.mcp.list_tools())
        with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
            compact_tools = asyncio.run(server.mcp.list_tools())

        self.assertGreater(len(full_tools), 100)
        compact_names = {t.name for t in compact_tools}
        self.assertEqual(compact_names, md_config.COMPACT_TOOL_SET)

        full_bytes = len(
            json.dumps(
                [
                    {
                        "name": t.name,
                        "description": t.description,
                        "inputSchema": t.input_schema,
                    }
                    for t in full_tools
                ],
                ensure_ascii=False,
            ).encode("utf-8")
        )
        compact_bytes = len(
            json.dumps(
                [
                    {
                        "name": t.name,
                        "description": t.description,
                        "inputSchema": t.input_schema,
                    }
                    for t in compact_tools
                ],
                ensure_ascii=False,
            ).encode("utf-8")
        )
        reduction_pct = (1.0 - compact_bytes / full_bytes) * 100.0
        self.assertGreaterEqual(
            reduction_pct,
            80.0,
            f"Expected >=80% schema reduction, got {reduction_pct:.1f}% "
            f"({compact_bytes} vs {full_bytes} bytes)",
        )

    def test_capabilities_category_surface_returns_operations_and_recipes(self):
        with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
            resp = asyncio.run(server.creo_capabilities(category="surface"))
        self.assertEqual(resp["category"], "surface")
        self.assertEqual(resp["tool_profile"], "compact")
        self.assertGreater(resp["matching_operation_count"], 0)
        self.assertIn("surface_loft", resp["matching_operations"])
        self.assertTrue(len(resp["recipes"]) >= 2)

    def test_server_info_reports_tool_profile(self):
        with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
            info = asyncio.run(server.creo_server_info())
        self.assertEqual(info["tool_profile"], "compact")
        self.assertEqual(info["tool_count"], len(md_config.COMPACT_TOOL_SET))
        self.assertGreater(info["total_registered_tool_count"], 100)

    def test_compact_whitelist_includes_get_job_and_get_recipe(self):
        """BUG-281 (P0-1): creo_get_job & creo_get_recipe must be exposed in compact mode."""
        with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
            names = {t.name for t in asyncio.run(server.mcp.list_tools())}
        self.assertIn("creo_get_job", names)
        self.assertIn("creo_get_recipe", names)

    def test_inline_wait_honors_response_detail_full(self):
        """BUG-281 (P0-2): response_detail='full' must not be silently downgraded to compact."""
        from creo_mechdog import inline_wait

        fake_receipt = {"job_id": "a" * 32, "status": "queued"}
        captured: list[str] = []

        async def _fake_wait(receipt, *, wait_seconds=None, detail="compact"):
            captured.append(detail)
            return {**receipt, "detail": detail, "inline_completed": True}

        with (
            mock.patch.object(server.startup, "require_ready"),
            mock.patch.object(generic_bridge, "submit", return_value=fake_receipt),
            mock.patch.object(inline_wait, "await_terminal_if_requested", side_effect=_fake_wait),
        ):
            out_full = asyncio.run(server.invoke(generic_bridge.submit, [], response_detail="full"))
            out_compact = asyncio.run(
                server.invoke(generic_bridge.submit, [], response_detail="compact")
            )
            out_default = asyncio.run(server.invoke(generic_bridge.submit, []))

        self.assertEqual(captured, ["full", "compact", "compact"])
        self.assertEqual(out_full["detail"], "full")
        self.assertEqual(out_compact["detail"], "compact")
        self.assertEqual(out_default["detail"], "compact")

    def test_round_surface_area_regen_and_step_label_contract(self):
        """BUG-281 (P1-3): round regenerates before area eval; step_verifications records label."""
        round_src = (REPO_ROOT / "native" / "generic_round.cpp").read_text(encoding="utf-8")
        helper_src = (REPO_ROOT / "native" / "round_per_edge.h").read_text(encoding="utf-8")
        self.assertIn("area_eval_failed_count", helper_src)
        self.assertIn("BUG-281 (P1-3)", round_src)
        run_src = (REPO_ROOT / "native" / "generic_run.cpp").read_text(encoding="utf-8")
        self.assertIn('{"label", step_label}', run_src)


class SurfaceRecipesTests(unittest.TestCase):
    def test_template_recipes_exist_with_ir_and_semantic_ref(self):
        recipes_dir = REPO_ROOT / "src" / "creo_mechdog" / "recipes"
        for filename in (
            "boundary_blend.md",
            "variable_section_sweep.md",
            "surface_trim_merge.md",
        ):
            path = recipes_dir / filename
            self.assertTrue(path.is_file(), f"Missing {path}")
            text = path.read_text(encoding="utf-8")
            self.assertIn("creo-ir/1.0", text)
            self.assertIn("semantic_ref", text)

    def test_recipe_loader_supports_surface_merge_solidify(self):
        doc = recipe_loader.get_recipe("surface_merge_solidify")
        self.assertEqual(doc["topic"], "surface_merge_solidify")
        self.assertIn("solidify", doc["content_markdown"].lower())


if __name__ == "__main__":
    unittest.main()
