"""Live Creo 10 verification for FEAT-106, FEAT-107, FEAT-108, and FEAT-109."""

from __future__ import annotations

import json
import math
import time

from creo_mechdog import bridge
from creo_mechdog import generic_bridge as general


def get_inspection(res: dict) -> dict:
    return res.get("inspection") or res.get("inspection_summary") or {}


def wait_job(job_id: str, timeout: float = 180.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = bridge.get_job(job_id, detail="compact")
        if job["status"] in ("succeeded", "failed", "cancelled", "unknown_outcome"):
            job_json = bridge.ROOT / "jobs" / job_id / "job.json"
            if job_json.is_file():
                return json.loads(job_json.read_text(encoding="utf-8"))
            return job
        time.sleep(0.5)
    raise TimeoutError(f"Job {job_id} timed out")


def main() -> None:
    run_tag = str(int(time.time()) % 100000)
    # --- Test 1: rounded_rectangle + slot + mirror_plane + recolor_part ---
    r = 10.0
    w, h, t = 100.0, 60.0, 20.0
    v_plate = (w * h - (4.0 - math.pi) * r * r) * t
    v_slot = (2.0 * 8.0 * 50.0 + math.pi * 8.0 * 8.0) * t
    v_bosses = 2.0 * (20.0 * 10.0 * 10.0)
    v_expected = v_plate - v_slot + v_bosses

    plan1 = [
        {
            "op": "sketch",
            "label": "plate_sk",
            "plane": "XY",
            "offset": 0,
            "entities": [
                {
                    "type": "rounded_rectangle",
                    "name": "rr",
                    "min": [0, -30],
                    "max": [100, 30],
                    "corner_radius": 10,
                }
            ],
        },
        {"op": "extrude", "label": "plate_ext", "sketch": "plate_sk", "depth": 20},
        {
            "op": "sketch",
            "label": "slot_sk",
            "plane": "XY",
            "offset": 0,
            "entities": [
                {"type": "slot", "name": "sl", "start": [25, 0], "end": [75, 0], "radius": 8}
            ],
        },
        {
            "op": "extrude",
            "label": "slot_cut",
            "sketch": "slot_sk",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "symmetric",
        },
        {
            "op": "sketch",
            "label": "boss_sk",
            "plane": "XZ",
            "offset": -30,
            "entities": [{"type": "rectangle", "name": "b", "min": [40, 5], "max": [60, 15]}],
        },
        {
            "op": "extrude",
            "label": "boss_ext",
            "sketch": "boss_sk",
            "depth": 10,
            "direction": "positive",
            "mirror_plane": "XZ",
        },
        {
            "op": "recolor_part",
            "assignments": [
                {"target": {"kind": "part"}, "rgb": [0.45, 0.48, 0.52]},
                {"target": {"kind": "feature", "label": "boss_ext"}, "rgb": [0.85, 0.15, 0.15]},
            ],
        },
    ]
    sub1 = general.submit(plan1, model_name=f"f106_t1_{run_tag}", response_detail="compact")
    assert "mirror_adaptation" in sub1, f"Missing mirror_adaptation: {sub1}"
    job1 = wait_job(sub1["job_id"])
    assert job1["status"] == "succeeded", json.dumps(job1, indent=2)
    res1 = job1["result"]
    assert res1["saved_file_reloaded_and_verified"] is True
    insp1 = get_inspection(res1)
    vol1 = insp1["volume_mm3"]
    cog1 = insp1["center_of_gravity"]
    assert abs(vol1 - v_expected) < 2.0, f"vol1={vol1} vs expected={v_expected}"
    assert abs(cog1[1]) < 1e-3, f"CoG.Y not symmetric: {cog1}"
    recolor_op = [op for op in res1["operations"] if op.get("op") == "recolor_part"][0]
    assert recolor_op["recolor_part"]["readback_all_within_tolerance"] is True
    assert recolor_op["recolor_part"]["painted_surfaces"] > 0
    print(
        f"[PASS] Test 1: vol={vol1:.3f} (exp {v_expected:.3f}), CoG.Y={cog1[1]:.6f}, recolor={recolor_op['recolor_part']['painted_surfaces']} surfs"
    )

    # --- Test 2: ExtrudeOp.draft_angle (+15 deg and -15 deg) ---
    a1 = 100.0
    h_d = 50.0
    a2_in = a1 - 2.0 * h_d * math.tan(math.radians(15.0))
    a2_out = a1 + 2.0 * h_d * math.tan(math.radians(15.0))
    v_in = (h_d / 3.0) * (a1 * a1 + a2_in * a2_in + a1 * a2_in)
    v_out = (h_d / 3.0) * (a1 * a1 + a2_out * a2_out + a1 * a2_out)

    for tag, angle in [("pos15", 15.0), ("neg15", -15.0)]:
        sub2 = general.submit(
            [
                {
                    "op": "sketch",
                    "label": "sq_sk",
                    "plane": "XY",
                    "offset": 0,
                    "entities": [
                        {"type": "rectangle", "name": "sq", "min": [-50, -50], "max": [50, 50]}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "taper_ext",
                    "sketch": "sq_sk",
                    "depth": 50,
                    "draft_angle": angle,
                },
            ],
            model_name=f"f107_{tag}_{run_tag}",
            response_detail="compact",
        )
        job2 = wait_job(sub2["job_id"])
        assert job2["status"] == "succeeded", json.dumps(job2, indent=2)
        res2 = job2["result"]
        assert res2["saved_file_reloaded_and_verified"] is True
        vol2 = get_inspection(res2)["volume_mm3"]
        ext_depth = res2["operations"][1]["extrude_depth"]
        assert ext_depth["draft_enabled"] is True
        eff_deg = ext_depth["effective_draft_angle_deg"]
        assert abs(abs(eff_deg) - abs(angle)) < 1e-6, (
            f"eff_deg={eff_deg} vs angle={angle}, ext_depth={ext_depth}"
        )
        matches_in = abs(vol2 - v_in) < 5.0
        matches_out = abs(vol2 - v_out) < 5.0
        assert matches_in or matches_out, f"vol2={vol2} neither v_in={v_in} nor v_out={v_out}"
        if angle > 0:
            assert matches_out, f"Expected outward_flare for +{angle}, got vol={vol2}"
        else:
            assert matches_in, f"Expected inward_taper for {angle}, got vol={vol2}"
        print(
            f"[PASS] Test 2 ({tag}): angle={angle}, vol={vol2:.2f} "
            f"({'inward_taper' if matches_in else 'outward_flare'}, eff_deg={eff_deg})"
        )

    # --- Test 3: b_spline_cut_approximation_segments + compact new_loft_part ---
    sub3 = general.submit(
        [
            {
                "op": "sketch",
                "label": "blk_sk",
                "plane": "XY",
                "offset": 0,
                "entities": [{"type": "rectangle", "name": "r", "min": [0, -50], "max": [300, 50]}],
            },
            {"op": "extrude", "label": "blk_ext", "sketch": "blk_sk", "depth": 100},
            {
                "op": "sketch",
                "label": "bs_sk",
                "plane": "XZ",
                "offset": 0,
                "entities": [
                    {
                        "type": "b_spline",
                        "name": "bs",
                        "degree": 3,
                        "control_points": [[300, 0], [120, 0], [20, 30], [0, 30]],
                        "knots": [0, 0, 0, 0, 1, 1, 1, 1],
                    },
                    {
                        "type": "polyline",
                        "name": "cl",
                        "points": [[0, 30], [-10, 30], [-10, -10], [300, -10], [300, 0]],
                        "closed": False,
                    },
                ],
                "snap_endpoints": True,
            },
            {
                "op": "extrude",
                "label": "bs_cut",
                "sketch": "bs_sk",
                "mode": "cut",
                "depth_type": "through_all",
                "direction": "symmetric",
                "b_spline_cut_approximation_segments": 32,
            },
        ],
        model_name=f"f106_bs_{run_tag}",
        response_detail="compact",
    )
    assert "b_spline_cut_adaptation" in sub3, f"Missing b_spline_cut_adaptation: {sub3}"
    job3 = wait_job(sub3["job_id"])
    assert job3["status"] == "succeeded", json.dumps(job3, indent=2)
    assert job3["result"]["saved_file_reloaded_and_verified"] is True
    vol3 = get_inspection(job3["result"])["volume_mm3"]
    assert vol3 < 300.0 * 100.0 * 100.0, f"B-spline cut removed no material: {vol3}"
    print(f"[PASS] Test 3 (b_spline_cut_approximation_segments): vol={vol3:.2f} (< 3000000)")

    sub4 = general.new_loft_part(
        None,
        None,
        [
            {
                "op": "sketch",
                "label": "s0",
                "plane": "XY",
                "offset": 0,
                "entities": [
                    {
                        "type": "rounded_rectangle",
                        "name": "b0",
                        "min": [-20, -10],
                        "max": [20, 10],
                        "corner_radius": 3,
                    }
                ],
            },
            {
                "op": "sketch",
                "label": "s1",
                "plane": "XY",
                "offset": 50,
                "entities": [
                    {
                        "type": "rounded_rectangle",
                        "name": "b1",
                        "min": [-10, -5],
                        "max": [10, 5],
                        "corner_radius": 2,
                    }
                ],
            },
        ],
        model_name=f"f106_lf_{run_tag}",
        interpolation="straight",
        response_detail="compact",
    )
    assert "operations" not in sub4, f"Compact loft receipt should omit operations: {sub4.keys()}"
    assert "seed_preflight" in sub4 and set(sub4["seed_preflight"].keys()) == {
        "verdict",
        "section_count",
        "interpolation",
        "callback_required",
        "seed",
    }
    job4 = wait_job(sub4["job_id"])
    assert job4["status"] == "succeeded", json.dumps(job4, indent=2)
    assert job4["result"]["saved_file_reloaded_and_verified"] is True
    print(
        f"[PASS] Test 4 (compact new_loft_part + rounded_rectangle): vol={get_inspection(job4['result'])['volume_mm3']:.2f}"
    )
    print("ALL LIVE TESTS PASSED!")


if __name__ == "__main__":
    main()
