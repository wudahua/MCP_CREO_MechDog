"""Deterministic SW Feature Graph IR -> Creo native operations compiler (MIT).

Fail-closed by design: validates the entire graph and collects every profile
error and every compile-time GAP in a single pass before raising. Zero Creo
calls are performed on any rejection.
"""

from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

from creo_mechdog.crosscad.profile import (
    NEW_SURFACES,
    PROFILE_130_SCHEMA,
    PROFILE_150_SCHEMA,
    SURFACE_PRODUCERS,
    infer_datum_frame,
    load_mapping_matrix,
    normalize_legacy_back_face,
    validate_profile,
)
from creo_mechdog.crosscad.refs_map import (
    CANONICAL_AXIS_VEC,
    DATUM_ORTHO_AXES,
    DATUM_TO_NORMAL_AXIS,
    DATUM_TO_NORMAL_VEC,
    WORLD_AXIS_TO_DATUMS,
    datum_pair_to_axis_refs,
    edge_anchor_to_ref,
    frame_to_analytic_plane,
    make_unique_label,
    normal_to_analytic_plane,
    surface_anchor_to_ref,
    sw_datum_to_analytic_plane,
)
from creo_mechdog.crosscad.sheetmetal_map import SHEET_NODES, TEMPLATE, SheetGap, lower_sheet
from creo_mechdog.crosscad.sketch_map import (
    PHASE8_ROLLBACK_TOL_MM,
    aggregate_design_intent_metrics,
    map_sketch_intent,
    map_sketch_profile,
)
from creo_mechdog.crosscad.surface_exchange import (
    SURFACE_NODES,
    SurfaceGap,
    _coplanar_sketch_3d,
    checked_knit_tolerance_mm,
    lower_surface,
    resolve_trim_target_sheet_id,
)
from creo_mechdog.crosscad.units import (
    is_finite_number,
    is_positive_number,
    is_vec3,
    m_to_mm,
    normalize_vec3,
    pt2_m_to_mm,
    pt3_m_to_mm,
    rad_to_deg,
    vec_cross,
    vec_dot,
    vec_norm,
)
from creo_mechdog.ir_compiler import (
    IRValidationError,
    _attach_node_ids,
    _validation_error_issues,
)
from creo_mechdog.schema import normalized_entities, validate_operations
from creo_mechdog.static_preflight import run_static_preflight
from creo_mechdog.validation_errors import PreflightError

_CORE_COMPILED_NODES = frozenset(
    {
        *SHEET_NODES,
        *SURFACE_NODES,
        "sketch",
        "extrude",
        "revolve",
        "fillet",
        "chamfer",
        "hole",
        "shell",
        "mirror",
        "mirror_body",
        "linear_pattern",
        "circular_pattern",
        "surface_cut",
        "var_fillet",
        "rib",
        "draft",
        "box",
        "surface_extrude",
        "surface_planar",
        "knit_surface",
        "thicken",
        "combine",
        "move_copy_body",
        "loft",
        "sweep",
        "helix",
        "curve_pattern",
        "cosmetic_thread",
        "base_brep",
    }
)


def detect_skeleton_ir(graph: Any) -> dict[str, Any] | None:
    """Heuristically detect non-executable feature-skeleton IR exports (Q-04 / BUG-371)."""
    if not isinstance(graph, dict):
        return None
    nodes = graph.get("nodes")
    if not isinstance(nodes, list):
        return None
    dict_nodes = [n for n in nodes if isinstance(n, dict)]
    if not dict_nodes:
        return None
    skeleton_nodes = sum(
        1
        for n in dict_nodes
        if "ir_category" in n and "params" in n and not isinstance(n.get("type"), str)
    )
    if skeleton_nodes * 2 <= len(dict_nodes):
        return None
    raw_units = graph.get("units")
    missing_units = raw_units is None or (isinstance(raw_units, str) and not raw_units.strip())
    return {
        "suspected_skeleton_ir": True,
        "skeleton_ir_stats": {
            "node_count": len(dict_nodes),
            "skeleton_node_count": skeleton_nodes,
            "missing_units": missing_units,
        },
        "hint": (
            "Suspected non-executable IR skeleton file: majority of nodes contain "
            "'ir_category' + 'params' without flat 'type' or sketch geometry"
            + (" and top-level 'units' is missing" if missing_units else "")
            + ". Complete 2D/3D sketch geometry, frames, and flat node types at the "
            "source CAD side and export a standard 'crosscad-ir/1.0' or 'crosscad-ir/1.1' "
            "(units='meters') Feature Graph before calling creo_execute_ir."
        ),
    }


