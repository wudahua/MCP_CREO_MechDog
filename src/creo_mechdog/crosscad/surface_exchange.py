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
from .sketch_map import map_sketch_profile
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

# IR node types that produce an unmerged surface quilt addressable by a feature label.
_TRIM_SHEET_PRODUCERS = frozenset(
    {
        "surface_planar",
        "surface_fill",
        "surface_sweep",
        "surface_extrude",
        "surface_revolve",
        "surface_offset",
        "surface_loft",
        "trim_surface",
        "knit_surface",
    }
)


class SurfaceGap(ValueError):
    def __init__(self, reason: str, hint: str, code: str = "GAP_EXT_PRECONDITION_FAILED"):
        super().__init__(reason)
        self.hint = hint
        self.code = code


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
    "intent_summary",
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


def _native_planar_route_hint(
    source_ids: list[str] | str | None = None, purpose: str = "trim"
) -> str:
    if isinstance(source_ids, str):
        ids: list[str] = [source_ids] if source_ids else []
    else:
        ids = [str(s) for s in (source_ids or []) if s]
    target_hint = (
        f"target an explicit upstream quilt feature such as {ids[0]!r}"
        if ids
        else "target an explicit upstream quilt feature"
    )
    multi_note = (
        f"Multiple unconsumed prior sheet candidates exist ({ids}); " if len(ids) > 1 else ""
    )
    if purpose == "trim":
        return (
            "C1 trim_surface supports explicit surface_bodies=['<sheet_id>'] targets (planar, "
            "revolve, sweep, extrude, fill, offset, loft sheets) with sketch tools lowered via "
            f"the native FEAT-241 sketch curtain. {multi_note}If several live sheets remain, set "
            "surface_bodies to one of them. For custom native stages you can still run "
            "surface_trim(target={'kind':'quilt_feature','label':'<surf_label>'}, "
            "tool={'kind':'sketch','label':'<trim_sketch>'} or {'kind':'datum_plane','label':...}, "
            f"keep_near_point=[x_mm,y_mm,z_mm]) in a separate creo_execute_plan stage ({target_hint})."
        )
    return (
        "C1 auto-offset only covers a single XY rectangular surface_planar/surface_fill. "
        f"{multi_note}For curved or already-offset sheets use native surface_offset with an "
        f"explicit quilt reference ({target_hint})."
    )


def _is_sheet_producing_node(n: Node) -> bool:
    ntype = n.get("type")
    if ntype not in _TRIM_SHEET_PRODUCERS or not isinstance(n.get("id"), str):
        return False
    if ntype == "knit_surface" and (
        n.get("try_form_solid") is True or n.get("create_solid") is True
    ):
        return False
    return True


def _live_trim_sheet_candidates(prior: list[Node]) -> list[Node]:
    """Return quilt sheets still live and unconsumed in world space before this node.

    Solid bodies (thicken, extrude, combine, ...) never enter the candidate set. A sheet is
    removed once thickened/solidified or merged away, and a trim_surface supersedes its target
    sheet as the live handle for that underlying surface.
    """
    live: list[Node] = []
    for n in prior:
        ntype = n.get("type")
        if ntype == "thicken":
            surf = n.get("surface")
            live = [item for item in live if item.get("id") != surf]
        elif ntype == "knit_surface":
            raw_surfs = n.get("surfaces")
            surfs = (
                {s for s in raw_surfs if isinstance(s, str)}
                if isinstance(raw_surfs, list)
                else set()
            )
            live = [item for item in live if item.get("id") not in surfs]
            if _is_sheet_producing_node(n):
                live.append(n)
        elif ntype == "trim_surface":
            sb = n.get("surface_bodies")
            explicit = {s for s in sb if isinstance(s, str)} if isinstance(sb, list) else set()
            if explicit:
                live = [item for item in live if item.get("id") not in explicit]
            elif len(live) == 1:
                live = []
            if isinstance(n.get("id"), str):
                live.append(n)
        elif _is_sheet_producing_node(n):
            live.append(n)
    return live


def _planar_sheet_bounds_m(src: Node, sketches: dict[str, Node]) -> tuple[Any, Any]:
    if src.get("type") == "surface_planar":
        _fields(src, "type", "id", "sketch")
        key = src.get("sketch")
    else:
        key = _boundary(src)
    return _rectangle(sketches, str(key))


def checked_knit_tolerance_mm(
    node: Node, prior: list[Node], sketches: dict[str, Node]
) -> float | None:
    """Prove a shared full edge for two XY rectangles before requesting native JOIN."""
    if "knit_tolerance" not in node:
        return None
    tol = node["knit_tolerance"]
    refs = node["surfaces"]
    sheets = {n["id"]: n for n in prior if n.get("type") in ("surface_planar", "surface_fill")}
    if (
        not is_finite_number(tol)
        or tol <= 0
        or len(refs) != 2
        or len(set(refs)) != 2
        or not all(r in sheets for r in refs)
    ):
        raise SurfaceGap(
            "Cannot prove knit_tolerance.", "Use two distinct planar sheets and positive metres."
        )
    (a, b), (c, d) = [_planar_sheet_bounds_m(sheets[r], sketches) for r in refs]
    for i, j in ((0, 1), (1, 0)):
        if a[j] == c[j] and b[j] == d[j]:
            gap = max(c[i] - b[i], a[i] - d[i])
            if 0 <= gap <= tol:
                return m_to_mm(tol)
    raise SurfaceGap(
        "No full shared edge within knit_tolerance.",
        "Check sheet limits without widening tolerance.",
    )


