"""Regression tests for the 2026-12-31 patterned-handle feedback improvements.

IDs: BUG-415 (loft curve id/feature id & section diagnostics), FEAT-277 (craft
precheck & fluted handle recipe), FEAT-278 (curve continuity report), FEAT-279
(fail-closed catalog & include_geometry_ids), BUG-416 (import curve preview hide).
"""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from pathlib import Path

os.environ.setdefault("CREO_MCP_TOOL_PROFILE", "full")

from creo_mechdog import recipe_loader
from creo_mechdog.fail_closed_catalog import (
    CATALOG,
    SURFACE_LOFT_CONTRACT_NOTES,
)
from creo_mechdog.model_queries import inspect_page
from creo_mechdog.operation_results import enforce_compact_budget
from creo_mechdog.results.field_tiers import FIELD_RULES
import creo_mechdog.server as _server  # noqa: F401  (initializes tool registry first)
from creo_mechdog.server_parts import tools_server
from creo_mechdog.surface_ops import CurveFromPointsOp, SurfaceLoftOp

ROOT = Path(__file__).resolve().parents[2]


class LoftSchemaAndCraftProjectionTests(unittest.TestCase):
    def test_curve_from_points_include_continuity_default_keeps_plan_clean(self):
        op = CurveFromPointsOp(
            op="curve_from_points", label="spine_a", points=[[0, 0, 0], [1, 1, 1]]
        )
        self.assertIsNone(op.include_continuity)
        op_yes = CurveFromPointsOp(
            op="curve_from_points",
            label="spine_a",
            points=[[0, 0, 0], [1, 1, 1]],
            include_continuity=True,
        )
        self.assertTrue(op_yes.include_continuity)
        self.assertIn("include_continuity", CurveFromPointsOp.model_fields)

    def test_surface_loft_docstring_publishes_32_cap_and_id_semantics(self):
        doc = SurfaceLoftOp.__doc__ or ""
        self.assertIn("32", doc)
        self.assertIn("resolved_from_feature_id", doc)
        self.assertIn("PRO_CURVE", doc)
        self.assertEqual(SURFACE_LOFT_CONTRACT_NOTES["sections_max"], 32)

    def test_compact_craft_precheck_keeps_warnings_and_budget(self):
        craft = {
            "contract": "loft-craft-precheck-v1",
            "checked": True,
            "status": "checked",
            "blocking": False,
            "warning_count": 1,
            "warnings": ["section area drops by 36%"],
            "section_metrics": [{"number": i, "area_mm2": float(i)} for i in range(40)],
            "adjacent_pairs": [
                {
                    "number_a": i,
                    "number_b": i + 1,
                    "area_ratio": 0.5 if i == 2 else 0.99,
                    "centroid_distance_mm": 5.0,
                }
                for i in range(20)
            ],
        }
        cont = {
            "contract": "curve-continuity-v1",
            "available": True,
            "measured": True,
            "g0_degenerated": False,
            "min_curvature_radius_mm": 15.5,
        }
        rec = {
            "op": "surface_loft",
            "index": 0,
            "label": "loft_a",
            "succeeded": True,
            "execution_status": "succeeded",
            "effect_status": "committed",
            "unchanged": False,
            "message": "ok",
            "craft_precheck": craft,
            "continuity_report": cont,
            "metadata": {"blob": "x" * 60000},
        }
        out = enforce_compact_budget({"result": {"success": True, "operations": [rec]}})
        op_out = out["result"]["operations"][0]
        self.assertIn("continuity_report", op_out)
        c_out = op_out["craft_precheck"]
        self.assertIn("section area drops", c_out["warnings"][0])
        self.assertNotIn("section_metrics", c_out)
        self.assertNotIn("adjacent_pairs", c_out)
        self.assertEqual(c_out["flagged_adjacent_pair_count"], 1)

    def test_quilt_merge_closure_fields_registered_and_legacy_whitelisted(self):
        from creo_mechdog.job_projection import _OPERATION_CRITERIA

        self.assertIn("quilt_merge", _OPERATION_CRITERIA)
        for key in ("closed", "quilt_closed_native", "open_boundary_edges"):
            self.assertIn(key, _OPERATION_CRITERIA["quilt_merge"])
        top_paths = [r.path for r in FIELD_RULES if "." not in r.path]
        self.assertEqual(len(top_paths), len(set(top_paths)))

    def test_native_source_wiring_for_bug415_416_and_feat277(self):
        loft_src = (ROOT / "native" / "surface_loft.cpp").read_text(encoding="utf-8")
        self.assertIn("resolved_from_feature_id", loft_src)
        self.assertIn("candidate_curve_ids", loft_src)
        self.assertIn("id_is_feature_not_curve", loft_src)
        self.assertIn("craft_precheck", loft_src)
        self.assertIn("surface_loft_valid_curve_type(kind)", loft_src)
        self.assertIn("ProCurveXyzdataEval(curve, 0.0, p0", loft_src)
        self.assertIn("no ProSectionSolve runs", loft_src)
        self.assertLess(len(loft_src.splitlines()), 2000)

        prev_src = (ROOT / "native" / "preview.h").read_text(encoding="utf-8")
        self.assertIn("ftype == PRO_FEAT_IMPORT", prev_src)
        self.assertIn("hidden_curve_import_feature_count", prev_src)
        self.assertIn("PRO_SURFACE", prev_src)


