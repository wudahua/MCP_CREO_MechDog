"""Exact 2D polygonal contour union for touching/overlapping closed loops (S9).

When a coordinate sketch contains two or more valid closed polygonal contours
(rectangles, polylines, or closed line loops) that touch or overlap (e.g. an
H-shape built from three touching rectangles), Creo's sketcher rejects the
shared/crossing boundaries.  This module computes the exact planar union of
those closed polygons before admission so callers do not have to manually trace
the merged outer boundary.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from creo_mechdog.profile_diagnostics import CLOSURE_TOLERANCE_MM, analyze_profile

_POLYGON_TYPES = {"rectangle", "line", "polyline"}
_EPS = 1e-6


def _analysis_entities(entities: list[Any]) -> list[dict[str, Any]] | None:
    """Raw sketch entities in the form the profile analyzer can read.

    ``submit`` runs this adapter before schema validation, so an arc can still
    arrive in a robust input form that carries no derived angles yet:
    ``three_points`` or ``start``/``end`` plus ``center``/``radius``. A copy is
    validated through the public ``Entity`` union to obtain exactly the geometry
    the native payload will use, while the caller's request stays untouched. A
    payload the schema refuses returns None and the operation is left as
    written; ``validate_operations`` then reports the normal error instead of
    this optional union step failing first.
    """
    from creo_mechdog.schema import normalized_entities

    return normalized_entities(entities)


def _pt_dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _extract_polygons(
    entities: list[dict[str, Any]],
    tolerance: float = CLOSURE_TOLERANCE_MM,
) -> list[list[tuple[float, float]]] | None:
    """Extract closed polygon vertex rings from polygonal non-construction entities.

    Returns ``None`` if any non-construction entity is non-polygonal (e.g. arc,
    circle, spline) or if line entities cannot be chained into clean closed rings.
    """
    polygons: list[list[tuple[float, float]]] = []
    loose_segments: list[tuple[tuple[float, float], tuple[float, float]]] = []

    for ent in entities:
        if not isinstance(ent, dict) or ent.get("construction"):
            continue
        etype = ent.get("type")
        if etype not in _POLYGON_TYPES:
            return None
        if etype == "rectangle":
            x0, y0 = float(ent["min"][0]), float(ent["min"][1])
            x1, y1 = float(ent["max"][0]), float(ent["max"][1])
            if abs(x1 - x0) <= _EPS or abs(y1 - y0) <= _EPS:
                return None
            polygons.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        elif etype == "polyline":
            pts = [(float(p[0]), float(p[1])) for p in ent.get("points", [])]
            if len(pts) < 3:
                return None
            if _pt_dist(pts[0], pts[-1]) <= max(tolerance, _EPS):
                pts = pts[:-1]
            if len(pts) < 3:
                return None
            polygons.append(pts)
        elif etype == "line":
            p0 = (float(ent["start"][0]), float(ent["start"][1]))
            p1 = (float(ent["end"][0]), float(ent["end"][1]))
            if _pt_dist(p0, p1) > _EPS:
                loose_segments.append((p0, p1))

    if loose_segments:
        # Chain loose segments into closed rings.
        tol = max(tolerance, 1e-5)
        unused = list(loose_segments)
        while unused:
            p0, p1 = unused.pop(0)
            ring = [p0, p1]
            while True:
                if len(ring) >= 3 and _pt_dist(ring[-1], ring[0]) <= tol:
                    ring.pop()
                    polygons.append(ring)
                    break
                cur = ring[-1]
                found_idx = -1
                next_pt: tuple[float, float] | None = None
                for idx, (a, b) in enumerate(unused):
                    if _pt_dist(cur, a) <= tol:
                        found_idx = idx
                        next_pt = b
                        break
                    if _pt_dist(cur, b) <= tol:
                        found_idx = idx
                        next_pt = a
                        break
                if found_idx < 0 or next_pt is None:
                    return None
                unused.pop(found_idx)
                ring.append(next_pt)

    return polygons if len(polygons) >= 2 else None


def _point_in_polygon(pt: tuple[float, float], ring: list[tuple[float, float]]) -> bool:
    """Ray-casting point-in-polygon test (strictly interior/exterior)."""
    x, y = pt
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y):
            x_int = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_int:
                inside = not inside
        j = i
    return inside


def _point_on_segment_param(
    pt: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> float | None:
    dx, dy = b[0] - a[0], b[1] - a[1]
    len2 = dx * dx + dy * dy
    if len2 <= 1e-18:
        return None
    seg_len = math.sqrt(len2)
    cross = abs((pt[0] - a[0]) * dy - (pt[1] - a[1]) * dx) / seg_len
    if cross > 1e-6:
        return None
    t = ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / len2
    if 1e-7 < t < 1.0 - 1e-7:
        return t
    return None


def _segment_intersection_param(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
) -> float | None:
    dax, day = a1[0] - a0[0], a1[1] - a0[1]
    dbx, dby = b1[0] - b0[0], b1[1] - b0[1]
    denom = dax * dby - day * dbx
    if abs(denom) <= 1e-12:
        return None
    rx, ry = b0[0] - a0[0], b0[1] - a0[1]
    t = (rx * dby - ry * dbx) / denom
    u = (rx * day - ry * dax) / denom
    if 1e-7 < t < 1.0 - 1e-7 and -1e-7 <= u <= 1.0 + 1e-7:
        return t
    return None


def _snap_key(pt: tuple[float, float]) -> tuple[int, int]:
    return (round(pt[0] * 1e5), round(pt[1] * 1e5))


def _union_polygons(
    polygons: list[list[tuple[float, float]]],
) -> list[list[tuple[float, float]]] | None:
    """Compute the exact 2D boundary rings of the union of closed polygons."""
    raw_segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    all_vertices: list[tuple[float, float]] = []
    for ring in polygons:
        n = len(ring)
        for i in range(n):
            a = ring[i]
            b = ring[(i + 1) % n]
            if _pt_dist(a, b) > _EPS:
                raw_segments.append((a, b))
                all_vertices.append(a)

    # Split every segment at every pairwise crossing and every vertex lying on it.
    atomic: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for idx, (a, b) in enumerate(raw_segments):
        params = [0.0, 1.0]
        for v in all_vertices:
            t = _point_on_segment_param(v, a, b)
            if t is not None:
                params.append(t)
        for jdx, (c, d) in enumerate(raw_segments):
            if idx == jdx:
                continue
            t = _segment_intersection_param(a, b, c, d)
            if t is not None:
                params.append(t)
        params.sort()
        dedup_t = [params[0]]
        for t in params[1:]:
            if t - dedup_t[-1] > 1e-7:
                dedup_t.append(t)
        for t0, t1 in zip(dedup_t, dedup_t[1:]):
            p0 = (a[0] + t0 * (b[0] - a[0]), a[1] + t0 * (b[1] - a[1]))
            p1 = (a[0] + t1 * (b[0] - a[0]), a[1] + t1 * (b[1] - a[1]))
            if _pt_dist(p0, p1) > 1e-5:
                atomic.append((p0, p1))

    # Deduplicate undirected atomic segments.
    seen_undirected: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    unique_segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for p0, p1 in atomic:
        k0, k1 = _snap_key(p0), _snap_key(p1)
        if k0 == k1:
            continue
        edge_key = (k0, k1) if k0 < k1 else (k1, k0)
        if edge_key in seen_undirected:
            continue
        seen_undirected.add(edge_key)
        unique_segments.append((p0, p1))

    # Keep only boundary segments (union interior on exactly one side) and orient
    # them so the union interior lies on the LEFT of (p0 -> p1).
    directed: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for p0, p1 in unique_segments:
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        seg_len = math.hypot(dx, dy)
        if seg_len <= 1e-5:
            continue
        nx, ny = -dy / seg_len, dx / seg_len
        offset = min(1e-3, 0.05 * seg_len)
        mid_x, mid_y = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
        left_pt = (mid_x + offset * nx, mid_y + offset * ny)
        right_pt = (mid_x - offset * nx, mid_y - offset * ny)
        in_left = any(_point_in_polygon(left_pt, ring) for ring in polygons)
        in_right = any(_point_in_polygon(right_pt, ring) for ring in polygons)
        if in_left and not in_right:
            directed.append((p0, p1))
        elif in_right and not in_left:
            directed.append((p1, p0))

    if not directed:
        return None

    # Stitch directed edges head-to-tail into closed loops.
    outgoing: dict[tuple[int, int], list[int]] = {}
    for idx, (p0, _p1) in enumerate(directed):
        outgoing.setdefault(_snap_key(p0), []).append(idx)

    used = [False] * len(directed)
    loops: list[list[tuple[float, float]]] = []
    for start_idx in range(len(directed)):
        if used[start_idx]:
            continue
        used[start_idx] = True
        p0, p1 = directed[start_idx]
        start_key = _snap_key(p0)
        ring = [p0, p1]
        while True:
            cur_key = _snap_key(ring[-1])
            if cur_key == start_key and len(ring) >= 3:
                ring.pop()
                break
            candidates = [i for i in outgoing.get(cur_key, []) if not used[i]]
            if not candidates:
                return None
            # Pick the sharpest right turn to keep loops simple at pinch vertices.
            prev_dx = ring[-1][0] - ring[-2][0]
            prev_dy = ring[-1][1] - ring[-2][1]
            in_angle = math.atan2(-prev_dy, -prev_dx)
            best_idx = candidates[0]
            if len(candidates) > 1:
                best_turn = 10.0
                for cand in candidates:
                    c0, c1 = directed[cand]
                    out_angle = math.atan2(c1[1] - c0[1], c1[0] - c0[0])
                    turn = (out_angle - in_angle) % (2.0 * math.pi)
                    if turn < best_turn:
                        best_turn = turn
                        best_idx = cand
            used[best_idx] = True
            ring.append(directed[best_idx][1])
        # Merge collinear consecutive edges.
        cleaned: list[tuple[float, float]] = []
        m = len(ring)
        for i in range(m):
            prev_p = ring[(i - 1) % m]
            cur_p = ring[i]
            next_p = ring[(i + 1) % m]
            v1x, v1y = cur_p[0] - prev_p[0], cur_p[1] - prev_p[1]
            v2x, v2y = next_p[0] - cur_p[0], next_p[1] - cur_p[1]
            l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
            if l1 <= _EPS or l2 <= _EPS:
                continue
            cross_sin = abs(v1x * v2y - v1y * v2x) / (l1 * l2)
            dot_cos = (v1x * v2x + v1y * v2y) / (l1 * l2)
            if cross_sin <= 1e-6 and dot_cos > 0.0:
                continue
            cleaned.append(cur_p)
        if len(cleaned) < 3:
            return None
        loops.append(cleaned)

    return loops if loops else None


def _line_circle_intersections(
    a: tuple[float, float],
    b: tuple[float, float],
    center: tuple[float, float],
    radius: float,
) -> list[tuple[float, float]]:
    """Return exact intersection points of segment a->b with circle(center, radius)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - center[0], a[1] - center[1]
    aa = dx * dx + dy * dy
    if aa <= 1e-18:
        return []
    bb = 2.0 * (fx * dx + fy * dy)
    cc = fx * fx + fy * fy - radius * radius
    disc = bb * bb - 4.0 * aa * cc
    if disc < -1e-9:
        return []
    sqrt_d = math.sqrt(max(0.0, disc))
    out: list[tuple[float, float]] = []
    for sign in (-1.0, 1.0):
        t = (-bb + sign * sqrt_d) / (2.0 * aa)
        if -1e-7 <= t <= 1.0 + 1e-7:
            t_c = max(0.0, min(1.0, t))
            pt = (a[0] + t_c * dx, a[1] + t_c * dy)
            if not out or _pt_dist(out[-1], pt) > 1e-6:
                out.append(pt)
    return out


