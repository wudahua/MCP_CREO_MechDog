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
        # FEAT-225: SolidWorks lock / fixed pose semantic alias -> PRO_ASM_FIX
        "lock",
        "fixed",
    ]
    assembly_reference: dict[str, Any] | None = None
    component_reference: dict[str, Any] | None = None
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
        # FEAT-225: 'lock' / 'fixed' folds into PRO_ASM_FIX without requiring
        # face/edge references; reject non-zero offsets.
        if self.type in ("lock", "fixed"):
            if abs(self.offset) > 1e-12:
                raise ValueError(
                    f"Assembly constraint type '{self.type}' has no offset; remove offset or set 0"
                )
            return self
        if self.assembly_reference is None or self.component_reference is None:
            raise ValueError(
                f"Assembly constraint type '{self.type}' requires both assembly_reference "
                "and component_reference"
            )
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


def _has_non_identity_pose(pose: AssemblyPose) -> bool:
    """Return True when an AssemblyPose requests a non-zero translation or non-identity rotation."""
    if any(abs(float(v)) > 1e-12 for v in pose.translation):
        return True
    if pose.rotation is not None and any(abs(float(v)) > 1e-12 for v in pose.rotation):
        return True
    if pose.rotation_matrix is not None:
        identity = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        for row, id_row in zip(pose.rotation_matrix, identity):
            if any(abs(float(a) - b) > 1e-12 for a, b in zip(row, id_row)):
                return True
    return False


class AssembleOp(AssemblyPose):
    op: Literal["assemble_component"]
    label: Label
    source_model_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    reuse_snapshot: bool | None = Field(
        default=None,
        description=(
            "FEAT-124: when omitted or true (native default), reuse one verified frozen snapshot "
            "per (source_model_id, revision) across repeated instances in the same assembly."
        ),
    )
    placement: Literal["fixed", "default", "constraints", "packaged", "fixed_with_constraints"] = (
        Field(
            default="fixed",
            description=(
                "Component placement mode: 'fixed' (default) applies translation/rotation/rotation_matrix "
                "and freezes the component with PRO_ASM_FIX; 'fixed_with_constraints' (FEAT-213) locks "
                "the authoritative pose with PRO_ASM_FIX AND records the supplied constraints as "
                "non-solving inactive constraints (PRO_ASM_CONSTR_ATTR_INACTIVE) so mates are preserved "
                "in the Creo assembly tree without altering the transform; 'packaged' applies the pose "
                "with zero constraints (first component must still use a real placement such as 'fixed' "
                "or 'default'); 'default' snaps the component CSYS to the assembly origin "
                "(PRO_ASM_DEF_PLACEMENT) and rejects non-zero translation or non-identity "
                "rotation/rotation_matrix; 'constraints' solves explicit mate/align/insert/csys constraints."
            ),
        )
    )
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
        if self.placement in ("constraints", "fixed_with_constraints") and not self.constraints:
            raise ValueError(f"placement='{self.placement}' needs constraints")
        if self.placement not in ("constraints", "fixed_with_constraints") and self.constraints:
            raise ValueError(
                "Use placement='constraints' or placement='fixed_with_constraints' when providing constraints"
            )
        if self.placement == "default" and _has_non_identity_pose(self):
            raise ValueError(
                "placement='default' aligns the component to the assembly origin "
                "(PRO_ASM_DEF_PLACEMENT) and ignores translation/rotation/rotation_matrix. "
                "Use placement='fixed' (or placement='packaged') when specifying a non-identity "
                "pose, or omit translation/rotation/rotation_matrix to place at the assembly origin."
            )
        return self


class ComponentPlacementOp(AssemblyPose):
    op: Literal["component_placement"]
    component: str | int


class ComponentConstraintsOp(StrictModel):
    op: Literal["component_constraints"]
    component: str | int
    preserve_fixed_pose: bool = Field(
        default=False,
        description=(
            "FEAT-213: when true, keeps the component's authoritative pose locked with PRO_ASM_FIX "
            "and records the supplied constraints as non-solving inactive constraints "
            "(PRO_ASM_CONSTR_ATTR_INACTIVE) in the Creo assembly tree instead of replacing FIX "
            "with solved constraints."
        ),
    )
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

    @model_validator(mode="after")
    def placement_valid(self):
        if self.placement == "default" and _has_non_identity_pose(self):
            raise ValueError(
                "placement='default' aligns the component to the assembly origin "
                "(PRO_ASM_DEF_PLACEMENT) and ignores translation/rotation/rotation_matrix. "
                "Use placement='fixed' (or placement='packaged') when specifying a non-identity "
                "pose, or omit translation/rotation/rotation_matrix to place at the assembly origin."
            )
        return self


