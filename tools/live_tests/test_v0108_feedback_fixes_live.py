"""Creo 10 live verification for v0.108.0 feedback fixes (BUG-348, BUG-349, BUG-350)."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.crosscad.compiler import compile_sw_graph  # noqa: E402


async def _run_plan(name: str, ops: list[dict], *, model_name: str) -> dict:
    with tempfile.TemporaryDirectory() as td:
        pf = Path(td) / f"{model_name}.json"
        pf.write_text(json.dumps(ops, ensure_ascii=False), encoding="utf-8")
        sub = await server.creo_execute_plan(
            plan_file=str(pf),
            model_name=model_name,
            replace_if_exists=True,
            verify_mode="final_reload",
            response_detail="summary",
            wait_seconds=25,
        )
    if not isinstance(sub, dict):
        raise AssertionError(f"{name} rejected: {sub}")
    job_id = sub["job_id"]
    if sub.get("status") == "running":
        final = await server.creo_get_job(job_id=job_id, detail="summary", wait_seconds=120)
    else:
        final = sub
    assert final["status"] == "succeeded", (
        f"{name} failed: {json.dumps(final, ensure_ascii=False)[:600]}"
    )
    res = final["result"]
    assert res.get("saved_file_reloaded_and_verified") is True, f"{name} not reloaded/verified"
    print(
        f"[PASS] {name}: job_id={job_id} model_id={final['model_id']} "
        f"V={res.get('volume_mm3'):.2f} mm3 bodies={res.get('counts', {}).get('bodies')} "
        f"reloaded={res.get('saved_file_reloaded_and_verified')}"
    )
    return final


async def _main() -> None:
    st = await server.creo_startup_status(retry=True)
    for _ in range(30):
        if st.get("state") == "ready" or st.get("ready") is True:
            break
        await asyncio.sleep(1.0)
        st = await server.creo_startup_status()
    assert st.get("ready") is True or st.get("state") == "ready", (
        f"Creo not ready: {st.get('state')} {st.get('message')}"
    )
    # 1. BUG-350: datum_plane(name="TOP", offset=5.0) + datum_axis(ax_plane_y, FRONT) + revolve + axis_pattern
    ops_datum_axis = [
        {
            "op": "sketch",
            "label": "sk_cyl",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "l0", "start": [0.0, 5.0], "end": [20.0, 5.0]},
                {"type": "line", "name": "l1", "start": [20.0, 5.0], "end": [20.0, 15.0]},
                {"type": "line", "name": "l2", "start": [20.0, 15.0], "end": [0.0, 15.0]},
                {"type": "line", "name": "l3", "start": [0.0, 15.0], "end": [0.0, 5.0]},
                {"type": "centerline", "name": "cl0", "start": [0.0, 5.0], "end": [20.0, 5.0]},
            ],
        },
        {"op": "revolve", "label": "rev1", "sketch": "sk_cyl", "mode": "add", "angle": 360.0},
        {
            "op": "datum_plane",
            "label": "ax_plane_y",
            "reference": {"kind": "datum_plane", "name": "TOP"},
            "offset": 5.0,
        },
        {
            "op": "datum_axis",
            "label": "off_axis",
            "references": [
                {"kind": "datum_feature", "label": "ax_plane_y"},
                {"kind": "datum_plane", "name": "FRONT"},
            ],
        },
        {
            "op": "sketch",
            "label": "sk_slot",
            "plane": {
                "origin": [0.0, 0.0, 0.0],
                "u_axis": [0.0, 0.0, -1.0],
                "v_axis": [0.0, 1.0, 0.0],
            },
            "entities": [
                {"type": "circle", "name": "c0", "center": [0.0, 13.0], "radius": 1.5},
            ],
        },
        {
            "op": "extrude",
            "label": "cut_slot",
            "sketch": "sk_slot",
            "mode": "cut",
            "direction": "positive",
            "depth": 10.0,
        },
        {
            "op": "axis_pattern",
            "label": "pat_slots",
            "leader": "cut_slot",
            "axis": {"kind": "datum_axis_feature", "label": "off_axis"},
            "count": 6,
            "full_circle": True,
        },
    ]
    res1 = await _run_plan(
        "BUG-350 datum_plane.name + datum_axis + axis_pattern",
        ops_datum_axis,
        model_name="v0108_bug350_axis",
    )

    # Also verify JPEG export with PRO_CURVE hide/restore guard on the live model
    exp = await server.creo_export_model(
        model_id=res1["model_id"],
        format="jpeg",
        jpeg_options={"view": "isometric", "fit": "tight"},
        response_detail="summary",
    )
    assert exp.get("success") is True and exp.get("preview", {}).get("file_verified") is True, (
        f"JPEG export failed: {exp}"
    )
    print(f"[PASS] BUG-350 JPEG export with curve hide guard: path={exp['preview']['path']}")

    # 2. BUG-348: CrossCAD merge_result=false -> new_body=true + combine union
    ir_graph = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.02}],
            },
            {
                "id": "b1",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "end": "blind",
                "depth": 0.02,
                "merge_result": False,
            },
            {
                "id": "sk2",
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.02],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01}],
            },
            {
                "id": "b2",
                "type": "extrude",
                "sketch": "sk2",
                "operation": "boss",
                "end": "blind",
                "depth": 0.015,
                "merge_result": False,
            },
            {
                "id": "cmb",
                "type": "combine",
                "combine_type": "add",
                "main_body": "b1",
                "tool_bodies": ["b2"],
            },
        ],
    }
    compiled = compile_sw_graph(ir_graph)
    await _run_plan(
        "BUG-348 CrossCAD merge_result=false + combine",
        compiled.raw_operations,
        model_name="v0108_bug348_mb",
    )

    print("ALL v0.108.0 LIVE CHECKS PASSED!")


if __name__ == "__main__":
    asyncio.run(_main())
