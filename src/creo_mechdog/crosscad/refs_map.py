"""Frame, canonical datum, axis, and geometric-anchor mapping for CrossCAD (MIT)."""

from __future__ import annotations

from typing import Any

from creo_mechdog.crosscad.units import (
    is_positive_number,
    is_vec3,
    m_to_mm,
    normalize_vec3,
    pt3_m_to_mm,
    vec_cross,
    vec_norm,
)

# Canonical SW Y-up datum plane mapping (D4: sketch.frame always overrides ref when present).
# SW world coordinates: front = XY (+Z), top = XZ (+Y), right = YZ (+X).
DATUM_TO_CREO_PLANE: dict[str, str] = {
    "front": "XY",
    "top": "XZ",
    "right": "YZ",
}

DATUM_TO_NORMAL_AXIS: dict[str, str] = {
    "front": "z",
    "top": "y",
    "right": "x",
}

DATUM_TO_NORMAL_VEC: dict[str, list[float]] = {
    "front": [0.0, 0.0, 1.0],
    "top": [0.0, 1.0, 0.0],
    "right": [1.0, 0.0, 0.0],
}

# SW canonical right-handed sketch frames matching world (X, Y, Z) directly.
# Notice top (XZ) has normal +Y = [1,0,0] x [0,0,-1], whereas Creo's built-in XZ
# datum plane points along -Y.
SW_DATUM_FRAMES: dict[str, tuple[list[float], list[float]]] = {
    "front": ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0]),
    "top": ([1.0, 0.0, 0.0], [0.0, 0.0, -1.0]),
    "right": ([0.0, 0.0, -1.0], [0.0, 1.0, 0.0]),
}

# Orthogonal datum pairs used to place planar holes on a canonical datum.
DATUM_ORTHO_AXES: dict[str, tuple[str, str]] = {
    "front": ("x", "y"),
    "top": ("x", "z"),
    "right": ("y", "z"),
}

CANONICAL_AXIS_VEC: dict[str, list[float]] = {
    "x": [1.0, 0.0, 0.0],
    "y": [0.0, 1.0, 0.0],
    "z": [0.0, 0.0, 1.0],
}

# Axis pair -> canonical datum pairs for datum_axis intersection.
WORLD_AXIS_TO_DATUMS: dict[str, tuple[str, str]] = {
    "X": ("front", "top"),
    "Y": ("front", "right"),
    "Z": ("top", "right"),
}

DEFAULT_EDGE_TOL_MM = 0.5
DEFAULT_SURFACE_TOL_MM = 0.5


def make_unique_label(base: str, suffix: str, used: set[str]) -> str:
    """Create a deterministic label matching ^[a-z][a-z0-9_]{0,27}$ without collisions."""
    clean_base = "".join(ch if (ch.islower() or ch.isdigit() or ch == "_") else "_" for ch in base)
    if not clean_base or not clean_base[0].islower():
        clean_base = f"n_{clean_base}"
    clean_suffix = "".join(
        ch if (ch.islower() or ch.isdigit() or ch == "_") else "_" for ch in suffix
    )
    max_base = max(1, 28 - len(clean_suffix))
    candidate = f"{clean_base[:max_base]}{clean_suffix}"
    if candidate not in used:
        used.add(candidate)
        return candidate
    idx = 2
    while True:
        tail = f"{clean_suffix}_{idx}"
        max_b = max(1, 28 - len(tail))
        candidate = f"{clean_base[:max_b]}{tail}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        idx += 1


def frame_to_analytic_plane(frame: dict[str, Any]) -> dict[str, Any]:
    """Convert an orthonormal meter-space sketch frame to a Creo analytic plane dict."""
    return {
        "origin": pt3_m_to_mm(frame["origin"]),
        "u_axis": [float(c) for c in frame["xdir"]],
        "v_axis": [float(c) for c in frame["ydir"]],
    }


def sw_datum_to_analytic_plane(datum: str, offset_m: float = 0.0) -> dict[str, Any]:
    """Build a Creo analytic plane matching SW's right-handed canonical datum frame.

    Using an explicit frame guarantees ``top`` extrudes toward ``+Y`` (matching SW),
    avoiding the opposite normal of Creo's built-in ``XZ`` datum (``[0, -1, 0]``).
    """
    normal = DATUM_TO_NORMAL_VEC[datum]
    u_axis, v_axis = SW_DATUM_FRAMES[datum]
    offset_mm = m_to_mm(offset_m)
    origin_mm = [axis * offset_mm for axis in normal]
    return {
        "origin": origin_mm,
        "u_axis": list(u_axis),
        "v_axis": list(v_axis),
    }


def normal_to_analytic_plane(origin_m: list[float], axis: list[float]) -> dict[str, Any]:
    """Build a right-handed orthonormal analytic plane (mm) centered at origin with given normal."""
    n = normalize_vec3(axis)
    seed = [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0]
    u = normalize_vec3(vec_cross(n, seed))
    v = normalize_vec3(vec_cross(n, u))
    return {
        "origin": pt3_m_to_mm(origin_m),
        "u_axis": u,
        "v_axis": v,
    }


