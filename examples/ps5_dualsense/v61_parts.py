"""FEAT-284. V6.1 finishing passes, in mm in each component's local frame."""

from copy import deepcopy

from examples.ps5_dualsense.v6_parts import (
    V6_FRONT_KEY_CENTERS,
    all_v6_part_plans,
    v6_focused_views,
    v6_recolor_op,
    v6_white_shell_normal_pockets_ops,
)


def rounded(label, radius, **criteria):
    return {
        "op": "round",
        "label": label,
        "size": radius,
        "references": [{"edge": {"kind": "edge_filter", **criteria}}],
    }


def grip_round():
    return rounded("grip_blend", 4.5, length_range_mm=[40.1, 40.5], expected_count=2)


def shell_finish_stages(frames):
    """After A1, cut pockets before rounding the grip return toward the shoulders."""
    # The two seed edges expand to three tangent edges per side on this revision.
    return [
        v6_white_shell_normal_pockets_ops(frames),
        [
            rounded(
                "root_return",
                1.2,
                length_range_mm=[25.18, 25.32],
                propagate_tangent_chain=True,
                expected_count=6,
            )
        ],
    ]


def icon_finish():
    return {
        "op": "recolor_part",
        "assignments": [
            {"target": {"kind": "part"}, "rgb": [0.11, 0.15, 0.22], "material": "satin"},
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
                "rgb": [0.92, 0.98, 1.0],
                "material": "emissive",
            },
        ],
    }


def refine_button(ops, symbol):
    # Tangent shoulder and a flatter crown for a continuous, shallow engraving.
    profile = ops[0]["entities"]
    profile[2]["end"] = [3.15, 0.95]
    profile[3]["control_points"] = [[3.15, 0.95], [3.15, 1.88], [2.76, 1.90], [0, 1.90]]
    ops[-1]["depth"] = 0.79
    lines = ops[-2]["entities"]
    if symbol == "crs":
        a, b = 1.65, 1.23
        t = a - b
        points = [
            [0, t],
            [-b, a],
            [-a, b],
            [-t, 0],
            [-a, -b],
            [-b, -a],
            [0, -t],
            [b, -a],
            [a, -b],
            [t, 0],
            [a, b],
            [b, a],
        ]
        for i, line in enumerate(lines):
            line.update(start=points[i], end=points[(i + 1) % len(points)])
    else:
        inner = deepcopy(lines)
        for loop, scale in [(lines, 1.17), (inner, 0.76)]:
            for entity in loop:
                if loop is inner:
                    entity["name"] += "i"
                if "radius" in entity:
                    entity["radius"] *= scale
                else:
                    for key in ("start", "end"):
                        entity[key] = [v * scale for v in entity[key]]
        lines.extend(inner)


def all_v61_part_plans():
    """Run the returned stages, then use shell_finish_stages with the measured frames."""
    plans = all_v6_part_plans()
    plans["white_shell"].insert(3, [grip_round()])
    for name, stages in plans.items():
        if name.endswith(("_trigger", "_bumper")):
            stages[0].append(
                rounded("shoulder_roll", 1.35, length_range_mm=[1, 30], expected_count=12)
            )
        elif name in ("btn_tri", "btn_cir", "btn_crs", "btn_sqr"):
            refine_button(stages[0], name[4:])
            stages.append([icon_finish()])
        elif name.startswith("dpad_"):
            stages[0].append(rounded("cap_roll", 0.45, z_range_mm=[1.39, 1.41], expected_count=5))
        elif name.startswith("btn_"):
            z = stages[0][0]["offset"] + stages[0][1]["depth"]
            stages[0].append(rounded("pill_roll", 0.30, z_range_mm=[z - 0.01, z + 0.01]))
    return plans


def v61_recolor_op():
    op = v6_recolor_op()
    icons = {name for name, _, _ in V6_FRONT_KEY_CENTERS[:4]}
    op["families"]["v6_glass"] = [k for k in op["families"]["v6_glass"] if k not in icons]
    return op


def v61_focused_views():
    views = v6_focused_views()
    views["icons"] = views.pop("action_dpad")
    views["icons"]["focus_box_mm"] = [[27, -4, 10], [51, 20, 23]]
    views["grip_shoulder"]["focus_box_mm"] = [[32, -28, -20], [76, 47, 22]]
    # Fit the isometric silhouette, excluding empty corners of the 3D box.
    views["iso"]["focus_box_mm"] = [[-71, -56, -42], [71, 34, 21]]
    for options in views.values():
        options.update(width_px=1920, height_px=1080)
    return views


def assembly_ops(parts, frames):
    """Place each key using the same frame that cut its pocket."""
    names = [name for name, _, _ in V6_FRONT_KEY_CENTERS]
    poses = dict(zip(names, frames, strict=True))
    ops = []
    for name, model_id in parts.items():
        op = {
            "op": "assemble_component",
            "label": name,
            "source_model_id": model_id,
            "placement": "fixed",
        }
        if name in poses:
            frame = poses[name]
            if not frame["hit"]:
                raise ValueError(f"Missing shell intersection for {name}")
            op.update(
                rotation_matrix=[frame["tangent_u"], frame["tangent_v"], frame["normal"]],
                translation=frame["point_mm"],
            )
        ops.append(op)
    return ops


def assembly_stages(parts, frames):
    """Color the complete 19-component checkpoint before inserting the engraved caps."""
    ops = assembly_ops(parts, frames)
    icons = {name for name, _, _ in V6_FRONT_KEY_CENTERS[:4]}
    return [
        [op for op in ops if op["label"] not in icons],
        [v61_recolor_op()],
        [op for op in ops if op["label"] in icons],
    ]
