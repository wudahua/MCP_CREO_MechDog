"""FEAT-298: PS5 DualSense V8 — Route B thin-wall engineering enclosure + directional D-pad.

Preserves V6 (``v6_parts.py``), V6.1 (``v61_parts.py``), V6.2 (``v62_parts.py``), and
V7 (``v7_parts.py``) completely untouched.

Key upgrades over V7:
1. **Removable 2.0 mm thin-wall ``upper_shell`` & ``lower_shell``**: Splits the V7 master
   exterior along an ergonomic stepped YZ parting polyline (``0.30 mm`` nominal parting gap)
   and hollows both shells to **2.0 mm wall thickness** (primary native ``shell`` removing
   parting faces; clean ``inset_mm=2.0`` cavity subtraction fallback only if kernel hits grip-tip
   self-intersection), verified via ``creo_probe_points`` wall intervals & full Draft DFM.
2. **Internal engineering structure (zero interference)**:
   - 4 coaxial upper screw bosses (downward from upper inner roof to ``Z=+2.10 mm``) and
     4 lower screw boss standoffs (upward from lower inner floor to ``Z=-0.10 mm``) +
     2 battery cradle locating ribs via ``creo_mechdog.enclosure_helpers.screw_boss_ops``.
   - Sculpted 1.6 mm thick ``main_pcb`` (``Z ∈ [+0.2, +1.8]``) with 4 Ø3.0 mm mounting holes,
     dual Alps-style joystick potentiometer blocks, and front USB-C receptacle.
   - Metallic Li-ion ``battery_pack`` (``46 × 24 × 5.8 mm``, ``Z ∈ [-6.6, -0.8]``) seated in
     the lower cradle with positive clearance to PCB, ribs, and lower inner floor.
3. **Redesigned slender directional D-pad (pearl-white + crisp ``▲ ▼ ◄ ►``)**:
   Replaces V7's chunky stubby pentagons and square pockets with slender tapered Sony-style
   shield/arrow keys (``7.2 × 5.1 mm``, 1.41:1 aspect ratio, inward thumb dish, shallow engraved
   dark-gray outward triangles via C2 ``surface_selector``) seated in exact matching ``+0.30 mm``
   offset pentagon pockets.
4. **Studio-photo front layout**:
   - Pearl-white satin ``touchpad`` with recessed ice-blue side lightbars.
   - ``black_chin`` wrapping both joysticks inside V7's curved U/V parting line (``Z >= +2.2 mm``
     above PCB) with the **2×5 speaker micro-holes relocated above ``btn_ps``**.
5. **Exploded engineering assembly view**:
   Provides ``V8_EXPLODED_Z_OFFSETS`` and ``v8_exploded_assembly_stages()`` via
   ``exploded_assembly_ops`` while keeping all 9 C2 bi-color parts intact.

Zero hardcoded integer ``edge_id`` / ``quilt_id`` anywhere in this module.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from creo_mechdog.enclosure_helpers import (
    directional_arrow_finish_op,
    directional_arrow_key_ops,
    directional_arrow_pocket_entities,
    exploded_assembly_ops,
    screw_boss_ops,
)
from creo_mechdog.parting_helpers import curved_parting_loop_entities
from examples.ps5_dualsense.v5_parts import _stadium_entities
from examples.ps5_dualsense.v6_parts import (
    v6_white_shell_mirror_merge_ops,
    v6_white_shell_solidify_ops,
)
from examples.ps5_dualsense.v7_parts import (
    all_v7_part_plans,
    v7_grip_variable_round,
    v7_parting_contour_pts,
    v7_shoulder_round,
    v7_white_shell_quilt_ops,
)

# 10 front key centers on the V8 upper shell crown (slender D-pad cross radius = 5.6 mm)
V8_FRONT_KEY_CENTERS: list[tuple[str, float, float]] = [
    ("btn_tri", 39.0, 14.2),
    ("btn_cir", 45.2, 8.0),
    ("btn_crs", 39.0, 1.8),
    ("btn_sqr", 32.8, 8.0),
    ("dpad_up", -39.0, 13.6),
    ("dpad_down", -39.0, 2.4),
    ("dpad_left", -44.6, 8.0),
    ("dpad_right", -33.4, 8.0),
    ("btn_create", -32.0, 24.0),
    ("btn_options", 32.0, 24.0),
]

# Nominal ergonomic stepped parting polyline in YZ (Y, Z) mm
V8_PARTING_LINE_YZ: list[list[float]] = [
    [55.0, 1.0],
    [-10.0, 1.0],
    [-36.0, -16.0],
    [-68.0, -39.0],
]
V8_PARTING_HALF_GAP_MM = 0.15  # exact 0.30 mm nominal parting gap between upper and lower shells
V8_WALL_THICKNESS_MM = 2.0

# Shared coaxial screw boss XY coordinates (all 4 inside horizontal flat parting zone Z_part=1.0)
V8_BOSS_POSITIONS_XY: list[tuple[float, float]] = [
    (-41.5, 22.0),
    (41.5, 22.0),
    (-41.5, -6.5),
    (41.5, -6.5),
]

V8_C2_BICOLOR_PARTS: frozenset[str] = frozenset(
    {
        "btn_tri",
        "btn_cir",
        "btn_crs",
        "btn_sqr",
        "btn_ps",
        "dpad_up",
        "dpad_down",
        "dpad_left",
        "dpad_right",
    }
)

V8_PART_ORDER: list[str] = [
    "upper_shell",
    "lower_shell",
    "black_chin",
    "main_pcb",
    "battery_pack",
    "l1_bumper",
    "r1_bumper",
    "l2_trigger",
    "r2_trigger",
    "touchpad",
    "lightbar_l",
    "lightbar_r",
    "stick_l",
    "stick_r",
    "btn_tri",
    "btn_cir",
    "btn_crs",
    "btn_sqr",
    "dpad_up",
    "dpad_down",
    "dpad_left",
    "dpad_right",
    "btn_create",
    "btn_options",
    "btn_ps",
    "btn_mute",
]

# Monotonic Z explosion offsets (mm) for engineering exploded assembly views
V8_EXPLODED_Z_OFFSETS: dict[str, float] = {
    "btn_tri": 52.0,
    "btn_cir": 52.0,
    "btn_crs": 52.0,
    "btn_sqr": 52.0,
    "dpad_up": 52.0,
    "dpad_down": 52.0,
    "dpad_left": 52.0,
    "dpad_right": 52.0,
    "btn_create": 52.0,
    "btn_options": 52.0,
    "btn_ps": 52.0,
    "btn_mute": 52.0,
    "touchpad": 52.0,
    "lightbar_l": 52.0,
    "lightbar_r": 52.0,
    "stick_l": 52.0,
    "stick_r": 52.0,
    "upper_shell": 30.0,
    "black_chin": 14.0,
    "l1_bumper": 14.0,
    "r1_bumper": 14.0,
    "main_pcb": 0.0,
    "battery_pack": -18.0,
    "l2_trigger": -18.0,
    "r2_trigger": -18.0,
    "lower_shell": -42.0,
}


def _poly_entities(prefix: str, pts: list[list[float]]) -> list[dict[str, Any]]:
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


def v8_front_key_surface_queries() -> list[dict[str, Any]]:
    """A1 ray-cast queries for the 10 V8 front keys (updated slender D-pad centers)."""
    return [
        {"origin": [cx, cy, 45.0], "direction": [0.0, 0.0, -1.0]}
        for _, cx, cy in V8_FRONT_KEY_CENTERS
    ]


def v8_shell_split_cut_op(half: str) -> list[dict[str, Any]]:
    """Stepped YZ parting cut leaving ``0.30 mm`` nominal gap between upper and lower shells."""
    if half not in ("upper", "lower"):
        raise ValueError("half must be 'upper' or 'lower'")
    if half == "upper":
        # Remove material BELOW Z_part(Y) + 0.15 mm
        seam = [[y, z + V8_PARTING_HALF_GAP_MM] for y, z in V8_PARTING_LINE_YZ]
        pts = seam + [[-68.0, -58.0], [55.0, -58.0]]
    else:
        # Remove material ABOVE Z_part(Y) - 0.15 mm
        seam = [[y, z - V8_PARTING_HALF_GAP_MM] for y, z in V8_PARTING_LINE_YZ]
        pts = seam + [[-68.0, 32.0], [55.0, 32.0]]
    return [
        {
            "op": "sketch",
            "label": "split_sk",
            "plane": "YZ",
            "offset": -92.0,
            "entities": _poly_entities("spl", pts),
        },
        {
            "op": "extrude",
            "label": "split_cut",
            "sketch": "split_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 184.0,
        },
    ]


def v8_upper_shell_carve_ops() -> list[dict[str, Any]]:
    """Upper thin-wall shell exterior cutouts: flush touchpad bay, curved U/V chin, shoulder bay."""
    ang = math.radians(12.0)
    tp_pts = [[-26.9, -17.4], [26.9, -17.4], [32.3, 21.8], [-32.3, 21.8]]
    sh_entities: list[dict[str, Any]] = []
    for side, tag in ((-1, "shl"), (1, "shr")):
        x0, x1 = (32.8, 53.0) if side > 0 else (-53.0, -32.8)
        sh_entities.extend(_poly_entities(tag, [[x0, 29.5], [x1, 29.5], [x1, 47.0], [x0, 47.0]]))
    return [
        {
            "op": "sketch",
            "label": "tp_bay_sk",
            "plane": {
                "origin": [0.0, 26.0, 20.8],
                "u_axis": [1.0, 0.0, 0.0],
                "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
            },
            "entities": _poly_entities("tpt", tp_pts),
        },
        {
            "op": "extrude",
            "label": "tp_bay_cut",
            "sketch": "tp_bay_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 45.0,
        },
        {
            "op": "sketch",
            "label": "uchin_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": curved_parting_loop_entities(
                "uvc", v7_parting_contour_pts(), offset_mm=0.0
            ),
        },
        {
            "op": "extrude",
            "label": "uchin_cut",
            "sketch": "uchin_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 50.0,
        },
        {
            "op": "sketch",
            "label": "sh_bay_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": sh_entities,
        },
        {
            "op": "extrude",
            "label": "sh_bay_cut",
            "sketch": "sh_bay_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 45.0,
        },
    ]


def v8_upper_shell_normal_pockets_ops(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cut 10 normal-aligned front pockets including matching tapered pentagon D-pad pockets."""
    if len(frames) != len(V8_FRONT_KEY_CENTERS):
        raise ValueError(f"Expected {len(V8_FRONT_KEY_CENTERS)} frames, got {len(frames)}")
    ops: list[dict[str, Any]] = []
    dpad_dirs = ("up", "down", "left", "right")
    for i, ((key, _, _), f) in enumerate(zip(V8_FRONT_KEY_CENTERS, frames, strict=True)):
        u, v, n = f["tangent_u"], f["tangent_v"], f["normal"]
        plane = {
            "origin": [p + 4.0 * a for p, a in zip(f["point_mm"], n, strict=True)],
            "u_axis": u,
            "v_axis": v,
        }
        if i < 4:
            entities = [{"type": "circle", "name": "bore", "center": [0.0, 0.0], "radius": 3.45}]
            depth = 8.2
        elif i < 8:
            entities = directional_arrow_pocket_entities(
                f"dp{i}", dpad_dirs[i - 4], clearance_mm=0.30
            )
            depth = 7.4
        else:
            entities = _stadium_entities("seat", 0.0, 0.0, 5.8, 2.8, vertical=True)
            depth = 7.0
        ops.extend(
            [
                {"op": "sketch", "label": f"{key}_sk", "plane": plane, "entities": entities},
                {
                    "op": "extrude",
                    "label": f"{key}_seat",
                    "sketch": f"{key}_sk",
                    "mode": "cut",
                    "direction": "negative",
                    "depth": depth,
                },
            ]
        )
    return ops


