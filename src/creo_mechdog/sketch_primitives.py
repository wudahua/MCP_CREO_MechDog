"""Deterministic expansion of high-level sketch primitives (FEAT-106 / FEAT-138).

``rounded_rectangle``, ``slot``, ``polygon``, and rotated ``ellipse`` expand into
exact closed sequences of native ``line``, ``arc``, or rational ``b_spline``
entities so every downstream validator, diagnostic, coordinate solver, and Creo
native worker consumes standard entities with zero topology ambiguity.

This module also provides pure-Python chord-length global B-spline interpolation
(:func:`interpolate_bspline_through_points`, Piegl & Tiller Algorithm A9.1) so
``BSpline(through_points=...)`` converts exact 2D interpolant points into
clamped NURBS control points and knots.
"""

from __future__ import annotations

import math
from typing import Any


def _find_span(n: int, degree: int, u: float, knots: list[float]) -> int:
    """Knot span index for parameter ``u`` in clamped knot vector ``knots``."""
    if u >= knots[n + 1]:
        return n
    if u <= knots[degree]:
        return degree
    low = degree
    high = n + 1
    mid = (low + high) // 2
    while u < knots[mid] or u >= knots[mid + 1]:
        if u < knots[mid]:
            high = mid
        else:
            low = mid
        mid = (low + high) // 2
    return mid


