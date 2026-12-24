"""Creo-only FEAT-231 acceptance with new models over public MCP stdio."""

import asyncio
import json
import sys
import uuid
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.unit.test_crosscad_sheetmetal import sheet_graph  # noqa: E402


async def run():
    report = ROOT / "build" / ("feat231_" + uuid.uuid4().hex[:10])
    report.mkdir()
    print(report, flush=True)
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT)
    async with Client(params, read_timeout_seconds=240) as client:

        async def call(tool, **args):
            reply = await client.call_tool(tool, args)
            if reply.is_error:
                raise RuntimeError(str(reply.content)[:1200])
            return reply.structured_content

        info = await call("creo_server_info")
        cursor = None
        while True:
            page = await call(
                "creo_capabilities", detail="full", section="runtime", limit=200, cursor=cursor
            )
            info.update({e["key"]: e["value"] for e in page["entries"]})
            cursor = page.get("next_cursor")
            if not cursor:
                break
        (report / "runtime.json").write_text(json.dumps(info, indent=2), encoding="utf8")
        print(
            {
                k: info.get(k)
                for k in (
                    "code_root",
                    "server_entry",
                    "python_executable",
                    "source_changed_since_startup",
                )
            },
            flush=True,
        )
        assert (
            Path(info["code_root"]).resolve() == ROOT and not info["source_changed_since_startup"]
        )
        async with asyncio.timeout(180):
            while True:
                startup = await call("creo_startup_status")
                if startup["state"] == "ready" and startup.get("connected"):
                    break
                if startup["state"] in ("failed", "busy", "unknown"):
                    raise RuntimeError(str(startup))
                await asyncio.sleep(1)
        for mode, size, volume in [
            ("wall", [200, 100, 1], 20000),
            ("flange", [200, 100, 25], 22336),
            ("bend", [80, 100, 122], 20000),
        ]:
            graph = sheet_graph(mode)
            graph["model_name"] = "f231_" + mode + "_" + uuid.uuid4().hex[:8]
            receipt = await call(
                "creo_execute_ir",
                ir=graph,
                verify_mode="final_reload",
                response_detail="compact",
                wait_seconds=0,
            )
            (report / f"{mode}_receipt.json").write_text(
                json.dumps(receipt, indent=2), encoding="utf8"
            )
            assert (
                receipt["ir_compilation"]["preflight_warnings"][0][
                    "flat_length_equivalence_guaranteed"
                ]
                is False
            )
            if mode == "bend":
                assert receipt["ir_compilation"]["saved_sketch_stage"][
                    "saved_file_reloaded_and_verified"
                ]
            while True:
                job = await call(
                    "creo_get_job", job_id=receipt["job_id"], detail="poll", wait_seconds=60
                )
                if job["status"] not in ("running", "queued"):
                    break
            (report / f"{mode}.json").write_text(json.dumps(job, indent=2), encoding="utf8")
            print(mode, job["job_id"], job["status"], job.get("message"), flush=True)
            assert job["status"] == "succeeded"
            result = job["result"]
            assert (
                result["saved_file_reloaded_and_verified"] and result["creo_release_numeric"] == 42
            )
            sm = result["inspection_summary"]
            assert sm["healthy"] and sm["model_type"] == "sheetmetal"
            box = sm["bounding_box_mm"]
            print(box, sm["volume_mm3"], flush=True)
            assert all(abs(a - b) < 0.2 for a, b in zip(box["size"], size, strict=True))
            assert abs(sm["volume_mm3"] / volume - 1) < 0.003
            if mode == "bend":
                assert abs(box["min"][0]) < 0.01 and box["min"][2] < -120


if __name__ == "__main__":
    asyncio.run(run())
