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
) -> tuple[list[list[float]], list[float]]:
    """Global B-spline interpolation (Piegl & Tiller Algorithm A9.1).

    Supports ``parametrization="centripetal"`` (default, alpha=0.5 — prevents
    oscillation/overshoot on sharply varying chord lengths, FEAT-156) and
    ``parametrization="chord"`` (alpha=1.0).

    Returns ``(control_points, knots)`` for a clamped B-spline of ``degree``
    that passes through every point in ``through_points`` with sub-nanometre
    residual.
    """
    if parametrization not in ("centripetal", "chord"):
        raise ValueError(
            f"b_spline parametrization must be 'centripetal' or 'chord' (got {parametrization!r})"
        )
    count = len(through_points)
    if count < 2:
        raise ValueError("b_spline through_points needs at least 2 points")
    if degree < 1 or degree >= count:
        raise ValueError(
            f"b_spline degree {degree} needs at least {degree + 1} through_points (got {count})"
        )
    pts = [[float(p[0]), float(p[1])] for p in through_points]
    raw_chords = [math.dist(pts[i], pts[i + 1]) for i in range(count - 1)]
    if sum(raw_chords) <= 1e-12:
        raise ValueError("b_spline through_points have zero total chord length")
    alpha = 0.5 if parametrization == "centripetal" else 1.0
    steps = [c**alpha for c in raw_chords]
    total_step = sum(steps)
    if total_step <= 1e-12:
        raise ValueError("b_spline through_points have zero total chord length")

    params = [0.0] * count
    acc = 0.0
    for i, seg in enumerate(steps[:-1], start=1):
        acc += seg
        params[i] = acc / total_step
    params[-1] = 1.0

    # Averaged interior knots (Piegl & Tiller eq. 9.8)
    knots = [0.0] * (degree + 1)
    for j in range(1, count - degree):
        knots.append(sum(params[j : j + degree]) / degree)
    knots.extend([1.0] * (degree + 1))

    n = count - 1
    matrix = [[0.0] * count for _ in range(count)]
    for row_idx, u in enumerate(params):
        span = _find_span(n, degree, u, knots)
        basis = _basis_funs(span, u, degree, knots)
        for j in range(degree + 1):
            matrix[row_idx][span - degree + j] = basis[j]

    control_points = _solve_linear_system(matrix, pts)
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
        alpha = 0.5 if (parametrization or "centripetal") == "centripetal" else 1.0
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
        "reference_span_mm": round(span, 6),
        "sign_changes": sign_changes,
        "overshoot_warning": bool(
            max_overshoot > 0.25 and (span <= 1e-9 or max_overshoot > 0.05 * span)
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


def _needs_primitive_expansion(entity: Any) -> bool:
    if not isinstance(entity, dict):
        return False
    kind = entity.get("type")
    if kind in ("rounded_rectangle", "slot", "polygon"):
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


def expand_helical_sweep(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand a helical_sweep op into curve_from_points + native sweep (FEAT-123)."""
    label = str(op["label"])
    origin = [float(v) for v in op.get("origin", [0.0, 0.0, 0.0])]
    axis_raw = [float(v) for v in op.get("axis", [0.0, 0.0, 1.0])]
    ax_len = math.sqrt(sum(v * v for v in axis_raw))
    if ax_len <= 1e-12:
        raise ValueError("helical_sweep axis must be non-zero")
    w = [v / ax_len for v in axis_raw]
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

    radius = float(op["radius"])
    pitch = float(op["pitch"])
    turns = float(op["turns"]) if op.get("turns") is not None else float(op["height"]) / pitch
    start_rad = math.radians(float(op.get("start_angle_deg", 0.0)))
    hand = 1.0 if op.get("handedness", "right") == "right" else -1.0
    pts_per_turn = int(op.get("points_per_turn", 16))
    segments = max(8, min(2047, int(round(turns * pts_per_turn))))

    points: list[list[float]] = []
    total_height = pitch * turns
    for i in range(segments + 1):
        frac = i / segments
        theta = start_rad + hand * 2.0 * math.pi * turns * frac
        c = math.cos(theta)
        s = math.sin(theta)
        h = total_height * frac
        points.append(
            [
                origin[0] + radius * (c * u[0] + s * v[0]) + h * w[0],
                origin[1] + radius * (c * u[1] + s * v[1]) + h * w[1],
                origin[2] + radius * (c * u[2] + s * v[2]) + h * w[2],
            ]
        )

    curve_label = f"{label[:23]}_hlx"
    profile = op.get("profile") or []
    if isinstance(profile, list) and any(_needs_primitive_expansion(e) for e in profile):
        profile = expand_entity_list(profile)
    sweep_op: dict[str, Any] = {
        "op": "sweep",
        "label": label,
        "trajectory": curve_label,
        "profile": profile,
        "mode": op.get("mode", "add"),
        "new_body": bool(op.get("new_body", False)),
        "capped": bool(op.get("capped", False)),
    }
    if op.get("thin") is not None:
        sweep_op["thin"] = float(op["thin"])
    return [
        {
            "op": "curve_from_points",
            "label": curve_label,
            "points": points,
            "closed": False,
        },
        sweep_op,
    ]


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
        e["center"] = _pt(e["center"])
        if e.get("start_angle") is not None:
            e["start_angle"] = float(e["start_angle"]) + math.degrees(angle_rad)
        if e.get("end_angle") is not None:
            e["end_angle"] = float(e["end_angle"]) + math.degrees(angle_rad)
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


def expand_curve_array_extrude(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand curve_array_extrude into one native sketch + extrude (FEAT-032)."""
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
    base_profile = expand_entity_list(list(op["profile"]))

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

    # Emit one sketch + extrude per active station so Creo never rejects
    # multi-island extrudes when no base solid connects the stations.
    out_ops: list[dict[str, Any]] = []
    for idx_in_active, (station_idx, tx, ty, ang) in enumerate(active_stations):
        station_entities = [
            _transform_2d_entity(ent, f"s{station_idx}", tx, ty, ang) for ent in base_profile
        ]
        sk_label = f"{label[:19]}_s{station_idx}_k"
        is_last = idx_in_active == len(active_stations) - 1
        ext_label = label if is_last else f"{label[:21]}_s{station_idx}"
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
        out_ops.append(
            {
                "op": "sketch",
                "label": sk_label,
                "plane": op.get("plane", "XY"),
                "offset": float(op.get("offset", 0.0)),
                "entities": station_entities,
            }
        )
        out_ops.append(ext_op)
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


def expand_assembly_pattern(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand assembly_pattern into count assemble_component ops (BUG-164)."""
    label = str(op["label"])
    count = int(op["count"])
    mode = op.get("mode", "linear")
    base_t = [float(c) for c in op.get("translation", [0.0, 0.0, 0.0])]
    base_rot = [float(c) for c in (op.get("rotation") or [0.0, 0.0, 0.0])]
    out: list[dict[str, Any]] = []
    for i in range(count):
        inst_label = f"{label[:22]}_{i + 1}"
        if mode == "linear":
            d = [float(c) for c in op["direction"]]
            d_len = math.sqrt(sum(c * c for c in d))
            d = [c / d_len for c in d]
            sp = float(op["spacing"]) * i
            t = [base_t[j] + d[j] * sp for j in range(3)]
            rot = list(base_rot)
        else:
            ao = [float(c) for c in op.get("axis_origin", [0.0, 0.0, 0.0])]
            ax = [float(c) for c in op["axis"]]
            ax_len = math.sqrt(sum(c * c for c in ax))
            k = [c / ax_len for c in ax]
            ang_deg = float(op["increment_deg"]) * i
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
            rot = [
                base_rot[0] + k[0] * ang_deg,
                base_rot[1] + k[1] * ang_deg,
                base_rot[2] + k[2] * ang_deg,
            ]
        asm: dict[str, Any] = {
            "op": "assemble_component",
            "label": inst_label,
            "source_model_id": op["source_model_id"],
            "placement": "fixed",
            "translation": t,
            "rotation": rot,
        }
        out.append(asm)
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
