"""Regenerate, save, export and feature-tree dump tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.server_parts.base import CREATE, READ


async def creo_regenerate(
    model_id: str,
    expected_revision: int,
    reload_components: Annotated[
        bool,
        Field(
            description=(
                "BUG-280: for assemblies, set true to refresh stale component snapshots from "
                "their latest ready source_model_id revisions on disk before regenerating "
                "(preserving placements, transforms, constraints and labels). Default false "
                "keeps existing snapshots and reports any stale_component_sources in the receipt."
            )
        ),
    ] = False,
    rebind_by_name: Annotated[
        bool,
        Field(
            description=(
                "FEAT-220: for assemblies, when true (implies reload_components=true), rebinds "
                "any component whose source part was replaced via replace_if_exists=true to the "
                "newest ready non-archived model with the same model_name and refreshes its "
                "snapshot in place."
            )
        ),
    ] = False,
    component_source_overrides: Annotated[
        dict[str, str] | None,
        Field(
            description=(
                "FEAT-220: for assemblies, optional mapping {component_label_or_old_source_id: "
                "new_source_model_id} (implies reload_components=true) to rebind specific "
                "components to explicit replacement model IDs in place."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Regenerate, verify, save and reload a native model.

    Assembly snapshot semantics: components inserted via assemble_component are independent
    physical snapshots copied into the assembly directory at assembly time. Later edits to
    source parts do not propagate into existing assemblies on default creo_regenerate
    (reload_components=false, which reports stale_component_sources if any source part has a
    newer revision or newer same-name replacement); pass reload_components=true to refresh
    stale component snapshots in place, or rebind_by_name=true / component_source_overrides
    to switch components to a replacement model_id created by replace_if_exists=true while
    preserving placements/constraints, or remove the old component (creo_remove_component) and
    re-assemble it (creo_assemble_component).
    """
    op: dict[str, Any] = {"op": "regenerate"}
    if reload_components or rebind_by_name or component_source_overrides:
        op["reload_components"] = True
    if rebind_by_name:
        op["rebind_by_name"] = True
    if component_source_overrides is not None:
        op["component_source_overrides"] = component_source_overrides
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


async def creo_save_model(model_id: str, expected_revision: int) -> dict[str, Any]:
    """Save a new native PRT version to the owned model directory, then reload and verify it."""
    return await _facade.invoke(general.submit, [{"op": "save"}], model_id, None, expected_revision)


