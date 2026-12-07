"""FEAT-097 selector scenarios: the four unverified acceptance cases.

``shared_pair_two_segments``
    A 30x20x10 block carries a 4 mm wide notch cut through its top-front edge,
    so the top and front planes share two straight edges (10 mm and 16 mm).
    The default selector (expected_count=1) must refuse and list both candidate
    ids with their lengths; ``expected_count=2`` must also refuse (one edge
    reference resolves one edge); ``length_range_mm=[12,20]`` leaves only the
    16 mm edge, which rounds with volume drop and saved/reload.

``seam_split_rim``
    In a 30x20x10 block the O10 through hole's wall is reported as two half
    cylinders, so the top rim is two arcs on two different face pairs. Each
    ``on_faces:[top, wall]`` pair must resolve its own arc; the two matched ids
    are distinct halves of the same circle.

``same_radius_two_holes``
    Two O10 through holes in a 60x20x10 block. Rounding one hole's rim must
    leave the other hole's rim measured and unchanged, proving the face pair -
    not the radius - separated the two same-radius circles.

``stale_pair_after_reshape``
    The O10 hole is replaced by an O16 hole in the same center. The old rim
    edge no longer exists as a radius-5 arc at the top plane. A selector built
    from the recorded old face ids either finds no shared edge (refused, volume
    unchanged) or, if Creo reused an id, resolves the current topology - the
    driver judges that against the current inspection. A selector read from the
    reshaped model rounds the new rim and saves/reloads.

Every id is read from the saved inspection; nothing is assumed from a plan.
"""

import argparse
import asyncio
import hashlib
import json
import math
import platform
import sys
import time
import uuid
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))

from tools.sheetmetal_live import LiveRunner, require_manual_start, unique_name  # noqa: E402
from tools.test_feedback0270_same_circle import (  # noqa: E402
    HANG_BUDGET_SECONDS,
    ROOT,
    message_text,
    revision_of,
    saved_reload,
)

TASK = "FEAT-097 selector scenarios (multi-segment, seam, same radius, stale)"
BLOCK = {"x": 30.0, "y": 20.0, "depth": 10.0}
NOTCH = {"x": [10.0, 14.0], "y": [-2.0, 8.0], "floor": 5.0}
SMALL_HOLE = {"center": [15.0, 10.0], "radius": 5.0}
LARGE_HOLE = {"center": [15.0, 10.0], "radius": 8.0}
TWO_HOLE_BLOCK = {"x": 60.0, "y": 20.0, "depth": 10.0}
TWO_HOLES = [
    {"center": [15.0, 10.0], "radius": 5.0},
    {"center": [45.0, 10.0], "radius": 5.0},
]
ROUND_SIZE = 2.0
TOLERANCE_MM = 0.01
GEOMETRY_TOLERANCE = 0.5

NOTCH_BLOCK_VOLUME_MM3 = BLOCK["x"] * BLOCK["y"] * BLOCK["depth"] - (
    NOTCH["x"][1] - NOTCH["x"][0]
) * (min(NOTCH["y"][1], BLOCK["y"]) - max(NOTCH["y"][0], 0.0)) * (BLOCK["depth"] - NOTCH["floor"])
HOLE_BLOCK_VOLUME_MM3 = (
    BLOCK["x"] * BLOCK["y"] * BLOCK["depth"] - math.pi * SMALL_HOLE["radius"] ** 2 * BLOCK["depth"]
)
RESHAPED_VOLUME_MM3 = (
    BLOCK["x"] * BLOCK["y"] * BLOCK["depth"] - math.pi * LARGE_HOLE["radius"] ** 2 * BLOCK["depth"]
)
TWO_HOLE_VOLUME_MM3 = TWO_HOLE_BLOCK["x"] * TWO_HOLE_BLOCK["y"] * TWO_HOLE_BLOCK["depth"] - sum(
    math.pi * hole["radius"] ** 2 * TWO_HOLE_BLOCK["depth"] for hole in TWO_HOLES
)


def block_plan(width: float, height: float, depth: float) -> list:
    return [
        {
            "op": "sketch",
            "label": "block_profile",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "block", "min": [0.0, 0.0], "max": [width, height]}
            ],
        },
        {
            "op": "extrude",
            "label": "block",
            "sketch": "block_profile",
            "depth": depth,
            "mode": "add",
            "direction": "positive",
        },
    ]


def notched_block_plan() -> list:
    plan = block_plan(BLOCK["x"], BLOCK["y"], BLOCK["depth"])
    plan += [
        {
            "op": "sketch",
            "label": "notch_profile",
            "plane": "XY",
            "offset": BLOCK["depth"],
            "entities": [
                {
                    "type": "rectangle",
                    "name": "notch",
                    "min": [NOTCH["x"][0], NOTCH["y"][0]],
                    "max": [NOTCH["x"][1], NOTCH["y"][1]],
                }
            ],
        },
        {
            "op": "extrude",
            "label": "notch",
            "sketch": "notch_profile",
            "depth": BLOCK["depth"] - NOTCH["floor"],
            "mode": "cut",
            "direction": "negative",
        },
    ]
    return plan


def hole_cut_operations(center: list, radius: float, name: str, label: str) -> list:
    return [
        {
            "op": "sketch",
            "label": f"{label}_profile",
            "plane": "XY",
            "entities": [
                {"type": "circle", "name": name, "center": list(center), "radius": radius}
            ],
        },
        {
            "op": "extrude",
            "label": label,
            "sketch": f"{label}_profile",
            "mode": "cut",
            "direction": "positive",
            "depth_type": "through_all",
        },
    ]


