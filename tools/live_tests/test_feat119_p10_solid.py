"""P10 hinge bracket built as a solid hybrid from TXT v1.7 data.

Why not sheetmetal: see docs/validation/2026-12-05_CREO_10.0.0.0_*.md.
  * sheetmetal_flange(90) on the notch floor deletes the adjacent base side
    bars and pulls the sheet edge 2.5 mm inward (probe 2026-12-05);
  * sheetmetal_bend on the 20 mm bend line regenerates only when a large
    closed relief (P08 crescent) exists; with the TXT outline it stays
    unregenerated;
  * a solid boss cannot be fused into a sheetmetal body (FEAT-119 5.2).

The solid keeps the TXT folded geometry: base outline with the 4 lower
notches + middle tab + upper side bars, two 90 deg R0.5 folds, R6.35 lug
heads at Z=20.644, D6.5 pin hole, D25 + 2xD5 base holes and the 5.5 x 6.35 x 2
backfill boss on the -Y side.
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

HALF_X = 22.325
HALF_Y = 20.5
THICK = 2.0
BEND_Y = 14.15
BEND_R = 0.5
EAR_IN_Y = 14.65  # +Y ear inner face (bend inside the line)
EAR_OUT_Y = 16.65
TIP_Z = 26.994
LUG_R = 6.35
LUG_CZ = 20.644
CHORD_Z = 21.639
TAPER_ROOT_HALF = 10.0
TAPER_TIP_HALF = 6.272
PIN_R = 3.25
CENTER_R = 12.5
SIDE_R = 2.5

BASE_POLY = [
    [-22.325, 20.5],
    [-12.5, 20.5],
    [-12.5, 14.15],
    [12.5, 14.15],
    [12.5, 20.5],
    [22.325, 20.5],
    [22.325, -14.15],
    [17.75, -14.15],
    [17.75, -20.5],
    [12.75, -20.5],
    [12.75, -14.15],
    [2.75, -14.15],
    [2.75, -20.5],
    [-2.75, -20.5],
    [-2.75, -14.15],
    [-12.75, -14.15],
    [-12.75, -20.5],
    [-17.75, -20.5],
    [-17.75, -14.15],
    [-22.325, -14.15],
]


def ear_profile() -> list[dict]:
    return [
        {
            "type": "line",
            "name": "ear_bottom",
            "start": [-TAPER_ROOT_HALF, 0.5],
            "end": [TAPER_ROOT_HALF, 0.5],
        },
        {
            "type": "line",
            "name": "ear_r",
            "start": [TAPER_ROOT_HALF, 0.5],
            "end": [TAPER_TIP_HALF, CHORD_Z],
        },
        {
            "type": "arc",
            "name": "ear_head",
            "three_points": [[TAPER_TIP_HALF, CHORD_Z], [0.0, TIP_Z], [-TAPER_TIP_HALF, CHORD_Z]],
        },
        {
            "type": "line",
            "name": "ear_l",
            "start": [-TAPER_TIP_HALF, CHORD_Z],
            "end": [-TAPER_ROOT_HALF, 0.5],
        },
    ]


def bend_profile(sign: int) -> list[dict]:
    """Quarter-annulus cross-section in the YZ plane for the +Y (sign=1) fold."""
    tag = "p" if sign > 0 else "m"
    c, r_in, r_out = sign * BEND_Y, BEND_R, BEND_R + THICK
    lo = c + sign * r_in  # inner tangent at Z=0.5
    hi = c + sign * r_out  # outer face at Y=16.65
    mid_in = c + sign * r_in * math.cos(math.pi / 4)
    mid_out = c + sign * r_out * math.cos(math.pi / 4)
    zin = 0.5 - r_in * math.sin(math.pi / 4)
    zout = 0.5 - r_out * math.sin(math.pi / 4)
    return [
        {
            "type": "arc",
            "name": f"bend_in_{tag}",
            "three_points": [[lo, 0.5], [mid_in, zin], [c, 0.0]],
        },
        {"type": "line", "name": f"bend_rad_in_{tag}", "start": [c, 0.0], "end": [c, -THICK]},
        {
            "type": "arc",
            "name": f"bend_out_{tag}",
            "three_points": [[c, -THICK], [mid_out, zout], [hi, 0.5]],
        },
        {"type": "line", "name": f"bend_top_{tag}", "start": [hi, 0.5], "end": [lo, 0.5]},
    ]


def run(report_dir: Path) -> dict:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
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
        insp = native.get("inspection") or {}
        box = insp.get("bounding_box_mm") or {}
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "status": result["status"],
            "message": result.get("message"),
            "volume_mm3": insp.get("volume_mm3"),
            "box": box,
        }
        print(
            f"  {key}: {result['status']} vol={insp.get('volume_mm3')} "
            f"z={box.get('min', [None, None, None])[2]}..{box.get('max', [None, None, None])[2]}"
        )
        if result["status"] != "succeeded":
            print(f"    {result.get('message')}")
            failures.append(key)
        return created, native, result

    model_id: str | None = None

    def revision() -> int:
        return int(general.model_info(model_id)["revision"])

    # 1. Flat base outline (TXT plate minus both arm roots)
    created, native, result = job(
        "base",
        [
            {
                "op": "sketch",
                "label": "p10s_base_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "polyline", "name": "outline", "points": BASE_POLY, "closed": True}
                ],
            },
            {
                "op": "extrude",
                "label": "p10s_base",
                "sketch": "p10s_base_sk",
                "depth": THICK,
                "direction": "negative",
            },
        ],
        model_name=f"p10solid_{uuid.uuid4().hex[:6]}",
        model_type="part",
    )
    model_id = created["model_id"]
    if failures:
        report["passed"] = False
        return _finish(report, report_dir)

    # 2. +Y fold sector and ear
    job(
        "bend_plus",
        [
            {
                "op": "sketch",
                "label": "p10s_bp_sk",
                "plane": "YZ",
                "dimensioning": "coordinates",
                "entities": bend_profile(1),
            },
            {
                "op": "extrude",
                "label": "p10s_bend_p",
                "sketch": "p10s_bp_sk",
                "both_sides": True,
                "depth": 2 * TAPER_ROOT_HALF,
            },
        ],
        model_type="part",
        model_id=model_id,
        expected_revision=revision(),
    )
    job(
        "ear_plus",
        [
            {
                "op": "sketch",
                "label": "p10s_ep_sk",
                "plane": "XZ",
                "offset": EAR_IN_Y,
                "dimensioning": "autodim",
                "geometry_tolerance_mm": 0.2,
                "entities": ear_profile(),
            },
            {
                "op": "extrude",
                "label": "p10s_ear_p",
                "sketch": "p10s_ep_sk",
                "depth": THICK,
                "direction": "negative",
            },
        ],
        model_type="part",
        model_id=model_id,
        expected_revision=revision(),
    )

    # 3. -Y fold sector and ear
    job(
        "bend_minus",
        [
            {
                "op": "sketch",
                "label": "p10s_bm_sk",
                "plane": "YZ",
                "dimensioning": "coordinates",
                "entities": bend_profile(-1),
            },
            {
                "op": "extrude",
                "label": "p10s_bend_m",
                "sketch": "p10s_bm_sk",
                "both_sides": True,
                "depth": 2 * TAPER_ROOT_HALF,
            },
        ],
        model_type="part",
        model_id=model_id,
        expected_revision=revision(),
    )
    job(
        "ear_minus",
        [
            {
                "op": "sketch",
                "label": "p10s_em_sk",
                "plane": "XZ",
                "offset": -EAR_OUT_Y,
                "dimensioning": "autodim",
                "geometry_tolerance_mm": 0.2,
                "entities": ear_profile(),
            },
            {
                "op": "extrude",
                "label": "p10s_ear_m",
                "sketch": "p10s_em_sk",
                "depth": THICK,
                "direction": "negative",
            },
        ],
        model_type="part",
        model_id=model_id,
        expected_revision=revision(),
    )

    # 4. Backfill boss on the -Y tab (TXT sketch 12)
    job(
        "backfill",
        [
            {
                "op": "sketch",
                "label": "p10s_fill_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "fill",
                        "min": [-2.75, -20.5],
                        "max": [2.75, -BEND_Y],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p10s_fill",
                "sketch": "p10s_fill_sk",
                "depth": THICK,
                "direction": "positive",
            },
        ],
        model_type="part",
        model_id=model_id,
        expected_revision=revision(),
    )

    # 5. R1 rounds on the base notch vertical edges
    info = general.inspect_model(model_id, detail="full", section="edges", limit=200)
    edges = ((info.get("data") or {}).get("edges")) or []
    notch_x = {2.75, 12.75, 17.75, 12.5}
    refs = []
    for edge in edges:
        start, end = edge.get("start"), edge.get("end")
        if not (isinstance(start, list) and isinstance(end, list)):
            continue
        if abs(start[0] - end[0]) > 1e-3 or abs(start[1] - end[1]) > 1e-3:
            continue
        zmin, zmax = sorted([start[2], end[2]])
        if zmin > -2.05 and zmax < 0.05 and abs(abs(zmax - zmin) - THICK) < 0.05:
            if round(abs(start[0]), 3) in notch_x and abs(start[1]) <= HALF_Y + 0.01:
                refs.append({"edge": {"kind": "edge", "id": edge["id"]}})
    report["round_edge_count"] = len(refs)
    print(f"  [rounds] {len(refs)} notch vertical edges")
    if refs:
        job(
            "rounds",
            [{"op": "round", "label": "p10s_r1", "size": 1.0, "references": refs}],
            model_type="part",
            model_id=model_id,
            expected_revision=revision(),
        )

    # 6. Base holes and pin hole
    job(
        "base_holes",
        [
            {
                "op": "sketch",
                "label": "p10s_holes_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "circle", "name": "center", "center": [0.0, 0.0], "radius": CENTER_R},
                    {
                        "type": "circle",
                        "name": "side_p",
                        "center": [17.5, BEND_Y],
                        "radius": SIDE_R,
                    },
                    {
                        "type": "circle",
                        "name": "side_m",
                        "center": [-17.5, BEND_Y],
                        "radius": SIDE_R,
                    },
                ],
            },
            {
                "op": "extrude",
                "label": "p10s_holes",
                "sketch": "p10s_holes_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
        model_type="part",
        model_id=model_id,
        expected_revision=revision(),
    )
    _, native, result = job(
        "pin_hole",
        [
            {
                "op": "sketch",
                "label": "p10s_pin_sk",
                "plane": "XZ",
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "circle", "name": "pin", "center": [0.0, LUG_CZ], "radius": PIN_R}
                ],
            },
            {
                "op": "extrude",
                "label": "p10s_pin",
                "sketch": "p10s_pin_sk",
                "mode": "cut",
                "both_sides": True,
                "depth": 40.0,
            },
        ],
        model_type="part",
        model_id=model_id,
        expected_revision=revision(),
    )

    insp = native.get("inspection") or {}
    box = insp.get("bounding_box_mm") or {}
    volume = insp.get("volume_mm3")
    area = insp.get("total_surface_area_mm2")
    bodies = insp.get("solid_body_count")
    report["final"] = {
        "model_id": model_id,
        "volume_mm3": volume,
        "area_mm2": area,
        "bounding_box_mm": box,
        "solid_body_count": bodies,
        "saved": native.get("saved_file_reloaded_and_verified"),
    }
    print(f"\n[FINAL] box={box} vol={volume} area={area} bodies={bodies}")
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
        check("bbox_Z_max", abs(box["max"][2] - TIP_Z) <= 0.06, box)
    check(
        "saved_and_reloaded",
        native.get("saved_file_reloaded_and_verified") is True,
        native.get("saved_file_reloaded_and_verified"),
    )
    if isinstance(bodies, int):
        check("single_solid_body", bodies == 1, bodies)
    if isinstance(volume, (int, float)):
        check(
            "volume_within_5pct",
            abs(volume - 3421.89) <= 0.05 * 3421.89,
            {"actual": volume, "txt": 3421.89},
        )
    if isinstance(area, (int, float)):
        check(
            "area_within_5pct",
            abs(area - 4363.01) <= 0.05 * 4363.01,
            {"actual": area, "txt": 4363.01},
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
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    report = run(ROOT / "build" / "feat119_p10_solid" / run_id)
    print(
        json.dumps(
            {"passed": report.get("passed"), "failures": report.get("failures")}, ensure_ascii=False
        )
    )
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
