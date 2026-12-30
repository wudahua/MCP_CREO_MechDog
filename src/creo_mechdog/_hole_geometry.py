"""Strict parser for saved Creo flange inspections, in the original part frame."""

from __future__ import annotations

import math
from collections import defaultdict

from ._z_probe import finite

# Agreement of two representations of one analytic entity, not a design tolerance.
EPS = 1e-5


class EvidenceError(ValueError):
    """The available data cannot certify this profile."""


def require(test, code):
    if not test:
        raise EvidenceError(code)


def _id(value):
    return type(value) is int and value > 0


def _vec(value):
    require(
        isinstance(value, list) and len(value) == 3 and all(map(finite, value)), "INVALID_VECTOR"
    )
    return value


def _near(a, b):
    return finite(a) and finite(b) and abs(a - b) <= EPS


def _pages(pages, section, model_id, revision, digest):
    require(isinstance(pages, list) and pages, "MISSING_SECTION")
    items = {}
    total = pages[0]["total_count"]
    counts = pages[0]["inspection"]["counts"]
    require(_id(total) and _id(counts[section]) and total == counts[section], "INVALID_TOTAL")
    cursors = set()
    for page in sorted(pages, key=lambda p: p["offset"]):
        snapshot = page["snapshot"]
        require(
            page["model_id"] == model_id
            and type(page["revision"]) is int
            and page["revision"] == revision
            and page["part_sha256"] == digest
            and snapshot["source"] == "saved_verified"
            and snapshot.get("saved_at") == pages[0]["snapshot"].get("saved_at")
            and type(snapshot["revision"]) is int
            and snapshot["revision"] == revision
            and snapshot["mutation_pending"] is False
            and page["status"] == "ready"
            and page["model_type"] == "part"
            and page["pending_job"] is None,
            "SNAPSHOT_MISMATCH",
        )
        info = page["inspection"]
        units = info["length_unit"]
        require(
            info["units"] == "mm"
            and units["scale_to_mm_known"] is True
            and finite(units["scale_to_mm"])
            and units["scale_to_mm"] == 1
            and type(info["units_query_code"]) is int
            and info["units_query_code"] == 0
            and type(units["query_code"]) is int
            and units["query_code"] == 0,
            "UNVERIFIED_UNITS",
        )
        require(
            info["healthy"] is True
            and info["has_solid"] is True
            and info["inspection_source"] == "saved_reloaded"
            and info["surface_areas_state"] == "complete"
            and all(_id(info["counts"][key]) for key in ("bodies", "surfaces", "edges"))
            and counts["bodies"] == 1
            and info["counts"] == counts,
            "INVALID_SOLID",
        )
        rows = page["data"][section]
        require(
            page["section"] == section
            and page["detail"] == "full"
            and type(page["offset"]) is int
            and page["offset"] == len(items)
            and _id(page["total_count"])
            and page["total_count"] == total
            and isinstance(rows, list)
            and _id(page["returned_count"])
            and page["returned_count"] == len(rows)
            and _id(page["page_count"])
            and page["page_count"] == len(rows),
            "PAGE_GAP",
        )
        for row in rows:
            require(_id(row["id"]) and row["id"] not in items, "DUPLICATE_OR_INVALID_ID")
            items[row["id"]] = row
        done = len(items) == total
        cursor = page["next_cursor"]
        require(
            page["complete"] is done
            and (
                cursor is None
                if done
                else isinstance(cursor, str) and cursor and cursor not in cursors
            ),
            "INVALID_CURSOR",
        )
        cursors.add(cursor)
    require(len(items) == total, "INCOMPLETE_SECTION")
    return items, counts


