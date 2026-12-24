"""Creo 10 public MCP acceptance for the FEAT-233 Profile 1.1 subset."""

import asyncio
import json
import math
import sys
import uuid
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.unit.test_crosscad_surface_exchange import graph  # noqa: E402

CASES = (
    "surface_revolve",
    "surface_sweep",
    "surface_fill",
    "surface_offset",
    "reverse_offset",
    "trim_surface",
)


def verify(case, job):
    result = job["result"]
    assert result["creo_release_numeric"] == 42
    assert result["saved_file_reloaded_and_verified"] is True
    sm = result["inspection_summary"]
    assert sm["healthy"]
    if case == "trim_surface":
        op = result["operations"][-1]
        assert abs(op["area_before_mm2"] - 800) < 0.01 and abs(op["area_after_mm2"] - 600) < 0.01
        assert op["keep_near_point"]["projection_kept"] is True
        return
    # Thicken 1 mm per side to measure an otherwise open surface as a solid.
    if case in ("surface_revolve", "surface_sweep"):
        volume = math.pi * (11**2 - 9**2) * 30
        lo, hi = (
            ([-11, 0, -11], [11, 30, 11])
            if case == "surface_revolve"
            else ([-11, -11, 0], [11, 11, 30])
        )
    else:
        volume = 1600
        z = {"surface_offset": 5, "reverse_offset": -5, "surface_fill": 0}[case]
        lo, hi = [0, 0, z - 1], [40, 20, z + 1]
    assert abs(sm["volume_mm3"] - volume) < 0.01, sm["volume_mm3"]
    box = sm["bounding_box_mm"]
    assert math.dist(box["min"], lo) < 0.01 and math.dist(box["max"], hi) < 0.01, box


async def run(cases):
    out = ROOT / "build" / ("feat233_" + uuid.uuid4().hex[:10])
    out.mkdir()
    print(out, flush=True)

    def save(key, data):
        (out / f"{key}.json").write_text(json.dumps(data, indent=2), encoding="utf8")

    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT)
    async with Client(params, read_timeout_seconds=240) as client:

        async def call(tool, **params):
            reply = await client.call_tool(tool, params)
            if reply.is_error:
                raise RuntimeError(str(reply.content)[:1500])
            return reply.structured_content

        info = await call("creo_server_info")
        cursor = None
        while True:
            page = await call(
                "creo_capabilities", detail="full", section="runtime", cursor=cursor, limit=200
            )
            info.update({item["key"]: item["value"] for item in page["entries"]})
            cursor = page.get("next_cursor")
            if not cursor:
                break
        save("runtime", info)
        assert Path(info["code_root"]) == ROOT and Path(info["server_entry"]) == ROOT / "server.py"
        assert (
            Path(info["python_executable"]) == Path(sys.executable)
            and not info["source_changed_since_startup"]
        )
        async with asyncio.timeout(180):
            while True:
                status = await call("creo_startup_status")
                if status.get("connected") and status["state"] == "ready":
                    break
                if status["state"] in ("busy", "failed", "unknown"):
                    raise RuntimeError(status)
                await asyncio.sleep(1)
        for case in cases:
            assert case in CASES
            g = graph("surface_offset" if case == "reverse_offset" else case, measure=True)
            if case == "reverse_offset":
                g["nodes"][-2]["reversed"] = True
            g["model_name"] = "f233_" + uuid.uuid4().hex[:10]
            save(case + "_input", g)
            receipt = await call(
                "creo_execute_ir",
                ir=g,
                wait_seconds=0,
                response_detail="compact",
                verify_mode="final_reload",
            )
            save(case + "_receipt", receipt)
            assert receipt["ir_compilation"]["profile_version"] == "1.1.0"
            while True:
                job = await call(
                    "creo_get_job", job_id=receipt["job_id"], detail="poll", wait_seconds=60
                )
                if job["status"] not in ("running", "queued"):
                    break
            save(case, job)
            print(case, job["job_id"], job["status"], job.get("message"), flush=True)
            assert job["status"] == "succeeded"
            verify(case, job)
            print(case, "verified", flush=True)


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1:] or CASES))
