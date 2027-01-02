"""FEAT-306: Pure offline helpers for vector emblems, staggered micro-holes & light blockers.

Provides reusable, deterministic, zero-hardcoded-ID sketch and plan builders verified with
PS5 DualSense V9.2:
1. ``vector_emblem_loops_entities``: Multi-loop 2D vector emblem/icon silhouette builder
   supporting nested islands/holes, strict closure/zero-area/short-edge/self-intersection
   Fail-Closed validation, and optional vertex filleting via ``rounded_polygon_entities``.
2. ``staggered_micro_hole_array_entities``: Centered staggered micro-hole array generator
   (e.g., 5+4 speaker grilles or cooling vents) with pairwise minimum web-thickness guard.
3. ``light_blocker_baffle_ops``: Internal matte light-blocker baffle plate builder with
   rounded outer boundary and mutually disjoint circular/polygon keep-out cutouts to prevent
   PCB color leakage through consumer-electronics seams and vent holes.
"""

from __future__ import annotations

import math
import re
from typing import Any

from .parting_helpers import rounded_polygon_entities
from .profile_diagnostics import validate_solid_profile

_PREFIX_RE = re.compile(r"^[a-z][a-z0-9_]{0,14}$")


def _check_prefix(prefix: str) -> str:
    if not isinstance(prefix, str) or not _PREFIX_RE.fullmatch(prefix):
        raise ValueError(
            "prefix must start with a lowercase letter and match ^[a-z][a-z0-9_]{0,14}$"
        )
    return prefix


def _check_finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number (booleans rejected)")
    out = float(value)
    if not math.isfinite(out) or abs(out) > 1e9:
        raise ValueError(f"{name} must be finite within ±1e9")
    return out


