"""Surface, curvature, quality, sketch-origin and mirror result annotations (DEV-142)."""

from __future__ import annotations

from typing import Any

from creo_mechdog.results.annotations import (
    KEPT_SIDE_STATUS_DIAGNOSTICS,
    KEPT_SIDE_VALUE_KEYS,
    _bbox_value,
    _finite_scalar,
    _finite_vector,
    _source_for,
    project_arc_echo,
)
from creo_mechdog.results.limits import _finite_number
from creo_mechdog.seam_g1 import assess_seam
from creo_mechdog.seam_g2 import assess_merged
from creo_mechdog.seam_g2 import assess_receipt as assess_seam_g2


def normalize_region_measurement_status(block: Any, key: str) -> dict[str, Any]:
    """One measurement status of the kept-side evidence (§4.4.1 shape)."""
    label = key[:-7] if key.endswith("_status") else key
    entry: dict[str, Any] = {
        "available": False,
        "reason": None,
        "query_code": None,
        "scale_to_mm_known": False,
        "unit_name": None,
    }
    if not isinstance(block, dict):
        entry["reason"] = f"{label}_missing"
        return entry
    entry["available"] = block.get("available") is True
    reason = block.get("reason")
    entry["reason"] = reason if isinstance(reason, str) and reason else None
    code = block.get("query_code")
    entry["query_code"] = code if type(code) is int else None
    unit = block.get("unit_name")
    entry["unit_name"] = unit if isinstance(unit, str) and unit else None
    entry["scale_to_mm_known"] = block.get("scale_to_mm_known") is True
    for diagnostic in KEPT_SIDE_STATUS_DIAGNOSTICS:
        if diagnostic in block:
            entry[diagnostic] = block.get(diagnostic)
    if not entry["available"] and entry["reason"] is None:
        entry["reason"] = f"{label}_unavailable"
    return entry


def _kept_side_value(
    value: Any, shape: str, status: dict[str, Any]
) -> list[float] | dict[str, list[float]] | None:
    if not status["available"]:
        return None
    if shape == "point":
        if not status["scale_to_mm_known"]:
            return None
        return _finite_vector(value, 3)
    if shape == "bbox":
        if not status["scale_to_mm_known"]:
            return None
        return _bbox_value(value)
    # A direction is unitless, but a non-planar region has no single normal.
    if status.get("planar") is not True:
        return None
    return _finite_vector(value, 3)


def normalize_kept_side_basis(basis: Any) -> dict[str, Any] | None:
    """Normalize one surface_trim ``kept_side_basis`` block.

    Unknown keys (keep_side, tool_normal, ...) pass through unchanged; the
    measured values are only ever dropped, never invented or repaired.
    """
    if not isinstance(basis, dict):
        return None
    cleaned = dict(basis)
    for value_key, status_key, shape in KEPT_SIDE_VALUE_KEYS:
        if status_key not in cleaned and value_key not in cleaned:
            continue
        status = normalize_region_measurement_status(cleaned.get(status_key), status_key)
        cleaned[status_key] = status
        cleaned[value_key] = _kept_side_value(cleaned.get(value_key), shape, status)
    if "centroid_status" in cleaned:
        cleaned["centroid_status"] = normalize_region_measurement_status(
            cleaned.get("centroid_status"), "centroid_status"
        )
    target = _finite_vector(cleaned.get("target_centroid"), 3)
    kept = _finite_vector(cleaned.get("kept_centroid"), 3)
    if "centroid_delta_mm" in cleaned:
        cleaned["centroid_delta_mm"] = (
            _finite_vector(cleaned.get("centroid_delta_mm"), 3)
            if target is not None and kept is not None
            else None
        )
    if "signed_offset_status" in cleaned:
        status = normalize_region_measurement_status(
            cleaned.get("signed_offset_status"), "signed_offset_status"
        )
        measured = _finite_scalar(cleaned.get("signed_offset_mm"))
        if status["available"] and (measured is None or not status["scale_to_mm_known"]):
            status["available"] = False
            status["reason"] = status["reason"] or (
                "signed_offset_not_finite" if measured is None else "unit_scale_unknown"
            )
        cleaned["signed_offset_status"] = status
        cleaned["signed_offset_mm"] = measured if status["available"] else None
    elif cleaned.get("signed_offset_mm") is not None:
        # A number without a status is an unbacked claim.
        cleaned["signed_offset_mm"] = None
    return cleaned


