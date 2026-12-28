"""FEAT-100: offline schema, capability and MCP registration tests for spatial curves."""

from __future__ import annotations

import unittest

from creo_mechdog import capabilities, job_projection, server
from creo_mechdog.schema import OPERATIONS


class SpatialCurveSchemaTests(unittest.TestCase):
    def test_validates_three_spatial_curve_ops(self):
        ops = OPERATIONS.validate_python(
            [
                {
                    "op": "curve_from_points",
                    "label": "pt_crv",
                    "points": [[0.0, 0.0, 0.0], [10.0, 5.0, 2.0], [20.0, 0.0, 8.0]],
                    "closed": False,
                },
                {
                    "op": "curve_two_projections",
                    "label": "proj2_crv",
                    "first_sketch": "sk_front",
                    "second_sketch": "sk_side",
                },
                {
                    "op": "curve_from_surface_uv",
                    "label": "uv_crv",
                    "surface": {"kind": "surface", "id": 12},
                    "uv_points": [[0.1, 0.1], [0.5, 0.8], [0.9, 0.2]],
                },
            ]
        )
        self.assertEqual(len(ops), 3)

    def test_rejects_invalid_inputs(self):
        for bad in (
            {"op": "curve_from_points", "label": "pt_crv", "points": [[0.0, 0.0, 0.0]]},
            {
                "op": "curve_from_points",
                "label": "pt_closed_2",
                "points": [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]],
                "closed": True,
            },
            {
                "op": "curve_from_points",
                "label": "pt_closed_dup",
                "points": [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 0.0, 0.0]],
                "closed": True,
            },
            {
                "op": "curve_two_projections",
                "label": "proj2_crv",
                "first_sketch": "sk_a",
                "second_sketch": "sk_a",
            },
            {
                "op": "curve_from_surface_uv",
                "label": "uv_crv",
                "surface": {"kind": "quilt", "id": 1},
                "uv_points": [[0.0, 0.0], [1.0, 1.0]],
            },
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    OPERATIONS.validate_python([bad])

    def test_job_projection_and_capabilities_registered(self):
        for op in ("curve_from_points", "curve_two_projections", "curve_from_surface_uv"):
            self.assertIn(op, capabilities.REGISTERED_OPERATIONS)
            self.assertIn(op, job_projection._OPERATION_CRITERIA)
        self.assertIn("spatial_curves", capabilities.families())
        for key in (
            "closed_requested",
            "input_repeated_start",
            "endpoint_gap_mm",
            "closure_verified",
            "tangent_continuous",
            "endpoint_tangent_angle_deg",
            "implementation",
            "external_reference",
            "atb_linked",
        ):
            self.assertIn(key, job_projection.CURVE_FROM_POINTS_KEYS)
            self.assertIn(key, job_projection.CURVE_FROM_SURFACE_UV_KEYS)


class SpatialCurveMcpToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_tools_registered(self):
        tools = {tool.name: tool for tool in await server.mcp.list_tools()}
        self.assertIn("creo_curve_from_points", tools)
        self.assertIn("creo_curve_two_projections", tools)


if __name__ == "__main__":
    unittest.main()
