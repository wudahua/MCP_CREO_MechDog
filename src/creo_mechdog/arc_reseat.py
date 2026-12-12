"""BUG-242/#4: optional endpoint-fixed re-seating of sketch arcs.

A text export can share one vertex between two arcs while each arc's centre is
a few micrometres off the circle through its own two endpoints.  The declared
circle then cannot pass through both endpoints, and the build projects each
endpoint onto its own circle, opening a seam the caller never drew.

``arc_reseat="fit_endpoints"`` keeps the requested endpoints *fixed* and moves
the centre onto the chord's perpendicular bisector, choosing the solution on
the same side as the requested centre.  The radius follows from that centre, so
the arc passes through both endpoints exactly and the requested seam closes.
Nothing moves unless the caller asks for it and supplies a bound; every centre
and radius change is reported so the input correction stays separate from any
later solver drift.
"""

from __future__ import annotations

import math
from typing import Any

from creo_mechdog.profile_diagnostics import KERNEL_COINCIDENT_TOLERANCE_MM

#: One receipt sample is enough to explain a rejected profile; larger profiles
#: keep the totals and a bounded sample, like every other diagnostic block.
SAMPLE_LIMIT = 20

Point = tuple[float, float]

REASON_WITHIN_TOLERANCE = "within_kernel_tolerance"
REASON_NO_ENDPOINTS = "no_requested_endpoints"
REASON_DEGENERATE = "degenerate_after_reseat"
REASON_RADIUS_BELOW_CHORD = "radius_below_half_chord"
REASON_BOUND_EXCEEDED = "max_reseat_exceeded"


def _get(entity: Any, key: str, default: Any = None) -> Any:
    if isinstance(entity, dict):
        return entity.get(key, default)
    return getattr(entity, key, default)


