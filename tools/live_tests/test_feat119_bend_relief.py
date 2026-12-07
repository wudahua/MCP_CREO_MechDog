"""FEAT-119 live acceptance: sketched bend with a rectangular bend-end relief.

The 2026-12-04 feedback (5.1) listed the pre-bend relief (让空) as part of the P08
closure. ``sheetmetal_bend`` now accepts the same relief contract as
``sheetmetal_flange``: a rectangular notch with explicit blind width/depth on
``side1``/``side2``/``both``. This driver bends a 200 x 100 x 1 wall 90 deg and
checks that the requested notch persists in the created feature, the part still
reloads, and the bend envelope is the same as the unrelieved bend.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/feat119_bend_relief/`` and is never overwritten.
"""

from __future__ import annotations

import argparse
import json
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

LENGTH_MM = 200.0
WIDTH_MM = 100.0
THICKNESS_MM = 1.0
RELIEF_WIDTH_MM = 2.0
RELIEF_DEPTH_MM = 2.0
PLANE_SURFACE_TYPE = 34
PRO_BEND_RLF_RECTANGULAR = 3
PRO_BEND_RLF_DEPTH_BLIND = -4  # PRO_DIM_ENTER (ProSmtFlangeWall.h)


def box_size(box: dict) -> list[float]:
    return [box["max"][axis] - box["min"][axis] for axis in range(3)]


def top_face(surfaces: list[dict]) -> dict | None:
    best = None
    for surface in surfaces:
        if not isinstance(surface, dict):
            continue
        if surface.get("type") not in (PLANE_SURFACE_TYPE, "plane"):
            continue
        normal = surface.get("normal")
        if not isinstance(normal, list) or abs(normal[2]) < 0.999:
            continue
        box = surface.get("bbox")
        if not isinstance(box, list) or len(box) != 2:
            continue
        low, high = box[0], box[1]
        if abs(min(low[2], high[2]) - THICKNESS_MM) > 1e-6:
            continue
        area = abs(high[0] - low[0]) * abs(high[1] - low[1])
        if best is None or area > best[0]:
            best = (area, surface)
    return best[1] if best else None


def run(report_dir: Path) -> int:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
    suffix = uuid.uuid4().hex[:6]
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
        return created, native, result

    part, native, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "wall_base",
                "plane": "XY",
                "length": LENGTH_MM,
                "width": WIDTH_MM,
                "thickness": THICKNESS_MM,
                "direction": "positive",
            }
        ],
        model_name=f"f119_relief_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    if result["status"] != "succeeded":
        report["failures"] = failures + ["wall_failed"]
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(report["failures"], ensure_ascii=False))
        return 1
    inspection = native.get("inspection") or {}
    surface = top_face(inspection.get("surfaces") or [])
    check("top_face_found", surface is not None, None)
    if surface is None:
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1

    _, _, result = job(
        "bend_line",
        [
            {
                "op": "sketch",
                "label": "bend_line",
                "plane": {
                    "reference": {"kind": "surface", "id": surface["id"]},
                    "origin": [0.0, 0.0, THICKNESS_MM],
                    "u_axis": [1.0, 0.0, 0.0],
                    "v_axis": [0.0, 1.0, 0.0],
                },
                "entities": [
                    {
                        "type": "line",
                        "name": "fold",
                        "start": [LENGTH_MM / 2, 0.0],
                        "end": [LENGTH_MM / 2, WIDTH_MM],
                    }
                ],
            }
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    check("bend_line_sketched", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1

    _, native_bend, result = job(
        "bend",
        [
            {
                "op": "sheetmetal_bend",
                "label": "bend_with_relief",
                "sketch": "bend_line",
                "surface": {"kind": "surface", "id": surface["id"]},
                "angle_deg": 90.0,
                "radius": 1.0,
                "relief": {
                    "type": "rectangular",
                    "ends": "both",
                    "width": RELIEF_WIDTH_MM,
                    "depth": RELIEF_DEPTH_MM,
                },
            }
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    report["bend_status"] = result["status"]
    report["bend_message"] = result["message"]
    check("bend_with_relief_accepted", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1

    after = native_bend.get("inspection") or {}
    envelope = after.get("bounding_box_mm")
    report["after"] = {"volume_mm3": after.get("volume_mm3"), "envelope": envelope}
    check(
        "saved_and_reloaded",
        native_bend.get("saved_file_reloaded_and_verified") is True,
        native_bend.get("saved_file_reloaded_and_verified"),
    )
    if isinstance(envelope, dict):
        size = box_size(envelope)
        check(
            "envelope_still_folds",
            abs(size[2] - (LENGTH_MM / 2 + 1.0 + THICKNESS_MM)) <= 3.0
            and abs(size[0] - (LENGTH_MM / 2 + 1.0 + THICKNESS_MM)) <= 3.0,
            {"size_mm": size},
        )
    else:
        check("envelope_still_folds", False, envelope)
    record = next(
        (
            item
            for item in native_bend.get("operations") or []
            if isinstance(item, dict) and item.get("label") == "bend_with_relief"
        ),
        None,
    )
    report["bend_record"] = record
    relief = (record or {}).get("bend", {}).get("relief")
    check("relief_receipt_present", isinstance(relief, dict), relief)
    if isinstance(relief, dict):
        sides = relief.get("sides") or []
        check(
            "relief_persisted_on_both_sides",
            len(sides) == 2
            and all(side.get("type") == PRO_BEND_RLF_RECTANGULAR for side in sides)
            and all(side.get("depth_type") == PRO_BEND_RLF_DEPTH_BLIND for side in sides)
            and all(
                abs(float(side.get("width_mm", -1)) - RELIEF_WIDTH_MM) <= 1e-6 for side in sides
            )
            and all(
                abs(float(side.get("depth_mm", -1)) - RELIEF_DEPTH_MM) <= 1e-6 for side in sides
            ),
            sides,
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
        default=ROOT / "build" / "feat119_bend_relief" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
