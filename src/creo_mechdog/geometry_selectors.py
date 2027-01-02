"""DEV-089 T1: geometric anchor selectors for edges and faces.

A plan normally names a geometry item by the ID read from ``creo_inspect_model``.
Those IDs change whenever the model rebuilds, so a plan that must keep targeting
one physical edge or face can describe it geometrically instead:

    {"kind": "geometry_selector", "target": "edge",
     "endpoints_mm": [[0, 0, 0], [0, 0, 40]], "tolerance_mm": 1e-3}

    {"kind": "geometry_selector", "target": "surface",
     "axis": [0, 0, 1], "radius_mm": 5, "points_mm": [[10, 0, 1]],
     "tolerance_mm": 1e-3}

The frozen batch-1 vocabulary is deliberately narrow:

* ``target`` is ``edge`` or ``surface``.
* An edge selector has three admitted forms (DEV-083/FEAT-068 A0):
  ``endpoints_mm`` (two endpoints, matched in either direction, with an optional
  ``point_mm`` filter), ``point_mm`` alone (one point that must lie on exactly
  one finite straight edge), or ``center_mm`` + ``radius_mm`` (+ optional
  ``axis``) for a circular edge. A single point is never treated as a circle's
  centre and a centre is never treated as a point on the edge.
* A surface selector needs at least one of ``points_mm``, ``center_mm``,
  ``radius_mm`` or ``axis``. ``points_mm`` must lie on the surface, ``axis`` is
  the surface normal (plane) or axis (cylinder) compared sign-insensitively with
  ``axis_tolerance_deg``, and ``radius_mm`` is the cylinder radius.
  ``center_mm`` is compared as the perpendicular distance to the axis line, not
  as an absolute cylinder parameter origin: the SDK origin along an axis is not
  unique, so comparing it would reject copies of the same physical cylinder.
* ``coaxial: "any"`` is an explicit opt-in for a ``concentric``/``insert``
  reference: a full cylinder is often reported as two coaxial half faces, and
  insert only needs their common axis. It requires ``radius_mm`` and ``axis``,
  accepts several matching cylinder pieces, and picks the lowest id
  deterministically. It is refused on round/chamfer/flange anchors and on
  ``mate``/``coincident`` references; the default still requires exactly one
  face.
* A planar or cylindrical surface with ``points_mm`` is checked against both
  the infinite surface equation (distance <= ``tolerance_mm``) AND the trimmed
  face's own axis-aligned bounding box expanded by ``tolerance_mm``. A point on
  the same infinite plane that falls outside a trimmed face's bbox will NOT
  match that face (for example when a fillet trims back the face boundary).
  Separate two coplanar faces whose bboxes overlap with another filter or an
  explicit id.
* ``tolerance_mm`` is required, positive, finite and at most
  ``MAX_TOLERANCE_MM``. Angular error is kept separate in degrees.
* Coordinate space is metric millimetres. ``coordinate_space="model"`` (the
  default) means the frame of the part that owns the geometry.
  ``coordinate_space="assembly"`` means the root-assembly frame and is admitted
  only on the assembly side of a ``component_constraints`` reference that names
  the placed ``assembly_component``. The executor maps those coordinates into
  that component's own frame with the inverse occurrence placement; the moving
  component has no solved pose yet, so assembly-space selectors on
  ``component_reference`` are refused rather than resolved against a guessed
  position.

Zero matches are refused. Multiple matches are refused unless a documented
resolution rule applies. With point-only nearest matching, ties still require
an explicit face or edge. The native executor decides the match; this module
validates the request shape before dispatch.
"""

from __future__ import annotations

import math
import re
from typing import Any

from creo_mechdog.semantic_edge_selectors import (  # noqa: F401
    BBOX_SLICE_EDGES_KIND,
    FACING_DIRECTION_EDGES_KIND,
    OPEN_LOOP_NEAREST_KIND,
    SEMANTIC_EDGE_SELECTOR_KINDS,
    SHARED_INTERFACE_EDGES_KIND,
    SemanticEdgeSelectorError,
    assert_plan_has_no_hardcoded_geometry_ids,
    has_semantic_edge_selectors,
    is_semantic_edge_selector,
    prepare_operations_semantic_edge_selectors,
    resolve_plan_semantic_edge_selectors,
    resolve_semantic_edge_selector,
    validate_semantic_edge_selector,
)

GEOMETRY_SELECTOR_KIND = "geometry_selector"
SEMANTIC_REF_KIND = "semantic_ref"
SEMANTIC_REF_TARGETS = ("surface", "edge", "curve")
SEMANTIC_REF_BBOX_MODES = ("contains", "match")
SEMANTIC_REF_NORMAL_MODES = ("directed", "undirected")
_SEMANTIC_REF_KEYS = frozenset(
    {
        "kind",
        "target",
        "bbox_mm",
        "bbox_mode",
        "normal",
        "normal_mode",
        "normal_tolerance_deg",
        "adjacent_normals",
        "length_mm",
        "length_tolerance_mm",
        "length_range_mm",
        "area_range_mm2",
        "feature",
        "tolerance_mm",
        "hint",
    }
)
EDGE_FILTER_KIND = "edge_filter"
EDGE_FILTER_CURVE_TYPES = ("arc", "circle", "line", "spline", "any")
EDGE_FILTER_COUNT_MODES = ("exact", "at_least", "closest")
_EDGE_FILTER_KEYS = frozenset(
    {
        "kind",
        "curve_type",
        "circle_radius_mm",
        "radius_mm",
        "radius_range_mm",
        "length_range_mm",
        "x_range_mm",
        "y_range_mm",
        "z_range_mm",
        "on_face",
        "adjacent_surface_ids",
        "adjacent_surface_types",
        "feature",
        "expected_count",
        "expected_count_mode",
        # FEAT-178: advisory output marker for the derived mode (accepted on input
        # so a normalized filter can be re-validated, never trusted from input).
        "expected_count_mode_source",
        "near_point_mm",
        "tolerance_mm",
        "merge_same_circle",
        "adjacent_normals",
        "exclude_tangent_edges",
        "exclude_coplanar_edges",
        "propagate_tangent_chain",
        "min_dihedral_deg",
        "max_dihedral_deg",
        "convexity",
    }
)
EDGE_FILTER_CONVEXITIES = ("convex", "concave")
_EDGE_FILTER_FIELD_HINTS: dict[str, str] = {
    "edge_types": "use curve_type ('arc' | 'circle' | 'line' | 'spline' | 'any')",
    "edge_type": "use curve_type ('arc' | 'circle' | 'line' | 'spline' | 'any')",
    "type": "use curve_type ('arc' | 'circle' | 'line' | 'spline' | 'any')",
    "min_length_mm": "use length_range_mm: [min_mm, max_mm]",
    "max_length_mm": "use length_range_mm: [min_mm, max_mm]",
    "length_mm": "use length_range_mm: [min_mm, max_mm]",
    "min_radius_mm": "use radius_range_mm: [min_mm, max_mm]",
    "max_radius_mm": "use radius_range_mm: [min_mm, max_mm]",
    "radius": "use circle_radius_mm (number or list) or radius_range_mm: [min_mm, max_mm]",
}
SELECTOR_TARGETS = ("edge", "surface")
COORDINATE_SPACES = ("model", "assembly")
MAX_TOLERANCE_MM = 1000.0
MAX_AXIS_TOLERANCE_DEG = 90.0
DEFAULT_AXIS_TOLERANCE_DEG = 0.5
MAX_POINTS = 8

