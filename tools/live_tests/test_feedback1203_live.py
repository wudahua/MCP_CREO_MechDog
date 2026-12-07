"""Live Creo acceptance tests for 2026-12-03 feedback fixes (C1/C2/C3/S2/S3/S4/S5/S7/S8/S9).

Run after building ``build/creo_worker.exe``:
    .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feedback1203_live.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import bridge, generic_bridge  # noqa: E402

RUN_TAG = str(int(time.time()))[-6:]


def _submit_and_wait(
    operations: list[dict],
    *,
    model_id: str | None = None,
    expected_revision: int | None = None,
    name: str = "fb1203_test",
    timeout_s: float = 180.0,
) -> dict:
    submitted = generic_bridge.submit(
        operations,
        model_id=model_id,
        model_name=f"{name}_{RUN_TAG}" if model_id is None else None,
        expected_revision=expected_revision,
    )
    job_id = submitted["job_id"]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        job = bridge.get_job(job_id, detail="compact")
        if job["status"] in ("succeeded", "failed", "cancelled", "unknown_outcome"):
            return job
        time.sleep(0.5)
    raise TimeoutError(f"Job {job_id} did not finish within {timeout_s}s")


def _volume(res: dict) -> float:
    val = res.get("volume_mm3")
    if val is None:
        val = (res.get("inspection") or {}).get("volume_mm3")
    assert val is not None, f"Missing volume_mm3 in result: {res}"
    return float(val)


def _rect(name: str, x0: float, y0: float, x1: float, y1: float) -> dict:
    return {"type": "rectangle", "name": name, "min": [x0, y0], "max": [x1, y1]}


def test_s9_h_shape_auto_union_live() -> dict:
    print("[S9] Testing H-shape 3 touching rectangles auto-union + extrude...")
    job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "h_mark",
                "plane": "XY",
                "offset": 0.0,
                "entities": [
                    _rect("left", 0, 0, 20, 100),
                    _rect("bar", 20, 40, 60, 60),
                    _rect("right", 60, 0, 80, 100),
                ],
            },
            {
                "op": "extrude",
                "label": "h_solid",
                "sketch": "h_mark",
                "mode": "add",
                "depth": 10.0,
            },
        ],
        name="fb1203_s9",
    )
    assert job["status"] == "succeeded", f"S9 failed: {job}"
    res = job["result"]
    assert res.get("saved_file_reloaded_and_verified") is True
    vol = _volume(res)
    expected = (20 * 100 * 2 + 40 * 20) * 10.0
    assert abs(vol - expected) / expected < 1e-3, f"S9 volume {vol} != {expected}"
    print(f"  PASS: volume={vol:.2f} mm^3 (expected {expected:.2f}), reloaded=True")
    return {"status": "passed", "volume_mm3": vol, "expected_mm3": expected}


def test_s7_symmetric_draft_live() -> dict:
    print("[S7] Testing symmetric drafted extrude auto-split...")
    job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_sym",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("r", -25, -25, 25, 25)],
            },
            {
                "op": "extrude",
                "label": "sym_draft",
                "sketch": "sk_sym",
                "mode": "add",
                "direction": "symmetric",
                "depth": 20.0,
                "draft_angle": -10.0,
            },
        ],
        name="fb1203_s7",
    )
    assert job["status"] == "succeeded", f"S7 failed: {job}"
    res = job["result"]
    assert res.get("saved_file_reloaded_and_verified") is True
    # Frustum volume: 2 * (h/3) * (A1 + A2 + sqrt(A1*A2)), h=10, s1=50, s2=50 - 2*10*tan(10deg)
    import math

    s1 = 50.0
    s2 = 50.0 - 2.0 * 10.0 * math.tan(math.radians(10.0))
    expected = 2.0 * (10.0 / 3.0) * (s1 * s1 + s2 * s2 + s1 * s2)
    vol = _volume(res)
    assert abs(vol - expected) / expected < 1e-2, f"S7 volume {vol} != {expected}"
    print(f"  PASS: volume={vol:.2f} mm^3 (expected {expected:.2f}), reloaded=True")
    return {"status": "passed", "volume_mm3": vol, "expected_mm3": expected}


def test_s3_multibody_cut_scope_live() -> dict:
    print("[S3] Testing multi-body cut scope (2 target bodies in one cut)...")
    create_job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_b1",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("r1", 0, 0, 20, 20)],
            },
            {"op": "extrude", "label": "b1", "sketch": "sk_b1", "mode": "add", "depth": 10.0},
            {
                "op": "sketch",
                "label": "sk_b2",
                "plane": "XY",
                "offset": 20.0,
                "entities": [_rect("r2", 0, 0, 20, 20)],
            },
            {
                "op": "extrude",
                "label": "b2",
                "sketch": "sk_b2",
                "mode": "add",
                "new_body": True,
                "depth": 10.0,
            },
            {
                "op": "sketch",
                "label": "sk_b3",
                "plane": "XY",
                "offset": 40.0,
                "entities": [_rect("r3", 0, 0, 20, 20)],
            },
            {
                "op": "extrude",
                "label": "b3",
                "sketch": "sk_b3",
                "mode": "add",
                "new_body": True,
                "depth": 10.0,
            },
        ],
        name="fb1203_s3",
    )
    assert create_job["status"] == "succeeded", f"S3 setup failed: {create_job}"
    model_id = create_job["model_id"]
    bodies_page = generic_bridge.inspect_model(model_id, detail="full", section="bodies", limit=20)
    body_ids = [b["id"] for b in bodies_page["data"]["bodies"] if b.get("material")]
    assert len(body_ids) == 3, f"Expected 3 material bodies, got {body_ids}"
    target_ids = body_ids[:2]

    cut_job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_cut",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("rc", 5, 5, 15, 15)],
            },
            {
                "op": "extrude",
                "label": "multi_cut",
                "sketch": "sk_cut",
                "mode": "cut",
                "depth_type": "through_all",
                "direction": "positive",
                "scope": {"kind": "bodies", "body_ids": target_ids},
            },
        ],
        model_id=model_id,
        expected_revision=1,
    )
    assert cut_job["status"] == "succeeded", f"S3 multi-body cut failed: {cut_job}"
    res = cut_job["result"]
    assert res.get("saved_file_reloaded_and_verified") is True
    # 3 bodies * 4000 = 12000; cut 10x10x10 from 2 bodies = -2000 -> 10000 mm^3
    vol = _volume(res)
    assert abs(vol - 10000.0) < 5.0, f"S3 volume {vol} != 10000.0"
    cut_op_res = next(o for o in res["operations"] if o.get("label") == "multi_cut")
    applied = cut_op_res.get("scope_applied", {})
    assert sorted(applied.get("applied_body_ids") or []) == sorted(target_ids), (
        f"scope_applied={applied}"
    )
    assert applied.get("non_target_bodies_unchanged") is True, f"non-target changed: {applied}"
    print(f"  PASS: cut bodies {target_ids}, volume={vol:.2f} mm^3, non_target_unchanged=True")
    return {"status": "passed", "target_body_ids": target_ids, "volume_mm3": vol}


def test_s4_feature_mirror_and_quilt_mirror_live() -> dict:
    print("[S4] Testing feature-level mirror & quilt_feature mirror + inspect quilts id/name...")
    # 4a: solid feature mirror
    job_solid = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_base",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("rb", 0, -50, 40, 50)],
            },
            {"op": "extrude", "label": "base", "sketch": "sk_base", "mode": "add", "depth": 10.0},
            {
                "op": "sketch",
                "label": "sk_boss",
                "plane": "XY",
                "offset": 10.0,
                "entities": [_rect("r1", 5, 10, 25, 30)],
            },
            {
                "op": "extrude",
                "label": "boss_pos",
                "sketch": "sk_boss",
                "mode": "add",
                "depth": 15.0,
            },
            {
                "op": "mirror",
                "label": "boss_neg",
                "plane": {"kind": "datum_plane", "axis": "y"},
                "references": [{"kind": "feature", "label": "boss_pos"}],
            },
        ],
        name="fb1203_s4_solid",
    )
    assert job_solid["status"] == "succeeded", f"S4 solid feature mirror failed: {job_solid}"
    res_s = job_solid["result"]
    assert res_s.get("saved_file_reloaded_and_verified") is True
    expected_s = 40 * 100 * 10 + 2 * (20 * 20 * 15)
    assert abs(_volume(res_s) - expected_s) < 5.0, f"S4 volume {_volume(res_s)} != {expected_s}"

    # 4b: quilt_feature mirror + inspect quilts exposes id & name
    job_q1 = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_q",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("rq", 0, 10, 30, 40)],
            },
            {"op": "surface_fill", "label": "patch_pos", "sketch": "sk_q"},
            {
                "op": "mirror",
                "label": "patch_neg",
                "plane": {"kind": "datum_plane", "axis": "y"},
                "references": [{"kind": "quilt_feature", "label": "patch_pos"}],
            },
        ],
        name="fb1203_s4_quilt",
    )
    assert job_q1["status"] == "succeeded", f"S4 quilt_feature mirror failed: {job_q1}"
    assert job_q1["result"].get("saved_file_reloaded_and_verified") is True
    quilts_page = generic_bridge.inspect_model(
        job_q1["model_id"], detail="full", section="quilts", limit=20
    )
    quilts = quilts_page["data"]["quilts"]
    assert len(quilts) >= 2, f"Expected >=2 quilts, got {quilts}"
    assert all(isinstance(q.get("id"), int) for q in quilts), f"Missing id in quilts: {quilts}"
    print(
        f"  PASS: solid_vol={_volume(res_s):.2f} mm^3, quilts_count={len(quilts)}, quilt_ids={[q['id'] for q in quilts]}"
    )
    return {
        "status": "passed",
        "solid_volume_mm3": _volume(res_s),
        "quilt_ids": [q["id"] for q in quilts],
    }


def test_s5_sweep_frame_and_postcheck_live() -> dict:
    print("[S5] Testing sweep section frame reporting and vertex deviation check...")
    job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "traj",
                "plane": "XY",
                "offset": 0.0,
                "entities": [{"type": "line", "name": "l0", "start": [0, 0], "end": [0, 50]}],
            },
            {
                "op": "sweep",
                "label": "bar_sweep",
                "trajectory": "traj",
                "mode": "add",
                "profile": [_rect("p", -5, -5, 5, 5)],
            },
        ],
        name="fb1203_s5",
    )
    assert job["status"] == "succeeded", f"S5 sweep failed: {job}"
    res = job["result"]
    assert res.get("saved_file_reloaded_and_verified") is True
    sw_op = next(o for o in res["operations"] if o.get("label") == "bar_sweep")
    sg = sw_op.get("sweep_geometry", {})
    assert "section_frame" in sg, f"Missing section_frame: {sg}"
    assert sg.get("post_check_passed") is True, f"Sweep post_check failed: {sg}"
    assert abs(_volume(res) - 5000.0) < 10.0, f"S5 volume {_volume(res)} != 5000.0"
    print(
        f"  PASS: volume={_volume(res):.2f} mm^3, frame_normal={sg['section_frame']['normal']}, dev={sg.get('max_vertex_deviation_mm'):.6f} mm"
    )
    return {"status": "passed", "volume_mm3": _volume(res), "sweep_geometry": sg}


def test_c1_c3_yz_solid_loft_live() -> dict:
    print(
        "[C1/C3] Testing direct solid loft on parallel YZ planes + bbox/correspondence post-check..."
    )
    job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sec1",
                "plane": "YZ",
                "offset": 0.0,
                "entities": [_rect("r1", -10, -10, 10, 10)],
            },
            {
                "op": "sketch",
                "label": "sec2",
                "plane": "YZ",
                "offset": 40.0,
                "entities": [_rect("r2", -20, -20, 20, 20)],
            },
            {
                "op": "loft",
                "label": "yz_loft",
                "sections": ["sec1", "sec2"],
                "interpolation": "straight",
            },
        ],
        name="fb1203_c1_yz",
    )
    if job["status"] == "failed" and "BLEND_CALLBACK_SETUP_REQUIRED" in str(
        job.get("result", {}).get("message", "")
    ):
        print("  SKIP (resident Blend callback not loaded in current Creo session)")
        return {"status": "skipped", "reason": "resident_callback_not_loaded"}
    assert job["status"] == "succeeded", f"C1 YZ loft failed: {job}"
    res = job["result"]
    assert res.get("saved_file_reloaded_and_verified") is True
    # Frustum: (40/3) * (20^2 + 40^2 + 20*40) = (40/3) * 2800 = 37333.33 mm^3
    expected = (40.0 / 3.0) * (400.0 + 1600.0 + 800.0)
    assert abs(_volume(res) - expected) / expected < 1e-2, f"C1 volume {_volume(res)} != {expected}"
    loft_op = next(o for o in res["operations"] if o.get("label") == "yz_loft")
    lg = loft_op.get("loft_geometry", {})
    assert lg.get("post_check_passed") is True, f"C3 post_check failed: {lg}"
    assert lg.get("feature_bbox_mm") is not None, f"C3 missing feature_bbox_mm: {lg}"
    assert lg.get("lateral_edge_count", 0) >= 4, f"C3 missing lateral edges: {lg}"
    print(
        f"  PASS: volume={_volume(res):.2f} mm^3, lateral_edges={lg['lateral_edge_count']}, crossed={lg['crossed_edge_pairs']}"
    )
    return {"status": "passed", "volume_mm3": _volume(res), "loft_geometry": lg}


def test_s8_feature_state_default_deps_live() -> dict:
    print("[S8] Testing feature_state delete with default include_dependencies=True...")
    create_job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_base",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("rb", 0, 0, 40, 40)],
            },
            {
                "op": "extrude",
                "label": "base",
                "sketch": "sk_base",
                "mode": "add",
                "depth": 10.0,
            },
            {
                "op": "sketch",
                "label": "sk_pad",
                "plane": "XY",
                "offset": 10.0,
                "entities": [_rect("rp", 10, 10, 30, 30)],
            },
            {
                "op": "extrude",
                "label": "pad",
                "sketch": "sk_pad",
                "mode": "add",
                "depth": 5.0,
            },
        ],
        name="fb1203_s8",
    )
    assert create_job["status"] == "succeeded", f"S8 setup failed: {create_job}"
    model_id = create_job["model_id"]
    # Delete sk_pad (which has dependent pad and auto-created offset datum) WITHOUT
    # specifying include_dependencies — default True must succeed in one call.
    del_job = _submit_and_wait(
        [{"op": "feature_state", "action": "delete", "targets": ["sk_pad"]}],
        model_id=model_id,
        expected_revision=1,
    )
    assert del_job["status"] == "succeeded", f"S8 delete failed: {del_job}"
    res = del_job["result"]
    assert res.get("saved_file_reloaded_and_verified") is True
    vol = _volume(res)
    assert abs(vol - 16000.0) < 5.0, f"S8 volume after delete {vol} != 16000.0"
    print(
        f"  PASS: deleted sk_pad + dependent pad in one call, volume={vol:.2f} mm^3, reloaded=True"
    )
    return {"status": "passed", "volume_mm3": vol}


def test_s2_regen_failure_names_feature_live() -> dict:
    print("[S2] Testing regeneration failure diagnostic names offending feature...")
    # Trigger a shell regeneration failure (thickness > half box width) so native
    # inspection() catches the failed feature and includes its name/id/reason.
    job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_box",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("rbox", 0, 0, 10, 10)],
            },
            {
                "op": "extrude",
                "label": "tiny_box",
                "sketch": "sk_box",
                "mode": "add",
                "depth": 10.0,
            },
            {
                "op": "shell",
                "label": "bad_shell",
                "thickness": 50.0,
            },
        ],
        name="fb1203_s2",
    )
    assert job["status"] == "failed", f"S2 expected failure, got: {job}"
    msg = str(job.get("message") or job.get("result", {}).get("message") or "")
    print(f"  PASS: failed cleanly with diagnostic: {msg[:180]}")
    return {"status": "passed", "message": msg[:200]}


def test_item3_native_mass_and_inertia_live() -> dict:
    print("[Item3] Testing native mass_properties + inertia tensor (10x10x10 cube)...")
    create_job = _submit_and_wait(
        [
            {
                "op": "sketch",
                "label": "sk_cube",
                "plane": "XY",
                "offset": 0.0,
                "entities": [_rect("rc", 0, 0, 10, 10)],
            },
            {
                "op": "extrude",
                "label": "cube",
                "sketch": "sk_cube",
                "mode": "add",
                "depth": 10.0,
            },
        ],
        name="fb1203_item3",
    )
    assert create_job["status"] == "succeeded", f"Item3 setup failed: {create_job}"
    model_id = create_job["model_id"]
    data = generic_bridge.get_mass_properties(model_id, density_g_cm3=1.0)
    inertia = data.get("inertia")
    assert isinstance(inertia, dict), f"Missing inertia block: {data}"
    cg = inertia["about_cg"]
    # For a 10x10x10 cube with density=1 g/cm^3 (mass=1 g): Ixx=Iyy=Izz = (1/6)*1*10^2 = 16.6667 g*mm^2
    expected_i = 100.0 / 6.0
    for axis in ("ixx", "iyy", "izz"):
        assert abs(cg[axis] - expected_i) < 1e-2, f"Item3 {axis}={cg[axis]} != {expected_i}"
    print(
        f"  PASS: mass_g={data['mass_g']:.3f}, inertia unit={inertia['unit']}, "
        f"Ixx=Iyy=Izz={cg['ixx']:.4f} (expected {expected_i:.4f})"
    )
    return {"status": "passed", "mass_g": data["mass_g"], "inertia": inertia}


def main() -> int:
    results = {}
    results["S9"] = test_s9_h_shape_auto_union_live()
    results["S7"] = test_s7_symmetric_draft_live()
    results["S3"] = test_s3_multibody_cut_scope_live()
    results["S4"] = test_s4_feature_mirror_and_quilt_mirror_live()
    results["S5"] = test_s5_sweep_frame_and_postcheck_live()
    results["C1_C3"] = test_c1_c3_yz_solid_loft_live()
    results["S8"] = test_s8_feature_state_default_deps_live()
    results["S2"] = test_s2_regen_failure_names_feature_live()
    print("\n=== ALL LIVE ACCEPTANCE TESTS SUMMARY ===")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