def annotate_kept_side_basis(result: dict[str, Any]) -> dict[str, Any]:
    """Project the surface_trim kept-side evidence before it is persisted."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") != "surface_trim":
            continue
        if "kept_side_basis" not in operation:
            continue
        basis = normalize_kept_side_basis(operation.get("kept_side_basis"))
        if basis is not None:
            operation["kept_side_basis"] = basis
    return result


# FEAT-039/H04: the group-level boundary receipt of surface_group_measure (and
# of the surface_loft block that carries the same shape). The native executor
# measures the real boundary; this projection only enforces §4.4.1 — a value
# never outlives its own status, and an unknown unit scale keeps the mm value
# null. It never computes a gap, an overlap or a state.
SURFACE_GROUP_STATES = ("closed", "open", "micro_gap", "overlap")


#: FEAT-065 T1b: the bound of ``group.open_edge_records`` (native/surface_group.cpp
#: SURFACE_GROUP_OPEN_EDGE_RECORD_LIMIT). The projection re-applies it, so a
#: receipt never lists more records than the bound it advertises.
SURFACE_GROUP_OPEN_EDGE_RECORD_LIMIT = 32


_OPEN_EDGE_RECORD_KEYS = (
    "open_edge_records",
    "open_edge_records_total",
    "open_edge_records_truncated",
    "open_edge_records_status",
)


def _open_edge_point(value: Any) -> list[float] | None:
    if not isinstance(value, list) or len(value) != 3:
        return None
    coordinates = [_finite_scalar(item) for item in value]
    return None if any(item is None for item in coordinates) else coordinates


def _normalize_open_edge_record(record: dict[str, Any], mm_known: bool) -> dict[str, Any]:
    """Keep one open edge record's ids; mm values only with a known unit scale."""
    item = dict(record)
    for key in ("edge_id", "surface_id", "quilt_id"):
        value = item.get(key)
        item[key] = value if type(value) is int and value >= 0 else None
    length = _finite_scalar(item.get("length_mm"))
    item["length_mm"] = length if mm_known and length is not None and length > 0.0 else None
    ends = item.get("endpoints_mm")
    points = [_open_edge_point(end) for end in ends] if isinstance(ends, list) else []
    valid = len(points) == 2 and all(point is not None for point in points)
    item["endpoints_mm"] = points if mm_known and valid else None
    if "midpoint_mm" in item:
        mid = _open_edge_point(item.get("midpoint_mm"))
        item["midpoint_mm"] = mid if mm_known else None
    if "normal" in item:
        item["normal"] = _open_edge_point(item.get("normal"))
    if "inward_direction" in item:
        item["inward_direction"] = _open_edge_point(item.get("inward_direction"))
    return item


def _normalize_open_edge_records(cleaned: dict[str, Any], open_available: bool) -> None:
    """FEAT-065 T1b: the open boundary edge list never outlives its status.

    The list shares the boundary visit of ``open_edges``: an unavailable visit
    nulls the list, its total and its truncation marker. An unknown unit scale
    keeps the ids and nulls every mm value. More records than the bound are cut
    and marked truncated; the native total is kept when it is consistent.
    """
    status = cleaned.get("open_edge_records_status")
    records = cleaned.get("open_edge_records")
    if not (
        open_available
        and isinstance(status, dict)
        and status.get("available") is True
        and isinstance(records, list)
    ):
        cleaned["open_edge_records"] = None
        cleaned["open_edge_records_total"] = None
        cleaned["open_edge_records_truncated"] = None
        return
    mm_known = status.get("scale_to_mm_known") is True
    kept = [
        _normalize_open_edge_record(record, mm_known)
        for record in records[:SURFACE_GROUP_OPEN_EDGE_RECORD_LIMIT]
        if isinstance(record, dict)
    ]
    total = cleaned.get("open_edge_records_total")
    if type(total) is not int or total < len(records):
        total = None
    cleaned["open_edge_records"] = kept
    cleaned["open_edge_records_total"] = total
    cleaned["open_edge_records_truncated"] = (
        cleaned.get("open_edge_records_truncated") is True
        or len(kept) < len(records)
        or (total is not None and total > len(kept))
    )


