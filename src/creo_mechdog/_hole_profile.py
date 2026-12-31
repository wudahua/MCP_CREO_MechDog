"""Compare top-side recesses and verify the material depth between transitions."""

import math

from ._hole_geometry import EPS, require
from ._z_probe import finite, read_z_line
from .hole_pattern_check import _difference


def validate_profiles(profiles, count, diameter, height, depth_tol):
    if (
        not isinstance(profiles, dict)
        or not finite(depth_tol)
        or depth_tol < 0
        or (profiles and depth_tol >= height)
    ):
        raise ValueError("Expected a profile map and a valid depth tolerance")
    for slot, steps in profiles.items():
        if (
            type(slot) is not int
            or not 0 <= slot < count
            or not isinstance(steps, list)
            or not steps
        ):
            raise ValueError("Profiles must use zero-based design indices and nonempty lists")
        previous_size, previous_depth = math.inf, 0
        for step in steps:
            if not isinstance(step, dict):
                raise ValueError("Invalid recess")
            size = step.get("diameter_mm")
            if not finite(size) or not diameter < size < previous_size:
                raise ValueError("Diameters must decrease from the entry to the through bore")
            if set(step) == {"diameter_mm", "angle_deg"} and len(steps) == 1:
                angle = step["angle_deg"]
                if not finite(angle) or not 0 < angle < 180:
                    raise ValueError("Expected an included angle between 0 and 180 degrees")
                slope = math.tan(math.radians(angle / 2))
                if slope <= 0:
                    raise ValueError("Degenerate countersink")
                depth = (size - diameter) / (2 * slope)
            elif set(step) == {"diameter_mm", "depth_mm"}:
                depth = step["depth_mm"]
            else:
                raise ValueError("Expected flat steps or one conical entry")
            if not finite(depth) or not previous_depth < depth < height:
                raise ValueError("Depths must increase from the top within the plate")
            previous_size, previous_depth = size, depth


def compare_profile(row, expected, diameter_tol, depth_tol, angle_tol):
    actual = row["steps"]
    row["expected_steps"] = [dict(step) for step in expected]
    if len(actual) != len(expected):
        row["issues"].append("WRONG_STEP_COUNT")
    for measurement, design in zip(actual, expected):
        if ("angle_deg" in measurement) != ("angle_deg" in design):
            row["issues"].append("WRONG_SEAT_TYPE")
            continue
        for field, tol, code in (
            ("diameter_mm", diameter_tol, "STEP_DIAMETER"),
            ("depth_mm", depth_tol, "STEP_DEPTH"),
            ("angle_deg", angle_tol, "SINK_ANGLE"),
        ):
            if field not in design:
                continue
            error = _difference(measurement[field], design[field])
            measurement[field + "_error"] = error
            if abs(error) > tol:
                measurement.setdefault("issues", []).append(code)
                if code not in row["issues"]:
                    row["issues"].append(code)


def missing_witnesses(probe, mid, rev, levels, xy, offsets):
    """Only call a slot missing if it contains full thickness at every requested line."""
    for dx, dy in offsets:
        spans, error = read_z_line(probe, mid, rev, (xy[0] + dx, xy[1] + dy))
        require(
            error is None and len(spans) == 1 and math.dist(spans[0], levels) <= EPS,
            "MISSING_HOLE_UNCONFIRMED",
        )
    return {"empty": 0, "solid": len(offsets)}


def witnesses(row, probe, mid, rev, levels, offsets):
    center = row["xy_mm"]
    x, y = (round(t, 6) for t in row["expected_xy_mm"])
    exterior = set()
    inside = 0
    steps = row.get("steps", [])
    samples = [[] for _ in steps]
    for dx, dy in offsets:
        xy = (x + dx, y + dy)
        spans, error = read_z_line(probe, mid, rev, xy)
        require(error is None, "INCOMPLETE_PROBE")
        radius = math.dist(xy, center)
        if row["kind"] == "circle":
            margin = radius - row["diameter_mm"] / 2
        else:
            margin = max(abs(xy[k] - center[k]) for k in (0, 1)) - row["side_mm"] / 2
        require(abs(margin) > EPS, "BOUNDARY_WITNESS")
        if margin < 0:
            require(not spans, "INTERIOR_CONFLICT")
            inside += 1
            continue
        top = levels[1]
        for i in reversed(range(len(steps))):
            step = steps[i]
            gap = step["diameter_mm"] / 2 - radius
            require(abs(gap) > EPS, "BOUNDARY_WITNESS")
            if gap > 0:
                depth = step["depth_mm"]
                if "angle_deg" in step:
                    depth = gap / math.tan(math.radians(step["angle_deg"] / 2))
                top -= depth
                samples[i].append((xy[0] - center[0], xy[1] - center[1], radius))
                break
        else:
            if dx == 0 and dy != 0:
                exterior.add((0, math.copysign(1, dy)))
            if dy == 0 and dx != 0:
                exterior.add((math.copysign(1, dx), 0))
        require(
            len(spans) == 1 and math.dist(spans[0], (levels[0], top)) <= EPS, "EXTERIOR_CONFLICT"
        )
    require(inside and len(exterior) == 4, "INSUFFICIENT_WITNESSES")
    for step, pts in zip(steps, samples, strict=True):
        require(any(a * d + b * e < 0 for a, b, _ in pts for d, e, _ in pts), "UNSAMPLED_STEP")
        if "angle_deg" in step:
            require(max(t[2] for t in pts) - min(t[2] for t in pts) > EPS, "UNSAMPLED_SLOPE")
    result = {"empty": inside, "solid": len(offsets) - inside}
    if steps:
        result["step_lines"] = [len(pts) for pts in samples]
    return result
