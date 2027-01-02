"""Bounded analytic sketch arrangement for CrossCAD region anchors (local millimetres)."""

from __future__ import annotations

import cmath
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Any

from creo_mechdog.crosscad.units import (
    is_finite_number,
    is_positive_number,
    is_vec3,
    pt3_m_to_mm,
    vec_cross,
    vec_dot,
)

EPS = 0.000003  # absorb sketch coordinate rounding only (nine SI decimals)
BOUNDARY_EPS = 0.005  # reject anchor points sitting on/near sketch boundaries (mm)
PLANE_EPS = 0.01  # max allowed off-plane or frame-mismatch error (mm)


def cross(a: complex, b: complex) -> float:
    return (a.conjugate() * b).imag


@dataclass(frozen=True)
class Edge:
    a: complex
    b: complex
    center: complex | None = None
    sweep: float = 0

    def reverse(self) -> Edge:
        return Edge(self.b, self.a, self.center, -self.sweep)

    @property
    def is_full_circle(self) -> bool:
        return self.center is not None and abs(abs(self.sweep) - math.tau) < 1e-6

    @property
    def tangent(self) -> complex:
        return self.b - self.a if self.center is None else (self.a - self.center) * 1j * self.sweep

    @property
    def mid(self) -> complex:
        if self.center is None:
            return (self.a + self.b) / 2
        if self.is_full_circle:
            return self.center - (self.a - self.center)
        return self.center + (self.a - self.center) * cmath.exp(0.5j * self.sweep)

    @property
    def length(self) -> float:
        return (
            abs(self.b - self.a)
            if self.center is None
            else abs(self.a - self.center) * abs(self.sweep)
        )

    @property
    def twice_area(self) -> float:
        if self.is_full_circle:
            r = abs(self.a - self.center)  # type: ignore[operator]
            return math.copysign(math.tau * r * r, self.sweep)
        area = cross(self.a, self.b)
        if self.center is not None:
            area += abs(self.a - self.center) ** 2 * (self.sweep - math.sin(self.sweep))
        return area

    def primitive(self) -> dict[str, Any]:
        if self.is_full_circle and self.center is not None:
            return {
                "kind": "circle",
                "cx": self.center.real / 1000,
                "cy": self.center.imag / 1000,
                "radius": abs(self.a - self.center) / 1000,
            }
        d: dict[str, Any] = {
            "kind": "line",
            "x1": self.a.real / 1000,
            "y1": self.a.imag / 1000,
            "x2": self.b.real / 1000,
            "y2": self.b.imag / 1000,
        }
        if self.center is not None:
            d.update(
                kind="arc",
                cx=self.center.real / 1000,
                cy=self.center.imag / 1000,
                dir=1 if self.sweep > 0 else -1,
            )
        return d


@dataclass(frozen=True)
class AtomicCell:
    outer: list[Edge]
    holes: list[list[Edge]]
    area_mm2: float


def _norm_angle(ang: float) -> float:
    return ang % math.tau


def _angle_in_ccw_arc(ang: float, start: float, sweep: float) -> bool:
    if sweep >= math.tau - 1e-9:
        return True
    d = (ang - start) % math.tau
    return d <= sweep + 1e-7 or d >= math.tau - 1e-7


def _point_to_edge_distance(z: complex, e: Edge) -> float:
    if e.center is None:
        ab = e.b - e.a
        len2 = ab.real * ab.real + ab.imag * ab.imag
        if len2 < 1e-24:
            return abs(z - e.a)
        t = ((z.real - e.a.real) * ab.real + (z.imag - e.a.imag) * ab.imag) / len2
        t = min(1.0, max(0.0, t))
        return abs(z - (e.a + ab * t))
    r = abs(e.a - e.center)
    dist = abs(z - e.center)
    if e.is_full_circle:
        return abs(dist - r)
    if dist > 1e-12:
        start = cmath.phase(e.a - e.center) if e.sweep >= 0 else cmath.phase(e.b - e.center)
        if _angle_in_ccw_arc(cmath.phase(z - e.center), start, abs(e.sweep)):
            return abs(dist - r)
    return min(abs(z - e.a), abs(z - e.b))