def normalize_surface_group(group: Any) -> dict[str, Any] | None:
    """Normalize one native ``group`` block; unknown keys pass through."""
    if not isinstance(group, dict):
        return None
    cleaned = dict(group)
    open_status = cleaned.get("open_edges_status")
    open_available = isinstance(open_status, dict) and open_status.get("available") is True
    open_edges = cleaned.get("open_edges")
    cleaned["open_edges"] = (
        open_edges if open_available and type(open_edges) is int and open_edges >= 0 else None
    )
    if any(key in cleaned for key in _OPEN_EDGE_RECORD_KEYS):
        _normalize_open_edge_records(cleaned, open_available)

    gap_status = cleaned.get("gap_max_status")
    gap_available = isinstance(gap_status, dict) and gap_status.get("available") is True
    gap = _finite_scalar(cleaned.get("gap_max_mm"))
    cleaned["gap_max_mm"] = gap if gap_available and gap is not None else None

    overlap_status = cleaned.get("overlap_status")
    overlap_available = isinstance(overlap_status, dict) and overlap_status.get("available") is True
    area = _finite_scalar(cleaned.get("overlap_area_mm2"))
    cleaned["overlap_area_mm2"] = area if overlap_available and area is not None else None
    if isinstance(overlap_status, dict) and not overlap_available:
        # `detected` is a conclusion drawn from the measurement, so an
        # unavailable measurement cannot keep a conclusion.
        overlap_status = dict(overlap_status)
        overlap_status["detected"] = None
        cleaned["overlap_status"] = overlap_status

    state = cleaned.get("state")
    if state not in SURFACE_GROUP_STATES:
        cleaned["state"] = None
        if cleaned.get("state_reason") is None:
            cleaned["state_reason"] = "surface_group_state_unknown"
    boundary_closed = cleaned.get("boundary_closed")
    cleaned["boundary_closed"] = boundary_closed if isinstance(boundary_closed, bool) else None
    return cleaned


