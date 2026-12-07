"""FEAT-120 live assembly audit: cylinder axes, surface reverse lookup, native outline.

The 2026-12-04 TXT feedback (5.5) asked for per-component hole/cylinder measurement
and for an extreme to be traceable to a surface, not just to an occurrence. This
driver builds an assembly with a known through hole and checks the new facts:

* ``component_cylindrical_axes`` lists world-space cylinder faces per occurrence
  with a unit axis, radius, and a span measured on the face;
* the two occurrences of the holed part report their own transformed axis origin;
* ``bounding_box_extremes`` carries the owning ``surface_id``;
* ``native_outline_mm`` is available and ``outline_vs_tessellation`` states the
  three-way comparison.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/feat120_assembly_axes/`` and is never overwritten.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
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

ROT_Z90 = [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]
A_SIZE = [40.0, 30.0]
A_DEPTH = 6.0
HOLE_CENTER = [10.0, 5.0]
HOLE_RADIUS = 5.0
B_SIZE = [10.0, 10.0]
B_DEPTH = 20.0
TOLERANCE_MM = 0.02
AXIS_TOLERANCE = 1e-6


def block_operations(label: str, size: list[float], depth: float) -> list[dict]:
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


def hole_operations(label: str, depth: float) -> list[dict]:
    return [
        {
            "op": "sketch",
            "label": f"{label}_hole_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "circle",
                    "name": "hole",
                    "center": HOLE_CENTER,
                    "radius": HOLE_RADIUS,
                }
            ],
        },
        {
            "op": "extrude",
            "label": f"{label}_hole",
            "sketch": f"{label}_hole_profile",
            "depth": depth,
            "mode": "cut",
            "direction": "positive",
            "depth_type": "blind",
        },
    ]


def rotate(point: list[float]) -> list[float]:
    # The assembly receiver applies the placement matrix as a row vector
    # (p' = p * R): a local (10, 5) becomes (-5, 10) for the Z90 matrix below.
    return [sum(point[row] * ROT_Z90[row][col] for row in range(3)) for col in range(3)]


def run(report_dir: Path) -> int:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
    suffix = uuid.uuid4().hex[:8]
    report = {
        "session": session,
        "source": git_commit_and_dirty(),
        "worker_sha256": sha256_file(ROOT / "build/creo_worker.exe"),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "jobs": {},
        "checks": [],
    }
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
        if result["status"] != "succeeded":
            report["failures"] = failures + [f"{key}_failed"]
            report_dir.mkdir(parents=True, exist_ok=True)
            (report_dir / "report.json").write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            print(json.dumps(report["failures"], ensure_ascii=False))
            raise SystemExit(1)
        return created, native

    part_a, _ = job(
        "part_a",
        block_operations("body_a", A_SIZE, A_DEPTH) + hole_operations("body_a", A_DEPTH),
        model_name=f"f120ax_a_{suffix}",
        model_type="part",
    )
    part_b, _ = job(
        "part_b",
        block_operations("body_b", B_SIZE, B_DEPTH),
        model_name=f"f120ax_b_{suffix}",
        model_type="part",
    )

    placements = [
        {"label": "plate_a", "model_id": part_a["model_id"], "translation": [0.0, 0.0, 0.0]},
        {
            "label": "plate_a_rot",
            "model_id": part_a["model_id"],
            "translation": [60.0, 0.0, 0.0],
            "rotation_matrix": ROT_Z90,
        },
        {"label": "plate_b", "model_id": part_b["model_id"], "translation": [0.0, 50.0, 0.0]},
    ]
    operations = []
    for placement in placements:
        operation = {
            "op": "assemble_component",
            "label": placement["label"],
            "source_model_id": placement["model_id"],
            "translation": placement["translation"],
            "placement": "fixed",
        }
        if "rotation_matrix" in placement:
            operation["rotation_matrix"] = placement["rotation_matrix"]
        operations.append(operation)
    assembly, native = job(
        "assembly",
        operations,
        model_name=f"f120ax_asm_{suffix}",
        model_type="assembly",
    )

    inspection = native.get("inspection") or {}
    components = inspection.get("component_bounds") or {}
    items = components.get("items") or []
    check(
        "component_count_matches_occurrences",
        components.get("component_count") == len(placements),
        components.get("component_count"),
    )
    check(
        "holed_occurrence_axis_counts",
        sum(item.get("cylindrical_axis_count", 0) for item in items) >= 2,
        [item.get("cylindrical_axis_count") for item in items],
    )

    axes = inspection.get("component_cylindrical_axes") or {}
    axis_items = axes.get("items") or []
    report["component_cylindrical_axes"] = axes
    check("cylinder_axes_present", bool(axis_items), axes.get("axis_count"))
    check(
        "cylinder_axis_count_bounded",
        isinstance(axes.get("axis_count"), int)
        and axes["axis_count"] == len(axis_items)
        and axes.get("truncated") is False,
        {"axis_count": axes.get("axis_count"), "returned": len(axis_items)},
    )
    for item in axis_items:
        if abs(float(item.get("radius_mm", -1)) - HOLE_RADIUS) > TOLERANCE_MM:
            check("cylinder_radius_matches_hole", False, item)
            break
    else:
        check("cylinder_radius_matches_hole", bool(axis_items), HOLE_RADIUS)
    for item in axis_items:
        axis = item.get("axis_world") or []
        length = math.sqrt(sum(value * value for value in axis)) if len(axis) == 3 else 0.0
        if abs(length - 1.0) > AXIS_TOLERANCE or abs(abs(axis[2]) - 1.0) > AXIS_TOLERANCE:
            check("cylinder_axis_is_world_z", False, item)
            break
    else:
        check(
            "cylinder_axis_is_world_z",
            bool(axis_items),
            [item.get("axis_world") for item in axis_items],
        )
    for item in axis_items:
        span = item.get("span_mm")
        if (
            not isinstance(span, list)
            or len(span) != 2
            or abs(span[1] - span[0] - A_DEPTH) > TOLERANCE_MM
        ):
            check("cylinder_span_matches_thickness", False, item)
            break
    else:
        check("cylinder_span_matches_thickness", bool(axis_items), A_DEPTH)

    # The two occurrences must report their own transformed axis origin. The
    # local hole center is (10, 5); after the Z90 rotation it becomes (5, -10)
    # and then the 60 mm translation.
    origin_a = [HOLE_CENTER[0], HOLE_CENTER[1]]
    rotated = rotate([HOLE_CENTER[0], HOLE_CENTER[1], 0.0])
    origin_rot = [rotated[0] + 60.0, rotated[1]]
    found = {"origin": False, "rotated": False}
    for item in axis_items:
        origin = item.get("origin_mm") or []
        if len(origin) != 3:
            continue
        if (
            abs(origin[0] - origin_a[0]) <= TOLERANCE_MM
            and abs(origin[1] - origin_a[1]) <= TOLERANCE_MM
        ):
            found["origin"] = True
        if (
            abs(origin[0] - origin_rot[0]) <= TOLERANCE_MM
            and abs(origin[1] - origin_rot[1]) <= TOLERANCE_MM
        ):
            found["rotated"] = True
    check("axis_origins_transform_per_occurrence", all(found.values()), found)

    extremes = inspection.get("bounding_box_extremes") or {}
    surface_ids = []
    for axis_name in ("x", "y", "z"):
        for side in ("min", "max"):
            entry = (extremes.get(axis_name) or {}).get(side) or {}
            surface_ids.append(entry.get("surface_id"))
    check(
        "extremes_name_a_surface",
        all(type(value) is int and value >= 0 for value in surface_ids),
        surface_ids,
    )

    outline = inspection.get("native_outline_mm") or {}
    comparison = inspection.get("outline_vs_tessellation") or {}
    report["native_outline"] = outline
    report["outline_vs_tessellation"] = comparison
    check("native_outline_available", outline.get("available") is True, outline)
    check(
        "outline_vs_tessellation_reported",
        comparison.get("state") in ("consistent", "mismatch")
        and isinstance(comparison.get("max_delta_mm"), (int, float)),
        comparison,
    )

    compact = general.inspect_model(assembly["model_id"], detail="compact")
    compact_inspection = compact.get("inspection") or {}
    report["compact_projection"] = {
        "component_cylindrical_axes": compact_inspection.get("component_cylindrical_axes"),
        "outline_vs_tessellation": compact_inspection.get("outline_vs_tessellation"),
    }
    check(
        "compact_summary_carries_axis_counts",
        isinstance(compact_inspection.get("component_cylindrical_axes"), dict)
        and compact_inspection["component_cylindrical_axes"].get("axis_count")
        == axes.get("axis_count"),
        compact_inspection.get("component_cylindrical_axes"),
    )
    check(
        "compact_summary_carries_outline_comparison",
        isinstance(compact_inspection.get("outline_vs_tessellation"), dict),
        compact_inspection.get("outline_vs_tessellation"),
    )

    report["failures"] = failures
    report["passed"] = not failures
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({"passed": not failures, "failures": failures}, ensure_ascii=False))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=ROOT / "build" / "feat120_assembly_axes" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
