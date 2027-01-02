"""FEAT-299 Design Intent Graph synthesis engine (Phase 1, read-only pure Python).

Synthesizes a structured Design Intent view from a verified saved-reloaded model
snapshot without mutating the model or inflating the compact 24-tool MCP surface.

Hard guardrails:
1. Snapshot provenance: refuses unverified / memory-only / missing-sha256 snapshots
   Fail-Closed (returns ``status="unverified_snapshot"`` with empty verified claims).
2. Strict epistemic isolation: Toolkit-read facts carry ``source="native_verified"``;
   heuristic groupings, proximity adjacency, and geometry inferences carry
   ``source="inferred"`` plus a deterministic ``confidence`` in ``(0, 1]``.
3. Compact 32 KiB budget: ``detail="compact"`` trims verbose edge/node/dimension/group
   lists deterministically so serialized UTF-8 output stays ``<= RESPONSE_BUDGET``.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from typing import Any

from creo_mechdog.results.model_summary import (
    _DIM_TYPE_ANGLE,
    _DIM_TYPE_DIAMETER,
    _DIM_TYPE_LINEAR,
    _DIM_TYPE_RADIUS,
    _PRO_SRF_TYPE_NAMES,
    FEAT_STATUS_NAMES,
    RESPONSE_BUDGET,
    _axis_distance,
    _vec_dot,
    _vec_norm,
    full_inspection_of_model,
    serialized_size,
)

SCHEMA_VERSION = 1

_DATUM_TYPES = frozenset(
    {"datum_plane", "datum_axis", "datum_point", "datum_csys", "datum_curve", "coordinate_system"}
)
_FINISH_TYPES = frozenset({"round", "chamfer", "draft"})
_SKETCH_TYPES = frozenset({"sketch_or_curve", "sketch", "curve"})
_SKETCH_TYPE_CODES = frozenset({949})  # PRO_FEAT_CURVE
_DATUM_TYPE_CODES = frozenset({923, 924, 926, 979})  # plane, axis, point, csys
_FINISH_TYPE_CODES = frozenset({920, 921, 922})  # round, chamfer, draft (approx)

_DIM_KIND_MAP = {
    _DIM_TYPE_LINEAR: "linear",
    _DIM_TYPE_RADIUS: "radius",
    _DIM_TYPE_DIAMETER: "diameter",
    _DIM_TYPE_ANGLE: "angle",
}


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def _safe_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _vec3(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    coords = [_safe_float(c) for c in value]
    if any(c is None for c in coords):
        return None
    return [float(c) for c in coords if c is not None]


def _normalize_unit(vec: list[float] | None) -> list[float] | None:
    if vec is None:
        return None
    n = _vec_norm(vec)
    if n <= 1e-12:
        return None
    return [c / n for c in vec]


def _surface_type_name(srf: dict[str, Any]) -> str:
    tn = srf.get("type_name")
    if isinstance(tn, str) and tn.strip():
        return tn.strip().lower()
    t = _safe_int(srf.get("type"))
    if t is not None and t in _PRO_SRF_TYPE_NAMES:
        return _PRO_SRF_TYPE_NAMES[t]
    return "unknown"


def _feature_type_name(feat: dict[str, Any]) -> str:
    tn = feat.get("type_name")
    if isinstance(tn, str) and tn.strip():
        return tn.strip().lower()
    return "unknown"


def _feature_status_name(feat: dict[str, Any]) -> str:
    st = feat.get("status")
    if isinstance(st, str) and st.strip():
        return st.strip().lower()
    code = _safe_int(st)
    if code is not None and code in FEAT_STATUS_NAMES:
        return FEAT_STATUS_NAMES[code]
    return "unknown"


def _is_datum_feature(feat: dict[str, Any], parents: list[int]) -> bool:
    tn = _feature_type_name(feat)
    if tn in _DATUM_TYPES:
        return True
    tc = _safe_int(feat.get("type"))
    if tc in _DATUM_TYPE_CODES:
        return True
    return len(parents) == 0


def _is_sketch_feature(feat: dict[str, Any]) -> bool:
    tn = _feature_type_name(feat)
    if tn in _SKETCH_TYPES or "sketch" in tn:
        return True
    if _safe_int(feat.get("type")) in _SKETCH_TYPE_CODES:
        return True
    name = str(feat.get("name") or "").upper()
    return name.endswith("_SK") or "SKETCH" in name


def _is_finish_feature(feat: dict[str, Any]) -> bool:
    tn = _feature_type_name(feat)
    if any(k in tn for k in _FINISH_TYPES):
        return True
    tc = _safe_int(feat.get("type"))
    return tc in _FINISH_TYPE_CODES


def _dimension_kind(dim: dict[str, Any]) -> str:
    dt = _safe_int(dim.get("type"))
    if dt is not None and dt in _DIM_KIND_MAP:
        return _DIM_KIND_MAP[dt]
    tn = str(dim.get("type_name") or "").lower()
    for word in ("diameter", "dia", "radius", "rad", "angle", "linear", "line"):
        if word in tn:
            if word in ("diameter", "dia"):
                return "diameter"
            if word in ("radius", "rad"):
                return "radius"
            if word == "angle":
                return "angle"
            return "linear"
    sym = str(dim.get("symbol") or "").lower()
    if sym.startswith(("r_", "rad")):
        return "radius"
    if sym.startswith(("dia", "ø")):
        return "diameter"
    if sym.startswith(("ang", "theta")):
        return "angle"
    return "other"


def check_snapshot_provenance(
    model: dict[str, Any], inspection: dict[str, Any] | None
) -> dict[str, Any]:
    """Validate that a model snapshot is saved/reloaded and revision+sha256 bound."""
    verify_mode = model.get("verify_mode")
    revision = _safe_int(model.get("revision"))
    part_sha256 = model.get("part_sha256")
    model_type = model.get("model_type") or (
        inspection.get("model_type") if isinstance(inspection, dict) else None
    )
    reasons: list[str] = []
    if verify_mode == "memory":
        reasons.append("verify_mode_is_memory")
    if revision is None or revision < 0:
        reasons.append("missing_or_invalid_revision")
    if not isinstance(part_sha256, str) or len(part_sha256.strip()) < 16:
        reasons.append("missing_part_sha256")
    if not isinstance(inspection, dict) or not inspection:
        reasons.append("missing_inspection_snapshot")
    verified = len(reasons) == 0
    return {
        "snapshot_verified": verified,
        "verify_mode": verify_mode,
        "revision": revision,
        "part_sha256": part_sha256 if isinstance(part_sha256, str) else None,
        "model_type": model_type or "unknown",
        "snapshot_source": model.get("snapshot_source") or "saved_reload",
        "reason": None if verified else ";".join(reasons),
    }


def _build_feature_dag(
    features: list[dict[str, Any]], *, detail: str
) -> tuple[dict[str, Any], dict[int, int]]:
    """Build feature dependency DAG with topological depth, blast radius, and cycle detection."""
    by_id: dict[int, dict[str, Any]] = {}
    for feat in features:
        if not isinstance(feat, dict):
            continue
        fid = _safe_int(feat.get("id"))
        if fid is not None:
            by_id[fid] = feat

    known_ids = set(by_id)
    parents_map: dict[int, set[int]] = {fid: set() for fid in known_ids}
    children_map: dict[int, set[int]] = {fid: set() for fid in known_ids}
    missing_refs: set[int] = set()

    for fid, feat in by_id.items():
        for raw_pid in feat.get("parent_ids") or ():
            pid = _safe_int(raw_pid)
            if pid is None or pid == fid:
                continue
            if pid not in known_ids:
                missing_refs.add(pid)
                continue
            parents_map[fid].add(pid)
            children_map[pid].add(fid)
        for raw_cid in feat.get("child_ids") or ():
            cid = _safe_int(raw_cid)
            if cid is None or cid == fid:
                continue
            if cid not in known_ids:
                missing_refs.add(cid)
                continue
            children_map[fid].add(cid)
            parents_map[cid].add(fid)

    # Kahn's algorithm for cycle detection and topological depth.
    in_degree = {fid: len(parents_map[fid]) for fid in known_ids}
    depth: dict[int, int] = {fid: 0 for fid in known_ids if in_degree[fid] == 0}
    queue = deque(sorted(depth.keys()))
    visited_order: list[int] = []
    while queue:
        u = queue.popleft()
        visited_order.append(u)
        du = depth.get(u, 0)
        for v in sorted(children_map[u]):
            depth[v] = max(depth.get(v, 0), du + 1)
            in_degree[v] -= 1
            if in_degree[v] == 0:
                queue.append(v)

    cycle_ids = sorted(known_ids - set(visited_order))
    has_cycle = bool(cycle_ids)
    for fid in cycle_ids:
        depth.setdefault(fid, -1)

    # Transitive descendants (Blast Radius) via BFS with visited set (cycle-safe).
    blast_radius: dict[int, int] = {}
    for fid in sorted(known_ids):
        seen: set[int] = set()
        q = deque(children_map[fid])
        while q:
            cur = q.popleft()
            if cur == fid or cur in seen:
                continue
            seen.add(cur)
            for nxt in children_map[cur]:
                if nxt not in seen and nxt != fid:
                    q.append(nxt)
        blast_radius[fid] = len(seen)

    root_datum_ids: list[int] = []
    leaf_feature_ids: list[int] = []
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, int]] = []

    for fid in sorted(known_ids):
        feat = by_id[fid]
        ps = sorted(parents_map[fid])
        cs = sorted(children_map[fid])
        is_root = _is_datum_feature(feat, ps)
        is_leaf = len(cs) == 0
        if is_root and len(ps) == 0:
            root_datum_ids.append(fid)
        if is_leaf:
            leaf_feature_ids.append(fid)
        node: dict[str, Any] = {
            "id": fid,
            "name": feat.get("name"),
            "type_name": _feature_type_name(feat),
            "status": _feature_status_name(feat),
            "topological_depth": depth.get(fid, -1),
            "direct_parent_count": len(ps),
            "direct_child_count": len(cs),
            "transitive_descendant_count": blast_radius[fid],
            "is_root_datum": is_root,
            "is_leaf_feature": is_leaf,
        }
        if detail == "full":
            node["parent_ids"] = ps
            node["child_ids"] = cs
        nodes.append(node)
        for cid in cs:
            edges.append({"parent_id": fid, "child_id": cid})

    high_impact = sorted(
        (
            {
                "id": fid,
                "name": by_id[fid].get("name"),
                "type_name": _feature_type_name(by_id[fid]),
                "transitive_descendant_count": blast_radius[fid],
                "direct_child_count": len(children_map[fid]),
            }
            for fid in known_ids
            if blast_radius[fid] > 0
        ),
        key=lambda item: (-item["transitive_descendant_count"], item["id"]),
    )

    dag: dict[str, Any] = {
        "source": "native_verified",
        "node_count": len(known_ids),
        "edge_count": len(edges),
        "max_depth": max((d for d in depth.values() if d >= 0), default=0),
        "has_cycle": has_cycle,
        "cycle_feature_ids": cycle_ids,
        "missing_reference_ids": sorted(missing_refs),
        "root_datum_ids": root_datum_ids,
        "leaf_feature_ids": leaf_feature_ids,
        "high_impact_features": high_impact if detail == "full" else high_impact[:15],
        "nodes": nodes,
    }
    if detail == "full":
        dag["edges"] = edges
    return dag, blast_radius


def _build_dimension_layers(
    features: list[dict[str, Any]],
    parameters: dict[str, Any],
    blast_radius: dict[int, int],
    *,
    inspection: dict[str, Any],
    detail: str,
) -> dict[str, Any]:
    """Group native dimensions, sketch dimensions, and model parameters with blast radius."""
    relations_block = inspection.get("relations")
    has_native_relations = (
        isinstance(relations_block, dict) and _safe_int(relations_block.get("query_code")) == 0
    )
    driven_symbols: set[str] = set()
    if has_native_relations:
        for sym in relations_block.get("driven_symbols") or ():
            if isinstance(sym, str) and sym.strip():
                driven_symbols.add(sym.strip().lower())

    by_feature: list[dict[str, Any]] = []
    kind_counts: dict[str, int] = defaultdict(int)
    classification_counts: dict[str, int] = defaultdict(int)
    total_dims = 0

    for feat in features:
        if not isinstance(feat, dict):
            continue
        fid = _safe_int(feat.get("id"))
        dims = feat.get("dimensions") or []
        sdims = feat.get("sketch_dimensions") or []
        if not dims and not sdims:
            continue
        entries: list[dict[str, Any]] = []
        for dim in dims:
            if not isinstance(dim, dict):
                continue
            kind = _dimension_kind(dim)
            kind_counts[kind] += 1
            sym = dim.get("symbol")
            sym_l = sym.strip().lower() if isinstance(sym, str) and sym.strip() else None
            rel_flag = dim.get("relation_driven")
            if has_native_relations:
                if (sym_l and sym_l in driven_symbols) or rel_flag is True:
                    cls = "formula_driven"
                else:
                    cls = "independent_driving"
            elif rel_flag is True:
                cls = "formula_driven"
            else:
                cls = "unclassified_pending_relations"
            classification_counts[cls] += 1
            total_dims += 1
            entry: dict[str, Any] = {
                "id": dim.get("id"),
                "symbol": sym,
                "value": _safe_float(dim.get("value")),
                "kind": kind,
                "editable": dim.get("editable"),
                "relation_driven": rel_flag if isinstance(rel_flag, bool) else None,
                "driving_classification": cls,
                "source": "native_verified",
            }
            entries.append(entry)
        sketch_entries: list[dict[str, Any]] = []
        if detail == "full":
            for sdim in sdims:
                if not isinstance(sdim, dict):
                    continue
                sketch_entries.append(
                    {
                        "id": sdim.get("id"),
                        "value": _safe_float(sdim.get("value")),
                        "type": sdim.get("type"),
                        "kind": _dimension_kind(sdim),
                        "source": "native_verified",
                    }
                )
        group: dict[str, Any] = {
            "feature_id": fid,
            "feature_name": feat.get("name"),
            "feature_type": _feature_type_name(feat),
            "blast_radius": blast_radius.get(fid, 0) if fid is not None else 0,
            "dimension_count": len(entries),
            "sketch_dimension_count": len(sdims),
            "dimensions": entries if detail == "full" else entries[:10],
        }
        if detail == "full" and sketch_entries:
            group["sketch_dimensions"] = sketch_entries
        by_feature.append(group)

    by_feature.sort(key=lambda g: (-g["blast_radius"], g["feature_id"] or 0))

    param_items: list[dict[str, Any]] = []
    if isinstance(parameters, dict):
        for name in sorted(parameters):
            raw = parameters[name]
            val = raw.get("value") if isinstance(raw, dict) else raw
            p_type = raw.get("type") if isinstance(raw, dict) else None
            is_driven = name.strip().lower() in driven_symbols if has_native_relations else False
            cls = (
                ("formula_driven" if is_driven else "independent_driving")
                if has_native_relations
                else "unclassified_pending_relations"
            )
            param_items.append(
                {
                    "name": name,
                    "value": val,
                    "type": p_type,
                    "driving_classification": cls,
                    "source": "native_verified",
                }
            )

    return {
        "source": "native_verified",
        "total_dimensions": total_dims,
        "parameter_count": len(param_items),
        "relations_available": has_native_relations,
        "kind_counts": dict(sorted(kind_counts.items())),
        "classification_counts": dict(sorted(classification_counts.items())),
        "by_feature": by_feature,
        "parameters": param_items if detail == "full" else param_items[:25],
    }


def _are_coaxial(
    axis_a: list[float], origin_a: list[float], axis_b: list[float], origin_b: list[float]
) -> bool:
    ua = _normalize_unit(axis_a)
    ub = _normalize_unit(axis_b)
    if ua is None or ub is None:
        return False
    cos_ang = abs(_vec_dot(ua, ub))
    if cos_ang < math.cos(math.radians(1.0)):
        return False
    dist = _axis_distance(origin_b, origin_a, ua)
    return dist < 0.05


def _build_logical_groups(
    features: list[dict[str, Any]],
    surfaces: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Heuristically cluster related features (strictly source='inferred')."""
    by_id: dict[int, dict[str, Any]] = {}
    for feat in features:
        if isinstance(feat, dict):
            fid = _safe_int(feat.get("id"))
            if fid is not None:
                by_id[fid] = feat

    groups: list[dict[str, Any]] = []

    # 1. sketch + direct child feature pairs
    for fid, feat in sorted(by_id.items()):
        if not _is_sketch_feature(feat):
            continue
        direct_children = [
            cid
            for cid in (_safe_int(x) for x in (feat.get("child_ids") or ()))
            if cid is not None and cid in by_id
        ]
        target_children = [
            cid for cid in direct_children if not _is_datum_feature(by_id[cid], [fid])
        ]
        if target_children:
            groups.append(
                {
                    "group_kind": "sketch_feature_pair",
                    "source": "inferred",
                    "confidence": 0.90,
                    "feature_ids": [fid, *sorted(target_children)],
                    "label": f"{feat.get('name') or fid}_pair",
                    "rationale": "sketch_feature_direct_child_edge",
                }
            )

    # 2. leader + pattern families
    pattern_members: dict[int, list[int]] = defaultdict(list)
    for fid, feat in sorted(by_id.items()):
        pstat = _safe_int(feat.get("pattern_status")) or 0
        gpstat = _safe_int(feat.get("grppattern_status")) or 0
        tn = _feature_type_name(feat)
        if pstat != 0 or gpstat != 0 or "pattern" in tn:
            parents = [
                pid
                for pid in (_safe_int(x) for x in (feat.get("parent_ids") or ()))
                if pid is not None and pid in by_id
            ]
            leader = parents[0] if parents else fid
            pattern_members[leader].append(fid)
    for leader, members in sorted(pattern_members.items()):
        fids = sorted({leader, *members})
        if len(fids) >= 2:
            groups.append(
                {
                    "group_kind": "pattern_family",
                    "source": "inferred",
                    "confidence": 0.88,
                    "feature_ids": fids,
                    "leader_id": leader,
                    "rationale": "pattern_status_or_pattern_feature_type",
                }
            )

    # 3. coaxial cylinder hole/boss surface groups
    cylinders: list[tuple[int, list[float], list[float], float | None]] = []
    for srf in surfaces:
        if not isinstance(srf, dict) or _surface_type_name(srf) != "cylinder":
            continue
        sid = _safe_int(srf.get("id"))
        axis = _vec3(srf.get("axis"))
        origin = _vec3(srf.get("origin")) or _vec3(srf.get("axis_midpoint_mm"))
        if sid is None or axis is None or origin is None:
            continue
        cylinders.append(
            (sid, axis, origin, _safe_float(srf.get("radius") or srf.get("radius_mm")))
        )

    used: set[int] = set()
    for i, (sid_a, ax_a, org_a, r_a) in enumerate(cylinders):
        if sid_a in used:
            continue
        cluster = [(sid_a, r_a)]
        used.add(sid_a)
        for sid_b, ax_b, org_b, r_b in cylinders[i + 1 :]:
            if sid_b in used:
                continue
            if _are_coaxial(ax_a, org_a, ax_b, org_b):
                cluster.append((sid_b, r_b))
                used.add(sid_b)
        if len(cluster) >= 2:
            groups.append(
                {
                    "group_kind": "coaxial_hole_group",
                    "source": "inferred",
                    "confidence": 0.82,
                    "surface_ids": [c[0] for c in cluster],
                    "radii_mm": sorted({round(c[1], 6) for c in cluster if c[1] is not None}),
                    "axis": _normalize_unit(ax_a),
                    "rationale": "coaxial_cylinders_angle_lt_1deg_dist_lt_0.05mm",
                }
            )

    # 4. trailing finish features (round/chamfer/draft leaves)
    finish_leaves = [
        fid
        for fid, feat in sorted(by_id.items())
        if _is_finish_feature(feat) and len(feat.get("child_ids") or ()) == 0
    ]
    if finish_leaves:
        groups.append(
            {
                "group_kind": "trailing_finish_group",
                "source": "inferred",
                "confidence": 0.78,
                "feature_ids": finish_leaves,
                "rationale": "leaf_round_chamfer_or_draft_features",
            }
        )

    return groups


