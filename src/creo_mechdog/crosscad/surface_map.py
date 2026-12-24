"""Exact C1 mappings for spatial lines, translated sections and planar trims."""

from __future__ import annotations

import math
from typing import Any

from .refs_map import DATUM_TO_NORMAL_AXIS, make_unique_label
from .units import is_finite_number, is_vec3, m_to_mm, pt3_m_to_mm

Node = dict[str, Any]
SURFACE_EXTENSIONS = frozenset({"sketch_3d", "surface_loft", "trim_surface"})


class GeometryGap(ValueError):
    def __init__(self, message: str, hint: str):
        super().__init__(message)
        self.hint = hint


def _only(obj: Node, *keys: str) -> None:
    extra = set(obj).difference(keys)
    if extra:
        raise GeometryGap(
            f"Unsupported fields: {sorted(extra)}.",
            "Remove these options or use a reviewed native plan.",
        )


def _point_mm(point: Any) -> list[float]:
    if not is_vec3(point) or any(abs(x) > 1000 for x in point):
        raise GeometryGap(
            "Invalid spatial coordinate.", "Supply three finite meter coordinates within +/-1000 m."
        )
    return pt3_m_to_mm(point)


def _spatial_line(node: Node) -> Node:
    _only(node, "id", "type", "profile")
    profile = node.get("profile")
    if (
        not isinstance(profile, list)
        or len(profile) != 1
        or not isinstance(profile[0], dict)
        or profile[0].get("kind") != "line"
    ):
        raise GeometryGap(
            "Only one spatial line is supported.",
            "Use a single line with x1,y1,z1,x2,y2,z2. Split chains explicitly.",
        )
    p = profile[0]
    _only(p, "kind", "x1", "y1", "z1", "x2", "y2", "z2")
    points = [_point_mm([p.get(f"{axis}{i}") for axis in "xyz"]) for i in (1, 2)]
    if math.dist(*points) <= 0.01:
        raise GeometryGap(
            "Degenerate spatial line.", "Separate the endpoints by more than 0.01 mm."
        )
    return dict(op="curve_from_points", label=node["id"], points=points, closed=False)


def _section(sk: Node, kind: str) -> tuple[list[float], Node]:
    _only(sk, "id", "type", "frame", "profile")
    frame = sk.get("frame")
    if (
        not isinstance(frame, dict)
        or frame.get("xdir") != [1, 0, 0]
        or frame.get("ydir") != [0, 1, 0]
    ):
        raise GeometryGap(
            "Unsupported section frame.", "Use an explicit XY frame with +X and +Y axes."
        )
    _only(frame, "origin", "xdir", "ydir")
    profile = sk.get("profile")
    if (
        not isinstance(profile, list)
        or len(profile) != 1
        or not isinstance(profile[0], dict)
        or profile[0].get("kind") != kind
    ):
        raise GeometryGap(
            "Unsupported section contour.", f"Supply exactly one non-construction {kind}."
        )
    return _point_mm(frame.get("origin")), profile[0]


def _translated_loft(node: Node, sketches: dict[str, Node]) -> Node:
    _only(node, "id", "type", "profiles", "interpolation", "guide_curves")
    ids = node.get("profiles")
    if (
        not isinstance(ids, list)
        or len(ids) != 2
        or not all(isinstance(i, str) and i in sketches for i in ids)
        or ids[0] == ids[1]
    ):
        raise GeometryGap(
            "Invalid section references.", "Reference two distinct earlier sketch ids."
        )
    if node.get("interpolation", "straight") != "straight" or node.get("guide_curves", []) != []:
        raise GeometryGap(
            "Unsupported loft controls.", "Use straight interpolation without guides."
        )
    sections = []
    for key in ids:
        origin, line = _section(sketches[key], "line")
        _only(line, "kind", "x1", "y1", "x2", "y2")
        ends = [_point_mm([line.get(f"x{i}"), line.get(f"y{i}"), 0]) for i in (1, 2)]
        if math.dist(*ends) <= 0.01:
            raise GeometryGap("Degenerate section.", "Supply a line longer than 0.01 mm.")
        sections.append((origin, line))
    (a, p), (b, q) = sections
    dz = b[2] - a[2]
    # A ruled patch between exact normal translates is an extrusion. Never
    # approximate taper, twist, reversed endpoint pairing or offset sections.
    if a[:2] != b[:2] or p != q or abs(dz) <= 0.01:
        raise GeometryGap(
            "Sections are not distinct normal translates.",
            "Use identical directed lines with the same XY origin and separate Z levels.",
        )
    return dict(
        op="extrude",
        label=node["id"],
        sketch=ids[0],
        mode="surface",
        depth_type="blind",
        depth=abs(dz),
        direction="positive" if dz > 0 else "negative",
    )


