"""Regression tests for v0.147.0 source-ZIP packaging and 8Bar_Elevator feedback fixes."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import endpoint_welding, generic_bridge, server
from creo_mechdog.crosscad.mate_map import compile_assembly_mates, validate_mate_anchor
from creo_mechdog.results.model_summary import model_summary

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import package as pkg_tool  # noqa: E402


class TestMateMapCircleAnchor(unittest.TestCase):
    def test_validate_circle_anchor_for_coincident_and_concentric(self) -> None:
        anchor = {
            "kind": "circle",
            "near": [0.01, 0.02, 0.005],
            "dir": [0.0, 0.0, 1.0],
            "radius": 0.002,
        }
        for mtype in ("coincident", "concentric"):
            ref, meta, gap = validate_mate_anchor(
                anchor, node_id="m1", mate_type=mtype, role="assembly_reference"
            )
            self.assertIsNone(gap)
            self.assertIsNotNone(ref)
            self.assertIsNotNone(meta)
            assert ref is not None and meta is not None
            self.assertEqual(ref["kind"], "geometry_selector")
            self.assertEqual(ref["target"], "surface")
            self.assertEqual(ref["coaxial"], "any")
            self.assertAlmostEqual(ref["radius_mm"], 2.0)
            self.assertEqual(ref["center_mm"], [10.0, 20.0, 5.0])
            self.assertNotIn("points_mm", ref)
            self.assertEqual(meta["kind"], "circle")

    def test_validate_circle_anchor_rejects_unsupported_mate_and_missing_radius(self) -> None:
        anchor = {"kind": "circle", "near": [0.01, 0.0, 0.0], "dir": [0, 0, 1], "radius": 0.002}
        ref, _meta, gap = validate_mate_anchor(
            anchor, node_id="m2", mate_type="distance", role="assembly_reference"
        )
        self.assertIsNone(ref)
        self.assertIsNotNone(gap)
        assert gap is not None
        self.assertEqual(gap["reason_code"], "UNSUPPORTED_ANCHOR_KIND")

        bad_anchor = {"kind": "circle", "near": [0.01, 0.0, 0.0], "dir": [0, 0, 1]}
        ref2, _meta2, gap2 = validate_mate_anchor(
            bad_anchor, node_id="m3", mate_type="coincident", role="component_reference"
        )
        self.assertIsNone(ref2)
        self.assertIsNotNone(gap2)
        assert gap2 is not None
        self.assertEqual(gap2["reason_code"], "MISSING_CYLINDER_ANCHOR")

    def test_compile_coincident_circle_circle_as_insert(self) -> None:
        ir = {
            "nodes": [
                {
                    "id": "m_circle",
                    "type": "mate",
                    "mate_type": "coincident",
                    "sides": [
                        {
                            "component": "base",
                            "anchor": {
                                "kind": "circle",
                                "near": [0.01, 0.0, 0.0],
                                "dir": [0, 0, 1],
                                "radius": 0.002,
                            },
                        },
                        {
                            "component": "arm",
                            "anchor": {
                                "kind": "circle",
                                "near": [0.0, 0.0, 0.003],
                                "dir": [0, 0, 1],
                                "radius": 0.002,
                            },
                        },
                    ],
                }
            ]
        }
        plans = [
            {
                "label": "base",
                "grounded": True,
                "translation": [0, 0, 0],
                "rotation_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            },
            {
                "label": "arm",
                "grounded": False,
                "translation": [10, 0, -3],
                "rotation_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            },
        ]
        res = compile_assembly_mates(ir, plans)
        self.assertEqual(res.mate_gaps, [])
        arm_constraints = res.component_stages.get(1, {}).get("arm", [])
        self.assertEqual(len(arm_constraints), 1)
        self.assertEqual(arm_constraints[0]["type"], "insert")
        self.assertEqual(arm_constraints[0]["assembly_reference"]["coaxial"], "any")
        self.assertEqual(arm_constraints[0]["component_reference"]["coaxial"], "any")

    def test_compile_coincident_circle_plane_is_rejected_not_downgraded(self) -> None:
        ir = {
            "nodes": [
                {
                    "id": "m_mixed",
                    "type": "mate",
                    "mate_type": "coincident",
                    "sides": [
                        {
                            "component": "base",
                            "anchor": {
                                "kind": "circle",
                                "near": [0.01, 0.0, 0.0],
                                "dir": [0, 0, 1],
                                "radius": 0.002,
                            },
                        },
                        {
                            "component": "arm",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.01, 0.0, 0.0],
                                "dir": [0, 0, 1],
                            },
                        },
                    ],
                }
            ]
        }
        plans = [
            {
                "label": "base",
                "grounded": True,
                "translation": [0, 0, 0],
                "rotation_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            },
            {
                "label": "arm",
                "grounded": False,
                "translation": [0, 0, 0],
                "rotation_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            },
        ]
        res = compile_assembly_mates(ir, plans)
        self.assertEqual(len(res.mate_gaps), 1)
        self.assertEqual(res.mate_gaps[0]["reason_code"], "UNSUPPORTED_ANCHOR_KIND")


class TestExecutePlanDryRun(unittest.TestCase):
    def test_execute_plan_dry_run_valid_and_invalid(self) -> None:
        valid_ops = [
            {
                "op": "sketch",
                "label": "sk1",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r1", "min": [0, 0], "max": [10, 10]}],
            },
            {"op": "extrude", "label": "b1", "sketch": "sk1", "depth": 5.0},
        ]
        res = generic_bridge.dry_run_plan(valid_ops)
        self.assertTrue(res["dry_run"])
        self.assertFalse(res["native_called"])
        self.assertTrue(res["valid"])
        self.assertEqual(res["status"], "dry_run_ok")

        bad_ops = [{"op": "extrude", "label": "b1", "sketch": "missing_sk", "depth": 5.0}]
        res_bad = generic_bridge.dry_run_plan(bad_ops)
        self.assertTrue(res_bad["dry_run"])
        self.assertFalse(res_bad["native_called"])
        self.assertFalse(res_bad["valid"])
        self.assertEqual(res_bad["status"], "dry_run_failed")
        self.assertTrue(res_bad["errors"])

    def test_offline_surface_selector_reports_bbox_overflow(self) -> None:
        surfaces = [
            {
                "id": 93,
                "type": "plane",
                "normal": [1.0, 0.0, 0.0],
                "origin_mm": [-11.5885971, 120.0, 0.0],
                "bbox_mm": [[-11.5885971, 100.0, -1.5], [-11.5885971, 140.0, 1.5]],
            }
        ]
        selector = {
            "kind": "geometry_selector",
            "target": "surface",
            "axis": [1.0, 0.0, 0.0],
            "points_mm": [[-11.5885971, 120.0, 2.0]],
            "tolerance_mm": 0.01,
        }
        outcome = generic_bridge._match_surface_selector_offline(selector, surfaces)
        self.assertFalse(outcome["matched"])
        self.assertEqual(len(outcome["bbox_rejected_surfaces"]), 1)
        self.assertEqual(outcome["bbox_rejected_surfaces"][0]["id"], 93)
        self.assertAlmostEqual(outcome["bbox_rejected_surfaces"][0]["bbox_overflow_mm"], 0.5)


class TestEndpointWeldingArcDriftWarning(unittest.TestCase):
    def test_degenerate_segment_between_arcs_emits_arc_drift_warning(self) -> None:
        entities = [
            {
                "type": "arc",
                "name": "a1",
                "center": [0.0, 0.0],
                "radius": 4.0,
                "start_angle": 0.0,
                "end_angle": 90.0,
                "start": [4.0, 0.0],
                "end": [0.0, 4.0],
                "direction": "ccw",
            },
            {
                "type": "line",
                "name": "e_degen",
                "start": [0.0, 4.0],
                "end": [0.0, 4.002],
            },
            {
                "type": "arc",
                "name": "a2",
                "center": [0.0, 0.0],
                "radius": 4.002,
                "start_angle": 90.0,
                "end_angle": 180.0,
                "start": [0.0, 4.002],
                "end": [-4.002, 0.0],
                "direction": "ccw",
            },
            {
                "type": "line",
                "name": "l_close",
                "start": [-4.002, 0.0],
                "end": [4.0, 0.0],
            },
        ]
        ops = [{"op": "sketch", "label": "sk1", "plane": "XY", "entities": entities}]
        out = endpoint_welding.prepare_operations(ops)
        repair = out[0].get("degenerate_segment_repair")
        self.assertIsInstance(repair, dict)
        assert isinstance(repair, dict)
        self.assertTrue(repair["applied"])
        self.assertTrue(repair["arc_drift_warning"])
        self.assertGreater(repair["max_arc_residual_mm"], 0.001)
        warnings = out[0].get("sketch_warnings") or []
        self.assertTrue(any(w.get("arc_drift_warning") is True for w in warnings))


class TestModelSummaryLastWriteJob(unittest.TestCase):
    def test_model_summary_exposes_last_write_and_read_jobs(self) -> None:
        summary = model_summary(
            {
                "model_id": "m1",
                "model_name": "part1",
                "model_type": "part",
                "status": "ready",
                "revision": 2,
                "last_job": "read_job_999",
                "last_write_job": "build_job_111",
                "last_read_job": "read_job_999",
            }
        )
        self.assertEqual(summary["last_job"], "read_job_999")
        self.assertEqual(summary["last_write_job"], "build_job_111")
        self.assertEqual(summary["last_read_job"], "read_job_999")


class TestPackageImportClosureGate(unittest.TestCase):
    def test_import_closure_catches_missing_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            unit_dir = root / "tests" / "unit"
            unit_dir.mkdir(parents=True)
            (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
            (unit_dir / "__init__.py").write_text("", encoding="utf-8")
            (unit_dir / "test_broken_import.py").write_text(
                "import examples.nonexistent_helper_module\n", encoding="utf-8"
            )
            env = dict(os.environ)
            env["PYTHONPATH"] = str(root)
            problems = pkg_tool._check_unit_import_closure(root, env, "stub.zip")
            self.assertEqual(len(problems), 1)
            self.assertIn("ModuleNotFoundError", problems[0])


if __name__ == "__main__":
    unittest.main()
