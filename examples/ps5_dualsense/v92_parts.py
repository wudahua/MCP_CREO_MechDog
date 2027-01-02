"""FEAT-306: PS5 DualSense V9.2 mid/close-up product realism (27 independent single-material solids).

Preserves V6/V6.1/V6.2/V7/V8/V9.1 generators completely untouched. Inherits V9.1's streamlined
outer shell, through-grip dual-tone parting, curved shoulder bumpers, and rounded touchpad verbatim,
and upgrades five mid/close-up realism points:

1. **Action keys ``△○×□``**: Glossy pearl-white crystal caps (``rgb=[0.95, 0.965, 0.985]``,
   ``material="gloss"``) with fine-line cool-gray matte symbols (``1.12 / 0.86`` scale, 48-gon ``○``).
2. **D-pad full-rounded shields**: ``rounded_polygon_entities`` contours (outer tail ``R1.25``,
   shoulder ``R0.90``, inner tip ``R0.80``) with concentric ``+0.30 mm`` upper-shell pockets,
   ``expected_count=10`` top roll, preserved ``dpad_up`` shortened skirt, and unified pearl-white
   crystal finish.
3. **Center console detail**: Raised 4-loop 3D PS logo on ``btn_ps`` (``vector_emblem_loops_entities``
   + C2 satin silver feature finish), clearly visible satin dark-gray ``btn_mute`` + micro-bar LED
   groove, and centered 5+4 staggered speaker micro-holes (``Ø1.16 mm`` via
   ``staggered_micro_hole_array_entities``).
4. **Compact thumbsticks**: Lowered ~3.4 mm (rim peak ``Z≈24.85 mm`` vs V9.1 ``28.22 mm``), sturdier
   shorter stalk (``R=3.75..3.85 mm``), fuller dust dome, and dual-lip stepped tactile cap rim.
5. **Internal matte-black ``light_blocker`` (#27)**: ``0.75 mm`` baffle plate seated cleanly at
   ``Z ∈ [5.15, 5.90]`` above ``main_pcb`` components (``Z <= 4.80``) and inside ``black_inner_core``
   cavity (ceiling raised to ``Z=6.20``), eliminating green PCB leakage through seams & vents.

Also includes a smooth curved bottom edge trim on ``l2_trigger`` / ``r2_trigger``.
Zero hardcoded topology IDs anywhere in this module.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from creo_mechdog.emblem_helpers import (
    light_blocker_baffle_ops,
    staggered_micro_hole_array_entities,
    vector_emblem_loops_entities,
)
from creo_mechdog.enclosure_helpers import _rotate_2d, conformal_dish_cut_ops
from creo_mechdog.parting_helpers import (
    high_density_circle_ring_entities,
    rounded_polygon_entities,
)
from examples.ps5_dualsense import v5_parts as v5
from examples.ps5_dualsense import v6_parts as v6
from examples.ps5_dualsense import v8_parts as v8
from examples.ps5_dualsense import v91_parts as v91
from examples.ps5_dualsense.v4_parts import KNOTS_4

LIGHT_BLOCKER = "light_blocker"
V92_PEARL_WHITE_RGB = [0.94, 0.955, 0.98]
V92_PEARL_CRYSTAL_MATERIAL = "satin"
V92_ICON_GRAY_RGB = [0.20, 0.22, 0.26]
V92_PS_EMBLEM_RGB = [0.84, 0.87, 0.92]
V92_MUTE_GRAY_RGB = [0.30, 0.33, 0.38]
V92_BAFFLE_RGB = [0.035, 0.04, 0.045]

# Rounded D-pad shield polygon (5 vertices, "up" orientation, centered at center_r = 5.6 mm)
V92_DPAD_UP_POLY: list[list[float]] = [
    [0.0, -3.95],
    [2.55, -0.90],
    [2.55, 3.60],
    [-2.55, 3.60],
    [-2.55, -0.90],
]
V92_DPAD_RADII: list[float] = [0.80, 0.90, 1.25, 1.25, 0.90]
_DPAD_DIR_ANGLE_DEG = {"up": 0.0, "left": 90.0, "down": 180.0, "right": -90.0}
_DPAD_DIR_VEC = {"up": (0.0, 1.0), "down": (0.0, -1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0)}

# 4-loop stylized 3D PlayStation emblem centered at (0, 0) in local XY (fits inside 7.2 x 4.8 pill)
V92_PS_EMBLEM_LOOPS: list[list[list[float]]] = [
    # Standing P outer silhouette
    [
        [-0.44, -1.55],
        [0.26, -1.55],
        [0.26, 0.02],
        [1.45, 0.34],
        [1.52, 1.25],
        [-0.44, 1.75],
    ],
    # Standing P inner counter hole
    [
        [0.26, 0.45],
        [0.96, 0.63],
        [0.99, 1.02],
        [0.26, 1.20],
    ],
    # Swept S left wing
    [
        [-0.76, -0.25],
        [-2.15, -0.62],
        [-2.65, -1.05],
        [-2.10, -1.50],
        [-0.76, -1.48],
        [-0.76, -1.06],
        [-1.82, -1.06],
        [-1.92, -0.92],
        [-1.60, -0.76],
        [-0.76, -0.65],
    ],
    # Swept S right wing
    [
        [0.58, -0.45],
        [1.85, -0.28],
        [2.65, -0.62],
        [2.58, -1.12],
        [1.55, -1.52],
        [0.58, -1.36],
        [0.58, -0.96],
        [1.48, -1.08],
        [1.96, -0.88],
        [1.65, -0.68],
        [0.58, -0.82],
    ],
]

# Light blocker outer contour enclosing PCB + buttons/D-pad/joysticks/speakers/touchpad seam
V92_LIGHT_BLOCKER_OUTER_XY: list[list[float]] = [
    [-45.0, 21.2],
    [-42.0, 24.4],
    [-35.0, 27.6],
    [-20.0, 28.2],
    [20.0, 28.2],
    [35.0, 27.6],
    [42.0, 24.4],
    [45.0, 21.2],
    [49.5, 13.5],
    [50.2, 6.0],
    [48.5, -3.5],
    [44.6, -9.1],
    [-44.6, -9.1],
    [-48.5, -3.5],
    [-50.2, 6.0],
    [-49.5, 13.5],
]
V92_LIGHT_BLOCKER_Z_BOTTOM = 5.15
V92_LIGHT_BLOCKER_THICKNESS = 0.75

V92_PART_ORDER: list[str] = [
    "upper_shell",
    "lower_shell",
    v91.CORE,
    "main_pcb",
    LIGHT_BLOCKER,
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

V92_C2_BICOLOR_PARTS: frozenset[str] = v8.V8_C2_BICOLOR_PARTS


def _scale_about_centroid(pts: list[list[float]], factor: float) -> list[list[float]]:
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [[round(cx + (p[0] - cx) * factor, 6), round(cy + (p[1] - cy) * factor, 6)] for p in pts]


def v92_action_icon_finish() -> dict[str, Any]:
    """Pearl-white glossy crystal action cap with fine cool-gray matte icon engraving."""
    return {
        "op": "recolor_part",
        "assignments": [
            {
                "target": {"kind": "part"},
                "rgb": list(V92_PEARL_WHITE_RGB),
                "material": V92_PEARL_CRYSTAL_MATERIAL,
            },
            {
                "target": {"kind": "feature", "label": "sym_cut"},
                "rgb": list(V92_ICON_GRAY_RGB),
                "material": "matte",
            },
            {
                "target": {
                    "kind": "surface",
                    "surface_selector": {
                        "feature": "sym_cut",
                        "surface_filter": {
                            "type": "plane",
                            "normal": [0, 0, 1],
                            "normal_directed": False,
                        },
                    },
                },
                "rgb": list(V92_ICON_GRAY_RGB),
                "material": "matte",
            },
        ],
    }


def v92_action_button_ops(symbol: str) -> list[dict[str, Any]]:
    """Build V9.2 fine-line engraved crystal dome action button (``tri|cir|crs|sqr``)."""
    if symbol not in ("tri", "cir", "crs", "sqr"):
        raise ValueError(f"Unsupported action button symbol: {symbol!r}")
    ops = v5.v5_action_button_ops(0.0, 0.0, 1.45, symbol)
    # Match V6.1 flatter tangent dome crown and clean shallow engraving depth
    profile = ops[0]["entities"]
    profile[2]["end"] = [3.15, 0.95]
    profile[3]["control_points"] = [[3.15, 0.95], [3.15, 1.88], [2.76, 1.90], [0.0, 1.90]]
    ops[-1]["depth"] = 0.79

    if symbol == "tri":
        base = [[0.0, 1.8], [-1.6, -1.1], [1.6, -1.1]]
        outer = _scale_about_centroid(base, 1.12)
        inner = _scale_about_centroid(base, 0.86)
        entities = vector_emblem_loops_entities("tri", [outer, inner])
    elif symbol == "sqr":
        r = 1.45
        base = [[-r, -r], [r, -r], [r, r], [-r, r]]
        outer = _scale_about_centroid(base, 1.12)
        inner = _scale_about_centroid(base, 0.86)
        entities = vector_emblem_loops_entities("sqr", [outer, inner])
    elif symbol == "cir":
        entities = high_density_circle_ring_entities(0.0, 0.0, 1.65 * 1.12, 1.65 * 0.86, segments=48)
    else:  # "crs"
        a, b = 1.62, 1.36
        t = round(a - b, 6)
        cross_pts = [
            [0.0, t],
            [-b, a],
            [-a, b],
            [-t, 0.0],
            [-a, -b],
            [-b, -a],
            [0.0, -t],
            [b, -a],
            [a, -b],
            [t, 0.0],
            [a, b],
            [b, a],
        ]
        entities = vector_emblem_loops_entities("crs", [cross_pts])

    ops[-2]["entities"] = entities
    ops[-2]["dimensioning"] = "coordinates"
    return ops


def v92_dpad_polygon(direction: str) -> list[list[float]]:
    if direction not in _DPAD_DIR_ANGLE_DEG:
        raise ValueError(f"Unsupported D-pad direction: {direction!r}")
    return _rotate_2d(V92_DPAD_UP_POLY, _DPAD_DIR_ANGLE_DEG[direction])


def v92_dpad_pocket_entities(
    prefix: str, direction: str, *, clearance_mm: float = 0.30
) -> list[dict[str, Any]]:
    """Rounded shield pocket entities matching ``v92_dpad_key_ops`` + uniform clearance."""
    return rounded_polygon_entities(
        prefix,
        v92_dpad_polygon(direction),
        V92_DPAD_RADII,
        offset_mm=clearance_mm,
    )


def v92_dpad_key_ops(direction: str) -> list[dict[str, Any]]:
    """Full-rounded shield D-pad key with inward thumb dish and shallow matte-gray arrow."""
    if direction not in _DPAD_DIR_ANGLE_DEG:
        raise ValueError(f"Unsupported D-pad direction: {direction!r}")
    # Preserve V9.1 shortened hidden skirt on dpad_up while keeping identical crown Z=1.65
    z_base = -1.8 if direction == "up" else -2.2
    depth = 3.45 if direction == "up" else 3.85
    z_top = round(z_base + depth, 4)

    outline = rounded_polygon_entities("da", v92_dpad_polygon(direction), V92_DPAD_RADII)
    vx, vy = _DPAD_DIR_VEC[direction]
    dish_center = (-vx * 5.6, -vy * 5.6)

    tri_up = [[0.0, 2.05], [-1.05, 0.15], [1.05, 0.15]]
    tri_pts = _rotate_2d(tri_up, _DPAD_DIR_ANGLE_DEG[direction])
    cut_pad = 0.65

    ops: list[dict[str, Any]] = [
        {
            "op": "sketch",
            "label": "dp_sk",
            "plane": "XY",
            "offset": round(z_base, 4),
            "entities": outline,
            "dimensioning": "coordinates",
        },
        {
            "op": "extrude",
            "label": "dp_body",
            "sketch": "dp_sk",
            "mode": "add",
            "direction": "positive",
            "depth": round(depth, 4),
        },
        {
            "op": "round",
            "label": "dp_cap_roll",
            "size": 0.32,
            "references": [
                {
                    "edge": {
                        "kind": "edge_filter",
                        "z_range_mm": [z_top - 0.02, z_top + 0.02],
                        "expected_count": 10,
                    }
                }
            ],
        },
    ]
    ops.extend(
        conformal_dish_cut_ops(
            "dp_dish",
            center_xy=dish_center,
            z_top=z_top,
            dish_radius_mm=8.4,
            dish_depth_mm=0.58,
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
                "entities": vector_emblem_loops_entities("dt", [tri_pts]),
                "dimensioning": "coordinates",
            },
            {
                "op": "extrude",
                "label": "dp_sym_cut",
                "sketch": "dp_sym_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": round(0.30 + cut_pad, 4),
            },
        ]
    )
    return ops


def v92_dpad_finish_op() -> dict[str, Any]:
    """Unified pearl-white crystal D-pad cap with cool-gray matte directional arrow."""
    return {
        "op": "recolor_part",
        "assignments": [
            {
                "target": {"kind": "part"},
                "rgb": list(V92_PEARL_WHITE_RGB),
                "material": V92_PEARL_CRYSTAL_MATERIAL,
            },
            {
                "target": {"kind": "feature", "label": "dp_sym_cut"},
                "rgb": list(V92_ICON_GRAY_RGB),
                "material": "matte",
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
                "rgb": list(V92_ICON_GRAY_RGB),
                "material": "matte",
            },
        ],
    }


def v92_upper_shell_normal_pockets_ops(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cut 10 normal-aligned pockets with rounded shield D-pad openings (+0.30 mm clearance)."""
    if len(frames) != len(v8.V8_FRONT_KEY_CENTERS):
        raise ValueError(f"Expected {len(v8.V8_FRONT_KEY_CENTERS)} frames, got {len(frames)}")
    ops: list[dict[str, Any]] = []
    dpad_dirs = ("up", "down", "left", "right")
    for i, ((key, _, _), f) in enumerate(zip(v8.V8_FRONT_KEY_CENTERS, frames, strict=True)):
        u, v, n = f["tangent_u"], f["tangent_v"], f["normal"]
        plane = {
            "origin": [p + 4.0 * a for p, a in zip(f["point_mm"], n, strict=True)],
            "u_axis": u,
            "v_axis": v,
        }
        sk_op: dict[str, Any] = {"op": "sketch", "label": f"{key}_sk", "plane": plane}
        if i < 4:
            sk_op["entities"] = [
                {"type": "circle", "name": "bore", "center": [0.0, 0.0], "radius": 3.45}
            ]
            depth = 8.2
        elif i < 8:
            sk_op["entities"] = v92_dpad_pocket_entities(f"dp{i}", dpad_dirs[i - 4], clearance_mm=0.30)
            sk_op["dimensioning"] = "coordinates"
            depth = 7.4
        else:
            sk_op["entities"] = v5._stadium_entities("seat", 0.0, 0.0, 5.8, 2.8, vertical=True)
            depth = 7.0
        ops.extend(
            [
                sk_op,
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


def v92_ps_button_ops() -> list[dict[str, Any]]:
    """Piano-black PS capsule topped with a raised 4-loop 3D PlayStation emblem."""
    ops = v5.v5_pill_key_ops(0.0, -8.5, 7.2, 4.8, 11.2, 16.0, vertical=False)
    emblem = vector_emblem_loops_entities(
        "ps",
        V92_PS_EMBLEM_LOOPS,
        offset_xy=(0.0, -8.5),
        scale=1.0,
        corner_radius_mm=0.0,
        min_edge_mm=0.08,
    )
    ops.extend(
        [
            {
                "op": "sketch",
                "label": "ps_emblem_sk",
                "plane": "XY",
                "offset": 16.0,
                "entities": emblem,
                "dimensioning": "coordinates",
            },
            {
                "op": "extrude",
                "label": "ps_emblem_add",
                "sketch": "ps_emblem_sk",
                "mode": "add",
                "direction": "positive",
                "depth": 0.32,
            },
        ]
    )
    return ops


def v92_ps_finish_op() -> dict[str, Any]:
    """High-contrast piano-black PS button with satin silver-gray 3D emblem."""
    return {
        "op": "recolor_part",
        "assignments": [
            {"target": {"kind": "part"}, "rgb": [0.06, 0.065, 0.08], "material": "piano_black"},
            {
                "target": {"kind": "feature", "label": "ps_emblem_add"},
                "rgb": list(V92_PS_EMBLEM_RGB),
                "material": "satin",
            },
        ],
    }


def v92_mute_button_ops() -> list[dict[str, Any]]:
    """Visible satin dark-gray slender mute capsule key."""
    return v5.v5_pill_key_ops(0.0, -13.6, 5.2, 1.6, 11.2, 15.2, vertical=False) + [
        {
            "op": "round",
            "label": "pill_roll",
            "size": 0.30,
            "references": [{"edge": {"kind": "edge_filter", "z_range_mm": [15.19, 15.21]}}],
        }
    ]


def v92_thumbstick_ops(cx: float, cy: float) -> list[dict[str, Any]]:
    """Compact DualSense thumbstick: lowered ~3.4 mm, sturdier stalk, dual-lip tactile rim."""
    r0 = cx
    return [
        {
            "op": "sketch",
            "label": "stk_sk",
            "plane": "XZ",
            "offset": cy,
            "entities": [
                {"name": "ax", "type": "centerline", "start": [r0, 4.0], "end": [r0, 29.0]},
                {"name": "base", "type": "line", "start": [r0, 7.5], "end": [r0 + 8.95, 7.5]},
                {
                    "name": "dome",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 8.95, 7.5],
                        [r0 + 8.95, 13.6],
                        [r0 + 6.4, 16.2],
                        [r0 + 3.75, 17.2],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "stalk",
                    "type": "line",
                    "start": [r0 + 3.75, 17.2],
                    "end": [r0 + 3.85, 20.6],
                },
                {
                    "name": "under",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 3.85, 20.6],
                        [r0 + 7.4, 21.1],
                        [r0 + 9.2, 22.0],
                        [r0 + 9.2, 23.4],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "outer_lip",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 9.2, 23.4],
                        [r0 + 9.2, 24.85],
                        [r0 + 8.2, 25.05],
                        [r0 + 7.35, 24.65],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "inner_step",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 7.35, 24.65],
                        [r0 + 6.95, 24.45],
                        [r0 + 6.65, 24.75],
                        [r0 + 6.15, 24.45],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "dish",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 6.15, 24.45],
                        [r0 + 4.2, 23.75],
                        [r0 + 2.0, 23.50],
                        [r0, 23.50],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "cl", "type": "line", "start": [r0, 23.50], "end": [r0, 7.5]},
            ],
        },
        {"op": "revolve", "label": "stk_body", "sketch": "stk_sk", "angle": 360.0, "mode": "add"},
    ]


