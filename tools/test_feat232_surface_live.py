"""FEAT-232 Creo-only live regression. Creates three fresh parts over public MCP."""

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
from tests.unit.test_crosscad_surface_extensions import solid_probe  # noqa: E402


def verify(kind, job):
    assert job["status"] == "succeeded", job.get("message")
    result = job["result"]
    assert (
        result["saved_file_reloaded_and_verified"] is True and result["creo_release_numeric"] == 42
    )
    op = result["operations"][-1]
    summary = result["inspection_summary"]
    assert summary["healthy"]
    if kind == "surface_loft":
        assert abs(summary["volume_mm3"] - 1600) < 0.01
        box = summary["bounding_box_mm"]
        for field, expected in (("min", [0, -1, 0]), ("max", [40, 1, 20])):
            assert math.dist(box[field], expected) < 0.01
    elif kind == "trim_surface":
        assert abs(op["area_before_mm2"] - 800) < 0.01
        assert abs(op["area_after_mm2"] - 600) < 0.01
        assert op["keep_near_point"]["projection_kept"] is True
    else:
        assert abs(op["curve_length_mm"] - math.sqrt(2644)) < 0.001
        assert op["max_point_error_mm"] < 0.001
        assert sorted(op["endpoints_mm"]) == [[0, 0, 0], [30, 40, 12]]


async def run():
    out = ROOT / "build" / ("feat232_" + uuid.uuid4().hex[:10])
    out.mkdir()
    print(out, flush=True)

    def save(key, data):
        (out / f"{key}.json").write_text(json.dumps(data, indent=2), encoding="utf8")

    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT)
    async with Client(params, read_timeout_seconds=240) as client:

        async def call(tool, **args):
            reply = await client.call_tool(tool, args)
            if reply.is_error:
                raise RuntimeError(str(reply.content)[:1800])
            return reply.structured_content

        info = await call("creo_server_info")
        cursor = None
        while True:
            page = await call(
                "creo_capabilities", detail="full", section="runtime", cursor=cursor, limit=200
            )
            info.update({row["key"]: row["value"] for row in page["entries"]})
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
                startup = await call("creo_startup_status")
                if startup.get("connected") and startup["state"] == "ready":
                    break
                if startup["state"] in ("failed", "busy", "unknown"):
                    raise RuntimeError(str(startup))
                await asyncio.sleep(1)
        jobs = {}
        for kind in ("surface_loft", "trim_surface", "sketch_3d"):
            g = solid_probe(kind)
            g["model_name"] = "f232_" + uuid.uuid4().hex[:10]
            save(kind + "_input", g)
            receipt = await call(
                "creo_execute_ir",
                ir=g,
                wait_seconds=0,
                response_detail="compact",
                verify_mode="final_reload",
            )
            save(kind + "_receipt", receipt)
            while True:
                job = await call(
                    "creo_get_job", job_id=receipt["job_id"], detail="poll", wait_seconds=60
                )
                if job["status"] not in ("running", "queued"):
                    break
            save(kind, job)
            print(kind, job["job_id"], job["status"], job.get("message"), flush=True)
            jobs[kind] = job
            if job["status"] != "succeeded":
                raise RuntimeError(job.get("message"))
        for kind, job in jobs.items():
            verify(kind, job)
            print(kind, "verified")


if __name__ == "__main__":
    asyncio.run(run())
