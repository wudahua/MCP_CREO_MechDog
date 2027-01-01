"""Sketch and airfoil operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the sketch creation/update entries, the airfoil
profile models and the shared weld/reseat policy text they publish.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from creo_mechdog.geometry_deviation import (
    entity_input_lengths,
    input_precision_tolerance_mm,
    validate_tolerance_mm,
)
from creo_mechdog.schema_base import Label, Point2, Positive, StrictModel
from creo_mechdog.schemas.entities import BSpline, Entity, SketchConstraint, SketchDimension

#: BUG-222: the weld policy and its bound are coupled. Both tool schemas carry
#: the same text so a client learns the dependency from tools/list instead of
#: from a refused plan (the create and the update entry share one definition).
ENDPOINT_POLICY_DESCRIPTION = (
    "Endpoint gap policy of this profile: 'report' (default) only records the pairing "
    "evidence; 'reject' refuses a profile whose endpoints could be welded; 'weld' lets the "
    "native side close sub-tolerance gaps (uses max_endpoint_move_mm, defaulting to a "
    "conservative 0.01 mm when omitted). snap_endpoints=true is the Python-side alternative "
    "that rewrites the endpoint pairs before dispatch."
)
MAX_ENDPOINT_MOVE_DESCRIPTION = (
    "Upper bound in mm for the per-endpoint move of a welded or snapped pair (the native "
    "side moves each welded endpoint by half the gap). Defaults to 0.01 mm with "
    "endpoint_policy='weld' when omitted; with snap_endpoints=true it bounds the rewrite "
    "and defaults to closure_tolerance_mm when omitted. Typical 0.01-0.05 mm for arc/line "
    "profiles whose endpoints were rounded to a few decimals."
)


#: BUG-242/#4: an explicit, bounded correction for arcs whose shared endpoints
#: do not lie on their declared circle.
ARC_RESEAT_DESCRIPTION = (
    "Optional endpoint-fixed re-seat of arcs supplied as center + start + end. "
    "'off' (default) never moves geometry. 'fit_endpoints' keeps the requested endpoints "
    "fixed and moves each centre onto its chord's perpendicular bisector (the solution "
    "nearest the requested centre, same side on a tie), then derives the radius from that "
    "centre; the operation record publishes every centre shift and radius change with its "
    "direction. Requires max_arc_reseat_mm and refuses the plan before a job exists when "
    "any arc needs a larger centre shift or radius change. Use three_points instead when a "
    "reliable on-arc point is known."
)
MAX_ARC_RESEAT_DESCRIPTION = (
    "Upper bound in mm for one arc's re-seat: both the centre shift and the radius change "
    "must stay at or below it. Required with arc_reseat='fit_endpoints'. Typical 0.001-0.01 "
    "mm for text exports whose shared endpoints differ from each arc's own circle by a few "
    "micrometres; a larger bound admits a larger shape change."
)
#: BUG-242/#3: coordinate dimensioning needs a drivable reference for every
#: defining point. Creo's standard point references expose no internal
#: interpolation-point index, so an interpolating spline cannot be held point
#: by point; autodim can, with the explicit fidelity bound doing the checking.
SKETCH_DIMENSIONING_DESCRIPTION = (
    "'auto' picks coordinate dimensions for the supported profiles and autodim otherwise. "
    "'coordinates' drives line/centerline/rectangle/rounded_rectangle/slot/polyline/circle/"
    "arc/ellipse and exact b_spline (control points, degree, optional clamped knots). "
    "Interpolating 'spline' is not coordinate-dimensionable: Creo's standard point "
    "references have no internal interpolation-point index, so the input points cannot all "
    "be held. Submit an interpolating spline with dimensioning='autodim' (or 'auto') and an "
    "explicit geometry_tolerance_mm such as 0.001; the solved curve is still measured against "
    "the input points at every verify stage and an over-tolerance solve is refused. Do not "
    "re-submit the same points as b_spline: those become control points and the curve changes."
)


#: BUG-241: receipts the service itself attaches to a sketch operation. An
#: echoed plan (or a re-submitted normalized operation) carries them back, and
#: re-validation must drop them instead of refusing an unknown field: the raw
#: requested endpoints they describe are already gone from the dumped payload.
INTERNAL_SKETCH_RECEIPT_KEYS = (
    "arc_endpoint_normalization",
    "arc_input_audit",
    "arc_reseat_receipt",
    "arc_degenerate",
    "arc_degenerate_fallback",
    "arc_direction_resolved",
    "cocircular_receipt",
    "snap_endpoint_receipt",
    "endpoint_weld_eligibility",
    "offset_receipt",
    "sketch_warnings",
    "bspline_fit",
    "bspline_fairness",
)


class _SketchWeldInput(StrictModel):
    # BUG-242/#4: endpoint-fixed arc re-seating, shared by the create and the
    # in-place update entry so a request means the same thing on both paths.
    arc_reseat: Literal["off", "fit_endpoints"] = Field(
        default="off", description=ARC_RESEAT_DESCRIPTION
    )
    max_arc_reseat_mm: Annotated[float, Field(gt=0)] | None = Field(
        default=None, description=MAX_ARC_RESEAT_DESCRIPTION
    )

    @field_validator("max_arc_reseat_mm", mode="before")
    @classmethod
    def _arc_reseat_bound_is_finite_positive(cls, value):
        return validate_tolerance_mm(value)

    @model_validator(mode="after")
    def _arc_reseat_needs_bound(self):
        if self.arc_reseat == "fit_endpoints" and self.max_arc_reseat_mm is None:
            raise ValueError(
                "arc_reseat='fit_endpoints' requires max_arc_reseat_mm: the bound is checked "
                "before construction and a re-seat never moves beyond it"
            )
        return self

    @model_validator(mode="before")
    @classmethod
    def reject_internal_weld_pairs(cls, value):
        if not isinstance(value, dict):
            return value
        if "weld_pairs" in value:
            if value["weld_pairs"] != []:
                raise ValueError(
                    "weld_pairs is generated internally. Use endpoint_policy='weld' or "
                    "snap_endpoints=true with max_endpoint_move_mm."
                )
            # Older clients can echo the previously published empty default.
            value = {key: item for key, item in value.items() if key != "weld_pairs"}
        if any(key in value for key in INTERNAL_SKETCH_RECEIPT_KEYS):
            value = {
                key: item for key, item in value.items() if key not in INTERNAL_SKETCH_RECEIPT_KEYS
            }
        return value


class SketchOp(_SketchWeldInput):
    op: Literal["sketch"]
    label: Label
    plane: Literal["XY", "XZ", "YZ"] | dict[str, Any] = Field(
        default="XY",
        description=(
            "Named principal plane ('XY'|'XZ'|'YZ'), a direct support reference "
            "({'kind':'datum_feature','label':'...'} or {'kind':'surface','id':N}), a frame "
            "dict with reference/origin/u_axis/v_axis/flip, OR a reference-free analytic plane "
            "({'origin':[x,y,z],'normal':[nx,ny,nz],'u_axis'?:[...],'v_axis'?:[...]} or "
            "{'origin':[x,y,z],'u_axis':[...],'v_axis':[...]}) which automatically creates the "
            "supporting datum plane in Creo without needing separate datum_points + datum_plane "
            "ops. Direct support dicts are normalized to {'reference': ...}. For a planar "
            "surface/datum support, default u_axis projects [1,0,0] onto the plane when "
            "|normal.x|<0.9 else [0,1,0], and v_axis = normalize(normal x u_axis). Supplying "
            "both u_axis and v_axis pins the exact frame (normal = u_axis x v_axis); origin "
            "must lie on the support plane; flip reverses the support normal."
        ),
    )

    @field_validator("plane", mode="before")
    @classmethod
    def _normalize_shorthand_plane_reference(cls, value):
        if (
            isinstance(value, dict)
            and "reference" not in value
            and isinstance(value.get("kind"), str)
            and value["kind"] in ("datum_feature", "surface", "plane", "datum_plane")
        ):
            return {"reference": value}
        return value

    offset: float = Field(
        default=0,
        description=(
            "plane_coordinate: a global model coordinate on the plane's own axis "
            "(XY -> Z, YZ -> X, XZ -> Y), not a displacement along the plane normal. "
            "Extrude/revolve direction is relative to that normal instead."
        ),
    )
    origin_point: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional associative datum point reference (e.g. "
            "{'kind':'datum_point_feature','label':'pt_label'}) projected into the sketch "
            "and used to lock the sketch's 2D origin associatively (RFC-003 P0-A5-2)."
        ),
    )
    entities: Annotated[list[Entity], Field(min_length=1, max_length=500)]
    # FEAT-039/W01: the endpoint weld policy. The create and the update
    # entry share one definition, so the same request means the same thing
    # on both paths. "report" only reports the pairing evidence, "reject"
    # refuses a profile whose endpoints could be welded, and "weld" prepares
    # pairs for the native worker.
    endpoint_policy: Literal["report", "reject", "weld"] = Field(
        default="report", description=ENDPOINT_POLICY_DESCRIPTION
    )
    max_endpoint_move_mm: Annotated[float, Field(gt=0)] | None = Field(
        default=None, description=MAX_ENDPOINT_MOVE_DESCRIPTION
    )

    @field_validator("max_endpoint_move_mm", mode="before")
    @classmethod
    def _endpoint_move_is_finite_positive(cls, value):
        return validate_tolerance_mm(value)

    # DEV-077/R01: rewrite accepted endpoint pairs to one shared point before
    # submission (rectangles/polylines and two arcs are refused). The receipt
    # publishes entity A/B, gap and shift for every snapped pair.
    snap_endpoints: bool = False
    repair_degenerate_segments: bool | None = None

    dimensions: list[SketchDimension] = []
    constraints: list[SketchConstraint] = []
    # Phase 8: two-stage safe placement + per-item Intent Manager rollback sandbox.
    intent_sandbox: bool | None = None
    intent_rollback_tol_mm: Annotated[float, Field(gt=0)] | None = None
    disable_autodim: bool | None = None
    dimensioning: Literal["auto", "autodim", "coordinates"] = Field(
        default="auto", description=SKETCH_DIMENSIONING_DESCRIPTION
    )
    # DEV-077/R01: the analytic contour preflight scale. Omitted keeps the
    # published 1e-4 mm diagnostic; an explicit value is the only one used for
    # closure, near-tolerance and open-end reporting. It never changes the
    # native solver's own epsilon.
    closure_tolerance_mm: Annotated[float, Field(gt=0)] | None = None

    @field_validator("closure_tolerance_mm", mode="before")
    @classmethod
    def _closure_tolerance_is_finite_positive(cls, value):
        return _closure_tolerance(value)

    # FEAT-010/BUG-049: optional post-solve fidelity gate. Omitted keeps the
    # mode defaults (coordinates 1e-5 mm rejection, autodim 1e-3 mm warning);
    # an explicit value forces the threshold. bool/NaN/Inf/0/negative rejected.
    geometry_tolerance_mm: Annotated[float, Field(gt=0)] | None = None

    @field_validator("geometry_tolerance_mm", mode="before")
    @classmethod
    def _tolerance_is_finite_positive(cls, value):
        # pydantic lax mode would coerce bool to float; the contract rejects it.
        return validate_tolerance_mm(value)

    # FEAT-133: derived when geometry_tolerance_mm is omitted and native auto
    # selects coordinates. It travels to the executor so the tolerance source
    # stays "input_precision" instead of masquerading as an explicit request.
    input_precision_tolerance_mm: Annotated[float, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def entities_unique(self):
        if self.geometry_tolerance_mm is None and self.input_precision_tolerance_mm is None:
            self.input_precision_tolerance_mm = input_precision_tolerance_mm(
                entity_input_lengths(self.entities)
            )
        if self.dimensioning == "coordinates":
            if self.dimensions or self.constraints:
                raise ValueError(
                    "Coordinate dimensioning cannot be combined with supplied dimensions/constraints"
                )
            supported = {
                "line",
                "centerline",
                "rectangle",
                "rounded_rectangle",
                "slot",
                "arc_slot",
                "polygon",
                "offset",
                "polyline",
                "circle",
                "arc",
                "ellipse",
            }
            unsupported = [
                entity
                for entity in self.entities
                if entity.type not in supported and not isinstance(entity, BSpline)
            ]
            if unsupported:
                named = ", ".join(f"{entity.name} ({entity.type})" for entity in unsupported)
                spline = next(
                    (entity.name for entity in unsupported if entity.type == "spline"), None
                )
                hint = ""
                if spline is not None:
                    hint = (
                        f" It cannot hold interpolating spline {spline}: Creo's standard point "
                        "references expose no internal interpolation-point index. Use "
                        "dimensioning='autodim' with an explicit geometry_tolerance_mm such as "
                        "0.001 instead; every input point is still measured and an over-tolerance "
                        "solve is refused. Do not reuse those points as b_spline control points "
                        "(that changes the curve)."
                    )
                raise ValueError(
                    "Coordinate dimensioning supports line/centerline/rectangle/"
                    "rounded_rectangle/slot/arc_slot/polygon/offset/polyline/circle/arc/ellipse and exact b_spline "
                    "(including b_spline with through_points); it "
                    f"does not support: {named}." + hint
                )
        names = [e.name for e in self.entities]
        if len(names) != len(set(names)):
            raise ValueError("Sketch entity names must be unique")
        if sum(e.type == "centerline" for e in self.entities) > 1:
            raise ValueError("One revolve centerline is supported per sketch")
        expanded = []
        for entity in self.entities:
            if entity.type == "rectangle":
                expanded += [entity.name + "_" + str(i) for i in range(4)]
            elif entity.type == "rounded_rectangle":
                expanded += [entity.name + "_" + str(i) for i in range(8)]
            elif entity.type == "slot":
                expanded += [entity.name + "_" + str(i) for i in range(4)]
            elif entity.type == "arc_slot":
                expanded += [entity.name + "_" + str(i) for i in range(4)]
            elif entity.type == "polygon":
                expanded += [entity.name + "_" + str(i) for i in range(entity.sides)]
            elif entity.type == "ellipse" and (
                abs(entity.rotation_deg % 180.0) > 1e-9
                and abs((entity.rotation_deg % 180.0) - 180.0) > 1e-9
            ):
                expanded += [entity.name + "_" + str(i) for i in range(4)]
            elif entity.type == "polyline":
                expanded += [
                    entity.name + "_" + str(i)
                    for i in range(len(entity.points) - 1 + int(entity.closed))
                ]
            elif isinstance(entity, BSpline) and entity.approximation_segments is not None:
                expanded += [
                    entity.name + "_" + str(i) for i in range(entity.approximation_segments)
                ]
            else:
                expanded.append(entity.name)
        if len(expanded) != len(set(expanded)):
            raise ValueError("Expanded sketch entity names collide")
        for item in [*self.dimensions, *self.constraints]:
            for ref in item.refs:
                if ref.entity != "@origin" and ref.entity not in expanded:
                    raise ValueError(f"Unknown sketch entity reference: {ref.entity}")
        if len({d.name for d in self.dimensions}) != len(self.dimensions):
            raise ValueError("Dimension names must be unique")
        return self


class AirfoilProfile(StrictModel):
    chord: Positive
    thickness_ratio: Annotated[float, Field(ge=0.01, le=0.4)] = 0.12
    twist_deg: Annotated[float, Field(ge=-180, le=180)] = 0
    origin: Point2 = [0, 0]
    pivot_fraction: Annotated[float, Field(ge=0, le=1)] = 0.25
    points_per_side: Annotated[int, Field(ge=9, le=100)] = 41


class AirfoilValues(StrictModel):
    chord: Positive | None = None
    thickness_ratio: Annotated[float, Field(ge=0.01, le=0.4)] | None = None
    twist_deg: Annotated[float, Field(ge=-180, le=180)] | None = None
    origin: Point2 | None = None
    pivot_fraction: Annotated[float, Field(ge=0, le=1)] | None = None


class AirfoilStation(AirfoilProfile):
    offset: float


class AirfoilSketchOp(StrictModel):
    op: Literal["airfoil_sketch"]
    label: Label
    plane: Literal["XY", "XZ", "YZ"] | dict[str, Any] = "XY"
    offset: float = 0
    profile: AirfoilProfile


class AirfoilUpdateOp(StrictModel):
    op: Literal["update_airfoil"]
    sketch: Label
    values: AirfoilValues

    @model_validator(mode="after")
    def nonempty(self):
        if not self.values.model_dump(exclude_none=True):
            raise ValueError("At least one airfoil parameter must be supplied")
        return self


def _closure_tolerance(value: Any) -> Any:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) <= 0
    ):
        raise ValueError("closure_tolerance_mm must be a finite positive number of millimeters")
    return float(value)


class SketchGeometryOp(_SketchWeldInput):
    op: Literal["update_sketch_geometry"]
    sketch: Label
    entities: Annotated[list[Entity], Field(min_length=1, max_length=500)]
    # FEAT-039/W01: the endpoint weld policy. The create and the update
    # entry share one definition, so the same request means the same thing
    # on both paths. "report" only reports the pairing evidence, "reject"
    # refuses a profile whose endpoints could be welded, and "weld" prepares
    # pairs for the native worker.
    endpoint_policy: Literal["report", "reject", "weld"] = Field(
        default="report", description=ENDPOINT_POLICY_DESCRIPTION
    )
    max_endpoint_move_mm: Annotated[float, Field(gt=0)] | None = Field(
        default=None, description=MAX_ENDPOINT_MOVE_DESCRIPTION
    )

    @field_validator("max_endpoint_move_mm", mode="before")
    @classmethod
    def _endpoint_move_is_finite_positive(cls, value):
        return validate_tolerance_mm(value)

    # Same rewrite contract as SketchOp; both entries share one definition.
    snap_endpoints: bool = False
    repair_degenerate_segments: bool | None = None

    dimensioning: Literal["auto", "autodim", "coordinates"] = Field(
        default="auto", description=SKETCH_DIMENSIONING_DESCRIPTION
    )
    # Same analytic contour scale as SketchOp; both entries share one meaning.
    closure_tolerance_mm: Annotated[float, Field(gt=0)] | None = None

    @field_validator("closure_tolerance_mm", mode="before")
    @classmethod
    def _closure_tolerance_is_finite_positive(cls, value):
        return _closure_tolerance(value)

    # Same fidelity contract as SketchOp; both entries share one definition.
    geometry_tolerance_mm: Annotated[float, Field(gt=0)] | None = None

    @field_validator("geometry_tolerance_mm", mode="before")
    @classmethod
    def _tolerance_is_finite_positive(cls, value):
        return validate_tolerance_mm(value)

    # Same FEAT-133 derived default as SketchOp.
    input_precision_tolerance_mm: Annotated[float, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def supported_entities(self):
        if self.geometry_tolerance_mm is None and self.input_precision_tolerance_mm is None:
            self.input_precision_tolerance_mm = input_precision_tolerance_mm(
                entity_input_lengths(self.entities)
            )
        if any(
            e.type
            not in {
                "line",
                "centerline",
                "polyline",
                "rectangle",
                "circle",
                "arc",
                "ellipse",
                "spline",
            }
            for e in self.entities
        ):
            raise ValueError(
                "In-place editing supports line, centerline, polyline, rectangle, circle, arc, "
                "ellipse and spline; b_spline is creation-only (recreate the sketch to change "
                "its degree, knots or weights)"
            )
        SketchOp(
            op="sketch", label="replacement", entities=self.entities, dimensioning=self.dimensioning
        )
        return self
