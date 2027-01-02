"""Read-only boundary triage and local, parallel section plans for native Blend."""

from __future__ import annotations

import math
from itertools import pairwise

from .profile_checks import closed_profile
from .schema import validate_operations
from .stl_recognition import _cross, _dot, _sub


def _positive(x):
    return type(x) in (float, int) and 0 < x <= 1e9


def _points(points, limit):
    if not isinstance(points, (list, tuple)) or not 2 <= len(points) <= limit:
        raise ValueError("Expected an ordered, bounded path")
    out = []
    for p in points:
        if (
            not isinstance(p, (list, tuple))
            or len(p) != 3
            or any(type(x) not in (float, int) or not abs(x) <= 1e9 for x in p)
        ):
            raise ValueError("Expected finite XYZ coordinates")
        out.append(tuple(map(float, p)))
    if any(a == b for a, b in pairwise(out)):
        raise ValueError("Consecutive vertices must be distinct")
    if len(set(out[:-1] if out[0] == out[-1] else out)) != len(out) - (out[0] == out[-1]):
        raise ValueError("Repeated interior vertex")
    return out


def _center(points):
    return tuple(math.fsum(axis) / len(axis) for axis in zip(*points))


def classify_boundary(points, *, planarity_tolerance):
    """Describe one ordered edge walk in its input units. Never close a gap.

    Only exact repetition of the first vertex declares a cycle. Planarity uses
    the area-vector normal through the vertex mean. No topology, hole intent,
    self-intersection or permission to cap a boundary is inferred.
    """
    if not _positive(planarity_tolerance):
        raise ValueError("Supply a positive planarity tolerance in source units")
    path = _points(points, 50_001)
    report = dict(
        edge_count=len(path) - 1, length=math.fsum(math.dist(a, b) for a, b in pairwise(path))
    )
    if path[0] != path[-1]:
        return dict(report, kind="open_chain", endpoint_gap=math.dist(path[0], path[-1]))
    if len(path) < 4:
        raise ValueError("A cycle needs at least three vertices")
    center = _center(path[:-1])
    local = [_sub(p, center) for p in path]
    scale = max(math.hypot(*p) for p in local)
    if not scale:
        return dict(report, kind="indeterminate_loop")
    scaled = [tuple(x / scale for x in p) for p in local]
    areas = [_cross(a, b) for a, b in pairwise(scaled)]
    normal = tuple(math.fsum(c) for c in zip(*areas))
    size = math.hypot(*normal)
    if size <= 1e-12:
        return dict(report, kind="indeterminate_loop")
    normal = [x / size for x in normal]
    deviation = max(abs(_dot(normal, p)) for p in local)
    return dict(
        report,
        kind="planar_loop" if deviation <= planarity_tolerance else "spatial_loop",
        plane_point=list(center),
        normal=normal,
        max_plane_distance=deviation,
    )


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _check_polygon(path):
    # The input and the reduced polygon must both be simple. Do not let
    # simplification erase a crossing or create a new one.
    edges = list(pairwise(path))
    for i, (a, b) in enumerate(edges):
        c = edges[i - 1][0]
        if _turn(c, a, b) == 0 and _dot(_sub(c, a), _sub(b, a)) > 0:
            raise ValueError("Backtracking section")
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            c, d = edges[j]
            if any(
                max(a[k], b[k]) < min(c[k], d[k]) or max(c[k], d[k]) < min(a[k], b[k])
                for k in (0, 1)
            ):
                continue
            if _turn(a, b, c) * _turn(a, b, d) <= 0 and _turn(c, d, a) * _turn(c, d, b) <= 0:
                raise ValueError("Self-intersecting section")
    if math.fsum(_turn(path[0], a, b) for a, b in edges) <= 0:
        raise ValueError("Expected counterclockwise sections with positive area")


def _distance(p, a, b):
    ab = _sub(b, a)
    squared = _dot(ab, ab)
    if not squared:
        return math.dist(p, a)
    t = min(1, max(0, _dot(_sub(p, a), ab) / squared))
    return math.hypot(*(x - t * y for x, y in zip(_sub(p, a), ab)))


