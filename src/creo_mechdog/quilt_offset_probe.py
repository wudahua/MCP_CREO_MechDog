"""FEAT-271 Task 3.2 private probe contracts. Never register in the public plan union."""

from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt, model_validator

from creo_mechdog.schema_base import Label, Positive, StrictModel

NonNegative = Annotated[int, Field(strict=True, ge=0)]
QuiltId = Annotated[NonNegative, Field(lt=2**31)]
Distance = Annotated[Positive, Field(strict=True)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class QuiltRef(StrictModel):
    kind: Literal["quilt"]
    id: QuiltId


class QuiltOffsetProbe(StrictModel):
    op: Literal["quilt_offset"]
    label: Label
    reference: QuiltRef
    distance: Distance
    # Only closed test fixtures with a verified outward normal are in scope.
    direction: Literal["outward", "inward"]


class Snapshot(StrictModel):
    revision: NonNegative
    source_quilt_id: QuiltId
    source_geometry_sha256: Digest
    nonempty_quilt_ids: list[QuiltId]
    solid_body_count: NonNegative

    @model_validator(mode="after")
    def valid_inventory(self):
        ids = self.nonempty_quilt_ids
        if self.source_quilt_id not in ids or len(ids) != len(set(ids)):
            raise ValueError("missing or ambiguous source quilt")
        return self


class OffsetReceipt(StrictModel):
    status: Literal["succeeded"]
    route: Literal["standard_quilt_offset"]
    feature_type: Literal["PRO_FEAT_OFFSET"]
    result_kind: Literal["quilt"]
    source_quilt_id: QuiltId
    quilt_id: QuiltId
    before: Snapshot
    after: Snapshot
    measured_normal_distance_mm: Distance
    direction: Literal["outward", "inward"]
    saved_file_reloaded_and_verified: StrictBool

    @model_validator(mode="after")
    def independent_quilt(self):
        a, b = self.before, self.after
        if not (
            self.source_quilt_id == a.source_quilt_id == b.source_quilt_id
            and a.source_geometry_sha256 == b.source_geometry_sha256
        ):
            raise ValueError("source quilt changed")
        if (
            self.quilt_id in a.nonempty_quilt_ids
            or set(b.nonempty_quilt_ids) != set(a.nonempty_quilt_ids) | {self.quilt_id}
            or a.solid_body_count != b.solid_body_count
        ):
            raise ValueError("expected exactly one new quilt and no new solid")
        if b.revision <= a.revision or not self.saved_file_reloaded_and_verified:
            raise ValueError("missing committed revision or reload proof")
        return self


class OffsetFailure(StrictModel):
    """Native rejection must preserve raw diagnostics and post-rollback observations."""

    status: Literal["failed"]
    reason: Literal[
        "invalid_source",
        "ambiguous_direction",
        "excessive_offset",
        "self_intersection",
        "regeneration_failed",
    ]
    stage: Annotated[str, Field(min_length=1)]
    api: Annotated[str, Field(min_length=1)]
    pro_error: StrictInt
    pro_error_list: list[dict]
    before: Snapshot
    after: Snapshot
    rollback_verified: StrictBool

    @model_validator(mode="after")
    def restored(self):
        if not self.rollback_verified or self.before != self.after:
            raise ValueError("rollback unverified or model state changed")
        return self
