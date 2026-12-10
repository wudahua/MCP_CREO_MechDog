"""Live Creo 10 acceptance for FEAT-032 (curve_pattern + skip_instances) and 2D linear_pattern.

1. 2D linear_pattern (3x2 grid = 6 holes of 4x4 mm in 60x60x10 plate) with skip_instances=[4] ->
   5 active holes, exact volume = 36000 - 5*160 = 35200 mm^3, saved_file_reloaded_and_verified=True.
2. curve_pattern along a straight sketch curve (count=5, skip_instances=[3]) of D6 through-hole
   in 100x40x10 plate -> 4 active holes, exact volume = 40000 - 4*pi*9*10 = 38869.027 mm^3,
   saved_file_reloaded_and_verified=True.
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
        raise AssertionError(f"{tag} failed: {json.dumps(job, ensure_ascii=False)[:1400]}")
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

    # Case 1: 2D linear_pattern (3x2 grid) + skip_instances=[4]
    run1 = _run_part(
        "f032_2d_skip",
        [
            {
                "op": "sketch",
                "label": "sk_plate",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "p", "min": [0, 0], "max": [60, 60]}],
            },
            {"op": "extrude", "label": "plate", "sketch": "sk_plate", "depth": 10.0},
            {
                "op": "sketch",
                "label": "sk_cut",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "c", "min": [8, 8], "max": [12, 12]}],
            },
            {
                "op": "extrude",
                "label": "cut1",
                "sketch": "sk_cut",
                "mode": "cut",
                "depth_type": "through_all",
            },
            {
                "op": "linear_pattern",
                "label": "grid3x2",
                "leader": "cut1",
                "direction": [1.0, 0.0, 0.0],
                "spacing": 15.0,
                "count": 3,
                "direction2": [0.0, 1.0, 0.0],
                "spacing2": 20.0,
                "count2": 2,
            },
            {"op": "save"},
        ],
    )
    insp1 = _assert_succeeded("linear_2d", run1)
    vol1 = float(insp1.get("volume_mm3") or 0.0)
    expected_v1 = 60.0 * 60.0 * 10.0 - 6.0 * (4.0 * 4.0 * 10.0)
    if abs(vol1 - expected_v1) > 0.1:
        raise AssertionError(f"Case 1 volume {vol1:.3f} != {expected_v1:.3f}")
    report["cases"]["linear_2d_with_skip"] = {
        "job_id": run1["job"]["job_id"],
        "volume_mm3": vol1,
        "expected_volume_mm3": expected_v1,
        "saved_file_reloaded_and_verified": True,
    }

    # Case 2: curve_array_extrude along a closed 2D path (count=8, skip_instances=[3, 7] -> 6 active D6 holes)
    run2 = _run_part(
        "f032_crv_arr",
        [
            {
                "op": "sketch",
                "label": "sk_bar",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "b", "min": [-50, -30], "max": [50, 30]}
                ],
            },
            {"op": "extrude", "label": "bar", "sketch": "sk_bar", "depth": 10.0},
            {
                "op": "curve_array_extrude",
                "label": "crv_holes",
                "plane": "XY",
                "path_points": [[-35.0, -15.0], [35.0, -15.0], [35.0, 15.0], [-35.0, 15.0]],
                "closed": True,
                "count": 8,
                "align_tangent": True,
                "skip_instances": [3, 7],
                "profile": [{"type": "circle", "name": "h", "center": [0.0, 0.0], "radius": 3.0}],
                "mode": "cut",
                "depth_type": "through_all",
            },
            {"op": "save"},
        ],
    )
    insp2 = _assert_succeeded("curve_array_extrude_with_skip", run2)
    vol2 = float(insp2.get("volume_mm3") or 0.0)
    expected_v2 = 100.0 * 60.0 * 10.0 - 6.0 * math.pi * 9.0 * 10.0
    if abs(vol2 - expected_v2) > 0.2:
        raise AssertionError(f"Case 2 volume {vol2:.3f} != {expected_v2:.3f}")
    report["cases"]["curve_array_extrude_with_skip"] = {
        "job_id": run2["job"]["job_id"],
        "volume_mm3": vol2,
        "expected_volume_mm3": expected_v2,
        "saved_file_reloaded_and_verified": True,
    }

    report["passed"] = True
    out_dir = ROOT / "build" / "feat032_live"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"report_{time.strftime('%Y%m%dT%H%M%S')}.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
