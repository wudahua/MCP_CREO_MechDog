"""Appearance and recolor operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the family/palette validators and the assembly and
part recolor entries."""

from __future__ import annotations

import math
import re
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from creo_mechdog.schema_base import Label, StrictModel
from creo_mechdog.schemas.entities import _LABEL_PATTERN

# FEAT-052 recolor shape validation. It lives here (not in appearance.py)
# because RecolorAssemblyOp validates at import time of this module and the
# installed package must stay importable without the repo root (bridge is a
# root-only module); appearance.py imports these helpers from here.
FAMILY_NAME_PATTERN = r"^[a-z][a-z0-9_]{0,27}$"


SOURCE_MODEL_PATTERN = re.compile(r"^[a-f0-9]{32}\Z")


MEMBER_ID_MAX = 2147483647


MAX_FAMILIES = 200


MAX_MEMBERS_PER_FAMILY = 500


MAX_MEMBERS_TOTAL = 2000


def validate_rgb(value: Any, path: str = "rgb") -> list[float]:
    """Three finite numbers in 0..1; booleans are refused, even nested in lists."""
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{path} must be exactly three numbers [r,g,b] in 0..1")
    color = []
    for item in value:
        if isinstance(item, bool) or type(item) not in (int, float):
            raise ValueError(
                f"{path} components must be finite numbers in 0..1; booleans and non-numbers "
                "are refused"
            )
        if not math.isfinite(item) or not 0.0 <= item <= 1.0:
            raise ValueError(f"{path} components must be finite numbers in 0..1")
        color.append(float(item))
    return color


def validate_family_name(value: Any, path: str = "family name") -> str:
    """Project label rule: lowercase start, [a-z0-9_], at most 28 characters."""
    if not isinstance(value, str) or not re.fullmatch(FAMILY_NAME_PATTERN, value):
        raise ValueError(
            f"{path} must start with a lowercase letter and contain only [a-z0-9_], "
            "at most 28 characters"
        )
    return value


def normalize_member_ref(value: Any, path: str = "component reference") -> str | int:
    """A family member is a component label or a nonnegative feature ID."""
    if isinstance(value, bool):
        raise ValueError(f"{path} must be a component label or feature ID, not a boolean")
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
        value = int(value)
    if type(value) is int:
        if not 0 <= value <= MEMBER_ID_MAX:
            raise ValueError(f"{path} feature IDs must be nonnegative 32-bit integers")
        return value
    if isinstance(value, str) and re.fullmatch(FAMILY_NAME_PATTERN, value):
        return value
    raise ValueError(
        f"{path} must be a component label starting with a lowercase letter "
        "([a-z0-9_], at most 28 characters) or a nonnegative feature ID"
    )


def validate_families(families: Any, path: str = "families") -> dict[str, list[str | int]] | None:
    if families is None:
        return None
    if not isinstance(families, dict) or not families:
        raise ValueError(
            f"{path} must be a non-empty object mapping family names to component lists "
            "(omit it entirely for automatic grouping)"
        )
    if len(families) > MAX_FAMILIES:
        raise ValueError(f"{path} supports at most {MAX_FAMILIES} families")
    checked: dict[str, list[str | int]] = {}
    total = 0
    for raw_name, members in families.items():
        name = validate_family_name(raw_name, f"{path} key {raw_name!r}")
        if not isinstance(members, list) or not members:
            raise ValueError(
                f"{path}.{name} must be a non-empty list of component labels or feature IDs"
            )
        if len(members) > MAX_MEMBERS_PER_FAMILY:
            raise ValueError(f"{path}.{name} supports at most {MAX_MEMBERS_PER_FAMILY} components")
        refs = [
            normalize_member_ref(item, f"{path}.{name}[{position}]")
            for position, item in enumerate(members)
        ]
        total += len(refs)
        checked[name] = refs
    if total > MAX_MEMBERS_TOTAL:
        raise ValueError(f"{path} supports at most {MAX_MEMBERS_TOTAL} component references")
    return checked


def validate_palette(palette: Any, path: str = "palette") -> dict[str, list[float]] | None:
    if palette is None:
        return None
    if not isinstance(palette, dict) or not palette:
        raise ValueError(
            f"{path} must be a non-empty object mapping family names to [r,g,b] colors "
            "(omit it entirely for a dry_run preview without colors)"
        )
    checked: dict[str, list[float]] = {}
    for key, value in palette.items():
        if not isinstance(key, str) or not key or len(key) > 64:
            raise ValueError(f"{path} keys must be non-empty names of at most 64 characters")
        checked[key] = validate_rgb(value, f"{path}[{key!r}]")
    return checked


