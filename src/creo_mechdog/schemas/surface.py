"""Surface fill, offset, thicken and solidify models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the quilt-to-surface and quilt-to-solid entries that
do not live in :mod:`creo_mechdog.surface_ops`."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, StrictInt, model_validator

from creo_mechdog.schema_base import Label, Positive, StrictModel
from creo_mechdog.schemas.entities import SketchRef
from creo_mechdog.surface_ops import quilt_reference_problem


class FillOp(StrictModel):
    op: Literal["surface_fill"]
    label: Label
    sketch: SketchRef
    follow_sketch: SketchRef | None = Field(
        default=None,
        description=(
            "FEAT-270: slave this fill's boundary sketch to another sketch with part "
            "relations (dimension by dimension, by creation order) so the fill follows "
            "edits of that sketch. Used for an associative open offset sheet: the two "
            "sketches must have the same dimension count and values."
        ),
    )
    as_quilt: Label | None = None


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


class SurfaceExtendOp(StrictModel):
    """Extend one or more one-sided boundary edges of a quilt (PRO_FEAT_EXTEND, v0.122.0).

    Select boundary edges explicitly via ``reference`` / ``edges``, or pass ``quilt``
    plus either ``edge_near=[x, y, z]`` (nearest one-sided boundary edge in mm) or
    ``all_boundary_edges=True``. Only Creo 10 empirically verified extend types are
    exposed: ``'same'`` (2, same curvature) and ``'tangent'`` (3, linear tangent).
    """

    op: Literal["surface_extend"]
    label: Label
    distance: Positive
    extend_type: Literal["same", "tangent"] = "same"
    flip: bool = False
    quilt: dict[str, Any] | None = None
    reference: dict[str, Any] | None = None
    edges: list[dict[str, Any] | int] | None = None
    edge_near: Annotated[list[float], Field(min_length=3, max_length=3)] | None = None
    all_boundary_edges: bool = False
    as_quilt: Label | None = None

    @model_validator(mode="after")
    def _validate_targets(self):
        if self.quilt is not None:
            problem = quilt_reference_problem(self.quilt, allow_datum_plane=False)
            if problem:
                raise ValueError(f"surface_extend quilt {problem}")
        has_explicit = self.reference is not None or (
            self.edges is not None and len(self.edges) > 0
        )
        has_quilt_sel = self.edge_near is not None or self.all_boundary_edges
        if self.edges is not None and len(self.edges) == 0:
            raise ValueError("surface_extend edges must be non-empty when provided")
        if self.reference is not None and self.edges is not None:
            raise ValueError("surface_extend accepts either reference or edges, not both")
        if has_explicit and has_quilt_sel:
            raise ValueError(
                "surface_extend cannot combine explicit reference/edges with edge_near/all_boundary_edges"
            )
        if self.edge_near is not None and self.all_boundary_edges:
            raise ValueError(
                "surface_extend accepts either edge_near or all_boundary_edges, not both"
            )
        if has_quilt_sel and self.quilt is None:
            raise ValueError("surface_extend edge_near/all_boundary_edges requires quilt reference")
        if not has_explicit and not has_quilt_sel:
            raise ValueError(
                "surface_extend requires reference/edges or quilt + (edge_near | all_boundary_edges=True)"
            )
        return self


class DeleteBodyOp(StrictModel):
    """Remove one or more active solid bodies (PRO_FEAT_REMOVEBODY, v0.122.0)."""

    op: Literal["delete_body"]
    label: Label
    body_label: str | None = None
    body_id: int | None = None
    bodies: list[str | StrictInt | dict[str, Any]] | None = None

    @model_validator(mode="after")
    def _validate_targets(self):
        provided = sum(
            [
                self.body_label is not None,
                self.body_id is not None,
                self.bodies is not None,
            ]
        )
        if provided == 0:
            raise ValueError(
                "delete_body requires at least one target via body_label, body_id, or bodies"
            )
        if self.body_label is not None and not self.body_label.strip():
            raise ValueError("delete_body body_label must be non-empty")
        if self.body_id is not None and self.body_id < 0:
            raise ValueError("delete_body body_id must be a nonnegative integer")
        if self.bodies is not None:
            if not self.bodies:
                raise ValueError("delete_body bodies list must be non-empty")
            for idx, entry in enumerate(self.bodies):
                if isinstance(entry, bool):
                    raise ValueError(f"delete_body bodies[{idx}] cannot be a boolean")
                if isinstance(entry, int):
                    if entry < 0:
                        raise ValueError(f"delete_body bodies[{idx}] id must be nonnegative")
                elif isinstance(entry, str):
                    if not entry.strip():
                        raise ValueError(f"delete_body bodies[{idx}] label must be non-empty")
                elif isinstance(entry, dict):
                    has_lbl = isinstance(entry.get("label"), str) and bool(entry["label"].strip())
                    has_id = (
                        isinstance(entry.get("id"), int)
                        and not isinstance(entry.get("id"), bool)
                        and entry["id"] >= 0
                    )
                    if not (has_lbl or has_id):
                        raise ValueError(
                            f"delete_body bodies[{idx}] object must contain non-empty 'label' or nonnegative 'id'"
                        )
                else:
                    raise ValueError(f"delete_body bodies[{idx}] must be a label, id, or object")
        return self


class DeleteQuiltOp(StrictModel):
    """Remove all surfaces of a target quilt (PRO_FEAT_RM_SURF, v0.122.0)."""

    op: Literal["delete_quilt"]
    label: Label
    reference: dict[str, Any]

    @model_validator(mode="after")
    def _validate_quilt_ref(self):
        problem = quilt_reference_problem(self.reference, allow_datum_plane=False)
        if problem:
            raise ValueError(f"delete_quilt reference {problem}")
        return self