async def creo_export_model(
    model_id: str,
    format: Literal["step", "stl", "iges", "jpeg", "pdf", "native_bundle"] = "step",
    stl_options: Annotated[
        dict[str, Any] | None,
        Field(
            description=(
                "STL only: optional quality request such as "
                '{"chord_height_mm": 0.05, "angle_control": 0.1}. '
                "Values are validated before the job is queued; the receipt repeats "
                "the requested values and the native values passed to Creo."
            )
        ),
    ] = None,
    jpeg_options: Annotated[
        dict[str, Any] | None,
        Field(
            description=(
                "Part and assembly JPEG only: view is isometric, front, back, top, bottom, "
                "left, or right (right views the YZ plane along -X); 'iso' is accepted as an "
                "alias of isometric. Optional view_matrix accepts "
                "a 3x3 right-handed orthonormal rotation matrix (row-major, v_screen = v_model * M) "
                "for arbitrary datum-plane or custom views. width_px and height_px each accept "
                "200–2400 pixels. Optional fit ('default' | 'tight' | 'bbox', where 'tight'/'bbox' "
                "frames the model tight envelope), zoom (0.1–20.0, multiplied with fit), and "
                "target_mm ([x, y, z] model point in mm to center in the viewport). Optional "
                "fit_scope ('solids' default | 'all_geometry'): 'tight'/'bbox' and "
                "viewport_model_bbox_mm use active non-construction solid body tight bounds "
                "for 'solids' (assembly unions component solids; pure-surface fallback uses "
                "outline excluding datums/curves), and 'all_geometry' uses the full model "
                "outline. Sketch/curve features and datum axes are temporarily hidden "
                "during rasterization and restored afterwards."
            )
        ),
    ] = None,
    timeout_seconds: Annotated[
        int,
        Field(strict=True, ge=60, le=7200, description="Optional hard executor budget in seconds"),
    ]
    | None = None,
    response_detail: Annotated[
        Literal["summary", "compact", "full"] | None,
        Field(
            default=None,
            description=(
                "FEAT-226/BUG-411: optional response projection. Pass 'summary' (recommended for "
                "format='jpeg' visual self-checks) to return job_id, status, format, success, "
                "preview (with path/effective_zoom/viewport_model_bbox_mm/datum_display) and "
                "export byte size without the full inspection block. Omit or pass 'full' "
                "for the complete job receipt."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Export STEP/STL/IGES/JPEG, drawing PDF/JPEG, or an explicit native assembly bundle.

    ``format="jpeg"`` is the read-only preview entry: it submits a READ job that
    renders the current model without saving, so the model revision does not
    advance. The job result carries a ``preview`` block (``status`` and the
    rendered ``path``) for the view to display; a model without geometry reports
    ``status="skipped_no_geometry"`` and a render failure reports ``status="failed"``
    with ``failed_step``/``failed_code`` instead of a picture.
    For local framing pass jpeg_options.focus_box_mm=[min_xyz,max_xyz] with optional
    padding_ratio (default 0.08 per side), excluding zoom and target_mm.
    Part and assembly JPEG exports accept ``jpeg_options`` with a view and dimensions in pixels.
    Pass ``response_detail="summary"`` to get a compact receipt with ``preview.path``,
    ``preview_path``, ``preview.effective_zoom`` and ``preview.viewport_model_bbox_mm``
    directly (when the job finishes inline; otherwise poll ``creo_get_job(detail="summary")``
    and read ``result.preview``).

    STL requires active material-bearing solids; pure-surface/quilt models are
    rejected before writing with ``STL_REQUIRES_ACTIVE_SOLID`` (export open or
    closed quilts as STEP/IGES, or solidify/thicken first).
    Read result.export_source for the model revision and session/checkpoint source.
    Export never saves a memory revision or substitutes an older checkpoint.

    ``stl_options`` is accepted only with ``format="stl"``. Unknown keys,
    booleans, NaN/Inf, a non-positive chord height, or an angle control outside
    ``0.0..1.0`` are rejected before submission. Omitting it keeps the previous
    behavior (0.05 mm chord height, 0.1 angle control). timeout_seconds selects the
    same per-job executor budget as creo_execute_plan (60–7200 seconds). Omit it for
    the server budget. Poll creo_get_job for budgets and native_progress.sub_stage.
    A timed-out or cancelled job can have an unverified staging file; use only a
    completed export artifact.
    """
    operation: dict[str, Any] = {"op": "export", "format": format}
    if stl_options is not None:
        operation["stl_options"] = stl_options
    if jpeg_options is not None:
        operation["jpeg_options"] = jpeg_options
    if timeout_seconds is None:
        payload = await _facade.invoke(
            general.submit, [operation], model_id, None, None, None, True
        )
    else:
        payload = await _facade.invoke(
            general.submit,
            [operation],
            model_id,
            None,
            None,
            None,
            True,
            timeout_seconds=timeout_seconds,
        )
    if response_detail not in ("summary", "compact") or not isinstance(payload, dict):
        return payload
    res = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    summary: dict[str, Any] = {
        "job_id": payload.get("job_id"),
        "status": payload.get("status"),
        "model_id": payload.get("model_id", model_id),
        "format": format,
        "response_detail": response_detail,
    }
    if "export_source" in res:
        summary["export_source"] = res["export_source"]
    if "success" in res:
        summary["success"] = res["success"]
    from creo_mechdog.preview import compact_preview

    preview_source = res if isinstance(res.get("preview"), dict) else payload
    summary_preview = compact_preview(preview_source)
    if summary_preview is not None:
        summary["preview"] = summary_preview
    if isinstance(summary.get("preview"), dict):
        if isinstance(summary["preview"].get("path"), str):
            summary["preview_path"] = summary["preview"]["path"]
        if summary["preview"].get("status") is not None:
            summary["preview_status"] = summary["preview"]["status"]
    elif isinstance(res.get("preview_file"), str):
        summary["preview_file"] = res["preview_file"]
        summary["preview_path"] = res["preview_file"]
        if res.get("preview_status") is not None:
            summary["preview_status"] = res["preview_status"]
    if isinstance(res.get("native_bundle"), dict):
        bundle = res["native_bundle"]
        summary["native_bundle"] = bundle
        if format == "native_bundle" and bundle.get("complete") is False:
            missing_n = bundle.get("missing")
            summary["warning"] = (
                f"native_bundle is INCOMPLETE (complete=false, missing={missing_n}); "
                f"inspect {bundle.get('manifest')} for unresolved_references."
            )
    ops = res.get("operations") if isinstance(res.get("operations"), list) else []
    if ops and isinstance(ops[0], dict):
        op0 = ops[0]
        export_info = {
            k: op0[k]
            for k in (
                "path",
                "output_path",
                "bytes",
                "size_bytes",
                "format",
                "status",
                "effective_zoom",
                "aspect_crop_applied",
                "view",
                "width_px",
                "height_px",
                "stl_options",
                "jpeg_options",
            )
            if k in op0
        }
        if export_info:
            summary["export"] = export_info
    if payload.get("error") or res.get("error"):
        summary["error"] = payload.get("error") or res.get("error")
    if payload.get("message") or res.get("message"):
        summary["message"] = payload.get("message") or res.get("message")
    if not res and payload.get("status") in ("queued", "running"):
        summary["poll_hint"] = (
            'Job is still running; poll creo_get_job(job_id=..., detail="summary") '
            "and read result.preview."
        )
    return summary


async def creo_dump_feature_tree(model_id: str, feature: str | int) -> dict[str, Any]:
    """Export a single native feature's Toolkit element tree to XML for inspection; returns a job_id. For a full model feature-tree audit, use creo_inspect_model(detail='full', section='features')."""
    return await _facade.invoke(
        general.submit, [{"op": "dump_tree", "feature": feature}], model_id, None, None, None, True
    )


TOOLS = (
    (creo_regenerate, CREATE),
    (creo_save_model, CREATE),
    (creo_export_model, READ),
    (creo_dump_feature_tree, READ),
)
