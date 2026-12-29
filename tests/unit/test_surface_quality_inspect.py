"""FEAT-099: offline tests for creo_inspect_surface_quality and open-edge frames."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import unittest
from pathlib import Path

from creo_mechdog import capabilities, operation_results, server
from creo_mechdog.schema import OPERATIONS
from creo_mechdog.surface_ops import SurfaceQualityInspectOp

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "tests" / "native" / "test_surface_quality_core.cpp"


class SurfaceQualityCoreNativeTests(unittest.TestCase):
    def test_offline_geometry_core_passes_all_specimens(self):
        if os.name != "nt" or not (ROOT / "config.json").exists():
            self.skipTest("local Windows compiler configuration not available")
        from creo_mechdog.build_support import compiler_setup_script

        directory = ROOT / "build" / "surface_quality_core_test"
        directory.mkdir(parents=True, exist_ok=True)
        settings = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
        exe = directory / "sq_core.exe"
        batch = directory / "build.cmd"
        batch.write_text(
            "@echo off\n"
            + compiler_setup_script(settings)
            + f'\ncl /nologo /std:c++17 /EHsc /utf-8 /Fo:"{directory / "sq_core.obj"}" '
            + f'/Fe:"{exe}" "{HARNESS}"\nexit /b %errorlevel%\n',
            encoding="utf-8",
        )
        built = subprocess.run(
            ["cmd.exe", "/d", "/c", str(batch)],
            cwd=directory,
            capture_output=True,
            timeout=300,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.assertEqual(
            built.returncode, 0, (built.stdout + built.stderr).decode(errors="replace")
        )
        ran = subprocess.run(
            [str(exe)], capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(
            ran.returncode,
            0,
            (ran.stdout + ran.stderr).decode(errors="replace"),
        )


class SurfaceQualitySchemaTests(unittest.TestCase):
    def test_accepts_online_g2_tolerances(self):
        ok = OPERATIONS.validate_python(
            [
                {
                    "op": "surface_quality_inspect",
                    "edges": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 20}],
                    "curvature_tolerance_per_mm": 0.001,
                    "relative_epsilon_per_mm": 1e-9,
                }
            ]
        )
        self.assertEqual(ok[0].curvature_tolerance_per_mm, 0.001)
        self.assertEqual(ok[0].relative_epsilon_per_mm, 1e-9)
        for field in ("curvature_tolerance_per_mm", "relative_epsilon_per_mm"):
            for value in (0.0, -1.0, float("nan"), float("inf")):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        OPERATIONS.validate_python(
                            [
                                {
                                    "op": "surface_quality_inspect",
                                    "faces": [{"kind": "surface", "id": 1}],
                                    field: value,
                                }
                            ]
                        )

    def test_normalizes_pull_direction_and_validates_surface_analysis_bounds(self):
        ok = OPERATIONS.validate_python(
            [
                {
                    "op": "surface_quality_inspect",
                    "faces": [{"kind": "surface", "id": 30}],
                    "pull_direction": [0, 0, 2],
                    "draft_tolerance_deg": 1.5,
                    "wall_thickness_mm": 2.0,
                    "curvature_epsilon_per_mm": 1e-9,
                }
            ]
        )[0]
        self.assertEqual(ok.pull_direction, [0.0, 0.0, 1.0])
        self.assertEqual(ok.draft_tolerance_deg, 1.5)
        self.assertEqual(ok.wall_thickness_mm, 2.0)
        for bad in (
            {"pull_direction": [0, 0, 0]},
            {"pull_direction": [0, 0, float("nan")]},
            {"pull_direction": [0, 0]},
            {"draft_tolerance_deg": -0.1},
            {"wall_thickness_mm": 0},
            {"curvature_epsilon_per_mm": 0},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    OPERATIONS.validate_python(
                        [
                            {
                                "op": "surface_quality_inspect",
                                "faces": [{"kind": "surface", "id": 1}],
                                **bad,
                            }
                        ]
                    )

    def test_requires_edges_or_faces(self):
        with self.assertRaises(ValueError):
            SurfaceQualityInspectOp(op="surface_quality_inspect")

    def test_validates_two_distinct_edges_and_bounds(self):
        ok = OPERATIONS.validate_python(
            [
                {
                    "op": "surface_quality_inspect",
                    "edges": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 20}],
                    "faces": [{"kind": "surface", "id": 30}],
                }
            ]
        )
        self.assertEqual(len(ok), 1)
        for bad in (
            {"op": "surface_quality_inspect", "edges": [{"kind": "edge", "id": 10}]},
            {
                "op": "surface_quality_inspect",
                "edges": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 10}],
            },
            {
                "op": "surface_quality_inspect",
                "edges": [{"kind": "surface", "id": 10}, {"kind": "edge", "id": 20}],
            },
            {
                "op": "surface_quality_inspect",
                "faces": [{"kind": "surface", "id": 1}, {"kind": "surface", "id": 1}],
            },
            {
                "op": "surface_quality_inspect",
                "faces": [{"kind": "surface", "id": 1}],
                "edge_samples": 3,
            },
            {
                "op": "surface_quality_inspect",
                "faces": [{"kind": "surface", "id": 1}],
                "smoothness_density": 99,
            },
            {
                "op": "surface_quality_inspect",
                "faces": [{"kind": "surface", "id": 1}],
                "tolerance_mm": 0.5,
                "gap_search_mm": 0.1,
            },
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    OPERATIONS.validate_python([bad])


class SurfaceQualityProjectionTests(unittest.TestCase):
    def _sample_receipt(self, *, scale_known: bool = True) -> dict:
        status = {
            "available": True,
            "reason": None,
            "query_code": 0,
            "scale_to_mm_known": scale_known,
            "unit_name": "mm" if scale_known else None,
            "gap_available": True,
            "angle_available": True,
        }
        sm_status = {
            "available": True,
            "reason": None,
            "query_code": 0,
            "scale_to_mm_known": scale_known,
            "unit_name": "mm" if scale_known else None,
        }
        return {
            "op": "surface_quality_inspect",
            "unit_name": "mm" if scale_known else None,
            "length_scale_to_mm": 1.0 if scale_known else None,
            "seam": {
                "edge_ids": [10, 20],
                "status": status,
                "state": "gap",
                "max_gap_mm": 0.5,
                "worst_gap_mm": {"gap_mm": 0.5, "midpoint_mm": [50.0, 0.25, 0.0]},
                "max_normal_angle_deg": 0.0,
                "worst_angle": {"angle_deg": 0.0, "midpoint_mm": [0.0, 0.0, 0.0]},
                "samples": [{"edge_id": 10, "t_self": 0.0, "paired": True, "gap_mm": 0.1}],
            },
            "smoothness": {
                "status": sm_status,
                "all_smooth": False,
                "normal_convention": "kernel_surface_normal",
                "pull_direction": [0.0, 0.0, 1.0],
                "faces": [
                    {
                        "surface_id": 30,
                        "status": sm_status,
                        "smooth": False,
                        "curvature": {
                            "min_gaussian_k_per_mm2": -0.01,
                            "max_gaussian_k_per_mm2": 0.02,
                            "min_mean_h_per_mm": -0.1,
                            "max_mean_h_per_mm": 0.2,
                            "sign_changes": [{"metric": "gaussian_k", "midpoint_mm": [1, 2, 3]}],
                        },
                        "local_min_concave_radius_mm": 2.25,
                        "local_min_concave_radius_point_mm": [50.0, 30.0, 0.5],
                        "local_thicken_risk_level": "warning",
                        "draft": {
                            "available": True,
                            "min_angle_deg": -3.0,
                            "max_angle_deg": 45.0,
                            "negative_samples": 2,
                            "below_tolerance_samples": 4,
                            "worst": {"angle_deg": -3.0, "point_mm": [50.0, 30.0, 0.5]},
                        },
                        "max_abs_curvature_per_mm": 0.02,
                        "max_jump_per_mm": 0.015,
                        "median_jump_per_mm": 0.0,
                        "threshold_used_per_mm": 0.005,
                        "flagged_pairs": 2,
                        "flagged_samples": 3,
                        "hotspots": [{"point_mm": [50.0, 30.0, 0.5], "jump_per_mm": 0.015}],
                        "samples": [{"iu": 0, "iv": 0, "kmax_per_mm": 0.02, "kmin_per_mm": 0.0}],
                    }
                ],
            },
        }

    def test_unknown_unit_scale_nulls_mm_and_curvature_values(self):
        cleaned = operation_results.normalize_surface_quality(
            self._sample_receipt(scale_known=False)
        )
        self.assertIsNone(cleaned["seam"]["max_gap_mm"])
        self.assertIsNone(cleaned["seam"]["worst_gap_mm"])
        self.assertIsNone(cleaned["seam"]["max_normal_angle_deg"])
        self.assertIsNone(cleaned["smoothness"]["all_smooth"])
        face = cleaned["smoothness"]["faces"][0]
        self.assertIsNone(face["max_abs_curvature_per_mm"])
        self.assertIsNone(face["curvature"])
        self.assertIsNone(face["local_min_concave_radius_mm"])
        self.assertIsNone(face["local_min_concave_radius_point_mm"])
        self.assertIsNone(face["local_thicken_risk_level"])
        self.assertIsNone(face["draft"])
        self.assertIsNone(face["smooth"])
        self.assertEqual(face["hotspots"], [])

    def test_online_g2_is_assessed_from_native_jets(self):
        from tests.unit.test_seam_g2 import graph, receipt

        payload = receipt()
        payload["seam"].update(
            curvature_tolerance_per_mm=0.05,
            relative_epsilon_per_mm=1e-9,
        )
        payload["seam"]["samples"][2]["jet_other"] = graph(yy=0.05)
        cleaned = operation_results.normalize_surface_quality(payload)
        g2 = cleaned["seam"]["sampled_g2"]
        self.assertEqual(g2["status"], "passed")
        self.assertAlmostEqual(g2["max_abs_curvature_diff_per_mm"], 0.05)
        self.assertAlmostEqual(g2["relative_curvature_diff_at_worst"], 1.0)
        self.assertEqual(g2["worst_station"]["point_mm"], [0.5, 0, 0])

        payload["seam"]["status"]["scale_to_mm_known"] = False
        unknown = operation_results.normalize_surface_quality(payload)["seam"]["sampled_g2"]
        self.assertEqual(unknown["status"], "incomplete")
        self.assertIsNone(unknown["max_abs_curvature_diff_per_mm"])
        self.assertIsNone(unknown["relative_curvature_diff_at_worst"])
        self.assertIsNone(unknown["worst_station"])

    def test_readout_omits_samples_by_default_and_keeps_them_on_request(self):
        receipt = self._sample_receipt()
        compact = operation_results.surface_quality_readout(copy.deepcopy(receipt), False)
        self.assertFalse(compact["samples_included"])
        self.assertEqual(compact["omitted_sample_count"], 2)
        self.assertNotIn("samples", compact["seam"])
        self.assertEqual(compact["seam"]["samples_omitted"], 1)
        self.assertNotIn("samples", compact["smoothness"]["faces"][0])
        self.assertEqual(compact["smoothness"]["faces"][0]["samples_omitted"], 1)

        full = operation_results.surface_quality_readout(copy.deepcopy(receipt), True)
        self.assertTrue(full["samples_included"])
        self.assertEqual(full["omitted_sample_count"], 0)
        self.assertEqual(len(full["seam"]["samples"]), 1)
        self.assertEqual(len(full["smoothness"]["faces"][0]["samples"]), 1)

    def test_open_edge_frame_fields_respect_unit_scale(self):
        rec = {
            "edge_id": 10,
            "surface_id": 30,
            "quilt_id": 1,
            "length_mm": 40.0,
            "endpoints_mm": [[0.0, 0.0, 0.0], [40.0, 0.0, 0.0]],
            "midpoint_mm": [20.0, 0.0, 0.0],
            "normal": [0.0, 0.0, 1.0],
            "inward_direction": [0.0, 1.0, 0.0],
        }
        scaled = operation_results._normalize_open_edge_record(copy.deepcopy(rec), True)
        self.assertEqual(scaled["midpoint_mm"], [20.0, 0.0, 0.0])
        self.assertEqual(scaled["normal"], [0.0, 0.0, 1.0])
        self.assertEqual(scaled["inward_direction"], [0.0, 1.0, 0.0])

        unscaled = operation_results._normalize_open_edge_record(copy.deepcopy(rec), False)
        self.assertIsNone(unscaled["midpoint_mm"])
        self.assertEqual(unscaled["normal"], [0.0, 0.0, 1.0])
        self.assertEqual(unscaled["inward_direction"], [0.0, 1.0, 0.0])


class SurfaceQualityPublicSurfaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_tool_and_capabilities_registered(self):
        tools = {tool.name: tool for tool in await server.mcp.list_tools()}
        self.assertIn("creo_inspect_surface_quality", tools)
        self.assertIn("midpoint_mm", tools["creo_measure_surface_group"].description)
        self.assertIn("inward_direction", tools["creo_measure_surface_group"].description)
        self.assertIn("sampled_g2", tools["creo_inspect_surface_quality"].description)
        self.assertIn("relative_epsilon_per_mm", tools["creo_inspect_surface_quality"].description)
        description = tools["creo_inspect_surface_quality"].description
        self.assertIn("gaussian_k_per_mm2", description)
        self.assertIn("local_min_concave_radius_mm", description)
        self.assertIn("negative=undercut", description)
        self.assertIn("surface_quality_inspect", capabilities.REGISTERED_OPERATIONS)
        self.assertIn("surface_quality_inspect", capabilities.families())


if __name__ == "__main__":
    unittest.main()
