"""Offline PS5 V2 chain and normalized live evidence checks."""

import math

from creo_mechdog.schema import validate_operations


def validate_v2_chain(part_plans):
    """Check per-part alias scope across reloads. Return the part operation count."""
    total = 0
    for stages in part_plans.values():
        active, declared = set(), {}

        def walk(node):
            if isinstance(node, list):
                for child in node:
                    walk(child)
            if not isinstance(node, dict):
                return
            if {"edge_id", "quilt_id", "edge_ids", "quilt_ids"} & node.keys() or (
                node.get("kind") in ("edge", "quilt") and "id" in node
            ):
                raise ValueError("hard-coded topology")
            if node.get("kind") == "quilt_alias" and node.get("alias") not in active:
                raise ValueError("inactive alias")
            for child in node.values():
                walk(child)

        for stage in stages:
            validate_operations(stage)
            total += len(stage)
            for op in stage:
                walk(op)
                if op["op"] in (
                    "quilt_merge",
                    "surface_trim",
                    "surface_round",
                    "surface_extend",
                    "delete_quilt",
                    "solidify",
                    "thicken",
                ):
                    for key in (
                        ("target", "reference", "tool")
                        if op["op"] == "quilt_merge"
                        else ("target", "reference")
                    ):
                        ref = op.get(key, {})
                        if ref.get("kind") == "quilt_alias":
                            if ref["alias"] not in active:
                                raise ValueError("alias consumed twice")
                            active.remove(ref["alias"])
                if op["op"] == "feature_state" and op["action"] in ("delete", "suppress"):
                    targets = op["targets"]
                    active = {a for a in active if declared[a] not in targets}
                if "as_quilt" in op:
                    alias = op["as_quilt"]
                    if alias in declared:
                        raise ValueError("alias reused")
                    declared[alias] = op["label"]
                    active.add(alias)
    if total < 30:
        raise ValueError("short chain")
    return total


def complete_v2(plan, evidence):
    """Fail closed on incomplete, nonfinite or incorrectly typed evidence."""

    def number(x):
        return type(x) in (int, float) and math.isfinite(x)

    def count(x, minimum):
        return type(x) is int and x >= minimum

    try:
        parts = plan["part_plans"]
        required = plan["assembly"]
        reload_key = "saved_file_reloaded_and_verified"
        for name in parts:
            part = evidence["parts"][name]
            if not (
                part[reload_key] is True
                and part["single_material_solid"] is True
                and count(part["cross_reload_continuations"], 1)
                and part["alias_resolved"] is True
            ):
                return False
        for key, (value, tol) in plan["touchpad"].items():
            measured = evidence["touchpad"][key]
            if not number(measured) or abs(measured - value) > tol + 1e-10:
                return False
        asm = evidence["assembly"]
        for pair, (low, high) in required["gaps_mm"].items():
            gap = asm["gaps_mm"][pair]
            if not number(gap) or not low <= gap <= high:
                return False
        selectors = evidence["selectors"]
        return (
            len(parts) == len(evidence["parts"]) == required["parts"]
            and count(
                evidence["total_write_ops"],
                max(plan["min_total_write_ops"], validate_v2_chain(parts)),
            )
            and count(evidence["hardcoded_topology_ids"], 0)
            and evidence["hardcoded_topology_ids"] == plan["hardcoded_topology_ids"]
            and sum(p["cross_reload_continuations"] for p in evidence["parts"].values())
            >= plan["cross_reload_continuations"]
            and asm[reload_key] is True
            and asm["exact"] is True
            and count(asm["unexpected_interferences"], 0)
            and asm["unexpected_interferences"] == required["unexpected_interferences"]
            and asm["two_tone"] is True
            and evidence["round_verified"] in ("conic", "chordal")
            and len(
                [
                    k
                    for k in (
                        "bbox_slice_edges",
                        "facing_direction_edges",
                        "shared_interface_edges",
                        "open_loop_nearest",
                    )
                    if count(selectors.get(k), 1)
                ]
            )
            >= plan["min_selector_types"]
            and all(evidence["jpeg_reviewed"][v] is True for v in plan["views"])
        )
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return False


def creo10_part_plans(plan):
    """Bind the lower rim from adjacent face normals and its front midpoint."""
    from copy import deepcopy

    parts = deepcopy(plan["part_plans"])
    selector = parts["ps5_v2_touchpad"][-1][0]["references"][0]["edge"]
    # Creo 10 exposes parallel plane normals with the same sign on both skins.
    # Measured in the part frame, not assembly coordinates.
    selector.update(
        normal_source="any_adjacent_face",
        direction_mode="undirected",
        near_point_mm=[0, 17.4, -4.72],
        expected_count=4,
    )
    validate_v2_chain(parts)
    return parts