def _point_to_loop_distance(z: complex, loop: list[Edge]) -> float:
    return min(_point_to_edge_distance(z, e) for e in loop)


def _horizontal_hits(e: Edge, y0: float) -> list[float]:
    if e.center is None:
        y1, y2 = e.a.imag, e.b.imag
        if (y1 <= y0 < y2) or (y2 <= y0 < y1):
            t = (y0 - y1) / (y2 - y1)
            return [e.a.real + t * (e.b.real - e.a.real)]
        return []
    dy = y0 - e.center.imag
    r = abs(e.a - e.center)
    if abs(dy) >= r:
        return []
    dx = math.sqrt(max(0.0, r * r - dy * dy))
    if e.is_full_circle:
        return [e.center.real - dx, e.center.real + dx]
    s = _norm_angle(cmath.phase(e.a - e.center) if e.sweep >= 0 else cmath.phase(e.b - e.center))
    sw = abs(e.sweep)
    hits: list[float] = []
    for x in (e.center.real - dx, e.center.real + dx):
        ang = _norm_angle(math.atan2(dy, x - e.center.real))
        if not _angle_in_ccw_arc(ang, s, sw):
            continue
        d_start = (ang - s) % math.tau
        d_end = (s + sw - ang) % math.tau
        if d_start < 1e-7 and math.cos(ang) <= 0.0:
            continue
        if d_end < 1e-7 and -math.cos(ang) <= 0.0:
            continue
        hits.append(x)
    return hits


def _point_in_loop(z: complex, loop: list[Edge]) -> bool:
    if len(loop) == 1 and loop[0].is_full_circle and loop[0].center is not None:
        r = abs(loop[0].a - loop[0].center)
        return abs(z - loop[0].center) < r
    crossings = 0
    for e in loop:
        for x in _horizontal_hits(e, z.imag):
            if x > z.real:
                crossings += 1
    return (crossings % 2) == 1


def _intersections(e: Edge, f: Edge):
    if e.center is not None and f.center is None:
        e, f = f, e
    if f.center is None:
        u, v = e.b - e.a, f.b - f.a
        if abs(cross(u, v)) > 1e-12:
            yield e.a + u * cross(f.a - e.a, v) / cross(u, v)
        else:
            yield from (e.a, e.b, f.a, f.b)
        return
    c = f.center
    radius = abs(f.a - c)
    if e.center is None:
        u = (e.b - e.a) / abs(e.b - e.a)
        foot = e.a + u * ((c - e.a) / u).real
    else:
        dist = abs(e.center - c)
        if dist < EPS:
            yield from (e.a, e.b, f.a, f.b)
            return
        u = 1j * (e.center - c) / dist
        foot = c - 1j * u * (dist**2 + radius**2 - abs(e.a - e.center) ** 2) / (2 * dist)
    h2 = radius**2 - abs(foot - c) ** 2
    if h2 > EPS**2:
        yield foot + u * math.sqrt(h2)
        yield foot - u * math.sqrt(h2)
    elif h2 >= -(EPS**2):
        yield foot


def _on(e: Edge, z: complex) -> bool:
    if e.center is None:
        t = (z - e.a) / (e.b - e.a)
        return abs(z - e.a - (e.b - e.a) * min(1, max(0, t.real))) < EPS
    if abs(abs(z - e.center) - abs(e.a - e.center)) > EPS:
        return False
    if e.is_full_circle:
        return True
    return (
        min(abs(z - e.a), abs(z - e.b)) < EPS
        or cmath.phase((z - e.center) / (e.a - e.center)) % math.tau <= e.sweep
    )


