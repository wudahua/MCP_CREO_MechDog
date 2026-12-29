"""Safe post-rebuild parameter binding, disambiguation, and round-trip verification (Stage 4B).

Maps RFC 6901 ``creo-analysis/1`` parameter bindings to a rebuilt Creo model's
native feature and dimension WITHOUT hardcoded ``d25`` symbols or first-value
matching. Strictly fail-closed: any missing, duplicate, derived, blocked,
ambiguous, semantically mismatched, or stale-revision target returns
``native_write_allowed=False`` (zero writes).
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence
from typing import Any

from creo_mechdog.crosscad.analysis_doc import (
    _extract_parameters,
    canonical_payload_sha256,
    evaluate_local_checks,
    resolve_graph_parameter_pointer,
    validate_creo_analysis_doc,
)
from creo_mechdog.crosscad.compiler import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.units import is_finite_number, is_vec3

_DIM_TYPE_RADIUS = 3
_DIM_TYPE_DIAMETER = 4
_DIM_TYPE_LINEAR = 9
_DIM_TYPE_ANGLE = 21
_PRO_SRF_CYL = 36

_SEMANTIC_DIM_TYPE_HINTS: dict[str, tuple[str, ...]] = {
    "extrude_depth": ("linear", "unknown"),
    "extrude_depth2": ("linear", "unknown"),
    "revolve_angle": ("angle", "unknown"),
    "fillet_radius": ("radius", "unknown"),
    "chamfer_distance": ("linear", "unknown"),
    "chamfer_distance2": ("linear", "unknown"),
    "chamfer_angle": ("angle", "unknown"),
    "linear_pattern_count": ("linear", "unknown"),
    "linear_pattern_spacing": ("linear", "unknown"),
    "circular_pattern_count": ("linear", "unknown"),
    "circular_pattern_angle": ("angle", "unknown"),
    "hole_diameter": ("diameter", "radius", "unknown"),
    "hole_depth": ("linear", "unknown"),
    "shell_thickness": ("linear", "unknown"),
    "circle_radius": ("radius", "diameter", "unknown"),
    "circle_diameter": ("diameter", "radius", "unknown"),
    "sketch_length": ("linear", "unknown"),
    "sketch_distance": ("linear", "unknown"),
    "sketch_angle": ("angle", "unknown"),
}


def _validate_semantic_new_value(
    semantic: str, new_value: Any
) -> tuple[bool, str | None, str | None, float | int | None]:
    """Validate a candidate parameter edit value strictly per semantic (fail-closed)."""
    if isinstance(new_value, bool) or not is_finite_number(new_value):
        return (
            False,
            "INVALID_POSITIVE_VALUE",
            f"new_value must be a finite number (not bool), got {new_value!r}.",
            None,
        )
    fval = float(new_value)
    if semantic in ("linear_pattern_count", "circular_pattern_count"):
        if abs(fval - round(fval)) > 1e-9:
            return (
                False,
                "INVALID_PATTERN_COUNT",
                f"Pattern count must be an integer, got {new_value!r}.",
                None,
            )
        ival = int(round(fval))
        if ival < 2 or ival > 500:
            return (
                False,
                "INVALID_PATTERN_COUNT",
                f"Pattern count must be in [2, 500], got {ival}.",
                None,
            )
        return True, None, None, ival
    if semantic == "chamfer_angle":
        if not (0.0 < fval < 90.0):
            return (
                False,
                "INVALID_ANGLE_VALUE",
                f"chamfer_angle must be in (0, 90) degrees, got {fval}.",
                None,
            )
        return True, None, None, fval
    if semantic == "sketch_angle":
        if not (0.0 < fval < 360.0):
            return (
                False,
                "INVALID_ANGLE_VALUE",
                f"sketch_angle must be in (0, 360) degrees, got {fval}.",
                None,
            )
        return True, None, None, fval
    if semantic in ("circular_pattern_angle", "revolve_angle"):
        if not (0.0 < fval <= 360.0):
            return (
                False,
                "INVALID_ANGLE_VALUE",
                f"{semantic} must be in (0, 360] degrees, got {fval}.",
                None,
            )
        return True, None, None, fval
    if fval <= 0.0:
        return (
            False,
            "INVALID_POSITIVE_VALUE",
            f"new_value for {semantic or 'parameter'} must be positive finite, got {fval!r}.",
            None,
        )
    return True, None, None, fval


def _edge_matches_anchor(edges: list[Any], anchor_mm: list[float], *, tol_mm: float) -> bool:
    for edge in edges:
        if not isinstance(edge, Mapping):
            continue
        pts: list[list[float]] = []
        for k in ("midpoint_mm", "midpoint", "center_mm", "start_mm", "end_mm", "start", "end"):
            if is_vec3(edge.get(k)):
                pts.append([float(c) for c in edge[k]])
        if not pts:
            continue
        for p in pts:
            dist = math.sqrt(sum((p[i] - anchor_mm[i]) ** 2 for i in range(3)))
            if dist <= tol_mm:
                return True
        # Also test point-to-segment distance if both start and end exist
        s_pt = edge.get("start_mm") if is_vec3(edge.get("start_mm")) else edge.get("start")
        e_pt = edge.get("end_mm") if is_vec3(edge.get("end_mm")) else edge.get("end")
        if is_vec3(s_pt) and is_vec3(e_pt):
            sv = [float(c) for c in s_pt]
            ev = [float(c) for c in e_pt]
            dv = [ev[i] - sv[i] for i in range(3)]
            d2 = sum(dv[i] * dv[i] for i in range(3))
            if d2 > 1e-12:
                t = max(
                    0.0,
                    min(1.0, sum((anchor_mm[i] - sv[i]) * dv[i] for i in range(3)) / d2),
                )
                proj = [sv[i] + t * dv[i] for i in range(3)]
                dist = math.sqrt(sum((proj[i] - anchor_mm[i]) ** 2 for i in range(3)))
                if dist <= tol_mm:
                    return True
    return False


def _unwrap_inspection(raw: Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(raw.get("inspection"), Mapping) and raw["inspection"]:
        return dict(raw["inspection"])
    if isinstance(raw.get("data"), Mapping) and raw["data"]:
        data = raw["data"]
        if isinstance(data.get("inspection"), Mapping) and data["inspection"]:
            return dict(data["inspection"])
        return dict(data)
    return dict(raw)


def _norm_vec3(v: list[float]) -> list[float] | None:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n <= 1e-12:
        return None
    return [v[0] / n, v[1] / n, v[2] / n]


def _point_to_line_dist(pt: list[float], orig: list[float], direction: list[float]) -> float:
    d = _norm_vec3(direction)
    if d is None:
        return float("inf")
    v = [pt[i] - orig[i] for i in range(3)]
    proj = v[0] * d[0] + v[1] * d[1] + v[2] * d[2]
    return math.sqrt(sum((v[i] - proj * d[i]) ** 2 for i in range(3)))


def _axis_angle_deg_abs(a: list[float], b: list[float]) -> float:
    ua = _norm_vec3(a)
    ub = _norm_vec3(b)
    if ua is None or ub is None:
        return 180.0
    dot = abs(ua[0] * ub[0] + ua[1] * ub[1] + ua[2] * ub[2])
    return math.degrees(math.acos(min(1.0, max(0.0, dot))))


def _dim_semantic_kind(dim: Mapping[str, Any]) -> str:
    raw_t = dim.get("type")
    if raw_t == _DIM_TYPE_RADIUS or str(raw_t).lower() == "radius":
        return "radius"
    if raw_t == _DIM_TYPE_DIAMETER or str(raw_t).lower() == "diameter":
        return "diameter"
    if raw_t == _DIM_TYPE_ANGLE or str(raw_t).lower() == "angle":
        return "angle"
    if raw_t == _DIM_TYPE_LINEAR or str(raw_t).lower() == "linear":
        return "linear"
    sym = str(dim.get("symbol") or "").lower()
    if sym.startswith("r") and sym[1:].isdigit():
        return "radius"
    if sym.startswith("d") and sym[1:].isdigit():
        return "unknown"
    return "unknown"


def _surface_matches_locator(
    surfaces: list[Any], locator: Mapping[str, Any], *, tol_mm: float
) -> list[dict[str, Any]]:
    if locator.get("kind") != "circle_center_world_mm":
        return []
    exp_ctr = locator.get("center_mm")
    exp_nrm = locator.get("normal")
    exp_r = locator.get("radius_mm")
    if not (is_vec3(exp_ctr) and is_finite_number(exp_r)):
        return []
    hits: list[dict[str, Any]] = []
    for s in surfaces:
        if not isinstance(s, Mapping):
            continue
        raw_t = s.get("type")
        st = str(s.get("surface_type") or "").upper()
        if raw_t != _PRO_SRF_CYL and st != "CYLINDER":
            continue
        if not (
            is_vec3(s.get("origin"))
            and is_vec3(s.get("axis"))
            and is_finite_number(s.get("radius"))
        ):
            continue
        s_orig = [float(v) for v in s["origin"]]
        s_axis = [float(v) for v in s["axis"]]
        s_r = float(s["radius"])
        if abs(s_r - float(exp_r)) > tol_mm:
            continue
        if is_vec3(exp_nrm) and _axis_angle_deg_abs(s_axis, [float(v) for v in exp_nrm]) > 1.0:
            continue
        dist = _point_to_line_dist(
            s_orig,
            [float(v) for v in exp_ctr],
            [float(v) for v in exp_nrm] if is_vec3(exp_nrm) else s_axis,
        )
        if dist <= tol_mm:
            hits.append(dict(s))
    return hits


def _feature_matches_name(feat: Mapping[str, Any], target_names: set[str]) -> bool:
    fname = str(feat.get("name") or "")
    fid = feat.get("id")
    if fname and fname in target_names:
        return True
    if fname and fname.lower() in {n.lower() for n in target_names}:
        return True
    if fid is not None and str(fid) in target_names:
        return True
    return False


def _collect_dims_from_inspection(
    insp: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    features = [f for f in (insp.get("features") or []) if isinstance(f, Mapping)]
    dims: list[dict[str, Any]] = []
    seen_dim_ids: set[Any] = set()
    for f in features:
        f_copy = dict(f)
        for d in f.get("dimensions") or []:
            if isinstance(d, Mapping):
                dd = dict(d)
                dd.setdefault("owner_feature_id", f.get("id"))
                dd.setdefault("owner_feature_name", f.get("name"))
                key = (
                    dd.get("id")
                    if dd.get("id") is not None
                    else (dd.get("owner_feature_name"), dd.get("symbol"))
                )
                if key not in seen_dim_ids:
                    seen_dim_ids.add(key)
                    dims.append(dd)
        _ = f_copy
    for d in insp.get("dimensions") or []:
        if isinstance(d, Mapping):
            dd = dict(d)
            key = (
                dd.get("id")
                if dd.get("id") is not None
                else (dd.get("owner_feature_name"), dd.get("symbol"))
            )
            if key not in seen_dim_ids:
                seen_dim_ids.add(key)
                dims.append(dd)
    return [dict(f) for f in features], dims


def _deny(
    status: str,
    code: str,
    message: str,
    *,
    param_id: str | None = None,
    candidates: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ok": False,
        "status": status,
        "error_code": code,
        "message": message,
        "param_id": param_id,
        "native_write_allowed": False,
    }
    if candidates is not None:
        out["candidates"] = candidates
    return out


def resolve_rebuilt_parameter_target(
    doc: dict[str, Any],
    param_id: str,
    inspection: Mapping[str, Any],
    *,
    doc_key: str | None = None,
    node_to_labels: Mapping[str, list[str]] | None = None,
    expected_model_id: str | None = None,
    expected_revision: int | None = None,
    locator_tol_mm: float = 0.05,
    value_tol: float = 0.01,
) -> dict[str, Any]:
    """Safely resolve a ``creo-analysis/1`` parameter binding to one native Creo dimension.

    Never picks by hardcoded symbol (e.g. ``d25``) or first matching value.
    Returns ``native_write_allowed=False`` on any ambiguity, mismatch, or stale revision.
    """
    val = validate_creo_analysis_doc(doc, run_compile_preflight=False, require_baseline=False)
    if val["errors"]:
        return _deny(
            "rejected",
            val["errors"][0].get("code", "INVALID_ANALYSIS_DOC"),
            val["errors"][0].get("message", "Invalid creo-analysis/1 document."),
            param_id=param_id,
        )
    payload = doc.get("payload") or {}
    docs = payload.get("documents") or {}
    eff_key = doc_key or payload.get("root")
    if eff_key not in docs:
        return _deny(
            "not_found", "DOC_KEY_NOT_FOUND", f"Document {eff_key!r} not found.", param_id=param_id
        )
    entry = docs[eff_key]
    graph = (entry.get("ir") or {}).get("graph") if isinstance(entry.get("ir"), dict) else None
    if not isinstance(graph, dict):
        return _deny(
            "blocked",
            "ANALYSIS_ONLY_NO_GRAPH",
            f"Document {eff_key!r} has ir.graph=null; parameters are not drivable.",
            param_id=param_id,
        )

    matches = [
        p
        for p in (entry.get("parameters") or [])
        if isinstance(p, Mapping) and p.get("id") == param_id
    ]
    if not matches:
        return _deny(
            "not_found",
            "PARAM_NOT_FOUND",
            f"Parameter {param_id!r} not found in document {eff_key!r}.",
            param_id=param_id,
        )
    if len(matches) > 1:
        return _deny(
            "ambiguous",
            "DUPLICATE_PARAM_BINDING",
            f"Parameter {param_id!r} appears {len(matches)} times in {eff_key!r}; refusing write.",
            param_id=param_id,
        )
    param = dict(matches[0])
    if param.get("driving") in ("derived_only", "blocked_non_drivable"):
        return _deny(
            "blocked",
            "PARAM_NOT_DRIVABLE",
            f"Parameter {param_id!r} has driving={param.get('driving')!r}; cannot edit directly.",
            param_id=param_id,
        )
    binding = param.get("binding")
    if not isinstance(binding, str) or not binding:
        return _deny(
            "blocked",
            "MISSING_PARAM_BINDING",
            f"Parameter {param_id!r} lacks a valid RFC 6901 binding pointer.",
            param_id=param_id,
        )

    ptr_res = resolve_graph_parameter_pointer(
        graph,
        binding,
        expected_node_id=param.get("node_id"),
        expected_semantic=param.get("semantic"),
        expected_entity_id=param.get("entity_id"),
    )
    if not ptr_res["ok"]:
        return _deny(
            "mismatch",
            ptr_res["code"],
            ptr_res["message"],
            param_id=param_id,
        )

    # Check model identity & revision guard
    actual_model_id = inspection.get("model_id")
    actual_revision = inspection.get("revision")
    if (
        expected_model_id is not None
        and actual_model_id is not None
        and actual_model_id != expected_model_id
    ):
        return _deny(
            "stale",
            "MODEL_ID_MISMATCH",
            f"Model ID mismatch: expected {expected_model_id}, got {actual_model_id}.",
            param_id=param_id,
        )
    if (
        expected_revision is not None
        and actual_revision is not None
        and actual_revision != expected_revision
    ):
        return _deny(
            "stale",
            "STALE_REVISION",
            f"Stale revision: expected {expected_revision}, got {actual_revision}.",
            param_id=param_id,
        )

    insp = _unwrap_inspection(inspection)
    features, dims = _collect_dims_from_inspection(insp)
    surfaces = insp.get("surfaces") if isinstance(insp.get("surfaces"), list) else []
    node_id = str(ptr_res["node_id"])
    semantic = str(param.get("semantic") or "")
    target_val = float(param["value"]) if is_finite_number(param.get("value")) else None
    if target_val is None:
        return _deny(
            "blocked",
            "INVALID_PARAM_VALUE",
            f"Parameter {param_id!r} has non-numeric value {param.get('value')!r}.",
            param_id=param_id,
        )

    # Narrow candidate features by explicit node_to_labels mapping
    allowed_labels: set[str] = set()
    if isinstance(node_to_labels, Mapping) and node_id in node_to_labels:
        allowed_labels.update(str(lbl) for lbl in (node_to_labels[node_id] or []) if lbl)
    if not allowed_labels and node_id:
        # Fallback ONLY if a feature literally carries the exact node_id label
        if any(_feature_matches_name(f, {node_id}) for f in features):
            allowed_labels.add(node_id)

    # Verify geometric locator if present (disambiguates equal-diameter holes!)
    locator = param.get("locator") if isinstance(param.get("locator"), Mapping) else None
    locator_verified = False
    if locator is not None and locator.get("kind") == "circle_center_world_mm" and surfaces:
        matched_surfs = _surface_matches_locator(surfaces, locator, tol_mm=locator_tol_mm)
        if not matched_surfs:
            return _deny(
                "not_found",
                "LOCATOR_GEOMETRY_NOT_FOUND",
                (
                    f"No cylindrical surface matches locator center={locator.get('center_mm')} "
                    f"radius={locator.get('radius_mm')} within {locator_tol_mm} mm."
                ),
                param_id=param_id,
            )
        locator_verified = True

    # Stage 4B semantic-specific fail-closed guards
    if semantic in ("extrude_depth", "extrude_depth2") and locator is not None:
        if locator.get("kind") == "extrude_depth_side":
            ec = str(locator.get("end_condition") or "blind").lower()
            if ec not in ("blind", "midplane", ""):
                return _deny(
                    "blocked",
                    "DERIVED_OR_NON_BLIND_EXTRUDE",
                    (
                        f"Extrude parameter {param_id!r} uses non-blind end_condition={ec!r}; "
                        "refusing direct depth write."
                    ),
                    param_id=param_id,
                )
            other_mm = locator.get("other_side_depth_mm")
            if (
                locator.get("both_sides") is True
                and is_finite_number(other_mm)
                and abs(float(other_mm) - target_val) <= value_tol
            ):
                return _deny(
                    "ambiguous",
                    "AMBIGUOUS_EXTRUDE_DEPTH_SIDES",
                    (
                        f"Dual-sided extrude {node_id!r} has equal side depths "
                        f"({target_val} mm vs {other_mm} mm); refusing ambiguous write."
                    ),
                    param_id=param_id,
                )
    elif semantic in ("fillet_radius", "chamfer_distance", "chamfer_distance2", "chamfer_angle"):
        insp_edges = insp.get("edges") if isinstance(insp.get("edges"), list) else []
        anchors = (
            locator.get("edge_anchors_mm")
            if locator is not None and locator.get("kind") == "feature_edge_anchors"
            else None
        )
        if isinstance(anchors, list) and anchors and insp_edges:
            edge_tol = max(locator_tol_mm, 0.25)
            for anc in anchors:
                if not is_vec3(anc):
                    return _deny(
                        "mismatch",
                        "EDGE_ANCHOR_MISMATCH",
                        f"Invalid edge anchor {anc} for {param_id!r}.",
                        param_id=param_id,
                    )
                anc_v = [float(c) for c in anc]
                if _edge_matches_anchor(insp_edges, anc_v, tol_mm=edge_tol):
                    continue
                # On a post-fillet rebuilt model the original sharp corner edge is
                # consumed by the fillet cylinder of radius R (axis lies <= R*sqrt(2)
                # from the original sharp corner for a 90-deg blend).
                cyl_near = False
                if semantic == "fillet_radius" and surfaces:
                    cyl_tol = target_val * math.sqrt(2.0) + max(locator_tol_mm, 0.5)
                    for s in surfaces:
                        if not isinstance(s, Mapping):
                            continue
                        if (
                            s.get("type") != _PRO_SRF_CYL
                            and str(s.get("surface_type") or "").upper() != "CYLINDER"
                        ):
                            continue
                        if not (
                            is_vec3(s.get("origin"))
                            and is_vec3(s.get("axis"))
                            and is_finite_number(s.get("radius"))
                        ):
                            continue
                        if abs(float(s["radius"]) - target_val) > value_tol:
                            continue
                        dist = _point_to_line_dist(
                            anc_v,
                            [float(c) for c in s["origin"]],
                            [float(c) for c in s["axis"]],
                        )
                        if dist <= cyl_tol:
                            cyl_near = True
                            break
                if not cyl_near:
                    return _deny(
                        "mismatch",
                        "EDGE_ANCHOR_MISMATCH",
                        (
                            f"Edge anchor {anc} for {param_id!r} not found in rebuilt edges "
                            f"within {edge_tol} mm."
                        ),
                        param_id=param_id,
                    )
            locator_verified = True
    elif semantic == "circular_pattern_angle" and locator is not None:
        if locator.get("kind") == "pattern_spec" and locator.get("full_circle") is True:
            return _deny(
                "blocked",
                "DERIVED_FULL_CIRCLE_ANGLE",
                (
                    f"Circular pattern {node_id!r} has full_circle=true; angle is fixed at 360 deg "
                    "and cannot be edited directly."
                ),
                param_id=param_id,
            )
    elif semantic in ("sketch_length", "sketch_distance", "sketch_angle"):
        if locator is None or locator.get("kind") != "sketch_dimension_refs":
            return _deny(
                "blocked",
                "UNBOUND_OR_NON_DRIVING_SKETCH_DIM",
                f"Sketch dimension {param_id!r} lacks sketch_dimension_refs locator.",
                param_id=param_id,
            )
        if (
            locator.get("driving_flag") is not True
            or locator.get("refs_bound") is not True
            or locator.get("has_conflict") is True
        ):
            return _deny(
                "blocked",
                "UNBOUND_OR_NON_DRIVING_SKETCH_DIM",
                (
                    f"Sketch dimension {param_id!r} is non-driving, unbound, or conflicting "
                    f"(driving_flag={locator.get('driving_flag')}, "
                    f"refs_bound={locator.get('refs_bound')}, "
                    f"has_conflict={locator.get('has_conflict')})."
                ),
                param_id=param_id,
            )
        sk_node = ptr_res.get("node") or {}
        known_eids = {
            str(p["eid"])
            for p in (sk_node.get("profile") or [])
            if isinstance(p, Mapping) and p.get("eid") is not None
        }
        ent_ids = locator.get("entity_ids") or []
        if not ent_ids or not all(str(eid) in known_eids for eid in ent_ids):
            return _deny(
                "blocked",
                "UNBOUND_OR_NON_DRIVING_SKETCH_DIM",
                (
                    f"Sketch dimension {param_id!r} references missing profile entity id(s): "
                    f"{ent_ids}."
                ),
                param_id=param_id,
            )

    # Filter dimensions belonging to the target feature (or fail closed if no feature scope!)
    scoped_dims: list[dict[str, Any]] = []
    if allowed_labels:
        matched_feat_ids = {
            f.get("id")
            for f in features
            if _feature_matches_name(f, allowed_labels) and f.get("id") is not None
        }
        for d in dims:
            own_name = str(d.get("owner_feature_name") or "")
            own_id = d.get("owner_feature_id")
            if (own_name and own_name in allowed_labels) or (
                own_id is not None and own_id in matched_feat_ids
            ):
                scoped_dims.append(d)
            elif own_name and own_name.lower() in {lbl.lower() for lbl in allowed_labels}:
                scoped_dims.append(d)
    else:
        return _deny(
            "ambiguous",
            "MISSING_FEATURE_LABEL_BINDING",
            (
                f"Cannot safely scope parameter {param_id!r} (node_id={node_id!r}) without "
                "node_to_labels mapping or matching feature name; refusing global value search."
            ),
            param_id=param_id,
        )

    # Match semantic + numeric value (explicitly distinguishing radius vs diameter)
    candidates: list[dict[str, Any]] = []
    is_circle_rad = semantic in ("circle_radius", "hole_radius", "fillet_radius")
    is_circle_dia = semantic in ("circle_diameter", "hole_diameter")
    for d in scoped_dims:
        if d.get("relation_driven") is True or d.get("editable") is False:
            continue
        raw_dv = d.get("value")
        if not is_finite_number(raw_dv):
            continue
        dv = float(raw_dv)
        dkind = _dim_semantic_kind(d)
        if is_circle_rad:
            if dkind == "radius" and abs(dv - target_val) <= value_tol:
                native_sem, scale = "radius", 1.0
            elif dkind == "diameter" and abs(dv - 2.0 * target_val) <= value_tol:
                native_sem, scale = "diameter", 2.0
            elif dkind == "unknown" and abs(dv - target_val) <= value_tol:
                native_sem, scale = "radius", 1.0
            elif dkind == "unknown" and abs(dv - 2.0 * target_val) <= value_tol:
                native_sem, scale = "diameter", 2.0
            else:
                continue
        elif is_circle_dia:
            if dkind == "diameter" and abs(dv - target_val) <= value_tol:
                native_sem, scale = "diameter", 1.0
            elif dkind == "radius" and abs(dv - 0.5 * target_val) <= value_tol:
                native_sem, scale = "radius", 0.5
            elif dkind == "unknown" and abs(dv - target_val) <= value_tol:
                native_sem, scale = "diameter", 1.0
            elif dkind == "unknown" and abs(dv - 0.5 * target_val) <= value_tol:
                native_sem, scale = "radius", 0.5
            else:
                continue
        else:
            if abs(dv - target_val) > value_tol:
                continue
            allowed_kinds = _SEMANTIC_DIM_TYPE_HINTS.get(semantic)
            if allowed_kinds is not None and dkind not in allowed_kinds:
                continue
            if semantic in (
                "extrude_depth",
                "extrude_depth2",
                "chamfer_distance",
                "chamfer_distance2",
                "hole_depth",
                "shell_thickness",
                "linear_pattern_spacing",
                "sketch_length",
                "sketch_distance",
            ) and dkind in ("angle",):
                continue
            native_sem, scale = dkind if dkind != "unknown" else semantic, 1.0

        selector: dict[str, Any] = {}
        if d.get("id") is not None:
            selector["id"] = int(d["id"])
        elif d.get("owner_feature_name") and d.get("symbol"):
            selector["feature"] = d["owner_feature_name"]
            selector["symbol"] = d["symbol"]
        elif d.get("symbol"):
            selector["symbol"] = d["symbol"]
        else:
            continue
        if d.get("owner_feature_id") is not None:
            selector["expected_owner"] = int(d["owner_feature_id"])
        candidates.append(
            {
                "dimension_id": d.get("id"),
                "symbol": d.get("symbol"),
                "owner_feature_id": d.get("owner_feature_id"),
                "owner_feature_name": d.get("owner_feature_name"),
                "native_semantic": native_sem,
                "value_scale": scale,
                "current_native_value": dv,
                "dimension_selector": selector,
            }
        )

    if len(candidates) == 0:
        return _deny(
            "not_found",
            "DIMENSION_NOT_FOUND",
            (
                f"No editable dimension in feature(s) {sorted(allowed_labels)} matched "
                f"{param_id}={target_val} ({semantic})."
            ),
            param_id=param_id,
        )
    if len(candidates) > 1:
        return _deny(
            "ambiguous",
            "AMBIGUOUS_DIMENSION_TARGET",
            (
                f"Parameter {param_id!r} matched {len(candidates)} editable dimensions in "
                f"{sorted(allowed_labels)}; refusing write."
            ),
            param_id=param_id,
            candidates=candidates,
        )

    chosen = candidates[0]
    return {
        "ok": True,
        "status": "resolved",
        "native_write_allowed": True,
        "doc_key": eff_key,
        "param_id": param_id,
        "node_id": node_id,
        "node_index": ptr_res["node_index"],
        "canonical_pointer": ptr_res["canonical_pointer"],
        "legacy_pointer_resolved": ptr_res["legacy_pointer_resolved"],
        "semantic": semantic,
        "unit": param.get("unit"),
        "model_id": expected_model_id if expected_model_id is not None else actual_model_id,
        "revision": expected_revision if expected_revision is not None else actual_revision,
        "feature": chosen["owner_feature_name"],
        "dimension_selector": chosen["dimension_selector"],
        "native_semantic": chosen["native_semantic"],
        "value_scale": chosen["value_scale"],
        "current_param_value": target_val,
        "current_native_value": chosen["current_native_value"],
        "locator_verified": locator_verified,
    }


def build_dimension_edit_request(
    resolved_target: Mapping[str, Any], new_param_value: float
) -> dict[str, Any]:
    """Build exact ``creo_set_dimensions`` kwargs from a uniquely resolved target."""
    if not resolved_target.get("native_write_allowed") or resolved_target.get("ok") is not True:
        raise ValueError(
            f"Refusing to build edit request: {resolved_target.get('error_code')}: "
            f"{resolved_target.get('message')}"
        )
    sem = str(resolved_target.get("semantic") or "")
    ok_v, err_code, err_msg, clean_val = _validate_semantic_new_value(sem, new_param_value)
    if not ok_v or clean_val is None:
        raise ValueError(f"{err_code}: {err_msg}")
    scale = float(resolved_target.get("value_scale") or 1.0)
    new_native = float(clean_val) * scale
    sel = dict(resolved_target["dimension_selector"])
    sel["value"] = new_native
    return {
        "model_id": resolved_target["model_id"],
        "expected_revision": resolved_target["revision"],
        "values": [sel],
        "verify_mode": "final_reload",
    }


def _pt_close_2d(a: tuple[float, float], b: tuple[float, float], tol: float = 1e-6) -> bool:
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= tol


def _line_endpoints_m(prim: Mapping[str, Any]) -> tuple[float, float, float, float] | None:
    if prim.get("kind") != "line":
        return None
    keys = ("x1", "y1", "x2", "y2")
    if not all(is_finite_number(prim.get(k)) for k in keys):
        return None
    return (float(prim["x1"]), float(prim["y1"]), float(prim["x2"]), float(prim["y2"]))


def _sync_sketch_line_length_or_distance(
    sk_node: dict[str, Any],
    *,
    semantic: str,
    ref_eids: list[str],
    new_value_m: float,
    tol_m: float = 1e-6,
) -> tuple[bool, str | None, str | None]:
    """Deterministically sync axis-aligned 4-line rectangle (or single line) profile."""
    profile = sk_node.get("profile")
    if not isinstance(profile, list) or not profile:
        return False, "SKETCH_GEOMETRY_SYNC_AMBIGUOUS", "Sketch profile is empty."
    non_constr = [
        (i, p)
        for i, p in enumerate(profile)
        if isinstance(p, dict) and p.get("construction") is not True
    ]
    by_eid = {str(p.get("eid")): p for _, p in non_constr if p.get("eid") is not None}
    for eid in ref_eids:
        if eid not in by_eid:
            return (
                False,
                "UNBOUND_OR_NON_DRIVING_SKETCH_DIM",
                f"Sketch entity eid {eid!r} missing from profile.",
            )

    if semantic == "sketch_length" and len(ref_eids) == 1:
        target_p = by_eid[ref_eids[0]]
        ep = _line_endpoints_m(target_p)
        if ep is None:
            return (
                False,
                "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                "sketch_length sync only supports straight line entities.",
            )
        x1, y1, x2, y2 = ep
        dx, dy = x2 - x1, y2 - y1
        is_horiz = abs(dy) <= tol_m and abs(dx) > tol_m
        is_vert = abs(dx) <= tol_m and abs(dy) > tol_m
        if not (is_horiz or is_vert):
            return (
                False,
                "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                "Oblique sketch line sync is ambiguous; refusing partial mutation.",
            )
        # Standalone single open line
        if len(non_constr) == 1:
            if is_horiz:
                if x2 >= x1:
                    target_p["x2"] = x1 + new_value_m
                else:
                    target_p["x1"] = x2 + new_value_m
            else:
                if y2 >= y1:
                    target_p["y2"] = y1 + new_value_m
                else:
                    target_p["y1"] = y2 + new_value_m
            return True, None, None
        # Closed 4-line axis-aligned rectangle
        if len(non_constr) == 4 and all(_line_endpoints_m(p) is not None for _, p in non_constr):
            return _sync_axis_aligned_rect(
                [p for _, p in non_constr],
                axis="x" if is_horiz else "y",
                new_span_m=new_value_m,
                tol_m=tol_m,
            )
        return (
            False,
            "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
            f"Unsupported profile topology ({len(non_constr)} entities) for sketch_length sync.",
        )

    if semantic == "sketch_distance" and len(ref_eids) == 2:
        p_a = by_eid[ref_eids[0]]
        p_b = by_eid[ref_eids[1]]
        ep_a = _line_endpoints_m(p_a)
        ep_b = _line_endpoints_m(p_b)
        if ep_a is None or ep_b is None:
            return (
                False,
                "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                "sketch_distance sync only supports pairs of parallel axis-aligned lines.",
            )
        a_horiz = abs(ep_a[3] - ep_a[1]) <= tol_m and abs(ep_a[2] - ep_a[0]) > tol_m
        b_horiz = abs(ep_b[3] - ep_b[1]) <= tol_m and abs(ep_b[2] - ep_b[0]) > tol_m
        a_vert = abs(ep_a[2] - ep_a[0]) <= tol_m and abs(ep_a[3] - ep_a[1]) > tol_m
        b_vert = abs(ep_b[2] - ep_b[0]) <= tol_m and abs(ep_b[3] - ep_b[1]) > tol_m
        if not ((a_horiz and b_horiz) or (a_vert and b_vert)):
            return (
                False,
                "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                "Non-parallel or oblique line pair for sketch_distance sync.",
            )
        if len(non_constr) == 4 and all(_line_endpoints_m(p) is not None for _, p in non_constr):
            return _sync_axis_aligned_rect(
                [p for _, p in non_constr],
                axis="y" if a_horiz else "x",
                new_span_m=new_value_m,
                tol_m=tol_m,
            )
        return (
            False,
            "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
            f"Unsupported profile topology ({len(non_constr)} entities) for sketch_distance sync.",
        )

    return (
        False,
        "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
        f"Geometry sync for {semantic!r} with refs={ref_eids!r} is ambiguous.",
    )


def _sync_axis_aligned_rect(
    lines: list[dict[str, Any]], *, axis: str, new_span_m: float, tol_m: float = 1e-6
) -> tuple[bool, str | None, str | None]:
    xs: list[float] = []
    ys: list[float] = []
    endpoints: list[tuple[float, float]] = []
    for p in lines:
        ep = _line_endpoints_m(p)
        if ep is None:
            return False, "SKETCH_GEOMETRY_SYNC_AMBIGUOUS", "Non-line entity in rectangle."
        x1, y1, x2, y2 = ep
        if not (
            (abs(y2 - y1) <= tol_m and abs(x2 - x1) > tol_m)
            or (abs(x2 - x1) <= tol_m and abs(y2 - y1) > tol_m)
        ):
            return (
                False,
                "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                "Rectangle contains oblique line; refusing sync.",
            )
        xs.extend([x1, x2])
        ys.extend([y1, y2])
        endpoints.extend([(x1, y1), (x2, y2)])
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    corners = [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]
    if xmax - xmin <= tol_m or ymax - ymin <= tol_m:
        return False, "SKETCH_GEOMETRY_SYNC_AMBIGUOUS", "Degenerate rectangle."
    for c in corners:
        cnt = sum(1 for pt in endpoints if _pt_close_2d(pt, c, tol=tol_m))
        if cnt != 2:
            return (
                False,
                "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                "4-line profile is not a closed axis-aligned rectangle.",
            )
    # Keep min coordinate anchored, shift max coordinate to min + new_span_m
    if axis == "x":
        new_max = xmin + new_span_m
        for p in lines:
            if abs(float(p["x1"]) - xmax) <= tol_m:
                p["x1"] = new_max
            if abs(float(p["x2"]) - xmax) <= tol_m:
                p["x2"] = new_max
    else:
        new_max = ymin + new_span_m
        for p in lines:
            if abs(float(p["y1"]) - ymax) <= tol_m:
                p["y1"] = new_max
            if abs(float(p["y2"]) - ymax) <= tol_m:
                p["y2"] = new_max
    # Verify loop remains strictly closed (every corner still has degree 2)
    new_pts: list[tuple[float, float]] = []
    for p in lines:
        new_pts.append((float(p["x1"]), float(p["y1"])))
        new_pts.append((float(p["x2"]), float(p["y2"])))
    new_corners = (
        [(xmin, ymin), (xmin + new_span_m, ymin), (xmin + new_span_m, ymax), (xmin, ymax)]
        if axis == "x"
        else [(xmin, ymin), (xmax, ymin), (xmax, ymin + new_span_m), (xmin, ymin + new_span_m)]
    )
    for c in new_corners:
        if sum(1 for pt in new_pts if _pt_close_2d(pt, c, tol=tol_m)) != 2:
            return (
                False,
                "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                "Loop closure check failed after sketch sync.",
            )
    return True, None, None


def apply_graph_parameter_edit(
    doc: dict[str, Any],
    param_id: str,
    new_value: float | int,
    *,
    doc_key: str | None = None,
    run_compile_preflight: bool = True,
) -> dict[str, Any]:
    """Fail-closed RFC 6901 edit of a ``creo-analysis/1`` IR graph parameter.

    Validates doc, binding, drivability, semantic bounds, syncs coupled sketch
    geometry when unambiguous (rectangles / single lines / circles), runs
    ``compile_sw_graph`` preflight, refreshes ``parameters[]``, and recomputes
    ``integrity.payload_sha256``. Returns ``native_write_allowed=False`` with
    zero partial mutation on any violation.
    """
    val = validate_creo_analysis_doc(doc, run_compile_preflight=False, require_baseline=False)
    if val["errors"]:
        return _deny(
            "rejected",
            val["errors"][0].get("code", "INVALID_ANALYSIS_DOC"),
            val["errors"][0].get("message", "Invalid creo-analysis/1 document."),
            param_id=param_id,
        )
    payload = doc.get("payload") or {}
    docs = payload.get("documents") or {}
    eff_key = doc_key or payload.get("root")
    if eff_key not in docs:
        return _deny(
            "not_found", "DOC_KEY_NOT_FOUND", f"Document {eff_key!r} not found.", param_id=param_id
        )
    entry = docs[eff_key]
    graph = (entry.get("ir") or {}).get("graph") if isinstance(entry.get("ir"), dict) else None
    if not isinstance(graph, dict):
        return _deny(
            "blocked",
            "ANALYSIS_ONLY_NO_GRAPH",
            f"Document {eff_key!r} has ir.graph=null; cannot edit IR graph.",
            param_id=param_id,
        )

    matches = [
        p
        for p in (entry.get("parameters") or [])
        if isinstance(p, Mapping) and p.get("id") == param_id
    ]
    if not matches:
        return _deny(
            "not_found",
            "PARAM_NOT_FOUND",
            f"Parameter {param_id!r} not found in document {eff_key!r}.",
            param_id=param_id,
        )
    if len(matches) > 1:
        return _deny(
            "ambiguous",
            "DUPLICATE_PARAM_BINDING",
            f"Parameter {param_id!r} appears {len(matches)} times in {eff_key!r}.",
            param_id=param_id,
        )
    param = dict(matches[0])
    if param.get("kind") == "derived" or param.get("driving") in (
        "derived_only",
        "blocked_non_drivable",
    ):
        return _deny(
            "blocked",
            "PARAM_NOT_DRIVABLE",
            (
                f"Parameter {param_id!r} (kind={param.get('kind')!r}, "
                f"driving={param.get('driving')!r}) cannot be edited."
            ),
            param_id=param_id,
        )
    binding = param.get("binding")
    if not isinstance(binding, str) or not binding:
        return _deny(
            "blocked",
            "MISSING_PARAM_BINDING",
            f"Parameter {param_id!r} lacks a valid RFC 6901 binding pointer.",
            param_id=param_id,
        )
    semantic = str(param.get("semantic") or "")
    ok_v, err_code, err_msg, clean_val = _validate_semantic_new_value(semantic, new_value)
    if not ok_v or clean_val is None:
        return _deny(
            "rejected", err_code or "INVALID_VALUE", err_msg or "Invalid value.", param_id=param_id
        )

    locator = param.get("locator") if isinstance(param.get("locator"), Mapping) else None
    if semantic in ("extrude_depth", "extrude_depth2") and locator is not None:
        if locator.get("kind") == "extrude_depth_side":
            ec = str(locator.get("end_condition") or "blind").lower()
            if ec not in ("blind", "midplane", ""):
                return _deny(
                    "blocked",
                    "DERIVED_OR_NON_BLIND_EXTRUDE",
                    f"Extrude {param_id!r} uses non-blind end_condition={ec!r}.",
                    param_id=param_id,
                )
    if semantic == "circular_pattern_angle" and locator is not None:
        if locator.get("kind") == "pattern_spec" and locator.get("full_circle") is True:
            return _deny(
                "blocked",
                "DERIVED_FULL_CIRCLE_ANGLE",
                f"Circular pattern {param.get('node_id')!r} has full_circle=true.",
                param_id=param_id,
            )
    if semantic in ("sketch_length", "sketch_distance", "sketch_angle"):
        if (
            locator is None
            or locator.get("kind") != "sketch_dimension_refs"
            or locator.get("driving_flag") is not True
            or locator.get("refs_bound") is not True
            or locator.get("has_conflict") is True
        ):
            return _deny(
                "blocked",
                "UNBOUND_OR_NON_DRIVING_SKETCH_DIM",
                f"Sketch dimension {param_id!r} is non-driving, unbound, or conflicting.",
                param_id=param_id,
            )

    new_doc = copy.deepcopy(doc)
    new_entry = new_doc["payload"]["documents"][eff_key]
    new_graph = new_entry["ir"]["graph"]
    ptr_res = resolve_graph_parameter_pointer(
        new_graph,
        binding,
        expected_node_id=param.get("node_id"),
        expected_semantic=semantic or None,
        expected_entity_id=param.get("entity_id"),
    )
    if not ptr_res["ok"]:
        return _deny("mismatch", ptr_res["code"], ptr_res["message"], param_id=param_id)

    canon_ptr = str(ptr_res["canonical_pointer"])
    tokens = canon_ptr.lstrip("/").split("/")
    node = new_graph["nodes"][int(tokens[1])]
    field0 = tokens[2]
    leaf = tokens[-1]
    old_param_val = param.get("value")

    # Convert new value back to IR graph units
    unit = str(param.get("unit") or "").lower()
    if semantic in ("linear_pattern_count", "circular_pattern_count"):
        ir_val: Any = int(clean_val)
    elif unit == "mm":
        ir_val = float(clean_val) / 1000.0
    elif unit == "deg" and leaf == "angle":
        ir_val = math.radians(float(clean_val))
    elif unit == "deg" and leaf == "angle_deg":
        ir_val = float(clean_val)
    elif unit == "deg" and field0 == "dimensions":
        dim_idx = int(tokens[3])
        dim_obj = node["dimensions"][dim_idx]
        ir_val = (
            float(clean_val)
            if str(dim_obj.get("unit") or "").lower() == "deg"
            else math.radians(float(clean_val))
        )
    else:
        ir_val = float(clean_val)

    # Apply mutation + coupled geometry sync
    if semantic in ("circle_radius", "circle_diameter"):
        if field0 == "dimensions":
            dim_idx = int(tokens[3])
            node["dimensions"][dim_idx]["value"] = ir_val
        elif field0 == "profile":
            p_idx = int(tokens[3])
            node["profile"][p_idx][leaf] = ir_val
        ent_id = param.get("entity_id")
        if ent_id is not None:
            for prim in node.get("profile") or []:
                if isinstance(prim, dict) and str(prim.get("eid")) == str(ent_id):
                    if prim.get("kind") == "circle":
                        if "radius" in prim:
                            prim["radius"] = ir_val if semantic == "circle_radius" else ir_val * 0.5
                        if "diameter" in prim:
                            prim["diameter"] = (
                                ir_val * 2.0 if semantic == "circle_radius" else ir_val
                            )
    elif semantic in ("sketch_length", "sketch_distance", "sketch_angle"):
        ref_eids = [str(eid) for eid in (locator.get("entity_ids") or [])]
        ok_sync, s_code, s_msg = _sync_sketch_line_length_or_distance(
            node,
            semantic=semantic,
            ref_eids=ref_eids,
            new_value_m=float(clean_val) / 1000.0,
        )
        if not ok_sync:
            return _deny(
                "blocked",
                s_code or "SKETCH_GEOMETRY_SYNC_AMBIGUOUS",
                s_msg or "Sketch geometry sync failed.",
                param_id=param_id,
            )
        dim_idx = int(tokens[3])
        node["dimensions"][dim_idx]["value"] = ir_val
    else:
        # Scalar node field update
        node[leaf] = ir_val

    compile_summary: dict[str, Any] | None = None
    if run_compile_preflight:
        try:
            comp = compile_sw_graph(new_graph)
        except CrossCADCompilationError as exc:
            return _deny(
                "rejected",
                "GRAPH_RECOMPILE_FAILED",
                f"Edited graph failed offline compilation: {exc}",
                param_id=param_id,
            )
        compile_summary = {
            "operation_count": len(comp.operations),
            "warning_count": len(comp.warnings),
            "gap_count": 0,
        }

    # Refresh extracted parameters and integrity hash
    baseline_obj = new_entry.get("baseline") if isinstance(new_entry.get("baseline"), dict) else {}
    feat_map = (
        new_entry.get("feature_map") if isinstance(new_entry.get("feature_map"), list) else None
    )
    new_entry["parameters"] = _extract_parameters(
        new_graph, baseline_obj, feat_map, executable=True
    )
    new_doc.setdefault("integrity", {})["payload_sha256"] = canonical_payload_sha256(
        new_doc["payload"]
    )
    return {
        "ok": True,
        "status": "edited",
        "native_write_allowed": True,
        "doc_key": eff_key,
        "param_id": param_id,
        "semantic": semantic,
        "old_value": old_param_val,
        "new_value": clean_val,
        "canonical_pointer": canon_ptr,
        "updated_doc": new_doc,
        "updated_graph": new_graph,
        "compile_summary": compile_summary,
    }


def _extract_bbox_span_mm(insp: Mapping[str, Any]) -> list[float] | None:
    bb = insp.get("bounding_box_mm")
    if isinstance(bb, Mapping):
        if is_vec3(bb.get("min")) and is_vec3(bb.get("max")):
            return [round(float(bb["max"][i]) - float(bb["min"][i]), 6) for i in range(3)]
        if is_vec3(bb.get("size")):
            return [round(float(bb["size"][i]), 6) for i in range(3)]
    return None


def _count_surfaces(insp: Mapping[str, Any]) -> tuple[int, int]:
    surfs = insp.get("surfaces") if isinstance(insp.get("surfaces"), list) else []
    total = len(surfs)
    cyls = sum(
        1
        for s in surfs
        if isinstance(s, Mapping)
        and (
            s.get("type") == _PRO_SRF_CYL or str(s.get("surface_type") or "").upper() == "CYLINDER"
        )
    )
    return total, cyls


def verify_pattern_edit_topology(
    before_inspection: Mapping[str, Any],
    after_inspection: Mapping[str, Any],
    *,
    semantic: str,
    old_value: float | int,
    new_value: float | int,
    expected_bbox_span_delta_mm: list[float] | None = None,
    expected_cylinder_count_delta: int | None = None,
    expected_face_count_delta: int | None = None,
    tol_mm: float = 0.25,
) -> dict[str, Any]:
    """Compare rebuilt bounding-box spans, cylinder counts, and face counts after pattern edit."""
    before = _unwrap_inspection(before_inspection)
    after = _unwrap_inspection(after_inspection)
    b_span = _extract_bbox_span_mm(before)
    a_span = _extract_bbox_span_mm(after)
    b_faces, b_cyls = _count_surfaces(before)
    a_faces, a_cyls = _count_surfaces(after)
    span_delta = (
        [round(a_span[i] - b_span[i], 6) for i in range(3)]
        if b_span is not None and a_span is not None
        else None
    )
    cyl_delta = a_cyls - b_cyls
    face_delta = a_faces - b_faces
    checks: list[dict[str, Any]] = []
    failed: list[str] = []

    if expected_bbox_span_delta_mm is not None:
        if span_delta is None or len(expected_bbox_span_delta_mm) != 3:
            checks.append({"check": "bbox_span_delta_mm", "passed": False, "reason": "missing"})
            failed.append("bbox_span_delta_mm")
        else:
            max_err = max(
                abs(span_delta[i] - float(expected_bbox_span_delta_mm[i])) for i in range(3)
            )
            ok_bb = max_err <= tol_mm
            checks.append(
                {
                    "check": "bbox_span_delta_mm",
                    "passed": ok_bb,
                    "expected": expected_bbox_span_delta_mm,
                    "actual": span_delta,
                    "max_error_mm": max_err,
                }
            )
            if not ok_bb:
                failed.append("bbox_span_delta_mm")

    if expected_cylinder_count_delta is not None:
        ok_cyl = cyl_delta == int(expected_cylinder_count_delta)
        checks.append(
            {
                "check": "cylinder_count_delta",
                "passed": ok_cyl,
                "expected": int(expected_cylinder_count_delta),
                "actual": cyl_delta,
            }
        )
        if not ok_cyl:
            failed.append("cylinder_count_delta")

    if expected_face_count_delta is not None:
        ok_f = face_delta == int(expected_face_count_delta)
        checks.append(
            {
                "check": "face_count_delta",
                "passed": ok_f,
                "expected": int(expected_face_count_delta),
                "actual": face_delta,
            }
        )
        if not ok_f:
            failed.append("face_count_delta")

    return {
        "ok": not failed,
        "semantic": semantic,
        "old_value": old_value,
        "new_value": new_value,
        "checks": checks,
        "failed_checks": failed,
        "deltas": {
            "bbox_span_delta_mm": span_delta,
            "cylinder_count_delta": cyl_delta,
            "face_count_delta": face_delta,
            "before_faces": b_faces,
            "after_faces": a_faces,
            "before_cylinders": b_cyls,
            "after_cylinders": a_cyls,
        },
    }


def verify_parameter_edit_roundtrip(
    *,
    v0_mm3: float,
    v_edited_mm3: float,
    v_restored_mm3: float,
    expected_dv_mm3: float,
    dv_tol_mm3: float = 0.5,
    restore_tol_mm3: float = 0.1,
    edited_checks: list[dict[str, Any]] | None = None,
    edited_inspection: Mapping[str, Any] | None = None,
    restored_checks: list[dict[str, Any]] | None = None,
    restored_inspection: Mapping[str, Any] | None = None,
    source_models_before: Mapping[str, tuple[int, float]] | None = None,
    source_models_after: Mapping[str, tuple[int, float]] | None = None,
) -> dict[str, Any]:
    """Verify edit delta, restore accuracy, local checks, and source-model immutability."""
    actual_dv = float(v_edited_mm3) - float(v0_mm3)
    dv_err = abs(actual_dv - float(expected_dv_mm3))
    restore_err = abs(float(v_restored_mm3) - float(v0_mm3))
    failures: list[str] = []
    if dv_err > dv_tol_mm3:
        failures.append(f"DV_OUT_OF_TOLERANCE:{dv_err:.6f}>{dv_tol_mm3}")
    if restore_err > restore_tol_mm3:
        failures.append(f"RESTORE_OUT_OF_TOLERANCE:{restore_err:.6f}>{restore_tol_mm3}")

    edited_local = None
    if edited_checks and edited_inspection is not None:
        edited_local = evaluate_local_checks(edited_checks, dict(edited_inspection))
        if not edited_local["all_required_passed"]:
            failures.append(
                f"EDITED_LOCAL_CHECKS_FAILED:{edited_local['failed_checks'] + edited_local['missing_checks']}"
            )
    restored_local = None
    if restored_checks and restored_inspection is not None:
        restored_local = evaluate_local_checks(restored_checks, dict(restored_inspection))
        if not restored_local["all_required_passed"]:
            failures.append(
                f"RESTORED_LOCAL_CHECKS_FAILED:{restored_local['failed_checks'] + restored_local['missing_checks']}"
            )

    source_preserved = True
    if source_models_before and source_models_after:
        for key, (rev0, vol0) in source_models_before.items():
            after = source_models_after.get(key)
            if after is None:
                source_preserved = False
                failures.append(f"SOURCE_MODEL_MISSING:{key}")
                continue
            rev1, vol1 = after
            if rev1 != rev0 or abs(vol1 - vol0) > 1e-3:
                source_preserved = False
                failures.append(
                    f"SOURCE_MODEL_MODIFIED:{key}:rev {rev0}->{rev1},vol {vol0}->{vol1}"
                )

    return {
        "ok": not failures,
        "status": "passed" if not failures else "failed",
        "expected_dv_mm3": expected_dv_mm3,
        "actual_dv_mm3": actual_dv,
        "dv_error_mm3": dv_err,
        "restore_error_mm3": restore_err,
        "source_models_preserved": source_preserved,
        "edited_local_checks": edited_local,
        "restored_local_checks": restored_local,
        "failures": failures,
    }


def guard_ambiguous_instance(
    candidates: Sequence[Any],
    *,
    instance_path: str | None = None,
) -> dict[str, Any]:
    """Fail-closed guard for ``guard_01_ambiguous_instance`` (no write on ambiguity)."""
    count = len(candidates)
    if count == 0:
        return {
            "allowed": False,
            "candidate_count": 0,
            "unresolved_reason": "NotFound",
            "write_called": False,
            "write_call_count": 0,
            "diagnostics": ["INSTANCE_NOT_FOUND"],
        }
    if count > 1:
        if isinstance(instance_path, str) and instance_path.strip():
            target_path = instance_path.strip()
            matched = [
                cand
                for cand in candidates
                if (
                    str(cand.get("instance_path") or "").strip() == target_path
                    if isinstance(cand, Mapping)
                    else str(cand).strip() == target_path
                )
            ]
            if len(matched) == 1:
                return {
                    "allowed": True,
                    "candidate_count": 1,
                    "unresolved_reason": None,
                    "matched": matched[0],
                    "diagnostics": [],
                }
        return {
            "allowed": False,
            "candidate_count": count,
            "unresolved_reason": "MultipleCandidates",
            "write_called": False,
            "write_call_count": 0,
            "diagnostics": [
                f"AMBIGUOUS_INSTANCE: {count} candidates matched without disambiguating "
                "instance_path"
            ],
        }
    return {
        "allowed": True,
        "candidate_count": 1,
        "unresolved_reason": None,
        "matched": candidates[0],
        "diagnostics": [],
    }


def guard_readback_before_conflict(
    expected_before: float,
    readback_before: float | None,
    *,
    tol: float = 1e-6,
) -> dict[str, Any]:
    """Fail-closed guard for ``guard_02_human_edit_conflict_18mm``."""
    if (
        readback_before is None
        or isinstance(readback_before, bool)
        or not is_finite_number(readback_before)
    ):
        return {
            "allowed": False,
            "unresolved_reason": "DifferentEvaluation",
            "write_called": False,
            "write_call_count": 0,
            "readback_before": None,
            "diagnostics": ["READBACK_BEFORE_MISSING"],
        }
    actual = float(readback_before)
    expected = float(expected_before)
    if abs(actual - expected) > tol:
        return {
            "allowed": False,
            "unresolved_reason": "ConflictingIdentities",
            "write_called": False,
            "write_call_count": 0,
            "readback_before": actual,
            "diagnostics": [
                f"READBACK_BEFORE_MISMATCH: expected={expected:.6g} actual={actual:.6g}; "
                "write aborted"
            ],
        }
    return {
        "allowed": True,
        "unresolved_reason": None,
        "readback_before": actual,
        "diagnostics": [],
    }


def guard_regen_freshness_and_preservation(
    *,
    regen_ok: bool,
    measured_on_state: str,
    volume_before_m3: float,
    volume_after_m3: float | None,
    expected_volume_change_m3: float,
    previous_file_preserved: bool,
    tol_m3: float = 1e-9,
) -> dict[str, Any]:
    """Fail-closed guard for ``guard_03_stale_or_failed_regen``."""
    preserved = bool(previous_file_preserved)
    if not regen_ok:
        return {
            "passed": False,
            "regen_status": "failed",
            "measured_on_state": (
                "unmeasured" if measured_on_state == "unmeasured" else "stale_cached"
            ),
            "quarantined": True,
            "previous_file_preserved": preserved,
            "diagnostics": [
                f"REGEN_FAILED: unverified artifact quarantined; previous_file_preserved={preserved}"
            ],
        }
    volume_unchanged = volume_after_m3 is None or (
        abs(float(expected_volume_change_m3)) > tol_m3
        and abs(float(volume_after_m3) - float(volume_before_m3)) <= tol_m3
    )
    if measured_on_state == "stale_cached" or volume_unchanged:
        return {
            "passed": False,
            "regen_status": "stale",
            "measured_on_state": "stale_cached",
            "quarantined": True,
            "previous_file_preserved": preserved,
            "diagnostics": [
                "STALE_CACHED_MEASUREMENT: volume did not reflect edit; "
                "unverified artifact quarantined"
            ],
        }
    return {
        "passed": True,
        "regen_status": "current",
        "measured_on_state": "post_reload",
        "quarantined": False,
        "previous_file_preserved": preserved,
        "diagnostics": [],
    }


def guard_through_hole_integrity(
    *,
    expected_through: bool,
    plate_thickness_m: float,
    expected_volume_m3: float,
    actual_volume_m3: float,
    measured_through_hole: bool | None = None,
    measured_hole_depth_m: float | None = None,
    measured_top_wall_m: float | None = None,
    vol_tol_m3: float = 1e-8,
    len_tol_m: float = 1e-5,
) -> dict[str, Any]:
    """Silent-loss detector for ``guard_04_through_flattened_to_blind``."""
    if not expected_through:
        return {
            "passed": True,
            "silent_loss_detected": False,
            "lost_relations": [],
            "issue_class": None,
            "diagnostics": [],
        }
    loss_reasons: list[str] = []
    if measured_through_hole is False:
        loss_reasons.append("THROUGH_HOLE_LOST: measured_through_hole=False")
    if (
        measured_hole_depth_m is not None
        and abs(float(measured_hole_depth_m) - float(plate_thickness_m)) > len_tol_m
    ):
        loss_reasons.append(
            f"HOLE_DEPTH_MISMATCH: measured={float(measured_hole_depth_m):.6g} m "
            f"vs plate_thickness={float(plate_thickness_m):.6g} m"
        )
    if measured_top_wall_m is not None and abs(float(measured_top_wall_m)) > len_tol_m:
        loss_reasons.append(
            f"NON_ZERO_TOP_WALL: measured_top_wall={float(measured_top_wall_m):.6g} m"
        )
    if abs(float(actual_volume_m3) - float(expected_volume_m3)) > vol_tol_m3:
        loss_reasons.append(
            f"THROUGH_HOLE_VOLUME_MISMATCH: actual={float(actual_volume_m3):.9e} m3 "
            f"vs expected={float(expected_volume_m3):.9e} m3"
        )
    if loss_reasons:
        return {
            "passed": False,
            "silent_loss_detected": True,
            "lost_relations": ["cut_hole:through_all_flattened_to_blind"],
            "issue_class": "B_adapter_codec",
            "diagnostics": loss_reasons,
        }
    return {
        "passed": True,
        "silent_loss_detected": False,
        "lost_relations": [],
        "issue_class": None,
        "diagnostics": [],
    }
