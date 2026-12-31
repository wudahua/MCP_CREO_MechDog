"""Compare a complete set of measured openings with a fixed XY design in mm."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

Point = tuple[float, float]


def _finite(value: object) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _point(value: object) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(map(_finite, value))


def _valid_opening(item: object) -> bool:
    if not isinstance(item, dict) or not _point(item.get("xy_mm")):
        return False
    if item.get("kind") == "circle" and item.get("side_mm") is None:
        size = item.get("diameter_mm")
    elif item.get("kind") == "square" and item.get("diameter_mm") is None:
        size = item.get("side_mm")
    else:
        return False
    return _finite(size) and size > 0


def _angle(xy: Point, origin: Point) -> float:
    return math.degrees(math.atan2(xy[1] - origin[1], xy[0] - origin[0])) % 360


def _difference(actual: float, nominal: float) -> float:
    # Subtract decimal mm inputs before rounding to float. Otherwise e.g.
    # 6.4 - 6.3 can exceed an inclusive 0.1 mm tolerance.
    return float(Decimal(str(actual)) - Decimal(str(nominal)))


def _validate_design(
    expected_xy_mm,
    origin_mm,
    diameter_mm,
    search_radius_mm,
    position_tol_mm,
    diameter_tol_mm,
    angle_tol_deg,
):
    limits = (diameter_mm, search_radius_mm, position_tol_mm, diameter_tol_mm, angle_tol_deg)
    if (
        not all(map(_finite, limits))
        or not 0 <= position_tol_mm < search_radius_mm
        or not 0 <= diameter_tol_mm < diameter_mm
        or not 0 <= angle_tol_deg <= 180
        or not _point(origin_mm)
        or not isinstance(expected_xy_mm, (list, tuple))
        or not expected_xy_mm
        or not all(map(_point, expected_xy_mm))
        or len(set(map(tuple, expected_xy_mm))) != len(expected_xy_mm)
        or any(not 0 < math.dist(p, origin_mm) < math.inf for p in expected_xy_mm)
    ):
        raise ValueError("Expected distinct off-axis design points and valid dimensions")


def compare_hole_pattern(
    openings: list[dict[str, Any]],
    *,
    expected_xy_mm: list[Point],
    origin_mm: Point,
    diameter_mm: float,
    search_radius_mm: float,
    position_tol_mm: float,
    diameter_tol_mm: float,
    angle_tol_deg: float,
) -> dict[str, Any]:
    """Check one diameter family without fitting or translating the design.

    The caller must first verify snapshot completeness, topology and units, and
    supply all openings in the inspection region. A circle has xy_mm and
    diameter_mm, a square has xy_mm and side_mm. PASS covers this comparison
    only. Clearance and evidence integrity are separate checks.

    Invalid specifications raise ValueError. Invalid observations and ambiguous
    associations return UNKNOWN. A complete empty list means no openings were
    found (FAIL). Row candidates and extra_indices index the input, from zero.
    Azimuth errors use the signed shortest turn in degrees, in [-180, 180).
    """
    _validate_design(
        expected_xy_mm,
        origin_mm,
        diameter_mm,
        search_radius_mm,
        position_tol_mm,
        diameter_tol_mm,
        angle_tol_deg,
    )
    if not isinstance(openings, list) or any(
        not _valid_opening(item) or not math.isfinite(math.dist(item["xy_mm"], origin_mm))
        for item in openings
    ):
        return {"status": "UNKNOWN", "reason": "INVALID_OPENING"}

    # Count in both directions so a shared observation cannot satisfy two slots.
    matches = [[] for _ in expected_xy_mm]
    uses = [0] * len(openings)
    for i, item in enumerate(openings):
        for j, point in enumerate(expected_xy_mm):
            x, y = item["xy_mm"]
            if math.hypot(_difference(x, point[0]), _difference(y, point[1])) <= search_radius_mm:
                matches[j].append(i)
                uses[i] += 1

    rows = []
    extra = [i for i, count in enumerate(uses) if count == 0]
    ambiguous = False
    for expected, indices in zip(expected_xy_mm, matches, strict=True):
        angle = _angle(expected, origin_mm)
        issues = []
        row = dict(
            expected_xy_mm=list(expected), angle_deg=angle, candidates=indices, issues=issues
        )
        rows.append(row)
        if not indices:
            issues.append("NO_MATCH")
            continue
        if len(indices) != 1 or uses[indices[0]] != 1:
            ambiguous = True
            issues.append("AMBIGUOUS")
            continue
        item = openings[indices[0]]
        xy = item["xy_mm"]
        delta = [_difference(xy[k], expected[k]) for k in (0, 1)]
        distance = math.hypot(*delta)
        row.update(kind=item["kind"], xy_mm=list(xy), delta_xy_mm=delta, position_error_mm=distance)
        if item["kind"] == "square":
            row.update(side_mm=item["side_mm"])
            issues.append("WRONG_SHAPE")
        else:
            error = _difference(item["diameter_mm"], diameter_mm)
            row.update(diameter_mm=item["diameter_mm"], diameter_error_mm=error)
            if abs(error) > diameter_tol_mm:
                issues.append("WRONG_DIAMETER")
        if distance > position_tol_mm:
            issues.append("OFFSET")
        if math.dist(xy, origin_mm) == 0:
            issues.append("UNDEFINED_ANGLE")
        else:
            azimuth = (_angle(xy, origin_mm) - angle + 180) % 360 - 180
            row.update(azimuth_error_deg=azimuth)
            if abs(azimuth) > angle_tol_deg:
                issues.append("ANGLE")

    status = "FAIL" if extra or any(r["issues"] for r in rows) else "PASS"
    result = dict(status="UNKNOWN" if ambiguous else status, rows=rows, extra_indices=extra)
    # A common shift explains errors but must never remove them.
    if len(rows) > 1 and not extra and all("OFFSET" in r["issues"] for r in rows):
        mean = [math.fsum(r["delta_xy_mm"][k] / len(rows) for r in rows) for k in (0, 1)]
        residual = max(math.dist(r["delta_xy_mm"], mean) for r in rows)
        if residual <= position_tol_mm and math.hypot(*mean) > position_tol_mm:
            result.update(translation_mm=mean, residual_max_mm=residual)
    return result