def _edge(p: dict[str, Any]) -> Edge:
    if p["kind"] == "circle":
        c = complex(p.get("cx", 0), p.get("cy", 0)) * 1000
        a = c + (p["diameter"] * 500 if p.get("diameter") is not None else p["radius"] * 1000)
        return Edge(a, a, c, math.tau)
    if p["kind"] not in ("line", "arc", "arc_3point"):
        raise ValueError("only line, arc and circle arrangements are supported")
    a, b = complex(p["x1"], p["y1"]) * 1000, complex(p["x2"], p["y2"]) * 1000
    if abs(a - b) < EPS:
        raise ValueError("degenerate boundary")
    if p["kind"] == "line":
        return Edge(a, b)
    if p["kind"] == "arc_3point":
        m = complex(p["xm"], p["ym"]) * 1000
        ax, ay, mx, my, bx, by = a.real, a.imag, m.real, m.imag, b.real, b.imag
        d = 2.0 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my))
        if abs(d) <= 1e-12:
            raise ValueError("invalid arc")
        a2, m2, b2 = ax * ax + ay * ay, mx * mx + my * my, bx * bx + by * by
        ux = (a2 * (my - by) + m2 * (by - ay) + b2 * (ay - my)) / d
        uy = (a2 * (bx - mx) + m2 * (ax - bx) + b2 * (mx - ax)) / d
        c = complex(ux, uy)
        if abs(a - c) < EPS:
            raise ValueError("invalid arc")
        ccw_m = cmath.phase((m - c) / (a - c)) % math.tau
        ccw_b = cmath.phase((b - c) / (a - c)) % math.tau
        if not (0.0 < ccw_m < ccw_b):
            a, b = b, a
        return Edge(a, b, c, cmath.phase((b - c) / (a - c)) % math.tau)
    c = complex(p["cx"], p["cy"]) * 1000
    if p["dir"] < 0:
        a, b = b, a
    if abs(a - c) < EPS or abs(abs(a - c) - abs(b - c)) > EPS:
        raise ValueError("invalid arc")
    return Edge(a, b, c, cmath.phase((b - c) / (a - c)) % math.tau)


def _split_with_flags(profile: list[dict[str, Any]]) -> tuple[list[Edge], bool]:
    if len(profile) > 96:
        raise ValueError("region complexity limit exceeded")
    expanded: list[dict[str, Any]] = []
    for p in profile:
        if p.get("construction"):
            continue
        if p.get("kind") == "rectangle":
            cx = float(p.get("cx", 0.0))
            cy = float(p.get("cy", 0.0))
            hw = float(p["width"]) * 0.5
            hh = float(p["height"]) * 0.5
            x0, y0, x1, y1 = cx - hw, cy - hh, cx + hw, cy + hh
            expanded.extend(
                [
                    {"kind": "line", "x1": x0, "y1": y0, "x2": x1, "y2": y0},
                    {"kind": "line", "x1": x1, "y1": y0, "x2": x1, "y2": y1},
                    {"kind": "line", "x1": x1, "y1": y1, "x2": x0, "y2": y1},
                    {"kind": "line", "x1": x0, "y1": y1, "x2": x0, "y2": y0},
                ]
            )
        else:
            expanded.append(p)
    curves = [_edge(p) for p in expanded]
    vertices: list[complex] = []

    def vertex(z: complex) -> complex:
        for v in vertices:
            if abs(v - z) < EPS:
                return v
        if len(vertices) > 512:
            raise ValueError("region vertex limit exceeded")
        vertices.append(z)
        return z

    cuts = [set() if e.is_full_circle else {vertex(e.a), vertex(e.b)} for e in curves]
    had_interior_split = False
    for (i, e), (j, f) in combinations(enumerate(curves), 2):
        endpoints = [pt for crv in (e, f) if not crv.is_full_circle for pt in (crv.a, crv.b)]
        for z in endpoints + list(_intersections(e, f)):
            if _on(e, z) and _on(f, z):
                pt = vertex(z)
                if pt not in cuts[i]:
                    if not e.is_full_circle and min(abs(pt - e.a), abs(pt - e.b)) > EPS:
                        had_interior_split = True
                    cuts[i].add(pt)
                if pt not in cuts[j]:
                    if not f.is_full_circle and min(abs(pt - f.a), abs(pt - f.b)) > EPS:
                        had_interior_split = True
                    cuts[j].add(pt)
    out: list[Edge] = []
    for e, pts in zip(curves, cuts):
        if e.is_full_circle and len(pts) < 2:
            c = e.center
            assert c is not None
            canon_a = c + abs(e.a - c)
            out.append(Edge(canon_a, canon_a, c, math.tau))
            continue
        if len(pts) < 2:
            raise ValueError("open or degenerate curve in sketch")
        if e.center is None:
            ordered = sorted(pts, key=lambda z: abs(z - e.a))
        else:
            c = e.center
            start = vertex(e.a) if not e.is_full_circle else next(iter(pts))
            ordered = sorted(pts, key=lambda z: cmath.phase((z - c) / (start - c)) % math.tau)
            if e.is_full_circle:
                ordered.append(start)
        for a, b in zip(ordered, ordered[1:]):
            ang = 0.0 if e.center is None else cmath.phase((b - c) / (a - c)) % math.tau
            out.append(Edge(a, b, e.center, ang))
    return out, had_interior_split


