"""2D sketch primitive mapping from MechDog Exchange Profile to Creo entities (MIT)."""

from __future__ import annotations

import math
from typing import Any

from creo_mechdog.crosscad.units import is_finite_number, m_to_mm, pt2_m_to_mm


def _circumcircle_2d(
    p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]
) -> tuple[float, float, float] | None:
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    denom = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if not math.isfinite(denom) or abs(denom) <= 1e-12:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / denom
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / denom
    radius = math.hypot(ax - ux, ay - uy)
    if not (math.isfinite(ux) and math.isfinite(uy) and math.isfinite(radius) and radius > 0.0):
        return None
    return ux, uy, radius


def _arc_midpoint(
    cx: float, cy: float, x1: float, y1: float, x2: float, y2: float, direction: int
) -> tuple[list[float], list[float], list[float]] | None:
    r1 = math.hypot(x1 - cx, y1 - cy)
    r2 = math.hypot(x2 - cx, y2 - cy)
    if r1 <= 1e-12 or r2 <= 1e-12:
        return None
    radius = 0.5 * (r1 + r2)
    a1 = math.atan2(y1 - cy, x1 - cx)
    a2 = math.atan2(y2 - cy, x2 - cx)
    two_pi = 2.0 * math.pi
    if direction > 0:
        sweep = (a2 - a1) % two_pi
        if sweep <= 1e-10:
            sweep = two_pi
        amid = a1 + 0.5 * sweep
    else:
        sweep = (a1 - a2) % two_pi
        if sweep <= 1e-10:
            sweep = two_pi
        amid = a1 - 0.5 * sweep
    mx = cx + radius * math.cos(amid)
    my = cy + radius * math.sin(amid)
    return (
        [m_to_mm(x1), m_to_mm(y1)],
        [m_to_mm(mx), m_to_mm(my)],
        [m_to_mm(x2), m_to_mm(y2)],
    )


