"""Read-only geometric candidates for a single shell with parallel planar ends.

Exact vertex identity is intentional. No welding, filling, snapping of centers to a
pattern, or inference of design intent. Coordinates remain in the source frame.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from itertools import pairwise

MAX_RECOGNITION_FACETS = 50_000
_MAX_RESULTS = 16
_SCALE = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, None: 1.0}
# Distances below are relative to the largest bounding box extent.
_EPS = 2e-6


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    x, y, z = a
    i, j, k = b
    return (y * k - z * j, z * i - x * k, x * j - y * i)


def _unit(v):
    length = math.hypot(*v)
    return tuple(x / length for x in v)


def _direction(v):
    n = _unit(v)
    # Resolve sign only for reporting; no assumption about the CAD datum.
    return n if max(n, key=abs) > 0 else tuple(-x for x in n)


def _axis(normals):
    # Weight by actual triangle area rather than mesh density.
    bins = defaultdict(list)
    for n in normals:
        v = n if max(n, key=abs) > 0 else tuple(-x for x in n)
        bins[tuple(round(x, 3) for x in _unit(v))].append(v)
    sums = (tuple(map(math.fsum, zip(*group))) for group in bins.values())
    return _direction(max(sums, key=lambda v: (math.hypot(*v), v)))


def _components(neighbors, labels):
    seen = set()
    for start, label in enumerate(labels):
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        part = []
        while stack:
            i = stack.pop()
            part.append(i)
            for j in neighbors[i]:
                if j not in seen and labels[j] == label:
                    stack.append(j)
                    seen.add(j)
        yield label, part


def _circle(points):
    """Centered algebraic least squares; residuals checked separately."""
    n = len(points)
    u, v = (math.fsum(a) / n for a in zip(*points))
    xy = [(x - u, y - v) for x, y in points]
    a, b, c, d, e = map(
        math.fsum,
        zip(
            *(
                (x * x, x * y, y * y, x * (x * x + y * y) / 2, y * (x * x + y * y) / 2)
                for x, y in xy
            )
        ),
    )
    det = a * c - b * b
    if det <= 1e-8 * (a + c) ** 2:
        return None
    center = (u + (d * c - b * e) / det, v + (a * e - b * d) / det)
    radii = [math.dist(center, p) for p in points]
    radius = math.fsum(radii) / n
    error = max(abs(r - radius) for r in radii)
    if radius < 100 * _EPS or error > max(_EPS, radius * 0.0002):
        return None
    return center, radius, error


def _ring(edges, xy):
    """A full, densely sampled rim, with actual edges in circular order."""
    ids = {p for edge in edges for p in edge}
    if len(ids) < 12 or len(ids) != len(edges):
        return None
    fit = _circle([xy[i] for i in sorted(ids)])
    if fit is None:
        return None
    (u, v), radius, error = fit
    angles = sorted((math.atan2(xy[i][1] - v, xy[i][0] - u), i) for i in ids)
    angles.append((angles[0][0] + math.tau, angles[0][1]))
    gap = 0.0
    for (a, i), (b, j) in pairwise(angles):
        if not 0 < b - a <= math.pi / 4 + 1e-6 or (min(i, j), max(i, j)) not in edges:
            return None
        gap = max(gap, b - a)
    return (u, v), radius, error, gap


def _wall(part, faces, xyz, normals, frame, winding):
    """Require a complete strip connecting two coaxial rims, not just two circles."""
    indices = {i for f in part for i in faces[f]}
    lo = min(xyz[i][2] for i in indices)
    hi = max(xyz[i][2] for i in indices)
    if hi - lo < 10 * _EPS:
        return None
    rims = [set(), set()]
    for f in part:
        ids = faces[f]
        levels = []
        for i in ids:
            z = xyz[i][2]
            if min(z - lo, hi - z) > _EPS:
                return None
            levels.append(int(hi - z < z - lo))
        if len(set(levels)) != 2:
            return None
        for k, i in enumerate(ids):
            if levels[k] == levels[k - 1]:
                edge = tuple(sorted((i, ids[k - 1])))
                side = rims[levels[k]]
                if edge in side:
                    return None
                side.add(edge)
    xy = {i: xyz[i][:2] for i in indices}
    a, b = (_ring(r, xy) for r in rims)
    if not a or not b or len(rims[0]) + len(rims[1]) != len(indices):
        return None
    tol = max(_EPS, min(a[1], b[1]) * 0.0002)
    if math.dist(a[0], b[0]) > tol:
        return None
    center = tuple((x + y) / 2 for x, y in zip(a[0], b[0]))
    # Use winding instead of STL normal records. A wall cannot flip sides.
    signs = set()
    for f in part:
        i = faces[f][0]
        radial = _sub(xy[i], center)
        n = normals[f]
        projection = tuple(_dot(n, d) for d in frame[:2])
        dot = _dot(radial, projection)
        if abs(dot) < 0.9 * math.hypot(*projection) * math.hypot(*radial) or not dot:
            return None
        signs.add(dot * winding < 0)
    if len(signs) != 1:
        return None
    return a, b, center, lo, hi, signs.pop(), rims


def _pattern(holes):
    """Report only a complete regular group of equal through bores."""
    if len(holes) < 3:
        return None
    centers = [h[0] for h in holes]
    radii = [h[1] for h in holes]
    fit = _circle(centers)
    if not fit or max(radii) - min(radii) > max(_EPS, min(radii) * 0.0004):
        return None
    (x, y), radius, error = fit
    angles = sorted(math.atan2(v - y, u - x) for u, v in centers)
    angles.append(angles[0] + math.tau)
    step = math.tau / len(holes)
    if any(abs(b - a - step) > min(0.001, step / 100) for a, b in pairwise(angles)):
        return None
    return (x, y), radius, error


def _boundary_components(edges):
    neighbors = defaultdict(set)
    for u, v in edges:
        neighbors[u].add(v)
        neighbors[v].add(u)
    count = 0
    while neighbors:
        count += 1
        _, adjacent = neighbors.popitem()
        stack = list(adjacent)
        while stack:
            stack.extend(neighbors.pop(stack.pop(), ()))
    return count


def recognize(triangles, unit):
    """Analyze one bounded, already validated snapshot of raw STL triangles."""
    scale = _SCALE[unit]
    report = dict(
        status="unsupported",
        source_unit=unit or "unspecified",
        coordinate_unit="mm" if unit else "unspecified",
        scale_to_mm=scale if unit else None,
        candidates_only=True,
        planes=[],
        walls=[],
        unclassified_faces=len(triangles),
    )
    ids = {}
    faces = []
    for tri in triangles:
        faces.append(tuple(ids.setdefault(p, len(ids)) for p in tri))
    cols = list(zip(*ids))
    lower = [min(c) for c in cols]
    lengths = [max(c) - lo for c, lo in zip(cols, lower)]
    span = max(lengths)
    if not span or not math.isfinite(span) or max(map(abs, lower)) + span > 1e100 or span < 1e-100:
        return dict(report, reason="unsupported_coordinate_range")
    pts = [tuple(x / span for x in _sub(p, lower)) for p in ids]
    edges = defaultdict(list)
    normals = []
    for i, (a, b, c) in enumerate(faces):
        normal = _cross(_sub(pts[b], pts[a]), _sub(pts[c], pts[a]))
        if math.hypot(*normal) < 1e-15:
            return dict(report, reason="degenerate_facet", face_index=i)
        normals.append(normal)
        for u, v in ((a, b), (b, c), (c, a)):
            edges[min(u, v), max(u, v)].append((i, u < v))
    boundary = [e for e, v in edges.items() if len(v) == 1]
    report["topology"] = dict(
        boundary_edges=len(boundary),
        boundary_components=_boundary_components(boundary),
        nonmanifold_edges=sum(len(v) > 2 for v in edges.values()),
        inconsistent_edges=sum(len(v) == 2 and v[0][1] == v[1][1] for v in edges.values()),
    )
    if any(report["topology"].values()):
        raw = list(ids)
        return dict(
            report,
            reason="invalid_edge_incidence",
            boundary_sample=[[[c * scale for c in raw[p]] for p in e] for e in boundary[:8]],
        )
    neighbors = [[] for _ in faces]
    for (i, _), (j, _) in edges.values():
        neighbors[i].append(j)
        neighbors[j].append(i)
    if len(next(_components(neighbors, [0] * len(faces)))[1]) != len(faces):
        return dict(report, reason="multiple_shells")
    volume6 = math.fsum(_dot(pts[f[0]], n) for f, n in zip(faces, normals))
    if abs(volume6) < 1e-12:
        return dict(report, reason="ambiguous_volume")
    axis = _axis(normals)
    x = _unit(
        _cross(axis, min(((1, 0, 0), (0, 1, 0), (0, 0, 1)), key=lambda p: abs(_dot(p, axis))))
    )
    frame = (x, _cross(axis, x), axis)
    xyz = [tuple(_dot(p, v) for v in frame) for p in pts]
    z = [p[2] for p in xyz]
    bottom, top = min(z), max(z)
    factor = span * scale

    def point(center, height):
        return [
            scale * (lo + span * _dot((*center, height), col))
            for lo, col in zip(lower, zip(*frame))
        ]

    report.update(axis=axis, axial_span=(top - bottom) * factor)
    labels = []
    for f, n in zip(faces, normals):
        heights = [z[i] for i in f]
        slope = abs(_dot(n, axis)) / math.hypot(*n)
        if max(heights) - min(heights) <= _EPS and slope > 0.999:
            labels.append("plane")
        else:
            labels.append("wall")
    # A pilot and a cone can have different vertex counts at each rim.
    # Individual pilot triangles then tilt despite the cylindrical fit.
    # Follow edges spanning the strip, never cross a level rim into the
    # next strip. _wall still requires two complete rings and valid winding.
    neighbors = [[] for _ in faces]
    for (a, b), ((i, _), (j, _)) in edges.items():
        if labels[i] != labels[j]:
            continue
        if labels[i] == "plane" or abs(z[a] - z[b]) > _EPS:
            neighbors[i].append(j)
            neighbors[j].append(i)
    groups = list(_components(neighbors, labels))
    disks = set()
    for label, part in groups:
        if label != "plane":
            continue
        indices = {i for f in part for i in faces[f]}
        lo, hi = min(z[i] for i in indices), max(z[i] for i in indices)
        if hi - lo > _EPS:
            continue
        border = Counter(
            tuple(sorted((i, faces[f][k - 1]))) for f in part for k, i in enumerate(faces[f])
        )
        disks.add(frozenset(e for e, count in border.items() if count == 1))
        if len(report["planes"]) < _MAX_RESULTS:
            report["planes"].append(
                dict(
                    point=point(xyz[min(indices)][:2], (hi + lo) / 2),
                    face_count=len(part),
                    first_face=min(part),
                    max_deviation=(hi - lo) * factor / 2,
                )
            )
        else:
            report["truncated"] = True
        report["unclassified_faces"] -= len(part)
    holes = []
    for label, part in groups:
        if label == "plane" or len(part) < 24:
            continue
        wall = _wall(part, faces, xyz, normals, frame, volume6)
        if not wall:
            continue
        a, b, center, lo, hi, internal, rims = wall
        cylindrical = abs(a[1] - b[1]) <= max(_EPS, min(a[1], b[1]) * 0.0002)
        kind = "cylinder" if cylindrical else "frustum"
        at_lower, at_upper = lo - bottom <= _EPS, top - hi <= _EPS
        if internal and cylindrical:
            if at_lower and at_upper:
                kind = "through_bore"
                holes.append((center, min(a[1], b[1])))
            elif at_lower != at_upper:
                floor = rims[1] if at_lower else rims[0]
                if frozenset(floor) in disks:
                    kind = "flat_bottom_bore"
        if len(report["walls"]) < _MAX_RESULTS:
            report["walls"].append(
                dict(
                    kind=kind,
                    internal=internal,
                    centers=[point(a[0], lo), point(b[0], hi)],
                    diameters=[2 * a[1] * factor, 2 * b[1] * factor],
                    height=(hi - lo) * factor,
                    max_vertex_fit_error=max(a[2], b[2]) * factor,
                    center_offset=math.dist(a[0], b[0]) * factor,
                    max_gap_deg=math.degrees(max(a[3], b[3])),
                    face_count=len(part),
                    first_face=min(part),
                )
            )
        else:
            report["truncated"] = True
        report["unclassified_faces"] -= len(part)
    if report["planes"] or report["walls"]:
        report["status"] = (
            "partial" if report["unclassified_faces"] or report.get("truncated") else "candidates"
        )
    else:
        report["reason"] = "no_supported_regions"
    if report["status"] == "candidates":
        pattern = _pattern(holes)
        if pattern:
            center, radius, error = pattern
            report["circular_pattern"] = dict(
                count=len(holes),
                center=point(center, bottom),
                radius=radius * factor,
                step_deg=360 / len(holes),
                max_radial_error=error * factor,
            )
    return report
