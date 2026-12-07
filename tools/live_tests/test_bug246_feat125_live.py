"""Creo 10 live verification for BUG-246 / FEAT-125 (2026-12-06 0.59.0 feedback).

Verifies four native capabilities end-to-end with saved-reload assertions:
1. sheetmetal_flange(bend_position='bend_outside') + flange_depth_semantics + bend_allowance_mm
2. sheetmetal_bend(dry_run=True) + bend_effect + bend_allowance_mm (zero model mutation)
3. sheetmetal_attached_wall(profile=...) closed polygon pad in formed state
4. round with edge_filter(curve_type='circle', circle_radius_mm=..., z_range_mm=...)
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import bridge  # noqa: E402
from creo_mechdog import generic_bridge as general  # noqa: E402


def _run_job(
    ops,
    model_id=None,
    model_name=None,
    expected_revision=None,
    model_type="part",
    template_name=None,
):
    job = general.submit(
        ops,
        model_id=model_id,
        model_name=model_name,
        expected_revision=expected_revision,
        model_type=model_type,
        template_name=template_name,
    )
    job_id = job["job_id"]
    deadline = time.time() + 180
    while time.time() < deadline:
        rec = bridge.get_job(job_id)
        status = rec.get("status")
        if status in ("succeeded", "failed", "cancelled", "unknown_outcome"):
            return rec
        time.sleep(0.5)
    raise TimeoutError(f"Job {job_id} timed out")


def _load_native_result(rec: dict) -> dict:
    jd = rec.get("job_directory")
    if jd:
        nr = Path(jd) / "native_result.json"
        if nr.is_file():
            return json.loads(nr.read_text(encoding="utf-8"))
    return rec.get("result") or {}


def _load_aliases(rec: dict) -> dict:
    return _load_native_result(rec).get("aliases") or {}


def _load_inspection(rec: dict) -> dict:
    nr = _load_native_result(rec)
    return nr.get("inspection_summary") or nr.get("inspection") or {}


_TAG = str(int(time.time()) % 100000)


def test_1_flange_bend_outside() -> dict:
    # 41 x 151 x 2 mm blank (X in [-20.5, 20.5], Y in [-75.5, 75.5], Z in [-2, 0])
    create = _run_job(
        [],
        model_name=f"f125_fl_{_TAG}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    assert create["status"] == "succeeded", create
    mid = create["model_id"]
    rev = create["revision"]

    wall = _run_job(
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "base_wall",
                "length": 41.0,
                "width": 151.0,
                "thickness": 2.0,
                "plane": "XY",
                "direction": "negative",
                "origin": [-20.5, -75.5],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    assert wall["status"] == "succeeded", wall
    rev = wall["revision"]

    flange = _run_job(
        [
            {
                "op": "sheetmetal_flange",
                "label": "lip_left",
                "edge": {
                    "kind": "edge_geometry",
                    "endpoints_mm": [[-20.5, -75.5, 0.0], [-20.5, 75.5, 0.0]],
                    "tolerance_mm": 0.05,
                },
                "height": 6.0,
                "angle": 90.0,
                "radius": 1.905,
                "flip": False,
                "flip_thickness": False,
                "bend_position": "bend_outside",
                "y_factor": math.pi / 4.0,
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    assert flange["status"] == "succeeded", flange
    result = flange["result"]
    assert result.get("saved_file_reloaded_and_verified") is True, result
    aliases = _load_aliases(flange)
    lip = aliases["lip_left"]
    assert lip.get("bend_position") == "bend_outside", lip
    assert lip.get("flange_depth_semantics") == "total_depth_from_outer_face", lip
    assert lip.get("bend_allowance_mm", 0) > 0, lip
    bbox = lip["envelope"]["after"]
    xmin = bbox["min"][0]
    assert abs(xmin - (-24.405)) < 0.01, f"Expected bend_outside X min ~ -24.405, got {xmin}"
    return {
        "passed": True,
        "model_id": mid,
        "xmin_mm": xmin,
        "bbox": bbox,
        "bend_position": lip.get("bend_position"),
        "bend_allowance_mm": lip.get("bend_allowance_mm"),
        "saved_reloaded": result.get("saved_file_reloaded_and_verified"),
    }


def test_2_bend_dry_run() -> dict:
    create = _run_job(
        [],
        model_name=f"f125_bd_{_TAG}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    assert create["status"] == "succeeded", create
    mid = create["model_id"]
    rev = create["revision"]

    wall_and_sk = _run_job(
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "base_wall",
                "length": 100.0,
                "width": 40.0,
                "thickness": 2.0,
                "plane": "XY",
                "direction": "negative",
                "origin": [0.0, 0.0],
            },
            {
                "op": "sketch",
                "label": "bend_line_sk",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "bl", "start": [50.0, 0.0], "end": [50.0, 40.0]}
                ],
            },
        ],
        model_id=mid,
        expected_revision=rev,
    )
    assert wall_and_sk["status"] == "succeeded", wall_and_sk
    rev = wall_and_sk["revision"]

    probe = _run_job(
        [
            {
                "op": "sheetmetal_bend",
                "label": "probe_bend",
                "sketch": "bend_line_sk",
                "angle_deg": 90.0,
                "radius": 1.0,
                "fixed_side": "one",
                "direction": "one",
                "y_factor": math.pi / 4.0,
                "dry_run": True,
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    assert probe["status"] == "succeeded", probe
    nr = _load_native_result(probe)
    assert nr.get("saved_file_reloaded_and_verified") is True, nr
    bend_info = nr["operations"][0]["bend"]
    assert bend_info.get("dry_run") is True, bend_info
    assert bend_info.get("feature_deleted_after_probe") is True, bend_info
    assert "bend_effect" in bend_info and "fold_direction_world" in bend_info["bend_effect"], (
        bend_info
    )
    assert bend_info.get("bend_allowance_mm", 0) > 0, bend_info
    insp = _load_inspection(probe)
    after_bbox = insp.get("bounding_box_mm") or insp.get("bounding_box") or {}
    if "min" in after_bbox and "max" in after_bbox:
        assert abs((after_bbox["max"][2] - after_bbox["min"][2]) - 2.0) < 0.05, after_bbox
        assert abs((after_bbox["max"][0] - after_bbox["min"][0]) - 100.0) < 0.05, after_bbox
    return {
        "passed": True,
        "model_id": mid,
        "bend_effect": bend_info["bend_effect"],
        "bend_allowance_mm": bend_info["bend_allowance_mm"],
        "after_bbox_still_flat": after_bbox,
    }


def test_3_attached_wall_polygon() -> dict:
    create = _run_job(
        [],
        model_name=f"f125_ap_{_TAG}",
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    assert create["status"] == "succeeded", create
    mid = create["model_id"]
    rev = create["revision"]

    base = _run_job(
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "base_wall",
                "length": 60.0,
                "width": 40.0,
                "thickness": 2.0,
                "plane": "XY",
                "direction": "negative",
                "origin": [0.0, 0.0],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    assert base["status"] == "succeeded", base
    rev = base["revision"]

    poly = [[60.0, 5.0], [80.0, 10.0], [80.0, 30.0], [60.0, 35.0]]
    # Trapezoid area = (30 + 20) / 2 * 20 = 500 mm^2; thickness 2 mm -> +1000 mm^3
    att = _run_job(
        [
            {
                "op": "sheetmetal_attached_wall",
                "label": "ear_poly",
                "profile": poly,
                "thickness": 2.0,
                "plane": "XY",
                "direction": "negative",
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    assert att["status"] == "succeeded", att
    result = att["result"]
    assert result.get("saved_file_reloaded_and_verified") is True, result
    aliases = _load_aliases(att)
    receipt = aliases["ear_poly"]["attached_wall"]
    assert receipt["form"] == "polygon", receipt
    assert receipt["volume_status"] == "verified", receipt
    assert abs(receipt["volume_added_mm3"] - 1000.0) < 0.1, receipt
    return {
        "passed": True,
        "model_id": mid,
        "volume_added_mm3": receipt["volume_added_mm3"],
        "volume_status": receipt["volume_status"],
        "saved_reloaded": result.get("saved_file_reloaded_and_verified"),
    }


def test_4_round_edge_filter_circle() -> dict:
    # 60x60x10 block with R10 through-hole, then round the top circle edge using edge_filter
    plan = [
        {
            "op": "sketch",
            "label": "sk_plate",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "outer", "min": [-30.0, -30.0], "max": [30.0, 30.0]},
                {"type": "circle", "name": "hole", "center": [0.0, 0.0], "radius": 10.0},
            ],
        },
        {
            "op": "extrude",
            "label": "plate",
            "sketch": "sk_plate",
            "depth": 10.0,
            "mode": "add",
        },
        {
            "op": "round",
            "label": "rnd_hole_top",
            "radius": 1.0,
            "references": [
                {
                    "edge": {
                        "kind": "edge_filter",
                        "curve_type": "circle",
                        "circle_radius_mm": 10.0,
                        "z_range_mm": [9.0, 11.0],
                        "expected_count": 1,
                        "tolerance_mm": 0.05,
                    }
                }
            ],
        },
    ]
    res = _run_job(plan, model_name=f"f125_ef_{_TAG}")
    assert res["status"] == "succeeded", res
    nr = _load_native_result(res)
    assert nr.get("saved_file_reloaded_and_verified") is True, nr
    insp = _load_inspection(res)
    vol = insp.get("volume_mm3") or (insp.get("mass_properties") or {}).get("volume_mm3")
    assert vol is not None and vol < 32850.0, (
        f"Expected R1 fillet to remove material from 32858.4, got {vol}"
    )
    return {
        "passed": True,
        "model_id": res["model_id"],
        "volume_mm3": vol,
        "edge_filter_matches": nr["operations"][2].get("edge_filter_matches"),
        "saved_reloaded": nr.get("saved_file_reloaded_and_verified"),
    }


def main() -> int:
    summary = {}
    for name, fn in [
        ("flange_bend_outside", test_1_flange_bend_outside),
        ("bend_dry_run", test_2_bend_dry_run),
        ("attached_wall_polygon", test_3_attached_wall_polygon),
        ("round_edge_filter_circle", test_4_round_edge_filter_circle),
    ]:
        print(f"Running {name}...", flush=True)
        summary[name] = fn()
        print(f"  PASS: {json.dumps(summary[name], ensure_ascii=False)}", flush=True)
    print("\nALL 4 LIVE TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
