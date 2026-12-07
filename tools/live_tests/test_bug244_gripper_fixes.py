"""Live Creo 10 regression test for BUG-244 (2026-12-06 gripper report fixes).

Verifies:
1. P09 slot(radius=5.025) under default dimensioning='auto' selects 'coordinates'
   (rigid solve) instead of autodim's 2-decimal rounding (5.025 -> 5.030).
2. P04 12-segment arc+line closed slot (6 arcs + 6 lines including 0.837 mm
   connector segments) succeeds cleanly under ProSectionSolveRigid without
   calling ProSectionAutodim and without hanging/crashing Creo 10.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import bridge, generic_bridge


def _run_plan(name: str, operations: list[dict], timeout: int = 90) -> dict:
    receipt = generic_bridge.submit(
        operations=operations,
        model_name=name,
        model_type="part",
        timeout_seconds=timeout,
    )
    job_id = receipt["job_id"]
    deadline = time.time() + timeout + 10
    while time.time() < deadline:
        job = bridge.read_json(bridge.job_path(job_id) / "job.json")
        if job.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled"):
            return job
        time.sleep(0.5)
    raise TimeoutError(f"Job {job_id} ({name}) did not finish within {timeout}s")


def main() -> int:
    bridge.build_native()

    p09_ops = [
        {
            "op": "sketch",
            "label": "sk_p09",
            "plane": "YZ",
            "offset": 0,
            "entities": [
                {
                    "type": "slot",
                    "name": "outer_slot",
                    "start": [0, 0],
                    "end": [-23.3, 0],
                    "radius": 5.025,
                },
                {"type": "circle", "name": "h1", "center": [0, 0], "radius": 2.525},
                {"type": "circle", "name": "h2", "center": [-23.3, 0], "radius": 2.525},
            ],
        },
        {
            "op": "extrude",
            "label": "ex_p09",
            "sketch": "sk_p09",
            "mode": "add",
            "depth_type": "blind",
            "direction": "positive",
            "depth": 3.0,
        },
    ]
    j_p09 = _run_plan("test_bug244_p09_auto", p09_ops)
    res_p09 = j_p09.get("result") or {}
    insp_p09 = res_p09.get("inspection_summary") or {}
    op_p09 = (res_p09.get("operations") or [{}])[0]
    assert j_p09.get("status") == "succeeded", j_p09
    assert res_p09.get("saved_file_reloaded_and_verified") is True, res_p09
    assert (op_p09.get("solver") or {}).get("used") == "coordinates", op_p09.get("solver")
    vol_p09 = float(insp_p09["volume_mm3"])
    assert abs(vol_p09 - 820.2988) < 0.01, f"unexpected P09 volume: {vol_p09}"
    dev_p09 = float((op_p09.get("geometry_deviation") or {})["max_deviation_mm"])
    assert dev_p09 < 1e-9, f"unexpected P09 deviation: {dev_p09}"

    p04_ops = [
        {
            "op": "sketch",
            "label": "sk_hex",
            "plane": "XZ",
            "offset": 0,
            "dimensioning": "coordinates",
            "entities": [
                {
                    "type": "polyline",
                    "name": "hex",
                    "closed": True,
                    "points": [
                        [-20.29, -39.022],
                        [2.691, -19.738],
                        [2.691, 61.695],
                        [-20.29, 80.978],
                        [-89.261, 41.158],
                        [-89.261, 0.799],
                    ],
                }
            ],
        },
        {
            "op": "extrude",
            "label": "ex_hex",
            "sketch": "sk_hex",
            "mode": "add",
            "depth_type": "blind",
            "direction": "negative",
            "depth": 2.0,
        },
        {
            "op": "sketch",
            "label": "sk_slot",
            "plane": "XZ",
            "offset": 0,
            "dimensioning": "coordinates",
            "closure_tolerance_mm": 0.005,
            "snap_endpoints": True,
            "entities": [
                {
                    "type": "arc",
                    "name": "a1",
                    "center": [-49.261, 6.572],
                    "radius": 10,
                    "start": [-59.261, 6.572],
                    "end": [-54.261, -2.088254],
                    "dir": 1,
                },
                {
                    "type": "line",
                    "name": "l1",
                    "start": [-54.261, -2.088254],
                    "end": [-27.95, -17.279254],
                },
                {
                    "type": "arc",
                    "name": "a2",
                    "center": [-22.95, -8.619],
                    "radius": 10,
                    "start": [-27.95, -17.279254],
                    "end": [-16.522124, -16.279444],
                    "dir": 1,
                },
                {
                    "type": "line",
                    "name": "l2",
                    "start": [-16.522124, -16.279444],
                    "end": [-15.881124, -15.740444],
                },
                {
                    "type": "arc",
                    "name": "a3",
                    "center": [-22.309, -8.08],
                    "radius": 10,
                    "start": [-15.881124, -15.740444],
                    "end": [-12.309, -8.08],
                    "dir": 1,
                },
                {
                    "type": "line",
                    "name": "l3",
                    "start": [-12.309, -8.08],
                    "end": [-12.309, 50.037],
                },
                {
                    "type": "arc",
                    "name": "a4",
                    "center": [-22.309, 50.037],
                    "radius": 10,
                    "start": [-12.309, 50.037],
                    "end": [-15.881124, 57.697444],
                    "dir": 1,
                },
                {
                    "type": "line",
                    "name": "l4",
                    "start": [-15.881124, 57.697444],
                    "end": [-16.522124, 58.235444],
                },
                {
                    "type": "arc",
                    "name": "a5",
                    "center": [-22.95, 50.575],
                    "radius": 10,
                    "start": [-16.522124, 58.235444],
                    "end": [-27.95, 59.235254],
                    "dir": 1,
                },
                {
                    "type": "line",
                    "name": "l5",
                    "start": [-27.95, 59.235254],
                    "end": [-54.261, 44.044254],
                },
                {
                    "type": "arc",
                    "name": "a6",
                    "center": [-49.261, 35.384],
                    "radius": 10,
                    "start": [-54.261, 44.044254],
                    "end": [-59.261, 35.384],
                    "dir": 1,
                },
                {
                    "type": "line",
                    "name": "l6",
                    "start": [-59.261, 35.384],
                    "end": [-59.261, 6.572],
                },
            ],
        },
        {
            "op": "extrude",
            "label": "cut_slot",
            "sketch": "sk_slot",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "negative",
        },
    ]
    j_p04 = _run_plan("test_bug244_p04_slot_arcs", p04_ops)
    res_p04 = j_p04.get("result") or {}
    insp_p04 = res_p04.get("inspection_summary") or {}
    op_p04 = (res_p04.get("operations") or [{}, {}, {}])[2]
    assert j_p04.get("status") == "succeeded", j_p04
    assert res_p04.get("saved_file_reloaded_and_verified") is True, res_p04
    dev_p04 = float((op_p04.get("geometry_deviation") or {})["max_deviation_mm"])
    assert dev_p04 < 1e-9, f"unexpected P04 deviation: {dev_p04}"

    summary = {
        "passed": True,
        "p09": {
            "job_id": j_p09["job_id"],
            "volume_mm3": vol_p09,
            "solver_used": (op_p09.get("solver") or {}).get("used"),
            "max_deviation_mm": dev_p09,
            "saved_file_reloaded_and_verified": res_p09["saved_file_reloaded_and_verified"],
        },
        "p04_slot": {
            "job_id": j_p04["job_id"],
            "volume_mm3": float(insp_p04["volume_mm3"]),
            "max_deviation_mm": dev_p04,
            "saved_file_reloaded_and_verified": res_p04["saved_file_reloaded_and_verified"],
        },
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
