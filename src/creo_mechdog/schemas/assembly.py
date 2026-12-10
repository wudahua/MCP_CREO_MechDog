"""Assembly operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the assembly constraint model and the assemble,
component placement, component constraint and component removal entries."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from creo_mechdog import assembly_constraints, geometry_selectors
from creo_mechdog.schema_base import Label, StrictModel
from creo_mechdog.schemas.entities import _LABEL_PATTERN
from creo_mechdog.schemas.transform import AssemblyPose


class AssemblyConstraint(StrictModel):
    type: Literal[
        "mate",
        "align",
        "mate_offset",
        "align_offset",
        "insert",
        "csys",
        # DEV-089 T5 relationship words; normalized to a proven native type or
        # refused with the named evidence gap before dispatch.
        "coincident",
        "concentric",
        "parallel",
        "distance",
        # Wave 3 / B5: additional native Creo assembly constraints
        "angle",
        "tangent",
        "perpendicular",
    ]
    assembly_reference: dict[str, Any]
    component_reference: dict[str, Any]
    offset: float = 0
    assembly_side: Literal["yellow", "red", "none"] = "yellow"
    component_side: Literal["yellow", "red", "none"] = "yellow"
    # T09: explicit same-level sibling component for the assembly side. Omitted
    # means the assembly's own geometry; identity is never inferred from an
    # item_id found in another model. A digit-only string is the stringified ID
    # branch of the public label-or-ID contract (BUG-073).
    assembly_component: Any = None

    @field_validator("assembly_component", mode="before")
    @classmethod
    def valid_assembly_component(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
            value = int(value)
        if type(value) is int:
            if not 0 <= value <= 2147483647:
                raise ValueError("assembly_component IDs must be nonnegative 32-bit integers")
            return value
        if isinstance(value, str) and re.fullmatch(_LABEL_PATTERN, value):
            return value
        raise ValueError(
            "assembly_component must be a component label starting with a lowercase letter "
            "([a-z0-9_], at most 28 characters) or a nonnegative feature ID"
        )

    @model_validator(mode="after")
    def offset_matches_type(self):
        # DEV-089 T5: relationship words become a proven native type, or are
        # refused with the specific missing evidence. Normalize before the
        # offset rule so "coincident with offset" is judged as mate, not as a
        # separate type that silently keeps the value.
        if self.type in assembly_constraints.SEMANTIC_TYPES:
            normalized = assembly_constraints.normalize_constraint_type(
                {
                    "type": self.type,
                    "assembly_reference": self.assembly_reference,
                    "component_reference": self.component_reference,
                }
            )
            self.type = normalized["type"]
            # FEAT-068 A1: keep the validated selector (coordinate_space,
            # tolerance, unit axis) so the dispatched job is the one checked.
            self.assembly_reference = normalized["assembly_reference"]
            self.component_reference = normalized["component_reference"]
        # BUG-132: coaxial='any' relaxes "exactly one cylinder" to "any coaxial
        # cylinder piece", which is only meaningful for insert/concentric. A
        # mate/coincident reference must still name one planar face.
        for key in ("assembly_reference", "component_reference"):
            reference = getattr(self, key)
            if (
                isinstance(reference, dict)
                and reference.get("kind") == geometry_selectors.GEOMETRY_SELECTOR_KIND
                and reference.get("coaxial") is not None
                and self.type != "insert"
            ):
                raise ValueError(
                    f"constraint.{key}.coaxial='any' is only valid on an insert/concentric "
                    f"constraint; type '{self.type}' must name one face"
                )
        # DEV-089 T2 / BUG-041: PRO_ASM_MATE and PRO_ASM_ALIGN have no offset in
        # Creo. The executor used to store the value anyway, so a request that
        # read as "mate with offset 25" was solved as a zero-offset mate. Refuse
        # the ambiguous pair instead of silently dropping or reinterpreting it.
        if self.type in ("mate", "align") and abs(self.offset) > 1e-12:
            raise ValueError(
                f"Assembly constraint type '{self.type}' has no offset; offset={self.offset} "
                "would be stored but not applied. Use 'mate_offset' or 'align_offset' with the "
                "same references, or set offset=0"
            )
        if self.type in ("insert", "csys", "tangent", "perpendicular") and abs(self.offset) > 1e-12:
            raise ValueError(
                f"Assembly constraint type '{self.type}' has no offset; offset={self.offset} "
                "would be stored but not applied. Remove the offset or use mate_offset/"
                "align_offset/angle"
            )
        return self

    @model_validator(mode="after")
    def assembly_selector_needs_component(self):
        # BUG-132: an assembly model itself has no solid faces or edges, so a
        # geometry_selector on the assembly side enumerates zero items unless
        # assembly_component names the placed component that owns the geometry.
        # Name the missing field here instead of letting the native side report
        # "matched none of the 0 planar/cylindrical model faces".
        reference = self.assembly_reference
        if (
            isinstance(reference, dict)
            and reference.get("kind") == geometry_selectors.GEOMETRY_SELECTOR_KIND
            and self.assembly_component is None
        ):
            raise ValueError(
                "constraint.assembly_reference is a geometry_selector, but "
                "constraint.assembly_component is missing. The assembly itself has no solid "
                "faces or edges, so the selector would enumerate 0 items. Set "
                "assembly_component to the placed component label or feature id that owns this "
                "geometry"
            )
        return self


class AssembleOp(AssemblyPose):
    op: Literal["assemble_component"]
    label: Label
    source_model_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    placement: Literal["fixed", "default", "constraints", "packaged"] = "fixed"
    constraints: list[AssemblyConstraint] = Field(
        default=[],
        description=(
            "DEV-092/T4: constraints for the new component's own placement, written once as a "
            "single group. There is no 20-item cap here: the 20-item cap belongs to "
            "component_constraints, which rewrites one existing component's group."
        ),
    )
    # T09 replay plans bind the source revision and digest they were planned
    # against; admission and the native executor re-check them before use.
    rebuild_binding: dict[str, Any] | None = None

    @model_validator(mode="after")
    def placement_valid(self):
        if self.placement == "constraints" and not self.constraints:
            raise ValueError("Constraint placement needs constraints")
        if self.placement != "constraints" and self.constraints:
            raise ValueError("Use placement=constraints when providing constraints")
        return self


class ComponentPlacementOp(AssemblyPose):
    op: Literal["component_placement"]
    component: str | int


class ComponentConstraintsOp(StrictModel):
    op: Literal["component_constraints"]
    component: str | int
    constraints: Annotated[
        list[AssemblyConstraint],
        Field(
            min_length=1,
            max_length=20,
            description=(
                "DEV-092/T4: the complete constraint group for this one component. Every call "
                "replaces the whole group (ProAsmcompConstraintsSet): constraints from a previous "
                "call are not appended, and a previous FIX placement is replaced. Keep each "
                "component in its own operation instead of treating 20 as a per-assembly limit."
            ),
        ),
    ]


class RemoveComponentOp(StrictModel):
    op: Literal["remove_component"]
    component: str | int | None = None
    component_label: Label | None = Field(default=None, alias="label", exclude=True)

    @model_validator(mode="after")
    def resolve_component_reference(self):
        if (self.component is None) == (self.component_label is None):
            raise ValueError("Provide exactly one of component or label")
        if self.component is None:
            self.component = self.component_label
        return self


class ReplaceComponentOp(AssemblyPose):
    """BUG-167: replace an existing assembly component with a new source model."""

    op: Literal["replace_component"]
    component: str | int
    label: Label | None = None
    source_model_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    placement: Literal["fixed", "default", "constraints", "packaged"] = "fixed"
    constraints: list[AssemblyConstraint] = []


class AssemblyPatternOp(AssemblyPose):
    """BUG-164: linear or circular assembly component array expanding to assemble_component ops."""

    op: Literal["assembly_pattern"]
    label: Label
    source_model_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    mode: Literal["linear", "circular"] = "linear"
    count: Annotated[int, Field(ge=2, le=200)] = 2
    direction: list[float] | None = None
    spacing: Annotated[float | None, Field(default=None, gt=0, le=100000)] = None
    axis_origin: list[float] = [0.0, 0.0, 0.0]
    axis: list[float] | None = None
    increment_deg: float | None = None

    @model_validator(mode="after")
    def valid_pattern(self):
        if self.mode == "linear":
            if self.direction is None or len(self.direction) != 3 or self.spacing is None:
                raise ValueError("linear assembly_pattern requires direction ([x,y,z]) and spacing")
        else:
            if self.axis is None or len(self.axis) != 3 or self.increment_deg is None:
                raise ValueError(
                    "circular assembly_pattern requires axis ([x,y,z]) and increment_deg"
                )
        return self


class CheckInterferenceOp(StrictModel):
    """Wave 3 / A7: native assembly solid interference check via ProFitGlobalinterferenceCompute."""

    op: Literal["check_interference"]
    include_subassemblies: bool = False


class SetMaterialOp(StrictModel):
    """Wave 3 / A7 + BUG-147: assign native material & density to a part via ProMaterialCreate."""

    op: Literal["set_material"]
    name: Annotated[str, Field(min_length=1, max_length=31)]
    density_g_cm3: Annotated[float, Field(gt=0, le=50.0)]
    young_modulus_mpa: Annotated[float | None, Field(default=None, gt=0)] = None
    poisson_ratio: Annotated[float | None, Field(default=None, gt=0, lt=0.5)] = None
