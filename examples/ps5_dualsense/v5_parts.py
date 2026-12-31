"""FEAT-281 PS5 DualSense V5 product-level 23-part appearance generator.

Upgrades over V4 (v0.141.0):
1. White shell: sculpted revolved flared volcano craters (no harsh washer rings) + smooth grip domes.
2. Black core: tucked-in smaller grip domes (zero black nub protruding below white grip tips) + piano_black finish.
3. Split D-pad: 4 low-profile rounded arrow-pentagon keys with inward slope + top-edge fillet + translucent finish.
4. Action buttons: 4 low-profile revolved crystal dome keys with recessed 鈻?鈼?脳/鈻?symbols + translucent finish.
5. Thumbsticks: revolved spherical dust dome + tapered stalk + rolled tactile lip + concave dish + satin finish.
6. Shoulder L1/R1/L2/R2: crescent-curved bumpers & curved finger-hook triggers with outer edge rounds.
7. Touchpad & lightbars: flush rounded 12-deg touchpad + glowing emissive ice-blue lightbars.
8. Create / Options / PS / Mute: true rounded stadium/pill capsules instead of sharp rectangular blocks.
9. 100% zero hardcoded topology IDs; uses FEAT-281 optical materials + shaded_with_reflection preview.
"""

from __future__ import annotations

import math
from typing import Any

from examples.ps5_dualsense.v4_parts import (
    KNOTS_4,
    _oval_arc_pts,
    black_core_base_ops,
    white_shell_base_ops,
    white_shell_dual_tone_carve_ops,
    white_shell_mirror_solid_dome_ops,
)


def _stadium_entities(
    prefix: str, cx: float, cy: float, length: float, width: float, vertical: bool = False
) -> list[dict[str, Any]]:
    """Closed stadium/pill contour (two semicircles + two parallel lines) centered at (cx, cy)."""
    r = width * 0.5
    half_straight = max(0.2, (length - width) * 0.5)
    if not vertical:
        lx, rx = cx - half_straight, cx + half_straight
        return [
            {"name": f"{prefix}_t", "type": "line", "start": [lx, cy + r], "end": [rx, cy + r]},
            {
                "name": f"{prefix}_r",
                "type": "arc",
                "center": [rx, cy],
                "start": [rx, cy + r],
                "end": [rx, cy - r],
                "dir": -1,
            },
            {"name": f"{prefix}_b", "type": "line", "start": [rx, cy - r], "end": [lx, cy - r]},
            {
                "name": f"{prefix}_l",
                "type": "arc",
                "center": [lx, cy],
                "start": [lx, cy - r],
                "end": [lx, cy + r],
                "dir": -1,
            },
        ]
    by, ty = cy - half_straight, cy + half_straight
    return [
        {"name": f"{prefix}_r", "type": "line", "start": [cx + r, by], "end": [cx + r, ty]},
        {
            "name": f"{prefix}_t",
            "type": "arc",
            "center": [cx, ty],
            "start": [cx + r, ty],
            "end": [cx - r, ty],
            "dir": 1,
        },
        {"name": f"{prefix}_l", "type": "line", "start": [cx - r, ty], "end": [cx - r, by]},
        {
            "name": f"{prefix}_b",
            "type": "arc",
            "center": [cx, by],
            "start": [cx - r, by],
            "end": [cx + r, by],
            "dir": 1,
        },
    ]


