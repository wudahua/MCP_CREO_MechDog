"""Pattern, mirror and feature-list operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the axis/linear/dimension pattern entries, the mirror
entry, feature groups and feature reordering, plus the leader check that refuses
non-solid linear-pattern leaders before any job exists.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, field_validator, model_validator

from creo_mechdog.references import PatternAxis
from creo_mechdog.schema_base import Label, Point3, StrictModel


class FeatureGroupOp(StrictModel):
    op: Literal["feature_group"]
    label: Label
    features: Annotated[list[str | int], Field(min_length=1, max_length=200)]
    include_between: bool = False
    include_support_planes: bool = True


class ReorderOp(StrictModel):
    op: Literal["reorder_features"]
    features: Annotated[list[str | int], Field(min_length=1, max_length=200)]
    before: str | int | None = None
    after: str | int | None = None

    @model_validator(mode="after")
    def one_position(self):
        if (self.before is None) == (self.after is None):
            raise ValueError("Supply exactly one of before or after")
        return self


class AxisPatternOp(StrictModel):
    op: Literal["axis_pattern"]
    label: Label
    leader: str | int
    axis: PatternAxis
    count: Annotated[int, Field(ge=2, le=360)] = 2
    increment_deg: Annotated[float, Field(gt=-360, le=360)] = 180
    regen_method: Literal["general", "varying", "identical"] = Field(
        default="general",
        description=(
            "Creo pattern regeneration method (BUG-211/BUG-230): 'general' (default) "
            "boolean-merges intersecting instances with the model; 'varying' allows size "
            "variation but instances may not intersect; 'identical' skips geometry "
            "intersection and produces non-manifold overlapping shells (~count*volume) "
            "if instances intersect each other — always use 'general' when instances overlap."
        ),
    )

    @model_validator(mode="after")
    def nonzero_angle(self):
        if abs(self.increment_deg) < 1e-8:
            raise ValueError("Pattern angular increment must be nonzero")
        return self


NON_SOLID_PATTERN_LEADER_OPS = frozenset(
    {
        "sketch",
        "airfoil_sketch",
        "datum_plane",
        "datum_axis",
        "datum_csys",
        "datum_points",
    }
)


def validate_linear_pattern_leaders(
    operations: list[dict[str, Any]],
    aliases: dict[str, Any] | None = None,
) -> None:
    """BUG-169: reject linear_pattern leaders known to be sketches or datums before any job.

    Patterning a sketch or datum silently creates zero-volume instances in Creo.
    Same-plan labels are checked in order alongside existing model ``aliases``;
    numeric feature IDs and anything not resolved here are checked natively via
    ``ProFeatureTypeGet`` and ``ProFeatureGeomitemVisit``.
    """
    known_ops: dict[str, str] = {}
    if isinstance(aliases, dict):
        for name, meta in aliases.items():
            if isinstance(name, str) and isinstance(meta, dict) and isinstance(meta.get("op"), str):
                known_ops[name.lower()] = meta["op"]
    for index, operation in enumerate(operations):
        kind = operation.get("op")
        if kind == "linear_pattern":
            leader = operation.get("leader")
            if isinstance(leader, str):
                leader_op = known_ops.get(leader.lower())
                if leader_op in NON_SOLID_PATTERN_LEADER_OPS:
                    raise ValueError(
                        f"operations[{index}].leader: LINEAR_PATTERN_NON_SOLID_LEADER: "
                        f"linear_pattern leader {leader!r} resolves to a {leader_op!r} feature, "
                        "which has no solid geometry; reference the solid feature (such as "
                        "extrude, hole, sweep, or feature_group) instead of its predecessor "
                        "sketch or datum"
                    )
        label = operation.get("label")
        if isinstance(label, str) and isinstance(kind, str):
            known_ops[label.lower()] = kind


class LinearPatternOp(StrictModel):
    """DEV-089 T6b: native direction pattern (translation, spacing, instances).

    ``direction`` is a unit vector in model coordinates; ``spacing`` is the
    centre-to-centre distance in mm and ``count`` includes the leader. ``flip``
    only reverses the direction. The native side binds the vector to a real
    model direction reference (a straight edge first, then a planar face) and
    publishes which reference it used.
    """

    op: Literal["linear_pattern"]
    label: Label
    leader: str | int
    direction: Point3
    spacing: Annotated[float, Field(gt=0, le=100000)]
    count: Annotated[int, Field(ge=2, le=360)] = 2
    flip: StrictBool = False

    @field_validator("spacing", mode="before")
    @classmethod
    def real_spacing(cls, value: Any) -> Any:
        if isinstance(value, bool) or type(value) not in (int, float):
            raise ValueError("linear_pattern spacing must be a numeric mm length")
        return value

    @field_validator("direction", mode="before")
    @classmethod
    def unit_direction(cls, value: Any) -> Any:
        if not isinstance(value, list) or len(value) != 3:
            raise ValueError("linear_pattern direction must be an [x,y,z] vector")
        for component in value:
            if isinstance(component, bool) or not isinstance(component, (int, float)):
                raise ValueError("linear_pattern direction components must be numbers")
            if not math.isfinite(component):
                raise ValueError("linear_pattern direction components must be finite")
        length = math.sqrt(sum(component * component for component in value))
        if abs(length - 1.0) > 1e-6:
            raise ValueError(
                "linear_pattern direction must be a unit vector in model coordinates "
                f"(received length {length:.12g})"
            )
        return [float(component) for component in value]


class PatternOp(StrictModel):
    op: Literal["dimension_pattern"]
    label: Label
    feature: str | int
    dimension_id: int
    count: Annotated[int, Field(ge=2, le=100)]
    increment: float

    @model_validator(mode="after")
    def nonzero(self):
        if abs(self.increment) < 1e-9:
            raise ValueError("Pattern increment must be nonzero")
        return self


class MirrorOp(StrictModel):
    op: Literal["mirror"]
    label: Label
    plane: dict[str, Any]
    references: list[dict[str, Any]] = []
    keep_original: bool = True

    @model_validator(mode="after")
    def geometry_references(self):
        # BUG-143: PRO_E_MIRROR_REF_ITEMS (ProMirror.h) takes curves, axes,
        # quilts, datum planes, coordinate systems, points or the whole part;
        # PRO_FEATURE items are documented as unsupported since Wildfire 2.0 and
        # hung Creo's main thread twice on 2026-11-21 (10.0.0.0). A feature
        # reference is therefore refused here, before any worker starts.
        allowed = {
            "curve",
            "axis",
            "quilt",
            "quilt_feature",
            "feature",
            "csys",
            "point",
            "part",
            "datum_feature",
            "datum_axis_feature",
            "datum_plane",
        }
        if any(r.get("kind") not in allowed for r in self.references):
            raise ValueError(
                "Mirror accepts curves, axes, quilts, quilt_feature, feature, datum planes, "
                "coordinate systems, points or the whole part."
            )
        if any(r.get("kind") == "part" for r in self.references) and len(self.references) != 1:
            raise ValueError("Whole-part mirror cannot mix reference types")
        return self