def block_with_hole_plan() -> list:
    return block_plan(BLOCK["x"], BLOCK["y"], BLOCK["depth"]) + hole_cut_operations(
        SMALL_HOLE["center"], SMALL_HOLE["radius"], "hole", "hole"
    )


def two_hole_plan() -> list:
    return block_plan(TWO_HOLE_BLOCK["x"], TWO_HOLE_BLOCK["y"], TWO_HOLE_BLOCK["depth"]) + [
        {
            "op": "sketch",
            "label": "holes_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "circle",
                    "name": f"hole_{index}",
                    "center": list(hole["center"]),
                    "radius": hole["radius"],
                }
                for index, hole in enumerate(TWO_HOLES)
            ],
        },
        {
            "op": "extrude",
            "label": "holes",
            "sketch": "holes_profile",
            "mode": "cut",
            "direction": "positive",
            "depth_type": "through_all",
        },
    ]


def enlarge_hole_plan() -> list:
    return hole_cut_operations(LARGE_HOLE["center"], LARGE_HOLE["radius"], "big_hole", "big_hole")


def find_plane(surfaces: list, axis: int, origin_value: float) -> dict | None:
    for surface in surfaces if isinstance(surfaces, list) else []:
        normal = surface.get("normal") if isinstance(surface, dict) else None
        origin = surface.get("origin") if isinstance(surface, dict) else None
        if not isinstance(normal, list) or len(normal) != 3:
            continue
        if not isinstance(origin, list) or len(origin) != 3:
            continue
        if abs(abs(normal[axis]) - 1.0) > 0.01:
            continue
        if abs(origin[axis] - origin_value) > GEOMETRY_TOLERANCE:
            continue
        return surface
    return None


def surface_ids(surfaces: list) -> set[int]:
    ids = set()
    for surface in surfaces if isinstance(surfaces, list) else []:
        if isinstance(surface, dict) and isinstance(surface.get("id"), int):
            ids.add(surface["id"])
    return ids


def edges_of(inspection: dict) -> list:
    edges = inspection.get("edges")
    return [edge for edge in edges if isinstance(edge, dict)] if isinstance(edges, list) else []


def adjacent_ids(edge: dict) -> list[int]:
    faces = edge.get("adjacent_surfaces")
    if not isinstance(faces, list):
        return []
    return [face for face in faces if isinstance(face, int)]


def edges_between(inspection: dict, first: int, second: int) -> list:
    return [
        edge
        for edge in edges_of(inspection)
        if first in adjacent_ids(edge) and second in adjacent_ids(edge)
    ]


def edge_length_mm(edge: dict) -> float | None:
    start = edge.get("start")
    end = edge.get("end")
    if isinstance(start, list) and isinstance(end, list) and len(start) == 3 and len(end) == 3:
        return math.dist(start, end)
    arc = edge.get("arc")
    if isinstance(arc, dict):
        radius = arc.get("radius")
        start_angle = arc.get("start_angle")
        end_angle = arc.get("end_angle")
        if all(isinstance(value, (int, float)) for value in (radius, start_angle, end_angle)):
            return abs(radius * (end_angle - start_angle))
    return None


def arc_edges(inspection: dict, center: list, z: float, radius: float) -> list:
    """Measured circular edges whose own centre/radius meet the request."""
    result = []
    for edge in edges_of(inspection):
        arc = edge.get("arc")
        if not isinstance(arc, dict):
            continue
        origin = arc.get("origin")
        measured = arc.get("radius")
        if not isinstance(origin, list) or len(origin) != 3:
            continue
        if not isinstance(measured, (int, float)):
            continue
        if abs(measured - radius) > GEOMETRY_TOLERANCE:
            continue
        if abs(origin[0] - center[0]) > GEOMETRY_TOLERANCE:
            continue
        if abs(origin[1] - center[1]) > GEOMETRY_TOLERANCE:
            continue
        if abs(origin[2] - z) > GEOMETRY_TOLERANCE:
            continue
        result.append(edge)
    return result


def arc_span_deg(edge: dict) -> float | None:
    arc = edge.get("arc")
    if not isinstance(arc, dict):
        return None
    start = arc.get("start_angle")
    end = arc.get("end_angle")
    if not all(isinstance(value, (int, float)) for value in (start, end)):
        return None
    return abs(end - start) * 180.0 / math.pi


def on_faces_selector(first: int, second: int, **extra) -> dict:
    selector = {
        "kind": "geometry_selector",
        "target": "edge",
        "on_faces": [{"kind": "surface", "id": first}, {"kind": "surface", "id": second}],
        "tolerance_mm": TOLERANCE_MM,
    }
    selector.update(extra)
    return selector


def round_operations(selector: dict, label: str) -> list:
    return [
        {
            "op": "round",
            "label": label,
            "size": ROUND_SIZE,
            "references": [{"edge": selector}],
        }
    ]


async def job_evidence(runner: LiveRunner, job_id: str, terminal: dict) -> dict:
    """The view that still carries outcome evidence for this job."""
    if isinstance(terminal.get("result"), dict):
        return terminal
    compact = await runner.call("creo_get_job", {"job_id": job_id, "detail": "compact"})
    return compact if isinstance(compact.get("result"), dict) else terminal


def operation_record(terminal: dict, index: int = 0) -> dict:
    result = terminal.get("result") if isinstance(terminal.get("result"), dict) else {}
    operations = result.get("operations") if isinstance(result.get("operations"), list) else []
    if 0 <= index < len(operations) and isinstance(operations[index], dict):
        return operations[index]
    return {}


def selector_resolution(terminal: dict) -> dict:
    value = operation_record(terminal).get("geometry_selector_resolution")
    return value if isinstance(value, dict) else {}


def selector_diagnostic(terminal: dict) -> dict:
    value = operation_record(terminal).get("geometry_selector_diagnostic")
    return value if isinstance(value, dict) else {}


