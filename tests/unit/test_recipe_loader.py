"""Unit tests for lazy-loaded process recipes and slimmed default MCP instructions."""

from __future__ import annotations

import asyncio
import unittest

from creo_mechdog import recipe_loader, server


class RecipeLoaderTests(unittest.TestCase):
    def test_list_recipes_returns_all_entries(self) -> None:
        listing = recipe_loader.list_recipes()
        self.assertGreaterEqual(listing["recipe_count"], 5)
        topics = {item["topic"] for item in listing["recipes"]}
        self.assertTrue(
            {
                "boundary_blend",
                "variable_section_sweep",
                "surface_trim_merge",
                "solid_blend_and_seeds",
                "ir_and_semantic_refs",
            }.issubset(topics)
        )

    def test_get_recipe_loads_markdown_on_demand(self) -> None:
        for topic in recipe_loader.available_topics():
            rec = recipe_loader.get_recipe(topic)
            self.assertEqual(rec["topic"], topic)
            self.assertTrue(rec["content_markdown"].strip().startswith("# "))
            self.assertEqual(rec["resource_uri"], f"creo://recipes/{topic}")

    def test_unknown_and_traversal_topics_rejected(self) -> None:
        for bad in ("", "../server.py", "nonexistent_topic", "boundary/blend"):
            with self.assertRaises(ValueError):
                recipe_loader.get_recipe(bad)

    def test_creo_get_recipe_tool_list_and_fetch(self) -> None:
        listing = asyncio.run(server.creo_get_recipe())
        self.assertIn("recipes", listing)
        detail = asyncio.run(server.creo_get_recipe("boundary_blend"))
        self.assertIn("PRO_E_BNBLN_2DIR", detail["content_markdown"])

    def test_default_instructions_and_surface_loft_doc_are_slimmed(self) -> None:
        instructions = server.mcp.instructions or ""
        self.assertLessEqual(len(instructions), 950)
        self.assertIn("creo_get_recipe", instructions)
        loft_doc = server.creo_surface_loft.__doc__ or ""
        self.assertLess(len(loft_doc), 500)
        self.assertIn("boundary_blend", loft_doc)


if __name__ == "__main__":
    unittest.main()
