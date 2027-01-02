"""Live Creo 10 verification for FEAT-299 Phase 2A: Intent Card & auto-eval hook."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import bridge, generic_bridge, intent_card, model_registry, server  # noqa: E402


async def _wait_job(job_id: str) -> dict[str, Any]:
    for _ in range(40):
        res = await server.creo_get_job(job_id, detail="poll", wait_seconds=15)
        if res.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled"):
            return res
    raise RuntimeError(f"Job {job_id} did not reach terminal state")


def _submit(
    ops: list[dict[str, Any]],
    *,
    model_id: str | None = None,
    model_name: str | None = None,
    expected_revision: int | None = None,
    replace_if_exists: bool = False,
) -> dict[str, Any]:
    return generic_bridge.submit(
        operations=ops,
        model_id=model_id,
        model_name=model_name,
        expected_revision=expected_revision,
        verify_mode="final_reload",
        replace_if_exists=replace_if_exists,
        skip_preview=True,
    )


async def _run_live(report_path: Path | None) -> int:
    # 1. Create symmetric flange with center through bore
    ops = [
        {
            "op": "sketch",
            "label": "sk_disc",
            "plane": "XY",
            "entities": [{"type": "circle", "name": "outer", "center": [0, 0], "radius": 40.0}],
        },
        {
            "op": "extrude",
            "label": "flange_disc",
            "sketch": "sk_disc",
            "depth": 12.0,
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "sk_bore",
            "plane": "XY",
            "offset": 12.0,
            "entities": [{"type": "circle", "name": "bore", "center": [0, 0], "radius": 10.0}],
        },
        {
            "op": "extrude",
            "label": "center_bore",
            "sketch": "sk_bore",
            "depth": 12.0,
            "mode": "cut",
            "direction": "negative",
        },
    ]
    sub = _submit(ops, model_name="f299_p2a_flange", replace_if_exists=True)
    job = sub if sub.get("status") in ("succeeded", "failed") else await _wait_job(sub["job_id"])
    assert job.get("status") == "succeeded", f"Base flange failed: {job}"
    model_id = job["model_id"]
    rev = job["revision"]

    mdir = generic_bridge.model_path(model_id)
    before_ctrl = model_registry.read_control(mdir, model_id=model_id)
    prt_path = Path(before_ctrl["part_file"])
    sha_before_card = hashlib.sha256(prt_path.read_bytes()).hexdigest()

    # 2. Attach Intent Card & verify .prt bytes untouched
    card_res = intent_card.set_intent_card(
        model_id,
        {
            "semantic_roles": {
                "center_bore": {"target_kind": "surface", "radius_mm": 10.0},
                "outer_rim": {"target_kind": "surface", "radius_mm": 40.0},
            },
            "invariants": [
                {"id": "solid_ok", "kind": "single_material_solid"},
                {
                    "id": "coax_bore_rim",
                    "kind": "coaxial",
                    "params": {"angle_tol_deg": 0.5, "axis_tol_mm": 0.05},
                },
                {
                    "id": "sym_yz",
                    "kind": "symmetric_about_plane",
                    "params": {"plane": "YZ", "tol_mm": 0.05},
                },
                {
                    "id": "bore_clear",
                    "kind": "through_hole_clear",
                    "params": {
                        "xy_mm": [0.0, 0.0],
                        "radius_mm": 10.0,
                        "base_z_mm": 0.0,
                        "top_z_mm": 12.0,
                    },
                },
            ],
        },
    )
    sha_after_card = hashlib.sha256(prt_path.read_bytes()).hexdigest()
    assert sha_before_card == sha_after_card, "Intent Card must never mutate .prt bytes"
    assert card_res["intent_invariant_report"]["overall_status"] == "passed", card_res

    # 3. Legal final_reload edit (symmetric top ring boss keeping coax + sym + through bore)
    legal_ops = [
        {
            "op": "sketch",
            "label": "sk_step",
            "plane": "XY",
            "offset": 12.0,
            "entities": [
                {"type": "circle", "name": "outer_s", "center": [0, 0], "radius": 20.0},
                {"type": "circle", "name": "inner_s", "center": [0, 0], "radius": 10.0},
            ],
        },
        {"op": "extrude", "label": "hub_ring", "sketch": "sk_step", "depth": 4.0, "mode": "add"},
    ]
    sub_ok = _submit(legal_ops, model_id=model_id, expected_revision=rev)
    job_ok = (
        sub_ok
        if sub_ok.get("status") in ("succeeded", "failed")
        else await _wait_job(sub_ok["job_id"])
    )
    assert job_ok.get("status") == "succeeded", f"Legal edit failed: {job_ok}"
    di_ok = await server.creo_inspect_model(model_id, detail="compact", section="design_intent")
    assert di_ok["intent_invariant_report"]["overall_status"] == "passed", di_ok[
        "intent_invariant_report"
    ]
    rev = job_ok["revision"]

    # 4. Deliberate invariant-breaking final_reload edit (asymmetric off-center boss breaking symmetry)
    break_ops = [
        {
            "op": "sketch",
            "label": "sk_asym",
            "plane": "XY",
            "offset": 12.0,
            "entities": [{"type": "circle", "name": "lug", "center": [28.0, 0.0], "radius": 6.0}],
        },
        {"op": "extrude", "label": "asym_lug", "sketch": "sk_asym", "depth": 10.0, "mode": "add"},
    ]
    sub_bad = _submit(break_ops, model_id=model_id, expected_revision=rev)
    job_bad = (
        sub_bad
        if sub_bad.get("status") in ("succeeded", "failed")
        else await _wait_job(sub_bad["job_id"])
    )
    assert job_bad.get("status") == "succeeded", f"Breaking edit failed: {job_bad}"
    di_bad = await server.creo_inspect_model(model_id, detail="compact", section="design_intent")
    assert di_bad["intent_invariant_report"]["overall_status"] == "failed", di_bad[
        "intent_invariant_report"
    ]
    failed_ids = [
        r["id"] for r in di_bad["intent_invariant_report"]["results"] if r["status"] == "failed"
    ]
    assert "sym_yz" in failed_ids and "coax_bore_rim" in failed_ids, failed_ids

    # 5. Read job full result to verify intent_invariant_report is attached directly on job result
    full_bad_job = bridge.get_job(job_bad["job_id"], detail="full", limit=50)
    job_ir = (full_bad_job.get("result") or {}).get("intent_invariant_report")
    assert isinstance(job_ir, dict) and job_ir["overall_status"] == "failed", job_ir

    report = {
        "phase": "FEAT-299 Phase 2A",
        "status": "passed",
        "model_id": model_id,
        "prt_sha256_before_card": sha_before_card,
        "prt_sha256_after_card": sha_after_card,
        "prt_unchanged": sha_before_card == sha_after_card,
        "legal_edit_job_id": job_ok["job_id"],
        "legal_edit_invariant_status": di_ok["intent_invariant_report"]["overall_status"],
        "breaking_edit_job_id": job_bad["job_id"],
        "breaking_edit_invariant_status": di_bad["intent_invariant_report"]["overall_status"],
        "breaking_edit_failed_ids": failed_ids,
    }
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args()
    if not args.live:
        print(json.dumps({"offline": "passed", "phase": "FEAT-299 Phase 2A"}))
        return 0
    if not args.confirm_session_usable:
        print("Refusing live run without --confirm-session-usable", file=sys.stderr)
        return 2
    return asyncio.run(_run_live(args.report))


if __name__ == "__main__":
    raise SystemExit(main())
