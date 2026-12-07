"""FEAT-119 live probe: split area, then a bend on its boundary.

The regular rip (``tools/live_tests/test_feat119_sheetmetal_rip.py``) must reach a sheet
edge at both ends, so it cannot isolate an interior tab and a bend on its torn
line regenerates unregenerated. Creo's Split Area (``PRO_FEAT_DEFORM_AREA``) is
the documented route that divides one wall into separate areas, so this driver
asks the open question directly:

* 120 x 120 x 2 native planar wall (Z 0..2);
* a closed split-area section over the tab region X 40..80, Y 0..40;
* ``sheetmetal_split_area`` in its own job (same-job sections regenerate
  unregenerated in Creo 10);
* a bend line on the area boundary Y = 40 and a 90 deg R1 ``sheetmetal_bend``.

The split acceptance, the unchanged volume and the saved reload are asserted.
The bend outcome is recorded: an envelope Y-min near 0 means material below the
line stayed put (local fold), while a Y-min near 40 means the whole side moved
(the global behaviour the 2026-12-04 P08 probe saw).

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/feat119_sheetmetal_split_area/`` and is never overwritten.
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
WIDTH_MM = 120.0
THICKNESS_MM = 2.0
AREA_X0, AREA_X1 = 40.0, 80.0
AREA_Y0, AREA_Y1 = 0.0, 40.0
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

    def job(key: str, operations: list[dict], **arguments):
        created = general.submit(operations, **arguments)
        record = wait_job(created["job_id"])
        native = json.loads(
            (ROOT / "jobs" / created["job_id"] / "native_result.json").read_text("utf-8")
        )
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "model_id": created.get("model_id"),
            "status": record["status"],
            "message": record.get("message"),
        }
        return created, native, record

    part, native_wall, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "area_wall",
                "plane": "XY",
                "length": LENGTH_MM,
                "width": WIDTH_MM,
                "thickness": THICKNESS_MM,
                "direction": "positive",
            }
        ],
        model_name=f"f119_area_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    check("wall_built", result["status"] == "succeeded", result.get("message"))
    model_id = part["model_id"]
    top = top_surface((native_wall.get("inspection") or {}).get("surfaces") or [])
    check("top_face_found", top is not None, None)
    if failures:
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1
    volume_before = (native_wall.get("inspection") or {}).get("volume_mm3")
    report["before_split"] = {"volume_mm3": volume_before}

    def revision() -> int:
        return int(general.model_info(model_id).get("revision") or 0)

    def sketch(label: str, entities: list[dict]) -> bool:
        _, _, record = job(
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
                    "entities": entities,
                }
            ],
            model_id=model_id,
            expected_revision=revision(),
            model_type="sheetmetal",
        )
        check(f"{label}_sketched", record["status"] == "succeeded", record.get("message"))
        return record["status"] == "succeeded"

    if not sketch(
        "area_section",
        [
            {
                "type": "rectangle",
                "name": "area",
                "min": [AREA_X0, AREA_Y0],
                "max": [AREA_X1, AREA_Y1],
            }
        ],
    ):
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    _, native_split, result = job(
        "split_area",
        [{"op": "sheetmetal_split_area", "label": "area_split", "sketch": "area_section"}],
        model_id=model_id,
        expected_revision=revision(),
        model_type="sheetmetal",
    )
    report["split_status"] = result["status"]
    report["split_message"] = result.get("message")
    check("split_area_accepted", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    after = native_split.get("inspection") or {}
    volume_after = after.get("volume_mm3")
    report["after_split"] = {
        "volume_mm3": volume_after,
        "envelope": after.get("bounding_box_mm"),
    }
    check(
        "split_removes_no_material",
        isinstance(volume_before, (int, float))
        and isinstance(volume_after, (int, float))
        and abs(volume_after - volume_before) <= VOLUME_TOLERANCE * volume_before,
        {"before": volume_before, "after": volume_after},
    )
    check(
        "split_saved_and_reloaded",
        native_split.get("saved_file_reloaded_and_verified") is True,
        native_split.get("saved_file_reloaded_and_verified"),
    )
    split_record = next(
        (
            record
            for record in (native_split.get("operations") or [])
            if record.get("op") == "sheetmetal_split_area"
        ),
        {},
    )
    report["split_receipt"] = split_record.get("split_area") or split_record

    def bend_probe(key: str, label: str, line_y: float, assert_local: bool = False) -> None:
        if not sketch(
            f"bend_line_{key}",
            [
                {
                    "type": "line",
                    "name": "fold",
                    "start": [AREA_X0, line_y],
                    "end": [AREA_X1, line_y],
                }
            ],
        ):
            return
        _, native_bend, result = job(
            f"bend_{key}",
            [
                {
                    "op": "sheetmetal_bend",
                    "label": f"area_fold_{key}",
                    "sketch": f"bend_line_{key}",
                    "surface": {"kind": "surface", "id": top["id"]},
                    "angle_deg": 90.0,
                    "radius": 1.0,
                }
            ],
            model_id=model_id,
            expected_revision=revision(),
            model_type="sheetmetal",
        )
        record = {"status": result["status"], "message": result.get("message")}
        if result["status"] == "succeeded":
            bend_inspection = native_bend.get("inspection") or {}
            envelope = bend_inspection.get("bounding_box_mm")
            record["envelope"] = envelope
            record["volume_mm3"] = bend_inspection.get("volume_mm3")
            if isinstance(envelope, dict) and isinstance(envelope.get("min"), list):
                # Y-min near 0 means material below the line stayed put (local);
                # Y-min near line_y means the whole side rotated (global).
                record["fold_scope"] = (
                    "local" if envelope["min"][1] < 0.5 * line_y else "global_side"
                )
            # The area width is the discriminator: folded surfaces must all sit
            # inside X 40..80. A global fold would also carry X < 40 and X > 80.
            folded = []
            for surface in bend_inspection.get("surfaces") or []:
                box = surface.get("bbox") if isinstance(surface, dict) else None
                if not isinstance(box, list) or len(box) != 2:
                    continue
                low, high = box
                if low[2] < -1.0:
                    folded.append({"id": surface.get("id"), "x": [low[0], high[0]]})
            record["folded_surfaces"] = folded[:20]
            inside = bool(folded) and all(
                item["x"][0] >= AREA_X0 - 1e-3 and item["x"][1] <= AREA_X1 + 1e-3 for item in folded
            )
            record["fold_inside_area"] = inside
            check(
                f"{key}_bend_saved_and_reloaded",
                native_bend.get("saved_file_reloaded_and_verified") is True,
                native_bend.get("saved_file_reloaded_and_verified"),
            )
            if assert_local:
                check(f"{key}_fold_stays_inside_the_split_area", inside, folded[:20])
                check(
                    f"{key}_fold_reaches_below_the_line",
                    isinstance(envelope, dict) and envelope["min"][2] < -0.5 * line_y,
                    envelope,
                )
        report[f"bend_{key}"] = record

    # The bend on the area boundary is the intended local-fold route; the
    # interior line asks whether the split area localises a bend that does not
    # cross its boundary. Both outcomes are recorded, not asserted.
    bend_probe("boundary", "area_fold_boundary", AREA_Y1)
    bend_probe("interior", "area_fold_interior", 10.0, assert_local=True)

    dump_report()
    print(json.dumps({"passed": not failures, "failures": failures}, ensure_ascii=False))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=ROOT / "build" / "feat119_sheetmetal_split_area" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
