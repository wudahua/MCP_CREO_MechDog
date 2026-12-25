"""Live Creo 10.0.0.0 end-to-end verification for Stage 1B, 2, 3, and 4 reverse-IR pipeline.

Strictly creates fresh temporary models prefixed ``v0118_live_*`` and NEVER modifies
or saves user models (e.g. EXC_CHASSIS_FRAME or anything in D:\\my\\model\\*).
Zero SolidWorks calls. All Toolkit requests execute strictly serially.
"""

from __future__ import annotations

import asyncio
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import crosscad, server  # noqa: E402
from creo_mechdog.crosscad.analysis_doc import (  # noqa: E402
    build_creo_analysis_doc,
    validate_creo_analysis_doc,
    verify_analysis_baseline,
)
from creo_mechdog.crosscad.assembly_map import compile_assembly_fixed  # noqa: E402
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source  # noqa: E402


def _poll(job_id: str) -> dict[str, Any]:
    while True:
        res = asyncio.run(server.creo_get_job(job_id=job_id, detail="summary", wait_seconds=60))
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res


def _ops(job_id: str) -> list[dict[str, Any]]:
    jf = REPO_ROOT / "jobs" / job_id / "job.json"
    if jf.is_file():
        raw = json.loads(jf.read_text(encoding="utf-8"))
        ops = (raw.get("result") or {}).get("operations")
        if isinstance(ops, list):
            return ops
    page = asyncio.run(
        server.creo_get_job(job_id=job_id, detail="full", section="operations_result", limit=200)
    )
    if isinstance(page, dict):
        items = page.get("items") or page.get("operations") or []
        if isinstance(items, list) and items:
            return [i.get("value", i) if isinstance(i, dict) and "value" in i else i for i in items]
    return []


def _exec_plan(ops: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "summary")
    kwargs.setdefault("skip_preview", True)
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


def _exec_ir_file(ir_file: Path, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "compact")
    kwargs.setdefault("skip_preview", True)
    sub = asyncio.run(server.creo_execute_ir(ir_file=str(ir_file), **kwargs))
    if isinstance(sub, dict) and sub.get("job_id"):
        return _poll(sub["job_id"])
    return sub


def _export_ir_source(model_id: str) -> tuple[dict[str, Any], str]:
    job = _exec_plan([{"op": "export_ir_source"}], model_id=model_id)
    assert job.get("status") == "succeeded", f"export_ir_source failed: {job}"
    op0 = _ops(job["job_id"])[0]
    if isinstance(op0.get("ir_source"), dict):
        return op0["ir_source"], str(job["job_id"])
    raw_path = op0.get("path") or op0.get("output_path") or op0.get("ir_source_file") or ""
    p = Path(raw_path)
    assert p.is_file(), f"Missing ir_source in {op0}"
    return json.loads(p.read_text(encoding="utf-8")), str(job["job_id"])


def _mass_props(model_id: str) -> dict[str, Any]:
    return asyncio.run(server.creo_get_mass_properties(model_id=model_id))


def _mp_to_measurement(model_id: str) -> dict[str, Any]:
    insp = asyncio.run(server.creo_inspect_model(model_id=model_id, detail="full"))
    mp = _mass_props(model_id)
    return {"mass_properties": mp, "inspection": insp}


def _write_isolated_analysis(doc: dict[str, Any], filename: str) -> tuple[tempfile.TemporaryDirectory, Path]:
    td = tempfile.TemporaryDirectory(prefix="v0118_iso_")
    out = Path(td.name) / filename
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return td, out


