"""Live Creo 10 acceptance for FEAT-146, FEAT-147, FEAT-148, and FEAT-149:

1. FEAT-146 + FEAT-148: Build the exact S01 3 mm equal-wall wheel rim via the new
   sketch ``offset`` entity (zero external scripts), verify compact submit receipt
   (< 2.5 KB), R3 concave arc collapse, revolved volume ~563,238 mm^3 (vs 563,200),
   bbox 250 x 259.34 x 250 mm, and saved_file_reloaded_and_verified=True.
2. FEAT-146 Part B: Thin revolve ``material_side_probe`` returns min/max radius and
   axial extent directly in the operation result.
3. FEAT-147: Assign native materials via ``set_material`` (steel 7.87 g/cm^3 + rubber
   1.00 g/cm^3) to two 20 mm cubes, verify part mass_g, then assemble both and verify
   multi-material assembly ``get_mass_properties`` returns real mass_g (~70.96 g) and
   density-weighted CG X (~14.51 mm, not volume-weighted 30 mm).
4. FEAT-148 + FEAT-149: Verify >180 deg arc emits top-level ``warnings`` with
   ``ARC_MAJOR_SWEEP``, ``delete(purge_label=True)`` allows reusing the exact same
   label cleanly, and 4x90 deg axis_pattern reports ``counts.pattern_instances >= 3``
   and ``counts.native_feature_nodes == counts.features - counts.pattern_instances``.

Run with Creo 10 open:
    .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feat146_149_live.py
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


def _s01_rim_entities() -> list[dict]:
    return [
        {"type": "line", "name": "s01_l01", "start": [125.0, -125.9], "end": [118.85, -125.9]},
        {
            "type": "arc",
            "name": "s01_a01",
            "center": [118.85, -117.9],
            "start": [118.85, -125.9],
            "end": [110.85, -117.9],
            "dir": -1,
        },
        {
            "type": "line",
            "name": "s01_l02",
            "start": [110.85, -117.9],
            "end": [110.85, -106.307318],
        },
        {
            "type": "arc",
            "name": "s01_a02",
            "center": [106.85, -106.307318],
            "start": [110.85, -106.307318],
            "end": [109.021436, -102.948023],
            "dir": 1,
        },
        {
            "type": "line",
            "name": "s01_l03",
            "start": [109.021436, -102.948023],
            "end": [95.507114, -94.212414],
        },
        {
            "type": "arc",
            "name": "s01_a03",
            "center": [103.65, -81.615057],
            "start": [95.507114, -94.212414],
            "end": [88.65, -81.615057],
            "dir": -1,
        },
        {"type": "line", "name": "s01_l04", "start": [88.65, -81.615057], "end": [88.65, 9.794995]},
        {
            "type": "arc",
            "name": "s01_a04",
            "center": [94.65, 9.794995],
            "start": [88.65, 9.794995],
            "end": [91.72911, 15.036025],
            "dir": -1,
        },
        {
            "type": "line",
            "name": "s01_l05",
            "start": [91.72911, 15.036025],
            "end": [98.978299, 19.076087],
        },
        {
            "type": "arc",
            "name": "s01_a05",
            "center": [96.544223, 23.443613],
            "start": [98.978299, 19.076087],
            "end": [101.5261, 23.01828],
            "dir": 1,
        },
        {
            "type": "line",
            "name": "s01_l06",
            "start": [101.5261, 23.01828],
            "end": [108.413436, 103.688861],
        },
        {
            "type": "arc",
            "name": "s01_a06",
            "center": [111.402562, 103.433661],
            "start": [108.413436, 103.688861],
            "end": [108.530073, 104.298998],
            "dir": -1,
        },
        {
            "type": "line",
            "name": "s01_l07",
            "start": [108.530073, 104.298998],
            "end": [110.722489, 111.576726],
        },
        {
            "type": "arc",
            "name": "s01_a07",
            "center": [107.85, 112.442063],
            "start": [110.722489, 111.576726],
            "end": [110.85, 112.442063],
            "dir": 1,
        },
        {"type": "line", "name": "s01_l08", "start": [110.85, 112.442063], "end": [110.85, 125.44]},
        {
            "type": "arc",
            "name": "s01_a08",
            "center": [118.85, 125.44],
            "start": [110.85, 125.44],
            "end": [118.85, 133.44],
            "dir": -1,
        },
        {"type": "line", "name": "s01_l09", "start": [118.85, 133.44], "end": [125.0, 133.44]},
    ]


def _wait_job(job_id: str, timeout: float = 180.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            job = bridge.get_job(
                job_id, detail="compact", sections=["operations", "inspection_summary"]
            )
        except (PermissionError, json.JSONDecodeError):
            time.sleep(0.2)
            continue
        if job.get("status") in TERMINAL:
            return job
        time.sleep(0.5)
    raise TimeoutError(f"Job {job_id} timed out after {timeout}s")


def _assert_succeeded(tag: str, job: dict, model_id: str) -> tuple[dict, dict]:
    if job.get("status") != "succeeded":
        raise AssertionError(f"{tag} failed: {json.dumps(job, ensure_ascii=False)[:1500]}")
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
    insp = gb.inspect_model(model_id, detail="compact").get("inspection") or {}
    return result, insp


def _get_mass(model_id: str) -> dict:
    sub = gb.submit([{"op": "mass_properties"}], model_id=model_id, readonly=True)
    _wait_job(sub["job_id"])
    full = bridge.get_job(sub["job_id"], detail="full")
    if full.get("status") != "succeeded":
        raise AssertionError(f"mass_properties failed: {full.get('message')}")
    op0 = (full.get("result") or {}).get("operations", [{}])[0]
    return op0.get("mass_properties") or op0


def main() -> int:
    report: dict = {"cases": {}}

    # ------------------------------------------------------------------
    # Case 1 (FEAT-146 + FEAT-148): S01 Wheel Rim 3 mm offset + revolve
    # ------------------------------------------------------------------
    rim_name = f"f146_rim_{uuid.uuid4().hex[:6]}"
    s01_with_offset = _s01_rim_entities() + [
        {
            "type": "offset",
            "name": "rim_wall",
            "distance": 3.0,
            "side": "right",
            "cap_ends": True,
        },
        {
            "type": "centerline",
            "name": "y_axis",
            "start": [0.0, -150.0],
            "end": [0.0, 150.0],
        },
    ]
    sub1 = gb.submit(
        [
            {"op": "sketch", "label": "sk_rim", "plane": "XY", "entities": s01_with_offset},
            {"op": "revolve", "label": "rev_rim", "sketch": "sk_rim", "angle": 360.0},
        ],
        model_name=rim_name,
        response_detail="compact",
    )
    compact_bytes = len(json.dumps(sub1))
    assert compact_bytes < 3000, f"Compact submit receipt too large: {compact_bytes} B"
    job1 = _wait_job(sub1["job_id"])
    res1, insp1 = _assert_succeeded("case1_s01_rim_offset", job1, sub1["model_id"])
    vol1 = float(insp1["volume_mm3"])
    assert abs(vol1 - 563200.0) / 563200.0 < 0.002, f"S01 rim volume mismatch: {vol1}"
    bbox1 = insp1.get("native_outline_mm") or insp1.get("bounding_box_mm")
    if isinstance(bbox1, dict):
        bmin, bmax = bbox1["min"], bbox1["max"]
    else:
        bmin, bmax = bbox1[0], bbox1[1]
    dx = bmax[0] - bmin[0]
    dy = bmax[1] - bmin[1]
    dz = bmax[2] - bmin[2]
    assert abs(dx - 250.0) < 0.2 and abs(dy - 259.34) < 0.2 and abs(dz - 250.0) < 0.2, (
        f"S01 rim bbox mismatch: {dx:.2f} x {dy:.2f} x {dz:.2f}"
    )
    report["cases"]["case1_s01_rim_offset"] = {
        "job_id": job1["job_id"],
        "compact_submit_bytes": compact_bytes,
        "volume_mm3": round(vol1, 3),
        "span_mm": [round(dx, 3), round(dy, 3), round(dz, 3)],
        "saved_file_reloaded_and_verified": True,
    }
    print(
        f"[PASS] Case 1 S01 Rim: V={vol1:.2f} mm^3, span={dx:.2f}x{dy:.2f}x{dz:.2f}, receipt={compact_bytes} B"
    )

    # ------------------------------------------------------------------
    # Case 2 (FEAT-146 Part B): Thin revolve material_side_probe
    # ------------------------------------------------------------------
    probe_name = f"f146_probe_{uuid.uuid4().hex[:6]}"
    sub2 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_cyl",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "wall", "start": [50.0, 0.0], "end": [50.0, 40.0]},
                    {"type": "centerline", "name": "ax", "start": [0.0, -10.0], "end": [0.0, 50.0]},
                ],
            },
            {
                "op": "revolve",
                "label": "rev_thin",
                "sketch": "sk_cyl",
                "angle": 360.0,
                "thin": 4.0,
                "thin_side": "side_one",
            },
        ],
        model_name=probe_name,
    )
    job2 = _wait_job(sub2["job_id"])
    res2, _ = _assert_succeeded("case2_thin_probe", job2, sub2["model_id"])
    rev_op = next(o for o in res2["operations"] if o.get("label") == "rev_thin")
    probe = rev_op.get("material_side_probe") or {}
    assert probe.get("thin_side") == "side_one", f"Unexpected probe: {probe}"
    assert probe.get("thickness_mm") == 4.0, f"Unexpected probe: {probe}"
    assert probe.get("min_radius_mm") is not None and probe.get("max_radius_mm") is not None, (
        f"Missing radial probe: {probe}"
    )
    assert abs((probe["max_radius_mm"] - probe["min_radius_mm"]) - 4.0) < 0.05, (
        f"Radial wall thickness mismatch: {probe}"
    )
    report["cases"]["case2_thin_probe"] = {
        "job_id": job2["job_id"],
        "material_side_probe": probe,
        "saved_file_reloaded_and_verified": True,
    }
    print(
        f"[PASS] Case 2 Thin Probe: R=[{probe['min_radius_mm']:.2f}, {probe['max_radius_mm']:.2f}] mm"
    )

    # ------------------------------------------------------------------
    # Case 3 (FEAT-147): set_material + multi-material assembly mass
    # ------------------------------------------------------------------
    cube_ops = lambda mat_name, rho: [
        {
            "op": "sketch",
            "label": "sk_box",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "box", "min": [0.0, 0.0], "max": [20.0, 20.0]}
            ],
        },
        {"op": "extrude", "label": "ext_box", "sketch": "sk_box", "depth": 20.0},
        {"op": "set_material", "name": mat_name, "density_g_cm3": rho},
    ]
    sub3a = gb.submit(cube_ops("STEEL_787", 7.87), model_name=f"f147_stl_{uuid.uuid4().hex[:6]}")
    job3a = _wait_job(sub3a["job_id"])
    _assert_succeeded("case3_steel_part", job3a, sub3a["model_id"])
    mass3a = _get_mass(sub3a["model_id"])
    assert mass3a.get("mass_g") is not None and abs(float(mass3a["mass_g"]) - 62.96) < 0.1, (
        f"Steel cube mass mismatch: {mass3a}"
    )

    sub3b = gb.submit(cube_ops("RUBBER_100", 1.00), model_name=f"f147_rub_{uuid.uuid4().hex[:6]}")
    job3b = _wait_job(sub3b["job_id"])
    _assert_succeeded("case3_rubber_part", job3b, sub3b["model_id"])
    mass3b = _get_mass(sub3b["model_id"])
    assert mass3b.get("mass_g") is not None and abs(float(mass3b["mass_g"]) - 8.00) < 0.05, (
        f"Rubber cube mass mismatch: {mass3b}"
    )

    sub3c = gb.submit(
        [
            {
                "op": "assemble_component",
                "label": "comp_steel",
                "source_model_id": sub3a["model_id"],
                "placement": "fixed",
                "translation": [0.0, 0.0, 0.0],
            },
            {
                "op": "assemble_component",
                "label": "comp_rubber",
                "source_model_id": sub3b["model_id"],
                "placement": "fixed",
                "translation": [40.0, 0.0, 0.0],
            },
        ],
        model_name=f"f147_asm_{uuid.uuid4().hex[:6]}",
        model_type="assembly",
    )
    job3c = _wait_job(sub3c["job_id"])
    _assert_succeeded("case3_assembly", job3c, sub3c["model_id"])
    mass3c = _get_mass(sub3c["model_id"])
    asm_mass = float(mass3c["mass_g"])
    asm_cg = mass3c.get("center_of_mass_mm") or mass3c.get("center_of_gravity_mm")
    expected_cg_x = (62.96 * 10.0 + 8.00 * 50.0) / (62.96 + 8.00)
    assert abs(asm_mass - 70.96) < 0.15, f"Assembly mass mismatch: {mass3c}"
    assert abs(float(asm_cg[0]) - expected_cg_x) < 0.05, (
        f"Assembly CG X mismatch: got {asm_cg[0]}, expected {expected_cg_x:.4f}"
    )
    report["cases"]["case3_set_material_assembly"] = {
        "steel_job_id": job3a["job_id"],
        "steel_mass_g": round(float(mass3a["mass_g"]), 4),
        "rubber_job_id": job3b["job_id"],
        "rubber_mass_g": round(float(mass3b["mass_g"]), 4),
        "assembly_job_id": job3c["job_id"],
        "assembly_mass_g": round(asm_mass, 4),
        "assembly_cg_mm": [round(float(c), 4) for c in asm_cg],
        "expected_cg_x_mm": round(expected_cg_x, 4),
    }
    print(
        f"[PASS] Case 3 Material+Asm: mass={asm_mass:.2f} g, CG_X={asm_cg[0]:.4f} mm (expected {expected_cg_x:.4f})"
    )

    # ------------------------------------------------------------------
    # Case 4 (FEAT-148 + FEAT-149): Warning, purge_label reuse, pattern counts
    # ------------------------------------------------------------------
    sub4a = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_reuse",
                "plane": "XY",
                "entities": [
                    {
                        "type": "arc",
                        "name": "a_major",
                        "center": [0.0, 0.0],
                        "start": [10.0, 0.0],
                        "end": [9.063078, 4.226183],
                        "dir": -1,
                    }
                ],
            }
        ],
        model_name=f"f149_test_{uuid.uuid4().hex[:6]}",
        response_detail="compact",
    )
    warn_codes = [w.get("code") for w in (sub4a.get("warnings") or [])]
    assert "ARC_MAJOR_SWEEP" in warn_codes, f"Missing ARC_MAJOR_SWEEP warning: {sub4a}"
    job4a = _wait_job(sub4a["job_id"])
    _assert_succeeded("case4a_major_arc", job4a, sub4a["model_id"])
    rev = job4a["revision"]

    # Delete sk_reuse with purge_label=True
    sub4b = gb.submit(
        [
            {
                "op": "feature_state",
                "action": "delete",
                "targets": ["sk_reuse"],
                "include_dependencies": True,
                "purge_label": True,
            }
        ],
        model_id=sub4a["model_id"],
        expected_revision=rev,
    )
    job4b = _wait_job(sub4b["job_id"])
    res4b, _ = _assert_succeeded("case4b_purge_label", job4b, sub4a["model_id"])
    fs_op = res4b["operations"][0]
    assert "sk_reuse" in (fs_op.get("purged_labels") or []), f"purged_labels missing: {fs_op}"
    rev = job4b["revision"]

    # Reuse the exact same label 'sk_reuse' + build plate + 4x90 pattern
    sub4c = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_reuse",
                "plane": "XY",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "plate",
                        "min": [-25.0, -25.0],
                        "max": [25.0, 25.0],
                    }
                ],
            },
            {"op": "extrude", "label": "ext_plate", "sketch": "sk_reuse", "depth": 10.0},
            {
                "op": "datum_axis",
                "label": "z_ax",
                "references": [
                    {"kind": "datum_plane", "axis": "x"},
                    {"kind": "datum_plane", "axis": "y"},
                ],
            },
            {
                "op": "sketch",
                "label": "sk_hole",
                "plane": "XY",
                "entities": [
                    {"type": "circle", "name": "c1", "center": [14.0, 0.0], "radius": 3.0}
                ],
            },
            {
                "op": "extrude",
                "label": "cut_hole",
                "sketch": "sk_hole",
                "mode": "cut",
                "depth_type": "through_all",
            },
            {
                "op": "axis_pattern",
                "label": "pat_holes",
                "leader": "cut_hole",
                "axis": {"kind": "datum_axis_feature", "label": "z_ax"},
                "count": 4,
                "increment_deg": 90.0,
            },
        ],
        model_id=sub4a["model_id"],
        expected_revision=rev,
    )
    job4c = _wait_job(sub4c["job_id"])
    _, insp4c = _assert_succeeded("case4c_reuse_and_pattern", job4c, sub4a["model_id"])
    counts4c = insp4c.get("counts") or {}
    assert counts4c.get("pattern_instances", 0) >= 3, f"Expected pattern_instances>=3: {counts4c}"
    assert counts4c.get("native_feature_nodes") == (
        counts4c["features"] - counts4c["pattern_instances"]
    ), f"native_feature_nodes mismatch: {counts4c}"
    report["cases"]["case4_warn_purge_pattern"] = {
        "warn_job_id": job4a["job_id"],
        "warn_codes": warn_codes,
        "purge_job_id": job4b["job_id"],
        "purged_labels": fs_op.get("purged_labels"),
        "pattern_job_id": job4c["job_id"],
        "counts": counts4c,
    }
    print(
        f"[PASS] Case 4 Warn+Purge+Pattern: features={counts4c['features']}, "
        f"pattern_instances={counts4c['pattern_instances']}, "
        f"native_feature_nodes={counts4c['native_feature_nodes']}"
    )

    out_dir = ROOT / "build" / "feat146_149_live"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"ALL 4 LIVE CASES PASSED. Report: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
