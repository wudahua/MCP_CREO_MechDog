"""Unit tests for v0.108.0 feedback fixes (BUG-348, BUG-349, BUG-350, FEAT-243)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from creo_mechdog import recipe_loader, schema, server, skill_sync
from creo_mechdog.crosscad.compiler import compile_sw_graph
from creo_mechdog.crosscad.profile import load_ir_document
from creo_mechdog.server_parts import tools_server


def _graph(nodes: list[dict], *, schema_version: str = "0.8.0-mechdog-draft") -> dict:
    return {
        "schema_version": schema_version,
        "units": "meters",
        "nodes": nodes,
    }


def _xy_frame(z: float = 0.0) -> dict:
    return {"origin": [0.0, 0.0, z], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]}


class Bug348CrossCADTests(unittest.TestCase):
    def test_merge_result_false_maps_to_new_body_true_for_extrude_revolve_thicken(self) -> None:
        nodes = [
            {
                "id": "sk1",
                "type": "sketch",
                "frame": _xy_frame(0.0),
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.02}],
            },
            {
                "id": "b1",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "end": "blind",
                "depth": 0.02,
                "merge_result": False,
            },
            {
                "id": "sk2",
                "type": "sketch",
                "frame": _xy_frame(0.02),
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01}],
            },
            {
                "id": "b2",
                "type": "extrude",
                "sketch": "sk2",
                "operation": "boss",
                "end": "blind",
                "depth": 0.01,
                "merge_result": False,
            },
            {
                "id": "sk3",
                "type": "sketch",
                "frame": _xy_frame(0.0),
                "profile": [{"kind": "line", "x1": 0.03, "y1": 0.0, "x2": 0.03, "y2": 0.01}],
            },
            {
                "id": "s1",
                "type": "surface_extrude",
                "sketch": "sk3",
                "depth": 0.01,
            },
            {
                "id": "t1",
                "type": "thicken",
                "surface": "s1",
                "thickness": 0.002,
                "side": "both",
                "merge_result": False,
            },
            {
                "id": "cmb",
                "type": "combine",
                "combine_type": "add",
                "main_body": "b1",
                "tool_bodies": ["b2", "t1"],
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        by_label = {op["label"]: op for op in compiled.operations if "label" in op}
        self.assertTrue(by_label["b1"]["new_body"])
        self.assertTrue(by_label["b2"]["new_body"])
        self.assertTrue(by_label["t1"]["new_body"])
        self.assertFalse(
            any(w.get("code") == "CROSSCAD_BODY_LABEL_NOT_INDEPENDENT" for w in compiled.warnings)
        )

    def test_load_ir_document_normalizes_draft_schema_and_out2_recipe_graph(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "Part7.SLDPRT.analysis.json"
            payload = {
                "ir": {
                    "graph": _graph(
                        [
                            {
                                "id": "n1",
                                "type": "sketch",
                                "frame": _xy_frame(0.0),
                                "profile": [
                                    {"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.02}
                                ],
                            },
                            {
                                "id": "n2",
                                "type": "extrude",
                                "sketch": "n1",
                                "operation": "boss",
                                "end": "blind",
                                "depth": 0.005,
                            },
                        ],
                        schema_version="0.8.0-draft",
                    )
                },
                "out2_recipe": {"mode": "ir_graph"},
            }
            p1.write_text(json.dumps(payload), encoding="utf-8")
            doc, rec = load_ir_document(p1, require_absolute=True)
            self.assertEqual(doc["schema_version"], "0.8.0-mechdog-draft")
            self.assertEqual(
                rec["normalized_schema_version"],
                {"from": "0.8.0-draft", "to": "0.8.0-mechdog-draft"},
            )
            compiled = compile_sw_graph(doc)
            self.assertEqual(len(compiled.operations), 2)

    def test_spline_order_and_periodic_and_closed_points_warning(self) -> None:
        nodes = [
            {
                "id": "sk_ord",
                "type": "sketch",
                "frame": _xy_frame(0.0),
                "profile": [
                    {
                        "kind": "spline",
                        "control_points": [0.0, 0.0, 0.01, 0.005, 0.02, 0.005, 0.03, 0.0],
                        "order": 4,
                        "knots": [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
                    }
                ],
            },
            {
                "id": "sk_per",
                "type": "sketch",
                "frame": _xy_frame(0.0),
                "profile": [
                    {
                        "kind": "spline",
                        "periodic": True,
                        "control_points": [
                            [0.01, 0.0],
                            [0.0, 0.01],
                            [-0.01, 0.0],
                            [0.0, -0.01],
                        ],
                        "degree": 3,
                        "knots": [0.0, 0.25, 0.5, 0.75, 1.0],
                    }
                ],
            },
            {
                "id": "sk_pts",
                "type": "sketch",
                "frame": _xy_frame(0.0),
                "profile": [
                    {
                        "kind": "spline",
                        "points": [0.01, 0.0, 0.0, 0.01, -0.01, 0.0, 0.0, -0.01, 0.01, 0.0],
                    }
                ],
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        by_label = {op["label"]: op for op in compiled.operations}
        raw_by_label = {op["label"]: op for op in compiled.raw_operations}
        self.assertEqual(by_label["sk_ord"]["entities"][0]["degree"], 3)
        self.assertEqual(len(by_label["sk_ord"]["entities"][0]["control_points"]), 4)
        self.assertTrue(raw_by_label["sk_per"]["entities"][0]["periodic"])
        per_cp = by_label["sk_per"]["entities"][0]["control_points"]
        self.assertGreater(len(per_cp), 4)
        self.assertAlmostEqual(per_cp[0][0], per_cp[-1][0], places=6)
        self.assertAlmostEqual(per_cp[0][1], per_cp[-1][1], places=6)
        self.assertTrue(
            any(w.get("code") == "SPLINE_CLOSED_POINTS_CLAMPED" for w in compiled.warnings)
        )

    def test_large_fillet_uses_sequential_skip_failed(self) -> None:
        edges = [{"near": [0.01, 0.001 * (i + 1), 0.01]} for i in range(12)]
        nodes = [
            {"id": "b1", "type": "box", "width": 0.02, "depth": 0.02, "height": 0.02},
            {"id": "f1", "type": "fillet", "radius": 0.001, "edges": edges},
        ]
        compiled = compile_sw_graph(_graph(nodes))
        round_op = next(op for op in compiled.operations if op["op"] == "round")
        self.assertEqual(round_op.get("reference_mode"), "sequential")
        self.assertEqual(round_op.get("on_reference_failure"), "skip_failed")
        self.assertTrue(
            any(w.get("code") == "CROSSCAD_LARGE_FILLET_SEQUENTIAL" for w in compiled.warnings)
        )


class Bug349SurfaceTrimAndCapabilitiesTests(unittest.TestCase):
    def test_validate_operations_expands_surface_trim_sketch_tool(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk_trim",
                "plane": "XY",
                "entities": [{"type": "line", "name": "l1", "start": [0, 0], "end": [10, 0]}],
            },
            {
                "op": "surface_trim",
                "label": "tr1",
                "target": {"kind": "quilt_feature", "label": "q1"},
                "tool": {"kind": "sketch", "label": "sk_trim"},
                "keep_near_point": [5.0, 5.0, 0.0],
            },
        ]
        validated = schema.validate_operations(ops)
        self.assertEqual([o["op"] for o in validated], ["sketch", "extrude", "surface_trim"])
        self.assertEqual(validated[1]["label"], "tr1_curtain")
        self.assertEqual(validated[2]["tool"], {"kind": "quilt_feature", "label": "tr1_curtain"})

    def test_capabilities_cross_category_exact_fallback(self) -> None:
        res = asyncio.run(tools_server.creo_capabilities(category="feature", keyword="mirror"))
        self.assertEqual(res["matching_operation_count"], 1)
        self.assertIn("mirror", res["matching_operations"])
        self.assertEqual(res["category_fallback"]["actual_category"], "solid")

    def test_surface_trim_merge_recipe_uses_native_plan_example(self) -> None:
        rec = recipe_loader.get_recipe("surface_trim_merge")
        self.assertIn("creo_execute_plan", rec["content_markdown"])
        self.assertNotIn('"schema_version": "creo-ir/1.0"', rec["content_markdown"])


class Feat243SkillSyncTests(unittest.TestCase):
    def test_same_source_skill_serving_via_get_recipe(self) -> None:
        listing = recipe_loader.get_recipe("skill:list")
        self.assertTrue(listing["available"])
        topics = {d["topic"] for d in listing["documents"]}
        self.assertIn("skill:SKILL.md", topics)
        doc = recipe_loader.get_recipe("skill:SKILL.md")
        self.assertIn("0.108.0", doc["content_markdown"])
        with self.assertRaises(ValueError):
            recipe_loader.get_recipe("skill:../secret.md")

    def test_sync_preserves_meta_and_local_lessons_and_backs_up_edits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            skills_root = Path(td) / "skills"
            target = skills_root / "creo-modeling"
            (target / "references").mkdir(parents=True)
            (target / "_user_meta.json").write_text('{"source":"userImport"}', encoding="utf-8")
            (target / "references" / "local_lessons.md").write_text(
                "my local note", encoding="utf-8"
            )
            (target / "SKILL.md").write_text("old snapshot", encoding="utf-8")

            r1 = skill_sync.sync_user_skills(mcp_version="0.108.0", targets=[target])
            self.assertEqual(r1["status"], "synced")
            self.assertEqual(
                (target / "_user_meta.json").read_text(encoding="utf-8"),
                '{"source":"userImport"}',
            )
            self.assertEqual(
                (target / "references" / "local_lessons.md").read_text(encoding="utf-8"),
                "my local note",
            )
            self.assertIn("0.108.0", (target / "SKILL.md").read_text(encoding="utf-8"))

            r2 = skill_sync.sync_user_skills(mcp_version="0.108.0", targets=[target])
            self.assertEqual(r2["status"], "up_to_date")

            # Simulate user editing a managed file -> backed up before overwrite.
            (target / "SKILL.md").write_text("user customized text", encoding="utf-8")
            r3 = skill_sync.sync_user_skills(mcp_version="0.108.0", targets=[target])
            self.assertEqual(r3["status"], "synced")
            self.assertEqual(r3["targets"][0]["backed_up_files"], 1)
            backup_dir = Path(r3["targets"][0]["backup_dir"])
            self.assertEqual(
                (backup_dir / "SKILL.md").read_text(encoding="utf-8"),
                "user customized text",
            )

    def test_creo_server_info_exposes_skill_sync(self) -> None:
        info = asyncio.run(server.creo_server_info())
        self.assertIn("skill_sync", info)
        self.assertIsInstance(info["skill_sync"], dict)


if __name__ == "__main__":
    unittest.main()
