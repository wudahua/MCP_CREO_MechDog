"""Adaptive section selection and sampled error checks for local smooth Blends."""

from __future__ import annotations

import math
from itertools import pairwise

from .stl_regions import _number, _region, _valid_ccw, plan_section_runs


def _mix(left, right, t):
    return [(x + t * (u - x), y + t * (v - y)) for (x, y), (u, v) in zip(left, right)]


def _estimate(rows, a, b):
    """Worst corresponding-point residual at the original, nonuniform heights."""
    _, low, left = rows[a]
    _, high, right = rows[b]
    peak, worst = 0.0, None
    for i in range(a + 1, b):
        _, z, observed = rows[i]
        predicted = _mix(left, right, (z - low) / (high - low))
        error = max(map(math.dist, observed, predicted))
        if error > peak:
            peak, worst = error, i
    return peak, worst


def _select(rows, required, tolerance, shift):
    last = len(rows) - 1
    # At least three stations for a smooth Blend. Start near mid-height.
    center = (rows[0][1] + rows[last][1]) / 2
    middle = min(range(1, last), key=lambda i: abs(rows[i][1] - center))
    keep = {0, middle, last, *required}
    pending = list(pairwise(sorted(keep)))
    while pending:
        a, b = pending.pop()
        if b == a + 1:
            continue
        peak, worst = _estimate(rows, a, b)
        if peak <= tolerance:
            left, right = rows[a][2], rows[b][2]
            if max(map(math.dist, left, right)) <= shift and all(
                _valid_ccw(_mix(left, right, t)) for t in (0.25, 0.5, 0.75)
            ):
                continue
            worst = (a + b) // 2
        keep.add(worst)
        pending.extend(((a, worst), (worst, b)))
    return sorted(keep)


def plan_adaptive_lofts(
    levels, *, max_gap_mm, max_shift_mm, tolerance_mm, max_sections=6, required_indices=()
):
    """Thin one uninterrupted run of aligned XY levels and partition it.

    max_gap_mm guards the source sequence. max_shift_mm also bounds retained
    steps. Pin user landmarks or failed validation levels via required_indices.
    The linear residual only bounds sampled correspondence, not the smooth
    surface. Independently measure reloaded parts, including both sides of
    each shared ring. No claim of tangent continuity between separate parts.
    """
    if not _number(tolerance_mm) or tolerance_mm <= 0:
        raise ValueError("Supply a positive finite selection tolerance in mm")
    if type(max_sections) is not int or not 4 <= max_sections <= 6:
        raise ValueError("Use a per-part budget of 4 to 6 sections")
    run = plan_section_runs(levels, max_gap_mm=max_gap_mm, max_shift_mm=max_shift_mm)
    if len(levels) < 3 or run["breaks"] or run["skipped"] or len(run["regions"]) != 1:
        raise ValueError("Supply at least three uninterrupted single-loop levels")
    if not isinstance(required_indices, (list, tuple)) or any(
        type(i) is not int or not 0 <= i < len(levels) for i in required_indices
    ):
        raise ValueError("Invalid required level index")
    # Preserve the original cyclic alignment across all future partition cuts.
    rows = {}
    for part in run["regions"][0]["segments"]:
        for i, section in enumerate(part["loft_args"]["sections"], part["first"]):
            points = [tuple(e["start"]) for e in section["entities"]]
            rows[i] = (i, float(levels[i][0]), points)
    indices = _select(rows, required_indices, tolerance_mm, max_shift_mm)
    result = _region([rows[i] for i in indices], max_sections)
    for part in result["segments"]:
        part["indices"] = [i for i in indices if part["first"] <= i <= part["last"]]
        part["loft_args"]["interpolation"] = "smooth"
    peak = max(_estimate(rows, a, b)[0] for a, b in pairwise(indices))
    return dict(
        segments=result["segments"],
        selected_indices=indices,
        linear_peak_mm=peak,
        artificial_end_caps=True,
        independent_parts=True,
        requires_measurement=True,
    )


def check_section_errors(expected_z_mm, measurements, *, tolerance_mm):
    """Aggregate independently measured nonnegative deviations over a fixed schedule.

    Supply (segment index, nominal Z, maximum bidirectional deviation) per
    slice, in order. Repeat Z at joints to require both zero-based segments.
    Use the same nominal keys after verifying actual slice positions and part
    revisions externally. A pass covers only these measurements.
    """
    if not _number(tolerance_mm) or tolerance_mm <= 0:
        raise ValueError("Supply a positive finite error tolerance in mm")
    if (
        not isinstance(expected_z_mm, (list, tuple))
        or not 2 <= len(expected_z_mm) <= 4096
        or not all(map(_number, expected_z_mm))
        or any(a > b for a, b in pairwise(expected_z_mm))
        or expected_z_mm[0] == expected_z_mm[-1]
        or not isinstance(measurements, (list, tuple))
        or len(measurements) != len(expected_z_mm)
    ):
        raise ValueError("Expected complete measurements for an increasing schedule")
    errors = []
    segment = 0
    for i, (z, row) in enumerate(zip(expected_z_mm, measurements)):
        if i and z == expected_z_mm[i - 1]:
            if i == 1 or i + 1 == len(expected_z_mm) or z == expected_z_mm[i - 2]:
                raise ValueError("Only internal joints can have two measurements")
            segment += 1
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 3
            or not all(map(_number, row))
            or type(row[0]) is not int
            or row[0] != segment
            or row[1] != z
            or row[2] < 0
        ):
            raise ValueError("Missing, misordered or invalid section error")
        errors.append(row[2])
    failed = [i for i, error in enumerate(errors) if error > tolerance_mm]
    return dict(
        samples_passed=not failed,
        failed_indices=failed,
        peak_mm=max(errors),
        worst_index=errors.index(max(errors)),
    )
