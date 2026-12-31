"""FEAT-283 PS5 DualSense V6 23-part industrial-surfacing & tooling-split generator.

Upgrades over V5 / V5.2 (v0.143.0–v0.144.0):
1. Split-surface master shell (no forced single parallel loft, no pointy small-ball grips):
   - Central body (X in [0, 54]) lofted on YZ planes with tangent-orthogonal X=0 symmetry
     (s0 == s1) and verified via ``creo_inspect_surface_quality(mode="seam_plane")``.
   - Oblique ergonomic grips lofted along the true 3D spine from ``reference_geometry.json``
     (P_root -> P0 -> P1 -> P2 -> P2b -> P3) on non-parallel oblique datum planes,
     preprocessed with ``creo_mechdog.section_rebuild`` (20-point uniform arc-length
     resampling + CCW winding + 3D anti-twist alignment + matching top/bottom open arcs)
     and closed with a smooth tapered convergent dome cap.
2. Tooling-based part splitting & recessed details:
   - Oversized sloped touchpad cutter carves a 0.8-1.0 mm recessed perimeter channel into
     the white shell so the sloped touchpad sits flush and the dual ice-blue ``emissive``
     lightbars sit embedded inside the channel (eliminating the "floating flat plate" look).
   - Curved shoulder bumpers & triggers (L1/R1/L2/R2) use an ergonomic extruded knife quilt
     + full-penetration blank + ``solidify(mode="cut")`` (``surface_cut``) to hug the shell
     curvature instead of looking boxy.
   - Concave-lip revolved joystick cavities + 360-deg revolved thumbsticks.
   - Dual-contour PS button (outer recess cut + inner key), Mute pill, and completely
     through-penetrating USB-C, bottom headset/charging port, and speaker micro-holes.
3. Full v0.144.0 (FEAT-282) closed-loop verification:
   - A1: Live surface-normal frame evaluation on V6 shell for all 10 front keys.
   - A2: 23-part assembly ``ProFit`` exact 0-interference + 0-floating clearance matrix.
   - A3: Full optical material suite (``satin``, ``piano_black``, ``matte``, ``emissive``,
     ``translucent``) + 5 focused ``shaded_with_reflection`` views.
4. Zero hardcoded integer ``edge_id`` / ``quilt_id`` anywhere in the generator.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from creo_mechdog.section_rebuild import (
    ObliqueFrame,
    align_oblique_sections_3d,
    make_oblique_frame,
    split_section_for_panel_loft,
)
from examples.ps5_dualsense.v4_parts import KNOTS_4, bezier_half
from examples.ps5_dualsense.v5_parts import _stadium_entities, v5_action_button_ops, v5_pill_key_ops

REF_GEOM_PATH = Path(__file__).with_name("reference_geometry.json")

# 10 front key centers on the V6 white shell crown (4 action, 4 split D-pad, Create, Options)
V6_FRONT_KEY_CENTERS: list[tuple[str, float, float]] = [
    ("btn_tri", 39.0, 14.2),
    ("btn_cir", 45.2, 8.0),
    ("btn_crs", 39.0, 1.8),
    ("btn_sqr", 32.8, 8.0),
    ("dpad_up", -39.0, 13.2),
    ("dpad_down", -39.0, 2.8),
    ("dpad_left", -44.2, 8.0),
    ("dpad_right", -33.8, 8.0),
    ("btn_create", -32.0, 24.0),
    ("btn_options", 32.0, 24.0),
]

V6_PART_ORDER: list[str] = [
    "white_shell",
    "black_core",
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


def _ellipse_2d(a: float, b: float, n: int = 36) -> list[list[float]]:
    return [
        [a * math.cos(2.0 * math.pi * i / n), b * math.sin(2.0 * math.pi * i / n)]
        for i in range(n)
    ]


def load_reference_geometry() -> dict[str, Any]:
    return json.loads(REF_GEOM_PATH.read_text(encoding="utf-8"))


def build_oblique_grip_stations(
    *,
    inset_mm: float = 0.0,
    sample_count: int = 20,
) -> tuple[list[tuple[str, ObliqueFrame, list[list[float]], list[list[float]]]], list[float], list[float], dict[str, Any]]:
    """Build isoparametric 20-point anti-twist oblique grip stations along reference_geometry.json.

    Returns ``(stations, root_tip_xyz, grip_tip_xyz, alignment_report)`` where each
    station is ``(tag, ObliqueFrame, top_half_pts, bot_half_pts)``.
    """
    ref = load_reference_geometry()
    grip = ref["grip"]
    secs = grip["sections"]

    # Station 0: P_root tucked cleanly inside the central body (X=44..52) for seamless solid union.
    # Stations 1..3: exact reference_geometry.json P0, P1, P2 oblique frames.
    # Station 4: P2b smooth rounding ring before P3 convergent dome tip (eliminates pointy cone!).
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
            [69.4 - 0.3 * inset_mm, -55.8 + 0.6 * inset_mm, -35.6 + 0.5 * inset_mm],
            [0.04, -0.80, -0.60],
            [1.0, 0.0, 0.0],
            max(3.5, 7.6 - inset_mm),
            max(3.0, 6.4 - inset_mm),
        ),
    ]

    frames = [make_oblique_frame(org, nrm, u_hint=uh) for _, org, nrm, uh, _, _ in raw_specs]
    raw_contours = [_ellipse_2d(a, b, 40) for _, _, _, _, a, b in raw_specs]
    aligned, report = align_oblique_sections_3d(frames, raw_contours, count=sample_count)

    stations: list[tuple[str, ObliqueFrame, list[list[float]], list[list[float]]]] = []
    for (tag, _, _, _, _, _), frame, sec in zip(raw_specs, frames, aligned, strict=True):
        top, bot = split_section_for_panel_loft(sec)
        stations.append((tag, frame, top, bot))

    root_tip = [41.0, 24.5, 6.0]
    p3_ref = grip["tip"]["origin_mm"]
    grip_tip = [
        round(p3_ref[0] - 0.4 * inset_mm, 3),
        round(p3_ref[1] + 1.0 * inset_mm, 3),
        round(p3_ref[2] + 0.9 * inset_mm, 3),
    ]
    return stations, root_tip, grip_tip, report


def _central_and_grip_right_quilt_ops(
    prefix: str,
    *,
    inset_mm: float = 0.0,
    sample_count: int = 20,
) -> list[dict[str, Any]]:
    """Stage 1a: Build right-half (X >= 0) central body quilt + oblique grip quilt.

    Ends immediately after ``quilt_merge`` (creating ``{prefix}_body_r_q`` and
    ``{prefix}_grip_r_q``) so ``mirror`` runs in Stage 1b after ``final_reload``.
    """
    # 1. Central body right-half (X >= 0): s0 == s1 guarantees exact tangent orthogonality at X=0!
    body_sections = [
        ("s0", 0.0, -24.0 + inset_mm, 44.0 - inset_mm, 2.0, 16.0 - inset_mm, 17.5 - inset_mm),
        ("s1", 12.0, -24.0 + inset_mm, 44.0 - inset_mm, 2.0, 16.0 - inset_mm, 17.5 - inset_mm),
        ("s2", 28.0, -25.5 + inset_mm, 43.5 - inset_mm, 1.8, 17.0 - inset_mm, 17.2 - inset_mm),
        ("s3", 44.0, -28.0 + inset_mm, 36.0 - inset_mm, -0.5, 16.8 - inset_mm, 16.5 - inset_mm),
        ("s4", 53.0, -18.0 + inset_mm, 24.0 - inset_mm, -2.5, 12.0 - inset_mm, 12.0 - inset_mm),
    ]
    ops: list[dict[str, Any]] = []
    for tag, x_off, y_min, y_max, z_mid, b_top, b_bot in body_sections:
        ops.append(
            {
                "op": "sketch",
                "label": f"{prefix}_bt_{tag}",
                "plane": "YZ",
                "offset": x_off,
                "entities": [
                    {
                        "name": f"{prefix}_btc_{tag}",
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
                "label": f"{prefix}_bb_{tag}",
                "plane": "YZ",
                "offset": x_off,
                "entities": [
                    {
                        "name": f"{prefix}_bbc_{tag}",
                        "type": "b_spline",
                        "degree": 3,
                        "control_points": bezier_half(y_min, y_max, z_mid, -b_bot),
                        "knots": KNOTS_4,
                    }
                ],
            }
        )

    ops.append(
        {
            "op": "datum_points",
            "label": f"{prefix}_body_end_pt",
            "points": [{"name": "bend", "position": [56.5, 3.0, -2.5]}],
        }
    )

    ops.extend(
        [
            {
                "op": "surface_loft",
                "label": f"{prefix}_ctr_top",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": f"{prefix}_bt_s0", "open_confirmed": True},
                    {"label": f"{prefix}_bt_s1", "open_confirmed": True},
                ],
                "as_quilt": f"{prefix}_ct_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_ctr_bot",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": f"{prefix}_bb_s0", "open_confirmed": True},
                    {"label": f"{prefix}_bb_s1", "open_confirmed": True},
                ],
                "as_quilt": f"{prefix}_cb_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_wng_top",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"{prefix}_bt_{t}", "open_confirmed": True}
                    for t in ("s1", "s2", "s3", "s4")
                ],
                "as_quilt": f"{prefix}_wt_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_wng_bot",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"{prefix}_bb_{t}", "open_confirmed": True}
                    for t in ("s1", "s2", "s3", "s4")
                ],
                "as_quilt": f"{prefix}_wb_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_end_top",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": f"{prefix}_bt_s4", "open_confirmed": True},
                    {"kind": "datum_point_feature", "label": f"{prefix}_body_end_pt"},
                ],
                "as_quilt": f"{prefix}_et_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_end_bot",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": f"{prefix}_bb_s4", "open_confirmed": True},
                    {"kind": "datum_point_feature", "label": f"{prefix}_body_end_pt"},
                ],
                "as_quilt": f"{prefix}_eb_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_bm1",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_ct_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_cb_q"},
                "as_quilt": f"{prefix}_bm1_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_bm2",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_bm1_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_wt_q"},
                "as_quilt": f"{prefix}_bm2_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_bm3",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_bm2_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_wb_q"},
                "as_quilt": f"{prefix}_bm3_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_bm4",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_bm3_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_et_q"},
                "as_quilt": f"{prefix}_bm4_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_bm5",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_bm4_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_eb_q"},
                "as_quilt": f"{prefix}_body_r_q",
            },
        ]
    )

    # 2. Oblique grip right-half along 3D spine (P_root -> P0 -> P1 -> P2 -> P2b -> P3)
    # Two 3D curve_from_points guide rails lock the +u and -u side boundaries of grip_top
    # and grip_bot to mathematically identical 3D curves so quilt_merge joins with zero gap.
    stations, root_tip, grip_tip, _ = build_oblique_grip_stations(
        inset_mm=inset_mm, sample_count=sample_count
    )
    rail_pos_pts: list[list[float]] = []
    rail_neg_pts: list[list[float]] = []
    for tag, frame, top_pts, bot_pts in stations:
        plane = frame.to_sketch_plane()
        ops.append(
            {
                "op": "sketch",
                "label": f"{prefix}_gt_{tag}",
                "plane": plane,
                "entities": [
                    {"name": f"{prefix}_gtc_{tag}", "type": "b_spline", "through_points": top_pts}
                ],
            }
        )
        ops.append(
            {
                "op": "sketch",
                "label": f"{prefix}_gb_{tag}",
                "plane": plane,
                "entities": [
                    {"name": f"{prefix}_gbc_{tag}", "type": "b_spline", "through_points": bot_pts}
                ],
            }
        )
        rail_pos_pts.append([round(x, 4) for x in frame.to_world(top_pts[0])])
        rail_neg_pts.append([round(x, 4) for x in frame.to_world(top_pts[-1])])

    ops.extend(
        [
            {
                "op": "curve_from_points",
                "label": f"{prefix}_rail_pos",
                "points": rail_pos_pts,
            },
            {
                "op": "curve_from_points",
                "label": f"{prefix}_rail_neg",
                "points": rail_neg_pts,
            },
            {
                "op": "datum_points",
                "label": f"{prefix}_groot_pt",
                "points": [{"name": "grt", "position": root_tip}],
            },
            {
                "op": "datum_points",
                "label": f"{prefix}_gtip_pt",
                "points": [{"name": "gtp", "position": grip_tip}],
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_grip_top",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"{prefix}_gt_{tag}", "open_confirmed": True}
                    for tag, _, _, _ in stations
                ],
                "guides": [
                    {"label": f"{prefix}_rail_pos", "open_confirmed": True},
                    {"label": f"{prefix}_rail_neg", "open_confirmed": True},
                ],
                "as_quilt": f"{prefix}_gt_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_grip_bot",
                "creation_route": "resident_panel",
                "interpolation": "smooth",
                "sections": [
                    {"label": f"{prefix}_gb_{tag}", "open_confirmed": True}
                    for tag, _, _, _ in stations
                ],
                "guides": [
                    {"label": f"{prefix}_rail_pos", "open_confirmed": True},
                    {"label": f"{prefix}_rail_neg", "open_confirmed": True},
                ],
                "as_quilt": f"{prefix}_gb_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_grt_top",
                "creation_route": "resident_panel",
                "sections": [
                    {"kind": "datum_point_feature", "label": f"{prefix}_groot_pt"},
                    {"label": f"{prefix}_gt_root", "open_confirmed": True},
                ],
                "as_quilt": f"{prefix}_grt_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_grt_bot",
                "creation_route": "resident_panel",
                "sections": [
                    {"kind": "datum_point_feature", "label": f"{prefix}_groot_pt"},
                    {"label": f"{prefix}_gb_root", "open_confirmed": True},
                ],
                "as_quilt": f"{prefix}_grb_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_gtp_top",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": f"{prefix}_gt_p2b", "open_confirmed": True},
                    {"kind": "datum_point_feature", "label": f"{prefix}_gtip_pt"},
                ],
                "as_quilt": f"{prefix}_gpt_q",
            },
            {
                "op": "surface_loft",
                "label": f"{prefix}_gtp_bot",
                "creation_route": "resident_panel",
                "sections": [
                    {"label": f"{prefix}_gb_p2b", "open_confirmed": True},
                    {"kind": "datum_point_feature", "label": f"{prefix}_gtip_pt"},
                ],
                "as_quilt": f"{prefix}_gpb_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_gm1",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_gt_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_gb_q"},
                "as_quilt": f"{prefix}_gm1_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_gm2",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_gm1_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_grt_q"},
                "as_quilt": f"{prefix}_gm2_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_gm3",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_gm2_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_grb_q"},
                "as_quilt": f"{prefix}_gm3_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_gm4",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_gm3_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_gpt_q"},
                "as_quilt": f"{prefix}_gm4_q",
            },
            {
                "op": "quilt_merge",
                "label": f"{prefix}_gm5",
                "target": {"kind": "quilt_alias", "alias": f"{prefix}_gm4_q"},
                "tool": {"kind": "quilt_alias", "alias": f"{prefix}_gpb_q"},
                "as_quilt": f"{prefix}_grip_r_q",
            },
        ]
    )
    return ops


def _mirror_merge_quilt_ops(prefix: str) -> list[dict[str, Any]]:
    """Stage 1b: Mirror right-half quilts across X=0 and merge central body across midline."""
    return [
        {
            "op": "mirror",
            "label": f"{prefix}_body_mir",
            "plane": {"kind": "datum_plane", "axis": "x"},
            "references": [{"kind": "quilt_alias", "alias": f"{prefix}_body_r_q"}],
            "as_quilt": f"{prefix}_body_l_q",
        },
        {
            "op": "quilt_merge",
            "label": f"{prefix}_body_join",
            "target": {"kind": "quilt_alias", "alias": f"{prefix}_body_r_q"},
            "tool": {"kind": "quilt_alias", "alias": f"{prefix}_body_l_q"},
            "as_quilt": f"{prefix}_body_q",
        },
        {
            "op": "mirror",
            "label": f"{prefix}_grip_mir",
            "plane": {"kind": "datum_plane", "axis": "x"},
            "references": [{"kind": "quilt_alias", "alias": f"{prefix}_grip_r_q"}],
            "as_quilt": f"{prefix}_grip_l_q",
        },
    ]


def _solidify_quilt_ops(prefix: str) -> list[dict[str, Any]]:
    """Stage 1c: Solidify merged central body + left/right oblique grip quilts into one solid."""
    return [
        {
            "op": "solidify",
            "label": f"{prefix}_solid_body",
            "reference": {"kind": "quilt_alias", "alias": f"{prefix}_body_q"},
            "mode": "add",
        },
        {
            "op": "solidify",
            "label": f"{prefix}_solid_grip_r",
            "reference": {"kind": "quilt_alias", "alias": f"{prefix}_grip_r_q"},
            "mode": "add",
        },
        {
            "op": "solidify",
            "label": f"{prefix}_solid_grip_l",
            "reference": {"kind": "quilt_alias", "alias": f"{prefix}_grip_l_q"},
            "mode": "add",
        },
    ]


def v6_white_shell_quilt_ops() -> list[dict[str, Any]]:
    """Stage 1a: V6 white outer shell right-half quilts (central body + oblique 20-pt grip)."""
    return _central_and_grip_right_quilt_ops("w", inset_mm=0.0, sample_count=20)


def v6_white_shell_mirror_merge_ops() -> list[dict[str, Any]]:
    """Stage 1b: Mirror & merge white shell quilts across X=0 (ready for seam_plane G1/G2 gate)."""
    return _mirror_merge_quilt_ops("w")


def v6_white_shell_solidify_ops() -> list[dict[str, Any]]:
    """Stage 1c: Solidify white shell central body + oblique grips into one unified solid."""
    return _solidify_quilt_ops("w")


def v6_white_shell_carve_ops() -> list[dict[str, Any]]:
    """Stage 2: Dual-tone U-chin + oversized lightbar recess + concave joystick craters + USB-C."""
    # Oversized sloped touchpad recess contour (XY plane at Z=28, cut down to tilted floor):
    # Touchpad is X in [-30.2, 30.2] at front (Y=43.6) tapering to [-25.4, 25.4] at rear (Y=9.8).
    # Enlarged cutter adds +1.5 mm per side (for 0.8 mm lightbar + 0.35 mm gaps each side)!
    tp_cut_pts = [
        [-27.1, 8.8],
        [27.1, 8.8],
        [32.2, 44.6],
        [-32.2, 44.6],
    ]
    tp_cut_entities = [
        {
            "name": f"tpc_{i}",
            "type": "line",
            "start": tp_cut_pts[i],
            "end": tp_cut_pts[(i + 1) % 4],
        }
        for i in range(4)
    ]

    # Tilted 12-deg touchpad bay floor plane: origin=[0, 26, 14.2], normal=[0, sin(12°), cos(12°)]
    # Wait: cutting with an XY sketch down to Z=13.0 and leaving the black_core floor at Z=13.2
    # creates a crisp recessed pocket where the 12-deg touchpad and embedded lightbars sit flush!
    # Even better: use a tilted 12-deg sketch plane directly so the pocket floor itself is sloped 12°!
    ang = math.radians(12.0)
    tp_plane = {
        "origin": [0.0, 26.0, 22.0],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
    }
    # In this tilted frame, u = X, v = (Y-26)*cos12 - (Z-22)*sin12 -> v in [-17.4, +24.5] clears full front nose
    tp_tilted_pts = [
        [-26.9, -17.4],
        [26.9, -17.4],
        [32.6, 24.5],
        [-32.6, 24.5],
    ]
    tp_tilted_entities = [
        {
            "name": f"tpt_{i}",
            "type": "line",
            "start": tp_tilted_pts[i],
            "end": tp_tilted_pts[(i + 1) % 4],
        }
        for i in range(4)
    ]

    # Lower U-chin dual-tone cutout (straight |X|<=27.0 down to Y=-30.0 -> exact 0.6 mm shadow gap to black_core)
    uchin_pts = [
        [-27.0, 10.0],
        [-27.0, -30.0],
        [27.0, -30.0],
        [27.0, 10.0],
    ]
    uchin_entities = [
        {
            "name": f"uc_{i}",
            "type": "line",
            "start": uchin_pts[i],
            "end": uchin_pts[(i + 1) % len(uchin_pts)],
        }
        for i in range(len(uchin_pts))
    ]

    # Shoulder trigger/bumper bays (left & right, |X| in [32.8, 53.0], Y in [29.5, 48.0])
    sh_entities: list[dict[str, Any]] = []
    for side, tag in ((-1, "shl"), (1, "shr")):
        x0, x1 = (32.8, 53.0) if side > 0 else (-53.0, -32.8)
        pts = [[x0, 29.5], [x1, 29.5], [x1, 48.0], [x0, 48.0]]
        for i in range(4):
            sh_entities.append(
                {
                    "name": f"{tag}_{i}",
                    "type": "line",
                    "start": pts[i],
                    "end": pts[(i + 1) % 4],
                }
            )

    # Lower-belly dual-tone split profile (white occupies Z >= belly(X); black core relieved below belly(X) - 0.5 mm)
    belly_pts = [
        [-88.0, -52.0],
        [88.0, -52.0],
        [88.0, -34.0],
        [68.0, -30.0],
        [46.0, -9.0],
        [28.0, 1.0],
        [-28.0, 1.0],
        [-46.0, -9.0],
        [-68.0, -30.0],
        [-88.0, -34.0],
    ]
    belly_entities = [
        {
            "name": f"bl_{i}",
            "type": "line",
            "start": belly_pts[i],
            "end": belly_pts[(i + 1) % len(belly_pts)],
        }
        for i in range(len(belly_pts))
    ]

    ops: list[dict[str, Any]] = [
        # 1. Oversized 12-deg tilted touchpad + 0.8-1.0 mm embedded lightbar recess cut (through-depth bay)
        {
            "op": "sketch",
            "label": "tp_bay_sk",
            "plane": tp_plane,
            "entities": tp_tilted_entities,
        },
        {
            "op": "extrude",
            "label": "tp_bay_cut",
            "sketch": "tp_bay_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 45.0,
        },
        # 2. Lower U-chin dual-tone cutout (through-cut exposing piano-black inner core)
        {
            "op": "sketch",
            "label": "uchin_sk",
            "plane": "XY",
            "offset": 24.0,
            "entities": uchin_entities,
        },
        {
            "op": "extrude",
            "label": "uchin_cut",
            "sketch": "uchin_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 50.0,
        },
        # 3. Shoulder bumper/trigger bays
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
        # 4. Lower-belly dual-tone split (separates white upper wings from black lower chassis by 0.5 mm)
        {
            "op": "sketch",
            "label": "belly_sk",
            "plane": "XZ",
            "offset": 55.0,
            "entities": belly_entities,
        },
        {
            "op": "extrude",
            "label": "belly_cut",
            "sketch": "belly_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 125.0,
        },
        # 5. Concave-lip joystick cavities (revolved smooth inward dish + R=9.7 through bore)
        {
            "op": "sketch",
            "label": "jcav_r_sk",
            "plane": "XZ",
            "offset": -7.5,
            "entities": [
                {"name": "jcr_ax", "type": "centerline", "start": [21.0, 6.0], "end": [21.0, 22.0]},
                {"name": "jcr_in", "type": "line", "start": [21.0, 12.5], "end": [30.7, 12.5]},
                {
                    "name": "jcr_lip",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [30.7, 12.5],
                        [31.0, 15.2],
                        [32.4, 16.4],
                        [34.2, 18.2],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "jcr_top", "type": "line", "start": [34.2, 18.2], "end": [21.0, 18.2]},
                {"name": "jcr_cl", "type": "line", "start": [21.0, 18.2], "end": [21.0, 12.5]},
            ],
        },
        {"op": "revolve", "label": "jcav_r", "sketch": "jcav_r_sk", "angle": 360.0, "mode": "cut"},
        {
            "op": "sketch",
            "label": "jcav_l_sk",
            "plane": "XZ",
            "offset": -7.5,
            "entities": [
                {
                    "name": "jcl_ax",
                    "type": "centerline",
                    "start": [-21.0, 6.0],
                    "end": [-21.0, 22.0],
                },
                {"name": "jcl_in", "type": "line", "start": [-21.0, 12.5], "end": [-30.7, 12.5]},
                {
                    "name": "jcl_lip",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [-30.7, 12.5],
                        [-31.0, 15.2],
                        [-32.4, 16.4],
                        [-34.2, 18.2],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "jcl_top", "type": "line", "start": [-34.2, 18.2], "end": [-21.0, 18.2]},
                {"name": "jcl_cl", "type": "line", "start": [-21.0, 18.2], "end": [-21.0, 12.5]},
            ],
        },
        {"op": "revolve", "label": "jcav_l", "sketch": "jcav_l_sk", "angle": 360.0, "mode": "cut"},
        {
            "op": "sketch",
            "label": "jbore_sk",
            "plane": "XY",
            "offset": 20.0,
            "entities": [
                {"name": "jbr", "type": "circle", "center": [21.0, -7.5], "radius": 9.7},
                {"name": "jbl", "type": "circle", "center": [-21.0, -7.5], "radius": 9.7},
            ],
        },
        {
            "op": "extrude",
            "label": "jbore_cut",
            "sketch": "jbore_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 22.0,
        },
    ]
    return ops


def v6_front_key_surface_queries() -> list[dict[str, Any]]:
    """A1 ray-cast queries for the 10 front keys on the V6 pre-pocket white shell."""
    return [{"origin": [cx, cy, 45.0], "direction": [0.0, 0.0, -1.0]} for _, cx, cy in V6_FRONT_KEY_CENTERS]


def v6_white_shell_normal_pockets_ops(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stage 3: Cut 10 tilted pockets along A1 measured surface-normal frames."""
    if len(frames) != len(V6_FRONT_KEY_CENTERS):
        raise ValueError(f"Expected {len(V6_FRONT_KEY_CENTERS)} frames, got {len(frames)}")
    ops: list[dict[str, Any]] = []
    for i, ((key, _, _), f) in enumerate(zip(V6_FRONT_KEY_CENTERS, frames, strict=True)):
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
            hx, hy = (2.5, 2.6) if i < 6 else (2.6, 2.5)
            corners = [[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]]
            entities = [
                {"type": "line", "name": f"w{k}", "start": a, "end": b}
                for k, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1], strict=True))
            ]
            depth = 7.0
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


