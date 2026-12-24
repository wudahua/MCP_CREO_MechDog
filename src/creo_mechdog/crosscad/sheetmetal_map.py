"""C1 sheet metal: prove references against a rectangular blank before submission."""

from __future__ import annotations

import math
from typing import Any

from .units import is_finite_number, is_positive_number, is_vec3, m_to_mm, pt3_m_to_mm

SHEET_NODES = frozenset({"sheet_metal", "sketched_bend", "edge_flange"})
TEMPLATE = "mmns_part_sheetmetal_abs.prt"
Node = dict[str, Any]


class SheetGap(ValueError):
    def __init__(self, node: Node, message: str, hint: str):
        super().__init__(message)
        self.node = node
        self.hint = hint


def _only(node: Node, obj: Node, fields: set[str]) -> None:
    extra = set(obj) - fields
    if extra:
        raise SheetGap(
            node,
            f"Unsupported {node['type']} option(s): {sorted(extra)}.",
            "Remove these options or use a reviewed native sheet metal plan.",
        )


def _profile(sk: Node, z: float) -> list[Node]:
    _only(sk, sk, {"id", "type", "frame", "profile"})
    frame = sk.get("frame", {})
    if (
        frame.get("xdir") != [1, 0, 0]
        or frame.get("ydir") != [0, 1, 0]
        or frame.get("origin") != [0, 0, z]
    ):
        raise SheetGap(
            sk, "Unsupported sheet sketch frame.", f"Use world XY at [0,0,{z}] m with +X/+Y axes."
        )
    _only(sk, frame, {"origin", "xdir", "ydir"})
    for p in sk["profile"]:
        fields = (
            {"cx", "cy", "width", "height"}
            if p["kind"] == "rectangle"
            else {"x1", "y1", "x2", "y2"}
        )
        _only(sk, p, fields | {"kind", "construction"})
        if p.get("construction", False) is not False or any(
            not is_finite_number(p.get(k, 0)) for k in fields
        ):
            raise SheetGap(
                sk, "Invalid or construction geometry.", "Supply finite drawing geometry."
            )
    return sk["profile"]


def _blank(sk: Node) -> tuple[float, float, float, float]:
    profile = _profile(sk, 0)
    if len(profile) == 1 and profile[0]["kind"] == "rectangle":
        p = profile[0]
        x, y = p.get("cx", 0), p.get("cy", 0)
        a, b = p["width"] / 2, p["height"] / 2
        return x - a, y - b, x + a, y + b
    if len(profile) == 4 and all(p["kind"] == "line" for p in profile):
        starts = [(p["x1"], p["y1"]) for p in profile]
        xs, ys = zip(*starts)
        if (
            len(set(xs)) == len(set(ys)) == 2
            and len(set(starts)) == 4
            and all(
                (p["x2"], p["y2"]) == end and (p["x1"] == end[0] or p["y1"] == end[1])
                for p, end in zip(profile, starts[1:] + starts[:1])
            )
        ):
            return min(xs), min(ys), max(xs), max(ys)
    raise SheetGap(
        sk,
        "Unsupported first wall contour.",
        "Use one XY rectangle or four ordered axis-aligned lines.",
    )


def _near(node: Node, anchor: Any) -> list[float]:
    if not isinstance(anchor, dict) or not is_vec3(anchor.get("near")):
        raise SheetGap(node, "Missing sheet anchor.", "Supply one resolved near point in meters.")
    _only(node, anchor, {"near", "origin_anchor_verified", "anchor_unresolved"})
    if anchor.get("anchor_unresolved", False) is not False:
        raise SheetGap(node, "Invalid anchor flag.", "Supply a resolved edge or face sample.")
    return anchor["near"]


