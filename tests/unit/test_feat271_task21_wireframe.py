"""Offline unit tests for FEAT-271 Task 2.1 (intersect, surface offset, multi-segment chains).

Covers Schema draft acceptance/refusal (extra='forbid', no self-authorizing permit
keys), pure chain topology & closed-loop tolerance precheck, intersection branch
ambiguity policies, Fail-Closed capability/probe permit gates (no job created, no
channel lock taken, no MODELS/JOBS directory entries created) and static native
source guard rails. No Creo session and no Toolkit calls are involved.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from creo_mechdog import bridge, capabilities
from creo_mechdog import generic_bridge as general
from creo_mechdog.schema import validate_operations
from creo_mechdog.surface_ops import (
    IntersectCurveOp,
    ProjectCurveChainOp,
    SurfaceCurveOffsetOp,
    WireframeChainLoftOp,
)
from creo_mechdog.wireframe_chain import (
    segment_segment_dist,
    select_intersect_branches,
    validate_chain_topology,
)

ROOT = Path(__file__).resolve().parents[2]

PUBLIC_OPS = (
    "intersect_curve",
    "surface_curve_offset",
)

PROBE_OPS = (
    "project_curve_chain",
    "wireframe_chain_loft",
)

ALL_TASK21_OPS = PUBLIC_OPS + PROBE_OPS


def seg(cid: int, a, b, direction: str = "auto", kind: str = "curve") -> dict:
    return {"kind": kind, "id": cid, "start_mm": list(a), "end_mm": list(b), "direction": direction}


def branch(cid: int, a, b, length: float | None = 10.0) -> dict:
    return {
        "curve_id": cid,
        "start_mm": list(a),
        "end_mm": list(b),
        "length_mm": length,
    }


def valid_probe_payloads() -> dict[str, dict]:
    return {
        "intersect_curve": {
            "op": "intersect_curve",
            "label": "int_qq",
            "mode": "quilt_quilt",
            "first": {"kind": "quilt_feature", "label": "q_a"},
            "second": {"kind": "quilt_feature", "label": "q_b"},
            "branch_policy": "all_branches",
        },
        "surface_curve_offset": {
            "op": "surface_curve_offset",
            "label": "off_norm",
            "source": {"kind": "feature", "label": "src_crv"},
            "surface": {"kind": "quilt_feature", "label": "q_a"},
            "distance_mm": 5.0,
            "side": "positive",
            "offset_semantics": "kernel_normal_to_surface",
            "branch_policy": "require_single",
        },
        "project_curve_chain": {
            "op": "project_curve_chain",
            "label": "proj_chain",
            "source_chain": [
                {"kind": "feature", "label": "c1"},
                {"kind": "feature", "label": "c2", "direction": "reverse"},
            ],
            "targets": [
                {"kind": "quilt_feature", "label": "q_a"},
                {"kind": "quilt_feature", "label": "q_b"},
            ],
            "direction": [0.0, 0.0, 1.0],
        },
        "wireframe_chain_loft": {
            "op": "wireframe_chain_loft",
            "label": "wf_quad_patch",
            "chains": [
                {
                    "members": [
                        {"kind": "feature", "label": "w_ab"},
                        {"kind": "feature", "label": "w_bc"},
                    ]
                },
                {
                    "members": [
                        {"kind": "feature", "label": "w_da"},
                        {"kind": "feature", "label": "w_cd"},
                    ]
                },
            ],
            "tolerance_mm": 0.05,
            "verify_points_mm": [[25.0, 0.0, 0.0]],
            "verify_tolerance_mm": 0.5,
        },
    }


class SchemaDraftTests(unittest.TestCase):
    def test_valid_drafts_pass_validate_operations_and_references(self):
        for op_name, payload in valid_probe_payloads().items():
            with self.subTest(op=op_name):
                out = validate_operations([payload])
                self.assertEqual(out[0]["op"], op_name)
                self.assertNotIn("native_probe_permit_ops", out[0])
                self.assertNotIn("allow_unavailable_probe_ops", out[0])

    def test_permit_keys_cannot_be_injected_into_plan_operations(self):
        for op_name, payload in valid_probe_payloads().items():
            for bad_key in ("native_probe_permit_ops", "allow_unavailable_probe_ops", "force"):
                bad = {**payload, bad_key: ["intersect_curve"]}
                with self.subTest(op=op_name, key=bad_key):
                    with self.assertRaises(ValidationError) as ctx:
                        validate_operations([bad])
                    self.assertIn("Extra inputs are not permitted", str(ctx.exception))
                    self.assertIn(bad_key, str(ctx.exception))

    def test_strict_extra_forbid_on_all_four_models(self):
        for cls, payload in zip(
            (IntersectCurveOp, SurfaceCurveOffsetOp, ProjectCurveChainOp, WireframeChainLoftOp),
            valid_probe_payloads().values(),
        ):
            with self.subTest(cls=cls.__name__):
                with self.assertRaises(ValidationError):
                    cls.model_validate({**payload, "unexpected_field": 1})

    def test_intersect_curve_modes_and_reference_rules(self):
        # Quilt-datum plane (native path locked to PRO_CURVE_TYPE_MULTIPLE_SEL + PRO_SURFACE).
        validate_operations(
            [
                {
                    "op": "intersect_curve",
                    "label": "int_dp",
                    "mode": "quilt_datum_plane",
                    "first": {"kind": "quilt_feature", "label": "q_a"},
                    "second": {"kind": "datum_feature", "label": "FRONT"},
                }
            ]
        )
        # datum_plane form (id/name/axis/normal) allowed for second only.
        validate_operations(
            [
                {
                    "op": "intersect_curve",
                    "label": "int_dp2",
                    "mode": "quilt_datum_plane",
                    "first": {"kind": "quilt", "id": 3},
                    "second": {"kind": "datum_plane", "name": "FRONT"},
                }
            ]
        )
        # Reject list for first/second, self-intersection, wrong mode target, label on datum_plane,
        # and removed probe switch datum_plane_selection_type.
        bad_cases = [
            {**valid_probe_payloads()["intersect_curve"], "first": [{"kind": "quilt", "id": 1}]},
            {
                **valid_probe_payloads()["intersect_curve"],
                "second": {"kind": "quilt_feature", "label": "q_a"},
            },
            {
                **valid_probe_payloads()["intersect_curve"],
                "second": {"kind": "datum_feature", "label": "FRONT"},
            },
            {
                "op": "intersect_curve",
                "label": "int_dp3",
                "mode": "quilt_datum_plane",
                "first": {"kind": "quilt_feature", "label": "q_a"},
                "second": {"kind": "datum_plane", "label": "FRONT"},
            },
            {
                "op": "intersect_curve",
                "label": "int_dp_removed_switch",
                "mode": "quilt_datum_plane",
                "first": {"kind": "quilt_feature", "label": "q_a"},
                "second": {"kind": "datum_feature", "label": "FRONT"},
                "datum_plane_selection_type": "datum_plane",
            },
            {
                "op": "intersect_curve",
                "label": "int_dp_removed_switch2",
                "mode": "quilt_datum_plane",
                "first": {"kind": "quilt_feature", "label": "q_a"},
                "second": {"kind": "datum_feature", "label": "FRONT"},
                "datum_plane_selection_type": "surface",
            },
            {**valid_probe_payloads()["intersect_curve"], "datum_plane_selection_type": "surface"},
            {
                **valid_probe_payloads()["intersect_curve"],
                "branch_policy": "nearest_midpoint",
            },
            {
                **valid_probe_payloads()["intersect_curve"],
                "near_point_mm": [0.0, 0.0, 0.0],
            },
            {**valid_probe_payloads()["intersect_curve"], "selection_margin_mm": 0.0},
        ]
        for payload in bad_cases:
            with self.assertRaises(ValidationError):
                validate_operations([payload])

    def test_surface_offset_semantics_refuse_geodesic_pretense(self):
        base = valid_probe_payloads()["surface_curve_offset"]
        with self.assertRaises(ValidationError):
            validate_operations([{k: v for k, v in base.items() if k != "offset_semantics"}])
        for bad_semantics in ("geodesic", "on_surface_arc_length", "along_surface", "boundary"):
            with self.assertRaises(ValidationError) as ctx:
                validate_operations([{**base, "offset_semantics": bad_semantics}])
            self.assertIn("SURFACE_OFFSET_SEMANTICS_UNSUPPORTED", str(ctx.exception))
        for bad_dist in (True, False, 0.0, -3.0, float("inf"), float("nan")):
            with self.subTest(distance=bad_dist):
                with self.assertRaises(ValidationError):
                    validate_operations([{**base, "distance_mm": bad_dist}])
        # Removed probe variant switch tree_variant must be rejected (extra='forbid').
        for old_variant in ("minimal", "with_st_end"):
            with self.assertRaises(ValidationError):
                validate_operations([{**base, "tree_variant": old_variant}])
        # Edge / edge-chain source is refused: PRO_E_CRV_OFFS_CRV_REF takes PRO_CURVE only.
        with self.assertRaises(ValidationError) as ctx:
            validate_operations([{**base, "source": {"kind": "edge", "id": 4}}])
        self.assertIn("SURFACE_OFFSET_SOURCE_UNSUPPORTED", str(ctx.exception))
        # Negative side with explicit curve/surface ids passes schema.
        out = validate_operations(
            [
                {
                    **base,
                    "side": "negative",
                    "source": {"kind": "curve", "id": 7},
                    "surface": {"kind": "surface", "id": 12},
                }
            ]
        )
        self.assertEqual(out[0]["side"], "negative")
        self.assertEqual(out[0]["offset_semantics"], "kernel_normal_to_surface")
        # feature_face resolves directly to PRO_SURFACE in native resolve().
        out_ff = validate_operations(
            [
                {
                    **base,
                    "surface": {
                        "kind": "feature_face",
                        "feature": "q_a",
                        "face": "top",
                    },
                }
            ]
        )
        self.assertEqual(out_ff[0]["surface"]["kind"], "feature_face")
        with self.assertRaises(ValidationError):
            validate_operations([{**base, "surface": {"kind": "feature_face"}}])

    def test_project_curve_chain_schema_and_published_project_curve_unchanged(self):
        base = valid_probe_payloads()["project_curve_chain"]
        with self.assertRaises(ValidationError):
            validate_operations([{**base, "source_chain": base["source_chain"][:1]}])
        with self.assertRaises(ValidationError) as ctx:
            validate_operations([{**base, "targets": [base["targets"][0], base["targets"][0]]}])
        self.assertIn("PROJECT_CURVE_DUPLICATE_TARGET", str(ctx.exception))
        with self.assertRaises(ValidationError):
            validate_operations([{**base, "direction": [0.0, 0.0, 0.0]}])
        # Published project_curve still forbids source_chain / targets chain extension.
        with self.assertRaises(ValidationError):
            validate_operations(
                [
                    {
                        "op": "project_curve",
                        "label": "p_old",
                        "source": {"kind": "sketch", "label": "sk1"},
                        "target": {"kind": "quilt_feature", "label": "q_a"},
                        "source_chain": base["source_chain"],
                    }
                ]
            )
        self.assertNotIn("project_curve", capabilities.UNAVAILABLE_OPERATIONS)
        self.assertIn("project_curve_chain", capabilities.UNAVAILABLE_OPERATIONS)

    def test_wireframe_chain_loft_chain_rules(self):
        base = valid_probe_payloads()["wireframe_chain_loft"]
        out = validate_operations([base])[0]
        # Normalized members get direction='auto' default and no extra keys.
        self.assertEqual(out["chains"][0]["members"][0]["direction"], "auto")
        for bad_chains in (
            base["chains"][:1],
            [base["chains"][0]] * 3,
            [{"members": [base["chains"][0]["members"][0]]}, base["chains"][1]],
            [base["chains"][0], base["chains"][0]],  # duplicate members across chains
            [{"members": base["chains"][0]["members"], "closed": True}, base["chains"][1]],
        ):
            with self.subTest(chains=bad_chains):
                with self.assertRaises(ValidationError):
                    validate_operations([{**base, "chains": bad_chains}])
        with self.assertRaises(ValidationError):
            validate_operations([{**base, "verify_points_mm": []}])
        with self.assertRaises(ValidationError):
            validate_operations([{**base, "tolerance_mm": 0.0}])
        # Public surface_loft curve_chain native route remains unavailable/offline-only.
        self.assertNotIn("surface_loft", capabilities.PROBE_ONLY_OPERATIONS)


class ChainTopologyTests(unittest.TestCase):
    def assert_clean_failure(self, report: dict, code: str):
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["code"], code)
        # Unknown/unmeasured fields stay None, never fabricated 0; JSON is strict-clean.
        self.assertIsNone(report["closure_gap_mm"])
        self.assertIsNone(report["junction_gaps_mm"])
        self.assertIsNone(report["start_mm"])
        self.assertIsNone(report["end_mm"])
        self.assertIsNone(report["members"])
        self.assertTrue(report["never_reorders"])
        self.assertTrue(report["never_merges"])
        json.dumps(report, allow_nan=False)

    def test_open_chain_auto_alignment_and_direction_conflicts(self):
        r = validate_chain_topology(
            [
                seg(10, [0, 0, 0], [20, 0, 0]),
                seg(11, [40, 0, 0], [20, 0, 0], kind="edge"),
                seg(12, [40, 0, 0], [40, 30, 5]),
            ],
            tolerance_mm=0.01,
        )
        self.assertTrue(r["passed"])
        self.assertEqual([m["reversed"] for m in r["members"]], [False, True, False])
        self.assertEqual(r["start_mm"], [0.0, 0.0, 0.0])
        self.assertEqual(r["end_mm"], [40.0, 30.0, 5.0])
        self.assertEqual(r["endpoint_relation"], "open")
        self.assertIsNotNone(r["closure_gap_mm"])
        self.assertAlmostEqual(r["open_end_nearest_gap_mm"], math.sqrt(2525.0), places=6)

        r0 = validate_chain_topology(
            [seg(1, [0, 0, 0], [10, 0, 0], "reverse"), seg(2, [10, 0, 0], [20, 0, 0])]
        )
        self.assert_clean_failure(r0, "CHAIN_DIRECTION_CONFLICT")
        self.assertEqual(r0["conflict_position"], 0)
        self.assertIsNone(r0["failure_index"])

        r1 = validate_chain_topology(
            [seg(1, [0, 0, 0], [10, 0, 0]), seg(2, [20, 0, 0], [10, 0, 0], "forward")]
        )
        self.assert_clean_failure(r1, "CHAIN_DIRECTION_CONFLICT")
        self.assertEqual(r1["conflict_position"], 1)
        self.assertEqual(r1["failure_index"], 1)

    def test_non_planar_closed_quad_and_direction_semantics(self):
        A, B, C, D = [0, 0, 0], [50, 0, 0], [50, 40, 20], [0, 40, 35]
        quad = [
            seg(1, A, B),
            seg(2, C, B),  # stored C->B; auto must reverse
            seg(3, C, D),
            seg(4, A, D),  # stored A->D; auto must reverse
        ]
        r = validate_chain_topology(quad, closed=True, tolerance_mm=0.01)
        self.assertTrue(r["passed"])
        self.assertEqual([m["reversed"] for m in r["members"]], [False, True, False, True])
        self.assertTrue(r["closed"])
        self.assertEqual(r["endpoint_relation"], "closed")
        self.assertAlmostEqual(r["closure_gap_mm"], 0.0)
        self.assertTrue(r["global_reversal_equivalent"])

        closed_unexpected = validate_chain_topology(quad, closed=False, tolerance_mm=0.01)
        self.assert_clean_failure(closed_unexpected, "CHAIN_CLOSED_UNEXPECTED")
        self.assertTrue(closed_unexpected["closed"])

    def test_closed_loop_tolerance_boundary_and_open_gap(self):
        inside = 0.05 - 1e-9
        outside = 0.05 + 1e-4
        ok = validate_chain_topology(
            [
                seg(31, [0, 0, 0], [20, 0, 0]),
                seg(32, [20, 0, 0], [40, 0, 0]),
                seg(33, [40, 0, 0], [0, inside, 0]),
            ],
            closed=True,
            tolerance_mm=0.05,
        )
        self.assertTrue(ok["passed"])
        self.assertLessEqual(ok["closure_gap_mm"], 0.05)

        ng = validate_chain_topology(
            [
                seg(31, [0, 0, 0], [20, 0, 0]),
                seg(32, [20, 0, 0], [40, 0, 0]),
                seg(33, [40, 0, 0], [0, outside, 0]),
            ],
            closed=True,
            tolerance_mm=0.05,
        )
        self.assert_clean_failure(ng, "CHAIN_LOOP_OPEN")
        self.assertFalse(ng["closed"])
        self.assertEqual(ng["endpoint_relation"], "open")
        self.assertAlmostEqual(ng["open_end_nearest_gap_mm"], outside, places=7)

    def test_disconnected_non_copoint_branch_duplicate_collapsed(self):
        disc = validate_chain_topology(
            [seg(41, [0, 0, 0], [10, 0, 0]), seg(42, [100, 0, 0], [110, 0, 0])]
        )
        self.assert_clean_failure(disc, "CHAIN_DISCONNECTED")
        self.assertEqual(disc["component_count"], 2)
        self.assertAlmostEqual(disc["min_cross_component_gap_mm"], 90.0)
        self.assertAlmostEqual(disc["open_end_nearest_gap_mm"], 10.0)

        star = validate_chain_topology(
            [
                seg(51, [-10, 0, 0], [0, 0, 0]),
                seg(52, [0, 0, 0], [10, 0, 0]),
                seg(53, [0, 10, 0], [0, 0, 0]),
            ]
        )
        self.assert_clean_failure(star, "CHAIN_BRANCHING_VERTEX")
        self.assertEqual(star["branch_vertex"]["degree"], 3)
        self.assertEqual(star["branch_vertex"]["incident_indices"], [0, 1, 2])

        dup = validate_chain_topology(
            [
                seg(61, [0, 0, 0], [10, 0, 0]),
                seg(62, [10, 0, 0], [20, 0, 0]),
                seg(61, [20, 0, 0], [30, 0, 0]),
            ]
        )
        self.assert_clean_failure(dup, "CHAIN_DUPLICATE_MEMBER")
        self.assertEqual(dup["failure_index"], 2)
        # Bool id is refused, never coerced to 1.
        bad_id = validate_chain_topology(
            [
                seg(1, [0, 0, 0], [10, 0, 0]),
                {"kind": "curve", "id": True, "start_mm": [10, 0, 0], "end_mm": [20, 0, 0]},
            ]
        )
        self.assert_clean_failure(bad_id, "CHAIN_MEMBER_ID_INVALID")

        collapsed = validate_chain_topology(
            [seg(71, [0, 0, 0], [10, 0, 0]), seg(72, [10, 0, 0], [10.002, 0, 0])], tolerance_mm=0.01
        )
        self.assert_clean_failure(collapsed, "CHAIN_COLLAPSED_MEMBER")

    def test_order_mismatch_and_never_reorders(self):
        r = validate_chain_topology(
            [
                seg(81, [0, 0, 0], [50, 0, 0]),
                seg(82, [50, 40, 20], [40, 10, 30]),
                seg(83, [50, 0, 0], [50, 40, 20]),
            ],
            tolerance_mm=0.01,
        )
        self.assert_clean_failure(r, "CHAIN_ORDER_MISMATCH")
        self.assertEqual(r["conflict_position"], 0)
        self.assertIsNone(r["members"])
        self.assertEqual(sorted(r["suggested_order_indices"]), [0, 1, 2])
        self.assertEqual(r["suggested_order_indices"], [0, 2, 1])

    def test_tolerance_bridge_and_bow_tie_self_intersection(self):
        amb = validate_chain_topology(
            [
                seg(91, [0, 0, 0], [-10, 0, 0]),
                seg(92, [0.09, 0, 0], [10, 10, 0]),
                seg(93, [0.18, 0, 0], [10, -10, 0]),
                seg(94, [0.27, 0, 0], [0, 0, 50]),
            ],
            tolerance_mm=0.1,
        )
        self.assert_clean_failure(amb, "CHAIN_JUNCTION_AMBIGUOUS")
        self.assertAlmostEqual(amb["branch_vertex"]["component_diameter_mm"], 0.27)
        self.assertGreater(amb["branch_vertex"]["component_diameter_mm"], 0.2)

        bow = validate_chain_topology(
            [
                seg(101, [0, 0, 0], [10, 10, 0]),
                seg(102, [10, 10, 0], [0, 10, 0]),
                seg(103, [0, 10, 0], [10, 0, 0]),
                seg(104, [10, 0, 0], [0, 0, 0]),
            ],
            closed=True,
            tolerance_mm=0.01,
        )
        self.assert_clean_failure(bow, "CHAIN_SELF_INTERSECTING")
        self.assertEqual(bow["self_crossing"]["pair_indices"], [0, 2])
        self.assertAlmostEqual(bow["self_crossing"]["chord_distance_mm"], 0.0, places=9)

    def test_input_boundaries_and_strict_json_no_nan(self):
        base = [seg(1, [0, 0, 0], [10, 0, 0]), seg(2, [10, 0, 0], [20, 0, 0])]
        for tol in (0.0, -1.0, True, float("nan"), float("inf"), 1001.0):
            r = validate_chain_topology(base, tolerance_mm=tol)
            self.assertFalse(r["passed"])
            self.assertEqual(r["code"], "CHAIN_TOLERANCE_INVALID")
            json.dumps(r, allow_nan=False)
        self.assertEqual(validate_chain_topology(base[:1])["code"], "CHAIN_SIZE_INVALID")
        self.assertEqual(validate_chain_topology(base, closed=1)["code"], "CHAIN_INPUT_INVALID")
        nan_pts = validate_chain_topology(
            [seg(1, [0, 0, 0], [10, 0, 0]), seg(2, [10, 0, 0], [float("nan"), 0, 0])]
        )
        self.assert_clean_failure(nan_pts, "CHAIN_MEMBER_NONFINITE")
        # endpoints_mm pair input accepted.
        pair_ok = validate_chain_topology(
            [
                {"kind": "curve", "id": 1, "endpoints_mm": [[0, 0, 0], [10, 0, 0]]},
                {"kind": "curve", "id": 2, "endpoints_mm": [[20, 0, 0], [10, 0, 0]]},
            ]
        )
        self.assertTrue(pair_ok["passed"])
        self.assertEqual([m["reversed"] for m in pair_ok["members"]], [False, True])
        self.assertAlmostEqual(
            segment_segment_dist((0, 0, 0), (10, 0, 0), (5, 0, 3), (15, 0, 3)), 3.0
        )


class BranchSelectionTests(unittest.TestCase):
    def test_all_branches_never_merges_or_resolves_multi(self):
        branches = [branch(1, [0, 0, 0], [2, 0, 0]), branch(2, [8, 0, 0], [10, 0, 0])]
        r = select_intersect_branches(branches, policy="all_branches")
        self.assertTrue(r["passed"])
        self.assertEqual(r["branch_count"], 2)
        self.assertTrue(r["multiple_branches"])
        self.assertTrue(r["ambiguous"])
        self.assertFalse(r["unique_branch_resolved"])
        self.assertEqual(r["selected_curve_ids"], [1, 2])
        self.assertTrue(r["never_merged"])
        for rec in r["branches"]:
            self.assertEqual(rec["chord_unit"], [1.0, 0.0, 0.0])

    def test_require_single_refuses_multi_branch(self):
        branches = [branch(1, [0, 0, 0], [2, 0, 0]), branch(2, [8, 0, 0], [10, 0, 0])]
        r = select_intersect_branches(branches, policy="require_single")
        self.assertFalse(r["passed"])
        self.assertEqual(r["code"], "INTERSECT_BRANCH_AMBIGUOUS")
        self.assertEqual(r["selected_curve_ids"], [])
        self.assertFalse(r["unique_branch_resolved"])
        ok = select_intersect_branches(branches[:1], policy="require_single")
        self.assertTrue(ok["passed"] and ok["unique_branch_resolved"])
        empty = select_intersect_branches([], policy="require_single")
        self.assertEqual(empty["code"], "INTERSECT_BRANCH_EMPTY")

    def test_nearest_midpoint_margin_boundary_and_tie(self):
        # Midpoints at x=1 and x=5 -> near=0 gives d=[1,5], gap=4. Exact margin 4 refused.
        b = [branch(1, [0, 0, 0], [2, 0, 0]), branch(2, [4, 0, 0], [6, 0, 0])]
        exact = select_intersect_branches(
            b, policy="nearest_midpoint", near_point_mm=[0, 0, 0], selection_margin_mm=4.0
        )
        self.assertFalse(exact["passed"])
        self.assertEqual(exact["code"], "INTERSECT_BRANCH_SELECTION_AMBIGUOUS")
        self.assertEqual(exact["selected_curve_ids"], [])
        self.assertAlmostEqual(exact["margin_gap_mm"], 4.0)
        inside = select_intersect_branches(
            b, policy="nearest_midpoint", near_point_mm=[0, 0, 0], selection_margin_mm=3.999
        )
        self.assertTrue(inside["passed"])
        self.assertEqual(inside["selected_curve_ids"], [1])

        tie_b = [branch(10, [0, 0, 0], [2, 0, 0]), branch(20, [8, 0, 0], [10, 0, 0])]
        tie = select_intersect_branches(
            tie_b, policy="nearest_midpoint", near_point_mm=[5, 0, 0], selection_margin_mm=0.5
        )
        self.assertFalse(tie["passed"])
        self.assertEqual(tie["code"], "INTERSECT_BRANCH_SELECTION_AMBIGUOUS")
        self.assertEqual(tie["selected_curve_ids"], [])
        # Swapping input order never changes the tie refusal.
        tie_rev = select_intersect_branches(
            list(reversed(tie_b)),
            policy="nearest_midpoint",
            near_point_mm=[5, 0, 0],
            selection_margin_mm=0.5,
        )
        self.assertEqual(tie_rev["code"], "INTERSECT_BRANCH_SELECTION_AMBIGUOUS")

        for near_pt, margin in ((None, 0.5), ([0, 0], 0.5), ([0, 0, 0], 0.0), ([0, 0, 0], -1.0)):
            bad = select_intersect_branches(
                b, policy="nearest_midpoint", near_point_mm=near_pt, selection_margin_mm=margin
            )
            self.assertFalse(bad["passed"])
            self.assertEqual(bad["code"], "INTERSECT_BRANCH_INPUT_INVALID")
            json.dumps(bad, allow_nan=False)

    def test_bad_candidate_cannot_disappear_and_make_a_unique_solution(self):
        good = branch(1, [0, 0, 0], [1, 0, 0])
        for other in [None, "missing", {**good, "curve_id": 2, "length_mm": -2}]:
            report = select_intersect_branches([good, other], policy="require_single")
            self.assertEqual(report["code"], "INTERSECT_BRANCH_INPUT_INVALID")
            self.assertFalse(report["unique_branch_resolved"])
            self.assertEqual(report["selected_curve_ids"], [])

    def test_invalid_branch_candidates_and_policy(self):
        dup = select_intersect_branches(
            [branch(5, [0, 0, 0], [1, 0, 0]), branch(5, [5, 0, 0], [6, 0, 0])]
        )
        self.assertFalse(dup["passed"])
        self.assertEqual(dup["code"], "INTERSECT_BRANCH_INPUT_INVALID")
        bad_policy = select_intersect_branches(
            [branch(5, [0, 0, 0], [1, 0, 0])], policy="pick_first"
        )
        self.assertEqual(bad_policy["code"], "INTERSECT_BRANCH_POLICY_INVALID")


class CapabilityAndSubmissionGateTests(unittest.TestCase):
    def test_registered_unavailable_and_probe_sets(self):
        self.assertEqual(capabilities.PROBE_ONLY_OPERATIONS, set(PROBE_OPS))
        for name in PUBLIC_OPS:
            self.assertIn(name, capabilities.REGISTERED_OPERATIONS)
            self.assertNotIn(name, capabilities.UNAVAILABLE_OPERATIONS)
            self.assertNotIn(name, capabilities.PROBE_ONLY_OPERATIONS)
        for name in PROBE_OPS:
            self.assertIn(name, capabilities.REGISTERED_OPERATIONS)
            self.assertIn(name, capabilities.UNAVAILABLE_OPERATIONS)
        for legacy in ("project_curve", "surface_loft", "curve_from_points"):
            self.assertNotIn(legacy, capabilities.PROBE_ONLY_OPERATIONS)

    def test_require_available_default_closed_and_probe_subset(self):
        for name in PUBLIC_OPS:
            ops = [valid_probe_payloads()[name]]
            # Promoted public ops pass require_available without any probe permit.
            capabilities.require_available(ops)
        for name in PROBE_OPS:
            ops = [valid_probe_payloads()[name]]
            with self.assertRaises(ValueError) as ctx:
                capabilities.require_available(ops)
            self.assertIn("no native job was queued", str(ctx.exception))
            # Single-op probe permit admits only that op.
            capabilities.require_available(ops, allow_probe_ops=frozenset({name}))
            other = next(n for n in PROBE_OPS if n != name)
            with self.assertRaises(ValueError):
                capabilities.require_available(
                    ops + [valid_probe_payloads()[other]], allow_probe_ops=frozenset({name})
                )
        with self.assertRaises(ValueError):
            capabilities.require_available([], allow_probe_ops=frozenset({"loft"}))

    def test_probe_permit_strictness(self):
        p_proj = valid_probe_payloads()["project_curve_chain"]
        p_wf = valid_probe_payloads()["wireframe_chain_loft"]
        # Normal public operations (including promoted intersect_curve/surface_curve_offset) need no permit.
        self.assertEqual(capabilities.probe_permit_for_operations([], (), new=False), [])
        self.assertEqual(
            capabilities.probe_permit_for_operations(
                [valid_probe_payloads()["intersect_curve"]], (), new=False
            ),
            [],
        )
        self.assertEqual(
            capabilities.probe_permit_for_operations([p_proj], ("project_curve_chain",), new=True),
            ["project_curve_chain"],
        )
        with self.assertRaises(ValueError):
            capabilities.probe_permit_for_operations([p_proj], ("project_curve_chain",), new=False)
        with self.assertRaises(ValueError):
            capabilities.probe_permit_for_operations(
                [p_proj, p_wf], ("project_curve_chain",), new=True
            )
        with self.assertRaises(ValueError):
            capabilities.probe_permit_for_operations(
                [p_proj], ("project_curve_chain", "wireframe_chain_loft"), new=True
            )
        with self.assertRaises(ValueError):
            capabilities.probe_permit_for_operations(
                [p_proj], ("project_curve_chain", "project_curve_chain"), new=True
            )
        with self.assertRaises(ValueError):
            capabilities.probe_permit_for_operations(
                [p_proj], ("project_curve_chain", "loft"), new=True
            )
        with self.assertRaises(ValueError):
            capabilities.probe_permit_for_operations([p_proj], "project_curve_chain", new=True)

    def test_general_submit_refuses_before_lock_or_directory_creation(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with (
                patch.object(general, "MODELS", tmp / "models"),
                patch.object(bridge, "JOBS", tmp / "jobs"),
                patch.object(bridge, "ROOT", tmp),
                patch.object(
                    bridge,
                    "toolkit_lock",
                    side_effect=AssertionError(
                        "toolkit_lock must NOT be entered on admission refusal"
                    ),
                ) as lock_mock,
            ):
                # No permit -> refused by require_available.
                with self.assertRaises(ValueError) as ctx:
                    general.submit([valid_probe_payloads()["wireframe_chain_loft"]], model_id=None)
                self.assertIn("no native job was queued", str(ctx.exception))
                # Permit on existing model_id -> refused by probe_permit_for_operations.
                with self.assertRaises(ValueError) as ctx2:
                    general.submit(
                        [valid_probe_payloads()["project_curve_chain"]],
                        model_id="0" * 32,
                        allow_unavailable_probe_ops=("project_curve_chain",),
                    )
                self.assertIn("model_id=None", str(ctx2.exception))
                # Permit mismatch (partial permit) -> refused before lock/job.
                with self.assertRaises(ValueError):
                    general.submit(
                        [
                            valid_probe_payloads()["project_curve_chain"],
                            valid_probe_payloads()["wireframe_chain_loft"],
                        ],
                        model_id=None,
                        allow_unavailable_probe_ops=("project_curve_chain",),
                    )
                lock_mock.assert_not_called()
            self.assertEqual(
                list(tmp.iterdir()), [], f"Unexpected files created: {list(tmp.iterdir())}"
            )

    def test_public_creo_execute_plan_has_no_permit_parameter_and_refuses(self):
        import inspect

        from creo_mechdog import server

        sig = inspect.signature(server.creo_execute_plan)
        self.assertNotIn("allow_unavailable_probe_ops", sig.parameters)
        for name in ALL_TASK21_OPS:
            self.assertFalse(hasattr(server, f"creo_{name}"))

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            plan_file = tmp / "probe_plan.json"
            plan_file.write_text(
                json.dumps([valid_probe_payloads()["project_curve_chain"]]), encoding="utf-8"
            )
            geodesic_plan = tmp / "geodesic_plan.json"
            geodesic_plan.write_text(
                json.dumps(
                    [
                        {
                            **valid_probe_payloads()["surface_curve_offset"],
                            "offset_semantics": "geodesic",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            from creo_mechdog.server_parts import tools_model

            async def direct_invoke(fn, *args, **kwargs):
                clean = {k: v for k, v in kwargs.items() if not k.startswith("_")}
                return fn(*args, **clean)

            with (
                patch.object(general, "MODELS", tmp / "models"),
                patch.object(bridge, "JOBS", tmp / "jobs"),
                # Bypass only the outer session-ready facade so the test reaches the
                # real general.submit / require_available admission layer offline.
                patch.object(tools_model._facade, "invoke", side_effect=direct_invoke),
                patch.object(
                    bridge,
                    "toolkit_lock",
                    side_effect=AssertionError("toolkit_lock must not be acquired"),
                ) as lock_mock,
            ):
                with self.assertRaises(Exception) as ctx:
                    asyncio.run(
                        server.creo_execute_plan(
                            plan_file=str(plan_file), model_name="feat271_t21_gate_probe"
                        )
                    )
                self.assertIn("no native job was queued", str(ctx.exception))
                # Geodesic offset request also fails closed at schema validation before any job.
                with self.assertRaises(Exception) as ctx_geo:
                    asyncio.run(
                        server.creo_execute_plan(
                            plan_file=str(geodesic_plan), model_name="feat271_t21_geo_refuse"
                        )
                    )
                self.assertIn("SURFACE_OFFSET_SEMANTICS_UNSUPPORTED", str(ctx_geo.exception))
                from tools.live_tests import test_feat271_task21_wireframe_live as driver

                with patch.object(driver, "server", server, create=True):
                    gate = asyncio.run(driver._check_public_plan_refusal_live())
                self.assertTrue(gate["passed"], gate)
                self.assertTrue(gate["zero_new_jobs_queued"])
                lock_mock.assert_not_called()
            self.assertEqual(
                sorted(p.name for p in tmp.iterdir()), ["geodesic_plan.json", "probe_plan.json"]
            )


class ProbeEvidenceTests(unittest.TestCase):
    def test_saved_rollback_is_distinct_from_failed_new_model_cleanup(self):
        from tools.live_tests import test_feat271_task21_wireframe_live as driver

        self.assertEqual({op["op"] for op in driver._public_probe_payloads()}, set(PROBE_OPS))
        spec = next(s for s in driver.scenario_specs() if s.get("checkpoint"))
        outcome = {
            "status": "failed",
            "saved_claim": False,
            "native_executed": True,
            "manifest_result": {},
            "log_tail": "Solid assertion failed",
            "before": {"revision": 1, "part_sha256": "abc"},
            "after": {"revision": 1, "part_sha256": "abc"},
            "native_result": {"rollback_succeeded": True, "inspection_source": "rollback_verified"},
        }
        self.assertTrue(driver._evaluate_failure_outcome(spec, outcome)[0])
        outcome["after"]["revision"] = 2
        self.assertFalse(driver._evaluate_failure_outcome(spec, outcome)[0])
        outcome["native_result"] = {
            "failed_model_cleanup": {
                "attempted": True,
                "status": "erased",
                "reason": "cleaned",
                "erase_code": 0,
                "absence_verified": True,
            }
        }
        self.assertFalse(driver._evaluate_failure_outcome(spec, outcome)[0])
        self.assertTrue(driver._evaluate_failure_outcome({**spec, "checkpoint": False}, outcome)[0])
        outcome["saved_claim"] = True
        self.assertFalse(
            driver._evaluate_failure_outcome({**spec, "checkpoint": False}, outcome)[0]
        )

    def test_saved_quilt_needs_measured_perimeter_and_deviation(self):
        from tools.live_tests import test_feat271_task21_wireframe_live as driver

        receipt = {
            "feature_incomplete": False,
            "surface_area_mm2": 123.0,
            "quilt_count": 1,
            "chain_precheck_passed": True,
            "chain_precheck": [
                {"passed": True},
                {"passed": True, "members": [{"reversed": True}, {"reversed": True}]},
            ],
            "boundary_verified": True,
            "max_boundary_deviation_mm": 0.1,
            "perimeter": {"passed": True},
        }
        self.assertTrue(driver.oracle_wireframe_loft_live(receipt)[0])
        for change in (
            {"perimeter": None},
            {"max_boundary_deviation_mm": None},
            {"max_boundary_deviation_mm": 0.51},
            {"surface_area_mm2": float("inf")},
        ):
            self.assertFalse(driver.oracle_wireframe_loft_live({**receipt, **change})[0])


class NativeWiringAndRepositoryBoundaryTests(unittest.TestCase):
    def test_native_dispatch_and_probe_permit_wiring(self):
        api_h = (ROOT / "native/generic_api.h").read_text(encoding="utf-8")
        dispatch = (ROOT / "native/generic_dispatch.cpp").read_text(encoding="utf-8")
        sc = (ROOT / "native/spatial_curve.cpp").read_text(encoding="utf-8")
        for op_name in ALL_TASK21_OPS:
            self.assertIn(f"generic_{op_name}(const J &op);", api_h)
            self.assertIn(f'"{op_name}"', dispatch)
            self.assertIn(f"void generic_{op_name}(const J &op) {{", sc)
        self.assertIn('#include "wireframe_chain_math.h"', sc)
        self.assertIn("task21_require_probe_permit", sc)
        self.assertIn('"native_probe_permit_ops"', sc)

        # Promoted public ops must NOT require a probe permit and must lock verified routes.
        i_start = sc.index("void generic_intersect_curve(const J &op) {")
        i_end = sc.index("struct Task21QuiltSurfaceIds {", i_start)
        ibody = sc[i_start:i_end]
        self.assertNotIn("task21_require_probe_permit", ibody)
        self.assertIn("PRO_CURVE_TYPE_MULTIPLE_SEL", ibody)
        self.assertNotIn("PRO_DATUM_PLANE", ibody)

        # project_curve_chain native function must refuse without calling any create API.
        m_start = sc.index("void generic_project_curve_chain(const J &op) {")
        m_end = sc.index("void generic_wireframe_chain_loft(const J &op) {", m_start)
        body = sc[m_start:m_end]
        self.assertIn("PROJECT_CURVE_CHAIN_ELEMENT_TREE_UNAVAILABLE", body)
        self.assertNotRegex(body, r"\bcreate\s*\(")
        self.assertNotRegex(body, r"ProFeatureWithoptionsCreate\s*\(")
        self.assertNotRegex(body, r"\bredefine\s*\(")

        # Offset op creates ONLY PRO_CURVE_TYPE_OFFSET (normal-to-surface, minimal tree),
        # never OFFSET_IN_QUILT or BOUNDARY, and does not require a probe permit.
        o_start = sc.index("void generic_surface_curve_offset(const J &op) {")
        o_end = sc.index("void generic_project_curve_chain(const J &op) {", o_start)
        obody = sc[o_start:o_end]
        self.assertNotIn("task21_require_probe_permit", obody)
        self.assertIn("PRO_CURVE_TYPE_OFFSET);", obody)
        self.assertIn("PRO_OFFSET_FROM_SURFACE", obody)
        self.assertNotIn("PRO_E_CRV_OFFS_ST_END", obody)
        self.assertNotRegex(obody, r"integer\([^;]*OFFSET_IN_QUILT")
        self.assertNotRegex(obody, r"integer\([^;]*PRO_OFFSET_BOUNDARY")
        self.assertIn("geodesic_verified", obody)
        self.assertIn('"geodesic_verified", false', obody)

        # Probe permit check precedes creation in remaining probe-only op(s).
        for op_name in ("wireframe_chain_loft",):
            fstart = sc.index(f"void generic_{op_name}(const J &op) {{")
            fend = sc.find("\nvoid generic_", fstart + 20)
            fbody = sc[fstart : fend if fend != -1 else len(sc)]
            permit_pos = fbody.find("task21_require_probe_permit")
            m_create = re.search(r"(?:\bcreate\(root\b|ProFeatureWithoptionsCreate\s*\()", fbody)
            self.assertGreater(permit_pos, 0, op_name)
            self.assertIsNotNone(m_create, op_name)
            self.assertGreater(m_create.start(), permit_pos, op_name)

    def test_no_synonym_datum_curve_points_tool(self):
        for py_file in (ROOT / "src" / "creo_mechdog").rglob("*.py"):
            text = py_file.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("datum_curve_points", text, f"synonym tool found in {py_file}")

    def test_cpp_pure_runner_flags_match_repo_native_build_flags(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "test_wireframe_chain_tool", ROOT / "tools/test_wireframe_chain.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        from creo_mechdog.bridge_parts.native_build import NATIVE_BUILD_FLAGS

        self.assertEqual(mod.NATIVE_BUILD_FLAGS, NATIVE_BUILD_FLAGS)
        self.assertTrue(re.search(r"[^a-z]mm\b", mod.__doc__ or ""))


if __name__ == "__main__":
    unittest.main()
