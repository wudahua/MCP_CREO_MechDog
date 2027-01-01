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
from creo_mechdog.crosscad.profile import (
    ALLOWED_SCHEMA_VERSIONS,
    MAX_IR_FILE_BYTES,
    validate_profile,
)
from creo_mechdog.crosscad.units import is_finite_number, is_vec3

CREO_ANALYSIS_SCHEMA_VERSION = "creo-analysis/1"
VERIFICATION_REPORT_SCHEMA_VERSION = "creo-verification-report/1"
FORBIDDEN_MIXED_TOP_KEYS = frozenset({"nodes", "ir", "out2_recipe", "artifact"})
ALLOWED_DETAILS = frozenset({"standard", "forensic"})
_SANITIZED_SNAPSHOT_KEYS = frozenset({"path", "resolved_path", "file_path", "source_path"})
_SURFACE_PRODUCER_TYPES = frozenset(
    {
        "surface_fill",
        "surface_planar",
        "surface_revolve",
        "surface_sweep",
        "surface_extrude",
        "surface_loft",
        "surface_offset",
        "knit_surface",
        "trim_surface",
    }
)
_SOLID_PRODUCER_TYPES = frozenset(
    {"extrude", "revolve", "box", "sweep", "loft", "sheet_metal", "hole"}
)
_PRO_SRF_PLANE = 34
_PRO_SRF_CYL = 36


def check_analysis_size_budget(doc: Any, *, max_bytes: int = MAX_IR_FILE_BYTES) -> dict[str, Any]:
    """Compute exact UTF-8 byte size of a ``creo-analysis/1`` doc and per-document breakdown."""
    total_text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    total_bytes = len(total_text.encode("utf-8"))
    per_doc: dict[str, int] = {}
    if isinstance(doc, dict) and isinstance(doc.get("payload"), dict):
        docs = doc["payload"].get("documents")
        if isinstance(docs, dict):
            for dk, entry in docs.items():
                entry_text = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
                per_doc[str(dk)] = len(entry_text.encode("utf-8"))
    sorted_per_doc = dict(sorted(per_doc.items(), key=lambda kv: (-kv[1], kv[0])))
    return {
        "total_bytes": total_bytes,
        "limit_bytes": max_bytes,
        "within_limit": total_bytes <= max_bytes,
        "per_document_bytes": sorted_per_doc,
    }