async def inspect(runner: LiveRunner, model_id: str) -> tuple:
    snapshot = await runner.snapshot(model_id)
    return snapshot, runner.inspection(snapshot)


async def create_part(runner: LiveRunner, key: str, tag: str, plan: list) -> dict:
    name = unique_name(tag)
    created = await runner.submit(
        f"{key}:base",
        "creo_execute_plan",
        {"model_name": name, "model_type": "part", "operations": plan},
    )
    terminal = await runner.wait_job(created["job_id"], budget=HANG_BUDGET_SECONDS)
    evidence_terminal = await job_evidence(runner, created["job_id"], terminal)
    snapshot, inspection = await inspect(runner, created["model_id"])
    revision = revision_of(terminal, snapshot)
    if not isinstance(revision, int):
        raise RuntimeError(f"no revision for model {created['model_id']}; cannot edit without one")
    return {
        "model_name": name,
        "model_id": created["model_id"],
        "base_job_id": created["job_id"],
        "base_status": terminal.get("status"),
        "base_saved_reload": saved_reload(evidence_terminal),
        "revision": revision,
        "volume_mm3": runner.volume(snapshot),
        "inspection": inspection,
    }


async def edit_model(runner: LiveRunner, key: str, model: dict, operations: list) -> dict:
    response = await runner.submit(
        key,
        "creo_execute_plan",
        {
            "model_id": model["model_id"],
            "expected_revision": model["revision"],
            "operations": operations,
        },
    )
    terminal = await runner.wait_job(response["job_id"], budget=HANG_BUDGET_SECONDS)
    evidence_terminal = await job_evidence(runner, response["job_id"], terminal)
    snapshot, inspection = await inspect(runner, model["model_id"])
    revision = revision_of(terminal, snapshot)
    if isinstance(revision, int):
        model["revision"] = revision
    return {
        "job_id": response["job_id"],
        "job_status": terminal.get("status"),
        "message": message_text(evidence_terminal),
        "saved_reload": saved_reload(evidence_terminal),
        "revision": revision,
        "volume_mm3": runner.volume(snapshot),
        "inspection": inspection,
        "resolution": selector_resolution(evidence_terminal),
        "diagnostic": selector_diagnostic(evidence_terminal),
    }


def job_facts(outcome: dict, selector: dict) -> dict:
    """Only the outcome evidence that belongs in the report."""
    diagnostic = outcome.get("diagnostic") or {}
    resolution = outcome.get("resolution") or {}
    return {
        "selector": selector,
        "job_id": outcome["job_id"],
        "job_status": outcome["job_status"],
        "message": outcome["message"],
        "saved_reload": outcome["saved_reload"],
        "revision": outcome["revision"],
        "volume_mm3": outcome["volume_mm3"],
        "matched_geometry_id": resolution.get("matched_geometry_id"),
        "candidate_count": diagnostic.get("candidate_count"),
        "expected_count": diagnostic.get("expected_count"),
        "matched_ids": diagnostic.get("matched_ids"),
        "matched": diagnostic.get("matched"),
    }


def base_problems(model: dict, expected_volume: float) -> list:
    problems = []
    if model["base_status"] != "succeeded":
        problems.append(f"the base model did not build: {model['base_status']!r}")
    if model["base_saved_reload"] is not True:
        problems.append("the base model was not saved and reloaded")
    volume = model["volume_mm3"]
    if volume is None:
        problems.append("the base volume is not measurable")
    elif abs(volume - expected_volume) > expected_volume * 0.01:
        problems.append(f"base volume {volume!r} does not match analytic {expected_volume!r}")
    return problems


def not_verified(runner: LiveRunner, case: str, model: dict, reason: str) -> dict:
    entry = {
        "case": case,
        "model_name": model.get("model_name"),
        "model_id": model.get("model_id"),
        "problems": [reason],
        "passed": False,
        "verified": False,
    }
    return runner.case(entry)


