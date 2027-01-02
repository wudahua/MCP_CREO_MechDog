"""FEAT-304 DualSense V9.1. All dimensions in mm, front along +Z."""

import math
from copy import deepcopy

from creo_mechdog.parting_helpers import (
    complementary_dual_tone_cut_ops,
    conformal_bay_and_cap_entities,
    rounded_polygon_entities,
)
from creo_mechdog.section_rebuild import (
    align_oblique_sections_3d,
    make_oblique_frame,
    split_section_for_panel_loft,
)
from examples.ps5_dualsense import v6_parts as v6
from examples.ps5_dualsense import v7_parts as v7
from examples.ps5_dualsense import v8_parts as v8

# x, bridge underside, shoulder, mid-plane, upper and lower crown heights
BODY_SECTIONS = [
    (0, -24, 44, 2, 16, 17.5),
    (12, -24, 44, 2, 16, 17.5),
    (28, -23.2, 43.5, 1.8, 17, 17.2),
    (44, -21.8, 36, -0.5, 16.8, 16.5),
    (53, -16, 24, -2.5, 12, 12),
]
CORE = "black_inner_core"
GAP_MM = 0.38
PAD = [[-25.5, -16.5], [25.5, -16.5], [29.8, 13.6], [-29.8, 13.6]]
RADII = [4.5, 4.5, 2.0, 2.0]
PARTING_RIGHT = [
    (26.2, 12),
    (27.3, 4),
    (31.8, -3),
    (33.5, -12),
    (37, -16.5),
    (48, -20),
    (54, -26),
    (59, -39),
    (64, -51),
    (72, -66),
]


def build_v91_oblique_grip_stations():
    """Re-align all six oblique rings after tapering the shoulder and waist."""
    grip = v6.load_reference_geometry()["grip"]
    a, b, c = grip["sections"]
    specs = [
        ("root", [45, 18, 3], a["normal"], a["major_axis_dir"], 16.6, 13.5),
        ("p0", [51, 7.5, -0.3], a["normal"], a["major_axis_dir"], 18.3, 14.6),
        ("p1", [62, -22, -13.6], b["normal"], b["major_axis_dir"], 17.2, 14.1),
        ("p2", c["origin_mm"], c["normal"], c["major_axis_dir"], 12, 10),
        ("p2b", [69.4, -55.4, -35.2], [0.04, -0.78, -0.62], [1, 0, 0], 8.6, 7.4),
        ("p2c", [68.7, -57.1, -36.9], [0.02, -0.72, -0.69], [1, 0, 0], 4.8, 4.1),
    ]
    frames = [make_oblique_frame(o, n, u_hint=u) for _, o, n, u, _, _ in specs]
    sections, report = align_oblique_sections_3d(
        frames, [v6._ellipse_2d(rx, ry, 40) for *_, rx, ry in specs], count=20
    )
    rings = [
        (s[0], f, *split_section_for_panel_loft(sec))
        for s, f, sec in zip(specs, frames, sections, strict=True)
    ]
    return rings, [41, 24.5, 6], grip["tip"]["origin_mm"], report


def v91_quilt_ops():
    """Reuse the established loft graph. Replace every section and both matching guides."""
    ops = v7.v7_white_shell_quilt_ops()
    index = {op["label"]: op for op in ops}
    for i, (x, lo, hi, mid, top, bottom) in enumerate(BODY_SECTIONS):
        for tag, height in (("bt", top), ("bb", -bottom)):
            sk = index[f"w_{tag}_s{i}"]
            sk["offset"] = x
            sk["entities"][0]["control_points"] = v6.bezier_half(lo, hi, mid, height)
    rings, root, tip, _ = build_v91_oblique_grip_stations()
    for tag, frame, top, bot in rings:
        for half, pts in (("gt", top), ("gb", bot)):
            sk = index[f"w_{half}_{tag}"]
            sk["plane"] = frame.to_sketch_plane()
            sk["entities"][0]["through_points"] = pts
    for key, pos in (("pos", 0), ("neg", -1)):
        index[f"w_rail_{key}"]["points"] = [
            [round(x, 4) for x in f.to_world(t[pos])] for _, f, t, _ in rings
        ]
    for key, pt in (("groot", root), ("gtip", tip)):
        index[f"w_{key}_pt"]["points"][0]["position"] = pt
    return ops


