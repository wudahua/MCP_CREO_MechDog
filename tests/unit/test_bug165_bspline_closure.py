"""Unit tests for BUG-165: multi-entity B-spline shared-vertex merging & closure diagnostics."""

from __future__ import annotations

import copy
import math
import unittest

from creo_mechdog.bspline_periodic import periodic_bspline_to_clamped
from creo_mechdog.endpoint_welding import (
    annotate_result,
    prepare_operations,
    unify_bspline_shared_vertices,
)


class Bug165BsplineClosureTests(unittest.TestCase):
    def test_two_bsplines_microgap_unified_to_shared_vertices(self) -> None:
        entities = [
            {
                "type": "b_spline",
                "name": "bs_top",
                "degree": 3,
                "control_points": [[0.0, 0.0], [10.0, 8.0], [20.0, 8.0], [30.0, 0.0]],
            },
            {
                "type": "b_spline",
                "name": "bs_bot",
                "degree": 3,
                "control_points": [
                    [30.0004, 0.0002],
                    [20.0, -8.0],
                    [10.0, -8.0],
                    [-0.0003, 0.0001],
                ],
            },
        ]
        repaired, receipt = unify_bspline_shared_vertices(
            entities, tolerance_mm=1e-3, max_move_mm=1e-3
        )
        self.assertTrue(receipt["applied"])
        self.assertEqual(receipt["merged_cluster_count"], 2)
        self.assertEqual(receipt["skipped"], [])
        self.assertEqual(repaired[0]["control_points"][0], repaired[1]["control_points"][-1])
        self.assertEqual(repaired[0]["control_points"][-1], repaired[1]["control_points"][0])
        self.assertLessEqual(receipt["max_shift_mm"], 1e-3)

    def test_bspline_line_arc_loop_anchors_to_arc_without_disturbing_circle(self) -> None:
        entities = [
            {
                "type": "arc",
                "name": "a1",
                "center": [0.0, 0.0],
                "radius": 10.0,
                "start_angle": 0.0,
                "end_angle": 90.0,
                "dir": 1,
            },
            {
                "type": "b_spline",
                "name": "bs1",
                "degree": 2,
                "control_points": [[0.0002, 10.0003], [-6.0, 6.0], [-10.0, 0.0]],
            },
            {
                "type": "line",
                "name": "l1",
                "start": [-10.0001, -0.0002],
                "end": [10.0002, -0.0001],
            },
        ]
        repaired, receipt = unify_bspline_shared_vertices(
            entities, tolerance_mm=1e-3, max_move_mm=1e-3
        )
        self.assertTrue(receipt["applied"])
        # Arc geometry is untouched
        self.assertEqual(repaired[0]["center"], [0.0, 0.0])
        self.assertEqual(repaired[0]["radius"], 10.0)
        # B-spline start snapped exactly onto arc end (0, 10)
        self.assertAlmostEqual(repaired[1]["control_points"][0][0], 0.0, places=9)
        self.assertAlmostEqual(repaired[1]["control_points"][0][1], 10.0, places=9)
        # B-spline end and line start unified identically
        self.assertEqual(repaired[1]["control_points"][-1], repaired[2]["start"])

    def test_self_closing_bspline_and_periodic_compat(self) -> None:
        cpts, knots, _w, _dom = periodic_bspline_to_clamped(
            [[10.0, 0.0], [0.0, 8.0], [-10.0, 0.0], [0.0, -8.0]], degree=3
        )
        # Introduce tiny floating-point closure seam
        cpts[-1] = [cpts[0][0] + 2e-4, cpts[0][1] - 1e-4]
        entities = [
            {
                "type": "b_spline",
                "name": "bs_loop",
                "degree": 3,
                "control_points": cpts,
                "knots": knots,
            }
        ]
        repaired, receipt = unify_bspline_shared_vertices(
            entities, tolerance_mm=1e-3, max_move_mm=1e-3
        )
        self.assertTrue(receipt["applied"])
        self.assertEqual(receipt["self_closed_entities"], ["bs_loop"])
        self.assertEqual(
            repaired[0]["control_points"][0],
            repaired[0]["control_points"][-1],
        )

    def test_over_bound_gap_skipped_with_diagnostic(self) -> None:
        entities = [
            {
                "type": "b_spline",
                "name": "bs1",
                "degree": 2,
                "control_points": [[0.0, 0.0], [5.0, 5.0], [10.0, 0.0]],
            },
            {
                "type": "line",
                "name": "l1",
                "start": [10.0008, 0.0],
                "end": [0.0, 0.0],
            },
        ]
        orig = copy.deepcopy(entities)
        repaired, receipt = unify_bspline_shared_vertices(
            entities, tolerance_mm=1e-3, max_move_mm=1e-4
        )
        self.assertFalse(receipt["applied"])
        self.assertEqual(len(receipt["skipped"]), 1)
        self.assertEqual(receipt["skipped"][0]["reason"], "max_move_exceeded")
        self.assertIn("max_endpoint_move_mm", receipt["skipped"][0]["hint"])
        self.assertEqual(repaired, orig)

    def test_prepare_operations_and_annotate_result_publish_receipt(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk_bs",
                "plane": "FRONT",
                "entities": [
                    {
                        "type": "b_spline",
                        "name": "bs1",
                        "degree": 2,
                        "control_points": [[0.0, 0.0], [5.0, 6.0], [10.0, 0.0]],
                    },
                    {
                        "type": "b_spline",
                        "name": "bs2",
                        "degree": 2,
                        "control_points": [[10.0002, 0.0], [5.0, -6.0], [-0.0002, 0.0]],
                    },
                ],
            }
        ]
        prepare_operations(ops)
        self.assertIn("bspline_vertex_merge", ops[0])
        self.assertTrue(ops[0]["bspline_vertex_merge"]["applied"])
        self.assertEqual(
            ops[0]["entities"][0]["control_points"][-1],
            ops[0]["entities"][1]["control_points"][0],
        )
        result = {"operations": [{"index": 0, "op": "sketch"}]}
        annotate_result(result, ops)
        self.assertIn("bspline_vertex_merge", result["operations"][0])
        self.assertTrue(
            math.isclose(
                result["operations"][0]["bspline_vertex_merge"]["max_shift_mm"],
                0.0001,
                rel_tol=1e-6,
            )
        )


if __name__ == "__main__":
    unittest.main()