def annotate_surface_group(result: dict[str, Any]) -> dict[str, Any]:
    """Project the group boundary receipt before it is persisted."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict):
            continue
        if operation.get("op") == "surface_group_measure":
            if "group" in operation:
                group = normalize_surface_group(operation.get("group"))
                if group is not None:
                    operation["group"] = group
        elif operation.get("op") in ("surface_loft", "surface_boundary_fill"):
            block = operation.get("surface_group")
            if isinstance(block, dict) and "group" in block:
                group = normalize_surface_group(block.get("group"))
                if group is not None:
                    block["group"] = group
    return result


CURVATURE_VALUE_KEYS = (
    "max_abs_curvature_per_mm",
    "min_curvature_radius_mm",
    "max_curvature_per_mm",
    "min_curvature_per_mm",
    "max_radius_mm",
    "min_radius_mm",
)


def _status_is_available(status: Any) -> bool:
    return isinstance(status, dict) and status.get("available") is True


def _null_curvature_values(record: dict[str, Any]) -> dict[str, Any]:
    for key in CURVATURE_VALUE_KEYS:
        if key in record:
            record[key] = None
    return record


def normalize_surface_curvature_face(face: Any) -> Any:
    """Enforce §4.4.1 on one member face block; unknown keys pass through."""
    if not isinstance(face, dict):
        return face
    cleaned = dict(face)
    for key, status_key in (
        ("max_abs_curvature_per_mm", "max_abs_curvature_status"),
        ("min_curvature_radius_mm", "min_curvature_radius_status"),
    ):
        if key not in cleaned:
            continue
        available = _status_is_available(cleaned.get(status_key))
        value = cleaned.get(key)
        cleaned[key] = (
            value
            if available and isinstance(value, (int, float)) and not isinstance(value, bool)
            else None
        )
    points = cleaned.get("points")
    if isinstance(points, list):
        projected = []
        for point in points:
            if not isinstance(point, dict):
                projected.append(point)
                continue
            point_cleaned = dict(point)
            if not _status_is_available(point_cleaned.get("status")):
                _null_curvature_values(point_cleaned)
            projected.append(point_cleaned)
        cleaned["points"] = projected
    return cleaned


def normalize_surface_curvature(receipt: Any) -> dict[str, Any] | None:
    """Normalize the native curvature/G1 receipt; no value is recomputed."""
    if not isinstance(receipt, dict):
        return None
    cleaned = dict(receipt)
    faces = cleaned.get("faces")
    if isinstance(faces, list):
        cleaned["faces"] = [normalize_surface_curvature_face(face) for face in faces]
    summary = cleaned.get("summary")
    if isinstance(summary, dict):
        summary = dict(summary)
        summary["max_abs_curvature_per_mm"] = (
            summary.get("max_abs_curvature_per_mm")
            if _status_is_available(summary.get("max_abs_curvature_status"))
            and isinstance(summary.get("max_abs_curvature_per_mm"), (int, float))
            and not isinstance(summary.get("max_abs_curvature_per_mm"), bool)
            else None
        )
        summary["min_curvature_radius_mm"] = (
            summary.get("min_curvature_radius_mm")
            if _status_is_available(summary.get("min_curvature_radius_status"))
            and isinstance(summary.get("min_curvature_radius_mm"), (int, float))
            and not isinstance(summary.get("min_curvature_radius_mm"), bool)
            else None
        )
        cleaned["summary"] = summary
    angle = cleaned.get("g1_max_angle_deg")
    threshold = cleaned.get("g1_threshold_deg")
    if not _status_is_available(cleaned.get("g1_status")):
        cleaned["g1_max_angle_deg"] = None
        cleaned["within_g1"] = None
    else:
        cleaned["g1_max_angle_deg"] = (
            angle if isinstance(angle, (int, float)) and not isinstance(angle, bool) else None
        )
        # The threshold only labels the measured angle; the angle itself is
        # never replaced by the marker.
        if (
            cleaned["g1_max_angle_deg"] is not None
            and isinstance(threshold, (int, float))
            and not isinstance(threshold, bool)
        ):
            cleaned["within_g1"] = cleaned["g1_max_angle_deg"] <= threshold
        else:
            cleaned["within_g1"] = None
    points = cleaned.get("g1_points")
    if isinstance(points, list):
        projected = []
        for point in points:
            if not isinstance(point, dict):
                projected.append(point)
                continue
            point_cleaned = dict(point)
            angle = point_cleaned.get("angle_deg")
            point_cleaned["angle_deg"] = (
                angle if isinstance(angle, (int, float)) and not isinstance(angle, bool) else None
            )
            projected.append(point_cleaned)
        cleaned["g1_points"] = projected
    return cleaned


def annotate_surface_curvature(result: dict[str, Any]) -> dict[str, Any]:
    """Project the curvature/G1 receipt before it is persisted."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if isinstance(operation, dict) and operation.get("op") == "surface_curvature":
            cleaned = normalize_surface_curvature(operation)
            if cleaned is not None:
                operation.clear()
                operation.update(cleaned)
    return result


