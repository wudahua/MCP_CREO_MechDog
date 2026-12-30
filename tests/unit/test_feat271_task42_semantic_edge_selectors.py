"""FEAT-271 Task 4.2: Unit tests for specialized semantic edge-chain selectors.

Covers all 4 selectors (``open_loop_nearest``, ``shared_interface_edges``,
``facing_direction_edges``, ``bbox_slice_edges``):
- Positive resolution, chain stitching, direction & winding ordering
- Structured audit receipts (candidate_summary, resolved_edge_ids, chain_direction, disambiguation)
- Fail-Closed refusals: zero match, ties, un-disambiguated multiple matches, count mismatch,
  stale revision, model_id mismatch, invalid tolerance, ambiguous direction, branching topology,
  hardcoded integer edge_id/quilt_id rejection
- Integration with geometry_selectors, schema.validate_operations, SurfaceLoftOp, and references
"""

from __future__ import annotations

import math
import unittest
from typing import Any

from creo_mechdog import geometry_selectors, references, schema
from creo_mechdog.geometry_selectors import (
    BBOX_SLICE_EDGES_KIND,
    FACING_DIRECTION_EDGES_KIND,
    OPEN_LOOP_NEAREST_KIND,
    SEMANTIC_EDGE_SELECTOR_KINDS,
    SHARED_INTERFACE_EDGES_KIND,
    SemanticEdgeSelectorError,
    assert_plan_has_no_hardcoded_geometry_ids,
    is_semantic_edge_selector,
    resolve_plan_semantic_edge_selectors,
    resolve_semantic_edge_selector,
    validate_reference_list,
    validate_semantic_edge_selector,
)


