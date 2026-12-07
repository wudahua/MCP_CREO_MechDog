"""Drawing creation, view, note, table and dimension tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Any, Literal

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.server_parts.base import CREATE


async def creo_new_drawing(
    source_model_id: str, model_name: str | None = None, width: float = 297, height: float = 210
) -> dict[str, Any]:
    """Create a native DRW with an isolated snapshot of an owned part/sheetmetal model.

    Sheet dimensions and all drawing positions use mm from the lower left corner.
    The source snapshot has label 'model'. Add views, notes, tables and shown model
    dimensions, then export PDF. Source model edits do not update this snapshot.
    """
    return await _facade.invoke(
        general.submit,
        [
            {"op": "drawing_sheet", "action": "resize", "width": width, "height": height},
            {"op": "drawing_model", "label": "model", "source_model_id": source_model_id},
        ],
        None,
        model_name,
        model_type="drawing",
    )


async def creo_drawing_view(
    model_id: str,
    expected_revision: int,
    label: str,
    position: list[float],
    orientation: Literal["front", "back", "top", "bottom", "left", "right", "isometric"] = "front",
    scale: float = 1,
    sheet: int = 1,
    model: str = "model",
    display: Literal["wireframe", "hidden", "no_hidden", "shaded", "shaded_edges"] = "no_hidden",
) -> dict[str, Any]:
    """Create a native model-associated general drawing view. position is sheet [x,y] in mm."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="drawing_view",
                label=label,
                position=position,
                orientation=orientation,
                scale=scale,
                sheet=sheet,
                model=model,
                display=display,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_drawing_projection(
    model_id: str,
    expected_revision: int,
    label: str,
    parent: str | int,
    position: list[float],
    display: Literal["wireframe", "hidden", "no_hidden", "shaded", "shaded_edges"] = "no_hidden",
) -> dict[str, Any]:
    """Create a native projected view from a drawing view label/ID, on the parent's sheet."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="drawing_projection",
                label=label,
                parent=parent,
                position=position,
                display=display,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_drawing_note(
    model_id: str,
    expected_revision: int,
    label: str,
    lines: list[str],
    position: list[float],
    sheet: int = 1,
    text_height: float = 3.5,
) -> dict[str, Any]:
    """Create a native multiline drawing note. Text is preserved in the saved DRW and PDF."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="drawing_note",
                label=label,
                lines=lines,
                position=position,
                sheet=sheet,
                text_height=text_height,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_drawing_table(
    model_id: str,
    expected_revision: int,
    label: str,
    cells: list[list[str]],
    columns: list[float],
    position: list[float],
    row_height: float = 8,
    sheet: int = 1,
) -> dict[str, Any]:
    """Create an editable native drawing table. Column widths, row height and position use mm."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="drawing_table",
                label=label,
                cells=cells,
                columns=columns,
                position=position,
                row_height=row_height,
                sheet=sheet,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_drawing_dimension(
    model_id: str,
    expected_revision: int,
    label: str,
    view: str | int,
    dimension_id: int,
    position: list[float] | None = None,
) -> dict[str, Any]:
    """Show an existing driving model dimension in a drawing view. Inspect the source snapshot for dimension IDs."""
    op = dict(op="drawing_dimension", label=label, view=view, dimension_id=dimension_id)
    if position is not None:
        op["position"] = position
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


TOOLS = (
    (creo_new_drawing, CREATE),
    (creo_drawing_view, CREATE),
    (creo_drawing_projection, CREATE),
    (creo_drawing_note, CREATE),
    (creo_drawing_table, CREATE),
    (creo_drawing_dimension, CREATE),
)
