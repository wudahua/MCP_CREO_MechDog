"""C4 Pure-Python Creo ir_source -> MechDog Exchange Profile normalizer (MIT).

Converts raw JSON returned by the read-only native op ``export_ir_source`` into:
  1. A strict ``MECHDOG_EXCHANGE_PROFILE.md`` Feature Graph IR (units="meters",
     angles in radians EXCEPT ``circular_pattern.angle_deg`` in degrees, required
     orthogonal ``sketch.frame``, backward-closed ``n1..nN`` node ids, no fake
     ``[0,0,0]`` anchors, explicit GAPs for unmapped features such as ``draft``
     and unsupported D12 pattern types).
  2. A companion cross-CAD baseline JSON accepted by both
     ``creo_mechdog.crosscad.baseline`` and SW M5 Mode B external baseline
     validation (``volume_m3``, ``surface_area_m2``, ``cg_m``, ``bbox``,
     unit-density ``inertia_com_kg_m2`` with ``inertia_product_sign="physics_iso"``,
     ``topology``, and ``source_sha256``).

Zero numpy dependency and zero imports from ``MCP_Solidworks_Mechdog``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import crosscad_ir

from creo_mechdog.crosscad.assembly_export import normalize_assembly_level
from creo_mechdog.crosscad.baseline import (
    GeometricBaseline,
    _extract_creo_inertia,
    symmetric_eigen_3x3,
)
from creo_mechdog.crosscad.profile import (
    ALLOWED_SCHEMA_VERSIONS,
    PROFILE_120_SCHEMA,
    PROFILE_150_SCHEMA,
    default_profile_version,
)
from creo_mechdog.crosscad.units import (
    is_finite_number,
    is_vec3,
    vec_cross,
    vec_dot,
    vec_norm,
)

DEFAULT_SCHEMA_VERSION = "crosscad-ir/1.0"
#: Creo private extension keys that affect geometric output and therefore require extensions_required.
_GEOMETRY_AFFECTING_CREO_EXT_KEYS = frozenset(
    {
        "conic_rho",
        "variable_radii",
        "surface_extend",
        "quilt_merge",
        "geometry_affecting",
    }
)


def _finalize_exported_extensions(graph: dict[str, Any]) -> None:
    """CR-04: declare ``extensions_used`` / ``extensions_required`` strictly when extensions exist."""
    used: list[str] = []
    required: list[str] = []

    def _inspect_ext(ext_obj: Any) -> None:
        if not isinstance(ext_obj, dict):
            return
        for ns, payload in ext_obj.items():
            if not isinstance(ns, str):
                continue
            if ns not in used:
                used.append(ns)
            if isinstance(payload, dict) and (
                payload.get("geometry_affecting") is True
                or any(k in _GEOMETRY_AFFECTING_CREO_EXT_KEYS for k in payload)
            ):
                if ns not in required:
                    required.append(ns)

    _inspect_ext(graph.get("extensions"))
    for node in graph.get("nodes") or ():
        if isinstance(node, dict):
            _inspect_ext(node.get("extensions"))

    if used:
        graph["extensions_used"] = sorted(used)
    if required:
        graph["extensions_required"] = sorted(required)


def _surface_feature(kind: str, data: dict[str, Any], source: str) -> dict[str, Any]:
    """Convert explicit Creo directions and total thickness from feature readback."""
    result = {"type": kind, "surface": source}
    if kind == "thicken":
        side = {"positive": "side1", "negative": "side2", "symmetric": "both"}.get(data.get("side"))
        total = data.get("thickness_mm")
        if (
            not side
            or not is_finite_number(total)
            or total <= 0
            or data.get("mode", "add") != "add"
        ):
            raise ValueError("Missing or unsupported thicken side, thickness or mode")
        result.update(side=side, thickness=_mm_to_m(total) / (2 if side == "both" else 1))
        if data.get("new_body") is True:
            result["merge_result"] = False
    elif kind == "surface_offset":
        distance = data.get("distance_mm")
        if (
            data.get("open_sheet") is not True
            or data.get("closed", False) is not False
            or "reverse" in data
            or not isinstance(data.get("reversed"), bool)
            or not is_finite_number(distance)
            or distance <= 0
        ):
            raise ValueError(
                "Expected an open sheet with explicit boolean reversed and positive distance"
            )
        result.update(distance=_mm_to_m(distance), reversed=data["reversed"], closed=False)
    else:
        if (
            data.get("side") not in ("positive", "negative")
            or "flip" in data
            or "flip_side" in data
        ):
            raise ValueError("Expected an explicit surface_cut side")
        result["side"] = data["side"]
    return result


def _self_check_exported_graph(
    graph: dict[str, Any],
    gaps: list[dict[str, Any]],
    *,
    source_summary: dict[str, Any],
) -> dict[str, Any] | None:
    """AG-01 Rule 3 / Phase 8: full-featured ``crosscad_ir.verify_export()`` gate before write.

    Always passes explicit ``profile`` (``"1.5"`` for ``crosscad-ir/1.5``, else ``"1.4"``),
    ``source_summary``, and ``strict_intent=True`` (bare ``verify_export(graph)`` is forbidden).
    """
    if gaps:
        return None
    target_profile = "1.5" if graph.get("schema_version") == PROFILE_150_SCHEMA else "1.4"
    verify_res = crosscad_ir.verify_export(
        graph,
        profile=target_profile,
        source_summary=source_summary,
        strict_intent=True,
        strict_fields=True,
    )
    validation = verify_res.get("validation") or {}
    raw_errors = validation.get("errors") or []
    for err in raw_errors:
        code = str(err.get("code") or "")
        path = str(err.get("path") or "$")
        msg = str(err.get("message") or "")
        gaps.append(
            {
                "feat_id": None,
                "node_id": err.get("node_id"),
                "code": "GAP_EXPORT_CONTRACT_INVALID",
                "reason_code": "GAP_EXPORT_CONTRACT_INVALID",
                "contract_error_code": code,
                "path": path,
                "message": f"Exported Layer 1 IR failed crosscad_ir.verify_export() [{code} at {path}]: {msg}",
                "hint": "Fix the exporter contract violation before writing Layer 1 IR to disk.",
            }
        )
    for gap_issue in validation.get("gaps") or []:
        code = str(gap_issue.get("code") or "")
        path = str(gap_issue.get("path") or "$")
        msg = str(gap_issue.get("message") or "")
        gaps.append(
            {
                "feat_id": None,
                "node_id": gap_issue.get("node_id"),
                "code": "GAP_EXPORT_CONTRACT_INVALID",
                "reason_code": "GAP_EXPORT_CONTRACT_INVALID",
                "contract_error_code": code,
                "path": path,
                "message": f"Exported Layer 1 IR failed crosscad_ir.verify_export() [{code} at {path}]: {msg}",
                "hint": "Fix the exporter contract violation before writing Layer 1 IR to disk.",
            }
        )
    intent_audit = verify_res.get("intent_audit") or {}
    silent_drops = intent_audit.get("silent_drop_sketch_ids") or []
    if silent_drops:
        gaps.append(
            {
                "feat_id": None,
                "node_id": silent_drops[0],
                "code": "GAP_EXPORT_SILENT_INTENT_LOSS",
                "reason_code": "EXPORT_SILENT_INTENT_LOSS",
                "contract_error_code": "SKETCH_INTENT_UNEXPORTED",
                "path": "$",
                "message": (
                    "Exported Layer 1 IR failed crosscad_ir.verify_export(strict_intent=True): "
                    f"silent unexported sketch intent on {silent_drops}."
                ),
                "hint": "Account for every dropped sketch constraint/dimension in intent_summary.",
            }
        )
    root_cov = verify_res.get("root_coverage") or {}
    if root_cov and not root_cov.get("ok", True):
        unaccounted = root_cov.get("unaccounted_roots") or []
        gaps.append(
            {
                "feat_id": None,
                "node_id": None,
                "code": "GAP_EXPORT_INCOMPLETE_ROOT_COVERAGE",
                "reason_code": "EXPORT_INCOMPLETE_ROOT_COVERAGE",
                "contract_error_code": "EXPORT_INCOMPLETE_ROOT_COVERAGE",
                "path": "$",
                "message": (
                    "Exported Layer 1 IR failed crosscad_ir.verify_export(source_summary=...): "
                    f"unaccounted source roots {unaccounted}."
                ),
                "hint": "Map every non-datum source feature or emit an explicit GAP.",
            }
        )
    if not verify_res.get("ok") and not gaps:
        gaps.append(
            {
                "feat_id": None,
                "node_id": None,
                "code": "GAP_EXPORT_CONTRACT_INVALID",
                "reason_code": str(verify_res.get("code") or "GAP_EXPORT_CONTRACT_INVALID"),
                "contract_error_code": str(verify_res.get("code") or "INVALID"),
                "path": "$",
                "message": (
                    f"Exported Layer 1 IR failed crosscad_ir.verify_export() "
                    f"[{verify_res.get('code')}]: {'; '.join(verify_res.get('errors') or [])}"
                ),
                "hint": "Inspect export_verification errors before writing Layer 1 IR to disk.",
            }
        )
    return verify_res


# Creo ProExtDepthToType / ProExtDepthFromType constants (verified vs Creo 10 ProExtrude.h)
_PRO_EXT_DEPTH_TO_BLIND = 1 << 18
_PRO_EXT_DEPTH_TO_NEXT = 1 << 19
_PRO_EXT_DEPTH_TO_ALL = 1 << 20
_PRO_EXT_DEPTH_TO_UNTIL = 1 << 21
_PRO_EXT_DEPTH_TO_REF = 1 << 22
_PRO_EXT_DEPTH_SYMMETRIC = 1 << 28

_PRO_EXT_DEPTH_FROM_BLIND = 1 << 7
_PRO_EXT_DEPTH_FROM_ALL = 1 << 9
_PRO_EXT_DEPTH_FROM_NONE = 1 << 12

# Creo ProChmSchema constants (verified vs Creo 10 ProChamfer.h)
_PRO_CHM_45_X_D = 601
_PRO_CHM_D_X_D = 602
_PRO_CHM_D1_X_D2 = 603
_PRO_CHM_ANG_X_D = 604

# Creo ProCrvcollinstrType constants (verified vs ProCrvcollection.h)
_PRO_CURVCOLL_ADD_ONE_INSTR = 101
_PRO_CURVCOLL_TAN_INSTR = 102
_PRO_CURVCOLL_ADD_TANGENT_INSTR = 114


def _infer_propagate_tangent(s_obj: dict[str, Any]) -> bool:
    """Infer round/chamfer tangent propagation from exported curve collection instructions."""
    instrs = s_obj.get("instr_types")
    if isinstance(instrs, list) and len(instrs) > 0:
        return any(
            isinstance(t, int) and t in (_PRO_CURVCOLL_TAN_INSTR, _PRO_CURVCOLL_ADD_TANGENT_INSTR)
            for t in instrs
        )
    # Legacy source snapshots without instr_types retain historical default True.
    return True


def _anchor_dedup_key(anchor: dict[str, Any]) -> tuple[Any, ...]:
    near = anchor.get("near")
    if isinstance(near, list) and len(near) == 3 and all(is_finite_number(c) for c in near):
        return (
            anchor.get("kind"),
            round(float(near[0]), 9),
            round(float(near[1]), 9),
            round(float(near[2]), 9),
        )
    return (anchor.get("kind"), repr(anchor))


# Canonical SW datum normal vectors and axes (right-handed: front=+Z, top=+Y, right=+X)
_DATUM_NORMALS: dict[str, list[float]] = {
    "front": [0.0, 0.0, 1.0],
    "top": [0.0, 1.0, 0.0],
    "right": [1.0, 0.0, 0.0],
}
_WORLD_AXIS_DATUMS: dict[str, list[str]] = {
    "x": ["front", "top"],
    "y": ["front", "right"],
    "z": ["top", "right"],
}
_WORLD_AXIS_VECS: dict[str, list[float]] = {
    "x": [1.0, 0.0, 0.0],
    "y": [0.0, 1.0, 0.0],
    "z": [0.0, 0.0, 1.0],
}


@dataclass(frozen=True)
class ExportedCrossCAD:
    """Normalized SW Feature Graph IR + companion baseline + explicit GAP diagnostics."""

    graph: dict[str, Any]
    baseline: dict[str, Any]
    gaps: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    omitted_features: list[dict[str, Any]] = field(default_factory=list)
    feat_id_to_node_ids: dict[int, list[str]] = field(default_factory=dict)
    approximated: bool = False
    source_sha256: str | None = None
    feature_map: list[dict[str, Any]] = field(default_factory=list)
    intent_accounting: list[dict[str, Any]] = field(default_factory=list)
    export_verification: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return not self.gaps


def _mm_to_m(val: float) -> float:
    return float(val) * 1e-3


def _pt_mm_to_m(pt: list[float]) -> list[float]:
    return [float(pt[0]) * 1e-3, float(pt[1]) * 1e-3, float(pt[2]) * 1e-3]


def _normalize_vec(v: list[float]) -> list[float] | None:
    n = vec_norm(v)
    if not math.isfinite(n) or n < 1e-12:
        return None
    return [float(v[0]) / n, float(v[1]) / n, float(v[2]) / n]


def _orthonormalize_frame(raw_frame: dict[str, Any]) -> dict[str, list[float]] | None:
    """Convert Creo mm frame into a right-handed orthonormal meter frame."""
    orig_mm = raw_frame.get("origin_mm")
    x_raw = raw_frame.get("xdir")
    y_raw = raw_frame.get("ydir")
    if not (is_vec3(orig_mm) and is_vec3(x_raw) and is_vec3(y_raw)):
        return None
    x = _normalize_vec([float(c) for c in x_raw])
    if x is None:
        return None
    y_in = [float(c) for c in y_raw]
    dot_xy = vec_dot(x, y_in)
    y_orth = [y_in[i] - dot_xy * x[i] for i in range(3)]
    y = _normalize_vec(y_orth)
    if y is None:
        return None
    return {
        "origin": _pt_mm_to_m([float(c) for c in orig_mm]),
        "xdir": x,
        "ydir": y,
    }


def _frame_normal(frame: dict[str, list[float]]) -> list[float]:
    n = vec_cross(frame["xdir"], frame["ydir"])
    return _normalize_vec(n) or [0.0, 0.0, 1.0]


def _match_canonical_datum(normal: list[float]) -> tuple[str | None, float]:
    """Return (datum_name, sign) if ``normal`` aligns with front/top/right."""
    un = _normalize_vec(normal)
    if un is None:
        return None, 1.0
    for name, ref in _DATUM_NORMALS.items():
        d = vec_dot(un, ref)
        if abs(d) >= 1.0 - 1e-6:
            return name, (1.0 if d >= 0.0 else -1.0)
    return None, 1.0


def _match_world_axis(origin_m: list[float], direction: list[float]) -> str | None:
    """Return 'x'|'y'|'z' if the 3D line passes through world origin along a cardinal axis."""
    u = _normalize_vec(direction)
    if u is None:
        return None
    for axis_name, axis_vec in _WORLD_AXIS_VECS.items():
        if abs(vec_dot(u, axis_vec)) >= 1.0 - 1e-6:
            # Check perpendicular distance from world origin [0,0,0] to line
            proj = vec_dot(origin_m, axis_vec)
            perp = [origin_m[i] - proj * axis_vec[i] for i in range(3)]
            if vec_norm(perp) <= 1e-5:
                return axis_name
    return None


def _sketch_ref_from_frame(frame: dict[str, list[float]]) -> dict[str, Any]:
    n = _frame_normal(frame)
    datum, sign = _match_canonical_datum(n)
    if datum is not None:
        offset = vec_dot(frame["origin"], _DATUM_NORMALS[datum])
        ref: dict[str, Any] = {"datum": datum, "offset": offset}
        if sign < 0.0:
            ref["normal_flipped_vs_datum"] = True
        return ref
    return {"frame": frame}


def _detect_system_axis_centerline_ids(entities: list[Any]) -> set[int]:
    """Identify Creo system coordinate-axis reference centerlines in a copied section.

    Includes explicit ``is_system_axis=True`` markers (future native flag) as well
    as the symmetric orthogonal ``(-L,0)->(+L,0)`` / ``(0,-L)->(0,+L)`` centerline
    pair that ``ProFeatureSectionCopy`` emits alongside ``coord_sys`` without
    ``is_projection=True``.
    """
    flagged: set[int] = set()
    has_coord_sys = False
    u_cands: list[tuple[int, float]] = []
    v_cands: list[tuple[int, float]] = []
    for ent in entities:
        if not isinstance(ent, dict):
            continue
        raw_id = ent.get("id")
        if ent.get("is_system_axis") is True and isinstance(raw_id, int):
            flagged.add(raw_id)
            continue
        if ent.get("kind") == "coord_sys":
            has_coord_sys = True
            continue
        if ent.get("kind") != "centerline" or ent.get("is_projection") is True:
            continue
        if not isinstance(raw_id, int):
            continue
        e1 = ent.get("end1_2d_mm")
        e2 = ent.get("end2_2d_mm")
        if not (
            isinstance(e1, list)
            and len(e1) == 2
            and isinstance(e2, list)
            and len(e2) == 2
            and is_finite_number(e1[0])
            and is_finite_number(e1[1])
            and is_finite_number(e2[0])
            and is_finite_number(e2[1])
        ):
            continue
        x1, y1 = float(e1[0]), float(e1[1])
        x2, y2 = float(e2[0]), float(e2[1])
        mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        if abs(mx) > 1e-5 or abs(my) > 1e-5:
            continue
        half_len = 0.5 * math.hypot(x2 - x1, y2 - y1)
        if half_len <= 1e-3:
            continue
        if abs(y1) <= 1e-5 and abs(y2) <= 1e-5:
            u_cands.append((raw_id, half_len))
        elif abs(x1) <= 1e-5 and abs(x2) <= 1e-5:
            v_cands.append((raw_id, half_len))

    if has_coord_sys and u_cands and v_cands:
        for uid, lu in u_cands:
            for vid, lv in v_cands:
                if abs(lu - lv) <= 1e-4 * max(lu, lv):
                    flagged.add(uid)
                    flagged.add(vid)
                    return flagged
    return flagged


def _match_collinear_centerline(
    clines: list[dict[str, float]],
    u1: list[float],
    u2: list[float],
    *,
    tol_m: float = 1e-5,
) -> dict[str, float] | None:
    """Return an existing user centerline collinear with 2D line ``u1 -> u2``."""
    dx = float(u2[0]) - float(u1[0])
    dy = float(u2[1]) - float(u1[1])
    dn = math.hypot(dx, dy)
    if dn <= 1e-9:
        return None
    ux, uy = dx / dn, dy / dn
    for c in clines:
        cx1, cy1 = float(c["x1"]), float(c["y1"])
        cx2, cy2 = float(c["x2"]), float(c["y2"])
        vx, vy = cx2 - cx1, cy2 - cy1
        if math.hypot(vx, vy) <= tol_m:
            continue
        # Signed perpendicular distance from both endpoints to line (u1, u)
        d1 = abs((cx1 - float(u1[0])) * uy - (cy1 - float(u1[1])) * ux)
        d2 = abs((cx2 - float(u1[0])) * uy - (cy2 - float(u1[1])) * ux)
        if d1 <= tol_m and d2 <= tol_m:
            if vx * ux + vy * uy < 0.0:
                return {"x1": cx2, "y1": cy2, "x2": cx1, "y2": cy1}
            return {"x1": cx1, "y1": cy1, "x2": cx2, "y2": cy2}
    return None


def _project_3d_to_2d(pt_m: list[float], frame: dict[str, list[float]]) -> list[float]:
    d = [pt_m[i] - frame["origin"][i] for i in range(3)]
    return [vec_dot(d, frame["xdir"]), vec_dot(d, frame["ydir"])]


def _add_gap(
    gaps: list[dict[str, Any]],
    *,
    feat_id: int | None,
    node_id: str | None,
    code: str,
    message: str,
    hint: str,
) -> None:
    gaps.append(
        {
            "feat_id": feat_id,
            "node_id": node_id,
            "code": code,
            "reason_code": code,
            "message": message,
            "hint": hint,
        }
    )


def _safe_edge_anchor(
    edge: dict[str, Any], *, is_full_circle: bool = False
) -> dict[str, Any] | None:
    """Build a profile-safe edge anchor dict (never emits unverified [0,0,0])."""
    if edge.get("anchor_unresolved") is True or edge.get("anchor_degraded") is True:
        return {"anchor_unresolved": True}
    near_mm = edge.get("near_mm")
    if not is_vec3(near_mm):
        return None
    near_m = _pt_mm_to_m([float(c) for c in near_mm])
    if vec_norm(near_m) <= 1e-12:
        # Shift off origin along the edge if endpoints are known
        e1 = edge.get("end1_mm")
        e2 = edge.get("end2_mm")
        if is_vec3(e1) and is_vec3(e2):
            p1 = _pt_mm_to_m([float(c) for c in e1])
            p2 = _pt_mm_to_m([float(c) for c in e2])
            cand = [p1[i] + 0.37 * (p2[i] - p1[i]) for i in range(3)]
            if vec_norm(cand) > 1e-9:
                near_m = cand
    anchor: dict[str, Any] = {"near": near_m}
    if vec_norm(near_m) <= 1e-12:
        anchor["origin_anchor_verified"] = True
    geom = str(edge.get("geometry") or "")
    len_mm = float(edge["length_mm"]) if is_finite_number(edge.get("length_mm")) else None
    rad_mm = float(edge["radius_mm"]) if is_finite_number(edge.get("radius_mm")) else None
    if is_full_circle or geom == "circle":
        anchor["kind"] = "circle"
    elif geom == "line":
        anchor["kind"] = "line"
    elif geom == "arc":
        if (
            len_mm is not None
            and rad_mm is not None
            and len_mm > 0.0
            and rad_mm > 0.0
            and abs(len_mm - 2.0 * math.pi * rad_mm) <= 1e-2 * 2.0 * math.pi * rad_mm
        ):
            anchor["kind"] = "circle"
        else:
            anchor["kind"] = "arc"
    if is_finite_number(edge.get("length_mm")) and float(edge["length_mm"]) > 0.0:
        anchor["length"] = _mm_to_m(float(edge["length_mm"]))
    if is_finite_number(edge.get("radius_mm")) and float(edge["radius_mm"]) > 0.0:
        anchor["radius"] = _mm_to_m(float(edge["radius_mm"]))
    if is_vec3(edge.get("dir")):
        dn = _normalize_vec([float(c) for c in edge["dir"]])
        if dn is not None:
            anchor["dir"] = dn
    adj = edge.get("adjacent_normals")
    if isinstance(adj, list) and adj:
        valid_adj = [_normalize_vec([float(c) for c in n]) for n in adj if is_vec3(n)]
        valid_adj = [n for n in valid_adj if n is not None]
        if valid_adj:
            anchor["adjacent_normals"] = valid_adj
    src = edge.get("anchor_source")
    if src in ("final", "virtual_sharp", "history_sample"):
        anchor["anchor_source"] = src
    return anchor


def _dedup_half_arcs(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse Creo split 180-deg half-arcs sharing center & radius into one circle anchor."""
    arcs: list[tuple[int, dict[str, Any]]] = []
    out: list[dict[str, Any]] = []
    consumed: set[int] = set()
    for idx, edge in enumerate(edges):
        if (
            edge.get("geometry") == "arc"
            and is_vec3(edge.get("center_mm"))
            and is_finite_number(edge.get("radius_mm"))
        ):
            arcs.append((idx, edge))
    for i in range(len(arcs)):
        idx_a, ea = arcs[i]
        if idx_a in consumed:
            continue
        ca = ea["center_mm"]
        ra = float(ea["radius_mm"])
        for j in range(i + 1, len(arcs)):
            idx_b, eb = arcs[j]
            if idx_b in consumed:
                continue
            cb = eb["center_mm"]
            rb = float(eb["radius_mm"])
            dist_c = math.sqrt(sum((float(ca[k]) - float(cb[k])) ** 2 for k in range(3)))
            if dist_c <= 1e-4 and abs(ra - rb) <= 1e-4:
                la = float(ea.get("length_mm") or 0.0)
                lb = float(eb.get("length_mm") or 0.0)
                expected_circ = 2.0 * math.pi * ra
                merged = dict(ea)
                merged["geometry"] = "circle"
                if la > 0.0 and lb > 0.0 and abs((la + lb) - expected_circ) <= 1e-2 * expected_circ:
                    merged["length_mm"] = la + lb
                # Ensure non-origin near point if possible
                if is_vec3(ea.get("near_mm")) and vec_norm(ea["near_mm"]) <= 1e-9:
                    if is_vec3(eb.get("near_mm")) and vec_norm(eb["near_mm"]) > 1e-9:
                        merged["near_mm"] = eb["near_mm"]
                out.append(merged)
                consumed.add(idx_a)
                consumed.add(idx_b)
                break
    for idx, edge in enumerate(edges):
        if idx not in consumed:
            out.append(edge)
    return out


