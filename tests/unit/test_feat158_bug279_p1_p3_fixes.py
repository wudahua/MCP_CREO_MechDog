"""Regression unit tests for FEAT-158 and BUG-279 (P1/P2/P3 fixes)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcp.server.mcpserver.exceptions import ToolError

from creo_mechdog import (
    compact_sections,
    geometry_selectors,
    job_pages,
    model_archive,
    model_queries,
    schema,
)
from creo_mechdog.results import limits as result_limits
from creo_mechdog.results.status import enforce_compact_budget
from creo_mechdog.validation_errors import ValidationMCPServer


class TestFeat158Bug279Fixes(unittest.TestCase):
    # --- P1-1: Reference-free analytic sketch plane ---
    def test_analytic_sketch_plane_validation(self):
        ops_normal = [
            {
                "op": "sketch",
                "label": "s_notch",
                "plane": {
                    "origin": [0.0, 27.559, -34.061],
                    "normal": [0.0, 0.629004, -0.777402],
                    "u_axis": [-1.0, 0.0, 0.0],
                },
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-5.0, -5.0], "max": [5.0, 5.0]}
                ],
            }
        ]
        validated = schema.validate_operations(ops_normal)
        self.assertEqual(validated[0]["plane"]["origin"], [0.0, 27.559, -34.061])

        # Also valid with origin + u_axis + v_axis (no normal, no reference)
        ops_uv = [
            {
                "op": "sketch",
                "label": "s_uv",
                "plane": {
                    "origin": [0.0, 27.559, -34.061],
                    "u_axis": [-1.0, 0.0, 0.0],
                    "v_axis": [0.0, 0.777402, 0.629004],
                },
                "entities": [{"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": 5.0}],
            }
        ]
        schema.validate_operations(ops_uv)

        # Rejects unknown keys in analytic plane
        with self.assertRaisesRegex(ValueError, "unknown analytic plane"):
            schema.validate_operations(
                [
                    {
                        "op": "sketch",
                        "label": "s_bad",
                        "plane": {"origin": [0, 0, 0], "normal": [0, 0, 1], "bogus": 1},
                        "entities": [
                            {"type": "circle", "name": "c1", "center": [0, 0], "radius": 5}
                        ],
                    }
                ]
            )

        # Rejects u_axis parallel to normal
        with self.assertRaisesRegex(ValueError, "parallel to .*normal"):
            schema.validate_operations(
                [
                    {
                        "op": "sketch",
                        "label": "s_par",
                        "plane": {
                            "origin": [0, 0, 0],
                            "normal": [0, 0, 1],
                            "u_axis": [0, 0, 2],
                        },
                        "entities": [
                            {"type": "circle", "name": "c1", "center": [0, 0], "radius": 5}
                        ],
                    }
                ]
            )

    # --- P1-2: round per_edge preserved in compact ---
    def test_round_per_edge_preserved_in_compact_keys(self):
        self.assertIn("per_edge", compact_sections.OPERATION_KEYS)
        self.assertIn("per_edge", result_limits.OUTCOME_OPERATION_KEYS)

    # --- P1-3: Single oversize operations_result record + subtree paging ---
    def test_job_page_oversize_single_op_degrades_and_drills_down(self):
        # Create a manifest where operations_result[0] is ~30.5 KiB (near ENTRY_BUDGET,
        # overflowing RESPONSE_BUDGET once headers are added) AND another ~45 KiB (> ENTRY_BUDGET).
        big_entities = [
            {
                "name": f"arc_{i}",
                "type": "arc",
                "start": [float(i), float(i) + 0.123456],
                "end": [float(i) + 1.0, float(i) + 1.123456],
                "note": "x" * 160,
            }
            for i in range(130)
        ]
        manifest = {
            "job_id": "a" * 32,
            "kind": "execute_plan",
            "model_id": "b" * 32,
            "status": "succeeded",
            "revision": 3,
            "operations": [{"op": "sketch", "label": "sk_big"}],
            "result": {
                "saved_file_reloaded_and_verified": True,
                "operations": [
                    {
                        "index": 0,
                        "op": "sketch",
                        "label": "sk_big",
                        "status": "succeeded",
                        "feature_id": 42,
                        "solved_section_area_mm2": 88.5,
                        "entities_echo": big_entities,
                    }
                ],
            },
        }
        # Previously raised ValueError("Single operations_result record exceeds the response budget")
        page = job_pages.job_page(manifest, section="operations_result", limit=10)
        self.assertEqual(page["returned_count"], 1)
        rec = page["data"]["operations_result"][0]
        self.assertTrue(rec["oversize"])
        self.assertEqual(rec["label"], "sk_big")
        self.assertEqual(rec["solved_section_area_mm2"], 88.5)
        self.assertIn("entities_echo", rec["oversize_fields"])
        self.assertEqual(rec["drill_down"]["section"], "operations_result[0]")

        # Drill down into operations_result[0] page-by-page until complete
        collected = []
        cursor = None
        while True:
            sub = job_pages.job_page(
                manifest, section="operations_result[0]", limit=100, cursor=cursor
            )
            collected.extend(sub["data"]["operations_result[0]"])
            if sub["complete"]:
                break
            cursor = sub["next_cursor"]
            self.assertIsNotNone(cursor)
        paths = {item["path"]: item["value"] for item in collected}
        self.assertEqual(paths["operations_result[0].label"], "sk_big")
        self.assertEqual(paths["operations_result[0].entities_echo[129].name"], "arc_129")

        # operations_result_entries also works
        entries_page = job_pages.job_page(manifest, section="operations_result_entries", limit=20)
        self.assertEqual(entries_page["returned_count"], 20)
        self.assertTrue(
            entries_page["data"]["operations_result_entries"][0]["path"].startswith(
                "operations_result[0]."
            )
        )

        # Out-of-range index rejected cleanly
        with self.assertRaisesRegex(ValueError, "out of range"):
            job_pages.job_page(manifest, section="operations_result[5]")

    # --- P2-1: Multi-point datum_points per-point names in through_points ---
    def test_through_points_accepts_multipoint_datum_point_names(self):
        ops = [
            {
                "op": "datum_points",
                "label": "notch_pts",
                "reference": {"kind": "default_csys"},
                "points": [
                    {"name": "n_v1", "position": [0.0, 0.0, 0.0]},
                    {"name": "n_v2", "position": [10.0, 0.0, 0.0]},
                    {"name": "n_v3", "position": [0.0, 10.0, 5.0]},
                ],
            },
            {
                "op": "datum_plane",
                "label": "p_notch",
                "reference": {"kind": "through_points", "points": ["n_v1", "n_v2", "n_v3"]},
            },
        ]
        validated = schema.validate_operations(ops)
        self.assertEqual(validated[1]["reference"]["points"], ["n_v1", "n_v2", "n_v3"])

        # Ambiguous point name across two datum_points ops is rejected
        dup_ops = [
            {
                "op": "datum_points",
                "label": "pts_a",
                "points": [{"name": "dup_p", "position": [0, 0, 0]}],
            },
            {
                "op": "datum_points",
                "label": "pts_b",
                "points": [
                    {"name": "dup_p", "position": [1, 0, 0]},
                    {"name": "p2", "position": [0, 1, 0]},
                    {"name": "p3", "position": [0, 0, 1]},
                ],
            },
            {
                "op": "datum_plane",
                "label": "p_bad",
                "reference": {"kind": "through_points", "points": ["dup_p", "p2", "p3"]},
            },
        ]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            schema.validate_operations(dup_ops)

    # --- P2-2: edge_filter dihedral angle & exclude_coplanar_edges ---
    def test_edge_filter_dihedral_and_coplanar(self):
        ef = geometry_selectors.validate_edge_filter(
            {
                "kind": "edge_filter",
                "curve_type": "any",
                "min_dihedral_deg": 5.0,
                "max_dihedral_deg": 175.0,
                "exclude_coplanar_edges": True,
                "expected_count": "all",
            },
            "test",
        )
        self.assertEqual(ef["min_dihedral_deg"], 5.0)
        self.assertEqual(ef["max_dihedral_deg"], 175.0)
        self.assertTrue(ef["exclude_coplanar_edges"])

        with self.assertRaisesRegex(ValueError, "cannot exceed"):
            geometry_selectors.validate_edge_filter(
                {
                    "kind": "edge_filter",
                    "min_dihedral_deg": 90.0,
                    "max_dihedral_deg": 30.0,
                },
                "test",
            )

    # --- P2-4: logical_edges in merged_counts ---
    def test_merged_counts_logical_edges_excludes_coplanar_and_cylinder_seams(self):
        state = {
            "surfaces": [
                {"id": 1, "normal": [0.0, 0.0, 1.0]},
                {"id": 2, "normal": [0.0, 0.0, 1.0]},  # coplanar with 1
                {"id": 3, "normal": [1.0, 0.0, 0.0]},  # perpendicular to 1
                {"id": 4, "axis": [0.0, 0.0, 1.0], "origin": [0.0, 0.0, 0.0], "radius": 5.0},
                {"id": 5, "axis": [0.0, 0.0, 1.0], "origin": [0.0, 0.0, 0.0], "radius": 5.0},
            ],
            "edges": [
                {"id": 10, "adjacent_surfaces": [1, 2]},  # coplanar seam -> excluded
                {"id": 11, "adjacent_surfaces": [1, 3]},  # 90 deg sharp edge -> kept
                {"id": 12, "adjacent_surfaces": [4, 5]},  # coaxial cyl seam -> excluded
            ],
        }
        mc = model_queries._merged_topology_counts(state)
        self.assertIsNotNone(mc)
        assert mc is not None
        self.assertEqual(mc["edges"], 3)
        self.assertEqual(mc["logical_edges"], 1)
        self.assertEqual(mc["seam_or_coplanar_edges_excluded"], 2)

    # --- P3-1: mode argument hint on creo_execute_plan ---
    def test_unknown_mode_argument_does_not_suggest_model_id(self):
        server = ValidationMCPServer("test_server")

        @server.tool()
        def creo_execute_plan(operations: list[dict], model_id: str | None = None) -> dict:
            return {"ok": True}

        with self.assertRaises(ToolError) as ctx:
            asyncio.run(server.call_tool("creo_execute_plan", {"operations": [], "mode": "sync"}))
        msg = str(ctx.exception)
        self.assertNotIn("did you mean 'model_id'", msg)
        self.assertIn("creo_get_job", msg)

    # --- P3-4: compact truncation warning & truncated_fields ---
    def test_compact_budget_emits_truncation_warning_and_fields(self):
        summary = {
            "job_id": "c" * 32,
            "status": "succeeded",
            "result": {
                "operations": [
                    {
                        "index": 0,
                        "op": "sketch",
                        "label": "sk_big",
                        "status": "succeeded",
                        "huge_blob": "y" * 40000,
                    }
                ]
            },
        }
        bounded = enforce_compact_budget(summary, budget=4096)
        op0 = bounded["result"]["operations"][0]
        self.assertTrue(op0["detail_truncated"])
        self.assertIn("huge_blob", op0["truncated_fields"])
        self.assertIn("truncation_warning", op0)
        self.assertIn("operations_result[i]", op0["truncation_warning"])

    # --- P3-5: archive failed revision=0 models ---
    def test_archive_failed_model_allowed(self):
        model_id = "d" * 32
        with tempfile.TemporaryDirectory() as tmp:
            models_root = Path(tmp) / "models"
            model_dir = models_root / model_id
            model_dir.mkdir(parents=True)
            record = {
                "model_id": model_id,
                "model_name": "p04_probe_failed",
                "status": "failed",
                "revision": 0,
                "part_file": None,
                "part_sha256": None,
            }
            (model_dir / "model.json").write_text(json.dumps(record), encoding="utf-8")
            with mock.patch("creo_mechdog.model_archive.bridge.toolkit_lock"):
                res = model_archive.set_archived(
                    model_id,
                    archived=True,
                    reason="cleanup failed probe",
                    models_root=models_root,
                )
            self.assertTrue(res["archived"])
            self.assertTrue(res["changed"])
            self.assertEqual(res["status"], "failed")


if __name__ == "__main__":
    unittest.main()
