"""Sheet metal operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the wall, base flange, flange, bend, rip, unbend and
split-area entries together with the flange relief/miter models."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, field_validator, model_validator

from creo_mechdog import geometry_selectors
from creo_mechdog import sheetmetal as _sheetmetal
from creo_mechdog.flange_profile import FlangeProfile
from creo_mechdog.schema_base import Label, Positive, StrictModel
from creo_mechdog.schemas.entities import SketchRef


class SheetmetalWallOp(StrictModel):
    # DEV-051 T03 / BUG-032 contract: the first wall is one open straight line
    # of length L. `thickness` is the sheet thickness and becomes the in-plane
    # width of the thin section; `depth` is the extrusion distance along the
    # sketch normal. The native wall keeps volume = L x thickness x depth and
    # rejects sections it cannot drive (see creo_mechdog.sheetmetal).
    op: Literal["sheetmetal_wall"]
    label: Label
    sketch: SketchRef
    depth: Positive
    thickness: Positive
    direction: Literal["positive", "negative"] = "positive"


class SheetmetalPlanarWallOp(StrictModel):
    """FEAT-058: native rectangular unattached planar wall (the primary wall).

    Creo Toolkit builds the primary wall as the Fill feature carrying the
    sheetmetal branch (PRO_E_IS_UNATTACHED_WALL, PRO_E_BODY_USE=NEW,
    PRO_E_SMT_NEW_BODY_LINKED), not as a PRO_FEAT_WALL. It therefore needs a
    sheetmetal part, and the part must still be empty. `length` runs along the
    sketch u axis, `width` along v, and `thickness` is the sheet gauge along the
    signed sketch normal. The internal sketch is named `<label>_sk`.

    MCP-P10-04 (2026-12-05): `profile` builds the same first wall from a closed
    polygon in the sketch frame (u, v in mm) instead of a rectangle, so a plate
    with notches/tabs no longer needs a rectangular blank plus destructive cuts.
    The polygon is closed automatically; the final point must not repeat the
    first. `length`/`width` are then omitted. The receipt reports form='polygon'
    and the measured profile area.

    R10: `origin=[u0,v0]` moves the rectangle (or every profile point) to
    u0+u / v0+v in the sketch frame (mm) instead of starting at 0,0, so the first
    wall can be placed around a model origin. The named plane frame, its signed
    envelope and the growth direction do not change; a resize keeps the recorded
    origin. Polygon walls have no rectangle dimensions, so the in-place resize
    refuses them.
    """

    op: Literal["sheetmetal_planar_wall"]
    label: Label
    plane: Literal["XY", "XZ", "YZ"] | dict[str, Any] = "XY"
    length: Positive | None = Field(
        default=None,
        description="Rectangle length along the sketch u axis (mm); required unless profile is given",
    )
    width: Positive | None = Field(
        default=None,
        description="Rectangle width along the sketch v axis (mm); required unless profile is given",
    )
    profile: Annotated[list[list[float]], Field(min_length=3, max_length=200)] | None = Field(
        default=None,
        description=(
            "Closed polygon as [[u,v], ...] points in the sketch frame (mm), at least 3 and at "
            "most 200. The wall closes the polygon automatically; do not repeat the first point "
            "at the end. Mutually exclusive with length/width. Holes are not supported in this "
            "first version."
        ),
    )
    thickness: Positive
    direction: Literal["positive", "negative"] = "positive"
    origin: list[float] = Field(default_factory=lambda: [0.0, 0.0])

    @field_validator("profile", mode="before")
    @classmethod
    def profile_is_a_finite_closed_polygon(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, (list, tuple)) or not 3 <= len(value) <= 200:
            raise ValueError(
                "sheetmetal_planar_wall profile must be an array of 3 to 200 [u, v] points"
            )
        points: list[list[float]] = []
        for index, item in enumerate(value):
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise ValueError(f"sheetmetal_planar_wall profile[{index}] must be [u, v]")
            pair = []
            for component in item:
                if isinstance(component, bool) or not isinstance(component, (int, float)):
                    raise ValueError(
                        f"sheetmetal_planar_wall profile[{index}] components must be numbers"
                    )
                number = float(component)
                if not math.isfinite(number):
                    raise ValueError(
                        f"sheetmetal_planar_wall profile[{index}] components must be finite"
                    )
                if abs(number) > 1_000_000:
                    raise ValueError("sheetmetal_planar_wall profile is limited to +/-1000000 mm")
                pair.append(number)
            points.append(pair)
        for index, (a, b) in enumerate(zip(points, points[1:])):
            if math.dist(a, b) < 1e-8:
                raise ValueError(
                    f"sheetmetal_planar_wall profile points {index} and {index + 1} are identical"
                )
        if math.dist(points[0], points[-1]) < 1e-8:
            raise ValueError(
                "sheetmetal_planar_wall profile must omit the duplicated final point; "
                "the wall closes the polygon"
            )
        area = 0.0
        for index, (x1, y1) in enumerate(points):
            x2, y2 = points[(index + 1) % len(points)]
            area += x1 * y2 - x2 * y1
        if abs(area) / 2.0 <= 1e-9:
            raise ValueError(
                "sheetmetal_planar_wall profile encloses no area; supply a non-degenerate "
                "closed polygon"
            )
        return points

    @field_validator("origin", mode="before")
    @classmethod
    def origin_is_two_finite_mm(cls, value: Any) -> Any:
        # The origin is a sketch-local [u, v] pair in mm. A three-element point,
        # a bool (True is an int) or a NaN would reach the native frame as a
        # different request than the caller wrote.
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("sheetmetal_planar_wall origin must be [u0, v0] in mm")
        components = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise ValueError("sheetmetal_planar_wall origin components must be numbers")
            number = float(item)
            if not math.isfinite(number):
                raise ValueError("sheetmetal_planar_wall origin components must be finite")
            if abs(number) > 1_000_000:
                raise ValueError("sheetmetal_planar_wall origin is limited to +/-1000000 mm")
            components.append(number)
        return components

    @model_validator(mode="after")
    def label_leaves_room_for_sketch(self):
        # The internal driving sketch is a real Creo feature, so the wall label
        # has to leave room for the suffix instead of colliding with the native
        # 28-character feature-name limit.
        if len(self.label) > 25:
            raise ValueError("sheetmetal_planar_wall label must be at most 25 characters")
        if self.profile is None:
            if self.length is None or self.width is None:
                raise ValueError(
                    "sheetmetal_planar_wall needs either length and width for a rectangle or "
                    "profile for a closed polygon"
                )
        elif self.length is not None or self.width is not None:
            raise ValueError(
                "sheetmetal_planar_wall accepts either profile or length/width, not both"
            )
        if not isinstance(self.plane, str) and any(abs(value) > 0 for value in self.origin):
            # A dictionary plane already carries its own world-coordinate origin;
            # combining it with a sketch-local [u0, v0] would be ambiguous.
            raise ValueError(
                "sheetmetal_planar_wall origin is a sketch-local offset on XY/XZ/YZ; "
                "a dictionary plane carries its own origin"
            )
        return self


class SheetmetalAttachedWallOp(StrictModel):
    """MCP-P10-03 direct fix: add a planar wall (pad/boss) into an existing body.

    Creo's Fill tree used for the first wall also documents the selected-body
    branch (ProFlatSrf.h Table 4): ``PRO_E_BODY_USE=PRO_BODY_USE_SELECTED`` plus
    ``PRO_E_BODY_SELECT`` adds the unattached wall's material to one existing
    body instead of creating a new body. This operation exposes exactly that
    branch, so a formed sheetmetal part can receive the P10 5.5 x 6.35 x 2
    backfill boss without a solid extrude or a second body.

    The wall uses the part's own sheet gauge: ``thickness`` is checked against
    the measured gauge and no ``SMT_THICKNESS`` change is written, because a
    second wall must not silently re-gauge the whole part. ``body_id`` selects
    the target from creo_inspect_model bodies[]; when omitted the part must
    carry exactly one sheetmetal material body. ``length`` runs along the sketch
    u axis, ``width`` along v and the gauge grows along the signed normal.
    """

    op: Literal["sheetmetal_attached_wall"]
    label: Label
    length: Positive | None = None
    width: Positive | None = None
    profile: list[list[float]] | None = Field(
        default=None,
        description=(
            "FEAT-125 (MCP-12): optional closed polygon [[u, v], ...] in sketch coordinates "
            "(3..200 vertices, without repeating the first vertex) for non-rectangular formed-state "
            "pads. Mutually exclusive with length/width."
        ),
    )
    thickness: Positive
    plane: Literal["XY", "XZ", "YZ"] | dict[str, Any] = "XY"
    direction: Literal["positive", "negative"] = "positive"
    origin: list[float] = Field(default_factory=lambda: [0.0, 0.0])
    body_id: Annotated[
        int | None,
        Field(
            default=None,
            description=(
                "Optional exact sheetmetal body ID from creo_inspect_model bodies[]. "
                "When omitted, exactly one sheetmetal body must carry material."
            ),
        ),
    ]

    @field_validator("profile", mode="before")
    @classmethod
    def profile_is_closed_polygon(cls, value: Any) -> Any:
        return SheetmetalPlanarWallOp.profile_is_a_finite_closed_polygon(value)

    @field_validator("origin", mode="before")
    @classmethod
    def origin_is_two_finite_mm(cls, value: Any) -> Any:
        return SheetmetalPlanarWallOp.origin_is_two_finite_mm(value)

    @field_validator("body_id", mode="before")
    @classmethod
    def valid_body_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool) or type(value) is not int or value == 0:
            raise ValueError(
                "sheetmetal_attached_wall body_id must be a non-zero integer from "
                "creo_inspect_model bodies[]"
            )
        if not -2147483648 <= value <= 2147483647:
            raise ValueError("sheetmetal_attached_wall body_id must be a 32-bit integer")
        return value

    @model_validator(mode="after")
    def label_leaves_room_for_sketch(self):
        if len(self.label) > 25:
            raise ValueError("sheetmetal_attached_wall label must be at most 25 characters")
        if self.profile is None:
            if self.length is None or self.width is None:
                raise ValueError(
                    "sheetmetal_attached_wall needs either length and width for a rectangle or "
                    "profile for a closed polygon"
                )
        elif self.length is not None or self.width is not None:
            raise ValueError(
                "sheetmetal_attached_wall accepts either profile or length/width, not both"
            )
        if not isinstance(self.plane, str) and any(abs(value) > 0 for value in self.origin):
            raise ValueError(
                "sheetmetal_attached_wall origin is a sketch-local offset on XY/XZ/YZ; "
                "a dictionary plane carries its own origin"
            )
        return self


class SheetmetalBaseFlangeOp(StrictModel):
    """DEV-089 T3: open-polyline base flange composed from two native features.

    The chain is built as a rectangular planar wall (`<label>`, first leg) plus
    a 90 degree flange on that wall's free end edge (`<label>_leg2`, second
    leg). It is deliberately not one base-flange feature: the job result lists
    `composed_features` and both features stay addressable by label.

    Default contract, measured on Creo 12.4.0.0 (2026-11-15):
    - the sheet is thickened one-sided along +normal (the wall spans
      0..thickness) and the flange grows on the opposite side of the plate;
    - `second_leg_mm` is the free leg measured from the plate's outer face, so
      the native flange height is `second_leg + thickness`;
    - the envelope is `first_leg x width x (second_leg + thickness)`, and the
      volume bound is `creo_mechdog.sheetmetal.base_flange_expected_volume`;
    - `width` runs along the sketch v axis: XY -> +Y, XZ -> +Z, YZ -> +Z. The
      job receipt's `width_direction_world` is the measured axis and
      `expected_width_direction_world` only asserts it; neither rotates the
      rectangle (BUG-129, docs/REFERENCE_SYNTAX.md);
    A dictionary plane can set the sketch frame and thus align width with model X.
    `direction` selects the initial wall gauge side of that frame. `flip_thickness`
    extends the flange gauge past the wall end, independently of the initial side.
    The composition uses exactly two perpendicular lines. The drawn
      coordinates contribute their lengths only; `origin` shifts the whole
      rectangle in the sketch frame like `sheetmetal_planar_wall`.
    """

    op: Literal["sheetmetal_base_flange"]
    label: Label
    plane: Literal["XY", "XZ", "YZ"] | dict[str, Any] = "XY"
    section: list[dict[str, Any]]
    width: Positive
    thickness: Positive
    direction: Literal["positive", "negative"] = "positive"
    flip_thickness: StrictBool = False
    radius: Positive = 1.0
    k_factor: Annotated[float, Field(gt=0, le=1)] = 0.5
    origin: list[float] = Field(default_factory=lambda: [0.0, 0.0])
    # BUG-129: an expectation, never a rotation control. The width direction is
    # still decided by the requested plane's native frame (the receipt reports
    # the measured world direction); this field only lets the caller say which
    # world direction the width must end up on and have the job refuse a mismatch.
    expected_width_direction_world: list[float] | None = None
    width_direction_tolerance_deg: Annotated[float, Field(gt=0, le=90)] = 0.5

    @field_validator("origin", mode="before")
    @classmethod
    def origin_is_two_finite_mm(cls, value: Any) -> Any:
        # Same [u0, v0] rule as the planar wall; one definition only.
        return SheetmetalPlanarWallOp.origin_is_two_finite_mm(value)

    @field_validator("width_direction_tolerance_deg", mode="before")
    @classmethod
    def tolerance_is_not_a_boolean(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("width_direction_tolerance_deg must be a number of degrees")
        return value

    @field_validator("expected_width_direction_world", mode="before")
    @classmethod
    def width_direction_is_a_unit_vector(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise ValueError("expected_width_direction_world must be [x, y, z]")
        direction = []
        for index, item in enumerate(value):
            if isinstance(item, bool) or type(item) not in (int, float):
                raise ValueError(f"expected_width_direction_world[{index}] must be a finite number")
            number = float(item)
            if not math.isfinite(number):
                raise ValueError(f"expected_width_direction_world[{index}] must be finite")
            direction.append(number)
        length = math.sqrt(sum(component * component for component in direction))
        if abs(length - 1.0) > 1e-6:
            raise ValueError(
                "expected_width_direction_world must be a unit vector (length 1 within 1e-6); "
                f"got length {length!r}. This field is an assertion, not a way to rotate the "
                "first wall; choose the plane for the actual orientation."
            )
        return direction

    @model_validator(mode="after")
    def composed_names_fit_and_chain_is_admissible(self):
        # The wall also creates <label>_sk and the flange becomes <label>_leg2,
        # so the label has to leave room for both suffixes.
        if len(self.label) > 22:
            raise ValueError("sheetmetal_base_flange label must be at most 22 characters")
        if not isinstance(self.plane, str) and any(abs(value) > 0 for value in self.origin):
            raise ValueError(
                "sheetmetal_base_flange origin is a sketch-local offset on XY/XZ/YZ; "
                "a dictionary plane carries its own origin"
            )
        _sheetmetal.base_flange_geometry(self.section)
        return self


class SheetmetalPlanarWallResizeOp(StrictModel):
    """FEAT-058: resize the rectangular planar wall in place.

    The resize drives the wall's own sketch coordinate dimensions, so the wall
    feature id and its thickness stay untouched. Downstream features and
    unsupported frames are refused instead of being silently rebuilt.
    """

    op: Literal["resize_sheetmetal_planar_wall"]
    feature: Label
    length: Positive
    width: Positive


class FlangeRelief(StrictModel):
    # DEV-051 T11 / FEAT-014. Creo 12.4 exposes one relief compound per bend end
    # (ProSmtFlangeWall.h: PRO_E_SMT_BEND_RELIEF_SIDE1/SIDE2) with the types
    # PRO_BEND_RLF_NONE/RIP/STRETCH/RECTANGULAR/OBROUND/PARAM. Only "none" (the
    # pre-T11 tree) and "rectangular" with an explicit blind width and depth are
    # admitted: width and depth stay absolute model units, are never derived from
    # the sheet thickness, and no corner rule is guessed from the edge geometry.
    # This is bend-end relief, not corner relief or a miter: it is not proven to
    # resolve corner overlap, and the adjacent_bend_ends guard still refuses such
    # a flange when this relief is supplied.
    # Rip/stretch/obround/param, corner relief, miter cuts and edge rips remain
    # unsupported and are rejected instead of being silently replaced by "none".
    type: Literal["none", "rip", "stretch", "rectangular", "obround"] = "none"
    ends: Literal["both", "side1", "side2"] = "both"
    width: Annotated[float, Field(gt=0, le=100000)] | None = None
    depth: Annotated[float, Field(ge=0, le=100000)] | None = None

    @field_validator("width", "depth", mode="before")
    @classmethod
    def numeric_dimension(cls, value: Any) -> Any:
        # bool is an int in Python; accepting True as a 1 mm notch would be a
        # silent reinterpretation instead of a rejected request.
        if isinstance(value, bool):
            raise ValueError("relief width and depth are numbers of model units, not booleans")
        return value

    @model_validator(mode="after")
    def relief_valid(self):
        if self.type == "none":
            if self.width is not None or self.depth is not None:
                raise ValueError(
                    "relief type none takes no width or depth; omit them or use rectangular/obround"
                )
            if self.ends != "both":
                raise ValueError(
                    "relief type none has no ends to select; ends applies to rip/stretch/rectangular/obround"
                )
        elif self.type in ("rip", "stretch"):
            if self.width is not None or self.depth is not None:
                raise ValueError(
                    f"relief type {self.type} takes no width or depth; omit them or use rectangular/obround"
                )
        elif self.width is None or self.depth is None:
            raise ValueError(
                f"relief type {self.type} requires width (>0) and depth (>=0) in model units"
            )
        return self


class FlangeCornerRelief(StrictModel):
    """FEAT-119: native PRO_E_SMT_CORNER_RELIEF on sheetmetal_flange."""

    type: Literal["none", "v_notch", "circular", "rectangular", "obround", "square", "normal"] = (
        "circular"
    )
    width: Positive | None = None
    depth: Positive | None = None

    @field_validator("width", "depth", mode="before")
    @classmethod
    def no_bool_dims(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("corner_relief width and depth must be positive numbers, not booleans")
        return value


class FlangeMiterCuts(StrictModel):
    # FEAT-014 2026-11-06. The native miter-cut section of the same flange feature
    # (ProSmtFlangeWall.h: PRO_E_SMT_MTR_CUTS), GAP width and offset in model
    # units. A flange whose attachment-edge ends abut existing bends must carry
    # this request to pass the adjacent_bend_ends guard; without it the guard
    # keeps refusing before creation. The live geometry meaning of the gap is
    # measured by the box driver - this request alone claims no cut amount.
    width: Annotated[float, Field(gt=0, le=100000)]
    offset: Annotated[float, Field(ge=0, le=100000)] | None = None

    @field_validator("width", "offset", mode="before")
    @classmethod
    def numeric_dimension(cls, value: Any) -> Any:
        # bool is an int in Python; accepting True as a 1 mm gap would be a
        # silent reinterpretation instead of a rejected request.
        if isinstance(value, bool):
            raise ValueError("miter_cuts width and offset are numbers of model units, not booleans")
        return value

    @model_validator(mode="after")
    def miter_valid(self):
        if self.offset is None:
            self.offset = self.width
        return self


class SheetmetalFlangeOp(StrictModel):
    op: Literal["sheetmetal_flange"]
    label: Label
    # R09/R10: the plan path is operations[i].edge. Two shapes reach the native
    # resolver: a bare current-geometry edge id {kind:'edge',id:N}, or the two
    # straight-edge endpoints in millimetres {kind:'edge_geometry',endpoints_mm:
    # [[x,y,z],[x,y,z]],tolerance_mm:1e-6}. The geometry form is what makes a
    # plan survive a rebuild that renumbers edges; the native side re-queries the
    # model for every operation and requires exactly one match.
    edge: dict[str, Any] = Field(
        description=(
            "Edge reference for operations[i].edge: {kind:'edge',id:N} with the "
            "current edge id from creo_inspect_model, or "
            "{kind:'edge_geometry',endpoints_mm:[[x,y,z],[x,y,z]],"
            "tolerance_mm:1e-6} matching exactly one straight model edge"
        )
    )
    height: Positive = Field(
        description=(
            "Total flange depth in mm measured from the parent wall's outer reference face to "
            "the flange free edge (including the bend zone; e.g., Z=0 plate face to Z=-6.35 "
            "free edge uses height=6.35)."
        )
    )
    angle: Annotated[float, Field(ge=0, le=180)] = 90
    radius: Positive = 1
    flip: bool = Field(
        default=False,
        description="Flip the flange fold direction (up vs down relative to the attachment face).",
    )
    flip_thickness: StrictBool = Field(
        default=False,
        description=(
            "Flip PRO_E_SMT_WALL_THICKNESS_FLIP (which side of the flange profile receives the "
            "sheet thickness)."
        ),
    )
    bend_position: Literal[
        "profile_on_edge", "bend_outside", "offset_bend_apex", "offset_bend_start"
    ] = Field(
        default="profile_on_edge",
        description=(
            "FEAT-125 (MCP-1): native ProBendPosition (PRO_E_SMT_WALL_HEIGHT_TYPE). "
            "'profile_on_edge' (default, PRO_BEND_POSITION_PROF_ON_EDGE) places the flange "
            "profile on the attachment edge; 'bend_outside' (PRO_BEND_POSITION_BEND_OUTSIDE) "
            "appends the bend outside the attachment edge without widening the blank; "
            "'offset_bend_apex' / 'offset_bend_start' offset the bend by bend_position_offset_mm."
        ),
    )
    bend_position_offset_mm: Annotated[float, Field(ge=-100000, le=100000)] | None = Field(
        default=None,
        description=(
            "Signed offset in mm required when bend_position is 'offset_bend_apex' or "
            "'offset_bend_start'; forbidden otherwise."
        ),
    )
    bend_position_offset_follows_thickness: bool = Field(
        default=False,
        description=(
            "FEAT-270: bind the bend_position offset dimension to the part parameter "
            "SMT_THICKNESS with a native relation so editing the wall thickness moves the "
            "bend with it (a CrossCAD-IR material_outside flange). Requires "
            "bend_position 'offset_bend_apex'/'offset_bend_start' and an offset equal to the "
            "current sheet thickness; the receipt reports bend_position_offset_binding."
        ),
    )
    y_factor: Annotated[float, Field(gt=0, le=1)] = 0.5
    relief: FlangeRelief | None = Field(
        default=None,
        description=(
            "Optional bend-end relief (FlangeRelief): {type:'none'|'rip'|'stretch'|'rectangular'|"
            "'obround', ends:'both'|'side1'|'side2', width?:>0 mm, depth?:>=0 mm}. "
            "Pass {type:'none'} to explicitly disable relief (and set auto_relief=false to skip "
            "automatic rip rebuild)."
        ),
    )
    # FEAT-014: optional native miter cuts on the same flange feature. An explicit
    # request is the only way a wall whose attachment-edge ends abut existing
    # bends passes the adjacent_bend_ends guard; omitting it keeps the previous
    # refusal exactly. relief and miter_cuts are orthogonal and may be combined.
    miter_cuts: FlangeMiterCuts | None = Field(
        default=None,
        description=(
            "Optional native miter cuts (FlangeMiterCuts): {width:>0 mm, offset?:>=0 mm "
            "(defaults to width)}. Omit miter_cuts (or pass null) when not abutting existing "
            "bends; required to pass adjacent_bend_ends guard when ends meet existing bends."
        ),
    )
    corner_relief: FlangeCornerRelief | None = Field(
        default=None,
        description=(
            "Optional corner relief (FlangeCornerRelief): {type:'none'|'v_notch'|'circular'|"
            "'rectangular'|'obround'|'square'|'normal', width?:>0 mm, depth?:>0 mm}. "
            "Pass {type:'none'} to disable corner relief."
        ),
    )
    # DEV-051 T05 third-wall contrast: shorten the wall at both chain ends by this
    # absolute model-unit length (both depth sides become blind with this offset).
    # Omitting it keeps the previous full-edge tree. Whether Creo measures the blind
    # offset as a setback from each chain end or a length from the section is a live
    # measurement; the T05 driver probes that on a free wall before the trimmed
    # third wall, so no geometric claim is made from this field alone.
    end_trim_mm: Annotated[float, Field(gt=0, le=100000)] | None = None
    reject_adjacent_material_loss: StrictBool = Field(
        default=False,
        description=(
            "MCP-P10-01: the flange receipt always measures the material envelope before/after "
            "and reports an axis that shrank beyond radius + sheet thickness as "
            "adjacent_material_loss. Set this true to fail and roll back the flange when that "
            "happens, instead of only reporting it. The default auto_relief already prevents "
            "that loss on the verified local-edge case; this flag remains the hard gate for "
            "shapes where the relief cannot help."
        ),
    )
    auto_relief: StrictBool = Field(
        default=True,
        description=(
            "MCP-P10-01 direct fix: when relief is omitted, build the pre-fix no-relief tree "
            "first and keep it if the adjacent-material receipt finds no loss. Only a measured "
            "loss (the P10 notch-bottom flange) makes the executor delete that feature and "
            "rebuild once with the native bend-end rip relief {type:'rip', ends:'both'}; live "
            "2026-12-05 that kept the adjacent same-side strip (envelope 44.65 x 41 x 30). "
            "The lazy order matters: always-on rip changed P08 lip volume/surface by ~0.02 %, "
            "so the verified free shapes keep their byte-identical tree. Set false to disable "
            "the rebuild, or pass an explicit relief to override it."
        ),
    )

    @field_validator("end_trim_mm", mode="before")
    @classmethod
    def trim_is_a_number(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("end_trim_mm is a length in model units, not a boolean")
        return value

    @field_validator("bend_position_offset_mm", mode="before")
    @classmethod
    def bend_position_offset_is_a_number(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("bend_position_offset_mm is a length in model units, not a boolean")
        return value

    @model_validator(mode="after")
    def bend_position_offset_matches_mode(self):
        needs_offset = self.bend_position in ("offset_bend_apex", "offset_bend_start")
        if needs_offset and self.bend_position_offset_mm is None:
            raise ValueError(
                f"sheetmetal_flange bend_position={self.bend_position!r} requires "
                "bend_position_offset_mm"
            )
        if not needs_offset and self.bend_position_offset_mm is not None:
            raise ValueError(
                "sheetmetal_flange bend_position_offset_mm is only valid with "
                "bend_position='offset_bend_apex' or 'offset_bend_start'"
            )
        if self.bend_position_offset_follows_thickness and not needs_offset:
            raise ValueError(
                "sheetmetal_flange bend_position_offset_follows_thickness requires "
                "bend_position='offset_bend_apex' or 'offset_bend_start'"
            )
        return self

    @field_validator("edge", mode="before")
    @classmethod
    def edge_is_a_current_reference(cls, value: Any) -> Any:
        if (
            isinstance(value, dict)
            and value.get("kind") == geometry_selectors.GEOMETRY_SELECTOR_KIND
        ):
            normalized = geometry_selectors.validate_geometry_selector(value, "edge")
            if normalized["target"] != "edge":
                raise ValueError("sheetmetal_flange geometry_selector must target an edge")
            return normalized
        if not isinstance(value, dict) or value.get("kind") not in {"edge", "edge_geometry"}:
            raise ValueError(
                "sheetmetal_flange edge must be {kind:'edge',id:N} or "
                "{kind:'edge_geometry',endpoints_mm:[[x,y,z],[x,y,z]],tolerance_mm:1e-6}"
            )
        if value["kind"] == "edge":
            if set(value) != {"kind", "id"}:
                raise ValueError("edge {kind:'edge'} accepts exactly kind and id")
            edge_id = value.get("id")
            if (
                isinstance(edge_id, bool)
                or not isinstance(edge_id, int)
                or not 0 <= edge_id < 2**31
            ):
                raise ValueError(
                    "edge {kind:'edge'} id must be the nonnegative 32-bit integer from "
                    "creo_inspect_model"
                )
            return value
        extra = set(value) - {"kind", "endpoints_mm", "tolerance_mm"}
        if extra:
            raise ValueError(
                "edge_geometry accepts endpoints_mm and tolerance_mm only; the length unit "
                f"comes from the model, not from {sorted(extra)}"
            )
        endpoints = value.get("endpoints_mm")
        if not isinstance(endpoints, list) or len(endpoints) != 2:
            raise ValueError("edge_geometry endpoints_mm must be two [x,y,z] points")
        for point in endpoints:
            if not isinstance(point, list) or len(point) != 3:
                raise ValueError("edge_geometry endpoints_mm must be two [x,y,z] points")
            for coordinate in point:
                if (
                    isinstance(coordinate, bool)
                    or not isinstance(coordinate, (int, float))
                    or not math.isfinite(coordinate)
                ):
                    raise ValueError(
                        "edge_geometry endpoints_mm coordinates must be finite numbers"
                    )
        if math.dist(endpoints[0], endpoints[1]) <= 0:
            raise ValueError("edge_geometry endpoints_mm must describe a non-degenerate edge")
        tolerance = value.get("tolerance_mm", 1e-6)
        if (
            isinstance(tolerance, bool)
            or not isinstance(tolerance, (int, float))
            or not math.isfinite(tolerance)
            or not 1e-9 <= tolerance <= 1000
        ):
            raise ValueError("edge_geometry tolerance_mm must be between 1e-9 and 1000")
        return {
            "kind": "edge_geometry",
            "endpoints_mm": [[float(coordinate) for coordinate in point] for point in endpoints],
            "tolerance_mm": float(tolerance),
        }


class SheetmetalFlangeProfileOp(StrictModel):
    """DEV-078 gated multi-entity profile; no height/angle reinterpretation."""

    op: Literal["sheetmetal_flange_profile"]
    label: Label
    edge: dict[str, Any]
    profile: FlangeProfile
    radius: Positive = 1
    flip: StrictBool = False
    y_factor: Annotated[float, Field(gt=0, le=1)] = 0.5
    relief: FlangeRelief | None = None
    miter_cuts: FlangeMiterCuts | None = None
    corner_relief: FlangeCornerRelief | None = None
    end_trim_mm: Annotated[float, Field(gt=0, le=100000)] | None = None
    auto_relief: StrictBool = True

    @field_validator("edge", mode="before")
    @classmethod
    def current_edge(cls, value: Any) -> Any:
        return SheetmetalFlangeOp.edge_is_a_current_reference(value)

    @field_validator("radius", "y_factor", "end_trim_mm", mode="before")
    @classmethod
    def strict_dimensions(cls, value: Any) -> Any:
        if value is not None and (
            type(value) not in (int, float)
            or not -100000 <= value <= 100000
            or not math.isfinite(value)
        ):
            raise ValueError("profile flange dimensions require finite numbers, not bool or text")
        return value

    @field_validator("relief", "miter_cuts", mode="before")
    @classmethod
    def strict_nested_dimensions(cls, value: Any) -> Any:
        if isinstance(value, dict):
            for key in ("width", "depth", "offset"):
                if key in value and (
                    type(value[key]) not in (int, float)
                    or not -100000 <= value[key] <= 100000
                    or not math.isfinite(value[key])
                ):
                    raise ValueError(
                        "profile flange relief/miter dimensions require finite numbers"
                    )
        return value

    @model_validator(mode="after")
    def line_profile_is_the_verified_subset(self):
        # 2026-12-04 live: a two-line L section (10 mm leg + 10 mm lip) created,
        # saved/reloaded and flattened on Creo 10. A tangent line+arc section was
        # probed on the same day: it created and flattened, but its envelope
        # (x=205, z=11 for a nominal 10 x 5 quarter arc) did not match the
        # requested section, so arc/hem/joggle geometry stays unverified and is
        # refused here instead of being exposed by an ungated operation.
        arcs = [entity.name for entity in self.profile.entities if entity.type == "arc"]
        if arcs:
            raise ValueError(
                "sheetmetal_flange_profile live verification covers line-only sections; "
                f"arc entities are not verified ({', '.join(arcs)}). Use lines"
            )
        return self


class SheetmetalUnbendOp(StrictModel):
    op: Literal["sheetmetal_unbend", "sheetmetal_flat_pattern", "sheetmetal_bend_back"]
    label: Label
    fixed_surface: dict[str, Any]
    references: list[dict[str, Any]] = []


class SheetmetalBendOp(StrictModel):
    """FEAT-119: the sketched bend (Creo "Bend", PRO_FEAT_BEND).

    The 2026-12-04 TXT feedback (5.1) named this as the core blocker: the arm is
    drawn flat and then bent along a line, which ``sheetmetal_flange`` cannot
    express because it needs a free edge.

    The bend line has two documented native forms (ProSmtBend.h):

    * ``sketch`` (+ optional ``surface``) - a sketch feature on the wall face
      that contains the bend line. The sketch's straight curve is handed to the
      native curve form; the sketch must come from an earlier, already saved job
      because Creo 10 regenerates a bend over a same-job sketch as unregenerated;
    * ``curves`` - one straight model curve chain used as the bend line
      (``PRO_SMT_BEND_LINE_CURVE``).

    The SDK's ``PRO_SMT_BEND_LINE_SKETCH`` form (``PRO_E_SEC_USE_SKETCH``) was
    refused by Creo 10 with ``ProFeatureWithoptionsCreate=-1`` and an empty
    element error list on every live variant, so the sketch route is delivered
    through the curve form instead.

    ``fixed_side`` / ``bend_location`` / ``direction`` are the native
    ``ProBendSide`` enum (``one``/``two``). The SDK does not name the physical
    side - it depends on the bend line's direction on the reference surface - so
    the receipt echoes the requested values and publishes the measured pre/post
    material envelope plus its per-axis ``growth_mm``. A caller asserts the fold
    side from that growth instead of running a second inspection.
    """

    op: Literal["sheetmetal_bend"]
    label: Label
    sketch: SketchRef | None = None
    surface: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional wall face the bend line was drawn on, e.g. {kind:'surface', id:N}. "
            "The native curve form validates it when given but does not require it; a "
            "non-surface selection is refused before any feature exists."
        ),
    )
    curves: list[dict[str, Any]] | None = Field(
        default=None,
        description=(
            "Bend line as one straight model curve chain, e.g. "
            "[{kind:'curve', id:N}] from the sketch's entity curve ids. Mutually "
            "exclusive with sketch/surface. Creo 10 accepted one straight line; two "
            "disjoint lines in one sketch failed with ProFeatureWithoptionsCreate=-1 "
            "(2026-12-04 probe), so split multiple bend lines into separate bend features."
        ),
    )
    angle_deg: Annotated[float, Field(gt=0, lt=180)]
    radius: Positive
    angle_type: Literal["internal", "external"] = "external"
    radius_side: Literal["inside", "outside"] = "inside"
    fixed_side: Literal["one", "two"] = "one"
    bend_location: Literal["one", "two", "both"] = "one"
    direction: Literal["one", "two"] = "one"
    y_factor: Annotated[float, Field(gt=0, le=1)] = 0.5
    #: FEAT-119 / 5.1 "让空": bend-end relief, reusing the flange relief contract.
    #: Only the rectangular notch with an explicit blind width and depth is
    #: admitted; rip/stretch/obround/param, corner relief and edge rips stay
    #: refused instead of being silently replaced by "none".
    relief: FlangeRelief | None = None
    #: MCP-P10-02 direct fix. Creo's Bend cannot fold a local line whose sheet is
    #: still connected around both ends (it regenerates unregenerated, and no
    #: relief/save variant changes that on Creo 10). When the line actually lies
    #: on a free model edge, the correct geometry is a flange on that edge.
    #: Setting ``height`` asks the executor to use that route in one call: it
    #: reads the single straight bend-line curve, matches its two endpoints to
    #: exactly one current model edge, and creates the flange instead of a Bend.
    #: Omitting ``height`` keeps the previous Bend behaviour.
    height: Positive | None = Field(
        default=None,
        description=(
            "MCP-P10-02: flange height in mm for the local-edge route. When set, the bend "
            "line must be exactly one straight curve whose endpoints match exactly one "
            "current model edge; the executor creates a flange on that edge with this height "
            "and the same angle/radius instead of a Bend. This is the verified route for the "
            "P10 ear; leave it unset for an internal bend line."
        ),
    )
    fallback_flip: StrictBool = Field(
        default=False,
        description=(
            "MCP-P10-02: flange flip for the height route (section extension relative to "
            "the attachment face), used only when height is set. The P10 ear uses false."
        ),
    )
    fallback_tolerance_mm: Annotated[float, Field(ge=1e-9, le=1)] = 1e-3
    dry_run: StrictBool = Field(
        default=False,
        description=(
            "FEAT-125 (MCP-10): when true, creates the bend in session, measures bend_effect "
            "(before/after bbox, fold_direction_world, bend_allowance_mm), and immediately "
            "deletes the temporary feature so the caller can confirm fixed_side/direction "
            "without polluting the model."
        ),
    )

    @field_validator("fallback_tolerance_mm", mode="before")
    @classmethod
    def fallback_tolerance_is_a_number(cls, value: Any) -> Any:
        if isinstance(value, bool) or type(value) not in (int, float):
            raise ValueError("fallback_tolerance_mm is a length in millimetres, not a boolean")
        return value

    @field_validator("angle_deg", mode="before")
    @classmethod
    def angle_is_a_number(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("angle_deg is an angle in degrees, not a boolean")
        return value

    @field_validator("curves", mode="before")
    @classmethod
    def curves_is_a_list(cls, value: Any) -> Any:
        if value is None:
            return value
        if not isinstance(value, list) or not value:
            raise ValueError("curves must be a non-empty array of curve references")
        for item in value:
            if not isinstance(item, dict) or not isinstance(item.get("kind"), str):
                raise ValueError("curves entries require {kind:...} references")
        return value

    @model_validator(mode="after")
    def one_bend_line_route(self):
        if self.curves is not None:
            if self.sketch is not None or self.surface is not None:
                raise ValueError("sheetmetal_bend takes either curves or sketch, not both")
            return self
        if self.sketch is None:
            raise ValueError(
                "sheetmetal_bend requires curves (a curve chain bend line) or sketch (a "
                "sketch feature on the wall face containing the bend line)"
            )
        return self


class SheetmetalRipOp(StrictModel):
    """FEAT-119: the regular rip (Creo "Regular Rip", PRO_FEAT_RIP).

    Gap 5.1 relief: Creo's Bend rotates every connected side of the bend line
    instead of only the drawn span. A regular rip tears the sheet metal along a
    sketch section. Live 2026-12-04 (Creo 10): the section must reach a sheet
    edge at both ends, and a bend on the torn line regenerates unregenerated,
    so a rip is relief rather than a local-bend precursor (see
    ``sheetmetal_split_area`` for the area-split route).

    The documented element tree (ProSmtRegularRip.h) takes a sketch section
    (``PRO_E_STD_SECTION`` + ``PRO_E_SEC_USE_SKETCH``), the projection normal
    (green/driven surface or white/offset surface), the projection side
    (``ProSmtProjDir`` one/two; ``both`` regenerated unregenerated on Creo 10)
    and the material side (``ProSketchRipMatSide`` one/two), plus one selected
    body. The sketch must already be saved: like the bend, Creo 10 regenerates a
    same-job section as unregenerated, so the executor refuses it by name.
    """

    op: Literal["sheetmetal_rip"]
    label: Label
    sketch: SketchRef = Field(
        description=(
            "Existing saved sketch feature whose section is the rip line, e.g. 'rip_line'. "
            "Submit the sketch in its own job (Creo 10 regenerates a same-job section as "
            "unregenerated) and name it here in the following rip job."
        )
    )
    normal_dir: Literal["green", "white"] = Field(
        default="green",
        description=(
            "Projection normal (ProSmtCutNormDir): green = normal to the driven surface "
            "(PRO_SMT_CUT_DRVSIDE_GREEN), white = normal to the offset surface "
            "(PRO_SMT_CUT_DRVSIDE_WHITE)."
        ),
    )
    projection: Literal["one", "two"] = Field(
        default="one",
        description=(
            "Projection side (ProSmtProjDir): one or two. 'both' is refused: the Creo 10 "
            "2026-12-04 probe created the rip with projection='both' but regenerated it "
            "unregenerated (status 6), while 'one' regenerated on the same section."
        ),
    )
    material_side: Literal["one", "two"] = Field(
        default="one",
        description="Rip material direction (ProSketchRipMatSide): one or the opposite two.",
    )
    body: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional single sheetmetal body reference, e.g. {kind:'body', id:N}. Omit to "
            "select the current default body; the element tree requires exactly one selected body."
        ),
    )


class SheetmetalSplitAreaOp(StrictModel):
    """FEAT-119: sheet metal split area (Creo "Split Area", PRO_FEAT_DEFORM_AREA).

    The documented tree (ProSmtSplitArea.h) is a closed/sketch section, the
    projection normal (``ProSmtCutNormDir``), the projection side
    (``ProSmtProjDir`` one/two/both), the area direction
    (``ProSplitAreaMatSide`` one/two) and exactly one selected body. Unlike the
    regular rip, the split area is Creo's route for dividing one wall into
    separate areas, which is the remaining candidate for a local bend on the
    2026-12-04 P08 central strip. The sketch must already be saved (Creo 10
    regenerates a same-job section as unregenerated).
    """

    op: Literal["sheetmetal_split_area"]
    label: Label
    sketch: SketchRef = Field(
        description=(
            "Existing saved sketch feature whose section splits the wall area. Submit the "
            "sketch in its own job and name it here in the following split-area job."
        )
    )
    normal_dir: Literal["green", "white"] = Field(
        default="green",
        description=(
            "Projection normal (ProSmtCutNormDir): green = driven surface, white = offset surface."
        ),
    )
    projection: Literal["one", "two", "both"] = Field(
        default="both",
        description="Projection side (ProSmtProjDir): one, two or both.",
    )
    material_side: Literal["one", "two"] = Field(
        default="one",
        description="Area direction (ProSplitAreaMatSide): one or the opposite two.",
    )
    body: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional single body reference, e.g. {kind:'body', id:N}. Omit to select the "
            "current default body; the element tree requires exactly one selected body."
        ),
    )
