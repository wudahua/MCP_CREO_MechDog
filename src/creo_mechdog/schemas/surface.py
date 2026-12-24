"""Surface fill, offset, thicken and solidify models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the quilt-to-surface and quilt-to-solid entries that
do not live in :mod:`creo_mechdog.surface_ops`."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from creo_mechdog.schema_base import Label, Positive, StrictModel
from creo_mechdog.schemas.entities import SketchRef
from creo_mechdog.surface_ops import quilt_reference_problem


class FillOp(StrictModel):
    op: Literal["surface_fill"]
    label: Label
    sketch: SketchRef


class ThickenOp(StrictModel):
    """Thicken a quilt into a solid shell (or cut material).

    ``new_body=True`` (``mode='add'`` only) activates a fresh solid body via
    ``ProSolidBodyCreate`` + ``ProSolidDefaultBodySet`` before creating the
    thicken feature so it cannot silently merge into the previously active body
    (BUG-341). ``body_id``/``body_label``/``new_body_verified`` are returned in the
    receipt. For ``redefine_solidify_body``, thicken features do not expose a
    redefinable ``PRO_E_BODY`` branch; recreate with ``new_body=True`` instead.
    """

    op: Literal["thicken"]
    label: Label
    reference: dict[str, Any]
    thickness: Annotated[
        float,
        Field(
            gt=0,
            description=(
                "Wall thickness in mm (>0). For side='symmetric' this is the TOTAL wall "
                "thickness (thickness/2 on each side of the quilt; measured on Creo: "
                "thickness=2 gives z in [-1,+1] around a z=0 quilt). To get T per side "
                "pass thickness=2*T."
            ),
        ),
    ]
    side: Annotated[
        Literal["positive", "negative", "symmetric"],
        Field(
            description=(
                "positive/negative thicken to one side (total = thickness); symmetric "
                "thickens both sides equally (total = thickness). Note CrossCAD IR "
                "thicken side='both' means T per side (total 2T) and compiles to symmetric 2T."
            )
        ),
    ] = "symmetric"
    mode: Literal["add", "cut"] = "add"
    new_body: Annotated[
        bool,
        Field(
            description=(
                "If True (mode='add' only), place the thickened solid in its own new body "
                "and make that body active. cut+new_body is rejected before submission."
            )
        ),
    ] = False

    @model_validator(mode="after")
    def mode_must_support_thickening(self):
        if self.new_body and self.mode != "add":
            raise ValueError(
                "thicken new_body=True requires mode='add' (a cut removes material from an "
                "existing body and cannot create a new solid body)"
            )
        return self


class SurfaceOffsetOp(StrictModel):
    op: Literal["surface_offset"]
    label: Label
    reference: dict[str, Any]
    distance: Positive
    side: Literal["positive", "negative"] = "positive"

    @model_validator(mode="after")
    def reference_is_a_quilt(self):
        # FEAT-039/S07: an offset acts on a surface, so the reference must be a
        # quilt; a body or a datum plane is refused before a job exists.
        problem = quilt_reference_problem(self.reference, allow_datum_plane=False)
        if problem:
            raise ValueError(f"surface_offset reference {problem}")
        return self


class SolidifyOp(StrictModel):
    op: Literal["solidify"]
    label: Label
    reference: dict[str, Any]
    side: Literal["positive", "negative"] = "positive"
    mode: Literal["add", "cut"] = "add"
    new_body: bool = False

    @model_validator(mode="after")
    def reference_matches_mode(self):
        # FEAT-039/S06: adding a solid needs one quilt; a body is not a quilt
        # and the boolean body tools cannot stand in for the quilt semantics.
        # The cut mode trims a solid with a datum plane and keeps its own
        # reference spellings.
        if self.mode == "add":
            problem = quilt_reference_problem(self.reference, allow_datum_plane=False)
            if problem:
                raise ValueError(f"solidify reference {problem}")
        return self


class RedefineSolidifyBodyOp(StrictModel):
    """FEAT-070: rebuild an invalid body reference on an existing solidify/patch.

    When a solidify (实体化/patch) feature carries a stale PRO_E_BODY_SELECT
    reference (status PRO_REF_INVALID) Creo self-locks the feature GUI and the
    model refuses to regenerate. This operation redefines the feature's body
    options through Toolkit, pointing PRO_E_BODY_SELECT at a resolvable body (or
    switching to a fresh body with body_strategy='new').
    """

    op: Literal["redefine_solidify_body"]
    feature: str | int
    body_strategy: Literal["existing", "body_id", "new"] = "existing"
    body_id: int | None = None

    @model_validator(mode="after")
    def _validate_body_id(self):
        if self.body_strategy == "body_id":
            if self.body_id is None or self.body_id < 0:
                raise ValueError(
                    "redefine_solidify_body requires a non-negative body_id when "
                    "body_strategy='body_id'"
                )
        elif self.body_id is not None:
            raise ValueError(
                "redefine_solidify_body body_id is only allowed with body_strategy='body_id'"
            )
        return self