class AssemblyPatternOp(AssemblyPose):
    """BUG-164 / BUG-312: linear or circular assembly component array expanding to assemble_component ops."""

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
    full_circle: bool = False
    total_angle_deg: Annotated[float | None, Field(default=None, ge=-360, le=360)] = None
    skip_instances: list[Annotated[int, Field(ge=1, le=200)]] = []

    @model_validator(mode="after")
    def valid_pattern(self):
        import math

        if self.skip_instances:
            invalid = [idx for idx in self.skip_instances if idx < 1 or idx > self.count]
            if invalid:
                raise ValueError(
                    f"assembly_pattern skip_instances must be within 1..{self.count} "
                    f"(got {invalid})"
                )
            deduped = sorted(set(self.skip_instances))
            if len(deduped) >= self.count:
                raise ValueError(
                    "assembly_pattern skip_instances cannot skip every instance "
                    f"(count={self.count}, skipped={len(deduped)})"
                )
            self.skip_instances = deduped

        if self.mode == "linear":
            if self.full_circle or self.total_angle_deg is not None:
                raise ValueError(
                    "full_circle and total_angle_deg are only valid for mode='circular'"
                )
            if self.direction is None or len(self.direction) != 3 or self.spacing is None:
                raise ValueError("linear assembly_pattern requires direction ([x,y,z]) and spacing")
            d_len = math.sqrt(sum(float(c) * float(c) for c in self.direction))
            if not math.isfinite(d_len) or d_len <= 1e-12:
                raise ValueError("linear assembly_pattern direction must be non-zero")
        else:
            if self.axis is None or len(self.axis) != 3:
                raise ValueError("circular assembly_pattern requires axis ([x,y,z])")
            a_len = math.sqrt(sum(float(c) * float(c) for c in self.axis))
            if not math.isfinite(a_len) or a_len <= 1e-12:
                raise ValueError("circular assembly_pattern axis must be non-zero")
            specs = sum(
                (
                    self.increment_deg is not None,
                    bool(self.full_circle),
                    self.total_angle_deg is not None,
                )
            )
            if specs != 1:
                raise ValueError(
                    "circular assembly_pattern requires exactly one of increment_deg, "
                    "full_circle=true, or total_angle_deg"
                )
            if self.full_circle:
                self.increment_deg = 360.0 / float(self.count)
            elif self.total_angle_deg is not None:
                if abs(float(self.total_angle_deg)) < 1e-8:
                    raise ValueError("circular assembly_pattern total_angle_deg must be nonzero")
                self.increment_deg = float(self.total_angle_deg) / float(self.count - 1)
            elif self.increment_deg is None or not math.isfinite(float(self.increment_deg)):
                raise ValueError("circular assembly_pattern increment_deg must be finite")
        return self


ComponentRef = (
    Annotated[str, Field(min_length=1, pattern=r"^\S+$")]
    | Annotated[list[Annotated[int, Field(strict=True, ge=1)]], Field(min_length=1, max_length=25)]
)


class ClearancePair(StrictModel):
    a: ComponentRef
    b: ComponentRef
    min_ok_mm: float | None = Field(None, ge=0, allow_inf_nan=False)
    max_ok_mm: float | None = Field(None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_pair(self):
        if (
            self.a == self.b
            or (self.min_ok_mm is None) != (self.max_ok_mm is None)
            or (self.min_ok_mm is not None and self.min_ok_mm > self.max_ok_mm)
        ):
            raise ValueError("need distinct components and ordered clearance limits")
        return self


class CheckInterferenceOp(StrictModel):
    """Wave 3 / A7: native assembly solid interference check via ProFitGlobalinterferenceCompute."""

    op: Literal["check_interference"]
    pairs: list[ClearancePair] | None = Field(None, min_length=1, max_length=128)
    include_subassemblies: bool = False


class SetMaterialOp(StrictModel):
    """Wave 3 / A7 + BUG-147: assign native material & density to a part via ProMaterialCreate."""

    op: Literal["set_material"]
    name: Annotated[str, Field(min_length=1, max_length=31)]
    density_g_cm3: Annotated[float, Field(gt=0, le=50.0)]
    young_modulus_mpa: Annotated[float | None, Field(default=None, gt=0)] = None
    poisson_ratio: Annotated[float | None, Field(default=None, gt=0, lt=0.5)] = None
