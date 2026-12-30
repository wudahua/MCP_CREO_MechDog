"""FEAT-271 Task 4.2: Specialized semantic edge-chain selectors and Fail-Closed resolver.

Extends the existing ``geometry_selectors`` / reference resolution layer with four
specialized edge-chain selectors so long multi-step surface modeling plans
(``loft -> trim -> merge -> fill -> round``) never need hardcoded integer
``edge_id`` or ``quilt_id`` values:

1. ``open_loop_nearest``      - nearest open boundary loop (or edge) to a 3D point
2. ``shared_interface_edges`` - common interface edge(s) shared by two faces/quilts
3. ``facing_direction_edges`` - edges whose normal/facing direction matches a vector
4. ``bbox_slice_edges``       - edges lying inside a bounding-box slice interval

Design & Fail-Closed guarantees:
* Every selector requires an explicit, positive, finite ``tolerance_mm``.
* Resolution returns a structured audit receipt containing candidate summary,
  resolved concrete geometry IDs, ordered edge chain with direction/winding, and
  disambiguation evidence. Concrete IDs appear only in execution receipts, never
  in plan files.
* Zero matches, ties / un-disambiguated multiple matches, stale revisions,
  model ID mismatches, branching non-manifold loops, or ambiguous tolerance /
  direction parameters are rejected Fail-Closed with structured error codes.
"""

from __future__ import annotations

import math
import re
from typing import Any

OPEN_LOOP_NEAREST_KIND = "open_loop_nearest"
SHARED_INTERFACE_EDGES_KIND = "shared_interface_edges"
FACING_DIRECTION_EDGES_KIND = "facing_direction_edges"
BBOX_SLICE_EDGES_KIND = "bbox_slice_edges"

SEMANTIC_EDGE_SELECTOR_KINDS = (
    OPEN_LOOP_NEAREST_KIND,
    SHARED_INTERFACE_EDGES_KIND,
    FACING_DIRECTION_EDGES_KIND,
    BBOX_SLICE_EDGES_KIND,
)

MAX_TOLERANCE_MM = 1000.0
MAX_ANGLE_TOLERANCE_DEG = 90.0
MAX_CANDIDATE_SUMMARY_IDS = 32
_LABEL_RE = re.compile(r"^[a-z][a-z0-9_]{0,27}$")
_AXIS_INDEX = {"x": 0, "y": 1, "z": 2}

_COMMON_KEYS = frozenset(
    {
        "kind",
        "tolerance_mm",
        "quilt",
        "feature",
        "expected_revision",
        "model_id",
        "hint",
    }
)

_OPEN_LOOP_KEYS = _COMMON_KEYS | frozenset(
    {
        "near_point_mm",
        "max_distance_mm",
        "tie_margin_mm",
        "selection_mode",
        "loop_orientation",
        "orientation_axis",
        "expected_edge_count",
    }
)

_SHARED_INTERFACE_KEYS = _COMMON_KEYS | frozenset(
    {
        "between",
        "expected_count",
        "allow_multiple",
        "length_range_mm",
        "direction_axis",
        "near_point_mm",
        "tie_margin_mm",
    }
)

_FACING_DIRECTION_KEYS = _COMMON_KEYS | frozenset(
    {
        "direction",
        "angle_tolerance_deg",
        "direction_mode",
        "normal_source",
        "open_only",
        "expected_count",
        "allow_multiple",
        "order_axis",
        "near_point_mm",
        "tie_margin_mm",
    }
)

_BBOX_SLICE_KEYS = _COMMON_KEYS | frozenset(
    {
        "axis",
        "range_mm",
        "relative_range",
        "x_range_mm",
        "y_range_mm",
        "z_range_mm",
        "containment_mode",
        "open_only",
        "expected_count",
        "allow_multiple",
        "order_axis",
        "near_point_mm",
        "tie_margin_mm",
    }
)


class SemanticEdgeSelectorError(ValueError):
    """Fail-Closed rejection carrying the structured resolution receipt."""

    def __init__(self, code: str, message: str, receipt: dict[str, Any] | None = None) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.receipt = receipt or {}


def is_semantic_edge_selector(value: Any) -> bool:
    return isinstance(value, dict) and value.get("kind") in SEMANTIC_EDGE_SELECTOR_KINDS


# ---------------------------------------------------------------------------
# Numeric & vector helpers
# ---------------------------------------------------------------------------


def _finite_number(value: Any, path: str) -> float:
    if isinstance(value, bool) or type(value) not in (int, float):
        raise ValueError(f"{path} must be a finite number")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{path} must be finite")
    return num


def _point3(value: Any, path: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{path} must be [x, y, z]")
    return [_finite_number(item, f"{path}[{idx}]") for idx, item in enumerate(value)]


def _nonzero_unit_vector(value: Any, path: str) -> list[float]:
    vec = _point3(value, path)
    norm = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    if norm < 1e-12:
        raise ValueError(f"{path} must be a non-zero 3D vector (ambiguous direction)")
    return [c / norm for c in vec]


def _range_pair(value: Any, path: str, *, require_nonnegative: bool = False) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{path} must be [min, max]")
    lo = _finite_number(value[0], f"{path}[0]")
    hi = _finite_number(value[1], f"{path}[1]")
    if require_nonnegative and lo < 0.0:
        raise ValueError(f"{path}[0] must be >= 0")
    if lo > hi:
        raise ValueError(f"{path} requires min <= max; got [{lo}, {hi}]")
    return [lo, hi]


def _validate_tolerance(value: Any, path: str) -> float:
    if value is None:
        raise ValueError(
            f"{path} is required and must be a finite number in (0, {MAX_TOLERANCE_MM}]"
        )
    tol = _finite_number(value, path)
    if tol <= 0.0 or tol > MAX_TOLERANCE_MM:
        raise ValueError(f"{path} must be > 0 and <= {MAX_TOLERANCE_MM} mm; got {tol!r}")
    return tol


def _validate_positive_int(value: Any, path: str, *, maximum: int = 200) -> int:
    if isinstance(value, bool) or type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f"{path} must be an integer in [1, {maximum}]")
    return value


def _validate_quilt_scope(value: Any, path: str) -> dict[str, Any]:
    """Validate a semantic quilt scope (no hardcoded integer quilt_id)."""
    if not isinstance(value, dict):
        raise ValueError(
            f"{path} must be {{kind:'quilt_feature', label:...}} or "
            "{kind:'quilt_alias', alias:...}"
        )
    kind = value.get("kind")
    if kind == "quilt_feature":
        if set(value) != {"kind", "label"}:
            raise ValueError(f"{path} accepts only kind and label")
        label = value.get("label")
        if not isinstance(label, str) or not _LABEL_RE.fullmatch(label):
            raise ValueError(f"{path}.label must be a valid feature label")
        return {"kind": "quilt_feature", "label": label}
    if kind == "quilt_alias":
        if set(value) != {"kind", "alias"}:
            raise ValueError(f"{path} accepts only kind and alias")
        alias = value.get("alias")
        if not isinstance(alias, str) or not _LABEL_RE.fullmatch(alias):
            raise ValueError(f"{path}.alias must be a valid quilt alias")
        return {"kind": "quilt_alias", "alias": alias}
    if kind == "quilt":
        raise ValueError(
            f"{path}: hardcoded integer {{kind:'quilt', id:N}} is not permitted in a semantic "
            "edge selector; use {kind:'quilt_feature', label:...} or {kind:'quilt_alias', alias:...}"
        )
    raise ValueError(
        f"{path}: unsupported quilt scope kind {kind!r}; use 'quilt_feature' or 'quilt_alias'"
    )


def _validate_interface_party(value: Any, path: str) -> dict[str, Any]:
    """Validate one side of ``shared_interface_edges.between``."""
    if not isinstance(value, dict):
        raise ValueError(
            f"{path} must be a semantic surface/quilt reference "
            "(quilt_feature, quilt_alias, feature, or semantic_ref(target='surface'))"
        )
    kind = value.get("kind")
    if kind in ("quilt_feature", "quilt_alias"):
        return _validate_quilt_scope(value, path)
    if kind == "feature":
        if set(value) != {"kind", "label"}:
            raise ValueError(f"{path} {{kind:'feature'}} accepts only kind and label")
        label = value.get("label")
        if not isinstance(label, str) or not _LABEL_RE.fullmatch(label):
            raise ValueError(f"{path}.label must be a valid feature label")
        return {"kind": "feature", "label": label}
    if kind == "semantic_ref":
        from creo_mechdog.geometry_selectors import validate_semantic_ref

        normalized = validate_semantic_ref(value, path)
        if normalized["target"] != "surface":
            raise ValueError(f"{path}.target must be 'surface' for shared_interface_edges")
        return normalized
    if kind in ("quilt", "surface"):
        raise ValueError(
            f"{path}: hardcoded integer {{kind:{kind!r}, id:N}} is not allowed in "
            "shared_interface_edges.between; use quilt_feature, quilt_alias, feature, or "
            "semantic_ref(target='surface')"
        )
    raise ValueError(
        f"{path}: unsupported interface party kind {kind!r}; use quilt_feature, quilt_alias, "
        "feature, or semantic_ref(target='surface')"
    )


def _validate_common_fields(
    value: dict[str, Any], allowed_keys: frozenset[str], path: str
) -> dict[str, Any]:
    unknown = sorted(set(value) - allowed_keys)
    if unknown:
        raise ValueError(f"{path}: unknown field(s) {unknown}")
    kind = value["kind"]
    normalized: dict[str, Any] = {
        "kind": kind,
        "tolerance_mm": _validate_tolerance(value.get("tolerance_mm"), f"{path}.tolerance_mm"),
    }
    if "quilt" in value and value["quilt"] is not None:
        normalized["quilt"] = _validate_quilt_scope(value["quilt"], f"{path}.quilt")
    if "feature" in value and value["feature"] is not None:
        feat = value["feature"]
        if not isinstance(feat, str) or not _LABEL_RE.fullmatch(feat):
            raise ValueError(
                f"{path}.feature must be a feature label string (no hardcoded integer feature id)"
            )
        normalized["feature"] = feat
    if "expected_revision" in value and value["expected_revision"] is not None:
        rev = value["expected_revision"]
        if isinstance(rev, bool) or type(rev) is not int or rev < 0:
            raise ValueError(f"{path}.expected_revision must be a nonnegative integer")
        normalized["expected_revision"] = rev
    if "model_id" in value and value["model_id"] is not None:
        mid = value["model_id"]
        if not isinstance(mid, str) or not mid.strip():
            raise ValueError(f"{path}.model_id must be a non-empty string")
        normalized["model_id"] = mid.strip()
    if "hint" in value and value["hint"] is not None:
        if not isinstance(value["hint"], str):
            raise ValueError(f"{path}.hint must be a string")
        normalized["hint"] = value["hint"]
    return normalized