def v6_black_core_quilt_ops() -> list[dict[str, Any]]:
    """Stage 1a: V6 piano-black inner core right-half quilts (inset 1.5 mm from white shell)."""
    return _central_and_grip_right_quilt_ops("c", inset_mm=1.5, sample_count=20)


def v6_black_core_mirror_merge_ops() -> list[dict[str, Any]]:
    """Stage 1b: Mirror & merge black core quilts across X=0."""
    return _mirror_merge_quilt_ops("c")


def v6_black_core_solidify_ops() -> list[dict[str, Any]]:
    """Stage 1c: Solidify black core central body + oblique grips into one unified solid."""
    return _solidify_quilt_ops("c")


def v6_black_core_finish_ops() -> list[dict[str, Any]]:
    """Stage 2: Black core reliefs + PS/Mute dual-contour recesses + through-penetration ports."""
    # Speaker micro-holes (2x5 grid) completely through-penetrating
    spk_entities = [
        {"name": f"spk_{r}_{c}", "type": "circle", "center": [sx, sy], "radius": 0.50}
        for r, sy in enumerate((-16.0, -18.2))
        for c, sx in enumerate((-5.4, -2.7, 0.0, 2.7, 5.4))
    ]
    # Relief under joystick bores & shoulder triggers so ProFit interference == 0
    sh_relief: list[dict[str, Any]] = []
    for side, tag in ((-1, "crl"), (1, "crr")):
        x0, x1 = (28.5, 53.0) if side > 0 else (-53.0, -28.5)
        pts = [[x0, 28.0], [x1, 28.0], [x1, 48.0], [x0, 48.0]]
        for i in range(4):
            sh_relief.append(
                {
                    "name": f"{tag}_{i}",
                    "type": "line",
                    "start": pts[i],
                    "end": pts[(i + 1) % 4],
                }
            )

    # Complementary upper-wing relief on black_core (keeps Z <= belly(X) - 0.6 mm under white wings,
    # while leaving central U-chin |X| <= 26.4 intact for PS/Mute/speaker/touchpad floor -> 0.6 mm shadow gap!)
    wing_rel_r = [
        [26.4, 0.4],
        [46.0, -9.6],
        [68.0, -30.6],
        [88.0, -34.6],
        [88.0, 24.0],
        [26.4, 24.0],
    ]
    wing_rel_l = [[-x, z] for x, z in reversed(wing_rel_r)]
    wing_rel_entities: list[dict[str, Any]] = []
    for tag, pts in (("wrr", wing_rel_r), ("wrl", wing_rel_l)):
        for i in range(len(pts)):
            wing_rel_entities.append(
                {
                    "name": f"{tag}_{i}",
                    "type": "line",
                    "start": pts[i],
                    "end": pts[(i + 1) % len(pts)],
                }
            )

    return [
        # Complementary upper-wing relief (0.5 mm guaranteed shadow gap to white_shell everywhere!)
        {
            "op": "sketch",
            "label": "c_wrel_sk",
            "plane": "XZ",
            "offset": 55.0,
            "entities": wing_rel_entities,
        },
        {
            "op": "extrude",
            "label": "c_wrel",
            "sketch": "c_wrel_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 125.0,
        },
        # Relief for touchpad & lightbars (leaves flat-tilted floor well below touchpad bottom)
        {
            "op": "sketch",
            "label": "c_tp_rel_sk",
            "plane": "XY",
            "offset": 22.0,
            "entities": [
                {"name": "ctr1", "type": "line", "start": [-33.0, 8.5], "end": [33.0, 8.5]},
                {"name": "ctr2", "type": "line", "start": [33.0, 8.5], "end": [33.0, 46.0]},
                {"name": "ctr3", "type": "line", "start": [33.0, 46.0], "end": [-33.0, 46.0]},
                {"name": "ctr4", "type": "line", "start": [-33.0, 46.0], "end": [-33.0, 8.5]},
            ],
        },
        {
            "op": "extrude",
            "label": "c_tp_rel",
            "sketch": "c_tp_rel_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 15.0,
        },
        # Shoulder bay relief (zero interference with curved L1/R1/L2/R2)
        {
            "op": "sketch",
            "label": "c_sh_rel_sk",
            "plane": "XY",
            "offset": 22.0,
            "entities": sh_relief,
        },
        {
            "op": "extrude",
            "label": "c_sh_rel",
            "sketch": "c_sh_rel_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 34.0,
        },
        # Joystick bore clearance through black core
        {
            "op": "sketch",
            "label": "c_jbore_sk",
            "plane": "XY",
            "offset": 20.0,
            "entities": [
                {"name": "cjbr", "type": "circle", "center": [21.0, -7.5], "radius": 9.8},
                {"name": "cjbl", "type": "circle", "center": [-21.0, -7.5], "radius": 9.8},
            ],
        },
        {
            "op": "extrude",
            "label": "c_jbore",
            "sketch": "c_jbore_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 22.0,
        },
        # PS button outer dual-contour recess + Mute pill recess
        {
            "op": "sketch",
            "label": "c_ps_rec_sk",
            "plane": "XY",
            "offset": 22.0,
            "entities": [
                *_stadium_entities("psrec", 0.0, -8.5, 7.8, 5.4, vertical=False),
                *_stadium_entities("mtrec", 0.0, -13.6, 5.8, 2.2, vertical=False),
            ],
        },
        {
            "op": "extrude",
            "label": "c_ps_rec",
            "sketch": "c_ps_rec_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 11.5,
        },
        # Completely through-penetrating speaker micro-holes
        {
            "op": "sketch",
            "label": "c_spk_sk",
            "plane": "XY",
            "offset": 22.0,
            "entities": spk_entities,
        },
        {
            "op": "extrude",
            "label": "c_spk_cut",
            "sketch": "c_spk_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 40.0,
        },
        # Completely through-penetrating top USB-C port
        {
            "op": "sketch",
            "label": "c_usbc_sk",
            "plane": "XZ",
            "offset": 50.0,
            "entities": _stadium_entities("cusbc", 0.0, 1.0, 9.0, 3.4, vertical=False),
        },
        {
            "op": "extrude",
            "label": "c_usbc_cut",
            "sketch": "c_usbc_sk",
            "mode": "cut",
            "direction": "positive",
            "depth": 28.0,
        },
        # Completely through-penetrating bottom 3.5 mm audio jack & charging port
        {
            "op": "sketch",
            "label": "c_botport_sk",
            "plane": "XZ",
            "offset": -30.0,
            "entities": [
                {"name": "jack", "type": "circle", "center": [0.0, -4.5], "radius": 2.0},
                *_stadium_entities("chg", 0.0, -9.5, 6.6, 2.4, vertical=False),
            ],
        },
        {
            "op": "extrude",
            "label": "c_botport_cut",
            "sketch": "c_botport_sk",
            "mode": "cut",
            "direction": "negative",
            "depth": 20.0,
        },
    ]


