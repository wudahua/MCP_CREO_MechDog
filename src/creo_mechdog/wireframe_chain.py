"""FEAT-271 Task 2.1 pure offline chain-topology and branch-selection contracts.

All geometry and tolerance numbers are millimetres (mm). This module has no Creo
or Toolkit dependency and never reorders, merges or auto-picks geometry on the
caller's behalf. Unknown or unmeasured values are ``None`` (JSON ``null``), never
``0``. Mirrored by ``native/wireframe_chain_math.h`` with identical reason codes.
"""

from __future__ import annotations

import math
from typing import Any

MIN_CHAIN_MEMBERS = 2
MAX_CHAIN_MEMBERS = 256
MAX_TOLERANCE_MM = 1000.0

CHAIN_DIRECTIONS = ("auto", "forward", "reverse")
BRANCH_POLICIES = ("all_branches", "require_single", "nearest_midpoint")

# Curved members are prechecked by their measured endpoints only (chord self-crossing
# is a straight-chord check). A live caller supplying polylines must run a polyline
# precheck; endpoint-level results state this boundary explicitly.
UNCHECKED_BASIS = [
    "curved_interior_shape_between_endpoints_is_not_sampled_here",
    "native_pro_collection_start_and_direction_encoding_requires_creo_10_live_probe",
]


def _finite_point3(value: Any) -> tuple[float, float, float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        f = float(item)
        if not math.isfinite(f):
            return None
        out.append(f)
    return (out[0], out[1], out[2])


def _json_point(p: tuple[float, float, float] | None) -> list[float] | None:
    return list(p) if p is not None else None


def _dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _midpoint(a: tuple[float, float, float], b: tuple[float, float, float]):
    return (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2]))


def chord_unit(a: tuple[float, float, float], b: tuple[float, float, float]):
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    n = math.sqrt(dx * dx + dy * dy + dz * dz)
    if not (n > 1e-12) or not math.isfinite(n):
        return None
    return [dx / n, dy / n, dz / n]


def segment_segment_dist(
    p1: tuple[float, float, float],
    q1: tuple[float, float, float],
    p2: tuple[float, float, float],
    q2: tuple[float, float, float],
) -> float:
    """Minimum distance between two straight 3D segments (same math as C++ header)."""
    u = (q1[0] - p1[0], q1[1] - p1[1], q1[2] - p1[2])
    v = (q2[0] - p2[0], q2[1] - p2[1], q2[2] - p2[2])
    w = (p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2])

    def dot(x, y):
        return x[0] * y[0] + x[1] * y[1] + x[2] * y[2]

    a, b, c = dot(u, u), dot(u, v), dot(v, v)
    d, e = dot(u, w), dot(v, w)
    denom = a * c - b * b
    small = 1e-30
    s_numer, s_denom = 0.0, denom
    t_numer, t_denom = 0.0, denom
    if a <= small and c <= small:
        return _dist(p1, p2)
    if a <= small:
        s_numer, s_denom, t_numer, t_denom = 0.0, 1.0, e, c
    elif c <= small:
        s_numer, s_denom, t_numer, t_denom = -d, a, 0.0, 1.0
    elif denom != 0.0:
        s_numer, t_numer = b * e - c * d, a * e - b * d
        if s_numer < 0.0:
            s_numer, t_numer, t_denom = 0.0, e, c
        elif s_numer > s_denom:
            s_numer, t_numer, t_denom = s_denom, e + b, c
    else:
        s_numer, s_denom, t_numer, t_denom = 0.0, 1.0, e, c
    if t_numer < 0.0:
        t_numer = 0.0
        if -d < 0.0:
            s_numer = 0.0
        elif -d > a:
            s_numer = s_denom
        else:
            s_numer, s_denom = -d, a
    elif t_numer > t_denom:
        t_numer = t_denom
        if -d + b < 0.0:
            s_numer = 0.0
        elif -d + b > a:
            s_numer = s_denom
        else:
            s_numer, s_denom = -d + b, a
    s = 0.0 if abs(s_numer) < small else s_numer / s_denom
    t = 0.0 if abs(t_numer) < small else t_numer / t_denom
    diff = (w[0] + s * u[0] - t * v[0], w[1] + s * u[1] - t * v[1], w[2] + s * u[2] - t * v[2])
    return math.sqrt(diff[0] ** 2 + diff[1] ** 2 + diff[2] ** 2)


