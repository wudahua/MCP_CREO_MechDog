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