class IncludeGeometryIdsTests(unittest.TestCase):
    def setUp(self):
        self.model = {
            "model_id": "m" * 32,
            "revision": 3,
            "model_name": "handle_demo",
            "status": "ready",
            "model_type": "part",
            "inspection": {
                "model_type": "part",
                "features": [
                    {
                        "id": 42,
                        "name": "sec_sk_01",
                        "label": "sec_sk_01",
                        "type": 932,
                        "geometry_items": [{"id": 43, "type": 62}, {"id": 900, "type": 5}],
                    },
                    {
                        "id": 44,
                        "name": "solid_ex_1",
                        "label": "solid_ex_1",
                        "type": 901,
                        "geometry_items": [{"id": 910, "type": 5}],
                    },
                ],
            },
        }

    def test_include_geometry_ids_attaches_curve_ids(self):
        res = inspect_page(self.model, detail="full", section="features", include_geometry_ids=True)
        rows = {r["id"]: r for r in res["data"]["features"]}
        self.assertEqual(rows[42]["geometry_ids"], [43, 900])
        self.assertEqual(rows[42]["curve_geometry_ids"], [43])
        self.assertEqual(rows[44]["curve_geometry_ids"], [])
        self.assertTrue(res["include_geometry_ids"])

    def test_include_geometry_ids_requires_features_section_and_full_detail(self):
        with self.assertRaises(ValueError):
            inspect_page(self.model, detail="full", section="edges", include_geometry_ids=True)
        with self.assertRaises(ValueError):
            inspect_page(
                self.model, detail="compact", section="features", include_geometry_ids=True
            )