# ---------------------------------------------------------------------------
# Public schema validation for the 4 specialized selectors
# ---------------------------------------------------------------------------


def validate_semantic_edge_selector(
    value: Any, path: str = "semantic_edge_selector"
) -> dict[str, Any]:
    """Validate and normalize one of the 4 FEAT-271 Task 4.2 edge-chain selectors."""
    if not isinstance(value, dict):
        raise ValueError(f"{path} must be a dict")
    kind = value.get("kind")
    if kind not in SEMANTIC_EDGE_SELECTOR_KINDS:
        raise ValueError(
            f"{path}.kind must be one of {list(SEMANTIC_EDGE_SELECTOR_KINDS)}; got {kind!r}"
        )

    if kind == OPEN_LOOP_NEAREST_KIND:
        norm = _validate_common_fields(value, _OPEN_LOOP_KEYS, path)
        if "near_point_mm" not in value:
            raise ValueError(f"{path}.near_point_mm is required for open_loop_nearest")
        norm["near_point_mm"] = _point3(value["near_point_mm"], f"{path}.near_point_mm")
        if "max_distance_mm" in value and value["max_distance_mm"] is not None:
            md = _finite_number(value["max_distance_mm"], f"{path}.max_distance_mm")
            if md <= 0.0:
                raise ValueError(f"{path}.max_distance_mm must be > 0")
            norm["max_distance_mm"] = md
        if "tie_margin_mm" in value and value["tie_margin_mm"] is not None:
            norm["tie_margin_mm"] = _validate_tolerance(
                value["tie_margin_mm"], f"{path}.tie_margin_mm"
            )
        mode = value.get("selection_mode", "loop")
        if mode not in ("loop", "edge"):
            raise ValueError(f"{path}.selection_mode must be 'loop' or 'edge'; got {mode!r}")
        norm["selection_mode"] = mode
        orientation = value.get("loop_orientation", "auto")
        if orientation not in ("auto", "ccw", "cw"):
            raise ValueError(
                f"{path}.loop_orientation must be 'auto', 'ccw', or 'cw'; got {orientation!r}"
            )
        norm["loop_orientation"] = orientation
        if "orientation_axis" in value and value["orientation_axis"] is not None:
            norm["orientation_axis"] = _nonzero_unit_vector(
                value["orientation_axis"], f"{path}.orientation_axis"
            )
        elif orientation in ("ccw", "cw"):
            raise ValueError(
                f"{path}.orientation_axis is required when loop_orientation={orientation!r} "
                "(direction would otherwise be ambiguous)"
            )
        if "expected_edge_count" in value and value["expected_edge_count"] is not None:
            norm["expected_edge_count"] = _validate_positive_int(
                value["expected_edge_count"], f"{path}.expected_edge_count"
            )
        return norm

    if kind == SHARED_INTERFACE_EDGES_KIND:
        norm = _validate_common_fields(value, _SHARED_INTERFACE_KEYS, path)
        between = value.get("between")
        if not isinstance(between, (list, tuple)) or len(between) != 2:
            raise ValueError(
                f"{path}.between must contain exactly 2 distinct semantic surface/quilt references"
            )
        party_a = _validate_interface_party(between[0], f"{path}.between[0]")
        party_b = _validate_interface_party(between[1], f"{path}.between[1]")
        if party_a == party_b:
            raise ValueError(f"{path}.between must name two distinct surfaces or quilts")
        norm["between"] = [party_a, party_b]
        if "expected_count" in value and value["expected_count"] is not None:
            norm["expected_count"] = _validate_positive_int(
                value["expected_count"], f"{path}.expected_count"
            )
        allow_multiple = value.get("allow_multiple", False)
        if not isinstance(allow_multiple, bool):
            raise ValueError(f"{path}.allow_multiple must be a boolean")
        norm["allow_multiple"] = allow_multiple
        if "length_range_mm" in value and value["length_range_mm"] is not None:
            norm["length_range_mm"] = _range_pair(
                value["length_range_mm"], f"{path}.length_range_mm", require_nonnegative=True
            )
        if "direction_axis" in value and value["direction_axis"] is not None:
            norm["direction_axis"] = _nonzero_unit_vector(
                value["direction_axis"], f"{path}.direction_axis"
            )
        if "near_point_mm" in value and value["near_point_mm"] is not None:
            norm["near_point_mm"] = _point3(value["near_point_mm"], f"{path}.near_point_mm")
        if "tie_margin_mm" in value and value["tie_margin_mm"] is not None:
            norm["tie_margin_mm"] = _validate_tolerance(
                value["tie_margin_mm"], f"{path}.tie_margin_mm"
            )
        return norm

    if kind == FACING_DIRECTION_EDGES_KIND:
        norm = _validate_common_fields(value, _FACING_DIRECTION_KEYS, path)
        if "direction" not in value:
            raise ValueError(f"{path}.direction is required for facing_direction_edges")
        norm["direction"] = _nonzero_unit_vector(value["direction"], f"{path}.direction")
        if "angle_tolerance_deg" not in value or value["angle_tolerance_deg"] is None:
            raise ValueError(
                f"{path}.angle_tolerance_deg is required and must be in "
                f"(0, {MAX_ANGLE_TOLERANCE_DEG}]"
            )
        ang_tol = _finite_number(value["angle_tolerance_deg"], f"{path}.angle_tolerance_deg")
        if ang_tol <= 0.0 or ang_tol > MAX_ANGLE_TOLERANCE_DEG:
            raise ValueError(
                f"{path}.angle_tolerance_deg must be in (0, {MAX_ANGLE_TOLERANCE_DEG}]; "
                f"got {ang_tol!r}"
            )
        norm["angle_tolerance_deg"] = ang_tol
        dmode = value.get("direction_mode", "directed")
        if dmode not in ("directed", "undirected"):
            raise ValueError(
                f"{path}.direction_mode must be 'directed' or 'undirected'; got {dmode!r}"
            )
        norm["direction_mode"] = dmode
        nsrc = value.get("normal_source", "edge_normal")
        if nsrc not in (
            "edge_normal",
            "any_adjacent_face",
            "all_adjacent_faces",
            "average_adjacent_normal",
        ):
            raise ValueError(
                f"{path}.normal_source must be 'edge_normal', 'any_adjacent_face', "
                f"'all_adjacent_faces', or 'average_adjacent_normal'; got {nsrc!r}"
            )
        norm["normal_source"] = nsrc
        open_only = value.get("open_only", False)
        if not isinstance(open_only, bool):
            raise ValueError(f"{path}.open_only must be a boolean")
        norm["open_only"] = open_only
        if "expected_count" in value and value["expected_count"] is not None:
            norm["expected_count"] = _validate_positive_int(
                value["expected_count"], f"{path}.expected_count"
            )
        allow_multiple = value.get("allow_multiple", False)
        if not isinstance(allow_multiple, bool):
            raise ValueError(f"{path}.allow_multiple must be a boolean")
        norm["allow_multiple"] = allow_multiple
        if "order_axis" in value and value["order_axis"] is not None:
            norm["order_axis"] = _nonzero_unit_vector(value["order_axis"], f"{path}.order_axis")
        if "near_point_mm" in value and value["near_point_mm"] is not None:
            norm["near_point_mm"] = _point3(value["near_point_mm"], f"{path}.near_point_mm")
        if "tie_margin_mm" in value and value["tie_margin_mm"] is not None:
            norm["tie_margin_mm"] = _validate_tolerance(
                value["tie_margin_mm"], f"{path}.tie_margin_mm"
            )
        return norm

    # bbox_slice_edges
    norm = _validate_common_fields(value, _BBOX_SLICE_KEYS, path)
    has_slice = False
    if "axis" in value and value["axis"] is not None:
        axis = value["axis"]
        if axis not in _AXIS_INDEX:
            raise ValueError(f"{path}.axis must be 'x', 'y', or 'z'; got {axis!r}")
        norm["axis"] = axis
        has_abs = "range_mm" in value and value["range_mm"] is not None
        has_rel = "relative_range" in value and value["relative_range"] is not None
        if has_abs == has_rel:
            raise ValueError(
                f"{path}: when axis is specified, provide exactly one of range_mm or relative_range"
            )
        if has_abs:
            norm["range_mm"] = _range_pair(value["range_mm"], f"{path}.range_mm")
        else:
            rel = _range_pair(
                value["relative_range"], f"{path}.relative_range", require_nonnegative=True
            )
            if rel[1] > 1.0:
                raise ValueError(f"{path}.relative_range must lie within [0.0, 1.0]")
            norm["relative_range"] = rel
        has_slice = True
    elif ("range_mm" in value and value["range_mm"] is not None) or (
        "relative_range" in value and value["relative_range"] is not None
    ):
        raise ValueError(f"{path}: range_mm/relative_range requires axis ('x'|'y'|'z')")

    for rkey in ("x_range_mm", "y_range_mm", "z_range_mm"):
        if rkey in value and value[rkey] is not None:
            norm[rkey] = _range_pair(value[rkey], f"{path}.{rkey}")
            has_slice = True

    if not has_slice:
        raise ValueError(
            f"{path}: bbox_slice_edges requires axis+range_mm/relative_range or at least one of "
            "x_range_mm, y_range_mm, z_range_mm"
        )

    cmode = value.get("containment_mode", "endpoints")
    if cmode not in ("endpoints", "midpoint", "bbox_contained"):
        raise ValueError(
            f"{path}.containment_mode must be 'endpoints', 'midpoint', or 'bbox_contained'; "
            f"got {cmode!r}"
        )
    norm["containment_mode"] = cmode
    open_only = value.get("open_only", False)
    if not isinstance(open_only, bool):
        raise ValueError(f"{path}.open_only must be a boolean")
    norm["open_only"] = open_only
    if "expected_count" in value and value["expected_count"] is not None:
        norm["expected_count"] = _validate_positive_int(
            value["expected_count"], f"{path}.expected_count"
        )
    allow_multiple = value.get("allow_multiple", False)
    if not isinstance(allow_multiple, bool):
        raise ValueError(f"{path}.allow_multiple must be a boolean")
    norm["allow_multiple"] = allow_multiple
    if "order_axis" in value and value["order_axis"] is not None:
        norm["order_axis"] = _nonzero_unit_vector(value["order_axis"], f"{path}.order_axis")
    if "near_point_mm" in value and value["near_point_mm"] is not None:
        norm["near_point_mm"] = _point3(value["near_point_mm"], f"{path}.near_point_mm")
    if "tie_margin_mm" in value and value["tie_margin_mm"] is not None:
        norm["tie_margin_mm"] = _validate_tolerance(value["tie_margin_mm"], f"{path}.tie_margin_mm")
    return norm


