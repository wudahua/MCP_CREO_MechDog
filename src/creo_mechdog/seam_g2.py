"""Check sampled seam curvature from recorded surface derivatives or two bicubic patches."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from creo_mechdog.seam_g1 import assess_seam, seam_from_receipt

DEFAULT_RELATIVE_EPSILON_PER_MM = 1e-9


def vector(value):
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 3
        or not all(type(x) in (int, float) and math.isfinite(x) for x in value)
    ):
        raise ValueError("expected three finite model-space coordinates")
    return tuple(float(x) for x in value)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def unit(v):
    length = math.hypot(*v)
    if not (0 < length < math.inf):
        raise ValueError("degenerate tangent")
    return tuple(x / length for x in v)


def frame(jet):
    # Use an orthonormal tangent frame, independent of the UV lengths and skew.
    du, dv = vector(jet["du"]), vector(jet["dv"])
    lu, lv = math.hypot(*du), math.hypot(*dv)
    x, v = unit(du), unit(dv)
    perpendicular = cross(x, v)
    sine = math.hypot(*perpendicular)
    if sine < 1e-10:
        raise ValueError("singular surface parameterization")
    n = unit(perpendicular)
    cosine = dot(x, v)
    uu = dot(n, vector(jet["duu"])) / lu / lu
    uv = dot(n, vector(jet["duv"])) / lu / lv
    vv = dot(n, vector(jet["dvv"])) / lv / lv
    xy = (uv - cosine * uu) / sine
    yy = (vv - 2 * cosine * uv + cosine**2 * uu) / sine**2
    return n, x, cross(n, x), vector((uu, xy, yy))


def compare_jets(a, b):
    na, xa, _, (aa, ab, ac) = frame(a)
    nb, xb, yb, (ba, bb, bc) = frame(b)
    sign = 1 if dot(na, nb) >= 0 else -1
    aligned = tuple(sign * x for x in nb)
    axis = cross(na, aligned)
    cosine = min(1.0, dot(na, aligned))
    plane_angle = math.degrees(math.atan2(math.hypot(*axis), cosine))
    # Minimal rotation transports A's frame into B's tangent plane.
    first = cross(axis, xa)
    second = cross(axis, first)
    ex = unit(tuple(x + i + j / (1 + cosine) for x, i, j in zip(xa, first, second)))
    ey = cross(aligned, ex)
    u, v = dot(ex, xb), dot(ex, yb)
    w, z = dot(ey, xb), dot(ey, yb)
    da = aa - sign * (ba * u * u + 2 * bb * u * v + bc * v * v)
    db = ab - sign * (ba * u * w + bb * (u * z + v * w) + bc * v * z)
    dc = ac - sign * (ba * w * w + 2 * bb * w * z + bc * z * z)
    # Spectral norm of a symmetric 2x2 matrix = worst absolute normal-curvature jump.
    jump = abs(da / 2 + dc / 2) + math.hypot(da / 2 - dc / 2, db)
    if not math.isfinite(jump):
        raise ValueError("curvature difference is outside finite range")
    return plane_angle, jump


def _jet_spectral_norm(jet):
    """Largest absolute normal curvature of one jet in any tangent direction."""
    _, _, _, (aa, ab, ac) = frame(jet)
    return abs(aa / 2 + ac / 2) + math.hypot(aa / 2 - ac / 2, ab)


def _protected_relative_difference(a, b, jump, epsilon):
    scale = max(_jet_spectral_norm(a), _jet_spectral_norm(b), epsilon)
    return jump / scale


def _limits(gap, angle, curvature):
    if (
        any(
            type(v) not in (float, int) or not math.isfinite(v) or v < 0
            for v in (gap, angle, curvature)
        )
        or gap == 0
    ):
        raise ValueError(
            "expected positive tolerance_mm and nonnegative finite angle/curvature tolerances"
        )


def _measure(
    rows,
    g1,
    gap_tol,
    angle_tol,
    tol,
    expected,
    *,
    relative_epsilon=DEFAULT_RELATIVE_EPSILON_PER_MM,
    analytic_roundoff_ulps=0,
):
    if (
        type(relative_epsilon) not in (float, int)
        or not math.isfinite(relative_epsilon)
        or relative_epsilon <= 0
    ):
        raise ValueError("expected a positive finite relative_epsilon_per_mm")
    result = {
        "status": "incomplete",
        "g1_status": g1,
        "scope": "sampled_seam",
        "curvature_tolerance_per_mm": tol,
        "relative_epsilon_per_mm": relative_epsilon,
        "expected_stations": expected,
        "measured_stations": 0,
        "max_jump_per_mm": None,
        "max_abs_curvature_diff_per_mm": None,
        "relative_curvature_diff_at_worst": None,
        "worst_station": None,
        "first_unmeasured": None,
        "reasons": [],
    }
    reasons = result["reasons"]
    angle_limit = angle_tol
    if analytic_roundoff_ulps and angle_tol:
        angle_limit += analytic_roundoff_ulps * math.ulp(angle_tol)
    chosen_jump = None
    chosen_relative = None
    if g1 == "failed":
        reasons.append("g1_failed")
    elif g1 != "passed":
        reasons.append("g1_incomplete")
    for row in rows:
        station = {"t_self": row.get("t_self")}
        if "edge_id" in row:
            station["edge_id"] = row["edge_id"]
        elif "t_other" in row:
            station["t_other"] = row["t_other"]
        try:
            if row.get("paired") is not True:
                raise ValueError("unpaired_station")
            p, q = vector(row["point_self_mm"]), vector(row["point_other_mm"])
            if math.dist(p, q) > gap_tol:
                result["g1_status"] = "failed"
                result.setdefault("first_g1_failure", station)
                if "gap_exceeds_tolerance" not in reasons:
                    reasons.append("gap_exceeds_tolerance")
                continue
            fold = row.get("angle_deg")
            if type(fold) not in (int, float) or not 0 <= fold <= 180:
                raise ValueError("unmeasured tangent angle")
            angle = fold
            if fold <= angle_limit:
                angle, jump = compare_jets(row["jet_self"], row["jet_other"])
                relative = _protected_relative_difference(
                    row["jet_self"], row["jet_other"], jump, relative_epsilon
                )
            if angle > angle_limit:
                result["g1_status"] = "failed"
                result.setdefault("first_g1_failure", station)
                if "tangent_plane_mismatch" not in reasons:
                    reasons.append("tangent_plane_mismatch")
                continue
        except (ArithmeticError, ValueError, KeyError, TypeError):
            if result["first_unmeasured"] is None:
                result["first_unmeasured"] = station
            continue
        result["measured_stations"] += 1
        maximum = max(jump, result["max_jump_per_mm"] or 0.0)
        result["max_jump_per_mm"] = maximum
        tie = analytic_roundoff_ulps * math.ulp(maximum)
        if (
            chosen_jump is None
            or maximum - chosen_jump > tie
            or (
                analytic_roundoff_ulps
                and maximum - jump <= tie
                and list(p) < result["worst_station"]["point_mm"]
            )
        ):
            result["worst_station"] = {
                **station,
                "point_mm": list(p),
                "abs_curvature_diff_per_mm": jump,
                "relative_curvature_diff": relative,
            }
            chosen_jump = jump
            chosen_relative = relative
    jump = result["max_jump_per_mm"]
    result["max_abs_curvature_diff_per_mm"] = jump
    result["relative_curvature_diff_at_worst"] = chosen_relative
    # Analytic patch derivatives can round differently under a UV change. Keep
    # measured receipt thresholds exact and keep the actual jump in the result.
    allowance = analytic_roundoff_ulps * math.ulp(tol) if tol else 0.0
    if jump is not None and jump - tol > allowance:
        reasons.append("curvature_jump_exceeds_tolerance")
    if any(
        r in reasons
        for r in (
            "g1_failed",
            "gap_exceeds_tolerance",
            "tangent_plane_mismatch",
            "curvature_jump_exceeds_tolerance",
        )
    ):
        result["status"] = "failed"
    elif not expected or result["measured_stations"] != expected:
        reasons.append("missing_curvature_evidence")
    elif g1 == "passed":
        result["status"] = "passed"
    return result


def assess_receipt(seam, tol):
    _limits(1, 0, tol)
    g1 = assess_seam(seam)
    n = seam.get("samples_per_edge")
    expected = 2 * n if type(n) is int and 5 <= n <= 129 else None
    rows = seam.get("samples")
    # Reject misbound or duplicate sample stations before using any curvature data.
    usable = (
        isinstance(rows, list)
        and len(rows) == expected
        and not set(g1["reasons"]).intersection(
            {
                "measurement_unavailable",
                "missing_bilateral_coverage",
                "inconsistent_sample_counts",
                "inconsistent_sample_rows",
                "missing_gap_or_angle_evidence",
            }
        )
    )
    return _measure(
        rows if usable else (),
        g1["status"],
        seam.get("tolerance_mm"),
        seam.get("angle_tolerance_deg"),
        tol,
        expected,
        relative_epsilon=seam.get("relative_epsilon_per_mm", DEFAULT_RELATIVE_EPSILON_PER_MM),
    )


def analyze_snapshot(data, tol):
    if isinstance(data, dict) and "patches" in data:
        if "seam" in data or "operations" in data:
            raise ValueError("supply one patch pair or one seam receipt")
        from creo_mechdog.seam_bezier import assess_patches

        return assess_patches(data, tol)
    return assess_receipt(seam_from_receipt(data), tol)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="JSON receipt, bicubic patch pair, or - for stdin")
    parser.add_argument("--tolerance-per-mm", required=True, type=float)
    args = parser.parse_args()
    try:
        data = json.loads(
            sys.stdin.read() if args.input == "-" else Path(args.input).read_text("utf-8-sig")
        )
        result = analyze_snapshot(data, args.tolerance_per_mm)
        print(json.dumps(result, allow_nan=False))
        return 0 if result["status"] == "passed" else 1
    except (ValueError, OSError, ArithmeticError) as exc:
        print(json.dumps({"status": "invalid_input", "message": str(exc)}))
        return 2


def assess_merged(seam):
    """One row already contains both sides. Never duplicate rows as two fictitious edges."""
    n = seam.get("samples_total")
    rows = seam.get("samples")
    reasons = []
    counts = (
        "position_samples",
        "side_a_valid_samples",
        "side_b_valid_samples",
        "paired_samples",
        "angle_samples",
    )
    if (
        type(n) is not int
        or not 5 <= n <= 129
        or not isinstance(rows, list)
        or len(rows) != n
        or any(type(seam.get(key)) is not int or seam[key] != n for key in counts)
        or seam.get("angle_failures") != 0
        or n != seam.get("samples_per_edge")
    ):
        reasons.append("incomplete_bilateral_coverage")
    status = seam.get("status") or {}
    if not all(
        status.get(k) is True
        for k in ("available", "scale_to_mm_known", "gap_available", "angle_available")
    ):
        reasons.append("measurement_unavailable")
    gap = seam.get("tolerance_mm")
    angle = seam.get("angle_tolerance_deg")
    tol = seam.get("curvature_tolerance_per_mm")
    _limits(gap, angle, tol)

    def measured(v):
        return type(v) in (float, int) and math.isfinite(v) and v >= 0

    if not reasons:
        for i, row in enumerate(rows):
            if (
                not isinstance(row, dict)
                or not all(row.get(k) is True for k in ("paired", "side_a_valid", "side_b_valid"))
                or row.get("t_self") != i / (n - 1)
                or not measured(row.get("angle_deg"))
                or not measured(row.get("gap_mm"))
            ):
                reasons.append("missing_station")
                break
    for key, field in (("max_gap_mm", "gap_mm"), ("max_normal_angle_deg", "angle_deg")):
        if not reasons and (
            not measured(seam.get(key)) or seam[key] != max(r[field] for r in rows)
        ):
            reasons.append("inconsistent_extrema")
    if reasons and isinstance(rows, list):
        reasons.extend(
            sorted(
                {
                    r["reason"]
                    for r in rows
                    if isinstance(r, dict) and isinstance(r.get("reason"), str)
                }
            )
        )
    usable = not reasons
    if usable:
        if seam["max_gap_mm"] > gap:
            reasons.append("gap_exceeds_tolerance")
        if seam["max_normal_angle_deg"] > angle:
            reasons.append("angle_exceeds_tolerance")
    g1 = "incomplete" if not usable else "failed" if reasons else "passed"
    seam["sampled_g1"] = {"status": g1, "scope": "merged_bilateral_stations", "reasons": reasons}
    g2 = _measure(
        rows if usable else (),
        g1,
        gap,
        angle,
        tol,
        n,
        relative_epsilon=seam.get("relative_epsilon_per_mm", DEFAULT_RELATIVE_EPSILON_PER_MM),
    )
    if not usable or g2["first_unmeasured"] is not None:
        g2["status"] = "incomplete"
        g2["reasons"].append("incomplete_bilateral_derivatives")
    if g1 != "passed" or g2["status"] == "incomplete":
        for key in (
            "max_jump_per_mm",
            "max_abs_curvature_diff_per_mm",
            "relative_curvature_diff_at_worst",
            "worst_station",
        ):
            g2[key] = None
    seam["sampled_g2"] = g2
    seam["curvature_samples"] = g2["measured_stations"]


if __name__ == "__main__":
    raise SystemExit(main())