def validate_recolor_shape(
    families: Any, palette: Any
) -> tuple[dict[str, list[str | int]] | None, dict[str, list[float]] | None]:
    """Shape validation shared by the tool entry, the plan op and submission.

    Palette key identity depends on the grouping mode: automatic (families
    omitted) keys must look like source model ids or component labels (the
    registry resolves a label to its single source family); explicit keys must
    name the supplied families. Completeness of the palette is an execution
    rule and is checked later against the resolved families.
    """
    checked_families = validate_families(families)
    checked_palette = validate_palette(palette)
    if checked_palette is not None:
        if checked_families is None:
            for key in checked_palette:
                if SOURCE_MODEL_PATTERN.fullmatch(key) or re.fullmatch(_LABEL_PATTERN, key):
                    continue
                raise ValueError(
                    "palette keys must be source model_ids (32 lowercase hex characters) or "
                    f"component labels when families is omitted; got {key!r}"
                )
        else:
            for key in checked_palette:
                if key not in checked_families:
                    raise ValueError(
                        f"palette key {key!r} does not name a family; "
                        f"known families: {sorted(checked_families)}"
                    )
    return checked_families, checked_palette


class RecolorAssemblyOp(StrictModel):
    # FEAT-052 plan operation: paint existing components of a managed
    # single-level assembly by part family. It reuses the exact validation of
    # creo_recolor_assembly in execution mode: palette required and complete,
    # families optional (automatic grouping by source_model_id). The preview
    # parameters of the standalone tool (dry_run/limit/cursor) are not part of
    # a plan and are refused by extra="forbid"; only components that already
    # exist before the plan runs may be selected (plan-created ones refuse).
    op: Literal["recolor_assembly"]
    palette: dict[str, Any]
    families: dict[str, Any] | None = None
    # BUG-104: explicit escape hatch for checkpoints saved before FEAT-052
    # (no component ``appearance`` snapshot). It only relaxes that one gate;
    # ``random`` is a tool-level convenience and stays refused in a plan.
    refresh_baseline: bool = False

    @model_validator(mode="after")
    def recolor_request_valid(self):
        self.families, self.palette = validate_recolor_shape(self.families, self.palette)
        return self


class RecolorPartTarget(StrictModel):
    """Target selector for single-part coloring (FEAT-109)."""

    kind: Literal["part", "body", "feature", "surface"]
    id: int | None = None
    label: Label | None = None

    @model_validator(mode="after")
    def target_fields(self):
        if self.kind == "part":
            if self.id is not None or self.label is not None:
                raise ValueError("kind='part' must omit id and label")
        elif self.kind == "body":
            if self.id is None and self.label is None:
                raise ValueError(
                    "kind='body' requires id (positive body_id or -5778) or body label"
                )
            if self.id is not None and self.label is not None:
                raise ValueError("kind='body' accepts either id or label, not both")
        elif self.kind == "surface":
            if self.id is None or self.id < 0 or self.label is not None:
                raise ValueError("kind='surface' requires nonnegative surface id and no label")
        elif self.kind == "feature":
            if self.label is None and self.id is None:
                raise ValueError("kind='feature' requires label or nonnegative feature id")
            if self.label is not None and self.id is not None:
                raise ValueError("kind='feature' accepts either label or id, not both")
            if self.id is not None and self.id < 0:
                raise ValueError("kind='feature' id must be nonnegative")
        return self


class RecolorPartAssignment(StrictModel):
    target: RecolorPartTarget
    rgb: Annotated[list[float], Field(min_length=3, max_length=3)]

    @field_validator("rgb", mode="after")
    @classmethod
    def valid_rgb(cls, value: list[float]) -> list[float]:
        for ch in value:
            if isinstance(ch, bool) or not math.isfinite(ch) or not (0.0 <= ch <= 1.0):
                raise ValueError("rgb channels must be finite numbers in [0.0, 1.0]")
        return value


class RecolorPartOp(StrictModel):
    """Paint surfaces of a single managed part by part/body/feature/surface (FEAT-109)."""

    op: Literal["recolor_part"]
    assignments: Annotated[list[RecolorPartAssignment], Field(min_length=1, max_length=200)]
