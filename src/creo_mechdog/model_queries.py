"""Bounded saved-model queries; partial pages never pretend to be full snapshots."""

from __future__ import annotations

import base64
import hashlib
import json
import math
from collections.abc import Callable
from typing import Any

from creo_mechdog.f08_contract import is_cut_scope_body_id
from creo_mechdog.results.model_summary import (  # noqa: F401
    _CREO_TO_CROSS_CAD_SURFACE_TYPE,
    _DIM_TYPE_ANGLE,
    _DIM_TYPE_DIAMETER,
    _DIM_TYPE_LINEAR,
    _DIM_TYPE_RADIUS,
    _EDGE_NEAR_POLYLINES,
    _PRO_SRF_TYPE_NAMES,
    _ROUND_CHAMFER_MAX_ITEMS,
    ASSEMBLY_NOT_APPLICABLE_COUNT_KEYS,
    BODY_COUNT_KEYS,
    COUNT_KEYS,
    COUNTS_CONVENTION,
    FEAT_STATUS_NAMES,
    NEAR_SKIPPED_EDGE_ID_LIMIT,
    RESPONSE_BUDGET,
    SECTIONS,
    TOPOLOGY_NORMALIZATION_LIMITATION,
    TOPOLOGY_NORMALIZATION_RULES,
    _axis_distance,
    _cross_cad_surface_summary,
    _merged_topology_counts,
    _surface_area_state,
    _surface_type_summary,
    _vec_cross,
    _vec_dot,
    _vec_norm,
    assembly_counts_projection,
    body_counts,
    enforce_model_summary_budget,
    full_inspection_of_model,
    inspection_summary,
    model_summary,
    normalize_summary,
    qualify_bounding_box,
    round_chamfer_inventory,
    serialized_size,
    summary_of_model,
)


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


#: BUG-306: the saved model snapshot body — the fields whose change means the
#: records a paged query serves are no longer the ones the cursor was issued
#: for. Read-only jobs rewrite bookkeeping keys instead (``last_query_at``,
#: ``last_live_inspection``/``_ref``, ``last_job``, ``pending_job``) and must
#: never move the snapshot identity.
SNAPSHOT_BODY_KEYS = (
    "model_id",
    "revision",
    "part_sha256",
    "part_file",
    "snapshot_source",
    "snapshot_refreshed_at",
    "feature_state",
    "updated_at",
)

#: BUG-306: detail payload families hashed through their ref-or-inline content
#: identity so the sidecar split (``model_registry.split_details``) never moves
#: the fingerprint between two pages of one inspection.
SNAPSHOT_DETAIL_KEYS = ("inspection", "aliases")

#: BUG-306: bookkeeping keys a read-only job rewrites inside ``model_summary``
#: output; they describe query traffic, not the listed models.
LIST_BOOKKEEPING_KEYS = ("last_job", "last_query_at", "pending_job")


def _detail_identity(model: dict[str, Any], key: str) -> str | None:
    """Content identity of a detail family across inline and sidecar storage."""
    from creo_mechdog.inspection_refs import content_digest

    ref = model.get(f"{key}_ref")
    if isinstance(ref, dict) and isinstance(ref.get("sha256"), str):
        return ref["sha256"]
    inline = model.get(key)
    if isinstance(inline, dict) and inline:
        return content_digest(inline)
    return None


def model_snapshot_fingerprint(model: dict[str, Any]) -> str:
    """The paging snapshot identity of one model: the saved snapshot body only.

    BUG-306: a read-only job (``check_interference``, export, ...) used to move
    ``fingerprint(model)`` through bookkeeping writes and permanently invalidated
    every outstanding ``creo_inspect_model`` cursor ("Snapshot or query
    changed"). Real changes still move this identity: ``revision`` /
    ``part_sha256`` / ``part_file``, a snapshot refresh (``snapshot_source`` /
    ``snapshot_refreshed_at`` / inspection content), ``feature_state`` or
    ``updated_at``.
    """
    body: dict[str, Any] = {key: model.get(key) for key in SNAPSHOT_BODY_KEYS}
    for key in SNAPSHOT_DETAIL_KEYS:
        body[f"{key}_identity"] = _detail_identity(model, key)
    return fingerprint(body)


def _list_entry_identity(summary: dict[str, Any]) -> dict[str, Any]:
    """BUG-306: list identity without the bookkeeping a read-only job stamps."""
    entry = {key: value for key, value in summary.items() if key not in LIST_BOOKKEEPING_KEYS}
    snapshot = entry.get("snapshot")
    if isinstance(snapshot, dict):
        entry["snapshot"] = {
            key: value for key, value in snapshot.items() if key != "mutation_pending"
        }
    return entry


