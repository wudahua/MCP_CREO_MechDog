"""FEAT-300: PS5 DualSense V7 'True-Silhouette Dual-Tone' 23-part generator.

Preserves V6 (``v6_parts.py``), V6.1 (``v61_parts.py``), and V6.2 (``v62_parts.py``) untouched.

Key visual & MCP capability upgrades over V6.2:
1. **Smooth grip tip convergence**: Adds an intermediate ``p2c`` ring between ``p2b`` and ``p3``
   and slightly fuller ``p2b`` proportions to eliminate the slight tail facet in the right view.
2. **Iconic curved U/V dual-tone parting line (consumes ``parting_helpers``)**: Replaces V6's
   straight vertical ``|X|=27`` chin cut with a symmetric curved parting contour wrapping smoothly
   outside both joystick bores (``|X|=26.8`` at touchpad -> ``|X|=32.8`` around joysticks ->
   ``|X|=20.0`` rounded bottom chin), keeping both joysticks inside the gleaming piano-black
   center zone while exposing a crisp curved shadow gap.
3. **Pre-carve shoulder ``R=8.0`` + symmetric multi-edge ``variable_radii`` root blend (V7-M1)**:
   Applies ``R=8.0`` tangent-chain shoulder blend before carving, then attempts symmetric
   multi-edge ``variable_radii`` (``9.5 -> 7.0 mm``) on the inner grip root seam (falling back
   cleanly in the live runner only if Creo rejects the specific tangent-chain topology).
4. **Envelope-flush shoulder bumpers (L1/R1) & flared-lip triggers (L2/R2)**: Lowers L1/R1 upper
   knife surfaces by ~2.0 mm to sit flush with the white wing shoulder curve; sweeps L2/R2 back
   knife surfaces with an ergonomic lower flared finger lip.
5. **Flush touchpad & recessed ice-blue lightbars**: Lowers both by ~1.6 mm and trims rear extent
   so lightbars sit neatly inside the shoulder silhouette instead of protruding in the right view.
6. **Conformal dished split D-pad + high-contrast bi-color PS button + 48-gon ``○`` icon**:
   Carves a shared inward thumb dish across all 4 D-pad arrows via ``conformal_dish_cut_ops``,
   adds a shallow engraved emblem on ``btn_ps`` finished with C2 ``surface_selector`` metallic
   silver contrast over ``piano_black``, and reuses ``high_density_circle_ring_entities(segments=48)``.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from creo_mechdog.parting_helpers import (
    conformal_dish_cut_ops,
    curved_parting_loop_entities,
    high_density_circle_ring_entities,
    symmetric_arc_parting_points,
)
from creo_mechdog.section_rebuild import (
    ObliqueFrame,
    align_oblique_sections_3d,
    make_oblique_frame,
    split_section_for_panel_loft,
)
from examples.ps5_dualsense import v6_parts
from examples.ps5_dualsense.v4_parts import KNOTS_4
from examples.ps5_dualsense.v5_parts import v5_pill_key_ops
from examples.ps5_dualsense.v6_parts import (
    V6_FRONT_KEY_CENTERS,
    v6_black_core_finish_ops,
    v6_front_key_surface_queries,
    v6_white_shell_carve_ops,
    v6_white_shell_normal_pockets_ops,
)
from examples.ps5_dualsense.v61_parts import (
    all_v61_part_plans,
    assembly_ops,
    icon_finish,
    rounded,
    v61_focused_views,
)

V7_CIRCLE_SEGMENTS = 48
V7_CIRCLE_OUTER_R_MM = 1.65 * 1.17
V7_CIRCLE_INNER_R_MM = 1.65 * 0.76

# Iconic DualSense right-half curved parting contour (X > 0, top Y=+10.0 to bottom Y=-24.5):
#   - Clears touchpad/lightbar lower edge at (26.8, +10.0) and btn_sqr pocket (left edge X=29.35).
#   - Sweeps smoothly outside joystick bore (center (21, -7.5), r=9.7 -> right edge X=30.7) at X=32.8.
#   - Rounds gracefully back inward to the black lower chin.
V7_PARTING_RIGHT_HALF: list[list[float]] = [
    [26.8, 10.0],
    [27.4, 5.2],
    [29.4, 0.2],
    [32.2, -4.0],
    [32.9, -7.5],
    [32.2, -11.5],
    [30.0, -16.2],
    [25.6, -20.8],
    [18.2, -24.6],
    [9.4, -26.8],
]


def v7_parting_contour_pts() -> list[list[float]]:
    """Return the closed symmetric CCW curved U/V dual-tone parting contour."""
    return symmetric_arc_parting_points(
        V7_PARTING_RIGHT_HALF,
        close_y_top=12.0,
        close_y_bot=-28.0,
    )


def build_v7_oblique_grip_stations(
    *,
    inset_mm: float = 0.0,
    sample_count: int = 20,
) -> tuple[
    list[tuple[str, ObliqueFrame, list[list[float]], list[list[float]]]],
    list[float],
    list[float],
    dict[str, Any],
]:
    """V7 grip stations adding a smooth ``p2c`` transition ring for a rounder tail cap."""
    ref = v6_parts.load_reference_geometry()
    grip = ref["grip"]
    secs = grip["sections"]

    raw_specs: list[tuple[str, list[float], list[float], list[float], float, float]] = [
        (
            "root",
            [45.5, 18.0, 3.5],
            secs[0]["normal"],
            secs[0]["major_axis_dir"],
            17.5 - inset_mm,
            14.2 - inset_mm,
        ),
        (
            "p0",
            secs[0]["origin_mm"],
            secs[0]["normal"],
            secs[0]["major_axis_dir"],
            secs[0]["semi_major_mm"] - inset_mm,
            secs[0]["semi_minor_mm"] - inset_mm,
        ),
        (
            "p1",
            secs[1]["origin_mm"],
            secs[1]["normal"],
            secs[1]["major_axis_dir"],
            secs[1]["semi_major_mm"] - inset_mm,
            secs[1]["semi_minor_mm"] - inset_mm,
        ),
        (
            "p2",
            secs[2]["origin_mm"],
            secs[2]["normal"],
            secs[2]["major_axis_dir"],
            secs[2]["semi_major_mm"] - inset_mm,
            secs[2]["semi_minor_mm"] - inset_mm,
        ),
        (
            "p2b",
            [69.4 - 0.3 * inset_mm, -55.4 + 0.55 * inset_mm, -35.2 + 0.45 * inset_mm],
            [0.04, -0.78, -0.62],
            [1.0, 0.0, 0.0],
            max(4.0, 8.6 - inset_mm),
            max(3.5, 7.4 - inset_mm),
        ),
        (
            "p2c",
            [68.7 - 0.35 * inset_mm, -57.1 + 0.75 * inset_mm, -36.9 + 0.68 * inset_mm],
            [0.02, -0.72, -0.69],
            [1.0, 0.0, 0.0],
            max(2.6, 4.8 - 0.7 * inset_mm),
            max(2.2, 4.1 - 0.65 * inset_mm),
        ),
    ]

    frames = [make_oblique_frame(org, nrm, u_hint=uh) for _, org, nrm, uh, _, _ in raw_specs]
    raw_contours = [v6_parts._ellipse_2d(a, b, 40) for _, _, _, _, a, b in raw_specs]
    aligned, report = align_oblique_sections_3d(frames, raw_contours, count=sample_count)

    stations: list[tuple[str, ObliqueFrame, list[list[float]], list[list[float]]]] = []
    for (tag, _, _, _, _, _), frame, sec in zip(raw_specs, frames, aligned, strict=True):
        top, bot = split_section_for_panel_loft(sec)
        stations.append((tag, frame, top, bot))

    root_tip = [41.0, 24.5, 6.0]
    p3_ref = grip["tip"]["origin_mm"]
    grip_tip = [
        round(p3_ref[0] - 0.4 * inset_mm, 3),
        round(p3_ref[1] + 0.9 * inset_mm, 3),
        round(p3_ref[2] + 0.8 * inset_mm, 3),
    ]
    return stations, root_tip, grip_tip, report


def _with_v7_grip_stations(fn):
    """Temporarily substitute V7 grip stations when invoking V6 loft builders."""
    orig = v6_parts.build_oblique_grip_stations
    v6_parts.build_oblique_grip_stations = build_v7_oblique_grip_stations
    try:
        return fn()
    finally:
        v6_parts.build_oblique_grip_stations = orig


def _replace_last_cap_ring(ops: list[dict[str, Any]], old_tag: str, new_tag: str) -> None:
    """Update tail cap loft section references from ``p2b`` to ``p2c``."""
    for op in ops:
        if op.get("op") == "surface_loft" and str(op.get("label", "")).endswith(
            ("_gtp_top", "_gtp_bot")
        ):
            for sec in op.get("sections", []):
                if sec.get("label", "").endswith(old_tag):
                    sec["label"] = sec["label"][: -len(old_tag)] + new_tag


def v7_white_shell_quilt_ops() -> list[dict[str, Any]]:
    ops = _with_v7_grip_stations(v6_parts.v6_white_shell_quilt_ops)
    _replace_last_cap_ring(ops, "_p2b", "_p2c")
    return ops


def v7_black_core_quilt_ops() -> list[dict[str, Any]]:
    ops = _with_v7_grip_stations(v6_parts.v6_black_core_quilt_ops)
    _replace_last_cap_ring(ops, "_p2b", "_p2c")
    return ops


def v7_shoulder_round() -> dict[str, Any]:
    """Pre-carve R=8.0 mm tangent-chain blend on the shoulder return seam."""
    return rounded(
        "shoulder_blend",
        8.0,
        length_range_mm=[26.2, 27.4],
        propagate_tangent_chain=True,
    )


def v7_grip_variable_round() -> dict[str, Any]:
    """V7-M1 multi-edge symmetric variable-radius blend (9.5 -> 7.0 mm) on inner grip root."""
    return {
        "op": "round",
        "label": "grip_var_blend",
        "propagate": "chain",
        "variable_radii": [
            {"ratio": 0.0, "radius": 9.5},
            {"ratio": 0.5, "radius": 8.2},
            {"ratio": 1.0, "radius": 7.0},
        ],
        "references": [
            {
                "edge": {
                    "kind": "edge_filter",
                    "length_range_mm": [35.5, 37.5],
                    "z_range_mm": [-5.0, 18.0],
                    "expected_count": 2,
                }
            }
        ],
    }


def v7_grip_constant_round() -> dict[str, Any]:
    """Stable R=8.0 mm native tangent-chain fallback if variable_radii hits kernel conflict."""
    return {
        "op": "round",
        "label": "grip_blend",
        "size": 8.0,
        "propagate": "chain",
        "references": [
            {
                "edge": {
                    "kind": "edge_filter",
                    "length_range_mm": [35.5, 37.5],
                    "z_range_mm": [-5.0, 18.0],
                    "expected_count": 2,
                }
            }
        ],
    }


def v7_white_shell_carve_ops() -> list[dict[str, Any]]:
    """V7 white shell carve: curved U/V parting line + lowered flush touchpad bay."""
    ops = deepcopy(v6_white_shell_carve_ops())
    # 1. Lower touchpad bay origin Z slightly (22.0 -> 20.8) & tighten rear extent (v_max 24.5 -> 20.0)
    ang = math.radians(12.0)
    tp_pts = [[-26.9, -17.4], [26.9, -17.4], [32.3, 21.8], [-32.3, 21.8]]
    ops[0]["plane"] = {
        "origin": [0.0, 26.0, 20.8],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
    }
    ops[0]["entities"] = [
        {"name": f"tpt_{i}", "type": "line", "start": tp_pts[i], "end": tp_pts[(i + 1) % 4]}
        for i in range(4)
    ]
    # 2. Replace straight rectangle uchin_sk with curved U/V parting contour wrapping joysticks
    ops[2]["entities"] = curved_parting_loop_entities(
        "uvc", v7_parting_contour_pts(), offset_mm=0.0
    )
    # 3. Lower shoulder bay floor slightly so flush L1/R1 triggers seat seamlessly
    for ent in ops[4]["entities"]:
        if ent["start"][1] > 40.0:
            ent["start"][1] = 47.0
        if ent["end"][1] > 40.0:
            ent["end"][1] = 47.0
    # 4. Drop redundant joystick cavity/bore cuts: V7's curved U/V parting line wraps
    # outside both joystick bores (|X|=32.9 > 30.7), so both sticks seat cleanly in black_core.
    return ops[:8]


def v7_black_core_uv_relief_ops() -> list[dict[str, Any]]:
    """Crescent XY relief cutting black_core 0.75 mm inside V7's curved U/V parting line.

    Eliminates all overlap against white_shell's curved cheek walls, btn_sqr, and dpad_right
    while keeping a 1.3 mm solid black ring around both joystick bores and a crisp shadow gap.
    """
    from creo_mechdog.parting_helpers import _offset_closed_polyline_xy

    outer = v7_parting_contour_pts()
    inner = _offset_closed_polyline_xy([(p[0], p[1]) for p in outer], -0.75)
    # Build left and right crescent polygons between inner shrunk curve and |X| = 36.0.
    # inner is CCW: [0]=top_mid, [1..10]=left wing down, [11]=bot_mid, [12..21]=right wing up.
    mid = len(inner) // 2
    left_arc = inner[1:mid]  # top -> bottom on X < 0
    right_arc = list(reversed(inner[mid + 1 :]))  # top -> bottom on X > 0
    crescent_l = (
        [[-36.5, left_arc[0][1] + 0.5]]
        + [[p[0], p[1]] for p in left_arc]
        + [[-36.5, left_arc[-1][1] - 0.5]]
    )
    crescent_r = (
        [[36.5, right_arc[0][1] + 0.5]]
        + [[p[0], p[1]] for p in right_arc]
        + [[36.5, right_arc[-1][1] - 0.5]]
    )
    entities: list[dict[str, Any]] = []
    for tag, pts in (("cvl", crescent_l), ("cvr", list(reversed(crescent_r)))):
        for i in range(len(pts)):
            entities.append(
                {
                    "name": f"{tag}_{i}",
                    "type": "line",
                    "start": [round(pts[i][0], 4), round(pts[i][1], 4)],
                    "end": [
                        round(pts[(i + 1) % len(pts)][0], 4),
                        round(pts[(i + 1) % len(pts)][1], 4),
                    ],
                }
            )
    return [
        {
            "op": "sketch",
            "label": "c_uv_rel_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": entities,
        },
        {
            "op": "extrude",
            "label": "c_uv_rel",
            "sketch": "c_uv_rel_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 44.0,
        },
        # Clear buried upper-rear shoulder walls (|X| in [26.0, 33.5], Y in [9.2, 46.0])
        # so black_core clears white_shell's curved upper wing with zero overlap.
        {
            "op": "sketch",
            "label": "c_uv_top_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": [
                {"name": "utl0", "type": "line", "start": [-33.5, 9.2], "end": [-26.0, 9.2]},
                {"name": "utl1", "type": "line", "start": [-26.0, 9.2], "end": [-26.0, 46.0]},
                {"name": "utl2", "type": "line", "start": [-26.0, 46.0], "end": [-33.5, 46.0]},
                {"name": "utl3", "type": "line", "start": [-33.5, 46.0], "end": [-33.5, 9.2]},
                {"name": "utr0", "type": "line", "start": [26.0, 9.2], "end": [33.5, 9.2]},
                {"name": "utr1", "type": "line", "start": [33.5, 9.2], "end": [33.5, 46.0]},
                {"name": "utr2", "type": "line", "start": [33.5, 46.0], "end": [26.0, 46.0]},
                {"name": "utr3", "type": "line", "start": [26.0, 46.0], "end": [26.0, 9.2]},
            ],
        },
        {
            "op": "extrude",
            "label": "c_uv_top_rel",
            "sketch": "c_uv_top_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 38.0,
        },
    ]


def v7_black_core_finish_ops() -> list[dict[str, Any]]:
    """V7 black core finish: widened wing relief + curved U/V crescent shadow-gap relief."""
    ops = deepcopy(v6_black_core_finish_ops())
    # Keep wing relief starting outside X=32.4 so black core cradles both joysticks,
    # then trim exact curved crescent pockets outside the U/V parting line (-0.75 mm).
    wing_rel_r = [
        [32.4, -2.5],
        [46.0, -9.6],
        [68.0, -30.6],
        [88.0, -34.6],
        [88.0, 24.0],
        [32.4, 24.0],
    ]
    wing_rel_l = [[-x, z] for x, z in reversed(wing_rel_r)]
    wing_entities: list[dict[str, Any]] = []
    for tag, pts in (("wrr", wing_rel_r), ("wrl", wing_rel_l)):
        for i in range(len(pts)):
            wing_entities.append(
                {
                    "name": f"{tag}_{i}",
                    "type": "line",
                    "start": pts[i],
                    "end": pts[(i + 1) % len(pts)],
                }
            )
    ops[0]["entities"] = wing_entities
    # Lower touchpad floor relief to match lowered V7 touchpad
    ops[2]["plane"] = "XY"
    ops[2]["offset"] = 20.5
    ops.extend(v7_black_core_uv_relief_ops())
    return ops


def v7_curved_bumper_ops(side: int) -> list[dict[str, Any]]:
    """Flush L1 (side=-1) / R1 (side=+1) bumper lowered ~2.0 mm to hug white shoulder arc."""
    x_in = 33.2 * side
    x_out = 52.0 * side
    x_lo, x_hi = min(x_in, x_out), max(x_in, x_out)
    width = x_hi - x_lo
    return [
        {
            "op": "sketch",
            "label": "b_knife_sk",
            "plane": "YZ",
            "offset": x_lo - 2.0,
            "entities": [
                {
                    "name": "bk_arc",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [28.5, 13.0],
                        [35.2, 13.2],
                        [41.8, 10.6],
                        [46.0, 4.6],
                    ],
                    "knots": KNOTS_4,
                }
            ],
        },
        {
            "op": "extrude",
            "label": "b_knife",
            "sketch": "b_knife_sk",
            "mode": "surface",
            "direction": "positive",
            "depth": width + 4.0,
            "as_quilt": "b_knife_q",
        },
        {
            "op": "sketch",
            "label": "b_blank_sk",
            "plane": "YZ",
            "offset": x_lo,
            "entities": [
                {"name": "bb1", "type": "line", "start": [29.9, 3.6], "end": [44.2, 3.6]},
                {"name": "bb2", "type": "line", "start": [44.2, 3.6], "end": [44.2, 16.0]},
                {"name": "bb3", "type": "line", "start": [44.2, 16.0], "end": [29.9, 16.0]},
                {"name": "bb4", "type": "line", "start": [29.9, 16.0], "end": [29.9, 3.6]},
            ],
        },
        {
            "op": "extrude",
            "label": "b_blank",
            "sketch": "b_blank_sk",
            "mode": "add",
            "direction": "positive",
            "depth": width,
        },
        {
            "op": "solidify",
            "label": "b_surf_cut",
            "reference": {"kind": "quilt_alias", "alias": "b_knife_q"},
            "mode": "cut",
            "side": "positive",
        },
        rounded("shoulder_roll", 1.35, length_range_mm=[1, 30], expected_count=12),
    ]


def v7_curved_trigger_ops(side: int) -> list[dict[str, Any]]:
    """Ergonomic L2 (side=-1) / R2 (side=+1) trigger with subtle lower flared finger lip."""
    x_in = 33.4 * side
    x_out = 51.6 * side
    x_lo, x_hi = min(x_in, x_out), max(x_in, x_out)
    width = x_hi - x_lo
    return [
        {
            "op": "sketch",
            "label": "t_knife_sk",
            "plane": "YZ",
            "offset": x_lo - 2.0,
            "entities": [
                {
                    "name": "tk_arc",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [42.8, 3.6],
                        [45.8, -1.8],
                        [43.8, -8.2],
                        [46.8, -12.6],
                    ],
                    "knots": KNOTS_4,
                }
            ],
        },
        {
            "op": "extrude",
            "label": "t_knife",
            "sketch": "t_knife_sk",
            "mode": "surface",
            "direction": "positive",
            "depth": width + 4.0,
            "as_quilt": "t_knife_q",
        },
        {
            "op": "sketch",
            "label": "t_blank_sk",
            "plane": "YZ",
            "offset": x_lo,
            "entities": [
                {"name": "tb1", "type": "line", "start": [30.0, -11.5], "end": [48.2, -11.5]},
                {"name": "tb2", "type": "line", "start": [48.2, -11.5], "end": [48.2, 2.8]},
                {"name": "tb3", "type": "line", "start": [48.2, 2.8], "end": [30.0, 2.8]},
                {"name": "tb4", "type": "line", "start": [30.0, 2.8], "end": [30.0, -11.5]},
            ],
        },
        {
            "op": "extrude",
            "label": "t_blank",
            "sketch": "t_blank_sk",
            "mode": "add",
            "direction": "positive",
            "depth": width,
        },
        {
            "op": "solidify",
            "label": "t_surf_cut",
            "reference": {"kind": "quilt_alias", "alias": "t_knife_q"},
            "mode": "cut",
            "side": "positive",
        },
        rounded("shoulder_roll", 1.35, length_range_mm=[1, 30], expected_count=12),
    ]


def v7_touchpad_ops() -> list[dict[str, Any]]:
    """Flush 12-deg trapezoidal touchpad lowered 1.6 mm and trimmed inside the shoulder arc."""
    ang = math.radians(12.0)
    plane = {
        "origin": [0.0, 26.0, 16.0],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
    }
    pts = [[-25.5, -16.5], [25.5, -16.5], [29.8, 13.6], [-29.8, 13.6]]
    entities = [
        {"name": f"tp_{i}", "type": "line", "start": pts[i], "end": pts[(i + 1) % 4]}
        for i in range(4)
    ]
    return [
        {"op": "sketch", "label": "tp_sk", "plane": plane, "entities": entities},
        {
            "op": "extrude",
            "label": "tp_body",
            "sketch": "tp_sk",
            "mode": "add",
            "direction": "negative",
            "depth": 4.2,
        },
    ]


def v7_lightbar_ops(side: int) -> list[dict[str, Any]]:
    """Recessed 0.8 mm ice-blue lightbar tucked flush below the white shoulder line."""
    ang = math.radians(12.0)
    plane = {
        "origin": [0.0, 26.0, 15.8],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
    }
    s = float(side)
    pts = [
        [s * 25.85, -16.3],
        [s * 26.65, -16.3],
        [s * 30.95, 13.4],
        [s * 30.15, 13.4],
    ]
    if side < 0:
        pts = list(reversed(pts))
    entities = [
        {"name": f"lb_{i}", "type": "line", "start": pts[i], "end": pts[(i + 1) % 4]}
        for i in range(4)
    ]
    return [
        {"op": "sketch", "label": "lb_sk", "plane": plane, "entities": entities},
        {
            "op": "extrude",
            "label": "lb_body",
            "sketch": "lb_sk",
            "mode": "add",
            "direction": "negative",
            "depth": 3.2,
        },
    ]


def v7_dpad_key_ops(direction: str) -> list[dict[str, Any]]:
    """Split D-pad arrow key with a conformal inward thumb dish sloping toward cross center."""
    base = deepcopy(v6_parts.v6_local_dpad_cap_ops(direction))
    dish_centers = {
        "up": (0.0, -5.2),
        "down": (0.0, 5.2),
        "left": (5.2, 0.0),
        "right": (-5.2, 0.0),
    }
    base.extend(
        conformal_dish_cut_ops(
            "dp_dish",
            center_xy=dish_centers[direction],
            z_top=1.40,
            dish_radius_mm=7.6,
            dish_depth_mm=0.52,
            outer_clearance_mm=2.5,
        )
    )
    return base


def v7_ps_button_ops() -> list[dict[str, Any]]:
    """High-contrast PS button with shallow engraved center emblem for bi-color C2 finish."""
    ops = v5_pill_key_ops(0.0, -8.5, 7.2, 4.8, 11.2, 16.0, vertical=False)
    # Shallow 0.25 mm recessed stylized badge emblem (diamond crest + outer ring feel)
    pts = [
        [0.0, -6.9],
        [2.2, -8.5],
        [0.0, -10.1],
        [-2.2, -8.5],
    ]
    emblem = [
        {"name": f"pse{i}", "type": "line", "start": pts[i], "end": pts[(i + 1) % 4]}
        for i in range(4)
    ]
    ops.extend(
        [
            {
                "op": "sketch",
                "label": "ps_sym_sk",
                "plane": "XY",
                "offset": 16.4,
                "entities": emblem,
            },
            {
                "op": "extrude",
                "label": "ps_sym_cut",
                "sketch": "ps_sym_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 0.65,
            },
        ]
    )
    return ops


def v7_ps_finish_op() -> dict[str, Any]:
    """C2 semantic-surface bi-color metallic finish for ``btn_ps``."""
    return {
        "op": "recolor_part",
        "assignments": [
            {"target": {"kind": "part"}, "rgb": [0.06, 0.065, 0.08], "material": "piano_black"},
            {
                "target": {
                    "kind": "surface",
                    "surface_selector": {
                        "feature": "ps_sym_cut",
                        "surface_filter": {
                            "type": "plane",
                            "normal": [0, 0, 1],
                            "normal_directed": False,
                        },
                    },
                },
                "rgb": [0.86, 0.90, 0.96],
                "material": "metallic",
            },
        ],
    }


def v7_circle_button_ops(base_ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace ``btn_cir`` circle loops with 48-gon loops via ``parting_helpers``."""
    out = deepcopy(base_ops)
    out[-2]["entities"] = high_density_circle_ring_entities(
        0.0,
        0.0,
        V7_CIRCLE_OUTER_R_MM,
        V7_CIRCLE_INNER_R_MM,
        segments=V7_CIRCLE_SEGMENTS,
    )
    return out


