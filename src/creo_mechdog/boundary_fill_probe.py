"""FEAT-271 Task 3.1 offline nonplanar N-edge Fill topology, benchmarks and G0/G1/G2 judges.

Pure-Python/stdlib module (no bridge/server/config imports):
- ``analyze_boundary_fill_chain`` mirrors ``boundary_patch::analyze_closed_chain`` in
  ``native/surface_boundary_topology.h`` (same reason_code precedence and measurements).
- ``three_edge_nonplanar_benchmark`` / ``four_edge_nonplanar_benchmark`` /
  ``five_edge_nonplanar_benchmark`` build non-coplanar curved perimeter loops with
  surrounding outward surface walls and ordered ``curve_from_points`` boundary curves.
- ``judge_g0_position`` / ``judge_g1_normal`` / ``judge_g2_curvature`` judge separate G0
  position (mm), G1 normal angle (deg) and G2 curvature difference (1/mm) from
  ``creo_inspect_surface_quality``'s ``seam`` receipt, never from feature creation or area,
  and never substitute 0 for missing measurements (status='incomplete', measured=None).
"""

from __future__ import annotations

import math
from typing import Any

MAX_CHAIN_CLOSURE_TOLERANCE_MM = 10.0
MIN_CHAIN_EDGE_LENGTH_MM = 1e-6
CONTINUITY_UNAVAILABLE_CODE = "CREO_E_CONTINUITY_UNAVAILABLE"


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _norm(a)
    return _mul(a, 1.0 / n) if n > 0.0 else (0.0, 0.0, 0.0)


def _dist(a, b):
    return _norm(_sub(a, b))


def _pt(p) -> tuple[float, float, float]:
    if not isinstance(p, (list, tuple)) or len(p) != 3:
        raise ValueError("each point must be a 3-element sequence")
    return (float(p[0]), float(p[1]), float(p[2]))


def _finite_point(p) -> bool:
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in p)


def _clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _segment_distance(p1, q1, p2, q2):
    d1 = _sub(q1, p1)
    d2 = _sub(q2, p2)
    r = _sub(p1, p2)
    a = _dot(d1, d1)
    e = _dot(d2, d2)
    f = _dot(d2, r)
    if a <= 1e-24 and e <= 1e-24:
        s, t = 0.0, 0.0
    elif a <= 1e-24:
        s, t = 0.0, _clamp01(f / e)
    else:
        c = _dot(d1, r)
        if e <= 1e-24:
            t = 0.0
            s = _clamp01(-c / a)
        else:
            b = _dot(d1, d2)
            denom = a * e - b * b
            s = _clamp01((b * f - c * e) / denom) if denom > 1e-24 else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t = 0.0
                s = _clamp01(-c / a)
            elif t > 1.0:
                t = 1.0
                s = _clamp01((b - c) / a)
    pa = _add(p1, _mul(d1, s))
    pb = _add(p2, _mul(d2, t))
    return _dist(pa, pb), pa, pb


def _polyline_min_distance(a, b):
    best_d = math.inf
    for i in range(len(a) - 1):
        for j in range(len(b) - 1):
            d, _, _ = _segment_distance(a[i], a[i + 1], b[j], b[j + 1])
            if d < best_d:
                best_d = d
    return best_d


def _adjacent_overlap_distance(a, b, joint, tolerance_mm):
    worst = -1.0
    overlaps = False
    for i in range(len(a) - 1):
        for j in range(len(b) - 1):
            d, pa, pb = _segment_distance(a[i], a[i + 1], b[j], b[j + 1])
            if _dist(pa, joint) <= tolerance_mm and _dist(pb, joint) <= tolerance_mm:
                continue
            if d <= tolerance_mm:
                overlaps = True
                worst = d if worst < 0.0 else min(worst, d)
    return worst, overlaps


