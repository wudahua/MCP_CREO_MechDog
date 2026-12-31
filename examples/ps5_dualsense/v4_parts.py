"""FEAT-275 PS5 DualSense V4 polished 23-part product-grade appearance plan generators (zero hardcoded IDs, 0 interference)."""

from __future__ import annotations

import math
from typing import Any

KNOTS_4 = [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0]
K_BEZ = 4.0 / 3.0


def bezier_half(y_min: float, y_max: float, z_mid: float, b_signed: float) -> list[list[float]]:
    h = K_BEZ * b_signed
    return [
        [y_min, z_mid],
        [y_min, z_mid + h],
        [y_max, z_mid + h],
        [y_max, z_mid],
    ]


def _oval_arc_pts(cx: float, cy: float, rx: float, ry: float) -> list[list[float]]:
    k = 0.55228475
    return [
        [cx, cy + ry],
        [cx + k * rx, cy + ry],
        [cx + rx, cy + k * ry],
        [cx + rx, cy],
    ]


def white_shell_base_ops() -> list[dict[str, Any]]:
    """Polished V4 white outer wing shell ending at X=73.5 with sleek tapered R=6.2 semicircle for flush dome."""
    sections = [
        ("s0", 0.0, -24.0, 44.0, 2.0, 16.0, 17.5),
        ("s1", 10.0, -24.0, 44.0, 2.0, 16.0, 17.5),
        ("s2", 26.0, -26.0, 44.0, 1.8, 17.2, 17.5),
        ("s3", 44.0, -34.0, 35.0, -2.0, 17.6, 17.5),
        ("s4", 60.0, -48.5, 10.0, -16.5, 13.5, 14.0),
    ]
    ops: list[dict[str, Any]] = []
    for tag, x_off, y_min, y_max, z_mid, b_top, b_bot in sections:
        ops.append(
            {
                "op": "sketch",
                "label": f"top_{tag}",
                "plane": "YZ",
                "offset": x_off,
                "entities": [
                    {
                        "name": f"top_{tag}_c",
                        "type": "b_spline",
                        "degree": 3,
                        "control_points": bezier_half(y_min, y_max, z_mid, +b_top),
                        "knots": KNOTS_4,
                    }
                ],
            }
        )
        ops.append(
            {
                "op": "sketch",
                "label": f"bot_{tag}",
                "plane": "YZ",
                "offset": x_off,
                "entities": [
                    {
                        "name": f"bot_{tag}_c",
                        "type": "b_spline",
                        "degree": 3,
                        "control_points": bezier_half(y_min, y_max, z_mid, -b_bot),
                        "knots": KNOTS_4,
                    }
                ],
            }
        )

    # s5 at X=73.5: sleek tapered R=6.2 semicircle centered at (Y=-52.0, Z=-36.0)
    ops.extend(
        [
            {
                "op": "sketch",
                "label": "top_s5",
                "plane": "YZ",
                "offset": 73.5,
                "entities": [
                    {
                        "name": "top_s5_arc",
                        "type": "arc",
                        "center": [-52.0, -36.0],
                        "start": [-58.2, -36.0],
                        "end": [-45.8, -36.0],
                        "dir": -1,
                    }
                ],
            },
            {
                "op": "sketch",
                "label": "bot_s5",
                "plane": "YZ",
                "offset": 73.5,
                "entities": [
                    {
                        "name": "bot_s5_arc",
                        "type": "arc",
                        "center": [-52.0, -36.0],
                        "start": [-58.2, -36.0],
                        "end": [-45.8, -36.0],
                        "dir": 1,
                    }
                ],
            },
            {
                "op": "sketch",
                "label": "cap_s5_sk",
                "plane": "YZ",
                "offset": 73.5,
                "entities": [
                    {"name": "cap_s5_c", "type": "circle", "center": [-52.0, -36.0], "radius": 6.2}
                ],
            },
            {
                "op": "surface_loft",
                "label": "loft_ctr_top",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": "top_s0", "open_confirmed": True},
                    {"label": "top_s1", "open_confirmed": True},
                ],
                "as_quilt": "ctr_top_q",
            },
            {
                "op": "surface_loft",
                "label": "loft_ctr_bot",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": "bot_s0", "open_confirmed": True},
                    {"label": "bot_s1", "open_confirmed": True},
                ],
                "as_quilt": "ctr_bot_q",
            },
            {
                "op": "surface_loft",
                "label": "loft_wing_top",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"top_s{i}", "open_confirmed": True} for i in (1, 2, 3, 4, 5)
                ],
                "as_quilt": "wing_top_q",
            },
            {
                "op": "surface_loft",
                "label": "loft_wing_bot",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"bot_s{i}", "open_confirmed": True} for i in (1, 2, 3, 4, 5)
                ],
                "as_quilt": "wing_bot_q",
            },
            {
                "op": "surface_fill",
                "label": "cap_s5",
                "sketch": "cap_s5_sk",
                "as_quilt": "cap_s5_q",
            },
            {
                "op": "quilt_merge",
                "label": "m1",
                "target": {"kind": "quilt_alias", "alias": "ctr_top_q"},
                "tool": {"kind": "quilt_alias", "alias": "ctr_bot_q"},
                "as_quilt": "m1_q",
            },
            {
                "op": "quilt_merge",
                "label": "m2",
                "target": {"kind": "quilt_alias", "alias": "m1_q"},
                "tool": {"kind": "quilt_alias", "alias": "wing_top_q"},
                "as_quilt": "m2_q",
            },
            {
                "op": "quilt_merge",
                "label": "m3",
                "target": {"kind": "quilt_alias", "alias": "m2_q"},
                "tool": {"kind": "quilt_alias", "alias": "wing_bot_q"},
                "as_quilt": "m3_q",
            },
            {
                "op": "quilt_merge",
                "label": "m4",
                "target": {"kind": "quilt_alias", "alias": "m3_q"},
                "tool": {"kind": "quilt_alias", "alias": "cap_s5_q"},
                "as_quilt": "right_q",
            },
        ]
    )
    return ops


