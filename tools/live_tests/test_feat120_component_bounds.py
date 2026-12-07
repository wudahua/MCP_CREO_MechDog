"""FEAT-120 live assembly audit: per-component world boxes and extreme reverse lookup.

The 2026-12-04 TXT modelling feedback (5.5) could not say which instance owned an
out-of-tolerance envelope extreme: the assembly bounding box was only the
tessellated union. This driver builds a small assembly with known world boxes
and checks the three new facts:

* every occurrence has its own world bounding box,
* every envelope extreme names the component that produced it and the point it
  came from,
* the published envelope is the union of the component boxes.

Run only after independently verifying session health and authorization under
AGENTS.md. Requires a live Creo session and a freshly built worker.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bridge  # noqa: E402
from creo_mechdog import generic_bridge as general  # noqa: E402
from tools.test_feedback0358_pattern_scope import (  # noqa: E402
    git_commit_and_dirty,
    sha256_file,
    wait_job,
)

TOLERANCE_MM = 0.02
ROT_Z90 = [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]

#: part A: 40 x 30 x 6 block centred on the origin in XY, extruded +Z.
A_SIZE = [40.0, 30.0]
A_DEPTH = 6.0
#: part B: 10 x 10 x 20 block, extruded +Z.
B_SIZE = [10.0, 10.0]
B_DEPTH = 20.0
#: world placement of the three occurrences.
PLACEMENTS = [
    {"label": "plate_a", "source": "a", "translation": [0.0, 0.0, 0.0], "rotation": None},
    {"label": "plate_b", "source": "b", "translation": [50.0, 0.0, 0.0], "rotation": None},
    {"label": "plate_b_rot", "source": "b", "translation": [50.0, 40.0, 10.0], "rotation": ROT_Z90},
]


def block(label: str, size: list[float], depth: float) -> list[dict]:
    return [
        {
            "op": "sketch",
            "label": f"{label}_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "rectangle",
                    "name": "outline",
                    "min": [-size[0] / 2, -size[1] / 2],
                    "max": [size[0] / 2, size[1] / 2],
                }
            ],
        },
        {"op": "extrude", "label": label, "sketch": f"{label}_profile", "depth": depth},
    ]


def expected_box(source: str, translation: list[float], rotation: list[list[float]] | None):
    """World box of one occurrence from the part box and its placement."""
    if source == "a":
        local_lo, local_hi = [-20.0, -15.0, 0.0], [20.0, 15.0, A_DEPTH]
    else:
        local_lo, local_hi = [-5.0, -5.0, 0.0], [5.0, 5.0, B_DEPTH]
    corners = [
        [x, y, z]
        for x in (local_lo[0], local_hi[0])
        for y in (local_lo[1], local_hi[1])
        for z in (local_lo[2], local_hi[2])
    ]
    world = []
    for corner in corners:
        if rotation is not None:
            corner = [sum(rotation[row][col] * corner[col] for col in range(3)) for row in range(3)]
        world.append([corner[axis] + translation[axis] for axis in range(3)])
    return (
        [min(point[axis] for point in world) for axis in range(3)],
        [max(point[axis] for point in world) for axis in range(3)],
    )


def run(output: Path) -> int:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
    report = {
        "session": session,
        "source": git_commit_and_dirty(),
        "worker_sha256": sha256_file(ROOT / "build/creo_worker.exe"),
        "worker_source_digest": (ROOT / "build/source.sha256").read_text().strip(),
        "tolerance_mm": TOLERANCE_MM,
        "jobs": {},
        "checks": [],
    }
    suffix = uuid.uuid4().hex[:8]
    failures: list[str] = []

    def check(name: str, ok: bool, detail: object) -> None:
        report["checks"].append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)

    def job(key: str, operations: list[dict], **arguments):
        created = general.submit(operations, **arguments)
        result = wait_job(created["job_id"])
        native = json.loads(
            (ROOT / "jobs" / created["job_id"] / "native_result.json").read_text("utf-8")
        )
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "model_id": created["model_id"],
            "status": result["status"],
            "message": result["message"],
        }
        assert result["status"] == "succeeded", result
        return created, native

    part_a, _ = job(
        "part_a",
        block("body", A_SIZE, A_DEPTH),
        model_name=f"f120_a_{suffix}",
        model_type="part",
    )
    part_b, _ = job(
        "part_b",
        block("body", B_SIZE, B_DEPTH),
        model_name=f"f120_b_{suffix}",
        model_type="part",
    )

    operations = []
    for placement in PLACEMENTS:
        operation = {
            "op": "assemble_component",
            "label": placement["label"],
            "source_model_id": (part_a if placement["source"] == "a" else part_b)["model_id"],
            "translation": placement["translation"],
            "placement": "fixed",
        }
        if placement["rotation"] is not None:
            operation["rotation_matrix"] = placement["rotation"]
        operations.append(operation)
    assembly, native = job(
        "assembly",
        operations,
        model_name=f"f120_asm_{suffix}",
        model_type="assembly",
    )

    inspection = native.get("inspection") or {}
    report["inspection_keys"] = sorted(inspection)
    components = inspection.get("component_bounds") or {}
    items = components.get("items") or []
    check("component_bounds_present", bool(items), components.get("component_count"))
    check(
        "component_count_matches_occurrences",
        components.get("component_count") == len(PLACEMENTS),
        components.get("component_count"),
    )
    check(
        "every_component_measured",
        components.get("measured_component_count") == len(PLACEMENTS),
        components.get("measured_component_count"),
    )

    measured_boxes: list[tuple[list[float], list[float]]] = []
    for item in items:
        box = item.get("bounding_box_mm")
        if not isinstance(box, dict):
            check(f"component_{item.get('feature_id')}_measured", False, item)
            continue
        measured_boxes.append((box["min"], box["max"]))
    check("component_box_count", len(measured_boxes) == len(PLACEMENTS), len(measured_boxes))

    expected = [expected_box(p["source"], p["translation"], p["rotation"]) for p in PLACEMENTS]
    # The occurrence order follows the assembly feature order, so compare the
    # measured boxes against the expected ones in that order.
    for index, (measured, wanted) in enumerate(zip(measured_boxes, expected, strict=True)):
        delta = max(abs(measured[0][axis] - wanted[0][axis]) for axis in range(3)) + max(
            abs(measured[1][axis] - wanted[1][axis]) for axis in range(3)
        )
        check(
            f"component_{index}_world_box",
            delta <= TOLERANCE_MM,
            {"delta_mm": delta, "wanted": wanted, "measured": measured},
        )

    envelope = inspection.get("bounding_box_mm")
    union_lo = (
        [min(box[0][axis] for box in measured_boxes) for axis in range(3)]
        if measured_boxes
        else None
    )
    union_hi = (
        [max(box[1][axis] for box in measured_boxes) for axis in range(3)]
        if measured_boxes
        else None
    )
    if isinstance(envelope, dict) and union_lo and union_hi:
        envelope_delta = max(
            abs(envelope["min"][axis] - union_lo[axis]) for axis in range(3)
        ) + max(abs(envelope["max"][axis] - union_hi[axis]) for axis in range(3))
        check("envelope_is_union_of_components", envelope_delta <= TOLERANCE_MM, envelope_delta)
    else:
        check("envelope_is_union_of_components", False, envelope)

    extremes = inspection.get("bounding_box_extremes") or {}
    check("extremes_present", all(axis in extremes for axis in ("x", "y", "z")), sorted(extremes))
    for axis, name in enumerate(("x", "y", "z")):
        entry = extremes.get(name) or {}
        for side in ("min", "max"):
            side_entry = entry.get(side)
            if not isinstance(side_entry, dict):
                check(f"extreme_{name}_{side}_present", False, entry)
                continue
            owner = side_entry.get("feature_id")
            owner_box = next(
                (item for item in items if item.get("feature_id") == owner),
                None,
            )
            ok = isinstance(owner_box, dict) and owner_box.get("bounding_box_mm") is not None
            check(f"extreme_{name}_{side}_owner_resolvable", ok, side_entry)
            if ok:
                value = side_entry["value_mm"]
                box = owner_box["bounding_box_mm"]
                expected_value = box["min"][axis] if side == "min" else box["max"][axis]
                check(
                    f"extreme_{name}_{side}_matches_owner_box",
                    abs(value - expected_value) <= TOLERANCE_MM,
                    {"value_mm": value, "owner_box_value_mm": expected_value},
                )

    consistency = inspection.get("envelope_consistency") or {}
    check(
        "envelope_consistency_reported",
        consistency.get("state") == "consistent",
        consistency,
    )

    # The Python projection must carry the audit in both detail levels.
    compact = general.inspect_model(assembly["model_id"], detail="compact")
    compact_inspection = compact.get("inspection") or {}
    report["compact_projection"] = {
        "component_bounds": compact_inspection.get("component_bounds"),
        "bounding_box_extremes": compact_inspection.get("bounding_box_extremes"),
        "envelope_consistency": compact_inspection.get("envelope_consistency"),
    }
    check(
        "compact_summary_carries_component_counts",
        isinstance(compact_inspection.get("component_bounds"), dict)
        and compact_inspection["component_bounds"].get("component_count") == len(PLACEMENTS),
        compact_inspection.get("component_bounds"),
    )
    check(
        "compact_summary_carries_extremes",
        isinstance(compact_inspection.get("bounding_box_extremes"), dict),
        compact_inspection.get("bounding_box_extremes"),
    )

    report["failures"] = failures
    report["passed"] = not failures
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"passed": not failures, "failures": failures}, ensure_ascii=False))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "build" / "feat120_component_bounds.json",
        help="where the evidence report is written",
    )
    return run(parser.parse_args().report)


if __name__ == "__main__":
    raise SystemExit(main())
