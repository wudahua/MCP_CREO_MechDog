"""Live Creo 10.0.0.0 verification for v0.119.0 offline-enhanced pipeline & 2026-12-26 fixes.

Creates fresh temporary models prefixed ``v0119_live_*`` and NEVER modifies or saves
user models. Zero SolidWorks calls. All Toolkit requests execute strictly serially.
"""

from __future__ import annotations

import asyncio
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.crosscad import (  # noqa: E402
    CREO_ANALYSIS_SCHEMA_VERSION,
    build_creo_analysis_doc,
    canonical_payload_sha256,
    compile_assembly_fixed,
    plan_creo_analysis_assembly_build,
    validate_creo_analysis_doc,
)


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
    if isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in ("queued", "running"):
        return _poll(sub["job_id"])
    return sub


def _exec_ir_file(ir_file: Path, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "compact")
    kwargs.setdefault("skip_preview", True)
    sub = asyncio.run(server.creo_execute_ir(ir_file=str(ir_file), **kwargs))
    if isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in ("queued", "running"):
        final = _poll(sub["job_id"])
        if isinstance(sub.get("ir_compilation"), dict):
            final["ir_compilation"] = sub["ir_compilation"]
        if isinstance(sub.get("warnings"), list):
            final["submit_warnings"] = sub["warnings"]
        return final
    return sub


def _mass_props(model_id: str) -> dict[str, Any]:
    res = asyncio.run(server.creo_get_mass_properties(model_id=model_id))
    return res.get("mass_properties", res) if isinstance(res, dict) else {}


def _inspect_full(model_id: str) -> dict[str, Any]:
    from creo_mechdog import generic_bridge, model_queries

    model = generic_bridge.model_info(model_id)
    full = model_queries.full_inspection_of_model(model)
    if isinstance(full, dict) and full:
        return {
            "model_id": model_id,
            "revision": model.get("revision"),
            "model_name": model.get("model_name"),
            "inspection": full,
        }
    res = asyncio.run(server.creo_inspect_model(model_id=model_id, detail="full"))
    return res if isinstance(res, dict) else {}


def _export_ir_source(model_id: str, revision: int) -> dict[str, Any]:
    job = _exec_plan(
        [{"op": "export_ir_source"}],
        model_id=model_id,
        expected_revision=revision,
        verify_mode="memory",
        response_detail="full",
    )
    assert job.get("status") == "succeeded", f"export_ir_source failed: {job}"
    ops = _ops(job["job_id"])
    assert ops and isinstance(ops[0].get("ir_source"), dict), f"missing ir_source: {ops}"
    return ops[0]["ir_source"]


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "creo_mechdog.crosscad", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _plate_graph(width: float = 0.08, height: float = 0.05, depth: float = 0.02) -> dict[str, Any]:
    return {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_base",
                "type": "sketch",
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {
                        "kind": "rectangle",
                        "cx": 0.0,
                        "cy": 0.0,
                        "width": width,
                        "height": height,
                    }
                ],
            },
            {
                "id": "pad_base",
                "type": "extrude",
                "sketch": "sk_base",
                "operation": "boss",
                "depth": depth,
            },
            {
                "id": "sk_hole",
                "type": "sketch",
                "frame": {"origin": [0, 0, depth], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [{"kind": "circle", "cx": 0.015, "cy": 0.0, "radius": 0.008}],
            },
            {
                "id": "cut_hole",
                "type": "extrude",
                "sketch": "sk_hole",
                "operation": "cut",
                "end": "through_all",
            },
        ],
    }


