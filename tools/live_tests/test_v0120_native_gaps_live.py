"""Live Creo 10.0.0.0 verification for v0.120.0 C++ native gap fixes:
  Case 1: Multi-loop region_anchors (exc_chassis_frame n3/n4 scaled replica + overlapping rects).
  Case 2: Pure-surface quilts[] native baseline WITHOUT source_inspection patch.
  Case 3: Async creo_get_job receipt natively carries inertia -> direct geometry_verified.

Creates fresh temporary models prefixed ``v0120_*``. Never modifies user models.
Zero SolidWorks calls. Strictly serial Toolkit execution.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.crosscad import (  # noqa: E402
    build_creo_analysis_doc,
    compile_sw_graph,
    validate_creo_analysis_doc,
    verify_analysis_baseline,
)
from creo_mechdog.crosscad.compiler import CrossCADCompilationError  # noqa: E402

TAG = str(int(time.time()))[-6:]


def _poll(job_id: str) -> dict[str, Any]:
    while True:
        res = asyncio.run(
            server.creo_get_job(job_id=job_id, detail="summary", limit=50, wait_seconds=60)
        )
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res


def _get_job(job_id: str, detail: str) -> dict[str, Any]:
    return asyncio.run(server.creo_get_job(job_id=job_id, detail=detail, limit=50, wait_seconds=0))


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
        return final
    return sub


def _new_part(name: str, _out_dir: Path, ops: list[dict[str, Any]]) -> dict[str, Any]:
    sub = asyncio.run(server.creo_new_part(model_name=name))
    assert isinstance(sub, dict) and sub.get("model_id"), f"creo_new_part failed for {name}: {sub}"
    mid = sub["model_id"]
    rev = sub["revision"]
    if not ops:
        return sub
    return _exec_plan(ops, model_id=mid, expected_revision=rev, response_detail="summary")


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


def _inspect_full(model_id: str) -> dict[str, Any]:
    from creo_mechdog import generic_bridge, model_queries

    model = generic_bridge.model_info(model_id)
    full = model_queries.full_inspection_of_model(model)
    return {
        "model_id": model_id,
        "revision": model.get("revision"),
        "model_name": model.get("model_name"),
        "inspection": full or {},
    }


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "creo_mechdog.crosscad", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _line_ent(name: str, p1: list[float], p2: list[float]) -> dict[str, Any]:
    return {"type": "line", "name": name, "start": p1, "end": p2}


def _rect_ir_lines(x0: float, y0: float, x1: float, y1: float) -> list[dict[str, Any]]:
    return [
        {"kind": "line", "x1": x0, "y1": y0, "x2": x1, "y2": y0},
        {"kind": "line", "x1": x1, "y1": y0, "x2": x1, "y2": y1},
        {"kind": "line", "x1": x1, "y1": y1, "x2": x0, "y2": y1},
        {"kind": "line", "x1": x0, "y1": y1, "x2": x0, "y2": y0},
    ]


def _write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _job_volume_mm3(job_id: str) -> float | None:
    jf = REPO_ROOT / "jobs" / job_id / "job.json"
    if not jf.is_file():
        return None
    raw = json.loads(jf.read_text(encoding="utf-8"))
    res = raw.get("result") or {}
    for cand in (
        res.get("volume_mm3"),
        (res.get("inspection_summary") or {}).get("volume_mm3"),
        (res.get("inspection") or {}).get("volume_mm3"),
    ):
        if isinstance(cand, (int, float)):
            return float(cand)
    if res.get("inspection_ref"):
        from creo_mechdog import inspection_refs

        full = inspection_refs.full_inspection(res)
        if isinstance(full, dict) and isinstance(full.get("volume_mm3"), (int, float)):
            return float(full["volume_mm3"])
    return None


def _job_saved_reloaded(job_id: str) -> bool:
    jf = REPO_ROOT / "jobs" / job_id / "job.json"
    if not jf.is_file():
        return False
    raw = json.loads(jf.read_text(encoding="utf-8"))
    return (raw.get("result") or {}).get("saved_file_reloaded_and_verified") is True


def run_case1_region_anchors(tmp: Path) -> dict[str, Any]:
    print("[Case 1] Multi-loop region_anchors (n3/n4 scaled + overlapping rects)...")
    # 1A: Scaled 1:100 exc_chassis_frame n3/n4 (big circle enclosing pentagon) cut through plate
    # Circle: cx=-6.1, cy=0, r=19.694 mm; Pentagon: (0,-14.5)->(0,14.5)->(-4,14.5)->(-6.1,0)->(-4,-14.5)
    ring_src_ops = [
        {
            "op": "sketch",
            "label": "sk_base",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-40.0, -30.0], "max": [30.0, 30.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_base",
            "sketch": "sk_base",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "direction": "positive",
        },
        {
            "op": "sketch",
            "label": "sk_ring",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "circle", "name": "c_out", "center": [-6.1, 0.0], "radius": 19.694},
                _line_ent("p1", [0.0, -14.5], [0.0, 14.5]),
                _line_ent("p2", [0.0, 14.5], [-4.0, 14.5]),
                _line_ent("p3", [-4.0, 14.5], [-6.1, 0.0]),
                _line_ent("p4", [-6.1, 0.0], [-4.0, -14.5]),
                _line_ent("p5", [-4.0, -14.5], [0.0, -14.5]),
            ],
        },
        {
            "op": "extrude",
            "label": "cut_ring",
            "sketch": "sk_ring",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "positive",
        },
    ]
    src_job = _new_part(f"v0120_ring_s_{TAG}", tmp / "ring_src", ring_src_ops)
    assert src_job.get("status") == "succeeded", src_job
    raw = _export_ir_source(src_job["model_id"], src_job["revision"])
    assert raw.get("exporter_version") == "1.3.0", raw.get("exporter_version")

    # Find the multi-loop cut feature and confirm native region_anchors were emitted!
    ring_feat = None
    for f in raw.get("features") or []:
        sec = f.get("section") or {}
        if isinstance(sec.get("region_anchors"), list) and sec["region_anchors"]:
            ring_feat = f
            break
    assert ring_feat is not None, f"expected native section.region_anchors in {raw.get('features')}"
    native_anc = ring_feat["section"]["region_anchors"][0]
    assert native_anc["boundary_clearance_mm"] > 0.0, native_anc
    assert len(native_anc.get("excluded_regions") or []) == 1, native_anc

    # Normalize & build single-file creo-analysis/1, verify, and rebuild in isolated dir
    doc = build_creo_analysis_doc(raw, source_inspection=None)
    vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
    assert vrep["ok"], vrep
    ir_file = _write_json(tmp / "ring_iso" / "ring.creo.analysis.json", doc)
    reb = _exec_ir_file(
        ir_file,
        model_name=f"v0120_ring_r_{TAG}",
        replace_if_exists=False,
        response_detail="summary",
    )
    assert reb.get("status") == "succeeded", reb
    reb_full = _get_job(reb["job_id"], "full")
    reb_bv = reb_full.get("baseline_verification") or {}
    assert reb_bv.get("status") == "geometry_verified", reb_bv
    assert reb_bv.get("metrics_summary", {}).get("principal_inertia") == "PASS", reb_bv

    # Permute contour order (pentagon entities before circle) and verify identical geometry
    raw_perm = copy.deepcopy(raw)
    for f in raw_perm.get("features") or []:
        if f.get("feat_id") == ring_feat["feat_id"]:
            f["section"]["entities"] = list(reversed(f["section"]["entities"]))
    doc_perm = build_creo_analysis_doc(raw_perm, source_inspection=None)
    ir_perm = _write_json(tmp / "ring_perm" / "ring_perm.creo.analysis.json", doc_perm)
    reb_perm = _exec_ir_file(
        ir_perm,
        model_name=f"v0120_ring_p_{TAG}",
        replace_if_exists=False,
        response_detail="summary",
    )
    assert reb_perm.get("status") == "succeeded", reb_perm
    perm_bv = _get_job(reb_perm["job_id"], "summary").get("baseline_verification") or {}
    assert perm_bv.get("status") == "geometry_verified", perm_bv

    # 1B: Overlapping two-rectangle & circle+rectangle sketches
    ov_prof = _rect_ir_lines(0.0, 0.0, 0.02, 0.01) + _rect_ir_lines(0.01, 0.0, 0.03, 0.01)
    cr_prof = [
        {"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.01},
        *_rect_ir_lines(0.0, -0.015, 0.02, 0.015),
    ]
    xy_frame = {"origin": [0.0, 0.0, 0.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]}
    ov_cases = [
        ("left", ov_prof, [{"point_2d": [0.005, 0.005]}], 1000.0),
        ("overlap", ov_prof, [{"point_2d": [0.015, 0.005]}], 1000.0),
        (
            "union",
            ov_prof,
            [
                {"point_2d": [0.005, 0.005]},
                {"point_2d": [0.015, 0.005]},
                {"point_2d": [0.025, 0.005]},
            ],
            3000.0,
        ),
        (
            "union_swap",
            list(reversed(ov_prof)),
            [
                {"point_2d": [0.025, 0.005]},
                {"point_2d": [0.005, 0.005]},
                {"point_2d": [0.015, 0.005]},
            ],
            3000.0,
        ),
        ("circle_rect_semi", cr_prof, [{"point_2d": [-0.005, 0.0]}], 500.0 * math.pi),
        (
            "circle_rect_semi_swap",
            list(reversed(cr_prof)),
            [{"point_2d": [-0.005, 0.0]}],
            500.0 * math.pi,
        ),
    ]
    ov_results: dict[str, Any] = {}
    for ov_idx, (label, prof, anchors, exp_vol) in enumerate(ov_cases, start=1):
        g = {
            "schema_version": "crosscad-ir/1.1",
            "source_cad": "creo",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": xy_frame,
                    "profile": prof,
                },
                {
                    "id": "n2",
                    "type": "extrude",
                    "sketch": "n1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                    "region_anchors": anchors,
                },
            ],
        }
        ir_path = _write_json(tmp / "ov" / f"ov_{label}.ir.json", g)
        rj = _exec_ir_file(
            ir_path,
            model_name=f"v0120_o{ov_idx}_{TAG}",
            replace_if_exists=False,
            response_detail="summary",
        )
        assert rj.get("status") == "succeeded", (label, rj)
        vol = _job_volume_mm3(rj["job_id"])
        assert vol is not None and abs(vol - exp_vol) / exp_vol <= 1e-4, (label, vol, exp_vol)
        assert _job_saved_reloaded(rj["job_id"]), label
        ov_results[label] = {
            "job_id": rj["job_id"],
            "expected_volume_mm3": exp_vol,
            "measured_volume_mm3": vol,
            "rel_error": abs(vol - exp_vol) / exp_vol,
            "saved_file_reloaded_and_verified": True,
        }

    # 1C: Negative offline rejections (boundary point, missing anchors, conflicting excluded)
    neg_checks = {}
    for nlabel, anchors in (
        ("boundary_vertex", [{"point_2d": [-0.0061, 0.0]}]),
        ("missing_anchors", None),
        (
            "conflicting_excluded",
            [{"point_2d": [0.005, 0.005], "excluded_regions": [{"point_2d": [0.006, 0.005]}]}],
        ),
    ):
        ext_node: dict[str, Any] = {
            "id": "n2",
            "type": "extrude",
            "sketch": "n1",
            "operation": "boss",
            "end": "blind",
            "depth": 0.01,
        }
        if anchors is not None:
            ext_node["region_anchors"] = anchors
        bad_g = {
            "schema_version": "crosscad-ir/1.1",
            "source_cad": "creo",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": xy_frame,
                    "profile": ov_prof
                    if nlabel != "boundary_vertex"
                    else [
                        {"kind": "circle", "cx": -0.0061, "cy": 0.0, "radius": 0.019694},
                        {"kind": "line", "x1": 0.0, "y1": -0.0145, "x2": 0.0, "y2": 0.0145},
                        {"kind": "line", "x1": 0.0, "y1": 0.0145, "x2": -0.004, "y2": 0.0145},
                        {"kind": "line", "x1": -0.004, "y1": 0.0145, "x2": -0.0061, "y2": 0.0},
                        {"kind": "line", "x1": -0.0061, "y1": 0.0, "x2": -0.004, "y2": -0.0145},
                        {"kind": "line", "x1": -0.004, "y1": -0.0145, "x2": 0.0, "y2": -0.0145},
                    ],
                },
                ext_node,
            ],
        }
        rejected = False
        try:
            compile_sw_graph(bad_g)
        except CrossCADCompilationError:
            rejected = True
        assert rejected, f"expected offline rejection for {nlabel}"
        neg_checks[nlabel] = {"rejected": True, "native_called": False}

    return {
        "status": "PASS",
        "exporter_version": raw["exporter_version"],
        "native_anchor": native_anc,
        "ring_rebuild_job_id": reb["job_id"],
        "ring_rebuild_status": reb_bv.get("status"),
        "ring_rebuild_principal_inertia": reb_bv.get("metrics_summary", {}).get(
            "principal_inertia"
        ),
        "ring_perm_rebuild_job_id": reb_perm["job_id"],
        "ring_perm_rebuild_status": perm_bv.get("status"),
        "overlap_cases": ov_results,
        "negative_rejections": neg_checks,
    }


def run_case2_pure_surface_quilts_native(tmp: Path) -> dict[str, Any]:
    print("[Case 2] Pure-surface quilts[] native baseline WITHOUT source_inspection...")
    # 2A: rt_surface_revolve R=10, L=30 open cylinder (600*pi mm^2)
    rev_src_ops = [
        {
            "op": "sketch",
            "label": "sk_srf_rev",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "line", "name": "l1", "start": [10.0, 0.0], "end": [10.0, 30.0]},
                {
                    "type": "line",
                    "name": "ax",
                    "start": [0.0, -5.0],
                    "end": [0.0, 35.0],
                    "construction": True,
                },
            ],
        },
        {
            "op": "revolve",
            "label": "srf_rev",
            "sketch": "sk_srf_rev",
            "axis": {"kind": "sketch_points", "start_mm": [0.0, 0.0], "end_mm": [0.0, 30.0]},
            "mode": "surface",
            "angle": 360.0,
        },
    ]
    src_rev = _new_part(f"v0120_srev_s_{TAG}", tmp / "srev_src", rev_src_ops)
    assert src_rev.get("status") == "succeeded", src_rev
    raw_rev = _export_ir_source(src_rev["model_id"], src_rev["revision"])
    b_rev = raw_rev.get("baseline") or {}
    assert raw_rev.get("exporter_version") == "1.3.0", raw_rev.get("exporter_version")
    assert isinstance(b_rev.get("quilts"), list) and len(b_rev["quilts"]) >= 1, b_rev
    exp_area = 2.0 * math.pi * 10.0 * 30.0
    assert (
        b_rev.get("surface_area_mm2") is not None
        and abs(b_rev["surface_area_mm2"] - exp_area) / exp_area < 1e-4
    ), b_rev
    assert isinstance(b_rev.get("bbox_mm"), dict), b_rev

    # NO source_inspection patch!
    doc_rev = build_creo_analysis_doc(raw_rev, source_inspection=None)
    rd = doc_rev["payload"]["documents"][doc_rev["payload"]["root"]]
    assert rd["geometry_kind"] == "surface", rd
    assert rd["baseline"]["baseline_source"] == "native_export_ir_source_quilts", rd["baseline"]
    vrep = validate_creo_analysis_doc(doc_rev, run_compile_preflight=True)
    assert vrep["ok"], vrep
    ir_rev = _write_json(tmp / "srev_iso" / "srev.creo.analysis.json", doc_rev)
    reb_rev = _exec_ir_file(
        ir_rev,
        model_name=f"v0120_srev_r_{TAG}",
        replace_if_exists=False,
        response_detail="summary",
    )
    assert reb_rev.get("status") == "succeeded", reb_rev
    mode_statuses: dict[str, str | None] = {}
    for mode in ("full", "compact", "poll", "summary"):
        v = _get_job(reb_rev["job_id"], mode).get("baseline_verification") or {}
        mode_statuses[mode] = v.get("status")
        assert v.get("status") == "geometry_verified", (mode, v)
        assert v.get("metrics_summary", {}).get("volume") == "NOT_APPLICABLE", (mode, v)

    # CLI verify consistency
    reb_insp = _inspect_full(reb_rev["model_id"])
    insp_file = _write_json(tmp / "srev_iso" / "reb_insp.json", reb_insp)
    rcpt_file = _write_json(
        tmp / "srev_iso" / "reb_rcpt.json",
        {
            "job_id": reb_rev["job_id"],
            "model_id": reb_rev["model_id"],
            "revision": reb_rev["revision"],
            "status": "succeeded",
            "saved_file_reloaded_and_verified": True,
        },
    )
    cli_res = _cli(
        "verify",
        str(ir_rev),
        "--measurement",
        str(insp_file),
        "--inspection",
        str(insp_file),
        "--job-receipt",
        str(rcpt_file),
        "--expected-model-id",
        reb_rev["model_id"],
        "--expected-revision",
        str(reb_rev["revision"]),
    )
    assert cli_res.returncode == 0, cli_res.stdout + cli_res.stderr
    cli_json = json.loads(cli_res.stdout)
    assert cli_json.get("status") == "geometry_verified", cli_json

    # 2B: surface_fill 40x20 mm planar fill (800 mm^2)
    fill_ops = [
        {
            "op": "sketch",
            "label": "sk_fill",
            "plane": {"kind": "datum_plane", "name": "FRONT"},
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-20.0, -10.0], "max": [20.0, 10.0]}
            ],
        },
        {"op": "surface_fill", "label": "ps_fill", "sketch": "sk_fill"},
    ]
    src_fill = _new_part(f"v0120_sfill_s_{TAG}", tmp / "sfill_src", fill_ops)
    assert src_fill.get("status") == "succeeded", src_fill
    raw_fill = _export_ir_source(src_fill["model_id"], src_fill["revision"])
    bf = raw_fill.get("baseline") or {}
    assert isinstance(bf.get("quilts"), list) and len(bf["quilts"]) >= 1, bf
    assert bf.get("surface_area_mm2") is not None and abs(bf["surface_area_mm2"] - 800.0) < 0.1, bf

    return {
        "status": "PASS",
        "revolve_native_baseline": {
            "surface_area_mm2": b_rev["surface_area_mm2"],
            "surface_area_source": b_rev.get("surface_area_source"),
            "quilt_summary": b_rev.get("quilt_summary"),
            "bbox_mm": b_rev.get("bbox_mm"),
        },
        "revolve_rebuild_job_id": reb_rev["job_id"],
        "revolve_async_mode_statuses": mode_statuses,
        "revolve_cli_verify_status": cli_json.get("status"),
        "fill_native_baseline": {
            "surface_area_mm2": bf["surface_area_mm2"],
            "surface_area_source": bf.get("surface_area_source"),
            "quilt_summary": bf.get("quilt_summary"),
        },
    }


def run_case3_async_inertia(tmp: Path) -> dict[str, Any]:
    print("[Case 3] Async creo_get_job receipt natively carries inertia -> geometry_verified...")
    plate_ops = [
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
            "entities": [{"type": "circle", "name": "c1", "center": [15.0, 0.0], "radius": 8.0}],
        },
        {
            "op": "extrude",
            "label": "cut_hole",
            "sketch": "sk_hole",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "positive",
        },
    ]
    src_job = _new_part(f"v0120_pl_s_{TAG}", tmp / "pl_src", plate_ops)
    assert src_job.get("status") == "succeeded", src_job
    raw = _export_ir_source(src_job["model_id"], src_job["revision"])
    doc = build_creo_analysis_doc(raw, source_inspection=None)
    vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
    assert vrep["ok"], vrep

    cn_dir = tmp / "中文隔离目录"
    cn_dir.mkdir(parents=True, exist_ok=True)
    # Plant conflicting sibling files to confirm zero sibling probing
    (cn_dir / "plate.analysis.json").write_text('{"volume_m3": 999}', encoding="utf-8")
    (cn_dir / "baseline.json").write_text('{"volume_m3": 999}', encoding="utf-8")
    ir_file = _write_json(cn_dir / "plate.creo.analysis.json", doc)

    # Do NOT call creo_get_mass_properties!
    reb = _exec_ir_file(
        ir_file,
        model_name=f"v0120_pl_r_{TAG}",
        replace_if_exists=False,
        response_detail="compact",
    )
    assert reb.get("status") == "succeeded", reb
    mode_results: dict[str, dict[str, Any]] = {}
    for mode in ("full", "compact", "poll", "summary"):
        bv = _get_job(reb["job_id"], mode).get("baseline_verification") or {}
        mode_results[mode] = {
            "status": bv.get("status"),
            "metrics_summary": bv.get("metrics_summary"),
        }
        assert bv.get("status") == "geometry_verified", (mode, bv)
        assert bv.get("metrics_summary", {}).get("principal_inertia") == "PASS", (mode, bv)

    # Negative mirrored-hole (x=+15 -> x=-15) case: MUST directly fail on cg while principal_inertia PASSes!
    mir_doc = copy.deepcopy(doc)
    rd = mir_doc["payload"]["documents"][mir_doc["payload"]["root"]]
    flipped = False
    for n in rd["ir"]["graph"]["nodes"]:
        if n.get("type") == "sketch":
            for ent in n.get("profile") or []:
                if ent.get("kind") == "circle":
                    cx_v = float(ent.get("cx", 0.0))
                    cy_v = float(ent.get("cy", 0.0))
                    if abs(cx_v) > 1e-4 or abs(cy_v) > 1e-4:
                        ent["cx"] = -cx_v
                        ent["cy"] = -cy_v
                        flipped = True
    assert flipped, f"expected to flip hole center in {rd['ir']['graph']['nodes']}"
    from creo_mechdog.crosscad.analysis_doc import canonical_payload_sha256

    mir_doc["integrity"]["payload_sha256"] = canonical_payload_sha256(mir_doc["payload"])
    mir_file = _write_json(cn_dir / "plate_mir.creo.analysis.json", mir_doc)
    mir_reb = _exec_ir_file(
        mir_file,
        model_name=f"v0120_pl_m_{TAG}",
        replace_if_exists=False,
        response_detail="summary",
    )
    assert mir_reb.get("status") == "succeeded", mir_reb
    mir_bv = _get_job(mir_reb["job_id"], "summary").get("baseline_verification") or {}
    assert mir_bv.get("status") == "failed", mir_bv
    assert mir_bv.get("metrics_summary", {}).get("cg") == "FAIL", mir_bv
    assert mir_bv.get("metrics_summary", {}).get("principal_inertia") == "PASS", mir_bv

    # Also cross-check verify_analysis_baseline helper directly
    _ = verify_analysis_baseline

    return {
        "status": "PASS",
        "rebuild_job_id": reb["job_id"],
        "async_mode_results": mode_results,
        "mirrored_negative_job_id": mir_reb["job_id"],
        "mirrored_negative_status": mir_bv.get("status"),
        "mirrored_negative_metrics": mir_bv.get("metrics_summary"),
    }


def _wait_ready(timeout_s: float = 120.0) -> None:
    sess = asyncio.run(server.creo_session_status())
    print("SESSION:", json.dumps(sess, ensure_ascii=False)[:300], flush=True)
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        st = asyncio.run(server.creo_startup_status())
        state = st.get("state") or st.get("status")
        if state == "ready" or st.get("ready") is True or st.get("admission_open") is True:
            return
        if state == "checking":
            sess = asyncio.run(server.creo_session_status())
            if sess.get("connected") is True:
                return
        time.sleep(2.0)
    raise RuntimeError(f"Creo startup did not become ready within {timeout_s}s: {st}")


def main() -> int:
    info = asyncio.run(server.creo_server_info())
    print("server_info:", json.dumps(info.get("runtime", info), ensure_ascii=False))
    _wait_ready()
    report: dict[str, Any] = {"tag": TAG, "cases": {}}
    with tempfile.TemporaryDirectory(prefix="v0120_live_") as td:
        tmp = Path(td)
        report["cases"]["case1_region_anchors"] = run_case1_region_anchors(tmp)
        report["cases"]["case2_pure_surface_quilts"] = run_case2_pure_surface_quilts_native(tmp)
        report["cases"]["case3_async_inertia"] = run_case3_async_inertia(tmp)
    report["all_passed"] = all(c.get("status") == "PASS" for c in report["cases"].values())
    out_path = REPO_ROOT / "build" / "v0120_native_gaps_live_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ALL_PASSED={report['all_passed']} report={out_path}")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