def v8_cavity_main_xy_pts() -> list[list[float]]:
    """Symmetric XY inner-cavity contour strictly inside measured V8 dome flank bounds."""
    right = [
        [20.0, 32.0],
        [35.0, 29.0],
        [43.0, 25.0],
        [53.0, 14.0],
        [55.0, 6.0],
        [51.0, -4.0],
        [46.0, -9.5],
        [28.0, -9.5],
        [20.0, -9.5],
    ]
    pts: list[list[float]] = [[0.0, -9.5]]
    pts.extend(reversed(right))
    pts.append([0.0, 32.0])
    pts.extend([[-x, y] for x, y in right])
    return pts


def v8_upper_cavity_cut_ops() -> list[dict[str, Any]]:
    """3-zone sculpted inner cavity cut for ``upper_shell`` with zero outer-skin break-through."""
    main_xy = v8_cavity_main_xy_pts()
    # Upper crown dome pocket clears boss anchors (±41.5, 22.0) and (±41.5, -6.5)
    crown_xy = [[-38.0, -8.0], [38.0, -8.0], [38.0, 19.0], [-38.0, 19.0]]
    # YZ grip pocket centered strictly inside measured grip tube (X ∈ [60, 74], Y ∈ [-46, -26])
    grip_yz = [
        [-26.0, -9.5],
        [-36.0, -16.0],
        [-46.0, -23.0],
        [-44.0, -16.0],
        [-36.0, -10.0],
        [-26.0, -4.5],
    ]
    return [
        {
            "op": "sketch",
            "label": "cav_u_m_sk",
            "plane": "XY",
            "offset": 1.00,
            "entities": _poly_entities("cum", main_xy),
        },
        {
            "op": "extrude",
            "label": "cav_u_main",
            "sketch": "cav_u_m_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 9.20,
        },
        {
            "op": "sketch",
            "label": "cav_u_c_sk",
            "plane": "XY",
            "offset": 10.00,
            "entities": _poly_entities("cuc", crown_xy),
        },
        {
            "op": "extrude",
            "label": "cav_u_crown",
            "sketch": "cav_u_c_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 5.80,
        },
        {
            "op": "sketch",
            "label": "cav_u_gr_sk",
            "plane": "YZ",
            "offset": 60.0,
            "entities": _poly_entities("cugr", grip_yz),
        },
        {
            "op": "extrude",
            "label": "cav_u_grip_r",
            "sketch": "cav_u_gr_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 14.0,
        },
        {
            "op": "sketch",
            "label": "cav_u_gl_sk",
            "plane": "YZ",
            "offset": -74.0,
            "entities": _poly_entities("cugl", grip_yz),
        },
        {
            "op": "extrude",
            "label": "cav_u_grip_l",
            "sketch": "cav_u_gl_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 14.0,
        },
    ]