def _aabb_gap_mm(box_a: dict[str, Any], box_b: dict[str, Any]) -> float | None:
    lo_a = _vec3(box_a.get("min"))
    hi_a = _vec3(box_a.get("max"))
    lo_b = _vec3(box_b.get("min"))
    hi_b = _vec3(box_b.get("max"))
    if lo_a is None or hi_a is None or lo_b is None or hi_b is None:
        return None
    gaps = [max(0.0, lo_b[i] - hi_a[i], lo_a[i] - hi_b[i]) for i in range(3)]
    return math.sqrt(sum(g * g for g in gaps))


def _classify_residual_dof(
    active_constraint_types: list[str],
    underconstrained: Any,
    probe_entry: dict[str, Any] | None,
) -> dict[str, Any]:
    """Classify remaining degrees of freedom (native 6-DoF probe preferred)."""
    if isinstance(probe_entry, dict) and probe_entry.get("dof_count") is not None:
        return {
            "source": "native_verified",
            "classification": str(probe_entry.get("classification") or "probed"),
            "dof_count": probe_entry.get("dof_count"),
            "free_axes": probe_entry.get("free_axes"),
        }
    cts = [t.lower() for t in active_constraint_types]
    if any(t in ("fix", "csys", "default") for t in cts) or (underconstrained is False and not cts):
        return {
            "source": "inferred",
            "confidence": 0.85,
            "classification": "fixed",
            "dof_count": 0,
            "basis": "recorded_constraint_types_no_6dof_probe",
        }
    if "insert" in cts and any(t in ("mate", "align", "mate_offset", "align_offset") for t in cts):
        return {
            "source": "inferred",
            "confidence": 0.78,
            "classification": "revolute",
            "dof_count": 1,
            "basis": "recorded_constraint_types_no_6dof_probe",
        }
    if "insert" in cts:
        return {
            "source": "inferred",
            "confidence": 0.76,
            "classification": "cylindrical",
            "dof_count": 2,
            "basis": "recorded_constraint_types_no_6dof_probe",
        }
    planar_cnt = sum(1 for t in cts if t in ("mate", "align", "mate_offset", "align_offset"))
    if planar_cnt >= 2:
        return {
            "source": "inferred",
            "confidence": 0.70,
            "classification": "prismatic",
            "dof_count": 1,
            "basis": "recorded_constraint_types_no_6dof_probe",
        }
    if planar_cnt == 1:
        return {
            "source": "inferred",
            "confidence": 0.72,
            "classification": "planar",
            "dof_count": 3,
            "basis": "recorded_constraint_types_no_6dof_probe",
        }
    return {
        "source": "inferred",
        "confidence": 0.70,
        "classification": "under_constrained",
        "dof_count": 6,
        "basis": "no_active_constraints_recorded",
    }