async def case_shared_pair(runner: LiveRunner) -> None:
    model = await create_part(runner, "shared2", "of_notch", notched_block_plan())
    inspection = model["inspection"]
    top = find_plane(inspection.get("surfaces"), 2, BLOCK["depth"])
    front = find_plane(inspection.get("surfaces"), 1, 0.0)
    base_entry = {
        "case": "shared_pair_base",
        "model_name": model["model_name"],
        "model_id": model["model_id"],
        "base_job_id": model["base_job_id"],
        "base_status": model["base_status"],
        "base_saved_reload": model["base_saved_reload"],
        "base_revision": model["revision"],
        "base_volume_mm3": model["volume_mm3"],
        "expected_base_volume_mm3": NOTCH_BLOCK_VOLUME_MM3,
        "top_face_id": top.get("id") if top else None,
        "front_face_id": front.get("id") if front else None,
    }
    problems = base_problems(model, NOTCH_BLOCK_VOLUME_MM3)
    if top is None or front is None:
        problems.append("the notched block did not report its top and front planes")
    candidates = edges_between(inspection, top["id"], front["id"]) if top and front else []
    lengths = sorted(length for edge in candidates if (length := edge_length_mm(edge)) is not None)
    base_entry["candidate_ids"] = [edge.get("id") for edge in candidates]
    base_entry["candidate_lengths_mm"] = lengths
    if top is not None and front is not None:
        if len(candidates) != 2:
            problems.append(f"expected 2 edges shared by top and front, measured {len(candidates)}")
        elif len(lengths) != 2 or abs(lengths[0] - 10.0) > 0.1 or abs(lengths[1] - 16.0) > 0.1:
            problems.append(f"expected shared-edge lengths 10 and 16 mm, measured {lengths!r}")
    base_entry["problems"] = problems
    base_entry["passed"] = not problems
    runner.case(base_entry)
    if problems:
        not_verified(
            runner,
            "shared_pair_two_segments",
            model,
            "the notched-block fixture is unusable, so the multi-segment cases were not exercised",
        )
        return

    long_edge = max(candidates, key=lambda edge: edge_length_mm(edge) or 0.0)
    short_edge = min(candidates, key=lambda edge: edge_length_mm(edge) or 0.0)

    selector = on_faces_selector(top["id"], front["id"])
    outcome = await edit_model(
        runner, "shared2:default", model, round_operations(selector, "round_two_segments")
    )
    refusal = {"case": "shared_pair_default_refuses", **job_facts(outcome, selector)}
    refusal["shared_ids"] = [edge.get("id") for edge in candidates]
    refusal_problems = []
    if outcome["job_status"] != "failed":
        refusal_problems.append(f"expected a refusal, got {outcome['job_status']!r}")
    if "on_faces matched" not in outcome["message"]:
        refusal_problems.append(
            f"the refusal is not an on_faces refusal: {outcome['message'][:200]!r}"
        )
    if "but expected_count=1" not in outcome["message"]:
        refusal_problems.append(
            f"the refusal does not blame the undeclared second edge: {outcome['message'][:200]!r}"
        )
    matched = outcome["diagnostic"].get("matched_ids")
    if not isinstance(matched, list) or set(matched) != {edge.get("id") for edge in candidates}:
        refusal_problems.append(f"the refusal did not list both shared edges: {matched!r}")
    if outcome["saved_reload"] is True:
        refusal_problems.append("a refused round reported a saved reload")
    if outcome["volume_mm3"] != model["volume_mm3"]:
        refusal_problems.append("the refused round changed the model volume")
    refusal["problems"] = refusal_problems
    refusal["passed"] = not refusal_problems
    runner.case(refusal)

    declared = on_faces_selector(top["id"], front["id"], expected_count=2)
    outcome = await edit_model(
        runner, "shared2:declared", model, round_operations(declared, "round_declared")
    )
    declared_entry = {"case": "shared_pair_expected_count_two", **job_facts(outcome, declared)}
    declared_entry["shared_ids"] = [edge.get("id") for edge in candidates]
    declared_problems = []
    if outcome["job_status"] != "failed":
        declared_problems.append(f"expected a refusal, got {outcome['job_status']!r}")
    if "on_faces matched" not in outcome["message"]:
        declared_problems.append(
            f"the refusal is not an on_faces refusal: {outcome['message'][:200]!r}"
        )
    if "exactly the declared expected_count=2" not in outcome["message"]:
        declared_problems.append(
            "the refusal still calls an exact expected_count=2 a mismatch: "
            f"{outcome['message'][:200]!r}"
        )
    if outcome["diagnostic"].get("expected_count") != 2:
        declared_problems.append(
            f"the refusal did not carry expected_count=2: {outcome['diagnostic']!r}"[:400]
        )
    if outcome["volume_mm3"] != model["volume_mm3"]:
        declared_problems.append("the refused round changed the model volume")
    declared_entry["problems"] = declared_problems
    declared_entry["passed"] = not declared_problems
    runner.case(declared_entry)

    filtered = on_faces_selector(top["id"], front["id"], length_range_mm=[12.0, 20.0])
    outcome = await edit_model(
        runner, "shared2:filtered", model, round_operations(filtered, "round_long_segment")
    )
    filtered_entry = {"case": "shared_pair_length_filter_rounds", **job_facts(outcome, filtered)}
    filtered_entry["expected_matched_id"] = long_edge.get("id")
    filtered_problems = []
    if outcome["job_status"] != "succeeded":
        filtered_problems.append(
            f"the filtered round did not succeed: {outcome['message'][:300]!r}"
        )
    if outcome["saved_reload"] is not True:
        filtered_problems.append("the filtered round did not save and reload")
    if outcome["resolution"].get("matched_geometry_id") != long_edge.get("id"):
        filtered_problems.append(
            f"the selector matched {outcome['resolution'].get('matched_geometry_id')!r}, "
            f"expected the 16 mm edge {long_edge.get('id')!r}"
        )
    volume = outcome["volume_mm3"]
    if volume is None:
        filtered_problems.append("volume not measurable after the filtered round")
    elif volume >= model["volume_mm3"]:
        filtered_problems.append(f"volume {volume!r} did not drop below {model['volume_mm3']!r}")
    post = outcome["inspection"]
    post_top = find_plane(post.get("surfaces"), 2, BLOCK["depth"])
    post_front = find_plane(post.get("surfaces"), 1, 0.0)
    remaining = (
        edges_between(post, post_top["id"], post_front["id"])
        if post_top is not None and post_front is not None
        else []
    )
    filtered_entry["remaining_shared_ids"] = [edge.get("id") for edge in remaining]
    if not any(edge.get("id") == short_edge.get("id") for edge in remaining):
        filtered_problems.append("the untouched 10 mm shared edge is missing after the round")
    if any(edge.get("id") == long_edge.get("id") for edge in remaining):
        filtered_problems.append("the rounded 16 mm shared edge is still reported")
    filtered_entry["problems"] = filtered_problems
    filtered_entry["passed"] = not filtered_problems
    runner.case(filtered_entry)


def rim_pairs(inspection: dict, center: list, z: float, radius: float, top_id: int) -> list:
    """One (arc, wall) pair per rim arc whose other adjacent face is a wall."""
    pairs = []
    for arc in arc_edges(inspection, center, z, radius):
        walls = [face for face in adjacent_ids(arc) if face != top_id]
        if len(walls) == 1:
            pairs.append((arc, walls[0]))
    return pairs


