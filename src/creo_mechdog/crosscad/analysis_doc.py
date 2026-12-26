"""Single-file ``creo-analysis/1`` envelope builder, validator, and summarizer (MIT).

Wraps the normalized ``crosscad-ir/1.1`` / ``1.0`` Feature Graph IR together
with feature coverage accounting, parameter bindings, embedded source baselines,
integrity hashing, and multi-document assembly closure — strictly fail-closed
so any blocking GAP sets ``ir.graph = None``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from collections.abc import Mapping
from typing import Any

from creo_mechdog.crosscad.assembly_map import (
    MODEL_ID_RE,
    AssemblyCompilationError,
    compile_assembly_fixed,
)
from creo_mechdog.crosscad.baseline import (
    GeometricBaseline,
    compare_against_baseline,
    extract_creo_measurement,
    extract_sw_baseline,
)
from creo_mechdog.crosscad.compiler import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.exporter import (
    creo_baseline_to_geometric,
    normalize_creo_ir_source,
)
from creo_mechdog.crosscad.profile import validate_profile
from creo_mechdog.crosscad.units import is_finite_number, is_vec3

CREO_ANALYSIS_SCHEMA_VERSION = "creo-analysis/1"
FORBIDDEN_MIXED_TOP_KEYS = frozenset({"nodes", "ir", "out2_recipe", "artifact"})
ALLOWED_DETAILS = frozenset({"standard", "forensic"})
_SANITIZED_SNAPSHOT_KEYS = frozenset({"path", "resolved_path", "file_path", "source_path"})


def canonical_payload_sha256(payload: dict[str, Any]) -> str:
    """Compute SHA-256 over canonical UTF-8 JSON (sorted keys, compact, non-ASCII preserved)."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _sanitize_snapshot(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: _sanitize_snapshot(v) for k, v in obj.items() if k not in _SANITIZED_SNAPSHOT_KEYS
        }
    if isinstance(obj, list):
        return [_sanitize_snapshot(item) for item in obj]
    return obj


def _safe_doc_key(raw_name: Any, fallback: str) -> str:
    if not isinstance(raw_name, str) or not raw_name.strip():
        return fallback
    text = raw_name.strip().lower()
    out_chars = [ch if (ch.isalnum() or ch == "_") else "_" for ch in text]
    cleaned = "".join(out_chars).strip("_")
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    if not cleaned:
        return fallback
    if not cleaned[0].isalpha():
        cleaned = "d_" + cleaned
    return cleaned[:48]


def _world_pt_mm(u_m: float, v_m: float, frame: dict[str, Any]) -> list[float] | None:
    orig = frame.get("origin")
    xd = frame.get("xdir")
    yd = frame.get("ydir")
    if not (is_vec3(orig) and is_vec3(xd) and is_vec3(yd)):
        return None
    return [
        round((float(orig[i]) + u_m * float(xd[i]) + v_m * float(yd[i])) * 1000.0, 6)
        for i in range(3)
    ]


def _extract_parameters(
    graph: dict[str, Any] | None, baseline: dict[str, Any]
) -> list[dict[str, Any]]:
    params: list[dict[str, Any]] = []
    bb = baseline.get("bbox")
    if isinstance(bb, dict) and is_vec3(bb.get("min_m")) and is_vec3(bb.get("max_m")):
        bmin = bb["min_m"]
        bmax = bb["max_m"]
        for axis_idx, label in enumerate(("x", "y", "z")):
            span_mm = round((float(bmax[axis_idx]) - float(bmin[axis_idx])) * 1000.0, 6)
            params.append(
                {
                    "id": f"bbox_span_{label}",
                    "kind": "derived",
                    "value": span_mm,
                    "unit": "mm",
                    "basis": f"baseline.bbox {label.upper()} span",
                    "driving": "unknown",
                }
            )
    if not isinstance(graph, dict):
        return params
    nodes = graph.get("nodes") or []
    sketches_by_id = {
        n["id"]: n
        for n in nodes
        if isinstance(n, dict) and n.get("type") == "sketch" and n.get("id")
    }
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id") or "")
        ntype = n.get("type")
        if ntype == "extrude":
            if is_finite_number(n.get("depth")):
                params.append(
                    {
                        "id": f"{nid}_depth",
                        "kind": "observed",
                        "value": round(float(n["depth"]) * 1000.0, 6),
                        "unit": "mm",
                        "binding": f"/nodes/{nid}/depth",
                        "driving": "unverified",
                    }
                )
            if is_finite_number(n.get("depth2")):
                params.append(
                    {
                        "id": f"{nid}_depth2",
                        "kind": "observed",
                        "value": round(float(n["depth2"]) * 1000.0, 6),
                        "unit": "mm",
                        "binding": f"/nodes/{nid}/depth2",
                        "driving": "unverified",
                    }
                )
        elif ntype == "revolve":
            if is_finite_number(n.get("angle")):
                params.append(
                    {
                        "id": f"{nid}_angle",
                        "kind": "observed",
                        "value": round(math.degrees(float(n["angle"])), 6),
                        "unit": "deg",
                        "binding": f"/nodes/{nid}/angle",
                        "driving": "unverified",
                    }
                )
        elif ntype == "fillet" and is_finite_number(n.get("radius")):
            params.append(
                {
                    "id": f"{nid}_radius",
                    "kind": "observed",
                    "value": round(float(n["radius"]) * 1000.0, 6),
                    "unit": "mm",
                    "binding": f"/nodes/{nid}/radius",
                    "driving": "unverified",
                }
            )
        elif ntype == "chamfer" and is_finite_number(n.get("distance")):
            params.append(
                {
                    "id": f"{nid}_distance",
                    "kind": "observed",
                    "value": round(float(n["distance"]) * 1000.0, 6),
                    "unit": "mm",
                    "binding": f"/nodes/{nid}/distance",
                    "driving": "unverified",
                }
            )
        elif ntype == "hole":
            if is_finite_number(n.get("diameter")):
                params.append(
                    {
                        "id": f"{nid}_diameter",
                        "kind": "observed",
                        "value": round(float(n["diameter"]) * 1000.0, 6),
                        "unit": "mm",
                        "binding": f"/nodes/{nid}/diameter",
                        "driving": "unverified",
                    }
                )
            if is_finite_number(n.get("depth")):
                params.append(
                    {
                        "id": f"{nid}_depth",
                        "kind": "observed",
                        "value": round(float(n["depth"]) * 1000.0, 6),
                        "unit": "mm",
                        "binding": f"/nodes/{nid}/depth",
                        "driving": "unverified",
                    }
                )
        elif ntype in ("shell", "sheet_metal") and is_finite_number(n.get("thickness")):
            params.append(
                {
                    "id": f"{nid}_thickness",
                    "kind": "observed",
                    "value": round(float(n["thickness"]) * 1000.0, 6),
                    "unit": "mm",
                    "binding": f"/nodes/{nid}/thickness",
                    "driving": "unverified",
                }
            )
        elif ntype == "sketch":
            frame = n.get("frame") or {}
            dims = n.get("dimensions") or []
            for p_idx, prim in enumerate(n.get("profile") or []):
                if not isinstance(prim, dict) or prim.get("construction") is True:
                    continue
                eid = prim.get("eid")
                if prim.get("kind") == "circle" and is_finite_number(prim.get("diameter")):
                    diam_mm = round(float(prim["diameter"]) * 1000.0, 6)
                    rad_dim = next(
                        (
                            d
                            for d in dims
                            if isinstance(d, dict)
                            and d.get("type") in ("radius", "diameter")
                            and any(
                                isinstance(r, dict) and r.get("eid") == eid
                                for r in (d.get("refs") or [])
                            )
                        ),
                        None,
                    )
                    if rad_dim is not None and rad_dim.get("type") == "radius":
                        params.append(
                            {
                                "id": f"{nid}_{eid or p_idx}_radius",
                                "kind": "observed",
                                "value": round(float(rad_dim["value"]) * 1000.0, 6),
                                "unit": "mm",
                                "binding": f"/nodes/{nid}/dimensions/{dims.index(rad_dim)}",
                                "driving": "unverified",
                            }
                        )
                        params.append(
                            {
                                "id": f"{nid}_{eid or p_idx}_diameter",
                                "kind": "derived",
                                "value": diam_mm,
                                "unit": "mm",
                                "basis": f"2 * {nid}_{eid or p_idx}_radius",
                                "binding": f"/nodes/{nid}/profile/{p_idx}/diameter",
                                "driving": "derived_only",
                            }
                        )
                    else:
                        params.append(
                            {
                                "id": f"{nid}_{eid or p_idx}_diameter",
                                "kind": "observed" if rad_dim is not None else "derived",
                                "value": diam_mm,
                                "unit": "mm",
                                "binding": f"/nodes/{nid}/profile/{p_idx}/diameter",
                                "driving": "unverified" if rad_dim is not None else "unknown",
                            }
                        )
                    cx = float(prim.get("cx", 0.0))
                    cy = float(prim.get("cy", 0.0))
                    wc = _world_pt_mm(cx, cy, frame)
                    if wc is not None:
                        params.append(
                            {
                                "id": f"{nid}_{eid or p_idx}_center_world",
                                "kind": "derived",
                                "value": wc,
                                "unit": "mm",
                                "basis": (
                                    f"{nid}.frame.origin + {nid}.frame.xdir * cx + "
                                    f"{nid}.frame.ydir * cy (meters to mm)"
                                ),
                                "driving": "unknown",
                            }
                        )
    # Silence unused variable lint while preserving lookup for future checks.
    _ = sketches_by_id
    return params


