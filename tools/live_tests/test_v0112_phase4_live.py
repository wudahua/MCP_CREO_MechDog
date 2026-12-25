"""Creo 10 live verification for Phase 4 (v0.112.0): FEAT-021 & FEAT-236.

Verifies:
1. FEAT-021: Submit a real modeling job -> cancel mid-flight with auto_recover=True
   -> confirm zero zombie creo_worker processes, toolkit.lock free, channel ready
   -> immediately submit and complete a normal modeling job with
   saved_file_reloaded_and_verified=True.
2. FEAT-236: Verify legacy creo-ir/1.0 is rejected offline with
   IR_SCHEMA_VERSION_REMOVED and crosscad-ir/1.0 executes live on Creo 10 with
   saved_file_reloaded_and_verified=True.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path

from pydantic import TypeAdapter

from creo_mechdog import server
from creo_mechdog.schema import Operation

_OPS_ADAPTER = TypeAdapter(list[Operation])

ROOT = Path(__file__).resolve().parents[2]
RUN_TAG = str(int(time.time()))[-6:]


def _count_creo_worker_processes() -> int:
    proc = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq creo_worker.exe", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    )
    return sum(1 for line in (proc.stdout or "").splitlines() if "creo_worker.exe" in line.lower())


async def _ensure_creo_ready() -> None:
    st = await server.creo_startup_status(retry=True)
    if st.get("state") == "ready":
        return
    for _ in range(45):
        st = await server.creo_startup_status()
        if st.get("state") == "ready":
            return
        if st.get("state") in ("failed", "not_ready"):
            await server.creo_startup_status(retry=True)
        await asyncio.sleep(1.0)
    raise RuntimeError(f"Creo did not become ready: {st}")


async def _wait_job(sub: dict, name: str, timeout: float = 120.0) -> dict:
    jid = sub["job_id"]
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        st = await server.creo_get_job(jid, detail="compact")
        if st.get("status") in ("succeeded", "failed", "error", "cancelled", "unknown_outcome"):
            return st
        await asyncio.sleep(0.5)
    raise TimeoutError(f"{name} timed out waiting for {jid}")


async def _verify_feat021() -> dict:
    # Build a multi-op plan (20 features) so it stays active long enough to cancel cleanly mid-flight.
    ops = [
        {
            "op": "sketch",
            "label": "sk_base",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "r0", "min": [0.0, 0.0], "max": [40.0, 30.0]}
            ],
        },
        {"op": "extrude", "label": "ext_base", "sketch": "sk_base", "mode": "add", "depth": 20.0},
    ]
    for i in range(1, 10):
        ops.append(
            {
                "op": "sketch",
                "label": f"sk_h{i}",
                "plane": "XY",
                "offset": 20.0,
                "entities": [
                    {"type": "circle", "name": f"c{i}", "center": [4.0 * i, 15.0], "radius": 1.0}
                ],
            }
        )
        ops.append(
            {
                "op": "extrude",
                "label": f"ext_h{i}",
                "sketch": f"sk_h{i}",
                "mode": "cut",
                "depth": 5.0,
                "direction": "negative",
            }
        )
    sub = await server.creo_execute_plan(
        operations=_OPS_ADAPTER.validate_python(ops),
        model_name=f"p4_cancel_victim_{RUN_TAG}",
        wait_seconds=0,
        replace_if_exists=True,
    )
    victim_jid = sub["job_id"]
    # Wait briefly until runner/worker is actively running (~1.5s)
    await asyncio.sleep(1.5)
    cancel_res = await server.creo_cancel_job(
        victim_jid,
        auto_recover=True,
        reason="phase4_live_cancel_verify",
    )
    print(f"[INFO] FEAT-021 cancel_res: {json.dumps(cancel_res, ensure_ascii=False)[:400]}")
    assert cancel_res.get("cancelled") is True, f"Expected cancelled=True: {cancel_res}"
    rec = cancel_res.get("channel_recovery") or {}
    assert rec.get("channel_claim_cleared") is True, rec
    assert rec.get("toolkit_lock_free") is True, rec
    assert rec.get("channel_ready_for_next_job") is True, rec
    # Give OS 0.5s to reap terminated process
    await asyncio.sleep(0.5)
    zombie_count = _count_creo_worker_processes()
    assert zombie_count == 0, f"Found {zombie_count} zombie creo_worker.exe processes after cancel"
    print(f"[PASS] FEAT-021 cancel + recovery: zombies={zombie_count} lock_free=True")

    # Immediately submit a normal modeling job to prove zero deadlock & clean channel recovery.
    sub_next = await server.creo_execute_plan(
        operations=_OPS_ADAPTER.validate_python(
            [
                {
                    "op": "sketch",
                    "label": "sk_ok",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r0", "min": [0.0, 0.0], "max": [40.0, 30.0]}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "ext_ok",
                    "sketch": "sk_ok",
                    "mode": "add",
                    "depth": 20.0,
                },
            ]
        ),
        model_name=f"p4_after_cancel_{RUN_TAG}",
        replace_if_exists=True,
    )
    next_res = await _wait_job(sub_next, "FEAT-021 post_cancel_build")
    assert next_res.get("status") == "succeeded", next_res
    assert (next_res.get("result") or {}).get("saved_file_reloaded_and_verified") is True, next_res
    vol = float(
        ((next_res.get("result") or {}).get("inspection_summary") or {}).get("volume_mm3") or 0.0
    )
    assert abs(vol - 24000.0) < 1.0, f"Expected 24000 mm3, got {vol}"
    print(
        f"[PASS] FEAT-021 post-cancel build: job_id={next_res['job_id']} "
        f"V={vol:.2f} mm3 reloaded=True"
    )
    return {
        "victim_job_id": victim_jid,
        "cancel_status": cancel_res.get("status"),
        "channel_recovery": rec,
        "zombie_workers": zombie_count,
        "post_cancel_job_id": next_res["job_id"],
        "post_cancel_volume_mm3": round(vol, 2),
        "reloaded_and_verified": True,
    }


async def _verify_feat236() -> dict:
    # 1. Legacy creo-ir/1.0 rejected offline
    legacy_res = await server.creo_execute_ir(
        {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [{"id": "b1", "type": "box", "width_mm": 10, "depth_mm": 10, "height_mm": 10}],
        }
    )
    assert getattr(legacy_res, "is_error", False) is True
    legacy_payload = json.loads(legacy_res.content[0].text)
    assert legacy_payload["error_code"] == "IR_SCHEMA_VERSION_REMOVED"
    assert legacy_payload["native_called"] is False

    # 2. Unified crosscad-ir/1.0 executes live
    ir_sub = await server.creo_execute_ir(
        {
            "schema_version": "crosscad-ir/1.0",
            "units": "meters",
            "model_name": f"p4_ir_live_{RUN_TAG}",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.015,
                            "cy": 0.010,
                            "width": 0.030,
                            "height": 0.020,
                        }
                    ],
                },
                {
                    "id": "blk",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "depth": 0.010,
                },
                {
                    "id": "rnd",
                    "type": "fillet",
                    "radius": 0.002,
                    "edges": [{"kind": "line", "near": [0.015, 0.0, 0.010], "length": 0.030}],
                },
            ],
        },
        replace_if_exists=True,
    )
    ir_res = await _wait_job(ir_sub, "FEAT-236 crosscad_ir_live")
    assert ir_res.get("status") == "succeeded", ir_res
    assert (ir_res.get("result") or {}).get("saved_file_reloaded_and_verified") is True, ir_res
    vol = float(
        ((ir_res.get("result") or {}).get("inspection_summary") or {}).get("volume_mm3") or 0.0
    )
    assert 5940.0 <= vol <= 5990.0, f"Unexpected volume {vol}"
    print(
        f"[PASS] FEAT-236 crosscad-ir/1.0 live: job_id={ir_res['job_id']} V={vol:.2f} mm3 reloaded=True"
    )
    return {
        "legacy_error_code": legacy_payload["error_code"],
        "live_job_id": ir_res["job_id"],
        "volume_mm3": round(vol, 2),
        "reloaded_and_verified": True,
    }


async def main() -> None:
    await _ensure_creo_ready()
    report = {
        "feat021": await _verify_feat021(),
        "feat236": await _verify_feat236(),
    }
    print("\n=== PHASE 4 LIVE SUMMARY ===")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
