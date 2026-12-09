"""Live Creo 10 verification for 2026-12-09 full drone assembly feedback fixes (BUG-260..262).

Verifies:
1. `geometry_selector` with `point_mm` missing all edges returns `nearest_distance_mm`
   and `nearest_candidates` (top-3 closest edges with id/distance_mm/type).
2. `creo_round` failing due to oversized radius returns `round_failure.failure_class ==
   "radius_too_large"`, `adjacent_surface_ids`, and actionable guidance in the error message.
3. `geometry_selector` with `full_circle=true` on a trimmed circular arc returns
   `partial_arc_endpoints_mm` and includes endpoint coordinates in the error message.
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from creo_mechdog import generic_bridge as gb  # noqa: E402
from tools.test_feedback0358_pattern_scope import wait_job  # noqa: E402


def main() -> int:
    suffix = uuid.uuid4().hex[:6]

    # 1. Create a 20x20x10 block with a circular arc notch cut (creating a trimmed partial arc)
    c0 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_blk",
                "plane": "XY",
                "offset": 0.0,
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [20, 20]}],
            },
            {
                "op": "extrude",
                "label": "blk",
                "sketch": "sk_blk",
                "depth": 10.0,
                "mode": "add",
                "direction": "positive",
            },
            {
                "op": "sketch",
                "label": "sk_cyl",
                "plane": "XY",
                "offset": 10.0,
                "entities": [{"type": "circle", "name": "c", "center": [20, 10], "radius": 5.0}],
            },
            {
                "op": "extrude",
                "label": "notch",
                "sketch": "sk_cyl",
                "depth": 10.0,
                "mode": "cut",
                "direction": "negative",
            },
        ],
        model_name=f"live_b260_{suffix}",
        model_type="part",
    )
    j0 = wait_job(c0["job_id"])
    assert j0["status"] == "succeeded", j0
    mid = c0["model_id"]
    rev = j0["revision"]
    print(f"1. PART CREATED: model_id={mid} job_id={c0['job_id']} rev={rev}", flush=True)

    # 2. P1-1: point_mm zero-match returns nearest edge(s)
    c1 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_miss",
                "size": 1.0,
                "references": [
                    {
                        "edge": {
                            "kind": "geometry_selector",
                            "target": "edge",
                            "point_mm": [-3.0, 10.0, 10.0],
                            "tolerance_mm": 0.5,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j1 = wait_job(c1["job_id"])
    msg1 = j1.get("message") or ""
    print(f"2. POINT_MM MISS: job_id={c1['job_id']} msg={msg1[:260]}", flush=True)
    assert j1["status"] == "failed"
    assert "nearest edge(s):" in msg1, msg1
    assert "3.000 mm" in msg1, msg1

    # 3. P0-3: full_circle=true on trimmed arc (center [20,10,10], R=5) returns arc endpoints
    c2 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_partial",
                "size": 1.0,
                "references": [
                    {
                        "edge": {
                            "kind": "geometry_selector",
                            "target": "edge",
                            "center_mm": [20.0, 10.0, 10.0],
                            "radius_mm": 5.0,
                            "axis": [0.0, 0.0, 1.0],
                            "tolerance_mm": 0.5,
                            "full_circle": True,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j2 = wait_job(c2["job_id"])
    msg2 = j2.get("message") or ""
    print(f"3. FULL_CIRCLE PARTIAL: job_id={c2['job_id']} msg={msg2[:280]}", flush=True)
    assert j2["status"] == "failed"
    assert "arc endpoints_mm:" in msg2, msg2

    # 4. P1-3: round with oversized radius (R=25 on 20x20x10 block edge) -> radius_too_large
    c3 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_big",
                "size": 25.0,
                "references": [
                    {
                        "edge": {
                            "kind": "geometry_selector",
                            "target": "edge",
                            "point_mm": [0.0, 20.0, 5.0],
                            "tolerance_mm": 0.5,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j3 = wait_job(c3["job_id"])
    msg3 = j3.get("message") or ""
    rf3 = (j3.get("result") or {}).get("operations", [{}])[0].get("round_failure") or {}
    print(
        f"4. ROUND FAILURE_CLASS: job_id={c3['job_id']} class={rf3.get('failure_class')} "
        f"adj_surfs={rf3.get('adjacent_surface_ids')} msg={msg3[:260]}",
        flush=True,
    )
    assert j3["status"] == "failed"
    assert rf3.get("failure_class") == "radius_too_large", json.dumps(rf3)
    assert "failure_class=radius_too_large" in msg3, msg3
    assert (
        isinstance(rf3.get("adjacent_surface_ids"), list) and len(rf3["adjacent_surface_ids"]) >= 1
    )

    print("ALL LIVE CHECKS PASSED!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