def white_shell_mirror_solid_dome_ops() -> list[dict[str, Any]]:
    """Mirror, merge, solidify, and add sleek flush ellipsoidal dome caps (rx=4.5, ry=6.2 -> X=±78.0)."""
    arc_r = _oval_arc_pts(73.5, -52.0, 4.5, 6.2)
    arc_l = [[-p[0], p[1]] for p in arc_r]
    return [
        {
            "op": "mirror",
            "label": "mirror_left",
            "plane": {"kind": "datum_plane", "axis": "x"},
            "references": [{"kind": "quilt_alias", "alias": "right_q"}],
            "as_quilt": "left_q",
        },
        {
            "op": "quilt_merge",
            "label": "join_outer",
            "target": {"kind": "quilt_alias", "alias": "right_q"},
            "tool": {"kind": "quilt_alias", "alias": "left_q"},
            "as_quilt": "outer_q",
        },
        {
            "op": "solidify",
            "label": "body_solid",
            "reference": {"kind": "quilt_alias", "alias": "outer_q"},
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "dome_r_sk",
            "plane": "XY",
            "offset": -36.0,
            "entities": [
                {
                    "name": "axis_r",
                    "type": "centerline",
                    "start": [71.0, -52.0],
                    "end": [80.0, -52.0],
                },
                {"name": "base_r", "type": "line", "start": [72.5, -52.0], "end": [72.5, -45.8]},
                {"name": "cyl_r", "type": "line", "start": [72.5, -45.8], "end": [73.5, -45.8]},
                {
                    "name": "ell_r",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": arc_r,
                    "knots": KNOTS_4,
                },
                {"name": "close_r", "type": "line", "start": [78.0, -52.0], "end": [72.5, -52.0]},
            ],
        },
        {"op": "revolve", "label": "dome_r", "sketch": "dome_r_sk", "angle": 360.0, "mode": "add"},
        {
            "op": "sketch",
            "label": "dome_l_sk",
            "plane": "XY",
            "offset": -36.0,
            "entities": [
                {
                    "name": "axis_l",
                    "type": "centerline",
                    "start": [-80.0, -52.0],
                    "end": [-71.0, -52.0],
                },
                {"name": "base_l", "type": "line", "start": [-72.5, -52.0], "end": [-72.5, -45.8]},
                {"name": "cyl_l", "type": "line", "start": [-72.5, -45.8], "end": [-73.5, -45.8]},
                {
                    "name": "ell_l",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": arc_l,
                    "knots": KNOTS_4,
                },
                {"name": "close_l", "type": "line", "start": [-78.0, -52.0], "end": [-72.5, -52.0]},
            ],
        },
        {"op": "revolve", "label": "dome_l", "sketch": "dome_l_sk", "angle": 360.0, "mode": "add"},
    ]