def _components(faces, edges):
    # Removing horizontal caps leaves disjoint groups of neighbouring side walls.
    neighbors = {}
    for i, f in faces.items():
        require(_id(f["body_id"]) and finite(f["area_mm2"]) and f["area_mm2"] > 0, "INVALID_FACE")
        require(_id(f["type"]), "INVALID_SURFACE_TYPE")
        if f["type"] == 34:
            normal = _vec(f["normal"])
            _vec(f["origin"])
            require(_near(math.hypot(*normal), 1), "INVALID_NORMAL")
            if _near(abs(normal[2]), 1):
                require(math.hypot(*normal[:2]) <= EPS, "TILTED_PLANE")
                continue
            require(_near(normal[2], 0), "TILTED_PLANE")
        else:
            require(f["type"] == 36, "UNSUPPORTED_SURFACE")
        neighbors[i] = set()
    require(len({f["body_id"] for f in faces.values()}) == 1, "MIXED_BODIES")
    attached = defaultdict(set)
    for eid, e in edges.items():
        require(_id(e["type"]), "INVALID_EDGE_TYPE")
        a, b = e["adjacent_surfaces"]
        require(_id(a) and _id(b) and a != b and a in faces and b in faces, "BAD_ADJACENCY")
        require(a in neighbors or b in neighbors, "UNSUPPORTED_EDGE")
        attached[a].add(eid)
        attached[b].add(eid)
        if a in neighbors and b in neighbors:
            neighbors[a].add(b)
            neighbors[b].add(a)
    remaining = set(neighbors)
    for seed in sorted(neighbors):
        if seed not in remaining:
            continue
        todo = [seed]
        group = set()
        while todo:
            i = todo.pop()
            if i in remaining:
                remaining.remove(i)
                group.add(i)
                todo.extend(neighbors[i])
        edge_ids = set().union(*(attached[i] for i in group))
        yield sorted(group), [edges[i] for i in sorted(edge_ids)]


def _rims(ids, edges, faces, levels):
    rims = [{}, {}]
    caps = [set(), set()]
    seams = {}
    for e in edges:
        a, b = map(_vec, e["endpoints_mm"])
        mid = _vec(e["midpoint_mm"])
        if e["type_name"] == "line":
            require(
                e["type"] == 2
                and math.dist(mid, [(x + y) / 2 for x, y in zip(a, b)]) <= EPS
                and _near(e["length_mm"], math.dist(a, b)),
                "LINE_CONFLICT",
            )
        adjacent = set(e["adjacent_surfaces"])
        wall = adjacent.intersection(ids)
        if len(wall) == 2:
            lo, hi = sorted((a, b), key=lambda p: p[2])
            require(
                e["type_name"] == "line"
                and _near(lo[2], levels[0])
                and _near(hi[2], levels[1])
                and math.dist(lo[:2], hi[:2]) <= EPS
                and _near(e["length_mm"], levels[1] - levels[0]),
                "INVALID_SEAM",
            )
            key = _key(lo)
            require(key not in seams, "DUPLICATE_SEAM")
            seams[key] = wall
            continue
        (side,) = wall
        (cap,) = adjacent - wall
        z = faces[cap]["origin"][2]
        require(any(_near(z, level) for level in levels), "PARTIAL_WALL")
        idx = 0 if _near(z, levels[0]) else 1
        caps[idx].add(cap)
        require(
            side not in rims[idx] and _near(a[2], z) and _near(b[2], z) and _near(mid[2], z),
            "INVALID_RIM",
        )
        rims[idx][side] = e
    require(
        len(seams) == len(ids)
        and all(sorted(r) == ids for r in rims)
        and all(len(c) == 1 for c in caps),
        "INCOMPLETE_WALL",
    )
    for side in ids:
        require(
            math.dist(rims[0][side]["midpoint_mm"][:2], rims[1][side]["midpoint_mm"][:2]) <= EPS,
            "WALL_MISMATCH",
        )
    for rim in rims:
        vertices = defaultdict(set)
        for side, e in rim.items():
            for pt in e["endpoints_mm"]:
                vertices[_key(pt)].add(side)
        require(vertices == seams, "OPEN_RIM")
    return rims, sorted(seams)


def _key(p):
    return tuple(round(v, 6) for v in p[:2])