def map_sketch_profile(
    profile: list[dict[str, Any]],
    *,
    node_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Map meter-space profile primitives to Creo mm entities.

    Returns ``(entities, gaps, warnings)``.
    """
    entities: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    curve_count = 0

    for idx, prim in enumerate(profile):
        name = f"e{idx + 1}"
        kind = prim["kind"]
        construction = bool(prim.get("construction", False))

        if kind == "line":
            ent: dict[str, Any] = {
                "type": "line",
                "name": name,
                "start": pt2_m_to_mm([prim["x1"], prim["y1"]]),
                "end": pt2_m_to_mm([prim["x2"], prim["y2"]]),
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "circle":
            cx = float(prim.get("cx", 0.0))
            cy = float(prim.get("cy", 0.0))
            radius_mm = (
                float(prim["diameter"]) * 500.0
                if prim.get("diameter") is not None
                else float(prim["radius"]) * 1000.0
            )
            ent = {
                "type": "circle",
                "name": name,
                "center": pt2_m_to_mm([cx, cy]),
                "radius": radius_mm,
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "rectangle":
            cx = float(prim.get("cx", 0.0))
            cy = float(prim.get("cy", 0.0))
            hw = float(prim["width"]) * 500.0
            hh = float(prim["height"]) * 500.0
            ent = {
                "type": "rectangle",
                "name": name,
                "min": [m_to_mm(cx) - hw, m_to_mm(cy) - hh],
                "max": [m_to_mm(cx) + hw, m_to_mm(cy) + hh],
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "arc":
            tri = _arc_midpoint(
                float(prim["cx"]),
                float(prim["cy"]),
                float(prim["x1"]),
                float(prim["y1"]),
                float(prim["x2"]),
                float(prim["y2"]),
                int(prim["dir"]),
            )
            if tri is None:
                gaps.append(
                    {
                        "code": "GAP_DEGENERATE_ARC",
                        "node_id": node_id,
                        "path": f"profile[{idx}]",
                        "message": f"Arc primitive '{name}' has degenerate zero radius.",
                        "hint": "Supply valid arc center and endpoints or use arc_3point.",
                    }
                )
                continue
            ent = {
                "type": "arc",
                "name": name,
                "three_points": [tri[0], tri[1], tri[2]],
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "arc_3point":
            ent = {
                "type": "arc",
                "name": name,
                "three_points": [
                    pt2_m_to_mm([prim["x1"], prim["y1"]]),
                    pt2_m_to_mm([prim["xm"], prim["ym"]]),
                    pt2_m_to_mm([prim["x2"], prim["y2"]]),
                ],
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "slot":
            ent = {
                "type": "slot",
                "name": name,
                "start": pt2_m_to_mm([prim["x1"], prim["y1"]]),
                "end": pt2_m_to_mm([prim["x2"], prim["y2"]]),
                "radius": float(prim["width"]) * 500.0,
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "slot_arc":
            p1 = (m_to_mm(prim["x1"]), m_to_mm(prim["y1"]))
            pm = (m_to_mm(prim["xm"]), m_to_mm(prim["ym"]))
            p2 = (m_to_mm(prim["x2"]), m_to_mm(prim["y2"]))
            circle = _circumcircle_2d(p1, pm, p2)
            if circle is None:
                gaps.append(
                    {
                        "code": "GAP_DEGENERATE_ARC",
                        "node_id": node_id,
                        "path": f"profile[{idx}]",
                        "message": f"slot_arc '{name}' centerline points are collinear or degenerate.",
                        "hint": "Use 'slot' for a straight slot or provide non-collinear arc points.",
                    }
                )
                continue
            cx_mm, cy_mm, arc_r = circle
            sa = math.degrees(math.atan2(p1[1] - cy_mm, p1[0] - cx_mm))
            ma = math.degrees(math.atan2(pm[1] - cy_mm, pm[0] - cx_mm))
            ea = math.degrees(math.atan2(p2[1] - cy_mm, p2[0] - cx_mm))
            direction = 1 if ((ma - sa) % 360.0) < ((ea - sa) % 360.0) else -1
            ent = {
                "type": "arc_slot",
                "name": name,
                "center": [cx_mm, cy_mm],
                "arc_radius": arc_r,
                "start_angle": sa,
                "end_angle": ea,
                "dir": direction,
                "slot_radius": float(prim["width"]) * 500.0,
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "ellipse":
            cx, cy = float(prim["cx"]), float(prim["cy"])
            dx1, dy1 = float(prim["x1"]) - cx, float(prim["y1"]) - cy
            dx2, dy2 = float(prim["x2"]) - cx, float(prim["y2"]) - cy
            rx_mm = math.hypot(dx1, dy1) * 1000.0
            ry_mm = math.hypot(dx2, dy2) * 1000.0
            if rx_mm <= 1e-9 or ry_mm <= 1e-9:
                gaps.append(
                    {
                        "code": "GAP_DEGENERATE_ELLIPSE",
                        "node_id": node_id,
                        "path": f"profile[{idx}]",
                        "message": f"Ellipse '{name}' has zero semi-axis length.",
                        "hint": "Provide distinct center, major-axis, and minor-axis points.",
                    }
                )
                continue
            rot_deg = math.degrees(math.atan2(dy1, dx1))
            ent = {
                "type": "ellipse",
                "name": name,
                "center": pt2_m_to_mm([cx, cy]),
                "x_radius": rx_mm,
                "y_radius": ry_mm,
                "rotation_deg": rot_deg,
            }
            if construction:
                ent["construction"] = True
            entities.append(ent)
            curve_count += 1

        elif kind == "spline":
            is_periodic = prim.get("periodic") is True
            is_closed = prim.get("closed") is True
            # D18 / BUG-380: whenever explicit control_points + knots are supplied, honor the
            # exact NURBS definition (inferring degree from len(knots) - n_cp - 1 when omitted)
            # instead of silently falling back to through_points interpolation of points[].
            has_cp_knots = prim.get("control_points") is not None and (
                prim.get("knots") is not None or is_periodic
            )
            if is_closed and not is_periodic and not isinstance(prim.get("points"), list):
                gaps.append(
                    {
                        "code": "GAP_PERIODIC_SPLINE",
                        "node_id": node_id,
                        "path": f"profile[{idx}]",
                        "message": f"Closed periodic spline '{name}' requires points[] or periodic=true with NURBS control_points/knots.",
                        "hint": "Provide points[] (>= 3 distinct 2D points) or periodic=true with NURBS control_points/knots.",
                    }
                )
                continue
            if has_cp_knots:
                raw_cp = prim["control_points"]
                cp_mm: list[list[float]] = []
                if isinstance(raw_cp, list) and raw_cp and isinstance(raw_cp[0], (list, tuple)):
                    cp_mm = [pt2_m_to_mm(pt) for pt in raw_cp]
                elif isinstance(raw_cp, list) and len(raw_cp) >= 4 and len(raw_cp) % 2 == 0:
                    cp_mm = [
                        pt2_m_to_mm([raw_cp[i], raw_cp[i + 1]]) for i in range(0, len(raw_cp), 2)
                    ]
                knots_list = (
                    [float(k) for k in prim["knots"]]
                    if isinstance(prim.get("knots"), list)
                    and all(
                        isinstance(k, (int, float)) and not isinstance(k, bool)
                        for k in prim["knots"]
                    )
                    else None
                )
                degree_val = (
                    int(prim["degree"])
                    if prim.get("degree") is not None and not isinstance(prim["degree"], bool)
                    else (
                        int(prim["order"]) - 1
                        if isinstance(prim.get("order"), int)
                        and not isinstance(prim["order"], bool)
                        else (
                            len(knots_list) - len(cp_mm) - 1
                            if knots_list is not None and not is_periodic
                            else 0
                        )
                    )
                )
                knot_count_ok = (
                    is_periodic
                    or knots_list is None
                    or len(knots_list) == len(cp_mm) + degree_val + 1
                )
                if not cp_mm or degree_val < 1 or not knot_count_ok:
                    gaps.append(
                        {
                            "code": "GAP_INVALID_NURBS_KNOTS",
                            "node_id": node_id,
                            "path": f"profile[{idx}]",
                            "message": (
                                f"Spline '{name}' NURBS definition inconsistent: {len(cp_mm)} control "
                                f"points, {len(knots_list) if knots_list is not None else None} knots, "
                                f"degree {degree_val}; expected len(knots) = n_ctrl + degree + 1."
                            ),
                            "hint": "Fix control_points/knots lengths or pass explicit degree matching the knots vector; refusing to silently ignore explicit knots.",
                        }
                    )
                    continue
                ent = {
                    "type": "b_spline",
                    "name": name,
                    "degree": degree_val,
                    "control_points": cp_mm,
                    "knots": knots_list,
                }
                if knots_list is None:
                    ent.pop("knots", None)
                if isinstance(prim.get("points"), list):
                    warnings.append(
                        {
                            "code": "NURBS_KNOTS_PREFERRED_OVER_POINTS",
                            "node_id": node_id,
                            "path": f"profile[{idx}]",
                            "message": (
                                f"Spline '{name}' supplied both NURBS control_points/knots and "
                                "points[]; exact NURBS knots/control_points take precedence over "
                                "through_points interpolation."
                            ),
                        }
                    )
                if is_periodic:
                    ent["periodic"] = True
                if isinstance(prim.get("weights"), list):
                    ent["weights"] = [float(w) for w in prim["weights"]]
                if construction:
                    ent["construction"] = True
                entities.append(ent)
                curve_count += 1
            elif isinstance(prim.get("points"), list):
                flat = prim["points"]
                through_mm = [
                    pt2_m_to_mm([flat[i], flat[i + 1]])
                    for i in range(0, len(flat), 2)
                    if is_finite_number(flat[i]) and is_finite_number(flat[i + 1])
                ]
                if is_closed and len(through_mm) >= 3:
                    # RFC-003 P0-A5: closed periodic cubic spline mapped directly to Creo
                    # PRO_2D_SPLINE with PRO_2D_SPLINE_TAN_PERIODIC.
                    if (
                        math.hypot(
                            through_mm[0][0] - through_mm[-1][0],
                            through_mm[0][1] - through_mm[-1][1],
                        )
                        <= 1e-6
                    ):
                        through_mm = through_mm[:-1]
                    ent = {
                        "type": "spline",
                        "name": name,
                        "closed": True,
                        "points": through_mm,
                    }
                    if construction:
                        ent["construction"] = True
                    entities.append(ent)
                    curve_count += 1
                    continue
                if (
                    len(through_mm) >= 3
                    and math.hypot(
                        through_mm[0][0] - through_mm[-1][0],
                        through_mm[0][1] - through_mm[-1][1],
                    )
                    <= 1e-6
                ):
                    warnings.append(
                        {
                            "code": "SPLINE_CLOSED_POINTS_CLAMPED",
                            "node_id": node_id,
                            "path": f"profile[{idx}]",
                            "message": (
                                f"Spline '{name}' repeats its start/end point and is compiled as "
                                "a C0 clamped through_points B-spline rather than a C2 periodic "
                                "closed spline; pass periodic=true with NURBS control_points/knots "
                                "for smooth periodic closure."
                            ),
                        }
                    )
                ent = {
                    "type": "b_spline",
                    "name": name,
                    "through_points": through_mm,
                }
                if construction:
                    ent["construction"] = True
                entities.append(ent)
                curve_count += 1

        elif kind == "point":
            warnings.append(
                {
                    "code": "SKETCH_POINT_SKIPPED",
                    "node_id": node_id,
                    "path": f"profile[{idx}]",
                    "message": f"Auxiliary sketch point '{name}' is omitted from Creo curve entities.",
                }
            )

    if curve_count == 0 and not gaps:
        gaps.append(
            {
                "code": "GAP_UNSUPPORTED_SUBMODE",
                "node_id": node_id,
                "path": "profile",
                "message": "Sketch contains no mappable 2D curve entities.",
                "hint": "Provide at least one curve primitive (line/circle/arc/rectangle/slot/ellipse/spline).",
            }
        )

    return entities, gaps, warnings


# Frozen Phase 8 governance rollback threshold: 1e-6 m = 0.001 mm.
PHASE8_ROLLBACK_TOL_MM = 0.001

_VALID_INTENT_POINT_ROLES = frozenset(
    {
        "whole",
        "start",
        "end",
        "center",
        "mid",
        "left_tangent",
        "right_tangent",
        "top_tangent",
        "bottom_tangent",
    }
)

# Phase 8 two-stage constraint locking priority:
# coincident -> horizontal/vertical -> tangent/parallel/perpendicular
# -> concentric/collinear/symmetric/equal/midpoint/point_on/fix -> driving dimensions
_CONSTRAINT_PRIORITY: dict[str, int] = {
    "coincident": 1,
    "horizontal": 2,
    "vertical": 2,
    "tangent": 3,
    "parallel": 3,
    "perpendicular": 3,
    "concentric": 4,
    "collinear": 4,
    "symmetric": 4,
    "equal": 4,
    "equal_length": 4,
    "equal_radius": 4,
    "midpoint": 4,
    "point_on": 4,
    "fix": 4,
}

_DIM_TYPE_TO_CREO: dict[str, str] = {
    "length": "length",
    "radius": "radius",
    "diameter": "diameter",
    "distance": "distance",
    "horizontal_distance": "horizontal",
    "vertical_distance": "vertical",
    "line_distance": "line_distance",
    "angle": "angle",
}


def _sanitize_dim_label(raw_name: Any, idx: int, used: set[str]) -> str:
    """Normalize an IR dimension name to a valid Creo Label (^[a-z][a-z0-9_]{0,27}$)."""
    if isinstance(raw_name, str) and raw_name.strip():
        cleaned = "".join(
            ch if ch.isalnum() or ch == "_" else "_" for ch in raw_name.strip().lower()
        )
        while "__" in cleaned:
            cleaned = cleaned.replace("__", "_")
        cleaned = cleaned.strip("_")
        if not cleaned or not cleaned[0].isalpha():
            cleaned = f"d_{cleaned}" if cleaned else f"d_{idx + 1}"
    else:
        cleaned = f"d_{idx + 1}"
    base = cleaned[:24]
    cand = base
    suffix = 1
    while cand in used:
        tag = f"_{suffix}"
        cand = f"{base[: 28 - len(tag)]}{tag}"
        suffix += 1
    used.add(cand)
    return cand


def _entity_anchor_mm(ent: dict[str, Any] | None, role: str) -> tuple[float, float] | None:
    if ent is None:
        return (0.0, 0.0)
    etype = ent.get("type")
    if etype == "line":
        s, e = ent.get("start"), ent.get("end")
        if isinstance(s, list) and isinstance(e, list) and len(s) == 2 and len(e) == 2:
            if role == "start":
                return (float(s[0]), float(s[1]))
            if role == "end":
                return (float(e[0]), float(e[1]))
            return (0.5 * (float(s[0]) + float(e[0])), 0.5 * (float(s[1]) + float(e[1])))
    elif etype == "circle":
        c = ent.get("center")
        r = ent.get("radius")
        if isinstance(c, list) and len(c) == 2 and is_finite_number(r):
            cx, cy, rad = float(c[0]), float(c[1]), float(r)
            if role == "left_tangent":
                return (cx - rad, cy)
            if role == "right_tangent":
                return (cx + rad, cy)
            if role == "top_tangent":
                return (cx, cy + rad)
            if role == "bottom_tangent":
                return (cx, cy - rad)
            return (cx, cy)
    elif etype == "arc":
        tp = ent.get("three_points")
        if isinstance(tp, list) and len(tp) == 3:
            if role == "start":
                return (float(tp[0][0]), float(tp[0][1]))
            if role == "end":
                return (float(tp[2][0]), float(tp[2][1]))
            return (float(tp[1][0]), float(tp[1][1]))
        c = ent.get("center")
        if isinstance(c, list) and len(c) == 2:
            return (float(c[0]), float(c[1]))
    elif etype == "point":
        pos = ent.get("position")
        if isinstance(pos, list) and len(pos) == 2:
            return (float(pos[0]), float(pos[1]))
    return None


def _default_dim_position_mm(
    refs: list[dict[str, str]],
    entities_by_name: dict[str, dict[str, Any]],
    dim_idx: int,
) -> list[float]:
    pts: list[tuple[float, float]] = []
    for ref in refs:
        ename = ref["entity"]
        ent = None if ename == "@origin" else entities_by_name.get(ename)
        p = _entity_anchor_mm(ent, ref.get("point", "whole"))
        if p is not None:
            pts.append(p)
    offset = 5.0 + 2.0 * (dim_idx % 5)
    if not pts:
        return [offset, offset]
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    return [mx + offset, my + offset]


def map_sketch_intent(
    node: dict[str, Any],
    entities: list[dict[str, Any]],
    *,
    node_id: str,
    warnings: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Map Phase 8 Layer 1 sketch constraints[] & dimensions[] into Creo SketchOp format.

    Respects:
    - All 9 point roles + ``@origin``;
    - Strict priority ordering (coincident -> H/V -> tangent/parallel/perpendicular
      -> concentric/collinear/symmetric/equal/midpoint/point_on/fix -> dimensions);
    - Never fabricates ``fix`` or approximates unsupported anchors.

    Returns ``(creo_constraints, creo_dimensions, intent_meta)``.
    """
    profile = node.get("profile") if isinstance(node.get("profile"), list) else []
    raw_constraints = node.get("constraints") if isinstance(node.get("constraints"), list) else []
    raw_dimensions = node.get("dimensions") if isinstance(node.get("dimensions"), list) else []

    entities_by_name: dict[str, dict[str, Any]] = {
        str(e["name"]): e
        for e in entities
        if isinstance(e, dict) and isinstance(e.get("name"), str)
    }
    # Map profile index and profile[].eid to Creo entity name (e{idx+1})
    index_to_name: dict[int, str] = {}
    eid_to_name: dict[str, str] = {}
    # Compound primitives (rectangle/slot/arc_slot) expand into multiple sub-segments in Creo
    compound_names: set[str] = set()
    for idx, prim in enumerate(profile):
        if not isinstance(prim, dict):
            continue
        ename = f"e{idx + 1}"
        if ename not in entities_by_name:
            continue
        index_to_name[idx] = ename
        if isinstance(prim.get("eid"), str):
            eid_to_name[prim["eid"]] = ename
        ent_type = entities_by_name[ename].get("type")
        if ent_type in ("rectangle", "slot", "arc_slot", "polyline"):
            compound_names.add(ename)

    # RFC-004 P0-3: materialize virtual_sharp intersections as construction points (PRO_2D_POINT)
    virtual_sharp_by_pair: dict[frozenset[str], str] = {}
    virtual_sharp_failed_pairs: set[frozenset[str]] = set()
    used_entity_names: set[str] = set(entities_by_name.keys())

    def _resolve_virtual_sharp_ref(vs_obj: Any, *, item_label: str) -> str | None:
        if not isinstance(vs_obj, dict):
            return None
        eid1 = vs_obj.get("eid1")
        eid2 = vs_obj.get("eid2")
        if (
            not isinstance(eid1, str)
            or not isinstance(eid2, str)
            or eid1 == eid2
            or eid1 not in eid_to_name
            or eid2 not in eid_to_name
        ):
            warnings.append(
                {
                    "code": "SKETCH_INTENT_VIRTUAL_SHARP_INVALID",
                    "node_id": node_id,
                    "message": f"Rejected virtual_sharp in {item_label}: requires two distinct valid line eids.",
                }
            )
            return None
        n1 = eid_to_name[eid1]
        n2 = eid_to_name[eid2]
        if n1 == n2:
            return None
        pair_key = frozenset((n1, n2))
        if pair_key in virtual_sharp_by_pair:
            return virtual_sharp_by_pair[pair_key]
        if pair_key in virtual_sharp_failed_pairs:
            return None
        e1 = entities_by_name.get(n1, {})
        e2 = entities_by_name.get(n2, {})
        if e1.get("type") != "line" or e2.get("type") != "line":
            virtual_sharp_failed_pairs.add(pair_key)
            warnings.append(
                {
                    "code": "SKETCH_INTENT_VIRTUAL_SHARP_INVALID",
                    "node_id": node_id,
                    "message": f"Rejected virtual_sharp ({eid1}, {eid2}) in {item_label}: both entities must be lines.",
                }
            )
            return None
        s1, t1 = e1["start"], e1["end"]
        s2, t2 = e2["start"], e2["end"]
        dx1, dy1 = float(t1[0]) - float(s1[0]), float(t1[1]) - float(s1[1])
        dx2, dy2 = float(t2[0]) - float(s2[0]), float(t2[1]) - float(s2[1])
        len1 = math.hypot(dx1, dy1)
        len2 = math.hypot(dx2, dy2)
        if len1 <= 1e-9 or len2 <= 1e-9:
            virtual_sharp_failed_pairs.add(pair_key)
            warnings.append(
                {
                    "code": "SKETCH_INTENT_VIRTUAL_SHARP_INVALID",
                    "node_id": node_id,
                    "message": f"Rejected virtual_sharp ({eid1}, {eid2}) in {item_label}: degenerate line.",
                }
            )
            return None
        u1x, u1y = dx1 / len1, dy1 / len1
        u2x, u2y = dx2 / len2, dy2 / len2
        sin_theta = abs(u1x * u2y - u1y * u2x)
        if sin_theta <= 1e-4:
            virtual_sharp_failed_pairs.add(pair_key)
            warnings.append(
                {
                    "code": "SKETCH_INTENT_VIRTUAL_SHARP_PARALLEL",
                    "node_id": node_id,
                    "message": (
                        f"Rejected virtual_sharp ({eid1}, {eid2}) in {item_label}: "
                        f"lines are parallel/collinear (|sin theta|={sin_theta:.3e} <= 1e-4)."
                    ),
                }
            )
            return None
        det = dx1 * dy2 - dy1 * dx2
        rx, ry = float(s2[0]) - float(s1[0]), float(s2[1]) - float(s1[1])
        t_param = (rx * dy2 - ry * dx2) / det
        ix = float(s1[0]) + t_param * dx1
        iy = float(s1[1]) + t_param * dy1
        if not (math.isfinite(ix) and math.isfinite(iy)):
            virtual_sharp_failed_pairs.add(pair_key)
            return None
        vs_idx = 1
        while f"vs_{vs_idx}" in used_entity_names:
            vs_idx += 1
        vs_name = f"vs_{vs_idx}"
        used_entity_names.add(vs_name)
        vs_ent: dict[str, Any] = {
            "type": "point",
            "name": vs_name,
            "position": [ix, iy],
            "construction": True,
            "virtual_sharp_parents": [n1, n2],
        }
        entities.append(vs_ent)
        entities_by_name[vs_name] = vs_ent
        virtual_sharp_by_pair[pair_key] = vs_name
        return vs_name

    def _resolve_item_refs(
        item: dict[str, Any], *, is_constraint: bool, item_label: str = ""
    ) -> list[dict[str, str]] | None:
        raw_refs = item.get("refs")
        if isinstance(raw_refs, list) and raw_refs:
            out_refs: list[dict[str, str]] = []
            for r in raw_refs:
                if not isinstance(r, dict):
                    return None
                if "virtual_sharp" in r:
                    if "eid" in r:
                        return None
                    vs_name = _resolve_virtual_sharp_ref(r["virtual_sharp"], item_label=item_label)
                    if vs_name is None:
                        return None
                    out_refs.append({"entity": vs_name, "point": "whole"})
                    continue
                if not isinstance(r.get("eid"), str):
                    return None
                reid = r["eid"]
                role = str(r.get("point", "whole"))
                if role not in _VALID_INTENT_POINT_ROLES:
                    return None
                if reid == "@origin":
                    out_refs.append({"entity": "@origin", "point": "center"})
                elif reid in eid_to_name:
                    ename = eid_to_name[reid]
                    if ename in compound_names:
                        return None
                    out_refs.append({"entity": ename, "point": role})
                else:
                    return None
            return out_refs
        # Fallback: legacy entity_index* compatibility
        keys = (
            ("entity_index", "entity_index1", "entity_index2")
            if is_constraint
            else ("entity_index", "entity_index2")
        )
        out_refs = []
        for k in keys:
            iv = item.get(k)
            if isinstance(iv, int) and not isinstance(iv, bool) and iv in index_to_name:
                ename = index_to_name[iv]
                if ename in compound_names:
                    return None
                out_refs.append({"entity": ename, "point": "whole"})
        return out_refs if out_refs else None

    prioritized_constraints: list[tuple[int, int, dict[str, Any]]] = []
    constraints_skipped = 0
    for c_idx, con in enumerate(raw_constraints):
        if not isinstance(con, dict):
            constraints_skipped += 1
            continue
        ctype = str(con.get("type") or "")
        prio = _CONSTRAINT_PRIORITY.get(ctype)
        if prio is None:
            constraints_skipped += 1
            continue
        refs = _resolve_item_refs(
            con, is_constraint=True, item_label=f"constraint '{ctype}'[{c_idx}]"
        )
        if not refs:
            constraints_skipped += 1
            warnings.append(
                {
                    "code": "SKETCH_INTENT_REF_UNRESOLVED",
                    "node_id": node_id,
                    "message": f"Skipped constraint '{ctype}' at index {c_idx}: unresolved or compound entity ref.",
                }
            )
            continue

        mapped_type = ctype
        mapped_refs = refs
        if ctype == "concentric" and len(refs) == 2:
            # Exact Creo native representation: center-to-center coincidence
            mapped_type = "coincident"
            mapped_refs = [
                {"entity": refs[0]["entity"], "point": "center"},
                {"entity": refs[1]["entity"], "point": "center"},
            ]
        elif ctype == "equal" and len(refs) == 2:
            e0 = entities_by_name.get(refs[0]["entity"], {})
            e1 = entities_by_name.get(refs[1]["entity"], {})
            if e0.get("type") == "line" and e1.get("type") == "line":
                mapped_type = "equal_length"
            elif e0.get("type") in ("circle", "arc") and e1.get("type") in ("circle", "arc"):
                mapped_type = "equal_radius"
            else:
                constraints_skipped += 1
                continue

        prioritized_constraints.append((prio, c_idx, {"type": mapped_type, "refs": mapped_refs}))

    prioritized_constraints.sort(key=lambda item: (item[0], item[1]))
    creo_constraints = [item[2] for item in prioritized_constraints]

    creo_dimensions: list[dict[str, Any]] = []
    used_dim_names: set[str] = set()
    dimensions_skipped = 0
    for d_idx, dim in enumerate(raw_dimensions):
        if not isinstance(dim, dict):
            dimensions_skipped += 1
            continue
        if dim.get("driving") is False:
            # Reference/driven dimensions are not applied as driving constraints
            dimensions_skipped += 1
            continue
        dtype = str(dim.get("type") or "")
        creo_dtype = _DIM_TYPE_TO_CREO.get(dtype)
        raw_val = dim.get("value")
        if creo_dtype is None or not is_finite_number(raw_val) or float(raw_val) <= 0.0:
            dimensions_skipped += 1
            continue
        refs = _resolve_item_refs(
            dim, is_constraint=False, item_label=f"dimension '{dtype}'[{d_idx}]"
        )
        if not refs:
            dimensions_skipped += 1
            warnings.append(
                {
                    "code": "SKETCH_INTENT_REF_UNRESOLVED",
                    "node_id": node_id,
                    "message": f"Skipped dimension '{dtype}' at index {d_idx}: unresolved or compound entity ref.",
                }
            )
            continue
        if creo_dtype == "angle" and len(refs) == 1:
            creo_dtype = "arc_angle"
        val_creo = (
            math.degrees(float(raw_val))
            if dtype == "angle" or dim.get("unit") == "rad"
            else m_to_mm(float(raw_val))
        )
        pos_raw = dim.get("position")
        if (
            isinstance(pos_raw, list)
            and len(pos_raw) == 2
            and is_finite_number(pos_raw[0])
            and is_finite_number(pos_raw[1])
        ):
            pos_mm = pt2_m_to_mm(pos_raw)
        else:
            pos_mm = _default_dim_position_mm(refs, entities_by_name, d_idx)

        creo_dimensions.append(
            {
                "name": _sanitize_dim_label(dim.get("name"), d_idx, used_dim_names),
                "type": creo_dtype,
                "refs": refs,
                "value": val_creo,
                "position": pos_mm,
            }
        )

    # Remove any virtual_sharp construction points orphaned because all referencing
    # constraints/dimensions were skipped during compilation (e.g. driven dims).
    referenced_entities: set[str] = {
        r["entity"]
        for item in (*creo_constraints, *creo_dimensions)
        for r in item.get("refs", ())
        if isinstance(r, dict) and isinstance(r.get("entity"), str)
    }
    orphan_vs = {name for name in virtual_sharp_by_pair.values() if name not in referenced_entities}
    if orphan_vs:
        entities[:] = [e for e in entities if e.get("name") not in orphan_vs]
        for name in orphan_vs:
            entities_by_name.pop(name, None)
    virtual_sharp_count = len(virtual_sharp_by_pair) - len(orphan_vs)
    summary = node.get("intent_summary") if isinstance(node.get("intent_summary"), dict) else {}
    intent_meta = {
        "node_id": node_id,
        "constraints_source": int(summary.get("source_constraint_count", len(raw_constraints))),
        "constraints_exported": len(raw_constraints),
        "constraints_mapped": len(creo_constraints),
        "constraints_skipped": constraints_skipped,
        "dimensions_source": int(summary.get("source_dimension_count", len(raw_dimensions))),
        "dimensions_exported": len(raw_dimensions),
        "dimensions_mapped": len(creo_dimensions),
        "dimensions_skipped": dimensions_skipped,
        "dropped_external_relations": int(summary.get("dropped_external_relations", 0)),
        "dropped_unsupported_anchors": int(summary.get("dropped_unsupported_anchors", 0)),
        "virtual_sharp_count": virtual_sharp_count,
        "auxiliary_added": max(
            int(summary.get("auxiliary_added", 0)),
            3 * virtual_sharp_count,
        ),
    }
    return creo_constraints, creo_dimensions, intent_meta


def job_intent_metrics(context: dict, manifest: dict) -> dict[str, int]:
    """Join compiler counts to the unpaged native receipts of the same job."""
    if context["job_id"] != manifest.get("job_id"):
        raise ValueError("Sketch intent context belongs to another job")
    metrics = aggregate_design_intent_metrics(None, manifest, sketch_intent_metas=context["metas"])
    metrics.update(context["source"])
    return metrics


def aggregate_design_intent_metrics(
    ir_doc: dict[str, Any] | None,
    job_result: dict[str, Any] | None = None,
    *,
    sketch_intent_metas: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Aggregate Phase 8 ``design_intent_metrics`` across all sketches in an IR/job receipt."""
    sketches_total = 0
    constraints_source = 0
    constraints_exported = 0
    dimensions_source = 0
    dimensions_exported = 0
    dropped_external = 0
    dropped_unsupported = 0

    if isinstance(ir_doc, dict) and isinstance(ir_doc.get("nodes"), list):
        for node in ir_doc["nodes"]:
            if not isinstance(node, dict) or node.get("type") != "sketch":
                continue
            sketches_total += 1
            cs = node.get("constraints") if isinstance(node.get("constraints"), list) else []
            ds = node.get("dimensions") if isinstance(node.get("dimensions"), list) else []
            summary = (
                node.get("intent_summary") if isinstance(node.get("intent_summary"), dict) else {}
            )
            constraints_exported += len(cs)
            dimensions_exported += len(ds)
            constraints_source += int(summary.get("source_constraint_count", len(cs)))
            dimensions_source += int(summary.get("source_dimension_count", len(ds)))
            dropped_external += int(summary.get("dropped_external_relations", 0))
            dropped_unsupported += int(summary.get("dropped_unsupported_anchors", 0))
    elif sketch_intent_metas:
        sketches_total = len(sketch_intent_metas)
        for meta in sketch_intent_metas:
            constraints_source += int(meta.get("constraints_source", 0))
            constraints_exported += int(meta.get("constraints_exported", 0))
            dimensions_source += int(meta.get("dimensions_source", 0))
            dimensions_exported += int(meta.get("dimensions_exported", 0))
            dropped_external += int(meta.get("dropped_external_relations", 0))
            dropped_unsupported += int(meta.get("dropped_unsupported_anchors", 0))

    # Extract native per-sketch rollback sandbox receipts when available
    fully_defined_sketches = 0
    constraints_retained = 0
    constraints_rolled_back = 0
    dimensions_retained = 0
    dimensions_rolled_back = 0
    auxiliary_added = 0
    has_native_receipt = False
    measured_labels: set[str] = set()

    def _consume_ops(ops_list: Any) -> None:
        nonlocal fully_defined_sketches, constraints_retained, constraints_rolled_back
        nonlocal dimensions_retained, dimensions_rolled_back, auxiliary_added, has_native_receipt
        if not isinstance(ops_list, list):
            return
        for item in ops_list:
            if not isinstance(item, dict):
                continue
            receipt = item.get("design_intent_receipt")
            if not isinstance(receipt, dict) or receipt.get("oversize"):
                continue
            has_native_receipt = True
            measured_labels.add(item.get("label", ""))
            if receipt.get("fully_defined") is True:
                fully_defined_sketches += 1
            constraints_retained += int(receipt.get("constraints_retained", 0))
            constraints_rolled_back += int(receipt.get("constraints_rolled_back", 0))
            dimensions_retained += int(receipt.get("dimensions_retained", 0))
            dimensions_rolled_back += int(receipt.get("dimensions_rolled_back", 0))
            auxiliary_added += int(receipt.get("auxiliary_added", 0))

    if isinstance(job_result, dict):
        inner = (
            job_result.get("result") if isinstance(job_result.get("result"), dict) else job_result
        )
        _consume_ops(inner.get("operations"))
        if not has_native_receipt:
            _consume_ops(job_result.get("operations"))

    # Add compile-time skipped items (not sent to native) into rolled_back accounting
    if sketch_intent_metas and has_native_receipt:
        for meta in sketch_intent_metas:
            if meta.get("node_id") and meta["node_id"] not in measured_labels:
                continue
            constraints_rolled_back += int(meta.get("constraints_skipped", 0))
            dimensions_rolled_back += int(meta.get("dimensions_skipped", 0))
    elif sketch_intent_metas:
        auxiliary_added = sum(int(meta.get("auxiliary_added", 0)) for meta in sketch_intent_metas)
    elif isinstance(ir_doc, dict) and isinstance(ir_doc.get("nodes"), list):
        auxiliary_added = sum(
            int((n.get("intent_summary") or {}).get("auxiliary_added", 0))
            for n in ir_doc["nodes"]
            if isinstance(n, dict)
            and n.get("type") == "sketch"
            and isinstance(n.get("intent_summary"), dict)
        )

    return {
        "sketches_total": sketches_total,
        "fully_defined_sketches": fully_defined_sketches,
        "constraints_source": constraints_source,
        "constraints_exported": constraints_exported,
        "constraints_retained": constraints_retained,
        "constraints_rolled_back": constraints_rolled_back,
        "dimensions_source": dimensions_source,
        "dimensions_exported": dimensions_exported,
        "dimensions_retained": dimensions_retained,
        "dimensions_rolled_back": dimensions_rolled_back,
        "dropped_external_relations": dropped_external,
        "dropped_unsupported_anchors": dropped_unsupported,
        "auxiliary_added": auxiliary_added,
    }