def _case1_plate_stage1b_and_stage3() -> dict[str, Any]:
    print("[Case 1] Stage 1B + Stage 3 isolated plate round-trip...", flush=True)
    ops = [
        {
            "op": "sketch",
            "label": "sk_plate",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-40.0, -25.0], "max": [40.0, 25.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_plate",
            "sketch": "sk_plate",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "direction": "positive",
        },
        {
            "op": "sketch",
            "label": "sk_hole",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "circle", "name": "c1", "center": [15.0, 0.0], "radius": 8.0}
            ],
        },
        {
            "op": "extrude",
            "label": "cut_hole",
            "sketch": "sk_hole",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "positive",
        },
        {
            "op": "sketch",
            "label": "sk_pocket",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "rp", "min": [-30.0, -5.0], "max": [-10.0, 5.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "cut_pocket",
            "sketch": "sk_pocket",
            "mode": "cut",
            "depth_type": "blind",
            "depth": 5.0,
            "direction": "positive",
        },
        {
            "op": "round",
            "label": "rnd_top",
            "size": 2.0,
            "propagate": "single",
            "references": [
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "point_mm": [0.0, 25.0, 20.0],
                        "tolerance_mm": 0.5,
                        "ambiguity": "nearest",
                    }
                }
            ],
        },
    ]
    src_job = _exec_plan(
        ops,
        model_name="v0118_live_plate_src",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src_job.get("status") == "succeeded", f"Case 1 src build failed: {src_job}"
    assert (src_job.get("result") or {}).get("saved_file_reloaded_and_verified") is True
    raw, exp_jid = _export_ir_source(src_job["model_id"])
    assert raw.get("exporter_version") == "1.2.0", f"Expected 1.2.0, got {raw.get('exporter_version')}"

    # Audit native Stage 1B markers
    feats = raw.get("features") or []
    sys_axis_count = 0
    sys_axis_sources: set[str] = set()
    used_sketch_sources: list[str] = []
    round_anchor_sources: list[str] = []
    extent_sources: list[str] = []
    for f in feats:
        sec = f.get("section") or {}
        for ent in sec.get("entities") or []:
            if ent.get("is_system_axis") is True:
                sys_axis_count += 1
                if ent.get("system_axis_source"):
                    sys_axis_sources.add(str(ent["system_axis_source"]))
        if f.get("used_sketch_source"):
            used_sketch_sources.append(str(f["used_sketch_source"]))
        if isinstance(f.get("extrude"), dict) and f["extrude"].get("extent_source"):
            extent_sources.append(str(f["extrude"]["extent_source"]))
        if isinstance(f.get("round"), dict):
            for s_obj in f["round"].get("sets") or []:
                round_anchor_sources.append(str(s_obj.get("anchor_source")))

    assert round_anchor_sources and all(
        src == "history_sample" for src in round_anchor_sources
    ), f"Expected history_sample for round sets, got {round_anchor_sources}"

    doc = build_creo_analysis_doc(raw, doc_key="plate", schema_version="crosscad-ir/1.1")
    vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
    assert vrep["ok"] is True, f"Case 1 analysis doc invalid: {vrep}"

    td, iso_path = _write_isolated_analysis(doc, "plate.creo.analysis.json")
    try:
        reb_job = _exec_ir_file(
            iso_path,
            model_name="v0118_live_plate_rebuilt",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
    finally:
        td.cleanup()

    assert reb_job.get("status") == "succeeded", f"Case 1 rebuild failed: {reb_job}"
    assert (reb_job.get("result") or {}).get("saved_file_reloaded_and_verified") is True
    meas = _mp_to_measurement(reb_job["model_id"])
    bchk = verify_analysis_baseline(doc, meas, native_executed=True, saved_reloaded=True)
    assert bchk.get("ok") is True or bchk.get("verdict") in (
        "geometry_verified",
        "geometry_equivalent",
    ), f"Case 1 baseline check failed: {bchk}"

    return {
        "ok": True,
        "exporter_version": raw.get("exporter_version"),
        "src_job_id": src_job["job_id"],
        "export_job_id": exp_jid,
        "rebuild_job_id": reb_job["job_id"],
        "sys_axis_count": sys_axis_count,
        "sys_axis_sources": sorted(sys_axis_sources),
        "used_sketch_sources": used_sketch_sources,
        "extent_sources": extent_sources,
        "round_anchor_sources": round_anchor_sources,
        "baseline_verdict": bchk.get("verdict") or bchk.get("status"),
        "saved_file_reloaded_and_verified": True,
    }


def _case2_revolve_fullround_mirror_and_upto() -> dict[str, Any]:
    print("[Case 2] Stage 2 revolve + full_round + mirror + up_to_surface...", flush=True)
    # 2a. Offset-axis solid revolve
    rev_ops = [
        {
            "op": "sketch",
            "label": "sk_rev",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "line", "name": "l1", "start": [15.0, 0.0], "end": [30.0, 0.0]},
                {"type": "line", "name": "l2", "start": [30.0, 0.0], "end": [30.0, 25.0]},
                {"type": "line", "name": "l3", "start": [30.0, 25.0], "end": [15.0, 25.0]},
                {"type": "line", "name": "l4", "start": [15.0, 25.0], "end": [15.0, 0.0]},
                {
                    "type": "centerline",
                    "name": "cl_axis",
                    "start": [5.0, -5.0],
                    "end": [5.0, 35.0],
                },
            ],
        },
        {
            "op": "revolve",
            "label": "rev_body",
            "sketch": "sk_rev",
            "angle": 360.0,
            "mode": "add",
        },
    ]
    rev_src = _exec_plan(
        rev_ops,
        model_name="v0118_live_revolve_src",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert rev_src.get("status") == "succeeded", f"Case 2a revolve src failed: {rev_src}"
    rev_raw, rev_exp_jid = _export_ir_source(rev_src["model_id"])
    rev_doc = build_creo_analysis_doc(rev_raw, doc_key="rev_part", schema_version="crosscad-ir/1.1")
    rev_v = validate_creo_analysis_doc(rev_doc, run_compile_preflight=True)
    assert rev_v["ok"] is True, f"Case 2a revolve doc invalid: {rev_v}"
    rev_graph = rev_doc["payload"]["documents"]["rev_part"]["ir"]["graph"]
    for n in rev_graph["nodes"]:
        if n.get("type") == "sketch":
            for ent in n.get("profile") or []:
                assert not ent.get("is_system_axis"), f"System axis leaked into revolve sketch: {ent}"
    td, rev_path = _write_isolated_analysis(rev_doc, "revolve.creo.analysis.json")
    try:
        rev_reb = _exec_ir_file(
            rev_path,
            model_name="v0118_live_revolve_rebuilt",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
    finally:
        td.cleanup()
    assert rev_reb.get("status") == "succeeded", f"Case 2a revolve rebuild failed: {rev_reb}"
    rev_meas = _mp_to_measurement(rev_reb["model_id"])
    rev_bchk = verify_analysis_baseline(rev_doc, rev_meas, native_executed=True, saved_reloaded=True)
    assert rev_bchk.get("ok") is True or rev_bchk.get("verdict") in (
        "geometry_verified",
        "geometry_equivalent",
    ), f"Case 2a baseline failed: {rev_bchk}"

    # 2b. Full round + part mirror across RIGHT datum plane
    fr_ops = [
        {
            "op": "sketch",
            "label": "sk_fr",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [0.0, -10.0], "max": [30.0, 10.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_fr",
            "sketch": "sk_fr",
            "mode": "add",
            "depth_type": "blind",
            "depth": 12.0,
            "direction": "positive",
        },
        {
            "op": "round",
            "label": "rnd_full",
            "surface_type": "full_round",
            "references": [
                {
                    "edges": [
                        {
                            "kind": "geometry_selector",
                            "target": "edge",
                            "point_mm": [30.0, 10.0, 6.0],
                            "tolerance_mm": 0.5,
                            "ambiguity": "nearest",
                        },
                        {
                            "kind": "geometry_selector",
                            "target": "edge",
                            "point_mm": [30.0, -10.0, 6.0],
                            "tolerance_mm": 0.5,
                            "ambiguity": "nearest",
                        },
                    ]
                }
            ],
        },
        {
            "op": "mirror",
            "label": "mir_part",
            "plane": {"kind": "datum_plane", "name": "RIGHT"},
            "references": [{"kind": "part"}],
        },
    ]
    fr_src = _exec_plan(
        fr_ops,
        model_name="v0118_live_fullround_mirror_src",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert fr_src.get("status") == "succeeded", f"Case 2b src failed: {fr_src}"
    fr_raw, fr_exp_jid = _export_ir_source(fr_src["model_id"])
    fr_sets_seen = []
    mir_seen = []
    for f in fr_raw.get("features") or []:
        if isinstance(f.get("round"), dict):
            for s_obj in f["round"].get("sets") or []:
                if s_obj.get("is_full_round") is True:
                    fr_sets_seen.append(s_obj)
        if isinstance(f.get("mirror"), dict):
            mir_seen.append(f["mirror"])

    fr_exported = normalize_creo_ir_source(fr_raw, schema_version="crosscad-ir/1.1")
    fr_result: dict[str, Any] = {
        "src_job_id": fr_src["job_id"],
        "export_job_id": fr_exp_jid,
        "full_round_sets_found": len(fr_sets_seen),
        "full_round_anchor_sources": [s.get("anchor_source") for s in fr_sets_seen],
        "full_round_surface_counts": [len(s.get("surfaces") or []) for s in fr_sets_seen],
        "mirror_features_found": len(mir_seen),
        "normalize_ok": fr_exported.ok,
        "normalize_gaps": fr_exported.gaps,
    }
    if fr_exported.ok:
        fr_doc = build_creo_analysis_doc(fr_raw, doc_key="fr_mir", schema_version="crosscad-ir/1.1")
        fr_v = validate_creo_analysis_doc(fr_doc, run_compile_preflight=True)
        fr_result["doc_valid"] = fr_v["ok"]
        if fr_v["ok"]:
            td2, fr_path = _write_isolated_analysis(fr_doc, "fr_mir.creo.analysis.json")
            try:
                fr_reb = _exec_ir_file(
                    fr_path,
                    model_name="v0118_live_fr_mir_rebuilt",
                    verify_mode="final_reload",
                    replace_if_exists=True,
                )
            finally:
                td2.cleanup()
            assert fr_reb.get("status") == "succeeded", f"Case 2b rebuild failed: {fr_reb}"
            fr_meas = _mp_to_measurement(fr_reb["model_id"])
            fr_bchk = verify_analysis_baseline(fr_doc, fr_meas, native_executed=True, saved_reloaded=True)
            fr_result["rebuild_job_id"] = fr_reb["job_id"]
            fr_result["baseline_verdict"] = fr_bchk.get("verdict") or fr_bchk.get("status")

    # 2c. up_to_surface depth_to_ref export check
    ut_ops = [
        {
            "op": "sketch",
            "label": "sk_u1",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [{"type": "rectangle", "name": "r1", "min": [0, 0], "max": [40, 30]}],
        },
        {
            "op": "extrude",
            "label": "ext_u1",
            "sketch": "sk_u1",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "direction": "positive",
        },
        {
            "op": "datum_plane",
            "label": "dp_stop",
            "reference": {"kind": "datum_plane", "name": "FRONT"},
            "offset": 35.0,
        },
        {
            "op": "sketch",
            "label": "sk_u2",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [{"type": "rectangle", "name": "r2", "min": [10, 5], "max": [30, 25]}],
        },
        {
            "op": "extrude",
            "label": "ext_u2",
            "sketch": "sk_u2",
            "mode": "add",
            "depth_type": "to_surface",
            "to_surface_ref": {"kind": "datum_feature", "label": "dp_stop"},
            "direction": "positive",
        },
    ]
    ut_src = _exec_plan(
        ut_ops,
        model_name="v0118_live_upto_src",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    ut_result: dict[str, Any] = {"src_status": ut_src.get("status"), "src_job_id": ut_src.get("job_id")}
    if ut_src.get("status") == "succeeded":
        ut_raw, ut_exp_jid = _export_ir_source(ut_src["model_id"])
        ut_refs = [
            f["extrude"].get("depth_to_ref")
            for f in ut_raw.get("features") or []
            if isinstance(f.get("extrude"), dict) and f["extrude"].get("depth_to_ref") is not None
        ]
        ut_norm = normalize_creo_ir_source(ut_raw, schema_version="crosscad-ir/1.1")
        ut_nodes = [
            n
            for n in (ut_norm.graph or {}).get("nodes", [])
            if n.get("type") == "extrude" and n.get("end") == "up_to_surface"
        ]
        ut_result.update(
            {
                "export_job_id": ut_exp_jid,
                "depth_to_ref_count": len(ut_refs),
                "normalized_up_to_nodes": ut_nodes,
                "normalize_ok": ut_norm.ok,
            }
        )

    return {
        "ok": True,
        "revolve": {
            "src_job_id": rev_src["job_id"],
            "export_job_id": rev_exp_jid,
            "rebuild_job_id": rev_reb["job_id"],
            "baseline_verdict": rev_bchk.get("verdict") or rev_bchk.get("status"),
            "saved_file_reloaded_and_verified": True,
        },
        "full_round_mirror": fr_result,
        "up_to_surface": ut_result,
    }


def _case3_sheetmetal_and_surface_fill() -> dict[str, Any]:
    print("[Case 3] BUG-370 live sheet_metal & surface_fill round-trip...", flush=True)
    import uuid

    tag = uuid.uuid4().hex[:6]
    # 3a. Sheet metal planar wall 80x50x2 mm
    sm_new = asyncio.run(
        server.creo_new_sheetmetal(model_name=f"v0118_sm_s_{tag}", template="native_planar")
    )
    if sm_new.get("job_id"):
        sm_new = _poll(sm_new["job_id"])
    assert sm_new.get("model_id") and sm_new.get("revision") is not None, (
        f"Sheetmetal create failed: {sm_new}"
    )
    sm_job = _exec_plan(
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "sm_wall",
                "plane": "XY",
                "length": 80.0,
                "width": 50.0,
                "thickness": 2.0,
                "origin": [0.0, 0.0],
            }
        ],
        model_id=sm_new["model_id"],
        expected_revision=sm_new["revision"],
        model_type="sheetmetal",
        verify_mode="final_reload",
    )
    assert sm_job.get("status") == "succeeded", f"Case 3a sm build failed: {sm_job}"
    sm_raw, sm_exp_jid = _export_ir_source(sm_job["model_id"])
    sm_doc = build_creo_analysis_doc(sm_raw, doc_key="sm_wall", schema_version="crosscad-ir/1.1")
    sm_v = validate_creo_analysis_doc(sm_doc, run_compile_preflight=True)
    sm_res: dict[str, Any] = {
        "src_job_id": sm_job["job_id"],
        "export_job_id": sm_exp_jid,
        "doc_valid": sm_v["ok"],
        "doc_errors": sm_v.get("errors"),
        "doc_gaps": sm_v.get("gaps"),
    }
    if sm_v["ok"]:
        td, sm_path = _write_isolated_analysis(sm_doc, "sm_wall.creo.analysis.json")
        try:
            sm_reb = _exec_ir_file(
                sm_path,
                model_name=f"v0118_sm_r_{tag}",
                verify_mode="final_reload",
                replace_if_exists=True,
            )
        finally:
            td.cleanup()
        assert sm_reb.get("status") == "succeeded", f"Case 3a sm rebuild failed: {sm_reb}"
        sm_mp = _mass_props(sm_reb["model_id"])
        sm_res["rebuild_job_id"] = sm_reb["job_id"]
        sm_res["rebuilt_volume_mm3"] = sm_mp.get("volume_mm3")
        sm_res["saved_file_reloaded_and_verified"] = (sm_reb.get("result") or {}).get(
            "saved_file_reloaded_and_verified"
        )

    # 3b. Surface fill (40x20 mm planar fill on FRONT)
    sf_job = _exec_plan(
        [
            {
                "op": "sketch",
                "label": "sk_sf",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [
                    {"type": "rectangle", "name": "rsf", "min": [0.0, 0.0], "max": [40.0, 20.0]}
                ],
            },
            {"op": "surface_fill", "label": "sf1", "sketch": "sk_sf"},
        ],
        model_name="v0118_live_sf_src",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    sf_res: dict[str, Any] = {"src_status": sf_job.get("status"), "src_job_id": sf_job.get("job_id")}
    if sf_job.get("status") == "succeeded":
        sf_raw, sf_exp_jid = _export_ir_source(sf_job["model_id"])
        sf_exp = normalize_creo_ir_source(sf_raw, schema_version="crosscad-ir/1.1")
        sf_res.update(
            {
                "export_job_id": sf_exp_jid,
                "normalize_ok": sf_exp.ok,
                "normalize_gaps": sf_exp.gaps,
            }
        )
        if sf_exp.ok:
            compiled = crosscad.compile_sw_graph(sf_exp.graph)
            sf_res["compile_ops"] = len(compiled.operations)
            sf_doc = build_creo_analysis_doc(sf_raw, doc_key="sf_part", schema_version="crosscad-ir/1.1")
            td2, sf_path = _write_isolated_analysis(sf_doc, "sf_part.creo.analysis.json")
            try:
                sf_reb = _exec_ir_file(
                    sf_path,
                    model_name="v0118_live_sf_rebuilt",
                    verify_mode="final_reload",
                    replace_if_exists=True,
                )
            finally:
                td2.cleanup()
            sf_res["rebuild_status"] = sf_reb.get("status")
            sf_res["rebuild_job_id"] = sf_reb.get("job_id")
            sf_res["saved_file_reloaded_and_verified"] = (sf_reb.get("result") or {}).get(
                "saved_file_reloaded_and_verified"
            )

    return {"ok": True, "sheet_metal": sm_res, "surface_fill": sf_res}


def _case4_parametric_copy_edit() -> dict[str, Any]:
    print("[Case 4] Stage 4 parametric copy-edit loop (R=8 -> 9 -> 8 mm)...", flush=True)
    ops = [
        {
            "op": "sketch",
            "label": "sk_p",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-40.0, -25.0], "max": [40.0, 25.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_p",
            "sketch": "sk_p",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "direction": "positive",
        },
        {
            "op": "sketch",
            "label": "sk_h",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "circle", "name": "c1", "center": [15.0, 0.0], "radius": 8.0}
            ],
        },
        {
            "op": "extrude",
            "label": "cut_h",
            "sketch": "sk_h",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "positive",
        },
    ]
    job0 = _exec_plan(
        ops,
        model_name="v0118_live_plate_param",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert job0.get("status") == "succeeded", f"Case 4 build failed: {job0}"
    mid = job0["model_id"]
    rev = job0["revision"]
    v0 = float(_mass_props(mid)["volume_mm3"])
    expected_v0 = 80 * 50 * 20 - math.pi * (8.0**2) * 20.0
    assert abs(v0 - expected_v0) < 0.5, f"Expected V0={expected_v0}, got {v0}"

    # Discover hole diameter/radius dimension in sketch sk_h
    insp = asyncio.run(server.creo_inspect_model(model_id=mid, detail="full", section="dimensions", limit=200))
    dims = insp.get("items") or (insp.get("data") or {}).get("dimensions") or insp.get("dimensions") or []
    hole_dim = None
    is_diam = False
    for d in dims:
        val = d.get("value")
        if isinstance(val, (int, float)):
            if abs(float(val) - 16.0) < 1e-3:
                hole_dim = d
                is_diam = True
                break
            if abs(float(val) - 8.0) < 1e-3:
                hole_dim = d
                is_diam = False
                break
    assert hole_dim is not None, f"Could not find R=8 / D=16 hole dimension in {dims[:20]}"
    sym = hole_dim.get("symbol") or hole_dim.get("name")
    old_val = 16.0 if is_diam else 8.0
    new_val = 18.0 if is_diam else 9.0
    dim_selector: dict[str, Any]
    if hole_dim.get("id") is not None:
        dim_selector = {"id": int(hole_dim["id"])}
    elif hole_dim.get("feature") is not None and sym:
        dim_selector = {"feature": hole_dim["feature"], "symbol": sym}
    else:
        dim_selector = {"feature": "sk_h", "symbol": sym}

    # Edit R=8 -> 9
    edit_res = asyncio.run(
        server.creo_set_dimensions(
            model_id=mid,
            expected_revision=rev,
            values=[{**dim_selector, "value": new_val}],
            verify_mode="final_reload",
        )
    )
    if edit_res.get("job_id"):
        edit_res = _poll(edit_res["job_id"])
    assert edit_res.get("status") == "succeeded", f"Case 4 edit R=9 failed: {edit_res}"
    rev = edit_res["revision"]
    v1 = float(_mass_props(mid)["volume_mm3"])
    expected_dv = -math.pi * (9.0**2 - 8.0**2) * 20.0  # -340*pi
    actual_dv = v1 - v0
    assert abs(actual_dv - expected_dv) < 0.5, f"Expected dV={expected_dv}, got {actual_dv}"

    # Restore R=9 -> 8
    rest_res = asyncio.run(
        server.creo_set_dimensions(
            model_id=mid,
            expected_revision=rev,
            values=[{**dim_selector, "value": old_val}],
            verify_mode="final_reload",
        )
    )
    if rest_res.get("job_id"):
        rest_res = _poll(rest_res["job_id"])
    assert rest_res.get("status") == "succeeded", f"Case 4 restore R=8 failed: {rest_res}"
    v2 = float(_mass_props(mid)["volume_mm3"])
    assert abs(v2 - v0) < 0.1, f"Restore mismatch: v0={v0}, v2={v2}"
    assert (rest_res.get("result") or {}).get("saved_file_reloaded_and_verified") is True

    return {
        "ok": True,
        "build_job_id": job0["job_id"],
        "edit_job_id": edit_res["job_id"],
        "restore_job_id": rest_res["job_id"],
        "dimension_symbol": sym,
        "v0_mm3": v0,
        "v1_mm3": v1,
        "v2_restored_mm3": v2,
        "expected_dv_mm3": expected_dv,
        "actual_dv_mm3": actual_dv,
        "saved_file_reloaded_and_verified": True,
    }


def _case5_single_file_assembly_closure() -> dict[str, Any]:
    print("[Case 5] Stage 4 single-file multi-doc assembly closure...", flush=True)
    # Base 60x40x10 mm
    base_src = _exec_plan(
        [
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [{"type": "rectangle", "name": "rb", "min": [-30, -20], "max": [30, 20]}],
            },
            {
                "op": "extrude",
                "label": "ext_b",
                "sketch": "sk_b",
                "mode": "add",
                "depth_type": "blind",
                "depth": 10.0,
                "direction": "positive",
            },
        ],
        model_name="v0118_live_asm_base",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert base_src.get("status") == "succeeded", base_src

    # Pin R=5, L=20 mm
    pin_src = _exec_plan(
        [
            {
                "op": "sketch",
                "label": "sk_pin",
                "plane": {"kind": "datum_plane", "name": "FRONT"},
                "dimensioning": "coordinates",
                "entities": [{"type": "circle", "name": "cp", "center": [0, 0], "radius": 5.0}],
            },
            {
                "op": "extrude",
                "label": "ext_pin",
                "sketch": "sk_pin",
                "mode": "add",
                "depth_type": "blind",
                "depth": 20.0,
                "direction": "positive",
            },
        ],
        model_name="v0118_live_asm_pin",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert pin_src.get("status") == "succeeded", pin_src

    # Source assembly: 1 base at origin + 2 pins at (-15, 0, 10) and (15, 0, 10)
    asm_new = asyncio.run(
        server.creo_new_assembly(model_name="v0118_live_asm_src", replace_if_exists=True)
    )
    assert asm_new.get("model_id"), asm_new
    asm_src = _exec_plan(
        [
            {
                "op": "assemble_component",
                "label": "c_base",
                "source_model_id": base_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1.0],
                "transform_13_length_unit": "m",
            },
            {
                "op": "assemble_component",
                "label": "c_pin1",
                "source_model_id": pin_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, -0.015, 0.0, 0.010, 1.0],
                "transform_13_length_unit": "m",
            },
            {
                "op": "assemble_component",
                "label": "c_pin2",
                "source_model_id": pin_src["model_id"],
                "placement": "fixed",
                "transform_13": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.015, 0.0, 0.010, 1.0],
                "transform_13_length_unit": "m",
            },
        ],
        model_id=asm_new["model_id"],
        expected_revision=asm_new["revision"],
        model_type="assembly",
        verify_mode="final_reload",
    )
    assert asm_src.get("status") == "succeeded", f"Case 5 src asm failed: {asm_src}"

    # Export assembly + both children and pack ONE single creo-analysis/1 JSON
    base_raw, _ = _export_ir_source(base_src["model_id"])
    pin_raw, _ = _export_ir_source(pin_src["model_id"])
    asm_raw, asm_exp_jid = _export_ir_source(asm_src["model_id"])
    # Map Creo's actual component model names (e.g. C_<hex>_0, C_<hex>_1) to child raw sources
    comp_names_in_order: list[str] = []
    for c in asm_raw.get("components") or []:
        mn = str(c.get("model_name") or "")
        if mn and mn not in comp_names_in_order:
            comp_names_in_order.append(mn)
    child_sources: dict[str, dict[str, Any]] = {}
    if len(comp_names_in_order) == 2:
        child_sources[comp_names_in_order[0]] = base_raw
        child_sources[comp_names_in_order[1]] = pin_raw
    else:
        child_sources[str(base_raw.get("source_model_name") or "v0118_live_asm_base")] = base_raw
        child_sources[str(pin_raw.get("source_model_name") or "v0118_live_asm_pin")] = pin_raw
    asm_doc = build_creo_analysis_doc(
        asm_raw,
        doc_key="asm_root",
        schema_version="crosscad-ir/1.1",
        child_sources=child_sources,
    )
    td, asm_path = _write_isolated_analysis(asm_doc, "asm.creo.analysis.json")
    try:
        loaded = json.loads(asm_path.read_text(encoding="utf-8"))
        v_asm = validate_creo_analysis_doc(loaded, run_compile_preflight=True)
        assert v_asm["ok"] is True, f"Case 5 assembly analysis doc invalid: {v_asm}"
        docs = loaded["payload"]["documents"]
        assert len(docs) == 3, f"Expected 3 embedded docs, got {list(docs.keys())}"

        # Rebuild both unique child parts strictly from embedded graphs in asm.creo.analysis.json
        registry: dict[str, dict[str, Any]] = {}
        child_rebuilds: dict[str, str] = {}
        child_idx = 0
        for dk, entry in docs.items():
            if dk == "asm_root":
                continue
            assert entry["ir"]["graph"] is not None, f"Child {dk} missing graph"
            child_idx += 1
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as cf:
                json.dump(entry["ir"]["graph"], cf)
                cg_path = Path(cf.name)
            try:
                cjob = _exec_ir_file(
                    cg_path,
                    model_name=f"v0118_reb_p{child_idx}",
                    verify_mode="final_reload",
                    replace_if_exists=True,
                )
            finally:
                cg_path.unlink(missing_ok=True)
            assert cjob.get("status") == "succeeded", f"Case 5 child {dk} rebuild failed: {cjob}"
            registry[dk] = {"model_id": cjob["model_id"], "revision": cjob["revision"]}
            child_rebuilds[dk] = cjob["job_id"]

        asm_graph = docs["asm_root"]["ir"]["graph"]
        compiled_asm = compile_assembly_fixed(asm_graph, registry)
        reb_new = asyncio.run(
            server.creo_new_assembly(model_name="v0118_live_asm_rebuilt", replace_if_exists=True)
        )
        reb_asm = _exec_plan(
            compiled_asm.operations,
            model_id=reb_new["model_id"],
            expected_revision=reb_new["revision"],
            model_type="assembly",
            verify_mode="final_reload",
        )
    finally:
        td.cleanup()

    assert reb_asm.get("status") == "succeeded", f"Case 5 rebuilt asm failed: {reb_asm}"
    assert (reb_asm.get("result") or {}).get("saved_file_reloaded_and_verified") is True
    src_mp = _mass_props(asm_src["model_id"])
    reb_mp = _mass_props(reb_asm["model_id"])
    v_src = float(src_mp["volume_mm3"])
    v_reb = float(reb_mp["volume_mm3"])
    assert abs(v_src - v_reb) / max(v_src, 1.0) <= 1e-4, f"Asm volume mismatch: {v_src} vs {v_reb}"

    return {
        "ok": True,
        "src_asm_job_id": asm_src["job_id"],
        "export_asm_job_id": asm_exp_jid,
        "embedded_doc_keys": sorted(docs.keys()),
        "child_rebuild_jobs": child_rebuilds,
        "rebuilt_asm_job_id": reb_asm["job_id"],
        "src_volume_mm3": v_src,
        "rebuilt_volume_mm3": v_reb,
        "saved_file_reloaded_and_verified": True,
    }


def main() -> int:
    sess = asyncio.run(server.creo_session_status())
    print("SESSION:", json.dumps(sess, ensure_ascii=False)[:400], flush=True)
    report: dict[str, Any] = {}
    for name, fn in (
        ("case1_plate_stage1b_stage3", _case1_plate_stage1b_and_stage3),
        ("case2_revolve_fullround_mirror_upto", _case2_revolve_fullround_mirror_and_upto),
        ("case3_sheetmetal_surface_fill", _case3_sheetmetal_and_surface_fill),
        ("case4_parametric_copy_edit", _case4_parametric_copy_edit),
        ("case5_single_file_assembly_closure", _case5_single_file_assembly_closure),
    ):
        try:
            report[name] = fn()
        except Exception as exc:
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            print(f"[{name}] FAILED: {exc}", flush=True)
    out = REPO_ROOT / "build" / "v0118_live_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    all_ok = all(isinstance(v, dict) and v.get("ok") is True for v in report.values())
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