def _basis_funs(span: int, u: float, degree: int, knots: list[float]) -> list[float]:
    """Non-vanishing B-spline basis functions N_{span-p,p}(u) .. N_{span,p}(u)."""
    basis = [0.0] * (degree + 1)
    left = [0.0] * (degree + 1)
    right = [0.0] * (degree + 1)
    basis[0] = 1.0
    for j in range(1, degree + 1):
        left[j] = u - knots[span + 1 - j]
        right[j] = knots[span + j] - u
        saved = 0.0
        for r in range(j):
            denom = right[r + 1] + left[j - r]
            temp = basis[r] / denom if abs(denom) > 0.0 else 0.0
            basis[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        basis[j] = saved
    return basis


def _solve_linear_system(matrix: list[list[float]], rhs: list[list[float]]) -> list[list[float]]:
    """Gaussian elimination with partial pivoting for small/medium (<=200) systems."""
    n = len(matrix)
    m = len(rhs[0])
    a = [row[:] for row in matrix]
    b = [row[:] for row in rhs]
    for col in range(n):
        pivot_row = col
        pivot_val = abs(a[col][col])
        for row in range(col + 1, n):
            val = abs(a[row][col])
            if val > pivot_val:
                pivot_val = val
                pivot_row = row
        if pivot_val <= 1e-15:
            raise ValueError(
                "B-spline interpolation matrix is singular; check for duplicate points"
            )
        if pivot_row != col:
            a[col], a[pivot_row] = a[pivot_row], a[col]
            b[col], b[pivot_row] = b[pivot_row], b[col]
        pivot = a[col][col]
        for row in range(col + 1, n):
            factor = a[row][col]
            if factor == 0.0:
                continue
            factor /= pivot
            a[row][col] = 0.0
            for k in range(col + 1, n):
                a[row][k] -= factor * a[col][k]
            for c in range(m):
                b[row][c] -= factor * b[col][c]
    x = [[0.0] * m for _ in range(n)]
    for row in range(n - 1, -1, -1):
        diag = a[row][row]
        for c in range(m):
            acc = b[row][c]
            for k in range(row + 1, n):
                acc -= a[row][k] * x[k][c]
            x[row][c] = acc / diag
    return x


def interpolate_bspline_through_points(
    through_points: list[list[float]],
    degree: int = 3,
    parametrization: str = "centripetal",
    start_tangent: list[float] | None = None,
    end_tangent: list[float] | None = None,
) -> tuple[list[list[float]], list[float]]:
    """Global B-spline interpolation (Piegl & Tiller Algorithm A9.1 / §9.2.2).

    Supports ``parametrization="centripetal"`` (default, alpha=0.5 — prevents
    oscillation/overshoot on sharply varying chord lengths, FEAT-156),
    ``parametrization="chord"`` (alpha=1.0), and ``parametrization="uniform"``
    (equal parameter spacing, FEAT-161).

    FEAT-169: optional 2D ``start_tangent`` and/or ``end_tangent`` direction
    vectors clamp the endpoint first derivatives (Piegl & Tiller §9.2.2). Each
    tangent adds one control point, so 3 ``through_points`` with both tangents
    support ``degree=3`` (5 control points). Tangent vectors are normalized and
    scaled by total chord length to match the [0, 1] parameter speed.

    Returns ``(control_points, knots)`` for a clamped B-spline of ``degree``
    that passes through every point in ``through_points`` with sub-nanometre
    residual.
    """
    if parametrization not in ("centripetal", "chord", "uniform"):
        raise ValueError(
            "b_spline parametrization must be 'centripetal', 'chord', or 'uniform' "
            f"(got {parametrization!r})"
        )
    count = len(through_points)
    if count < 2:
        raise ValueError("b_spline through_points needs at least 2 points")
    has_start = start_tangent is not None
    has_end = end_tangent is not None
    n_ctrl = count + int(has_start) + int(has_end)
    if (has_start or has_end) and degree < 2:
        raise ValueError("b_spline start_tangent/end_tangent require degree >= 2")
    if degree < 1 or degree >= n_ctrl:
        raise ValueError(
            f"b_spline degree {degree} needs at least {degree + 1} constraints "
            f"(got {count} through_points + {int(has_start) + int(has_end)} end tangents)"
        )
    pts = [[float(p[0]), float(p[1])] for p in through_points]
    raw_chords = [math.dist(pts[i], pts[i + 1]) for i in range(count - 1)]
    total_chord = sum(raw_chords)
    if total_chord <= 1e-12:
        raise ValueError("b_spline through_points have zero total chord length")
    if parametrization == "uniform":
        steps = [1.0] * (count - 1)
    else:
        alpha = 0.5 if parametrization == "centripetal" else 1.0
        steps = [c**alpha for c in raw_chords]
    total_step = sum(steps)
    if total_step <= 1e-12:
        raise ValueError("b_spline through_points have zero total chord length")

    def _scaled_tangent(vec: list[float], label: str) -> list[float]:
        dx, dy = float(vec[0]), float(vec[1])
        mag = math.hypot(dx, dy)
        if not math.isfinite(mag) or mag <= 1e-12:
            raise ValueError(f"b_spline {label} must be a non-zero finite 2D vector")
        return [dx / mag * total_chord, dy / mag * total_chord]

    d_start = _scaled_tangent(start_tangent, "start_tangent") if has_start else None
    d_end = _scaled_tangent(end_tangent, "end_tangent") if has_end else None

    params = [0.0] * count
    acc = 0.0
    for i, seg in enumerate(steps[:-1], start=1):
        acc += seg
        params[i] = acc / total_step
    params[-1] = 1.0

    # Averaged interior knots (Piegl & Tiller eq. 9.8 / §9.2.2)
    aug_params = ([0.0] if has_start else []) + params + ([1.0] if has_end else [])
    knots = [0.0] * (degree + 1)
    for j in range(1, n_ctrl - degree):
        knots.append(sum(aug_params[j : j + degree]) / degree)
    knots.extend([1.0] * (degree + 1))

    n = n_ctrl - 1
    matrix = [[0.0] * n_ctrl for _ in range(n_ctrl)]
    rhs: list[list[float]] = [[0.0, 0.0] for _ in range(n_ctrl)]

    # Row 0: P_0 = Q_0
    matrix[0][0] = 1.0
    rhs[0] = pts[0]
    row = 1
    if has_start and d_start is not None:
        # C'(0) = (p / U_{p+1}) * (P_1 - P_0) = D_0
        scale = knots[degree + 1] / degree
        matrix[row][0] = -1.0
        matrix[row][1] = 1.0
        rhs[row] = [scale * d_start[0], scale * d_start[1]]
        row += 1
    for i in range(1, count - 1):
        u = params[i]
        span = _find_span(n, degree, u, knots)
        basis = _basis_funs(span, u, degree, knots)
        for j in range(degree + 1):
            matrix[row][span - degree + j] = basis[j]
        rhs[row] = pts[i]
        row += 1
    if has_end and d_end is not None:
        # C'(1) = (p / (1 - U_{n_ctrl - 1})) * (P_{n} - P_{n-1}) = D_m
        scale = (1.0 - knots[n_ctrl - 1]) / degree
        matrix[row][n - 1] = -1.0
        matrix[row][n] = 1.0
        rhs[row] = [scale * d_end[0], scale * d_end[1]]
        row += 1
    # Last row: P_n = Q_m
    matrix[row][n] = 1.0
    rhs[row] = pts[-1]

    control_points = _solve_linear_system(matrix, rhs)
    return control_points, knots


def bspline_fit_and_fairness(
    control_points: list[list[float]],
    knots: list[float],
    degree: int,
    *,
    through_points: list[list[float]] | None = None,
    parametrization: str | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Compute interpolation fit residual and control-polygon fairness metrics (FEAT-156)."""
    fit: dict[str, Any] | None = None
    if through_points and len(through_points) >= 2:
        pts = [[float(p[0]), float(p[1])] for p in through_points]
        param_mode = parametrization or "centripetal"
        if param_mode == "uniform":
            steps = [1.0] * (len(pts) - 1)
        else:
            alpha = 0.5 if param_mode == "centripetal" else 1.0
            steps = [math.dist(pts[i], pts[i + 1]) ** alpha for i in range(len(pts) - 1)]
        total_step = sum(steps) or 1.0
        params = [0.0] * len(pts)
        acc = 0.0
        for i, seg in enumerate(steps[:-1], start=1):
            acc += seg
            params[i] = acc / total_step
        params[-1] = 1.0
        residuals = [
            math.dist(evaluate_bspline(control_points, knots, degree, u), pt)
            for u, pt in zip(params, pts)
        ]
        max_res = max(residuals, default=0.0)
        rms_res = math.sqrt(sum(r * r for r in residuals) / len(residuals)) if residuals else 0.0
        fit = {
            "method": "global_interpolation",
            "parametrization": parametrization or "centripetal",
            "point_count": len(pts),
            "max_residual_mm": max_res,
            "rms_mm": rms_res,
        }

    # Reference points for bounding-box excursion: through_points if available,
    # otherwise densely sampled curve points on [knots[degree], knots[n+1]].
    if through_points and len(through_points) >= 2:
        ref_pts = [[float(p[0]), float(p[1])] for p in through_points]
    else:
        u0 = float(knots[degree])
        u1 = float(knots[len(control_points)])
        sample_count = max(16, len(control_points) * 4)
        ref_pts = [
            evaluate_bspline(
                control_points,
                knots,
                degree,
                u0 + (u1 - u0) * (k / sample_count),
            )
            for k in range(sample_count + 1)
        ]
    xs = [p[0] for p in ref_pts]
    ys = [p[1] for p in ref_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span = math.hypot(max_x - min_x, max_y - min_y)

    max_overshoot = 0.0
    for cp in control_points:
        dx = max(0.0, min_x - cp[0], cp[0] - max_x)
        dy = max(0.0, min_y - cp[1], cp[1] - max_y)
        max_overshoot = max(max_overshoot, math.hypot(dx, dy))

    # FEAT-169: measure actual evaluated curve overshoot (not just control polygon)
    # so valid tangent-clamped curves whose control points naturally sit outside the
    # chord box do not trigger false-positive BSPLINE_FAIRNESS_WARNING.
    u0 = float(knots[degree])
    u1 = float(knots[len(control_points)])
    eval_samples = max(32, len(control_points) * 8)
    curve_overshoot = 0.0
    for k in range(eval_samples + 1):
        pt = evaluate_bspline(
            control_points,
            knots,
            degree,
            u0 + (u1 - u0) * (k / eval_samples),
        )
        dx = max(0.0, min_x - pt[0], pt[0] - max_x)
        dy = max(0.0, min_y - pt[1], pt[1] - max_y)
        curve_overshoot = max(curve_overshoot, math.hypot(dx, dy))

    sign_changes = 0
    prev_sign = 0
    for i in range(len(control_points) - 2):
        ax, ay = control_points[i]
        bx, by = control_points[i + 1]
        cx, cy = control_points[i + 2]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) <= 1e-9:
            continue
        cur_sign = 1 if cross > 0 else -1
        if prev_sign != 0 and cur_sign != prev_sign:
            sign_changes += 1
        prev_sign = cur_sign

    fairness = {
        "max_control_polygon_excursion_mm": round(max_overshoot, 6),
        "bbox_overshoot_mm": round(max_overshoot, 6),
        "curve_overshoot_mm": round(curve_overshoot, 6),
        "reference_span_mm": round(span, 6),
        "sign_changes": sign_changes,
        "overshoot_warning": bool(
            curve_overshoot > 0.25 and (span <= 1e-9 or curve_overshoot > 0.05 * span)
        ),
    }
    return fit, fairness


def evaluate_bspline(
    control_points: list[list[float]], knots: list[float], degree: int, u: float
) -> list[float]:
    """Evaluate a non-rational clamped B-spline at parameter ``u``."""
    n = len(control_points) - 1
    span = _find_span(n, degree, u, knots)
    basis = _basis_funs(span, u, degree, knots)
    x = 0.0
    y = 0.0
    for j in range(degree + 1):
        pt = control_points[span - degree + j]
        x += basis[j] * pt[0]
        y += basis[j] * pt[1]
    return [x, y]


def is_rotated_ellipse(entity: dict[str, Any]) -> bool:
    """True when an ellipse dict has a non-axis-aligned rotation_deg."""
    rot = float(entity.get("rotation_deg") or 0.0)
    rem = abs(rot % 180.0)
    return rem > 1e-9 and abs(rem - 180.0) > 1e-9


def expand_polygon(entity: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand a regular polygon dict into ``sides`` CCW line entities (FEAT-138)."""
    name = entity["name"]
    cx, cy = float(entity["center"][0]), float(entity["center"][1])
    radius = float(entity["radius"])
    sides = int(entity["sides"])
    inscribed = bool(entity.get("inscribed", True))
    rotation_deg = float(entity.get("rotation_deg", 0.0))
    construction = bool(entity.get("construction", False))

    r_eff = radius if inscribed else radius / math.cos(math.pi / sides)
    base_rad = math.radians(rotation_deg)
    vertices = [
        [
            cx + r_eff * math.cos(base_rad + 2.0 * math.pi * i / sides),
            cy + r_eff * math.sin(base_rad + 2.0 * math.pi * i / sides),
        ]
        for i in range(sides)
    ]
    return [
        {
            "type": "line",
            "name": f"{name}_{i}",
            "start": vertices[i],
            "end": vertices[(i + 1) % sides],
            "construction": construction,
        }
        for i in range(sides)
    ]


def expand_rotated_ellipse(entity: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand a rotated ellipse into 4 non-rational cubic B-spline quarter-arcs (FEAT-138).

    Each quarter-arc interpolates 17 exact points on the rotated ellipse via
    :func:`interpolate_bspline_through_points` (max normalized radial error
    ~1e-5, volume error < 1e-6), avoiding Creo ``Pro2dBSplinedef`` rational
    homogeneous-weight scaling ambiguity across SDK versions.
    """
    name = entity["name"]
    cx, cy = float(entity["center"][0]), float(entity["center"][1])
    a = float(entity["x_radius"])
    b = float(entity["y_radius"])
    rad = math.radians(float(entity.get("rotation_deg", 0.0)))
    cos_t = math.cos(rad)
    sin_t = math.sin(rad)
    construction = bool(entity.get("construction", False))

    def _xform(lx: float, ly: float) -> list[float]:
        return [cx + lx * cos_t - ly * sin_t, cy + lx * sin_t + ly * cos_t]

    samples_per_quad = 16
    arcs: list[dict[str, Any]] = []
    for idx in range(4):
        t0 = idx * math.pi / 2.0
        t1 = (idx + 1) * math.pi / 2.0
        pts = [
            _xform(
                a * math.cos(t0 + (t1 - t0) * k / samples_per_quad),
                b * math.sin(t0 + (t1 - t0) * k / samples_per_quad),
            )
            for k in range(samples_per_quad + 1)
        ]
        ctrl, knots = interpolate_bspline_through_points(pts, degree=3)
        arcs.append(
            {
                "type": "b_spline",
                "name": f"{name}_{idx}",
                "degree": 3,
                "control_points": ctrl,
                "knots": knots,
                "construction": construction,
            }
        )
    return arcs


def expand_rounded_rectangle(entity: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand a rounded_rectangle dict into 8 CCW alternating line/arc entities."""
    name = entity["name"]
    x0, y0 = float(entity["min"][0]), float(entity["min"][1])
    x1, y1 = float(entity["max"][0]), float(entity["max"][1])
    r = float(entity["corner_radius"])
    construction = bool(entity.get("construction", False))

    def _line(idx: int, start: list[float], end: list[float]) -> dict[str, Any]:
        return {
            "type": "line",
            "name": f"{name}_{idx}",
            "start": start,
            "end": end,
            "construction": construction,
        }

    def _arc(idx: int, cx: float, cy: float, start_deg: float, end_deg: float) -> dict[str, Any]:
        return {
            "type": "arc",
            "name": f"{name}_{idx}",
            "center": [cx, cy],
            "radius": r,
            "start_angle": start_deg,
            "end_angle": end_deg,
            "dir": 1,
            "construction": construction,
        }

    return [
        _line(0, [x0 + r, y0], [x1 - r, y0]),
        _arc(1, x1 - r, y0 + r, 270.0, 360.0),
        _line(2, [x1, y0 + r], [x1, y1 - r]),
        _arc(3, x1 - r, y1 - r, 0.0, 90.0),
        _line(4, [x1 - r, y1], [x0 + r, y1]),
        _arc(5, x0 + r, y1 - r, 90.0, 180.0),
        _line(6, [x0, y1 - r], [x0, y0 + r]),
        _arc(7, x0 + r, y0 + r, 180.0, 270.0),
    ]


def expand_slot(entity: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand a capsule/obround slot dict into 4 CCW line/arc entities."""
    name = entity["name"]
    sx, sy = float(entity["start"][0]), float(entity["start"][1])
    ex, ey = float(entity["end"][0]), float(entity["end"][1])
    r = float(entity["radius"])
    construction = bool(entity.get("construction", False))

    dx = ex - sx
    dy = ey - sy
    length = math.hypot(dx, dy)
    if length <= 1e-9:
        raise ValueError("Slot start and end centers must be distinct")
    nx = -dy / length
    ny = dx / length
    theta = math.degrees(math.atan2(dy, dx))

    p0 = [sx - r * nx, sy - r * ny]
    p1 = [ex - r * nx, ey - r * ny]
    p2 = [ex + r * nx, ey + r * ny]
    p3 = [sx + r * nx, sy + r * ny]

    a1_start = (theta - 90.0) % 360.0
    a1_end = (theta + 90.0) % 360.0
    a2_start = (theta + 90.0) % 360.0
    a2_end = (theta + 270.0) % 360.0

    return [
        {
            "type": "line",
            "name": f"{name}_0",
            "start": p0,
            "end": p1,
            "construction": construction,
        },
        {
            "type": "arc",
            "name": f"{name}_1",
            "center": [ex, ey],
            "radius": r,
            "start_angle": a1_start,
            "end_angle": a1_end,
            "dir": 1,
            "construction": construction,
        },
        {
            "type": "line",
            "name": f"{name}_2",
            "start": p2,
            "end": p3,
            "construction": construction,
        },
        {
            "type": "arc",
            "name": f"{name}_3",
            "center": [sx, sy],
            "radius": r,
            "start_angle": a2_start,
            "end_angle": a2_end,
            "dir": 1,
            "construction": construction,
        },
    ]


def expand_arc_slot(entity: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand an arc_slot into 4 exact tangent arc entities with shared endpoints (FEAT-184)."""
    name = entity["name"]
    cx, cy = float(entity["center"][0]), float(entity["center"][1])
    arc_r = float(entity["arc_radius"])
    slot_r = float(entity["slot_radius"])
    a0 = float(entity["start_angle"])
    a1 = float(entity["end_angle"])
    d = int(entity.get("dir", 1))
    construction = bool(entity.get("construction", False))
    if slot_r >= arc_r - 1e-4:
        raise ValueError(
            f"arc_slot '{name}' slot_radius ({slot_r}) must be smaller than arc_radius ({arc_r})"
        )
    r_out = arc_r + slot_r
    r_in = arc_r - slot_r

    def _pt(ox: float, oy: float, rad: float, deg: float) -> list[float]:
        th = math.radians(deg)
        return [ox + rad * math.cos(th), oy + rad * math.sin(th)]

    p_s = _pt(cx, cy, arc_r, a0)
    p_e = _pt(cx, cy, arc_r, a1)
    p_s_out = _pt(cx, cy, r_out, a0)
    p_e_out = _pt(cx, cy, r_out, a1)
    p_e_in = _pt(cx, cy, r_in, a1)
    p_s_in = _pt(cx, cy, r_in, a0)

    # Outer arc sweeps from start -> end with dir=d.
    # End cap sweeps outward from P_e_out -> P_e_in with dir=d (midpoint at a1 + d*90 deg).
    # Inner arc sweeps back from end -> start with dir=-d.
    # Start cap sweeps outward from P_s_in -> P_s_out with dir=d (midpoint at a0 - d*90 deg).
    return [
        {
            "type": "arc",
            "name": f"{name}_0",
            "center": [cx, cy],
            "radius": r_out,
            "start": p_s_out,
            "end": p_e_out,
            "start_angle": a0,
            "end_angle": a1,
            "dir": d,
            "construction": construction,
        },
        {
            "type": "arc",
            "name": f"{name}_1",
            "center": p_e,
            "radius": slot_r,
            "start": p_e_out,
            "end": p_e_in,
            "start_angle": a1,
            "end_angle": (a1 + 180.0) % 360.0,
            "dir": d,
            "construction": construction,
        },
        {
            "type": "arc",
            "name": f"{name}_2",
            "center": [cx, cy],
            "radius": r_in,
            "start": p_e_in,
            "end": p_s_in,
            "start_angle": a1,
            "end_angle": a0,
            "dir": -d,
            "construction": construction,
        },
        {
            "type": "arc",
            "name": f"{name}_3",
            "center": p_s,
            "radius": slot_r,
            "start": p_s_in,
            "end": p_s_out,
            "start_angle": (a0 + 180.0) % 360.0,
            "end_angle": a0,
            "dir": d,
            "construction": construction,
        },
    ]


def _needs_primitive_expansion(entity: Any) -> bool:
    if not isinstance(entity, dict):
        return False
    kind = entity.get("type")
    if kind in ("rounded_rectangle", "slot", "arc_slot", "polygon"):
        return True
    if kind == "ellipse" and "rotation_deg" in entity:
        return True
    return False


def expand_entity_list(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand high-level sketch primitives in-place into native entities."""
    out: list[dict[str, Any]] = []
    for entity in entities:
        kind = entity.get("type")
        if kind == "rounded_rectangle":
            out.extend(expand_rounded_rectangle(entity))
        elif kind == "slot":
            out.extend(expand_slot(entity))
        elif kind == "arc_slot":
            out.extend(expand_arc_slot(entity))
        elif kind == "polygon":
            out.extend(expand_polygon(entity))
        elif kind == "ellipse":
            if is_rotated_ellipse(entity):
                out.extend(expand_rotated_ellipse(entity))
            elif "rotation_deg" in entity:
                cleaned = {k: v for k, v in entity.items() if k != "rotation_deg"}
                out.append(cleaned)
            else:
                out.append(entity)
        else:
            out.append(entity)
    return out


MAX_HELIX_SEGMENTS_PER_CHUNK = 2047


def _rodrigues_rotate(vec: list[float], axis_unit: list[float], angle_rad: float) -> list[float]:
    """Rotate 3D vector ``vec`` around unit axis ``axis_unit`` by ``angle_rad``."""
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)
    kx, ky, kz = axis_unit
    vx, vy, vz = vec
    dot_kv = kx * vx + ky * vy + kz * vz
    cx = ky * vz - kz * vy
    cy = kz * vx - kx * vz
    cz = kx * vy - ky * vx
    return [
        vx * cos_a + cx * sin_a + kx * dot_kv * (1.0 - cos_a),
        vy * cos_a + cy * sin_a + ky * dot_kv * (1.0 - cos_a),
        vz * cos_a + cz * sin_a + kz * dot_kv * (1.0 - cos_a),
    ]


def expand_helical_sweep(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand a helical_sweep op into curve_from_points + native sweep(s).

    BUG-298 / FEAT-174 / FEAT-190 / FEAT-205 / FEAT-206:
    - ``frame_mode="constant_axis"`` (default) attaches a twist-free
      ``pivot_direction`` (``PRO_FRAME_PIVOT_DIR`` + ``PRO_FRAME_CONSTANT``)
      along the helix axis and a ``profile_frame`` with ``u_axis`` = radial
      outward and ``v_axis`` = ``+axis`` so multi-turn threads never twist or
      flip inward.
    - ``frame_mode="constant_normal"`` keeps the section normal parallel to
      ``axis`` via ``PRO_FRAME_CONST_Z_DIR`` + ``PRO_FRAME_MIN`` (no rotation
      around ``axis``).
    - ``frame_mode="constant_normal_follow_axis"`` (FEAT-205) splits the helix
      into ``twist_segments`` phase-continuous ``constant_normal`` sub-sweeps
      whose ``profile_frame`` rotates around ``axis`` to each segment's midpoint
      angle, keeping flat Z-normal end caps while eliminating radial drift.
    - ``start_direction`` (FEAT-206) explicitly sets the 0-deg reference vector
      perpendicular to ``axis`` so reverse axes (e.g. ``[0,0,-1]``) have zero
      handedness ambiguity, and ``helical_sweep`` receipts expose ``local_u_axis``,
      ``local_v_axis``, ``axis_unit``, ``start_point_mm``, and ``end_point_mm``.
    - ``auto_chunk=True`` (default) splits long helices (>2047 segments) into
      phase-continuous chunks instead of silently reducing ``points_per_turn``,
      and attaches ``helical_sweep`` sampling/chord-error metadata to each sweep.
    """
    label = str(op["label"])
    origin = [float(v) for v in op.get("origin", [0.0, 0.0, 0.0])]
    axis_raw = [float(v) for v in op.get("axis", [0.0, 0.0, 1.0])]
    ax_len = math.sqrt(sum(v * v for v in axis_raw))
    if ax_len <= 1e-12:
        raise ValueError("helical_sweep axis must be non-zero")
    w = [v / ax_len for v in axis_raw]
    start_dir_raw = op.get("start_direction")
    if start_dir_raw is not None:
        sd = [float(v) for v in start_dir_raw]
        dot_sw = sd[0] * w[0] + sd[1] * w[1] + sd[2] * w[2]
        u_raw = [sd[i] - dot_sw * w[i] for i in range(3)]
        u_len = math.sqrt(sum(v * v for v in u_raw))
        if u_len <= 1e-9:
            raise ValueError(
                "helical_sweep start_direction must have a non-zero component perpendicular to axis"
            )
    else:
        ref_vec = [1.0, 0.0, 0.0] if abs(w[0]) < 0.9 else [0.0, 1.0, 0.0]
        # u = normalize(ref_vec - dot(ref_vec, w) * w)
        dot_rw = ref_vec[0] * w[0] + ref_vec[1] * w[1] + ref_vec[2] * w[2]
        u_raw = [ref_vec[i] - dot_rw * w[i] for i in range(3)]
        u_len = math.sqrt(sum(v * v for v in u_raw))
    u = [v / u_len for v in u_raw]
    v = [
        w[1] * u[2] - w[2] * u[1],
        w[2] * u[0] - w[0] * u[2],
        w[0] * u[1] - w[1] * u[0],
    ]

    frame_mode = str(op.get("frame_mode", "constant_axis"))
    auto_chunk = bool(op.get("auto_chunk", True))
    explicit_profile_frame = op.get("profile_frame")
    explicit_pivot_dir = op.get("pivot_direction")
    explicit_const_normal_dir = op.get("constant_normal_direction")
    if explicit_const_normal_dir is not None and frame_mode == "constant_axis":
        frame_mode = "constant_normal"
    external_trajectory = op.get("trajectory")

    profile = op.get("profile") or []
    if isinstance(profile, list) and any(_needs_primitive_expansion(e) for e in profile):
        profile = expand_entity_list(profile)

    expanded: list[dict[str, Any]] = []
    pivot_ref: dict[str, Any] | None = None
    if frame_mode in ("constant_axis", "constant_normal", "constant_normal_follow_axis"):
        if abs(w[0]) > 0.999999:
            pivot_ref = {"kind": "datum_plane", "axis": "x"}
        elif abs(w[1]) > 0.999999:
            pivot_ref = {"kind": "datum_plane", "axis": "y"}
        elif abs(w[2]) > 0.999999:
            pivot_ref = {"kind": "datum_plane", "axis": "z"}
        else:
            pts_label = f"{label[:22]}_hp"
            pl_label = f"{label[:22]}_pl"
            scale_ref = max(1.0, float(op.get("radius") or 10.0))
            p0 = list(origin)
            p1 = [origin[i] + scale_ref * u[i] for i in range(3)]
            p2 = [origin[i] + scale_ref * v[i] for i in range(3)]
            expanded.append(
                {
                    "op": "datum_points",
                    "label": pts_label,
                    "points": [
                        {"name": f"{pts_label}_0", "point": p0},
                        {"name": f"{pts_label}_1", "point": p1},
                        {"name": f"{pts_label}_2", "point": p2},
                    ],
                }
            )
            expanded.append(
                {
                    "op": "datum_plane",
                    "label": pl_label,
                    "reference": {
                        "kind": "through_points",
                        "points": [f"{pts_label}_0", f"{pts_label}_1", f"{pts_label}_2"],
                    },
                }
            )
            pivot_ref = {"kind": "datum_feature", "label": pl_label}

    # FEAT-190: when an external trajectory curve (e.g. from curve_from_points)
    # is supplied, pass it directly to sweep without synthesizing a new helix.
    if external_trajectory is not None:
        sweep_op: dict[str, Any] = {
            "op": "sweep",
            "label": label,
            "trajectory": external_trajectory,
            "profile": profile,
            "mode": op.get("mode", "add"),
            "new_body": bool(op.get("new_body", False)),
            "capped": bool(op.get("capped", False)),
            "helical_sweep": {
                "frame_mode": frame_mode,
                "external_trajectory": True,
                "local_u_axis": [round(x, 6) for x in u],
                "local_v_axis": [round(x, 6) for x in v],
                "axis_unit": [round(x, 6) for x in w],
                "chunk_index": 0,
                "chunk_count": 1,
                "truncated": False,
            },
        }
        if frame_mode == "constant_axis" and (
            explicit_pivot_dir is not None or pivot_ref is not None
        ):
            sweep_op["pivot_direction"] = (
                explicit_pivot_dir if explicit_pivot_dir is not None else pivot_ref
            )
            if isinstance(explicit_profile_frame, dict):
                sweep_op["profile_frame"] = explicit_profile_frame
            else:
                start_rad = math.radians(float(op.get("start_angle_deg", 0.0)))
                cos0 = math.cos(start_rad)
                sin0 = math.sin(start_rad)
                radial_out = [
                    cos0 * u[0] + sin0 * v[0],
                    cos0 * u[1] + sin0 * v[1],
                    cos0 * u[2] + sin0 * v[2],
                ]
                sweep_op["profile_frame"] = {"u_axis": radial_out, "v_axis": list(w)}
        elif frame_mode == "constant_normal" and (
            explicit_const_normal_dir is not None or pivot_ref is not None
        ):
            sweep_op["constant_normal_direction"] = (
                explicit_const_normal_dir if explicit_const_normal_dir is not None else pivot_ref
            )
            if isinstance(explicit_profile_frame, dict):
                cn_u = [float(x) for x in explicit_profile_frame["u_axis"]]
                cn_v = [float(x) for x in explicit_profile_frame["v_axis"]]
                pf_source = "explicit"
                sweep_op["profile_frame"] = explicit_profile_frame
            else:
                if abs(w[2]) > 0.999999:
                    cn_u, cn_v = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]
                    pf_source = "world_xy_default"
                else:
                    cn_u, cn_v = list(u), list(v)
                    pf_source = "local_uv_default"
                sweep_op["profile_frame"] = {"u_axis": cn_u, "v_axis": cn_v}
            sweep_op["helical_sweep"]["profile_frame_base_u_axis"] = [round(x, 6) for x in cn_u]
            sweep_op["helical_sweep"]["profile_frame_base_v_axis"] = [round(x, 6) for x in cn_v]
            sweep_op["helical_sweep"]["profile_frame_source"] = pf_source
        elif isinstance(explicit_profile_frame, dict):
            sweep_op["profile_frame"] = explicit_profile_frame
        if op.get("thin") is not None:
            sweep_op["thin"] = float(op["thin"])
        expanded.append(sweep_op)
        return expanded

    radius = float(op["radius"])
    pitch = float(op["pitch"])
    turns = float(op["turns"]) if op.get("turns") is not None else float(op["height"]) / pitch
    start_rad = math.radians(float(op.get("start_angle_deg", 0.0)))
    hand = 1.0 if op.get("handedness", "right") == "right" else -1.0
    pts_per_turn = int(op.get("points_per_turn", 16))

    requested_segments = max(8, int(round(turns * pts_per_turn)))
    if requested_segments <= MAX_HELIX_SEGMENTS_PER_CHUNK:
        chunk_count = 1
        truncated = False
    elif auto_chunk:
        chunk_count = math.ceil(requested_segments / MAX_HELIX_SEGMENTS_PER_CHUNK)
        truncated = False
    else:
        chunk_count = 1
        truncated = True

    is_follow_axis = frame_mode == "constant_normal_follow_axis"
    twist_seg_count = 1
    if is_follow_axis:
        twist_seg_count = (
            int(op["twist_segments"])
            if op.get("twist_segments") is not None
            else max(2, min(16, math.ceil(abs(turns * 360.0) / 8.0)))
        )
        if chunk_count < twist_seg_count:
            chunk_count = twist_seg_count
            truncated = False

    chunk_turns = turns / chunk_count
    chunk_seg_list: list[int] = []
    min_seg_per_chunk = 4 if is_follow_axis else 8
    for c in range(chunk_count):
        if chunk_count == 1:
            seg_c = (
                MAX_HELIX_SEGMENTS_PER_CHUNK
                if truncated
                else max(8, min(MAX_HELIX_SEGMENTS_PER_CHUNK, requested_segments))
            )
        else:
            seg_c = max(
                min_seg_per_chunk,
                min(MAX_HELIX_SEGMENTS_PER_CHUNK, int(round(chunk_turns * pts_per_turn))),
            )
        chunk_seg_list.append(seg_c)

    effective_segments = sum(chunk_seg_list)
    effective_pts_per_turn = effective_segments / turns if turns > 0.0 else float(pts_per_turn)
    estimated_max_chord_error_mm = round(
        radius * (1.0 - math.cos(math.pi / max(effective_pts_per_turn, 2.0))), 6
    )

    # BUG-330: for solid/cut multi-segment constant_normal_follow_axis sweeps,
    # add a tiny axial overlap at internal chunk boundaries (c > 0) so adjacent
    # rotated sub-sweeps are never coplanar-tangent at their seam (which can
    # trigger Creo ProFeatStatus=6 unregenerated on boolean merge). First start
    # (c == 0) and final end (c == chunk_count - 1) remain untouched.
    overlap_turns = 0.0
    if is_follow_axis and chunk_count > 1 and op.get("mode", "add") != "surface" and pitch > 0.0:
        overlap_turns = min(0.015 * chunk_turns, 0.02 / pitch)

    for c, seg_c in enumerate(chunk_seg_list):
        c_overlap = overlap_turns if c > 0 else 0.0
        c_turn_start = c * chunk_turns - c_overlap
        c_turn_span = chunk_turns + c_overlap
        c_start_rad = start_rad + hand * 2.0 * math.pi * c_turn_start
        c_h_start = pitch * c_turn_start
        c_height = pitch * c_turn_span
        points: list[list[float]] = []
        for i in range(seg_c + 1):
            frac = i / seg_c
            theta = c_start_rad + hand * 2.0 * math.pi * c_turn_span * frac
            cos_t = math.cos(theta)
            sin_t = math.sin(theta)
            h = c_h_start + c_height * frac
            points.append(
                [
                    origin[0] + radius * (cos_t * u[0] + sin_t * v[0]) + h * w[0],
                    origin[1] + radius * (cos_t * u[1] + sin_t * v[1]) + h * w[1],
                    origin[2] + radius * (cos_t * u[2] + sin_t * v[2]) + h * w[2],
                ]
            )

        if chunk_count == 1:
            curve_label = f"{label[:23]}_hlx"
            sweep_label = label
        else:
            suffix = f"_c{c}"
            curve_label = f"{label[: max(1, 24 - len(suffix) - 4)]}{suffix}_hlx"
            sweep_label = f"{label[: max(1, 28 - len(suffix))]}{suffix}"

        sweep_op: dict[str, Any] = {
            "op": "sweep",
            "label": sweep_label,
            "trajectory": curve_label,
            "profile": profile,
            "mode": op.get("mode", "add"),
            "new_body": bool(op.get("new_body", False)),
            "capped": bool(op.get("capped", False)),
            "helical_sweep": {
                "frame_mode": frame_mode,
                "local_u_axis": [round(x, 6) for x in u],
                "local_v_axis": [round(x, 6) for x in v],
                "axis_unit": [round(x, 6) for x in w],
                "start_point_mm": [round(x, 6) for x in points[0]],
                "end_point_mm": [round(x, 6) for x in points[-1]],
                "requested_points_per_turn": pts_per_turn,
                "effective_points_per_turn": round(effective_pts_per_turn, 4),
                "requested_segments": requested_segments,
                "effective_segments": effective_segments,
                "chunk_index": c,
                "chunk_count": chunk_count,
                "truncated": truncated,
                "estimated_max_chord_error_mm": estimated_max_chord_error_mm,
            },
        }
        if frame_mode == "constant_axis" and (
            explicit_pivot_dir is not None or pivot_ref is not None
        ):
            cos0 = math.cos(c_start_rad)
            sin0 = math.sin(c_start_rad)
            radial_out = [
                cos0 * u[0] + sin0 * v[0],
                cos0 * u[1] + sin0 * v[1],
                cos0 * u[2] + sin0 * v[2],
            ]
            sweep_op["pivot_direction"] = (
                explicit_pivot_dir if explicit_pivot_dir is not None else pivot_ref
            )
            sweep_op["profile_frame"] = (
                explicit_profile_frame
                if isinstance(explicit_profile_frame, dict)
                else {
                    "u_axis": radial_out,
                    "v_axis": list(w),
                }
            )
        elif frame_mode == "constant_normal_follow_axis" and (
            explicit_const_normal_dir is not None or pivot_ref is not None
        ):
            sweep_op["constant_normal_direction"] = (
                explicit_const_normal_dir if explicit_const_normal_dir is not None else pivot_ref
            )
            if isinstance(explicit_profile_frame, dict):
                base_u = [float(x) for x in explicit_profile_frame["u_axis"]]
                base_v = [float(x) for x in explicit_profile_frame["v_axis"]]
                pf_source = "explicit"
            elif abs(w[2]) > 0.999999:
                base_u, base_v = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]
                pf_source = "world_xy_default"
            else:
                base_u, base_v = list(u), list(v)
                pf_source = "local_uv_default"
            mid_turn = (c + 0.5) * chunk_turns
            delta_theta_mid = hand * 2.0 * math.pi * mid_turn
            rot_u = _rodrigues_rotate(base_u, w, delta_theta_mid)
            rot_v = _rodrigues_rotate(base_v, w, delta_theta_mid)
            sweep_op["profile_frame"] = {
                "u_axis": rot_u,
                "v_axis": rot_v,
            }
            sweep_op["helical_sweep"]["profile_frame_base_u_axis"] = [round(x, 6) for x in base_u]
            sweep_op["helical_sweep"]["profile_frame_base_v_axis"] = [round(x, 6) for x in base_v]
            sweep_op["helical_sweep"]["profile_frame_source"] = pf_source
            sweep_op["helical_sweep"]["twist_segment_index"] = c
            sweep_op["helical_sweep"]["twist_segment_count"] = chunk_count
            sweep_op["helical_sweep"]["twist_midpoint_deg"] = round(
                math.degrees(delta_theta_mid), 4
            )
            sweep_op["helical_sweep"]["max_angular_deviation_deg"] = round(
                abs(turns * 360.0) / (2.0 * chunk_count), 4
            )
            if c_overlap > 0.0:
                sweep_op["helical_sweep"]["segment_overlap_mm"] = round(abs(c_overlap * pitch), 6)
        elif frame_mode == "constant_normal" and (
            explicit_const_normal_dir is not None or pivot_ref is not None
        ):
            sweep_op["constant_normal_direction"] = (
                explicit_const_normal_dir if explicit_const_normal_dir is not None else pivot_ref
            )
            if isinstance(explicit_profile_frame, dict):
                cn_u = [float(x) for x in explicit_profile_frame["u_axis"]]
                cn_v = [float(x) for x in explicit_profile_frame["v_axis"]]
                pf_source = "explicit"
                sweep_op["profile_frame"] = explicit_profile_frame
            else:
                if abs(w[2]) > 0.999999:
                    cn_u, cn_v = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]
                    pf_source = "world_xy_default"
                else:
                    cn_u, cn_v = list(u), list(v)
                    pf_source = "local_uv_default"
                sweep_op["profile_frame"] = {
                    "u_axis": cn_u,
                    "v_axis": cn_v,
                }
            sweep_op["helical_sweep"]["profile_frame_base_u_axis"] = [round(x, 6) for x in cn_u]
            sweep_op["helical_sweep"]["profile_frame_base_v_axis"] = [round(x, 6) for x in cn_v]
            sweep_op["helical_sweep"]["profile_frame_source"] = pf_source
        elif isinstance(explicit_profile_frame, dict):
            sweep_op["profile_frame"] = explicit_profile_frame
        if op.get("thin") is not None:
            sweep_op["thin"] = float(op["thin"])

        expanded.append(
            {
                "op": "curve_from_points",
                "label": curve_label,
                "points": points,
                "closed": False,
            }
        )
        expanded.append(sweep_op)

    return expanded


def _transform_2d_entity(
    entity: dict[str, Any], suffix: str, tx: float, ty: float, angle_rad: float
) -> dict[str, Any]:
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)

    def _pt(p: list[float]) -> list[float]:
        x, y = float(p[0]), float(p[1])
        return [tx + x * cos_a - y * sin_a, ty + x * sin_a + y * cos_a]

    e = {**entity, "name": f"{entity['name']}_{suffix}"}
    kind = e.get("type")
    if kind in ("line", "centerline"):
        e["start"] = _pt(e["start"])
        e["end"] = _pt(e["end"])
    elif kind == "circle":
        e["center"] = _pt(e["center"])
    elif kind == "arc":
        if "center" in e and e.get("center") is not None:
            e["center"] = _pt(e["center"])
            if e.get("start_angle") is not None:
                e["start_angle"] = float(e["start_angle"]) + math.degrees(angle_rad)
            if e.get("end_angle") is not None:
                e["end_angle"] = float(e["end_angle"]) + math.degrees(angle_rad)
        else:
            for key in ("start", "mid", "end"):
                if key in e and e.get(key) is not None:
                    e[key] = _pt(e[key])
    elif kind in ("polyline", "spline"):
        e["points"] = [_pt(p) for p in e["points"]]
    elif kind == "b_spline":
        e["control_points"] = [_pt(p) for p in e["control_points"]]
    elif kind == "rectangle":
        x0, y0 = float(e["min"][0]), float(e["min"][1])
        x1, y1 = float(e["max"][0]), float(e["max"][1])
        return {
            "type": "polyline",
            "name": e["name"],
            "points": [_pt([x0, y0]), _pt([x1, y0]), _pt([x1, y1]), _pt([x0, y1])],
            "closed": True,
            "construction": bool(e.get("construction", False)),
        }
    return e


def _entity_2d_bbox(entity: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """Return 2D AABB (min_x, min_y, max_x, max_y) for an expanded sketch entity, or None if unknown."""
    kind = entity.get("type")
    pts: list[list[float]] = []
    if kind in ("line", "centerline"):
        pts = [entity["start"], entity["end"]]
    elif kind == "circle":
        cx, cy = float(entity["center"][0]), float(entity["center"][1])
        r = float(entity["radius"])
        return (cx - r, cy - r, cx + r, cy + r)
    elif kind == "arc":
        if "center" in entity and entity.get("center") is not None and "radius" in entity:
            cx, cy = float(entity["center"][0]), float(entity["center"][1])
            r = float(entity["radius"])
            return (cx - r, cy - r, cx + r, cy + r)
        for key in ("start", "mid", "end"):
            if key in entity and entity.get(key) is not None:
                pts.append(entity[key])
    elif kind in ("polyline", "spline"):
        pts = list(entity.get("points") or [])
    elif kind == "b_spline":
        pts = list(entity.get("control_points") or [])
    elif kind == "rectangle":
        pts = [entity["min"], entity["max"]]
    else:
        return None
    if not pts:
        return None
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _station_entities_bbox(
    entities: list[dict[str, Any]],
) -> tuple[float, float, float, float] | None:
    boxes: list[tuple[float, float, float, float]] = []
    for ent in entities:
        if ent.get("construction"):
            continue
        box = _entity_2d_bbox(ent)
        if box is None:
            return None
        boxes.append(box)
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _station_bboxes_overlap(
    bboxes: list[tuple[float, float, float, float] | None], tol: float = 1e-5
) -> bool:
    for i, a in enumerate(bboxes):
        if a is None:
            return True
        for b in bboxes[i + 1 :]:
            if b is None:
                return True
            if (
                a[0] <= b[2] + tol
                and b[0] <= a[2] + tol
                and a[1] <= b[3] + tol
                and b[1] <= a[3] + tol
            ):
                return True
    return False


def _vec3_norm(v: list[float]) -> list[float]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n <= 1e-12:
        raise ValueError("Zero-length 3D axis vector in curve_array_extrude plane")
    return [v[0] / n, v[1] / n, v[2] / n]


def _vec3_cross(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _resolve_base_plane_frame(
    plane: str | dict[str, Any], offset: float
) -> tuple[list[float], list[float], list[float], list[float]]:
    """Return (origin, u_axis, v_axis, w_axis) right-handed 3D frame for base plane."""
    if plane == "XY":
        return ([0.0, 0.0, offset], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0])
    if plane == "XZ":
        return ([0.0, offset, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0])
    if plane == "YZ":
        return ([offset, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0])
    if isinstance(plane, dict) and "origin" in plane:
        origin = [float(c) for c in plane["origin"]]
        u_raw = plane.get("u_axis")
        v_raw = plane.get("v_axis")
        n_raw = plane.get("normal")
        if u_raw is not None and v_raw is not None:
            u = _vec3_norm([float(c) for c in u_raw])
            v = _vec3_norm([float(c) for c in v_raw])
            w = _vec3_norm(_vec3_cross(u, v))
        elif n_raw is not None:
            w = _vec3_norm([float(c) for c in n_raw])
            if u_raw is not None:
                u = _vec3_norm([float(c) for c in u_raw])
                v = _vec3_norm(_vec3_cross(w, u))
            elif v_raw is not None:
                v = _vec3_norm([float(c) for c in v_raw])
                u = _vec3_norm(_vec3_cross(v, w))
            else:
                ref = [1.0, 0.0, 0.0] if abs(w[0]) < 0.9 else [0.0, 1.0, 0.0]
                u = _vec3_norm(_vec3_cross(ref, w))
                v = _vec3_norm(_vec3_cross(w, u))
        else:
            raise ValueError(
                "curve_array_extrude plane_mode='radial' requires 'XY'|'XZ'|'YZ' or an analytic plane dict with origin + normal (or u_axis+v_axis)"
            )
        if offset != 0.0:
            origin = [origin[i] + offset * w[i] for i in range(3)]
        return (origin, u, v, w)
    raise ValueError(
        "curve_array_extrude plane_mode='radial' requires 'XY'|'XZ'|'YZ' or an analytic plane dict"
    )


def _polygon_signed_area(pts: list[list[float]]) -> float:
    area2 = 0.0
    for i in range(len(pts) - 1):
        area2 += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
    return 0.5 * area2


def expand_curve_array_extrude(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand curve_array_extrude into native sketch + extrude op(s) (FEAT-032 / FEAT-217)."""
    label = str(op["label"])
    raw_pts = [[float(p[0]), float(p[1])] for p in op["path_points"]]
    closed = bool(op.get("closed", False))
    pts = (
        raw_pts + [raw_pts[0]] if closed and math.dist(raw_pts[0], raw_pts[-1]) > 1e-9 else raw_pts
    )

    seg_lens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    cum = [0.0]
    for sl in seg_lens:
        cum.append(cum[-1] + sl)
    total_len = cum[-1]
    if total_len <= 1e-9:
        raise ValueError("curve_array_extrude path_points have zero total length")

    if op.get("count") is not None:
        n = int(op["count"])
        distances = (
            [total_len * i / n for i in range(n)]
            if closed
            else [total_len * i / (n - 1) for i in range(n)]
        )
    else:
        sp = float(op["spacing"])
        n = max(1, int(math.floor(total_len / sp)) + (0 if closed else 1))
        distances = [sp * i for i in range(n) if sp * i <= total_len + 1e-9]

    skip = set(int(i) for i in (op.get("skip_instances") or []))
    align = bool(op.get("align_tangent", True))
    plane_mode = str(op.get("plane_mode", "planar"))
    batch_mode = str(op.get("batch_mode", "auto"))

    if op.get("station_profiles") is not None:
        profile_bank = [expand_entity_list(list(p)) for p in op["station_profiles"]]
    else:
        profile_bank = [expand_entity_list(list(op["profile"]))]

    active_stations: list[tuple[int, float, float, float]] = []
    for station_idx, s in enumerate(distances, start=1):
        if station_idx in skip:
            continue
        # Find segment containing arc-length s
        seg_i = 0
        while seg_i < len(seg_lens) - 1 and cum[seg_i + 1] < s - 1e-12:
            seg_i += 1
        sl = seg_lens[seg_i]
        t = (s - cum[seg_i]) / sl if sl > 1e-12 else 0.0
        t = max(0.0, min(1.0, t))
        p0, p1 = pts[seg_i], pts[seg_i + 1]
        tx = p0[0] + t * (p1[0] - p0[0])
        ty = p0[1] + t * (p1[1] - p0[1])
        ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0]) if align and sl > 1e-12 else 0.0
        active_stations.append((station_idx, tx, ty, ang))

    if not active_stations:
        raise ValueError("curve_array_extrude has no active stations after skip_instances")

    def _build_extrude(ext_label: str, sk_label: str) -> dict[str, Any]:
        ext_op: dict[str, Any] = {
            "op": "extrude",
            "label": ext_label,
            "sketch": sk_label,
            "mode": op.get("mode", "add"),
            "direction": op.get("direction", "positive"),
            "depth_type": op.get("depth_type", "blind"),
        }
        if ext_op["depth_type"] == "blind":
            ext_op["depth"] = float(op.get("depth", 10.0))
        if op.get("draft_angle") is not None:
            ext_op["draft_angle"] = float(op["draft_angle"])
        return ext_op

    # Radial normal-plane mode (FEAT-217): each station gets its own analytic plane
    # perpendicular to the path tangent, shifted by radial_offset along radial_side.
    if plane_mode == "radial":
        base_origin, base_u, base_v, base_w = _resolve_base_plane_frame(
            op.get("plane", "XY"), float(op.get("offset", 0.0))
        )
        radial_side = str(op.get("radial_side", "outer"))
        radial_offset = float(op.get("radial_offset", 0.0))
        signed_area = _polygon_signed_area(pts) if closed else 1.0
        if radial_side == "right":
            use_right = True
        elif radial_side == "left":
            use_right = False
        elif radial_side == "outer":
            use_right = signed_area >= 0.0
        else:  # "inner"
            use_right = signed_area < 0.0

        out_ops: list[dict[str, Any]] = []
        for idx_in_active, (station_idx, px, py, ang) in enumerate(active_stations):
            cos_a = math.cos(ang)
            sin_a = math.sin(ang)
            t_3d = [cos_a * base_u[i] + sin_a * base_v[i] for i in range(3)]
            if use_right:
                n_3d = [sin_a * base_u[i] - cos_a * base_v[i] for i in range(3)]
                u_3d = t_3d
            else:
                n_3d = [-sin_a * base_u[i] + cos_a * base_v[i] for i in range(3)]
                u_3d = [-t_3d[i] for i in range(3)]
            v_3d = list(base_w)
            p_3d = [
                base_origin[i] + px * base_u[i] + py * base_v[i] + radial_offset * n_3d[i]
                for i in range(3)
            ]
            station_profile = profile_bank[(station_idx - 1) % len(profile_bank)]
            station_entities = [
                {**ent, "name": f"{ent['name']}_s{station_idx}"} for ent in station_profile
            ]
            sk_label = f"{label[:19]}_s{station_idx}_k"
            is_last = idx_in_active == len(active_stations) - 1
            ext_label = label if is_last else f"{label[:21]}_s{station_idx}"
            out_ops.append(
                {
                    "op": "sketch",
                    "label": sk_label,
                    "plane": {
                        "origin": [round(c, 9) for c in p_3d],
                        "normal": [round(c, 9) for c in n_3d],
                        "u_axis": [round(c, 9) for c in u_3d],
                        "v_axis": [round(c, 9) for c in v_3d],
                    },
                    "offset": 0.0,
                    "entities": station_entities,
                }
            )
            out_ops.append(_build_extrude(ext_label, sk_label))
        return out_ops

    # Planar mode: transform each station's profile into base plane 2D coordinates.
    per_station_entities: list[tuple[int, list[dict[str, Any]]]] = []
    for station_idx, tx, ty, ang in active_stations:
        station_profile = profile_bank[(station_idx - 1) % len(profile_bank)]
        ents = [
            _transform_2d_entity(ent, f"s{station_idx}", tx, ty, ang) for ent in station_profile
        ]
        per_station_entities.append((station_idx, ents))

    use_single_sketch = False
    if batch_mode == "single_sketch":
        use_single_sketch = True
    elif batch_mode == "auto" and op.get("mode", "add") == "cut":
        bboxes = [_station_entities_bbox(ents) for _, ents in per_station_entities]
        use_single_sketch = not _station_bboxes_overlap(bboxes)

    if use_single_sketch:
        merged_entities: list[dict[str, Any]] = []
        for _, ents in per_station_entities:
            merged_entities.extend(ents)
        sk_label = f"{label[:26]}_k"
        return [
            {
                "op": "sketch",
                "label": sk_label,
                "plane": op.get("plane", "XY"),
                "offset": float(op.get("offset", 0.0)),
                "entities": merged_entities,
            },
            _build_extrude(label, sk_label),
        ]

    # Emit one sketch + extrude per active station so Creo never rejects
    # multi-island extrudes when no base solid connects the stations.
    out_ops = []
    for idx_in_active, (station_idx, station_entities) in enumerate(per_station_entities):
        sk_label = f"{label[:19]}_s{station_idx}_k"
        is_last = idx_in_active == len(per_station_entities) - 1
        ext_label = label if is_last else f"{label[:21]}_s{station_idx}"
        out_ops.append(
            {
                "op": "sketch",
                "label": sk_label,
                "plane": op.get("plane", "XY"),
                "offset": float(op.get("offset", 0.0)),
                "entities": station_entities,
            }
        )
        out_ops.append(_build_extrude(ext_label, sk_label))
    return out_ops


def _reorient_sketch_entities(
    entities: list[dict[str, Any]], reverse: bool, start_idx: int
) -> list[dict[str, Any]]:
    """Reverse winding and/or cyclically shift start vertex of closed section entities."""
    if not reverse and start_idx == 0:
        return entities
    out: list[dict[str, Any]] = []
    if len(entities) == 1 and entities[0].get("type") == "polyline" and entities[0].get("closed"):
        e = {**entities[0]}
        pts = list(e["points"])
        if reverse:
            pts = [pts[0], *reversed(pts[1:])]
        if start_idx and pts:
            shift = start_idx % len(pts)
            pts = pts[shift:] + pts[:shift]
        e["points"] = pts
        return [e]
    # Multi-entity closed contour (lines/arcs)
    items = [dict(e) for e in entities]
    if reverse:
        rev_items: list[dict[str, Any]] = []
        for e in reversed(items):
            if e.get("type") == "line":
                e["start"], e["end"] = e["end"], e["start"]
            elif e.get("type") == "arc":
                e["start_angle"], e["end_angle"] = e["end_angle"], e["start_angle"]
                e["dir"] = -int(e.get("dir", 1))
            rev_items.append(e)
        items = rev_items
    if start_idx and items:
        shift = start_idx % len(items)
        items = items[shift:] + items[:shift]
    out.extend(items)
    return out


def _sample_3d_arc(
    p0: list[float], p1: list[float], p2: list[float], samples: int
) -> list[list[float]]:
    """Sample a 3D circular arc passing through [p0, p1, p2]."""
    ax, ay, az = float(p0[0]), float(p0[1]), float(p0[2])
    bx, by, bz = float(p1[0]), float(p1[1]), float(p1[2])
    cx, cy, cz = float(p2[0]), float(p2[1]), float(p2[2])
    u = [bx - ax, by - ay, bz - az]
    v = [cx - ax, cy - ay, cz - az]
    u_len = math.sqrt(sum(c * c for c in u))
    if u_len <= 1e-12:
        raise ValueError("composite_curve 3D arc start and mid points coincide")
    e1 = [c / u_len for c in u]
    proj = sum(v[i] * e1[i] for i in range(3))
    v_perp = [v[i] - proj * e1[i] for i in range(3)]
    vp_len = math.sqrt(sum(c * c for c in v_perp))
    if vp_len <= 1e-12:
        # Collinear fallback: straight segment
        return [
            [
                ax + (cx - ax) * k / samples,
                ay + (cy - ay) * k / samples,
                az + (cz - az) * k / samples,
            ]
            for k in range(samples + 1)
        ]
    e2 = [c / vp_len for c in v_perp]
    # 2D coordinates in (e1, e2) plane: A=(0,0), B=(u_len, 0), C=(proj, vp_len)
    x1, y1 = u_len, 0.0
    x2, y2 = proj, vp_len
    d = 2.0 * (x1 * y2)
    cx2 = (x1 * x1 * y2) / d
    cy2 = (x2 * x2 + y2 * y2 - x1 * x2) / (2.0 * y2)
    r = math.hypot(cx2, cy2)
    a0 = math.atan2(0.0 - cy2, 0.0 - cx2)
    a1 = math.atan2(y1 - cy2, x1 - cx2)
    a2 = math.atan2(y2 - cy2, x2 - cx2)
    ccw_1 = (a1 - a0) % (2.0 * math.pi)
    ccw_2 = (a2 - a0) % (2.0 * math.pi)
    sweep = ccw_2 if ccw_1 < ccw_2 else -(2.0 * math.pi - ccw_2)
    pts: list[list[float]] = []
    for k in range(samples + 1):
        ang = a0 + sweep * (k / samples)
        lx = cx2 + r * math.cos(ang)
        ly = cy2 + r * math.sin(ang)
        pts.append(
            [
                ax + lx * e1[0] + ly * e2[0],
                ay + lx * e1[1] + ly * e2[1],
                az + lx * e1[2] + ly * e2[2],
            ]
        )
    return pts


def expand_composite_curve(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand composite_curve (3D lines, 3-point arcs, splines) into curve_from_points."""
    samples = int(op.get("samples_per_arc", 16))
    pts: list[list[float]] = []
    for seg in op["segments"]:
        kind = seg.get("type")
        if kind == "line":
            p0 = [float(c) for c in seg["start"]]
            p1 = [float(c) for c in seg["end"]]
            line_samples = max(2, samples // 2)
            seg_pts = [
                [p0[j] + (p1[j] - p0[j]) * k / line_samples for j in range(3)]
                for k in range(line_samples + 1)
            ]
        elif kind == "arc":
            seg_pts = _sample_3d_arc(seg["start"], seg["mid"], seg["end"], samples)
        elif kind == "spline":
            seg_pts = [[float(c) for c in p] for p in seg["points"]]
        else:
            raise ValueError(f"composite_curve unsupported segment type: {kind!r}")
        for p in seg_pts:
            if not pts or math.dist(pts[-1], p) > 1e-6:
                pts.append(p)
    if len(pts) < 2:
        raise ValueError("composite_curve produced fewer than 2 distinct 3D points")
    return [
        {
            "op": "curve_from_points",
            "label": op["label"],
            "points": pts[:2048],
            "closed": bool(op.get("closed", False)),
        }
    ]


def expand_body_pattern(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand body_pattern into count-1 native geometry_transform(keep_original=True) ops."""
    label = str(op["label"])
    body_id = op.get("body_id")
    ref: dict[str, Any] = (
        {"kind": "body", "id": int(body_id)} if body_id is not None else {"kind": "body"}
    )
    count = int(op["count"])
    mode = op.get("mode", "circular")
    csys = op.get("coordinate_system") or {"kind": "default_csys"}
    out: list[dict[str, Any]] = []
    for i in range(1, count):
        t_label = f"{label[:22]}_b{i}"
        if mode == "circular":
            ang = math.fmod(float(op["increment_deg"]) * i, 360.0)
            if ang <= -180.0:
                ang += 360.0
            elif ang > 180.0:
                ang -= 360.0
            ax = op.get("axis", "Z")
            rot = [ang if ax == "X" else 0.0, ang if ax == "Y" else 0.0, ang if ax == "Z" else 0.0]
            out.append(
                {
                    "op": "geometry_transform",
                    "label": t_label,
                    "references": [ref],
                    "translation": [0.0, 0.0, 0.0],
                    "rotation": rot,
                    "coordinate_system": csys,
                    "keep_original": True,
                    "surface_snapshot_group": label,
                }
            )
        else:
            d = [float(c) for c in op["direction"]]
            sp = float(op["spacing"]) * i
            out.append(
                {
                    "op": "geometry_transform",
                    "label": t_label,
                    "references": [ref],
                    "translation": [d[0] * sp, d[1] * sp, d[2] * sp],
                    "rotation": [0.0, 0.0, 0.0],
                    "coordinate_system": csys,
                    "keep_original": True,
                    "surface_snapshot_group": label,
                }
            )
    return out


def expand_replace_component(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand replace_component into remove_component + assemble_component."""
    comp = op["component"]
    if op.get("label"):
        new_label = op["label"]
    elif isinstance(comp, str):
        base = comp[:-4] if comp.endswith("_rep") else comp
        suffix = "_r2" if comp.endswith("_rep") else "_rep"
        new_label = f"{base[: 28 - len(suffix)]}{suffix}"
    else:
        new_label = f"rep_{comp}"
    asm_op: dict[str, Any] = {
        "op": "assemble_component",
        "label": new_label,
        "source_model_id": op["source_model_id"],
        "placement": op.get("placement", "fixed"),
    }
    for k in (
        "translation",
        "rotation",
        "rotation_matrix",
        "rotation_convention",
        "rotation_tolerance",
        "rotation_input",
        "constraints",
    ):
        if k in op and op[k] is not None:
            asm_op[k] = op[k]
    return [{"op": "remove_component", "component": comp}, asm_op]


def _euler_xyz_to_row_matrix(euler_deg: list[float]) -> list[list[float]]:
    """Expand Euler XYZ degrees into the row-vector matrix matching native/assembly_pose.h."""
    x = math.radians(float(euler_deg[0]))
    y = math.radians(float(euler_deg[1]))
    z = math.radians(float(euler_deg[2]))
    cx, sx = math.cos(x), math.sin(x)
    cy, sy = math.cos(y), math.sin(y)
    cz, sz = math.cos(z), math.sin(z)
    # Transpose of (Rz @ Ry @ Rx) — exact mirror of native/assembly_pose.h:208-214
    col = [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]
    return [[col[j][i] for j in range(3)] for i in range(3)]


def _rodrigues_row_matrix(unit_axis: list[float], angle_deg: float) -> list[list[float]]:
    """Row-vector rotation matrix for angle_deg around unit_axis (p_out = p_in @ R)."""
    kx, ky, kz = unit_axis
    ang = math.radians(float(angle_deg))
    c, s = math.cos(ang), math.sin(ang)
    t = 1.0 - c
    rows: list[list[float]] = []
    for e in ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]):
        k_dot_e = kx * e[0] + ky * e[1] + kz * e[2]
        k_cross_e = [
            ky * e[2] - kz * e[1],
            kz * e[0] - kx * e[2],
            kx * e[1] - ky * e[0],
        ]
        rows.append([e[j] * c + k_cross_e[j] * s + unit_axis[j] * k_dot_e * t for j in range(3)])
    return rows


def _matmul3(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[i][m] * b[m][j] for m in range(3)) for j in range(3)] for i in range(3)]


def expand_assembly_pattern(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand assembly_pattern into assemble_component ops with exact SO(3) rotation (BUG-164 / BUG-312)."""
    label = str(op["label"])
    count = int(op["count"])
    mode = op.get("mode", "linear")
    base_t = [float(c) for c in op.get("translation", [0.0, 0.0, 0.0])]
    has_matrix = op.get("rotation_matrix") is not None
    base_rot_euler = [float(c) for c in (op.get("rotation") or [0.0, 0.0, 0.0])]
    if has_matrix:
        raw_mat = [[float(v) for v in row] for row in op["rotation_matrix"]]
        if op.get("rotation_convention") == "column":
            r_base = [[raw_mat[j][i] for j in range(3)] for i in range(3)]
        else:
            r_base = raw_mat
    else:
        r_base = _euler_xyz_to_row_matrix(base_rot_euler)

    skip_set = {int(s) for s in (op.get("skip_instances") or ())}
    out: list[dict[str, Any]] = []
    k: list[float] | None = None
    ao: list[float] = [float(c) for c in op.get("axis_origin", [0.0, 0.0, 0.0])]
    inc_deg = 0.0
    if mode != "linear":
        ax = [float(c) for c in op["axis"]]
        ax_len = math.sqrt(sum(c * c for c in ax))
        k = [c / ax_len for c in ax]
        if op.get("full_circle"):
            inc_deg = 360.0 / float(count)
        elif op.get("total_angle_deg") is not None:
            inc_deg = float(op["total_angle_deg"]) / float(count - 1)
        else:
            inc_deg = float(op["increment_deg"])

    for i in range(count):
        if (i + 1) in skip_set:
            continue
        inst_label = f"{label[:22]}_{i + 1}"
        if mode == "linear":
            d = [float(c) for c in op["direction"]]
            d_len = math.sqrt(sum(c * c for c in d))
            d = [c / d_len for c in d]
            sp = float(op["spacing"]) * i
            t = [base_t[j] + d[j] * sp for j in range(3)]
            asm: dict[str, Any] = {
                "op": "assemble_component",
                "label": inst_label,
                "source_model_id": op["source_model_id"],
                "placement": "fixed",
                "translation": t,
            }
            if has_matrix:
                asm["rotation_matrix"] = [list(row) for row in op["rotation_matrix"]]
                for extra_key in (
                    "rotation_convention",
                    "rotation_tolerance",
                    "rotation_input",
                    "orthonormalized",
                ):
                    if op.get(extra_key) is not None:
                        asm[extra_key] = op[extra_key]
            else:
                asm["rotation"] = list(base_rot_euler)
        else:
            assert k is not None
            ang_deg = inc_deg * i
            ang = math.radians(ang_deg)
            c, s = math.cos(ang), math.sin(ang)
            r = [base_t[j] - ao[j] for j in range(3)]
            k_dot_r = sum(k[j] * r[j] for j in range(3))
            k_cross_r = [
                k[1] * r[2] - k[2] * r[1],
                k[2] * r[0] - k[0] * r[2],
                k[0] * r[1] - k[1] * r[0],
            ]
            t = [ao[j] + r[j] * c + k_cross_r[j] * s + k[j] * k_dot_r * (1.0 - c) for j in range(3)]
            # Row-vector composition: p_local -> R_base -> R_step around k
            r_inst = _matmul3(r_base, _rodrigues_row_matrix(k, ang_deg))
            asm = {
                "op": "assemble_component",
                "label": inst_label,
                "source_model_id": op["source_model_id"],
                "placement": "fixed",
                "translation": t,
                "rotation_matrix": r_inst,
            }
        out.append(asm)
    return out


def _derive_prior_helical_multi_labels(
    prior_aliases: dict[str, Any] | None,
) -> dict[str, list[str]]:
    """BUG-360: recover logical parent labels from persisted chunked aliases.

    Auto-chunked ``helical_sweep`` writes ``<label>_c0.._cN`` (``op='sweep'``),
    and patterned multi-segment sweeps write ``<pat>_s0.._sN``
    (``op='axis_pattern'``). Only contiguous 0..k-1 groups with k >= 2 whose
    bare parent label does not exist independently are registered.
    """
    if not isinstance(prior_aliases, dict) or not prior_aliases:
        return {}
    import re

    groups: dict[tuple[str, str], dict[int, str]] = {}
    rx_chunk = re.compile(r"^(.+)_(c|s)(\d+)$")
    for lbl, entry in prior_aliases.items():
        if not isinstance(lbl, str) or not isinstance(entry, dict):
            continue
        m = rx_chunk.match(lbl)
        if not m:
            continue
        base, kind_tag, idx_str = m.group(1), m.group(2), m.group(3)
        expected_op = "sweep" if kind_tag == "c" else "axis_pattern"
        if entry.get("op") != expected_op:
            continue
        if base in prior_aliases:
            continue
        groups.setdefault((base, kind_tag), {})[int(idx_str)] = lbl

    resolved: dict[str, list[str]] = {}
    for (base, _kind_tag), mapping in groups.items():
        count = len(mapping)
        if count >= 2 and sorted(mapping.keys()) == list(range(count)):
            resolved[base] = [mapping[i] for i in range(count)]
    return resolved


def expand_helical_sweep_ops(
    operations: list[dict[str, Any]],
    *,
    prior_aliases: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Expand ``helical_sweep`` ops and rewrite dependent ``axis_pattern``/``mirror`` refs.

    BUG-328 / FEAT-205: running this pass before ``adapt_feature_mirrors`` ensures
    same-plan ``mirror`` operations targeting a ``helical_sweep`` (or an
    ``axis_pattern`` whose leader is a ``helical_sweep``, including multi-segment
    ``constant_normal_follow_axis`` or auto-chunked sweeps) see concrete
    ``curve_from_points`` + ``sweep`` operations.

    BUG-360: when ``prior_aliases`` is supplied for an existing model, logical
    parent labels for previously saved chunked sweeps (``_c0.._cN``) or
    chunked patterns (``_s0.._sN``) are also expanded across jobs.
    """
    multi_labels = _derive_prior_helical_multi_labels(prior_aliases)
    has_helical = any(isinstance(op, dict) and op.get("op") == "helical_sweep" for op in operations)
    if not has_helical and not multi_labels:
        return list(operations)

    from creo_mechdog.schemas.solid import HelicalSweepOp

    out: list[dict[str, Any]] = []
    for op in operations:
        if not isinstance(op, dict):
            out.append(op)
            continue
        kind = op.get("op")
        if kind == "helical_sweep":
            validated = HelicalSweepOp.model_validate(op).model_dump(exclude_none=False)
            expanded_ops = expand_helical_sweep(validated)
            sweep_labels = [
                str(e["label"])
                for e in expanded_ops
                if e.get("op") == "sweep" and isinstance(e.get("label"), str)
            ]
            orig_label = validated.get("label")
            if isinstance(orig_label, str) and len(sweep_labels) > 1:
                multi_labels[orig_label] = sweep_labels
            out.extend(expanded_ops)
        elif (
            kind == "axis_pattern"
            and isinstance(op.get("leader"), str)
            and op["leader"] in multi_labels
        ):
            pat_label = str(op.get("label", "pat"))
            sub_leaders = multi_labels[op["leader"]]
            sub_pat_labels: list[str] = []
            for idx, sub_ldr in enumerate(sub_leaders):
                suffix = f"_s{idx}"
                sub_pat_lbl = f"{pat_label[: max(1, 28 - len(suffix))]}{suffix}"
                sub_pat = {**op, "label": sub_pat_lbl, "leader": sub_ldr}
                out.append(sub_pat)
                sub_pat_labels.append(sub_pat_lbl)
            multi_labels[pat_label] = sub_pat_labels
        elif kind == "mirror" and isinstance(op.get("references"), list):
            new_refs: list[dict[str, Any]] = []
            changed = False
            for ref in op["references"]:
                if (
                    isinstance(ref, dict)
                    and ref.get("kind") == "feature"
                    and isinstance(ref.get("label"), str)
                    and ref["label"] in multi_labels
                ):
                    changed = True
                    for sub_lbl in multi_labels[ref["label"]]:
                        new_refs.append({**ref, "label": sub_lbl})
                else:
                    new_refs.append(ref)
            out.append({**op, "references": new_refs} if changed else op)
        else:
            out.append(op)
    return out


def expand_plan_helical_sweeps(operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand high-level compound ops and apply FEAT-135 loft section alignment."""
    # First apply FEAT-135 reverse_sections / start_vertex_indices to referenced same-plan sketches
    sketch_by_label = {
        op["label"]: idx
        for idx, op in enumerate(operations)
        if op.get("op") == "sketch" and isinstance(op.get("label"), str)
    }
    ops_work = [dict(op) for op in operations]
    for op in ops_work:
        if op.get("op") != "loft":
            continue
        rev_set = set(int(i) for i in (op.get("reverse_sections") or []))
        starts = op.get("start_vertex_indices")
        if not rev_set and not starts:
            continue
        for sec_i, sec_ref in enumerate(op.get("sections") or []):
            if not isinstance(sec_ref, str) or sec_ref not in sketch_by_label:
                continue
            sk_idx = sketch_by_label[sec_ref]
            sk = ops_work[sk_idx]
            shift = int(starts[sec_i]) if isinstance(starts, list) else 0
            if (sec_i + 1) in rev_set or shift != 0:
                sk["entities"] = _reorient_sketch_entities(
                    sk.get("entities") or [], (sec_i + 1) in rev_set, shift
                )

    ops_work = expand_helical_sweep_ops(ops_work)

    out: list[dict[str, Any]] = []
    for op in ops_work:
        kind = op.get("op")
        if kind == "helical_sweep":
            out.extend(expand_helical_sweep(op))
        elif kind == "curve_array_extrude":
            out.extend(expand_curve_array_extrude(op))
        elif kind == "composite_curve":
            out.extend(expand_composite_curve(op))
        elif kind == "body_pattern":
            out.extend(expand_body_pattern(op))
        elif kind == "replace_component":
            out.extend(expand_replace_component(op))
        elif kind == "assembly_pattern":
            out.extend(expand_assembly_pattern(op))
        else:
            out.append(op)
    return out


def expand_plan_sketch_primitives(operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand high-level sketch primitives and 2D offsets across sketch/sweep ops (1-to-1)."""
    from creo_mechdog.sketch_offset import expand_offset_in_entity_list

    expanded_ops: list[dict[str, Any]] = []
    for op in operations:
        kind = op.get("op")
        if kind in ("sketch", "update_sketch_geometry") and isinstance(op.get("entities"), list):
            ents = op["entities"]
            if any(_needs_primitive_expansion(e) for e in ents):
                ents = expand_entity_list(ents)
            ents, offset_receipts = expand_offset_in_entity_list(ents)
            if ents is not op["entities"] or offset_receipts:
                op = {**op, "entities": ents}
                if offset_receipts:
                    op["offset_receipt"] = offset_receipts
        elif kind in ("sweep", "helical_sweep") and isinstance(op.get("profile"), list):
            ents = op["profile"]
            if any(_needs_primitive_expansion(e) for e in ents):
                ents = expand_entity_list(ents)
            ents, offset_receipts = expand_offset_in_entity_list(ents)
            if ents is not op["profile"] or offset_receipts:
                op = {**op, "profile": ents}
                if offset_receipts:
                    op["offset_receipt"] = offset_receipts
        expanded_ops.append(op)
    return expanded_ops
