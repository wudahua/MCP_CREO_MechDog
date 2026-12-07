"""FEAT-119 / P09 adapter plate live rebuild.

TXT P09 parameters:
- Plate 44.5 x 39.2 x 2 mm (X +/-22.25, Y +/-19.6, Z -2..0)
- Flange on Y=-19.6 edge, 90 deg, inner R0.5, material inside, total Z depth 6.35 mm
  (so free edge Z=-6.35, bend consumes plate Y -19.6..-17.1, flange skins Y=-19.6 outer / -17.6 inner)
- 3 notches: X [-17.75,-11.75], [-3,3], [11.75,17.75] at Y range covering bend zone and flange
  TXT: "Z from 0 to -4.25" -> extrude depth 5 mm from XY (covers plate bottom Z=-2 and flange down Z=-4.25)
- R1 fillets on 4 corner vertical edges
- 2x Ø4.2 at (+/-17.5, 13.25), Ø19.05 at (0,0)

Volume target 3043.65 mm3, area target 3683.59 mm2.

Run only under AGENTS.md standing authorization (live Creo session). Reports in build/feat119_p09_adapter/.
"""

from __future__ import annotations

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
from tools.monitor_bracket_checks import p09_checks  # noqa: E402
from tools.test_feedback0358_pattern_scope import (  # noqa: E402
    git_commit_and_dirty,
    sha256_file,
    wait_job,
)

# TXT P09 constants
PLATE_HALF_X = 22.25
PLATE_HALF_Y = 19.6
THICKNESS = 2.0
FLANGE_RADIUS = 0.5
FLANGE_ANGLE = 90.0
FLANGE_HEIGHT = 6.35  # total Z depth from plate outer face to free edge
FLANGE_Y_FACTOR = math.pi / 4.0  # K=0.5 per TXT

TARGET_VOLUME = 3043.65
TARGET_AREA = 3683.59


def find_y_neg_edge(edges: list[dict]) -> dict | None:
    """Find the straight X-running edge at Y=-19.6, Z=0 spanning X +/-22.25."""
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        if (
            abs(start[1] - (-PLATE_HALF_Y)) <= 1e-3
            and abs(end[1] - (-PLATE_HALF_Y)) <= 1e-3
            and abs(start[2]) <= 1e-3
            and abs(end[2]) <= 1e-3
            and abs(start[0] + PLATE_HALF_X) <= 1e-3
            and abs(end[0] - PLATE_HALF_X) <= 1e-3
        ):
            return edge
    return None