def _case1_cli_verify_and_embedded_baseline() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        gpath = tdir / "plate.graph.json"
        gpath.write_text(json.dumps(_plate_graph()), encoding="utf-8")
        src_job = _exec_ir_file(
            gpath,
            model_name="v0119_live_c1_src",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert src_job.get("status") == "succeeded", src_job
        assert (src_job.get("result") or {}).get("saved_file_reloaded_and_verified") is True

        raw_ir = _export_ir_source(src_job["model_id"], src_job["revision"])
        an_doc = build_creo_analysis_doc(
            raw_ir, doc_key="c1_plate", schema_version="crosscad-ir/1.1"
        )
        vrep = validate_creo_analysis_doc(an_doc, run_compile_preflight=True)
        assert vrep["ok"], vrep

        an_path = tdir / "c1_plate.creo.analysis.json"
        an_path.write_text(json.dumps(an_doc), encoding="utf-8")
        reb_job = _exec_ir_file(
            an_path,
            model_name="v0119_live_c1_reb",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert reb_job.get("status") == "succeeded", reb_job
        assert (reb_job.get("result") or {}).get("saved_file_reloaded_and_verified") is True

        bv = (
            (reb_job.get("ir_compilation") or {})
            .get("creo_analysis", {})
            .get("baseline_verification")
        )
        mp = _mass_props(reb_job["model_id"])
        insp = _inspect_full(reb_job["model_id"])
        mp_path = tdir / "mp.json"
        insp_path = tdir / "insp.json"
        out_path = tdir / "verify_report.json"
        mp_path.write_text(json.dumps({"mass_properties": mp}), encoding="utf-8")
        insp_path.write_text(json.dumps(insp), encoding="utf-8")

        rec_path = REPO_ROOT / "jobs" / reb_job["job_id"] / "job.json"
        proc = _cli(
            "verify",
            str(an_path),
            "--measurement",
            str(mp_path),
            "--inspection",
            str(insp_path),
            "--job-receipt",
            str(rec_path),
            "--expected-model-id",
            str(reb_job["model_id"]),
            "--expected-revision",
            str(reb_job["revision"]),
            "--out",
            str(out_path),
        )
        assert proc.returncode == 0, (
            f"CLI verify failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )
        rep = json.loads(out_path.read_text(encoding="utf-8"))
        assert rep["status"] == "geometry_verified", rep

        return {
            "ok": True,
            "src_model_id": src_job["model_id"],
            "src_job_id": src_job["job_id"],
            "reb_model_id": reb_job["model_id"],
            "reb_job_id": reb_job["job_id"],
            "inline_baseline_verification": bv,
            "cli_verify_rc": proc.returncode,
            "cli_verify_status": rep["status"],
            "cli_verify_verdict": rep.get("verdict"),
            "volume_mm3": float(mp["volume_mm3"]),
            "saved_file_reloaded_and_verified": True,
        }


def _case2_nested_plan_assembly_live() -> dict[str, Any]:
    leaf_graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_l",
                "type": "sketch",
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.04, "height": 0.03}
                ],
            },
            {
                "id": "pad_l",
                "type": "extrude",
                "sketch": "sk_l",
                "operation": "boss",
                "depth": 0.01,
            },
        ],
    }

    def _empty_diag() -> dict[str, Any]:
        return {
            "gaps": [],
            "errors": [],
            "warnings": [],
            "omitted_features": [],
            "partial_nodes": [],
            "approximation_used": False,
            "intent_accounting": [],
            "plan_unchanged_without_intent": None,
        }

    docs = {
        "leaf_blk": {
            "kind": "part",
            "parameters": [],
            "feature_map": [],
            "dependencies": [],
            "diagnostics": _empty_diag(),
            "ir": {"graph": leaf_graph},
            "baseline": {"volume_m3": 0.04 * 0.03 * 0.01},
            "checks": [],
        },
        "sub_pair": {
            "kind": "assembly",
            "parameters": [],
            "feature_map": [],
            "dependencies": [],
            "diagnostics": _empty_diag(),
            "ir": {
                "graph": {
                    "schema_version": "crosscad-ir/1.1",
                    "units": "meters",
                    "source_cad": "creo",
                    "nodes": [
                        {
                            "id": "c_left",
                            "type": "component",
                            "source": {"doc_key": "leaf_blk"},
                            "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1.0],
                        },
                        {
                            "id": "c_right",
                            "type": "component",
                            "source": {"doc_key": "leaf_blk"},
                            "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.06, 0.0, 0.0, 1.0],
                        },
                    ],
                }
            },
            "baseline": {"volume_m3": 2 * 0.04 * 0.03 * 0.01},
            "checks": [],
        },
        "root_asm": {
            "kind": "assembly",
            "parameters": [],
            "feature_map": [],
            "dependencies": [],
            "diagnostics": _empty_diag(),
            "ir": {
                "graph": {
                    "schema_version": "crosscad-ir/1.1",
                    "units": "meters",
                    "source_cad": "creo",
                    "nodes": [
                        {
                            "id": "c_sub",
                            "type": "component",
                            "source": {"doc_key": "sub_pair"},
                            "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.02, 1.0],
                        }
                    ],
                }
            },
            "baseline": {"volume_m3": 2 * 0.04 * 0.03 * 0.01},
            "checks": [],
        },
    }
    payload = {
        "root": "root_asm",
        "requirements": {
            "units": "meters",
            "graph_schema": "crosscad-ir/1.1",
            "require_intent": False,
            "allow_approximation": False,
        },
        "documents": docs,
    }
    an_doc = {
        "schema_version": CREO_ANALYSIS_SCHEMA_VERSION,
        "detail": "standard",
        "source": {"cad": "creo", "exporter_version": "1.2.0"},
        "status": {
            "export": "exported",
            "delivery": "ready_for_target_check",
            "source_completeness": "complete",
            "design_intent": "unverified",
            "native_rebuild": "not_run",
        },
        "integrity": {
            "algorithm": "sha256",
            "canonicalization": "utf8-sorted-keys-compact",
            "payload_sha256": canonical_payload_sha256(payload),
        },
        "payload": payload,
    }
    with tempfile.TemporaryDirectory() as td:
        an_path = Path(td) / "nested.creo.analysis.json"
        plan_path = Path(td) / "plan.json"
        an_path.write_text(json.dumps(an_doc), encoding="utf-8")

        proc = _cli("plan-assembly", str(an_path), "--out", str(plan_path))
        assert proc.returncode == 0, f"plan-assembly failed: {proc.stdout}\n{proc.stderr}"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        assert plan["build_order"] == ["leaf_blk", "sub_pair", "root_asm"], plan["build_order"]

        # Execute each step bottom-up using real Creo model_ids
        registry: dict[str, dict[str, Any]] = {}
        step_results: dict[str, Any] = {}
        for step in plan["steps"]:
            dk = step["doc_key"]
            if step["kind"] == "part":
                res = _exec_plan(
                    step["stages"][0],
                    model_name=f"v0119_live_{dk}",
                    verify_mode="final_reload",
                    replace_if_exists=True,
                )
            else:
                new_asm = asyncio.run(
                    server.creo_new_assembly(model_name=f"v0119_live_{dk}", replace_if_exists=True)
                )
                compiled_asm = compile_assembly_fixed(docs[dk]["ir"]["graph"], registry)
                res = _exec_plan(
                    compiled_asm.operations,
                    model_id=new_asm["model_id"],
                    expected_revision=new_asm["revision"],
                    model_type="assembly",
                    verify_mode="final_reload",
                )
            assert res.get("status") == "succeeded", f"Step {dk} failed: {res}"
            assert (res.get("result") or {}).get("saved_file_reloaded_and_verified") is True
            registry[dk] = {"model_id": res["model_id"], "revision": res["revision"]}
            step_results[dk] = {"model_id": res["model_id"], "job_id": res["job_id"]}

    leaf_v = float(_mass_props(registry["leaf_blk"]["model_id"])["volume_mm3"])
    root_v = float(_mass_props(registry["root_asm"]["model_id"])["volume_mm3"])
    assert abs(root_v - 2.0 * leaf_v) < 1e-6, f"Nested asm V mismatch: {root_v} vs {2 * leaf_v}"

    # Verify plan_creo_analysis_assembly_build with strict real registry succeeds
    strict_plan = plan_creo_analysis_assembly_build(
        an_doc, part_registry=registry, allow_placeholder_ids=False
    )
    assert strict_plan["ok"] and strict_plan["ready_for_direct_native_submit"]

    return {
        "ok": True,
        "cli_plan_rc": proc.returncode,
        "build_order": plan["build_order"],
        "steps": step_results,
        "leaf_volume_mm3": leaf_v,
        "root_volume_mm3": root_v,
        "expected_volume_mm3": 2.0 * leaf_v,
        "strict_registry_ready": strict_plan["ready_for_direct_native_submit"],
        "saved_file_reloaded_and_verified": True,
    }


