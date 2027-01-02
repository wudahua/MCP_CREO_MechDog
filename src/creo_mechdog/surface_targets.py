"""Resolve a single solid face from the locked inspection before dispatch."""

from typing import Any

from pydantic import field_validator

from creo_mechdog.schema_base import Label, StrictModel


class SurfaceSelector(StrictModel):
    feature: Label | None = None
    surface_filter: dict[str, Any]

    @field_validator("surface_filter")
    @classmethod
    def check_filter(cls, value: dict[str, Any]) -> dict[str, Any]:
        from creo_mechdog.model_queries import _validate_surface_filter

        parsed = _validate_surface_filter(value)
        if not parsed.keys() & {"normal", "axis", "type", "radius_mm", "body_id"}:
            raise ValueError("surface_filter requires a geometric criterion")
        if parsed["axis_tolerance_deg"] > 180:
            raise ValueError("axis_tolerance_deg cannot exceed 180")
        return value


def resolve_surface_targets(
    operations: list[dict[str, Any]], model: dict | None, aliases: dict
) -> list[dict[str, Any]]:
    """Replace semantic targets on validated plan copies, returning ordered audit records."""
    from creo_mechdog.inspection_refs import full_inspection
    from creo_mechdog.model_queries import (
        _matches_surface_filter,
        _surface_owner_map,
        _validate_surface_filter,
    )

    audit = []
    snapshot = None
    for index, op in enumerate(operations):
        if op["op"] not in ("project_curve", "recolor_part"):
            continue
        items = [op] if op["op"] == "project_curve" else op["assignments"]
        for slot, item in enumerate(items):
            target = item["target"]
            selector = target.get("surface_selector")
            if selector is None:
                continue
            if index and any(previous["op"] != "recolor_part" for previous in operations[:index]):
                raise ValueError(
                    "resolve surface_selector in a separate plan after geometry changes"
                )
            if snapshot is None:
                snapshot = full_inspection(model)
                if (
                    not model
                    or not snapshot
                    or snapshot.get("healthy") is not True
                    or snapshot.get("inspection_available") is not True
                    or snapshot.get("inspection_source")
                    not in {"saved_reloaded", "memory_verified"}
                    or not snapshot.get("surfaces")
                ):
                    raise ValueError("surface_selector requires a verified solid snapshot")
                owners = _surface_owner_map(snapshot, aliases)
            query = SurfaceSelector.model_validate(selector)
            flt = _validate_surface_filter(query.surface_filter)
            if query.feature and query.feature not in aliases:
                raise ValueError(f"surface_selector matched 0 features for {query.feature}")
            ids = [
                face["id"]
                for face in snapshot["surfaces"]
                if type(face.get("id")) is int
                and face["id"] >= 0
                and (not query.feature or owners.get(face["id"], (None, None))[1] == query.feature)
                and _matches_surface_filter(face, flt)
            ]
            if len(ids) != 1:
                raise ValueError(
                    f"surface_selector requires exactly one solid face, matched {len(ids)}"
                )
            item["target"] = {"kind": "surface", "id": ids[0]}
            audit.append(
                {
                    "operation_index": index,
                    "slot": slot,
                    "selector": selector,
                    "surface_ids": ids,
                    "revision": model["revision"],
                    "model_id": model["model_id"],
                }
            )
    return audit
