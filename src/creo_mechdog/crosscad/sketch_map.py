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
            if prim.get("closed") is True and not is_periodic:
                gaps.append(
                    {
                        "code": "GAP_PERIODIC_SPLINE",
                        "node_id": node_id,
                        "path": f"profile[{idx}]",
                        "message": f"Closed periodic spline '{name}' is not supported in v1.",
                        "hint": "Split into open clamped B-spline segments, or pass periodic=true with NURBS control_points/knots.",
                    }
                )
                continue
            has_deg_or_order = prim.get("degree") is not None or (
                isinstance(prim.get("order"), int)
                and not isinstance(prim.get("order"), bool)
                and prim["order"] >= 2
            )
            # D18: prefer exact NURBS triplet whenever present (accepts degree or SW order=degree+1).
            if (
                prim.get("control_points") is not None
                and prim.get("knots") is not None
                and has_deg_or_order
            ):
                raw_cp = prim["control_points"]
                cp_mm: list[list[float]] = []
                if isinstance(raw_cp, list) and raw_cp and isinstance(raw_cp[0], (list, tuple)):
                    cp_mm = [pt2_m_to_mm(pt) for pt in raw_cp]
                elif isinstance(raw_cp, list) and len(raw_cp) >= 4 and len(raw_cp) % 2 == 0:
                    cp_mm = [
                        pt2_m_to_mm([raw_cp[i], raw_cp[i + 1]]) for i in range(0, len(raw_cp), 2)
                    ]
                degree_val = (
                    int(prim["degree"])
                    if prim.get("degree") is not None
                    else int(prim["order"]) - 1
                )
                ent = {
                    "type": "b_spline",
                    "name": name,
                    "degree": degree_val,
                    "control_points": cp_mm,
                    "knots": [float(k) for k in prim["knots"]],
                }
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
