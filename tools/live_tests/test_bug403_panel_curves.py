"""Exercise Creo 10 curve-only import feature IDs through the resident panel."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def verified(state):
    assert state["status"] == "succeeded", state.get("message")
    print(state["job_id"], flush=True)
    receipt = json.loads(
        (ROOT / "jobs" / state["job_id"] / "native_result.json").read_text(encoding="utf-8")
    )
    assert (
        receipt["saved_file_reloaded_and_verified"] and receipt["post_reload_window"]["is_current"]
    )
    return receipt["operations"]


async def main():
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    from tools.live_tests.test_surface_loft_multisection import call_tool, submit, wait_ready

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "server.py")],
        cwd=str(ROOT),
        env=dict(os.environ, CREO_MCP_TOOL_PROFILE="full"),
    )
    async with Client(params) as client:
        assert (await wait_ready(client)).get("connected")
        assert (await call_tool(client, "creo_callback_status", {"detail": "full"})).get(
            "readiness"
        ) == "ready"
        curves = [
            dict(
                op="curve_from_points",
                label=f"curve{i}",
                points=[[x, 0, i * 10] for x in (0, 20, 40)],
            )
            for i in range(3)
        ]
        base = await submit(client, curves)
        sections = [dict(feature_id=o["feature_id"], open_confirmed=True) for o in verified(base)]
        loft = dict(
            op="surface_loft",
            label="skin",
            sections=sections,
            creation_route="resident_panel",
            interpolation="smooth",
        )
        result = await submit(client, [loft], base["model_id"], base["revision"])
        op = verified(result)[0]
        assert op["panel"]["selected"] == 3 and op["quilt_count"] == 1
        assert abs(op["surface_area_mm2"] - 800) < 0.01
        for label, first, code in (
            (
                "wrong_type",
                dict(feature_id=op["feature_id"], open_confirmed=True),
                "PANEL_CURVE_API_ERROR",
            ),
            ("repeat_owner", dict(label="curve0", open_confirmed=True), "PANEL_DUPLICATE_FEATURE"),
        ):
            invalid = dict(loft, label=label, sections=[first, sections[0]])
            refused = await submit(client, [invalid], result["model_id"], result["revision"])
            print(label, refused.get("job_id"), refused.get("status"), flush=True)
            assert refused["status"] == "failed", refused.get("message")
            failure = json.loads(
                (ROOT / "jobs" / refused["job_id"] / "native_result.json").read_text(
                    encoding="utf-8"
                )
            )
            assert failure["message"].startswith(code)
            assert failure["model_unchanged"] and failure["mutation_state"] == "not_modified"
            assert failure["operations"][0]["panel_preopen"]["no_dialog_opened"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    asyncio.run(main())
