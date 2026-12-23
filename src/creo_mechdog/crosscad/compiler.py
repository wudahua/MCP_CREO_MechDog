"""Deterministic SW Feature Graph IR -> Creo native operations compiler (MIT).

Fail-closed by design: validates the entire graph and collects every profile
error and every compile-time GAP in a single pass before raising. Zero Creo
calls are performed on any rejection.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from creo_mechdog.crosscad.profile import (
    SURFACE_PRODUCERS,
    load_mapping_matrix,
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
from creo_mechdog.crosscad.sketch_map import map_sketch_profile
from creo_mechdog.crosscad.units import (
    is_finite_number,
    is_vec3,
    m_to_mm,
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
from creo_mechdog.schema import validate_operations
from creo_mechdog.static_preflight import run_static_preflight
from creo_mechdog.validation_errors import PreflightError

_CORE_COMPILED_NODES = frozenset(
    {
        "sketch",
        "extrude",
        "revolve",
        "fillet",
        "chamfer",
        "hole",
        "shell",
        "mirror",
        "linear_pattern",
        "circular_pattern",
        "rib",
        "box",
        "surface_extrude",
        "surface_planar",
        "knit_surface",
        "thicken",
        "combine",
        "move_copy_body",
    }
)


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
    ) -> None:
        self.gaps = list(gaps or [])
        self.compatibility = list(compatibility or [])
        self.warnings = list(warnings or [])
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
            if not isinstance(edge, dict) or not is_vec3(edge.get("near")):
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=node_type,
                    code="ANCHOR_UNRESOLVED",
                    message=f"{node_type}.edges[{idx}] is missing a valid 3D 'near' coordinate.",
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


def _compile_node(
    node: dict[str, Any],
    *,
    by_type: dict[str, dict[str, Any]],
    node_types: dict[str, str],
    sketch_nodes: dict[str, dict[str, Any]],
    used_labels: set[str],
    gaps: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Compile one validated SW graph node to Creo operation dicts."""
    node_id = str(node["id"])
    ntype = str(node["type"])
    ops: list[dict[str, Any]] = []
    op_nodes: list[str] = []
    produced: list[str] = []

    if ntype not in _CORE_COMPILED_NODES:
        meta = by_type.get(ntype, {})
        code = meta.get("gap_reason_code") or "GAP_UNSUPPORTED_NODE_V1"
        tier = meta.get("tier", "Ext")
        hint = (
            f"Node '{ntype}' (tier={tier}) is not auto-compiled in M1. "
            f"See docs/interop/MECHDOG_EXCHANGE_PROFILE.md or mapping_matrix.json for preconditions."
        )
        _add_gap(
            gaps,
            node_id=node_id,
            node_type=ntype,
            code=code,
            message=f"Node type '{ntype}' (tier={tier}) is outside the M1 deterministic Core compiler.",
            hint=hint,
        )
        return ops, op_nodes, produced

    if ntype == "sketch":
        frame = node.get("frame")
        if frame is None and isinstance(node.get("ref"), dict):
            frame = node["ref"].get("frame")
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
            ops.append(
                {
                    "op": "sketch",
                    "label": node_id,
                    "plane": frame_to_analytic_plane(frame),
                    "dimensioning": "coordinates",
                    "endpoint_policy": "weld",
                    "max_endpoint_move_mm": 0.01,
                    "entities": entities,
                }
            )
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
        datum = ref.get("datum", "top")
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
        if node.get("region_indices") is not None or node.get("region_anchors") is not None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="extrude region_indices/region_anchors require 3D->2D interior point mapping.",
                hint="Split the sketch into a single closed loop or convert region selection explicitly.",
            )
            return ops, op_nodes, produced

        mode = "add" if node["operation"] == "boss" else "cut"
        end = node.get("end")
        has_explicit_reversed = "reversed" in node and node.get("reversed") is not None
        reversed_flag = bool(node.get("reversed", False))
        # Align explicit reversed against SW canonical datum normal when sketch frame is flipped.
        if has_explicit_reversed and node.get("sketch") in sketch_nodes:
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
                if vec_dot(f_normal, d_normal) < -0.99:
                    reversed_flag = not reversed_flag
        direction = "negative" if reversed_flag else "positive"
        # Single-direction through_all cuts use into_material=True even when `reversed`
        # is explicitly present: SW save_analysis IR exports through-hole cut-extrudes
        # with reversed=False relative to canonical datum normal (pointing away from
        # the solid on top-face holes). into_material measures material extent and
        # always cuts into the existing body (never symmetric, so allowed).
        is_through_all_cut = (
            end == "through_all"
            or node.get("through") is True
            or node.get("depth") in ("through_all", "through")
        )
        use_into_material = (
            mode == "cut"
            and end not in ("mid_plane", "through_all_both")
            and (is_through_all_cut or not has_explicit_reversed)
        )
        op_dict: dict[str, Any] = {
            "op": "extrude",
            "label": node_id,
            "sketch": node["sketch"],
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

        if node.get("depth2") is not None:
            op_dict["depth2"] = m_to_mm(node["depth2"])
        if node.get("from_offset") is not None:
            sign = -1.0 if node.get("from_offset_reverse") else 1.0
            op_dict["start_offset"] = sign * m_to_mm(node["from_offset"])
        if node.get("flip_side_to_cut") is True:
            op_dict["cut_side"] = "outside"
        if node.get("draft_angle") is not None and float(node["draft_angle"]) > 0.0:
            deg = rad_to_deg(node["draft_angle"])
            op_dict["draft_angle"] = deg if node.get("draft_outward") else -deg
        if node.get("thin") is True:
            thin_side, err_msg = _thin_side_map(node.get("thin_type"))
            if err_msg is not None:
                _add_gap(
                    gaps,
                    node_id=node_id,
                    node_type=ntype,
                    code="GAP_UNSUPPORTED_SUBMODE",
                    message=err_msg,
                    hint="Use one_direction, opposite_direction, or mid_plane thin extrude.",
                )
                return ops, op_nodes, produced
            op_dict["thin"] = m_to_mm(node["thin_thickness"])
            op_dict["thin_side"] = thin_side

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
            axis_obj = {
                "kind": "sketch_points",
                "start_mm": pt2_m_to_mm([ax["x1"], ax["y1"]]),
                "end_mm": pt2_m_to_mm([ax["x2"], ax["y2"]]),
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
        ops.append(op_dict)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "fillet":
        if node.get("mode") == "full_round":
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="full_round fillet is not auto-lowered in M1 Core compiler.",
                hint="Use constant-radius fillet with geometric edge anchors.",
            )
            return ops, op_nodes, produced
        if node.get("conic_type") not in (None, 0):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="Non-circular conic fillet is not auto-lowered in M1 Core compiler.",
                hint="Use circular constant-radius fillet.",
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
        }
        if node.get("propagate_tangent", True) is not False:
            op_dict["propagate"] = "chain"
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
        if node.get("propagate_tangent", True) is not False:
            op_dict["propagate"] = "chain"
        ops.append(op_dict)
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "hole":
        if any(
            node.get(k) is not None
            for k in ("counterbore", "countersink", "standard", "thread", "hole_type")
        ):
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="Counterbore/countersink/threaded holes are Ext tier and not auto-lowered in M1.",
                hint="Use a simple drilled hole or specify Creo standard hole parameters explicitly.",
            )
            return ops, op_nodes, produced
        diam_mm = m_to_mm(node["diameter"])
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
                "direction": "negative",
            }
            if node.get("through") is True:
                ext_op["depth_type"] = "through_all"
            else:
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
        if node.get("bodies") is not None:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message="mirror with bodies[] is not lowered in M1 Core compiler.",
                hint="Use mirror.features[] referencing earlier feature nodes.",
            )
            return ops, op_nodes, produced
        non_extrude = [
            (fid, node_types.get(fid))
            for fid in (node.get("features") or [])
            if node_types.get(fid) != "extrude"
        ]
        if non_extrude:
            detail = ", ".join(f"{fid}({ft})" for fid, ft in non_extrude)
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_UNSUPPORTED_SUBMODE",
                message=(
                    f"mirror cannot auto-expand non-extrude feature(s) [{detail}] in Creo "
                    "(ProMirror.h disallows raw PRO_FEATURE items)."
                ),
                hint="Mirror the whole body or mirror the base extrude before patterning.",
            )
            return ops, op_nodes, produced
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
        else:
            datum = plane_in["datum"]
            offset_m = float(plane_in.get("offset", 0.0))
            plane_ref = _emit_datum_plane(
                datum, offset_m, node_id, used_labels, ops, op_nodes, produced
            )
        ops.append(
            {
                "op": "mirror",
                "label": node_id,
                "plane": plane_ref,
                "references": [{"kind": "feature", "label": fid} for fid in node["features"]],
                "keep_original": True,
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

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
        if node.get("features") is not None:
            feats = list(node["features"])
            if len(feats) == 1:
                leader = feats[0]
            else:
                grp_label = make_unique_label(node_id, "_grp", used_labels)
                ops.append(
                    {
                        "op": "feature_group",
                        "label": grp_label,
                        "features": feats,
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
        equal_spacing = bool(node.get("equal_spacing", False))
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

    elif ntype == "rib":
        if node.get("two_sided") is True:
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

    elif ntype == "surface_extrude":
        direction = (
            "symmetric"
            if node.get("mid_plane")
            else ("negative" if node.get("reversed") else "positive")
        )
        ops.append(
            {
                "op": "extrude",
                "label": node_id,
                "sketch": node["sketch"],
                "mode": "surface",
                "depth_type": "blind",
                "depth": m_to_mm(node["depth"]),
                "direction": direction,
            }
        )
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
        try_solid = bool(node.get("try_to_form_solid", False))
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
        side_key = node.get("side", "both")
        side_map = {"side1": "positive", "side2": "negative", "both": "symmetric"}
        side = side_map[side_key]
        # D6: SW thicken(side="both") thickens T on EACH side (total 2T), whereas Creo
        # native thicken side="symmetric" (PRO_THICKEN_BOTH_SIDES) interprets thickness
        # as TOTAL wall thickness (verified: T=2 mm gives R-1..R+1 shell on a 1 mm wall).
        thickness_mm = m_to_mm(node["thickness"])
        if side_key == "both":
            thickness_mm *= 2.0
        ops.append(
            {
                "op": "thicken",
                "label": node_id,
                "reference": {"kind": "quilt_feature", "label": node["surface"]},
                "thickness": thickness_mm,
                "side": side,
                "mode": "add",
            }
        )
        op_nodes.append(node_id)
        produced.append(node_id)
        used_labels.add(node_id)

    elif ntype == "combine":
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
        # coordinate_system axes, i.e. column-vector R = Rz @ Ry @ Rx). Rotated move_copy_body is
        # still gated offline because SW rot_origin / two-step (translate-then-rotate for copy=false)
        # semantics do not have a lossless single geometry_transform equivalent without a pivot CSYS.
        rot = node.get("rotate")
        if is_vec3(rot) and vec_norm(rot) > 1e-12:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="move_copy_body with rotation is Ext tier pending Euler-order calibration (D7).",
                hint="Decompose to pure translation or provide explicit Creo geometry_transform rotation.",
            )
            return ops, op_nodes, produced
        trans = node.get("translate")
        if not is_vec3(trans) or vec_norm(trans) <= 1e-12:
            _add_gap(
                gaps,
                node_id=node_id,
                node_type=ntype,
                code="GAP_EXT_PRECONDITION_FAILED",
                message="move_copy_body requires a non-zero translate [dx, dy, dz] vector in meters.",
                hint="Supply a non-zero translation vector.",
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
        tx, ty, tz = pt3_m_to_mm(trans)
        copy_flag = bool(node.get("copy", False))
        num_copies = int(node.get("num_copies", 1))
        if not is_finite_number(num_copies) or num_copies < 1:
            num_copies = 1
        for k in range(1, num_copies + 1):
            lbl = node_id if k == num_copies else make_unique_label(node_id, f"_c{k}", used_labels)
            ops.append(
                {
                    "op": "geometry_transform",
                    "label": lbl,
                    "references": copy.deepcopy(refs),
                    "translation": [tx * k, ty * k, tz * k],
                    "rotation": [0.0, 0.0, 0.0],
                    "keep_original": copy_flag or (k < num_copies),
                }
            )
            op_nodes.append(node_id)
            produced.append(lbl)
            used_labels.add(lbl)

    return ops, op_nodes, produced


def compile_sw_graph(
    graph: dict[str, Any],
    *,
    allow_external_refs: bool = False,
) -> CompiledCrossCAD:
    """Validate and deterministically compile a SW Feature Graph IR to Creo operations."""
    profile_report = validate_profile(graph, allow_external_refs=allow_external_refs)
    matrix = load_mapping_matrix()
    by_type: dict[str, dict[str, Any]] = matrix["by_type"]

    errors = list(profile_report.errors)
    gaps = list(profile_report.gaps)
    warnings = list(profile_report.warnings)

    # Index compatibility entries by node_id for merging compile-time GAP verdicts.
    compat_by_idx: list[dict[str, Any]] = [dict(c) for c in profile_report.compatibility]

    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    operations: list[dict[str, Any]] = []
    operation_nodes: list[str] = []
    node_to_labels: dict[str, list[str]] = {}
    used_labels: set[str] = set()
    node_types: dict[str, str] = {}
    sketch_nodes: dict[str, dict[str, Any]] = {}

    if isinstance(nodes, list):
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
                by_type=by_type,
                node_types=node_types,
                sketch_nodes=sketch_nodes,
                used_labels=used_labels,
                gaps=gaps,
                warnings=warnings,
            )
            node_gaps = gaps[gap_before:]
            if node_gaps:
                if compat_entry is not None:
                    compat_entry["status"] = "gap"
                    compat_entry["reason_code"] = node_gaps[0]["code"]
                    compat_entry["hint"] = node_gaps[0]["hint"]
            else:
                if compat_entry is not None:
                    compat_entry["status"] = "compiled"
                operations.extend(node_ops)
                operation_nodes.extend(node_op_ids)
                node_to_labels[nid] = produced

    if errors or gaps:
        first_node = (errors[0].get("node_id") if errors else None) or (
            gaps[0].get("node_id") if gaps else None
        )
        code = "CROSSCAD_PROFILE_INVALID" if errors else "CROSSCAD_GAP_REJECTED"
        summary_parts: list[str] = []
        if errors:
            summary_parts.append(f"{len(errors)} profile error(s)")
        if gaps:
            summary_parts.append(f"{len(gaps)} GAP(s)")
        raise CrossCADCompilationError(
            "SW graph rejected offline (" + ", ".join(summary_parts) + "); zero Creo calls made.",
            code=code,
            node_id=first_node,
            errors=errors,
            gaps=gaps,
            compatibility=compat_by_idx,
            warnings=warnings,
        )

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
        model_type="part",
        model_name=model_name,
        operations=validated_ops,
        raw_operations=raw_ops,
        node_to_labels=node_to_labels,
        compatibility=compat_by_idx,
        warnings=[*warnings, *list(preflight.warnings)],
        source_status=str(graph["status"]) if graph.get("status") is not None else None,
    )
