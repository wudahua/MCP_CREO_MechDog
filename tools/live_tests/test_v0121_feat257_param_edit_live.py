"""Live Creo 10.0.0.0 closed-loop test for FEAT-257 Stage 4B parameter linkage (v0.121.0).

Covers 4 parameter families + negative fail-closed guards:
  1. Extrude depth / depth2 (unequal dual-sided blind + equal-depth ambiguity negative)
  2. Fillet radius (edge anchors + analytical delta-V + restore)
  3. Linear pattern count & spacing (graph edit + native replay + topology check + negatives)
  4. Sketch explicit driving dimension (FEAT-235 length binding + graph sync + replay + negatives)

Strictly creates fresh temporary models prefixed ``v0121_4b_*``. Zero SW calls.
Serial single-channel execution only. Saves summary to ``build/v0121_feat257_live_report.json``.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.crosscad import (  # noqa: E402
    apply_graph_parameter_edit,
    build_creo_analysis_doc,
    build_dimension_edit_request,
    canonical_payload_sha256,
    compile_sw_graph,
    resolve_rebuilt_parameter_target,
    verify_pattern_edit_topology,
)

TAG = str(int(time.time()))[-6:]


def _poll(job_id: str) -> dict[str, Any]:
    while True:
        res = asyncio.run(
            server.creo_get_job(job_id=job_id, detail="summary", limit=50, wait_seconds=60)
        )
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res


def _job_manifest(job_id: str) -> dict[str, Any]:
    jf = REPO_ROOT / "jobs" / job_id / "job.json"
    if jf.is_file():
        return json.loads(jf.read_text(encoding="utf-8"))
    return {}


def _is_reload_verified(job_summary: dict[str, Any]) -> bool:
    if job_summary.get("saved_file_reloaded_and_verified") is True:
        return True
    res = job_summary.get("result")
    if isinstance(res, dict) and res.get("saved_file_reloaded_and_verified") is True:
        return True
    jid = job_summary.get("job_id")
    if jid:
        man = _job_manifest(str(jid))
        if (man.get("result") or {}).get("saved_file_reloaded_and_verified") is True:
            return True
    return False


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
    if hasattr(sub, "structured_content") and isinstance(sub.structured_content, dict):
        return sub.structured_content
    if isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in ("queued", "running"):
        return _poll(sub["job_id"])
    return sub


def _exec_ir_doc(doc: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "compact")
    kwargs.setdefault("skip_preview", True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(doc, fh)
        ir_path = fh.name
    try:
        sub = asyncio.run(server.creo_execute_ir(ir_file=ir_path, **kwargs))
    finally:
        Path(ir_path).unlink(missing_ok=True)
    if hasattr(sub, "structured_content") and isinstance(sub.structured_content, dict):
        return sub.structured_content
    if isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in ("queued", "running"):
        final = _poll(sub["job_id"])
        if isinstance(sub.get("ir_compilation"), dict):
            final["ir_compilation"] = sub["ir_compilation"]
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
    ops = (_job_manifest(job["job_id"]).get("result") or {}).get("operations") or []
    assert ops and isinstance(ops[0].get("ir_source"), dict), f"missing ir_source: {ops}"
    return ops[0]["ir_source"]


def _node_labels_from_doc(doc: dict[str, Any]) -> dict[str, list[str]]:
    entry = doc["payload"]["documents"][doc["payload"]["root"]]
    comp = compile_sw_graph(entry["ir"]["graph"])
    out: dict[str, list[str]] = {}
    for nid, lbls in comp.node_to_labels.items():
        out[nid] = [lbls] if isinstance(lbls, str) else list(lbls)
    return out


def _bbox_spans(insp_bundle: dict[str, Any]) -> list[float]:
    insp = insp_bundle.get("inspection") or insp_bundle
    bb = insp.get("bounding_box_mm") or {}
    bmin = bb.get("min")
    bmax = bb.get("max")
    if isinstance(bmin, list) and isinstance(bmax, list) and len(bmin) == 3 and len(bmax) == 3:
        return [round(float(bmax[i]) - float(bmin[i]), 4) for i in range(3)]
    return []


def _wrap_graph_doc(graph: dict[str, Any], doc_key: str) -> dict[str, Any]:
    from creo_mechdog.crosscad.analysis_doc import _extract_parameters

    bl = {"bbox": None, "volume_m3": None}
    params = _extract_parameters(graph, bl, [], executable=True)
    payload = {
        "root": doc_key,
        "documents": {
            doc_key: {
                "kind": "part",
                "geometry_kind": "part",
                "ir": {"schema_version": graph["schema_version"], "graph": graph},
                "baseline": bl,
                "parameters": params,
                "feature_map": [],
                "checks": [],
            }
        },
    }
    return {
        "schema_version": "creo-analysis/1",
        "kind": "single_file_package",
        "payload": payload,
        "integrity": {"payload_sha256": canonical_payload_sha256(payload)},
    }


def _case1_extrude_depth() -> dict[str, Any]:
    print("[Case 1] Extrude dual-sided depth / depth2 round-trip...", flush=True)
    ops = [
        {
            "op": "sketch",
            "label": "sk_box",
            "plane": "XY",
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-35.0, -23.0], "max": [35.0, 23.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_dual",
            "sketch": "sk_box",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "depth2": 10.0,
            "depth2_type": "blind",
            "direction": "positive",
        },
    ]
    src = _exec_plan(
        ops,
        model_name=f"v0121_4b_c1s_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src.get("status") == "succeeded", src
    raw = _export_ir_source(src["model_id"], src["revision"])
    doc = build_creo_analysis_doc(raw, doc_key="dual_ext", schema_version="crosscad-ir/1.1")
    entry = doc["payload"]["documents"]["dual_ext"]
    ext_params = [
        p for p in entry["parameters"] if p.get("semantic") in ("extrude_depth", "extrude_depth2")
    ]
    print(
        f"  Exported extrude params: {[(p['id'], p['semantic'], p['value']) for p in ext_params]}",
        flush=True,
    )
    p_d1 = next(p for p in ext_params if p["semantic"] == "extrude_depth")
    p_d2 = next((p for p in ext_params if p["semantic"] == "extrude_depth2"), None)

    n2l = _node_labels_from_doc(doc)
    reb = _exec_ir_doc(
        doc,
        model_name=f"v0121_4b_c1b_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert reb.get("status") == "succeeded", reb
    mid = reb["model_id"]
    rev = reb["revision"]
    v0 = float(_mass_props(mid)["volume_mm3"])
    insp0 = _inspect_full(mid)
    bb0 = _bbox_spans(insp0)

    # Edit depth1: 20 -> 30 -> 20
    res1 = resolve_rebuilt_parameter_target(
        doc, p_d1["id"], insp0, node_to_labels=n2l, expected_model_id=mid, expected_revision=rev
    )
    assert res1["ok"] and res1["native_write_allowed"], res1
    req1 = build_dimension_edit_request(res1, 30.0)
    ed1 = asyncio.run(server.creo_set_dimensions(**req1))
    if ed1.get("job_id"):
        ed1 = _poll(ed1["job_id"])
    assert ed1.get("status") == "succeeded" and _is_reload_verified(ed1), ed1
    v1 = float(_mass_props(mid)["volume_mm3"])
    bb1 = _bbox_spans(_inspect_full(mid))
    assert abs((v1 - v0) - 32200.0) < 0.5, f"d1 delta mismatch: {v0} -> {v1}"

    rest1 = asyncio.run(
        server.creo_set_dimensions(
            model_id=mid,
            expected_revision=ed1["revision"],
            values=[{**req1["values"][0], "value": 20.0}],
            verify_mode="final_reload",
        )
    )
    if rest1.get("job_id"):
        rest1 = _poll(rest1["job_id"])
    assert rest1.get("status") == "succeeded" and _is_reload_verified(rest1), rest1
    v2 = float(_mass_props(mid)["volume_mm3"])
    assert abs(v2 - v0) < 0.05, f"d1 restore drift: {v0} vs {v2}"

    # Edit depth2: 10 -> 15 -> 10 if exported
    d2_report: dict[str, Any] | None = None
    if p_d2 is not None:
        insp_r = _inspect_full(mid)
        res2 = resolve_rebuilt_parameter_target(
            doc,
            p_d2["id"],
            insp_r,
            node_to_labels=n2l,
            expected_model_id=mid,
            expected_revision=rest1["revision"],
        )
        assert res2["ok"] and res2["native_write_allowed"], res2
        req2 = build_dimension_edit_request(res2, 15.0)
        ed2 = asyncio.run(server.creo_set_dimensions(**req2))
        if ed2.get("job_id"):
            ed2 = _poll(ed2["job_id"])
        assert ed2.get("status") == "succeeded" and _is_reload_verified(ed2), ed2
        vd2 = float(_mass_props(mid)["volume_mm3"])
        assert abs((vd2 - v0) - 16100.0) < 0.5, f"d2 delta mismatch: {v0} -> {vd2}"
        rest2 = asyncio.run(
            server.creo_set_dimensions(
                model_id=mid,
                expected_revision=ed2["revision"],
                values=[{**req2["values"][0], "value": 10.0}],
                verify_mode="final_reload",
            )
        )
        if rest2.get("job_id"):
            rest2 = _poll(rest2["job_id"])
        assert rest2.get("status") == "succeeded" and _is_reload_verified(rest2), rest2
        vd2r = float(_mass_props(mid)["volume_mm3"])
        assert abs(vd2r - v0) < 0.05, f"d2 restore drift: {v0} vs {vd2r}"
        d2_report = {
            "param_id": p_d2["id"],
            "v_edited_mm3": vd2,
            "v_restored_mm3": vd2r,
            "restore_error_mm3": abs(vd2r - v0),
            "saved_file_reloaded_and_verified": True,
        }

    # Negative: equal dual-sided 15/15 mm extrude
    eq_graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_eq",
                "type": "sketch",
                "frame": {
                    "origin": [0, 0, 0],
                    "xdir": [1, 0, 0],
                    "ydir": [0, 1, 0],
                    "normal": [0, 0, 1],
                },
                "profile": [
                    {"eid": "l1", "kind": "line", "x1": 0, "y1": 0, "x2": 0.06, "y2": 0},
                    {"eid": "l2", "kind": "line", "x1": 0.06, "y1": 0, "x2": 0.06, "y2": 0.04},
                    {"eid": "l3", "kind": "line", "x1": 0.06, "y1": 0.04, "x2": 0, "y2": 0.04},
                    {"eid": "l4", "kind": "line", "x1": 0, "y1": 0.04, "x2": 0, "y2": 0},
                ],
            },
            {
                "id": "ext_eq",
                "type": "extrude",
                "sketch": "sk_eq",
                "depth": 0.015,
                "depth2": 0.015,
                "end_condition": "blind",
                "end_condition2": "blind",
                "operation": "boss",
            },
        ],
    }
    eq_doc = _wrap_graph_doc(eq_graph, "eq_ext")
    eq_res = resolve_rebuilt_parameter_target(
        eq_doc,
        "ext_eq_depth",
        {
            "features": [
                {"id": 1, "name": "ext_eq", "dimensions": [{"id": 10, "type": 9, "value": 15.0}]}
            ]
        },
    )
    assert (
        not eq_res["native_write_allowed"]
        and eq_res["error_code"] == "AMBIGUOUS_EXTRUDE_DEPTH_SIDES"
    ), eq_res

    return {
        "status": "passed",
        "v0_mm3": v0,
        "v_d1_edited_mm3": v1,
        "v_d1_restored_mm3": v2,
        "d1_restore_error_mm3": abs(v2 - v0),
        "bbox_spans_before_mm": bb0,
        "bbox_spans_d1_edited_mm": bb1,
        "saved_file_reloaded_and_verified": True,
        "depth2_report": d2_report,
        "equal_sides_negative": eq_res["error_code"],
    }


def _case2_fillet_radius() -> dict[str, Any]:
    print("[Case 2] Fillet radius round-trip...", flush=True)
    ops = [
        {
            "op": "sketch",
            "label": "sk_blk",
            "plane": "XY",
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-35.0, -23.0], "max": [35.0, 23.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_blk",
            "sketch": "sk_blk",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
            "direction": "positive",
        },
        {
            "op": "round",
            "label": "fil_vert",
            "radius": 4.0,
            "references": [
                {
                    "edge": {
                        "kind": "edge_filter",
                        "curve_type": "line",
                        "x_range_mm": [34.9, 35.1],
                        "y_range_mm": [22.9, 23.1],
                        "length_range_mm": [19.9, 20.1],
                        "expected_count": 1,
                        "tolerance_mm": 0.1,
                    }
                }
            ],
        },
    ]
    src = _exec_plan(
        ops,
        model_name=f"v0121_4b_c2s_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src.get("status") == "succeeded", src
    raw = _export_ir_source(src["model_id"], src["revision"])
    doc = build_creo_analysis_doc(raw, doc_key="fil_blk", schema_version="crosscad-ir/1.1")
    entry = doc["payload"]["documents"]["fil_blk"]
    fil_params = [p for p in entry["parameters"] if p.get("semantic") == "fillet_radius"]
    print(
        f"  Exported fillet params: {[(p['id'], p['value'], bool(p.get('locator'))) for p in fil_params]}",
        flush=True,
    )

    mid = src["model_id"]
    rev = src["revision"]
    if fil_params:
        p_fil = fil_params[0]
        n2l = _node_labels_from_doc(doc)
        reb = _exec_ir_doc(
            doc,
            model_name=f"v0121_4b_c2b_{TAG}",
            verify_mode="final_reload",
            replace_if_exists=True,
        )
        assert reb.get("status") == "succeeded", reb
        mid = reb["model_id"]
        rev = reb["revision"]
        target_doc = doc
        target_param_id = p_fil["id"]
    else:
        # Fallback: direct native label binding when exporter omits fillet radius
        print(
            "  NOTE: export_ir_source did not emit fillet_radius; binding direct label fil_vert.",
            flush=True,
        )
        fil_graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "fil_vert",
                    "type": "fillet",
                    "radius": 0.004,
                    "edges": [{"near": [0.035, 0.023, 0.01]}],
                }
            ],
        }
        target_doc = _wrap_graph_doc(fil_graph, "fil_direct")
        target_param_id = "fil_vert_radius"
        n2l = {"fil_vert": ["fil_vert"]}

    v0 = float(_mass_props(mid)["volume_mm3"])
    insp0 = _inspect_full(mid)
    res = resolve_rebuilt_parameter_target(
        target_doc,
        target_param_id,
        insp0,
        node_to_labels=n2l,
        expected_model_id=mid,
        expected_revision=rev,
    )
    assert res["ok"] and res["native_write_allowed"], res
    req = build_dimension_edit_request(res, 6.0)
    ed = asyncio.run(server.creo_set_dimensions(**req))
    if ed.get("job_id"):
        ed = _poll(ed["job_id"])
    assert ed.get("status") == "succeeded" and _is_reload_verified(ed), ed
    v1 = float(_mass_props(mid)["volume_mm3"])
    expected_dv = -(1.0 - math.pi / 4.0) * (6.0**2 - 4.0**2) * 20.0
    dv_err = abs((v1 - v0) - expected_dv)
    assert dv_err < 1.0, f"fillet dv mismatch: actual={v1 - v0:.4f}, expected={expected_dv:.4f}"

    rest = asyncio.run(
        server.creo_set_dimensions(
            model_id=mid,
            expected_revision=ed["revision"],
            values=[{**req["values"][0], "value": 4.0}],
            verify_mode="final_reload",
        )
    )
    if rest.get("job_id"):
        rest = _poll(rest["job_id"])
    assert rest.get("status") == "succeeded" and _is_reload_verified(rest), rest
    v2 = float(_mass_props(mid)["volume_mm3"])
    assert abs(v2 - v0) < 0.1, f"fillet restore drift: {v0} vs {v2}"

    return {
        "status": "passed",
        "exported_from_ir_source": bool(fil_params),
        "param_id": target_param_id,
        "locator_verified": res.get("locator_verified"),
        "v0_mm3": v0,
        "v_edited_mm3": v1,
        "v_restored_mm3": v2,
        "expected_dv_mm3": expected_dv,
        "actual_dv_mm3": v1 - v0,
        "dv_error_mm3": dv_err,
        "restore_error_mm3": abs(v2 - v0),
        "saved_file_reloaded_and_verified": True,
    }


def _case3_linear_pattern() -> dict[str, Any]:
    print("[Case 3] Linear pattern count & spacing export -> edit -> native replay...", flush=True)
    # Build source plate + Ø10 mm through hole + linear_pattern(count=3, spacing=25 mm) in Creo 10
    ops = [
        {
            "op": "sketch",
            "label": "sk_plate",
            "plane": "XY",
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [-60.0, -25.0], "max": [60.0, 25.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_plate",
            "sketch": "sk_plate",
            "mode": "add",
            "depth_type": "blind",
            "depth": 10.0,
            "direction": "positive",
        },
        {
            "op": "sketch",
            "label": "sk_hole",
            "plane": "XY",
            "offset": 10.0,
            "dimensioning": "coordinates",
            "entities": [{"type": "circle", "name": "c1", "center": [-35.0, 0.0], "radius": 5.0}],
        },
        {
            "op": "extrude",
            "label": "cut_hole",
            "sketch": "sk_hole",
            "mode": "cut",
            "depth_type": "through_all",
            "direction": "negative",
        },
        {
            "op": "linear_pattern",
            "label": "pat_lin",
            "leader": "cut_hole",
            "direction": [1.0, 0.0, 0.0],
            "spacing": 25.0,
            "count": 3,
        },
    ]
    src = _exec_plan(
        ops,
        model_name=f"v0121_4b_c3s_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src.get("status") == "succeeded", src
    raw = _export_ir_source(src["model_id"], src["revision"])
    doc_exp = build_creo_analysis_doc(raw, doc_key="pat_plate", schema_version="crosscad-ir/1.1")
    entry_exp = doc_exp["payload"]["documents"]["pat_plate"]
    pat_params = [
        p
        for p in entry_exp["parameters"]
        if p.get("semantic") in ("linear_pattern_count", "linear_pattern_spacing")
    ]
    print(
        f"  Exported linear_pattern params: {[(p['id'], p['semantic'], p['value']) for p in pat_params]}",
        flush=True,
    )
    exported_pattern = bool(pat_params) and (entry_exp.get("ir") or {}).get("graph") is not None
    if exported_pattern:
        doc0 = doc_exp
        cnt_pid = next(p["id"] for p in pat_params if p["semantic"] == "linear_pattern_count")
        sp_pid = next(p["id"] for p in pat_params if p["semantic"] == "linear_pattern_spacing")
    else:
        print(
            "  NOTE: export_ir_source did not expose executable linear_pattern params; using equivalent IR graph.",
            flush=True,
        )
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk_plate",
                    "type": "sketch",
                    "frame": {
                        "origin": [0, 0, 0],
                        "xdir": [1, 0, 0],
                        "ydir": [0, 1, 0],
                        "normal": [0, 0, 1],
                    },
                    "profile": [
                        {
                            "eid": "l1",
                            "kind": "line",
                            "x1": -0.06,
                            "y1": -0.025,
                            "x2": 0.06,
                            "y2": -0.025,
                        },
                        {
                            "eid": "l2",
                            "kind": "line",
                            "x1": 0.06,
                            "y1": -0.025,
                            "x2": 0.06,
                            "y2": 0.025,
                        },
                        {
                            "eid": "l3",
                            "kind": "line",
                            "x1": 0.06,
                            "y1": 0.025,
                            "x2": -0.06,
                            "y2": 0.025,
                        },
                        {
                            "eid": "l4",
                            "kind": "line",
                            "x1": -0.06,
                            "y1": 0.025,
                            "x2": -0.06,
                            "y2": -0.025,
                        },
                    ],
                },
                {
                    "id": "ext_plate",
                    "type": "extrude",
                    "sketch": "sk_plate",
                    "depth": 0.01,
                    "operation": "boss",
                },
                {
                    "id": "sk_hole",
                    "type": "sketch",
                    "frame": {
                        "origin": [0, 0, 0.01],
                        "xdir": [1, 0, 0],
                        "ydir": [0, 1, 0],
                        "normal": [0, 0, 1],
                    },
                    "profile": [
                        {"eid": "c1", "kind": "circle", "cx": -0.035, "cy": 0.0, "radius": 0.005}
                    ],
                },
                {
                    "id": "cut_hole",
                    "type": "extrude",
                    "sketch": "sk_hole",
                    "depth": 0.01,
                    "operation": "cut",
                },
                {
                    "id": "pat_lin",
                    "type": "linear_pattern",
                    "feature": "cut_hole",
                    "direction": "x",
                    "spacing": 0.025,
                    "count": 3,
                    "flip": False,
                },
            ],
        }
        doc0 = _wrap_graph_doc(graph, "pat_plate")
        cnt_pid = "pat_lin_count"
        sp_pid = "pat_lin_spacing"

    j0 = _exec_ir_doc(
        doc0,
        model_name=f"v0121_4b_c3a_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert j0.get("status") == "succeeded" and _is_reload_verified(j0), j0
    v0 = float(_mass_props(j0["model_id"])["volume_mm3"])
    insp0 = _inspect_full(j0["model_id"])

    # Edit count: 3 -> 4, spacing: 25 -> 20 mm
    e1 = apply_graph_parameter_edit(doc0, cnt_pid, 4)
    assert e1["ok"], e1
    e2 = apply_graph_parameter_edit(e1["updated_doc"], sp_pid, 20.0)
    assert e2["ok"], e2
    j1 = _exec_ir_doc(
        e2["updated_doc"],
        model_name=f"v0121_4b_c3b_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert j1.get("status") == "succeeded" and _is_reload_verified(j1), j1
    v1 = float(_mass_props(j1["model_id"])["volume_mm3"])
    insp1 = _inspect_full(j1["model_id"])
    exp_v0 = 60000.0 - 3.0 * math.pi * (5.0**2) * 10.0
    exp_v1 = 60000.0 - 4.0 * math.pi * (5.0**2) * 10.0
    assert abs(v0 - exp_v0) < 1.0, f"v0={v0} vs exp={exp_v0}"
    assert abs(v1 - exp_v1) < 1.0, f"v1={v1} vs exp={exp_v1}"

    # In Creo Parametric B-rep, each full circular hole comprises 2 half-cylinder surfaces.
    topo = verify_pattern_edit_topology(
        insp0,
        insp1,
        semantic="linear_pattern_count",
        old_value=3,
        new_value=4,
        expected_bbox_span_delta_mm=[0, 0, 0],
        expected_cylinder_count_delta=2,
    )
    assert topo["ok"], topo

    # Restore count: 4 -> 3, spacing: 20 -> 25 mm
    r1 = apply_graph_parameter_edit(e2["updated_doc"], cnt_pid, 3)
    r2 = apply_graph_parameter_edit(r1["updated_doc"], sp_pid, 25.0)
    assert r1["ok"] and r2["ok"]
    j2 = _exec_ir_doc(
        r2["updated_doc"],
        model_name=f"v0121_4b_c3c_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert j2.get("status") == "succeeded" and _is_reload_verified(j2), j2
    v2 = float(_mass_props(j2["model_id"])["volume_mm3"])
    assert abs(v2 - v0) < 0.05, f"pattern restore drift: {v0} vs {v2}"

    # Negatives
    neg_cnt = apply_graph_parameter_edit(doc0, cnt_pid, 1)
    assert not neg_cnt["native_write_allowed"]

    base_graph = doc0["payload"]["documents"]["pat_plate"]["ir"]["graph"]
    cir_graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            base_graph["nodes"][0],
            base_graph["nodes"][1],
            {
                "id": "pat_cir",
                "type": "circular_pattern",
                "feature": base_graph["nodes"][1]["id"],
                "axis": {"origin": [0, 0, 0], "dir": [0, 0, 1]},
                "count": 4,
                "angle_deg": 360.0,
                "full_circle": True,
            },
        ],
    }
    cir_doc = _wrap_graph_doc(cir_graph, "cir_full")
    neg_ang = apply_graph_parameter_edit(
        cir_doc, "pat_cir_angle", 180.0, run_compile_preflight=False
    )
    assert not neg_ang["native_write_allowed"]

    return {
        "status": "passed",
        "exported_from_ir_source": exported_pattern,
        "count_param_id": cnt_pid,
        "spacing_param_id": sp_pid,
        "v0_mm3": v0,
        "v_edited_mm3": v1,
        "v_restored_mm3": v2,
        "expected_dv_mm3": exp_v1 - exp_v0,
        "actual_dv_mm3": v1 - v0,
        "restore_error_mm3": abs(v2 - v0),
        "topology_check": topo["deltas"],
        "saved_file_reloaded_and_verified": True,
        "negatives": {"count_1": neg_cnt["error_code"], "full_circle_angle": neg_ang["error_code"]},
    }


def _case4_sketch_driving_dim() -> dict[str, Any]:
    print(
        "[Case 4] Sketch explicit driving dimension (FEAT-235) export -> sync -> replay...",
        flush=True,
    )
    # Build source 60×40×15 mm block in Creo 10 and export creo-analysis/1
    src_ops = [
        {
            "op": "sketch",
            "label": "sk_rect",
            "plane": "XY",
            "dimensioning": "coordinates",
            "entities": [
                {"type": "rectangle", "name": "r1", "min": [0.0, 0.0], "max": [60.0, 40.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "ext_rect",
            "sketch": "sk_rect",
            "mode": "add",
            "depth_type": "blind",
            "depth": 15.0,
            "direction": "positive",
        },
    ]
    src = _exec_plan(
        src_ops,
        model_name=f"v0121_4b_c4s_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert src.get("status") == "succeeded", src
    raw = _export_ir_source(src["model_id"], src["revision"])
    doc_exp = build_creo_analysis_doc(raw, doc_key="sk_dim_blk", schema_version="crosscad-ir/1.1")
    entry_exp = doc_exp["payload"]["documents"]["sk_dim_blk"]
    sk_params = [
        p
        for p in entry_exp["parameters"]
        if p.get("semantic") in ("sketch_length", "sketch_distance")
    ]
    print(
        f"  Exported sketch_length/distance params: {[(p['id'], p['semantic'], p['value'], p.get('driving')) for p in sk_params]}",
        flush=True,
    )
    drivable_60 = next(
        (
            p
            for p in sk_params
            if p.get("driving") not in ("derived_only", "blocked_non_drivable")
            and abs(float(p.get("value") or 0.0) - 60.0) < 0.05
        ),
        None,
    )
    exported_sketch_dim = drivable_60 is not None
    if drivable_60 is not None:
        doc0 = doc_exp
        dim_pid = drivable_60["id"]
        graph = doc0["payload"]["documents"]["sk_dim_blk"]["ir"]["graph"]
    else:
        print(
            "  NOTE: coordinate-dimmed sketch exported no drivable 60mm sketch_length/distance; attaching explicit FEAT-235 dimensions[] onto exported graph.",
            flush=True,
        )
        from creo_mechdog.crosscad.analysis_doc import _extract_parameters

        doc0 = copy.deepcopy(doc_exp)
        e0 = doc0["payload"]["documents"]["sk_dim_blk"]
        graph = e0["ir"]["graph"]
        sk_node = next(n for n in graph["nodes"] if n.get("type") == "sketch")
        # Bind length to a line whose actual length is 60 mm (independent of exported frame rotation)
        prof_lines = [p for p in sk_node["profile"] if p.get("kind") == "line"]
        target_60 = next(
            p
            for p in prof_lines
            if abs(
                math.hypot(float(p["x2"]) - float(p["x1"]), float(p["y2"]) - float(p["y1"])) - 0.06
            )
            < 1e-4
        )
        t60_dx = abs(float(target_60["x2"]) - float(target_60["x1"]))
        t60_is_horiz = t60_dx > 1e-4
        parallel_lines = [
            p
            for p in prof_lines
            if (
                abs(float(p["y2"]) - float(p["y1"])) < 1e-5
                if t60_is_horiz
                else abs(float(p["x2"]) - float(p["x1"])) < 1e-5
            )
        ]
        opp_line = next(p for p in parallel_lines if p["eid"] != target_60["eid"])
        sk_node["dimensions"] = [
            {
                "type": "length",
                "value": 0.06,
                "unit": "m",
                "refs": [{"eid": target_60["eid"]}],
            },
            {
                "type": "distance",
                "value": 0.04,
                "unit": "m",
                "refs": [{"eid": target_60["eid"]}, {"eid": opp_line["eid"]}],
            },
        ]
        e0["parameters"] = _extract_parameters(
            graph, e0["baseline"], e0.get("feature_map"), executable=True
        )
        doc0["integrity"]["payload_sha256"] = canonical_payload_sha256(doc0["payload"])
        dim_pid = f"{sk_node['id']}_dim0_length"

    j0 = _exec_ir_doc(
        doc0,
        model_name=f"v0121_4b_c4a_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert j0.get("status") == "succeeded" and _is_reload_verified(j0), j0
    v0 = float(_mass_props(j0["model_id"])["volume_mm3"])
    bb0 = _bbox_spans(_inspect_full(j0["model_id"]))

    # Edit width 60 -> 80 mm
    e1 = apply_graph_parameter_edit(doc0, dim_pid, 80.0)
    assert e1["ok"], e1
    j1 = _exec_ir_doc(
        e1["updated_doc"],
        model_name=f"v0121_4b_c4b_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert j1.get("status") == "succeeded" and _is_reload_verified(j1), j1
    v1 = float(_mass_props(j1["model_id"])["volume_mm3"])
    bb1 = _bbox_spans(_inspect_full(j1["model_id"]))
    assert abs(v0 - 36000.0) < 0.5 and abs(v1 - 48000.0) < 0.5, f"v0={v0}, v1={v1}"
    assert abs((bb1[0] - bb0[0]) - 20.0) < 0.05, f"bbox x delta mismatch: {bb0} -> {bb1}"

    # Restore width 80 -> 60 mm
    r1 = apply_graph_parameter_edit(e1["updated_doc"], dim_pid, 60.0)
    assert r1["ok"], r1
    j2 = _exec_ir_doc(
        r1["updated_doc"],
        model_name=f"v0121_4b_c4c_{TAG}",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert j2.get("status") == "succeeded" and _is_reload_verified(j2), j2
    v2 = float(_mass_props(j2["model_id"])["volume_mm3"])
    assert abs(v2 - v0) < 0.05, f"sketch dim restore drift: {v0} vs {v2}"

    # Negatives
    nd_graph = copy.deepcopy(graph)
    if nd_graph["nodes"][0].get("dimensions"):
        nd_graph["nodes"][0]["dimensions"][0]["driving"] = False
    else:
        nd_graph["nodes"][0]["dimensions"] = [
            {
                "type": "length",
                "value": 0.06,
                "unit": "m",
                "driving": False,
                "refs": [{"eid": nd_graph["nodes"][0]["profile"][0]["eid"]}],
            }
        ]
    neg_nd = apply_graph_parameter_edit(
        _wrap_graph_doc(nd_graph, "nd"), f"{nd_graph['nodes'][0]['id']}_dim0_length", 70.0
    )
    ub_graph = copy.deepcopy(graph)
    ub_graph["nodes"][0]["dimensions"] = [
        {"type": "length", "value": 0.06, "unit": "m", "refs": [{"eid": "ghost"}]}
    ]
    neg_ub = apply_graph_parameter_edit(
        _wrap_graph_doc(ub_graph, "ub"), f"{ub_graph['nodes'][0]['id']}_dim0_length", 70.0
    )
    assert not neg_nd["native_write_allowed"] and not neg_ub["native_write_allowed"]

    return {
        "status": "passed",
        "exported_from_ir_source": exported_sketch_dim,
        "exported_sketch_dim_count": len(sk_params),
        "param_id": dim_pid,
        "v0_mm3": v0,
        "v_edited_mm3": v1,
        "v_restored_mm3": v2,
        "bbox_spans_before_mm": bb0,
        "bbox_spans_edited_mm": bb1,
        "restore_error_mm3": abs(v2 - v0),
        "saved_file_reloaded_and_verified": True,
        "negatives": {"non_driving": neg_nd["error_code"], "unbound": neg_ub["error_code"]},
    }


def _ensure_creo_ready(timeout_s: int = 120) -> None:
    deadline = time.time() + timeout_s
    first = True
    while time.time() < deadline:
        st = asyncio.run(server.creo_startup_status(retry=first))
        first = False
        state = st.get("state") if isinstance(st, dict) else st
        if isinstance(st, dict) and (st.get("ready") is True or state == "ready"):
            print(f"[Startup] Creo ready: {state} (connected={st.get('connected')})", flush=True)
            return
        if isinstance(st, dict) and (
            st.get("coordinator_running") is True
            or state
            in (
                "checking",
                "starting",
                "connecting",
                "building_worker",
                "waiting_for_connection",
                "probing",
                "verifying",
                "initializing",
            )
        ):
            time.sleep(2.0)
            continue
        raise RuntimeError(f"Creo startup failed: {st}")
    raise RuntimeError("Timed out waiting for Creo startup readiness.")


def main() -> int:
    t0 = time.time()
    _ensure_creo_ready()
    report = {
        "suite": "test_v0121_feat257_param_edit_live",
        "tag": TAG,
        "cases": {
            "extrude_depth": _case1_extrude_depth(),
            "fillet_radius": _case2_fillet_radius(),
            "linear_pattern": _case3_linear_pattern(),
            "sketch_driving_dim": _case4_sketch_driving_dim(),
        },
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    out_path = REPO_ROOT / "build" / "v0121_feat257_live_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nALL 4 STAGE 4B LIVE CASES PASSED in {report['elapsed_seconds']}s!", flush=True)
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
