"""FEAT-119 live route: cut a tab free, then fold it (P08 ear analogue).

The 2026-12-04 feedback (5.1/5.2) described the P08 ear as "cut relief first, then
fold the ear". The operations now exist separately; this driver proves they
compose on one sheetmetal body:

* 200 x 100 x 1 native planar wall;
* two through slots free a 20 x 20 tab on the +X edge;
* a bend line sketch on the tab's top face, 1 mm inside its base;
* one 90 deg R1 sheetmetal_bend folds the tab up;
* volume is preserved, the envelope grows in Z, and the saved file reloads.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under ``build/feat119_ear_route/``
and is never overwritten.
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
TAB_Y0 = 40.0
TAB_Y1 = 60.0
TAB_X0 = 180.0
TAB_X1 = 200.0
SLOT_WIDTH_MM = 4.0
BEND_X = TAB_X0 + 1.0
VOLUME_TOLERANCE = 0.01
ENVELOPE_TOLERANCE_MM = 3.0


def box_size(box: dict) -> list[float]:
    return [box["max"][axis] - box["min"][axis] for axis in range(3)]


def find_tab_top(surfaces: list[dict]) -> dict | None:
    """The top face at z=1; its bbox is the untrimmed surface extent, so pick the
    largest one and rely on the sketch/line being inside the trimmed tab area."""
    best = None
    for surface in surfaces:
        if not isinstance(surface, dict):
            continue
        box = surface.get("bbox")
        if not isinstance(box, list) or len(box) != 2:
            continue
        low, high = box[0], box[1]
        if (
            abs(min(low[2], high[2]) - THICKNESS_MM) <= 1e-6
            and abs(max(low[2], high[2]) - THICKNESS_MM) <= 1e-6
        ):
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

    part, _, result = job(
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
        model_name=f"f119_ear_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    check("wall_built", result["status"] == "succeeded", result.get("message"))

    _, native_slots, result = job(
        "slots",
        [
            {
                "op": "sketch",
                "label": "slot_sk",
                "plane": "XY",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "slot_low",
                        "min": [TAB_X0, TAB_Y0 - SLOT_WIDTH_MM],
                        "max": [TAB_X1, TAB_Y0],
                    },
                    {
                        "type": "rectangle",
                        "name": "slot_high",
                        "min": [TAB_X0, TAB_Y1],
                        "max": [TAB_X1, TAB_Y1 + SLOT_WIDTH_MM],
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "tab_slots",
                "sketch": "slot_sk",
                "mode": "cut",
                "depth_type": "through_all",
                "direction": "positive",
            },
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    check("tab_slots_cut", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1
    surfaces = (native_slots.get("inspection") or {}).get("surfaces") or []
    tab = find_tab_top(surfaces)
    check("tab_top_face_found", tab is not None, None)
    if tab is None:
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1
    volume_before = (native_slots.get("inspection") or {}).get("volume_mm3")
    report["before_bend"] = {"volume_mm3": volume_before}

    _, _, result = job(
        "bend_line",
        [
            {
                "op": "sketch",
                "label": "ear_bend_line",
                "plane": {
                    "reference": {"kind": "surface", "id": tab["id"]},
                    "origin": [BEND_X, TAB_Y0, THICKNESS_MM],
                    "u_axis": [1.0, 0.0, 0.0],
                    "v_axis": [0.0, 1.0, 0.0],
                },
                "entities": [
                    {
                        "type": "line",
                        "name": "fold",
                        "start": [0.0, 0.0],
                        "end": [0.0, TAB_Y1 - TAB_Y0],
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
                "label": "ear_fold",
                "sketch": "ear_bend_line",
                "surface": {"kind": "surface", "id": tab["id"]},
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
    check("ear_fold_accepted", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1

    after = native_bend.get("inspection") or {}
    volume_after = after.get("volume_mm3")
    envelope = after.get("bounding_box_mm")
    report["after_bend"] = {"volume_mm3": volume_after, "envelope": envelope}
    check(
        "saved_and_reloaded",
        native_bend.get("saved_file_reloaded_and_verified") is True,
        native_bend.get("saved_file_reloaded_and_verified"),
    )
    check(
        "volume_preserved",
        isinstance(volume_before, (int, float))
        and isinstance(volume_after, (int, float))
        and abs(volume_after - volume_before) <= VOLUME_TOLERANCE * volume_before,
        {"before": volume_before, "after": volume_after},
    )
    if isinstance(envelope, dict):
        size = box_size(envelope)
        report["fold_side"] = "up" if envelope["max"][2] > THICKNESS_MM else "down"
        check(
            "ear_folded_by_tab_height",
            abs(size[2] - (TAB_Y1 - TAB_Y0 + THICKNESS_MM + 1.0)) <= ENVELOPE_TOLERANCE_MM,
            {"size_mm": size, "fold_side": report["fold_side"]},
        )
    else:
        check("ear_folded_by_tab_height", False, envelope)
    check(
        "still_sheetmetal",
        len(
            [
                item
                for item in after.get("surfaces") or []
                if isinstance(item, dict) and int(item.get("sheetmetal_type") or 0) >= 1
            ]
        )
        >= 3,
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
        default=ROOT / "build" / "feat119_ear_route" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
