"""Unified C1 surface & 3D-sketch lowering (FEAT-232 + FEAT-233).

All checks and lowering are strictly offline and fail-closed.
Handles:
  - Profile 1.0.0 extensions (FEAT-232): sketch_3d, surface_loft, datum trim_surface
  - Profile 1.1.0 surfaces (FEAT-233): surface_revolve, surface_sweep, surface_fill,
    surface_offset, sketch-line trim_surface
"""

from __future__ import annotations

import math
from typing import Any

from .refs_map import DATUM_TO_NORMAL_AXIS, make_unique_label
from .units import is_finite_number, is_vec3, m_to_mm, pt2_m_to_mm, pt3_m_to_mm

Node = dict[str, Any]
SURFACE_NODES = frozenset(
    {
        "sketch_3d",
        "surface_loft",
        "trim_surface",
        "surface_revolve",
        "surface_sweep",
        "surface_offset",
        "surface_fill",
    }
)


class SurfaceGap(ValueError):
    def __init__(self, reason: str, hint: str):
        super().__init__(reason)
        self.hint = hint


def _fields(obj: Node, *allowed: str) -> None:
    extra = set(obj).difference(allowed)
    if extra:
        raise SurfaceGap(
            f"Unsupported surface fields: {sorted(extra)}.",
            "Remove advanced options or use a reviewed native plan.",
        )


def _number(value: Any) -> float:
    if not is_finite_number(value) or abs(value) > 1000:
        raise SurfaceGap(
            "Invalid coordinate or length.", "Use finite meter values within +/-1000 m."
        )
    return float(value)


def _point_mm(point: Any) -> list[float]:
    if not is_vec3(point) or any(abs(x) > 1000 for x in point):
        raise SurfaceGap(
            "Invalid spatial coordinate.",
            "Supply three finite meter coordinates within +/-1000 m.",
        )
    return pt3_m_to_mm(point)


def _real_profile(profile: Any) -> list[Node]:
    if not isinstance(profile, list):
        return []
    return [e for e in profile if isinstance(e, dict) and not e.get("construction")]


_SKETCH_META_FIELDS = (
    "id",
    "type",
    "frame",
    "profile",
    "ref",
    "constraints",
    "dimensions",
    "sketch_mode",
)


def _xy_plane_frame(
    sk: Node, *, expected_z: float | None = 0.0
) -> tuple[list[float], list[float], list[float]]:
    frame = sk.get("frame")
    if not isinstance(frame, dict):
        raise SurfaceGap(
            "Unsupported sketch orientation.", "Provide a right-handed orthonormal XY frame."
        )
    _fields(frame, "origin", "xdir", "ydir")
    origin, xdir, ydir = frame.get("origin"), frame.get("xdir"), frame.get("ydir")
    if not (is_vec3(origin) and is_vec3(xdir) and is_vec3(ydir)):
        raise SurfaceGap("Unsupported sketch orientation.", "Provide finite 3D frame axes.")
    ox, oy, oz = (float(v) for v in origin)
    xx, xy, xz = (float(v) for v in xdir)
    yx, yy, yz = (float(v) for v in ydir)
    nx = math.sqrt(xx * xx + xy * xy + xz * xz)
    ny = math.sqrt(yx * yx + yy * yy + yz * yz)
    dot_xy = xx * yx + xy * yy + xz * yz
    cx = xy * yz - xz * yy
    cy = xz * yx - xx * yz
    cz = xx * yy - xy * yx
    if (
        (expected_z is not None and abs(oz - expected_z) > 1e-9)
        or abs(nx - 1.0) > 1e-6
        or abs(ny - 1.0) > 1e-6
        or abs(dot_xy) > 1e-6
        or abs(cx) > 1e-6
        or abs(cy) > 1e-6
        or abs(cz - 1.0) > 1e-6
    ):
        raise SurfaceGap(
            "Unsupported sketch orientation.",
            "Use a right-handed orthonormal XY plane (in-plane 2D rotation allowed).",
        )
    return [ox, oy, oz], [xx, xy, xz], [yx, yy, yz]


def _to_world_xy(
    u: float, v: float, frame: tuple[list[float], list[float], list[float]]
) -> tuple[float, float]:
    origin, xdir, ydir = frame
    return (
        origin[0] + u * xdir[0] + v * ydir[0],
        origin[1] + u * xdir[1] + v * ydir[1],
    )


