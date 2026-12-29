"""Geometric counterexamples and offline public entry points for FEAT-101."""

import asyncio
import json
import math
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import server
from creo_mechdog.seam_g2 import analyze_snapshot, compare_jets
from tests.unit.test_seam_g1 import seam

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/seam_g2/tangent_parabolic_strip.json"


def graph(xx=0, xy=0, yy=0):
    # z=(xx*x²+2xy*x*y+yy*y²)/2 at the origin. Also a cylinder's exact jet
    # on its contact generator when yy=1/R and xx=xy=0.
    return {
        "du": [1, 0, 0],
        "dv": [0, 1, 0],
        "duu": [0, 0, xx],
        "duv": [0, 0, xy],
        "dvv": [0, 0, yy],
    }


def receipt():
    s = seam()
    for r in s["samples"]:
        p = [r["t_self"], 0, 0]
        r.update(
            jet_self=graph(),
            jet_other=graph(),
            point_self_mm=p,
            point_other_mm=p,
            gap_mm=0,
            angle_deg=0,
        )
    s.update(max_gap_mm=0, max_normal_angle_deg=0)
    return {"seam": s}


class SeamG2(unittest.TestCase):
    def test_plane_cylinder_saddle_and_rotated_principal_directions(self):
        for a, b, expected in (
            (graph(), graph(yy=1 / 20), 0.05),
            (graph(yy=0.05), graph(yy=-0.05), 0.1),
            (graph(1, 0, -1), graph(-1, 0, 1), 2),
            (graph(), graph(xy=0.25), 0.25),
        ):
            self.assertAlmostEqual(compare_jets(a, b)[1], expected)

    def test_same_curvature_after_skew_scaling_and_uv_reversal(self):
        # Same graph reparameterized by x=3v+2u, y=u, with det(J)=-3.
        a = graph(1, 0.5, -2)
        b = {
            "du": [2, 1, 0],
            "dv": [3, 0, 0],
            "duu": [0, 0, 4],
            "duv": [0, 0, 7.5],
            "dvv": [0, 0, 9],
        }
        angle, jump = compare_jets(a, b)
        self.assertAlmostEqual(angle, 0)
        self.assertAlmostEqual(jump, 0)

    def test_tangent_plane_transport(self):
        a = graph(1, 0.5, 0)
        c, s = math.cos(0.002), math.sin(0.002)
        b = {k: [x, c * y - s * z, s * y + c * z] for k, (x, y, z) in a.items()}
        angle, jump = compare_jets(a, b)
        self.assertAlmostEqual(angle, math.degrees(0.002))
        self.assertAlmostEqual(jump, 0)

    def test_one_bad_station_threshold_equality_and_missing_evidence(self):
        payload = receipt()
        rows = payload["seam"]["samples"]
        rows[2]["jet_other"] = graph(yy=0.05)
        self.assertEqual(analyze_snapshot(payload, 0.05)["status"], "passed")
        result = analyze_snapshot(payload, 0.049)
        self.assertEqual(result["worst_station"]["t_self"], 0.5)
        self.assertEqual(result["status"], "failed")
        del rows[0]["jet_self"]
        self.assertEqual(analyze_snapshot(payload, 0.01)["status"], "failed")
        self.assertEqual(analyze_snapshot(payload, 0.05)["status"], "incomplete")
        rows[2]["jet_other"]["dv"] = [1, 0, 0]
        self.assertEqual(analyze_snapshot(payload, 0.01)["measured_stations"], 8)
        del payload["seam"]["samples"]
        self.assertEqual(analyze_snapshot(payload, 0.05)["status"], "incomplete")
        payload["seam"]["max_normal_angle_deg"] = 30
        self.assertEqual(analyze_snapshot(payload, 0.05)["status"], "failed")

    def test_patch_pair_reversal_contact_and_fold_back(self):
        data = json.loads(EXAMPLE.read_text())
        r = analyze_snapshot(data, 0.001)
        self.assertEqual(
            (r["status"], r["g1_status"], r["measured_stations"]), ("failed", "passed", 17)
        )
        self.assertAlmostEqual(r["max_jump_per_mm"], 0.05)
        b = data["patches"][1]
        b["reverse"] = True
        b["control_points_mm"].reverse()
        for row in b["control_points_mm"]:
            for pt in row:
                pt[2] = 0
        self.assertEqual(analyze_snapshot(data, 0.001)["status"], "passed")
        for row in b["control_points_mm"]:
            for pt in row:
                pt[1] *= -1
        self.assertEqual(analyze_snapshot(data, 0.001)["g1_status"], "failed")

    def test_absolute_curvature_difference_and_worst_point(self):
        payload = receipt()
        payload["seam"].update(
            curvature_tolerance_per_mm=0.05,
            relative_epsilon_per_mm=1e-9,
        )
        payload["seam"]["samples"][2]["jet_other"] = graph(yy=0.05)
        result = analyze_snapshot(payload, 0.05)
        self.assertEqual(result["status"], "passed")
        self.assertAlmostEqual(result["max_abs_curvature_diff_per_mm"], 0.05)
        self.assertAlmostEqual(result["max_jump_per_mm"], 0.05)
        self.assertAlmostEqual(result["relative_curvature_diff_at_worst"], 1.0)
        self.assertEqual(result["relative_epsilon_per_mm"], 1e-9)
        self.assertEqual(result["worst_station"]["point_mm"], [0.5, 0, 0])
        self.assertAlmostEqual(result["worst_station"]["abs_curvature_diff_per_mm"], 0.05)

    def test_relative_difference_uses_epsilon_near_a_plane(self):
        payload = receipt()
        payload["seam"]["relative_epsilon_per_mm"] = 1e-9
        for row in payload["seam"]["samples"]:
            row["jet_other"] = graph(yy=1e-12)
        result = analyze_snapshot(payload, 1.0)
        self.assertEqual(result["status"], "passed")
        self.assertAlmostEqual(result["max_abs_curvature_diff_per_mm"], 1e-12)
        self.assertAlmostEqual(result["relative_curvature_diff_at_worst"], 0.001)

    def test_public_tool_and_cli(self):
        data = json.loads(EXAMPLE.read_text())
        data.update(model_id="cover", curvature_tolerance_per_mm=0.001)
        with patch.object(
            server.general, "inspect_surface_quality", side_effect=AssertionError("live")
        ):
            reply = asyncio.run(
                server.creo_inspect_surface_quality("cover", offline_g2_snapshot=data)
            )
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "creo_mechdog.seam_g2",
                str(EXAMPLE),
                "--tolerance-per-mm",
                "0.001",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(run.returncode, 1)
        self.assertEqual(reply["sampled_g2"], json.loads(run.stdout))
        self.assertFalse(reply["live_verified"])

    def test_interior_peak_and_singular_surface(self):
        data = json.loads(EXAMPLE.read_text())
        for row, scale in zip(data["patches"][1]["control_points_mm"], (0, 4 / 3, 4 / 3, 0)):
            for point in row:
                point[2] *= scale
        result = analyze_snapshot(data, 0.001)
        self.assertAlmostEqual(result["max_jump_per_mm"], 0.05)
        self.assertEqual(result["worst_station"]["t_self"], 0.5)
        for row in data["patches"][1]["control_points_mm"]:
            for point in row:
                point[1:] = [0, 0]
        result = analyze_snapshot(data, 0.001)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["measured_stations"], 0)

    def test_invalid_mode_inputs_are_rejected_without_a_job(self):
        data = json.loads(EXAMPLE.read_text())
        for extra, tol in (({"stations": True}, 0.001), ({"seam": {}}, 0.001), ({}, float("nan"))):
            with self.assertRaises(ValueError):
                analyze_snapshot({**data, **extra}, tol)
        with self.assertRaisesRegex(server.ToolError, "model_id must match"):
            asyncio.run(
                server.creo_inspect_surface_quality(
                    "other", offline_g2_snapshot={"model_id": "cover"}
                )
            )
