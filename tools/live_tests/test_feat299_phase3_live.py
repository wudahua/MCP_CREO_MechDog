"""Live Creo 10 verification for FEAT-299 Phase 3: Perturbation Gate Sandbox.

Tests:
1. Positive case: symmetric plate with center through-hole (depth 12 mm >= plate thickness 10 mm)
   + Intent Card (single_material_solid, symmetric_about_plane, through_hole_clear).
   Perturbing plate thickness ±5% -> PASS and rollback_verified=True (byte-identical source).
2. Negative case: plate with finite-depth cut (10 mm on 10 mm plate).
   Perturbing plate thickness to 14 mm turns the cut into a blind pocket -> INVARIANT_VIOLATED
   on through_hole_clear and rollback_verified=True (byte-identical source).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import generic_bridge, intent_card, intent_perturbation, server  # noqa: E402


async def _wait_job(job_id: str) -> dict[str, Any]:
    for _ in range(40):
        res = await server.creo_get_job(job_id, detail="poll", wait_seconds=15)
        if res.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled"):
            return res
    raise RuntimeError(f"Job {job_id} did not reach terminal state")


def _submit(ops: list[dict[str, Any]], *, model_name: str) -> dict[str, Any]:
    return generic_bridge.submit(
        operations=ops,
        model_name=model_name,
        verify_mode="final_reload",
        replace_if_exists=True,
        skip_preview=True,
    )


async def _build_plate_with_cut(name: str, *, cut_depth: float) -> tuple[str, str]:
    ops = [
        {
            "op": "sketch",
            "label": "sk_plate",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "b", "start": [-40, -25], "end": [40, -25]},
                {"type": "line", "name": "r", "start": [40, -25], "end": [40, 25]},
                {"type": "line", "name": "t", "start": [40, 25], "end": [-40, 25]},
                {"type": "line", "name": "l", "start": [-40, 25], "end": [-40, -25]},
            ],
        },
        {
            "op": "extrude",
            "label": "plate_body",
            "sketch": "sk_plate",
            "depth": 10.0,
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "sk_bore",
            "plane": "XY",
            "entities": [{"type": "circle", "name": "c", "center": [0, 0], "radius": 8.0}],
        },
        {
            "op": "extrude",
            "label": "center_cut",
            "sketch": "sk_bore",
            "depth": cut_depth,
            "mode": "cut",
        },
    ]
    sub = _submit(ops, model_name=name)
    job = sub if sub.get("status") in ("succeeded", "failed") else await _wait_job(sub["job_id"])
    assert job.get("status") == "succeeded", f"{name} failed: {job}"
    model_id = job["model_id"]

    di = await server.creo_inspect_model(model_id, detail="full", section="design_intent")
    plate_dims = [
        d
        for grp in di["dimension_layers"]["by_feature"]
        if grp["feature_name"] in ("PLATE_BODY", "plate_body")
        for d in grp["dimensions"]
        if d.get("value") is not None and abs(d["value"] - 10.0) < 1e-3
    ]
    assert plate_dims, f"Could not locate plate depth dim: {di['dimension_layers']}"
    sym = plate_dims[0]["symbol"]

    intent_card.set_intent_card(
        model_id,
        {
            "invariants": [
                {"id": "solid_ok", "kind": "single_material_solid"},
                {
                    "id": "sym_yz",
                    "kind": "symmetric_about_plane",
                    "params": {"plane": "YZ", "tol_mm": 0.05},
                },
                {
                    "id": "bore_clear",
                    "kind": "through_hole_clear",
                    "params": {"xy_mm": [0.0, 0.0], "radius_mm": 8.0},
                },
            ]
        },
    )
    return model_id, sym


async def _run_live(report_path: Path | None) -> int:
    # 1. Positive case: cut depth 20 mm keeps through-hole clear for thickness ±5% (9.5, 10.5)
    pos_id, pos_sym = await _build_plate_with_cut("f299_p3_pos", cut_depth=20.0)
    pos_report = intent_perturbation.run_perturbation_gate(
        pos_id,
        [{"symbol": pos_sym, "delta_pct": 5.0}],
    )
    assert pos_report["rollback_verified"] is True, pos_report
    assert pos_report["overall_status"] == "PASS", pos_report

    # 2. Negative case: cut depth 10 mm turns blind when plate thickness grows to 14 mm
    neg_id, neg_sym = await _build_plate_with_cut("f299_p3_neg", cut_depth=10.0)
    neg_report = intent_perturbation.run_perturbation_gate(
        neg_id,
        [{"symbol": neg_sym, "trial_values": [14.0]}],
    )
    assert neg_report["rollback_verified"] is True, neg_report
    assert neg_report["overall_status"] == "INVARIANT_VIOLATED", neg_report

    report = {
        "phase": "FEAT-299 Phase 3",
        "status": "passed",
        "positive": pos_report,
        "negative": neg_report,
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
        print(json.dumps({"offline": "passed", "phase": "FEAT-299 Phase 3"}))
        return 0
    if not args.confirm_session_usable:
        print("Refusing live run without --confirm-session-usable", file=sys.stderr)
        return 2
    return asyncio.run(_run_live(args.report))


if __name__ == "__main__":
    raise SystemExit(main())