def _split(profile: list[dict[str, Any]]):
    edges, _ = _split_with_flags(profile)
    yield from edges


def _analyze_components(
    profile: list[dict[str, Any]],
) -> tuple[list[AtomicCell], list[list[Edge]], bool]:
    split_edges, had_split = _split_with_flags(profile)
    if not split_edges:
        raise ValueError("no region boundaries")

    isolated_circles: list[Edge] = []
    graph_edges: list[Edge] = []
    for e in split_edges:
        if e.is_full_circle:
            isolated_circles.append(e)
        else:
            graph_edges.append(e)

    fans: dict[complex, list[Edge]] = defaultdict(list)
    for edge in graph_edges:
        for e in (edge, edge.reverse()):
            if e not in fans[e.a]:
                fans[e.a].append(e)

    has_branch = any(len(row) > 2 for row in fans.values())

    # Partition non-circle edges into connected components
    comp_envelopes: list[tuple[int, list[Edge], float]] = []
    elementary_faces: list[tuple[int, list[Edge], float]] = []

    visited_verts: set[complex] = set()
    comp_idx = 0
    for start_v in list(fans.keys()):
        if start_v in visited_verts:
            continue
        comp_verts: set[complex] = set()
        stack = [start_v]
        while stack:
            pt = stack.pop()
            if pt not in comp_verts:
                comp_verts.add(pt)
                stack.extend(e.b for e in fans[pt])
        visited_verts.update(comp_verts)

        for v in comp_verts:
            row = fans[v]
            row_angles = [cmath.phase(e.tangent) for e in row]

            def order(e: Edge, _angles=row_angles) -> tuple[float, float]:
                angle = cmath.phase(e.tangent)
                for other in _angles:
                    if abs(cmath.phase(cmath.exp(1j * (angle - other)))) < 1e-6:
                        angle = other
                        break
                return angle, e.sweep / e.length

            row.sort(key=order)
            if len(row) < 2 or len(set(map(order, row))) != len(row):
                raise ValueError("open or tangent region junction")

        used: set[Edge] = set()
        outer_env: list[Edge] | None = None
        outer_area = 0.0
        for v in comp_verts:
            for e in fans[v]:
                if e in used:
                    continue
                loop: list[Edge] = []
                while e not in used:
                    used.add(e)
                    loop.append(e)
                    out = fans[e.b]
                    e = out[out.index(e.reverse()) - 1]
                area2 = sum(h.twice_area for h in loop)
                if area2 > EPS**2:
                    elementary_faces.append((comp_idx, loop, 0.5 * area2))
                elif area2 < -(EPS**2):
                    # Unbounded exterior face reversed gives CCW outer envelope
                    rev_env = [h.reverse() for h in reversed(loop)]
                    if -0.5 * area2 > outer_area:
                        outer_area = -0.5 * area2
                        outer_env = rev_env
        if outer_env is not None:
            comp_envelopes.append((comp_idx, outer_env, outer_area))
        comp_idx += 1

    # Each isolated full circle is its own component with 1 bounded face and envelope
    for c_edge in isolated_circles:
        ccw_edge = c_edge if c_edge.sweep > 0 else c_edge.reverse()
        area_mm2 = 0.5 * abs(ccw_edge.twice_area)
        elementary_faces.append((comp_idx, [ccw_edge], area_mm2))
        comp_envelopes.append((comp_idx, [ccw_edge], area_mm2))
        comp_idx += 1

    # Nesting: attach each component's outer envelope as a direct hole of its smallest enclosing face
    holes_by_face: dict[int, list[list[Edge]]] = defaultdict(list)
    for c_id, env, env_area in comp_envelopes:
        probe = env[0].mid
        best_face = -1
        best_area = math.inf
        for f_idx, (f_cid, f_loop, f_area) in enumerate(elementary_faces):
            if f_cid == c_id or f_area <= env_area + EPS:
                continue
            if _point_in_loop(probe, f_loop) and f_area < best_area:
                best_area = f_area
                best_face = f_idx
        if best_face >= 0:
            holes_by_face[best_face].append(env)

    cells: list[AtomicCell] = []
    for f_idx, (_f_cid, f_loop, f_area) in enumerate(elementary_faces):
        direct_holes = holes_by_face.get(f_idx, [])
        net_area = f_area - sum(0.5 * abs(sum(e.twice_area for e in h)) for h in direct_holes)
        cells.append(AtomicCell(outer=f_loop, holes=direct_holes, area_mm2=max(0.0, net_area)))

    has_overlap = had_split or has_branch
    return cells, [f for _, f, _ in elementary_faces], has_overlap


