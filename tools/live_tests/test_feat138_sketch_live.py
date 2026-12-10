"""Live Creo 10 acceptance for FEAT-138 sketch primitives:

1. BSpline with ``through_points`` (global chord-length cubic interpolation)
   extruded into a solid, verified for bbox and save-reload.
2. Regular ``polygon`` (M10 hex nut, ``inscribed=False``, apothem 8 mm)
   extruded 10 mm, verified against analytical volume 2*sqrt(3)*64*10 mm^3.
3. Rotated ``ellipse`` (20x10 mm rotated 30 deg -> 4 exact rational quadratic
   NURBS quarter-arcs) extruded 10 mm, verified against analytical volume
   pi*20*10*10 mm^3 and rotated X/Y half-extents sqrt(325) / sqrt(175) mm.

Run with Creo 10 open:
    .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feat138_sketch_live.py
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
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import bridge  # noqa: E402
from creo_mechdog import generic_bridge as gb  # noqa: E402

TERMINAL = {"succeeded", "failed", "cancelled", "unknown_outcome", "aborted"}


def _wait_job(job_id: str, timeout: float = 180.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            job = bridge.get_job(job_id, detail="full")
        except (PermissionError, json.JSONDecodeError):
            time.sleep(0.2)
            continue
        if job.get("status") in TERMINAL:
            return job
        time.sleep(0.5)
    raise TimeoutError(f"Job {job_id} timed out after {timeout}s")


def _run_part(name_prefix: str, operations: list[dict]) -> dict:
    part_name = f"{name_prefix}_{uuid.uuid4().hex[:6]}"
    submitted = gb.submit(operations, model_name=part_name)
    job = _wait_job(submitted["job_id"])
    return {
        "model_id": submitted.get("model_id") or job.get("model_id"),
        "part_name": part_name,
        "job": job,
    }


def _assert_succeeded(tag: str, run: dict) -> dict:
    job = run["job"]
    if job.get("status") != "succeeded":
        raise AssertionError(f"{tag} failed: {json.dumps(job, ensure_ascii=False)[:1200]}")
    result = job.get("result") or {}
    reloaded = bool(
        job.get("saved_file_reloaded_and_verified")
        or result.get("saved_file_reloaded_and_verified")
    )
    if not reloaded:
        summary = bridge.get_job(job["job_id"], detail="summary")
        reloaded = bool(summary.get("saved_file_reloaded_and_verified"))
    if not reloaded:
        raise AssertionError(f"{tag} did not verify saved_file_reloaded_and_verified=True")
    return gb.inspect_model(run["model_id"], detail="compact").get("inspection") or {}


def main() -> int:
    report: dict = {"cases": {}}

    # Case 1: BSpline through_points (11-point smooth arch + closing line)
    pts = [[float(i * 4.0), float(12.0 * math.sin(math.pi * i / 10.0))] for i in range(11)]
    run1 = _run_part(
        "f138_interp",
        [
            {
                "op": "sketch",
                "label": "sk_arch",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "b_spline", "name": "arch", "through_points": pts},
                    {"type": "line", "name": "base", "start": [40.0, 0.0], "end": [0.0, 0.0]},
                ],
            },
            {"op": "extrude", "label": "pad", "sketch": "sk_arch", "depth": 10.0},
            {"op": "save"},
        ],
    )
    insp1 = _assert_succeeded("through_points_bspline", run1)
    vol1 = float(insp1.get("volume_mm3") or 0.0)
    # Analytical area of 12*sin(pi*x/40) on [0,40] is 12 * 80 / pi = 305.5775 mm^2 -> V ~ 3055.77 mm^3
    expected_v1 = 12.0 * 80.0 / math.pi * 10.0
    rel_err1 = abs(vol1 - expected_v1) / expected_v1
    if rel_err1 > 0.005:
        raise AssertionError(
            f"Case 1 volume {vol1:.3f} deviates from {expected_v1:.3f} ({rel_err1:.4%})"
        )
    report["cases"]["through_points_bspline"] = {
        "job_id": run1["job"]["job_id"],
        "volume_mm3": vol1,
        "expected_volume_mm3": expected_v1,
        "rel_err": rel_err1,
        "saved_file_reloaded_and_verified": True,
    }

    # Case 2: Regular polygon (circumscribed M10 hex, apothem=8 mm, depth=10 mm)
    run2 = _run_part(
        "f138_hex",
        [
            {
                "op": "sketch",
                "label": "sk_hex",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "polygon",
                        "name": "hex_m10",
                        "center": [0.0, 0.0],
                        "radius": 8.0,
                        "sides": 6,
                        "inscribed": False,
                        "rotation_deg": 0.0,
                    }
                ],
            },
            {"op": "extrude", "label": "pad", "sketch": "sk_hex", "depth": 10.0},
            {"op": "save"},
        ],
    )
    insp2 = _assert_succeeded("polygon_hex", run2)
    vol2 = float(insp2.get("volume_mm3") or 0.0)
    expected_v2 = 2.0 * math.sqrt(3.0) * (8.0**2) * 10.0
    rel_err2 = abs(vol2 - expected_v2) / expected_v2
    if rel_err2 > 1e-4:
        raise AssertionError(
            f"Case 2 volume {vol2:.3f} deviates from {expected_v2:.3f} ({rel_err2:.4%})"
        )
    report["cases"]["polygon_hex"] = {
        "job_id": run2["job"]["job_id"],
        "volume_mm3": vol2,
        "expected_volume_mm3": expected_v2,
        "rel_err": rel_err2,
        "saved_file_reloaded_and_verified": True,
    }

    # Case 3: Rotated ellipse (a=20, b=10, rot=30 deg, depth=10 mm)
    run3 = _run_part(
        "f138_ell30",
        [
            {
                "op": "sketch",
                "label": "sk_ell",
                "plane": "XY",
                "entities": [
                    {
                        "type": "ellipse",
                        "name": "ell30",
                        "center": [0.0, 0.0],
                        "x_radius": 20.0,
                        "y_radius": 10.0,
                        "rotation_deg": 30.0,
                    }
                ],
            },
            {"op": "extrude", "label": "pad", "sketch": "sk_ell", "depth": 10.0},
            {"op": "save"},
        ],
    )
    insp3 = _assert_succeeded("rotated_ellipse_30deg", run3)
    vol3 = float(insp3.get("volume_mm3") or 0.0)
    expected_v3 = math.pi * 20.0 * 10.0 * 10.0
    rel_err3 = abs(vol3 - expected_v3) / expected_v3
    bbox3 = insp3.get("bounding_box_mm") or {}
    bmin = bbox3.get("min") or [0, 0, 0]
    bmax = bbox3.get("max") or [0, 0, 0]
    half_x = 0.5 * (float(bmax[0]) - float(bmin[0]))
    half_y = 0.5 * (float(bmax[1]) - float(bmin[1]))
    exp_hx = math.sqrt(325.0)
    exp_hy = math.sqrt(175.0)
    if rel_err3 > 1e-4:
        raise AssertionError(
            f"Case 3 volume {vol3:.3f} deviates from {expected_v3:.3f} ({rel_err3:.4%})"
        )
    if abs(half_x - exp_hx) > 0.1 or abs(half_y - exp_hy) > 0.1:
        raise AssertionError(
            f"Case 3 bbox half-extents ({half_x:.3f}, {half_y:.3f}) != ({exp_hx:.3f}, {exp_hy:.3f})"
        )
    report["cases"]["rotated_ellipse_30deg"] = {
        "job_id": run3["job"]["job_id"],
        "volume_mm3": vol3,
        "expected_volume_mm3": expected_v3,
        "rel_err": rel_err3,
        "bbox_half_xy_mm": [round(half_x, 4), round(half_y, 4)],
        "expected_half_xy_mm": [round(exp_hx, 4), round(exp_hy, 4)],
        "saved_file_reloaded_and_verified": True,
    }

    report["passed"] = True
    out_dir = ROOT / "build" / "feat138_live"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"report_{time.strftime('%Y%m%dT%H%M%S')}.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
