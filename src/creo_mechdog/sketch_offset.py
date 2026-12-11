"""Deterministic 2D parallel offset for sketch line/arc chains (FEAT-146).

Expands a sketch ``{"type": "offset", ...}`` entity into exact native ``line``
and ``arc`` entities before submission:

* Offsets an open or closed chain of preceding ``line`` / ``arc`` (and expanded
  ``polyline``) entities by ``distance`` mm to the requested ``side``
  (``"left"``, ``"right"``, ``"toward_point"``, or ``"away_from_point"``).
* Automatically collapses concave arcs whose radius ``R <= distance`` to sharp
  intersections between their neighbouring offset segments (matching native CAD
  thin-wall kernel behaviour on tight fillets) and records them in
  ``offset_receipt["collapsed_arcs"]``.
* Optionally caps open chains (``cap_ends=True``, default) with two end lines
  and reverses the offset chain so the original + caps + offset form a single
  continuous closed wall contour ready for solid ``revolve`` or ``extrude``.
"""

from __future__ import annotations

import math
from typing import Any

_CHAIN_GAP_TOL = 1e-2  # mm: max gap between consecutive source segments
_TANGENT_TOL = 0.05  # mm: tangent contact allowance for line-arc / arc-arc offset joins
_MIN_SEG_LEN = 1e-6  # mm: minimum surviving segment length
_MIN_ARC_SWEEP_RAD = 1e-5  # rad: minimum surviving arc sweep


