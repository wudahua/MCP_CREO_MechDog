"""Tool-specific reference contracts and compatibility for angular pattern axes."""

from __future__ import annotations

import math
import re
from typing import Annotated, Any

from pydantic import BeforeValidator, WithJsonSchema

from creo_mechdog.capabilities import SURFACE_TRIM_OFFSET_LIMIT

AXIS_DESCRIPTION = (
    "Bare axis selection: {kind:'axis',id:N} from model inspection, or "
    "{kind:'datum_axis_feature',label:'axis_label'}. In axis_pattern only, "
    "{kind:'datum_feature',label:'axis_label'} is a compatibility alias for "
    "datum_axis_feature. A plane normal such as {kind:'datum_plane',axis:'z'} "
    "is not a rotation axis. Do not wrap this selection in reference/edge."
)

PLANE_REFERENCE_DESCRIPTION = (
    "XY/XZ/YZ, or a dictionary with reference selecting "
    "{kind:'datum_plane',id:N} (geometry ID from datum_planes), "
    "{kind:'plane',id:N} (verified planar geometry), {kind:'surface',id:N} "
    "(planar support), or {kind:'datum_feature',label:'plane_label'}. "
    "The dictionary requires the reference container; origin/u_axis are optional "
    "frame fields. A plane/datum_plane id "
    "cannot be combined with axis, normal or offset in the same reference object."
)


def normalize_pattern_axis(value: Any) -> dict[str, Any]:
    """Convert the reported generic datum label to the existing native axis selector."""
    error = "Pattern requires an axis reference. " + AXIS_DESCRIPTION
    if not isinstance(value, dict):
        raise ValueError(error)
    kind = value.get("kind")
    if kind == "axis":
        if type(value.get("id")) is not int or value["id"] < 0:
            raise ValueError(error)
    elif kind in ("datum_axis_feature", "datum_feature"):
        if not isinstance(value.get("label"), str) or not value["label"]:
            raise ValueError(error)
    else:
        raise ValueError(error)
    normalized = dict(value)
    if kind == "datum_feature":
        normalized["kind"] = "datum_axis_feature"
    return normalized


_AXIS_SCHEMA = {
    "description": AXIS_DESCRIPTION,
    "oneOf": [
        {
            "type": "object",
            "properties": {"kind": {"const": "axis"}, "id": {"type": "integer", "minimum": 0}},
            "required": ["kind", "id"],
        },
        *[
            {
                "type": "object",
                "properties": {
                    "kind": {"const": kind},
                    "label": {"type": "string", "minLength": 1},
                },
                "required": ["kind", "label"],
            }
            for kind in ("datum_axis_feature", "datum_feature")
        ],
    ],
}

PatternAxis = Annotated[
    dict[str, Any], BeforeValidator(normalize_pattern_axis), WithJsonSchema(_AXIS_SCHEMA)
]


REVOLVE_AXIS_DESCRIPTION = (
    "Bare axis selection: {kind:'datum_axis_feature',label:'axis_label'} referencing a datum "
    "axis feature created earlier in the same model, {kind:'axis',id:N} from model inspection, "
    "or {kind:'sketch_points',start_mm:[u1,v1],end_mm:[u2,v2]} (shorthand {start_mm:[u1,v1],"
    "end_mm:[u2,v2]}) specifying two 2D points in the sketch's (u,v) frame so the executor adds "
    "or reuses a matching construction centerline in that sketch. Omit axis (or pass null) to "
    "revolve about the sketch's own construction centerline; that sketch must contain exactly "
    "one centerline. Objects without a valid kind or start_mm/end_mm pair (including "
    "{entity:'ax'}), empty objects, non-axis kinds and missing id/label are rejected. The "
    "axis_pattern-only datum_feature alias does not apply here; do not wrap the selection in "
    "reference/entity/edge containers."
)


