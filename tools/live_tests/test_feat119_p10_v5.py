"""P10 hinge bracket, TXT v1.7 faithful route (v5).

The v4 driver rooted both arms on the plate's outer edge (Y=+/-20.5) and never
folded them, so its 100.04 mm Y span and 5934 mm3 volume contradicted the TXT
(44.65 x 41 x 29.0 envelope, Z max 26.994, 3421.89 mm3).

This route uses the notch floor created by the TXT cuts as the flange edge:

1. 44.65 x 41 x 2 planar wall, Z -2..0;
2. +Y notch X +/-10, Y 14.15..20.5 (20 mm free floor at Y=14.15);
3. -Y notch X +/-12.75, Y -20.5..-14.15 (25.5 mm free floor; the TXT four
   notches plus the 5.5 mm middle tab are merged because the tab has no free
   edge for a flange and the TXT arm boss cannot be added to sheetmetal);
4. two 90 deg R0.5 flanges on those free floors -> vertical ears;
5. trim the -Y ear from 25.5 to 20 mm (XZ profile, -Y only);
6. cut the TXT taper + R6.35 lug from both ears (XZ profile, both sides);
7. R1 rounds on the base notch vertical edges;
8. central D25, 2 x D5 and the Y-axis D6.5 pin hole at Z=20.644.

Known TXT deviations (reported, not hidden): the -Y ear root is one 2 mm
sheet instead of the TXT hybrid tab+arm boss, and the 5.5 x 6.35 x 2 backfill
boss cannot be fused to a sheetmetal body (kernel refuses, see FEAT-119 5.2).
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

HALF_X = 22.325
HALF_Y = 20.5
THICK = 2.0
BEND_Y = 14.15
NOTCH_TOP_HALF = 10.0  # TXT arm root half width at the bend line
NOTCH_BOT_HALF = 12.75  # merged TXT lower notches (tab removed for a free edge)
SLOT_OUTER_HALF = 12.5  # TXT upper notch half width
FLANGE_H = 30.0  # > 26.994 + bend, trimmed by the lug cut
BEND_R = 0.5
LUG_R = 6.35
LUG_CZ = 20.644  # TXT pin hole / lug centre Z
TIP_Z = 26.994  # TXT folded ear tip
TIP_APEX_FLAT_Y = 43.0004
CHORD_FLAT_Y = 37.645
TAPER_HALF_ROOT = 10.0
TAPER_HALF_TIP = 6.272
PIN_HOLE_R = 3.25
CENTER_HOLE_R = 12.5
SIDE_HOLE_R = 2.5
SIDE_HOLE_XY = (-17.5, 17.5)


def lug_outline_entities(z0: float) -> list[dict]:
    """Closed profile = the ear box (X +/-10, Z z0..40) minus the TXT lug."""
    chord_z = TIP_Z - (TIP_APEX_FLAT_Y - CHORD_FLAT_Y)  # 21.639
    return [
        {
            "type": "line",
            "name": "lug_l",
            "start": [-TAPER_HALF_ROOT, z0],
            "end": [-TAPER_HALF_ROOT, 40.0],
        },
        {
            "type": "line",
            "name": "lug_top",
            "start": [-TAPER_HALF_ROOT, 40.0],
            "end": [TAPER_HALF_ROOT, 40.0],
        },
        {
            "type": "line",
            "name": "lug_r",
            "start": [TAPER_HALF_ROOT, 40.0],
            "end": [TAPER_HALF_ROOT, z0],
        },
        {
            "type": "line",
            "name": "taper_r",
            "start": [TAPER_HALF_ROOT, z0],
            "end": [TAPER_HALF_TIP, chord_z],
        },
        {
            "type": "arc",
            "name": "lug_head",
            "three_points": [[TAPER_HALF_TIP, chord_z], [0.0, TIP_Z], [-TAPER_HALF_TIP, chord_z]],
        },
        {
            "type": "line",
            "name": "taper_l",
            "start": [-TAPER_HALF_TIP, chord_z],
            "end": [-TAPER_HALF_ROOT, z0],
        },
    ]


def find_edge(edges: list[dict], *, y: float, z: float, x_half: float) -> dict | None:
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        if abs(start[1] - y) > 1e-3 or abs(end[1] - y) > 1e-3:
            continue
        if abs(start[2] - z) > 1e-3 or abs(end[2] - z) > 1e-3:
            continue
        if abs(abs(start[0] - end[0]) - 2 * x_half) > 1e-3:
            continue
        return edge
    return None


def vertical_plate_edges(edges: list[dict]) -> list[dict]:
    """Base-notch vertical edges (parallel Z, spanning the 2 mm plate)."""
    found = []
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        if abs(start[0] - end[0]) > 1e-3 or abs(start[1] - end[1]) > 1e-3:
            continue
        zmin, zmax = sorted([start[2], end[2]])
        if zmin < -1.9 and zmax > -0.1 and abs(abs(zmax - zmin) - THICK) < 0.05:
            found.append(edge)
    return found


def run(report_dir: Path, probe: bool = False) -> dict:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
    suffix = uuid.uuid4().hex[:6]
    report = {
        "session": session,
        "source": git_commit_and_dirty(),
        "worker_sha256": sha256_file(ROOT / "build" / "creo_worker.exe"),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "jobs": {},
        "checks": [],
    }
    failures: list[str] = []

    def check(name: str, ok: bool, detail: object = None) -> None:
        report["checks"].append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)
        print(f"  [{name}] {'OK' if ok else 'FAIL'}" + ("" if ok else f" - {detail}"))

    def job(key: str, operations: list[dict], **arguments):
        created = general.submit(operations, **arguments)
        result = wait_job(created["job_id"])
        native_path = ROOT / "jobs" / created["job_id"] / "native_result.json"
        native = json.loads(native_path.read_text("utf-8")) if native_path.exists() else {}
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "model_id": created.get("model_id"),
            "status": result["status"],
            "message": result.get("message"),
        }
        return created, native, result

    # 1. Base wall
    part, native, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "p10_base",
                "plane": "XY",
                "origin": [-HALF_X, -HALF_Y],
                "length": 2 * HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICK,
                "direction": "negative",
            }
        ],
        model_name=f"p10v5_{suffix}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    model_id = part["model_id"]
    check("wall", result["status"] == "succeeded", result.get("message"))
    if failures:
        report["passed"] = False
        return _finish(report, report_dir)

    def revision() -> int:
        return int(general.model_info(model_id)["revision"])

    # 2. +Y notch (20 mm free floor)
    _, native, result = job(
        "notch_top",
        [
            {
                "op": "sketch",
                "label": "p10_notch_top_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "notch_top",
                        "min": [-NOTCH_TOP_HALF, BEND_Y],
                        "max": [NOTCH_TOP_HALF, HALF_Y],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p10_notch_top",
                "sketch": "p10_notch_top_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
        model_type="sheetmetal",
        model_id=model_id,
        expected_revision=revision(),
    )
    check("notch_top", result["status"] == "succeeded", result.get("message"))
    edge_top = find_edge(
        (native.get("inspection") or {}).get("edges") or [], y=BEND_Y, z=0.0, x_half=NOTCH_TOP_HALF
    )
    check("notch_top_free_edge", edge_top is not None, edge_top)

    # 3. -Y merged notch (25.5 mm free floor; TXT middle tab removed here)
    _, native, result = job(
        "notch_bottom",
        [
            {
                "op": "sketch",
                "label": "p10_notch_bot_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "notch_bot",
                        "min": [-NOTCH_BOT_HALF, -HALF_Y],
                        "max": [NOTCH_BOT_HALF, -BEND_Y],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p10_notch_bot",
                "sketch": "p10_notch_bot_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
        model_type="sheetmetal",
        model_id=model_id,
        expected_revision=revision(),
    )
    check("notch_bottom", result["status"] == "succeeded", result.get("message"))
    edge_bot = find_edge(
        (native.get("inspection") or {}).get("edges") or [], y=-BEND_Y, z=0.0, x_half=NOTCH_BOT_HALF
    )
    check("notch_bottom_free_edge", edge_bot is not None, edge_bot)
    if failures:
        report["passed"] = False
        return _finish(report, report_dir)

    # 4. Fold both ears up (+Z)
    flanges = (
        ("flange_top", edge_top, False),
        ("flange_bottom", edge_bot, True),
    )
    for key, edge, flip in flanges:
        _, native, result = job(
            key,
            [
                {
                    "op": "sheetmetal_flange",
                    "label": f"p10_{key}",
                    "edge": {"kind": "edge", "id": edge["id"]},
                    "height": FLANGE_H,
                    "angle": 90.0,
                    "radius": BEND_R,
                    "flip": flip,
                    "y_factor": 0.5,
                    # This driver encodes the pre-P10-01 TXT v5 shape, whose flanges
                    # trimmed the adjacent side strips. Keep that geometry explicitly
                    # so the rest of the pipeline is comparable; the direct fix is
                    # covered by tools/test_p10_feedback_fixes.py.
                    "auto_relief": False,
                }
            ],
            model_type="sheetmetal",
            model_id=model_id,
            expected_revision=revision(),
        )
        check(key, result["status"] == "succeeded", result.get("message"))
        insp = native.get("inspection") or {}
        box = insp.get("bounding_box_mm") or {}
        print(f"    {key}: box={box.get('min')}..{box.get('max')} vol={insp.get('volume_mm3')}")
    if probe or failures:
        report["passed"] = not failures
        return _finish(report, report_dir)

    # 5. Trim -Y ear width 25.5 -> 20 (XZ profile, -Y half only)
    trim_rects = []
    for sign in (1, -1):
        lo, hi = sorted([sign * 10.0, sign * NOTCH_BOT_HALF])
        trim_rects.append(
            {
                "type": "rectangle",
                "name": f"trim_{'p' if sign > 0 else 'm'}",
                "min": [lo, 0.2],
                "max": [hi, 40.0],
            }
        )
    _, native, result = job(
        "trim_bottom_ear",
        [
            {
                "op": "sketch",
                "label": "p10_trim_bot_sk",
                "plane": "XZ",
                "dimensioning": "coordinates",
                "entities": trim_rects,
            },
            {
                "op": "extrude",
                "label": "p10_trim_bot",
                "sketch": "p10_trim_bot_sk",
                "mode": "cut",
                "direction": "positive",
                "depth": 20.0,
            },
        ],
        model_type="sheetmetal",
        model_id=model_id,
        expected_revision=revision(),
    )
    check("trim_bottom_ear", result["status"] == "succeeded", result.get("message"))

    # 6. Lug profile on both ears
    _, native, result = job(
        "lug_profile",
        [
            {
                "op": "sketch",
                "label": "p10_lug_sk",
                "plane": "XZ",
                "dimensioning": "coordinates",
                "entities": lug_outline_entities(0.5),
            },
            {
                "op": "extrude",
                "label": "p10_lug_cut",
                "sketch": "p10_lug_sk",
                "mode": "cut",
                "both_sides": True,
                "depth": 20.0,
            },
        ],
        model_type="sheetmetal",
        model_id=model_id,
        expected_revision=revision(),
    )
    check("lug_profile", result["status"] == "succeeded", result.get("message"))

    # 7. R1 rounds on the base notch vertical edges
    edges = (native.get("inspection") or {}).get("edges") or []
    verticals = vertical_plate_edges(edges)
    round_refs = [{"edge": {"kind": "edge", "id": e["id"]}} for e in verticals]
    report["round_edge_count"] = len(round_refs)
    print(
        f"  [rounds] {len(round_refs)} plate vertical edges: "
        f"{[(round((e['start'][0] + e['end'][0]) / 2, 3), round(e['start'][1], 3)) for e in verticals]}"
    )
    if round_refs:
        _, native, result = job(
            "rounds",
            [{"op": "round", "label": "p10_r1", "size": 1.0, "references": round_refs}],
            model_type="sheetmetal",
            model_id=model_id,
            expected_revision=revision(),
        )
        check("rounds", result["status"] == "succeeded", result.get("message"))

    # 8. Base holes: D25 + 2 x D5
    _, native, result = job(
        "base_holes",
        [
            {
                "op": "sketch",
                "label": "p10_base_holes_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "circle",
                        "name": "center",
                        "center": [0.0, 0.0],
                        "radius": CENTER_HOLE_R,
                    },
                    *[
                        {
                            "type": "circle",
                            "name": f"side_{i}",
                            "center": [x, BEND_Y],
                            "radius": SIDE_HOLE_R,
                        }
                        for i, x in enumerate(SIDE_HOLE_XY)
                    ],
                ],
            },
            {
                "op": "extrude",
                "label": "p10_base_holes",
                "sketch": "p10_base_holes_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
        model_type="sheetmetal",
        model_id=model_id,
        expected_revision=revision(),
    )
    check("base_holes", result["status"] == "succeeded", result.get("message"))

    # 9. D6.5 pin hole through both ears
    _, native, result = job(
        "pin_hole",
        [
            {
                "op": "sketch",
                "label": "p10_pin_sk",
                "plane": "XZ",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "circle",
                        "name": "pin",
                        "center": [0.0, LUG_CZ],
                        "radius": PIN_HOLE_R,
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "p10_pin",
                "sketch": "p10_pin_sk",
                "mode": "cut",
                "both_sides": True,
                "depth": 20.0,
            },
        ],
        model_type="sheetmetal",
        model_id=model_id,
        expected_revision=revision(),
    )
    check("pin_hole", result["status"] == "succeeded", result.get("message"))

    insp = native.get("inspection") or {}
    box = insp.get("bounding_box_mm") or {}
    volume = insp.get("volume_mm3")
    area = insp.get("total_surface_area_mm2")
    report["final"] = {
        "model_id": model_id,
        "volume_mm3": volume,
        "area_mm2": area,
        "bounding_box_mm": box,
        "saved": native.get("saved_file_reloaded_and_verified"),
    }
    print(f"\n[FINAL] box={box}")
    print(f"  vol={volume} area={area} saved={native.get('saved_file_reloaded_and_verified')}")
    if isinstance(box, dict):
        check(
            "bbox_X",
            abs(box["min"][0] + HALF_X) <= 0.002 and abs(box["max"][0] - HALF_X) <= 0.002,
            box,
        )
        check(
            "bbox_Y",
            abs(box["min"][1] + HALF_Y) <= 0.002 and abs(box["max"][1] - HALF_Y) <= 0.002,
            box,
        )
        check("bbox_Z_min", abs(box["min"][2] + THICK) <= 0.002, box)
        check("bbox_Z_max", abs(box["max"][2] - TIP_Z) <= 0.01, box)
    check(
        "saved_and_reloaded",
        native.get("saved_file_reloaded_and_verified") is True,
        native.get("saved_file_reloaded_and_verified"),
    )
    if isinstance(volume, (int, float)):
        # TXT 3421.89 includes the 5.5 x 6.35 x 2 hybrid root that sheetmetal
        # cannot carry; the expected one-sheet volume is about 3352 mm3.
        check(
            "volume_mm3",
            abs(volume - 3352.0) <= 0.02 * 3352.0,
            {"actual": volume, "expected_about": 3352.0, "txt": 3421.89},
        )
    report["passed"] = not failures
    return _finish(report, report_dir)


def _finish(report: dict, report_dir: Path) -> dict:
    report["failures"] = [c["name"] for c in report["checks"] if not c["passed"]]
    report["passed"] = not report["failures"]
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / "report.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Report: {path}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="stop after the two flanges")
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    report_dir = ROOT / "build" / "feat119_p10_v5" / run_id
    report = run(report_dir, probe=parser.parse_args().probe)
    print(
        json.dumps(
            {"passed": report.get("passed"), "failures": report.get("failures")}, ensure_ascii=False
        )
    )
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