def _resolve_trim_sheet(prior: list[Node], node: Node, *, purpose: str = "trim") -> Node:
    subject = "Trim target" if purpose == "trim" else "Offset source"
    sb = node.get("surface_bodies")
    prior_by_id = {n.get("id"): n for n in prior if isinstance(n.get("id"), str)}
    if sb is not None:
        if not (isinstance(sb, list) and len(sb) == 1 and isinstance(sb[0], str)):
            raise SurfaceGap(
                "Ambiguous trim target.",
                "Set surface_bodies to a single earlier quilt-sheet id, or omit it when exactly one live sheet remains.",
            )
        target_id = sb[0]
        src = prior_by_id.get(target_id)
        if src is None:
            raise SurfaceGap(
                f"Unknown trim target sheet {target_id!r}.",
                "Reference an earlier quilt-producing node id (e.g. surface_sweep, surface_planar, trim_surface) in surface_bodies.",
            )
        if not _is_sheet_producing_node(src):
            raise SurfaceGap(
                f"{subject} sheet id {target_id!r} has non-sheet type {src.get('type')!r}.",
                "surface_bodies must reference a quilt-producing surface node, not a solid feature or sketch.",
            )
        return src
    sources = _live_trim_sheet_candidates(prior)
    if len(sources) != 1:
        source_ids = [str(n.get("id")) for n in sources]
        types = [str(n.get("type")) for n in sources]
        raise SurfaceGap(
            f"{subject} sheet is not unique ({len(sources)} unconsumed sheet prior nodes: "
            f"{source_ids} of types {types}).",
            (
                f"Set surface_bodies=['<sheet_id>'] on {node.get('id')!r} to name the target sheet explicitly"
                + (f" (candidates include {source_ids}). " if source_ids else ". ")
                + _native_planar_route_hint(source_ids, purpose)
            ),
        )
    return sources[0]


def resolve_trim_target_sheet_id(node: Node, prior: list[Node]) -> str:
    """Resolve the earlier quilt-sheet node id targeted by a trim_surface node."""
    return str(_resolve_trim_sheet(prior, node, purpose="trim")["id"])


def _source(
    prior: list[Node],
    sketches: dict[str, Node],
    purpose: str = "trim",
) -> tuple[str, list[float], list[float]]:
    src = _resolve_trim_sheet(prior, {}, purpose=purpose)
    src_type = src.get("type")
    if src_type not in ("surface_planar", "surface_fill"):
        source_ids = [str(src.get("id"))] if src.get("id") else []
        raise SurfaceGap(
            f"{'Trim target' if purpose == 'trim' else 'Offset source'} sheet type '{src_type}' "
            f"is outside the C1 planar {purpose} subset (source id {src.get('id')!r}).",
            _native_planar_route_hint(source_ids, purpose),
        )
    return str(src["id"]), *_planar_sheet_bounds_m(src, sketches)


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


def _arc_3point_geometry_mm(
    prim: Node,
) -> tuple[
    tuple[float, float],
    tuple[float, float],
    tuple[float, float],
    tuple[float, float],
    float,
    int,
]:
    """Validate an ``arc_3point`` primitive and return geometry in mm.

    Returns ``(p1, pm, p2, center, radius_mm, direction)`` where ``direction``
    is ``1`` (CCW) or ``-1`` (CW) along ``p1 -> pm -> p2``.
    """
    _fields(
        prim,
        "kind",
        "x1",
        "y1",
        "xm",
        "ym",
        "x2",
        "y2",
        "eid",
        "construction",
        "driving_radius",
        "lock_center",
        "lock_angles",
    )
    p1 = (m_to_mm(_number(prim.get("x1"))), m_to_mm(_number(prim.get("y1"))))
    pm = (m_to_mm(_number(prim.get("xm"))), m_to_mm(_number(prim.get("ym"))))
    p2 = (m_to_mm(_number(prim.get("x2"))), m_to_mm(_number(prim.get("y2"))))
    if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-5:
        raise SurfaceGap(
            "Degenerate or closed arc_3point segment.",
            "Provide an open arc_3point with distinct start and end points.",
        )
    ax, ay = p1
    bx, by = pm
    cx, cy = p2
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) <= 1e-12:
        raise SurfaceGap(
            "Collinear or degenerate arc_3point segment.",
            "Provide three non-collinear points defining a valid circular arc.",
        )
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    if r <= 0.01:
        raise SurfaceGap("Degenerate sweep arc radius.", "Use an arc radius above 0.01 mm.")
    cross_z = (ax - ux) * (by - uy) - (ay - uy) * (bx - ux)
    if abs(cross_z) <= 1e-12:
        raise SurfaceGap(
            "Degenerate arc_3point midpoint.",
            "Place the arc midpoint strictly between the start and end points.",
        )
    direction = 1 if cross_z > 0 else -1
    a1 = math.atan2(ay - uy, ax - ux)
    am = math.atan2(by - uy, bx - ux)
    a2_ang = math.atan2(cy - uy, cx - ux)
    sweep = (a2_ang - a1) % math.tau if direction > 0 else (a1 - a2_ang) % math.tau
    mid_off = (am - a1) % math.tau if direction > 0 else (a1 - am) % math.tau
    if sweep <= 1e-9 or not (1e-9 < mid_off < sweep - 1e-9):
        raise SurfaceGap(
            "Invalid arc_3point ordering.",
            "Ensure the midpoint lies strictly on the arc from start to end.",
        )
    return p1, pm, p2, (ux, uy), r, direction