def sorted_rim_pairs(inspection: dict, center: list, z: float, radius: float, top_id: int) -> list:
    return sorted(rim_pairs(inspection, center, z, radius, top_id), key=lambda pair: pair[0]["id"])


async def case_seam_split_rim(runner: LiveRunner) -> None:
    model = await create_part(runner, "seam", "of_hole", block_with_hole_plan())
    problems = base_problems(model, HOLE_BLOCK_VOLUME_MM3)
    inspection = model["inspection"]
    top = find_plane(inspection.get("surfaces"), 2, BLOCK["depth"])
    pairs = (
        sorted_rim_pairs(
            inspection, SMALL_HOLE["center"], BLOCK["depth"], SMALL_HOLE["radius"], top["id"]
        )
        if top is not None
        else []
    )
    base_entry = {
        "case": "seam_rim_base",
        "model_name": model["model_name"],
        "model_id": model["model_id"],
        "base_job_id": model["base_job_id"],
        "base_status": model["base_status"],
        "base_saved_reload": model["base_saved_reload"],
        "base_revision": model["revision"],
        "base_volume_mm3": model["volume_mm3"],
        "expected_base_volume_mm3": HOLE_BLOCK_VOLUME_MM3,
        "top_face_id": top.get("id") if top else None,
        "rim_arc_ids": [arc.get("id") for arc, _ in pairs],
        "rim_wall_ids": [wall for _, wall in pairs],
        "rim_spans_deg": [arc_span_deg(arc) for arc, _ in pairs],
    }
    if top is None:
        problems.append("the block did not report its top plane")
    if len(pairs) < 2:
        problems.append(
            f"the O10 rim is not split into arcs on distinct wall faces (measured {len(pairs)})"
        )
    else:
        spans = [arc_span_deg(arc) for arc, _ in pairs]
        if all(isinstance(span, float) for span in spans):
            if abs(sum(spans) - 360.0) > 5.0:
                problems.append(f"the rim spans {spans!r} do not form one circle")
        if pairs[0][1] == pairs[1][1]:
            problems.append("both rim arcs name the same wall face")
    base_entry["problems"] = problems
    base_entry["passed"] = not problems
    runner.case(base_entry)
    if problems:
        not_verified(
            runner,
            "seam_split_rim",
            model,
            "the through-hole rim is not split across two wall faces in this build",
        )
        return

    arcs_by_wall = {}
    for index, (arc, wall) in enumerate(pairs):
        fresh = await create_part(runner, f"seam{index}", "of_hole", block_with_hole_plan())
        fresh_top = find_plane(fresh["inspection"].get("surfaces"), 2, BLOCK["depth"])
        fresh_pairs = (
            sorted_rim_pairs(
                fresh["inspection"],
                SMALL_HOLE["center"],
                BLOCK["depth"],
                SMALL_HOLE["radius"],
                fresh_top["id"],
            )
            if fresh_top is not None
            else []
        )
        case = f"seam_pair_{index + 1}"
        if fresh_top is None or len(fresh_pairs) < 2:
            not_verified(runner, case, fresh, "the fresh seam fixture is unusable")
            continue
        # Both models are built from one plan, so the arc order is the same; use
        # this model's own ids, never the first model's ids.
        fresh_arc, fresh_wall = fresh_pairs[index % len(fresh_pairs)]
        selector = on_faces_selector(fresh_top["id"], fresh_wall)
        outcome = await edit_model(
            runner, f"seam{index}:round", fresh, round_operations(selector, f"round_seam_{index}")
        )
        entry = {
            "case": case,
            "model_name": fresh["model_name"],
            "model_id": fresh["model_id"],
            "top_face_id": fresh_top["id"],
            "expected_rim_arc_id": fresh_arc.get("id"),
            "expected_rim_wall_id": fresh_wall,
            **job_facts(outcome, selector),
        }
        entry_problems = base_problems(fresh, HOLE_BLOCK_VOLUME_MM3)
        if outcome["job_status"] != "succeeded":
            entry_problems.append(f"the seam round did not succeed: {outcome['message'][:300]!r}")
        if outcome["saved_reload"] is not True:
            entry_problems.append("the seam round did not save and reload")
        if outcome["resolution"].get("matched_geometry_id") != fresh_arc.get("id"):
            entry_problems.append(
                f"the selector matched {outcome['resolution'].get('matched_geometry_id')!r}, "
                f"expected the arc {fresh_arc.get('id')!r}"
            )
        volume = outcome["volume_mm3"]
        if volume is None:
            entry_problems.append("volume not measurable after the seam round")
        elif volume >= fresh["volume_mm3"]:
            entry_problems.append(f"volume {volume!r} did not drop below {fresh['volume_mm3']!r}")
        entry["problems"] = entry_problems
        entry["passed"] = not entry_problems
        entry["rim_span_deg"] = arc_span_deg(fresh_arc)
        arcs_by_wall[index] = entry
        runner.case(entry)

    seam_check = {
        "case": "seam_two_halves_are_distinct",
        "matched_ids": [entry.get("matched_geometry_id") for entry in arcs_by_wall.values()],
        "wall_ids": [entry.get("expected_rim_wall_id") for entry in arcs_by_wall.values()],
        "spans_deg": [entry.get("rim_span_deg") for entry in arcs_by_wall.values()],
    }
    seam_problems = []
    if len(arcs_by_wall) != 2:
        seam_problems.append("both seam halves were not exercised")
    else:
        # Each model's own ids are compared only against that model's pair; the
        # two halves are proven by the base inspection (two walls, two 180 deg
        # arcs of one circle) and by each pair matching its own arc.
        if any(
            entry.get("matched_geometry_id") != entry.get("expected_rim_arc_id")
            for entry in arcs_by_wall.values()
        ):
            seam_problems.append("a seam pair did not match the arc it was built from")
        spans = seam_check["spans_deg"]
        if all(isinstance(span, float) for span in spans) and abs(sum(spans) - 360.0) > 5.0:
            seam_problems.append(f"the two arcs do not add up to one circle: {spans!r}")
    seam_check["problems"] = seam_problems
    seam_check["passed"] = not seam_problems
    runner.case(seam_check)


