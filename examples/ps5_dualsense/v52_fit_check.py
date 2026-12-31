"""Build V5.2 on disposable copies of the V5.1 pre-pocket shell and finished core.

Run python -m examples.ps5_dualsense.v52_fit_check SHELL_ID CORE_ID.
Use managed copies from creo_adopt_file. The shell must end immediately after
white_shell_dual_tone_carve_ops. Its revision is advanced by the ten cuts.
"""

import argparse
import json
import math
import time
from pathlib import Path

from creo_mechdog import generic_bridge as g
from examples.ps5_dualsense.v5_parts import (
    _stadium_entities,
    all_v5_part_plans,
    v5_action_button_ops,
    v5_pill_key_ops,
)

plans = all_v5_part_plans()


def job(ops, prev=None, **kw):
    a = g.submit(
        ops,
        model_id=prev["model_id"] if prev else None,
        expected_revision=prev["revision"] if prev else None,
        skip_preview=True,
        **kw,
    )
    print(a["job_id"], flush=True)
    while True:
        r = g.bridge.get_job(a["job_id"], "compact")
        if r["status"] in g._MASS_PROPERTIES_TERMINAL:
            break
        time.sleep(0.5)
    if r["status"] != "succeeded":
        raise RuntimeError(r.get("message"))
    r = g.bridge.read_json(g.bridge.job_path(a["job_id"]) / "job.json")
    if not kw.get("readonly") and not r["result"].get("saved_file_reloaded_and_verified"):
        raise RuntimeError("missing reload verification")
    return r


centers = [
    (39, 14.2),
    (45.2, 8),
    (39, 1.8),
    (32.8, 8),
    (-39, 13.2),
    (-39, 2.8),
    (-44.2, 8),
    (-33.8, 8),
    (-32, 24),
    (32, 24),
]
queries = [dict(origin=[x, y, 45], direction=[0, 0, -1]) for x, y in centers] + [
    dict(origin=[x, 55, 8], direction=[0, -1, 0]) for x in (-45, 45)
]
keys = list(plans)[11:21]


def caps(i):
    if i < 4:
        return v5_action_button_ops(0, 0, 1.45, keys[i][4:])
    if i >= 8:
        return v5_pill_key_ops(0, 0, 5.2, 2.2, -2.5, 1.35, True)
    ops = plans[keys[i]][0][:2]
    ops[0]["offset"] = -2.5
    ops[1]["depth"] = 3.9
    for e in ops[0]["entities"]:
        for k in ("start", "end", "center"):
            if k in e:
                e[k] = [a - b for a, b in zip(e[k], centers[i])]
    return ops


def pockets(frames):
    ops = plans["white_shell"][3][:6]
    for i, (key, f) in enumerate(zip(keys, frames)):
        u, v, n = f["tangent_u"], f["tangent_v"], f["normal"]
        plane = dict(origin=[p + 4 * a for p, a in zip(f["point_mm"], n)], u_axis=u, v_axis=v)
        if i < 4:
            entities = [dict(type="circle", name="bore", center=[0, 0], radius=3.45)]
        elif i < 8:
            x, y = (2.5, 2.6) if i < 6 else (2.6, 2.5)
            corners = [[-x, -y], [x, -y], [x, y], [-x, y]]
            entities = [
                dict(type="line", name=f"wall{k}", start=a, end=b)
                for k, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1]))
            ]
        else:
            entities = _stadium_entities("seat", 0, 0, 5.8, 2.8, True)
        ops.extend(
            [
                dict(op="sketch", label=key + "_sk", plane=plane, entities=entities),
                dict(
                    op="extrude",
                    label=key + "_seat",
                    sketch=key + "_sk",
                    mode="cut",
                    direction="negative",
                    depth=8.2 if i < 4 else 7,
                ),
            ]
        )
    return ops


def assembly(parts, frames, shifts):
    ops = []
    for name in plans:
        op = dict(
            op="assemble_component", label=name, source_model_id=parts[name], placement="fixed"
        )
        if name in keys:
            f = frames[keys.index(name)]
            op.update(
                rotation_matrix=[f["tangent_u"], f["tangent_v"], f["normal"]],
                translation=f["point_mm"],
            )
        if name in shifts:
            op.update(translation=shifts[name])
        ops.append(op)
    return ops


