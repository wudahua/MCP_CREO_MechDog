"""Model attribute operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the dimension value model and the dimension, sketch
dimension, parameter and relation entries.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from creo_mechdog.schema_base import StrictModel
from creo_mechdog.schemas.entities import _LABEL_PATTERN, SketchRef


class DimensionValue(StrictModel):
    # DEV-089 T4: a dimension is targeted by its current id, or by the owning
    # feature plus the Creo dimension symbol printed by creo_inspect_model. The
    # symbol form survives rebuilds that renumber dimension ids; it never means
    # another CAD system's "D2" role, and an ambiguous symbol is refused.
    id: int | None = None
    feature: str | int | None = None
    symbol: str | None = None
    value: float
    # FEAT-004 guards: pin what the plan observed so a shifted dimension is
    # refused instead of moved. All three are optional, so old payloads keep
    # their exact behaviour.
    expected_value: float | None = None
    expected_symbol: str | None = None
    expected_owner: str | int | None = None

    @field_validator("value", "expected_value", mode="before")
    @classmethod
    def numeric_value(cls, value: Any) -> Any:
        # bool is an int in Python; True would otherwise become 1.0 mm.
        if isinstance(value, bool):
            raise ValueError("dimension values are numbers of model units, not booleans")
        return value

    @field_validator("id", mode="before")
    @classmethod
    def id_is_a_current_reference(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool) or type(value) is not int or not 0 <= value <= 2147483647:
            raise ValueError(
                "dimension id must be the nonnegative 32-bit integer printed by creo_inspect_model"
            )
        return value

    @field_validator("feature", mode="before")
    @classmethod
    def feature_reference(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("dimension feature is a feature label or id, not a boolean")
        if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
            value = int(value)
        if type(value) is int:
            if not 0 <= value <= 2147483647:
                raise ValueError("dimension feature ids must be nonnegative 32-bit integers")
            return value
        if isinstance(value, str) and re.fullmatch(_LABEL_PATTERN, value):
            return value
        raise ValueError(
            "dimension feature must be a feature label starting with a lowercase letter "
            "([a-z0-9_], at most 28 characters) or a nonnegative feature id"
        )

    @field_validator("symbol", mode="before")
    @classmethod
    def symbol_text(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("dimension symbol must be a non-empty string such as 'd12'")
        return value

    @model_validator(mode="after")
    def target_form(self):
        has_symbol_form = self.feature is not None or self.symbol is not None
        if self.id is not None and has_symbol_form:
            raise ValueError(
                "A dimension target is either {id,...} or {feature,symbol,...}; mixing them "
                "would leave two possible targets"
            )
        if self.id is None:
            if self.feature is None or self.symbol is None:
                raise ValueError(
                    "A dimension requires either id, or both feature and symbol; "
                    "the symbol is the Creo dimension symbol read from creo_inspect_model"
                )
        return self

    @field_validator("expected_owner", mode="before")
    @classmethod
    def owner_reference(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("expected_owner is a feature id or label, not a boolean")
        if isinstance(value, str) and not value.strip():
            raise ValueError("expected_owner must not be empty")
        return value


class DimensionsOp(StrictModel):
    op: Literal["set_dimensions"]
    values: Annotated[list[DimensionValue], Field(min_length=1, max_length=200)]


class SketchDimensionsOp(StrictModel):
    op: Literal["set_sketch_dimensions"]
    sketch: SketchRef
    values: dict[str, float]


class ParametersOp(StrictModel):
    op: Literal["set_parameters"]
    values: dict[str, float | str | bool | int]

    @model_validator(mode="after")
    def names(self):
        for name, value in self.values.items():
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,30}", name):
                raise ValueError(
                    "Parameter names must be 1–31 letters/digits/_ starting with a letter"
                )
            if isinstance(value, str) and len(value) > 80:
                raise ValueError("String parameters support at most 80 characters")
        return self


class RelationsOp(StrictModel):
    op: Literal["set_relations"]
    lines: list[str]

    @model_validator(mode="after")
    def expressions(self):
        allowed = {
            "abs",
            "ceil",
            "floor",
            "sin",
            "cos",
            "tan",
            "asin",
            "acos",
            "atan",
            "atan2",
            "sqrt",
            "exp",
            "ln",
            "log",
            "mod",
            "min",
            "max",
        }
        for line in self.lines:
            if not re.fullmatch(r"\s*[a-zA-Z][a-zA-Z0-9_]*\s*=\s*[a-zA-Z0-9_ .+*/()^,\-]+", line):
                raise ValueError("Relations currently support simple arithmetic assignments")
            for fn in re.findall(r"\b([a-zA-Z][a-zA-Z0-9_]*)\s*\(", line):
                if fn.lower() not in allowed:
                    raise ValueError(f"Unsupported relation function: {fn}")
        return self
