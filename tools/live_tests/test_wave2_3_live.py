"""Live Creo 10 acceptance for Wave 2 & Wave 3 capabilities:

1. composite_curve + sweep: 3D L-bend wire (20 mm + R10 90-deg arc + 20 mm) swept with r=2 mm circle.
2. set_material: 10x10x10 mm steel cube (density=7.85 g/cm^3) -> native mass ~ 7.85 g, reload verified.
3. assembly_pattern + check_interference + replace_component:
   - 3x 20x20x20 cubes spaced 15 mm apart -> 2 overlapping pairs, 4000 mm^3 total interference.
   - replace_component moves middle cube to x=100 -> 0 interferences, reload verified.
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
    raise TimeoutError(f"Job {job_id} timed out")


def _assert_ok(tag: str, job: dict, require_reload: bool = True) -> dict:
    if job.get("status") != "succeeded":
        raise AssertionError(f"{tag} failed: {json.dumps(job, ensure_ascii=False)[:1400]}")
    result = job.get("result") or {}
    if require_reload:
        reloaded = bool(
            job.get("saved_file_reloaded_and_verified")
            or result.get("saved_file_reloaded_and_verified")
        )
        if not reloaded:
            summary = bridge.get_job(job["job_id"], detail="summary")
            reloaded = bool(summary.get("saved_file_reloaded_and_verified"))
        if not reloaded:
            raise AssertionError(f"{tag} missing saved_file_reloaded_and_verified=True")
    return result


def main() -> int:
    report: dict = {"cases": {}}

    # Case 1: composite_curve + sweep
    sub1 = gb.submit(
        [
            {
                "op": "composite_curve",
                "label": "bend3d",
                "segments": [
                    {"type": "line", "start": [0, 0, 0], "end": [20, 0, 0]},
                    {
                        "type": "arc",
                        "start": [20, 0, 0],
                        "mid": [20 + 10 * math.sqrt(0.5), 10 - 10 * math.sqrt(0.5), 0],
                        "end": [30, 10, 0],
                    },
                    {"type": "line", "start": [30, 10, 0], "end": [30, 30, 0]},
                ],
            },
            {
                "op": "sweep",
                "label": "wire_bend",
                "trajectory": "bend3d",
                "profile": [{"type": "circle", "name": "c", "center": [0, 0], "radius": 2.0}],
            },
            {"op": "save"},
        ],
        model_name=f"w23_comp_{uuid.uuid4().hex[:6]}",
    )
    job1 = _wait_job(sub1["job_id"])
    _assert_ok("composite_curve_sweep", job1)
    insp1 = gb.inspect_model(sub1["model_id"], detail="compact").get("inspection") or {}
    vol1 = float(insp1.get("volume_mm3") or 0.0)
    expected_v1 = math.pi * 4.0 * (20.0 + 5.0 * math.pi + 20.0)
    if abs(vol1 - expected_v1) / expected_v1 > 0.02:
        raise AssertionError(f"Case 1 vol {vol1:.2f} != {expected_v1:.2f}")
    report["cases"]["composite_curve_sweep"] = {
        "job_id": job1["job_id"],
        "volume_mm3": vol1,
        "expected_volume_mm3": expected_v1,
        "saved_file_reloaded_and_verified": True,
    }

    # Case 2: set_material on 10x10x10 cube (density=7.85 g/cm^3 -> mass=7.85 g)
    sub2 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_cube",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [10, 10]}],
            },
            {"op": "extrude", "label": "cube", "sketch": "sk_cube", "depth": 10.0},
            {"op": "set_material", "name": "STEEL_785", "density_g_cm3": 7.85},
            {"op": "mass_properties"},
            {"op": "save"},
        ],
        model_name=f"w23_mat_{uuid.uuid4().hex[:6]}",
    )
    job2 = _wait_job(sub2["job_id"])
    res2 = _assert_ok("set_material", job2)
    mp_op = next(
        (o for o in (res2.get("operations") or []) if o.get("op") == "mass_properties"), {}
    )
    mass_g = (mp_op.get("mass_properties") or {}).get("mass_g")
    if mass_g is None or abs(float(mass_g) - 7.85) > 0.05:
        raise AssertionError(f"Case 2 native mass_g={mass_g} (expected ~7.85 g), op={mp_op}")
    report["cases"]["set_material"] = {
        "job_id": job2["job_id"],
        "mass_g": mass_g,
        "expected_mass_g": 7.85,
        "saved_file_reloaded_and_verified": True,
    }

    # Case 3: assembly_pattern + check_interference + replace_component
    cube_sub = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_c",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [20, 20]}],
            },
            {"op": "extrude", "label": "c", "sketch": "sk_c", "depth": 20.0},
            {"op": "save"},
        ],
        model_name=f"w23_blk_{uuid.uuid4().hex[:6]}",
    )
    _assert_ok("cube_part", _wait_job(cube_sub["job_id"]))
    cube_id = cube_sub["model_id"]

    asm_sub = gb.submit(
        [
            {
                "op": "assembly_pattern",
                "label": "blk",
                "source_model_id": cube_id,
                "mode": "linear",
                "count": 3,
                "direction": [1, 0, 0],
                "spacing": 15.0,
            },
            {"op": "check_interference"},
            {"op": "save"},
        ],
        model_name=f"w23_asm_{uuid.uuid4().hex[:6]}",
        model_type="assembly",
    )
    asm_job = _wait_job(asm_sub["job_id"])
    asm_res = _assert_ok("assembly_pattern_and_interference", asm_job)
    ci1 = next(
        (o for o in (asm_res.get("operations") or []) if o.get("op") == "check_interference"), {}
    )
    if not ci1.get("has_interference") or ci1.get("interference_count") != 2:
        raise AssertionError(f"Expected 2 interferences, got {ci1}")
    if abs(float(ci1.get("total_interference_volume_mm3", 0.0)) - 4000.0) > 1.0:
        raise AssertionError(f"Expected ~4000 mm^3 interference, got {ci1}")

    asm_id = asm_sub["model_id"]
    rev = int(gb.model_info(asm_id).get("revision") or 0)
    rep_sub = gb.submit(
        [
            {
                "op": "replace_component",
                "component": "blk_2",
                "label": "blk_2_moved",
                "source_model_id": cube_id,
                "translation": [100.0, 0.0, 0.0],
            },
            {"op": "check_interference"},
            {"op": "save"},
        ],
        model_id=asm_id,
        expected_revision=rev,
    )
    rep_job = _wait_job(rep_sub["job_id"])
    rep_res = _assert_ok("replace_component_clears_interference", rep_job)
    ci2 = next(
        (o for o in (rep_res.get("operations") or []) if o.get("op") == "check_interference"), {}
    )
    if ci2.get("has_interference") or ci2.get("interference_count") != 0:
        raise AssertionError(f"Expected 0 interferences after replace, got {ci2}")
    report["cases"]["assembly_pattern_interference_replace"] = {
        "asm_job_id": asm_job["job_id"],
        "replace_job_id": rep_job["job_id"],
        "before_interference_count": ci1.get("interference_count"),
        "before_interference_vol_mm3": ci1.get("total_interference_volume_mm3"),
        "after_interference_count": ci2.get("interference_count"),
        "saved_file_reloaded_and_verified": True,
    }

    report["passed"] = True
    out_dir = ROOT / "build" / "wave2_3_live"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"report_{time.strftime('%Y%m%dT%H%M%S')}.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