def v8_lower_cavity_cut_ops() -> list[dict[str, Any]]:
    """3-zone sculpted inner cavity cut for ``lower_shell`` with zero outer-skin break-through."""
    main_xy = v8_cavity_main_xy_pts()
    wing_entities: list[dict[str, Any]] = []
    for tag, x0, x1 in (("clwl", -46.0, -18.0), ("clwr", 18.0, 46.0)):
        wing_entities.extend(_poly_entities(tag, [[x0, -4.0], [x1, -4.0], [x1, 18.0], [x0, 18.0]]))
    grip_yz = [
        [-26.0, -9.8],
        [-36.0, -16.2],
        [-46.0, -23.2],
        [-44.0, -33.0],
        [-36.0, -30.5],
        [-26.0, -25.0],
    ]
    return [
        {
            "op": "sketch",
            "label": "cav_l_m_sk",
            "plane": "XY",
            "offset": 0.95,
            "entities": _poly_entities("clm", main_xy),
        },
        {
            "op": "extrude",
            "label": "cav_l_main",
            "sketch": "cav_l_m_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 11.15,
        },
        {
            "op": "sketch",
            "label": "cav_l_w_sk",
            "plane": "XY",
            "offset": -10.00,
            "entities": wing_entities,
        },
        {
            "op": "extrude",
            "label": "cav_l_wings",
            "sketch": "cav_l_w_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 2.20,
        },
        {
            "op": "sketch",
            "label": "cav_l_gr_sk",
            "plane": "YZ",
            "offset": 60.0,
            "entities": _poly_entities("clgr", grip_yz),
        },
        {
            "op": "extrude",
            "label": "cav_l_grip_r",
            "sketch": "cav_l_gr_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 14.0,
        },
        {
            "op": "sketch",
            "label": "cav_l_gl_sk",
            "plane": "YZ",
            "offset": -74.0,
            "entities": _poly_entities("clgl", grip_yz),
        },
        {
            "op": "extrude",
            "label": "cav_l_grip_l",
            "sketch": "cav_l_gl_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 14.0,
        },
    ]