def _assess_planarity(loop_pts, tolerance_mm: float):
    centroid = (0.0, 0.0, 0.0)
    newell = [0.0, 0.0, 0.0]
    m = len(loop_pts)
    for i, p in enumerate(loop_pts):
        centroid = _add(centroid, p)
        q = loop_pts[(i + 1) % m]
        newell[0] += (p[1] - q[1]) * (p[2] + q[2])
        newell[1] += (p[2] - q[2]) * (p[0] + q[0])
        newell[2] += (p[0] - q[0]) * (p[1] + q[1])
    centroid = _mul(centroid, 1.0 / m)
    normal = _unit(tuple(newell)) if _norm(tuple(newell)) > 1e-12 else (0.0, 0.0, 0.0)
    if _norm(normal) == 0.0:
        best_area2 = 0.0
        for i in range(1, m - 1):
            for j in range(i + 1, m):
                cr = _cross(_sub(loop_pts[i], loop_pts[0]), _sub(loop_pts[j], loop_pts[0]))
                area2 = _dot(cr, cr)
                if area2 > best_area2:
                    best_area2 = area2
                    normal = _unit(cr)
        if best_area2 <= 1e-24:
            normal = (0.0, 0.0, 1.0)
    max_dev = max((abs(_dot(_sub(p, centroid), normal)) for p in loop_pts), default=0.0)
    return max_dev, max_dev <= tolerance_mm


def _segment_parts(raw: dict[str, Any]):
    if not isinstance(raw, dict) or "start" not in raw or "end" not in raw or "id" not in raw:
        raise ValueError("each segment needs id, start and end")
    start = _pt(raw["start"])
    end = _pt(raw["end"])
    raw_poly = raw.get("polyline")
    poly = [_pt(p) for p in raw_poly] if raw_poly is not None else []
    return raw["id"], start, end, poly


def _oriented_polyline(start, end, poly, reversed_flag: bool):
    pts = list(poly) if len(poly) >= 2 else [start, end]
    if reversed_flag:
        pts = list(reversed(pts))
    in_pt = end if reversed_flag else start
    out_pt = start if reversed_flag else end
    pts[0] = in_pt
    pts[-1] = out_pt
    return pts