def _finite_point2(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    out: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        fval = float(item)
        if not math.isfinite(fval):
            return None
        out.append(fval)
    return out


def normalize_revolve_axis(value: Any) -> dict[str, Any]:
    """Reject malformed or non-axis revolve.axis selections before native dispatch (BUG-083)."""
    error = ValueError(
        "Revolve axis is not a valid explicit axis reference. " + REVOLVE_AXIS_DESCRIPTION
    )
    if not isinstance(value, dict) or not value:
        raise error
    kind = value.get("kind")
    if kind is None and set(value.keys()) == {"start_mm", "end_mm"}:
        kind = "sketch_points"
    if not isinstance(kind, str):
        raise error
    if kind == "axis":
        if type(value.get("id")) is not int or value["id"] < 0:
            raise error
        return dict(value)
    if kind == "datum_axis_feature":
        if not isinstance(value.get("label"), str) or not value["label"]:
            raise error
        return dict(value)
    if kind == "sketch_points":
        allowed = {"kind", "start_mm", "end_mm"}
        if not set(value.keys()).issubset(allowed):
            raise error
        start = _finite_point2(value.get("start_mm"))
        end = _finite_point2(value.get("end_mm"))
        if start is None or end is None:
            raise error
        if math.dist(start, end) < 1e-6:
            raise ValueError(
                "Revolve axis sketch_points start_mm and end_mm must be distinct (>= 1e-6 mm). "
                + REVOLVE_AXIS_DESCRIPTION
            )
        return {"kind": "sketch_points", "start_mm": start, "end_mm": end}
    raise error


def validate_planar_reference(value: dict[str, Any], path: str) -> None:
    """Validate geometry-ID selection without changing legacy geometric filters."""
    if "id" in value:
        if any(key in value for key in ("axis", "normal", "offset")):
            raise ValueError(f"{path}: id cannot be combined with axis, normal or offset")
        if type(value["id"]) is not int or not 0 <= value["id"] <= 2147483647:
            raise ValueError(f"{path}.id must be a nonnegative 32-bit integer geometry ID")
        return
    if "normal" in value:
        normal = value["normal"]
        if (
            not isinstance(normal, list)
            or len(normal) != 3
            or any(type(item) not in (int, float) for item in normal)
            or sum(item * item for item in normal) < 1e-12
        ):
            raise ValueError(f"{path}.normal requires a nonzero 3D vector")
    elif value.get("axis", "z") not in ("x", "y", "z"):
        raise ValueError(f"{path}.axis must be x, y or z")


DATUM_PLANE_REFERENCE_KIND_DESCRIPTION = (
    "A datum_plane reference requires an explicit {kind:...} plane selection: "
    "{kind:'datum_plane',id:N}, an axis/normal filter such as "
    "{kind:'datum_plane',axis:'z'}, {kind:'plane',id:N}, {kind:'surface',id:N}, "
    "{kind:'datum_feature',label:'plane_label'} or the three-point form "
    "{kind:'through_points',points:[label_a,label_b,label_c]}. A dictionary "
    "without a string kind is rejected before a job is dispatched instead of "
    "failing inside the executor as a missing JSON key. The executor-internal "
    "{kind:'datum_point_feature',label:...} selection and the external "
    "{thru_points:[...]} spelling are not datum_plane references and are "
    "rejected before a job is dispatched; convert them to the through_points form. "
    "Only {kind:'datum_feature'} honours a label; the id/axis/normal forms are "
    "geometric and refuse one."
)

# Kinds the executor resolves geometrically (by id, axis or normal). A label on
# one of them used to be dropped silently: the 2026-11-04 trim probe submitted
# {kind:'datum_plane',label:'RIGHT'} and the default axis filter (axis z,
# offset 0) selected TOP, so the trim plane landed 20 mm away from the intended
# one and the feature never regenerated.
GEOMETRIC_PLANE_REFERENCE_KINDS = frozenset({"datum_plane", "plane", "surface"})

GEOMETRIC_PLANE_LABEL_DESCRIPTION = (
    "is a geometric plane reference and does not honour a label; the label would be "
    "dropped and the plane chosen by id/axis/normal filter. Use "
    "{kind:'datum_feature',label:'plane_label'} for a feature label, or keep the "
    "geometric form without the label"
)

THROUGH_POINTS_DESCRIPTION = (
    "The three-point form {kind:'through_points',points:[label_a,label_b,label_c]} "
    "takes exactly three distinct datum_points feature labels; each label must be "
    "created by a datum_points operation earlier in the same plan and define a "
    "single point. It cannot be combined with angle, axis or a nonzero offset."
)

# Mirrors schema.Label; kept local so this module stays importable by schema
# without a cycle (the same pattern as feature_state/assembly_replay).
_LABEL_PATTERN = r"^[a-z][a-z0-9_]{0,27}$"

DATUM_PLANE_REFERENCE_KINDS = frozenset(
    {
        "datum_plane",
        "plane",
        "surface",
        "datum_feature",
        "through_points",
        "normal_to_curve",
        "parallel_through_point",
    }
)


def validate_datum_plane_through_points(value: Any, path: str) -> None:
    """Validate the three-point reference shape before dispatch (FEAT-053).

    Three distinct datum_points feature labels only: no four-point fitting and
    no guessing a first point out of a multi-point feature. Whether each label
    really is an earlier single-point datum_points producer is checked at plan
    level in ``schema.validate_operations``.
    """
    error = f"{path}.points: " + THROUGH_POINTS_DESCRIPTION
    points = value.get("points")
    if not isinstance(points, list) or len(points) != 3:
        raise ValueError(error)
    for index, label in enumerate(points):
        if not isinstance(label, str) or not re.fullmatch(_LABEL_PATTERN, label):
            raise ValueError(
                f"{path}.points[{index}] must be a feature label string (lowercase start, "
                "[a-z0-9_], at most 28 characters); " + THROUGH_POINTS_DESCRIPTION
            )
    if len(set(points)) != 3:
        raise ValueError(
            f"{path}.points: three distinct labels are required; " + THROUGH_POINTS_DESCRIPTION
        )


def validate_datum_plane_reference_kind(value: Any, path: str) -> None:
    """Reject kindless or unknown datum_plane references before dispatch (BUG-094).

    The generic reference walk only inspects dictionaries that carry a kind, so a
    kindless reference used to reach the native executor and surface as a JSON
    missing-key error. FEAT-053 adds the through_points form and refuses the
    external/internal spellings that must go through explicit conversion first.
    A label on a geometric kind is refused rather than dropped (2026-11-04).
    """
    if not isinstance(value, dict) or not isinstance(value.get("kind"), str) or not value["kind"]:
        raise ValueError(f"{path}: " + DATUM_PLANE_REFERENCE_KIND_DESCRIPTION)
    kind = value["kind"]
    if kind == "datum_point_feature":
        raise ValueError(
            f"{path}: {{kind:'datum_point_feature',label:...}} is the executor-internal "
            "single-point resolution target, not a datum_plane reference; convert it to "
            "{kind:'through_points',points:[label_a,label_b,label_c]}"
        )
    if kind not in DATUM_PLANE_REFERENCE_KINDS:
        raise ValueError(
            f"{path}: unsupported datum_plane reference kind '{kind}'; "
            + DATUM_PLANE_REFERENCE_KIND_DESCRIPTION
        )
    if kind in GEOMETRIC_PLANE_REFERENCE_KINDS and "label" in value:
        raise ValueError(f"{path}: {{kind:'{kind}',label:...}} {GEOMETRIC_PLANE_LABEL_DESCRIPTION}")
    if kind == "through_points":
        validate_datum_plane_through_points(value, path)


DATUM_PLANE_AXIS_DESCRIPTION = (
    "A datum_plane angle axis requires {kind:'axis',id:N} from model inspection or "
    "{kind:'datum_axis_feature',label:'axis_label'} created earlier in the same "
    "model. A plane reference such as {kind:'datum_plane',axis:'z'} and a "
    "datum_feature plane label are not rotation axes; the axis_pattern-only "
    "datum_feature alias does not apply here."
)


def validate_datum_plane_axis(value: Any, path: str) -> None:
    """Reject plane-like or malformed datum_plane angle axes before dispatch (BUG-094).

    The native executor resolves datum_feature to a plane surface, so accepting it
    here would silently angle the plane about a face instead of the intended axis.
    """
    error = f"{path}: " + DATUM_PLANE_AXIS_DESCRIPTION
    if not isinstance(value, dict):
        raise ValueError(error)
    kind = value.get("kind")
    if kind == "axis":
        if type(value.get("id")) is not int or value["id"] < 0:
            raise ValueError(error)
    elif kind == "datum_axis_feature":
        if not isinstance(value.get("label"), str) or not value["label"]:
            raise ValueError(error)
    else:
        raise ValueError(error)


def validate_sketch_plane_frame(value: dict[str, Any], path: str) -> None:
    """Check the dictionary wrapper and numeric frame before native resolution.

    Supports both:
    - support-referenced frame: ``{"reference": {kind: ...}, "origin"?: ..., "u_axis"?: ..., "v_axis"?: ..., "flip"?: ...}``
    - reference-free analytic plane (FEAT-158 / P1-1): ``{"origin": [x,y,z], "normal"?: [nx,ny,nz], "u_axis"?: [...], "v_axis"?: [...], "flip"?: ...}``
      requiring ``origin`` plus either ``normal`` or both ``u_axis`` and ``v_axis``.
    """
    reference = value.get("reference")
    analytic = (
        reference is None
        and "origin" in value
        and ("normal" in value or ("u_axis" in value and "v_axis" in value))
    )
    if not analytic:
        if not isinstance(reference, dict) or not isinstance(reference.get("kind"), str):
            raise ValueError(
                f"{path}.reference requires a {{kind:...}} support selection, or supply an "
                "analytic plane with {origin, normal, u_axis?} / {origin, u_axis, v_axis} "
                '(for main coordinate planes pass plane="XY"|"XZ"|"YZ" with offset in mm, '
                'or pass reference={"kind":"datum_feature","label":...} / {"kind":"surface","id":N})'
            )
    else:
        allowed_analytic = {"origin", "normal", "u_axis", "v_axis", "flip"}
        extra = sorted(k for k in value if k not in allowed_analytic and k != "reference")
        if extra:
            raise ValueError(
                f"{path}: unknown analytic plane field(s) {extra}; "
                f"allowed fields: {sorted(allowed_analytic)}"
            )
    for key in ("origin", "normal", "u_axis", "v_axis"):
        if key not in value:
            continue
        vector = value[key]
        if (
            not isinstance(vector, list)
            or len(vector) != 3
            or any(type(item) not in (int, float) for item in vector)
        ):
            raise ValueError(f"{path}.{key} requires a numeric 3D vector")
        if key in ("normal", "u_axis", "v_axis") and sum(item * item for item in vector) < 1e-18:
            raise ValueError(f"{path}.{key} must be a nonzero direction vector")
    if "flip" in value and not isinstance(value["flip"], bool):
        raise ValueError(f"{path}.flip requires a boolean")
    u_axis, v_axis, normal = value.get("u_axis"), value.get("v_axis"), value.get("normal")
    if isinstance(u_axis, list) and isinstance(v_axis, list):
        # BUG-187: an explicit frame must be orthonormal; otherwise the native
        # side would silently renormalize one axis and flip the other.
        dot_uv = sum(a * b for a, b in zip(u_axis, v_axis))
        nu = sum(a * a for a in u_axis) ** 0.5
        nv = sum(b * b for b in v_axis) ** 0.5
        if abs(dot_uv) > 1e-6 * nu * nv:
            raise ValueError(f"{path}.u_axis and {path}.v_axis must be orthogonal")
    if isinstance(normal, list):
        nn = sum(c * c for c in normal) ** 0.5
        for axis_name, axis_vec in (("u_axis", u_axis), ("v_axis", v_axis)):
            if not isinstance(axis_vec, list):
                continue
            na = sum(a * a for a in axis_vec) ** 0.5
            cx = axis_vec[1] * normal[2] - axis_vec[2] * normal[1]
            cy = axis_vec[2] * normal[0] - axis_vec[0] * normal[2]
            cz = axis_vec[0] * normal[1] - axis_vec[1] * normal[0]
            if (cx * cx + cy * cy + cz * cz) ** 0.5 < 1e-6 * na * nn:
                raise ValueError(f"{path}.{axis_name} is parallel to {path}.normal")
        if isinstance(u_axis, list) and isinstance(v_axis, list):
            uxv = [
                u_axis[1] * v_axis[2] - u_axis[2] * v_axis[1],
                u_axis[2] * v_axis[0] - u_axis[0] * v_axis[2],
                u_axis[0] * v_axis[1] - u_axis[1] * v_axis[0],
            ]
            n_uxv = sum(c * c for c in uxv) ** 0.5
            align = sum(a * b for a, b in zip(uxv, normal)) / (n_uxv * nn)
            if abs(align) < 1.0 - 1e-4:
                raise ValueError(
                    f"{path}.normal must be perpendicular to both {path}.u_axis and {path}.v_axis"
                )
            if align < 0.0 and not value.get("flip", False):
                raise ValueError(
                    f"{path}.u_axis x {path}.v_axis opposes {path}.normal; "
                    "reverse u_axis/v_axis or normal (or set flip=true)"
                )


_REVOLVE_AXIS_SCHEMA = {
    "description": REVOLVE_AXIS_DESCRIPTION,
    "oneOf": [
        {
            "type": "object",
            "properties": {"kind": {"const": "axis"}, "id": {"type": "integer", "minimum": 0}},
            "required": ["kind", "id"],
        },
        {
            "type": "object",
            "properties": {
                "kind": {"const": "datum_axis_feature"},
                "label": {"type": "string", "minLength": 1},
            },
            "required": ["kind", "label"],
        },
        {
            "type": "object",
            "properties": {
                "kind": {"const": "sketch_points"},
                "start_mm": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                },
                "end_mm": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                },
            },
            "required": ["kind", "start_mm", "end_mm"],
        },
    ],
}

