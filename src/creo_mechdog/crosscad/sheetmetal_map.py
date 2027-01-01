"""C1 sheet metal: prove references against a rectangular blank before submission."""

from __future__ import annotations

import math
from typing import Any

from .units import is_finite_number, is_positive_number, is_vec3, m_to_mm, pt3_m_to_mm

SHEET_NODES = frozenset({"sheet_metal", "sketched_bend", "edge_flange"})
POST_SHEET_ALLOWED_NODES = frozenset(
    {
        "sketch",
        "extrude",
        "hole",
        "fillet",
        "chamfer",
        "linear_pattern",
        "circular_pattern",
        "mirror",
        "datum_plane",
        "datum_axis",
    }
)
TEMPLATE = "mmns_part_sheetmetal_abs.prt"
Node = dict[str, Any]


class SheetGap(ValueError):
    def __init__(self, node: Node, message: str, hint: str):
        super().__init__(message)
        self.node = node
        self.hint = hint


def _only(node: Node, obj: Node, fields: set[str]) -> None:
    extra = {k for k in obj if k not in fields and not (isinstance(k, str) and k.startswith("_"))}
    if extra:
        raise SheetGap(
            node,
            f"Unsupported {node['type']} option(s): {sorted(extra)}.",
            "Remove these options or use a reviewed native sheet metal plan.",
        )


_SKETCH_META_FIELDS = frozenset(
    {
        "id",
        "type",
        "frame",
        "profile",
        "ref",
        "constraints",
        "dimensions",
        "sketch_mode",
        "intent_summary",
    }
)


def _xy_frame_2d(sk: Node, z: float) -> tuple[list[float], list[float], list[float]]:
    frame = sk.get("frame")
    if not isinstance(frame, dict):
        raise SheetGap(
            sk, "Unsupported sheet sketch frame.", f"Use world XY at [0,0,{z}] m with +X/+Y axes."
        )
    _only(sk, frame, {"origin", "xdir", "ydir"})
    origin, xdir, ydir = frame.get("origin"), frame.get("xdir"), frame.get("ydir")
    if not (is_vec3(origin) and is_vec3(xdir) and is_vec3(ydir)):
        raise SheetGap(
            sk, "Unsupported sheet sketch frame.", f"Use world XY at [0,0,{z}] m with +X/+Y axes."
        )
    ox, oy, oz = (float(v) for v in origin)
    xx, xy, xz = (float(v) for v in xdir)
    yx, yy, yz = (float(v) for v in ydir)
    nx = math.sqrt(xx * xx + xy * xy + xz * xz)
    ny = math.sqrt(yx * yx + yy * yy + yz * yz)
    dot_xy = xx * yx + xy * yy + xz * yz
    cz = xx * yy - xy * yx
    cx = xy * yz - xz * yy
    cy = xz * yx - xx * yz
    if (
        abs(oz - z) > 1e-9
        or abs(nx - 1.0) > 1e-6
        or abs(ny - 1.0) > 1e-6
        or abs(dot_xy) > 1e-6
        or abs(cx) > 1e-6
        or abs(cy) > 1e-6
        or abs(cz - 1.0) > 1e-6
    ):
        raise SheetGap(
            sk,
            "Unsupported sheet sketch frame.",
            f"Use a right-handed orthonormal XY plane at z={z} m.",
        )
    return [ox, oy, oz], [xx, xy, xz], [yx, yy, yz]


def _local_to_world_xy(
    u: float, v: float, frame: tuple[list[float], list[float], list[float]]
) -> tuple[float, float]:
    origin, xdir, ydir = frame
    return (
        origin[0] + u * xdir[0] + v * ydir[0],
        origin[1] + u * xdir[1] + v * ydir[1],
    )


def _profile(sk: Node, z: float) -> tuple[list[Node], tuple[list[float], list[float], list[float]]]:
    _only(sk, sk, set(_SKETCH_META_FIELDS))
    frame = _xy_frame_2d(sk, z)
    drawing: list[Node] = []
    for p in sk["profile"]:
        fields = (
            {"cx", "cy", "width", "height"}
            if p["kind"] == "rectangle"
            else {"x1", "y1", "x2", "y2"}
        )
        _only(sk, p, fields | {"kind", "construction", "eid"})
        constr = p.get("construction", False)
        if not isinstance(constr, bool) or any(not is_finite_number(p.get(k, 0)) for k in fields):
            raise SheetGap(
                sk, "Invalid or construction geometry.", "Supply finite drawing geometry."
            )
        if not constr:
            drawing.append(p)
    return drawing, frame