def all_v7_part_plans() -> dict[str, list[list[dict[str, Any]]]]:
    """Return offline-validatable staged plans for all 23 V7 parts (preserving V6/V6.1/V6.2)."""
    plans = deepcopy(all_v61_part_plans())
    plans["white_shell"] = [
        v7_white_shell_quilt_ops(),
        v6_parts.v6_white_shell_mirror_merge_ops(),
        v6_parts.v6_white_shell_solidify_ops(),
        [v7_shoulder_round()],
        [v7_grip_variable_round()],
        v7_white_shell_carve_ops(),
    ]
    plans["black_core"] = [
        v7_black_core_quilt_ops(),
        v6_parts.v6_black_core_mirror_merge_ops(),
        v6_parts.v6_black_core_solidify_ops(),
        v7_black_core_finish_ops(),
    ]
    plans["l1_bumper"] = [v7_curved_bumper_ops(-1)]
    plans["r1_bumper"] = [v7_curved_bumper_ops(1)]
    plans["l2_trigger"] = [v7_curved_trigger_ops(-1)]
    plans["r2_trigger"] = [v7_curved_trigger_ops(1)]
    plans["touchpad"] = [v7_touchpad_ops()]
    plans["lightbar_l"] = [v7_lightbar_ops(-1)]
    plans["lightbar_r"] = [v7_lightbar_ops(1)]
    plans["btn_cir"][0] = v7_circle_button_ops(plans["btn_cir"][0])
    for d in ("up", "down", "left", "right"):
        plans[f"dpad_{d}"] = [v7_dpad_key_ops(d)]
    plans["btn_ps"] = [v7_ps_button_ops(), [v7_ps_finish_op()]]
    return plans


