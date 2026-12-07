"""BUG-242/#3 live acceptance: interpolating spline with bounded autodim.

Creo's standard point references expose no internal interpolation-point index,
so coordinate dimensioning cannot hold an interpolating spline point by point.
This driver proves the published alternative on a live Creo 10 session:

* ``dimensioning="coordinates"`` is refused before a job exists with the
  executable guidance (autodim + explicit ``geometry_tolerance_mm``), and the
  message keeps the b_spline control-point warning;
* the same non-collinear spline profile builds with
  ``dimensioning="autodim", geometry_tolerance_mm=0.001``: every interpolation
  point is measured at both verify stages, the solve stays inside the explicit
  bound, the feature is saved and reloaded;
* the in-place geometry update accepts the same spline contract and keeps the
  downstream extrusion valid.

Mid-curve sampling is not published by this release; the work item records
that coordinate-mode support stays closed until it is measurable.  Run only
under the AGENTS.md standing authorization for this machine.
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

DEPTH_MM = 3.0
TOLERANCE_MM = 0.001
SPLINE_NAME = "wave"
LINE_NAME = "base"


def wave_entities(middle_y: float = 25.0):
    points = [[0.0, 0.0], [25.0, 20.0], [50.0, middle_y], [75.0, 20.0], [100.0, 0.0]]
    return [
        {"type": "spline", "name": SPLINE_NAME, "points": points},
        {
            "type": "line",
            "name": LINE_NAME,
            "start": [points[-1][0], points[-1][1]],
            "end": [points[0][0], points[0][1]],
        },
    ]


def wave_plan(middle_y: float = 25.0, **sketch_overrides):
    sketch = {
        "op": "sketch",
        "label": "wave_sk",
        "plane": "XY",
        "entities": wave_entities(middle_y),
        "dimensioning": "autodim",
        "geometry_tolerance_mm": TOLERANCE_MM,
    }
    sketch.update(sketch_overrides)
    return [
        sketch,
        {
            "op": "extrude",
            "label": "wave",
            "sketch": "wave_sk",
            "depth": DEPTH_MM,
            "mode": "add",
            "direction": "positive",
            "depth_type": "blind",
        },
    ]


def spline_samples(record: dict) -> list[dict]:
    stages = ((record or {}).get("geometry_deviation") or {}).get("stages") or {}
    samples = []
    for stage in ("section_regenerate", "complete_feature"):
        for sample in (stages.get(stage) or {}).get("sample") or []:
            if isinstance(sample, dict) and sample.get("entity") == SPLINE_NAME:
                samples.append({"stage": stage, **sample})
    return samples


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
        "precheck": {},
        "checks": [],
    }
    failures: list[str] = []

    def check(name: str, ok: bool, detail: object) -> None:
        report["checks"].append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)

    # 1) Coordinate mode must refuse the interpolating spline before a job.
    try:
        general.submit(
            wave_plan(dimensioning="coordinates"),
            model_name=f"b242_spline_reject_{suffix}",
            model_type="part",
        )
    except ValueError as error:
        message = str(error)
        report["precheck"]["coordinates"] = message
    else:
        raise AssertionError("coordinates accepted an interpolating spline")
    check(
        "coordinates_rejection_names_the_entity_and_fix",
        f"{SPLINE_NAME} (spline)" in message
        and "dimensioning='autodim'" in message
        and "geometry_tolerance_mm such as 0.001" in message
        and "b_spline control points" in message
        and "over-tolerance solve is refused" in message,
        message,
    )

    def job(key: str, operations: list[dict], **arguments) -> tuple[dict, dict, dict]:
        created = general.submit(operations, **arguments)
        record = wait_job(created["job_id"])
        result = record.get("result") or {}
        native = json.loads(
            (ROOT / "jobs" / created["job_id"] / "native_result.json").read_text("utf-8")
        )
        report_dir.joinpath("jobs").mkdir(parents=True, exist_ok=True)
        (report_dir / "jobs" / f"{key}_result.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "model_id": created["model_id"],
            "status": record["status"],
            "revision": record.get("revision"),
            "message": record.get("message"),
        }
        if record["status"] == "succeeded":
            return created, result, native
        report["failures"] = failures + [f"{key}_failed"]
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(report["failures"], ensure_ascii=False))
        raise SystemExit(1)

    def sketch_record(result: dict) -> dict | None:
        return next(
            (
                record
                for record in (result.get("operations") or [])
                if isinstance(record, dict)
                and record.get("op") in ("sketch", "update_sketch_geometry")
            ),
            None,
        )

    # 2) Build the same points with autodim and an explicit fidelity bound.
    part, result, native = job(
        "create",
        wave_plan(),
        model_name=f"b242_spline_{suffix}",
        model_type="part",
    )
    record = sketch_record(result) or {}
    report["create_record"] = record
    samples = spline_samples(record)
    section_samples = [sample for sample in samples if sample.get("stage") == "section_regenerate"]
    check(
        "create_measures_the_spline_at_both_stages",
        bool(section_samples)
        and all(sample.get("measurement") == "control_points" for sample in section_samples)
        and any(sample.get("stage") == "complete_feature" for sample in samples),
        {
            "section_regenerate": [
                {
                    "measurement": sample.get("measurement"),
                    "deviation_mm": sample.get("deviation_mm"),
                    "point": sample.get("point"),
                }
                for sample in section_samples
            ],
            "complete_feature_count": len(
                [sample for sample in samples if sample.get("stage") == "complete_feature"]
            ),
        },
    )
    check(
        "create_solve_stays_inside_the_explicit_bound",
        isinstance((record.get("geometry_deviation") or {}).get("max_deviation_mm"), (int, float))
        and record["geometry_deviation"]["max_deviation_mm"] <= TOLERANCE_MM
        and record["geometry_deviation"].get("tolerance_source") == "request",
        {
            "max_deviation_mm": (record.get("geometry_deviation") or {}).get("max_deviation_mm"),
            "tolerance_source": (record.get("geometry_deviation") or {}).get("tolerance_source"),
        },
    )
    check(
        "create_has_no_unmeasured_spline_stage",
        all(
            sample.get("reason") is None
            for sample in samples
            if sample.get("stage") == "section_regenerate"
        ),
        [sample for sample in samples if sample.get("reason")],
    )
    create_volume = (native.get("inspection") or {}).get("volume_mm3")
    check(
        "create_saved_and_reloaded",
        native.get("saved_file_reloaded_and_verified") is True
        and isinstance(create_volume, (int, float))
        and create_volume > 0,
        {
            "saved_file_reloaded_and_verified": native.get("saved_file_reloaded_and_verified"),
            "volume_mm3": create_volume,
        },
    )

    # 3) An identical in-place replacement is verified without re-solving and
    #    keeps the downstream extrusion valid; a change to the spline points is
    #    not supported and must roll back with the regeneration error, leaving
    #    the model usable at the previous revision.
    identical = {
        "op": "update_sketch_geometry",
        "sketch": "wave_sk",
        "entities": wave_entities(25.0),
        "dimensioning": "autodim",
        "geometry_tolerance_mm": TOLERANCE_MM,
    }
    _, update_result, update_native = job(
        "identical_update",
        [identical],
        model_id=part["model_id"],
        expected_revision=report["jobs"]["create"]["revision"],
    )
    update_record = sketch_record(update_result) or {}
    report["identical_update_record"] = update_record
    check(
        "identical_update_is_verified_without_resolve",
        update_record.get("unchanged") is True
        and update_record.get("native_geometry_verified") is True
        and update_record.get("preserved_feature_id") == record.get("feature_id"),
        {
            "unchanged": update_record.get("unchanged"),
            "native_geometry_verified": update_record.get("native_geometry_verified"),
            "preserved_feature_id": update_record.get("preserved_feature_id"),
            "original_feature_id": record.get("feature_id"),
        },
    )
    check(
        "identical_update_reloads_the_extrusion",
        update_native.get("saved_file_reloaded_and_verified") is True,
        {
            "saved_file_reloaded_and_verified": update_native.get(
                "saved_file_reloaded_and_verified"
            ),
            "volume_mm3": (update_native.get("inspection") or {}).get("volume_mm3"),
        },
    )

    changed = {
        "op": "update_sketch_geometry",
        "sketch": "wave_sk",
        "entities": wave_entities(27.0),
        "dimensioning": "autodim",
        "geometry_tolerance_mm": TOLERANCE_MM,
    }
    try:
        created = general.submit(
            [changed],
            model_id=part["model_id"],
            expected_revision=report["jobs"]["identical_update"]["revision"],
        )
    except ValueError as error:
        raise AssertionError(f"changed spline update was refused before submission: {error}")
    changed_record = wait_job(created["job_id"])
    changed_result = changed_record.get("result") or {}
    report_dir.joinpath("jobs").mkdir(parents=True, exist_ok=True)
    (report_dir / "jobs" / "changed_update_result.json").write_text(
        json.dumps(changed_record, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    report["jobs"]["changed_update"] = {
        "job_id": created["job_id"],
        "model_id": created["model_id"],
        "status": changed_record["status"],
        "revision": changed_record.get("revision"),
        "message": changed_record.get("message"),
    }
    message = str(changed_record.get("message") or "")
    check(
        "changed_spline_update_fails_with_regeneration_evidence",
        changed_record["status"] == "failed"
        and "Regeneration produced a failed" in message
        and "unregenerated" in message,
        {"status": changed_record["status"], "message": message},
    )
    check(
        "changed_spline_update_rolls_back",
        changed_result.get("rollback_succeeded") is True,
        {"rollback_succeeded": changed_result.get("rollback_succeeded")},
    )
    # The rollback must leave the previous revision usable: the identical
    # replacement submitted at the pre-change revision succeeds again.
    _, recovery_result, recovery_native = job(
        "recovery_update",
        [identical],
        model_id=part["model_id"],
        expected_revision=report["jobs"]["identical_update"]["revision"],
    )
    recovery_record = sketch_record(recovery_result) or {}
    check(
        "rollback_leaves_the_previous_revision_usable",
        recovery_record.get("unchanged") is True
        and recovery_native.get("saved_file_reloaded_and_verified") is True,
        {
            "unchanged": recovery_record.get("unchanged"),
            "saved_file_reloaded_and_verified": recovery_native.get(
                "saved_file_reloaded_and_verified"
            ),
            "revision": report["jobs"]["recovery_update"]["revision"],
        },
    )

    report["mid_curve_sampling"] = (
        "not published: coordinate mode stays closed; per-point deviations at both verify "
        "stages are the measured evidence"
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
        default=ROOT / "build" / "bug242_spline_autodim" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
