"""BUG-241 / gap 5.3 live acceptance: three-point arcs and co-circular snapping.

The 2026-12-04 feedback (5.3) submitted arcs in a round-tripped endpoint form and
got a 0.396665 mm solver offset (another run 1.818620 mm) with no receipt saying
which endpoint actually moved. This driver proves the two Python-side remedies
on a live Creo 10 session:

* a closed D-profile built from one line plus one ``three_points`` arc has the
  analytic half-disc volume, i.e. the exact circumcircle reached the kernel
  without the caller hand-computing angles;
* two arcs that describe the same circle but arrive with centres/radii a few
  ten-thousandths apart keep their requested endpoints, and with
  ``snap_endpoints=true`` the result publishes ``arc_cocircular`` (one applied
  cluster) plus ``arc_endpoint_normalization`` with the real move magnitude.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/bug241_three_point_arc/`` and is never overwritten.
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

RADIUS_MM = 10.0
DEPTH_MM = 5.0
EXPECTED_VOLUME_MM3 = math.pi * RADIUS_MM**2 / 2.0 * DEPTH_MM
VOLUME_TOLERANCE = 0.005
COCIRCULAR_BOUND_MM = 0.01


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
        if record["status"] != "succeeded":
            report["failures"] = failures + [f"{key}_failed"]
            report_dir.mkdir(parents=True, exist_ok=True)
            (report_dir / "report.json").write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            print(json.dumps(report["failures"], ensure_ascii=False))
            raise SystemExit(1)
        return created, result, native

    # 1) Three-point arc: circle through (20,0) - (10,10) - (0,0), i.e. the
    #    top half of a radius-10 disc. Only the three points are given; the
    #    schema derives centre, radius, angles and direction.
    part, result, native = job(
        "three_point",
        [
            {
                "op": "sketch",
                "label": "d_profile_sk",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "base", "start": [0.0, 0.0], "end": [20.0, 0.0]},
                    {
                        "type": "arc",
                        "name": "cap",
                        "three_points": [[20.0, 0.0], [10.0, 10.0], [0.0, 0.0]],
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "d_profile",
                "sketch": "d_profile_sk",
                "depth": DEPTH_MM,
                "mode": "add",
                "direction": "positive",
                "depth_type": "blind",
            },
        ],
        model_name=f"b241_arc_{suffix}",
        model_type="part",
    )
    volume = (native.get("inspection") or {}).get("volume_mm3")
    check(
        "three_point_arc_volume_matches_half_disc",
        isinstance(volume, (int, float))
        and abs(volume - EXPECTED_VOLUME_MM3) <= VOLUME_TOLERANCE * EXPECTED_VOLUME_MM3,
        {"volume_mm3": volume, "expected_mm3": EXPECTED_VOLUME_MM3},
    )
    check(
        "three_point_saved_and_reloaded",
        native.get("saved_file_reloaded_and_verified") is True,
        native.get("saved_file_reloaded_and_verified"),
    )
    check(
        "three_point_has_no_endpoint_move",
        all(
            not isinstance(record, dict) or "arc_endpoint_normalization" not in record
            for record in (result.get("operations") or [])
        ),
        result.get("operations"),
    )

    # 2) Co-circular arcs. The same radius-10 circle reaches the request with
    #    the second arc's centre and radius a few ten-thousandths off and its
    #    shared endpoint therefore off the declared circle. Without snapping the
    #    requested profile would be submitted as written; with snapping the
    #    Python layer unifies the cluster first and publishes the real move.
    model_revision = int(general.model_info(part["model_id"]).get("revision") or 0)
    _, snap_result, snap_native = job(
        "cocircular",
        [
            {
                "op": "sketch",
                "label": "cocircular_sk",
                "plane": "XY",
                "snap_endpoints": True,
                "max_endpoint_move_mm": COCIRCULAR_BOUND_MM,
                "entities": [
                    {
                        "type": "arc",
                        "name": "arc_a",
                        "center": [10.0, 0.0],
                        "radius": 10.0,
                        "start": [0.0, 0.0],
                        "end": [10.0, 10.0],
                        "dir": -1,
                    },
                    {
                        "type": "arc",
                        "name": "arc_b",
                        "center": [10.0004, 0.0002],
                        "radius": 10.0003,
                        "start": [10.0, 10.0],
                        "end": [20.0, 0.0],
                        "dir": -1,
                    },
                ],
            }
        ],
        model_id=part["model_id"],
        expected_revision=model_revision,
    )
    check(
        "cocircular_saved_and_reloaded",
        snap_native.get("saved_file_reloaded_and_verified") is True,
        snap_native.get("saved_file_reloaded_and_verified"),
    )
    sketch_record = next(
        (
            record
            for record in (snap_result.get("operations") or [])
            if isinstance(record, dict) and record.get("op") == "sketch"
        ),
        None,
    )
    report["sketch_record"] = sketch_record
    cocircular = (sketch_record or {}).get("arc_cocircular") or {}
    normalization = (sketch_record or {}).get("arc_endpoint_normalization") or {}
    check(
        "cocircular_cluster_applied",
        cocircular.get("applied") is True and cocircular.get("applied_cluster_count") == 1,
        cocircular,
    )
    max_move = cocircular.get("max_move_mm")
    check(
        "cocircular_move_inside_bound",
        isinstance(max_move, (int, float)) and 0.0 < max_move <= COCIRCULAR_BOUND_MM,
        {"max_move_mm": max_move, "bound_mm": COCIRCULAR_BOUND_MM},
    )
    normalization_move = normalization.get("max_move_mm")
    check(
        "endpoint_normalization_move_reported",
        isinstance(normalization_move, (int, float)) and normalization_move > 0.0,
        {"max_move_mm": normalization_move, "endpoint_count": normalization.get("endpoint_count")},
    )

    # 3) Mirror expansion. The same three-point D profile (base at v=5, cap
    #    solved through (20,5) - (10,15) - (0,5)) is mirrored across XZ, i.e.
    #    v -> -v. The mirrored body is disjoint, so the analytic volume doubles;
    #    a pre-validation reflection that could not read the arc would fail.
    d_entities = [
        {"type": "line", "name": "base", "start": [0.0, 5.0], "end": [20.0, 5.0]},
        {"type": "arc", "name": "cap", "three_points": [[20.0, 5.0], [10.0, 15.0], [0.0, 5.0]]},
    ]
    _, _, mirror_native = job(
        "mirror",
        [
            {"op": "sketch", "label": "d_sk", "plane": "XY", "entities": d_entities},
            {
                "op": "extrude",
                "label": "d_solid",
                "sketch": "d_sk",
                "depth": DEPTH_MM,
                "mode": "add",
                "direction": "positive",
                "mirror_plane": "XZ",
            },
        ],
        model_name=f"b241_mirror_{suffix}",
        model_type="part",
    )
    mirrored_expected = 2.0 * EXPECTED_VOLUME_MM3
    mirror_volume = (mirror_native.get("inspection") or {}).get("volume_mm3")
    check(
        "mirror_three_point_arc_volume",
        isinstance(mirror_volume, (int, float))
        and abs(mirror_volume - mirrored_expected) <= VOLUME_TOLERANCE * mirrored_expected,
        {"volume_mm3": mirror_volume, "expected_mm3": mirrored_expected},
    )
    check(
        "mirror_saved_and_reloaded",
        mirror_native.get("saved_file_reloaded_and_verified") is True,
        mirror_native.get("saved_file_reloaded_and_verified"),
    )

    # 4) Region expansion. A 40 x 40 x 10 block is cut by the D loop selected
    #    with region.closed_chain; the derived sketch must carry the solved arc.
    block_volume = 40.0 * 40.0 * 10.0
    removed_expected = 2.0 * EXPECTED_VOLUME_MM3
    _, _, region_native = job(
        "region",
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
                        "max": [40.0, 40.0],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "block",
                "sketch": "block_sk",
                "depth": 10.0,
                "mode": "add",
                "direction": "positive",
                "depth_type": "blind",
            },
            {"op": "sketch", "label": "d_sk", "plane": "XY", "entities": d_entities},
            {
                "op": "extrude",
                "label": "d_cut",
                "sketch": "d_sk",
                "depth": 10.0,
                "mode": "cut",
                "direction": "positive",
                "depth_type": "blind",
                "region": {"closed_chain": [{"entity": "base"}, {"entity": "cap"}]},
            },
        ],
        model_name=f"b241_region_{suffix}",
        model_type="part",
    )
    region_volume = (region_native.get("inspection") or {}).get("volume_mm3")
    region_expected = block_volume - removed_expected
    check(
        "region_three_point_arc_volume",
        isinstance(region_volume, (int, float))
        and abs(region_volume - region_expected) <= VOLUME_TOLERANCE * region_expected,
        {"volume_mm3": region_volume, "expected_mm3": region_expected},
    )
    check(
        "region_saved_and_reloaded",
        region_native.get("saved_file_reloaded_and_verified") is True,
        region_native.get("saved_file_reloaded_and_verified"),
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
        default=ROOT / "build" / "bug241_three_point_arc" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