def v6_curved_bumper_ops(side: int) -> list[dict[str, Any]]:
    """Curved L1 (side=-1) / R1 (side=+1) bumper via datum knife quilt + full-penetration surface_cut."""
    x_in = 33.2 * side
    x_out = 52.4 * side
    x_lo, x_hi = min(x_in, x_out), max(x_in, x_out)
    width = x_hi - x_lo

    # 1. Curved upper knife quilt (extruded along X on YZ plane) hugging the white shell top arc!
    # 2. Blank extruded completely through the knife quilt, then sliced flush with solidify(mode="cut", side="positive")!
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
                        [28.0, 15.2],
                        [35.0, 15.6],
                        [42.0, 13.4],
                        [46.5, 7.2],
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
                {"name": "bb1", "type": "line", "start": [29.9, 5.2], "end": [44.5, 5.2]},
                {"name": "bb2", "type": "line", "start": [44.5, 5.2], "end": [44.5, 18.0]},
                {"name": "bb3", "type": "line", "start": [44.5, 18.0], "end": [29.9, 18.0]},
                {"name": "bb4", "type": "line", "start": [29.9, 18.0], "end": [29.9, 5.2]},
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
    ]


def v6_curved_trigger_ops(side: int) -> list[dict[str, Any]]:
    """Curved L2 (side=-1) / R2 (side=+1) trigger via back knife quilt + full-penetration surface_cut."""
    x_in = 33.4 * side
    x_out = 51.8 * side
    x_lo, x_hi = min(x_in, x_out), max(x_in, x_out)
    width = x_hi - x_lo

    # Back-swept ergonomic finger-hook knife quilt + full-penetration blank + solidify(mode="cut", side="positive")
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
                        [43.8, 5.0],
                        [46.8, -1.5],
                        [46.4, -7.8],
                        [41.5, -13.0],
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
                {"name": "tb1", "type": "line", "start": [30.0, -11.5], "end": [48.5, -11.5]},
                {"name": "tb2", "type": "line", "start": [48.5, -11.5], "end": [48.5, 4.4]},
                {"name": "tb3", "type": "line", "start": [48.5, 4.4], "end": [30.0, 4.4]},
                {"name": "tb4", "type": "line", "start": [30.0, 4.4], "end": [30.0, -11.5]},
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
    ]


