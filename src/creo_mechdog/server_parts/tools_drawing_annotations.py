"""Native drawing annotation tools (FEAT-157)."""

from __future__ import annotations

from typing import Any, Literal

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.schemas.drawing import DrawingEdgeAttachment, GtolCharacteristic
from creo_mechdog.server_parts.base import CREATE


async def creo_import_drawing(source_path: str, model_name: str | None = None) -> dict[str, Any]:
    """Make an editable managed copy of a saved DRW, keeping its views and sheets.

    Provide an absolute .drw or .drw.N path. References remain linked to the original
    drawing models. The source drawing and those models are not edited by this operation.
    """
    return await _facade.invoke(
        general.submit,
        [{"op": "drawing_import", "source_path": source_path}],
        None,
        model_name,
        model_type="drawing",
    )


async def creo_drawing_dimension_tolerance(
    model_id: str,
    expected_revision: int,
    mode: Literal["symmetric", "plus_minus", "limits"],
    upper: float,
    lower: float,
    dimension_id: int | None = None,
    decimals: int | None = None,
    attachment: DrawingEdgeAttachment | None = None,
    position: list[float] | None = None,
    sheet: int = 1,
    label: str | None = None,
    enable_tol_display: bool = True,
) -> dict[str, Any]:
    """Set native tolerance on a drawing-owned dimension from the drawing_dimensions section.

    To create a new drawing-owned dimension, supply an edge attachment, position in sheet mm
    and the sheet (plus an optional label). Supply signed deviations in the dimension's units
    (degrees for angles). By default, enables the drawing's tol_display setting.
    """
    op = dict(
        op="drawing_dimension_tolerance",
        label=label,
        dimension_id=dimension_id,
        mode=mode,
        upper=upper,
        lower=lower,
        decimals=decimals,
        attachment=attachment,
        position=position,
        sheet=sheet,
        enable_tol_display=enable_tol_display,
    )
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


async def creo_drawing_gtol(
    model_id: str,
    expected_revision: int,
    label: str,
    characteristic: GtolCharacteristic,
    tolerance: float,
    position: list[float],
    sheet: int = 1,
    datums: list[str] | None = None,
    diameter: bool = False,
    attachment: DrawingEdgeAttachment | None = None,
) -> dict[str, Any]:
    """Create a native single-row GD&T frame on the sheet.

    Use the drawing's linear units for tolerance, sheet mm for position and existing datum
    designations in precedence order. An optional attachment identifies an edge in a part view.
    """
    op = dict(
        op="drawing_gtol",
        label=label,
        characteristic=characteristic,
        tolerance=tolerance,
        position=position,
        sheet=sheet,
        datums=datums or [],
        diameter=diameter,
        attachment=attachment,
    )
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


async def creo_drawing_roughness(
    model_id: str,
    expected_revision: int,
    label: str,
    ra_um: float,
    position: list[float],
    sheet: int = 1,
    process: Literal["unspecified", "material_removal_required", "material_removal_prohibited"] = (
        "unspecified"
    ),
    attachment: DrawingEdgeAttachment | None = None,
) -> dict[str, Any]:
    """Place an editable Creo standard surface-finish symbol with Ra in micrometres.

    Position is sheet mm from the lower left. An optional edge attachment adds a native leader.
    """
    op = dict(
        op="drawing_roughness",
        label=label,
        ra_um=ra_um,
        position=position,
        sheet=sheet,
        process=process,
        attachment=attachment,
    )
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


TOOLS = (
    (creo_import_drawing, CREATE),
    (creo_drawing_dimension_tolerance, CREATE),
    (creo_drawing_gtol, CREATE),
    (creo_drawing_roughness, CREATE),
)
