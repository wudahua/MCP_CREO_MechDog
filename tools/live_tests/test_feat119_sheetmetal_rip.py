"""FEAT-119 live acceptance: the regular rip and a following bend.

Gap 5.1 says Creo's sketched bend folds every connected side of its line, so a
local fold needs the sheet torn along a saved section first. This driver proves
the new ``sheetmetal_rip`` operation builds on a live sheetmetal body and then
records how a bend behaves on the same line:

* 120 x 80 x 2 native planar wall (Z 0..2);
* rip-line sketch across the wall (X = 60, Y 0..80) on the top face;
* ``sheetmetal_rip`` in its own job (a same-job section regenerates
  unregenerated in Creo 10, the bend hit the same boundary);
* a second bend-line sketch and a 90 deg R1 ``sheetmetal_bend``.

Assertions: the rip is accepted, removes no material, keeps the saved file
reloadable and echoes the documented ProSmtRegularRip enums. The bend outcome
and envelope are recorded rather than asserted, because the rip/bend interaction
is exactly the open question this probe answers.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under ``build/feat119_sheetmetal_rip/``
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

LENGTH_MM = 120.0
WIDTH_MM = 80.0
THICKNESS_MM = 2.0
RIP_X = 60.0
VOLUME_TOLERANCE = 0.001


def top_surface(surfaces: list[dict]) -> dict | None:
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

    def dump_report() -> None:
        report["failures"] = failures
        report["passed"] = not failures
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def job(key: str, operations: list[dict], readonly: bool = False, **arguments):
        created = general.submit(operations, readonly=readonly, **arguments)
        record = wait_job(created["job_id"])
        native = json.loads(
            (ROOT / "jobs" / created["job_id"] / "native_result.json").read_text("utf-8")
        )
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "model_id": created.get("model_id"),
            "status": record["status"],
            "message": record.get("message"),
            "native_status": native.get("status"),
            "error": native.get("error"),
        }
        if native.get("error"):
            report["jobs"][key]["error_message"] = native["error"].get("message")
        return created, native, record

    part, native_wall, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "rip_wall",
                "plane": "XY",
                "length": LENGTH_MM,
                "width": WIDTH_MM,
                "thickness": THICKNESS_MM,
                "direction": "positive",
            }
        ],
        model_name=f"f119_rip_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    check("wall_built", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1
    model_id = part["model_id"]
    surfaces = (native_wall.get("inspection") or {}).get("surfaces") or []
    top = top_surface(surfaces)
    check("top_face_found", top is not None, None)
    if top is None:
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1
    volume_before = (native_wall.get("inspection") or {}).get("volume_mm3")
    report["before_rip"] = {"volume_mm3": volume_before}

    def revision() -> int:
        return int(general.model_info(model_id).get("revision") or 0)

    def line_sketch(label: str) -> None:
        _, _, result = job(
            f"sketch_{label}",
            [
                {
                    "op": "sketch",
                    "label": label,
                    "plane": {
                        "reference": {"kind": "surface", "id": top["id"]},
                        "origin": [0.0, 0.0, THICKNESS_MM],
                        "u_axis": [1.0, 0.0, 0.0],
                        "v_axis": [0.0, 1.0, 0.0],
                    },
                    "entities": [
                        {
                            "type": "line",
                            "name": "section",
                            "start": [RIP_X, 0.0],
                            "end": [RIP_X, WIDTH_MM],
                        }
                    ],
                }
            ],
            model_id=model_id,
            expected_revision=revision(),
            model_type="sheetmetal",
        )
        check(f"{label}_sketched", result["status"] == "succeeded", result.get("message"))

    line_sketch("rip_line")
    if failures:
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    _, native_rip, result = job(
        "rip",
        [
            {
                "op": "sheetmetal_rip",
                "label": "rip_tear",
                "sketch": "rip_line",
            }
        ],
        model_id=model_id,
        expected_revision=revision(),
        model_type="sheetmetal",
    )
    report["rip_status"] = result["status"]
    report["rip_message"] = result.get("message")
    check("rip_accepted", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    after = native_rip.get("inspection") or {}
    volume_after = after.get("volume_mm3")
    report["after_rip"] = {
        "volume_mm3": volume_after,
        "envelope": after.get("bounding_box_mm"),
    }
    check(
        "rip_removes_no_material",
        isinstance(volume_before, (int, float))
        and isinstance(volume_after, (int, float))
        and abs(volume_after - volume_before) <= VOLUME_TOLERANCE * volume_before,
        {"before": volume_before, "after": volume_after},
    )
    check(
        "rip_saved_and_reloaded",
        native_rip.get("saved_file_reloaded_and_verified") is True,
        native_rip.get("saved_file_reloaded_and_verified"),
    )
    rip_record = next(
        (
            record
            for record in (native_rip.get("operations") or [])
            if record.get("op") == "sheetmetal_rip"
        ),
        {},
    )
    receipt = rip_record.get("rip") or {}
    report["rip_receipt"] = receipt
    check(
        "rip_receipt_echoes_enums",
        receipt.get("rip_type") == "regular"
        and receipt.get("normal_dir") == "green"
        and receipt.get("projection") == "one"
        and receipt.get("material_side") == "one"
        and receipt.get("material_removed") is False,
        receipt,
    )

    line_sketch("bend_line")
    if failures:
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    _, native_bend, result = job(
        "bend",
        [
            {
                "op": "sheetmetal_bend",
                "label": "rip_bend",
                "sketch": "bend_line",
                "surface": {"kind": "surface", "id": top["id"]},
                "angle_deg": 90.0,
                "radius": 1.0,
            }
        ],
        model_id=model_id,
        expected_revision=revision(),
        model_type="sheetmetal",
    )
    report["bend_status"] = result["status"]
    report["bend_message"] = result.get("message")
    if result["status"] == "succeeded":
        bend_inspection = native_bend.get("inspection") or {}
        report["after_bend"] = {
            "volume_mm3": bend_inspection.get("volume_mm3"),
            "envelope": bend_inspection.get("bounding_box_mm"),
        }
        bend_record = next(
            (
                record
                for record in (native_bend.get("operations") or [])
                if record.get("op") == "sheetmetal_bend"
            ),
            {},
        )
        bend_receipt = bend_record.get("bend") or {}
        report["bend_receipt"] = {
            key: bend_receipt.get(key)
            for key in ("angle_deg", "radius_mm", "envelope", "side_semantics")
            if key in bend_receipt
        }
        check(
            "bend_saved_and_reloaded",
            native_bend.get("saved_file_reloaded_and_verified") is True,
            native_bend.get("saved_file_reloaded_and_verified"),
        )

    dump_report()
    print(json.dumps({"passed": not failures, "failures": failures}, ensure_ascii=False))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=ROOT / "build" / "feat119_sheetmetal_rip" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