class CrossCADCompilationError(IRValidationError):
    """Structured offline compilation/GAP rejection (guaranteed zero Creo calls)."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "CROSSCAD_COMPILATION_REJECTED",
        node_id: str | None = None,
        errors: list[dict[str, Any]] | None = None,
        gaps: list[dict[str, Any]] | None = None,
        compatibility: list[dict[str, Any]] | None = None,
        warnings: list[dict[str, Any]] | None = None,
        suspected_skeleton_ir: bool = False,
        hint: str | None = None,
        skeleton_ir_stats: dict[str, Any] | None = None,
    ) -> None:
        self.gaps = list(gaps or [])
        self.compatibility = list(compatibility or [])
        self.warnings = list(warnings or [])
        self.suspected_skeleton_ir = bool(suspected_skeleton_ir)
        self.hint = hint
        self.skeleton_ir_stats = skeleton_ir_stats
        super().__init__(
            message,
            code=code,
            node_id=node_id,
            errors=list(errors or []),
        )
        self.payload = {
            "status": "rejected",
            "error_code": code,
            "node_id": node_id,
            "message": message,
            "errors": self.errors,
            "gaps": self.gaps,
            "compatibility": self.compatibility,
            "warnings": self.warnings,
            "native_called": False,
        }
        if self.suspected_skeleton_ir:
            self.payload["suspected_skeleton_ir"] = True
            if hint:
                self.payload["hint"] = hint
            if skeleton_ir_stats is not None:
                self.payload["skeleton_ir_stats"] = skeleton_ir_stats
        # Re-seed exception text with the full structured payload.
        ValueError.__init__(self, json.dumps(self.payload, ensure_ascii=False))


@dataclass(frozen=True)
class CompiledCrossCAD:
    """Validated Creo native plan compiled from a SW Feature Graph IR."""

    schema_version: str
    profile_version: str
    units: str
    model_type: str
    model_name: str | None
    operations: list[dict[str, Any]]
    raw_operations: list[dict[str, Any]]
    node_to_labels: dict[str, list[str]]
    compatibility: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    source_status: str | None = None
    sketch_intent_metas: list[dict[str, Any]] = field(default_factory=list)
    design_intent_metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def template_name(self) -> str | None:
        return TEMPLATE if self.model_type == "sheetmetal" else None

    @property
    def stages(self) -> list[list[dict[str, Any]]]:
        """Creo 10 needs a saved bend sketch before the bend job."""
        if self.raw_operations and self.raw_operations[-1]["op"] == "sheetmetal_bend":
            return [self.raw_operations[:-1], self.raw_operations[-1:]]
        return [self.raw_operations]


def _add_gap(
    gaps: list[dict[str, Any]],
    *,
    node_id: str,
    node_type: str,
    code: str,
    message: str,
    hint: str,
) -> None:
    gaps.append(
        {
            "node_id": node_id,
            "node_type": node_type,
            "code": code,
            "reason_code": code,
            "message": message,
            "hint": hint,
        }
    )


def _thin_side_map(thin_type: str | None) -> tuple[str | None, str | None]:
    if thin_type in (None, "one_direction"):
        return "side_one", None
    if thin_type == "opposite_direction":
        return "side_two", None
    if thin_type == "mid_plane":
        return "both", None
    return None, "thin_type='two_direction' is not supported by single-thickness Creo thin walls."


def _compile_edge_refs(
    node: dict[str, Any],
    *,
    node_id: str,
    node_type: str,
    gaps: list[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    if node.get("select_all_edges") is True:
        return [{"edge_filter": {"kind": "edge_filter", "curve_type": "any"}}]
    if node.get("edge_indices") is not None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type=node_type,
            code="GAP_NON_PORTABLE_INDEX_SELECTOR",
            message=f"{node_type}.edge_indices is kernel-dependent and not portable to Creo.",
            hint="Re-export with geometric edge anchors (edges[].near) instead of edge_indices.",
        )
        return None
    if node.get("edge_conditions") is not None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type=node_type,
            code="GAP_UNSUPPORTED_SUBMODE",
            message=f"{node_type}.edge_conditions is not lowered in M1 deterministic compiler.",
            hint="Replace edge_conditions with explicit edges[].near geometric anchors.",
        )
        return None
    edges = node.get("edges")
    if isinstance(edges, list) and edges:
        refs: list[dict[str, Any]] = []
        for idx, edge in enumerate(edges):
            if not isinstance(edge, dict):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=node_type,
                    code="ANCHOR_UNRESOLVED",
                    message=f"{node_type}.edges[{idx}] must be an anchor object.",
                    hint="Re-sample the edge anchor on the source model.",
                )
                continue
            has_near = is_vec3(edge.get("near"))
            has_circle = is_vec3(edge.get("center")) or is_vec3(edge.get("center_mm"))
            if not has_near and not has_circle:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=node_type,
                    code="ANCHOR_UNRESOLVED",
                    message=(
                        f"{node_type}.edges[{idx}] is missing a valid 3D 'near' coordinate "
                        "or circle selector ('center'/'center_mm')."
                    ),
                    hint="Re-sample the edge anchor on the source model.",
                )
                continue
            refs.append(edge_anchor_to_ref(edge))
        return refs if refs else None
    _add_gap(
        gaps,
        node_id=node_id,
        node_type=node_type,
        code="GAP_UNSUPPORTED_SUBMODE",
        message=f"{node_type} specifies no compilable edge selector.",
        hint="Provide edges[].near or select_all_edges=true.",
    )
    return None


def _emit_datum_plane(
    datum: str,
    offset_m: float,
    node_id: str,
    used_labels: set[str],
    ops: list[dict[str, Any]],
    op_nodes: list[str],
    produced: list[str],
) -> dict[str, Any]:
    if abs(offset_m) <= 1e-12:
        return {"kind": "datum_plane", "axis": DATUM_TO_NORMAL_AXIS[datum]}
    dp_label = make_unique_label(node_id, "_pl", used_labels)
    ops.append(
        {
            "op": "datum_plane",
            "label": dp_label,
            "reference": {"kind": "datum_plane", "axis": DATUM_TO_NORMAL_AXIS[datum]},
            "offset": m_to_mm(offset_m),
        }
    )
    op_nodes.append(node_id)
    produced.append(dp_label)
    return {"kind": "datum_feature", "label": dp_label}


def _emit_datum_axis(
    datums: list[str],
    node_id: str,
    used_labels: set[str],
    ops: list[dict[str, Any]],
    op_nodes: list[str],
    produced: list[str],
) -> str:
    ax_label = make_unique_label(node_id, "_ax", used_labels)
    ops.append(
        {
            "op": "datum_axis",
            "label": ax_label,
            "references": datum_pair_to_axis_refs(datums),
        }
    )
    op_nodes.append(node_id)
    produced.append(ax_label)
    return ax_label


_LOFT_GAP_CODE = "GAP_EXT_PRECONDITION_FAILED"
_SWEEP_GAP_CODE = "GAP_EXT_PRECONDITION_FAILED"


def _close_revolve_axis_contours(
    operations: list[dict[str, Any]], warnings: list[dict[str, Any]]
) -> None:
    """Auto-close non-thin revolve contours whose 2 dangling endpoints lie on revolve.axis."""
    sketches = {
        op.get("label"): op
        for op in operations
        if isinstance(op, dict) and op.get("op") == "sketch" and isinstance(op.get("label"), str)
    }

    def _endpoints_of(ent: dict[str, Any]) -> tuple[list[float], list[float]] | None:
        etype = ent.get("type")
        if etype in ("line", "arc"):
            s, e = ent.get("start"), ent.get("end")
            if isinstance(s, list) and len(s) == 2 and isinstance(e, list) and len(e) == 2:
                return [float(s[0]), float(s[1])], [float(e[0]), float(e[1])]
            if etype == "arc":
                tp = ent.get("three_points")
                if isinstance(tp, list) and len(tp) == 3:
                    p0, p2 = tp[0], tp[2]
                    if (
                        isinstance(p0, list)
                        and len(p0) == 2
                        and isinstance(p2, list)
                        and len(p2) == 2
                    ):
                        return [float(p0[0]), float(p0[1])], [float(p2[0]), float(p2[1])]
        return None

    for op in operations:
        if not isinstance(op, dict) or op.get("op") != "revolve":
            continue
        if op.get("thin") is not None:
            continue
        axis = op.get("axis")
        if not isinstance(axis, dict) or axis.get("kind") != "sketch_points":
            continue
        ax_s, ax_e = axis.get("start_mm"), axis.get("end_mm")
        if not (
            isinstance(ax_s, list) and len(ax_s) == 2 and isinstance(ax_e, list) and len(ax_e) == 2
        ):
            continue
        dx = float(ax_e[0]) - float(ax_s[0])
        dy = float(ax_e[1]) - float(ax_s[1])
        ax_len = math.hypot(dx, dy)
        if ax_len <= 1e-9:
            continue
        sketch_op = sketches.get(op.get("sketch"))
        if not isinstance(sketch_op, dict):
            continue
        entities = sketch_op.get("entities")
        if not isinstance(entities, list) or not entities:
            continue

        skip = False
        active_pts: list[list[float]] = []
        for ent in entities:
            if not isinstance(ent, dict):
                continue
            if ent.get("construction") is True or ent.get("type") == "centerline":
                continue
            etype = ent.get("type")
            if etype in ("circle", "rectangle", "ellipse", "polygon", "rounded_rectangle", "slot"):
                skip = True
                break
            ep = _endpoints_of(ent)
            if ep is None:
                skip = True
                break
            active_pts.extend(ep)
        if skip or not active_pts:
            continue

        clusters: list[tuple[list[float], int]] = []
        for pt in active_pts:
            matched = False
            for idx, (rep, cnt) in enumerate(clusters):
                if math.hypot(pt[0] - rep[0], pt[1] - rep[1]) <= 1e-3:
                    clusters[idx] = (rep, cnt + 1)
                    matched = True
                    break
            if not matched:
                clusters.append((pt, 1))

        odd = [(rep, cnt) for rep, cnt in clusters if cnt % 2 == 1]
        if len(odd) != 2 or odd[0][1] != 1 or odd[1][1] != 1:
            continue
        p1, p2 = odd[0][0], odd[1][0]
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-3:
            continue
        d1 = abs(dx * (p1[1] - float(ax_s[1])) - dy * (p1[0] - float(ax_s[0]))) / ax_len
        d2 = abs(dx * (p2[1] - float(ax_s[1])) - dy * (p2[0] - float(ax_s[0]))) / ax_len
        if d1 > 1e-3 or d2 > 1e-3:
            continue

        names = {e.get("name") for e in entities if isinstance(e, dict)}
        cname = "rev_axis_close"
        suffix = 1
        while cname in names:
            suffix += 1
            cname = f"rev_axis_close{suffix}"
        entities.append({"type": "line", "name": cname, "start": list(p1), "end": list(p2)})
        warnings.append(
            {
                "node_id": op.get("label"),
                "code": "REVOLVE_AXIS_CLOSURE_ADDED",
                "message": (
                    "Auto-closed open revolve sketch contour along the revolve axis "
                    f"between [{p1[0]:.4g}, {p1[1]:.4g}] and [{p2[0]:.4g}, {p2[1]:.4g}] mm."
                ),
            }
        )


def _inject_revolve_centerlines(operations: list[dict[str, Any]]) -> None:
    """FEAT-237: mirror each sketch_points revolve axis into its sketch as a centerline.

    The native executor reuses an existing collinear centerline instead of inserting the axis
    into an already solved sketch; insertion re-solves the sketch and moved real AyakXYZ n13
    entities by 0.0225 mm (refused by REVOLVE_SKETCH_POINTS_DISTORTED). Sketches that already
    carry a centerline are left untouched (the native path checks collinearity itself).
    """
    sketches = {
        op.get("label"): op
        for op in operations
        if isinstance(op, dict) and op.get("op") == "sketch" and isinstance(op.get("label"), str)
    }
    for op in operations:
        if not isinstance(op, dict) or op.get("op") != "revolve":
            continue
        axis = op.get("axis")
        if not isinstance(axis, dict) or axis.get("kind") != "sketch_points":
            continue
        start, end = axis.get("start_mm"), axis.get("end_mm")
        if not (
            isinstance(start, list) and len(start) == 2 and isinstance(end, list) and len(end) == 2
        ):
            continue
        sketch_op = sketches.get(op.get("sketch"))
        if not isinstance(sketch_op, dict):
            continue
        entities = sketch_op.get("entities")
        if not isinstance(entities, list):
            continue
        if any(isinstance(e, dict) and e.get("type") == "centerline" for e in entities):
            continue

        # BUG-362: if the sketch already has a collinear construction line with
        # matching endpoints (either orientation), promote it to centerline in-place
        # instead of leaving an overlapping construction line underneath.
        def _pt_close(p1: Any, p2: Any, tol: float = 1e-4) -> bool:
            return (
                isinstance(p1, list)
                and len(p1) == 2
                and isinstance(p2, list)
                and len(p2) == 2
                and abs(float(p1[0]) - float(p2[0])) <= tol
                and abs(float(p1[1]) - float(p2[1])) <= tol
            )

        promoted = False
        for ent in entities:
            if (
                isinstance(ent, dict)
                and ent.get("type") == "line"
                and ent.get("construction") is True
            ):
                es, ee = ent.get("start"), ent.get("end")
                if (_pt_close(es, start) and _pt_close(ee, end)) or (
                    _pt_close(es, end) and _pt_close(ee, start)
                ):
                    ent["type"] = "centerline"
                    ent.pop("construction", None)
                    promoted = True
                    break
        if promoted:
            continue
        names = {e.get("name") for e in entities if isinstance(e, dict)}
        name = "rev_centerline"
        suffix = 1
        while name in names:
            suffix += 1
            name = f"rev_centerline{suffix}"
        entities.append(
            {"type": "centerline", "name": name, "start": list(start), "end": list(end)}
        )


def _sketch_local_frame_mm(
    sk_node: dict[str, Any],
) -> tuple[list[float], list[float], list[float]] | None:
    frame = sk_node.get("frame")
    if not isinstance(frame, dict) and isinstance(sk_node.get("ref"), dict):
        frame = sk_node["ref"].get("frame")
    if not isinstance(frame, dict):
        return None
    origin, xdir, ydir = frame.get("origin"), frame.get("xdir"), frame.get("ydir")
    if not (is_vec3(origin) and is_vec3(xdir) and is_vec3(ydir)):
        return None
    try:
        xu = normalize_vec3(xdir)
        yu = normalize_vec3(ydir)
    except ValueError:
        return None
    return pt3_m_to_mm(origin), xu, yu


def _translate_entity_2d(ent: dict[str, Any], dx_mm: float, dy_mm: float) -> dict[str, Any]:
    e = copy.deepcopy(ent)
    kind = e.get("type")

    def shift(pt: Any) -> Any:
        return (
            [float(pt[0]) + dx_mm, float(pt[1]) + dy_mm]
            if isinstance(pt, list) and len(pt) >= 2
            else pt
        )

    for key in ("start", "end", "center", "min", "max"):
        if key in e:
            e[key] = shift(e[key])
    for key in ("three_points", "points", "control_points"):
        if isinstance(e.get(key), list):
            e[key] = [shift(p) for p in e[key]]
    if kind == "polyline" and isinstance(e.get("points"), list):
        e["points"] = [shift(p) for p in e["points"]]
    return e


def _sweep_profile_entities(
    entities: list[dict[str, Any]], dx_mm: float, dy_mm: float
) -> list[dict[str, Any]] | None:
    out: list[dict[str, Any]] = []
    for idx, ent in enumerate(entities):
        etype = ent.get("type")
        if etype == "rectangle":
            x0, y0 = float(ent["min"][0]) + dx_mm, float(ent["min"][1]) + dy_mm
            x1, y1 = float(ent["max"][0]) + dx_mm, float(ent["max"][1]) + dy_mm
            corners = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
            for k in range(4):
                out.append(
                    {
                        "type": "line",
                        "name": f"{ent.get('name', 'r')}_l{k + 1}",
                        "start": corners[k],
                        "end": corners[(k + 1) % 4],
                    }
                )
            continue
        if etype not in ("line", "circle", "arc", "slot", "spline", "b_spline", "polyline"):
            return None
        shifted = _translate_entity_2d(ent, dx_mm, dy_mm)
        shifted.pop("construction", None)
        shifted["name"] = f"p{idx + 1}_{shifted.get('name', 'e')}"
        out.append(shifted)
    return out


def _circumcircle_local(
    p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]
) -> tuple[float, float] | None:
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) <= 1e-12:
        return None
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return ux, uy


def _path_chain_info(
    path_sk: dict[str, Any],
) -> dict[str, Any] | None:
    """Extract ordered 3D world-mm path polyline, start point, and unit start tangent.

    Only simple line / arc / arc_3point chains in the path sketch's own frame are
    admitted; returns None for unsupported, disconnected, branched, or closed paths.
    """
    frame = path_sk.get("frame")
    if not isinstance(frame, dict) and isinstance(path_sk.get("ref"), dict):
        frame = path_sk["ref"].get("frame")
    if not isinstance(frame, dict):
        return None
    origin = frame.get("origin")
    xdir, ydir = frame.get("xdir"), frame.get("ydir")
    if not (is_vec3(origin) and is_vec3(xdir) and is_vec3(ydir)):
        return None
    try:
        ou = pt3_m_to_mm(origin)
        xu = normalize_vec3(xdir)
        yu = normalize_vec3(ydir)
    except ValueError:
        return None

    def to_world_mm(lx_mm: float, ly_mm: float) -> list[float]:
        return [ou[k] + lx_mm * xu[k] + ly_mm * yu[k] for k in range(3)]

    segs: list[dict[str, Any]] = []
    for prim in path_sk.get("profile") or []:
        if not isinstance(prim, dict) or prim.get("construction"):
            continue
        kind = prim.get("kind")
        if kind == "line":
            p1, p2 = (float(prim["x1"]), float(prim["y1"])), (float(prim["x2"]), float(prim["y2"]))
            poly = [(p1[0], p1[1]), (p2[0], p2[1])]
            t1 = (p2[0] - p1[0], p2[1] - p1[1])
        elif kind == "arc":
            p1 = (float(prim["x1"]), float(prim["y1"]))
            p2 = (float(prim["x2"]), float(prim["y2"]))
            c = (float(prim["cx"]), float(prim["cy"]))
            direction = int(prim["dir"])
            r1 = math.hypot(p1[0] - c[0], p1[1] - c[1])
            r2 = math.hypot(p2[0] - c[0], p2[1] - c[1])
            if r1 <= 1e-12 or abs(r1 - r2) > max(r1, r2) * 0.01:
                return None
            a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
            a2 = math.atan2(p2[1] - c[1], p2[0] - c[0])
            two_pi = 2.0 * math.pi
            sweep = (a2 - a1) % two_pi if direction > 0 else (a1 - a2) % two_pi
            if sweep <= 1e-10:
                sweep = two_pi
            amid = a1 + 0.5 * sweep if direction > 0 else a1 - 0.5 * sweep
            pm = (c[0] + r1 * math.cos(amid), c[1] + r1 * math.sin(amid))
            poly = [p1, pm, p2]
            t1 = (-math.sin(a1) * direction, math.cos(a1) * direction)
        elif kind == "arc_3point":
            p1 = (float(prim["x1"]), float(prim["y1"]))
            pm = (float(prim["xm"]), float(prim["ym"]))
            p2 = (float(prim["x2"]), float(prim["y2"]))
            cc = _circumcircle_local(p1, pm, p2)
            if cc is None:
                return None
            r1 = math.hypot(p1[0] - cc[0], p1[1] - cc[1])
            a1 = math.atan2(p1[1] - cc[1], p1[0] - cc[0])
            a2 = math.atan2(p2[1] - cc[1], p2[0] - cc[0])
            am = math.atan2(pm[1] - cc[1], pm[0] - cc[0])
            cross_z = (p1[0] - cc[0]) * (pm[1] - cc[1]) - (p1[1] - cc[1]) * (pm[0] - cc[0])
            direction = 1 if cross_z > 0 else -1
            two_pi = 2.0 * math.pi
            sweep = (a2 - a1) % two_pi if direction > 0 else (a1 - a2) % two_pi
            mid_off = (am - a1) % two_pi if direction > 0 else (a1 - am) % two_pi
            if sweep <= 1e-10 or mid_off > sweep + 1e-6 or r1 <= 1e-12:
                return None
            poly = [p1, pm, p2]
            t1 = (-math.sin(a1) * direction, math.cos(a1) * direction)
        else:
            return None
        poly_mm = [pt2_m_to_mm(pt) for pt in poly]
        t_len = math.hypot(t1[0], t1[1])
        if t_len <= 1e-12:
            return None
        t2d = (t1[0] / t_len, t1[1] / t_len)
        world_pts = [to_world_mm(pt[0], pt[1]) for pt in poly_mm]
        world_tan = normalize_vec3([t2d[0] * xu[k] + t2d[1] * yu[k] for k in range(3)])
        segs.append({"poly_mm": poly_mm, "world_pts": world_pts, "tangent": world_tan})

    if not segs:
        return None

    def key_of(pt_mm: list[float]) -> tuple[float, float, float]:
        return (round(pt_mm[0], 3), round(pt_mm[1], 3), round(pt_mm[2], 3))

    adj: dict[tuple[float, float, float], list[tuple[int, bool]]] = {}
    pt_by_key: dict[tuple[float, float, float], list[float]] = {}
    for si, seg in enumerate(segs):
        k0 = key_of(seg["world_pts"][0])
        k1 = key_of(seg["world_pts"][-1])
        if k0 == k1:
            return None
        pt_by_key[k0] = seg["world_pts"][0]
        pt_by_key[k1] = seg["world_pts"][-1]
        adj.setdefault(k0, []).append((si, True))
        adj.setdefault(k1, []).append((si, False))

    ends = [k for k, edges in adj.items() if len(edges) == 1]
    if len(ends) != 2 or len(adj) != len(segs) + 1:
        return None
    if any(len(edges) > 2 for edges in adj.values()):
        return None

    # Traverse chain from preferred_start_key (filled by caller-specific ordering).
    return {"segs": segs, "adj": adj, "ends": ends, "pt_by_key": pt_by_key}  # type: ignore[return-value]


def _walk_path_chain(
    chain: dict[str, Any], start_key: tuple[float, float, float]
) -> tuple[list[list[float]], list[float]] | None:
    adj = chain["adj"]
    segs = chain["segs"]
    pts_world = [list(chain["pt_by_key"][start_key])]
    visited: set[int] = set()
    cur = start_key
    start_tangent: list[float] | None = None
    for _ in range(len(segs) + 1):
        candidates = [(si, fwd) for si, fwd in adj[cur] if si not in visited]
        if not candidates:
            break
        if len(candidates) > 1:
            return None
        si, fwd = candidates[0]
        visited.add(si)
        seg = segs[si]
        if fwd:
            seg_pts = seg["world_pts"][1:]
            t0 = seg["tangent"]
        else:
            seg_pts = list(reversed(seg["world_pts"][:-1]))
            t0 = [-c for c in seg["tangent"]]
        if start_tangent is None:
            start_tangent = list(t0)
        pts_world.extend([list(p) for p in seg_pts])
        end_pt = seg["world_pts"][-1 if fwd else 0]
        cur = (round(end_pt[0], 3), round(end_pt[1], 3), round(end_pt[2], 3))
        if len(adj.get(cur, ())) == 1:
            break
    if len(visited) != len(segs) or start_tangent is None:
        return None
    return pts_world, start_tangent


def _profile_local_center_2d(profile: Any) -> tuple[float, float] | None:
    if not isinstance(profile, list) or not profile:
        return None
    pts: list[tuple[float, float]] = []
    for e in profile:
        if not isinstance(e, dict) or e.get("construction") is True:
            continue
        kind = e.get("kind")
        if (
            kind in ("circle", "ellipse")
            and isinstance(e.get("cx"), (int, float))
            and isinstance(e.get("cy"), (int, float))
        ):
            pts.append((float(e["cx"]), float(e["cy"])))
        elif kind in ("line", "arc", "arc_3point") and all(
            isinstance(e.get(k), (int, float)) for k in ("x1", "y1", "x2", "y2")
        ):
            pts.append(
                (0.5 * (float(e["x1"]) + float(e["x2"])), 0.5 * (float(e["y1"]) + float(e["y2"])))
            )
        elif (
            kind == "rectangle"
            and isinstance(e.get("cx"), (int, float))
            and isinstance(e.get("cy"), (int, float))
        ):
            pts.append((float(e["cx"]), float(e["cy"])))
        elif (
            kind == "rectangle"
            and isinstance(e.get("min"), list)
            and isinstance(e.get("max"), list)
        ):
            if len(e["min"]) >= 2 and len(e["max"]) >= 2:
                pts.append(
                    (
                        0.5 * (float(e["min"][0]) + float(e["max"][0])),
                        0.5 * (float(e["min"][1]) + float(e["max"][1])),
                    )
                )
            else:
                return None
        else:
            return None
    if not pts:
        return None
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def _compile_loft_into(
    node: dict[str, Any],
    *,
    node_id: str,
    sketch_nodes: dict[str, dict[str, Any]],
    gaps: list[dict[str, Any]],
    ops: list[dict[str, Any]],
    op_nodes: list[str],
    produced: list[str],
    used_labels: set[str],
) -> None:
    profiles = node.get("profiles")
    if (
        not isinstance(profiles, list)
        or len(profiles) != 2
        or not all(isinstance(p, str) and p for p in profiles)
    ):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message=(
                f"loft.profiles must list exactly 2 earlier sketch ids for C1 auto-compile "
                f"(got {profiles!r}); although LoftOp accepts up to 20 sections, SW v0.17.4 loft "
                "ignores interpolation and its multi-section smooth B-spline parameterization diverges "
                "from Creo Blend (measured ~4% volume difference on 3 parallel circles)."
            ),
            hint="Use exactly 2 parallel section sketches for C1 loft, or call creo_execute_plan / creo_new_loft_part explicitly for multi-section lofts.",
        )
        return
    if len(set(profiles)) != len(profiles):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message="loft.profiles must be distinct sketch nodes.",
            hint="Remove duplicate section sketch ids from profiles.",
        )
        return
    bad_refs = [p for p in profiles if p not in sketch_nodes]
    if bad_refs:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message=f"loft.profiles must reference strictly earlier sketch nodes (invalid: {bad_refs}).",
            hint="Place all section sketch nodes before the loft node and reference their ids.",
        )
        return

    if node.get("guide_curves"):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message="loft.guide_curves is not supported by Creo direct solid loft (LoftOp).",
            hint="Remove guide_curves or model with an explicit surface boundary-blend pipeline.",
        )
        return
    if node.get("closed") is True or node.get("closed_loft") is True:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message="Closed periodic loft (closed/closed_loft=true) is not supported by LoftOp.",
            hint="Use an open section sequence loft.",
        )
        return
    if node.get("operation", "boss") != "boss":
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message=f"Creo direct solid loft only supports boss/add into the default body (got operation={node.get('operation')!r}).",
            hint="Use operation='boss' or model a cut with an explicit surface/cut pipeline.",
        )
        return
    if node.get("merge_result") is False or node.get("new_body") is True:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message="loft with merge_result=false / new_body=true is rejected: native direct Blend only merges into the default body.",
            hint="Omit new_body / set merge_result=true, or model a separate body and combine later.",
        )
        return
    if node.get("thin") or node.get("thin_thickness") is not None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code="GAP_UNSUPPORTED_SUBMODE",
            message="Thin-walled loft is not exposed by Creo LoftOp.",
            hint="Loft a solid body then apply shell, or remove thin options.",
        )
        return
    for tk in ("start_tangency", "end_tangency"):
        if node.get(tk) not in (None, "none", "default"):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="loft",
                code=_LOFT_GAP_CODE,
                message=f"loft.{tk}={node.get(tk)!r} tangency control is not exposed by Creo solid LoftOp.",
                hint="Use start_tangency/end_tangency omitted or 'none'/'default'.",
            )
            return
    if (
        node.get("reverse_start_tangent")
        or node.get("reverse_end_tangent")
        or node.get("maintain_tangency")
    ):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message="loft tangent direction reversal / maintain_tangency flags are not exposed by Creo solid LoftOp.",
            hint="Clear tangent reversal/maintain_tangency flags for auto-compiled loft.",
        )
        return

    interpolation = node.get("interpolation", "straight")
    if interpolation != "straight":
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message=(
                f"Unsupported loft.interpolation {interpolation!r} for C1 auto-compile: only 'straight' "
                "(or omitted) is admitted because SW v0.17.4 loft has no ruled parameter and ignores "
                "interpolation, so non-straight options cannot be matched deterministically."
            ),
            hint="Omit interpolation or set interpolation='straight'.",
        )
        return

    frames: list[tuple[list[float], list[float], list[float]]] = []
    for pid in profiles:
        f = _sketch_local_frame_mm(sketch_nodes[pid])
        if f is None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="loft",
                code=_LOFT_GAP_CODE,
                message=f"loft section sketch '{pid}' has no valid 3D frame.",
                hint="Provide explicit orthonormal sketch frame {origin, xdir, ydir} on each section.",
            )
            return
        frames.append(f)

    n0 = normalize_vec3(vec_cross(frames[0][1], frames[0][2]))
    offsets: list[float] = [vec_dot(frames[0][0], n0)]
    for idx in range(1, len(frames)):
        ni = normalize_vec3(vec_cross(frames[idx][1], frames[idx][2]))
        if abs(vec_dot(ni, n0)) < 1.0 - 1e-6:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="loft",
                code=_LOFT_GAP_CODE,
                message=f"loft section '{profiles[idx]}' plane is not parallel to first section '{profiles[0]}' plane.",
                hint="Creo direct loft sections must lie on parallel planes.",
            )
            return
        offsets.append(vec_dot(frames[idx][0], n0))
    deltas = [b - a for a, b in zip(offsets, offsets[1:])]
    if any(abs(d) <= 1e-4 for d in deltas) or not (
        all(d > 0 for d in deltas) or all(d < 0 for d in deltas)
    ):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message=f"loft section offsets along the section plane normal must be strictly monotonic; got {offsets} mm.",
            hint="Reorder profiles along the section normal so offsets strictly increase or decrease.",
        )
        return

    centers_world: list[list[float]] = []
    for pid, (o, u_ax, v_ax) in zip(profiles, frames):
        c_local = _profile_local_center_2d(sketch_nodes[pid].get("profile"))
        if c_local is None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="loft",
                code=_LOFT_GAP_CODE,
                message=f"Cannot determine representative center for loft section sketch '{pid}'.",
                hint="Use simple circle/rectangle/closed line-arc profiles centered along the loft axis.",
            )
            return
        px_mm, py_mm, _ = pt3_m_to_mm([c_local[0], c_local[1], 0.0])
        centers_world.append([o[k] + px_mm * u_ax[k] + py_mm * v_ax[k] for k in range(3)])
    dv = [centers_world[1][k] - centers_world[0][k] for k in range(3)]
    dv_normal = vec_dot(dv, n0)
    lateral = [dv[k] - dv_normal * n0[k] for k in range(3)]
    lateral_mm = vec_norm(lateral)
    if lateral_mm > 0.05:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="loft",
            code=_LOFT_GAP_CODE,
            message=(
                f"loft section profile centers are laterally offset by {lateral_mm:.4f} mm (>0.05 mm coaxial limit); "
                "SW v0.17.4 loft always builds a non-ruled B-spline loft whose parameterization on eccentric "
                "sections diverges from Creo straight ruled Blend (measured ~9.7% volume delta at 5 mm offset)."
            ),
            hint="Align section profile centers coaxially within 0.05 mm, or build explicitly via creo_execute_plan.",
        )
        return

    op_dict = {
        "op": "loft",
        "label": node_id,
        "sections": list(profiles),
        "mode": "add",
        "interpolation": interpolation,
        "new_body": False,
    }
    ops.append(op_dict)
    op_nodes.append(node_id)
    produced.append(node_id)
    used_labels.add(node_id)


def _compile_helix_into(
    node: dict[str, Any],
    *,
    node_id: str,
    nodes_order: dict[str, int],
    pos: int,
    sketch_nodes: dict[str, dict[str, Any]],
    helix_specs: dict[str, dict[str, Any]],
    gaps: list[dict[str, Any]],
    ops: list[dict[str, Any]],
    op_nodes: list[str],
    produced: list[str],
    used_labels: set[str],
) -> None:
    """Compile a constant-radius SW helix node into a 3D curve_from_points + descriptor."""
    sk_id = node.get("sketch")
    if not isinstance(sk_id, str) or sk_id not in sketch_nodes or nodes_order.get(sk_id) != pos - 1:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"helix.sketch {sk_id!r} must reference the immediately preceding circle sketch.",
            hint="Place the base circle sketch immediately before the helix node.",
        )
        return
    taper = node.get("taper_angle")
    if taper is not None and (not is_finite_number(taper) or abs(float(taper)) > 1e-12):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message="Tapered helix (non-zero taper_angle) is not supported by C1 constant-radius helix.",
            hint="Use taper_angle=0 or omit taper_angle.",
        )
        return
    if node.get("variable_pitch"):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message="Variable-pitch helix is not supported by C1.",
            hint="Use constant pitch.",
        )
        return

    sk_node = sketch_nodes[sk_id]
    frame = sk_node.get("frame") or (sk_node.get("ref") or {}).get("frame")
    if not isinstance(frame, dict):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"helix base sketch '{sk_id}' lacks an orthonormal frame.",
            hint="Provide sketch.frame {origin, xdir, ydir}.",
        )
        return
    real_prims = [
        p
        for p in (sk_node.get("profile") or [])
        if isinstance(p, dict) and not p.get("construction")
    ]
    if len(real_prims) != 1 or real_prims[0].get("kind") != "circle":
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message="helix base sketch must contain exactly one non-construction circle.",
            hint="Use a single circle primitive in the helix base sketch.",
        )
        return

    circle = real_prims[0]
    cx_m = float(circle.get("cx", 0.0))
    cy_m = float(circle.get("cy", 0.0))
    radius_m = (
        float(circle["diameter"]) * 0.5
        if circle.get("diameter") is not None
        else float(circle["radius"])
    )
    radius_mm = m_to_mm(radius_m)

    _defined_by_aliases = {
        "pitch_and_revolution": "pitch_and_revolution",
        "pitch_revolutions": "pitch_and_revolution",
        "height_and_revolution": "height_and_revolution",
        "height_revolutions": "height_and_revolution",
        "height_and_pitch": "height_and_pitch",
        "height_pitch": "height_and_pitch",
    }
    raw_defined_by = str(node.get("defined_by") or "pitch_and_revolution")
    defined_by = _defined_by_aliases.get(raw_defined_by, raw_defined_by)
    pitch_m = node.get("pitch")
    revs = node.get("revolutions")
    height_m = node.get("height")
    if defined_by == "pitch_and_revolution":
        if not (is_positive_number(pitch_m) and is_positive_number(revs)):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="helix",
                code="GAP_EXT_PRECONDITION_FAILED",
                message="helix(defined_by='pitch_and_revolution') requires positive pitch and revolutions.",
                hint="Provide positive pitch (m) and revolutions.",
            )
            return
        pitch_mm = m_to_mm(float(pitch_m))
        turns = float(revs)
        height_mm = pitch_mm * turns
    elif defined_by == "height_and_revolution":
        if not (is_positive_number(height_m) and is_positive_number(revs)):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="helix",
                code="GAP_EXT_PRECONDITION_FAILED",
                message="helix(defined_by='height_and_revolution') requires positive height and revolutions.",
                hint="Provide positive height (m) and revolutions.",
            )
            return
        height_mm = m_to_mm(float(height_m))
        turns = float(revs)
        pitch_mm = height_mm / turns
    elif defined_by == "height_and_pitch":
        if not (is_positive_number(height_m) and is_positive_number(pitch_m)):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="helix",
                code="GAP_EXT_PRECONDITION_FAILED",
                message="helix(defined_by='height_and_pitch') requires positive height and pitch.",
                hint="Provide positive height (m) and pitch (m).",
            )
            return
        height_mm = m_to_mm(float(height_m))
        pitch_mm = m_to_mm(float(pitch_m))
        turns = height_mm / pitch_mm
    else:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"Unsupported helix.defined_by={raw_defined_by!r}.",
            hint="Use 'pitch_and_revolution', 'height_and_revolution', or 'height_and_pitch'.",
        )
        return

    xdir = normalize_vec3(frame["xdir"])
    ydir = normalize_vec3(frame["ydir"])
    if xdir is None or ydir is None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message="helix base sketch frame has degenerate axes.",
            hint="Provide orthonormal xdir and ydir.",
        )
        return
    axis = normalize_vec3(vec_cross(xdir, ydir))
    if axis is None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="helix",
            code="GAP_EXT_PRECONDITION_FAILED",
            message="helix base sketch frame normal is degenerate.",
            hint="Provide orthonormal xdir and ydir.",
        )
        return
    reversed_axis = node.get("reverse_direction") is True or node.get("reverse") is True
    if reversed_axis:
        axis = [-axis[0], -axis[1], -axis[2]]

    f_orig_mm = pt3_m_to_mm(frame["origin"])
    cx_mm, cy_mm = m_to_mm(cx_m), m_to_mm(cy_m)
    origin_mm = [f_orig_mm[i] + cx_mm * xdir[i] + cy_mm * ydir[i] for i in range(3)]
    start_angle_rad = float(node.get("start_angle", 0.0))
    start_angle_deg = rad_to_deg(start_angle_rad)
    clockwise = bool(node.get("clockwise", False))
    angle_sign = -1.0 if clockwise else 1.0

    # Sample 3D helix curve points in world mm
    n_pts = min(2000, max(17, int(math.ceil(turns * 36.0)) + 1))
    pts_mm: list[list[float]] = []
    for i in range(n_pts):
        t = i / (n_pts - 1)
        theta = start_angle_rad + angle_sign * (2.0 * math.pi * turns * t)
        ct, st = math.cos(theta), math.sin(theta)
        z_t = height_mm * t
        pts_mm.append(
            [
                origin_mm[k] + radius_mm * (ct * xdir[k] + st * ydir[k]) + z_t * axis[k]
                for k in range(3)
            ]
        )

    # helical_sweep defines v = axis x start_direction. When the helix axis is
    # reversed (v = -ydir), negate start_angle_deg and invert handedness so the
    # helical_sweep curve matches pts_mm identically.
    if reversed_axis:
        hs_start_angle_deg = -start_angle_deg
        hs_handedness = "right" if clockwise else "left"
    else:
        hs_start_angle_deg = start_angle_deg
        hs_handedness = "left" if clockwise else "right"

    lbl = make_unique_label(node_id, "", used_labels)
    ops.append(
        {
            "op": "curve_from_points",
            "label": lbl,
            "points": pts_mm,
        }
    )
    op_nodes.append(node_id)
    produced.append(lbl)
    used_labels.add(lbl)
    helix_specs[node_id] = {
        "origin": origin_mm,
        "axis": axis,
        "start_direction": xdir,
        "radius": radius_mm,
        "pitch": pitch_mm,
        "turns": turns,
        "start_angle_deg": hs_start_angle_deg,
        "handedness": hs_handedness,
        "curve_label": lbl,
        "start_point_mm": list(pts_mm[0]),
    }


def _sample_arc_points_mm(
    cx_mm: float,
    cy_mm: float,
    r_mm: float,
    a_start: float,
    sweep: float,
    *,
    max_step_deg: float = 2.0,
) -> list[tuple[float, float]]:
    if not (math.isfinite(r_mm) and r_mm > 1e-9 and math.isfinite(sweep) and abs(sweep) > 1e-9):
        return []
    n_steps = max(8, int(math.ceil(abs(math.degrees(sweep)) / max_step_deg)))
    pts: list[tuple[float, float]] = []
    for i in range(n_steps + 1):
        ang = a_start + sweep * (i / n_steps)
        pts.append((cx_mm + r_mm * math.cos(ang), cy_mm + r_mm * math.sin(ang)))
    return pts


def _extract_2d_polyline_mm(profile: list[dict[str, Any]]) -> tuple[list[list[float]], bool] | None:
    """Extract an ordered open/closed 2D polyline in mm from line/arc/arc_3point segments."""
    chains: list[list[tuple[float, float]]] = []
    for prim in profile:
        if not isinstance(prim, dict) or prim.get("construction"):
            continue
        kind = prim.get("kind")
        if kind == "line":
            p0 = (m_to_mm(prim["x1"]), m_to_mm(prim["y1"]))
            p1 = (m_to_mm(prim["x2"]), m_to_mm(prim["y2"]))
            if math.dist(p0, p1) <= 1e-9:
                return None
            chains.append([p0, p1])
        elif kind == "arc":
            cx_mm, cy_mm = m_to_mm(float(prim["cx"])), m_to_mm(float(prim["cy"]))
            p1 = (m_to_mm(float(prim["x1"])), m_to_mm(float(prim["y1"])))
            p2 = (m_to_mm(float(prim["x2"])), m_to_mm(float(prim["y2"])))
            r1 = math.hypot(p1[0] - cx_mm, p1[1] - cy_mm)
            r2 = math.hypot(p2[0] - cx_mm, p2[1] - cy_mm)
            if r1 <= 1e-6 or r2 <= 1e-6 or abs(r1 - r2) > max(0.05, 0.01 * max(r1, r2)):
                return None
            radius = 0.5 * (r1 + r2)
            a1 = math.atan2(p1[1] - cy_mm, p1[0] - cx_mm)
            a2 = math.atan2(p2[1] - cy_mm, p2[0] - cx_mm)
            direction = int(prim.get("dir", 1))
            two_pi = 2.0 * math.pi
            if direction >= 0:
                sweep = (a2 - a1) % two_pi
                if sweep <= 1e-9:
                    sweep = two_pi
            else:
                sweep = -((a1 - a2) % two_pi)
                if abs(sweep) <= 1e-9:
                    sweep = -two_pi
            sampled = _sample_arc_points_mm(cx_mm, cy_mm, radius, a1, sweep)
            if len(sampled) < 2:
                return None
            sampled[0] = p1
            sampled[-1] = p2
            chains.append(sampled)
        elif kind == "arc_3point":
            p1 = (m_to_mm(float(prim["x1"])), m_to_mm(float(prim["y1"])))
            pm = (m_to_mm(float(prim["xm"])), m_to_mm(float(prim["ym"])))
            p2 = (m_to_mm(float(prim["x2"])), m_to_mm(float(prim["y2"])))
            center = _circumcircle_local(p1, pm, p2)
            if center is None:
                return None
            cx_mm, cy_mm = center
            radius = math.hypot(p1[0] - cx_mm, p1[1] - cy_mm)
            if not (math.isfinite(radius) and radius > 1e-6):
                return None
            a1 = math.atan2(p1[1] - cy_mm, p1[0] - cx_mm)
            am = math.atan2(pm[1] - cy_mm, pm[0] - cx_mm)
            a2 = math.atan2(p2[1] - cy_mm, p2[0] - cx_mm)
            two_pi = 2.0 * math.pi
            ccw_m = (am - a1) % two_pi
            ccw_2 = (a2 - a1) % two_pi
            if ccw_2 <= 1e-9:
                return None
            sweep = ccw_2 if ccw_m < ccw_2 else -(two_pi - ccw_2)
            sampled = _sample_arc_points_mm(cx_mm, cy_mm, radius, a1, sweep)
            if len(sampled) < 2:
                return None
            sampled[0] = p1
            sampled[-1] = p2
            chains.append(sampled)
        else:
            return None
    if not chains:
        return None
    tol = 1e-2
    pts: list[tuple[float, float]] = list(chains[0])
    remaining = list(chains[1:])
    while remaining:
        matched_idx: int | None = None
        reverse_seg = False
        prepend_seg = False
        for i, seg in enumerate(remaining):
            if math.dist(pts[-1], seg[0]) <= tol:
                matched_idx = i
                break
            if math.dist(pts[-1], seg[-1]) <= tol:
                matched_idx = i
                reverse_seg = True
                break
            if math.dist(pts[0], seg[-1]) <= tol:
                matched_idx = i
                prepend_seg = True
                break
            if math.dist(pts[0], seg[0]) <= tol:
                matched_idx = i
                prepend_seg = True
                reverse_seg = True
                break
        if matched_idx is None:
            return None
        seg = remaining.pop(matched_idx)
        if reverse_seg:
            seg = list(reversed(seg))
        if prepend_seg:
            pts = seg[:-1] + pts
        else:
            pts.extend(seg[1:])
    closed = len(pts) >= 3 and math.dist(pts[0], pts[-1]) <= tol
    if closed:
        pts.pop()
    if len(pts) < 2:
        return None
    return [[p[0], p[1]] for p in pts], closed


def _profile_2d_bbox_center_mm(entities: list[dict[str, Any]]) -> tuple[float, float] | None:
    """Compute a deterministic 2D bounding-box center (mm) for mapped sketch entities."""
    xs: list[float] = []
    ys: list[float] = []
    for ent in entities:
        if ent.get("construction"):
            continue
        etype = ent.get("type")
        if etype == "circle":
            cx, cy = float(ent["center"][0]), float(ent["center"][1])
            r = float(ent["radius"])
            xs.extend([cx - r, cx + r])
            ys.extend([cy - r, cy + r])
        elif etype == "rectangle":
            xs.extend([float(ent["min"][0]), float(ent["max"][0])])
            ys.extend([float(ent["min"][1]), float(ent["max"][1])])
        elif etype == "ellipse":
            cx, cy = float(ent["center"][0]), float(ent["center"][1])
            rmax = max(float(ent["x_radius"]), float(ent["y_radius"]))
            xs.extend([cx - rmax, cx + rmax])
            ys.extend([cy - rmax, cy + rmax])
        elif etype == "line":
            xs.extend([float(ent["start"][0]), float(ent["end"][0])])
            ys.extend([float(ent["start"][1]), float(ent["end"][1])])
        elif etype == "arc":
            for pt in ent.get("three_points") or ():
                if isinstance(pt, list) and len(pt) >= 2:
                    xs.append(float(pt[0]))
                    ys.append(float(pt[1]))
            if "center" in ent and "radius" in ent:
                cx, cy = float(ent["center"][0]), float(ent["center"][1])
                r = float(ent["radius"])
                xs.extend([cx - r, cx + r])
                ys.extend([cy - r, cy + r])
        elif etype == "slot":
            r = float(ent.get("radius", 0.0))
            for k in ("start", "end"):
                xs.extend([float(ent[k][0]) - r, float(ent[k][0]) + r])
                ys.extend([float(ent[k][1]) - r, float(ent[k][1]) + r])
        elif etype in ("b_spline", "spline", "polyline"):
            key = "control_points" if etype == "b_spline" else "points"
            for pt in ent.get(key) or ():
                if isinstance(pt, list) and len(pt) >= 2:
                    xs.append(float(pt[0]))
                    ys.append(float(pt[1]))
        else:
            return None
    if not xs or not ys:
        return None
    return 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))


def _compile_curve_pattern_into(
    node: dict[str, Any],
    *,
    node_id: str,
    node_types: dict[str, str],
    graph_nodes: list[dict[str, Any]],
    sketch_nodes: dict[str, dict[str, Any]],
    gaps: list[dict[str, Any]],
    ops: list[dict[str, Any]],
    op_nodes: list[str],
    produced: list[str],
    used_labels: set[str],
) -> None:
    """Compile a planar 2D curve_pattern of a blind/through_all extrude into curve_array_extrude."""
    if node.get("offset_curve") is True:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code="GAP_UNSUPPORTED_SUBMODE",
            message="curve_pattern.offset_curve=true is not natively supported by Creo curve_array_extrude.",
            hint=(
                "Disable offset_curve, offset the trajectory sketch explicitly, or use native "
                "creo_execute_plan(op='curve_array_extrude', plane_mode='planar'|'radial', ...)."
            ),
        )
        return
    raw_alignment = node.get("alignment")
    if raw_alignment is not None and raw_alignment not in ("parallel", "tangent_to_curve"):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code="GAP_UNSUPPORTED_SUBMODE",
            message=f"Unsupported curve_pattern.alignment {raw_alignment!r}.",
            hint="Use 'parallel' or 'tangent_to_curve'.",
        )
        return
    _cp_gap_code = (
        "GAP_UNSUPPORTED_SUBMODE" if raw_alignment is not None else "GAP_EXT_PRECONDITION_FAILED"
    )
    raw_features = node.get("features")
    raw_bodies = node.get("bodies")
    raw_feature = node.get("feature")
    if raw_bodies:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code=_cp_gap_code,
            message="curve_pattern with multiple features or bodies is not supported in C1.",
            hint=(
                "Use a single feature reference (curve_pattern.feature or single-element "
                "curve_pattern.features) to a blind/through_all extrude, or use native "
                "creo_execute_plan(op='curve_array_extrude', plane_mode='planar'|'radial', ...)."
            ),
        )
        return
    feat_id: str | None = raw_feature if isinstance(raw_feature, str) else None
    if raw_features is not None:
        if (
            not isinstance(raw_features, list)
            or len(raw_features) != 1
            or not isinstance(raw_features[0], str)
        ):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="curve_pattern",
                code=_cp_gap_code,
                message="curve_pattern with multiple features or bodies is not supported in C1.",
                hint=(
                    "Use a single feature reference (curve_pattern.feature or single-element "
                    "curve_pattern.features) to a blind/through_all extrude, or use native "
                    "creo_execute_plan(op='curve_array_extrude', plane_mode='planar'|'radial', ...)."
                ),
            )
            return
        if feat_id is not None and feat_id != raw_features[0]:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="curve_pattern",
                code=_cp_gap_code,
                message="curve_pattern.feature conflicts with curve_pattern.features[0].",
                hint="Specify only one matching feature reference.",
            )
            return
        feat_id = raw_features[0]
    curve_id = node.get("curve")
    if not isinstance(feat_id, str) or node_types.get(feat_id) != "extrude":
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code=_cp_gap_code,
            message=f"curve_pattern.feature {feat_id!r} must reference an earlier extrude node.",
            hint="Reference a single earlier extrude node in curve_pattern.feature.",
        )
        return
    if not isinstance(curve_id, str) or curve_id not in sketch_nodes:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code=_cp_gap_code,
            message=f"curve_pattern.curve {curve_id!r} must reference an earlier 2D sketch node in C1.",
            hint="Supply a planar 2D line/arc chain sketch as curve_pattern.curve.",
        )
        return

    feat_node = next(
        (n for n in graph_nodes if isinstance(n, dict) and n.get("id") == feat_id), None
    )
    if feat_node is None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"Could not locate leader extrude node '{feat_id}'.",
            hint="Verify curve_pattern.feature references an earlier extrude.",
        )
        return
    feat_sk_id = feat_node.get("sketch")
    if not isinstance(feat_sk_id, str) or feat_sk_id not in sketch_nodes:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"Leader extrude '{feat_id}' lacks a valid sketch.",
            hint="Ensure leader extrude references a valid 2D sketch.",
        )
        return
    end_cond = str(feat_node.get("end") or feat_node.get("end_condition") or "blind")
    if end_cond not in ("blind", "through_all", "mid_plane"):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"curve_pattern leader extrude end_condition={end_cond!r} is not supported in C1.",
            hint="Use blind, mid_plane, or through_all on the leader extrude.",
        )
        return

    curve_sk = sketch_nodes[curve_id]
    curve_frame = curve_sk.get("frame") or (curve_sk.get("ref") or {}).get("frame")
    if not isinstance(curve_frame, dict):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"curve_pattern.curve '{curve_id}' lacks a valid sketch.frame.",
            hint="Provide an orthonormal sketch.frame on the curve sketch.",
        )
        return
    poly_res = _extract_2d_polyline_mm(curve_sk.get("profile") or [])
    if poly_res is None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="curve_pattern",
            code="GAP_EXT_PRECONDITION_FAILED",
            message=f"curve_pattern.curve '{curve_id}' must be a continuous 2D line/arc chain in C1.",
            hint=(
                "Use connected 2D line/arc/arc_3point segments in the curve sketch, or use native "
                "creo_execute_plan(op='curve_array_extrude', plane_mode='planar'|'radial', ...)."
            ),
        )
        return
    path_points, is_closed = poly_res

    feat_sk = sketch_nodes[feat_sk_id]
    real_leader = [
        p
        for p in (feat_sk.get("profile") or [])
        if isinstance(p, dict) and not p.get("construction")
    ]
    if len(real_leader) == 1 and real_leader[0].get("kind") in ("circle", "rectangle"):
        lp = real_leader[0]
        lcx_mm = m_to_mm(float(lp.get("cx", 0.0)))
        lcy_mm = m_to_mm(float(lp.get("cy", 0.0)))
        if lp["kind"] == "circle":
            r_mm = (
                float(lp["diameter"]) * 500.0
                if lp.get("diameter") is not None
                else float(lp["radius"]) * 1000.0
            )
            station_profile = [
                {"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": r_mm}
            ]
        else:
            hw = float(lp["width"]) * 500.0
            hh = float(lp["height"]) * 500.0
            station_profile = [
                {"type": "rectangle", "name": "r1", "min": [-hw, -hh], "max": [hw, hh]}
            ]
    else:
        curve_f = _sketch_local_frame_mm(curve_sk)
        leader_f = _sketch_local_frame_mm(feat_sk)
        if curve_f is not None and leader_f is not None:
            c_norm = normalize_vec3(vec_cross(curve_f[1], curve_f[2]))
            l_norm = normalize_vec3(vec_cross(leader_f[1], leader_f[2]))
            if abs(vec_dot(c_norm, l_norm)) < 0.999:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type="curve_pattern",
                    code=_cp_gap_code,
                    message=(
                        "curve_pattern leader sketch plane is not parallel to the curve sketch plane in C1."
                    ),
                    hint=(
                        "Use a leader sketch parallel to curve_pattern.curve, or use native "
                        "creo_execute_plan(op='curve_array_extrude', plane_mode='radial', ...)."
                    ),
                )
                return
        mapped_ents, sk_gaps, _sk_warns = map_sketch_profile(real_leader, node_id=feat_sk_id)
        center_mm = (
            _profile_2d_bbox_center_mm(mapped_ents) if (not sk_gaps and mapped_ents) else None
        )
        if center_mm is None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="curve_pattern",
                code=_cp_gap_code,
                message=(
                    "curve_pattern leader sketch must be a valid closed planar profile (circle, "
                    "rectangle, or mappable line/arc/slot/spline loop) in C1."
                ),
                hint=(
                    "Use a closed planar leader sketch, or use native "
                    "creo_execute_plan(op='curve_array_extrude', plane_mode='radial', ...)."
                ),
            )
            return
        lcx_mm, lcy_mm = center_mm
        translated = _sweep_profile_entities(mapped_ents, -lcx_mm, -lcy_mm)
        if not translated:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="curve_pattern",
                code=_cp_gap_code,
                message="curve_pattern leader sketch contains entities that cannot be centered for arraying.",
                hint=(
                    "Use line/arc/circle/rectangle/slot/spline primitives, or use native "
                    "creo_execute_plan(op='curve_array_extrude', plane_mode='radial', ...)."
                ),
            )
            return
        station_profile = translated

    # Skip station 1 if the leader feature is already located at path_points[0]
    skip_instances = [1] if math.dist((lcx_mm, lcy_mm), tuple(path_points[0])) <= 0.5 else []

    mode = "cut" if feat_node.get("operation") == "cut" else "add"
    if end_cond == "mid_plane":
        direction = "symmetric"
        depth_type = "blind"
        depth_mm = m_to_mm(float(feat_node["depth"]))
    elif end_cond == "through_all":
        direction = "negative" if feat_node.get("reversed") else "positive"
        depth_type = "through_all"
        depth_mm = 10.0
    else:
        direction = "negative" if feat_node.get("reversed") else "positive"
        depth_type = "blind"
        depth_mm = m_to_mm(float(feat_node["depth"]))

    align_tangent = True
    if raw_alignment == "parallel":
        align_tangent = False
    elif raw_alignment == "tangent_to_curve":
        align_tangent = True
    elif node.get("align_to_seed") is True or node.get("tangent_to_curve") is False:
        align_tangent = False

    array_plane = frame_to_analytic_plane(curve_frame)
    curve_f_mm = _sketch_local_frame_mm(curve_sk)
    leader_f_mm = _sketch_local_frame_mm(feat_sk)
    if curve_f_mm is not None and leader_f_mm is not None:
        c_norm = normalize_vec3(vec_cross(curve_f_mm[1], curve_f_mm[2]))
        l_norm = normalize_vec3(vec_cross(leader_f_mm[1], leader_f_mm[2]))
        if abs(vec_dot(c_norm, l_norm)) >= 0.999:
            delta = [leader_f_mm[0][i] - curve_f_mm[0][i] for i in range(3)]
            shift_n = vec_dot(delta, c_norm)
            if abs(shift_n) > 1e-9:
                array_plane["origin"] = [
                    array_plane["origin"][i] + shift_n * c_norm[i] for i in range(3)
                ]

    lbl = make_unique_label(node_id, "", used_labels)
    cae_op: dict[str, Any] = {
        "op": "curve_array_extrude",
        "label": lbl,
        "plane": array_plane,
        "path_points": path_points,
        "closed": is_closed,
        "align_tangent": align_tangent,
        "skip_instances": skip_instances,
        "profile": station_profile,
        "depth": depth_mm,
        "mode": mode,
        "direction": direction,
        "depth_type": depth_type,
    }
    if node.get("spacing") is not None and not node.get("equal_spacing"):
        cae_op["spacing"] = m_to_mm(float(node["spacing"]))
    else:
        cae_op["count"] = int(node["count"])

    ops.append(cae_op)
    op_nodes.append(node_id)
    produced.append(lbl)
    used_labels.add(lbl)


def _compile_sweep_into(
    node: dict[str, Any],
    *,
    node_id: str,
    node_types: dict[str, str],
    nodes_order: dict[str, int],
    pos: int,
    sketch_nodes: dict[str, dict[str, Any]],
    helix_specs: dict[str, dict[str, Any]] | None = None,
    gaps: list[dict[str, Any]],
    ops: list[dict[str, Any]],
    op_nodes: list[str],
    produced: list[str],
    used_labels: set[str],
) -> None:
    path_id = node.get("path")
    # Support sweep(path=helix_id, circular_diameter=...) and
    # sweep(path=helix_id, sketch=planar_custom_sketch) -> native helical_sweep
    if isinstance(path_id, str) and helix_specs is not None and path_id in helix_specs:
        circ_d = node.get("circular_diameter")
        sk_id = node.get("sketch")
        if node.get("is_surface") is True or node.get("operation", "boss") not in ("boss", "cut"):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"Helical sweep operation={node.get('operation')!r} is outside C1 solid boss/cut scope.",
                hint="Use operation='boss' or 'cut'.",
            )
            return
        if circ_d is not None and sk_id is not None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message="sweep along a helix path accepts either circular_diameter or sketch, not both.",
                hint="Provide either circular_diameter (meters) or an earlier planar profile sketch id.",
            )
            return
        hspec = helix_specs[path_id]
        mode = "cut" if node.get("operation") == "cut" else "add"
        new_body = node.get("merge_result") is False
        if circ_d is not None:
            if not is_positive_number(circ_d):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type="sweep",
                    code=_SWEEP_GAP_CODE,
                    message="circular_diameter must be a positive number (meters) when sweeping along a helix.",
                    hint="Provide positive circular_diameter (meters).",
                )
                return
            lbl = make_unique_label(node_id, "", used_labels)
            ops.append(
                {
                    "op": "helical_sweep",
                    "label": lbl,
                    "origin": list(hspec["origin"]),
                    "axis": list(hspec["axis"]),
                    "start_direction": list(hspec["start_direction"]),
                    "radius": hspec["radius"],
                    "pitch": hspec["pitch"],
                    "turns": hspec["turns"],
                    "start_angle_deg": hspec["start_angle_deg"],
                    "handedness": hspec["handedness"],
                    "frame_mode": "normal_to_trajectory",
                    "profile": [
                        {
                            "type": "circle",
                            "name": "c1",
                            "center": [0.0, 0.0],
                            "radius": m_to_mm(circ_d) / 2.0,
                        }
                    ],
                    "mode": mode,
                    "new_body": new_body,
                }
            )
            op_nodes.append(node_id)
            produced.append(lbl)
            used_labels.add(lbl)
            return
        if (
            not isinstance(sk_id, str)
            or sk_id not in sketch_nodes
            or nodes_order.get(sk_id, pos) >= pos
        ):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=(
                    f"sweep along a helix path requires positive circular_diameter or an earlier "
                    f"planar profile sketch (got sketch={sk_id!r})."
                ),
                hint="Provide circular_diameter (meters) or an earlier planar sketch node id.",
            )
            return
        prof_sk = sketch_nodes[sk_id]
        pf = _sketch_local_frame_mm(prof_sk)
        if pf is None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"Helical sweep profile sketch '{sk_id}' has no valid 3D frame.",
                hint="Provide sketch.frame with origin/xdir/ydir.",
            )
            return
        prof_origin_mm, prof_xdir, prof_ydir = pf
        prof_normal = normalize_vec3(vec_cross(prof_xdir, prof_ydir))
        if abs(abs(vec_dot(prof_normal, hspec["axis"])) - 1.0) > 1e-4:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=(
                    f"Helical sweep profile sketch '{sk_id}' plane normal must be parallel to "
                    f"helix '{path_id}' axis."
                ),
                hint="Place the custom helical sweep profile on a plane perpendicular to the helix axis.",
            )
            return
        start_pt_mm = hspec["start_point_mm"]
        d_vec = [prof_origin_mm[k] - start_pt_mm[k] for k in range(3)]
        plane_dist = abs(vec_dot(d_vec, prof_normal))
        if plane_dist > 0.05:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=(
                    f"Helical sweep profile sketch '{sk_id}' plane does not pass through helix "
                    f"'{path_id}' start point (distance {plane_dist:.4f} mm > 0.05 mm)."
                ),
                hint="Place the profile sketch plane through the helix start point.",
            )
            return
        non_construction = [
            p
            for p in (prof_sk.get("profile") or [])
            if isinstance(p, dict) and not p.get("construction")
        ]
        entities, sk_gaps, _sk_warns = map_sketch_profile(non_construction, node_id=sk_id)
        if sk_gaps or not entities:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=(
                    f"Helical sweep profile sketch '{sk_id}' could not be mapped to profile entities "
                    f"({len(sk_gaps)} sketch gap(s))."
                ),
                hint="Use closed line/arc/circle/rectangle/slot/spline primitives in the profile sketch.",
            )
            return
        du_mm = vec_dot(d_vec, prof_xdir)
        dv_mm = vec_dot(d_vec, prof_ydir)
        translated = _sweep_profile_entities(entities, du_mm, dv_mm)
        if translated is None or not translated:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=(
                    f"Helical sweep profile sketch '{sk_id}' contains primitives not safely "
                    "lowerable to section entities."
                ),
                hint="Use line/arc/circle/rectangle/slot/spline primitives in the profile sketch.",
            )
            return
        lbl = make_unique_label(node_id, "", used_labels)
        ops.append(
            {
                "op": "helical_sweep",
                "label": lbl,
                "origin": list(hspec["origin"]),
                "axis": list(hspec["axis"]),
                "start_direction": list(hspec["start_direction"]),
                "radius": hspec["radius"],
                "pitch": hspec["pitch"],
                "turns": hspec["turns"],
                "start_angle_deg": hspec["start_angle_deg"],
                "handedness": hspec["handedness"],
                "frame_mode": "constant_normal_follow_axis",
                "profile_frame": {"u_axis": list(prof_xdir), "v_axis": list(prof_ydir)},
                "profile": translated,
                "mode": mode,
                "new_body": new_body,
            }
        )
        op_nodes.append(node_id)
        produced.append(lbl)
        used_labels.add(lbl)
        return

    if (
        not isinstance(path_id, str)
        or node_types.get(path_id) not in ("sketch", "sketch_3d")
        or path_id not in sketch_nodes
    ):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code=_SWEEP_GAP_CODE,
            message=f"sweep.path {path_id!r} must reference an earlier compiled sketch or helix node in C1.",
            hint="Provide path as an earlier sketch or helix node id.",
        )
        return

    twist_ctrl = node.get("twist_ctrl")
    twist_angle = node.get("twist_angle")
    twist_turns = node.get("twist_turns")
    if twist_ctrl not in (None, "none", "follow_path") or (
        twist_angle is not None
        and (not is_finite_number(twist_angle) or abs(float(twist_angle)) > 1e-12)
    ):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code="GAP_UNSUPPORTED_SUBMODE",
            message="Twisted sweep (twist_ctrl/twist_angle/twist_turns) is not natively supported by Creo ProTK.",
            hint=(
                "Use twist_ctrl omitted/'none'/'follow_path' with zero twist_angle/twist_turns. "
                "For helical springs/coils (e.g. SW twist-along-path), use a helix node + "
                "sweep(path=helix_id) in IR or native creo_execute_plan(op='helical_sweep', ...)."
            ),
        )
        return
    if twist_turns is not None and (
        not is_finite_number(twist_turns) or abs(float(twist_turns)) > 1e-12
    ):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code=_SWEEP_GAP_CODE,
            message="Twisted sweep (twist_turns) is not auto-compiled in B1.",
            hint=(
                "Use twist_ctrl omitted/'none'/'follow_path' with zero twist_turns. "
                "For helical springs/coils (e.g. SW twist-along-path), use a helix node + "
                "sweep(path=helix_id) in IR or native creo_execute_plan(op='helical_sweep', ...)."
            ),
        )
        return
    if node.get("guide_curves"):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code=_SWEEP_GAP_CODE,
            message="sweep.guide_curves (guide-curve driven section) is not supported by constant-section Creo sweep.",
            hint="Remove guide_curves for constant-section sweep.",
        )
        return
    if node.get("thin") or node.get("thin_thickness") is not None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code="GAP_UNSUPPORTED_SUBMODE",
            message="Thin sweep (thin/thin_thickness) side semantics are not auto-lowered in B1.",
            hint="Sweep a solid profile then apply shell, or omit thin options.",
        )
        return
    if node.get("is_surface") is True or node.get("operation", "boss") not in ("boss", "cut"):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code=_SWEEP_GAP_CODE,
            message=f"sweep operation={node.get('operation')!r} (is_surface={node.get('is_surface')!r}) is outside B1 solid boss/cut scope.",
            hint="Use operation='boss' or 'cut'.",
        )
        return
    if node.get("merge_result") is False:
        new_body = True
    elif node.get("merge_result") is True or node.get("merge_result") is None:
        new_body = False
    else:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code=_SWEEP_GAP_CODE,
            message="sweep.merge_result must be a boolean when present.",
            hint="Pass merge_result=true or false.",
        )
        return

    sk_id = node.get("sketch")
    circ_d = node.get("circular_diameter")
    prof_sk: dict[str, Any] | None = None
    prof_origin_mm: list[float] | None = None
    prof_xdir: list[float] | None = None
    prof_ydir: list[float] | None = None
    prof_normal: list[float] | None = None

    if circ_d is not None:
        if not is_positive_number(circ_d) or sk_id is not None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message="circular_diameter must be a positive number (meters) and mutually exclusive with sketch.",
                hint="Provide either circular_diameter or an earlier profile sketch, not both.",
            )
            return
        profile_ents: list[dict[str, Any]] = [
            {"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": m_to_mm(circ_d) / 2.0}
        ]
    else:
        if not isinstance(sk_id, str) or sk_id not in sketch_nodes:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"sweep.sketch {sk_id!r} must reference an earlier sketch node (or supply circular_diameter).",
                hint="Reference an earlier sketch node id in sweep.sketch.",
            )
            return
        if sk_id == path_id or nodes_order.get(sk_id, pos) >= pos:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"sweep.sketch '{sk_id}' must precede sweep and differ from path '{path_id}'.",
                hint="Declare the profile sketch node before the sweep node and use a distinct path node.",
            )
            return
        prof_sk = sketch_nodes[sk_id]
        pf = _sketch_local_frame_mm(prof_sk)
        if pf is None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"sweep profile sketch '{sk_id}' has no valid 3D frame.",
                hint="Provide sketch.frame with origin/xdir/ydir.",
            )
            return
        prof_origin_mm, prof_xdir, prof_ydir = pf
        prof_normal = normalize_vec3(vec_cross(prof_xdir, prof_ydir))
        non_construction = [
            p
            for p in (prof_sk.get("profile") or [])
            if isinstance(p, dict) and not p.get("construction")
        ]
        entities, sk_gaps, _sk_warns = map_sketch_profile(non_construction, node_id=sk_id)
        if sk_gaps or not entities:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"sweep profile sketch '{sk_id}' could not be mapped to non-construction profile entities ({len(sk_gaps)} sketch gap(s)).",
                hint="Use simple closed line/arc/circle/rectangle/spline profile primitives for sweep.",
            )
            return
        profile_ents = entities  # placeholder until offset translation below

    path_sk = sketch_nodes[path_id]
    chain = _path_chain_info(path_sk)
    if chain is None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code=_SWEEP_GAP_CODE,
            message=f"sweep.path sketch '{path_id}' must be one open non-branching chain of line/arc/arc_3point primitives.",
            hint="Use a simple open path of lines and circular arcs without branches or closed loops.",
        )
        return

    if prof_sk is not None and prof_origin_mm is not None and prof_normal is not None:
        end_keys = list(chain["ends"])
        candidates: list[tuple[float, tuple[float, float, float]]] = []
        for k in end_keys:
            wpt = chain["pt_by_key"][k]
            dist = abs(vec_dot([wpt[i] - prof_origin_mm[i] for i in range(3)], prof_normal))
            candidates.append((dist, k))
        candidates.sort(key=lambda item: item[0])
        if candidates[0][0] > 0.05:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"sweep path endpoints are not on the profile sketch plane (min plane distance {candidates[0][0]:.4f} mm > 0.05 mm).",
                hint="B1 sweep requires the trajectory to start on the profile sketch plane (no mid-path or offset-plane start).",
            )
            return
        start_key = candidates[0][1]
    else:
        first_seg = chain["segs"][0]
        first_pt = first_seg["world_pts"][0]
        start_key = (round(first_pt[0], 3), round(first_pt[1], 3), round(first_pt[2], 3))
        if start_key not in chain["adj"]:
            start_key = chain["ends"][0]

    walked = _walk_path_chain(chain, start_key)
    if walked is None:
        _add_gap(
            gaps,
            node_id=node_id,
            node_type="sweep",
            code=_SWEEP_GAP_CODE,
            message=f"Could not traverse a single ordered trajectory chain from '{path_id}'.",
            hint="Simplify sweep path to one open continuous sketch chain.",
        )
        return
    pts_world, t_start = walked

    # Planarity check for the path trajectory (straight lines always pass).
    plane_normal: list[float] | None = None
    for i in range(1, len(pts_world)):
        v1 = [pts_world[i][k] - pts_world[0][k] for k in range(3)]
        if vec_norm(v1) <= 1e-3:
            continue
        for j in range(i + 1, len(pts_world)):
            v2 = [pts_world[j][k] - pts_world[0][k] for k in range(3)]
            cn = vec_cross(v1, v2)
            if vec_norm(cn) > 1e-3:
                plane_normal = normalize_vec3(cn)
                break
        if plane_normal is not None:
            break
    if plane_normal is not None:
        max_dev = max(
            abs(vec_dot([p[k] - pts_world[0][k] for k in range(3)], plane_normal))
            for p in pts_world
        )
        if max_dev > 0.05:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"sweep path is non-planar (max out-of-plane deviation {max_dev:.4f} mm); B1 admits planar/straight paths.",
                hint="Use a planar or straight trajectory for deterministic non-twisted sweep.",
            )
            return

    if (
        prof_sk is not None
        and prof_origin_mm is not None
        and prof_xdir is not None
        and prof_ydir is not None
        and prof_normal is not None
    ):
        # Section normal of Creo sweep is path tangent at start; profile plane must be parallel to it.
        if abs(abs(vec_dot(prof_normal, t_start)) - 1.0) > 1e-5:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message="sweep profile plane normal is not parallel to trajectory start tangent.",
                hint="Sketch profile on a plane perpendicular to the path start (standard SW sweep convention).",
            )
            return
        d_vec = [prof_origin_mm[k] - pts_world[0][k] for k in range(3)]
        du_mm = vec_dot(d_vec, prof_xdir)
        dv_mm = vec_dot(d_vec, prof_ydir)
        translated = _sweep_profile_entities(profile_ents, du_mm, dv_mm)
        if translated is None or not translated:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type="sweep",
                code=_SWEEP_GAP_CODE,
                message=f"sweep profile sketch '{sk_id}' contains primitives not safely lowerable to section entities.",
                hint="Use line/arc/circle/rectangle/slot/spline primitives in sweep profile sketch.",
            )
            return
        profile_ents = translated
        # BUG-366: Centered circular/annular profiles are rotationally invariant
        # around any trajectory normal; omitting profile_frame prevents Creo's
        # trajectory_reversed=true from failing with requested_frame_not_in_section_plane.
        is_centered_circular = all(
            isinstance(ent, dict)
            and ent.get("type") == "circle"
            and isinstance(ent.get("center"), (list, tuple))
            and len(ent["center"]) == 2
            and math.hypot(float(ent["center"][0]), float(ent["center"][1])) <= 1e-6
            for ent in translated
        )
        profile_frame = (
            None if is_centered_circular else {"u_axis": list(prof_xdir), "v_axis": list(prof_ydir)}
        )
    else:
        profile_frame = None

    op_dict: dict[str, Any] = {
        "op": "sweep",
        "label": node_id,
        "trajectory": path_id,
        "profile": profile_ents,
        "mode": "cut" if node.get("operation", "boss") == "cut" else "add",
        "new_body": new_body,
    }
    if profile_frame is not None:
        op_dict["profile_frame"] = profile_frame
    ops.append(op_dict)
    op_nodes.append(node_id)
    produced.append(node_id)
    used_labels.add(node_id)


def _on_prism_boundary(nodes: list[dict[str, Any]], pos: int) -> bool:
    """Automatic direction is safe only on a proven outer end of a simple prism."""
    if pos != 3:
        return False
    base, boss, section, cut = nodes[:4]
    if (
        boss.get("type") != "extrude"
        or boss.get("operation") != "boss"
        or boss.get("sketch") != base.get("id")
        or cut.get("sketch") != section.get("id")
        or boss.get("end") != "blind"
        or boss.get("reversed")
        or not is_positive_number(boss.get("depth"))
        or any(k in boss for k in ("from_offset", "depth2", "through"))
        or "from_offset" in cut
    ):
        return False
    first = _sketch_local_frame_mm(base)
    second = _sketch_local_frame_mm(section)
    if not first or not second:
        return False
    normal = vec_cross(first[1], first[2])
    if abs(vec_dot(normal, vec_cross(second[1], second[2]))) < 1 - 1e-10:
        return False
    distance = vec_dot(normal, [b - a for a, b in zip(first[0], second[0])])
    return min(abs(distance), abs(distance - m_to_mm(boss["depth"]))) < 1e-6


def _selected_circle_profile(sketch: dict[str, Any], anchors: Any) -> list[dict[str, Any]]:
    """Resolve interior-point or legacy SW boundary-midpoint anchors in the sketch frame."""
    frame = _sketch_local_frame_mm(sketch)
    if not frame or not isinstance(anchors, list) or not anchors:
        raise ValueError("region_anchors and a sketch frame are required")
    from creo_mechdog.crosscad.regions import _is_interior_anchor, select_regions

    if any(_is_interior_anchor(a) for a in anchors):
        return select_regions(sketch["profile"], anchors, frame)
    origin, u, v = frame
    normal = vec_cross(u, v)
    circles = [e for e in sketch["profile"] if not e.get("construction")]
    if not circles or any(e["kind"] != "circle" for e in circles):
        return select_regions(sketch["profile"], anchors, frame)
    centers = [[m_to_mm(e.get(k, 0)) for k in ("cx", "cy")] for e in circles]
    radii = [
        m_to_mm(e["diameter"]) / 2 if e.get("diameter") is not None else m_to_mm(e["radius"])
        for e in circles
    ]
    eps = 0.001  # max projected error of a 3D point rounded to 1 micrometre
    for i, center in enumerate(centers):
        if any(math.dist(center, centers[j]) <= radii[i] + radii[j] + eps for j in range(i)):
            raise ValueError("nested, touching or overlapping circular regions")
    selected = set()
    for a in anchors:
        if (
            not isinstance(a, dict)
            or not is_vec3(a.get("center"))
            or a.get("edge_count") != 1
            or not is_positive_number(a.get("perimeter"))
        ):
            raise ValueError("a circular anchor requires center, edge_count=1 and perimeter")
        delta = [x - y for x, y in zip(pt3_m_to_mm(a["center"]), origin)]
        pt = [vec_dot(delta, u), vec_dot(delta, v)]
        matches = [
            i
            for i, radius in enumerate(radii)
            if abs(math.dist(pt, centers[i]) - radius) <= eps
            and abs(m_to_mm(a["perimeter"]) - math.tau * radius) <= eps
        ]
        if abs(vec_dot(delta, normal)) > eps or len(matches) != 1 or matches[0] in selected:
            raise ValueError("ambiguous, repeated or off-plane region anchor")
        selected.add(matches[0])
    return [circles[i] for i in sorted(selected)]


def _mirror_row(node: dict[str, Any], nodes: list[dict[str, Any]]) -> bool:
    """Only a terminal mirror of a complete, one-dimensional row and its blind boss."""
    if len(nodes) < 3 or node is not nodes[-1] or not isinstance(node.get("plane"), dict):
        return False
    seed, row = nodes[-3:-1]
    plane = node["plane"]
    return (
        row.get("type") == "linear_pattern"
        and not set(row) - {"id", "type", "feature", "direction", "spacing", "count", "flip"}
        and seed.get("type") == "extrude"
        and seed.get("operation") == "boss"
        and seed.get("end") == "blind"
        and row.get("feature") == seed["id"]
        and not set(seed) - {"id", "type", "operation", "sketch", "depth", "end", "reversed"}
        and len(node["features"]) == 2
        and set(node["features"]) == {row["id"], seed["id"]}
        and plane.get("datum") in DATUM_TO_NORMAL_VEC
        and not plane.get("offset")
        and not plane.get("face")
    )


def _ir_node_is_solid_additive(n: dict[str, Any]) -> bool:
    ntype = n.get("type")
    if ntype in ("box", "thicken", "rib"):
        return True
    if n.get("mode", "add") in ("cut", "surface") or n.get("operation") == "cut":
        return False
    if n.get("is_surface") is True:
        return False
    if ntype == "extrude":
        return n.get("operation", "boss") == "boss"
    if ntype in ("revolve", "sweep", "loft"):
        return n.get("operation", "boss") in ("boss", "add")
    return False


def _prior_solid_body_aliases(
    prior_nodes: list[dict[str, Any]],
) -> dict[str, set[str]] | None:
    """Track surviving solid bodies as canonical creator label -> resolving label aliases.

    In Creo, body references resolve through any feature in that body's history
    (ProSolidBodyFeaturesGet), so cut feature labels and combine/boolean_bodies labels
    also identify the surviving target body. Returns None whenever a body-set or label
    fact cannot be proven statically (fail closed).
    """
    bodies: dict[str, set[str]] = {}
    non_solid_types = {
        "sketch",
        "sketch_3d",
        "helix",
        "knit_surface",
        "shell",
        "fillet",
        "chamfer",
        "hole",
        "trim_surface",
        "surface_cut",
        "var_fillet",
    }

    def _canon(label_ref: str) -> str | None:
        hits = [k for k, aliases in bodies.items() if label_ref == k or label_ref in aliases]
        return hits[0] if len(hits) == 1 else None

    for n in prior_nodes:
        if not isinstance(n, dict) or not isinstance(n.get("id"), str):
            continue
        ntype = n.get("type")
        nid = n["id"]
        if not isinstance(ntype, str):
            return None
        if ntype in non_solid_types or ntype.startswith("surface_"):
            continue
        if ntype in ("move_copy_body", "mirror", "mirror_body"):
            return None
        if _ir_node_is_solid_additive(n):
            new_body = n.get("merge_result") is False or n.get("new_body") is True
            if not bodies or new_body:
                bodies[nid] = {nid}
            elif len(bodies) == 1:
                next(iter(bodies.values())).add(nid)
        elif n.get("mode") == "cut" or n.get("operation") == "cut":
            if not bodies:
                return None
            if len(bodies) == 1:
                next(iter(bodies.values())).add(nid)
        elif ntype in ("combine", "boolean_bodies"):
            keep_tools = n.get("keep_tools") is True
            if ntype == "combine":
                main_ref: Any = n.get("main_body")
                tool_refs: Any = n.get("tool_bodies")
            else:
                targets = n.get("targets")
                main_ref = (
                    targets[0].get("label")
                    if isinstance(targets, list)
                    and len(targets) == 1
                    and isinstance(targets[0], dict)
                    else None
                )
                tool_refs = (
                    [r.get("label") if isinstance(r, dict) else r for r in n["tools"]]
                    if isinstance(n.get("tools"), list)
                    else None
                )
            if (
                not isinstance(main_ref, str)
                or not isinstance(tool_refs, list)
                or not tool_refs
                or any(not isinstance(t, str) for t in tool_refs)
            ):
                return None
            main_c = _canon(main_ref)
            tool_cs = [_canon(t) for t in tool_refs]
            if main_c is None or any(tc is None or tc == main_c for tc in tool_cs):
                return None
            kept_aliases = set(bodies[main_c]) | {nid, main_ref}
            if not keep_tools:
                for tc in {tc for tc in tool_cs if isinstance(tc, str)}:
                    if tc != main_c:
                        bodies.pop(tc, None)
            bodies[main_c] = kept_aliases
        else:
            return None
    return bodies


def _prior_active_solid_bodies(prior_nodes: list[dict[str, Any]]) -> set[str] | None:
    """Conservatively track surviving canonical solid body labels before a node."""
    aliases = _prior_solid_body_aliases(prior_nodes)
    return set(aliases) if aliases is not None else None


_MIRRORABLE_THICKEN_SOURCE_TYPES = frozenset(
    {
        "surface_planar",
        "surface_fill",
        "surface_sweep",
    }
)


def _lower_mirror_thicken_replay(
    node: dict[str, Any],
    target_node: dict[str, Any],
    plane_in: dict[str, Any],
    prior_nodes: list[dict[str, Any]],
    prior_ops: list[dict[str, Any]],
    sketch_nodes: dict[str, dict[str, Any]],
    used_labels: set[str],
) -> tuple[list[dict[str, Any]], str]:
    """Lower mirror_body(target=thicken, merge_solids=False) to deterministic replay ops.

    Replays the mirrored upstream un-trimmed source sheet directly from its native
    surface creation op (mirrored sketch(es) + sweep(mode='surface') or surface_fill),
    then mirrors the trim sketch + keep point and re-trims via native surface_trim
    (FEAT-241 curtain) when needed, and thickens symmetrically with new_body=True.
    Never mirrors a surface_trim label or relies on PRO_FEAT_SRF_MDL quilt mirror
    (which returns ProError -1 for quilt sheets on Creo 10).
    """
    import copy

    from creo_mechdog.plan_mirror import _mirror_entity

    node_id = node["id"]
    if not (target_node.get("merge_result") is False or target_node.get("new_body") is True):
        raise SurfaceGap(
            "Source thicken is not an independent body (missing merge_result=false / new_body=true), "
            "so mirroring only it into a separate body is not provably equivalent.",
            "Set merge_result=false on the source thicken so it is an independent body, or "
            "rebuild the mirrored side via a native creo_execute_plan stage.",
        )
    side = target_node.get("side")
    if side != "both":
        raise SurfaceGap(
            f"Source thicken side={side!r} is one-sided; mirrored sheet side thickness direction is "
            "kernel-determined, so one-sided thickness direction is not guessed.",
            "Use side='both' (symmetric) for thickens mirrored through C1, or run the mirror "
            "in a native creo_execute_plan stage and verify thickness direction.",
        )
    thickness = target_node.get("thickness")
    if not is_positive_number(thickness):
        raise SurfaceGap(
            "Source thicken thickness is invalid.", "Provide positive thickness in meters."
        )

    surf_ref = target_node.get("surface")
    prior_by_id = {n.get("id"): n for n in prior_nodes if isinstance(n.get("id"), str)}
    surf_node = prior_by_id.get(surf_ref) if isinstance(surf_ref, str) else None
    if surf_node is None:
        raise SurfaceGap(
            f"Source thicken surface {surf_ref!r} was not found among earlier nodes.",
            "Ensure thicken.surface references an earlier quilt-producing node.",
        )

    trim_node: dict[str, Any] | None = None
    trim_sk: dict[str, Any] | None = None
    trim_pick_mm: list[float] | None = None
    if surf_node.get("type") == "trim_surface":
        trim_node = surf_node
        picks = trim_node.get("pick_points")
        if (
            trim_node.get("mutual", False) is not False
            or trim_node.get("sew_surface", False) is not False
            or trim_node.get("keep_or_remove", "keep") != "keep"
            or trim_node.get("keep", True) is not True
            or not isinstance(picks, list)
            or len(picks) != 1
            or not is_vec3(picks[0])
        ):
            raise SurfaceGap(
                "Upstream trim_surface uses non-default region selection.",
                "Only ordinary keep trim with one pick_points entry is replayed on the mirrored side.",
            )
        tool_id = trim_node.get("trim_tool")
        sk = sketch_nodes.get(tool_id) if isinstance(tool_id, str) else None
        trim_pos = next(
            (i for i, n in enumerate(prior_nodes) if n.get("id") == trim_node.get("id")), None
        )
        tool_prior = (
            any(
                n.get("id") == tool_id and n.get("type") == "sketch" for n in prior_nodes[:trim_pos]
            )
            if trim_pos is not None
            else False
        )
        if sk is None or sk.get("type") != "sketch" or not tool_prior:
            raise SurfaceGap(
                "Upstream trim_surface tool is not an earlier 2D sketch.",
                "trim_tool must reference an earlier 2D sketch id for mirrored trim replay.",
            )
        trim_sk = sk
        trim_pick_mm = pt3_m_to_mm(picks[0])
        base_surf_id = resolve_trim_target_sheet_id(
            trim_node, prior_nodes[:trim_pos] if trim_pos is not None else prior_nodes
        )
    else:
        base_surf_id = str(surf_ref)

    base_surf_node = prior_by_id.get(base_surf_id)
    base_type = base_surf_node.get("type") if base_surf_node is not None else None
    if base_type not in _MIRRORABLE_THICKEN_SOURCE_TYPES:
        raise SurfaceGap(
            f"Upstream surface {base_surf_id!r} of type {base_type!r} is not supported by sheet-op mirror replay.",
            "C1 thicken mirror replay supports upstream surface_sweep / surface_planar / surface_fill "
            "source sheets (replayed via mirrored sketch/surface ops, never via surface_trim label). "
            "For other source sheet types use a cross-stage native mirror of the source surface feature.",
        )

    datum = plane_in.get("datum")
    offset_mm = m_to_mm(float(plane_in.get("offset") or 0.0))
    n_vec = list(DATUM_TO_NORMAL_VEC[datum])

    def reflect_pt_mm(pt_mm: list[float]) -> list[float]:
        d = vec_dot(pt_mm, n_vec) - offset_mm
        return [float(pt_mm[i]) - 2.0 * d * n_vec[i] for i in range(3)]

    def reflect_vec(v: list[float]) -> list[float]:
        d = vec_dot(v, n_vec)
        return [float(v[i]) - 2.0 * d * n_vec[i] for i in range(3)]

    def mirror_native_sketch(sk_op: dict[str, Any], new_label: str) -> dict[str, Any]:
        pl = sk_op.get("plane")
        entities = sk_op.get("entities")
        if (
            not isinstance(pl, dict)
            or not is_vec3(pl.get("origin"))
            or not is_vec3(pl.get("u_axis"))
            or not is_vec3(pl.get("v_axis"))
            or not isinstance(entities, list)
            or not entities
        ):
            raise SurfaceGap(
                f"Source sketch {sk_op.get('label')!r} lacks explicit plane or entities for mirroring.",
                "Use a source surface built from explicit-frame sketches or mirror in a native plan stage.",
            )
        u_new = reflect_vec([float(c) for c in pl["u_axis"]])
        v_new = [-c for c in reflect_vec([float(c) for c in pl["v_axis"]])]
        n_new = [
            u_new[1] * v_new[2] - u_new[2] * v_new[1],
            u_new[2] * v_new[0] - u_new[0] * v_new[2],
            u_new[0] * v_new[1] - u_new[1] * v_new[0],
        ]
        mir_sk = {
            k: copy.deepcopy(v)
            for k, v in sk_op.items()
            if k not in ("label", "plane", "entities", "arc_direction_resolved")
        }
        mir_sk["label"] = new_label
        mir_sk["plane"] = {
            "origin": [float(c) for c in reflect_pt_mm([float(c) for c in pl["origin"]])],
            "u_axis": u_new,
            "v_axis": v_new,
            "normal": n_new,
        }
        norm_sk_ents = normalized_entities(entities) or entities
        mir_sk["entities"] = [_mirror_entity(ent, False, True) for ent in norm_sk_ents]
        mir_sk["dimensioning"] = "coordinates"
        return mir_sk

    prior_ops_by_label = {
        op["label"]: op
        for op in prior_ops
        if isinstance(op, dict) and isinstance(op.get("label"), str)
    }
    native_src = prior_ops_by_label.get(base_surf_id)
    replay_ops: list[dict[str, Any]] = []
    mir_surf_label = make_unique_label(node_id, "_msrf", used_labels)
    used_labels.add(mir_surf_label)

    if (
        isinstance(native_src, dict)
        and native_src.get("op") == "sweep"
        and native_src.get("mode") == "surface"
        and isinstance(native_src.get("trajectory"), str)
        and isinstance(prior_ops_by_label.get(native_src["trajectory"]), dict)
    ):
        traj_sk = prior_ops_by_label[native_src["trajectory"]]
        mir_traj_label = make_unique_label(node_id, "_mtraj", used_labels)
        mir_traj_sk = mirror_native_sketch(traj_sk, mir_traj_label)
        replay_ops.append(mir_traj_sk)
        mir_swp = copy.deepcopy(native_src)
        mir_swp["label"] = mir_surf_label
        mir_swp["trajectory"] = mir_traj_label
        mir_swp["mode"] = "surface"
        pf = native_src.get("profile_frame")
        if (
            isinstance(native_src.get("profile"), list)
            and isinstance(pf, dict)
            and is_vec3(pf.get("u_axis"))
            and is_vec3(pf.get("v_axis"))
        ):
            mir_swp["profile_frame"] = {
                "u_axis": reflect_vec([float(c) for c in pf["u_axis"]]),
                "v_axis": [-c for c in reflect_vec([float(c) for c in pf["v_axis"]])],
            }
            raw_prof = native_src["profile"]
            norm_prof = normalized_entities(raw_prof) or raw_prof
            mir_swp["profile"] = [_mirror_entity(ent, False, True) for ent in norm_prof]
            mir_swp.pop("sketch", None)
        elif (
            isinstance(native_src.get("sketch"), str) and native_src["sketch"] in prior_ops_by_label
        ):
            prof_sk = prior_ops_by_label[native_src["sketch"]]
            mir_prof_label = make_unique_label(node_id, "_mprof", used_labels)
            replay_ops.append(mirror_native_sketch(prof_sk, mir_prof_label))
            mir_swp["sketch"] = mir_prof_label
            mir_swp.pop("profile", None)
            mir_swp.pop("profile_frame", None)
        else:
            raise SurfaceGap(
                f"Source sweep {base_surf_id!r} lacks inline profile/profile_frame or a sketch label.",
                "Mirror this surface sheet in a native plan stage instead of C1 thicken replay.",
            )
        replay_ops.append(mir_swp)
    elif (
        isinstance(native_src, dict)
        and native_src.get("op") == "surface_fill"
        and isinstance(native_src.get("sketch"), str)
        and isinstance(prior_ops_by_label.get(native_src["sketch"]), dict)
    ):
        bound_sk = prior_ops_by_label[native_src["sketch"]]
        mir_bound_label = make_unique_label(node_id, "_mbnd", used_labels)
        replay_ops.append(mirror_native_sketch(bound_sk, mir_bound_label))
        mir_fill = copy.deepcopy(native_src)
        mir_fill["label"] = mir_surf_label
        mir_fill["sketch"] = mir_bound_label
        replay_ops.append(mir_fill)
    else:
        raise SurfaceGap(
            f"Upstream surface {base_surf_id!r} did not produce a replayable sweep(mode='surface') or surface_fill op.",
            "Mirror this source surface in a native stage (cross-plan feature mirror or mirrored sketch rebuild).",
        )

    quilt_label = mir_surf_label
    strategy = "mirror_replay_source_sheet_then_thicken"
    if trim_node is not None and trim_sk is not None and trim_pick_mm is not None:
        frame = trim_sk.get("frame")
        if not isinstance(frame, dict) and isinstance(trim_sk.get("ref"), dict):
            frame = trim_sk["ref"].get("frame")
        if (
            not isinstance(frame, dict)
            or not is_vec3(frame.get("origin"))
            or not is_vec3(frame.get("xdir"))
            or not is_vec3(frame.get("ydir"))
        ):
            raise SurfaceGap(
                "Trim tool sketch lacks an explicit origin/xdir/ydir frame for exact mirroring.",
                "Provide an explicit sketch frame on the trim tool sketch, or use a native plan stage.",
            )
        entities, sk_gaps, _ = map_sketch_profile(trim_sk["profile"], node_id=trim_sk["id"])
        norm_entities = normalized_entities(entities)
        if sk_gaps or not norm_entities:
            raise SurfaceGap(
                f"Trim tool sketch {trim_sk['id']!r} profile could not be normalized for mirroring.",
                "Fix trim tool sketch profile primitives so the mirrored sketch is well-defined.",
            )
        mir_entities = [_mirror_entity(ent, False, True) for ent in norm_entities]
        mir_plane = {
            "origin": reflect_pt_mm(pt3_m_to_mm(frame["origin"])),
            "u_axis": reflect_vec([float(c) for c in frame["xdir"]]),
            "v_axis": [-c for c in reflect_vec([float(c) for c in frame["ydir"]])],
        }
        mir_keep_mm = reflect_pt_mm(trim_pick_mm)
        mir_sk_label = make_unique_label(node_id, "_msk", used_labels)
        mir_trim_label = make_unique_label(node_id, "_mtr", used_labels)
        replay_ops.append(
            {
                "op": "sketch",
                "label": mir_sk_label,
                "plane": mir_plane,
                "dimensioning": "coordinates",
                "endpoint_policy": "weld",
                "max_endpoint_move_mm": 0.01,
                "entities": mir_entities,
            }
        )
        replay_ops.append(
            {
                "op": "surface_trim",
                "label": mir_trim_label,
                "target": {"kind": "quilt_feature", "label": mir_surf_label},
                "tool": {"kind": "sketch", "label": mir_sk_label},
                "keep_near_point": mir_keep_mm,
            }
        )
        quilt_label = mir_trim_label
        strategy = "mirror_replay_source_sheet_mirror_trim_sketch_retrim_then_thicken"

    replay_ops.append(
        {
            "op": "thicken",
            "label": node_id,
            "reference": {"kind": "quilt_feature", "label": quilt_label},
            "thickness": m_to_mm(thickness) * 2.0,
            "side": "symmetric",
            "mode": "add",
            "new_body": True,
        }
    )
    return replay_ops, strategy


def _compile_node(
    node: dict[str, Any],
    *,
    pos: int,
    by_type: dict[str, dict[str, Any]],
    node_types: dict[str, str],
    nodes_order: dict[str, int],
    graph_nodes: list[dict[str, Any]],
    sketch_nodes: dict[str, dict[str, Any]],
    helix_specs: dict[str, dict[str, Any]],
    used_labels: set[str],
    gaps: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    skip_sw_datum_flip: bool = False,
    canonical_datum: bool = False,
    catia_source: bool = False,
    point_hole_into_material: bool = False,
    prior_compiled_ops: list[dict[str, Any]] | None = None,
    profile_13: bool = False,
    apply_sketch_intent: bool = True,
    sketch_intent_metas: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Compile one validated SW graph node to Creo operation dicts."""
    node_id = str(node["id"])
    ntype = str(node["type"])
    ops: list[dict[str, Any]] = []
    op_nodes: list[str] = []
    produced: list[str] = []

    if ntype in ("loft", "surface_loft", "surface_fill") and any(
        node.get(key)
        for key in (
            "support",
            "supports",
            "support_surface",
            "support_surfaces",
            "boundary_conditions",
        )
    ):
        _add_gap(
            gaps,
            node_id=node_id,
            node_type=ntype,
            code="GAP_EXT_PRECONDITION_FAILED",
            message="Cannot certify support contact and boundary conditions offline.",
            hint="Verify support contact and continuity before rebuilding natively.",
        )
        return ops, op_nodes, produced

    if ntype not in _CORE_COMPILED_NODES:
        meta = by_type.get(ntype, {})
        code = meta.get("gap_reason_code") or "GAP_UNSUPPORTED_NODE_V1"
        tier = meta.get("tier", "Ext")
        hint = (
            f"Node '{ntype}' (tier={tier}) is not auto-compiled by C1. "
            f"See docs/interop/MECHDOG_EXCHANGE_PROFILE.md or mapping_matrix.json for preconditions."
        )
        _add_gap(
            gaps,
            node_id=node_id,
            node_type=ntype,
            code=code,
            message=f"Node type '{ntype}' (tier={tier}) is outside the C1 deterministic compiler.",
            hint=hint,
        )
        return ops, op_nodes, produced

    if ntype == "sketch":
        frame = node.get("frame")
        ref = node.get("ref") if isinstance(node.get("ref"), dict) else {}
        if frame is None:
            frame = ref.get("frame")
        entities, sk_gaps, sk_warnings = map_sketch_profile(node["profile"], node_id=node_id)
        for g in sk_gaps:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code=g["code"],
                message=g["message"],
                hint=g.get("hint", "Rewrite sketch primitive to supported form."),
            )
        warnings.extend(sk_warnings)
        if not sk_gaps:
            plane_spec = frame_to_analytic_plane(frame)
            origin_point_ref: dict[str, Any] | None = None
            attach_ref = ref.get("attach") if isinstance(ref.get("attach"), dict) else None
            face_ref = ref.get("face")
            if attach_ref is not None:
                # RFC-003 P0-A5-2: associative downstream sketch attachment via
                # ProDtmPnt(PRO_DTMPNT_CONSTR_TYPE_RATIO) + ProDtmPln + origin_point lock.
                att_kind = str(attach_ref.get("kind") or "")
                curve_id = str(attach_ref.get("curve") or "")
                raw_at = attach_ref.get("at", 0.0)
                if raw_at == "start":
                    ratio = 0.0
                elif raw_at == "end":
                    ratio = 1.0
                else:
                    ratio = float(raw_at)
                pt_label = make_unique_label(node_id, "_pt", used_labels)
                pt_name = make_unique_label(node_id, "_p0", used_labels)
                ops.append(
                    {
                        "op": "datum_points",
                        "label": pt_label,
                        "on_curve": [
                            {
                                "name": pt_name,
                                "curve": {"kind": "sketch_curves", "label": curve_id},
                                "ratio": ratio,
                            }
                        ],
                    }
                )
                op_nodes.append(node_id)
                produced.append(pt_label)
                origin_point_ref = {"kind": "datum_point_feature", "label": pt_label}
                frame_normal = normalize_vec3(vec_cross(frame["xdir"], frame["ydir"]))
                if att_kind == "curve_normal":
                    dp_label = make_unique_label(node_id, "_pl", used_labels)
                    ops.append(
                        {
                            "op": "datum_plane",
                            "label": dp_label,
                            "reference": {
                                "kind": "normal_to_curve",
                                "curve": {"kind": "sketch_curves", "label": curve_id},
                                "point": {"kind": "datum_point_feature", "label": pt_label},
                                "normal": frame_normal,
                            },
                        }
                    )
                    op_nodes.append(node_id)
                    produced.append(dp_label)
                    final_dp_label = dp_label
                else:
                    # point_on_curve: parallel to initial frame orientation through pt_label,
                    # plus optional normal_offset along +frame_normal.
                    if abs(abs(frame_normal[0]) - 1.0) <= 1e-6:
                        orient_ref: dict[str, Any] = {"kind": "datum_plane", "axis": "x"}
                    elif abs(abs(frame_normal[1]) - 1.0) <= 1e-6:
                        orient_ref = {"kind": "datum_plane", "axis": "y"}
                    elif abs(abs(frame_normal[2]) - 1.0) <= 1e-6:
                        orient_ref = {"kind": "datum_plane", "axis": "z"}
                    elif abs(frame_normal[2]) <= 1e-6:
                        # Normal lies in world XY plane -> rotate YZ plane around Z axis.
                        ax_label = make_unique_label(node_id, "_az", used_labels)
                        ops.append(
                            {
                                "op": "datum_axis",
                                "label": ax_label,
                                "references": [
                                    {"kind": "datum_plane", "axis": "x"},
                                    {"kind": "datum_plane", "axis": "y"},
                                ],
                            }
                        )
                        op_nodes.append(node_id)
                        produced.append(ax_label)
                        ang_deg = math.degrees(math.atan2(frame_normal[1], frame_normal[0]))
                        dir_pl_label = make_unique_label(node_id, "_dp", used_labels)
                        ops.append(
                            {
                                "op": "datum_plane",
                                "label": dir_pl_label,
                                "reference": {"kind": "datum_plane", "axis": "x"},
                                "angle": ang_deg,
                                "axis": {"kind": "datum_axis_feature", "label": ax_label},
                            }
                        )
                        op_nodes.append(node_id)
                        produced.append(dir_pl_label)
                        orient_ref = {"kind": "datum_feature", "label": dir_pl_label}
                    else:
                        # General 3D oblique normal: 3-point orientation helper plane.
                        o_mm = pt3_m_to_mm(frame["origin"])
                        u_v = [float(c) for c in frame["xdir"]]
                        v_v = [float(c) for c in frame["ydir"]]
                        ori_pts_lbl = make_unique_label(node_id, "_op", used_labels)
                        p0_n = make_unique_label(node_id, "_o0", used_labels)
                        p1_n = make_unique_label(node_id, "_o1", used_labels)
                        p2_n = make_unique_label(node_id, "_o2", used_labels)
                        ops.append(
                            {
                                "op": "datum_points",
                                "label": ori_pts_lbl,
                                "points": [
                                    {"name": p0_n, "position": o_mm},
                                    {
                                        "name": p1_n,
                                        "position": [o_mm[i] + 10.0 * u_v[i] for i in range(3)],
                                    },
                                    {
                                        "name": p2_n,
                                        "position": [o_mm[i] + 10.0 * v_v[i] for i in range(3)],
                                    },
                                ],
                            }
                        )
                        op_nodes.append(node_id)
                        produced.append(ori_pts_lbl)
                        dir_pl_label = make_unique_label(node_id, "_dp", used_labels)
                        ops.append(
                            {
                                "op": "datum_plane",
                                "label": dir_pl_label,
                                "reference": {
                                    "kind": "through_points",
                                    "points": [p0_n, p1_n, p2_n],
                                },
                            }
                        )
                        op_nodes.append(node_id)
                        produced.append(dir_pl_label)
                        orient_ref = {"kind": "datum_feature", "label": dir_pl_label}
                    thru_pl = make_unique_label(node_id, "_tp", used_labels)
                    ops.append(
                        {
                            "op": "datum_plane",
                            "label": thru_pl,
                            "reference": {
                                "kind": "parallel_through_point",
                                "plane": orient_ref,
                                "point": {"kind": "datum_point_feature", "label": pt_label},
                                "normal": frame_normal,
                            },
                        }
                    )
                    op_nodes.append(node_id)
                    produced.append(thru_pl)
                    norm_off_mm = m_to_mm(float(attach_ref.get("normal_offset", 0.0)))
                    if abs(norm_off_mm) > 1e-6:
                        off_pl = make_unique_label(node_id, "_pl", used_labels)
                        ops.append(
                            {
                                "op": "datum_plane",
                                "label": off_pl,
                                "reference": {"kind": "datum_feature", "label": thru_pl},
                                "offset": norm_off_mm,
                            }
                        )
                        op_nodes.append(node_id)
                        produced.append(off_pl)
                        final_dp_label = off_pl
                    else:
                        final_dp_label = thru_pl
                plane_spec = {
                    "reference": {"kind": "datum_feature", "label": final_dp_label},
                    **plane_spec,
                }
            elif (
                isinstance(face_ref, dict)
                and face_ref.get("kind") == "plane"
                and is_vec3(face_ref.get("near"))
            ):
                plane_spec = {
                    "reference": surface_anchor_to_ref(face_ref),
                    **plane_spec,
                }

            # RFC-003 P0-A5-1: explicit driving_radius constraints & unique radius dim
            sk_constraints: list[dict[str, Any]] = []
            sk_dimensions: list[dict[str, Any]] = []
            has_driving_arc = False
            for pidx, prim in enumerate(node["profile"]):
                if prim.get("kind") not in ("arc", "arc_3point"):
                    continue
                if prim.get("driving_radius") is not True:
                    continue
                has_driving_arc = True
                ent_name = f"e{pidx + 1}"
                if prim["kind"] == "arc":
                    cx_mm = m_to_mm(float(prim["cx"]))
                    cy_mm = m_to_mm(float(prim["cy"]))
                    x1_mm = m_to_mm(float(prim["x1"]))
                    y1_mm = m_to_mm(float(prim["y1"]))
                    x2_mm = m_to_mm(float(prim["x2"]))
                    y2_mm = m_to_mm(float(prim["y2"]))
                    r_mm = math.hypot(x1_mm - cx_mm, y1_mm - cy_mm)
                    a1 = math.atan2(y1_mm - cy_mm, x1_mm - cx_mm)
                    a2 = math.atan2(y2_mm - cy_mm, x2_mm - cx_mm)
                    if int(prim["dir"]) > 0:
                        sweep = (a2 - a1) % math.tau
                        if sweep <= 1e-10:
                            sweep = math.tau
                        amid = a1 + 0.5 * sweep
                    else:
                        sweep = (a1 - a2) % math.tau
                        if sweep <= 1e-10:
                            sweep = math.tau
                        amid = a1 - 0.5 * sweep
                    xm_mm = cx_mm + r_mm * math.cos(amid)
                    ym_mm = cy_mm + r_mm * math.sin(amid)
                    sweep_deg = math.degrees(sweep)
                else:
                    from creo_mechdog.crosscad.sketch_map import _circumcircle_2d

                    x1_mm, y1_mm = m_to_mm(float(prim["x1"])), m_to_mm(float(prim["y1"]))
                    xm_mm, ym_mm = m_to_mm(float(prim["xm"])), m_to_mm(float(prim["ym"]))
                    x2_mm, y2_mm = m_to_mm(float(prim["x2"])), m_to_mm(float(prim["y2"]))
                    cc = _circumcircle_2d((x1_mm, y1_mm), (xm_mm, ym_mm), (x2_mm, y2_mm))
                    if cc is None:
                        continue
                    cx_mm, cy_mm, r_mm = cc
                    if prim.get("lock_center") is True:
                        if abs(cx_mm) <= 1e-4:
                            cx_mm = 0.0
                        if abs(cy_mm) <= 1e-4:
                            cy_mm = 0.0
                        r_mm = math.hypot(x1_mm - cx_mm, y1_mm - cy_mm)
                        if pidx < len(entities) and entities[pidx].get("type") == "arc":
                            entities[pidx]["center"] = [cx_mm, cy_mm]
                            entities[pidx]["radius"] = r_mm
                    a1 = math.atan2(y1_mm - cy_mm, x1_mm - cx_mm)
                    am = math.atan2(ym_mm - cy_mm, xm_mm - cx_mm)
                    a2 = math.atan2(y2_mm - cy_mm, x2_mm - cx_mm)
                    ccw_m = (am - a1) % math.tau
                    ccw_2 = (a2 - a1) % math.tau
                    sweep = ccw_2 if ccw_m < ccw_2 else ((a1 - a2) % math.tau)
                    sweep_deg = math.degrees(sweep)

                lock_angles = prim.get("lock_angles", True) is not False
                if lock_angles:
                    ray1_name = f"r{pidx + 1}a"
                    ray2_name = f"r{pidx + 1}b"
                    entities.append(
                        {
                            "type": "line",
                            "name": ray1_name,
                            "start": [cx_mm, cy_mm],
                            "end": [x1_mm, y1_mm],
                            "construction": True,
                        }
                    )
                    entities.append(
                        {
                            "type": "line",
                            "name": ray2_name,
                            "start": [cx_mm, cy_mm],
                            "end": [x2_mm, y2_mm],
                            "construction": True,
                        }
                    )
                    sk_constraints.extend(
                        [
                            {
                                "type": "coincident",
                                "refs": [
                                    {"entity": ray1_name, "point": "start"},
                                    {"entity": ent_name, "point": "center"},
                                ],
                            },
                            {
                                "type": "coincident",
                                "refs": [
                                    {"entity": ray1_name, "point": "end"},
                                    {"entity": ent_name, "point": "start"},
                                ],
                            },
                            {
                                "type": "coincident",
                                "refs": [
                                    {"entity": ray2_name, "point": "start"},
                                    {"entity": ent_name, "point": "center"},
                                ],
                            },
                            {
                                "type": "coincident",
                                "refs": [
                                    {"entity": ray2_name, "point": "end"},
                                    {"entity": ent_name, "point": "end"},
                                ],
                            },
                        ]
                    )
                    if abs(y1_mm - cy_mm) <= 1e-6:
                        sk_constraints.append(
                            {"type": "horizontal", "refs": [{"entity": ray1_name}]}
                        )
                    elif abs(x1_mm - cx_mm) <= 1e-6:
                        sk_constraints.append({"type": "vertical", "refs": [{"entity": ray1_name}]})
                    if abs(x2_mm - cx_mm) <= 1e-6:
                        sk_constraints.append({"type": "vertical", "refs": [{"entity": ray2_name}]})
                    elif abs(y2_mm - cy_mm) <= 1e-6:
                        sk_constraints.append(
                            {"type": "horizontal", "refs": [{"entity": ray2_name}]}
                        )
                    elif 0.01 < sweep_deg < 179.99:
                        sk_dimensions.append(
                            {
                                "name": f"ang_{pidx + 1}",
                                "type": "angle",
                                "refs": [{"entity": ray1_name}, {"entity": ray2_name}],
                                "value": sweep_deg,
                                "position": [
                                    cx_mm + 0.35 * (xm_mm - cx_mm),
                                    cy_mm + 0.35 * (ym_mm - cy_mm),
                                ],
                            }
                        )
                sk_dimensions.append(
                    {
                        "name": f"rad_{pidx + 1}",
                        "type": "radius",
                        "refs": [{"entity": ent_name}],
                        "value": r_mm,
                        "position": [
                            cx_mm + 0.65 * (xm_mm - cx_mm),
                            cy_mm + 0.65 * (ym_mm - cy_mm),
                        ],
                    }
                )

            has_spline_ent = any(e.get("type") == "spline" for e in entities)
            intent_sandbox_active = False
            raw_ir_has_intent = bool(node.get("constraints") or node.get("dimensions"))
            if (
                apply_sketch_intent
                and not has_driving_arc
                and node.get("sketch_mode") != "profile_only"
                and raw_ir_has_intent
            ):
                mapped_c, mapped_d, intent_meta = map_sketch_intent(
                    node,
                    entities,
                    node_id=node_id,
                    warnings=warnings,
                )
                if sketch_intent_metas is not None:
                    sketch_intent_metas.append(intent_meta)
                if mapped_c or mapped_d:
                    sk_constraints = mapped_c
                    sk_dimensions = mapped_d
                    intent_sandbox_active = True

            # FEAT-269 / RFC-003: driving-radius arcs, interpolating splines, or
            # unattached single-arc/single-slot sketches use autodim. Sketches with
            # an associative origin_point (without driving_radius or spline) MUST use
            # coordinates so every vertex is dimensioned relative to csid (locked to
            # origin_point) rather than fixed world datum planes.
            # Phase 8: when intent_sandbox_active is true, use dimensioning='auto'
            # with intent_sandbox=True and disable_autodim=True so two-stage placement
            # and per-item rollback run without autodim fabricating design intent.
            if intent_sandbox_active:
                sk_dimensioning = "auto"
            else:
                sk_dimensioning = (
                    "autodim"
                    if has_driving_arc
                    or has_spline_ent
                    or (
                        origin_point_ref is None
                        and len(entities) == 1
                        and entities[0].get("type") in ("arc", "slot")
                    )
                    else "coordinates"
                )
            sk_op: dict[str, Any] = {
                "op": "sketch",
                "label": node_id,
                "plane": plane_spec,
                "dimensioning": sk_dimensioning,
                "endpoint_policy": "weld",
                "max_endpoint_move_mm": 0.01,
                "entities": entities,
            }
            if origin_point_ref is not None:
                sk_op["origin_point"] = origin_point_ref
            if sk_constraints:
                sk_op["constraints"] = sk_constraints
            if sk_dimensions:
                sk_op["dimensions"] = sk_dimensions
            if intent_sandbox_active:
                sk_op["intent_sandbox"] = True
                sk_op["intent_rollback_tol_mm"] = PHASE8_ROLLBACK_TOL_MM
                sk_op["disable_autodim"] = True
            ops.append(sk_op)
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)

    elif ntype == "box":
        ref = node.get("ref") if isinstance(node.get("ref"), dict) else {}
        if ref.get("face") is not None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="box on a ref.face anchor is not lowered automatically in M1.",
                hint="Expand to sketch (with explicit frame) + extrude.",
            )
            return ops, op_nodes, produced
        datum = ref.get("datum", "front")
        offset_m = float(ref.get("offset", 0.0))
        hw = float(node["width"]) * 500.0
        hd = float(node["depth"]) * 500.0
        height_mm = m_to_mm(node["height"])
        sk_label = make_unique_label(node_id, "_sk", used_labels)
        plane = sw_datum_to_analytic_plane(datum, offset_m)
        ops.append(
            {
                "op": "sketch",
                "label": sk_label,
                "plane": plane,
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "rect",
                        "min": [-hw, -hd],
                        "max": [hw, hd],
                    }
                ],
            }
        )
        op_nodes.append(node_id)
        produced.append(sk_label)
        ops.append(
            {
                "op": "extrude",
                "label": node_id,
                "sketch": sk_label,
                "mode": "add",
                "depth_type": "blind",
                "depth": height_mm,
                "direction": "positive",
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "extrude":
        selected_label = None
        if node.get("region_indices") is not None or node.get("region_anchors") is not None:
            try:
                if node.get("region_indices") is not None:
                    raise ValueError("region_indices are not portable between CAD kernels")
                sketch = sketch_nodes[node["sketch"]]
                from creo_mechdog.crosscad.regions import profile_has_overlapping_regions

                has_overlap = profile_has_overlapping_regions(sketch["profile"])
                selected = _selected_circle_profile(sketch, node["region_anchors"])
                if selected != sketch["profile"] or has_overlap:
                    selected_label = make_unique_label(
                        node_id, "_region", used_labels | set(nodes_order)
                    )
                    used_labels.add(selected_label)
                    entities, issues, _ = map_sketch_profile(selected, node_id=selected_label)
                    if issues:
                        raise ValueError("selected region mapping failed")
                    ops.append(
                        {
                            "op": "sketch",
                            "label": selected_label,
                            "dimensioning": "coordinates",
                            "endpoint_policy": "weld",
                            "max_endpoint_move_mm": 0.01,
                            "plane": frame_to_analytic_plane(
                                sketch.get("frame") or sketch["ref"]["frame"]
                            ),
                            "entities": entities,
                        }
                    )
                    op_nodes.append(node_id)
                    produced.append(selected_label)
            except (ValueError, KeyError, ArithmeticError, TypeError) as exc:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=f"extrude region selection: {exc}",
                    hint="Provide unique geometric anchors or isolate the selected contours.",
                )
                return ops, op_nodes, produced
        elif node.get("sketch") in sketch_nodes:
            from creo_mechdog.crosscad.regions import profile_has_overlapping_regions

            if profile_has_overlapping_regions(sketch_nodes[node["sketch"]]["profile"]):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=(
                        f"extrude '{node_id}' references an overlapping multi-region sketch "
                        "without region_anchors."
                    ),
                    hint=(
                        "Provide explicit geometric region_anchors (point_2d/point_3d inside "
                        "the intended region) or split the sketch into non-overlapping loops."
                    ),
                )
                return ops, op_nodes, produced

        mode = "add" if node["operation"] == "boss" else "cut"
        end = node.get("end")
        if node.get("both_sides") is True and (
            end == "through_all"
            or node.get("through") is True
            or node.get("depth") in ("through_all", "through")
        ):
            end = "through_all_both"
        has_explicit_reversed = "reversed" in node and node.get("reversed") is not None
        reversed_flag = bool(node.get("reversed", False))
        # FEAT-247 / BUG-363: align explicit reversed against SW canonical datum normal
        # only when the IR follows SW canonical datum convention (never flip Creo-exported
        # IRs whose reversed flag is already relative to sketch frame.xdir x frame.ydir).
        if has_explicit_reversed and not skip_sw_datum_flip and node.get("sketch") in sketch_nodes:
            sk_node = sketch_nodes[node["sketch"]]
            sk_ref = sk_node.get("ref") if isinstance(sk_node.get("ref"), dict) else {}
            sk_datum = sk_ref.get("datum")
            sk_frame = (
                sk_node.get("frame")
                if isinstance(sk_node.get("frame"), dict)
                else sk_ref.get("frame")
            )
            if (
                sk_datum in DATUM_TO_NORMAL_VEC
                and isinstance(sk_frame, dict)
                and is_vec3(sk_frame.get("xdir"))
                and is_vec3(sk_frame.get("ydir"))
            ):
                f_normal = vec_cross(sk_frame["xdir"], sk_frame["ydir"])
                d_normal = DATUM_TO_NORMAL_VEC[sk_datum]
                dot_fd = vec_dot(f_normal, d_normal)
                if dot_fd < -0.99:
                    raw_offset = sk_ref.get("offset", 0.0)
                    sk_offset = float(raw_offset) if is_finite_number(raw_offset) else 0.0
                    # BUG-367: On an outward offset face (e.g. SW 0.26.6 motor.n5/n6:
                    # datum='front', offset=-0.01, f_normal=-Z), reversed is already
                    # relative to the outward sketch frame normal. Flipping it sends
                    # the boss inward with zero added volume.
                    # A first boss cannot be supported by an existing solid face.
                    # Its offset is a datum location, not evidence of face support.
                    datum_boss = mode == "add" and all(
                        prev.get("type") in ("sketch", "plane", "axis")
                        for prev in graph_nodes[:pos]
                    )
                    if (
                        not canonical_datum
                        and not datum_boss
                        and abs(sk_offset) > 1e-12
                        and sk_offset * dot_fd > 0.0
                    ):
                        warnings.append(
                            {
                                "code": "CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT",
                                "node_id": node_id,
                                "sketch": node.get("sketch"),
                                "datum": sk_datum,
                                "offset_m": sk_offset,
                                "input_reversed": reversed_flag,
                                "direction": "negative" if reversed_flag else "positive",
                                "message": (
                                    f"Sketch '{node.get('sketch')}' sits on an outward offset plane "
                                    f"(ref.datum='{sk_datum}', offset={sk_offset} m) whose frame "
                                    f"normal points outward; kept explicit reversed={reversed_flag} "
                                    f"relative to sketch frame normal "
                                    f"(direction='{'negative' if reversed_flag else 'positive'}')."
                                ),
                            }
                        )
                    else:
                        orig_reversed = reversed_flag
                        reversed_flag = not reversed_flag
                        warnings.append(
                            {
                                "code": "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED",
                                "node_id": node_id,
                                "sketch": node.get("sketch"),
                                "datum": sk_datum,
                                "input_reversed": orig_reversed,
                                "calibrated_reversed": not orig_reversed,
                                "aligned_direction": "negative" if reversed_flag else "positive",
                                "message": (
                                    f"Sketch '{node.get('sketch')}' frame normal opposes ref.datum="
                                    f"'{sk_datum}'; explicit reversed={orig_reversed} was flipped to "
                                    f"direction='{'negative' if reversed_flag else 'positive'}' per SW "
                                    "canonical datum convention. Set extrude_direction_basis='sketch_frame' "
                                    "on the IR graph or pass datum_frame_policy='as_given' on "
                                    "creo_execute_ir to keep reversed relative to sketch.frame."
                                ),
                            }
                        )
        direction = "negative" if reversed_flag else "positive"
        # Exported boundary cuts can have either flag. Inside the body both sides may
        # contain material, so never replace an explicit direction with a box heuristic.
        is_through_all_cut = (
            end == "through_all"
            or node.get("through") is True
            or node.get("depth") in ("through_all", "through")
        )
        use_into_material = (
            mode == "cut"
            and end not in ("mid_plane", "through_all_both")
            and (
                not has_explicit_reversed
                or (is_through_all_cut and _on_prism_boundary(graph_nodes, pos))
            )
        )
        op_dict: dict[str, Any] = {
            "op": "extrude",
            "label": node_id,
            "sketch": selected_label or node["sketch"],
            "mode": mode,
        }

        if end == "mid_plane":
            op_dict["depth_type"] = "blind"
            op_dict["direction"] = "symmetric"
            op_dict["depth"] = m_to_mm(node["depth"])
        elif end in ("through_all", "through_all_both"):
            if mode != "cut":
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message="Creo through_all is supported for cut extrusions only.",
                    hint="Convert boss through_all to blind extrude with explicit depth.",
                )
                return ops, op_nodes, produced
            op_dict["depth_type"] = "through_all"
            if end == "through_all_both":
                op_dict["direction"] = "symmetric"
            elif use_into_material:
                op_dict["into_material"] = True
            else:
                op_dict["direction"] = direction
        elif end == "up_to_next":
            op_dict["depth_type"] = "to_next"
            if use_into_material:
                op_dict["into_material"] = True
            else:
                op_dict["direction"] = direction
        elif end == "up_to_surface":
            up_to = node.get("up_to") or {}
            face = up_to.get("face")
            if not isinstance(face, dict) or not is_vec3(face.get("near")):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_NON_PORTABLE_INDEX_SELECTOR",
                    message="extrude up_to_surface requires a geometric face anchor (near).",
                    hint="Replace up_to.face.face_index with a resolved near [x,y,z] coordinate.",
                )
                return ops, op_nodes, produced
            op_dict["depth_type"] = "to_surface"
            if use_into_material:
                op_dict["into_material"] = True
            else:
                op_dict["direction"] = direction
            if face.get("is_datum_plane") is True and is_vec3(face.get("dir")):
                fdir = [float(v) for v in face["dir"]]
                fnear_mm = [float(v) * 1000.0 for v in face["near"]]
                # Map axis-aligned datum stop planes to canonical FRONT/TOP/RIGHT offsets
                # so B-side rebuild creates the stop datum before executing to_surface.
                canon_axes = (
                    ("RIGHT", (1.0, 0.0, 0.0), 0),
                    ("TOP", (0.0, 1.0, 0.0), 1),
                    ("FRONT", (0.0, 0.0, 1.0), 2),
                )
                norm_len = math.sqrt(fdir[0] ** 2 + fdir[1] ** 2 + fdir[2] ** 2)
                matched_plane: tuple[str, float] | None = None
                if norm_len > 1e-9:
                    un = (fdir[0] / norm_len, fdir[1] / norm_len, fdir[2] / norm_len)
                    for pname, pvec, ax_i in canon_axes:
                        dot = un[0] * pvec[0] + un[1] * pvec[1] + un[2] * pvec[2]
                        if abs(abs(dot) - 1.0) <= 1e-4:
                            matched_plane = (pname, fnear_mm[ax_i])
                            break
                if matched_plane is not None:
                    pname, offset_mm = matched_plane
                    dtm_label = f"{node_id}_dtm"[:28]
                    ops.append(
                        {
                            "op": "datum_plane",
                            "label": dtm_label,
                            "reference": {"kind": "datum_plane", "name": pname},
                            "offset": round(offset_mm, 6),
                        }
                    )
                    op_nodes.append(node_id)
                    op_dict["to_surface_ref"] = {"kind": "datum_feature", "label": dtm_label}
                else:
                    op_dict["to_surface_ref"] = surface_anchor_to_ref(face)
            else:
                op_dict["to_surface_ref"] = surface_anchor_to_ref(face)
        elif end in ("offset_from_surface", "up_to_body"):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message=f"extrude end='{end}' is not lowered in M1 Core compiler.",
                hint="Convert to blind/to_surface extrude with explicit depth or face anchor.",
            )
            return ops, op_nodes, produced
        else:
            # blind or omitted
            if node.get("through") is True or node.get("depth") in ("through_all", "through"):
                if mode != "cut":
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_UNSUPPORTED_SUBMODE",
                        message="Creo through_all is supported for cut extrusions only.",
                        hint="Use explicit blind depth for boss extrusions.",
                    )
                    return ops, op_nodes, produced
                op_dict["depth_type"] = "through_all"
                if use_into_material:
                    op_dict["into_material"] = True
                else:
                    op_dict["direction"] = direction
            else:
                op_dict["depth_type"] = "blind"
                if use_into_material:
                    op_dict["into_material"] = True
                else:
                    op_dict["direction"] = direction
                op_dict["depth"] = m_to_mm(node["depth"])

        if node.get("depth2") is not None or node.get("end2") is not None:
            end2 = node.get("end2")
            if end2 in (None, "blind"):
                if is_positive_number(node.get("depth2")):
                    op_dict["depth2"] = m_to_mm(node["depth2"])
                    if end2 == "blind":
                        op_dict["depth2_type"] = "blind"
                elif end2 == "blind":
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_UNSUPPORTED_SUBMODE",
                        message="extrude end2='blind' requires positive finite depth2 (meters).",
                        hint="Provide positive depth2 or change end2.",
                    )
                    return ops, op_nodes, produced
            elif end2 == "up_to_next":
                op_dict["depth2_type"] = "to_next"
            elif end2 == "up_to_surface":
                up_to2 = node.get("up_to2") if isinstance(node.get("up_to2"), dict) else {}
                face2 = up_to2.get("face")
                if not isinstance(face2, dict) or not is_vec3(face2.get("near")):
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_UNSUPPORTED_SUBMODE",
                        message="extrude end2='up_to_surface' requires a resolved face anchor.",
                        hint="Provide up_to2.face.near or convert end2 to 'blind' with depth2.",
                    )
                    return ops, op_nodes, produced
                op_dict["depth2_type"] = "to_surface"
                op_dict["depth2_surface_ref"] = surface_anchor_to_ref(face2)
            else:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=f"extrude end2={end2!r} is not natively supported in Creo.",
                    hint="Use end2='blind', 'up_to_next', or 'up_to_surface'.",
                )
                return ops, op_nodes, produced
        if node.get("from_offset") is not None:
            sign = -1.0 if node.get("from_offset_reverse") else 1.0
            op_dict["start_offset"] = sign * m_to_mm(node["from_offset"])
        if node.get("flip_side_to_cut") is True:
            op_dict["cut_side"] = "outside"
        if node.get("draft_angle") is not None and float(node["draft_angle"]) > 0.0:
            if node.get("thin") is True:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message="Creo extrude cannot combine draft_angle with thin wall.",
                    hint="Apply draft as a separate feature after the thin extrude.",
                )
                return ops, op_nodes, produced
            deg = rad_to_deg(node["draft_angle"])
            op_dict["draft_angle"] = deg if node.get("draft_outward") else -deg
        if node.get("thin") is True:
            thin_type = node.get("thin_type")
            t1_mm = m_to_mm(node["thin_thickness"])
            if thin_type == "two_direction":
                t2_mm = m_to_mm(node["thin_thickness2"])
                if abs(t1_mm - t2_mm) <= 1e-6:
                    op_dict["thin"] = t1_mm + t2_mm
                    op_dict["thin_side"] = "both"
                else:
                    # RFC-004 P0-1b: declarative dual one-sided thin extrude lowering
                    # for asymmetric two_direction wall thicknesses (t1 != t2).
                    # Live-calibrated on Creo 10.0.0.0 (P0-1b): for a CCW closed profile,
                    # side_two offsets outward (+t1) and side_one offsets inward (-t2).
                    first_lbl = make_unique_label(node_id, "_t1", used_labels)
                    op1 = copy.deepcopy(op_dict)
                    op1["label"] = first_lbl
                    op1["thin"] = t1_mm
                    op1["thin_side"] = "side_two"
                    if mode == "add" and (
                        node.get("merge_result") is False or node.get("new_body") is True
                    ):
                        op1["new_body"] = True
                    op2 = copy.deepcopy(op_dict)
                    op2["label"] = node_id
                    op2["thin"] = t2_mm
                    op2["thin_side"] = "side_one"
                    warnings.append(
                        {
                            "code": "CROSSCAD_TWO_DIRECTION_THIN_LOWERED",
                            "node_id": node_id,
                            "thin_thickness1_mm": t1_mm,
                            "thin_thickness2_mm": t2_mm,
                            "lowered_labels": [first_lbl, node_id],
                            "message": (
                                f"Asymmetric two_direction thin extrude '{node_id}' "
                                f"({t1_mm:g}/{t2_mm:g} mm) lowered declaratively into two "
                                f"opposite single-sided thin extrudes ({first_lbl}, {node_id})."
                            ),
                        }
                    )
                    ops.extend([op1, op2])
                    op_nodes.extend([node_id, node_id])
                    produced.extend([first_lbl, node_id])
                    used_labels.add(first_lbl)
                    used_labels.add(node_id)
                    return ops, op_nodes, produced
            else:
                thin_side, err_msg = _thin_side_map(thin_type)
                if err_msg is not None:
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_UNSUPPORTED_SUBMODE",
                        message=err_msg,
                        hint="Use one_direction, opposite_direction, mid_plane, or two_direction thin extrude.",
                    )
                    return ops, op_nodes, produced
                op_dict["thin"] = t1_mm
                op_dict["thin_side"] = thin_side
        if mode == "add" and (node.get("merge_result") is False or node.get("new_body") is True):
            op_dict["new_body"] = True

        ops.append(op_dict)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "revolve":
        rev_type = node.get("revolve_type", "one_direction")
        if rev_type == "two_direction":
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="revolve_type='two_direction' is not lowered in M1 Core compiler.",
                hint="Split into two one_direction revolves or use mid_plane.",
            )
            return ops, op_nodes, produced
        mode = "add" if node.get("operation", "boss") == "boss" else "cut"
        angle_deg = rad_to_deg(node["angle"]) if node.get("angle") is not None else 360.0
        direction = (
            "symmetric"
            if rev_type == "mid_plane"
            else ("negative" if node.get("reversed") else "positive")
        )

        axis_obj: dict[str, Any]
        if node.get("axis") is not None:
            ax = node["axis"]
            axis_mm = (pt2_m_to_mm([ax["x1"], ax["y1"]]), pt2_m_to_mm([ax["x2"], ax["y2"]]))
            axis_obj = {
                "kind": "sketch_points",
                "start_mm": list(axis_mm[0]),
                "end_mm": list(axis_mm[1]),
            }
        else:
            axis_ref = node.get("axis_ref")
            datums: list[str] | None = None
            if isinstance(axis_ref, dict) and isinstance(axis_ref.get("datums"), list):
                datums = list(axis_ref["datums"])
            elif isinstance(axis_ref, str) and axis_ref.strip().upper() in WORLD_AXIS_TO_DATUMS:
                datums = list(WORLD_AXIS_TO_DATUMS[axis_ref.strip().upper()])
            if datums is None:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=f"Unsupported revolve axis_ref: {axis_ref!r}.",
                    hint="Provide a 2D axis segment, 'X'/'Y'/'Z', or {datums: [d1, d2]}.",
                )
                return ops, op_nodes, produced
            ax_label = _emit_datum_axis(datums, node_id, used_labels, ops, op_nodes, produced)
            axis_obj = {"kind": "datum_axis_feature", "label": ax_label}

        op_dict = {
            "op": "revolve",
            "label": node_id,
            "sketch": node["sketch"],
            "mode": mode,
            "angle": angle_deg,
            "direction": direction,
            "axis": axis_obj,
        }
        if node.get("thin") is True:
            thin_side, err_msg = _thin_side_map(node.get("thin_type"))
            if err_msg is not None:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=err_msg,
                    hint="Use one_direction, opposite_direction, or mid_plane thin revolve.",
                )
                return ops, op_nodes, produced
            op_dict["thin"] = m_to_mm(node["thin_thickness"])
            op_dict["thin_side"] = thin_side
        if mode == "add" and (node.get("merge_result") is False or node.get("new_body") is True):
            op_dict["new_body"] = True
        ops.append(op_dict)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "fillet":
        if node.get("face_sets") is not None:
            fsets = node.get("face_sets")
            can_lower_full_round = (
                isinstance(fsets, list)
                and len(fsets) == 3
                and all(
                    isinstance(fs, list)
                    and len(fs) == 1
                    and isinstance(fs[0], dict)
                    and is_vec3(fs[0].get("near"))
                    for fs in fsets
                )
            )
            if not can_lower_full_round:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=(
                        "full_round fillet requires 3 single-face sets with geometric 'near' "
                        "anchors [side1, center_replace, side2]."
                    ),
                    hint=(
                        "Supply 3 single-face anchors with near [x,y,z] coordinates or use "
                        "constant-radius fillet with geometric edge anchors."
                    ),
                )
                return ops, op_nodes, produced
            # SW face_sets order is [side1, center_replace, side2];
            # Creo PRO_ROUND_REF_SURF_SURF expects [surface1, surface2, replace_surface].
            s_side1 = surface_anchor_to_ref(fsets[0][0])
            s_center = surface_anchor_to_ref(fsets[1][0])
            s_side2 = surface_anchor_to_ref(fsets[2][0])
            ops.append(
                {
                    "op": "round",
                    "label": node_id,
                    "surface_type": "full_round",
                    "references": [{"surfaces": [s_side1, s_side2, s_center]}],
                }
            )
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)
            return ops, op_nodes, produced
        conic_type = node.get("conic_type")
        conic_rho_val: float | None = None
        if conic_type not in (None, 0):
            raw_rho = node.get("conic_rho")
            if conic_type == 1 and is_finite_number(raw_rho) and 0.05 <= float(raw_rho) <= 0.95:
                conic_rho_val = float(raw_rho)
            else:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=(
                        "Unsupported conic fillet parameters; Creo requires conic_type=1 "
                        "with conic_rho in [0.05, 0.95]."
                    ),
                    hint="Use circular constant-radius fillet or conic_type=1 with conic_rho in [0.05, 0.95].",
                )
                return ops, op_nodes, produced
        refs = _compile_edge_refs(node, node_id=node_id, node_type=ntype, gaps=gaps)
        if not refs:
            return ops, op_nodes, produced
        op_dict = {
            "op": "round",
            "label": node_id,
            "size": m_to_mm(node["radius"]),
            "references": refs,
            "prefilter_g1": True,
        }
        if conic_rho_val is not None:
            op_dict["conic_rho"] = conic_rho_val
        op_dict["propagate"] = (
            "chain" if node.get("propagate_tangent", True) is not False else "single"
        )
        if len(refs) > 10:
            op_dict["reference_mode"] = "single_feature"
            op_dict["on_reference_failure"] = "skip_failed"
            warnings.append(
                {
                    "code": "CROSSCAD_LARGE_FILLET_BATCH",
                    "node_id": node_id,
                    "message": (
                        f"Fillet '{node_id}' has {len(refs)} edge references; compiled with "
                        "reference_mode='single_feature' and on_reference_failure='skip_failed' "
                        "to prevent a single tangent or conflicting edge from rolling back the batch."
                    ),
                }
            )
        ops.append(op_dict)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "chamfer":
        ctype = node.get("chamfer_type", "distance_angle")
        if ctype == "distance_distance":
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="Asymmetric distance_distance chamfer (d1_d2) is Ext tier and requires explicit reference_surface.",
                hint="Use equal-distance / distance_angle chamfer or supply Creo reference_surface explicitly.",
            )
            return ops, op_nodes, produced
        refs = _compile_edge_refs(node, node_id=node_id, node_type=ntype, gaps=gaps)
        if not refs:
            return ops, op_nodes, produced
        angle_deg = rad_to_deg(node["angle"]) if node.get("angle") is not None else 45.0
        op_dict = {
            "op": "chamfer",
            "label": node_id,
            "size": m_to_mm(node["distance"]),
            "references": refs,
        }
        if abs(angle_deg - 45.0) <= 1e-6:
            op_dict["chamfer_type"] = "equal_distance"
        else:
            op_dict["chamfer_type"] = "distance_angle"
            op_dict["angle_deg"] = angle_deg
            op_dict["angle_reference"] = "auto_planar_neighbor"
        op_dict["propagate"] = (
            "chain" if node.get("propagate_tangent", True) is not False else "single"
        )
        # FEAT-267: when propagate_tangent=true and all listed edges form a single
        # coplanar closed filleted loop (equal counts of line + circle edges sharing a
        # constant principal plane coordinate), passing every edge creates N separate
        # tangent-propagating chamfer sets that collide on the same loop in Creo 10.
        # Collapse to one straight seed edge with propagate='chain'.
        if op_dict["propagate"] == "chain" and len(refs) > 1:
            raw_edges = node.get("edges") or []
            if len(raw_edges) == len(refs) and all(
                isinstance(e, dict)
                and e.get("kind") in ("line", "circle")
                and is_vec3(e.get("near"))
                for e in raw_edges
            ):
                line_indices = [i for i, e in enumerate(raw_edges) if e.get("kind") == "line"]
                circle_indices = [i for i, e in enumerate(raw_edges) if e.get("kind") == "circle"]
                if line_indices and len(line_indices) == len(circle_indices):
                    nears = [[float(c) for c in e["near"]] for e in raw_edges]
                    coplanar = any(
                        max(pt[ax] for pt in nears) - min(pt[ax] for pt in nears) <= 1e-6
                        for ax in range(3)
                    )
                    if coplanar:
                        op_dict["references"] = [refs[line_indices[0]]]
        ops.append(op_dict)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "hole":
        if any(
            node.get(k) is not None for k in ("counterbore", "countersink", "standard", "hole_type")
        ):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="Counterbore/countersink/legacy-standard holes are Ext tier and not auto-lowered in M1.",
                hint="Use a simple drilled hole, hole.thread (Profile 1.4), or specify Creo standard hole parameters explicitly.",
            )
            return ops, op_nodes, produced
        diam_mm = m_to_mm(node["diameter"])
        thread_spec = node.get("thread")
        if isinstance(thread_spec, dict):
            # RFC-003 P0-A2: map hole.thread to native ProHole.h standard tapped hole
            # (PRO_E_HLE_ADD_THREAD / THRDSERIS / THRDDEPTH) when matching ISO table.
            from creo_mechdog.hole_standards import (
                _ISO_METRIC_COARSE,
                SERIES_ISO_METRIC_COARSE,
                resolve_standard_hole,
            )

            desig = str(thread_spec.get("designation") or "").strip()
            major_mm = m_to_mm(float(thread_spec["major_diameter"]))
            pitch_mm = m_to_mm(float(thread_spec["pitch"]))
            matched_size: str | None = None
            for sz_key, row in _ISO_METRIC_COARSE.items():
                if (
                    desig.lower() == str(row["fastener_id"]).lower()
                    or desig.upper() == sz_key
                    or (
                        abs(float(row["nominal_diameter_mm"]) - major_mm) <= 1e-3
                        and abs(float(row["pitch_mm"]) - pitch_mm) <= 1e-3
                    )
                ):
                    matched_size = sz_key
                    break
            if matched_size is not None and (
                node.get("point") is not None or isinstance(node.get("points"), list)
            ):
                pts_list = (
                    [node["point"]] if node.get("point") is not None else list(node["points"])
                )
                ax = normalize_vec3(node["axis"])
                face_nrm = [-ax[0], -ax[1], -ax[2]]
                is_through = node.get("through") is True
                if not is_through and thread_spec.get("through_thread") is not True:
                    # CrossCAD-IR blind holes define a flat-bottom cylinder (diameter x depth)
                    # without a 118-deg drill tip cone; Creo standard_hole always appends a
                    # 118-deg drill cone. Emit a flat-bottom hole + internal cosmetic_thread
                    # so solid volume matches the IR spec while keeping native PRO_FEAT_THREAD.
                    depth_mm = m_to_mm(float(node["depth"]))
                    thread_depth_mm = m_to_mm(float(thread_spec["depth"]))
                    ref_up = [1.0, 0.0, 0.0] if abs(ax[0]) < 0.9 else [0.0, 1.0, 0.0]
                    ortho = normalize_vec3(vec_cross(ax, ref_up))
                    r_mm = diam_mm / 2.0
                    for idx_p, pt in enumerate(pts_list):
                        lbl = (
                            node_id
                            if len(pts_list) == 1
                            else make_unique_label(node_id, f"_{idx_p + 1}", used_labels)
                        )
                        pt_mm = pt3_m_to_mm(pt)
                        hole_op: dict[str, Any] = {
                            "op": "hole",
                            "label": lbl,
                            "diameter": diam_mm,
                            "depth": depth_mm,
                            "placement": {
                                "kind": "point_on_face",
                                "point_mm": pt_mm,
                                "normal": face_nrm,
                            },
                        }
                        ops.append(hole_op)
                        op_nodes.append(node_id)
                        produced.append(lbl)
                        used_labels.add(lbl)

                        ct_lbl = make_unique_label(lbl, "_th", used_labels)
                        wall_pt = [
                            pt_mm[i] + ax[i] * (0.5 * depth_mm) + ortho[i] * r_mm for i in range(3)
                        ]
                        start_pt = [pt_mm[i] + ortho[i] * (r_mm + 1.0) for i in range(3)]
                        ct_op: dict[str, Any] = {
                            "op": "cosmetic_thread",
                            "label": ct_lbl,
                            "surface": {
                                "kind": "geometry_selector",
                                "target": "surface",
                                "points_mm": [wall_pt],
                                "tolerance_mm": 0.5,
                                "axis": list(ax),
                                "radius_mm": r_mm,
                                "coaxial": "any",
                            },
                            "start_ref": {
                                "kind": "geometry_selector",
                                "target": "surface",
                                "points_mm": [start_pt],
                                "tolerance_mm": 0.5,
                                "axis": list(face_nrm),
                            },
                            "thread_diameter": major_mm,
                            "depth": thread_depth_mm,
                            "flip": True,
                        }
                        ops.append(ct_op)
                        op_nodes.append(node_id)
                        produced.append(ct_lbl)
                        used_labels.add(ct_lbl)
                    return ops, op_nodes, produced
                row = resolve_standard_hole(SERIES_ISO_METRIC_COARSE, matched_size)
                std_block: dict[str, Any] = {
                    "series": row["series"],
                    "size": row["size"],
                    "fastener_id": row["fastener_id"],
                    "nominal_diameter_mm": row["nominal_diameter_mm"],
                    "tap_drill_mm": row["tap_drill_diameter_mm"],
                    "thread_depth_limit_mm": row["thread_depth_limit_mm"],
                }
                if thread_spec.get("through_thread") is True:
                    std_block["through_thread"] = True
                else:
                    std_block["thread_depth"] = m_to_mm(float(thread_spec["depth"]))
                for idx_p, pt in enumerate(pts_list):
                    lbl = (
                        node_id
                        if len(pts_list) == 1
                        else make_unique_label(node_id, f"_{idx_p + 1}", used_labels)
                    )
                    hole_op: dict[str, Any] = {
                        "op": "hole",
                        "label": lbl,
                        "placement": {
                            "kind": "point_on_face",
                            "point_mm": pt3_m_to_mm(pt),
                            "normal": face_nrm,
                        },
                        "standard": dict(std_block),
                    }
                    if not is_through:
                        hole_op["depth"] = m_to_mm(float(node["depth"]))
                    ops.append(hole_op)
                    op_nodes.append(node_id)
                    produced.append(lbl)
                    used_labels.add(lbl)
                return ops, op_nodes, produced
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message=f"hole.thread designation {desig!r} is not in Creo's verified ISO metric hole chart.",
                hint="Use an ISO metric coarse thread (M3..M12) or emit a plain hole + cosmetic_thread.",
            )
            return ops, op_nodes, produced
        if node.get("points") is not None:
            # RFC-003 P1-A1: multi-point coplanar same-parameter hole.points[].
            pts_list = node["points"]
            sk_label = make_unique_label(node_id, "_sk", used_labels)
            plane = normal_to_analytic_plane(pts_list[0], node["axis"])
            o_mm = plane["origin"]
            u_vec = plane["u_axis"]
            v_vec = plane["v_axis"]
            circles: list[dict[str, Any]] = []
            for idx_p, pt in enumerate(pts_list):
                p_mm = pt3_m_to_mm(pt)
                delta = [p_mm[i] - o_mm[i] for i in range(3)]
                cu = vec_dot(delta, u_vec)
                cv = vec_dot(delta, v_vec)
                circles.append(
                    {
                        "type": "circle",
                        "name": f"c{idx_p + 1}",
                        "center": [cu, cv],
                        "radius": diam_mm / 2.0,
                    }
                )
            ops.append(
                {
                    "op": "sketch",
                    "label": sk_label,
                    "plane": plane,
                    "dimensioning": "coordinates",
                    "entities": circles,
                }
            )
            op_nodes.append(node_id)
            produced.append(sk_label)
            ext_op_mp: dict[str, Any] = {
                "op": "extrude",
                "label": node_id,
                "sketch": sk_label,
                "mode": "cut",
            }
            if node.get("through") is True:
                ext_op_mp["depth_type"] = "through_all"
                ext_op_mp["both_sides"] = True
            else:
                ext_op_mp["direction"] = "negative"
                ext_op_mp["depth_type"] = "blind"
                ext_op_mp["depth"] = m_to_mm(node["depth"])
            ops.append(ext_op_mp)
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)
            return ops, op_nodes, produced
        if node.get("point") is not None:
            # Mode C: 3D point + axis -> circle sketch + cut extrude.
            sk_label = make_unique_label(node_id, "_sk", used_labels)
            plane = normal_to_analytic_plane(node["point"], node["axis"])
            ops.append(
                {
                    "op": "sketch",
                    "label": sk_label,
                    "plane": plane,
                    "dimensioning": "coordinates",
                    "entities": [
                        {
                            "type": "circle",
                            "name": "c1",
                            "center": [0.0, 0.0],
                            "radius": diam_mm / 2.0,
                        }
                    ],
                }
            )
            op_nodes.append(node_id)
            produced.append(sk_label)
            ext_op: dict[str, Any] = {
                "op": "extrude",
                "label": node_id,
                "sketch": sk_label,
                "mode": "cut",
            }
            if node.get("through") is True:
                ext_op["depth_type"] = "through_all"
                # Through-all point/axis holes cut through both sides of the fixed
                # placement plane so (1) either-side inward axes cut material without
                # needing into_material (BUG-389) and (2) thickening the host boss
                # beyond hole.point (e.g. mvp_02 pad_1.depth 10 -> 16 mm) preserves
                # through_holes=true in L4 edits.
                ext_op["both_sides"] = True
            else:
                ext_op["direction"] = "negative"
                ext_op["depth_type"] = "blind"
                ext_op["depth"] = m_to_mm(node["depth"])
            ops.append(ext_op)
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)
        elif isinstance(node.get("on"), dict):
            # Mode B: planar hole on datum (+offset) or surface anchor.
            on = node["on"]
            if on.get("face") is not None:
                face = on["face"]
                if not isinstance(face, dict) or not is_vec3(face.get("near")):
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_NON_PORTABLE_INDEX_SELECTOR",
                        message="hole.on.face requires a geometric near coordinate.",
                        hint="Provide near [x,y,z] instead of face_index.",
                    )
                    return ops, op_nodes, produced
                placement = surface_anchor_to_ref(face)
                ref1_axis, ref2_axis = "x", "y"
            else:
                datum = on["datum"]
                offset_m = float(on.get("offset", 0.0))
                placement = _emit_datum_plane(
                    datum, offset_m, node_id, used_labels, ops, op_nodes, produced
                )
                ref1_axis, ref2_axis = DATUM_ORTHO_AXES[datum]
            ctr = node["center"]
            op_dict = {
                "op": "hole",
                "label": node_id,
                "placement": placement,
                "reference1": {"kind": "datum_plane", "axis": ref1_axis},
                "reference2": {"kind": "datum_plane", "axis": ref2_axis},
                "offset1": m_to_mm(ctr[0]),
                "offset2": m_to_mm(ctr[1]),
                "diameter": diam_mm,
            }
            if node.get("through") is not True:
                op_dict["depth"] = m_to_mm(node["depth"])
            ops.append(op_dict)
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)
        else:
            # Mode A: legacy ref.node_face
            ref = node.get("ref") or {}
            nf = ref.get("node_face") or {}
            ops.append(
                {
                    "op": "hole",
                    "label": node_id,
                    "placement": {
                        "kind": "feature_face",
                        "feature": nf["node"],
                        "face": nf["selector"],
                    },
                    "reference1": {"kind": "datum_plane", "axis": "x"},
                    "reference2": {"kind": "datum_plane", "axis": "y"},
                    "offset1": 0.0,
                    "offset2": 0.0,
                    "diameter": diam_mm,
                }
            )
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)

    elif ntype == "shell":
        remove_surfaces: list[dict[str, Any]] = []
        for idx, rf in enumerate(node.get("remove_faces") or []):
            if not isinstance(rf, dict) or not is_vec3(rf.get("near")):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_NON_PORTABLE_INDEX_SELECTOR",
                    message=f"shell.remove_faces[{idx}] uses non-portable face_index.",
                    hint="Provide geometric face anchors ({near: [x,y,z]}) instead of face indices.",
                )
                return ops, op_nodes, produced
            remove_surfaces.append(surface_anchor_to_ref(rf))
        ops.append(
            {
                "op": "shell",
                "label": node_id,
                "thickness": m_to_mm(node["thickness"]),
                "remove_surfaces": remove_surfaces,
                "outward": bool(node.get("outward", False)),
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "mirror":
        plane_in = node["plane"]
        if plane_in.get("face") is not None:
            face = plane_in["face"]
            if not isinstance(face, dict) or not is_vec3(face.get("near")):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_NON_PORTABLE_INDEX_SELECTOR",
                    message="mirror.plane.face requires a geometric near coordinate.",
                    hint="Provide near [x,y,z] instead of face_index.",
                )
                return ops, op_nodes, produced
            plane_ref = surface_anchor_to_ref(face)
            # Coordinate mirrors can be replayed across an axis-aligned face at zero.
            normal = face.get("normal")
            if is_vec3(normal):
                for i, axis in enumerate(("x", "y", "z")):
                    if (
                        abs(abs(normal[i]) - 1) < 1e-10
                        and abs(face["near"][i]) < 1e-12
                        and all(abs(normal[j]) < 1e-10 for j in range(3) if j != i)
                    ):
                        plane_ref = {"kind": "datum_plane", "axis": axis}
        else:
            datum = plane_in["datum"]
            offset_m = float(plane_in.get("offset", 0.0))
            plane_ref = _emit_datum_plane(
                datum, offset_m, node_id, used_labels, ops, op_nodes, produced
            )
        bodies_in = node.get("bodies")
        if bodies_in is not None:
            if isinstance(bodies_in, list) and len(bodies_in) == 1:
                warnings.append(
                    {
                        "code": "CROSSCAD_MIRROR_BODIES_AS_PART",
                        "node_id": node_id,
                        "message": (
                            f"Mirror '{node_id}' specifies bodies={bodies_in!r}; lowered to "
                            "Creo whole-part mirror ({kind:'part'}). Accurate for single-body "
                            "parts; verify result if the model contains multiple bodies."
                        ),
                    }
                )
                ops.append(
                    {
                        "op": "mirror",
                        "label": node_id,
                        "plane": plane_ref,
                        "references": [{"kind": "part"}],
                        "keep_original": True,
                    }
                )
                op_nodes.append(node_id)
                produced.append(node_id)
                used_labels.add(node_id)
                return ops, op_nodes, produced
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message=(
                    "mirror with multiple bodies[] is not auto-lowered in M1 Core compiler "
                    "(only single-body mirror.bodies of length 1 maps to whole-part mirror)."
                ),
                hint="Use mirror.features[] referencing earlier feature nodes or mirror a single body.",
            )
            return ops, op_nodes, produced
        _mirrorable_types = {"extrude", "revolve", "sweep", "linear_pattern", "circular_pattern"}
        non_mirrorable = [
            (fid, node_types.get(fid))
            for fid in (node.get("features") or [])
            if node_types.get(fid) not in _mirrorable_types
        ]
        if _mirror_row(node, graph_nodes):
            seed, row = graph_nodes[-3:-1]
            mirrored = make_unique_label(node_id, "_seed", used_labels | set(nodes_order))
            datum = node["plane"]["datum"]
            normal = DATUM_TO_NORMAL_VEC[datum]
            direction = CANONICAL_AXIS_VEC[row["direction"]]
            # Reflect the row vector and seed, with a single copy of instance 0.
            reflected = [d - 2 * vec_dot(direction, normal) * n for d, n in zip(direction, normal)]
            ops.extend(
                [
                    {
                        "op": "mirror",
                        "label": mirrored,
                        "plane": {"kind": "datum_plane", "axis": DATUM_TO_NORMAL_AXIS[datum]},
                        "references": [{"kind": "feature", "label": seed["id"]}],
                        "keep_original": True,
                    },
                    {
                        "op": "linear_pattern",
                        "label": node_id,
                        "leader": mirrored,
                        "direction": reflected,
                        "count": row["count"],
                        "spacing": m_to_mm(row["spacing"]),
                        "flip": bool(row.get("flip", False)),
                    },
                ]
            )
            used_labels.update((mirrored, node_id))
            return ops, [node_id, node_id], [mirrored, node_id]
        if non_mirrorable:
            detail = ", ".join(f"{fid}({ft})" for fid, ft in non_mirrorable)
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message=(
                    f"mirror cannot auto-expand feature(s) [{detail}] in Creo "
                    "(ProMirror.h disallows raw PRO_FEATURE items)."
                ),
                hint="Mirror the whole body or mirror the base solid feature before applying dress-up features.",
            )
            return ops, op_nodes, produced
        # FEAT-267: deduplicate pattern leaders when both the pattern and its seed
        # leader are listed (native generic_mirror replays the leader recursively),
        # and enable associative=true so source parameter edits link via ProRelset.
        raw_mirror_feats = list(node["features"])
        prior_by_id = {
            n.get("id"): n
            for n in (graph_nodes or [])
            if isinstance(n, dict) and isinstance(n.get("id"), str)
        }
        covered_leaders: set[str] = set()
        for fid in raw_mirror_feats:
            fnode = prior_by_id.get(fid)
            if isinstance(fnode, dict) and fnode.get("type") in (
                "linear_pattern",
                "circular_pattern",
            ):
                ldr = fnode.get("feature")
                if isinstance(ldr, str):
                    covered_leaders.add(ldr)
                for ldr_i in fnode.get("features") or []:
                    if isinstance(ldr_i, str):
                        covered_leaders.add(ldr_i)
        dedup_feats = [fid for fid in raw_mirror_feats if fid not in covered_leaders]
        if not dedup_feats:
            dedup_feats = raw_mirror_feats

        # FEAT-267: fold symmetric circular-cut 1D linear_pattern + principal origin
        # mirror into a native Creo 2D linear_pattern so BOTH rows stay associative on
        # thickness (including top_face counterbores), dir1 spacing, dir1 count, and
        # seed diameter without native mirror's hardcoded sketch plane / dual-ProRelset crash.
        if (
            len(dedup_feats) == 1
            and isinstance(plane_in, dict)
            and plane_in.get("datum") in DATUM_TO_NORMAL_VEC
            and abs(float(plane_in.get("offset", 0.0))) <= 1e-12
            and plane_in.get("face") is None
            and isinstance(prior_compiled_ops, list)
        ):
            pat_id = dedup_feats[0]
            pat_node = prior_by_id.get(pat_id)
            pat_op = next(
                (
                    o
                    for o in prior_compiled_ops
                    if isinstance(o, dict)
                    and o.get("op") == "linear_pattern"
                    and o.get("label") == pat_id
                    and o.get("direction2") is None
                ),
                None,
            )
            if (
                pat_op is not None
                and isinstance(pat_node, dict)
                and pat_node.get("type") == "linear_pattern"
                and isinstance(pat_node.get("feature"), str)
                and pat_node.get("direction") in CANONICAL_AXIS_VEC
            ):
                seed_node = prior_by_id.get(pat_node["feature"])
                sk_node = (
                    sketch_nodes.get(seed_node.get("sketch"))
                    if isinstance(seed_node, dict)
                    and seed_node.get("type") == "extrude"
                    and seed_node.get("operation") == "cut"
                    else None
                )
                prof = sk_node.get("profile") if isinstance(sk_node, dict) else None
                frame = sk_node.get("frame") if isinstance(sk_node, dict) else None
                if (
                    isinstance(prof, list)
                    and len(prof) == 1
                    and isinstance(prof[0], dict)
                    and prof[0].get("kind") == "circle"
                    and isinstance(frame, dict)
                    and is_vec3(frame.get("origin"))
                    and is_vec3(frame.get("xdir"))
                    and is_vec3(frame.get("ydir"))
                ):
                    mir_n = [float(c) for c in DATUM_TO_NORMAL_VEC[plane_in["datum"]]]
                    xdir = [float(c) for c in frame["xdir"]]
                    ydir = [float(c) for c in frame["ydir"]]
                    orig = [float(c) for c in frame["origin"]]
                    n_sk = [
                        xdir[1] * ydir[2] - xdir[2] * ydir[1],
                        xdir[2] * ydir[0] - xdir[0] * ydir[2],
                        xdir[0] * ydir[1] - xdir[1] * ydir[0],
                    ]
                    pat_dir = [float(c) for c in CANONICAL_AXIS_VEC[pat_node["direction"]]]
                    cx = float(prof[0].get("cx", 0.0))
                    cy = float(prof[0].get("cy", 0.0))
                    c3 = [orig[i] + cx * xdir[i] + cy * ydir[i] for i in range(3)]
                    d_perp = vec_dot(c3, mir_n)
                    if (
                        abs(vec_dot(n_sk, mir_n)) <= 1e-6
                        and abs(vec_dot(pat_dir, mir_n)) <= 1e-6
                        and abs(d_perp) > 1e-6
                    ):
                        dir2 = [-mir_n[i] if d_perp > 0.0 else mir_n[i] for i in range(3)]
                        pat_op["direction2"] = dir2
                        pat_op["spacing2"] = round(2.0 * abs(d_perp) * 1000.0, 9)
                        pat_op["count2"] = 2
                        pat_op["flip2"] = False
                        return [], [], [pat_id]

        ops.append(
            {
                "op": "mirror",
                "label": node_id,
                "plane": plane_ref,
                "references": [{"kind": "feature", "label": fid} for fid in dedup_feats],
                "keep_original": True,
                "associative": True,
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "mirror_body":
        # FEAT-261: constrained, provably safe C1 lowering of mirror_body.
        # Native mirror forbids kind='body' and feature replay covers only solid
        # extrude/revolve/sweep/pattern aliases (never thicken/combine/boolean).
        bodies_in = node.get("bodies")
        plane_in = node.get("plane") if isinstance(node.get("plane"), dict) else {}
        merge_solids = node.get("merge_solids", True)
        prior_nodes = (
            [n for n in graph_nodes[:pos] if isinstance(n, dict)]
            if isinstance(graph_nodes, list)
            else []
        )
        target_id = (
            bodies_in[0]
            if isinstance(bodies_in, list) and len(bodies_in) == 1 and isinstance(bodies_in[0], str)
            else None
        )
        target_node = (
            next((n for n in prior_nodes if n.get("id") == target_id), None) if target_id else None
        )
        target_type = node_types.get(target_id) if target_id else None

        def _mb_gap(message: str, hint: str) -> None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message=message,
                hint=hint,
            )

        if target_id is None:
            _mb_gap(
                f"mirror_body C1 lowering requires bodies=[<one body node id>], got {bodies_in!r}.",
                "Mirror one body per mirror_body node, or split a multi-body mirror in a native plan.",
            )
        elif not isinstance(merge_solids, bool):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message=f"mirror_body.merge_solids must be a boolean, got {merge_solids!r}.",
                hint="Supply merge_solids=true or merge_solids=false.",
            )
        elif (
            plane_in.get("datum") not in ("front", "top", "right")
            or plane_in.get("face") is not None
        ):
            _mb_gap(
                f"mirror_body C1 lowering supports canonical datum plane (front/top/right), got plane={plane_in!r}.",
                "Use plane={'datum':'right'} (optional offset in meters) or a native mirror plan.",
            )
        elif (
            target_type
            not in (
                "box",
                "extrude",
                "revolve",
                "sweep",
                "loft",
                "thicken",
                "combine",
                "linear_pattern",
                "circular_pattern",
            )
            or target_node is None
        ):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message=f"mirror_body bodies[0]={target_id!r} is not an earlier solid-producing node (type={target_type!r}).",
                hint="Mirror solid bodies only; for a quilt/surface use mirror references kind='quilt' or 'quilt_feature'.",
            )
        else:
            plane_ref = _emit_datum_plane(
                plane_in["datum"],
                float(plane_in.get("offset") or 0.0),
                node_id,
                used_labels,
                ops,
                op_nodes,
                produced,
            )
            is_replayable_feat = target_type in (
                "extrude",
                "revolve",
                "sweep",
            ) and _ir_node_is_solid_additive(target_node)
            src_new_body = (
                target_node.get("merge_result") is False or target_node.get("new_body") is True
            )
            active_bodies = _prior_active_solid_bodies(prior_nodes)
            body_aliases = _prior_solid_body_aliases(prior_nodes)
            sole_active_body = body_aliases is not None and len(body_aliases) == 1
            target_in_sole_active = sole_active_body and target_id in next(
                iter(body_aliases.values())
            )

            if is_replayable_feat and (src_new_body == merge_solids):
                _mb_gap(
                    f"mirror_body '{node_id}' merge_solids={merge_solids} conflicts with source feature '{target_id}' independent-body setting (merge_result=false/new_body=True={src_new_body}); feature replay inherits new_body.",
                    "Match merge_solids to the source creator's body behavior, or rebuild via native thicken/mirror with explicit body targets.",
                )
            elif is_replayable_feat:
                ops.append(
                    {
                        "op": "mirror",
                        "label": node_id,
                        "plane": plane_ref,
                        "references": [{"kind": "feature", "label": target_id}],
                        "keep_original": True,
                    }
                )
                warnings.append(
                    {
                        "code": (
                            "CROSSCAD_MIRROR_BODY_FEATURE_REPLAY"
                            if merge_solids
                            else "CROSSCAD_MIRROR_BODY_REPLAY_NEW_BODY"
                        ),
                        "node_id": node_id,
                        "message": (
                            f"FEAT-261: mirror_body '{node_id}' lowered to source-feature replay mirror "
                            f"of '{target_id}' (merge_solids={merge_solids}); other bodies are not mirrored."
                        ),
                    }
                )
                op_nodes.append(node_id)
                produced.append(node_id)
                used_labels.add(node_id)
            elif (
                merge_solids
                and active_bodies is not None
                and (active_bodies == {target_id} or target_in_sole_active)
            ):
                ops.append(
                    {
                        "op": "mirror",
                        "label": node_id,
                        "plane": plane_ref,
                        "references": [{"kind": "part"}],
                        "keep_original": True,
                    }
                )
                warnings.append(
                    {
                        "code": "CROSSCAD_MIRROR_BODY_WHOLE_PART_MERGE",
                        "node_id": node_id,
                        "message": (
                            f"FEAT-261: '{target_id}' is the sole provably active solid body before "
                            f"'{node_id}'; lowered to whole-part mirror (PRO_FEAT_GEN_MERGE) with keep_original=true."
                        ),
                    }
                )
                op_nodes.append(node_id)
                produced.append(node_id)
                used_labels.add(node_id)
            elif target_type == "thicken" and target_node is not None and not merge_solids:
                try:
                    replay_ops, strategy = _lower_mirror_thicken_replay(
                        node,
                        target_node,
                        plane_in,
                        prior_nodes,
                        prior_compiled_ops if prior_compiled_ops is not None else ops,
                        sketch_nodes,
                        used_labels,
                    )
                except SurfaceGap as exc:
                    _mb_gap(
                        f"mirror_body '{node_id}' (thicken target '{target_id}', merge_solids=False) "
                        f"deterministic replay not applicable: {exc}",
                        exc.hint,
                    )
                else:
                    ops.extend(replay_ops)
                    op_nodes.extend([node_id] * len(replay_ops))
                    produced.append(node_id)
                    used_labels.add(node_id)
                    warnings.append(
                        {
                            "code": "CROSSCAD_MIRROR_BODY_THICKEN_REPLAY",
                            "node_id": node_id,
                            "message": (
                                f"mirror_body '{node_id}' lowered via {strategy}: replayed mirrored upstream "
                                "source sheet via sketch/surface ops + mirrored trim sketch/keep point + "
                                "symmetric thicken (new_body=True), without ProMirror surface-quilt mirror "
                                "or mirroring surface_trim labels."
                            ),
                        }
                    )
            else:
                if target_type == "thicken" and not merge_solids:
                    extra_hint = (
                        "Lower thicken mirror replay requires an independent source thicken "
                        "(merge_result=false), side='both', and an upstream surface_sweep / "
                        "surface_planar / surface_fill source sheet (never a surface_trim label). "
                        "For other sheet types mirror the untrimmed source surface feature in a "
                        "cross-stage native plan (mirror(references=[{'kind':'feature','label':"
                        "'<upstream_surf>'}], keep_original=True)) -> surface_trim -> thicken."
                    )
                elif active_bodies is None:
                    extra_hint = (
                        "Static tracking could not prove the active solid body set (tracked_active_bodies=unknown), "
                        "so whole-part mirror is not auto-selected. Verify sole surviving body or mirror "
                        "the creating extrude/revolve/sweep feature explicitly in a native plan."
                    )
                else:
                    extra_hint = (
                        f"Other active solid bodies exist ({sorted(active_bodies)}) or target is not a "
                        "provably sole surviving body; whole-part mirror would also mirror those bodies. "
                        "Replay the creating extrude/revolve/sweep feature, or mirror the specific "
                        "body's upstream surface feature in a native plan."
                    )
                _mb_gap(
                    (
                        f"mirror_body '{node_id}' cannot be soundly auto-lowered for bodies=[{target_id!r}] "
                        f"(type={target_type}, merge_solids={merge_solids}, tracked_active_bodies={sorted(active_bodies) if active_bodies is not None else 'unknown'}). "
                        "Creo ProMirror forbids kind='body'; C1 supports source feature replay, "
                        "verified sole-body whole-part mirror, and symmetric thicken replay."
                    ),
                    extra_hint,
                )

    elif ntype == "linear_pattern":
        if node.get("bodies") is not None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="linear_pattern with bodies[] is not lowered in M1 Core compiler.",
                hint="Use linear_pattern.feature referencing an earlier feature node.",
            )
            return ops, op_nodes, produced
        ops.append(
            {
                "op": "linear_pattern",
                "label": node_id,
                "leader": node["feature"],
                "direction": list(CANONICAL_AXIS_VEC[node["direction"]]),
                "spacing": m_to_mm(node["spacing"]),
                "count": int(node["count"]),
                "flip": bool(node.get("flip", False)),
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "circular_pattern":
        if node.get("bodies") is not None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="circular_pattern with bodies[] is not lowered in M1 Core compiler.",
                hint="Use circular_pattern.feature or features[] referencing earlier feature nodes.",
            )
            return ops, op_nodes, produced
        pat_feats = (
            list(node["features"]) if node.get("features") is not None else [node["feature"]]
        )
        non_patternable = [
            (fid, node_types.get(fid))
            for fid in pat_feats
            if node_types.get(fid) in ("fillet", "chamfer")
        ]
        if non_patternable:
            detail = ", ".join(f"{fid}({ft})" for fid, ft in non_patternable)
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message=(
                    f"Creo axis_pattern cannot pattern fillet/chamfer feature(s) [{detail}] "
                    "(ProPattern forbids PRO_FEAT_ROUND/PRO_FEAT_CHAMFER leaders and groups "
                    "containing them)."
                ),
                hint=(
                    "Pattern the base solid feature first, then apply fillets/chamfers to the "
                    "patterned edges."
                ),
            )
            return ops, op_nodes, produced
        if node.get("features") is not None:
            feats = pat_feats
            if len(feats) == 1:
                leader = feats[0]
            else:
                # Expand only intervening sketch dependencies, never unrelated solids.
                if not feats or any(f not in nodes_order or nodes_order[f] >= pos for f in feats):
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_UNSUPPORTED_SUBMODE",
                        message="Cannot prove group continuity for external members.",
                        hint="Use earlier features from this graph.",
                    )
                    return ops, op_nodes, produced
                positions = [nodes_order[f] for f in feats]
                interval = graph_nodes[min(positions) : max(positions) + 1]
                dependencies = {
                    n.get("sketch")
                    for n in interval
                    if n.get("id") in feats and isinstance(n.get("sketch"), str)
                }
                if positions != sorted(set(positions)) or any(
                    n.get("id") not in feats
                    and not (n.get("type") == "sketch" and n.get("id") in dependencies)
                    for n in interval
                ):
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_UNSUPPORTED_SUBMODE",
                        message="Pattern features must form a contiguous dependency group.",
                        hint="Group only consecutive features and their sketches.",
                    )
                    return ops, op_nodes, produced
                grp_label = make_unique_label(node_id, "_grp", used_labels)
                ops.append(
                    {
                        "op": "feature_group",
                        "label": grp_label,
                        "features": feats,
                        "include_between": True,
                    }
                )
                op_nodes.append(node_id)
                produced.append(grp_label)
                leader = grp_label
        else:
            leader = node["feature"]

        ax_label = _emit_datum_axis(
            list(node["axis"]["datums"]), node_id, used_labels, ops, op_nodes, produced
        )
        angle_deg = float(node["angle_deg"])
        count = int(node["count"])
        equal_spacing = bool(node.get("equal_spacing", True))
        op_dict = {
            "op": "axis_pattern",
            "label": node_id,
            "leader": leader,
            "axis": {"kind": "datum_axis_feature", "label": ax_label},
            "count": count,
        }
        # D9 mapping to Creo AxisPatternOp three-way angle specification.
        if equal_spacing and abs(angle_deg - 360.0) <= 1e-6:
            op_dict["full_circle"] = True
        elif equal_spacing:
            op_dict["total_angle_deg"] = angle_deg
        else:
            op_dict["increment_deg"] = angle_deg
        ops.append(op_dict)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "draft":
        plane = node["neutral_plane"]
        datum = plane.get("datum")
        normal = DATUM_TO_NORMAL_VEC.get(datum)
        pull = node["pull_direction"]
        if (
            not normal
            or plane.get("offset", 0)
            or abs(vec_dot(normal, pull)) < 0.999999
            or any(
                not isinstance(face, dict)
                or face.get("kind") != "plane"
                or not is_vec3(face.get("near"))
                for face in node["faces"]
            )
        ):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="Unsupported neutral plane or draft faces.",
                hint="Use an unshifted datum, axial pull and planar face anchors.",
            )
            return ops, op_nodes, produced
        # Creo positive angles expand along the datum normal. IR positive angles shrink.
        ref = dict(kind="datum_plane", axis=DATUM_TO_NORMAL_AXIS[datum])
        ops.append(
            dict(
                op="draft",
                label=node_id,
                neutral_plane=ref,
                pull_direction=ref,
                angle=-math.copysign(rad_to_deg(node["angle"]), vec_dot(normal, pull)),
                surfaces=[surface_anchor_to_ref(face) for face in node["faces"]],
            )
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "rib":
        if profile_13:
            sk = sketch_nodes[node["sketch"]]
            frame = sk.get("frame", {})
            lines = sk.get("profile", [])
            if (
                len(lines) != 1
                or lines[0]["kind"] != "line"
                or not frame
                or lines[0].get("construction")
            ):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message="Unsupported rib path.",
                    hint="Use one straight segment with an explicit frame.",
                )
                return ops, op_nodes, produced
            line = lines[0]
            x, y = frame["xdir"], frame["ydir"]
            normal = vec_cross(x, y)
            tangent = [
                a * (line["x2"] - line["x1"]) + b * (line["y2"] - line["y1"]) for a, b in zip(x, y)
            ]
            if math.hypot(*tangent) <= 1e-12:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message="Degenerate rib path.",
                    hint="Use a nonzero line.",
                )
                return ops, op_nodes, produced
            # For a directed line, Creo thin side two follows tangent x normal.
            # The explicit thickness vector already includes the requested side.
            lateral = normalize_vec3(vec_cross(tangent, normal))
            perpendicular = node["direction"] == "normal_to_sketch"
            material = normal if perpendicular else lateral
            thickness = lateral if perpendicular else normal
            side = node.get("thickness_side", "both")
            md = (
                vec_dot(material, node["material_direction"])
                if "material_direction" in node
                else -1.0
            )
            td = vec_dot(thickness, node.get("thickness_direction", thickness))
            if abs(md) < 0.999999 or abs(td) < 0.999999:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message="Oblique rib vector.",
                    hint="Align vectors with the sketch normal or transverse direction.",
                )
                return ops, op_nodes, produced
            node = {
                "sketch": node["sketch"],
                "thickness": node["thickness"],
                "is_norm_to_sketch": perpendicular,
                "symmetric": side == "both",
                "reverse_material_dir": md > 0,
                "reverse_thickness_dir": td > 0 if perpendicular else side == "side2",
            }

        is_symmetric = bool(node.get("two_sided")) or bool(node.get("symmetric"))
        is_norm_to_sketch = (
            node.get("is_norm_to_sketch") is True
            or node.get("mode") == "from_top"
            or node.get("rib_type") == "trajectory"
            or (
                catia_source
                and node.get("mode") != "from_side"
                and node.get("is_norm_to_sketch") is not False
            )
        )
        if is_norm_to_sketch:
            thin_side = (
                "both"
                if is_symmetric
                else ("side_two" if node.get("reverse_thickness_dir") is True else "side_one")
            )
            ops.append(
                {
                    "op": "extrude",
                    "label": node_id,
                    "sketch": node["sketch"],
                    "mode": "add",
                    "direction": (
                        "positive" if node.get("reverse_material_dir") is True else "negative"
                    ),
                    "depth_type": "to_next",
                    "thin": m_to_mm(node["thickness"]),
                    "thin_side": thin_side,
                }
            )
        else:
            if is_symmetric:
                side = "symmetric"
            elif node.get("reverse_thickness_dir") is True:
                side = "negative"
            else:
                side = "positive"
            ops.append(
                {
                    "op": "rib",
                    "label": node_id,
                    "sketch": node["sketch"],
                    "thickness": m_to_mm(node["thickness"]),
                    "side": side,
                    "flip": bool(node.get("reverse_material_dir", False)),
                }
            )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype in SURFACE_NODES:
        try:
            coplanar_3d = _coplanar_sketch_3d(node) if ntype == "sketch_3d" else None
            if coplanar_3d is not None:
                sketch_op, synthetic_2d = coplanar_3d
                ops = [sketch_op]
                sketch_nodes[node_id] = synthetic_2d
                warnings.append(
                    {
                        "node_id": node_id,
                        "code": "COPLANAR_SKETCH_3D_LOWERED",
                        "message": "Coplanar multi-segment sketch_3d lowered to a 2D analytic-plane sketch.",
                    }
                )
            else:
                ops = lower_surface(
                    node,
                    [n for n in graph_nodes[:pos] if isinstance(n, dict)],
                    sketch_nodes,
                    used_labels.union(nodes_order),
                    warnings,
                )
        except SurfaceGap as exc:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code=getattr(exc, "code", "GAP_EXT_PRECONDITION_FAILED"),
                message=str(exc),
                hint=exc.hint,
            )
        else:
            op_nodes.extend([node_id] * len(ops))
            produced.extend(op["label"] for op in ops)
            used_labels.update(produced)

    elif ntype == "surface_extrude":
        direction = (
            "symmetric"
            if node.get("mid_plane")
            else ("negative" if node.get("reversed") else "positive")
        )
        se_op: dict[str, Any] = {
            "op": "extrude",
            "label": node_id,
            "sketch": node["sketch"],
            "mode": "surface",
            "depth_type": "blind",
            "depth": m_to_mm(node["depth"]),
            "direction": direction,
        }
        if node.get("draft_angle") is not None and float(node["draft_angle"]) > 0.0:
            deg = rad_to_deg(node["draft_angle"])
            se_op["draft_angle"] = deg if node.get("draft_outward") else -deg
        ops.append(se_op)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "surface_planar":
        ops.append(
            {
                "op": "surface_fill",
                "label": node_id,
                "sketch": node["sketch"],
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "knit_surface":
        surfaces = list(node["surfaces"])
        if len(surfaces) < 2:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="knit_surface requires at least 2 distinct surfaces for Creo quilt_merge.",
                hint="Provide at least two surface-producing node ids.",
            )
            return ops, op_nodes, produced
        try:
            tolerance = checked_knit_tolerance_mm(node, graph_nodes[:pos], sketch_nodes)
        except SurfaceGap as exc:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code=getattr(exc, "code", "GAP_EXT_PRECONDITION_FAILED"),
                message=str(exc),
                hint=exc.hint,
            )
            return ops, op_nodes, produced
        try_solid = node.get("try_form_solid") is True or node.get("create_solid") is True
        current = surfaces[0]
        merge_count = len(surfaces) - 1
        for step_idx in range(1, len(surfaces)):
            is_last = step_idx == merge_count
            if is_last and not try_solid:
                label = node_id
                used_labels.add(label)
            elif is_last and try_solid:
                label = make_unique_label(node_id, "_q", used_labels)
            else:
                label = make_unique_label(node_id, f"_m{step_idx}", used_labels)
            ops.append(
                {
                    "op": "quilt_merge",
                    **({"knit_tolerance_mm": tolerance} if tolerance is not None else {}),
                    "label": label,
                    "mode": "join",
                    "target": {"kind": "quilt_feature", "label": current},
                    "tool": {"kind": "quilt_feature", "label": surfaces[step_idx]},
                }
            )
            op_nodes.append(node_id)
            produced.append(label)
            current = label
        if try_solid:
            ops.append(
                {
                    "op": "solidify",
                    "label": node_id,
                    "reference": {"kind": "quilt_feature", "label": current},
                    "side": "positive",
                    "mode": "add",
                }
            )
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)

    elif ntype == "thicken":
        side_key = node.get("side")
        if side_key is None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="Missing thicken.side: both would double total thickness.",
                hint="Specify side1, side2 or both explicitly.",
            )
            return ops, op_nodes, produced
        side_map = {"side1": "positive", "side2": "negative", "both": "symmetric"}
        side = side_map[side_key]
        # D6: SW thicken(side="both") thickens T on EACH side (total 2T), whereas Creo
        # native thicken side="symmetric" (PRO_THICKEN_BOTH_SIDES) interprets thickness
        # as TOTAL wall thickness (verified: T=2 mm gives R-1..R+1 shell on a 1 mm wall).
        thickness_mm = m_to_mm(node["thickness"])
        if side_key == "both":
            thickness_mm *= 2.0
        thicken_op: dict[str, Any] = {
            "op": "thicken",
            "label": node_id,
            "reference": {"kind": "quilt_feature", "label": node["surface"]},
            "thickness": thickness_mm,
            "side": side,
            "mode": "add",
        }
        if node.get("merge_result") is False or node.get("new_body") is True:
            thicken_op["new_body"] = True
        ops.append(thicken_op)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "surface_cut":
        side_raw = node.get("side")
        if "flip_side" in node or "flip" in node or side_raw not in (None, "positive", "negative"):
            raise CrossCADCompilationError(
                "CROSSCAD_PROFILE_INVALID",
                "surface_cut accepts only side in {'positive', 'negative'} in Layer 1; "
                "run crosscad-ir normalize first for legacy flip_side/flip aliases.",
                errors=[
                    {
                        "code": "CROSSCAD_PROFILE_INVALID",
                        "node_id": node_id,
                        "path": f"surface_cut:{node_id}",
                        "message": f"Invalid surface_cut direction fields (side={side_raw!r}).",
                    }
                ],
                gaps=gaps,
                warnings=[],
            )
        side = "negative" if side_raw == "negative" else "positive"
        ops.append(
            {
                "op": "solidify",
                "label": node_id,
                "reference": {"kind": "quilt_feature", "label": node["surface"]},
                "mode": "cut",
                "side": side,
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "var_fillet":
        refs = _compile_edge_refs(node, node_id=node_id, node_type=ntype, gaps=gaps)
        if not refs:
            return ops, op_nodes, produced
        raw_pts = node.get("control_points")
        var_radii: list[dict[str, Any]] = []
        if isinstance(raw_pts, list) and len(raw_pts) >= 2:
            for idx, pt in enumerate(raw_pts):
                entry: dict[str, Any] = {"radius": m_to_mm(pt["radius"])}
                if "ratio" in pt and pt["ratio"] is not None:
                    entry["ratio"] = float(pt["ratio"])
                elif "point" in pt and is_vec3(pt["point"]):
                    # BUG-390: native generic_round.cpp expects a ProSelection object
                    # for variable_radii[].point, not a raw [x, y, z] list. Emit a
                    # datum_points op first and pass datum_point_feature.
                    pt_lbl = make_unique_label(node_id, f"_p{idx}", used_labels)
                    ops.append(
                        {
                            "op": "datum_points",
                            "label": pt_lbl,
                            "points": [
                                {
                                    "name": pt_lbl,
                                    "position": [m_to_mm(c) for c in pt["point"]],
                                }
                            ],
                        }
                    )
                    op_nodes.append(node_id)
                    produced.append(pt_lbl)
                    used_labels.add(pt_lbl)
                    entry["point"] = {"kind": "datum_point_feature", "label": pt_lbl}
                var_radii.append(entry)
        else:
            var_radii = [
                {"radius": m_to_mm(node["start_radius"]), "ratio": 0.0},
                {"radius": m_to_mm(node["end_radius"]), "ratio": 1.0},
            ]
        vf_op: dict[str, Any] = {
            "op": "round",
            "label": node_id,
            "references": refs,
            "variable_radii": var_radii,
            "propagate": (
                "chain" if node.get("propagate_tangent", True) is not False else "single"
            ),
        }
        if node.get("transitions") is not None:
            vf_op["transitions"] = node["transitions"]
        ops.append(vf_op)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "combine":
        if any(
            node_types.get(ref) in NEW_SURFACES for ref in [node["main_body"], *node["tool_bodies"]]
        ):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="A surface is not a solid boolean operand.",
                hint="Thicken first or use a quilt operation.",
            )
            return ops, op_nodes, produced
        method_map = {"add": "union", "subtract": "subtract", "common": "intersect"}
        method = method_map[node.get("combine_type", "add")]
        main_body = node["main_body"]
        tools = list(node["tool_bodies"])
        if method == "subtract" and len(tools) > 1:
            current_target = main_body
            for idx, tool_b in enumerate(tools):
                is_last = idx == len(tools) - 1
                lbl = (
                    node_id if is_last else make_unique_label(node_id, f"_s{idx + 1}", used_labels)
                )
                ops.append(
                    {
                        "op": "boolean_bodies",
                        "label": lbl,
                        "method": "subtract",
                        "targets": [{"kind": "body", "label": current_target}],
                        "tools": [{"kind": "body", "label": tool_b}],
                    }
                )
                op_nodes.append(node_id)
                produced.append(lbl)
                used_labels.add(lbl)
                current_target = lbl
        else:
            ops.append(
                {
                    "op": "boolean_bodies",
                    "label": node_id,
                    "method": method,
                    "targets": [{"kind": "body", "label": main_body}],
                    "tools": [{"kind": "body", "label": t} for t in tools],
                }
            )
            op_nodes.append(node_id)
            produced.append(node_id)
            used_labels.add(node_id)

    elif ntype == "move_copy_body":
        # D7: IR rotate=[rx,ry,rz] (rad) maps to geometry_transform rotation=[rx_deg,ry_deg,rz_deg]
        # (Creo geometry_transform applies XROT, YROT, ZROT then XMOVE/YMOVE/ZMOVE about the fixed
        # coordinate_system axes, i.e. column-vector R = Rz @ Ry @ Rx).
        # FEAT-237: a single-axis rotation is admitted because Euler order cannot matter then. The
        # SW pivot (rot_origin) is folded into the translation: p' = R(p-o)+o+t = Rp + (t + o - Ro),
        # which is exactly what geometry_transform applies with a rotation about the model origin.
        # Multi-axis rotations stay fail-closed until the Euler order is calibrated live (D7).
        rot = node.get("rotate")
        rotation_deg = [0.0, 0.0, 0.0]
        extra_translate = [0.0, 0.0, 0.0]
        if is_vec3(rot) and vec_norm(rot) > 1e-12:
            active = [i for i in range(3) if abs(float(rot[i])) > 1e-12]
            if len(active) > 1:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message=(
                        "move_copy_body with a multi-axis rotation is Ext tier pending Euler-order "
                        f"calibration (D7); got rotate={list(rot)!r}."
                    ),
                    hint="Rotate about a single axis, or provide an explicit Creo geometry_transform.",
                )
                return ops, op_nodes, produced
            axis_idx = active[0]
            angle = float(rot[axis_idx])
            rotation_deg[axis_idx] = rad_to_deg(angle)
            origin = node.get("rot_origin")
            if is_vec3(origin) and vec_norm(origin) > 1e-12:
                c, s = math.cos(angle), math.sin(angle)
                ox, oy, oz = (float(origin[0]), float(origin[1]), float(origin[2]))
                if axis_idx == 0:
                    rotated = [ox, oy * c - oz * s, oy * s + oz * c]
                elif axis_idx == 1:
                    rotated = [ox * c + oz * s, oy, -ox * s + oz * c]
                else:
                    rotated = [ox * c - oy * s, ox * s + oy * c, oz]
                extra_translate = [ox - rotated[0], oy - rotated[1], oz - rotated[2]]
                if node.get("num_copies") not in (None, 1):
                    _add_gap(
                        gaps,
                        node_id=node_id,
                        node_type=ntype,
                        code="GAP_EXT_PRECONDITION_FAILED",
                        message=(
                            "move_copy_body with rotation about a non-origin pivot and num_copies>1 "
                            "has ambiguous cumulative semantics."
                        ),
                        hint="Split into one move_copy_body per copy.",
                    )
                    return ops, op_nodes, produced
        trans = node.get("translate")
        if trans is None and any(abs(v) > 1e-12 for v in rotation_deg):
            trans = [0.0, 0.0, 0.0]
        if not is_vec3(trans):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="move_copy_body requires a translate [dx, dy, dz] vector in meters.",
                hint="Supply a translate vector (zero when only rotating).",
            )
            return ops, op_nodes, produced
        if vec_norm(trans) <= 1e-12 and all(abs(v) <= 1e-12 for v in rotation_deg):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="move_copy_body requires a non-zero translate or rotate.",
                hint="Supply a non-zero translation or rotation.",
            )
            return ops, op_nodes, produced
        bodies = list(node["bodies"])
        surf_flags = [node_types.get(bid) in SURFACE_PRODUCERS for bid in bodies]
        if any(surf_flags) and not all(surf_flags):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="move_copy_body cannot mix solid body and quilt references in one Creo op.",
                hint="Split solid and surface transforms into separate move_copy_body nodes.",
            )
            return ops, op_nodes, produced
        ref_kind = "quilt_feature" if all(surf_flags) else "body"
        refs = [{"kind": ref_kind, "label": bid} for bid in bodies]
        effective_translate = [float(trans[i]) + extra_translate[i] for i in range(3)]
        tx, ty, tz = pt3_m_to_mm(effective_translate)
        copy_flag = bool(node.get("copy", False))
        num_copies = int(node.get("num_copies", 1))
        if not is_finite_number(num_copies) or num_copies < 1:
            num_copies = 1
        if num_copies > 1 and any(abs(v) > 1e-12 for v in rotation_deg):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message=(
                    "move_copy_body with rotation and num_copies>1 has ambiguous cumulative "
                    "rotation semantics in Creo geometry_transform."
                ),
                hint="Split into one move_copy_body per copy.",
            )
            return ops, op_nodes, produced
        for k in range(1, num_copies + 1):
            lbl = node_id if k == num_copies else make_unique_label(node_id, f"_c{k}", used_labels)
            ops.append(
                {
                    "op": "geometry_transform",
                    "label": lbl,
                    "references": copy.deepcopy(refs),
                    "translation": [tx * k, ty * k, tz * k],
                    "rotation": list(rotation_deg),
                    "keep_original": copy_flag or (k < num_copies),
                }
            )
            op_nodes.append(node_id)
            produced.append(lbl)
            used_labels.add(lbl)

    elif ntype == "loft":
        _compile_loft_into(
            node,
            node_id=node_id,
            sketch_nodes=sketch_nodes,
            gaps=gaps,
            ops=ops,
            op_nodes=op_nodes,
            produced=produced,
            used_labels=used_labels,
        )
    elif ntype == "sweep":
        _compile_sweep_into(
            node,
            node_id=node_id,
            node_types=node_types,
            nodes_order=nodes_order,
            pos=pos,
            sketch_nodes=sketch_nodes,
            helix_specs=helix_specs,
            gaps=gaps,
            ops=ops,
            op_nodes=op_nodes,
            produced=produced,
            used_labels=used_labels,
        )
    elif ntype == "helix":
        _compile_helix_into(
            node,
            node_id=node_id,
            nodes_order=nodes_order,
            pos=pos,
            sketch_nodes=sketch_nodes,
            helix_specs=helix_specs,
            gaps=gaps,
            ops=ops,
            op_nodes=op_nodes,
            produced=produced,
            used_labels=used_labels,
        )
    elif ntype == "curve_pattern":
        _compile_curve_pattern_into(
            node,
            node_id=node_id,
            node_types=node_types,
            graph_nodes=graph_nodes,
            sketch_nodes=sketch_nodes,
            gaps=gaps,
            ops=ops,
            op_nodes=op_nodes,
            produced=produced,
            used_labels=used_labels,
        )
    elif ntype == "base_brep":
        # RFC-004 P1-3: hybrid STEP base body -> in-part import_geometry(mode='add')
        import_op: dict[str, Any] = {
            "op": "import_geometry",
            "label": node_id,
            "file": str(node["step_file"]).strip(),
            "format": "step",
            "mode": "add",
            "file_sha256": str(node["step_sha256"]).lower(),
            "step_units": str(node["step_units"]),
            "deferred_package_path": True,
        }
        if isinstance(node.get("frame_anchor"), dict):
            import_op["frame_anchor"] = copy.deepcopy(node["frame_anchor"])
        ops.append(import_op)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "cosmetic_thread":
        # RFC-003 P0-A2: node #40 cosmetic_thread -> native ProThread.h cosmetic_thread
        placement = str(node.get("placement") or "external")
        major_mm = m_to_mm(float(node["major_diameter"]))
        pitch_mm = m_to_mm(float(node["pitch"]))
        minor_mm = (
            m_to_mm(float(node["minor_diameter"]))
            if node.get("minor_diameter") is not None
            else (major_mm - 1.082532 * pitch_mm)
        )
        thread_diam_mm = minor_mm if placement == "external" else major_mm
        start_face = node.get("start_face")
        if not isinstance(start_face, dict):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="Creo cosmetic_thread requires a planar start_face anchor.",
                hint="Provide start_face: {kind:'plane', near:[...], dir:[...]}.",
            )
            return ops, op_nodes, produced
        face_anchor = dict(node["face"])
        if (
            face_anchor.get("dir") is None
            and is_vec3(start_face.get("dir"))
            and vec_norm(start_face["dir"]) > 1e-12
        ):
            face_anchor["dir"] = list(start_face["dir"])
        surf_ref = surface_anchor_to_ref(face_anchor)
        if (
            isinstance(surf_ref, dict)
            and surf_ref.get("kind") == "geometry_selector"
            and surf_ref.get("radius_mm") is not None
            and surf_ref.get("axis") is not None
        ):
            surf_ref["coaxial"] = "any"
        start_ref = surface_anchor_to_ref(start_face)
        flip_dir = False
        if (
            is_vec3(node["face"].get("near"))
            and is_vec3(start_face.get("near"))
            and is_vec3(start_face.get("dir"))
        ):
            delta = [
                float(node["face"]["near"][i]) - float(start_face["near"][i]) for i in range(3)
            ]
            flip_dir = vec_dot(delta, [float(c) for c in start_face["dir"]]) < 0.0
        ct_op: dict[str, Any] = {
            "op": "cosmetic_thread",
            "label": node_id,
            "surface": surf_ref,
            "start_ref": start_ref,
            "thread_diameter": thread_diam_mm,
            "flip": flip_dir,
        }
        if node.get("depth") is not None:
            ct_op["depth"] = m_to_mm(float(node["depth"]))
        else:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="Through cosmetic_thread without explicit depth requires an end_ref face.",
                hint="Supply explicit blind depth in meters.",
            )
            return ops, op_nodes, produced
        ops.append(ct_op)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    return ops, op_nodes, produced


