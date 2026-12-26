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
from typing import Any

from creo_mechdog.crosscad.baseline import (
    compare_against_baseline,
    extract_creo_measurement,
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
                for n in root_graph.get("nodes") or []:
                    if isinstance(n, dict) and n.get("type") == "component":
                        src = n.get("source")
                        ck = src.get("doc_key") if isinstance(src, dict) else None
                        if not isinstance(ck, str) or ck not in docs:
                            gaps.append(
                                {
                                    "node_id": n.get("id"),
                                    "code": "MISSING_CHILD_DOCUMENT",
                                    "message": f"Component '{n.get('id')}' references missing doc_key {ck!r}.",
                                }
                            )
                        elif ((docs[ck].get("ir") or {}).get("graph")) is None:
                            gaps.append(
                                {
                                    "node_id": n.get("id"),
                                    "code": "CHILD_DOCUMENT_BLOCKED",
                                    "message": f"Child document '{ck}' has ir.graph=null.",
                                }
                            )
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
    if "mass_properties" in measurement or "inspection" in measurement:
        meas = extract_creo_measurement(
            measurement.get("mass_properties") or {},
            measurement.get("inspection") or {},
        )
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