def v92_light_blocker_ops() -> list[dict[str, Any]]:
    """Part #27: 0.75 mm matte-black internal light-blocker baffle above main_pcb."""
    boss_keepouts = [(x, y, 3.10) for x, y in v8.V8_BOSS_POSITIONS_XY]
    return light_blocker_baffle_ops(
        "baffle",
        V92_LIGHT_BLOCKER_OUTER_XY,
        z_bottom_mm=V92_LIGHT_BLOCKER_Z_BOTTOM,
        thickness_mm=V92_LIGHT_BLOCKER_THICKNESS,
        corner_radii=1.0,
        circular_cutouts=boss_keepouts,
    )


def v92_trigger_ops(side: int) -> list[dict[str, Any]]:
    """V9.1 curved trigger with subtle curved bottom-edge trim to soften right-view silhouette."""
    ops = v91.v91_trigger_ops(side)
    x_offset = -54.0 if side < 0 else 30.0
    ops.extend(
        [
            {
                "op": "sketch",
                "label": "t_bot_sk",
                "plane": "YZ",
                "offset": x_offset,
                "entities": [
                    {
                        "name": "tb_curve",
                        "type": "b_spline",
                        "degree": 3,
                        "control_points": [
                            [29.0, -9.2],
                            [34.5, -11.3],
                            [40.5, -11.45],
                            [46.0, -10.0],
                        ],
                        "knots": KNOTS_4,
                    },
                    {"name": "tb_r", "type": "line", "start": [46.0, -10.0], "end": [46.0, -13.0]},
                    {"name": "tb_b", "type": "line", "start": [46.0, -13.0], "end": [29.0, -13.0]},
                    {"name": "tb_l", "type": "line", "start": [29.0, -13.0], "end": [29.0, -9.2]},
                ],
            },
            {
                "op": "extrude",
                "label": "t_bot_cut",
                "sketch": "t_bot_sk",
                "mode": "cut",
                "direction": "positive",
                "depth": 24.0,
            },
        ]
    )
    return ops