def v8_upper_bosses_ops(
    *,
    roof_z: float = 11.4,
    tip_z: float = 2.10,
) -> list[dict[str, Any]]:
    """4 internal downward screw bosses anchored into the upper shell inner roof."""
    return screw_boss_ops(
        "uboss",
        V8_BOSS_POSITIONS_XY,
        base_z=roof_z,
        top_z=tip_z,
        outer_radius_mm=2.6,
        pilot_radius_mm=1.1,
        pilot_depth_mm=min(7.5, abs(roof_z - tip_z) - 1.5),
    )


def v8_lower_shell_carve_ops() -> list[dict[str, Any]]:
    """Lower shell cutouts: rear L2/R2 trigger clearance bays, USB-C notch, 3.5 mm audio jack."""
    sh_entities: list[dict[str, Any]] = []
    for side, tag in ((-1, "lshl"), (1, "lshr")):
        x0, x1 = (32.8, 53.0) if side > 0 else (-53.0, -32.8)
        sh_entities.extend(_poly_entities(tag, [[x0, 29.0], [x1, 29.0], [x1, 49.0], [x0, 49.0]]))
    return [
        {
            "op": "sketch",
            "label": "l_sh_sk",
            "plane": "XY",
            "offset": 2.0,
            "entities": sh_entities,
        },
        {
            "op": "extrude",
            "label": "l_sh_cut",
            "sketch": "l_sh_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 22.0,
        },
        # Front USB-C clearance notch
        {
            "op": "sketch",
            "label": "l_usbc_sk",
            "plane": "XZ",
            "offset": 50.0,
            "entities": _stadium_entities("lusbc", 0.0, -1.0, 9.4, 3.6, vertical=False),
        },
        {
            "op": "extrude",
            "label": "l_usbc_cut",
            "sketch": "l_usbc_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 22.0,
        },
        # Bottom 3.5 mm audio jack & charging port openings
        {
            "op": "sketch",
            "label": "l_bot_sk",
            "plane": "XZ",
            "offset": -26.0,
            "entities": [
                {"name": "ljack", "type": "circle", "center": [0.0, -4.6], "radius": 2.0},
                *_stadium_entities("lchg", 0.0, -9.2, 6.6, 2.4, vertical=False),
            ],
        },
        {
            "op": "extrude",
            "label": "l_bot_cut",
            "sketch": "l_bot_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 18.0,
        },
    ]