def _faces(profile: list[dict[str, Any]]):
    _cells, faces, _ = _analyze_components(profile)
    yield from faces


def profile_has_overlapping_regions(profile: list[dict[str, Any]]) -> bool:
    """Return True when a sketch contains intersecting/branching multi-region contours."""
    try:
        _cells, _faces_list, has_overlap = _analyze_components(profile)
    except ValueError:
        return False
    return has_overlap


def _is_interior_anchor(anchor: Any) -> bool:
    if not isinstance(anchor, dict):
        return False
    if any(k in anchor for k in ("interior_point", "interior_point_3d", "point_2d", "point_3d")):
        return True
    if "center" in anchor and "edge_count" in anchor and "perimeter" in anchor:
        return False
    return any(k in anchor for k in ("point_2d", "point_3d", "near"))


def _validate_anchor_frame(anchor_frame: Any, frame: tuple[list[float], list[float], list[float]]):
    if anchor_frame is None:
        return
    if not isinstance(anchor_frame, dict):
        raise ValueError("region anchor sketch_frame must be an object")
    orig, u, v = frame
    ao = anchor_frame.get("origin")
    ax = anchor_frame.get("xdir")
    ay = anchor_frame.get("ydir")
    if not (is_vec3(ao) and is_vec3(ax) and is_vec3(ay)):
        raise ValueError("region anchor sketch_frame requires origin, xdir, ydir vec3")
    ao_mm = pt3_m_to_mm(ao)
    if math.dist(ao_mm, orig) > PLANE_EPS:
        raise ValueError("region anchor sketch_frame origin mismatch")
    if vec_dot(ax, u) < 1.0 - 1e-4 or vec_dot(ay, v) < 1.0 - 1e-4:
        raise ValueError("region anchor sketch_frame orientation mismatch")


def _resolve_anchor_point_2d_mm(
    anchor: dict[str, Any], frame: tuple[list[float], list[float], list[float]]
) -> complex:
    origin, u, v = frame
    normal = vec_cross(u, v)
    _validate_anchor_frame(anchor.get("sketch_frame"), frame)
    if anchor.get("unit", "m") != "m" or anchor.get("units", "m") != "m":
        raise ValueError("region coordinates must be in meters")
    anchor = dict(anchor)
    for alias, key in (("interior_point", "point_2d"), ("interior_point_3d", "point_3d")):
        if alias in anchor:
            if key in anchor and anchor[key] != anchor[alias]:
                raise ValueError("conflicting region interior points")
            anchor[key] = anchor[alias]

    pt_from_2d: complex | None = None
    if "point_2d" in anchor and anchor["point_2d"] is not None:
        p2 = anchor["point_2d"]
        if (
            not isinstance(p2, list)
            or len(p2) != 2
            or not is_finite_number(p2[0])
            or not is_finite_number(p2[1])
        ):
            raise ValueError("region anchor point_2d must be [u, v] in meters")
        pt_from_2d = complex(float(p2[0]) * 1000.0, float(p2[1]) * 1000.0)

    pt_from_3d: complex | None = None
    p3_raw = anchor.get("point_3d") if anchor.get("point_3d") is not None else anchor.get("near")
    if p3_raw is not None:
        if not is_vec3(p3_raw):
            raise ValueError("region anchor point_3d/near must be 3 finite numbers in meters")
        delta = [a - b for a, b in zip(pt3_m_to_mm(p3_raw), origin)]
        if abs(vec_dot(delta, normal)) > PLANE_EPS:
            raise ValueError("off-plane region anchor")
        pt_from_3d = complex(vec_dot(delta, u), vec_dot(delta, v))

    if pt_from_2d is None and pt_from_3d is None:
        raise ValueError("region anchor requires point_2d or point_3d/near")
    if pt_from_2d is not None and pt_from_3d is not None:
        if abs(pt_from_2d - pt_from_3d) > PLANE_EPS:
            raise ValueError("region anchor point_2d and point_3d disagree")
    return pt_from_2d if pt_from_2d is not None else pt_from_3d  # type: ignore[return-value]