async def round_one_hole(runner: LiveRunner, index: int, tag: str) -> dict:
    model = await create_part(runner, tag, "of_twoholes", two_hole_plan())
    target = TWO_HOLES[index]
    other = TWO_HOLES[1 - index]
    inspection = model["inspection"]
    top = find_plane(inspection.get("surfaces"), 2, TWO_HOLE_BLOCK["depth"])
    pairs = (
        sorted_rim_pairs(
            inspection, target["center"], TWO_HOLE_BLOCK["depth"], target["radius"], top["id"]
        )
        if top is not None
        else []
    )
    entry = {
        "case": f"same_radius_hole_{index + 1}",
        "model_name": model["model_name"],
        "model_id": model["model_id"],
        "base_job_id": model["base_job_id"],
        "base_status": model["base_status"],
        "base_saved_reload": model["base_saved_reload"],
        "base_revision": model["revision"],
        "base_volume_mm3": model["volume_mm3"],
        "expected_base_volume_mm3": TWO_HOLE_VOLUME_MM3,
        "target_center": target["center"],
        "other_center": other["center"],
        "top_face_id": top.get("id") if top else None,
        "target_rim_ids": [arc.get("id") for arc, _ in pairs],
    }
    problems = base_problems(model, TWO_HOLE_VOLUME_MM3)
    if top is None:
        problems.append("the two-hole block did not report its top plane")
    if not pairs:
        problems.append(
            f"no radius-{target['radius']} rim arc was measured at {target['center']!r}"
        )
    else:
        other_rims = arc_edges(
            inspection, other["center"], TWO_HOLE_BLOCK["depth"], other["radius"]
        )
        if not other_rims:
            problems.append("the second same-radius hole has no measured rim before the round")
        entry["other_rim_ids_before"] = [arc.get("id") for arc in other_rims]
    if problems:
        entry["problems"] = problems
        entry["passed"] = False
        return runner.case(entry)

    arc, wall = pairs[0]
    selector = on_faces_selector(top["id"], wall)
    outcome = await edit_model(
        runner, f"{tag}:round", model, round_operations(selector, f"round_hole_{index + 1}")
    )
    entry.update(job_facts(outcome, selector))
    entry["expected_matched_id"] = arc.get("id")
    entry["expected_wall_id"] = wall
    if outcome["job_status"] != "succeeded":
        problems.append(f"the round did not succeed: {outcome['message'][:300]!r}")
    if outcome["saved_reload"] is not True:
        problems.append("the round did not save and reload")
    if outcome["resolution"].get("matched_geometry_id") != arc.get("id"):
        problems.append(
            f"the selector matched {outcome['resolution'].get('matched_geometry_id')!r}, "
            f"expected the rim arc {arc.get('id')!r}"
        )
    volume = outcome["volume_mm3"]
    if volume is None:
        problems.append("volume not measurable after the round")
    elif volume >= model["volume_mm3"]:
        problems.append(f"volume {volume!r} did not drop below {model['volume_mm3']!r}")
    elif model["volume_mm3"] - volume > 200.0:
        problems.append("the round removed far more material than one hole rim can explain")
    post = outcome["inspection"]
    post_target = arc_edges(post, target["center"], TWO_HOLE_BLOCK["depth"], target["radius"])
    post_other = arc_edges(post, other["center"], TWO_HOLE_BLOCK["depth"], other["radius"])
    entry["target_rim_ids_after"] = [item.get("id") for item in post_target]
    entry["other_rim_ids_after"] = [item.get("id") for item in post_other]
    if post_target:
        problems.append("the rounded hole still reports a radius-5 rim at the top plane")
    if not post_other:
        problems.append("rounding one hole destroyed the other same-radius hole's rim")
    entry["problems"] = problems
    entry["passed"] = not problems
    return runner.case(entry)


async def case_same_radius(runner: LiveRunner) -> None:
    await round_one_hole(runner, 0, "radius_a")
    await round_one_hole(runner, 1, "radius_b")