def _circle(walls, rims, center, radius, levels):
    height = levels[1] - levels[0]
    require(len(walls) == 2 and finite(radius) and radius > EPS, "UNSUPPORTED_CYLINDER")
    for f in walls:
        a, b = sorted(map(_vec, (f["axis_start_mm"], f["axis_end_mm"])), key=lambda p: p[2])
        axis = _vec(f["axis"])
        require(
            _near(abs(axis[2]), 1)
            and math.hypot(*axis[:2]) <= EPS
            and math.dist(a, [*center, levels[0]]) <= EPS
            and math.dist(b, [*center, levels[1]]) <= EPS
            and _near(f["axis_span_mm"], height)
            and _near(f["radius_mm"], radius)
            and _near(f["area_mm2"], math.pi * radius * height),
            "CYLINDER_CONFLICT",
        )
    for z, rim in zip(levels, rims, strict=True):
        origin = [*center, z]
        for e in rim.values():
            p, q = e["endpoints_mm"]
            m = e["midpoint_mm"]
            require(
                e["type_name"] == "arc"
                and e["type"] == 3
                and finite(e["arc"]["start_angle"])
                and finite(e["arc"]["end_angle"])
                and _near(abs(e["arc"]["end_angle"] - e["arc"]["start_angle"]), math.pi)
                and _near(e["curve_radius_mm"], radius)
                and _near(e["arc"]["radius"], radius)
                and math.dist(_vec(e["arc"]["origin"]), origin) <= EPS
                and _near(e["length_mm"], math.pi * radius)
                and all(_near(math.dist(t, origin), radius) for t in (p, q, m))
                and _near(math.dist(p, q), 2 * radius)
                and all(_near(math.dist(t, m), math.sqrt(2) * radius) for t in (p, q)),
                "ARC_CONFLICT",
            )
        left, right = rim.values()
        require(
            _near(math.dist(left["midpoint_mm"], right["midpoint_mm"]), 2 * radius),
            "OVERLAPPING_ARCS",
        )
    return dict(kind="circle", xy_mm=center, diameter_mm=2 * radius)


def _square(walls, rims, vertices, height):
    require(len(vertices) == 4, "UNSUPPORTED_POLYGON")
    (x, y), (u, v), (s, t), (a, b) = vertices
    side = a - x
    require(
        side > EPS
        and _near(side, b - y)
        and _near(x, u)
        and _near(y, t)
        and _near(s, a)
        and _near(v, b),
        "NOT_AXIS_ALIGNED_SQUARE",
    )
    for f in walls:
        edges = [r[f["id"]] for r in rims]
        require(
            _near(f["area_mm2"], side * height)
            and all(e["type_name"] == "line" and _near(e["length_mm"], side) for e in edges),
            "SQUARE_WALL_CONFLICT",
        )
        for e in edges:
            p, q = e["endpoints_mm"]
            require(
                _near(math.dist(p, q), side)
                and all(
                    _near(sum((pt[j] - f["origin"][j]) * f["normal"][j] for j in (0, 1)), 0)
                    for pt in (p, q)
                ),
                "SQUARE_EDGE_CONFLICT",
            )
    return dict(kind="square", xy_mm=[(x + a) / 2, (y + b) / 2], side_mm=side)


def openings(surface_pages, edge_pages, model_id, revision, digest, origin, band, levels):
    """Extract only wall groups centered in the caller's inspection annulus."""
    faces, counts = _pages(surface_pages, "surfaces", model_id, revision, digest)
    edges, other = _pages(edge_pages, "edges", model_id, revision, digest)
    require(counts == other, "COUNT_CONFLICT")
    require(
        surface_pages[0]["snapshot"].get("saved_at") == edge_pages[0]["snapshot"].get("saved_at"),
        "SNAPSHOT_MISMATCH",
    )
    result = []
    for ids, group in _components(faces, edges):
        walls = [faces[i] for i in ids]
        types = {w["type"] for w in walls}
        if types == {36}:
            centers = [_vec(w[key])[:2] for w in walls for key in ("axis_start_mm", "axis_end_mm")]
            center = centers[0]
            require(all(math.dist(c, center) <= EPS for c in centers), "AXIS_CONFLICT")
            if not band[0] <= math.dist(center, origin) <= band[1]:
                continue
            rims, _ = _rims(ids, group, faces, levels)
            item = _circle(walls, rims, center, walls[0]["radius_mm"], levels)
        else:
            require(types == {34} and len(ids) == 4, "UNSUPPORTED_WALL")
            rims, vertices = _rims(ids, group, faces, levels)
            item = _square(walls, rims, vertices, levels[1] - levels[0])
            if not band[0] <= math.dist(item["xy_mm"], origin) <= band[1]:
                continue
        item.update(wall_ids=ids, rim_ids=[sorted(e["id"] for e in r.values()) for r in rims])
        result.append(item)
    return result, len(faces)
