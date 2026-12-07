"""Gap 7.1 / FEAT-119 live acceptance: P08 blank and R23.06 round ends.

The 2026-12-04 TXT feedback named P08 (立柱支架) as the first closed loop:
41 x 151 x 2 mm blank, R23.06 round ends at Y = +/-75.5, side lips at
X = +/-24.405, six openings, two vertical ears and the hole/slot cuts. This
driver verifies the first two stages with the project's own sheetmetal
operations (no imported geometry):

* ``sheetmetal_planar_wall`` 41 x 151 x 2 with thickness toward -Z;
* two sketch+cut round ends whose contours are the TXT three-point R23.06 arcs
  through (+/-20.5, +/-63) and (0, +/-75.5).

The side lip is not built here: live probes of ``sheetmetal_flange`` show the
gauge staying flush with the attachment edge (X stops at 20.5 + thickness),
both with the SDK's inside and outside radius side, so the TXT target
X = +/-24.405 is still an open gap recorded in FEAT-119. Keeping this driver to
the verified stages makes the gap visible instead of hiding it in a failing
whole-part script.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/feat119_p08_ends/`` and is never overwritten.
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

HALF_X = 20.5
HALF_Y = 75.5
ROUND_Y = 63.0
THICKNESS = 2.0
ENVELOPE_TOL = 0.15


def arc3(name: str, start: list[float], on_arc: list[float], end: list[float]) -> dict:
    """A three-point arc: the schema solves centre/radius/angles exactly."""
    return {"type": "arc", "name": name, "three_points": [start, on_arc, end]}


def line(name: str, start: list[float], end: list[float]) -> dict:
    return {"type": "line", "name": name, "start": start, "end": end}


def box_size(box: dict) -> list[float]:
    return [box["max"][axis] - box["min"][axis] for axis in range(3)]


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

    def job(key: str, operations: list[dict], **arguments) -> tuple[dict, dict]:
        created = general.submit(operations, **arguments)
        record = wait_job(created["job_id"])
        native = json.loads(
            (ROOT / "jobs" / created["job_id"] / "native_result.json").read_text("utf-8")
        )
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "model_id": created["model_id"],
            "status": record["status"],
            "message": record.get("message"),
        }
        if record["status"] != "succeeded":
            report["failures"] = failures + [f"{key}_failed"]
            report_dir.mkdir(parents=True, exist_ok=True)
            (report_dir / "report.json").write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            print(json.dumps(report["failures"], ensure_ascii=False))
            raise SystemExit(1)
        return created, native

    part, native_wall = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "p08_base",
                "plane": "XY",
                "origin": [-HALF_X, -HALF_Y],
                "length": 2 * HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=f"p08_ends_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    wall_box = (native_wall.get("inspection") or {}).get("bounding_box_mm") or {}
    check(
        "wall_blank_size",
        isinstance(wall_box, dict)
        and abs(box_size(wall_box)[0] - 2 * HALF_X) <= 1e-3
        and abs(box_size(wall_box)[1] - 2 * HALF_Y) <= 1e-3
        and abs(box_size(wall_box)[2] - THICKNESS) <= 1e-3,
        wall_box,
    )
    check(
        "wall_plate_on_negative_z",
        isinstance(wall_box, dict)
        and abs(wall_box["max"][2]) <= 1e-3
        and abs(wall_box["min"][2] + THICKNESS) <= 1e-3,
        wall_box,
    )

    # TXT sketches 6/7: the cut region is everything above (or below) the
    # three-point R23.06 arc through (+/-20.5, +/-63) and (0, +/-75.5).
    top_entities = [
        arc3("round_top", [-HALF_X, ROUND_Y], [0.0, HALF_Y], [HALF_X, ROUND_Y]),
        line("t_right", [HALF_X, ROUND_Y], [HALF_X, 80.0]),
        line("t_top", [HALF_X, 80.0], [-HALF_X, 80.0]),
        line("t_left", [-HALF_X, 80.0], [-HALF_X, ROUND_Y]),
    ]
    bottom_entities = [
        arc3("round_bottom", [HALF_X, -ROUND_Y], [0.0, -HALF_Y], [-HALF_X, -ROUND_Y]),
        line("b_left", [-HALF_X, -ROUND_Y], [-HALF_X, -80.0]),
        line("b_bottom", [-HALF_X, -80.0], [HALF_X, -80.0]),
        line("b_right", [HALF_X, -80.0], [HALF_X, -ROUND_Y]),
    ]
    _, native_ends = job(
        "ends",
        [
            {
                "op": "sketch",
                "label": "p08_top_round_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "snap_endpoints": True,
                "max_endpoint_move_mm": 0.01,
                "entities": top_entities,
            },
            {
                "op": "extrude",
                "label": "p08_top_round",
                "sketch": "p08_top_round_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
            {
                "op": "sketch",
                "label": "p08_bottom_round_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "snap_endpoints": True,
                "max_endpoint_move_mm": 0.01,
                "entities": bottom_entities,
            },
            {
                "op": "extrude",
                "label": "p08_bottom_round",
                "sketch": "p08_bottom_round_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    ends_box = (native_ends.get("inspection") or {}).get("bounding_box_mm") or {}
    check(
        "round_ends_keep_outer_extent",
        isinstance(ends_box, dict)
        and abs(ends_box["min"][1] + HALF_Y) <= ENVELOPE_TOL
        and abs(ends_box["max"][1] - HALF_Y) <= ENVELOPE_TOL
        and abs(ends_box["max"][0] - HALF_X) <= ENVELOPE_TOL
        and abs(ends_box["min"][0] + HALF_X) <= ENVELOPE_TOL,
        ends_box,
    )
    check(
        "round_ends_keep_flat_plate_thickness",
        isinstance(ends_box, dict)
        and abs(ends_box["max"][2]) <= 1e-3
        and abs(ends_box["min"][2] + THICKNESS) <= 1e-3,
        ends_box,
    )
    check(
        "ends_saved_and_reloaded",
        native_ends.get("saved_file_reloaded_and_verified") is True,
        native_ends.get("saved_file_reloaded_and_verified"),
    )

    report["known_gap"] = (
        "side lip at X = +/-24.405 is not built: sheetmetal_flange places the gauge flush "
        "with the attachment edge (X stops at half width + thickness) with both inside and "
        "outside radius side; see FEAT-119 remaining scope"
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
        default=ROOT / "build" / "feat119_p08_ends" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