def _path_start_and_tangent_mm(path_sk: Node, node_id: str) -> tuple[list[float], list[float]]:
    """Validate a planar open line/arc/arc_3point path sketch and return (start_mm, unit_tangent)."""
    path_origin_mm, path_x, path_y = _ortho_plane_frame(path_sk)
    path_real = _real_profile(path_sk.get("profile"))
    path_ordered = _order_open_chain_2d(path_real, role="path")
    # Validate path entities offline as well (native sweep uses the trajectory sketch label).
    _map_chain_entities(path_ordered, node_id, "t")

    first_prim, first_rev = path_ordered[0]
    s2, e2 = _chain_points_2d_mm(first_prim)
    p1_local, p2_local = (e2, s2) if first_rev else (s2, e2)
    p1_w = _local_to_world3(p1_local, path_origin_mm, path_x, path_y)
    kind = first_prim.get("kind")
    if kind == "line":
        tu = p2_local[0] - p1_local[0]
        tv = p2_local[1] - p1_local[1]
    elif kind == "arc":
        cx_local = m_to_mm(_number(first_prim["cx"]))
        cy_local = m_to_mm(_number(first_prim["cy"]))
        r1 = math.hypot(s2[0] - cx_local, s2[1] - cy_local)
        r2 = math.hypot(e2[0] - cx_local, e2[1] - cy_local)
        if r1 <= 0.01 or abs(r1 - r2) > max(r1, r2) * 0.01 + 1e-3:
            raise SurfaceGap(
                "Degenerate or inconsistent sweep arc radius.",
                "Use an arc radius above 0.01 mm with matching endpoint radii.",
            )
        a_start = math.atan2(p1_local[1] - cy_local, p1_local[0] - cx_local)
        eff_dir = -int(first_prim["dir"]) if first_rev else int(first_prim["dir"])
        tu = -math.sin(a_start) * eff_dir
        tv = math.cos(a_start) * eff_dir
    elif kind == "arc_3point":
        _p1, _pm, _p2, (cx_local, cy_local), _r, direction = _arc_3point_geometry_mm(first_prim)
        a_start = math.atan2(p1_local[1] - cy_local, p1_local[0] - cx_local)
        eff_dir = -direction if first_rev else direction
        tu = -math.sin(a_start) * eff_dir
        tv = math.cos(a_start) * eff_dir
    else:
        raise SurfaceGap(
            f"Unsupported sweep curve kind {kind!r}.",
            "Use only line, arc, and arc_3point segments for the open sweep path chain.",
        )
    tang = [tu * path_x[i] + tv * path_y[i] for i in range(3)]
    tlen = math.sqrt(sum(v * v for v in tang))
    if tlen <= 1e-9:
        raise SurfaceGap(
            "Degenerate path start tangent.", "Use a non-zero-length path start segment."
        )
    return p1_w, [v / tlen for v in tang]


def _sweep_circle(node: Node, sketches: dict[str, Node]) -> Node:
    path_key = node["path"]
    prof_key = node["sketch"]
    path_sk = sketches.get(path_key) if isinstance(path_key, str) else None
    prof_sk = sketches.get(prof_key) if isinstance(prof_key, str) else None
    if not isinstance(path_sk, dict) or not isinstance(prof_sk, dict) or path_key == prof_key:
        raise SurfaceGap(
            "Cannot prove sweep path or profile sketch geometry.",
            "Reference two distinct earlier 2D sketch nodes by id for path and profile.",
        )
    p1_w, tangent_w = _path_start_and_tangent_mm(path_sk, node["id"])
    prof_origin_mm, prof_x, prof_y = _ortho_plane_frame(prof_sk)
    prof_real = _real_profile(prof_sk.get("profile"))
    if len(prof_real) != 1 or prof_real[0].get("kind") != "circle":
        raise SurfaceGap(
            "Ambiguous sketch contour.", "Use exactly one circle without construction entities."
        )
    circle = prof_real[0]
    _fields(circle, "kind", "cx", "cy", "radius", "diameter", "eid")
    if ("radius" in circle) == ("diameter" in circle):
        raise SurfaceGap(
            "Invalid sweep alignment or radius.",
            "Give either radius or diameter for the circular sweep section.",
        )
    r = _number(circle["radius"]) if "radius" in circle else _number(circle["diameter"]) / 2
    if r <= 1e-5:
        raise SurfaceGap("Degenerate sweep section.", "Use radius greater than 0.01 mm.")
    if abs(_dot3(prof_x, tangent_w)) > 1e-3 or abs(_dot3(prof_y, tangent_w)) > 1e-3:
        raise SurfaceGap(
            "Circular section plane is not normal to the path start tangent.",
            "Place the circular section sketch on a plane perpendicular to the path at its start.",
        )
    cx_mm = m_to_mm(_number(circle.get("cx", 0.0)))
    cy_mm = m_to_mm(_number(circle.get("cy", 0.0)))
    circle_center_w = _local_to_world3((cx_mm, cy_mm), prof_origin_mm, prof_x, prof_y)
    if math.dist(circle_center_w, p1_w) > 0.05:
        raise SurfaceGap(
            "Circular section center is not aligned with the sweep path start.",
            "Center the circular section within 0.05 mm of the sweep path start point.",
        )
    # BUG-366: Centered circular sections are rotationally invariant around any
    # trajectory normal; omit profile_frame (and trajectory_start) to avoid
    # trajectory_reversed failures in Creo.
    return dict(
        op="sweep",
        label=node["id"],
        mode="surface",
        trajectory=path_key,
        capped=False,
        profile=[dict(type="circle", name="e1", center=[0, 0], radius=m_to_mm(r))],
    )


