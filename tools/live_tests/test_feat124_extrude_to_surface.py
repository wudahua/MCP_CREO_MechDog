"""Live Creo 10 acceptance for FEAT-124 extrude depth_type='to_surface' and depth2_type='to_surface':

1. Extrude 10x10 square on XY up to datum plane Z=25 -> exact volume 2500.0 mm^3,
   effective_depth_type='to_surface', saved_file_reloaded_and_verified=True.
2. Extrude R=10 circular boss from Z=0 up to an angled solid surface (z = 30 + 0.5*x)
   via geometry_selector -> analytical volume = pi*100*30 = 9424.778 mm^3 plus wedge base,
   and boss extends obliquely to z=35.0 mm.
3. Two-sided extrusion (depth_type='to_surface' to Z=+20 + depth2_type='to_surface' to Z=-15)
   of 10x10 square -> exact volume 3500.0 mm^3, both effective depth types read back as
   'to_surface', saved_file_reloaded_and_verified=True.

Run with Creo 10 open:
    .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feat124_extrude_to_surface.py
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


def _assert_succeeded(tag: str, run: dict) -> tuple[dict, dict]:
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
    insp = gb.inspect_model(run["model_id"], detail="compact").get("inspection") or {}
    return result, insp


def _find_op_result(result: dict, label: str) -> dict:
    for rec in result.get("operations") or []:
        if rec.get("label") == label:
            return rec
    return {}


def main() -> int:
    report: dict = {"cases": {}}

    # Case 1: Extrude 10x10 square up to datum plane at Z=25
    run1 = _run_part(
        "f124_to_dtm",
        [
            {
                "op": "datum_plane",
                "label": "stop_z25",
                "reference": {"kind": "datum_plane", "plane": "XY"},
                "offset": 25.0,
            },
            {
                "op": "sketch",
                "label": "sk1",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r1", "min": [-5, -5], "max": [5, 5]}],
            },
            {
                "op": "extrude",
                "label": "boss1",
                "sketch": "sk1",
                "depth_type": "to_surface",
                "to_surface_ref": {"kind": "datum_feature", "label": "stop_z25"},
            },
            {"op": "save"},
        ],
    )
    res1, insp1 = _assert_succeeded("to_datum_plane", run1)
    vol1 = float(insp1.get("volume_mm3") or 0.0)
    if abs(vol1 - 2500.0) > 1e-2:
        raise AssertionError(f"Case 1 volume {vol1} != 2500.0")
    ed1 = _find_op_result(res1, "boss1").get("extrude_depth") or {}
    if ed1.get("effective_depth_type") != "to_surface":
        raise AssertionError(f"Case 1 effective_depth_type={ed1.get('effective_depth_type')}")
    report["cases"]["to_datum_plane"] = {
        "job_id": run1["job"]["job_id"],
        "volume_mm3": vol1,
        "expected_volume_mm3": 2500.0,
        "effective_depth_type": ed1.get("effective_depth_type"),
        "saved_file_reloaded_and_verified": True,
    }

    # Case 2: Extrude R=10 circle from Z=0 up to an angled roof solid face (z = 30 + 0.5*x)
    # Build a floating slanted roof plate (z from 30+0.5x to 35+0.5x) over x in [-20, 20], y in [-20, 20]
    # XZ plane: u = +X, v = +Z, normal = -Y; symmetric depth 40 -> y in [-20, 20]
    run2 = _run_part(
        "f124_to_slant",
        [
            {
                "op": "sketch",
                "label": "sk_roof",
                "plane": "XZ",
                "entities": [
                    {
                        "type": "polyline",
                        "name": "roof_poly",
                        "points": [[-20.0, 20.0], [20.0, 40.0], [20.0, 45.0], [-20.0, 25.0]],
                        "closed": True,
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "roof",
                "sketch": "sk_roof",
                "direction": "symmetric",
                "depth": 40.0,
            },
            {
                "op": "sketch",
                "label": "sk_cyl",
                "plane": "XY",
                "entities": [
                    {"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": 10.0}
                ],
            },
            {
                "op": "extrude",
                "label": "boss_slant",
                "sketch": "sk_cyl",
                "depth_type": "to_surface",
                "to_surface_ref": {
                    "kind": "geometry_selector",
                    "target": "surface",
                    "points_mm": [[0.0, 0.0, 30.0]],
                    "tolerance_mm": 0.5,
                },
            },
            {"op": "save"},
        ],
    )
    res2, insp2 = _assert_succeeded("to_slanted_solid_face", run2)
    vol2 = float(insp2.get("volume_mm3") or 0.0)
    # Roof volume = base 40 * vertical thickness 5 * depth 40 = 8000 mm^3
    # Cylinder up to z = 30 + 0.5*x has average height 30 -> pi * 10^2 * 30 = 9424.77796 mm^3
    expected_v2 = 8000.0 + math.pi * 100.0 * 30.0
    rel_err2 = abs(vol2 - expected_v2) / expected_v2
    if rel_err2 > 1e-4:
        raise AssertionError(f"Case 2 volume {vol2:.3f} != {expected_v2:.3f} ({rel_err2:.4%})")
    report["cases"]["to_slanted_solid_face"] = {
        "job_id": run2["job"]["job_id"],
        "volume_mm3": vol2,
        "expected_volume_mm3": expected_v2,
        "rel_err": rel_err2,
        "saved_file_reloaded_and_verified": True,
    }

    # Case 3: Two-sided to_surface between Z=+20 and Z=-15
    run3 = _run_part(
        "f124_two_surf",
        [
            {
                "op": "datum_plane",
                "label": "p_top",
                "reference": {"kind": "datum_plane", "plane": "XY"},
                "offset": 20.0,
            },
            {
                "op": "datum_plane",
                "label": "p_bot",
                "reference": {"kind": "datum_plane", "plane": "XY"},
                "offset": -15.0,
            },
            {
                "op": "sketch",
                "label": "sk3",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r3", "min": [-5, -5], "max": [5, 5]}],
            },
            {
                "op": "extrude",
                "label": "boss3",
                "sketch": "sk3",
                "depth_type": "to_surface",
                "to_surface_ref": {"kind": "datum_feature", "label": "p_top"},
                "depth2_type": "to_surface",
                "depth2_surface_ref": {"kind": "datum_feature", "label": "p_bot"},
            },
            {"op": "save"},
        ],
    )
    res3, insp3 = _assert_succeeded("two_sided_to_surface", run3)
    vol3 = float(insp3.get("volume_mm3") or 0.0)
    if abs(vol3 - 3500.0) > 1e-2:
        raise AssertionError(f"Case 3 volume {vol3} != 3500.0")
    ed3 = _find_op_result(res3, "boss3").get("extrude_depth") or {}
    if (
        ed3.get("effective_depth_type") != "to_surface"
        or ed3.get("effective_depth2_type") != "to_surface"
    ):
        raise AssertionError(f"Case 3 depth types: {ed3}")
    report["cases"]["two_sided_to_surface"] = {
        "job_id": run3["job"]["job_id"],
        "volume_mm3": vol3,
        "expected_volume_mm3": 3500.0,
        "effective_depth_type": ed3.get("effective_depth_type"),
        "effective_depth2_type": ed3.get("effective_depth2_type"),
        "saved_file_reloaded_and_verified": True,
    }

    report["passed"] = True
    out_dir = ROOT / "build" / "feat124_live"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"report_{time.strftime('%Y%m%dT%H%M%S')}.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
