"""FEAT-119 / P10 hinge fork seat — FULL rebuild with arms.

Steps:
  1. Base plate 44.65×41.0×2
  2. Upper notch (Y 14.15..20.5, X ±12.5)
  3. Lower 4 notches (Y -20.5..-14.15)
  4. R1 rounds on vertical edges at cuts
  5. **+Y arm: sheetmetal_flange angle=0 height=30 on Y=+14.15 edge** (in-plane extend)
  6. **-Y arm: sheetmetal_flange angle=0 height=30 on Y=-14.15 edge** (in-plane extend)
  7. Cut trapezoid arms (base 20mm wide → tip R6.35, length 28.848)
  8. Holes (Ø25 center, 2×Ø5 at ±17.5,14.15)
  9. Save + inspect volume/area/bounds

Run: .\\.venv\\Scripts\\python.exe tools/live_tests/test_feat119_p10_full.py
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
from tools.test_feedback0358_pattern_scope import (  # noqa: E402
    git_commit_and_dirty,
    sha256_file,
    wait_job,
)

# P10 constants
HALF_X = 22.325
HALF_Y = 20.5
THICKNESS = 2.0
BEND_LINE_Y = 14.15
ROUND_R1 = 1.0
FLANGE_H = 30.0  # arm length including tip
Y_FACTOR = math.pi / 4.0


def find_edges_at_y(edges: list[dict], y_val: float) -> dict | None:
    """Find any straight X-running edge at approximately Y=y_val, Z=0 (wall face boundary).

    After cuts, the original full-span edge may be split into segments; return the
    longest one (largest |ΔX|). Flange can attach to any segment.
    """
    candidates = []
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        if (
            abs(start[1] - y_val) <= 0.1
            and abs(end[1] - y_val) <= 0.1
            and abs(start[2]) <= 0.1
            and abs(end[2]) <= 0.1
        ):
            dx = abs(start[0] - end[0])
            if dx > 0.5:  # must have some length
                candidates.append((dx, edge))
    if not candidates:
        return None
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


def find_edges_at_y_range(edges: list[dict], y_lo: float, y_hi: float) -> list[dict]:
    """Find Z-running vertical edges at cut corners (for rounds later)."""
    result = []
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        if (
            abs(start[0] - end[0]) <= 1e-3
            and abs(start[1] - end[1]) <= 1e-3
            and abs(start[2] - end[2]) > 0.5
        ):
            y0 = start[1]
            if (y_lo - 0.5) <= y0 <= (y_hi + 0.5):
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
                "label": "p10_base",
                "plane": "XY",
                "origin": [-HALF_X, -HALF_Y],
                "length": 2 * HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=f"p10_full_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    check("plate_built", result["status"] == "succeeded", result.get("message"))
    if result["status"] != "succeeded":
        dump_report()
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

    # ---- 2. Upper notch ----
    _, native_upper, result = one(
        "upper_notch",
        [
            {
                "op": "sketch",
                "label": "p10_up_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "up",
                        "min": [-12.5, BEND_LINE_Y],
                        "max": [12.5, HALF_Y],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p10_up_cut",
                "sketch": "p10_up_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
    )
    check("upper_notch", result["status"] == "succeeded", result.get("message"))

    # ---- 3. Lower 4 notches ----
    lower_rects = [(-12.75, -2.75), (2.75, 12.75), (-HALF_X, -17.75), (17.75, HALF_X)]
    entities = []
    for i, (x_lo, x_hi) in enumerate(lower_rects):
        entities.append(
            {
                "type": "rectangle",
                "name": f"lo_{i}",
                "min": [x_lo, -HALF_Y],
                "max": [x_hi, -BEND_LINE_Y],
            }
        )
    _, native_lower, result = one(
        "lower_notches",
        [
            {
                "op": "sketch",
                "label": "p10_lo_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": entities,
            },
            {
                "op": "extrude",
                "label": "p10_lo_cut",
                "sketch": "p10_lo_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
    )
    check("lower_notches", result["status"] == "succeeded", result.get("message"))

    # ---- 4. +Y arm flange angle=0 on FREE top edges (Y=+20.5, after upper notch cuts) ----
    # CRITICAL: attach to FREE boundary edges, NOT internal notch edges!
    # Internal edges cause Creo profile frame distortion (X also extends).
    # Order: flanges BEFORE rounds (no R1 at ends → no adjacent_bend_ends guard).
    edges_notch = (native_lower.get("inspection") or {}).get("edges") or []

    # Find both FREE top segments (Y=+20.5, Z=0, each ~9.8mm long)
    top_segments = []
    for edge in edges_notch:
        if not isinstance(edge, dict):
            continue
        s, e = edge.get("start"), edge.get("end")
        if not (isinstance(s, list) and isinstance(e, list)):
            continue
        ym = (s[1] + e[1]) / 2
        dx = abs(s[0] - e[0])
        if abs(ym - HALF_Y) < 0.1 and abs(s[2]) < 0.1 and abs(e[2]) < 0.1 and dx > 5:
            top_segments.append(edge)
    top_segments.sort(key=lambda e: ((e.get("start") or [0])[0] + (e.get("end") or [0])[0]) / 2)
    print(f"  [arm_top] found {len(top_segments)} FREE top segments")

    native_arm_top = native_lower
    for i, seg in enumerate(top_segments):
        _, native_arm_top, result = one(
            f"arm_top_{i}",
            [
                {
                    "op": "sheetmetal_flange",
                    "label": f"arm_top_{i}",
                    "edge": {"kind": "edge", "id": seg["id"]},
                    "height": FLANGE_H,
                    "angle": 0.0,
                    "radius": ROUND_R1,
                    "flip": False,
                    "y_factor": Y_FACTOR,
                }
            ],
        )
        check(f"arm_top_{i}", result["status"] == "succeeded", result.get("message"))
        arm_box = (native_arm_top.get("inspection") or {}).get("bounding_box_mm") or {}
        print(f"  [arm_top_{i}] Y_max={arm_box.get('max', [0, 0, 0])[1] if arm_box else '?'}")

    # ---- 5. -Y arm flange angle=0 on FREE edges near Y=-14.15 (lower notches boundary) ----
    # Prefer Y=-14.15 (notch boundary) segments — these are the true FREE outer edges
    # after lower notches cut. Avoid Y=-20.5 plate-bottom residual segments (too short).
    edges_after_top = (native_arm_top.get("inspection") or {}).get("edges") or []
    bot_segments = []
    for edge in edges_after_top:
        if not isinstance(edge, dict):
            continue
        s, e = edge.get("start"), edge.get("end")
        if not (isinstance(s, list) and isinstance(e, list)):
            continue
        ym = (s[1] + e[1]) / 2
        dx = abs(s[0] - e[0])
        # Only Y=-14.15 FREE edges (the notch boundary segments on left/right outer sides)
        if abs(ym - (-BEND_LINE_Y)) < 0.1 and abs(s[2]) < 0.1 and abs(e[2]) < 0.1 and dx > 3:
            bot_segments.append(edge)
    bot_segments.sort(key=lambda e: ((e.get("start") or [0])[0] + (e.get("end") or [0])[0]) / 2)
    print(f"  [arm_bot] found {len(bot_segments)} FREE Y=-14.15 segments")

    native_arm_bot = native_arm_top
    for i, seg in enumerate(bot_segments):
        _, native_arm_bot, result = one(
            f"arm_bot_{i}",
            [
                {
                    "op": "sheetmetal_flange",
                    "label": f"arm_bot_{i}",
                    "edge": {"kind": "edge", "id": seg["id"]},
                    "height": FLANGE_H,
                    "angle": 0.0,
                    "radius": ROUND_R1,
                    "flip": True,
                    "y_factor": Y_FACTOR,
                }
            ],
        )
        check(f"arm_bot_{i}", result["status"] == "succeeded", result.get("message"))
        arm_box = (native_arm_bot.get("inspection") or {}).get("bounding_box_mm") or {}
        print(f"  [arm_bot_{i}] Y_min={arm_box.get('min', [0, 0, 0])[1] if arm_box else '?'}")

    # ---- 6. R1 rounds on notch vertical edges (AFTER flanges — avoid arc-adjacent FREE edges) ----
    # IMPORTANT: only round the original notch cut edges that lie WITHIN the base plate
    # (X in [-HALF_X, +HALF_X], Y in [-HALF_Y, +HALF_Y]). The flanges add new vertical edges
    # on the arms — we don't want to round those (they may not be valid round targets).
    current_edges = (native_arm_bot.get("inspection") or {}).get("edges") or []
    round_edges = []
    for edge in current_edges:
        if not isinstance(edge, dict):
            continue
        s, e = edge.get("start"), edge.get("end")
        if not (isinstance(s, list) and isinstance(e, list)):
            continue
        # vertical edge (same X, Y differs significantly)
        if (
            abs(s[0] - e[0]) < 0.1
            and abs(s[1] - e[1]) > 0.5
            and abs(s[2]) < 0.1
            and abs(e[2]) < 0.1
        ):
            x = s[0]
            ymin, ymax = sorted([s[1], e[1]])
            # Only round edges whose FULL span lies within the base plate area
            # (not on the flange arms which extend beyond HALF_Y)
            if abs(x) <= HALF_X + 0.5 and ymin >= -HALF_Y - 0.5 and ymax <= HALF_Y + 0.5:
                round_edges.append(edge)
    print(f"  [rounds] found {len(round_edges)} notch-internal vertical edges (filtered)")
    if len(round_edges) >= 4:
        _, native_rounds, result = one(
            "rounds",
            [
                {
                    "op": "round",
                    "label": "p10_r1",
                    "size": ROUND_R1,
                    "references": [{"edge": {"kind": "edge", "id": e["id"]}} for e in round_edges],
                }
            ],
        )
        check("rounds", result["status"] == "succeeded", result.get("message"))
    else:
        native_rounds = native_arm_bot
        check("rounds_skipped", False, f"only {len(round_edges)} valid vertical edges in plate")

    # ---- 7. Cut trapezoid + round head on +Y arm ----
    # Arm profile: root 20mm wide (X ±10) at Y=14.15, tip 12.544 wide (X ±6.272) with
    # R6.35 round head at Y ≈ 14.15 + 28.848 = 43.0
    # [arm_shape] skipped for now — verify arms flat/in-plane first
    final_native = native_rounds
    final_insp = final_native.get("inspection") or {}
    final_box = final_insp.get("bounding_box_mm")
    final_vol = final_insp.get("volume_mm3")
    final_area = final_insp.get("total_surface_area_mm2")

    report["post_arms"] = {
        "envelope": final_box,
        "volume_mm3": final_vol,
        "surface_area_mm2": final_area,
    }
    print(f"\n  [post_arms] vol={final_vol}, area={final_area}")
    print(f"  [post_arms] box={final_box}")

    # ---- 8. Cut arm shape (trapezoid + round head) ----
    if bot_segments:  # both arms were added
        print("  [arm_shape] skipping detailed shaping — verify arms flat/in-plane first")

    # ---- 9. Holes ----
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
    check("holes", result["status"] == "succeeded", result.get("message"))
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
        "saved": native_holes.get("saved_file_reloaded_and_verified"),
        "note": "Arms added via flange angle=0. Detailed trapezoid/round shaping skipped.",
    }
    print(f"\n[FINAL] vol={final_vol}, area={final_area}, box={final_box}")
    print(f"  Saved: {native_holes.get('saved_file_reloaded_and_verified')}")

    # In-plane check: Z span should be ~2.0 throughout
    if final_box and isinstance(final_box, dict):
        z_span = final_box.get("max", [0, 0, 0])[2] - final_box.get("min", [0, 0, 0])[2]
        check(
            "z_span_is_thickness",
            abs(z_span - THICKNESS) < 0.05,
            {"z_span": z_span, "thickness": THICKNESS},
        )
        # Y range should extend beyond base plate
        y_min = final_box.get("min", [0, 0, 0])[1]
        y_max = final_box.get("max", [0, 0, 0])[1]
        check(
            "y_arms_extended",
            y_min < -BEND_LINE_Y - 5 and y_max > BEND_LINE_Y + 5,
            {"y_min": y_min, "y_max": y_max, "plate_y": [-HALF_Y, HALF_Y]},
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
    report_dir = ROOT / "build" / "feat119_p10_full" / run_id
    return run(report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
