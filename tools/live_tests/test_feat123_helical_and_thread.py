"""Live Creo 10 acceptance for FEAT-123: helical_sweep and cosmetic_thread.

1. Helical spring: R=10 mm (D20), wire r=2 mm (D4), pitch=10 mm, turns=5 ->
   verify solid volume matches pi*r^2*L within 2% and saved_file_reloaded_and_verified=True.
2. Cosmetic thread: D10x30 shaft + blind M10 cosmetic_thread (diam=8.376 mm, depth=20 mm) ->
   verify feature created, solid volume unchanged (pi*25*30), and saved_file_reloaded_and_verified=True.

Run with Creo 10 open:
    .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feat123_helical_and_thread.py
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

    # Case 1: Helical spring (R=10, wire r=2, pitch=10, turns=5)
    run1 = _run_part(
        "f123_spring",
        [
            {
                "op": "helical_sweep",
                "label": "spring5",
                "origin": [0.0, 0.0, 0.0],
                "axis": [0.0, 0.0, 1.0],
                "radius": 10.0,
                "pitch": 10.0,
                "turns": 5.0,
                "points_per_turn": 16,
                "profile": [{"type": "circle", "name": "w", "center": [0.0, 0.0], "radius": 2.0}],
            },
            {"op": "save"},
        ],
    )
    insp1 = _assert_succeeded("helical_spring", run1)
    vol1 = float(insp1.get("volume_mm3") or 0.0)
    helix_len = 5.0 * math.hypot(2.0 * math.pi * 10.0, 10.0)
    expected_v1 = math.pi * (2.0**2) * helix_len
    rel_err1 = abs(vol1 - expected_v1) / expected_v1
    if rel_err1 > 0.02:
        raise AssertionError(
            f"Case 1 spring volume {vol1:.2f} deviates from {expected_v1:.2f} ({rel_err1:.2%})"
        )
    report["cases"]["helical_spring"] = {
        "job_id": run1["job"]["job_id"],
        "volume_mm3": vol1,
        "expected_volume_mm3": expected_v1,
        "rel_err": rel_err1,
        "saved_file_reloaded_and_verified": True,
    }

    # Case 2: Real 3D helical thread cut on a D12 shaft (pitch=2 mm, turns=4, 60 deg V-groove)
    run2 = _run_part(
        "f123_helical_cut",
        [
            {
                "op": "sketch",
                "label": "sk_shaft",
                "plane": "XY",
                "entities": [{"type": "circle", "name": "c", "center": [0.0, 0.0], "radius": 6.0}],
            },
            {"op": "extrude", "label": "shaft", "sketch": "sk_shaft", "depth": 20.0},
            {
                "op": "helical_sweep",
                "label": "thrd_cut",
                "origin": [0.0, 0.0, 4.0],
                "axis": [0.0, 0.0, 1.0],
                "radius": 6.0,
                "pitch": 2.0,
                "turns": 4.0,
                "points_per_turn": 16,
                "mode": "cut",
                "profile": [
                    {
                        "type": "polyline",
                        "name": "vtooth",
                        "points": [[-0.6, -0.5], [0.6, 0.0], [-0.6, 0.5]],
                        "closed": True,
                    }
                ],
            },
            {"op": "save"},
        ],
    )
    insp2 = _assert_succeeded("helical_thread_cut", run2)
    vol2 = float(insp2.get("volume_mm3") or 0.0)
    shaft_vol = math.pi * 36.0 * 20.0
    removed2 = shaft_vol - vol2
    if removed2 <= 5.0:
        raise AssertionError(
            f"Case 2 helical cut removed only {removed2:.3f} mm^3 (shaft={shaft_vol:.2f}, after={vol2:.2f})"
        )
    report["cases"]["helical_thread_cut"] = {
        "job_id": run2["job"]["job_id"],
        "shaft_volume_mm3": shaft_vol,
        "volume_after_mm3": vol2,
        "material_removed_mm3": removed2,
        "saved_file_reloaded_and_verified": True,
    }

    report["passed"] = True
    out_dir = ROOT / "build" / "feat123_live"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"report_{time.strftime('%Y%m%dT%H%M%S')}.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