def white_shell_dual_tone_carve_ops() -> list[dict[str, Any]]:
    """Carve iconic DualSense white wings with exact 0.5+ mm separation from black core everywhere (0 interference)."""
    return [
        # 1. Full-depth front touchpad bay (|X| <= 28.5..34.5, Y in [4.0, 55.0])
        {
            "op": "sketch",
            "label": "cut_tp_bay_sk",
            "plane": "XY",
            "offset": 28.0,
            "entities": [
                {"name": "b1", "type": "line", "start": [-28.5, 4.0], "end": [28.5, 4.0]},
                {"name": "b2", "type": "line", "start": [28.5, 4.0], "end": [34.5, 55.0]},
                {"name": "b3", "type": "line", "start": [34.5, 55.0], "end": [-34.5, 55.0]},
                {"name": "b4", "type": "line", "start": [-34.5, 55.0], "end": [-28.5, 4.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "cut_tp_bay",
            "sketch": "cut_tp_bay_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 60.0,
        },
        # 2. Iconic lower-center U-chin cutout (full through-cut)
        {
            "op": "sketch",
            "label": "cut_uchin_sk",
            "plane": "XY",
            "offset": 26.0,
            "entities": [
                {"name": "u1", "type": "line", "start": [-27.0, -32.0], "end": [27.0, -32.0]},
                {"name": "u2", "type": "line", "start": [27.0, -32.0], "end": [23.0, -13.0]},
                {
                    "name": "u3",
                    "type": "arc",
                    "center": [0.0, -38.0],
                    "start": [23.0, -13.0],
                    "end": [-23.0, -13.0],
                    "dir": 1,
                },
                {"name": "u4", "type": "line", "start": [-23.0, -13.0], "end": [-27.0, -32.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "cut_uchin",
            "sketch": "cut_uchin_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 55.0,
        },
        # 3. Snug shoulder bumper/trigger bays (Y in [31.5, 52.0], |X| in [33.5, 58.0])
        {
            "op": "sketch",
            "label": "cut_shldr_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                {"name": "sr1", "type": "line", "start": [33.5, 31.5], "end": [58.0, 31.5]},
                {"name": "sr2", "type": "line", "start": [58.0, 31.5], "end": [58.0, 52.0]},
                {"name": "sr3", "type": "line", "start": [58.0, 52.0], "end": [33.5, 52.0]},
                {"name": "sr4", "type": "line", "start": [33.5, 52.0], "end": [33.5, 31.5]},
                {"name": "sl1", "type": "line", "start": [-58.0, 31.5], "end": [-33.5, 31.5]},
                {"name": "sl2", "type": "line", "start": [-33.5, 31.5], "end": [-33.5, 52.0]},
                {"name": "sl3", "type": "line", "start": [-33.5, 52.0], "end": [-58.0, 52.0]},
                {"name": "sl4", "type": "line", "start": [-58.0, 52.0], "end": [-58.0, 31.5]},
            ],
        },
        {
            "op": "extrude",
            "label": "cut_shldr",
            "sketch": "cut_shldr_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 45.0,
        },
        # 4. Lower-belly split plane (white occupies Z >= belly(X); black core relieved below belly(X) - 0.5 mm!)
        {
            "op": "sketch",
            "label": "cut_belly_sk",
            "plane": "XZ",
            "offset": 55.0,
            "entities": [
                {"name": "k1", "type": "line", "start": [-85.0, -52.0], "end": [85.0, -52.0]},
                {"name": "k2", "type": "line", "start": [85.0, -52.0], "end": [85.0, -36.5]},
                {"name": "k3", "type": "line", "start": [85.0, -36.5], "end": [66.0, -33.0]},
                {"name": "k4", "type": "line", "start": [66.0, -33.0], "end": [46.0, -10.5]},
                {"name": "k5", "type": "line", "start": [46.0, -10.5], "end": [28.0, 0.5]},
                {"name": "k6", "type": "line", "start": [28.0, 0.5], "end": [-28.0, 0.5]},
                {"name": "k7", "type": "line", "start": [-28.0, 0.5], "end": [-46.0, -10.5]},
                {"name": "k8", "type": "line", "start": [-46.0, -10.5], "end": [-66.0, -33.0]},
                {"name": "k9", "type": "line", "start": [-66.0, -33.0], "end": [-85.0, -36.5]},
                {"name": "k10", "type": "line", "start": [-85.0, -36.5], "end": [-85.0, -52.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "cut_belly",
            "sketch": "cut_belly_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 125.0,
        },
    ]


def white_shell_front_features_ops() -> list[dict[str, Any]]:
    """Centered ergonomic faceplate features squarely seated on the lush upper wings."""
    # Action buttons centered at (44.5, 11.5), diamond radius 8.2 mm (well inside upper wing!)
    act_centers = [(44.5, 19.7), (52.7, 11.5), (44.5, 3.3), (36.3, 11.5)]
    act_entities = [
        {"name": f"act_h{i}", "type": "circle", "center": [cx, cy], "radius": 3.8}
        for i, (cx, cy) in enumerate(act_centers)
    ]

    # Split D-pad centered at (-44.5, 11.5), compact 21 x 21 mm cleanly inside left upper wing!
    dpad_rects = [
        (-47.8, 15.0, -41.2, 22.2),  # up
        (-47.8, 0.8, -41.2, 8.0),  # down
        (-55.2, 8.2, -48.0, 14.8),  # left
        (-41.0, 8.2, -33.8, 14.8),  # right
    ]
    dpad_entities = []
    for i, (x0, y0, x1, y1) in enumerate(dpad_rects):
        dpad_entities.extend(
            [
                {"name": f"dp{i}_1", "type": "line", "start": [x0, y0], "end": [x1, y0]},
                {"name": f"dp{i}_2", "type": "line", "start": [x1, y0], "end": [x1, y1]},
                {"name": f"dp{i}_3", "type": "line", "start": [x1, y1], "end": [x0, y1]},
                {"name": f"dp{i}_4", "type": "line", "start": [x0, y1], "end": [x0, y0]},
            ]
        )

    pill_entities = []
    for tag, sx in (("cr", -34.0), ("op", 34.0)):
        x0, x1, y0, y1 = sx - 1.4, sx + 1.4, 21.5, 28.0
        pill_entities.extend(
            [
                {"name": f"{tag}1", "type": "line", "start": [x0, y0], "end": [x1, y0]},
                {"name": f"{tag}2", "type": "line", "start": [x1, y0], "end": [x1, y1]},
                {"name": f"{tag}3", "type": "line", "start": [x1, y1], "end": [x0, y1]},
                {"name": f"{tag}4", "type": "line", "start": [x0, y1], "end": [x0, y0]},
            ]
        )

    return [
        {
            "op": "sketch",
            "label": "volcano_boss_sk",
            "plane": "XY",
            "offset": 12.0,
            "entities": [
                {"name": "vr", "type": "circle", "center": [21.0, -7.5], "radius": 13.0},
                {"name": "vl", "type": "circle", "center": [-21.0, -7.5], "radius": 13.0},
            ],
        },
        {
            "op": "extrude",
            "label": "volcano_boss",
            "sketch": "volcano_boss_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 7.6,
        },
        {
            "op": "sketch",
            "label": "volcano_bore_sk",
            "plane": "XY",
            "offset": 22.0,
            "entities": [
                {"name": "vbr", "type": "circle", "center": [21.0, -7.5], "radius": 9.8},
                {"name": "vbl", "type": "circle", "center": [-21.0, -7.5], "radius": 9.8},
            ],
        },
        {
            "op": "extrude",
            "label": "volcano_bore",
            "sketch": "volcano_bore_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 22.0,
        },
        {
            "op": "sketch",
            "label": "act_holes_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": act_entities,
        },
        {
            "op": "extrude",
            "label": "act_holes",
            "sketch": "act_holes_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 14.0,
        },
        {
            "op": "sketch",
            "label": "dpad_holes_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": dpad_entities,
        },
        {
            "op": "extrude",
            "label": "dpad_holes",
            "sketch": "dpad_holes_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 14.0,
        },
        {
            "op": "sketch",
            "label": "pill_holes_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": pill_entities,
        },
        {
            "op": "extrude",
            "label": "pill_holes",
            "sketch": "pill_holes_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 12.0,
        },
    ]


def black_core_base_ops() -> list[dict[str, Any]]:
    """Recessed piano-black inner core with matching sleek R=5.5 semicircle at X=73.0."""
    sections = [
        ("c0", 0.0, -23.3, 43.2, 2.0, 15.1, 16.7),
        ("c1", 10.0, -23.3, 43.2, 2.0, 15.1, 16.7),
        ("c2", 26.0, -25.2, 43.2, 1.8, 16.2, 16.7),
        ("c3", 44.0, -33.2, 34.2, -2.0, 16.5, 16.6),
        ("c4", 60.0, -47.7, 9.2, -16.5, 12.6, 13.1),
    ]
    ops: list[dict[str, Any]] = []
    for tag, x_off, y_min, y_max, z_mid, b_top, b_bot in sections:
        ops.append(
            {
                "op": "sketch",
                "label": f"top_{tag}",
                "plane": "YZ",
                "offset": x_off,
                "entities": [
                    {
                        "name": f"top_{tag}_c",
                        "type": "b_spline",
                        "degree": 3,
                        "control_points": bezier_half(y_min, y_max, z_mid, +b_top),
                        "knots": KNOTS_4,
                    }
                ],
            }
        )
        ops.append(
            {
                "op": "sketch",
                "label": f"bot_{tag}",
                "plane": "YZ",
                "offset": x_off,
                "entities": [
                    {
                        "name": f"bot_{tag}_c",
                        "type": "b_spline",
                        "degree": 3,
                        "control_points": bezier_half(y_min, y_max, z_mid, -b_bot),
                        "knots": KNOTS_4,
                    }
                ],
            }
        )

    ops.extend(
        [
            {
                "op": "sketch",
                "label": "top_c5",
                "plane": "YZ",
                "offset": 73.0,
                "entities": [
                    {
                        "name": "top_c5_arc",
                        "type": "arc",
                        "center": [-52.0, -36.0],
                        "start": [-57.5, -36.0],
                        "end": [-46.5, -36.0],
                        "dir": -1,
                    }
                ],
            },
            {
                "op": "sketch",
                "label": "bot_c5",
                "plane": "YZ",
                "offset": 73.0,
                "entities": [
                    {
                        "name": "bot_c5_arc",
                        "type": "arc",
                        "center": [-52.0, -36.0],
                        "start": [-57.5, -36.0],
                        "end": [-46.5, -36.0],
                        "dir": 1,
                    }
                ],
            },
            {
                "op": "sketch",
                "label": "cap_c5_sk",
                "plane": "YZ",
                "offset": 73.0,
                "entities": [
                    {"name": "cap_c5_c", "type": "circle", "center": [-52.0, -36.0], "radius": 5.5}
                ],
            },
            {
                "op": "surface_loft",
                "label": "loft_c_ctr_t",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": "top_c0", "open_confirmed": True},
                    {"label": "top_c1", "open_confirmed": True},
                ],
                "as_quilt": "c_ctr_t_q",
            },
            {
                "op": "surface_loft",
                "label": "loft_c_ctr_b",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": "bot_c0", "open_confirmed": True},
                    {"label": "bot_c1", "open_confirmed": True},
                ],
                "as_quilt": "c_ctr_b_q",
            },
            {
                "op": "surface_loft",
                "label": "loft_c_w_t",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"top_c{i}", "open_confirmed": True} for i in (1, 2, 3, 4, 5)
                ],
                "as_quilt": "c_w_t_q",
            },
            {
                "op": "surface_loft",
                "label": "loft_c_w_b",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"bot_c{i}", "open_confirmed": True} for i in (1, 2, 3, 4, 5)
                ],
                "as_quilt": "c_w_b_q",
            },
            {
                "op": "surface_fill",
                "label": "cap_c5",
                "sketch": "cap_c5_sk",
                "as_quilt": "cap_c5_q",
            },
            {
                "op": "quilt_merge",
                "label": "cm1",
                "target": {"kind": "quilt_alias", "alias": "c_ctr_t_q"},
                "tool": {"kind": "quilt_alias", "alias": "c_ctr_b_q"},
                "as_quilt": "cm1_q",
            },
            {
                "op": "quilt_merge",
                "label": "cm2",
                "target": {"kind": "quilt_alias", "alias": "cm1_q"},
                "tool": {"kind": "quilt_alias", "alias": "c_w_t_q"},
                "as_quilt": "cm2_q",
            },
            {
                "op": "quilt_merge",
                "label": "cm3",
                "target": {"kind": "quilt_alias", "alias": "cm2_q"},
                "tool": {"kind": "quilt_alias", "alias": "c_w_b_q"},
                "as_quilt": "cm3_q",
            },
            {
                "op": "quilt_merge",
                "label": "cm4",
                "target": {"kind": "quilt_alias", "alias": "cm3_q"},
                "tool": {"kind": "quilt_alias", "alias": "cap_c5_q"},
                "as_quilt": "c_right_q",
            },
        ]
    )
    return ops


def black_core_finish_ops() -> list[dict[str, Any]]:
    """Mirror, solidify, flush domes, STRICT 0.5 mm clearance relief everywhere (0 interference with white_shell & sticks!),
    USB-C slot, and speaker micro-hole array!
    """
    carc_r = _oval_arc_pts(73.0, -52.0, 4.0, 5.5)
    carc_l = [[-p[0], p[1]] for p in carc_r]
    spk_entities = [
        {"name": f"spk_{r}_{c}", "type": "circle", "center": [sx, sy], "radius": 0.55}
        for r, sy in enumerate((-15.0, -17.5))
        for c, sx in enumerate((-6.0, -3.0, 0.0, 3.0, 6.0))
    ]
    return [
        {
            "op": "mirror",
            "label": "c_mirror_l",
            "plane": {"kind": "datum_plane", "axis": "x"},
            "references": [{"kind": "quilt_alias", "alias": "c_right_q"}],
            "as_quilt": "c_left_q",
        },
        {
            "op": "quilt_merge",
            "label": "c_join",
            "target": {"kind": "quilt_alias", "alias": "c_right_q"},
            "tool": {"kind": "quilt_alias", "alias": "c_left_q"},
            "as_quilt": "c_outer_q",
        },
        {
            "op": "solidify",
            "label": "c_solid",
            "reference": {"kind": "quilt_alias", "alias": "c_outer_q"},
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "cdome_r_sk",
            "plane": "XY",
            "offset": -36.0,
            "entities": [
                {
                    "name": "ca_r",
                    "type": "centerline",
                    "start": [70.0, -52.0],
                    "end": [79.0, -52.0],
                },
                {"name": "cb_r", "type": "line", "start": [72.0, -52.0], "end": [72.0, -46.5]},
                {"name": "cc_r", "type": "line", "start": [72.0, -46.5], "end": [73.0, -46.5]},
                {
                    "name": "cell_r",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": carc_r,
                    "knots": KNOTS_4,
                },
                {"name": "ccl_r", "type": "line", "start": [77.0, -52.0], "end": [72.0, -52.0]},
            ],
        },
        {
            "op": "revolve",
            "label": "cdome_r",
            "sketch": "cdome_r_sk",
            "angle": 360.0,
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "cdome_l_sk",
            "plane": "XY",
            "offset": -36.0,
            "entities": [
                {
                    "name": "ca_l",
                    "type": "centerline",
                    "start": [-79.0, -52.0],
                    "end": [-70.0, -52.0],
                },
                {"name": "cb_l", "type": "line", "start": [-72.0, -52.0], "end": [-72.0, -46.5]},
                {"name": "cc_l", "type": "line", "start": [-72.0, -46.5], "end": [-73.0, -46.5]},
                {
                    "name": "cell_l",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": carc_l,
                    "knots": KNOTS_4,
                },
                {"name": "ccl_l", "type": "line", "start": [-77.0, -52.0], "end": [-72.0, -52.0]},
            ],
        },
        {
            "op": "revolve",
            "label": "cdome_l",
            "sketch": "cdome_l_sk",
            "angle": 360.0,
            "mode": "add",
        },
        # 1. Strict 0.5 mm clearance relief under white wings for ALL |X| >= 22.5 (so U-chin sides & wings NEVER touch!)
        {
            "op": "sketch",
            "label": "c_wing_relief_sk",
            "plane": "XZ",
            "offset": 55.0,
            "entities": [
                {"name": "wr1", "type": "line", "start": [22.5, 0.0], "end": [28.0, 0.0]},
                {"name": "wr2", "type": "line", "start": [28.0, 0.0], "end": [46.0, -11.0]},
                {"name": "wr3", "type": "line", "start": [46.0, -11.0], "end": [66.0, -33.5]},
                {"name": "wr4", "type": "line", "start": [66.0, -33.5], "end": [85.0, -37.0]},
                {"name": "wr5", "type": "line", "start": [85.0, -37.0], "end": [85.0, 26.0]},
                {"name": "wr6", "type": "line", "start": [85.0, 26.0], "end": [22.5, 26.0]},
                {"name": "wr7", "type": "line", "start": [22.5, 26.0], "end": [22.5, 0.0]},
                {"name": "wl1", "type": "line", "start": [-22.5, 0.0], "end": [-22.5, 26.0]},
                {"name": "wl2", "type": "line", "start": [-22.5, 26.0], "end": [-85.0, 26.0]},
                {"name": "wl3", "type": "line", "start": [-85.0, 26.0], "end": [-85.0, -37.0]},
                {"name": "wl4", "type": "line", "start": [-85.0, -37.0], "end": [-66.0, -33.5]},
                {"name": "wl5", "type": "line", "start": [-66.0, -33.5], "end": [-46.0, -11.0]},
                {"name": "wl6", "type": "line", "start": [-46.0, -11.0], "end": [-28.0, 0.0]},
                {"name": "wl7", "type": "line", "start": [-28.0, 0.0], "end": [-22.5, 0.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "c_wing_relief",
            "sketch": "c_wing_relief_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 125.0,
        },
        # 2. Strict clearance relief under center joystick bridge & volcano bosses (|X| <= 29.5, Y in [-16.0, 6.5], down to Z=-1.0)
        {
            "op": "sketch",
            "label": "c_mid_relief_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                {"name": "mr1", "type": "line", "start": [-29.5, -16.0], "end": [29.5, -16.0]},
                {"name": "mr2", "type": "line", "start": [29.5, -16.0], "end": [29.5, 6.5]},
                {"name": "mr3", "type": "line", "start": [29.5, 6.5], "end": [-29.5, 6.5]},
                {"name": "mr4", "type": "line", "start": [-29.5, 6.5], "end": [-29.5, -16.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "c_mid_relief",
            "sketch": "c_mid_relief_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 25.0,
        },
        # 3. Clean circular relief pockets around both volcano bosses & thumbstick dust domes (center (±21,-7.5), R=13.5, down to Z=-1.0 -> 0 interference!)
        {
            "op": "sketch",
            "label": "c_stick_relief_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                {"name": "csr", "type": "circle", "center": [21.0, -7.5], "radius": 13.5},
                {"name": "csl", "type": "circle", "center": [-21.0, -7.5], "radius": 13.5},
            ],
        },
        {
            "op": "extrude",
            "label": "c_stick_relief",
            "sketch": "c_stick_relief_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 25.0,
        },
        # 4. Flat touchpad seat at Z=13.5 (|X| <= 23.0, Y in [4.5, 50.0])
        {
            "op": "sketch",
            "label": "c_tp_seat_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                {"name": "ts1", "type": "line", "start": [-23.0, 4.5], "end": [23.0, 4.5]},
                {"name": "ts2", "type": "line", "start": [23.0, 4.5], "end": [23.0, 50.0]},
                {"name": "ts3", "type": "line", "start": [23.0, 50.0], "end": [-23.0, 50.0]},
                {"name": "ts4", "type": "line", "start": [-23.0, 50.0], "end": [-23.0, 4.5]},
            ],
        },
        {
            "op": "extrude",
            "label": "c_tp_seat",
            "sketch": "c_tp_seat_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 10.5,
        },
        # 5. USB-C recessed slot on XZ plane at Y=+45.0
        {
            "op": "sketch",
            "label": "usbc_sk",
            "plane": "XZ",
            "offset": 45.0,
            "entities": [
                {"name": "u_top", "type": "line", "start": [-2.9, 5.7], "end": [2.9, 5.7]},
                {
                    "name": "u_r",
                    "type": "arc",
                    "center": [2.9, 4.0],
                    "start": [2.9, 5.7],
                    "end": [2.9, 2.3],
                    "dir": -1,
                },
                {"name": "u_bot", "type": "line", "start": [2.9, 2.3], "end": [-2.9, 2.3]},
                {
                    "name": "u_l",
                    "type": "arc",
                    "center": [-2.9, 4.0],
                    "start": [-2.9, 2.3],
                    "end": [-2.9, 5.7],
                    "dir": -1,
                },
            ],
        },
        {
            "op": "extrude",
            "label": "usbc_cut",
            "sketch": "usbc_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 6.0,
        },
        # 6. Speaker micro-hole array on lower center chin
        {
            "op": "sketch",
            "label": "spk_sk",
            "plane": "XY",
            "offset": 20.0,
            "entities": spk_entities,
        },
        {
            "op": "extrude",
            "label": "spk_holes",
            "sketch": "spk_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 11.0,
        },
    ]


def bumper_ops(side: int) -> list[dict[str, Any]]:
    """Snug curved L1/R1 bumper tucked cleanly inside shoulder bay (Y in [32.2, 41.0], Z in [6.5, 13.0])."""
    x0, x1 = (34.5, 55.5) if side > 0 else (-55.5, -34.5)
    return [
        {
            "op": "sketch",
            "label": "bumper_sk",
            "plane": "XY",
            "offset": 6.5,
            "entities": [
                {"name": "b_back", "type": "line", "start": [x0, 32.2], "end": [x1, 32.2]},
                {"name": "b_out", "type": "line", "start": [x1, 32.2], "end": [x1, 37.5]},
                {
                    "name": "b_front",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [x1, 37.5],
                        [x1 * 0.72 + x0 * 0.28, 41.0],
                        [x1 * 0.28 + x0 * 0.72, 41.8],
                        [x0, 39.5],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "b_in", "type": "line", "start": [x0, 39.5], "end": [x0, 32.2]},
            ],
        },
        {
            "op": "extrude",
            "label": "bumper_body",
            "sketch": "bumper_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 6.5,
        },
    ]


def trigger_ops(side: int) -> list[dict[str, Any]]:
    """Snug curved finger-hook L2/R2 trigger tucked cleanly below L1/R1 (0.5 mm gap)."""
    x_start = 36.0 if side > 0 else -54.0
    return [
        {
            "op": "sketch",
            "label": "trigger_sk",
            "plane": "YZ",
            "offset": x_start,
            "entities": [
                {"name": "t_top", "type": "line", "start": [33.0, 5.2], "end": [40.0, 5.2]},
                {
                    "name": "t_front",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [[40.0, 5.2], [43.0, 1.2], [44.5, -4.5], [42.0, -9.5]],
                    "knots": KNOTS_4,
                },
                {"name": "t_lip", "type": "line", "start": [42.0, -9.5], "end": [38.5, -9.8]},
                {
                    "name": "t_back",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [[38.5, -9.8], [39.0, -4.0], [36.5, 1.0], [33.0, 1.5]],
                    "knots": KNOTS_4,
                },
                {"name": "t_close", "type": "line", "start": [33.0, 1.5], "end": [33.0, 5.2]},
            ],
        },
        {
            "op": "extrude",
            "label": "trigger_body",
            "sketch": "trigger_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 18.0,
        },
    ]


def touchpad_ops() -> list[dict[str, Any]]:
    """12-degree forward-tilted trapezoidal touchpad sitting flush with white faceplate brow."""
    tan12 = math.tan(math.radians(12.0))
    y0, y1 = 6.5, 40.5
    zt0, zt1 = 19.8 - (y0 - 23.5) * tan12, 19.8 - (y1 - 23.5) * tan12
    zb0, zb1 = zt0 - 3.0, zt1 - 3.0
    return [
        {
            "op": "sketch",
            "label": "tp_plan_sk",
            "plane": "XY",
            "offset": 12.0,
            "entities": [
                {"name": "tp1", "type": "line", "start": [-25.0, y0], "end": [25.0, y0]},
                {"name": "tp2", "type": "line", "start": [25.0, y0], "end": [29.5, y1]},
                {"name": "tp3", "type": "line", "start": [29.5, y1], "end": [-29.5, y1]},
                {"name": "tp4", "type": "line", "start": [-29.5, y1], "end": [-25.0, y0]},
            ],
        },
        {
            "op": "extrude",
            "label": "tp_block",
            "sketch": "tp_plan_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 14.0,
        },
        {
            "op": "sketch",
            "label": "tp_tilt_cut_sk",
            "plane": "YZ",
            "offset": -35.0,
            "entities": [
                {
                    "name": "tu1",
                    "type": "line",
                    "start": [y0 - 2, zt0 + 2 * tan12],
                    "end": [y1 + 2, zt1 - 2 * tan12],
                },
                {
                    "name": "tu2",
                    "type": "line",
                    "start": [y1 + 2, zt1 - 2 * tan12],
                    "end": [y1 + 2, 28.0],
                },
                {"name": "tu3", "type": "line", "start": [y1 + 2, 28.0], "end": [y0 - 2, 28.0]},
                {
                    "name": "tu4",
                    "type": "line",
                    "start": [y0 - 2, 28.0],
                    "end": [y0 - 2, zt0 + 2 * tan12],
                },
                {
                    "name": "tb1",
                    "type": "line",
                    "start": [y0 - 2, zb0 + 2 * tan12],
                    "end": [y1 + 2, zb1 - 2 * tan12],
                },
                {
                    "name": "tb2",
                    "type": "line",
                    "start": [y1 + 2, zb1 - 2 * tan12],
                    "end": [y1 + 2, 10.0],
                },
                {"name": "tb3", "type": "line", "start": [y1 + 2, 10.0], "end": [y0 - 2, 10.0]},
                {
                    "name": "tb4",
                    "type": "line",
                    "start": [y0 - 2, 10.0],
                    "end": [y0 - 2, zb0 + 2 * tan12],
                },
            ],
        },
        {
            "op": "extrude",
            "label": "tp_tilt_cut",
            "sketch": "tp_tilt_cut_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 70.0,
        },
    ]


def lightbar_ops(side: int) -> list[dict[str, Any]]:
    """1.2 mm ice-blue glowing lightbar strip flanking touchpad."""
    tan12 = math.tan(math.radians(12.0))
    y0, y1 = 6.8, 40.2
    zt0, zt1 = 19.6 - (y0 - 23.5) * tan12, 19.6 - (y1 - 23.5) * tan12
    zb0, zb1 = zt0 - 1.8, zt1 - 1.8
    if side > 0:
        p0, p1, p2, p3 = [25.6, y0], [26.8, y0], [31.3, y1], [30.1, y1]
    else:
        p0, p1, p2, p3 = [-26.8, y0], [-25.6, y0], [-30.1, y1], [-31.3, y1]
    return [
        {
            "op": "sketch",
            "label": "lb_plan_sk",
            "plane": "XY",
            "offset": 14.0,
            "entities": [
                {"name": "l1", "type": "line", "start": p0, "end": p1},
                {"name": "l2", "type": "line", "start": p1, "end": p2},
                {"name": "l3", "type": "line", "start": p2, "end": p3},
                {"name": "l4", "type": "line", "start": p3, "end": p0},
            ],
        },
        {
            "op": "extrude",
            "label": "lb_block",
            "sketch": "lb_plan_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 11.0,
        },
        {
            "op": "sketch",
            "label": "lb_tilt_sk",
            "plane": "YZ",
            "offset": -35.0,
            "entities": [
                {
                    "name": "lu1",
                    "type": "line",
                    "start": [y0 - 2, zt0 + 2 * tan12],
                    "end": [y1 + 2, zt1 - 2 * tan12],
                },
                {
                    "name": "lu2",
                    "type": "line",
                    "start": [y1 + 2, zt1 - 2 * tan12],
                    "end": [y1 + 2, 27.0],
                },
                {"name": "lu3", "type": "line", "start": [y1 + 2, 27.0], "end": [y0 - 2, 27.0]},
                {
                    "name": "lu4",
                    "type": "line",
                    "start": [y0 - 2, 27.0],
                    "end": [y0 - 2, zt0 + 2 * tan12],
                },
                {
                    "name": "lb1",
                    "type": "line",
                    "start": [y0 - 2, zb0 + 2 * tan12],
                    "end": [y1 + 2, zb1 - 2 * tan12],
                },
                {
                    "name": "lb2",
                    "type": "line",
                    "start": [y1 + 2, zb1 - 2 * tan12],
                    "end": [y1 + 2, 12.0],
                },
                {"name": "lb3", "type": "line", "start": [y1 + 2, 12.0], "end": [y0 - 2, 12.0]},
                {
                    "name": "lb4",
                    "type": "line",
                    "start": [y0 - 2, 12.0],
                    "end": [y0 - 2, zb0 + 2 * tan12],
                },
            ],
        },
        {
            "op": "extrude",
            "label": "lb_tilt",
            "sketch": "lb_tilt_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 70.0,
        },
    ]


def thumbstick_ops(cx: float, cy: float = -7.5) -> list[dict[str, Any]]:
    """Revolved PS5 thumbstick: dust dome + stem + concave-top mushroom cap."""
    z_dome_top = 11.0 + math.sqrt(9.0**2 - 3.2**2)
    return [
        {
            "op": "sketch",
            "label": "stick_sk",
            "plane": "XZ",
            "offset": cy,
            "entities": [
                {"name": "s_axis", "type": "centerline", "start": [cx, 8.0], "end": [cx, 32.0]},
                {"name": "s_base", "type": "line", "start": [cx, 11.0], "end": [cx + 9.0, 11.0]},
                {
                    "name": "s_dome",
                    "type": "arc",
                    "center": [cx, 11.0],
                    "start": [cx + 9.0, 11.0],
                    "end": [cx + 3.2, z_dome_top],
                    "dir": 1,
                },
                {
                    "name": "s_stem",
                    "type": "line",
                    "start": [cx + 3.2, z_dome_top],
                    "end": [cx + 3.2, 24.5],
                },
                {
                    "name": "s_flare",
                    "type": "line",
                    "start": [cx + 3.2, 24.5],
                    "end": [cx + 8.8, 26.2],
                },
                {
                    "name": "s_rim",
                    "type": "line",
                    "start": [cx + 8.8, 26.2],
                    "end": [cx + 8.8, 28.2],
                },
                {
                    "name": "s_lip",
                    "type": "line",
                    "start": [cx + 8.8, 28.2],
                    "end": [cx + 7.2, 28.6],
                },
                {
                    "name": "s_dish",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [cx + 7.2, 28.6],
                        [cx + 4.8, 27.6],
                        [cx + 2.4, 27.3],
                        [cx, 27.3],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "s_close", "type": "line", "start": [cx, 27.3], "end": [cx, 11.0]},
            ],
        },
        {
            "op": "revolve",
            "label": "stick_body",
            "sketch": "stick_sk",
            "angle": 360.0,
            "mode": "add",
        },
    ]


def action_button_ops(cx: float, cy: float, z_top: float) -> list[dict[str, Any]]:
    """Proud cylindrical action button (Ø7.0 mm -> 0.3 mm gap in Ø7.6 hole) with spherical dome top."""
    return [
        {
            "op": "sketch",
            "label": "btn_sk",
            "plane": "XZ",
            "offset": cy,
            "entities": [
                {
                    "name": "ba",
                    "type": "centerline",
                    "start": [cx, z_top - 8.0],
                    "end": [cx, z_top + 2.0],
                },
                {
                    "name": "b1",
                    "type": "line",
                    "start": [cx, z_top - 5.5],
                    "end": [cx + 3.5, z_top - 5.5],
                },
                {
                    "name": "b2",
                    "type": "line",
                    "start": [cx + 3.5, z_top - 5.5],
                    "end": [cx + 3.5, z_top - 0.6],
                },
                {
                    "name": "b3",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [cx + 3.5, z_top - 0.6],
                        [cx + 3.5, z_top + 0.1],
                        [cx + 1.8, z_top + 0.4],
                        [cx, z_top + 0.4],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "b4",
                    "type": "line",
                    "start": [cx, z_top + 0.4],
                    "end": [cx, z_top - 5.5],
                },
            ],
        },
        {"op": "revolve", "label": "btn_body", "sketch": "btn_sk", "angle": 360.0, "mode": "add"},
    ]


def dpad_key_ops(direction: str) -> list[dict[str, Any]]:
    """Compact split D-pad arrow key squarely seated on left faceplate with inward ergonomic slope."""
    boxes = {
        "up": (-47.5, 15.3, -41.5, 21.9),
        "down": (-47.5, 1.1, -41.5, 7.7),
        "left": (-54.9, 8.5, -48.3, 14.5),
        "right": (-40.7, 8.5, -34.1, 14.5),
    }
    x0, y0, x1, y1 = boxes[direction]
    z_base = 12.5
    z_hi = 19.6
    z_lo = 18.5
    ops: list[dict[str, Any]] = [
        {
            "op": "sketch",
            "label": "dpk_sk",
            "plane": "XY",
            "offset": z_base,
            "entities": [
                {"name": "d1", "type": "line", "start": [x0, y0], "end": [x1, y0]},
                {"name": "d2", "type": "line", "start": [x1, y0], "end": [x1, y1]},
                {"name": "d3", "type": "line", "start": [x1, y1], "end": [x0, y1]},
                {"name": "d4", "type": "line", "start": [x0, y1], "end": [x0, y0]},
            ],
        },
        {
            "op": "extrude",
            "label": "dpk_body",
            "sketch": "dpk_sk",
            "mode": "add",
            "direction": "positive",
            "depth": z_hi - z_base + 0.5,
        },
    ]
    if direction in ("up", "down"):
        za, zb = (z_lo, z_hi) if direction == "up" else (z_hi, z_lo)
        ops.extend(
            [
                {
                    "op": "sketch",
                    "label": "dpk_slp_sk",
                    "plane": "YZ",
                    "offset": x0 - 1.0,
                    "entities": [
                        {
                            "name": "s1",
                            "type": "line",
                            "start": [y0 - 0.5, za],
                            "end": [y1 + 0.5, zb],
                        },
                        {
                            "name": "s2",
                            "type": "line",
                            "start": [y1 + 0.5, zb],
                            "end": [y1 + 0.5, z_hi + 2.0],
                        },
                        {
                            "name": "s3",
                            "type": "line",
                            "start": [y1 + 0.5, z_hi + 2.0],
                            "end": [y0 - 0.5, z_hi + 2.0],
                        },
                        {
                            "name": "s4",
                            "type": "line",
                            "start": [y0 - 0.5, z_hi + 2.0],
                            "end": [y0 - 0.5, za],
                        },
                    ],
                },
                {
                    "op": "extrude",
                    "label": "dpk_slp",
                    "sketch": "dpk_slp_sk",
                    "mode": "cut",
                    "direction": "positive",
                    "depth": (x1 - x0) + 2.0,
                },
            ]
        )
    else:
        za, zb = (z_hi, z_lo) if direction == "left" else (z_lo, z_hi)
        ops.extend(
            [
                {
                    "op": "sketch",
                    "label": "dpk_slp_sk",
                    "plane": "XZ",
                    "offset": y1 + 1.0,
                    "entities": [
                        {
                            "name": "s1",
                            "type": "line",
                            "start": [x0 - 0.5, za],
                            "end": [x1 + 0.5, zb],
                        },
                        {
                            "name": "s2",
                            "type": "line",
                            "start": [x1 + 0.5, zb],
                            "end": [x1 + 0.5, z_hi + 2.0],
                        },
                        {
                            "name": "s3",
                            "type": "line",
                            "start": [x1 + 0.5, z_hi + 2.0],
                            "end": [x0 - 0.5, z_hi + 2.0],
                        },
                        {
                            "name": "s4",
                            "type": "line",
                            "start": [x0 - 0.5, z_hi + 2.0],
                            "end": [x0 - 0.5, za],
                        },
                    ],
                },
                {
                    "op": "extrude",
                    "label": "dpk_slp",
                    "sketch": "dpk_slp_sk",
                    "mode": "cut",
                    "direction": "positive",
                    "depth": (y1 - y0) + 2.0,
                },
            ]
        )
    return ops


def small_pill_key_ops(
    cx: float, cy: float, w: float, h: float, z0: float, z1: float
) -> list[dict[str, Any]]:
    hw, hh = w * 0.5, h * 0.5
    return [
        {
            "op": "sketch",
            "label": "pill_sk",
            "plane": "XY",
            "offset": z0,
            "entities": [
                {
                    "name": "p1",
                    "type": "line",
                    "start": [cx - hw, cy - hh],
                    "end": [cx + hw, cy - hh],
                },
                {
                    "name": "p2",
                    "type": "line",
                    "start": [cx + hw, cy - hh],
                    "end": [cx + hw, cy + hh],
                },
                {
                    "name": "p3",
                    "type": "line",
                    "start": [cx + hw, cy + hh],
                    "end": [cx - hw, cy + hh],
                },
                {
                    "name": "p4",
                    "type": "line",
                    "start": [cx - hw, cy + hh],
                    "end": [cx - hw, cy - hh],
                },
            ],
        },
        {
            "op": "extrude",
            "label": "pill_body",
            "sketch": "pill_sk",
            "mode": "add",
            "direction": "positive",
            "depth": z1 - z0,
        },
    ]