def v6_touchpad_ops() -> list[dict[str, Any]]:
    """Flush 12-deg sloped trapezoidal touchpad seated inside the oversized V6 white-shell bay."""
    ang = math.radians(12.0)
    plane = {
        "origin": [0.0, 26.0, 17.6],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
    }
    # Leaves 1.4-1.5 mm per side inside the oversized bay (0.35 mm gap + 0.8 mm lightbar + 0.35 mm gap)
    pts = [
        [-25.5, -16.7],
        [25.5, -16.7],
        [30.6, 18.5],
        [-30.6, 18.5],
    ]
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
            "depth": 4.4,
        },
    ]


def v6_lightbar_ops(side: int) -> list[dict[str, Any]]:
    """Embedded 0.8 mm ice-blue emissive lightbar strip inside the 12-deg white-shell recess channel."""
    ang = math.radians(12.0)
    plane = {
        "origin": [0.0, 26.0, 17.4],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, math.cos(ang), -math.sin(ang)],
    }
    # Seated between touchpad edge (25.5 -> 30.6) and white shell wall (27.1 -> 32.2):
    # Inner edge at +0.35 mm from touchpad, outer edge at +1.15 mm (0.8 mm wide, 0.45 mm gap to shell)
    s = float(side)
    pts = [
        [s * 25.85, -16.5],
        [s * 26.65, -16.5],
        [s * 31.75, 18.3],
        [s * 30.95, 18.3],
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
            "depth": 3.4,
        },
    ]