# ---------------------------------------------------------------------------
# Geometry math helpers for resolution & chain ordering
# ---------------------------------------------------------------------------


def _dot(a: list[float], b: list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _sub(a: list[float], b: list[float]) -> list[float]:
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _norm(v: list[float]) -> float:
    return math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)


def _unit(v: list[float]) -> list[float] | None:
    n = _norm(v)
    if n < 1e-12:
        return None
    return [v[0] / n, v[1] / n, v[2] / n]


def _dist(a: list[float], b: list[float]) -> float:
    return math.dist(a, b)


def _point_to_segment_distance(p: list[float], a: list[float], b: list[float]) -> float:
    ab = _sub(b, a)
    ab_len2 = _dot(ab, ab)
    if ab_len2 <= 1e-24:
        return _dist(p, a)
    t = max(0.0, min(1.0, _dot(_sub(p, a), ab) / ab_len2))
    proj = [a[0] + t * ab[0], a[1] + t * ab[1], a[2] + t * ab[2]]
    return _dist(p, proj)


def _edge_distance_to_point(edge: dict[str, Any], point: list[float]) -> float:
    polyline = edge.get("polyline_mm")
    if isinstance(polyline, list) and len(polyline) >= 2:
        return min(
            _point_to_segment_distance(point, polyline[i], polyline[i + 1])
            for i in range(len(polyline) - 1)
        )
    ends = edge["endpoints_mm"]
    return _point_to_segment_distance(point, ends[0], ends[1])


def _edge_midpoint(edge: dict[str, Any]) -> list[float]:
    mid = edge.get("midpoint_mm")
    if isinstance(mid, list) and len(mid) == 3:
        return [float(c) for c in mid]
    a, b = edge["endpoints_mm"]
    return [(a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5]


def _edge_length(edge: dict[str, Any]) -> float:
    length = edge.get("length_mm")
    if isinstance(length, (int, float)) and not isinstance(length, bool) and length > 0:
        return float(length)
    a, b = edge["endpoints_mm"]
    return _dist(a, b)


def _angle_deg(u: list[float], v: list[float], *, undirected: bool = False) -> float:
    d = _dot(u, v)
    if undirected:
        d = abs(d)
    d = max(-1.0, min(1.0, d))
    return math.degrees(math.acos(d))


# ---------------------------------------------------------------------------
# Snapshot extraction & semantic scope resolution
# ---------------------------------------------------------------------------


def _reject_receipt(
    selector_kind: str,
    code: str,
    message: str,
    *,
    model_id: str | None = None,
    snapshot_revision: int | None = None,
    expected_revision: int | None = None,
    candidate_summary: dict[str, Any] | None = None,
    disambiguation: dict[str, Any] | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "ok": False,
        "status": "rejected",
        "selector_kind": selector_kind,
        "model_id": model_id,
        "snapshot_revision": snapshot_revision,
        "expected_revision": expected_revision,
        "candidate_summary": candidate_summary
        or {
            "total_edges_inspected": 0,
            "scoped_candidates": 0,
            "matched_count": 0,
            "candidate_edge_ids": [],
        },
        "resolved_edge_ids": [],
        "resolved_edges": [],
        "chain_direction": None,
        "disambiguation": disambiguation or {"rule": "fail_closed"},
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        },
    }


