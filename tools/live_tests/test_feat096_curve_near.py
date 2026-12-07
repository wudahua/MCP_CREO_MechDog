"""Live FEAT-096 check with a cubic spline that has an independent Bézier oracle."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from creo_mechdog import bridge, generic_bridge
from tools.live_tests.test_feedback0430_live import run_ops, wait_job

CONTROL_POINTS = [[20, 20], [17, 22], [13, 18], [10, 20]]


def near_point(parameter: float, z: float) -> list[float]:
    u = parameter
    v = 1 - u
    weights = [v**3, 3 * v**2 * u, 3 * v * u**2, u**3]
    return [
        *(sum(w * point[axis] for w, point in zip(weights, CONTROL_POINTS)) for axis in (0, 1)),
        z,
    ]


def run(baseline: bool, refresh_model_id: str | None) -> dict:
    job = run_ops(
        [
            {
                "op": "sketch",
                "label": "near_profile",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "bottom", "start": [10, 10], "end": [20, 10]},
                    {"type": "line", "name": "right", "start": [20, 10], "end": [20, 20]},
                    {
                        "type": "b_spline",
                        "name": "top",
                        "degree": 3,
                        "control_points": CONTROL_POINTS,
                    },
                    {"type": "line", "name": "left", "start": [10, 20], "end": [10, 10]},
                ],
            },
            {
                "op": "extrude",
                "label": "near_solid",
                "sketch": "near_profile",
                "depth": 3,
                "direction": "symmetric",
            },
        ],
        model_name=f"curve_near_{uuid4().hex[:10]}",
    )
    model_id = job["model_id"]
    result = job["result"]
    assert result.get("saved_file_reloaded_and_verified") is True, job["job_id"]
    compact = generic_bridge.inspect_model(model_id)
    volume = compact["inspection"]["volume_mm3"]
    assert math.isclose(volume, 300, abs_tol=0.3), compact
    expected = near_point(0.31, 1.5)
    report = {
        "job_id": job["job_id"],
        "model_id": model_id,
        "saved_file_reloaded_and_verified": True,
        "volume_mm3": volume,
        "worker": bridge.worker_build_identity(),
        "release_numeric": bridge.host_release_observation(bridge.worker_build_identity()),
        "expected_nearest": expected,
        "queries": [],
    }
    for height, expected_distance in ((1.5, 0), (3.5, 2)):
        page = generic_bridge.inspect_model(
            model_id, detail="full", section="edges", limit=5, near=near_point(0.31, height)
        )
        best = page["data"]["edges"][0]
        coverage = page["near_filter"]
        report["queries"].append({"best": best, "coverage": coverage})
        if baseline:
            assert coverage["skipped_total"] >= 2, coverage
            assert best["distance_mm"] > expected_distance + 1, best
        else:
            assert best["distance_source"] == "curve_polyline", best
            assert abs(best["distance_mm"] - expected_distance) < 0.01, best
            assert math.dist(best["nearest_point"], expected) < 0.01, best
            assert coverage["skipped_total"] == 0, coverage
    if not baseline:
        endpoint = generic_bridge.inspect_model(
            model_id, detail="full", section="edges", near=[9, 21, 1.5]
        )
        curves = [
            edge
            for edge in endpoint["data"]["edges"]
            if edge["distance_source"] == "curve_polyline"
        ]
        assert curves and math.dist(curves[0]["nearest_point"], [10, 20, 1.5]) < 0.01, curves
        report["endpoint"] = curves[0]
    if refresh_model_id:
        old = generic_bridge.model_info(refresh_model_id)
        path = Path(old["part_file"])
        original_bytes = path.read_bytes()
        query = generic_bridge.submit(
            [], model_id=refresh_model_id, readonly=True, write_back_snapshot=True
        )
        refreshed = wait_job(query["job_id"])
        assert refreshed["status"] == "succeeded", refreshed
        new = generic_bridge.model_info(refresh_model_id)
        assert new["revision"] == old["revision"] and new["part_sha256"] == old["part_sha256"]
        assert path.read_bytes() == original_bytes
        page = generic_bridge.inspect_model(
            refresh_model_id, detail="full", section="edges", limit=1, near=expected
        )
        best = page["data"]["edges"][0]
        assert best["distance_source"] == "curve_polyline" and best["distance_mm"] < 0.01, best
        report["refresh"] = {
            "job_id": query["job_id"],
            "model_id": refresh_model_id,
            "revision": new["revision"],
            "part_sha256": new["part_sha256"],
            "nearest": best,
        }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-session-usable", action="store_true", required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--refresh-model-id")
    args = parser.parse_args()
    report = run(args.baseline, args.refresh_model_id)
    label = "baseline" if args.baseline else "repaired"
    path = ROOT / "build" / f"feat096_curve_near_{label}_{report['job_id'][:8]}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