def _ortho_plane_frame(sk: Node) -> tuple[list[float], list[float], list[float]]:
    """Validate a general planar 2D sketch frame and return (origin_mm, xdir, ydir)."""
    _fields(sk, *_SKETCH_META_FIELDS)
    frame = sk.get("frame")
    if not isinstance(frame, dict):
        raise SurfaceGap("Unsupported sketch orientation.", "Provide a planar sketch frame.")
    _fields(frame, "origin", "xdir", "ydir")
    origin, xdir, ydir = frame.get("origin"), frame.get("xdir"), frame.get("ydir")
    if not (is_vec3(origin) and is_vec3(xdir) and is_vec3(ydir)):
        raise SurfaceGap("Unsupported sketch orientation.", "Provide finite 3D frame axes.")
    xx, xy, xz = (float(v) for v in xdir)
    yx, yy, yz = (float(v) for v in ydir)
    nx = math.sqrt(xx * xx + xy * xy + xz * xz)
    ny = math.sqrt(yx * yx + yy * yy + yz * yz)
    dot_xy = xx * yx + xy * yy + xz * yz
    if abs(nx - 1.0) > 1e-6 or abs(ny - 1.0) > 1e-6 or abs(dot_xy) > 1e-6:
        raise SurfaceGap("Unsupported sketch orientation.", "Use orthonormal xdir and ydir axes.")
    return _point_mm(origin), [xx, xy, xz], [yx, yy, yz]


def _chain_points_2d_mm(prim: Node) -> tuple[tuple[float, float], tuple[float, float]]:
    kind = prim.get("kind")
    if kind == "line":
        _fields(prim, "kind", "x1", "y1", "x2", "y2", "eid", "construction")
    elif kind == "arc":
        _fields(
            prim,
            "kind",
            "cx",
            "cy",
            "x1",
            "y1",
            "x2",
            "y2",
            "dir",
            "eid",
            "construction",
            "driving_radius",
            "lock_center",
            "lock_angles",
            "radius",
        )
        direction = prim.get("dir")
        if (
            not isinstance(direction, int)
            or isinstance(direction, bool)
            or direction not in (-1, 1)
        ):
            raise SurfaceGap("Invalid arc direction.", "Use dir=1 (CCW) or dir=-1 (CW).")
    elif kind == "arc_3point":
        p1, _pm, p2, _center, _r, _dir = _arc_3point_geometry_mm(prim)
        return p1, p2
    else:
        raise SurfaceGap(
            f"Unsupported sweep curve kind {kind!r}.",
            "Use only line, arc, and arc_3point segments for the open sweep path/profile chain.",
        )
    pts = tuple(
        (m_to_mm(_number(prim[f"{a}"])), m_to_mm(_number(prim[f"{b}"])))
        for a, b in (("x1", "y1"), ("x2", "y2"))
    )
    if math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) <= 1e-5:
        raise SurfaceGap("Degenerate sweep segment.", "Use segments longer than 0.00001 mm.")
    return pts[0], pts[1]