def _blank(sk: Node) -> tuple[float, float, float, float]:
    profile, frame = _profile(sk, 0)
    if len(profile) == 1 and profile[0]["kind"] == "rectangle":
        p = profile[0]
        cx, cy = float(p.get("cx", 0)), float(p.get("cy", 0))
        a, b = float(p["width"]) / 2.0, float(p["height"]) / 2.0
        corners = [
            _local_to_world_xy(cx - a, cy - b, frame),
            _local_to_world_xy(cx + a, cy - b, frame),
            _local_to_world_xy(cx + a, cy + b, frame),
            _local_to_world_xy(cx - a, cy + b, frame),
        ]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        for c1, c2 in zip(corners, corners[1:] + corners[:1]):
            if abs(c1[0] - c2[0]) > 1e-9 and abs(c1[1] - c2[1]) > 1e-9:
                raise SheetGap(
                    sk,
                    "Unsupported first wall contour.",
                    "Use an axis-aligned XY rectangle (in-plane 90-deg multiples allowed).",
                )
        return min(xs), min(ys), max(xs), max(ys)
    if len(profile) == 4 and all(p["kind"] == "line" for p in profile):
        segs = [
            (
                _local_to_world_xy(float(p["x1"]), float(p["y1"]), frame),
                _local_to_world_xy(float(p["x2"]), float(p["y2"]), frame),
            )
            for p in profile
        ]
        horiz: list[tuple[float, float, float]] = []
        vert: list[tuple[float, float, float]] = []
        for (x1, y1), (x2, y2) in segs:
            if abs(y1 - y2) <= 1e-9 and abs(x1 - x2) > 1e-6:
                horiz.append((0.5 * (y1 + y2), min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) <= 1e-9 and abs(y1 - y2) > 1e-6:
                vert.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))
            else:
                raise SheetGap(
                    sk,
                    "Unsupported first wall contour.",
                    "Use one XY rectangle or four axis-aligned lines forming a closed rectangle.",
                )
        if len(horiz) == 2 and len(vert) == 2:
            horiz.sort(key=lambda item: item[0])
            vert.sort(key=lambda item: item[0])
            (y_lo, hx1, hx2), (y_hi, hx3, hx4) = horiz
            (x_lo, vy1, vy2), (x_hi, vy3, vy4) = vert
            if (
                max(abs(hx1 - x_lo), abs(hx3 - x_lo), abs(hx2 - x_hi), abs(hx4 - x_hi)) <= 1e-9
                and max(abs(vy1 - y_lo), abs(vy3 - y_lo), abs(vy2 - y_hi), abs(vy4 - y_hi)) <= 1e-9
                and min(x_hi - x_lo, y_hi - y_lo) > 2e-5
            ):
                return x_lo, y_lo, x_hi, y_hi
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