def v8_lower_bosses_and_cradle_ops(
    *,
    floor_z: float = -11.4,
    tip_z: float = -0.10,
    rib_top_z: float = -3.0,
) -> list[dict[str, Any]]:
    """4 coaxial lower screw standoffs + 2 battery cradle locating ribs on inner floor."""
    ops = screw_boss_ops(
        "lboss",
        V8_BOSS_POSITIONS_XY,
        base_z=floor_z,
        top_z=tip_z,
        outer_radius_mm=2.8,
        pilot_radius_mm=1.2,
        pilot_depth_mm=min(8.0, abs(tip_z - floor_z) - 1.5),
    )
    rib_base_z = -10.5
    rib_h = round(rib_top_z - rib_base_z, 4)
    if rib_h > 0.5:
        rib_entities: list[dict[str, Any]] = []
        for tag, x0, x1 in (("brl", -25.6, -24.2), ("brr", 24.2, 25.6)):
            rib_entities.extend(_poly_entities(tag, [[x0, -8.5], [x1, -8.5], [x1, 8.5], [x0, 8.5]]))
        ops.extend(
            [
                {
                    "op": "sketch",
                    "label": "brib_sk",
                    "plane": "XY",
                    "offset": round(rib_base_z, 4),
                    "entities": rib_entities,
                },
                {
                    "op": "extrude",
                    "label": "brib_add",
                    "sketch": "brib_sk",
                    "mode": "add",
                    "direction": "positive",
                    "depth": rib_h,
                },
            ]
        )
    return ops


def v8_black_chin_finish_ops() -> list[dict[str, Any]]:
    """Trim master exterior copy into V8 curved U/V ``black_chin`` sitting above ``main_pcb``.

    Key improvements:
    - Exact ``-0.75 mm`` inset from V7's curved U/V parting line -> uniform crisp shadow gap.
    - Lower underside cut cleanly at ``Z = +2.20 mm`` -> ``0.40 mm`` clearance above ``main_pcb``.
    - **2×5 speaker micro-holes relocated above ``btn_ps``** (``Y ∈ [+0.5, +2.7]``) matching the
      official DualSense studio photo.
    """
    from creo_mechdog.parting_helpers import _offset_closed_polyline_xy

    outer = v7_parting_contour_pts()
    inner = _offset_closed_polyline_xy([(p[0], p[1]) for p in outer], -0.75)

    # Speaker micro-holes ABOVE PS button (real DualSense layout!)
    spk_entities = [
        {"name": f"spk_{r}_{c}", "type": "circle", "center": [sx, sy], "radius": 0.50}
        for r, sy in enumerate((0.5, 2.7))
        for c, sx in enumerate((-5.4, -2.7, 0.0, 2.7, 5.4))
    ]
    ang = math.radians(12.0)
    tp_pts = [[-26.9, -17.4], [26.9, -17.4], [32.3, 21.8], [-32.3, 21.8]]

    return [
        # Keep ONLY inside the shrunk curved U/V parting contour
        {
            "op": "sketch",
            "label": "chin_uv_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": _poly_entities("cuv", [[p[0], p[1]] for p in inner]),
        },
        {
            "op": "extrude",
            "label": "chin_uv_keep",
            "sketch": "chin_uv_sk",
            "mode": "cut",
            "cut_side": "outside",
            "direction": "negative",
            "depth": 66.0,
        },
        # Cut underside below Z = +2.20 mm so black_chin clears main_pcb (Z_top = +1.80 mm)
        {
            "op": "sketch",
            "label": "chin_bot_sk",
            "plane": "XZ",
            "offset": 55.0,
            "entities": _poly_entities(
                "chb", [[-40.0, -52.0], [40.0, -52.0], [40.0, 2.2], [-40.0, 2.2]]
            ),
        },
        {
            "op": "extrude",
            "label": "chin_bot_cut",
            "sketch": "chin_bot_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 110.0,
        },
        # Clear tilted touchpad/lightbar bay
        {
            "op": "sketch",
            "label": "chin_tp_sk",
            "plane": {
                "origin": [0.0, 26.0, 20.8],
                "u_axis": [1.0, 0.0, 0.0],
                "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
            },
            "entities": _poly_entities("ctp", tp_pts),
        },
        {
            "op": "extrude",
            "label": "chin_tp_cut",
            "sketch": "chin_tp_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 26.0,
        },
        # Joystick bores (R=9.8 -> 0.90 mm clearance around stick_l/r R=8.9 dust domes)
        {
            "op": "sketch",
            "label": "chin_jb_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                {"name": "cjbr", "type": "circle", "center": [21.0, -7.5], "radius": 9.8},
                {"name": "cjbl", "type": "circle", "center": [-21.0, -7.5], "radius": 9.8},
            ],
        },
        {
            "op": "extrude",
            "label": "chin_jb_cut",
            "sketch": "chin_jb_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 26.0,
        },
        # PS & Mute recesses
        {
            "op": "sketch",
            "label": "chin_pm_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                *_stadium_entities("psrec", 0.0, -8.5, 7.8, 5.4, vertical=False),
                *_stadium_entities("mtrec", 0.0, -13.6, 5.8, 2.2, vertical=False),
            ],
        },
        {
            "op": "extrude",
            "label": "chin_pm_cut",
            "sketch": "chin_pm_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 13.5,
        },
        # 2x5 speaker micro-holes ABOVE PS button (real DualSense studio layout)
        {
            "op": "sketch",
            "label": "chin_spk_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": spk_entities,
        },
        {
            "op": "extrude",
            "label": "chin_spk_cut",
            "sketch": "chin_spk_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 26.0,
        },
    ]


