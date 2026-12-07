"""Plan assertion models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the bounding-box assertion and the assertion block."""

from __future__ import annotations

import math
from typing import Annotated

from pydantic import Field, field_validator, model_validator

from creo_mechdog.schema_base import StrictModel


class AssertionBbox(StrictModel):
    """FEAT-067: expected material bounding box of the model, in millimetres.

    The native side compares the same per-body outline the inspection already
    reports. A model whose principal length unit cannot be converted to
    millimetres keeps its box unmeasured and fails the assertion instead of
    comparing native units against millimetres.
    """

    min: list[float] = Field(min_length=3, max_length=3)
    max: list[float] = Field(min_length=3, max_length=3)
    tolerance_mm: float = Field(default=1e-3, gt=0)

    @field_validator("min", "max", mode="before")
    @classmethod
    def _three_finite_coordinates(cls, value):
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise ValueError("bbox_mm needs exactly three finite coordinates (X, Y, Z)")
        coordinates = []
        for item in value:
            if (
                isinstance(item, bool)
                or not isinstance(item, (int, float))
                or not math.isfinite(float(item))
            ):
                raise ValueError("bbox_mm needs exactly three finite coordinates (X, Y, Z)")
            coordinates.append(float(item))
        return coordinates

    @model_validator(mode="after")
    def _ordered_axes(self):
        for low, high in zip(self.min, self.max):
            if low > high:
                raise ValueError("bbox_mm min must not exceed max on any axis")
        return self


class Assertions(StrictModel):
    require_solid: bool = False
    volume_mm3: float | None = Field(default=None, ge=0)
    volume_tolerance: float = Field(default=0.01, gt=0)
    # DEV-077/R01: plan-level fidelity gates over the measured sketch
    # ``geometry_deviation`` blocks. All three are checked after the last
    # operation and before the save, and a failure rolls the job back.
    max_geometry_deviation_mm: Annotated[float, Field(gt=0)] | None = None
    require_exact_solve: bool = False
    preserve_input_geometry: bool = False
    # FEAT-067: the expected millimetre bounding box of the material bodies. This
    # is what a source drawing gives (e.g. the bulb X/Y/Z extents), so it is a
    # plan-level gate like volume_mm3 and never a post-save observation.
    bbox_mm: AssertionBbox | None = None
    # FEAT-067: the expected total surface area of the part in square millimetres.
    # The native side walks every face once, so this is the model's area and not a
    # per-quilt figure. An unknown length unit keeps it unmeasured and fails the
    # assertion instead of comparing native area against millimetres.
    surface_area_mm2: float | None = Field(default=None, ge=0)
    surface_area_tolerance_mm2: float = Field(default=0.01, gt=0)

    @field_validator("surface_area_mm2", mode="before")
    @classmethod
    def _surface_area_is_finite_non_negative(cls, value):
        if value is None:
            return None
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) < 0
        ):
            raise ValueError(
                "surface_area_mm2 must be a finite non-negative number of square millimeters"
            )
        return float(value)

    @field_validator("surface_area_tolerance_mm2", mode="before")
    @classmethod
    def _surface_area_tolerance_is_finite_positive(cls, value):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) <= 0
        ):
            raise ValueError(
                "surface_area_tolerance_mm2 must be a finite positive number of square millimeters"
            )
        return float(value)

    @field_validator("max_geometry_deviation_mm", mode="before")
    @classmethod
    def _deviation_bound_is_finite_positive(cls, value):
        if value is None:
            return None
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) <= 0
        ):
            raise ValueError(
                "max_geometry_deviation_mm must be a finite positive number of millimeters"
            )
        return float(value)
