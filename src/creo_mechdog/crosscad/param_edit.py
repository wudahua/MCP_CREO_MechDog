"""Safe post-rebuild parameter binding, disambiguation, and round-trip verification (Stage 4B).

Maps RFC 6901 ``creo-analysis/1`` parameter bindings to a rebuilt Creo model's
native feature and dimension WITHOUT hardcoded ``d25`` symbols or first-value
matching. Strictly fail-closed: any missing, duplicate, derived, blocked,
ambiguous, semantically mismatched, or stale-revision target returns
``native_write_allowed=False`` (zero writes).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from creo_mechdog.crosscad.analysis_doc import (
    evaluate_local_checks,
    resolve_graph_parameter_pointer,
    validate_creo_analysis_doc,
)
from creo_mechdog.crosscad.units import is_finite_number, is_vec3

_DIM_TYPE_RADIUS = 3
_DIM_TYPE_DIAMETER = 4
_DIM_TYPE_LINEAR = 9
_DIM_TYPE_ANGLE = 21
_PRO_SRF_CYL = 36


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
            if semantic == "revolve_angle" and dkind not in ("angle", "unknown"):
                continue
            if semantic in (
                "extrude_depth",
                "chamfer_distance",
                "hole_depth",
                "shell_thickness",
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
    if not is_finite_number(new_param_value) or float(new_param_value) <= 0.0:
        raise ValueError(f"new_param_value must be positive finite, got {new_param_value!r}")
    scale = float(resolved_target.get("value_scale") or 1.0)
    new_native = float(new_param_value) * scale
    sel = dict(resolved_target["dimension_selector"])
    sel["value"] = new_native
    return {
        "model_id": resolved_target["model_id"],
        "expected_revision": resolved_target["revision"],
        "values": [sel],
        "verify_mode": "final_reload",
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
