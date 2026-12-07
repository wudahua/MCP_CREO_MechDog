"""FEAT-119 probe: can one sheetmetal_bend feature carry two bend lines?

The 2026-12-04 feedback (5.1) listed multi-segment bend lines as remaining. The
schema already accepts a curve list and the native builder passes every ordinary
curve of the sketch, but Creo's acceptance is unproven. This probe builds a
200 x 100 x 1 wall, draws two parallel bend lines at u=50 and u=150 in one
sketch, and submits one bend. It reports whether the kernel accepts the feature
and whether the saved file reloads; the numeric envelope is recorded either way.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/feat119_multi_bend_line/`` and is never overwritten.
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
BEND_LINES_U = (50.0, 150.0)
PLANE_SURFACE_TYPE = 34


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
        model_name=f"f119_multi_{suffix}",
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
        "bend_lines",
        [
            {
                "op": "sketch",
                "label": "bend_lines",
                "plane": {
                    "reference": {"kind": "surface", "id": surface["id"]},
                    "origin": [0.0, 0.0, THICKNESS_MM],
                    "u_axis": [1.0, 0.0, 0.0],
                    "v_axis": [0.0, 1.0, 0.0],
                },
                "entities": [
                    {
                        "type": "line",
                        "name": f"fold_{index}",
                        "start": [u, 0.0],
                        "end": [u, WIDTH_MM],
                    }
                    for index, u in enumerate(BEND_LINES_U)
                ],
            }
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    check("two_bend_lines_sketched", result["status"] == "succeeded", result.get("message"))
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
                "label": "double_bend",
                "sketch": "bend_lines",
                "surface": {"kind": "surface", "id": surface["id"]},
                "angle_deg": 90.0,
                "radius": 1.0,
            }
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    report["bend_status"] = result["status"]
    report["bend_message"] = result["message"]
    check("two_bend_lines_accepted", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1

    after = native_bend.get("inspection") or {}
    report["after"] = {
        "volume_mm3": after.get("volume_mm3"),
        "envelope": after.get("bounding_box_mm"),
    }
    record = next(
        (
            item
            for item in native_bend.get("operations") or []
            if isinstance(item, dict) and item.get("label") == "double_bend"
        ),
        None,
    )
    report["bend_record"] = record
    receipt = (record or {}).get("bend") or {}
    check(
        "receipt_carries_two_curves",
        isinstance(receipt.get("curves"), list) and len(receipt["curves"]) >= 2,
        receipt.get("curves"),
    )
    check(
        "saved_and_reloaded",
        native_bend.get("saved_file_reloaded_and_verified") is True,
        native_bend.get("saved_file_reloaded_and_verified"),
    )
    check(
        "still_sheetmetal_body",
        len(
            [
                item
                for item in after.get("surfaces") or []
                if isinstance(item, dict) and int(item.get("sheetmetal_type") or 0) >= 1
            ]
        )
        >= 2,
        None,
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
        default=ROOT / "build" / "feat119_multi_bend_line" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
