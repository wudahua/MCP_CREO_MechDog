"""FEAT-271 V3.1 operations on independent native copies of the V2 white shell."""

import math


def sketch(label, entities, z=0, plane="XY"):
    for i, e in enumerate(entities):
        e["name"] = "e" + str(i)
    return dict(
        op="sketch",
        label=label,
        plane=plane,
        offset=z,
        entities=entities,
        dimensioning="coordinates",
    )


def lines(pts):
    return [dict(type="line", start=pts[i - 1], end=pt) for i, pt in enumerate(pts)]


def extr(label, sk, d, dr="positive", mode="add"):
    return dict(op="extrude", label=label, sketch=sk, direction=dr, mode=mode, depth=d)


def circ(x, y, r):
    return dict(type="circle", center=[x, y], radius=r)


def split(up):
    s = 0.15 if up else -0.15
    a = [(24, 1.5), (44, -4), (60, -18), (72, -32), (80, -36), (90, -36)]
    pts = [[-x, z + s] for x, z in reversed(a)] + [[x, z + s] for x, z in a]
    pts.extend([[90, -65 if up else 48], [-90, -65 if up else 48]])
    return [sketch("seam", lines(pts), 0, "XZ"), extr("parting", "seam", 180, "symmetric", "cut")]


def ringops():
    return [
        sketch("rings", [circ(x, -9.9, 13.5) for x in [-21, 21]], 5),
        extr("craters", "rings", 16.5),
        sketch("bores", [circ(x, -9.9, 9.5) for x in [-21, 21]], 21.5),
        extr("openings", "bores", 22, "negative", "cut"),
    ]


def wedge():
    t = math.tan(math.radians(12))
    return [
        sketch(
            "bed",
            lines([[4, 2.3], [40.4, 2.3], [40.4, 25.6 - 40.4 * t], [4, 25.6 - 4 * t]]),
            0,
            "YZ",
        ),
        dict(extr("saddle", "bed", 64, "symmetric"), new_body=True),
    ]


def keyframe():
    ax = dict(kind="datum_axis_feature", label="swivel")
    return [
        dict(
            op="datum_axis",
            label="swivel",
            references=[dict(kind="datum_plane", axis=a) for a in "xz"],
        )
    ] + [
        dict(
            op="datum_plane",
            label=l,
            reference=dict(kind="datum_plane", axis="z"),
            axis=ax,
            angle=a,
        )
        for l, a in [("right_deck", 42), ("left_deck", -42)]
    ]


def controls():
    # Creo 10: the XZ datum intersection points along -Y. Match the actual normals,
    # so the +X keys use the negative rotation. The local horizontal is global Y.
    def frame(name):
        return dict(reference=dict(kind="datum_feature", label=name), u_axis=[0, 1, 0])

    cross = [
        [10.5 + y, 30 - x]
        for x, y in [
            (-4, -13),
            (4, -13),
            (4, -4),
            (13, -4),
            (13, 4),
            (4, 4),
            (4, 13),
            (-4, 13),
            (-4, 4),
            (-13, 4),
            (-13, -4),
            (-4, -4),
        ]
    ]
    buttons = [circ(10.5 + y, -30 - x, 3.5) for x, y in [(0, 10), (10, 0), (0, -10), (-10, 0)]]
    return [
        sketch("buttons", buttons, plane=frame("left_deck")),
        extr("actions", "buttons", 72, "positive", "cut"),
        sketch("dpad", lines(cross), plane=frame("right_deck")),
        extr("cross_cut", "dpad", 72, "positive", "cut"),
    ]


def rim(label, radius, selectors, rho=None):
    op = dict(
        op="round",
        label=label,
        radius=radius,
        references=[dict(edge=dict(tolerance_mm=0.005, **s)) for s in selectors],
    )
    if rho:
        op["conic_rho"] = rho
    return op


def corners(w1, w2, h1, h2):
    return [
        dict(
            kind="bbox_slice_edges",
            x_range_mm=[x - 0.03, x + 0.03],
            y_range_mm=[y - 0.03, y + 0.03],
            expected_count=1,
        )
        for w, y in [(w1, h1), (w2, h2)]
        for x in [-w, w]
    ]


def finishcore():
    return [rim("corners", 2.6, corners(32, 32, 4, 40.4))]


def padcorners():
    return [
        rim(
            "padcorners",
            2,
            [
                dict(kind="bbox_slice_edges", x_range_mm=[x - 0.02, x + 0.02], expected_count=1)
                for x in [-26, 26, -31, 31]
            ],
        )
    ]


def bevel():
    return [
        rim(
            "shadow",
            0.35,
            [
                dict(
                    kind="facing_direction_edges",
                    normal_source="any_adjacent_face",
                    direction_mode="undirected",
                    direction=[0, 0.20791169, 0.9781476],
                    angle_tolerance_deg=0.1,
                    expected_count=8,
                )
            ],
            0.4,
        )
    ]


def lip():
    return [
        rim(
            "lip",
            0.65,
            [
                dict(
                    kind="bbox_slice_edges",
                    z_range_mm=[21.49, 21.51],
                    expected_count=8,
                    allow_multiple=True,
                )
            ],
        )
    ]


def saddle_cut(active_bodies):
    """Use the pre-wedge inspection, after removing WALL on the saddle copy."""
    (original,) = [b for b in active_bodies if b["state_name"] == "active"]
    return [
        dict(
            op="boolean_bodies",
            label="seat",
            method="subtract",
            targets=[dict(kind="body", label="saddle")],
            tools=[dict(kind="body", id=original["id"])],
        )
    ]


def pad_center():
    angle = math.radians(12)
    return [0, 22.15, 25.6 - 22.15 * math.tan(angle) + 1.4 / math.cos(angle)]


def contact_passes(report):
    """Check the expected two sampling grids against the independent STEP readback."""
    try:
        bed = report["seat"]["samples"]
        wing = report["wings"]["samples"]
        grid = {(x, y) for x in range(-30, 31, 2) for y in range(6, 40, 2)}
        if len(bed) != len(grid) or {(x, y) for x, y, _ in bed} != grid:
            return False
        if len({(x, y) for x, y, _, _ in wing}) < 200 or not all(
            sum(1 for row in wing if sign * row[0] > 0) >= 100 for sign in (-1, 1)
        ):
            return False
        return (
            all(type(v) in (float, int) and abs(v) < 0.001 for row in bed + wing for v in row[2:])
            and all(
                report[k]["valid"] is True and 0 <= report[k]["relative_error"] < 0.005
                for k in ("lip", "lower", "shadow", "pad")
            )
            and 0.35 <= report["shadow_pad"] <= 0.45
            and report["lip_lower"] > 0
            and report["lip_pad"] > 0
        )
    except (TypeError, ValueError, KeyError, IndexError):
        return False