def _trim(node: Node, previous: Node, sketches: dict[str, Node], reserved: set[str]) -> list[Node]:
    _only(node, "id", "type", "surface_bodies", "trim_tool", "pick_points", "keep", "mutual")
    if (
        node.get("mutual", False) is not False
        or previous.get("type") != "surface_planar"
        or node.get("surface_bodies") != [previous.get("id")]
    ):
        raise GeometryGap(
            "Ambiguous trim target.",
            "List only the immediately preceding surface_planar id in surface_bodies. Disable mutual trim.",
        )
    _only(previous, "id", "type", "sketch")
    key = previous.get("sketch")
    if not isinstance(key, str) or key not in sketches:
        raise GeometryGap("Missing trim contour.", "Reference an earlier rectangular sketch.")
    origin, rect = _section(sketches[key], "rectangle")
    _only(rect, "kind", "cx", "cy", "width", "height")
    center = _point_mm([rect.get("cx", 0), rect.get("cy", 0), 0])
    dims = _point_mm([rect.get("width"), rect.get("height"), 0])
    bounds = [
        (origin[i] + center[i] - dims[i] / 2, origin[i] + center[i] + dims[i] / 2) for i in (0, 1)
    ]
    tool = node.get("trim_tool")
    if not isinstance(tool, dict) or tool.get("datum") not in ("right", "top"):
        raise GeometryGap(
            "Unsupported trim tool.", "Use a right or top datum with a positive offset."
        )
    _only(tool, "datum", "offset")
    offset = tool.get("offset")
    if not is_finite_number(offset) or not 0 < offset <= 1000:
        raise GeometryGap(
            "Invalid datum offset.", "Provide a positive offset in meters within the rectangle."
        )
    cut = m_to_mm(offset)
    axis = DATUM_TO_NORMAL_AXIS[tool["datum"]]
    i = 0 if axis == "x" else 1
    picks = node.get("pick_points")
    if node.get("keep") is not True or not isinstance(picks, list) or len(picks) != 1:
        raise GeometryGap(
            "Ambiguous region selection.", "Set keep=true and supply a single interior pick point."
        )
    pick = _point_mm(picks[0])
    if (
        abs(pick[2] - origin[2]) > 1e-6
        or abs(pick[i] - cut) <= 0.01
        or not bounds[i][0] + 0.01 < cut < bounds[i][1] - 0.01
        or not all(lo + 0.01 < pick[j] < hi - 0.01 for j, (lo, hi) in enumerate(bounds))
    ):
        raise GeometryGap(
            "Cut or pick outside a unique region.",
            "Cross the rectangle and sample its face >0.01 mm away from the cut and edges.",
        )
    label = make_unique_label(node["id"], "_plane", reserved)
    return [
        dict(
            op="datum_plane",
            label=label,
            reference=dict(kind="datum_plane", axis=axis, offset=0),
            offset=cut,
        ),
        dict(
            op="surface_trim",
            label=node["id"],
            target=dict(kind="quilt_feature", label=previous["id"]),
            tool=dict(kind="datum_plane", label=label),
            keep_near_point=pick,
        ),
    ]


def lower_surface_node(
    node: Node, previous: Node, sketches: dict[str, Node], reserved: set[str], warnings: list[Node]
) -> list[Node]:
    if node["type"] == "trim_surface":
        return _trim(node, previous, sketches, reserved)
    if node["type"] == "sketch_3d":
        op = _spatial_line(node)
        code = "SPATIAL_LINE_IMPORTED"
        message = "Two-point IBL datum curve. No editable 3D sketch constraints."
    else:
        op = _translated_loft(node, sketches)
        code = "TRANSLATED_LOFT_AS_SURFACE_EXTRUDE"
        message = "Exact translated geometry. Depth is fixed at compile time, not driven by the second sketch."
    warnings.append(dict(node_id=node["id"], code=code, message=message))
    return [op]
