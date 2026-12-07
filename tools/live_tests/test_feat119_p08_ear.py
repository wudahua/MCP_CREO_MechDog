"""FEAT-119 live acceptance: the P08 +Y ear via split area and a local bend.

The 2026-12-04 gap document (5.1 / section 7 item 1) needs a local fold on the
P08 central strip. ``tools/live_tests/test_feat119_p08_cuts.py`` proved the flat plate,
round ends and six openings, but a bend on the 23.994 mm line rotated the whole
connected side. ``tools/live_tests/test_feat119_sheetmetal_split_area.py`` then proved that
a split area bounds a bend to the area's width (folded surfaces stayed inside
X 40..80) while a bend on the area boundary fails.

This driver applies that recipe to P08:

* 41 x 151 x 2 blank (Z -2..0), R23.06 round ends, six TXT openings;
* a split area over the +Y tongue plus a margin above the bend line
  (X +/-11.997, Y 25.5..53.0), created before the cuts;
* a bend line at Y = 51.139 (X +/-11.997) and a 90 deg R1 bend;
* the +Y ear must fold down only inside the area, reaching Z <= -15 mm.

Assertions: bend accepted and saved/reloaded, every folded surface inside the
area X range, the fold reaches below the line, and the volume is preserved.
The remaining P08 stages (outer holes, side lips, cross hole) stay open.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under ``build/feat119_p08_ear/``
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
    box_size,
    crescent_entities,
    triangle_entities,
)
from tools.monitor_bracket_checks import EAR_Z, ear_hole_checks, material_faces  # noqa: E402
from tools.test_feedback0358_pattern_scope import (  # noqa: E402
    git_commit_and_dirty,
    sha256_file,
    wait_job,
)

EAR_HALF_X = 11.997
BEND_Y = 51.139
AREA_Y0 = 25.5
# The fixed side of the bend must stay inside the split area; with the area top
# at Y=53 the margin above Y=51.139 is only 1.861 mm and the bend regenerated
# unregenerated, while a bend at Y=40 (30 mm margin) succeeded. Extending the
# area over the flat head plate gives the fixed side room; the head plate does
# not move because only the area's material below the line folds.
AREA_Y1 = 65.0
BEND_RADIUS = 1.0
BEND_ANGLE = 90.0
# SolidWorks standard K=0.5 corresponds to Creo Y = K * pi/2 = pi/4 (~0.7854).
# With bend_location="two" (bend allowance on the bent tongue side), the ear
# Z min moves from -28.399 to -28.399 + pi = -25.258 mm (matching TXT -25.258)
# and volume is conserved within <0.05%.
BEND_Y_FACTOR = math.pi / 4.0
TXT_EAR_Z_MIN_MM = -25.258
EAR_Z_TOL_MM = 0.05
CROSS_HOLE_RADIUS_MM = 4.0
VOLUME_TOLERANCE = 0.005
EAR_DEPTH_MM = 25.0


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
                "label": "p08_base",
                "plane": "XY",
                "origin": [-HALF_X, -HALF_Y],
                "length": 2 * HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=f"p08_ear_{suffix}",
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

    top_entities = [
        arc3("round_top", [-HALF_X, ROUND_Y], [0.0, HALF_Y], [HALF_X, ROUND_Y]),
        {
            "type": "line",
            "name": "t_right",
            "start": [HALF_X, ROUND_Y],
            "end": [HALF_X, 80.0],
        },
        {
            "type": "line",
            "name": "t_top",
            "start": [HALF_X, 80.0],
            "end": [-HALF_X, 80.0],
        },
        {
            "type": "line",
            "name": "t_left",
            "start": [-HALF_X, 80.0],
            "end": [-HALF_X, ROUND_Y],
        },
    ]
    bottom_entities = [
        arc3("round_bottom", [HALF_X, -ROUND_Y], [0.0, -HALF_Y], [-HALF_X, -ROUND_Y]),
        {
            "type": "line",
            "name": "b_left",
            "start": [-HALF_X, -ROUND_Y],
            "end": [-HALF_X, -80.0],
        },
        {
            "type": "line",
            "name": "b_bottom",
            "start": [-HALF_X, -80.0],
            "end": [HALF_X, -80.0],
        },
        {
            "type": "line",
            "name": "b_right",
            "start": [HALF_X, -80.0],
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
    report["volume"] = {"wall": (native_wall.get("inspection") or {}).get("volume_mm3")}

    # Create both +Y and -Y split areas before the six openings so neither closed
    # section overlaps a hole. Each covers its tongue plus a margin past the
    # bend line so the bend line stays strictly inside the split area.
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
        check(
            f"{key_prefix}_split_area_saved_and_reloaded",
            native_split.get("saved_file_reloaded_and_verified") is True,
            native_split.get("saved_file_reloaded_and_verified"),
        )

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
        check(
            f"{label}_saved_and_reloaded",
            native_cut.get("saved_file_reloaded_and_verified") is True,
            native_cut.get("saved_file_reloaded_and_verified"),
        )

    cuts_state = general.inspect_model(model_id, detail="compact")
    volume_after_cuts = (cuts_state.get("inspection") or {}).get("volume_mm3")
    report["volume"].update({"after_cuts": volume_after_cuts})

    # Bend both +Y and -Y ears downward. Reversing the -Y bend line direction
    # mirrors fixed_side/bend_location/direction so the same enums keep the
    # head plate fixed and fold the -Y tongue downward inside the strip.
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
        if result["status"] != "succeeded":
            dump_report()
            print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
            return 1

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
        report[f"{key_prefix}_bend_status"] = result["status"]
        report[f"{key_prefix}_bend_message"] = result.get("message")
        check(f"{key_prefix}_bend_accepted", result["status"] == "succeeded", result.get("message"))
        if result["status"] != "succeeded":
            dump_report()
            print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
            return 1
        check(
            f"{key_prefix}_bend_saved_and_reloaded",
            native_bend.get("saved_file_reloaded_and_verified") is True,
            native_bend.get("saved_file_reloaded_and_verified"),
        )

    inspection = native_bend.get("inspection") or {}
    envelope = inspection.get("bounding_box_mm")
    volume_after_bend = inspection.get("volume_mm3")
    report["after_bend"] = {"envelope": envelope, "volume_mm3": volume_after_bend}
    check(
        "ear_bend_preserves_volume",
        isinstance(volume_after_cuts, (int, float))
        and isinstance(volume_after_bend, (int, float))
        and abs(volume_after_bend - volume_after_cuts) <= VOLUME_TOLERANCE * volume_after_cuts,
        {"before": volume_after_cuts, "after": volume_after_bend},
    )

    folded = []
    for surface in inspection.get("surfaces") or []:
        box = surface.get("bbox") if isinstance(surface, dict) else None
        if not isinstance(box, list) or len(box) != 2:
            continue
        low, high = box
        # The plate spans Z -2..0 and the bend transition reaches Z ~ -3.1, so
        # only surfaces below -(t + 1.5) belong to the folded ears.
        if low[2] < -(THICKNESS + 1.5):
            folded.append({"id": surface.get("id"), "x": [low[0], high[0]], "z": [low[2], high[2]]})
    report["folded_surfaces"] = folded[:24]
    inside = bool(folded) and all(
        item["x"][0] >= -EAR_HALF_X - 1e-3 and item["x"][1] <= EAR_HALF_X + 1e-3 for item in folded
    )
    check("ear_fold_stays_inside_the_strip", inside, folded[:12])
    check(
        "ear_reaches_below_the_plate",
        isinstance(envelope, dict) and envelope["min"][2] <= -EAR_DEPTH_MM,
        envelope,
    )
    check(
        "ear_z_min_matches_txt",
        isinstance(envelope, dict) and abs(envelope["min"][2] - TXT_EAR_Z_MIN_MM) <= EAR_Z_TOL_MM,
        {
            "measured": envelope["min"][2] if isinstance(envelope, dict) else None,
            "expected": TXT_EAR_Z_MIN_MM,
        },
    )
    if isinstance(envelope, dict):
        check(
            "plate_envelope_still_41x151",
            abs(box_size(envelope)[0] - 2 * HALF_X) <= 1e-3
            and abs(box_size(envelope)[1] - 2 * HALF_Y) <= 1e-3,
            box_size(envelope),
        )

    # Cut the Y-axis Ø8 cross-hole through both vertical ears (TXT 201.1 mm3 =
    # 2 * pi * 4^2 * 2 = 201.0619 mm3). XZ plane maps u=X, v=Z.
    cross_hole_expected = 2.0 * math.pi * CROSS_HOLE_RADIUS_MM**2 * THICKNESS
    _, native_cross, result = one(
        "ear_cross_hole",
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
    check("ear_cross_hole_cut", result["status"] == "succeeded", result.get("message"))
    if result["status"] == "succeeded":
        volume_after_cross = (native_cross.get("inspection") or {}).get("volume_mm3")
        removed_cross = (
            volume_after_bend - volume_after_cross
            if isinstance(volume_after_bend, (int, float))
            and isinstance(volume_after_cross, (int, float))
            else None
        )
        for assertion in ear_hole_checks(material_faces(native_cross.get("inspection") or {})):
            check(assertion["name"], assertion["passed"], assertion)

        report["cross_hole"] = {
            "volume_after_mm3": volume_after_cross,
            "removed_mm3": removed_cross,
            "expected_mm3": cross_hole_expected,
        }
        check(
            "ear_cross_hole_saved_and_reloaded",
            native_cross.get("saved_file_reloaded_and_verified") is True,
            native_cross.get("saved_file_reloaded_and_verified"),
        )
        check(
            "ear_cross_hole_removes_txt_volume",
            isinstance(removed_cross, (int, float))
            and abs(removed_cross - cross_hole_expected) <= 1e-4 * cross_hole_expected,
            {"removed_mm3": removed_cross, "expected_mm3": cross_hole_expected},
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
        default=ROOT / "build" / "feat119_p08_ear" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
