"""Bounded saved-model queries; partial pages never pretend to be full snapshots."""

from __future__ import annotations

import json
import math
from typing import Any

RESPONSE_BUDGET = 32 * 1024
NEAR_SKIPPED_EDGE_ID_LIMIT = 512
_EDGE_NEAR_POLYLINES = "edge_near_polylines"
COUNT_KEYS = ("features", "surfaces", "edges", "quilts", "bodies", "components")
# BUG-014 (0.49.0 feedback): an assembly's inspection carries empty part-level
# arrays because those counts describe a single solid body, not the assembly.
# Reporting len([]) as 0 presents "not measured / not applicable" as a
# measured zero, contradicting has_solid and total_surface_area_mm2.
ASSEMBLY_NOT_APPLICABLE_COUNT_KEYS = ("surfaces", "edges", "quilts", "bodies")
# BUG-040: counts.bodies is the number of body *objects* (records), which
# includes non-active records that hold no material. The native body_counts
# block carries the separated numbers; it is projected only when present, and
# unknown values stay null instead of being recomputed from the records here.
BODY_COUNT_KEYS = ("objects", "records", "active", "with_material", "without_material")
SECTIONS = (
    "features",
    "dimensions",
    "surfaces",
    "edges",
    "quilts",
    "bodies",
    "datum_planes",
    "datum_axes",
    "parameters",
    "aliases",
    "components",
    "component_bounds",
    "component_cylindrical_axes",
    "feature_geometry",
    "sketch_dimensions",
    "sheets",
    "views",
    "notes",
    "tables",
    "models",
    "shown_dimensions",
    "drawing_dimensions",
    "geometric_tolerances",
    "surface_roughness",
    "metadata",
    "design_intent",
)


def serialized_size(value: Any) -> int:
    # Include indentation and ASCII escaping used by MCP text renderers.
    return len(json.dumps(value, ensure_ascii=True, indent=2).encode("utf-8"))


def enforce_model_summary_budget(
    response: dict[str, Any], *, budget: int = RESPONSE_BUDGET
) -> dict[str, Any]:
    """Bound a compact ``creo_inspect_model`` summary by tier (DEV-127).

    Returns ``response`` untouched when it already fits within ``budget``.
    Otherwise drops ``verbose`` fields first (inventory items, feature-state
    maps, prose notes) and ``diagnostic`` blocks second (extremes, outline
    diff, inventory summary, reconciliation), while keeping ``essential`` model
    identity, revision, and core geometry scalars intact. If essential fields
    alone still exceed ``budget``, reports ``result_budget.exceeded=True``.
    """
    if serialized_size(response) <= budget:
        return response

    from creo_mechdog.results.field_tiers import MODEL_SUMMARY_FIELD_TIERS, TRUNCATION_MARKER_KEYS

    out = dict(response)
    insp = dict(out["inspection"]) if isinstance(out.get("inspection"), dict) else None
    if insp is not None:
        out["inspection"] = insp
    fs = dict(out["feature_state"]) if isinstance(out.get("feature_state"), dict) else None
    if fs is not None:
        out["feature_state"] = fs

    dropped_verbose: list[str] = []
    # Drop any unregistered top-level key (defaults to verbose).
    known_containers = {"inspection", "feature_state"}
    for key in list(out):
        if key in TRUNCATION_MARKER_KEYS or key in known_containers:
            continue
        if MODEL_SUMMARY_FIELD_TIERS.get(key, "verbose") == "verbose":
            out.pop(key, None)
            dropped_verbose.append(key)

    if insp is not None:
        inv = insp.get("round_chamfer_inventory")
        if isinstance(inv, dict) and "items" in inv:
            inv_copy = dict(inv)
            inv_copy.pop("items", None)
            inv_copy["truncated"] = True
            inv_copy["returned_count"] = 0
            insp["round_chamfer_inventory"] = inv_copy
            dropped_verbose.append("inspection.round_chamfer_inventory.items")
        for note_key in ("topology_normalization", "counts_convention", "envelope_basis_note"):
            if note_key in insp:
                insp.pop(note_key, None)
                dropped_verbose.append(f"inspection.{note_key}")
        for audit_key in ("component_bounds", "component_cylindrical_axes"):
            audit = insp.get(audit_key)
            if isinstance(audit, dict) and "items_hint" in audit:
                audit_copy = dict(audit)
                audit_copy.pop("items_hint", None)
                insp[audit_key] = audit_copy
                dropped_verbose.append(f"inspection.{audit_key}.items_hint")

    if fs is not None:
        for fs_key in ("tombstones", "suppressed"):
            val = fs.get(fs_key)
            if isinstance(val, dict) and val:
                fs[fs_key] = {}
                fs["entries_truncated"] = True
                dropped_verbose.append(f"feature_state.{fs_key}")

    if dropped_verbose:
        out["detail_truncated"] = True
        out["truncated_tiers"] = ["verbose"]
        out["truncated_fields"] = sorted(dict.fromkeys(dropped_verbose))[:20]
        out["truncation_warning"] = (
            "Compact model summary omitted large detail fields to stay within the 32 KiB budget; "
            "use creo_inspect_model(detail='full', section=...) to paginate full blocks."
        )
        if serialized_size(out) <= budget:
            return out

    dropped_diagnostic: list[str] = []
    if MODEL_SUMMARY_FIELD_TIERS.get("reconciliation") == "diagnostic" and "reconciliation" in out:
        out.pop("reconciliation", None)
        dropped_diagnostic.append("reconciliation")
    if insp is not None:
        for diag_key in (
            "round_chamfer_inventory",
            "bounding_box_extremes",
            "outline_vs_tessellation",
            "component_bounds",
            "component_cylindrical_axes",
        ):
            if diag_key in insp:
                insp.pop(diag_key, None)
                dropped_diagnostic.append(f"inspection.{diag_key}")

    if dropped_diagnostic:
        all_dropped = sorted(dict.fromkeys([*dropped_verbose, *dropped_diagnostic]))
        out["detail_truncated"] = True
        out["truncated_tiers"] = ["verbose", "diagnostic"] if dropped_verbose else ["diagnostic"]
        out["truncated_fields"] = all_dropped[:20]
        out["truncation_warning"] = (
            "Compact model summary omitted diagnostic detail blocks to stay within the 32 KiB budget; "
            "use creo_inspect_model(detail='full', section=...) to paginate full blocks."
        )
        if serialized_size(out) <= budget:
            return out

    out["result_budget"] = {
        "budget_bytes": budget,
        "serialized_bytes": serialized_size(out),
        "exceeded": True,
        "note": (
            "protected essential model summary evidence kept in full; "
            "use detail=full sections for the rest"
        ),
    }
    return out