_ALLOWED_KEYS = frozenset(
    {
        "kind",
        "target",
        "endpoints_mm",
        "point_mm",
        "points_mm",
        "center_mm",
        "radius_mm",
        "axis",
        "tolerance_mm",
        "axis_tolerance_deg",
        "coordinate_space",
        "coaxial",
        "full_circle",
        "circle_policy",
        "adjacent_normals",
        "feature",
        "on_face",
        "on_faces",
        "length_range_mm",
        "expected_count",
        "ambiguity",
    }
)

DESCRIPTION = (
    "A geometric anchor selector is {kind:'geometry_selector',target:'edge'|'surface',"
    "tolerance_mm:>0,...}. Edges take endpoints_mm (two endpoints, either direction) with an "
    "optional point_mm filter, point_mm alone for one finite straight or circular arc edge "
    "(resolving a shared seam endpoint between two arcs of the same circle to the smallest id), "
    "or center_mm+radius_mm (+axis, +point_mm on the arc span, or full_circle:true to pick one "
    "deterministic arc of a split full circle for round/chamfer propagation; when the circle is "
    "trimmed/interrupted, add circle_policy:'largest_arc' (longest remaining arc) or "
    "circle_policy:'all_arcs' (all arc segments on that circle) and "
    "receive selected_sweep_deg plus total_sweep_deg instead of a refusal) for a circular edge; "
    "surfaces take points_mm on the "
    "surface and/or center_mm/radius_mm/axis with axis_tolerance_deg for the direction. "
    "It must match exactly one current model item (or one split circle when full_circle:true or "
    "point_mm hits the seam between complementary arcs of one circle); zero or multiple matches "
    "are refused. "
    "A model-space edge selector may constrain on_face:{kind:'surface',id:N}. "
    "A model-space edge selector may instead anchor on the shared edge of two faces with "
    "on_faces:[{kind:'surface',id:N},{kind:'surface',id:N}], optionally filtered by "
    "length_range_mm:[min,max] and an expected_count (default 1). expected_count declares how "
    "many edges the pair should share: a mismatch is refused, and a declared count above 1 is "
    "still refused because one edge reference resolves one edge (list one {kind:'edge',id:N} "
    "reference per edge or narrow length_range_mm). "
    "A model-space point_mm-only edge anchor may opt into ambiguity:'nearest', which still "
    "refuses tied distances. "
    "coordinate_space is 'model' (default) or 'assembly'; an assembly-space selector is only "
    "valid on the assembly side of a component constraint that names the placed "
    "assembly_component and is mapped into that component's frame by the executor. "
    "A surface selector may set coaxial:'any' only on an insert/concentric reference; it requires "
    "radius_mm+axis and accepts several coaxial cylinder pieces instead of exactly one face."
)


def is_geometry_selector(value: Any) -> bool:
    return isinstance(value, dict) and value.get("kind") == GEOMETRY_SELECTOR_KIND


def is_semantic_ref(value: Any) -> bool:
    return isinstance(value, dict) and value.get("kind") == SEMANTIC_REF_KIND


def validate_semantic_ref(value: Any, path: str = "semantic_ref") -> dict[str, Any]:
    """Validate a {kind:'semantic_ref', target:'surface'|'edge'|'curve', ...} selector."""
    if not isinstance(value, dict) or value.get("kind") != SEMANTIC_REF_KIND:
        raise ValueError(f"{path} must be an object with kind='semantic_ref'")
    unknown = sorted(set(value) - _SEMANTIC_REF_KEYS)
    if unknown:
        raise ValueError(f"{path}: unknown semantic_ref field(s) {unknown}")

    target = value.get("target")
    if target not in SEMANTIC_REF_TARGETS:
        raise ValueError(
            f"{path}.target must be one of {list(SEMANTIC_REF_TARGETS)}; got {target!r}"
        )

    normalized: dict[str, Any] = {"kind": SEMANTIC_REF_KIND, "target": target}
    tol = _number(value.get("tolerance_mm", 0.05), f"{path}.tolerance_mm")
    if tol <= 0 or tol > MAX_TOLERANCE_MM:
        raise ValueError(f"{path}.tolerance_mm must be > 0 and <= {MAX_TOLERANCE_MM} mm")
    normalized["tolerance_mm"] = tol
    has_constraint = False

    if "bbox_mm" in value:
        bbox = value["bbox_mm"]
        if not isinstance(bbox, dict) or set(bbox) != {"min", "max"}:
            raise ValueError(f"{path}.bbox_mm must be {{min:[x,y,z], max:[x,y,z]}}")
        lo = _point(bbox["min"], f"{path}.bbox_mm.min")
        hi = _point(bbox["max"], f"{path}.bbox_mm.max")
        for axis_i in range(3):
            if lo[axis_i] > hi[axis_i]:
                raise ValueError(
                    f"{path}.bbox_mm requires min[{axis_i}] <= max[{axis_i}]; "
                    f"got {lo[axis_i]} > {hi[axis_i]}"
                )
        normalized["bbox_mm"] = {"min": lo, "max": hi}
        has_constraint = True

    if "bbox_mode" in value:
        mode = value["bbox_mode"]
        if mode not in SEMANTIC_REF_BBOX_MODES:
            raise ValueError(
                f"{path}.bbox_mode must be one of {list(SEMANTIC_REF_BBOX_MODES)}; got {mode!r}"
            )
        normalized["bbox_mode"] = mode

    if "normal" in value:
        vec = _point(value["normal"], f"{path}.normal")
        norm = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
        if norm < 1e-12:
            raise ValueError(f"{path}.normal must be a non-zero 3D vector")
        normalized["normal"] = [c / norm for c in vec]
        has_constraint = True

    if "normal_mode" in value:
        nmode = value["normal_mode"]
        if nmode not in SEMANTIC_REF_NORMAL_MODES:
            raise ValueError(
                f"{path}.normal_mode must be one of {list(SEMANTIC_REF_NORMAL_MODES)}; got {nmode!r}"
            )
        normalized["normal_mode"] = nmode

    if "normal_tolerance_deg" in value:
        deg = _number(value["normal_tolerance_deg"], f"{path}.normal_tolerance_deg")
        if deg <= 0 or deg > MAX_AXIS_TOLERANCE_DEG:
            raise ValueError(
                f"{path}.normal_tolerance_deg must be in (0, {MAX_AXIS_TOLERANCE_DEG}]"
            )
        normalized["normal_tolerance_deg"] = deg

    if "adjacent_normals" in value:
        adj = value["adjacent_normals"]
        if not isinstance(adj, (list, tuple)) or not 1 <= len(adj) <= 32:
            raise ValueError(f"{path}.adjacent_normals must list 1..32 3D normal vectors")
        norm_adj = []
        for idx, item in enumerate(adj):
            vec = _point(item, f"{path}.adjacent_normals[{idx}]")
            n = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
            if n < 1e-12:
                raise ValueError(f"{path}.adjacent_normals[{idx}] must be non-zero")
            norm_adj.append([c / n for c in vec])
        normalized["adjacent_normals"] = norm_adj
        has_constraint = True

    if "length_mm" in value:
        length = _number(value["length_mm"], f"{path}.length_mm")
        if length <= 0:
            raise ValueError(f"{path}.length_mm must be > 0")
        normalized["length_mm"] = length
        has_constraint = True

    if "length_tolerance_mm" in value:
        ltol = _number(value["length_tolerance_mm"], f"{path}.length_tolerance_mm")
        if ltol < 0 or ltol > MAX_TOLERANCE_MM:
            raise ValueError(f"{path}.length_tolerance_mm must be in [0, {MAX_TOLERANCE_MM}]")
        normalized["length_tolerance_mm"] = ltol

    if "length_range_mm" in value:
        normalized["length_range_mm"] = _range_pair(
            value["length_range_mm"], f"{path}.length_range_mm", require_nonnegative=True
        )
        has_constraint = True

    if "area_range_mm2" in value:
        if target != "surface":
            raise ValueError(f"{path}.area_range_mm2 is only valid when target='surface'")
        normalized["area_range_mm2"] = _range_pair(
            value["area_range_mm2"], f"{path}.area_range_mm2", require_nonnegative=True
        )
        has_constraint = True

    if "feature" in value:
        feat = value["feature"]
        if isinstance(feat, bool) or not isinstance(feat, (str, int)):
            raise ValueError(f"{path}.feature must be a feature label (str) or integer feature id")
        if isinstance(feat, str) and not feat.strip():
            raise ValueError(f"{path}.feature label must be non-empty")
        normalized["feature"] = feat

    if "hint" in value:
        if not isinstance(value["hint"], str):
            raise ValueError(f"{path}.hint must be a string")
        normalized["hint"] = value["hint"]

    if not has_constraint:
        raise ValueError(
            f"{path} requires at least one geometric constraint "
            "(bbox_mm, normal, adjacent_normals, length_mm/length_range_mm, or area_range_mm2)"
        )
    return normalized


