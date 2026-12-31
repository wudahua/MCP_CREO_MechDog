"""Shared preview projection for job results (DEV-047 T07 / BUG-066).

The native executor captures every raster image through one shared step
(``native/preview.h``) and publishes the raw Toolkit return codes of each step.
This module projects that evidence onto the persisted job result without ever
upgrading an outcome: a capture is only ``written`` when the raster call
returned zero *and* the file on disk is non-empty. The native ``file_check``
block is the filesystem stage that follows the raster call; it is passed
through unchanged so a failed confirmation keeps the real error code instead of
borrowing the raster code (BUG-088).

Preview failure is deliberately independent of the model save. The projection
does not touch ``success``, ``saved_file_reloaded_and_verified``, ``sha256`` or
the revision; a job whose model was saved and verified stays succeeded even
when its preview could not be captured.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

PREVIEW_STATUSES = ("written", "failed", "not_attempted", "skipped_no_geometry", "skipped")
PREVIEW_CODE_KEYS = (
    "display",
    "window_get",
    "window_model_get",
    "current_set",
    "current_get",
    "activate",
    "view_matrix_set",
    "view_matrix_get",
    "refit",
    "refresh",
    "repaint",
    "raster",
)
FILE_CHECK_KEYS = (
    "stage",
    "absolute",
    "parent_exists",
    "exists",
    "is_file",
    "size",
    "error_code",
    "error_category",
    "error_message",
)
# FEAT-008/BUG-088 (H): datum-occlusion diagnostics ride their own block and
# never touch the preview status or the raw codes. The empty-model skip states
# of P11 stay a separate concern, so this is passed through by name only.
DATUM_DISPLAY_KEYS = (
    "model_type",
    "type_query_code",
    "applicable",
    "attempted",
    "hide_status",
    "restore_status",
    "options",
    "config_file_written",
    "hidden_curve_feature_count",
    "hidden_curve_geomitem_count",
    "hidden_curve_import_feature_count",
)
# BUG-411: framing diagnostics produced by native/preview.h::preview_outcome_json
# were silently dropped by the result-level whitelist, leaving result.preview
# without effective_zoom / viewport_model_bbox_mm while operations[0].preview
# had them.
PREVIEW_FRAMING_KEYS = (
    "focus_applied",
    "focus_box_mm",
    "padding_ratio",
    "view_restored",
    "effective_zoom",
    "aspect_crop_applied",
    "requested_fit",
    "requested_zoom",
    "fit_scope",
    "viewport_model_bbox_basis",
    "viewport_model_bbox_mm",
    "viewport_bbox_excludes_hidden_curves",
    "requested_target_mm",
    "requested_view_matrix",
)
COMPACT_PREVIEW_KEYS = (
    "focus_applied",
    "focus_box_mm",
    "padding_ratio",
    "view_restored",
    "status",
    "path",
    "bytes",
    "file_verified",
    "codes",
    "effective_zoom",
    "requested_zoom",
    "requested_fit",
    "fit_scope",
    "aspect_crop_applied",
    "viewport_model_bbox_mm",
    "viewport_model_bbox_basis",
    "viewport_bbox_excludes_hidden_curves",
    "requested_view",
    "requested_size_px",
    "failed_step",
    "failed_code",
)
COMPACT_DATUM_DISPLAY_KEYS = (
    "model_type",
    "applicable",
    "attempted",
    "hide_status",
    "restore_status",
    "hidden_curve_feature_count",
    "hidden_curve_geomitem_count",
    "hidden_curve_import_feature_count",
    # DEV-149/DEV-153: keep the per-option counts when the verbose options table
    # is stripped so compact receipts still prove how many display options were
    # hidden/restored.
    "option_count",
    "hidden_count",
    "restored_count",
)


def _file_state(path: Path | None) -> tuple[bool, int | None, str | None]:
    """Return (verified, bytes, error type) without turning a probe into an exception.

    The error is kept as its type name only. No numeric code is invented here:
    the real filesystem code comes from the native confirmation stage and must
    stay traceable to the call that produced it.
    """
    if path is None:
        return False, None, None
    try:
        size = path.stat().st_size
    except OSError as exc:
        return False, None, type(exc).__name__
    return size > 0, size, None


def _candidate_path(
    native: dict[str, Any] | None, legacy_file: Any, directory: Path | None
) -> Path | None:
    raw = None
    if isinstance(native, dict) and isinstance(native.get("path"), str):
        raw = native["path"]
    elif isinstance(legacy_file, str) and legacy_file:
        raw = legacy_file
    elif directory is not None:
        raw = str(Path(directory) / "output" / "preview.jpg")
    return Path(raw) if raw else None


def _codes(native: dict[str, Any] | None, legacy_code: int | None) -> dict[str, int | None]:
    codes: dict[str, int | None] = {key: None for key in PREVIEW_CODE_KEYS}
    if isinstance(native, dict) and isinstance(native.get("codes"), dict):
        for key in PREVIEW_CODE_KEYS:
            value = native["codes"].get(key)
            if isinstance(value, int):
                codes[key] = value
    if legacy_code is not None:
        # The legacy field is the raster return code; never replace a native code.
        if codes["raster"] is None:
            codes["raster"] = legacy_code
    return codes


def normalize_preview(
    result: dict[str, Any], *, directory: Path | str | None = None
) -> dict[str, Any] | None:
    """Return the normalized preview block, or ``None`` when nothing was reported.

    The function is total: unknown shapes degrade to ``None`` or to a ``failed``
    status with the evidence that is actually present.
    """
    if not isinstance(result, dict):
        return None
    native = result.get("preview")
    native = native if isinstance(native, dict) else None
    legacy_code = (
        result.get("preview_code") if isinstance(result.get("preview_code"), int) else None
    )
    if native is None and legacy_code is None:
        return None
    folder = Path(directory) if directory is not None else None
    path = _candidate_path(native, result.get("preview_file"), folder)
    reported = native.get("status") if isinstance(native, dict) else None
    skipped = reported in ("skipped_no_geometry", "skipped")
    # The legacy raster field is a placeholder on a skipped native capture.
    # No Toolkit screenshot call or filesystem confirmation occurred.
    codes = _codes(native, None if skipped else legacy_code)
    verified, size, stat_error = (False, None, None) if skipped else _file_state(path)
    file_bytes = native.get("bytes") if isinstance(native, dict) else None
    if not isinstance(file_bytes, int):
        file_bytes = size
    if skipped:
        path = None
        file_bytes = None
    raw_check = native.get("file_check") if isinstance(native, dict) else None
    file_check = (
        {key: raw_check[key] for key in FILE_CHECK_KEYS if key in raw_check}
        if isinstance(raw_check, dict)
        else None
    )
    raw_datums = native.get("datum_display") if isinstance(native, dict) else None
    datum_display = (
        {key: raw_datums[key] for key in DATUM_DISPLAY_KEYS if key in raw_datums}
        if isinstance(raw_datums, dict)
        else None
    )
    raw_empty = native.get("empty_geometry_basis") if isinstance(native, dict) else None
    empty_geometry_basis = (
        {key: raw_empty.get(key) for key in ("feature_visit_code", "non_datum_feature_count")}
        if isinstance(raw_empty, dict)
        else None
    )

    failed_step = native.get("failed_step") if isinstance(native, dict) else None
    failed_code = native.get("failed_code") if isinstance(native, dict) else None
    if reported in PREVIEW_STATUSES:
        status = str(reported)
    elif legacy_code == 0:
        status = "written"
    elif legacy_code == -1 and result.get("success") is not True:
        # PRO_TK_GENERAL_ERROR is also the placeholder for "never attempted";
        # a job that failed earlier never reached the capture.
        status = "not_attempted"
    else:
        status = "failed"

    if status == "written" and not verified:
        # A capture is never upgraded from a claimed success. An empty or
        # missing file means the image does not exist for a reviewer.
        status = "failed"
        # A native failed_step is evidence and stays; only a claim without one
        # gets the projection's own verification step name.
        if not isinstance(failed_step, str):
            failed_step = "output_file_verification"
        # The raster code is not a filesystem code; leave failed_code unknown
        # rather than borrowing one (BUG-088). The native file_check block and
        # verification_error carry the real evidence.

    block: dict[str, Any] = {
        "status": status,
        "path": str(path) if path is not None else None,
        "bytes": file_bytes,
        "file_verified": verified,
        "source": "native" if native is not None else "legacy_result",
        "codes": codes,
        "failed_step": failed_step if isinstance(failed_step, str) else None,
        "failed_code": failed_code if isinstance(failed_code, int) else None,
        "file_check": file_check,
        "datum_display": datum_display,
        "empty_geometry_basis": empty_geometry_basis,
        "verification_error": stat_error,
    }
    for key in (
        "window",
        "window_matches_model",
        "current_window_matches",
        "view_matrix_matches",
        "requested_view",
        "requested_size_px",
        *PREVIEW_FRAMING_KEYS,
    ):
        if isinstance(native, dict) and native.get(key) is not None:
            block[key] = native[key]
    return block


def compact_preview(result: Any) -> dict[str, Any] | None:
    """Return one merged, compact preview block for summary/compact receipts (BUG-411).

    Pure and non-mutating: combines the normalized top-level ``result["preview"]``
    with the per-operation export preview (``operations[i].preview``) so framing
    fields (``effective_zoom``, ``viewport_model_bbox_mm``, ``fit_scope``, ...)
    are present in one place without the verbose per-option ``datum_display.options``
    array or ``file_check`` block. ``None`` when no preview exists.
    """
    if not isinstance(result, dict):
        return None
    top = result.get("preview") if isinstance(result.get("preview"), dict) else None
    op_preview = None
    for op in result.get("operations") or ():
        if isinstance(op, dict) and isinstance(op.get("preview"), dict):
            op_preview = op["preview"]
            break
    if top is None and op_preview is None and not isinstance(result.get("preview_file"), str):
        return None

    merged: dict[str, Any] = {}
    if op_preview is not None:
        merged.update(op_preview)
    if top is not None:
        # Top-level normalized block is authoritative for verification/status,
        # while operation preview fills any framing fields the normalizer missed.
        merged.update(top)
    for key in PREVIEW_FRAMING_KEYS:
        if isinstance(op_preview, dict) and op_preview.get(key) is not None:
            same_target = top is None or top.get("path") in (None, op_preview.get("path"))
            if same_target or merged.get(key) is None:
                merged[key] = op_preview[key]
        if merged.get(key) is None and top is not None and top.get(key) is not None:
            merged[key] = top[key]
    if not isinstance(merged.get("path"), str) and isinstance(result.get("preview_file"), str):
        merged["path"] = result["preview_file"]

    out = {key: merged[key] for key in COMPACT_PREVIEW_KEYS if key in merged}
    raw_datums: dict[str, Any] = {}
    if isinstance(top, dict) and isinstance(top.get("datum_display"), dict):
        raw_datums.update(top["datum_display"])
    if isinstance(op_preview, dict) and isinstance(op_preview.get("datum_display"), dict):
        for key, value in op_preview["datum_display"].items():
            if key not in raw_datums or raw_datums[key] is None:
                raw_datums[key] = value
    if raw_datums:
        datums = {key: raw_datums[key] for key in COMPACT_DATUM_DISPLAY_KEYS if key in raw_datums}
        opts = raw_datums.get("options")
        if isinstance(opts, list):
            datums.setdefault("option_count", len(opts))
            datums.setdefault(
                "hidden_count",
                sum(1 for o in opts if isinstance(o, dict) and o.get("hidden") is True),
            )
            datums.setdefault(
                "restored_count",
                sum(1 for o in opts if isinstance(o, dict) and o.get("restored") is True),
            )
        if datums:
            out["datum_display"] = datums
    return out


def apply_preview_projection(
    result: dict[str, Any], *, directory: Path | str | None = None
) -> dict[str, Any]:
    """Attach the normalized preview block and the flat compatibility fields."""
    block = normalize_preview(result, directory=directory)
    if block is None:
        return result
    result["preview"] = block
    result["preview_status"] = block["status"]
    result["preview_code"] = block["codes"].get("raster")
    result["preview_file"] = block["path"] if block["status"] == "written" else None
    return result