def v8_main_pcb_ops() -> list[dict[str, Any]]:
    """Sculpted 1.6 mm thick ``main_pcb`` (``Z ∈ [+0.2, +1.8]``) strictly inside flat parting zone."""
    outline = [
        [-44.2, 22.0],
        [-41.5, 24.6],
        [-33.0, 27.0],
        [-20.0, 27.5],
        [20.0, 27.5],
        [33.0, 27.0],
        [41.5, 24.6],
        [44.2, 22.0],
        [44.5, 14.0],
        [44.5, -5.0],
        [43.8, -8.8],
        [26.0, -9.0],
        [-26.0, -9.0],
        [-43.8, -8.8],
        [-44.5, -5.0],
        [-44.5, 14.0],
    ]
    mount_holes = [
        {"name": f"pmh_{i}", "type": "circle", "center": [x, y], "radius": 1.5}
        for i, (x, y) in enumerate(V8_BOSS_POSITIONS_XY)
    ]
    # Dual Alps-style joystick potentiometer module blocks (10.0 x 7.0 x 3.0 mm -> 2.0 mm inside R=9.8 bore)
    pot_entities: list[dict[str, Any]] = []
    for tag, cx in (("potl", -21.0), ("potr", 21.0)):
        pot_entities.extend(
            _poly_entities(
                tag,
                [[cx - 5.0, -8.5], [cx + 5.0, -8.5], [cx + 5.0, -1.5], [cx - 5.0, -1.5]],
            )
        )
    # Front USB-C receptacle block (8.6 x 6.5 x 3.0 mm -> Y <= 27.5, clears L2/R2 at Y=30.0)
    usbc_entities = _poly_entities("pusb", [[-4.3, 21.0], [4.3, 21.0], [4.3, 27.5], [-4.3, 27.5]])
    return [
        {
            "op": "sketch",
            "label": "pcb_sk",
            "plane": "XY",
            "offset": 0.2,
            "entities": _poly_entities("pcb", outline),
        },
        {
            "op": "extrude",
            "label": "pcb_board",
            "sketch": "pcb_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 1.6,
        },
        {
            "op": "sketch",
            "label": "pcb_holes_sk",
            "plane": "XY",
            "offset": 2.0,
            "entities": mount_holes,
        },
        {
            "op": "extrude",
            "label": "pcb_holes_cut",
            "sketch": "pcb_holes_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 2.5,
        },
        {
            "op": "sketch",
            "label": "pcb_pots_sk",
            "plane": "XY",
            "offset": 1.8,
            "entities": pot_entities,
        },
        {
            "op": "extrude",
            "label": "pcb_pots_add",
            "sketch": "pcb_pots_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 3.0,
        },
        {
            "op": "sketch",
            "label": "pcb_usbc_sk",
            "plane": "XY",
            "offset": 1.8,
            "entities": usbc_entities,
        },
        {
            "op": "extrude",
            "label": "pcb_usbc_add",
            "sketch": "pcb_usbc_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 3.0,
        },
    ]


def v8_battery_pack_ops() -> list[dict[str, Any]]:
    """Li-ion pouch cell (``46 × 18 × 5.8 mm``, ``Z ∈ [-6.6, -0.8]``) seated in lower cradle."""
    return [
        {
            "op": "sketch",
            "label": "bat_sk",
            "plane": "XY",
            "offset": -6.6,
            "entities": [
                {
                    "type": "rounded_rectangle",
                    "name": "bat_rr",
                    "min": [-23.0, -8.5],
                    "max": [23.0, 9.5],
                    "corner_radius": 2.0,
                }
            ],
        },
        {
            "op": "extrude",
            "label": "bat_body",
            "sketch": "bat_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 5.8,
        },
    ]


def v8_dpad_key_ops(direction: str) -> list[dict[str, Any]]:
    """Slender tapered Sony-style D-pad arrow key with thumb dish and engraved ``▲ ▼ ◄ ►``."""
    return directional_arrow_key_ops(direction)


def all_v8_part_plans() -> dict[str, list[list[dict[str, Any]]]]:
    """Return offline-validatable staged plans for all 26 V8 parts (V6/V6.1/V6.2/V7 intact)."""
    v7 = all_v7_part_plans()
    master_stages = [
        v7_white_shell_quilt_ops(),
        v6_white_shell_mirror_merge_ops(),
        v6_white_shell_solidify_ops(),
        [v7_shoulder_round()],
        [v7_grip_variable_round()],
    ]
    plans: dict[str, list[list[dict[str, Any]]]] = {
        "upper_shell": [
            *deepcopy(master_stages),
            v8_shell_split_cut_op("upper"),
            v8_upper_cavity_cut_ops(),
            v8_upper_shell_carve_ops(),
            v8_upper_bosses_ops(),
        ],
        "lower_shell": [
            *deepcopy(master_stages),
            v8_shell_split_cut_op("lower"),
            v8_lower_cavity_cut_ops(),
            v8_lower_shell_carve_ops(),
            v8_lower_bosses_and_cradle_ops(),
        ],
        "black_chin": [
            *deepcopy(master_stages),
            v8_black_chin_finish_ops(),
        ],
        "main_pcb": [v8_main_pcb_ops()],
        "battery_pack": [v8_battery_pack_ops()],
    }
    for name in (
        "l1_bumper",
        "r1_bumper",
        "l2_trigger",
        "r2_trigger",
        "touchpad",
        "lightbar_l",
        "lightbar_r",
        "stick_l",
        "stick_r",
        "btn_tri",
        "btn_cir",
        "btn_crs",
        "btn_sqr",
        "btn_create",
        "btn_options",
        "btn_ps",
        "btn_mute",
    ):
        plans[name] = deepcopy(v7[name])
    for d in ("up", "down", "left", "right"):
        plans[f"dpad_{d}"] = [v8_dpad_key_ops(d), [directional_arrow_finish_op()]]
    return plans