def _v92_core_finish() -> list[dict[str, Any]]:
    """V9.1 liner finish with raised cavity ceiling, 5+4 speaker grille & Mute LED groove."""
    ops = deepcopy(v91._core_finish())
    # Raise core_cavity ceiling Z=2.2 -> Z=6.2 (depth 12.4 -> 16.4) to house light_blocker
    for op in ops:
        if op.get("label") == "core_cavity_sk":
            op["offset"] = 6.2
        elif op.get("label") == "core_cavity":
            op["depth"] = 16.4
        elif op.get("label") == "chin_spk_sk":
            op["entities"] = staggered_micro_hole_array_entities(
                "spk",
                [(5, 2.4), (4, 0.2)],
                radius_mm=0.58,
                pitch_x_mm=2.55,
                center_xy=(0.0, 0.0),
            )
            op["dimensioning"] = "coordinates"

    # Shallow micro-bar indicator LED groove directly below btn_mute
    ops.extend(
        [
            {
                "op": "sketch",
                "label": "chin_mled_sk",
                "plane": "XY",
                "offset": 24.0,
                "entities": v5._stadium_entities("mtled", 0.0, -15.8, 3.6, 0.55, vertical=False),
            },
            {
                "op": "extrude",
                "label": "chin_mled_cut",
                "sketch": "chin_mled_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 11.65,
            },
        ]
    )
    return ops