def _build_assembly_intent(
    inspection: dict[str, Any],
    *,
    detail: str,
    model: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build assembly positioning graph, residual DoF, and clearance alerts."""
    components = [c for c in (inspection.get("components") or ()) if isinstance(c, dict)]
    raw_bounds = inspection.get("component_bounds")
    bounds_items: list[dict[str, Any]] = []
    if isinstance(raw_bounds, list):
        bounds_items = [b for b in raw_bounds if isinstance(b, dict)]
    elif isinstance(raw_bounds, dict) and isinstance(raw_bounds.get("items"), list):
        bounds_items = [b for b in raw_bounds["items"] if isinstance(b, dict)]

    bounds_by_fid: dict[int, dict[str, Any]] = {}
    for item in bounds_items:
        fid = _safe_int(item.get("feature_id"))
        bb = item.get("bounding_box_mm")
        if fid is not None and isinstance(bb, dict):
            bounds_by_fid[fid] = bb

    rev = _safe_int(model.get("revision")) if isinstance(model, dict) else None
    dof_by_comp: dict[str, dict[str, Any]] = {}
    if isinstance(model, dict):
        saved_dof = model.get("last_dof_probe")
        if isinstance(saved_dof, dict) and _safe_int(saved_dof.get("revision")) == rev:
            for row in saved_dof.get("components") or ():
                if isinstance(row, dict) and row.get("label"):
                    dof_by_comp[str(row["label"])] = row

    comp_summaries: list[dict[str, Any]] = []
    base_fixed_ids: list[Any] = []
    positioning_edges: list[dict[str, Any]] = []
    residual_dof_entries: list[dict[str, Any]] = []

    for comp in components:
        constraints = [c for c in (comp.get("constraints") or ()) if isinstance(c, dict)]
        constraint_types = [
            str(c.get("type_name") or c.get("type")) for c in constraints if not c.get("inactive")
        ]
        fid = comp.get("feature_id")
        label = str(comp.get("label") or comp.get("model_name") or fid)
        dof_info = _classify_residual_dof(
            constraint_types, comp.get("underconstrained"), dof_by_comp.get(label)
        )
        is_fixed = dof_info["classification"] == "fixed"
        if is_fixed:
            base_fixed_ids.append(fid)
        comp_summaries.append(
            {
                "feature_id": fid,
                "label": label,
                "model_name": comp.get("model_name"),
                "model_type": comp.get("model_type"),
                "packaged": bool(comp.get("packaged")),
                "underconstrained": comp.get("underconstrained"),
                "constraint_count": len(constraints),
                "active_constraint_types": constraint_types,
                "transform_source": comp.get("transform_source"),
                "source": "native_verified",
            }
        )
        residual_dof_entries.append({"feature_id": fid, "label": label, **dof_info})
        parent_ref = None
        for c in constraints:
            if not c.get("inactive") and c.get("assembly_component"):
                parent_ref = str(c["assembly_component"])
                break
        if parent_ref is not None or (not is_fixed and base_fixed_ids):
            positioning_edges.append(
                {
                    "parent": parent_ref
                    if parent_ref is not None
                    else f"feature:{base_fixed_ids[0]}",
                    "child": label,
                    "child_feature_id": fid,
                    "constraint_types": constraint_types,
                    "source": "native_verified" if parent_ref is not None else "inferred",
                    "confidence": 1.0 if parent_ref is not None else 0.72,
                }
            )

    adjacency: list[dict[str, Any]] = []
    fids = sorted(bounds_by_fid.keys())
    label_by_fid = {
        _safe_int(c.get("feature_id")): c.get("label") or c.get("model_name") for c in components
    }
    for i, fid_a in enumerate(fids):
        for fid_b in fids[i + 1 :]:
            gap = _aabb_gap_mm(bounds_by_fid[fid_a], bounds_by_fid[fid_b])
            if gap is not None and gap <= 1.0:
                adjacency.append(
                    {
                        "component_a_feature_id": fid_a,
                        "component_b_feature_id": fid_b,
                        "component_a_label": label_by_fid.get(fid_a),
                        "component_b_label": label_by_fid.get(fid_b),
                        "aabb_gap_mm": round(gap, 4),
                        "relation": "contact_or_overlap" if gap <= 1e-3 else "near_proximity",
                        "source": "inferred",
                        "confidence": 0.70 if gap <= 1e-3 else 0.55,
                        "basis": "aabb_proxy_not_exact_clearance",
                    }
                )

    clearance_alerts: list[dict[str, Any]] = []
    native_pairs = None
    if isinstance(model, dict):
        saved_clr = model.get("last_clearance_report")
        if isinstance(saved_clr, dict) and _safe_int(saved_clr.get("revision")) == rev:
            native_pairs = saved_clr.get("pairs")
    if isinstance(native_pairs, list):
        for row in native_pairs:
            if not isinstance(row, dict):
                continue
            d = _safe_float(row.get("distance_mm"))
            if d is None:
                continue
            level = "interference" if d <= 0.0 else ("tight_clearance" if d < 0.2 else "nominal")
            clearance_alerts.append(
                {
                    "comp_a": row.get("comp_a"),
                    "comp_b": row.get("comp_b"),
                    "distance_mm": round(d, 4),
                    "severity": level,
                    "source": "native_verified",
                    "basis": "native_pairwise_clearance",
                }
            )
    else:
        for adj in adjacency:
            d = adj["aabb_gap_mm"]
            level = "interference" if d <= 0.0 else ("tight_clearance" if d < 0.2 else "nominal")
            clearance_alerts.append(
                {
                    "comp_a": adj["component_a_label"],
                    "comp_b": adj["component_b_label"],
                    "distance_mm": d,
                    "severity": level,
                    "source": "inferred",
                    "confidence": adj["confidence"],
                    "basis": "aabb_proxy_not_exact_clearance",
                }
            )

    cyl_axes = inspection.get("component_cylindrical_axes")
    cyl_axis_count = (
        len(cyl_axes)
        if isinstance(cyl_axes, list)
        else (cyl_axes.get("count") if isinstance(cyl_axes, dict) else 0)
    )

    return {
        "component_count": len(comp_summaries),
        "cylindrical_axis_count": cyl_axis_count or 0,
        "components_summary": comp_summaries if detail == "full" else comp_summaries[:30],
        "positioning_graph": {
            "base_fixed_feature_ids": base_fixed_ids,
            "edges": positioning_edges if detail == "full" else positioning_edges[:30],
        },
        "residual_dof": residual_dof_entries if detail == "full" else residual_dof_entries[:30],
        "proximity_adjacency": adjacency if detail == "full" else adjacency[:30],
        "clearance_alerts": clearance_alerts if detail == "full" else clearance_alerts[:30],
    }


def _trim_to_budget(payload: dict[str, Any], budget: int) -> dict[str, Any]:
    """Deterministically trim compact design_intent response to fit <= budget bytes."""
    if serialized_size(payload) <= budget:
        return payload

    out = dict(payload)
    dropped: list[str] = []

    # 1. Remove full edges list if present.
    dag = out.get("feature_dag")
    if isinstance(dag, dict):
        dag = dict(dag)
        out["feature_dag"] = dag
        if dag.pop("edges", None) is not None:
            dropped.append("feature_dag.edges")

    # 2. Trim dimension_layers by_feature dimensions and parameters.
    dl = out.get("dimension_layers")
    if serialized_size(out) > budget and isinstance(dl, dict):
        dl = dict(dl)
        out["dimension_layers"] = dl
        if isinstance(dl.get("parameters"), list) and len(dl["parameters"]) > 10:
            dl["parameters"] = dl["parameters"][:10]
            dropped.append("dimension_layers.parameters")
        if serialized_size(out) > budget and isinstance(dl.get("by_feature"), list):
            dl["by_feature"] = dl["by_feature"][:8]
            for grp in dl["by_feature"]:
                if isinstance(grp, dict) and isinstance(grp.get("dimensions"), list):
                    grp["dimensions"] = grp["dimensions"][:3]
            dropped.append("dimension_layers.by_feature")

    # 3. Trim DAG nodes keeping highest blast radius first.
    if (
        serialized_size(out) > budget
        and isinstance(dag, dict)
        and isinstance(dag.get("nodes"), list)
    ):
        sorted_nodes = sorted(
            dag["nodes"],
            key=lambda n: (-int(n.get("transitive_descendant_count") or 0), int(n.get("id") or 0)),
        )
        for keep in (25, 10, 5, 0):
            dag["nodes"] = sorted_nodes[:keep]
            dag["nodes_truncated"] = len(sorted_nodes) > keep
            if serialized_size(out) <= budget:
                dropped.append(f"feature_dag.nodes(kept={keep})")
                break

    # 4. Trim logical_groups.
    if serialized_size(out) > budget and isinstance(out.get("logical_groups"), list):
        orig = out["logical_groups"]
        for keep in (15, 5, 0):
            out["logical_groups"] = orig[:keep]
            if serialized_size(out) <= budget:
                dropped.append(f"logical_groups(kept={keep})")
                break

    # 5. Trim assembly_intent lists.
    asm = out.get("assembly_intent")
    if serialized_size(out) > budget and isinstance(asm, dict):
        asm = dict(asm)
        out["assembly_intent"] = asm
        for key in ("proximity_adjacency", "components_summary"):
            if isinstance(asm.get(key), list) and serialized_size(out) > budget:
                asm[key] = asm[key][:5]
                dropped.append(f"assembly_intent.{key}")

    # 6. Trim optional brep_inferred_intent lists (Phase 4A).
    brep = out.get("brep_inferred_intent")
    if serialized_size(out) > budget and isinstance(brep, dict):
        brep = dict(brep)
        out["brep_inferred_intent"] = brep
        for key in ("thin_wall_pairs", "inferred_patterns", "coaxial_families", "inferred_holes"):
            if isinstance(brep.get(key), list) and serialized_size(out) > budget:
                brep[key] = brep[key][:5]
                dropped.append(f"brep_inferred_intent.{key}")

    # 7. Trim large Intent Card / invariant report detail lists (Phase 2A).
    if serialized_size(out) > budget and isinstance(out.get("intent_card"), dict):
        card = dict(out["intent_card"])
        if isinstance(card.get("invariants"), list) and len(card["invariants"]) > 5:
            card["invariants"] = card["invariants"][:5]
            card["invariants_truncated"] = True
            dropped.append("intent_card.invariants")
        out["intent_card"] = card
    if serialized_size(out) > budget and isinstance(out.get("intent_invariant_report"), dict):
        ir = dict(out["intent_invariant_report"])
        if isinstance(ir.get("results"), list) and len(ir["results"]) > 5:
            ir["results"] = ir["results"][:5]
            ir["results_truncated"] = True
            dropped.append("intent_invariant_report.results")
        out["intent_invariant_report"] = ir

    # 8. Final hard fallback: drop non-scalar sections if still over budget.
    if serialized_size(out) > budget and isinstance(dl, dict):
        dl.pop("by_feature", None)
        dl.pop("parameters", None)
        dropped.append("dimension_layers.detail")

    out["truncated"] = True
    out["budget_bytes"] = budget
    out["dropped_for_budget"] = dropped
    return out


def build_design_intent(
    model: dict[str, Any],
    *,
    detail: str = "compact",
    budget: int = RESPONSE_BUDGET,
) -> dict[str, Any]:
    """Synthesize the FEAT-299 Design Intent view for ``creo_inspect_model``."""
    inspection = full_inspection_of_model(model)
    provenance = check_snapshot_provenance(model, inspection)

    base: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "section": "design_intent",
        "detail": detail,
        "model_id": model.get("model_id"),
        "model_name": model.get("model_name"),
        "model_type": provenance["model_type"],
        "provenance": provenance,
        "budget_bytes": budget if detail == "compact" else None,
        "truncated": False,
        "complete": True,
    }

    if not provenance["snapshot_verified"] or not isinstance(inspection, dict):
        base["status"] = "unverified_snapshot"
        base["message"] = (
            "Design intent analysis requires a saved_reloaded inspection snapshot bound to "
            f"revision and part_sha256 (missing/invalid: {provenance['reason']})."
        )
        return base

    features = [f for f in (inspection.get("features") or ()) if isinstance(f, dict)]
    surfaces = [s for s in (inspection.get("surfaces") or ()) if isinstance(s, dict)]
    parameters = (
        inspection.get("parameters") if isinstance(inspection.get("parameters"), dict) else {}
    )

    dag, blast_radius = _build_feature_dag(features, detail=detail)
    dim_layers = _build_dimension_layers(
        features, parameters, blast_radius, inspection=inspection, detail=detail
    )
    logical_groups = _build_logical_groups(features, surfaces)

    payload: dict[str, Any] = {
        **base,
        "status": "ok",
        "feature_dag": dag,
        "dimension_layers": dim_layers,
        "logical_groups": logical_groups if detail == "full" else logical_groups[:30],
    }

    # FEAT-299 Phase 2B: expose native relations & sketch constraint summaries.
    relations_block = inspection.get("relations")
    if isinstance(relations_block, dict) and _safe_int(relations_block.get("query_code")) == 0:
        model_lines = relations_block.get("model_lines") or []
        feat_rels = relations_block.get("feature_relations") or []
        driven_syms = relations_block.get("driven_symbols") or []
        rel_summary: dict[str, Any] = {
            "source": "native_verified",
            "available": True,
            "model_line_count": len(model_lines),
            "feature_relation_count": len(feat_rels),
            "driven_symbols": list(driven_syms) if detail == "full" else list(driven_syms)[:30],
        }
        if detail == "full":
            rel_summary["model_lines"] = list(model_lines)
            rel_summary["feature_relations"] = list(feat_rels)
        else:
            rel_summary["model_lines_sample"] = list(model_lines)[:10]
        payload["relations_summary"] = rel_summary
    else:
        payload["relations_summary"] = {
            "source": "native_verified",
            "available": False,
            "reason": "native_relations_not_present_in_snapshot",
        }

    sketch_summaries: list[dict[str, Any]] = []
    under_constrained_risk_ids: list[int] = []
    for feat in features:
        scs = feat.get("sketch_constraints_summary")
        if not isinstance(scs, dict) or _safe_int(scs.get("query_code")) != 0:
            continue
        fid = _safe_int(feat.get("id"))
        ent_cnt = _safe_int(scs.get("entity_count")) or 0
        tot_cnt = _safe_int(scs.get("total_constraints")) or 0
        dim_cnt = _safe_int(scs.get("dimension_count")) or 0
        den_cnt = _safe_int(scs.get("denied_count")) or 0
        risk = (ent_cnt > 0 and tot_cnt == 0 and dim_cnt == 0) or (den_cnt > 0)
        if risk and fid is not None:
            under_constrained_risk_ids.append(fid)
        sketch_summaries.append(
            {
                "feature_id": fid,
                "feature_name": feat.get("name"),
                "source": "native_verified",
                "total_constraints": tot_cnt,
                "enabled_count": _safe_int(scs.get("enabled_count")) or 0,
                "denied_count": den_cnt,
                "dimension_count": dim_cnt,
                "entity_count": ent_cnt,
                "by_type": dict(scs.get("by_type") or {}),
                "under_constrained_risk": risk,
                "under_constrained_risk_source": "inferred",
                "under_constrained_risk_confidence": 0.85 if den_cnt > 0 else 0.72,
            }
        )
    if sketch_summaries:
        payload["sketch_constraints"] = {
            "source": "native_verified",
            "sketch_count": len(sketch_summaries),
            "under_constrained_risk_feature_ids": under_constrained_risk_ids,
            "under_constrained_risk_source": "inferred",
            "sketches": sketch_summaries if detail == "full" else sketch_summaries[:15],
        }

    if provenance["model_type"] == "assembly":
        payload["assembly_intent"] = _build_assembly_intent(inspection, detail=detail, model=model)
    else:
        from creo_mechdog.brep_intent_infer import infer_brep_intent

        brep = infer_brep_intent(inspection)
        if detail != "full":
            for k in (
                "inferred_holes",
                "coaxial_families",
                "inferred_patterns",
                "thin_wall_pairs",
            ):
                if isinstance(brep.get(k), list) and len(brep[k]) > 15:
                    brep[k] = brep[k][:15]
        payload["brep_inferred_intent"] = brep

    # FEAT-299 Phase 2A: expose companion Intent Card & invariant report.
    card = model.get("intent_card")
    if isinstance(card, dict):
        roles = card.get("semantic_roles") if isinstance(card.get("semantic_roles"), dict) else {}
        invs = card.get("invariants") if isinstance(card.get("invariants"), list) else []
        payload["intent_card"] = (
            card
            if detail == "full"
            else {
                "schema_version": card.get("schema_version"),
                "semantic_role_names": sorted(roles.keys()),
                "invariant_count": len(invs),
                "updated_at": card.get("updated_at"),
            }
        )
    inv_report = model.get("intent_invariant_report")
    if isinstance(inv_report, dict):
        payload["intent_invariant_report"] = inv_report

    if detail == "compact":
        payload = _trim_to_budget(payload, budget)
        payload["complete"] = not payload.get("truncated", False)
    return payload