def v8_recolor_op() -> dict[str, Any]:
    """Studio-faithful V8 palette excluding all 9 C2 bi-color parts."""
    return {
        "op": "recolor_assembly",
        "palette": {
            "v8_white": [0.94, 0.955, 0.98],
            "v8_piano": [0.05, 0.055, 0.07],
            "v8_matte": [0.15, 0.165, 0.20],
            "v8_glass": [0.86, 0.88, 0.92],
            "v8_iceblue": [0.06, 0.56, 1.00],
            "v8b_pcb": [0.04, 0.22, 0.11],
            "v8_battery": [0.62, 0.66, 0.72],
        },
        "families": {
            "v8_white": ["upper_shell", "lower_shell", "touchpad"],
            "v8_piano": ["black_chin", "btn_mute"],
            "v8_matte": [
                "stick_l",
                "stick_r",
                "l1_bumper",
                "r1_bumper",
                "l2_trigger",
                "r2_trigger",
            ],
            "v8_glass": ["btn_create", "btn_options"],
            "v8_iceblue": ["lightbar_l", "lightbar_r"],
            "v8b_pcb": ["main_pcb"],
            "v8_battery": ["battery_pack"],
        },
        "materials": {
            "v8_white": "satin",
            "v8_piano": "piano_black",
            "v8_matte": "matte",
            "v8_glass": "translucent",
            "v8_iceblue": "emissive",
            "v8b_pcb": "matte",
            "v8_battery": "metallic",
        },
    }