def _cell_contains_strictly(z: complex, cell: AtomicCell) -> bool:
    if not _point_in_loop(z, cell.outer):
        return False
    return all(not _point_in_loop(z, hole) for hole in cell.holes)


def _cell_min_boundary_distance(z: complex, cell: AtomicCell) -> float:
    d = _point_to_loop_distance(z, cell.outer)
    for h in cell.holes:
        d = min(d, _point_to_loop_distance(z, h))
    return d


def _canonical_primitive_key(prim: dict[str, Any]) -> tuple[Any, ...]:
    kind = prim.get("kind", "")
    if kind == "circle":
        return (
            kind,
            round(float(prim["cx"]), 6),
            round(float(prim["cy"]), 6),
            round(float(prim["radius"]), 6),
        )
    if kind == "line":
        return (
            kind,
            round(float(prim["x1"]), 6),
            round(float(prim["y1"]), 6),
            round(float(prim["x2"]), 6),
            round(float(prim["y2"]), 6),
        )
    return (
        kind,
        round(float(prim["cx"]), 6),
        round(float(prim["cy"]), 6),
        round(float(prim["x1"]), 6),
        round(float(prim["y1"]), 6),
        round(float(prim["x2"]), 6),
        round(float(prim["y2"]), 6),
        int(prim.get("dir", 1)),
    )


def _add_or_cancel_edge(boundary: set[Edge], edge: Edge) -> None:
    rev = edge.reverse()
    if rev in boundary:
        boundary.remove(rev)
    else:
        boundary.add(edge)


