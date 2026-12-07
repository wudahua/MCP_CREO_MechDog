"""Gap 7.1 / FEAT-119 live acceptance: P08 blank, round ends and six openings.

Stage 2 of the P08 (立柱支架) rebuild uses only the original TXT v1.7 numbers:

* ``sheetmetal_planar_wall`` 41 x 151 x 2 with thickness toward -Z;
* two three-point R23.06 round ends;
* the two crescent cuts and four triangle cuts (TXT sketches 12-17), each in its
  own job so a later failure cannot discard an earlier saved cut.

The driver asserts the plate envelope stays 41 x 151 x 2, every cut saves and
reloads, and the removed volume matches the analytic area of the six TXT
contours times the 2 mm gauge. The side lip (X = +/-24.405) and the ears are
still open gaps recorded in FEAT-119 rather than built here.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/feat119_p08_cuts/`` and is never overwritten.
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

HALF_X = 20.5
HALF_Y = 75.5
ROUND_Y = 63.0
THICKNESS = 2.0
ENVELOPE_TOL = 0.15
#: Stage tolerance: the TXT allows 0.1-0.3 mm slack where the triangle edges
#: meet the crescent cut, and Creo's solver fits a tail by ~0.4 mm, so the
#: nominal-contour area is matched to 1% here. The final P08 volume is checked
#: against the TXT 13724.2 mm3 separately.
VOLUME_TOLERANCE = 0.01
ARC_STEPS = 1440


def arc3(name: str, start: list[float], on_arc: list[float], end: list[float]) -> dict:
    """A three-point arc: the schema solves centre/radius/angles exactly."""
    return {"type": "arc", "name": name, "three_points": [start, on_arc, end]}


def line(name: str, start: list[float], end: list[float]) -> dict:
    return {"type": "line", "name": name, "start": list(start), "end": list(end)}


def circumcircle(p0, p1, p2):
    ax, ay = p0
    bx, by = p1
    cx, cy = p2
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) <= 1e-12:
        raise ValueError("collinear arc points")
    a_sq = ax * ax + ay * ay
    b_sq = bx * bx + by * by
    c_sq = cx * cx + cy * cy
    ux = (a_sq * (by - cy) + b_sq * (cy - ay) + c_sq * (ay - by)) / d
    uy = (a_sq * (cx - bx) + b_sq * (ax - cx) + c_sq * (bx - ax)) / d
    return (ux, uy), math.dist((ux, uy), p0)


def sample_arc3(start, on_arc, end, steps: int = ARC_STEPS):
    center, radius = circumcircle(start, on_arc, end)
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    am = math.atan2(on_arc[1] - center[1], on_arc[0] - center[0])
    a1 = math.atan2(end[1] - center[1], end[0] - center[0])
    ccw_mid = (am - a0) % (2 * math.pi)
    ccw_end = (a1 - a0) % (2 * math.pi)
    total = ccw_end if ccw_mid <= ccw_end else ccw_end - 2 * math.pi
    return [
        (
            center[0] + radius * math.cos(a0 + total * index / steps),
            center[1] + radius * math.sin(a0 + total * index / steps),
        )
        for index in range(steps + 1)
    ]


def polygon_area(points) -> float:
    area = 0.0
    for first, second in zip(points, points[1:] + points[:1]):
        area += first[0] * second[1] - second[0] * first[1]
    return abs(area) * 0.5


def mirror_y(points):
    return [(point[0], -point[1]) for point in points]


# TXT sketches 12/15 (+Y side; the -Y side mirrors every point). The inner arc
# is given by its three published points (endpoints plus the R9.26 on-arc point
# (0, 25.7396)): an endpoint form around the nominal centre moves the endpoints
# by ~3.5e-4 mm and leaves the adjacent line open, while the three-point form
# keeps the published endpoints exactly and stays closed.
CRESCENT_INNER_START = (-9.141, 33.518)
CRESCENT_INNER_ON = (0.0, 25.7396)
CRESCENT_INNER_END = (9.141, 33.518)
CRESCENT_OUTER = ((12.412, 33.518), (0.256, 22.5025), (-12.341, 33.011))
CRESCENT_L1 = ((9.141, 33.518), (12.412, 33.518))
CRESCENT_L2 = ((-12.341, 33.011), (-9.141, 33.518))

# TXT sketches 13/14/16/17: (start, bend, arc apex, arc end, tail).
TRIANGLES = {
    "xp_yp": (
        (9.141, 33.518),
        (11.997, 51.139),
        (13.8456, 52.7184),
        (15.117, 50.646),
        (12.348, 33.056),
    ),
    "xm_yp": (
        (-9.141, 33.518),
        (-11.997, 51.139),
        (-13.8456, 52.7184),
        (-15.117, 50.646),
        (-12.341, 33.011),
    ),
    "xp_ym": (
        (9.141, -33.518),
        (11.997, -51.139),
        (13.8456, -52.7184),
        (15.117, -50.646),
        (12.412, -33.518),
    ),
    "xm_ym": (
        (-9.141, -33.518),
        (-11.997, -51.139),
        (-13.8456, -52.7184),
        (-15.117, -50.646),
        (-12.341, -33.011),
    ),
}


def crescent_entities(sign: int) -> list[dict]:
    """One crescent contour as native arcs and lines (sign=+1 for the +Y side)."""
    y = lambda point: [point[0], sign * point[1]]
    inner_start = y(CRESCENT_INNER_START)
    inner_end = y(CRESCENT_INNER_END)
    outer_start, outer_apex, outer_end = (y(point) for point in CRESCENT_OUTER)
    l1_start, l1_end = (y(point) for point in CRESCENT_L1)
    l2_start, l2_end = (y(point) for point in CRESCENT_L2)
    return [
        arc3("inner", inner_start, y(CRESCENT_INNER_ON), inner_end),
        line("l1", l1_start, l1_end),
        arc3("outer", outer_start, outer_apex, outer_end),
        line("l2", l2_start, l2_end),
    ]


def crescent_expected(sign: int) -> list[tuple[float, float]]:
    inner = sample_arc3(
        (CRESCENT_INNER_START[0], sign * CRESCENT_INNER_START[1]),
        (CRESCENT_INNER_ON[0], sign * CRESCENT_INNER_ON[1]),
        (CRESCENT_INNER_END[0], sign * CRESCENT_INNER_END[1]),
    )
    outer = sample_arc3(
        (CRESCENT_OUTER[0][0], sign * CRESCENT_OUTER[0][1]),
        (CRESCENT_OUTER[1][0], sign * CRESCENT_OUTER[1][1]),
        (CRESCENT_OUTER[2][0], sign * CRESCENT_OUTER[2][1]),
    )
    return inner + outer


def triangle_entities(points) -> list[dict]:
    start, bend, apex, end, tail = points
    return [
        line("t0", start, bend),
        arc3("ta", bend, apex, end),
        line("t1", end, tail),
        line("t2", tail, start),
    ]


def triangle_expected(points) -> list[tuple[float, float]]:
    start, bend, apex, end, tail = points
    return [start, bend] + sample_arc3(bend, apex, end)[1:] + [tail]


def box_size(box: dict) -> list[float]:
    return [box["max"][axis] - box["min"][axis] for axis in range(3)]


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
        record = wait_job(created["job_id"])
        native = json.loads(
            (ROOT / "jobs" / created["job_id"] / "native_result.json").read_text("utf-8")
        )
        report["jobs"][key] = {
            "job_id": created["job_id"],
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
        return created, native

    part, native_wall = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "p08_base",
                "plane": "XY",
                "origin": [-HALF_X, -HALF_Y],
                "length": 2 * HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=f"p08_cuts_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    wall_volume = (native_wall.get("inspection") or {}).get("volume_mm3")

    top_entities = [
        arc3("round_top", [-HALF_X, ROUND_Y], [0.0, HALF_Y], [HALF_X, ROUND_Y]),
        line("t_right", [HALF_X, ROUND_Y], [HALF_X, 80.0]),
        line("t_top", [HALF_X, 80.0], [-HALF_X, 80.0]),
        line("t_left", [-HALF_X, 80.0], [-HALF_X, ROUND_Y]),
    ]
    bottom_entities = [
        arc3("round_bottom", [HALF_X, -ROUND_Y], [0.0, -HALF_Y], [-HALF_X, -ROUND_Y]),
        line("b_left", [-HALF_X, -ROUND_Y], [-HALF_X, -80.0]),
        line("b_bottom", [-HALF_X, -80.0], [HALF_X, -80.0]),
        line("b_right", [HALF_X, -80.0], [HALF_X, -ROUND_Y]),
    ]
    _, native_ends = job(
        "ends",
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
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    ends_volume = (native_ends.get("inspection") or {}).get("volume_mm3")
    ends_box = (native_ends.get("inspection") or {}).get("bounding_box_mm") or {}
    check(
        "blank_and_ends_envelope",
        isinstance(ends_box, dict)
        and abs(box_size(ends_box)[0] - 2 * HALF_X) <= 1e-3
        and abs(box_size(ends_box)[1] - 2 * HALF_Y) <= 1e-3
        and abs(box_size(ends_box)[2] - THICKNESS) <= 1e-3,
        ends_box,
    )
    report["volume"] = {"wall": wall_volume, "after_ends": ends_volume}

    cuts = {
        "p08_crescent_p": (
            crescent_entities(1),
            crescent_expected(1),
            {"dimensioning": "coordinates"},
        ),
        "p08_crescent_m": (
            crescent_entities(-1),
            crescent_expected(-1),
            {"dimensioning": "coordinates"},
        ),
    }
    # The TXT triangle edges meet the crescent cut; Creo's solver fits them to
    # the existing boundary and can move a tail by up to ~0.4 mm. The TXT allows
    # 0.1-0.3 mm slack there ("已切掉，不影响结果"), so admit the fitted geometry
    # explicitly instead of pretending coordinate dimensioning kept it.
    for name, points in TRIANGLES.items():
        cuts[f"p08_tri_{name}"] = (
            triangle_entities(points),
            triangle_expected(points),
            {"dimensioning": "autodim", "geometry_tolerance_mm": 0.5},
        )
    expected_removed = (
        sum(polygon_area(points) for _entities, points, _extra in cuts.values()) * THICKNESS
    )
    report["expected_removed_mm3"] = expected_removed

    for label, (entities, _points, sketch_extra) in cuts.items():
        _, native_cut = job(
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
            model_id=part["model_id"],
            expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
            model_type="sheetmetal",
        )
        check(
            f"{label}_saved_and_reloaded",
            native_cut.get("saved_file_reloaded_and_verified") is True,
            native_cut.get("saved_file_reloaded_and_verified"),
        )

    cuts_state = general.inspect_model(part["model_id"], detail="compact")
    cuts_volume = (cuts_state.get("inspection") or {}).get("volume_mm3")
    removed_six = (
        ends_volume - cuts_volume
        if isinstance(ends_volume, (int, float)) and isinstance(cuts_volume, (int, float))
        else None
    )
    report["volume"].update({"after_cuts": cuts_volume, "removed_six": removed_six})
    check(
        "six_openings_remove_the_analytic_area",
        isinstance(removed_six, (int, float))
        and abs(removed_six - expected_removed) <= VOLUME_TOLERANCE * expected_removed,
        {"removed_mm3": removed_six, "expected_mm3": expected_removed},
    )

    # TXT step 9: the upper flat ear carries a Z-axis Ø8 hole (100.5 mm3) and the
    # lower flat ear carries the 16.25 x 8 slot with R4 ends (232.5 mm3). Both
    # stay in the flat Z[-2,0] plate, so the flat blank can verify their exact
    # removal volumes even though the ears themselves are not built yet.
    hole_expected = math.pi * 4.0**2 * THICKNESS
    _, native_hole = job(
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
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    hole_volume = (native_hole.get("inspection") or {}).get("volume_mm3")
    removed_hole = (
        cuts_volume - hole_volume
        if isinstance(cuts_volume, (int, float)) and isinstance(hole_volume, (int, float))
        else None
    )
    check(
        "top_hole_removes_the_txt_volume",
        isinstance(removed_hole, (int, float))
        and abs(removed_hole - hole_expected) <= 1e-5 * hole_expected,
        {"removed_mm3": removed_hole, "expected_mm3": hole_expected},
    )
    check(
        "top_hole_saved_and_reloaded",
        native_hole.get("saved_file_reloaded_and_verified") is True,
        native_hole.get("saved_file_reloaded_and_verified"),
    )

    slot_expected = (8.25 * 8.0 + math.pi * 4.0**2) * THICKNESS
    _, native_slot = job(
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
        model_id=part["model_id"],
        expected_revision=int(general.model_info(part["model_id"]).get("revision") or 0),
        model_type="sheetmetal",
    )
    slot_volume = (native_slot.get("inspection") or {}).get("volume_mm3")
    removed_slot = (
        hole_volume - slot_volume
        if isinstance(hole_volume, (int, float)) and isinstance(slot_volume, (int, float))
        else None
    )
    check(
        "slot_removes_the_txt_volume",
        isinstance(removed_slot, (int, float))
        and abs(removed_slot - slot_expected) <= 1e-5 * slot_expected,
        {"removed_mm3": removed_slot, "expected_mm3": slot_expected},
    )
    check(
        "slot_saved_and_reloaded",
        native_slot.get("saved_file_reloaded_and_verified") is True,
        native_slot.get("saved_file_reloaded_and_verified"),
    )

    final_box = (native_slot.get("inspection") or {}).get("bounding_box_mm") or {}
    report["volume"].update({"final": slot_volume})
    check(
        "openings_keep_the_plate_envelope",
        isinstance(final_box, dict)
        and abs(box_size(final_box)[0] - 2 * HALF_X) <= 1e-3
        and abs(box_size(final_box)[1] - 2 * HALF_Y) <= 1e-3
        and abs(box_size(final_box)[2] - THICKNESS) <= 1e-3,
        final_box,
    )

    report["known_gap"] = (
        "the two Y = +/-51.139 ears and their cross hole (201.1 mm3) are not built: one "
        "partial-line sheetmetal_bend rotates the whole connected side (measured Y "
        "25.7..51.6, Z -27.4..123.6) because Creo keeps one front face across the six "
        "island cuts; the side lip at X = +/-24.405 is also open (FEAT-119)"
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
        default=ROOT / "build" / "feat119_p08_cuts" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