def _check_xy(raw: Any, name: str) -> tuple[float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise ValueError(f"{name} must be a 2-element [x, y] pair")
    return (_check_finite(raw[0], f"{name}[0]"), _check_finite(raw[1], f"{name}[1]"))


def _signed_area(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    return 0.5 * sum(
        pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)
    )


def _entity_length(ent: dict[str, Any]) -> float:
    kind = ent["type"]
    if kind == "line":
        return math.dist(ent["start"], ent["end"])
    if kind == "arc":
        r = float(ent["radius"])
        d = int(ent.get("dir", 1))
        a0 = float(ent["start_angle"])
        a1 = float(ent["end_angle"])
        sweep = ((a1 - a0) % 360.0) if d > 0 else ((a0 - a1) % 360.0)
        return r * math.radians(sweep)
    if kind == "circle":
        return 2.0 * math.pi * float(ent["radius"])
    return math.inf


def vector_emblem_loops_entities(
    prefix: str,
    loops: list[list[list[float]]] | list[list[tuple[float, float]]] | tuple[Any, ...],
    *,
    offset_xy: tuple[float, float] | list[float] = (0.0, 0.0),
    scale: float = 1.0,
    corner_radius_mm: float = 0.0,
    min_edge_mm: float = 0.08,
) -> list[dict[str, Any]]:
    """Build validated multi-loop 2D vector emblem/icon sketch entities.

    Supports disjoint islands and nested holes (e.g., 3D PS logo or fine-line engraved icons).
    Fail-Closed checks enforce closure, non-zero area, minimum edge/arc length, and zero
    self- or cross-loop intersections via ``validate_solid_profile``.
    """
    _check_prefix(prefix)
    ox, oy = _check_xy(offset_xy, "offset_xy")
    sc = _check_finite(scale, "scale")
    if sc <= 0.0:
        raise ValueError("scale must be strictly positive")
    cr = _check_finite(corner_radius_mm, "corner_radius_mm")
    if cr < 0.0:
        raise ValueError("corner_radius_mm must be >= 0")
    min_edge = _check_finite(min_edge_mm, "min_edge_mm")
    if min_edge <= 0.0:
        raise ValueError("min_edge_mm must be strictly positive")

    if not isinstance(loops, (list, tuple)) or not (1 <= len(loops) <= 32):
        raise ValueError("loops must be a sequence of 1..32 closed 2D point loops")

    all_entities: list[dict[str, Any]] = []
    for li, raw_loop in enumerate(loops):
        if not isinstance(raw_loop, (list, tuple)) or len(raw_loop) < 3:
            raise ValueError(f"loops[{li}] must contain at least 3 vertices")
        pts: list[tuple[float, float]] = []
        for vi, raw_pt in enumerate(raw_loop):
            x, y = _check_xy(raw_pt, f"loops[{li}][{vi}]")
            pts.append((ox + x * sc, oy + y * sc))
        if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1e-9:
            pts.pop()
        if len(pts) < 3:
            raise ValueError(f"loops[{li}] has fewer than 3 distinct vertices")
        if abs(_signed_area(pts)) <= 1e-6:
            raise ValueError(f"loops[{li}] is degenerate (zero area)")

        n = len(pts)
        for vi in range(n):
            seg_len = math.hypot(
                pts[(vi + 1) % n][0] - pts[vi][0],
                pts[(vi + 1) % n][1] - pts[vi][1],
            )
            if seg_len < min_edge:
                raise ValueError(
                    f"loops[{li}] edge {vi} length {seg_len:.4f} mm < min_edge_mm={min_edge:.4f}"
                )

        if cr > 0.0:
            loop_entities = rounded_polygon_entities(
                f"{prefix}{li}", [[p[0], p[1]] for p in pts], cr
            )
            for ent in loop_entities:
                elen = _entity_length(ent)
                if elen < min_edge:
                    raise ValueError(
                        f"loops[{li}] rounded entity {ent['name']} length "
                        f"{elen:.4f} mm < min_edge_mm={min_edge:.4f}"
                    )
        else:
            loop_entities = [
                {
                    "name": f"{prefix}{li}_{vi}",
                    "type": "line",
                    "start": [round(pts[vi][0], 6), round(pts[vi][1], 6)],
                    "end": [round(pts[(vi + 1) % n][0], 6), round(pts[(vi + 1) % n][1], 6)],
                }
                for vi in range(n)
            ]
        all_entities.extend(loop_entities)

    report = validate_solid_profile(all_entities, dimensioning="coordinates")
    if report["analysis"] != "complete" or report["closed_contour_count"] != len(loops):
        raise ValueError(
            f"invalid, self-intersecting, or touching emblem loops "
            f"(analysis={report['analysis']!r}, closed={report['closed_contour_count']}, "
            f"expected={len(loops)})"
        )
    return all_entities


def staggered_micro_hole_array_entities(
    prefix: str,
    rows: list[Any] | tuple[Any, ...],
    *,
    radius_mm: float,
    pitch_x_mm: float = 2.4,
    center_xy: tuple[float, float] | list[float] = (0.0, 0.0),
    min_web_mm: float = 0.20,
) -> list[dict[str, Any]]:
    """Build centered staggered micro-hole array circle entities (e.g., 5+4 speaker grille).

    Each item in ``rows`` may be ``(count, row_y)``, ``(count, row_y, row_pitch_x)``, or a dict
    ``{"count": int, "y": float, "pitch_x": optional float}``. Pairwise center spacing is
    verified against ``2 * radius_mm + min_web_mm``.
    """
    _check_prefix(prefix)
    r = _check_finite(radius_mm, "radius_mm")
    if r <= 0.0:
        raise ValueError("radius_mm must be strictly positive")
    default_px = _check_finite(pitch_x_mm, "pitch_x_mm")
    if default_px <= 0.0:
        raise ValueError("pitch_x_mm must be strictly positive")
    cx, cy = _check_xy(center_xy, "center_xy")
    min_web = _check_finite(min_web_mm, "min_web_mm")
    if min_web < 0.0:
        raise ValueError("min_web_mm must be >= 0")

    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("rows must be a non-empty sequence of row specifications")

    centers: list[tuple[float, float]] = []
    entities: list[dict[str, Any]] = []
    for ri, row in enumerate(rows):
        if isinstance(row, dict):
            if "count" not in row or "y" not in row:
                raise ValueError(f"rows[{ri}] dict requires 'count' and 'y'")
            count_raw = row["count"]
            row_y_raw = row["y"]
            row_px_raw = row.get("pitch_x", default_px)
        elif isinstance(row, (list, tuple)) and len(row) in (2, 3):
            count_raw = row[0]
            row_y_raw = row[1]
            row_px_raw = row[2] if len(row) == 3 else default_px
        else:
            raise ValueError(
                f"rows[{ri}] must be (count, y[, pitch_x]) or {{'count','y'[,'pitch_x']}}"
            )
        if isinstance(count_raw, bool) or not isinstance(count_raw, int) or count_raw < 1:
            raise ValueError(f"rows[{ri}].count must be an integer >= 1")
        row_y = _check_finite(row_y_raw, f"rows[{ri}].y")
        row_px = _check_finite(row_px_raw, f"rows[{ri}].pitch_x")
        if row_px <= 0.0:
            raise ValueError(f"rows[{ri}].pitch_x must be strictly positive")

        y = cy + row_y
        for ci in range(count_raw):
            x = cx + (ci - (count_raw - 1) * 0.5) * row_px
            centers.append((x, y))
            entities.append(
                {
                    "name": f"{prefix}_{ri}_{ci}",
                    "type": "circle",
                    "center": [round(x, 4), round(y, 4)],
                    "radius": round(r, 4),
                }
            )

    min_center_dist = 2.0 * r + min_web
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            dist = math.hypot(centers[i][0] - centers[j][0], centers[i][1] - centers[j][1])
            if dist < min_center_dist - 1e-9:
                raise ValueError(
                    f"hole spacing {dist:.4f} mm < required {min_center_dist:.4f} mm "
                    f"(2*radius_mm + min_web_mm)"
                )

    report = validate_solid_profile(entities, dimensioning="coordinates")
    if report["analysis"] != "complete" or report["closed_contour_count"] != len(entities):
        raise ValueError("staggered micro-hole array failed closed-contour validation")
    return entities


def light_blocker_baffle_ops(
    prefix: str,
    outer_contour_xy: list[list[float]] | list[tuple[float, float]],
    *,
    z_bottom_mm: float,
    thickness_mm: float,
    corner_radii: float | list[float] = 0.0,
    circular_cutouts: list[Any] | tuple[Any, ...] = (),
    polygon_cutouts: list[Any] | tuple[Any, ...] = (),
) -> list[dict[str, Any]]:
    """Build an internal matte light-blocker baffle plate with disjoint keep-out cutouts.

    ``outer_contour_xy`` is extruded from ``z_bottom_mm`` upward by ``thickness_mm``.
    Optional ``circular_cutouts`` (``(cx, cy, r)`` or ``{"center": [cx, cy], "radius": r}``)
    and ``polygon_cutouts`` (point list or ``{"points": [...], "corner_radii": ...}``) are
    validated as mutually disjoint closed loops before emitting a single through-cut.
    """
    _check_prefix(prefix)
    zb = _check_finite(z_bottom_mm, "z_bottom_mm")
    th = _check_finite(thickness_mm, "thickness_mm")
    if th <= 0.0:
        raise ValueError("thickness_mm must be strictly positive")

    outer_entities = rounded_polygon_entities(f"{prefix}_o", outer_contour_xy, corner_radii)
    ops: list[dict[str, Any]] = [
        {
            "op": "sketch",
            "label": f"{prefix}_sk",
            "plane": "XY",
            "offset": round(zb, 4),
            "entities": outer_entities,
            "dimensioning": "coordinates",
        },
        {
            "op": "extrude",
            "label": f"{prefix}_body",
            "sketch": f"{prefix}_sk",
            "mode": "add",
            "direction": "positive",
            "depth": round(th, 4),
        },
    ]

    cut_entities: list[dict[str, Any]] = []
    expected_loops = 0
    for i, item in enumerate(circular_cutouts):
        if isinstance(item, dict):
            if "center" not in item or "radius" not in item:
                raise ValueError(f"circular_cutouts[{i}] dict requires 'center' and 'radius'")
            ccx, ccy = _check_xy(item["center"], f"circular_cutouts[{i}].center")
            cr = _check_finite(item["radius"], f"circular_cutouts[{i}].radius")
        elif isinstance(item, (list, tuple)) and len(item) == 3:
            ccx = _check_finite(item[0], f"circular_cutouts[{i}][0]")
            ccy = _check_finite(item[1], f"circular_cutouts[{i}][1]")
            cr = _check_finite(item[2], f"circular_cutouts[{i}][2]")
        else:
            raise ValueError(
                f"circular_cutouts[{i}] must be (cx, cy, r) or {{'center': [cx, cy], 'radius': r}}"
            )
        if cr <= 0.0:
            raise ValueError(f"circular_cutouts[{i}] radius must be strictly positive")
        cut_entities.append(
            {
                "name": f"{prefix}_cc{i}",
                "type": "circle",
                "center": [round(ccx, 4), round(ccy, 4)],
                "radius": round(cr, 4),
            }
        )
        expected_loops += 1

    for i, item in enumerate(polygon_cutouts):
        if isinstance(item, dict):
            if "points" not in item:
                raise ValueError(f"polygon_cutouts[{i}] dict requires 'points'")
            pts = item["points"]
            radii = item.get("corner_radii", 0.0)
        else:
            pts = item
            radii = 0.0
        cut_entities.extend(rounded_polygon_entities(f"{prefix}_cp{i}", pts, radii))
        expected_loops += 1

    if cut_entities:
        report = validate_solid_profile(cut_entities, dimensioning="coordinates")
        if report["analysis"] != "complete" or report["closed_contour_count"] != expected_loops:
            raise ValueError(
                f"light-blocker cutouts must be mutually disjoint valid loops "
                f"(analysis={report['analysis']!r}, closed={report['closed_contour_count']}, "
                f"expected={expected_loops})"
            )
        pad = 0.2
        ops.extend(
            [
                {
                    "op": "sketch",
                    "label": f"{prefix}_cut_sk",
                    "plane": "XY",
                    "offset": round(zb + th + pad, 4),
                    "entities": cut_entities,
                    "dimensioning": "coordinates",
                },
                {
                    "op": "extrude",
                    "label": f"{prefix}_cut",
                    "sketch": f"{prefix}_cut_sk",
                    "mode": "cut",
                    "direction": "negative",
                    "depth": round(th + 2.0 * pad, 4),
                },
            ]
        )
    return ops


__all__ = [
    "light_blocker_baffle_ops",
    "staggered_micro_hole_array_entities",
    "vector_emblem_loops_entities",
]