class FailClosedCatalogTests(unittest.TestCase):
    def _caps(self, **kwargs):
        fn = getattr(tools_server.creo_capabilities, "fn", tools_server.creo_capabilities)
        return asyncio.run(fn(**kwargs))

    def test_keyword_disambiguation_for_conic_style_trajpar_sweep(self):
        cases = {
            "conic": "sketch_conic_section",
            "style": "native_style_surface",
            "trajpar": "variable_section_sweep_trajpar",
        }
        for kw, expected_cap in cases.items():
            with self.subTest(keyword=kw):
                res = self._caps(keyword=kw)
                fc = res.get("fail_closed_capabilities") or []
                self.assertTrue(fc, f"missing fail_closed_capabilities for {kw}")
                self.assertEqual(fc[0]["capability"], expected_cap)
                self.assertTrue(res.get("fail_closed_note"))
        sweep_res = self._caps(keyword="sweep")
        self.assertTrue(sweep_res.get("exact_match"))
        self.assertNotIn("fail_closed_capabilities", sweep_res)
        self.assertLess(len(json.dumps(sweep_res, ensure_ascii=False)), 6000)

    def test_surface_loft_exact_keyword_publishes_contract_notes(self):
        res = self._caps(keyword="surface_loft")
        contract = res.get("surface_loft_contract")
        self.assertIsNotNone(contract)
        self.assertEqual(contract["sections_max"], 32)
        self.assertIn("PRO_CURVE", contract["id_namespaces"])

    def test_surface_category_returns_full_catalog_and_every_alternative_is_real(self):
        res = self._caps(category="surface")
        self.assertEqual(len(res.get("fail_closed_capabilities", [])), len(CATALOG))
        # Anti-fabrication guard: none of our alternatives or do-not lists may
        # reference a non-existent tool name as a positive call.
        tool_names = {
            name
            for p in (ROOT / "src/creo_mechdog/server_parts").glob("tools_*.py")
            for line in p.read_text(encoding="utf-8").splitlines()
            if line.startswith("async def creo_")
            for name in [line.split("async def ", 1)[1].split("(", 1)[0]]
        }
        for entry in CATALOG:
            self.assertFalse(entry["verified"])
            for bad in entry.get("do_not_use_as_substitute", []):
                self.assertNotIn("recommend", bad.lower())
            self.assertTrue(entry["callback_free_alternatives"])
        self.assertIn("creo_curve_from_points", tool_names)
        self.assertIn("creo_inspect_model", tool_names)


class RecipeAndSkillConsistencyTests(unittest.TestCase):
    def test_fluted_handle_recipe_loads_and_avoids_invented_tools_or_ops(self):
        pack = recipe_loader.get_recipe("fluted_l_handle")
        text = pack["content_markdown"]
        tool_names = {
            name
            for p in (ROOT / "src/creo_mechdog/server_parts").glob("tools_*.py")
            for line in p.read_text(encoding="utf-8").splitlines()
            if line.startswith("async def creo_")
            for name in [line.split("async def ", 1)[1].split("(", 1)[0]]
        }
        for tool in pack["applies_to_tools"]:
            self.assertIn(tool, tool_names, f"recipe applies_to_tools has unknown tool {tool}")
        for token in (
            "fail_closed_capabilities",
            "curve_geometry_ids",
            "resolved_from_feature_id",
            "craft_precheck",
            "SURFACE_LOFT_PRECHECK_REJECTED",
            "continuity_report",
            "include_continuity",
            "0.30",
        ):
            self.assertIn(token, text)
        self.assertNotIn("creo_vss", text)
        self.assertNotIn("op='vss_trajpar'", text)

        index = json.loads(
            (ROOT / "src/creo_mechdog/recipes/index.json").read_text(encoding="utf-8")
        )["recipes"]
        unique_files = {r["file"] for r in index}
        self.assertEqual(len(index), 17)
        self.assertEqual(len(unique_files), 16)

    def test_bundled_skill_documents_match_new_capabilities(self):
        skill_dir = ROOT / ".agents/skills/creo-modeling"
        skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
        sweep_md = (skill_dir / "references/sweep.md").read_text(encoding="utf-8")
        lessons_md = (skill_dir / "references/lessons.md").read_text(encoding="utf-8")
        visual_md = (skill_dir / "references/visual_check.md").read_text(encoding="utf-8")
        self.assertIn("标准 Fail-Closed 声明模板", skill_md)
        self.assertIn("fluted_l_handle", skill_md)
        self.assertIn("17 个", skill_md)
        self.assertIn("SURFACE_LOFT_PRECHECK_REJECTED", sweep_md)
        self.assertIn("0.30", sweep_md)
        self.assertIn("hidden_curve_import_feature_count", visual_md)
        self.assertIn("resolved_from_feature_id", lessons_md)


if __name__ == "__main__":
    unittest.main()
