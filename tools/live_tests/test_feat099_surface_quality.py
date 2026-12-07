"""FEAT-099 live Creo acceptance: open-edge frames, two-edge seam and face smoothness.

Builds and measures four specimen groups on a live Creo session through MCP:
  1. Rectangular plate (100x60) and holed plate (100x60 with R10 centre hole):
     checks midpoint_mm, normal and inward_direction (hole edge points into
     the plate material, away from the hole centre).
  2. Two-edge seam inspection:
     - fitted coplanar strips (0 mm gap, 0 deg);
     - known 0.5 mm gap strips;
     - known 30 deg crease (planar strip + 30 deg extruded strip);
     - partial overlap (50 mm edge vs 30..80 mm edge).
  3. Face smoothness check:
     - plane (smooth=true, 0 flagged);
     - uniform R20 cylinder (smooth=true, 0 flagged, curvature ~ 0.05 1/mm);
     - locally rippled b_spline extrusion (smooth=false, hotspots near bump).

Run:
  .\\.venv\\Scripts\\python.exe tools\\live_tests\\test_feat099_surface_quality.py --confirm-session-usable
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))

from tools.sheetmetal_live import LiveRunner, unique_name  # noqa: E402
from tools.test_feedback0270_same_circle import ROOT, saved_reload  # noqa: E402

TASK = "FEAT-099 live surface quality acceptance"


def _dist3(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _dot3(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _norm3(a: list[float]) -> float:
    return math.sqrt(_dot3(a, a))


def _pick_edge_near(records: list[dict], target: list[float], tol_mm: float = 2.0) -> dict:
    best = None
    best_d = float("inf")
    for rec in records:
        mid = rec.get("midpoint_mm")
        if not isinstance(mid, list) or len(mid) != 3:
            continue
        d = _dist3(mid, target)
        if d < best_d:
            best_d = d
            best = rec
    if best is None or best_d > tol_mm:
        raise AssertionError(
            f"No open edge midpoint within {tol_mm} mm of {target} (best={best_d})"
        )
    return best


async def _wait_job(runner: LiveRunner, job_id: str, label: str) -> dict:
    deadline = time.monotonic() + 180.0
    while True:
        job = await runner.call("creo_get_job", {"job_id": job_id, "detail": "compact"})
        status = job.get("status")
        if status in ("succeeded", "failed", "aborted", "cancelled", "unknown_outcome"):
            if status != "succeeded":
                raise AssertionError(f"{label} failed: {json.dumps(job, ensure_ascii=False)}")
            return job
        if time.monotonic() > deadline:
            raise AssertionError(f"{label} timed out: job {job_id}")
        await asyncio.sleep(0.5)


async def _new_part(runner: LiveRunner, prefix: str) -> str:
    created = await runner.call(
        "creo_new_part",
        {"model_name": unique_name(prefix)},
    )
    if created.get("job_id"):
        await _wait_job(runner, created["job_id"], f"new_part({prefix})")
    return created["model_id"]


async def _revision(runner: LiveRunner, model_id: str) -> int:
    info = await runner.call("creo_inspect_model", {"model_id": model_id, "detail": "compact"})
    return int(info["revision"])


async def _exec(runner: LiveRunner, model_id: str, ops: list[dict], label: str) -> dict:
    rev = await _revision(runner, model_id)
    res = await runner.call(
        "creo_execute_plan",
        {"model_id": model_id, "operations": ops, "expected_revision": rev},
    )
    return await _wait_job(runner, res["job_id"], label)


def _quilt_ids(inspect_data: dict) -> list[int]:
    quilts = inspect_data.get("quilts") or []
    return [int(q["id"]) for q in quilts if isinstance(q, dict) and isinstance(q.get("id"), int)]


async def run_open_edge_plates(runner: LiveRunner) -> dict:
    # 1A: 100x60 rectangular plate
    rect_id = await _new_part(runner, "f099_rect")
    rect_job = await _exec(
        runner,
        rect_id,
        [
            {
                "op": "sketch",
                "label": "rect_sk",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "rect", "min": [0.0, 0.0], "max": [100.0, 60.0]}
                ],
            },
            {"op": "surface_fill", "label": "rect_plate", "sketch": "rect_sk"},
        ],
        "rect_plate",
    )
    rev_before = await _revision(runner, rect_id)
    grp = await runner.call(
        "creo_measure_surface_group",
        {"model_id": rect_id, "references": [{"kind": "quilt_feature", "label": "rect_plate"}]},
    )
    if await _revision(runner, rect_id) != rev_before:
        raise AssertionError("creo_measure_surface_group changed revision")
    recs = grp["group"]["open_edge_records"]
    if len(recs) != 4:
        raise AssertionError(f"Expected 4 open edges on rect plate, got {len(recs)}")
    for target, expected_inward in (
        ([50.0, 0.0, 0.0], [0.0, 1.0, 0.0]),
        ([50.0, 60.0, 0.0], [0.0, -1.0, 0.0]),
        ([0.0, 30.0, 0.0], [1.0, 0.0, 0.0]),
        ([100.0, 30.0, 0.0], [-1.0, 0.0, 0.0]),
    ):
        edge = _pick_edge_near(recs, target)
        if abs(abs(edge["normal"][2]) - 1.0) > 1e-3:
            raise AssertionError(f"Rect normal not along Z: {edge['normal']}")
        if _dot3(edge["inward_direction"], expected_inward) < 0.99:
            raise AssertionError(
                f"Rect inward at {target}: got {edge['inward_direction']}, expected {expected_inward}"
            )
    rect_surf_id = int(recs[0]["surface_id"])

    # 1B: 100x60 plate with R10 hole at (50, 30)
    holed_id = await _new_part(runner, "f099_hole")
    holed_job = await _exec(
        runner,
        holed_id,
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
        "holed_plate",
    )
    grp_hole = await runner.call(
        "creo_measure_surface_group",
        {"model_id": holed_id, "references": [{"kind": "quilt_feature", "label": "holed_plate"}]},
    )
    hole_recs = grp_hole["group"]["open_edge_records"]
    centre = [50.0, 30.0, 0.0]
    hole_edges = [
        r
        for r in hole_recs
        if r.get("midpoint_mm") and abs(_dist3(r["midpoint_mm"], centre) - 10.0) < 0.5
    ]
    if not hole_edges:
        raise AssertionError(f"No hole edges found on holed plate: {hole_recs}")
    for he in hole_edges:
        radial = [he["midpoint_mm"][i] - centre[i] for i in range(3)]
        radial_len = _norm3(radial)
        radial_unit = [x / radial_len for x in radial]
        dot_val = _dot3(he["inward_direction"], radial_unit)
        if dot_val < 0.98:
            raise AssertionError(
                f"Hole edge inward does not point into plate material: dot={dot_val}, "
                f"inward={he['inward_direction']}, mid={he['midpoint_mm']}"
            )

    return {
        "rect_model_id": rect_id,
        "rect_surface_id": rect_surf_id,
        "rect_open_edges": len(recs),
        "holed_model_id": holed_id,
        "hole_edge_count": len(hole_edges),
        "hole_edges_verified": [
            {
                "edge_id": e["edge_id"],
                "midpoint_mm": e["midpoint_mm"],
                "inward": e["inward_direction"],
            }
            for e in hole_edges
        ],
        "rect_saved_reloaded": saved_reload(rect_job),
        "holed_saved_reloaded": saved_reload(holed_job),
    }


async def _measure_pair(
    runner: LiveRunner,
    model_id: str,
    quilt_a: str,
    quilt_b: str,
    mid_a: list[float],
    mid_b: list[float],
) -> dict:
    ga = await runner.call(
        "creo_measure_surface_group",
        {"model_id": model_id, "references": [{"kind": "quilt_feature", "label": quilt_a}]},
    )
    gb = await runner.call(
        "creo_measure_surface_group",
        {"model_id": model_id, "references": [{"kind": "quilt_feature", "label": quilt_b}]},
    )
    ea = _pick_edge_near(ga["group"]["open_edge_records"], mid_a)
    eb = _pick_edge_near(gb["group"]["open_edge_records"], mid_b)
    rev_before = await _revision(runner, model_id)
    res = await runner.call(
        "creo_inspect_surface_quality",
        {
            "model_id": model_id,
            "edges": [
                {"kind": "edge", "id": ea["edge_id"]},
                {"kind": "edge", "id": eb["edge_id"]},
            ],
        },
    )
    if await _revision(runner, model_id) != rev_before:
        raise AssertionError("creo_inspect_surface_quality changed revision")
    return res["seam"]


async def run_seam_specimens(runner: LiveRunner) -> dict:
    # 2A: Fitted
    fit_id = await _new_part(runner, "f099_fit")
    await _exec(
        runner,
        fit_id,
        [
            {
                "op": "sketch",
                "label": "sk_a",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "a", "min": [0.0, -20.0], "max": [50.0, 0.0]}
                ],
            },
            {"op": "surface_fill", "label": "strip_a", "sketch": "sk_a"},
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "b", "min": [0.0, 0.0], "max": [50.0, 20.0]}
                ],
            },
            {"op": "surface_fill", "label": "strip_b", "sketch": "sk_b"},
        ],
        "fitted_strips",
    )
    seam_fit = await _measure_pair(
        runner, fit_id, "strip_a", "strip_b", [25.0, 0.0, 0.0], [25.0, 0.0, 0.0]
    )
    if (
        seam_fit["state"] != "joined"
        or seam_fit["max_gap_mm"] > 0.01
        or seam_fit["max_normal_angle_deg"] > 0.5
    ):
        raise AssertionError(f"Fitted seam unexpected: {seam_fit}")

    # 2B: Known 0.5 mm gap
    gap_id = await _new_part(runner, "f099_gap")
    await _exec(
        runner,
        gap_id,
        [
            {
                "op": "sketch",
                "label": "sk_a",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "a", "min": [0.0, -20.0], "max": [50.0, 0.0]}
                ],
            },
            {"op": "surface_fill", "label": "strip_a", "sketch": "sk_a"},
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "b", "min": [0.0, 0.5], "max": [50.0, 20.5]}
                ],
            },
            {"op": "surface_fill", "label": "strip_b", "sketch": "sk_b"},
        ],
        "gap_strips",
    )
    seam_gap = await _measure_pair(
        runner, gap_id, "strip_a", "strip_b", [25.0, 0.0, 0.0], [25.0, 0.5, 0.0]
    )
    if seam_gap["state"] != "gap" or abs(seam_gap["max_gap_mm"] - 0.5) > 0.02:
        raise AssertionError(f"Gap seam unexpected: {seam_gap}")

    # 2C: Known 30 deg crease (XY strip A + 30-deg extruded line strip B on YZ)
    crease_id = await _new_part(runner, "f099_crease")
    rad30 = math.radians(30.0)
    await _exec(
        runner,
        crease_id,
        [
            {
                "op": "sketch",
                "label": "sk_a",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "a", "min": [0.0, -20.0], "max": [50.0, 0.0]}
                ],
            },
            {"op": "surface_fill", "label": "strip_a", "sketch": "sk_a"},
            {
                "op": "sketch",
                "label": "sk_b_yz",
                "plane": "YZ",
                "entities": [
                    {
                        "type": "line",
                        "name": "seg",
                        "start": [0.0, 0.0],
                        "end": [20.0 * math.cos(rad30), 20.0 * math.sin(rad30)],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "strip_b",
                "sketch": "sk_b_yz",
                "depth": 50.0,
                "mode": "surface",
                "direction": "positive",
            },
        ],
        "crease_strips",
    )
    seam_crease = await _measure_pair(
        runner, crease_id, "strip_a", "strip_b", [25.0, 0.0, 0.0], [25.0, 0.0, 0.0]
    )
    if (
        seam_crease["state"] != "crease"
        or seam_crease["max_gap_mm"] > 0.02
        or abs(seam_crease["max_normal_angle_deg"] - 30.0) > 0.5
    ):
        raise AssertionError(f"Crease seam unexpected: {seam_crease}")

    # 2D: Partial overlap (0..50 vs 30..80)
    part_id = await _new_part(runner, "f099_partial")
    await _exec(
        runner,
        part_id,
        [
            {
                "op": "sketch",
                "label": "sk_a",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "a", "min": [0.0, -20.0], "max": [50.0, 0.0]}
                ],
            },
            {"op": "surface_fill", "label": "strip_a", "sketch": "sk_a"},
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "b", "min": [30.0, 0.0], "max": [80.0, 20.0]}
                ],
            },
            {"op": "surface_fill", "label": "strip_b", "sketch": "sk_b"},
        ],
        "partial_strips",
    )
    seam_partial = await _measure_pair(
        runner, part_id, "strip_a", "strip_b", [25.0, 0.0, 0.0], [55.0, 0.0, 0.0]
    )
    cov0 = seam_partial["coverage"][0]["covered_length_mm"]
    if not (16.0 <= cov0 <= 23.0):
        raise AssertionError(f"Partial overlap coverage unexpected: {seam_partial['coverage']}")

    return {
        "fitted": {
            "state": seam_fit["state"],
            "max_gap_mm": seam_fit["max_gap_mm"],
            "max_normal_angle_deg": seam_fit["max_normal_angle_deg"],
            "paired_samples": seam_fit["paired_samples"],
        },
        "gap_0p5mm": {
            "state": seam_gap["state"],
            "max_gap_mm": seam_gap["max_gap_mm"],
            "worst_gap_mm": seam_gap["worst_gap_mm"],
            "max_normal_angle_deg": seam_gap["max_normal_angle_deg"],
        },
        "crease_30deg": {
            "state": seam_crease["state"],
            "max_gap_mm": seam_crease["max_gap_mm"],
            "max_normal_angle_deg": seam_crease["max_normal_angle_deg"],
            "worst_angle": seam_crease["worst_angle"],
        },
        "partial_overlap": {
            "state": seam_partial["state"],
            "paired_samples": seam_partial["paired_samples"],
            "coverage": seam_partial["coverage"],
        },
    }


async def run_smoothness_specimens(
    runner: LiveRunner, rect_model_id: str, rect_surface_id: int
) -> dict:
    # 3A: Plane
    plane_res = await runner.call(
        "creo_inspect_surface_quality",
        {"model_id": rect_model_id, "faces": [{"kind": "surface", "id": rect_surface_id}]},
    )
    plane_face = plane_res["smoothness"]["faces"][0]
    if not plane_face["smooth"] or plane_face["flagged_pairs"] != 0:
        raise AssertionError(f"Plane flagged unexpectedly: {plane_face}")

    # 3B: Uniform R20 cylinder
    cyl_id = await _new_part(runner, "f099_cyl")
    await _exec(
        runner,
        cyl_id,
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
                        "radius": 20.0,
                        "start_angle": 0.0,
                        "end_angle": 120.0,
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "cyl_surf",
                "sketch": "arc_sk",
                "depth": 40.0,
                "mode": "surface",
                "direction": "positive",
            },
        ],
        "cyl_surf",
    )
    cyl_grp = await runner.call(
        "creo_measure_surface_group",
        {"model_id": cyl_id, "references": [{"kind": "quilt_feature", "label": "cyl_surf"}]},
    )
    cyl_surf_id = int(cyl_grp["group"]["faces"][0]["surface_id"])
    cyl_res = await runner.call(
        "creo_inspect_surface_quality",
        {"model_id": cyl_id, "faces": [{"kind": "surface", "id": cyl_surf_id}]},
    )
    cyl_face = cyl_res["smoothness"]["faces"][0]
    if not cyl_face["smooth"] or cyl_face["flagged_pairs"] != 0:
        raise AssertionError(f"Cylinder flagged unexpectedly: {cyl_face}")
    if abs(cyl_face["max_abs_curvature_per_mm"] - 0.05) > 0.005:
        raise AssertionError(f"Cylinder curvature unexpected: {cyl_face}")

    # 3C: Locally rippled b_spline extrusion
    rip_id = await _new_part(runner, "f099_ripple")
    pts = [
        [0.0, 0.0],
        [15.0, 0.0],
        [30.0, 0.0],
        [43.0, 0.0],
        [47.0, 0.3],
        [50.0, 1.0],
        [53.0, 0.3],
        [57.0, 0.0],
        [70.0, 0.0],
        [85.0, 0.0],
        [100.0, 0.0],
    ]
    await _exec(
        runner,
        rip_id,
        [
            {
                "op": "sketch",
                "label": "rip_sk",
                "plane": "XY",
                "entities": [{"type": "b_spline", "name": "rip", "control_points": pts}],
            },
            {
                "op": "extrude",
                "label": "rip_surf",
                "sketch": "rip_sk",
                "depth": 40.0,
                "mode": "surface",
                "direction": "positive",
            },
        ],
        "ripple_surf",
    )
    rip_grp = await runner.call(
        "creo_measure_surface_group",
        {"model_id": rip_id, "references": [{"kind": "quilt_feature", "label": "rip_surf"}]},
    )
    rip_surf_id = int(rip_grp["group"]["faces"][0]["surface_id"])
    rip_res = await runner.call(
        "creo_inspect_surface_quality",
        {
            "model_id": rip_id,
            "faces": [{"kind": "surface", "id": rip_surf_id}],
            "smoothness_density": 25,
        },
    )
    rip_face = rip_res["smoothness"]["faces"][0]
    if rip_face["smooth"] or rip_face["flagged_pairs"] <= 0 or not rip_face["hotspots"]:
        raise AssertionError(f"Ripple face was not flagged: {rip_face}")
    # Verify hotspot x sits near the bump around x=50
    top_hot = rip_face["hotspots"][0]["point_mm"]
    if not (35.0 <= top_hot[0] <= 65.0):
        raise AssertionError(f"Ripple hotspot far from x=50 bump: {top_hot}")

    return {
        "plane": {
            "smooth": plane_face["smooth"],
            "flagged_pairs": plane_face["flagged_pairs"],
            "max_abs_curvature_per_mm": plane_face["max_abs_curvature_per_mm"],
        },
        "cylinder_r20": {
            "smooth": cyl_face["smooth"],
            "flagged_pairs": cyl_face["flagged_pairs"],
            "max_abs_curvature_per_mm": cyl_face["max_abs_curvature_per_mm"],
        },
        "ripple": {
            "smooth": rip_face["smooth"],
            "flagged_pairs": rip_face["flagged_pairs"],
            "max_jump_per_mm": rip_face["max_jump_per_mm"],
            "top_hotspot": rip_face["hotspots"][0],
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
            "open-edge frames, two-edge seam inspection and face smoothness",
            f"feat099_{int(time.time())}",
        )
        await runner.start()
        try:
            plates = await run_open_edge_plates(runner)
            seams = await run_seam_specimens(runner)
            smoothness = await run_smoothness_specimens(
                runner, plates["rect_model_id"], plates["rect_surface_id"]
            )
        finally:
            runner.finish()
    return {
        "task": TASK,
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "plates": plates,
        "seams": seams,
        "smoothness": smoothness,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=TASK)
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--output", default=str(ROOT / "build" / "feat099_live_report.json"))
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
