"""DEV-078 probe: live custom-profile flange (sheetmetal_flange_profile).

The 2026-12-04 feedback (5.2) asked for a protected high-level "custom-profile
wall" route. This driver tests the now-ungated line-section operation on a real
sheetmetal wall with an L-shaped section (90 deg leg plus a lip), then flattens
the result to confirm the sheetmetal identity.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/dev078_flange_profile/`` and is never overwritten.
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
LEG_MM = 10.0
LIP_MM = 10.0
TOLERANCE_MM = 0.5


def near(point: list[float], expected: list[float], tolerance: float = 1e-6) -> bool:
    return all(abs(point[index] - expected[index]) <= tolerance for index in range(3))


def find_edge(edges: list[dict], start: list[float], end: list[float]) -> dict | None:
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        head, tail = edge.get("start"), edge.get("end")
        if not (isinstance(head, list) and isinstance(tail, list)):
            continue
        if (near(head, start) and near(tail, end)) or (near(head, end) and near(tail, start)):
            return edge
    return None


def find_face_at_z(surfaces: list[dict], z: float) -> dict | None:
    """Largest planar face whose whole box lies at z (plane normals are not outward)."""
    best = None
    for surface in surfaces:
        if not isinstance(surface, dict):
            continue
        box = surface.get("bbox")
        if not isinstance(box, list) or len(box) != 2:
            continue
        low, high = box[0], box[1]
        if abs(min(low[2], high[2]) - z) > 1e-6 or abs(max(low[2], high[2]) - z) > 1e-6:
            continue
        area = abs(high[0] - low[0]) * abs(high[1] - low[1])
        if best is None or area > best[0]:
            best = (area, surface)
    return best[1] if best else None


def profile_entities() -> list[dict]:
    return [
        {"type": "line", "name": "leg", "start": [0.0, 0.0], "end": [LEG_MM, 0.0]},
        {"type": "line", "name": "lip", "start": [LEG_MM, 0.0], "end": [LEG_MM, LIP_MM]},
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
        model_name=f"d078_profile_{suffix}",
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
    edge = find_edge(
        inspection.get("edges") or [],
        [LENGTH_MM, 0.0, THICKNESS_MM],
        [LENGTH_MM, WIDTH_MM, THICKNESS_MM],
    )
    bottom = find_face_at_z(inspection.get("surfaces") or [], 0.0)
    check("free_edge_found", edge is not None, edge)
    check("bottom_face_found", bottom is not None, bottom)
    if edge is None or bottom is None:
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1

    # The operation is now ungated for line sections; this submits through the
    # normal availability check.
    _, native_flange, result = job(
        "flange",
        [
            {
                "op": "sheetmetal_flange_profile",
                "label": "profile_flange",
                "edge": {"kind": "edge", "id": edge["id"]},
                "profile": {"entities": profile_entities()},
                "radius": 1.0,
                "flip": False,
            }
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )

    report["flange_status"] = result["status"]
    report["flange_message"] = result["message"]
    check("profile_flange_accepted", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        report["failures"] = failures
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(failures, ensure_ascii=False))
        return 1

    after = native_flange.get("inspection") or {}
    envelope = after.get("bounding_box_mm")
    volume = after.get("volume_mm3")
    report["after_flange"] = {"volume_mm3": volume, "envelope": envelope}
    check(
        "flange_saved_and_reloaded",
        native_flange.get("saved_file_reloaded_and_verified") is True,
        native_flange.get("saved_file_reloaded_and_verified"),
    )
    expected_x = LENGTH_MM + LEG_MM
    expected_z = THICKNESS_MM + LIP_MM
    check(
        "flange_shape_extended",
        isinstance(envelope, dict)
        and abs(envelope["max"][0] - expected_x) <= TOLERANCE_MM
        and abs(envelope["max"][2] - expected_z) <= TOLERANCE_MM,
        {"envelope": envelope, "expected_x": expected_x, "expected_z": expected_z},
    )
    check(
        "flange_volume_increased",
        isinstance(volume, (int, float)) and volume > LENGTH_MM * WIDTH_MM * THICKNESS_MM + 500.0,
        volume,
    )
    check(
        "flange_is_sheetmetal",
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

    _, native_flat, result = job(
        "flat",
        [
            {
                "op": "sheetmetal_flat_pattern",
                "label": "flat_pattern",
                "fixed_surface": {"kind": "surface", "id": bottom["id"]},
            }
        ],
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    report["flat_status"] = result["status"]
    report["flat_message"] = result["message"]
    check("profile_flange_flattens", result["status"] == "succeeded", result.get("message"))
    if result["status"] == "succeeded":
        flat = native_flat.get("inspection") or {}
        flat_envelope = flat.get("bounding_box_mm")
        report["after_flat"] = {
            "volume_mm3": flat.get("volume_mm3"),
            "envelope": flat_envelope,
        }
        check(
            "flat_saved_and_reloaded",
            native_flat.get("saved_file_reloaded_and_verified") is True,
            native_flat.get("saved_file_reloaded_and_verified"),
        )
        check(
            "flat_envelope_unfolded",
            isinstance(flat_envelope, dict)
            and abs(flat_envelope["max"][2] - flat_envelope["min"][2] - THICKNESS_MM) <= 1e-3,
            flat_envelope,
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
        default=ROOT / "build" / "dev078_flange_profile" / run_id,
    )
    args = parser.parse_args()
    return run(args.report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
