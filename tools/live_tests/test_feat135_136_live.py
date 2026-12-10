"""Live Creo 10 acceptance for FEAT-136 edge_filter(feature=...).

Builds a 60x60x10 base plate + 20x20x10 top boss ('boss_top'), then rounds ONLY
the 4 top edges of 'boss_top' via edge_filter(feature='boss_top', z_range_mm=[19.5, 20.5],
expected_count=4), verifying volume drop and saved_file_reloaded_and_verified=True.
"""

from __future__ import annotations

import json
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


def main() -> int:
    part_name = f"f136_feat_edge_{uuid.uuid4().hex[:6]}"
    submitted = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_base",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "b", "min": [-30, -30], "max": [30, 30]}
                ],
            },
            {"op": "extrude", "label": "base", "sketch": "sk_base", "depth": 10.0},
            {
                "op": "sketch",
                "label": "sk_boss",
                "plane": "XY",
                "offset": 10.0,
                "entities": [
                    {"type": "rectangle", "name": "t", "min": [-10, -10], "max": [10, 10]}
                ],
            },
            {"op": "extrude", "label": "boss_top", "sketch": "sk_boss", "depth": 10.0},
            {
                "op": "round",
                "label": "r_boss",
                "size": 2.0,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "feature": "boss_top",
                            "z_range_mm": [19.5, 20.5],
                            "expected_count": 4,
                        }
                    }
                ],
            },
            {"op": "save"},
        ],
        model_name=part_name,
    )
    job = _wait_job(submitted["job_id"])
    if job.get("status") != "succeeded":
        raise AssertionError(f"FEAT-136 live failed: {json.dumps(job, ensure_ascii=False)[:1400]}")
    result = job.get("result") or {}
    reloaded = bool(
        job.get("saved_file_reloaded_and_verified")
        or result.get("saved_file_reloaded_and_verified")
    )
    if not reloaded:
        raise AssertionError("saved_file_reloaded_and_verified != True")
    insp = gb.inspect_model(submitted["model_id"], detail="compact").get("inspection") or {}
    vol = float(insp.get("volume_mm3") or 0.0)
    before_vol = 60.0 * 60.0 * 10.0 + 20.0 * 20.0 * 10.0
    delta = before_vol - vol
    if not (50.0 < delta < 90.0):
        raise AssertionError(f"Unexpected round delta {delta:.3f} mm^3 (vol={vol:.3f})")
    report = {
        "job_id": job["job_id"],
        "volume_before_mm3": before_vol,
        "volume_after_mm3": vol,
        "volume_delta_mm3": delta,
        "saved_file_reloaded_and_verified": True,
        "passed": True,
    }
    out_dir = ROOT / "build" / "feat136_live"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"report_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
