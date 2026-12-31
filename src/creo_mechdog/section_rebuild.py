"""Offline isoparametric section resampling and anti-twist alignment for oblique surface lofts.

Inspired by Rhino ``Rebuild``, this module normalizes closed 2D cross-section
contours placed on non-parallel 3D oblique datum frames before feeding them to
``surface_loft`` (both ``element_tree`` closed periodic B-splines and
``resident_panel`` split upper/lower open B-spline arcs):

1. Uniform arc-length resampling to a fixed sample count (e.g. 16 or 20 points).
2. Consistent winding direction (CCW in each local ``(u, v)`` frame) with
   Fail-Closed rejection of degenerate, zero-area, or self-intersecting loops.
3. Canonical start-point alignment along a reference local direction (default
   ``+u``) or minimum-twist 3D correspondence across consecutive oblique frames.
4. Optional upper/lower half-arc splitting for ``resident_panel`` open-curve
   boundary blends so top and bottom quilts share exact seam endpoints.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

Point2D = tuple[float, float]
Point3D = tuple[float, float, float]


@dataclass(frozen=True)
class ObliqueFrame:
    """Right-handed orthonormal local frame for an oblique datum sketch plane."""

    origin: Point3D
    u_axis: Point3D
    v_axis: Point3D
    normal: Point3D

    def to_world(self, uv: Sequence[float]) -> Point3D:
        """Map a 2D ``(u, v)`` coordinate on this frame to 3D world mm."""
        u, v = float(uv[0]), float(uv[1])
        return (
            self.origin[0] + u * self.u_axis[0] + v * self.v_axis[0],
            self.origin[1] + u * self.u_axis[1] + v * self.v_axis[1],
            self.origin[2] + u * self.u_axis[2] + v * self.v_axis[2],
        )

    def to_sketch_plane(self) -> dict[str, list[float]]:
        """Serialize as a ``sketch`` operation ``plane`` dictionary."""
        return {
            "origin": [round(x, 6) for x in self.origin],
            "u_axis": [round(x, 9) for x in self.u_axis],
            "v_axis": [round(x, 9) for x in self.v_axis],
        }


def _dot3(a: Point3D, b: Point3D) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross3(a: Point3D, b: Point3D) -> Point3D:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm3(v: Point3D) -> float:
    return math.sqrt(_dot3(v, v))


def _validate_point2d(pt: Sequence[float], label: str) -> Point2D:
    if len(pt) != 2:
        raise ValueError(f"{label} must be a 2D coordinate pair")
    x, y = float(pt[0]), float(pt[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"{label} contains non-finite coordinate")
    return (x, y)


def _validate_point3d(pt: Sequence[float], label: str) -> Point3D:
    if len(pt) != 3:
        raise ValueError(f"{label} must be a 3D coordinate triple")
    x, y, z = float(pt[0]), float(pt[1]), float(pt[2])
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        raise ValueError(f"{label} contains non-finite coordinate")
    return (x, y, z)


def _dedupe_closed_loop(points: Sequence[Sequence[float]], tol: float = 1e-9) -> list[Point2D]:
    raw = [_validate_point2d(p, f"points[{i}]") for i, p in enumerate(points)]
    if len(raw) < 3:
        raise ValueError("OBLIQUE_SECTION_TOO_FEW_POINTS: closed section requires >= 3 points")
    cleaned: list[Point2D] = []
    for pt in raw:
        if not cleaned or math.hypot(pt[0] - cleaned[-1][0], pt[1] - cleaned[-1][1]) > tol:
            cleaned.append(pt)
    if (
        len(cleaned) > 1
        and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= tol
    ):
        cleaned.pop()
    if len(cleaned) < 3:
        raise ValueError("OBLIQUE_SECTION_DEGENERATE: fewer than 3 distinct points after dedupe")
    return cleaned


def signed_area_2d(points: Sequence[Sequence[float]]) -> float:
    """Compute signed shoelace area of a closed 2D polygon (>0 for CCW, <0 for CW)."""
    pts = _dedupe_closed_loop(points)
    area2 = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area2 += x0 * y1 - x1 * y0
    return 0.5 * area2


def _segments_properly_intersect(a: Point2D, b: Point2D, c: Point2D, d: Point2D) -> bool:
    def orient(p: Point2D, q: Point2D, r: Point2D) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    eps = 1e-9
    return (o1 * o2 < -eps) and (o3 * o4 < -eps)


def has_self_intersection_2d(points: Sequence[Sequence[float]]) -> bool:
    """Return True if any non-adjacent edges of a closed 2D polygon cross."""
    pts = _dedupe_closed_loop(points)
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = pts[j], pts[(j + 1) % n]
            if _segments_properly_intersect(a, b, c, d):
                return True
    return False


def normalize_section_winding(
    points: Sequence[Sequence[float]],
    *,
    ccw: bool = True,
    min_area_mm2: float = 1e-3,
) -> list[Point2D]:
    """Validate non-degenerate, non-self-intersecting closed contour and enforce winding."""
    pts = _dedupe_closed_loop(points)
    if has_self_intersection_2d(pts):
        raise ValueError("OBLIQUE_SECTION_SELF_INTERSECTING: closed section polygon crosses itself")
    area = signed_area_2d(pts)
    if abs(area) < min_area_mm2:
        raise ValueError(
            f"OBLIQUE_SECTION_ZERO_AREA: abs(area)={abs(area):.6f} mm^2 < {min_area_mm2} mm^2"
        )
    if (ccw and area < 0.0) or (not ccw and area > 0.0):
        pts = [pts[0], *reversed(pts[1:])]
    return pts


def resample_closed_section_arc_length(
    points: Sequence[Sequence[float]],
    *,
    count: int = 20,
    ccw: bool = True,
    align_dir: Sequence[float] | None = (1.0, 0.0),
) -> list[Point2D]:
    """Resample a closed 2D section to ``count`` uniform arc-length points (Rhino-style Rebuild).

    Steps:
    1. Enforce consistent winding (default CCW) and Fail-Closed self-intersection/area check.
    2. Compute cumulative perimeter and place ``count`` equally spaced samples around the loop.
    3. Optionally rotate cyclic index 0 to the sample with maximum projection along ``align_dir``
       (default ``+u``) relative to the section centroid.
    """
    if count < 4:
        raise ValueError("OBLIQUE_SECTION_SAMPLE_COUNT: count must be >= 4")
    pts = normalize_section_winding(points, ccw=ccw)
    n = len(pts)

    cum: list[float] = [0.0]
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
    total = cum[-1]
    if total <= 1e-9:
        raise ValueError("OBLIQUE_SECTION_ZERO_PERIMETER: contour has zero length")

    resampled: list[Point2D] = []
    seg_idx = 0
    for k in range(count):
        target = total * k / count
        while seg_idx + 1 < n and cum[seg_idx + 1] < target:
            seg_idx += 1
        s0 = cum[seg_idx]
        s1 = cum[seg_idx + 1]
        t = 0.0 if s1 <= s0 else (target - s0) / (s1 - s0)
        p0 = pts[seg_idx]
        p1 = pts[(seg_idx + 1) % n]
        resampled.append((p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1])))

    if align_dir is not None:
        dx, dy = _validate_point2d(align_dir, "align_dir")
        dnorm = math.hypot(dx, dy)
        if dnorm <= 1e-12:
            raise ValueError("align_dir must be non-zero")
        ux, uy = dx / dnorm, dy / dnorm
        cx = sum(p[0] for p in resampled) / count
        cy = sum(p[1] for p in resampled) / count
        best_idx = max(
            range(count),
            key=lambda i: (resampled[i][0] - cx) * ux + (resampled[i][1] - cy) * uy,
        )
        resampled = resampled[best_idx:] + resampled[:best_idx]

    return resampled


def make_oblique_frame(
    origin: Sequence[float],
    normal: Sequence[float],
    *,
    u_hint: Sequence[float] = (1.0, 0.0, 0.0),
) -> ObliqueFrame:
    """Build a verified right-handed orthonormal oblique frame (``u x v = normal``)."""
    org = _validate_point3d(origin, "origin")
    n_raw = _validate_point3d(normal, "normal")
    n_len = _norm3(n_raw)
    if n_len <= 1e-9:
        raise ValueError("OBLIQUE_FRAME_ZERO_NORMAL: frame normal cannot be zero")
    n = (n_raw[0] / n_len, n_raw[1] / n_len, n_raw[2] / n_len)

    uh = _validate_point3d(u_hint, "u_hint")
    proj = _dot3(uh, n)
    u_raw = (uh[0] - proj * n[0], uh[1] - proj * n[1], uh[2] - proj * n[2])
    u_len = _norm3(u_raw)
    if u_len <= 1e-6:
        raise ValueError(
            "OBLIQUE_FRAME_COLLINEAR_HINT: u_hint is nearly collinear with frame normal"
        )
    u = (u_raw[0] / u_len, u_raw[1] / u_len, u_raw[2] / u_len)
    v = _cross3(n, u)
    v_len = _norm3(v)
    v = (v[0] / v_len, v[1] / v_len, v[2] / v_len)
    return ObliqueFrame(origin=org, u_axis=u, v_axis=v, normal=n)


def validate_oblique_frame_sequence(
    frames: Sequence[ObliqueFrame],
    *,
    min_spacing_mm: float = 0.05,
    min_normal_dot: float = 0.0,
) -> dict[str, Any]:
    """Fail-Closed check on a sequence of non-parallel oblique frames along a 3D spine."""
    if len(frames) < 2:
        raise ValueError("OBLIQUE_LOFT_TOO_FEW_FRAMES: at least 2 oblique frames are required")
    min_dist = math.inf
    min_dot = 1.0
    max_tilt_deg = 0.0
    for i, f in enumerate(frames):
        # Verify right-handed orthonormality
        c = _cross3(f.u_axis, f.v_axis)
        err = _norm3((c[0] - f.normal[0], c[1] - f.normal[1], c[2] - f.normal[2]))
        if err > 1e-4:
            raise ValueError(
                f"OBLIQUE_FRAME_NOT_RIGHT_HANDED: frame[{i}] |u x v - n|={err:.6f} > 1e-4"
            )
        if i == 0:
            continue
        prev = frames[i - 1]
        dist = _norm3(
            (
                f.origin[0] - prev.origin[0],
                f.origin[1] - prev.origin[1],
                f.origin[2] - prev.origin[2],
            )
        )
        if dist < min_spacing_mm:
            raise ValueError(
                f"OBLIQUE_FRAME_COINCIDENT: frames {i - 1} and {i} spacing "
                f"{dist:.4f} mm < {min_spacing_mm} mm"
            )
        ndot = _dot3(prev.normal, f.normal)
        if ndot <= min_normal_dot:
            raise ValueError(
                f"OBLIQUE_FRAME_NORMAL_FLIP: frames {i - 1} and {i} normal dot "
                f"{ndot:.4f} <= {min_normal_dot} (turn >= 90 deg)"
            )
        min_dist = min(min_dist, dist)
        min_dot = min(min_dot, ndot)
        tilt = math.degrees(math.acos(max(-1.0, min(1.0, ndot))))
        max_tilt_deg = max(max_tilt_deg, tilt)
    return {
        "frame_count": len(frames),
        "min_origin_spacing_mm": round(min_dist, 4),
        "min_adjacent_normal_dot": round(min_dot, 6),
        "max_adjacent_tilt_deg": round(max_tilt_deg, 3),
    }


def align_oblique_sections_3d(
    frames: Sequence[ObliqueFrame],
    sections_2d: Sequence[Sequence[Sequence[float]]],
    *,
    count: int = 20,
) -> tuple[list[list[Point2D]], dict[str, Any]]:
    """Resample and minimize 3D seam twist across a sequence of oblique-plane sections.

    Section 0 is aligned to ``+u``; each subsequent section ``i`` is cyclically
    shifted to minimize sum of squared 3D point-to-point distances to section
    ``i - 1``, preventing twist/self-intersection in multi-section oblique lofts.
    """
    if len(frames) != len(sections_2d):
        raise ValueError("frames and sections_2d must have identical length")
    frame_report = validate_oblique_frame_sequence(frames)

    rebuilt: list[list[Point2D]] = []
    prev_world: list[Point3D] | None = None
    shifts: list[int] = []
    for i, (frame, raw_sec) in enumerate(zip(frames, sections_2d, strict=True)):
        sec = resample_closed_section_arc_length(
            raw_sec,
            count=count,
            ccw=True,
            align_dir=(1.0, 0.0) if i == 0 else None,
        )
        if prev_world is None:
            shifts.append(0)
            rebuilt.append(sec)
            prev_world = [frame.to_world(p) for p in sec]
            continue

        world = [frame.to_world(p) for p in sec]
        best_shift = 0
        best_cost = math.inf
        for shift in range(count):
            cost = 0.0
            for k in range(count):
                a = prev_world[k]
                b = world[(k + shift) % count]
                dx, dy, dz = a[0] - b[0], a[1] - b[1], a[2] - b[2]
                cost += dx * dx + dy * dy + dz * dz
            if cost < best_cost:
                best_cost = cost
                best_shift = shift
        aligned = sec[best_shift:] + sec[:best_shift]
        shifts.append(best_shift)
        rebuilt.append(aligned)
        prev_world = [frame.to_world(p) for p in aligned]

    return rebuilt, {
        **frame_report,
        "sample_count": count,
        "cyclic_shifts": shifts,
    }


def split_section_for_panel_loft(
    rebuilt_closed_2d: Sequence[Sequence[float]],
) -> tuple[list[list[float]], list[list[float]]]:
    """Split an even-count rebuilt closed 2D loop into matching upper and lower open arcs.

    Both returned arcs start at index ``0`` and end at index ``N // 2`` (``N // 2 + 1``
    points each), so ``surface_loft(creation_route='resident_panel')`` builds
    twist-free top and bottom quilts whose side edges match identically.
    """
    n = len(rebuilt_closed_2d)
    if n < 4 or n % 2 != 0:
        raise ValueError(f"split_section_for_panel_loft requires an even count >= 4 (got {n})")
    half = n // 2
    top = [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in rebuilt_closed_2d[: half + 1]]
    bot_indices = [0] + list(range(n - 1, half - 1, -1))
    bot = [
        [round(float(rebuilt_closed_2d[idx][0]), 4), round(float(rebuilt_closed_2d[idx][1]), 4)]
        for idx in bot_indices
    ]
    return top, bot


def periodic_bspline_from_rebuilt_section(
    name: str,
    rebuilt_closed_2d: Sequence[Sequence[float]],
    *,
    compensate_cubic_shrink: bool = False,
) -> dict[str, Any]:
    """Build a closed periodic cubic ``b_spline`` sketch entity from rebuilt 2D points."""
    n = len(rebuilt_closed_2d)
    if n < 4:
        raise ValueError("periodic_bspline_from_rebuilt_section requires >= 4 points")
    pts = [(float(p[0]), float(p[1])) for p in rebuilt_closed_2d]
    if compensate_cubic_shrink:
        cx = sum(p[0] for p in pts) / n
        cy = sum(p[1] for p in pts) / n
        scale = 3.0 / (2.0 + math.cos(2.0 * math.pi / n))
        pts = [(cx + scale * (p[0] - cx), cy + scale * (p[1] - cy)) for p in pts]
    knots = [round(i / n, 8) for i in range(n + 1)]
    return {
        "name": name,
        "type": "b_spline",
        "degree": 3,
        "periodic": True,
        "control_points": [[round(p[0], 4), round(p[1], 4)] for p in pts],
        "knots": knots,
    }
