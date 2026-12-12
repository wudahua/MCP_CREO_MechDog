"""Live Creo 10 verification for FEAT-158 and BUG-279 (P1/P2 fixes).

Run:
    python tools/live_tests/test_feat158_bug279_live.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import uuid

from creo_mechdog import bridge  # noqa: E402
from creo_mechdog import generic_bridge as general  # noqa: E402

RUN_TAG = uuid.uuid4().hex[:6]


def run_job(ops: list[dict], *, model_id: str | None = None, name: str | None = None) -> dict:
    model_name = f"{name}_{RUN_TAG}" if name else None
    exp_rev = None
    if model_id is not None:
        exp_rev = general.inspect_model(model_id, detail="compact")["revision"]
    sub = general.submit(ops, model_id=model_id, expected_revision=exp_rev, model_name=model_name)
    job_id = sub["job_id"]
    deadline = time.time() + 180.0
    while time.time() < deadline:
        job = bridge.get_job(job_id, detail="compact")
        if job.get("status") in ("succeeded", "failed", "cancelled"):
            # Also attach full operations_result via MCP pagination
            if job.get("status") == "succeeded":
                ops_res = bridge.get_job(job_id, detail="full", section="operations_result")
                job["_ops_result"] = ops_res.get("data", {}).get("operations_result", [])
            return job
        time.sleep(0.5)
    raise TimeoutError(f"Job {job_id} timed out")


def main() -> int:
    evidence: dict = {}

    # 1. P1-1: Reference-free analytic oblique sketch plane + symmetric through_all cut
    print("=== Scenario 1: P1-1 analytic oblique sketch plane ===")
    job1 = run_job(
        [
            {
                "op": "sketch",
                "label": "sk_base",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-10.0, -5.0], "max": [10.0, 5.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "base_blk",
                "sketch": "sk_base",
                "depth": 40.0,
                "mode": "add",
            },
            {
                "op": "sketch",
                "label": "sk_oblique",
                "plane": {
                    "origin": [0.0, 0.0, 20.0],
                    "normal": [0.0, 0.6, 0.8],
                    "u_axis": [1.0, 0.0, 0.0],
                },
                "entities": [
                    {"type": "rectangle", "name": "r_cut", "min": [-4.0, -3.0], "max": [4.0, 3.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "oblique_cut",
                "sketch": "sk_oblique",
                "depth_type": "through_all",
                "direction": "symmetric",
                "mode": "cut",
            },
        ],
        name="t_f158_analytic_plane",
    )
    assert job1["status"] == "succeeded", f"Scenario 1 failed: {job1.get('message')}"
    res1 = job1["result"]
    assert res1["saved_file_reloaded_and_verified"] is True
    vol1 = res1["inspection_summary"]["volume_mm3"]
    assert 6000.0 < vol1 < 7900.0, f"Unexpected volume after oblique cut: {vol1}"
    evidence["scenario_1_analytic_plane"] = {
        "job_id": job1["job_id"],
        "model_id": job1["model_id"],
        "volume_mm3": vol1,
        "saved_file_reloaded_and_verified": res1["saved_file_reloaded_and_verified"],
    }
    print(f"  PASS: job={job1['job_id']} V={vol1:.3f} mm3 reloaded=True")

    # 2. P2-1: Single multi-point datum_points op referenced by through_points
    print("=== Scenario 2: P2-1 multi-point datum_points -> through_points ===")
    job2 = run_job(
        [
            {
                "op": "datum_points",
                "label": "tri_pts",
                "reference": {"kind": "default_csys"},
                "points": [
                    {"name": "p_a", "position": [0.0, 0.0, 5.0]},
                    {"name": "p_b", "position": [20.0, 0.0, 5.0]},
                    {"name": "p_c", "position": [0.0, 20.0, 5.0]},
                ],
            },
            {
                "op": "datum_plane",
                "label": "pl_tri",
                "reference": {"kind": "through_points", "points": ["p_a", "p_b", "p_c"]},
            },
            {
                "op": "sketch",
                "label": "sk_tri",
                "plane": {"reference": {"kind": "datum_feature", "label": "pl_tri"}},
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [0.0, 0.0], "max": [10.0, 10.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_tri",
                "sketch": "sk_tri",
                "depth": 10.0,
                "mode": "add",
            },
        ],
        name="t_f158_multipoint_thru",
    )
    assert job2["status"] == "succeeded", f"Scenario 2 failed: {job2.get('message')}"
    res2 = job2["result"]
    assert res2["saved_file_reloaded_and_verified"] is True
    vol2 = res2["inspection_summary"]["volume_mm3"]
    assert abs(vol2 - 1000.0) < 1e-2, f"Expected 1000 mm3, got {vol2}"
    evidence["scenario_2_multipoint_thru"] = {
        "job_id": job2["job_id"],
        "model_id": job2["model_id"],
        "volume_mm3": vol2,
        "saved_file_reloaded_and_verified": res2["saved_file_reloaded_and_verified"],
    }
    print(f"  PASS: job={job2['job_id']} V={vol2:.3f} mm3 reloaded=True")

    # 3. P1-2 + P2-2 + P2-4: Thin plate round skip_failed per_edge, full_round diagnostics,
    #    edge_filter dihedral, and logical_edges
    print("=== Scenario 3: P1-2 round per_edge + full_round diag + P2-2 dihedral ===")
    job3_base = run_job(
        [
            {
                "op": "sketch",
                "label": "sk_plate",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [0.0, 0.0], "max": [20.0, 2.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "plate",
                "sketch": "sk_plate",
                "depth": 10.0,
                "mode": "add",
            },
        ],
        name="t_b279_round_plate",
    )
    assert job3_base["status"] == "succeeded", f"Scenario 3 base failed: {job3_base.get('message')}"
    plate_mid = job3_base["model_id"]
    plate_edges = general.inspect_model(plate_mid, detail="full", section="edges")["data"]["edges"]
    # Pick 4 edges: two opposite long edges on z=10 (y=0 and y=2, distance=2.0mm -> degenerate for R=1.0)
    # plus two vertical edges at x=0,y=0 and x=20,y=0 (length=10, far apart -> will succeed with R=1.0).
    top_long_edges = []
    vert_edges = []
    for e in plate_edges:
        s, t = e.get("start"), e.get("end")
        if not (isinstance(s, list) and isinstance(t, list)):
            continue
        if abs(s[2] - 10.0) < 0.01 and abs(t[2] - 10.0) < 0.01 and abs(s[0] - t[0]) > 15.0:
            top_long_edges.append(e["id"])
        elif abs(s[2] - t[2]) > 8.0 and abs(s[1]) < 0.01:
            vert_edges.append(e["id"])
    assert len(top_long_edges) == 2 and len(vert_edges) >= 2, (
        f"Unexpected edge classification: top={top_long_edges}, vert={vert_edges}"
    )

    # 3a: full_round failure on two non-adjacent edges (should report edge_ids, distance, shared_surface_ids)
    # Use vert_edges[0] (x=0,y=0) and an edge at x=20,y=2 (diagonally opposite, no shared surface)
    diag_opp_edge = None
    for e in plate_edges:
        s, t = e.get("start"), e.get("end")
        if isinstance(s, list) and isinstance(t, list) and abs(s[2] - t[2]) > 8.0:
            if abs(s[0] - 20.0) < 0.01 and abs(s[1] - 2.0) < 0.01:
                diag_opp_edge = e["id"]
                break
    assert diag_opp_edge is not None
    job3_fr = run_job(
        [
            {
                "op": "round",
                "label": "fr_bad",
                "surface_type": "full_round",
                "references": [
                    {
                        "edges": [
                            {"kind": "edge", "id": vert_edges[0]},
                            {"kind": "edge", "id": diag_opp_edge},
                        ]
                    }
                ],
            }
        ],
        model_id=plate_mid,
    )
    assert job3_fr["status"] == "failed", "Expected invalid full_round to fail"
    fr_msg = job3_fr.get("message", "")
    assert "edge_distance_min_mm" in fr_msg and "shared_surface_ids" in fr_msg, (
        f"Missing full_round diagnostics in error message: {fr_msg}"
    )
    print(f"  PASS 3a full_round diag: {fr_msg[:180]}...")

    # 3b: round skip_failed -> per_edge receipt with succeeded & failed edge_ids + reasons
    # Size 1.5 mm exceeds half of the 2.0 mm plate thickness when both top_long_edges are
    # rounded (2*1.5 > 2.0), so the second top_long_edge fails while the first & vert_edge succeed.
    test_refs = [
        {"edge": {"kind": "edge", "id": top_long_edges[0]}},
        {"edge": {"kind": "edge", "id": top_long_edges[1]}},
        {"edge": {"kind": "edge", "id": vert_edges[0]}},
    ]
    job3_rnd = run_job(
        [
            {
                "op": "round",
                "label": "r_skip",
                "size": 1.5,
                "references": test_refs,
                "reference_mode": "sequential",
                "on_reference_failure": "skip_failed",
            }
        ],
        model_id=plate_mid,
    )
    assert job3_rnd["status"] == "succeeded", f"Scenario 3b failed: {job3_rnd.get('message')}"
    rnd_op = job3_rnd["_ops_result"][0]
    assert "per_edge" in rnd_op and len(rnd_op["per_edge"]) == 3, (
        f"Expected per_edge of len 3, got: {rnd_op.get('per_edge')}"
    )
    statuses = [pe["status"] for pe in rnd_op["per_edge"]]
    assert "succeeded" in statuses and "failed" in statuses, (
        f"Unexpected per_edge: {rnd_op['per_edge']}"
    )
    evidence["scenario_3_round"] = {
        "full_round_diag_job": job3_fr["job_id"],
        "full_round_diag_msg": fr_msg,
        "skip_failed_job": job3_rnd["job_id"],
        "per_edge": rnd_op["per_edge"],
        "saved_file_reloaded_and_verified": job3_rnd["result"]["saved_file_reloaded_and_verified"],
    }
    print(f"  PASS 3b skip_failed per_edge: {rnd_op['per_edge']}")

    # 3c: edge_filter with min_dihedral_deg on the rounded plate (which now has G1 tangent edges!)
    job3_ef = run_job(
        [
            {
                "op": "round",
                "label": "ef_probe",
                "size": 0.2,
                "dry_run": True,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "any",
                            "min_dihedral_deg": 45.0,
                            "exclude_coplanar_edges": True,
                            "expected_count": "all",
                        }
                    }
                ],
            }
        ],
        model_id=plate_mid,
    )
    assert job3_ef["status"] == "succeeded", f"Scenario 3c failed: {job3_ef.get('message')}"
    sharp_count = len(job3_ef["_ops_result"][0].get("resolved_references", []))
    total_edges = job3_rnd["result"]["inspection_summary"]["counts"]["edges"]
    assert 0 < sharp_count < total_edges, (
        f"Expected min_dihedral_deg=45 to filter out tangent edges ({sharp_count} vs {total_edges})"
    )
    mc = job3_rnd["result"]["inspection_summary"]["merged_counts"]
    assert "logical_edges" in mc, f"Missing logical_edges in merged_counts: {mc}"
    evidence["scenario_3c_dihedral_and_logical_edges"] = {
        "job_id": job3_ef["job_id"],
        "sharp_edges_matched": sharp_count,
        "total_raw_edges": total_edges,
        "merged_counts": mc,
    }
    print(
        f"  PASS 3c edge_filter min_dihedral_deg=45: {sharp_count}/{total_edges}, merged_counts={mc}"
    )

    # 4. P2-3: Native feature-level mirror of an existing solid cut feature via ProFlexMirror
    print("=== Scenario 4: P2-3 native feature-level mirror (ProFlexMirror) ===")
    job4_base = run_job(
        [
            {
                "op": "sketch",
                "label": "sk_mblk",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-20.0, -10.0], "max": [20.0, 10.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "mblk",
                "sketch": "sk_mblk",
                "depth": 10.0,
                "mode": "add",
            },
            {
                "op": "sketch",
                "label": "sk_pit",
                "plane": "XY",
                "offset": 10.0,
                "entities": [
                    {"type": "rectangle", "name": "r_pit", "min": [8.0, -3.0], "max": [14.0, 3.0]}
                ],
            },
            {
                "op": "extrude",
                "label": "pit_pos",
                "sketch": "sk_pit",
                "depth": 3.0,
                "direction": "negative",
                "mode": "cut",
            },
        ],
        name="t_f158_flex_mirror",
    )
    assert job4_base["status"] == "succeeded", f"Scenario 4 base failed: {job4_base.get('message')}"
    m_mid = job4_base["model_id"]
    v_before = job4_base["result"]["inspection_summary"]["volume_mm3"]
    assert abs(v_before - (8000.0 - 108.0)) < 1e-2, f"Expected 7892 mm3, got {v_before}"

    job4_mir = run_job(
        [
            {
                "op": "mirror",
                "label": "mir_pit",
                "plane": {"kind": "datum_plane", "axis": "x", "offset": 0},
                "references": [{"kind": "feature", "label": "pit_pos"}],
                "keep_original": True,
            }
        ],
        model_id=m_mid,
    )
    print(f"  Mirror job status: {job4_mir['status']} msg={job4_mir.get('message')}")
    if job4_mir["status"] == "succeeded":
        v_after = job4_mir["result"]["inspection_summary"]["volume_mm3"]
        mir_op = job4_mir["_ops_result"][0]
        print(
            f"  PASS 4 ProFlexMirror: V {v_before:.3f} -> {v_after:.3f} "
            f"(delta={v_after - v_before:.3f} mm3), impl={mir_op.get('implementation')}, "
            f"reloaded={job4_mir['result']['saved_file_reloaded_and_verified']}"
        )
        assert abs((v_after - v_before) - (-108.0)) < 0.5, (
            f"Expected -108 mm3 delta, got {v_after - v_before}"
        )
        assert job4_mir["result"]["saved_file_reloaded_and_verified"] is True
        evidence["scenario_4_flex_mirror"] = {
            "job_id": job4_mir["job_id"],
            "model_id": m_mid,
            "volume_before_mm3": v_before,
            "volume_after_mm3": v_after,
            "delta_mm3": v_after - v_before,
            "implementation": mir_op.get("implementation"),
            "saved_file_reloaded_and_verified": job4_mir["result"][
                "saved_file_reloaded_and_verified"
            ],
        }
    else:
        evidence["scenario_4_flex_mirror"] = {
            "job_id": job4_mir["job_id"],
            "status": "failed",
            "message": job4_mir.get("message"),
        }
        raise AssertionError(f"Scenario 4 ProFlexMirror failed: {job4_mir.get('message')}")

    out_path = ROOT / "build" / "feat158_bug279_live_evidence.json"
    out_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nALL 4 LIVE SCENARIOS PASSED! Evidence saved to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