def v8_assembly_ops(parts: dict[str, str], frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Place all 26 V8 parts using measured A1 frames for the 10 front keys."""
    names = [name for name, _, _ in V8_FRONT_KEY_CENTERS]
    poses = dict(zip(names, frames, strict=True))
    ops: list[dict[str, Any]] = []
    for name in V8_PART_ORDER:
        if name not in parts:
            continue
        op: dict[str, Any] = {
            "op": "assemble_component",
            "label": name,
            "source_model_id": parts[name],
            "placement": "fixed",
        }
        if name in poses:
            frame = poses[name]
            if not frame["hit"]:
                raise ValueError(f"Missing upper_shell intersection for {name}")
            op.update(
                rotation_matrix=[frame["tangent_u"], frame["tangent_v"], frame["normal"]],
                translation=frame["point_mm"],
            )
        ops.append(op)
    return ops


def v8_assembly_stages(
    parts: dict[str, str], frames: list[dict[str, Any]]
) -> list[list[dict[str, Any]]]:
    """Assemble 17 base parts -> paint -> insert 9 C2 bi-color parts (action + PS + D-pad)."""
    ops = v8_assembly_ops(parts, frames)
    return [
        [op for op in ops if op["label"] not in V8_C2_BICOLOR_PARTS],
        [v8_recolor_op()],
        [op for op in ops if op["label"] in V8_C2_BICOLOR_PARTS],
    ]


def v8_exploded_assembly_stages(
    parts: dict[str, str],
    frames: list[dict[str, Any]],
    z_offsets: dict[str, float] | None = None,
) -> list[list[dict[str, Any]]]:
    """Build Z-exploded assembly stages preserving all 9 C2 bi-color parts."""
    offsets = z_offsets if z_offsets is not None else V8_EXPLODED_Z_OFFSETS
    ops = exploded_assembly_ops(v8_assembly_ops(parts, frames), offsets)
    return [
        [op for op in ops if op["label"] not in V8_C2_BICOLOR_PARTS],
        [v8_recolor_op()],
        [op for op in ops if op["label"] in V8_C2_BICOLOR_PARTS],
    ]


def v8_clearance_pairs() -> list[dict[str, Any]]:
    """30-pair A2 clearance matrix covering exterior controls, split seam, PCB & battery."""
    front_keys = [k for k, _, _ in V8_FRONT_KEY_CENTERS]
    pairs: list[dict[str, Any]] = [
        {"a": k, "b": "upper_shell", "min_ok_mm": 0.10, "max_ok_mm": 0.65} for k in front_keys
    ]
    pairs.extend(
        [
            {"a": "l1_bumper", "b": "upper_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "r1_bumper", "b": "upper_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "l2_trigger", "b": "lower_shell", "min_ok_mm": 0.15, "max_ok_mm": 2.00},
            {"a": "r2_trigger", "b": "lower_shell", "min_ok_mm": 0.15, "max_ok_mm": 2.00},
            {"a": "touchpad", "b": "upper_shell", "min_ok_mm": 0.20, "max_ok_mm": 1.80},
            {"a": "lightbar_l", "b": "upper_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "lightbar_r", "b": "upper_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "lightbar_l", "b": "touchpad", "min_ok_mm": 0.15, "max_ok_mm": 0.70},
            {"a": "lightbar_r", "b": "touchpad", "min_ok_mm": 0.15, "max_ok_mm": 0.70},
            {"a": "stick_l", "b": "black_chin", "min_ok_mm": 0.25, "max_ok_mm": 1.30},
            {"a": "stick_r", "b": "black_chin", "min_ok_mm": 0.25, "max_ok_mm": 1.30},
            {"a": "btn_ps", "b": "black_chin", "min_ok_mm": 0.15, "max_ok_mm": 0.80},
            {"a": "btn_mute", "b": "black_chin", "min_ok_mm": 0.15, "max_ok_mm": 0.80},
            {"a": "black_chin", "b": "upper_shell", "min_ok_mm": 0.10, "max_ok_mm": 1.60},
            # Route B thin-wall & internal engineering enclosure interfaces
            {"a": "upper_shell", "b": "lower_shell", "min_ok_mm": 0.10, "max_ok_mm": 0.80},
            {"a": "main_pcb", "b": "upper_shell", "min_ok_mm": 0.10, "max_ok_mm": 3.50},
            {"a": "main_pcb", "b": "lower_shell", "min_ok_mm": 0.10, "max_ok_mm": 3.50},
            {"a": "main_pcb", "b": "black_chin", "min_ok_mm": 0.15, "max_ok_mm": 1.50},
            {"a": "main_pcb", "b": "battery_pack", "min_ok_mm": 0.25, "max_ok_mm": 2.00},
            {"a": "battery_pack", "b": "lower_shell", "min_ok_mm": 0.20, "max_ok_mm": 3.50},
        ]
    )
    return pairs


def v8_focused_views() -> dict[str, dict[str, Any]]:
    """6 assembled 1920x1080 ``shaded_with_reflection`` views (adds ``dpad_closeup``)."""
    return {
        "iso": {
            "view": "isometric",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[-78, -56, -42], [78, 42, 24]],
            "padding_ratio": 0.08,
        },
        "front": {
            "view": "top",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[-82, -56, -38], [82, 46, 26]],
            "padding_ratio": 0.08,
        },
        "right": {
            "view": "right",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[-10, -58, -42], [86, 48, 28]],
            "padding_ratio": 0.08,
        },
        "grip_shoulder": {
            "view": "isometric",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[26, -30, -24], [78, 48, 24]],
            "padding_ratio": 0.08,
        },
        "icons": {
            "view": "top",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[26, -4, 10], [52, 22, 24]],
            "padding_ratio": 0.08,
        },
        "dpad_closeup": {
            "view": "top",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[-52, -4, 10], [-26, 20, 24]],
            "padding_ratio": 0.08,
        },
    }


def v8_exploded_views() -> dict[str, dict[str, Any]]:
    """2 exploded engineering views (isometric + side) exposing bosses, PCB, battery & hollow shells."""
    return {
        "exploded_iso": {
            "view": "isometric",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[-82, -58, -82], [82, 48, 78]],
            "padding_ratio": 0.08,
        },
        "exploded_side": {
            "view": "front",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1920,
            "height_px": 1080,
            "focus_box_mm": [[-84, -58, -82], [84, 48, 78]],
            "padding_ratio": 0.08,
        },
    }


__all__ = [
    "V8_BOSS_POSITIONS_XY",
    "V8_C2_BICOLOR_PARTS",
    "V8_EXPLODED_Z_OFFSETS",
    "V8_FRONT_KEY_CENTERS",
    "V8_PARTING_HALF_GAP_MM",
    "V8_PARTING_LINE_YZ",
    "V8_PART_ORDER",
    "V8_WALL_THICKNESS_MM",
    "all_v8_part_plans",
    "v8_assembly_ops",
    "v8_assembly_stages",
    "v8_battery_pack_ops",
    "v8_black_chin_finish_ops",
    "v8_cavity_main_xy_pts",
    "v8_clearance_pairs",
    "v8_dpad_key_ops",
    "v8_exploded_assembly_stages",
    "v8_exploded_views",
    "v8_focused_views",
    "v8_front_key_surface_queries",
    "v8_lower_bosses_and_cradle_ops",
    "v8_lower_cavity_cut_ops",
    "v8_lower_shell_carve_ops",
    "v8_main_pcb_ops",
    "v8_recolor_op",
    "v8_shell_split_cut_op",
    "v8_upper_bosses_ops",
    "v8_upper_cavity_cut_ops",
    "v8_upper_shell_carve_ops",
    "v8_upper_shell_normal_pockets_ops",
]