def all_v92_part_plans() -> dict[str, list[list[dict[str, Any]]]]:
    """Return offline-validatable staged plans for all 27 V9.2 parts."""
    plans = deepcopy(v91.all_v91_part_plans())
    # Replace black_inner_core finishing stage only; master shell stages stay verbatim V9.1
    plans[v91.CORE][-1] = _v92_core_finish()
    # Add part #27 matte-black light blocker baffle
    plans[LIGHT_BLOCKER] = [v92_light_blocker_ops()]
    # Compact thumbsticks
    plans["stick_l"] = [v92_thumbstick_ops(-21.0, -7.5)]
    plans["stick_r"] = [v92_thumbstick_ops(21.0, -7.5)]
    # Glossy pearl-white crystal fine-line action buttons
    for sym in ("tri", "cir", "crs", "sqr"):
        plans[f"btn_{sym}"] = [v92_action_button_ops(sym), [v92_action_icon_finish()]]
    # Full-rounded pearl-white shield D-pad buttons
    for d in ("up", "down", "left", "right"):
        plans[f"dpad_{d}"] = [v92_dpad_key_ops(d), [v92_dpad_finish_op()]]
    # 3D PS logo button & visible mute button
    plans["btn_ps"] = [v92_ps_button_ops(), [v92_ps_finish_op()]]
    plans["btn_mute"] = [v92_mute_button_ops()]
    # Curved bottom-edge trim on L2/R2 triggers
    plans["l2_trigger"] = [v92_trigger_ops(-1)]
    plans["r2_trigger"] = [v92_trigger_ops(1)]
    return plans