def annotate_arc_geometry(result: dict[str, Any], inputs: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach the measured arc echo to sketch creation and update records."""
    operations = result.get("operations")
    if not isinstance(operations, list) or not isinstance(inputs, list):
        return result
    for position, operation in enumerate(operations):
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "update_sketch_geometry",
        ):
            continue
        source = _source_for(operation, inputs, position)
        if isinstance(source, dict):
            if isinstance(source.get("bspline_fit"), list) and source["bspline_fit"]:
                operation["bspline_fit"] = source["bspline_fit"]
            if isinstance(source.get("bspline_fairness"), list) and source["bspline_fairness"]:
                operation["bspline_fairness"] = source["bspline_fairness"]
        entities = source.get("entities") if isinstance(source, dict) else None
        if not isinstance(entities, list) or not entities:
            continue
        operation["arc_geometry"] = project_arc_echo(entities, operation.get("arc_geometry"))
    return result


# BUG-095: frozen contract of the executor's sketch-origin rejection evidence.
# Fields are computed by the executor from the actual support plane; this
# projection only validates their shape and never recomputes or backfills them
# from the request.
_SKETCH_ORIGIN_DIAGNOSTIC_FIELDS = (
    "status",
    "distance_to_plane_mm",
    "signed_distance_to_plane_mm",
    "origin_tolerance_mm",
    "support_plane",
    "requested_origin",
    "suggested_origin",
)


def _unknown_sketch_origin_diagnostics() -> dict[str, Any]:
    entry: dict[str, Any] = {key: None for key in _SKETCH_ORIGIN_DIAGNOSTIC_FIELDS}
    entry["status"] = "unknown"
    return entry


def normalize_sketch_origin_diagnostics(block: Any) -> dict[str, Any]:
    """Validate the executor's sketch-origin rejection evidence (BUG-095).

    Values are only ever the executor's own measurements against the actual
    support plane; the request's origin is never echoed here as evidence. A
    record whose numbers cannot be trusted degrades to explicit unknown (null
    fields plus the raw status) instead of keeping values of unclear
    provenance. A missing block stays missing (legacy jobs) and is never
    fabricated.
    """
    if not isinstance(block, dict):
        return _unknown_sketch_origin_diagnostics()
    status = block.get("status")
    entry: dict[str, Any] = {
        "status": status if isinstance(status, str) and status else "unknown",
        "distance_to_plane_mm": _finite_number(block.get("distance_to_plane_mm")),
        "signed_distance_to_plane_mm": _finite_number(block.get("signed_distance_to_plane_mm")),
        "origin_tolerance_mm": _finite_number(block.get("origin_tolerance_mm")),
        "support_plane": None,
        "requested_origin": _finite_vector(block.get("requested_origin"), 3),
        "suggested_origin": _finite_vector(block.get("suggested_origin"), 3),
    }
    plane = block.get("support_plane")
    if isinstance(plane, dict):
        normal = _finite_vector(plane.get("normal"), 3)
        constant = _finite_number(plane.get("constant_mm"))
        # The executor normalizes the support normal; a non-unit normal means
        # the block cannot be trusted as reported.
        if (
            normal is not None
            and constant is not None
            and abs(sum(item * item for item in normal) - 1) <= 1e-6
        ):
            entry["support_plane"] = {"normal": normal, "constant_mm": constant}
    distance = entry["distance_to_plane_mm"]
    signed = entry["signed_distance_to_plane_mm"]
    if distance is not None and signed is not None and abs(abs(signed) - distance) > 1e-12:
        entry["distance_to_plane_mm"] = None
        entry["signed_distance_to_plane_mm"] = None
    return entry


def annotate_sketch_origin_diagnostics(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the sketch_origin_diagnostics block on failed sketch records.

    The request's plane/origin are never read here: an unreported or
    uninterpretable block stays absent or degrades to unknown rather than
    being backfilled from the request.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "airfoil_sketch",
        ):
            continue
        if "sketch_origin_diagnostics" not in operation:
            continue
        operation["sketch_origin_diagnostics"] = normalize_sketch_origin_diagnostics(
            operation.get("sketch_origin_diagnostics")
        )
    return result


def annotate_sketch_shifted(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the top-level post-solve shift block on sketch records (BUG-108).

    A record without the block stays without it (legacy jobs are never
    fabricated), and a malformed block degrades to an explicit unmeasured state.
    """
    from creo_mechdog.geometry_deviation import normalize_sketch_shifted

    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "update_sketch_geometry",
        ):
            continue
        if "sketch_shifted" not in operation:
            continue
        operation["sketch_shifted"] = normalize_sketch_shifted(operation.get("sketch_shifted"))
    return result


