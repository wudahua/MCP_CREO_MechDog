"""FEAT-300: Pure offline geometry & operation helpers for consumer-electronics parting & sculpting.

Provides reusable, zero-hardcoded-ID plan builders verified with PS5 DualSense V7:
1. ``curved_parting_loop_entities``: Smooth symmetric closed parting contour (e.g., U/V-shaped
   dual-tone cheek wrapping around joystick bases) with optional signed outward/inward offset
   for complementary shadow-gap cuts between outer shell and inner core.
2. ``conformal_dish_cut_ops``: Local revolved spherical/parabolic concave dish cutter for
   creating inward ergonomic thumb wells across flat-topped D-pad keys or buttons.
3. ``high_density_circle_ring_entities``: High-segment closed regular N-gon ring loops
   eliminating viewport tessellation faceting on small engraved circle icons (promoted from V6.2).
"""

from __future__ import annotations

import math
import re
from typing import Any

from .profile_diagnostics import validate_solid_profile


def _offset_closed_polyline_xy(
    pts: list[tuple[float, float]], offset_mm: float
) -> list[tuple[float, float]]:
    """Offset a closed CCW/CW 2D polygon outward (positive) or inward (negative) using miter normals.

    Signed area determines winding automatically so ``offset_mm > 0`` always expands the loop
    outward and ``offset_mm < 0`` shrinks it inward.
    """
    n = len(pts)
    if n < 3:
        raise ValueError("closed contour requires at least 3 points")
    if abs(offset_mm) <= 1e-12:
        return list(pts)

    area2 = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area2 += x0 * y1 - x1 * y0
    if abs(area2) <= 1e-9:
        raise ValueError("closed contour is degenerate (zero area)")
    # For CCW (area2 > 0), outward normal of edge (dx, dy) is (dy, -dx).
    # For CW (area2 < 0), outward normal is (-dy, dx).
    sign = 1.0 if area2 > 0.0 else -1.0

    edge_normals: list[tuple[float, float]] = []
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length <= 1e-9:
            raise ValueError(f"degenerate zero-length contour edge at index {i}")
        edge_normals.append((sign * dy / length, -sign * dx / length))

    out: list[tuple[float, float]] = []
    for i in range(n):
        n_prev = edge_normals[(i - 1) % n]
        n_curr = edge_normals[i]
        mx = n_prev[0] + n_curr[0]
        my = n_prev[1] + n_curr[1]
        m_len = math.hypot(mx, my)
        if m_len <= 1e-6:
            nx, ny = n_curr
            scale = offset_mm
        else:
            nx, ny = mx / m_len, my / m_len
            cos_half = max(0.25, nx * n_curr[0] + ny * n_curr[1])
            scale = offset_mm / cos_half
        out.append((pts[i][0] + nx * scale, pts[i][1] + ny * scale))
    return out


