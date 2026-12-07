"""FEAT-119 / P10 hinge fork seat — first half (no arm add yet).

Builds: plate → upper notch → 4 lower notches → R1 rounds on 16 edges → 3 holes.
Arms (steps 5/6), arm bends (7/8), and fill-in boss (9) require in-plane add
material which is currently blocked (schema + Creo 10 native rejection).

Run: .\\.venv\\Scripts\\python.exe tools/live_tests/test_feat119_p10_base.py
Reports go under build/feat119_p10_base/<run_id>/.
"""

from __future__ import annotations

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

# P10 constants (TXT)
HALF_X = 22.325  # 44.65 / 2
HALF_Y = 20.5  # 41.0 / 2
THICKNESS = 2.0
BEND_LINE_Y = 14.15
ROUND_R1 = 1.0


def run(report_dir: Path) -> int:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
    suffix = uuid.uuid4().hex[:6]
    report: dict = {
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

    # --- 1. Base plate ---
    part, native_wall, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "p10_base",
                "plane": "XY",
                "origin": [-HALF_X, -HALF_Y],
                "length": 2 * HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=f"p10_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    check("plate_built", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1
    model_id = part["model_id"]

    def revision() -> int:
        return int(general.model_info(model_id).get("revision") or 0)

    def one(key: str, operations: list[dict]):
        return job(
            key,
            operations,
            model_id=model_id,
            expected_revision=revision(),
            model_type="sheetmetal",
        )

    # --- 2. Upper notch (TXT sketch 6) ---
    # X ±12.5, Y 14.15..20.5
    _, native_upper, result = one(
        "upper_notch",
        [
            {
                "op": "sketch",
                "label": "p10_upper_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "upper_n",
                        "min": [-12.5, BEND_LINE_Y],
                        "max": [12.5, HALF_Y],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p10_upper_cut",
                "sketch": "p10_upper_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
    )
    check("upper_notch_cut", result["status"] == "succeeded", result.get("message"))

    # --- 3. Lower 4 notches (TXT sketch 7) ---
    # 4 rectangles in Y ∈ [-20.5, -14.15]
    lower_rects = [
        (-12.75, -2.75),  # center left
        (2.75, 12.75),  # center right
        (-HALF_X, -17.75),  # outer left
        (17.75, HALF_X),  # outer right
    ]
    entities = []
    for i, (x_lo, x_hi) in enumerate(lower_rects):
        entities.append(
            {
                "type": "rectangle",
                "name": f"lower_{i}",
                "min": [x_lo, -HALF_Y],
                "max": [x_hi, -BEND_LINE_Y],
            }
        )
    _, native_lower, result = one(
        "lower_notches",
        [
            {
                "op": "sketch",
                "label": "p10_lower_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": entities,
            },
            {
                "op": "extrude",
                "label": "p10_lower_cut",
                "sketch": "p10_lower_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
    )
    check("lower_notches_cut", result["status"] == "succeeded", result.get("message"))

    # --- 4. Collect edges for R1 rounds (the 16 vertical corner edges) ---
    current_edges = (native_lower.get("inspection") or {}).get("edges") or []
    # We look for Z-running edges at corners of the cut geometry
    # Upper notch creates 4 vertical edges at X=-12.5/+12.5, Y=14.15/20.5
    # Lower notches create many; we want all vertical edges at cut corners
    vertical_edges = []
    for edge in current_edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        # Must run along Z (x,y same, z different)
        if (
            abs(start[0] - end[0]) <= 1e-3
            and abs(start[1] - end[1]) <= 1e-3
            and abs(start[2] - end[2]) > 0.5
        ):
            vertical_edges.append(edge)

    check(
        "vertical_edges_found",
        len(vertical_edges) >= 16,
        f"found {len(vertical_edges)} vertical edges",
    )

    if len(vertical_edges) >= 4:
        # Filter to edges near cut corners (exclude the 4 plate outer corners)
        round_refs = [{"edge": {"kind": "edge", "id": e["id"]}} for e in vertical_edges]
        _, native_rounds, result = one(
            "rounds",
            [
                {
                    "op": "round",
                    "label": "p10_r1",
                    "size": ROUND_R1,
                    "references": round_refs,
                }
            ],
        )
        check("rounds_accepted", result["status"] == "succeeded", result.get("message"))
        check(
            "rounds_saved",
            native_rounds.get("saved_file_reloaded_and_verified") is True,
            native_rounds.get("saved_file_reloaded_and_verified"),
        )
    else:
        native_rounds = native_lower
        check("rounds_skipped", False, f"insufficient edges: {len(vertical_edges)}")

    # --- 5. Three holes (TXT sketches 13/14/15, all before bends per tree order) ---
    # Central Ø25 at (0,0), 2×Ø5 at (±17.5, 14.15)
    _, native_holes, result = one(
        "holes",
        [
            {
                "op": "sketch",
                "label": "p10_holes_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "circle", "name": "h25", "center": [0.0, 0.0], "radius": 25.0 / 2.0},
                    {
                        "type": "circle",
                        "name": "h5_p",
                        "center": [17.5, BEND_LINE_Y],
                        "radius": 2.5,
                    },
                    {
                        "type": "circle",
                        "name": "h5_m",
                        "center": [-17.5, BEND_LINE_Y],
                        "radius": 2.5,
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "p10_holes",
                "sketch": "p10_holes_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
    )
    check("holes_cut", result["status"] == "succeeded", result.get("message"))
    check(
        "holes_saved",
        native_holes.get("saved_file_reloaded_and_verified") is True,
        native_holes.get("saved_file_reloaded_and_verified"),
    )

    final_insp = native_holes.get("inspection") or {}
    final_box = final_insp.get("bounding_box_mm")
    final_vol = final_insp.get("volume_mm3")
    final_area = final_insp.get("total_surface_area_mm2")

    report["final"] = {
        "envelope": final_box,
        "volume_mm3": final_vol,
        "surface_area_mm2": final_area,
        "note": "Pre-arm/Pre-bend state. Arms, arm bends, and fill-in boss blocked by SHEETMETAL_SOLID_ADD_UNSUPPORTED.",
    }
    print(f"  [final] vol={final_vol}, area={final_area}, box={final_box}")

    # Sanity: plate envelope should be close to 44.65x41x2 (before notches)
    if final_box and isinstance(final_box, dict):
        box_min = final_box.get("min")
        box_max = final_box.get("max")
        if box_min and box_max:
            # Y min should be about -20.5 but lower notches don't extend past plate boundary
            # X min/max should be ±22.325 (plate outer)
            check(
                "plate_x_outer",
                abs(box_min[0] - (-HALF_X)) < 0.1 and abs(box_max[0] - HALF_X) < 0.1,
                {"actual": [box_min[0], box_max[0]], "target": [-HALF_X, HALF_X]},
            )
            check(
                "plate_z_range",
                abs(box_max[2]) < 0.1 and abs(box_min[2] - (-THICKNESS)) < 0.1,
                {"actual": [box_min[2], box_max[2]], "target": [-THICKNESS, 0]},
            )

    dump_report()
    if failures:
        print(
            json.dumps(
                {"passed": False, "failures": failures, "report": str(report_dir / "report.json")},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(
        json.dumps({"passed": True, "report": str(report_dir / "report.json")}, ensure_ascii=False)
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:6]}"
    report_dir = ROOT / "build" / "feat119_p10_base" / run_id
    return run(report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
