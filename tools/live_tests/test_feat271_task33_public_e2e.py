"""FEAT-271 Task 3.3 public blackbox E2E for Quilt surface_round Chordal & Conic.

Verifies ONLY public MCP entry points (no probe token, no monkeypatching):
1. Public Chordal (round_type='chordal', chordal_length_mm=7.0) -> exact 7.0 mm chord, saved_reloaded=True.
2. Public Conic (round_type='conic', conic_rho=0.3, radius=5.0) -> readback rho=0.3, face_count 2->3, saved_reloaded=True.
3. Public G2 (round_type='g2' / g2=True / curvature_continuous=True) -> pre-job Fail-Closed SURFACE_ROUND_G2_UNVERIFIED, 0 jobs queued.
4. Public oversize Chordal (chordal_length_mm=200.0) -> native rollback verified (rollback_succeeded=True, inspection_source='rollback_verified', revision unchanged).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for entry in (str(ROOT), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from creo_mechdog import bridge, generic_bridge, schema, server  # noqa: E402
from tools.live_tests.test_feat271_task33_surface_round_live import (  # noqa: E402
    l_corner_base_plan,
    quilt_summary_from_group,
    unwrap_group,
)


async def _wait_job(job_id: str, initial: dict[str, Any]) -> dict[str, Any]:
    state = initial
    for _ in range(30):
        if state.get("status") in {"succeeded", "failed", "unknown_outcome", "cancelled"}:
            return state
        state = await server.creo_get_job(job_id=job_id, detail="compact", limit=50, wait_seconds=15)
    return state


async def _run_plan(
    ops: list[dict[str, Any]],
    *,
    model_id: str | None = None,
    model_name: str | None = None,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    sub = await server.creo_execute_plan(
        operations=schema.OPERATIONS.validate_python(ops),
        model_id=model_id,
        model_name=model_name,
        expected_revision=expected_revision,
        verify_mode="final_reload",
        response_detail="full",
        wait_seconds=25,
    )
    job_id = sub["job_id"]
    final = await _wait_job(job_id, sub)
    nr_path = bridge.job_path(job_id) / "native_result.json"
    nr = json.loads(nr_path.read_text(encoding="utf-8")) if nr_path.is_file() else {}
    return final, nr


async def _build_l_corner(prefix: str) -> dict[str, Any]:
    tag = f"{prefix}_{uuid.uuid4().hex[:4]}"
    ops, qlabel = l_corner_base_plan(tag)
    final, nr = await _run_plan(ops, model_name=f"t33pe_{tag}"[:24])
    assert final.get("status") == "succeeded", final
    assert nr.get("saved_file_reloaded_and_verified") is True, nr
    mid = final.get("model_id") or nr.get("model_id")
    grp_raw = await server.creo_measure_surface_group(
        model_id=mid, references=[{"kind": "quilt_feature", "label": qlabel}]
    )
    summary = quilt_summary_from_group(unwrap_group(grp_raw))
    return {
        "model_id": mid,
        "quilt_id": summary["quilt_id"],
        "face_ids": summary["surface_ids"],
        "revision": generic_bridge.model_info(mid)["revision"],
        "base_job_id": final["job_id"],
    }


async def run_public_e2e() -> dict[str, Any]:
    st = await server.creo_startup_status(retry=True)
    for _ in range(60):
        if st.get("state") == "ready" and st.get("connected") is not False:
            break
        await asyncio.sleep(2.0)
        st = await server.creo_startup_status(retry=not st.get("coordinator_running"))
    sess = await server.creo_session_status()
    assert sess.get("connected") is True, sess
    checks: list[dict[str, Any]] = []

    def rec(name: str, ok: bool, detail: Any) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {json.dumps(detail, ensure_ascii=False)}")

    # 1. Public Chordal 7.0 mm via creo_execute_plan
    fx_ch = await _build_l_corner("ch")
    ch_op = {
        "op": "surface_round",
        "label": "pub_chordal",
        "target": {"kind": "quilt", "id": fx_ch["quilt_id"]},
        "references": [
            {
                "surfaces": [
                    {"kind": "surface", "id": fx_ch["face_ids"][0]},
                    {"kind": "surface", "id": fx_ch["face_ids"][1]},
                ]
            }
        ],
        "radius": 5.0,
        "round_type": "chordal",
        "chordal_length_mm": 7.0,
    }
    ch_final, ch_nr = await _run_plan(
        [ch_op], model_id=fx_ch["model_id"], expected_revision=fx_ch["revision"]
    )
    ch_res = (ch_nr.get("operations") or [{}])[0]
    ch_cm = ((ch_res.get("surface_round_probe") or {}).get("chordal_measurement") or {})
    ch_mean = ch_cm.get("chord_mean_mm")
    rec(
        "public_chordal_7mm_saved_reloaded",
        ch_final.get("status") == "succeeded"
        and ch_nr.get("saved_file_reloaded_and_verified") is True
        and ch_res.get("face_count_before") == 2
        and ch_res.get("face_count") == 3
        and isinstance(ch_mean, (int, float))
        and abs(ch_mean - 7.0) <= 0.05,
        {
            "job_id": ch_final["job_id"],
            "model_id": fx_ch["model_id"],
            "chord_mean_mm": ch_mean,
            "face_count": [ch_res.get("face_count_before"), ch_res.get("face_count")],
            "saved_reloaded": ch_nr.get("saved_file_reloaded_and_verified"),
        },
    )

    # 2. Public Conic rho=0.3 via creo_surface_round
    fx_co = await _build_l_corner("co")
    co_sub = await server.creo_surface_round(
        model_id=fx_co["model_id"],
        expected_revision=fx_co["revision"],
        label="pub_conic",
        target={"kind": "quilt", "id": fx_co["quilt_id"]},
        references=[
            {
                "surfaces": [
                    {"kind": "surface", "id": fx_co["face_ids"][0]},
                    {"kind": "surface", "id": fx_co["face_ids"][1]},
                ]
            }
        ],
        radius=5.0,
        round_type="conic",
        conic_rho=0.3,
    )
    co_final = await _wait_job(co_sub["job_id"], co_sub)
    co_nr = json.loads((bridge.job_path(co_sub["job_id"]) / "native_result.json").read_text("utf-8"))
    co_res = (co_nr.get("operations") or [{}])[0]
    co_tree = ((co_res.get("surface_round_probe") or {}).get("tree_readback") or {})
    rec(
        "public_conic_rho_0_3_saved_reloaded",
        co_final.get("status") == "succeeded"
        and co_nr.get("saved_file_reloaded_and_verified") is True
        and co_res.get("face_count_before") == 2
        and co_res.get("face_count") == 3
        and co_tree.get("conic_type") == 1
        and co_tree.get("conic_value") == 0.3,
        {
            "job_id": co_sub["job_id"],
            "model_id": fx_co["model_id"],
            "readback_rho": co_tree.get("conic_value"),
            "conic_type": co_tree.get("conic_type"),
            "face_count": [co_res.get("face_count_before"), co_res.get("face_count")],
            "saved_reloaded": co_nr.get("saved_file_reloaded_and_verified"),
        },
    )

    # 3. Public G2 stays Fail-Closed via MCP call_tool with 0 jobs queued
    jobs_before = {p.name for p in Path(bridge.JOBS).iterdir() if p.is_dir()}
    g2_results = {}
    for variant in ({"round_type": "g2"}, {"g2": True}, {"curvature_continuous": True}):
        g2_op = {
            "op": "surface_round",
            "label": "pub_g2_refuse",
            "target": {"kind": "quilt", "id": fx_co["quilt_id"]},
            "references": [
                {
                    "surfaces": [
                        {"kind": "surface", "id": fx_co["face_ids"][0]},
                        {"kind": "surface", "id": fx_co["face_ids"][1]},
                    ]
                }
            ],
            "radius": 5.0,
            **variant,
        }
        try:
            await server.mcp.call_tool(
                "creo_execute_plan",
                {"operations": [g2_op], "model_id": fx_co["model_id"], "expected_revision": 2},
            )
            g2_results[str(variant)] = {"refused": False}
        except Exception as exc:
            g2_results[str(variant)] = {
                "refused": "SURFACE_ROUND_G2_UNVERIFIED" in str(exc),
                "message": str(exc)[:200],
            }
    jobs_after = {p.name for p in Path(bridge.JOBS).iterdir() if p.is_dir()}
    rec(
        "public_g2_fail_closed_zero_jobs",
        all(v.get("refused") for v in g2_results.values()) and jobs_before == jobs_after,
        {"variants": g2_results, "zero_new_jobs": jobs_before == jobs_after},
    )

    # 4. Public oversize Chordal fails cleanly with rollback_verified
    fx_ov = await _build_l_corner("ov")
    ov_op = {
        "op": "surface_round",
        "label": "pub_oversize_ch",
        "target": {"kind": "quilt", "id": fx_ov["quilt_id"]},
        "references": [
            {
                "surfaces": [
                    {"kind": "surface", "id": fx_ov["face_ids"][0]},
                    {"kind": "surface", "id": fx_ov["face_ids"][1]},
                ]
            }
        ],
        "radius": 5.0,
        "round_type": "chordal",
        "chordal_length_mm": 200.0,
    }
    ov_final, ov_nr = await _run_plan(
        [ov_op], model_id=fx_ov["model_id"], expected_revision=fx_ov["revision"]
    )
    rev_after = generic_bridge.model_info(fx_ov["model_id"])["revision"]
    rec(
        "public_oversize_chordal_rollback_verified",
        ov_final.get("status") == "failed"
        and ov_nr.get("rollback_succeeded") is True
        and ov_nr.get("inspection_source") == "rollback_verified"
        and rev_after == fx_ov["revision"],
        {
            "job_id": ov_final["job_id"],
            "status": ov_final.get("status"),
            "rollback_succeeded": ov_nr.get("rollback_succeeded"),
            "inspection_source": ov_nr.get("inspection_source"),
            "revision_before": fx_ov["revision"],
            "revision_after": rev_after,
        },
    )

    passed = sum(1 for item in checks if item["ok"])
    return {
        "success": passed == len(checks),
        "total": len(checks),
        "passed": passed,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--report", default=str(ROOT / "build" / "t33-public-e2e.json"))
    args = parser.parse_args(argv)
    if not args.live:
        print(json.dumps({"mode": "offline", "ok": True, "note": "Pass --live --confirm-session-usable"}))
        return 0
    if not args.confirm_session_usable:
        parser.error("--live requires --confirm-session-usable")
    report = asyncio.run(run_public_e2e())
    out = Path(args.report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"success": report["success"], "passed": report["passed"], "total": report["total"], "report": str(out)}))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