def compile_sw_graph(
    graph: dict[str, Any],
    *,
    allow_external_refs: bool = False,
    source_cad: str | None = None,
    infer_missing_datum_frames: bool = False,
    apply_sketch_intent: bool = True,
    datum_frame_policy: Literal["auto", "as_given", "sw_canonical"] = "auto",
) -> CompiledCrossCAD:
    """Validate and deterministically compile a SW Feature Graph IR to Creo operations."""
    if datum_frame_policy not in ("auto", "as_given", "sw_canonical"):
        raise CrossCADCompilationError(
            f"Invalid datum_frame_policy={datum_frame_policy!r}; expected 'auto', 'as_given', or 'sw_canonical'.",
            code="IR_INVALID_INPUT",
            errors=[
                {
                    "code": "IR_INVALID_INPUT",
                    "message": (
                        f"datum_frame_policy must be 'auto', 'as_given', or 'sw_canonical' "
                        f"(got {datum_frame_policy!r})."
                    ),
                }
            ],
        )
    graph = normalize_legacy_back_face(graph)
    profile_report = validate_profile(
        graph,
        allow_external_refs=allow_external_refs,
        infer_missing_datum_frames=infer_missing_datum_frames,
    )
    matrix = load_mapping_matrix()
    by_type: dict[str, dict[str, Any]] = matrix["by_type"]

    effective_source_cad = (
        str((graph.get("source_cad") if isinstance(graph, dict) else None) or source_cad or "")
        .strip()
        .lower()
    )
    direction_basis = (
        str((graph.get("extrude_direction_basis") if isinstance(graph, dict) else None) or "")
        .strip()
        .lower()
    )
    if datum_frame_policy == "as_given":
        skip_sw_datum_flip = True
    elif datum_frame_policy == "sw_canonical":
        skip_sw_datum_flip = False
    else:
        skip_sw_datum_flip = (
            (direction_basis == "sketch_frame")
            if direction_basis
            else effective_source_cad in ("creo", "catia")
        )

    errors = list(profile_report.errors)
    # Keep precise lowering diagnostics first, including for legacy draft inputs.
    undeclared = [g for g in profile_report.gaps if g.get("code") == "UNDECLARED_VENDOR_FIELD"]
    gaps = [g for g in profile_report.gaps if g.get("code") != "UNDECLARED_VENDOR_FIELD"]
    warnings = list(profile_report.warnings)

    # Index compatibility entries by node_id for merging compile-time GAP verdicts.
    compat_by_idx: list[dict[str, Any]] = [dict(c) for c in profile_report.compatibility]

    if infer_missing_datum_frames and isinstance(graph, dict):
        graph = copy.deepcopy(graph)
        raw_nodes = graph.get("nodes")
        if isinstance(raw_nodes, list):
            for node in raw_nodes:
                if not isinstance(node, dict) or node.get("type") != "sketch":
                    continue
                ref = node.get("ref")
                has_frame = node.get("frame") is not None or (
                    isinstance(ref, dict) and ref.get("frame") is not None
                )
                if not has_frame:
                    inferred = infer_datum_frame(ref)
                    if inferred is not None:
                        node["frame"] = inferred

    is_v15 = profile_report.schema_version == PROFILE_150_SCHEMA
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if isinstance(nodes, list):
        for node in nodes:
            if not isinstance(node, dict) or node.get("type") != "extrude":
                continue
            angle = node.get("draft_angle")
            unsupported = []
            if not is_v15:
                if node.get("flip_side_to_cut") is True:
                    unsupported.append("flip_side_to_cut")
                if "region_anchors" in node:
                    unsupported.append("region_anchors")
            if "draft_angle" in node and (
                not isinstance(node.get("draft_outward"), bool)
                or type(angle) not in (int, float)
                or not angle > 0
            ):
                unsupported.append("draft_angle/draft_outward")
            if unsupported:
                hint = (
                    "flip_side_to_cut=true is uncalibrated in CrossCAD-IR; do not silently strip "
                    "it (would invert cut side). Rebuild that cut via native creo_execute_plan "
                    "extrude(mode='cut', cut_side='outside')."
                    if "flip_side_to_cut" in unsupported
                    else "Supply a calibrated profile and explicit draft direction."
                )
                _add_gap(
                    gaps,
                    node_id=str(node.get("id")),
                    node_type="extrude",
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message="Unsupported extrusion: " + ", ".join(unsupported),
                    hint=hint,
                )
    # FEAT-250: return one concise actionable GAP for pure assembly IR graphs
    # instead of emitting N identical GAP_UNSUPPORTED_NODE_V1 records.
    if (
        isinstance(nodes, list)
        and nodes
        and all(isinstance(n, dict) and n.get("type") in ("component", "mate") for n in nodes)
    ):
        comp_count = sum(1 for n in nodes if n.get("type") == "component")
        mate_count = sum(1 for n in nodes if n.get("type") == "mate")
        first_id = str(nodes[0].get("id") or "assembly")
        assembly_gap = {
            "node_id": first_id,
            "node_type": "assembly",
            "code": "GAP_UNSUPPORTED_NODE_V1",
            "reason_code": "GAP_UNSUPPORTED_NODE_V1",
            "required_components": sorted(
                {
                    str(n["source"].get("part_key") or n["source"].get("path") or n.get("id"))
                    for n in nodes
                    if n.get("type") == "component" and isinstance(n.get("source"), dict)
                }
            ),
            "assembly_node_counts": {"component": comp_count, "mate": mate_count},
            "message": (
                f"Assembly IR ({comp_count} component(s), {mate_count} mate(s)) cannot be "
                "compiled directly by single-part creo_execute_ir."
            ),
            "hint": (
                "Build and bind every required component first. Use creo_new_assembly + assemble_component via crosscad.compile_assembly_fixed "
                "or 'python -m creo_mechdog.crosscad plan-assembly' (emits explicit 3x3 "
                "rotation_matrix with rotation_convention='column'). If calling "
                "assemble_component directly with transform_13, note that transform_13[0:9] is "
                "read row-major: column-major SW 13-tuples require rotation_convention='row' or "
                "transposing into rotation_matrix with rotation_convention='column'."
            ),
        }
        raise CrossCADCompilationError(
            "Assembly IR rejected offline (use creo_new_assembly + assemble_component); "
            "zero Creo calls made.",
            code="CROSSCAD_GAP_REJECTED",
            node_id=first_id,
            errors=errors,
            gaps=[assembly_gap],
            compatibility=compat_by_idx,
            warnings=warnings,
        )
    operations: list[dict[str, Any]] = []
    operation_nodes: list[str] = []
    node_to_labels: dict[str, list[str]] = {}
    used_labels: set[str] = set()
    node_types: dict[str, str] = {}
    sketch_nodes: dict[str, dict[str, Any]] = {}
    helix_specs: dict[str, dict[str, Any]] = {}
    nodes_order: dict[str, int] = {}
    sketch_intent_metas: list[dict[str, Any]] = []

    sheet = isinstance(nodes, list) and any(
        isinstance(n, dict) and isinstance(n.get("type"), str) and n["type"] in SHEET_NODES
        for n in nodes
    )
    if sheet:
        if not errors and not gaps:
            from creo_mechdog.crosscad.sheetmetal_map import split_sheet_prefix

            try:
                sheet_prefix, post_nodes = split_sheet_prefix(nodes)
                operations, node_to_labels = lower_sheet(sheet_prefix, warnings)
            except SheetGap as exc:
                nid = exc.node["id"]
                _add_gap(
                    gaps,
                    node_id=nid,
                    node_type=exc.node["type"],
                    code="GAP_EXT_PRECONDITION_FAILED",
                    message=str(exc),
                    hint=exc.hint,
                )
                for entry in compat_by_idx:
                    if entry["node_id"] == nid:
                        entry.update(status="gap", reason_code=gaps[-1]["code"], hint=exc.hint)
            else:
                operation_nodes = [op["label"] for op in operations]
                prefix_len = len(sheet_prefix)
                for entry in compat_by_idx[:prefix_len]:
                    entry["status"] = "compiled"
                if post_nodes:
                    for idx, raw_node in enumerate(nodes):
                        if isinstance(raw_node, dict) and isinstance(raw_node.get("id"), str):
                            nodes_order[raw_node["id"]] = idx
                    for s_node in sheet_prefix:
                        snid, sntype = s_node.get("id"), s_node.get("type")
                        if isinstance(snid, str) and isinstance(sntype, str):
                            node_types[snid] = sntype
                            used_labels.add(snid)
                            for lbl in node_to_labels.get(snid) or ():
                                used_labels.add(lbl)
                            if sntype == "sketch":
                                sketch_nodes[snid] = s_node
                    for offset, node in enumerate(post_nodes):
                        pos = prefix_len + offset
                        if not isinstance(node, dict):
                            continue
                        nid = node.get("id")
                        ntype = node.get("type")
                        if isinstance(nid, str) and isinstance(ntype, str):
                            node_types[nid] = ntype
                            if ntype == "sketch":
                                sketch_nodes[nid] = node
                        compat_entry = compat_by_idx[pos] if pos < len(compat_by_idx) else None
                        if compat_entry is not None and compat_entry.get("status") in (
                            "error",
                            "gap",
                        ):
                            continue
                        if not isinstance(nid, str) or not isinstance(ntype, str):
                            continue
                        gap_before = len(gaps)
                        node_ops, node_op_ids, produced = _compile_node(
                            node,
                            pos=pos,
                            by_type=by_type,
                            node_types=node_types,
                            nodes_order=nodes_order,
                            graph_nodes=nodes,
                            sketch_nodes=sketch_nodes,
                            helix_specs=helix_specs,
                            used_labels=used_labels,
                            gaps=gaps,
                            warnings=warnings,
                            skip_sw_datum_flip=skip_sw_datum_flip,
                            canonical_datum=direction_basis == "canonical_datum",
                            profile_13=profile_report.schema_version == PROFILE_130_SCHEMA,
                            catia_source=effective_source_cad == "catia",
                            point_hole_into_material=effective_source_cad
                            in ("catia", "solidworks"),
                            prior_compiled_ops=operations,
                            apply_sketch_intent=apply_sketch_intent,
                            sketch_intent_metas=sketch_intent_metas,
                        )
                        node_gaps = gaps[gap_before:]
                        if node_gaps:
                            if compat_entry is not None:
                                compat_entry["status"] = "gap"
                                compat_entry["reason_code"] = node_gaps[0]["code"]
                                compat_entry["message"] = node_gaps[0]["message"]
                                compat_entry["hint"] = node_gaps[0]["hint"]
                        else:
                            if compat_entry is not None:
                                compat_entry["status"] = "compiled"
                            operations.extend(node_ops)
                            operation_nodes.extend(node_op_ids)
                            node_to_labels[nid] = produced
    elif isinstance(nodes, list) and not (
        errors and profile_report.schema_version == PROFILE_130_SCHEMA
    ):
        for idx, raw_node in enumerate(nodes):
            if isinstance(raw_node, dict) and isinstance(raw_node.get("id"), str):
                nodes_order[raw_node["id"]] = idx
        for pos, node in enumerate(nodes):
            if not isinstance(node, dict):
                continue
            nid = node.get("id")
            ntype = node.get("type")
            if isinstance(nid, str) and isinstance(ntype, str):
                node_types[nid] = ntype
                if ntype == "sketch":
                    sketch_nodes[nid] = node

            compat_entry = compat_by_idx[pos] if pos < len(compat_by_idx) else None
            # Only skip compilation for nodes with structural errors or unresolved profile GAPs;
            # still walk every remaining node so ALL compile-time GAPs are collected in one pass.
            if compat_entry is not None and compat_entry.get("status") in ("error", "gap"):
                continue
            if not isinstance(nid, str) or not isinstance(ntype, str):
                continue

            gap_before = len(gaps)
            node_ops, node_op_ids, produced = _compile_node(
                node,
                pos=pos,
                by_type=by_type,
                node_types=node_types,
                nodes_order=nodes_order,
                graph_nodes=nodes,
                sketch_nodes=sketch_nodes,
                helix_specs=helix_specs,
                used_labels=used_labels,
                gaps=gaps,
                warnings=warnings,
                skip_sw_datum_flip=skip_sw_datum_flip,
                canonical_datum=direction_basis == "canonical_datum",
                profile_13=profile_report.schema_version == PROFILE_130_SCHEMA,
                catia_source=effective_source_cad == "catia",
                point_hole_into_material=effective_source_cad in ("catia", "solidworks"),
                prior_compiled_ops=operations,
                apply_sketch_intent=apply_sketch_intent,
                sketch_intent_metas=sketch_intent_metas,
            )
            node_gaps = gaps[gap_before:]
            if node_gaps:
                if compat_entry is not None:
                    compat_entry["status"] = "gap"
                    compat_entry["reason_code"] = node_gaps[0]["code"]
                    compat_entry["message"] = node_gaps[0]["message"]
                    compat_entry["hint"] = node_gaps[0]["hint"]
            else:
                if compat_entry is not None:
                    compat_entry["status"] = "compiled"
                operations.extend(node_ops)
                operation_nodes.extend(node_op_ids)
                node_to_labels[nid] = produced

    # BUG-348: Static multi-body consistency check — every body label named by
    # boolean_bodies must originate from an independent solid body creator
    # (either the first solid-adding op, an op with new_body=True, or a prior
    # boolean_bodies/geometry_transform), OR be a cut/in-place feature label that
    # resolves to an existing body via ProSolidBodyFeaturesGet.
    solid_body_labels: set[str] = set()
    inherited_body_labels: set[str] = set()
    first_solid_seen = False
    for idx_op, op_item in enumerate(operations):
        op_name = op_item.get("op")
        op_lbl = op_item.get("label")
        if op_name in ("extrude", "revolve", "sweep", "loft", "thicken", "solidify", "box"):
            is_add = op_item.get("mode", "add") == "add"
            if isinstance(op_lbl, str) and not is_add:
                inherited_body_labels.add(op_lbl)
            if is_add and isinstance(op_lbl, str):
                if not first_solid_seen:
                    first_solid_seen = True
                    solid_body_labels.add(op_lbl)
                elif op_item.get("new_body") is True:
                    solid_body_labels.add(op_lbl)
        elif op_name == "import_geometry" and isinstance(op_lbl, str):
            first_solid_seen = True
            solid_body_labels.add(op_lbl)
        elif op_name == "geometry_transform" and isinstance(op_lbl, str):
            solid_body_labels.add(op_lbl)
        elif op_name == "boolean_bodies":
            if not allow_external_refs:
                for role in ("targets", "tools"):
                    for ref in op_item.get(role) or ():
                        if isinstance(ref, dict) and ref.get("kind") == "body":
                            rlbl = ref.get("label")
                            if (
                                isinstance(rlbl, str)
                                and rlbl not in solid_body_labels
                                and rlbl not in inherited_body_labels
                            ):
                                nid_err = (
                                    operation_nodes[idx_op]
                                    if idx_op < len(operation_nodes)
                                    else op_lbl
                                )
                                warnings.append(
                                    {
                                        "code": "CROSSCAD_BODY_LABEL_NOT_INDEPENDENT",
                                        "node_id": nid_err,
                                        "message": (
                                            f"combine '{nid_err}' references body label '{rlbl}' "
                                            "which was not created as an independent body "
                                            "(missing merge_result=false / new_body=true on creator)."
                                        ),
                                        "hint": (
                                            f"Set merge_result=false on node '{rlbl}' so it "
                                            "creates an independent solid body before combine."
                                        ),
                                    }
                                )
            if isinstance(op_lbl, str):
                solid_body_labels.add(op_lbl)

    for issue in undeclared:
        gaps.append(issue)
        for entry in compat_by_idx:
            if entry.get("node_id") == issue.get("node_id") and entry.get("status") != "gap":
                entry.update(status="gap", reason_code=issue["code"], hint=issue.get("hint"))
    if errors or gaps:
        first_node = (errors[0].get("node_id") if errors else None) or (
            gaps[0].get("node_id") if gaps else None
        )
        if any(e.get("code") == "EXTENSION_REQUIRED_UNSUPPORTED" for e in errors):
            code = "EXTENSION_REQUIRED_UNSUPPORTED"
        else:
            unsupported = (
                bool(undeclared)
                or any(
                    e.get("code") in ("UNDECLARED_VENDOR_FIELD", "UNCALIBRATED_EXTRUDE_SUBMODE")
                    for e in errors
                )
                or any(g.get("code") == "GAP_UNSUPPORTED_SUBMODE" for g in gaps)
            )
            code = (
                "CROSSCAD_PROFILE_INVALID"
                if errors and not unsupported
                else "CROSSCAD_GAP_REJECTED"
            )
        summary_parts: list[str] = []
        if errors:
            summary_parts.append(f"{len(errors)} profile error(s)")
        if gaps:
            summary_parts.append(f"{len(gaps)} GAP(s)")
        skeleton_info = detect_skeleton_ir(graph)
        raise CrossCADCompilationError(
            "SW graph rejected offline (" + ", ".join(summary_parts) + "); zero Creo calls made.",
            code=code,
            node_id=first_node,
            errors=errors,
            gaps=gaps,
            compatibility=compat_by_idx,
            warnings=warnings,
            suspected_skeleton_ir=bool(skeleton_info),
            hint=skeleton_info["hint"] if skeleton_info else None,
            skeleton_ir_stats=skeleton_info["skeleton_ir_stats"] if skeleton_info else None,
        )

    # P2-9(2): Auto-close open non-thin revolve contours whose two dangling
    # endpoints lie on revolve.axis (e.g. SW axis marked construction=true).
    _close_revolve_axis_contours(operations, warnings)
    # BUG-362: The MCP route submits raw_operations. Inject revolve centerlines
    # for BOTH solid and surface revolves before deepcopy so raw_operations always
    # carries the centerline entity and avoids REVOLVE_SKETCH_POINTS_DISTORTED.
    _inject_revolve_centerlines(operations)
    raw_ops = copy.deepcopy(operations)
    try:
        validated_ops = validate_operations(operations)
    except PreflightError as exc:
        raise CrossCADCompilationError(
            f"Compiled Creo operation validation failed: {exc}",
            code="IR_PREFLIGHT_REJECTED",
            errors=_attach_node_ids(exc.errors, operation_nodes),
            gaps=gaps,
            compatibility=compat_by_idx,
            warnings=warnings,
        ) from exc
    except ValidationError as exc:
        issues = _validation_error_issues(exc, operations, operation_nodes)
        first_node = issues[0].get("node_id") if issues else None
        raise CrossCADCompilationError(
            f"Compiled Creo operation schema validation failed: {exc}",
            code="IR_SCHEMA_VALIDATION_FAILED",
            node_id=first_node,
            errors=issues,
            gaps=gaps,
            compatibility=compat_by_idx,
            warnings=warnings,
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise CrossCADCompilationError(
            f"Compiled Creo operation validation failed: {exc}",
            code="IR_SCHEMA_VALIDATION_FAILED",
            gaps=gaps,
            compatibility=compat_by_idx,
            warnings=warnings,
        ) from exc

    preflight = run_static_preflight(
        validated_ops,
        known_labels=None,
        operation_nodes=operation_nodes,
        check_unresolved=not allow_external_refs,
        include_warnings=True,
    )
    if preflight.errors:
        issues = _attach_node_ids(preflight.errors, operation_nodes)
        first = issues[0]
        raise CrossCADCompilationError(
            "Static preflight rejected compiled plan: "
            + "; ".join(str(i.get("reason") or i.get("code")) for i in issues[:3]),
            code="IR_PREFLIGHT_REJECTED",
            node_id=first.get("node_id"),
            errors=issues,
            gaps=gaps,
            compatibility=compat_by_idx,
            warnings=[*warnings, *list(preflight.warnings)],
        )

    model_name = graph.get("model_name")
    if model_name is not None and not isinstance(model_name, str):
        model_name = None

    return CompiledCrossCAD(
        schema_version=str(profile_report.schema_version),
        profile_version=profile_report.profile_version,
        units=str(graph.get("units", "meters")),
        model_type="sheetmetal" if sheet else "part",
        model_name=model_name,
        operations=validated_ops,
        raw_operations=raw_ops,
        node_to_labels=node_to_labels,
        compatibility=compat_by_idx,
        warnings=[*warnings, *list(preflight.warnings)],
        source_status=str(graph["status"]) if graph.get("status") is not None else None,
        sketch_intent_metas=sketch_intent_metas,
        design_intent_metrics=aggregate_design_intent_metrics(
            graph, sketch_intent_metas=sketch_intent_metas
        ),
    )