def _safe_face_anchor(face: dict[str, Any]) -> dict[str, Any] | None:
    if face.get("anchor_unresolved") is True or face.get("anchor_degraded") is True:
        return {"anchor_unresolved": True}
    near_mm = face.get("near_mm") or face.get("origin_mm")
    if not is_vec3(near_mm):
        return None
    near_m = _pt_mm_to_m([float(c) for c in near_mm])
    anchor: dict[str, Any] = {"near": near_m}
    if vec_norm(near_m) <= 1e-12:
        # Offset slightly along tangent if planar to stay off fake zero
        u = face.get("u_axis")
        if is_vec3(u):
            anchor["near"] = [float(u[i]) * 1e-3 for i in range(3)]
        else:
            anchor["origin_anchor_verified"] = True
    stype = str(face.get("surface_type") or "").upper()
    kind_map = {
        "PLANE": "plane",
        "CYLINDER": "cylinder",
        "CONE": "cone",
    }
    if stype in kind_map:
        anchor["kind"] = kind_map[stype]
    if is_vec3(face.get("normal")):
        nn = _normalize_vec([float(c) for c in face["normal"]])
        if nn is not None:
            anchor["dir"] = nn
    src = face.get("anchor_source")
    if src in ("final", "virtual_sharp", "history_sample"):
        anchor["anchor_source"] = src
    return anchor


_CREO_CONSTRAINT_MAP: dict[str, str] = {
    "HORIZONTAL_ENT": "horizontal",
    "VERTICAL_ENT": "vertical",
    "SAME_POINT": "coincident",
    "SAME_COORD": "coincident",
    "SAME_Y_COORD": "horizontal",
    "SAME_X_COORD": "vertical",
    "TANGENT_ENTS": "tangent",
    "ORTHOG_ENTS": "perpendicular",
    "PARALLEL_ENTS": "parallel",
    "EQUAL_SEGMENTS": "equal_length",
    "EQUAL_RADII": "equal_radius",
    "EQUAL": "equal",
    "CONCENTRIC": "concentric",
    "COLLINEAR_LINES": "collinear",
    "MIDDLE_POINT": "midpoint",
    "MIDPOINT": "midpoint",
    "PNT_ON_ENT": "point_on",
    "SYMMETRY": "symmetric",
    "SYMMETRIC": "symmetric",
    "FIX": "fix",
    "FIXED": "fix",
}

_CREO_SECDIM_MAP: dict[str, str] = {
    "DIM_LINE": "length",
    "DIM_RAD": "radius",
    "DIM_DIA": "diameter",
    "DIM_PNT_PNT": "distance",
    "DIM_PNT_PNT_HORIZ": "horizontal_distance",
    "DIM_PNT_PNT_VERT": "vertical_distance",
    "DIM_LINE_LINE": "line_distance",
    "DIM_LINE_POINT": "line_distance",
    "DIM_LINES_ANGLE": "angle",
    "DIM_ARC_ANGLE": "angle",
}

# Creo ProSectionPointType enum (verified vs ProSecdimType.h):
# 1=PRO_ENT_WHOLE, 2=PRO_ENT_START, 3=PRO_ENT_END, 4=PRO_ENT_CENTER,
# 5..8=left/right/top/bottom tangent, plus explicit string point roles.
_CREO_POINT_TYPE_MAP: dict[int, str] = {
    0: "whole",
    1: "whole",
    2: "start",
    3: "end",
    4: "center",
    5: "left_tangent",
    6: "right_tangent",
    7: "top_tangent",
    8: "bottom_tangent",
}
_VALID_POINT_ROLES = frozenset(
    {
        "whole",
        "start",
        "end",
        "center",
        "mid",
        "left_tangent",
        "right_tangent",
        "top_tangent",
        "bottom_tangent",
    }
)

_VALID_SKETCH_MODES = frozenset({"geometry_first", "design_intent", "hybrid", "profile_only"})
# Frozen Phase 8 governance drift tolerances (do not relax without RFC).
_INTENT_GEOM_TOL_M = 1e-5
_INTENT_ANGLE_TOL_RAD = 1e-4


def _prim_line_geom_m(
    prim: dict[str, Any] | None,
) -> tuple[float, float, float, float, float, float, float] | None:
    if not isinstance(prim, dict) or prim.get("kind") != "line":
        return None
    x1, y1 = float(prim["x1"]), float(prim["y1"])
    x2, y2 = float(prim["x2"]), float(prim["y2"])
    length = math.hypot(x2 - x1, y2 - y1)
    if length <= 1e-12:
        return None
    return x1, y1, x2, y2, (x2 - x1) / length, (y2 - y1) / length, length


def _prim_length_m(prim: dict[str, Any]) -> float | None:
    lg = _prim_line_geom_m(prim)
    return lg[6] if lg is not None else None


def _prim_circle_geom_m(
    prim: dict[str, Any] | None,
) -> tuple[float, float, float, float | None] | None:
    if not isinstance(prim, dict):
        return None
    kind = prim.get("kind")
    if kind == "circle":
        cx = float(prim.get("cx", 0.0))
        cy = float(prim.get("cy", 0.0))
        if is_finite_number(prim.get("diameter")) and float(prim["diameter"]) > 0.0:
            return cx, cy, 0.5 * float(prim["diameter"]), 2.0 * math.pi
        if is_finite_number(prim.get("radius")) and float(prim["radius"]) > 0.0:
            return cx, cy, float(prim["radius"]), 2.0 * math.pi
        return None
    if kind == "arc":
        cx, cy = float(prim["cx"]), float(prim["cy"])
        x1, y1 = float(prim["x1"]), float(prim["y1"])
        x2, y2 = float(prim["x2"]), float(prim["y2"])
        r1 = math.hypot(x1 - cx, y1 - cy)
        r2 = math.hypot(x2 - cx, y2 - cy)
        if r1 <= 1e-12:
            return None
        rad = 0.5 * (r1 + r2)
        th1 = math.atan2(y1 - cy, x1 - cx)
        th2 = math.atan2(y2 - cy, x2 - cx)
        tau = 2.0 * math.pi
        dth = ((th2 - th1) % tau) if prim.get("dir") == 1 else ((th1 - th2) % tau)
        return cx, cy, rad, dth
    if kind == "arc_3point":
        ax, ay = float(prim["x1"]), float(prim["y1"])
        bx, by = float(prim["xm"]), float(prim["ym"])
        cx, cy = float(prim["x2"]), float(prim["y2"])
        d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        if abs(d) <= 1e-18:
            return None
        a2 = ax * ax + ay * ay
        b2 = bx * bx + by * by
        c2 = cx * cx + cy * cy
        ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
        uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
        rad = math.hypot(ax - ux, ay - uy)
        if rad <= 1e-12:
            return None
        th1 = math.atan2(ay - uy, ax - ux)
        thm = math.atan2(by - uy, bx - ux)
        th2 = math.atan2(cy - uy, cx - ux)
        tau = 2.0 * math.pi
        ccw_m = (thm - th1) % tau
        ccw_2 = (th2 - th1) % tau
        dth = ccw_2 if (0.0 < ccw_m < ccw_2) else (tau - ccw_2)
        return ux, uy, rad, abs(dth)
    return None


def _prim_radius_m(prim: dict[str, Any]) -> float | None:
    cg = _prim_circle_geom_m(prim)
    return cg[2] if cg is not None else None


def _prim_point_2d(
    prim: dict[str, Any] | None,
    pt_role: str,
    *,
    is_origin: bool = False,
) -> tuple[float, float] | None:
    if is_origin:
        return (0.0, 0.0)
    if not isinstance(prim, dict):
        return None
    kind = prim.get("kind")
    if kind == "line":
        if pt_role == "start":
            return float(prim["x1"]), float(prim["y1"])
        if pt_role == "end":
            return float(prim["x2"]), float(prim["y2"])
        if pt_role in ("mid", "center", "whole"):
            return 0.5 * (float(prim["x1"]) + float(prim["x2"])), 0.5 * (
                float(prim["y1"]) + float(prim["y2"])
            )
        return None
    if kind == "point":
        return float(prim["x"]), float(prim["y"])
    cg = _prim_circle_geom_m(prim)
    if cg is not None:
        cx, cy, rad, _sw = cg
        if pt_role in ("center", "whole"):
            return cx, cy
        if pt_role == "left_tangent":
            return cx - rad, cy
        if pt_role == "right_tangent":
            return cx + rad, cy
        if pt_role == "top_tangent":
            return cx, cy + rad
        if pt_role == "bottom_tangent":
            return cx, cy - rad
        if kind == "arc_3point":
            if pt_role == "start":
                return float(prim["x1"]), float(prim["y1"])
            if pt_role == "end":
                return float(prim["x2"]), float(prim["y2"])
            if pt_role == "mid":
                return float(prim["xm"]), float(prim["ym"])
        elif kind == "arc":
            if pt_role == "start":
                return float(prim["x1"]), float(prim["y1"])
            if pt_role == "end":
                return float(prim["x2"]), float(prim["y2"])
            if pt_role == "mid":
                th1 = math.atan2(float(prim["y1"]) - cy, float(prim["x1"]) - cx)
                th2 = math.atan2(float(prim["y2"]) - cy, float(prim["x2"]) - cx)
                tau = 2.0 * math.pi
                dth = ((th2 - th1) % tau) if prim.get("dir") == 1 else -((th1 - th2) % tau)
                amid = th1 + 0.5 * dth
                return cx + rad * math.cos(amid), cy + rad * math.sin(amid)
    return None


def _pt_to_inf_line_dist_m(
    pt: tuple[float, float],
    lg: tuple[float, float, float, float, float, float, float],
) -> float:
    x1, y1, _x2, _y2, ux, uy, _l = lg
    return abs((pt[0] - x1) * uy - (pt[1] - y1) * ux)


def _resolve_raw_point_role(raw_pt: Any) -> str | None:
    """Resolve raw Creo point type to one of the 9 canonical roles, or None if unsupported.

    Enforces Phase 8 hard redline #1 (never approximate unsupported anchors/Virtual Sharp).
    """
    if raw_pt is None:
        return "whole"
    if isinstance(raw_pt, bool):
        return None
    if isinstance(raw_pt, int):
        return _CREO_POINT_TYPE_MAP.get(raw_pt)
    if isinstance(raw_pt, str):
        role = raw_pt.strip().lower()
        return role if role in _VALID_POINT_ROLES else None
    return None