async def case_stale_after_reshape(runner: LiveRunner) -> None:
    model = await create_part(runner, "reshape_old", "of_hole", block_with_hole_plan())
    inspection = model["inspection"]
    top = find_plane(inspection.get("surfaces"), 2, BLOCK["depth"])
    pairs = (
        sorted_rim_pairs(
            inspection, SMALL_HOLE["center"], BLOCK["depth"], SMALL_HOLE["radius"], top["id"]
        )
        if top is not None
        else []
    )
    if top is None or not pairs:
        not_verified(
            runner,
            "stale_pair_after_reshape",
            model,
            "the base fixture did not report a top plane and a radius-5 rim arc",
        )
        return
    old_arc, old_wall = pairs[0]
    old_edge_id = old_arc.get("id")
    old_top_id = top["id"]
    base_revision = model["revision"]
    base_volume = model["volume_mm3"]

    remodel = await edit_model(runner, "reshape_old:enlarge", model, enlarge_hole_plan())
    reshaped = remodel["inspection"]
    new_top = find_plane(reshaped.get("surfaces"), 2, BLOCK["depth"])
    wall_ids = surface_ids(reshaped.get("surfaces"))
    old_edge_present = any(edge.get("id") == old_edge_id for edge in edges_of(reshaped))
    old_small_rims = arc_edges(reshaped, SMALL_HOLE["center"], BLOCK["depth"], SMALL_HOLE["radius"])
    new_rims = (
        arc_edges(reshaped, LARGE_HOLE["center"], BLOCK["depth"], LARGE_HOLE["radius"])
        if new_top is not None
        else []
    )
    candidates = edges_between(reshaped, old_top_id, old_wall)

    entry = {
        "case": "stale_pair_after_reshape",
        "model_name": model["model_name"],
        "model_id": model["model_id"],
        "base_job_id": model["base_job_id"],
        "base_revision": base_revision,
        "base_volume_mm3": base_volume,
        "remodel_job_id": remodel["job_id"],
        "remodel_status": remodel["job_status"],
        "remodel_saved_reload": remodel["saved_reload"],
        "reshaped_revision": remodel["revision"],
        "reshaped_volume_mm3": remodel["volume_mm3"],
        "expected_reshaped_volume_mm3": RESHAPED_VOLUME_MM3,
        "old_top_face_id": old_top_id,
        "old_wall_face_id": old_wall,
        "old_rim_edge_id": old_edge_id,
        "new_top_face_id": new_top.get("id") if new_top else None,
        "new_rim_ids": [arc.get("id") for arc in new_rims],
        "old_edge_still_present": old_edge_present,
        "old_radius5_rim_ids": [arc.get("id") for arc in old_small_rims],
        "old_top_still_present": old_top_id in wall_ids,
        "old_wall_still_present": old_wall in wall_ids,
        "stale_shared_ids": [edge.get("id") for edge in candidates],
    }
    problems = []
    if remodel["job_status"] != "succeeded":
        problems.append(f"the O16 remodel did not succeed: {remodel['message'][:300]!r}")
    if remodel["saved_reload"] is not True:
        problems.append("the O16 remodel did not save and reload")
    volume = remodel["volume_mm3"]
    if volume is None:
        problems.append("the reshaped volume is not measurable")
    elif abs(volume - RESHAPED_VOLUME_MM3) > RESHAPED_VOLUME_MM3 * 0.01:
        problems.append(
            f"reshaped volume {volume!r} does not match analytic {RESHAPED_VOLUME_MM3!r}"
        )
    if old_small_rims:
        problems.append("a radius-5 rim arc survived the O16 remodel")
    if not new_rims:
        problems.append("the reshaped model reports no radius-8 rim arc")

    selector = on_faces_selector(old_top_id, old_wall)
    outcome = await edit_model(
        runner, "reshape_old:stale", model, round_operations(selector, "round_stale_pair")
    )
    entry.update(job_facts(outcome, selector))
    if not candidates:
        if outcome["job_status"] != "failed":
            problems.append(f"a stale pair did not refuse; got {outcome['job_status']!r}")
        if "on_faces matched" not in outcome["message"]:
            problems.append(
                f"the stale refusal is not an on_faces refusal: {outcome['message'][:200]!r}"
            )
        if outcome["saved_reload"] is True:
            problems.append("a refused stale round reported a saved reload")
        if outcome["volume_mm3"] != volume:
            problems.append("the refused stale round changed the model volume")
    elif len(candidates) == 1:
        if outcome["job_status"] != "succeeded":
            problems.append(
                "the stale ids still name a unique current edge but the round did not succeed: "
                f"{outcome['message'][:300]!r}"
            )
        if outcome["resolution"].get("matched_geometry_id") != candidates[0].get("id"):
            problems.append(
                "the stale pair re-resolved to "
                f"{outcome['resolution'].get('matched_geometry_id')!r}, expected the current edge "
                f"{candidates[0].get('id')!r}"
            )
        if outcome["saved_reload"] is not True:
            problems.append("the re-resolved round did not save and reload")
    else:
        if outcome["job_status"] != "failed":
            problems.append(
                f"an ambiguous stale pair did not refuse; got {outcome['job_status']!r}"
            )
        if "on_faces matched" not in outcome["message"]:
            problems.append(
                f"the stale refusal is not an on_faces refusal: {outcome['message'][:200]!r}"
            )
        if outcome["volume_mm3"] != volume:
            problems.append("the refused stale round changed the model volume")
    entry["problems"] = problems
    entry["passed"] = not problems
    runner.case(entry)

    fresh = await create_part(runner, "reshape_new", "of_hole", block_with_hole_plan())
    fresh_remodel = await edit_model(runner, "reshape_new:enlarge", fresh, enlarge_hole_plan())
    fresh_reshaped = fresh_remodel["inspection"]
    fresh_top = find_plane(fresh_reshaped.get("surfaces"), 2, BLOCK["depth"])
    fresh_rims = (
        sorted_rim_pairs(
            fresh_reshaped,
            LARGE_HOLE["center"],
            BLOCK["depth"],
            LARGE_HOLE["radius"],
            fresh_top["id"],
        )
        if fresh_top is not None
        else []
    )
    current_entry = {
        "case": "current_pair_after_reshape",
        "model_name": fresh["model_name"],
        "model_id": fresh["model_id"],
        "base_job_id": fresh["base_job_id"],
        "remodel_job_id": fresh_remodel["job_id"],
        "remodel_status": fresh_remodel["job_status"],
        "reshaped_revision": fresh["revision"],
        "reshaped_volume_mm3": fresh_remodel["volume_mm3"],
        "expected_reshaped_volume_mm3": RESHAPED_VOLUME_MM3,
        "top_face_id": fresh_top.get("id") if fresh_top else None,
        "new_rim_ids": [arc.get("id") for arc, _ in fresh_rims],
    }
    current_problems = []
    if fresh_remodel["job_status"] != "succeeded":
        current_problems.append("the fresh O16 remodel did not succeed")
    if fresh_top is None or not fresh_rims:
        current_problems.append("the reshaped model did not report top and radius-8 rim")
        current_entry["problems"] = current_problems
        current_entry["passed"] = False
        runner.case(current_entry)
        return
    current_arc, current_wall = fresh_rims[0]
    current_selector = on_faces_selector(fresh_top["id"], current_wall)
    current_outcome = await edit_model(
        runner,
        "reshape_new:round",
        fresh,
        round_operations(current_selector, "round_current_pair"),
    )
    current_entry.update(job_facts(current_outcome, current_selector))
    current_entry["expected_matched_id"] = current_arc.get("id")
    if current_outcome["job_status"] != "succeeded":
        current_problems.append(
            f"the current-pair round did not succeed: {current_outcome['message'][:300]!r}"
        )
    if current_outcome["saved_reload"] is not True:
        current_problems.append("the current-pair round did not save and reload")
    if current_outcome["resolution"].get("matched_geometry_id") != current_arc.get("id"):
        current_problems.append(
            f"the current pair matched {current_outcome['resolution'].get('matched_geometry_id')!r}, "
            f"expected the radius-8 rim {current_arc.get('id')!r}"
        )
    current_volume = current_outcome["volume_mm3"]
    if current_volume is None:
        current_problems.append("volume not measurable after the current-pair round")
    elif current_volume >= fresh_remodel["volume_mm3"]:
        current_problems.append(
            f"volume {current_volume!r} did not drop below {fresh_remodel['volume_mm3']!r}"
        )
    current_entry["problems"] = current_problems
    current_entry["passed"] = not current_problems
    runner.case(current_entry)