def select_regions(
    profile: list[dict[str, Any]], anchors: list[dict[str, Any]], frame: Any
) -> list[dict[str, Any]]:
    """Select bounded regions by interior-point anchors or legacy SW boundary-midpoint anchors."""
    if not isinstance(anchors, list) or not anchors:
        raise ValueError("region_anchors must be a non-empty list")
    origin, u, v = frame
    cells, faces, _has_overlap = _analyze_components(profile)

    use_interior = any(_is_interior_anchor(a) for a in anchors)
    taken: set[int] = set()
    excluded_ids: set[int] = set()
    boundary: set[Edge] = set()

    if use_interior:
        if not all(_is_interior_anchor(a) for a in anchors):
            raise ValueError("cannot mix interior-point and legacy region anchors")
        for anchor in anchors:
            z = _resolve_anchor_point_2d_mm(anchor, frame)
            min_d = min(_cell_min_boundary_distance(z, c) for c in cells)
            if min_d <= BOUNDARY_EPS:
                raise ValueError("region anchor point lies on or too close to sketch boundary")
            clearance = anchor.get("min_clearance", 0)
            if (
                not is_finite_number(clearance)
                or clearance < 0
                or min_d + BOUNDARY_EPS < clearance * 1000
            ):
                raise ValueError("invalid or insufficient region clearance")
            if "excluded_points" in anchor and anchor["excluded_points"] is not None:
                ep_list = anchor["excluded_points"]
                if not isinstance(ep_list, list):
                    raise ValueError("excluded_points must be an array")
                for ep in ep_list:
                    if (
                        not isinstance(ep, list)
                        or len(ep) != 2
                        or not is_finite_number(ep[0])
                        or not is_finite_number(ep[1])
                    ):
                        raise ValueError("excluded_points entries must be 2D [u, v] in meters")
                    ez = complex(float(ep[0]) * 1000.0, float(ep[1]) * 1000.0)
                    emin_d = min(_cell_min_boundary_distance(ez, c) for c in cells)
                    if emin_d <= BOUNDARY_EPS:
                        raise ValueError("excluded region point lies on sketch boundary")
                    ehits = [i for i, c in enumerate(cells) if _cell_contains_strictly(ez, c)]
                    if len(ehits) != 1:
                        raise ValueError("excluded region point matched zero or multiple regions")
                    excluded_ids.add(ehits[0])
            if "excluded_regions" in anchor and not isinstance(anchor["excluded_regions"], list):
                raise ValueError("excluded_regions must be an array")
            hits = [i for i, c in enumerate(cells) if _cell_contains_strictly(z, c)]
            if len(hits) != 1:
                raise ValueError("region anchor matched zero or multiple regions")
            cid = hits[0]
            if cid in taken:
                raise ValueError("repeated region anchor")
            taken.add(cid)
            exp_area = anchor.get("expected_area_m2")
            if exp_area is not None:
                if not is_positive_number(exp_area):
                    raise ValueError("expected_area_m2 must be > 0")
                actual_area_m2 = cells[cid].area_mm2 * 1e-6
                abs_err = abs(actual_area_m2 - float(exp_area))
                rel_err = abs_err / max(float(exp_area), 1e-12)
                if rel_err > 1e-4 and abs_err > 1e-10:
                    raise ValueError(
                        f"region expected_area_m2 mismatch: analytic={actual_area_m2:.12g}, "
                        f"expected={float(exp_area):.12g} (rel_err={rel_err:.3e} > 1e-4)"
                    )

            excl_list = anchor.get("excluded_regions")
            if isinstance(excl_list, list):
                for ex in excl_list:
                    if not isinstance(ex, dict):
                        raise ValueError("excluded_regions entries must be objects")
                    ez = _resolve_anchor_point_2d_mm(ex, frame)
                    emin_d = min(_cell_min_boundary_distance(ez, c) for c in cells)
                    if emin_d <= BOUNDARY_EPS:
                        raise ValueError("excluded region point lies on sketch boundary")
                    ehits = [i for i, c in enumerate(cells) if _cell_contains_strictly(ez, c)]
                    if len(ehits) != 1:
                        raise ValueError("excluded region point matched zero or multiple regions")
                    excluded_ids.add(ehits[0])

        if taken & excluded_ids:
            raise ValueError("excluded region conflicts with selected region")

        for cid in sorted(taken):
            cell = cells[cid]
            for e in cell.outer:
                _add_or_cancel_edge(boundary, e)
            for hole in cell.holes:
                for e in reversed(hole):
                    _add_or_cancel_edge(boundary, e.reverse())
    else:
        for anchor in anchors:
            if (
                not isinstance(anchor, dict)
                or not is_vec3(anchor.get("center"))
                or not is_positive_number(anchor.get("perimeter"))
            ):
                raise ValueError("incomplete region anchor")
            delta = [a - b for a, b in zip(pt3_m_to_mm(anchor["center"]), origin)]
            if abs(vec_dot(delta, vec_cross(u, v))) > 0.001:
                raise ValueError("off-plane region")
            z = complex(vec_dot(delta, u), vec_dot(delta, v))
            hits = []
            for i, loop in enumerate(faces):
                if len(loop) != anchor.get("edge_count"):
                    continue
                length = sum(e.length for e in loop)
                centroid = sum(e.mid * e.length for e in loop) / length
                if (
                    abs(length - anchor["perimeter"] * 1000) <= 0.00051 * (1 + len(loop))
                    and abs(centroid - z) <= 0.005
                ):
                    hits.append(i)
            if len(hits) != 1 or hits[0] in taken:
                raise ValueError("missing, ambiguous or repeated region")
            taken.add(hits[0])
            for e in faces[hits[0]]:
                _add_or_cancel_edge(boundary, e)

    if not boundary:
        raise ValueError("non-manifold selection")
    out_deg: dict[complex, int] = defaultdict(int)
    in_deg: dict[complex, int] = defaultdict(int)
    for e in boundary:
        out_deg[e.a] += 1
        in_deg[e.b] += 1
    if any(out_deg[v] != 1 or in_deg[v] != 1 for v in set(out_deg) | set(in_deg)):
        raise ValueError("non-manifold selection")

    primitives = [e.primitive() for e in boundary]
    primitives.sort(key=_canonical_primitive_key)
    return primitives


