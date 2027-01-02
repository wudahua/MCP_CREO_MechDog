"""FEAT-299 Phase 4A: Pure-Python B-Rep design intent inference for dumb imports.

Infers holes (through / blind / counterbore / countersunk / stepped bores),
coaxial axis families, linear/circular hole patterns, global symmetry planes,
and thin-wall opposing face pairs directly from B-Rep ``surfaces`` and
``bounding_box_mm`` (adapted from MD06/MD07 recognition geometry logic).

Epistemic guardrail: EVERY inferred record is strictly tagged
``source="inferred"`` with a deterministic ``confidence`` in ``(0.0, 1.0]``.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from creo_mechdog.results.model_summary import (
    _PRO_SRF_TYPE_NAMES,
    _axis_distance,
    _vec_cross,
    _vec_dot,
    _vec_norm,
)

SCHEMA_VERSION = 1


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def _safe_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _vec3(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    coords = [_safe_float(c) for c in value]
    if any(c is None for c in coords):
        return None
    return [float(c) for c in coords if c is not None]


def _unit_vec3(value: Any) -> list[float] | None:
    v = _vec3(value)
    if v is None:
        return None
    n = _vec_norm(v)
    if n <= 1e-12:
        return None
    return [c / n for c in v]


def _canonical_axis(axis: list[float]) -> list[float]:
    for c in axis:
        if abs(c) > 1e-6:
            return [-x for x in axis] if c < 0 else list(axis)
    return list(axis)


def _surface_type_name(srf: dict[str, Any]) -> str:
    tn = srf.get("type_name")
    if isinstance(tn, str) and tn.strip():
        return tn.strip().lower()
    t = _safe_int(srf.get("type"))
    if t is not None and t in _PRO_SRF_TYPE_NAMES:
        return _PRO_SRF_TYPE_NAMES[t]
    return "unknown"


def _dist3(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _is_featureless_import(features: list[dict[str, Any]], surfaces: list[dict[str, Any]]) -> bool:
    if len(surfaces) < 3:
        return False
    non_datum = []
    for f in features:
        tn = str(f.get("type_name") or "").lower()
        tc = _safe_int(f.get("type"))
        if tn in ("datum_plane", "datum_axis", "datum_point", "datum_csys", "other"):
            continue
        if tc in (923, 924, 926, 979):
            continue
        non_datum.append(f)
    if not non_datum:
        return True
    import_like = sum(
        1
        for f in non_datum
        if "import" in str(f.get("type_name") or "").lower()
        or "import" in str(f.get("name") or "").lower()
        or "idp" in str(f.get("name") or "").lower()
        or "base" in str(f.get("name") or "").lower()
    )
    return import_like == len(non_datum) or (len(non_datum) == 1 and len(surfaces) >= 6)


def _bbox_bounds(inspection: dict[str, Any]) -> tuple[list[float], list[float]] | None:
    bb = inspection.get("bounding_box_mm")
    if not isinstance(bb, dict):
        return None
    lo = _vec3(bb.get("min"))
    hi = _vec3(bb.get("max"))
    if lo is None or hi is None:
        return None
    return lo, hi


def _project_bbox_extent(
    lo: list[float], hi: list[float], axis: list[float]
) -> tuple[float, float]:
    corners = [
        [
            lo[0] if (mask & 1) == 0 else hi[0],
            lo[1] if (mask & 2) == 0 else hi[1],
            lo[2] if (mask & 4) == 0 else hi[2],
        ]
        for mask in range(8)
    ]
    vals = [_vec_dot(c, axis) for c in corners]
    return min(vals), max(vals)


def _are_coaxial(
    ax_a: list[float], org_a: list[float], ax_b: list[float], org_b: list[float]
) -> bool:
    if abs(_vec_dot(ax_a, ax_b)) < math.cos(math.radians(1.0)):
        return False
    return _axis_distance(org_b, org_a, ax_a) < 0.05


def _infer_coaxial_families(surfaces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for s in surfaces:
        st = _surface_type_name(s)
        if st not in ("cylinder", "cone"):
            continue
        sid = _safe_int(s.get("id"))
        ax = _unit_vec3(s.get("axis"))
        org = _vec3(s.get("axis_midpoint_mm")) or _vec3(s.get("origin"))
        if sid is None or ax is None or org is None:
            continue
        ax = _canonical_axis(ax)
        start = _vec3(s.get("axis_start_mm"))
        end = _vec3(s.get("axis_end_mm"))
        items.append(
            {
                "id": sid,
                "type": st,
                "axis": ax,
                "origin": org,
                "start": start,
                "end": end,
                "radius": _safe_float(s.get("radius") or s.get("radius_mm")),
                "area": _safe_float(s.get("area_mm2")),
            }
        )

    used: set[int] = set()
    families: list[dict[str, Any]] = []
    for i, a in enumerate(items):
        if a["id"] in used:
            continue
        group = [a]
        used.add(a["id"])
        for b in items[i + 1 :]:
            if b["id"] in used:
                continue
            if _are_coaxial(a["axis"], a["origin"], b["axis"], b["origin"]):
                group.append(b)
                used.add(b["id"])
        if len(group) >= 2:
            radii = sorted({round(g["radius"], 4) for g in group if g["radius"] is not None})
            families.append(
                {
                    "source": "inferred",
                    "confidence": 0.88,
                    "axis": [round(x, 6) for x in a["axis"]],
                    "origin_mm": [round(x, 4) for x in a["origin"]],
                    "surface_ids": sorted(g["id"] for g in group),
                    "surface_types": sorted({g["type"] for g in group}),
                    "radii_mm": radii,
                    "member_count": len(group),
                }
            )
    return families


def _infer_holes(
    surfaces: list[dict[str, Any]],
    bounds: tuple[list[float], list[float]] | None,
) -> list[dict[str, Any]]:
    # Exclude outermost boundary cylinder wall(s) before coaxial hole clustering so
    # a disc's outer rim (e.g. R=50) never merges into a coaxial center bore (R=10/15).
    max_outer_r = 0.0
    if bounds is not None:
        lo, hi = bounds
        max_outer_r = 0.5 * max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])

    cyl_items: list[dict[str, Any]] = []
    for s in surfaces:
        st = _surface_type_name(s)
        if st not in ("cylinder", "cone"):
            continue
        sid = _safe_int(s.get("id"))
        ax = _unit_vec3(s.get("axis"))
        org = _vec3(s.get("axis_midpoint_mm")) or _vec3(s.get("origin"))
        r = _safe_float(s.get("radius") or s.get("radius_mm"))
        if sid is None or ax is None or org is None:
            continue
        if st == "cylinder" and max_outer_r > 0 and r is not None and r >= max_outer_r * 0.96:
            continue
        ax = _canonical_axis(ax)
        start = _vec3(s.get("axis_start_mm"))
        end = _vec3(s.get("axis_end_mm"))
        cyl_items.append(
            {
                "id": sid,
                "type": st,
                "axis": ax,
                "origin": org,
                "start": start,
                "end": end,
                "radius": r,
            }
        )

    used: set[int] = set()
    clusters: list[list[dict[str, Any]]] = []
    for i, a in enumerate(cyl_items):
        if a["id"] in used:
            continue
        grp = [a]
        used.add(a["id"])
        for b in cyl_items[i + 1 :]:
            if b["id"] in used:
                continue
            if _are_coaxial(a["axis"], a["origin"], b["axis"], b["origin"]):
                grp.append(b)
                used.add(b["id"])
        clusters.append(grp)

    holes: list[dict[str, Any]] = []
    for grp in clusters:
        ax = grp[0]["axis"]
        org = grp[0]["origin"]
        has_cone = any(g["type"] == "cone" for g in grp)
        distinct_radii = sorted(
            {
                round(g["radius"], 3)
                for g in grp
                if g["type"] == "cylinder" and g["radius"] is not None
            }
        )
        if not distinct_radii:
            continue

        # Compute axial span across cluster
        proj_vals: list[float] = []
        for g in grp:
            for pt in (g["start"], g["end"]):
                if pt is not None:
                    proj_vals.append(_vec_dot(pt, ax))
        is_through = False
        span_mm = None
        if proj_vals:
            pmin, pmax = min(proj_vals), max(proj_vals)
            span_mm = round(pmax - pmin, 4)
            if bounds is not None:
                bmin, bmax = _project_bbox_extent(bounds[0], bounds[1], ax)
                if bmax - bmin > 1e-6 and (pmin <= bmin + 0.15) and (pmax >= bmax - 0.15):
                    is_through = True

        if has_cone:
            hole_kind = "countersunk"
            conf = 0.80
        elif len(distinct_radii) >= 2:
            hole_kind = "counterbore" if len(distinct_radii) == 2 else "stepped_bore"
            conf = 0.82
        elif is_through:
            hole_kind = "through_hole"
            conf = 0.84
        else:
            hole_kind = "blind_hole"
            conf = 0.72

        holes.append(
            {
                "hole_kind": hole_kind,
                "source": "inferred",
                "confidence": conf,
                "axis": [round(x, 6) for x in ax],
                "center_mm": [round(x, 4) for x in org],
                "radii_mm": distinct_radii,
                "diameter_mm": round(distinct_radii[0] * 2.0, 4),
                "axial_span_mm": span_mm,
                "through_span_match": is_through,
                "surface_ids": sorted(g["id"] for g in grp),
            }
        )
    holes.sort(key=lambda h: (h["diameter_mm"], h["center_mm"][0], h["center_mm"][1]))
    return holes


def _infer_patterns(holes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect circular and linear patterns among same-radius, parallel-axis holes."""
    buckets: dict[tuple[float, float, float, float], list[dict[str, Any]]] = defaultdict(list)
    for h in holes:
        ax = h["axis"]
        key = (round(h["diameter_mm"], 2), round(ax[0], 2), round(ax[1], 2), round(ax[2], 2))
        buckets[key].append(h)

    patterns: list[dict[str, Any]] = []
    for (dia, *_), grp in sorted(buckets.items()):
        if len(grp) < 3:
            continue
        ax = grp[0]["axis"]
        # Pick orthonormal basis (u, v) perpendicular to ax
        ref = [1.0, 0.0, 0.0] if abs(ax[0]) < 0.8 else [0.0, 1.0, 0.0]
        u = _unit_vec3(_vec_cross(ax, ref))
        if u is None:
            continue
        v = _unit_vec3(_vec_cross(ax, u))
        if v is None:
            continue
        pts2d = [(_vec_dot(h["center_mm"], u), _vec_dot(h["center_mm"], v)) for h in grp]
        cx = sum(p[0] for p in pts2d) / len(pts2d)
        cy = sum(p[1] for p in pts2d) / len(pts2d)
        radii = [math.hypot(p[0] - cx, p[1] - cy) for p in pts2d]
        r_mean = sum(radii) / len(radii)
        if r_mean > 0.5 and all(abs(r - r_mean) <= max(0.15, r_mean * 0.02) for r in radii):
            angles = sorted(math.degrees(math.atan2(p[1] - cy, p[0] - cx)) % 360.0 for p in pts2d)
            gaps = [
                ((angles[(i + 1) % len(angles)] - angles[i]) % 360.0) for i in range(len(angles))
            ]
            expected_step = 360.0 / len(angles)
            if all(abs(g - expected_step) <= 2.0 for g in gaps):
                patterns.append(
                    {
                        "pattern_kind": "circular_pattern",
                        "source": "inferred",
                        "confidence": 0.90,
                        "count": len(grp),
                        "hole_diameter_mm": dia,
                        "pcd_mm": round(r_mean * 2.0, 4),
                        "angular_step_deg": round(expected_step, 3),
                        "axis": ax,
                        "surface_ids": sorted(sid for h in grp for sid in h["surface_ids"]),
                    }
                )
                continue

        # Check linear pattern: collinear with equal pitch
        p0 = pts2d[0]
        p_far = max(pts2d, key=lambda p: math.hypot(p[0] - p0[0], p[1] - p0[1]))
        dx, dy = p_far[0] - p0[0], p_far[1] - p0[1]
        llen = math.hypot(dx, dy)
        if llen < 1e-3:
            continue
        ux, uy = dx / llen, dy / llen
        perp_errs = [abs((p[0] - p0[0]) * (-uy) + (p[1] - p0[1]) * ux) for p in pts2d]
        if max(perp_errs) <= 0.15:
            ts = sorted((p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy for p in pts2d)
            steps = [ts[i + 1] - ts[i] for i in range(len(ts) - 1)]
            s_mean = sum(steps) / len(steps)
            if s_mean > 0.2 and all(abs(s - s_mean) <= max(0.15, s_mean * 0.02) for s in steps):
                patterns.append(
                    {
                        "pattern_kind": "linear_pattern",
                        "source": "inferred",
                        "confidence": 0.87,
                        "count": len(grp),
                        "hole_diameter_mm": dia,
                        "pitch_mm": round(s_mean, 4),
                        "axis": ax,
                        "surface_ids": sorted(sid for h in grp for sid in h["surface_ids"]),
                    }
                )
    return patterns


def _infer_symmetry_planes(
    inspection: dict[str, Any],
    holes: list[dict[str, Any]],
    bounds: tuple[list[float], list[float]] | None,
) -> list[dict[str, Any]]:
    if bounds is None:
        return []
    lo, hi = bounds
    mid = [0.5 * (lo[i] + hi[i]) for i in range(3)]
    cog = _vec3(inspection.get("center_of_gravity"))
    planes_spec = [
        ("YZ", 0, [1.0, 0.0, 0.0]),
        ("XZ", 1, [0.0, 1.0, 0.0]),
        ("XY", 2, [0.0, 0.0, 1.0]),
    ]
    out: list[dict[str, Any]] = []
    for name, idx, normal in planes_spec:
        if cog is not None and abs(cog[idx] - mid[idx]) > 0.25:
            continue
        pts = [h["center_mm"] for h in holes]
        if not pts:
            conf = 0.65 if cog is not None else 0.50
            match_ratio = 1.0 if cog is not None else 0.0
            if cog is None:
                continue
        else:
            matched = 0
            for pt in pts:
                refl = list(pt)
                refl[idx] = 2.0 * mid[idx] - pt[idx]
                if min(_dist3(refl, q) for q in pts) <= 0.25:
                    matched += 1
            match_ratio = matched / len(pts)
            if match_ratio < 0.8:
                continue
            conf = round(0.65 + 0.30 * match_ratio, 3)
        out.append(
            {
                "plane": name,
                "offset_mm": round(mid[idx], 4),
                "normal": normal,
                "match_ratio": round(match_ratio, 4),
                "source": "inferred",
                "confidence": conf,
            }
        )
    return out


def _infer_thin_wall_pairs(surfaces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    planes: list[tuple[int, list[float], list[float], tuple[list[float], list[float]] | None]] = []
    cyls: list[tuple[int, list[float], list[float], float, float | None, float | None]] = []

    for s in surfaces:
        sid = _safe_int(s.get("id"))
        if sid is None:
            continue
        st = _surface_type_name(s)
        if st == "plane":
            nrm = _unit_vec3(s.get("normal"))
            org = _vec3(s.get("origin"))
            bbox = s.get("bbox")
            bb = None
            if (
                isinstance(bbox, list)
                and len(bbox) == 2
                and _vec3(bbox[0]) is not None
                and _vec3(bbox[1]) is not None
            ):
                bb = (_vec3(bbox[0]), _vec3(bbox[1]))  # type: ignore[assignment]
            if nrm is not None and org is not None:
                planes.append((sid, nrm, org, bb))
        elif st == "cylinder":
            ax = _unit_vec3(s.get("axis"))
            org = _vec3(s.get("axis_midpoint_mm")) or _vec3(s.get("origin"))
            r = _safe_float(s.get("radius") or s.get("radius_mm"))
            if ax is not None and org is not None and r is not None:
                ax = _canonical_axis(ax)
                st_pt = _vec3(s.get("axis_start_mm"))
                en_pt = _vec3(s.get("axis_end_mm"))
                pmin = min(_vec_dot(st_pt, ax), _vec_dot(en_pt, ax)) if st_pt and en_pt else None
                pmax = max(_vec_dot(st_pt, ax), _vec_dot(en_pt, ax)) if st_pt and en_pt else None
                cyls.append((sid, ax, org, r, pmin, pmax))

    pairs: list[dict[str, Any]] = []
    # 1. Antiparallel planar wall pairs
    for i, (sid_a, na, oa, bba) in enumerate(planes):
        for sid_b, nb, ob, bbb in planes[i + 1 :]:
            if _vec_dot(na, nb) > -0.995:
                continue
            dist = abs(_vec_dot([ob[k] - oa[k] for k in range(3)], na))
            if not (0.3 <= dist <= 12.0):
                continue
            if bba is not None and bbb is not None:
                overlap_axes = 0
                for k in range(3):
                    if abs(na[k]) > 0.9:
                        continue
                    lo = max(bba[0][k], bbb[0][k])
                    hi = min(bba[1][k], bbb[1][k])
                    if hi - lo > 0.5:
                        overlap_axes += 1
                if overlap_axes < 1:
                    continue
            pairs.append(
                {
                    "pair_kind": "planar_wall",
                    "source": "inferred",
                    "confidence": 0.74,
                    "surface_ids": [sid_a, sid_b],
                    "thickness_mm": round(dist, 4),
                }
            )

    # 2. Coaxial cylindrical shell wall pairs
    for i, (sid_a, ax_a, org_a, r_a, pmin_a, pmax_a) in enumerate(cyls):
        for sid_b, ax_b, org_b, r_b, pmin_b, pmax_b in cyls[i + 1 :]:
            if not _are_coaxial(ax_a, org_a, ax_b, org_b):
                continue
            rdiff = abs(r_b - r_a)
            if not (0.3 <= rdiff <= 12.0):
                continue
            if (
                pmin_a is not None
                and pmax_a is not None
                and pmin_b is not None
                and pmax_b is not None
            ):
                if min(pmax_a, pmax_b) - max(pmin_a, pmin_b) <= 0.2:
                    continue
            pairs.append(
                {
                    "pair_kind": "cylindrical_wall",
                    "source": "inferred",
                    "confidence": 0.76,
                    "surface_ids": [sid_a, sid_b],
                    "thickness_mm": round(rdiff, 4),
                }
            )

    pairs.sort(key=lambda p: (p["thickness_mm"], p["surface_ids"][0]))
    return pairs


def infer_brep_intent(inspection: dict[str, Any]) -> dict[str, Any]:
    """Infer geometric design intent directly from B-Rep surfaces (strictly inferred)."""
    features = [f for f in (inspection.get("features") or ()) if isinstance(f, dict)]
    surfaces = [s for s in (inspection.get("surfaces") or ()) if isinstance(s, dict)]
    bounds = _bbox_bounds(inspection)

    is_dumb = _is_featureless_import(features, surfaces)
    coaxial_families = _infer_coaxial_families(surfaces)
    holes = _infer_holes(surfaces, bounds)
    patterns = _infer_patterns(holes)
    symmetry = _infer_symmetry_planes(inspection, holes, bounds)
    thin_walls = _infer_thin_wall_pairs(surfaces)

    return {
        "schema_version": SCHEMA_VERSION,
        "source": "inferred",
        "is_featureless_import": is_dumb,
        "inferred_holes": holes,
        "coaxial_families": coaxial_families,
        "inferred_patterns": patterns,
        "symmetry_planes": symmetry,
        "thin_wall_pairs": thin_walls,
    }