def _vec3_cross(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _vec3_norm(a: list[float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _vec3_normalize(a: list[float]) -> list[float] | None:
    n = _vec3_norm(a)
    if n <= 1e-12:
        return None
    return [a[0] / n, a[1] / n, a[2] / n]


def _frame_normal(frame: Mapping[str, Any] | None) -> list[float] | None:
    if not isinstance(frame, Mapping):
        return None
    xd = frame.get("xdir")
    yd = frame.get("ydir")
    if not (is_vec3(xd) and is_vec3(yd)):
        return None
    return _vec3_normalize(_vec3_cross([float(v) for v in xd], [float(v) for v in yd]))


def _infer_doc_geometry_kind(entry: Mapping[str, Any]) -> str:
    """Classify a document entry as ``'assembly'``, ``'surface'``, or ``'part'``."""
    if entry.get("kind") == "assembly":
        return "assembly"
    if entry.get("geometry_kind") in ("assembly", "surface", "part"):
        return str(entry["geometry_kind"])
    graph = (entry.get("ir") or {}).get("graph") if isinstance(entry.get("ir"), Mapping) else None
    if isinstance(graph, Mapping):
        nodes = graph.get("nodes") or []
        has_surf = any(
            isinstance(n, Mapping) and n.get("type") in _SURFACE_PRODUCER_TYPES for n in nodes
        )
        has_solid = any(
            isinstance(n, Mapping) and n.get("type") in _SOLID_PRODUCER_TYPES for n in nodes
        )
        if has_surf and not has_solid:
            return "surface"
    baseline = entry.get("baseline")
    if isinstance(baseline, Mapping):
        area = baseline.get("surface_area_m2")
        vol = baseline.get("volume_m3")
        if is_finite_number(area) and float(area) > 0.0 and (vol is None or float(vol) <= 0.0):
            return "surface"
    return "part"


def _source_feat_id_map(feature_map: list[dict[str, Any]] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for entry in feature_map or []:
        if not isinstance(entry, Mapping):
            continue
        sid = entry.get("source_id")
        for nid in entry.get("nodes") or []:
            if isinstance(nid, str) and nid and nid not in out:
                out[nid] = sid
    return out


def _escape_json_pointer_token(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _unescape_json_pointer_token(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def resolve_graph_parameter_pointer(
    graph: dict[str, Any] | None,
    binding: str | None,
    *,
    expected_node_id: str | None = None,
    expected_semantic: str | None = None,
    expected_entity_id: str | None = None,
) -> dict[str, Any]:
    """Resolve an RFC 6901 JSON Pointer rooted at ``ir.graph`` (strictly fail-closed).

    Canonical form: ``/nodes/<int_index>/<field>[...]``.
    Legacy form: ``/nodes/<node_id>/<field>[...]`` is resolved ONLY when ``node_id``
    matches a unique node in ``graph["nodes"]`` (marks ``legacy_pointer_resolved=True``).
    """
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        return {"ok": False, "code": "GRAPH_MISSING", "message": "Executable ir.graph is missing."}
    if not isinstance(binding, str) or not binding.startswith("/"):
        return {
            "ok": False,
            "code": "INVALID_JSON_POINTER",
            "message": f"Binding must be an RFC 6901 JSON Pointer starting with '/': {binding!r}.",
        }
    tokens = [_unescape_json_pointer_token(t) for t in binding[1:].split("/")]
    if len(tokens) < 3 or tokens[0] != "nodes":
        return {
            "ok": False,
            "code": "UNSUPPORTED_POINTER_ROOT",
            "message": f"Parameter binding must point under /nodes/...: {binding!r}.",
        }
    nodes = graph["nodes"]
    seg = tokens[1]
    legacy = False
    if seg.isdigit():
        node_idx = int(seg)
        if node_idx < 0 or node_idx >= len(nodes) or not isinstance(nodes[node_idx], dict):
            return {
                "ok": False,
                "code": "POINTER_OUT_OF_RANGE",
                "message": f"Node index {node_idx} out of range for graph with {len(nodes)} nodes.",
            }
        node = nodes[node_idx]
    else:
        matches = [
            (i, n)
            for i, n in enumerate(nodes)
            if isinstance(n, dict) and str(n.get("id") or "") == seg
        ]
        if len(matches) == 0:
            return {
                "ok": False,
                "code": "LEGACY_NODE_NOT_FOUND",
                "message": f"Legacy pointer node_id {seg!r} not found in graph.",
            }
        if len(matches) > 1:
            return {
                "ok": False,
                "code": "DUPLICATE_NODE_ID",
                "message": f"Legacy pointer node_id {seg!r} is ambiguous ({len(matches)} matches).",
            }
        node_idx, node = matches[0]
        legacy = True

    actual_node_id = str(node.get("id") or "")
    if expected_node_id is not None and actual_node_id != expected_node_id:
        return {
            "ok": False,
            "code": "POINTER_NODE_MISMATCH",
            "message": (
                f"Binding {binding!r} points to node {actual_node_id!r}, "
                f"expected {expected_node_id!r} (possible node reorder)."
            ),
        }

    # Walk remaining tokens from node
    cur: Any = node
    for tok in tokens[2:]:
        if isinstance(cur, dict):
            if tok not in cur:
                return {
                    "ok": False,
                    "code": "POINTER_FIELD_MISSING",
                    "message": f"Field {tok!r} missing while resolving {binding!r}.",
                }
            cur = cur[tok]
        elif isinstance(cur, list):
            if not tok.isdigit():
                return {
                    "ok": False,
                    "code": "POINTER_INDEX_INVALID",
                    "message": f"List index {tok!r} is not an integer in {binding!r}.",
                }
            idx = int(tok)
            if idx < 0 or idx >= len(cur):
                return {
                    "ok": False,
                    "code": "POINTER_OUT_OF_RANGE",
                    "message": f"List index {idx} out of range while resolving {binding!r}.",
                }
            cur = cur[idx]
        else:
            return {
                "ok": False,
                "code": "POINTER_TRAVERSAL_ERROR",
                "message": f"Cannot traverse into non-container at {tok!r} in {binding!r}.",
            }

    # Semantic agreement check against target node/field
    leaf = tokens[-1]
    field0 = tokens[2]
    ntype = str(node.get("type") or "")
    if expected_semantic is not None:
        sem_map: dict[str, tuple[set[str], set[str]]] = {
            "extrude_depth": ({"extrude"}, {"depth", "depth2"}),
            "extrude_depth2": ({"extrude"}, {"depth2"}),
            "revolve_angle": ({"revolve"}, {"angle"}),
            "fillet_radius": ({"fillet"}, {"radius"}),
            "chamfer_distance": ({"chamfer"}, {"distance", "distance2"}),
            "chamfer_distance2": ({"chamfer"}, {"distance2"}),
            "chamfer_angle": ({"chamfer"}, {"angle", "angle_deg"}),
            "linear_pattern_count": ({"linear_pattern"}, {"count"}),
            "linear_pattern_spacing": ({"linear_pattern"}, {"spacing"}),
            "circular_pattern_count": ({"circular_pattern"}, {"count"}),
            "circular_pattern_angle": ({"circular_pattern"}, {"angle_deg", "angle"}),
            "hole_diameter": ({"hole"}, {"diameter"}),
            "hole_depth": ({"hole"}, {"depth"}),
            "shell_thickness": ({"shell", "sheet_metal"}, {"thickness"}),
            "circle_radius": ({"sketch"}, {"value", "radius"}),
            "circle_diameter": ({"sketch"}, {"value", "diameter"}),
            "sketch_length": ({"sketch"}, {"value"}),
            "sketch_distance": ({"sketch"}, {"value"}),
            "sketch_angle": ({"sketch"}, {"value"}),
        }
        rule = sem_map.get(expected_semantic)
        if rule is not None:
            allowed_types, allowed_leaves = rule
            if ntype not in allowed_types or (
                leaf not in allowed_leaves and field0 != "dimensions"
            ):
                return {
                    "ok": False,
                    "code": "POINTER_SEMANTIC_MISMATCH",
                    "message": (
                        f"Semantic {expected_semantic!r} disagrees with node type {ntype!r} "
                        f"field {leaf!r} at {binding!r}."
                    ),
                }
        _dim_type_expected: dict[str, tuple[str, ...]] = {
            "circle_radius": ("radius",),
            "circle_diameter": ("diameter",),
            "sketch_length": ("length",),
            "sketch_distance": ("distance",),
            "sketch_angle": ("angle",),
        }
        if expected_semantic in _dim_type_expected and field0 == "dimensions":
            dim_idx = int(tokens[3]) if len(tokens) > 3 and tokens[3].isdigit() else None
            if dim_idx is not None and isinstance(node.get("dimensions"), list):
                dim_obj = node["dimensions"][dim_idx]
                allowed_dim_types = _dim_type_expected[expected_semantic]
                if isinstance(dim_obj, dict) and dim_obj.get("type") not in (
                    *allowed_dim_types,
                    None,
                ):
                    return {
                        "ok": False,
                        "code": "POINTER_SEMANTIC_MISMATCH",
                        "message": (
                            f"Expected {allowed_dim_types[0]} dimension at {binding!r}, "
                            f"found {dim_obj.get('type')!r}."
                        ),
                    }

    if (
        expected_entity_id is not None
        and field0 == "profile"
        and len(tokens) > 3
        and tokens[3].isdigit()
    ):
        prim = (node.get("profile") or [])[int(tokens[3])]
        if isinstance(prim, dict) and prim.get("eid") and prim.get("eid") != expected_entity_id:
            return {
                "ok": False,
                "code": "POINTER_ENTITY_MISMATCH",
                "message": (
                    f"Profile entity eid {prim.get('eid')!r} at {binding!r} does not match "
                    f"expected {expected_entity_id!r}."
                ),
            }

    return {
        "ok": True,
        "node_id": actual_node_id,
        "node_index": node_idx,
        "node_type": ntype,
        "node": node,
        "value": cur,
        "canonical_pointer": "/nodes/"
        + "/".join([str(node_idx)] + [_escape_json_pointer_token(t) for t in tokens[2:]]),
        "legacy_pointer_resolved": legacy,
    }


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


def _extract_edge_anchor_locator(node: dict[str, Any], nid: str) -> dict[str, Any]:
    anchors_mm: list[list[float]] = []
    raw_list = (
        node.get("edge_anchors")
        if isinstance(node.get("edge_anchors"), list)
        else node.get("edges")
        if isinstance(node.get("edges"), list)
        else []
    )
    for item in raw_list:
        pt: Any = None
        if is_vec3(item):
            pt = item
        elif isinstance(item, dict):
            for key in ("near", "midpoint", "point", "center"):
                if is_vec3(item.get(key)):
                    pt = item[key]
                    break
        if pt is not None:
            anchors_mm.append([round(float(c) * 1000.0, 6) for c in pt])
    return {
        "kind": "feature_edge_anchors",
        "feature_label": nid,
        "edge_anchors_mm": anchors_mm,
        "edge_count": len(raw_list),
    }


def _pattern_targets_list(node: dict[str, Any]) -> list[str]:
    for key in ("targets", "features"):
        val = node.get(key)
        if isinstance(val, list):
            return [str(x) for x in val if x is not None and str(x)]
    for key in ("target", "feature"):
        val = node.get(key)
        if isinstance(val, str) and val:
            return [val]
    return []


def _extract_parameters(
    graph: dict[str, Any] | None,
    baseline: dict[str, Any],
    feature_map: list[dict[str, Any]] | None = None,
    *,
    executable: bool = True,
) -> list[dict[str, Any]]:
    params: list[dict[str, Any]] = []
    bb = baseline.get("bbox") if isinstance(baseline, dict) else None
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
    src_feat_by_node = _source_feat_id_map(feature_map)
    default_driving = "unverified" if executable else "blocked_non_drivable"

    def _add_bound(
        *,
        param_id: str,
        kind: str,
        value: Any,
        unit: str,
        pointer: str,
        node_id: str,
        node_index: int,
        semantic: str,
        driving: str | None = None,
        entity_id: str | None = None,
        locator: dict[str, Any] | None = None,
        basis: str | None = None,
    ) -> None:
        item: dict[str, Any] = {
            "id": param_id,
            "kind": kind,
            "value": value,
            "unit": unit,
            "node_id": node_id,
            "node_index": node_index,
            "source_feature_id": src_feat_by_node.get(node_id),
            "semantic": semantic,
            "driving": driving if driving is not None else default_driving,
        }
        if executable:
            item["binding"] = pointer
        else:
            item["binding"] = None
            item["source_binding_hint"] = pointer
        if entity_id is not None:
            item["entity_id"] = entity_id
        if locator is not None:
            item["locator"] = locator
        if basis is not None:
            item["basis"] = basis
        params.append(item)

    for node_idx, n in enumerate(nodes):
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id") or "")
        ntype = n.get("type")
        if ntype == "extrude":
            ec1 = str(n.get("end_condition") or "blind").lower()
            has_d1 = is_finite_number(n.get("depth"))
            has_d2 = is_finite_number(n.get("depth2"))
            both_sides = bool(n.get("both_sides")) or has_d2
            d1_mm = round(float(n["depth"]) * 1000.0, 6) if has_d1 else None
            d2_mm = round(float(n["depth2"]) * 1000.0, 6) if has_d2 else None
            ec2 = str(n.get("end_condition2") or ("blind" if has_d2 else "")).lower() or None
            if has_d1:
                d1_driving = (
                    "derived_only"
                    if ec1 not in ("blind", "midplane", "", None)
                    else default_driving
                )
                _add_bound(
                    param_id=f"{nid}_depth",
                    kind="observed",
                    value=d1_mm,
                    unit="mm",
                    pointer=f"/nodes/{node_idx}/depth",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="extrude_depth",
                    driving=d1_driving,
                    locator={
                        "kind": "extrude_depth_side",
                        "side": 1,
                        "end_condition": ec1,
                        "both_sides": both_sides,
                        "other_side_depth_mm": d2_mm,
                    },
                )
            if has_d2:
                d2_driving = "derived_only" if ec2 not in ("blind", "", None) else default_driving
                _add_bound(
                    param_id=f"{nid}_depth2",
                    kind="observed",
                    value=d2_mm,
                    unit="mm",
                    pointer=f"/nodes/{node_idx}/depth2",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="extrude_depth2",
                    driving=d2_driving,
                    locator={
                        "kind": "extrude_depth_side",
                        "side": 2,
                        "end_condition": ec2,
                        "both_sides": True,
                        "other_side_depth_mm": d1_mm,
                    },
                )
        elif ntype == "revolve":
            if is_finite_number(n.get("angle")):
                _add_bound(
                    param_id=f"{nid}_angle",
                    kind="observed",
                    value=round(math.degrees(float(n["angle"])), 6),
                    unit="deg",
                    pointer=f"/nodes/{node_idx}/angle",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="revolve_angle",
                )
        elif ntype == "fillet" and is_finite_number(n.get("radius")):
            _add_bound(
                param_id=f"{nid}_radius",
                kind="observed",
                value=round(float(n["radius"]) * 1000.0, 6),
                unit="mm",
                pointer=f"/nodes/{node_idx}/radius",
                node_id=nid,
                node_index=node_idx,
                semantic="fillet_radius",
                locator=_extract_edge_anchor_locator(n, nid),
            )
        elif ntype == "chamfer":
            ch_loc = _extract_edge_anchor_locator(n, nid)
            if is_finite_number(n.get("distance")):
                _add_bound(
                    param_id=f"{nid}_distance",
                    kind="observed",
                    value=round(float(n["distance"]) * 1000.0, 6),
                    unit="mm",
                    pointer=f"/nodes/{node_idx}/distance",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="chamfer_distance",
                    locator=ch_loc,
                )
            if is_finite_number(n.get("distance2")):
                _add_bound(
                    param_id=f"{nid}_distance2",
                    kind="observed",
                    value=round(float(n["distance2"]) * 1000.0, 6),
                    unit="mm",
                    pointer=f"/nodes/{node_idx}/distance2",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="chamfer_distance2",
                    locator=ch_loc,
                )
            if is_finite_number(n.get("angle_deg")):
                _add_bound(
                    param_id=f"{nid}_angle",
                    kind="observed",
                    value=round(float(n["angle_deg"]), 6),
                    unit="deg",
                    pointer=f"/nodes/{node_idx}/angle_deg",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="chamfer_angle",
                    locator=ch_loc,
                )
            elif is_finite_number(n.get("angle")):
                _add_bound(
                    param_id=f"{nid}_angle",
                    kind="observed",
                    value=round(math.degrees(float(n["angle"])), 6),
                    unit="deg",
                    pointer=f"/nodes/{node_idx}/angle",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="chamfer_angle",
                    locator=ch_loc,
                )
        elif ntype == "linear_pattern":
            raw_cnt = n.get("count")
            cnt_int = (
                int(raw_cnt)
                if not isinstance(raw_cnt, bool)
                and is_finite_number(raw_cnt)
                and abs(float(raw_cnt) - round(float(raw_cnt))) <= 1e-9
                else None
            )
            sp_mm = (
                round(float(n["spacing"]) * 1000.0, 6)
                if is_finite_number(n.get("spacing"))
                else None
            )
            pat_loc = {
                "kind": "pattern_spec",
                "pattern_kind": "linear",
                "targets": _pattern_targets_list(n),
                "direction": n.get("direction"),
                "count": cnt_int,
                "spacing_mm": sp_mm,
            }
            if cnt_int is not None:
                _add_bound(
                    param_id=f"{nid}_count",
                    kind="observed",
                    value=cnt_int,
                    unit="count",
                    pointer=f"/nodes/{node_idx}/count",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="linear_pattern_count",
                    locator=pat_loc,
                )
            if sp_mm is not None:
                _add_bound(
                    param_id=f"{nid}_spacing",
                    kind="observed",
                    value=sp_mm,
                    unit="mm",
                    pointer=f"/nodes/{node_idx}/spacing",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="linear_pattern_spacing",
                    locator=pat_loc,
                )
        elif ntype == "circular_pattern":
            raw_cnt = n.get("count")
            cnt_int = (
                int(raw_cnt)
                if not isinstance(raw_cnt, bool)
                and is_finite_number(raw_cnt)
                and abs(float(raw_cnt) - round(float(raw_cnt))) <= 1e-9
                else None
            )
            full_circle = bool(n.get("full_circle"))
            ang_deg: float | None = None
            ang_ptr: str | None = None
            if is_finite_number(n.get("angle_deg")):
                ang_deg = round(float(n["angle_deg"]), 6)
                ang_ptr = f"/nodes/{node_idx}/angle_deg"
            elif is_finite_number(n.get("angle")):
                ang_deg = round(math.degrees(float(n["angle"])), 6)
                ang_ptr = f"/nodes/{node_idx}/angle"
            pat_loc = {
                "kind": "pattern_spec",
                "pattern_kind": "circular",
                "targets": _pattern_targets_list(n),
                "axis": n.get("axis"),
                "full_circle": full_circle,
                "count": cnt_int,
                "angle_deg": ang_deg,
            }
            if cnt_int is not None:
                _add_bound(
                    param_id=f"{nid}_count",
                    kind="observed",
                    value=cnt_int,
                    unit="count",
                    pointer=f"/nodes/{node_idx}/count",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="circular_pattern_count",
                    locator=pat_loc,
                )
            if ang_deg is not None and ang_ptr is not None:
                _add_bound(
                    param_id=f"{nid}_angle",
                    kind="observed",
                    value=ang_deg,
                    unit="deg",
                    pointer=ang_ptr,
                    node_id=nid,
                    node_index=node_idx,
                    semantic="circular_pattern_angle",
                    driving="derived_only" if full_circle else default_driving,
                    locator=pat_loc,
                )
        elif ntype == "hole":
            if is_finite_number(n.get("diameter")):
                _add_bound(
                    param_id=f"{nid}_diameter",
                    kind="observed",
                    value=round(float(n["diameter"]) * 1000.0, 6),
                    unit="mm",
                    pointer=f"/nodes/{node_idx}/diameter",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="hole_diameter",
                )
            if is_finite_number(n.get("depth")):
                _add_bound(
                    param_id=f"{nid}_depth",
                    kind="observed",
                    value=round(float(n["depth"]) * 1000.0, 6),
                    unit="mm",
                    pointer=f"/nodes/{node_idx}/depth",
                    node_id=nid,
                    node_index=node_idx,
                    semantic="hole_depth",
                )
        elif ntype in ("shell", "sheet_metal") and is_finite_number(n.get("thickness")):
            _add_bound(
                param_id=f"{nid}_thickness",
                kind="observed",
                value=round(float(n["thickness"]) * 1000.0, 6),
                unit="mm",
                pointer=f"/nodes/{node_idx}/thickness",
                node_id=nid,
                node_index=node_idx,
                semantic="shell_thickness",
            )
        elif ntype == "sketch":
            frame = n.get("frame") or {}
            normal = _frame_normal(frame)
            dims = n.get("dimensions") or []
            for p_idx, prim in enumerate(n.get("profile") or []):
                if not isinstance(prim, dict) or prim.get("construction") is True:
                    continue
                eid = prim.get("eid")
                if prim.get("kind") == "circle" and (
                    is_finite_number(prim.get("diameter")) or is_finite_number(prim.get("radius"))
                ):
                    if is_finite_number(prim.get("diameter")):
                        diam_mm = round(float(prim["diameter"]) * 1000.0, 6)
                        rad_mm = round(float(prim["diameter"]) * 500.0, 6)
                        size_field = "diameter"
                    else:
                        rad_mm = round(float(prim["radius"]) * 1000.0, 6)
                        diam_mm = round(float(prim["radius"]) * 2000.0, 6)
                        size_field = "radius"
                    cx = float(prim.get("cx", 0.0))
                    cy = float(prim.get("cy", 0.0))
                    wc = _world_pt_mm(cx, cy, frame)
                    locator = (
                        {
                            "kind": "circle_center_world_mm",
                            "center_mm": wc,
                            "normal": normal,
                            "radius_mm": rad_mm,
                        }
                        if wc is not None
                        else None
                    )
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
                        d_idx = dims.index(rad_dim)
                        _add_bound(
                            param_id=f"{nid}_{eid or p_idx}_radius",
                            kind="observed",
                            value=round(float(rad_dim["value"]) * 1000.0, 6),
                            unit="mm",
                            pointer=f"/nodes/{node_idx}/dimensions/{d_idx}/value",
                            node_id=nid,
                            node_index=node_idx,
                            semantic="circle_radius",
                            entity_id=str(eid) if eid is not None else None,
                            locator=locator,
                        )
                        _add_bound(
                            param_id=f"{nid}_{eid or p_idx}_diameter",
                            kind="derived",
                            value=diam_mm,
                            unit="mm",
                            pointer=f"/nodes/{node_idx}/profile/{p_idx}/{size_field}",
                            node_id=nid,
                            node_index=node_idx,
                            semantic="circle_diameter",
                            driving="derived_only",
                            entity_id=str(eid) if eid is not None else None,
                            locator=locator,
                            basis=f"2 * {nid}_{eid or p_idx}_radius",
                        )
                    elif rad_dim is not None and rad_dim.get("type") == "diameter":
                        d_idx = dims.index(rad_dim)
                        _add_bound(
                            param_id=f"{nid}_{eid or p_idx}_diameter",
                            kind="observed",
                            value=round(float(rad_dim["value"]) * 1000.0, 6),
                            unit="mm",
                            pointer=f"/nodes/{node_idx}/dimensions/{d_idx}/value",
                            node_id=nid,
                            node_index=node_idx,
                            semantic="circle_diameter",
                            entity_id=str(eid) if eid is not None else None,
                            locator=locator,
                        )
                    else:
                        _add_bound(
                            param_id=f"{nid}_{eid or p_idx}_{size_field}",
                            kind="observed" if executable else "derived",
                            value=rad_mm if size_field == "radius" else diam_mm,
                            unit="mm",
                            pointer=f"/nodes/{node_idx}/profile/{p_idx}/{size_field}",
                            node_id=nid,
                            node_index=node_idx,
                            semantic="circle_radius"
                            if size_field == "radius"
                            else "circle_diameter",
                            driving=default_driving if executable else "blocked_non_drivable",
                            entity_id=str(eid) if eid is not None else None,
                            locator=locator,
                        )
                    if wc is not None:
                        params.append(
                            {
                                "id": f"{nid}_{eid or p_idx}_center_world",
                                "kind": "derived",
                                "value": wc,
                                "unit": "mm",
                                "node_id": nid,
                                "node_index": node_idx,
                                "basis": (
                                    f"{nid}.frame.origin + {nid}.frame.xdir * cx + "
                                    f"{nid}.frame.ydir * cy (meters to mm)"
                                ),
                                "driving": "unknown",
                            }
                        )
            # FEAT-235 / FEAT-257 Stage 4B: explicit sketch driving dimensions
            known_eids = {
                str(p["eid"])
                for p in (n.get("profile") or [])
                if isinstance(p, dict) and p.get("eid") is not None
            }
            frame_origin_mm = (
                [round(float(c) * 1000.0, 6) for c in frame["origin"]]
                if is_vec3(frame.get("origin"))
                else None
            )
            dim_ref_counts: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
            for d in dims:
                if not isinstance(d, dict):
                    continue
                dtype = str(d.get("type") or "")
                if dtype not in ("length", "distance", "angle"):
                    continue
                if (
                    d.get("driving") is False
                    or d.get("driven") is True
                    or d.get("reference") is True
                ):
                    continue
                refs = d.get("refs") if isinstance(d.get("refs"), list) else []
                ref_key = tuple(
                    sorted(
                        (str(r.get("eid") or ""), str(r.get("role") or r.get("point") or ""))
                        for r in refs
                        if isinstance(r, dict)
                    )
                )
                if ref_key:
                    dim_ref_counts[(dtype, ref_key)] = dim_ref_counts.get((dtype, ref_key), 0) + 1
            for d_idx, d in enumerate(dims):
                if not isinstance(d, dict):
                    continue
                dtype = str(d.get("type") or "")
                if dtype not in ("length", "distance", "angle"):
                    continue
                raw_val = d.get("value")
                if not is_finite_number(raw_val):
                    continue
                refs = d.get("refs") if isinstance(d.get("refs"), list) else []
                ref_key = tuple(
                    sorted(
                        (str(r.get("eid") or ""), str(r.get("role") or r.get("point") or ""))
                        for r in refs
                        if isinstance(r, dict)
                    )
                )
                is_non_driving = (
                    d.get("driving") is False
                    or d.get("driven") is True
                    or d.get("reference") is True
                )
                refs_valid = bool(refs) and all(
                    isinstance(r, dict) and str(r.get("eid") or "") in known_eids for r in refs
                )
                has_conflict = (
                    (not is_non_driving)
                    and bool(ref_key)
                    and dim_ref_counts.get((dtype, ref_key), 0) > 1
                )
                if is_non_driving:
                    dim_driving = "derived_only"
                elif (not refs_valid) or has_conflict or (not executable):
                    dim_driving = "blocked_non_drivable"
                else:
                    dim_driving = default_driving
                if dtype in ("length", "distance"):
                    val_out = round(float(raw_val) * 1000.0, 6)
                    unit_out = "mm"
                    sem_out = f"sketch_{dtype}"
                else:
                    if str(d.get("unit") or "").lower() == "deg":
                        val_out = round(float(raw_val), 6)
                    else:
                        val_out = round(math.degrees(float(raw_val)), 6)
                    unit_out = "deg"
                    sem_out = "sketch_angle"
                _add_bound(
                    param_id=f"{nid}_dim{d_idx}_{dtype}",
                    kind="observed" if not is_non_driving else "derived",
                    value=val_out,
                    unit=unit_out,
                    pointer=f"/nodes/{node_idx}/dimensions/{d_idx}/value",
                    node_id=nid,
                    node_index=node_idx,
                    semantic=sem_out,
                    driving=dim_driving,
                    locator={
                        "kind": "sketch_dimension_refs",
                        "dim_type": dtype,
                        "dim_index": d_idx,
                        "refs": refs,
                        "entity_ids": [
                            str(r["eid"])
                            for r in refs
                            if isinstance(r, dict) and r.get("eid") is not None
                        ],
                        "frame_origin_mm": frame_origin_mm,
                        "frame_normal": normal,
                        "driving_flag": not is_non_driving,
                        "refs_bound": refs_valid,
                        "has_conflict": has_conflict,
                    },
                )
    return params


def _build_local_checks(
    graph: dict[str, Any] | None,
    baseline: dict[str, Any] | None,
    feature_map: list[dict[str, Any]] | None = None,
    *,
    geometry_kind: str = "part",
) -> list[dict[str, Any]]:
    """Generate deterministic local geometry ``checks[]`` from source IR & baseline."""
    checks: list[dict[str, Any]] = []
    if not isinstance(graph, dict):
        return checks
    nodes = graph.get("nodes") or []
    bb = baseline.get("bbox") if isinstance(baseline, dict) else None
    has_bb = isinstance(bb, dict) and is_vec3(bb.get("min_m")) and is_vec3(bb.get("max_m"))
    bmin_mm = [float(v) * 1000.0 for v in bb["min_m"]] if has_bb else None
    bmax_mm = [float(v) * 1000.0 for v in bb["max_m"]] if has_bb else None
    sketches_by_id = {
        str(n["id"]): n
        for n in nodes
        if isinstance(n, dict) and n.get("type") == "sketch" and n.get("id")
    }
    src_feat_by_node = _source_feat_id_map(feature_map)

    if geometry_kind == "assembly":
        comps = [n for n in nodes if isinstance(n, dict) and n.get("type") == "component"]
        uniq_defs = {
            (n.get("source") or {}).get("doc_key")
            for n in comps
            if isinstance(n.get("source"), dict) and (n.get("source") or {}).get("doc_key")
        }
        checks.append(
            {
                "check_id": "asm_instance_count",
                "kind": "assembly_instances",
                "target_node_id": None,
                "locator": {"kind": "root_assembly"},
                "expected": {
                    "instance_count": len(comps),
                    "unique_definitions": len(uniq_defs),
                },
                "source": "ir.graph",
                "coordinate_system": "model_world",
                "unit": "count",
                "tolerance": 0,
                "required": True,
            }
        )
        return checks

    if geometry_kind == "surface":
        area_m2 = baseline.get("surface_area_m2") if isinstance(baseline, dict) else None
        expected_sb: dict[str, Any] = {}
        if is_finite_number(area_m2):
            expected_sb["surface_area_mm2"] = round(float(area_m2) * 1e6, 6)
        if bmin_mm is not None and bmax_mm is not None:
            expected_sb["bbox_min_mm"] = [round(v, 6) for v in bmin_mm]
            expected_sb["bbox_max_mm"] = [round(v, 6) for v in bmax_mm]
        # Detect full 360° cylinder surface_revolve (open ends, no planar end caps)
        for n in nodes:
            if not isinstance(n, dict) or n.get("type") != "surface_revolve":
                continue
            sk = sketches_by_id.get(str(n.get("sketch") or ""))
            ang = float(n.get("angle", 2.0 * math.pi))
            if sk is not None and abs(abs(ang) - 2.0 * math.pi) <= 1e-4:
                frame = sk.get("frame") or {}
                ax_obj = n.get("axis") if isinstance(n.get("axis"), dict) else {}
                ax_dir_2d: list[float] | None = None
                ax_orig_2d: list[float] | None = None
                if all(is_finite_number(ax_obj.get(k)) for k in ("x1", "y1", "x2", "y2")):
                    ax_orig_2d = [float(ax_obj["x1"]), float(ax_obj["y1"])]
                    ax_dir_2d = [
                        float(ax_obj["x2"]) - float(ax_obj["x1"]),
                        float(ax_obj["y2"]) - float(ax_obj["y1"]),
                    ]
                elif (
                    isinstance(ax_obj.get("dir"), list)
                    and len(ax_obj["dir"]) == 2
                    and isinstance(ax_obj.get("origin"), list)
                    and len(ax_obj["origin"]) == 2
                ):
                    ax_orig_2d = [float(ax_obj["origin"][0]), float(ax_obj["origin"][1])]
                    ax_dir_2d = [float(ax_obj["dir"][0]), float(ax_obj["dir"][1])]
                xd, yd, orig = frame.get("xdir"), frame.get("ydir"), frame.get("origin")
                if (
                    is_vec3(orig)
                    and is_vec3(xd)
                    and is_vec3(yd)
                    and ax_dir_2d is not None
                    and ax_orig_2d is not None
                ):
                    ax_dir_3d = _vec3_normalize(
                        [
                            float(ax_dir_2d[0]) * float(xd[i]) + float(ax_dir_2d[1]) * float(yd[i])
                            for i in range(3)
                        ]
                    )
                    ax_orig_mm = _world_pt_mm(float(ax_orig_2d[0]), float(ax_orig_2d[1]), frame)
                    lines = [
                        p
                        for p in (sk.get("profile") or [])
                        if isinstance(p, dict)
                        and p.get("kind") == "line"
                        and p.get("construction") is not True
                    ]
                    if ax_dir_3d is not None and ax_orig_mm is not None and len(lines) == 1:
                        ln = lines[0]
                        du = float(ln["x1"]) - float(ax_orig_2d[0])
                        dv = float(ln["y1"]) - float(ax_orig_2d[1])
                        ax_len = math.hypot(float(ax_dir_2d[0]), float(ax_dir_2d[1]))
                        if ax_len > 1e-12:
                            r_m = abs(du * float(ax_dir_2d[1]) - dv * float(ax_dir_2d[0])) / ax_len
                            expected_sb["cylinder_radius_mm"] = round(r_m * 1000.0, 6)
                            expected_sb["axis_origin_mm"] = ax_orig_mm
                            expected_sb["axis_direction"] = [round(v, 9) for v in ax_dir_3d]
                            expected_sb["open_ends"] = True
        if expected_sb:
            checks.append(
                {
                    "check_id": "surface_boundary_root",
                    "kind": "surface_boundary",
                    "target_node_id": None,
                    "locator": {"kind": "surface_body"},
                    "expected": expected_sb,
                    "source": "baseline+ir.graph",
                    "coordinate_system": "model_world",
                    "unit": "mm/mm2",
                    "tolerance": {"rel_area": 1e-4, "abs_mm": 0.01},
                    "required": True,
                }
            )
        return checks

    # Solid part local checks
    additive_count = sum(
        1
        for node in nodes
        if isinstance(node, dict)
        and node.get("type") in ("extrude", "revolve", "sheet_metal", "loft", "sweep")
        and node.get("operation", "boss") in ("boss", "add", None)
    )
    primary_thickness_added = False
    primary_thickness_axis: int | None = None
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id") or "")
        ntype = n.get("type")
        if ntype in ("extrude", "sheet_metal"):
            op = n.get("operation", "boss")
            end = n.get("end")
            sk = sketches_by_id.get(str(n.get("sketch") or ""))
            frame = (sk or {}).get("frame") or {}
            normal = _frame_normal(frame)

            # Plate thickness check on primary blind boss / sheet_metal
            if (
                not primary_thickness_added
                and op in ("boss", "add", None)
                and (ntype == "sheet_metal" or end in ("blind", None))
                and has_bb
                and bmin_mm is not None
                and bmax_mm is not None
                and normal is not None
            ):
                val_m = n.get("thickness") if ntype == "sheet_metal" else n.get("depth")
                if is_finite_number(val_m) and float(val_m) > 0.0:
                    exp_t_mm = float(val_m) * 1000.0
                    # Identify dominant axis aligned with sketch normal
                    abs_n = [abs(v) for v in normal]
                    dom_ax = max(range(3), key=lambda i: abs_n[i])
                    if abs_n[dom_ax] >= 0.99:
                        span_mm = bmax_mm[dom_ax] - bmin_mm[dom_ax]
                        if abs(span_mm - exp_t_mm) <= 0.05:
                            checks.append(
                                {
                                    "check_id": f"{nid}_plate_thickness",
                                    "kind": "plate_thickness",
                                    "target_node_id": nid,
                                    "source_feature_id": src_feat_by_node.get(nid),
                                    "locator": {
                                        "kind": "bbox_axis",
                                        "axis": ("x", "y", "z")[dom_ax],
                                    },
                                    "expected": {
                                        "thickness_mm": round(exp_t_mm, 6),
                                        "axis": ("x", "y", "z")[dom_ax],
                                    },
                                    "source": "ir.graph+baseline",
                                    "coordinate_system": "model_world",
                                    "unit": "mm",
                                    "tolerance": 0.01,
                                    "required": True,
                                }
                            )
                            primary_thickness_added = True
                            primary_thickness_axis = dom_ax

            # Stop-face check for up_to_surface extrudes
            if end == "up_to_surface" and normal is not None:
                tgt = n.get("up_to_surface") or n.get("surface_ref") or n.get("target")
                tgt_pt_mm: list[float] | None = None
                if isinstance(tgt, Mapping):
                    if is_vec3(tgt.get("point")):
                        tgt_pt_mm = [round(float(v) * 1000.0, 6) for v in tgt["point"]]
                    elif is_vec3(tgt.get("point_mm")):
                        tgt_pt_mm = [round(float(v), 6) for v in tgt["point_mm"]]
                if tgt_pt_mm is not None:
                    abs_n = [abs(v) for v in normal]
                    dom_ax = max(range(3), key=lambda i: abs_n[i])
                    if abs_n[dom_ax] >= 0.99:
                        checks.append(
                            {
                                "check_id": f"{nid}_stop_face",
                                "kind": "stop_face",
                                "target_node_id": nid,
                                "source_feature_id": src_feat_by_node.get(nid),
                                "locator": {
                                    "kind": "stop_plane",
                                    "axis": ("x", "y", "z")[dom_ax],
                                    "normal": [round(v, 9) for v in normal],
                                    "point_mm": tgt_pt_mm,
                                },
                                "expected": {
                                    "plane_coord_mm": round(tgt_pt_mm[dom_ax], 6),
                                    "axis": ("x", "y", "z")[dom_ax],
                                    "normal": [round(v, 9) for v in normal],
                                },
                                "source": "ir.graph",
                                "coordinate_system": "model_world",
                                "unit": "mm",
                                "tolerance": 0.01,
                                "required": True,
                            }
                        )

            # Circular cut hole checks (skip multi-loop region_anchors cuts whose circles
            # are trimming boundaries rather than standalone cylindrical holes).
            ra_check = n.get("region_anchors")
            has_region_anchors = isinstance(ra_check, list) and len(ra_check) > 0
            if op == "cut" and sk is not None and normal is not None and not has_region_anchors:
                for p_idx, prim in enumerate(sk.get("profile") or []):
                    if not isinstance(prim, dict) or prim.get("construction") is True:
                        continue
                    if prim.get("kind") != "circle":
                        continue
                    if is_finite_number(prim.get("radius")):
                        r_mm = float(prim["radius"]) * 1000.0
                    elif is_finite_number(prim.get("diameter")):
                        r_mm = float(prim["diameter"]) * 500.0
                    else:
                        continue
                    wc = _world_pt_mm(float(prim.get("cx", 0.0)), float(prim.get("cy", 0.0)), frame)
                    if wc is None:
                        continue
                    eid = str(prim.get("eid") or f"p{p_idx}")
                    is_through = end in ("through_all", "through_all_both")
                    expected_hole: dict[str, Any] = {
                        "center_mm": wc,
                        "axis": [round(v, 9) for v in normal],
                        "radius_mm": round(r_mm, 6),
                        "through": is_through,
                    }
                    # Only enforce global bbox span as min_span_mm on single-slab parts where
                    # the global span along dom_ax equals the local wall thickness.
                    if (
                        is_through
                        and additive_count == 1
                        and primary_thickness_axis is not None
                        and bmin_mm is not None
                        and bmax_mm is not None
                    ):
                        abs_n = [abs(v) for v in normal]
                        dom_ax = max(range(3), key=lambda i: abs_n[i])
                        if abs_n[dom_ax] >= 0.99 and primary_thickness_axis == dom_ax:
                            expected_hole["min_span_mm"] = round(
                                bmax_mm[dom_ax] - bmin_mm[dom_ax], 6
                            )
                    checks.append(
                        {
                            "check_id": f"{nid}_{eid}_hole",
                            "kind": "hole_cylinder",
                            "target_node_id": nid,
                            "source_feature_id": src_feat_by_node.get(nid),
                            "entity_id": eid,
                            "locator": {
                                "kind": "cylindrical_surface",
                                "center_mm": wc,
                                "axis": [round(v, 9) for v in normal],
                                "radius_mm": round(r_mm, 6),
                            },
                            "expected": expected_hole,
                            "source": "ir.graph",
                            "coordinate_system": "model_world",
                            "unit": "mm",
                            "tolerance": 0.01,
                            "required": True,
                        }
                    )

            # Multi-loop region_anchors local check (Stage 2)
            ra_list = n.get("region_anchors")
            if isinstance(ra_list, list) and ra_list:
                excl_total = sum(
                    len(a.get("excluded_regions") or []) for a in ra_list if isinstance(a, dict)
                )
                area_total_mm2 = sum(
                    float(a["area_m2"]) * 1e6
                    for a in ra_list
                    if isinstance(a, dict) and is_finite_number(a.get("area_m2"))
                )
                exp_reg: dict[str, Any] = {
                    "selected_region_count": len(ra_list),
                    "excluded_region_count": excl_total,
                }
                if area_total_mm2 > 0.0:
                    exp_reg["selected_area_mm2"] = round(area_total_mm2, 6)
                checks.append(
                    {
                        "check_id": f"{nid}_region_selection",
                        "kind": "region_selection",
                        "target_node_id": nid,
                        "source_feature_id": src_feat_by_node.get(nid),
                        "locator": {"kind": "sketch_region_anchors", "sketch": n.get("sketch")},
                        "expected": exp_reg,
                        "source": "ir.graph",
                        "coordinate_system": "sketch_local",
                        "unit": "mm",
                        "tolerance": 0.01,
                        "required": True,
                    }
                )
    return checks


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
            n.pop("intent_summary", None)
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
    source_inspection: dict[str, Any] | None = None,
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
    parameters = _extract_parameters(
        exported.graph, exported.baseline, exported.feature_map, executable=not blocked
    )
    dependencies = _extract_dependencies(exported.graph)
    baseline_out = copy.deepcopy(exported.baseline) if isinstance(exported.baseline, dict) else {}
    tmp_entry: dict[str, Any] = {
        "kind": "part",
        "ir": {"graph": exported.graph},
        "baseline": baseline_out,
    }
    geometry_kind = _infer_doc_geometry_kind(tmp_entry)
    if geometry_kind == "surface":
        cur_area = baseline_out.get("surface_area_m2")
        cur_bb = baseline_out.get("bbox")
        has_cur_bb = (
            isinstance(cur_bb, Mapping)
            and is_vec3(cur_bb.get("min_m"))
            and is_vec3(cur_bb.get("max_m"))
        )
        if (
            is_finite_number(cur_area)
            and float(cur_area) > 0.0
            and has_cur_bb
            and (
                baseline_out.get("surface_area_source") == "creo_quilts"
                or bool(baseline_out.get("quilts"))
            )
        ):
            baseline_out.setdefault("baseline_source", "native_export_ir_source_quilts")
        elif source_inspection is not None:
            qm = _extract_quilt_metrics(source_inspection)
            enriched = False
            if (not is_finite_number(cur_area) or float(cur_area) <= 0.0) and qm[
                "area_mm2"
            ] is not None:
                baseline_out["surface_area_m2"] = qm["area_mm2"] * 1e-6
                enriched = True
            if not has_cur_bb and qm["bbox_min_mm"] is not None and qm["bbox_max_mm"] is not None:
                baseline_out["bbox"] = {
                    "min_m": [v * 1e-3 for v in qm["bbox_min_mm"]],
                    "max_m": [v * 1e-3 for v in qm["bbox_max_mm"]],
                    "basis": "creo_quilt_bbox",
                }
                enriched = True
            if enriched:
                baseline_out["baseline_source"] = "source_inspection_quilts"
    local_checks = _build_local_checks(
        exported.graph, baseline_out, exported.feature_map, geometry_kind=geometry_kind
    )

    doc_entry: dict[str, Any] = {
        "kind": "part",
        "geometry_kind": geometry_kind,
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
        "baseline": baseline_out,
        "checks": local_checks,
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
    source_inspection: dict[str, Any] | None = None,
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

    def _strip_cad_ext(raw_path: str) -> str:
        stem = raw_path.replace("\\", "/").rsplit("/", 1)[-1]
        for ext in (".SLDPRT", ".sldprt", ".prt", ".SLDASM", ".sldasm", ".asm"):
            if stem.endswith(ext):
                return stem[: -len(ext)]
        return stem

    def _register_child_recursive(
        raw_name: str,
        child_raw_in: dict[str, Any],
        *,
        child_map: dict[str, dict[str, Any]],
        hash_to_doc_key: dict[str, str],
        name_to_doc_key: dict[str, str],
        name_to_doc_key_lower: dict[str, str],
        active_hashes: set[str],
    ) -> tuple[str, bool, bool]:
        nonlocal overall_ok, overall_intent_ok
        c_unwrapped = (
            child_raw_in.get("ir_source", child_raw_in) if isinstance(child_raw_in, dict) else {}
        )
        c_hash = canonical_payload_sha256(_sanitize_snapshot(c_unwrapped))
        if c_hash in hash_to_doc_key:
            existing_key = hash_to_doc_key[c_hash]
            name_to_doc_key[raw_name] = existing_key
            name_to_doc_key_lower[raw_name.lower()] = existing_key
            existing_doc = documents.get(existing_key) or {}
            c_ok = ((existing_doc.get("ir") or {}).get("graph")) is not None
            return existing_key, c_ok, True

        c_key = _safe_doc_key(raw_name, f"child_{len(hash_to_doc_key) + 1}")
        suffix = 1
        while c_key in documents or c_key == root_key:
            suffix += 1
            c_key = f"{_safe_doc_key(raw_name, 'child')}_{suffix}"

        if c_hash in active_hashes:
            blocked_entry: dict[str, Any] = {
                "kind": "assembly" if c_unwrapped.get("model_type") == "assembly" else "part",
                "parameters": [],
                "feature_map": [],
                "dependencies": [],
                "diagnostics": {
                    "gaps": [
                        {
                            "node_id": None,
                            "code": "ASSEMBLY_CYCLE_DETECTED",
                            "stage": "assembly_closure",
                            "message": f"Recursive assembly cycle detected at '{c_key}'.",
                        }
                    ],
                    "errors": [],
                    "warnings": [],
                    "omitted_features": [],
                    "partial_nodes": [],
                    "approximation_used": False,
                    "intent_accounting": [],
                    "plan_unchanged_without_intent": None,
                },
                "ir": {"graph": None},
                "baseline": None,
                "checks": [],
                "source_meta": {"snapshot_sha256": c_hash},
            }
            documents[c_key] = blocked_entry
            hash_to_doc_key[c_hash] = c_key
            name_to_doc_key[raw_name] = c_key
            name_to_doc_key_lower[raw_name.lower()] = c_key
            overall_ok = False
            return c_key, False, True

        if c_unwrapped.get("model_type") == "assembly":
            active_hashes.add(c_hash)
            try:
                child_entry, c_ok, c_intent_ok = _build_assembly_doc_recursive(
                    c_unwrapped,
                    asm_key=c_key,
                    child_map=child_map,
                    hash_to_doc_key=hash_to_doc_key,
                    name_to_doc_key=name_to_doc_key,
                    name_to_doc_key_lower=name_to_doc_key_lower,
                    active_hashes=active_hashes,
                    asm_source_sha256=None,
                )
            finally:
                active_hashes.discard(c_hash)
        else:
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
            child_entry["source_meta"] = {
                "source_model_name": c_unwrapped.get("source_model_name"),
                "source_revision": c_unwrapped.get("source_revision"),
                "snapshot_sha256": c_hash,
            }
        documents[c_key] = child_entry
        hash_to_doc_key[c_hash] = c_key
        name_to_doc_key[raw_name] = c_key
        name_to_doc_key_lower[raw_name.lower()] = c_key
        if not c_ok:
            overall_ok = False
        if not c_intent_ok:
            overall_intent_ok = False
        return c_key, c_ok, c_intent_ok

    def _build_assembly_doc_recursive(
        asm_raw_in: dict[str, Any],
        *,
        asm_key: str,
        child_map: dict[str, dict[str, Any]],
        hash_to_doc_key: dict[str, str],
        name_to_doc_key: dict[str, str],
        name_to_doc_key_lower: dict[str, str],
        active_hashes: set[str],
        asm_source_sha256: str | None,
    ) -> tuple[dict[str, Any], bool, bool]:
        nonlocal overall_ok, overall_intent_ok
        exported_asm = normalize_creo_ir_source(
            asm_raw_in,
            source_sha256=asm_source_sha256,
            allow_approximated=allow_approximated,
            schema_version=schema_version,
            include_design_intent=include_design_intent,
            sketch_mode=sketch_mode,
        )
        asm_gaps = list(exported_asm.gaps)
        asm_graph = copy.deepcopy(exported_asm.graph)
        asm_ok = True
        asm_intent_ok = True
        asm_hash = canonical_payload_sha256(_sanitize_snapshot(asm_raw_in))

        child_map_lower = {str(k).lower(): (str(k), v) for k, v in child_map.items()}
        for n in asm_graph.get("nodes") or []:
            if not isinstance(n, dict) or n.get("type") != "component":
                continue
            src = n.get("source")
            if not isinstance(src, dict):
                continue
            raw_path = str(src.get("path") or src.get("doc_key") or "")
            stem = _strip_cad_ext(raw_path)
            matched_key = (
                name_to_doc_key.get(raw_path)
                or name_to_doc_key.get(stem)
                or name_to_doc_key_lower.get(raw_path.lower())
                or name_to_doc_key_lower.get(stem.lower())
                or (raw_path if raw_path in documents else None)
                or (stem if stem in documents else None)
            )
            if matched_key is None:
                # Try resolving directly from child_map (handles nested subassemblies cleanly)
                raw_entry = None
                chosen_name = raw_path or stem
                if raw_path in child_map:
                    raw_entry = child_map[raw_path]
                    chosen_name = raw_path
                elif stem in child_map:
                    raw_entry = child_map[stem]
                    chosen_name = stem
                elif raw_path.lower() in child_map_lower:
                    chosen_name, raw_entry = child_map_lower[raw_path.lower()]
                elif stem.lower() in child_map_lower:
                    chosen_name, raw_entry = child_map_lower[stem.lower()]
                if raw_entry is not None:
                    matched_key, c_ok, c_intent_ok = _register_child_recursive(
                        chosen_name,
                        raw_entry,
                        child_map=child_map,
                        hash_to_doc_key=hash_to_doc_key,
                        name_to_doc_key=name_to_doc_key,
                        name_to_doc_key_lower=name_to_doc_key_lower,
                        active_hashes=active_hashes,
                    )
                    if not c_ok:
                        asm_ok = False
                        asm_gaps.append(
                            {
                                "node_id": n.get("id"),
                                "code": "CHILD_DOCUMENT_BLOCKED",
                                "stage": "assembly_closure",
                                "message": f"Child document '{matched_key}' failed completeness/preflight checks.",
                                "hint": f"Inspect payload.documents.{matched_key}.diagnostics.gaps.",
                            }
                        )
                    if not c_intent_ok:
                        asm_intent_ok = False
            elif matched_key in documents:
                if ((documents[matched_key].get("ir") or {}).get("graph")) is None:
                    asm_ok = False
                    asm_gaps.append(
                        {
                            "node_id": n.get("id"),
                            "code": "CHILD_DOCUMENT_BLOCKED",
                            "stage": "assembly_closure",
                            "message": f"Child document '{matched_key}' failed completeness/preflight checks.",
                            "hint": f"Inspect payload.documents.{matched_key}.diagnostics.gaps.",
                        }
                    )

            if matched_key is None:
                asm_ok = False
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
            n.pop("subassembly_graph", None)

        asm_checks = _build_local_checks(asm_graph, exported_asm.baseline, geometry_kind="assembly")
        tmp_asm_entry: dict[str, Any] = {
            "kind": "assembly",
            "geometry_kind": "assembly",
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
            "checks": asm_checks,
            "source_meta": {
                "source_model_name": asm_raw_in.get("source_model_name"),
                "source_revision": asm_raw_in.get("source_revision"),
                "snapshot_sha256": asm_hash,
            },
        }
        documents[asm_key] = tmp_asm_entry
        cycle = _detect_doc_cycles(documents, asm_key)
        if cycle is not None:
            asm_ok = False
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
            asm_ok = False
            overall_ok = False
            tmp_asm_entry["diagnostics"]["partial_nodes"] = [
                {"id": n.get("id"), "type": n.get("type")}
                for n in (asm_graph.get("nodes") or [])
                if isinstance(n, dict)
            ]
            tmp_asm_entry["ir"]["graph"] = None
        if not asm_intent_ok:
            overall_intent_ok = False
        tmp_asm_entry["summary"] = _build_deterministic_summary(tmp_asm_entry)
        if detail == "forensic":
            tmp_asm_entry["evidence"] = {"source_snapshot": _sanitize_snapshot(asm_raw_in)}
        return tmp_asm_entry, asm_ok, asm_intent_ok

    if raw.get("model_type") == "assembly":
        child_map = child_sources or {}
        hash_to_doc_key: dict[str, str] = {}
        name_to_doc_key: dict[str, str] = {}
        name_to_doc_key_lower: dict[str, str] = {}
        # Pre-seed hash_to_doc_key for root so self-references resolve as cycles
        active_hashes: set[str] = {snapshot_digest}
        # Register any provided child sources deterministically, then build root
        for raw_name, child_raw in sorted(child_map.items()):
            _register_child_recursive(
                raw_name,
                child_raw,
                child_map=child_map,
                hash_to_doc_key=hash_to_doc_key,
                name_to_doc_key=name_to_doc_key,
                name_to_doc_key_lower=name_to_doc_key_lower,
                active_hashes=active_hashes,
            )
        _, root_ok, root_intent_ok = _build_assembly_doc_recursive(
            raw,
            asm_key=root_key,
            child_map=child_map,
            hash_to_doc_key=hash_to_doc_key,
            name_to_doc_key=name_to_doc_key,
            name_to_doc_key_lower=name_to_doc_key_lower,
            active_hashes=active_hashes,
            asm_source_sha256=source_sha256,
        )
        overall_ok = overall_ok and root_ok
        overall_intent_ok = overall_intent_ok and root_intent_ok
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
            source_inspection=source_inspection,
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


def validate_creo_analysis_doc(
    doc: Any,
    *,
    run_compile_preflight: bool = True,
    require_baseline: bool = True,
    max_bytes: int = MAX_IR_FILE_BYTES,
) -> dict[str, Any]:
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
    size_info = check_analysis_size_budget(doc, max_bytes=max_bytes)
    if not size_info["within_limit"]:
        errors.append(
            {
                "code": "DOCUMENT_SIZE_LIMIT_EXCEEDED",
                "message": (
                    f"creo-analysis/1 UTF-8 size {size_info['total_bytes']} bytes exceeds "
                    f"limit {size_info['limit_bytes']} bytes."
                ),
                "total_bytes": size_info["total_bytes"],
                "limit_bytes": size_info["limit_bytes"],
                "per_document_bytes": size_info["per_document_bytes"],
            }
        )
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
            "size_info": size_info,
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
    if not isinstance(reqs, dict):
        errors.append(
            {"code": "INVALID_REQUIREMENTS", "message": "payload.requirements must be an object."}
        )
        reqs = {}
    else:
        req_units = reqs.get("units")
        if req_units is not None and req_units != "meters":
            errors.append(
                {
                    "code": "INVALID_REQUIREMENTS_UNITS",
                    "message": f"payload.requirements.units must be 'meters', got {req_units!r}.",
                }
            )
        req_gs = reqs.get("graph_schema")
        if req_gs is not None and req_gs not in ALLOWED_SCHEMA_VERSIONS:
            errors.append(
                {
                    "code": "UNSUPPORTED_GRAPH_SCHEMA",
                    "message": f"Unsupported payload.requirements.graph_schema={req_gs!r}.",
                }
            )
        for bk in ("require_intent", "allow_approximation", "require_baseline"):
            if bk in reqs and not isinstance(reqs[bk], bool):
                errors.append(
                    {
                        "code": "INVALID_REQUIREMENTS_FLAG",
                        "message": f"payload.requirements.{bk} must be boolean.",
                    }
                )
    eff_require_baseline = reqs.get("require_baseline", require_baseline)
    allow_approx = bool(reqs.get("allow_approximation", False))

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
            "size_info": size_info,
            "native_called": False,
        }

    baseline_complete = True

    def _has_required_baseline(entry: Mapping[str, Any]) -> tuple[bool, str]:
        gkind = _infer_doc_geometry_kind(entry)
        bl = entry.get("baseline")
        if gkind == "assembly":
            return True, gkind
        if not isinstance(bl, Mapping):
            return False, gkind
        if gkind == "surface":
            area = bl.get("surface_area_m2")
            return (is_finite_number(area) and float(area) > 0.0), gkind
        vol = bl.get("volume_m3")
        return (is_finite_number(vol) and float(vol) > 0.0), gkind

    def _check_part_doc(dk: str, entry: dict[str, Any]) -> None:
        nonlocal baseline_complete
        g = (entry.get("ir") or {}).get("graph") if isinstance(entry.get("ir"), dict) else None
        diag = entry.get("diagnostics") or {}
        if diag.get("approximation_used") is True and not allow_approx:
            gaps.append(
                {
                    "doc_key": dk,
                    "code": "UNAPPROVED_APPROXIMATION",
                    "message": (
                        f"Document '{dk}' uses approximation, but "
                        "payload.requirements.allow_approximation is false."
                    ),
                }
            )
        has_bl, gkind = _has_required_baseline(entry)
        if not has_bl:
            baseline_complete = False
            if eff_require_baseline:
                gaps.append(
                    {
                        "doc_key": dk,
                        "code": "MISSING_REQUIRED_BASELINE",
                        "message": (
                            f"Document '{dk}' (geometry_kind={gkind!r}) lacks a required source baseline "
                            f"({'surface_area_m2' if gkind == 'surface' else 'volume_m3'})."
                        ),
                    }
                )
        if run_compile_preflight and isinstance(g, dict) and not errors:
            if reqs.get("units") == "meters" and g.get("units") != "meters":
                errors.append(
                    {
                        "doc_key": dk,
                        "code": "UNITS_MISMATCH",
                        "message": f"Document '{dk}' graph units={g.get('units')!r} != 'meters'.",
                    }
                )
                return
            rep = validate_profile(g)
            errors.extend(_annotate_doc_issues(rep.errors, dk))
            gaps.extend(_annotate_doc_issues(rep.gaps, dk))
            warnings.extend(_annotate_doc_issues(rep.warnings, dk))
            if not rep.errors and not rep.gaps:
                try:
                    compile_sw_graph(g)
                    if reqs.get("require_intent") is True:
                        unchanged = _check_plan_unchanged_without_intent(g)
                        if unchanged is True:
                            gaps.append(
                                {
                                    "doc_key": dk,
                                    "code": "INTENT_NOT_PRESERVED",
                                    "message": "require_intent=true failed: compiled plan is unchanged without constraints/dimensions.",
                                }
                            )
                except CrossCADCompilationError as exc:
                    errors.extend(_annotate_doc_issues(exc.errors, dk))
                    gaps.extend(_annotate_doc_issues(exc.gaps, dk))
                    warnings.extend(_annotate_doc_issues(exc.warnings, dk))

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
                    visited_parts: set[str] = set()
                    p_sha = str((integrity or {}).get("payload_sha256") or "")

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
                        sub_registry: dict[str, dict[str, Any]] = {}
                        for n in asm_g.get("nodes") or []:
                            if not isinstance(n, dict) or n.get("type") != "component":
                                continue
                            src = n.get("source")
                            if isinstance(src, dict) and (
                                "path" in src or "file_path" in src or "resolved_path" in src
                            ):
                                errors.append(
                                    {
                                        "doc_key": asm_key,
                                        "node_id": n.get("id"),
                                        "code": "EXTERNAL_REFERENCE_FORBIDDEN",
                                        "message": (
                                            f"Component '{n.get('id')}' in '{asm_key}' must use "
                                            "source.doc_key only; external paths are forbidden in creo-analysis/1."
                                        ),
                                    }
                                )
                                continue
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
                                elif ck not in visited_parts:
                                    visited_parts.add(ck)
                                    _check_part_doc(ck, child_entry)
                                sub_registry[ck] = {
                                    "model_id": hashlib.sha256(
                                        f"creo-analysis-preflight:{p_sha}:{ck}".encode("utf-8")
                                    ).hexdigest()[:32]
                                }
                        if run_compile_preflight and not errors:
                            # Compile only when every referenced child resolved cleanly
                            if all(
                                (
                                    isinstance(n.get("source"), dict)
                                    and isinstance(n["source"].get("doc_key"), str)
                                    and n["source"]["doc_key"] in sub_registry
                                )
                                for n in (asm_g.get("nodes") or [])
                                if isinstance(n, dict) and n.get("type") == "component"
                            ):
                                try:
                                    compiled_asm = compile_assembly_fixed(asm_g, sub_registry)
                                    warnings.extend(
                                        _annotate_doc_issues(compiled_asm.warnings, asm_key)
                                    )
                                except AssemblyCompilationError as exc:
                                    errors.extend(_annotate_doc_issues(exc.errors, asm_key))
                                    gaps.extend(_annotate_doc_issues(exc.gaps, asm_key))

                    _check_asm_closure(root_key)
            else:
                _check_part_doc(root_key, root_doc)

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
        "baseline_complete": baseline_complete,
        "size_info": size_info,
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
        "analysis_geometry_kind": _infer_doc_geometry_kind(root_doc),
        "analysis_detail": doc.get("detail"),
        "analysis_payload_sha256": (doc.get("integrity") or {}).get("payload_sha256"),
        "analysis_document_count": len(payload["documents"]),
        "baseline": root_doc.get("baseline"),
        "checks": root_doc.get("checks") or [],
        "feature_map": root_doc.get("feature_map") or [],
        "approximation_used": bool((root_doc.get("diagnostics") or {}).get("approximation_used")),
        "graph": graph,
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
                p.get("node_id") == node_id
                or str(p.get("binding") or "").startswith(f"/nodes/{node_id}/")
                or str(p.get("id") or "").startswith(f"{node_id}_")
            )
        ]
        result["node_feature_map"] = [
            fm
            for fm in (entry.get("feature_map") or [])
            if isinstance(fm, dict) and node_id in (fm.get("nodes") or [])
        ]
    return result


def _unwrap_insp_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    if isinstance(raw.get("inspection"), Mapping) and raw["inspection"]:
        return dict(raw["inspection"])
    if isinstance(raw.get("data"), Mapping) and raw["data"]:
        data = raw["data"]
        if isinstance(data.get("inspection"), Mapping) and data["inspection"]:
            return dict(data["inspection"])
        return dict(data)
    if isinstance(raw.get("inspection_summary"), Mapping) and raw["inspection_summary"]:
        return dict(raw["inspection_summary"])
    return dict(raw)


def _extract_quilt_metrics(insp_data: Mapping[str, Any] | None) -> dict[str, Any]:
    """Extract area, bbox, and open/closed state from Creo ``quilts[]`` inspection records."""
    insp = _unwrap_insp_dict(insp_data)
    quilts = insp.get("quilts") if isinstance(insp.get("quilts"), list) else []
    area_sum = 0.0
    area_count = 0
    bmin: list[float] | None = None
    bmax: list[float] | None = None
    closed_flags: list[bool] = []
    for q in quilts:
        if not isinstance(q, Mapping):
            continue
        qa = q.get("area_mm2")
        if is_finite_number(qa) and float(qa) >= 0.0:
            area_sum += float(qa)
            area_count += 1
        qb = q.get("bbox_mm")
        if isinstance(qb, list) and len(qb) == 2 and is_vec3(qb[0]) and is_vec3(qb[1]):
            qmin = [float(v) for v in qb[0]]
            qmax = [float(v) for v in qb[1]]
            bmin = qmin if bmin is None else [min(bmin[i], qmin[i]) for i in range(3)]
            bmax = qmax if bmax is None else [max(bmax[i], qmax[i]) for i in range(3)]
        if isinstance(q.get("closed"), bool):
            closed_flags.append(q["closed"])
    if bmin is None or bmax is None:
        outline = insp.get("native_outline_mm")
        if (
            isinstance(outline, Mapping)
            and is_vec3(outline.get("min"))
            and is_vec3(outline.get("max"))
        ):
            bmin = [float(v) for v in outline["min"]]
            bmax = [float(v) for v in outline["max"]]
    return {
        "quilt_count": len(quilts),
        "area_mm2": area_sum if area_count > 0 else None,
        "bbox_min_mm": bmin,
        "bbox_max_mm": bmax,
        "any_closed": any(closed_flags) if closed_flags else None,
        "all_open": (all(not c for c in closed_flags) if closed_flags else None),
    }


def _surface_kind_name(surf: Mapping[str, Any]) -> str:
    raw_st = surf.get("surface_type")
    if isinstance(raw_st, str) and raw_st:
        return raw_st.strip().upper()
    raw_t = surf.get("type")
    if raw_t == _PRO_SRF_PLANE:
        return "PLANE"
    if raw_t == _PRO_SRF_CYL:
        return "CYLINDER"
    if isinstance(raw_t, str):
        return raw_t.strip().upper()
    return "UNKNOWN"


def _point_to_line_dist(pt: list[float], origin: list[float], direction: list[float]) -> float:
    d = _vec3_normalize(direction)
    if d is None:
        return float("inf")
    v = [pt[i] - origin[i] for i in range(3)]
    proj = v[0] * d[0] + v[1] * d[1] + v[2] * d[2]
    perp = [v[i] - proj * d[i] for i in range(3)]
    return _vec3_norm(perp)


def _axis_angle_deg_abs(a: list[float], b: list[float]) -> float:
    ua = _vec3_normalize(a)
    ub = _vec3_normalize(b)
    if ua is None or ub is None:
        return 180.0
    dot = abs(ua[0] * ub[0] + ua[1] * ub[1] + ua[2] * ub[2])
    dot = min(1.0, max(0.0, dot))
    return math.degrees(math.acos(dot))


def evaluate_local_checks(
    checks: list[dict[str, Any]],
    inspection_data: dict[str, Any] | None,
    mass_props: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate local geometry ``checks[]`` against Creo inspection & mass properties.

    Returns ``PASS``, ``FAIL``, or ``MISSING_EVIDENCE`` per check; NEVER treats
    missing surface records or synthetic stubs lacking geometry as ``PASS``.
    """
    insp = _unwrap_insp_dict(inspection_data)
    mp = dict(mass_props) if isinstance(mass_props, Mapping) else {}
    surfaces = insp.get("surfaces") if isinstance(insp.get("surfaces"), list) else None
    bb_raw = insp.get("bounding_box_mm")
    has_bb = (
        isinstance(bb_raw, Mapping) and is_vec3(bb_raw.get("min")) and is_vec3(bb_raw.get("max"))
    )
    bmin = [float(v) for v in bb_raw["min"]] if has_bb else None  # type: ignore[index]
    bmax = [float(v) for v in bb_raw["max"]] if has_bb else None  # type: ignore[index]
    qm = _extract_quilt_metrics(insp)
    area_mm2 = mp.get("surface_area_mm2")
    if not is_finite_number(area_mm2) or float(area_mm2) <= 0.0:
        area_mm2 = insp.get("total_surface_area_mm2")
    if (not is_finite_number(area_mm2) or float(area_mm2) <= 0.0) and qm["area_mm2"] is not None:
        area_mm2 = qm["area_mm2"]
    area_mm2_f = float(area_mm2) if is_finite_number(area_mm2) else None
    if bmin is None or bmax is None:
        if qm["bbox_min_mm"] is not None and qm["bbox_max_mm"] is not None:
            bmin = qm["bbox_min_mm"]
            bmax = qm["bbox_max_mm"]

    results: list[dict[str, Any]] = []
    failed_checks: list[str] = []
    missing_checks: list[str] = []
    axis_idx_map = {"x": 0, "y": 1, "z": 2}

    for chk in checks:
        if not isinstance(chk, Mapping):
            continue
        cid = str(chk.get("check_id") or "unnamed_check")
        kind = str(chk.get("kind") or "")
        required = bool(chk.get("required", True))
        expected = chk.get("expected") if isinstance(chk.get("expected"), Mapping) else {}
        tol_raw = chk.get("tolerance", 0.01)
        tol_mm = float(tol_raw) if is_finite_number(tol_raw) else 0.01

        entry: dict[str, Any] = {
            "check_id": cid,
            "kind": kind,
            "required": required,
            "status": "MISSING_EVIDENCE",
            "expected": dict(expected),
            "measured": None,
            "delta": None,
            "tolerance": tol_raw,
        }

        if kind == "hole_cylinder":
            exp_center = expected.get("center_mm")
            exp_axis = expected.get("axis")
            exp_r = expected.get("radius_mm")
            exp_through = bool(expected.get("through", False))
            exp_min_span = expected.get("min_span_mm")
            if not (is_vec3(exp_center) and is_vec3(exp_axis) and is_finite_number(exp_r)):
                entry["reason"] = "INVALID_CHECK_EXPECTATION"
            elif surfaces is None:
                entry["reason"] = "INSPECTION_SURFACES_MISSING"
            else:
                cyls = [
                    s
                    for s in surfaces
                    if isinstance(s, Mapping) and _surface_kind_name(s) == "CYLINDER"
                ]
                geom_cyls = [
                    s
                    for s in cyls
                    if is_vec3(s.get("origin"))
                    and is_vec3(s.get("axis"))
                    and is_finite_number(s.get("radius"))
                ]
                if not geom_cyls:
                    entry["reason"] = (
                        "CYLINDER_GEOMETRY_FIELDS_MISSING" if cyls else "NO_CYLINDER_SURFACE_FOUND"
                    )
                else:
                    best = None
                    for s in geom_cyls:
                        s_orig = [float(v) for v in s["origin"]]
                        s_axis = [float(v) for v in s["axis"]]
                        s_r = float(s["radius"])
                        ang_err = _axis_angle_deg_abs(s_axis, [float(v) for v in exp_axis])
                        ctr_err = _point_to_line_dist(
                            s_orig, [float(v) for v in exp_center], [float(v) for v in exp_axis]
                        )
                        r_err = abs(s_r - float(exp_r))
                        score = (ang_err > 1.0, ctr_err + r_err)
                        if best is None or score < best[0]:
                            best = (score, s, ang_err, ctr_err, r_err, s_orig, s_r)
                    assert best is not None
                    _, s_best, ang_err, ctr_err, r_err, s_orig, s_r = best
                    span_val = (
                        float(s_best["axis_span_mm"])
                        if is_finite_number(s_best.get("axis_span_mm"))
                        else None
                    )
                    through_ok = True
                    if exp_through and is_finite_number(exp_min_span):
                        if span_val is None:
                            through_ok = True  # span field optional on older captures
                        else:
                            through_ok = span_val >= float(exp_min_span) - tol_mm
                    entry["measured"] = {
                        "origin_mm": s_orig,
                        "radius_mm": s_r,
                        "axis_span_mm": span_val,
                    }
                    entry["delta"] = {
                        "center_offset_mm": round(ctr_err, 6),
                        "radius_error_mm": round(r_err, 6),
                        "axis_angle_deg": round(ang_err, 6),
                    }
                    if ang_err <= 1.0 and ctr_err <= tol_mm and r_err <= tol_mm and through_ok:
                        entry["status"] = "PASS"
                        entry["reason"] = None
                    else:
                        entry["status"] = "FAIL"
                        if not through_ok:
                            entry["reason"] = "HOLE_NOT_THROUGH"
                        elif ctr_err > tol_mm:
                            entry["reason"] = "HOLE_CENTER_OUT_OF_TOLERANCE"
                        elif r_err > tol_mm:
                            entry["reason"] = "HOLE_RADIUS_OUT_OF_TOLERANCE"
                        else:
                            entry["reason"] = "HOLE_AXIS_OUT_OF_TOLERANCE"

        elif kind == "plate_thickness":
            ax = axis_idx_map.get(str(expected.get("axis") or "").lower())
            exp_t = expected.get("thickness_mm")
            if ax is None or not is_finite_number(exp_t):
                entry["reason"] = "INVALID_CHECK_EXPECTATION"
            elif bmin is None or bmax is None:
                entry["reason"] = "BBOX_MISSING"
            else:
                meas_t = bmax[ax] - bmin[ax]
                delta = abs(meas_t - float(exp_t))
                entry["measured"] = {"thickness_mm": round(meas_t, 6)}
                entry["delta"] = {"abs_mm": round(delta, 6)}
                if delta <= tol_mm:
                    entry["status"] = "PASS"
                    entry["reason"] = None
                else:
                    entry["status"] = "FAIL"
                    entry["reason"] = "PLATE_THICKNESS_OUT_OF_TOLERANCE"

        elif kind == "stop_face":
            ax = axis_idx_map.get(str(expected.get("axis") or "").lower())
            exp_coord = expected.get("plane_coord_mm")
            if ax is None or not is_finite_number(exp_coord):
                entry["reason"] = "INVALID_CHECK_EXPECTATION"
            elif bmin is None or bmax is None:
                entry["reason"] = "BBOX_MISSING"
            else:
                # Check extreme bbox coord along stop axis (or matching planar face)
                candidates = [bmin[ax], bmax[ax]]
                if surfaces is not None:
                    exp_n = expected.get("normal")
                    for s in surfaces:
                        if not isinstance(s, Mapping) or _surface_kind_name(s) != "PLANE":
                            continue
                        if is_vec3(s.get("origin")) and is_vec3(s.get("normal")):
                            if not is_vec3(exp_n) or (
                                _axis_angle_deg_abs(
                                    [float(v) for v in s["normal"]], [float(v) for v in exp_n]
                                )
                                <= 1.0
                            ):
                                candidates.append(float(s["origin"][ax]))
                nearest = min(candidates, key=lambda c: abs(c - float(exp_coord)))
                delta = abs(nearest - float(exp_coord))
                entry["measured"] = {"plane_coord_mm": round(nearest, 6)}
                entry["delta"] = {"abs_mm": round(delta, 6)}
                if delta <= tol_mm:
                    entry["status"] = "PASS"
                    entry["reason"] = None
                else:
                    entry["status"] = "FAIL"
                    entry["reason"] = "STOP_FACE_OUT_OF_TOLERANCE"

        elif kind == "surface_boundary":
            rel_tol = float(tol_raw.get("rel_area", 1e-4)) if isinstance(tol_raw, Mapping) else 1e-4
            abs_tol = float(tol_raw.get("abs_mm", 0.01)) if isinstance(tol_raw, Mapping) else tol_mm
            sb_fails: list[str] = []
            sb_missing: list[str] = []
            measured: dict[str, Any] = {}
            deltas: dict[str, Any] = {}
            if is_finite_number(expected.get("surface_area_mm2")):
                if area_mm2_f is None:
                    sb_missing.append("surface_area_mm2")
                else:
                    ea = float(expected["surface_area_mm2"])
                    rel_e = abs(area_mm2_f - ea) / max(abs(ea), 1e-30)
                    measured["surface_area_mm2"] = round(area_mm2_f, 6)
                    deltas["area_rel_error"] = rel_e
                    if rel_e > rel_tol:
                        sb_fails.append("AREA_OUT_OF_TOLERANCE")
            if is_vec3(expected.get("bbox_min_mm")) and is_vec3(expected.get("bbox_max_mm")):
                if bmin is None or bmax is None:
                    sb_missing.append("bbox")
                else:
                    ebmin = [float(v) for v in expected["bbox_min_mm"]]
                    ebmax = [float(v) for v in expected["bbox_max_mm"]]
                    b_err = max(
                        max(abs(bmin[i] - ebmin[i]), abs(bmax[i] - ebmax[i])) for i in range(3)
                    )
                    measured["bbox_min_mm"] = bmin
                    measured["bbox_max_mm"] = bmax
                    deltas["bbox_max_abs_mm"] = round(b_err, 6)
                    if b_err > abs_tol:
                        sb_fails.append("BBOX_OUT_OF_TOLERANCE")
            if expected.get("open_ends") is True:
                if surfaces:
                    plane_caps = [
                        s
                        for s in surfaces
                        if isinstance(s, Mapping) and _surface_kind_name(s) == "PLANE"
                    ]
                    cyls = [
                        s
                        for s in surfaces
                        if isinstance(s, Mapping)
                        and _surface_kind_name(s) == "CYLINDER"
                        and is_finite_number(s.get("radius"))
                    ]
                    measured["planar_cap_count"] = len(plane_caps)
                    if plane_caps:
                        sb_fails.append("UNEXPECTED_END_CAP")
                    if is_finite_number(expected.get("cylinder_radius_mm")):
                        if not cyls:
                            sb_missing.append("cylinder_radius_mm")
                        else:
                            er = float(expected["cylinder_radius_mm"])
                            r_err = min(abs(float(s["radius"]) - er) for s in cyls)
                            deltas["cylinder_radius_err_mm"] = round(r_err, 6)
                            if r_err > abs_tol:
                                sb_fails.append("CYLINDER_RADIUS_OUT_OF_TOLERANCE")
                elif qm["quilt_count"] > 0:
                    measured["quilt_count"] = qm["quilt_count"]
                    measured["quilt_any_closed"] = qm["any_closed"]
                    if qm["any_closed"] is True:
                        sb_fails.append("UNEXPECTED_CLOSED_QUILT")
                    elif qm["all_open"] is not True:
                        sb_missing.append("quilt_open_state")
                else:
                    sb_missing.append("surfaces")
            entry["measured"] = measured or None
            entry["delta"] = deltas or None
            if sb_fails:
                entry["status"] = "FAIL"
                entry["reason"] = sb_fails[0]
                entry["failed_subchecks"] = sb_fails
            elif sb_missing:
                entry["status"] = "MISSING_EVIDENCE"
                entry["reason"] = "MISSING_" + "_".join(sb_missing).upper()
            else:
                entry["status"] = "PASS"
                entry["reason"] = None

        elif kind == "assembly_instances":
            comps = insp.get("components") if isinstance(insp.get("components"), list) else None
            exp_cnt = expected.get("instance_count")
            if comps is None:
                entry["reason"] = "INSPECTION_COMPONENTS_MISSING"
            elif isinstance(exp_cnt, int):
                entry["measured"] = {"instance_count": len(comps)}
                entry["delta"] = {"count_diff": len(comps) - exp_cnt}
                if len(comps) == exp_cnt:
                    entry["status"] = "PASS"
                    entry["reason"] = None
                else:
                    entry["status"] = "FAIL"
                    entry["reason"] = "INSTANCE_COUNT_MISMATCH"
        elif kind == "region_selection":
            from creo_mechdog.crosscad.regions import measure_reopened_regions

            entry["reason"] = "TARGET_SECTION_MISSING"
            if insp.get("healthy") is False:
                entry.update(status="FAIL", reason="MODEL_UNHEALTHY")
            else:
                measure_reopened_regions(entry, chk, insp)
        else:
            entry["reason"] = f"UNSUPPORTED_CHECK_KIND:{kind}"

        if required:
            if entry["status"] == "FAIL":
                failed_checks.append(cid)
            elif entry["status"] == "MISSING_EVIDENCE":
                missing_checks.append(cid)
        results.append(entry)

    return {
        "checks": results,
        "all_required_passed": (not failed_checks and not missing_checks),
        "failed_checks": failed_checks,
        "missing_checks": missing_checks,
    }


def _extract_surface_metrics(
    baseline: Mapping[str, Any],
    mass_props: Mapping[str, Any],
    inspection: Mapping[str, Any],
    *,
    area_rel_tol: float = 1e-4,
    bbox_abs_mm_tol: float = 0.01,
) -> dict[str, Any]:
    insp = _unwrap_insp_dict(inspection)
    qm = _extract_quilt_metrics(insp)
    metrics: dict[str, dict[str, Any]] = {
        "volume": {"status": "NOT_APPLICABLE", "reason": "pure_surface_model"},
        "cg": {"status": "NOT_APPLICABLE", "reason": "pure_surface_model"},
        "principal_inertia": {"status": "NOT_APPLICABLE", "reason": "pure_surface_model"},
    }
    exp_area_m2 = baseline.get("surface_area_m2")
    act_area_mm2 = mass_props.get("surface_area_mm2")
    if not is_finite_number(act_area_mm2) or float(act_area_mm2) <= 0.0:
        act_area_mm2 = insp.get("total_surface_area_mm2")
    if (not is_finite_number(act_area_mm2) or float(act_area_mm2) <= 0.0) and qm[
        "area_mm2"
    ] is not None:
        act_area_mm2 = qm["area_mm2"]
    if is_finite_number(exp_area_m2) and is_finite_number(act_area_mm2):
        ea = float(exp_area_m2) * 1e6
        aa = float(act_area_mm2)
        rel_e = abs(aa - ea) / max(abs(ea), 1e-30)
        metrics["surface_area"] = {
            "status": "PASS" if rel_e <= area_rel_tol else "FAIL",
            "reason": None if rel_e <= area_rel_tol else "surface_area_rel_exceeded",
            "expected_mm2": ea,
            "measured_mm2": aa,
            "rel_error": rel_e,
            "tolerance_rel": area_rel_tol,
        }
    else:
        metrics["surface_area"] = {
            "status": "UNKNOWN",
            "reason": "surface_area_missing",
        }
    bb_exp = baseline.get("bbox")
    bb_act = insp.get("bounding_box_mm")
    amin: list[float] | None = None
    amax: list[float] | None = None
    if isinstance(bb_act, Mapping) and is_vec3(bb_act.get("min")) and is_vec3(bb_act.get("max")):
        amin = [float(v) for v in bb_act["min"]]
        amax = [float(v) for v in bb_act["max"]]
    elif qm["bbox_min_mm"] is not None and qm["bbox_max_mm"] is not None:
        amin = qm["bbox_min_mm"]
        amax = qm["bbox_max_mm"]
    if (
        isinstance(bb_exp, Mapping)
        and is_vec3(bb_exp.get("min_m"))
        and is_vec3(bb_exp.get("max_m"))
        and amin is not None
        and amax is not None
    ):
        emin = [float(v) * 1000.0 for v in bb_exp["min_m"]]
        emax = [float(v) * 1000.0 for v in bb_exp["max_m"]]
        per_axis = [max(abs(amin[i] - emin[i]), abs(amax[i] - emax[i])) for i in range(3)]
        max_abs = max(per_axis)
        metrics["bbox"] = {
            "status": "PASS" if max_abs <= bbox_abs_mm_tol else "FAIL",
            "reason": None if max_abs <= bbox_abs_mm_tol else "bbox_abs_exceeded",
            "per_axis_abs_mm": per_axis,
            "max_abs_mm": max_abs,
            "tolerance_abs_mm": bbox_abs_mm_tol,
        }
    else:
        metrics["bbox"] = {"status": "UNKNOWN", "reason": "bbox_missing"}
    failed = [k for k, v in metrics.items() if v["status"] == "FAIL"]
    unknown = [k for k, v in metrics.items() if v["status"] == "UNKNOWN"]
    if failed:
        verdict = "failed"
        reason_code = "METRIC_OUT_OF_TOLERANCE"
    elif unknown:
        verdict = "failed"
        reason_code = "METRIC_UNKNOWN"
    else:
        verdict = "geometry_equivalent"
        reason_code = None
    return {
        "verdict": verdict,
        "reason_code": reason_code,
        "failed_metrics": failed,
        "unknown_metrics": unknown,
        "metrics": metrics,
        "topology": None,
    }


def _effective_checks_for_entry(
    entry: Mapping[str, Any], geometry_kind: str
) -> list[dict[str, Any]]:
    graph = (entry.get("ir") or {}).get("graph") if isinstance(entry.get("ir"), Mapping) else None
    baseline = entry.get("baseline") if isinstance(entry.get("baseline"), Mapping) else None
    fmap = entry.get("feature_map") if isinstance(entry.get("feature_map"), list) else None
    derived = _build_local_checks(graph, baseline, fmap, geometry_kind=geometry_kind)
    # Re-derive every mandatory check even if only one check was stripped.
    checks = {x["check_id"]: dict(x) for x in derived}
    for x in entry.get("checks") or []:
        if not isinstance(x, Mapping):
            continue
        key = x.get("check_id")
        checks[key] = {**x, **checks.get(key, {})}
    anchors = {
        n.get("id"): n.get("region_anchors")
        for n in (graph or {}).get("nodes", [])
        if isinstance(n, Mapping)
    }
    for check in checks.values():
        if check.get("kind") == "region_selection":
            check["anchors"] = anchors.get(check.get("target_node_id"))
            # Legacy envelopes round selected area to six decimals in mm².
            check.setdefault("area_tolerance_mm2", 1e-6)
    return list(checks.values())


def build_verification_report(
    doc: dict[str, Any],
    verification_result: dict[str, Any],
    *,
    input_sha256: str | None = None,
    job_receipt: dict[str, Any] | None = None,
    target_version: str | None = None,
    worker_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Build a standalone ``creo-verification-report/1`` JSON dict separate from input JSON."""
    payload = doc.get("payload") if isinstance(doc, Mapping) else {}
    integrity = doc.get("integrity") if isinstance(doc, Mapping) else {}
    jr = job_receipt if isinstance(job_receipt, Mapping) else {}
    inner = jr.get("result") if isinstance(jr.get("result"), Mapping) else jr
    cmp_block = (
        verification_result.get("comparison")
        if isinstance(verification_result.get("comparison"), Mapping)
        else {}
    )
    local_block = (
        verification_result.get("local_checks")
        if isinstance(verification_result.get("local_checks"), Mapping)
        else {}
    )
    return {
        "schema_version": VERIFICATION_REPORT_SCHEMA_VERSION,
        "status": verification_result.get("status"),
        "reason": verification_result.get("reason"),
        "verdict": verification_result.get("verdict"),
        "input_sha256": input_sha256,
        "payload_sha256": integrity.get("payload_sha256")
        if isinstance(integrity, Mapping)
        else None,
        "doc_key": verification_result.get("doc_key")
        or (payload.get("root") if isinstance(payload, Mapping) else None),
        "geometry_kind": verification_result.get("geometry_kind"),
        "job_id": verification_result.get("job_id") or jr.get("job_id"),
        "model_id": verification_result.get("model_id") or jr.get("model_id"),
        "revision": verification_result.get("revision")
        if verification_result.get("revision") is not None
        else jr.get("revision"),
        "source": doc.get("source") if isinstance(doc, Mapping) else None,
        "target_version": target_version,
        "worker_fingerprint": worker_fingerprint,
        "reload_evidence": {
            "saved_file_reloaded_and_verified": (
                verification_result.get("saved_file_reloaded_and_verified")
                if verification_result.get("saved_file_reloaded_and_verified") is not None
                else (
                    inner.get("saved_file_reloaded_and_verified")
                    if isinstance(inner, Mapping)
                    else None
                )
            )
        },
        "global_metrics": cmp_block.get("metrics")
        or verification_result.get("metrics_summary")
        or {},
        "local_checks": local_block.get("checks") or [],
        "missing_evidence": {
            "metrics": list(verification_result.get("missing_metrics") or []),
            "checks": list(local_block.get("missing_checks") or []),
        },
        "failed_items": {
            "metrics": list(verification_result.get("failed_metrics") or []),
            "checks": list(local_block.get("failed_checks") or []),
        },
        "intent": verification_result.get("intent", "unverified"),
        "topology": verification_result.get("topology", "unknown"),
        "mates": verification_result.get("mates", "not_requested"),
    }


def _evaluate_unified_verification(
    *,
    doc_key: str | None,
    geometry_kind: str,
    baseline: Mapping[str, Any] | None,
    gb: GeometricBaseline | None,
    checks: list[dict[str, Any]],
    measurement: Mapping[str, Any],
    saved_reloaded: bool | None,
    native_executed: bool,
    expected_model_id: str | None,
    expected_revision: int | None,
    expected_job_id: str | None,
    approximation_used: bool,
    compact: bool,
    payload_sha256: str | None = None,
) -> dict[str, Any]:
    mates_state = "not_requested" if geometry_kind != "assembly" else "unverified"
    is_receipt = isinstance(measurement, Mapping) and (
        "status" in measurement or "job_id" in measurement
    )
    job_status = str(measurement.get("status") or "").lower() if is_receipt else ""
    actual_job_id = measurement.get("job_id") if is_receipt else None
    actual_model_id = measurement.get("model_id") if is_receipt else None
    actual_revision = measurement.get("revision") if is_receipt else None

    if is_receipt:
        if job_status == "busy":
            return {
                "status": "busy",
                "reason": "CHANNEL_BUSY",
                "doc_key": doc_key,
                "geometry_kind": geometry_kind,
                "job_id": actual_job_id,
                "model_id": actual_model_id,
                "revision": actual_revision,
                "intent": "unverified",
                "topology": "unknown",
                "mates": mates_state,
            }
        if job_status in ("queued", "running"):
            return {
                "status": "not_run",
                "reason": "JOB_NOT_TERMINAL",
                "doc_key": doc_key,
                "geometry_kind": geometry_kind,
                "job_id": actual_job_id,
                "model_id": actual_model_id,
                "revision": actual_revision,
                "intent": "unverified",
                "topology": "unknown",
                "mates": mates_state,
            }
        if job_status and job_status != "succeeded":
            return {
                "status": "failed",
                "reason": f"JOB_{job_status.upper()}",
                "doc_key": doc_key,
                "geometry_kind": geometry_kind,
                "job_id": actual_job_id,
                "model_id": actual_model_id,
                "revision": actual_revision,
                "intent": "unverified",
                "topology": "unknown",
                "mates": mates_state,
            }

    inner = (
        measurement["result"]
        if (
            "mass_properties" not in measurement
            and "inspection" not in measurement
            and "inspection_summary" not in measurement
            and isinstance(measurement.get("result"), Mapping)
        )
        else measurement
    )
    nested = measurement.get("result")
    sources = [measurement, nested] if isinstance(nested, Mapping) else [measurement]
    flag = "saved_file_reloaded_and_verified"
    flags = [x[flag] for x in sources if flag in x]
    eff_saved_reloaded = (
        bool(flags)
        and all(v is True for v in flags)
        and (saved_reloaded is None or saved_reloaded is True)
    )
    eff_saved_reloaded = eff_saved_reloaded and (
        job_status == "succeeded"
        and isinstance(actual_job_id, str)
        and bool(actual_job_id.strip())
        and isinstance(actual_model_id, str)
        and bool(actual_model_id.strip())
        and type(actual_revision) is int
        and actual_revision > 0
        and all(x.get("doc_key", doc_key) == doc_key for x in sources)
        and all(
            x.get(k, measurement.get(k)) == measurement.get(k)
            for x in sources
            for k in ("job_id", "model_id", "revision", "status")
        )
    )

    identity_mismatch: str | None = None
    if payload_sha256 and any(
        x.get("payload_sha256", payload_sha256) != payload_sha256 for x in sources
    ):
        identity_mismatch = "payload_sha256 mismatch"
    elif expected_model_id is not None and actual_model_id != expected_model_id:
        identity_mismatch = (
            f"model_id mismatch: expected {expected_model_id}, got {actual_model_id}"
        )
    elif expected_revision is not None and actual_revision != expected_revision:
        identity_mismatch = (
            f"revision mismatch: expected {expected_revision}, got {actual_revision}"
        )
    elif expected_job_id is not None and actual_job_id != expected_job_id:
        identity_mismatch = f"job_id mismatch: expected {expected_job_id}, got {actual_job_id}"

    mp = inner.get("mass_properties") if isinstance(inner.get("mass_properties"), Mapping) else {}
    insp = (
        inner["inspection"]
        if isinstance(inner.get("inspection"), Mapping) and inner["inspection"]
        else (
            inner["inspection_summary"]
            if isinstance(inner.get("inspection_summary"), Mapping) and inner["inspection_summary"]
            else inner
        )
    )
    if (
        not mp
        and isinstance(inner, Mapping)
        and ("volume_mm3" in inner or "surface_area_mm2" in inner or "center_of_volume_mm" in inner)
    ):
        mp = inner

    has_baseline = (
        (
            isinstance(baseline, Mapping)
            and is_finite_number(baseline.get("surface_area_m2"))
            and float(baseline["surface_area_m2"]) > 0.0
        )
        if geometry_kind == "surface"
        else (gb is not None and is_finite_number(gb.volume_m3))
    )

    # Always run numeric & local comparisons when data exists so explicit FAIL beats missing evidence.
    cmp_res: dict[str, Any] | None = None
    if has_baseline:
        if geometry_kind == "surface":
            cmp_res = _extract_surface_metrics(baseline or {}, mp, insp)
        elif gb is not None:
            meas_obj = extract_creo_measurement(dict(mp), dict(insp))
            cmp_res = compare_against_baseline(
                gb, meas_obj, native_executed=native_executed, saved_reloaded=True
            )
    local_res = (
        evaluate_local_checks(
            checks,
            {**insp, "target_model_id": actual_model_id, "target_revision": actual_revision},
            dict(mp),
        )
        if checks
        else {
            "checks": [],
            "all_required_passed": True,
            "failed_checks": [],
            "missing_checks": [],
        }
    )
    metrics_dict = (cmp_res or {}).get("metrics") or {}
    metrics_summary = {k: v.get("status") for k, v in metrics_dict.items() if isinstance(v, dict)}
    explicit_metric_fails = [k for k, st in metrics_summary.items() if st == "FAIL"]
    missing_metrics = [k for k, st in metrics_summary.items() if st == "UNKNOWN"]
    local_fails = list(local_res.get("failed_checks") or [])
    local_missing = list(local_res.get("missing_checks") or [])

    out: dict[str, Any] = {
        "doc_key": doc_key,
        "geometry_kind": geometry_kind,
        "embedded_baseline_present": has_baseline,
        "payload_sha256": payload_sha256,
        "job_id": actual_job_id,
        "model_id": actual_model_id,
        "revision": actual_revision,
        "saved_file_reloaded_and_verified": eff_saved_reloaded,
        "verdict": (cmp_res or {}).get("verdict"),
        "intent": "unverified",
        "topology": (
            "match"
            if (cmp_res or {}).get("verdict") == "strict_topology_pass"
            else (
                "unknown"
                if (not cmp_res or (cmp_res or {}).get("reason_code") == "METRIC_UNKNOWN")
                else "different_or_unchecked"
            )
        ),
        "mates": mates_state,
        "metrics_summary": metrics_summary,
    }
    vol_metric = metrics_dict.get("volume")
    if isinstance(vol_metric, dict) and is_finite_number(vol_metric.get("rel_error")):
        out["volume_rel_error"] = float(vol_metric["rel_error"])

    # Verdict precedence: explicit FAIL > missing evidence / unverified > geometry_verified
    if explicit_metric_fails or local_fails:
        out["status"] = "failed"
        if explicit_metric_fails and local_fails:
            out["reason"] = "METRIC_AND_LOCAL_CHECK_FAILED"
        elif local_fails:
            out["reason"] = "LOCAL_CHECK_FAILED"
        else:
            out["reason"] = (cmp_res or {}).get("reason_code") or "METRIC_OUT_OF_TOLERANCE"
        if explicit_metric_fails:
            out["failed_metrics"] = explicit_metric_fails
        if local_fails:
            out["failed_checks"] = local_fails
    elif not native_executed:
        out["status"] = "analysis_only"
        out["reason"] = "NOT_EXECUTED"
    elif approximation_used:
        out["status"] = "failed"
        out["reason"] = "APPROXIMATION_NOT_VERIFIED_AS_EXACT"
    elif not has_baseline:
        out["status"] = "built_unverified"
        out["reason"] = "EMBEDDED_BASELINE_MISSING"
    elif identity_mismatch is not None:
        out["status"] = "built_unverified"
        out["reason"] = "EVIDENCE_IDENTITY_MISMATCH"
        out["identity_mismatch"] = identity_mismatch
    elif not eff_saved_reloaded:
        out["status"] = "built_unverified"
        out["reason"] = "SAVED_RELOAD_NOT_VERIFIED"
    elif missing_metrics:
        out["status"] = "built_unverified"
        out["reason"] = "MEASUREMENT_INCOMPLETE"
        out["missing_metrics"] = missing_metrics
        out["hint"] = (
            "Run creo_get_mass_properties + creo_inspect_model and verify via "
            "'python -m creo_mechdog.crosscad verify'."
        )
    elif geometry_kind == "assembly" and not local_missing:
        out.update(status="built_unverified", reason="INSTANCE_REFERENCES_AND_POSES_REQUIRED")
    elif local_missing:
        out["status"] = "built_unverified"
        out["reason"] = "LOCAL_CHECK_EVIDENCE_MISSING"
        out["missing_checks"] = local_missing
        out["hint"] = (
            "Run creo_inspect_model(detail='full') so surface geometry is available for local checks."
        )
    else:
        out["status"] = "geometry_verified"
        out["reason"] = None

    if not compact:
        if cmp_res is not None:
            out["comparison"] = cmp_res
        out["local_checks"] = local_res
    elif checks:
        out["local_checks_summary"] = {
            "total": len(local_res["checks"]),
            "failed": local_fails,
            "missing": local_missing,
            "all_required_passed": local_res["all_required_passed"],
        }
    return out


def verify_analysis_baseline(
    doc: dict[str, Any],
    measurement: dict[str, Any],
    *,
    doc_key: str | None = None,
    native_executed: bool = True,
    saved_reloaded: bool | None = None,
    expected_model_id: str | None = None,
    expected_revision: int | None = None,
    expected_job_id: str | None = None,
    source_evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare a target measurement against the baseline and local checks in ``creo-analysis/1``."""
    payload = doc.get("payload") or {}
    docs = payload.get("documents") or {}
    target_key = doc_key or payload.get("root")
    if target_key not in docs:
        raise ValueError(f"Document key {target_key!r} not found in payload.documents")
    entry = docs[target_key]
    geometry_kind = _infer_doc_geometry_kind(entry)
    baseline = entry.get("baseline") if isinstance(entry.get("baseline"), Mapping) else None
    if (
        geometry_kind == "assembly"
        and source_evidence is not None
        and baseline
        and baseline.get("inertia_com_kg_m2") is None
    ):
        from creo_mechdog.crosscad.reload_evidence import source_inertia

        baseline = {**baseline, **source_inertia(entry, source_evidence)}
    gb = (
        creo_baseline_to_geometric(dict(baseline))
        if isinstance(baseline, Mapping) and is_finite_number(baseline.get("volume_m3"))
        else None
    )
    checks = _effective_checks_for_entry(entry, geometry_kind)
    approx_used = bool((entry.get("diagnostics") or {}).get("approximation_used"))
    return _evaluate_unified_verification(
        doc_key=target_key,
        payload_sha256=canonical_payload_sha256(payload),
        geometry_kind=geometry_kind,
        baseline=baseline,
        gb=gb,
        checks=checks,
        measurement=measurement if isinstance(measurement, Mapping) else {},
        saved_reloaded=saved_reloaded,
        native_executed=native_executed,
        expected_model_id=expected_model_id,
        expected_revision=expected_revision,
        expected_job_id=expected_job_id,
        approximation_used=approx_used,
        compact=False,
    )


def _verify_gb_against_job_result(
    gb: GeometricBaseline | None,
    job_result: dict[str, Any],
    *,
    doc_key: str | None,
    kind: str = "part",
    geometry_kind: str | None = None,
    baseline: Mapping[str, Any] | None = None,
    checks: list[dict[str, Any]] | None = None,
    compact: bool = True,
    payload_sha256: str | None = None,
    expected_model_id: str | None = None,
    expected_revision: int | None = None,
    expected_job_id: str | None = None,
    approximation_used: bool = False,
) -> dict[str, Any]:
    eff_gkind = geometry_kind or ("assembly" if kind == "assembly" else "part")
    return _evaluate_unified_verification(
        doc_key=doc_key,
        geometry_kind=eff_gkind,
        baseline=baseline,
        gb=gb,
        checks=list(checks or []),
        payload_sha256=payload_sha256,
        measurement=job_result if isinstance(job_result, Mapping) else {},
        saved_reloaded=None,
        native_executed=True,
        expected_model_id=expected_model_id,
        expected_revision=expected_revision,
        expected_job_id=expected_job_id,
        approximation_used=approximation_used,
        compact=compact,
    )


def verify_embedded_baseline_from_job_result(
    analysis_meta: dict[str, Any],
    job_result: dict[str, Any],
    *,
    compact: bool = True,
    expected_model_id: str | None = None,
    expected_revision: int | None = None,
    expected_job_id: str | None = None,
) -> dict[str, Any]:
    """Verify an embedded ``creo-analysis/1`` baseline + local checks against a job receipt.

    Never alters execution status; returns a six-state verdict dictionary safe to
    embed under ``ir_compilation["creo_analysis"]["baseline_verification"]`` and
    ``creo_get_job(...)["baseline_verification"]``.
    """
    doc_key = analysis_meta.get("analysis_root") or analysis_meta.get("doc_key")
    baseline = analysis_meta.get("baseline")
    kind = str(analysis_meta.get("analysis_root_kind") or analysis_meta.get("kind") or "part")
    gkind = analysis_meta.get("analysis_geometry_kind") or analysis_meta.get("geometry_kind")
    if gkind is None:
        gkind = _infer_doc_geometry_kind(
            {
                "kind": kind,
                "baseline": baseline,
                "ir": {"graph": analysis_meta.get("graph")},
            }
        )
    gb = (
        creo_baseline_to_geometric(baseline)
        if isinstance(baseline, dict) and is_finite_number(baseline.get("volume_m3"))
        else None
    )
    checks = _effective_checks_for_entry(
        {
            "kind": kind,
            "geometry_kind": gkind,
            "baseline": baseline,
            "checks": analysis_meta.get("checks") or [],
            "ir": {"graph": analysis_meta.get("graph")},
            "feature_map": analysis_meta.get("feature_map") or [],
        },
        gkind,
    )
    return _verify_gb_against_job_result(
        gb,
        job_result,
        doc_key=doc_key,
        kind=kind,
        payload_sha256=analysis_meta.get("analysis_payload_sha256")
        or analysis_meta.get("payload_sha256"),
        geometry_kind=gkind,
        baseline=baseline if isinstance(baseline, Mapping) else None,
        checks=checks,
        compact=compact,
        expected_model_id=expected_model_id,
        expected_revision=expected_revision,
        expected_job_id=expected_job_id,
        approximation_used=bool(analysis_meta.get("approximation_used")),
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
