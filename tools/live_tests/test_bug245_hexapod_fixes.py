"""Live Creo 10 regression test for BUG-245 (2026-12-06 hexapod report fixes).

Verifies on live Creo 10.0.0.0:
1. Mixed extrude + geometry_selector round mirror (P07-like) and chained
   multi-reference mirror (P09-like: f_n11 -> f_n12) both succeed with exact
   symmetric volume and saved_file_reloaded_and_verified=True.
2. Circular hole rim chamfer using point_mm on the Creo cylinder seam vertex
   ([0, 0, -3.5]) filters out the internal cylinder seam edge and chamfers the
   full 360 deg rim cleanly.
3. Assembly inspection exposes paginated section='component_bounds' and
   section='component_cylindrical_axes' with per-component bounding_box_mm.
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import bridge, generic_bridge


def _run_plan(
    name: str, operations: list[dict], model_type: str = "part", timeout: int = 90
) -> dict:
    receipt = generic_bridge.submit(
        operations=operations,
        model_name=name,
        model_type=model_type,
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
    stamp = str(int(time.time()))[-6:]

    # Case 1: Mixed extrude + geometry_selector round mirror AND chained multi-ref mirror
    # Base plate 40x20x4 (V=3200), two corner lugs on +X,+Z and -X,-Z via chained mirror,
    # plus a mixed mirror of a boss + round across YZ.
    mirror_ops = [
        {
            "op": "sketch",
            "label": "sk_base",
            "plane": "XZ",
            "offset": 0.0,
            "entities": [{"type": "rectangle", "name": "b", "min": [-20, -10], "max": [20, 10]}],
        },
        {
            "op": "extrude",
            "label": "base",
            "sketch": "sk_base",
            "mode": "add",
            "direction": "negative",
            "depth": 4.0,
        },
        {
            "op": "sketch",
            "label": "sk_pocket",
            "plane": "XZ",
            "offset": 4.0,
            "entities": [{"type": "rectangle", "name": "p", "min": [-16, -8], "max": [-12, -4]}],
        },
        {
            "op": "extrude",
            "label": "f_pock",
            "sketch": "sk_pocket",
            "mode": "cut",
            "direction": "positive",
            "depth": 2.0,
        },
        {
            "op": "sketch",
            "label": "sk_hole",
            "plane": "XZ",
            "offset": 4.0,
            "entities": [{"type": "circle", "name": "h", "center": [-14, -6], "radius": 1.0}],
        },
        {
            "op": "extrude",
            "label": "f_hole",
            "sketch": "sk_hole",
            "mode": "cut",
            "direction": "positive",
            "depth": 4.0,
        },
        {
            "op": "mirror",
            "label": "f_m1",
            "plane": {"kind": "datum_plane", "axis": "x"},
            "references": [
                {"kind": "feature", "label": "f_pock"},
                {"kind": "feature", "label": "f_hole"},
            ],
        },
        {
            "op": "mirror",
            "label": "f_m2",
            "plane": {"kind": "datum_plane", "axis": "z"},
            "references": [
                {"kind": "feature", "label": "f_pock"},
                {"kind": "feature", "label": "f_hole"},
                {"kind": "feature", "label": "f_m1"},
            ],
        },
        {
            "op": "sketch",
            "label": "sk_lug",
            "plane": "XZ",
            "offset": 4.0,
            "entities": [{"type": "rectangle", "name": "l", "min": [4, -3], "max": [8, 3]}],
        },
        {
            "op": "extrude",
            "label": "f_lug",
            "sketch": "sk_lug",
            "mode": "add",
            "direction": "negative",
            "depth": 4.0,
        },
        {
            "op": "round",
            "label": "f_rnd",
            "size": 1.0,
            "references": [
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "point_mm": [8.0, 8.0, 0.0],
                        "tolerance_mm": 0.5,
                    }
                }
            ],
        },
        {
            "op": "mirror",
            "label": "f_m3",
            "plane": {"kind": "datum_plane", "axis": "x"},
            "references": [
                {"kind": "feature", "label": "f_rnd"},
                {"kind": "feature", "label": "f_lug"},
            ],
        },
    ]
    j_mir = _run_plan(f"t_bug245_mir_{stamp}", mirror_ops)
    res_mir = j_mir.get("result") or {}
    insp_mir = res_mir.get("inspection_summary") or {}
    assert j_mir.get("status") == "succeeded", j_mir
    assert res_mir.get("saved_file_reloaded_and_verified") is True, res_mir
    # Expected volume:
    # base: 40*20*4 = 3200
    # 4 pockets (4x4x2 = 32 each) + 4 lower-half holes (pi*1^2*2 each)
    # + 2 lugs (4*6*4 = 96 each) - 2 top-edge R1 rounds (length 6, area 1 - pi/4 each)
    expected_v_mir = 3200.0 - 4 * (32.0 + math.pi * 2.0) + 2 * (96.0 - 6.0 * (1.0 - math.pi / 4.0))
    vol_mir = float(insp_mir["volume_mm3"])
    assert abs(vol_mir - expected_v_mir) < 0.05, f"vol_mir={vol_mir} vs {expected_v_mir}"
    cg_mir = insp_mir["center_of_gravity"]
    assert abs(cg_mir[0]) < 1e-4 and abs(cg_mir[2]) < 1e-4, f"asymmetric cg: {cg_mir}"

    # Case 2: Circular hole rim chamfer using point_mm on the Creo seam vertex [0, 0, -3.5]
    hole_ops = [
        {
            "op": "sketch",
            "label": "sk_blk",
            "plane": "XZ",
            "offset": 0.0,
            "entities": [
                {"type": "rectangle", "name": "r", "min": [-10, -10], "max": [10, 10]},
                {"type": "circle", "name": "c", "center": [0, 0], "radius": 3.5},
            ],
        },
        {
            "op": "extrude",
            "label": "blk",
            "sketch": "sk_blk",
            "mode": "add",
            "direction": "negative",
            "depth": 5.0,
        },
        {
            "op": "chamfer",
            "label": "ch_rim",
            "size": 0.5,
            "references": [
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "point_mm": [0.0, 0.0, -3.5],
                        "tolerance_mm": 0.5,
                    }
                }
            ],
        },
    ]
    j_hole = _run_plan(f"t_bug245_seam_{stamp}", hole_ops)
    res_hole = j_hole.get("result") or {}
    insp_hole = res_hole.get("inspection_summary") or {}
    assert j_hole.get("status") == "succeeded", j_hole
    assert res_hole.get("saved_file_reloaded_and_verified") is True, res_hole
    # Volume of 20x20x5 block minus R3.5 through-hole minus 0.5x45deg chamfer on R3.5 rim:
    # Chamfer frustum delta = pi * h/3 * (R2^2 + R2*R1 + R1^2) - pi * R1^2 * h
    # with R1=3.5, R2=4.0, h=0.5 -> 2.879793 mm3
    r1, r2, h = 3.5, 4.0, 0.5
    chamfer_dv = math.pi * h / 3.0 * (r2 * r2 + r2 * r1 + r1 * r1) - math.pi * r1 * r1 * h
    expected_v_hole = (400.0 - math.pi * r1 * r1) * 5.0 - chamfer_dv
    vol_hole = float(insp_hole["volume_mm3"])
    assert abs(vol_hole - expected_v_hole) < 0.05, f"vol_hole={vol_hole} vs {expected_v_hole}"

    # Case 3: Assembly component_bounds & component_cylindrical_axes sections
    asm_ops = [
        {
            "op": "assemble_component",
            "label": "c1",
            "source_model_id": j_hole["model_id"],
            "placement": "fixed",
            "translation": [0.0, 0.0, 0.0],
        },
        {
            "op": "assemble_component",
            "label": "c2",
            "source_model_id": j_hole["model_id"],
            "placement": "fixed",
            "translation": [25.0, 0.0, 0.0],
        },
    ]
    j_asm = _run_plan(f"t_bug245_asm_{stamp}", asm_ops, model_type="assembly")
    res_asm = j_asm.get("result") or {}
    assert j_asm.get("status") == "succeeded", j_asm
    assert res_asm.get("saved_file_reloaded_and_verified") is True, res_asm
    cb_page = generic_bridge.inspect_model(
        j_asm["model_id"], detail="full", section="component_bounds", limit=10
    )
    assert cb_page["total_count"] == 2, cb_page
    assert len(cb_page["data"]["component_bounds"]) == 2
    assert all("bounding_box_mm" in item for item in cb_page["data"]["component_bounds"])
    ca_page = generic_bridge.inspect_model(
        j_asm["model_id"], detail="full", section="component_cylindrical_axes", limit=10
    )
    assert ca_page["total_count"] >= 2, ca_page

    print(
        json.dumps(
            {
                "passed": True,
                "case1_mirror": {
                    "job_id": j_mir["job_id"],
                    "volume_mm3": vol_mir,
                    "expected_mm3": expected_v_mir,
                    "cg_mm": cg_mir,
                    "saved_file_reloaded_and_verified": res_mir.get(
                        "saved_file_reloaded_and_verified"
                    ),
                },
                "case2_seam_chamfer": {
                    "job_id": j_hole["job_id"],
                    "volume_mm3": vol_hole,
                    "expected_mm3": expected_v_hole,
                    "saved_file_reloaded_and_verified": res_hole.get(
                        "saved_file_reloaded_and_verified"
                    ),
                },
                "case3_asm_sections": {
                    "job_id": j_asm["job_id"],
                    "component_bounds_count": cb_page["total_count"],
                    "component_axes_count": ca_page["total_count"],
                    "saved_file_reloaded_and_verified": res_asm.get(
                        "saved_file_reloaded_and_verified"
                    ),
                },
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
