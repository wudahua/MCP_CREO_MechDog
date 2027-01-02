"""Unit tests for FEAT-299 Phase 1: Design Intent Graph MVP."""

from __future__ import annotations

import asyncio
import os
import unittest
from unittest import mock

from creo_mechdog import config as md_config
from creo_mechdog import design_intent, model_queries, server
from creo_mechdog.results.model_summary import RESPONSE_BUDGET, SECTIONS, serialized_size


def _make_part_model(
    *,
    features: list[dict] | None = None,
    surfaces: list[dict] | None = None,
    parameters: dict | None = None,
    verify_mode: str = "final_reload",
    part_sha256: str | None = "a" * 64,
    revision: int = 2,
) -> dict:
    return {
        "model_id": "m1" * 16,
        "model_name": "flange_phase1",
        "model_type": "part",
        "status": "ready",
        "revision": revision,
        "verify_mode": verify_mode,
        "part_sha256": part_sha256,
        "inspection": {
            "model_type": "part",
            "has_solid": True,
            "features": features if features is not None else _sample_features(),
            "surfaces": surfaces if surfaces is not None else _sample_surfaces(),
            "parameters": parameters
            if parameters is not None
            else {"MAT": {"type": 51, "value": "AL"}},
        },
    }


def _sample_features() -> list[dict]:
    return [
        {
            "id": 1,
            "name": "RIGHT",
            "type": 923,
            "type_name": "datum_plane",
            "status": 0,
            "parent_ids": [],
            "child_ids": [10],
            "dimensions": [],
        },
        {
            "id": 10,
            "name": "BASE_SK",
            "type": 949,
            "type_name": "sketch_or_curve",
            "status": 0,
            "parent_ids": [1],
            "child_ids": [20],
            "dimensions": [
                {
                    "id": 0,
                    "symbol": "d0",
                    "value": 80.0,
                    "type": 9,
                    "editable": True,
                    "relation_driven": False,
                },
                {
                    "id": 1,
                    "symbol": "d1",
                    "value": 40.0,
                    "type": 4,
                    "editable": True,
                    "relation_driven": False,
                },
            ],
            "sketch_dimensions": [{"id": 100, "value": 80.0, "type": 1}],
        },
        {
            "id": 20,
            "name": "BASE_DISC",
            "type": 917,
            "type_name": "protrusion",
            "status": 0,
            "parent_ids": [10],
            "child_ids": [30, 40],
            "dimensions": [
                {
                    "id": 2,
                    "symbol": "d2",
                    "value": 12.0,
                    "type": 9,
                    "editable": True,
                    "relation_driven": False,
                }
            ],
        },
        {
            "id": 30,
            "name": "BOLT_HOLE_LEADER",
            "type": 916,
            "type_name": "hole",
            "status": 0,
            "parent_ids": [20],
            "child_ids": [31],
            "pattern_status": 1,
            "dimensions": [
                {
                    "id": 3,
                    "symbol": "d3",
                    "value": 6.0,
                    "type": 4,
                    "editable": True,
                    "relation_driven": False,
                }
            ],
        },
        {
            "id": 31,
            "name": "BOLT_PATTERN",
            "type": 916,
            "type_name": "pattern",
            "status": 0,
            "parent_ids": [30],
            "child_ids": [],
            "pattern_status": 2,
            "dimensions": [],
        },
        {
            "id": 40,
            "name": "EDGE_ROUND",
            "type": 920,
            "type_name": "round",
            "status": 0,
            "parent_ids": [20],
            "child_ids": [],
            "dimensions": [
                {
                    "id": 4,
                    "symbol": "d4",
                    "value": 2.0,
                    "type": 3,
                    "editable": True,
                    "relation_driven": False,
                }
            ],
        },
    ]


def _sample_surfaces() -> list[dict]:
    return [
        {
            "id": 101,
            "type": 36,
            "radius": 10.0,
            "axis": [0.0, 0.0, 1.0],
            "origin": [0.0, 0.0, 0.0],
        },
        {
            "id": 102,
            "type": 36,
            "radius": 15.0,
            "axis": [0.0, 0.0, 1.0],
            "origin": [0.0, 0.0, 12.0],
        },
    ]


