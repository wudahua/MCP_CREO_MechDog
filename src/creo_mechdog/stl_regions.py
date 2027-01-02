"""Segment ordered, sampled XY slices into independent native solid loft plans."""

from __future__ import annotations

import math
from itertools import pairwise

from .stl_sections import _check_polygon, _loft_args, _turn


def _number(x):
    return type(x) in (int, float) and abs(x) <= 1e9


def _valid_ccw(points):
    if len(set(points)) != len(points):
        return False
    try:
        _check_polygon([(x, y, 0.0) for x, y in points + points[:1]])
    except ValueError:
        return False
    return True


def _area(points):
    return math.fsum(_turn(points[0], a, b) for a, b in pairwise(points)) / 2


def _read(paths):
    if not isinstance(paths, (list, tuple)):
        raise ValueError("paths must be a sequence")
    if len(paths) != 1:
        return None, "multiple_paths" if paths else "empty"
    path = paths[0]
    if not isinstance(path, (list, tuple)) or not 2 <= len(path) <= 129:
        raise ValueError("Expected 2 to 129 XY points")
    points = []
    for p in path:
        if not isinstance(p, (tuple, list)) or len(p) != 2 or not all(map(_number, p)):
            raise ValueError("Expected finite XY samples in mm")
        points.append(tuple(map(float, p)))
    if points[0] != points[-1]:
        return None, "open"
    points.pop()
    if len(points) < 3:
        return None, "invalid_polygon"
    if _area(points) < 0:
        points = points[:1] + points[:0:-1]
    if not _valid_ccw(points):
        return None, "invalid_polygon"
    return points, None


def _align(prev, points):
    # Preserve coordinates. Only shift the seam, minimizing the largest
    # displacement before using squared error to break ties.
    def cost(i):
        dist = [math.dist(p, points[(j + i) % len(points)]) for j, p in enumerate(prev)]
        return max(dist), math.fsum(x * x for x in dist), i

    peak, _, i = min(map(cost, range(len(points))))
    return points[i:] + points[:i], peak


def _break_reason(prev, cur, gap, max_gap, max_shift):
    if gap > max_gap:
        return "level_gap", cur
    if len(prev) != len(cur):
        return "sample_count", cur
    aligned, peak = _align(prev, cur)
    if peak > max_shift:
        return "point_shift", cur
    for t in (0.25, 0.5, 0.75):
        mid = [(x + t * (u - x), y + t * (v - y)) for (x, y), (u, v) in zip(prev, aligned)]
        if not _valid_ccw(mid):
            return "intermediate_polygon", cur
    return None, aligned


def _segment(rows):
    rings = [[(x, y, z) for x, y in points + points[:1]] for _, z, points in rows]
    return dict(
        first=rows[0][0], last=rows[-1][0], base_z_mm=rows[0][1], loft_args=_loft_args(rings)
    )


def _region(rows, limit):
    # Balance intervals, not vertices. Adjacent parts reuse exactly one
    # aligned ring, including its seam. Do not re-align at a part boundary.
    spans = len(rows) - 1
    count = math.ceil(spans / (limit - 1))
    cuts = [i * spans // count for i in range(count + 1)]
    return dict(
        first=rows[0][0],
        last=rows[-1][0],
        segments=[_segment(rows[a : b + 1]) for a, b in pairwise(cuts)],
    )


def plan_section_runs(levels, *, max_gap_mm, max_shift_mm, max_sections=6):
    """Group increasing (z_mm, paths) levels, preserving every accepted sample.

    Supply every level (including gaps), one common frame and comparable
    arc-length sampling. Each path is an ordered XY walk. Closure is explicit.
    An empty level or multiple paths is a barrier. Indices are zero-based,
    inclusive. A break at i excludes the interval from i-1 to i. Unsupported
    levels and isolated rings are skipped. Plans never execute or join parts.
    """
    if not all(_number(x) and x > 0 for x in (max_gap_mm, max_shift_mm)):
        raise ValueError("Supply positive finite gap and shift limits in mm")
    if type(max_sections) is not int or not 2 <= max_sections <= 6:
        raise ValueError("Use 2 to 6 sections per segment")
    if not isinstance(levels, (tuple, list)) or not 2 <= len(levels) <= 256:
        raise ValueError("Supply 2 to 256 ordered levels")
    regions, skipped, breaks = [], [], []
    run = []

    def finish():
        if len(run) > 1:
            regions.append(_region(run, max_sections))
        elif run:
            skipped.append(dict(index=run[0][0], reason="isolated"))
        run.clear()

    previous = None
    for idx, row in enumerate(levels):
        if not isinstance(row, (list, tuple)) or len(row) != 2 or not _number(row[0]):
            raise ValueError("Expected (z_mm, paths)")
        z = float(row[0])
        if previous is not None and z <= previous:
            raise ValueError("Levels must increase strictly")
        previous = z
        points, reason = _read(row[1])
        if reason:
            finish()
            skipped.append(dict(index=idx, reason=reason))
            continue
        if run:
            _, height, last = run[-1]
            reason, points = _break_reason(last, points, z - height, max_gap_mm, max_shift_mm)
            if reason:
                finish()
                breaks.append(dict(index=idx, reason=reason))
        run.append((idx, z, points))
    finish()
    return dict(
        regions=regions,
        skipped=skipped,
        breaks=breaks,
        artificial_end_caps=True,
        independent_parts=True,
    )