def _case3_sheetmetal_trailing_cut() -> dict[str, Any]:
    sm_graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_base",
                "type": "sketch",
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {"kind": "rectangle", "cx": 0.04, "cy": 0.025, "width": 0.08, "height": 0.05}
                ],
            },
            {
                "id": "sm_wall",
                "type": "sheet_metal",
                "sketch": "sk_base",
                "thickness": 0.002,
                "bend_radius": 0.002,
                "k_factor": 0.4,
            },
            {
                "id": "sm_flange",
                "type": "edge_flange",
                "edge": {"near": [0.04, 0.05, 0.002]},
                "length": 0.02,
                "angle": math.pi / 2,
                "bend_radius": 0.002,
            },
            {
                "id": "sk_cut",
                "type": "sketch",
                "frame": {"origin": [0, 0, 0.002], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [{"kind": "circle", "cx": 0.04, "cy": 0.02, "radius": 0.005}],
            },
            {
                "id": "cut_hole",
                "type": "extrude",
                "sketch": "sk_cut",
                "operation": "cut",
                "end": "through_all",
                "reversed": True,
            },
        ],
    }
    # Build baseline without cut first to confirm cut removed pi*5^2*2 = 157.07963 mm^3
    base_sm = json.loads(json.dumps(sm_graph))
    base_sm["nodes"] = base_sm["nodes"][:3]
    with tempfile.TemporaryDirectory() as td:
        p_base = Path(td) / "sm_base.json"
        p_cut = Path(td) / "sm_cut.json"
        p_base.write_text(json.dumps(base_sm), encoding="utf-8")
        p_cut.write_text(json.dumps(sm_graph), encoding="utf-8")

        j_base = _exec_ir_file(
            p_base,
            model_name="v0119_live_sm_base",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert j_base.get("status") == "succeeded", j_base
        j_cut = _exec_ir_file(
            p_cut,
            model_name="v0119_live_sm_cut",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert j_cut.get("status") == "succeeded", j_cut
        assert (j_cut.get("result") or {}).get("saved_file_reloaded_and_verified") is True

    v_base = float(_mass_props(j_base["model_id"])["volume_mm3"])
    v_cut = float(_mass_props(j_cut["model_id"])["volume_mm3"])
    dv = v_base - v_cut
    expected_dv = math.pi * 25.0 * 2.0
    assert abs(dv - expected_dv) < 0.05, f"Sheetmetal cut delta mismatch: {dv} vs {expected_dv}"

    return {
        "ok": True,
        "base_job_id": j_base["job_id"],
        "cut_job_id": j_cut["job_id"],
        "v_base_mm3": v_base,
        "v_cut_mm3": v_cut,
        "delta_v_mm3": dv,
        "expected_dv_mm3": expected_dv,
        "saved_file_reloaded_and_verified": True,
    }


def _case4_circle_edge_anchor_chamfer() -> dict[str, Any]:
    graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.06, "height": 0.04}
                ],
            },
            {
                "id": "pad1",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "depth": 0.01,
            },
            {
                "id": "sk_h",
                "type": "sketch",
                "frame": {"origin": [0, 0, 0.01], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.005}],
            },
            {
                "id": "cut_h",
                "type": "extrude",
                "sketch": "sk_h",
                "operation": "cut",
                "end": "through_all",
            },
            {
                "id": "ch1",
                "type": "chamfer",
                "chamfer_type": "distance_angle",
                "distance": 0.001,
                "angle": math.pi / 4,
                "edges": [
                    {
                        "kind": "circle",
                        "center": [0.0, 0.0, 0.01],
                        "radius": 0.005,
                        "axis": [0, 0, 1],
                        "full_circle": True,
                    }
                ],
            },
        ],
    }
    with tempfile.TemporaryDirectory() as td:
        gp = Path(td) / "circle_chamfer.json"
        gp.write_text(json.dumps(graph), encoding="utf-8")
        job = _exec_ir_file(
            gp,
            model_name="v0119_live_circ_ch",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert job.get("status") == "succeeded", job
        assert (job.get("result") or {}).get("saved_file_reloaded_and_verified") is True

    v_actual = float(_mass_props(job["model_id"])["volume_mm3"])
    v_before = 60.0 * 40.0 * 10.0 - math.pi * 25.0 * 10.0
    expected_dv = math.pi * 1.0 / 3.0 * (36.0 + 30.0 + 25.0 - 75.0)
    dv = v_before - v_actual
    assert abs(dv - expected_dv) < 0.05, f"Chamfer delta mismatch: {dv} vs {expected_dv}"

    return {
        "ok": True,
        "job_id": job["job_id"],
        "model_id": job["model_id"],
        "v_actual_mm3": v_actual,
        "delta_v_mm3": dv,
        "expected_dv_mm3": expected_dv,
        "saved_file_reloaded_and_verified": True,
    }


def _case5_revolve_auto_close_axis() -> dict[str, Any]:
    graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_rev",
                "type": "sketch",
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {"kind": "line", "x1": 0.005, "y1": 0.0, "x2": 0.005, "y2": 0.01},
                    {"kind": "line", "x1": 0.005, "y1": 0.01, "x2": 0.025, "y2": 0.01},
                    {"kind": "line", "x1": 0.025, "y1": 0.01, "x2": 0.025, "y2": 0.0},
                    {
                        "kind": "line",
                        "x1": 0.0,
                        "y1": 0.0,
                        "x2": 0.03,
                        "y2": 0.0,
                        "construction": True,
                    },
                ],
            },
            {
                "id": "rev1",
                "type": "revolve",
                "sketch": "sk_rev",
                "operation": "boss",
                "angle": 2 * math.pi,
                "axis": {"x1": 0.0, "y1": 0.0, "x2": 0.03, "y2": 0.0},
            },
        ],
    }
    with tempfile.TemporaryDirectory() as td:
        gp = Path(td) / "revolve_open_axis.json"
        gp.write_text(json.dumps(graph), encoding="utf-8")
        job = _exec_ir_file(
            gp,
            model_name="v0119_live_rev_close",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert job.get("status") == "succeeded", job
        assert (job.get("result") or {}).get("saved_file_reloaded_and_verified") is True

    pf_warns = (job.get("ir_compilation") or {}).get("preflight_warnings") or []
    assert any(w.get("code") == "REVOLVE_AXIS_CLOSURE_ADDED" for w in pf_warns), pf_warns
    v_actual = float(_mass_props(job["model_id"])["volume_mm3"])
    v_expected = math.pi * (10.0**2) * 20.0  # revolved around x-axis: R=10 mm, length=20 mm
    assert abs(v_actual - v_expected) / v_expected < 1e-4, f"{v_actual} vs {v_expected}"

    return {
        "ok": True,
        "job_id": job["job_id"],
        "model_id": job["model_id"],
        "warning_codes": [w.get("code") for w in pf_warns],
        "v_actual_mm3": v_actual,
        "v_expected_mm3": v_expected,
        "saved_file_reloaded_and_verified": True,
    }


def _case6_sw_analysis_deviation_warning() -> dict[str, Any]:
    sw_doc = {
        "recipe": {
            "mass_properties": {
                "volume_m3": 0.08 * 0.05 * 0.02,  # intentionally larger (missing hole!)
                "surface_area_m2": 0.02,
                "cg": [0.0, 0.0, 0.01],
            },
            "geometry": {
                "bodies": 1,
                "faces": 7,
                "edges": 14,
                "bbox": {
                    "min_x": -0.04,
                    "min_y": -0.025,
                    "min_z": 0.0,
                    "max_x": 0.04,
                    "max_y": 0.025,
                    "max_z": 0.02,
                    "basis": "extreme_point",
                },
            },
        },
        "ir": {"graph": _plate_graph()},
    }
    with tempfile.TemporaryDirectory() as td:
        sw_path = Path(td) / "partial_plate.analysis.json"
        sw_path.write_text(json.dumps(sw_doc), encoding="utf-8")
        # Call directly with wait_seconds=25 to check inline/submit warning propagation
        res = asyncio.run(
            server.creo_execute_ir(
                ir_file=str(sw_path),
                model_name="v0119_live_sw_dev",
                verify_mode="final_reload",
                replace_if_exists=True,
                skip_preview=True,
                wait_seconds=25,
            )
        )
        if res.get("status") in ("queued", "running"):
            job = _poll(res["job_id"])
            # Also verify helper directly on terminal job result
            from creo_mechdog.crosscad import verify_sw_analysis_job_result

            mp = _mass_props(job["model_id"])
            insp = _inspect_full(job["model_id"])
            sw_bv = verify_sw_analysis_job_result(
                sw_doc,
                {
                    "status": "succeeded",
                    "result": {
                        "saved_file_reloaded_and_verified": True,
                        "mass_properties": mp,
                        "inspection": insp,
                    },
                },
            )
            mode = "polled_helper"
        else:
            job = res
            sw_bv = (res.get("ir_compilation") or {}).get("sw_analysis_baseline_verification")
            warn_codes = [w.get("code") for w in (res.get("warnings") or []) if isinstance(w, dict)]
            assert "BASELINE_DEVIATION_EXCEEDED" in warn_codes, warn_codes
            mode = "inline"

    assert job.get("status") == "succeeded", job
    assert sw_bv is not None and sw_bv.get("status") == "failed", sw_bv
    assert "volume" in (sw_bv.get("failed_metrics") or []), sw_bv
    return {
        "ok": True,
        "mode": mode,
        "job_id": job["job_id"],
        "model_id": job["model_id"],
        "warning_codes": warn_codes if mode == "inline" else [],
        "sw_baseline_verification": sw_bv,
        "saved_file_reloaded_and_verified": True,
    }


def main() -> int:
    sess = asyncio.run(server.creo_session_status(detail="compact"))
    print("SESSION:", json.dumps(sess, ensure_ascii=False)[:400], flush=True)
    report: dict[str, Any] = {}
    for name, fn in (
        ("case1_cli_verify_and_embedded_baseline", _case1_cli_verify_and_embedded_baseline),
        ("case2_nested_plan_assembly_live", _case2_nested_plan_assembly_live),
        ("case3_sheetmetal_trailing_cut", _case3_sheetmetal_trailing_cut),
        ("case4_circle_edge_anchor_chamfer", _case4_circle_edge_anchor_chamfer),
        ("case5_revolve_auto_close_axis", _case5_revolve_auto_close_axis),
        ("case6_sw_analysis_deviation_warning", _case6_sw_analysis_deviation_warning),
    ):
        print(f"=== Running {name} ===", flush=True)
        try:
            report[name] = fn()
            print(f"[{name}] PASS", flush=True)
        except Exception as exc:
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            print(f"[{name}] FAIL: {exc}", flush=True)

    out = REPO_ROOT / "build" / "v0119_live_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0 if all(isinstance(v, dict) and v.get("ok") is True for v in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