def _extract_sketch_design_intent(
    section: dict[str, Any],
    *,
    creo_id_to_eid: dict[int, str],
    profile_by_eid: dict[str, dict[str, Any]],
    eid_to_profile_index: dict[str, int] | None = None,
    coord_sys_ids: set[int] | None = None,
    node_id: str,
    warnings: list[dict[str, Any]],
    stats_out: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """FEAT-235 / Phase 8: Extract SI sketch constraints, dimensions, and intent_summary."""
    constraints_out: list[dict[str, Any]] = []
    dimensions_out: list[dict[str, Any]] = []
    raw_constrs = [c for c in (section.get("constraints") or []) if isinstance(c, dict)]
    raw_dims = [d for d in (section.get("secdims") or []) if isinstance(d, dict)]
    enabled_constrs = [c for c in raw_constrs if c.get("status_enabled") is not False]
    dropped_drift_c = 0
    dropped_drift_d = 0
    dropped_external = 0
    dropped_unsupported_anchors = 0
    csys_set = coord_sys_ids or set()
    idx_map = (
        eid_to_profile_index
        if eid_to_profile_index is not None
        else {eid: idx for idx, eid in enumerate(profile_by_eid)}
    )

    def _resolve_refs(
        raw_eids: Any, raw_ptypes: Any
    ) -> tuple[list[dict[str, str]] | None, bool, bool]:
        """Return (refs_or_None, is_external, is_unsupported_anchor)."""
        if not isinstance(raw_eids, list) or not raw_eids:
            return None, True, False
        refs: list[dict[str, str]] = []
        for idx, cid in enumerate(raw_eids):
            raw_pt = (
                raw_ptypes[idx] if isinstance(raw_ptypes, list) and idx < len(raw_ptypes) else 0
            )
            if isinstance(cid, str) and cid == "@origin":
                role = _resolve_raw_point_role(raw_pt)
                if role not in ("whole", "center"):
                    return None, True, True
                refs.append({"eid": "@origin", "point": "center"})
                continue
            if isinstance(cid, int) and cid in csys_set:
                role = _resolve_raw_point_role(raw_pt)
                if role not in ("whole", "center"):
                    return None, True, True
                refs.append({"eid": "@origin", "point": "center"})
                continue
            if not isinstance(cid, int) or cid not in creo_id_to_eid:
                return None, True, False
            role = _resolve_raw_point_role(raw_pt)
            if role is None:
                return None, True, True
            refs.append({"eid": creo_id_to_eid[cid], "point": role})
        return refs, False, False

    def _ref_prim(ref: dict[str, str]) -> tuple[bool, dict[str, Any] | None, str]:
        is_orig = ref["eid"] == "@origin"
        return is_orig, (None if is_orig else profile_by_eid.get(ref["eid"])), ref["point"]

    for c in enabled_constrs:
        ctype = _CREO_CONSTRAINT_MAP.get(str(c.get("type_name") or ""))
        if ctype is None:
            dropped_external += 1
            continue
        refs, is_ext, is_unsup = _resolve_refs(c.get("entity_ids"), c.get("point_types"))
        if refs is None:
            if is_ext:
                dropped_external += 1
            if is_unsup:
                dropped_unsupported_anchors += 1
            continue
        n_refs = len(refs)
        arity_ok = (
            (ctype == "fix" and n_refs == 1)
            or (ctype in ("horizontal", "vertical") and n_refs in (1, 2))
            or (ctype == "symmetric" and n_refs == 3)
            or (ctype not in ("fix", "horizontal", "vertical", "symmetric") and n_refs == 2)
        )
        if not arity_ok:
            dropped_external += 1
            continue

        # Geometry-consistency guardrail (frozen thresholds: 1e-5 m / 1e-4 rad)
        drifted = False
        r0_o, r0_p, r0_pt = _ref_prim(refs[0])
        if ctype == "horizontal":
            if n_refs == 1:
                lg = _prim_line_geom_m(r0_p)
                if lg is not None and abs(lg[3] - lg[1]) > _INTENT_GEOM_TOL_M:
                    drifted = True
            else:
                r1_o, r1_p, r1_pt = _ref_prim(refs[1])
                p1 = _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
                p2 = _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
                if p1 is not None and p2 is not None and abs(p1[1] - p2[1]) > _INTENT_GEOM_TOL_M:
                    drifted = True
        elif ctype == "vertical":
            if n_refs == 1:
                lg = _prim_line_geom_m(r0_p)
                if lg is not None and abs(lg[2] - lg[0]) > _INTENT_GEOM_TOL_M:
                    drifted = True
            else:
                r1_o, r1_p, r1_pt = _ref_prim(refs[1])
                p1 = _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
                p2 = _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
                if p1 is not None and p2 is not None and abs(p1[0] - p2[0]) > _INTENT_GEOM_TOL_M:
                    drifted = True
        elif ctype == "coincident" and n_refs == 2:
            r1_o, r1_p, r1_pt = _ref_prim(refs[1])
            r0_is_pt = (
                r0_o or (isinstance(r0_p, dict) and r0_p.get("kind") == "point") or r0_pt != "whole"
            )
            r1_is_pt = (
                r1_o or (isinstance(r1_p, dict) and r1_p.get("kind") == "point") or r1_pt != "whole"
            )
            if r0_is_pt and r1_is_pt:
                pt1 = _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
                pt2 = _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
                if pt1 is not None and pt2 is not None and math.dist(pt1, pt2) > _INTENT_GEOM_TOL_M:
                    drifted = True
            elif r0_is_pt != r1_is_pt:
                pt = (
                    _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
                    if r0_is_pt
                    else _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
                )
                cv = r1_p if r0_is_pt else r0_p
                lg = _prim_line_geom_m(cv)
                cg = _prim_circle_geom_m(cv)
                if (
                    pt is not None
                    and lg is not None
                    and _pt_to_inf_line_dist_m(pt, lg) > _INTENT_GEOM_TOL_M
                ):
                    drifted = True
                elif (
                    pt is not None
                    and cg is not None
                    and abs(math.hypot(pt[0] - cg[0], pt[1] - cg[1]) - cg[2]) > _INTENT_GEOM_TOL_M
                ):
                    drifted = True
        elif ctype == "point_on" and n_refs == 2:
            r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
            pt = _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
            lg = _prim_line_geom_m(r1_p)
            cg = _prim_circle_geom_m(r1_p)
            if (
                pt is not None
                and lg is not None
                and _pt_to_inf_line_dist_m(pt, lg) > _INTENT_GEOM_TOL_M
            ):
                drifted = True
            elif (
                pt is not None
                and cg is not None
                and abs(math.hypot(pt[0] - cg[0], pt[1] - cg[1]) - cg[2]) > _INTENT_GEOM_TOL_M
            ):
                drifted = True
        elif ctype == "midpoint" and n_refs == 2:
            r1_o, r1_p, r1_pt = _ref_prim(refs[1])
            pt = _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
            lg = _prim_line_geom_m(r1_p)
            if pt is None or lg is None:
                pt = _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
                lg = _prim_line_geom_m(r0_p)
            if pt is not None and lg is not None:
                mid = (0.5 * (lg[0] + lg[2]), 0.5 * (lg[1] + lg[3]))
                if math.dist(pt, mid) > _INTENT_GEOM_TOL_M:
                    drifted = True
        elif ctype == "concentric" and n_refs == 2:
            _r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
            c1 = _prim_circle_geom_m(r0_p)
            c2 = _prim_circle_geom_m(r1_p)
            if (
                c1 is not None
                and c2 is not None
                and math.hypot(c1[0] - c2[0], c1[1] - c2[1]) > _INTENT_GEOM_TOL_M
            ):
                drifted = True
        elif ctype == "equal_length" and n_refs == 2:
            _r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
            l1 = _prim_length_m(r0_p or {})
            l2 = _prim_length_m(r1_p or {})
            if l1 is not None and l2 is not None and abs(l1 - l2) > _INTENT_GEOM_TOL_M:
                drifted = True
        elif ctype == "equal_radius" and n_refs == 2:
            _r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
            r1 = _prim_radius_m(r0_p or {})
            r2 = _prim_radius_m(r1_p or {})
            if r1 is not None and r2 is not None and abs(r1 - r2) > _INTENT_GEOM_TOL_M:
                drifted = True
        elif ctype == "equal" and n_refs == 2:
            _r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
            l1, l2 = _prim_length_m(r0_p or {}), _prim_length_m(r1_p or {})
            r1, r2 = _prim_radius_m(r0_p or {}), _prim_radius_m(r1_p or {})
            if l1 is not None and l2 is not None and abs(l1 - l2) > _INTENT_GEOM_TOL_M:
                drifted = True
            elif r1 is not None and r2 is not None and abs(r1 - r2) > _INTENT_GEOM_TOL_M:
                drifted = True
        elif ctype in ("parallel", "perpendicular", "collinear") and n_refs == 2:
            _r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
            l1, l2 = _prim_line_geom_m(r0_p), _prim_line_geom_m(r1_p)
            if l1 is not None and l2 is not None:
                if (
                    ctype == "parallel"
                    and abs(l1[4] * l2[5] - l1[5] * l2[4]) > _INTENT_ANGLE_TOL_RAD
                ):
                    drifted = True
                elif (
                    ctype == "perpendicular"
                    and abs(l1[4] * l2[4] + l1[5] * l2[5]) > _INTENT_ANGLE_TOL_RAD
                ):
                    drifted = True
                elif ctype == "collinear":
                    cross = abs(l1[4] * l2[5] - l1[5] * l2[4])
                    off = _pt_to_inf_line_dist_m((l2[0], l2[1]), l1)
                    if cross > _INTENT_ANGLE_TOL_RAD or off > _INTENT_GEOM_TOL_M:
                        drifted = True
        elif ctype == "tangent" and n_refs == 2:
            _r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
            l1, l2 = _prim_line_geom_m(r0_p), _prim_line_geom_m(r1_p)
            c1, c2 = _prim_circle_geom_m(r0_p), _prim_circle_geom_m(r1_p)
            if l1 is not None and c2 is not None:
                if abs(_pt_to_inf_line_dist_m((c2[0], c2[1]), l1) - c2[2]) > _INTENT_GEOM_TOL_M:
                    drifted = True
            elif c1 is not None and l2 is not None:
                if abs(_pt_to_inf_line_dist_m((c1[0], c1[1]), l2) - c1[2]) > _INTENT_GEOM_TOL_M:
                    drifted = True
            elif c1 is not None and c2 is not None:
                cd = math.hypot(c1[0] - c2[0], c1[1] - c2[1])
                if (
                    min(abs(cd - (c1[2] + c2[2])), abs(cd - abs(c1[2] - c2[2])))
                    > _INTENT_GEOM_TOL_M
                ):
                    drifted = True
        elif ctype == "symmetric" and n_refs == 3:
            r1_o, r1_p, r1_pt = _ref_prim(refs[1])
            _r2_o, r2_p, _r2_pt = _ref_prim(refs[2])
            ax = _prim_line_geom_m(r2_p)
            p1 = _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
            p2 = _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
            if ax is not None and p1 is not None and p2 is not None:
                vx, vy = p1[0] - ax[0], p1[1] - ax[1]
                proj = vx * ax[4] + vy * ax[5]
                fx, fy = ax[0] + proj * ax[4], ax[1] + proj * ax[5]
                reflected = (2.0 * fx - p1[0], 2.0 * fy - p1[1])
                if math.dist(reflected, p2) > _INTENT_GEOM_TOL_M:
                    drifted = True

        if drifted:
            dropped_drift_c += 1
            warnings.append(
                {
                    "node_id": node_id,
                    "code": "SKETCH_CONSTRAINT_DRIFT_DROPPED",
                    "message": f"Dropped constraint '{ctype}' on {refs} because exported geometry drifted beyond {_INTENT_GEOM_TOL_M:g} m.",
                }
            )
            continue

        c_obj: dict[str, Any] = {"type": ctype, "refs": refs}
        idx0 = idx_map.get(refs[0]["eid"]) if refs[0]["eid"] != "@origin" else None
        if idx0 is not None:
            c_obj["entity_index1"] = idx0
        if len(refs) >= 2 and refs[1]["eid"] != "@origin":
            idx1 = idx_map.get(refs[1]["eid"])
            if idx1 is not None:
                c_obj["entity_index2"] = idx1
        constraints_out.append(c_obj)

    for d_idx, d in enumerate(raw_dims):
        dtype = _CREO_SECDIM_MAP.get(str(d.get("type_name") or ""))
        raw_val = d.get("value")
        if dtype is None or not is_finite_number(raw_val) or float(raw_val) <= 0.0:
            dropped_external += 1
            continue
        refs, is_ext, is_unsup = _resolve_refs(d.get("entity_ids"), d.get("point_types"))
        if refs is None:
            if is_ext:
                dropped_external += 1
            if is_unsup:
                dropped_unsupported_anchors += 1
            continue

        is_ang = bool(d.get("is_angle")) or dtype == "angle"
        val_si = math.radians(float(raw_val)) if is_ang else _mm_to_m(float(raw_val))
        if not math.isfinite(val_si) or val_si <= 0.0:
            dropped_external += 1
            continue

        # Sampling guardrail for driving dimensions (frozen 1e-5 m / 1e-4 rad)
        drifted = False
        r0_o, r0_p, r0_pt = _ref_prim(refs[0])
        if dtype == "length" and len(refs) == 1:
            measured = _prim_length_m(r0_p or {})
            if measured is not None and abs(measured - val_si) > _INTENT_GEOM_TOL_M:
                drifted = True
        elif dtype == "radius" and len(refs) == 1:
            measured = _prim_radius_m(r0_p or {})
            if measured is not None and abs(measured - val_si) > _INTENT_GEOM_TOL_M:
                drifted = True
        elif dtype == "diameter" and len(refs) == 1:
            measured = _prim_radius_m(r0_p or {})
            if measured is not None and abs(2.0 * measured - val_si) > _INTENT_GEOM_TOL_M:
                drifted = True
        elif dtype in ("distance", "horizontal_distance", "vertical_distance") and len(refs) == 2:
            r1_o, r1_p, r1_pt = _ref_prim(refs[1])
            r0_whole_line = (
                (not r0_o)
                and isinstance(r0_p, dict)
                and r0_p.get("kind") == "line"
                and r0_pt == "whole"
            )
            r1_whole_line = (
                (not r1_o)
                and isinstance(r1_p, dict)
                and r1_p.get("kind") == "line"
                and r1_pt == "whole"
            )
            if not (r0_whole_line or r1_whole_line):
                p1 = _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
                p2 = _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
                if p1 is not None and p2 is not None:
                    if dtype == "distance":
                        measured = math.hypot(p1[0] - p2[0], p1[1] - p2[1])
                    elif dtype == "horizontal_distance":
                        measured = abs(p1[0] - p2[0])
                    else:
                        measured = abs(p1[1] - p2[1])
                    if abs(measured - val_si) > _INTENT_GEOM_TOL_M:
                        drifted = True
        elif dtype == "line_distance" and len(refs) == 2:
            r1_o, r1_p, r1_pt = _ref_prim(refs[1])
            l1, l2 = _prim_line_geom_m(r0_p), _prim_line_geom_m(r1_p)
            if l1 is not None and l2 is not None:
                if abs(l1[4] * l2[5] - l1[5] * l2[4]) <= _INTENT_ANGLE_TOL_RAD:
                    measured = _pt_to_inf_line_dist_m((l2[0], l2[1]), l1)
                    if abs(measured - val_si) > _INTENT_GEOM_TOL_M:
                        drifted = True
            else:
                lg = l1 if l1 is not None else l2
                pt = (
                    _prim_point_2d(r1_p, r1_pt, is_origin=r1_o)
                    if l1 is not None
                    else _prim_point_2d(r0_p, r0_pt, is_origin=r0_o)
                )
                if lg is not None and pt is not None:
                    if abs(_pt_to_inf_line_dist_m(pt, lg) - val_si) > _INTENT_GEOM_TOL_M:
                        drifted = True
        elif dtype == "angle":
            if len(refs) == 2:
                _r1_o, r1_p, _r1_pt = _ref_prim(refs[1])
                l1, l2 = _prim_line_geom_m(r0_p), _prim_line_geom_m(r1_p)
                if l1 is not None and l2 is not None:
                    dot = max(-1.0, min(1.0, l1[4] * l2[4] + l1[5] * l2[5]))
                    ang = math.acos(dot)
                    if (
                        min(abs(ang - val_si), abs((math.pi - ang) - val_si))
                        > _INTENT_ANGLE_TOL_RAD
                    ):
                        drifted = True
            elif len(refs) == 1:
                cg = _prim_circle_geom_m(r0_p)
                if (
                    cg is not None
                    and cg[3] is not None
                    and abs(cg[3] - val_si) > _INTENT_ANGLE_TOL_RAD
                ):
                    drifted = True

        if drifted:
            dropped_drift_d += 1
            warnings.append(
                {
                    "node_id": node_id,
                    "code": "SKETCH_DIMENSION_DRIFT_DROPPED",
                    "message": f"Dropped dimension '{dtype}'={val_si:.6g} on {refs} due to geometry mismatch > {_INTENT_GEOM_TOL_M:g} m.",
                }
            )
            continue

        dim_name = d.get("name")
        if not isinstance(dim_name, str) or not dim_name.strip():
            dim_id = d.get("id")
            dim_name = f"d_{dim_id}" if isinstance(dim_id, int) else f"d_{d_idx + 1}"
        dim_obj: dict[str, Any] = {
            "name": dim_name,
            "type": dtype,
            "value": val_si,
            "unit": "rad" if is_ang else "m",
            "driving": bool(d.get("driving", True)),
            "refs": refs,
        }
        d_idx0 = idx_map.get(refs[0]["eid"]) if refs[0]["eid"] != "@origin" else None
        if d_idx0 is not None:
            dim_obj["entity_index"] = d_idx0
        if len(refs) >= 2 and refs[1]["eid"] != "@origin":
            d_idx1 = idx_map.get(refs[1]["eid"])
            if d_idx1 is not None:
                dim_obj["entity_index2"] = d_idx1
        loc_mm = d.get("location_2d_mm")
        if (
            isinstance(loc_mm, list)
            and len(loc_mm) == 2
            and all(is_finite_number(c) for c in loc_mm)
        ):
            dim_obj["position"] = [_mm_to_m(float(loc_mm[0])), _mm_to_m(float(loc_mm[1]))]
        dimensions_out.append(dim_obj)

    intent_summary: dict[str, Any] = {
        "source_is_fully_defined": bool(section.get("is_fully_defined", False)),
        "source_constraint_count": len(enabled_constrs),
        "source_dimension_count": len(raw_dims),
        "exported_constraint_count": len(constraints_out),
        "exported_dimension_count": len(dimensions_out),
        "dropped_external_relations": dropped_external,
        "dropped_drift_constraints": dropped_drift_c,
        "dropped_drift_dimensions": dropped_drift_d,
        "dropped_unsupported_anchors": dropped_unsupported_anchors,
    }

    if stats_out is not None:
        stats_out["source_constraints"] = len(enabled_constrs)
        stats_out["source_dimensions"] = len(raw_dims)
        stats_out["ir_constraints"] = len(constraints_out)
        stats_out["ir_dimensions"] = len(dimensions_out)
        stats_out["dropped_drift_constraints"] = dropped_drift_c
        stats_out["dropped_drift_dimensions"] = dropped_drift_d
        stats_out["dropped_external_relations"] = dropped_external
        stats_out["dropped_unsupported_anchors"] = dropped_unsupported_anchors

    return constraints_out, dimensions_out, intent_summary


def _normalize_section_profile(
    section: dict[str, Any],
    *,
    feat_id: int | None,
    node_id: str,
    gaps: list[dict[str, Any]],
    entity_id_map: dict[int, str] | None = None,
    profile_by_eid: dict[str, dict[str, Any]] | None = None,
    assign_eid: bool = False,
    dropped_system_axis_out: list[int] | None = None,
    coord_sys_ids_out: set[int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return ``(profile_primitives, centerline_segments_m)``."""
    profile: list[dict[str, Any]] = []
    centerlines: list[dict[str, Any]] = []
    raw_entities = list(section.get("entities") or [])
    system_axis_ids = _detect_system_axis_centerline_ids(raw_entities)

    def _emit(prim: dict[str, Any], raw_ent: dict[str, Any]) -> None:
        eid = f"e{len(profile) + 1}"
        if assign_eid:
            prim["eid"] = eid
        raw_id = raw_ent.get("id")
        if entity_id_map is not None and isinstance(raw_id, int):
            entity_id_map[raw_id] = eid
        if profile_by_eid is not None:
            profile_by_eid[eid] = prim
        profile.append(prim)

    for ent in raw_entities:
        if not isinstance(ent, dict):
            continue
        if ent.get("is_projection") is True:
            continue
        raw_id = ent.get("id")
        if isinstance(raw_id, int) and raw_id in system_axis_ids:
            if dropped_system_axis_out is not None:
                dropped_system_axis_out.append(raw_id)
            continue
        kind = ent.get("kind")
        is_constr = bool(ent.get("is_construction", False))
        if kind == "coord_sys":
            if coord_sys_ids_out is not None and isinstance(raw_id, int):
                coord_sys_ids_out.add(raw_id)
            continue
        if kind == "line":
            e1 = ent.get("end1_2d_mm")
            e2 = ent.get("end2_2d_mm")
            if isinstance(e1, list) and len(e1) == 2 and isinstance(e2, list) and len(e2) == 2:
                prim: dict[str, Any] = {
                    "kind": "line",
                    "x1": _mm_to_m(float(e1[0])),
                    "y1": _mm_to_m(float(e1[1])),
                    "x2": _mm_to_m(float(e2[0])),
                    "y2": _mm_to_m(float(e2[1])),
                }
                if is_constr:
                    prim["construction"] = True
                _emit(prim, ent)
        elif kind == "centerline":
            e1 = ent.get("end1_2d_mm")
            e2 = ent.get("end2_2d_mm")
            if isinstance(e1, list) and len(e1) == 2 and isinstance(e2, list) and len(e2) == 2:
                seg = {
                    "kind": "line",
                    "x1": _mm_to_m(float(e1[0])),
                    "y1": _mm_to_m(float(e1[1])),
                    "x2": _mm_to_m(float(e2[0])),
                    "y2": _mm_to_m(float(e2[1])),
                    "construction": True,
                }
                _emit(seg, ent)
                centerlines.append(
                    {"x1": seg["x1"], "y1": seg["y1"], "x2": seg["x2"], "y2": seg["y2"]}
                )
        elif kind == "circle":
            ctr = ent.get("center_2d_mm")
            rad = ent.get("radius_mm")
            if isinstance(ctr, list) and len(ctr) == 2 and is_finite_number(rad) and float(rad) > 0:
                prim = {
                    "kind": "circle",
                    "cx": _mm_to_m(float(ctr[0])),
                    "cy": _mm_to_m(float(ctr[1])),
                    "diameter": _mm_to_m(2.0 * float(rad)),
                }
                if is_constr:
                    prim["construction"] = True
                _emit(prim, ent)
        elif kind == "arc":
            s2 = ent.get("start_2d_mm")
            m2 = ent.get("mid_2d_mm")
            e2 = ent.get("end_2d_mm")
            if not (
                isinstance(s2, list)
                and len(s2) == 2
                and isinstance(m2, list)
                and len(m2) == 2
                and isinstance(e2, list)
                and len(e2) == 2
            ):
                ctr = ent.get("center_2d_mm")
                rad = ent.get("radius_mm")
                sa = ent.get("start_angle_rad")
                ea = ent.get("end_angle_rad")
                if (
                    isinstance(ctr, list)
                    and len(ctr) == 2
                    and is_finite_number(rad)
                    and is_finite_number(sa)
                    and is_finite_number(ea)
                ):
                    sweep = float(ea) - float(sa)
                    while sweep <= 0.0:
                        sweep += 2.0 * math.pi
                    while sweep > 2.0 * math.pi:
                        sweep -= 2.0 * math.pi
                    ma = float(sa) + 0.5 * sweep
                    s2 = [
                        float(ctr[0]) + float(rad) * math.cos(float(sa)),
                        float(ctr[1]) + float(rad) * math.sin(float(sa)),
                    ]
                    m2 = [
                        float(ctr[0]) + float(rad) * math.cos(ma),
                        float(ctr[1]) + float(rad) * math.sin(ma),
                    ]
                    e2 = [
                        float(ctr[0]) + float(rad) * math.cos(float(ea)),
                        float(ctr[1]) + float(rad) * math.sin(float(ea)),
                    ]
            if isinstance(s2, list) and isinstance(m2, list) and isinstance(e2, list):
                prim = {
                    "kind": "arc_3point",
                    "x1": _mm_to_m(float(s2[0])),
                    "y1": _mm_to_m(float(s2[1])),
                    "xm": _mm_to_m(float(m2[0])),
                    "ym": _mm_to_m(float(m2[1])),
                    "x2": _mm_to_m(float(e2[0])),
                    "y2": _mm_to_m(float(e2[1])),
                }
                if is_constr:
                    prim["construction"] = True
                _emit(prim, ent)
        elif kind == "ellipse":
            ctr = ent.get("center_2d_mm")
            rx = ent.get("x_radius_mm")
            ry = ent.get("y_radius_mm")
            if (
                isinstance(ctr, list)
                and len(ctr) == 2
                and is_finite_number(rx)
                and is_finite_number(ry)
                and float(rx) > 0
                and float(ry) > 0
            ):
                cx = _mm_to_m(float(ctr[0]))
                cy = _mm_to_m(float(ctr[1]))
                prim = {
                    "kind": "ellipse",
                    "cx": cx,
                    "cy": cy,
                    "x1": cx + _mm_to_m(float(rx)),
                    "y1": cy,
                    "x2": cx,
                    "y2": cy + _mm_to_m(float(ry)),
                }
                if is_constr:
                    prim["construction"] = True
                _emit(prim, ent)
        elif kind == "b_spline":
            if ent.get("closed") is True:
                _add_gap(
                    gaps,
                    feat_id=feat_id,
                    node_id=node_id,
                    code="GAP_PERIODIC_SPLINE",
                    message="Closed periodic B-spline cannot be exported losslessly in v1.",
                    hint="Split periodic spline into open curve segments before export.",
                )
                continue
            cpts_mm = ent.get("control_points_2d_mm") or []
            knots = ent.get("knots") or []
            deg = ent.get("degree")
            spts_mm = ent.get("sampled_points_2d_mm") or []
            prim = {"kind": "spline"}
            if cpts_mm and knots and isinstance(deg, int) and deg >= 1:
                prim["control_points"] = [
                    [_mm_to_m(float(p[0])), _mm_to_m(float(p[1]))]
                    for p in cpts_mm
                    if isinstance(p, list) and len(p) == 2
                ]
                prim["knots"] = [float(k) for k in knots]
                prim["degree"] = deg
            flat_pts: list[float] = []
            src_pts = spts_mm if len(spts_mm) >= 2 else cpts_mm
            for p in src_pts:
                if isinstance(p, list) and len(p) == 2:
                    flat_pts.extend([_mm_to_m(float(p[0])), _mm_to_m(float(p[1]))])
            if len(flat_pts) >= 4:
                prim["points"] = flat_pts
            if is_constr:
                prim["construction"] = True
            _emit(prim, ent)
        elif kind == "spline":
            if ent.get("closed") is True:
                _add_gap(
                    gaps,
                    feat_id=feat_id,
                    node_id=node_id,
                    code="GAP_PERIODIC_SPLINE",
                    message="Closed periodic spline cannot be exported losslessly in v1.",
                    hint="Split periodic spline into open curve segments before export.",
                )
                continue
            pts_mm = ent.get("points_2d_mm") or []
            flat_pts = []
            for p in pts_mm:
                if isinstance(p, list) and len(p) == 2:
                    flat_pts.extend([_mm_to_m(float(p[0])), _mm_to_m(float(p[1]))])
            if len(flat_pts) >= 4:
                prim = {"kind": "spline", "points": flat_pts}
                if is_constr:
                    prim["construction"] = True
                _emit(prim, ent)
        elif kind == "point":
            p2 = ent.get("pnt_2d_mm")
            if isinstance(p2, list) and len(p2) == 2:
                prim = {
                    "kind": "point",
                    "x": _mm_to_m(float(p2[0])),
                    "y": _mm_to_m(float(p2[1])),
                }
                if is_constr:
                    prim["construction"] = True
                _emit(prim, ent)
    return profile, centerlines


def build_creo_external_baseline(
    raw: dict[str, Any], *, source_sha256: str | None = None
) -> dict[str, Any]:
    """Convert raw ``export_ir_source`` baseline (mm/mm^2/mm^3/mm^5) to SI meter baseline."""
    b = raw.get("baseline") or {}
    vol_mm3 = b.get("volume_mm3")
    area_mm2 = b.get("surface_area_mm2")
    area_source = b.get("surface_area_source")
    cg_mm = b.get("center_of_volume_mm")
    bb_raw = b.get("bbox_mm")
    inertia_raw = b.get("inertia")
    topo_raw = b.get("topology") or {}
    quilts_raw = b.get("quilts") if isinstance(b.get("quilts"), list) else []
    quilt_summary_raw = b.get("quilt_summary") if isinstance(b.get("quilt_summary"), dict) else None

    if (not is_finite_number(area_mm2) or float(area_mm2) <= 0.0) and quilts_raw:
        q_sum = 0.0
        q_cnt = 0
        for q in quilts_raw:
            if isinstance(q, dict) and is_finite_number(q.get("area_mm2")):
                qa = float(q["area_mm2"])
                if qa > 0.0:
                    q_sum += qa
                    q_cnt += 1
        if q_cnt > 0 and q_sum > 0.0:
            area_mm2 = q_sum
            area_source = area_source or "creo_quilts"

    if (
        not (
            isinstance(bb_raw, dict)
            and is_vec3(bb_raw.get("min_mm"))
            and is_vec3(bb_raw.get("max_mm"))
        )
        and quilts_raw
    ):
        qmin: list[float] | None = None
        qmax: list[float] | None = None
        for q in quilts_raw:
            if not isinstance(q, dict):
                continue
            qbb = q.get("bbox_mm")
            if isinstance(qbb, list) and len(qbb) == 2 and is_vec3(qbb[0]) and is_vec3(qbb[1]):
                lo = [min(float(qbb[0][k]), float(qbb[1][k])) for k in range(3)]
                hi = [max(float(qbb[0][k]), float(qbb[1][k])) for k in range(3)]
                if qmin is None or qmax is None:
                    qmin, qmax = lo, hi
                else:
                    qmin = [min(qmin[k], lo[k]) for k in range(3)]
                    qmax = [max(qmax[k], hi[k]) for k in range(3)]
        if qmin is not None and qmax is not None:
            bb_raw = {"min_mm": qmin, "max_mm": qmax, "basis": "creo_quilt_bbox"}

    vol_m3 = float(vol_mm3) * 1e-9 if is_finite_number(vol_mm3) else None
    area_m2 = float(area_mm2) * 1e-6 if is_finite_number(area_mm2) else None
    cg_m = _pt_mm_to_m([float(c) for c in cg_mm]) if is_vec3(cg_mm) else None

    bbox_out: dict[str, Any] | None = None
    bounding_box_out: dict[str, Any] | None = None
    if isinstance(bb_raw, dict) and is_vec3(bb_raw.get("min_mm")) and is_vec3(bb_raw.get("max_mm")):
        bmin_m = _pt_mm_to_m([float(c) for c in bb_raw["min_mm"]])
        bmax_m = _pt_mm_to_m([float(c) for c in bb_raw["max_mm"]])
        basis_str = str(bb_raw.get("basis") or "tessellated_solid_union")
        bbox_out = {
            "min_m": bmin_m,
            "max_m": bmax_m,
            "basis": basis_str,
        }
        bounding_box_out = {
            "min": bmin_m,
            "max": bmax_m,
            "min_x": bmin_m[0],
            "min_y": bmin_m[1],
            "min_z": bmin_m[2],
            "max_x": bmax_m[0],
            "max_y": bmax_m[1],
            "max_z": bmax_m[2],
            "dx": bmax_m[0] - bmin_m[0],
            "dy": bmax_m[1] - bmin_m[1],
            "dz": bmax_m[2] - bmin_m[2],
            "basis": basis_str,
        }

    inertia_com: dict[str, float] | None = None
    principal_m5: list[float] | None = None
    if isinstance(inertia_raw, dict):
        about_cg = inertia_raw.get("about_cg")
        if isinstance(about_cg, dict) and all(
            is_finite_number(about_cg.get(k)) for k in ("ixx", "iyy", "izz", "ixy", "ixz", "iyz")
        ):
            s = 1e-15  # mm^5 -> m^5 (unit density)
            inertia_com = {
                "Ixx": float(about_cg["ixx"]) * s,
                "Iyy": float(about_cg["iyy"]) * s,
                "Izz": float(about_cg["izz"]) * s,
                "Ixy": float(about_cg["ixy"]) * s,
                "Ixz": float(about_cg["ixz"]) * s,
                "Iyz": float(about_cg["iyz"]) * s,
            }
        pm = inertia_raw.get("principal_moments")
        if isinstance(pm, list) and len(pm) == 3 and all(is_finite_number(v) for v in pm):
            principal_m5 = sorted(float(v) * 1e-15 for v in pm)

    topology = {
        "bodies": topo_raw.get("solid_bodies"),
        "solid_bodies": topo_raw.get("solid_bodies"),
        "faces": topo_raw.get("faces"),
        "edges": topo_raw.get("edges"),
        "vertices": topo_raw.get("vertices"),
        "face_types": dict(topo_raw.get("face_types") or {}),
    }
    if "quilts" in topo_raw:
        topology["quilts"] = topo_raw.get("quilts")
    if "quilt_faces" in topo_raw:
        topology["quilt_faces"] = topo_raw.get("quilt_faces")

    out_baseline: dict[str, Any] = {
        "mode": "external_baseline",
        "source_cad": "creo",
        "source_model_name": raw.get("source_model_name"),
        "source_sha256": source_sha256,
        "creo_release_numeric": raw.get("creo_release_numeric"),
        "density": 1.0,
        "volume_m3": vol_m3,
        "surface_area_m2": area_m2,
        "cg": cg_m,
        "cg_m": cg_m,
        "bbox": bbox_out,
        "bounding_box": bounding_box_out,
        "inertia_com_kg_m2": inertia_com,
        "inertia_product_sign": "physics_iso",
        "principal_moments_m5": principal_m5,
        "topology": topology,
        "tolerance_tier": "core",
    }
    if raw.get("model_type") == "assembly" and principal_m5 and inertia_raw.get("principal_axes"):
        # Keep Toolkit's paired axes. Its reported cg tensor can zero small
        # products of inertia, losing orientation on large assemblies.
        _, moments, axes, reason = _extract_creo_inertia({"inertia": inertia_raw})
        if (
            reason
            or not axes
            or not moments
            or not all(is_vec3(v) for v in inertia_raw["principal_axes"])
            or len(inertia_raw["principal_axes"]) != 3
        ):
            raise ValueError("Invalid assembly principal axes")
        out_baseline["principal_moments_m5"] = moments
        out_baseline["principal_axes"] = axes
    if area_source:
        out_baseline["surface_area_source"] = str(area_source)
    if quilts_raw:
        out_baseline["quilts"] = list(quilts_raw)
    if quilt_summary_raw is not None:
        out_baseline["quilt_summary"] = dict(quilt_summary_raw)
    return out_baseline


def creo_baseline_to_geometric(baseline: dict[str, Any]) -> GeometricBaseline:
    """Adapt ``build_creo_external_baseline`` dict into ``GeometricBaseline`` for Creo round-trip."""
    ic = baseline.get("inertia_com_kg_m2")
    tensor: list[list[float]] | None = None
    evals: list[float] | None = None
    evecs: list[list[float]] | None = None
    if isinstance(ic, dict) and all(
        is_finite_number(ic.get(k)) for k in ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")
    ):
        tensor = [
            [float(ic["Ixx"]), float(ic["Ixy"]), float(ic["Ixz"])],
            [float(ic["Ixy"]), float(ic["Iyy"]), float(ic["Iyz"])],
            [float(ic["Ixz"]), float(ic["Iyz"]), float(ic["Izz"])],
        ]
        evals, evecs = symmetric_eigen_3x3(tensor)
        if "principal_axes" in baseline and baseline.get("source_cad") == "creo":
            axes = baseline["principal_axes"]
            moments = baseline.get("principal_moments_m5")
            if not (
                is_vec3(moments)
                and isinstance(axes, list)
                and len(axes) == 3
                and all(is_vec3(v) for v in axes)
                and all(
                    abs(sum(x * y for x, y in zip(a, b)) - int(i == j)) <= 1e-6
                    for i, a in enumerate(axes)
                    for j, b in enumerate(axes)
                )
            ):
                raise ValueError("Invalid Creo principal system")
            evals, evecs = moments, axes
    bb = baseline.get("bbox")
    bmin = bb.get("min_m") if isinstance(bb, dict) else None
    bmax = bb.get("max_m") if isinstance(bb, dict) else None
    bsize = (
        [float(bmax[i]) - float(bmin[i]) for i in range(3)]
        if is_vec3(bmin) and is_vec3(bmax)
        else None
    )
    topo = baseline.get("topology") or {}
    return GeometricBaseline(
        source="creo_export_ir_source",
        source_hash=baseline.get("source_sha256"),
        source_filename=baseline.get("source_model_name"),
        volume_m3=baseline.get("volume_m3"),
        surface_area_m2=baseline.get("surface_area_m2"),
        cg_m=baseline.get("cg_m"),
        density_kg_m3=1.0,
        bbox_min_m=bmin,
        bbox_max_m=bmax,
        bbox_size_m=bsize,
        bbox_basis=bb.get("basis") if isinstance(bb, dict) else None,
        inertia_tensor_m5=tensor,
        principal_moments_m5=evals,
        principal_axes=evecs,
        inertia_product_sign=baseline.get("inertia_product_sign"),
        topology={
            "bodies": topo.get("solid_bodies"),
            "faces": topo.get("faces"),
            "edges": topo.get("edges"),
            "vertices": topo.get("vertices"),
        },
    )


def _derive_pattern_direction(
    pat: dict[str, Any],
) -> tuple[str | None, float | None, bool]:
    """Derive canonical ('x'|'y'|'z', spacing_m, flip) from Creo pattern metadata."""
    cents = pat.get("member_centroids") or []
    spacing_mm = pat.get("spacing_dir1_mm")
    flip = bool(pat.get("dir1_flip", 0) == 1)

    # Prefer member centroid displacement vector (exact ground truth regardless of flip)
    if isinstance(cents, list) and len(cents) >= 2:
        c0 = cents[0].get("centroid_mm")
        c1 = cents[1].get("centroid_mm")
        if is_vec3(c0) and is_vec3(c1):
            delta = [float(c1[i]) - float(c0[i]) for i in range(3)]
            dist = vec_norm(delta)
            if dist > 1e-6:
                u = [delta[i] / dist for i in range(3)]
                for ax_name, ax_vec in _WORLD_AXIS_VECS.items():
                    d = vec_dot(u, ax_vec)
                    if abs(d) >= 1.0 - 1e-4:
                        return ax_name, _mm_to_m(dist), (d < 0.0)

    # Fallback: dir1_ref geometry
    d1_ref = pat.get("dir1_ref")
    if isinstance(d1_ref, dict) and is_finite_number(spacing_mm) and float(spacing_mm) > 0:
        vec_cand = d1_ref.get("dir") or d1_ref.get("direction") or d1_ref.get("normal")
        if is_vec3(vec_cand):
            u = _normalize_vec([float(c) for c in vec_cand])
            if u is not None:
                for ax_name, ax_vec in _WORLD_AXIS_VECS.items():
                    d = vec_dot(u, ax_vec)
                    if abs(d) >= 1.0 - 1e-4:
                        eff_flip = flip ^ (d < 0.0)
                        return ax_name, _mm_to_m(abs(float(spacing_mm))), eff_flip
    return None, None, flip


def _member_points_mm(pat: dict[str, Any]) -> tuple[list[list[float]], bool]:
    """Return member 3D reference points in mm, preferring rotation-invariant vertex centroids."""
    raw = pat.get("member_centroids") or []
    entries = [m for m in raw if isinstance(m, dict)]
    if entries and all(is_vec3(m.get("vertex_centroid_mm")) for m in entries):
        return ([[float(c) for c in m["vertex_centroid_mm"]] for m in entries], True)
    pts = [[float(c) for c in m["centroid_mm"]] for m in entries if is_vec3(m.get("centroid_mm"))]
    return (pts, False)


def _uniform_circular_step(angs: list[float], n: int) -> float | None:
    """Return uniform positive step magnitude in radians across CCW or CW order, or None."""
    if len(angs) < 2:
        return None
    two_pi = 2.0 * math.pi
    steps_ccw = [(angs[k] - angs[k - 1]) % two_pi for k in range(1, len(angs))]
    steps_cw = [(angs[k - 1] - angs[k]) % two_pi for k in range(1, len(angs))]
    # Prefer whichever direction has the smaller initial positive step magnitude.
    candidates = sorted(
        [(steps_ccw[0], steps_ccw), (steps_cw[0], steps_cw)],
        key=lambda item: item[0],
    )
    for step0, steps in candidates:
        if not (1e-6 < step0 < two_pi - 1e-6):
            continue
        if all(abs(d - step0) <= 1e-3 for d in steps):
            return step0
    return None


def _azimuth_angles_about_axis(
    cents: list[list[float]], ax_vec: list[float]
) -> tuple[list[float], list[float]] | None:
    """Project member points perpendicular to ``ax_vec`` and return ``(angles_rad, radii_mm)``."""
    rad = []
    for c in cents:
        along = vec_dot(c, ax_vec)
        rad.append([c[i] - along * ax_vec[i] for i in range(3)])
    radii = [vec_norm(r) for r in rad]
    if radii[0] < 1e-6:
        return None
    t = [rad[0][i] / radii[0] for i in range(3)]
    w = vec_cross(ax_vec, t)
    angs = [math.atan2(vec_dot(r, w), vec_dot(r, t)) for r in rad]
    return angs, radii


def _infer_pattern_from_centroids(
    pat: dict[str, Any],
) -> tuple[str, dict[str, Any]] | None:
    """Infer a linear or circular pattern from member centroids (D12 equivalence)."""
    cents, _used_vertex_cent = _member_points_mm(pat)
    n = len(cents)
    if n < 2:
        return None
    two_pi = 2.0 * math.pi

    # Priority 1: Authoritative Creo pattern head datum axis ref (tolerates trimmed leader AABB).
    ax_ref = pat.get("head_axis_ref") or pat.get("axis_ref")
    if (
        isinstance(ax_ref, dict)
        and is_vec3(ax_ref.get("origin_mm"))
        and is_vec3(ax_ref.get("direction"))
    ):
        world_ax = _match_world_axis(
            _pt_mm_to_m([float(c) for c in ax_ref["origin_mm"]]),
            [float(c) for c in ax_ref["direction"]],
        )
        if world_ax is not None:
            ax_vec = _WORLD_AXIS_VECS[world_ax]
            proj = _azimuth_angles_about_axis(cents, ax_vec)
            if proj is not None:
                angs, radii = proj
                if all(r > 1e-3 for r in radii):
                    step0 = _uniform_circular_step(angs, n)
                    if step0 is not None:
                        if abs(step0 * n - two_pi) <= 1e-3:
                            return "circular", {"axis": world_ax, "count": n, "angle_deg": 360.0}
                        return "circular", {
                            "axis": world_ax,
                            "count": n,
                            "angle_deg": math.degrees(step0) * (n - 1),
                        }

    # Priority 2: Linear pattern (exact for n==2; outlier-tolerant for at most 1 clipped member).
    steps = [[cents[k][i] - cents[k - 1][i] for i in range(3)] for k in range(1, n)]
    if n == 2:
        d0 = steps[0]
        dist = vec_norm(d0)
        if dist > 1e-6:
            u = [c / dist for c in d0]
            for ax_name, ax_vec in _WORLD_AXIS_VECS.items():
                dd = vec_dot(u, ax_vec)
                if abs(dd) >= 1.0 - 1e-6:
                    return "linear", {
                        "axis": ax_name,
                        "spacing_m": _mm_to_m(dist),
                        "count": n,
                        "flip": dd < 0.0,
                    }
    else:
        d_med = [sorted(s[i] for s in steps)[len(steps) // 2] for i in range(3)]
        dist = vec_norm(d_med)
        if dist > 1e-6:
            u = [c / dist for c in d_med]
            for ax_name, ax_vec in _WORLD_AXIS_VECS.items():
                dd = vec_dot(u, ax_vec)
                if abs(dd) >= 1.0 - 1e-6:
                    exact_idx = [
                        k
                        for k in range(1, n)
                        if vec_norm([steps[k - 1][i] - d_med[i] for i in range(3)]) <= 1e-3
                    ]
                    if len(exact_idx) >= max(2, n - 2):
                        k_ref = exact_idx[0] - 1
                        max_outlier = min(5.0, 0.25 * dist)
                        all_close = True
                        for k in range(n):
                            expected = [cents[k_ref][i] + (k - k_ref) * d_med[i] for i in range(3)]
                            if (
                                vec_norm([cents[k][i] - expected[i] for i in range(3)])
                                > max_outlier
                            ):
                                all_close = False
                                break
                        if all_close:
                            return "linear", {
                                "axis": ax_name,
                                "spacing_m": _mm_to_m(dist),
                                "count": n,
                                "flip": dd < 0.0,
                            }

    # Priority 3: General circular fallback without head_axis_ref (prefers vertex_centroid_mm).
    for ax_name, ax_vec in _WORLD_AXIS_VECS.items():
        proj = _azimuth_angles_about_axis(cents, ax_vec)
        if proj is None:
            continue
        angs, radii = proj
        r0 = radii[0]
        if any(abs(r - r0) > 1e-3 for r in radii):
            continue
        if any(abs(vec_dot(c, ax_vec) - vec_dot(cents[0], ax_vec)) > 1e-3 for c in cents):
            continue
        step0 = _uniform_circular_step(angs, n)
        if step0 is None:
            continue
        if abs(step0 * n - two_pi) <= 1e-3:
            return "circular", {"axis": ax_name, "count": n, "angle_deg": 360.0}
        return "circular", {
            "axis": ax_name,
            "count": n,
            "angle_deg": math.degrees(step0) * (n - 1),
        }
    return None


def _normalize_pattern_node(
    feat: dict[str, Any],
    leader_node_id: str,
    *,
    next_id: Any,
    gaps: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    creo_ext: dict[str, Any],
    allow_approximated: bool,
) -> tuple[list[dict[str, Any]], bool]:
    """Map Creo pattern metadata per D12. Returns ``(new_nodes, used_approximated)``."""
    pat = feat.get("pattern") or {}
    ptype = str(pat.get("pattern_type") or "unknown")
    feat_id = feat.get("feat_id")
    count = pat.get("count_dir1")
    if not isinstance(count, int) or count < 2:
        mids = pat.get("member_feat_ids") or []
        count = len(mids) if isinstance(mids, list) else 0
    if count < 2:
        return [], False

    if ptype.startswith("unknown") or ptype == "":
        inferred = _infer_pattern_from_centroids(pat)
        if inferred is not None:
            kind, data = inferred
            nid = next_id()
            if kind == "linear":
                return (
                    [
                        {
                            "id": nid,
                            "type": "linear_pattern",
                            "feature": leader_node_id,
                            "direction": data["axis"],
                            "spacing": data["spacing_m"],
                            "count": data["count"],
                            "flip": data["flip"],
                        }
                    ],
                    False,
                )
            return (
                [
                    {
                        "id": nid,
                        "type": "circular_pattern",
                        "feature": leader_node_id,
                        "axis": {"datums": list(_WORLD_AXIS_DATUMS[data["axis"]])},
                        "count": data["count"],
                        "angle_deg": data["angle_deg"],
                        "equal_spacing": True,
                    }
                ],
                False,
            )

    alias_hint = feat.get("alias_hint") or {}
    axis_spec = alias_hint.get("axis_pattern_spec") if isinstance(alias_hint, dict) else None
    linear_spec = alias_hint.get("linear_pattern_spec") if isinstance(alias_hint, dict) else None

    if ptype == "direction" or (
        ptype == "dimension" and is_vec3((pat.get("dir1_ref") or {}).get("dir"))
    ):
        ax_name, spacing_m, flip = _derive_pattern_direction(pat)
        if ax_name is None or spacing_m is None or spacing_m <= 0.0:
            nid = next_id()
            _add_gap(
                gaps,
                feat_id=feat_id,
                node_id=nid,
                code="GAP_OBLIQUE_PATTERN_DIRECTION",
                message=f"Pattern feature {feat_id} direction cannot be mapped to cardinal x/y/z axis.",
                hint="Represent off-axis pattern with explicit repeated features.",
            )
            return [], False
        nid = next_id()
        return (
            [
                {
                    "id": nid,
                    "type": "linear_pattern",
                    "feature": leader_node_id,
                    "direction": ax_name,
                    "spacing": spacing_m,
                    "count": count,
                    "flip": flip,
                }
            ],
            False,
        )

    if ptype == "dimension":
        # Check if centroids indicate a clean linear pattern
        ax_name, spacing_m, flip = _derive_pattern_direction(pat)
        if ax_name is not None and spacing_m is not None and spacing_m > 0.0:
            nid = next_id()
            return (
                [
                    {
                        "id": nid,
                        "type": "linear_pattern",
                        "feature": leader_node_id,
                        "direction": ax_name,
                        "spacing": spacing_m,
                        "count": count,
                        "flip": flip,
                    }
                ],
                False,
            )
        # Otherwise check if alias hint carries linear/axis pattern spec
        if isinstance(axis_spec, dict):
            ptype = "axis"
        elif isinstance(linear_spec, dict):
            nid = next_id()
            vec_in = linear_spec.get("direction")
            sp = linear_spec.get("spacing")
            if is_vec3(vec_in) and is_finite_number(sp) and float(sp) > 0:
                u = _normalize_vec([float(c) for c in vec_in])
                if u is not None:
                    for ax_k, ax_v in _WORLD_AXIS_VECS.items():
                        d = vec_dot(u, ax_v)
                        if abs(d) >= 1.0 - 1e-4:
                            return (
                                [
                                    {
                                        "id": nid,
                                        "type": "linear_pattern",
                                        "feature": leader_node_id,
                                        "direction": ax_k,
                                        "spacing": _mm_to_m(float(sp)),
                                        "count": int(linear_spec.get("count", count)),
                                        "flip": bool(linear_spec.get("flip", False)) ^ (d < 0),
                                    }
                                ],
                                False,
                            )

    if ptype == "axis":
        # D9 CRITICAL: circular_pattern.angle_deg stays in DEGREES (sole profile exception!)
        ax_ref = pat.get("axis_ref") or {}
        orig_mm = ax_ref.get("origin_mm") or ax_ref.get("end1_mm")
        dir_vec = ax_ref.get("direction")
        if (not is_vec3(orig_mm) or not is_vec3(dir_vec)) and isinstance(axis_spec, dict):
            ax_obj = axis_spec.get("axis") or {}
            if isinstance(ax_obj, dict):
                orig_mm = ax_obj.get("origin_mm") or orig_mm
                dir_vec = ax_obj.get("direction") or dir_vec
        if not (is_vec3(orig_mm) and is_vec3(dir_vec)):
            nid = next_id()
            _add_gap(
                gaps,
                feat_id=feat_id,
                node_id=nid,
                code="GAP_PATTERN_AXIS_UNREADABLE",
                message=f"Axis pattern feature {feat_id} lacks readable axis origin/direction.",
                hint="Re-export with explicit axis geometry or expand instances manually.",
            )
            return [], False
        world_ax = _match_world_axis(
            _pt_mm_to_m([float(c) for c in orig_mm]), [float(c) for c in dir_vec]
        )
        if world_ax is None:
            nid = next_id()
            _add_gap(
                gaps,
                feat_id=feat_id,
                node_id=nid,
                code="GAP_OBLIQUE_PATTERN_AXIS",
                message=(
                    f"Axis pattern feature {feat_id} uses an off-origin or oblique axis not "
                    "representable by SW circular_pattern {datums: [d1, d2]}."
                ),
                hint="Use an axis passing through origin along X/Y/Z or expand instances explicitly.",
            )
            return [], False

        whole_deg = pat.get("angular_extent_deg")
        inc_deg = pat.get("angle_increment_deg")
        if isinstance(axis_spec, dict):
            if whole_deg is None and axis_spec.get("full_circle") is True:
                whole_deg = 360.0
            if whole_deg is None and is_finite_number(axis_spec.get("total_angle_deg")):
                whole_deg = float(axis_spec["total_angle_deg"])
            if inc_deg is None and is_finite_number(axis_spec.get("increment_deg")):
                inc_deg = float(axis_spec["increment_deg"])

        # Determine angle_deg (DEGREES!) and equal_spacing (D9)
        angle_deg = 360.0
        equal_spacing = True
        if is_finite_number(whole_deg) and 0.0 < float(whole_deg) <= 360.0:
            angle_deg = float(whole_deg)
            equal_spacing = True
        elif is_finite_number(inc_deg) and 0.0 < abs(float(inc_deg)) <= 360.0:
            step = abs(float(inc_deg))
            if abs(step * count - 360.0) <= 1e-3:
                angle_deg = 360.0
                equal_spacing = True
            else:
                angle_deg = step
                equal_spacing = False

        nid = next_id()
        return (
            [
                {
                    "id": nid,
                    "type": "circular_pattern",
                    "feature": leader_node_id,
                    "axis": {"datums": list(_WORLD_AXIS_DATUMS[world_ax])},
                    "count": count,
                    "angle_deg": angle_deg,
                    "equal_spacing": equal_spacing,
                }
            ],
            False,
        )

    if ptype == "reference":
        # D12: record reference pattern expansion metadata; member nodes are emitted explicitly.
        creo_ext.setdefault("reference_patterns", []).append(
            {
                "feat_id": feat_id,
                "leader_node_id": leader_node_id,
                "member_feat_ids": list(pat.get("member_feat_ids") or []),
                "expanded_from_reference_pattern": True,
            }
        )
        warnings.append(
            {
                "feat_id": feat_id,
                "code": "WARN_REFERENCE_PATTERN_EXPANDED",
                "message": f"Reference pattern {feat_id} expanded to explicit member instances.",
            }
        )
        return [], False

    # D12: fill / table / curve / point patterns
    creo_ext.setdefault("unmapped_patterns", []).append(
        {
            "feat_id": feat_id,
            "pattern_type": ptype,
            "leader_node_id": leader_node_id,
            "member_count": pat.get("member_count"),
        }
    )
    if allow_approximated:
        warnings.append(
            {
                "feat_id": feat_id,
                "code": "WARN_PATTERN_APPROXIMATED",
                "message": f"Creo '{ptype}' pattern {feat_id} marked approximated.",
            }
        )
        return [], True
    _add_gap(
        gaps,
        feat_id=feat_id,
        node_id=None,
        code="GAP_CREO_PATTERN_TYPE",
        message=f"Creo '{ptype}' pattern (feature {feat_id}) has no direct deterministic SW equivalent.",
        hint="Convert pattern to linear/circular pattern or pass allow_approximated=True.",
    )
    return [], False


def _positive_zeros(value: Any) -> Any:
    """Canonicalize signed floating zeros without rounding nonzero geometry."""
    if isinstance(value, dict):
        return {key: _positive_zeros(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_positive_zeros(item) for item in value]
    return 0.0 if isinstance(value, float) and value == 0 else value


def normalize_creo_ir_source(
    raw: dict[str, Any],
    *,
    source_sha256: str | None = None,
    allow_approximated: bool = False,
    schema_version: str | None = None,
    include_design_intent: bool = True,
    sketch_mode: str | None = None,
    component_names: dict[str, str] | None = None,
) -> ExportedCrossCAD:
    """Normalize a Creo ``export_ir_source`` payload (part or assembly) into Profile IR.

    ``schema_version`` defaults to ``crosscad-ir/1.0`` and may be set to
    ``0.8.0-mechdog-draft`` or ``crosscad-ir/1.1``. When ``include_design_intent``
    is true (default), validated ``sketch.constraints[]`` and ``sketch.dimensions[]``
    are attached (FEAT-235) with geometry-consistency sampling guardrails.
    """
    sv = DEFAULT_SCHEMA_VERSION if schema_version is None else schema_version
    if sv not in ALLOWED_SCHEMA_VERSIONS:
        raise ValueError(
            f"Unsupported schema_version {sv!r}; allowed={sorted(ALLOWED_SCHEMA_VERSIONS)}"
        )
    if sketch_mode is not None and sketch_mode not in _VALID_SKETCH_MODES:
        raise ValueError(
            f"Unsupported sketch_mode {sketch_mode!r}; allowed={sorted(_VALID_SKETCH_MODES)}"
        )
    emit_intent = include_design_intent and sketch_mode != "profile_only"
    if raw.get("model_type") == "assembly":
        gaps_a: list[dict[str, Any]] = []
        warnings_a: list[dict[str, Any]] = []
        omitted_a: list[dict[str, Any]] = []
        nodes_a, feat_map, pose_records = normalize_assembly_level(
            list(raw.get("components") or []),
            gaps=gaps_a,
            warnings=warnings_a,
            omitted=omitted_a,
            component_names=component_names,
            schema_version=sv,
        )
        base_a = build_creo_external_baseline(raw, source_sha256=source_sha256)
        base_a["model_type"] = "assembly"
        base_a["component_count"] = len(pose_records)
        base_a["mate_count"] = sum(1 for n in nodes_a if n.get("type") == "mate")
        base_a["components"] = pose_records
        graph_a: dict[str, Any] = {
            "schema_version": sv,
            "profile_version": default_profile_version(sv),
            "source_cad": "creo",
            "extrude_direction_basis": "sketch_frame",
            "units": "meters",
            "nodes": nodes_a,
        }
        if sv in (PROFILE_120_SCHEMA, PROFILE_150_SCHEMA):
            graph_a["document_type"] = "assembly"
            graph_a = _positive_zeros(graph_a)
            graph_a["extrude_direction_basis"] = "sketch_frame"
        if omitted_a:
            graph_a["extensions"] = {"creo": {"omitted_features": omitted_a}}
        _finalize_exported_extensions(graph_a)
        asm_src_roots = [f"comp_{i}" for i, _c in enumerate(raw.get("components") or [])]
        asm_exp_roots = [
            f"comp_{i}"
            for i, c in enumerate(raw.get("components") or [])
            if isinstance(c, dict) and c.get("feat_id") in feat_map
        ]
        asm_gap_roots = [r for r in asm_src_roots if r not in set(asm_exp_roots)]
        asm_verify = _self_check_exported_graph(
            graph_a,
            gaps_a,
            source_summary={
                "source_roots": asm_src_roots,
                "exported_roots": asm_exp_roots,
                "accounted_gap_roots": asm_gap_roots,
            },
        )
        return ExportedCrossCAD(
            graph=graph_a,
            baseline=base_a,
            gaps=gaps_a,
            warnings=warnings_a,
            omitted_features=omitted_a,
            feat_id_to_node_ids={k: [v] for k, v in feat_map.items()},
            approximated=False,
            source_sha256=source_sha256,
            export_verification=asm_verify,
        )

    baseline = build_creo_external_baseline(raw, source_sha256=source_sha256)
    features: list[dict[str, Any]] = list(raw.get("features") or [])

    nodes: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    omitted: list[dict[str, Any]] = []
    creo_ext: dict[str, Any] = {}
    feat_to_nodes: dict[int, list[str]] = {}
    feature_map: list[dict[str, Any]] = []
    intent_accounting: list[dict[str, Any]] = []
    sheet_metal_emitted = False
    used_approximated = False
    seq = 0

    def next_id() -> str:
        nonlocal seq
        seq += 1
        return f"n{seq}"

    def _record_feature(
        feat_obj: dict[str, Any],
        role: str,
        node_ids: list[str],
        *,
        note: str | None = None,
    ) -> None:
        raw_fid = feat_obj.get("feat_id", feat_obj.get("id"))
        raw_fname = feat_obj.get("feat_name", feat_obj.get("name"))
        raw_ftype = feat_obj.get("feat_type_name", feat_obj.get("type_name"))
        entry: dict[str, Any] = {
            "source_id": raw_fid,
            "name": str(raw_fname or ""),
            "feat_type_name": str(raw_ftype or ""),
            "parents": (
                list(feat_obj["parent_feat_ids"])
                if isinstance(feat_obj.get("parent_feat_ids"), list)
                else None
            ),
            "role": role,
            "nodes": list(node_ids),
        }
        if feat_obj.get("referenced_sketch_feat_id") is not None:
            entry["used_sketch_feat_id"] = feat_obj["referenced_sketch_feat_id"]
        if note:
            entry["note"] = note
        feature_map.append(entry)

    def _record_intent(
        feat_id_val: int | None,
        sk_node_id: str,
        stats: dict[str, int],
        dropped_sys: list[int],
    ) -> None:
        intent_accounting.append(
            {
                "feature": feat_id_val,
                "node": sk_node_id,
                "source_constraints": stats.get("source_constraints", 0),
                "source_dimensions": stats.get("source_dimensions", 0),
                "ir_constraints": stats.get("ir_constraints", 0),
                "ir_dimensions": stats.get("ir_dimensions", 0),
                "dropped_system_axis_entities": len(dropped_sys),
                "dropped_drift_constraints": stats.get("dropped_drift_constraints", 0),
                "dropped_drift_dimensions": stats.get("dropped_drift_dimensions", 0),
                "dropped_external_relations": stats.get("dropped_external_relations", 0),
                "dropped_unsupported_anchors": stats.get("dropped_unsupported_anchors", 0),
            }
        )

    def _attach_sketch_intent(
        sk_node: dict[str, Any],
        sec: dict[str, Any],
        *,
        feat_id_val: int | None,
        eid_map: dict[int, str],
        prof_by_eid: dict[str, dict[str, Any]],
        profile: list[dict[str, Any]],
        coord_sys_ids: set[int],
        dropped_sys: list[int],
    ) -> None:
        sk_id_val = str(sk_node["id"])
        intent_stats: dict[str, int] = {}
        if emit_intent:
            sk_constrs, sk_dims, sk_summary = _extract_sketch_design_intent(
                sec,
                creo_id_to_eid=eid_map,
                profile_by_eid=prof_by_eid,
                eid_to_profile_index={
                    p["eid"]: idx
                    for idx, p in enumerate(profile)
                    if isinstance(p, dict) and isinstance(p.get("eid"), str)
                },
                coord_sys_ids=coord_sys_ids,
                node_id=sk_id_val,
                warnings=warnings,
                stats_out=intent_stats,
            )
            sk_node["sketch_mode"] = sketch_mode if sketch_mode is not None else "hybrid"
            if sk_constrs:
                sk_node["constraints"] = sk_constrs
            if sk_dims:
                sk_node["dimensions"] = sk_dims
            sk_node["intent_summary"] = sk_summary
        elif sketch_mode is not None:
            sk_node["sketch_mode"] = sketch_mode
        _record_intent(feat_id_val, sk_id_val, intent_stats, dropped_sys)

    # Pre-scan reference pattern member feat_ids so D12 expands them explicitly
    ref_pattern_members: set[int] = set()
    datum_plane_surf_ids: set[int] = set()
    for feat in features:
        pat = feat.get("pattern") or {}
        if feat.get("is_pattern_leader") and pat.get("pattern_type") == "reference":
            ldr_id = feat.get("feat_id")
            for mid in pat.get("member_feat_ids") or []:
                if isinstance(mid, int) and mid != ldr_id:
                    ref_pattern_members.add(mid)
        if feat.get("feat_type_name") == "PRO_FEAT_DATUM" and isinstance(
            feat.get("datum_plane"), dict
        ):
            dp_sid = feat["datum_plane"].get("surface_id")
            if isinstance(dp_sid, int):
                datum_plane_surf_ids.add(dp_sid)

    # Track pending pattern leaders to emit pattern node right after leader node
    for feat in features:
        fid = feat.get("feat_id")
        ftype_name = str(feat.get("feat_type_name") or "")
        fname = str(feat.get("feat_name") or "")

        if feat.get("suppressed") is True:
            omitted.append(
                {
                    "feat_id": fid,
                    "feat_name": fname,
                    "feat_type_name": ftype_name,
                    "reason": "suppressed_in_source",
                }
            )
            _record_feature(feat, "suppressed", [], note="suppressed_in_source")
            continue

        # Skip non-leader members of non-reference patterns (represented by pattern node)
        if feat.get("is_pattern_member") is True and fid not in ref_pattern_members:
            _record_feature(feat, "pattern_member", [])
            continue
        is_ref_expanded = fid in ref_pattern_members

        # Skip structural/datum-only features (inlined into frame/anchor per spec)
        if ftype_name in (
            "PRO_FEAT_DATUM",
            "PRO_FEAT_DATUM_AXIS",
            "PRO_FEAT_DATUM_POINT",
            "PRO_FEAT_CSYS",
            "PRO_FEAT_CURVE",
            "PRO_FEAT_PATTERN_HEAD",
            "PRO_FEAT_FIRST_FEAT",
        ):
            _record_feature(feat, "inlined_datum", [])
            continue

        emitted_for_feat: list[str] = []

        # --- Draft (D10: never silently dropped!) ---
        surface_kinds = [k for k in ("thicken", "surface_offset", "surface_cut") if k in feat]
        if surface_kinds:
            kind = surface_kinds[0]
            data = feat[kind]
            try:
                if len(surface_kinds) != 1 or not isinstance(data, dict):
                    raise ValueError("Ambiguous surface feature")
                source_ids = feat_to_nodes.get(data.get("surface_feat_id"))
                if not source_ids or (
                    kind == "surface_offset"
                    and (
                        ftype_name == "PRO_THIN"
                        or feat.get("elemtree_feature_form") == "PRO_THIN"
                        or data.get("feature_form") == "PRO_THIN"
                    )
                ):
                    raise ValueError("Missing source sheet or solid-wall offset")
                surface_node = _surface_feature(kind, data, source_ids[-1])
            except (ValueError, TypeError) as exc:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=None,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message=str(exc),
                    hint="Supply verified sheet and direction readback.",
                )
            else:
                sid = next_id()
                nodes.append({"id": sid, **surface_node})
                emitted_for_feat.append(sid)
                feat_to_nodes[fid] = emitted_for_feat
            _record_feature(feat, "mapped" if emitted_for_feat else "gap", emitted_for_feat)
            continue

        if ftype_name == "PRO_FEAT_DRAFT":
            creo_ext.setdefault("unmapped_drafts", []).append(
                {
                    "feat_id": fid,
                    "feat_name": fname,
                    "draft": feat.get("draft"),
                }
            )
            _add_gap(
                gaps,
                feat_id=fid,
                node_id=None,
                code="GAP_UNSUPPORTED_NODE_DRAFT",
                message=(
                    f"Creo draft feature '{fname}' (id={fid}) has no SW Feature Graph node type "
                    "in schema_version 0.8.0-mechdog-draft (D10)."
                ),
                hint=(
                    "Preserved under extensions.creo.unmapped_drafts. Replace with lofted/tapered "
                    "geometry or add draft support in SW schema before converting."
                ),
            )
            _record_feature(feat, "gap", [], note="GAP_UNSUPPORTED_NODE_DRAFT")
            continue

        # --- Extrude / Surface Extrude ---
        if isinstance(feat.get("extrude"), dict):
            ext = feat["extrude"]
            sec = feat.get("section")
            if not isinstance(sec, dict) or not isinstance(sec.get("frame"), dict):
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=None,
                    code="MISSING_SKETCH_FRAME",
                    message=f"Extrude feature {fid} lacks section/frame data.",
                    hint="Ensure source sketch section is readable by ProFeatureSectionCopy.",
                )
                continue
            frame = _orthonormalize_frame(sec["frame"])
            if frame is None:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=None,
                    code="INVALID_SKETCH_FRAME",
                    message=f"Extrude feature {fid} has degenerate section frame.",
                    hint="Verify source sketch plane frame vectors.",
                )
                continue
            sk_id = next_id()
            eid_map: dict[int, str] = {}
            prof_by_eid: dict[str, dict[str, Any]] = {}
            dropped_sys_ext: list[int] = []
            csys_ids_ext: set[int] = set()
            profile, _clines = _normalize_section_profile(
                sec,
                feat_id=fid,
                node_id=sk_id,
                gaps=gaps,
                entity_id_map=eid_map,
                profile_by_eid=prof_by_eid,
                assign_eid=emit_intent,
                dropped_system_axis_out=dropped_sys_ext,
                coord_sys_ids_out=csys_ids_ext,
            )
            if not profile:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=sk_id,
                    code="EMPTY_SKETCH_PROFILE",
                    message=f"Extrude feature {fid} produced empty sketch profile.",
                    hint="Check that section contains non-projection 2D entities.",
                )
                _record_feature(feat, "gap", [], note="EMPTY_SKETCH_PROFILE")
                continue
            sk_node: dict[str, Any] = {
                "id": sk_id,
                "type": "sketch",
                "ref": _sketch_ref_from_frame(frame),
                "frame": frame,
                "profile": profile,
            }
            _attach_sketch_intent(
                sk_node,
                sec,
                feat_id_val=fid,
                eid_map=eid_map,
                prof_by_eid=prof_by_eid,
                profile=profile,
                coord_sys_ids=csys_ids_ext,
                dropped_sys=dropped_sys_ext,
            )
            if is_ref_expanded:
                sk_node["expanded_from_reference_pattern"] = True
            nodes.append(sk_node)
            emitted_for_feat.append(sk_id)

            ext_id = next_id()
            is_surface = bool(ext.get("is_surface", False))
            is_cut = bool(ext.get("is_cut", False))
            to_type = ext.get("depth_to_type")
            to_val_mm = ext.get("depth_to_value_mm")
            from_type = ext.get("depth_from_type")
            from_val_mm = ext.get("depth_from_value_mm")

            end = "blind"
            depth_m: float | None = None
            depth2_m: float | None = None
            if (to_type == _PRO_EXT_DEPTH_TO_ALL and from_type == _PRO_EXT_DEPTH_FROM_BLIND) or (
                to_type == _PRO_EXT_DEPTH_TO_BLIND and from_type == _PRO_EXT_DEPTH_FROM_ALL
            ):
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=ext_id,
                    code="GAP_MIXED_TWO_SIDED_EXTRUDE",
                    message=(
                        f"Extrude feature {fid} mixes through-all and blind depths across sides "
                        f"(to_type={to_type}, from_type={from_type})."
                    ),
                    hint="Split into two single-sided extrudes or supply explicit side-2 end support.",
                )
                _record_feature(feat, "gap", [sk_id], note="GAP_MIXED_TWO_SIDED_EXTRUDE")
                continue
            if to_type == _PRO_EXT_DEPTH_SYMMETRIC:
                end = "mid_plane"
                depth_m = _mm_to_m(abs(float(to_val_mm))) if is_finite_number(to_val_mm) else None
            elif to_type == _PRO_EXT_DEPTH_TO_ALL and from_type == _PRO_EXT_DEPTH_FROM_ALL:
                end = "through_all_both"
            elif to_type == _PRO_EXT_DEPTH_TO_ALL:
                end = "through_all"
            elif to_type == _PRO_EXT_DEPTH_TO_NEXT:
                end = "up_to_next"
            elif to_type == _PRO_EXT_DEPTH_TO_UNTIL or to_type == _PRO_EXT_DEPTH_TO_REF:
                end = "up_to_surface"
            else:
                end = "blind"
                has_to_blind = is_finite_number(to_val_mm) and float(to_val_mm) > 0
                has_from_blind = (
                    from_type == _PRO_EXT_DEPTH_FROM_BLIND
                    and is_finite_number(from_val_mm)
                    and float(from_val_mm) > 0
                )
                if has_to_blind:
                    depth_m = _mm_to_m(float(to_val_mm))
                    if has_from_blind:
                        depth2_m = _mm_to_m(float(from_val_mm))
                elif has_from_blind:
                    depth_m = _mm_to_m(float(from_val_mm))
            if from_type == _PRO_EXT_DEPTH_FROM_ALL and end == "blind" and depth_m is None:
                end = "through_all"

            # Determine exact extrusion sign from world geometry extent along frame.zdir
            reversed_flag: bool | None = None
            wext = ext.get("world_extent_along_zdir_mm")
            if (
                isinstance(wext, dict)
                and is_finite_number(wext.get("min_mm"))
                and is_finite_number(wext.get("max_mm"))
            ):
                dmin = float(wext["min_mm"])
                dmax = float(wext["max_mm"])
                if end == "blind" and depth2_m is not None and is_finite_number(to_val_mm):
                    t_mm = float(to_val_mm)
                    f_mm = float(from_val_mm)
                    err_pos = abs(dmax - t_mm) + abs(abs(dmin) - f_mm)
                    err_neg = abs(abs(dmin) - t_mm) + abs(dmax - f_mm)
                    if abs(err_pos - err_neg) > 1e-4:
                        reversed_flag = err_neg < err_pos
                elif end in ("blind", "through_all", "up_to_next", "up_to_surface"):
                    if dmax <= 1e-4 and dmin < -1e-4:
                        reversed_flag = True
                    elif dmin >= -1e-4 and dmax > 1e-4:
                        reversed_flag = False
                    if end == "blind" and depth_m is None and (dmax - dmin) > 1e-4:
                        depth_m = _mm_to_m(dmax - dmin)
                elif end == "mid_plane" and depth_m is None and (dmax - dmin) > 1e-4:
                    depth_m = _mm_to_m(dmax - dmin)
            if reversed_flag is None and end not in ("mid_plane", "through_all_both"):
                if feat.get("std_direction") == -1:
                    reversed_flag = True
                elif feat.get("std_direction") == 1:
                    reversed_flag = False

            if is_surface:
                ext_node: dict[str, Any] = {
                    "id": ext_id,
                    "type": "surface_extrude",
                    "sketch": sk_id,
                    "depth": depth_m if depth_m is not None else 0.01,
                }
            else:
                ext_node = {
                    "id": ext_id,
                    "type": "extrude",
                    "sketch": sk_id,
                    "operation": "cut" if is_cut else "boss",
                    "end": end,
                }
                raw_reg_anchors = sec.get("region_anchors")
                if isinstance(raw_reg_anchors, list) and raw_reg_anchors:
                    conv_anchors: list[dict[str, Any]] = []
                    for ra in raw_reg_anchors:
                        if not isinstance(ra, dict):
                            continue
                        p2_mm = ra.get("point_2d_mm")
                        has_p2 = (
                            isinstance(p2_mm, list)
                            and len(p2_mm) == 2
                            and is_finite_number(p2_mm[0])
                            and is_finite_number(p2_mm[1])
                        )
                        if sv == PROFILE_150_SCHEMA:
                            if not has_p2:
                                continue
                            item: dict[str, Any] = {
                                "interior_point": [
                                    _mm_to_m(float(p2_mm[0])),
                                    _mm_to_m(float(p2_mm[1])),
                                ]
                            }
                            if is_finite_number(ra.get("area_mm2")) and float(ra["area_mm2"]) > 0.0:
                                item["expected_area_m2"] = float(ra["area_mm2"]) * 1e-6
                            excl_raw = ra.get("excluded_regions")
                            if isinstance(excl_raw, list) and excl_raw:
                                excl_pts: list[list[float]] = []
                                for ex in excl_raw:
                                    if not isinstance(ex, dict):
                                        continue
                                    ep2 = ex.get("point_2d_mm")
                                    if (
                                        isinstance(ep2, list)
                                        and len(ep2) == 2
                                        and is_finite_number(ep2[0])
                                        and is_finite_number(ep2[1])
                                    ):
                                        excl_pts.append(
                                            [_mm_to_m(float(ep2[0])), _mm_to_m(float(ep2[1]))]
                                        )
                                if excl_pts:
                                    item["excluded_points"] = excl_pts
                            conv_anchors.append(item)
                            continue
                        item = {}
                        if has_p2:
                            item["point_2d"] = [
                                _mm_to_m(float(p2_mm[0])),
                                _mm_to_m(float(p2_mm[1])),
                            ]
                        p3_mm = ra.get("point_3d_mm")
                        if is_vec3(p3_mm):
                            p3_m = _pt_mm_to_m([float(c) for c in p3_mm])
                            item["point_3d"] = p3_m
                            item["near"] = p3_m
                        if "point_2d" not in item and "point_3d" not in item:
                            continue
                        item["sketch_frame"] = frame
                        if is_finite_number(ra.get("boundary_clearance_mm")):
                            item["boundary_clearance_m"] = _mm_to_m(
                                float(ra["boundary_clearance_mm"])
                            )
                        if is_finite_number(ra.get("area_mm2")):
                            item["area_m2"] = float(ra["area_mm2"]) * 1e-6
                        if is_finite_number(ra.get("outer_perimeter_mm")):
                            item["outer_perimeter_m"] = _mm_to_m(float(ra["outer_perimeter_mm"]))
                        if isinstance(ra.get("outer_edge_count"), int):
                            item["outer_edge_count"] = ra["outer_edge_count"]
                        excl_raw = ra.get("excluded_regions")
                        if isinstance(excl_raw, list) and excl_raw:
                            excl_out: list[dict[str, Any]] = []
                            for ex in excl_raw:
                                if not isinstance(ex, dict):
                                    continue
                                ex_item: dict[str, Any] = {}
                                ep2 = ex.get("point_2d_mm")
                                if (
                                    isinstance(ep2, list)
                                    and len(ep2) == 2
                                    and is_finite_number(ep2[0])
                                    and is_finite_number(ep2[1])
                                ):
                                    ex_item["point_2d"] = [
                                        _mm_to_m(float(ep2[0])),
                                        _mm_to_m(float(ep2[1])),
                                    ]
                                ep3 = ex.get("point_3d_mm")
                                if is_vec3(ep3):
                                    ep3_m = _pt_mm_to_m([float(c) for c in ep3])
                                    ex_item["point_3d"] = ep3_m
                                    ex_item["near"] = ep3_m
                                if "point_2d" not in ex_item and "point_3d" not in ex_item:
                                    continue
                                if is_finite_number(ex.get("boundary_clearance_mm")):
                                    ex_item["boundary_clearance_m"] = _mm_to_m(
                                        float(ex["boundary_clearance_mm"])
                                    )
                                if is_finite_number(ex.get("area_mm2")):
                                    ex_item["area_m2"] = float(ex["area_mm2"]) * 1e-6
                                if is_finite_number(ex.get("perimeter_mm")):
                                    ex_item["perimeter_m"] = _mm_to_m(float(ex["perimeter_mm"]))
                                if isinstance(ex.get("edge_count"), int):
                                    ex_item["edge_count"] = ex["edge_count"]
                                excl_out.append(ex_item)
                            if excl_out:
                                item["excluded_regions"] = excl_out
                        conv_anchors.append(item)
                    if conv_anchors:
                        ext_node["region_anchors"] = conv_anchors
                if end == "up_to_surface" and isinstance(ext.get("depth_to_ref"), dict):
                    up_to_anc = _safe_face_anchor(ext["depth_to_ref"])
                    if up_to_anc is not None:
                        ref_sid = ext["depth_to_ref"].get("surface_id")
                        if not isinstance(ref_sid, int):
                            ref_sid = ext["depth_to_ref"].get("item_id")
                        if (
                            isinstance(ref_sid, int)
                            and ref_sid in datum_plane_surf_ids
                            and up_to_anc.get("anchor_unresolved") is not True
                        ):
                            up_to_anc["is_datum_plane"] = True
                        ext_node["up_to"] = {"face": up_to_anc}
                if end in ("blind", "mid_plane"):
                    if depth_m is None or depth_m <= 0.0:
                        _add_gap(
                            gaps,
                            feat_id=fid,
                            node_id=ext_id,
                            code="MISSING_REQUIRED_FIELD",
                            message=f"Extrude feature {fid} has no positive blind/mid_plane depth.",
                            hint="Check PRO_E_EXT_DEPTH_TO_VALUE on source feature.",
                        )
                        _record_feature(feat, "gap", [sk_id], note="MISSING_REQUIRED_FIELD")
                        continue
                    ext_node["depth"] = depth_m
                    if end == "blind" and depth2_m is not None and depth2_m > 0.0:
                        if sv == PROFILE_150_SCHEMA:
                            ext_node["end2"] = "blind"
                        ext_node["depth2"] = depth2_m
                if sv == PROFILE_150_SCHEMA and is_cut and ext.get("cut_side") == "outside":
                    ext_node["flip_side_to_cut"] = True
                if sv == PROFILE_150_SCHEMA and ext.get("thin") is True:
                    ext_node["thin"] = True
                    ext_node["thin_type"] = {
                        "side_one": "one_direction",
                        "side_two": "opposite_direction",
                        "both": "mid_plane",
                    }.get(str(ext.get("thin_side") or "both"), "mid_plane")
                    if is_finite_number(ext.get("thin_thickness_mm")):
                        ext_node["thin_thickness"] = _mm_to_m(float(ext["thin_thickness_mm"]))
                if reversed_flag is not None and end not in ("mid_plane", "through_all_both"):
                    ext_node["reversed"] = reversed_flag
                draft_deg = ext.get("draft_angle_deg")
                if is_finite_number(draft_deg) and abs(float(draft_deg)) > 1e-9:
                    ext_node["draft_angle"] = math.radians(abs(float(draft_deg)))
                    ext_node["draft_outward"] = float(draft_deg) > 0.0
            if is_ref_expanded:
                ext_node["expanded_from_reference_pattern"] = True
            nodes.append(ext_node)
            emitted_for_feat.append(ext_id)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Revolve ---
        elif isinstance(feat.get("revolve"), dict):
            rev = feat["revolve"]
            sec = feat.get("section")
            if not isinstance(sec, dict) or not isinstance(sec.get("frame"), dict):
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=None,
                    code="MISSING_SKETCH_FRAME",
                    message=f"Revolve feature {fid} lacks section/frame data.",
                    hint="Ensure source revolve section is readable.",
                )
                continue
            frame = _orthonormalize_frame(sec["frame"])
            if frame is None:
                continue
            sk_id = next_id()
            eid_map_r: dict[int, str] = {}
            prof_by_eid_r: dict[str, dict[str, Any]] = {}
            dropped_sys_rev: list[int] = []
            csys_ids_rev: set[int] = set()
            profile, clines = _normalize_section_profile(
                sec,
                feat_id=fid,
                node_id=sk_id,
                gaps=gaps,
                entity_id_map=eid_map_r,
                profile_by_eid=prof_by_eid_r,
                assign_eid=emit_intent,
                dropped_system_axis_out=dropped_sys_rev,
                coord_sys_ids_out=csys_ids_rev,
            )
            if not profile:
                _record_feature(feat, "gap", [], note="EMPTY_SKETCH_PROFILE")
                continue
            # Resolve 2D revolve axis in sketch.frame coordinates
            axis_2d: dict[str, float] | None = None
            rev_axes = (rev.get("feature_axes") or {}).get("datum_axes") or []
            ax_ref = rev.get("revolve_axis_ref")
            ax_src = (
                ax_ref if isinstance(ax_ref, dict) and is_vec3(ax_ref.get("direction")) else None
            )
            if ax_src is None:
                for cand in rev_axes:
                    if (
                        isinstance(cand, dict)
                        and cand.get("geometry_known")
                        and is_vec3(cand.get("origin"))
                        and is_vec3(cand.get("direction"))
                    ):
                        ax_src = {
                            "origin_mm": cand["origin"],
                            "direction": cand["direction"],
                        }
                        break
            has_collinear_cline = False
            if (
                ax_src is not None
                and is_vec3(ax_src.get("origin_mm"))
                and is_vec3(ax_src.get("direction"))
            ):
                o_m = _pt_mm_to_m([float(c) for c in ax_src["origin_mm"]])
                d_m = _normalize_vec([float(c) for c in ax_src["direction"]]) or [0.0, 1.0, 0.0]
                p1_m = o_m
                p2_m = [o_m[i] + 0.05 * d_m[i] for i in range(3)]
                u1 = _project_3d_to_2d(p1_m, frame)
                u2 = _project_3d_to_2d(p2_m, frame)
                if math.hypot(u2[0] - u1[0], u2[1] - u1[1]) > 1e-6:
                    snapped = _match_collinear_centerline(clines, u1, u2)
                    if snapped is not None:
                        axis_2d = snapped
                        has_collinear_cline = True
                    else:
                        axis_2d = {"x1": u1[0], "y1": u1[1], "x2": u2[0], "y2": u2[1]}
            if axis_2d is None and clines:
                axis_2d = clines[0]
                has_collinear_cline = True
            if axis_2d is None:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=None,
                    code="MISSING_REQUIRED_FIELD",
                    message=f"Revolve feature {fid} has no resolvable 2D axis.",
                    hint="Provide a construction centerline or external datum axis.",
                )
                _record_feature(feat, "gap", [], note="MISSING_REQUIRED_FIELD")
                continue

            # Ensure a construction centerline matching axis_2d exists for compatibility
            if not has_collinear_cline:
                synth_cl: dict[str, Any] = {**axis_2d, "kind": "line", "construction": True}
                if emit_intent:
                    synth_cl["eid"] = f"e{len(profile) + 1}"
                profile.append(synth_cl)

            rev_sk_node: dict[str, Any] = {
                "id": sk_id,
                "type": "sketch",
                "ref": _sketch_ref_from_frame(frame),
                "frame": frame,
                "profile": profile,
            }
            _attach_sketch_intent(
                rev_sk_node,
                sec,
                feat_id_val=fid,
                eid_map=eid_map_r,
                prof_by_eid=prof_by_eid_r,
                profile=profile,
                coord_sys_ids=csys_ids_rev,
                dropped_sys=dropped_sys_rev,
            )
            nodes.append(rev_sk_node)
            emitted_for_feat.append(sk_id)

            rev_id = next_id()
            ang_deg = rev.get("angle_to_val_deg")
            ang_rad = (
                math.radians(float(ang_deg))
                if is_finite_number(ang_deg) and float(ang_deg) > 0
                else 2.0 * math.pi
            )
            is_surf_rev = bool(rev.get("is_surface", False))
            if is_surf_rev and sv == "crosscad-ir/1.1":
                rev_node: dict[str, Any] = {
                    "id": rev_id,
                    "type": "surface_revolve",
                    "sketch": sk_id,
                    "axis": axis_2d,
                    "angle": ang_rad,
                }
            elif is_surf_rev:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=rev_id,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message=f"Surface revolve feature {fid} requires schema_version='crosscad-ir/1.1'.",
                    hint="Re-export with schema_version='crosscad-ir/1.1' (Profile 1.1.0).",
                )
                _record_feature(feat, "gap", [sk_id], note="GAP_EXT_PRECONDITION_FAILED")
                continue
            else:
                rev_node = {
                    "id": rev_id,
                    "type": "revolve",
                    "sketch": sk_id,
                    "operation": "cut" if rev.get("is_cut") else "boss",
                    "axis": axis_2d,
                    "angle": ang_rad,
                }
            if is_ref_expanded:
                rev_node["expanded_from_reference_pattern"] = True
            nodes.append(rev_node)
            emitted_for_feat.append(rev_id)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Round -> Fillet ---
        elif isinstance(feat.get("round"), dict):
            rnd = feat["round"]
            grouped_fillets: list[dict[str, Any]] = []
            for s_obj in rnd.get("sets") or []:
                if s_obj.get("is_full_round") is True:
                    raw_surfs = s_obj.get("surfaces") or []
                    if isinstance(raw_surfs, list) and len(raw_surfs) == 3:
                        s_ancs = [_safe_face_anchor(sf) for sf in raw_surfs]
                        if all(a is not None and not a.get("anchor_unresolved") for a in s_ancs):
                            fid_node = next_id()
                            # Creo order: [surface1, surface2, replace_surface]
                            # IR order: [[side1], [center_replace], [side2]]
                            grouped_fillets.append(
                                {
                                    "id": fid_node,
                                    "type": "fillet",
                                    "face_sets": [[s_ancs[0]], [s_ancs[2]], [s_ancs[1]]],
                                }
                            )
                            emitted_for_feat.append(fid_node)
                            continue
                    fid_node = next_id()
                    _add_gap(
                        gaps,
                        feat_id=fid,
                        node_id=fid_node,
                        code="ANCHOR_UNRESOLVED",
                        message=f"Full-round feature {fid} set {s_obj.get('set_index')} lacks 3 resolved faces.",
                        hint="Provide [surface1, surface2, replace_surface] sampled via history Insert Mode.",
                    )
                    continue
                radii = s_obj.get("radii_or_legs_mm") or []
                r_mm = float(radii[0]) if radii and is_finite_number(radii[0]) else None
                if s_obj.get("anchor_unresolved") or s_obj.get("anchor_degraded"):
                    fid_node = next_id()
                    _add_gap(
                        gaps,
                        feat_id=fid,
                        node_id=fid_node,
                        code="ANCHOR_UNRESOLVED",
                        message=f"Round feature {fid} set {s_obj.get('set_index')} has unresolved consumed edge anchors.",
                        hint="Re-sample with history Insert Mode or supply geometric edge anchors.",
                    )
                    continue
                if r_mm is None or r_mm <= 0.0:
                    fid_node = next_id()
                    _add_gap(
                        gaps,
                        feat_id=fid,
                        node_id=fid_node,
                        code="MISSING_REQUIRED_FIELD",
                        message=f"Round feature {fid} set {s_obj.get('set_index')} has no positive radius.",
                        hint="Verify PRO_E_RNDCH_LEG_VALUE on source round feature.",
                    )
                    continue
                raw_edges = _dedup_half_arcs(list(s_obj.get("edges") or []))
                anchors: list[dict[str, Any]] = []
                for e in raw_edges:
                    anc = _safe_edge_anchor(e, is_full_circle=(e.get("geometry") == "circle"))
                    if anc is not None:
                        anchors.append(anc)
                if not anchors:
                    fid_node = next_id()
                    _add_gap(
                        gaps,
                        feat_id=fid,
                        node_id=fid_node,
                        code="ANCHOR_UNRESOLVED",
                        message=f"Round feature {fid} set {s_obj.get('set_index')} yielded zero usable edge anchors.",
                        hint="Re-run export_ir_source with include_history_anchors=true.",
                    )
                    continue
                radius_m = _mm_to_m(r_mm)
                prop_tan = _infer_propagate_tangent(s_obj)
                # BUG-365: merge sets within the same PRO_FEAT_ROUND that share radius and
                # propagation mode so one multi-edge Creo round stays one fillet node.
                merged = False
                for existing in grouped_fillets:
                    if (
                        existing.get("face_sets") is None
                        and existing["propagate_tangent"] is prop_tan
                        and abs(existing["radius"] - radius_m) <= 1e-9
                    ):
                        seen = {_anchor_dedup_key(a) for a in existing["edges"]}
                        for a in anchors:
                            k = _anchor_dedup_key(a)
                            if k not in seen:
                                existing["edges"].append(a)
                                seen.add(k)
                        merged = True
                        break
                if not merged:
                    fid_node = next_id()
                    dedup_anchors: list[dict[str, Any]] = []
                    seen_new: set[tuple[Any, ...]] = set()
                    for a in anchors:
                        k = _anchor_dedup_key(a)
                        if k not in seen_new:
                            dedup_anchors.append(a)
                            seen_new.add(k)
                    grouped_fillets.append(
                        {
                            "id": fid_node,
                            "type": "fillet",
                            "radius": radius_m,
                            "propagate_tangent": prop_tan,
                            "edges": dedup_anchors,
                        }
                    )
                    emitted_for_feat.append(fid_node)
            nodes.extend(grouped_fillets)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Chamfer ---
        elif isinstance(feat.get("chamfer"), dict):
            chm = feat["chamfer"]
            for s_obj in chm.get("sets") or []:
                legs = s_obj.get("radii_or_legs_mm") or []
                d1_mm = float(legs[0]) if legs and is_finite_number(legs[0]) else None
                scheme = s_obj.get("chamfer_scheme_int", -1)
                cid_node = next_id()
                if s_obj.get("anchor_unresolved") or s_obj.get("anchor_degraded"):
                    _add_gap(
                        gaps,
                        feat_id=fid,
                        node_id=cid_node,
                        code="ANCHOR_UNRESOLVED",
                        message=f"Chamfer feature {fid} set {s_obj.get('set_index')} has unresolved consumed edge anchors.",
                        hint="Re-sample with history Insert Mode or supply geometric edge anchors.",
                    )
                    continue
                if d1_mm is None or d1_mm <= 0.0:
                    _add_gap(
                        gaps,
                        feat_id=fid,
                        node_id=cid_node,
                        code="MISSING_REQUIRED_FIELD",
                        message=f"Chamfer feature {fid} set {s_obj.get('set_index')} has no positive distance.",
                        hint="Verify PRO_E_RNDCH_LEG_VALUE on source chamfer feature.",
                    )
                    continue
                raw_edges = _dedup_half_arcs(list(s_obj.get("edges") or []))
                anchors = []
                for e in raw_edges:
                    anc = _safe_edge_anchor(e, is_full_circle=(e.get("geometry") == "circle"))
                    if anc is not None:
                        anchors.append(anc)
                if not anchors:
                    _add_gap(
                        gaps,
                        feat_id=fid,
                        node_id=cid_node,
                        code="ANCHOR_UNRESOLVED",
                        message=f"Chamfer feature {fid} set {s_obj.get('set_index')} yielded zero usable edge anchors.",
                        hint="Re-run export_ir_source with include_history_anchors=true.",
                    )
                    continue
                chm_node: dict[str, Any] = {
                    "id": cid_node,
                    "type": "chamfer",
                    "distance": _mm_to_m(d1_mm),
                    "propagate_tangent": _infer_propagate_tangent(s_obj),
                    "edges": anchors,
                }
                if scheme == _PRO_CHM_D1_X_D2 and len(legs) >= 2 and is_finite_number(legs[1]):
                    chm_node["chamfer_type"] = "distance_distance"
                    chm_node["distance2"] = _mm_to_m(float(legs[1]))
                elif scheme == _PRO_CHM_ANG_X_D and len(legs) >= 2 and is_finite_number(legs[1]):
                    chm_node["chamfer_type"] = "distance_angle"
                    chm_node["angle"] = math.radians(float(legs[1]))
                else:
                    chm_node["chamfer_type"] = "distance_angle"
                    chm_node["angle"] = math.pi / 4.0
                nodes.append(chm_node)
                emitted_for_feat.append(cid_node)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Hole ---
        elif isinstance(feat.get("hole"), dict):
            h = feat["hole"]
            hid_node = next_id()
            diam_mm = h.get("diameter_mm")
            if not is_finite_number(diam_mm) or float(diam_mm) <= 0.0:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=hid_node,
                    code="MISSING_REQUIRED_FIELD",
                    message=f"Hole feature {fid} has no positive diameter.",
                    hint="Verify PRO_E_HLE_HOLEDIAM on source hole.",
                )
                continue
            cyl = h.get("cylinder_surface") or {}
            pface = h.get("primary_face") or {}
            c_orig = cyl.get("origin_mm")
            c_axis = cyl.get("axis")
            f_orig = pface.get("origin_mm") or pface.get("near_mm")
            f_norm = pface.get("normal")

            hole_node: dict[str, Any] = {
                "id": hid_node,
                "type": "hole",
                "diameter": _mm_to_m(float(diam_mm)),
            }
            if h.get("through") is True:
                hole_node["through"] = True
            else:
                d_mm = h.get("depth_mm")
                if not is_finite_number(d_mm) or float(d_mm) <= 0.0:
                    hole_node["through"] = True
                else:
                    hole_node["depth"] = _mm_to_m(float(d_mm))

            # Prefer canonical datum+offset+center when primary face aligns with front/top/right
            placed = False
            if is_vec3(c_orig) and is_vec3(f_orig) and is_vec3(f_norm):
                datum, _sign = _match_canonical_datum([float(c) for c in f_norm])
                f_om = _pt_mm_to_m([float(c) for c in f_orig])
                c_om = _pt_mm_to_m([float(c) for c in c_orig])
                f_nm = _normalize_vec([float(c) for c in f_norm]) or [0.0, 0.0, 1.0]
                ax_m = _normalize_vec([float(c) for c in c_axis]) if is_vec3(c_axis) else f_nm
                # Intersect cylinder axis line with primary plane
                denom = vec_dot(ax_m, f_nm)
                if abs(denom) > 1e-6:
                    t = vec_dot([f_om[i] - c_om[i] for i in range(3)], f_nm) / denom
                    entry = [c_om[i] + t * ax_m[i] for i in range(3)]
                else:
                    entry = c_om
                if datum == "front":
                    hole_node["on"] = {"datum": "front", "offset": f_om[2]}
                    hole_node["center"] = [entry[0], entry[1]]
                    placed = True
                elif datum == "top":
                    hole_node["on"] = {"datum": "top", "offset": f_om[1]}
                    hole_node["center"] = [entry[0], entry[2]]
                    placed = True
                elif datum == "right":
                    hole_node["on"] = {"datum": "right", "offset": f_om[0]}
                    hole_node["center"] = [entry[2], entry[1]]
                    placed = True
                else:
                    hole_node["point"] = entry
                    hole_node["axis"] = f_nm
                    placed = True
            elif is_vec3(c_orig) and is_vec3(c_axis):
                hole_node["point"] = _pt_mm_to_m([float(c) for c in c_orig])
                hole_node["axis"] = _normalize_vec([float(c) for c in c_axis]) or [0.0, 0.0, 1.0]
                placed = True

            if not placed:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=hid_node,
                    code="ANCHOR_UNRESOLVED",
                    message=f"Hole feature {fid} lacks readable axis/placement face geometry.",
                    hint="Ensure hole cylinder surface and primary placement plane are exported.",
                )
                continue
            if h.get("has_counterbore") is True:
                hole_node["counterbore"] = {
                    "diameter": _mm_to_m(float(h.get("cbore_diameter_mm", 0.0))),
                    "depth": _mm_to_m(float(h.get("cbore_depth_mm", 0.0))),
                }
            if h.get("has_countersink") is True:
                hole_node["countersink"] = {
                    "diameter": _mm_to_m(float(h.get("csink_diameter_mm", 0.0))),
                    "angle": math.radians(float(h.get("csink_angle_deg", 90.0))),
                }
            if is_ref_expanded:
                hole_node["expanded_from_reference_pattern"] = True
            nodes.append(hole_node)
            emitted_for_feat.append(hid_node)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Shell ---
        elif isinstance(feat.get("shell"), dict):
            sh = feat["shell"]
            sid_node = next_id()
            thick_mm = sh.get("thickness_mm")
            if not is_finite_number(thick_mm) or float(thick_mm) <= 0.0:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=sid_node,
                    code="MISSING_REQUIRED_FIELD",
                    message=f"Shell feature {fid} has no positive thickness.",
                    hint="Verify PRO_E_SHELL_THICK on source shell.",
                )
                continue
            if sh.get("anchor_degraded") is True:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=sid_node,
                    code="ANCHOR_UNRESOLVED",
                    message=f"Shell feature {fid} has unresolved removed-face anchors.",
                    hint="Re-run export_ir_source with include_history_anchors=true.",
                )
                continue
            rm_faces: list[dict[str, Any]] = []
            for rf in sh.get("remove_faces") or []:
                anc = _safe_face_anchor(rf)
                if anc is not None:
                    rm_faces.append(anc)
            nodes.append(
                {
                    "id": sid_node,
                    "type": "shell",
                    "thickness": _mm_to_m(float(thick_mm)),
                    "outward": (
                        sh.get("flip") == -1
                        if sh.get("flip") is not None
                        else bool(sh.get("outward", False))
                    ),
                    "remove_faces": rm_faces,
                }
            )
            emitted_for_feat.append(sid_node)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Sheetmetal Planar First Wall -> sheet_metal (FEAT-231 reverse export) ---
        elif (
            ftype_name in ("PRO_FEAT_FIRST_WALL", "PRO_FEAT_WALL")
            or (
                ftype_name == "PRO_FEAT_DATUM_SURF"
                and not feat.get("revolve")
                and not feat.get("extrude")
                and is_finite_number(raw.get("sheetmetal_thickness_mm"))
                and float(raw["sheetmetal_thickness_mm"]) > 0.0
                and not sheet_metal_emitted
            )
        ) and isinstance(feat.get("section"), dict):
            sec = feat["section"]
            thick_mm = raw.get("sheetmetal_thickness_mm")
            frame = _orthonormalize_frame(sec.get("frame") or {})
            if frame is None or not is_finite_number(thick_mm) or float(thick_mm) <= 0.0:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=None,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message=f"Sheetmetal wall feature {fid} lacks valid frame or SMT_THICKNESS.",
                    hint="Ensure SMT_THICKNESS parameter and planar wall section are readable.",
                )
                continue
            sk_id = next_id()
            eid_map_sm: dict[int, str] = {}
            prof_by_eid_sm: dict[str, dict[str, Any]] = {}
            dropped_sys_sm: list[int] = []
            csys_ids_sm: set[int] = set()
            profile, _ = _normalize_section_profile(
                sec,
                feat_id=fid,
                node_id=sk_id,
                gaps=gaps,
                entity_id_map=eid_map_sm,
                profile_by_eid=prof_by_eid_sm,
                assign_eid=emit_intent,
                dropped_system_axis_out=dropped_sys_sm,
                coord_sys_ids_out=csys_ids_sm,
            )
            if not profile:
                _record_feature(feat, "gap", [], note="EMPTY_SKETCH_PROFILE")
                continue
            sm_sk: dict[str, Any] = {
                "id": sk_id,
                "type": "sketch",
                "ref": _sketch_ref_from_frame(frame),
                "frame": frame,
                "profile": profile,
            }
            _attach_sketch_intent(
                sm_sk,
                sec,
                feat_id_val=fid,
                eid_map=eid_map_sm,
                prof_by_eid=prof_by_eid_sm,
                profile=profile,
                coord_sys_ids=csys_ids_sm,
                dropped_sys=dropped_sys_sm,
            )
            nodes.append(sm_sk)
            emitted_for_feat.append(sk_id)
            sm_id = next_id()
            nodes.append(
                {
                    "id": sm_id,
                    "type": "sheet_metal",
                    "sketch": sk_id,
                    "thickness": _mm_to_m(float(thick_mm)),
                }
            )
            sheet_metal_emitted = True
            emitted_for_feat.append(sm_id)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Planar Fill Surface -> surface_fill / surface_planar (FEAT-233 reverse export) ---
        elif (
            ftype_name == "PRO_FEAT_FILL"
            or (
                ftype_name == "PRO_FEAT_DATUM_SURF"
                and not feat.get("revolve")
                and not feat.get("extrude")
                and raw.get("sheetmetal_thickness_mm") is None
            )
        ) and isinstance(feat.get("section"), dict):
            sec = feat["section"]
            frame = _orthonormalize_frame(sec.get("frame") or {})
            if frame is None:
                continue
            sk_id = next_id()
            eid_map_sf: dict[int, str] = {}
            prof_by_eid_sf: dict[str, dict[str, Any]] = {}
            dropped_sys_sf: list[int] = []
            csys_ids_sf: set[int] = set()
            profile, _ = _normalize_section_profile(
                sec,
                feat_id=fid,
                node_id=sk_id,
                gaps=gaps,
                entity_id_map=eid_map_sf,
                profile_by_eid=prof_by_eid_sf,
                assign_eid=emit_intent,
                dropped_system_axis_out=dropped_sys_sf,
                coord_sys_ids_out=csys_ids_sf,
            )
            if not profile:
                _record_feature(feat, "gap", [], note="EMPTY_SKETCH_PROFILE")
                continue
            sf_sk: dict[str, Any] = {
                "id": sk_id,
                "type": "sketch",
                "ref": _sketch_ref_from_frame(frame),
                "frame": frame,
                "profile": profile,
            }
            _attach_sketch_intent(
                sf_sk,
                sec,
                feat_id_val=fid,
                eid_map=eid_map_sf,
                prof_by_eid=prof_by_eid_sf,
                profile=profile,
                coord_sys_ids=csys_ids_sf,
                dropped_sys=dropped_sys_sf,
            )
            nodes.append(sf_sk)
            emitted_for_feat.append(sk_id)
            sf_id = next_id()
            if sv == "crosscad-ir/1.1":
                nodes.append({"id": sf_id, "type": "surface_fill", "boundaries": [sk_id]})
            else:
                nodes.append({"id": sf_id, "type": "surface_planar", "sketch": sk_id})
            emitted_for_feat.append(sf_id)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Mirror (forward-compatible Stage 2 export) ---
        elif isinstance(feat.get("mirror"), dict):
            mir = feat["mirror"]
            mplane = mir.get("plane")
            mid_node = next_id()
            plane_ref: dict[str, Any] | None = None
            if isinstance(mplane, dict):
                if isinstance(mplane.get("datum"), str):
                    plane_ref = {"datum": mplane["datum"]}
                    if is_finite_number(mplane.get("offset")):
                        plane_ref["offset"] = float(mplane["offset"])
                elif is_vec3(mplane.get("normal")):
                    datum, _sgn = _match_canonical_datum([float(c) for c in mplane["normal"]])
                    if datum is not None:
                        orig_mm = (
                            mplane.get("origin_mm") or mplane.get("near_mm") or [0.0, 0.0, 0.0]
                        )
                        orig_m = _pt_mm_to_m([float(c) for c in orig_mm])
                        offset_m = vec_dot(orig_m, _DATUM_NORMALS[datum])
                        plane_ref = {"datum": datum}
                        if abs(offset_m) > 1e-9:
                            plane_ref["offset"] = offset_m
            if plane_ref is None:
                _add_gap(
                    gaps,
                    feat_id=fid,
                    node_id=mid_node,
                    code="MISSING_REQUIRED_FIELD",
                    message=f"Mirror feature {fid} lacks a canonical mirror datum plane.",
                    hint="Export mirror.plane with canonical normal/datum.",
                )
                _record_feature(feat, "gap", [], note="MISSING_REQUIRED_FIELD")
                continue
            mir_node: dict[str, Any] = {
                "id": mid_node,
                "type": "mirror",
                "plane": plane_ref,
                "bodies": list(mir.get("bodies") or [0]),
            }
            nodes.append(mir_node)
            emitted_for_feat.append(mid_node)
            feat_to_nodes[fid] = emitted_for_feat

        # --- Unsupported feature types (fail-closed GAP, never silently dropped) ---
        else:
            creo_ext.setdefault("unmapped_features", []).append(
                {"feat_id": fid, "feat_name": fname, "feat_type_name": ftype_name}
            )
            _add_gap(
                gaps,
                feat_id=fid,
                node_id=None,
                code="GAP_UNSUPPORTED_NODE_V1",
                message=f"Creo feature '{fname}' (id={fid}, type={ftype_name}) is not mapped in C4 v1.",
                hint="Inspect extensions.creo.unmapped_features and approximate or model manually.",
            )
            _record_feature(feat, "gap", [], note="GAP_UNSUPPORTED_NODE_V1")
            continue

        # Emit pattern node if this feature is a pattern leader
        if feat.get("is_pattern_leader") is True and emitted_for_feat:
            leader_node = emitted_for_feat[-1]
            pnodes, p_approx = _normalize_pattern_node(
                feat,
                leader_node,
                next_id=next_id,
                gaps=gaps,
                warnings=warnings,
                creo_ext=creo_ext,
                allow_approximated=allow_approximated,
            )
            if p_approx:
                used_approximated = True
            for pn in pnodes:
                nodes.append(pn)
                emitted_for_feat.append(pn["id"])
            feat_to_nodes[fid] = emitted_for_feat
        _record_feature(feat, "mapped" if emitted_for_feat else "gap", emitted_for_feat)

    graph: dict[str, Any] = {
        "schema_version": sv,
        "profile_version": default_profile_version(sv),
        "source_cad": "creo",
        "extrude_direction_basis": "sketch_frame",
        "units": "meters",
        "require_sketch_frame": True,
        "nodes": nodes,
    }
    if used_approximated:
        graph["status"] = "approximated"
    if creo_ext or omitted:
        ext_payload = dict(creo_ext)
        if omitted:
            ext_payload["omitted_features"] = omitted
        graph["extensions"] = {"creo": ext_payload}
    _finalize_exported_extensions(graph)
    if sv in (PROFILE_120_SCHEMA, PROFILE_150_SCHEMA):
        graph = _positive_zeros(graph)
    part_source_roots: list[str] = []
    # Positive pattern direction is the default. Negative directions remain
    # explicit and are rejected by strict verification until standardized.
    for node in graph["nodes"]:
        if node.get("type") == "linear_pattern" and node.get("flip") is False:
            del node["flip"]
    part_exported_roots: list[str] = []
    part_gap_roots: list[str] = []
    for fm_idx, fm in enumerate(feature_map):
        role = fm.get("role")
        if role in ("suppressed", "pattern_member", "inlined_datum"):
            continue
        rid = f"feat_{fm['source_id']}" if fm.get("source_id") is not None else f"feat_idx_{fm_idx}"
        part_source_roots.append(rid)
        if role == "mapped":
            part_exported_roots.append(rid)
        elif role == "gap":
            part_gap_roots.append(rid)
    part_verify = _self_check_exported_graph(
        graph,
        gaps,
        source_summary={
            "source_roots": part_source_roots,
            "exported_roots": part_exported_roots,
            "accounted_gap_roots": part_gap_roots,
        },
    )

    return ExportedCrossCAD(
        graph=graph,
        baseline=baseline,
        gaps=gaps,
        warnings=warnings,
        omitted_features=omitted,
        feat_id_to_node_ids=feat_to_nodes,
        approximated=used_approximated,
        source_sha256=source_sha256,
        feature_map=feature_map,
        intent_accounting=intent_accounting,
        export_verification=part_verify,
    )
