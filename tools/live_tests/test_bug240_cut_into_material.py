"""BUG-240 / gap 5.8 live acceptance: ``extrude(into_material=true)``.

The 2026-12-04 feedback (5.8) showed that a cut whose ``direction`` points away
from the material returns ``no_material_removed`` and the caller has to derive
the face side by hand. This driver proves the new high-level contract:

* a 40 x 40 x 10 mm block on XY;
* a 5 mm-radius circle sketch on the same XY plane, submitted with
  ``direction="negative"`` (away from the block) and ``into_material=true``;
* the native executor measures the material interval along the sketch normal,
  flips the cut to positive, publishes ``cut_direction`` and removes the
  cylinder;
* the saved file must reload.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/bug240_cut_into_material/`` and is never overwritten.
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

BOX_MM = 40.0
HEIGHT_MM = 10.0
HOLE_RADIUS_MM = 5.0
EXPECTED_REMOVED_MM3 = math.pi * HOLE_RADIUS_MM**2 * HEIGHT_MM
VOLUME_TOLERANCE = 0.02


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

    part, native = job(
        "block",
        [
            {
                "op": "sketch",
                "label": "block_sk",
                "plane": "XY",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "blk",
                        "min": [0.0, 0.0],
                        "max": [BOX_MM, BOX_MM],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "block",
                "sketch": "block_sk",
                "depth": HEIGHT_MM,
                "mode": "add",
                "direction": "positive",
                "depth_type": "blind",
            },
        ],
        model_name=f"b240_into_material_{suffix}",
        model_type="part",
    )
    before = (native.get("inspection") or {}).get("volume_mm3")
    check(
        "block_volume_matches",
        isinstance(before, (int, float)) and abs(before - BOX_MM * BOX_MM * HEIGHT_MM) <= 1.0,
        before,
    )

    _, native_cut = job(
        "cut",
        [
            {
                "op": "sketch",
                "label": "hole_sk",
                "plane": "XY",
                "entities": [
                    {
                        "type": "circle",
                        "name": "hole",
                        "center": [BOX_MM / 2, BOX_MM / 2],
                        "radius": HOLE_RADIUS_MM,
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "hole",
                "sketch": "hole_sk",
                "depth": HEIGHT_MM,
                "mode": "cut",
                "direction": "negative",
                "depth_type": "blind",
                "into_material": True,
            },
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
    )

    after = (native_cut.get("inspection") or {}).get("volume_mm3")
    removed = (
        before - after
        if isinstance(before, (int, float)) and isinstance(after, (int, float))
        else None
    )
    report["volume"] = {"before": before, "after": after, "removed": removed}
    check(
        "cylinder_removed",
        removed is not None
        and abs(removed - EXPECTED_REMOVED_MM3) <= VOLUME_TOLERANCE * EXPECTED_REMOVED_MM3,
        {"removed": removed, "expected": EXPECTED_REMOVED_MM3},
    )
    check(
        "native_saved_and_reloaded",
        native_cut.get("saved_file_reloaded_and_verified") is True,
        native_cut.get("saved_file_reloaded_and_verified"),
    )
    records = native_cut.get("operations") or []
    cut_record = next(
        (
            record
            for record in records
            if isinstance(record, dict)
            and record.get("op") == "extrude"
            and record.get("label") == "hole"
        ),
        None,
    )
    report["cut_record"] = cut_record
    direction = (cut_record or {}).get("cut_direction")
    check(
        "cut_direction_published",
        isinstance(direction, dict)
        and direction.get("requested_direction") == "negative"
        and direction.get("applied_direction") == "positive",
        direction,
    )
    if isinstance(direction, dict):
        interval = direction.get("material_interval_mm") or {}
        check(
            "material_interval_matches_block",
            abs(float(interval.get("min", -1)) - 0.0) <= 1e-3
            and abs(float(interval.get("max", -1)) - HEIGHT_MM) <= 1e-3,
            interval,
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
        default=ROOT / "build" / "bug240_cut_into_material" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