def v6_thumbstick_ops(cx: float, cy: float) -> list[dict[str, Any]]:
    """360-deg revolved thumbstick: R=9.0 dust dome + tapered stalk + rolled rim + concave cap."""
    r0 = cx
    return [
        {
            "op": "sketch",
            "label": "stk_sk",
            "plane": "XZ",
            "offset": cy,
            "entities": [
                {"name": "ax", "type": "centerline", "start": [r0, 4.0], "end": [r0, 32.0]},
                {"name": "base", "type": "line", "start": [r0, 7.5], "end": [r0 + 8.9, 7.5]},
                {
                    "name": "dome",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 8.9, 7.5],
                        [r0 + 8.9, 13.8],
                        [r0 + 5.8, 16.5],
                        [r0 + 3.2, 17.8],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "stalk", "type": "line", "start": [r0 + 3.2, 17.8], "end": [r0 + 3.4, 24.0]},
                {
                    "name": "under",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 3.4, 24.0],
                        [r0 + 7.2, 24.4],
                        [r0 + 9.2, 25.4],
                        [r0 + 9.2, 27.0],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "rim",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 9.2, 27.0],
                        [r0 + 9.2, 28.4],
                        [r0 + 7.6, 28.6],
                        [r0 + 6.4, 27.6],
                    ],
                    "knots": KNOTS_4,
                },
                {
                    "name": "dish",
                    "type": "b_spline",
                    "degree": 3,
                    "control_points": [
                        [r0 + 6.4, 27.6],
                        [r0 + 4.4, 26.8],
                        [r0 + 2.0, 26.5],
                        [r0, 26.5],
                    ],
                    "knots": KNOTS_4,
                },
                {"name": "cl", "type": "line", "start": [r0, 26.5], "end": [r0, 7.5]},
            ],
        },
        {"op": "revolve", "label": "stk_body", "sketch": "stk_sk", "angle": 360.0, "mode": "add"},
    ]