def _sample_snapshot(revision: int = 5, model_id: str = "mdl_shell_001") -> dict[str, Any]:
    """Synthetic multi-quilt surface snapshot with open loops, interfaces, normals, and bbox."""
    return {
        "model_id": model_id,
        "revision": revision,
        "bounding_box_mm": {"min": [0.0, 0.0, 0.0], "max": [100.0, 60.0, 40.0]},
        "quilt_aliases": {
            "upper_shell": {"quilt_id": 201, "status": "active"},
            "lower_shell": {"quilt_id": 202, "status": "active"},
            "retired_shell": {"quilt_id": 299, "status": "consumed"},
        },
        "quilts": [
            {"quilt_id": 201, "feature_label": "loft_upper", "surface_ids": [101, 102]},
            {"quilt_id": 202, "feature_label": "loft_lower", "surface_ids": [103, 104]},
        ],
        "surfaces": [
            {
                "surface_id": 101,
                "quilt_id": 201,
                "feature_label": "loft_upper",
                "normal": [0.0, 0.0, 1.0],
                "area_mm2": 3000.0,
                "bbox_mm": {"min": [0.0, 0.0, 20.0], "max": [100.0, 60.0, 40.0]},
            },
            {
                "surface_id": 102,
                "quilt_id": 201,
                "feature_label": "loft_upper",
                "normal": [0.0, 1.0, 0.0],
                "area_mm2": 1200.0,
                "bbox_mm": {"min": [0.0, 60.0, 20.0], "max": [100.0, 60.0, 40.0]},
            },
            {
                "surface_id": 103,
                "quilt_id": 202,
                "feature_label": "loft_lower",
                "normal": [0.0, 0.0, -1.0],
                "area_mm2": 3000.0,
                "bbox_mm": {"min": [0.0, 0.0, 0.0], "max": [100.0, 60.0, 20.0]},
            },
            {
                "surface_id": 104,
                "quilt_id": 202,
                "feature_label": "loft_lower",
                "normal": [1.0, 0.0, 0.0],
                "area_mm2": 800.0,
                "bbox_mm": {"min": [100.0, 0.0, 0.0], "max": [100.0, 60.0, 20.0]},
            },
        ],
        "edges": [
            # Open loop A (rectangle at Z=40 on upper_shell, 4 edges)
            {
                "edge_id": 1001,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[10.0, 10.0, 40.0], [30.0, 10.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            {
                "edge_id": 1002,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[30.0, 30.0, 40.0], [30.0, 10.0, 40.0]],  # intentionally reversed
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            {
                "edge_id": 1003,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[30.0, 30.0, 40.0], [10.0, 30.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            {
                "edge_id": 1004,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[10.0, 30.0, 40.0], [10.0, 10.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            # Open loop B (rectangle at Z=40 far side X in [70, 90])
            {
                "edge_id": 1011,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[70.0, 10.0, 40.0], [90.0, 10.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            {
                "edge_id": 1012,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[90.0, 10.0, 40.0], [90.0, 30.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            {
                "edge_id": 1013,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[90.0, 30.0, 40.0], [70.0, 30.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            {
                "edge_id": 1014,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[70.0, 30.0, 40.0], [70.0, 10.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            # Shared interface chain between upper_shell (201/101) and lower_shell (202/103) at Z=20
            {
                "edge_id": 2001,
                "quilt_id": 201,
                "adjacent_quilt_ids": [201, 202],
                "adjacent_surface_ids": [101, 103],
                "is_open_boundary": False,
                "endpoints_mm": [[50.0, 0.0, 20.0], [0.0, 0.0, 20.0]],  # stored -X
                "normal": [0.0, -1.0, 0.0],
                "length_mm": 50.0,
            },
            {
                "edge_id": 2002,
                "quilt_id": 201,
                "adjacent_quilt_ids": [201, 202],
                "adjacent_surface_ids": [101, 103],
                "is_open_boundary": False,
                "endpoints_mm": [[50.0, 0.0, 20.0], [100.0, 0.0, 20.0]],  # stored +X
                "normal": [0.0, -1.0, 0.0],
                "length_mm": 50.0,
            },
            # Facing +X single edge on lower_shell at X=100, Z=10
            {
                "edge_id": 3001,
                "quilt_id": 202,
                "surface_id": 104,
                "adjacent_surface_ids": [103, 104],
                "is_open_boundary": False,
                "endpoints_mm": [[100.0, 10.0, 10.0], [100.0, 50.0, 10.0]],
                "normal": [1.0, 0.0, 0.0],
                "length_mm": 40.0,
            },
            # Edge without normal metadata (to verify missing normals are excluded, never faked)
            {
                "edge_id": 3099,
                "quilt_id": 202,
                "surface_id": 103,
                "adjacent_surface_ids": [103],
                "is_open_boundary": True,
                "endpoints_mm": [[0.0, 60.0, 0.0], [100.0, 60.0, 0.0]],
                "length_mm": 100.0,
            },
        ],
    }


class SemanticEdgeSelectorsPositiveTests(unittest.TestCase):
    def test_open_loop_nearest_resolves_loop_and_winding(self) -> None:
        snap = _sample_snapshot()
        selector = {
            "kind": OPEN_LOOP_NEAREST_KIND,
            "quilt": {"kind": "quilt_alias", "alias": "upper_shell"},
            "near_point_mm": [18.0, 12.0, 40.0],
            "tolerance_mm": 0.05,
            "loop_orientation": "ccw",
            "orientation_axis": [0.0, 0.0, 1.0],
            "expected_edge_count": 4,
        }
        receipt = resolve_semantic_edge_selector(selector, snap, expected_revision=5)
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["status"], "resolved")
        self.assertEqual(receipt["resolved_edge_ids"], [1001, 1002, 1003, 1004])
        self.assertTrue(receipt["chain_direction"]["closed_loop"])
        self.assertEqual(receipt["chain_direction"]["winding"], "ccw")
        # Edge 1002 was stored reversed ([30,30]->[30,10]), so CCW walk must mark it reversed=True
        by_id = {row["edge_id"]: row for row in receipt["resolved_edges"]}
        self.assertFalse(by_id[1001]["reversed"])
        self.assertTrue(by_id[1002]["reversed"])
        self.assertGreater(receipt["disambiguation"]["distance_margin_mm"], 40.0)
        self.assertEqual(receipt["candidate_summary"]["loops_found"], 2)

        # Requesting CW reverses the walk deterministically
        cw_selector = {**selector, "loop_orientation": "cw"}
        cw_receipt = resolve_semantic_edge_selector(cw_selector, snap, expected_revision=5)
        self.assertTrue(cw_receipt["ok"])
        self.assertEqual(cw_receipt["chain_direction"]["winding"], "cw")
        self.assertEqual(cw_receipt["resolved_edge_ids"], [1004, 1003, 1002, 1001])

    def test_open_loop_nearest_single_edge_mode(self) -> None:
        snap = _sample_snapshot()
        selector = {
            "kind": OPEN_LOOP_NEAREST_KIND,
            "quilt": {"kind": "quilt_feature", "label": "loft_upper"},
            "near_point_mm": [20.0, 9.5, 40.0],
            "tolerance_mm": 0.05,
            "selection_mode": "edge",
        }
        receipt = resolve_semantic_edge_selector(selector, snap, expected_revision=5)
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["resolved_edge_ids"], [1001])
        self.assertEqual(receipt["disambiguation"]["rule"], "nearest_open_edge")

    def test_shared_interface_edges_stitches_and_orients_chain(self) -> None:
        snap = _sample_snapshot()
        selector = {
            "kind": SHARED_INTERFACE_EDGES_KIND,
            "between": [
                {"kind": "quilt_alias", "alias": "upper_shell"},
                {"kind": "quilt_alias", "alias": "lower_shell"},
            ],
            "direction_axis": [1.0, 0.0, 0.0],
            "tolerance_mm": 0.05,
        }
        receipt = resolve_semantic_edge_selector(selector, snap, expected_revision=5)
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["resolved_edge_ids"], [2001, 2002])
        self.assertTrue(receipt["disambiguation"]["chain_continuity_verified"])
        self.assertEqual(receipt["chain_direction"]["start_mm"], [0.0, 0.0, 20.0])
        self.assertEqual(receipt["chain_direction"]["end_mm"], [100.0, 0.0, 20.0])
        self.assertEqual(receipt["chain_direction"]["overall_vector"], [1.0, 0.0, 0.0])
        # Edge 2001 was stored [50,0,20]->[0,0,20], so +X chain must reverse it
        self.assertTrue(receipt["resolved_edges"][0]["reversed"])
        self.assertFalse(receipt["resolved_edges"][1]["reversed"])

    def test_shared_interface_edges_with_semantic_surface_ref(self) -> None:
        snap = _sample_snapshot()
        selector = {
            "kind": SHARED_INTERFACE_EDGES_KIND,
            "between": [
                {"kind": "semantic_ref", "target": "surface", "normal": [0, 0, 1]},
                {"kind": "semantic_ref", "target": "surface", "normal": [0, 0, -1]},
            ],
            "direction_axis": [-1.0, 0.0, 0.0],
            "tolerance_mm": 0.05,
        }
        receipt = resolve_semantic_edge_selector(selector, snap, expected_revision=5)
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["resolved_edge_ids"], [2002, 2001])
        self.assertEqual(receipt["chain_direction"]["overall_vector"], [-1.0, 0.0, 0.0])

    def test_facing_direction_edges_positive_and_missing_normal_count(self) -> None:
        snap = _sample_snapshot()
        selector = {
            "kind": FACING_DIRECTION_EDGES_KIND,
            "direction": [2.0, 0.0, 0.0],
            "angle_tolerance_deg": 5.0,
            "tolerance_mm": 0.05,
            "order_axis": [0.0, 1.0, 0.0],
        }
        receipt = resolve_semantic_edge_selector(selector, snap, expected_revision=5)
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["resolved_edge_ids"], [3001])
        self.assertEqual(receipt["candidate_summary"]["candidates_missing_normal"], 1)
        self.assertAlmostEqual(receipt["disambiguation"]["max_matched_angle_deg"], 0.0, places=6)

    def test_bbox_slice_edges_absolute_and_relative_range(self) -> None:
        snap = _sample_snapshot()
        # Relative Z slice [0.45, 0.55] of [0, 40] -> [18.0, 22.0] captures interface chain at Z=20
        selector = {
            "kind": BBOX_SLICE_EDGES_KIND,
            "axis": "z",
            "relative_range": [0.45, 0.55],
            "tolerance_mm": 0.05,
            "order_axis": [1.0, 0.0, 0.0],
        }
        receipt = resolve_semantic_edge_selector(selector, snap, expected_revision=5)
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["resolved_edge_ids"], [2001, 2002])
        self.assertEqual(receipt["disambiguation"]["slice_bounds_mm"]["z"], [18.0, 22.0])

        # Absolute X+Z slice isolates edge 3001
        abs_selector = {
            "kind": BBOX_SLICE_EDGES_KIND,
            "x_range_mm": [99.0, 101.0],
            "z_range_mm": [9.0, 11.0],
            "tolerance_mm": 0.05,
        }
        abs_receipt = resolve_semantic_edge_selector(abs_selector, snap, expected_revision=5)
        self.assertTrue(abs_receipt["ok"])
        self.assertEqual(abs_receipt["resolved_edge_ids"], [3001])


class SemanticEdgeSelectorsFailClosedTests(unittest.TestCase):
    def test_zero_match_rejected_for_all_four_selectors(self) -> None:
        snap = _sample_snapshot()
        cases = [
            {
                "kind": OPEN_LOOP_NEAREST_KIND,
                "near_point_mm": [500.0, 500.0, 500.0],
                "max_distance_mm": 5.0,
                "tolerance_mm": 0.05,
            },
            {
                "kind": SHARED_INTERFACE_EDGES_KIND,
                "between": [
                    {"kind": "quilt_alias", "alias": "upper_shell"},
                    {"kind": "semantic_ref", "target": "surface", "normal": [1.0, 0.0, 0.0]},
                ],
                "tolerance_mm": 0.05,
            },
            {
                "kind": FACING_DIRECTION_EDGES_KIND,
                "direction": [0.0, 1.0, 0.0],
                "angle_tolerance_deg": 5.0,
                "tolerance_mm": 0.05,
            },
            {
                "kind": BBOX_SLICE_EDGES_KIND,
                "axis": "z",
                "range_mm": [200.0, 250.0],
                "tolerance_mm": 0.05,
            },
        ]
        for selector in cases:
            with self.subTest(kind=selector["kind"]):
                receipt = resolve_semantic_edge_selector(selector, snap, expected_revision=5)
                self.assertFalse(receipt["ok"])
                self.assertEqual(receipt["error"]["code"], "ZERO_MATCH")
                self.assertEqual(receipt["resolved_edge_ids"], [])

    def test_tie_and_multiple_disconnected_matches_fail_closed(self) -> None:
        snap = _sample_snapshot()
        # Exact midpoint X=50 is equidistant (20 mm) from loop A (X=30) and loop B (X=70)
        tie_loop = {
            "kind": OPEN_LOOP_NEAREST_KIND,
            "near_point_mm": [50.0, 20.0, 40.0],
            "tolerance_mm": 0.05,
        }
        r_tie = resolve_semantic_edge_selector(tie_loop, snap, expected_revision=5)
        self.assertFalse(r_tie["ok"])
        self.assertEqual(r_tie["error"]["code"], "AMBIGUOUS_TIE")

        # Facing +Z hits BOTH disconnected loops A and B -> must refuse without allow_multiple
        multi_facing = {
            "kind": FACING_DIRECTION_EDGES_KIND,
            "direction": [0.0, 0.0, 1.0],
            "angle_tolerance_deg": 5.0,
            "tolerance_mm": 0.05,
        }
        r_multi = resolve_semantic_edge_selector(multi_facing, snap, expected_revision=5)
        self.assertFalse(r_multi["ok"])
        self.assertEqual(r_multi["error"]["code"], "AMBIGUOUS_MULTIPLE_MATCHES")

        # Explicit count mismatch
        r_cnt = resolve_semantic_edge_selector(
            {**multi_facing, "expected_count": 3}, snap, expected_revision=5
        )
        self.assertFalse(r_cnt["ok"])
        self.assertEqual(r_cnt["error"]["code"], "COUNT_MISMATCH")

        # Strict mode raises SemanticEdgeSelectorError carrying receipt
        with self.assertRaises(SemanticEdgeSelectorError) as ctx:
            resolve_semantic_edge_selector(tie_loop, snap, expected_revision=5, strict=True)
        self.assertEqual(ctx.exception.code, "AMBIGUOUS_TIE")
        self.assertFalse(ctx.exception.receipt["ok"])

    def test_stale_revision_and_model_id_mismatch_fail_closed(self) -> None:
        snap = _sample_snapshot(revision=7, model_id="mdl_A")
        selector = {
            "kind": BBOX_SLICE_EDGES_KIND,
            "axis": "z",
            "range_mm": [9.0, 11.0],
            "tolerance_mm": 0.05,
        }
        r_stale = resolve_semantic_edge_selector(selector, snap, expected_revision=6)
        self.assertFalse(r_stale["ok"])
        self.assertEqual(r_stale["error"]["code"], "STALE_REVISION")

        # Selector-embedded expected_revision mismatch
        r_embed = resolve_semantic_edge_selector(
            {**selector, "expected_revision": 4}, snap, expected_revision=7
        )
        self.assertFalse(r_embed["ok"])
        self.assertEqual(r_embed["error"]["code"], "STALE_REVISION")

        # Per-edge stale revision stamp inside snapshot
        snap_mixed = _sample_snapshot(revision=7)
        snap_mixed["edges"][0]["revision"] = 6
        r_edge_stale = resolve_semantic_edge_selector(selector, snap_mixed, expected_revision=7)
        self.assertFalse(r_edge_stale["ok"])
        self.assertEqual(r_edge_stale["error"]["code"], "STALE_REVISION")

        # Model ID mismatch
        r_mdl = resolve_semantic_edge_selector(
            selector, snap, expected_revision=7, expected_model_id="mdl_B"
        )
        self.assertFalse(r_mdl["ok"])
        self.assertEqual(r_mdl["error"]["code"], "MODEL_ID_MISMATCH")

    def test_invalid_tolerance_and_ambiguous_direction_fail_closed(self) -> None:
        snap = _sample_snapshot()
        for bad_tol in (None, 0.0, -0.1, math.nan, math.inf, True, 2000.0):
            sel: dict[str, Any] = {
                "kind": BBOX_SLICE_EDGES_KIND,
                "axis": "z",
                "range_mm": [0.0, 10.0],
            }
            if bad_tol is not None:
                sel["tolerance_mm"] = bad_tol
            receipt = resolve_semantic_edge_selector(sel, snap, expected_revision=5)
            self.assertFalse(receipt["ok"], f"expected fail-closed for tolerance={bad_tol!r}")
            self.assertEqual(receipt["error"]["code"], "INVALID_TOLERANCE")

        # Zero direction vector
        r_zero_dir = resolve_semantic_edge_selector(
            {
                "kind": FACING_DIRECTION_EDGES_KIND,
                "direction": [0.0, 0.0, 0.0],
                "angle_tolerance_deg": 5.0,
                "tolerance_mm": 0.05,
            },
            snap,
            expected_revision=5,
        )
        self.assertFalse(r_zero_dir["ok"])
        self.assertEqual(r_zero_dir["error"]["code"], "AMBIGUOUS_DIRECTION")

        # Missing orientation_axis when loop_orientation="ccw"
        r_no_axis = resolve_semantic_edge_selector(
            {
                "kind": OPEN_LOOP_NEAREST_KIND,
                "near_point_mm": [15.0, 15.0, 40.0],
                "loop_orientation": "ccw",
                "tolerance_mm": 0.05,
            },
            snap,
            expected_revision=5,
        )
        self.assertFalse(r_no_axis["ok"])
        self.assertEqual(r_no_axis["error"]["code"], "AMBIGUOUS_DIRECTION")

        # Orthogonal direction_axis on shared interface (+X chain vs +Z direction_axis)
        r_ortho = resolve_semantic_edge_selector(
            {
                "kind": SHARED_INTERFACE_EDGES_KIND,
                "between": [
                    {"kind": "quilt_alias", "alias": "upper_shell"},
                    {"kind": "quilt_alias", "alias": "lower_shell"},
                ],
                "direction_axis": [0.0, 0.0, 1.0],
                "tolerance_mm": 0.05,
            },
            snap,
            expected_revision=5,
        )
        self.assertFalse(r_ortho["ok"])
        self.assertEqual(r_ortho["error"]["code"], "AMBIGUOUS_DIRECTION")

    def test_branching_open_loop_and_inactive_quilt_alias_fail_closed(self) -> None:
        snap = _sample_snapshot()
        # Add a third open edge meeting vertex [10, 10, 40] -> non-manifold T-junction
        snap["edges"].append(
            {
                "edge_id": 1099,
                "quilt_id": 201,
                "surface_id": 101,
                "adjacent_surface_ids": [101],
                "is_open_boundary": True,
                "endpoints_mm": [[10.0, 10.0, 40.0], [0.0, 0.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 14.142,
            }
        )
        r_branch = resolve_semantic_edge_selector(
            {
                "kind": OPEN_LOOP_NEAREST_KIND,
                "quilt": {"kind": "quilt_alias", "alias": "upper_shell"},
                "near_point_mm": [15.0, 15.0, 40.0],
                "tolerance_mm": 0.05,
            },
            snap,
            expected_revision=5,
        )
        self.assertFalse(r_branch["ok"])
        self.assertEqual(r_branch["error"]["code"], "TOPOLOGY_BRANCH_AMBIGUOUS")

        # Consumed quilt alias fails closed
        r_consumed = resolve_semantic_edge_selector(
            {
                "kind": OPEN_LOOP_NEAREST_KIND,
                "quilt": {"kind": "quilt_alias", "alias": "retired_shell"},
                "near_point_mm": [15.0, 15.0, 40.0],
                "tolerance_mm": 0.05,
            },
            snap,
            expected_revision=5,
        )
        self.assertFalse(r_consumed["ok"])
        self.assertEqual(r_consumed["error"]["code"], "QUILT_SCOPE_UNRESOLVED")

    def test_hardcoded_integer_ids_rejected_in_selectors_and_plan_auditor(self) -> None:
        with self.assertRaises(ValueError):
            validate_semantic_edge_selector(
                {
                    "kind": OPEN_LOOP_NEAREST_KIND,
                    "quilt": {"kind": "quilt", "id": 201},
                    "near_point_mm": [10.0, 10.0, 40.0],
                    "tolerance_mm": 0.05,
                }
            )
        with self.assertRaises(ValueError):
            validate_semantic_edge_selector(
                {
                    "kind": SHARED_INTERFACE_EDGES_KIND,
                    "between": [
                        {"kind": "surface", "id": 101},
                        {"kind": "surface", "id": 103},
                    ],
                    "tolerance_mm": 0.05,
                }
            )

        dirty_plan = [
            {"op": "surface_round", "label": "r1", "target": {"kind": "quilt", "id": 201}},
            {"op": "round", "label": "r2", "references": [{"edge": {"kind": "edge", "id": 1001}}]},
        ]
        audit = assert_plan_has_no_hardcoded_geometry_ids(dirty_plan)
        self.assertFalse(audit["clean"])
        self.assertEqual(len(audit["violations"]), 2)


class SemanticEdgeSelectorsIntegrationTests(unittest.TestCase):
    def test_wiring_in_geometry_selectors_schema_and_references(self) -> None:
        self.assertEqual(
            set(SEMANTIC_EDGE_SELECTOR_KINDS),
            {
                "open_loop_nearest",
                "shared_interface_edges",
                "facing_direction_edges",
                "bbox_slice_edges",
            },
        )
        sel = {
            "kind": SHARED_INTERFACE_EDGES_KIND,
            "between": [
                {"kind": "quilt_feature", "label": "loft_upper"},
                {"kind": "quilt_feature", "label": "loft_lower"},
            ],
            "tolerance_mm": 0.05,
        }
        self.assertTrue(is_semantic_edge_selector(sel))
        # Wrapped in round reference passes
        validate_reference_list([{"edge": sel}], "round.references")
        # Bare unwrapped selector rejected
        with self.assertRaises(ValueError):
            validate_reference_list([sel], "round.references")

        # Validated inside full plan operations (round + surface_loft)
        plan = [
            {
                "op": "surface_loft",
                "label": "blend_patch",
                "sections": [
                    {
                        "kind": OPEN_LOOP_NEAREST_KIND,
                        "quilt": {"kind": "quilt_feature", "label": "loft_upper"},
                        "near_point_mm": [20.0, 10.0, 40.0],
                        "selection_mode": "edge",
                        "tolerance_mm": 0.05,
                    },
                    {
                        "kind": BBOX_SLICE_EDGES_KIND,
                        "axis": "z",
                        "range_mm": [9.0, 11.0],
                        "tolerance_mm": 0.05,
                    },
                ],
                "interpolation": "straight",
            },
            {
                "op": "round",
                "label": "seam_round",
                "radius": 2.0,
                "references": [{"edge": sel}],
            },
        ]
        validated = schema.validate_operations(plan)
        self.assertEqual(len(validated), 2)
        self.assertTrue(assert_plan_has_no_hardcoded_geometry_ids(validated)["clean"])

        # Plan-level resolution produces concrete IDs only in output/receipts, not mutating input
        snap = _sample_snapshot()
        resolved = resolve_plan_semantic_edge_selectors(plan, snap, expected_revision=5)
        self.assertTrue(resolved["ok"])
        self.assertEqual(len(resolved["resolutions"]), 3)
        self.assertEqual(
            resolved["resolved_operations"][0]["sections"][0], {"kind": "edge", "id": 1001}
        )
        self.assertEqual(
            resolved["resolved_operations"][0]["sections"][1], {"kind": "edge", "id": 3001}
        )
        self.assertEqual(
            resolved["resolved_operations"][1]["references"][0]["edge"]["ids"], [2001, 2002]
        )
        # Original plan remains untouched and free of integer IDs
        self.assertTrue(assert_plan_has_no_hardcoded_geometry_ids(plan)["clean"])

        # Capabilities reference syntax documents the 4 selectors
        cap_syntax = references.reference_capabilities()["syntax"]
        self.assertIn("semantic_edge_selectors", cap_syntax)
        for kind in SEMANTIC_EDGE_SELECTOR_KINDS:
            self.assertIn(kind, cap_syntax["semantic_edge_selectors"])
        self.assertIs(
            geometry_selectors.resolve_semantic_edge_selector, resolve_semantic_edge_selector
        )

    def test_native_creo10_inspection_schema_normalization_and_round_expansion(self) -> None:
        """Verify real Creo 10 inspection keys (id, adjacent_surfaces, aliases) resolve cleanly."""
        native_snap = {
            "model_id": "creo10_real_like",
            "revision": 2,
            "length_unit": {"name": "mm", "scale_to_mm": 1.0, "scale_to_mm_known": True},
            "bounding_box_mm": {"min": [0.0, 0.0, 0.0], "max": [60.0, 40.0, 20.0]},
            "aliases": {
                "upper_patch": {"feature_id": 56, "op": "surface_loft"},
                "lower_patch": {"feature_id": 57, "op": "surface_loft"},
            },
            "quilts": [
                {
                    "id": 71,
                    "quilt_id": 71,
                    "feature_ids": [56],
                    "feature_names": ["UPPER_PATCH"],
                    "surface_ids": [86],
                },
                {
                    "id": 72,
                    "quilt_id": 72,
                    "feature_ids": [57],
                    "feature_names": ["LOWER_PATCH"],
                    "surface_ids": [89],
                },
            ],
            "surfaces": [
                {"id": 86, "normal": [0.0, 0.0, 1.0], "area_mm2": 2400.0},
                {"id": 89, "normal": [1.0, 0.0, 0.0], "area_mm2": 800.0},
            ],
            "edges": [
                {
                    "id": 95,
                    "adjacent_surfaces": [86, 89],
                    "endpoints_mm": [[60.0, 0.0, 20.0], [60.0, 20.0, 20.0]],
                    "length_mm": 20.0,
                },
                {
                    "id": 96,
                    "adjacent_surfaces": [86, 89],
                    "endpoints_mm": [[60.0, 20.0, 20.0], [60.0, 40.0, 20.0]],
                    "length_mm": 20.0,
                },
            ],
        }
        ops = [
            {
                "op": "round",
                "label": "seam_r",
                "radius": 2.0,
                "references": [
                    {
                        "edge": {
                            "kind": SHARED_INTERFACE_EDGES_KIND,
                            "between": [
                                {"kind": "quilt_feature", "label": "upper_patch"},
                                {"kind": "quilt_feature", "label": "lower_patch"},
                            ],
                            "direction_axis": [0.0, 1.0, 0.0],
                            "tolerance_mm": 0.05,
                        }
                    }
                ],
            }
        ]
        resolved_ops, audit = geometry_selectors.prepare_operations_semantic_edge_selectors(
            ops, native_snap, expected_revision=2, expected_model_id="creo10_real_like"
        )
        # Multi-edge chain expands into concrete single-edge round references for native Creo
        self.assertEqual(
            resolved_ops[0]["references"],
            [{"edge": {"kind": "edge", "id": 95}}, {"edge": {"kind": "edge", "id": 96}}],
        )
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["receipt"]["resolved_edge_ids"], [95, 96])

        # facing_direction_edges using any_adjacent_face works against native surfaces[].normal
        r_face = resolve_semantic_edge_selector(
            {
                "kind": FACING_DIRECTION_EDGES_KIND,
                "direction": [1.0, 0.0, 0.0],
                "angle_tolerance_deg": 5.0,
                "normal_source": "any_adjacent_face",
                "order_axis": [0.0, 1.0, 0.0],
                "tolerance_mm": 0.05,
            },
            native_snap,
            expected_revision=2,
        )
        self.assertTrue(r_face["ok"])
        self.assertEqual(r_face["resolved_edge_ids"], [95, 96])

        # surface_loft section resolving to >1 edge must fail closed
        loft_ops = [
            {
                "op": "surface_loft",
                "label": "bad_multi_sec",
                "sections": [
                    {
                        "kind": SHARED_INTERFACE_EDGES_KIND,
                        "between": [
                            {"kind": "quilt_feature", "label": "upper_patch"},
                            {"kind": "quilt_feature", "label": "lower_patch"},
                        ],
                        "tolerance_mm": 0.05,
                    },
                    "sk_other",
                ],
            }
        ]
        with self.assertRaises(SemanticEdgeSelectorError) as ctx:
            geometry_selectors.prepare_operations_semantic_edge_selectors(
                loft_ops, native_snap, expected_revision=2
            )
        self.assertEqual(ctx.exception.code, "LOFT_SECTION_MULTI_EDGE_UNSUPPORTED")


if __name__ == "__main__":
    unittest.main()
