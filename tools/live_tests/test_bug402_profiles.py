"""Run explicitly with --live. Build new Creo parts and verify both free-form cap chains."""

import argparse
import asyncio
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))


def cases():
    pts = [
        [
            23.12345 * math.cos(t) + 2.1 * math.cos(3 * t),
            18.23456 * math.sin(t) + 1.1 * math.sin(2 * t),
        ]
        for t in [i * math.pi / 40 for i in range(80)]
    ]
    return [
        dict(type="circle", center=[0, 0], radius=15),
        dict(type="spline", points=pts, closed=True),
        dict(type="spline", points=pts + [pts[0]], closed=True),
        dict(type="polyline", points=pts, closed=True),
        dict(type="b_spline", control_points=pts, periodic=True, degree=3, knots=list(range(81))),
    ]


async def main():
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters
    from test_surface_chain import merged_closed_plan

    from tools.live_tests.test_surface_loft_multisection import (
        operation_of,
        saved_verified,
        submit,
        wait_ready,
    )

    async with Client(
        StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT))
    ) as client:
        assert (await wait_ready(client))["connected"]
        for index, entity in enumerate(cases()):
            for mode in ("auto", "autodim"):
                plan = [
                    dict(
                        op="sketch",
                        label="outline",
                        plane="XY",
                        dimensioning=mode,
                        entities=[dict(entity, name="rim")],
                    ),
                    dict(op="surface_fill", label="lid", sketch="outline"),
                ]
                state = await submit(client, plan)
                print(index, mode, state.get("job_id"), state.get("status"), flush=True)
                assert state["status"] == "succeeded" and saved_verified(state)
                cap = operation_of(state, "surface_fill")
                assert cap["quilt_id"] >= 0
                if index == 0:
                    assert abs(cap["surface_area_mm2"] - 225 * math.pi) < 0.01
            if index in (1, 4):
                plan = merged_closed_plan()
                for op in plan[:2]:
                    op["entities"] = [dict(entity, name="rim")]
                state = await submit(client, plan)
                print(index, "solid", state.get("job_id"), flush=True)
                assert state["status"] == "succeeded" and saved_verified(state)
                assert operation_of(state, "solidify")["succeeded"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    asyncio.run(main())