def v6_local_dpad_cap_ops(direction: str) -> list[dict[str, Any]]:
    """Local-frame split D-pad arrow key centered at (0, 0) for A1 normal-frame assembly."""
    z_base = -2.5
    depth = 3.9
    if direction == "up":
        entities = [
            {"name": "d1", "type": "line", "start": [0.0, -2.1], "end": [-2.2, -0.4]},
            {"name": "d2", "type": "line", "start": [-2.2, -0.4], "end": [-2.2, 2.2]},
            {"name": "d3", "type": "line", "start": [-2.2, 2.2], "end": [2.2, 2.2]},
            {"name": "d4", "type": "line", "start": [2.2, 2.2], "end": [2.2, -0.4]},
            {"name": "d5", "type": "line", "start": [2.2, -0.4], "end": [0.0, -2.1]},
        ]
    elif direction == "down":
        entities = [
            {"name": "d1", "type": "line", "start": [0.0, 2.1], "end": [2.2, 0.4]},
            {"name": "d2", "type": "line", "start": [2.2, 0.4], "end": [2.2, -2.2]},
            {"name": "d3", "type": "line", "start": [2.2, -2.2], "end": [-2.2, -2.2]},
            {"name": "d4", "type": "line", "start": [-2.2, -2.2], "end": [-2.2, 0.4]},
            {"name": "d5", "type": "line", "start": [-2.2, 0.4], "end": [0.0, 2.1]},
        ]
    elif direction == "left":
        entities = [
            {"name": "d1", "type": "line", "start": [2.1, 0.0], "end": [0.4, 2.2]},
            {"name": "d2", "type": "line", "start": [0.4, 2.2], "end": [-2.2, 2.2]},
            {"name": "d3", "type": "line", "start": [-2.2, 2.2], "end": [-2.2, -2.2]},
            {"name": "d4", "type": "line", "start": [-2.2, -2.2], "end": [0.4, -2.2]},
            {"name": "d5", "type": "line", "start": [0.4, -2.2], "end": [2.1, 0.0]},
        ]
    else:
        entities = [
            {"name": "d1", "type": "line", "start": [-2.1, 0.0], "end": [-0.4, -2.2]},
            {"name": "d2", "type": "line", "start": [-0.4, -2.2], "end": [2.2, -2.2]},
            {"name": "d3", "type": "line", "start": [2.2, -2.2], "end": [2.2, 2.2]},
            {"name": "d4", "type": "line", "start": [2.2, 2.2], "end": [-0.4, 2.2]},
            {"name": "d5", "type": "line", "start": [-0.4, 2.2], "end": [-2.1, 0.0]},
        ]
    return [
        {"op": "sketch", "label": "dpk_sk", "plane": "XY", "offset": z_base, "entities": entities},
        {
            "op": "extrude",
            "label": "dpk_body",
            "sketch": "dpk_sk",
            "mode": "add",
            "direction": "positive",
            "depth": depth,
        },
    ]


