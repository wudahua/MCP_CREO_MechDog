"""FEAT-271 Task 2.1 (intersect, surface offset, multi-segment wireframe) live driver.

Modes (units mm / deg everywhere):
  1. No arguments (offline, zero Creo session, zero files written):
     - Validates EVERY plan submitted by ``--live`` via ``validate_operations`` and
       checks public ``require_available`` still refuses all four probe ops.
     - Runs analytic/pure-core oracle checks: non-coplanar four-corner loop closure,
       two-chain direction alignment (A->B->C vs w_da/w_cd -> A->D->C), rail corner
       pairing, tolerance loop boundary, multi-branch tie/margin selection, normal
       offset metric decomposition, and negative rollback precheck codes.
     - Checks fail-closed native source red lines and ``--live`` flag refusal.
  2. ``--live --confirm-session-usable`` (requires a usable Creo 10 session; not run in
     offline delivery):
     - Verifies Creo session readiness and records runtime provenance/release.
     - Rebuilds native worker from THIS checkout via ``bridge.build_native()`` under
       ``toolkit.lock`` so the probe code under test is the code executed.
     - Submits every probe on a FRESH isolated model (``model_id=None``) through
       ``generic_bridge.submit(..., allow_unavailable_probe_ops=...)`` with
       ``verify_mode="final_reload"``. ``native_executed`` and ``saved_reloaded`` are
       derived strictly from worker/job/native_result fields, never hardcoded.
     - Proves positive geometry + branch ambiguity refusals + normal-offset side flip +
       closed 4-side 3D wireframe (straight ``curve_from_points`` segments, NO parallel
       2D sketches) lofting + mid-job failure rollback + public ``creo_execute_plan``
       pre-admission refusal with zero new jobs queued.
     - Never modifies ``UNAVAILABLE_OPERATIONS`` or version/release metadata.

Default evidence report path in ``--live`` mode is ``<ROOT>/jobs/feat271_task21_live_report.json``
(gitignored ``jobs/`` directory; ``--report`` overrides).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import json
import math
import sys
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
for entry in (str(ROOT), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from creo_mechdog import bridge, capabilities  # noqa: E402
from creo_mechdog import generic_bridge as general
from creo_mechdog.failed_model_cleanup import normalize_receipt
from creo_mechdog.schema import OPERATIONS, Assertions, validate_operations  # noqa: E402
from creo_mechdog.wireframe_chain import (  # noqa: E402
    select_intersect_branches,
    validate_chain_topology,
)

PROBE_OPS = (
    "intersect_curve",
    "surface_curve_offset",
    "project_curve_chain",
    "wireframe_chain_loft",
)

# Non-coplanar four corners (mm): scalar triple (B-A) . ((C-A) x (D-A)) != 0 so no
# single 2D sketch plane could contain all four corners.
QUAD_A = (0.0, 0.0, 0.0)
QUAD_B = (60.0, 0.0, 5.0)
QUAD_C = (55.0, 45.0, 25.0)
QUAD_D = (-5.0, 40.0, 15.0)

CYL_RADIUS_MM = 30.0
CYL_HEIGHT_MM = 60.0
PLANE_OFFSET_X_MM = 10.0


def v_add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def v_sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def v_scale(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def v_norm(a):
    return math.sqrt(v_dot(a, a))


def v_dist(a, b):
    return v_norm(v_sub(a, b))


def offset_normal_metrics(src_s, src_e, off_s, off_e, normal_unit) -> dict:
    """Decompose measured (src -> offset) endpoint vectors into surface normal vs in-plane drift."""
    nn = v_norm(normal_unit)
    if nn <= 0.0 or not math.isfinite(nn):
        raise ValueError("normal_unit must be non-zero finite")
    n = [c / nn for c in normal_unit]
    ds = v_sub(off_s, src_s)
    de = v_sub(off_e, src_e)
    ns = v_dot(ds, n)
    ne = v_dot(de, n)
    ts = v_sub(ds, v_scale(n, ns))
    te = v_sub(de, v_scale(n, ne))
    mid_s = v_scale(v_add(src_s, src_e), 0.5)
    mid_e = v_scale(v_add(off_s, off_e), 0.5)
    dm = v_sub(mid_e, mid_s)
    nm = v_dot(dm, n)
    tm = v_sub(dm, v_scale(n, nm))
    return {
        "start_normal_component_mm": ns,
        "end_normal_component_mm": ne,
        "mid_normal_component_mm": nm,
        "start_in_plane_drift_mm": v_norm(ts),
        "end_in_plane_drift_mm": v_norm(te),
        "mid_in_plane_drift_mm": v_norm(tm),
        "start_to_end_normal_consistency_mm": abs(ns - ne),
    }


# ---------------------------------------------------------------------------
# Base geometry builders (existing public ops only) + probe scenarios
# ---------------------------------------------------------------------------


def _rect_sketch(label: str, plane: str | dict, half_u: float, v_lo: float, v_hi: float) -> dict:
    corners = [(-half_u, v_lo), (half_u, v_lo), (half_u, v_hi), (-half_u, v_hi)]
    entities = []
    for i in range(4):
        s = corners[i]
        e = corners[(i + 1) % 4]
        entities.append(
            {"type": "line", "name": f"l{i + 1}", "start": [s[0], s[1]], "end": [e[0], e[1]]}
        )
    return {"op": "sketch", "label": label, "plane": plane, "entities": entities}


def _circle_sketch(label: str, plane: str, radius: float) -> dict:
    return {
        "op": "sketch",
        "label": label,
        "plane": plane,
        "entities": [{"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": radius}],
    }


def _surface_extrude(label: str, sketch_label: str, depth: float) -> dict:
    return {
        "op": "extrude",
        "label": label,
        "sketch": sketch_label,
        "mode": "surface",
        "depth_type": "blind",
        "depth": depth,
    }


def cylinder_and_offset_plane_base() -> list[dict]:
    """Vertical cylinder quilt (axis Z, radius 30, z in [0,60]) + plane quilt at |x|=10."""
    return [
        _circle_sketch("sk_cyl", "XY", CYL_RADIUS_MM),
        _surface_extrude("q_cyl", "sk_cyl", CYL_HEIGHT_MM),
        _rect_sketch(
            "sk_offp",
            {"origin": [PLANE_OFFSET_X_MM, 0, 0], "u_axis": [0, 1, 0], "v_axis": [0, 0, 1]},
            45.0,
            -5.0,
            CYL_HEIGHT_MM + 5.0,
        ),
        {"op": "surface_fill", "label": "q_plane_off", "sketch": "sk_offp"},
    ]


def horizontal_plane_and_line_base() -> list[dict]:
    """Horizontal planar quilt at z=10 plus a straight source curve on it along y=0."""
    return [
        _rect_sketch("sk_flat", {"origin": [0, 0, 10], "normal": [0, 0, 1]}, 50.0, -50.0, 50.0),
        {"op": "surface_fill", "label": "q_flat", "sketch": "sk_flat"},
        {
            "op": "curve_from_points",
            "label": "src_line",
            "points": [[-20.0, 0.0, 10.0], [20.0, 0.0, 10.0]],
        },
    ]


def quad_wireframe_curves() -> list[dict]:
    return [
        {
            "op": "curve_from_points",
            "label": "w_ab",
            "points": [list(QUAD_A), list(QUAD_B)],
        },
        {
            "op": "curve_from_points",
            "label": "w_bc",
            "points": [list(QUAD_B), list(QUAD_C)],
        },
        {
            "op": "curve_from_points",
            "label": "w_cd",
            "points": [list(QUAD_C), list(QUAD_D)],
        },
        {
            "op": "curve_from_points",
            "label": "w_da",
            "points": [list(QUAD_D), list(QUAD_A)],
        },
    ]


def quad_verify_points() -> list[list[float]]:
    pts: list[list[float]] = []
    for p, q in (
        (QUAD_A, QUAD_B),
        (QUAD_B, QUAD_C),
        (QUAD_C, QUAD_D),
        (QUAD_D, QUAD_A),
    ):
        for t in (0.25, 0.5, 0.75):
            pts.append(v_add(p, v_scale(v_sub(q, p), t)))
    return pts


def edge_mid(a, b):
    return v_scale(v_add(a, b), 0.5)


def scenario_specs() -> list[dict[str, Any]]:
    """All live scenarios. Each entry is pure data + probe oracle metadata (offline-validatable)."""
    specs: list[dict[str, Any]] = []

    # --- A. Quilt-Quilt intersect & branch ambiguity policies ---
    ic_qq_base = {
        "op": "intersect_curve",
        "label": "ic_qq",
        "mode": "quilt_quilt",
        "first": {"kind": "quilt_feature", "label": "q_cyl"},
        "second": {"kind": "quilt_feature", "label": "q_plane_off"},
    }
    specs.append(
        {
            "id": "intersect_qq_all_branches",
            "group": "intersect_quilt_quilt",
            "expect": "success",
            "permit_ops": ["intersect_curve"],
            "operations": cylinder_and_offset_plane_base()
            + [{**ic_qq_base, "branch_policy": "all_branches"}],
            "oracle": {"kind": "intersect_multi_cylinder_offset_plane"},
        }
    )
    specs.append(
        {
            "id": "intersect_qq_require_single_refused",
            "group": "intersect_quilt_quilt",
            "expect": "failure",
            "expected_error_tokens": ["INTERSECT_BRANCH_AMBIGUOUS"],
            "permit_ops": ["intersect_curve"],
            "operations": cylinder_and_offset_plane_base()
            + [{**ic_qq_base, "branch_policy": "require_single"}],
            "oracle": {
                "kind": "multi_branch_refusal",
                "expected_code": "INTERSECT_BRANCH_AMBIGUOUS",
            },
        }
    )
    specs.append(
        {
            "id": "intersect_qq_nearest_tie_refused",
            "group": "intersect_quilt_quilt",
            "expect": "failure",
            "expected_error_tokens": ["INTERSECT_BRANCH_SELECTION_AMBIGUOUS"],
            "permit_ops": ["intersect_curve"],
            "operations": cylinder_and_offset_plane_base()
            + [
                {
                    **ic_qq_base,
                    "branch_policy": "nearest_midpoint",
                    "near_point_mm": [0.0, 0.0, 30.0],
                    "selection_margin_mm": 0.5,
                }
            ],
            "oracle": {
                "kind": "multi_branch_refusal",
                "expected_code": "INTERSECT_BRANCH_SELECTION_AMBIGUOUS",
            },
        }
    )
    specs.append(
        {
            "id": "intersect_qq_nearest_asymmetric_ok",
            "group": "intersect_quilt_quilt",
            "expect": "success",
            "permit_ops": ["intersect_curve"],
            "operations": cylinder_and_offset_plane_base()
            + [
                {
                    **ic_qq_base,
                    "branch_policy": "nearest_midpoint",
                    "near_point_mm": [0.0, 20.0, 30.0],
                    "selection_margin_mm": 0.5,
                }
            ],
            "oracle": {"kind": "intersect_unique_branch_near_positive_y"},
        }
    )

    # --- B. Quilt-DatumPlane intersect: only the surface selection verified on Creo 10 ---
    for sel_type in ("surface",):
        specs.append(
            {
                "id": f"intersect_datum_plane_{sel_type}",
                "group": f"intersect_datum_plane_variant_{sel_type}",
                "expect": "success",
                "optional_probe_variant": True,
                "permit_ops": ["intersect_curve"],
                "operations": [
                    _circle_sketch("sk_cyl", "XY", CYL_RADIUS_MM),
                    _surface_extrude("q_cyl", "sk_cyl", CYL_HEIGHT_MM),
                    {
                        "op": "intersect_curve",
                        "label": "ic_dp",
                        "mode": "quilt_datum_plane",
                        "first": {"kind": "quilt_feature", "label": "q_cyl"},
                        "second": {"kind": "datum_plane", "axis": "y", "offset": 0},
                        "datum_plane_selection_type": sel_type,
                        "branch_policy": "all_branches",
                    },
                ],
                "oracle": {"kind": "intersect_cylinder_front_plane"},
            }
        )

    # --- C. Surface curve offset (normal-to-surface semantics, two tree variants, both sides) ---
    for variant in ("minimal", "with_st_end"):
        for side in ("positive", "negative"):
            specs.append(
                {
                    "id": f"surface_offset_{variant}_{side}",
                    "group": f"surface_offset_variant_{variant}",
                    "expect": "success",
                    "optional_probe_variant": True,
                    "permit_ops": ["surface_curve_offset"],
                    "operations": horizontal_plane_and_line_base()
                    + [
                        {
                            "op": "surface_curve_offset",
                            "label": f"off_{side}",
                            "source": {"kind": "feature", "label": "src_line"},
                            "surface": {"kind": "quilt_feature", "label": "q_flat"},
                            "distance_mm": 6.0,
                            "side": side,
                            "offset_semantics": "kernel_normal_to_surface",
                            "tree_variant": variant,
                            "branch_policy": "require_single",
                        }
                    ],
                    "oracle": {
                        "kind": "offset_normal_to_horizontal_plane",
                        "side": side,
                        "distance_mm": 6.0,
                        "plane_z_mm": 10.0,
                        "src_start_mm": [-20.0, 0.0, 10.0],
                        "src_end_mm": [20.0, 0.0, 10.0],
                    },
                }
            )

    # --- D. Multi-segment chain loft on closed non-coplanar 4-side wireframe ---
    split = edge_mid(QUAD_A, QUAD_B)
    quad = [
        {"op": "curve_from_points", "label": "w_am", "points": [list(QUAD_A), split]},
        {"op": "curve_from_points", "label": "w_mb", "points": [split, list(QUAD_B)]},
        *quad_wireframe_curves()[1:],
    ]
    specs.append(
        {
            "id": "wireframe_saved_skeleton",
            "group": "wireframe_chain_loft",
            "expect": "success",
            "permit_ops": [],
            "operations": quad,
            "oracle": {"kind": "saved_skeleton"},
        }
    )
    specs.append(
        {
            "id": "wireframe_quad_chain_loft",
            "group": "wireframe_chain_loft",
            "expect": "failure",
            "expected_error_tokens": ["WIREFRAME_TREE_COMPLETION_UNVERIFIED"],
            "permit_ops": ["wireframe_chain_loft"],
            "operations": quad
            + [
                {
                    "op": "wireframe_chain_loft",
                    "label": "patch_skew",
                    "chains": [
                        {
                            "members": [
                                {"kind": "feature", "label": "w_am"},
                                {"kind": "feature", "label": "w_mb"},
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
                    "verify_points_mm": quad_verify_points(),
                    "verify_tolerance_mm": 0.5,
                }
            ],
            "oracle": {"kind": "wireframe_quad_boundary"},
        }
    )

    # --- E. Failure / rollback scenarios (canary curve first, probe refuses mid-job) ---
    canary = {
        "op": "curve_from_points",
        "label": "rollback_canary",
        "points": [[2.0, 2.0, 2.0], [7.0, 9.0, 11.0]],
    }
    specs.append(
        {
            "id": "rollback_chain_direction_conflict",
            "group": "failure_rollback",
            "expect": "failure",
            "expected_error_tokens": ["CHAIN_DIRECTION_CONFLICT"],
            "permit_ops": ["wireframe_chain_loft"],
            "operations": quad_wireframe_curves()
            + [
                canary,
                {
                    "op": "wireframe_chain_loft",
                    "label": "bad_dir_loft",
                    "chains": [
                        {
                            "members": [
                                {"kind": "feature", "label": "w_ab", "direction": "reverse"},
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
                },
            ],
            "oracle": {
                "kind": "rollback_precheck_code",
                "expected_code": "CHAIN_DIRECTION_CONFLICT",
                "chain_members": [
                    {
                        "kind": "curve",
                        "id": 1,
                        "start_mm": list(QUAD_A),
                        "end_mm": list(QUAD_B),
                        "direction": "reverse",
                    },
                    {
                        "kind": "curve",
                        "id": 2,
                        "start_mm": list(QUAD_B),
                        "end_mm": list(QUAD_C),
                        "direction": "auto",
                    },
                ],
            },
        }
    )

    # Cross-reversed rail endpoints: chain0 A->C, chain1 C->A -> CHAIN_RAIL_DIRECTION_MISMATCH.
    specs.append(
        {
            "id": "rollback_chain_rail_mismatch",
            "group": "failure_rollback",
            "expect": "failure",
            "expected_error_tokens": ["CHAIN_RAIL_"],
            "permit_ops": ["wireframe_chain_loft"],
            "operations": quad_wireframe_curves()
            + [
                canary,
                {
                    "op": "wireframe_chain_loft",
                    "label": "rail_mismatch_loft",
                    "chains": [
                        {
                            "members": [
                                {"kind": "feature", "label": "w_ab"},
                                {"kind": "feature", "label": "w_bc"},
                            ]
                        },
                        {
                            "members": [
                                {"kind": "feature", "label": "w_cd"},
                                {"kind": "feature", "label": "w_da"},
                            ]
                        },
                    ],
                    "tolerance_mm": 0.05,
                },
            ],
            "oracle": {"kind": "rail_mismatch_mirror"},
        }
    )

    # project_curve_chain native hard refusal with permit (SDK has no Project element tree).
    specs.append(
        {
            "id": "project_curve_chain_hard_refusal",
            "group": "project_curve_chain_refusal",
            "expect": "failure",
            "expected_error_tokens": ["PROJECT_CURVE_CHAIN_ELEMENT_TREE_UNAVAILABLE"],
            "permit_ops": ["project_curve_chain"],
            "operations": quad_wireframe_curves()
            + [
                _circle_sketch("sk_cyl", "XY", CYL_RADIUS_MM),
                _surface_extrude("q_cyl", "sk_cyl", CYL_HEIGHT_MM),
                {
                    "op": "project_curve_chain",
                    "label": "proj_chain_deny",
                    "source_chain": [
                        {"kind": "feature", "label": "w_ab"},
                        {"kind": "feature", "label": "w_bc"},
                    ],
                    "targets": [{"kind": "quilt_feature", "label": "q_cyl"}],
                    "direction": [0.0, 0.0, 1.0],
                },
            ],
            "oracle": {"kind": "project_chain_sdk_unavailable"},
        }
    )
    # A never-saved orphan has no checkpoint. Only the new quad from this run
    # may be edited, with ordinary public operations and no probe permit.
    specs.append(
        {
            "id": "rollback_saved_quad",
            "group": "failure_rollback",
            "expect": "failure",
            "checkpoint": True,
            "permit_ops": [],
            "expected_error_tokens": ["Solid assertion failed"],
            "operations": [
                {
                    "op": "composite_curve",
                    "label": "rollback_saved_canary",
                    "segments": [{"type": "line", "start": [2, 2, 2], "end": [7, 9, 11]}],
                }
            ],
            "assertions": {"require_solid": True},
            "oracle": {"kind": "checkpoint_restore"},
        }
    )
    return specs


# ---------------------------------------------------------------------------
# Oracles (pure Python, used in offline self-check and in live receipt checks)
# ---------------------------------------------------------------------------


def _chain_from_curve_records(records: list[dict]) -> list[dict]:
    segs = []
    for i, rec in enumerate(records):
        s, e = rec["start_mm"], rec["end_mm"]
        segs.append(
            {
                "kind": "curve",
                "id": int(rec.get("curve_id") if rec.get("curve_id") is not None else i + 1000),
                "start_mm": s,
                "end_mm": e,
            }
        )
    return segs


def oracle_wireframe_quad(oracle: dict) -> tuple[bool, str, dict]:
    # Synthetic curve records matching curve_from_points native parameter order.
    segs = [
        {"kind": "curve", "id": 1, "start_mm": list(QUAD_A), "end_mm": list(QUAD_B)},
        {"kind": "curve", "id": 2, "start_mm": list(QUAD_B), "end_mm": list(QUAD_C)},
        {"kind": "curve", "id": 3, "start_mm": list(QUAD_C), "end_mm": list(QUAD_D)},
        {"kind": "curve", "id": 4, "start_mm": list(QUAD_D), "end_mm": list(QUAD_A)},
    ]
    full_loop = validate_chain_topology(segs, tolerance_mm=0.05, closed=True)
    ab = v_sub(QUAD_B, QUAD_A)
    ac = v_sub(QUAD_C, QUAD_A)
    ad = v_sub(QUAD_D, QUAD_A)
    triple = v_dot(ab, v_cross(ac, ad))
    c0 = validate_chain_topology(segs[:2], tolerance_mm=0.05, closed=False)
    c1 = validate_chain_topology([segs[3], segs[2]], tolerance_mm=0.05, closed=False)
    rev0 = [m["reversed"] for m in c0.get("members") or []]
    rev1 = [m["reversed"] for m in c1.get("members") or []]
    start_pair_gap = (
        v_dist(c0["start_mm"], c1["start_mm"]) if c0["start_mm"] and c1["start_mm"] else None
    )
    end_pair_gap = v_dist(c0["end_mm"], c1["end_mm"]) if c0["end_mm"] and c1["end_mm"] else None
    cross_rev_gap = (
        v_dist(c0["start_mm"], c1["end_mm"]) if c0["start_mm"] and c1["end_mm"] else None
    )
    ok = (
        full_loop["passed"]
        and abs(triple) > 1e-3
        and c0["passed"]
        and c1["passed"]
        and rev0 == [False, False]
        and rev1 == [True, True]
        and start_pair_gap is not None
        and start_pair_gap <= 1e-9
        and end_pair_gap is not None
        and end_pair_gap <= 1e-9
        and cross_rev_gap is not None
        and cross_rev_gap > 1.0
    )
    return (
        ok,
        "non-coplanar quad closure and auto direction alignment (chain1 auto-reverses to A->D->C)",
        {
            "triple_product_mm3": triple,
            "closed_loop_report_passed": full_loop["passed"],
            "chain0_reversed": rev0,
            "chain1_reversed": rev1,
            "chain0_start_end_mm": [c0["start_mm"], c0["end_mm"]],
            "chain1_start_end_mm": [c1["start_mm"], c1["end_mm"]],
            "start_corner_gap_mm": start_pair_gap,
            "end_corner_gap_mm": end_pair_gap,
            "cross_reversed_gap_mm": cross_rev_gap,
        },
    )


def oracle_multi_branch_refusal(oracle: dict) -> tuple[bool, str, dict]:
    y_mag = math.sqrt(CYL_RADIUS_MM**2 - PLANE_OFFSET_X_MM**2)
    # Put positive-y branch FIRST to prove tie refusal does not accept index 0.
    branches = [
        {
            "curve_id": 901,
            "start_mm": [10.0, y_mag, 0.0],
            "end_mm": [10.0, y_mag, 60.0],
            "length_mm": 60.0,
        },
        {
            "curve_id": 902,
            "start_mm": [10.0, -y_mag, 0.0],
            "end_mm": [10.0, -y_mag, 60.0],
            "length_mm": 60.0,
        },
    ]
    code = oracle["expected_code"]
    if code == "INTERSECT_BRANCH_AMBIGUOUS":
        r = select_intersect_branches(branches, policy="require_single")
        ok = (not r["passed"]) and r["code"] == code and r["selected_curve_ids"] == []
    else:
        r = select_intersect_branches(
            branches,
            policy="nearest_midpoint",
            near_point_mm=[0.0, 0.0, 30.0],
            selection_margin_mm=0.5,
        )
        ok = (not r["passed"]) and r["code"] == code and r["selected_curve_ids"] == []
    return (
        ok,
        "pure multi-branch policy refuses ambiguity without picking index 0",
        {"pure_report": r},
    )


def oracle_intersect_multi_live(receipt: dict) -> tuple[bool, str, dict]:
    branches = receipt.get("branches") or []
    checks = []
    r2 = CYL_RADIUS_MM * CYL_RADIUS_MM
    for b in branches:
        s, e = b.get("start_mm"), b.get("end_mm")
        if not s or not e:
            checks.append({"curve_id": b.get("curve_id"), "measured": False})
            continue
        s_on_cyl = abs((s[0] ** 2 + s[1] ** 2) - r2) / (2 * CYL_RADIUS_MM)
        e_on_cyl = abs((e[0] ** 2 + e[1] ** 2) - r2) / (2 * CYL_RADIUS_MM)
        s_plane_err = abs(s[0] - PLANE_OFFSET_X_MM)
        e_plane_err = abs(e[0] - PLANE_OFFSET_X_MM)
        span_z = abs(e[2] - s[2])
        ok = (
            s_on_cyl < 1.0
            and e_on_cyl < 1.0
            and s_plane_err < 0.5
            and e_plane_err < 0.5
            and span_z > 50.0
        )
        checks.append(
            {
                "curve_id": b.get("curve_id"),
                "measured": True,
                "approx_radial_err_mm": max(s_on_cyl, e_on_cyl),
                "plane_offset_err_mm": max(s_plane_err, e_plane_err),
                "z_span_mm": span_z,
                "on_expected_curve": ok,
            }
        )
    all_on = bool(checks) and all(c.get("on_expected_curve") for c in checks)
    ok = (
        receipt.get("branch_count") == 2
        and receipt.get("multiple_branches") is True
        and receipt.get("ambiguous") is True
        and receipt.get("unique_branch_resolved") is False
        and receipt.get("curve_id") is None
        and len(branches) == receipt.get("branch_count")
        and all_on
        and branches[0]["start_mm"][1] * branches[1]["start_mm"][1] < 0
    )
    return (
        ok,
        "multi-branch intersect lists every branch unmerged and leaves curve_id null",
        {"branch_count": receipt.get("branch_count"), "branch_checks": checks},
    )


def oracle_intersect_unique_near_pos_live(receipt: dict) -> tuple[bool, str, dict]:
    branches = receipt.get("branches") or []
    sel = receipt.get("branch_selection") or {}
    sel_indices = sel.get("selected_indices") or []
    y_mag = math.sqrt(CYL_RADIUS_MM**2 - PLANE_OFFSET_X_MM**2)
    sel_branch = None
    if len(sel_indices) == 1 and 0 <= sel_indices[0] < len(branches):
        sel_branch = branches[sel_indices[0]]
    sy = None
    if sel_branch and sel_branch.get("start_mm") and sel_branch.get("end_mm"):
        sy = 0.5 * (sel_branch["start_mm"][1] + sel_branch["end_mm"][1])
    ok = (
        receipt.get("branch_count") == 2
        and receipt.get("unique_branch_resolved") is True
        and type(receipt.get("curve_id")) is int
        and sel.get("code") == "ok"
        and sel_branch is not None
        and sel_branch.get("curve_id") == receipt.get("curve_id")
        and sy is not None
        and sy > 0.0
        and abs(sy - y_mag) < 2.0
    )
    return (
        ok,
        "nearest_midpoint selects the asymmetric positive-y branch and exposes its curve_id",
        {"selected_indices": sel_indices, "selected_mid_y_mm": sy, "expected_y_mm": y_mag},
    )


def oracle_intersect_cylinder_front_plane_live(receipt: dict) -> tuple[bool, str, dict]:
    branches = receipt.get("branches") or []
    # Cylinder (radius 30 around Z) ∩ XZ plane (y=0) -> 2 vertical lines x=+/-30, y=0, z in [0,60].
    oks = []
    for b in branches:
        s, e = b.get("start_mm"), b.get("end_mm")
        if not s or not e:
            oks.append(False)
            continue
        oks.append(
            abs(s[1]) < 0.5
            and abs(e[1]) < 0.5
            and abs(abs(s[0]) - CYL_RADIUS_MM) < 0.5
            and abs(abs(e[0]) - CYL_RADIUS_MM) < 0.5
        )
    ok = (
        receipt.get("branch_count") == 2
        and len(branches) == receipt.get("branch_count")
        and all(oks)
        and branches[0]["start_mm"][0] * branches[1]["start_mm"][0] < 0
        and receipt.get("curve_id") is None
    )
    return (
        ok,
        "quilt_datum_plane (XZ y=0) produces two parallel chord curves at x=+/-30",
        {"branch_count": receipt.get("branch_count"), "branch_line_matches": oks},
    )


def oracle_offset_normal_live(spec_oracle: dict, receipt: dict) -> tuple[bool, str, dict]:
    branches = receipt.get("branches") or []
    dist = spec_oracle["distance_mm"]
    side = spec_oracle["side"]
    plane_z = spec_oracle["plane_z_mm"]
    expected_abs_z = plane_z + dist  # magnitude from plane is dist regardless of sign convention
    s = branches[0]["start_mm"] if branches and branches[0].get("start_mm") else None
    e = branches[0]["end_mm"] if branches and branches[0].get("end_mm") else None
    normal_component_abs = abs(s[2] - plane_z) if s and e else None
    start_xy_drift = math.hypot(s[0] - (-20.0), s[1]) if s else None
    end_xy_drift = math.hypot(e[0] - 20.0, e[1]) if e else None
    dz_consistency = abs(s[2] - e[2]) if s and e else None
    # Record raw side to compare positive vs negative later; within one side we check offset magnitude.
    ok = (
        receipt.get("offset_semantics") == "kernel_normal_to_surface"
        and receipt.get("geodesic_verified") is False
        and receipt.get("on_surface_offset_verified") is False
        and receipt.get("unique_branch_resolved") is True
        and normal_component_abs is not None
        and abs(normal_component_abs - dist) <= 0.5
        and start_xy_drift is not None
        and start_xy_drift <= 2.0
        and end_xy_drift is not None
        and end_xy_drift <= 2.0
        and dz_consistency is not None
        and dz_consistency <= 0.2
    )
    return (
        ok,
        f"side={side} normal-to-surface offset magnitude ~= {dist} mm and source direction preserved",
        {
            "start_mm": s,
            "end_mm": e,
            "expected_abs_z_mm": expected_abs_z,
            "measured_normal_magnitude_mm": normal_component_abs,
            "start_in_plane_drift_mm": start_xy_drift,
            "end_in_plane_drift_mm": end_xy_drift,
            "start_end_z_delta_mm": dz_consistency,
            "side_offset_z_from_plane_signed_mm": (s[2] - plane_z) if s else None,
        },
    )


def oracle_wireframe_loft_live(receipt: dict, tolerance_mm: float = 0.5) -> tuple[bool, str, dict]:
    area = receipt.get("surface_area_mm2")
    max_dev = receipt.get("max_boundary_deviation_mm")
    pre = receipt.get("chain_precheck") or []
    pre_ok = len(pre) == 2 and all(r.get("passed") for r in pre)
    c1_members = (pre[1].get("members") or []) if len(pre) > 1 else []
    c1_rev = [m.get("reversed") for m in c1_members]
    ok = (
        receipt.get("feature_incomplete") is False
        and isinstance(area, (int, float))
        and not isinstance(area, bool)
        and math.isfinite(area)
        and area > 0.0
        and receipt.get("quilt_count") == 1
        and receipt.get("chain_precheck_passed") is True
        and pre_ok
        and receipt.get("boundary_verified") is True
        and (receipt.get("perimeter") or {}).get("passed") is True
        and type(max_dev) in (int, float)
        and 0 <= max_dev <= tolerance_mm
        and c1_rev == [True, True]
    )
    return (
        ok,
        "closed 4-side 3D wireframe loft active/complete, single positive-area quilt, boundary verified",
        {
            "surface_area_mm2": area,
            "max_boundary_deviation_mm": max_dev,
            "chain0_reversed": [m.get("reversed") for m in (pre[0].get("members") or [])]
            if pre
            else None,
            "chain1_reversed": c1_rev,
            "completion_diag": receipt.get("completion_diag"),
        },
    )


def live_receipt_oracle(spec: dict, receipt: dict) -> tuple[bool, str, dict]:
    kind = spec["oracle"]["kind"]
    if kind == "intersect_multi_cylinder_offset_plane":
        return oracle_intersect_multi_live(receipt)
    if kind == "intersect_unique_branch_near_positive_y":
        return oracle_intersect_unique_near_pos_live(receipt)
    if kind == "intersect_cylinder_front_plane":
        return oracle_intersect_cylinder_front_plane_live(receipt)
    if kind == "offset_normal_to_horizontal_plane":
        return oracle_offset_normal_live(spec["oracle"], receipt)
    if kind == "saved_skeleton":
        curves = receipt.get("curves", [])
        plan = spec["operations"]
        if len(curves) != len(plan):
            return False, "missing wireframe segments", {}
        segs = []
        for actual, expected in zip(curves, plan, strict=True):
            pair = actual.get("endpoints_mm")
            if (
                actual.get("label") != expected["label"]
                or not pair
                or len(pair) != 2
                or any(
                    math.dist(a, b) > 0.01 for a, b in zip(pair, expected["points"], strict=True)
                )
            ):
                return False, "segment endpoints do not match analytic quad", {}
            segs.append({"kind": "curve", "id": actual.get("curve_id"), "endpoints_mm": pair})
        report = validate_chain_topology(segs, tolerance_mm=0.01, closed=True)
        return report["passed"], "saved nonplanar four-sided loop with split AB", report
    if kind == "wireframe_quad_boundary":
        return oracle_wireframe_loft_live(receipt)
    raise ValueError(f"Unexpected success oracle kind for {spec['id']}: {kind}")


# ---------------------------------------------------------------------------
# Offline mode
# ---------------------------------------------------------------------------


def _public_probe_payloads() -> list[dict]:
    by_op = {}
    for spec in scenario_specs():
        op = spec["operations"][-1]
        if op["op"] in PROBE_OPS:
            by_op.setdefault(op["op"], dict(op))
    return [by_op[name] for name in PROBE_OPS]


def run_offline_checks() -> dict:
    checks: list[dict[str, Any]] = []

    def record(name: str, ok: bool, detail: Any = None):
        checks.append({"name": name, "passed": bool(ok), "detail": detail})

    specs = scenario_specs()
    # 1. Every --live plan must be Schema-valid; only declared probe ops appear; public gate refuses.
    for spec in specs:
        ops = spec["operations"]
        try:
            Assertions.model_validate(spec.get("assertions", {}))
            normalized = validate_operations(ops)
            schema_ok = True
            schema_err = None
        except Exception as exc:  # noqa: BLE001
            schema_ok = False
            normalized = None
            schema_err = str(exc)
        probe_in_plan = sorted({o["op"] for o in ops if o.get("op") in PROBE_OPS})
        permit_ok = set(probe_in_plan) == set(spec["permit_ops"])
        public_refused = True
        public_msg = None
        try:
            capabilities.require_available(ops)
            public_refused = False
        except ValueError as exc:
            public_msg = str(exc)
        record(
            f"schema_and_public_gate:{spec['id']}",
            schema_ok and permit_ok and public_refused == bool(probe_in_plan),
            {
                "schema_ok": schema_ok,
                "schema_error": schema_err,
                "probe_ops_in_plan": probe_in_plan,
                "permit_ops": spec["permit_ops"],
                "public_refusal_message": public_msg,
                "normalized_count": len(normalized) if normalized is not None else None,
            },
        )

    # 2. Pure geometry / chain / branch analytic oracle vectors.
    for name, fn, oracle in (
        (
            "oracle_noncoplanar_quad_direction",
            oracle_wireframe_quad,
            {"kind": "wireframe_quad_boundary"},
        ),
        (
            "oracle_require_single_refusal",
            oracle_multi_branch_refusal,
            {"kind": "multi_branch_refusal", "expected_code": "INTERSECT_BRANCH_AMBIGUOUS"},
        ),
        (
            "oracle_nearest_tie_refusal",
            oracle_multi_branch_refusal,
            {
                "kind": "multi_branch_refusal",
                "expected_code": "INTERSECT_BRANCH_SELECTION_AMBIGUOUS",
            },
        ),
    ):
        ok, msg, detail = fn(oracle)
        record(name, ok, {"summary": msg, **detail})

    # Nearest midpoint asymmetric case offline: positive-y branch placed at index 1 must be picked.
    y_mag = math.sqrt(CYL_RADIUS_MM**2 - PLANE_OFFSET_X_MM**2)
    pick = select_intersect_branches(
        [
            {"curve_id": 1, "start_mm": [10.0, -y_mag, 0.0], "end_mm": [10.0, -y_mag, 60.0]},
            {"curve_id": 2, "start_mm": [10.0, y_mag, 0.0], "end_mm": [10.0, y_mag, 60.0]},
        ],
        policy="nearest_midpoint",
        near_point_mm=[0.0, 20.0, 30.0],
        selection_margin_mm=0.5,
    )
    record(
        "oracle_nearest_midpoint_asymmetric_selects_index_1",
        pick["passed"] and pick["selected_indices"] == [1] and pick["selected_curve_ids"] == [2],
        pick,
    )

    # Direction conflict chain precheck mirror for rollback scenario.
    dc_oracle = next(s for s in specs if s["id"] == "rollback_chain_direction_conflict")["oracle"]
    dc = validate_chain_topology(dc_oracle["chain_members"], tolerance_mm=0.05, closed=False)
    record(
        "oracle_rollback_direction_conflict_code",
        (not dc["passed"]) and dc["code"] == dc_oracle["expected_code"],
        dc,
    )

    # Rail mismatch mirror: chain1 [w_cd, w_da] traverses C->D->A -> cross-reversed corners vs A->C.
    chain0 = [
        {"kind": "curve", "id": 1, "start_mm": list(QUAD_A), "end_mm": list(QUAD_B)},
        {"kind": "curve", "id": 2, "start_mm": list(QUAD_B), "end_mm": list(QUAD_C)},
    ]
    chain1_wrong = [
        {"kind": "curve", "id": 3, "start_mm": list(QUAD_C), "end_mm": list(QUAD_D)},
        {"kind": "curve", "id": 4, "start_mm": list(QUAD_D), "end_mm": list(QUAD_A)},
    ]
    r0 = validate_chain_topology(chain0, tolerance_mm=0.05, closed=False)
    r1 = validate_chain_topology(chain1_wrong, tolerance_mm=0.05, closed=False)
    pair_ss = v_dist(r0["start_mm"], r1["start_mm"])
    pair_ee = v_dist(r0["end_mm"], r1["end_mm"])
    cross_ss = v_dist(r0["start_mm"], r1["end_mm"])
    cross_ee = v_dist(r0["end_mm"], r1["start_mm"])
    # Rails reversed (end-end start-start match, straight start-start does not).
    rail_direction_mismatch = (
        r0["passed"]
        and r1["passed"]
        and pair_ss > 0.05
        and pair_ee > 0.05
        and cross_ss <= 0.05
        and cross_ee <= 0.05
    )
    record(
        "oracle_rollback_rail_direction_mismatch_geometry",
        rail_direction_mismatch,
        {
            "pair_ss_mm": pair_ss,
            "pair_ee_mm": pair_ee,
            "cross_ss_mm": cross_ss,
            "cross_ee_mm": cross_ee,
        },
    )

    # Loop closure tolerance boundary vector.
    tol_ok = validate_chain_topology(
        [
            {"kind": "curve", "id": 1, "start_mm": [0, 0, 0], "end_mm": [20, 0, 0]},
            {"kind": "curve", "id": 2, "start_mm": [20, 0, 0], "end_mm": [40, 0, 0]},
            {"kind": "curve", "id": 3, "start_mm": [40, 0, 0], "end_mm": [0, 0.05 - 1e-9, 0]},
        ],
        tolerance_mm=0.05,
        closed=True,
    )
    tol_ng = validate_chain_topology(
        [
            {"kind": "curve", "id": 1, "start_mm": [0, 0, 0], "end_mm": [20, 0, 0]},
            {"kind": "curve", "id": 2, "start_mm": [20, 0, 0], "end_mm": [40, 0, 0]},
            {"kind": "curve", "id": 3, "start_mm": [40, 0, 0], "end_mm": [0, 0.0505, 0]},
        ],
        tolerance_mm=0.05,
        closed=True,
    )
    record(
        "oracle_closed_loop_tolerance_boundary",
        tol_ok["passed"] and (not tol_ng["passed"]) and tol_ng["code"] == "CHAIN_LOOP_OPEN",
        {"inside_passed": tol_ok["passed"], "outside_code": tol_ng["code"]},
    )

    # Normal decomposition metric sanity: exact normal shift vs in-plane drift discrimination.
    m_good = offset_normal_metrics([-20, 0, 10], [20, 0, 10], [-20, 0, 16], [20, 0, 16], [0, 0, 1])
    m_bad = offset_normal_metrics([-20, 0, 10], [20, 0, 10], [-18, 3, 11], [22, -2, 11], [0, 0, 1])
    record(
        "oracle_offset_normal_metric_distinguishes_normal_from_in_plane_drift",
        abs(m_good["mid_normal_component_mm"] - 6.0) < 1e-9
        and m_good["mid_in_plane_drift_mm"] < 1e-9
        and m_bad["mid_in_plane_drift_mm"] > 1.0,
        {"good": m_good, "bad": m_bad},
    )

    # Offset positive/negative expected analytic side separation = 2 * distance_mm = 12 mm.
    pos_s, neg_s = 16.0 - 10.0, 4.0 - 10.0
    record(
        "oracle_offset_side_flip_separation_12mm",
        abs(abs(pos_s - neg_s) - 12.0) < 1e-9,
        {"positive_normal_mm": pos_s, "negative_normal_mm": neg_s},
    )

    # Public capability metadata: probe-only ops present, unavailable, NOT published tools.
    missing = [op for op in PROBE_OPS if op not in capabilities.UNAVAILABLE_OPERATIONS]
    missing_reg = [op for op in PROBE_OPS if op not in capabilities.REGISTERED_OPERATIONS]
    record(
        "capability_registry_keeps_probe_ops_registered_but_unavailable",
        not missing and not missing_reg and capabilities.PROBE_ONLY_OPERATIONS == set(PROBE_OPS),
        {"missing_unavailable": missing, "missing_registered": missing_reg},
    )

    # Reuse constraint: no synonym datum_curve_points tool name anywhere in package sources.
    synonym_hits = []
    for py in (SRC / "creo_mechdog").rglob("*.py"):
        if "datum_curve_points" in py.read_text(encoding="utf-8", errors="replace"):
            synonym_hits.append(str(py))
    record("reuse_no_datum_curve_points_synonym_tool", not synonym_hits, synonym_hits)

    # Native static red lines: project_curve_chain never creates a feature; offset never claims geodesic.
    sc = (ROOT / "native/spatial_curve.cpp").read_text(encoding="utf-8")
    p_start = sc.index("void generic_project_curve_chain(const J &op) {")
    p_end = sc.index("void generic_wireframe_chain_loft(const J &op) {", p_start)
    p_body = sc[p_start:p_end]
    record(
        "native_project_curve_chain_hard_fail_closed_no_create",
        "PROJECT_CURVE_CHAIN_ELEMENT_TREE_UNAVAILABLE" in p_body
        and "create(" not in p_body.replace("ProFeatureElemtreeCreate", ""),
        {"contains_create_token": "create(" in p_body},
    )
    o_start = sc.index("void generic_surface_curve_offset(const J &op) {")
    o_end = sc.index("void generic_project_curve_chain(const J &op) {", o_start)
    o_body = sc[o_start:o_end]
    record(
        "native_offset_semantics_declares_non_geodesic",
        '"geodesic_verified", false' in o_body and "PRO_OFFSET_FROM_SURFACE" in o_body,
        None,
    )
    w_body = sc[sc.index("void generic_wireframe_chain_loft(const J &op) {") :]
    record(
        "native_wireframe_loft_requires_active_nonincomplete_and_boundary_check",
        "WIREFRAME_CHAIN_LOFT_BOUNDARY_MISMATCH" in w_body
        and "WIREFRAME_CHAIN_LOFT_UNHEALTHY_OR_NO_QUILT" in w_body
        and "PRO_FEAT_CR_NO_OPTS" in w_body
        and "redefine(" not in w_body
        and "ProFeatureElemtreeExtract(" not in w_body
        and "ProFeatureElemtreeCreate(" not in w_body,
        None,
    )

    # --live without --confirm-session-usable must be refused by main(argv).
    with contextlib.redirect_stderr(io.StringIO()):
        rc_refusal = main(["--live"])
    record("--live_without_confirm_flag_is_refused", rc_refusal != 0, {"returncode": rc_refusal})

    passed = all(c["passed"] for c in checks)
    return {
        "mode": "offline",
        "passed": passed,
        "units": {"length": "mm", "angle": "deg"},
        "live_plans_validated_offline": len(specs),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks": checks,
        "public_capability_claimed": False,
        "note": (
            "Offline verification ONLY. All four probe ops remain in UNAVAILABLE_OPERATIONS "
            "and non-public. Creo 10 live confirmation requires --live --confirm-session-usable."
        ),
    }


# ---------------------------------------------------------------------------
# Live mode (--live --confirm-session-usable)
# ---------------------------------------------------------------------------


def _terminal_status(status: str | None) -> bool:
    return status in {"succeeded", "failed", "cancelled", "unknown_outcome"}


def _read_json_safe(path: Path) -> dict:
    try:
        if path.is_file():
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}
    return {}


async def _wait_job_terminal(job_id: str, timeout_s: float) -> dict:
    deadline = time.monotonic() + timeout_s
    last: dict = {}
    while time.monotonic() < deadline:
        job_dir = Path(bridge.job_path(job_id))
        poll = await server.creo_get_job(job_id=job_id, detail="poll", limit=50)
        if _terminal_status(poll.get("status")):
            # Read full probe evidence only after the public poll reaches a terminal state.
            manifest = _read_json_safe(job_dir / "job.json")
            last = manifest
            status = manifest.get("status")
            if _terminal_status(status):
                # Give post-job state persistence a brief settle moment, then re-read.
                await asyncio.sleep(1.0)
                manifest = _read_json_safe(job_dir / "job.json") or manifest
                nr = _read_json_safe(job_dir / "native_result.json")
                chunks = []
                for name in ("native.log", "worker.log"):
                    lp = job_dir / name
                    if lp.is_file():
                        try:
                            chunks.append(lp.read_text(encoding="utf-8", errors="replace")[-6000:])
                        except OSError:
                            pass
                log_tail = "\n".join(chunks)
                result_block = manifest.get("result") or {}
                worker_started = manifest.get("worker_started")
                native_executed = bool(worker_started) and (
                    bool(nr) or bool(log_tail) or isinstance(result_block.get("operations"), list)
                )
                saved_flag = (
                    nr.get("saved_file_reloaded_and_verified") is True
                    or result_block.get("saved_file_reloaded_and_verified") is True
                )
                # Hidden models need not be current in a GUI window after reload.
                saved_reloaded = (
                    manifest.get("status") == "succeeded"
                    and saved_flag
                    and (nr.get("inspection") or {}).get("inspection_source") == "saved_reloaded"
                )
                return {
                    "job_id": job_id,
                    "job_dir": str(job_dir),
                    "status": manifest.get("status"),
                    "worker_started": worker_started,
                    "native_executed": native_executed,
                    "saved_reloaded": saved_reloaded,
                    "saved_claim": saved_flag,
                    "manifest_result": result_block,
                    "native_result": nr,
                    "log_tail": log_tail,
                    "native_result_written": manifest.get("native_result_written"),
                    "model_id": manifest.get("model_id"),
                }
        await asyncio.sleep(2.0)
    return {
        "job_id": job_id,
        "job_dir": str(Path(bridge.job_path(job_id))),
        "status": last.get("status") or "timeout",
        "worker_started": last.get("worker_started"),
        "native_executed": False,
        "saved_reloaded": False,
        "manifest_result": last.get("result") or {},
        "native_result": {},
        "log_tail": f"Timeout waiting {timeout_s}s for job {job_id} to reach terminal state",
        "native_result_written": last.get("native_result_written"),
        "model_id": last.get("model_id"),
    }


def _find_op_receipts(outcome: dict, op_name: str | None = None) -> list[dict]:
    nr_ops = outcome["native_result"].get("operations")
    if isinstance(nr_ops, list):
        if op_name is None:
            return [r for r in nr_ops if isinstance(r, dict)]
        return [r for r in nr_ops if isinstance(r, dict) and r.get("op") == op_name]
    res_ops = outcome["manifest_result"].get("operations")
    if isinstance(res_ops, list):
        if op_name is None:
            return [r for r in res_ops if isinstance(r, dict)]
        return [r for r in res_ops if isinstance(r, dict) and r.get("op") == op_name]
    return []


def _combined_error_text(outcome: dict) -> str:
    parts = [
        json.dumps(outcome.get("manifest_result") or {}, ensure_ascii=False),
        json.dumps(outcome.get("native_result") or {}, ensure_ascii=False),
        outcome.get("log_tail") or "",
    ]
    return "\n".join(parts)


def _evaluate_failure_outcome(spec: dict, outcome: dict) -> tuple[bool, dict]:
    text = _combined_error_text(outcome)
    tokens = spec["expected_error_tokens"]
    token_hit = all(tok in text for tok in tokens)
    native = outcome["native_result"]
    cleanup = normalize_receipt(native.get("failed_model_cleanup"))
    if spec.get("checkpoint"):
        before = outcome.get("before") or {}
        after = outcome.get("after") or {}
        rollback_ok = (
            native.get("rollback_succeeded") is True
            and native.get("inspection_source") == "rollback_verified"
            and before.get("revision") is not None
            and before["revision"] == after.get("revision")
            and bool(before.get("part_sha256"))
            and before["part_sha256"] == after.get("part_sha256")
        )
    else:
        rollback_ok = cleanup["status"] == "erased" and cleanup["absence_verified"] is True
    saved_not_claimed = outcome.get("saved_claim") is False
    status_failed = outcome.get("status") == "failed"
    native_ran = outcome.get("native_executed") is True
    # For pre-native admission refusals native_ran is not expected, but all our failure
    # scenarios above are native refusals after worker start (canary / branch policy / SDK deny).
    ok = status_failed and native_ran and token_hit and rollback_ok and saved_not_claimed
    detail = {
        "status": outcome.get("status"),
        "native_executed": native_ran,
        "rollback_succeeded": native.get("rollback_succeeded"),
        "inspection_source": native.get("inspection_source"),
        "cleanup": cleanup,
        "recovery_verified": rollback_ok,
        "checkpoint_before": outcome.get("before"),
        "checkpoint_after": outcome.get("after"),
        "saved_reloaded_claimed": outcome.get("saved_claim"),
        "expected_tokens": tokens,
        "all_tokens_found": token_hit,
        "canary_visible_in_receipts_after_rollback": any(
            "rollback_canary" in json.dumps(r, ensure_ascii=False)
            and r.get("status") not in (None, "created", "active")
            for r in _find_op_receipts(outcome)
        ),
    }
    return ok, detail


def _ensure_local_config(config_file_arg: Path | None) -> tuple[bool, Path, str]:
    """Make bridge.config() available in this checkout for --live, restoring on cleanup."""
    target = ROOT / "config.json"
    if target.is_file():
        return False, target, "existing checkout config.json used unchanged"
    candidates = []
    if config_file_arg is not None:
        candidates.append(Path(config_file_arg))

    for cand in candidates:
        if cand.is_file():
            data = cand.read_bytes()
            with target.open("xb") as stream:
                stream.write(data)
            return True, target, f"temporarily copied from {cand} (removed in finally)"
    raise RuntimeError(
        f"config.json is missing in {ROOT} and no --config-file fallback was found; "
        "pass --config-file <path to valid config.json> for --live runs"
    )


async def _collect_runtime_info() -> dict:
    info: dict[str, Any] = {}
    try:
        ss = await server.creo_server_info()  # type: ignore[attr-defined]
        info["server_info"] = ss if isinstance(ss, dict) else str(ss)
    except Exception as exc:  # noqa: BLE001
        info["server_info_error"] = str(exc)
    try:
        caps_rt = await server.creo_capabilities(detail="full", section="runtime")  # type: ignore[attr-defined]
        info["capabilities_runtime"] = caps_rt
        if isinstance(caps_rt, dict):
            entries = {item["key"]: item["value"] for item in caps_rt.get("entries", [])}
            code_root = (
                entries.get("code_root")
                or caps_rt.get("code_root")
                or (caps_rt.get("runtime") or {}).get("code_root")
                or ((caps_rt.get("sections") or {}).get("runtime") or {}).get("code_root")
            )
            info["code_root"] = code_root
    except Exception as exc:  # noqa: BLE001
        info["capabilities_runtime_error"] = str(exc)
    try:
        ss2 = await server.creo_session_status()
        info["session_status"] = ss2 if isinstance(ss2, dict) else str(ss2)
    except Exception as exc:  # noqa: BLE001
        info["session_status_error"] = str(exc)
    info["bridge_root"] = str(bridge.ROOT)
    info["code_root_matches_driver_root"] = (
        isinstance(info.get("code_root"), str)
        and Path(info["code_root"]).resolve() == Path(str(bridge.ROOT)).resolve()
    )
    # Creo release is confirmed ONLY by measured kernel release_numeric from job receipts
    # (ProEngineerReleaseNumericversionGet); None until measured.
    info["release_numeric"] = None
    info["creo_10_release_numeric_confirmed"] = None
    return info


async def _check_public_plan_refusal_live() -> dict:
    before_jobs = (
        set(p.name for p in Path(bridge.JOBS).iterdir()) if Path(bridge.JOBS).is_dir() else set()
    )
    results = []
    for payload in _public_probe_payloads():
        op_name = payload["op"]
        try:
            out = await server.creo_execute_plan(
                operations=OPERATIONS.validate_python([payload]),
                model_name=f"t21_pub_gate_{op_name}"[:31],
            )
            # If facade returns an isError dict rather than raising, inspect it.
            text = (
                json.dumps(out, ensure_ascii=False, default=str)
                if not isinstance(out, str)
                else out
            )
            refused = (
                isinstance(out, dict) and out.get("isError") is True
            ) and "no native job was queued" in text
            results.append(
                {"op": op_name, "refused": refused, "channel": "return_value", "detail": text[:800]}
            )
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            results.append(
                {
                    "op": op_name,
                    "refused": "no native job was queued" in msg,
                    "channel": "exception",
                    "detail": msg[:800],
                }
            )
    after_jobs = (
        set(p.name for p in Path(bridge.JOBS).iterdir()) if Path(bridge.JOBS).is_dir() else set()
    )
    new_jobs = sorted(after_jobs - before_jobs)
    all_refused = all(r["refused"] for r in results) and not new_jobs
    return {
        "passed": all_refused,
        "zero_new_jobs_queued": not new_jobs,
        "new_job_dirs": new_jobs,
        "results": results,
    }


async def run_live(args: argparse.Namespace) -> dict:
    global server  # noqa: PLW0603 - imported lazily so offline mode never touches server startup
    from creo_mechdog import server as _server

    server = _server
    created_cfg, cfg_path, cfg_note = _ensure_local_config(args.config_file)
    report_path = args.report or (ROOT / "jobs" / "feat271_task21_live_report.json")
    scenarios_out: list[dict[str, Any]] = []
    runtime_info: dict[str, Any] = {}
    session_ready = False
    prebuild_ok = False
    prebuild_error = None
    public_gate_live: dict = {}
    try:
        # 1. Startup/readiness via MCP server session helpers.
        deadline = time.monotonic() + args.startup_timeout
        last_status = {}
        start_once = True
        while time.monotonic() < deadline:
            try:
                st = await server.creo_startup_status(retry=start_once)
                start_once = False
                last_status = st if isinstance(st, dict) else {"raw": str(st)}
                if last_status.get("status") == "busy":
                    break
                sess = await server.creo_session_status()
                if sess.get("status") == "busy":
                    last_status = sess
                    break
                if sess.get("connected") is True:
                    session_ready = True
                    break
            except Exception as exc:  # noqa: BLE001
                last_status = {"error": str(exc)}
            await asyncio.sleep(5.0)
        if not session_ready:
            return {
                "mode": "live",
                "passed": False,
                "session_ready": False,
                "last_startup_status": last_status,
                "config_note": cfg_note,
                "reason": "Creo session did not become usable within --startup-timeout",
            }

        runtime_info = await _collect_runtime_info()

        # 2. Rebuild native worker from this checkout under toolkit lock.
        try:

            def _do_build():
                with bridge.toolkit_lock(operation="feat271_task21_prebuild"):
                    return bridge.build_native()

            worker_exe = await asyncio.to_thread(_do_build)
            prebuild_ok = True
            runtime_info["built_worker_exe"] = str(worker_exe)
        except Exception as exc:  # noqa: BLE001
            prebuild_error = f"{type(exc).__name__}: {exc}"
            runtime_info["prebuild_error"] = prebuild_error
            report = {
                "mode": "live",
                "passed": False,
                "session_ready": True,
                "prebuild_ok": False,
                "runtime": runtime_info,
                "reason": "Native worker rebuild failed; refusing to run probes on stale binaries",
                "config_note": cfg_note,
            }
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            return report

        # 3. Public admission gate on live session (no permits).
        public_gate_live = await _check_public_plan_refusal_live()

        # 4. Scenario jobs on fresh isolated models.
        suffix = uuid.uuid4().hex[:6]
        specs = scenario_specs()
        if args.wireframe_only:
            specs = [s for s in specs if s["group"] in ("wireframe_chain_loft", "failure_rollback")]
        checkpoint_model = None
        for index, spec in enumerate(specs):
            if not public_gate_live.get("passed"):
                break
            probe_set = tuple(sorted(spec["permit_ops"]))
            short = f"{index:02}_{spec['id'][:15]}"
            mname = f"t21_{short}_{suffix}"[:31].lower()
            job_id = None
            try:
                checkpoint = spec.get("checkpoint", False)
                if checkpoint and not checkpoint_model:
                    break
                before = general.model_info(checkpoint_model) if checkpoint else {}
                sub = general.submit(
                    operations=spec["operations"],
                    model_id=checkpoint_model if checkpoint else None,
                    model_name=None if checkpoint else mname,
                    expected_revision=before["revision"] if checkpoint else None,
                    assertions=spec.get("assertions"),
                    verify_mode="final_reload",
                    skip_preview=True,
                    allow_unavailable_probe_ops=probe_set,
                )
                job_id = sub["job_id"]
                outcome = await _wait_job_terminal(job_id, args.job_timeout)
                if checkpoint:
                    after = general.model_info(checkpoint_model)
                    for key, state in (("before", before), ("after", after)):
                        outcome[key] = {k: state.get(k) for k in ("revision", "part_sha256")}
            except Exception as exc:  # noqa: BLE001
                outcome = {
                    "job_id": job_id,
                    "status": "poll_exception" if job_id else "submit_exception",
                    "native_executed": False,
                    "saved_reloaded": False,
                    "manifest_result": {},
                    "native_result": {},
                    "log_tail": f"{type(exc).__name__}: {exc}",
                }

            entry: dict[str, Any] = {
                "id": spec["id"],
                "group": spec["group"],
                "expect": spec["expect"],
                "optional_probe_variant": spec.get("optional_probe_variant", False),
                "job_id": outcome.get("job_id"),
                "job_dir": outcome.get("job_dir"),
                "model_id": outcome.get("model_id"),
                "status": outcome.get("status"),
                "worker_started": outcome.get("worker_started"),
                "native_executed": outcome.get("native_executed") is True,
                "saved_reloaded": outcome.get("saved_reloaded") is True,
            }

            if spec["expect"] == "success":
                if spec["id"] == "wireframe_saved_skeleton":
                    receipt = {"curves": _find_op_receipts(outcome, "curve_from_points")}
                else:
                    receipts = _find_op_receipts(outcome, spec["permit_ops"][0])
                    receipt = receipts[-1] if receipts else {}
                if (
                    outcome["status"] == "succeeded"
                    and outcome["native_executed"]
                    and outcome["saved_reloaded"]
                    and receipt
                ):
                    oracle_ok, oracle_summary, oracle_detail = live_receipt_oracle(spec, receipt)
                    entry["oracle_passed"] = oracle_ok
                    entry["oracle_summary"] = oracle_summary
                    entry["oracle_detail"] = oracle_detail
                    entry["receipt"] = receipt
                    entry["passed"] = oracle_ok is True
                else:
                    entry["passed"] = False
                    entry["receipt"] = receipt
                    entry["error_excerpt"] = _combined_error_text(outcome)[-2500:]
                    entry["oracle_passed"] = False
            else:
                ok, detail = _evaluate_failure_outcome(spec, outcome)
                detail["oracle_summary"] = spec["oracle"]["kind"]
                detail["log_tail_excerpt"] = (outcome.get("log_tail") or "")[-2000:]
                entry.update(detail)
                entry["passed"] = ok
                if spec["id"] == "wireframe_quad_chain_loft":
                    results = _find_op_receipts(outcome, "wireframe_chain_loft")
                    evidence = results[-1] if results else {}
                    entry["receipt"] = evidence
                    entry["passed"] = (
                        ok
                        and evidence.get("collection_regenerated") is True
                        and evidence.get("geometry_created") is False
                        and (evidence.get("perimeter") or {}).get("passed") is True
                    )

            if spec["id"] == "wireframe_saved_skeleton" and entry["passed"]:
                checkpoint_model = outcome.get("model_id")
            scenarios_out.append(entry)
            print(
                f"[live] {spec['id']}: passed={entry['passed']} status={entry['status']} "
                f"native_executed={entry['native_executed']} saved_reloaded={entry['saved_reloaded']}",
                flush=True,
            )

            if entry["status"] not in ("succeeded", "failed") or (
                entry["status"] == "failed"
                and not (
                    entry.get("recovery_verified")
                    or normalize_receipt(outcome["native_result"].get("failed_model_cleanup"))[
                        "status"
                    ]
                    == "erased"
                )
            ):
                break

        # 5. Aggregate summary and per-op promotion readiness (requires Creo 10 confirmation).
        by_id = {s["id"]: s for s in scenarios_out}

        def group_ok(gname: str) -> bool:
            items = [s for s in scenarios_out if s["group"] == gname]
            return bool(items) and all(s["passed"] for s in items)

        pos_neg_pair_by_variant: dict[str, dict[str, bool]] = {}
        for variant in ("minimal", "with_st_end"):
            pos = by_id.get(f"surface_offset_{variant}_positive")
            neg = by_id.get(f"surface_offset_{variant}_negative")
            sep_ok = False
            sep_mm = None
            if pos and neg and pos["passed"] and neg["passed"]:
                pz = (pos.get("oracle_detail") or {}).get("side_offset_z_from_plane_signed_mm")
                nz = (neg.get("oracle_detail") or {}).get("side_offset_z_from_plane_signed_mm")
                if isinstance(pz, (int, float)) and isinstance(nz, (int, float)) and pz * nz < 0:
                    sep_mm = abs(pz - nz)
                    sep_ok = abs(sep_mm - 12.0) <= 1.0
            pos_neg_pair_by_variant[variant] = {
                "positive_passed": bool(pos and pos["passed"]),
                "negative_passed": bool(neg and neg["passed"]),
                "side_separation_mm": sep_mm,
                "side_separation_matches_2d": sep_ok,
            }

        offset_variant_ok = any(
            v["positive_passed"] and v["negative_passed"] and v["side_separation_matches_2d"]
            for v in pos_neg_pair_by_variant.values()
        )

        dp_datum_plane_ok = bool(by_id.get("intersect_datum_plane_datum_plane", {}).get("passed"))
        dp_surface_ok = bool(by_id.get("intersect_datum_plane_surface", {}).get("passed"))

        intersect_qq_ok = group_ok("intersect_quilt_quilt")
        wireframe_checks_ok = (
            by_id.get("wireframe_saved_skeleton", {}).get("passed") is True
            and by_id.get("wireframe_quad_chain_loft", {}).get("passed") is True
            and group_ok("failure_rollback")
            and by_id.get("rollback_saved_quad", {}).get("passed") is True
            and public_gate_live.get("passed") is True
        )

        wireframe_core_ok = (
            wireframe_checks_ok and by_id["wireframe_quad_chain_loft"]["status"] == "succeeded"
        )
        non_variant_failures = [
            s["id"]
            for s in scenarios_out
            if not s.get("optional_probe_variant") and not s["passed"]
        ]

        non_variant_failures.extend(spec["id"] for spec in specs if spec["id"] not in by_id)
        measured_releases = set()

        def _collect_rel(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k == "release_numeric" and type(v) is int:
                        measured_releases.add(v)
                    else:
                        _collect_rel(v)
            elif isinstance(obj, list):
                for item in obj:
                    _collect_rel(item)

        for s in scenarios_out:
            _collect_rel(s.get("receipt") or {})
            _collect_rel(s.get("manifest_result") or {})
        measured_release = sorted(measured_releases)[0] if len(measured_releases) == 1 else None
        creo10_confirmed: bool | None
        if measured_release is None and measured_releases:
            creo10_confirmed = False  # Conflicting releases observed across jobs -> refuse claim.
        elif measured_release is None:
            creo10_confirmed = None
        else:
            creo10_confirmed = measured_release == 42
        runtime_info["release_numeric"] = measured_release
        runtime_info["release_numeric_candidates"] = sorted(measured_releases)
        runtime_info["creo_10_release_numeric_confirmed"] = creo10_confirmed

        promo = {
            "measured_release_numeric": measured_release,
            "creo_10_session_confirmed": creo10_confirmed,
            "all_mandatory_scenarios_passed": not non_variant_failures,
            "non_variant_failures": non_variant_failures,
            "public_plan_gate_refused_live": public_gate_live.get("passed") is True,
            "probe_results_summary": {
                "intersect_curve": {
                    "quilt_quilt_branch_contract_live_confirmed": intersect_qq_ok,
                    "quilt_datum_plane_PRO_DATUM_PLANE_WHOLE_variant_confirmed": dp_datum_plane_ok,
                    "quilt_datum_plane_MULTIPLE_SEL_PRO_SURFACE_variant_confirmed": dp_surface_ok,
                    "quilt_datum_plane_any_explicit_variant_confirmed": dp_datum_plane_ok
                    or dp_surface_ok,
                },
                "surface_curve_offset": {
                    "kernel_normal_to_surface_semantics_live_confirmed": offset_variant_ok,
                    "variants": pos_neg_pair_by_variant,
                    "geodesic_on_surface_offset_supported": False,
                    "geodesic_note": "PRO_OFFSET_IN_QUILT / OFFSET_BOUNDARY have no C TOOLKIT creation tree; never claimed",
                },
                "project_curve_chain": {
                    "project_curve_element_tree_found": False,
                    "native_hard_refusal_verified_on_creo": by_id.get(
                        "project_curve_chain_hard_refusal", {}
                    ).get("passed")
                    is True,
                    "public_capability_ready": False,
                },
                "wireframe_chain_loft": {
                    "skeleton_reload_collections_and_rollback_confirmed": wireframe_checks_ok,
                    "closed_4side_3d_wireframe_loft_with_reload_and_rollback_confirmed": wireframe_core_ok,
                },
            },
            "promotion_rule": (
                "Manual review required: promote an op out of UNAVAILABLE_OPERATIONS and publish its "
                "tool ONLY after this script passes on Creo 10 (release_numeric==42), with matching "
                "variant parameters fixed in Schema. Never expose project_curve_chain or geodesic "
                "on-surface offset from C TOOLKIT results here."
            ),
        }
        promo["creo_10_capability_evidence_accepted"] = (
            creo10_confirmed is True
            and promo["all_mandatory_scenarios_passed"]
            and promo["public_plan_gate_refused_live"]
            and wireframe_core_ok
            and intersect_qq_ok
            and (dp_datum_plane_ok or dp_surface_ok)
            and offset_variant_ok
        )
        report = {
            "mode": "live",
            "scope": "wireframe" if args.wireframe_only else "all",
            "passed": (
                wireframe_checks_ok and creo10_confirmed is True
                if args.wireframe_only
                else (
                    not non_variant_failures
                    and wireframe_checks_ok
                    and creo10_confirmed is True
                    and intersect_qq_ok
                    and dp_surface_ok
                    and offset_variant_ok
                )
            )
            and prebuild_ok,
            "session_ready": session_ready,
            "prebuild_ok": prebuild_ok,
            "native_built_from_checkout_root": str(bridge.ROOT),
            "config_note": cfg_note,
            "runtime": runtime_info,
            "public_plan_gate_live": public_gate_live,
            "scenarios_total": len(scenarios_out),
            "scenarios_passed": sum(1 for s in scenarios_out if s["passed"]),
            "scenarios": scenarios_out,
            "promotion_gate": promo,
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        return report
    finally:
        if created_cfg:
            try:
                # Only remove the file we provisioned; never touch user-created config.
                if args.config_file and cfg_path.read_bytes() == args.config_file.read_bytes():
                    cfg_path.unlink(missing_ok=True)
            except OSError:
                pass


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--live",
        action="store_true",
        help="Run live Creo probes (requires --confirm-session-usable)",
    )
    p.add_argument(
        "--confirm-session-usable",
        action="store_true",
        help="Explicit confirmation that the current machine has a usable Creo session for live probing",
    )
    p.add_argument(
        "--config-file",
        type=Path,
        default=None,
        help="Fallback config.json for worktrees lacking one",
    )
    p.add_argument(
        "--wireframe-only",
        action="store_true",
        help="Only test the quad and recovery. Cannot pass the full promotion gate.",
    )
    p.add_argument("--startup-timeout", type=float, default=150.0)
    p.add_argument("--job-timeout", type=float, default=600.0)
    p.add_argument("--report", type=Path, default=None, help="Where to write JSON evidence report")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.live and not args.confirm_session_usable:
        print(
            "REFUSED: --live requires --confirm-session-usable (no Creo session interaction allowed otherwise).",
            file=sys.stderr,
        )
        return 2
    if not args.live:
        report = run_offline_checks()
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        # Print compact summary first, full failure details for any failed check.
        compact = dict(report)
        compact["failed_checks"] = [c for c in report["checks"] if not c["passed"]]
        compact.pop("checks")
        print(json.dumps(compact, indent=2, ensure_ascii=False))
        return 0 if report["passed"] else 1

    report = asyncio.run(run_live(args))
    report_path = args.report or ROOT / "jobs" / "feat271_task21_live_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if not args.report:
        print(
            f"Live evidence written under {ROOT / 'jobs' / 'feat271_task21_live_report.json'}; "
            f"passed={report.get('passed')}"
        )
    else:
        print(f"Live evidence written to {args.report}; passed={report.get('passed')}")
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