def v91_parting_ops():
    half = PARTING_RIGHT
    radii = [3, 12, 12, 10, 8, 12, 18, 30, 35, 3]
    return complementary_dual_tone_cut_ops(
        "tone",
        half + [(-x, y) for x, y in reversed(half)],
        gap_mm=GAP_MM,
        corner_radii=radii + radii[::-1],
        z_top_mm=30,
        z_bottom_mm=-55,
    )


def _shoulder(side, clearance=0.38):
    if side not in (-1, 1):
        raise ValueError("side must be ±1")
    points = [(32.8, 36.8), (41, 34.2), (51.8, 26.5), (49, 34.5), (43, 41.25), (32.8, 48.6)]
    return conformal_bay_and_cap_entities(
        "right" if side == 1 else "left",
        [(side * x, y) for x, y in points],
        corner_radii=[2.4, 19, 2.1, 9, 12, 3.8],
        clearance_mm=clearance,
    )


def _profile(tag, entities, offset, depth, mode="cut"):
    return [
        dict(
            op="sketch",
            label=tag + "_sk",
            plane="XY",
            offset=offset,
            entities=entities,
            dimensioning="coordinates",
        ),
        dict(
            op="extrude",
            label=tag,
            sketch=tag + "_sk",
            direction="negative",
            depth=depth,
            mode=mode,
        ),
    ]


def v91_bumper_ops(side):
    knife = v7.v7_curved_bumper_ops(side)
    knife[0]["entities"][0]["control_points"] = [[24, 12.2], [34, 13], [42, 9], [48, 4.5]]
    return knife[:2] + _profile("b_blank", _shoulder(side)[1], 16, 12.4, "add") + [knife[4]]


def v91_trigger_ops(side):
    knife = v7.v7_curved_trigger_ops(side)
    knife[0]["entities"][0]["control_points"] = [[40.5, 4], [43, -2], [41, -8], [44, -13]]
    return knife[:2] + _profile("t_blank", _shoulder(side, 0.86)[1], 2.8, 14.3, "add") + [knife[4]]


def _pad_bay():
    sk, cut = v8.v8_upper_shell_carve_ops()[:2]
    angle = math.radians(12)
    sk["plane"]["origin"] = [0, 26 + 6 * math.sin(angle), 16 + 6 * math.cos(angle)]
    sk["entities"] = rounded_polygon_entities("rim", PAD, RADII, offset_mm=1.3)
    sk["dimensioning"] = "coordinates"
    cut["depth"] = 24
    return [sk, cut]


def v91_touchpad_ops():
    sk, add = v7.v7_touchpad_ops()
    sk.update(entities=rounded_polygon_entities("pad", PAD, RADII), dimensioning="coordinates")
    # Oversize the blank then shave a shallow convex section along its 12 degree slope.
    sk["plane"]["origin"][2] += 1
    add["depth"] += 1
    knife = v7.v7_curved_bumper_ops(1)
    knife[0]["offset"] = -34
    # Bound the measured 1.43 µm spline solve drift on the transverse knife only.
    knife[0]["geometry_tolerance_mm"] = 0.003
    knife[1]["depth"] = 68
    knife[0]["entities"][0]["control_points"] = [
        [y, 16 - (y - 26) * math.tan(math.radians(12)) + dz]
        for y, dz in ((6, -0.2), (19, 0.65), (32, 0.65), (45, -0.2))
    ]
    return knife[:2] + [sk, add, knife[4]]


def v91_lightbar_ops(side):
    sk, add = v7.v7_lightbar_ops(side)
    sk["plane"]["origin"][2] = 15.6
    points = [
        (side * (25.5 + (y + 16.5) / 7 + dx), y)
        for y, dx in ((-13, 0.32), (-13, 0.88), (11.8, 0.88), (11.8, 0.32))
    ]
    sk["entities"] = rounded_polygon_entities("led", points, 0.22)
    sk["dimensioning"] = "coordinates"
    return [sk, add]


def _core_finish():
    # Leave a continuous rear skin below the battery. Move V8's cradle and audio ports with it.
    pocket = _profile(
        "core_cavity",
        rounded_polygon_entities("cell", [(-39, -9.6), (39, -9.6), (39, 16), (-39, 16)], 1),
        2.2,
        12.4,
    )
    holes = v8.v8_black_chin_finish_ops()[6:]
    return (
        pocket
        + v8.v8_lower_bosses_and_cradle_ops()[-2:]
        + v8.v8_lower_shell_carve_ops()[-2:]
        + _pad_bay()
        + holes
    )