def _extract_dependencies(graph: dict[str, Any] | None) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    if not isinstance(graph, dict):
        return deps
    last_solid_producer: str | None = None
    for n in graph.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id") or "")
        ntype = n.get("type")
        if isinstance(n.get("sketch"), str):
            deps.append(
                {
                    "from": n["sketch"],
                    "to": nid,
                    "kind": "sketch_reference",
                    "origin": "observed_ir",
                }
            )
        if isinstance(n.get("feature"), str):
            deps.append(
                {
                    "from": n["feature"],
                    "to": nid,
                    "kind": "pattern_seed",
                    "origin": "observed_ir",
                }
            )
        if isinstance(n.get("surface"), str):
            deps.append(
                {
                    "from": n["surface"],
                    "to": nid,
                    "kind": "surface_reference",
                    "origin": "observed_ir",
                }
            )
        if isinstance(n.get("boundaries"), list):
            for b in n["boundaries"]:
                if isinstance(b, str):
                    deps.append(
                        {
                            "from": b,
                            "to": nid,
                            "kind": "boundary_reference",
                            "origin": "observed_ir",
                        }
                    )
        if ntype == "extrude":
            if n.get("operation") == "cut" and last_solid_producer is not None:
                deps.append(
                    {
                        "from": last_solid_producer,
                        "to": nid,
                        "kind": "material_required",
                        "origin": "derived_from_sequence",
                    }
                )
            last_solid_producer = nid
        elif ntype in ("revolve", "sweep", "loft", "box", "sheet_metal"):
            last_solid_producer = nid
    return deps


def _check_plan_unchanged_without_intent(graph: dict[str, Any]) -> bool | None:
    has_intent = any(
        isinstance(n, dict)
        and n.get("type") == "sketch"
        and (bool(n.get("constraints")) or bool(n.get("dimensions")))
        for n in (graph.get("nodes") or [])
    )
    if not has_intent:
        return None
    stripped = copy.deepcopy(graph)
    for n in stripped.get("nodes") or []:
        if isinstance(n, dict) and n.get("type") == "sketch":
            n.pop("constraints", None)
            n.pop("dimensions", None)
    try:
        with_intent = compile_sw_graph(graph)
        without_intent = compile_sw_graph(stripped)
    except CrossCADCompilationError:
        return None
    return with_intent.raw_operations == without_intent.raw_operations


def _build_deterministic_summary(doc_entry: dict[str, Any]) -> dict[str, Any]:
    kind = doc_entry.get("kind", "part")
    graph = (doc_entry.get("ir") or {}).get("graph")
    baseline = doc_entry.get("baseline") or {}
    diagnostics = doc_entry.get("diagnostics") or {}
    gaps = diagnostics.get("gaps") or []
    steps: list[dict[str, Any]] = []
    unknowns: list[str] = []

    if kind == "assembly":
        comps = [n for n in ((graph or {}).get("nodes") or []) if n.get("type") == "component"]
        mates = [n for n in ((graph or {}).get("nodes") or []) if n.get("type") == "mate"]
        desc = f"装配文档：包含 {len(comps)} 个组件实例、{len(mates)} 个配合节点。"
        if not mates:
            unknowns.append("当前仅包含固定刚体位姿，运动配合未验证。")
    elif isinstance(graph, dict):
        nodes = graph.get("nodes") or []
        parts_desc: list[str] = []
        for n in nodes:
            if not isinstance(n, dict):
                continue
            nt = n.get("type")
            nid = n.get("id")
            if nt == "extrude":
                op_cn = "切除" if n.get("operation") == "cut" else "拉伸加料"
                end = n.get("end")
                depth_txt = (
                    f"{float(n['depth']) * 1000.0:g} mm"
                    if is_finite_number(n.get("depth"))
                    else end
                )
                if is_finite_number(n.get("depth2")):
                    depth_txt = f"{depth_txt} / 第二侧 {float(n['depth2']) * 1000.0:g} mm"
                dir_txt = (
                    "（反向）"
                    if n.get("reversed") is True
                    else ("（双向贯穿）" if end == "through_all_both" else "")
                )
                txt = f"{nid}: {op_cn} {depth_txt}{dir_txt}"
                steps.append(
                    {"nodes": [n["sketch"], nid] if n.get("sketch") else [nid], "text": txt}
                )
                parts_desc.append(op_cn)
            elif nt == "revolve":
                op_cn = "旋转切除" if n.get("operation") == "cut" else "旋转加料"
                ang = math.degrees(float(n.get("angle", 2.0 * math.pi)))
                txt = f"{nid}: {op_cn} {ang:g}°"
                steps.append(
                    {"nodes": [n["sketch"], nid] if n.get("sketch") else [nid], "text": txt}
                )
                parts_desc.append(op_cn)
            elif nt == "fillet":
                if n.get("mode") == "full_round":
                    txt = f"{nid}: 全圆角（3 面组）"
                else:
                    r_mm = float(n.get("radius", 0.0)) * 1000.0
                    txt = f"{nid}: 圆角 R={r_mm:g} mm（{len(n.get('edges') or [])} 条边）"
                steps.append({"nodes": [nid], "text": txt})
            elif nt == "chamfer":
                d_mm = float(n.get("distance", 0.0)) * 1000.0
                steps.append({"nodes": [nid], "text": f"{nid}: 倒角 {d_mm:g} mm"})
            elif nt == "hole":
                dia_mm = float(n.get("diameter", 0.0)) * 1000.0
                steps.append({"nodes": [nid], "text": f"{nid}: 孔 Ø{dia_mm:g} mm"})
            elif nt == "shell":
                t_mm = float(n.get("thickness", 0.0)) * 1000.0
                steps.append({"nodes": [nid], "text": f"{nid}: 抽壳壁厚 {t_mm:g} mm"})
            elif nt == "sheet_metal":
                t_mm = float(n.get("thickness", 0.0)) * 1000.0
                steps.append(
                    {"nodes": [n["sketch"], nid], "text": f"{nid}: 钣金首壁厚 {t_mm:g} mm"}
                )
            elif nt in ("surface_fill", "surface_planar", "surface_revolve", "surface_sweep"):
                steps.append({"nodes": [nid], "text": f"{nid}: 曲面特征 {nt}"})
            elif nt == "mirror":
                steps.append({"nodes": [nid], "text": f"{nid}: 镜像"})
            elif nt in ("linear_pattern", "circular_pattern"):
                steps.append({"nodes": [nid], "text": f"{nid}: 阵列 ×{n.get('count')}"})

        bb = baseline.get("bbox")
        bbox_txt = ""
        if isinstance(bb, dict) and is_vec3(bb.get("min_m")) and is_vec3(bb.get("max_m")):
            spans = [
                round((float(bb["max_m"][i]) - float(bb["min_m"][i])) * 1000.0, 3) for i in range(3)
            ]
            bbox_txt = f"，包络 {spans[0]:g} × {spans[1]:g} × {spans[2]:g} mm"
        vol_txt = ""
        if is_finite_number(baseline.get("volume_m3")):
            vol_txt = f"，体积 {float(baseline['volume_m3']) * 1e9:.4f} mm³"
        desc = f"零件文档：共 {len(nodes)} 个 IR 节点、{len(steps)} 个成形/修改步骤{bbox_txt}{vol_txt}。"
        if diagnostics.get("plan_unchanged_without_intent") is True:
            unknowns.append("编译计划未显式承载草图约束/尺寸（原始设计意图未在计划中验证）。")
        unknowns.append("未提供源端驱动公式证据时，尺寸联动关系标记为未验证。")
    else:
        desc = f"仅分析文档（无可执行特征图）：存在 {len(gaps)} 个阻断缺口。"
        unknowns.append("因存在阻断缺口，ir.graph 已置空，不可直接提交重建。")

    return {
        "description": desc,
        "steps": steps,
        "unknowns": unknowns,
        "generated_from": "structured_fields",
    }