def v7_white_shell_post_a1_stages(frames: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Cut 10 normal-aligned front key pockets using A1 frames measured on V7 shell."""
    return [v6_white_shell_normal_pockets_ops(frames)]


def v7_recolor_op() -> dict[str, Any]:
    """Fresh V7 palette family names (excludes C2 bi-color action keys & PS button)."""
    return {
        "op": "recolor_assembly",
        "palette": {
            "v7_white": [0.94, 0.955, 0.98],
            "v7_piano": [0.05, 0.055, 0.07],
            "v7_matte": [0.15, 0.165, 0.20],
            "v7_glass": [0.46, 0.50, 0.58],
            "v7_iceblue": [0.05, 0.65, 1.00],
        },
        "families": {
            "v7_white": ["white_shell"],
            "v7_piano": ["black_core", "btn_mute"],
            "v7_matte": [
                "touchpad",
                "stick_l",
                "stick_r",
                "l1_bumper",
                "r1_bumper",
                "l2_trigger",
                "r2_trigger",
            ],
            "v7_glass": [
                "dpad_up",
                "dpad_down",
                "dpad_left",
                "dpad_right",
                "btn_create",
                "btn_options",
            ],
            "v7_iceblue": ["lightbar_l", "lightbar_r"],
        },
        "materials": {
            "v7_white": "satin",
            "v7_piano": "piano_black",
            "v7_matte": "matte",
            "v7_glass": "translucent",
            "v7_iceblue": "emissive",
        },
    }


def v7_assembly_stages(
    parts: dict[str, str], frames: list[dict[str, Any]]
) -> list[list[dict[str, Any]]]:
    """Assemble 18 base parts -> paint -> insert 5 C2 bi-color parts (4 action keys + PS)."""
    ops = assembly_ops(parts, frames)
    bicolor = {name for name, _, _ in V6_FRONT_KEY_CENTERS[:4]} | {"btn_ps"}
    return [
        [op for op in ops if op["label"] not in bicolor],
        [v7_recolor_op()],
        [op for op in ops if op["label"] in bicolor],
    ]


def v7_clearance_pairs() -> list[dict[str, Any]]:
    """24-pair A2 clearance matrix for V7 (sticks sit inside black_core's U/V chin!)."""
    front_keys = [k for k, _, _ in V6_FRONT_KEY_CENTERS]
    pairs: list[dict[str, Any]] = [
        {"a": k, "b": "white_shell", "min_ok_mm": 0.10, "max_ok_mm": 0.65} for k in front_keys
    ]
    pairs.extend(
        [
            {"a": "l1_bumper", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "r1_bumper", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "l2_trigger", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.40},
            {"a": "r2_trigger", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.40},
            {"a": "touchpad", "b": "white_shell", "min_ok_mm": 0.20, "max_ok_mm": 1.80},
            {"a": "lightbar_l", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "lightbar_r", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "lightbar_l", "b": "touchpad", "min_ok_mm": 0.15, "max_ok_mm": 0.70},
            {"a": "lightbar_r", "b": "touchpad", "min_ok_mm": 0.15, "max_ok_mm": 0.70},
            # In V7's true DualSense curved chin, both joysticks sit cleanly inside black_core!
            {"a": "stick_l", "b": "black_core", "min_ok_mm": 0.25, "max_ok_mm": 1.30},
            {"a": "stick_r", "b": "black_core", "min_ok_mm": 0.25, "max_ok_mm": 1.30},
            {"a": "btn_ps", "b": "black_core", "min_ok_mm": 0.15, "max_ok_mm": 0.80},
            {"a": "btn_mute", "b": "black_core", "min_ok_mm": 0.15, "max_ok_mm": 0.80},
            {"a": "black_core", "b": "white_shell", "min_ok_mm": 0.10, "max_ok_mm": 1.60},
        ]
    )
    return pairs


def v7_focused_views() -> dict[str, dict[str, Any]]:
    """6 focused 1920x1080 ``shaded_with_reflection`` views (adds ``dpad_chin`` closeup)."""
    views = deepcopy(v61_focused_views())
    views["dpad_chin"] = {
        "view": "top",
        "fit": "tight",
        "display_style": "shaded_with_reflection",
        "width_px": 1920,
        "height_px": 1080,
        "focus_box_mm": [[-50.0, -28.0, 2.0], [34.0, 18.0, 24.0]],
        "padding_ratio": 0.08,
    }
    return views


__all__ = [
    "V7_CIRCLE_INNER_R_MM",
    "V7_CIRCLE_OUTER_R_MM",
    "V7_CIRCLE_SEGMENTS",
    "V7_PARTING_RIGHT_HALF",
    "all_v7_part_plans",
    "build_v7_oblique_grip_stations",
    "icon_finish",
    "v6_front_key_surface_queries",
    "v7_assembly_stages",
    "v7_black_core_finish_ops",
    "v7_black_core_quilt_ops",
    "v7_circle_button_ops",
    "v7_clearance_pairs",
    "v7_curved_bumper_ops",
    "v7_curved_trigger_ops",
    "v7_dpad_key_ops",
    "v7_focused_views",
    "v7_grip_constant_round",
    "v7_grip_variable_round",
    "v7_lightbar_ops",
    "v7_parting_contour_pts",
    "v7_ps_button_ops",
    "v7_ps_finish_op",
    "v7_recolor_op",
    "v7_shoulder_round",
    "v7_touchpad_ops",
    "v7_white_shell_carve_ops",
    "v7_white_shell_post_a1_stages",
    "v7_white_shell_quilt_ops",
]