def split_sheet_prefix(nodes: list[Node]) -> tuple[list[Node], list[Node]]:
    """Split a valid C1 sheet-metal prefix from trailing solid/datum post-forming nodes."""
    types = [n["type"] for n in nodes]
    prefix_len: int | None = None
    if types[:4] == ["sketch", "sheet_metal", "sketch", "sketched_bend"]:
        prefix_len = 4
    elif types[:3] == ["sketch", "sheet_metal", "edge_flange"]:
        prefix_len = 3
    elif types[:2] == ["sketch", "sheet_metal"]:
        prefix_len = 2

    if prefix_len is None:
        raise SheetGap(
            next(n for n in nodes if n["type"] in SHEET_NODES),
            "Unsupported sheet feature sequence.",
            "Start with sketch + sheet_metal, then at most one edge_flange or sketch + sketched_bend.",
        )

    prefix = nodes[:prefix_len]
    post = nodes[prefix_len:]
    for pnode in post:
        ptype = pnode["type"]
        if ptype in SHEET_NODES:
            raise SheetGap(
                pnode,
                "Unsupported sheet feature sequence.",
                "Start with sketch + sheet_metal, then at most one edge_flange or sketch + sketched_bend.",
            )
        if ptype not in POST_SHEET_ALLOWED_NODES:
            raise SheetGap(
                pnode,
                f"Unsupported post-sheet feature {ptype!r}.",
                "Use standard solid/datum post-forming ops (extrude, hole, fillet, chamfer, pattern, mirror).",
            )
    wall = prefix[1]
    if wall["id"] + "_sk" in {n["id"] for n in post}:
        raise SheetGap(
            wall,
            "Invalid wall reference or internal sketch label.",
            "Reference the preceding sketch and reserve <wall>_sk (wall id <=25 chars).",
        )
    return prefix, post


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
    if flange:
        fields.update({"bend_position", "length_type"})
        if (
            n.get("bend_position", "material_outside") != "material_outside"
            or n.get("length_type", "outer_virtual_sharp") != "outer_virtual_sharp"
        ):
            raise SheetGap(
                n, "Unsupported flange convention.", "Use material_outside and outer_virtual_sharp."
            )
    _only(n, n, fields | {"type", "id", "angle", "radius", "bend_radius"})
    angle = n.get("angle", math.pi / 2)
    r = n.get("radius", n.get("bend_radius", default_r))
    if (
        ("radius" in n and "bend_radius" in n)
        or not is_positive_number(r)
        or r > 1000
        or not is_positive_number(angle)
        or not math.isclose(angle, math.pi / 2, rel_tol=1e-10)
    ):
        raise SheetGap(
            n,
            "Unsupported bend angle or radius.",
            "Use pi/2 radians and one positive inside radius.",
        )
    common = dict(label=n["id"], radius=m_to_mm(r), y_factor=k * math.pi / 2)
    if flange:
        if n.get("bend_position") == "material_outside":
            # Align the inner flange face to the edge by shifting the outer apex.
            # FEAT-270: material_outside is exactly one sheet thickness, so the native
            # offset dimension is bound to SMT_THICKNESS instead of staying a literal.
            common.update(
                bend_position="offset_bend_apex",
                bend_position_offset_mm=m_to_mm(t),
                bend_position_offset_follows_thickness=True,
            )
        edges = n.get("edges", [n.get("edge")])
        if ("edge" in n and "edges" in n) or not isinstance(edges, list) or len(edges) != 1:
            raise SheetGap(n, "Ambiguous flange selection.", "Use edge or a single entry in edges.")
        anchor = edges[0]
        if isinstance(anchor, dict) and anchor.get("kind") == "line":
            x, y, z = _near(
                n, {k: v for k, v in anchor.items() if k not in ("kind", "dir", "length")}
            )
            vertical = x in (x0, x1)
            length = y1 - y0 if vertical else x1 - x0
            direction = anchor.get("dir")
            if (
                "length" in anchor
                and (
                    not is_positive_number(anchor["length"])
                    or not math.isclose(anchor["length"], length)
                )
            ) or (
                direction is not None
                and (
                    not is_vec3(direction)
                    or not math.isclose(abs(direction[int(vertical)]), 1)
                    or not math.isclose(math.hypot(*direction), 1)
                )
            ):
                raise SheetGap(n, "Inconsistent flange edge.", "Check line direction and length.")
        else:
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
        profile, bend_frame = _profile(line, t)
        if n["sketch"] != line["id"] or len(profile) != 1 or profile[0]["kind"] != "line":
            raise SheetGap(
                n, "Unsupported bend sketch.", "Reference one through-going straight line."
            )
        p = profile[0]
        b1 = _local_to_world_xy(float(p["x1"]), float(p["y1"]), bend_frame)
        b2 = _local_to_world_xy(float(p["x2"]), float(p["y2"]), bend_frame)
        u = b1[0]
        if (
            abs(b2[0] - u) > 1e-9
            or abs(min(b1[1], b2[1]) - y0) > 1e-9
            or abs(max(b1[1], b2[1]) - y1) > 1e-9
            or not x0 + r + t < u < x1 - r - t
        ):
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