def _section_xy(sk: Node, kind: str) -> tuple[list[float], Node]:
    _fields(sk, *_SKETCH_META_FIELDS)
    frame = sk.get("frame")
    if (
        not isinstance(frame, dict)
        or frame.get("xdir") != [1, 0, 0]
        or frame.get("ydir") != [0, 1, 0]
    ):
        raise SurfaceGap(
            "Unsupported section frame.", "Use an explicit XY frame with +X and +Y axes."
        )
    _fields(frame, "origin", "xdir", "ydir")
    real = _real_profile(sk.get("profile"))
    if len(real) != 1 or real[0].get("kind") != kind:
        raise SurfaceGap(
            "Unsupported section contour.", f"Supply exactly one non-construction {kind}."
        )
    return _point_mm(frame.get("origin")), real[0]


def _primitive(sketches: dict[str, Node], key: Any, kind: str, *, path: bool = False) -> Node:
    sk = sketches.get(key) if isinstance(key, str) else None
    if sk is None:
        raise SurfaceGap("Cannot prove sketch geometry.", "Reference an earlier local 2D sketch.")
    _fields(sk, *_SKETCH_META_FIELDS)
    frame = sk.get("frame")
    vertical = [0, 0, 1] if path else [0, 1, 0]
    if frame != {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": vertical}:
        raise SurfaceGap(
            "Unsupported sketch orientation.", f"Use origin [0,0,0], +X and {vertical}."
        )
    real = _real_profile(sk.get("profile"))
    if len(real) != 1 or real[0].get("kind") != kind:
        raise SurfaceGap(
            "Ambiguous sketch contour.", f"Use exactly one {kind} without construction entities."
        )
    return real[0]


def _vertical(line: Node, *, axis: bool = False) -> tuple[float, float, float]:
    _fields(line, "x1", "y1", "x2", "y2", *(() if axis else ("kind", "eid")))
    x, y, u, v = (_number(line.get(k)) for k in ("x1", "y1", "x2", "y2"))
    if u != x or v - y <= 1e-5:
        raise SurfaceGap(
            "Nonvertical or degenerate line.",
            "Use a line directed along local +Y longer than 0.01 mm.",
        )
    return x, y, v


def _rectangle(sketches: dict[str, Node], key: Any) -> tuple[list[float], list[float]]:
    sk = sketches.get(key) if isinstance(key, str) else None
    if sk is None:
        raise SurfaceGap("Cannot prove sketch geometry.", "Reference an earlier local 2D sketch.")
    _fields(sk, *_SKETCH_META_FIELDS)
    frame = _xy_plane_frame(sk, expected_z=0.0)
    real = _real_profile(sk.get("profile"))
    if len(real) == 1 and real[0].get("kind") == "rectangle":
        rect = real[0]
        _fields(rect, "kind", "cx", "cy", "width", "height", "eid")
        cx, cy = (_number(rect.get(k, 0)) for k in ("cx", "cy"))
        a, b = (_number(rect.get(k)) / 2 for k in ("width", "height"))
        if min(a, b) <= 1e-5:
            raise SurfaceGap("Rectangle too small.", "Use width and height greater than 0.02 mm.")
        corners = [
            _to_world_xy(cx - a, cy - b, frame),
            _to_world_xy(cx + a, cy - b, frame),
            _to_world_xy(cx + a, cy + b, frame),
            _to_world_xy(cx - a, cy + b, frame),
        ]
        for c1, c2 in zip(corners, corners[1:] + corners[:1]):
            if abs(c1[0] - c2[0]) > 1e-9 and abs(c1[1] - c2[1]) > 1e-9:
                raise SurfaceGap(
                    "Ambiguous sketch contour.",
                    "Use an axis-aligned rectangle (in-plane 90-deg multiples allowed).",
                )
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        return [min(xs), min(ys)], [max(xs), max(ys)]
    if len(real) == 4 and all(e.get("kind") == "line" for e in real):
        horiz: list[tuple[float, float, float]] = []
        vert: list[tuple[float, float, float]] = []
        for seg in real:
            _fields(seg, "kind", "x1", "y1", "x2", "y2", "eid")
            lx1, ly1, lx2, ly2 = (_number(seg.get(k)) for k in ("x1", "y1", "x2", "y2"))
            x1, y1 = _to_world_xy(lx1, ly1, frame)
            x2, y2 = _to_world_xy(lx2, ly2, frame)
            if abs(y1 - y2) <= 1e-9 and abs(x1 - x2) > 1e-5:
                horiz.append((y1, min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) <= 1e-9 and abs(y1 - y2) > 1e-5:
                vert.append((x1, min(y1, y2), max(y1, y2)))
            else:
                raise SurfaceGap(
                    "Ambiguous sketch contour.",
                    "Use one rectangle or four axis-aligned lines forming a closed rectangle.",
                )
        if len(horiz) == 2 and len(vert) == 2:
            horiz.sort(key=lambda t: t[0])
            vert.sort(key=lambda t: t[0])
            (y_lo, hx1, hx2), (y_hi, hx3, hx4) = horiz
            (x_lo, vy1, vy2), (x_hi, vy3, vy4) = vert
            if (
                max(abs(hx1 - x_lo), abs(hx3 - x_lo), abs(hx2 - x_hi), abs(hx4 - x_hi)) <= 1e-9
                and max(abs(vy1 - y_lo), abs(vy3 - y_lo), abs(vy2 - y_hi), abs(vy4 - y_hi)) <= 1e-9
                and min(x_hi - x_lo, y_hi - y_lo) > 2e-5
            ):
                return [x_lo, y_lo], [x_hi, y_hi]
    raise SurfaceGap(
        "Ambiguous sketch contour.",
        "Use one rectangle or four axis-aligned lines forming a closed rectangle.",
    )


def _coplanar_sketch_3d(node: Node) -> tuple[Node, Node] | None:
    """FEAT-247: lower a coplanar multi-segment ``sketch_3d`` (lines + 3-pt arcs).

    Returns ``(creo_sketch_op, synthetic_2d_sketch_node)`` when ``profile`` has
    >= 2 ``line``/``arc_3point`` entities lying on a single plane within 1e-6 m,
    or ``None`` when the caller should fall back to ``_spatial_line`` (e.g.
    single-segment line) or raise ``SurfaceGap`` (non-coplanar/unsupported).
    """
    _fields(node, "id", "type", "profile")
    profile = node.get("profile")
    if not isinstance(profile, list) or len(profile) < 2:
        return None
    pts: list[list[float]] = []
    for ent in profile:
        if not isinstance(ent, dict):
            return None
        kind = ent.get("kind")
        if kind == "line":
            _fields(ent, "kind", "x1", "y1", "z1", "x2", "y2", "z2")
            for i in (1, 2):
                pts.append(
                    [
                        _number(ent.get("x" + str(i))),
                        _number(ent.get("y" + str(i))),
                        _number(ent.get("z" + str(i))),
                    ]
                )
        elif kind == "arc_3point":
            _fields(ent, "kind", "x1", "y1", "z1", "xm", "ym", "zm", "x2", "y2", "z2")
            for suf in ("1", "m", "2"):
                pts.append(
                    [
                        _number(ent.get("x" + suf)),
                        _number(ent.get("y" + suf)),
                        _number(ent.get("z" + suf)),
                    ]
                )
        else:
            raise SurfaceGap(
                f"Coplanar sketch_3d lowering supports only line and arc_3point (got {kind!r}).",
                "Split spline/point curves explicitly or use a 2D sketch node.",
            )

    if len(pts) < 3:
        return None
    p0 = pts[0]
    normal: list[float] | None = None
    best_area = 0.0
    for i in range(1, len(pts)):
        v1 = [pts[i][k] - p0[k] for k in range(3)]
        for j in range(i + 1, len(pts)):
            v2 = [pts[j][k] - p0[k] for k in range(3)]
            cx = v1[1] * v2[2] - v1[2] * v2[1]
            cy = v1[2] * v2[0] - v1[0] * v2[2]
            cz = v1[0] * v2[1] - v1[1] * v2[0]
            mag = math.sqrt(cx * cx + cy * cy + cz * cz)
            if mag > best_area:
                best_area = mag
                normal = [cx / mag, cy / mag, cz / mag]
    if normal is None or best_area <= 1e-12:
        raise SurfaceGap(
            "Multi-segment sketch_3d points are collinear.",
            "Provide a non-collinear coplanar path or a single spatial line.",
        )

    max_plane_err = max(abs(sum((p[k] - p0[k]) * normal[k] for k in range(3))) for p in pts)
    if max_plane_err > 1e-6:
        raise SurfaceGap(
            f"Only one spatial line is supported for non-coplanar sketch_3d (max plane deviation={max_plane_err:.3e} m).",
            "Keep multi-segment sketch_3d paths coplanar (<=1e-6 m) or split chains explicitly.",
        )

    # Prefer canonical right-handed world frames when the fitted plane aligns
    # with global XY (+Z), XZ (+Y), or YZ (+X) so origin stays at the datum intercept.
    if abs(normal[2]) > 1.0 - 1e-9:
        normal = [0.0, 0.0, 1.0]
        xdir = [1.0, 0.0, 0.0]
        ydir = [0.0, 1.0, 0.0]
        origin_m = [0.0, 0.0, p0[2]]
    elif abs(normal[1]) > 1.0 - 1e-9:
        normal = [0.0, 1.0, 0.0]
        xdir = [1.0, 0.0, 0.0]
        ydir = [0.0, 0.0, -1.0]
        origin_m = [0.0, p0[1], 0.0]
    elif abs(normal[0]) > 1.0 - 1e-9:
        normal = [1.0, 0.0, 0.0]
        xdir = [0.0, 0.0, -1.0]
        ydir = [0.0, 1.0, 0.0]
        origin_m = [p0[0], 0.0, 0.0]
    else:
        origin_m = list(p0)
        seed = [1.0, 0.0, 0.0] if abs(normal[0]) < 0.9 else [0.0, 1.0, 0.0]
        ux = [
            seed[1] * normal[2] - seed[2] * normal[1],
            seed[2] * normal[0] - seed[0] * normal[2],
            seed[0] * normal[1] - seed[1] * normal[0],
        ]
        um = math.sqrt(sum(c * c for c in ux))
        xdir = [c / um for c in ux]
        ydir = [
            normal[1] * xdir[2] - normal[2] * xdir[1],
            normal[2] * xdir[0] - normal[0] * xdir[2],
            normal[0] * xdir[1] - normal[1] * xdir[0],
        ]

    def proj2_m(pt: list[float]) -> list[float]:
        d = [pt[k] - origin_m[k] for k in range(3)]
        return [sum(d[k] * xdir[k] for k in range(3)), sum(d[k] * ydir[k] for k in range(3))]

    entities_mm: list[Node] = []
    profile_2d_m: list[Node] = []
    for idx, ent in enumerate(profile, 1):
        kind = ent["kind"]
        if kind == "line":
            a = proj2_m([float(ent["x1"]), float(ent["y1"]), float(ent["z1"])])
            b = proj2_m([float(ent["x2"]), float(ent["y2"]), float(ent["z2"])])
            entities_mm.append(
                {
                    "type": "line",
                    "name": f"e{idx}",
                    "start": pt2_m_to_mm(a),
                    "end": pt2_m_to_mm(b),
                }
            )
            profile_2d_m.append({"kind": "line", "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1]})
        else:
            a = proj2_m([float(ent["x1"]), float(ent["y1"]), float(ent["z1"])])
            m = proj2_m([float(ent["xm"]), float(ent["ym"]), float(ent["zm"])])
            b = proj2_m([float(ent["x2"]), float(ent["y2"]), float(ent["z2"])])
            entities_mm.append(
                {
                    "type": "arc",
                    "name": f"e{idx}",
                    "three_points": [pt2_m_to_mm(a), pt2_m_to_mm(m), pt2_m_to_mm(b)],
                }
            )
            profile_2d_m.append(
                {
                    "kind": "arc_3point",
                    "x1": a[0],
                    "y1": a[1],
                    "xm": m[0],
                    "ym": m[1],
                    "x2": b[0],
                    "y2": b[1],
                }
            )

    sketch_op: Node = {
        "op": "sketch",
        "label": node["id"],
        "plane": {
            "origin": pt3_m_to_mm(origin_m),
            "u_axis": xdir,
            "v_axis": ydir,
        },
        "dimensioning": "coordinates",
        "entities": entities_mm,
    }
    synthetic_2d: Node = {
        "id": node["id"],
        "type": "sketch",
        "frame": {
            "origin": origin_m,
            "xdir": xdir,
            "ydir": ydir,
        },
        "profile": profile_2d_m,
    }
    return sketch_op, synthetic_2d


def _spatial_line(node: Node) -> Node:
    _fields(node, "id", "type", "profile")
    profile = node.get("profile")
    if (
        not isinstance(profile, list)
        or len(profile) != 1
        or not isinstance(profile[0], dict)
        or profile[0].get("kind") != "line"
    ):
        raise SurfaceGap(
            "Only one spatial line is supported.",
            "Use a single line with x1,y1,z1,x2,y2,z2. Split chains explicitly.",
        )
    p = profile[0]
    _fields(p, "kind", "x1", "y1", "z1", "x2", "y2", "z2")
    points = [_point_mm([p.get(f"{axis}{i}") for axis in "xyz"]) for i in (1, 2)]
    if math.dist(*points) <= 0.01:
        raise SurfaceGap("Degenerate spatial line.", "Separate the endpoints by more than 0.01 mm.")
    return dict(op="curve_from_points", label=node["id"], points=points, closed=False)


def _translated_loft(node: Node, sketches: dict[str, Node]) -> Node:
    _fields(node, "id", "type", "profiles", "interpolation", "guide_curves")
    ids = node.get("profiles")
    if (
        not isinstance(ids, list)
        or len(ids) != 2
        or not all(isinstance(i, str) and i in sketches for i in ids)
        or ids[0] == ids[1]
    ):
        raise SurfaceGap(
            "Invalid section references.", "Reference two distinct earlier sketch ids."
        )
    if node.get("interpolation", "straight") != "straight" or node.get("guide_curves", []) != []:
        raise SurfaceGap("Unsupported loft controls.", "Use straight interpolation without guides.")
    sections = []
    for key in ids:
        origin, line = _section_xy(sketches[key], "line")
        _fields(line, "kind", "x1", "y1", "x2", "y2")
        ends = [_point_mm([line.get(f"x{i}"), line.get(f"y{i}"), 0]) for i in (1, 2)]
        if math.dist(*ends) <= 0.01:
            raise SurfaceGap("Degenerate section.", "Supply a line longer than 0.01 mm.")
        sections.append((origin, line))
    (a, p), (b, q) = sections
    dz = b[2] - a[2]
    # A ruled patch between exact normal translates is an extrusion. Never
    # approximate taper, twist, reversed endpoint pairing or offset sections.
    if a[:2] != b[:2] or p != q or abs(dz) <= 0.01:
        raise SurfaceGap(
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


def _source(prior: list[Node], sketches: dict[str, Node]) -> tuple[str, list[float], list[float]]:
    # Ordinary trim identifies a region, not a target body. Never pick the
    # last quilt by convention when a second candidate or a body is present.
    sources = [n for n in prior if n.get("type") != "sketch"]
    if len(sources) != 1 or sources[0].get("type") not in ("surface_planar", "surface_fill"):
        raise SurfaceGap(
            "Source sheet is not unique.",
            "Use one rectangular surface_planar or surface_fill and only sketches before this operation.",
        )
    src = sources[0]
    if src["type"] == "surface_planar":
        _fields(src, "type", "id", "sketch")
        key = src.get("sketch")
    else:
        key = _boundary(src)
    return src["id"], *_rectangle(sketches, key)


def _boundary(node: Node) -> str:
    _fields(
        node,
        "type",
        "id",
        "boundaries",
        "merge_result",
        "try_to_form_solid",
        "resolution",
        "optimize_surface",
    )
    res = node.get("resolution")
    if res is not None and (isinstance(res, bool) or not isinstance(res, int) or not 1 <= res <= 5):
        raise SurfaceGap(
            "Invalid surface_fill resolution.",
            "Use an integer resolution in 1..5 or omit it.",
        )
    opt = node.get("optimize_surface")
    if opt is not None and not isinstance(opt, bool):
        raise SurfaceGap(
            "Invalid surface_fill optimize_surface flag.",
            "Use a boolean optimize_surface or omit it.",
        )
    bounds = node.get("boundaries")
    if (
        not isinstance(bounds, list)
        or len(bounds) != 1
        or not isinstance(bounds[0], str)
        or node.get("merge_result", False) is not False
        or node.get("try_to_form_solid", False) is not False
    ):
        raise SurfaceGap(
            "Unsupported fill.",
            "Use one closed rectangular boundary without merge or solid creation.",
        )
    return bounds[0]


def _revolve(node: Node, sketches: dict[str, Node]) -> Node:
    _fields(node, "type", "id", "sketch", "axis", "angle", "reversed")
    if node.get("angle", math.tau) != math.tau or node.get("reversed", False) is not False:
        raise SurfaceGap(
            "Only a full cylindrical revolution is proven.",
            "Use 2*pi, no reversal and a line parallel to the axis.",
        )
    sk = sketches.get(node["sketch"]) if isinstance(node.get("sketch"), str) else None
    if sk is None:
        raise SurfaceGap("Cannot prove sketch geometry.", "Reference an earlier local 2D sketch.")
    _fields(sk, *_SKETCH_META_FIELDS)
    frame = _xy_plane_frame(sk, expected_z=0.0)
    real = _real_profile(sk.get("profile"))
    if len(real) != 1 or real[0].get("kind") != "line":
        raise SurfaceGap(
            "Ambiguous sketch contour.", "Use exactly one line without construction entities."
        )
    line = real[0]
    _fields(line, "kind", "x1", "y1", "x2", "y2", "eid")
    lx1, ly1, lx2, ly2 = (_number(line.get(k)) for k in ("x1", "y1", "x2", "y2"))
    axis = node["axis"]
    if not isinstance(axis, dict):
        raise SurfaceGap("Invalid revolve axis.", "Supply axis with x1,y1,x2,y2.")
    _fields(axis, "x1", "y1", "x2", "y2")
    ax1, ay1, ax2, ay2 = (_number(axis.get(k)) for k in ("x1", "y1", "x2", "y2"))

    # Validate in world XY so Creo rotated XY frames (e.g. FRONT [-Y,+X]) work identically.
    wx1, wy1 = _to_world_xy(lx1, ly1, frame)
    wx2, wy2 = _to_world_xy(lx2, ly2, frame)
    wax1, way1 = _to_world_xy(ax1, ay1, frame)
    wax2, way2 = _to_world_xy(ax2, ay2, frame)
    is_canonical = frame == ([0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0])
    if abs(wx2 - wx1) > 1e-9 or wy2 - wy1 <= 1e-5 or abs(wax2 - wax1) > 1e-9 or way2 - way1 <= 1e-5:
        raise SurfaceGap(
            "Nonvertical or degenerate line.",
            "Use a line and axis directed along world +Y longer than 0.01 mm.",
        )
    if (is_canonical and wx1 - wax1 <= 1e-5) or abs(wx1 - wax1) <= 1e-5:
        raise SurfaceGap(
            "Only a full cylindrical revolution is proven.",
            "Use 2*pi, no reversal and a line offset from the axis.",
        )
    return dict(
        op="revolve",
        mode="surface",
        label=node["id"],
        sketch=node["sketch"],
        angle=360,
        axis=dict(
            kind="sketch_points",
            start_mm=pt2_m_to_mm([ax1, ay1]),
            end_mm=pt2_m_to_mm([ax2, ay2]),
        ),
    )


def _sweep_path_z(sketches: dict[str, Node], key: Any) -> None:
    sk = sketches.get(key) if isinstance(key, str) else None
    if sk is None:
        raise SurfaceGap("Cannot prove sketch geometry.", "Reference an earlier local 2D sketch.")
    _fields(sk, *_SKETCH_META_FIELDS)
    frame = sk.get("frame")
    if not isinstance(frame, dict):
        raise SurfaceGap("Unsupported sketch orientation.", "Provide a valid planar path frame.")
    _fields(frame, "origin", "xdir", "ydir")
    origin, xdir, ydir = frame.get("origin"), frame.get("xdir"), frame.get("ydir")
    if not (is_vec3(origin) and is_vec3(xdir) and is_vec3(ydir)):
        raise SurfaceGap("Unsupported sketch orientation.", "Provide finite 3D frame axes.")
    if any(abs(float(v)) > 1e-9 for v in origin):
        raise SurfaceGap(
            "Unsupported sketch orientation.", "Place the sweep path frame at [0,0,0]."
        )
    nx = math.sqrt(sum(float(v) ** 2 for v in xdir))
    ny = math.sqrt(sum(float(v) ** 2 for v in ydir))
    dot = sum(float(a) * float(b) for a, b in zip(xdir, ydir, strict=True))
    if abs(nx - 1.0) > 1e-6 or abs(ny - 1.0) > 1e-6 or abs(dot) > 1e-6:
        raise SurfaceGap("Unsupported sketch orientation.", "Use orthonormal xdir and ydir axes.")
    real = _real_profile(sk.get("profile"))
    if len(real) != 1 or real[0].get("kind") != "line":
        raise SurfaceGap("Ambiguous sketch contour.", "Use one straight line for the sweep path.")
    line = real[0]
    _fields(line, "kind", "x1", "y1", "x2", "y2", "eid")
    x1, y1, x2, y2 = (_number(line.get(k)) for k in ("x1", "y1", "x2", "y2"))
    p1 = [float(origin[i]) + x1 * float(xdir[i]) + y1 * float(ydir[i]) for i in range(3)]
    p2 = [float(origin[i]) + x2 * float(xdir[i]) + y2 * float(ydir[i]) for i in range(3)]
    if (
        any(abs(v) > 1e-9 for v in p1)
        or abs(p2[0]) > 1e-9
        or abs(p2[1]) > 1e-9
        or abs(p2[2]) <= 1e-5
    ):
        raise SurfaceGap(
            "Invalid sweep alignment or radius.",
            "Start the straight sweep path at [0,0,0] and run along the Z axis (>0.01 mm).",
        )


def _sweep(node: Node, sketches: dict[str, Node]) -> Node:
    _fields(node, "type", "id", "sketch", "path")
    _sweep_path_z(sketches, node["path"])
    circle = _primitive(sketches, node["sketch"], "circle")
    _fields(circle, "kind", "cx", "cy", "radius", "diameter", "eid")
    if (
        _number(circle.get("cx", 0)) != 0
        or _number(circle.get("cy", 0)) != 0
        or ("radius" in circle) == ("diameter" in circle)
    ):
        raise SurfaceGap(
            "Invalid sweep alignment or radius.",
            "Center one XY circle at the +Z path start [0,0,0]. Give either radius or diameter.",
        )
    r = _number(circle["radius"]) if "radius" in circle else _number(circle["diameter"]) / 2
    if r <= 1e-5:
        raise SurfaceGap("Degenerate sweep section.", "Use radius greater than 0.01 mm.")
    return dict(
        op="sweep",
        label=node["id"],
        mode="surface",
        trajectory=node["path"],
        capped=False,
        profile=[dict(type="circle", name="e1", center=[0, 0], radius=m_to_mm(r))],
    )


def _trim_datum(
    node: Node, previous: Node, sketches: dict[str, Node], reserved: set[str]
) -> list[Node]:
    _fields(node, "id", "type", "surface_bodies", "trim_tool", "pick_points", "keep", "mutual")
    if (
        node.get("mutual", False) is not False
        or previous.get("type") != "surface_planar"
        or node.get("surface_bodies") != [previous.get("id")]
    ):
        raise SurfaceGap(
            "Ambiguous trim target.",
            "List only the immediately preceding surface_planar id in surface_bodies. Disable mutual trim.",
        )
    _fields(previous, "id", "type", "sketch")
    key = previous.get("sketch")
    if not isinstance(key, str) or key not in sketches:
        raise SurfaceGap("Missing trim contour.", "Reference an earlier rectangular sketch.")
    origin, rect = _section_xy(sketches[key], "rectangle")
    _fields(rect, "kind", "cx", "cy", "width", "height")
    center = _point_mm([rect.get("cx", 0), rect.get("cy", 0), 0])
    dims = _point_mm([rect.get("width"), rect.get("height"), 0])
    bounds = [
        (origin[i] + center[i] - dims[i] / 2, origin[i] + center[i] + dims[i] / 2) for i in (0, 1)
    ]
    tool = node.get("trim_tool")
    if not isinstance(tool, dict) or tool.get("datum") not in ("right", "top"):
        raise SurfaceGap(
            "Unsupported trim tool.", "Use a right or top datum with a positive offset."
        )
    _fields(tool, "datum", "offset")
    offset = tool.get("offset")
    if not is_finite_number(offset) or not 0 < offset <= 1000:
        raise SurfaceGap(
            "Invalid datum offset.", "Provide a positive offset in meters within the rectangle."
        )
    cut = m_to_mm(offset)
    axis = DATUM_TO_NORMAL_AXIS[tool["datum"]]
    i = 0 if axis == "x" else 1
    picks = node.get("pick_points")
    if node.get("keep") is not True or not isinstance(picks, list) or len(picks) != 1:
        raise SurfaceGap(
            "Ambiguous region selection.", "Set keep=true and supply a single interior pick point."
        )
    pick = _point_mm(picks[0])
    if (
        abs(pick[2] - origin[2]) > 1e-6
        or abs(pick[i] - cut) <= 0.01
        or not bounds[i][0] + 0.01 < cut < bounds[i][1] - 0.01
        or not all(lo + 0.01 < pick[j] < hi - 0.01 for j, (lo, hi) in enumerate(bounds))
    ):
        raise SurfaceGap(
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


def _trim_sketch(
    node: Node,
    prior: list[Node],
    sketches: dict[str, Node],
    reserved: set[str],
    warnings: list[Node],
) -> list[Node]:
    label = node["id"]
    source, lo, hi = _source(prior, sketches)
    _fields(
        node, "id", "type", "trim_tool", "keep_or_remove", "mutual", "pick_points", "sew_surface"
    )
    picks = node.get("pick_points")
    if (
        node.get("mutual", False) is not False
        or node.get("sew_surface", False) is not False
        or node.get("keep_or_remove", "keep") != "keep"
        or not isinstance(picks, list)
        or len(picks) != 1
        or not is_vec3(picks[0])
    ):
        raise SurfaceGap(
            "Unsupported trim region selection.",
            "Use ordinary keep trim with one interior point and no sewing.",
        )
    tool = node.get("trim_tool")
    if tool in ("front", "right", "top"):
        raise SurfaceGap(
            "Ambiguous datum tool.", "Name a crossing line sketch with a non-datum id."
        )
    x, a, b = _vertical(_primitive(sketches, tool, "line"))
    px, py, pz = picks[0]
    if not (
        x > 1e-5
        and a <= lo[1]
        and b >= hi[1]
        and lo[0] + 1e-5 < x < hi[0] - 1e-5
        and pz == 0
        and lo[0] + 1e-5 < px < hi[0] - 1e-5
        and lo[1] + 1e-5 < py < hi[1] - 1e-5
        and abs(px - x) > 1e-5
    ):
        raise SurfaceGap(
            "Trim line or point is not safely inside the sheet.",
            "Span the rectangle at positive X. Keep the sample >0.01 mm from edges and the cut.",
        )
    key = make_unique_label(label, "_plane", reserved)
    warnings.append(
        dict(
            node_id=label,
            code="TRIM_TOOL_AS_DATUM",
            message="The cut plane uses the line's current X. Recompile after changing the tool sketch.",
        )
    )
    return [
        dict(
            op="datum_plane",
            label=key,
            reference=dict(kind="datum_plane", axis="x", offset=0),
            offset=m_to_mm(x),
        ),
        dict(
            op="surface_trim",
            label=label,
            target=dict(kind="quilt_feature", label=source),
            tool=dict(kind="datum_plane", label=key),
            keep_near_point=pt3_m_to_mm(picks[0]),
        ),
    ]


def lower_surface(
    node: Node,
    prior: list[Node],
    sketches: dict[str, Node],
    reserved: set[str],
    warnings: list[Node],
) -> list[Node]:
    label, kind = node["id"], node["type"]
    if kind == "sketch_3d":
        coplanar = _coplanar_sketch_3d(node)
        if coplanar is not None:
            sketch_op, _synthetic_2d = coplanar
            warnings.append(
                dict(
                    node_id=label,
                    code="COPLANAR_SKETCH_3D_LOWERED",
                    message="Coplanar multi-segment sketch_3d lowered to a 2D analytic-plane sketch.",
                )
            )
            return [sketch_op]
        op = _spatial_line(node)
        warnings.append(
            dict(
                node_id=label,
                code="SPATIAL_LINE_IMPORTED",
                message="Two-point IBL datum curve. No editable 3D sketch constraints.",
            )
        )
        return [op]
    if kind == "surface_loft":
        op = _translated_loft(node, sketches)
        warnings.append(
            dict(
                node_id=label,
                code="TRANSLATED_LOFT_AS_SURFACE_EXTRUDE",
                message="Exact translated geometry. Depth is fixed at compile time, not driven by the second sketch.",
            )
        )
        return [op]
    if kind == "surface_revolve":
        return [_revolve(node, sketches)]
    if kind == "surface_sweep":
        op = _sweep(node, sketches)
        warnings.append(
            dict(
                node_id=label,
                code="INLINE_SWEEP_SECTION",
                message="The circular section is embedded in the sweep. Editing the separate sketch will not update it.",
            )
        )
        return [op]
    if kind == "surface_fill":
        key = _boundary(node)
        _rectangle(sketches, key)
        return [dict(op="surface_fill", label=label, sketch=key)]
    if kind == "surface_offset":
        source, lo, hi = _source(prior, sketches)
        _fields(node, "type", "id", "surface", "distance", "reversed")
        distance = _number(node["distance"])
        if node["surface"] != source or distance <= 1e-5:
            raise SurfaceGap(
                "Invalid offset reference or distance.",
                "Select the sole planar sheet and offset it by more than 0.01 mm.",
            )
        z = m_to_mm(distance) * (-1 if node.get("reversed") else 1)
        key = make_unique_label(label, "_section", reserved)
        warnings.append(
            dict(
                node_id=label,
                code="INDEPENDENT_PLANAR_OFFSET",
                message="Independent translated fill along the sketch normal. No associative offset history.",
            )
        )
        return [
            dict(
                op="sketch",
                label=key,
                plane=dict(origin=[0, 0, z], u_axis=[1, 0, 0], v_axis=[0, 1, 0]),
                entities=[
                    dict(type="rectangle", name="e1", min=pt2_m_to_mm(lo), max=pt2_m_to_mm(hi))
                ],
            ),
            dict(op="surface_fill", label=label, sketch=key),
        ]
    if kind == "trim_surface":
        if isinstance(node.get("trim_tool"), dict):
            previous = prior[-1] if prior else {}
            return _trim_datum(node, previous, sketches, reserved)
        return _trim_sketch(node, prior, sketches, reserved, warnings)
    raise SurfaceGap(f"Unsupported surface node {kind!r}.", "Use a reviewed native plan.")