class DesignIntentPhase1Tests(unittest.TestCase):
    def test_section_registered_and_compact_tool_count_preserved(self) -> None:
        self.assertIn("design_intent", SECTIONS)
        with mock.patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
            tools = asyncio.run(server.mcp.list_tools())
        self.assertEqual(len(tools), 24)
        self.assertEqual(len(tools), len(md_config.COMPACT_TOOL_SET))

    def test_dag_depth_blast_radius_and_source_tags(self) -> None:
        model = _make_part_model()
        out = model_queries.inspect_page(model, detail="full", section="design_intent")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["section"], "design_intent")
        self.assertTrue(out["provenance"]["snapshot_verified"])

        dag = out["feature_dag"]
        self.assertEqual(dag["source"], "native_verified")
        self.assertFalse(dag["has_cycle"])
        self.assertEqual(dag["node_count"], 6)
        self.assertEqual(dag["root_datum_ids"], [1])
        self.assertEqual(dag["leaf_feature_ids"], [31, 40])
        self.assertEqual(dag["max_depth"], 4)

        by_id = {n["id"]: n for n in dag["nodes"]}
        self.assertEqual(by_id[1]["transitive_descendant_count"], 5)
        self.assertEqual(by_id[20]["transitive_descendant_count"], 3)
        self.assertEqual(by_id[30]["transitive_descendant_count"], 1)
        self.assertEqual(by_id[40]["transitive_descendant_count"], 0)
        self.assertEqual(len(dag["edges"]), 5)

        dims = out["dimension_layers"]
        self.assertEqual(dims["source"], "native_verified")
        self.assertEqual(dims["total_dimensions"], 5)
        self.assertEqual(dims["kind_counts"]["linear"], 2)
        self.assertEqual(dims["kind_counts"]["diameter"], 2)
        self.assertEqual(dims["kind_counts"]["radius"], 1)
        self.assertEqual(dims["classification_counts"]["unclassified_pending_relations"], 5)
        # Sorted by blast radius descending: SK (10, br=4) before DISC (20, br=3)
        self.assertEqual(dims["by_feature"][0]["feature_id"], 10)
        self.assertEqual(dims["by_feature"][0]["blast_radius"], 4)

    def test_logical_groups_strictly_inferred_with_confidence(self) -> None:
        model = _make_part_model()
        out = design_intent.build_design_intent(model, detail="compact")
        kinds = {g["group_kind"] for g in out["logical_groups"]}
        self.assertIn("sketch_feature_pair", kinds)
        self.assertIn("pattern_family", kinds)
        self.assertIn("coaxial_hole_group", kinds)
        self.assertIn("trailing_finish_group", kinds)
        for grp in out["logical_groups"]:
            self.assertEqual(grp["source"], "inferred")
            self.assertGreater(grp["confidence"], 0.0)
            self.assertLessEqual(grp["confidence"], 1.0)

    def test_cycle_and_missing_reference_ids_handled_safely(self) -> None:
        features = [
            {
                "id": 1,
                "name": "A",
                "type_name": "protrusion",
                "parent_ids": [2, 999],
                "child_ids": [2],
            },
            {"id": 2, "name": "B", "type_name": "cut", "parent_ids": [1], "child_ids": [1, 888]},
        ]
        model = _make_part_model(features=features, surfaces=[])
        out = design_intent.build_design_intent(model, detail="full")
        dag = out["feature_dag"]
        self.assertTrue(dag["has_cycle"])
        self.assertEqual(dag["cycle_feature_ids"], [1, 2])
        self.assertEqual(dag["missing_reference_ids"], [888, 999])
        by_id = {n["id"]: n for n in dag["nodes"]}
        self.assertEqual(by_id[1]["transitive_descendant_count"], 1)

    def test_unverified_memory_or_missing_sha256_fail_closed(self) -> None:
        mem_model = _make_part_model(verify_mode="memory")
        out_mem = model_queries.inspect_page(mem_model, detail="compact", section="design_intent")
        self.assertEqual(out_mem["status"], "unverified_snapshot")
        self.assertFalse(out_mem["provenance"]["snapshot_verified"])
        self.assertNotIn("feature_dag", out_mem)

        no_sha = _make_part_model(part_sha256=None)
        out_sha = model_queries.inspect_page(no_sha, detail="full", section="design_intent")
        self.assertEqual(out_sha["status"], "unverified_snapshot")
        self.assertIn("missing_part_sha256", out_sha["provenance"]["reason"])

    def test_compact_budget_enforced_under_32kib(self) -> None:
        big_features = []
        for i in range(1, 260):
            big_features.append(
                {
                    "id": i,
                    "name": f"VERY_LONG_FEATURE_NAME_{i:04d}_PARAMETRIC_BLOCK",
                    "type": 917,
                    "type_name": "protrusion",
                    "status": 0,
                    "parent_ids": [i - 1] if i > 1 else [],
                    "child_ids": [i + 1] if i < 259 else [],
                    "dimensions": [
                        {
                            "id": i * 10 + j,
                            "symbol": f"d{i}_{j}",
                            "value": float(i + j),
                            "type": 9,
                            "editable": True,
                            "relation_driven": False,
                        }
                        for j in range(5)
                    ],
                }
            )
        model = _make_part_model(features=big_features, surfaces=[])
        out = model_queries.inspect_page(model, detail="compact", section="design_intent")
        size = serialized_size(out)
        self.assertLessEqual(size, RESPONSE_BUDGET)
        self.assertTrue(out["truncated"])
        self.assertFalse(out["complete"])
        self.assertEqual(out["budget_bytes"], RESPONSE_BUDGET)

    def test_assembly_intent_view_and_proximity(self) -> None:
        asm = {
            "model_id": "a1" * 16,
            "model_name": "asm_phase1",
            "model_type": "assembly",
            "status": "ready",
            "revision": 2,
            "verify_mode": "final_reload",
            "part_sha256": "b" * 64,
            "inspection": {
                "model_type": "assembly",
                "has_solid": True,
                "features": [],
                "surfaces": [],
                "components": [
                    {
                        "feature_id": 40,
                        "label": "base_plate",
                        "model_name": "C_BASE",
                        "model_type": "part",
                        "packaged": False,
                        "underconstrained": False,
                        "transform_source": "component_to_assembly",
                        "constraints": [{"type": 13, "type_name": "fix", "inactive": False}],
                    },
                    {
                        "feature_id": 50,
                        "label": "sleeve",
                        "model_name": "C_SLEEVE",
                        "model_type": "part",
                        "packaged": False,
                        "underconstrained": False,
                        "transform_source": "component_to_assembly",
                        "constraints": [
                            {"type": 1, "type_name": "mate", "inactive": False},
                            {"type": 5, "type_name": "insert", "inactive": False},
                        ],
                    },
                ],
                "component_bounds": [
                    {
                        "feature_id": 40,
                        "bounding_box_mm": {"min": [-50, -50, 0], "max": [50, 50, 10]},
                    },
                    {
                        "feature_id": 50,
                        "bounding_box_mm": {"min": [-15, -15, 10], "max": [15, 15, 30]},
                    },
                ],
                "component_cylindrical_axes": [{"surface_id": 200}],
            },
        }
        out = model_queries.inspect_page(asm, detail="compact", section="design_intent")
        self.assertEqual(out["status"], "ok")
        ai = out["assembly_intent"]
        self.assertEqual(ai["component_count"], 2)
        self.assertEqual(ai["cylindrical_axis_count"], 1)
        self.assertEqual(ai["components_summary"][0]["source"], "native_verified")
        self.assertEqual(ai["components_summary"][1]["active_constraint_types"], ["mate", "insert"])
        self.assertEqual(len(ai["proximity_adjacency"]), 1)
        self.assertEqual(ai["proximity_adjacency"][0]["relation"], "contact_or_overlap")
        self.assertEqual(ai["proximity_adjacency"][0]["source"], "inferred")

    def test_incompatible_params_rejected(self) -> None:
        model = _make_part_model()
        with self.assertRaises(ValueError):
            model_queries.inspect_page(
                model, detail="full", section="design_intent", near=[0, 0, 0]
            )
        with self.assertRaises(ValueError):
            model_queries.inspect_page(model, detail="full", section="design_intent", fields=["id"])


if __name__ == "__main__":
    unittest.main()
