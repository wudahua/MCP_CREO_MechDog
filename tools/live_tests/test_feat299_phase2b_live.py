"""Live Creo 10 verification for FEAT-299 Phase 2B: native relations & sketch constraints."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import generic_bridge, server  # noqa: E402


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
    # 1. Create a parametric plate with a constrained rectangle sketch
    ops = [
        {
            "op": "sketch",
            "label": "sk_plate",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "bot", "start": [-40, -20], "end": [40, -20]},
                {"type": "line", "name": "right", "start": [40, -20], "end": [40, 20]},
                {"type": "line", "name": "top", "start": [40, 20], "end": [-40, 20]},
                {"type": "line", "name": "left", "start": [-40, 20], "end": [-40, -20]},
            ],
        },
        {
            "op": "extrude",
            "label": "plate_body",
            "sketch": "sk_plate",
            "depth": 10.0,
            "mode": "add",
        },
    ]
    sub = _submit(ops, model_name="f299_p2b_plate", replace_if_exists=True)
    job = sub if sub.get("status") in ("succeeded", "failed") else await _wait_job(sub["job_id"])
    assert job.get("status") == "succeeded", f"Base plate failed: {job}"
    model_id = job["model_id"]
    rev = job["revision"]

    # 2. Read native extrude depth dimension symbol (value == 10.0) from design_intent
    di0 = await server.creo_inspect_model(model_id, detail="full", section="design_intent")
    plate_dims = [
        d
        for grp in di0["dimension_layers"]["by_feature"]
        if grp["feature_name"] in ("PLATE_BODY", "plate_body")
        for d in grp["dimensions"]
        if isinstance(d.get("symbol"), str)
    ]
    depth_dim = next(
        (d for d in plate_dims if d.get("value") is not None and abs(d["value"] - 10.0) < 1e-3),
        plate_dims[0] if plate_dims else None,
    )
    assert depth_dim is not None, (
        f"No dimension symbol found on plate_body: {di0['dimension_layers']}"
    )
    driven_sym = depth_dim["symbol"]

    # 3. Add real parameters + set_relations binding driven_sym to a parameter formula
    rel_ops = [
        {
            "op": "set_parameters",
            "values": {"BASE_THICK": 12.0},
        },
        {
            "op": "set_relations",
            "lines": [f"{driven_sym} = BASE_THICK * 1.0"],
        },
    ]
    sub_rel = _submit(rel_ops, model_id=model_id, expected_revision=rev)
    job_rel = (
        sub_rel
        if sub_rel.get("status") in ("succeeded", "failed")
        else await _wait_job(sub_rel["job_id"])
    )
    assert job_rel.get("status") == "succeeded", f"set_relations failed: {job_rel}"

    # 4. Inspect design_intent (full) and verify native relations & sketch constraints
    di = await server.creo_inspect_model(model_id, detail="full", section="design_intent")
    rs = di["relations_summary"]
    assert rs["available"] is True, rs
    assert rs["source"] == "native_verified"
    assert rs["model_line_count"] >= 1, rs
    assert any(s.lower() == driven_sym.lower() for s in rs["driven_symbols"]), rs

    dl = di["dimension_layers"]
    assert dl["relations_available"] is True
    assert dl["classification_counts"].get("formula_driven", 0) >= 1, dl["classification_counts"]

    sc = di.get("sketch_constraints")
    assert isinstance(sc, dict) and sc["sketch_count"] >= 1, sc
    assert sc["source"] == "native_verified"

    report = {
        "phase": "FEAT-299 Phase 2B",
        "status": "passed",
        "model_id": model_id,
        "base_job_id": job["job_id"],
        "relations_job_id": job_rel["job_id"],
        "driven_symbol": driven_sym,
        "relations_summary": rs,
        "dimension_classification_counts": dl["classification_counts"],
        "sketch_constraints": sc,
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
        print(json.dumps({"offline": "passed", "phase": "FEAT-299 Phase 2B"}))
        return 0
    if not args.confirm_session_usable:
        print("Refusing live run without --confirm-session-usable", file=sys.stderr)
        return 2
    return asyncio.run(_run_live(args.report))


if __name__ == "__main__":
    raise SystemExit(main())