def v92_recolor_op() -> dict[str, Any]:
    """V9.2 optical palette excluding the 9 C2 bi-color keys."""
    op = deepcopy(v8.v8_recolor_op())
    op["palette"] = {
        "v92_white": [0.94, 0.955, 0.98],
        "v92_piano": [0.05, 0.055, 0.07],
        "v92_mute": list(V92_MUTE_GRAY_RGB),
        "v92_matte": [0.15, 0.165, 0.20],
        "v92_glass": [0.86, 0.88, 0.92],
        "v92_iceblue": [0.06, 0.56, 1.00],
        "v92_pcb": [0.04, 0.22, 0.11],
        "v92_battery": [0.62, 0.66, 0.72],
        "v92_baffle": list(V92_BAFFLE_RGB),
    }
    op["families"] = {
        "v92_white": ["upper_shell", "lower_shell", "touchpad"],
        "v92_piano": [v91.CORE],
        "v92_mute": ["btn_mute"],
        "v92_matte": [
            "stick_l",
            "stick_r",
            "l1_bumper",
            "r1_bumper",
            "l2_trigger",
            "r2_trigger",
        ],
        "v92_glass": ["btn_create", "btn_options"],
        "v92_iceblue": ["lightbar_l", "lightbar_r"],
        "v92_pcb": ["main_pcb"],
        "v92_battery": ["battery_pack"],
        "v92_baffle": [LIGHT_BLOCKER],
    }
    op["materials"] = {
        "v92_white": "satin",
        "v92_piano": "piano_black",
        "v92_mute": "satin",
        "v92_matte": "matte",
        "v92_glass": "translucent",
        "v92_iceblue": "emissive",
        "v92_pcb": "matte",
        "v92_battery": "metallic",
        "v92_baffle": "matte",
    }
    return op