def _reduce(rings, tolerance, max_segments):
    # Split the worst chord across ALL sections. Retaining identical indices
    # avoids independent corner counts and keeps the supplied seam at index 0.
    last = len(rings[0]) - 1
    keep = {0, last}
    pending = [(0, last)]
    worst = 0.0
    while pending:
        i, j = pending.pop()
        if j - i < 2:
            continue
        error, k = max((_distance(r[t], r[i], r[j]), t) for r in rings for t in range(i + 1, j))
        if error <= tolerance and (i, j) != (0, last):
            worst = max(worst, error)
            continue
        if len(keep) - 1 >= max_segments:
            raise ValueError("Segment budget cannot meet the requested chord tolerance")
        keep.add(k)
        pending.extend([(i, k), (k, j)])
    if len(keep) < 4:
        raise ValueError("Tolerance collapsed the section")
    return sorted(keep), worst


def build_section_loft_plan(rings_mm, *, chord_tolerance_mm, max_segments=64):
    """Plan an explicitly local, capped loft from matched closed XY sections.

    Supply 2–6 increasing Z levels in mm, equal point counts, CCW order,
    corresponding samples and aligned start vertices. Returns arguments for
    creo_new_loft_part, never executes it. End caps are artificial. Chord error
    is measured at supplied samples only, not over the original surface.
    """
    if (
        not _positive(chord_tolerance_mm)
        or type(max_segments) is not int
        or not 3 <= max_segments <= 128
    ):
        raise ValueError("Expected a positive tolerance and 3 to 128 segments")
    if not isinstance(rings_mm, (list, tuple)) or not 2 <= len(rings_mm) <= 6:
        raise ValueError("Expected 2 to 6 parallel sections")
    rings = []
    heights = []
    for raw in rings_mm:
        path = _points(raw, 513)
        z = path[0][2]
        if len(path) < 4 or path[0] != path[-1] or any(p[2] != z for p in path):
            raise ValueError("Expected explicitly closed, constant-Z loops")
        if rings and (len(path) != len(rings[0]) or z <= heights[-1]):
            raise ValueError("Use matching samples at strictly increasing Z")
        _check_polygon(path)
        rings.append(path)
        heights.append(z)
    keep, error = _reduce(rings, chord_tolerance_mm, max_segments)
    profiles = []
    previous = None
    for ring in rings:
        reduced = [ring[k] for k in keep]
        _check_polygon(reduced)
        # Screen for obvious twists due to poor correspondence. These samples
        # do not certify the entire interpolated surface.
        if previous is not None:
            for t in (0.25, 0.5, 0.75):
                mid = [
                    tuple(x + t * (y - x) for x, y in zip(a, b)) for a, b in zip(previous, reduced)
                ]
                if len(set(mid[:-1])) != len(mid) - 1:
                    raise ValueError("Collapsed intermediate section")
                _check_polygon(mid)
        previous = reduced
        profiles.append(reduced)
    return dict(
        local_envelope_only=True,
        artificial_end_caps=True,
        first_z_mm=heights[0],
        retained_indices=keep[:-1],
        max_sample_error_mm=error,
        loft_args=_loft_args(profiles),
    )


def _loft_args(profiles):
    """Encode preflighted closed XYZ profiles without changing shared seams."""
    sketches = []
    for i, reduced in enumerate(profiles):
        entities = [
            dict(type="line", name=f"e{j}", start=list(a[:2]), end=list(b[:2]))
            for j, (a, b) in enumerate(pairwise(reduced))
        ]
        closed_profile(entities)
        sketches.append(
            dict(
                op="sketch",
                label=f"profile_{i + 1}",
                plane="XY",
                offset=reduced[0][2] - profiles[0][0][2],
                dimensioning="coordinates",
                entities=entities,
            )
        )
    validate_operations(sketches)
    return dict(
        sections=sketches,
        interpolation="straight",
        label="section_blend",
        assertions=dict(require_solid=True),
        replace_if_exists=False,
    )