def _reopened_cells(section):
    if "selected_points_mm" in section:
        cells, _, _ = _analyze_components(section["profile_m"])
        selected = set()
        for xy in section["selected_points_mm"]:
            if len(xy) != 2 or not all(is_finite_number(x) for x in xy):
                raise ValueError("Invalid reopened region probe")
            point = complex(*xy)
            hits = [i for i, c in enumerate(cells) if _cell_contains_strictly(point, c)]
            if len(hits) != 1 or hits[0] in selected:
                raise ValueError("Ambiguous reopened region probe")
            if _cell_min_boundary_distance(point, cells[hits[0]]) <= BOUNDARY_EPS:
                raise ValueError("Reopened probe on boundary")
            selected.add(hits[0])
        return cells, selected
    rows = section["regions"]
    if not rows or any(type(r["selected"]) is not bool for r in rows):
        raise ValueError("Missing selection state")
    cells = []
    for row in rows:
        group, _, _ = _analyze_components(row["profile_m"])
        if len(group) != 1:
            raise ValueError("Ambiguous reopened profile")
        cells.append(group[0])
    return cells, {i for i, row in enumerate(rows) if row["selected"]}


def measure_reopened_regions(entry, check, inspection):
    """Use only independent reopened section cells in sketch-local mm.

    Each target region supplies its own closed profile and selection state.
    Area tolerance must come from the approved check, never the measurement.
    """
    sections = inspection.get("reopened_sections")
    if not isinstance(sections, dict):
        return
    section = sections.get(check.get("target_node_id"))
    anchors = check.get("anchors")
    if not isinstance(section, dict) or not anchors or not section.get("entity_ref"):
        return
    if (
        not inspection.get("target_model_id")
        or not inspection.get("target_revision")
        or section.get("model_id") != inspection["target_model_id"]
        or section.get("revision") != inspection["target_revision"]
        or section.get("source") != "reopened_feature_section"
    ):
        return
    try:
        cells, selected = _reopened_cells(section)
        area = sum(cells[i].area_mm2 for i in selected)
        entry["measured"] = {
            "selected_region_count": len(selected),
            "selected_area_mm2": area,
            "entity_ref": section["entity_ref"],
            "source": section["source"],
            "revision": section["revision"],
            "probes": [],
        }
        expected = entry["expected"]
        hits = {True: set(), False: set()}
        for a in anchors:
            for point, want in [(a, True)] + [(x, False) for x in a.get("excluded_regions", [])]:
                z = _resolve_anchor_point_2d_mm(point, section["frame_mm"])
                matches = [i for i, cell in enumerate(cells) if _cell_contains_strictly(z, cell)]
                if (
                    len(matches) != 1
                    or _cell_min_boundary_distance(z, cells[matches[0]]) <= BOUNDARY_EPS
                ):
                    return
                idx = matches[0]
                entry["measured"]["probes"].append(
                    {"uv_mm": [z.real, z.imag], "selected": idx in selected}
                )
                if (idx in selected) != want:
                    entry.update(status="FAIL", reason="REGION_POSITION_MISMATCH")
                    return
                hits[want].add(idx)
        entry["measured"]["excluded_region_count"] = len(hits[False])
        if len(hits[False]) != expected["excluded_region_count"]:
            return
        if selected != hits[True] or len(selected) != expected["selected_region_count"]:
            entry.update(status="FAIL", reason="REGION_COUNT_MISMATCH")
            return
        if "selected_area_mm2" in expected:
            tol = check.get("area_tolerance_mm2")
            entry["delta"] = {"area_mm2": area - expected["selected_area_mm2"]}
            if not is_finite_number(tol) or tol < 0:
                entry["reason"] = "AREA_TOLERANCE_UNSET"
                return
            entry["area_tolerance_mm2"] = tol
            if abs(entry["delta"]["area_mm2"]) > tol:
                entry.update(status="FAIL", reason="REGION_AREA_MISMATCH")
                return
        entry.update(status="PASS", reason=None)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError):
        entry["reason"] = "INVALID_TARGET_SECTION"