def _build_single_part_doc(
    raw_ir_source: dict[str, Any],
    *,
    doc_key: str,
    detail: str,
    schema_version: str,
    source_sha256: str | None,
    allow_approximated: bool,
    include_design_intent: bool,
    sketch_mode: str | None,
    require_intent: bool,
) -> tuple[dict[str, Any], bool, bool]:
    """Return ``(doc_entry, is_executable, intent_satisfied)``."""
    raw = raw_ir_source.get("ir_source", raw_ir_source) if isinstance(raw_ir_source, dict) else {}
    exported = normalize_creo_ir_source(
        raw,
        source_sha256=source_sha256,
        allow_approximated=allow_approximated,
        schema_version=schema_version,
        include_design_intent=include_design_intent,
        sketch_mode=sketch_mode,
    )
    export_gaps = list(exported.gaps)
    preflight_errors: list[dict[str, Any]] = []
    preflight_gaps: list[dict[str, Any]] = []
    preflight_warnings: list[dict[str, Any]] = list(exported.warnings)
    plan_unchanged: bool | None = None

    if not export_gaps:
        rep = validate_profile(exported.graph)
        preflight_errors.extend(rep.errors)
        preflight_gaps.extend(rep.gaps)
        preflight_warnings.extend(rep.warnings)
        if not rep.errors and not rep.gaps:
            try:
                compile_sw_graph(exported.graph)
                plan_unchanged = _check_plan_unchanged_without_intent(exported.graph)
            except CrossCADCompilationError as exc:
                preflight_errors.extend(exc.errors)
                preflight_gaps.extend(exc.gaps)
                preflight_warnings.extend(exc.warnings)

    all_gaps = export_gaps + preflight_gaps
    intent_satisfied = True
    if require_intent and plan_unchanged is True:
        intent_satisfied = False
        all_gaps.append(
            {
                "node_id": None,
                "code": "INTENT_NOT_PRESERVED",
                "stage": "preflight",
                "message": (
                    "require_intent=true was requested, but removing sketch constraints/dimensions "
                    "left the compiled native plan unchanged."
                ),
                "hint": "Disable require_intent for geometry-only rebuild or use explicit constraint lowering.",
            }
        )

    blocked = bool(all_gaps or preflight_errors)
    partial_nodes = (
        [
            {"id": n.get("id"), "type": n.get("type")}
            for n in (exported.graph.get("nodes") or [])
            if isinstance(n, dict)
        ]
        if blocked
        else []
    )
    final_graph = None if blocked else exported.graph
    parameters = _extract_parameters(exported.graph, exported.baseline)
    dependencies = _extract_dependencies(exported.graph)

    doc_entry: dict[str, Any] = {
        "kind": "part",
        "parameters": parameters,
        "feature_map": exported.feature_map,
        "dependencies": dependencies,
        "diagnostics": {
            "gaps": all_gaps,
            "errors": preflight_errors,
            "warnings": preflight_warnings,
            "omitted_features": exported.omitted_features,
            "partial_nodes": partial_nodes,
            "approximation_used": exported.approximated,
            "intent_accounting": exported.intent_accounting,
            "plan_unchanged_without_intent": plan_unchanged,
        },
        "ir": {"graph": final_graph},
        "baseline": exported.baseline,
        "checks": [],
    }
    doc_entry["summary"] = _build_deterministic_summary(doc_entry)
    if detail == "forensic":
        doc_entry["evidence"] = {"source_snapshot": _sanitize_snapshot(raw)}
    return doc_entry, (not blocked), intent_satisfied


def _detect_doc_cycles(docs: dict[str, Any], root_key: str) -> list[str] | None:
    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(k: str, stack: list[str]) -> list[str] | None:
        if k in visiting:
            idx = stack.index(k)
            return stack[idx:] + [k]
        if k in visited or k not in docs:
            return None
        visiting.add(k)
        stack.append(k)
        g = ((docs[k].get("ir") or {}).get("graph")) or {}
        for n in g.get("nodes") or []:
            if isinstance(n, dict) and n.get("type") == "component":
                src = n.get("source")
                child_key = src.get("doc_key") if isinstance(src, dict) else None
                if isinstance(child_key, str):
                    cyc = dfs(child_key, stack)
                    if cyc is not None:
                        return cyc
        stack.pop()
        visiting.remove(k)
        visited.add(k)
        return None

    return dfs(root_key, [])


