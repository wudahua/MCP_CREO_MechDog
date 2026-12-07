"""BUG-242/#4 live acceptance: arc seating audit, re-seat and weldable seam.

The 2026-12-03 feedback submitted a six-arc foot-tip profile whose shared
vertices are exactly equal while each arc's own centre misses the circle
through its two endpoints by about 2 um. The old precheck reported only "open"
and suggested welding, which it then refused.

This driver proves, on a live Creo 10 session, the three input classes:

* the unmodified mismatch profile is refused before a job exists, naming each
  arc, both end radii, the requested-versus-built seam and the executable fixes
  (``three_points`` or ``arc_reseat='fit_endpoints'``), and never recommends a
  weld it cannot perform;
* the same six-arc profile with ``arc_reseat='fit_endpoints'`` builds a closed
  six-semicircle flower with the analytic volume, the requested endpoints kept,
  the centre/radius correction and direction published, and a saved/reloaded
  verification;
* a genuinely weldable 5e-5 mm seam on one circle is closed with
  ``snap_endpoints`` and the receipt reports the applied pairs;
* a profile that is really missing a segment stays "structurally open" and is
  refused instead of being called weldable.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/bug242_arc_reseat/`` and is never overwritten.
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

DEPTH_MM = 3.0
SIDE_MM = 20.0
ARC_RADIUS_MM = SIDE_MM / 2.0
RESEAT_DELTA_MM = 0.001
RESEAT_BOUND_MM = 0.01
# Six outward semicircles on a regular hexagon with side 20: hexagon area plus
# six half-discs of radius 10.
EXPECTED_AREA_MM2 = (3.0 * math.sqrt(3.0) / 2.0) * SIDE_MM**2 + 6.0 * (
    math.pi * ARC_RADIUS_MM**2 / 2.0
)
EXPECTED_VOLUME_MM3 = EXPECTED_AREA_MM2 * DEPTH_MM
VOLUME_TOLERANCE = 0.005


def hexagon_vertices():
    return [
        (
            SIDE_MM * math.cos(math.radians(60.0 * index)),
            SIDE_MM * math.sin(math.radians(60.0 * index)),
        )
        for index in range(6)
    ]


def mismatch_flower():
    """Six arcs sharing exact vertices; each declared circle misses both by 1 um."""
    vertices = hexagon_vertices()
    entities = []
    for index in range(6):
        start = vertices[index]
        end = vertices[(index + 1) % 6]
        midpoint = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
        chord = (end[0] - start[0], end[1] - start[1])
        length = math.hypot(*chord)
        offset = (chord[0] / length * RESEAT_DELTA_MM, chord[1] / length * RESEAT_DELTA_MM)
        entities.append(
            {
                "type": "arc",
                "name": f"s{index:03d}",
                "center": [midpoint[0] + offset[0], midpoint[1] + offset[1]],
                "radius": ARC_RADIUS_MM,
                "start": [start[0], start[1]],
                "end": [end[0], end[1]],
                "dir": 1,
            }
        )
    return entities


def profile_plan(entities, **sketch_overrides):
    sketch = {
        "op": "sketch",
        "label": "flower_sk",
        "plane": "XY",
        "entities": entities,
        "dimensioning": "coordinates",
        "geometry_tolerance_mm": 0.001,
    }
    sketch.update(sketch_overrides)
    return [
        sketch,
        {
            "op": "extrude",
            "label": "flower",
            "sketch": "flower_sk",
            "depth": DEPTH_MM,
            "mode": "add",
            "direction": "positive",
            "depth_type": "blind",
        },
    ]


def weldable_pair(gap=5e-5, radius=200.0):
    """Two arcs on one circle with a 5e-5 mm seam at angle 360."""
    return [
        {
            "type": "arc",
            "name": "w1",
            "center": [0.0, 0.0],
            "radius": radius,
            "start_angle": 0.0,
            "end_angle": 180.0,
        },
        {
            "type": "arc",
            "name": "w2",
            "center": [0.0, 0.0],
            "radius": radius,
            "start_angle": 180.0,
            "end_angle": 360.0 - math.degrees(gap / radius),
        },
    ]


def missing_segment_pair(gap=0.5, radius=200.0):
    return [
        {
            "type": "arc",
            "name": "m1",
            "center": [0.0, 0.0],
            "radius": radius,
            "start_angle": 0.0,
            "end_angle": 180.0,
        },
        {
            "type": "arc",
            "name": "m2",
            "center": [0.0, 0.0],
            "radius": radius,
            "start_angle": 180.0,
            "end_angle": 360.0 - math.degrees(gap / radius),
        },
    ]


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

    def refused(key: str, operations: list[dict]) -> str:
        try:
            general.submit(operations, model_name=f"b242_{key}_{suffix}", model_type="part")
        except ValueError as error:
            report["precheck"][key] = str(error)
            return str(error)
        raise AssertionError(f"{key} was admitted; a job should not have been created")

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

    # 1) The unmodified mismatch profile must be refused before a job exists.
    message = refused("reject", profile_plan(mismatch_flower()))
    check(
        "mismatch_precheck_names_arc_and_radii",
        "[arc_reseat] s000" in message
        and "10.001000" in message
        and "9.999000" in message
        and "0.002000 mm" in message,
        message[:2000],
    )
    check(
        "mismatch_precheck_offers_three_points_and_reseat",
        "three_points=[start, on_arc, end]" in message
        and "arc_reseat='fit_endpoints'" in message
        and "arc_inconsistent" in message,
        message[:2000],
    )
    check(
        "mismatch_precheck_does_not_offer_closure_tolerance",
        "set closure_tolerance_mm" not in message,
        message[:2000],
    )

    # 2) The same profile with the explicit endpoint-fixed re-seat builds the
    #    analytic six-semicircle flower; endpoints stay, centre/radius moves are
    #    published and the file is saved/reloaded.
    part, result, native = job(
        "reseat",
        profile_plan(
            mismatch_flower(),
            arc_reseat="fit_endpoints",
            max_arc_reseat_mm=RESEAT_BOUND_MM,
        ),
        model_name=f"b242_reseat_{suffix}",
        model_type="part",
    )
    volume = (native.get("inspection") or {}).get("volume_mm3")
    check(
        "reseat_volume_matches_analytic_flower",
        isinstance(volume, (int, float))
        and abs(volume - EXPECTED_VOLUME_MM3) <= VOLUME_TOLERANCE * EXPECTED_VOLUME_MM3,
        {"volume_mm3": volume, "expected_mm3": EXPECTED_VOLUME_MM3},
    )
    check(
        "reseat_saved_and_reloaded",
        native.get("saved_file_reloaded_and_verified") is True,
        native.get("saved_file_reloaded_and_verified"),
    )
    sketch_record = next(
        (
            record
            for record in (result.get("operations") or [])
            if isinstance(record, dict) and record.get("op") == "sketch"
        ),
        None,
    )
    report["sketch_record"] = sketch_record
    receipt = (sketch_record or {}).get("arc_reseat_receipt") or {}
    audit = (sketch_record or {}).get("arc_input_audit") or {}
    check(
        "reseat_receipt_applied_six_arcs",
        receipt.get("applied") is True and receipt.get("applicable_count") == 6,
        {key: receipt.get(key) for key in ("applied", "applicable_count", "refused_count")},
    )
    check(
        "reseat_center_and_radius_change_published",
        isinstance(receipt.get("max_center_shift_mm"), (int, float))
        and 0.0 < receipt["max_center_shift_mm"] <= RESEAT_BOUND_MM
        and isinstance(receipt.get("max_radius_change_mm"), (int, float))
        and receipt["max_radius_change_mm"] <= RESEAT_BOUND_MM,
        {
            "max_center_shift_mm": receipt.get("max_center_shift_mm"),
            "max_radius_change_mm": receipt.get("max_radius_change_mm"),
        },
    )
    directions = {
        round(entry["center_shift_direction_deg"], 1)
        for entry in receipt.get("arcs") or []
        if isinstance(entry, dict)
    }
    check(
        "reseat_direction_and_endpoint_keep_published",
        bool(directions)
        and all(entry.get("endpoint_move_mm") == 0.0 for entry in receipt.get("arcs") or []),
        {"directions_deg": sorted(directions)},
    )
    check(
        "audit_reports_requested_mismatch_and_built_seam",
        isinstance(audit.get("max_radius_mismatch_mm"), (int, float))
        and abs(audit["max_radius_mismatch_mm"] - 2.0 * RESEAT_DELTA_MM) < 1e-6
        and len(audit.get("joins") or []) >= 6,
        {
            "max_radius_mismatch_mm": audit.get("max_radius_mismatch_mm"),
            "joins": len(audit.get("joins") or []),
        },
    )
    check(
        "reseat_has_no_endpoint_normalization_move",
        "arc_endpoint_normalization" not in (sketch_record or {}),
        (sketch_record or {}).get("arc_endpoint_normalization"),
    )
    stages = ((sketch_record or {}).get("geometry_deviation") or {}).get("stages") or {}
    reseat_stage = stages.get("arc_reseat") or {}
    check(
        "reseat_stage_is_separate_from_solver_stages",
        isinstance(reseat_stage.get("max_deviation_mm"), (int, float))
        and 0.0 < reseat_stage["max_deviation_mm"] <= RESEAT_BOUND_MM,
        {
            "arc_reseat": reseat_stage.get("max_deviation_mm"),
            "section_regenerate": (stages.get("section_regenerate") or {}).get("max_deviation_mm"),
            "complete_feature": (stages.get("complete_feature") or {}).get("max_deviation_mm"),
        },
    )
    deviation = (sketch_record or {}).get("geometry_deviation") or {}
    check(
        "reseat_solve_stays_inside_explicit_tolerance",
        isinstance(deviation.get("max_deviation_mm"), (int, float))
        and deviation["max_deviation_mm"] <= 0.001,
        {
            "max_deviation_mm": deviation.get("max_deviation_mm"),
            "tolerance_source": deviation.get("tolerance_source"),
        },
    )

    # 3) A genuinely weldable seam on one circle is closed with snap_endpoints;
    #    the disc volume is unchanged to well below the volume tolerance.
    disc_volume = math.pi * 200.0**2 * DEPTH_MM
    _, weld_result, weld_native = job(
        "weldable",
        [
            {
                "op": "sketch",
                "label": "disc_sk",
                "plane": "XY",
                "entities": weldable_pair(),
                "snap_endpoints": True,
                "max_endpoint_move_mm": 1e-4,
                "dimensioning": "coordinates",
                "geometry_tolerance_mm": 0.001,
            },
            {
                "op": "extrude",
                "label": "disc",
                "sketch": "disc_sk",
                "depth": DEPTH_MM,
                "mode": "add",
                "direction": "positive",
                "depth_type": "blind",
            },
        ],
        model_name=f"b242_weld_{suffix}",
        model_type="part",
    )
    weld_volume = (weld_native.get("inspection") or {}).get("volume_mm3")
    check(
        "weldable_seam_builds_the_disc",
        isinstance(weld_volume, (int, float))
        and abs(weld_volume - disc_volume) <= VOLUME_TOLERANCE * disc_volume,
        {"volume_mm3": weld_volume, "expected_mm3": disc_volume},
    )
    weld_record = next(
        (
            record
            for record in (weld_result.get("operations") or [])
            if isinstance(record, dict) and record.get("op") == "sketch"
        ),
        None,
    )
    snap = ((weld_record or {}).get("endpoint_weld") or {}).get("snap") or {}
    check(
        "weldable_seam_receipt_reports_the_snap",
        snap.get("applied") is True and snap.get("residual_max_mm", 1.0) <= 1e-9,
        {
            "applied": snap.get("applied"),
            "residual_max_mm": snap.get("residual_max_mm"),
            "max_shift_mm": snap.get("max_shift_mm"),
        },
    )
    check(
        "weldable_saved_and_reloaded",
        weld_native.get("saved_file_reloaded_and_verified") is True,
        weld_native.get("saved_file_reloaded_and_verified"),
    )

    # 4) A real missing segment is not reported as a weldable seam.
    missing_message = refused("missing", profile_plan(missing_segment_pair()))
    check(
        "missing_segment_stays_structurally_open",
        "structurally open" in missing_message and "[arc_reseat]" not in missing_message,
        missing_message[:2000],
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
        default=ROOT / "build" / "bug242_arc_reseat" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