def _direction_allows(mode: str, reversed_flag: bool) -> bool:
    if mode == "auto":
        return True
    if mode == "forward":
        return not reversed_flag
    if mode == "reverse":
        return reversed_flag
    return False


def _shares(c1: tuple[int, int], c2: tuple[int, int]) -> bool:
    return c1[0] == c2[0] or c1[0] == c2[1] or c1[1] == c2[0] or c1[1] == c2[1]


def _chain_report_base(tolerance_mm: Any, closed_required: bool) -> dict[str, Any]:
    tol_json = (
        float(tolerance_mm)
        if isinstance(tolerance_mm, (int, float))
        and not isinstance(tolerance_mm, bool)
        and math.isfinite(float(tolerance_mm))
        else None
    )
    return {
        "status": "failed",
        "passed": False,
        "code": "CHAIN_NOT_EVALUATED",
        "message": "",
        "units": "mm",
        "basis": "supplied_endpoints_mm",
        "tolerance_mm": tol_json,
        "closed_required": closed_required if isinstance(closed_required, bool) else None,
        "endpoint_relation": None,
        "closed": None,
        "component_count": None,
        "closure_gap_mm": None,
        "open_end_nearest_gap_mm": None,
        "min_cross_component_gap_mm": None,
        "components": None,
        "failure_index": None,
        "conflict_position": None,
        "branch_vertex": None,
        "self_crossing": None,
        "junction_gaps_mm": None,
        "members": None,
        "suggested_order_indices": None,
        "start_mm": None,
        "end_mm": None,
        "global_reversal_equivalent": False,
        "never_reorders": True,
        "never_merges": True,
        "unchecked": list(UNCHECKED_BASIS),
    }