def build_creo_analysis_doc(
    raw_ir_source: dict[str, Any],
    *,
    doc_key: str | None = None,
    detail: str = "standard",
    schema_version: str = "crosscad-ir/1.1",
    source_sha256: str | None = None,
    mcp_version: str | None = None,
    allow_approximated: bool = False,
    include_design_intent: bool = True,
    sketch_mode: str | None = None,
    require_intent: bool = False,
    child_sources: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a validated single-file ``creo-analysis/1`` document from ``export_ir_source``."""
    if detail not in ALLOWED_DETAILS:
        raise ValueError(
            f"Unsupported detail {detail!r}; expected one of {sorted(ALLOWED_DETAILS)}"
        )
    raw = raw_ir_source.get("ir_source", raw_ir_source) if isinstance(raw_ir_source, dict) else {}
    if not isinstance(raw, dict):
        raise ValueError("raw_ir_source must be a JSON object")

    if mcp_version is None:
        try:
            import version as _ver

            mcp_version = str(getattr(_ver, "VERSION", "unknown"))
        except Exception:
            mcp_version = "unknown"

    root_key = _safe_doc_key(doc_key or raw.get("source_model_name"), "part_root")
    snapshot_digest = canonical_payload_sha256(_sanitize_snapshot(raw))
    documents: dict[str, Any] = {}
    overall_ok = True
    overall_intent_ok = True

    if raw.get("model_type") == "assembly":
        exported_asm = normalize_creo_ir_source(
            raw,
            source_sha256=source_sha256,
            allow_approximated=allow_approximated,
            schema_version=schema_version,
            include_design_intent=include_design_intent,
            sketch_mode=sketch_mode,
        )
        asm_gaps = list(exported_asm.gaps)
        child_map = child_sources or {}
        # Deduplicate identical child definitions by canonical snapshot hash
        hash_to_doc_key: dict[str, str] = {}
        name_to_doc_key: dict[str, str] = {}

        name_to_doc_key_lower: dict[str, str] = {}
        for raw_name, child_raw in sorted(child_map.items()):
            c_unwrapped = (
                child_raw.get("ir_source", child_raw) if isinstance(child_raw, dict) else {}
            )
            c_hash = canonical_payload_sha256(_sanitize_snapshot(c_unwrapped))
            if c_hash in hash_to_doc_key:
                name_to_doc_key[raw_name] = hash_to_doc_key[c_hash]
                name_to_doc_key_lower[raw_name.lower()] = hash_to_doc_key[c_hash]
                continue
            c_key = _safe_doc_key(raw_name, f"child_{len(hash_to_doc_key) + 1}")
            suffix = 1
            while c_key in documents or c_key == root_key:
                suffix += 1
                c_key = f"{_safe_doc_key(raw_name, 'child')}_{suffix}"
            child_entry, c_ok, c_intent_ok = _build_single_part_doc(
                c_unwrapped,
                doc_key=c_key,
                detail=detail,
                schema_version=schema_version,
                source_sha256=None,
                allow_approximated=allow_approximated,
                include_design_intent=include_design_intent,
                sketch_mode=sketch_mode,
                require_intent=require_intent,
            )
            documents[c_key] = child_entry
            hash_to_doc_key[c_hash] = c_key
            name_to_doc_key[raw_name] = c_key
            name_to_doc_key_lower[raw_name.lower()] = c_key
            if not c_ok:
                overall_ok = False
                asm_gaps.append(
                    {
                        "node_id": None,
                        "code": "CHILD_DOCUMENT_BLOCKED",
                        "stage": "assembly_closure",
                        "message": f"Child document '{c_key}' failed completeness/preflight checks.",
                        "hint": f"Inspect payload.documents.{c_key}.diagnostics.gaps.",
                    }
                )
            if not c_intent_ok:
                overall_intent_ok = False

        asm_graph = copy.deepcopy(exported_asm.graph)
        for n in asm_graph.get("nodes") or []:
            if not isinstance(n, dict) or n.get("type") != "component":
                continue
            src = n.get("source")
            if not isinstance(src, dict):
                continue
            raw_path = str(src.get("path") or src.get("doc_key") or "")
            stem = raw_path.replace("\\", "/").rsplit("/", 1)[-1]
            for ext in (".SLDPRT", ".sldprt", ".prt", ".SLDASM", ".sldasm", ".asm"):
                if stem.endswith(ext):
                    stem = stem[: -len(ext)]
                    break
            matched_key = (
                name_to_doc_key.get(raw_path)
                or name_to_doc_key.get(stem)
                or name_to_doc_key_lower.get(raw_path.lower())
                or name_to_doc_key_lower.get(stem.lower())
                or (raw_path if raw_path in documents else None)
                or (stem if stem in documents else None)
            )
            if matched_key is None:
                asm_gaps.append(
                    {
                        "node_id": n.get("id"),
                        "code": "MISSING_CHILD_DOCUMENT",
                        "stage": "assembly_closure",
                        "message": f"Component '{n.get('id')}' references missing child '{raw_path}'.",
                        "hint": "Embed all active child definitions under payload.documents via child_sources.",
                    }
                )
                continue
            n["source"] = {"doc_key": matched_key}

        # Check DAG cycles after rewriting
        tmp_asm_entry: dict[str, Any] = {
            "kind": "assembly",
            "parameters": [],
            "feature_map": [],
            "dependencies": [],
            "diagnostics": {
                "gaps": asm_gaps,
                "errors": [],
                "warnings": list(exported_asm.warnings),
                "omitted_features": exported_asm.omitted_features,
                "partial_nodes": [],
                "approximation_used": False,
                "intent_accounting": [],
                "plan_unchanged_without_intent": None,
            },
            "ir": {"graph": asm_graph},
            "baseline": exported_asm.baseline,
            "checks": [],
        }
        documents[root_key] = tmp_asm_entry
        cycle = _detect_doc_cycles(documents, root_key)
        if cycle is not None:
            asm_gaps.append(
                {
                    "node_id": None,
                    "code": "ASSEMBLY_CYCLE_DETECTED",
                    "stage": "assembly_closure",
                    "message": f"Cyclic assembly dependency detected: {' -> '.join(cycle)}.",
                    "hint": "Break the cycle before exporting.",
                }
            )
        if asm_gaps:
            overall_ok = False
            tmp_asm_entry["diagnostics"]["partial_nodes"] = [
                {"id": n.get("id"), "type": n.get("type")}
                for n in (asm_graph.get("nodes") or [])
                if isinstance(n, dict)
            ]
            tmp_asm_entry["ir"]["graph"] = None
        tmp_asm_entry["summary"] = _build_deterministic_summary(tmp_asm_entry)
        if detail == "forensic":
            tmp_asm_entry["evidence"] = {"source_snapshot": _sanitize_snapshot(raw)}
    else:
        part_entry, p_ok, p_intent_ok = _build_single_part_doc(
            raw,
            doc_key=root_key,
            detail=detail,
            schema_version=schema_version,
            source_sha256=source_sha256,
            allow_approximated=allow_approximated,
            include_design_intent=include_design_intent,
            sketch_mode=sketch_mode,
            require_intent=require_intent,
        )
        documents[root_key] = part_entry
        overall_ok = p_ok
        overall_intent_ok = p_intent_ok

    payload: dict[str, Any] = {
        "root": root_key,
        "requirements": {
            "units": "meters",
            "graph_schema": schema_version,
            "require_intent": require_intent,
            "allow_approximation": allow_approximated,
        },
        "documents": documents,
    }
    return {
        "schema_version": CREO_ANALYSIS_SCHEMA_VERSION,
        "detail": detail,
        "source": {
            "cad": "creo",
            "creo_release_numeric": raw.get("creo_release_numeric"),
            "exporter_version": str(raw.get("exporter_version") or "unknown"),
            "mcp_version": mcp_version,
            "model_file_sha256": source_sha256,
            "snapshot_source": "saved_file" if source_sha256 else "in_memory_read_only",
            "snapshot_sha256": snapshot_digest,
        },
        "status": {
            "export": "exported" if overall_ok else "gap_blocked",
            "delivery": "ready_for_target_check" if overall_ok else "analysis_only",
            "source_completeness": "complete" if overall_ok else "incomplete",
            "design_intent": ("unverified" if overall_intent_ok else "not_preserved_in_plan"),
            "native_rebuild": "not_run",
        },
        "integrity": {
            "algorithm": "sha256",
            "canonicalization": "utf8-sorted-keys-compact",
            "payload_sha256": canonical_payload_sha256(payload),
        },
        "payload": payload,
    }


def validate_creo_analysis_doc(doc: Any, *, run_compile_preflight: bool = True) -> dict[str, Any]:
    """Validate a ``creo-analysis/1`` document offline with zero Creo calls."""
    errors: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    if not isinstance(doc, dict):
        return {
            "ok": False,
            "status": "failed",
            "errors": [{"code": "INVALID_DOCUMENT", "message": "Document must be a JSON object."}],
            "gaps": [],
            "warnings": [],
            "native_called": False,
        }
    if doc.get("schema_version") != CREO_ANALYSIS_SCHEMA_VERSION:
        errors.append(
            {
                "code": "UNSUPPORTED_SCHEMA_VERSION",
                "message": (
                    f"Expected schema_version={CREO_ANALYSIS_SCHEMA_VERSION!r}, "
                    f"got {doc.get('schema_version')!r}."
                ),
            }
        )
    mixed = sorted(k for k in FORBIDDEN_MIXED_TOP_KEYS if k in doc)
    if mixed:
        errors.append(
            {
                "code": "MIXED_ENVELOPE_FORMAT",
                "message": (
                    f"creo-analysis/1 forbids mixed legacy top-level keys: {mixed}. "
                    "Keep executable IR exclusively at payload.documents[key].ir.graph."
                ),
            }
        )

    payload = doc.get("payload")
    integrity = doc.get("integrity")
    if not isinstance(payload, dict):
        errors.append({"code": "MISSING_PAYLOAD", "message": "Missing object field 'payload'."})
        return {
            "ok": False,
            "status": "failed",
            "errors": errors,
            "gaps": gaps,
            "warnings": warnings,
            "native_called": False,
        }
    expected_sha = integrity.get("payload_sha256") if isinstance(integrity, dict) else None
    if not isinstance(expected_sha, str) or not expected_sha:
        errors.append(
            {
                "code": "MISSING_INTEGRITY_HASH",
                "message": "Missing integrity.payload_sha256.",
            }
        )
    else:
        actual_sha = canonical_payload_sha256(payload)
        if actual_sha != expected_sha:
            errors.append(
                {
                    "code": "INTEGRITY_MISMATCH",
                    "message": (
                        f"payload_sha256 mismatch: expected {expected_sha}, computed {actual_sha}."
                    ),
                }
            )

    root_key = payload.get("root")
    docs = payload.get("documents")
    reqs = payload.get("requirements") or {}
    if not isinstance(docs, dict) or not isinstance(root_key, str) or root_key not in docs:
        errors.append(
            {
                "code": "MISSING_ROOT_DOCUMENT",
                "message": f"payload.root ({root_key!r}) not found in payload.documents.",
            }
        )
        return {
            "ok": False,
            "status": "failed",
            "errors": errors,
            "gaps": gaps,
            "warnings": warnings,
            "native_called": False,
        }

    root_doc = docs[root_key]
    if not isinstance(root_doc, dict):
        errors.append(
            {"code": "INVALID_ROOT_DOCUMENT", "message": "Root document must be an object."}
        )
    else:
        root_graph = (
            (root_doc.get("ir") or {}).get("graph")
            if isinstance(root_doc.get("ir"), dict)
            else None
        )
        if root_graph is None:
            doc_gaps = (root_doc.get("diagnostics") or {}).get("gaps") or []
            gaps.append(
                {
                    "code": "ANALYSIS_ONLY_NO_GRAPH",
                    "message": (
                        f"Root document '{root_key}' has ir.graph=null "
                        f"({len(doc_gaps)} embedded gap(s)); cannot execute."
                    ),
                }
            )
            gaps.extend(doc_gaps)
        else:
            if root_doc.get("kind") == "assembly":
                cycle = _detect_doc_cycles(docs, root_key)
                if cycle is not None:
                    errors.append(
                        {
                            "code": "ASSEMBLY_CYCLE_DETECTED",
                            "message": f"Cyclic assembly dependency: {' -> '.join(cycle)}.",
                        }
                    )
                else:
                    visited_asm: set[str] = set()

                    def _check_asm_closure(asm_key: str) -> None:
                        if asm_key in visited_asm:
                            return
                        visited_asm.add(asm_key)
                        asm_entry = docs.get(asm_key)
                        if not isinstance(asm_entry, dict):
                            return
                        asm_g = (
                            (asm_entry.get("ir") or {}).get("graph")
                            if isinstance(asm_entry.get("ir"), dict)
                            else None
                        )
                        if not isinstance(asm_g, dict):
                            return
                        for n in asm_g.get("nodes") or []:
                            if not isinstance(n, dict) or n.get("type") != "component":
                                continue
                            src = n.get("source")
                            ck = src.get("doc_key") if isinstance(src, dict) else None
                            if not isinstance(ck, str) or ck not in docs:
                                gaps.append(
                                    {
                                        "doc_key": asm_key,
                                        "node_id": n.get("id"),
                                        "code": "MISSING_CHILD_DOCUMENT",
                                        "message": f"Component '{n.get('id')}' in '{asm_key}' references missing doc_key {ck!r}.",
                                    }
                                )
                            else:
                                child_entry = docs[ck]
                                child_g = (
                                    (child_entry.get("ir") or {}).get("graph")
                                    if isinstance(child_entry, dict)
                                    and isinstance(child_entry.get("ir"), dict)
                                    else None
                                )
                                if child_g is None:
                                    gaps.append(
                                        {
                                            "doc_key": asm_key,
                                            "node_id": n.get("id"),
                                            "code": "CHILD_DOCUMENT_BLOCKED",
                                            "message": f"Child document '{ck}' referenced by '{asm_key}' has ir.graph=null.",
                                        }
                                    )
                                elif child_entry.get("kind") == "assembly":
                                    _check_asm_closure(ck)

                    _check_asm_closure(root_key)
            elif run_compile_preflight and not errors:
                rep = validate_profile(root_graph)
                errors.extend(rep.errors)
                gaps.extend(rep.gaps)
                warnings.extend(rep.warnings)
                if not rep.errors and not rep.gaps:
                    try:
                        compile_sw_graph(root_graph)
                        if reqs.get("require_intent") is True:
                            unchanged = _check_plan_unchanged_without_intent(root_graph)
                            if unchanged is True:
                                gaps.append(
                                    {
                                        "code": "INTENT_NOT_PRESERVED",
                                        "message": "require_intent=true failed: compiled plan is unchanged without constraints/dimensions.",
                                    }
                                )
                    except CrossCADCompilationError as exc:
                        errors.extend(exc.errors)
                        gaps.extend(exc.gaps)
                        warnings.extend(exc.warnings)

    if errors:
        status = "failed"
    elif gaps:
        status = "analysis_only"
    else:
        status = "ready_to_build"

    return {
        "ok": status == "ready_to_build",
        "status": status,
        "root": root_key,
        "document_count": len(docs),
        "errors": errors,
        "gaps": gaps,
        "warnings": warnings,
        "native_called": False,
    }


def extract_graph_from_creo_analysis(doc: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate a ``creo-analysis/1`` envelope and return ``(root_graph, envelope_meta)``."""
    report = validate_creo_analysis_doc(doc, run_compile_preflight=False)
    if not report["ok"]:
        first = (report["errors"] or report["gaps"] or [{"code": "INVALID_ANALYSIS_DOC"}])[0]
        code = first.get("code", "INVALID_ANALYSIS_DOC")
        msg = first.get("message", "creo-analysis/1 validation failed")
        raise ValueError(f"{code}: {msg}")
    payload = doc["payload"]
    root_key = payload["root"]
    root_doc = payload["documents"][root_key]
    graph = root_doc["ir"]["graph"]
    src = doc.get("source") or {}
    meta = {
        "source_format": "creo_analysis_v1",
        "source_cad": str(src.get("cad") or "creo"),
        "analysis_root": root_key,
        "analysis_root_kind": root_doc.get("kind"),
        "analysis_detail": doc.get("detail"),
        "analysis_payload_sha256": (doc.get("integrity") or {}).get("payload_sha256"),
        "analysis_document_count": len(payload["documents"]),
        "baseline": root_doc.get("baseline"),
    }
    return graph, meta


def summarize_analysis_doc(
    doc: dict[str, Any], *, doc_key: str | None = None, node_id: str | None = None
) -> dict[str, Any]:
    """Deterministically summarize a ``creo-analysis/1`` document (whole, doc, or single node)."""
    payload = doc.get("payload") or {}
    docs = payload.get("documents") or {}
    target_key = doc_key or payload.get("root")
    if target_key not in docs:
        raise ValueError(f"Document key {target_key!r} not found; available={sorted(docs)}")
    entry = docs[target_key]
    summary = _build_deterministic_summary(entry)
    result: dict[str, Any] = {
        "schema_version": doc.get("schema_version"),
        "detail": doc.get("detail"),
        "root": payload.get("root"),
        "doc_key": target_key,
        "documents": sorted(docs.keys()),
        "status": doc.get("status"),
        "summary": summary,
        "parameters": entry.get("parameters") or [],
        "feature_count": len(entry.get("feature_map") or []),
        "gap_count": len((entry.get("diagnostics") or {}).get("gaps") or []),
    }
    if node_id is not None:
        graph = (entry.get("ir") or {}).get("graph") or {}
        node = next(
            (
                n
                for n in (graph.get("nodes") or [])
                if isinstance(n, dict) and n.get("id") == node_id
            ),
            None,
        )
        if node is None:
            raise ValueError(f"Node {node_id!r} not found in executable graph of {target_key!r}")
        result["node"] = node
        result["node_parameters"] = [
            p
            for p in (entry.get("parameters") or [])
            if isinstance(p, dict)
            and (
                str(p.get("binding") or "").startswith(f"/nodes/{node_id}/")
                or str(p.get("id") or "").startswith(f"{node_id}_")
            )
        ]
        result["node_feature_map"] = [
            fm
            for fm in (entry.get("feature_map") or [])
            if isinstance(fm, dict) and node_id in (fm.get("nodes") or [])
        ]
    return result


def verify_analysis_baseline(
    doc: dict[str, Any],
    measurement: dict[str, Any],
    *,
    doc_key: str | None = None,
    native_executed: bool = True,
    saved_reloaded: bool = True,
) -> dict[str, Any]:
    """Compare a target measurement against the baseline embedded inside ``creo-analysis/1``."""
    payload = doc.get("payload") or {}
    docs = payload.get("documents") or {}
    target_key = doc_key or payload.get("root")
    if target_key not in docs:
        raise ValueError(f"Document key {target_key!r} not found in payload.documents")
    entry = docs[target_key]
    baseline = entry.get("baseline")
    if not isinstance(baseline, dict) or not is_finite_number(baseline.get("volume_m3")):
        return {
            "status": "built_unverified" if native_executed else "analysis_only",
            "reason": "EMBEDDED_BASELINE_MISSING",
            "doc_key": target_key,
            "intent": "unverified",
            "topology": "unknown",
            "mates": "not_requested" if entry.get("kind") != "assembly" else "unverified",
        }
    if not saved_reloaded:
        return {
            "status": "built_unverified",
            "reason": "SAVED_RELOAD_NOT_VERIFIED",
            "doc_key": target_key,
            "intent": "unverified",
            "topology": "unknown",
            "mates": "not_requested" if entry.get("kind") != "assembly" else "unverified",
        }
    gb = creo_baseline_to_geometric(baseline)
    if isinstance(measurement, dict):
        inner = (
            measurement["result"]
            if (
                "mass_properties" not in measurement
                and "inspection" not in measurement
                and "inspection_summary" not in measurement
                and isinstance(measurement.get("result"), dict)
            )
            else measurement
        )
        if "mass_properties" in inner or "inspection" in inner or "inspection_summary" in inner:
            insp_block = (
                inner.get("inspection")
                if isinstance(inner.get("inspection"), dict) and inner.get("inspection")
                else (inner.get("inspection_summary") or {})
            )
            meas = extract_creo_measurement(
                inner.get("mass_properties") or {},
                insp_block,
            )
        else:
            meas = extract_creo_measurement(inner, inner)
    else:
        meas = measurement
    cmp_res = compare_against_baseline(
        gb, meas, native_executed=native_executed, saved_reloaded=saved_reloaded
    )
    verdict = cmp_res.get("verdict")
    status = (
        "geometry_verified"
        if verdict in ("strict_topology_pass", "geometry_equivalent")
        else "failed"
    )
    return {
        "status": status,
        "doc_key": target_key,
        "verdict": verdict,
        "intent": "unverified",
        "topology": "match" if verdict == "strict_topology_pass" else "different_or_unchecked",
        "mates": "not_requested" if entry.get("kind") != "assembly" else "unverified",
        "comparison": cmp_res,
    }


def _verify_gb_against_job_result(
    gb: GeometricBaseline | None,
    job_result: dict[str, Any],
    *,
    doc_key: str | None,
    kind: str = "part",
    compact: bool = True,
) -> dict[str, Any]:
    has_baseline = gb is not None and is_finite_number(gb.volume_m3)
    mates_state = "not_requested" if kind != "assembly" else "unverified"
    job_status = str(job_result.get("status") or "").lower()

    if job_status in ("queued", "running"):
        return {
            "status": "not_run",
            "reason": "JOB_NOT_TERMINAL",
            "doc_key": doc_key,
            "embedded_baseline_present": has_baseline,
            "intent": "unverified",
            "topology": "unknown",
            "mates": mates_state,
        }
    if job_status != "succeeded":
        return {
            "status": "failed",
            "reason": f"JOB_{(job_status or 'unknown').upper()}",
            "doc_key": doc_key,
            "embedded_baseline_present": has_baseline,
            "intent": "unverified",
            "topology": "unknown",
            "mates": mates_state,
        }

    inner = job_result.get("result") if isinstance(job_result.get("result"), dict) else job_result
    saved_reloaded = (
        inner.get("saved_file_reloaded_and_verified") is True
        or job_result.get("saved_file_reloaded_and_verified") is True
    )
    if not has_baseline or gb is None:
        return {
            "status": "built_unverified",
            "reason": "EMBEDDED_BASELINE_MISSING",
            "doc_key": doc_key,
            "embedded_baseline_present": False,
            "intent": "unverified",
            "topology": "unknown",
            "mates": mates_state,
        }
    if not saved_reloaded:
        return {
            "status": "built_unverified",
            "reason": "SAVED_RELOAD_NOT_VERIFIED",
            "doc_key": doc_key,
            "embedded_baseline_present": True,
            "intent": "unverified",
            "topology": "unknown",
            "mates": mates_state,
        }

    mp = inner.get("mass_properties") if isinstance(inner.get("mass_properties"), dict) else {}
    insp = (
        inner["inspection"]
        if isinstance(inner.get("inspection"), dict) and inner["inspection"]
        else (
            inner["inspection_summary"]
            if isinstance(inner.get("inspection_summary"), dict) and inner["inspection_summary"]
            else inner
        )
    )
    meas = extract_creo_measurement(mp, insp)
    cmp_res = compare_against_baseline(gb, meas, native_executed=True, saved_reloaded=True)
    metrics_dict = cmp_res.get("metrics") or {}
    metrics_summary = {k: v.get("status") for k, v in metrics_dict.items() if isinstance(v, dict)}
    verdict = cmp_res.get("verdict")
    out: dict[str, Any] = {
        "doc_key": doc_key,
        "embedded_baseline_present": True,
        "verdict": verdict,
        "intent": "unverified",
        "topology": (
            "match"
            if verdict == "strict_topology_pass"
            else (
                "unknown"
                if cmp_res.get("reason_code") == "METRIC_UNKNOWN"
                else "different_or_unchecked"
            )
        ),
        "mates": mates_state,
        "metrics_summary": metrics_summary,
    }
    vol_metric = metrics_dict.get("volume")
    if isinstance(vol_metric, dict) and is_finite_number(vol_metric.get("rel_error")):
        out["volume_rel_error"] = float(vol_metric["rel_error"])
    if verdict in ("strict_topology_pass", "geometry_equivalent"):
        out["status"] = "geometry_verified"
        out["reason"] = None
    elif cmp_res.get("reason_code") == "METRIC_UNKNOWN":
        explicit_fails = [k for k, st in metrics_summary.items() if st == "FAIL"]
        if explicit_fails:
            out["status"] = "failed"
            out["reason"] = "METRIC_OUT_OF_TOLERANCE"
            out["failed_metrics"] = explicit_fails
        else:
            out["status"] = "built_unverified"
            out["reason"] = "MEASUREMENT_INCOMPLETE"
            out["missing_metrics"] = list(cmp_res.get("unknown_metrics") or [])
            out["hint"] = (
                "Run creo_get_mass_properties + creo_inspect_model and verify via "
                "'python -m creo_mechdog.crosscad verify'."
            )
    else:
        out["status"] = "failed"
        out["reason"] = cmp_res.get("reason_code") or "METRIC_OUT_OF_TOLERANCE"
        out["failed_metrics"] = list(cmp_res.get("failed_metrics") or [])
    if not compact:
        out["comparison"] = cmp_res
    return out


def verify_embedded_baseline_from_job_result(
    analysis_meta: dict[str, Any],
    job_result: dict[str, Any],
    *,
    compact: bool = True,
) -> dict[str, Any]:
    """Verify an embedded ``creo-analysis/1`` baseline against a job receipt (offline).

    Never alters execution status; returns a six-state verdict dictionary safe to
    embed under ``ir_compilation["creo_analysis"]["baseline_verification"]``.
    """
    doc_key = analysis_meta.get("analysis_root")
    baseline = analysis_meta.get("baseline")
    gb = (
        creo_baseline_to_geometric(baseline)
        if isinstance(baseline, dict) and is_finite_number(baseline.get("volume_m3"))
        else None
    )
    kind = str(analysis_meta.get("analysis_root_kind") or "part")
    return _verify_gb_against_job_result(
        gb, job_result, doc_key=doc_key, kind=kind, compact=compact
    )


def verify_sw_analysis_job_result(
    raw_analysis_doc: dict[str, Any],
    job_result: dict[str, Any],
    *,
    compact: bool = True,
) -> dict[str, Any] | None:
    """Verify a SolidWorks ``.analysis.json`` baseline against a Creo job receipt.

    Returns ``None`` when ``raw_analysis_doc`` carries no usable volume baseline.
    """
    if not isinstance(raw_analysis_doc, dict):
        return None
    try:
        gb = extract_sw_baseline(raw_analysis_doc)
    except Exception:
        return None
    if gb is None or not is_finite_number(gb.volume_m3):
        return None
    doc_key = gb.source_filename or raw_analysis_doc.get("model_name")
    return _verify_gb_against_job_result(
        gb, job_result, doc_key=doc_key, kind="part", compact=compact
    )


def _annotate_doc_issues(issues: list[dict[str, Any]], doc_key: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in issues:
        if isinstance(item, dict):
            entry = dict(item)
            entry.setdefault("doc_key", doc_key)
            out.append(entry)
        else:
            out.append({"doc_key": doc_key, "message": str(item)})
    return out


def _normalize_part_registry(
    part_registry: Mapping[str, Any] | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    normalized: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    if part_registry is None:
        return normalized, errors
    if not isinstance(part_registry, Mapping):
        errors.append(
            {
                "code": "INVALID_PART_REGISTRY",
                "message": "part_registry must be a mapping from doc_key to model_id or dict.",
            }
        )
        return normalized, errors
    for key, val in part_registry.items():
        if not isinstance(key, str) or not key:
            errors.append(
                {
                    "code": "INVALID_PART_REGISTRY_KEY",
                    "message": f"Invalid registry key {key!r}; expected non-empty string.",
                }
            )
            continue
        if isinstance(val, str):
            mid = val
            entry: dict[str, Any] = {"model_id": mid}
        elif isinstance(val, Mapping):
            mid = val.get("model_id")
            entry = dict(val)
        else:
            errors.append(
                {
                    "code": "INVALID_MODEL_ID",
                    "doc_key": key,
                    "message": f"Registry entry for {key!r} must be a 32-hex model_id string or mapping.",
                }
            )
            continue
        if not isinstance(mid, str) or not MODEL_ID_RE.match(mid):
            errors.append(
                {
                    "code": "INVALID_MODEL_ID",
                    "doc_key": key,
                    "message": f"Registered model_id {mid!r} for {key!r} must be 32-char lowercase hex.",
                }
            )
            continue
        normalized[key] = entry
    return normalized, errors


def plan_creo_analysis_assembly_build(
    doc: Any,
    *,
    part_registry: Mapping[str, Any] | None = None,
    allow_placeholder_ids: bool = True,
    source_cad: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic offline staged assembly build plan from ``creo-analysis/1``.

    Validates the single-file envelope, topologically sorts reachable documents
    (leaf parts -> nested subassemblies -> root assembly), compiles every part
    and assembly graph via ``compile_sw_graph`` / ``compile_assembly_fixed``,
    and emits a reopen + baseline verification checklist. Zero Creo calls.
    """
    val = validate_creo_analysis_doc(doc, run_compile_preflight=True)
    if not val["ok"]:
        return {
            "ok": False,
            "status": "rejected",
            "error_code": (
                (val["errors"][0].get("code") if val["errors"] else None)
                or (val["gaps"][0].get("code") if val["gaps"] else None)
                or "INVALID_ANALYSIS_DOC"
            ),
            "errors": val["errors"],
            "gaps": val["gaps"],
            "warnings": val["warnings"],
            "native_called": False,
        }

    payload = doc["payload"]
    root_key = payload["root"]
    docs = payload["documents"]
    root_doc = docs[root_key]
    if root_doc.get("kind") != "assembly":
        return {
            "ok": False,
            "status": "rejected",
            "error_code": "ROOT_NOT_ASSEMBLY",
            "errors": [
                {
                    "code": "ROOT_NOT_ASSEMBLY",
                    "doc_key": root_key,
                    "message": (
                        f"Root document '{root_key}' has kind={root_doc.get('kind')!r}; "
                        "plan-assembly requires an assembly root."
                    ),
                }
            ],
            "gaps": [],
            "warnings": val["warnings"],
            "native_called": False,
        }

    norm_registry, reg_errors = _normalize_part_registry(part_registry)
    if reg_errors:
        return {
            "ok": False,
            "status": "rejected",
            "error_code": reg_errors[0]["code"],
            "errors": reg_errors,
            "gaps": [],
            "warnings": val["warnings"],
            "native_called": False,
        }

    payload_sha256 = str((doc.get("integrity") or {}).get("payload_sha256") or "")
    eff_source_cad = (
        source_cad
        if source_cad is not None
        else str((doc.get("source") or {}).get("cad") or "creo")
    )

    visited: set[str] = set()
    build_order: list[str] = []
    deps_by_doc: dict[str, list[str]] = {}
    depth_by_doc: dict[str, int] = {}
    instance_counts: dict[str, int] = {root_key: 1}

    def _visit(key: str) -> None:
        if key in visited:
            return
        visited.add(key)
        entry = docs[key]
        graph = (entry.get("ir") or {}).get("graph") or {}
        deps: list[str] = []
        if entry.get("kind") == "assembly":
            for node in graph.get("nodes") or []:
                if not isinstance(node, dict) or node.get("type") != "component":
                    continue
                src = node.get("source")
                ck = src.get("doc_key") if isinstance(src, dict) else None
                if not isinstance(ck, str) or ck not in docs:
                    continue
                instance_counts[ck] = instance_counts.get(ck, 0) + 1
                if ck not in deps:
                    deps.append(ck)
                _visit(ck)
        deps_by_doc[key] = deps
        depth_by_doc[key] = 0 if not deps else (1 + max(depth_by_doc[d] for d in deps))
        build_order.append(key)

    _visit(root_key)
    unreferenced_documents = sorted(k for k in docs if k not in visited)

    resolved_ids: dict[str, str] = {}
    id_sources: dict[str, str] = {}
    placeholder_registry: dict[str, str] = {}
    for dk in build_order:
        if dk in norm_registry:
            resolved_ids[dk] = str(norm_registry[dk]["model_id"])
            id_sources[dk] = "registry"
        elif allow_placeholder_ids:
            placeholder_id = hashlib.sha256(
                f"creo-analysis-placeholder:{payload_sha256}:{dk}".encode("utf-8")
            ).hexdigest()[:32]
            resolved_ids[dk] = placeholder_id
            id_sources[dk] = "placeholder"
            placeholder_registry[dk] = placeholder_id

    steps: list[dict[str, Any]] = []
    checklist: list[dict[str, Any]] = []
    all_warnings: list[dict[str, Any]] = list(val["warnings"])
    part_def_count = 0
    subasm_def_count = 0
    total_instances = 0
    total_deferred_mates = 0

    for idx, dk in enumerate(build_order):
        entry = docs[dk]
        graph = (entry.get("ir") or {}).get("graph") or {}
        baseline = entry.get("baseline")
        has_baseline = isinstance(baseline, dict) and is_finite_number(baseline.get("volume_m3"))
        is_asm = entry.get("kind") == "assembly"

        if not is_asm:
            part_def_count += 1
            try:
                compiled_part = compile_sw_graph(
                    graph, allow_external_refs=False, source_cad=eff_source_cad
                )
            except CrossCADCompilationError as exc:
                return {
                    "ok": False,
                    "status": "rejected",
                    "error_code": exc.code,
                    "failed_doc_key": dk,
                    "errors": _annotate_doc_issues(exc.errors, dk),
                    "gaps": _annotate_doc_issues(exc.gaps, dk),
                    "warnings": all_warnings + _annotate_doc_issues(exc.warnings, dk),
                    "native_called": False,
                }
            part_warnings = _annotate_doc_issues(compiled_part.warnings, dk)
            all_warnings.extend(part_warnings)
            step_model_id = resolved_ids.get(dk)
            step_id_source = id_sources.get(dk, "missing")
            verify_checks = ["saved_file_reloaded_and_verified"]
            if has_baseline:
                verify_checks.append("embedded_baseline_verify")
            step: dict[str, Any] = {
                "step_index": idx,
                "doc_key": dk,
                "kind": "part",
                "model_type": compiled_part.model_type,
                "template_name": compiled_part.template_name,
                "depth": depth_by_doc[dk],
                "dependencies": [],
                "instance_count": instance_counts.get(dk, 0),
                "model_id": step_model_id,
                "model_id_source": step_id_source,
                "stage_count": len(compiled_part.stages),
                "operation_count": len(compiled_part.operations),
                "stages": compiled_part.stages,
                "node_to_labels": compiled_part.node_to_labels,
                "embedded_baseline_present": has_baseline,
                "warnings": part_warnings,
                "verify_after_build": verify_checks,
            }
            steps.append(step)
            checklist.append(
                {
                    "step_index": idx,
                    "doc_key": dk,
                    "kind": "part",
                    "model_id": step_model_id,
                    "model_id_source": step_id_source,
                    "embedded_baseline_present": has_baseline,
                    "required_checks": verify_checks,
                    "status_target": "geometry_verified" if has_baseline else "built_unverified",
                }
            )
            continue

        # Assembly document (subassembly or root)
        if dk != root_key:
            subasm_def_count += 1
        sub_registry: dict[str, dict[str, Any]] = {}
        for child_key in deps_by_doc[dk]:
            if child_key in norm_registry:
                sub_registry[child_key] = dict(norm_registry[child_key])
            elif allow_placeholder_ids and child_key in resolved_ids:
                sub_registry[child_key] = {"model_id": resolved_ids[child_key]}

        try:
            compiled_asm = compile_assembly_fixed(graph, sub_registry)
        except AssemblyCompilationError as exc:
            return {
                "ok": False,
                "status": "rejected",
                "error_code": exc.code,
                "failed_doc_key": dk,
                "errors": _annotate_doc_issues(exc.errors, dk),
                "gaps": _annotate_doc_issues(exc.gaps, dk),
                "warnings": all_warnings,
                "native_called": False,
            }

        asm_warnings = _annotate_doc_issues(compiled_asm.warnings, dk)
        all_warnings.extend(asm_warnings)
        enriched_components = [
            {
                **item,
                "source_doc_key": item["part_key"],
                "model_id_source": id_sources.get(item["part_key"], "missing"),
            }
            for item in compiled_asm.component_plan
        ]
        total_instances += len(enriched_components)
        total_deferred_mates += len(compiled_asm.deferred_mates)
        step_model_id = resolved_ids.get(dk)
        step_id_source = id_sources.get(dk, "missing")
        verify_checks = ["saved_file_reloaded_and_verified", "assembly_pose_and_instance_count"]
        if has_baseline:
            verify_checks.append("embedded_baseline_verify")
        asm_step: dict[str, Any] = {
            "step_index": idx,
            "doc_key": dk,
            "kind": "assembly",
            "model_type": "assembly",
            "is_root": dk == root_key,
            "depth": depth_by_doc[dk],
            "dependencies": list(deps_by_doc[dk]),
            "instance_count": instance_counts.get(dk, 0),
            "model_id": step_model_id,
            "model_id_source": step_id_source,
            "operation_count": len(compiled_asm.operations),
            "operations": compiled_asm.operations,
            "component_plan": enriched_components,
            "deferred_mates": compiled_asm.deferred_mates,
            "embedded_baseline_present": has_baseline,
            "warnings": asm_warnings,
            "verify_after_build": verify_checks,
        }
        steps.append(asm_step)
        checklist.append(
            {
                "step_index": idx,
                "doc_key": dk,
                "kind": "assembly",
                "is_root": dk == root_key,
                "model_id": step_model_id,
                "model_id_source": step_id_source,
                "embedded_baseline_present": has_baseline,
                "required_checks": verify_checks,
                "status_target": "geometry_verified" if has_baseline else "built_unverified",
            }
        )

    uses_placeholder_ids = bool(placeholder_registry)
    return {
        "ok": True,
        "status": "planned",
        "native_called": False,
        "schema_version": CREO_ANALYSIS_SCHEMA_VERSION,
        "root": root_key,
        "payload_sha256": payload_sha256,
        "build_order": build_order,
        "counts": {
            "definition_count": len(build_order),
            "part_definition_count": part_def_count,
            "subassembly_definition_count": subasm_def_count,
            "total_component_instances": total_instances,
            "total_deferred_mates": total_deferred_mates,
        },
        "uses_placeholder_ids": uses_placeholder_ids,
        "ready_for_direct_native_submit": not uses_placeholder_ids,
        "placeholder_registry": placeholder_registry,
        "steps": steps,
        "unreferenced_documents": unreferenced_documents,
        "reopen_verification_checklist": checklist,
        "errors": [],
        "gaps": [],
        "warnings": all_warnings,
    }