def color():
    palette = dict(
        shell=[0.92, 0.94, 0.98],
        dark=[0.065, 0.07, 0.09],
        glass=[0.38, 0.43, 0.5],
        light=[0.02, 0.54, 1],
        pad=[0.19, 0.21, 0.26],
    )
    families = dict(
        shell=["white_shell"], glass=keys, light=["lightbar_l", "lightbar_r"], pad=["touchpad"]
    )
    families["dark"] = [name for name in plans if name not in sum(families.values(), [])]
    return dict(
        op="recolor_assembly",
        palette=palette,
        families=families,
        materials=dict(
            shell="matte", dark="piano_black", glass="translucent", pad="matte", light="matte"
        ),
    )


shoulders = list(plans)[2:6]
pairs = [dict(a=k, b="white_shell", min_ok_mm=0.1, max_ok_mm=0.6) for k in keys + shoulders]
views = dict(
    iso=("isometric", [[-54, -43, -49], [58, 45, 1]]),
    action=("top", [[26, -4, 8], [53, 22, 24]]),
    dpad=("top", [[-52, -4, 8], [-26, 22, 24]]),
)


def export_view(r, view, box):
    options = dict(
        view=view,
        fit="tight",
        display_style="shaded_with_reflection",
        width_px=1440,
        height_px=1200,
        focus_box_mm=box,
        padding_ratio=0.08,
    )
    if view == "top":
        # Look towards the crown so that key travel projects nearly normal to the image.
        angle = math.radians(20 if box[0][0] > 0 else -20)
        c, s = math.cos(angle), math.sin(angle)
        options["view_matrix"] = [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    return job([dict(op="export", format="jpeg", jpeg_options=options)], r, readonly=True)


def verify(matrix):
    if matrix["method"] != "pro_fit_exact" or matrix["interference_count"] != 0:
        raise ValueError("exact zero interference required")
    if len(matrix["clearances"]) != len(pairs):
        raise ValueError("incomplete coverage")
    for row, pair in zip(matrix["clearances"], pairs, strict=True):
        d = row["min_distance_mm"]
        if (
            (row["a"], row["b"]) != (pair["a"], pair["b"])
            or row["clearance_status"] != "ok"
            or not 0.1 <= d <= 0.6
        ):
            raise ValueError(row)
        if not math.isclose(math.dist(row["point_a_mm"], row["point_b_mm"]), d, abs_tol=0.01):
            raise ValueError("nearest points do not match distance")


def run(shell_id, core_id):
    shell = g.model_info(shell_id)
    for part in (shell, g.model_info(core_id)):
        if not part["inspection_summary"].get("has_solid"):
            raise ValueError("Supply solid shell and core copies, not intermediate quilts.")
    reading = g.inspect_surface_quality(shell_id, queries=queries)
    frames = reading["evaluations"]
    if (
        len(frames) != 12
        or not all(f["hit"] for f in frames)
        or g.model_info(shell_id)["revision"] != shell["revision"]
    ):
        raise ValueError(reading)
    cut = job(pockets(frames), shell)
    parts = {"white_shell": cut["model_id"], "black_core": core_id}
    for name in list(plans)[2:]:
        ops = caps(keys.index(name)) if name in keys else plans[name][0]
        parts[name] = job(ops)["model_id"]
    # Measured V5 shoulder gaps of 1.30 and 2.00 mm. Move both pairs inward.
    # Clear the inner core at the lower trigger hooks.
    shifts = dict(zip(shoulders, [[1, 0, 0], [-1, 0, 0], [1.5, 2, 0.55], [-1.5, 2, 0.55]]))
    asm = job(assembly(parts, frames, shifts), model_type="assembly")
    colored = job([color()], asm)
    matrix = g.check_interference(asm["model_id"], pairs=pairs)
    verify(matrix)
    photos = {}
    for name, args in views.items():
        photo = export_view(colored, *args)
        preview = photo["result"]["operations"][0]["preview"]
        if (
            not preview["focus_applied"]
            or not preview["view_restored"]
            or not preview["display_style_applied"]
        ):
            raise ValueError(preview)
        photos[name] = dict(job_id=photo["job_id"], preview=preview)
    if g.model_info(asm["model_id"])["revision"] != colored["revision"]:
        raise ValueError("read-only inspection changed revision")
    report = dict(
        surface=reading,
        parts=parts,
        assembly=asm["job_id"],
        recolor=colored["job_id"],
        matrix=matrix,
        photos=photos,
    )
    path = Path("build") / f"v52_{asm['model_id']}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf8")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shell_id")
    parser.add_argument("core_id")
    args = parser.parse_args()
    print(run(args.shell_id, args.core_id))