def validate_chain_topology(
    segments: list[dict[str, Any]] | Any,
    *,
    tolerance_mm: float = 0.01,
    closed: bool = False,
) -> dict[str, Any]:
    """Validate multi-segment chain topology, direction alignment and closure in mm.

    ``segments`` items carry ``kind`` (``curve``/``edge``), ``id`` (int >= 0),
    ``start_mm``/``end_mm`` (finite 3-vectors in mm; ``endpoints_mm`` pair also
    accepted) and optional ``direction`` (``auto``/``forward``/``reverse``).

    Returns a structured report (``passed``, ``code`` and measured fields); it never
    raises on bad chain geometry and never emits NaN/Infinity or fabricated zeros.
    """
    closed_required = closed if type(closed) is bool else False
    r = _chain_report_base(tolerance_mm, closed_required)
    if type(closed) is not bool:
        r["closed_required"] = None
        r["code"] = "CHAIN_INPUT_INVALID"
        r["message"] = "closed must be a boolean"
        return r
    if (
        not isinstance(tolerance_mm, (int, float))
        or isinstance(tolerance_mm, bool)
        or not math.isfinite(float(tolerance_mm))
        or not (0.0 < float(tolerance_mm) <= MAX_TOLERANCE_MM)
    ):
        r["code"] = "CHAIN_TOLERANCE_INVALID"
        r["message"] = "tolerance_mm must be finite and in (0, 1000] mm"
        return r
    tol = float(tolerance_mm)
    if not isinstance(segments, (list, tuple)) or not (
        MIN_CHAIN_MEMBERS <= len(segments) <= MAX_CHAIN_MEMBERS
    ):
        r["code"] = "CHAIN_SIZE_INVALID"
        r["message"] = "chain member count must be in [2, 256]"
        return r

    n = len(segments)
    norm: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for i, raw in enumerate(segments):
        r["failure_index"] = i
        if not isinstance(raw, dict):
            r["code"] = "CHAIN_MEMBER_INPUT_INVALID"
            r["message"] = f"segment at position {i} must be an object"
            return r
        kind = raw.get("kind")
        sid = raw.get("id")
        direction = raw.get("direction", "auto")
        if kind not in ("curve", "edge"):
            r["code"] = "CHAIN_MEMBER_KIND_INVALID"
            r["message"] = "chain member kind must be 'curve' or 'edge'"
            return r
        if type(sid) is not int or sid < 0:
            r["code"] = "CHAIN_MEMBER_ID_INVALID"
            r["message"] = "chain member id must be a nonnegative integer (not a boolean)"
            return r
        if direction not in CHAIN_DIRECTIONS:
            r["code"] = "CHAIN_DIRECTION_MODE_INVALID"
            r["message"] = "chain member direction must be auto, forward or reverse"
            return r
        if "start_mm" in raw or "end_mm" in raw:
            start = _finite_point3(raw.get("start_mm"))
            end = _finite_point3(raw.get("end_mm"))
        else:
            pair = raw.get("endpoints_mm")
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                start = _finite_point3(pair[0])
                end = _finite_point3(pair[1])
            else:
                start = end = None
        if start is None or end is None:
            r["code"] = "CHAIN_MEMBER_NONFINITE"
            r["message"] = "chain member endpoints must be finite mm 3-vectors"
            return r
        key = (kind, sid)
        if key in seen:
            r["code"] = "CHAIN_DUPLICATE_MEMBER"
            r["message"] = (
                f"chain member {kind}:{sid} is repeated at position {i}; "
                "duplicate edges/curves are refused"
            )
            return r
        seen.add(key)
        span = _dist(start, end)
        if span <= tol:
            r["code"] = "CHAIN_COLLAPSED_MEMBER"
            r["message"] = (
                f"chain member endpoints coincide within tolerance_mm (span {span:.6f} mm); "
                "a closed curve cannot be one chain member"
            )
            return r
        norm.append({"kind": kind, "id": sid, "start": start, "end": end, "direction": direction})
    r["failure_index"] = None

    # Endpoint clusters (connected components of pairwise dist <= tolerance_mm).
    pts: list[tuple[float, float, float]] = []
    for s in norm:
        pts.extend((s["start"], s["end"]))
    m = 2 * n
    end_cluster = [-1] * m
    cluster_points: list[list[int]] = []
    cluster_centers: list[tuple[float, float, float]] = []
    for start_idx in range(m):
        if end_cluster[start_idx] >= 0:
            continue
        cid = len(cluster_points)
        comp = [start_idx]
        end_cluster[start_idx] = cid
        q = 0
        while q < len(comp):
            u = comp[q]
            q += 1
            for v in range(m):
                if end_cluster[v] < 0 and _dist(pts[u], pts[v]) <= tol:
                    end_cluster[v] = cid
                    comp.append(v)
        diam = max(
            (
                _dist(pts[comp[a]], pts[comp[b]])
                for a in range(len(comp))
                for b in range(a + 1, len(comp))
            ),
            default=0.0,
        )
        inv = 1.0 / len(comp)
        center = (
            sum(pts[k][0] for k in comp) * inv,
            sum(pts[k][1] for k in comp) * inv,
            sum(pts[k][2] for k in comp) * inv,
        )
        cluster_points.append(comp)
        cluster_centers.append(center)
        if diam > 2.0 * tol:
            incident = sorted({k // 2 for k in comp})
            r["code"] = "CHAIN_JUNCTION_AMBIGUOUS"
            r["message"] = (
                "tolerance_mm bridges non-coincident endpoints into an ambiguous junction "
                "(component diameter exceeds 2*tolerance_mm)"
            )
            r["branch_vertex"] = {
                "point_mm": list(center),
                "component_diameter_mm": diam,
                "incident_indices": incident,
            }
            return r

    nc = len(cluster_points)
    degree = [0] * nc
    cluster_segments: list[list[int]] = [[] for _ in range(nc)]
    for k in range(m):
        cid = end_cluster[k]
        degree[cid] += 1
        if k // 2 not in cluster_segments[cid]:
            cluster_segments[cid].append(k // 2)
    seg_clusters = [(end_cluster[2 * i], end_cluster[2 * i + 1]) for i in range(n)]

    seg_comp = [-1] * n
    comps: list[list[int]] = []
    for start_idx in range(n):
        if seg_comp[start_idx] >= 0:
            continue
        cid = len(comps)
        comp = [start_idx]
        seg_comp[start_idx] = cid
        q = 0
        while q < len(comp):
            u = comp[q]
            q += 1
            for v in range(n):
                if seg_comp[v] < 0 and _shares(seg_clusters[u], seg_clusters[v]):
                    seg_comp[v] = cid
                    comp.append(v)
        comps.append(sorted(comp))
    r["component_count"] = len(comps)
    r["components"] = comps

    if len(comps) >= 2:
        cross = [
            _dist(a, b)
            for i in range(n)
            for j in range(i + 1, n)
            if seg_comp[i] != seg_comp[j]
            for a in (norm[i]["start"], norm[i]["end"])
            for b in (norm[j]["start"], norm[j]["end"])
        ]
        if cross:
            r["min_cross_component_gap_mm"] = min(cross)

    open_clusters = [c for c in range(nc) if degree[c] == 1]
    degree_gt_two = [c for c in range(nc) if degree[c] > 2]
    if open_clusters:
        gaps = [
            _dist(cluster_centers[open_clusters[a]], cluster_centers[open_clusters[b]])
            for a in range(len(open_clusters))
            for b in range(a + 1, len(open_clusters))
        ]
        if gaps:
            r["open_end_nearest_gap_mm"] = min(gaps)

    if degree_gt_two:
        best = min(degree_gt_two, key=lambda c: (-degree[c], cluster_segments[c][0]))
        r["code"] = "CHAIN_BRANCHING_VERTEX"
        r["branch_vertex"] = {
            "point_mm": list(cluster_centers[best]),
            "degree": degree[best],
            "incident_indices": sorted(cluster_segments[best]),
        }
        r["message"] = (
            f"branching hub vertex has {degree[best]} incident segment ends (>2); "
            "non-simple chain is refused"
        )
        return r

    if closed_required:
        if open_clusters:
            r["endpoint_relation"] = "open"
            r["closed"] = False
            if len(comps) != 1:
                r["code"] = "CHAIN_DISCONNECTED"
                r["message"] = (
                    f"closed=true chain is disconnected ({len(comps)} components) and has open endpoints"
                )
            else:
                r["code"] = "CHAIN_LOOP_OPEN"
                r["message"] = (
                    "closed=true chain has open ends (not closed; "
                    "open-end nearest gap does not meet closure tolerance)"
                )
            return r
        if len(comps) != 1:
            r["code"] = "CHAIN_DISCONNECTED"
            r["message"] = (
                f"closed=true chain contains {len(comps)} disjoint closed components; "
                "non-copoint multi-loop chains are refused"
            )
            return r
        r["endpoint_relation"] = "closed"
        r["closed"] = True
    else:
        if not open_clusters:
            r["endpoint_relation"] = "closed"
            r["closed"] = True
            if len(comps) == 1:
                r["code"] = "CHAIN_CLOSED_UNEXPECTED"
                r["message"] = (
                    "closed=false expects an open chain, but members form one closed loop; "
                    "pass closed=true to precheck a closed boundary"
                )
            else:
                r["code"] = "CHAIN_DISCONNECTED"
                r["message"] = (
                    f"closed=false chain is split into {len(comps)} disjoint closed components"
                )
            return r
        r["endpoint_relation"] = "open"
        r["closed"] = False
        if len(open_clusters) != 2 or len(comps) != 1:
            r["code"] = "CHAIN_DISCONNECTED"
            r["message"] = (
                "chain is disconnected / non-copoint "
                f"(components={len(comps)}, open_end_count={len(open_clusters)}); "
                "endpoints must form one continuous chain within tolerance_mm"
            )
            return r

    order_ok = True
    bad_pos = -1
    for i in range(n - 1):
        if not _shares(seg_clusters[i], seg_clusters[i + 1]):
            order_ok = False
            bad_pos = i
            break
    if (
        order_ok
        and closed_required
        and n >= 3
        and not _shares(seg_clusters[n - 1], seg_clusters[0])
    ):
        order_ok = False
        bad_pos = n - 1
    if not order_ok:
        r["code"] = "CHAIN_ORDER_MISMATCH"
        r["conflict_position"] = bad_pos
        r["message"] = (
            "members form a connected non-branching chain but are out of traversal order at "
            f"position {bad_pos}; resubmit in chain order (order is never silently permuted)"
        )
        used = [False] * n
        cur = 0
        if not closed_required:
            cur = next(
                (cluster_segments[c][0] for c in open_clusters if cluster_segments[c]),
                0,
            )
        cur_cluster = seg_clusters[cur][0]
        for cid in seg_clusters[cur]:
            if not closed_required and degree[cid] == 1:
                cur_cluster = cid
        order_suggest: list[int] = []
        for _ in range(n):
            order_suggest.append(cur)
            used[cur] = True
            next_cluster = next((cid for cid in seg_clusters[cur] if cid != cur_cluster), None)
            if next_cluster is None:
                break
            next_seg = next(
                (v for v in range(n) if not used[v] and next_cluster in seg_clusters[v]),
                None,
            )
            if next_seg is None:
                break
            cur, cur_cluster = next_seg, next_cluster
        r["suggested_order_indices"] = order_suggest
        return r

    rev = [False] * n
    entry_c = [-1] * n
    exit_c = [-1] * n
    if not closed_required:
        c0 = [
            cand
            for cand in (False, True)
            if degree[seg_clusters[0][1 if cand else 0]] == 1
            and _direction_allows(norm[0]["direction"], cand)
        ]
        if not c0:
            r["code"] = "CHAIN_DIRECTION_CONFLICT"
            r["conflict_position"] = 0
            r["message"] = "segment 0 direction conflicts with open chain start endpoint"
            return r
        rev[0] = c0[0]
    else:
        rev[0] = norm[0]["direction"] == "reverse"
        r["global_reversal_equivalent"] = norm[0]["direction"] == "auto"
    entry_c[0] = seg_clusters[0][1 if rev[0] else 0]
    exit_c[0] = seg_clusters[0][0 if rev[0] else 1]

    for i in range(1, n):
        candidates: list[bool] = []
        for cand in (False, True):
            in_c = seg_clusters[i][1 if cand else 0]
            out_c = seg_clusters[i][0 if cand else 1]
            if in_c != exit_c[i - 1]:
                continue
            if closed_required and n == 2 and out_c != entry_c[0]:
                continue
            if _direction_allows(norm[i]["direction"], cand):
                candidates.append(cand)
        if not candidates:
            r["code"] = "CHAIN_DIRECTION_CONFLICT"
            r["conflict_position"] = i
            r["failure_index"] = i
            r["message"] = (
                f"member direction='{norm[i]['direction']}' at position {i} cannot connect "
                "to the aligned previous segment (direction_conflict)"
            )
            return r
        if len(candidates) > 1:
            r["code"] = "CHAIN_JUNCTION_AMBIGUOUS"
            r["conflict_position"] = i
            r["message"] = (
                f"both parameter orientations satisfy junction constraints at position {i}"
            )
            return r
        rev[i] = candidates[0]
        entry_c[i] = seg_clusters[i][1 if rev[i] else 0]
        exit_c[i] = seg_clusters[i][0 if rev[i] else 1]

    def entry_pt(i: int):
        return norm[i]["end"] if rev[i] else norm[i]["start"]

    def exit_pt(i: int):
        return norm[i]["start"] if rev[i] else norm[i]["end"]

    junction_gaps = [_dist(exit_pt(i), entry_pt(i + 1)) for i in range(n - 1)]
    closure_gap = _dist(exit_pt(n - 1), entry_pt(0))
    if any(g > tol for g in junction_gaps) or (closed_required and closure_gap > tol):
        r["code"] = "CHAIN_LOOP_OPEN"
        r["message"] = "chain junction or closure gap exceeds tolerance_mm (loop precheck refused)"
        return r

    if closed_required and n >= 4:
        for i in range(n):
            for j in range(i + 2, n):
                if i == 0 and j == n - 1:
                    continue
                d = segment_segment_dist(
                    norm[i]["start"], norm[i]["end"], norm[j]["start"], norm[j]["end"]
                )
                if d <= tol:
                    r["self_crossing"] = {
                        "pair_indices": [i, j],
                        "chord_distance_mm": d,
                    }
                    r["code"] = "CHAIN_SELF_INTERSECTING"
                    r["message"] = (
                        "non-adjacent boundary chords intersect or touch within tolerance_mm "
                        "(bow-tie / self-crossing closed loop)"
                    )
                    return r

    r["status"] = "passed"
    r["passed"] = True
    r["code"] = "ok"
    r["message"] = "chain topology, direction alignment and tolerance precheck passed"
    r["closure_gap_mm"] = closure_gap
    r["junction_gaps_mm"] = junction_gaps
    r["members"] = [
        {
            "index": i,
            "kind": norm[i]["kind"],
            "id": norm[i]["id"],
            "reversed": rev[i],
            "direction": norm[i]["direction"],
        }
        for i in range(n)
    ]
    r["start_mm"] = _json_point(entry_pt(0))
    r["end_mm"] = _json_point(exit_pt(n - 1))
    return r


def describe_branch_geometry(branch: dict[str, Any]) -> dict[str, Any]:
    """Structured branch record with explicit direction and null-on-unknown fields."""
    cid = branch.get("curve_id")
    start = _finite_point3(branch.get("start_mm"))
    end = _finite_point3(branch.get("end_mm"))
    length = branch.get("length_mm")
    length_ok = (
        isinstance(length, (int, float))
        and not isinstance(length, bool)
        and math.isfinite(float(length))
        and float(length) >= 0.0
    )
    mid = _midpoint(start, end) if (start is not None and end is not None) else None
    return {
        "curve_id": cid if type(cid) is int and cid >= 0 else None,
        "start_mm": _json_point(start),
        "end_mm": _json_point(end),
        "chord_midpoint_mm": _json_point(mid),
        "chord_unit": chord_unit(start, end) if (start is not None and end is not None) else None,
        "length_mm": float(length) if length_ok else None,
        "length_known": length_ok,
        "direction": {
            "convention": "curve_parameter_start_to_end",
            "parameter_start_mm": _json_point(start),
            "parameter_end_mm": _json_point(end),
            "chord_unit": chord_unit(start, end)
            if (start is not None and end is not None)
            else None,
        },
        "never_merged": True,
    }


def select_intersect_branches(
    branches: list[dict[str, Any]] | Any,
    *,
    policy: str = "all_branches",
    near_point_mm: list[float] | tuple[float, float, float] | None = None,
    selection_margin_mm: float = 0.5,
) -> dict[str, Any]:
    """Pure intersection branch/disambiguation contract; never merges branches."""
    raw_list = list(branches) if isinstance(branches, (list, tuple)) else []
    records = [describe_branch_geometry(b) for b in raw_list if isinstance(b, dict)]
    branch_count = len(records)
    result: dict[str, Any] = {
        "status": "failed",
        "passed": False,
        "code": "INTERSECT_BRANCH_NOT_EVALUATED",
        "message": "",
        "branch_policy": policy,
        "branch_count": branch_count,
        "multiple_branches": branch_count > 1,
        "ambiguous": branch_count != 1,
        "unique_branch_resolved": False,
        "never_merged": True,
        "selected_indices": [],
        "selected_curve_ids": [],
        "selected_curves": [],
        "branches": records,
        "distances_mm": None,
        "margin_gap_mm": None,
    }
    if not isinstance(branches, (list, tuple)) or len(records) != len(raw_list):
        result.update(branch_count=None, multiple_branches=None, ambiguous=True)
        result["code"] = "INTERSECT_BRANCH_INPUT_INVALID"
        result["message"] = "branches must be a list of branch objects"
        return result

    seen_ids: set[int] = set()
    for raw, b in zip(raw_list, records, strict=True):
        if raw.get("length_mm") is not None and not b["length_known"]:
            result["code"] = "INTERSECT_BRANCH_INPUT_INVALID"
            result["message"] = "measured branch length must be finite and nonnegative"
            return result
        cid = b["curve_id"]
        if cid is None or b["start_mm"] is None or b["end_mm"] is None or cid in seen_ids:
            result["code"] = "INTERSECT_BRANCH_INPUT_INVALID"
            result["message"] = (
                "branch candidates must have finite mm endpoints, valid curve_id "
                "and distinct curve_ids"
            )
            return result
        seen_ids.add(cid)

    if branch_count == 0:
        result["code"] = "INTERSECT_BRANCH_EMPTY"
        result["message"] = "no simple curve branches measured on the result feature"
        return result

    def finish_ok(indices: list[int], message: str) -> dict[str, Any]:
        result["status"] = "passed"
        result["passed"] = True
        result["code"] = "ok"
        result["message"] = message
        result["selected_indices"] = list(indices)
        result["selected_curve_ids"] = [records[i]["curve_id"] for i in indices]
        result["selected_curves"] = [records[i] for i in indices]
        result["unique_branch_resolved"] = len(indices) == 1
        result["ambiguous"] = branch_count != 1
        return result

    if policy == "all_branches":
        msg = (
            "one branch measured and selected"
            if branch_count == 1
            else "multiple branches reported individually; none were merged or dropped"
        )
        return finish_ok(list(range(branch_count)), msg)

    if policy == "require_single":
        if branch_count != 1:
            result["code"] = "INTERSECT_BRANCH_AMBIGUOUS"
            result["message"] = (
                f"branch_policy='require_single' expected 1 branch, measured {branch_count}; "
                "refusing arbitrary selection or silent merging"
            )
            return result
        return finish_ok([0], "exactly one branch measured")

    if policy == "nearest_midpoint":
        near = _finite_point3(near_point_mm)
        if (
            near is None
            or isinstance(selection_margin_mm, bool)
            or not isinstance(selection_margin_mm, (int, float))
            or not math.isfinite(float(selection_margin_mm))
            or float(selection_margin_mm) <= 0.0
        ):
            result["code"] = "INTERSECT_BRANCH_INPUT_INVALID"
            result["message"] = (
                "nearest_midpoint requires finite near_point_mm and selection_margin_mm > 0"
            )
            return result
        dists = [
            _dist(
                (b["chord_midpoint_mm"][0], b["chord_midpoint_mm"][1], b["chord_midpoint_mm"][2]),
                near,
            )
            for b in records
        ]
        result["distances_mm"] = dists
        order = sorted(range(branch_count), key=lambda i: (dists[i], records[i]["curve_id"]))
        if branch_count >= 2:
            gap = dists[order[1]] - dists[order[0]]
            result["margin_gap_mm"] = gap
            if gap <= float(selection_margin_mm):
                result["code"] = "INTERSECT_BRANCH_SELECTION_AMBIGUOUS"
                result["message"] = (
                    f"nearest_midpoint best/runner-up midpoint distance gap ({gap:.6f} mm) "
                    f"<= selection_margin_mm ({float(selection_margin_mm):.6f} mm); "
                    "refusing ambiguous multi-solution selection"
                )
                return result
        return finish_ok([order[0]], "branch selected by unique nearest chord midpoint")

    result["code"] = "INTERSECT_BRANCH_POLICY_INVALID"
    result["message"] = "branch policy must be all_branches, require_single or nearest_midpoint"
    return result


def validate_member_refs(
    members: Any,
    *,
    field: str = "members",
    min_items: int = 1,
    max_items: int = 256,
    allowed_kinds: tuple[str, ...] = ("curve", "edge"),
    allow_direction: bool = False,
    allow_feature_ref: bool = False,
) -> list[dict[str, Any]]:
    """Structural plan-reference validator raising ValueError with reason codes.

    Used by StrictModel schemas (Schema Fail-Closed). Geometric/topology closure
    checks that need measured endpoints belong to ``validate_chain_topology`` and
    the native pre-creation chain precheck. ``kind='feature'`` references resolve to
    a single ``PRO_CURVE`` geomitem natively before numeric-id duplicate checks run.
    """
    kinds = list(allowed_kinds) + (["feature"] if allow_feature_ref else [])
    if not isinstance(members, list):
        raise ValueError(f"{field} must be a list of reference objects")
    if not (min_items <= len(members) <= max_items):
        raise ValueError(f"{field} count must be in [{min_items}, {max_items}], got {len(members)}")
    seen: set[tuple] = set()
    out: list[dict[str, Any]] = []
    for index, item in enumerate(members):
        if not isinstance(item, dict):
            raise ValueError(f"{field}[{index}] must be a reference object")
        kind = item.get("kind")
        if kind not in kinds:
            raise ValueError(
                f"{field}[{index}] kind {kind!r} is not supported here; expected one of {kinds}"
            )
        ref_keys = {"kind", "id"}
        key: tuple
        entry: dict[str, Any] = {"kind": kind}
        if kind == "feature":
            if ("label" in item) == ("id" in item):
                raise ValueError(
                    f"{field}[{index}] feature reference requires exactly one of label or id"
                )
            if "label" in item:
                if not isinstance(item["label"], str) or not item["label"]:
                    raise ValueError(f"{field}[{index}].label must be a non-empty string")
                ref_keys = {"kind", "label"}
                key = ("feature_label", item["label"])
                entry["label"] = item["label"]
            else:
                if type(item["id"]) is not int or not (0 <= item["id"] <= 2147483647):
                    raise ValueError(f"{field}[{index}].id must be a nonnegative 32-bit integer")
                key = ("feature_id", item["id"])
                entry["id"] = item["id"]
        else:
            sid = item.get("id")
            if type(sid) is not int or not (0 <= sid <= 2147483647):
                raise ValueError(f"{field}[{index}].id must be a nonnegative 32-bit integer")
            key = (kind, sid)
            entry["id"] = sid
        allowed_keys = ref_keys | ({"direction"} if allow_direction else set())
        extra = set(item) - allowed_keys
        if extra:
            raise ValueError(f"{field}[{index}] has unexpected keys {sorted(extra)}")
        if key in seen:
            raise ValueError(f"CHAIN_DUPLICATE_MEMBER: {field} repeats {key} at index {index}")
        seen.add(key)
        if allow_direction:
            direction = item.get("direction", "auto")
            if direction not in CHAIN_DIRECTIONS:
                raise ValueError(
                    f"{field}[{index}].direction must be one of {list(CHAIN_DIRECTIONS)}"
                )
            entry["direction"] = direction
        out.append(entry)
    return out


__all__ = [
    "BRANCH_POLICIES",
    "CHAIN_DIRECTIONS",
    "MAX_CHAIN_MEMBERS",
    "MAX_TOLERANCE_MM",
    "MIN_CHAIN_MEMBERS",
    "chord_unit",
    "describe_branch_geometry",
    "segment_segment_dist",
    "select_intersect_branches",
    "validate_chain_topology",
    "validate_member_refs",
]