def v6_recolor_op() -> dict[str, Any]:
    """Full optical material suite for PS5 DualSense V6."""
    return {
        "op": "recolor_assembly",
        "palette": {
            "v6_white": [0.93, 0.95, 0.98],
            "v6_piano": [0.055, 0.060, 0.075],
            "v6_matte": [0.16, 0.175, 0.21],
            "v6_glass": [0.42, 0.46, 0.54],
            "v6_iceblue": [0.05, 0.62, 1.00],
        },
        "families": {
            "v6_white": ["white_shell"],
            "v6_piano": ["black_core", "btn_ps", "btn_mute"],
            "v6_matte": [
                "touchpad",
                "stick_l",
                "stick_r",
                "l1_bumper",
                "r1_bumper",
                "l2_trigger",
                "r2_trigger",
            ],
            "v6_glass": [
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
            ],
            "v6_iceblue": ["lightbar_l", "lightbar_r"],
        },
        "materials": {
            "v6_white": "satin",
            "v6_piano": "piano_black",
            "v6_matte": "matte",
            "v6_glass": "translucent",
            "v6_iceblue": "emissive",
        },
    }


def v6_clearance_pairs() -> list[dict[str, Any]]:
    """A2 zero-interference + zero-floating paired clearance matrix for V6 assembly."""
    front_keys = [k for k, _, _ in V6_FRONT_KEY_CENTERS]
    pairs: list[dict[str, Any]] = [
        {"a": k, "b": "white_shell", "min_ok_mm": 0.10, "max_ok_mm": 0.60} for k in front_keys
    ]
    pairs.extend(
        [
            {"a": "l1_bumper", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 0.90},
            {"a": "r1_bumper", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 0.90},
            {"a": "l2_trigger", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "r2_trigger", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 1.20},
            {"a": "touchpad", "b": "white_shell", "min_ok_mm": 0.20, "max_ok_mm": 1.60},
            {"a": "lightbar_l", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 0.90},
            {"a": "lightbar_r", "b": "white_shell", "min_ok_mm": 0.15, "max_ok_mm": 0.90},
            {"a": "lightbar_l", "b": "touchpad", "min_ok_mm": 0.15, "max_ok_mm": 0.70},
            {"a": "lightbar_r", "b": "touchpad", "min_ok_mm": 0.15, "max_ok_mm": 0.70},
            {"a": "stick_l", "b": "white_shell", "min_ok_mm": 0.30, "max_ok_mm": 1.20},
            {"a": "stick_r", "b": "white_shell", "min_ok_mm": 0.30, "max_ok_mm": 1.20},
            {"a": "btn_ps", "b": "black_core", "min_ok_mm": 0.15, "max_ok_mm": 0.80},
            {"a": "btn_mute", "b": "black_core", "min_ok_mm": 0.15, "max_ok_mm": 0.80},
            {"a": "black_core", "b": "white_shell", "min_ok_mm": 0.10, "max_ok_mm": 1.60},
        ]
    )
    return pairs


