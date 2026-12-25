"""Live Creo 10 verification for v0.115.0 excavator undercarriage IR feedback fixes.

Verifies (without touching D:\\my\\model\\*):
1. BUG-363: untouched exc_idler_wheel.ir.json (when present locally) detects
   source_cad='creo' from sibling baseline/manifest, compiles through n8 without
   flipping reversed, and builds n8 with Z extent [0.0, 191.5] mm (not [191.5, 383.0]).
2. BUG-362: solid revolve IR with collinear construction:true axis line compiles
   centerline directly into raw_operations and regenerates cleanly in Creo 10
   without REVOLVE_SKETCH_POINTS_DISTORTED.
3. BUG-364 + BUG-365: live round-trip part with asymmetric two-sided blind extrude
   (depth=20, depth2=12), both-sides through-all cut, and single-edge propagate='single'
   round -> export_ir_source -> normalize_creo_ir_source yields source_cad='creo',
   extrude_direction_basis='sketch_frame', depth2=0.012, end='through_all_both',
   and propagate_tangent=False.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import crosscad, server  # noqa: E402
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source  # noqa: E402


def _poll(job_id: str) -> dict[str, Any]:
    while True:
        res = asyncio.run(server.creo_get_job(job_id=job_id, detail="summary", wait_seconds=60))
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res


def _ops(job_id: str) -> list[dict[str, Any]]:
    page = asyncio.run(
        server.creo_get_job(job_id=job_id, detail="full", section="operations_result", limit=200)
    )
    if isinstance(page, dict):
        items = page.get("items") or page.get("operations") or []
        if isinstance(items, list) and items:
            return [i.get("value", i) if isinstance(i, dict) and "value" in i else i for i in items]
        res = page.get("result") or {}
        if isinstance(res.get("operations"), list) and res["operations"]:
            return res["operations"]
        jf = Path("jobs") / job_id / "job.json"
        if jf.is_file():
            raw = json.loads(jf.read_text(encoding="utf-8"))
            return (raw.get("result") or {}).get("operations") or []
    return []


def _exec_plan(ops: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "summary")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(ops, fh)
        plan_path = fh.name
    try:
        sub = asyncio.run(server.creo_execute_plan(plan_file=plan_path, **kwargs))
    finally:
        Path(plan_path).unlink(missing_ok=True)
    if isinstance(sub, dict) and sub.get("job_id"):
        return _poll(sub["job_id"])
    return sub


def _exec_ir(ir_doc: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "compact")
    sub = asyncio.run(server.creo_execute_ir(ir=ir_doc, **kwargs))
    if isinstance(sub, dict) and sub.get("job_id"):
        return _poll(sub["job_id"])
    return sub


def _verify_bug363_idler_prefix() -> dict[str, Any]:
    ir_path = Path(
        r"C:\Users\Administrator\Downloads\挖掘机履带底盘Out_IR\parts\exc_idler_wheel.ir.json"
    )
    if not ir_path.is_file():
        return {"skipped": True, "reason": "local exc_idler_wheel.ir.json not present"}
    doc, rec = crosscad.load_ir_document(ir_path)
    assert rec.get("source_cad") == "creo", f"Expected source_cad='creo', got {rec}"
    # Keep prefix through n8 (first 8 nodes including sk n7 + extrude n8)
    prefix_nodes = []
    for n in doc["nodes"]:
        prefix_nodes.append(n)
        if n.get("id") == "n8":
            break
    sub_doc = {k: v for k, v in doc.items() if k != "nodes"}
    sub_doc["nodes"] = prefix_nodes
    sub_doc["source_cad"] = rec["source_cad"]
    compiled = crosscad.compile_sw_graph(sub_doc, source_cad=rec["source_cad"])
    assert not any(
        w.get("code") == "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED" for w in compiled.warnings
    ), f"Unexpected flipped-frame override warning: {compiled.warnings}"
    job = _exec_ir(
        sub_doc,
        model_name="v0115_live_bug363_idler_n8",
        verify_mode="final_reload",
        replace_if_exists=True,
        skip_preview=True,
    )
    assert job.get("status") == "succeeded", f"BUG-363 job failed: {job}"
    res = job.get("result") or {}
    assert res.get("saved_file_reloaded_and_verified") is True, (
        f"BUG-363 missing saved_reload: {res}"
    )
    ops_list = _ops(job["job_id"])
    n8_op = next(op for op in ops_list if isinstance(op, dict) and op.get("label") == "n8")
    ext = n8_op.get("feature_extent_mm") or {}
    z_min, z_max = float(ext["min"][2]), float(ext["max"][2])
    assert abs(z_min - 0.0) < 0.05 and abs(z_max - 191.5) < 0.05, (
        f"Expected n8 Z extent [0, 191.5], got [{z_min}, {z_max}]"
    )
    return {
        "ok": True,
        "job_id": job.get("job_id"),
        "source_cad_detected": rec.get("source_cad"),
        "n8_z_extent_mm": [z_min, z_max],
        "saved_file_reloaded_and_verified": True,
    }


def _verify_bug362_solid_revolve() -> dict[str, Any]:
    ir_doc = {
        "schema_version": "crosscad-ir/1.0",
        "source_cad": "creo",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_rev",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [
                    {"kind": "line", "x1": 0.01, "y1": 0.0, "x2": 0.025, "y2": 0.0},
                    {"kind": "line", "x1": 0.025, "y1": 0.0, "x2": 0.025, "y2": 0.03},
                    {"kind": "line", "x1": 0.025, "y1": 0.03, "x2": 0.01, "y2": 0.03},
                    {"kind": "line", "x1": 0.01, "y1": 0.03, "x2": 0.01, "y2": 0.0},
                    {
                        "kind": "line",
                        "x1": 0.0,
                        "y1": -0.01,
                        "x2": 0.0,
                        "y2": 0.04,
                        "construction": True,
                    },
                ],
            },
            {
                "id": "rev1",
                "type": "revolve",
                "sketch": "sk_rev",
                "operation": "boss",
                "axis": {"x1": 0.0, "y1": -0.01, "x2": 0.0, "y2": 0.04},
                "angle": 6.283185307179586,
            },
        ],
    }
    job = _exec_ir(
        ir_doc,
        model_name="v0115_live_bug362_revolve",
        verify_mode="final_reload",
        replace_if_exists=True,
        skip_preview=True,
    )
    assert job.get("status") == "succeeded", f"BUG-362 job failed: {job}"
    res = job.get("result") or {}
    assert res.get("saved_file_reloaded_and_verified") is True
    return {
        "ok": True,
        "job_id": job.get("job_id"),
        "saved_file_reloaded_and_verified": True,
    }


def _verify_bug364_365_export_roundtrip() -> dict[str, Any]:
    ops = [
        {
            "op": "sketch",
            "label": "sk_base",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-20.0, -15.0], "max": [20.0, 15.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_asym",
            "sketch": "sk_base",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "depth2": 12.0,
            "direction": "positive",
        },
        {
            "op": "sketch",
            "label": "sk_cut",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [{"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": 5.0}],
        },
        {
            "op": "extrude",
            "label": "ext_both_cut",
            "sketch": "sk_cut",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "symmetric",
        },
        {
            "op": "round",
            "label": "rnd_single",
            "size": 2.0,
            "propagate": "single",
            "references": [
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "point_mm": [20.0, 0.0, 20.0],
                        "tolerance_mm": 0.5,
                        "ambiguity": "nearest",
                    }
                }
            ],
        },
    ]
    build_job = _exec_plan(
        ops,
        model_name="v0115_live_bug364_365_rt",
        verify_mode="final_reload",
        replace_if_exists=True,
        skip_preview=True,
    )
    assert build_job.get("status") == "succeeded", f"Build job failed: {build_job}"
    model_id = build_job["model_id"]
    assert (build_job.get("result") or {}).get("saved_file_reloaded_and_verified") is True

    exp_job = _exec_plan(
        [{"op": "export_ir_source"}],
        model_id=model_id,
        skip_preview=True,
    )
    assert exp_job.get("status") == "succeeded", f"export_ir_source failed: {exp_job}"
    exp_op = _ops(exp_job["job_id"])[0]
    if isinstance(exp_op.get("ir_source"), dict):
        raw_source = exp_op["ir_source"]
    else:
        raw_path_str = (
            exp_op.get("path") or exp_op.get("output_path") or exp_op.get("ir_source_file") or ""
        )
        raw_ir_path = Path(raw_path_str)
        assert raw_ir_path.is_file(), f"Missing exported IR source file in {exp_op}"
        raw_source = json.loads(raw_ir_path.read_text(encoding="utf-8"))
    exported = normalize_creo_ir_source(raw_source)
    g = exported.graph
    assert g.get("source_cad") == "creo"
    assert g.get("extrude_direction_basis") == "sketch_frame"
    exts = [n for n in g["nodes"] if n.get("type") == "extrude"]
    fillets = [n for n in g["nodes"] if n.get("type") == "fillet"]
    has_depth2 = any(
        n.get("operation") == "boss"
        and abs(float(n.get("depth", 0.0)) - 0.020) < 1e-6
        and abs(float(n.get("depth2", 0.0)) - 0.012) < 1e-6
        for n in exts
    )
    has_both_thru = any(
        n.get("operation") == "cut" and n.get("end") == "through_all_both" for n in exts
    )
    has_single_rnd = any(n.get("propagate_tangent") is False for n in fillets)
    assert has_depth2, f"Missing asymmetric depth2 in exported extrudes: {exts}"
    assert has_both_thru, f"Missing through_all_both cut in exported extrudes: {exts}"
    assert has_single_rnd, f"Missing propagate_tangent=False in exported fillets: {fillets}"
    return {
        "ok": True,
        "build_job_id": build_job.get("job_id"),
        "export_job_id": exp_job.get("job_id"),
        "extrude_count": len(exts),
        "fillet_count": len(fillets),
        "has_depth2": has_depth2,
        "has_both_thru": has_both_thru,
        "has_single_rnd": has_single_rnd,
    }


def main() -> int:
    sess = asyncio.run(server.creo_session_status())
    print("SESSION:", json.dumps(sess, ensure_ascii=False)[:400])
    results = {
        "bug363_idler_prefix": _verify_bug363_idler_prefix(),
        "bug362_solid_revolve": _verify_bug362_solid_revolve(),
        "bug364_365_export_roundtrip": _verify_bug364_365_export_roundtrip(),
    }
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
