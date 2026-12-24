"""Bounded analytic sketch arrangement for CrossCAD region anchors (local millimetres)."""

from __future__ import annotations

import cmath
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Any

from creo_mechdog.crosscad.units import is_positive_number, is_vec3, pt3_m_to_mm, vec_cross, vec_dot

EPS = 0.000003  # absorb sketch coordinate rounding only (nine SI decimals)


def cross(a: complex, b: complex) -> float:
    return (a.conjugate() * b).imag


@dataclass(frozen=True)
class Edge:
    a: complex
    b: complex
    center: complex | None = None
    sweep: float = 0

    def reverse(self):
        return Edge(self.b, self.a, self.center, -self.sweep)

    @property
    def tangent(self):
        return self.b - self.a if self.center is None else (self.a - self.center) * 1j * self.sweep

    @property
    def mid(self):
        if self.center is None:
            return (self.a + self.b) / 2
        return self.center + (self.a - self.center) * cmath.exp(0.5j * self.sweep)

    @property
    def length(self):
        return (
            abs(self.b - self.a)
            if self.center is None
            else abs(self.a - self.center) * abs(self.sweep)
        )

    @property
    def twice_area(self):
        area = cross(self.a, self.b)
        if self.center is not None:
            area += abs(self.a - self.center) ** 2 * (self.sweep - math.sin(self.sweep))
        return area

    def primitive(self):
        d = dict(
            kind="line",
            x1=self.a.real / 1000,
            y1=self.a.imag / 1000,
            x2=self.b.real / 1000,
            y2=self.b.imag / 1000,
        )
        if self.center is not None:
            d.update(
                kind="arc",
                cx=self.center.real / 1000,
                cy=self.center.imag / 1000,
                dir=1 if self.sweep > 0 else -1,
            )
        return d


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


def _on(e: Edge, z: complex):
    if e.center is None:
        t = (z - e.a) / (e.b - e.a)
        return abs(z - e.a - (e.b - e.a) * min(1, max(0, t.real))) < EPS
    if abs(abs(z - e.center) - abs(e.a - e.center)) > EPS:
        return False
    return (
        min(abs(z - e.a), abs(z - e.b)) < EPS
        or cmath.phase((z - e.center) / (e.a - e.center)) % math.tau <= e.sweep
    )


def _edge(p: dict) -> Edge:
    if p["kind"] == "circle":
        c = complex(p.get("cx", 0), p.get("cy", 0)) * 1000
        a = c + (p["diameter"] * 500 if p.get("diameter") is not None else p["radius"] * 1000)
        return Edge(a, a, c, math.tau)
    if p["kind"] not in ("line", "arc"):
        raise ValueError("only line, arc and circle arrangements are supported")
    a, b = complex(p["x1"], p["y1"]) * 1000, complex(p["x2"], p["y2"]) * 1000
    if abs(a - b) < EPS:
        raise ValueError("degenerate boundary")
    if p["kind"] == "line":
        return Edge(a, b)
    c = complex(p["cx"], p["cy"]) * 1000
    if p["dir"] < 0:
        a, b = b, a
    if abs(a - c) < EPS or abs(abs(a - c) - abs(b - c)) > EPS:
        raise ValueError("invalid arc")
    return Edge(a, b, c, cmath.phase((b - c) / (a - c)) % math.tau)


def _split(profile: list[dict]):
    if len(profile) > 96:
        raise ValueError("region complexity limit exceeded")
    curves = [_edge(p) for p in profile if not p.get("construction")]
    vertices = []

    def vertex(z):
        for v in vertices:
            if abs(v - z) < EPS:
                return v
        if len(vertices) > 512:
            raise ValueError("region vertex limit exceeded")
        vertices.append(z)
        return z

    cuts = [set() if e.a == e.b else {vertex(e.a), vertex(e.b)} for e in curves]
    for (i, e), (j, f) in combinations(enumerate(curves), 2):
        endpoints = [pt for crv in (e, f) if crv.a != crv.b for pt in (crv.a, crv.b)]
        for z in endpoints + list(_intersections(e, f)):
            if _on(e, z) and _on(f, z):
                pt = vertex(z)
                cuts[i].add(pt)
                cuts[j].add(pt)
    for e, pts in zip(curves, cuts):
        if len(pts) < 2:
            raise ValueError("isolated or tangent circle in mixed sketch")
        if e.center is None:
            ordered = sorted(pts, key=lambda z: abs(z - e.a))
        else:
            c = e.center
            start = vertex(e.a) if e.a != e.b else next(iter(pts))
            ordered = sorted(pts, key=lambda z: cmath.phase((z - c) / (start - c)) % math.tau)
            if e.a == e.b:
                ordered.append(start)
        for a, b in zip(ordered, ordered[1:]):
            ang = 0 if e.center is None else cmath.phase((b - c) / (a - c)) % math.tau
            yield Edge(a, b, e.center, ang)


def _faces(profile: list[dict]):
    fans = defaultdict(list)
    for edge in _split(profile):
        for e in (edge, edge.reverse()):
            if e not in fans[e.a]:
                fans[e.a].append(e)
    if not fans:
        raise ValueError("no region boundaries")
    seen = set()
    stack = [next(iter(fans))]
    while stack:
        pt = stack.pop()
        if pt not in seen:
            seen.add(pt)
            stack.extend(e.b for e in fans[pt])
    if len(seen) != len(fans):
        raise ValueError("disconnected boundaries may contain holes")
    for row in fans.values():
        # At a tangency use signed curvature to order outgoing arcs and lines.
        row_angles = [cmath.phase(e.tangent) for e in row]

        def order(e):
            angle = cmath.phase(e.tangent)
            for other in row_angles:
                if abs(cmath.phase(cmath.exp(1j * (angle - other)))) < 1e-6:
                    angle = other
                    break
            return angle, e.sweep / e.length

        row.sort(key=order)
        if len(row) < 2 or len(set(map(order, row))) != len(row):
            raise ValueError("open or tangent region junction")
    used = set()
    for row in fans.values():
        for e in row:
            if e in used:
                continue
            loop = []
            while e not in used:
                used.add(e)
                loop.append(e)
                out = fans[e.b]
                e = out[out.index(e.reverse()) - 1]
            if sum(h.twice_area for h in loop) > EPS**2:
                yield loop


def select_regions(profile: list[dict], anchors: list[dict], frame: Any) -> list[dict]:
    """Match each bounded face by its SW edge-count, perimeter and weighted midpoint."""
    origin, u, v = frame
    faces = list(_faces(profile))
    taken = set()
    boundary = set()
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
            if e.reverse() in boundary:
                boundary.remove(e.reverse())
            else:
                boundary.add(e)
    if not boundary or len({e.a for e in boundary}) != len(boundary):
        raise ValueError("non-manifold selection")
    return [e.primitive() for loop in faces for e in loop if e in boundary]
