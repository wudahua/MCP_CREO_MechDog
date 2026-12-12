"""Drawing sheet, view, note, table and delete edit tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Any, Literal

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.server_parts.base import CREATE


async def creo_drawing_sheet(
    model_id: str,
    expected_revision: int,
    action: Literal["add", "resize"],
    width: float,
    height: float,
    sheet: int = 1,
    name: str | None = None,
) -> dict[str, Any]:
    """Add or resize a native drawing sheet; dimensions use mm. add returns the sheet number in operations."""
    op = dict(op="drawing_sheet", action=action, width=width, height=height, sheet=sheet)
    if name is not None:
        op["name"] = name
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


async def creo_drawing_view_update(
    model_id: str,
    expected_revision: int,
    view: str | int,
    scale: float | None = None,
    move: list[float] | None = None,
    display: Literal["wireframe", "hidden", "no_hidden", "shaded", "shaded_edges"] | None = None,
) -> dict[str, Any]:
    """Change view scale/style or move it by a sheet-space [dx,dy] vector in mm."""
    op = dict(op="drawing_view_update", view=view)
    for key, value in dict(scale=scale, move=move, display=display).items():
        if value is not None:
            op[key] = value
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


async def creo_drawing_note_update(
    model_id: str,
    expected_revision: int,
    note: str | int,
    lines: list[str] | None = None,
    position: list[float] | None = None,
    text_height: float | None = None,
) -> dict[str, Any]:
    """Edit the text, absolute position or text height of an existing native drawing note."""
    op = dict(op="drawing_note_update", note=note)
    for key, value in dict(lines=lines, position=position, text_height=text_height).items():
        if value is not None:
            op[key] = value
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


async def creo_drawing_table_cell(
    model_id: str, expected_revision: int, table: str | int, row: int, column: int, text: str
) -> dict[str, Any]:
    """Edit one native table cell. Row and column numbers start at one."""
    return await _facade.invoke(
        general.submit,
        [dict(op="drawing_table_cell", table=table, row=row, column=column, text=text)],
        model_id,
        None,
        expected_revision,
    )


async def creo_drawing_delete(
    model_id: str,
    expected_revision: int,
    kind: Literal["view", "note", "table", "dimension", "gtol", "roughness"],
    target: str | int,
) -> dict[str, Any]:
    """Delete a drawing item (view, note, table, dimension, gtol, or roughness). dimension erases its display only; use its label. Remove dependent views/dimensions before parent views."""
    return await _facade.invoke(
        general.submit,
        [dict(op="drawing_delete", kind=kind, target=target)],
        model_id,
        None,
        expected_revision,
    )


TOOLS = (
    (creo_drawing_sheet, CREATE),
    (creo_drawing_view_update, CREATE),
    (creo_drawing_note_update, CREATE),
    (creo_drawing_table_cell, CREATE),
    (creo_drawing_delete, CREATE),
)