def is_edge_filter(value: Any) -> bool:
    return isinstance(value, dict) and value.get("kind") == EDGE_FILTER_KIND


def _range_pair(value: Any, path: str, *, require_nonnegative: bool = False) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{path} must be [min_mm, max_mm]")
    low = _number(value[0], f"{path}[0]")
    high = _number(value[1], f"{path}[1]")
    if require_nonnegative and low < 0:
        raise ValueError(f"{path}[0] must be nonnegative")
    if low > high:
        raise ValueError(f"{path} requires min_mm <= max_mm; got [{low}, {high}]")
    return [low, high]


def _validate_on_face(face: Any, path: str) -> dict[str, Any]:
    """Validate on_face: either {kind:'surface', id:N} or {kind:'plane', normal, offset[, tolerance_mm]}."""
    if not isinstance(face, dict):
        raise ValueError(
            f"{path} requires {{kind:'surface',id:N}} or "
            "{kind:'plane',normal:[nx,ny,nz],offset:mm}"
        )
    kind = face.get("kind")
    if kind == "surface":
        if (
            set(face) != {"kind", "id"}
            or type(face["id"]) is not int
            or not 0 <= face["id"] < 2**31
        ):
            raise ValueError(f"{path} requires {{kind:'surface',id:N}} from current inspection")
        return {"kind": "surface", "id": face["id"]}
    if kind == "plane":
        allowed = {"kind", "normal", "offset", "tolerance_mm"}
        unknown = sorted(set(face) - allowed)
        if unknown or "normal" not in face or "offset" not in face:
            raise ValueError(
                f"{path} plane requires {{kind:'plane',normal:[nx,ny,nz],offset:mm}} "
                "(optional tolerance_mm > 0)"
            )
        normal = face["normal"]
        if not isinstance(normal, (list, tuple)) or len(normal) != 3:
            raise ValueError(f"{path}.normal must be a 3-element vector [nx, ny, nz]")
        nx = _number(normal[0], f"{path}.normal[0]")
        ny = _number(normal[1], f"{path}.normal[1]")
        nz = _number(normal[2], f"{path}.normal[2]")
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nlen <= 1e-12:
            raise ValueError(f"{path}.normal must be non-zero")
        offset = _number(face["offset"], f"{path}.offset")
        result: dict[str, Any] = {
            "kind": "plane",
            "normal": [nx / nlen, ny / nlen, nz / nlen],
            "offset": offset,
        }
        if "tolerance_mm" in face:
            tol = _number(face["tolerance_mm"], f"{path}.tolerance_mm")
            if tol <= 0:
                raise ValueError(f"{path}.tolerance_mm must be > 0")
            result["tolerance_mm"] = tol
        return result
    raise ValueError(
        f"{path} requires {{kind:'surface',id:N}} or {{kind:'plane',normal:[nx,ny,nz],offset:mm}}"
    )


