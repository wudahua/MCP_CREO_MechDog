"""B2/F11: project the native zero-material-cut geometry receipt.

The executor measures the sketch frame, the created feature's effective depth
and the volume before/after regeneration. This module only validates that
receipt: it never reads the request, never backfills a missing measurement and
marks a self-contradictory interval as unavailable instead of publishing it as
recomputable geometry.

The executor writes one fixed ``status`` for the zero-material branch, so the
signed volume delta is classified here as ``volume_change``: a cut that increased
the volume is named ``material_increased`` instead of being read as a harmless
no-op. ``status`` keeps the executor's own wording and is never rewritten.
"""

from __future__ import annotations

import math
from typing import Any

NO_MATERIAL_REMOVED = "no_material_removed"
#: FEAT-051: what the signed volume delta says about the cut. The executor reports
#: ``no_material_removed`` for every rejected cut, so the sign of ``removed`` is
#: named here instead of being left for the caller to interpret.
MATERIAL_INCREASED = "material_increased"
MATERIAL_REMOVED = "material_removed"
NO_MATERIAL_CHANGE = "no_material_removed"
UNMEASURABLE = "unmeasurable"
VOLUME_CHANGE_KINDS = (MATERIAL_INCREASED, MATERIAL_REMOVED, NO_MATERIAL_CHANGE, UNMEASURABLE)
OPERATIONS = ("extrude", "revolve")
DIRECTIONS = ("positive", "negative", "symmetric")
DEPTH_TYPES = ("blind", "symmetric", "through_all", "to_next")
FRAME_SOURCES = ("sketch_alias", "unavailable")
INTERVAL_SOURCES = ("feature_tree_and_sketch_alias", "unavailable")
TOLERANCE_MM = 1e-6

_FRAME_FIELDS = (
    "origin_mm",
    "normal",
    "u_axis",
    "v_axis",
    "surface_id",
    "section_normal_sign",
)
_INTERVAL_FIELDS = (
    "axis",
    "origin_mm",
    "start_offset_mm",
    "end_offset_mm",
    "start_point_mm",
    "end_point_mm",
    "effective_depth_type",
    "effective_depth_mm",
    "direction_sign",
)
_VOLUME_FIELDS = ("before", "after", "removed", "zero_material_threshold")