def analyze_boundary_fill_chain(
    segments: list[dict[str, Any]],
    tolerance_mm: float = 0.01,
    require_nonplanar: bool = False,
    min_sides: int = 3,
    max_sides: int = 200,
) -> dict[str, Any]:
    """Offline N-edge chain topology report (mirror of C++ ``analyze_closed_chain``).

    ``order`` lists ``{"input_index", "reversed", "join_gap_mm"}`` in loop traversal order
    starting from ``input_index=0`` traversed forward; ``join_gap_mm`` is the measured
    endpoint gap at the joint immediately before that side (cycle-closing gap for order[0]).
    When a value is not measured, ``*_known`` is False and the Python value is None.
    """

    n = len(segments)
    base: dict[str, Any] = {
        "ok": False,
        "reason_code": "",
        "reason": "",
        "n_sides": n,
        "tolerance_mm": tolerance_mm,
        "max_gap_known": False,
        "max_gap_mm": None,
        "planarity_known": False,
        "planarity_max_dev_mm": None,
        "is_planar_known": False,
        "is_planar": None,
        "closed_within_tolerance": False,
        "self_intersects": False,
        "order": [],
    }

    def fail(code: str, why: str) -> dict[str, Any]:
        out = dict(base)
        out["ok"] = False
        out["reason_code"] = code
        out["reason"] = why
        return out

    if (
        isinstance(tolerance_mm, bool)
        or not isinstance(tolerance_mm, (int, float))
        or not math.isfinite(tolerance_mm)
        or tolerance_mm <= 0.0
        or tolerance_mm > MAX_CHAIN_CLOSURE_TOLERANCE_MM
    ):
        return fail("invalid_tolerance", "closure tolerance_mm must be finite and in (0, 10] mm")
    tolerance_mm = float(tolerance_mm)
    base["tolerance_mm"] = tolerance_mm
    if min_sides < 3 or max_sides < min_sides:
        return fail("invalid_bounds", "chain bounds must satisfy 3 <= min_sides <= max_sides")
    if n < min_sides:
        return fail(
            "too_few_curves",
            f"closed chain needs at least {min_sides} perimeter curves, got {n}",
        )
    if n > max_sides:
        return fail(
            "too_many_curves",
            f"closed chain supports at most {max_sides} perimeter curves, got {n}",
        )

    parsed = [_segment_parts(s) for s in segments]
    for i, (_, start, end, poly) in enumerate(parsed):
        if not (
            _finite_point(start) and _finite_point(end) and all(_finite_point(p) for p in poly)
        ):
            return fail(
                "non_finite_endpoint",
                f"curve at input index {i} has a non-finite endpoint or polyline coordinate",
            )
    id_counts: dict[Any, int] = {}
    for sid, *_ in parsed:
        id_counts[sid] = id_counts.get(sid, 0) + 1
    for sid in sorted(id_counts):
        if id_counts[sid] > 1:
            return fail(
                "duplicate_edge",
                f"duplicate curve id {sid} appears more than once in the closed chain",
            )
    for i, (sid, start, end, poly) in enumerate(parsed):
        if len(poly) >= 2:
            arc_len = sum(_dist(poly[k], poly[k + 1]) for k in range(len(poly) - 1))
        else:
            arc_len = _dist(start, end)
        if _dist(start, end) <= MIN_CHAIN_EDGE_LENGTH_MM and arc_len <= MIN_CHAIN_EDGE_LENGTH_MM:
            return fail(
                "short_edge",
                f"curve id {sid} at input index {i} has degenerate length <= 1e-6 mm",
            )

    m = 2 * n
    ep = [None] * m
    ep_seg = [0] * m
    for i, (_, start, end, _) in enumerate(parsed):
        ep[2 * i] = start
        ep[2 * i + 1] = end
        ep_seg[2 * i] = i
        ep_seg[2 * i + 1] = i

    parent = list(range(m))

    def find_root(x: int) -> int:
        r = x
        while parent[r] != r:
            r = parent[r]
        while parent[x] != r:
            nxt = parent[x]
            parent[x] = r
            x = nxt
        return r

    for a in range(m):
        for b in range(a + 1, m):
            if _dist(ep[a], ep[b]) <= tolerance_mm:
                ra, rb = find_root(a), find_root(b)
                if ra != rb:
                    parent[ra] = rb

    cluster_map: dict[int, list[int]] = {}
    for i in range(m):
        cluster_map.setdefault(find_root(i), []).append(i)
    clusters = [cluster_map[k] for k in sorted(cluster_map)]

    def nearest_other_segment_gap(node: int) -> float:
        return min(
            (_dist(ep[node], ep[v]) for v in range(m) if ep_seg[v] != ep_seg[node]),
            default=math.inf,
        )

    unpaired: list[int] = []
    branching = False
    for cl in clusters:
        if len(cl) > 2:
            branching = True
        elif len(cl) == 2 and ep_seg[cl[0]] == ep_seg[cl[1]]:
            branching = True
        elif len(cl) == 1:
            unpaired.append(cl[0])

    if branching:
        return fail(
            "branching_vertex",
            "endpoint cluster joins more than two curve ends or two ends of the same curve "
            "(star vertex, closed single curve or non-manifold junction)",
        )
    if unpaired:
        worst = max(nearest_other_segment_gap(node) for node in unpaired)
        base["max_gap_known"] = True
        base["max_gap_mm"] = worst
        return fail(
            "open_chain",
            f"open chain: {len(unpaired)} unpaired curve endpoint(s); worst nearest-other-curve "
            f"endpoint gap {worst:.6f} mm exceeds tolerance {tolerance_mm:.6f} mm",
        )

    used = [False] * n
    order: list[dict[str, Any]] = []
    ord_in: list[tuple[float, float, float]] = []
    ord_out: list[tuple[float, float, float]] = []
    current, current_rev = 0, False
    for _ in range(n):
        used[current] = True
        _, s_start, s_end, _ = parsed[current]
        in_pt = s_end if current_rev else s_start
        out_pt = s_start if current_rev else s_end
        gap_from_prev = _dist(ord_out[-1], in_pt) if ord_out else 0.0
        order.append(
            {"input_index": current, "reversed": current_rev, "join_gap_mm": gap_from_prev}
        )
        ord_in.append(in_pt)
        ord_out.append(out_pt)

        if len(order) == n:
            closing_gap = _dist(out_pt, ord_in[0])
            order[0]["join_gap_mm"] = closing_gap
            max_gap = max(lk["join_gap_mm"] for lk in order)
            base["max_gap_known"] = True
            base["max_gap_mm"] = max_gap
            if closing_gap <= tolerance_mm:
                base["closed_within_tolerance"] = True
                base["order"] = order
                break
            return fail(
                "open_chain",
                "submitted curves closed onto an already-used vertex before forming one single "
                f"loop; closing endpoint gap {closing_gap:.6f} mm exceeds tolerance "
                f"{tolerance_mm:.6f} mm",
            )

        found = False
        next_seg, next_rev = 0, False
        for j in range(n):
            if used[j]:
                continue
            if _dist(out_pt, parsed[j][1]) <= tolerance_mm:
                found, next_seg, next_rev = True, j, False
                break
            if _dist(out_pt, parsed[j][2]) <= tolerance_mm:
                found, next_seg, next_rev = True, j, True
                break
        if not found:
            best_unused = min(
                (_dist(out_pt, ep[v]) for v in range(m) if not used[ep_seg[v]]),
                default=math.inf,
            )
            max_gap = max(
                [lk["join_gap_mm"] for lk in order]
                + ([best_unused] if math.isfinite(best_unused) else [])
            )
            base["max_gap_known"] = True
            base["max_gap_mm"] = max_gap
            return fail(
                "open_chain",
                f"chain visits {len(order)} of {n} curves before closing (disconnected loops or "
                f"open sub-chain); measured gap to next unvisited endpoint is {best_unused:.6f} mm",
            )
        current, current_rev = next_seg, next_rev

    if not base["closed_within_tolerance"] or len(order) != n:
        return fail("open_chain", "boundary chain is not closed within tolerance")

    side_lines = []
    loop_pts = []
    for k, lk in enumerate(order):
        _, s_start, s_end, poly = parsed[lk["input_index"]]
        line = _oriented_polyline(s_start, s_end, poly, lk["reversed"])
        side_lines.append(line)
        loop_pts.extend(line)
    planarity_max_dev, is_planar = _assess_planarity(loop_pts, tolerance_mm)
    base["planarity_known"] = True
    base["planarity_max_dev_mm"] = planarity_max_dev
    base["is_planar_known"] = True
    base["is_planar"] = is_planar

    if n >= 4:
        for k in range(n):
            for j in range(k + 1, n):
                if (j - k) == 1 or (k == 0 and j == n - 1):
                    continue
                md = _polyline_min_distance(side_lines[k], side_lines[j])
                if md <= tolerance_mm:
                    base["self_intersects"] = True
                    return fail(
                        "self_intersection",
                        f"non-adjacent perimeter sides {k} and {j} in loop order "
                        f"approach/intersect to {md:.6f} mm (<= tolerance "
                        f"{tolerance_mm:.6f} mm)",
                    )

    for k in range(n):
        kn = (k + 1) % n
        d, overlaps = _adjacent_overlap_distance(
            side_lines[k], side_lines[kn], ord_in[kn], tolerance_mm
        )
        if overlaps:
            base["self_intersects"] = True
            return fail(
                "adjacent_overlap",
                f"adjacent perimeter sides {k} and {kn} overlap/fold back away from their "
                f"shared joint (min overlap distance {d:.6f} mm <= tolerance "
                f"{tolerance_mm:.6f} mm)",
            )

    if require_nonplanar and is_planar:
        return fail(
            "loop_is_planar",
            f"closed chain is planar within tolerance (max plane deviation "
            f"{planarity_max_dev:.6f} mm <= {tolerance_mm:.6f} mm) but nonplanar geometry is required",
        )

    out = dict(base)
    out["ok"] = True
    out["reason_code"] = "ok"
    out["reason"] = "ok"
    return out