def validate_edge_filter(value: Any, path: str = "edge_filter") -> dict[str, Any]:
    """FEAT-125 (MCP-4): validate a batch geometric edge filter for round/chamfer."""
    if not isinstance(value, dict) or value.get("kind") != EDGE_FILTER_KIND:
        raise ValueError(f"{path} must be a dict with kind='edge_filter'")
    unknown = sorted(set(value) - _EDGE_FILTER_KEYS)
    if unknown:
        hints = [
            f"{k!r} -> {_EDGE_FILTER_FIELD_HINTS[k]}"
            for k in unknown
            if k in _EDGE_FILTER_FIELD_HINTS
        ]
        hint_text = ("; hints: " + "; ".join(hints)) if hints else ""
        raise ValueError(
            f"{path}: unknown edge_filter field(s) {unknown}{hint_text}; "
            f"allowed fields: {sorted(_EDGE_FILTER_KEYS)}"
        )
    normalized: dict[str, Any] = {"kind": EDGE_FILTER_KIND}
    tol = _number(value.get("tolerance_mm", 0.05), f"{path}.tolerance_mm")
    if tol <= 0 or tol > MAX_TOLERANCE_MM:
        raise ValueError(
            f"{path}.tolerance_mm must be greater than 0 and at most {MAX_TOLERANCE_MM} mm"
        )
    normalized["tolerance_mm"] = tol
    has_criterion = False

    if "curve_type" in value:
        ct = value["curve_type"]
        if ct not in EDGE_FILTER_CURVE_TYPES:
            raise ValueError(
                f"{path}.curve_type must be one of {list(EDGE_FILTER_CURVE_TYPES)}; got {ct!r}"
            )
        normalized["curve_type"] = ct
        has_criterion = True

    if "radius_mm" in value and "circle_radius_mm" in value:
        raise ValueError(f"{path}: provide either radius_mm or circle_radius_mm, not both")
    raw_radii = value.get("circle_radius_mm", value.get("radius_mm"))
    if raw_radii is not None:
        if isinstance(raw_radii, (list, tuple)):
            if not raw_radii or len(raw_radii) > 16:
                raise ValueError(f"{path}.circle_radius_mm must list 1..16 positive radii")
            radii = [_number(r, f"{path}.circle_radius_mm[{i}]") for i, r in enumerate(raw_radii)]
        else:
            radii = [_number(raw_radii, f"{path}.circle_radius_mm")]
        if any(r <= 0 for r in radii):
            raise ValueError(f"{path}.circle_radius_mm radii must be greater than 0")
        normalized["circle_radius_mm"] = radii
        has_criterion = True

    if "radius_range_mm" in value:
        normalized["radius_range_mm"] = _range_pair(
            value["radius_range_mm"], f"{path}.radius_range_mm", require_nonnegative=True
        )
        has_criterion = True

    for key in ("length_range_mm", "x_range_mm", "y_range_mm", "z_range_mm"):
        if key in value:
            normalized[key] = _range_pair(
                value[key], f"{path}.{key}", require_nonnegative=(key == "length_range_mm")
            )
            has_criterion = True

    if "on_face" in value:
        normalized["on_face"] = _validate_on_face(value["on_face"], f"{path}.on_face")
        has_criterion = True

    if "adjacent_surface_ids" in value:
        sids = value["adjacent_surface_ids"]
        if (
            not isinstance(sids, (list, tuple))
            or not 1 <= len(sids) <= 64
            or any(type(s) is not int or not 0 <= s < 2**31 for s in sids)
        ):
            raise ValueError(
                f"{path}.adjacent_surface_ids must be a list of 1..64 nonnegative surface IDs"
            )
        normalized["adjacent_surface_ids"] = list(sids)
        has_criterion = True

    if "adjacent_surface_types" in value:
        stypes = value["adjacent_surface_types"]
        allowed_stypes = {
            "any",
            "plane",
            "planar",
            "non_planar",
            "nonplanar",
            "cylinder",
            "cylindrical",
            "cone",
            "conical",
            "torus",
            "toroidal",
            "ruled",
            "revolved",
            "spline",
            "b_spline",
            "freeform",
        }
        if (
            not isinstance(stypes, (list, tuple))
            or not 1 <= len(stypes) <= 8
            or any(
                not isinstance(t, str) or t.strip().lower() not in allowed_stypes for t in stypes
            )
        ):
            raise ValueError(
                f"{path}.adjacent_surface_types must be a list of 1..8 surface type names "
                f"from {sorted(allowed_stypes)}"
            )
        normalized["adjacent_surface_types"] = [t.strip().lower() for t in stypes]
        has_criterion = True

    if "feature" in value and value["feature"] is not None:
        feat = value["feature"]
        if isinstance(feat, bool) or not isinstance(feat, (str, int)):
            raise ValueError(f"{path}.feature must be a feature label string or integer feature ID")
        if isinstance(feat, str) and not feat.strip():
            raise ValueError(f"{path}.feature label cannot be empty")
        if isinstance(feat, int) and feat < 0:
            raise ValueError(f"{path}.feature ID must be nonnegative")
        normalized["feature"] = feat
        has_criterion = True

    if "expected_count" in value:
        ec = value["expected_count"]
        if ec == "all":
            # FEAT-156: explicit "all" alias means select every matching edge without a count cap.
            pass
        elif isinstance(ec, bool) or type(ec) is not int or not 1 <= ec <= 200:
            raise ValueError(
                f"{path}.expected_count must be an integer between 1 and 200, or 'all'"
            )
        else:
            normalized["expected_count"] = ec

    # BUG-263: how expected_count is compared against the matched edge set.
    # FEAT-178: near_point_mm only ranks matches under 'closest', so an omitted
    # expected_count_mode is derived as 'closest' instead of being refused; an
    # explicit value always wins and keeps the exact/at_least semantics unchanged.
    mode_explicit = "expected_count_mode" in value
    if mode_explicit:
        mode = value["expected_count_mode"]
    elif "near_point_mm" in value:
        mode = "closest"
    else:
        mode = "exact"
    if mode not in EDGE_FILTER_COUNT_MODES:
        raise ValueError(
            f"{path}.expected_count_mode must be one of {list(EDGE_FILTER_COUNT_MODES)}; "
            f"got {mode!r}"
        )
    normalized["expected_count_mode"] = mode
    if not mode_explicit and mode == "closest":
        # FEAT-178: record where the mode came from for receipts/diagnostics.
        normalized["expected_count_mode_source"] = "derived_near_point"

    # BUG-263: closest mode ranks matched edges by distance to this model-space point
    # and keeps the expected_count nearest ones instead of refusing a larger hit set.
    if "near_point_mm" in value:
        normalized["near_point_mm"] = _point(value["near_point_mm"], f"{path}.near_point_mm")
    if mode == "closest":
        if "expected_count" not in normalized:
            derived_note = (
                ""
                if mode_explicit
                else "; expected_count_mode was derived as 'closest' from near_point_mm "
                "(FEAT-178), so also declare expected_count or pass expected_count_mode "
                "explicitly"
            )
            raise ValueError(
                f"{path}.expected_count_mode='closest' requires expected_count (the number of "
                f"nearest edges to keep){derived_note}"
            )
        if "near_point_mm" not in normalized:
            raise ValueError(
                f"{path}.expected_count_mode='closest' requires near_point_mm:[x,y,z] to rank "
                "matched edges by distance"
            )
    elif "near_point_mm" in normalized:
        raise ValueError(
            f"{path}.near_point_mm is only meaningful with expected_count_mode='closest'"
        )

    if "merge_same_circle" in value and value["merge_same_circle"] is not None:
        msc = value["merge_same_circle"]
        if not isinstance(msc, bool):
            raise ValueError(f"{path}.merge_same_circle must be a boolean")
        normalized["merge_same_circle"] = msc

    if "adjacent_normals" in value and value["adjacent_normals"] is not None:
        adj = value["adjacent_normals"]
        if not isinstance(adj, (list, tuple)) or not 1 <= len(adj) <= 2:
            raise ValueError(f"{path}.adjacent_normals must list 1..2 unit 3D normal vectors")
        normalized["adjacent_normals"] = [
            _unit_vector(item, f"{path}.adjacent_normals[{i}]") for i, item in enumerate(adj)
        ]
        has_criterion = True

    if "exclude_tangent_edges" in value and value["exclude_tangent_edges"] is not None:
        ete = value["exclude_tangent_edges"]
        if not isinstance(ete, bool):
            raise ValueError(f"{path}.exclude_tangent_edges must be a boolean")
        normalized["exclude_tangent_edges"] = ete
        if ete:
            has_criterion = True

    if "exclude_coplanar_edges" in value and value["exclude_coplanar_edges"] is not None:
        ece = value["exclude_coplanar_edges"]
        if not isinstance(ece, bool):
            raise ValueError(f"{path}.exclude_coplanar_edges must be a boolean")
        normalized["exclude_coplanar_edges"] = ece
        if ece:
            has_criterion = True

    if "propagate_tangent_chain" in value and value["propagate_tangent_chain"] is not None:
        ptc = value["propagate_tangent_chain"]
        if not isinstance(ptc, bool):
            raise ValueError(f"{path}.propagate_tangent_chain must be a boolean")
        normalized["propagate_tangent_chain"] = ptc

    if "convexity" in value and value["convexity"] is not None:
        cvx = value["convexity"]
        if not isinstance(cvx, str) or cvx.strip().lower() not in EDGE_FILTER_CONVEXITIES:
            raise ValueError(
                f"{path}.convexity must be one of {list(EDGE_FILTER_CONVEXITIES)}; got {cvx!r}"
            )
        normalized["convexity"] = cvx.strip().lower()
        has_criterion = True

    min_dih: float | None = None
    max_dih: float | None = None
    if "min_dihedral_deg" in value and value["min_dihedral_deg"] is not None:
        min_dih = _number(value["min_dihedral_deg"], f"{path}.min_dihedral_deg")
        if not 0.0 <= min_dih <= 180.0:
            raise ValueError(f"{path}.min_dihedral_deg must be within [0, 180]")
        normalized["min_dihedral_deg"] = min_dih
        has_criterion = True
    if "max_dihedral_deg" in value and value["max_dihedral_deg"] is not None:
        max_dih = _number(value["max_dihedral_deg"], f"{path}.max_dihedral_deg")
        if not 0.0 <= max_dih <= 180.0:
            raise ValueError(f"{path}.max_dihedral_deg must be within [0, 180]")
        normalized["max_dihedral_deg"] = max_dih
        has_criterion = True
    if min_dih is not None and max_dih is not None and min_dih > max_dih:
        raise ValueError(
            f"{path}.min_dihedral_deg ({min_dih}) cannot exceed max_dihedral_deg ({max_dih})"
        )

    if not has_criterion:
        raise ValueError(
            f"{path} requires at least one filter criterion (curve_type, circle_radius_mm, "
            "radius_range_mm, length_range_mm, x_range_mm/y_range_mm/z_range_mm, on_face, "
            "adjacent_surface_ids, convexity, exclude_tangent_edges, or min/max_dihedral_deg)"
        )
    return normalized