def lower_sheet(nodes: list[Node], warnings: list[Node]) -> tuple[list[Node], dict[str, list[str]]]:
    types = [n["type"] for n in nodes]
    if types not in (
        ["sketch", "sheet_metal"],
        ["sketch", "sheet_metal", "edge_flange"],
        ["sketch", "sheet_metal", "sketch", "sketched_bend"],
    ):
        raise SheetGap(
            next(n for n in nodes if n["type"] in SHEET_NODES),
            "Unsupported sheet feature sequence.",
            "Start with sketch + sheet_metal, then at most one edge_flange or sketch + sketched_bend.",
        )
    sk, wall = nodes[:2]
    _only(wall, wall, {"type", "id", "sketch", "thickness", "radius", "bend_radius", "k_factor"})
    if (
        wall["sketch"] != sk["id"]
        or len(wall["id"]) > 25
        or wall["id"] + "_sk" in {n["id"] for n in nodes[2:]}
    ):
        raise SheetGap(
            wall,
            "Invalid wall reference or internal sketch label.",
            "Reference the preceding sketch and reserve <wall>_sk (wall id <=25 chars).",
        )
    x0, y0, x1, y1 = _blank(sk)
    t = wall["thickness"]
    if not all(math.isfinite(v) and abs(v) <= 1000 for v in (x0, y0, x1, y1)) or not (
        0 < t < min(x1 - x0, y1 - y0)
    ):
        raise SheetGap(
            wall,
            "Invalid blank dimensions.",
            "Keep XY within +/-1000 m and gauge below both in-plane dimensions.",
        )
    if "radius" in wall and "bend_radius" in wall:
        raise SheetGap(wall, "Conflicting bend radii.", "Specify only bend_radius.")
    default_r = wall.get("bend_radius", wall.get("radius", t))
    k = wall.get("k_factor", 1 / math.pi)
    if not is_positive_number(default_r) or default_r > 1000 or k > 2 / math.pi:
        raise SheetGap(
            wall, "Radius or K-factor outside native range.", "Use radius > 0 and 0 < K <= 2/pi."
        )
    ops = [
        dict(
            op="sheetmetal_planar_wall",
            label=wall["id"],
            plane="XY",
            origin=[m_to_mm(x0), m_to_mm(y0)],
            length=m_to_mm(x1 - x0),
            width=m_to_mm(y1 - y0),
            thickness=m_to_mm(t),
        )
    ]
    labels = {n["id"]: [n["id"]] for n in nodes}
    labels[sk["id"]] = [wall["id"] + "_sk"]
    warnings.append(
        dict(
            node_id=wall["id"],
            code="SHEET_METAL_FLAT_LENGTH_NOT_EQUIVALENT",
            message="Flat-pattern length may differ across kernels (K-factor and bend deduction). Verify developed length independently.",
            flat_length_equivalence_guaranteed=False,
            y_factor=k * math.pi / 2,
        )
    )
    if len(nodes) == 2:
        return ops, labels
    n = nodes[-1]
    flange = n["type"] == "edge_flange"
    fields = {"length", "edge", "edges"} if flange else {"sketch", "fixed"}
    _only(n, n, fields | {"type", "id", "angle", "radius", "bend_radius"})
    angle = n.get("angle", math.pi / 2)
    r = n.get("radius", n.get("bend_radius", default_r))
    if (
        ("radius" in n and "bend_radius" in n)
        or not is_positive_number(r)
        or r > 1000
        or angle != math.pi / 2
    ):
        raise SheetGap(
            n,
            "Unsupported bend angle or radius.",
            "Use pi/2 radians and one positive inside radius.",
        )
    common = dict(label=n["id"], radius=m_to_mm(r), y_factor=k * math.pi / 2)
    if flange:
        edges = n.get("edges", [n.get("edge")])
        if ("edge" in n and "edges" in n) or not isinstance(edges, list) or len(edges) != 1:
            raise SheetGap(n, "Ambiguous flange selection.", "Use edge or a single entry in edges.")
        x, y, z = _near(n, edges[0])
        if not is_positive_number(n.get("length")) or not r + t < n["length"] <= 1000:
            raise SheetGap(
                n, "Invalid flange length.", "Use outer height greater than radius + thickness."
            )
        if x in (x0, x1) and y0 < y < y1:
            points = [[x, y0, z], [x, y1, z]]
        elif y in (y0, y1) and x0 < x < x1:
            points = [[x0, y, z], [x1, y, z]]
        else:
            points = []
        if not points or z not in (0, t):
            raise SheetGap(
                n,
                "Anchor does not identify one straight wall edge.",
                "Sample inside a perimeter edge at z=0 or thickness.",
            )
        edge = dict(
            kind="edge_geometry", endpoints_mm=[pt3_m_to_mm(p) for p in points], tolerance_mm=1e-6
        )
        ops.append(
            dict(op="sheetmetal_flange", edge=edge, height=m_to_mm(n["length"]), angle=90, **common)
        )
    else:
        line = nodes[2]
        profile = _profile(line, t)
        if n["sketch"] != line["id"] or len(profile) != 1 or profile[0]["kind"] != "line":
            raise SheetGap(
                n, "Unsupported bend sketch.", "Reference one through-going straight line."
            )
        p = profile[0]
        u = p["x1"]
        if p["x2"] != u or p["y1"] != y0 or p["y2"] != y1 or not x0 + r + t < u < x1 - r - t:
            raise SheetGap(
                n,
                "Bend line does not span the blank with clearance.",
                "Draw a +Y line from min Y to max Y away from both ends.",
            )
        x, y, z = _near(n, n.get("fixed"))
        if z != t or not (x0 < x < x1 and y0 < y < y1) or abs(x - u) <= r + t:
            raise SheetGap(
                n, "Ambiguous fixed face.", "Sample inside the top face away from the bend zone."
            )
        ops.append(
            dict(
                op="sketch",
                label=line["id"],
                plane=dict(origin=[0, 0, m_to_mm(t)], u_axis=[1, 0, 0], v_axis=[0, 1, 0]),
                entities=[
                    dict(
                        type="line",
                        name="e1",
                        start=[m_to_mm(u), m_to_mm(y0)],
                        end=[m_to_mm(u), m_to_mm(y1)],
                    )
                ],
            )
        )
        ops.append(
            dict(
                op="sheetmetal_bend",
                sketch=line["id"],
                angle_deg=90,
                fixed_side="one" if x < u else "two",
                **common,
            )
        )
    return ops, labels
