"""Model-space differential data on explicit boundaries of non-rational bicubic Bézier patches."""

import math
from fractions import Fraction

from creo_mechdog.seam_g2 import (
    DEFAULT_RELATIVE_EPSILON_PER_MM,
    _limits,
    _measure,
    cross,
    dot,
    unit,
    vector,
)
from creo_mechdog.seam_pairing import boundary_point, pair_edges


def _bernstein(t):
    s = 1 - t
    return (
        (s**3, 3 * t * s * s, 3 * t * t * s, t**3),
        (-3 * s * s, 3 * s * s - 6 * t * s, 6 * t * s - 3 * t * t, 3 * t * t),
        (6 * s, 6 * t - 12 * s, 6 * s - 12 * t, 6 * t),
    )


def _patch(data, origin=None):
    if not isinstance(data, dict) or data.get("boundary") not in ("u0", "u1", "v0", "v1"):
        raise ValueError("each patch needs boundary u0, u1, v0 or v1")
    grid = data.get("control_points_mm")
    if (
        not isinstance(grid, list)
        or len(grid) != 4
        or any(not isinstance(row, list) or len(row) != 4 for row in grid)
    ):
        raise ValueError("control_points_mm must be a 4 by 4 array of model-space XYZ points")
    rev = data.get("reverse", False)
    if type(rev) is not bool:
        raise ValueError("reverse must be a boolean")
    points = [[vector(p) for p in row] for row in grid]
    # Derivatives annihilate translations. Subtract the origin before summing.
    if origin is None:
        boundary = data["boundary"]
        origin = points[3 if boundary == "u1" else 0][3 if boundary == "v1" else 0]
    offsets = [[tuple(x - y for x, y in zip(p, origin)) for p in row] for row in points]
    return offsets, origin, data["boundary"], rev


def _regular_sweep(patch, moving):
    """Remove a stalled speed only when the whole net is an affine sweep.

    Each longitudinal row must be the very same interpolation of the two end
    rows for all four transverse controls. Replacing its speed by a linear one
    then preserves the entire surface, including curvature at the stalled station.
    """
    grid, origin, boundary, reverse = patch
    fixed_u = boundary.startswith("u")
    rows = list(zip(*grid)) if fixed_u else grid
    flat = [[Fraction(x) for point in row for x in point] for row in rows]
    delta = [b - a for a, b in zip(flat[0], flat[3])]
    axis = max(range(len(delta)), key=lambda i: abs(delta[i]))
    if not delta[axis]:
        return None
    fractions = [Fraction(0)]
    for row in flat[1:3]:
        ratio = (row[axis] - flat[0][axis]) / delta[axis]
        if any(x - a != ratio * d for x, a, d in zip(row, flat[0], delta)):
            return None
        fractions.append(ratio)
    fractions.append(Fraction(1))
    # A quadratic Bézier speed is nonnegative iff its endpoint controls
    # are nonnegative and the middle control is at least -sqrt(a*c).
    a, b, c = [y - x for x, y in zip(fractions, fractions[1:])]
    if a < 0 or c < 0 or (b < 0 and b * b > a * c):
        return None
    position = boundary_point([(float(f),) for f in fractions], moving)[0]
    regular = [
        rows[0],
        *[
            [tuple(a + (b - a) * f for a, b in zip(p, q)) for p, q in zip(rows[0], rows[3])]
            for f in (1 / 3, 2 / 3)
        ],
        rows[3],
    ]
    grid = list(zip(*regular)) if fixed_u else regular
    return (grid, origin, boundary, reverse), (1 - position if reverse else position)


def _evaluate(patch, t, *, regularize=True):
    grid, _, boundary, reverse = patch
    fixed_u = boundary.startswith("u")
    fixed = float(boundary[1])
    moving = 1 - t if reverse else t
    u, v = (fixed, moving) if fixed_u else (moving, fixed)
    bu, bv = _bernstein(u), _bernstein(v)

    def derivative(i, j):
        return tuple(
            math.fsum(bu[i][m] * bv[j][n] * grid[m][n][k] for m in range(4) for n in range(4))
            for k in range(3)
        )

    point = boundary_point(_edge(patch), t)
    jet = {
        name: derivative(i, j)
        for name, i, j in (("du", 1, 0), ("dv", 0, 1), ("duu", 2, 0), ("duv", 1, 1), ("dvv", 0, 2))
    }
    try:
        along = unit(jet["dv" if fixed_u else "du"])
        across = unit(jet["du" if fixed_u else "dv"])
        lateral = cross(cross(along, across), along)
        if math.hypot(*lateral) < 1e-10:
            raise ValueError("singular boundary")
        inward = tuple((1 - 2 * fixed) * x for x in unit(lateral))
    except ValueError:
        if regularize:
            regular = _regular_sweep(patch, moving)
            if regular is not None:
                _, jet, inward = _evaluate(*regular, regularize=False)
                return point, jet, inward
        inward = None
    return point, jet, inward


def _edge(patch):
    grid, _, boundary, reverse = patch
    fixed = 0 if boundary[1] == "0" else 3
    edge = grid[fixed] if boundary.startswith("u") else [row[fixed] for row in grid]
    return edge[::-1] if reverse else edge


def assess_patches(data, tol):
    patches = data["patches"]
    if not isinstance(patches, list) or len(patches) != 2:
        raise ValueError("expected exactly two bicubic patches")
    left = _patch(patches[0])
    origin = left[1]
    right = _patch(patches[1], origin)
    n = data.get("stations", 33)
    if type(n) is not int or not 5 <= n <= 129:
        raise ValueError("stations must be an integer between 5 and 129")
    gap_tol, angle_tol = data.get("tolerance_mm", 0.01), data.get("angle_tolerance_deg", 0.5)
    _limits(gap_tol, angle_tol, tol)
    rows = []
    pairs, pairing = pair_edges((_edge(left), _edge(right)), n, gap_tol)
    issues = pairing["issues"]
    if "gap_exceeds_tolerance" in issues or "endpoint_gap_exceeds_tolerance" in issues:
        g1 = "failed"
    elif issues:
        g1 = "incomplete"
    else:
        g1 = "passed"
    for t, partner, unique in pairs:
        if (
            not unique
            or "ambiguous_endpoint_direction" in issues
            or "non_monotone_pairing" in issues
        ):
            rows.append({"t_self": t, "paired": False})
            continue
        p, a, inside_a = _evaluate(left, t)
        q, b, inside_b = _evaluate(right, partner)
        angle = None
        if inside_a is None or inside_b is None:
            if g1 == "passed":
                g1 = "incomplete"
        else:
            angle = math.degrees(
                math.atan2(math.hypot(*cross(inside_a, inside_b)), -dot(inside_a, inside_b))
            )
        rows.append(
            {
                "t_self": t,
                "t_other": partner,
                "point_self_mm": p,
                "point_other_mm": q,
                "paired": True,
                "angle_deg": angle,
                "jet_self": a,
                "jet_other": b,
            }
        )
    result = _measure(
        rows,
        g1,
        gap_tol,
        angle_tol,
        tol,
        n,
        relative_epsilon=data.get("relative_epsilon_per_mm", DEFAULT_RELATIVE_EPSILON_PER_MM),
        analytic_roundoff_ulps=16,
    )
    if result["worst_station"] is not None:
        worst = result["worst_station"]
        worst["point_mm"] = [p + x for p, x in zip(worst["point_mm"], origin)]
    result["scope"] = "sampled_bicubic_boundaries"
    result["pairing"] = pairing
    return result
