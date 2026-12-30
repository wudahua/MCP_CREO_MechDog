"""Contract and evidence checks for merged seam reads."""

import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import job_projection, operation_results, schema
from creo_mechdog.surface_ops import SurfaceQualityInspectOp

PLANE = {"origin": [0, 0, 0], "normal": [1, 0, 0]}
EDGE = {"kind": "edge", "id": 11}
FACE = {"kind": "surface", "id": 12}


def specimen():
    jet = {"du": [1, 0, 0], "dv": [0, 1, 0], "duu": [0, 0, 0], "duv": [0, 0, 0], "dvv": [0, 0, 0]}
    rows = [
        dict(
            t_self=i / 4,
            paired=True,
            side_a_valid=True,
            side_b_valid=True,
            point_self_mm=[0, i, 0],
            point_other_mm=[0, i, 0],
            angle_deg=0,
            gap_mm=0,
            jet_self=deepcopy(jet),
            jet_other=deepcopy(jet),
        )
        for i in range(5)
    ]
    return dict(
        op="surface_quality_inspect",
        seam=dict(
            seam_mode="shared_edge",
            samples_total=5,
            samples_per_edge=5,
            position_samples=5,
            side_a_valid_samples=5,
            side_b_valid_samples=5,
            paired_samples=5,
            angle_samples=5,
            angle_failures=0,
            status=dict(
                available=True, scale_to_mm_known=True, gap_available=True, angle_available=True
            ),
            max_gap_mm=0,
            max_normal_angle_deg=0,
            tolerance_mm=0.01,
            angle_tolerance_deg=0.1,
            curvature_tolerance_per_mm=0.005,
            samples=rows,
        ),
    )


class MergedTests(unittest.TestCase):
    def test_targets(self):
        for opts in (
            dict(shared_edge=EDGE),
            dict(seam_plane=PLANE, seam_faces=[FACE]),
            dict(seam_plane=PLANE, seam_quilt=dict(kind="quilt_alias", alias="outer_q")),
        ):
            schema.validate_operations([dict(op="surface_quality_inspect", **opts)])
        for opts in (
            dict(shared_edge=EDGE, edges=[EDGE, dict(EDGE, id=42)]),
            dict(shared_edge=EDGE, seam_plane=PLANE, seam_faces=[FACE]),
            dict(seam_plane=PLANE),
            dict(seam_faces=[FACE], faces=[FACE]),
            dict(seam_plane=dict(PLANE, normal=[0, 0, 0]), seam_faces=[FACE]),
            dict(seam_plane=PLANE, seam_faces=[FACE, FACE]),
            dict(shared_edge=FACE),
            dict(seam_plane=PLANE, seam_faces=[FACE], seam_quilt=dict(kind="quilt", id=42)),
        ):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                SurfaceQualityInspectOp(op="surface_quality_inspect", **opts)

    def test_readouts(self):
        for include in (True, False):
            data = operation_results.surface_quality_readout(specimen(), include)
            s = job_projection.compact_operation(data)["seam"]
            self.assertNotIn("samples", s)
            self.assertEqual(s["curvature_samples"], 5)
            self.assertEqual(s["sampled_g2"]["status"], "passed")
            self.assertEqual(s["sampled_g2"]["max_abs_curvature_diff_per_mm"], 0)
            self.assertIn("worst_station", s["sampled_g2"])
            self.assertEqual("samples" in data["seam"], include)

    def test_missing(self):
        for key in ("position_samples", "angle_samples", "side_b_valid_samples", "paired_samples"):
            data = specimen()
            data["seam"][key] = 4
            s = operation_results.surface_quality_readout(data)["seam"]
            for k in ("sampled_g1", "sampled_g2"):
                self.assertEqual(s[k]["status"], "incomplete")
                self.assertTrue(s[k]["reasons"])
        data = specimen()
        data["seam"]["samples"][1]["jet_self"] = None
        s = operation_results.surface_quality_readout(data)["seam"]
        self.assertEqual(s["curvature_samples"], 4)
        self.assertEqual(s["sampled_g2"]["status"], "incomplete")

    def test_jump_and_fold(self):
        d = specimen()
        for r in d["seam"]["samples"]:
            r["jet_other"]["duu"][2] = 0.05
        s = operation_results.surface_quality_readout(d)["seam"]
        self.assertEqual(s["sampled_g1"]["status"], "passed")
        self.assertEqual(s["sampled_g2"]["status"], "failed")
        self.assertAlmostEqual(s["sampled_g2"]["max_abs_curvature_diff_per_mm"], 0.05)
        d["seam"]["samples"][0]["angle_deg"] = 30
        d["seam"]["max_normal_angle_deg"] = 30
        s = operation_results.surface_quality_readout(d)["seam"]
        self.assertEqual(s["sampled_g1"]["status"], "failed")
        self.assertIsNone(s["sampled_g2"]["max_abs_curvature_diff_per_mm"])


class PublicTests(unittest.IsolatedAsyncioTestCase):
    async def test_offline_excludes_live_targets(self):
        from mcp.server.mcpserver.exceptions import ToolError

        from creo_mechdog import server

        with self.assertRaisesRegex(ToolError, "offline_g2_snapshot"):
            await server.creo_inspect_surface_quality(
                "m", shared_edge=EDGE, offline_g2_snapshot={"model_id": "m"}
            )

    async def test_native_open_edge_rejection_is_not_retried(self):
        from creo_mechdog import generic_bridge as g

        refused = dict(
            status="failed",
            message="shared_edge requires two distinct adjacent faces; use edges for open boundaries",
        )
        with (
            patch.object(g, "submit", return_value={"job_id": "j"}) as submit,
            patch.object(g.bridge, "job_path", return_value=Path("unused")),
            patch.object(Path, "exists", return_value=True),
            patch.object(g.bridge, "read_json", return_value=refused),
        ):
            with self.assertRaisesRegex(RuntimeError, "use edges for open boundaries"):
                g.inspect_surface_quality("m", shared_edge=EDGE)
        submit.assert_called_once()
        self.assertTrue(submit.call_args.kwargs["readonly"])
        self.assertEqual(submit.call_args.args[0][0]["shared_edge"], EDGE)
