"""Feature state and generic feature models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the feature target normalizer, the feature state
entry, the generic feature entry and the simple operation alias."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, field_validator, model_validator

from creo_mechdog.schema_base import Label, StrictModel


def _normalize_feature_target(value: Any) -> Any:
    # BUG-117 (0.19.3 feedback): a {kind:...} selection object used to fall
    # through to the union and surface two internal validator names, so the
    # caller could not tell which shape was legal. Refuse it by name here.
    if isinstance(value, dict):
        raise ValueError(
            "feature_state targets must be a list of feature label strings or nonnegative "
            'feature IDs, for example ["door_upper_neg", 6823]; a {kind:...} selection object '
            "is not accepted in targets"
        )
    if isinstance(value, bool):
        raise ValueError("Feature targets must be feature labels or nonnegative feature IDs")
    # A label always starts with a lowercase letter, so a digit-only string is
    # the stringified ID branch of the public label-or-ID contract (BUG-073).
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
        value = int(value)
    if type(value) is int and not 0 <= value <= 2147483647:
        raise ValueError("Feature targets must be nonnegative 32-bit integers")
    return value


FeatureTarget = Annotated[Label | int, BeforeValidator(_normalize_feature_target)]


class FeatureStateOp(StrictModel):
    op: Literal["feature_state"]
    action: Literal["delete", "suppress", "resume"]
    targets: Annotated[list[FeatureTarget], Field(min_length=1, max_length=100)]
    include_dependencies: Annotated[
        bool,
        Field(
            default=True,
            description=(
                "Feedback 2026-12-03 S8: dependency expansion is on by default. Creo also "
                "deletes/suppresses auto-created (no_name) support datums that the first "
                "dependency listing does not name, so requiring the caller to re-submit the "
                "listed ids made every delete a two-step failure. Set false to keep the old "
                "explicit-two-step behaviour."
            ),
        ),
    ] = True
    purge_label: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "FEAT-149: when true with action='delete', release the deleted feature labels "
                "instead of recording tombstones so the same labels can be reused for a clean "
                "rebuild. Default false keeps tombstone protection."
            ),
        ),
    ] = False
    clean_orphan_bodies: Annotated[
        bool,
        Field(
            default=True,
            description=(
                "BUG-324: when true with action='delete', automatically delete orphan empty "
                "solid bodies (without_material) left behind after feature deletion while "
                "preserving at least one body."
            ),
        ),
    ] = True
    clean_orphan_datums: Annotated[
        bool,
        Field(
            default=True,
            description=(
                "FEAT-114: when true with action='delete', automatically delete non-system "
                "companion datum planes whose only children were the deleted feature(s) "
                "(preserving any datum still referenced by another remaining feature)."
            ),
        ),
    ] = True

    @field_validator("include_dependencies", "purge_label", mode="before")
    @classmethod
    def strict_bool_flags(cls, value: Any) -> Any:
        if type(value) is not bool:
            raise ValueError("include_dependencies and purge_label must be true or false")
        return value

    @model_validator(mode="after")
    def distinct_targets(self):
        if self.purge_label and self.action != "delete":
            raise ValueError("purge_label=true is only valid with action='delete'")
        keys = [("label", t) if isinstance(t, str) else ("id", t) for t in self.targets]
        if len(keys) != len(set(keys)):
            raise ValueError("feature_state targets must be distinct")
        return self


class GenericFeatureOp(StrictModel):
    op: Literal["feature_tree"]
    label: Label
    tree: dict[str, Any]

    @model_validator(mode="after")
    def valid_tree(self):
        count = 0

        def walk(node, depth=0):
            nonlocal count
            count += 1
            if depth > 40 or count > 5000:
                raise ValueError("Element tree exceeds 40 levels or 5000 nodes")
            if not isinstance(node, dict) or set(node) - {
                "id",
                "integer",
                "double",
                "string",
                "reference",
                "references",
                "curve_collection",
                "children",
            }:
                raise ValueError("Invalid element tree node fields")
            identifier = node.get("id")
            if not (
                type(identifier) is int
                or isinstance(identifier, str)
                and re.fullmatch(r"PRO_[A-Z0-9_]+", identifier)
            ):
                raise ValueError("Element id must be a native integer or SDK constant name")
            if (
                sum(
                    k in node
                    for k in (
                        "integer",
                        "double",
                        "string",
                        "reference",
                        "references",
                        "curve_collection",
                    )
                )
                > 1
            ):
                raise ValueError("Element node may have only one value type")
            if "integer" in node and not (
                type(node["integer"]) is int
                or isinstance(node["integer"], str)
                and re.fullmatch(r"PRO_[A-Z0-9_]+", node["integer"])
            ):
                raise ValueError("Invalid integer element value")
            if "double" in node and type(node["double"]) not in (float, int):
                raise ValueError("Invalid double element value")
            if "string" in node and (
                not isinstance(node["string"], str) or len(node["string"]) > 4096
            ):
                raise ValueError("Invalid string element value")
            if not isinstance(node.get("children", []), list):
                raise ValueError("Element children must be a list")
            for child in node.get("children", []):
                walk(child, depth + 1)

        walk(self.tree)
        return self


class SimpleOp(StrictModel):
    op: Literal["regenerate", "save"]
    reload_components: bool = False
    rebind_by_name: bool = False
    component_source_overrides: dict[str, str] | None = None

    @model_validator(mode="after")
    def _validate_reload_components(self) -> SimpleOp:
        if (
            self.reload_components
            or self.rebind_by_name
            or self.component_source_overrides is not None
        ) and self.op != "regenerate":
            raise ValueError(
                "reload_components, rebind_by_name and component_source_overrides are only valid "
                "for op='regenerate'"
            )
        if self.component_source_overrides is not None:
            if not self.component_source_overrides:
                raise ValueError("component_source_overrides must be a non-empty mapping when set")
            for k, v in self.component_source_overrides.items():
                if (
                    not isinstance(k, str)
                    or not k.strip()
                    or not isinstance(v, str)
                    or not v.strip()
                ):
                    raise ValueError(
                        "component_source_overrides keys (label or old source_model_id) and "
                        "values (new source_model_id) must be non-empty strings"
                    )
        if self.rebind_by_name or self.component_source_overrides:
            self.reload_components = True
        return self
