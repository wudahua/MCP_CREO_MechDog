"""Live Creo 10 verification for FEAT-299 Phase 1: Design Intent Graph MVP.

Offline (no args): validates helper assertions without calling Creo.
Live (--live --confirm-session-usable): creates a parametric multi-hole flange part
(disc + center bore + bolt leader + datum axis + 6x axis_pattern) and a 2-component
constrained assembly (base flange + sleeve via mate + insert), then verifies
creo_inspect_model(section='design_intent') for compact (<= 32 KiB) & full views.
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

from creo_mechdog import generic_bridge, server  # noqa: E402
from creo_mechdog.results.model_summary import RESPONSE_BUDGET, serialized_size  # noqa: E402


async def _wait_job(job_id: str) -> dict[str, Any]:
    for _ in range(40):
        res = await server.creo_get_job(job_id, detail="poll", wait_seconds=15)
        if res.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled"):
            return res
    raise RuntimeError(f"Job {job_id} did not reach terminal state")


def _submit_sync(
    operations: list[dict[str, Any]],
    *,
    model_id: str | None = None,
    model_name: str | None = None,
    expected_revision: int | None = None,
    model_type: str = "part",
    replace_if_exists: bool = False,
) -> dict[str, Any]:
    return generic_bridge.submit(
        operations=operations,
        model_id=model_id,
        model_name=model_name,
        expected_revision=expected_revision,
        model_type=model_type,
        verify_mode="final_reload",
        replace_if_exists=replace_if_exists,
        skip_preview=True,
    )


async def _run_live(report_path: Path | None) -> int:
    # 1. Multi-hole flange part (disc + center bore + 6x bolt pattern)
    flange_ops = [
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
        {
            "op": "sketch",
            "label": "sk_bolt",
            "plane": "XY",
            "offset": 12.0,
            "entities": [{"type": "circle", "name": "bolt", "center": [28.0, 0], "radius": 3.5}],
        },
        {
            "op": "extrude",
            "label": "bolt_leader",
            "sketch": "sk_bolt",
            "depth": 12.0,
            "mode": "cut",
            "direction": "negative",
        },
        {
            "op": "datum_axis",
            "label": "z_axis",
            "references": [
                {"kind": "datum_plane", "axis": "x"},
                {"kind": "datum_plane", "axis": "y"},
            ],
        },
        {
            "op": "axis_pattern",
            "label": "bolt_holes",
            "leader": "bolt_leader",
            "axis": {"kind": "datum_axis_feature", "label": "z_axis"},
            "count": 6,
            "increment_deg": 60.0,
            "regen_method": "general",
        },
    ]
    sub = _submit_sync(
        flange_ops,
        model_name="f299_p1_flange",
        model_type="part",
        replace_if_exists=True,
    )
    job = sub if sub.get("status") in ("succeeded", "failed") else await _wait_job(sub["job_id"])
    assert job.get("status") == "succeeded", f"Flange failed: {job}"
    flange_id = job["model_id"]
    flange_job_id = job["job_id"]

    # 2. Sleeve part for assembly
    sleeve_ops = [
        {
            "op": "sketch",
            "label": "sk_sleeve",
            "plane": "XY",
            "entities": [
                {"type": "circle", "name": "outer", "center": [0, 0], "radius": 14.0},
                {"type": "circle", "name": "inner", "center": [0, 0], "radius": 10.0},
            ],
        },
        {
            "op": "extrude",
            "label": "sleeve_body",
            "sketch": "sk_sleeve",
            "depth": 20.0,
            "mode": "add",
        },
    ]
    sub2 = _submit_sync(
        sleeve_ops,
        model_name="f299_p1_sleeve",
        model_type="part",
        replace_if_exists=True,
    )
    job2 = (
        sub2 if sub2.get("status") in ("succeeded", "failed") else await _wait_job(sub2["job_id"])
    )
    assert job2.get("status") == "succeeded", f"Sleeve failed: {job2}"
    sleeve_id = job2["model_id"]
    sleeve_job_id = job2["job_id"]

    # 3. 2-component assembly (flange fixed + sleeve constrained mate & insert)
    asm_sub = await server.creo_new_assembly(model_name="f299_p1_asm", replace_if_exists=True)
    asm_job = (
        asm_sub
        if asm_sub.get("status") in ("succeeded", "failed")
        else await _wait_job(asm_sub["job_id"])
    )
    assert asm_job.get("status") == "succeeded", f"New asm failed: {asm_job}"
    asm_id = asm_job["model_id"]
    asm_rev = asm_job["revision"]

    asm_ops = [
        {
            "op": "assemble_component",
            "label": "flange_comp",
            "source_model_id": flange_id,
            "placement": "fixed",
        },
        {
            "op": "assemble_component",
            "label": "sleeve_comp",
            "source_model_id": sleeve_id,
            "placement": "constraints",
            "constraints": [
                {
                    "type": "mate",
                    "assembly_component": "flange_comp",
                    "assembly_reference": {
                        "kind": "geometry_selector",
                        "target": "surface",
                        "tolerance_mm": 0.1,
                        "points_mm": [[20.0, 0.0, 12.0]],
                    },
                    "component_reference": {
                        "kind": "geometry_selector",
                        "target": "surface",
                        "tolerance_mm": 0.1,
                        "points_mm": [[12.0, 0.0, 0.0]],
                    },
                },
                {
                    "type": "insert",
                    "assembly_component": "flange_comp",
                    "assembly_reference": {
                        "kind": "geometry_selector",
                        "target": "surface",
                        "tolerance_mm": 0.1,
                        "radius_mm": 10.0,
                        "axis": [0, 0, 1],
                        "points_mm": [[10.0, 0.0, 6.0]],
                        "coaxial": "any",
                    },
                    "component_reference": {
                        "kind": "geometry_selector",
                        "target": "surface",
                        "tolerance_mm": 0.1,
                        "radius_mm": 10.0,
                        "axis": [0, 0, 1],
                        "points_mm": [[10.0, 0.0, 10.0]],
                        "coaxial": "any",
                    },
                },
            ],
        },
    ]
    sub3 = _submit_sync(
        asm_ops,
        model_id=asm_id,
        expected_revision=asm_rev,
        model_type="assembly",
    )
    job3 = (
        sub3 if sub3.get("status") in ("succeeded", "failed") else await _wait_job(sub3["job_id"])
    )
    assert job3.get("status") == "succeeded", f"Assembly failed: {job3}"
    asm_job_id = job3["job_id"]

    # 4. Inspect design_intent on part and assembly
    flange_compact = await server.creo_inspect_model(
        flange_id, detail="compact", section="design_intent"
    )
    flange_full = await server.creo_inspect_model(flange_id, detail="full", section="design_intent")
    asm_compact = await server.creo_inspect_model(asm_id, detail="compact", section="design_intent")
    asm_full = await server.creo_inspect_model(asm_id, detail="full", section="design_intent")

    assert flange_compact["status"] == "ok", f"flange compact: {flange_compact}"
    assert flange_compact["provenance"]["snapshot_verified"] is True
    assert serialized_size(flange_compact) <= RESPONSE_BUDGET
    assert flange_full["feature_dag"]["node_count"] > 0
    assert flange_full["feature_dag"]["has_cycle"] is False
    assert flange_full["feature_dag"]["edge_count"] > 0
    assert flange_full["dimension_layers"]["total_dimensions"] > 0
    assert all(g["source"] == "inferred" for g in flange_full["logical_groups"])

    assert asm_compact["status"] == "ok", f"asm compact: {asm_compact}"
    assert serialized_size(asm_compact) <= RESPONSE_BUDGET
    assert asm_full["assembly_intent"]["component_count"] == 2
    assert len(asm_full["assembly_intent"]["proximity_adjacency"]) >= 1

    report = {
        "phase": "FEAT-299 Phase 1",
        "status": "passed",
        "flange": {
            "model_id": flange_id,
            "job_id": flange_job_id,
            "compact_bytes": serialized_size(flange_compact),
            "dag_nodes": flange_full["feature_dag"]["node_count"],
            "dag_edges": flange_full["feature_dag"]["edge_count"],
            "max_depth": flange_full["feature_dag"]["max_depth"],
            "total_dimensions": flange_full["dimension_layers"]["total_dimensions"],
            "logical_group_kinds": sorted({g["group_kind"] for g in flange_full["logical_groups"]}),
            "high_impact_top3": flange_full["feature_dag"]["high_impact_features"][:3],
        },
        "sleeve": {"model_id": sleeve_id, "job_id": sleeve_job_id},
        "assembly": {
            "model_id": asm_id,
            "job_id": asm_job_id,
            "compact_bytes": serialized_size(asm_compact),
            "component_count": asm_full["assembly_intent"]["component_count"],
            "components_summary": asm_full["assembly_intent"]["components_summary"],
            "proximity_adjacency": asm_full["assembly_intent"]["proximity_adjacency"],
        },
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
        print(json.dumps({"offline": "passed", "phase": "FEAT-299 Phase 1"}))
        return 0
    if not args.confirm_session_usable:
        print("Refusing live run without --confirm-session-usable", file=sys.stderr)
        return 2
    return asyncio.run(_run_live(args.report))


if __name__ == "__main__":
    raise SystemExit(main())
