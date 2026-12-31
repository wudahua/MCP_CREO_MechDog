"""FEAT-282 live analytical reference and fail-closed probes, serial Creo channel."""

import asyncio
import json
import math
from pathlib import Path

from creo_mechdog import server
from examples.ps5_dualsense.v52_fit_check import job


async def main():
    cylinder = job(
        [
            dict(
                op="sketch",
                label="disk",
                plane="XY",
                entities=[dict(type="circle", name="c", center=[0, 0], radius=5)],
            ),
            dict(
                op="extrude",
                label="shaft",
                sketch="disk",
                mode="add",
                direction="positive",
                depth=10,
            ),
        ]
    )
    part = cylinder["model_id"]
    surface = await server.creo_inspect_surface_quality(
        part,
        queries=[
            dict(origin=[0, 0, 20], direction=[0, 0, -1]),
            dict(target_point=[6, 8, 5]),
            dict(origin=[15, 15, 20], direction=[0, 0, -1]),
            dict(target_point=[0, 0, 5]),
        ],
    )
    assert surface["revision"] == cylinder["revision"]
    a, b, miss, tie = surface["evaluations"]
    assert a["point_mm"] == [0, 0, 10] and a["normal"] == [0, 0, 1]
    assert b["hit"] and abs(b["min_curvature_radius_mm"] - 5) < 1e-4
    assert math.dist(b["point_mm"], [3, 4, 5]) < 1e-4 and abs(b["normal"][0] - 0.6) < 1e-6
    assert not miss["hit"] and tie["reason"] == "ambiguous_hit"
    asm = job(
        [
            dict(
                op="assemble_component",
                placement="fixed",
                label=k,
                translation=[x, 0, 0],
                source_model_id=part,
            )
            for k, x in zip(["left", "middle", "right"], [0, 10.25, 18])
        ],
        model_type="assembly",
    )
    gaps = await server.creo_check_interference(
        asm["model_id"],
        pairs=[
            dict(a="left", b="middle", min_ok_mm=0.3, max_ok_mm=0.6),
            dict(a="middle", b="right", min_ok_mm=0.1, max_ok_mm=0.6),
            dict(a="left", b="right", min_ok_mm=0.1, max_ok_mm=0.6),
        ],
    )
    assert gaps["interference_count"] == 1
    a, b, c = gaps["clearances"]
    assert abs(a["min_distance_mm"] - 0.25) < 1e-4 and a["clearance_status"] == "too_close"
    assert b["status"] == "interference" and b["min_distance_mm"] == 0
    assert c["clearance_status"] == "floating_gap"
    path = await server.creo_check_interference(
        asm["model_id"], pairs=[dict(a=a["path_a"], b=a["path_b"])]
    )
    assert abs(path["clearances"][0]["min_distance_mm"] - 0.25) < 1e-4
    assert asm["revision"] == path["revision"] == gaps["revision"]
    report = dict(
        cylinder_job=cylinder["job_id"],
        assembly_job=asm["job_id"],
        surface=surface,
        gaps=gaps,
        path=path,
        server=await server.creo_server_info(),
        session=await server.creo_session_status(),
    )
    Path("build/feat282_analytic.json").write_text(json.dumps(report, default=str), encoding="utf8")

    print(surface["job_id"], gaps["job_id"], path["job_id"])


if __name__ == "__main__":
    asyncio.run(main())