def _sub(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return (a[0] - b[0], a[1] - b[1])


def _add(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return (a[0] + b[0], a[1] + b[1])


def _mul(a: tuple[float, float], k: float) -> tuple[float, float]:
    return (a[0] * k, a[1] * k)


def _dot(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _cross(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _norm(a: tuple[float, float]) -> tuple[float, float]:
    length = math.hypot(a[0], a[1])
    if length <= 1e-15:
        raise ValueError("offset encountered a zero-length tangent vector")
    return (a[0] / length, a[1] / length)


def _side_normal(tangent: tuple[float, float], side: str) -> tuple[float, float]:
    if side == "left":
        return (-tangent[1], tangent[0])
    return (tangent[1], -tangent[0])


def _arc_point(center: tuple[float, float], radius: float, angle_deg: float) -> tuple[float, float]:
    rad = math.radians(angle_deg)
    return (center[0] + radius * math.cos(rad), center[1] + radius * math.sin(rad))


def _arc_sweep_rad(start_rad: float, end_rad: float, direction: int) -> float:
    if direction > 0:
        sweep = (end_rad - start_rad) % (2.0 * math.pi)
    else:
        sweep = (start_rad - end_rad) % (2.0 * math.pi)
    if sweep <= 1e-12:
        sweep = 2.0 * math.pi
    return sweep


def _extract_primitive_segments(entity: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert a normalized line, arc, or polyline dict into oriented segment dicts."""
    etype = entity.get("type")
    name = str(entity.get("name") or "")
    if etype == "line":
        a = (float(entity["start"][0]), float(entity["start"][1]))
        b = (float(entity["end"][0]), float(entity["end"][1]))
        if math.dist(a, b) <= _MIN_SEG_LEN:
            raise ValueError(f"offset source line '{name}' has zero length")
        return [{"kind": "line", "name": name, "A": a, "B": b}]
    if etype == "arc":
        c = (float(entity["center"][0]), float(entity["center"][1]))
        r = float(entity["radius"])
        sa = float(entity["start_angle"])
        ea = float(entity["end_angle"])
        d = int(entity.get("dir", 1))
        if d not in (-1, 1):
            d = 1
        s = _arc_point(c, r, sa)
        e = _arc_point(c, r, ea)
        return [
            {
                "kind": "arc",
                "name": name,
                "C": c,
                "R": r,
                "S": s,
                "E": e,
                "dir": d,
            }
        ]
    if etype == "polyline":
        pts = [(float(p[0]), float(p[1])) for p in entity.get("points") or []]
        if len(pts) < 2:
            raise ValueError(f"offset source polyline '{name}' has fewer than 2 points")
        pairs = list(zip(pts, pts[1:]))
        if entity.get("closed"):
            pairs.append((pts[-1], pts[0]))
        segs = []
        for idx, (a, b) in enumerate(pairs):
            if math.dist(a, b) > _MIN_SEG_LEN:
                segs.append({"kind": "line", "name": f"{name}_{idx}", "A": a, "B": b})
        return segs
    raise ValueError(
        f"offset source entity '{name}' has unsupported type {etype!r}; "
        "only 'line', 'arc', and 'polyline' entities can be offset"
    )


def _seg_endpoints(seg: dict[str, Any]) -> tuple[tuple[float, float], tuple[float, float]]:
    if seg["kind"] == "line":
        return seg["A"], seg["B"]
    return seg["S"], seg["E"]


def _reverse_seg(seg: dict[str, Any]) -> dict[str, Any]:
    if seg["kind"] == "line":
        return {**seg, "A": seg["B"], "B": seg["A"]}
    return {**seg, "S": seg["E"], "E": seg["S"], "dir": -seg["dir"]}


def _orient_chain(segments: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """Ensure consecutive segments connect head-to-tail; return (chain, is_closed)."""
    if not segments:
        raise ValueError("offset requires at least one source segment")
    if len(segments) == 1:
        s0, e0 = _seg_endpoints(segments[0])
        return list(segments), math.dist(s0, e0) <= _CHAIN_GAP_TOL

    # Try keeping segment 0 as given; if segment 1 only connects to segment 0's start,
    # flip segment 0.
    s0, e0 = _seg_endpoints(segments[0])
    s1, e1 = _seg_endpoints(segments[1])
    d_end = min(math.dist(e0, s1), math.dist(e0, e1))
    d_start = min(math.dist(s0, s1), math.dist(s0, e1))
    chain: list[dict[str, Any]] = [
        _reverse_seg(segments[0]) if d_start + 1e-9 < d_end else dict(segments[0])
    ]
    for idx in range(1, len(segments)):
        _, prev_end = _seg_endpoints(chain[-1])
        seg = segments[idx]
        cur_s, cur_e = _seg_endpoints(seg)
        ds = math.dist(prev_end, cur_s)
        de = math.dist(prev_end, cur_e)
        if min(ds, de) > _CHAIN_GAP_TOL:
            raise ValueError(
                f"offset source chain is disconnected between '{chain[-1]['name']}' and "
                f"'{seg['name']}' (gap={min(ds, de):.4f} mm > {_CHAIN_GAP_TOL} mm)"
            )
        chain.append(_reverse_seg(seg) if de + 1e-9 < ds else dict(seg))

    first_start, _ = _seg_endpoints(chain[0])
    _, last_end = _seg_endpoints(chain[-1])
    is_closed = math.dist(first_start, last_end) <= _CHAIN_GAP_TOL
    return chain, is_closed


def _closest_point_and_left_normal(
    seg: dict[str, Any], pt: tuple[float, float]
) -> tuple[float, tuple[float, float], tuple[float, float]]:
    """Return (distance, closest_point_on_seg, unit_left_normal_at_closest_point)."""
    if seg["kind"] == "line":
        a, b = seg["A"], seg["B"]
        ab = _sub(b, a)
        len_sq = _dot(ab, ab)
        t = max(0.0, min(1.0, _dot(_sub(pt, a), ab) / len_sq))
        q = _add(a, _mul(ab, t))
        tang = _norm(ab)
        return math.dist(pt, q), q, (-tang[1], tang[0])
    c, r, s, e, d = seg["C"], seg["R"], seg["S"], seg["E"], seg["dir"]
    sa = math.atan2(s[1] - c[1], s[0] - c[0])
    ea = math.atan2(e[1] - c[1], e[0] - c[0])
    sweep = _arc_sweep_rad(sa, ea, d)
    ang = math.atan2(pt[1] - c[1], pt[0] - c[0])
    rel = ((ang - sa) % (2.0 * math.pi)) if d > 0 else ((sa - ang) % (2.0 * math.pi))
    if rel <= sweep:
        q = (c[0] + r * math.cos(ang), c[1] + r * math.sin(ang))
        rho = (math.cos(ang), math.sin(ang))
    else:
        ds = math.dist(pt, s)
        de = math.dist(pt, e)
        if ds <= de:
            q = s
            rho = (math.cos(sa), math.sin(sa))
        else:
            q = e
            rho = (math.cos(ea), math.sin(ea))
    tang = (-rho[1], rho[0]) if d > 0 else (rho[1], -rho[0])
    return math.dist(pt, q), q, (-tang[1], tang[0])


def _resolve_side(
    chain: list[dict[str, Any]],
    side: str,
    side_point: list[float] | tuple[float, float] | None,
) -> str:
    if side in ("left", "right"):
        return side
    if side_point is None:
        raise ValueError(f"offset side={side!r} requires side_point=[u, v]")
    pt = (float(side_point[0]), float(side_point[1]))
    best_dist = float("inf")
    best_q = (0.0, 0.0)
    best_left = (0.0, 1.0)
    for seg in chain:
        dist, q, left_n = _closest_point_and_left_normal(seg, pt)
        if dist < best_dist:
            best_dist = dist
            best_q = q
            best_left = left_n
    vec = _sub(pt, best_q)
    if math.hypot(vec[0], vec[1]) <= 1e-9:
        raise ValueError("offset side_point lies directly on the source curve; move it off-curve")
    proj_left = _dot(vec, best_left)
    if side == "toward_point":
        return "left" if proj_left >= 0.0 else "right"
    return "right" if proj_left >= 0.0 else "left"


def _line_line(
    a: tuple[float, float],
    u: tuple[float, float],
    b: tuple[float, float],
    v: tuple[float, float],
) -> tuple[float, float] | None:
    den = _cross(u, v)
    if abs(den) < 1e-12:
        return None
    w = _sub(b, a)
    t = _cross(w, v) / den
    return _add(a, _mul(u, t))


def _line_arc(
    a: tuple[float, float],
    u: tuple[float, float],
    c: tuple[float, float],
    r: float,
) -> list[tuple[float, float]]:
    w = _sub(a, c)
    b = 2.0 * _dot(w, u)
    cc = _dot(w, w) - r * r
    disc = b * b - 4.0 * cc
    if disc < 0.0:
        # Check tangent contact within tolerance
        t_foot = -0.5 * b
        foot = _add(a, _mul(u, t_foot))
        dist = math.dist(c, foot)
        if abs(dist - r) <= _TANGENT_TOL:
            if dist < 1e-12:
                return [foot]
            n = _norm(_sub(foot, c))
            return [_add(c, _mul(n, r))]
        return []
    s = math.sqrt(max(disc, 0.0))
    return [_add(a, _mul(u, (-b + s) / 2.0)), _add(a, _mul(u, (-b - s) / 2.0))]


def _arc_arc(
    c1: tuple[float, float],
    r1: float,
    c2: tuple[float, float],
    r2: float,
) -> list[tuple[float, float]]:
    d = math.dist(c1, c2)
    if d < 1e-12:
        return []
    if d > r1 + r2 + _TANGENT_TOL or d < abs(r1 - r2) - _TANGENT_TOL:
        return []
    u = _mul(_sub(c2, c1), 1.0 / d)
    if d >= r1 + r2:
        # External tangency within tolerance
        return [_add(c1, _mul(u, r1))]
    if d <= abs(r1 - r2):
        # Internal tangency within tolerance
        sign = 1.0 if r1 >= r2 else -1.0
        return [_add(c1, _mul(u, sign * r1))]
    a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
    h_sq = max(r1 * r1 - a * a, 0.0)
    h = math.sqrt(h_sq)
    mid = _add(c1, _mul(u, a))
    perp = (-u[1], u[0])
    return [_add(mid, _mul(perp, h)), _add(mid, _mul(perp, -h))]


def _nominal_end(off_seg: dict[str, Any], which: str) -> tuple[float, float]:
    if off_seg["kind"] == "line":
        return off_seg["A"] if which == "start" else off_seg["B"]
    c, rn = off_seg["C"], off_seg["Rn"]
    p0 = off_seg["S0"] if which == "start" else off_seg["E0"]
    rho = _norm(_sub(p0, c))
    return _add(c, _mul(rho, rn))


def _intersect_offset_pair(
    e1: dict[str, Any], e2: dict[str, Any], ref_pt: tuple[float, float]
) -> tuple[float, float]:
    cands: list[tuple[float, float]] = []
    if e1["kind"] == "line" and e2["kind"] == "line":
        u = _norm(_sub(e1["B"], e1["A"]))
        v = _norm(_sub(e2["B"], e2["A"]))
        p = _line_line(e1["A"], u, e2["A"], v)
        if p is not None:
            cands = [p]
    elif e1["kind"] == "line" and e2["kind"] == "arc":
        u = _norm(_sub(e1["B"], e1["A"]))
        cands = _line_arc(e1["A"], u, e2["C"], e2["Rn"])
    elif e1["kind"] == "arc" and e2["kind"] == "line":
        v = _norm(_sub(e2["B"], e2["A"]))
        cands = _line_arc(e2["A"], v, e1["C"], e1["Rn"])
    else:
        cands = _arc_arc(e1["C"], e1["Rn"], e2["C"], e2["Rn"])

    if not cands:
        # Parallel collinear or smoothly touching segments fallback
        p1 = _nominal_end(e1, "end")
        p2 = _nominal_end(e2, "start")
        return (0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]))
    return min(cands, key=lambda p: math.dist(p, ref_pt))


def _deg(rad: float) -> float:
    val = math.degrees(rad) % 360.0
    return 0.0 if abs(val - 360.0) < 1e-12 else val


def _build_native_entity(
    seg: dict[str, Any], name: str, construction: bool, reversed_order: bool = False
) -> dict[str, Any]:
    if seg["kind"] == "line":
        start = seg["end"] if reversed_order else seg["start"]
        end = seg["start"] if reversed_order else seg["end"]
        out: dict[str, Any] = {
            "type": "line",
            "name": name,
            "start": [round(start[0], 9), round(start[1], 9)],
            "end": [round(end[0], 9), round(end[1], 9)],
        }
        if construction:
            out["construction"] = True
        return out
    c = seg["C"]
    r = seg["Rn"]
    start = seg["end"] if reversed_order else seg["start"]
    end = seg["start"] if reversed_order else seg["end"]
    direction = -seg["dir"] if reversed_order else seg["dir"]
    sa = _deg(math.atan2(start[1] - c[1], start[0] - c[0]))
    ea = _deg(math.atan2(end[1] - c[1], end[0] - c[0]))
    out = {
        "type": "arc",
        "name": name,
        "center": [round(c[0], 9), round(c[1], 9)],
        "radius": round(r, 9),
        "start_angle": round(sa, 9),
        "end_angle": round(ea, 9),
        "dir": int(direction),
    }
    if construction:
        out["construction"] = True
    return out


def expand_offset_in_entity_list(
    entities: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Expand any ``type='offset'`` entities in ``entities``.

    Returns ``(new_entities, offset_receipts)``.
    """
    if not any(isinstance(e, dict) and e.get("type") == "offset" for e in entities):
        return entities, []

    out: list[dict[str, Any]] = []
    receipts: list[dict[str, Any]] = []

    for ent in entities:
        if not isinstance(ent, dict) or ent.get("type") != "offset":
            out.append(ent)
            continue

        name = str(ent["name"])
        distance = float(ent["distance"])
        side_req = str(ent.get("side", "right"))
        side_point = ent.get("side_point")
        source_names = ent.get("source_entities")
        cap_ends = bool(ent.get("cap_ends", True))
        keep_original = bool(ent.get("keep_original", True))
        construction = bool(ent.get("construction", False))

        # Select source entities from preceding entities in `out`
        if source_names is not None:
            by_name = {
                str(e.get("name")): idx
                for idx, e in enumerate(out)
                if isinstance(e, dict) and e.get("name")
            }
            selected_indices: list[int] = []
            for sname in source_names:
                if sname not in by_name:
                    raise ValueError(
                        f"offset '{name}' references unknown or later entity '{sname}'; "
                        "source_entities must name preceding line/arc/polyline entities"
                    )
                selected_indices.append(by_name[sname])
        else:
            selected_indices = [
                idx
                for idx, e in enumerate(out)
                if isinstance(e, dict)
                and not e.get("construction", False)
                and e.get("type") in ("line", "arc", "polyline")
            ]
            if not selected_indices:
                raise ValueError(
                    f"offset '{name}' found no preceding non-construction line/arc/polyline "
                    "entities to offset"
                )

        raw_segments: list[dict[str, Any]] = []
        for idx in selected_indices:
            raw_segments.extend(_extract_primitive_segments(out[idx]))

        chain, is_closed = _orient_chain(raw_segments)
        resolved_side = _resolve_side(chain, side_req, side_point)

        # Build offset segments, dropping concave arcs with R <= distance
        offset_segs: list[dict[str, Any]] = []
        collapsed_arcs: list[dict[str, Any]] = []
        for seg in chain:
            if seg["kind"] == "line":
                t = _norm(_sub(seg["B"], seg["A"]))
                n = _side_normal(t, resolved_side)
                offset_segs.append(
                    {
                        "kind": "line",
                        "source_name": seg["name"],
                        "A": _add(seg["A"], _mul(n, distance)),
                        "B": _add(seg["B"], _mul(n, distance)),
                    }
                )
            else:
                c, r, s, e, d = seg["C"], seg["R"], seg["S"], seg["E"], seg["dir"]
                rho = _norm(_sub(s, c))
                tang = (-rho[1], rho[0]) if d > 0 else (rho[1], -rho[0])
                n = _side_normal(tang, resolved_side)
                outward = _dot(rho, n) > 0.0
                rn = r + distance if outward else r - distance
                if rn <= 1e-6:
                    collapsed_arcs.append(
                        {
                            "entity": seg["name"],
                            "radius_mm": round(r, 6),
                            "offset_mm": round(distance, 6),
                            "collapsed_radius_mm": round(rn, 6),
                        }
                    )
                    continue
                offset_segs.append(
                    {
                        "kind": "arc",
                        "source_name": seg["name"],
                        "C": c,
                        "R": r,
                        "Rn": rn,
                        "dir": d,
                        "S0": s,
                        "E0": e,
                    }
                )

        if not offset_segs:
            raise ValueError(
                f"offset '{name}' collapsed all source segments (distance={distance:g} mm)"
            )

        # Intersect consecutive surviving offset segments to compute trimmed vertices
        n_off = len(offset_segs)
        joins: list[tuple[float, float]] = []
        pair_count = n_off if is_closed else n_off - 1
        for i in range(pair_count):
            e1 = offset_segs[i]
            e2 = offset_segs[(i + 1) % n_off]
            p1 = _nominal_end(e1, "end")
            p2 = _nominal_end(e2, "start")
            ref_pt = (0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]))
            joins.append(_intersect_offset_pair(e1, e2, ref_pt))

        for i, seg in enumerate(offset_segs):
            if is_closed:
                seg["start"] = joins[(i - 1) % n_off]
                seg["end"] = joins[i]
            else:
                seg["start"] = _nominal_end(seg, "start") if i == 0 else joins[i - 1]
                seg["end"] = _nominal_end(seg, "end") if i == n_off - 1 else joins[i]

        # Drop any zero-length trimmed segments (can happen if two corners meet)
        surviving: list[dict[str, Any]] = []
        for seg in offset_segs:
            if seg["kind"] == "line":
                if math.dist(seg["start"], seg["end"]) > _MIN_SEG_LEN:
                    surviving.append(seg)
            else:
                c = seg["C"]
                sa = math.atan2(seg["start"][1] - c[1], seg["start"][0] - c[0])
                ea = math.atan2(seg["end"][1] - c[1], seg["end"][0] - c[0])
                if math.dist(seg["start"], seg["end"]) > _MIN_SEG_LEN:
                    sweep = _arc_sweep_rad(sa, ea, seg["dir"])
                    if sweep > _MIN_ARC_SWEEP_RAD:
                        surviving.append(seg)

        if not surviving:
            raise ValueError(
                f"offset '{name}' produced no non-degenerate segments (distance={distance:g} mm)"
            )

        # Remove original entities if keep_original=False
        if not keep_original:
            drop_set = set(selected_indices)
            out = [e for idx, e in enumerate(out) if idx not in drop_set]

        prefix = name[:20]
        generated: list[dict[str, Any]] = []
        closed_wall = False

        if not is_closed and cap_ends:
            # Close open chain into a single head-to-tail wall loop:
            # original (P_start -> P_end) + cap_end (P_end -> Q_end)
            # + reversed offset (Q_end -> Q_start) + cap_start (Q_start -> P_start)
            p_start, _ = _seg_endpoints(chain[0])
            _, p_end = _seg_endpoints(chain[-1])
            q_start = surviving[0]["start"]
            q_end = surviving[-1]["end"]
            cap_e: dict[str, Any] = {
                "type": "line",
                "name": f"{prefix}_cap_e",
                "start": [round(p_end[0], 9), round(p_end[1], 9)],
                "end": [round(q_end[0], 9), round(q_end[1], 9)],
            }
            if construction:
                cap_e["construction"] = True
            generated.append(cap_e)

            for idx, seg in enumerate(reversed(surviving)):
                generated.append(
                    _build_native_entity(seg, f"{prefix}_{idx}", construction, reversed_order=True)
                )

            cap_s: dict[str, Any] = {
                "type": "line",
                "name": f"{prefix}_cap_s",
                "start": [round(q_start[0], 9), round(q_start[1], 9)],
                "end": [round(p_start[0], 9), round(p_start[1], 9)],
            }
            if construction:
                cap_s["construction"] = True
            generated.append(cap_s)
            closed_wall = True
        else:
            for idx, seg in enumerate(surviving):
                generated.append(
                    _build_native_entity(seg, f"{prefix}_{idx}", construction, reversed_order=False)
                )

        out.extend(generated)
        receipts.append(
            {
                "name": name,
                "distance_mm": distance,
                "requested_side": side_req,
                "resolved_side": resolved_side,
                "source_segment_count": len(chain),
                "source_closed": is_closed,
                "cap_ends": cap_ends and not is_closed,
                "closed_wall": closed_wall,
                "generated_entity_count": len(generated),
                "collapsed_arcs": collapsed_arcs,
            }
        )

    return out, receipts
