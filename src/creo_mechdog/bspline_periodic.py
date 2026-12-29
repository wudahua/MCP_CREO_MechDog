"""Exact periodic-to-clamped B-spline conversion (FEAT-240).

A closed/periodic B-spline is described by ``N`` unique control points and ``N``
span intervals bounded by ``N + 1`` knot breakpoints ``u_0 .. u_N`` (for example
``[0, ..., 1]``). Creo sketch ``ProSectionEntityAdd`` takes clamped B-splines, so
``periodic=True`` extends the control polygon and knot sequence periodically,
inserts the domain endpoints ``u_0`` and ``u_N`` ``degree`` times each via exact
Boehm knot insertion, and extracts the mathematically identical clamped segment
on ``[u_0, u_N]``. No curve approximation or control-point rounding is involved.
"""

from __future__ import annotations

import math
from typing import Any


def _insert_once(
    knots: list[float],
    points: list[list[float]],
    degree: int,
    u: float,
) -> tuple[list[float], list[list[float]]]:
    """Insert one copy of ``u`` (strictly inside the current parameter domain)."""
    n = len(points) - 1
    k = max(i for i, value in enumerate(knots) if value <= u)
    s = sum(1 for value in knots if value == u)
    new_knots = knots[: k + 1] + [u] + knots[k + 1 :]
    dim = len(points[0])
    q: list[list[float]] = [[0.0] * dim for _ in range(n + 2)]
    for i in range(0, k - degree + 1):
        q[i] = list(points[i])
    for i in range(k - s, n + 1):
        q[i + 1] = list(points[i])
    for i in range(k - degree + 1, k - s + 1):
        denom = knots[i + degree] - knots[i]
        alpha = 0.0 if denom == 0.0 else (u - knots[i]) / denom
        q[i] = [(1.0 - alpha) * points[i - 1][c] + alpha * points[i][c] for c in range(dim)]
    return new_knots, q


def periodic_bspline_to_clamped(
    control_points: list[Any],
    degree: int,
    knots: list[float] | None = None,
    weights: list[float] | None = None,
) -> tuple[list[list[float]], list[float], list[float] | None, list[float]]:
    """Return ``(clamped_control_points, clamped_knots, clamped_weights, domain)``.

    ``knots`` may be the ``N + 1`` span breakpoints from ``u_start`` to ``u_end``
    (recommended) or the extended unclamped knot vector of length ``N + 2*degree + 1``.
    """
    n_unique = len(control_points)
    if n_unique < 2 or degree < 1:
        raise ValueError("periodic b_spline requires at least 2 control points and degree >= 1")
    span_knots: list[float]
    if knots is None:
        span_knots = [i / n_unique for i in range(n_unique + 1)]
    elif len(knots) == n_unique + 1:
        span_knots = [float(v) for v in knots]
    elif len(knots) == n_unique + 2 * degree + 1:
        span_knots = [float(v) for v in knots[degree : n_unique + degree + 1]]
    else:
        raise ValueError(
            f"periodic b_spline knots must be the {n_unique + 1} domain span breakpoints "
            f"(or {n_unique + 2 * degree + 1} extended periodic knots), got {len(knots)}"
        )
    if any(not math.isfinite(v) for v in span_knots):
        raise ValueError("periodic b_spline knots must be finite")
    if any(b <= a for a, b in zip(span_knots, span_knots[1:])):
        raise ValueError("periodic b_spline domain span knots must be strictly increasing")

    u_start = span_knots[0]
    u_end = span_knots[-1]
    period = u_end - u_start
    # Extended periodic knot sequence of length (N + p) + p + 1 = N + 2p + 1:
    # p knots before u_start, span_knots (N+1 values), p knots after u_end.
    before = [span_knots[i] - period for i in range(n_unique - degree, n_unique)]
    after = [span_knots[i] + period for i in range(1, degree + 1)]
    ext_knots = before + span_knots + after
    # Control points Q = P + P[:degree], aligned so knot span [T[degree], T[N+degree]]
    # equals [u_start, u_end].
    ext_points = [
        [float(coord) for coord in pt]
        for pt in list(control_points) + list(control_points)[:degree]
    ]
    if len(ext_knots) != len(ext_points) + degree + 1:
        raise AssertionError("internal periodic knot vector length mismatch")

    if weights is not None:
        if len(weights) != n_unique:
            raise ValueError(
                f"periodic b_spline weights need one value per unique control point "
                f"({n_unique}), got {len(weights)}"
            )
        w_vals = [float(w) for w in weights]
        if any(not math.isfinite(w) or w <= 0.0 for w in w_vals):
            raise ValueError("periodic b_spline weights must be finite and greater than zero")
        # BUG-405: uniform positive weights (e.g. all 1.0) are mathematically
        # identical to a non-rational B-spline; drop them so Creo treats the
        # curve on the same stable non-rational path as default weights=None.
        w_min, w_max = min(w_vals), max(w_vals)
        if w_max - w_min <= 1e-12 * w_max:
            weights = None
            homog = ext_points
        else:
            ext_weights = w_vals + w_vals[:degree]
            homog = [[pt[0] * w, pt[1] * w, w] for pt, w in zip(ext_points, ext_weights)]
    else:
        homog = ext_points
    for _ in range(degree):
        ext_knots, homog = _insert_once(ext_knots, homog, degree, u_start)
    for _ in range(degree):
        ext_knots, homog = _insert_once(ext_knots, homog, degree, u_end)

    # After inserting u_start and u_end to multiplicity degree+1, the clamped curve
    # on [u_start, u_end] owns the knot block starting at its first u_start and
    # ending at its last u_end.
    first_start = next(i for i, v in enumerate(ext_knots) if v == u_start)
    last_end = max(i for i, v in enumerate(ext_knots) if v == u_end)
    c_knots = ext_knots[first_start : last_end + 1]
    c_count = len(c_knots) - degree - 1
    start_index = first_start
    selected = homog[start_index : start_index + c_count]
    if len(c_knots) != c_count + degree + 1 or c_count != len(selected):
        raise AssertionError("internal clamped B-spline slice mismatch")

    if weights is not None:
        c_weights = [row[2] for row in selected]
        c_points = [[row[0] / row[2], row[1] / row[2]] for row in selected]
        if math.dist(c_points[0], c_points[-1]) <= 1e-9:
            c_points[-1] = list(c_points[0])
            c_weights[-1] = c_weights[0]
        return c_points, c_knots, c_weights, [u_start, u_end]
    c_points = [list(row[:2]) for row in selected]
    # BUG-405: Boehm knot insertion introduces ~2e-15 floating-point drift
    # between start and end control points; snap to exact equality so native
    # seam anchoring and closure checks recognise the mathematically closed loop.
    if math.dist(c_points[0], c_points[-1]) <= 1e-9:
        c_points[-1] = list(c_points[0])
    return c_points, c_knots, None, [u_start, u_end]