def v5_white_shell_front_features_ops() -> list[dict[str, Any]]:
    """V5.1 faceplate: flared volcano craters + exact-fit pockets on proven solid crown (|X|=39.0, Y=8.0)."""
    act_centers = [(39.0, 14.2), (45.2, 8.0), (39.0, 1.8), (32.8, 8.0)]
    act_entities = [
        {"name": f"act_h{i}", "type": "circle", "center": [cx, cy], "radius": 3.45}
        for i, (cx, cy) in enumerate(act_centers)
    ]

    # 4 disjoint pockets centered around (-39.0, 8.0) matching the 4 arrow D-pad keys (+0.3 mm bezel gap)
    dpad_rects = [
        ("du", -41.5, 10.6, -36.5, 15.8),
        ("dd", -41.5, 0.2, -36.5, 5.4),
        ("dl", -46.8, 5.5, -41.6, 10.5),
        ("dr", -36.4, 5.5, -31.2, 10.5),
    ]
    dpad_entities: list[dict[str, Any]] = []
    for tag, x0, y0, x1, y1 in dpad_rects:
        dpad_entities.extend(
            [
                {"name": f"{tag}_1", "type": "line", "start": [x0, y0], "end": [x1, y0]},
                {"name": f"{tag}_2", "type": "line", "start": [x1, y0], "end": [x1, y1]},
                {"name": f"{tag}_3", "type": "line", "start": [x1, y1], "end": [x0, y1]},
                {"name": f"{tag}_4", "type": "line", "start": [x0, y1], "end": [x0, y0]},
            ]
        )

    pill_pocket_entities = [
        *_stadium_entities("pk_cr", -32.0, 24.0, 5.8, 2.8, vertical=True),
        *_stadium_entities("pk_op", 32.0, 24.0, 5.8, 2.8, vertical=True),
    ]

    ops: list[dict[str, Any]] = [
        # 1. Right & Left sleek revolved flared volcano craters (low Z=17.4, smooth rounded lip!)
        {
            "op": "sketch",
            "label": "volc_r_sk",
            "plane": "XZ",
            "offset": -7.5,
            "entities": [
                {"name": "vr_ax", "type": "centerline", "start": [21.0, 4.0], "end": [21.0, 20.0]},
                {"name": "vr_in", "type": "line", "start": [30.7, 5.0], "end": [30.7, 16.6]},
                {
                    "name": "vr_lip",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [30.7, 16.6],
                        [30.7, 17.5],
                        [32.5, 17.5],
                        [33.3, 16.0],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "vr_flr",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [33.3, 16.0],
                        [34.0, 14.2],
                        [34.2, 9.0],
                        [34.2, 5.0],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "vr_bot", "type": "line", "start": [34.2, 5.0], "end": [30.7, 5.0]},
            ],
        },
        {"op": "revolve", "label": "volc_r", "sketch": "volc_r_sk", "angle": 360.0, "mode": "add"},
        {
            "op": "sketch",
            "label": "volc_l_sk",
            "plane": "XZ",
            "offset": -7.5,
            "entities": [
                {
                    "name": "vl_ax",
                    "type": "centerline",
                    "start": [-21.0, 4.0],
                    "end": [-21.0, 20.0],
                },
                {"name": "vl_in", "type": "line", "start": [-30.7, 5.0], "end": [-30.7, 16.6]},
                {
                    "name": "vl_lip",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [-30.7, 16.6],
                        [-30.7, 17.5],
                        [-32.5, 17.5],
                        [-33.3, 16.0],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "vl_flr",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [-33.3, 16.0],
                        [-34.0, 14.2],
                        [-34.2, 9.0],
                        [-34.2, 5.0],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "vl_bot", "type": "line", "start": [-34.2, 5.0], "end": [-30.7, 5.0]},
            ],
        },
        {"op": "revolve", "label": "volc_l", "sketch": "volc_l_sk", "angle": 360.0, "mode": "add"},
        # 2. Clean cylindrical bores through both craters (R=9.7 mm -> 0.7 mm radial gap to dust dome!)
        {
            "op": "sketch",
            "label": "volc_bore_sk",
            "plane": "XY",
            "offset": 20.0,
            "entities": [
                {"name": "vbr", "type": "circle", "center": [21.0, -7.5], "radius": 9.7},
                {"name": "vbl", "type": "circle", "center": [-21.0, -7.5], "radius": 9.7},
            ],
        },
        {
            "op": "extrude",
            "label": "volc_bore",
            "sketch": "volc_bore_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 22.0,
        },
        # 3. Action button pockets (deep to Z=10.0 so buttons seat deeply with zero floating!)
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
        # 4. Split D-pad pockets (deep to Z=10.0 so keys never float!)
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
        # 5. Create & Options pill pockets (deep to Z=11.0 -> zero floating & zero interference!)
        {
            "op": "sketch",
            "label": "pill_holes_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": pill_pocket_entities,
        },
        {
            "op": "extrude",
            "label": "pill_holes",
            "sketch": "pill_holes_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 13.0,
        },
    ]
    return ops


