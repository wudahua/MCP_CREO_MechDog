"""FEAT-271 Task 3.3 offline core for Quilt ``surface_round`` Chordal / Conic / G2.

Nothing in this module talks to Creo. It holds the SDK-cited bounds, public
Fail-Closed admission for high-order round options, pure analytic chordal/conic
geometry helpers, the element-tree readback normalizer and the validator for the
probe-only envelope injected by ``tools/live_tests/test_feat271_task33_surface_round_live.py``.

Offline red lines (v0.136.0 / FEAT-271 work card):
* ``creo_round`` conic_rho was live-verified on solid bodies on Creo 12.4 (FEAT-244,
  docs/validation/RELEASE-0.113.0.md). That is NOT evidence for Quilt
  ``surface_round`` on Creo 10; public ``surface_round`` stays constant-only.
* ``PRO_ROUND_CURV_CONTINUOUS`` is not Loft ``curvature`` and must be measured with
  ``creo_inspect_surface_quality`` seam curvature before public admission.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

# --- SDK constants (ProRound.h is byte-identical in repo Creo 10 SDK and local 13.4 includes) ---
CHORDAL_SHAPE_VALUE = 1 << 18  # PRO_ROUND_TYPE_CHORDAL (ProRound.h ProRoundShapeType)
CONIC_ENABLE_VALUE = 1  # PRO_ROUND_CONIC_ENABLE
CONIC_DISABLE_VALUE = 2  # PRO_ROUND_CONIC_DISABLE
CURV_CONTINUOUS_VALUE = 3  # PRO_ROUND_CURV_CONTINUOUS
CONIC_DEPENDENT_VALUE = 0  # PRO_ROUND_CONIC_DEPENDENT
CONIC_INDEPENDENT_VALUE = 1  # PRO_ROUND_CONIC_INDEPENDENT
ROLLING_BALL_VALUE = 0  # PRO_ROUND_ROLLING_BALL
ATTACH_ATTACHED_VALUE = 0  # PRO_ROUND_ATTACHED
ATTACH_UNATTACHED_VALUE = 9  # PRO_ROUND_UNATTACHED

# ProRound.h PRO_E_RNDCH_CONIC_VALUE comment: "Range 0.05 to 0.95".
CONIC_RHO_MIN = 0.05
CONIC_RHO_MAX = 0.95
# Static numeric sanity ceiling for newly introduced chord/leg dimensions (mm).
# Geometric oversize relative to a given patch is decided by kernel regen + rollback.
CHORDAL_LENGTH_MAX_MM = 10000.0
LEG_MAX_MM = 10000.0

# Native probe gate: native/surface_round.cpp requires this exact token before it
# even reads advanced probe fields. Public Schema never admits this key.
PROBE_TOKEN = "feat271-task33-surface-round-probe-v1"
PROBE_KEY = "surface_round_probe"

ADVANCED_PUBLIC_FIELDS = (
    "round_type",
    "chordal",
    "chordal_length_mm",
    "conic",
    "conic_rho",
    "curvature_continuous",
    "g2",
)

PROBES_MODES = ("chordal", "conic", "g2")
# constant_control is probe-only: builds the exact public constant round tree so
# the G2 seam measurement pipeline can be calibrated against a known curvature jump.
PROBE_ENVELOPE_MODES = (*PROBES_MODES, "constant_control")

SDK_CITATIONS = {
    "shape_options_chordal": "ProRound.h PRO_ROUND_TYPE_CHORDAL = (1<<18); SHAPE_OPTIONS != THROUGH_CURVE/FULL requires RADII and COMPOUND_CONIC/CONIC_TYPE",
    "conic_rho_range": "ProRound.h PRO_E_RNDCH_CONIC_VALUE double, required if CONIC_TYPE == PRO_ROUND_CONIC_ENABLE, Range 0.05 to 0.95",
    "conic_leg2_independent": (
        "ProRound.h PRO_E_RNDCH_LEG2 required if CONIC_DEP_OPT == PRO_ROUND_CONIC_INDEPENDENT; "
        "Round_chamfer.html notes PRO_ROUND_CONIC_INDEPENDENT requires PRO_ROUND_ROLLING_BALL and LEG2 "
        "(generic_round.cpp conic path sets INDEPENDENT but omits LEG2 and BALL_SPINE)"
    ),
    "g2_conic_type": (
        "ProRound.h PRO_E_RNDCH_CONIC_TYPE int values PRO_ROUND_CURV_CONTINUOUS (3); CONIC_VALUE is only "
        "documented as required for CONIC_ENABLE (generic_round.cpp curvature_continuous omits CONIC_VALUE)"
    ),
    "chordal_doc_gap": (
        "ProRound.h declares PRO_ROUND_TYPE_CHORDAL=(1<<18) and requires RADII for SHAPE_OPTIONS other "
        "than THROUGH_CURVE/FULL, but neither ProRound.h nor Round_chamfer.html documents whether "
        "PRO_E_RNDCH_LEG_VALUE is chord length or leg/radius under Chordal; live probe must measure"
    ),
}


# --- Pure analytic geometry (units mm / deg) ---------------------------------


def _finite_number(value: Any, code: str, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{code}: {label} must be a finite number, got {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{code}: {label} must be finite, got {value!r}")
    return number


def _vec3(point: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(point, (list, tuple)) or len(point) != 3:
        raise ValueError(
            f"SURFACE_ROUND_POINT_INVALID: {name} must be a 3-element [x, y, z] sequence in mm"
        )
    return (
        _finite_number(point[0], "SURFACE_ROUND_POINT_INVALID", f"{name}[0]"),
        _finite_number(point[1], "SURFACE_ROUND_POINT_INVALID", f"{name}[1]"),
        _finite_number(point[2], "SURFACE_ROUND_POINT_INVALID", f"{name}[2]"),
    )


def _valid_corner_angle(corner_angle_deg: Any) -> float:
    angle = _finite_number(
        corner_angle_deg, "SURFACE_ROUND_CORNER_ANGLE_INVALID", "corner_angle_deg"
    )
    if not (0.0 < angle < 180.0):
        raise ValueError(
            f"SURFACE_ROUND_CORNER_ANGLE_INVALID: corner_angle_deg must be in (0, 180) deg "
            f"(angle between the two tangent legs), got {angle}"
        )
    return angle


def distance_3d(point_a_mm: Any, point_b_mm: Any) -> float:
    """Euclidean distance between two 3D points (mm)."""
    ax, ay, az = _vec3(point_a_mm, "point_a_mm")
    bx, by, bz = _vec3(point_b_mm, "point_b_mm")
    return math.sqrt((ax - bx) ** 2 + (ay - by) ** 2 + (az - bz) ** 2)


def chord_between_tangent_points(point_a_mm: Any, point_b_mm: Any) -> float:
    """Chord length between two corresponding tangent-contact points (mm).

    This is the ground-truth measurement of a Chordal round cross-section: the
    straight distance between where the blend meets support 1 and support 2.
    """
    return distance_3d(point_a_mm, point_b_mm)


def circular_chord_for_radius(radius_mm: Any, corner_angle_deg: Any) -> float:
    """Chord length of a circular fillet arc between two legs meeting at corner_angle_deg.

    For a leg angle theta (90 deg for a right-angle L corner), tangent length from
    the apex is L = R / tan(theta/2) and chord = 2 * L * sin(theta/2) = 2 * R * cos(theta/2).
    For theta = 90 deg this gives chord = sqrt(2) * R.
    """
    radius = _finite_number(radius_mm, "SURFACE_ROUND_RADIUS_INVALID", "radius_mm")
    if radius <= 0.0:
        raise ValueError(f"SURFACE_ROUND_RADIUS_INVALID: radius_mm must be > 0, got {radius}")
    angle = _valid_corner_angle(corner_angle_deg)
    half = math.radians(angle / 2.0)
    return 2.0 * radius * math.cos(half)


def chordal_expected_radius(chord_mm: Any, corner_angle_deg: Any) -> dict[str, float]:
    """Given a target chord length c and leg angle theta, return implied circular R and apex leg L.

    chord = 2 * R * cos(theta/2) and chord = 2 * L * sin(theta/2), so:
      R = c / (2*cos(theta/2)),  L = c / (2*sin(theta/2)).
    At theta = 90 deg both equal c / sqrt(2).
    """
    chord = _finite_number(chord_mm, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID", "chord_mm")
    if chord <= 0.0:
        raise ValueError(f"SURFACE_ROUND_CHORDAL_LENGTH_INVALID: chord_mm must be > 0, got {chord}")
    angle = _valid_corner_angle(corner_angle_deg)
    half = math.radians(angle / 2.0)
    radius = chord / (2.0 * math.cos(half))
    leg = chord / (2.0 * math.sin(half))
    return {
        "chord_mm": chord,
        "corner_angle_deg": angle,
        "equivalent_radius_mm": radius,
        "leg_from_apex_mm": leg,
    }


def conic_rho_for_circular_arc(corner_angle_deg: Any) -> float:
    """Conic shoulder parameter rho of the circular arc for leg angle theta.

    PTC conic rho satisfies shoulder S = (1 - rho) * M + rho * C where M is the
    chord midpoint and C is the intersection of the two endpoint tangents (apex).
    For a circular arc spanning central half-angle alpha = 90 deg - theta/2,
    rho = cos(alpha) / (1 + cos(alpha)) = sin(theta/2) / (1 + sin(theta/2)).
    At theta = 90 deg this is sqrt(2) - 1 = 0.41421356237309503 (in [0.05, 0.95]).
    """
    angle = _valid_corner_angle(corner_angle_deg)
    s = math.sin(math.radians(angle / 2.0))
    return s / (1.0 + s)


def conic_midpoint_shoulder(
    apex_mm: Any, point_a_mm: Any, point_b_mm: Any, rho: Any
) -> list[float]:
    """Rational-quadratic conic midpoint S = (1 - rho)*M + rho*C for pure math checks."""
    cx, cy, cz = _vec3(apex_mm, "apex_mm")
    ax, ay, az = _vec3(point_a_mm, "point_a_mm")
    bx, by, bz = _vec3(point_b_mm, "point_b_mm")
    value = _finite_number(rho, "SURFACE_ROUND_CONIC_RHO_INVALID", "rho")
    if not (0.0 < value < 1.0):
        raise ValueError(
            f"SURFACE_ROUND_CONIC_RHO_RANGE: pure conic rho must lie in (0, 1), got {value}"
        )
    mx, my, mz = (ax + bx) / 2.0, (ay + by) / 2.0, (az + bz) / 2.0
    return [
        (1.0 - value) * mx + value * cx,
        (1.0 - value) * my + value * cy,
        (1.0 - value) * mz + value * cz,
    ]


def rho_from_shoulder_point(
    apex_mm: Any, point_a_mm: Any, point_b_mm: Any, shoulder_mm: Any, tol_mm: float = 1e-5
) -> float | None:
    """Recover rho = |S - M| / |C - M| from shoulder S; None when geometry is degenerate.

    Never returns 0 for unmeasured/ill-posed input (G5: unknown stays unknown).
    """
    cx, cy, cz = _vec3(apex_mm, "apex_mm")
    ax, ay, az = _vec3(point_a_mm, "point_a_mm")
    bx, by, bz = _vec3(point_b_mm, "point_b_mm")
    sx, sy, sz = _vec3(shoulder_mm, "shoulder_mm")
    tolerance = _finite_number(tol_mm, "SURFACE_ROUND_POINT_INVALID", "tol_mm")
    if tolerance <= 0.0:
        raise ValueError("SURFACE_ROUND_POINT_INVALID: tol_mm must be > 0")
    mx, my, mz = (ax + bx) / 2.0, (ay + by) / 2.0, (az + bz) / 2.0
    vx, vy, vz = cx - mx, cy - my, cz - mz
    vv = vx * vx + vy * vy + vz * vz
    if vv <= tolerance * tolerance:
        return None
    wx, wy, wz = sx - mx, sy - my, sz - mz
    t = (wx * vx + wy * vy + wz * vz) / vv
    px, py, pz = t * vx - wx, t * vy - wy, t * vz - wz
    off_line = math.sqrt(px * px + py * py + pz * pz)
    scale_len = math.sqrt(vv)
    # S must lie on the median line MC within tolerance proportional to geometry.
    if off_line > tolerance * max(1.0, scale_len):
        return None
    if not (0.0 < t < 1.0):
        return None
    return t


def judge_chordal_measurement(
    chord_measured_mm: Any,
    expected_chord_mm: Any,
    tolerance_mm: Any = 0.05,
    relative_tolerance: Any = 0.005,
) -> dict[str, Any]:
    """Compare measured chord against requested chord; missing measurement never passes."""
    expected = _finite_number(
        expected_chord_mm, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID", "expected_chord_mm"
    )
    if expected <= 0.0:
        raise ValueError("SURFACE_ROUND_CHORDAL_LENGTH_INVALID: expected_chord_mm must be > 0")
    abs_tol = _finite_number(tolerance_mm, "SURFACE_ROUND_POINT_INVALID", "tolerance_mm")
    rel_tol = _finite_number(
        relative_tolerance, "SURFACE_ROUND_POINT_INVALID", "relative_tolerance"
    )
    if abs_tol <= 0.0 or rel_tol < 0.0:
        raise ValueError(
            "SURFACE_ROUND_POINT_INVALID: tolerances must have abs_tol > 0 and rel_tol >= 0"
        )
    limit = max(abs_tol, rel_tol * expected)
    measured: float | None = None
    if chord_measured_mm is not None and not isinstance(chord_measured_mm, bool):
        if isinstance(chord_measured_mm, (int, float)) and math.isfinite(float(chord_measured_mm)):
            measured = float(chord_measured_mm)
    if measured is None:
        return {
            "measured_chord_mm": None,
            "expected_chord_mm": expected,
            "abs_error_mm": None,
            "allowed_abs_error_mm": limit,
            "passed": False,
            "reason": "chord_not_measured",
        }
    error = abs(measured - expected)
    passed = error <= limit
    return {
        "measured_chord_mm": measured,
        "expected_chord_mm": expected,
        "abs_error_mm": error,
        "allowed_abs_error_mm": limit,
        "passed": passed,
        "reason": None if passed else "chord_error_exceeds_tolerance",
    }


def infer_leg_value_meaning(
    measured_chord_mm: Any, leg_value_mm: Any, corner_angle_deg: Any = 90.0
) -> dict[str, Any]:
    """Interpret what LEG_VALUE meant under Chordal from the measured chord.

    Compares measured chord against the leg value itself (LEG_VALUE = chord) and
    against the circular chord implied when LEG_VALUE acts as radius (2*R*cos(theta/2)).
    """
    angle = _valid_corner_angle(corner_angle_deg)
    factor = 2.0 * math.cos(math.radians(angle / 2.0))
    leg_value = _finite_number(leg_value_mm, "SURFACE_ROUND_LEG_INVALID", "leg_value_mm")
    if leg_value <= 0.0:
        raise ValueError(f"SURFACE_ROUND_LEG_INVALID: leg_value_mm must be > 0, got {leg_value}")
    measured: float | None = None
    if isinstance(measured_chord_mm, (int, float)) and not isinstance(measured_chord_mm, bool):
        if math.isfinite(float(measured_chord_mm)):
            measured = float(measured_chord_mm)
    if measured is None:
        return {
            "measured_chord_mm": None,
            "leg_value_mm": leg_value,
            "measured_over_leg": None,
            "expected_if_chord": 1.0,
            "expected_if_radius": factor,
            "matches": "unknown",
        }
    ratio = measured / leg_value
    tol_ratio = 0.02  # 2% tolerance band to absorb non-exact corner angle approximations
    is_chord = abs(ratio - 1.0) <= tol_ratio
    is_radius = abs(ratio - factor) <= tol_ratio
    if is_chord and not is_radius:
        matches = "chord"
    elif is_radius and not is_chord:
        matches = "radius"
    elif is_chord and is_radius:
        matches = "ambiguous"
    else:
        matches = "neither"
    return {
        "measured_chord_mm": measured,
        "leg_value_mm": leg_value,
        "measured_over_leg": ratio,
        "expected_if_chord": 1.0,
        "expected_if_radius": factor,
        "matches": matches,
    }


# --- Public SurfaceRoundOp Fail-Closed admission -----------------------------

_BOOL_OPTION_FIELDS = ("chordal", "conic", "curvature_continuous", "g2")


def _validate_public_chordal_length(value: Any) -> None:
    number = _finite_number(value, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID", "chordal_length_mm")
    if not (0.0 < number <= CHORDAL_LENGTH_MAX_MM):
        raise ValueError(
            f"SURFACE_ROUND_CHORDAL_LENGTH_RANGE: chordal_length_mm must be in "
            f"(0, {CHORDAL_LENGTH_MAX_MM:g}] mm; oversized chords relative to the patch are "
            f"also rejected by kernel regeneration with rollback, got {number}"
        )


def _validate_public_conic_rho(value: Any) -> None:
    number = _finite_number(value, "SURFACE_ROUND_CONIC_RHO_INVALID", "conic_rho")
    if not (CONIC_RHO_MIN <= number <= CONIC_RHO_MAX):
        raise ValueError(
            f"SURFACE_ROUND_CONIC_RHO_RANGE: conic_rho must be in [{CONIC_RHO_MIN:g}, {CONIC_RHO_MAX:g}] "
            f"per ProRound.h PRO_E_RNDCH_CONIC_VALUE, got {number}"
        )


def public_advanced_values(values: Mapping[str, Any]) -> dict[str, Any]:
    """Return only non-None advanced fields explicitly present on a raw op dict."""
    if not isinstance(values, Mapping):
        return {}
    return {
        key: values[key]
        for key in ADVANCED_PUBLIC_FIELDS
        if key in values and values[key] is not None
    }


def reject_public_advanced_options(values: Mapping[str, Any]) -> None:
    """Fail-Closed admission for Chordal/Conic/G2 on public ``surface_round``.

    Constant round requests (fields absent/None) pass through untouched.
    Parameter syntax/range and mutually exclusive combinations are diagnosed
    first; well-formed Chordal/Conic/G2 requests then fail closed with explicit
    ``*_UNVERIFIED`` codes until Creo 10 Quilt hardware evidence exists.
    """
    given = public_advanced_values(values)
    for key in _BOOL_OPTION_FIELDS:
        if key in given and type(given[key]) is not bool:
            raise ValueError(
                f"SURFACE_ROUND_OPTION_TYPE: {key} must be a boolean, got {given[key]!r}"
            )
    round_type = given.get("round_type")
    if round_type is not None and round_type not in ("constant", "chordal", "conic", "g2"):
        raise ValueError(
            "SURFACE_ROUND_ROUND_TYPE_INVALID: round_type must be one of "
            f"'constant', 'chordal', 'conic', 'g2', got {round_type!r}"
        )
    if "chordal_length_mm" in given:
        _validate_public_chordal_length(given["chordal_length_mm"])
    if "conic_rho" in given:
        _validate_public_conic_rho(given["conic_rho"])

    modes: set[str] = set()
    if round_type in PROBES_MODES:
        modes.add(round_type)
    if given.get("chordal") is True or "chordal_length_mm" in given:
        modes.add("chordal")
    if given.get("conic") is True or "conic_rho" in given:
        modes.add("conic")
    if given.get("curvature_continuous") is True or given.get("g2") is True:
        modes.add("g2")

    # Contradictory explicit False flags for the selected mode.
    if "chordal" in modes and given.get("chordal") is False:
        raise ValueError(
            "SURFACE_ROUND_COMBINATION_CONFLICT: chordal=False contradicts chordal request"
        )
    if "conic" in modes and given.get("conic") is False:
        raise ValueError(
            "SURFACE_ROUND_COMBINATION_CONFLICT: conic=False contradicts conic request"
        )
    if "g2" in modes and (given.get("g2") is False or given.get("curvature_continuous") is False):
        raise ValueError(
            "SURFACE_ROUND_COMBINATION_CONFLICT: g2/curvature_continuous=False contradicts G2 request"
        )
    if len(modes) > 1:
        raise ValueError(
            f"SURFACE_ROUND_COMBINATION_CONFLICT: surface_round cannot combine {sorted(modes)} "
            "modes in one constant cross-section set (Chordal is PRO_ROUND_TYPE_CHORDAL, "
            "Conic is CONIC_TYPE=CONIC_ENABLE, G2 is CONIC_TYPE=PRO_ROUND_CURV_CONTINUOUS)"
        )
    if not modes:
        return

    mode = next(iter(modes))
    if mode == "chordal":
        if "chordal_length_mm" not in given:
            raise ValueError(
                "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED: Chordal round requires explicit "
                "chordal_length_mm (chord between tangent contact points, mm); radius is "
                "ambiguous for Chordal until Creo 10 probes confirm LEG_VALUE semantics"
            )
        raise ValueError(
            "SURFACE_ROUND_CHORDAL_UNVERIFIED: Quilt surface_round Chordal (PRO_ROUND_TYPE_CHORDAL="
            f"{CHORDAL_SHAPE_VALUE}) is not verified on Creo 10 Quilt hardware; public surface_round "
            "remains constant rolling-ball only and never silently substitutes a radius. Run "
            "tools/live_tests/test_feat271_task33_surface_round_live.py --live --confirm-session-usable "
            "to probe; do not treat solid creo_round options as proof"
        )
    if mode == "conic":
        if "conic_rho" not in given:
            raise ValueError(
                "SURFACE_ROUND_CONIC_RHO_REQUIRED: Conic round requires conic_rho in "
                f"[{CONIC_RHO_MIN:g}, {CONIC_RHO_MAX:g}] because ProRound.h requires "
                "PRO_E_RNDCH_CONIC_VALUE when CONIC_TYPE == PRO_ROUND_CONIC_ENABLE"
            )
        raise ValueError(
            "SURFACE_ROUND_CONIC_UNVERIFIED: Quilt surface_round Conic (CONIC_TYPE=PRO_ROUND_CONIC_ENABLE, "
            f"conic_rho={given['conic_rho']}) is not verified on Creo 10 Quilt hardware. Solid creo_round "
            "conic_rho evidence (FEAT-244, Creo 12.4) does not prove Quilt surface_round support; "
            "public surface_round stays constant-only without silent fallback"
        )
    raise ValueError(
        "SURFACE_ROUND_G2_UNVERIFIED: Quilt surface_round G2 (CONIC_TYPE=PRO_ROUND_CURV_CONTINUOUS="
        f"{CURV_CONTINUOUS_VALUE}) is not verified on Creo 10 Quilt hardware and must pass "
        "creo_inspect_surface_quality seam sampled_g2 curvature checks before public admission; "
        "Loft G2 / solid creo_round G2 status is not reused"
    )


# --- Controlled native probe envelope (never part of public Schema) ---------

_PROBE_ALLOWED_KEYS = {
    "token",
    "mode",
    "chordal_length_mm",
    "conic_rho",
    "leg1_mm",
    "leg2_mm",
    "leg_value_mode",
    "conic_dep_opt",
    "include_conic_dep_opt",
    "include_rolling_ball",
    "attach_type",
    "create_seam_copies",
}


def _probe_bool(payload: Mapping[str, Any], key: str, default: bool) -> bool:
    if key not in payload or payload[key] is None:
        return default
    value = payload[key]
    if type(value) is not bool:
        raise ValueError(f"SURFACE_ROUND_PROBE_FIELD_TYPE: {key} must be a boolean, got {value!r}")
    return value


def _probe_positive_mm(payload: Mapping[str, Any], key: str, required: bool) -> float | None:
    if key not in payload or payload[key] is None:
        if required:
            raise ValueError(
                f"SURFACE_ROUND_PROBE_{key.upper()}_REQUIRED: {key} is required for this probe"
            )
        return None
    value = _finite_number(payload[key], "SURFACE_ROUND_PROBE_LEG_INVALID", key)
    if not (0.0 < value <= LEG_MAX_MM):
        raise ValueError(
            f"SURFACE_ROUND_PROBE_LEG_RANGE: {key} must be in (0, {LEG_MAX_MM:g}] mm, got {value}"
        )
    return value


def validate_surface_round_probe(payload: Any) -> dict[str, Any]:
    """Validate and normalize the probe-only envelope before native injection.

    Enforces strict field allowlists, token match, SDK bounds and cross-field
    rules so the live driver cannot accidentally smuggle ambiguous combinations
    into the native probe branch. Native ``surface_round.cpp`` re-checks the same
    token, keys, types and bounds independently.
    """
    if not isinstance(payload, dict):
        raise ValueError("SURFACE_ROUND_PROBE_FORMAT: surface_round_probe must be a JSON object")
    unknown = sorted(set(payload) - _PROBE_ALLOWED_KEYS)
    if unknown:
        raise ValueError(
            f"SURFACE_ROUND_PROBE_UNKNOWN_FIELD: unknown probe keys {unknown}; allowed keys are "
            f"{sorted(_PROBE_ALLOWED_KEYS)}"
        )
    if payload.get("token") != PROBE_TOKEN:
        raise ValueError(
            f"SURFACE_ROUND_PROBE_TOKEN_INVALID: surface_round_probe.token must equal {PROBE_TOKEN!r}; "
            "probe envelopes are only injected by the controlled live driver after public admission refusal"
        )
    mode = payload.get("mode")
    if mode not in PROBE_ENVELOPE_MODES:
        raise ValueError(
            f"SURFACE_ROUND_PROBE_MODE_INVALID: mode must be one of "
            f"{list(PROBE_ENVELOPE_MODES)}, got {mode!r}"
        )

    # Cross-field allowlist per mode (prevents silent meaning mixing).
    forbidden_by_mode = {
        "chordal": ("conic_rho", "conic_dep_opt", "include_conic_dep_opt", "leg2_mm"),
        "conic": ("chordal_length_mm", "leg_value_mode", "include_conic_dep_opt"),
        "g2": ("chordal_length_mm", "conic_rho", "leg_value_mode", "conic_dep_opt", "leg2_mm"),
        "constant_control": (
            "chordal_length_mm",
            "conic_rho",
            "leg_value_mode",
            "conic_dep_opt",
            "leg2_mm",
            "include_conic_dep_opt",
        ),
    }[mode]
    present_forbidden = [
        key for key in forbidden_by_mode if key in payload and payload[key] is not None
    ]
    if present_forbidden:
        raise ValueError(
            f"SURFACE_ROUND_PROBE_MODE_FIELD_CONFLICT: fields {present_forbidden} do not apply to "
            f"surface_round probe mode {mode!r}"
        )

    include_rolling_ball = _probe_bool(payload, "include_rolling_ball", True)
    create_seam_copies = _probe_bool(payload, "create_seam_copies", False)
    include_conic_dep_opt = False
    attach_type = payload.get("attach_type", "attached")
    if attach_type not in ("attached", "unattached"):
        raise ValueError(
            f"SURFACE_ROUND_PROBE_ATTACH_INVALID: attach_type must be 'attached' or 'unattached', got {attach_type!r}"
        )

    leg1_mm = _probe_positive_mm(payload, "leg1_mm", required=False)
    normalized: dict[str, Any] = {
        "token": PROBE_TOKEN,
        "mode": mode,
        "include_rolling_ball": include_rolling_ball,
        "attach_type": attach_type,
        "create_seam_copies": create_seam_copies,
        "leg1_mm": leg1_mm,
    }

    if mode == "chordal":
        raw_chord = payload.get("chordal_length_mm")
        if raw_chord is None:
            raise ValueError(
                "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED: chordal probe requires chordal_length_mm"
            )
        _validate_public_chordal_length(raw_chord)
        leg_value_mode = payload.get("leg_value_mode", "chord")
        if leg_value_mode not in ("chord", "explicit_leg_value"):
            raise ValueError(
                "SURFACE_ROUND_PROBE_LEG_VALUE_MODE_INVALID: leg_value_mode must be 'chord' or "
                f"'explicit_leg_value', got {leg_value_mode!r}"
            )
        if leg_value_mode == "explicit_leg_value":
            if leg1_mm is None:
                raise ValueError(
                    "SURFACE_ROUND_PROBE_LEG1_REQUIRED: leg_value_mode='explicit_leg_value' requires leg1_mm"
                )
            normalized["leg_value_mode"] = leg_value_mode
        else:
            normalized["leg_value_mode"] = "chord"
        normalized["chordal_length_mm"] = float(raw_chord)

    elif mode == "conic":
        raw_rho = payload.get("conic_rho")
        if raw_rho is None:
            raise ValueError("SURFACE_ROUND_CONIC_RHO_REQUIRED: conic probe requires conic_rho")
        _validate_public_conic_rho(raw_rho)
        dep_opt = payload.get("conic_dep_opt", "independent")
        if dep_opt not in ("independent", "dependent"):
            raise ValueError(
                f"SURFACE_ROUND_PROBE_CONIC_DEP_OPT_INVALID: conic_dep_opt must be 'independent' or "
                f"'dependent', got {dep_opt!r}"
            )
        if dep_opt == "independent" and not include_rolling_ball:
            raise ValueError(
                "SURFACE_ROUND_COMBINATION_CONFLICT: Round_chamfer.html requires PRO_ROUND_ROLLING_BALL "
                "when PRO_ROUND_CONIC_INDEPENDENT is used; include_rolling_ball cannot be false here"
            )
        if dep_opt == "dependent" and payload.get("leg2_mm") is not None:
            raise ValueError(
                "SURFACE_ROUND_PROBE_MODE_FIELD_CONFLICT: leg2_mm only belongs to "
                "conic_dep_opt='independent' (ProRound.h LEG2 required for INDEPENDENT)"
            )
        normalized["conic_rho"] = float(raw_rho)
        normalized["conic_dep_opt"] = dep_opt
        normalized["leg2_mm"] = (
            _probe_positive_mm(payload, "leg2_mm", required=False)
            if payload.get("leg2_mm") is not None
            else None
        )

    elif mode == "g2":
        include_conic_dep_opt = _probe_bool(payload, "include_conic_dep_opt", False)
        normalized["include_conic_dep_opt"] = include_conic_dep_opt
    # constant_control needs only the common fields already in normalized.

    return normalized


# --- Tree readback normalization (never turns missing into 0) ----------------


def _opt_int(value: Any) -> int | None:
    if type(value) is int:
        return value
    return None


def _opt_float(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number):
            return number
    return None


def parse_round_tree_readback(raw: Any) -> dict[str, Any]:
    """Normalize native ``tree_readback`` for Conic / Chordal / G2 verification.

    Unknown or failed reads stay ``None`` (never 0 or False). Derived booleans
    are ``None`` when the underlying integer element is unavailable.
    """
    source = raw if isinstance(raw, dict) else {}
    shape_options = _opt_int(source.get("shape_options"))
    conic_type = _opt_int(source.get("conic_type"))
    conic_value = _opt_float(source.get("conic_value"))
    conic_dep_opt = _opt_int(source.get("conic_dep_opt"))
    raw_legs = source.get("leg_values")
    leg_values: list[float] = []
    if isinstance(raw_legs, list):
        for item in raw_legs:
            number = _opt_float(item)
            if number is not None:
                leg_values.append(number)
    available = bool(source.get("available", False))
    reason = source.get("reason")
    if not isinstance(reason, str):
        reason = None
    if not available and reason is None:
        reason = "tree_readback_unavailable"
    return {
        "available": available,
        "reason": reason,
        "api": source.get("api") if isinstance(source.get("api"), str) else None,
        "extract_code": _opt_int(source.get("extract_code")),
        "create_fallback_code": _opt_int(source.get("create_fallback_code")),
        "shape_options": shape_options,
        "conic_type": conic_type,
        "conic_value": conic_value,
        "conic_dep_opt": conic_dep_opt,
        "leg_values": leg_values,
        "is_chordal_shape": (
            None if shape_options is None else bool(shape_options & CHORDAL_SHAPE_VALUE)
        ),
        "is_conic_enabled": None if conic_type is None else conic_type == CONIC_ENABLE_VALUE,
        "is_curvature_continuous": (
            None if conic_type is None else conic_type == CURV_CONTINUOUS_VALUE
        ),
    }


def conic_param_matches(expected_rho: Any, raw: Any, tolerance: float = 1e-6) -> dict[str, Any]:
    """Check element-tree readback against expected Conic rho without inventing values."""
    expected = _validate_public_conic_rho_number(expected_rho)
    parsed = parse_round_tree_readback(raw)
    value = parsed["conic_value"] if parsed["is_conic_enabled"] else None
    if value is None:
        return {
            "expected_rho": expected,
            "readback_rho": None,
            "abs_error": None,
            "passed": False,
            "reason": (
                "tree_readback_unavailable"
                if not parsed["available"]
                else "conic_enable_or_value_missing_in_tree"
            ),
            "parsed": parsed,
        }
    error = abs(value - expected)
    passed = error <= tolerance and bool(parsed["is_conic_enabled"])
    return {
        "expected_rho": expected,
        "readback_rho": value,
        "abs_error": error,
        "passed": passed,
        "reason": None if passed else "rho_mismatch",
        "parsed": parsed,
    }


def _validate_public_conic_rho_number(value: Any) -> float:
    number = _finite_number(value, "SURFACE_ROUND_CONIC_RHO_INVALID", "expected_rho")
    if not (CONIC_RHO_MIN <= number <= CONIC_RHO_MAX):
        raise ValueError(
            f"SURFACE_ROUND_CONIC_RHO_RANGE: expected_rho must be in [{CONIC_RHO_MIN:g}, {CONIC_RHO_MAX:g}]"
        )
    return number