def v92_assembly_stages(
    parts: dict[str, str], frames: list[dict[str, Any]]
) -> list[list[dict[str, Any]]]:
    """Assemble 18 base parts -> paint -> insert 9 C2 bi-color keys."""
    if set(parts) != set(V92_PART_ORDER):
        raise ValueError("all 27 V9.2 parts required")
    names = [name for name, _, _ in v8.V8_FRONT_KEY_CENTERS]
    poses = dict(zip(names, frames, strict=True))
    ops: list[dict[str, Any]] = []
    for name in V92_PART_ORDER:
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
    return [
        [op for op in ops if op["label"] not in V92_C2_BICOLOR_PARTS],
        [v92_recolor_op()],
        [op for op in ops if op["label"] in V92_C2_BICOLOR_PARTS],
    ]


def v92_clearance_pairs() -> list[dict[str, Any]]:
    """38-pair A2 clearance matrix: V9.1's 33 pairs + 5 light_blocker interface checks."""
    pairs = deepcopy(v91.v91_clearance_pairs())
    pairs.extend(
        [
            {"a": LIGHT_BLOCKER, "b": "main_pcb", "min_ok_mm": 0.25, "max_ok_mm": 1.20},
            {"a": LIGHT_BLOCKER, "b": v91.CORE, "min_ok_mm": 0.15, "max_ok_mm": 1.50},
            {"a": LIGHT_BLOCKER, "b": "upper_shell", "min_ok_mm": 0.15, "max_ok_mm": 2.00},
            {"a": LIGHT_BLOCKER, "b": "stick_l", "min_ok_mm": 0.50, "max_ok_mm": 4.00},
            {"a": LIGHT_BLOCKER, "b": "stick_r", "min_ok_mm": 0.50, "max_ok_mm": 4.00},
        ]
    )
    return pairs