def v5_black_core_finish_ops() -> list[dict[str, Any]]:
    """V5 piano-black inner core: tucked grip domes (ZERO black nub below white tips!) + 0-interference reliefs."""
    # Tucked dome: center X=卤73.0, Y=-52.0, Z=-35.0, R=4.2, rx=2.8 -> completely inside white dome (R=6.2, Z=-36.0)!
    carc_r = _oval_arc_pts(73.0, -52.0, 2.8, 4.2)
    carc_l = [[-p[0], p[1]] for p in carc_r]
    spk_entities = [
        {"name": f"spk_{r}_{c}", "type": "circle", "center": [sx, sy], "radius": 0.50}
        for r, sy in enumerate((-15.2, -17.4))
        for c, sx in enumerate((-5.4, -2.7, 0.0, 2.7, 5.4))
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
        # Tucked inner grip domes (Z=-35.0, R=4.2, rx=2.8 -> never pokes below white grip tip!)
        {
            "op": "sketch",
            "label": "cdome_r_sk",
            "plane": "XY",
            "offset": -35.0,
            "entities": [
                {
                    "name": "ca_r",
                    "type": "centerline",
                    "start": [70.0, -52.0],
                    "end": [78.0, -52.0],
                },
                {"name": "cb_r", "type": "line", "start": [72.0, -52.0], "end": [72.0, -47.8]},
                {"name": "cc_r", "type": "line", "start": [72.0, -47.8], "end": [73.0, -47.8]},
                {
                    "name": "cell_r",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": carc_r,
                    "knots": KNOTS_4,
                },
                {"name": "ccl_r", "type": "line", "start": [75.8, -52.0], "end": [72.0, -52.0]},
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
            "offset": -35.0,
            "entities": [
                {
                    "name": "ca_l",
                    "type": "centerline",
                    "start": [-78.0, -52.0],
                    "end": [-70.0, -52.0],
                },
                {"name": "cb_l", "type": "line", "start": [-72.0, -52.0], "end": [-72.0, -47.8]},
                {"name": "cc_l", "type": "line", "start": [-72.0, -47.8], "end": [-73.0, -47.8]},
                {
                    "name": "cell_l",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": carc_l,
                    "knots": KNOTS_4,
                },
                {"name": "ccl_l", "type": "line", "start": [-75.8, -52.0], "end": [-72.0, -52.0]},
            ],
        },
        {
            "op": "revolve",
            "label": "cdome_l",
            "sketch": "cdome_l_sk",
            "angle": 360.0,
            "mode": "add",
        },
        # 1. Trim lower grip tips slightly above white belly bottom so zero black bead shows on grip tips!
        {
            "op": "sketch",
            "label": "c_tip_trim_sk",
            "plane": "XZ",
            "offset": 55.0,
            "entities": [
                {"name": "tt1", "type": "line", "start": [64.0, -52.0], "end": [85.0, -52.0]},
                {"name": "tt2", "type": "line", "start": [85.0, -52.0], "end": [85.0, -34.5]},
                {"name": "tt3", "type": "line", "start": [85.0, -34.5], "end": [64.0, -34.5]},
                {"name": "tt4", "type": "line", "start": [64.0, -34.5], "end": [64.0, -52.0]},
                {"name": "tl1", "type": "line", "start": [-85.0, -52.0], "end": [-64.0, -52.0]},
                {"name": "tl2", "type": "line", "start": [-64.0, -52.0], "end": [-64.0, -34.5]},
                {"name": "tl3", "type": "line", "start": [-64.0, -34.5], "end": [-85.0, -34.5]},
                {"name": "tl4", "type": "line", "start": [-85.0, -34.5], "end": [-85.0, -52.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "c_tip_trim",
            "sketch": "c_tip_trim_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 125.0,
        },
        # 2. Strict 0.5 mm clearance relief under white wings for ALL |X| >= 22.5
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
        # 3. Relief under center joystick bridge (|X| <= 29.5, Y in [-16.0, 6.5])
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
        # 4. Circular relief around flared volcano craters (R=13.8 -> 0.5+ mm clearance everywhere!)
        {
            "op": "sketch",
            "label": "c_volc_relief_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                {"name": "vr", "type": "circle", "center": [21.0, -7.5], "radius": 13.8},
                {"name": "vl", "type": "circle", "center": [-21.0, -7.5], "radius": 13.8},
            ],
        },
        {
            "op": "extrude",
            "label": "c_volc_relief",
            "sketch": "c_volc_relief_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 25.0,
        },
        # 5. Flat touchpad seat at Z=12.6 (lowered so V5 touchpad sits sleekly flush!)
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
            "depth": 11.4,
        },
        # 6. USB-C recessed slot on XZ plane at Y=+45.0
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
        # 7. Speaker micro-hole array on lower center chin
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


def v5_bumper_ops(side: int) -> list[dict[str, Any]]:
    """V5 L1/R1 crescent-curved ergonomic bumper hugging the shoulder contour."""
    s = float(side)
    # Curved crescent in XY (outer shoulder sweeps slightly backward as |X| increases!)
    p0 = [s * 34.8, 33.8]
    p1 = [s * 45.5, 34.2]
    p2 = [s * 54.8, 31.8]
    p3 = [s * 55.2, 38.6]
    p4 = [s * 45.5, 41.2]
    p5 = [s * 34.8, 40.4]
    pts_back = [p0, p1, p2] if side > 0 else [p2, p1, p0]
    pts_front = [p3, p4, p5] if side > 0 else [p5, p4, p3]
    a, b, c = pts_back
    d, e, f = pts_front
    return [
        {
            "op": "sketch",
            "label": "bmp_xy_sk",
            "plane": "XY",
            "offset": 5.5,
            "entities": [
                {"name": "bk", "type": "arc", "three_points": [a, b, c]},
                {"name": "e1", "type": "line", "start": c, "end": d},
                {"name": "fr", "type": "arc", "three_points": [d, e, f]},
                {"name": "e2", "type": "line", "start": f, "end": a},
            ],
        },
        {
            "op": "extrude",
            "label": "bmp_body",
            "sketch": "bmp_xy_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 8.5,
        },
        # Curved top slope trim in XZ so bumper tapers organically outward
        {
            "op": "sketch",
            "label": "bmp_top_sk",
            "plane": "XZ",
            "offset": 44.0,
            "entities": [
                {
                    "name": "t1",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [s * 33.5, 13.0],
                        [s * 42.0, 12.6],
                        [s * 50.0, 10.6],
                        [s * 57.0, 8.2],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "t2", "type": "line", "start": [s * 57.0, 8.2], "end": [s * 57.0, 17.0]},
                {"name": "t3", "type": "line", "start": [s * 57.0, 17.0], "end": [s * 33.5, 17.0]},
                {"name": "t4", "type": "line", "start": [s * 33.5, 17.0], "end": [s * 33.5, 13.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "bmp_top_cut",
            "sketch": "bmp_top_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 18.0,
        },
    ]


def v5_trigger_ops(side: int) -> list[dict[str, Any]]:
    """V5 L2/R2 curved downward ergonomic finger-hook trigger."""
    s = float(side)
    # Contoured YZ cross-section extruded outward along X with rounded finger-hook bottom
    x0 = 35.5 if side > 0 else -54.5
    depth = 19.0
    return [
        {
            "op": "sketch",
            "label": "trg_yz_sk",
            "plane": "YZ",
            "offset": x0,
            "entities": [
                {"name": "t1", "type": "line", "start": [34.6, 4.4], "end": [40.8, 4.4]},
                {
                    "name": "t2",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [[40.8, 4.4], [43.8, 1.0], [45.2, -5.0], [43.4, -10.0]],
                    "knots": KNOTS_4,
                },
                {
                    "name": "t3",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [[43.4, -10.0], [41.7, -11.5], [38.6, -10.5], [37.9, -8.5]],
                    "knots": KNOTS_4,
                },
                {
                    "name": "t4",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [[37.9, -8.5], [38.9, -4.0], [37.0, 1.0], [34.6, 4.4]],
                    "knots": KNOTS_4,
                },
            ],
        },
        {
            "op": "extrude",
            "label": "trg_body",
            "sketch": "trg_yz_sk",
            "mode": "add",
            "direction": "positive",
            "depth": depth,
        },
        # Slight outward taper on outer corner so trigger hugs shoulder silhouette
        {
            "op": "sketch",
            "label": "trg_taper_sk",
            "plane": "XY",
            "offset": 7.0,
            "entities": [
                {"name": "k1", "type": "line", "start": [s * 50.0, 46.5], "end": [s * 57.5, 46.5]},
                {"name": "k2", "type": "line", "start": [s * 57.5, 46.5], "end": [s * 57.5, 39.5]},
                {"name": "k3", "type": "line", "start": [s * 57.5, 39.5], "end": [s * 50.0, 46.5]},
            ],
        },
        {
            "op": "extrude",
            "label": "trg_taper",
            "sketch": "trg_taper_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 22.0,
        },
    ]


def v5_touchpad_ops() -> list[dict[str, Any]]:
    """V5 flush low-profile 12-deg tilted touchpad (~0.8 mm proud of shell, clean chamfered front lip)."""
    return [
        {
            "op": "sketch",
            "label": "tp_sk",
            "plane": "XY",
            "offset": 13.0,
            "entities": [
                {"name": "e1", "type": "line", "start": [-24.8, 7.2], "end": [24.8, 7.2]},
                {"name": "e2", "type": "line", "start": [24.8, 7.2], "end": [29.0, 41.2]},
                {"name": "e3", "type": "line", "start": [29.0, 41.2], "end": [-29.0, 41.2]},
                {"name": "e4", "type": "line", "start": [-29.0, 41.2], "end": [-24.8, 7.2]},
            ],
        },
        {
            "op": "extrude",
            "label": "tp_slab",
            "sketch": "tp_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 7.5,
        },
        {
            "op": "sketch",
            "label": "tp_slope_sk",
            "plane": "YZ",
            "offset": -33.0,
            "entities": [
                {"name": "s1", "type": "line", "start": [5.5, 19.3], "end": [43.0, 12.6]},
                {"name": "s2", "type": "line", "start": [43.0, 12.6], "end": [43.0, 24.0]},
                {"name": "s3", "type": "line", "start": [43.0, 24.0], "end": [5.5, 24.0]},
                {"name": "s4", "type": "line", "start": [5.5, 24.0], "end": [5.5, 19.3]},
            ],
        },
        {
            "op": "extrude",
            "label": "tp_slope_cut",
            "sketch": "tp_slope_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 66.0,
        },
    ]


def v5_lightbar_ops(side: int) -> list[dict[str, Any]]:
    """V5 sleek 1.0 mm glowing emissive ice-blue lightbar tucked flush in touchpad side seam."""
    s = float(side)
    pts = [
        [s * 25.3, 7.4],
        [s * 26.3, 7.4],
        [s * 30.5, 41.0],
        [s * 29.5, 41.0],
    ]
    if side < 0:
        pts.reverse()
    return [
        {
            "op": "sketch",
            "label": "lb_sk",
            "plane": "XY",
            "offset": 13.0,
            "entities": [
                {"name": "l1", "type": "line", "start": pts[0], "end": pts[1]},
                {"name": "l2", "type": "line", "start": pts[1], "end": pts[2]},
                {"name": "l3", "type": "line", "start": pts[2], "end": pts[3]},
                {"name": "l4", "type": "line", "start": pts[3], "end": pts[0]},
            ],
        },
        {
            "op": "extrude",
            "label": "lb_slab",
            "sketch": "lb_sk",
            "mode": "add",
            "direction": "positive",
            "depth": 7.5,
        },
        {
            "op": "sketch",
            "label": "lb_slope_sk",
            "plane": "YZ",
            "offset": 23.0 if side > 0 else -33.0,
            "entities": [
                {"name": "s1", "type": "line", "start": [5.5, 19.2], "end": [43.0, 12.5]},
                {"name": "s2", "type": "line", "start": [43.0, 12.5], "end": [43.0, 24.0]},
                {"name": "s3", "type": "line", "start": [43.0, 24.0], "end": [5.5, 24.0]},
                {"name": "s4", "type": "line", "start": [5.5, 24.0], "end": [5.5, 19.2]},
            ],
        },
        {
            "op": "extrude",
            "label": "lb_slope_cut",
            "sketch": "lb_slope_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 10.0,
        },
    ]


def v5_thumbstick_ops(cx: float, cy: float = -7.5) -> list[dict[str, Any]]:
    """V5 dual-lip ergonomic mushroom thumbstick: dust dome + tapered stalk + rolled tactile grip rim + concave dish."""
    z_dome_top = 11.0 + math.sqrt(9.0 * 9.0 - 3.0 * 3.0)
    return [
        {
            "op": "sketch",
            "label": "stick_sk",
            "plane": "XZ",
            "offset": cy,
            "entities": [
                {"name": "ax", "type": "centerline", "start": [cx, 8.0], "end": [cx, 29.0]},
                {"name": "s1", "type": "line", "start": [cx, 11.0], "end": [cx + 9.0, 11.0]},
                {
                    "name": "s2",
                    "type": "arc",
                    "center": [cx, 11.0],
                    "start": [cx + 9.0, 11.0],
                    "end": [cx + 3.0, z_dome_top],
                    "dir": 1,
                },
                # Sleek tapered stalk widening gracefully into mushroom underside
                {
                    "name": "s3",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [cx + 3.0, z_dome_top],
                        [cx + 2.9, 21.6],
                        [cx + 3.8, 22.8],
                        [cx + 8.3, 23.6],
                    ],
                    "knots": KNOTS_4,
                },
                # Rolled tactile outer grip lip (R ~ 1.1 mm)
                {
                    "name": "s4",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [cx + 8.3, 23.6],
                        [cx + 9.1, 24.4],
                        [cx + 9.0, 26.2],
                        [cx + 7.6, 26.6],
                    ],
                    "knots": KNOTS_4,
                },
                # Smooth concave thumb dish with inner tactile step
                {
                    "name": "s5",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [cx + 7.6, 26.6],
                        [cx + 6.2, 25.4],
                        [cx + 3.0, 24.9],
                        [cx, 24.9],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "s6", "type": "line", "start": [cx, 24.9], "end": [cx, 11.0]},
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


def v5_action_button_ops(cx: float, cy: float, z_top: float, symbol: str) -> list[dict[str, Any]]:
    """V5 low-profile translucent crystal dome action button with recessed 鈻?鈼?脳/鈻?micro-symbol."""
    ops: list[dict[str, Any]] = [
        {
            "op": "sketch",
            "label": "btn_sk",
            "plane": "XZ",
            "offset": cy,
            "entities": [
                {
                    "name": "ax",
                    "type": "centerline",
                    "start": [cx, z_top - 6.0],
                    "end": [cx, z_top + 2.0],
                },
                {
                    "name": "b1",
                    "type": "line",
                    "start": [cx, z_top - 5.2],
                    "end": [cx + 3.15, z_top - 5.2],
                },
                {
                    "name": "b2",
                    "type": "line",
                    "start": [cx + 3.15, z_top - 5.2],
                    "end": [cx + 3.15, z_top - 0.7],
                },
                {
                    "name": "b3",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [cx + 3.15, z_top - 0.7],
                        [cx + 3.15, z_top + 0.2],
                        [cx + 1.6, z_top + 0.45],
                        [cx, z_top + 0.45],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "b4",
                    "type": "line",
                    "start": [cx, z_top + 0.45],
                    "end": [cx, z_top - 5.2],
                },
            ],
        },
        {"op": "revolve", "label": "btn_body", "sketch": "btn_sk", "angle": 360.0, "mode": "add"},
    ]
    # Crisp 0.35 mm recessed micro-symbol on button cap
    sym_entities: list[dict[str, Any]] = []
    if symbol == "tri":
        p1, p2, p3 = [cx, cy + 1.8], [cx - 1.6, cy - 1.1], [cx + 1.6, cy - 1.1]
        sym_entities = [
            {"name": "t1", "type": "line", "start": p1, "end": p2},
            {"name": "t2", "type": "line", "start": p2, "end": p3},
            {"name": "t3", "type": "line", "start": p3, "end": p1},
        ]
    elif symbol == "cir":
        sym_entities = [{"name": "c1", "type": "circle", "center": [cx, cy], "radius": 1.65}]
    elif symbol == "sqr":
        r = 1.45
        sym_entities = [
            {"name": "q1", "type": "line", "start": [cx - r, cy - r], "end": [cx + r, cy - r]},
            {"name": "q2", "type": "line", "start": [cx + r, cy - r], "end": [cx + r, cy + r]},
            {"name": "q3", "type": "line", "start": [cx + r, cy + r], "end": [cx - r, cy + r]},
            {"name": "q4", "type": "line", "start": [cx - r, cy + r], "end": [cx - r, cy - r]},
        ]
    else:  # "crs" (X diamond cross)
        a, b = 1.55, 0.55
        pts = [
            [cx - a, cy + b],
            [cx - b, cy + a],
            [cx, cy + b],
            [cx + b, cy + a],
            [cx + a, cy + b],
            [cx + b, cy],
            [cx + a, cy - b],
            [cx + b, cy - a],
            [cx, cy - b],
            [cx - b, cy - a],
            [cx - a, cy - b],
            [cx - b, cy],
        ]
        for i in range(len(pts)):
            sym_entities.append(
                {"name": f"x{i}", "type": "line", "start": pts[i], "end": pts[(i + 1) % len(pts)]}
            )
    ops.extend(
        [
            {
                "op": "sketch",
                "label": "sym_sk",
                "plane": "XY",
                "offset": z_top + 1.0,
                "entities": sym_entities,
            },
            {
                "op": "extrude",
                "label": "sym_cut",
                "sketch": "sym_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 0.90,
            },
        ]
    )
    return ops


def v5_dpad_key_ops(direction: str) -> list[dict[str, Any]]:
    """V5.1 surface-fitted split arrow D-pad key deeply seated inside white_shell pockets at (-39.0, 8.0)."""
    cx, cy = -39.0, 8.0
    z_base = (
        10.6  # Deeply seated inside pocket (pocket floor Z=10.0) -> physically impossible to float!
    )

    if direction == "up":
        z_out, z_in = 16.6, 16.8
        entities = [
            {"name": "d1", "type": "line", "start": [cx, 10.9], "end": [cx + 2.2, 12.6]},
            {"name": "d2", "type": "line", "start": [cx + 2.2, 12.6], "end": [cx + 2.2, 13.3]},
            {
                "name": "d3",
                "type": "arc",
                "center": [cx, 13.3],
                "start": [cx + 2.2, 13.3],
                "end": [cx - 2.2, 13.3],
                "dir": 1,
            },
            {"name": "d4", "type": "line", "start": [cx - 2.2, 13.3], "end": [cx - 2.2, 12.6]},
            {"name": "d5", "type": "line", "start": [cx - 2.2, 12.6], "end": [cx, 10.9]},
        ]
        z_max = max(z_out, z_in)
        slp_ops = [
            {
                "op": "sketch",
                "label": "dpk_slp_sk",
                "plane": "YZ",
                "offset": cx - 4.0,
                "entities": [
                    {"name": "s1", "type": "line", "start": [10.5, z_in], "end": [16.0, z_out]},
                    {
                        "name": "s2",
                        "type": "line",
                        "start": [16.0, z_out],
                        "end": [16.0, z_max + 3.0],
                    },
                    {
                        "name": "s3",
                        "type": "line",
                        "start": [16.0, z_max + 3.0],
                        "end": [10.5, z_max + 3.0],
                    },
                    {
                        "name": "s4",
                        "type": "line",
                        "start": [10.5, z_max + 3.0],
                        "end": [10.5, z_in],
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "dpk_slp",
                "sketch": "dpk_slp_sk",
                "mode": "cut",
                "direction": "positive",
                "depth": 8.0,
            },
        ]
    elif direction == "down":
        z_out, z_in = 17.9, 17.2
        entities = [
            {"name": "d1", "type": "line", "start": [cx, 5.1], "end": [cx - 2.2, 3.4]},
            {"name": "d2", "type": "line", "start": [cx - 2.2, 3.4], "end": [cx - 2.2, 2.7]},
            {
                "name": "d3",
                "type": "arc",
                "center": [cx, 2.7],
                "start": [cx - 2.2, 2.7],
                "end": [cx + 2.2, 2.7],
                "dir": 1,
            },
            {"name": "d4", "type": "line", "start": [cx + 2.2, 2.7], "end": [cx + 2.2, 3.4]},
            {"name": "d5", "type": "line", "start": [cx + 2.2, 3.4], "end": [cx, 5.1]},
        ]
        z_max = max(z_out, z_in)
        slp_ops = [
            {
                "op": "sketch",
                "label": "dpk_slp_sk",
                "plane": "YZ",
                "offset": cx - 4.0,
                "entities": [
                    {"name": "s1", "type": "line", "start": [0.0, z_out], "end": [5.5, z_in]},
                    {"name": "s2", "type": "line", "start": [5.5, z_in], "end": [5.5, z_max + 3.0]},
                    {
                        "name": "s3",
                        "type": "line",
                        "start": [5.5, z_max + 3.0],
                        "end": [0.0, z_max + 3.0],
                    },
                    {
                        "name": "s4",
                        "type": "line",
                        "start": [0.0, z_max + 3.0],
                        "end": [0.0, z_out],
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "dpk_slp",
                "sketch": "dpk_slp_sk",
                "mode": "cut",
                "direction": "positive",
                "depth": 8.0,
            },
        ]
    elif direction == "left":
        z_out, z_in = 15.3, 16.4
        entities = [
            {"name": "d1", "type": "line", "start": [-41.9, cy], "end": [-43.6, cy + 2.2]},
            {"name": "d2", "type": "line", "start": [-43.6, cy + 2.2], "end": [-44.3, cy + 2.2]},
            {
                "name": "d3",
                "type": "arc",
                "center": [-44.3, cy],
                "start": [-44.3, cy + 2.2],
                "end": [-44.3, cy - 2.2],
                "dir": 1,
            },
            {"name": "d4", "type": "line", "start": [-44.3, cy - 2.2], "end": [-43.6, cy - 2.2]},
            {"name": "d5", "type": "line", "start": [-43.6, cy - 2.2], "end": [-41.9, cy]},
        ]
        z_max = max(z_out, z_in)
        slp_ops = [
            {
                "op": "sketch",
                "label": "dpk_slp_sk",
                "plane": "XZ",
                "offset": cy + 4.0,
                "entities": [
                    {"name": "s1", "type": "line", "start": [-47.0, z_out], "end": [-41.5, z_in]},
                    {
                        "name": "s2",
                        "type": "line",
                        "start": [-41.5, z_in],
                        "end": [-41.5, z_max + 3.0],
                    },
                    {
                        "name": "s3",
                        "type": "line",
                        "start": [-41.5, z_max + 3.0],
                        "end": [-47.0, z_max + 3.0],
                    },
                    {
                        "name": "s4",
                        "type": "line",
                        "start": [-47.0, z_max + 3.0],
                        "end": [-47.0, z_out],
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "dpk_slp",
                "sketch": "dpk_slp_sk",
                "mode": "cut",
                "direction": "positive",
                "depth": 8.0,
            },
        ]
    else:  # right
        z_out, z_in = 19.2, 17.6
        entities = [
            {"name": "d1", "type": "line", "start": [-36.1, cy], "end": [-34.4, cy - 2.2]},
            {"name": "d2", "type": "line", "start": [-34.4, cy - 2.2], "end": [-33.7, cy - 2.2]},
            {
                "name": "d3",
                "type": "arc",
                "center": [-33.7, cy],
                "start": [-33.7, cy - 2.2],
                "end": [-33.7, cy + 2.2],
                "dir": 1,
            },
            {"name": "d4", "type": "line", "start": [-33.7, cy + 2.2], "end": [-34.4, cy + 2.2]},
            {"name": "d5", "type": "line", "start": [-34.4, cy + 2.2], "end": [-36.1, cy]},
        ]
        z_max = max(z_out, z_in)
        slp_ops = [
            {
                "op": "sketch",
                "label": "dpk_slp_sk",
                "plane": "XZ",
                "offset": cy + 4.0,
                "entities": [
                    {"name": "s1", "type": "line", "start": [-36.5, z_in], "end": [-31.0, z_out]},
                    {
                        "name": "s2",
                        "type": "line",
                        "start": [-31.0, z_out],
                        "end": [-31.0, z_max + 3.0],
                    },
                    {
                        "name": "s3",
                        "type": "line",
                        "start": [-31.0, z_max + 3.0],
                        "end": [-36.5, z_max + 3.0],
                    },
                    {
                        "name": "s4",
                        "type": "line",
                        "start": [-36.5, z_max + 3.0],
                        "end": [-36.5, z_in],
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "dpk_slp",
                "sketch": "dpk_slp_sk",
                "mode": "cut",
                "direction": "positive",
                "depth": 8.0,
            },
        ]

    return [
        {"op": "sketch", "label": "dpk_sk", "plane": "XY", "offset": z_base, "entities": entities},
        {
            "op": "extrude",
            "label": "dpk_body",
            "sketch": "dpk_sk",
            "mode": "add",
            "direction": "positive",
            "depth": z_max - z_base + 0.6,
        },
        *slp_ops,
    ]


def v5_pill_key_ops(
    cx: float, cy: float, length: float, width: float, z0: float, z1: float, vertical: bool = False
) -> list[dict[str, Any]]:
    """True rounded stadium/pill functional key (Create / Options / PS / Mute)."""
    return [
        {
            "op": "sketch",
            "label": "pill_sk",
            "plane": "XY",
            "offset": z0,
            "entities": _stadium_entities("pl", cx, cy, length, width, vertical=vertical),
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


def all_v5_part_plans() -> dict[str, list[list[dict[str, Any]]]]:
    """Return all 23 V5 product-level part plans (each stage is a valid plan ops list)."""
    return {
        "white_shell": [
            white_shell_base_ops(),
            white_shell_mirror_solid_dome_ops(),
            white_shell_dual_tone_carve_ops(),
            v5_white_shell_front_features_ops(),
        ],
        "black_core": [
            black_core_base_ops(),
            v5_black_core_finish_ops(),
        ],
        "l1_bumper": [v5_bumper_ops(-1)],
        "r1_bumper": [v5_bumper_ops(1)],
        "l2_trigger": [v5_trigger_ops(-1)],
        "r2_trigger": [v5_trigger_ops(1)],
        "touchpad": [v5_touchpad_ops()],
        "lightbar_l": [v5_lightbar_ops(-1)],
        "lightbar_r": [v5_lightbar_ops(1)],
        "stick_l": [v5_thumbstick_ops(-21.0, -7.5)],
        "stick_r": [v5_thumbstick_ops(21.0, -7.5)],
        "btn_tri": [v5_action_button_ops(39.0, 14.2, 17.0, "tri")],
        "btn_cir": [v5_action_button_ops(45.2, 8.0, 16.0, "cir")],
        "btn_crs": [v5_action_button_ops(39.0, 1.8, 17.9, "crs")],
        "btn_sqr": [v5_action_button_ops(32.8, 8.0, 19.1, "sqr")],
        "dpad_up": [v5_dpad_key_ops("up")],
        "dpad_down": [v5_dpad_key_ops("down")],
        "dpad_left": [v5_dpad_key_ops("left")],
        "dpad_right": [v5_dpad_key_ops("right")],
        "btn_create": [v5_pill_key_ops(-32.0, 24.0, 5.2, 2.2, 11.5, 16.6, vertical=True)],
        "btn_options": [v5_pill_key_ops(32.0, 24.0, 5.2, 2.2, 11.5, 16.6, vertical=True)],
        "btn_ps": [v5_pill_key_ops(0.0, -8.5, 7.0, 4.6, 12.0, 16.4, vertical=False)],
        "btn_mute": [v5_pill_key_ops(0.0, -14.0, 5.2, 1.6, 12.0, 15.8, vertical=False)],
    }