def _normalize_adjacent_normals(anchor: dict[str, Any]) -> list[list[float]] | None:
    raw = anchor.get("adjacent_normals")
    if not isinstance(raw, (list, tuple)) or not 1 <= len(raw) <= 2:
        return None
    out: list[list[float]] = []
    for item in raw:
        if not is_vec3(item) or vec_norm(item) <= 1e-12:
            return None
        out.append(normalize_vec3(item))
    return out


def edge_anchor_to_ref(anchor: dict[str, Any]) -> dict[str, Any]:
    """Map an exchange-profile edge anchor to a Creo geometry_selector (point or circle)."""
    tol_mm = m_to_mm(anchor["snap_tol"]) if is_positive_number(anchor.get("snap_tol")) else None
    if tol_mm is None or tol_mm <= 0.0:
        tol_mm = DEFAULT_EDGE_TOL_MM
    full_loop = anchor.get("full_loop") is True
    adj_normals = _normalize_adjacent_normals(anchor)
    if is_vec3(anchor.get("center_mm")) or is_vec3(anchor.get("center")):
        center_mm = (
            [float(v) for v in anchor["center_mm"]]
            if is_vec3(anchor.get("center_mm"))
            else pt3_m_to_mm(anchor["center"])
        )
        selector: dict[str, Any] = {
            "kind": "geometry_selector",
            "target": "edge",
            "center_mm": center_mm,
            "tolerance_mm": tol_mm,
        }
        if is_positive_number(anchor.get("radius_mm")):
            selector["radius_mm"] = float(anchor["radius_mm"])
        elif is_positive_number(anchor.get("radius")):
            selector["radius_mm"] = m_to_mm(anchor["radius"])
        axis = anchor.get("axis")
        if is_vec3(axis) and vec_norm(axis) > 1e-12:
            selector["axis"] = normalize_vec3(axis)
        if isinstance(anchor.get("full_circle"), bool):
            selector["full_circle"] = anchor["full_circle"]
        elif full_loop or anchor.get("kind") == "circle":
            selector["full_circle"] = True
        policy = anchor.get("circle_policy")
        if policy in ("all_matching", "single", "nearest"):
            selector["circle_policy"] = policy
        if adj_normals is not None:
            selector["adjacent_normals"] = adj_normals
        return {"edge": selector}
    if anchor.get("kind") == "circle" or full_loop:
        # BUG-391 / RFC-004 P0-4: revolved seam vertices meet 2 half-circle arcs + 1 straight
        # seam line; filter to curve_type='circle' when kind=='circle' and merge complementary
        # half-arcs deterministically (propagating tangent chains when full_loop=true).
        ef: dict[str, Any] = {
            "kind": "edge_filter",
            "curve_type": "circle" if anchor.get("kind") == "circle" else "any",
            "near_point_mm": pt3_m_to_mm(anchor["near"]),
            "tolerance_mm": tol_mm,
            "expected_count": 1,
            "expected_count_mode": "closest",
            "merge_same_circle": True,
        }
        if is_positive_number(anchor.get("radius_mm")):
            ef["circle_radius_mm"] = float(anchor["radius_mm"])
        elif is_positive_number(anchor.get("radius")):
            ef["circle_radius_mm"] = m_to_mm(anchor["radius"])
        if full_loop:
            ef["propagate_tangent_chain"] = True
        if adj_normals is not None:
            ef["adjacent_normals"] = adj_normals
        return {"edge": ef}
    selector_pt: dict[str, Any] = {
        "kind": "geometry_selector",
        "target": "edge",
        "point_mm": pt3_m_to_mm(anchor["near"]),
        "tolerance_mm": tol_mm,
        "ambiguity": "nearest",
    }
    if adj_normals is not None:
        selector_pt["adjacent_normals"] = adj_normals
    return {"edge": selector_pt}


def surface_anchor_to_ref(anchor: dict[str, Any]) -> dict[str, Any]:
    """Map an exchange-profile surface anchor to a Creo surface geometry_selector."""
    tol_mm = m_to_mm(anchor["snap_tol"]) if is_positive_number(anchor.get("snap_tol")) else None
    if tol_mm is None or tol_mm <= 0.0:
        tol_mm = DEFAULT_SURFACE_TOL_MM
    selector: dict[str, Any] = {
        "kind": "geometry_selector",
        "target": "surface",
        "points_mm": [pt3_m_to_mm(anchor["near"])],
        "tolerance_mm": tol_mm,
    }
    direction = anchor.get("dir")
    has_axis = is_vec3(direction) and vec_norm(direction) > 1e-12
    if has_axis:
        selector["axis"] = normalize_vec3(direction)
    radius = anchor.get("radius")
    if has_axis and is_positive_number(radius):
        selector["radius_mm"] = m_to_mm(radius)
    return selector


def datum_pair_to_axis_refs(datums: list[str]) -> list[dict[str, Any]]:
    """Convert two distinct canonical datum names to Creo datum_axis intersection refs."""
    return [{"kind": "datum_plane", "axis": DATUM_TO_NORMAL_AXIS[d]} for d in datums]
