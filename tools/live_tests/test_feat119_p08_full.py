"""FEAT-119 / Gap 7.1 live acceptance: complete P08 (立柱支架) rebuild.

Rebuilds the complete P08 sheetmetal part from the original TXT v1.7 numbers
using only native MCP_CREO_MechDog sheetmetal operations:

1. 44.81 x 151 x 2 mm planar blank (X +/-22.405, Y +/-75.5, Z -2..0) — widened
   by the 1.905 mm side-lip bend radius so native ``sheetmetal_flange`` on the
   straight X = +/-22.405 edges places the bend tangent at X = +/-20.5 and the
   outer lip face at exact X = +/-24.405 (SolidWorks "Bend Outside");
2. R23.06 round ends at Y = +/-75.5, trimming the outer 1.905 mm strips above
   Y = +63 and below Y = -63;
3. two ``sheetmetal_split_area`` patches (+Y and -Y, X +/-11.997, Y 25.5..65.0)
   bounding the local ear bends;
4. six TXT openings (2 crescents + 4 triangles);
5. two 90 deg R1 local ear bends at Y = +/-51.139 with ``bend_location="two"``
   and ``y_factor=pi/4`` (SolidWorks K=0.5), hitting TXT Z min = -25.258 mm;
6. two 90 deg R1.905 height-6 side lips via ``sheetmetal_flange`` on X = +/-22.405;
7. upper Ø8 hole (100.5 mm3), lower 16.25 x 8 slot (232.5 mm3), and both vertical
   ear Y-axis Ø8 cross-holes (201.1 mm3).

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under ``build/feat119_p08_full/``
and is never overwritten.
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
from tools.live_tests.test_feat119_p08_cuts import (  # noqa: E402
    HALF_X,
    HALF_Y,
    ROUND_Y,
    THICKNESS,
    TRIANGLES,
    arc3,
    crescent_entities,
    triangle_entities,
)
from tools.monitor_bracket_checks import EAR_Z, P08_AREA, P08_VOLUME, p08_checks  # noqa: E402
from tools.test_feedback0358_pattern_scope import (  # noqa: E402
    git_commit_and_dirty,
    sha256_file,
    wait_job,
)

LIP_RADIUS = 1.905
LIP_HEIGHT = 6.0
BLANK_HALF_X = HALF_X + LIP_RADIUS  # 22.405 mm -> flange outer X = 22.405 + 2.0 = 24.405 mm
EAR_HALF_X = 11.997
BEND_Y = 51.139
AREA_Y0 = 25.5
AREA_Y1 = 65.0
BEND_RADIUS = 1.0
BEND_ANGLE = 90.0
BEND_Y_FACTOR = math.pi / 4.0  # K = 0.5
CROSS_HOLE_RADIUS_MM = 4.0


def find_side_edge(edges: list[dict], x_target: float, z_target: float) -> dict | None:
    """Find the straight Y-running side edge at (x_target, z_target) spanning Y -63..+63."""
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        if (
            abs(start[0] - x_target) <= 1e-3
            and abs(end[0] - x_target) <= 1e-3
            and abs(start[2] - z_target) <= 1e-3
            and abs(end[2] - z_target) <= 1e-3
            and abs(abs(start[1] - end[1]) - 2 * ROUND_Y) <= 0.1
        ):
            return edge
    return None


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

    part, native_wall, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "p08_base",
                "plane": "XY",
                "origin": [-BLANK_HALF_X, -HALF_Y],
                "length": 2 * BLANK_HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=f"p08_full_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    check("blank_built", result["status"] == "succeeded", result.get("message"))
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

    # Top and bottom R23.06 round ends, also trimming the outer 1.905 mm strips
    # above Y=+63 and below Y=-63 so the straight edges at X=+/-22.405 span Y -63..+63.
    top_entities = [
        arc3("round_top", [-HALF_X, ROUND_Y], [0.0, HALF_Y], [HALF_X, ROUND_Y]),
        {
            "type": "line",
            "name": "t_step_r",
            "start": [HALF_X, ROUND_Y],
            "end": [BLANK_HALF_X, ROUND_Y],
        },
        {
            "type": "line",
            "name": "t_right",
            "start": [BLANK_HALF_X, ROUND_Y],
            "end": [BLANK_HALF_X, 80.0],
        },
        {
            "type": "line",
            "name": "t_top",
            "start": [BLANK_HALF_X, 80.0],
            "end": [-BLANK_HALF_X, 80.0],
        },
        {
            "type": "line",
            "name": "t_left",
            "start": [-BLANK_HALF_X, 80.0],
            "end": [-BLANK_HALF_X, ROUND_Y],
        },
        {
            "type": "line",
            "name": "t_step_l",
            "start": [-BLANK_HALF_X, ROUND_Y],
            "end": [-HALF_X, ROUND_Y],
        },
    ]
    bottom_entities = [
        arc3("round_bottom", [HALF_X, -ROUND_Y], [0.0, -HALF_Y], [-HALF_X, -ROUND_Y]),
        {
            "type": "line",
            "name": "b_step_l",
            "start": [-HALF_X, -ROUND_Y],
            "end": [-BLANK_HALF_X, -ROUND_Y],
        },
        {
            "type": "line",
            "name": "b_left",
            "start": [-BLANK_HALF_X, -ROUND_Y],
            "end": [-BLANK_HALF_X, -80.0],
        },
        {
            "type": "line",
            "name": "b_bottom",
            "start": [-BLANK_HALF_X, -80.0],
            "end": [BLANK_HALF_X, -80.0],
        },
        {
            "type": "line",
            "name": "b_right",
            "start": [BLANK_HALF_X, -80.0],
            "end": [BLANK_HALF_X, -ROUND_Y],
        },
        {
            "type": "line",
            "name": "b_step_r",
            "start": [BLANK_HALF_X, -ROUND_Y],
            "end": [HALF_X, -ROUND_Y],
        },
    ]
    _, native_ends, result = one(
        "round_ends",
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
    )
    check("round_ends_cut", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        dump_report()
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1

    # Two split areas (+Y and -Y) before the six openings.
    for sign, key_prefix in ((1, "ear_p"), (-1, "ear_m")):
        y_low, y_high = (AREA_Y0, AREA_Y1) if sign > 0 else (-AREA_Y1, -AREA_Y0)
        _, _, result = one(
            f"{key_prefix}_area_sketch",
            [
                {
                    "op": "sketch",
                    "label": f"p08_{key_prefix}_area_sk",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": [
                        {
                            "type": "rectangle",
                            "name": f"{key_prefix}_area",
                            "min": [-EAR_HALF_X, y_low],
                            "max": [EAR_HALF_X, y_high],
                        }
                    ],
                }
            ],
        )
        check(f"{key_prefix}_area_sketched", result["status"] == "succeeded", result.get("message"))
        _, native_split, result = one(
            f"{key_prefix}_split_area",
            [
                {
                    "op": "sheetmetal_split_area",
                    "label": f"p08_{key_prefix}_area",
                    "sketch": f"p08_{key_prefix}_area_sk",
                }
            ],
        )
        check(
            f"{key_prefix}_split_area_accepted",
            result["status"] == "succeeded",
            result.get("message"),
        )
        if result["status"] != "succeeded":
            dump_report()
            print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
            return 1

    # Six openings (2 crescents + 4 triangles).
    cut_entities = {
        "p08_crescent_p": (crescent_entities(1), {"dimensioning": "coordinates"}),
        "p08_crescent_m": (crescent_entities(-1), {"dimensioning": "coordinates"}),
    }
    for name, points in TRIANGLES.items():
        cut_entities[f"p08_tri_{name}"] = (
            triangle_entities(points),
            {"dimensioning": "autodim", "geometry_tolerance_mm": 0.5},
        )
    for label, (entities, sketch_extra) in cut_entities.items():
        _, native_cut, result = one(
            label,
            [
                {
                    "op": "sketch",
                    "label": f"{label}_sk",
                    "plane": "XY",
                    **sketch_extra,
                    "entities": entities,
                },
                {
                    "op": "extrude",
                    "label": label,
                    "sketch": f"{label}_sk",
                    "mode": "cut",
                    "direction": "negative",
                    "depth": 2.5,
                },
            ],
        )
        check(f"{label}_cut", result["status"] == "succeeded", result.get("message"))
        if result["status"] != "succeeded":
            dump_report()
            print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
            return 1

    # Both local ear bends at Y = +/-51.139.
    native_bend = None
    for sign, key_prefix, start_x, end_x in (
        (1, "ear_p", -EAR_HALF_X, EAR_HALF_X),
        (-1, "ear_m", EAR_HALF_X, -EAR_HALF_X),
    ):
        _, _, result = one(
            f"{key_prefix}_bend_line",
            [
                {
                    "op": "sketch",
                    "label": f"p08_{key_prefix}_bend_line",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": [
                        {
                            "type": "line",
                            "name": "fold",
                            "start": [start_x, sign * BEND_Y],
                            "end": [end_x, sign * BEND_Y],
                        }
                    ],
                }
            ],
        )
        check(
            f"{key_prefix}_bend_line_sketched",
            result["status"] == "succeeded",
            result.get("message"),
        )
        _, native_bend, result = one(
            f"{key_prefix}_bend",
            [
                {
                    "op": "sheetmetal_bend",
                    "label": f"p08_{key_prefix}_bend",
                    "sketch": f"p08_{key_prefix}_bend_line",
                    "angle_deg": BEND_ANGLE,
                    "radius": BEND_RADIUS,
                    "bend_location": "two",
                    "y_factor": BEND_Y_FACTOR,
                }
            ],
        )
        check(f"{key_prefix}_bend_accepted", result["status"] == "succeeded", result.get("message"))
        if result["status"] != "succeeded":
            dump_report()
            print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
            return 1

    # Both side lips on X = +/-22.405, Z = -2.0 via native sheetmetal_flange.
    current_edges = (native_bend.get("inspection") or {}).get("edges") or []
    native_lips = native_bend
    for side_key, x_edge in (("lip_xp", BLANK_HALF_X), ("lip_xm", -BLANK_HALF_X)):
        edge = find_side_edge(current_edges, x_edge, -THICKNESS)
        check(f"{side_key}_edge_found", edge is not None, {"x_edge": x_edge, "edge": edge})
        if edge is None:
            dump_report()
            print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
            return 1
        _, native_lips, result = one(
            side_key,
            [
                {
                    "op": "sheetmetal_flange",
                    "label": f"p08_{side_key}",
                    "edge": {"kind": "edge", "id": edge["id"]},
                    "height": LIP_HEIGHT,
                    "angle": 90.0,
                    "radius": LIP_RADIUS,
                    "flip_thickness": True,
                    "y_factor": BEND_Y_FACTOR,
                }
            ],
        )
        check(f"{side_key}_accepted", result["status"] == "succeeded", result.get("message"))
        if result["status"] != "succeeded":
            dump_report()
            print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
            return 1
        check(
            f"{side_key}_saved_and_reloaded",
            native_lips.get("saved_file_reloaded_and_verified") is True,
            native_lips.get("saved_file_reloaded_and_verified"),
        )
        current_edges = (native_lips.get("inspection") or {}).get("edges") or []

    vol_before_holes = (native_lips.get("inspection") or {}).get("volume_mm3")

    # Upper Ø8 hole (100.531 mm3).
    hole_expected = math.pi * 4.0**2 * THICKNESS
    _, native_hole, result = one(
        "p08_top_hole",
        [
            {
                "op": "sketch",
                "label": "p08_top_hole_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "circle", "name": "h8", "center": [0.0, 65.0], "radius": 4.0}
                ],
            },
            {
                "op": "extrude",
                "label": "p08_top_hole",
                "sketch": "p08_top_hole_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
    )
    check("top_hole_cut", result["status"] == "succeeded", result.get("message"))
    vol_after_hole = (native_hole.get("inspection") or {}).get("volume_mm3")
    removed_hole = (
        vol_before_holes - vol_after_hole
        if isinstance(vol_before_holes, (int, float)) and isinstance(vol_after_hole, (int, float))
        else None
    )
    check(
        "top_hole_removes_txt_volume",
        isinstance(removed_hole, (int, float))
        and abs(removed_hole - hole_expected) <= 1e-4 * hole_expected,
        {"removed_mm3": removed_hole, "expected_mm3": hole_expected},
    )

    # Lower 16.25 x 8 slot (232.531 mm3).
    slot_expected = (8.25 * 8.0 + math.pi * 4.0**2) * THICKNESS
    _, native_slot, result = one(
        "p08_slot",
        [
            {
                "op": "sketch",
                "label": "p08_slot_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "slot",
                        "name": "slot",
                        "start": [-4.125, -66.0],
                        "end": [4.125, -66.0],
                        "radius": 4.0,
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p08_slot",
                "sketch": "p08_slot_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
    )
    check("slot_cut", result["status"] == "succeeded", result.get("message"))
    vol_after_slot = (native_slot.get("inspection") or {}).get("volume_mm3")
    removed_slot = (
        vol_after_hole - vol_after_slot
        if isinstance(vol_after_hole, (int, float)) and isinstance(vol_after_slot, (int, float))
        else None
    )
    check(
        "slot_removes_txt_volume",
        isinstance(removed_slot, (int, float))
        and abs(removed_slot - slot_expected) <= 1e-4 * slot_expected,
        {"removed_mm3": removed_slot, "expected_mm3": slot_expected},
    )

    # Y-axis Ø8 cross-hole through both vertical ears (201.062 mm3).
    cross_expected = 2.0 * math.pi * CROSS_HOLE_RADIUS_MM**2 * THICKNESS
    _, native_final, result = one(
        "p08_ear_cross_hole",
        [
            {
                "op": "sketch",
                "label": "p08_ear_cross_sk",
                "plane": "XZ",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "circle",
                        "name": "cross_hole",
                        "center": [0.0, EAR_Z],
                        "radius": CROSS_HOLE_RADIUS_MM,
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p08_ear_cross_hole",
                "sketch": "p08_ear_cross_sk",
                "mode": "cut",
                "both_sides": True,
                "depth": 120.0,
            },
        ],
    )
    check("cross_hole_cut", result["status"] == "succeeded", result.get("message"))
    final_insp = native_final.get("inspection") or {}
    final_vol = final_insp.get("volume_mm3")
    final_area = final_insp.get("total_surface_area_mm2")
    final_box = final_insp.get("bounding_box_mm")
    removed_cross = (
        vol_after_slot - final_vol
        if isinstance(vol_after_slot, (int, float)) and isinstance(final_vol, (int, float))
        else None
    )
    check(
        "cross_hole_removes_txt_volume",
        isinstance(removed_cross, (int, float))
        and abs(removed_cross - cross_expected) <= 1e-4 * cross_expected,
        {"removed_mm3": removed_cross, "expected_mm3": cross_expected},
    )
    check(
        "final_saved_and_reloaded",
        native_final.get("saved_file_reloaded_and_verified") is True,
        native_final.get("saved_file_reloaded_and_verified"),
    )

    report["final"] = {
        "envelope": final_box,
        "volume_mm3": final_vol,
        "volume_diff_pct": ((final_vol - P08_VOLUME) / P08_VOLUME * 100.0)
        if isinstance(final_vol, (int, float))
        else None,
        "surface_area_mm2": final_area,
        "area_diff_pct": ((final_area - P08_AREA) / P08_AREA * 100.0)
        if isinstance(final_area, (int, float))
        else None,
        "removed_hole_mm3": removed_hole,
        "removed_slot_mm3": removed_slot,
        "removed_cross_mm3": removed_cross,
    }
    for assertion in p08_checks(native_final):
        check(
            assertion["name"],
            assertion["passed"],
            {"actual": assertion["actual"], "expected": assertion["expected"]},
        )

    dump_report()
    print(
        json.dumps(
            {"passed": not failures, "failures": failures, "final": report["final"]},
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    parser.add_argument(
        "--report-dir", type=Path, default=ROOT / "build" / "feat119_p08_full" / run_id
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