def curved_parting_loop_entities(
    prefix: str,
    contour_pts: list[list[float]] | list[tuple[float, float]],
    *,
    offset_mm: float = 0.0,
    round_digits: int = 4,
) -> list[dict[str, Any]]:
    """Convert a closed 2D parting contour into sketch ``line`` entities with optional offset.

    Supports symmetric smooth curves sampled as dense polylines (e.g., U/V cheek wrapping
    around joystick bases) and guarantees closed loop connectivity without zero-length edges.
    """
    if not prefix or not prefix[0].isalpha():
        raise ValueError("prefix must start with a letter")
    if len(contour_pts) < 3:
        raise ValueError("contour_pts must contain at least 3 points")
    pts: list[tuple[float, float]] = []
    for i, raw in enumerate(contour_pts):
        if len(raw) != 2:
            raise ValueError(f"contour_pts[{i}] must be a [x, y] pair")
        x, y = float(raw[0]), float(raw[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(f"contour_pts[{i}] must contain finite numbers")
        if pts and math.hypot(x - pts[-1][0], y - pts[-1][1]) <= 1e-6:
            continue
        pts.append((x, y))
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1e-6:
        pts.pop()
    if len(pts) < 3:
        raise ValueError("contour_pts has fewer than 3 distinct points")

    shifted = _offset_closed_polyline_xy(pts, float(offset_mm))
    rounded = [(round(x, round_digits), round(y, round_digits)) for x, y in shifted]
    n = len(rounded)
    entities: list[dict[str, Any]] = []
    for i in range(n):
        p0 = rounded[i]
        p1 = rounded[(i + 1) % n]
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) <= 1e-6:
            raise ValueError(f"offset contour collapsed edge {i}; reduce |offset_mm|")
        entities.append(
            {
                "name": f"{prefix}_{i}",
                "type": "line",
                "start": [p0[0], p0[1]],
                "end": [p1[0], p1[1]],
            }
        )
    return entities


def symmetric_arc_parting_points(
    right_half_pts: list[list[float]] | list[tuple[float, float]],
    *,
    close_y_top: float,
    close_y_bot: float,
) -> list[list[float]]:
    """Mirror a right-half parting profile (X >= 0, top-to-bottom) into a closed symmetric loop.

    ``right_half_pts`` should progress from near the top midline down to the bottom midline
    with positive X coordinates describing the outer curve (e.g., curving around a joystick).
    """
    if len(right_half_pts) < 2:
        raise ValueError("right_half_pts must contain at least 2 points")
    if not (math.isfinite(close_y_top) and math.isfinite(close_y_bot)):
        raise ValueError("close_y_top and close_y_bot must be finite")
    if close_y_top <= close_y_bot:
        raise ValueError("close_y_top must be greater than close_y_bot")

    rpts: list[list[float]] = []
    for i, raw in enumerate(right_half_pts):
        x, y = float(raw[0]), float(raw[1])
        if not (math.isfinite(x) and math.isfinite(y)) or x <= 0.0:
            raise ValueError(f"right_half_pts[{i}] must have finite x > 0 and finite y")
        rpts.append([round(x, 4), round(y, 4)])

    # Closed CCW loop: top midline -> left wing down -> bottom midline -> right wing up
    loop: list[list[float]] = [[0.0, round(float(close_y_top), 4)]]
    loop.extend([[-p[0], p[1]] for p in rpts])
    loop.append([0.0, round(float(close_y_bot), 4)])
    loop.extend([[p[0], p[1]] for p in reversed(rpts)])
    return loop


def conformal_dish_cut_ops(
    label_prefix: str,
    *,
    center_xy: tuple[float, float] | list[float],
    z_top: float,
    dish_radius_mm: float,
    dish_depth_mm: float,
    outer_clearance_mm: float = 2.0,
) -> list[dict[str, Any]]:
    """Build a revolved spherical-cap cutter creating an inward thumb dish centered at ``center_xy``.

    Useful on flat-topped split D-pad arrows or concave pads so all four keys share a single
    continuous ergonomic curvature sloping down toward the center.
    """
    if not label_prefix or not label_prefix[0].isalpha():
        raise ValueError("label_prefix must start with a letter")
    if len(center_xy) != 2:
        raise ValueError("center_xy must be a [cx, cy] pair")
    cx, cy = float(center_xy[0]), float(center_xy[1])
    z_t = float(z_top)
    r_d = float(dish_radius_mm)
    d_d = float(dish_depth_mm)
    clr = float(outer_clearance_mm)
    if not all(math.isfinite(v) for v in (cx, cy, z_t, r_d, d_d, clr)):
        raise ValueError("all conformal_dish_cut_ops dimensions must be finite")
    if r_d <= 0.0 or d_d <= 0.0 or clr < 0.0:
        raise ValueError("dish_radius_mm and dish_depth_mm must be > 0 and outer_clearance_mm >= 0")
    if d_d >= r_d:
        raise ValueError("dish_depth_mm must be strictly smaller than dish_radius_mm")

    # Spherical surface whose lowest point at r=0 is z_t - d_d and reaches z_t at r=r_d:
    # R_sphere = (r_d^2 + d_d^2) / (2 * d_d)
    z_floor = z_top - d_d
    z_cap = z_top + max(0.8, clr * 0.5)
    r_outer = r_d + clr
    sk_label = f"{label_prefix}_sk"
    cut_label = f"{label_prefix}_cut"
    knots_4 = [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0]
    # Smooth quadratic-equivalent cubic Bezier dish arc from (cx, z_floor) to (cx + r_d, z_top)
    # horizontal tangent at center (r=0) and gentle upward rise to rim (r=r_d).
    p0 = [round(cx, 4), round(z_floor, 4)]
    p1 = [round(cx + r_d * 0.35, 4), round(z_floor, 4)]
    p2 = [round(cx + r_d * 0.72, 4), round(z_floor + d_d * 0.48, 4)]
    p3 = [round(cx + r_d, 4), round(z_t, 4)]
    return [
        {
            "op": "sketch",
            "label": sk_label,
            "plane": "XZ",
            "offset": round(cy, 4),
            "entities": [
                {
                    "name": "ax",
                    "type": "centerline",
                    "start": [round(cx, 4), round(z_floor - 1.0, 4)],
                    "end": [round(cx, 4), round(z_cap + 1.0, 4)],
                },
                {
                    "name": "dish_arc",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [p0, p1, p2, p3],
                    "knots": knots_4,
                },
                {
                    "name": "rim_out",
                    "type": "line",
                    "start": p3,
                    "end": [round(cx + r_outer, 4), round(z_t, 4)],
                },
                {
                    "name": "side_up",
                    "type": "line",
                    "start": [round(cx + r_outer, 4), round(z_t, 4)],
                    "end": [round(cx + r_outer, 4), round(z_cap, 4)],
                },
                {
                    "name": "top_in",
                    "type": "line",
                    "start": [round(cx + r_outer, 4), round(z_cap, 4)],
                    "end": [round(cx, 4), round(z_cap, 4)],
                },
                {
                    "name": "axis_cl",
                    "type": "line",
                    "start": [round(cx, 4), round(z_cap, 4)],
                    "end": p0,
                },
            ],
        },
        {
            "op": "revolve",
            "label": cut_label,
            "sketch": sk_label,
            "angle": 360.0,
            "mode": "cut",
        },
    ]


def high_density_circle_ring_entities(
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    *,
    segments: int = 48,
    outer_prefix: str = "co",
    inner_prefix: str = "ci",
) -> list[dict[str, Any]]:
    """Build concentric regular N-gon ring loops to avoid low-tessellation circle faceting."""
    if not all(math.isfinite(float(v)) for v in (cx, cy, outer_r, inner_r)):
        raise ValueError("ring center and radii must be finite")
    if inner_r <= 0.0 or outer_r <= inner_r:
        raise ValueError("ring radii must satisfy outer_r > inner_r > 0")
    if isinstance(segments, bool) or not isinstance(segments, int) or segments < 16:
        raise ValueError("segments must be an integer >= 16")

    def _loop(radius: float, prefix: str) -> list[dict[str, Any]]:
        pts = [
            [
                round(cx + radius * math.cos(2.0 * math.pi * i / segments), 6),
                round(cy + radius * math.sin(2.0 * math.pi * i / segments), 6),
            ]
            for i in range(segments)
        ]
        return [
            {
                "name": f"{prefix}{i}",
                "type": "line",
                "start": pts[i],
                "end": pts[(i + 1) % segments],
            }
            for i in range(segments)
        ]

    return _loop(float(outer_r), outer_prefix) + _loop(float(inner_r), inner_prefix)


__all__ = [
    "rounded_polygon_entities",
    "complementary_dual_tone_cut_ops",
    "conformal_bay_and_cap_entities",
    "conformal_dish_cut_ops",
    "curved_parting_loop_entities",
    "high_density_circle_ring_entities",
    "symmetric_arc_parting_points",
]


def _number(value: float) -> float:
    if type(value) not in (int, float) or abs(value) > 1e9 or not math.isfinite(value):
        raise ValueError("expected finite numeric millimetres within ±1e9")
    return float(value)


def _closed(entities: list[dict], count: int = 1) -> None:
    report = validate_solid_profile(entities, dimensioning="coordinates")
    if report["analysis"] != "complete" or report["closed_contour_count"] != count:
        raise ValueError("invalid, collapsed or intersecting parting contour")


def rounded_polygon_entities(
    prefix: str,
    vertices: list,
    corner_radii: float | list[float],
    *,
    offset_mm: float = 0.0,
    arc_segments: int = 8,
) -> list[dict]:
    """Closed tangent lines and analytic arcs. Positive offsets expand either winding.

    arc_segments bounds angular sampling for the secondary chord-loop check.
    Supply each vertex once. Zero radius leaves a sharp miter.
    """
    if not isinstance(prefix, str) or not re.fullmatch("[a-z][a-z0-9_]{0,17}", prefix):
        raise ValueError("invalid sketch prefix")
    if type(arc_segments) is not int or not 2 <= arc_segments <= 64:
        raise ValueError("arc_segments must be an integer in [2,64]")
    if not isinstance(vertices, (list, tuple)) or not 3 <= len(vertices) <= 128:
        raise ValueError("expected 3..128 vertices")
    pts = []
    for point in vertices:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("expected XY pairs")
        pts.append(complex(*map(_number, point)))
    n = len(pts)
    radii = corner_radii if isinstance(corner_radii, list) else [corner_radii] * n
    if len(radii) != n or any(_number(r) < 0 for r in radii):
        raise ValueError("one nonnegative radius per vertex required")
    offset = _number(offset_mm)
    if offset:
        rounded_polygon_entities(prefix, vertices, radii, arc_segments=arc_segments)

    def angle_deg(vector):
        return math.degrees(math.atan2(vector.imag, vector.real))

    def xy(z):
        return [z.real, z.imag]

    def cross(a, b):
        return (a.conjugate() * b).imag

    def check_loop(loop):
        _closed(curved_parting_loop_entities(prefix, [xy(z) for z in loop], round_digits=8))

    edges = [pts[(i + 1) % n] - z for i, z in enumerate(pts)]
    if any(abs(e) < 1e-5 for e in edges):
        raise ValueError("repeated vertex")
    check_loop(pts)
    winding = 1 if sum(cross(z, e) for z, e in zip(pts, edges, strict=True)) > 0 else -1
    units = [e / abs(e) for e in edges]
    corners = []
    samples = []
    for i, z in enumerate(pts):
        a, b = units[i - 1], units[i]
        turn = math.atan2(cross(a, b), (a.conjugate() * b).real)
        if abs(math.sin(turn)) < 1e-6:
            raise ValueError("collinear corner")
        direction = 1 if turn > 0 else -1
        radius = radii[i]
        tangent = radius * abs(math.tan(turn / 2))
        center = z - tangent * a + 1j * direction * radius * a
        if radius:
            r = radius + offset * winding * direction
            if r < 1e-5:
                raise ValueError("offset collapses fillet")
            start = center - 1j * direction * r * a
            end = center - 1j * direction * r * b
            for j in range(arc_segments):
                angle = turn * j / arc_segments
                samples.append(
                    center + (start - center) * complex(math.cos(angle), math.sin(angle))
                )
        else:
            start = end = z - 1j * winding * offset * (a + b) / (1 + (a.conjugate() * b).real)
        samples.append(end)
        corners.append((start, end, center, direction, tangent))
    result = []
    for i, (start, end, center, direction, tangent) in enumerate(corners):
        following = corners[(i + 1) % n]
        if (
            tangent + following[4] >= abs(edges[i]) - 1e-5
            or ((following[0] - end) * units[i].conjugate()).real < 1e-5
        ):
            raise ValueError("fillets overlap or offset reverses an edge")
        if tangent:
            result.append(
                dict(
                    name=f"{prefix}_a{i}",
                    type="arc",
                    start_angle=angle_deg(start - center),
                    end_angle=angle_deg(end - center),
                    radius=abs(start - center),
                    center=xy(center),
                    dir=direction,
                )
            )
        result.append(dict(name=f"{prefix}_l{i}", type="line", start=xy(end), end=xy(following[0])))
    if len(samples) > 1024:
        raise ValueError("excessive chord validation samples")
    check_loop(samples)
    _closed(result)
    return result


def complementary_dual_tone_cut_ops(
    prefix: str,
    vertices: list,
    *,
    gap_mm: float,
    corner_radii: float | list[float] = 0.0,
    z_top_mm: float,
    z_bottom_mm: float,
) -> tuple[list[dict], list[dict]]:
    """Return outside shell and inside core XY cuts for copies spanning the same Z range."""
    gap = _number(gap_mm)
    depth = _number(z_top_mm) - _number(z_bottom_mm)
    if gap <= 0 or depth <= 0:
        raise ValueError("positive gap and descending Z range required")

    def cut(tag, shift):
        entities = rounded_polygon_entities(prefix, vertices, corner_radii, offset_mm=shift)
        label = f"{prefix}_{tag}"
        op = dict(
            op="extrude",
            label=label,
            sketch=label + "_sk",
            mode="cut",
            direction="negative",
            depth=depth,
        )
        if tag == "core":
            op["cut_side"] = "outside"
        return [
            dict(
                op="sketch",
                label=label + "_sk",
                plane="XY",
                offset=z_top_mm,
                entities=entities,
                dimensioning="coordinates",
            ),
            op,
        ]

    shell, core = cut("shell", gap / 2), cut("core", -gap / 2)
    # Check both loops together, including the concave necks.
    _closed(
        [
            {**e, "name": f"loop{i}"}
            for i, e in enumerate(shell[0]["entities"] + core[0]["entities"])
        ],
        2,
    )
    return shell, core


def conformal_bay_and_cap_entities(
    prefix: str, outer_arc_points: list, *, clearance_mm: float, corner_radii: float | list[float]
) -> tuple[list[dict], list[dict]]:
    """Closed shoulder polygon including its return edge. Inset cap shares fillet centres."""
    if _number(clearance_mm) <= 0:
        raise ValueError("positive clearance required")
    bay = rounded_polygon_entities(prefix, outer_arc_points, corner_radii)
    cap = rounded_polygon_entities(prefix, outer_arc_points, corner_radii, offset_mm=-clearance_mm)
    _closed([{**e, "name": f"loop{i}"} for i, e in enumerate(bay + cap)], 2)
    return bay, cap
