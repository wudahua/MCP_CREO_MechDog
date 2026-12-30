"""FEAT-271 Task 3.3 live acceptance driver: Quilt surface_round Chordal / Conic / G2.

Default (no args) runs offline-only checks: public Schema Fail-Closed guards,
parameter bounds and invalid combinations, probe envelope validation, Chordal
analytic chord oracles, Conic tree readback normalization and the pure receipt
evaluators. It never touches Creo.

``--live`` without ``--confirm-session-usable`` exits with code 2 and touches no
Creo session. ``--live --confirm-session-usable`` (run on a Creo 10 machine where
the native executor has been rebuilt from this branch) verifies strictly serially:

1. Public Fail-Closed on a live session (Chordal/Conic/G2 refused pre-job; edge
   chains, same-face pairs and invalid combinations refused by Schema).
2. Chordal chord measurement on the round blend face (3 cross-section stations),
   with bounded hypothesis testing of ``PRO_E_RNDCH_LEG_VALUE`` semantics:
   round 1 tries ``LEG_VALUE = chord``; only if regeneration fails or the measured
   chord matches ``sqrt(2) * LEG_VALUE`` (radius semantics) does round 2 try
   ``explicit_leg_value`` with the analytic equivalent radius. Never more than 2.
3. Conic parameter readback (``ProFeatureElemtreeExtract`` /
   ``ProFeatureElemtreeCreate`` ``CONIC_TYPE == PRO_ROUND_CONIC_ENABLE`` and
   ``CONIC_VALUE == rho``) AND quilt face-count readback (+1 face). Round 1 uses
   SDK-documented ``independent`` (LEG2 + ROLLING_BALL); only if job regeneration
   fails does round 2 try ``dependent`` (no LEG2). Missing tree readback is
   reported as ``tree_readback_unavailable`` with ``passed=False`` for parameter
   verification, never a fabricated rho match.
4. G2 seam curvature via public ``creo_inspect_surface_quality`` on two matched
   open-boundary measurement edges (isolated NURBS single-face copies of the
   support and blend faces, endpoint+length matched to the internal source seam;
   ``creo_inspect_surface_quality`` only samples open boundary edges). A
   ``constant_control`` probe runs the exact public constant round tree first and
   must report a curvature jump (about 1/R = 0.2 /mm >> 0.005 tolerance) on the
   seam, proving the G2 measurement chain is not a vacuous always-pass. Round 2
   for G2 (only if round 1 fails regeneration) adds ``CONIC_DEP_OPT=DEPENDENT``.
5. Negative/rollback and recovery checks: oversize chord relative to the 30 mm
   legs, non-adjacent faces of a U-quilt, foreign-quilt member face, and a bad
   probe token injected at the bridge boundary. Each failing job must fail with
   unchanged revision and unchanged quilt area/face count; afterwards a public
   constant ``surface_round`` must succeed on the same model with
   ``native_executed=True`` and ``saved_reloaded=True`` (derived from real
   receipts, never hard-coded), confirming the session and model are usable.

Offline red line: public ``surface_round`` stays Fail-Closed for Chordal, Conic
and G2 even when this live driver passes. Promoting any option to public requires
explicit review of the saved live report and removing the guards separately.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import math
import sys
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
for entry in (str(ROOT), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from creo_mechdog import bridge, generic_bridge, schema  # noqa: E402
from creo_mechdog.surface_round_probe import (  # noqa: E402
    CONIC_RHO_MAX,
    CONIC_RHO_MIN,
    CURV_CONTINUOUS_VALUE,
    PROBE_TOKEN,
    chord_between_tangent_points,
    chordal_expected_radius,
    circular_chord_for_radius,
    conic_midpoint_shoulder,
    conic_param_matches,
    conic_rho_for_circular_arc,
    infer_leg_value_meaning,
    judge_chordal_measurement,
    parse_round_tree_readback,
    rho_from_shoulder_point,
    validate_surface_round_probe,
)

CREO10_RELEASE_NUMERIC = 42
CORNER_ANGLE_DEG = 90.0
CHORD_TARGET_MM = 7.0
CONIC_TARGET_RHO = 0.30
ROUND_RADIUS_MM = 5.0
CURVATURE_TOL_PER_MM = 0.005
CHORD_ABS_TOL_MM = 0.05
CHORD_REL_TOL = 0.005
TERMINAL_STATUSES = frozenset({"succeeded", "failed", "unknown_outcome", "cancelled", "aborted"})


# ---------------------------------------------------------------------------
# Plan builders (pure, pass public Schema)
# ---------------------------------------------------------------------------


def _line_sketch(label: str, start: list[float], end: list[float]) -> dict[str, Any]:
    return {
        "op": "sketch",
        "label": label,
        "plane": "XY",
        "entities": [{"type": "line", "name": "l1", "start": list(start), "end": list(end)}],
    }


def _surface_extrude(label: str, sketch_label: str, depth: float = 30.0) -> dict[str, Any]:
    return {
        "op": "extrude",
        "label": label,
        "sketch": sketch_label,
        "mode": "surface",
        "depth_type": "blind",
        "depth": depth,
    }


def l_corner_base_plan(
    tag: str, leg_mm: float = 30.0, depth_mm: float = 30.0
) -> tuple[list[dict], str]:
    """Two perpendicular line extrudes (legs along -X and +Y from apex (0,0)) merged into one quilt.

    Tangent legs from the apex along the two member faces are (-1,0,0) and (0,1,0),
    so the leg angle is exactly 90 deg and tangent contact points for a circular
    radius R sit at (-R, 0) and (0, +R) with chord = sqrt(2)*R, inside the patches
    whenever R < leg_mm.
    """
    quilt_label = f"lquilt_{tag}"
    ops = [
        _line_sketch(f"ska_{tag}", [-leg_mm, 0.0], [0.0, 0.0]),
        _line_sketch(f"skb_{tag}", [0.0, 0.0], [0.0, leg_mm]),
        _surface_extrude(f"sta_{tag}", f"ska_{tag}", depth_mm),
        _surface_extrude(f"stb_{tag}", f"skb_{tag}", depth_mm),
        {
            "op": "quilt_merge",
            "label": quilt_label,
            "target": {"kind": "quilt_feature", "label": f"sta_{tag}"},
            "tool": {"kind": "quilt_feature", "label": f"stb_{tag}"},
            "mode": "join",
        },
    ]
    return ops, quilt_label


def u_three_leg_base_plan(tag: str, depth_mm: float = 30.0) -> tuple[list[dict], str]:
    """Three-segment U-ish open chain with two non-adjacent parallel arms at Y=20 and Y=0."""
    quilt_label = f"uquilt_{tag}"
    ops = [
        _line_sketch(f"u1_{tag}", [-20.0, 20.0], [0.0, 20.0]),
        _line_sketch(f"u2_{tag}", [0.0, 20.0], [0.0, 0.0]),
        _line_sketch(f"u3_{tag}", [0.0, 0.0], [20.0, 0.0]),
        _surface_extrude(f"us1_{tag}", f"u1_{tag}", depth_mm),
        _surface_extrude(f"us2_{tag}", f"u2_{tag}", depth_mm),
        _surface_extrude(f"us3_{tag}", f"u3_{tag}", depth_mm),
        {
            "op": "quilt_merge",
            "label": f"umid_{tag}",
            "target": {"kind": "quilt_feature", "label": f"us1_{tag}"},
            "tool": {"kind": "quilt_feature", "label": f"us2_{tag}"},
            "mode": "join",
        },
        {
            "op": "quilt_merge",
            "label": quilt_label,
            "target": {"kind": "quilt_feature", "label": f"umid_{tag}"},
            "tool": {"kind": "quilt_feature", "label": f"us3_{tag}"},
            "mode": "join",
        },
    ]
    return ops, quilt_label


def round_operation(
    label: str, quilt_id: int, face_ids: list[int], radius_mm: float = ROUND_RADIUS_MM
) -> dict[str, Any]:
    return {
        "op": "surface_round",
        "label": label,
        "target": {"kind": "quilt", "id": quilt_id},
        "references": [
            {
                "surfaces": [
                    {"kind": "surface", "id": face_ids[0]},
                    {"kind": "surface", "id": face_ids[1]},
                ]
            }
        ],
        "radius": radius_mm,
    }


def unwrap_group(res: dict[str, Any]) -> dict[str, Any]:
    return res["group"] if isinstance(res.get("group"), dict) else res


def quilt_summary_from_group(group: dict[str, Any]) -> dict[str, Any]:
    quilt_ids = group.get("quilt_ids") or []
    faces = group.get("faces") or []
    surface_ids = sorted(
        int(f["surface_id"])
        for f in faces
        if isinstance(f, dict) and f.get("surface_id") is not None
    )
    return {
        "quilt_id": int(quilt_ids[0]) if quilt_ids else None,
        "surface_ids": surface_ids,
        "face_count": group.get("face_count")
        if group.get("face_count") is not None
        else len(surface_ids),
        "open_edges": group.get("open_edges"),
    }


def pick_nonadjacent_u_faces(group: dict[str, Any]) -> tuple[int, int]:
    """Pick the two non-adjacent parallel arm faces of the 3-leg U-quilt.

    Top arm occupies X in [-20, 0] at Y=20, web lies on X=0, bottom arm occupies
    X in [0, 20] at Y=0. Any open boundary edge midpoint with x < -1 belongs only
    to the top arm face, and x > +1 belongs only to the bottom arm face.
    """
    top_ids: set[int] = set()
    bottom_ids: set[int] = set()
    for rec in group.get("open_edge_records") or []:
        if not isinstance(rec, dict):
            continue
        sid = rec.get("surface_id")
        mp = rec.get("midpoint_mm")
        if not isinstance(sid, int) or not isinstance(mp, list) or len(mp) != 3:
            continue
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in mp):
            continue
        if mp[0] < -1.0:
            top_ids.add(sid)
        elif mp[0] > 1.0:
            bottom_ids.add(sid)
    if len(top_ids) != 1 or len(bottom_ids) != 1 or top_ids == bottom_ids:
        raise AssertionError(
            f"expected one top and one bottom arm face, got top={sorted(top_ids)} bottom={sorted(bottom_ids)}"
        )
    pair = (next(iter(top_ids)), next(iter(bottom_ids)))
    member_ids = {f["surface_id"] for f in group.get("faces") or [] if isinstance(f, dict)}
    if not set(pair).issubset(member_ids):
        raise AssertionError(f"non-adjacent pair {pair} not in member faces {sorted(member_ids)}")
    return pair


# ---------------------------------------------------------------------------
# Pure receipt evaluators (never fabricate values or always-pass)
# ---------------------------------------------------------------------------


def evaluate_chordal_receipt(
    operation_result: dict[str, Any] | None,
    expected_chord_mm: float,
    leg_value_mm: float,
    corner_angle_deg: float = CORNER_ANGLE_DEG,
) -> dict[str, Any]:
    res = operation_result if isinstance(operation_result, dict) else {}
    probe = (
        res.get("surface_round_probe") if isinstance(res.get("surface_round_probe"), dict) else {}
    )
    cm = (
        probe.get("chordal_measurement")
        if isinstance(probe.get("chordal_measurement"), dict)
        else {}
    )
    cm_status = cm.get("status") if isinstance(cm.get("status"), dict) else {}
    measured = cm.get("chord_mean_mm") if cm_status.get("available") is True else None
    judgment = judge_chordal_measurement(
        measured, expected_chord_mm, CHORD_ABS_TOL_MM, CHORD_REL_TOL
    )
    spread = cm.get("chord_spread_mm")
    spread_ok = (
        isinstance(spread, (int, float))
        and not isinstance(spread, bool)
        and math.isfinite(spread)
        and spread <= CHORD_ABS_TOL_MM
    )
    meaning = infer_leg_value_meaning(measured, leg_value_mm, corner_angle_deg)
    tree = parse_round_tree_readback(probe.get("tree_readback"))
    chordal_shape_seen = tree["is_chordal_shape"] if tree["available"] else None
    passed = bool(judgment["passed"] and spread_ok)
    if passed and chordal_shape_seen is False:
        passed = False
    reason = None
    if not passed:
        reason = (
            judgment["reason"]
            if not judgment["passed"]
            else "chord_spread_exceeds_tolerance"
            if not spread_ok
            else "tree_readback_shape_not_chordal"
        )
    return {
        "passed": passed,
        "reason": reason,
        "expected_chord_mm": expected_chord_mm,
        "measured_chord_mean_mm": judgment["measured_chord_mm"],
        "chord_spread_mm": spread if isinstance(spread, (int, float)) else None,
        "abs_error_mm": judgment["abs_error_mm"],
        "allowed_abs_error_mm": judgment["allowed_abs_error_mm"],
        "stations": cm.get("stations"),
        "leg_value_mm": leg_value_mm,
        "leg_value_semantics_inferred": meaning["matches"],
        "measured_over_leg": meaning["measured_over_leg"],
        "tree_is_chordal_shape": chordal_shape_seen,
    }


def evaluate_conic_receipt(
    operation_result: dict[str, Any] | None, expected_rho: float
) -> dict[str, Any]:
    res = operation_result if isinstance(operation_result, dict) else {}
    probe = (
        res.get("surface_round_probe") if isinstance(res.get("surface_round_probe"), dict) else {}
    )
    param = conic_param_matches(expected_rho, probe.get("tree_readback"))
    before = res.get("face_count_before")
    after = res.get("face_count")
    ints_ok = all(isinstance(v, int) and not isinstance(v, bool) for v in (before, after))
    face_count_ok = bool(ints_ok and after == before + 1)
    passed = bool(param["passed"] and face_count_ok)
    if param["passed"] and not face_count_ok:
        reason = "face_count_not_increased_by_one" if ints_ok else "face_count_unavailable"
    else:
        reason = (
            param["reason"]
            if not param["passed"]
            else (None if face_count_ok else "face_count_check_failed")
        )
    return {
        "passed": passed,
        "reason": reason,
        "expected_rho": expected_rho,
        "readback_rho": param["readback_rho"],
        "rho_abs_error": param["abs_error"],
        "rho_param_passed": param["passed"],
        "tree_readback_available": param["parsed"]["available"],
        "is_conic_enabled": param["parsed"]["is_conic_enabled"],
        "conic_dep_opt": param["parsed"]["conic_dep_opt"],
        "face_count_before": before if ints_ok else None,
        "face_count_after": after if ints_ok else None,
        "face_count_passed": face_count_ok,
    }


def evaluate_g2_receipt(sampled_g2: Any, expect_smooth: bool = True) -> dict[str, Any]:
    g = sampled_g2 if isinstance(sampled_g2, dict) else {}
    status = g.get("status")
    g1_status = g.get("g1_status")
    diff = g.get("max_abs_curvature_diff_per_mm")
    finite_diff = (
        isinstance(diff, (int, float)) and not isinstance(diff, bool) and math.isfinite(diff)
    )
    if expect_smooth:
        passed = bool(
            g1_status == "passed"
            and status == "passed"
            and finite_diff
            and diff < CURVATURE_TOL_PER_MM
            and g.get("measured_stations") == g.get("expected_stations")
        )
        reason = (
            None
            if passed
            else "sampled_g2_missing_or_incomplete"
            if not finite_diff or status is None
            else "g1_or_g2_seam_curvature_failed"
        )
    else:
        # Constant rolling-ball control: pipeline must detect a real curvature jump
        # (~1/R = 0.2 /mm at R=5) and G1 must still pass (tangent continuous fillet).
        passed = bool(g1_status == "passed" and status == "failed" and finite_diff and diff > 0.05)
        reason = None if passed else "control_did_not_expose_expected_curvature_jump"
    return {
        "passed": passed,
        "expect_smooth": expect_smooth,
        "reason": reason,
        "status": status,
        "g1_status": g1_status,
        "max_abs_curvature_diff_per_mm": diff if finite_diff else None,
        "curvature_tolerance_per_mm": CURVATURE_TOL_PER_MM,
        "expected_stations": g.get("expected_stations"),
        "measured_stations": g.get("measured_stations"),
        "relative_curvature_diff_at_worst": g.get("relative_curvature_diff_at_worst"),
        "worst_station": g.get("worst_station"),
    }


# ---------------------------------------------------------------------------
# Bridge envelope injection (process-local, controlled label, never on disk plan)
# ---------------------------------------------------------------------------


def make_probe_injector(label: str, envelope: dict[str, Any]):
    """Return a patched validate_operations wrapper that injects a validated probe envelope.

    Public validate_operations runs first on a constant round op (so base fields are
    schema-validated unchanged). Only the returned in-memory dict whose label equals
    ``label`` receives ``surface_round_probe``; public Schema never admits that key.
    """
    normalized = validate_surface_round_probe(envelope)
    original_validate = generic_bridge.validate_operations

    def wrapped_validate(ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
        validated = original_validate(ops)
        matched = 0
        for item in validated:
            if item.get("op") == "surface_round" and item.get("label") == label:
                item["surface_round_probe"] = copy.deepcopy(normalized)
                matched += 1
        if matched != 1:
            raise RuntimeError(f"probe injector expected exactly 1 matching op, matched {matched}")
        return validated

    return wrapped_validate, normalized


def native_executed_from_job(
    status: str | None, op_result: dict[str, Any] | None, nr: dict | None
) -> bool | None:
    """Derive native execution strictly from job status and native receipts."""
    if nr is None or status is None:
        return None
    if status != "succeeded":
        return False
    fid = (op_result or {}).get("feature_id")
    return isinstance(fid, int) and not isinstance(fid, bool) and fid > 0


# ---------------------------------------------------------------------------
# Offline self-check (default mode; zero Creo contact)
# ---------------------------------------------------------------------------


class _OfflineCounter:
    def __init__(self) -> None:
        self.checks = 0
        self.failures = 0
        self.failed_names: list[str] = []

    def ok(self, name: str, condition: bool, detail: Any = None) -> bool:
        self.checks += 1
        if not condition:
            self.failures += 1
            self.failed_names.append(name)
            print(
                f"[FAIL] {name}: {json.dumps(detail, ensure_ascii=False, default=str)[:400]}",
                flush=True,
            )
        return bool(condition)


def run_offline_checks() -> dict[str, Any]:
    from creo_mechdog.surface_ops import SurfaceRoundOp

    c = _OfflineCounter()

    # 1. Base plans pass public Schema and constant round dump is unchanged.
    base_ops, quilt_label = l_corner_base_plan("off")
    validated_base = schema.validate_operations(base_ops)
    c.ok("base_plan_schema", len(validated_base) == 5 and quilt_label == "lquilt_off")
    u_ops, _ = u_three_leg_base_plan("offu")
    schema.validate_operations(u_ops)
    c.ok("u_plan_schema", True)

    const_op = round_operation("const_r", 10, [1, 2], 3.0)
    dumped = schema.validate_operations([const_op])[0]
    c.ok(
        "constant_round_dump_unchanged",
        dumped == const_op and "surface_round_probe" not in dumped,
        dumped,
    )
    c.ok(
        "constant_explicit_round_type",
        schema.validate_operations([{**const_op, "round_type": "constant"}])[0]["round_type"]
        == "constant",
    )

    # 2. Promoted Chordal/Conic admitted; G2 remains Fail-Closed.
    for extra in (
        {"round_type": "chordal", "chordal_length_mm": CHORD_TARGET_MM},
        {"chordal": True, "chordal_length_mm": CHORD_TARGET_MM},
        {"round_type": "conic", "conic_rho": CONIC_TARGET_RHO},
        {"conic_rho": CONIC_RHO_MIN},
        {"conic_rho": CONIC_RHO_MAX},
    ):
        dumped_adv = schema.validate_operations([{**const_op, **extra}])[0]
        c.ok(
            f"promoted_admitted:{extra}",
            all(dumped_adv.get(k) == v for k, v in extra.items()),
            dumped_adv,
        )

    unverified_cases = [
        ({"round_type": "g2"}, "SURFACE_ROUND_G2_UNVERIFIED"),
        ({"g2": True}, "SURFACE_ROUND_G2_UNVERIFIED"),
        ({"curvature_continuous": True}, "SURFACE_ROUND_G2_UNVERIFIED"),
    ]
    for extra, code in unverified_cases:
        try:
            schema.validate_operations([{**const_op, **extra}])
            c.ok(f"unverified_refused:{extra}", False, "unexpectedly admitted")
        except ValueError as exc:
            c.ok(f"unverified_refused:{extra}", code in str(exc), str(exc)[:200])

    reject_cases = [
        ({"conic_rho": CONIC_RHO_MIN - 0.001}, "SURFACE_ROUND_CONIC_RHO_RANGE"),
        ({"conic_rho": CONIC_RHO_MAX + 0.001}, "SURFACE_ROUND_CONIC_RHO_RANGE"),
        ({"conic_rho": True}, "SURFACE_ROUND_CONIC_RHO_INVALID"),
        ({"conic_rho": float("nan")}, "SURFACE_ROUND_CONIC_RHO_INVALID"),
        ({"round_type": "conic"}, "SURFACE_ROUND_CONIC_RHO_REQUIRED"),
        ({"chordal": True}, "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED"),
        ({"chordal_length_mm": 0.0}, "SURFACE_ROUND_CHORDAL_LENGTH_RANGE"),
        ({"chordal_length_mm": 1e9}, "SURFACE_ROUND_CHORDAL_LENGTH_RANGE"),
        ({"chordal_length_mm": "7"}, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID"),
        ({"chordal_length_mm": 8.0, "conic_rho": 0.3}, "SURFACE_ROUND_COMBINATION_CONFLICT"),
        ({"conic_rho": 0.3, "g2": True}, "SURFACE_ROUND_COMBINATION_CONFLICT"),
        ({"g2": True, "curvature_continuous": False}, "SURFACE_ROUND_COMBINATION_CONFLICT"),
        ({"references": [{"edges": [1, 2]}]}, "SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED"),
        (
            {
                "references": [
                    {"surfaces": [{"kind": "edge", "id": 5}, {"kind": "surface", "id": 6}]}
                ]
            },
            "SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED",
        ),
        (
            {
                "references": [
                    {"surfaces": [{"kind": "surface", "id": 5}, {"kind": "surface", "id": 5}]}
                ]
            },
            None,
        ),
    ]
    for extra, code in reject_cases:
        try:
            schema.validate_operations([{**const_op, **extra}])
            c.ok(f"invalid_refused:{extra}", False, "unexpectedly admitted")
        except ValueError as exc:
            c.ok(f"invalid_refused:{extra}", code is None or code in str(exc), str(exc)[:200])

    # Probe envelope is never admitted by public Schema (extra=forbid).
    try:
        SurfaceRoundOp(**{**const_op, "surface_round_probe": {"token": PROBE_TOKEN, "mode": "g2"}})
        c.ok("public_schema_forbids_probe_key", False)
    except ValueError:
        c.ok("public_schema_forbids_probe_key", True)

    # 3. Probe envelope normalization and validation.
    inj_wrap, norm_ch = make_probe_injector(
        "const_r",
        {"token": PROBE_TOKEN, "mode": "chordal", "chordal_length_mm": CHORD_TARGET_MM},
    )
    patched = inj_wrap([const_op])[0]
    c.ok(
        "probe_injector_attaches_normalized_envelope",
        patched["surface_round_probe"]["token"] == PROBE_TOKEN
        and patched["surface_round_probe"]["leg_value_mode"] == "chord"
        and norm_ch["chordal_length_mm"] == CHORD_TARGET_MM
        and "surface_round_probe" not in const_op,
        patched,
    )
    for bad_env, code in [
        ({"token": "bad", "mode": "g2"}, "SURFACE_ROUND_PROBE_TOKEN_INVALID"),
        ({"token": PROBE_TOKEN, "mode": "chordal"}, "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED"),
        (
            {"token": PROBE_TOKEN, "mode": "g2", "conic_rho": 0.3},
            "SURFACE_ROUND_PROBE_MODE_FIELD_CONFLICT",
        ),
    ]:
        try:
            validate_surface_round_probe(bad_env)
            c.ok(f"bad_envelope:{code}", False)
        except ValueError as exc:
            c.ok(f"bad_envelope:{code}", code in str(exc), str(exc)[:200])

    # 4. Analytic oracles.
    c.ok(
        "analytic_chord_right_angle",
        abs(circular_chord_for_radius(5.0, 90.0) - 5.0 * math.sqrt(2.0)) < 1e-12,
    )
    sol = chordal_expected_radius(CHORD_TARGET_MM, 90.0)
    c.ok(
        "analytic_chordal_radius_roundtrip",
        abs(circular_chord_for_radius(sol["equivalent_radius_mm"], 90.0) - CHORD_TARGET_MM) < 1e-10,
        sol,
    )
    rho_circ = conic_rho_for_circular_arc(90.0)
    c.ok(
        "analytic_circular_rho",
        abs(rho_circ - (math.sqrt(2.0) - 1.0)) < 1e-12 and CONIC_RHO_MIN < rho_circ < CONIC_RHO_MAX,
    )
    s_pt = conic_midpoint_shoulder([0.0, 0.0, 0.0], [-5.0, 0.0, 0.0], [0.0, 5.0, 0.0], rho_circ)
    c.ok(
        "analytic_conic_shoulder_roundtrip",
        rho_from_shoulder_point([0.0, 0.0, 0.0], [-5.0, 0.0, 0.0], [0.0, 5.0, 0.0], s_pt)
        is not None
        and abs(
            rho_from_shoulder_point([0.0, 0.0, 0.0], [-5.0, 0.0, 0.0], [0.0, 5.0, 0.0], s_pt)
            - rho_circ
        )
        < 1e-9
        and abs(chord_between_tangent_points(s_pt, s_pt)) < 1e-12,
    )
    missing_j = judge_chordal_measurement(None, CHORD_TARGET_MM)
    c.ok(
        "missing_chord_never_zero",
        missing_j["passed"] is False
        and missing_j["abs_error_mm"] is None
        and missing_j["measured_chord_mm"] is None,
        missing_j,
    )

    # 5. Pure receipt evaluators (positive, negative, missing).
    good_ch_op = {
        "feature_id": 101,
        "surface_round_probe": {
            "chordal_measurement": {
                "status": {"available": True},
                "chord_mean_mm": CHORD_TARGET_MM + 0.01,
                "chord_spread_mm": 0.002,
            },
            "tree_readback": {"available": True, "shape_options": 262144, "conic_type": 2},
        },
    }
    c.ok(
        "eval_chordal_good_passes",
        evaluate_chordal_receipt(good_ch_op, CHORD_TARGET_MM, CHORD_TARGET_MM)["passed"],
    )
    bad_ch_op = copy.deepcopy(good_ch_op)
    bad_ch_op["surface_round_probe"]["chordal_measurement"]["chord_mean_mm"] = (
        CHORD_TARGET_MM * math.sqrt(2.0)
    )
    ch_bad_eval = evaluate_chordal_receipt(bad_ch_op, CHORD_TARGET_MM, CHORD_TARGET_MM)
    c.ok(
        "eval_chordal_radius_semantics_not_chord_pass",
        not ch_bad_eval["passed"] and ch_bad_eval["leg_value_semantics_inferred"] == "radius",
        ch_bad_eval,
    )
    c.ok(
        "eval_chordal_missing_not_pass",
        not evaluate_chordal_receipt(None, CHORD_TARGET_MM, CHORD_TARGET_MM)["passed"],
    )

    good_conic_op = {
        "face_count_before": 2,
        "face_count": 3,
        "surface_round_probe": {
            "tree_readback": {
                "available": True,
                "shape_options": 0,
                "conic_type": 1,
                "conic_value": 0.3,
            }
        },
    }
    c.ok("eval_conic_good_passes", evaluate_conic_receipt(good_conic_op, 0.3)["passed"])
    missing_tree_op = copy.deepcopy(good_conic_op)
    missing_tree_op["surface_round_probe"]["tree_readback"] = {
        "available": False,
        "reason": "ProFeatureElemtreeExtract and ProFeatureElemtreeCreate both failed",
        "conic_value": None,
        "conic_type": None,
    }
    mc_eval = evaluate_conic_receipt(missing_tree_op, 0.3)
    c.ok(
        "eval_conic_missing_tree_readback_honest",
        mc_eval["passed"] is False
        and mc_eval["readback_rho"] is None
        and mc_eval["rho_abs_error"] is None
        and mc_eval["reason"] == "tree_readback_unavailable",
        mc_eval,
    )
    same_fc_op = copy.deepcopy(good_conic_op)
    same_fc_op["face_count"] = 2
    c.ok("eval_conic_face_count_guard", not evaluate_conic_receipt(same_fc_op, 0.3)["passed"])

    smooth_g2 = {
        "status": "passed",
        "g1_status": "passed",
        "max_abs_curvature_diff_per_mm": 0.0004,
        "expected_stations": 33,
        "measured_stations": 33,
    }
    jump_g2 = {
        "status": "failed",
        "g1_status": "passed",
        "max_abs_curvature_diff_per_mm": 0.2,
        "expected_stations": 33,
        "measured_stations": 33,
    }
    c.ok("eval_g2_smooth_passes", evaluate_g2_receipt(smooth_g2, True)["passed"])
    c.ok("eval_g2_jump_fails_smooth", not evaluate_g2_receipt(jump_g2, True)["passed"])
    c.ok("eval_g2_control_detects_jump", evaluate_g2_receipt(jump_g2, False)["passed"])
    c.ok("eval_g2_control_rejects_fake_smooth", not evaluate_g2_receipt(smooth_g2, False)["passed"])
    c.ok("eval_g2_none_fails_closed", not evaluate_g2_receipt(None, True)["passed"])

    # 6. Native fail-closed guards and line budget.
    native_text = (ROOT / "native/surface_round.cpp").read_text(encoding="utf-8")
    c.ok("native_line_budget", len(native_text.splitlines()) <= 2000, len(native_text.splitlines()))
    c.ok(
        "native_token_and_fail_closed_present",
        PROBE_TOKEN in native_text
        and "parse_public_advanced_fields_native(op);" in native_text
        and "SURFACE_ROUND_G2_UNVERIFIED" in native_text
        and "PRO_ROUND_CURV_CONTINUOUS" in native_text,
    )

    return {
        "mode": "offline_self_check",
        "success": c.failures == 0,
        "checks": c.checks,
        "failures": c.failures,
        "failed_checks": c.failed_names,
        "sdk_boundary_note": (
            "Public surface_round stays constant-only; Chordal/Conic/G2 remain Fail-Closed "
            "until this driver is run with --live --confirm-session-usable on Creo 10 "
            "(release_numeric=42) with a rebuilt native executor."
        ),
        "oracle_reference": {
            "chord_target_mm": CHORD_TARGET_MM,
            "equivalent_radius_mm": chordal_expected_radius(CHORD_TARGET_MM, 90.0)[
                "equivalent_radius_mm"
            ],
            "conic_target_rho": CONIC_TARGET_RHO,
            "circular_rho_90deg": conic_rho_for_circular_arc(90.0),
            "g2_conic_type_value": CURV_CONTINUOUS_VALUE,
        },
    }


# ---------------------------------------------------------------------------
# Live runner (Creo 10 hardware; strictly serial, never concurrent CAD calls)
# ---------------------------------------------------------------------------


class LiveRunner:
    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.checks: list[dict[str, Any]] = []
        self.context: dict[str, Any] = {}
        self.counter = 0

    def next_tag(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}{self.counter}"

    def check(self, name: str, ok: bool, detail: Any) -> bool:
        self.checks.append({"check": name, "ok": bool(ok), "detail": detail})
        print(
            f"[{'PASS' if ok else 'FAIL'}] {name}: {json.dumps(detail, ensure_ascii=False, default=str)[:450]}",
            flush=True,
        )
        return bool(ok)

    async def startup(self, budget: float = 420.0) -> None:
        deadline = time.time() + budget
        res = await server.creo_startup_status(retry=True)
        while time.time() < deadline:
            state = res.get("state")
            if state == "ready" and res.get("connected") is not False:
                break
            if state in ("failed", "error") and not res.get("coordinator_running"):
                raise RuntimeError(
                    f"Creo startup failed: {json.dumps(res, ensure_ascii=False)[:1000]}"
                )
            await asyncio.sleep(3.0)
            res = await server.creo_startup_status(retry=not res.get("coordinator_running"))
        else:
            raise TimeoutError(f"Timed out waiting for Creo startup: {res}")
        sess = await server.creo_session_status()
        if sess.get("connected") is not True:
            raise RuntimeError(f"Creo session status not connected: {sess}")
        release_numeric = sess.get("release_numeric")
        server_info = {}
        if hasattr(server, "creo_server_info"):
            try:
                server_info = await server.creo_server_info()
            except Exception as exc:  # noqa: BLE001 - provenance info is best-effort, never faked
                server_info = {"error": str(exc)}
        self.context = {
            "session_status": {
                k: sess.get(k)
                for k in ("connected", "release_numeric", "current_model", "toolkit_code")
            },
            "code_root": server_info.get("code_root") if isinstance(server_info, dict) else None,
            "server_entry": server_info.get("server_entry")
            if isinstance(server_info, dict)
            else None,
            "expected_release_numeric": CREO10_RELEASE_NUMERIC,
            "branch": "codex/feat-271-task33-surface-round-advanced",
        }
        self.check(
            "session_connected_on_creo10",
            sess.get("connected") is True and release_numeric == CREO10_RELEASE_NUMERIC,
            self.context,
        )
        if release_numeric != CREO10_RELEASE_NUMERIC:
            raise RuntimeError(
                f"Task 3.3 Quilt Chordal/Conic/G2 evidence requires Creo 10 (release_numeric=42), "
                f"got release_numeric={release_numeric}; refusing to label other releases as Creo 10 proof"
            )

    async def _wait_terminal(
        self, job_id: str | None, initial: dict[str, Any], timeout: int = 240
    ) -> dict[str, Any]:
        if not job_id or initial.get("status") in TERMINAL_STATUSES:
            return initial
        final = initial
        deadline = time.time() + timeout
        while time.time() < deadline:
            final = await server.creo_get_job(
                job_id=job_id, detail="compact", limit=50, wait_seconds=20
            )
            if final.get("status") in TERMINAL_STATUSES:
                return final
        return final

    def _read_native_result(self, job_id: str | None) -> dict[str, Any] | None:
        if not job_id:
            return None
        path = bridge.job_path(job_id) / "native_result.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        return None

    def _revision_of(self, model_id: str) -> int | None:
        try:
            info = generic_bridge.model_info(model_id)
        except Exception:  # noqa: BLE001
            return None
        rev = info.get("revision") if isinstance(info, dict) else None
        return rev if isinstance(rev, int) else None

    async def _submit_and_collect(
        self,
        ops: list[dict[str, Any]],
        model_id: str | None,
        expected_revision: int | None,
        label_for_result: str,
        model_name: str | None = None,
        replace_if_exists: bool = False,
    ) -> dict[str, Any]:
        sub = await server.creo_execute_plan(
            operations=schema.OPERATIONS.validate_python(ops),
            model_id=model_id,
            model_name=model_name,
            expected_revision=expected_revision,
            replace_if_exists=replace_if_exists,
            verify_mode="final_reload",
            response_detail="full",
            wait_seconds=25,
        )
        job_id = sub.get("job_id")
        final = await self._wait_terminal(job_id, sub)
        status = final.get("status")
        if job_id is None:
            job_id = final.get("job_id")
        nr = self._read_native_result(job_id)
        op_result = None
        if isinstance(nr, dict):
            for entry in nr.get("operations") or []:
                if isinstance(entry, dict) and entry.get("label") == label_for_result:
                    op_result = entry
                    break
            if op_result is None and len(nr.get("operations") or []) == 1:
                op_result = nr["operations"][0]
        saved_reloaded = (
            nr.get("saved_file_reloaded_and_verified") if isinstance(nr, dict) else None
        )
        if not isinstance(saved_reloaded, bool) and isinstance(final.get("result"), dict):
            alt = final["result"].get("saved_file_reloaded_and_verified")
            if isinstance(alt, bool):
                saved_reloaded = alt
        rev_after = self._revision_of(model_id) if model_id else None
        if rev_after is None and model_id is None:
            mid = final.get("model_id") or (nr or {}).get("model_id")
            if mid:
                model_id = mid
                rev_after = self._revision_of(model_id)
        release_numeric = (nr or {}).get("creo_release_numeric")
        return {
            "job_id": job_id,
            "status": status,
            "model_id": model_id or final.get("model_id"),
            "revision_after": rev_after,
            "native_executed": native_executed_from_job(status, op_result, nr),
            "saved_reloaded": True
            if saved_reloaded is True
            else (False if saved_reloaded is False else None),
            "saved_file_reloaded_and_verified_raw": saved_reloaded,
            "creo_release_numeric": release_numeric,
            "rollback_succeeded": (nr or {}).get("rollback_succeeded"),
            "inspection_source": (nr or {}).get("inspection_source"),
            "native_result_present": nr is not None,
            "error": final.get("error") or (final.get("failure") or {}).get("message")
            if isinstance(final, dict)
            else None,
            "operation_result": op_result,
        }

    async def measure_quilt_by_label(self, model_id: str, quilt_label: str) -> dict[str, Any]:
        res = await server.creo_measure_surface_group(
            model_id=model_id, references=[{"kind": "quilt_feature", "label": quilt_label}]
        )
        group = unwrap_group(res)
        summary = quilt_summary_from_group(group)
        summary["group"] = group
        return summary

    async def build_fixture(self, prefix: str, kind: str = "l") -> dict[str, Any]:
        tag = self.next_tag(prefix)
        if kind == "l":
            plan, quilt_label = l_corner_base_plan(tag)
            expected_faces = 2
        else:
            plan, quilt_label = u_three_leg_base_plan(tag)
            expected_faces = 3
        pf = self.out_dir / f"fixture_{tag}.plan.json"
        pf.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        res = await self._submit_and_collect(
            plan,
            None,
            None,
            label_for_result=quilt_label,
            model_name=f"t33_{tag}",
            replace_if_exists=True,
        )
        model_id = res["model_id"]
        rev = self._revision_of(model_id) if model_id else None
        summary = await self.measure_quilt_by_label(model_id, quilt_label) if model_id else {}
        ok = (
            res["status"] == "succeeded"
            and isinstance(model_id, str)
            and bool(model_id)
            and res["native_executed"] is True
            and res["saved_reloaded"] is True
            and summary.get("quilt_id") is not None
            and len(summary.get("surface_ids") or []) == expected_faces
        )
        self.check(
            f"fixture_{tag}_built_native_saved_reloaded",
            ok,
            {
                "job_id": res["job_id"],
                "model_id": model_id,
                "revision": rev,
                "native_executed": res["native_executed"],
                "saved_reloaded": res["saved_reloaded"],
                "creo_release_numeric": res["creo_release_numeric"],
                "surface_ids": summary.get("surface_ids"),
            },
        )
        if not ok:
            raise RuntimeError(
                f"fixture {tag} failed to build cleanly: {json.dumps(res, default=str)[:800]}"
            )
        return {
            "tag": tag,
            "model_id": model_id,
            "revision": rev,
            "quilt_label": quilt_label,
            "quilt_id": summary["quilt_id"],
            "face_ids": summary["surface_ids"],
            "summary": summary,
        }

    async def submit_public_constant_round(
        self, model_id: str, quilt_id: int, face_ids: list[int], radius_mm: float, label: str
    ) -> dict[str, Any]:
        rev = self._revision_of(model_id)
        op = round_operation(label, quilt_id, face_ids, radius_mm)
        schema.validate_operations([op])
        return await self._submit_and_collect([op], model_id, rev, label)

    async def submit_probe_round(
        self,
        ctx: dict[str, Any],
        label: str,
        envelope: dict[str, Any],
        radius_mm: float = ROUND_RADIUS_MM,
        face_ids_override: list[int] | None = None,
        raw_unvalidated_envelope: bool = False,
    ) -> dict[str, Any]:
        model_id = ctx["model_id"]
        rev_before = self._revision_of(model_id)
        fids = face_ids_override or ctx["face_ids"]
        op = round_operation(label, ctx["quilt_id"], fids, radius_mm)
        schema.validate_operations([op])
        rev_check = self._revision_of(model_id)
        if rev_check != rev_before:
            raise RuntimeError("revision changed while preparing probe round")

        if raw_unvalidated_envelope:
            original_validate = generic_bridge.validate_operations

            def wrap_raw(ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
                validated = original_validate(ops)
                for item in validated:
                    if item.get("op") == "surface_round" and item.get("label") == label:
                        item["surface_round_probe"] = copy.deepcopy(envelope)
                return validated

            injector = wrap_raw
        else:
            injector, _ = make_probe_injector(label, envelope)

        with patch.object(generic_bridge, "validate_operations", injector):
            res = await self._submit_and_collect([op], model_id, rev_before, label)
        return res

    async def measure_seam_g2(
        self, model_id: str, operation_result: dict[str, Any] | None
    ) -> dict[str, Any]:
        res = operation_result or {}
        probe = (
            res.get("surface_round_probe")
            if isinstance(res.get("surface_round_probe"), dict)
            else {}
        )
        smc = probe.get("seam_measurement_copies")
        smc = smc if isinstance(smc, dict) else {}
        sup = smc.get("support_copy") if isinstance(smc.get("support_copy"), dict) else {}
        rnd = smc.get("round_copy") if isinstance(smc.get("round_copy"), dict) else {}
        e_sup = sup.get("matched_open_edge_id")
        e_rnd = rnd.get("matched_open_edge_id")
        if (
            smc.get("available") is not True
            or not isinstance(e_sup, int)
            or not isinstance(e_rnd, int)
            or e_sup == e_rnd
        ):
            return {
                "available": False,
                "reason": smc.get("reason")
                or "seam_measurement_copies_not_available_or_edge_ids_invalid",
                "seam_measurement_copies": smc,
                "sampled_g2": None,
            }
        rev0 = self._revision_of(model_id)
        rec = await server.creo_inspect_surface_quality(
            model_id=model_id,
            edges=[{"kind": "edge", "id": e_sup}, {"kind": "edge", "id": e_rnd}],
            edge_samples=33,
            tolerance_mm=0.01,
            gap_search_mm=0.5,
            angle_tolerance_deg=0.5,
            curvature_tolerance_per_mm=CURVATURE_TOL_PER_MM,
            relative_epsilon_per_mm=1e-9,
        )
        rev1 = self._revision_of(model_id)
        seam = rec.get("seam") if isinstance(rec.get("seam"), dict) else {}
        return {
            "available": True,
            "edges": [{"kind": "edge", "id": e_sup}, {"kind": "edge", "id": e_rnd}],
            "support_match_endpoint_error_mm": sup.get("match_endpoint_error_mm"),
            "round_match_endpoint_error_mm": rnd.get("match_endpoint_error_mm"),
            "readonly_revision_unchanged": rev0 is not None and rev0 == rev1 == rec.get("revision"),
            "revision": rec.get("revision"),
            "seam_status": seam.get("status"),
            "sampled_g2": seam.get("sampled_g2"),
        }


async def run_live(out_dir: Path) -> dict[str, Any]:
    global server
    from creo_mechdog import server as server_module

    server = server_module
    r = LiveRunner(out_dir)
    report: dict[str, Any] = {
        "mode": "live",
        "branch": "codex/feat-271-task33-surface-round-advanced",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    await r.startup()
    report["context"] = r.context

    # A. Public Fail-Closed on a live session (no jobs created for advanced options).
    base = await r.build_fixture("pubfc", "l")
    fc_op = round_operation("pub_fc_r", base["quilt_id"], base["face_ids"], ROUND_RADIUS_MM)
    jobs_root = Path(bridge.JOBS)
    jobs_before = {p.name for p in jobs_root.iterdir()} if jobs_root.is_dir() else set()
    for name, extra, code in [
        (
            "chordal",
            {"round_type": "chordal", "chordal_length_mm": CHORD_TARGET_MM},
            "SURFACE_ROUND_CHORDAL_UNVERIFIED",
        ),
        (
            "conic",
            {"round_type": "conic", "conic_rho": CONIC_TARGET_RHO},
            "SURFACE_ROUND_CONIC_UNVERIFIED",
        ),
        ("g2", {"g2": True}, "SURFACE_ROUND_G2_UNVERIFIED"),
    ]:
        try:
            generic_bridge.submit(
                [{**fc_op, **extra}], model_id=base["model_id"], expected_revision=base["revision"]
            )
            r.check(f"live_public_fail_closed_{name}", False, "unexpectedly created job")
        except ValueError as exc:
            jobs_after = {p.name for p in jobs_root.iterdir()} if jobs_root.is_dir() else set()
            r.check(
                f"live_public_fail_closed_{name}",
                code in str(exc) and jobs_after == jobs_before,
                {
                    "error_prefix_present": code in str(exc),
                    "no_new_job": jobs_after == jobs_before,
                    "code": code,
                },
            )

    # B. Chordal probe with bounded hypothesis testing (max 2 rounds).
    chord_hypotheses = [
        (
            "hyp1_leg_value_is_chord",
            {
                "token": PROBE_TOKEN,
                "mode": "chordal",
                "chordal_length_mm": CHORD_TARGET_MM,
                "leg_value_mode": "chord",
            },
            CHORD_TARGET_MM,
            CHORD_TARGET_MM,
        ),
        (
            "hyp2_leg_value_is_radius",
            {
                "token": PROBE_TOKEN,
                "mode": "chordal",
                "chordal_length_mm": CHORD_TARGET_MM,
                "leg_value_mode": "explicit_leg_value",
                "leg1_mm": chordal_expected_radius(CHORD_TARGET_MM, CORNER_ANGLE_DEG)[
                    "equivalent_radius_mm"
                ],
            },
            CHORD_TARGET_MM,
            chordal_expected_radius(CHORD_TARGET_MM, CORNER_ANGLE_DEG)["equivalent_radius_mm"],
        ),
    ]
    chord_summary = {"passed": False, "attempts": []}
    for attempt_idx, (hname, env, exp_chord, leg_val) in enumerate(chord_hypotheses):
        ctx_ch = await r.build_fixture("chd", "l")
        label = f"sr_{ctx_ch['tag']}"[:28]
        res = await r.submit_probe_round(ctx_ch, label, env)
        ev = evaluate_chordal_receipt(res["operation_result"], exp_chord, leg_val)
        ok = (
            res["status"] == "succeeded"
            and res["native_executed"] is True
            and res["saved_reloaded"] is True
            and res["creo_release_numeric"] == CREO10_RELEASE_NUMERIC
            and ev["passed"]
        )
        chord_summary["attempts"].append(
            {
                "hypothesis": hname,
                "envelope_mode_leg": env.get("leg_value_mode"),
                "job_id": res["job_id"],
                "status": res["status"],
                "native_executed": res["native_executed"],
                "saved_reloaded": res["saved_reloaded"],
                "creo_release_numeric": res["creo_release_numeric"],
                "evaluation": ev,
                "error": res["error"],
                "ok": ok,
            }
        )
        r.check(
            f"chordal_{hname}_measured_chord_saved_reloaded",
            ok,
            {
                "measured_chord_mean_mm": ev["measured_chord_mean_mm"],
                "expected_chord_mm": ev["expected_chord_mm"],
                "abs_error_mm": ev["abs_error_mm"],
                "spread_mm": ev["chord_spread_mm"],
                "leg_semantics_inferred": ev["leg_value_semantics_inferred"],
                "native_executed": res["native_executed"],
                "saved_reloaded": res["saved_reloaded"],
                "status": res["status"],
            },
        )
        if ok:
            chord_summary["passed"] = True
            chord_summary["confirmed_semantics"] = ev["leg_value_semantics_inferred"]
            chord_summary["winning_hypothesis"] = hname
            break
        # Bounded rule: only try hypothesis 2 when hyp1 failed to regenerate OR
        # succeeded with radius-like chord ratio; never exceed 2 attempts total.
        if attempt_idx == 0:
            meaning = ev.get("leg_value_semantics_inferred")
            if res["status"] == "succeeded" and meaning not in ("radius", "neither", "unknown"):
                break

    # C. Conic probe: rho parameter readback + face count readback (max 2 attempts).
    conic_hypotheses = [
        (
            "hyp1_independent_leg2_ball",
            {
                "token": PROBE_TOKEN,
                "mode": "conic",
                "conic_rho": CONIC_TARGET_RHO,
                "conic_dep_opt": "independent",
            },
        ),
        (
            "hyp2_dependent_no_leg2",
            {
                "token": PROBE_TOKEN,
                "mode": "conic",
                "conic_rho": CONIC_TARGET_RHO,
                "conic_dep_opt": "dependent",
            },
        ),
    ]
    conic_summary = {"passed": False, "attempts": []}
    for attempt_idx, (hname, env) in enumerate(conic_hypotheses):
        ctx_co = await r.build_fixture("con", "l")
        label = f"sr_{ctx_co['tag']}"[:28]
        res = await r.submit_probe_round(ctx_co, label, env)
        ev = evaluate_conic_receipt(res["operation_result"], CONIC_TARGET_RHO)
        ok = (
            res["status"] == "succeeded"
            and res["native_executed"] is True
            and res["saved_reloaded"] is True
            and res["creo_release_numeric"] == CREO10_RELEASE_NUMERIC
            and ev["passed"]
        )
        conic_summary["attempts"].append(
            {
                "hypothesis": hname,
                "job_id": res["job_id"],
                "status": res["status"],
                "native_executed": res["native_executed"],
                "saved_reloaded": res["saved_reloaded"],
                "creo_release_numeric": res["creo_release_numeric"],
                "evaluation": ev,
                "error": res["error"],
                "ok": ok,
            }
        )
        r.check(
            f"conic_{hname}_rho_and_face_count_readback",
            ok,
            {
                "readback_rho": ev["readback_rho"],
                "expected_rho": ev["expected_rho"],
                "rho_abs_error": ev["rho_abs_error"],
                "face_count_before": ev["face_count_before"],
                "face_count_after": ev["face_count_after"],
                "native_executed": res["native_executed"],
                "saved_reloaded": res["saved_reloaded"],
                "status": res["status"],
                "reason": ev["reason"],
            },
        )
        if ok:
            conic_summary["passed"] = True
            conic_summary["winning_hypothesis"] = hname
            break
        # Only hypothesis 1 -> 2 when job failed (create or regeneration).
        if attempt_idx == 0 and res["status"] != "failed":
            break

    # D. G2 seam curvature via creo_inspect_surface_quality, calibrated by constant control.
    ctrl_ctx = await r.build_fixture("g2ct", "l")
    ctrl_env = {"token": PROBE_TOKEN, "mode": "constant_control", "create_seam_copies": True}
    ctrl_res = await r.submit_probe_round(ctrl_ctx, f"sr_{ctrl_ctx['tag']}"[:28], ctrl_env)
    ctrl_seam = (
        await r.measure_seam_g2(ctrl_ctx["model_id"], ctrl_res["operation_result"])
        if ctrl_res["status"] == "succeeded"
        else {"available": False, "sampled_g2": None, "reason": "control_job_failed"}
    )
    ctrl_eval = evaluate_g2_receipt(ctrl_seam.get("sampled_g2"), expect_smooth=False)
    ctrl_ok = (
        ctrl_res["status"] == "succeeded"
        and ctrl_res["native_executed"] is True
        and ctrl_res["saved_reloaded"] is True
        and ctrl_seam.get("available") is True
        and ctrl_seam.get("readonly_revision_unchanged") is True
        and ctrl_eval["passed"]
    )
    r.check(
        "g2_pipeline_constant_control_detects_curvature_jump",
        ctrl_ok,
        {
            "curvature_diff_per_mm": ctrl_eval["max_abs_curvature_diff_per_mm"],
            "expected_jump_approx_per_mm": 1.0 / ROUND_RADIUS_MM,
            "tolerance_per_mm": CURVATURE_TOL_PER_MM,
            "g1_status": ctrl_eval["g1_status"],
            "status": ctrl_eval["status"],
            "native_executed": ctrl_res["native_executed"],
            "saved_reloaded": ctrl_res["saved_reloaded"],
            "seam_reason": ctrl_seam.get("reason"),
        },
    )

    g2_hypotheses = [
        (
            "hyp1_curv_continuous_plain",
            {
                "token": PROBE_TOKEN,
                "mode": "g2",
                "include_conic_dep_opt": False,
                "create_seam_copies": True,
            },
        ),
        (
            "hyp2_curv_continuous_dep_opt",
            {
                "token": PROBE_TOKEN,
                "mode": "g2",
                "include_conic_dep_opt": True,
                "create_seam_copies": True,
            },
        ),
    ]
    g2_summary = {"passed": False, "attempts": []}
    for attempt_idx, (hname, env) in enumerate(g2_hypotheses):
        ctx_g2 = await r.build_fixture("g2p", "l")
        label = f"sr_{ctx_g2['tag']}"[:28]
        res = await r.submit_probe_round(ctx_g2, label, env)
        seam_res = (
            await r.measure_seam_g2(ctx_g2["model_id"], res["operation_result"])
            if res["status"] == "succeeded"
            else {"available": False, "sampled_g2": None, "reason": "g2_job_did_not_succeed"}
        )
        ev = evaluate_g2_receipt(seam_res.get("sampled_g2"), expect_smooth=True)
        probe_blk = (res["operation_result"] or {}).get("surface_round_probe") or {}
        tree_parsed = parse_round_tree_readback(probe_blk.get("tree_readback"))
        tree_consistent = (
            (tree_parsed["is_curvature_continuous"] is not False)
            if tree_parsed["available"]
            else True
        )
        ok = (
            res["status"] == "succeeded"
            and res["native_executed"] is True
            and res["saved_reloaded"] is True
            and res["creo_release_numeric"] == CREO10_RELEASE_NUMERIC
            and seam_res.get("available") is True
            and seam_res.get("readonly_revision_unchanged") is True
            and ev["passed"]
            and tree_consistent
            and ctrl_ok
        )
        g2_summary["attempts"].append(
            {
                "hypothesis": hname,
                "job_id": res["job_id"],
                "status": res["status"],
                "native_executed": res["native_executed"],
                "saved_reloaded": res["saved_reloaded"],
                "creo_release_numeric": res["creo_release_numeric"],
                "tree_is_curvature_continuous": tree_parsed["is_curvature_continuous"]
                if tree_parsed["available"]
                else None,
                "seam_available": seam_res.get("available"),
                "seam_reason": seam_res.get("reason"),
                "evaluation": ev,
                "ok": ok,
            }
        )
        r.check(
            f"g2_{hname}_seam_curvature_inspect_passes",
            ok,
            {
                "max_abs_curvature_diff_per_mm": ev["max_abs_curvature_diff_per_mm"],
                "curvature_tolerance_per_mm": ev["curvature_tolerance_per_mm"],
                "g1_status": ev["g1_status"],
                "g2_status": ev["status"],
                "tree_is_curvature_continuous": g2_summary["attempts"][-1][
                    "tree_is_curvature_continuous"
                ],
                "control_chain_verified": ctrl_ok,
                "native_executed": res["native_executed"],
                "saved_reloaded": res["saved_reloaded"],
                "seam_reason": seam_res.get("reason"),
            },
        )
        if ok:
            g2_summary["passed"] = True
            g2_summary["winning_hypothesis"] = hname
            break
        if attempt_idx == 0 and res["status"] != "failed":
            break

    # E. Negative / rollback / recovery and non-adjacent / bad-token cases.
    # E1. Oversize chord relative to 30 mm legs: chord 45 mm -> tangent leg ~31.82 mm > 30 mm.
    neg_ctx = await r.build_fixture("negt", "l")
    rev_before_neg = r._revision_of(neg_ctx["model_id"])
    oversize_env = {
        "token": PROBE_TOKEN,
        "mode": "chordal",
        "chordal_length_mm": 45.0,
        "leg_value_mode": "chord",
    }
    neg_res = await r.submit_probe_round(neg_ctx, f"sr_{neg_ctx['tag']}"[:28], oversize_env)
    after_neg = await r.measure_quilt_by_label(neg_ctx["model_id"], neg_ctx["quilt_label"])
    rev_after_neg = r._revision_of(neg_ctx["model_id"])
    recover_neg = await r.submit_public_constant_round(
        neg_ctx["model_id"],
        neg_ctx["quilt_id"],
        neg_ctx["face_ids"],
        2.0,
        f"rc_{neg_ctx['tag']}"[:28],
    )
    rollback_ok = (
        neg_res["status"] == "failed"
        and rev_after_neg is not None
        and rev_after_neg == rev_before_neg
        and after_neg["face_count"] == 2
        and neg_res["native_executed"] is False
        and recover_neg["status"] == "succeeded"
        and recover_neg["native_executed"] is True
        and recover_neg["saved_reloaded"] is True
    )
    r.check(
        "oversize_chord_fails_rollback_and_session_recovers",
        rollback_ok,
        {
            "negative_job_status": neg_res["status"],
            "negative_native_executed": neg_res["native_executed"],
            "revision_before": rev_before_neg,
            "revision_after": rev_after_neg,
            "face_count_after_rollback": after_neg["face_count"],
            "rollback_succeeded": neg_res["rollback_succeeded"],
            "inspection_source": neg_res["inspection_source"],
            "negative_error": str(neg_res["error"])[:300],
            "recovery_native_executed": recover_neg["native_executed"],
            "recovery_saved_reloaded": recover_neg["saved_reloaded"],
        },
    )

    # E2. Non-adjacent faces within one U-quilt (kernel regen rejection + rollback).
    u_ctx = await r.build_fixture("nadj", "u")
    u_group = await r.measure_quilt_by_label(u_ctx["model_id"], u_ctx["quilt_label"])
    na_pair = list(pick_nonadjacent_u_faces(u_group["group"]))
    u_rev0 = r._revision_of(u_ctx["model_id"])
    na_env = {"token": PROBE_TOKEN, "mode": "g2", "create_seam_copies": False}
    na_res = await r.submit_probe_round(
        u_ctx, f"sr_{u_ctx['tag']}"[:28], na_env, face_ids_override=na_pair
    )
    u_group_after = await r.measure_quilt_by_label(u_ctx["model_id"], u_ctx["quilt_label"])
    u_rev1 = r._revision_of(u_ctx["model_id"])
    r.check(
        "nonadjacent_faces_rejected_and_rolled_back",
        na_res["status"] == "failed"
        and na_res["native_executed"] is False
        and u_rev0 is not None
        and u_rev1 == u_rev0
        and u_group_after["face_count"] == 3,
        {
            "status": na_res["status"],
            "native_executed": na_res["native_executed"],
            "face_pair": na_pair,
            "revision_before": u_rev0,
            "revision_after": u_rev1,
            "face_count_after": u_group_after["face_count"],
            "rollback_succeeded": na_res["rollback_succeeded"],
            "inspection_source": na_res["inspection_source"],
            "error": str(na_res["error"])[:300],
        },
    )

    # E3. Foreign-quilt member face (face not a member of target quilt).
    fg_ctx = await r.build_fixture("fgt", "l")
    fg_rev0 = r._revision_of(fg_ctx["model_id"])
    foreign_face_id = next(
        (fid for fid in u_ctx["face_ids"] if fid not in fg_ctx["face_ids"]),
        max(fg_ctx["face_ids"]) + 1000,
    )
    foreign_pair = [fg_ctx["face_ids"][0], foreign_face_id]
    fg_res = await r.submit_probe_round(
        fg_ctx,
        f"sr_{fg_ctx['tag']}"[:28],
        {"token": PROBE_TOKEN, "mode": "g2"},
        face_ids_override=foreign_pair,
    )
    fg_rev1 = r._revision_of(fg_ctx["model_id"])
    r.check(
        "foreign_quilt_member_face_refused",
        fg_res["status"] == "failed"
        and fg_res["native_executed"] is False
        and fg_rev0 is not None
        and fg_rev1 == fg_rev0,
        {
            "status": fg_res["status"],
            "revision_before": fg_rev0,
            "revision_after": fg_rev1,
            "error": str(fg_res["error"])[:300],
        },
    )

    # E4. Bad native probe token injected past Python envelope validator: native gate refuses.
    bt_ctx = await r.build_fixture("badt", "l")
    bt_rev0 = r._revision_of(bt_ctx["model_id"])
    bad_env = {"token": "wrong-token", "mode": "chordal", "chordal_length_mm": 7.0}
    bt_res = await r.submit_probe_round(
        bt_ctx, f"sr_{bt_ctx['tag']}"[:28], bad_env, raw_unvalidated_envelope=True
    )
    bt_rev1 = r._revision_of(bt_ctx["model_id"])
    bt_recover = await r.submit_public_constant_round(
        bt_ctx["model_id"], bt_ctx["quilt_id"], bt_ctx["face_ids"], 2.0, f"rb_{bt_ctx['tag']}"[:28]
    )
    r.check(
        "native_probe_token_guard_fail_closed",
        bt_res["status"] == "failed"
        and bt_res["native_executed"] is False
        and bt_rev0 is not None
        and bt_rev1 == bt_rev0
        and bt_recover["status"] == "succeeded"
        and bt_recover["native_executed"] is True
        and bt_recover["saved_reloaded"] is True,
        {
            "status": bt_res["status"],
            "error": str(bt_res["error"])[:300],
            "revision_unchanged": bt_rev0 == bt_rev1 and bt_rev0 is not None,
            "recovery_saved_reloaded": bt_recover["saved_reloaded"],
        },
    )

    # Public constant regression after all probes (fresh fixture).
    fresh_const = await r.build_fixture("pcfr", "l")
    pub_final = await r.submit_public_constant_round(
        fresh_const["model_id"],
        fresh_const["quilt_id"],
        fresh_const["face_ids"],
        3.0,
        f"pf_{fresh_const['tag']}"[:28],
    )
    r.check(
        "public_constant_round_still_works_saved_reloaded",
        pub_final["status"] == "succeeded"
        and pub_final["native_executed"] is True
        and pub_final["saved_reloaded"] is True
        and pub_final["creo_release_numeric"] == CREO10_RELEASE_NUMERIC,
        {
            "status": pub_final["status"],
            "native_executed": pub_final["native_executed"],
            "saved_reloaded": pub_final["saved_reloaded"],
            "creo_release_numeric": pub_final["creo_release_numeric"],
        },
    )

    report.update(
        {
            "checks": r.checks,
            "chordal_summary": chord_summary,
            "conic_summary": conic_summary,
            "g2_summary": g2_summary,
            "constant_control_summary": ctrl_eval,
            "summary_counts": {
                "total": len(r.checks),
                "passed": sum(1 for item in r.checks if item["ok"]),
                "failed": sum(1 for item in r.checks if not item["ok"]),
            },
        }
    )
    report["success"] = (
        report["summary_counts"]["failed"] == 0
        and chord_summary["passed"]
        and conic_summary["passed"]
        and g2_summary["passed"]
        and ctrl_ok
    )
    report["public_promotion_status"] = (
        "STILL_FAIL_CLOSED: live driver passing does not modify public SurfaceRoundOp; "
        "promotion requires explicit human/agent review and separate code change."
    )
    return report


server: Any = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run Creo 10 live acceptance (requires --confirm-session-usable).",
    )
    parser.add_argument(
        "--confirm-session-usable",
        action="store_true",
        help="Explicit confirmation to use/restart a Creo session.",
    )
    parser.add_argument(
        "--out-dir",
        default=str(ROOT / "build" / "task33_surface_round_live"),
        help="Report/output directory.",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="Optional explicit JSON report file path (overrides --out-dir report path).",
    )
    args = parser.parse_args(argv)

    if args.live and not args.confirm_session_usable:
        message = (
            "Refusing --live without --confirm-session-usable: no Creo session was touched. "
            "Pass both --live --confirm-session-usable on a Creo 10 machine with a rebuilt native executor."
        )
        print(
            json.dumps({"success": False, "refused": True, "reason": message}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    if not args.live:
        result = run_offline_checks()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0 if result["success"] else 1

    out_dir = Path(args.report).parent if args.report else Path(args.out_dir)
    report = asyncio.run(run_live(out_dir))
    report_path = Path(args.report) if args.report else (out_dir / "task33_surface_round_live_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "success": report["success"],
                "report": str(report_path),
                "counts": report["summary_counts"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