RevolveAxis = Annotated[
    dict[str, Any], BeforeValidator(normalize_revolve_axis), WithJsonSchema(_REVOLVE_AXIS_SCHEMA)
]


def reference_capabilities() -> dict[str, Any]:
    """Keep the legacy example keys while spelling out each parameter's full shape."""
    plane = {"kind": "datum_plane", "axis": "z", "offset": 0}
    # BUG-116 (0.19.3 feedback): a draft neutral plane is resolved by geometry
    # position, so the safe example is the geometric form. The datum_plane form
    # only works while exactly one datum plane sits at that offset; on a model
    # with several parallel planes at the same height it is refused.
    neutral_plane = {"kind": "plane", "normal": [0, 0, 1], "offset": 0}
    datum_plane_id = {"kind": "datum_plane", "id": 163}
    plane_id = {"kind": "plane", "id": 163}
    face = {"kind": "surface", "id": 11}
    edge = {"kind": "edge", "id": 12}
    axis = {"kind": "axis", "id": 83}
    axis_label = {"kind": "datum_axis_feature", "label": "axis_label"}
    return {
        "datum_plane": plane,
        "datum_plane_id": datum_plane_id,
        "plane_id": plane_id,
        "planar_solid_face": {"kind": "plane", "normal": [0, 0, 1], "offset": 10},
        "raw_face": face,
        "raw_edge": edge,
        "datum_label": {"kind": "datum_feature", "label": "plane_label"},
        "raw_axis": axis,
        "axis_label": axis_label,
        "syntax": {
            "single_selection": "A bare {kind:...} object, passed directly to the named parameter",
            "geometry_id": "Model geometry ID from inspection, not a feature ID",
            "plane_id": "datum_plane.id comes from datum_planes; plane.id must resolve to planar geometry. id excludes axis/normal/offset in that same reference object",
            "feature_label": "An MCP feature alias; use the geometry-specific kind",
            "datum_feature": "Normally a datum plane label; axis_pattern.axis accepts it as an axis-label compatibility alias",
            "example_ids": "IDs below are illustrative. Inspect the actual model and replace them; labels must exist in that model",
            "collection_vs_selection": "Round/chamfer sets and sketch supports contain selections; they are not interchangeable with a single selection",
            "hole_same_plan_placement": (
                "To place holes in the same creo_execute_plan after an extrude/revolve, use "
                "{kind:'feature_face', feature:'base_extrude', face:'top'} or "
                "{kind:'point_on_face', point_mm:[x,y,z], normal:[0,0,1]} (with point_on_face, "
                "reference1/reference2 may be omitted). Bare {type:'point', ...} without 'kind' "
                "is rejected offline."
            ),
            "plane_by_position": (
                "IMPORTANT distinction: {kind:'plane', normal:[0,1,0], offset:0.5} matches ANY "
                "existing planar solid face or datum plane at that geometric position; "
                "{kind:'datum_plane', axis:'y', offset:0.5} ONLY matches an existing datum plane "
                "sitting at that exact offset and is refused when none or several parallel datum "
                "planes sit at that offset. For a sketch on an arbitrary analytic plane that does "
                "not yet exist in the model, pass plane={'origin':[x,y,z], 'normal':[nx,ny,nz], "
                "'u_axis'?:[...], 'v_axis'?:[...]} directly on the sketch op — no separate "
                "datum_points/datum_plane ops needed"
            ),
            "analytic_sketch_plane": (
                "SketchOp.plane accepts a reference-free analytic plane dict "
                "{'origin':[x,y,z], 'normal':[nx,ny,nz], 'u_axis'?:[...], 'v_axis'?:[...]} "
                "(or {'origin':[x,y,z], 'u_axis':[...], 'v_axis':[...]}). The executor creates "
                "the supporting datum plane automatically and pins the exact local frame."
            ),
            "through_points_multi_point": (
                "datum_plane {kind:'through_points', points:[a, b, c]} accepts either three "
                "single-point datum_points feature labels OR three individual point 'name' values "
                "defined in a single earlier multi-point datum_points operation."
            ),
            "edge_filter_dihedral": (
                "edge_filter supports: on_face ({kind:'surface', id:N} OR geometric "
                "{kind:'plane', normal:[nx,ny,nz], offset:mm, tolerance_mm?:0.01}), "
                "adjacent_surface_ids, curve_type ('arc'|'circle'|'line'|'any'), "
                "length_range_mm, radius_range_mm, radii_mm, x_range_mm/y_range_mm/z_range_mm, "
                "min_dihedral_deg/max_dihedral_deg ([0, 180] deg), convexity ('convex'|'concave'), "
                "exclude_tangent_edges (<=1 deg), "
                "exclude_coplanar_edges (180-deg planar seam edges), "
                "propagate_tangent_chain (BFS expand G1-tangent neighbor edges sharing a face), "
                "feature_label, "
                "merge_same_circle, expected_count (int or 'all'), "
                "expected_count_mode ('exact'|'at_least'|'closest'), and near_point_mm."
            ),
            "arc_forms": (
                "Sketch Arc accepts three forms: (1) center + start + end (optional radius, "
                "dir=+1/-1 or arc_policy='minor'/'major' so minor arcs never flip >180 deg); "
                "(2) three_points:[start, on_arc, end] (optional arc_policy='minor' guard); "
                "(3) center + radius + start_angle + end_angle/sweep_deg."
            ),
            "sketch_tolerance_order": (
                "Endpoint welding accepts 1e-9 mm; closed-profile detection samples the sketch "
                "with 1e-4 mm; the post-solve geometry deviation gate then uses "
                "geometry_tolerance_mm when supplied, otherwise the input precision (three "
                "printed decimals -> 5e-4 mm, 1e-5 mm floor). A three-decimal TXT arc therefore "
                "does not need a hand-written tolerance"
            ),
            "cut_scope_multi_body": (
                "extrude(mode='cut', scope={'kind':'bodies','body_ids':[...]}) cuts the same "
                "profile from every listed body (up to 100 ids, no duplicates, each must carry "
                "active material). through_all and blind both apply per body; the receipt's "
                "scope_applied.applied_body_ids must equal the request, and a non-target body "
                "that changes fails F08_SCOPE_NON_TARGET_CHANGED and rolls back"
            ),
            "quilt_alias": (
                "Surface-producing operations (surface_loft, surface_fill, surface_trim, "
                "quilt_merge, surface_extend, mirror, surface_round, and mode='surface' "
                "extrude/revolve/sweep) accept optional as_quilt='<alias>' to bind a persistent "
                "cross-job quilt alias in the model ledger (model_id, revision, source feature, "
                "surviving quilt_id). Downstream quilt-consuming operations and read-only queries "
                "accept {'kind':'quilt_alias','alias':'<alias>'} alongside legacy "
                "{'kind':'quilt','id':N} and {'kind':'quilt_feature','label':...}. Stale, "
                "deleted, consumed, or ambiguous aliases fail closed without guessing by bbox/area."
            ),
            "semantic_edge_selectors": (
                "FEAT-271 Task 4.2 adds four specialized semantic edge-chain selectors in "
                "geometry_selectors (no hardcoded integer edge_id/quilt_id in plans): "
                "(1) {kind:'open_loop_nearest', near_point_mm:[x,y,z], tolerance_mm:>0, ...}; "
                "(2) {kind:'shared_interface_edges', between:[party_a, party_b], tolerance_mm:>0, ...}; "
                "(3) {kind:'facing_direction_edges', direction:[dx,dy,dz], angle_tolerance_deg:(0,90], tolerance_mm:>0, ...}; "
                "(4) {kind:'bbox_slice_edges', axis:'x'|'y'|'z', range_mm|relative_range, tolerance_mm:>0, ...}. "
                "Resolution returns candidate_summary, resolved_edge_ids, chain_direction, and "
                "disambiguation for audit receipts; zero match, tie/un-disambiguated multiple matches, "
                "stale revision, or ambiguous tolerance/direction fail closed."
            ),
        },
        "by_tool": {
            "creo_axis_pattern": {
                "axis": axis,
                "axis_label": axis_label,
                "compatibility_axis_label": {"kind": "datum_feature", "label": "axis_label"},
                "compatibility_normalized_to": "datum_axis_feature",
                "requires": "A geometric axis, preceding the leader. A plane's axis/normal does not define a rotation axis",
            },
            "creo_datum_plane": {
                "reference": plane,
                "reference_by_id": datum_plane_id,
                "axis": axis,
            },
            "creo_datum_axis": {
                "references": [{"kind": "datum_plane", "axis": "x"}, plane],
                "references_by_id": [datum_plane_id, {"kind": "datum_plane", "id": 164}],
                "alternative": "A cylindrical face, straight edge or existing axis, subject to actual geometry",
            },
            "creo_datum_csys": {"reference": {"kind": "default_csys"}},
            "creo_datum_points": {"reference": {"kind": "default_csys"}},
            "creo_revolve": {
                "axis": axis_label,
                "axis_geometry_id": axis,
                "omitted_or_null": "Revolve about the sketch's construction centerline; "
                "the sketch must contain exactly one centerline",
                "requires": "A bare axis selection when supplied; the axis_pattern "
                "datum_feature alias does not apply, and structures without kind "
                "(including {entity:'ax'}) are rejected before a job is dispatched",
            },
            "creo_hole": {
                "placement": face,
                "reference1": {"kind": "datum_plane", "axis": "x"},
                "reference2": {"kind": "datum_plane", "axis": "y"},
            },
            # BUG-116: parameter keys only. The datum_plane variant and its
            # single-face requirement are documented in syntax.plane_by_position.
            "creo_draft": {
                "surfaces": [face],
                "neutral_plane": neutral_plane,
                "pull_direction": axis,
            },
            "creo_boolean_bodies": {
                "targets": [{"kind": "body", "id": 1}],
                "targets_by_label": [{"kind": "body", "label": "revolve_body"}],
                "tools": [{"kind": "body", "id": 2}],
                "tools_by_label": [{"kind": "body", "label": "extrude_body"}],
                "requires": (
                    "Explicit distinct body IDs ({kind:'body', id:<int>}) or body labels "
                    "({kind:'body', label:'<creating_feature_label>'}, works for same-plan "
                    "new_body=true features and inspected bodies[].label)"
                ),
            },
            "creo_solidify": {
                "reference": plane,
                "example_mode": "cut",
                "quilt_reference": {"kind": "quilt_feature", "label": "fill_label"},
                "limits": "Quilt add/cut still requires actual geometry and installation-specific acceptance",
            },
            "creo_surface_fill": {
                "sketch": "closed_profile",
                "requires": "Sketch feature label or feature ID, not a {kind:...} selection object",
            },
            "creo_thicken": {"reference": {"kind": "quilt_feature", "label": "fill_label"}},
            "creo_surface_trim": {
                "target": {"kind": "quilt", "id": 21},
                "target_by_label": {"kind": "quilt_feature", "label": "blade_quilt"},
                "tool_quilt": {"kind": "quilt", "id": 22},
                "tool_quilt_by_label": {"kind": "quilt_feature", "label": "trim_fill"},
                "tool_datum_plane": {"kind": "datum_plane", "label": "FRONT"},
                "tool_curve": {"kind": "curve", "id": 41},
                "keep_side": {
                    "values": ["one", "two"],
                    "meaning": (
                        "one/two name the retained region, not a GUI view; the receipt's "
                        "kept_side_basis.side_reference is 'tool_plane_normal' for a quilt "
                        "or datum-plane tool and 'curve_direction' for a curve tool, where "
                        "reversing the curve swaps the retained region. tool_normal is a "
                        "real vector only for a datum-plane tool"
                    ),
                },
                "requires": (
                    "one quilt target and one tool: a quilt ({kind:'quilt',id:N} or "
                    "{kind:'quilt_feature',label:...}), a datum plane by label only, or a "
                    "curve geometry id; target and tool must differ, and one tool only"
                ),
                "rejected": {
                    "labels_on_geometry_kinds": (
                        "geometry kinds take no label: {kind:'quilt',label:...} and "
                        "{kind:'curve',label:...} are refused; use quilt_feature for a "
                        "quilt label and the curve geometry id for a curve"
                    ),
                    "datum_plane_id": (
                        "{kind:'datum_plane',id:N} is refused for tool: a datum-plane tool "
                        "requires a label"
                    ),
                    "plane_surface_body_kinds": (
                        "{kind:'plane'}, {kind:'surface'} and {kind:'body'} are not quilts "
                        "and are refused as target or tool"
                    ),
                    "tool_lists": "a list of tools is refused; trim takes exactly one tool",
                    "execute_plan_offset_mm": SURFACE_TRIM_OFFSET_LIMIT,
                },
            },
            "creo_project_curve": {
                "target": {"kind": "quilt", "id": 21},
                "target_by_label": {"kind": "quilt_feature", "label": "blade_quilt"},
                "solid_face": {
                    "kind": "surface",
                    "surface_selector": {"feature": "cap", "surface_filter": {"type": 44}},
                },
                "sketch_source": {"kind": "sketch", "label": "stripe"},
                "source": {"kind": "curve", "id": 7},
                "direction_plane_label": {"kind": "datum_feature", "label": "TOP"},
                "direction_axis_label": {"kind": "datum_axis_feature", "label": "axis_label"},
                "direction_curve": {"kind": "curve", "id": 8},
                "side": {
                    "values": ["positive", "negative"],
                    "meaning": (
                        "flips the vector read from direction_ref; the reported basis is "
                        "measured, not named after a GUI view"
                    ),
                },
                "construction": (
                    "the projection is built as a real sweep of the source sketch along "
                    "the direction plus the documented intersect curve, so the model also "
                    "gains a helper surface feature reported as helper_feature_id; the "
                    "direction must be parallel to the source sketch plane normal, the "
                    "target must lie on the requested side, and the source curve must "
                    "belong to a curve feature"
                ),
                "requires": (
                    "one quilt or uniquely selected solid face, one curve id or single-curve sketch, and "
                    "one direction reference that yields a real vector"
                ),
                "rejected": {
                    "source_label": (
                        "{kind:'curve',label:...} is refused: a sketch feature may own "
                        "several curves. Use kind:'sketch' for an unambiguous single curve"
                    ),
                    "edge_or_axis_source": (
                        "{kind:'edge',id:N} and {kind:'axis',id:N} are not projection "
                        "sources; use a curve id or single-curve sketch"
                    ),
                    "direction_datum_plane": (
                        "{kind:'datum_plane',label:...} is refused for direction_ref: that "
                        "resolver drops the label and picks the default plane; use "
                        "{kind:'datum_feature',label:...} for a plane feature"
                    ),
                    "raw_vector": (
                        "a bare [x,y,z] vector or an unsupported kind is refused; the "
                        "direction must come from a datum plane/axis label or a curve id"
                    ),
                    "target_surface_kind": (
                        "Raw surface ids, planes, bodies and multiple faces are refused"
                    ),
                },
            },
            "creo_surface_offset": {
                "reference": {"kind": "quilt", "id": 21},
                "reference_by_label": {"kind": "quilt_feature", "label": "fill_label"},
                "distance": 5.0,
                "side": {
                    "values": ["positive", "negative"],
                    "meaning": (
                        "explicit offset side; the receipt echoes the requested side, and "
                        "the geometric z sign is not read back"
                    ),
                },
                "result": (
                    "an offset wall that can add solid volume, not a standalone offset quilt. "
                    "target_quilt_id identifies the source quilt, not a new downstream quilt. "
                    "The distance is measured from volume/area only for a single planar source "
                    "in an initially empty model; other cases return null with "
                    "offset_distance_status. Use creo_thicken / creo_solidify for their "
                    "separate quilt-to-solid operations"
                ),
                "requires": "one quilt reference; a closed quilt is not required",
                "rejected": {
                    "labels_on_geometry_kinds": (
                        "{kind:'quilt',label:...} is refused; use "
                        "{kind:'quilt_feature',label:...} for a feature label"
                    ),
                    "body_datum_plane_surface_kinds": (
                        "{kind:'body'}, {kind:'datum_plane'}, {kind:'plane'} and "
                        "{kind:'surface'} are not quilts and are refused"
                    ),
                    "offset_mm": (
                        "offset_mm is not a creo_surface_offset parameter; this tool takes "
                        "distance. surface_trim's offset_mm is a different, gated route: "
                        + SURFACE_TRIM_OFFSET_LIMIT
                    ),
                },
            },
            "creo_surface_round": {
                "target": {"kind": "quilt", "id": 21},
                "target_by_label": {"kind": "quilt_feature", "label": "fill_label"},
                "references": [
                    {"surfaces": [{"kind": "surface", "id": 68}, {"kind": "surface", "id": 66}]}
                ],
                "radius": 3.0,
                "requires": (
                    "one quilt target and exactly one reference set holding exactly two "
                    "distinct member faces of that quilt; each face is "
                    "{kind:'surface',id:N} with a geometry id from creo_inspect_model, and "
                    "the radius is one finite constant greater than zero"
                ),
                "rejected": {
                    "multiple_sets": "a second set or a second radius is refused before a job",
                    "edge_chain": (
                        "{'edge':...} and PRO_ROUND_REF_EDGE chains are refused; the route "
                        "takes face pairs only (quilt edge ids are listed by "
                        "creo_measure_surface_group open_edge_records, but no edge-chain round "
                        "route is proved)"
                    ),
                    "variable_or_named_radius": (
                        "variable radius, full/chordal/through-curve radius and custom "
                        "transitions have no field on this operation"
                    ),
                    "solid_or_other_quilt_face": (
                        "a face that the target quilt does not own (a solid face or another "
                        "quilt's face) is refused natively before the feature is created"
                    ),
                },
                "adjacency": (
                    "the two faces must share one edge, and the kernel decides it: the "
                    "2026-11-08 H08 probe measured a non-adjacent pair failing regeneration "
                    "and rolling back instead of being accepted"
                ),
                "result": (
                    "the round stays on the same quilt (quilt_id unchanged, open by nature); "
                    "the receipt carries measured face counts and areas before/after with "
                    "their statuses, closure, radius and the solid-face evidence"
                ),
            },
            "creo_loft": {
                "sections": ["section_a", 42],
                "mode": {"values": ["add"], "meaning": "cut and surface are refused before a job"},
                "surface_mode": (
                    "not available on creo_loft: mode='surface' is refused together with 'cut' "
                    "and new_body=true by capabilities.require_available. Curved ruled surfaces "
                    "use the separate creo_surface_loft tool / surface_loft operation, which "
                    "accepts 2-32 single-curve sections: exactly two are ruled "
                    '(interpolation="straight"), three or more are one smooth blend through '
                    'every section (interpolation="smooth" is required). An optional guides '
                    "list of 2-8 single-curve guide sketches adds a second direction that bends "
                    "the surface (a single guide never regenerates); curve/edge ids and one "
                    "first/last convergence point are FEAT-065 M3 inputs (Creo 12.4.0.0 "
                    "live-verified), and an edge section at either end can be made tangent to "
                    "the face next to it (see by_tool.creo_surface_loft). Closed surfaces stay "
                    "unpublished, and the operation is conditional on Probbl.h in the worker "
                    "build SDK"
                ),
                "requires": (
                    "sketch labels or integer feature IDs ordered by increasing Z, plus the "
                    "resolved Blend callback registration"
                ),
            },
            # FEAT-065/M3/M4: the surface loft's own section/guide shapes and
            # its boundary conditions; all of them were live-verified on Creo
            # 12.4.0.0 on 2026-11-11.
            "creo_surface_loft": {
                "sections": ["section_a", 42],
                "section_curve": {"kind": "curve", "id": 41},
                "section_edge": edge,
                "convergence_point": {"kind": "point", "id": 90},
                "convergence_point_by_label": {"kind": "datum_point_feature", "label": "tip"},
                "guides": ["guide_left", "guide_right"],
                "guide_curve_or_edge": [{"kind": "curve", "id": 43}, {"kind": "edge", "id": 13}],
                "tangent_sections": [edge, {"kind": "edge", "id": 14}],
                "boundary_conditions": [
                    {"boundary": "first_section", "condition": "tangent"},
                    {"boundary": "last_section", "condition": "tangent"},
                ],
                "requires": (
                    "2-32 sections in loft order and optionally 2-8 guides. Each entry is a "
                    "sketch label or integer feature ID (one curve, or two for one closed "
                    "section profile), a curve geometry id {kind:'curve',id:N} such as a "
                    "project_curve curve_id, or an edge geometry id {kind:'edge',id:N}; only "
                    "the first or last section may be one convergence point "
                    "{kind:'point',id:N} or {kind:'datum_point_feature',label:...} (a "
                    "single-point datum_points feature). Every entry names different geometry"
                ),
                "live_status": (
                    "sketch sections and guides, and the curve, edge and point inputs of "
                    "FEAT-065 M3, are Creo 12.4.0.0 live-verified (2026-11-11: edge bridge "
                    "800 mm2 with a 0 mm seam gap, projected-curve section 1131.37 mm2, YZ "
                    "ellipses along X 2075.38 mm2 and 2415.05 mm2 with a convergence point); "
                    "every source record carries live_verified=true and unverified_input_forms "
                    "is always empty"
                ),
                "boundary_condition_rules": (
                    "boundary_conditions is at most 4 {boundary, condition} objects, each "
                    "boundary once. condition='tangent' is accepted only at first_section or "
                    "last_section, and only when that section is an edge {kind:'edge',id:N} "
                    "with a single adjacent face (a quilt boundary edge, e.g. from "
                    "open_edge_records): the surface then leaves the boundary continuing that "
                    "face. The direction is fixed by the boundary, not by the edge or face "
                    "orientation, and has no flip or weight. 2026-11-11 Creo 12.4.0.0: two "
                    "vertical 40x10 mm strips 20 mm apart bridged by their top edges became a "
                    "982.5888 mm2 arch with G1 0.0 deg at both seams (free: the 800 mm2 plane "
                    "at 90 deg). condition='free' is accepted on any boundary and writes nothing"
                ),
                "rejected": {
                    "point_position": (
                        "a point in a middle section, a point guide and two points are refused "
                        "before a job"
                    ),
                    "labels_on_geometry_kinds": (
                        "{kind:'curve',label:...}, {kind:'edge',label:...} and "
                        "{kind:'point',label:...} are refused; name a sketch by its label, use "
                        "geometry ids for curves/edges and datum_point_feature for a point label"
                    ),
                    "quilt_or_face": (
                        "{kind:'quilt'}, {kind:'quilt_feature'} and {kind:'surface'} are not "
                        "chains; pass one of their edges as {kind:'edge',id:N}"
                    ),
                    "unknown_id": (
                        "an id that is not a curve/edge/point of the model fails the job with "
                        "SURFACE_LOFT_INPUT_REJECTED and a failed_loft_input block naming the "
                        "slot, reason, query code and the form to use instead"
                    ),
                    "curvature_or_normal": (
                        "condition 'curvature' (the candidate value kept a 90 deg seam) and "
                        "'normal' (indistinguishable from free on the measured geometry) are "
                        "refused before a job"
                    ),
                    "guide_boundary_condition": (
                        "a non-free condition on first_guide/last_guide is refused before a "
                        "job: guide boundaries were not measured"
                    ),
                    "tangent_on_a_non_edge": (
                        "tangent on a sketch, curve or point section is refused before a job "
                        "(the neighbour face is the edge's own adjacent face); an edge with "
                        "two adjacent faces fails the job with "
                        "SURFACE_LOFT_BOUNDARY_CONDITION_REJECTED before any feature exists"
                    ),
                },
                "edge_ids": (
                    "creo_inspect_model edges enumerate solid faces only; read quilt edge ids "
                    "from creo_measure_surface_group group.open_edge_records (edge_id, "
                    "surface_id, quilt_id, length_mm, endpoints_mm; FEAT-065 T1b, Creo "
                    "12.4.0.0 live-verified) and pick edges by endpoint"
                ),
            },
            "creo_sheetmetal_flange": {
                "edge": edge,
                "requires": (
                    "Edge selection: {kind:'edge',id:N} with the current id from "
                    "creo_inspect_model, or {kind:'edge_geometry',endpoints_mm:"
                    "[[x,y,z],[x,y,z]],tolerance_mm:1e-6} matching exactly one straight "
                    "model edge; no extra reference/edge wrapper"
                ),
            },
            "creo_round": {
                "references": [{"edge": edge}],
                "surface_pair_alternative": [{"surfaces": [face, {"kind": "surface", "id": 13}]}],
                "edge_filter_batch": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "on_face": {
                                "kind": "plane",
                                "normal": [0, 1, 0],
                                "offset": -0.5,
                            },
                            "length_range_mm": [10, 60],
                            "curve_type": "line",
                            "exclude_tangent_edges": True,
                            "expected_count": "all",
                        }
                    }
                ],
                "point_on_curved_edge": {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "center_mm": [0, 0, 0],
                        "radius_mm": 12.7,
                        "axis": [0, 0, 1],
                        "point_mm": [12.7, 0, 0],
                    },
                    "requires": (
                        "point_mm also matches spline/curve edges through the sampled polyline "
                        "when the inspection provides it; if only a curved edge is available and "
                        "the tolerance is not met, use edge id or an explicit endpoints/tolerance "
                        "selector instead of assuming point_mm is line-only"
                    ),
                },
                "full_circle_interrupted": {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "center_mm": [0, 0, 0],
                        "radius_mm": 12.7,
                        "axis": [0, 0, 1],
                        "full_circle": True,
                        "circle_policy": "largest_arc",
                    },
                    "semantics": (
                        "geometry_selector with full_circle=true supports circle_policy='strict' "
                        "(default: reject interrupted circles), 'largest_arc' (pick the longest "
                        "remaining arc), or 'all_arcs' (in round/chamfer, expand to ALL arc "
                        "segments on that circle). Point/endpoint selectors also accept "
                        "ambiguity='nearest' and on_face={kind:'surface', id:...} for vertex "
                        "disambiguation. For broader batch selection, use kind='edge_filter'."
                    ),
                    "receipt": "selected_sweep_deg, total_sweep_deg, total_length_mm, partial_circle='interrupted'",
                },
                "full_round_edge_pair": [{"edges": [edge, {"kind": "edge", "id": 13}]}],
                "full_round_surface_triplet": [
                    {
                        "surfaces": [
                            face,
                            {"kind": "surface", "id": 13},
                            {"kind": "surface", "id": 14},
                        ]
                    }
                ],
                "full_round_requires": (
                    "surface_type='full_round' writes PRO_ROUND_TYPE_FULL for the geometrically "
                    "degenerate case (two R add up to the local width, e.g. a 2.54 mm plate end "
                    "with R1.27 + R1.27). Pass exactly one set: an edge pair or a "
                    "support/support/replace-surface triplet; radius is echoed only and "
                    "reference_mode/curvature_continuous are refused"
                ),
                "requires": "A list of sets: each set contains edge or two surfaces. A list of bare edge selections is not a set list",
            },
            "creo_chamfer": {
                "references": [{"edge": edge}],
                "surface_pair_alternative": [{"surfaces": [face, {"kind": "surface", "id": 13}]}],
                "requires": "Same set structure as creo_round",
            },
            "creo_create_sketch": {
                "plane": {"reference": plane, "origin": [0, 0, 0], "u_axis": [1, 0, 0]},
                "plane_by_datum_id": {"reference": datum_plane_id, "u_axis": [0, 0, 1]},
                "plane_by_geometry_id": {"reference": plane_id, "u_axis": [0, 0, 1]},
                "plane_by_label": {
                    "reference": {"kind": "datum_feature", "label": "plane_label"},
                    "u_axis": [0, 0, 1],
                },
                "alternative": "XY/XZ/YZ string for a principal plane",
                "requires": "For a dictionary plane, put the support selection under reference; origin/u_axis are optional frame fields. Use geometry IDs from inspection, not feature IDs; id excludes axis/normal/offset in the same selection",
            },
        },
    }
