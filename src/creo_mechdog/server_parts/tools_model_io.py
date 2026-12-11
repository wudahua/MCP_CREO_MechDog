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


async def creo_regenerate(model_id: str, expected_revision: int) -> dict[str, Any]:
    """Regenerate, verify, save and reload a native model.

    Assembly snapshot semantics: components inserted via assemble_component are independent
    physical snapshots copied into the assembly directory at assembly time. Later edits to
    source parts do not propagate into existing assemblies on creo_regenerate; to refresh a
    component from a newer source revision, remove the old component (creo_remove_component)
    and re-assemble it (creo_assemble_component).
    """
    return await _facade.invoke(
        general.submit, [{"op": "regenerate"}], model_id, None, expected_revision
    )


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
                "200–2400 pixels."
            )
        ),
    ] = None,
    timeout_seconds: Annotated[
        int,
        Field(strict=True, ge=60, le=7200, description="Optional hard executor budget in seconds"),
    ]
    | None = None,
) -> dict[str, Any]:
    """Export STEP/STL/IGES/JPEG, drawing PDF/JPEG, or an explicit native assembly bundle.

    ``format="jpeg"`` is the read-only preview entry: it submits a READ job that
    renders the current model without saving, so the model revision does not
    advance. The job result carries a ``preview`` block (``status`` and the
    rendered ``path``) for the view to display; a model without geometry reports
    ``status="skipped_no_geometry"`` and a render failure reports ``status="failed"``
    with ``failed_step``/``failed_code`` instead of a picture.
    Part and assembly JPEG exports accept ``jpeg_options`` with a view and dimensions in pixels.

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
        return await _facade.invoke(general.submit, [operation], model_id, None, None, None, True)
    return await _facade.invoke(
        general.submit,
        [operation],
        model_id,
        None,
        None,
        None,
        True,
        timeout_seconds=timeout_seconds,
    )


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
