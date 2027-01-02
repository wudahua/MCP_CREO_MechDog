"""FEAT-301: Pure offline helpers for thin-wall enclosures, directional D-pad keys & exploded views.

Provides reusable, deterministic, zero-hardcoded-ID plan builders verified with PS5 DualSense V8:
1. ``screw_boss_ops``: Internal mounting screw bosses with optional coaxial pilot holes and radial
   gusset ribs anchored to a thin-wall shell floor/roof.
2. ``directional_arrow_outline_2d`` / ``directional_arrow_pocket_entities`` /
   ``directional_arrow_key_ops`` / ``directional_arrow_finish_op``: Slender tapered Sony-style
   directional shield/pentagon arrow keycaps with matching offset pockets, conformal inward thumb
   dish, shallow engraved outward directional triangle (``▲ ▼ ◄ ►``), and C2 bi-color finish.
3. ``exploded_assembly_ops``: Non-destructive Z-axis explosion transform for engineering
   assembly inspection views.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from creo_mechdog.parting_helpers import _offset_closed_polyline_xy, conformal_dish_cut_ops

_DIR_ANGLE_DEG = {
    "up": 0.0,
    "left": 90.0,
    "down": 180.0,
    "right": -90.0,
}

_DIR_VEC = {
    "up": (0.0, 1.0),
    "down": (0.0, -1.0),
    "left": (-1.0, 0.0),
    "right": (1.0, 0.0),
}


def _check_label_prefix(prefix: str) -> str:
    if not isinstance(prefix, str) or not prefix or not prefix[0].isalpha():
        raise ValueError("prefix must be a non-empty string starting with a letter")
    return prefix


def _rotate_2d(pts: list[list[float]], angle_deg: float) -> list[list[float]]:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return [[round(c * x - s * y, 4), round(s * x + c * y, 4)] for x, y in pts]


def screw_boss_ops(
    prefix: str,
    positions_xy: list[tuple[float, float]] | list[list[float]],
    *,
    base_z: float,
    top_z: float,
    outer_radius_mm: float,
    pilot_radius_mm: float | None = None,
    pilot_depth_mm: float | None = None,
    gusset_count: int = 0,
    gusset_length_mm: float = 0.0,
    gusset_thickness_mm: float = 1.0,
) -> list[dict[str, Any]]:
    """Build internal screw boss cylinders with optional coaxial pilot holes and radial gussets.

    ``base_z`` is the root plane embedded into or touching the shell inner wall; ``top_z`` is
    the boss face. Automatically handles upward bosses (``top_z > base_z``) and downward ceiling
    bosses (``top_z < base_z``).
    """
    _check_label_prefix(prefix)
    if not positions_xy:
        raise ValueError("positions_xy must contain at least one [x, y] coordinate")
    coords: list[tuple[float, float]] = []
    for idx, raw in enumerate(positions_xy):
        if len(raw) != 2:
            raise ValueError(f"positions_xy[{idx}] must be a [x, y] pair")
        x, y = float(raw[0]), float(raw[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(f"positions_xy[{idx}] must contain finite numbers")
        coords.append((x, y))

    bz, tz = float(base_z), float(top_z)
    ro = float(outer_radius_mm)
    if not all(math.isfinite(v) for v in (bz, tz, ro)):
        raise ValueError("base_z, top_z, and outer_radius_mm must be finite")
    height = abs(tz - bz)
    if height <= 1e-6:
        raise ValueError("top_z must differ from base_z")
    if ro <= 0.0:
        raise ValueError("outer_radius_mm must be > 0")

    if pilot_radius_mm is not None:
        rp = float(pilot_radius_mm)
        if not math.isfinite(rp) or rp <= 0.0 or rp >= ro:
            raise ValueError("pilot_radius_mm must satisfy 0 < pilot_radius_mm < outer_radius_mm")
    else:
        rp = None

    if pilot_depth_mm is not None:
        if rp is None:
            raise ValueError("pilot_depth_mm requires pilot_radius_mm")
        pd = float(pilot_depth_mm)
        if not math.isfinite(pd) or pd <= 0.0 or pd > height + 1e-6:
            raise ValueError("pilot_depth_mm must satisfy 0 < pilot_depth_mm <= boss height")
    else:
        pd = height if rp is not None else None

    if isinstance(gusset_count, bool) or not isinstance(gusset_count, int) or gusset_count < 0:
        raise ValueError("gusset_count must be a non-negative integer")
    gl = float(gusset_length_mm)
    gt = float(gusset_thickness_mm)
    if gusset_count > 0:
        if not (math.isfinite(gl) and math.isfinite(gt)) or gl <= 0.0 or gt <= 0.0:
            raise ValueError("gusset_length_mm and gusset_thickness_mm must be > 0")

    direction = "positive" if tz > bz else "negative"
    cut_direction = "negative" if tz > bz else "positive"

    boss_entities = [
        {
            "name": f"{prefix}_b{i}",
            "type": "circle",
            "center": [round(x, 4), round(y, 4)],
            "radius": round(ro, 4),
        }
        for i, (x, y) in enumerate(coords)
    ]
    ops: list[dict[str, Any]] = [
        {
            "op": "sketch",
            "label": f"{prefix}_sk",
            "plane": "XY",
            "offset": round(bz, 4),
            "entities": boss_entities,
        },
        {
            "op": "extrude",
            "label": f"{prefix}_add",
            "sketch": f"{prefix}_sk",
            "mode": "add",
            "direction": direction,
            "depth": round(height, 4),
        },
    ]

    if gusset_count > 0:
        g_entities: list[dict[str, Any]] = []
        hw = gt * 0.5
        r_in = max(0.2, ro * 0.55)
        r_out = ro + gl
        for i, (cx, cy) in enumerate(coords):
            for k in range(gusset_count):
                ang = 2.0 * math.pi * k / gusset_count
                ca, sa = math.cos(ang), math.sin(ang)
                local = [[r_in, -hw], [r_out, -hw], [r_out, hw], [r_in, hw]]
                world = [
                    [round(cx + ca * u - sa * v, 4), round(cy + sa * u + ca * v, 4)]
                    for u, v in local
                ]
                for e_idx in range(4):
                    g_entities.append(
                        {
                            "name": f"{prefix}_g{i}_{k}_{e_idx}",
                            "type": "line",
                            "start": world[e_idx],
                            "end": world[(e_idx + 1) % 4],
                        }
                    )
        g_height = round(height * 0.72, 4)
        ops.extend(
            [
                {
                    "op": "sketch",
                    "label": f"{prefix}_g_sk",
                    "plane": "XY",
                    "offset": round(bz, 4),
                    "entities": g_entities,
                },
                {
                    "op": "extrude",
                    "label": f"{prefix}_g_add",
                    "sketch": f"{prefix}_g_sk",
                    "mode": "add",
                    "direction": direction,
                    "depth": g_height,
                },
            ]
        )

    if rp is not None and pd is not None:
        hole_entities = [
            {
                "name": f"{prefix}_h{i}",
                "type": "circle",
                "center": [round(x, 4), round(y, 4)],
                "radius": round(rp, 4),
            }
            for i, (x, y) in enumerate(coords)
        ]
        # Start slightly past top_z to ensure clean planar opening without zero-thickness caps.
        pad = 0.05
        start_z = tz + pad if tz > bz else tz - pad
        ops.extend(
            [
                {
                    "op": "sketch",
                    "label": f"{prefix}_h_sk",
                    "plane": "XY",
                    "offset": round(start_z, 4),
                    "entities": hole_entities,
                },
                {
                    "op": "extrude",
                    "label": f"{prefix}_h_cut",
                    "sketch": f"{prefix}_h_sk",
                    "mode": "cut",
                    "direction": cut_direction,
                    "depth": round(pd + pad, 4),
                },
            ]
        )

    return ops


def directional_arrow_outline_2d(
    direction: str,
    *,
    tip_r: float = 2.0,
    tip_half_width: float = 0.35,
    shoulder_r: float = 4.7,
    outer_r: float = 9.2,
    half_width: float = 2.55,
    outer_chamfer: float = 0.95,
    center_r: float = 5.6,
) -> list[list[float]]:
    """Return a closed CCW 8-vertex tapered shield/arrow polygon in the key's local frame.

    The key is centered at ``center_r`` along ``direction`` (``"up"|"down"|"left"|"right"``),
    so its inward nose points toward ``(-center_r along direction)`` (the cross center) while
    its chamfered flat base faces outward.
    """
    if direction not in _DIR_ANGLE_DEG:
        raise ValueError(f"direction must be one of {sorted(_DIR_ANGLE_DEG)}, got {direction!r}")
    if not (0.0 < tip_r < shoulder_r < outer_r):
        raise ValueError("radii must satisfy 0 < tip_r < shoulder_r < outer_r")
    if not (0.0 < tip_half_width < half_width):
        raise ValueError("half-widths must satisfy 0 < tip_half_width < half_width")
    if not (0.0 < outer_chamfer < half_width and outer_chamfer < (outer_r - shoulder_r)):
        raise ValueError("outer_chamfer must be strictly smaller than half_width and flank length")

    up_pts = [
        [-tip_half_width, tip_r - center_r],
        [tip_half_width, tip_r - center_r],
        [half_width, shoulder_r - center_r],
        [half_width, outer_r - center_r - outer_chamfer],
        [half_width - outer_chamfer, outer_r - center_r],
        [-(half_width - outer_chamfer), outer_r - center_r],
        [-half_width, outer_r - center_r - outer_chamfer],
        [-half_width, shoulder_r - center_r],
    ]
    return _rotate_2d(up_pts, _DIR_ANGLE_DEG[direction])


def _polygon_to_line_entities(prefix: str, pts: list[list[float]]) -> list[dict[str, Any]]:
    n = len(pts)
    return [
        {
            "name": f"{prefix}_{i}",
            "type": "line",
            "start": [round(float(pts[i][0]), 4), round(float(pts[i][1]), 4)],
            "end": [round(float(pts[(i + 1) % n][0]), 4), round(float(pts[(i + 1) % n][1]), 4)],
        }
        for i in range(n)
    ]


def directional_arrow_pocket_entities(
    prefix: str,
    direction: str,
    *,
    clearance_mm: float = 0.30,
    tip_r: float = 2.0,
    tip_half_width: float = 0.35,
    shoulder_r: float = 4.7,
    outer_r: float = 9.2,
    half_width: float = 2.55,
    outer_chamfer: float = 0.95,
    center_r: float = 5.6,
) -> list[dict[str, Any]]:
    """Build closed pocket line entities matching ``directional_arrow_outline_2d`` + clearance."""
    _check_label_prefix(prefix)
    clr = float(clearance_mm)
    if not math.isfinite(clr) or clr < 0.0:
        raise ValueError("clearance_mm must be finite and >= 0")
    base = directional_arrow_outline_2d(
        direction,
        tip_r=tip_r,
        tip_half_width=tip_half_width,
        shoulder_r=shoulder_r,
        outer_r=outer_r,
        half_width=half_width,
        outer_chamfer=outer_chamfer,
        center_r=center_r,
    )
    shifted = _offset_closed_polyline_xy([(p[0], p[1]) for p in base], clr)
    return _polygon_to_line_entities(prefix, [[p[0], p[1]] for p in shifted])


def directional_arrow_key_ops(
    direction: str,
    *,
    z_base: float = -2.2,
    depth: float = 3.85,
    tip_r: float = 2.0,
    tip_half_width: float = 0.35,
    shoulder_r: float = 4.7,
    outer_r: float = 9.2,
    half_width: float = 2.55,
    outer_chamfer: float = 0.95,
    center_r: float = 5.6,
    dish_radius_mm: float = 8.4,
    dish_depth_mm: float = 0.58,
    icon_depth_mm: float = 0.30,
    edge_round_mm: float = 0.32,
) -> list[dict[str, Any]]:
    """Build a slender tapered D-pad arrow key with inward thumb dish and engraved ``▲▼◄►`` icon."""
    if direction not in _DIR_ANGLE_DEG:
        raise ValueError(f"direction must be one of {sorted(_DIR_ANGLE_DEG)}, got {direction!r}")
    z_top = round(float(z_base) + float(depth), 4)
    outline = directional_arrow_outline_2d(
        direction,
        tip_r=tip_r,
        tip_half_width=tip_half_width,
        shoulder_r=shoulder_r,
        outer_r=outer_r,
        half_width=half_width,
        outer_chamfer=outer_chamfer,
        center_r=center_r,
    )
    vx, vy = _DIR_VEC[direction]
    dish_center = (-vx * center_r, -vy * center_r)

    # Crisp outward-pointing directional triangle (base 2.1 mm, height 1.9 mm) centered on outer half
    tri_up = [
        [0.0, 2.05],
        [-1.05, 0.15],
        [1.05, 0.15],
    ]
    tri_pts = _rotate_2d(tri_up, _DIR_ANGLE_DEG[direction])
    cut_pad = 0.65

    ops: list[dict[str, Any]] = [
        {
            "op": "sketch",
            "label": "dp_sk",
            "plane": "XY",
            "offset": round(float(z_base), 4),
            "entities": _polygon_to_line_entities("da", outline),
        },
        {
            "op": "extrude",
            "label": "dp_body",
            "sketch": "dp_sk",
            "mode": "add",
            "direction": "positive",
            "depth": round(float(depth), 4),
        },
    ]
    if edge_round_mm > 0.0:
        ops.append(
            {
                "op": "round",
                "label": "dp_cap_roll",
                "size": round(float(edge_round_mm), 4),
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "z_range_mm": [z_top - 0.02, z_top + 0.02],
                            "expected_count": 8,
                        }
                    }
                ],
            }
        )
    ops.extend(
        conformal_dish_cut_ops(
            "dp_dish",
            center_xy=dish_center,
            z_top=z_top,
            dish_radius_mm=dish_radius_mm,
            dish_depth_mm=dish_depth_mm,
            outer_clearance_mm=2.5,
        )
    )
    ops.extend(
        [
            {
                "op": "sketch",
                "label": "dp_sym_sk",
                "plane": "XY",
                "offset": round(z_top + cut_pad, 4),
                "entities": _polygon_to_line_entities("dt", tri_pts),
            },
            {
                "op": "extrude",
                "label": "dp_sym_cut",
                "sketch": "dp_sym_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": round(float(icon_depth_mm) + cut_pad, 4),
            },
        ]
    )
    return ops


def directional_arrow_finish_op(
    *,
    body_rgb: list[float] | None = None,
    icon_rgb: list[float] | None = None,
    body_material: str = "satin",
    icon_material: str = "matte",
) -> dict[str, Any]:
    """C2 semantic-surface bi-color finish for engraved D-pad arrow keys (pearl white + dark icon)."""
    return {
        "op": "recolor_part",
        "assignments": [
            {
                "target": {"kind": "part"},
                "rgb": list(body_rgb or [0.92, 0.94, 0.97]),
                "material": body_material,
            },
            {
                "target": {
                    "kind": "surface",
                    "surface_selector": {
                        "feature": "dp_sym_cut",
                        "surface_filter": {
                            "type": "plane",
                            "normal": [0, 0, 1],
                            "normal_directed": False,
                        },
                    },
                },
                "rgb": list(icon_rgb or [0.20, 0.22, 0.26]),
                "material": icon_material,
            },
        ],
    }


def exploded_assembly_ops(
    ops: list[dict[str, Any]],
    z_offsets_by_label: dict[str, float],
) -> list[dict[str, Any]]:
    """Return a deep-copied assembly op list with per-component Z offsets for exploded views."""
    out = deepcopy(ops)
    for op in out:
        if op.get("op") != "assemble_component":
            continue
        label = op.get("label")
        dz = float(z_offsets_by_label.get(label, 0.0))
        if not math.isfinite(dz):
            raise ValueError(f"z offset for {label!r} must be finite")
        if abs(dz) <= 1e-12:
            continue
        tr = op.get("translation")
        if tr is None:
            op["translation"] = [0.0, 0.0, round(dz, 4)]
        else:
            op["translation"] = [float(tr[0]), float(tr[1]), round(float(tr[2]) + dz, 4)]
    return out


__all__ = [
    "directional_arrow_finish_op",
    "directional_arrow_key_ops",
    "directional_arrow_outline_2d",
    "directional_arrow_pocket_entities",
    "exploded_assembly_ops",
    "screw_boss_ops",
]
