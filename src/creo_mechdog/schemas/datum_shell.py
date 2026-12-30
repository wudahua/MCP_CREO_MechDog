"""Datum and shell operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the datum plane/axis/csys/point entries and the shell
entry.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from creo_mechdog.references import (
    validate_datum_plane_axis,
    validate_datum_plane_reference_kind,
)
from creo_mechdog.schema_base import Label, Point3, Positive, StrictModel


class PlaneOp(StrictModel):
    op: Literal["datum_plane"]
    label: Label
    reference: dict[str, Any]
    offset: float = 0
    angle: float | None = Field(default=None, ge=-360, le=360)
    axis: dict[str, Any] | None = None
    flip: bool = Field(
        default=False,
        strict=True,
        description=(
            "Reverse the created plane's normal without moving it. Applies to offset, "
            "angled and through_points forms; sketches attached later follow the "
            "published normal and v_axis."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def accept_references_alias(cls, data: Any) -> Any:
        # FEAT-245: tolerate plural 'references=[{...}]' as alias for 'reference'.
        if isinstance(data, dict) and "references" in data:
            if "reference" in data:
                raise ValueError("datum_plane accepts either 'reference' or 'references', not both")
            refs = data["references"]
            if not isinstance(refs, list) or len(refs) != 1 or not isinstance(refs[0], dict):
                raise ValueError(
                    "datum_plane 'references' alias must be a single-element list containing a reference dict"
                )
            updated = dict(data)
            updated["reference"] = updated.pop("references")[0]
            return updated
        return data

    @model_validator(mode="after")
    def datum_plane_contract(self):
        # BUG-094: a kindless reference reached the native executor as a JSON
        # missing-key error, and an angled plane silently dropped a nonzero offset.
        validate_datum_plane_reference_kind(self.reference, "reference")
        if self.reference.get("kind") in (
            "through_points",
            "normal_to_curve",
            "parallel_through_point",
        ):
            kind = self.reference.get("kind")
            if self.angle is not None:
                raise ValueError(
                    f"datum_plane reference {{kind:'{kind}'}} is fully determined by its "
                    "constraints and cannot be combined with angle"
                )
            if self.axis is not None:
                raise ValueError(
                    f"datum_plane reference {{kind:'{kind}'}} is fully determined by its "
                    "constraints and cannot be combined with axis"
                )
            if self.offset != 0:
                raise ValueError(
                    f"datum_plane reference {{kind:'{kind}'}} is fully determined by its "
                    "constraints and cannot be combined with a nonzero offset"
                )
            return self
        if self.angle is not None:
            if self.offset != 0:
                raise ValueError(
                    "datum_plane cannot combine angle with a nonzero offset: the angled "
                    "constraint silently drops the offset. Submit two explicit datum_plane "
                    "operations - first the angled plane (angle with axis, offset 0), then "
                    "an offset plane measured from it"
                )
            # angle=0 is still the explicit angle mode, so the axis stays required.
            validate_datum_plane_axis(self.axis, "axis")
        return self


class AxisOp(StrictModel):
    op: Literal["datum_axis"]
    label: Label
    references: Annotated[
        list[dict[str, Any]],
        Field(
            min_length=1,
            max_length=2,
            description=(
                "1-2 ref dicts: [{'kind':'datum_plane','axis':'x'},"
                "{'kind':'datum_plane','axis':'y'}] (Z axis), or cylinder/edge."
            ),
        ),
    ]

    @model_validator(mode="before")
    @classmethod
    def accept_reference_alias(cls, data: Any) -> Any:
        # FEAT-245: tolerate singular 'reference={...}' as alias for 'references=[{...}]'.
        if isinstance(data, dict) and "reference" in data:
            if "references" in data:
                raise ValueError("datum_axis accepts either 'references' or 'reference', not both")
            ref = data["reference"]
            if not isinstance(ref, dict):
                raise ValueError("datum_axis 'reference' alias must be a reference dict")
            updated = dict(data)
            updated["references"] = [updated.pop("reference")]
            return updated
        return data

    @model_validator(mode="after")
    def normalize_datum_plane_label_refs(self):
        # BUG-272: callers frequently write {kind:'datum_plane', label:'TOP'}
        # when intersecting two named datum planes for creo_datum_axis. When no
        # geometric selector keys (id/axis/normal/offset) are present alongside
        # label, normalize cleanly to {kind:'datum_feature', label:...}.
        normalized: list[dict[str, Any]] = []
        for ref in self.references:
            if (
                isinstance(ref, dict)
                and ref.get("kind") == "datum_plane"
                and isinstance(ref.get("label"), str)
                and ref.get("label").strip()
                and not any(k in ref for k in ("id", "axis", "normal", "offset"))
            ):
                updated = dict(ref)
                updated["kind"] = "datum_feature"
                normalized.append(updated)
            else:
                normalized.append(ref)
        self.references = normalized
        return self


class ShellOp(StrictModel):
    op: Literal["shell"]
    label: Label
    thickness: Positive
    remove_surfaces: list[dict[str, Any]] = []
    outward: bool = False
    body_id: Annotated[
        int | None,
        Field(
            default=None,
            description=(
                "Optional exact solid body ID from creo_inspect_model bodies[] "
                "(including negative initial body IDs such as -5778). "
                "When omitted, shells Creo's current default body."
            ),
        ),
    ]

    @field_validator("body_id", mode="before")
    @classmethod
    def valid_body_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool) or type(value) is not int or value == 0:
            raise ValueError(
                "shell body_id must be a non-zero integer from creo_inspect_model bodies[]"
            )
        if not -2147483648 <= value <= 2147483647:
            raise ValueError("shell body_id must be a 32-bit integer")
        return value


class CsysOp(StrictModel):
    op: Literal["datum_csys"]
    label: Label
    reference: dict[str, Any] = {"kind": "default_csys"}
    translation: Point3 = [0, 0, 0]
    rotation: Point3 = [0, 0, 0]


class DatumPoint(StrictModel):
    name: Label
    position: Point3


class CurvePoint(StrictModel):
    name: Label
    curve: dict[str, Any]
    ratio: Annotated[float, Field(ge=0.0, le=1.0)]


class PointsOp(StrictModel):
    op: Literal["datum_points"]
    label: Label
    reference: dict[str, Any] = {"kind": "default_csys"}
    points: Annotated[list[DatumPoint], Field(min_length=1, max_length=200)] | None = None
    on_curve: Annotated[list[CurvePoint], Field(min_length=1, max_length=200)] | None = None

    @model_validator(mode="after")
    def unique_names(self):
        if (self.points is None) == (self.on_curve is None):
            raise ValueError("datum_points requires either 'points' or 'on_curve', not both")
        items = self.points if self.points is not None else self.on_curve
        assert items is not None
        if len({p.name for p in items}) != len(items):
            raise ValueError("Datum point names must be unique")
        return self