def encode_cursor(value: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()


def decode_cursor(cursor: str | None) -> dict[str, Any] | None:
    if cursor is None:
        return None
    if len(cursor) > 4096:
        raise ValueError("Invalid query cursor")
    try:
        value = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Invalid query cursor") from exc
    if not isinstance(value, dict) or type(value.get("offset")) is not int or value["offset"] < 0:
        raise ValueError("Invalid query cursor")
    return value


def _surface_owner_map(
    state: dict[str, Any], aliases: dict[str, Any] | None = None
) -> dict[int, tuple[int, str | None]]:
    """Map surface_id -> (feature_id, feature_label) from a part inspection snapshot."""
    surfaces = state.get("surfaces")
    features = state.get("features")
    if not isinstance(surfaces, list) or not isinstance(features, list):
        return {}
    known_surface_ids = {
        s.get("id") for s in surfaces if isinstance(s, dict) and type(s.get("id")) is int
    }
    if not known_surface_ids:
        return {}
    fid_to_label: dict[int, str] = {}
    if isinstance(aliases, dict):
        for lbl, meta in aliases.items():
            if isinstance(meta, dict) and type(meta.get("feature_id")) is int:
                fid_to_label[meta["feature_id"]] = str(lbl)
    owners: dict[int, tuple[int, str | None]] = {}
    for feat in features:
        if not isinstance(feat, dict) or type(feat.get("id")) is not int:
            continue
        fid = feat["id"]
        flabel = fid_to_label.get(fid) or (feat.get("label") or feat.get("name") or None)
        for item in feat.get("geometry_items") or ():
            if not isinstance(item, dict):
                continue
            sid = item.get("id")
            if type(sid) is int and sid in known_surface_ids and sid not in owners:
                owners[sid] = (fid, str(flabel) if flabel else None)
    return owners


def _enrich_part_bounding_box_extremes(
    extremes: Any, state: dict[str, Any], aliases: dict[str, Any] | None = None
) -> Any:
    """Attach owning feature_id and feature_label onto part bounding_box_extremes entries."""
    if not isinstance(extremes, dict) or state.get("model_type") == "assembly":
        return extremes
    owners = _surface_owner_map(state, aliases)
    if not owners:
        return extremes
    enriched: dict[str, Any] = {}
    for axis, bounds in extremes.items():
        if not isinstance(bounds, dict):
            enriched[axis] = bounds
            continue
        axis_out: dict[str, Any] = {}
        for side, entry in bounds.items():
            if not isinstance(entry, dict):
                axis_out[side] = entry
                continue
            sid = entry.get("surface_id")
            if type(sid) is int and sid in owners and "feature_id" not in entry:
                fid, flabel = owners[sid]
                updated = {**entry, "feature_id": fid}
                if flabel:
                    updated["feature_label"] = flabel
                axis_out[side] = updated
            else:
                axis_out[side] = entry
        enriched[axis] = axis_out
    return enriched


def _feature_extents_mm(state: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Aggregate per-feature [min, max] mm bounding boxes from surface bboxes."""
    surfaces = state.get("surfaces")
    features = state.get("features")
    if not isinstance(surfaces, list) or not isinstance(features, list):
        return {}
    length_unit = state.get("length_unit")
    scale = 1.0
    if isinstance(length_unit, dict):
        raw_scale = length_unit.get("scale_to_mm")
        if type(raw_scale) in (int, float) and math.isfinite(raw_scale) and raw_scale > 0:
            scale = float(raw_scale)
    surf_bbox: dict[int, tuple[list[float], list[float]]] = {}
    for surf in surfaces:
        if not isinstance(surf, dict) or type(surf.get("id")) is not int:
            continue
        bbox = surf.get("bbox")
        if (
            isinstance(bbox, list)
            and len(bbox) == 2
            and isinstance(bbox[0], list)
            and isinstance(bbox[1], list)
            and len(bbox[0]) == 3
            and len(bbox[1]) == 3
        ):
            try:
                lo = [float(v) * scale for v in bbox[0]]
                hi = [float(v) * scale for v in bbox[1]]
            except (TypeError, ValueError):
                continue
            if all(math.isfinite(v) for v in lo + hi):
                surf_bbox[surf["id"]] = (lo, hi)
    if not surf_bbox:
        return {}
    extents: dict[int, dict[str, Any]] = {}
    for feat in features:
        if not isinstance(feat, dict) or type(feat.get("id")) is not int:
            continue
        mins = [float("inf")] * 3
        maxs = [float("-inf")] * 3
        count = 0
        for item in feat.get("geometry_items") or ():
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type is not None and item_type != 5:  # PRO_SURFACE = 5
                continue
            sid = item.get("id")
            if type(sid) is int and sid in surf_bbox:
                lo, hi = surf_bbox[sid]
                count += 1
                for k in range(3):
                    if lo[k] < mins[k]:
                        mins[k] = lo[k]
                    if hi[k] > maxs[k]:
                        maxs[k] = hi[k]
        if count > 0:
            extents[feat["id"]] = {
                "min": [round(v, 6) for v in mins],
                "max": [round(v, 6) for v in maxs],
                "surface_count": count,
                "extent_basis": "current_owned_surfaces",
            }
    return extents


def _body_records(records: list[Any]) -> list[Any]:
    return [
        {**record, "cut_scope_id_eligible": is_cut_scope_body_id(record.get("id"))}
        if isinstance(record, dict)
        else record
        for record in records
    ]


def section_records(model: dict[str, Any], section: str) -> list[Any] | None:
    state = full_inspection_of_model(model)
    if section == "metadata":
        excluded = set(SECTIONS) | set(inspection_summary(state)) | {"counts", _EDGE_NEAR_POLYLINES}
        return [{"name": key, "value": val} for key, val in state.items() if key not in excluded]
    if section in ("aliases", "parameters"):
        if section == "aliases":
            # Split registry records keep aliases in a controlled sidecar
            # (BUG-077); resolve on demand, never inline into every page read.
            from creo_mechdog.model_registry import aliases_of

            values = aliases_of(model)
        else:
            values = full_inspection_of_model(model).get("parameters")
        return (
            [{"name": key, "value": val} for key, val in (values or {}).items()]
            if isinstance(values, dict)
            else None
        )
    if section in ("dimensions", "feature_geometry", "sketch_dimensions"):
        features = state.get("features")
        if not isinstance(features, list):
            return None
        field = {
            "dimensions": "dimensions",
            "feature_geometry": "geometry_items",
            "sketch_dimensions": "sketch_dimensions",
        }[section]
        return [{"feature_id": f["id"], **entry} for f in features for entry in f.get(field, [])]
    if section in ("component_bounds", "component_cylindrical_axes"):
        block = state.get(section)
        if isinstance(block, dict) and isinstance(block.get("items"), list):
            # BUG-288: attach business label and source_model_id (joining strictly
            # on model_identity+feature_id) so callers can identify which component
            # owns each bounding box or cylinder axis without cross-referencing aliases.
            from creo_mechdog import component_identity

            decorated = component_identity.decorate_component_records(model, block["items"])
            result_items = []
            for raw, dec in zip(block["items"], decorated):
                if not isinstance(raw, dict):
                    result_items.append(raw)
                    continue
                enriched = {
                    "label": dec.get("label"),
                    "source_model_id": dec.get("source_model_id"),
                    **raw,
                }
                result_items.append(enriched)
            return result_items
        return None
    values = state.get(section)
    if not isinstance(values, list):
        return None
    if section == "bodies":
        return _body_records(values)
    if section == "quilts":
        from creo_mechdog import quilt_aliases

        aliases_by_qid = quilt_aliases.active_aliases_by_quilt_id(model)
        features_by_id = {
            f.get("id"): f.get("name") or f.get("label")
            for f in (state.get("features") or [])
            if isinstance(f, dict) and isinstance(f.get("id"), int)
        }
        normalized_quilts = []
        for record in values:
            if not isinstance(record, dict):
                normalized_quilts.append(record)
                continue
            item = dict(record)
            if item.get("id") is None and item.get("quilt_id") is not None:
                item["id"] = item["quilt_id"]
            if not item.get("name"):
                fids = item.get("feature_ids") or []
                names = [
                    features_by_id[fid]
                    for fid in fids
                    if isinstance(fid, int) and features_by_id.get(fid)
                ]
                if names:
                    item["name"] = names[0]
                    item.setdefault("feature_names", names)
            qid = item.get("id")
            if isinstance(qid, int) and qid in aliases_by_qid:
                item["quilt_aliases"] = aliases_by_qid[qid]
            normalized_quilts.append(item)
        return normalized_quilts
    if section == "components":
        # FEAT-023/T09A: project business labels and source identity onto the
        # physical-copy records at query time (join key: model identity plus
        # feature_id). Stored inspection payloads are never rewritten.
        from creo_mechdog import component_identity

        return component_identity.decorate_component_records(model, values)
    if section == "features":
        # Large nested collections have their own independently paginated sections.
        return [
            {
                key: val
                for key, val in f.items()
                if key not in ("dimensions", "geometry_items", "sketch_dimensions", "datum_axes")
            }
            for f in values
        ]
    if section == "surfaces":
        # BUG-307: surface records name a cylinder/cone/torus radius `radius`
        # while surface_filter takes `radius_mm`; publish the mm alias on the
        # query view and keep the native key unchanged.
        surfaced = []
        for record in values:
            if isinstance(record, dict) and "radius" in record and "radius_mm" not in record:
                item = dict(record)
                item["radius_mm"] = record["radius"]
                surfaced.append(item)
            else:
                surfaced.append(record)
        return surfaced
    return values


NEAR_SECTIONS = ("edges", "surfaces")


def _validate_near(near: Any, max_distance_mm: Any) -> tuple[list[float], float | None]:
    if not isinstance(near, (list, tuple)) or len(near) != 3:
        raise ValueError("near must be a 3-element [x, y, z] coordinate in mm")
    coords: list[float] = []
    for index, value in enumerate(near):
        if isinstance(value, bool) or type(value) not in (int, float):
            raise ValueError(f"near[{index}] must be a finite number")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"near[{index}] must be finite")
        coords.append(number)
    limit_dist: float | None = None
    if max_distance_mm is not None:
        if isinstance(max_distance_mm, bool) or type(max_distance_mm) not in (int, float):
            raise ValueError("max_distance_mm must be a non-negative finite number")
        limit_dist = float(max_distance_mm)
        if not math.isfinite(limit_dist) or limit_dist < 0:
            raise ValueError("max_distance_mm must be a non-negative finite number")
    return coords, limit_dist


def _point_vec(value: Any) -> tuple[float, float, float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    try:
        x, y, z = float(value[0]), float(value[1]), float(value[2])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        return None
    return (x, y, z)


def _segment_projection(
    p: tuple[float, float, float], a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, tuple[float, float, float]]:
    """Distance from p to segment ab and the closest point on the segment."""
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    len_sq = dx * dx + dy * dy + dz * dz
    if len_sq <= 1e-18:
        return math.dist(p, a), a
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy + (p[2] - a[2]) * dz) / len_sq
    t = max(0.0, min(1.0, t))
    closest = (a[0] + dx * t, a[1] + dy * t, a[2] + dz * t)
    return math.dist(p, closest), closest


def _arc_projection(
    p: tuple[float, float, float], arc: dict[str, Any]
) -> tuple[float | None, tuple[float, float, float] | None]:
    """Distance from p to arc and the closest point on the arc (None if unusable)."""
    origin = _point_vec(arc.get("origin"))
    v1 = _point_vec(arc.get("v1"))
    v2 = _point_vec(arc.get("v2"))
    try:
        radius = float(arc["radius"])
        start_a = float(arc.get("start_angle", 0.0))
        end_a = float(arc.get("end_angle", 2.0 * math.pi))
    except (KeyError, TypeError, ValueError):
        return None, None
    if origin is None or v1 is None or v2 is None or not math.isfinite(radius) or radius < 0:
        return None, None
    n1 = math.sqrt(v1[0] ** 2 + v1[1] ** 2 + v1[2] ** 2)
    n2 = math.sqrt(v2[0] ** 2 + v2[1] ** 2 + v2[2] ** 2)
    if n1 <= 1e-12 or n2 <= 1e-12:
        return math.dist(p, origin), origin
    u1 = (v1[0] / n1, v1[1] / n1, v1[2] / n1)
    u2 = (v2[0] / n2, v2[1] / n2, v2[2] / n2)
    rel = (p[0] - origin[0], p[1] - origin[1], p[2] - origin[2])
    c1 = rel[0] * u1[0] + rel[1] * u1[1] + rel[2] * u1[2]
    c2 = rel[0] * u2[0] + rel[1] * u2[1] + rel[2] * u2[2]
    two_pi = 2.0 * math.pi
    span = end_a - start_a
    if span < 0:
        span += two_pi
    angle = math.atan2(c2, c1)
    if span < two_pi - 1e-6:
        offset = (angle - start_a) % two_pi
        if offset > span:
            # Clamp to closer of start_angle or end_angle
            cand_start = (
                origin[0] + radius * (math.cos(start_a) * u1[0] + math.sin(start_a) * u2[0]),
                origin[1] + radius * (math.cos(start_a) * u1[1] + math.sin(start_a) * u2[1]),
                origin[2] + radius * (math.cos(start_a) * u1[2] + math.sin(start_a) * u2[2]),
            )
            cand_end = (
                origin[0] + radius * (math.cos(end_a) * u1[0] + math.sin(end_a) * u2[0]),
                origin[1] + radius * (math.cos(end_a) * u1[1] + math.sin(end_a) * u2[1]),
                origin[2] + radius * (math.cos(end_a) * u1[2] + math.sin(end_a) * u2[2]),
            )
            dist_start = math.dist(p, cand_start)
            dist_end = math.dist(p, cand_end)
            if dist_start <= dist_end:
                return dist_start, cand_start
            return dist_end, cand_end
    closest = (
        origin[0] + radius * (math.cos(angle) * u1[0] + math.sin(angle) * u2[0]),
        origin[1] + radius * (math.cos(angle) * u1[1] + math.sin(angle) * u2[1]),
        origin[2] + radius * (math.cos(angle) * u1[2] + math.sin(angle) * u2[2]),
    )
    return math.dist(p, closest), closest


def _record_distance(
    section: str,
    record: dict[str, Any],
    target: list[float],
    edge_polyline: Any = None,
    edge_scale_mm: float = 1.0,
) -> dict[str, Any] | None:
    """Return a distance and nearest point, or None for unmeasured geometry."""
    p = (target[0], target[1], target[2])
    if section == "edges":
        native_p = (p[0] / edge_scale_mm, p[1] / edge_scale_mm, p[2] / edge_scale_mm)
        start = _point_vec(record.get("start"))
        end = _point_vec(record.get("end"))
        arc = record.get("arc")
        if start is not None and end is not None:
            dist, closest = _segment_projection(native_p, start, end)
            source = "segment"
        elif isinstance(arc, dict):
            dist, closest = _arc_projection(native_p, arc)
            source = "arc"
        elif isinstance(edge_polyline, list) and len(edge_polyline) >= 2:
            points = [_point_vec(point) for point in edge_polyline]
            if any(point is None for point in points):
                return None
            dist, closest = min(
                (_segment_projection(native_p, a, b) for a, b in zip(points, points[1:])),
                key=lambda projection: projection[0],
            )
            source = "curve_polyline"
        else:
            return None
        if dist is None or closest is None:
            return None
        return {
            "distance": dist * edge_scale_mm,
            "source": source,
            "nearest_point": tuple(coord * edge_scale_mm for coord in closest),
        }
    if section == "surfaces":
        bbox = record.get("bbox")
        if isinstance(bbox, (list, tuple)) and len(bbox) == 2:
            lo = _point_vec(bbox[0])
            hi = _point_vec(bbox[1])
            if lo is not None and hi is not None:
                cx = min(max(p[0], lo[0]), hi[0])
                cy = min(max(p[1], lo[1]), hi[1])
                cz = min(max(p[2], lo[2]), hi[2])
                closest = (cx, cy, cz)
                return {
                    "distance": math.dist(p, closest),
                    "source": "surface_bbox",
                    "nearest_point": closest,
                }
        origin = _point_vec(record.get("origin"))
        if origin is not None:
            return {
                "distance": math.dist(p, origin),
                "source": "surface_origin",
                "nearest_point": origin,
            }
    return None


def _status_view(model: dict[str, Any]) -> dict[str, Any]:
    """Minimal <1 KiB scalar status view of one model (Feedback 2026-12-03 Item 4)."""
    summary = summary_of_model(model)
    return {
        "model_id": model.get("model_id"),
        "model_name": model.get("model_name"),
        "model_type": model.get("model_type") or summary.get("model_type"),
        "status": model.get("status"),
        "revision": model.get("revision"),
        "volume_mm3": summary.get("volume_mm3"),
        "total_surface_area_mm2": summary.get("total_surface_area_mm2"),
        "bounding_box_mm": summary.get("bounding_box_mm"),
        "counts": summary.get("counts"),
        "body_counts": summary.get("body_counts"),
        # FEAT-122: archived models stay listed here only when the caller asks
        # for them; the scalar view names the state and restore time.
        "archived": model.get("archived") is True,
        "archived_at": model.get("archived_at"),
        "restored_at": model.get("restored_at"),
    }


def _validate_surface_filter(surface_filter: Any) -> dict[str, Any]:
    if not isinstance(surface_filter, dict) or not surface_filter:
        raise ValueError("surface_filter must be a non-empty object")
    allowed_keys = {
        "type",
        "radius_mm",
        "radius_tolerance_mm",
        "axis",
        "normal",
        "normal_directed",
        "axis_tolerance_deg",
        "body_id",
    }
    unknown = sorted(set(surface_filter.keys()) - allowed_keys)
    if unknown:
        raise ValueError(f"surface_filter has unknown key(s): {', '.join(unknown)}")
    out: dict[str, Any] = {}
    if "type" in surface_filter and surface_filter["type"] is not None:
        stype = surface_filter["type"]
        if isinstance(stype, str):
            norm = stype.strip().lower()
            if norm not in ("cylinder", "plane"):
                raise ValueError("surface_filter.type string must be 'cylinder' or 'plane'")
            out["type"] = norm
        elif type(stype) is int:
            out["type"] = stype
        else:
            raise ValueError(
                "surface_filter.type must be 'cylinder', 'plane', or integer ProSrftype"
            )
    if "radius_mm" in surface_filter and surface_filter["radius_mm"] is not None:
        r = surface_filter["radius_mm"]
        if (
            isinstance(r, bool)
            or not isinstance(r, (int, float))
            or not math.isfinite(float(r))
            or float(r) <= 0
        ):
            raise ValueError("surface_filter.radius_mm must be a positive finite number")
        out["radius_mm"] = float(r)
    tol_r = surface_filter.get("radius_tolerance_mm", 0.05)
    if (
        isinstance(tol_r, bool)
        or not isinstance(tol_r, (int, float))
        or not math.isfinite(float(tol_r))
        or float(tol_r) < 0
    ):
        raise ValueError("surface_filter.radius_tolerance_mm must be a non-negative finite number")
    out["radius_tolerance_mm"] = float(tol_r)
    tol_deg = surface_filter.get("axis_tolerance_deg", 1.0)
    if (
        isinstance(tol_deg, bool)
        or not isinstance(tol_deg, (int, float))
        or not math.isfinite(float(tol_deg))
        or float(tol_deg) < 0
    ):
        raise ValueError("surface_filter.axis_tolerance_deg must be a non-negative finite number")
    out["axis_tolerance_deg"] = float(tol_deg)
    for vec_key in ("axis", "normal"):
        if vec_key in surface_filter and surface_filter[vec_key] is not None:
            v = surface_filter[vec_key]
            if (
                not isinstance(v, list)
                or len(v) != 3
                or any(
                    isinstance(c, bool)
                    or not isinstance(c, (int, float))
                    or not math.isfinite(float(c))
                    for c in v
                )
            ):
                raise ValueError(f"surface_filter.{vec_key} must be a finite [x, y, z] vector")
            norm_len = math.sqrt(sum(float(c) ** 2 for c in v))
            if norm_len < 1e-12:
                raise ValueError(f"surface_filter.{vec_key} must be non-zero")
            out[vec_key] = [float(c) / norm_len for c in v]
    if "normal_directed" in surface_filter and surface_filter["normal_directed"] is not None:
        nd = surface_filter["normal_directed"]
        if not isinstance(nd, bool):
            raise ValueError("surface_filter.normal_directed must be a boolean")
        out["normal_directed"] = nd
    elif "normal" in out:
        out["normal_directed"] = True
    if "body_id" in surface_filter and surface_filter["body_id"] is not None:
        bid = surface_filter["body_id"]
        if type(bid) is not int:
            raise ValueError("surface_filter.body_id must be an integer")
        out["body_id"] = bid
    return out


def _matches_surface_filter(record: dict[str, Any], flt: dict[str, Any]) -> bool:
    if not isinstance(record, dict):
        return False
    if "body_id" in flt and record.get("body_id") != flt["body_id"]:
        return False
    want_type = flt.get("type")
    if want_type == "cylinder":
        if not (
            isinstance(record.get("radius"), (int, float)) and isinstance(record.get("axis"), list)
        ):
            return False
    elif want_type == "plane":
        if not (isinstance(record.get("normal"), list) and "radius" not in record):
            return False
    elif isinstance(want_type, int):
        if record.get("type") != want_type:
            return False
    if "radius_mm" in flt:
        r = record.get("radius")
        if (
            not isinstance(r, (int, float))
            or abs(float(r) - flt["radius_mm"]) > flt["radius_tolerance_mm"]
        ):
            return False
    min_cos = math.cos(math.radians(flt["axis_tolerance_deg"]))
    for vec_key in ("axis", "normal"):
        if vec_key in flt:
            rv = record.get(vec_key)
            if not isinstance(rv, list) or len(rv) != 3:
                return False
            rlen = math.sqrt(sum(float(c) ** 2 for c in rv))
            if rlen < 1e-12:
                return False
            dot_val = sum((float(rv[i]) / rlen) * flt[vec_key][i] for i in range(3))
            if vec_key == "normal" and flt.get("normal_directed", True):
                if dot_val < min_cos:
                    return False
            elif abs(dot_val) < min_cos:
                return False
    return True


_EDGE_TYPE_NAMES: dict[int, str] = {
    1: "point",
    2: "line",
    3: "arc",
    6: "text",
    8: "arrow",
    10: "circle",
    12: "spline",
    19: "b_spline",
    30: "ellipse",
    40: "polygon",
    41: "composite_curve",
    56: "surface_curve",
    62: "param_curve",
}


def _enrich_edge_record(record: dict[str, Any], scale_to_mm: float | None) -> dict[str, Any]:
    """Ensure edges expose readable ``type_name`` and unified ``midpoint_mm`` (FEAT-189)."""
    out = dict(record)
    if "type_name" not in out and isinstance(out.get("type"), int):
        out["type_name"] = _EDGE_TYPE_NAMES.get(out["type"], "other")
    if "midpoint_mm" not in out and scale_to_mm is not None and scale_to_mm > 0:
        start = out.get("start")
        end = out.get("end")
        arc = out.get("arc")
        curve_mid = out.get("curve_midpoint")
        if (
            isinstance(start, (list, tuple))
            and len(start) == 3
            and isinstance(end, (list, tuple))
            and len(end) == 3
        ):
            out["midpoint_mm"] = [
                0.5 * (float(start[i]) + float(end[i])) * scale_to_mm for i in range(3)
            ]
        elif (
            isinstance(arc, dict)
            and isinstance(arc.get("origin"), (list, tuple))
            and len(arc["origin"]) == 3
            and isinstance(arc.get("v1"), (list, tuple))
            and len(arc["v1"]) == 3
            and isinstance(arc.get("v2"), (list, tuple))
            and len(arc["v2"]) == 3
            and isinstance(arc.get("radius"), (int, float))
            and isinstance(arc.get("start_angle"), (int, float))
            and isinstance(arc.get("end_angle"), (int, float))
        ):
            mid_a = 0.5 * (float(arc["start_angle"]) + float(arc["end_angle"]))
            r = float(arc["radius"])
            ca, sa = math.cos(mid_a), math.sin(mid_a)
            org, v1, v2 = arc["origin"], arc["v1"], arc["v2"]
            out["midpoint_mm"] = [
                (float(org[i]) + r * (ca * float(v1[i]) + sa * float(v2[i]))) * scale_to_mm
                for i in range(3)
            ]
        elif isinstance(curve_mid, (list, tuple)) and len(curve_mid) == 3:
            out["midpoint_mm"] = [float(curve_mid[i]) * scale_to_mm for i in range(3)]
    return out


def _normalize_inspect_fields(fields: Any) -> list[str] | None:
    if fields is None:
        return None
    if not isinstance(fields, (list, tuple)) or not fields:
        raise ValueError(
            "fields must be a non-empty list of record keys; omit it to return every field"
        )
    normalized: list[str] = []
    for field in fields:
        if not isinstance(field, str) or not field:
            raise ValueError(f"fields entries must be non-empty strings; got {field!r}")
        if field in normalized:
            raise ValueError(f"fields lists {field!r} twice; ask for each key once")
        normalized.append(field)
    return normalized


def inspect_page(
    model: dict[str, Any],
    detail: str = "compact",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
    near: list[float] | None = None,
    max_distance_mm: float | None = None,
    label: str | None = None,
    surface_filter: dict[str, Any] | None = None,
    include_extent: bool = False,
    fields: list[str] | None = None,
    include_summary: bool = True,
    include_geometry_ids: bool = False,
) -> dict[str, Any]:
    if detail not in ("compact", "full"):
        raise ValueError("detail must be compact or full")
    if section == "status":
        if (
            cursor is not None
            or near is not None
            or max_distance_mm is not None
            or label is not None
            or surface_filter is not None
            or include_extent
            or include_geometry_ids
            or fields is not None
        ):
            raise ValueError(
                "section='status' does not accept cursor, near, max_distance_mm, label, "
                "surface_filter, include_extent, include_geometry_ids or fields"
            )
        return {
            **_status_view(model),
            "detail": detail,
            "section": "status",
            "complete": True,
        }
    if section == "design_intent":
        if (
            cursor is not None
            or near is not None
            or max_distance_mm is not None
            or label is not None
            or surface_filter is not None
            or include_extent
            or include_geometry_ids
            or fields is not None
        ):
            raise ValueError(
                "section='design_intent' does not accept cursor, near, max_distance_mm, label, "
                "surface_filter, include_extent, include_geometry_ids or fields"
            )
        from creo_mechdog.design_intent import build_design_intent

        return build_design_intent(model, detail=detail, budget=RESPONSE_BUDGET)
    if not 1 <= limit <= 200:
        raise ValueError("limit must be 1–200")
    if section is not None and section not in SECTIONS:
        raise ValueError("Unknown section; use " + ", ".join(SECTIONS))
    if detail == "compact" and (
        section is not None
        or cursor is not None
        or near is not None
        or max_distance_mm is not None
        or surface_filter is not None
        or include_extent
        or include_geometry_ids
        or fields is not None
    ):
        raise ValueError(
            "section/cursor/near/surface_filter/include_extent/include_geometry_ids/fields "
            "require detail=full"
        )
    if fields is not None and section is None:
        raise ValueError("fields requires detail=full and a specific section")
    normalized_fields = _normalize_inspect_fields(fields)
    if include_extent and section != "features":
        raise ValueError("include_extent requires section=features")
    if include_geometry_ids and section != "features":
        raise ValueError("include_geometry_ids requires detail=full and section=features")
    if max_distance_mm is not None and near is None:
        raise ValueError("max_distance_mm requires near=[x, y, z]")
    if label is not None:
        # Feedback 2026-12-03 S10: an exact-label lookup is a feature query, not
        # a generic page filter. Refusing other sections keeps the paging
        # identity honest instead of silently returning an unfiltered page.
        if detail != "full":
            raise ValueError("label requires detail=full")
        if section != "features":
            raise ValueError("label filter requires section=features")
        if not isinstance(label, str) or not label:
            raise ValueError("label must be a non-empty feature label")
    parsed_surface_filter: dict[str, Any] | None = None
    if surface_filter is not None:
        if detail != "full":
            raise ValueError("surface_filter requires detail=full")
        if section != "surfaces":
            raise ValueError("surface_filter requires section=surfaces")
        parsed_surface_filter = _validate_surface_filter(surface_filter)
    near_point: list[float] | None = None
    near_limit: float | None = None
    if near is not None:
        if section not in NEAR_SECTIONS:
            raise ValueError("near spatial filter requires section=" + " or ".join(NEAR_SECTIONS))
        near_point, near_limit = _validate_near(near, max_distance_mm)
    response = model_summary(model)
    if near_point is not None:
        # BUG-241 (gap 5.5): an assembly snapshot carries no part-level edge or
        # surface records, so a proximity query used to answer scanned_total=0
        # and read as "nothing is near this point". Refuse it and name the
        # part-level route instead of publishing an empty measurement.
        inspection = response.get("inspection")
        model_type = model.get("model_type") or (
            inspection.get("model_type") if isinstance(inspection, dict) else None
        )
        if model_type == "assembly":
            raise ValueError(
                "near spatial filter is part-level only: an assembly snapshot has no edge or "
                "surface records, so it cannot answer a proximity query. Use "
                "creo_list_components to enumerate the instances, then call "
                "creo_inspect_model(detail='full', section='edges'|'surfaces', near=[x,y,z]) "
                "on each part model_id; for the assembly as a whole compare bounding_box_mm "
                "against the expected extremes."
            )
    response.update(detail=detail, sections_available=list(SECTIONS), complete=detail == "compact")
    surface_summary: dict[str, dict[str, Any]] | None = None
    cross_cad_surfaces: tuple[dict[str, dict[str, Any]], dict[str, str]] | None = None
    _insp_block = response.get("inspection")
    _model_type = model.get("model_type") or (
        _insp_block.get("model_type") if isinstance(_insp_block, dict) else None
    )
    if _model_type != "assembly" and (section is None or section == "surfaces"):
        surface_summary = _surface_type_summary(section_records(model, "surfaces"))
        if surface_summary is not None:
            response["surface_type_summary"] = surface_summary
            cross_cad_surfaces = _cross_cad_surface_summary(surface_summary)
            if cross_cad_surfaces is not None:
                response["cross_cad_surface_summary"] = cross_cad_surfaces[0]
                if cross_cad_surfaces[1]:
                    response["surface_type_aliases"] = cross_cad_surfaces[1]
    if detail == "compact":
        return enforce_model_summary_budget(response, budget=RESPONSE_BUDGET)
    token = decode_cursor(cursor)
    identity: dict[str, Any] = {
        "model_id": model["model_id"],
        "revision": model["revision"],
        "snapshot_hash": model_snapshot_fingerprint(model),
        "section": section,
    }
    if label is not None:
        identity["label"] = label
    if include_extent:
        identity["include_extent"] = True
    if include_geometry_ids:
        identity["include_geometry_ids"] = True
    if parsed_surface_filter is not None:
        identity["surface_filter"] = parsed_surface_filter
    if near_point is not None:
        identity["near"] = near_point
        if near_limit is not None:
            identity["max_distance_mm"] = near_limit
    # FEAT-226: cursor is intentionally NOT bound to `fields` because field
    # projection only filters keys after slicing and never changes item order.
    if token and any(token.get(key) != value for key, value in identity.items()):
        raise ValueError("Snapshot or query changed; restart inspection without cursor")
    # Small legacy full snapshots remain available without collection reshaping.
    if section is None and token is None and near_point is None:
        whole = {
            **model,
            **{
                "detail": "full",
                "complete": True,
                "next_cursor": None,
                "snapshot": response["snapshot"],
            },
        }
        # Split registry records keep inspection/aliases in sidecars (BUG-077);
        # resolve them here so this shape carries the same sections the paged
        # shape serves from section_records, instead of only their *_ref stubs.
        if "inspection" not in whole and model.get("inspection_ref") is not None:
            resolved = full_inspection_of_model(model)
            if resolved:
                whole["inspection"] = resolved
        if "aliases" not in whole and model.get("aliases_ref") is not None:
            from creo_mechdog.model_registry import aliases_of

            resolved = aliases_of(model)
            if isinstance(resolved, dict):
                whole["aliases"] = resolved
        # The paged components section serves identity-decorated records; the
        # whole fast path must serve the same shape (T08 feature_state
        # precedent), so the two full shapes cannot disagree on labels.
        payload = whole.get("inspection")
        if isinstance(payload, dict):
            payload = qualify_bounding_box(payload)
            if _EDGE_NEAR_POLYLINES in payload:
                payload = {
                    key: value for key, value in payload.items() if key != _EDGE_NEAR_POLYLINES
                }
            # BUG-014 (0.51.0 review P1-1): the whole `full` read-back used to
            # serve the raw stored inspection, so an assembly's empty part-level
            # arrays still read as a measured zero while the compact view of the
            # same model already answered `null`. Project the same applicability
            # verdict onto the full payload WITHOUT dropping the component,
            # surface, volume or area records a full read is supposed to carry.
            # A real part with a measured zero keeps its 0: the projection is a
            # no-op unless model_type == "assembly".
            if payload.get("model_type") == "assembly":
                payload = assembly_counts_projection(payload)
            whole["inspection"] = payload
        # BUG-014: always publish the normalized summary beside the full
        # payload. Before this, a stored legacy summary was rewritten but an
        # inline-only snapshot had no `inspection_summary` block at all, so the
        # two `full` shapes (whole fast path vs paged sections) disagreed.
        whole["inspection_summary"] = response["inspection"]
        if surface_summary is not None:
            whole["surface_type_summary"] = surface_summary
        if cross_cad_surfaces is not None:
            whole["cross_cad_surface_summary"] = cross_cad_surfaces[0]
            if cross_cad_surfaces[1]:
                whole["surface_type_aliases"] = cross_cad_surfaces[1]
        if isinstance(payload, dict) and isinstance(payload.get("bodies"), list):
            payload = {**payload, "bodies": _body_records(payload["bodies"])}
            whole["inspection"] = payload
        if isinstance(payload, dict) and isinstance(payload.get("components"), list):
            from creo_mechdog import component_identity

            whole["inspection"] = {
                **payload,
                "components": component_identity.decorate_component_records(
                    model, payload["components"]
                ),
            }
        # The T08 registries ride in model_summary; the whole fast path serves
        # the same bounded feature_state section the paged shape serves, so the
        # two full shapes cannot disagree about tombstones/suppressions.
        whole["feature_state"] = response["feature_state"]
        if (
            serialized_size(whole) <= RESPONSE_BUDGET
            and max((len(section_records(model, name) or []) for name in SECTIONS), default=0)
            <= limit
        ):
            return whole
    names = [section] if section is not None else list(SECTIONS)
    if near_point is not None and section is not None:
        polylines: dict[str, Any] = {}
        edge_scale_mm = 1.0
        if section == "edges":
            snapshot = full_inspection_of_model(model)
            raw_items = snapshot.get("edges")
            if not isinstance(raw_items, list):
                raw_items = []
            length_unit = snapshot.get("length_unit")
            scale = length_unit.get("scale_to_mm") if isinstance(length_unit, dict) else None
            if type(scale) in (int, float) and math.isfinite(scale) and scale > 0:
                edge_scale_mm = scale
                index = snapshot.get(_EDGE_NEAR_POLYLINES)
                if isinstance(index, dict):
                    polylines = index
        else:
            raw_items = section_records(model, section) or []
        scored: list[tuple[float, int, dict[str, Any]]] = []
        skipped_total = 0
        skipped_edge_ids: list[int] = []
        skipped_edge_ids_truncated = False
        for index, record in enumerate(raw_items):
            if not isinstance(record, dict):
                skipped_total += 1
                continue
            rec_id = record.get("id")
            result = _record_distance(
                section, record, near_point, polylines.get(str(rec_id)), edge_scale_mm
            )
            if result is None:
                skipped_total += 1
                if section == "edges" and type(rec_id) is int:
                    if len(skipped_edge_ids) < NEAR_SKIPPED_EDGE_ID_LIMIT:
                        skipped_edge_ids.append(rec_id)
                    else:
                        skipped_edge_ids_truncated = True
                continue
            dist = result["distance"]
            if near_limit is not None and dist > near_limit:
                continue
            sort_id = rec_id if isinstance(rec_id, int) else index
            nearest = result["nearest_point"]
            enriched = {
                **record,
                "distance_mm": round(dist, 6),
                "distance_source": result["source"],
                "nearest_point": [
                    round(nearest[0], 6),
                    round(nearest[1], 6),
                    round(nearest[2], 6),
                ],
            }
            scored.append((dist, sort_id, enriched))
        scored.sort(key=lambda item: (item[0], item[1]))
        records = [(section, item[2]) for item in scored]
        response["near_filter"] = {
            "near_mm": near_point,
            "max_distance_mm": near_limit,
            "matched_total": len(records),
            "scanned_total": len(raw_items),
            "measured_total": len(raw_items) - skipped_total,
            "skipped_total": skipped_total,
        }
        if section == "edges":
            response["near_filter"].update(
                skipped_edge_ids=skipped_edge_ids,
                skipped_edge_ids_truncated=skipped_edge_ids_truncated,
            )
    else:
        records = [
            (name, record) for name in names for record in (section_records(model, name) or [])
        ]
        if label is not None:
            label_lower = label.lower()
            records = [
                (name, record)
                for name, record in records
                if (isinstance(record.get("label"), str) and record["label"].lower() == label_lower)
                or (isinstance(record.get("name"), str) and record["name"].lower() == label_lower)
            ]
            response["label_filter"] = {"label": label, "matched_total": len(records)}
        if include_extent and section == "features":
            extents = _feature_extents_mm(full_inspection_of_model(model))
            records = [
                (
                    name,
                    {**record, "extent_mm": extents.get(record.get("id"))}
                    if isinstance(record, dict)
                    else record,
                )
                for name, record in records
            ]
        if parsed_surface_filter is not None:
            scanned = len(records)
            records = [
                (name, record)
                for name, record in records
                if _matches_surface_filter(record, parsed_surface_filter)
            ]
            response["surface_filter"] = {
                **parsed_surface_filter,
                "scanned_total": scanned,
                "matched_total": len(records),
            }
    if include_geometry_ids and section == "features":
        # FEAT-279: expose owned geometry ids (and ready-to-use PRO_CURVE type=62
        # curve ids) straight on each feature row so callers do not have to
        # cross-join section='feature_geometry' by hand before surface_loft.
        by_owner: dict[int, list[dict[str, Any]]] = {}
        for item in section_records(model, "feature_geometry") or []:
            if isinstance(item, dict) and type(item.get("feature_id")) is int:
                by_owner.setdefault(item["feature_id"], []).append(item)
        decorated: list[tuple[str, Any]] = []
        for name, record in records:
            if isinstance(record, dict) and type(record.get("id")) is int:
                owned = by_owner.get(record["id"], [])
                geom_ids = sorted({it["id"] for it in owned if type(it.get("id")) is int})
                curve_ids = sorted(
                    {it["id"] for it in owned if type(it.get("id")) is int and it.get("type") == 62}
                )
                record = {
                    **record,
                    "geometry_ids": geom_ids,
                    "curve_geometry_ids": curve_ids,
                }
            decorated.append((name, record))
        records = decorated
        response["include_geometry_ids"] = True
    if section == "edges":
        unit_info = full_inspection_of_model(model).get("length_unit")
        raw_scale = unit_info.get("scale_to_mm") if isinstance(unit_info, dict) else None
        edge_scale = (
            float(raw_scale)
            if isinstance(raw_scale, (int, float))
            and not isinstance(raw_scale, bool)
            and math.isfinite(raw_scale)
            and raw_scale > 0
            else None
        )
        records = [
            (name, _enrich_edge_record(record, edge_scale) if isinstance(record, dict) else record)
            for name, record in records
        ]
    if normalized_fields is not None:
        records = [
            (
                name,
                {key: record[key] for key in normalized_fields if key in record}
                if isinstance(record, dict)
                else record,
            )
            for name, record in records
        ]
        response["fields"] = normalized_fields
    start = token["offset"] if token else 0
    if start > len(records):
        raise ValueError("Invalid query cursor offset")
    if section is not None:
        # BUG-288: when the caller asks for a specific section (e.g. component_bounds),
        # place the paged data and counts at the top of the JSON payload so clients
        # that truncate large tool outputs never hide data.<section> behind the ~4 KiB
        # inspection summary.
        ordered: dict[str, Any] = {
            "section": section,
            "returned_count": 0,
            "page_count": 0,
            "total_count": len(records),
            "offset": start,
            "complete": False,
            "next_cursor": None,
            "data": {name: [] for name in names},
            "unavailable_sections": [
                name for name in names if section_records(model, name) is None
            ],
        }
        if include_summary:
            ordered.update(response)
        else:
            # FEAT-226: omit repeated ~8 KiB inspection summary & sections_available on paged section reads.
            for keep_key in (
                "model_id",
                "model_name",
                "revision",
                "status",
                "detail",
                "fields",
                "near_filter",
                "label_filter",
                "surface_filter",
            ):
                if keep_key in response:
                    ordered[keep_key] = response[keep_key]
            ordered["include_summary"] = False
        response = ordered
    else:
        response.update(
            data={name: [] for name in names},
            complete=False,
            next_cursor=None,
            offset=start,
            section=section,
            unavailable_sections=[name for name in names if section_records(model, name) is None],
            returned_count=0,
            page_count=0,
            total_count=len(records),
        )
    end = start
    while end < len(records) and end - start < limit:
        name, record = records[end]
        response["data"][name].append(record)
        response["next_cursor"] = (
            encode_cursor({**identity, "offset": end + 1}) if end + 1 < len(records) else None
        )
        response["complete"] = end + 1 == len(records)
        response["returned_count"] = end + 1 - start
        response["page_count"] = end + 1 - start
        if serialized_size(response) > RESPONSE_BUDGET:
            response["data"][name].pop()
            if end == start:
                if include_summary and serialized_size(record) < RESPONSE_BUDGET:
                    raise ValueError(
                        f"Inspection summary and {name} record together exceed 32 KiB; "
                        f"retry section='{name}' with include_summary=false and limit=1"
                    )
                raise ValueError(
                    f"Single {name} record exceeds 32 KiB; request dimensions/feature_geometry/sketch_dimensions separately or inspect a narrower section"
                )
            break
        end += 1
    while True:
        response["next_cursor"] = (
            encode_cursor({**identity, "offset": end}) if end < len(records) else None
        )
        response["complete"] = end == len(records)
        response["returned_count"] = end - start
        response["page_count"] = end - start
        if serialized_size(response) <= RESPONSE_BUDGET:
            return response
        # FEAT-023: the cursor belongs to the page; when it no longer fits beside
        # the last record, that record moves to the next page instead of the whole
        # query failing with a budget error.
        if end - start <= 0:
            raise ValueError(
                "Query metadata exceeds response budget even with an empty page; "
                "request a narrower section"
            )
        end -= 1
        response["data"][records[end][0]].pop()


def list_page(
    models: list[dict[str, Any]],
    loader: Callable[[str], dict[str, Any]],
    detail: str = "compact",
    limit: int = 10,
    cursor: str | None = None,
    *,
    status: str | None = None,
    include_archived: bool = False,
) -> dict[str, Any]:
    if detail not in ("compact", "full", "status") or not 1 <= limit <= 50:
        raise ValueError("detail must be compact/full/status and limit must be 1–50")
    if type(include_archived) is not bool:
        raise ValueError("include_archived must be true or false")
    identity = {
        "detail": detail,
        "snapshot_hash": fingerprint([_list_entry_identity(summary) for summary in models]),
        "include_archived": include_archived,
    }
    if status is not None:
        identity["status"] = status
    token = decode_cursor(cursor)
    if token and token.get("status") != status:
        raise ValueError("Model list status filter changed; restart listing without cursor")
    if token and token.get("include_archived", False) != include_archived:
        raise ValueError("Model list archive filter changed; restart listing without cursor")
    if token and any(token.get(key) != value for key, value in identity.items()):
        raise ValueError("Model list changed; restart listing without cursor")
    start = token["offset"] if token else 0
    if start > len(models):
        raise ValueError("Invalid query cursor offset")
    response = {"models": [], "detail": detail, "complete": False, "next_cursor": None}
    if status is not None:
        response["status_filter"] = status
    if include_archived:
        response["include_archived"] = True
    end = start
    while end < len(models) and end - start < limit:
        model = models[end]
        if detail == "full" and model.get("status") != "registry_entry_unreadable":
            current = loader(model["model_id"])
            if model_summary(current) != model:
                raise ValueError("Model list changed; restart listing without cursor")
            item = inspect_page(current, "full")
        elif detail == "status":
            item = _status_view(model)
        else:
            item = model
        # full lists may include a first detail page; each model exposes its own cursor.
        response["models"].append(item)
        response["next_cursor"] = (
            encode_cursor({**identity, "offset": end + 1}) if end + 1 < len(models) else None
        )
        if serialized_size(response) > RESPONSE_BUDGET:
            response["models"].pop()
            if end == start:
                raise ValueError(
                    "Single model exceeds list budget; use detail=compact then creo_inspect_model"
                )
            break
        end += 1
    response["complete"] = end == len(models)
    response["next_cursor"] = (
        encode_cursor({**identity, "offset": end}) if end < len(models) else None
    )
    return response