def arc_side_geometry(
    label: str,
    v0,
    v1,
    on_arc,
    *,
    curve_label: str | None = None,
    extrude_label: str | None = None,
    samples: int = 33,
    depth: float = 30.0,
    loop_centroid=None,
) -> dict[str, Any]:
    """Exact 3D circular arc side through v0 -> on_arc -> v1 plus wall extrude ops.

    ``sketch`` uses analytic plane (origin, u_axis, v_axis) with normal = u_axis x v_axis and
    ``three_points = [start, on_arc_local, end]`` (only three_points supplied on the entity).
    When ``loop_centroid`` is given, the surface extrude direction sign is chosen so the
    far edge extends AWAY from the loop interior (outward neighbor wall).
    """
    v0t, v1t, ont = _pt(v0), _pt(v1), _pt(on_arc)
    if samples < 5 or samples % 2 == 0:
        raise ValueError("samples must be an odd integer >= 5")
    chord = _sub(v1t, v0t)
    length = _norm(chord)
    if length <= 1e-6:
        raise ValueError("arc side endpoints must be distinct")
    u = _unit(chord)
    origin = _mul(_add(v0t, v1t), 0.5)
    off = _sub(ont, origin)
    perp = _sub(off, _mul(u, _dot(off, u)))
    if _norm(perp) <= 1e-6:
        raise ValueError("on_arc is collinear with the chord; cannot define a circular arc")
    w = _unit(perp)
    ux = _dot(off, u)
    h = _dot(off, w)
    three_points = [[-length / 2.0, 0.0], [ux, h], [length / 2.0, 0.0]]
    cx = 0.0
    cy = (ux * ux + h * h - (length / 2.0) * (length / 2.0)) / (2.0 * h)
    radius = math.hypot(length / 2.0, cy)
    center = _add(origin, _add(_mul(u, cx), _mul(w, cy)))

    def angle_of(p):
        rel = _sub(p, center)
        return math.atan2(_dot(rel, w), _dot(rel, u))

    a0 = angle_of(v0t)
    am = angle_of(ont)
    a1 = angle_of(v1t)
    two_pi = 2.0 * math.pi
    total_pos = (a1 - a0) % two_pi
    on_pos = (am - a0) % two_pi
    if 1e-9 < on_pos < total_pos - 1e-9:
        sweep = total_pos
    else:
        sweep = total_pos - two_pi
    if abs(sweep) >= math.pi:
        raise ValueError(f"arc_side_geometry supports minor arcs (<180 deg), got {sweep:.3f} rad")

    polyline = []
    for k in range(samples):
        t = a0 + sweep * k / (samples - 1)
        p = _add(center, _mul(_add(_mul(u, math.cos(t)), _mul(w, math.sin(t))), radius))
        polyline.append([float(p[0]), float(p[1]), float(p[2])])
    polyline[0] = [float(x) for x in v0t]
    polyline[-1] = [float(x) for x in v1t]
    midpoint = list(polyline[samples // 2])
    normal = _unit(_cross(u, w))

    plane = {
        "origin": [float(x) for x in origin],
        "u_axis": [float(x) for x in u],
        "v_axis": [float(x) for x in w],
    }
    sketch_op = {
        "op": "sketch",
        "label": label,
        "plane": plane,
        "dimensioning": "coordinates",
        "entities": [{"type": "arc", "name": "a1", "three_points": three_points}],
    }

    direction = "positive"
    if loop_centroid is not None:
        c = _pt(loop_centroid)
        to_mid = _sub(tuple(midpoint), c)
        sign = 1.0 if _dot(normal, to_mid) >= 0.0 else -1.0
        direction = "positive" if sign > 0 else "negative"
    extrude_op = {
        "op": "extrude",
        "label": extrude_label or (label[:24] + "_w" if len(label) > 24 else label + "_w"),
        "sketch": label,
        "mode": "surface",
        "depth_type": "blind",
        "depth": float(depth),
        "direction": direction,
    }
    cp_label = curve_label or (label[:24] + "_c" if len(label) > 24 else label + "_c")
    curve_op = {
        "op": "curve_from_points",
        "label": cp_label,
        "points": [list(p) for p in polyline],
        "closed": False,
    }
    return {
        "label": label,
        "sketch_label": label,
        "wall_label": extrude_op["label"],
        "curve_label": cp_label,
        "start": [float(x) for x in v0t],
        "end": [float(x) for x in v1t],
        "on_arc": [float(x) for x in ont],
        "midpoint": midpoint,
        "polyline": polyline,
        "arc_length_mm": float(radius * abs(sweep)),
        "radius_mm": float(radius),
        "center": [float(x) for x in center],
        "normal": [float(x) for x in normal],
        "u_axis": [float(x) for x in u],
        "v_axis": [float(x) for x in w],
        "sketch": sketch_op,
        "extrude": extrude_op,
        "curve_from_points": curve_op,
        "segment": {
            "id": 1,
            "start": [float(x) for x in v0t],
            "end": [float(x) for x in v1t],
            "polyline": polyline,
        },
    }


def _loop_benchmark(
    name: str,
    prefix: str,
    vertices: list[list[float]],
    b_in_plane: list[float],
    b_normal: list[float],
) -> dict[str, Any]:
    n = len(vertices)
    plane_normal = _unit(_cross(_sub(vertices[1], vertices[0]), _sub(vertices[-1], vertices[0])))
    if n == 5:
        # Newell normal of the nonplanar pentagon gives a stable reference plane normal.
        nx = ny = nz = 0.0
        for i in range(n):
            p, q = vertices[i], vertices[(i + 1) % n]
            nx += (p[1] - q[1]) * (p[2] + q[2])
            ny += (p[2] - q[2]) * (p[0] + q[0])
            nz += (p[0] - q[0]) * (p[1] + q[1])
        plane_normal = _unit((nx, ny, nz))
    centroid = tuple(sum(v[k] for v in vertices) / n for k in range(3))

    sides = []
    for i in range(n):
        v0 = vertices[i]
        v1 = vertices[(i + 1) % n]
        chord_mid = _mul(_add(tuple(v0), tuple(v1)), 0.5)
        out = _sub(chord_mid, centroid)
        out = _sub(out, _mul(plane_normal, _dot(out, plane_normal)))
        out = _unit(out)
        bulge = _add(_mul(out, b_in_plane[i]), _mul(plane_normal, b_normal[i]))
        on_arc = _add(chord_mid, bulge)
        side = arc_side_geometry(
            f"{prefix}_s{i}",
            v0,
            v1,
            on_arc,
            curve_label=f"{prefix}_c{i}",
            extrude_label=f"{prefix}_w{i}",
            samples=33,
            depth=30.0,
            loop_centroid=centroid,
        )
        side["segment"]["id"] = 1000 + i
        sides.append(side)

    plan: list[dict[str, Any]] = []
    for side in sides:
        plan.append(side["sketch"])
        plan.append(side["extrude"])
    for side in sides:
        plan.append(side["curve_from_points"])

    segments = [s["segment"] for s in sides]
    topology = analyze_boundary_fill_chain(segments, tolerance_mm=0.01, require_nonplanar=True)
    return {
        "name": name,
        "n_sides": n,
        "tolerance_mm": 0.01,
        "angle_tolerance_deg": 0.5,
        "curvature_tolerance_per_mm": 0.005,
        "vertices": [list(v) for v in vertices],
        "loop_centroid": [float(x) for x in centroid],
        "plane_normal": [float(x) for x in plane_normal],
        "sides": sides,
        "wall_labels": [s["wall_label"] for s in sides],
        "sketch_labels": [s["sketch_label"] for s in sides],
        "curve_labels": [s["curve_label"] for s in sides],
        "segments": segments,
        "plan": plan,
        "offline_topology": topology,
    }


def three_edge_nonplanar_benchmark() -> dict[str, Any]:
    """Three-sided nonplanar notch loop (三岔缺口): 3 corners with out-of-plane bowed sides."""
    return _loop_benchmark(
        "three_edge_nonplanar",
        "t31_n3",
        [[0.0, 0.0, 0.0], [50.0, 0.0, 4.0], [18.0, 42.0, 14.0]],
        [8.0, 9.0, 7.0],
        [10.0, -8.0, 12.0],
    )


def four_edge_nonplanar_benchmark() -> dict[str, Any]:
    """Four-sided nonplanar control loop for the existing 4-curve native route."""
    return _loop_benchmark(
        "four_edge_nonplanar",
        "t31_n4",
        [[0.0, 0.0, 0.0], [46.0, 2.0, 6.0], [30.0, 40.0, 15.0], [-8.0, 30.0, -3.0]],
        [8.0, 7.0, 8.0, 6.0],
        [10.0, -9.0, 11.0, -8.0],
    )


def five_edge_nonplanar_benchmark() -> dict[str, Any]:
    """Five-sided nonplanar closed loop with non-coplanar corners and bowed sides."""
    return _loop_benchmark(
        "five_edge_nonplanar",
        "t31_n5",
        [
            [40.0, 0.0, 0.0],
            [12.0, 38.0, 7.0],
            [-30.0, 24.0, -5.0],
            [-34.0, -18.0, 9.0],
            [8.0, -36.0, 3.0],
        ],
        [7.0, 8.0, 6.5, 9.0, 7.5],
        [9.0, -8.0, 11.0, -7.0, 10.0],
    )


def _unwrap_seam(seam_or_receipt: Any) -> Any:
    if isinstance(seam_or_receipt, dict) and isinstance(seam_or_receipt.get("seam"), dict):
        return seam_or_receipt["seam"]
    return seam_or_receipt


def _finite_number(value: Any, lo: float = -math.inf, hi: float = math.inf) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and lo <= value <= hi


def judge_g0_position(
    seam_or_receipt: dict[str, Any], tolerance_mm: float = 0.01
) -> dict[str, Any]:
    """G0 position continuity verdict from max_gap_mm (mm) and bilateral sample coverage."""
    if not _finite_number(tolerance_mm, 1e-12) or tolerance_mm > MAX_CHAIN_CLOSURE_TOLERANCE_MM:
        raise ValueError("tolerance_mm must be finite and in (0, 10]")
    seam = _unwrap_seam(seam_or_receipt)
    out: dict[str, Any] = {
        "grade": "G0",
        "status": "incomplete",
        "measured": None,
        "limit": float(tolerance_mm),
        "unit": "mm",
        "reasons": [],
    }
    if not isinstance(seam, dict):
        out["reasons"] = ["seam_missing"]
        return out
    status = seam.get("status")
    if (
        not isinstance(status, dict)
        or status.get("scale_to_mm_known") is not True
        or status.get("gap_available") is not True
        or ("available" in status and status.get("available") is not True)
    ):
        out["reasons"] = ["gap_measurement_unavailable"]
        return out
    gap = seam.get("max_gap_mm")
    if not _finite_number(gap, 0.0):
        out["reasons"] = ["max_gap_mm_unavailable"]
        return out
    out["measured"] = float(gap)

    paired = seam.get("paired_samples")
    evaluated = seam.get("evaluated_samples")
    reasons: list[str] = []
    coverage = seam.get("coverage")
    if type(paired) is int and paired <= 0:
        reasons.append("no_paired_samples")
    if type(paired) is int and type(evaluated) is int and evaluated > paired:
        reasons.append("unpaired_evaluated_stations")
    if isinstance(coverage, list) and coverage:
        for side in coverage:
            if not isinstance(side, dict):
                reasons.append("invalid_coverage_record")
                break
            p_c, e_c = side.get("paired_samples"), side.get("evaluated_samples")
            if type(p_c) is int and type(e_c) is int and e_c > p_c:
                reasons.append("unpaired_side_stations")
                break
    if type(paired) is not int or type(evaluated) is not int:
        reasons.append("sample_coverage_unknown")

    gap_failures = [
        r
        for r in reasons
        if r in ("no_paired_samples", "unpaired_evaluated_stations", "unpaired_side_stations")
    ]
    if gap_failures:
        out["status"] = "failed"
        out["reasons"] = gap_failures + [r for r in reasons if r not in gap_failures]
        return out
    if "sample_coverage_unknown" in reasons:
        out["status"] = "incomplete"
        out["reasons"] = reasons
        return out
    if gap > tolerance_mm:
        out["status"] = "failed"
        out["reasons"] = ["gap_exceeds_tolerance"]
        return out
    out["status"] = "passed"
    out["reasons"] = []
    return out


def judge_g1_normal(
    seam_or_receipt: dict[str, Any],
    tolerance_mm: float = 0.01,
    angle_tolerance_deg: float = 0.5,
) -> dict[str, Any]:
    """G1 normal continuity verdict: requires G0 passed, then judges max_normal_angle_deg."""
    if not _finite_number(angle_tolerance_deg, 1e-12) or angle_tolerance_deg > 180.0:
        raise ValueError("angle_tolerance_deg must be finite and in (0, 180]")
    g0 = judge_g0_position(seam_or_receipt, tolerance_mm)
    seam = _unwrap_seam(seam_or_receipt)
    status_flags = seam.get("status") if isinstance(seam, dict) else None
    angle = seam.get("max_normal_angle_deg") if isinstance(seam, dict) else None
    angle_val = float(angle) if _finite_number(angle, 0.0, 180.0) else None
    out: dict[str, Any] = {
        "grade": "G1",
        "status": "incomplete",
        "measured": angle_val,
        "limit": float(angle_tolerance_deg),
        "unit": "deg",
        "g0_status": g0["status"],
        "reasons": [],
    }
    if g0["status"] != "passed":
        out["status"] = g0["status"]
        out["measured"] = None
        out["reasons"] = [f"g0_{g0['status']}"] + list(g0.get("reasons") or [])
        return out
    if (
        not isinstance(status_flags, dict)
        or status_flags.get("angle_available") is not True
        or angle_val is None
    ):
        out["measured"] = None
        out["reasons"] = ["angle_measurement_unavailable"]
        return out
    if angle_val > angle_tolerance_deg:
        out["status"] = "failed"
        out["reasons"] = ["angle_exceeds_tolerance"]
        return out
    paired = seam.get("paired_samples")
    angle_samples = seam.get("angle_samples")
    if type(angle_samples) is int and type(paired) is int and angle_samples != paired:
        out["status"] = "incomplete"
        out["reasons"] = ["incomplete_angle_coverage"]
        return out
    out["status"] = "passed"
    out["reasons"] = []
    return out


def judge_g2_curvature(
    seam_or_receipt: dict[str, Any],
    tolerance_mm: float = 0.01,
    angle_tolerance_deg: float = 0.5,
    curvature_tolerance_per_mm: float = 0.005,
) -> dict[str, Any]:
    """G2 curvature continuity verdict: requires G1 passed and measured curvature diff."""
    if not _finite_number(curvature_tolerance_per_mm, 1e-12):
        raise ValueError("curvature_tolerance_per_mm must be a finite positive number")
    g0 = judge_g0_position(seam_or_receipt, tolerance_mm)
    g1 = judge_g1_normal(seam_or_receipt, tolerance_mm, angle_tolerance_deg)
    seam = _unwrap_seam(seam_or_receipt)
    out: dict[str, Any] = {
        "grade": "G2",
        "status": "incomplete",
        "measured": None,
        "limit": float(curvature_tolerance_per_mm),
        "unit": "1/mm",
        "g0_status": g0["status"],
        "g1_status": g1["status"],
        "reasons": [],
    }
    if g1["status"] == "failed":
        # Never quote normal-direction curvature jumps across a non-tangent seam.
        extra = [r for r in (g1.get("reasons") or []) if r != "g1_failed"]
        out["status"] = "failed"
        out["reasons"] = ["g1_failed"] + extra
        return out
    if g1["status"] != "passed":
        extra = list(g1.get("reasons") or [])
        out["status"] = "incomplete"
        out["reasons"] = ["g1_incomplete"] + [r for r in extra if r != "g1_incomplete"]
        return out

    g2 = seam.get("sampled_g2") if isinstance(seam, dict) else None
    if not isinstance(g2, dict):
        out["reasons"] = ["sampled_g2_missing"]
        return out
    diff = g2.get("max_abs_curvature_diff_per_mm")
    reasons = [str(r) for r in (g2.get("reasons") or [])]
    if not _finite_number(diff, 0.0):
        if g2.get("status") == "failed" and reasons:
            out["status"] = "failed"
            out["reasons"] = reasons
        else:
            out["status"] = "incomplete"
            out["reasons"] = reasons or ["curvature_diff_unavailable"]
        return out
    out["measured"] = float(diff)
    if g2.get("status") == "passed" and diff <= curvature_tolerance_per_mm:
        out["status"] = "passed"
        out["reasons"] = []
        return out
    out["status"] = "failed"
    if diff > curvature_tolerance_per_mm and "curvature_jump_exceeds_tolerance" not in reasons:
        reasons.append("curvature_jump_exceeds_tolerance")
    out["reasons"] = reasons or ["g2_not_passed"]
    return out