def _point(value: Any) -> Point | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        return (float(value[0]), float(value[1]))
    except (TypeError, ValueError):
        return None


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _distance(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _angle_deg(point: Point, center: Point) -> float:
    return math.degrees(math.atan2(point[1] - center[1], point[0] - center[0]))


def sweep_degrees(start_deg: float, end_deg: float, direction: int) -> float:
    """Signed sweep in degrees: positive counterclockwise, negative clockwise."""
    magnitude = (end_deg - start_deg) % 360.0 if direction > 0 else (start_deg - end_deg) % 360.0
    return direction * magnitude


def request_record(entity: Any) -> dict[str, Any] | None:
    """The requested geometry of one endpoint-form arc, or None.

    Only ``center`` + ``start`` + ``end`` arcs are re-seatable: the endpoints
    are the caller's fixed points.  Angle-form arcs have no requested
    endpoints to keep, and ``three_points`` arcs already pass through theirs by
    construction.  Dicts (raw requests) and validated models are both accepted.
    """
    if _get(entity, "type") != "arc":
        return None
    if _get(entity, "construction"):
        return None
    name = _get(entity, "name")
    center = _point(_get(entity, "center"))
    start = _point(_get(entity, "start"))
    end = _point(_get(entity, "end"))
    if name is None or center is None or start is None or end is None:
        return None
    direction = _get(entity, "dir", 1)
    if type(direction) is not int or direction not in (-1, 1):
        return None
    radius = _finite(_get(entity, "radius"))
    start_angle = _finite(_get(entity, "start_angle"))
    end_angle = _finite(_get(entity, "end_angle"))
    return {
        "entity": str(name),
        "center": center,
        "start": start,
        "end": end,
        "radius": radius,
        "start_angle": start_angle,
        "end_angle": end_angle,
        "dir": direction,
    }


def _seat(record: dict[str, Any]) -> dict[str, Any]:
    """Move one centre onto the chord's perpendicular bisector.

    The requested endpoints stay fixed.  ``r_mean`` is the caller's own mean
    radius; when it cannot span the chord the minimum feasible radius (half the
    chord) is used and reported.  Of the two circles through both endpoints,
    the one whose centre is nearer the requested centre wins; an exact tie
    keeps the requested curvature side.
    """
    center: Point = record["center"]
    start: Point = record["start"]
    end: Point = record["end"]
    direction: int = record["dir"]
    start_radius = _distance(center, start)
    end_radius = _distance(center, end)
    chord = _distance(start, end)
    entry: dict[str, Any] = {
        "entity": record["entity"],
        "applicable": False,
        "reason": None,
        "center_before_uv": [center[0], center[1]],
        "center_after_uv": None,
        "center_shift_mm": None,
        "center_shift_direction_deg": None,
        "radius_before_mm": record["radius"],
        "radius_after_mm": None,
        "radius_change_mm": None,
        "start_radius_mm": start_radius,
        "end_radius_mm": end_radius,
        "radius_mismatch_mm": abs(start_radius - end_radius),
        "endpoint_move_mm": None,
        "dir": direction,
        "sweep_before_deg": None,
        "sweep_after_deg": None,
        "radius_raised_to_half_chord": False,
    }
    before_start = record["start_angle"]
    before_end = record["end_angle"]
    if before_start is None:
        before_start = _angle_deg(start, center)
    if before_end is None:
        before_end = _angle_deg(end, center)
    entry["sweep_before_deg"] = sweep_degrees(before_start, before_end, direction)

    declared = record["radius"] if record["radius"] is not None else start_radius
    declared_err = (
        max(abs(start_radius - declared), abs(end_radius - declared))
        if record["radius"] is not None
        else 0.0
    )
    if max(entry["radius_mismatch_mm"], declared_err) <= KERNEL_COINCIDENT_TOLERANCE_MM:
        entry["reason"] = REASON_WITHIN_TOLERANCE
        return entry
    if chord <= 1e-8:
        entry["reason"] = REASON_DEGENERATE
        return entry
    mean_radius = (start_radius + end_radius) / 2.0
    half = chord / 2.0
    if mean_radius < half:
        mean_radius = half
        entry["radius_raised_to_half_chord"] = True
    height = math.sqrt(max(mean_radius * mean_radius - half * half, 0.0))
    midpoint = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
    unit = (-(end[1] - start[1]) / chord, (end[0] - start[0]) / chord)
    first = (midpoint[0] + height * unit[0], midpoint[1] + height * unit[1])
    second = (midpoint[0] - height * unit[0], midpoint[1] - height * unit[1])
    first_move = _distance(first, center)
    second_move = _distance(second, center)
    if abs(first_move - second_move) <= 1e-12:
        side = (end[0] - start[0]) * (center[1] - start[1]) - (end[1] - start[1]) * (
            center[0] - start[0]
        )
        new_center = first if side >= 0.0 else second
    else:
        new_center = first if first_move < second_move else second
    new_radius = _distance(new_center, start)
    start_deg = _angle_deg(start, new_center)
    end_deg = _angle_deg(end, new_center)
    new_sweep = sweep_degrees(start_deg, end_deg, direction)
    if (
        not math.isfinite(new_radius)
        or new_radius <= 1e-8
        or abs(new_sweep) <= 1e-9
        or abs(new_sweep) >= 360.0 - 1e-9
    ):
        entry["reason"] = REASON_DEGENERATE
        return entry
    shift_x = new_center[0] - center[0]
    shift_y = new_center[1] - center[1]
    entry.update(
        {
            "applicable": True,
            "center_after_uv": [new_center[0], new_center[1]],
            "center_shift_mm": math.hypot(shift_x, shift_y),
            "center_shift_direction_deg": math.degrees(math.atan2(shift_y, shift_x)),
            "radius_after_mm": new_radius,
            "radius_change_mm": abs(new_radius - declared),
            "start_angle_deg": start_deg,
            "end_angle_deg": end_deg,
            "sweep_after_deg": new_sweep,
            # Both requested endpoints stay fixed by construction; the move is
            # the centre and radius below, not the endpoints.
            "endpoint_move_mm": 0.0,
        }
    )
    return entry


def plan(entities: list[Any], max_change_mm: float | None = None) -> dict[str, Any]:
    """Report what endpoint-fixed re-seating would change; never mutates input.

    ``max_change_mm`` bounds both the centre shift and the radius change of one
    arc.  An arc above the bound is refused (``max_reseat_exceeded``) so the
    caller can reject the submission before a job exists.
    """
    records = [record for record in map(request_record, entities) if record is not None]
    entries = [_seat(record) for record in records]
    refused = [
        entry
        for entry in entries
        if entry["applicable"] is False
        and entry["reason"] not in (REASON_WITHIN_TOLERANCE, REASON_NO_ENDPOINTS)
    ]
    applicable = [entry for entry in entries if entry["applicable"]]
    if max_change_mm is not None:
        over = [
            entry
            for entry in applicable
            if max(entry["center_shift_mm"], entry["radius_change_mm"]) > max_change_mm
        ]
        for entry in over:
            entry["applicable"] = False
            entry["reason"] = REASON_BOUND_EXCEEDED
        refused.extend(over)
        applicable = [entry for entry in applicable if entry["applicable"]]
    center_moves = [entry["center_shift_mm"] for entry in applicable]
    radius_moves = [entry["radius_change_mm"] for entry in applicable]
    if not records:
        reason = REASON_NO_ENDPOINTS
    elif not applicable and not refused:
        reason = REASON_WITHIN_TOLERANCE
    else:
        reason = None
    return {
        "mode": "fit_endpoints",
        "bound_mm": max_change_mm,
        "arc_count": len(records),
        "applicable_count": len(applicable),
        "refused_count": len(refused),
        "applied": bool(applicable) and not refused,
        "reason": reason,
        "max_change_mm": max(
            center_moves + radius_moves,
            default=0.0,
        ),
        "max_center_shift_mm": max(center_moves, default=0.0),
        "max_radius_change_mm": max(radius_moves, default=0.0),
        "arcs": applicable[:SAMPLE_LIMIT],
        "refused": refused[:SAMPLE_LIMIT],
        "truncated": len(applicable) > SAMPLE_LIMIT or len(refused) > SAMPLE_LIMIT,
    }


def write(entities: list[Any], receipt: dict[str, Any]) -> None:
    """Apply a successful plan to validated entities, in place.

    Only the four circle fields change; the requested endpoints stay on the
    model for ``arc_endpoint_normalization`` and the endpoint policy, and the
    direction is never flipped.
    """
    if not receipt.get("applied"):
        return
    by_name = {
        str(_get(entity, "name")): entity for entity in entities if _get(entity, "type") == "arc"
    }
    for entry in receipt.get("arcs") or []:
        entity = by_name.get(entry["entity"])
        if entity is None:
            continue
        values = {
            "center": list(entry["center_after_uv"]),
            "radius": entry["radius_after_mm"],
            "start_angle": entry["start_angle_deg"],
            "end_angle": entry["end_angle_deg"],
        }
        if isinstance(entity, dict):
            entity.update(values)
        else:
            for key, value in values.items():
                setattr(entity, key, value)


def summary(receipt: dict[str, Any]) -> str:
    """One sentence naming the performed or refused input correction."""
    if receipt.get("reason") == REASON_NO_ENDPOINTS:
        return (
            "arc_reseat='fit_endpoints' had no effect: no arc supplied both start and end "
            "endpoints (use the start/end form, or three_points for an exact circle)"
        )
    if receipt.get("reason") == REASON_WITHIN_TOLERANCE:
        return (
            "arc_reseat='fit_endpoints' had no effect: every requested arc already passes "
            "through both endpoints within the kernel coincidence tolerance"
        )
    if receipt.get("refused_count"):
        first = receipt["refused"][0]
        return (
            f"arc_reseat='fit_endpoints' was refused for {first['entity']} "
            f"({first['reason']}): centre shift "
            f"{first.get('center_shift_mm') or 0.0:.6f} mm, radius change "
            f"{first.get('radius_change_mm') or 0.0:.6f} mm"
        )
    return (
        f"arc_reseat='fit_endpoints' moved {receipt['applicable_count']} centre(s) onto the "
        f"chord bisector (largest centre shift {receipt['max_center_shift_mm']:.6f} mm, "
        f"largest radius change {receipt['max_radius_change_mm']:.6f} mm); the requested "
        "endpoints were kept"
    )
