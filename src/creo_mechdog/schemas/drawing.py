"""Drawing operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the drawing model, sheet, view, projection, note,
table, dimension and delete entries."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from creo_mechdog.schema_base import Label, Point2, Positive, StrictModel


class DrawingModelOp(StrictModel):
    op: Literal["drawing_model"]
    label: Label
    source_model_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class DrawingSheetOp(StrictModel):
    op: Literal["drawing_sheet"]
    action: Literal["add", "resize"] = "add"
    sheet: Annotated[int, Field(ge=1, le=100)] = 1
    width: Annotated[float, Field(gt=10, le=5000)] = 297
    height: Annotated[float, Field(gt=10, le=5000)] = 210
    name: Label | None = None


ViewStyle = Literal["wireframe", "hidden", "no_hidden", "shaded", "shaded_edges"]


class DrawingViewOp(StrictModel):
    op: Literal["drawing_view"]
    label: Label
    model: Label
    sheet: Annotated[int, Field(ge=1, le=100)] = 1
    position: Point2
    orientation: Literal["front", "back", "top", "bottom", "left", "right", "isometric"] = "front"
    scale: Annotated[float, Field(gt=0, le=1000)] = 1
    display: ViewStyle = "no_hidden"


class DrawingProjectionOp(StrictModel):
    op: Literal["drawing_projection"]
    label: Label
    parent: str | int
    position: Point2
    display: ViewStyle = "no_hidden"


class DrawingViewUpdateOp(StrictModel):
    op: Literal["drawing_view_update"]
    view: str | int
    scale: Annotated[float, Field(gt=0, le=1000)] | None = None
    move: Point2 | None = None
    display: ViewStyle | None = None

    @model_validator(mode="after")
    def has_change(self):
        if all(v is None for v in (self.scale, self.move, self.display)):
            raise ValueError("Specify scale, move or display")
        return self


NoteLines = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=79)]], Field(min_length=1, max_length=50)
]


class DrawingNoteOp(StrictModel):
    op: Literal["drawing_note"]
    label: Label
    sheet: Annotated[int, Field(ge=1, le=100)] = 1
    position: Point2
    lines: NoteLines
    text_height: Annotated[float, Field(gt=0, le=100)] = 3.5


class DrawingNoteUpdateOp(StrictModel):
    op: Literal["drawing_note_update"]
    note: str | int
    lines: NoteLines | None = None
    position: Point2 | None = None
    text_height: Annotated[float, Field(gt=0, le=100)] | None = None

    @model_validator(mode="after")
    def has_change(self):
        if all(v is None for v in (self.lines, self.position, self.text_height)):
            raise ValueError("Specify lines, position or text_height")
        return self


class DrawingTableOp(StrictModel):
    op: Literal["drawing_table"]
    label: Label
    sheet: Annotated[int, Field(ge=1, le=100)] = 1
    position: Point2
    columns: Annotated[list[Positive], Field(min_length=1, max_length=50)]
    row_height: Positive = 8
    cells: Annotated[
        list[list[Annotated[str, Field(max_length=79)]]], Field(min_length=1, max_length=100)
    ]

    @model_validator(mode="after")
    def rectangular(self):
        if any(len(row) != len(self.columns) for row in self.cells):
            raise ValueError("Each table row must match the column widths")
        return self


class DrawingTableCellOp(StrictModel):
    op: Literal["drawing_table_cell"]
    table: str | int
    row: Annotated[int, Field(ge=1, le=100)]
    column: Annotated[int, Field(ge=1, le=50)]
    text: Annotated[str, Field(max_length=79)]


class DrawingDimensionOp(StrictModel):
    op: Literal["drawing_dimension"]
    label: Label
    view: str | int
    dimension_id: Annotated[int, Field(ge=0)]
    position: Point2 | None = None


class DrawingDeleteOp(StrictModel):
    op: Literal["drawing_delete"]
    kind: Literal["view", "note", "table", "dimension"]
    target: str | int

    @model_validator(mode="after")
    def dimension_label(self):
        if self.kind == "dimension" and not isinstance(self.target, str):
            raise ValueError("Use a dimension label to identify its source model")
        return self
