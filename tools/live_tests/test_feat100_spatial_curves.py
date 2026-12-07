"""FEAT-100 live Creo acceptance: 3D point-list curves (IBL), two-projection
curves, and surface-curve projection/trim + UV prototype.

Run:
  .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feat100_spatial_curves.py --confirm-session-usable
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))

from tools.sheetmetal_live import LiveRunner, unique_name  # noqa: E402
from tools.test_feedback0270_same_circle import ROOT, saved_reload  # noqa: E402

TASK = "FEAT-100 live spatial curves acceptance"


async def _wait_job(runner: LiveRunner, job_id: str, label: str) -> dict:
    deadline = time.monotonic() + 180.0
    while True:
        job = await runner.call("creo_get_job", {"job_id": job_id, "detail": "full"})
        status = job.get("status")
        if status in ("succeeded", "failed", "aborted", "cancelled", "unknown_outcome"):
            if status != "succeeded":
                raise AssertionError(f"{label} failed: {json.dumps(job, ensure_ascii=False)}")
            return job
        if time.monotonic() > deadline:
            raise AssertionError(f"{label} timed out: job {job_id}")
        await asyncio.sleep(0.5)


async def _revision(runner: LiveRunner, model_id: str) -> int:
    info = await runner.call("creo_inspect_model", {"model_id": model_id, "detail": "compact"})
    return int(info["revision"])


async def _new_part(runner: LiveRunner, prefix: str) -> str:
    created = await runner.call("creo_new_part", {"model_name": unique_name(prefix)})
    if created.get("job_id"):
        await _wait_job(runner, created["job_id"], f"new_part({prefix})")
    return created["model_id"]


async def _exec(runner: LiveRunner, model_id: str, ops: list[dict], label: str) -> dict:
    rev = await _revision(runner, model_id)
    res = await runner.call(
        "creo_execute_plan",
        {"model_id": model_id, "operations": ops, "expected_revision": rev},
    )
    return await _wait_job(runner, res["job_id"], label)


def _op_result(job: dict, op_name: str) -> dict:
    for entry in (job.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == op_name:
            return entry
    raise AssertionError(f"Missing {op_name} result in job {job.get('job_id')}")


async def run_part1_ibl_points(runner: LiveRunner) -> dict:
    model_id = await _new_part(runner, "f100_ibl")
    pts = [
        [0.0, 0.0, 0.0],
        [20.0, 12.0, 6.0],
        [40.0, 18.0, 15.0],
        [60.0, 4.0, 22.0],
    ]
    rev = await _revision(runner, model_id)
    sub = await runner.call(
        "creo_curve_from_points",
        {
            "model_id": model_id,
            "expected_revision": rev,
            "label": "ibl_3d",
            "points": pts,
            "closed": False,
        },
    )
    job = await _wait_job(runner, sub["job_id"], "curve_from_points")
    op = _op_result(job, "curve_from_points")
    if op["max_point_error_mm"] is None or op["max_point_error_mm"] > 1e-3:
        raise AssertionError(f"Point error too large: {op}")
    if not op.get("temp_ibl_removed"):
        raise AssertionError("Temporary IBL file was not removed")
    if not saved_reload(job):
        raise AssertionError("curve_from_points model was not saved and reloaded")

    # Build a swept surface using the IBL 3D curve feature_id as trajectory (works on Creo 10 & 12)
    curve_id = int(op["curve_id"])
    feat_id = int(op["feature_id"])
    sweep_job = await _exec(
        runner,
        model_id,
        [
            {
                "op": "sweep",
                "label": "surf_from_ibl",
                "trajectory": feat_id,
                "profile": [
                    {"type": "line", "name": "sec", "start": [0.0, -5.0], "end": [0.0, 5.0]}
                ],
                "mode": "surface",
            },
        ],
        "surf_from_ibl",
    )
    if not saved_reload(sweep_job):
        raise AssertionError("surf_from_ibl not saved and reloaded")
    insp_q = await runner.call(
        "creo_inspect_model",
        {"model_id": model_id, "detail": "full", "section": "quilts"},
    )
    quilts = (insp_q.get("data") or {}).get("quilts") or []
    if not quilts or not (quilts[0].get("area_mm2") and quilts[0]["area_mm2"] > 0.0):
        raise AssertionError(f"Swept surface from IBL curve produced no quilt area: {quilts}")
    return {
        "model_id": model_id,
        "curve_id": curve_id,
        "curve_length_mm": op["curve_length_mm"],
        "max_point_error_mm": op["max_point_error_mm"],
        "point_errors_mm": op["point_errors_mm"],
        "saved_reloaded_after_ibl": saved_reload(job),
        "surface_area_mm2": quilts[0]["area_mm2"],
        "saved_reloaded_after_surface": saved_reload(sweep_job),
    }


async def run_part2_two_projections(runner: LiveRunner) -> dict:
    model_id = await _new_part(runner, "f100_2proj")
    await _exec(
        runner,
        model_id,
        [
            {
                "op": "sketch",
                "label": "sk_front",
                "plane": "XY",
                "entities": [
                    {
                        "type": "b_spline",
                        "name": "f_curve",
                        "control_points": [[0.0, 0.0], [20.0, 15.0], [40.0, 10.0], [60.0, 0.0]],
                    }
                ],
            },
            {
                "op": "sketch",
                "label": "sk_side",
                "plane": "XZ",
                "entities": [
                    {"type": "line", "name": "s_line", "start": [0.0, 0.0], "end": [60.0, 20.0]}
                ],
            },
        ],
        "two_proj_sketches",
    )
    rev = await _revision(runner, model_id)
    sub = await runner.call(
        "creo_curve_two_projections",
        {
            "model_id": model_id,
            "expected_revision": rev,
            "label": "spatial_2proj",
            "first_sketch": "sk_front",
            "second_sketch": "sk_side",
        },
    )
    job = await _wait_job(runner, sub["job_id"], "curve_two_projections")
    op = _op_result(job, "curve_two_projections")
    len_before = op["curve_length_mm"]
    if not len_before or len_before <= 0.0:
        raise AssertionError(f"Invalid two-projection length: {op}")

    proj_feat_id = int(op["feature_id"])
    # Sweep a 10 mm line along the associative two-projection curve before sketch edit
    await _exec(
        runner,
        model_id,
        [
            {
                "op": "sweep",
                "label": "sw_before",
                "trajectory": proj_feat_id,
                "profile": [{"type": "line", "name": "s", "start": [0.0, -5.0], "end": [0.0, 5.0]}],
                "mode": "surface",
            }
        ],
        "sw_before",
    )
    q1 = await runner.call(
        "creo_inspect_model", {"model_id": model_id, "detail": "full", "section": "quilts"}
    )
    area_before = float((q1.get("data") or {})["quilts"][0]["area_mm2"])

    # Find the 20.0 dimension on sk_side and update it to 40.0 via set_sketch_dimensions
    sdims_page = await runner.call(
        "creo_inspect_model",
        {"model_id": model_id, "detail": "full", "section": "sketch_dimensions"},
    )
    dim_id = None
    for sd in (sdims_page.get("data") or {}).get("sketch_dimensions") or []:
        if isinstance(sd, dict) and abs(float(sd.get("value", 0.0)) - 20.0) < 1e-3:
            dim_id = int(sd["id"])
            break
    if dim_id is None:
        raise AssertionError(f"Could not find 20.0 dimension on sk_side: {sdims_page}")

    await _exec(
        runner,
        model_id,
        [
            {
                "op": "set_sketch_dimensions",
                "sketch": "sk_side",
                "values": {str(dim_id): 40.0},
            }
        ],
        "set_sk_side_dim",
    )
    q2 = await runner.call(
        "creo_inspect_model", {"model_id": model_id, "detail": "full", "section": "quilts"}
    )
    area_after = float((q2.get("data") or {})["quilts"][0]["area_mm2"])
    if not (area_after > area_before + 50.0):
        raise AssertionError(
            f"Two-projection curve did not grow after sketch edit: area_before={area_before}, area_after={area_after}"
        )
    return {
        "model_id": model_id,
        "curve_id": op["curve_id"],
        "branch_count": op["branch_count"],
        "multiple_branches": op["multiple_branches"],
        "length_before_mm": len_before,
        "sweep_area_before_mm2": area_before,
        "sweep_area_after_sketch_edit_mm2": area_after,
        "saved_reloaded": saved_reload(job),
    }


async def run_part3_surface_curves(runner: LiveRunner) -> dict:
    # 3A: Project a sketch onto a cylindrical surface and trim it
    model_id = await _new_part(runner, "f100_srf")
    cyl_job = await _exec(
        runner,
        model_id,
        [
            {
                "op": "sketch",
                "label": "arc_sk",
                "plane": "XY",
                "entities": [
                    {
                        "type": "arc",
                        "name": "cyl_arc",
                        "center": [0.0, 0.0],
                        "radius": 30.0,
                        "start_angle": 30.0,
                        "end_angle": 150.0,
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "cyl_quilt",
                "sketch": "arc_sk",
                "depth": 40.0,
                "mode": "surface",
                "direction": "positive",
            },
            {
                "op": "datum_plane",
                "label": "proj_dir",
                "reference": {"kind": "datum_plane", "axis": "y", "offset": 0.0},
                "offset": 0.0,
            },
            {
                "op": "sketch",
                "label": "cut_sk",
                "plane": "XZ",
                "entities": [
                    {"type": "line", "name": "cut_l", "start": [-30.0, 10.0], "end": [30.0, 30.0]}
                ],
            },
        ],
        "cyl_and_cut_sk",
    )
    insp = await runner.call(
        "creo_inspect_model",
        {"model_id": model_id, "detail": "full", "section": "quilts"},
    )
    q_list = (insp.get("data") or {}).get("quilts") or []
    quilt_id = int(q_list[0]["quilt_id"])
    area_before = float(q_list[0]["area_mm2"])
    # Find cut_sk curve id from creo_inspect_model(section="feature_geometry")
    cut_feat_id = int((cyl_job.get("result") or {})["operations"][3]["feature_id"])
    fg_page = await runner.call(
        "creo_inspect_model",
        {"model_id": model_id, "detail": "full", "section": "feature_geometry"},
    )
    cut_curve_id = None
    for item in (fg_page.get("data") or {}).get("feature_geometry") or []:
        if (
            isinstance(item, dict)
            and item.get("feature_id") == cut_feat_id
            and item.get("type") == 62
        ):
            cut_curve_id = int(item["id"])
            break
    if cut_curve_id is None:
        raise AssertionError(f"Could not find curve geometry item for cut_sk ({cut_feat_id})")
    rev = await _revision(runner, model_id)
    proj_sub = await runner.call(
        "creo_project_curve",
        {
            "model_id": model_id,
            "expected_revision": rev,
            "label": "proj_on_cyl",
            "target": {"kind": "quilt", "id": quilt_id},
            "source": {"kind": "curve", "id": cut_curve_id},
            "direction_ref": {"kind": "datum_feature", "label": "proj_dir"},
            "side": "negative",
        },
    )
    proj_job = await _wait_job(runner, proj_sub["job_id"], "project_curve")
    proj_op = _op_result(proj_job, "project_curve")
    proj_curve_id = int(proj_op["curve_id"])

    trim_job = await _exec(
        runner,
        model_id,
        [
            {
                "op": "surface_trim",
                "label": "trim_by_proj",
                "target": {"kind": "quilt", "id": quilt_id},
                "tool": {"kind": "curve", "id": proj_curve_id},
                "keep_side": "one",
            }
        ],
        "trim_by_proj",
    )
    insp_after = await runner.call(
        "creo_inspect_model",
        {"model_id": model_id, "detail": "full", "section": "quilts"},
    )
    q_after = (insp_after.get("data") or {}).get("quilts") or []
    area_after = float(q_after[0]["area_mm2"])
    if not (0.0 < area_after < area_before):
        raise AssertionError(f"Trim area unexpected: before={area_before}, after={area_after}")

    # 3B: UV-point prototype on a holed planar plate (crossing the hole)
    uv_model = await _new_part(runner, "f100_uv")
    await _exec(
        runner,
        uv_model,
        [
            {
                "op": "sketch",
                "label": "hole_sk",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "outer", "min": [0.0, 0.0], "max": [100.0, 60.0]},
                    {"type": "circle", "name": "hole", "center": [50.0, 30.0], "radius": 10.0},
                ],
            },
            {"op": "surface_fill", "label": "holed_plate", "sketch": "hole_sk"},
        ],
        "uv_holed_plate",
    )
    grp = await runner.call(
        "creo_measure_surface_group",
        {"model_id": uv_model, "references": [{"kind": "quilt_feature", "label": "holed_plate"}]},
    )
    surf_id = int(grp["group"]["faces"][0]["surface_id"])
    uv_job = await _exec(
        runner,
        uv_model,
        [
            {
                "op": "curve_from_surface_uv",
                "label": "uv_proto",
                "surface": {"kind": "surface", "id": surf_id},
                "uv_points": [[10.0, 30.0], [50.0, 30.0], [90.0, 30.0]],
            }
        ],
        "curve_from_surface_uv",
    )
    uv_op = _op_result(uv_job, "curve_from_surface_uv")
    if uv_op["outside_contour_count"] < 1:
        raise AssertionError(f"Expected hole crossing to report outside_contour_count>=1: {uv_op}")
    return {
        "proj_model_id": model_id,
        "projected_curve_id": proj_curve_id,
        "area_before_mm2": area_before,
        "area_after_trim_mm2": area_after,
        "trim_saved_reloaded": saved_reload(trim_job),
        "uv_prototype": {
            "model_id": uv_model,
            "surface_id": surf_id,
            "curve_id": uv_op["curve_id"],
            "outside_contour_count": uv_op["outside_contour_count"],
            "max_point_error_mm": uv_op["max_point_error_mm"],
            "associative_to_parent_surface": uv_op["associative_to_parent_surface"],
        },
    }


async def run_live(output: Path) -> dict:
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    started = time.monotonic()
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT)
    async with Client(params, read_timeout_seconds=300) as client:
        runner = LiveRunner(
            client,
            output,
            TASK,
            "IBL point-list curve, two-projection curve, and surface projection/trim + UV prototype",
            f"feat100_{int(time.time())}",
        )
        await runner.start()
        try:
            part1 = await run_part1_ibl_points(runner)
            part2 = await run_part2_two_projections(runner)
            part3 = await run_part3_surface_curves(runner)
        finally:
            runner.finish()
    return {
        "task": TASK,
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "part1_ibl_points": part1,
        "part2_two_projections": part2,
        "part3_surface_curves": part3,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=TASK)
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--output", default=str(ROOT / "build" / "feat100_live_report.json"))
    args = parser.parse_args(argv)
    if not args.confirm_session_usable:
        print("Pass --confirm-session-usable to run live Creo acceptance.")
        return 2
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report = asyncio.run(run_live(out_path))
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