def _circle_circle_intersections(
    c1: tuple[float, float],
    r1: float,
    c2: tuple[float, float],
    r2: float,
) -> list[tuple[float, float]]:
    """Return exact intersection points of two circles."""
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    if d <= 1e-9 or d > r1 + r2 + 1e-7 or d < abs(r1 - r2) - 1e-7:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
    h2 = r1 * r1 - a * a
    if h2 < -1e-9:
        return []
    h = math.sqrt(max(0.0, h2))
    px = c1[0] + a * dx / d
    py = c1[1] + a * dy / d
    if h <= 1e-7:
        return [(px, py)]
    rx, ry = -dy * h / d, dx * h / d
    return [(px + rx, py + ry), (px - rx, py - ry)]


def _extract_mixed_shapes(
    entities: list[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    """FEAT-114: extract closed analytic shapes (circles, polygons, slots, rounded_rectangles).

    Each shape is either:
      - ``{"kind": "circle", "center": (cx, cy), "radius": r}``
      - ``{"kind": "polygon", "ring": [(x, y), ...]}``
    """
    shapes: list[dict[str, Any]] = []
    loose_lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for ent in entities:
        if not isinstance(ent, dict) or ent.get("construction"):
            continue
        etype = ent.get("type")
        if etype == "circle":
            cx, cy = float(ent["center"][0]), float(ent["center"][1])
            r = float(ent["radius"])
            if r <= _EPS:
                return None
            shapes.append({"kind": "circle", "center": (cx, cy), "radius": r})
        elif etype == "rectangle":
            x0, y0 = float(ent["min"][0]), float(ent["min"][1])
            x1, y1 = float(ent["max"][0]), float(ent["max"][1])
            if abs(x1 - x0) <= _EPS or abs(y1 - y0) <= _EPS:
                return None
            shapes.append({"kind": "polygon", "ring": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]})
        elif etype == "polyline":
            pts = [(float(p[0]), float(p[1])) for p in ent.get("points", [])]
            if len(pts) < 3:
                return None
            if _pt_dist(pts[0], pts[-1]) <= 1e-4:
                pts = pts[:-1]
            if len(pts) < 3:
                return None
            shapes.append({"kind": "polygon", "ring": pts})
        elif etype == "line":
            p0 = (float(ent["start"][0]), float(ent["start"][1]))
            p1 = (float(ent["end"][0]), float(ent["end"][1]))
            if _pt_dist(p0, p1) > _EPS:
                loose_lines.append((p0, p1))
        else:
            return None

    if loose_lines:
        unused = list(loose_lines)
        while unused:
            p0, p1 = unused.pop(0)
            ring = [p0, p1]
            while True:
                if len(ring) >= 3 and _pt_dist(ring[-1], ring[0]) <= 1e-4:
                    ring.pop()
                    shapes.append({"kind": "polygon", "ring": ring})
                    break
                cur = ring[-1]
                found = -1
                nxt = None
                for idx, (a, b) in enumerate(unused):
                    if _pt_dist(cur, a) <= 1e-4:
                        found, nxt = idx, b
                        break
                    if _pt_dist(cur, b) <= 1e-4:
                        found, nxt = idx, a
                        break
                if found < 0 or nxt is None:
                    return None
                unused.pop(found)
                ring.append(nxt)

    return shapes if len(shapes) >= 2 else None


def _point_in_shape(pt: tuple[float, float], shape: dict[str, Any]) -> bool:
    if shape["kind"] == "circle":
        return _pt_dist(pt, shape["center"]) < shape["radius"] - 1e-7
    return _point_in_polygon(pt, shape["ring"])


def _union_mixed_shapes(shapes: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """FEAT-114: exact analytic 2D outer-loop union of circles and polygons.

    Splits every circle and polygon edge at all exact pairwise intersections
    (line-line, line-circle, circle-circle) and keeps only outer boundary
    segments/arcs (interior on exactly one side), emitting exact Creo ``line``
    and ``arc`` (``three_points``) entities with zero faceting.
    """
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    circles: list[tuple[tuple[float, float], float]] = []
    for sh in shapes:
        if sh["kind"] == "circle":
            circles.append((sh["center"], sh["radius"]))
        else:
            ring = sh["ring"]
            for i in range(len(ring)):
                a, b = ring[i], ring[(i + 1) % len(ring)]
                if _pt_dist(a, b) > _EPS:
                    lines.append((a, b))

    # 1. Split polygon line segments at all line-line, line-vertex, and line-circle intersections.
    out_entities: list[dict[str, Any]] = []
    seen_lines: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    ent_idx = 0

    for idx, (a, b) in enumerate(lines):
        params = [0.0, 1.0]
        for jdx, (c, d) in enumerate(lines):
            if idx == jdx:
                continue
            t = _segment_intersection_param(a, b, c, d)
            if t is not None:
                params.append(t)
            for v in (c, d):
                tv = _point_on_segment_param(v, a, b)
                if tv is not None:
                    params.append(tv)
        for ctr, rad in circles:
            for ipt in _line_circle_intersections(a, b, ctr, rad):
                ti = _point_on_segment_param(ipt, a, b)
                if ti is not None:
                    params.append(ti)
        params.sort()
        dedup_t = [params[0]]
        for t in params[1:]:
            if t - dedup_t[-1] > 1e-6:
                dedup_t.append(t)
        for t0, t1 in zip(dedup_t, dedup_t[1:]):
            p0 = (a[0] + t0 * (b[0] - a[0]), a[1] + t0 * (b[1] - a[1]))
            p1 = (a[0] + t1 * (b[0] - a[0]), a[1] + t1 * (b[1] - a[1]))
            seg_len = _pt_dist(p0, p1)
            if seg_len <= 1e-4:
                continue
            k0, k1 = _snap_key(p0), _snap_key(p1)
            ek = (k0, k1) if k0 < k1 else (k1, k0)
            if ek in seen_lines:
                continue
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            nx, ny = -dy / seg_len, dx / seg_len
            off = min(1e-3, 0.05 * seg_len)
            mx, my = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
            in_l = any(_point_in_shape((mx + off * nx, my + off * ny), sh) for sh in shapes)
            in_r = any(_point_in_shape((mx - off * nx, my - off * ny), sh) for sh in shapes)
            if in_l != in_r:
                seen_lines.add(ek)
                sp, ep = (p0, p1) if in_l else (p1, p0)
                out_entities.append(
                    {
                        "type": "line",
                        "name": f"u_{ent_idx}",
                        "start": [round(sp[0], 6), round(sp[1], 6)],
                        "end": [round(ep[0], 6), round(ep[1], 6)],
                    }
                )
                ent_idx += 1

    # 2. Split every circle at all circle-line and circle-circle intersections.
    for cidx, (ctr, rad) in enumerate(circles):
        angles: list[float] = []
        for a, b in lines:
            for ipt in _line_circle_intersections(a, b, ctr, rad):
                angles.append(math.atan2(ipt[1] - ctr[1], ipt[0] - ctr[0]) % (2.0 * math.pi))
        for oidx, (octr, orad) in enumerate(circles):
            if cidx == oidx:
                continue
            for ipt in _circle_circle_intersections(ctr, rad, octr, orad):
                angles.append(math.atan2(ipt[1] - ctr[1], ipt[0] - ctr[0]) % (2.0 * math.pi))
        angles.sort()
        dedup_a: list[float] = []
        for ang in angles:
            if not dedup_a or (ang - dedup_a[-1]) > 1e-6:
                dedup_a.append(ang)
        if len(dedup_a) >= 2 and (2.0 * math.pi - dedup_a[-1] + dedup_a[0]) <= 1e-6:
            dedup_a.pop()

        if len(dedup_a) < 2:
            # Whole circle: keep only if its boundary lies outside all other shapes.
            probe = (ctr[0] + (rad + 1e-3), ctr[1])
            if not any(_point_in_shape(probe, sh) for sh in shapes):
                out_entities.append(
                    {
                        "type": "circle",
                        "name": f"u_{ent_idx}",
                        "center": [round(ctr[0], 6), round(ctr[1], 6)],
                        "radius": round(rad, 6),
                    }
                )
                ent_idx += 1
            continue

        n_a = len(dedup_a)
        for i in range(n_a):
            a0 = dedup_a[i]
            a1 = dedup_a[(i + 1) % n_a]
            sweep = (a1 - a0) % (2.0 * math.pi)
            if sweep <= 1e-6:
                continue
            amid = a0 + 0.5 * sweep
            off = min(1e-3, 0.05 * rad * sweep)
            in_pt = (ctr[0] + (rad - off) * math.cos(amid), ctr[1] + (rad - off) * math.sin(amid))
            out_pt = (ctr[0] + (rad + off) * math.cos(amid), ctr[1] + (rad + off) * math.sin(amid))
            in_inside = any(_point_in_shape(in_pt, sh) for sh in shapes)
            out_inside = any(_point_in_shape(out_pt, sh) for sh in shapes)
            if in_inside and not out_inside:
                # Split arcs >= 175 deg into two sub-arcs so three_points is always well-conditioned.
                sub_spans = (
                    [(a0, a0 + 0.5 * sweep), (a0 + 0.5 * sweep, a0 + sweep)]
                    if sweep > math.radians(175.0)
                    else [(a0, a0 + sweep)]
                )
                for sa, ea in sub_spans:
                    ma = 0.5 * (sa + ea)
                    ps = [
                        round(ctr[0] + rad * math.cos(sa), 6),
                        round(ctr[1] + rad * math.sin(sa), 6),
                    ]
                    pm = [
                        round(ctr[0] + rad * math.cos(ma), 6),
                        round(ctr[1] + rad * math.sin(ma), 6),
                    ]
                    pe = [
                        round(ctr[0] + rad * math.cos(ea), 6),
                        round(ctr[1] + rad * math.sin(ea), 6),
                    ]
                    out_entities.append(
                        {
                            "type": "arc",
                            "name": f"u_{ent_idx}",
                            "three_points": [ps, pm, pe],
                        }
                    )
                    ent_idx += 1

    if not out_entities:
        return None
    # Reject degenerate no-op (e.g. externally tangent circles touching at a single pinch point)
    # and any non-manifold pinch vertex (endpoint degree != 2).
    if all(e.get("type") == "circle" for e in out_entities):
        return None
    vertex_deg: dict[tuple[int, int], int] = {}
    for ent in out_entities:
        if ent.get("type") == "line":
            s, e = ent["start"], ent["end"]
            ks, ke = _snap_key((s[0], s[1])), _snap_key((e[0], e[1]))
            vertex_deg[ks] = vertex_deg.get(ks, 0) + 1
            vertex_deg[ke] = vertex_deg.get(ke, 0) + 1
        elif ent.get("type") == "arc":
            pts = ent["three_points"]
            ks, ke = _snap_key((pts[0][0], pts[0][1])), _snap_key((pts[2][0], pts[2][1]))
            vertex_deg[ks] = vertex_deg.get(ks, 0) + 1
            vertex_deg[ke] = vertex_deg.get(ke, 0) + 1
    if vertex_deg and any(deg != 2 for deg in vertex_deg.values()):
        return None
    return out_entities


def auto_union_touching_contours(
    operations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Automatically union touching/overlapping closed polygonal contours in sketches."""
    out: list[dict[str, Any]] = []
    adaptations: list[dict[str, Any]] = []

    for op in operations:
        if not isinstance(op, dict) or op.get("op") != "sketch":
            out.append(op)
            continue
        if op.get("dimensions") or op.get("constraints"):
            out.append(op)
            continue
        entities = op.get("entities")
        if not isinstance(entities, list) or len(entities) < 2:
            out.append(op)
            continue
        analysis_entities = _analysis_entities(entities)
        if analysis_entities is None:
            out.append(op)
            continue
        tolerance = float(op.get("closure_tolerance_mm") or CLOSURE_TOLERANCE_MM)
        report = analyze_profile(analysis_entities, tolerance)
        if report.get("analysis") != "complete":
            out.append(op)
            continue
        cats = report.get("categories") or {}
        has_touch_or_cross = (cats.get("intersecting", {}).get("count", 0) > 0) or (
            cats.get("tangent", {}).get("count", 0) > 0
        )
        other_fatal = any(
            cats.get(name, {}).get("count", 0) > 0
            for name in ("open", "branched", "self_intersecting", "zero_area")
        )
        if not has_touch_or_cross or other_fatal or report.get("closed_contour_count", 0) < 2:
            out.append(op)
            continue

        polygons = _extract_polygons(analysis_entities, tolerance=tolerance)
        if polygons is not None:
            merged_loops = _union_polygons(polygons)
            if not merged_loops:
                out.append(op)
                continue

            new_entities: list[dict[str, Any]] = [
                copy.deepcopy(e) for e in entities if isinstance(e, dict) and e.get("construction")
            ]
            seg_idx = 0
            for loop in merged_loops:
                n = len(loop)
                for i in range(n):
                    p0 = loop[i]
                    p1 = loop[(i + 1) % n]
                    new_entities.append(
                        {
                            "type": "line",
                            "name": f"u_{seg_idx}",
                            "start": [round(p0[0], 6), round(p0[1], 6)],
                            "end": [round(p1[0], 6), round(p1[1], 6)],
                        }
                    )
                    seg_idx += 1

            updated = {**op, "entities": new_entities}
            out.append(updated)
            adaptations.append(
                {
                    "sketch_label": op.get("label"),
                    "mode": "polygon_union",
                    "input_polygons": len(polygons),
                    "output_loops": len(merged_loops),
                    "output_vertices": seg_idx,
                }
            )
            continue

        # FEAT-114: exact analytic Line + Arc / Circle 2D outer-loop union.
        mixed_shapes = _extract_mixed_shapes(analysis_entities)
        if mixed_shapes is None:
            out.append(op)
            continue
        merged_mixed = _union_mixed_shapes(mixed_shapes)
        if not merged_mixed:
            out.append(op)
            continue
        new_entities = [
            copy.deepcopy(e) for e in entities if isinstance(e, dict) and e.get("construction")
        ] + merged_mixed
        updated = {**op, "entities": new_entities}
        out.append(updated)
        adaptations.append(
            {
                "sketch_label": op.get("label"),
                "mode": "analytic_line_arc_union",
                "input_shapes": len(mixed_shapes),
                "output_entities": len(merged_mixed),
            }
        )

    return out, adaptations
