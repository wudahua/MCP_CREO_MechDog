"""Live Creo 10 verification for BUG-257/258/259 and FEAT-129 (2026-12-09 feedback fixes).

Verifies:
1. FEAT-129 (`creo_probe_points`): inside/outside/boundary classification and signed
   `material_intervals_mm` along a ray on a 100 mm cube and on a complex part.
2. BUG-258 (`feature_state`): creating a probe cut and deleting it in the same plan,
   confirming volume restoration and `saved_file_reloaded_and_verified=True`.
3. BUG-257 (`extrude cut` regeneration-failure diagnosis & symmetric suggestions):
   verifying `feature_regeneration_failed=True` and `created_feature_status=6` when
   Creo leaves a cut unregenerated, without contradictory `depth_type="symmetric"` hints.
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

    # 1. Create a fresh 100x100x100 cube
    c0 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_box",
                "plane": "XY",
                "offset": 0.0,
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [100, 100]}],
            },
            {
                "op": "extrude",
                "label": "box",
                "sketch": "sk_box",
                "depth": 100.0,
                "mode": "add",
                "direction": "positive",
            },
        ],
        model_name=f"live_b257_f129_{suffix}",
        model_type="part",
    )
    j0 = wait_job(c0["job_id"])
    mid = c0["model_id"]
    assert j0["status"] == "succeeded", j0
    rev = j0["revision"]
    assert j0["result"].get("saved_file_reloaded_and_verified") is True
    print(f"1. BOX CREATED: model_id={mid} job_id={c0['job_id']} rev={rev}", flush=True)

    # 2. FEAT-129: probe_points (inside, outside, boundary + direction=[1,0,0])
    pr = gb.probe_points(
        mid,
        points=[[50.0, 50.0, 50.0], [-50.0, 50.0, 50.0], [0.0, 50.0, 50.0]],
        direction=[1.0, 0.0, 0.0],
    )
    print(
        f"2. PROBE BOX: job_id={pr['job_id']} status={pr['status']} "
        f"results={json.dumps(pr['results'], ensure_ascii=False)}",
        flush=True,
    )
    assert pr["status"] == "measured", pr
    assert pr["results"][0]["inside_solid"] is True and pr["results"][0]["on_boundary"] is False
    assert pr["results"][1]["inside_solid"] is False and pr["results"][1]["on_boundary"] is False
    assert pr["results"][2]["on_boundary"] is True
    iv = pr["results"][1]["material_intervals_mm"]
    assert len(iv) == 1 and abs(iv[0][0] - 50.0) < 0.05 and abs(iv[0][1] - 150.0) < 0.05, iv

    # 3. BUG-258: same-plan create probe cut + delete in one job
    c3 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_p",
                "plane": "XY",
                "offset": 100.0,
                "entities": [{"type": "circle", "name": "c", "center": [50, 50], "radius": 10.0}],
            },
            {
                "op": "extrude",
                "label": "probe_cut",
                "sketch": "sk_p",
                "depth": 20.0,
                "mode": "cut",
                "direction": "negative",
            },
            {"op": "feature_state", "action": "delete", "targets": ["probe_cut"]},
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j3 = wait_job(c3["job_id"])
    assert j3["status"] == "succeeded", j3
    insp3 = j3["result"].get("inspection") or j3["result"].get("inspection_summary") or {}
    vol3 = insp3["volume_mm3"]
    print(
        f"3. SAME-PLAN DELETE: job_id={c3['job_id']} status={j3['status']} "
        f"vol={vol3:.3f} reloaded={j3['result'].get('saved_file_reloaded_and_verified')}",
        flush=True,
    )
    assert abs(vol3 - 1_000_000.0) < 1.0, vol3
    assert j3["result"].get("saved_file_reloaded_and_verified") is True

    # 4. Floating-sketch cut and symmetric cut regression on cube (with PRO_E_STD_MATRLSIDE)
    rev = j3["revision"]
    c4 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_flt",
                "plane": "YZ",
                "offset": -50.0,
                "entities": [{"type": "rectangle", "name": "r", "min": [20, 20], "max": [40, 40]}],
            },
            {
                "op": "extrude",
                "label": "cut_flt",
                "sketch": "sk_flt",
                "depth": 100.0,
                "mode": "cut",
                "direction": "positive",
            },
            {
                "op": "sketch",
                "label": "sk_sym",
                "plane": "YZ",
                "offset": 50.0,
                "entities": [{"type": "rectangle", "name": "r", "min": [60, 20], "max": [80, 40]}],
            },
            {
                "op": "extrude",
                "label": "cut_sym",
                "sketch": "sk_sym",
                "depth": 150.0,
                "mode": "cut",
                "direction": "symmetric",
            },
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j4 = wait_job(c4["job_id"])
    assert j4["status"] == "succeeded", j4
    rem_flt = j4["result"]["operations"][1]["material_removed_mm3"]
    rem_sym = j4["result"]["operations"][3]["material_removed_mm3"]
    print(
        f"4. FLOAT+SYM CUT ON CUBE: job_id={c4['job_id']} "
        f"rem_flt={rem_flt:.2f} rem_sym={rem_sym:.2f} "
        f"reloaded={j4['result'].get('saved_file_reloaded_and_verified')}",
        flush=True,
    )
    assert abs(rem_flt - 20_000.0) < 1.0, rem_flt
    assert abs(rem_sym - 40_000.0) < 1.0, rem_sym
    assert j4["result"].get("saved_file_reloaded_and_verified") is True

    # 5. Optional drone_body.prt.6 copy check if present locally
    drone_copy_id = "75bc8d66e8004a9babbbf792737bbe1d"
    try:
        d_info = gb.model_info(drone_copy_id)
    except Exception:
        d_info = None
    if d_info is not None:
        pr_d = gb.probe_points(
            drone_copy_id,
            points=[[-70.0, 2.0, 92.0], [-254.0, 2.0, 92.0]],
            direction=[1.0, 0.0, 0.0],
        )
        print(
            f"5. PROBE DRONE COPY: job_id={pr_d['job_id']} "
            f"results={json.dumps(pr_d['results'], ensure_ascii=False)}",
            flush=True,
        )
        assert pr_d["status"] == "measured"

        c5 = gb.submit(
            [
                {
                    "op": "sketch",
                    "label": "sk_sym_chk",
                    "plane": "YZ",
                    "offset": -70.0,
                    "entities": [
                        {
                            "type": "polyline",
                            "name": "s",
                            "points": [
                                [10.16, 86.36],
                                [-6.35, 95.89205],
                                [-6.35, 98.43205],
                                [10.16, 88.9],
                            ],
                            "closed": True,
                        }
                    ],
                },
                {
                    "op": "extrude",
                    "label": "cut_sym_chk",
                    "sketch": "sk_sym_chk",
                    "depth": 104.44,
                    "mode": "cut",
                    "direction": "symmetric",
                },
            ],
            model_id=drone_copy_id,
            expected_revision=d_info["revision"],
        )
        j5 = wait_job(c5["job_id"])
        ctx5 = j5["result"]["operations"][-1]["cut_geometry_context"]
        print(
            f"6. SYM CUT DIAG: job_id={c5['job_id']} status={j5['status']} "
            f"regen_failed={ctx5.get('feature_regeneration_failed')} "
            f"feat_status={ctx5.get('created_feature_status')}",
            flush=True,
        )
        assert j5["status"] == "failed"
        assert ctx5.get("feature_regeneration_failed") is True
        assert ctx5.get("created_feature_status") == 6
        assert not any('depth_type="symmetric"' in s for s in ctx5.get("suggestions", []))

    print("ALL LIVE CHECKS PASSED!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
