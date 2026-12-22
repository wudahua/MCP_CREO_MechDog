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

# Canonical datum plane mapping (D4: sketch.frame always overrides ref when present).
DATUM_TO_CREO_PLANE: dict[str, str] = {
    "top": "XY",
    "front": "XZ",
    "right": "YZ",
}

DATUM_TO_NORMAL_AXIS: dict[str, str] = {
    "top": "z",
    "front": "y",
    "right": "x",
}

DATUM_TO_NORMAL_VEC: dict[str, list[float]] = {
    "top": [0.0, 0.0, 1.0],
    "front": [0.0, 1.0, 0.0],
    "right": [1.0, 0.0, 0.0],
}

# Orthogonal datum pairs used to place planar holes on a canonical datum.
DATUM_ORTHO_AXES: dict[str, tuple[str, str]] = {
    "top": ("x", "y"),
    "front": ("x", "z"),
    "right": ("y", "z"),
}

CANONICAL_AXIS_VEC: dict[str, list[float]] = {
    "x": [1.0, 0.0, 0.0],
    "y": [0.0, 1.0, 0.0],
    "z": [0.0, 0.0, 1.0],
}

# Axis pair -> canonical datum pairs for datum_axis intersection.
WORLD_AXIS_TO_DATUMS: dict[str, tuple[str, str]] = {
    "X": ("top", "front"),
    "Y": ("top", "right"),
    "Z": ("front", "right"),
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


def edge_anchor_to_ref(anchor: dict[str, Any]) -> dict[str, Any]:
    """Map an exchange-profile edge anchor to a Creo point_mm geometry_selector."""
    tol_mm = m_to_mm(anchor["snap_tol"]) if is_positive_number(anchor.get("snap_tol")) else None
    if tol_mm is None or tol_mm <= 0.0:
        tol_mm = DEFAULT_EDGE_TOL_MM
    return {
        "edge": {
            "kind": "geometry_selector",
            "target": "edge",
            "point_mm": pt3_m_to_mm(anchor["near"]),
            "tolerance_mm": tol_mm,
        }
    }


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
    if is_vec3(direction) and vec_norm(direction) > 1e-12:
        selector["axis"] = normalize_vec3(direction)
    radius = anchor.get("radius")
    if is_positive_number(radius):
        selector["radius_mm"] = m_to_mm(radius)
    return selector


def datum_pair_to_axis_refs(datums: list[str]) -> list[dict[str, Any]]:
    """Convert two distinct canonical datum names to Creo datum_axis intersection refs."""
    return [{"kind": "datum_plane", "axis": DATUM_TO_NORMAL_AXIS[d]} for d in datums]
