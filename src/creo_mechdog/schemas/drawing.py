"""Drawing operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the drawing model, sheet, view, projection, note,
table, dimension and delete entries."""

from __future__ import annotations

from typing import Annotated, Any, Literal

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
    section: dict[str, Any] | None = Field(
        default=None,
        description=(
            "FEAT-013: optional planar 2D cross-section {'name': str, 'plane': 'FRONT'|'TOP'|'RIGHT'|<datum_name>, "
            "'arrow_view': <view_label_or_id> (optional)}."
        ),
    )


class DrawingProjectionOp(StrictModel):
    op: Literal["drawing_projection"]
    label: Label
    parent: str | int
    position: Point2
    display: ViewStyle = "no_hidden"
    section: dict[str, Any] | None = Field(
        default=None,
        description="FEAT-013: optional planar 2D cross-section on this projected view.",
    )
    detail: dict[str, Any] | None = Field(
        default=None,
        description=(
            "FEAT-013: optional detail view creation (ProDrawingViewDetailCreate) from parent view: "
            "{'center_mm': [x, y, z], 'radius_mm': float>0, 'scale': float>0 (optional)}."
        ),
    )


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
    columns: Annotated[list[Positive], Field(min_length=1, max_length=50)] = Field(
        default_factory=lambda: [16.0, 56.0, 18.0]
    )
    row_height: Positive = 8
    cells: (
        Annotated[
            list[list[Annotated[str, Field(max_length=79)]]], Field(min_length=1, max_length=100)
        ]
        | None
    ) = None
    bom_model: Label | None = Field(
        default=None,
        description=(
            "FEAT-013: optional drawing_model label of an assembly (or part) to auto-generate "
            "a BOM table (ITEM / PART NAME / QTY) from live model components."
        ),
    )

    @model_validator(mode="after")
    def rectangular(self):
        if self.bom_model is None and self.cells is None:
            raise ValueError("Provide either 'cells' or 'bom_model' for drawing_table")
        if self.bom_model is not None and len(self.columns) != 3:
            raise ValueError("bom_model auto BOM requires exactly 3 columns (ITEM, PART NAME, QTY)")
        if self.cells is not None and any(len(row) != len(self.columns) for row in self.cells):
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


class DrawingImportOp(StrictModel):
    op: Literal["drawing_import"]
    source_path: Annotated[str, Field(min_length=1, max_length=240)]


class DrawingEdgeAttachment(StrictModel):
    view: Label | Annotated[int, Field(strict=True, ge=0)]
    edge_id: Annotated[int, Field(strict=True, ge=0)]
    parameter: Annotated[float, Field(ge=0, le=1)] = 0.5


class DrawingDimensionToleranceOp(StrictModel):
    op: Literal["drawing_dimension_tolerance"]
    label: Label | None = None
    dimension_id: Annotated[int, Field(strict=True, ge=0)] | None = None
    attachment: DrawingEdgeAttachment | None = None
    position: Point2 | None = None
    sheet: Annotated[int, Field(strict=True, ge=1, le=100)] = 1
    mode: Literal["symmetric", "plus_minus", "limits"]
    upper: float
    lower: float
    decimals: Annotated[int, Field(strict=True, ge=0, le=8)] | None = None
    enable_tol_display: bool = True

    @model_validator(mode="after")
    def validate_offsets(self):
        if self.dimension_id is None:
            if self.attachment is None or self.position is None:
                raise ValueError("Supply dimension_id or both attachment and position")
        elif self.attachment is not None or self.position is not None:
            raise ValueError("Do not mix an existing dimension_id with creation inputs")
        if self.upper < self.lower:
            raise ValueError("upper must be greater than or equal to lower")
        if self.mode == "symmetric" and (self.upper <= 0 or self.lower != -self.upper):
            raise ValueError("symmetric requires upper > 0 and lower = -upper")
        return self


GtolCharacteristic = Literal[
    "straightness",
    "flatness",
    "circularity",
    "cylindricity",
    "profile_line",
    "profile_surface",
    "angularity",
    "perpendicularity",
    "parallelism",
    "position",
    "concentricity",
    "symmetry",
    "circular_runout",
    "total_runout",
]
DatumLabel = Annotated[str, Field(pattern=r"^[A-Z]{1,2}$")]


class DrawingGtolOp(StrictModel):
    op: Literal["drawing_gtol"]
    label: Label
    characteristic: GtolCharacteristic
    tolerance: Annotated[float, Field(gt=0, le=1000)]
    position: Point2
    sheet: Annotated[int, Field(strict=True, ge=1, le=100)] = 1
    datums: Annotated[list[DatumLabel], Field(max_length=3)] = Field(default_factory=list)
    diameter: bool = False
    attachment: DrawingEdgeAttachment | None = None

    @model_validator(mode="after")
    def validate_frame(self):
        if len(set(self.datums)) != len(self.datums):
            raise ValueError("Datum labels must be distinct and in precedence order")
        if self.characteristic in {"straightness", "flatness", "circularity", "cylindricity"}:
            if self.datums:
                raise ValueError("A form tolerance does not reference datums")
        if (
            self.characteristic
            in {
                "angularity",
                "perpendicularity",
                "parallelism",
                "concentricity",
                "symmetry",
                "circular_runout",
                "total_runout",
            }
            and not self.datums
        ):
            raise ValueError("This characteristic requires a datum reference")
        if self.diameter and self.characteristic not in {
            "position",
            "straightness",
            "angularity",
            "perpendicularity",
            "parallelism",
            "concentricity",
        }:
            raise ValueError("This characteristic does not use a diametrical tolerance zone")
        return self


class DrawingRoughnessOp(StrictModel):
    op: Literal["drawing_roughness"]
    label: Label
    ra_um: Annotated[float, Field(gt=0, le=10000)]
    process: Literal["unspecified", "material_removal_required", "material_removal_prohibited"] = (
        "unspecified"
    )
    position: Point2
    sheet: Annotated[int, Field(strict=True, ge=1, le=100)] = 1
    attachment: DrawingEdgeAttachment | None = None


class DrawingDeleteOp(StrictModel):
    op: Literal["drawing_delete"]
    kind: Literal["view", "note", "table", "dimension", "gtol", "roughness"]
    target: str | int

    @model_validator(mode="after")
    def dimension_label(self):
        if self.kind == "dimension" and not isinstance(self.target, str):
            raise ValueError("Use a dimension label to identify its source model")
        return self