def summary_of_model(model: dict[str, Any]) -> dict[str, Any]:
    # Deferred import: inspection_refs reads this module for the summary shape.
    from creo_mechdog.inspection_refs import summary_of

    summary = qualify_bounding_box(summary_of(model))
    if model.get("model_type") == "assembly" or summary.get("model_type") == "assembly":
        summary = {**summary, "model_type": "assembly"}
    return normalize_summary(summary)


def full_inspection_of_model(model: dict[str, Any]) -> dict[str, Any]:
    """Adopted models may carry a controlled reference instead of an inline
    payload (BUG-076); both resolve here, tampered references refuse."""
    from creo_mechdog.inspection_refs import full_inspection

    return qualify_bounding_box(full_inspection(model) or {})


def qualify_bounding_box(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Expose historical regeneration outlines under their own name in read views."""
    if snapshot.get("bounding_box_mm") is None or "bounding_box_source" in snapshot:
        return snapshot
    return {
        **snapshot,
        "bounding_box_mm": None,
        "bounding_box_source": "legacy_regeneration_outline",
        "bounding_box_status": {
            "state": "unavailable",
            "reason": "legacy_snapshot",
            "refresh_hint": (
                "Call creo_refresh_model(model_id=..., write_back_snapshot=true) or save a new "
                "revision to obtain tessellated bounding_box_mm (inward within "
                "method_error_bound_mm relative to legacy_regeneration_outline_mm)."
            ),
        },
        "legacy_regeneration_outline_mm": snapshot["bounding_box_mm"],
    }


def body_counts(value: Any) -> dict[str, Any] | None:
    # None means "not reported" (an assembly, or a pre-T08B result). A single
    # None means the native side could not query that number. Nothing is
    # derived from the records here: that would silently reintroduce the
    # two-meanings-in-one-field defect this block exists to remove.
    if not isinstance(value, dict):
        return None
    counts: dict[str, Any] = {}
    for key in BODY_COUNT_KEYS:
        item = value.get(key)
        counts[key] = item if type(item) is int and item >= 0 else None
    for opt_int_key in ("connected_lumps", "connected_shells"):
        item = value.get(opt_int_key)
        if type(item) is int and item >= 0:
            counts[opt_int_key] = item
    if isinstance(value.get("disconnected_lump_detected"), bool):
        counts["disconnected_lump_detected"] = value["disconnected_lump_detected"]
    meaning = value.get("counts_meaning")
    if isinstance(meaning, dict):
        counts["counts_meaning"] = {
            key: text
            for key, text in meaning.items()
            if isinstance(key, str) and isinstance(text, str)
        }
    return counts


COUNTS_CONVENTION = (
    "Creo reports full cylindrical faces as 2 half-cylinders and full circular edges as 2 "
    "semicircular arcs (plus seam edges). merged_counts groups coaxial split cylindrical faces "
    "and co-circular split circular edges into logical counts."
)

#: BUG-240: the rules ``merged_counts`` actually applies, published next to the
#: counts. A cross-software comparison had to guess what was merged and what was
#: left alone; the tolerances below are the ones the grouping code uses.
TOPOLOGY_NORMALIZATION_RULES = (
    "cylindrical faces are grouped when axis direction (|dot| >= 0.99996), radius (1e-4 mm) and "
    "axis position (1e-4 mm) agree and their axial extents overlap",
    "circular edges are grouped when circle normal (|dot| >= 0.99996), radius (1e-4 mm) and centre "
    "(1e-4 mm per component) agree",
    "every other surface and edge is counted once and is never merged",
    "seam edges and seam vertices are not filtered: they stay in counts and in the edge/surface "
    "lists",
)

#: What the normalized counts still cannot prove. A face-by-face comparison has
#: to use surface type, area, axis and adjacency instead of totals.
TOPOLOGY_NORMALIZATION_LIMITATION = (
    "merged_counts is a logical grouping of Creo's split cylinders and arcs; it is not proven "
    "equal to another CAD system's topology counts. Compare surface type, area, axis and "
    "adjacency per face instead of comparing totals."
)


def _vec_norm(v: Any) -> float:
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return 0.0
    return (float(v[0]) ** 2 + float(v[1]) ** 2 + float(v[2]) ** 2) ** 0.5


def _vec_dot(a: list[float], b: list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vec_cross(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _axis_distance(point: list[float], origin: list[float], axis: list[float]) -> float:
    dx, dy, dz = point[0] - origin[0], point[1] - origin[1], point[2] - origin[2]
    along = dx * axis[0] + dy * axis[1] + dz * axis[2]
    px, py, pz = dx - axis[0] * along, dy - axis[1] * along, dz - axis[2] * along
    return (px * px + py * py + pz * pz) ** 0.5


def _merged_topology_counts(state: dict[str, Any]) -> dict[str, Any] | None:
    """Group coaxial split cylinders and co-circular split arcs into logical counts (FEAT-078)."""
    surfaces = state.get("surfaces")
    edges = state.get("edges")
    if not isinstance(surfaces, list) and not isinstance(edges, list):
        return state.get("merged_counts") if isinstance(state.get("merged_counts"), dict) else None

    merged_surfaces: int | None = None
    cyl_groups = 0
    if isinstance(surfaces, list):
        # Cylinder type in Creo is PRO_SRF_CYL (36), identified by having axis + radius + origin.
        non_cyl = 0
        groups: list[tuple[list[float], list[float], float, list[list[float]]]] = []
        for srf in surfaces:
            if not isinstance(srf, dict):
                continue
            axis_raw = srf.get("axis")
            origin_raw = srf.get("origin")
            radius_raw = srf.get("radius")
            if (
                isinstance(axis_raw, list)
                and len(axis_raw) == 3
                and isinstance(origin_raw, list)
                and len(origin_raw) == 3
                and isinstance(radius_raw, (int, float))
                and not isinstance(radius_raw, bool)
            ):
                norm = _vec_norm(axis_raw)
                if norm <= 1e-9:
                    non_cyl += 1
                    continue
                axis = [float(x) / norm for x in axis_raw]
                origin = [float(x) for x in origin_raw]
                radius = float(radius_raw)
                bbox = srf.get("bbox")
                matched = False
                for g_axis, g_origin, g_radius, g_bboxes in groups:
                    if abs(_vec_dot(axis, g_axis)) < 0.99996:  # ~0.5 deg
                        continue
                    if abs(radius - g_radius) > 1e-4:
                        continue
                    if _axis_distance(origin, g_origin, g_axis) > 1e-4:
                        continue
                    # Also check axial overlap if bboxes are available so two separate
                    # coaxial cylinders along the same shaft are not merged.
                    if (
                        isinstance(bbox, list)
                        and len(bbox) == 2
                        and g_bboxes
                        and all(isinstance(b, list) and len(b) == 2 for b in g_bboxes)
                    ):
                        p0 = _vec_dot([float(x) for x in bbox[0]], g_axis)
                        p1 = _vec_dot([float(x) for x in bbox[1]], g_axis)
                        lo, hi = min(p0, p1), max(p0, p1)
                        overlaps = False
                        for gb in g_bboxes:
                            q0 = _vec_dot([float(x) for x in gb[0]], g_axis)
                            q1 = _vec_dot([float(x) for x in gb[1]], g_axis)
                            glo, ghi = min(q0, q1), max(q0, q1)
                            if hi >= glo - 1e-3 and ghi >= lo - 1e-3:
                                overlaps = True
                                break
                        if not overlaps:
                            continue
                    if isinstance(bbox, list) and len(bbox) == 2:
                        g_bboxes.append(bbox)
                    matched = True
                    break
                if not matched:
                    groups.append(
                        (
                            axis,
                            origin,
                            radius,
                            [bbox] if isinstance(bbox, list) and len(bbox) == 2 else [],
                        )
                    )
            else:
                non_cyl += 1
        cyl_groups = len(groups)
        merged_surfaces = non_cyl + cyl_groups

    merged_edges: int | None = None
    logical_edges: int | None = None
    seam_or_coplanar_excluded = 0
    circle_groups = 0
    if isinstance(edges, list):
        surf_by_id: dict[int, dict[str, Any]] = {}
        if isinstance(surfaces, list):
            for srf in surfaces:
                if isinstance(srf, dict) and isinstance(srf.get("id"), int):
                    surf_by_id[srf["id"]] = srf

        def _is_seam_or_coplanar(edge: dict[str, Any]) -> bool:
            adj = edge.get("adjacent_surfaces")
            if not isinstance(adj, list) or len(adj) != 2:
                return False
            s1 = surf_by_id.get(adj[0]) if isinstance(adj[0], int) else None
            s2 = surf_by_id.get(adj[1]) if isinstance(adj[1], int) else None
            if not s1 or not s2:
                return False
            n1, n2 = s1.get("normal"), s2.get("normal")
            if isinstance(n1, list) and len(n1) == 3 and isinstance(n2, list) and len(n2) == 3:
                ln1, ln2 = _vec_norm(n1), _vec_norm(n2)
                if ln1 > 1e-9 and ln2 > 1e-9:
                    cos_a = abs(_vec_dot(n1, n2)) / (ln1 * ln2)
                    if cos_a >= 0.999847695:  # <= 1 deg coplanar planar faces
                        return True
            a1, a2 = s1.get("axis"), s2.get("axis")
            r1, r2 = s1.get("radius"), s2.get("radius")
            o1, o2 = s1.get("origin"), s2.get("origin")
            if (
                isinstance(a1, list)
                and len(a1) == 3
                and isinstance(a2, list)
                and len(a2) == 3
                and isinstance(o1, list)
                and len(o1) == 3
                and isinstance(o2, list)
                and len(o2) == 3
                and isinstance(r1, (int, float))
                and isinstance(r2, (int, float))
            ):
                la1, la2 = _vec_norm(a1), _vec_norm(a2)
                if la1 > 1e-9 and la2 > 1e-9:
                    u1 = [float(x) / la1 for x in a1]
                    u2 = [float(x) / la2 for x in a2]
                    if (
                        abs(_vec_dot(u1, u2)) >= 0.99996
                        and abs(float(r1) - float(r2)) <= 1e-4
                        and _axis_distance([float(x) for x in o1], [float(x) for x in o2], u1)
                        <= 1e-4
                    ):
                        return True
            return False

        non_arc = 0
        c_groups: list[tuple[list[float], list[float], float]] = []
        logical_non_arc = 0
        logical_c_groups: list[tuple[list[float], list[float], float]] = []
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            is_seam = _is_seam_or_coplanar(edge)
            if is_seam:
                seam_or_coplanar_excluded += 1
            arc = edge.get("arc")
            if (
                isinstance(arc, dict)
                and isinstance(arc.get("origin"), list)
                and len(arc["origin"]) == 3
                and isinstance(arc.get("v1"), list)
                and isinstance(arc.get("v2"), list)
                and isinstance(arc.get("radius"), (int, float))
            ):
                normal = _vec_cross([float(x) for x in arc["v1"]], [float(x) for x in arc["v2"]])
                norm = _vec_norm(normal)
                if norm <= 1e-9:
                    non_arc += 1
                    if not is_seam:
                        logical_non_arc += 1
                    continue
                normal = [x / norm for x in normal]
                center = [float(x) for x in arc["origin"]]
                radius = float(arc["radius"])
                matched = False
                for g_normal, g_center, g_radius in c_groups:
                    if abs(_vec_dot(normal, g_normal)) < 0.99996:
                        continue
                    if abs(radius - g_radius) > 1e-4:
                        continue
                    if max(abs(center[i] - g_center[i]) for i in range(3)) > 1e-4:
                        continue
                    matched = True
                    break
                if not matched:
                    c_groups.append((normal, center, radius))
                if not is_seam:
                    l_matched = False
                    for g_normal, g_center, g_radius in logical_c_groups:
                        if abs(_vec_dot(normal, g_normal)) < 0.99996:
                            continue
                        if abs(radius - g_radius) > 1e-4:
                            continue
                        if max(abs(center[i] - g_center[i]) for i in range(3)) > 1e-4:
                            continue
                        l_matched = True
                        break
                    if not l_matched:
                        logical_c_groups.append((normal, center, radius))
            else:
                non_arc += 1
                if not is_seam:
                    logical_non_arc += 1
        circle_groups = len(c_groups)
        merged_edges = non_arc + circle_groups
        logical_edges = logical_non_arc + len(logical_c_groups)

    return {
        "surfaces": merged_surfaces,
        "edges": merged_edges,
        "logical_edges": logical_edges,
        "seam_or_coplanar_edges_excluded": seam_or_coplanar_excluded,
        "cylindrical_face_groups": cyl_groups,
        "circular_edge_groups": circle_groups,
    }


_PRO_SRF_TYPE_NAMES: dict[int, str] = {
    -3: "none",
    34: "plane",
    36: "cylinder",
    37: "cone",
    38: "torus",
    39: "coons",
    40: "spline",
    41: "fillet",
    42: "ruled",
    43: "revolved",
    44: "tabulated_cylinder",
    45: "b_spline",
    46: "foreign",
    48: "cylindrical_spline",
    50: "spline_2der",
}


def _surface_type_summary(surfaces: Any) -> dict[str, dict[str, Any]] | None:
    """FEAT-185: per-surface-type counts and summed areas for cross-software verification."""
    if not isinstance(surfaces, list) or not surfaces:
        return None
    buckets: dict[str, dict[str, Any]] = {}
    for surf in surfaces:
        if not isinstance(surf, dict):
            continue
        raw_type = surf.get("type")
        if isinstance(raw_type, str) and raw_type.strip():
            key = raw_type.strip().lower()
        elif type(raw_type) is int:
            key = _PRO_SRF_TYPE_NAMES.get(raw_type, f"type_{raw_type}")
        else:
            key = "unknown"
        entry = buckets.setdefault(key, {"count": 0, "area_sum": 0.0, "measured_count": 0})
        entry["count"] += 1
        area = surf.get("area_mm2")
        if (
            isinstance(area, (int, float))
            and not isinstance(area, bool)
            and math.isfinite(float(area))
        ):
            entry["area_sum"] += float(area)
            entry["measured_count"] += 1
    if not buckets:
        return None
    summary: dict[str, dict[str, Any]] = {}
    for key in sorted(buckets):
        entry = buckets[key]
        count = entry["count"]
        measured = entry["measured_count"]
        item: dict[str, Any] = {
            "count": count,
            "area_mm2": round(entry["area_sum"], 6) if measured > 0 else None,
        }
        if measured < count:
            item["measured_count"] = measured
        summary[key] = item
    return summary


_CREO_TO_CROSS_CAD_SURFACE_TYPE: dict[str, str] = {
    "plane": "plane",
    "cylinder": "cylinder",
    "cone": "cone",
    "torus": "torus",
    "tabulated_cylinder": "bspline",
    "b_spline": "bspline",
    "spline": "bspline",
    "coons": "bspline",
    "ruled": "bspline",
    "fillet": "bspline",
    "revolved": "bspline",
    "cylindrical_spline": "bspline",
    "spline_2der": "bspline",
    "foreign": "bspline",
}


def _cross_cad_surface_summary(
    surface_summary: dict[str, dict[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, str]] | None:
    """FEAT-204: Map Creo native ProSrftype buckets onto cross-CAD (SolidWorks/STEP) groups."""
    if not isinstance(surface_summary, dict) or not surface_summary:
        return None
    grouped: dict[str, dict[str, Any]] = {}
    aliases_used: dict[str, str] = {}
    for creo_type, item in surface_summary.items():
        if not isinstance(item, dict):
            continue
        canonical = _CREO_TO_CROSS_CAD_SURFACE_TYPE.get(creo_type, creo_type)
        if canonical != creo_type:
            aliases_used[creo_type] = canonical
        bucket = grouped.setdefault(
            canonical, {"count": 0, "area_sum": 0.0, "has_area": False, "creo_types": []}
        )
        bucket["count"] += int(item.get("count") or 0)
        area = item.get("area_mm2")
        if isinstance(area, (int, float)) and not isinstance(area, bool) and math.isfinite(area):
            bucket["area_sum"] += float(area)
            bucket["has_area"] = True
        if creo_type not in bucket["creo_types"]:
            bucket["creo_types"].append(creo_type)
    out: dict[str, dict[str, Any]] = {}
    for key in sorted(grouped):
        b = grouped[key]
        out[key] = {
            "count": b["count"],
            "area_mm2": round(b["area_sum"], 6) if b["has_area"] else None,
            "creo_types": sorted(b["creo_types"]),
        }
    return out, aliases_used


def _surface_area_state(
    state: dict[str, Any], counts: dict[str, Any], is_assembly: bool
) -> tuple[bool | None, str]:
    """Classify per-surface area readability as complete/partial/unknown.

    ``surface_areas_available`` stays the decisive boolean (None when the
    snapshot cannot answer, which is different from False = known partial).
    ``surface_areas_state`` spells the same conclusion out for compact readers.
    """
    if is_assembly:
        return None, "not_applicable"
    surfaces = state.get("surfaces")
    if isinstance(surfaces, list) and surfaces:
        available = all(
            isinstance(surface, dict) and surface.get("area_mm2") is not None
            for surface in surfaces
        )
        return available, "complete" if available else "partial"
    stored = state.get("surface_areas_available")
    if isinstance(stored, bool):
        return stored, "complete" if stored else "partial"
    if isinstance(surfaces, list) and not surfaces:
        # No surface record means no per-surface area can be missing.
        return True, "complete"
    if counts.get("surfaces") == 0:
        return True, "complete"
    return None, "unknown"


def assembly_counts_projection(summary: dict[str, Any]) -> dict[str, Any]:
    """Mark part-level counts of an assembly as not applicable instead of zero.

    The projection is idempotent and only rewrites an already-summarized view;
    it never recomputes real component/feature counts.
    """
    if summary.get("model_type") != "assembly":
        return summary
    projected = dict(summary)
    counts = dict(projected.get("counts") or {})
    for key in ASSEMBLY_NOT_APPLICABLE_COUNT_KEYS:
        if not (type(counts.get(key)) is int and counts[key] > 0):
            counts[key] = None
    projected["counts"] = counts
    projected["counts_applicability"] = "not_applicable_for_assembly"
    projected["merged_counts"] = None
    if projected.get("body_counts") is not None:
        projected["body_counts"] = None
    projected["body_counts_reason"] = "not_applicable_for_assembly"
    projected["surface_areas_available"] = None
    projected["surface_areas_state"] = "not_applicable"
    return projected


def derive_single_material_solid(summary: dict[str, Any]) -> tuple[bool | None, str]:
    """DEV-148 (R-T05): explainable single-material-solid verdict from raw counts.

    Preserves all raw ``counts`` / ``body_counts`` fields and distinguishes:
    - ``True``: same revision proves ``with_material == 1``, ``connected_lumps == 1``,
      and ``disconnected_lump_detected is False`` with no contradictory evidence.
    - ``False``: proven zero material bodies, multiple material bodies, or multiple
      disconnected lumps.
    - ``None``: assembly (not applicable), missing body/connectivity evidence, or
      conflicting raw indicators (never silently guessed).
    """
    if not isinstance(summary, dict):
        return None, "missing_summary"
    if summary.get("model_type") == "assembly":
        return None, "not_applicable_for_assembly"
    bc = summary.get("body_counts")
    if not isinstance(bc, dict):
        return None, "missing_body_counts"
    with_mat = bc.get("with_material")
    if type(with_mat) is not int or with_mat < 0:
        return None, "missing_body_counts"
    has_solid = summary.get("has_solid")
    lumps = bc.get("connected_lumps")
    if lumps is not None and (type(lumps) is not int or lumps < 0):
        lumps = None
    disconnected = bc.get("disconnected_lump_detected")
    if disconnected is not None and not isinstance(disconnected, bool):
        disconnected = None

    # Contradictions always yield None with an explicit reason.
    if with_mat == 0 and (has_solid is True or (lumps is not None and lumps > 0)):
        return None, "conflicting_zero_material_bodies_with_solid_or_lumps"
    if with_mat > 0 and has_solid is False:
        return None, "conflicting_material_bodies_with_has_solid_false"
    if with_mat > 0 and lumps == 0:
        return None, "conflicting_material_bodies_with_zero_lumps"
    if lumps == 1 and disconnected is True:
        return None, "conflicting_single_lump_with_disconnected_flag"
    if with_mat == 1 and lumps is not None and lumps > 1 and disconnected is False:
        return None, "conflicting_multi_lump_with_disconnected_false"

    # Definitive false cases.
    if with_mat == 0:
        return False, "no_material_bodies"
    if with_mat > 1:
        return False, "multiple_material_bodies"
    if disconnected is True:
        return False, "disconnected_lump_detected"
    if lumps is not None and lumps > 1:
        return False, "multiple_connected_lumps"

    # Insufficient connectivity evidence for single material body.
    if lumps is None or disconnected is None:
        return None, "missing_connectivity_data"

    return True, "single_material_body_single_connected_lump"


def normalize_summary(summary: Any) -> Any:
    """Fill the surface-area verdict for a stored summary and assembly counts."""
    if not isinstance(summary, dict):
        return summary
    projected = dict(summary)
    if projected.get("center_of_gravity") is not None and "center_of_gravity_mm" not in projected:
        # BUG-307: detail='summary' names the same reading center_of_gravity_mm;
        # keep the historical key and add the alias so the views agree.
        projected["center_of_gravity_mm"] = projected["center_of_gravity"]
    if projected.get("model_type") == "assembly":
        out = assembly_counts_projection(projected)
        out["single_material_solid"] = None
        out["single_material_solid_reason"] = "not_applicable_for_assembly"
        return out
    if "surface_areas_available" not in projected or "surface_areas_state" not in projected:
        available, state_label = _surface_area_state(
            projected, projected.get("counts") or {}, False
        )
        projected["surface_areas_available"] = available
        projected["surface_areas_state"] = state_label
    if "single_material_solid" not in projected or "single_material_solid_reason" not in projected:
        verdict, reason = derive_single_material_solid(projected)
        projected["single_material_solid"] = verdict
        projected["single_material_solid_reason"] = reason
    return projected


# FEAT-131: ProFeatStatus names (ProFeature.h). Unknown future codes keep
# their raw integer in the inventory instead of being guessed.
FEAT_STATUS_NAMES = {
    0: "active",
    1: "inactive",
    2: "family_table_suppressed",
    3: "simplified_rep_suppressed",
    4: "program_suppressed",
    5: "suppressed",
    6: "unregenerated",
}
# ProDimensiontype values a round/chamfer feature uses for its own sizes
# (ProDimension.h). Radius dims are what a round reports; a chamfer reports
# linear distances plus optional angles. Angle values are degrees and are
# never scaled by the length unit.
_DIM_TYPE_RADIUS = 3
_DIM_TYPE_DIAMETER = 4
_DIM_TYPE_LINEAR = 9
_DIM_TYPE_ANGLE = 21
# Summary budget: the per-feature list is capped like component_bounds; the
# counts and aggregates stay complete regardless.
_ROUND_CHAMFER_MAX_ITEMS = 400


def round_chamfer_inventory(state: dict[str, Any]) -> dict[str, Any] | None:
    """FEAT-131: per-feature round/chamfer sizes plus by-size aggregates.

    Evidence for a "R45.72x4" style cross-check against a build sheet; it never
    verdicts modeling correctness on its own. Dimension values arrive in model
    units, so mm sizes require ``length_unit.scale_to_mm``; without a known
    scale only raw model-unit sizes are listed and the aggregates are omitted.
    Aggregates count active, regenerated features only (status and incomplete
    stay visible per item). Assembly features describe component placement, so
    the inventory is not applicable there.
    """
    if not isinstance(state, dict) or state.get("model_type") == "assembly":
        return {
            "source": "inspection_features",
            "applicability": "not_applicable_for_assembly",
            "items_hint": (
                "assembly features describe component placement, not solid rounds; "
                "inspect each part model for its round/chamfer inventory"
            ),
        }
    features = state.get("features")
    if not isinstance(features, list):
        return None
    length_unit = state.get("length_unit")
    scale_raw = length_unit.get("scale_to_mm") if isinstance(length_unit, dict) else None
    scale = (
        float(scale_raw)
        if isinstance(scale_raw, (int, float)) and not isinstance(scale_raw, bool) and scale_raw > 0
        else None
    )
    items: list[dict[str, Any]] = []
    aggregates: dict[tuple[Any, ...], dict[str, Any]] = {}

    def scaled(values: list[float]) -> list[float]:
        return [round(value * scale, 6) for value in values] if scale is not None else []

    for feature in features:
        if not isinstance(feature, dict) or feature.get("type_name") not in ("round", "chamfer"):
            continue
        kind = feature["type_name"]
        radius_raw: list[float] = []
        diameter_raw: list[float] = []
        linear_raw: list[float] = []
        angle_raw: list[float] = []
        dims = feature.get("dimensions")
        for dim in dims if isinstance(dims, list) else ():
            if not isinstance(dim, dict):
                continue
            value = dim.get("value")
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            dim_type = dim.get("type")
            if dim_type == _DIM_TYPE_RADIUS:
                radius_raw.append(float(value))
            elif dim_type == _DIM_TYPE_DIAMETER:
                diameter_raw.append(float(value))
            elif dim_type == _DIM_TYPE_LINEAR:
                linear_raw.append(float(value))
            elif dim_type == _DIM_TYPE_ANGLE:
                angle_raw.append(float(value))
        status = feature.get("status")
        item: dict[str, Any] = {
            "kind": kind,
            "feature_id": feature.get("id"),
            "name": feature.get("name"),
            "status": (
                FEAT_STATUS_NAMES.get(status, status) if isinstance(status, int) else status
            ),
            "incomplete": feature.get("incomplete"),
            "owned_geometry_count": (
                len(feature["geometry_items"])
                if isinstance(feature.get("geometry_items"), list)
                else None
            ),
        }
        if kind == "round":
            item["radius_mm"] = scaled(radius_raw) or None
            item["diameter_mm"] = scaled(diameter_raw) or None
            item["radius_model_units"] = radius_raw or None
            item["diameter_model_units"] = diameter_raw or None
        else:
            item["distance_mm"] = scaled(linear_raw) or None
            item["angle_deg"] = [round(value, 6) for value in angle_raw] or None
            item["distance_model_units"] = linear_raw or None
        items.append(item)
        # Aggregates answer "R45.72 x N" over healthy geometry only: a
        # suppressed or failed feature must not be counted as present.
        if status != 0 or feature.get("incomplete") is True:
            continue
        for size in radius_raw if kind == "round" else linear_raw:
            # A chamfer set carries one angle dim per referenced edge; keep the
            # aggregate angle when every set agrees, else drop the dimension.
            angle_key = None
            if kind == "chamfer" and angle_raw:
                distinct_angles = {round(value, 6) for value in angle_raw}
                if len(distinct_angles) == 1:
                    angle_key = distinct_angles.pop()
            key = (kind, round(size * scale, 6) if scale is not None else size, angle_key)
            entry = aggregates.setdefault(
                key,
                {
                    "kind": kind,
                    "size_mm": key[1],
                    "angle_deg": angle_key,
                    "feature_count": 0,
                    "feature_ids": [],
                },
            )
            feature_id = feature.get("id")
            if feature_id not in entry["feature_ids"]:
                entry["feature_ids"].append(feature_id)
                entry["feature_count"] += 1
    ordered_aggregates = sorted(
        aggregates.values(),
        key=lambda entry: (
            entry["kind"],
            entry["size_mm"] if entry["size_mm"] is not None else -1.0,
            entry["angle_deg"] if entry["angle_deg"] is not None else -1.0,
        ),
    )
    inventory: dict[str, Any] = {
        "source": "inspection_features",
        "applicability": "part_only",
        "feature_count": len(items),
        "returned_count": min(len(items), _ROUND_CHAMFER_MAX_ITEMS),
        "truncated": len(items) > _ROUND_CHAMFER_MAX_ITEMS,
        "unit_scale_to_mm": scale,
        "sizes_state": "mm_converted" if scale is not None else "model_units_only",
        "aggregate_scope": "active_features_only",
        "aggregate_by_size_mm": ordered_aggregates if scale is not None else None,
        "items": items[:_ROUND_CHAMFER_MAX_ITEMS],
    }
    if scale is None:
        inventory["hint"] = (
            "length unit scale unknown; sizes listed in model units "
            "(*_model_units) and aggregate_by_size_mm omitted"
        )
    return inventory


def inspection_summary(inspection: Any) -> dict[str, Any]:
    """Summarize an inspection payload without changing its meaning.

    ``counts`` keeps its historical meaning: the number of records per
    section (``bodies`` counts body objects, not material bodies). The native
    ``body_counts`` block is the separated view and is passed through as-is.
    An assembly's part-level arrays are reported as ``null`` with
    ``counts_applicability="not_applicable_for_assembly"`` so a real measured
    zero is never confused with "not measured".
    """
    state = qualify_bounding_box(inspection) if isinstance(inspection, dict) else {}
    supplied = state.get("counts") or {}
    is_assembly = state.get("model_type") == "assembly"
    counts = {}
    for key in COUNT_KEYS:
        value = supplied.get(key)
        items = state.get(key)
        if is_assembly and key in ASSEMBLY_NOT_APPLICABLE_COUNT_KEYS:
            counts[key] = value if type(value) is int and value > 0 else None
        else:
            counts[key] = (
                len(items)
                if isinstance(items, list)
                else value
                if type(value) is int and value >= 0
                else None
            )
    # FEAT-149 (U4): separate expanded pattern member instances from logical
    # model-tree feature nodes so cross-CAD feature-count comparisons do not
    # conflate 28-instance patterns with 28 independent features.
    if not is_assembly:
        feature_list = state.get("features")
        if isinstance(feature_list, list):
            pattern_instances = sum(
                1
                for feat in feature_list
                if isinstance(feat, dict)
                and (feat.get("pattern_status") == 2 or feat.get("grppattern_status") == 2)
            )
            counts["pattern_instances"] = pattern_instances
            counts["native_feature_nodes"] = len(feature_list) - pattern_instances
        elif type(supplied.get("pattern_instances")) is int:
            counts["pattern_instances"] = supplied["pattern_instances"]
            if type(supplied.get("native_feature_nodes")) is int:
                counts["native_feature_nodes"] = supplied["native_feature_nodes"]
    summary = {
        **{
            key: state[key]
            for key in (
                "healthy",
                "has_solid",
                "units",
                "units_query_code",
                "length_unit",
                "center_of_gravity",
                "model_type",
                "volume_mm3",
                "volume_query_code",
                "total_surface_area_mm2",
                "bounding_box_mm",
                "obb_corners_bounding_box_mm",
                "bounding_box_source",
                "bounding_box_status",
                # FEAT-120: the component behind every envelope extreme and the
                # envelope/union self-check. The per-component boxes stay in the
                # full inspection; a summary only carries their counts.
                "bounding_box_extremes",
                "envelope_consistency",
                "native_outline_mm",
                "outline_vs_tessellation",
                "legacy_regeneration_outline_mm",
                "inspection_source",
                "inspection_available",
                "surface_areas_available",
                "verified_feature_counts",
            )
            if key in state
        },
        "counts": counts,
        "body_counts": body_counts(state.get("body_counts")),
        "inspection_available": bool(state) and state.get("inspection_available", True),
    }
    available, state_label = _surface_area_state(state, counts, is_assembly)
    summary["surface_areas_available"] = available
    summary["surface_areas_state"] = state_label
    if summary.get("center_of_gravity") is not None and "center_of_gravity_mm" not in summary:
        # BUG-307: detail='summary' names the same reading center_of_gravity_mm;
        # keep the historical key and add the alias so the views agree.
        summary["center_of_gravity_mm"] = summary["center_of_gravity"]
    if "bounding_box_extremes" in summary:
        from creo_mechdog.model_queries import _enrich_part_bounding_box_extremes

        summary["bounding_box_extremes"] = _enrich_part_bounding_box_extremes(
            summary["bounding_box_extremes"], state
        )
    if "native_outline_mm" in summary and summary["native_outline_mm"] is not None:
        summary["primary_envelope_key"] = "native_outline_mm"
        summary["envelope_basis_note"] = (
            "native_outline_mm is Creo's kernel regeneration outline (often tighter on revolved "
            "outer diameters), while bounding_box_mm is the tessellated solid-face union box "
            "(can sit slightly inward on curved faces). When the two differ, compare both "
            "with bounding_box_extremes and outline_vs_tessellation."
        )
    comparison = summary.get("outline_vs_tessellation")
    if isinstance(comparison, dict) and comparison.get("state") == "mismatch":
        # BUG-304: native_outline_mm can sit inside the true envelope (a cylinder
        # reads tighter than its radius), so a mismatch demotes it as the envelope
        # basis and points callers at the measured extremes instead.
        recommended = next(
            (
                key
                for key in ("bounding_box_extremes", "bounding_box_mm")
                if summary.get(key) is not None
            ),
            None,
        )
        if recommended is not None:
            summary["recommended_envelope_key"] = recommended
        degradation = (
            "Degraded (BUG-304): native_outline_mm under-reports cylinder envelopes in this "
            "snapshot (outline_vs_tessellation.state='mismatch'); use "
            + (f"'{recommended}'" if recommended is not None else "bounding_box_extremes")
            + " for envelope claims."
        )
        if "envelope_basis_note" in summary:
            summary["envelope_basis_note"] += " " + degradation
        else:
            summary["envelope_basis_note"] = degradation
    component_bounds = state.get("component_bounds")
    if isinstance(component_bounds, dict):
        # FEAT-120: the audit's shape without the per-component boxes, so a
        # summary stays inside the response budget for a 46-instance assembly.
        summary["component_bounds"] = {
            key: component_bounds[key]
            for key in (
                "source",
                "applicability",
                "component_count",
                "measured_component_count",
                "truncated",
            )
            if key in component_bounds
        }
        summary["component_bounds"]["items_hint"] = (
            "Read per-component boxes in data.component_bounds via "
            "creo_inspect_model(detail='full', section='component_bounds'), or "
            "creo_get_job(detail='compact'|'poll', sections=['component_bounds']); returns one "
            "bounding_box_mm (with label/source_model_id/feature_id) per component occurrence"
        )
    # FEAT-120 range 2: world-space cylinder axes in the full inspection; the
    # summary keeps only counts so a 46-instance assembly stays inside budget.
    component_axes = state.get("component_cylindrical_axes")
    if isinstance(component_axes, dict):
        summary["component_cylindrical_axes"] = {
            key: component_axes[key]
            for key in ("source", "applicability", "axis_count", "returned_count", "truncated")
            if key in component_axes
        }
        summary["component_cylindrical_axes"]["items_hint"] = (
            "Read per-axis entries in data.component_cylindrical_axes via "
            "creo_inspect_model(detail='full', section='component_cylindrical_axes'), or "
            "creo_get_job(detail='compact'|'poll', sections=['component_cylindrical_axes']); "
            "returns label, source_model_id, surface_id, radius_mm, axis_world, origin_mm and span_mm"
        )
    # FEAT-131: per-feature round/chamfer sizes plus by-size aggregates for the
    # "R45.72x4" style build-sheet comparison. Evidence only; never a verdict.
    inventory = round_chamfer_inventory(state)
    if inventory is not None:
        summary["round_chamfer_inventory"] = inventory
    merged = None if is_assembly else _merged_topology_counts(state)
    if merged is not None:
        summary["merged_counts"] = merged
        summary["counts_convention"] = COUNTS_CONVENTION
        # BUG-240: publish the normalization rules with the counts so a
        # cross-software report never has to infer what was merged.
        summary["topology_normalization"] = {
            "applies_to": "merged_counts",
            "native_counts_key": "counts",
            "rules": list(TOPOLOGY_NORMALIZATION_RULES),
            "seam_edges_filtered": False,
            "vertices_normalized": False,
            "limitation": TOPOLOGY_NORMALIZATION_LIMITATION,
        }
    projected_summary = assembly_counts_projection(summary)
    verdict, reason = derive_single_material_solid(projected_summary)
    projected_summary["single_material_solid"] = verdict
    projected_summary["single_material_solid_reason"] = reason
    return projected_summary


def model_summary(model: dict[str, Any]) -> dict[str, Any]:
    result = {
        key: model[key]
        for key in (
            "model_id",
            "model_name",
            "model_type",
            "status",
            "revision",
            "created_at",
            "updated_at",
            "pending_job",
            "recovery_pending",
            "reconciliation",
            "part_sha256",
            "last_job",
            "last_write_job",
            "last_read_job",
            "last_query_at",
            "part_file",
            # FEAT-122: archive visibility is metadata, separate from status and
            # revision; old records without the flag stay visible as unarchived.
            "archived",
            "archived_at",
            "archive_reason",
            "restored_at",
        )
        if key in model
    }
    result["inspection"] = summary_of_model(model)
    saved = bool(model.get("inspection") or model.get("inspection_ref")) and bool(
        model.get("part_file")
    )
    snapshot_source = (
        model.get("snapshot_source")
        if saved and model.get("snapshot_source") == "refresh_verified"
        else ("saved_verified" if saved else "unavailable")
    )
    saved_at = model.get("updated_at")
    refreshed_at = (
        model.get("snapshot_refreshed_at") if snapshot_source == "refresh_verified" else None
    )
    # BUG-196 (0.51.0 review P1-2): `updated_at` is a revision/save timestamp,
    # not a measurement. When no verified inspection+file exists there is no
    # answer to "when was this measured?", so both the value and its provenance
    # must say `unavailable` instead of silently reusing `updated_at`/`save`.
    if snapshot_source == "unavailable":
        measured_at = None
        measured_at_source = "unavailable"
    elif refreshed_at:
        measured_at = refreshed_at
        measured_at_source = "refresh"
    else:
        measured_at = saved_at
        measured_at_source = "save"
    snapshot_meta: dict[str, Any] = {
        "source": snapshot_source,
        "revision": model.get("revision"),
        # ``at`` keeps its historical meaning: the save/revision timestamp of
        # the file the snapshot describes. A read-only backfill never moves it.
        "at": saved_at,
        "saved_at": saved_at,
        # ``measured_at`` answers "when was this snapshot last measured?" after
        # either a verified save or a read-only backfill (0.49.0 feedback).
        "measured_at": measured_at,
        "measured_at_source": measured_at_source,
        "live_state_verified": False,
        "mutation_pending": bool(model.get("pending_job") or model.get("recovery_pending")),
    }
    if refreshed_at:
        snapshot_meta["refreshed_at"] = refreshed_at
    insp_summary = result["inspection"]
    if saved and insp_summary.get("inspection_available"):
        counts = insp_summary.get("counts") or {}
        is_assembly = (
            model.get("model_type") == "assembly" or insp_summary.get("model_type") == "assembly"
        )
        has_surface_or_solid = bool(insp_summary.get("has_solid")) or (
            isinstance(counts.get("surfaces"), int) and counts["surfaces"] > 0
        )
        if has_surface_or_solid:
            required_keys = (
                ("total_surface_area_mm2", "bounding_box_mm")
                if is_assembly
                else ("total_surface_area_mm2", "bounding_box_mm", "merged_counts")
            )
            stale_fields = [key for key in required_keys if insp_summary.get(key) is None]
            if (
                insp_summary.get("bounding_box_source") == "legacy_regeneration_outline"
                and "bounding_box_mm" not in stale_fields
            ):
                stale_fields.append("bounding_box_mm")
            raw_insp = model.get("inspection")
            raw_surfaces = raw_insp.get("surfaces") if isinstance(raw_insp, dict) else None
            if (
                isinstance(raw_surfaces, list)
                and raw_surfaces
                and any(isinstance(s, dict) and s.get("area_mm2") is None for s in raw_surfaces)
            ):
                stale_fields.append("surfaces[].area_mm2")
            elif not is_assembly and raw_surfaces is None:
                surface_areas_avail = insp_summary.get("surface_areas_available")
                if surface_areas_avail is False or (
                    surface_areas_avail is None
                    and isinstance(counts.get("surfaces"), int)
                    and counts["surfaces"] > 0
                    and insp_summary.get("total_surface_area_mm2") is None
                ):
                    stale_fields.append("surfaces[].area_mm2")
            if stale_fields:
                snapshot_meta["stale_fields"] = stale_fields
                snapshot_meta["refresh_hint"] = (
                    "This snapshot predates newer inspection fields; call "
                    "creo_refresh_model(model_id, write_back_snapshot=True) to backfill metadata "
                    "without changing revision or model file bytes, or read "
                    "result.inspection_summary via creo_get_job(detail='compact', "
                    "sections=['inspection_summary']) / detail='full'."
                )
    result["snapshot"] = snapshot_meta
    result["detail_available"] = True
    source = model.get("adopted_from")
    result["adopted"] = bool(source and source.get("state") == "completed")
    result["source_kind"] = (source or {}).get("source_kind", "file" if source else "created")
    from creo_mechdog import feature_state

    tombstones = feature_state.tombstones_of(model)
    suppressed = feature_state.suppressed_of(model)
    # Bounded preview: counts stay complete, entries are capped so one registry
    # can never push a compact model summary past the 32 KiB page budget.
    limit = 20
    result["feature_state"] = {
        "tombstone_count": len(tombstones),
        "suppressed_count": len(suppressed),
        "tombstones": dict(list(tombstones.items())[:limit]),
        "suppressed": dict(list(suppressed.items())[:limit]),
        "entries_truncated": len(tombstones) > limit or len(suppressed) > limit,
    }
    return result
