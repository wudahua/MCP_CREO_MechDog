"""Offline unit tests for v0.121.0 sheetmetal_flange nested schema & closed hem recipe."""

from __future__ import annotations

import asyncio
import json
import unittest
from pathlib import Path

from creo_mechdog import recipe_loader, schema, server
from creo_mechdog.model_queries import RESPONSE_BUDGET, serialized_size

ROOT = Path(__file__).resolve().parents[2]


def _extract_json_blocks(markdown: str) -> list[object]:
    blocks = []
    for segment in markdown.split("```json")[1:]:
        body = segment.split("```", 1)[0]
        blocks.append(json.loads(body))
    return blocks


class SheetmetalFlangeNestedSchemaTests(unittest.TestCase):
    def test_capabilities_keyword_expands_nested_flange_models(self) -> None:
        resp = asyncio.run(server.creo_capabilities(keyword="sheetmetal_flange"))
        self.assertLessEqual(serialized_size(resp), RESPONSE_BUDGET)
        op = resp["matching_operations"]["sheetmetal_flange"]
        fields = op["fields"]

        miter = fields["miter_cuts"]
        self.assertIn("nested_fields", miter)
        self.assertIn("width", miter["nested_fields"])
        self.assertIn("offset", miter["nested_fields"])
        self.assertTrue(miter["nested_fields"]["width"]["required"])

        relief = fields["relief"]
        self.assertIn("nested_fields", relief)
        self.assertEqual(set(relief["nested_fields"].keys()), {"type", "ends", "width", "depth"})
        self.assertEqual(relief["nested_fields"]["type"]["default"], "none")
        self.assertEqual(relief["nested_fields"]["ends"]["default"], "both")

        corner = fields["corner_relief"]
        self.assertIn("nested_fields", corner)
        self.assertEqual(set(corner["nested_fields"].keys()), {"type", "width", "depth"})
        self.assertEqual(corner["nested_fields"]["type"]["default"], "circular")

    def test_capabilities_category_sheetmetal_fits_budget_and_expands(self) -> None:
        resp = asyncio.run(server.creo_capabilities(category="sheetmetal"))
        self.assertLessEqual(serialized_size(resp), RESPONSE_BUDGET)
        op = resp["matching_operations"]["sheetmetal_flange"]
        self.assertIn("nested_fields", op["fields"]["miter_cuts"])
        self.assertIn("nested_fields", op["fields"]["relief"])


class ClosedHemRecipeTests(unittest.TestCase):
    def test_closed_hem_recipe_registered_and_validates(self) -> None:
        listing = recipe_loader.list_recipes()
        topics = {item["topic"] for item in listing["recipes"]}
        self.assertIn("sheetmetal_closed_hem", topics)
        rec = asyncio.run(server.creo_get_recipe("sheetmetal_closed_hem"))
        self.assertEqual(rec["topic"], "sheetmetal_closed_hem")
        self.assertEqual(rec["resource_uri"], "creo://recipes/sheetmetal_closed_hem")
        md = rec["content_markdown"]
        self.assertIn("boolean_bodies", md)
        self.assertIn("intersect", md)
        self.assertIn("union", md)
        self.assertIn("new_body", md)

        blocks = _extract_json_blocks(md)
        self.assertEqual(len(blocks), 1)
        ops = blocks[0]["operations"]
        schema.validate_operations(ops)
        op_names = {o["op"] for o in ops}
        self.assertTrue({"sketch", "extrude", "boolean_bodies"} <= op_names)

    def test_closed_hem_recipe_packaged_in_source_allowlist(self) -> None:
        import sys

        tools_dir = str(ROOT / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import package as pkg_tool

        packaged = {p.relative_to(ROOT).as_posix() for p in pkg_tool.source_files(ROOT)}
        self.assertIn("src/creo_mechdog/recipes/sheetmetal_closed_hem.md", packaged)


if __name__ == "__main__":
    unittest.main()