def v91_battery_stop_ops():
    """Rear locating rib behind the new core split, anchored in the lower floor."""
    outline = [(-12, 12.5), (12, 12.5), (12, 14.6), (-12, 14.6)]
    return _profile("cell_stop", rounded_polygon_entities("stop", outline, 0.7), -5.5, 5.5, "add")


def all_v91_part_plans():
    """Append v8_upper_shell_normal_pockets_ops after querying the finished upper shell."""
    plans = v8.all_v8_part_plans()
    del plans["black_chin"]
    # Root geometry moved. Use measured seed lengths from the reloaded solid.
    shoulder = v7.v7_shoulder_round()
    shoulder["size"] = 2.2  # Measured narrowest adjacent span 4.716 mm.
    shoulder["references"][0]["edge"].update(length_range_mm=[23.25, 23.55])
    root = v7.v7_grip_constant_round()
    root["size"] = 4.0
    root["references"][0]["edge"].update(length_range_mm=[38.3, 38.6], expected_count=2)
    master = [
        v91_quilt_ops(),
        v6.v6_white_shell_mirror_merge_ops(),
        v6.v6_white_shell_solidify_ops(),
        [shoulder],
        [root],
    ]
    jacket, core = v91_parting_ops()
    bays = _profile("shoulder", sum((_shoulder(s)[0] for s in (-1, 1)), []), 24, 48)
    plans["upper_shell"] = deepcopy(master) + [
        v8.v8_shell_split_cut_op("upper"),
        v8.v8_upper_cavity_cut_ops(),
        deepcopy(jacket),
        _pad_bay() + deepcopy(bays),
        v8.v8_upper_bosses_ops(),
    ]
    plans["lower_shell"] = deepcopy(master) + [
        v8.v8_shell_split_cut_op("lower"),
        v8.v8_lower_cavity_cut_ops(),
        jacket,
        bays + v8.v8_lower_shell_carve_ops()[2:4],
        v8.v8_lower_bosses_and_cradle_ops()[:-2],
        v91_battery_stop_ops(),
    ]
    plans[CORE] = master + [core, _core_finish()]
    for side, tag in ((-1, "l"), (1, "r")):
        plans[tag + "1_bumper"] = [v91_bumper_ops(side)]
        plans[tag + "2_trigger"] = [v91_trigger_ops(side)]
        plans["lightbar_" + tag] = [v91_lightbar_ops(side)]
    plans["touchpad"] = [v91_touchpad_ops()]
    # Shorten only the hidden skirt. Keep the dish and icon at the original height.
    up = plans["dpad_up"][0]
    up[0]["offset"] = -1.8
    up[1]["depth"] = 3.45
    return plans


def v91_assembly_stages(parts, frames):
    if set(parts) != (set(v8.V8_PART_ORDER) - {"black_chin"}) | {CORE}:
        raise ValueError("all 26 V9.1 parts required")
    legacy = dict(parts)
    legacy["black_chin"] = legacy.pop(CORE)
    stages = v8.v8_assembly_stages(legacy, frames)
    for op in stages[0]:
        if op["label"] == "black_chin":
            op["label"] = CORE
    stages[1][0]["families"]["v8_piano"] = [CORE, "btn_mute"]
    return stages


def v91_clearance_pairs():
    pairs = v8.v8_clearance_pairs()
    for pair in pairs:
        for key in ("a", "b"):
            if pair[key] == "black_chin":
                pair[key] = CORE
        if CORE in pair.values() and "upper_shell" in pair.values():
            pair.update(min_ok_mm=0.30, max_ok_mm=0.45)
    pairs.extend(
        dict(a=CORE, b=b, min_ok_mm=low, max_ok_mm=high)
        for b, low, high in (
            ("lower_shell", 0.30, 0.45),
            ("battery_pack", 0.2, 3.5),
            ("touchpad", 0.2, 1.8),
        )
    )
    return pairs


def v91_focused_views():
    views = v8.v8_focused_views()
    del views["icons"], views["dpad_closeup"]
    views["front"]["focus_box_mm"] = [[-84, -64, -45], [84, 48, 30]]
    views["back"] = dict(views["front"], view="bottom")
    views["touchpad_chin"] = dict(views["front"], focus_box_mm=[[-36, -26, 0], [36, 44, 30]])
    return views
