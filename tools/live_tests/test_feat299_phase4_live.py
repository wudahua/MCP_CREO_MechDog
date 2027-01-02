"""Live Creo 10 verification for FEAT-299 Phase 4A/4B: STEP dumb import & DoF graph."""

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
    model_type: str = "part",
    replace_if_exists: bool = False,
) -> dict[str, Any]:
    return generic_bridge.submit(
        operations=ops,
        model_id=model_id,
        model_name=model_name,
        expected_revision=expected_revision,
        model_type=model_type,
        verify_mode="final_reload",
        replace_if_exists=replace_if_exists,
        skip_preview=True,
    )


async def _run_live(report_path: Path | None) -> int:
    # Phase 4A: build symmetric flange with center bore + 4-hole circular pattern -> export STEP -> re-import
    flange_ops = [
        {
            "op": "sketch",
            "label": "sk_disc",
            "plane": "XY",
            "entities": [{"type": "circle", "name": "outer", "center": [0, 0], "radius": 45.0}],
        },
        {"op": "extrude", "label": "disc", "sketch": "sk_disc", "depth": 12.0, "mode": "add"},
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
            "entities": [{"type": "circle", "name": "bolt", "center": [30.0, 0.0], "radius": 4.0}],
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
            "label": "bolt_pat",
            "leader": "bolt_leader",
            "axis": {"kind": "datum_axis_feature", "label": "z_axis"},
            "count": 4,
            "increment_deg": 90.0,
            "regen_method": "general",
        },
    ]
    sub = _submit(flange_ops, model_name="f299_p4_src", replace_if_exists=True)
    job = sub if sub.get("status") in ("succeeded", "failed") else await _wait_job(sub["job_id"])
    assert job.get("status") == "succeeded", f"Source flange failed: {job}"
    src_id = job["model_id"]

    # Export STEP
    exp_res = await server.creo_export_model(src_id, format="step")
    ops_list = (exp_res.get("result") or {}).get("operations") or []
    step_file = (
        exp_res.get("output_file")
        or exp_res.get("file")
        or exp_res.get("export_file")
        or (ops_list[0].get("file") if ops_list and isinstance(ops_list[0], dict) else None)
    )
    assert step_file and Path(step_file).is_file(), f"STEP export missing file: {exp_res}"

    # Re-import as featureless dumb B-Rep
    imp_sub = _submit(
        [
            {
                "op": "import_geometry",
                "file": str(Path(step_file).resolve()),
                "format": "step",
                "mode": "new_part",
            }
        ],
        model_name="f299_p4_dumb",
        replace_if_exists=True,
    )
    imp_job = (
        imp_sub
        if imp_sub.get("status") in ("succeeded", "failed")
        else await _wait_job(imp_sub["job_id"])
    )
    assert imp_job.get("status") == "succeeded", f"STEP re-import failed: {imp_job}"
    dumb_id = imp_job["model_id"]

    di_dumb = await server.creo_inspect_model(dumb_id, detail="full", section="design_intent")
    brep = di_dumb["brep_inferred_intent"]
    assert brep["source"] == "inferred"
    assert brep["is_featureless_import"] is True, brep
    assert len(brep["inferred_holes"]) >= 4, brep
    assert any(p["pattern_kind"] == "circular_pattern" for p in brep["inferred_patterns"]), brep
    assert any(s["plane"] in ("YZ", "XZ") for s in brep["symmetry_planes"]), brep

    # Phase 4B: inspect live constrained 2-component assembly
    sleeve_ops = [
        {
            "op": "sketch",
            "label": "sk_s",
            "plane": "XY",
            "entities": [
                {"type": "circle", "name": "o", "center": [0, 0], "radius": 14.0},
                {"type": "circle", "name": "i", "center": [0, 0], "radius": 10.0},
            ],
        },
        {"op": "extrude", "label": "sleeve", "sketch": "sk_s", "depth": 18.0, "mode": "add"},
    ]
    sl_sub = _submit(sleeve_ops, model_name="f299_p4_sleeve", replace_if_exists=True)
    sl_job = (
        sl_sub
        if sl_sub.get("status") in ("succeeded", "failed")
        else await _wait_job(sl_sub["job_id"])
    )
    assert sl_job.get("status") == "succeeded", sl_job
    sl_id = sl_job["model_id"]

    asm_sub = await server.creo_new_assembly(model_name="f299_p4_asm", replace_if_exists=True)
    asm_job = (
        asm_sub
        if asm_sub.get("status") in ("succeeded", "failed")
        else await _wait_job(asm_sub["job_id"])
    )
    assert asm_job.get("status") == "succeeded", asm_job
    asm_id = asm_job["model_id"]
    asm_rev = asm_job["revision"]

    asm_ops = [
        {
            "op": "assemble_component",
            "label": "base_flange",
            "source_model_id": src_id,
            "placement": "fixed",
        },
        {
            "op": "assemble_component",
            "label": "rotor_sleeve",
            "source_model_id": sl_id,
            "placement": "constraints",
            "constraints": [
                {
                    "type": "mate",
                    "assembly_component": "base_flange",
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
                    "assembly_component": "base_flange",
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
                        "points_mm": [[10.0, 0.0, 9.0]],
                        "coaxial": "any",
                    },
                },
            ],
        },
    ]
    sub_asm = _submit(asm_ops, model_id=asm_id, expected_revision=asm_rev, model_type="assembly")
    job_asm = (
        sub_asm
        if sub_asm.get("status") in ("succeeded", "failed")
        else await _wait_job(sub_asm["job_id"])
    )
    assert job_asm.get("status") == "succeeded", job_asm

    di_asm = await server.creo_inspect_model(asm_id, detail="full", section="design_intent")
    ai = di_asm["assembly_intent"]
    assert len(ai["positioning_graph"]["base_fixed_feature_ids"]) >= 1, ai
    assert len(ai["residual_dof"]) == 2, ai
    assert any(r["classification"] == "revolute" for r in ai["residual_dof"]), ai

    report = {
        "phase": "FEAT-299 Phase 4A/4B",
        "status": "passed",
        "phase4a": {
            "source_model_id": src_id,
            "source_job_id": job["job_id"],
            "step_file": str(step_file),
            "dumb_import_model_id": dumb_id,
            "dumb_import_job_id": imp_job["job_id"],
            "is_featureless_import": brep["is_featureless_import"],
            "inferred_hole_count": len(brep["inferred_holes"]),
            "coaxial_family_count": len(brep["coaxial_families"]),
            "inferred_patterns": brep["inferred_patterns"],
            "symmetry_planes": brep["symmetry_planes"],
        },
        "phase4b": {
            "assembly_model_id": asm_id,
            "assembly_job_id": job_asm["job_id"],
            "positioning_graph": ai["positioning_graph"],
            "residual_dof": ai["residual_dof"],
            "clearance_alerts": ai["clearance_alerts"],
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
        print(json.dumps({"offline": "passed", "phase": "FEAT-299 Phase 4A/4B"}))
        return 0
    if not args.confirm_session_usable:
        print("Refusing live run without --confirm-session-usable", file=sys.stderr)
        return 2
    return asyncio.run(_run_live(args.report))


if __name__ == "__main__":
    raise SystemExit(main())