def v92_focused_views() -> dict[str, dict[str, Any]]:
    """7 assembled 1920x1080 ``shaded_with_reflection`` views for V9.2 visual acceptance."""
    views = deepcopy(v91.v91_focused_views())
    views.pop("grip_shoulder", None)
    v8_views = v8.v8_focused_views()
    views["icons"] = deepcopy(v8_views["icons"])
    views["dpad_closeup"] = deepcopy(v8_views["dpad_closeup"])
    for opts in views.values():
        opts.update(width_px=1920, height_px=1080)
    return views


__all__ = [
    "LIGHT_BLOCKER",
    "V92_C2_BICOLOR_PARTS",
    "V92_DPAD_RADII",
    "V92_DPAD_UP_POLY",
    "V92_LIGHT_BLOCKER_OUTER_XY",
    "V92_LIGHT_BLOCKER_THICKNESS",
    "V92_LIGHT_BLOCKER_Z_BOTTOM",
    "V92_PART_ORDER",
    "V92_PS_EMBLEM_LOOPS",
    "all_v92_part_plans",
    "v92_action_button_ops",
    "v92_action_icon_finish",
    "v92_assembly_stages",
    "v92_clearance_pairs",
    "v92_dpad_finish_op",
    "v92_dpad_key_ops",
    "v92_dpad_pocket_entities",
    "v92_dpad_polygon",
    "v92_focused_views",
    "v92_light_blocker_ops",
    "v92_mute_button_ops",
    "v92_ps_button_ops",
    "v92_ps_finish_op",
    "v92_recolor_op",
    "v92_thumbstick_ops",
    "v92_trigger_ops",
    "v92_upper_shell_normal_pockets_ops",
]