def _normalize_snapshot_edges(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract normalized edge records from snapshot ``edges`` and/or ``open_edge_records``.

    Supports both synthetic/unit snapshots (``edge_id``, ``adjacent_surface_ids``)
    and real Creo native ``inspection`` payloads (``id``, ``adjacent_surfaces``,
    ``edge_near_polylines``).
    """
    near_polylines = snapshot.get("edge_near_polylines")
    if not isinstance(near_polylines, dict):
        near_polylines = {}
    length_unit = snapshot.get("length_unit")
    poly_scale = 1.0
    if isinstance(length_unit, dict):
        raw_scale = length_unit.get("scale_to_mm")
        if type(raw_scale) in (int, float) and math.isfinite(raw_scale) and raw_scale > 0:
            poly_scale = float(raw_scale)

    by_id: dict[int, dict[str, Any]] = {}
    for source_key, default_open in (("edges", None), ("open_edge_records", True)):
        raw_list = snapshot.get(source_key)
        if not isinstance(raw_list, list):
            continue
        for row in raw_list:
            if not isinstance(row, dict):
                continue
            eid = row.get("edge_id") if "edge_id" in row else row.get("id")
            if isinstance(eid, bool) or type(eid) is not int or eid < 0:
                continue
            ends = row.get("endpoints_mm")
            if (
                not isinstance(ends, list)
                or len(ends) != 2
                or any(
                    not isinstance(pt, list)
                    or len(pt) != 3
                    or any(
                        isinstance(c, bool) or type(c) not in (int, float) or not math.isfinite(c)
                        for c in pt
                    )
                    for pt in ends
                )
            ):
                continue
            existing = by_id.get(eid)
            merged = dict(existing) if existing else {}
            merged.update(row)
            merged["edge_id"] = eid
            merged["endpoints_mm"] = [[float(c) for c in ends[0]], [float(c) for c in ends[1]]]
            # Normalize native Creo `adjacent_surfaces` into `adjacent_surface_ids`.
            if "adjacent_surface_ids" not in merged and isinstance(
                merged.get("adjacent_surfaces"), list
            ):
                merged["adjacent_surface_ids"] = [
                    sid
                    for sid in merged["adjacent_surfaces"]
                    if type(sid) is int and not isinstance(sid, bool) and sid >= 0
                ]
            # Attach native `edge_near_polylines` if present and polyline_mm not already set.
            if "polyline_mm" not in merged:
                raw_poly = near_polylines.get(str(eid))
                if isinstance(raw_poly, list) and len(raw_poly) >= 2:
                    scaled_poly = []
                    valid_poly = True
                    for pt in raw_poly:
                        if (
                            isinstance(pt, list)
                            and len(pt) == 3
                            and all(
                                type(c) in (int, float)
                                and not isinstance(c, bool)
                                and math.isfinite(c)
                                for c in pt
                            )
                        ):
                            scaled_poly.append([float(c) * poly_scale for c in pt])
                        else:
                            valid_poly = False
                            break
                    if valid_poly:
                        merged["polyline_mm"] = scaled_poly
            if default_open is True:
                merged["is_open_boundary"] = True
            elif "is_open_boundary" not in merged:
                adj = merged.get("adjacent_surface_ids")
                if isinstance(adj, list) and len(adj) == 1:
                    merged["is_open_boundary"] = True
                elif isinstance(adj, list) and len(adj) >= 2:
                    merged["is_open_boundary"] = False
            by_id[eid] = merged
    return [by_id[eid] for eid in sorted(by_id)]


def _resolve_quilt_scope_ids(
    scope: dict[str, Any], snapshot: dict[str, Any]
) -> tuple[set[int], set[int], str | None]:
    """Resolve a semantic quilt scope to (quilt_ids, surface_ids, error_message)."""
    kind = scope["kind"]
    quilt_ids: set[int] = set()
    surface_ids: set[int] = set()

    if kind == "quilt_alias":
        alias = scope["alias"]
        aliases = snapshot.get("quilt_aliases") or {}
        entry = aliases.get(alias) if isinstance(aliases, dict) else None
        if not isinstance(entry, dict):
            return set(), set(), f"quilt_alias {alias!r} not found in snapshot"
        status = entry.get("status", "active")
        if status != "active":
            return set(), set(), f"quilt_alias {alias!r} is not active (status={status!r})"
        qid = entry.get("quilt_id")
        if type(qid) is int and qid >= 0:
            quilt_ids.add(qid)
        else:
            return set(), set(), f"quilt_alias {alias!r} carries no concrete quilt_id"
    elif kind == "quilt_feature":
        label = scope["label"]
        label_lower = label.lower()
        alias_fid: int | None = None
        aliases = snapshot.get("aliases")
        if isinstance(aliases, dict):
            alias_entry = aliases.get(label)
            if isinstance(alias_entry, dict) and type(alias_entry.get("feature_id")) is int:
                alias_fid = alias_entry["feature_id"]
        for q in snapshot.get("quilts") or []:
            if not isinstance(q, dict):
                continue
            fnames = [str(n).lower() for n in (q.get("feature_names") or []) if isinstance(n, str)]
            fids = [fid for fid in (q.get("feature_ids") or []) if type(fid) is int]
            qname = str(q.get("name") or "").lower()
            if (
                q.get("feature_label") == label
                or q.get("label") == label
                or qname == label_lower
                or label_lower in fnames
                or (alias_fid is not None and alias_fid in fids)
            ):
                qid = q.get("quilt_id") if "quilt_id" in q else q.get("id")
                if type(qid) is int and qid >= 0:
                    quilt_ids.add(qid)
                for sid in q.get("surface_ids") or []:
                    if type(sid) is int and sid >= 0:
                        surface_ids.add(sid)
        for feat in snapshot.get("features") or []:
            if not isinstance(feat, dict):
                continue
            fname = str(feat.get("name") or "").lower()
            if (
                feat.get("label") == label
                or fname == label_lower
                or (alias_fid is not None and feat.get("id") == alias_fid)
            ):
                qid = feat.get("quilt_id")
                if type(qid) is int and qid >= 0:
                    quilt_ids.add(qid)
                for sid in feat.get("surface_ids") or []:
                    if type(sid) is int and sid >= 0:
                        surface_ids.add(sid)
                for gitem in feat.get("geometry_items") or []:
                    if not isinstance(gitem, dict):
                        continue
                    gid = gitem.get("id")
                    gtype = str(gitem.get("type_name") or gitem.get("type") or "").lower()
                    if type(gid) is int and gid >= 0:
                        if "quilt" in gtype:
                            quilt_ids.add(gid)
                        elif "surface" in gtype or not gtype:
                            surface_ids.add(gid)
        if not quilt_ids and not surface_ids:
            return set(), set(), f"quilt_feature {label!r} not found in snapshot"

    # Expand quilt_ids -> member surface_ids from snapshot quilts/surfaces
    for q in snapshot.get("quilts") or []:
        if not isinstance(q, dict):
            continue
        qid = q.get("quilt_id") if "quilt_id" in q else q.get("id")
        if qid in quilt_ids:
            for sid in q.get("surface_ids") or []:
                if type(sid) is int and sid >= 0:
                    surface_ids.add(sid)
    for surf in snapshot.get("surfaces") or []:
        if not isinstance(surf, dict):
            continue
        sid = surf.get("surface_id") if "surface_id" in surf else surf.get("id")
        if surf.get("quilt_id") in quilt_ids and type(sid) is int and sid >= 0:
            surface_ids.add(sid)

    return quilt_ids, surface_ids, None


def _resolve_feature_surface_ids(
    label: str, snapshot: dict[str, Any]
) -> tuple[set[int], set[int], str | None]:
    quilt_ids, surface_ids, _ = _resolve_quilt_scope_ids(
        {"kind": "quilt_feature", "label": label}, snapshot
    )
    for surf in snapshot.get("surfaces") or []:
        if not isinstance(surf, dict):
            continue
        if surf.get("feature_label") == label:
            sid = surf.get("surface_id") if "surface_id" in surf else surf.get("id")
            if type(sid) is int and sid >= 0:
                surface_ids.add(sid)
    if not quilt_ids and not surface_ids:
        return set(), set(), f"feature {label!r} not found in snapshot"
    return quilt_ids, surface_ids, None


def _surface_matches_semantic_ref(surf: dict[str, Any], ref: dict[str, Any]) -> bool:
    tol = ref.get("tolerance_mm", 0.05)
    if "feature" in ref and surf.get("feature_label") != ref["feature"]:
        return False
    if "normal" in ref:
        raw_n = surf.get("normal")
        if not isinstance(raw_n, list) or len(raw_n) != 3:
            return False
        sn = _unit([float(c) for c in raw_n])
        if sn is None:
            return False
        undirected = ref.get("normal_mode", "directed") == "undirected"
        ang_tol = ref.get("normal_tolerance_deg", 0.5)
        if _angle_deg(sn, ref["normal"], undirected=undirected) > ang_tol:
            return False
    if "area_range_mm2" in ref:
        area = surf.get("area_mm2")
        if not isinstance(area, (int, float)) or isinstance(area, bool):
            return False
        lo, hi = ref["area_range_mm2"]
        if not (lo - tol <= float(area) <= hi + tol):
            return False
    if "bbox_mm" in ref:
        sb = surf.get("bbox_mm") or surf.get("bbox")
        if isinstance(sb, dict) and "min" in sb and "max" in sb:
            smin, smax = sb["min"], sb["max"]
        elif isinstance(sb, list) and len(sb) == 2:
            smin, smax = sb[0], sb[1]
        else:
            return False
        rmin, rmax = ref["bbox_mm"]["min"], ref["bbox_mm"]["max"]
        mode = ref.get("bbox_mode", "contains")
        for i in range(3):
            if mode == "match":
                if abs(float(smin[i]) - rmin[i]) > tol or abs(float(smax[i]) - rmax[i]) > tol:
                    return False
            else:
                if float(smin[i]) < rmin[i] - tol or float(smax[i]) > rmax[i] + tol:
                    return False
    return True


def _resolve_interface_party_ids(
    party: dict[str, Any], snapshot: dict[str, Any]
) -> tuple[set[int], set[int], str | None]:
    kind = party["kind"]
    if kind in ("quilt_feature", "quilt_alias"):
        return _resolve_quilt_scope_ids(party, snapshot)
    if kind == "feature":
        return _resolve_feature_surface_ids(party["label"], snapshot)
    if kind == "semantic_ref":
        matched_sids: set[int] = set()
        for surf in snapshot.get("surfaces") or []:
            if not isinstance(surf, dict):
                continue
            sid = surf.get("surface_id") if "surface_id" in surf else surf.get("id")
            if type(sid) is not int or sid < 0:
                continue
            if _surface_matches_semantic_ref(surf, party):
                matched_sids.add(sid)
        if not matched_sids:
            return set(), set(), "semantic_ref(target='surface') matched zero surfaces in snapshot"
        # A surface semantic_ref targets those exact surfaces, never the whole owning quilt.
        return set(), matched_sids, None
    return set(), set(), f"unsupported party kind {kind!r}"


def _filter_edges_by_scope(
    edges: list[dict[str, Any]],
    selector: dict[str, Any],
    snapshot: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None]:
    scoped = list(edges)
    if "quilt" in selector:
        qids, sids, err = _resolve_quilt_scope_ids(selector["quilt"], snapshot)
        if err:
            return [], err
        filtered: list[dict[str, Any]] = []
        for e in scoped:
            e_qid = e.get("quilt_id")
            e_qids = set(e.get("adjacent_quilt_ids") or [])
            if type(e_qid) is int:
                e_qids.add(e_qid)
            e_sids = set(e.get("adjacent_surface_ids") or [])
            if type(e.get("surface_id")) is int:
                e_sids.add(e["surface_id"])
            if (e_qids & qids) or (e_sids & sids):
                filtered.append(e)
        scoped = filtered
    if "feature" in selector:
        label = selector["feature"]
        qids, sids, err = _resolve_feature_surface_ids(label, snapshot)
        filtered = []
        for e in scoped:
            if e.get("feature_label") == label:
                filtered.append(e)
                continue
            e_qid = e.get("quilt_id")
            e_sids = set(e.get("adjacent_surface_ids") or [])
            if type(e.get("surface_id")) is int:
                e_sids.add(e["surface_id"])
            if (type(e_qid) is int and e_qid in qids) or (e_sids & sids):
                filtered.append(e)
        if not filtered and err:
            return [], err
        scoped = filtered
    return scoped, None


# ---------------------------------------------------------------------------
# Edge-chain stitching and deterministic direction/winding orientation
# ---------------------------------------------------------------------------


def _stitch_connected_chains(
    edges: list[dict[str, Any]], tolerance_mm: float
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Group edges into ordered connected chains/loops within ``tolerance_mm``.

    Detects non-manifold vertex branching (degree > 2 at any junction) and
    returns a structured error dict so callers Fail-Closed instead of guessing
    a branch.
    """
    if not edges:
        return [], None

    n = len(edges)
    # Build adjacency by matching endpoints within tolerance_mm.
    # For each edge i and side s in (0, 1), collect matching (j, t).
    endpoint_partners: dict[tuple[int, int], list[tuple[int, int]]] = {
        (i, s): [] for i in range(n) for s in (0, 1)
    }
    for i in range(n):
        ei = edges[i]["endpoints_mm"]
        for j in range(i + 1, n):
            ej = edges[j]["endpoints_mm"]
            for si in (0, 1):
                for sj in (0, 1):
                    if _dist(ei[si], ej[sj]) <= tolerance_mm:
                        endpoint_partners[(i, si)].append((j, sj))
                        endpoint_partners[(j, sj)].append((i, si))

    # Branch check: any endpoint touching >= 2 distinct other edge endpoints is a branch.
    for (i, si), partners in endpoint_partners.items():
        if len(partners) > 1:
            return [], {
                "code": "TOPOLOGY_BRANCH_AMBIGUOUS",
                "message": (
                    f"Edge {edges[i]['edge_id']} endpoint[{si}] meets {len(partners)} "
                    f"other edges within tolerance {tolerance_mm} mm; non-manifold branch"
                ),
                "details": {
                    "edge_id": edges[i]["edge_id"],
                    "partner_edge_ids": [edges[j]["edge_id"] for j, _ in partners],
                },
            }

    # Build connected components via BFS
    visited = [False] * n
    chains: list[dict[str, Any]] = []
    for start_idx in range(n):
        if visited[start_idx]:
            continue
        comp: list[int] = []
        queue = [start_idx]
        visited[start_idx] = True
        while queue:
            cur = queue.pop(0)
            comp.append(cur)
            for s in (0, 1):
                for nxt, _ in endpoint_partners[(cur, s)]:
                    if not visited[nxt]:
                        visited[nxt] = True
                        queue.append(nxt)

        # Find open ends (sides with no partner)
        open_ends = [(i, s) for i in comp for s in (0, 1) if not endpoint_partners[(i, s)]]
        if len(open_ends) > 2:
            return [], {
                "code": "TOPOLOGY_BRANCH_AMBIGUOUS",
                "message": (
                    f"Component with edges {[edges[i]['edge_id'] for i in comp]} has "
                    f"{len(open_ends)} open ends; cannot form a single chain"
                ),
                "details": {"edge_ids": [edges[i]["edge_id"] for i in comp]},
            }

        is_closed = len(open_ends) == 0
        if is_closed:
            # Deterministic start: smallest edge_id, forward direction (side 0 -> side 1)
            first_i = min(comp, key=lambda idx: edges[idx]["edge_id"])
            first_entry_side = 0
        else:
            # Deterministic start: open end with smallest (edge_id, side)
            first_i, first_entry_side = min(
                open_ends, key=lambda pair: (edges[pair[0]]["edge_id"], pair[1])
            )

        ordered: list[tuple[int, bool]] = []
        used_in_walk: set[int] = set()
        cur_i = first_i
        entry_side = first_entry_side
        while cur_i not in used_in_walk:
            used_in_walk.add(cur_i)
            reversed_flag = entry_side == 1
            ordered.append((cur_i, reversed_flag))
            exit_side = 1 - entry_side
            partners = endpoint_partners[(cur_i, exit_side)]
            if not partners:
                break
            nxt_i, nxt_entry_side = partners[0]
            if nxt_i == first_i and is_closed:
                break
            cur_i, entry_side = nxt_i, nxt_entry_side

        if len(ordered) != len(comp):
            return [], {
                "code": "TOPOLOGY_BRANCH_AMBIGUOUS",
                "message": "Edge component could not be traversed as a single contiguous chain",
                "details": {"edge_ids": [edges[i]["edge_id"] for i in comp]},
            }

        chains.append(
            {
                "closed_loop": is_closed,
                "members": [(edges[idx], rev) for idx, rev in ordered],
            }
        )

    return chains, None


def _signed_loop_area_along_axis(
    members: list[tuple[dict[str, Any], bool]], axis: list[float]
) -> float:
    """Compute twice the signed projected polygon area along ``axis`` (positive = CCW)."""
    pts: list[list[float]] = []
    for edge, rev in members:
        ends = edge["endpoints_mm"]
        pts.append(ends[1] if rev else ends[0])
    if len(pts) < 3:
        return 0.0
    origin = pts[0]
    total = [0.0, 0.0, 0.0]
    for i in range(1, len(pts) - 1):
        c = _cross(_sub(pts[i], origin), _sub(pts[i + 1], origin))
        total[0] += c[0]
        total[1] += c[1]
        total[2] += c[2]
    return _dot(total, axis)


def _reverse_members(
    members: list[tuple[dict[str, Any], bool]],
) -> list[tuple[dict[str, Any], bool]]:
    return [(edge, not rev) for edge, rev in reversed(members)]


def _format_resolved_edges(
    members: list[tuple[dict[str, Any], bool]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for edge, rev in members:
        a, b = edge["endpoints_mm"]
        start, end = (b, a) if rev else (a, b)
        tangent = _unit(_sub(end, start))
        item: dict[str, Any] = {
            "edge_id": edge["edge_id"],
            "quilt_id": edge.get("quilt_id"),
            "surface_id": edge.get("surface_id"),
            "adjacent_surface_ids": edge.get("adjacent_surface_ids"),
            "reversed": rev,
            "start_mm": start,
            "end_mm": end,
            "tangent": tangent,
            "length_mm": _edge_length(edge),
        }
        out.append(item)
    return out


def _build_chain_direction(
    members: list[tuple[dict[str, Any], bool]],
    *,
    closed_loop: bool,
    direction_basis: str,
    winding: str | None = None,
    ordered: bool = True,
) -> dict[str, Any]:
    first_edge, first_rev = members[0]
    last_edge, last_rev = members[-1]
    start_mm = first_edge["endpoints_mm"][1 if first_rev else 0]
    end_mm = last_edge["endpoints_mm"][0 if last_rev else 1]
    overall_vec = _unit(_sub(end_mm, start_mm)) if not closed_loop else None
    return {
        "ordered": ordered,
        "closed_loop": closed_loop,
        "direction_basis": direction_basis,
        "start_mm": start_mm,
        "end_mm": end_mm,
        "overall_vector": overall_vec,
        "winding": winding,
    }


def _orient_members_by_axis(
    members: list[tuple[dict[str, Any], bool]], axis: list[float], *, closed_loop: bool
) -> tuple[list[tuple[dict[str, Any], bool]], str | None]:
    """Orient an open chain so overall vector aligns with ``+axis``; reject orthogonal."""
    if closed_loop:
        return members, None
    first_edge, first_rev = members[0]
    last_edge, last_rev = members[-1]
    start_mm = first_edge["endpoints_mm"][1 if first_rev else 0]
    end_mm = last_edge["endpoints_mm"][0 if last_rev else 1]
    overall = _unit(_sub(end_mm, start_mm))
    if overall is None:
        return members, "chain start and end coincide; cannot orient along axis"
    proj = _dot(overall, axis)
    if abs(proj) < 1e-6:
        return members, (
            "chain direction is perpendicular to the requested direction_axis/order_axis "
            "(projection ≈ 0); direction is ambiguous"
        )
    if proj < 0.0:
        return _reverse_members(members), None
    return members, None


# ---------------------------------------------------------------------------
# Per-selector resolvers
# ---------------------------------------------------------------------------


def _resolve_open_loop_nearest(
    selector: dict[str, Any],
    scoped_edges: list[dict[str, Any]],
    total_edges: int,
    model_id: str | None,
    snapshot_revision: int | None,
    expected_revision: int | None,
) -> dict[str, Any]:
    tol = selector["tolerance_mm"]
    near_pt = selector["near_point_mm"]
    tie_margin = selector.get("tie_margin_mm", tol)
    max_dist = selector.get("max_distance_mm")
    mode = selector["selection_mode"]

    open_edges = [e for e in scoped_edges if e.get("is_open_boundary") is True]
    summary: dict[str, Any] = {
        "total_edges_inspected": total_edges,
        "scoped_candidates": len(scoped_edges),
        "open_boundary_candidates": len(open_edges),
        "matched_count": 0,
        "candidate_edge_ids": [e["edge_id"] for e in open_edges[:MAX_CANDIDATE_SUMMARY_IDS]],
    }
    if not open_edges:
        return _reject_receipt(
            OPEN_LOOP_NEAREST_KIND,
            "ZERO_MATCH",
            "No open boundary edges found in the requested scope",
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
            candidate_summary=summary,
        )

    if mode == "edge":
        scored_edges = sorted(
            ((_edge_distance_to_point(e, near_pt), e["edge_id"], e) for e in open_edges),
            key=lambda item: (item[0], item[1]),
        )
        if max_dist is not None:
            scored_edges = [item for item in scored_edges if item[0] <= max_dist]
        if not scored_edges:
            return _reject_receipt(
                OPEN_LOOP_NEAREST_KIND,
                "ZERO_MATCH",
                f"No open boundary edge within max_distance_mm={max_dist}",
                model_id=model_id,
                snapshot_revision=snapshot_revision,
                expected_revision=expected_revision,
                candidate_summary=summary,
            )
        best_dist, _, best_edge = scored_edges[0]
        runner_up = scored_edges[1][0] if len(scored_edges) > 1 else None
        if runner_up is not None and (runner_up - best_dist) <= tie_margin:
            return _reject_receipt(
                OPEN_LOOP_NEAREST_KIND,
                "AMBIGUOUS_TIE",
                (
                    f"Nearest open edge tie: edge {best_edge['edge_id']} ({best_dist:.6f} mm) vs "
                    f"edge {scored_edges[1][1]} ({runner_up:.6f} mm), margin "
                    f"{runner_up - best_dist:.6f} mm <= tie_margin_mm={tie_margin}"
                ),
                model_id=model_id,
                snapshot_revision=snapshot_revision,
                expected_revision=expected_revision,
                candidate_summary=summary,
                details={
                    "best_edge_id": best_edge["edge_id"],
                    "runner_up_edge_id": scored_edges[1][1],
                    "best_distance_mm": best_dist,
                    "runner_up_distance_mm": runner_up,
                    "tie_margin_mm": tie_margin,
                },
            )
        members = [(best_edge, False)]
        summary["matched_count"] = 1
        return {
            "ok": True,
            "status": "resolved",
            "selector_kind": OPEN_LOOP_NEAREST_KIND,
            "model_id": model_id,
            "snapshot_revision": snapshot_revision,
            "expected_revision": expected_revision,
            "candidate_summary": summary,
            "resolved_edge_ids": [best_edge["edge_id"]],
            "resolved_edges": _format_resolved_edges(members),
            "chain_direction": _build_chain_direction(
                members, closed_loop=False, direction_basis="stored_edge_direction"
            ),
            "disambiguation": {
                "rule": "nearest_open_edge",
                "nearest_distance_mm": best_dist,
                "runner_up_distance_mm": runner_up,
                "distance_margin_mm": (runner_up - best_dist) if runner_up is not None else None,
                "tie_margin_mm": tie_margin,
            },
            "error": None,
        }

    # mode == "loop"
    chains, branch_err = _stitch_connected_chains(open_edges, tol)
    if branch_err is not None:
        return _reject_receipt(
            OPEN_LOOP_NEAREST_KIND,
            branch_err["code"],
            branch_err["message"],
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
            candidate_summary=summary,
            details=branch_err.get("details"),
        )
    summary["loops_found"] = len(chains)

    scored_loops: list[tuple[float, int, dict[str, Any]]] = []
    for loop_idx, chain in enumerate(chains):
        min_d = min(_edge_distance_to_point(edge, near_pt) for edge, _ in chain["members"])
        if max_dist is None or min_d <= max_dist:
            scored_loops.append((min_d, loop_idx, chain))
    scored_loops.sort(key=lambda item: (item[0], item[1]))

    if not scored_loops:
        return _reject_receipt(
            OPEN_LOOP_NEAREST_KIND,
            "ZERO_MATCH",
            f"No open boundary loop within max_distance_mm={max_dist}",
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
            candidate_summary=summary,
        )

    best_dist, _, best_chain = scored_loops[0]
    runner_up = scored_loops[1][0] if len(scored_loops) > 1 else None
    if runner_up is not None and (runner_up - best_dist) <= tie_margin:
        return _reject_receipt(
            OPEN_LOOP_NEAREST_KIND,
            "AMBIGUOUS_TIE",
            (
                f"Nearest open loop tie: distance {best_dist:.6f} mm vs {runner_up:.6f} mm, "
                f"margin {runner_up - best_dist:.6f} mm <= tie_margin_mm={tie_margin}"
            ),
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
            candidate_summary=summary,
            details={
                "best_loop_edge_ids": [e["edge_id"] for e, _ in best_chain["members"]],
                "runner_up_loop_edge_ids": [e["edge_id"] for e, _ in scored_loops[1][2]["members"]],
                "best_distance_mm": best_dist,
                "runner_up_distance_mm": runner_up,
                "tie_margin_mm": tie_margin,
            },
        )

    members = best_chain["members"]
    exp_cnt = selector.get("expected_edge_count")
    if exp_cnt is not None and len(members) != exp_cnt:
        return _reject_receipt(
            OPEN_LOOP_NEAREST_KIND,
            "COUNT_MISMATCH",
            f"Selected open loop has {len(members)} edge(s), expected {exp_cnt}",
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
            candidate_summary=summary,
            details={"matched_count": len(members), "expected_edge_count": exp_cnt},
        )

    winding: str | None = None
    direction_basis = "deterministic_loop_walk"
    orient_req = selector["loop_orientation"]
    orient_axis = selector.get("orientation_axis")
    if orient_axis is not None and best_chain["closed_loop"]:
        signed = _signed_loop_area_along_axis(members, orient_axis)
        if abs(signed) <= 1e-9:
            if orient_req in ("ccw", "cw"):
                return _reject_receipt(
                    OPEN_LOOP_NEAREST_KIND,
                    "AMBIGUOUS_DIRECTION",
                    (
                        "Selected loop has zero projected area along orientation_axis; "
                        f"cannot enforce loop_orientation={orient_req!r}"
                    ),
                    model_id=model_id,
                    snapshot_revision=snapshot_revision,
                    expected_revision=expected_revision,
                    candidate_summary=summary,
                )
        else:
            current_winding = "ccw" if signed > 0.0 else "cw"
            if orient_req in ("ccw", "cw") and current_winding != orient_req:
                members = _reverse_members(members)
                winding = orient_req
                direction_basis = f"oriented_{orient_req}_about_axis"
            else:
                winding = current_winding
                direction_basis = f"measured_{current_winding}_about_axis"

    summary["matched_count"] = len(members)
    return {
        "ok": True,
        "status": "resolved",
        "selector_kind": OPEN_LOOP_NEAREST_KIND,
        "model_id": model_id,
        "snapshot_revision": snapshot_revision,
        "expected_revision": expected_revision,
        "candidate_summary": summary,
        "resolved_edge_ids": [e["edge_id"] for e, _ in members],
        "resolved_edges": _format_resolved_edges(members),
        "chain_direction": _build_chain_direction(
            members,
            closed_loop=best_chain["closed_loop"],
            direction_basis=direction_basis,
            winding=winding,
        ),
        "disambiguation": {
            "rule": "nearest_open_loop",
            "loops_evaluated": len(chains),
            "nearest_distance_mm": best_dist,
            "runner_up_distance_mm": runner_up,
            "distance_margin_mm": (runner_up - best_dist) if runner_up is not None else None,
            "tie_margin_mm": tie_margin,
        },
        "error": None,
    }


def _finalize_edge_set(
    selector_kind: str,
    selector: dict[str, Any],
    matched: list[dict[str, Any]],
    summary: dict[str, Any],
    disambiguation_extra: dict[str, Any],
    *,
    model_id: str | None,
    snapshot_revision: int | None,
    expected_revision: int | None,
    axis_key: str = "order_axis",
) -> dict[str, Any]:
    """Apply near_point / expected_count / allow_multiple / chain-order checks Fail-Closed."""
    tol = selector["tolerance_mm"]
    if not matched:
        return _reject_receipt(
            selector_kind,
            "ZERO_MATCH",
            f"{selector_kind} matched zero edges",
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
            candidate_summary=summary,
        )

    # Optional near_point_mm disambiguation when multiple edges/chains exist
    near_pt = selector.get("near_point_mm")
    tie_margin = selector.get("tie_margin_mm", tol)
    selected = list(matched)
    disamb = dict(disambiguation_extra)

    if near_pt is not None and len(selected) > 1:
        chains, branch_err = _stitch_connected_chains(selected, tol)
        if branch_err is None and len(chains) > 1:
            scored = sorted(
                (
                    min(_edge_distance_to_point(e, near_pt) for e, _ in c["members"]),
                    idx,
                    c,
                )
                for idx, c in enumerate(chains)
            )
            best_d, _, best_c = scored[0]
            second_d = scored[1][0]
            if (second_d - best_d) <= tie_margin:
                return _reject_receipt(
                    selector_kind,
                    "AMBIGUOUS_TIE",
                    (
                        f"{selector_kind} near_point_mm tie between candidate chains: "
                        f"{best_d:.6f} mm vs {second_d:.6f} mm (margin <= {tie_margin} mm)"
                    ),
                    model_id=model_id,
                    snapshot_revision=snapshot_revision,
                    expected_revision=expected_revision,
                    candidate_summary=summary,
                )
            selected = [e for e, _ in best_c["members"]]
            disamb.update(
                {
                    "near_point_disambiguated": True,
                    "nearest_distance_mm": best_d,
                    "runner_up_distance_mm": second_d,
                    "distance_margin_mm": second_d - best_d,
                    "tie_margin_mm": tie_margin,
                }
            )
        else:
            scored_e = sorted(
                (_edge_distance_to_point(e, near_pt), e["edge_id"], e) for e in selected
            )
            best_d, _, best_e = scored_e[0]
            second_d = scored_e[1][0]
            if (second_d - best_d) <= tie_margin:
                return _reject_receipt(
                    selector_kind,
                    "AMBIGUOUS_TIE",
                    (
                        f"{selector_kind} near_point_mm tie between edges "
                        f"{best_e['edge_id']} ({best_d:.6f} mm) and "
                        f"{scored_e[1][1]} ({second_d:.6f} mm)"
                    ),
                    model_id=model_id,
                    snapshot_revision=snapshot_revision,
                    expected_revision=expected_revision,
                    candidate_summary=summary,
                )
            selected = [best_e]
            disamb.update(
                {
                    "near_point_disambiguated": True,
                    "nearest_distance_mm": best_d,
                    "runner_up_distance_mm": second_d,
                    "distance_margin_mm": second_d - best_d,
                    "tie_margin_mm": tie_margin,
                }
            )

    exp_cnt = selector.get("expected_count")
    if exp_cnt is not None and len(selected) != exp_cnt:
        return _reject_receipt(
            selector_kind,
            "COUNT_MISMATCH",
            f"{selector_kind} matched {len(selected)} edge(s), expected {exp_cnt}",
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
            candidate_summary={**summary, "matched_count": len(selected)},
            details={
                "matched_edge_ids": [e["edge_id"] for e in selected],
                "expected_count": exp_cnt,
            },
        )

    # Try stitching selected edges into a contiguous chain
    chains, branch_err = _stitch_connected_chains(selected, tol)
    if branch_err is not None:
        if not selector.get("allow_multiple", False) and exp_cnt is None:
            return _reject_receipt(
                selector_kind,
                branch_err["code"],
                branch_err["message"],
                model_id=model_id,
                snapshot_revision=snapshot_revision,
                expected_revision=expected_revision,
                candidate_summary={**summary, "matched_count": len(selected)},
                details=branch_err.get("details"),
            )
        # Explicit allow_multiple or exact expected_count with non-chainable multi-edge set
        chains = []

    if len(selected) > 1:
        is_single_chain = len(chains) == 1
        if not is_single_chain and not selector.get("allow_multiple", False) and exp_cnt is None:
            return _reject_receipt(
                selector_kind,
                "AMBIGUOUS_MULTIPLE_MATCHES",
                (
                    f"{selector_kind} matched {len(selected)} edges across {len(chains)} "
                    "disconnected components without allow_multiple=true, expected_count, "
                    "or near_point_mm disambiguation"
                ),
                model_id=model_id,
                snapshot_revision=snapshot_revision,
                expected_revision=expected_revision,
                candidate_summary={**summary, "matched_count": len(selected)},
                details={"matched_edge_ids": [e["edge_id"] for e in selected]},
            )

    axis = selector.get(axis_key)
    if len(chains) == 1:
        members = chains[0]["members"]
        closed_loop = chains[0]["closed_loop"]
        direction_basis = "contiguous_chain_walk"
        if axis is not None:
            members, orient_err = _orient_members_by_axis(members, axis, closed_loop=closed_loop)
            if orient_err is not None:
                return _reject_receipt(
                    selector_kind,
                    "AMBIGUOUS_DIRECTION",
                    orient_err,
                    model_id=model_id,
                    snapshot_revision=snapshot_revision,
                    expected_revision=expected_revision,
                    candidate_summary={**summary, "matched_count": len(selected)},
                )
            direction_basis = f"oriented_along_{axis_key}"
        ordered_flag = True
    else:
        closed_loop = False
        if axis is not None:
            selected_sorted = sorted(
                selected,
                key=lambda e: (_dot(_edge_midpoint(e), axis), e["edge_id"]),
            )
            members = []
            for e in selected_sorted:
                vec = _unit(_sub(e["endpoints_mm"][1], e["endpoints_mm"][0]))
                rev = vec is not None and _dot(vec, axis) < 0.0
                members.append((e, rev))
            direction_basis = f"sorted_along_{axis_key}"
            ordered_flag = True
        else:
            members = [(e, False) for e in sorted(selected, key=lambda item: item["edge_id"])]
            direction_basis = "sorted_by_edge_id"
            ordered_flag = len(members) == 1

    summary = {**summary, "matched_count": len(members)}
    disamb["chain_continuity_verified"] = len(chains) == 1
    return {
        "ok": True,
        "status": "resolved",
        "selector_kind": selector_kind,
        "model_id": model_id,
        "snapshot_revision": snapshot_revision,
        "expected_revision": expected_revision,
        "candidate_summary": summary,
        "resolved_edge_ids": [e["edge_id"] for e, _ in members],
        "resolved_edges": _format_resolved_edges(members),
        "chain_direction": _build_chain_direction(
            members,
            closed_loop=closed_loop,
            direction_basis=direction_basis,
            ordered=ordered_flag,
        ),
        "disambiguation": disamb,
        "error": None,
    }


def _resolve_shared_interface_edges(
    selector: dict[str, Any],
    scoped_edges: list[dict[str, Any]],
    total_edges: int,
    snapshot: dict[str, Any],
    model_id: str | None,
    snapshot_revision: int | None,
    expected_revision: int | None,
) -> dict[str, Any]:
    party_a, party_b = selector["between"]
    qids_a, sids_a, err_a = _resolve_interface_party_ids(party_a, snapshot)
    if err_a:
        return _reject_receipt(
            SHARED_INTERFACE_EDGES_KIND,
            "ZERO_MATCH",
            f"between[0] unresolved: {err_a}",
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
        )
    qids_b, sids_b, err_b = _resolve_interface_party_ids(party_b, snapshot)
    if err_b:
        return _reject_receipt(
            SHARED_INTERFACE_EDGES_KIND,
            "ZERO_MATCH",
            f"between[1] unresolved: {err_b}",
            model_id=model_id,
            snapshot_revision=snapshot_revision,
            expected_revision=expected_revision,
        )

    matched: list[dict[str, Any]] = []
    len_range = selector.get("length_range_mm")
    tol = selector["tolerance_mm"]
    for edge in scoped_edges:
        e_sids = set(edge.get("adjacent_surface_ids") or [])
        if type(edge.get("surface_id")) is int:
            e_sids.add(edge["surface_id"])
        e_qids = set(edge.get("adjacent_quilt_ids") or [])
        if type(edge.get("quilt_id")) is int:
            e_qids.add(edge["quilt_id"])
        touches_a = bool((e_sids & sids_a) or (e_qids & qids_a))
        touches_b = bool((e_sids & sids_b) or (e_qids & qids_b))
        if not (touches_a and touches_b):
            continue
        if len_range is not None:
            el = _edge_length(edge)
            if not (len_range[0] - tol <= el <= len_range[1] + tol):
                continue
        matched.append(edge)

    summary = {
        "total_edges_inspected": total_edges,
        "scoped_candidates": len(scoped_edges),
        "matched_count": len(matched),
        "candidate_edge_ids": [e["edge_id"] for e in matched[:MAX_CANDIDATE_SUMMARY_IDS]],
        "side_a_surface_ids": sorted(sids_a),
        "side_b_surface_ids": sorted(sids_b),
        "side_a_quilt_ids": sorted(qids_a),
        "side_b_quilt_ids": sorted(qids_b),
    }
    return _finalize_edge_set(
        SHARED_INTERFACE_EDGES_KIND,
        selector,
        matched,
        summary,
        {"rule": "shared_interface_between_two_parties"},
        model_id=model_id,
        snapshot_revision=snapshot_revision,
        expected_revision=expected_revision,
        axis_key="direction_axis",
    )


def _edge_normals_for_source(
    edge: dict[str, Any], source: str, surf_normals: dict[int, list[float]]
) -> list[list[float]]:
    if source == "edge_normal":
        raw = edge.get("normal") or edge.get("facing_normal")
        if isinstance(raw, list) and len(raw) == 3:
            u = _unit([float(c) for c in raw])
            if u is not None:
                return [u]
        return []
    adj_normals: list[list[float]] = []
    if isinstance(edge.get("adjacent_normals"), list):
        for item in edge["adjacent_normals"]:
            if isinstance(item, list) and len(item) == 3:
                u = _unit([float(c) for c in item])
                if u is not None:
                    adj_normals.append(u)
    if not adj_normals:
        sids = list(edge.get("adjacent_surface_ids") or [])
        if type(edge.get("surface_id")) is int and edge["surface_id"] not in sids:
            sids.append(edge["surface_id"])
        for sid in sids:
            if sid in surf_normals:
                adj_normals.append(surf_normals[sid])
    if not adj_normals:
        return []
    if source == "average_adjacent_normal":
        avg = [
            sum(n[0] for n in adj_normals),
            sum(n[1] for n in adj_normals),
            sum(n[2] for n in adj_normals),
        ]
        u = _unit(avg)
        return [u] if u is not None else []
    return adj_normals


def _resolve_facing_direction_edges(
    selector: dict[str, Any],
    scoped_edges: list[dict[str, Any]],
    total_edges: int,
    snapshot: dict[str, Any],
    model_id: str | None,
    snapshot_revision: int | None,
    expected_revision: int | None,
) -> dict[str, Any]:
    target_dir = selector["direction"]
    ang_tol = selector["angle_tolerance_deg"]
    undirected = selector["direction_mode"] == "undirected"
    source = selector["normal_source"]

    surf_normals: dict[int, list[float]] = {}
    for surf in snapshot.get("surfaces") or []:
        if not isinstance(surf, dict):
            continue
        sid = surf.get("surface_id") if "surface_id" in surf else surf.get("id")
        raw = surf.get("normal")
        if type(sid) is int and isinstance(raw, list) and len(raw) == 3:
            u = _unit([float(c) for c in raw])
            if u is not None:
                surf_normals[sid] = u

    candidates = [
        e for e in scoped_edges if not selector["open_only"] or e.get("is_open_boundary") is True
    ]
    matched: list[dict[str, Any]] = []
    missing_normal = 0
    matched_angles: dict[int, float] = {}
    for edge in candidates:
        normals = _edge_normals_for_source(edge, source, surf_normals)
        if not normals:
            missing_normal += 1
            continue
        angles = [_angle_deg(n, target_dir, undirected=undirected) for n in normals]
        if source == "all_adjacent_faces":
            if all(a <= ang_tol for a in angles):
                matched.append(edge)
                matched_angles[edge["edge_id"]] = max(angles)
        else:
            best_a = min(angles)
            if best_a <= ang_tol:
                matched.append(edge)
                matched_angles[edge["edge_id"]] = best_a

    summary = {
        "total_edges_inspected": total_edges,
        "scoped_candidates": len(candidates),
        "candidates_missing_normal": missing_normal,
        "matched_count": len(matched),
        "candidate_edge_ids": [e["edge_id"] for e in matched[:MAX_CANDIDATE_SUMMARY_IDS]],
    }
    return _finalize_edge_set(
        FACING_DIRECTION_EDGES_KIND,
        selector,
        matched,
        summary,
        {
            "rule": "facing_direction_angle_filter",
            "direction": target_dir,
            "direction_mode": selector["direction_mode"],
            "normal_source": source,
            "angle_tolerance_deg": ang_tol,
            "max_matched_angle_deg": max(matched_angles.values()) if matched_angles else None,
        },
        model_id=model_id,
        snapshot_revision=snapshot_revision,
        expected_revision=expected_revision,
        axis_key="order_axis",
    )


def _snapshot_bbox(
    snapshot: dict[str, Any], scoped_edges: list[dict[str, Any]]
) -> tuple[list[float], list[float]] | None:
    raw = snapshot.get("bounding_box_mm") or snapshot.get("bbox_mm")
    if isinstance(raw, dict) and "min" in raw and "max" in raw:
        try:
            return _point3(raw["min"], "bbox.min"), _point3(raw["max"], "bbox.max")
        except ValueError:
            pass
    if isinstance(raw, list) and len(raw) == 2:
        try:
            return _point3(raw[0], "bbox[0]"), _point3(raw[1], "bbox[1]")
        except ValueError:
            pass
    if not scoped_edges:
        return None
    pts = [pt for e in scoped_edges for pt in e["endpoints_mm"]]
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    return lo, hi


def _resolve_bbox_slice_edges(
    selector: dict[str, Any],
    scoped_edges: list[dict[str, Any]],
    total_edges: int,
    snapshot: dict[str, Any],
    model_id: str | None,
    snapshot_revision: int | None,
    expected_revision: int | None,
) -> dict[str, Any]:
    tol = selector["tolerance_mm"]
    candidates = [
        e for e in scoped_edges if not selector["open_only"] or e.get("is_open_boundary") is True
    ]

    bounds: dict[int, list[float]] = {}
    for axis_name, idx in _AXIS_INDEX.items():
        key = f"{axis_name}_range_mm"
        if key in selector:
            bounds[idx] = list(selector[key])

    if "axis" in selector:
        idx = _AXIS_INDEX[selector["axis"]]
        if "range_mm" in selector:
            bounds[idx] = list(selector["range_mm"])
        elif "relative_range" in selector:
            bbox = _snapshot_bbox(snapshot, candidates)
            if bbox is None:
                return _reject_receipt(
                    BBOX_SLICE_EDGES_KIND,
                    "MISSING_SNAPSHOT_DATA",
                    "Cannot evaluate relative_range: snapshot has no bounding box or edge endpoints",
                    model_id=model_id,
                    snapshot_revision=snapshot_revision,
                    expected_revision=expected_revision,
                )
            lo_b, hi_b = bbox[0][idx], bbox[1][idx]
            span = hi_b - lo_b
            if span <= 1e-12:
                return _reject_receipt(
                    BBOX_SLICE_EDGES_KIND,
                    "MISSING_SNAPSHOT_DATA",
                    f"Cannot evaluate relative_range along axis {selector['axis']!r}: zero bbox span",
                    model_id=model_id,
                    snapshot_revision=snapshot_revision,
                    expected_revision=expected_revision,
                )
            r0, r1 = selector["relative_range"]
            bounds[idx] = [lo_b + r0 * span, lo_b + r1 * span]

    cmode = selector["containment_mode"]
    matched: list[dict[str, Any]] = []
    for edge in candidates:
        a, b = edge["endpoints_mm"]
        if cmode == "midpoint":
            pts = [_edge_midpoint(edge)]
        elif cmode == "bbox_contained":
            eb = edge.get("bbox_mm")
            if isinstance(eb, dict) and "min" in eb and "max" in eb:
                pts = [eb["min"], eb["max"]]
            else:
                pts = [a, b]
        else:
            pts = [a, b]
        ok = True
        for idx, (lo, hi) in bounds.items():
            if not all((lo - tol) <= float(p[idx]) <= (hi + tol) for p in pts):
                ok = False
                break
        if ok:
            matched.append(edge)

    slice_bounds_named = {
        axis_name: bounds[idx] for axis_name, idx in _AXIS_INDEX.items() if idx in bounds
    }
    summary = {
        "total_edges_inspected": total_edges,
        "scoped_candidates": len(candidates),
        "matched_count": len(matched),
        "candidate_edge_ids": [e["edge_id"] for e in matched[:MAX_CANDIDATE_SUMMARY_IDS]],
        "slice_bounds_mm": slice_bounds_named,
    }
    return _finalize_edge_set(
        BBOX_SLICE_EDGES_KIND,
        selector,
        matched,
        summary,
        {
            "rule": "bbox_slice_filter",
            "containment_mode": cmode,
            "slice_bounds_mm": slice_bounds_named,
            "tolerance_mm": tol,
        },
        model_id=model_id,
        snapshot_revision=snapshot_revision,
        expected_revision=expected_revision,
        axis_key="order_axis",
    )


# ---------------------------------------------------------------------------
# Public resolution entrypoints & plan-level auditing
# ---------------------------------------------------------------------------


def resolve_semantic_edge_selector(
    selector: dict[str, Any],
    snapshot: dict[str, Any],
    *,
    expected_revision: int | None = None,
    expected_model_id: str | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """Resolve one specialized semantic edge-chain selector against a model snapshot.

    Returns a structured receipt (``ok=True/False``). When ``strict=True``, raises
    ``SemanticEdgeSelectorError`` on any Fail-Closed rejection.
    """
    raw_kind = (
        selector.get("kind")
        if isinstance(selector, dict) and isinstance(selector.get("kind"), str)
        else "unknown"
    )
    snap_model_id = snapshot.get("model_id") if isinstance(snapshot, dict) else None
    snap_rev = snapshot.get("revision") if isinstance(snapshot, dict) else None
    if isinstance(snap_rev, bool) or type(snap_rev) is not int:
        snap_rev = None

    def _finish(receipt: dict[str, Any]) -> dict[str, Any]:
        if strict and not receipt["ok"]:
            err = receipt["error"] or {}
            raise SemanticEdgeSelectorError(
                err.get("code", "SELECTOR_REJECTED"),
                err.get("message", "Semantic edge selector rejected"),
                receipt=receipt,
            )
        return receipt

    try:
        norm = validate_semantic_edge_selector(selector)
    except ValueError as exc:
        msg = str(exc)
        code = "INVALID_SELECTOR"
        if "tolerance_mm" in msg or "tie_margin_mm" in msg:
            code = "INVALID_TOLERANCE"
        elif "direction" in msg or "orientation_axis" in msg or "angle_tolerance_deg" in msg:
            code = "AMBIGUOUS_DIRECTION"
        return _finish(
            _reject_receipt(
                raw_kind,
                code,
                msg,
                model_id=snap_model_id,
                snapshot_revision=snap_rev,
                expected_revision=expected_revision,
            )
        )

    if not isinstance(snapshot, dict):
        return _finish(
            _reject_receipt(
                norm["kind"],
                "MISSING_SNAPSHOT_DATA",
                "Snapshot must be a dictionary",
                expected_revision=expected_revision,
            )
        )

    # Model identity check
    req_model_id = expected_model_id or norm.get("model_id")
    if req_model_id is not None and snap_model_id != req_model_id:
        return _finish(
            _reject_receipt(
                norm["kind"],
                "MODEL_ID_MISMATCH",
                f"Snapshot model_id {snap_model_id!r} != expected {req_model_id!r}",
                model_id=snap_model_id,
                snapshot_revision=snap_rev,
                expected_revision=expected_revision,
            )
        )

    # Stale revision check (call-site or selector-embedded expected_revision)
    req_rev = expected_revision if expected_revision is not None else norm.get("expected_revision")
    if (
        expected_revision is not None
        and norm.get("expected_revision") is not None
        and expected_revision != norm["expected_revision"]
    ):
        return _finish(
            _reject_receipt(
                norm["kind"],
                "STALE_REVISION",
                (
                    f"Selector expected_revision ({norm['expected_revision']}) disagrees with "
                    f"active expected_revision ({expected_revision})"
                ),
                model_id=snap_model_id,
                snapshot_revision=snap_rev,
                expected_revision=expected_revision,
            )
        )
    if req_rev is not None:
        if snap_rev is None or snap_rev != req_rev:
            return _finish(
                _reject_receipt(
                    norm["kind"],
                    "STALE_REVISION",
                    f"Snapshot revision {snap_rev!r} does not match expected_revision {req_rev!r}",
                    model_id=snap_model_id,
                    snapshot_revision=snap_rev,
                    expected_revision=req_rev,
                )
            )

    edges = _normalize_snapshot_edges(snapshot)
    # Check per-edge revision staleness if records carry explicit revision stamps
    if snap_rev is not None:
        stale_edge_ids = [
            e["edge_id"]
            for e in edges
            if "revision" in e and (type(e["revision"]) is not int or e["revision"] != snap_rev)
        ]
        if stale_edge_ids:
            return _finish(
                _reject_receipt(
                    norm["kind"],
                    "STALE_REVISION",
                    f"Snapshot contains stale edge record(s) from another revision: {stale_edge_ids[:8]}",
                    model_id=snap_model_id,
                    snapshot_revision=snap_rev,
                    expected_revision=req_rev,
                    details={"stale_edge_ids": stale_edge_ids[:MAX_CANDIDATE_SUMMARY_IDS]},
                )
            )

    scoped_edges, scope_err = _filter_edges_by_scope(edges, norm, snapshot)
    if scope_err is not None:
        return _finish(
            _reject_receipt(
                norm["kind"],
                "QUILT_SCOPE_UNRESOLVED",
                scope_err,
                model_id=snap_model_id,
                snapshot_revision=snap_rev,
                expected_revision=req_rev,
            )
        )

    kind = norm["kind"]
    if kind == OPEN_LOOP_NEAREST_KIND:
        receipt = _resolve_open_loop_nearest(
            norm, scoped_edges, len(edges), snap_model_id, snap_rev, req_rev
        )
    elif kind == SHARED_INTERFACE_EDGES_KIND:
        receipt = _resolve_shared_interface_edges(
            norm, scoped_edges, len(edges), snapshot, snap_model_id, snap_rev, req_rev
        )
    elif kind == FACING_DIRECTION_EDGES_KIND:
        receipt = _resolve_facing_direction_edges(
            norm, scoped_edges, len(edges), snapshot, snap_model_id, snap_rev, req_rev
        )
    else:
        receipt = _resolve_bbox_slice_edges(
            norm, scoped_edges, len(edges), snapshot, snap_model_id, snap_rev, req_rev
        )
    return _finish(receipt)


def assert_plan_has_no_hardcoded_geometry_ids(
    operations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Audit a modeling plan to guarantee zero hardcoded integer ``edge_id``/``quilt_id``.

    Checks both typed reference objects (``{kind:'edge', id:N}``,
    ``{kind:'quilt', id:N}``) and raw ``edge_id``/``quilt_id`` integer fields.
    Returns ``{"clean": bool, "violations": list[dict]}``.
    """
    violations: list[dict[str, Any]] = []

    def _walk(node: Any, path: str) -> None:
        if isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{path}[{idx}]")
            return
        if not isinstance(node, dict):
            return
        kind = node.get("kind")
        if kind in ("edge", "quilt") and type(node.get("id")) is int:
            violations.append(
                {
                    "path": path,
                    "kind": kind,
                    "id": node["id"],
                    "reason": f"hardcoded integer {kind} id in plan",
                }
            )
        for key in ("edge_id", "quilt_id", "edge_ids", "quilt_ids"):
            if key in node:
                val = node[key]
                if type(val) is int or (isinstance(val, list) and any(type(v) is int for v in val)):
                    violations.append(
                        {
                            "path": f"{path}.{key}",
                            "key": key,
                            "value": val,
                            "reason": f"hardcoded integer {key} in plan",
                        }
                    )
        for k, v in node.items():
            _walk(v, f"{path}.{k}")

    for idx, op in enumerate(operations):
        _walk(op, f"operations[{idx}]")

    return {"clean": len(violations) == 0, "violations": violations}


def has_semantic_edge_selectors(operations: Any) -> bool:
    """Return True if any nested dict inside ``operations`` is a semantic edge selector."""
    if isinstance(operations, list):
        return any(has_semantic_edge_selectors(item) for item in operations)
    if isinstance(operations, dict):
        if is_semantic_edge_selector(operations):
            return True
        return any(has_semantic_edge_selectors(v) for v in operations.values())
    return False


def prepare_operations_semantic_edge_selectors(
    operations: list[dict[str, Any]],
    snapshot: dict[str, Any],
    *,
    expected_revision: int | None = None,
    expected_model_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve semantic edge selectors before native dispatch (Fail-Closed).

    - Expands ``{"edge": <semantic_edge_selector>}`` inside ``round`` / ``chamfer``
      ``references`` into concrete ``{"edge": {"kind": "edge", "id": N}}`` items so
      the native executor receives standard single-edge refs without C++ changes.
    - Resolves single-edge selectors in ``surface_loft`` sections/guides to
      ``{"kind": "edge", "id": N}`` and refuses multi-edge loft section hits
      (``LOFT_SECTION_MULTI_EDGE_UNSUPPORTED``) Fail-Closed.
    - Never mutates the caller's ``operations`` list; returns
      ``(resolved_operations, resolutions_audit)``.
    """
    resolutions: list[dict[str, Any]] = []

    def _resolve_one(sel: dict[str, Any], path: str) -> dict[str, Any]:
        receipt = resolve_semantic_edge_selector(
            sel,
            snapshot,
            expected_revision=expected_revision,
            expected_model_id=expected_model_id,
            strict=True,
        )
        resolutions.append(
            {
                "path": path,
                "selector_kind": receipt["selector_kind"],
                "receipt": receipt,
            }
        )
        return receipt

    def _transform_generic(node: Any, path: str, *, allow_multi: bool) -> Any:
        if isinstance(node, list):
            return [
                _transform_generic(item, f"{path}[{idx}]", allow_multi=allow_multi)
                for idx, item in enumerate(node)
            ]
        if not isinstance(node, dict):
            return node
        if is_semantic_edge_selector(node):
            receipt = _resolve_one(node, path)
            ids = receipt["resolved_edge_ids"]
            if len(ids) == 1:
                return {"kind": "edge", "id": ids[0]}
            if not allow_multi:
                raise SemanticEdgeSelectorError(
                    "LOFT_SECTION_MULTI_EDGE_UNSUPPORTED",
                    (
                        f"{path}: {receipt['selector_kind']} resolved to {len(ids)} edges "
                        f"({ids}), but this slot accepts a single edge only"
                    ),
                    receipt=receipt,
                )
            return {"kind": "edge_chain", "ids": ids, "direction": receipt["chain_direction"]}
        return {
            k: _transform_generic(v, f"{path}.{k}", allow_multi=allow_multi)
            for k, v in node.items()
        }

    resolved_ops: list[dict[str, Any]] = []
    for idx, op in enumerate(operations):
        op_path = f"operations[{idx}]"
        if not isinstance(op, dict):
            resolved_ops.append(op)
            continue
        op_name = op.get("op")
        if op_name in ("round", "chamfer") and isinstance(op.get("references"), list):
            new_op = dict(op)
            new_refs: list[Any] = []
            for r_idx, ref in enumerate(op["references"]):
                r_path = f"{op_path}.references[{r_idx}]"
                if isinstance(ref, dict) and is_semantic_edge_selector(ref.get("edge")):
                    receipt = _resolve_one(ref["edge"], f"{r_path}.edge")
                    for eid in receipt["resolved_edge_ids"]:
                        entry = dict(ref)
                        entry["edge"] = {"kind": "edge", "id": eid}
                        new_refs.append(entry)
                else:
                    new_refs.append(_transform_generic(ref, r_path, allow_multi=False))
            new_op["references"] = new_refs
            resolved_ops.append(new_op)
        elif op_name == "surface_loft":
            resolved_ops.append(_transform_generic(op, op_path, allow_multi=False))
        else:
            resolved_ops.append(_transform_generic(op, op_path, allow_multi=True))

    return resolved_ops, resolutions


def resolve_plan_semantic_edge_selectors(
    operations: list[dict[str, Any]],
    snapshot: dict[str, Any],
    *,
    expected_revision: int | None = None,
    expected_model_id: str | None = None,
) -> dict[str, Any]:
    """Walk a plan and resolve every embedded semantic edge selector against ``snapshot``.

    Does not mutate the input ``operations`` list. Returns:
    * ``ok``: True iff every selector resolved cleanly
    * ``resolutions``: list of ``{"path", "selector_kind", "receipt"}`` for audit
    * ``resolved_operations``: deep copy with selectors replaced by concrete
      ``{kind:'edge', id:N}`` (for single-edge hits) or ``{kind:'edge_chain', ids:[...]}``
      (for multi-edge chains), intended only for ephemeral execution / audit receipts.
    * ``errors``: list of rejected receipts if any selector failed closed.
    """
    resolutions: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    def _transform(node: Any, path: str) -> Any:
        if isinstance(node, list):
            return [_transform(item, f"{path}[{idx}]") for idx, item in enumerate(node)]
        if not isinstance(node, dict):
            return node
        if is_semantic_edge_selector(node):
            receipt = resolve_semantic_edge_selector(
                node,
                snapshot,
                expected_revision=expected_revision,
                expected_model_id=expected_model_id,
            )
            resolutions.append(
                {"path": path, "selector_kind": receipt["selector_kind"], "receipt": receipt}
            )
            if not receipt["ok"]:
                errors.append({"path": path, "receipt": receipt})
                return dict(node)
            ids = receipt["resolved_edge_ids"]
            if len(ids) == 1:
                return {"kind": "edge", "id": ids[0]}
            return {
                "kind": "edge_chain",
                "ids": ids,
                "direction": receipt["chain_direction"],
            }
        return {k: _transform(v, f"{path}.{k}") for k, v in node.items()}

    resolved_ops = [_transform(op, f"operations[{idx}]") for idx, op in enumerate(operations)]
    return {
        "ok": len(errors) == 0,
        "resolutions": resolutions,
        "resolved_operations": resolved_ops,
        "errors": errors,
    }
