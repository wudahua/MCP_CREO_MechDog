"""Live FEAT-104 check using a new assembly with two occurrences of one source part."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from creo_mechdog import bridge, generic_bridge
from tools.live_tests.test_feat100_spatial_curves import _wait_job
from tools.live_tests.test_feedback0430_live import job_revision, run_ops
from tools.sheetmetal_live import LiveRunner


async def run(runner: LiveRunner, tag: str) -> dict:
    source = run_ops(
        [
            {
                "op": "sketch",
                "label": "source_profile",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "body", "min": [0, 0], "max": [8, 6]}],
            },
            {
                "op": "extrude",
                "label": "source_solid",
                "sketch": "source_profile",
                "depth": 4,
            },
        ],
        model_name=f"label_source_{tag}",
    )
    source_id = source["model_id"]
    source_state = generic_bridge.model_info(source_id)
    source_path = Path(source_state["part_file"])
    original_bytes = source_path.read_bytes()
    created = await runner.call("creo_new_assembly", {"model_name": f"label_asm_{tag}"})
    assembly = await _wait_job(runner, created["job_id"], "new assembly")
    assembly_id = assembly["model_id"]
    loaded = run_ops(
        [
            {
                "op": "assemble_component",
                "label": label,
                "source_model_id": source_id,
                "translation": [offset, 0, 0],
            }
            for label, offset in (("remove_me", 0), ("keep_me", 20))
        ],
        model_id=assembly_id,
        expected_revision=job_revision(assembly),
    )
    before = generic_bridge.inspect_model(assembly_id, "full", "components")["data"]["components"]
    assert {item["label"] for item in before} == {"remove_me", "keep_me"}, before
    receipt = await runner.call(
        "creo_remove_component",
        {"model_id": assembly_id, "expected_revision": job_revision(loaded), "label": "remove_me"},
    )
    removed = await _wait_job(runner, receipt["job_id"], "remove by label")
    assert removed["status"] == "succeeded", removed
    assert removed["result"]["saved_file_reloaded_and_verified"] is True, removed
    after = generic_bridge.inspect_model(assembly_id, "full", "components")["data"]["components"]
    assert after == [item for item in before if item["label"] == "keep_me"], after
    assert generic_bridge.model_info(source_id)["revision"] == source_state["revision"]
    assert source_path.read_bytes() == original_bytes
    listed = await runner.call("creo_list_models", {"status": "ready", "limit": 50})
    assert all(item["status"] == "ready" for item in listed["models"]), listed
    assert assembly_id in {item["model_id"] for item in listed["models"]}, listed
    return {
        "source_id": source_id,
        "assembly_id": assembly_id,
        "placed_job_id": loaded["job_id"],
        "removed_job_id": removed["job_id"],
        "surviving_component": after[0]["identity"],
        "unchanged_source_sha256": source_state["part_sha256"],
        "saved_file_reloaded_and_verified": True,
        "worker": bridge.worker_build_identity(),
    }


async def run_live(tag: str) -> dict:
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT)
    async with Client(params) as client:
        runner = LiveRunner(
            client, ROOT / "build" / f"feat104_{tag}_calls.json", "FEAT-104", "remove by label", tag
        )
        await runner.start()
        return await run(runner, tag)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-session-usable", action="store_true", required=True)
    parser.parse_args()
    result = asyncio.run(run_live(uuid4().hex[:10]))
    report = ROOT / "build" / f"feat104_remove_label_{result['removed_job_id'][:8]}.json"
    report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(report)