def annotate_geometry_deviation(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the post-solve fidelity block on sketch create/edit records.

    The executor owns the measurement; this projection only validates the
    reported shape. A missing block stays missing (legacy jobs are never
    fabricated), and a malformed or contradictory record degrades to an
    explicit unavailable state with a reason instead of zeros.
    """
    from creo_mechdog.geometry_deviation import normalize_geometry_deviation

    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "update_sketch_geometry",
        ):
            continue
        if "geometry_deviation" not in operation:
            continue
        operation["geometry_deviation"] = normalize_geometry_deviation(
            operation.get("geometry_deviation")
        )
    return result


SURFACE_CURVATURE_SAMPLE_NOTE = (
    "Per-sample rows are omitted by default because a 12x12 grid exceeds the MCP "
    "result budget; call again with include_samples=true to receive every point."
)


def surface_curvature_readout(receipt: dict[str, Any], include_samples: bool = False) -> dict:
    """Publish the curvature summary; per-sample rows only on explicit request.

    The native receipt is never rewritten: every value keeps its own status and
    the aggregate ``summary``/G1 blocks stay. This projection drops
    ``faces[].points`` and reports how many rows were omitted, so the default
    read-only call stays inside the MCP response budget (2026-11-08 Creo 10
    feedback: 144 samples produced 99,512 characters).
    """
    result = dict(receipt)
    faces = receipt.get("faces")
    omitted = 0
    if isinstance(faces, list):
        projected = []
        for face in faces:
            if not isinstance(face, dict):
                projected.append(face)
                continue
            points = face.get("points")
            count = len(points) if isinstance(points, list) else 0
            trimmed = {key: value for key, value in face.items() if key != "points"}
            if include_samples:
                trimmed["points"] = points
            else:
                omitted += count
                trimmed["points_omitted"] = count
            projected.append(trimmed)
        result["faces"] = projected
    result["samples_included"] = include_samples
    result["omitted_sample_count"] = 0 if include_samples else omitted
    if not include_samples:
        result["samples_note"] = SURFACE_CURVATURE_SAMPLE_NOTE
    return result


def surface_group_failure_payload(
    job_id: str,
    model_id: str,
    status: Any,
    revision: Any,
    message: str,
) -> dict[str, Any]:
    """Structured failure receipt for a read-only surface-group measurement.

    2026-11-08 Creo 10 feedback: a group whose boundary cannot be visited used
    to surface as a bare tool error, so the caller lost the job identity and
    could not distinguish it from an admission refusal. The payload keeps the
    job id, the terminal status and the native reason, and names the re-read
    workaround instead of guessing a group state.
    """
    text = str(message)
    reason = (
        "contour_edge_visit_failed" if "contour_edge_visit_failed" in text else "measurement_failed"
    )
    return {
        "job_id": job_id,
        "model_id": model_id,
        "revision": revision,
        "readonly": True,
        "status": status if isinstance(status, str) else "unknown",
        "group": {"state": None, "state_reason": reason},
        "error": text,
        "hint": (
            "No group receipt was published. Re-read the quilt members with "
            "creo_inspect_model(section='quilts') and retry with the quilt that "
            "owns the measured boundary; this failure writes nothing and keeps no lock."
        ),
    }


SURFACE_QUALITY_SAMPLE_NOTE = (
    "Per-sample rows are omitted by default to stay within the MCP result budget; "
    "call again with include_samples=true to receive every point."
)


def normalize_surface_quality(receipt: Any) -> dict[str, Any] | None:
    """Enforce §4.4.1 on one surface_quality_inspect receipt (FEAT-099)."""
    if not isinstance(receipt, dict):
        return None
    cleaned = dict(receipt)
    seam = cleaned.get("seam")
    if isinstance(seam, dict):
        s = dict(seam)
        status = s.get("status")
        mm_known = isinstance(status, dict) and status.get("scale_to_mm_known") is True
        gap_ok = _status_is_available(status) and status.get("gap_available") is True and mm_known
        ang_ok = _status_is_available(status) and status.get("angle_available") is True and mm_known
        gap_val = _finite_scalar(s.get("max_gap_mm"))
        s["max_gap_mm"] = gap_val if gap_ok and gap_val is not None else None
        if not gap_ok:
            s["worst_gap_mm"] = None
        ang_val = _finite_scalar(s.get("max_normal_angle_deg"))
        s["max_normal_angle_deg"] = ang_val if ang_ok and ang_val is not None else None
        if not ang_ok:
            s["worst_angle"] = None
        if s.get("seam_mode") in ("shared_edge", "seam_plane"):
            assess_merged(s)
        else:
            s["sampled_g1"] = assess_seam(s)
            if isinstance(s.get("samples"), list):
                s["sampled_g2"] = assess_seam_g2(s, s.get("curvature_tolerance_per_mm", 0.005))
        cleaned["seam"] = s
    smoothness = cleaned.get("smoothness")
    if isinstance(smoothness, dict):
        sm = dict(smoothness)
        sm_status = sm.get("status")
        sm_ok = _status_is_available(sm_status) and sm_status.get("scale_to_mm_known") is True
        if not sm_ok:
            sm["all_smooth"] = None
        faces = sm.get("faces")
        if isinstance(faces, list):
            projected = []
            for face in faces:
                if not isinstance(face, dict):
                    projected.append(face)
                    continue
                fc = dict(face)
                f_ok = _status_is_available(fc.get("status")) and sm_ok
                for key in (
                    "max_abs_curvature_per_mm",
                    "max_jump_per_mm",
                    "median_jump_per_mm",
                    "threshold_used_per_mm",
                    "local_min_concave_radius_mm",
                ):
                    val = _finite_scalar(fc.get(key))
                    fc[key] = val if f_ok and val is not None else None
                if not f_ok:
                    fc["smooth"] = None
                    fc["curvature"] = None
                    fc["local_min_concave_radius_point_mm"] = None
                    fc["local_thicken_risk_level"] = None
                    fc["local_thicken_risk_complete"] = False
                    fc["draft"] = None
                    fc["flagged_pairs"] = None
                    fc["flagged_samples"] = None
                    fc["hotspots"] = []
                projected.append(fc)
            sm["faces"] = projected
        cleaned["smoothness"] = sm
    return cleaned


def annotate_surface_quality(result: dict[str, Any]) -> dict[str, Any]:
    """Project surface_quality_inspect receipts before persistence."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if isinstance(operation, dict) and operation.get("op") == "surface_quality_inspect":
            cleaned = normalize_surface_quality(operation)
            if cleaned is not None:
                operation.clear()
                operation.update(cleaned)
    return result


def surface_quality_readout(receipt: dict[str, Any], include_samples: bool = False) -> dict:
    """Publish seam/smoothness summary; per-sample rows only on explicit request."""
    result = normalize_surface_quality(receipt) or dict(receipt)
    omitted = 0
    seam = result.get("seam")
    if isinstance(seam, dict):
        s = dict(seam)
        samples = s.pop("samples", None)
        if include_samples and samples is not None:
            s["samples"] = samples
        elif isinstance(samples, list):
            omitted += len(samples)
            s["samples_omitted"] = len(samples)
        result["seam"] = s
    smoothness = result.get("smoothness")
    if isinstance(smoothness, dict):
        sm = dict(smoothness)
        faces = sm.get("faces")
        if isinstance(faces, list):
            projected = []
            for face in faces:
                if not isinstance(face, dict):
                    projected.append(face)
                    continue
                fc = dict(face)
                samples = fc.pop("samples", None)
                if include_samples and samples is not None:
                    fc["samples"] = samples
                elif isinstance(samples, list):
                    omitted += len(samples)
                    fc["samples_omitted"] = len(samples)
                projected.append(fc)
            sm["faces"] = projected
        result["smoothness"] = sm
    result["samples_included"] = include_samples
    result["omitted_sample_count"] = 0 if include_samples else omitted
    if not include_samples:
        result["samples_note"] = SURFACE_QUALITY_SAMPLE_NOTE
    return result


def annotate_mirror_expansion(
    result: dict[str, Any], mirror_adaptation: list[dict[str, Any]] | None
) -> None:
    """FEAT-170 / FEAT-200: mark expanded mirror ops and aggregate expansion_map."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return
    by_label: dict[str, dict[str, Any]] = {}
    mirror_entries: list[dict[str, Any]] = []
    if isinstance(mirror_adaptation, list) and mirror_adaptation:
        for entry in mirror_adaptation:
            if not isinstance(entry, dict) or not entry.get("mirror_expanded"):
                continue
            mirror_label = entry.get("mirror_label")
            mirror_plane = entry.get("mirror_plane")
            expanded_feats: list[dict[str, Any]] = []
            mir_sk = entry.get("mirrored_sketch")
            if isinstance(mir_sk, str) and mir_sk:
                by_label[mir_sk] = {
                    "mirror_source_label": entry.get("source_sketch")
                    or entry.get("source_feature"),
                    "mirror_label": mirror_label,
                    "mirror_plane": mirror_plane,
                }
                expanded_feats.append({"role": "sketch", "label": mir_sk})
            for target_key in (
                "mirrored_trajectory",
                "mirrored_extrude",
                "mirrored_revolve",
                "mirrored_sweep",
                "mirrored_leader",
                "mirrored_pattern",
                "mirrored_feature",
            ):
                mir_feat = entry.get(target_key)
                if isinstance(mir_feat, str) and mir_feat:
                    by_label[mir_feat] = {
                        "mirror_source_label": entry.get("source_feature"),
                        "mirror_label": mirror_label,
                        "mirror_plane": mirror_plane,
                    }
                    expanded_feats.append(
                        {"role": target_key.removeprefix("mirrored_"), "label": mir_feat}
                    )
            if expanded_feats:
                mirror_entries.append(
                    {
                        "kind": "mirror_expansion",
                        "mirror_label": mirror_label,
                        "source_feature": entry.get("source_feature"),
                        "source_op": entry.get("source_op"),
                        "expanded_features": expanded_feats,
                    }
                )

    expanded_count = 0
    op_fid_by_label: dict[str, int] = {}
    for op in operations:
        if not isinstance(op, dict):
            continue
        label = op.get("label")
        fid = op.get("feature_id")
        if isinstance(label, str) and isinstance(fid, int):
            op_fid_by_label[label] = fid

    for entry in mirror_entries:
        for item in entry.get("expanded_features") or []:
            lbl = item.get("label")
            if isinstance(lbl, str) and lbl in op_fid_by_label:
                item["feature_id"] = op_fid_by_label[lbl]

    cross_plan_entries: list[dict[str, Any]] = []
    for op in operations:
        if not isinstance(op, dict):
            continue
        label = op.get("label")
        info = by_label.get(label) if isinstance(label, str) else None
        if info is not None:
            op["mirror_expanded"] = True
            op["feature_level_mirror"] = False
            if isinstance(info.get("mirror_source_label"), str):
                op["mirror_source_label"] = info["mirror_source_label"]
            if isinstance(info.get("mirror_label"), str):
                op["mirror_label"] = info["mirror_label"]
            expanded_count += 1
        elif op.get("op") == "mirror" and op.get("mirror_expanded"):
            op["feature_level_mirror"] = False
            expanded_count += 1
            op_map = op.get("expansion_map")
            if isinstance(op_map, list) and op_map:
                cross_plan_entries.extend(item for item in op_map if isinstance(item, dict))

    all_entries = [*mirror_entries, *cross_plan_entries]
    if all_entries:
        existing_map = result.get("expansion_map")
        if isinstance(existing_map, list):
            result["expansion_map"] = [*existing_map, *all_entries]
        else:
            result["expansion_map"] = all_entries

    if expanded_count > 0:
        result["mirror_expanded_count"] = expanded_count
        result["feature_level_mirror"] = False
        result["mirror_expansion_note"] = (
            f"{expanded_count} operation(s) were expanded from mirror op(s) into explicit "
            "equivalent features (see expansion_map for source -> expanded feature mapping); "
            "no native Creo Mirror feature exists in the model tree (feature_level_mirror=false)."
        )


def annotate_plane_reuse_warnings(result: dict[str, Any]) -> None:
    """BUG-294: bubble per-op analytic plane reuse warnings into top-level warnings."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return
    promoted: list[dict[str, Any]] = []
    for op in operations:
        if not isinstance(op, dict):
            continue
        warn = op.get("plane_reuse_warning")
        if isinstance(warn, dict):
            entry = dict(warn)
            if "op_index" not in entry and isinstance(op.get("index"), int):
                entry["op_index"] = op["index"]
            if "label" not in entry and isinstance(op.get("label"), str):
                entry["label"] = op["label"]
            promoted.append(entry)
    if not promoted:
        return
    existing = result.get("warnings")
    if isinstance(existing, list):
        existing.extend(promoted)
    else:
        result["warnings"] = promoted


def annotate_name_conflict_registry(
    result: dict[str, Any],
    *,
    registry_matches: list[dict[str, Any]],
) -> None:
    """FEAT-170: enrich native name_conflict / replaced_existing with registry provenance."""
    for key in ("name_conflict", "replaced_existing"):
        block = result.get(key)
        if not isinstance(block, dict):
            continue
        block["registry_record_exists"] = bool(registry_matches)
        if registry_matches:
            block["registry_matches"] = registry_matches[:5]
