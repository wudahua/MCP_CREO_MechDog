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
from creo_mechdog.surface_targets import SurfaceSelector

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


MATERIAL_FINISH_PRESETS: dict[str, dict[str, Any]] = {
    "default": {
        "ambient": 0.4,
        "diffuse": 0.7,
        "highlite": 0.5,
        "shininess": 0.4,
        "transparency": 0.0,
        "reflection": 0.0,
    },
    "matte": {
        "ambient": 0.45,
        "diffuse": 0.82,
        "highlite": 0.18,
        "shininess": 0.15,
        "transparency": 0.0,
        "reflection": 0.02,
        "highlight_color": [0.95, 0.95, 0.95],
    },
    "satin": {
        "ambient": 0.40,
        "diffuse": 0.75,
        "highlite": 0.42,
        "shininess": 0.45,
        "transparency": 0.0,
        "reflection": 0.08,
        "highlight_color": [0.95, 0.96, 0.98],
    },
    "gloss": {
        "ambient": 0.22,
        "diffuse": 0.48,
        "highlite": 0.92,
        "shininess": 0.90,
        "transparency": 0.0,
        "reflection": 0.35,
        "highlight_color": [0.96, 0.97, 1.0],
    },
    "piano_black": {
        "ambient": 0.20,
        "diffuse": 0.42,
        "highlite": 0.95,
        "shininess": 0.92,
        "transparency": 0.0,
        "reflection": 0.38,
        "highlight_color": [0.96, 0.97, 1.0],
    },
    "translucent": {
        "ambient": 0.35,
        "diffuse": 0.65,
        "highlite": 0.85,
        "shininess": 0.85,
        "transparency": 0.38,
        "reflection": 0.22,
        "highlight_color": [0.98, 0.99, 1.0],
    },
    "emissive": {
        "ambient": 0.95,
        "diffuse": 0.95,
        "highlite": 0.60,
        "shininess": 0.50,
        "transparency": 0.0,
        "reflection": 0.10,
    },
    "metallic": {
        "ambient": 0.30,
        "diffuse": 0.55,
        "highlite": 0.90,
        "shininess": 0.80,
        "transparency": 0.0,
        "reflection": 0.45,
    },
}

_MATERIAL_SCALAR_KEYS = (
    "ambient",
    "diffuse",
    "highlite",
    "shininess",
    "transparency",
    "reflection",
)


def resolve_material_spec(spec: Any, *, field: str = "material") -> dict[str, Any]:
    """Resolve a preset name or dict into explicit ProSurfaceAppearanceProps values."""
    if isinstance(spec, str):
        preset = spec.strip().lower()
        if preset not in MATERIAL_FINISH_PRESETS:
            raise ValueError(
                f"{field} finish preset must be one of {sorted(MATERIAL_FINISH_PRESETS)}; got {spec!r}"
            )
        return dict(MATERIAL_FINISH_PRESETS[preset])
    if not isinstance(spec, dict):
        raise ValueError(f"{field} must be a finish preset name or mapping of optical properties")
    allowed = {"finish", "highlight_color", *_MATERIAL_SCALAR_KEYS}
    unknown = set(spec) - allowed
    if unknown:
        raise ValueError(f"{field} contains unknown keys: {sorted(unknown)}")
    base: dict[str, Any] = {}
    if "finish" in spec and spec["finish"] is not None:
        base.update(resolve_material_spec(spec["finish"], field=f"{field}.finish"))
    for key in _MATERIAL_SCALAR_KEYS:
        if key in spec and spec[key] is not None:
            val = spec[key]
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(f"{field}.{key} must be a finite number in [0.0, 1.0]")
            fval = float(val)
            if not math.isfinite(fval) or not (0.0 <= fval <= 1.0):
                raise ValueError(f"{field}.{key} must be a finite number in [0.0, 1.0]")
            base[key] = fval
    if "highlight_color" in spec and spec["highlight_color"] is not None:
        hc = spec["highlight_color"]
        if not isinstance(hc, (list, tuple)) or len(hc) != 3:
            raise ValueError(f"{field}.highlight_color must be a 3-element [r, g, b] list")
        out_hc: list[float] = []
        for ch in hc:
            if isinstance(ch, bool) or not isinstance(ch, (int, float)):
                raise ValueError(
                    f"{field}.highlight_color channels must be finite numbers in [0, 1]"
                )
            fch = float(ch)
            if not math.isfinite(fch) or not (0.0 <= fch <= 1.0):
                raise ValueError(
                    f"{field}.highlight_color channels must be finite numbers in [0, 1]"
                )
            out_hc.append(fch)
        base["highlight_color"] = out_hc
    if not base:
        raise ValueError(f"{field} must specify finish or at least one optical property")
    return base


def validate_materials_map(
    materials: Any, families: dict[str, list[Any]] | None
) -> dict[str, dict[str, Any]] | None:
    if materials is None:
        return None
    if not isinstance(materials, dict):
        raise ValueError(
            "materials must be a mapping of family_name -> finish preset or optical dict"
        )
    resolved: dict[str, dict[str, Any]] = {}
    for key, spec in materials.items():
        if not isinstance(key, str) or not key:
            raise ValueError("materials keys must be non-empty strings")
        if families is not None and key not in families:
            raise ValueError(
                f"materials key {key!r} does not name a family; known families: {sorted(families)}"
            )
        resolved[key] = resolve_material_spec(spec, field=f"materials[{key!r}]")
    return resolved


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
    materials: dict[str, Any] | None = None
    # BUG-104: explicit escape hatch for checkpoints saved before FEAT-052
    # (no component ``appearance`` snapshot). It only relaxes that one gate;
    # ``random`` is a tool-level convenience and stays refused in a plan.
    refresh_baseline: bool = False

    @model_validator(mode="after")
    def recolor_request_valid(self):
        self.families, self.palette = validate_recolor_shape(self.families, self.palette)
        self.materials = validate_materials_map(self.materials, self.families)
        return self


class RecolorPartTarget(StrictModel):
    """Target selector for single-part coloring (FEAT-109)."""

    kind: Literal["part", "body", "feature", "surface"]
    id: int | None = None
    label: Label | None = None

    surface_selector: SurfaceSelector | None = None

    @model_validator(mode="after")
    def target_fields(self):
        if self.surface_selector is not None:
            if self.kind != "surface" or self.id is not None or self.label is not None:
                raise ValueError("surface_selector requires kind=surface and no id or label")
            return self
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
    material: str | dict[str, Any] | None = None

    @field_validator("rgb", mode="after")
    @classmethod
    def valid_rgb(cls, value: list[float]) -> list[float]:
        for ch in value:
            if isinstance(ch, bool) or not math.isfinite(ch) or not (0.0 <= ch <= 1.0):
                raise ValueError("rgb channels must be finite numbers in [0.0, 1.0]")
        return value

    @field_validator("material", mode="after")
    @classmethod
    def valid_material(cls, value: str | dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return resolve_material_spec(value, field="assignment.material")


class RecolorPartOp(StrictModel):
    """Paint surfaces of a single managed part by part/body/feature/surface (FEAT-109)."""

    op: Literal["recolor_part"]
    assignments: Annotated[list[RecolorPartAssignment], Field(min_length=1, max_length=200)]