def find_corner_edges(edges: list[dict]) -> list[dict]:
    """Find the 4 corner vertical edges (Z-running) at plate corners.

    After flange, corners are: (X=+/-22.25, Y=+/-19.6) on the plate, plus
    the two -Y corners where flange meets plate at Y=-19.6 inner.
    We look for Z-spanning edges at X=+/-22.25, Y=+/-19.6.
    """
    result = []
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        # Must run along Z
        if not (abs(start[0] - end[0]) <= 1e-3 and abs(start[1] - end[1]) <= 1e-3):
            continue
        x0 = start[0]
        y0 = start[1]
        # Check if it's at a plate corner X (+/-22.25) Y (+/-19.6)
        at_corner = abs(abs(x0) - PLATE_HALF_X) <= 0.05 and abs(abs(y0) - PLATE_HALF_Y) <= 0.05
        if at_corner:
            result.append(edge)
    return result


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

    # ---- 1. Base plate ----
    part, native_wall, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "p09_base",
                "plane": "XY",
                "origin": [-PLATE_HALF_X, -PLATE_HALF_Y],
                "length": 2 * PLATE_HALF_X,
                "width": 2 * PLATE_HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=f"p09_{suffix}",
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

    wall_insp = native_wall.get("inspection") or {}
    check(
        "plate_bbox",
        wall_insp.get("bounding_box_mm") is not None,
        wall_insp.get("bounding_box_mm"),
    )

    # ---- 2. Flange on Y=-19.6 edge, -Z direction ----
    current_edges = (native_wall.get("inspection") or {}).get("edges") or []
    yneg_edge = find_y_neg_edge(current_edges)
    check("y_neg_edge_found", yneg_edge is not None, yneg_edge)
    if yneg_edge is None:
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    # Probe: try flip=True (material side = downward / -Z) with height 6.35
    _, native_flange, result = one(
        "flange_probe",
        [
            {
                "op": "sheetmetal_flange",
                "label": "p09_flange",
                "edge": {"kind": "edge", "id": yneg_edge["id"]},
                "height": FLANGE_HEIGHT,
                "angle": FLANGE_ANGLE,
                "radius": FLANGE_RADIUS,
                "flip": True,  # material side → should go -Z
                "y_factor": FLANGE_Y_FACTOR,
            }
        ],
    )
    check("flange_accepted", result["status"] == "succeeded", result.get("message"))
    flange_insp = native_flange.get("inspection") or {}
    flange_box = flange_insp.get("bounding_box_mm")
    check(
        "flange_saved",
        native_flange.get("saved_file_reloaded_and_verified") is True,
        native_flange.get("saved_file_reloaded_and_verified"),
    )
    check(
        "flange_box",
        flange_box is not None and isinstance(flange_box, dict),
        flange_box,
    )
    # Check flange direction: free edge should be below plate bottom Z=-2, and bbox Z span ~6.35
    if flange_box and isinstance(flange_box, dict):
        limits = [flange_box.get("min"), flange_box.get("max")]
        flange_min_z = limits[0][2] if limits[0] else None
        flange_max_z = limits[1][2] if limits[1] else None
        flange_total_z = (
            (flange_max_z - flange_min_z)
            if flange_min_z is not None and flange_max_z is not None
            else None
        )
        check(
            "flange_free_edge_below_plate",
            flange_min_z is not None and flange_min_z < -2.0,
            f"flange_min_z={flange_min_z}, expected < -2",
        )
        check(
            "flange_total_depth",
            flange_total_z is not None and abs(flange_total_z - FLANGE_HEIGHT) <= 0.1,
            {"total_z": flange_total_z, "target": FLANGE_HEIGHT},
        )
        check(
            "flange_free_edge_z",
            flange_min_z is not None and abs(flange_min_z - (-FLANGE_HEIGHT)) <= 0.1,
            {"free_edge_z": flange_min_z, "target": -FLANGE_HEIGHT},
        )
        print(
            f"  [flange] minZ={flange_min_z:.4f}, totalZ={flange_total_z:.4f}, vol={flange_insp.get('volume_mm3')}"
        )

    # Stop early if flange geometry wrong - report and exit
    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    # ---- 3. Three notches ----
    notch_x_ranges = [
        (-17.75, -11.75),
        (-3.0, 3.0),
        (11.75, 17.75),
    ]
    # TXT 让位缺口: Y 从板外侧 -19.6 向下延伸覆盖法兰, Z 从 0 切到 -4.25
    # 使用 Y -20.6..-17.1 (3.5mm 宽)，depth 5mm 保证穿透板与法兰过渡
    notch_y_lo = -PLATE_HALF_Y - 1.0  # -20.6 (进入法兰区 1mm)
    notch_y_hi = -PLATE_HALF_Y + 2.5  # -17.1 (R0.5 + t2 = 折弯区上沿)
    notch_depth = 4.25  # TXT: 切到 -4.25

    notch_entities = []
    for i, (x_lo, x_hi) in enumerate(notch_x_ranges):
        notch_entities.append(
            {
                "type": "rectangle",
                "name": f"notch_{i}",
                "min": [x_lo, notch_y_lo],
                "max": [x_hi, notch_y_hi],
            }
        )

    _, native_notch, result = one(
        "notches",
        [
            {
                "op": "sketch",
                "label": "p09_notches_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": notch_entities,
            },
            {
                "op": "extrude",
                "label": "p09_notches",
                "sketch": "p09_notches_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": notch_depth,
            },
        ],
    )
    check("notches_cut", result["status"] == "succeeded", result.get("message"))
    notch_insp = native_notch.get("inspection") or {}
    print(f"  [notches] vol={notch_insp.get('volume_mm3')}")

    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    # ---- 4. R1 fillets on 4 corners ----
    current_edges = (native_notch.get("inspection") or {}).get("edges") or []
    corner_edges = find_corner_edges(current_edges)
    check(
        "corner_edges_found",
        len(corner_edges) >= 4,
        f"found {len(corner_edges)}: {[(e.get('start'), e.get('end')) for e in corner_edges]}",
    )
    if len(corner_edges) < 4:
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    round_refs = []
    for edge in corner_edges[:4]:
        round_refs.append({"edge": {"kind": "edge", "id": edge["id"]}})

    _, native_round, result = one(
        "rounds",
        [
            {
                "op": "round",
                "label": "p09_r1",
                "size": 1.0,
                "references": round_refs,
            }
        ],
    )
    check("rounds_accepted", result["status"] == "succeeded", result.get("message"))
    round_insp = native_round.get("inspection") or {}
    print(
        f"  [rounds] vol={round_insp.get('volume_mm3')}, saved={native_round.get('saved_file_reloaded_and_verified')}"
    )

    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    # ---- 5. Two Ø4.2 holes + one Ø19.05 hole ----
    _, native_holes, result = one(
        "holes",
        [
            {
                "op": "sketch",
                "label": "p09_holes_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "circle", "name": "h42_p", "center": [17.5, 13.25], "radius": 2.1},
                    {"type": "circle", "name": "h42_m", "center": [-17.5, 13.25], "radius": 2.1},
                    {
                        "type": "circle",
                        "name": "h1905",
                        "center": [0.0, 0.0],
                        "radius": 19.05 / 2.0,
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "p09_holes",
                "sketch": "p09_holes_sk",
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
        "volume_diff_pct": ((final_vol - TARGET_VOLUME) / TARGET_VOLUME * 100.0)
        if isinstance(final_vol, (int, float))
        else None,
        "surface_area_mm2": final_area,
        "area_diff_pct": ((final_area - TARGET_AREA) / TARGET_AREA * 100.0)
        if isinstance(final_area, (int, float))
        else None,
    }
    print(f"  [final] vol={final_vol}, area={final_area}, box={final_box}")

    for assertion in p09_checks(native_holes):
        check(
            assertion["name"],
            assertion["passed"],
            {"actual": assertion.get("actual"), "expected": assertion.get("expected")},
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
    report_dir = ROOT / "build" / "feat119_p09_adapter" / run_id
    return run(report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
