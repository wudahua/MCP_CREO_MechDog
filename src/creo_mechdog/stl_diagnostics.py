"""Bounded, one-pass STL incidence diagnostics. No tolerance welding or repairs."""

from __future__ import annotations

import math
from array import array
from collections import defaultdict

# Independent budgets: a triangle soup may hit the vertex cap before the face cap.
MAX_DIAGNOSTIC_FACETS = 1_000_000
MAX_VERTICES = 750_000
MAX_EDGES = 1_600_000
MAX_BOUNDARY_GRAPH = 50_000
_VERTEX_BITS = 20
_FORWARD, _BACKWARD, _PAIRED, _CONFLICT, _MANY = range(1, 6)


def _boundary_graph(edges, count):
    if count > MAX_BOUNDARY_GRAPH:
        return dict(status="skipped_limit", max_edges=MAX_BOUNDARY_GRAPH)
    neighbors = defaultdict(list)
    for edge, record in edges.items():
        if record & 7 not in (_FORWARD, _BACKWARD):
            continue
        a, b = divmod(edge, 1 << _VERTEX_BITS)
        neighbors[a].append(b)
        neighbors[b].append(a)
    seen = set()
    loops = other = largest = 0
    for start in neighbors:
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        simple = True
        size = 0
        while stack:
            current = stack.pop()
            size += 1
            if len(neighbors[current]) != 2:
                simple = False
            for v in neighbors[current]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        if simple:
            loops += 1
            largest = max(largest, size)
        else:
            other += 1
    return dict(
        status="complete", simple_loops=loops, other_components=other, largest_loop_edges=largest
    )


class MeshDiagnostics:
    """Index exact vertices and store one packed first-owner/state per edge.

    Components connect via shared edges (including nonmanifold edges), never
    just a shared point. Exclude zero-area facets from all incidence counts.
    """

    def __init__(self):
        self._vertices = {}
        self._edges = {}
        self._parent = array("i")
        self._components = 0
        self._degenerate = 0
        self._projected = [0.0] * 3
        self._area = 0.0

    def _index(self, p):
        index = self._vertices.setdefault(p, len(self._vertices))
        if index >= MAX_VERTICES:
            raise ValueError("STL diagnostic vertex limit exceeded")
        return index

    def _root(self, i):
        parents = self._parent
        while parents[i] >= 0:
            if parents[parents[i]] >= 0:
                parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    def _join(self, a, b):
        a, b = self._root(a), self._root(b)
        if a == b:
            return
        # Negative root values hold component sizes.
        if self._parent[a] > self._parent[b]:
            a, b = b, a
        self._parent[a] += self._parent[b]
        self._parent[b] = a
        self._components -= 1

    def _add_edge(self, i, j, face):
        direction = _FORWARD
        if i > j:
            direction = _BACKWARD
            i, j = j, i
        key = (i << _VERTEX_BITS) | j
        record = self._edges.get(key)
        if record is None:
            if len(self._edges) >= MAX_EDGES:
                raise ValueError("STL diagnostic edge limit exceeded")
            self._edges[key] = (face << 3) | direction
            return
        self._join(record >> 3, face)
        old = record & 7
        if old in (_FORWARD, _BACKWARD):
            state = _CONFLICT if old == direction else _PAIRED
        else:
            state = _MANY
        self._edges[key] = (record & ~7) | state

    def add(self, face):
        if len(self._parent) + self._degenerate >= MAX_DIAGNOSTIC_FACETS:
            raise ValueError("STL diagnostic facet limit exceeded")
        p, q, r = face[3:6], face[6:9], face[9:12]
        if max(map(abs, face[3:])) > 1e100:
            raise ValueError("STL coordinates too large for area diagnostics")
        a, b, c = q[0] - p[0], q[1] - p[1], q[2] - p[2]
        x, y, z = r[0] - p[0], r[1] - p[1], r[2] - p[2]
        cross = (b * z - c * y, c * x - a * z, a * y - b * x)
        area = math.hypot(*cross) / 2
        if area == 0:
            self._degenerate += 1
            return
        self._area += area
        for axis, value in enumerate(cross):
            self._projected[axis] += abs(value) / 2
        i, j, k = self._index(p), self._index(q), self._index(r)
        owner = len(self._parent)
        self._parent.append(-1)
        self._components += 1
        self._add_edge(i, j, owner)
        self._add_edge(j, k, owner)
        self._add_edge(k, i, owner)

    def summary(self):
        counts = [0] * 6
        for record in self._edges.values():
            counts[record & 7] += 1
        boundary = counts[_FORWARD] + counts[_BACKWARD]
        return dict(
            indexed_faces=len(self._parent),
            excluded_zero_area_faces=self._degenerate,
            vertices=len(self._vertices),
            edges=len(self._edges),
            edge_connected_components=self._components,
            boundary_edges=boundary,
            nonmanifold_edges=counts[_MANY],
            inconsistent_edges=counts[_CONFLICT],
            boundary_graph=_boundary_graph(self._edges, boundary),
            surface_area_raw_squared=self._area,
            absolute_projected_area_raw_squared=self._projected,
            note="Exact vertices, zero-area faces excluded. Unsigned projection sums on YZ, XZ, XY count overlaps. No solid, intersection or feature validation.",
        )