def _order_open_chain_2d(
    prims: list[Node], *, role: str, tol_mm: float = 0.01
) -> list[tuple[Node, bool]]:
    """Order connected line/arc segments into one open chain.

    Returns ``[(prim, reversed_in_chain), ...]``. Fail-closed on branches,
    disconnected loops, or closed loops.
    """
    if not (1 <= len(prims) <= 32):
        raise SurfaceGap(
            f"Invalid {role} segment count.",
            "Use 1..32 connected line/arc segments for the sweep chain.",
        )
    endpoints = [_chain_points_2d_mm(p) for p in prims]

    def dist(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    used = {0}
    ordered: list[tuple[int, bool]] = [(0, False)]
    cur = endpoints[0][1]
    start_pt = endpoints[0][0]
    while len(used) < len(prims):
        candidates = []
        for idx in range(len(prims)):
            if idx in used:
                continue
            s, e = endpoints[idx]
            if dist(s, cur) <= tol_mm:
                candidates.append((idx, False))
            if dist(e, cur) <= tol_mm:
                candidates.append((idx, True))
        # Deduplicate an exactly closed single segment candidate pair
        unique_idxs = sorted({i for i, _ in candidates})
        if not unique_idxs:
            raise SurfaceGap(
                f"Disconnected {role} chain.",
                "Connect consecutive line/arc endpoints within 0.01 mm in one continuous open chain.",
            )
        if len(unique_idxs) > 1:
            raise SurfaceGap(
                f"Branching {role} chain.",
                f"Provide a non-branching single {role} chain without forks.",
            )
        chosen_idx = unique_idxs[0]
        # Prefer forward orientation when both endpoints coincide with current point.
        oriented = [rev for i, rev in candidates if i == chosen_idx]
        rev = False if False in oriented else oriented[0]
        used.add(chosen_idx)
        ordered.append((chosen_idx, rev))
        s, e = endpoints[chosen_idx]
        cur = s if rev else e
    if dist(cur, start_pt) <= tol_mm:
        raise SurfaceGap(
            f"Closed {role} chain.",
            f"Provide an open {role} chain for surface_sweep (closed loops are not lowered here).",
        )
    return [(prims[idx], rev) for idx, rev in ordered]


def _map_chain_entities(ordered: list[tuple[Node, bool]], node_id: str, prefix: str) -> list[Node]:
    out: list[Node] = []
    for idx, (prim, rev) in enumerate(ordered):
        ents, gaps, _warns = map_sketch_profile([prim], node_id=f"{node_id}_{prefix}{idx + 1}")
        if gaps or len(ents) != 1:
            g = gaps[0] if gaps else {}
            raise SurfaceGap(
                g.get("message", f"Cannot map sweep segment {idx + 1} entity."),
                g.get("hint", "Use valid line/arc geometry."),
            )
        ent = dict(ents[0])
        if rev:
            if ent["type"] == "line":
                ent["start"], ent["end"] = list(ent["end"]), list(ent["start"])
            elif ent["type"] == "arc":
                ent["three_points"] = list(reversed(ent["three_points"]))
        ent["name"] = f"{prefix}{idx + 1}"
        out.append(ent)
    return out


def _local_to_world3(
    pt2_mm: tuple[float, float] | list[float],
    origin_mm: list[float],
    xdir: list[float],
    ydir: list[float],
) -> list[float]:
    u, v = float(pt2_mm[0]), float(pt2_mm[1])
    return [origin_mm[i] + u * xdir[i] + v * ydir[i] for i in range(3)]


def _dot3(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _sweep_open_section(node: Node, sketches: dict[str, Node]) -> Node:
    """FEAT-260: open line/arc profile chain along a planar open line/arc/arc_3point path chain."""
    path_key = node["path"]
    path_sk = sketches.get(path_key) if isinstance(path_key, str) else None
    prof_sk = sketches.get(node["sketch"]) if isinstance(node["sketch"], str) else None
    if not isinstance(path_sk, dict) or not isinstance(prof_sk, dict):
        raise SurfaceGap(
            "Cannot prove sweep path or profile sketch geometry.",
            "Reference two earlier 2D sketch nodes by id for path and profile.",
        )
    p1_w, tangent_w = _path_start_and_tangent_mm(path_sk, node["id"])

    prof_origin_mm, prof_x, prof_y = _ortho_plane_frame(prof_sk)
    if abs(_dot3(prof_x, tangent_w)) > 1e-3 or abs(_dot3(prof_y, tangent_w)) > 1e-3:
        raise SurfaceGap(
            "Profile plane is not normal to the path start tangent.",
            (
                "Place the profile sketch on a plane perpendicular to the path at the path start "
                "(or reorder/build the path so its start reaches that plane), or provide a "
                "reviewed native sweep plan with explicit profile_frame."
            ),
        )

    prof_real = _real_profile(prof_sk.get("profile"))
    prof_ordered = _order_open_chain_2d(prof_real, role="profile")
    prof_entities = _map_chain_entities(prof_ordered, node["id"], "p")
    rel = [prof_origin_mm[i] - p1_w[i] for i in range(3)]
    du, dv = _dot3(rel, prof_x), _dot3(rel, prof_y)
    for ent in prof_entities:
        if ent["type"] == "line":
            ent["start"] = [ent["start"][0] + du, ent["start"][1] + dv]
            ent["end"] = [ent["end"][0] + du, ent["end"][1] + dv]
        elif ent["type"] == "arc":
            ent["three_points"] = [[p[0] + du, p[1] + dv] for p in ent["three_points"]]

    op = dict(
        op="sweep",
        label=node["id"],
        mode="surface",
        trajectory=path_key,
        capped=False,
        profile=prof_entities,
        profile_frame={"u_axis": list(prof_x), "v_axis": list(prof_y)},
        trajectory_start="start",
    )
    return op


def _sweep(node: Node, sketches: dict[str, Node]) -> tuple[Node, str]:
    twist_ctrl = node.get("twist_ctrl")
    twist_angle = node.get("twist_angle")
    if twist_ctrl not in (None, "none", "follow_path", "constant_normal") or (
        twist_angle is not None
        and (not is_finite_number(twist_angle) or abs(float(twist_angle)) > 1e-12)
    ):
        raise SurfaceGap(
            "Twisted surface_sweep (twist_ctrl/twist_angle) is not natively supported in Creo ProTK.",
            "Remove twist_ctrl/twist_angle or rebuild with an explicit multi-section blend.",
            code="GAP_UNSUPPORTED_SUBMODE",
        )
    _fields(node, "type", "id", "sketch", "path")
    prof_sk = sketches.get(node["sketch"]) if isinstance(node["sketch"], str) else None
    real = _real_profile(prof_sk.get("profile")) if isinstance(prof_sk, dict) else []
    is_circle_profile = len(real) == 1 and real[0].get("kind") == "circle"
    if is_circle_profile:
        return _sweep_circle(node, sketches), "INLINE_SWEEP_SECTION"
    op = _sweep_open_section(node, sketches)
    return op, "INLINE_OPEN_CHAIN_SWEEP_SECTION"


def _resolve_planar_trim_bounds(
    target_id: str, prior: list[Node], sketches: dict[str, Node]
) -> tuple[list[float], list[tuple[float, float]]]:
    """Walk backward across planar/fill/trim nodes to recover trimmed XY bounds (mm)."""
    by_id = {n["id"]: n for n in prior if isinstance(n, dict) and isinstance(n.get("id"), str)}
    cur_id = target_id
    chain: list[Node] = []
    seen_ids: set[str] = set()
    while True:
        if cur_id in seen_ids or cur_id not in by_id:
            raise SurfaceGap(
                f"Cannot trace planar bounds for trim target {target_id!r}.",
                "Reference an earlier surface_planar, surface_fill, or cascaded trim_surface.",
            )
        seen_ids.add(cur_id)
        n = by_id[cur_id]
        ntype = n.get("type")
        if ntype in ("surface_planar", "surface_fill"):
            if ntype == "surface_planar":
                _fields(n, "id", "type", "sketch")
                key = n.get("sketch")
            else:
                key = _boundary(n)
            if not isinstance(key, str) or key not in sketches:
                raise SurfaceGap(
                    "Missing trim contour.", "Reference an earlier rectangular sketch."
                )
            origin, rect = _section_xy(sketches[key], "rectangle")
            _fields(rect, "kind", "cx", "cy", "width", "height")
            center = _point_mm([rect.get("cx", 0), rect.get("cy", 0), 0])
            dims = _point_mm([rect.get("width"), rect.get("height"), 0])
            bounds = [
                (origin[i] + center[i] - dims[i] / 2, origin[i] + center[i] + dims[i] / 2)
                for i in (0, 1)
            ]
            break
        if ntype == "trim_surface":
            chain.append(n)
            sb = n.get("surface_bodies")
            if isinstance(sb, list) and len(sb) == 1 and isinstance(sb[0], str):
                cur_id = sb[0]
                continue
            # Sketch-tool trim without explicit surface_bodies: locate sole base before it.
            pos_n = next((idx for idx, x in enumerate(prior) if x is n), 0)
            src_id, lo, hi = _source(prior[:pos_n], sketches)
            origin = [0.0, 0.0, 0.0]
            bounds = [(m_to_mm(lo[0]), m_to_mm(hi[0])), (m_to_mm(lo[1]), m_to_mm(hi[1]))]
            break
        raise SurfaceGap(
            f"Unsupported trim target node type {ntype!r} for {cur_id!r}.",
            "C1 datum trim targets only an XY surface_planar, surface_fill, or cascaded "
            "trim_surface listed in surface_bodies. For freeform sheets such as surface_sweep "
            "or surface_extrude, use a native creo_execute_plan stage with "
            "surface_trim(target={'kind':'quilt_feature','label':<target_id>}, "
            "tool={'kind':'sketch','label':...} or {'kind':'datum_plane','label':...}, "
            "keep_near_point=[x_mm,y_mm,z_mm]) and keep pick_points[0] off the tool.",
        )

    # Replay prior trims in chronological order to narrow bounds cleanly.
    for prev_trim in reversed(chain):
        tool = prev_trim.get("trim_tool")
        picks = prev_trim.get("pick_points")
        if not isinstance(picks, list) or len(picks) != 1 or not is_vec3(picks[0]):
            continue
        pick_mm = _point_mm(picks[0])
        if isinstance(tool, dict) and tool.get("datum") in ("right", "top"):
            axis = DATUM_TO_NORMAL_AXIS[tool["datum"]]
            i = 0 if axis == "x" else 1
            cut = m_to_mm(tool["offset"])
            lo_b, hi_b = bounds[i]
            if lo_b < cut < hi_b:
                if pick_mm[i] < cut:
                    bounds[i] = (lo_b, cut)
                else:
                    bounds[i] = (cut, hi_b)
        elif isinstance(tool, str) and tool in sketches:
            try:
                x_m, _a, _b = _vertical(_primitive(sketches, tool, "line"))
                cut = m_to_mm(x_m)
                lo_b, hi_b = bounds[0]
                if lo_b < cut < hi_b:
                    bounds[0] = (lo_b, cut) if pick_mm[0] < cut else (cut, hi_b)
            except SurfaceGap:
                pass
    return origin, bounds


def _trim_datum(
    node: Node, prior: list[Node], sketches: dict[str, Node], reserved: set[str]
) -> list[Node]:
    _fields(node, "id", "type", "surface_bodies", "trim_tool", "pick_points", "keep", "mutual")
    sb = node.get("surface_bodies")
    if (
        node.get("mutual", False) is not False
        or not isinstance(sb, list)
        or len(sb) != 1
        or not isinstance(sb[0], str)
    ):
        raise SurfaceGap(
            "Ambiguous trim target.",
            "List one earlier surface_planar, surface_fill, or trim_surface id in surface_bodies. Disable mutual trim.",
        )
    target_id = sb[0]
    origin, bounds = _resolve_planar_trim_bounds(target_id, prior, sketches)
    tool = node.get("trim_tool")
    if not isinstance(tool, dict) or tool.get("datum") not in ("right", "top"):
        raise SurfaceGap(
            "Unsupported trim tool.", "Use a right or top datum with a positive offset."
        )
    _fields(tool, "datum", "offset")
    offset = tool.get("offset")
    if not is_finite_number(offset) or not 0 < offset <= 1000:
        raise SurfaceGap(
            "Invalid datum offset.", "Provide a positive offset in meters within the sheet bounds."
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
            "Cross the remaining sheet region and sample its face >0.01 mm away from the cut and edges.",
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
            target=dict(kind="quilt_feature", label=target_id),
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
    _fields(
        node,
        "id",
        "type",
        "trim_tool",
        "surface_bodies",
        "keep_or_remove",
        "keep",
        "mutual",
        "pick_points",
        "sew_surface",
    )
    picks = node.get("pick_points")
    if (
        node.get("mutual", False) is not False
        or node.get("sew_surface", False) is not False
        or node.get("keep_or_remove", "keep") != "keep"
        or node.get("keep", True) is not True
        or not isinstance(picks, list)
        or len(picks) != 1
        or not is_vec3(picks[0])
    ):
        raise SurfaceGap(
            "Unsupported trim region selection.",
            "Use ordinary keep trim (keep_or_remove='keep') with one interior point and no sewing.",
        )
    tool = node.get("trim_tool")
    if tool in ("front", "right", "top"):
        raise SurfaceGap(
            "Ambiguous datum tool.",
            "Name a crossing line sketch or planar sheet with a non-datum id.",
        )
    prior_by_id = {
        n.get("id"): n for n in prior if isinstance(n, dict) and isinstance(n.get("id"), str)
    }
    tool_node = prior_by_id.get(tool) if isinstance(tool, str) else None
    if not isinstance(tool, str) or tool_node is None:
        raise SurfaceGap(
            "Unsupported trim tool sketch.",
            "Reference an earlier 2D sketch or planar sheet (surface_planar/surface_fill) id "
            "in trim_tool (or pass a datum dict to trim_tool).",
        )

    src = _resolve_trim_sheet(prior, node, purpose="trim")
    source = str(src["id"])
    if tool == source:
        raise SurfaceGap(
            "Trim target and tool must be distinct.",
            "Reference a different earlier sketch or planar sheet in trim_tool.",
        )

    tool_type = tool_node.get("type")
    if tool_type in ("surface_planar", "surface_fill"):
        if tool_type == "surface_planar":
            _fields(tool_node, "id", "type", "sketch")
            tool_sk_id = tool_node.get("sketch")
        else:
            tool_sk_id = _boundary(tool_node)
        tool_sk = sketches.get(tool_sk_id) if isinstance(tool_sk_id, str) else None
        if not isinstance(tool_sk, dict) or not _real_profile(tool_sk.get("profile")):
            raise SurfaceGap(
                f"Trim tool planar sheet {tool!r} lacks a non-empty driving 2D sketch.",
                "Define the planar trim sheet from an earlier sketch with real profile entities.",
            )
        tool_origin_mm, tool_x, tool_y = _ortho_plane_frame(tool_sk)
        tool_normal = [
            tool_x[1] * tool_y[2] - tool_x[2] * tool_y[1],
            tool_x[2] * tool_y[0] - tool_x[0] * tool_y[2],
            tool_x[0] * tool_y[1] - tool_x[1] * tool_y[0],
        ]
        pick_mm = pt3_m_to_mm(picks[0])
        signed_dist_mm = _dot3([pick_mm[i] - tool_origin_mm[i] for i in range(3)], tool_normal)
        if abs(signed_dist_mm) <= 1e-3:
            raise SurfaceGap(
                "Trim pick_points[0] lies on the trimming plane.",
                "Place pick_points[0] strictly off the trimming plane (>0.001 mm) on the side to keep.",
            )
        # Associative quilt-to-quilt trim: avoids TRIM_TOOL_AS_DATUM decoupling.
        # FEAT-269: for planar quilt tools (surface_planar/surface_fill) whose plane
        # normal is known analytically (tool_x x tool_y), derive keep_side directly
        # from signed_dist_mm (matching native/trim_keep_point.h: Positive -> "one",
        # Negative -> "two"). This bypasses native surface_trim.cpp keep_point_project
        # UV-contour false-negative rejections on swept toroidal quilts.
        keep_side = "one" if signed_dist_mm > 0.0 else "two"
        return [
            dict(
                op="surface_trim",
                label=label,
                target=dict(kind="quilt_feature", label=source),
                tool=dict(kind="quilt_feature", label=tool),
                keep_side=keep_side,
            )
        ]

    if tool_type != "sketch" or tool not in sketches:
        raise SurfaceGap(
            f"Unsupported trim tool {tool!r} of type {tool_type!r}.",
            "Reference an earlier 2D sketch or planar sheet (surface_planar/surface_fill) id "
            "in trim_tool (or pass a datum dict to trim_tool).",
        )
    if not _real_profile(sketches[tool].get("profile")):
        raise SurfaceGap(
            f"Trim tool sketch {tool!r} has no real profile entities.",
            "Provide a non-construction line, curve, or closed sketch profile as the trim tool.",
        )

    # Keep the exact datum-plane shortcut for canonical XY vertical-line cuts on an
    # XY planar/fill sheet; all other target sheets / sketch tools lower to native
    # surface_trim via the FEAT-241 sketch-curtain expansion.
    lo: Any = None
    hi: Any = None
    x: Any = None
    a: Any = None
    b: Any = None
    px: Any = None
    py: Any = None
    pz: Any = None
    if src.get("type") in ("surface_planar", "surface_fill"):
        try:
            lo, hi = _planar_sheet_bounds_m(src, sketches)
            x, a, b = _vertical(_primitive(sketches, tool, "line"))
            px, py, pz = picks[0]
        except SurfaceGap:
            lo = hi = None
            x = a = b = None
            px = py = pz = None
    if x is not None and px is not None and abs(px - x) <= 1e-5:
        raise SurfaceGap(
            "Trim pick does not identify a unique side.", "Pick a point inside one region."
        )
    if (
        lo is not None
        and hi is not None
        and x is not None
        and a is not None
        and b is not None
        and px is not None
        and py is not None
        and pz is not None
        and x > 1e-5
        and a <= lo[1]
        and b >= hi[1]
        and lo[0] + 1e-5 < x < hi[0] - 1e-5
        and pz == 0
        and lo[0] + 1e-5 < px < hi[0] - 1e-5
        and lo[1] + 1e-5 < py < hi[1] - 1e-5
        and abs(px - x) > 1e-5
    ):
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

    warnings.append(
        dict(
            node_id=label,
            code="TRIM_TOOL_AS_SKETCH_CURTAIN",
            message=(
                "Sketch trim lowered to native surface_trim via the FEAT-241 sketch-curtain "
                "surface extrude; pick_points[0] selects the retained side."
            ),
        )
    )
    return [
        dict(
            op="surface_trim",
            label=label,
            target=dict(kind="quilt_feature", label=source),
            tool=dict(kind="sketch", label=tool),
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
        op, warn_code = _sweep(node, sketches)
        if warn_code == "INLINE_SWEEP_SECTION":
            message = (
                f"Trajectory remains associatively linked to '{node['path']}', but the circular "
                "section is embedded inline (PRO_SEC_SKETCH; profile_frame omitted per BUG-366 "
                "to stay invariant to trajectory_reversed). Editing the separate section sketch "
                "will not update the sweep; disclose this in dependency_audit.feature_substitutions[] "
                "for L4 edit trials."
            )
        else:
            message = (
                "FEAT-260: open line/arc section embedded inline and placed relative to the "
                "trajectory chain start via profile_frame (profile sketch axes). Editing the "
                "separate profile sketch will not update the sweep; verify "
                "sweep_geometry.trajectory_start_verified and profile_frame_alignment."
            )
        warnings.append(dict(node_id=label, code=warn_code, message=message))
        return [op]
    if kind == "surface_fill":
        key = _boundary(node)
        _rectangle(sketches, key)
        return [dict(op="surface_fill", label=label, sketch=key)]
    if kind == "surface_offset":
        source, lo, hi = _source(prior, sketches, purpose="offset")
        _fields(node, "type", "id", "surface", "distance", "reversed", "closed")
        distance = _number(node["distance"])
        if node["surface"] != source or distance <= 1e-5:
            raise SurfaceGap(
                "Invalid offset reference or distance.",
                "Select the sole planar sheet and offset it by more than 0.01 mm.",
            )
        # Native surface_offset uses PRO_THIN and would close the sheet.
        if node.get("closed", False) is not False:
            raise SurfaceGap("Expected open sheet.", "Set closed=false.")
        src_node = _resolve_trim_sheet(prior, {}, purpose="offset")
        source_sketch = (
            src_node.get("sketch")
            if src_node.get("type") == "surface_planar"
            else _boundary(src_node)
        )
        if not isinstance(source_sketch, str) or source_sketch not in sketches:
            raise SurfaceGap(
                "Offset source sketch is not an earlier local sketch.",
                "Reference a surface_planar or surface_fill built on an earlier 2D sketch.",
            )
        z = m_to_mm(distance) * (-1 if node.get("reversed") else 1)
        key = make_unique_label(label, "_section", reserved)
        warnings.append(
            dict(
                node_id=label,
                code="RELATION_LINKED_PLANAR_OFFSET",
                message=(
                    "Open offset sheet lowered to a translated surface_fill whose boundary "
                    "sketch is slaved to the source sketch with native part relations "
                    "(FEAT-270): editing the source outline or the offset-plane height moves "
                    "the offset sheet. Toolkit documents only a PRO_THIN solid thicken for a "
                    "quilt offset, so there is no native offset-surface feature history."
                ),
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
            dict(op="surface_fill", label=label, sketch=key, follow_sketch=source_sketch),
        ]
    if kind == "trim_surface":
        if isinstance(node.get("trim_tool"), dict):
            return _trim_datum(node, prior, sketches, reserved)
        return _trim_sketch(node, prior, sketches, reserved, warnings)
    raise SurfaceGap(f"Unsupported surface node {kind!r}.", "Use a reviewed native plan.")