async def main_live(output: Path, run_id: str) -> int:
    require_manual_start(ROOT / "config.json")
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT)
    async with Client(params, read_timeout_seconds=300) as client:
        runner = LiveRunner(
            client,
            output,
            TASK,
            "four remaining on_faces scenarios: shared segment pair, seam-split rim, "
            "same-radius circles, stale pair after reshape",
            run_id,
        )
        try:
            await runner.start()
            runner.report["hang_budget_seconds"] = HANG_BUDGET_SECONDS
            await case_shared_pair(runner)
            await case_seam_split_rim(runner)
            await case_same_radius(runner)
            await case_stale_after_reshape(runner)
        except BaseException as error:
            runner.report["stopped"] = f"{type(error).__name__}: {error}"
            runner.finish()
            raise
    summary = runner.finish()
    print(json.dumps(summary, ensure_ascii=False))
    rows = [
        {
            key: case.get(key)
            for key in ("case", "job_status", "volume_mm3", "verified", "problems", "passed")
        }
        for case in runner.report["cases"]
    ]
    print(json.dumps({"passed": runner.report["passed"], "cases": rows}, ensure_ascii=False))
    return 0 if runner.report["passed"] else 1


def contract() -> dict:
    return {
        "fixtures": {
            "notched_block": {
                "plan": "30x20x10 block, 4 mm wide notch through the top-front edge down to z=5",
                "expected_volume_mm3": NOTCH_BLOCK_VOLUME_MM3,
                "shared_edges": "top/front share 10 mm and 16 mm straight edges",
            },
            "hole_block": {
                "plan": "30x20x10 block, O10 through hole at (15,10)",
                "expected_volume_mm3": HOLE_BLOCK_VOLUME_MM3,
                "seam": "the hole wall is reported as two half cylinders, splitting the rim",
            },
            "two_hole_block": {
                "plan": "60x20x10 block, O10 through holes at (15,10) and (45,10)",
                "expected_volume_mm3": TWO_HOLE_VOLUME_MM3,
            },
            "reshaped_block": {
                "plan": "hole_block then an O16 through hole at the same center",
                "expected_volume_mm3": RESHAPED_VOLUME_MM3,
            },
        },
        "cases": {
            "shared_pair_default_refuses": "on_faces with two shared edges is refused with both ids",
            "shared_pair_expected_count_two": (
                "declaring expected_count=2 still refuses and lists the two segments"
            ),
            "shared_pair_length_filter_rounds": (
                "length_range_mm=[12,20] selects the 16 mm edge alone and rounds it"
            ),
            "seam_pair_1/2": "each [top, wall half] pair resolves its own rim arc",
            "seam_two_halves_are_distinct": "the two arcs are distinct and add up to one circle",
            "same_radius_hole_1/2": (
                "rounding one same-radius hole keeps the other hole's rim measured"
            ),
            "stale_pair_after_reshape": (
                "old face ids are judged against the current inspection and never applied blindly"
            ),
            "current_pair_after_reshape": (
                "ids read from the reshaped model round the O16 rim with saved reload"
            ),
        },
    }


def provenance() -> dict:
    from version import VERSION

    return {
        "version": VERSION,
        "environment": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "auto_start_creo": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    output = args.output or ROOT / "build" / "feat097_selector_scenarios" / run_id / "report.json"
    if output.exists():
        raise SystemExit(f"refusing to overwrite {output}")
    if args.live:
        if not args.confirm_session_usable:
            print("live runs require --confirm-session-usable", file=sys.stderr)
            return 2
        return asyncio.run(main_live(output, run_id))
    report = {
        "task": TASK,
        "mode": "offline",
        "native_acceptance": "not_run",
        "contract": contract(),
        "plans": {
            "notched_block": notched_block_plan(),
            "block_with_hole": block_with_hole_plan(),
            "two_hole_block": two_hole_plan(),
            "enlarge_hole": enlarge_hole_plan(),
            "round": round_operations(on_faces_selector(1, 2), "round_shared"),
        },
        "provenance": provenance(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_name("report.sha256").write_text(f"{digest}  {output.name}\n", encoding="utf-8")
    print(json.dumps({"report": str(output), "contract": report["contract"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