def _scalar(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _vector(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    parts = [_scalar(item) for item in value]
    return parts if all(part is not None for part in parts) else None


def _sign(value: Any) -> int | None:
    return value if type(value) is int and value in (1, -1) else None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    return value if isinstance(value, str) and value in allowed else None


def _close(left: float, right: float) -> bool:
    return abs(left - right) <= TOLERANCE_MM


def _vectors_close(left: list[float] | None, right: list[float] | None) -> bool:
    if left is None or right is None:
        return False
    return all(_close(a, b) for a, b in zip(left, right))


def _length(vector: list[float] | None) -> float | None:
    return math.sqrt(sum(part * part for part in vector)) if vector else None


def _translate(origin: list[float], axis: list[float], offset: float) -> list[float]:
    return [origin[i] + axis[i] * offset for i in range(3)]


def _empty_frame(reason: str | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {"available": False, "source": None, "reason": reason}
    entry.update({key: None for key in _FRAME_FIELDS})
    return entry


def _empty_interval(reason: str | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {"available": False, "source": None, "reason": reason}
    entry.update({key: None for key in _INTERVAL_FIELDS})
    return entry


def _empty_volume() -> dict[str, Any]:
    return {key: None for key in _VOLUME_FIELDS}


def _normalize_frame(block: Any) -> dict[str, Any]:
    if not isinstance(block, dict):
        return _empty_frame("sketch_frame_missing")
    frame = _empty_frame(_text(block.get("reason")))
    frame["source"] = _choice(block.get("source"), FRAME_SOURCES)
    for key in ("origin_mm", "normal", "u_axis", "v_axis"):
        frame[key] = _vector(block.get(key))
    surface_id = block.get("surface_id")
    frame["surface_id"] = surface_id if type(surface_id) is int else None
    frame["section_normal_sign"] = _sign(block.get("section_normal_sign"))
    if block.get("available") is not True:
        frame["reason"] = frame["reason"] or "sketch_frame_unavailable"
        return frame
    normal_length = _length(frame["normal"])
    if frame["origin_mm"] is None or normal_length is None or not _close(normal_length, 1.0):
        frame["reason"] = "sketch_frame_inconsistent"
        return frame
    frame["available"] = True
    frame["reason"] = None
    return frame


def _interval_is_recomputable(
    interval: dict[str, Any], frame: dict[str, Any], direction_sign: int | None
) -> bool:
    depth = interval["effective_depth_mm"]
    start = interval["start_offset_mm"]
    end = interval["end_offset_mm"]
    axis = interval["axis"]
    if depth is None or depth <= 0 or start is None or end is None or axis is None:
        return False
    if not _close(end - start, depth) or not all(
        math.isfinite(part) for part in interval["origin_mm"] or []
    ):
        return False
    axis_length = _length(axis)
    if axis_length is None or not _close(axis_length, 1.0):
        return False
    sign = interval["direction_sign"]
    if sign is None or (direction_sign is not None and sign != direction_sign):
        return False
    if not frame["available"] or not _vectors_close(
        axis, [part * sign for part in frame["normal"]]
    ):
        return False
    origin = interval["origin_mm"]
    if origin is None or not _vectors_close(origin, frame["origin_mm"]):
        return False
    return _vectors_close(
        interval["start_point_mm"], _translate(origin, axis, start)
    ) and _vectors_close(interval["end_point_mm"], _translate(origin, axis, end))


def _normalize_interval(
    block: Any, frame: dict[str, Any], direction_sign: int | None
) -> dict[str, Any]:
    if not isinstance(block, dict):
        return _empty_interval("depth_interval_missing")
    interval = _empty_interval(_text(block.get("reason")))
    interval["source"] = _choice(block.get("source"), INTERVAL_SOURCES)
    for key in ("axis", "origin_mm", "start_point_mm", "end_point_mm"):
        interval[key] = _vector(block.get(key))
    for key in ("start_offset_mm", "end_offset_mm", "effective_depth_mm"):
        interval[key] = _scalar(block.get(key))
    interval["effective_depth_type"] = _choice(block.get("effective_depth_type"), DEPTH_TYPES)
    interval["direction_sign"] = _sign(block.get("direction_sign"))
    if block.get("available") is not True:
        interval["reason"] = interval["reason"] or "depth_interval_unavailable"
        return interval
    if not _interval_is_recomputable(interval, frame, direction_sign):
        interval["reason"] = "depth_interval_inconsistent"
        return interval
    interval["available"] = True
    interval["reason"] = None
    return interval


def _empty_volume_change(reason: str | None) -> dict[str, Any]:
    return {
        "kind": UNMEASURABLE,
        "signed_delta_mm3": None,
        "magnitude_mm3": None,
        "within_zero_material_threshold": None,
        "reason": reason,
    }


def _normalize_volume(block: Any) -> dict[str, Any]:
    volume = _empty_volume()
    if isinstance(block, dict):
        for key in _VOLUME_FIELDS:
            volume[key] = _scalar(block.get(key))
    return volume


def _classify_volume_change(volume: dict[str, Any]) -> dict[str, Any]:
    """Name the measured signed delta; never turn it into a success.

    ``removed`` is the executor's own ``before - after`` reading and stays the
    signed value here. Only the classification is added, so a cut that added
    material is reported as ``material_increased`` with its magnitude instead of
    reading like a cut that simply missed the part.
    """
    removed = volume["removed"]
    threshold = volume["zero_material_threshold"]
    if removed is None:
        return _empty_volume_change("volume_reading_unavailable")
    within: bool | None = None
    if threshold is not None and threshold >= 0:
        within = abs(removed) <= threshold
    change = _empty_volume_change(None)
    change["signed_delta_mm3"] = removed
    change["within_zero_material_threshold"] = within
    if removed < 0:
        change["kind"] = MATERIAL_INCREASED
        change["magnitude_mm3"] = -removed
        return change
    limit = threshold if within is not None else TOLERANCE_MM
    if removed <= limit:
        change["kind"] = NO_MATERIAL_CHANGE
        change["magnitude_mm3"] = 0.0
        return change
    change["kind"] = MATERIAL_REMOVED
    change["magnitude_mm3"] = removed
    return change


def _diagnosis(change: dict[str, Any], volume: dict[str, Any]) -> str | None:
    if change["kind"] != MATERIAL_INCREASED:
        return None
    magnitude = change["magnitude_mm3"]
    before = volume["before"]
    after = volume["after"]
    readings = ""
    if before is not None and after is not None:
        readings = f" (volume before {before:.6f} mm3, after {after:.6f} mm3)"
    return (
        f"the cut increased the model volume by {magnitude:.6f} mm3{readings}: the "
        "feature failed and the material change is unexplained, so re-check the sketch "
        "placement, the direction sign and the depth reading before retrying"
    )


def _suggestions(entry: dict[str, Any]) -> list[str]:
    """Actionable next steps for a zero-material cut, from recorded evidence only.

    BUG-240: the receipt already carried the frame and the depth interval, but a
    caller still had to derive the material side by hand. Every sentence here is
    built from a recorded field; a field the executor did not report is named as
    missing instead of being guessed.
    """
    suggestions: list[str] = []
    native_section = entry.get("native_section")
    if isinstance(native_section, dict) and (native_section.get("b_spline_entities") or 0) > 0:
        suggestions.append(
            "the sketch contains B-spline curve(s), which Creo can report as zero-material "
            "removal on closed cuts; retry with b_spline_cut_approximation_segments (e.g. 48) "
            "or sample the curve into a closed polyline"
        )
    if entry.get("feature_regeneration_failed") is True:
        status_code = entry.get("created_feature_status")
        status_note = f" (ProFeatStatus={status_code})" if type(status_code) is int else ""
        suggestions.append(
            f"the cut feature did not regenerate cleanly{status_note}, so it removed 0 mm3 even if "
            "material lies inside the swept interval; check for tangent/coplanar end caps, zero-"
            "thickness slivers, or adjust the depth/sketch plane offset slightly so the cut "
            "cleanly enters and exits the solid"
        )
    direction = entry["direction"]
    opposite = {"positive": "negative", "negative": "positive"}.get(direction)
    if opposite is not None:
        suggestions.append(
            f'retry with direction="{opposite}": the cut travelled in the {direction} sense '
            "along the sketch normal and removed no material"
        )
    elif direction == "symmetric":
        suggestions.append(
            'direction="symmetric" already sweeps both sides of the sketch plane; if no material '
            "was removed, increase depth, reposition the sketch plane, or probe points to verify "
            "solid material exists in the sketched band"
        )
    else:
        suggestions.append(
            "the recorded direction is not positive, negative or symmetric; set direction "
            'explicitly ("positive", "negative", or "symmetric") so the cut reaches the material'
        )
    interval = entry["depth_interval_mm"]
    start = _scalar(interval.get("start_offset_mm"))
    end = _scalar(interval.get("end_offset_mm"))
    if start is not None and end is not None:
        if direction == "symmetric":
            suggestions.append(
                f"the symmetric cut covered [{start:.6f}, {end:.6f}] mm along the sketch normal; "
                "confirm material lies inside that interval, or increase depth / move the sketch plane"
            )
        else:
            suggestions.append(
                f"the cut covered [{start:.6f}, {end:.6f}] mm along the sketch normal; the material "
                "has to lie inside that interval, so extend the depth, move the start offset or use "
                'direction="symmetric"'
            )
    frame = entry["sketch_frame"]
    if frame.get("available") is True and frame.get("normal") is not None:
        normal = ", ".join(f"{component:.6f}" for component in frame["normal"])
        suggestions.append(
            f"the sketch normal is [{normal}]; place the sketch on the face the material is on, "
            "or reverse the cut so that it travels into the material"
        )
    else:
        suggestions.append(
            "the sketch frame was not recorded, so the material side cannot be derived from this "
            "receipt; re-read the sketch plane and normal before retrying"
        )
    suggestions.append(
        "a zero-material result can also mean an earlier cut already removed the reported "
        "interval, or no target solid exists in the sketched region (e.g. an earlier feature "
        "was omitted or did not build); inspect the solid before resubmitting"
    )
    return suggestions


def _summary(entry: dict[str, Any]) -> str | None:
    """One line for the compact failed-operation block, or None without evidence."""
    if entry["status"] != NO_MATERIAL_REMOVED:
        return None
    direction = entry["direction"] or "unrecorded direction"
    interval = entry["depth_interval_mm"]
    start = _scalar(interval.get("start_offset_mm"))
    end = _scalar(interval.get("end_offset_mm"))
    span = (
        f", covered [{start:.6f}, {end:.6f}] mm along the sketch normal"
        if start is not None and end is not None
        else ""
    )
    removed = _scalar(entry["volume_mm3"].get("removed"))
    removed_text = f", removed {removed:.6f} mm3" if removed is not None else ""
    return f"no material removed ({direction}{span}{removed_text})"


def normalize_cut_geometry_context(block: Any) -> dict[str, Any]:
    """Validate the executor's zero-material-cut receipt without inventing data."""
    entry: dict[str, Any] = {
        "available": False,
        "reason": "cut_geometry_context_missing",
        "status": None,
        "operation": None,
        "mode": None,
        "direction": None,
        "direction_sign": None,
        "sketch_frame": _empty_frame(),
        "depth_interval_mm": _empty_interval(),
        "volume_mm3": _empty_volume(),
        "volume_change": _empty_volume_change("cut_geometry_context_missing"),
        "diagnosis": None,
        "suggestions": [],
        "summary": None,
        "note": None,
    }
    if not isinstance(block, dict) or not block:
        return entry
    entry["status"] = _text(block.get("status"))
    entry["operation"] = _choice(block.get("operation"), OPERATIONS)
    entry["mode"] = _choice(block.get("mode"), ("cut",))
    entry["direction"] = _choice(block.get("direction"), DIRECTIONS)
    entry["direction_sign"] = _sign(block.get("direction_sign"))
    entry["note"] = _text(block.get("note"))
    entry["sketch_frame"] = _normalize_frame(block.get("sketch_frame"))
    entry["depth_interval_mm"] = _normalize_interval(
        block.get("depth_interval_mm"), entry["sketch_frame"], entry["direction_sign"]
    )
    entry["volume_mm3"] = _normalize_volume(block.get("volume_mm3"))
    entry["volume_change"] = _classify_volume_change(entry["volume_mm3"])
    entry["diagnosis"] = _diagnosis(entry["volume_change"], entry["volume_mm3"])
    if type(block.get("feature_regeneration_failed")) is bool:
        entry["feature_regeneration_failed"] = block["feature_regeneration_failed"]
    if type(block.get("created_feature_status")) is int:
        entry["created_feature_status"] = block["created_feature_status"]
    section = block.get("native_section")
    solved_area = _scalar(block.get("solved_section_area_mm2"))
    if isinstance(section, dict):
        entry["native_section"] = {
            key: section[key]
            for key in ("query_code", "b_spline_entities", "closed_contours", "open_ends")
            if type(section.get(key)) is int
        }
        if type(section.get("available")) is bool:
            entry["native_section"]["available"] = section["available"]
        sec_area = _scalar(section.get("solved_section_area_mm2"))
        if sec_area is not None:
            entry["native_section"]["solved_section_area_mm2"] = sec_area
            if solved_area is None:
                solved_area = sec_area
    if solved_area is not None:
        entry["solved_section_area_mm2"] = solved_area
    if entry["status"] == NO_MATERIAL_REMOVED:
        entry["available"] = True
        entry["reason"] = None
        entry["suggestions"] = _suggestions(entry)
        entry["summary"] = _summary(entry)
    else:
        entry["reason"] = "unexpected_status"
    return entry


def annotate_cut_geometry_context(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize any extrude/revolve record that carries the block.

    The executor only stages this receipt on a zero-material cut, but the
    projection keys off the block itself rather than an execution status so a
    legacy or synthetic record is never reclassified. A record without the block
    stays without it, and a malformed block degrades to an explicit unavailable
    state with a reason instead of zeros.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in OPERATIONS:
            continue
        if "cut_geometry_context" not in operation:
            continue
        operation["cut_geometry_context"] = normalize_cut_geometry_context(
            operation.get("cut_geometry_context")
        )
    return result


def attach_failed_operation_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Copy the one-line cut summary onto the bounded ``failed_operation`` block.

    BUG-240: the compact failure summary used to omit the cut receipt entirely, so
    a zero-material cut had to be diagnosed from the full operation record. The
    block stays absent when no receipt or no failing index exists.
    """
    block = result.get("failed_operation")
    if not isinstance(block, dict):
        return result
    index = block.get("index")
    if type(index) is not int:
        return result
    operations = result.get("operations")
    if not isinstance(operations, list) or not 0 <= index < len(operations):
        return result
    record = operations[index]
    context = record.get("cut_geometry_context") if isinstance(record, dict) else None
    summary = _text(context.get("summary")) if isinstance(context, dict) else None
    if summary:
        block["cut_geometry_summary"] = summary
    return result