def v6_focused_views() -> dict[str, dict[str, Any]]:
    """5 focused shaded_with_reflection camera presets for V6 visual audit."""
    return {
        "iso": {
            "view": "isometric",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1440,
            "height_px": 1200,
            "focus_box_mm": [[-82.0, -62.0, -44.0], [82.0, 50.0, 30.0]],
            "padding_ratio": 0.08,
        },
        "front": {
            "view": "top",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1440,
            "height_px": 1200,
            "focus_box_mm": [[-82.0, -62.0, -44.0], [82.0, 50.0, 30.0]],
            "padding_ratio": 0.08,
        },
        "right": {
            "view": "right",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1440,
            "height_px": 1200,
            "focus_box_mm": [[-82.0, -62.0, -44.0], [82.0, 50.0, 30.0]],
            "padding_ratio": 0.08,
        },
        "action_dpad": {
            "view": "top",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1440,
            "height_px": 1200,
            "focus_box_mm": [[-52.0, -14.0, 4.0], [52.0, 32.0, 28.0]],
            "padding_ratio": 0.08,
        },
        "grip_shoulder": {
            "view": "isometric",
            "fit": "tight",
            "display_style": "shaded_with_reflection",
            "width_px": 1440,
            "height_px": 1200,
            "focus_box_mm": [[24.0, -62.0, -42.0], [82.0, 48.0, 22.0]],
            "padding_ratio": 0.08,
        },
    }


def all_v6_part_plans() -> dict[str, list[list[dict[str, Any]]]]:
    """Return offline-validatable part plans for all 23 V6 parts."""
    return {
        "white_shell": [
            v6_white_shell_quilt_ops(),
            v6_white_shell_mirror_merge_ops(),
            v6_white_shell_solidify_ops(),
            v6_white_shell_carve_ops(),
        ],
        "black_core": [
            v6_black_core_quilt_ops(),
            v6_black_core_mirror_merge_ops(),
            v6_black_core_solidify_ops(),
            v6_black_core_finish_ops(),
        ],
        "l1_bumper": [v6_curved_bumper_ops(-1)],
        "r1_bumper": [v6_curved_bumper_ops(1)],
        "l2_trigger": [v6_curved_trigger_ops(-1)],
        "r2_trigger": [v6_curved_trigger_ops(1)],
        "touchpad": [v6_touchpad_ops()],
        "lightbar_l": [v6_lightbar_ops(-1)],
        "lightbar_r": [v6_lightbar_ops(1)],
        "stick_l": [v6_thumbstick_ops(-21.0, -7.5)],
        "stick_r": [v6_thumbstick_ops(21.0, -7.5)],
        "btn_tri": [v5_action_button_ops(0.0, 0.0, 1.45, "tri")],
        "btn_cir": [v5_action_button_ops(0.0, 0.0, 1.45, "cir")],
        "btn_crs": [v5_action_button_ops(0.0, 0.0, 1.45, "crs")],
        "btn_sqr": [v5_action_button_ops(0.0, 0.0, 1.45, "sqr")],
        "dpad_up": [v6_local_dpad_cap_ops("up")],
        "dpad_down": [v6_local_dpad_cap_ops("down")],
        "dpad_left": [v6_local_dpad_cap_ops("left")],
        "dpad_right": [v6_local_dpad_cap_ops("right")],
        "btn_create": [v5_pill_key_ops(0.0, 0.0, 5.2, 2.2, -2.5, 1.35, vertical=True)],
        "btn_options": [v5_pill_key_ops(0.0, 0.0, 5.2, 2.2, -2.5, 1.35, vertical=True)],
        "btn_ps": [v5_pill_key_ops(0.0, -8.5, 7.0, 4.6, 11.2, 16.0, vertical=False)],
        "btn_mute": [v5_pill_key_ops(0.0, -13.6, 5.2, 1.6, 11.2, 15.6, vertical=False)],
    }