def _number(value: Any, path: str) -> float:
    if isinstance(value, bool) or type(value) not in (int, float):
        raise ValueError(f"{path} must be a finite number, not a boolean or string")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{path} must be finite")
    return number


def _point(value: Any, path: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{path} must be [x, y, z]")
    return [_number(item, f"{path}[{index}]") for index, item in enumerate(value)]


def _points(value: Any, path: str, minimum: int, maximum: int) -> list[list[float]]:
    if not isinstance(value, (list, tuple)) or not minimum <= len(value) <= maximum:
        raise ValueError(f"{path} must contain {minimum}..{maximum} [x, y, z] points")
    return [_point(item, f"{path}[{index}]") for index, item in enumerate(value)]


def _unit_vector(value: Any, path: str) -> list[float]:
    vector = _point(value, path)
    length = math.sqrt(sum(component * component for component in vector))
    if abs(length - 1.0) > 1e-6:
        raise ValueError(
            f"{path} must be a unit vector (length 1 within 1e-6); got length {length!r}"
        )
    return vector


def validate_geometry_selector(value: Any, path: str = "selector") -> dict[str, Any]:
    """Validate one geometric selector and return a normalized copy.

    Unknown keys are refused rather than ignored, so a misspelled filter can
    never widen the match silently.
    """
    if not isinstance(value, dict):
        raise ValueError(f"{path}: " + DESCRIPTION)
    if value.get("kind") != GEOMETRY_SELECTOR_KIND:
        raise ValueError(f"{path}: " + DESCRIPTION)
    unknown = sorted(set(value) - _ALLOWED_KEYS)
    if unknown:
        raise ValueError(f"{path}: unknown geometry_selector field(s) {unknown}; " + DESCRIPTION)
    target = value.get("target")
    if target not in SELECTOR_TARGETS:
        raise ValueError(f"{path}.target must be 'edge' or 'surface'; " + DESCRIPTION)
    if "coaxial" in value and target != "surface":
        raise ValueError(
            f"{path}.coaxial is only valid on a surface selector: it relaxes a coaxial "
            "cylinder choice, not an edge choice"
        )
    if "full_circle" in value and target != "edge":
        raise ValueError(
            f"{path}.full_circle is only valid on a circular edge selector (center_mm+radius_mm)"
        )
    if "adjacent_normals" in value and target != "edge":
        raise ValueError(f"{path}.adjacent_normals is only valid on an edge selector")
    if "on_faces" in value and target != "edge":
        raise ValueError(f"{path}.on_faces requires an edge selector")
    if "length_range_mm" in value and target != "edge":
        raise ValueError(f"{path}.length_range_mm requires an edge selector")
    if "expected_count" in value and target != "edge":
        raise ValueError(f"{path}.expected_count requires an edge selector")

    if "tolerance_mm" not in value:
        raise ValueError(
            f"{path}.tolerance_mm is required: every geometric selector records its own "
            "length tolerance in millimetres; " + DESCRIPTION
        )
    tolerance = _number(value["tolerance_mm"], f"{path}.tolerance_mm")
    if tolerance <= 0 or tolerance > MAX_TOLERANCE_MM:
        raise ValueError(
            f"{path}.tolerance_mm must be greater than 0 and at most {MAX_TOLERANCE_MM} mm"
        )

    coordinate_space = value.get("coordinate_space", "model")
    if coordinate_space not in COORDINATE_SPACES:
        raise ValueError(
            f"{path}.coordinate_space must be 'model' or 'assembly'; got {coordinate_space!r}"
        )

    axis_tolerance = value.get("axis_tolerance_deg", DEFAULT_AXIS_TOLERANCE_DEG)
    axis_tolerance = _number(axis_tolerance, f"{path}.axis_tolerance_deg")
    if not 0 < axis_tolerance <= MAX_AXIS_TOLERANCE_DEG:
        raise ValueError(
            f"{path}.axis_tolerance_deg must be greater than 0 and at most "
            f"{MAX_AXIS_TOLERANCE_DEG} degrees"
        )

    normalized: dict[str, Any] = {
        "kind": GEOMETRY_SELECTOR_KIND,
        "target": target,
        "coordinate_space": coordinate_space,
        "tolerance_mm": tolerance,
        "axis_tolerance_deg": axis_tolerance,
    }
    if "feature" in value:
        feature = value["feature"]
        if (
            target not in ("surface", "edge")
            or coordinate_space != "model"
            or not isinstance(feature, str)
            or re.fullmatch(r"[a-z][a-z0-9_]{0,27}", feature) is None
        ):
            raise ValueError(
                f"{path}.feature must be a feature label on a model-space edge or surface selector"
            )
        normalized["feature"] = feature

    if "on_face" in value:
        face = value["on_face"]
        if target != "edge" or coordinate_space != "model":
            raise ValueError(f"{path}.on_face requires a model-space edge selector")
        if (
            not isinstance(face, dict)
            or set(face) != {"kind", "id"}
            or face["kind"] != "surface"
            or type(face["id"]) is not int
            or not 0 <= face["id"] < 2**31
        ):
            raise ValueError(
                f"{path}.on_face requires {{kind:'surface',id:N}} from current inspection"
            )
        normalized["on_face"] = {"kind": "surface", "id": face["id"]}
    if "ambiguity" in value:
        if (
            value["ambiguity"] != "nearest"
            or target != "edge"
            or coordinate_space != "model"
            or "point_mm" not in value
            or {"endpoints_mm", "center_mm", "radius_mm"} & value.keys()
        ):
            raise ValueError(
                f"{path}.ambiguity='nearest' requires a model-space point_mm-only edge anchor"
            )
        normalized["ambiguity"] = "nearest"

    if target == "edge":
        if "adjacent_normals" in value and value["adjacent_normals"] is not None:
            adj = value["adjacent_normals"]
            if not isinstance(adj, (list, tuple)) or not 1 <= len(adj) <= 2:
                raise ValueError(f"{path}.adjacent_normals must list 1..2 unit 3D normal vectors")
            normalized["adjacent_normals"] = [
                _unit_vector(item, f"{path}.adjacent_normals[{i}]") for i, item in enumerate(adj)
            ]
        if "points_mm" in value:
            raise ValueError(
                f"{path}.points_mm is a surface filter; an edge selector uses endpoints_mm, "
                "point_mm, or center_mm/radius_mm for a circular edge"
            )
        if "on_faces" in value:
            faces = value["on_faces"]
            if coordinate_space != "model":
                raise ValueError(f"{path}.on_faces requires a model-space edge selector")
            if (
                not isinstance(faces, (list, tuple))
                or len(faces) != 2
                or any(
                    not isinstance(face, dict)
                    or set(face) != {"kind", "id"}
                    or face["kind"] != "surface"
                    or type(face["id"]) is not int
                    or not 0 <= face["id"] < 2**31
                    for face in faces
                )
            ):
                raise ValueError(
                    f"{path}.on_faces requires exactly two {{kind:'surface',id:N}} from the "
                    "current inspection"
                )
            if faces[0]["id"] == faces[1]["id"]:
                raise ValueError(f"{path}.on_faces must name two distinct surfaces")
            conflict = {
                "endpoints_mm",
                "point_mm",
                "center_mm",
                "radius_mm",
                "axis",
                "full_circle",
                "on_face",
            } & value.keys()
            if conflict:
                raise ValueError(
                    f"{path}.on_faces names the shared edge of two faces and cannot also carry "
                    f"{sorted(conflict)}"
                )
            normalized["on_faces"] = [
                {"kind": "surface", "id": faces[0]["id"]},
                {"kind": "surface", "id": faces[1]["id"]},
            ]
            if "length_range_mm" in value:
                span = value["length_range_mm"]
                if (
                    not isinstance(span, (list, tuple))
                    or len(span) != 2
                    or any(
                        isinstance(item, bool) or type(item) not in (int, float) for item in span
                    )
                ):
                    raise ValueError(f"{path}.length_range_mm requires [min_mm, max_mm]")
                low, high = float(span[0]), float(span[1])
                if not math.isfinite(low) or not math.isfinite(high) or low < 0 or high < low:
                    raise ValueError(
                        f"{path}.length_range_mm requires 0 <= min <= max and finite values"
                    )
                normalized["length_range_mm"] = [low, high]
            if "expected_count" in value:
                expected = value["expected_count"]
                if isinstance(expected, bool) or type(expected) is not int or expected <= 0:
                    raise ValueError(f"{path}.expected_count must be a positive integer")
                normalized["expected_count"] = expected
            return normalized
        if "length_range_mm" in value or "expected_count" in value:
            raise ValueError(
                f"{path}.length_range_mm/expected_count only accompany on_faces (two adjacent "
                "surfaces whose shared edge is the anchor)"
            )
        circular_fields = ("center_mm", "radius_mm")
        if any(field in value for field in circular_fields):
            if "endpoints_mm" in value:
                raise ValueError(
                    f"{path}: a circular edge selector (center_mm/radius_mm) cannot also carry "
                    "endpoints_mm; choose one form"
                )
            if "center_mm" not in value or "radius_mm" not in value:
                raise ValueError(
                    f"{path}: a circular edge selector needs both center_mm and radius_mm; a "
                    "single one would match every circle or every edge through a point"
                )
            center = _point(value["center_mm"], f"{path}.center_mm")
            radius = _number(value["radius_mm"], f"{path}.radius_mm")
            if radius <= 0 or radius > MAX_TOLERANCE_MM:
                raise ValueError(
                    f"{path}.radius_mm must be greater than 0 and at most {MAX_TOLERANCE_MM} mm"
                )
            normalized["center_mm"] = center
            normalized["radius_mm"] = radius
            if "axis" in value:
                normalized["axis"] = _unit_vector(value["axis"], f"{path}.axis")
            # A point on the circle narrows a split rim to the piece whose arc
            # actually spans that angle; a centre point is never inferred.
            if "point_mm" in value:
                normalized["point_mm"] = _point(value["point_mm"], f"{path}.point_mm")
            if "full_circle" in value:
                if type(value["full_circle"]) is not bool:
                    raise ValueError(f"{path}.full_circle must be a boolean (true or false)")
                normalized["full_circle"] = value["full_circle"]
            if "circle_policy" in value:
                # FEAT-132: only meaningful with full_circle=true. "strict"
                # (the default) keeps BUG-232's refusal of trimmed circles;
                # "largest_arc" selects the longest remaining arc and reports
                # the interrupted total sweep instead of failing.
                if normalized.get("full_circle") is not True:
                    raise ValueError(
                        f"{path}.circle_policy requires full_circle=true on a circular edge selector"
                    )
                policy = value["circle_policy"]
                if policy not in ("strict", "largest_arc", "all_arcs"):
                    raise ValueError(
                        f"{path}.circle_policy must be 'strict', 'largest_arc', or 'all_arcs'; "
                        f"got {policy!r}"
                    )
                normalized["circle_policy"] = policy
            return normalized
        if "full_circle" in value:
            raise ValueError(
                f"{path}.full_circle only accompanies a circular edge selector with "
                "center_mm and radius_mm"
            )
        if "axis" in value:
            raise ValueError(
                f"{path}.axis only accompanies a circular edge selector with center_mm/radius_mm"
            )
        if "endpoints_mm" in value:
            endpoints = _points(value["endpoints_mm"], f"{path}.endpoints_mm", 2, 2)
            if endpoints[0] == endpoints[1]:
                raise ValueError(f"{path}.endpoints_mm must name two distinct points")
            normalized["endpoints_mm"] = endpoints
            if "point_mm" in value:
                normalized["point_mm"] = _point(value["point_mm"], f"{path}.point_mm")
            return normalized
        if "point_mm" not in value:
            raise ValueError(
                f"{path}: an edge selector needs endpoints_mm (two finite endpoints), point_mm "
                "(one point on the edge), or center_mm/radius_mm for a circular edge"
            )
        normalized["point_mm"] = _point(value["point_mm"], f"{path}.point_mm")
        return normalized

    if "endpoints_mm" in value or "point_mm" in value:
        raise ValueError(
            f"{path}.endpoints_mm/point_mm belong to an edge selector; a surface selector "
            "uses points_mm, center_mm, radius_mm and axis"
        )
    if not any(field in value for field in ("points_mm", "center_mm", "radius_mm", "axis")):
        raise ValueError(
            f"{path}: a surface selector needs at least one of points_mm, center_mm, "
            "radius_mm or axis; a target and tolerance alone would match any face"
        )
    if "points_mm" in value:
        points = _points(value["points_mm"], f"{path}.points_mm", 1, MAX_POINTS)
        normalized["points_mm"] = points
    if "axis" in value:
        normalized["axis"] = _unit_vector(value["axis"], f"{path}.axis")
    if "center_mm" in value:
        if "axis" not in normalized:
            raise ValueError(
                f"{path}.center_mm is measured as the perpendicular distance to the axis "
                "line; it requires axis"
            )
        normalized["center_mm"] = _point(value["center_mm"], f"{path}.center_mm")
    if "radius_mm" in value:
        if "axis" not in normalized:
            raise ValueError(f"{path}.radius_mm identifies a cylinder and requires axis")
        radius = _number(value["radius_mm"], f"{path}.radius_mm")
        if radius <= 0 or radius > MAX_TOLERANCE_MM:
            raise ValueError(
                f"{path}.radius_mm must be greater than 0 and at most {MAX_TOLERANCE_MM} mm"
            )
        normalized["radius_mm"] = radius
    if "coaxial" in value:
        if value["coaxial"] != "any":
            raise ValueError(
                f"{path}.coaxial must be 'any' (the only admitted relaxation); got "
                f"{value['coaxial']!r}"
            )
        if "radius_mm" not in normalized or "axis" not in normalized:
            raise ValueError(
                f"{path}.coaxial='any' requires radius_mm and axis: only coaxial cylinder "
                "pieces are interchangeable for insert/concentric"
            )
        normalized["coaxial"] = "any"
    return normalized


def _reject_coaxial_anchor(selector: Any, where: str) -> None:
    """coaxial='any' is an assembly-constraint relaxation, never a feature anchor."""
    if isinstance(selector, dict) and selector.get("coaxial") is not None:
        raise ValueError(
            f"{where}: coaxial is only valid on a component_constraints insert/concentric "
            "reference; round/chamfer/flange anchors must name one face"
        )


def validate_reference_list(
    references: list[dict[str, Any]], path: str, *, full_round: bool = False
) -> None:
    """Validate the shape of a round/chamfer reference list before dispatch.

    A reference is a wrapper, never a bare selector: the native executor reads
    ``refs.at("edge")`` or ``refs["surfaces"][0..1]``, so a top-level selector, a
    mixed wrapper or a two-face set of the wrong length used to pass admission
    and then fail (or silently drop entries) inside the feature tree. Only the
    structure is checked here; the selector filters are validated as before.

    BUG-267: ``full_round=True`` switches to the single-set full-round shape
    (two edges or three surfaces); the circular/chamfer forms above are refused.
    """
    if full_round:
        _validate_full_round_reference_list(references, path)
        return
    for index, reference in enumerate(references):
        where = f"{path}[{index}]"
        if not isinstance(reference, dict):
            continue
        if is_geometry_selector(reference):
            raise ValueError(
                f"{where} is a bare geometry selector; a {_op_of(path)} reference is a wrapper: "
                'use {"edge": <edge selector>} for one edge, or '
                '{"surfaces": [<surface selector>, <surface selector>]} for a two-face set. '
                "The wrapper is what tells the executor which element to fill."
            )
        if is_edge_filter(reference):
            raise ValueError(
                f"{where} is a bare edge_filter; wrap it in an edge slot: "
                '{"edge": {"kind": "edge_filter", ...}}'
            )
        if is_semantic_edge_selector(reference):
            raise ValueError(
                f"{where} is a bare semantic edge selector ({reference.get('kind')!r}); "
                'wrap it in an edge slot: {"edge": {"kind": ..., ...}}'
            )
        if "edge_filter" in reference and "edge" not in reference:
            raise ValueError(
                f"{where} uses 'edge_filter' as a wrapper key; wrap it inside 'edge' with "
                'kind="edge_filter" instead: {"edge": {"kind": "edge_filter", ...}}'
            )
        has_edge, has_surfaces = "edge" in reference, "surfaces" in reference
        if has_edge and has_surfaces:
            raise ValueError(
                f"{where} carries both 'edge' and 'surfaces'; one reference names either one "
                'edge ({"edge": <edge selector>}) or exactly two faces '
                '({"surfaces": [<first>, <second>]}), never both'
            )
        if not has_edge and not has_surfaces:
            raise ValueError(
                f"{where} names no reference: expected "
                '{"edge": <edge selector>} or {"surfaces": [<first>, <second>]}; '
                f"got the keys {sorted(reference)}"
            )
        if has_surfaces:
            _validate_surface_set(reference["surfaces"], f"{where}.surfaces")
            continue
        _validate_edge_reference(reference["edge"], f"{where}.edge")


def _validate_full_round_reference_list(references: list[dict[str, Any]], path: str) -> None:
    """BUG-267 / FEAT-222: one or more full-round sets (edge pair, edge_filter, or surface triplet)."""
    if not references:
        raise ValueError(
            f"{path} with surface_type='full_round' must contain at least one set; use "
            "[{'edges':[edge1,edge2]}], [{'edges':[edge_filter]}], or "
            "[{'surfaces':[support1,support2,replace_surface]}]"
        )
    for idx, reference in enumerate(references):
        ref_path = f"{path}[{idx}]"
        if not isinstance(reference, dict):
            raise ValueError(f"{ref_path} must be an object, got {type(reference).__name__}")
        if is_geometry_selector(reference):
            raise ValueError(
                f"{ref_path} is a bare geometry selector; a full round needs an explicit set: "
                "{'edges':[edge1,edge2]}, {'edges':[edge_filter]}, or "
                "{'surfaces':[s1,s2,replace_surface]}"
            )
        keys = set(reference)
        if keys == {"edges"}:
            edges = reference["edges"]
            if not isinstance(edges, (list, tuple)) or len(edges) not in (1, 2):
                raise ValueError(
                    f"{ref_path}.edges must contain 2 edge references (the pair a full round "
                    "joins) or 1 edge_filter that resolves to 2 (or 2*k opposing twin) edges"
                )
            if len(edges) == 1 and not (
                is_edge_filter(edges[0]) or is_semantic_edge_selector(edges[0])
            ):
                raise ValueError(
                    f"{ref_path}.edges has 1 entry which is not an edge_filter or semantic edge "
                    "selector; a full round needs either 2 edge references or 1 selector "
                    "resolving to 2 (or 2*k twin) edges"
                )
            for slot, edge in enumerate(edges):
                where = f"{ref_path}.edges[{slot}]"
                _validate_edge_reference(edge, where)
            ids = [
                edge["id"]
                for edge in edges
                if isinstance(edge, dict)
                and edge.get("kind") == "edge"
                and type(edge.get("id")) is int
            ]
            if len(ids) == 2 and ids[0] == ids[1]:
                raise ValueError(
                    f"{ref_path}.edges names edge id {ids[0]} twice; a full round needs the two "
                    "opposite edges"
                )
            continue
        if keys == {"surfaces"}:
            surfaces = reference["surfaces"]
            if not isinstance(surfaces, (list, tuple)) or len(surfaces) != 3:
                raise ValueError(
                    f"{ref_path}.surfaces must contain exactly 3 surfaces: the two supports and the "
                    "surface replaced by the full round (REPLACE_SURFACE)"
                )
            for slot, surface in enumerate(surfaces):
                where = f"{ref_path}.surfaces[{slot}]"
                if is_semantic_ref(surface):
                    normalized = validate_semantic_ref(surface, where)
                    if normalized["target"] != "surface":
                        raise ValueError(
                            f"{where}.target is {normalized['target']!r}; the 'surfaces' slot accepts "
                            "surface selectors only"
                        )
                    continue
                if not is_geometry_selector(surface):
                    continue
                _reject_coaxial_anchor(surface, where)
                normalized = validate_geometry_selector(surface, where)
                if normalized["target"] != "surface":
                    raise ValueError(
                        f"{where}.target is {normalized['target']!r}; the 'surfaces' slot accepts "
                        "surface selectors only"
                    )
            continue
        raise ValueError(
            f"{ref_path} with surface_type='full_round' must be either {{'edges':[edge1,edge2]}}, "
            f"{{'edges':[edge_filter]}}, or {{'surfaces':[s1,s2,replace_surface]}}; got the keys "
            f"{sorted(keys)}"
        )


def _op_of(path: str) -> str:
    return path.split(".", 1)[0] or "feature"


def _validate_edge_reference(edge: Any, where: str) -> None:
    if is_edge_filter(edge):
        validate_edge_filter(edge, where)
        return
    if is_semantic_edge_selector(edge):
        validate_semantic_edge_selector(edge, where)
        return
    if is_semantic_ref(edge):
        normalized = validate_semantic_ref(edge, where)
        if normalized["target"] != "edge":
            raise ValueError(
                f"{where}.target is {normalized['target']!r}; the 'edge' slot of a round/chamfer "
                "reference accepts an edge selector only (use the 'surfaces' slot for faces)"
            )
        return
    if is_geometry_selector(edge):
        _reject_coaxial_anchor(edge, where)
        normalized = validate_geometry_selector(edge, where)
        if normalized["target"] != "edge":
            raise ValueError(
                f"{where}.target is {normalized['target']!r}; the 'edge' slot of a round/chamfer "
                "reference accepts an edge selector only (use the 'surfaces' slot for faces)"
            )
        return
    if edge is None or (isinstance(edge, dict) and not edge):
        raise ValueError(
            f"{where} is empty; name the edge either with an edge selector "
            "({kind:'geometry_selector',target:'edge',...}), an edge filter "
            "({kind:'edge_filter',...}), or an explicit edge reference"
        )


def _validate_surface_set(surfaces: Any, where: str) -> None:
    if not isinstance(surfaces, (list, tuple)):
        raise ValueError(
            f"{where} must be a list of exactly two faces; a round/chamfer set takes "
            "PRO_E_RNDCH_REFERENCE_SURFACE1 and SURFACE2, so one or three entries are refused"
        )
    if len(surfaces) != 2:
        raise ValueError(
            f"{where} must contain exactly 2 faces (got {len(surfaces)}); the two-face set is "
            "the only surface form the executor can fill, and extra entries would be dropped"
        )
    for slot, surface in enumerate(surfaces):
        if is_semantic_ref(surface):
            normalized = validate_semantic_ref(surface, f"{where}[{slot}]")
            if normalized["target"] != "surface":
                raise ValueError(
                    f"{where}[{slot}].target is {normalized['target']!r}; the 'surfaces' slot "
                    "accepts surface selectors only (use the 'edge' slot for an edge)"
                )
            continue
        if not is_geometry_selector(surface):
            continue
        _reject_coaxial_anchor(surface, f"{where}[{slot}]")
        normalized = validate_geometry_selector(surface, f"{where}[{slot}]")
        if normalized["target"] != "surface":
            raise ValueError(
                f"{where}[{slot}].target is {normalized['target']!r}; the 'surfaces' slot accepts "
                "surface selectors only (use the 'edge' slot for an edge)"
            )
