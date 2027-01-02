"""FEAT-039/W01: the endpoint weld contract, policy layer.

Python plans native coordinate regularisation and reports measured pair counts.
Explicit snap_endpoints may rewrite request coordinates within the supplied bound.

The endpoint view is the one the profile diagnostics already use: the curves
come from :mod:`creo_mechdog.profile_diagnostics`, so this module adds no
parallel gap diagnostics. Two scales stay apart:

* ``CLUSTER_TOLERANCE_MM`` (1e-4 mm) is the closure-diagnostic scale: two
  endpoints that close at that distance are candidates for one weld;
* ``EXACT_TOLERANCE_MM`` (1e-9 mm) is the published native sketch epsilon, the
  only existing constant between the two observations of BUG-101 (an 8.215e-7
  mm gap was welded by the kernel, a 7.83e-13 mm gap was welded too). Neither
  number is the calibrated weld threshold for a pair; that stays open and the
  receipt says which source it used.

Rules, in the order they are applied:

1. a candidate pair is two endpoints of *different* curves within the cluster
   tolerance;
2. an endpoint belongs to at most one accepted pair (smallest gap wins, a tie
   is ambiguous and is refused instead of being resolved arbitrarily);
3. a pair may not bridge two chains: welding the ends of one open chain closes
   it, welding two different chains would merge two contours;
4. two arcs may only be welded when they live on the same circle (centre and radius
   agree) and both carry a real sweep; at the cluster tolerance this is already
   implied by the endpoints meeting, so it stays a guard against a geometry that
   would change the arc;
5. the symmetric move each endpoint would need is gap/2, and a request may
   cap it with ``max_move_mm``.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from creo_mechdog import arc_cocircular
from creo_mechdog.profile_diagnostics import (
    EXACT_TOLERANCE_MM,
    KERNEL_COINCIDENT_TOLERANCE_MM,
    _expand,
    _PointGrid,
)

POLICIES = ("report", "reject", "weld")
SAMPLE_LIMIT = 20
# The closure-diagnostic scale (1e-4 mm) already published for contour
# closure; it decides which endpoints may be considered one point, not whether
# the kernel welds them.
CLUSTER_TOLERANCE_MM = 1e-4
# Feedback 2026-12-03 S6: a sub-micrometre seam (2.58e-7 mm) below the kernel
# epsilon used to reach the native sketch and be refused even though the caller
# never asked for snapping. Report mode now snaps joins up to this bound on its
# own; anything larger keeps the old report-only behaviour.
AUTO_MICRO_GAP_SNAP_MM = 1e-3
# Candidate threshold only. Keep referenced and tangent connector lines.
AUTO_DEGENERATE_SEGMENT_MM = 0.005
# The weld plan handed to the native side is bounded like every other receipt field.
WELD_PLAN_LIMIT = 200
# The 2026-10-31 feedback: the kernel welded an 8.215e-7 mm gap on Creo 12.4,
# so the 1e-9 mm bound is a risk flag, never a guarantee.
OBSERVED_KERNEL_WELD_MM = 8.21534267e-7
# BUG-159: joins at or below this are already one point for this policy layer.
# The 2026-11-22 feedback submitted a 40-arc contour whose endpoint residuals
# were 3.464e-8 and 4.727e-8 mm; treating them as weld candidates made
# arc_inconsistent refuse a contour the kernel already merges (it welded the
# larger 8.215e-7 mm gap above on Creo 12.4). This is a classification
# tolerance, not permission to move an endpoint. The admission gate in
# profile_diagnostics reads the same constant.
ARC_COINCIDENT_TOLERANCE_MM = KERNEL_COINCIDENT_TOLERANCE_MM


def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.dist(a, b)


def _endpoints(
    curves: list, overrides: dict[str, dict[str, tuple[float, float]]] | None = None
) -> list[dict]:
    """Every weldable endpoint of the expanded profile, in a stable order.

    BUG-241: ``point`` is the endpoint the arc normaliser will really build and
    ``chain_point`` is the endpoint the caller asked for. They differ when a
    requested arc endpoint sits a fraction of a micrometre off the declared
    circle; pairing uses the built point while chain topology keeps the
    caller's intent, so a neighbour still follows the arc it was drawn against.
    """
    ends: list[dict] = []
    for index, curve in enumerate(curves):
        if curve.kind not in ("line", "arc"):
            continue
        if curve.start is None or curve.end is None:
            continue
        override = (overrides or {}).get(curve.name, {})
        for end, point in (("start", curve.start), ("end", curve.end)):
            ends.append(
                {
                    "curve": index,
                    "end": end,
                    "point": point,
                    "chain_point": override.get(end, point),
                }
            )
    return ends


def _neighbours(ends, key, tolerance):
    grid = _PointGrid(tolerance)
    for index, entry in enumerate(ends):
        grid.insert(entry[key], index)
    for index, entry in enumerate(ends):
        yield entry, (ends[j] for j in grid.nearby(entry[key]) if j > index)


def _chains(curves: list, ends: list[dict], tolerance: float) -> dict[int, int]:
    """Group curves into chains by exactly coincident endpoints.

    The mapping is curve index -> chain id. Two curves are chained when one of
    their endpoints coincides within the strict tolerance, so a chain is an
    open chain of curves and a closed contour is a chain whose two ends meet.
    """
    parent = list(range(len(curves)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for first, neighbours in _neighbours(ends, "chain_point", tolerance):
        for second in neighbours:
            if first["curve"] == second["curve"]:
                continue
            if _distance(first["chain_point"], second["chain_point"]) <= tolerance:
                union(first["curve"], second["curve"])
    return {index: find(index) for index in range(len(curves))}


def _arc_consistent(first, second, tolerance: float) -> bool:
    if first.kind != "arc" or second.kind != "arc":
        return True
    if first.center is None or second.center is None:
        return False
    if _distance(first.center, second.center) > tolerance:
        return False
    if abs(first.radius - second.radius) > tolerance:
        return False
    # The sweeps stay as they are: the policy layer never rewrites an arc, it
    # only checks that both arcs live on the same circle, so welding their ends
    # keeps one consistent arc geometry.
    return abs(first.sweep) > 0.0 and abs(second.sweep) > 0.0


def _effective_cluster_tolerance(cluster_tolerance_mm: float | None) -> tuple[float, str]:
    if cluster_tolerance_mm is None:
        return CLUSTER_TOLERANCE_MM, "closure_diagnostic_cluster"
    if isinstance(cluster_tolerance_mm, bool) or not isinstance(cluster_tolerance_mm, (int, float)):
        raise ValueError("closure_tolerance_mm must be a finite positive number of millimeters")
    value = float(cluster_tolerance_mm)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("closure_tolerance_mm must be a finite positive number of millimeters")
    return value, "closure_tolerance_mm"


def _arc_circle_relation(first, second) -> dict[str, Any] | None:
    """Describe circle separation for two arcs on different circles (BUG-280 P1-4)."""
    if first.kind != "arc" or second.kind != "arc":
        return None
    if first.center is None or second.center is None:
        return None
    d = _distance(first.center, second.center)
    r1 = float(first.radius)
    r2 = float(second.radius)
    r_sum = r1 + r2
    r_diff = abs(r1 - r2)
    if d > r_sum + 1e-12:
        tangency_kind = "external_disjoint"
        circle_gap_mm = d - r_sum
    elif d < r_diff - 1e-12:
        tangency_kind = "internal_disjoint"
        circle_gap_mm = r_diff - d
    else:
        tangency_kind = "intersecting_or_tangent"
        circle_gap_mm = 0.0
    return {
        "center_distance_mm": d,
        "radius_a_mm": r1,
        "radius_b_mm": r2,
        "radius_sum_mm": r_sum,
        "radius_diff_mm": r_diff,
        "circle_gap_mm": circle_gap_mm,
        "tangency_kind": tangency_kind,
    }


def _refusal_detail(
    candidate: dict[str, Any],
    reason: str,
    max_move_mm: float | None,
    circle_relation: dict[str, Any] | None,
) -> str:
    ea = candidate.get("entity_a")
    eb = candidate.get("entity_b")
    if reason == "arc_inconsistent":
        if circle_relation and circle_relation["tangency_kind"] != "intersecting_or_tangent":
            return (
                f"arcs '{ea}' (R={circle_relation['radius_a_mm']:g}) and '{eb}' "
                f"(R={circle_relation['radius_b_mm']:g}) lie on non-intersecting circles "
                f"({circle_relation['tangency_kind']}: d={circle_relation['center_distance_mm']:.10g}, "
                f"r1+r2={circle_relation['radius_sum_mm']:.10g}, "
                f"gap={circle_relation['circle_gap_mm']:.3e} mm); pass snap_endpoints=true "
                "(within max_endpoint_move_mm) or adjust the larger radius to exact tangency"
            )
        return (
            f"arcs '{ea}' and '{eb}' lie on different circles; endpoint welding requires "
            "snap_endpoints=true to refit or move endpoints onto their circle intersection"
        )
    if reason == "max_move_exceeded":
        return (
            f"required move {candidate['required_move_mm']:.3e} mm exceeds "
            f"max_endpoint_move_mm={max_move_mm:g}"
        )
    if reason == "separate_loops":
        return "endpoints belong to separate chains at the coincidence tolerance"
    if reason == "ambiguous_pair":
        return "endpoint is already paired with a closer neighbor"
    return reason


def _plan(
    entities: list[dict[str, Any]],
    max_move_mm: float | None,
    cluster_tolerance_mm: float | None = None,
    *,
    min_gap_mm: float = ARC_COINCIDENT_TOLERANCE_MM,
    overrides: dict[str, dict[str, tuple[float, float]]] | None = None,
) -> tuple[list, list[dict], list[dict], list[dict]]:
    """The shared candidate/accepted/refused decision used by every entry."""
    tolerance, _source = _effective_cluster_tolerance(cluster_tolerance_mm)
    curves, _names = _expand(entities)
    ends = _endpoints(curves, overrides)
    # BUG-159: chain through the same near-coincident tolerance used below. With
    # the old 1e-9 exact union each 3.5e-8 mm joint split the contour into a
    # separate chain, so adjacent arcs looked like separate loops.
    chain_of = _chains(curves, ends, min_gap_mm)
    # A wide weld search must not jump across an existing short edge.
    # Keep separate-loop diagnostics even for two already closed contours.
    joined = set()
    for first, neighbours in _neighbours(ends, "point", min_gap_mm):
        for second in neighbours:
            if first["curve"] != second["curve"] and (
                _distance(first["point"], second["point"]) <= min_gap_mm
            ):
                joined.add((first["curve"], first["end"]))
                joined.add((second["curve"], second["end"]))

    candidates: list[dict] = []
    for first, neighbours in _neighbours(ends, "point", tolerance):
        for second in neighbours:
            if first["curve"] == second["curve"]:
                continue
            if (
                chain_of[first["curve"]] == chain_of[second["curve"]]
                and (first["curve"], first["end"]) in joined
                and (second["curve"], second["end"]) in joined
            ):
                continue
            gap = _distance(first["point"], second["point"])
            # A candidate is a pair inside the closure diagnostic scale. The
            # 2026-11-05 live measurement showed the sketch epsilon is not the
            # coincidence tolerance, so a bound alone cannot widen this.
            if gap <= min_gap_mm or gap > tolerance:
                # An exact or near-coincident join is already one point, not a
                # candidate weld.
                continue
            candidates.append(
                {
                    "curve_a": first["curve"],
                    "curve_b": second["curve"],
                    "end_a": first["end"],
                    "end_b": second["end"],
                    "gap_mm": gap,
                    # BUG-241: the gap the caller drew, before arc normalization
                    # moved one of the endpoints onto its declared circle.
                    "requested_gap_mm": _distance(first["chain_point"], second["chain_point"]),
                    "required_move_mm": gap / 2.0,
                    "entity_a": curves[first["curve"]].name,
                    "entity_b": curves[second["curve"]].name,
                    "same_chain": chain_of[first["curve"]] == chain_of[second["curve"]],
                    "arc_consistent": _arc_consistent(
                        curves[first["curve"]], curves[second["curve"]], tolerance
                    ),
                }
            )
    candidates.sort(key=lambda entry: (entry["gap_mm"], entry["curve_a"], entry["curve_b"]))

    accepted: list[dict] = []
    refused: list[dict] = []
    used: dict[tuple[int, str], str] = {}
    for candidate in candidates:
        key_a = (candidate["curve_a"], candidate["end_a"])
        key_b = (candidate["curve_b"], candidate["end_b"])
        reason = None
        if not candidate["same_chain"]:
            reason = "separate_loops"
        elif not candidate["arc_consistent"]:
            reason = "arc_inconsistent"
        elif max_move_mm is not None and candidate["required_move_mm"] > max_move_mm:
            reason = "max_move_exceeded"
        elif key_a in used or key_b in used:
            reason = "ambiguous_pair"
        if reason is not None:
            circle_rel = (
                _arc_circle_relation(curves[candidate["curve_a"]], curves[candidate["curve_b"]])
                if reason == "arc_inconsistent"
                else None
            )
            entry = {
                **candidate,
                "reason": reason,
                "reason_detail": _refusal_detail(candidate, reason, max_move_mm, circle_rel),
            }
            if circle_rel is not None:
                entry["circle_relation"] = circle_rel
            refused.append(entry)
            continue
        used[key_a] = key_b
        used[key_b] = key_a
        accepted.append(candidate)
    return curves, candidates, accepted, refused


def _entity_named(entities: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for entity in entities:
        if entity.get("type") in ("line", "arc") and str(entity.get("name")) == name:
            return entity
    return None


#: Reasons the policy layer can prove it cannot deliver: moving the endpoint
#: would change the geometry the caller described, or the caller's own bound
#: forbids the move. These refuse the plan instead of being reported as advice.
BLOCKING_REASONS = (
    "arc_inconsistent",
    "max_move_exceeded",
    "unsupported_entity",
    "would_merge_closed_contours",
)
#: Reasons only the kernel can settle: a join wider than the exact chain union
#: between two *open* chains is a closure the native solver may or may not make.
UNRESOLVED_REASONS = ("separate_loops",)


def _closed_chains(ends: list[dict], chain_of: dict[int, int]) -> dict[int, bool]:
    """Which chains already close on themselves (every endpoint is shared)."""
    points: dict[int, list[tuple[float, float]]] = {}
    for entry in ends:
        points.setdefault(chain_of[entry["curve"]], []).append(entry["chain_point"])
    closed: dict[int, bool] = {}
    for chain, positions in points.items():
        open_ends = 0
        grid = _PointGrid(ARC_COINCIDENT_TOLERANCE_MM)
        for index, point in enumerate(positions):
            grid.insert(point, index)
        for index, point in enumerate(positions):
            shared = any(
                index != other and _distance(point, positions[other]) <= ARC_COINCIDENT_TOLERANCE_MM
                for other in grid.nearby(point)
            )
            if not shared:
                open_ends += 1
        closed[chain] = open_ends == 0 and len(positions) >= 2
    return closed


def weld_eligibility(
    entities: list[dict[str, Any]],
    max_move_mm: float | None = None,
    cluster_tolerance_mm: float | None = None,
    overrides: dict[str, dict[str, tuple[float, float]]] | None = None,
) -> dict[str, Any]:
    """Whether the policy layer can actually deliver what weld/snap promise.

    This is the single qualification shared by the admission message
    (``profile_diagnostics.validate_solid_profile``) and the submission gate
    (``prepare_operations``). Being inside ``CLUSTER_TOLERANCE_MM`` (or an
    explicit ``closure_tolerance_mm``) only makes a pair a *candidate*; a pair
    is blocked when welding it would move an arc off its circle, exceed the
    caller's bound, or bridge an already closed contour. A join between two open
    chains stays ``unresolved``: the exact chain union cannot prove it, so the
    kernel owns the answer.
    """
    tolerance, _source = _effective_cluster_tolerance(cluster_tolerance_mm)
    curves, _candidates, accepted, refused = _plan(
        entities, max_move_mm, cluster_tolerance_mm, overrides=overrides
    )
    ends = _endpoints(curves, overrides)
    chain_of = _chains(curves, ends, ARC_COINCIDENT_TOLERANCE_MM)
    closed = _closed_chains(ends, chain_of)
    blocking: list[dict] = []
    unresolved: list[dict] = []
    resolved_by_nearest: list[dict] = []
    for pair in refused:
        reason = pair["reason"]
        if not pair.get("arc_consistent", True):
            # Two arcs that are not on one circle cannot be welded without
            # moving an endpoint off its circle, whatever the chain topology
            # says; the pair is refused for geometry, not for topology.
            blocking.append({**pair, "reason": "arc_inconsistent"})
        elif reason == "separate_loops":
            if closed.get(chain_of[pair["curve_a"]], False) or closed.get(
                chain_of[pair["curve_b"]], False
            ):
                blocking.append(
                    {
                        **pair,
                        "reason": "would_merge_closed_contours",
                        "reason_detail": (
                            "welding would bridge a contour that is already closed; the two "
                            "rings must stay separate"
                        ),
                    }
                )
            else:
                unresolved.append(pair)
        elif reason == "ambiguous_pair":
            # The endpoint is welded, just to the closer partner; not a refusal.
            resolved_by_nearest.append(pair)
        elif reason in BLOCKING_REASONS:
            blocking.append(pair)
        else:
            unresolved.append(pair)
    if blocking:
        verdict = "blocked"
    elif unresolved:
        verdict = "unresolved"
    elif accepted:
        verdict = "weldable"
    else:
        verdict = "not_needed"
    moves = [pair["required_move_mm"] for pair in accepted]
    return {
        "verdict": verdict,
        "threshold_mm": tolerance,
        "candidate_pairs": len(accepted) + len(refused),
        "accepted_pairs": len(accepted),
        "blocking_pairs": len(blocking),
        "unresolved_pairs": len(unresolved),
        "resolved_by_nearest_pairs": len(resolved_by_nearest),
        "max_required_move_mm": max(moves) if moves else None,
        "max_move_mm": max_move_mm,
        "blocking": blocking[:SAMPLE_LIMIT],
        "unresolved": unresolved[:SAMPLE_LIMIT],
    }


def _pair_line(pair: dict) -> str:
    return (
        f"{pair.get('entity_a')}/{pair.get('entity_b')} gap {pair.get('gap_mm'):.3e} mm "
        f"({pair.get('reason')})"
    )


def eligibility_summary(eligibility: dict[str, Any]) -> str:
    """One sentence the caller can act on, derived from ``weld_eligibility``."""
    verdict = eligibility.get("verdict")
    if verdict == "blocked":
        reasons = sorted({pair["reason"] for pair in eligibility["blocking"]})
        sample = "; ".join(_pair_line(pair) for pair in eligibility["blocking"][:3])
        return (
            "Weld/snap cannot fix this profile: "
            f"{eligibility['blocking_pairs']} join(s) are refused for {reasons} ({sample}). "
            "Correct the geometry - both arcs on one circle, a bound that allows the move, or "
            "separate contours - instead of relying on endpoint welding."
        )
    if verdict == "unresolved":
        widest = max(pair["gap_mm"] for pair in eligibility["unresolved"])
        return (
            f"{eligibility['unresolved_pairs']} join(s) up to {widest:.3e} mm sit between two "
            f"open chains; the {EXACT_TOLERANCE_MM:.0e} mm chain union cannot prove the weld, so "
            "only endpoint_policy='weld' plus the kernel can settle it - check the job result "
            "before treating the contour as closed."
        )
    if verdict == "weldable":
        move = eligibility["max_required_move_mm"]
        return (
            f"All {eligibility['accepted_pairs']} near join(s) are weldable (largest move "
            f"{move:.3e} mm per endpoint); endpoint_policy='weld' or snap_endpoints=true can "
            "close them at submission."
        )
    return (
        f"No candidate join exists inside the {CLUSTER_TOLERANCE_MM:.0e} mm diagnostic scale, so "
        "welding cannot close this profile: the contour is structurally open (missing edge) or "
        "the seam is wider than the diagnostic scale."
    )


def _arc_current_geom(entity: dict[str, Any]) -> dict[str, Any]:
    """Read an arc entity's current (possibly already mutated) geometry."""
    cx, cy = float(entity["center"][0]), float(entity["center"][1])
    radius = float(entity["radius"])
    start_deg = float(entity["start_angle"])
    direction = int(entity.get("dir", 1))
    if entity.get("end_angle") is not None:
        end_deg = float(entity["end_angle"])
        if direction >= 0:
            sweep = (end_deg - start_deg) % 360.0
            if sweep <= 1e-12:
                sweep = 360.0
        else:
            sweep = -((start_deg - end_deg) % 360.0)
            if sweep >= -1e-12:
                sweep = -360.0
    else:
        sweep = float(entity["sweep_deg"])
        end_deg = start_deg + sweep
        direction = 1 if sweep >= 0 else -1
    start_rad = math.radians(start_deg)
    end_rad = math.radians(end_deg)
    mid_rad = math.radians(start_deg + sweep / 2.0)
    return {
        "center": (cx, cy),
        "radius": radius,
        "start_deg": start_deg,
        "end_deg": end_deg,
        "sweep_deg": sweep,
        "dir": direction,
        "start": (cx + radius * math.cos(start_rad), cy + radius * math.sin(start_rad)),
        "mid": (cx + radius * math.cos(mid_rad), cy + radius * math.sin(mid_rad)),
        "end": (cx + radius * math.cos(end_rad), cy + radius * math.sin(end_rad)),
    }


def _circle_intersections(
    c1: tuple[float, float], r1: float, c2: tuple[float, float], r2: float
) -> list[tuple[float, float]]:
    """Return 0, 1, or 2 real intersection points of two circles."""
    dx = c2[0] - c1[0]
    dy = c2[1] - c1[1]
    d = math.hypot(dx, dy)
    if d <= 1e-15:
        return []
    if d > r1 + r2 + 1e-12 or d < abs(r1 - r2) - 1e-12:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
    h_sq = r1 * r1 - a * a
    if h_sq < -1e-12:
        return []
    h = math.sqrt(max(0.0, h_sq))
    px = c1[0] + a * dx / d
    py = c1[1] + a * dy / d
    if h <= 1e-15:
        return [(px, py)]
    rx = -dy * (h / d)
    ry = dx * (h / d)
    return [(px + rx, py + ry), (px - rx, py - ry)]


def _circumcircle(
    p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]
) -> tuple[tuple[float, float], float] | None:
    """Unique circle through three non-collinear 2D points, or None if degenerate."""
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) <= 1e-18:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    if not (math.isfinite(ux) and math.isfinite(uy)):
        return None
    radius = math.hypot(ax - ux, ay - uy)
    if not math.isfinite(radius) or radius <= 0.0:
        return None
    return (ux, uy), radius


def _write_arc_angles(
    entity: dict[str, Any],
    center: tuple[float, float],
    radius: float,
    start_pt: tuple[float, float],
    mid_pt: tuple[float, float],
    end_pt: tuple[float, float],
) -> None:
    """Update an arc entity's center, radius, and angles to pass through start->mid->end."""
    cx, cy = center
    a_start = math.degrees(math.atan2(start_pt[1] - cy, start_pt[0] - cx)) % 360.0
    a_mid = math.degrees(math.atan2(mid_pt[1] - cy, mid_pt[0] - cx)) % 360.0
    a_end = math.degrees(math.atan2(end_pt[1] - cy, end_pt[0] - cx)) % 360.0
    ccw_end = (a_end - a_start) % 360.0
    ccw_mid = (a_mid - a_start) % 360.0
    direction = 1 if (0.0 < ccw_mid < ccw_end) else -1
    entity["center"] = [cx, cy]
    entity["radius"] = radius
    entity["start_angle"] = a_start
    entity["dir"] = direction
    if "sweep_deg" in entity and entity.get("end_angle") is None:
        sweep = ccw_end if direction == 1 else -((a_start - a_end) % 360.0)
        entity["sweep_deg"] = sweep
    else:
        entity["end_angle"] = a_end


def _snap_arc_endpoint_only_angle(
    entity: dict[str, Any], end_key: str, target: tuple[float, float]
) -> None:
    """Move one arc endpoint to target (already on the arc's circle) by updating only its angle."""
    geom = _arc_current_geom(entity)
    cx, cy = geom["center"]
    new_deg = math.degrees(math.atan2(target[1] - cy, target[0] - cx)) % 360.0
    if end_key == "start":
        entity["start_angle"] = new_deg
    else:
        if "sweep_deg" in entity and entity.get("end_angle") is None:
            start_deg = float(entity["start_angle"])
            if geom["dir"] >= 0:
                sweep = (new_deg - start_deg) % 360.0
            else:
                sweep = -((start_deg - new_deg) % 360.0)
            entity["sweep_deg"] = sweep
        else:
            entity["end_angle"] = new_deg


def _snap_arc_pair(
    entity_a: dict[str, Any],
    end_a: str,
    entity_b: dict[str, Any],
    end_b: str,
    bound: float,
) -> tuple[dict[str, Any] | None, str | None]:
    """FEAT-090: snap two arcs to a shared point within bound.

    1. Same circle -> angle-only midpoint on circle (zero radius delta).
    2. Intersecting circles within bound -> angle-only snap to intersection (zero radius delta).
    3. Non-intersecting near-tangent arcs -> 3-point circumcircle snap to midpoint within bound.
    """
    ga = _arc_current_geom(entity_a)
    gb = _arc_current_geom(entity_b)
    pa = ga["start"] if end_a == "start" else ga["end"]
    pb = gb["start"] if end_b == "start" else gb["end"]
    gap = _distance(pa, pb)
    mid = ((pa[0] + pb[0]) / 2.0, (pa[1] + pb[1]) / 2.0)

    # 1. Same circle: project midpoint onto shared circle, angle-only update.
    if _distance(ga["center"], gb["center"]) <= 1e-9 and abs(ga["radius"] - gb["radius"]) <= 1e-9:
        cx, cy = ga["center"]
        dm = math.hypot(mid[0] - cx, mid[1] - cy)
        if dm <= 1e-15:
            return None, "arc_snap_degenerate"
        target = (cx + ga["radius"] * (mid[0] - cx) / dm, cy + ga["radius"] * (mid[1] - cy) / dm)
        shift_a, shift_b = _distance(pa, target), _distance(pb, target)
        if max(shift_a, shift_b) > bound:
            return None, "arc_snap_out_of_bound"
        _snap_arc_endpoint_only_angle(entity_a, end_a, target)
        _snap_arc_endpoint_only_angle(entity_b, end_b, target)
        return {
            "anchor": "arc_same_circle",
            "point": [target[0], target[1]],
            "shift_a_mm": shift_a,
            "shift_b_mm": shift_b,
            "radius_delta_a_mm": 0.0,
            "radius_delta_b_mm": 0.0,
            "gap_mm": gap,
        }, None

    # 2. Intersecting different circles: angle-only update if intersection is within bound.
    intersections = _circle_intersections(ga["center"], ga["radius"], gb["center"], gb["radius"])
    if intersections:
        best = min(intersections, key=lambda pt: _distance(pt, mid))
        shift_a, shift_b = _distance(pa, best), _distance(pb, best)
        if max(shift_a, shift_b) <= bound:
            _snap_arc_endpoint_only_angle(entity_a, end_a, best)
            _snap_arc_endpoint_only_angle(entity_b, end_b, best)
            return {
                "anchor": "arc_intersection",
                "point": [best[0], best[1]],
                "shift_a_mm": shift_a,
                "shift_b_mm": shift_b,
                "radius_delta_a_mm": 0.0,
                "radius_delta_b_mm": 0.0,
                "gap_mm": gap,
            }, None

    # 3. Near-tangent / micro-gap non-intersecting circles: 3-point circumcircle through midpoint.
    target = mid
    shift_a, shift_b = _distance(pa, target), _distance(pb, target)
    if max(shift_a, shift_b) > bound:
        return None, "arc_snap_out_of_bound"
    qa = ga["end"] if end_a == "start" else ga["start"]
    qb = gb["end"] if end_b == "start" else gb["start"]
    ca = _circumcircle(
        target if end_a == "start" else qa, ga["mid"], qa if end_a == "start" else target
    )
    cb = _circumcircle(
        target if end_b == "start" else qb, gb["mid"], qb if end_b == "start" else target
    )
    if ca is None or cb is None:
        return None, "arc_snap_degenerate"
    (cax, cay), ra_new = ca
    (cbx, cby), rb_new = cb
    da_r = abs(ra_new - ga["radius"])
    db_r = abs(rb_new - gb["radius"])
    radius_limit = max(1e-3, 1000.0 * max(gap, bound))
    if max(da_r, db_r) > radius_limit:
        return None, "arc_snap_radius_drift_exceeded"
    _write_arc_angles(
        entity_a,
        (cax, cay),
        ra_new,
        target if end_a == "start" else qa,
        ga["mid"],
        qa if end_a == "start" else target,
    )
    _write_arc_angles(
        entity_b,
        (cbx, cby),
        rb_new,
        target if end_b == "start" else qb,
        gb["mid"],
        qb if end_b == "start" else target,
    )
    return {
        "anchor": "arc_three_point",
        "point": [target[0], target[1]],
        "shift_a_mm": shift_a,
        "shift_b_mm": shift_b,
        "radius_delta_a_mm": da_r,
        "radius_delta_b_mm": db_r,
        "gap_mm": gap,
    }, None


def _snap_entities(
    entities: list[dict[str, Any]],
    curves: list,
    accepted: list[dict],
    *,
    max_move_mm: float | None = None,
    tolerance_mm: float = CLUSTER_TOLERANCE_MM,
) -> tuple[list[dict[str, Any]], list[dict], str | None]:
    """Rewrite accepted line and arc endpoints to one shared point (FEAT-090).

    Two lines meet at the midpoint. A line-arc pair anchors the line to the arc's
    current endpoint. Two arcs snap by angle-only intersection when available, or
    by bounded 3-point circumcircle refit through the midpoint. Expanded rectangle
    or polyline segments remain refused because the rewrite cannot address them.
    """
    result = copy.deepcopy(entities)
    applied: list[dict] = []
    effective_bound = max_move_mm if max_move_mm is not None else tolerance_mm
    for pair in accepted:
        first = curves[pair["curve_a"]]
        second = curves[pair["curve_b"]]
        entity_a = _entity_named(result, pair["entity_a"])
        entity_b = _entity_named(result, pair["entity_b"])
        if entity_a is None or entity_b is None:
            return result, applied, "entity_not_snappable"
        if first.kind == "arc" and second.kind == "arc":
            arc_res, err = _snap_arc_pair(
                entity_a, pair["end_a"], entity_b, pair["end_b"], effective_bound
            )
            if err is not None or arc_res is None:
                return result, applied, err or "arc_pair_not_snappable"
            applied.append(
                {
                    "entity_a": pair["entity_a"],
                    "entity_b": pair["entity_b"],
                    "end_a": pair["end_a"],
                    "end_b": pair["end_b"],
                    **arc_res,
                }
            )
            continue
        if first.kind == "arc":
            ga = _arc_current_geom(entity_a)
            point_a = ga["start"] if pair["end_a"] == "start" else ga["end"]
        else:
            raw_a = entity_a[pair["end_a"]]
            point_a = (float(raw_a[0]), float(raw_a[1]))
        if second.kind == "arc":
            gb = _arc_current_geom(entity_b)
            point_b = gb["start"] if pair["end_b"] == "start" else gb["end"]
        else:
            raw_b = entity_b[pair["end_b"]]
            point_b = (float(raw_b[0]), float(raw_b[1]))
        if first.kind == "arc":
            target, anchor = point_a, "a"
        elif second.kind == "arc":
            target, anchor = point_b, "b"
        else:
            target = ((point_a[0] + point_b[0]) / 2.0, (point_a[1] + point_b[1]) / 2.0)
            anchor = "midpoint"
        shift_a = _distance(point_a, target)
        shift_b = _distance(point_b, target)
        if first.kind != "arc":
            entity_a[pair["end_a"]] = [target[0], target[1]]
        if second.kind != "arc":
            entity_b[pair["end_b"]] = [target[0], target[1]]
        applied.append(
            {
                "entity_a": pair["entity_a"],
                "entity_b": pair["entity_b"],
                "end_a": pair["end_a"],
                "end_b": pair["end_b"],
                "gap_mm": pair["gap_mm"],
                "anchor": anchor,
                "shift_a_mm": shift_a,
                "shift_b_mm": shift_b,
                "point": [target[0], target[1]],
            }
        )
    return result, applied, None


def _open_chain_snap_pairs(
    curves: list,
    accepted: list[dict],
    refused: list[dict],
    max_move_mm: float | None,
    *,
    allow_arc_snap: bool = False,
    min_gap_mm: float = ARC_COINCIDENT_TOLERANCE_MM,
    overrides: dict[str, dict[str, tuple[float, float]]] | None = None,
) -> list[dict]:
    """Select unambiguous open-chain pairs for explicit snap_endpoints requests.

    A profile with more than one micro-gap (for example several arc-line or
    arc-arc seams) splits into separate open chains under the exact union. When
    the caller explicitly requests ``snap_endpoints=True``, bridge open chains
    greedily by smallest gap while refusing any pair that touches an already
    closed contour or exceeds ``max_move_mm``.
    """
    ends = _endpoints(curves, overrides)
    chain_of = _chains(curves, ends, min_gap_mm)
    closed = _closed_chains(ends, chain_of)
    used: set[tuple[int, str]] = set()
    for pair in accepted:
        used.add((pair["curve_a"], pair["end_a"]))
        used.add((pair["curve_b"], pair["end_b"]))
    extra: list[dict] = []
    for pair in refused:
        reason = pair.get("reason")
        if reason == "arc_inconsistent":
            if not allow_arc_snap:
                continue
        elif reason == "separate_loops":
            if not allow_arc_snap and not pair.get("arc_consistent", True):
                continue
        else:
            continue
        if max_move_mm is not None and pair["required_move_mm"] > max_move_mm:
            continue
        # BUG-280 (P1-4): an intra-chain arc_inconsistent pair is already on the
        # same chain (typically opened by arc endpoint normalization); only
        # separate_loops needs the closed-chain guard so we do not bridge two
        # distinct closed rings.
        if reason == "separate_loops" and (
            closed.get(chain_of[pair["curve_a"]], False)
            or closed.get(chain_of[pair["curve_b"]], False)
        ):
            continue
        key_a = (pair["curve_a"], pair["end_a"])
        key_b = (pair["curve_b"], pair["end_b"])
        if key_a in used or key_b in used:
            continue
        used.add(key_a)
        used.add(key_b)
        extra.append(pair)
    return extra


def prepare_endpoint_weld(
    entities: list[dict[str, Any]],
    *,
    policy: str = "report",
    max_move_mm: float | None = None,
    snap: bool = False,
    cluster_tolerance_mm: float | None = None,
    overrides: dict[str, dict[str, tuple[float, float]]] | None = None,
    normalization: dict[str, Any] | None = None,
    cocircular: dict[str, Any] | None = None,
    arc_reseat: dict[str, Any] | None = None,
    arc_input_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe which endpoint pairs may be welded.

    With ``snap=False`` no geometry moves. With ``snap=True`` an accepted
    line-line pair meets at the midpoint and a line-arc pair moves the line to
    the arc endpoint; the rewritten copy is returned privately for submission
    and the published receipt records every pair, gap and shift. In both cases
    the native solver still owns its own coincidence check.

    The receipt is the frozen contract: policy, whether anything was applied,
    the threshold and its source, the candidate and accepted pair counts, the
    largest move the pairs would need, the failure reason and a bounded sample
    of the pairs. ``requested_geometry`` is what the caller sent; the actual
    geometry stays ``None`` until the native solver reports it.

    BUG-241: ``overrides`` carries the endpoints the caller requested for an
    arc whose normalization moved them onto the declared circle, ``normalization``
    is that move's own record and ``cocircular`` is the co-circular receipt.
    ``max_geometry_move_mm`` is the largest move any of the three applied.
    """
    if policy not in POLICIES:
        raise ValueError(f"endpoint_policy must be one of {', '.join(POLICIES)}")
    if max_move_mm is not None:
        if not isinstance(max_move_mm, (int, float)) or isinstance(max_move_mm, bool):
            raise ValueError("max_move_mm must be a number")
        if not math.isfinite(float(max_move_mm)) or max_move_mm <= 0.0:
            raise ValueError("max_move_mm must be a finite number greater than 0")
    tolerance, tolerance_source = _effective_cluster_tolerance(cluster_tolerance_mm)

    min_gap = EXACT_TOLERANCE_MM if snap else ARC_COINCIDENT_TOLERANCE_MM
    curves, candidates, accepted, refused = _plan(
        entities, max_move_mm, cluster_tolerance_mm, min_gap_mm=min_gap, overrides=overrides
    )

    receipt: dict[str, Any] = {
        "policy": policy,
        "applied": False,
        "applied_by": None,
        "native_applied": False,
        "threshold_mm": tolerance,
        "threshold_source": tolerance_source,
        "kernel_weld_bound_mm": EXACT_TOLERANCE_MM,
        "kernel_weld_bound_source": "creo_mechdog.profile_diagnostics.EXACT_TOLERANCE_MM",
        "observed_kernel_weld_mm": OBSERVED_KERNEL_WELD_MM,
        "candidate_pairs": len(candidates),
        "accepted_pairs": len(accepted),
        "welded_pairs": 0,
        "refused_pairs": len(refused),
        "max_move_mm": None,
        "max_residual_mm": None,
        "failure_reason": None,
        "pairs": [],
        "refused": [],
        # The weld plan names the entities and the endpoints, so the native
        # side can regularise exactly these coordinates before it writes them.
        "weld_plan": [
            {
                "a": {"entity": candidate["entity_a"], "point": candidate["end_a"]},
                "b": {"entity": candidate["entity_b"], "point": candidate["end_b"]},
                "gap_mm": candidate["gap_mm"],
                "required_move_mm": candidate["required_move_mm"],
            }
            for candidate in accepted[:WELD_PLAN_LIMIT]
        ],
        "requested_geometry": {"entity_count": len(entities), "curve_count": len(curves)},
        "actual_geometry": None,
        # BUG-241: the two moves that happen outside the endpoint pairing, plus
        # the largest move any of the sources applied.
        "arc_endpoint_normalization": normalization,
        "cocircular": cocircular,
        # BUG-242/#4: the explicit endpoint-fixed arc re-seat and the requested
        # arc audit that motivated it, so input corrections stay traceable.
        "arc_reseat": arc_reseat,
        "arc_input_audit": arc_input_audit,
        "max_geometry_move_mm": 0.0,
        "note": (
            "Python reports the pairing evidence only; the native solver owns the "
            "coincidence, so applied stays false until the kernel reports it"
        ),
    }
    if accepted:
        receipt["max_move_mm"] = max(entry["required_move_mm"] for entry in accepted)
    receipt["pairs"] = [
        {
            "curve_a": entry["curve_a"],
            "curve_b": entry["curve_b"],
            "end_a": entry["end_a"],
            "end_b": entry["end_b"],
            "entity_a": entry["entity_a"],
            "entity_b": entry["entity_b"],
            "gap_mm": entry["gap_mm"],
            "required_move_mm": entry["required_move_mm"],
        }
        for entry in accepted[:SAMPLE_LIMIT]
    ]
    receipt["refused"] = [
        {
            "curve_a": entry["curve_a"],
            "curve_b": entry["curve_b"],
            "entity_a": entry.get("entity_a"),
            "entity_b": entry.get("entity_b"),
            "end_a": entry.get("end_a"),
            "end_b": entry.get("end_b"),
            "gap_mm": entry["gap_mm"],
            "reason": entry["reason"],
            **({"reason_detail": entry["reason_detail"]} if entry.get("reason_detail") else {}),
            **(
                {"circle_relation": entry["circle_relation"]}
                if entry.get("circle_relation")
                else {}
            ),
        }
        for entry in refused[:SAMPLE_LIMIT]
    ]
    # DEV-077/R01: an explicit snap request rewrites the caller's line
    # endpoints before the payload leaves Python, so the receipt states that
    # this time Python did move the geometry and names every pair, gap and
    # shift. The native solver still owns its own coincidence work.
    receipt["snap"] = {
        "requested": bool(snap),
        "applied": False,
        "failure_reason": None,
        "rule": None,
        "max_shift_mm": None,
        "residual_max_mm": None,
        "pairs": [],
    }
    if snap:
        if policy == "reject":
            raise ValueError("snap_endpoints cannot be combined with endpoint_policy=reject")
        snap_pairs = accepted + _open_chain_snap_pairs(
            curves,
            accepted,
            refused,
            max_move_mm,
            allow_arc_snap=True,
            min_gap_mm=min_gap,
            overrides=overrides,
        )
        if snap_pairs:
            snapped, applied_pairs, failure = _snap_entities(
                entities,
                curves,
                snap_pairs,
                max_move_mm=max_move_mm,
                tolerance_mm=tolerance,
            )
            if failure is not None:
                receipt["snap"]["failure_reason"] = failure
            else:
                # The rewritten profile no longer carries the requested arc
                # endpoints, so the residual check pairs the built points.
                residual_plan = _plan(
                    snapped, max_move_mm, cluster_tolerance_mm, min_gap_mm=min_gap
                )
                residual = residual_plan[2] + _open_chain_snap_pairs(
                    residual_plan[0],
                    residual_plan[2],
                    residual_plan[3],
                    max_move_mm,
                    allow_arc_snap=True,
                    min_gap_mm=min_gap,
                )
                rules = sorted({entry["anchor"] for entry in applied_pairs})
                radius_deltas = [
                    max(
                        entry.get("radius_delta_a_mm", 0.0),
                        entry.get("radius_delta_b_mm", 0.0),
                    )
                    for entry in applied_pairs
                ]
                receipt["snap"].update(
                    {
                        "applied": True,
                        "rule": "+".join(rules),
                        "pairs": applied_pairs[:SAMPLE_LIMIT],
                        "applied_pair_count": len(applied_pairs),
                        "max_shift_mm": max(
                            max(entry["shift_a_mm"], entry["shift_b_mm"]) for entry in applied_pairs
                        ),
                        "max_radius_delta_mm": max(radius_deltas) if radius_deltas else 0.0,
                        "residual_max_mm": (
                            max(entry["gap_mm"] for entry in residual) if residual else 0.0
                        ),
                    }
                )
                receipt["applied"] = True
                receipt["applied_by"] = "python_request_rewrite"
                receipt["actual_geometry"] = {
                    "entity_count": len(snapped),
                    "max_endpoint_shift_mm": receipt["snap"]["max_shift_mm"],
                    "max_radius_delta_mm": receipt["snap"]["max_radius_delta_mm"],
                }
                receipt["note"] = (
                    "Python rewrote the accepted line/arc endpoints into shared points before "
                    "submission; the native solver still owns its own coincidence check"
                )
                receipt["_snapped_entities"] = snapped
        elif refused:
            blocking_refused = [
                entry
                for entry in refused
                if entry.get("reason")
                in ("arc_inconsistent", "max_move_exceeded", "unsupported_entity")
            ]
            if blocking_refused:
                reasons = sorted({str(entry["reason"]) for entry in blocking_refused})
                reason_code = "all_candidate_pairs_refused:" + ",".join(reasons)
                receipt["failure_reason"] = reason_code
    if policy == "reject" and accepted:
        receipt["failure_reason"] = "endpoint_pairs_present"
        receipt["would_reject"] = True
    else:
        receipt["would_reject"] = False
    applied_moves = [
        value
        for value in (
            (normalization or {}).get("max_move_mm"),
            (cocircular or {}).get("max_move_mm") if (cocircular or {}).get("applied") else None,
            (arc_reseat or {}).get("max_change_mm") if (arc_reseat or {}).get("applied") else None,
            receipt["snap"].get("max_shift_mm"),
        )
        if isinstance(value, (int, float))
    ]
    receipt["max_geometry_move_mm"] = max(applied_moves) if applied_moves else 0.0
    return receipt


SKETCH_OPS = ("sketch", "airfoil_sketch", "update_sketch_geometry")


def _endpoint_overrides(
    operation: dict[str, Any],
) -> dict[str, dict[str, tuple[float, float]]]:
    """Requested arc endpoints that arc normalization moved (BUG-241)."""
    record = operation.get("arc_endpoint_normalization")
    overrides: dict[str, dict[str, tuple[float, float]]] = {}
    if not isinstance(record, dict):
        return overrides
    for entry in record.get("entities", []):
        if not isinstance(entry, dict):
            continue
        name = entry.get("entity")
        if not isinstance(name, str):
            continue
        points: dict[str, tuple[float, float]] = {}
        for end in ("start", "end"):
            requested = entry.get(f"requested_{end}")
            if isinstance(requested, list) and len(requested) == 2:
                points[end] = (float(requested[0]), float(requested[1]))
        if points:
            overrides[name] = points
    return overrides


def _cocircular_bound(max_move_mm: float | None, pair_tolerance_mm: float) -> float:
    """The caller's own per-endpoint bound, or the pair scale it implies."""
    return float(max_move_mm) if max_move_mm is not None else float(pair_tolerance_mm)


def _referenced_entities(operation: dict) -> set[str]:
    return {
        ref["entity"]
        for group in ("dimensions", "constraints")
        for item in operation.get(group) or ()
        for ref in item.get("refs") or ()
        if isinstance(ref, dict) and isinstance(ref.get("entity"), str)
    }


def _tangent_bridge(arcs: list[dict], p0: tuple, p1: tuple, length: float) -> bool:
    """A line tangent to separate arcs at its two ends is part of the profile."""
    if length <= ARC_COINCIDENT_TOLERANCE_MM:
        return False
    dx, dy = (p1[0] - p0[0]) / length, (p1[1] - p0[1]) / length
    matches: list[set[int]] = [set(), set()]
    for index, arc in enumerate(arcs):
        cx, cy = arc["center"]
        for side, (x, y) in enumerate((p0, p1)):
            if abs((x - cx) * dx + (y - cy) * dy) > ARC_COINCIDENT_TOLERANCE_MM:
                continue
            if (
                min(_distance((x, y), arc[k]) for k in ("start", "end"))
                <= ARC_COINCIDENT_TOLERANCE_MM
            ):
                matches[side].add(index)
    return bool(matches[0] and matches[1] and len(matches[0] | matches[1]) >= 2)


def _repair_degenerate_segments(
    entities: list[dict[str, Any]],
    tolerance_mm: float,
    *,
    protected: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """FEAT-197: Remove near-zero-length non-construction line segments and bridge neighbors.

    Imported CAD sketches (such as TXT P17 n5 segment l7, length 0.000175 mm)
    often contain microscopic degenerate line segments left over from upstream
    export rounding. Removing any non-construction line shorter than
    ``tolerance_mm`` and welding adjacent line endpoints onto the collapsed
    junction avoids ``SKETCH_DUPLICATE_VERTEX`` / ``0 closed contour`` failures
    without altering valid geometry.
    """
    if not isinstance(entities, list) or len(entities) < 2 or tolerance_mm <= 0.0:
        return entities, []

    arcs = None
    degenerate_indices: list[tuple[int, float, tuple[float, float], tuple[float, float]]] = []
    for idx, ent in enumerate(entities):
        if not isinstance(ent, dict) or ent.get("construction"):
            continue
        if ent.get("type") != "line":
            continue
        start = ent.get("start")
        end = ent.get("end")
        if (
            not isinstance(start, (list, tuple))
            or not isinstance(end, (list, tuple))
            or len(start) != 2
            or len(end) != 2
        ):
            continue
        p0 = (float(start[0]), float(start[1]))
        p1 = (float(end[0]), float(end[1]))
        seg_len = _distance(p0, p1)
        if seg_len <= tolerance_mm:
            if protected and ent.get("name") in protected:
                continue
            if arcs is None:
                arcs = [
                    _arc_current_geom(e)
                    for e in entities
                    if isinstance(e, dict)
                    and e.get("type") == "arc"
                    and not e.get("construction")
                    and "center" in e
                    and "start_angle" in e
                ]
            if _tangent_bridge(arcs, p0, p1, seg_len):
                continue
            degenerate_indices.append((idx, seg_len, p0, p1))

    if not degenerate_indices:
        return entities, []

    drop_set = {idx for idx, _, _, _ in degenerate_indices}
    repaired = [copy.deepcopy(ent) for i, ent in enumerate(entities) if i not in drop_set]
    removed: list[dict[str, Any]] = []

    for idx, seg_len, p0, p1 in degenerate_indices:
        mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
        # Prefer an adjacent arc's exact endpoint as the bridge target so arc
        # center/radius consistency is never disturbed.
        target = mid
        for ent in repaired:
            if not isinstance(ent, dict) or ent.get("construction") or ent.get("type") != "arc":
                continue
            for key in ("start", "end"):
                pt = ent.get(key)
                if isinstance(pt, (list, tuple)) and len(pt) == 2:
                    ap = (float(pt[0]), float(pt[1]))
                    if _distance(ap, p0) <= tolerance_mm or _distance(ap, p1) <= tolerance_mm:
                        target = ap
                        break

        bridged: list[str] = []
        adjacent_arcs: list[dict[str, Any]] = []
        for ent in repaired:
            if not isinstance(ent, dict) or ent.get("construction"):
                continue
            etype = ent.get("type")
            if etype == "arc":
                for key in ("start", "end"):
                    pt = ent.get(key)
                    if isinstance(pt, (list, tuple)) and len(pt) == 2:
                        ap = (float(pt[0]), float(pt[1]))
                        dist_target = _distance(ap, target)
                        if _distance(ap, p0) <= tolerance_mm or _distance(ap, p1) <= tolerance_mm:
                            adjacent_arcs.append(
                                {
                                    "name": str(ent.get("name", "?")),
                                    "end": key,
                                    "residual_to_target_mm": round(dist_target, 9),
                                }
                            )
            elif etype == "line":
                for key in ("start", "end"):
                    pt = ent.get(key)
                    if isinstance(pt, (list, tuple)) and len(pt) == 2:
                        lp = (float(pt[0]), float(pt[1]))
                        if _distance(lp, p0) <= tolerance_mm or _distance(lp, p1) <= tolerance_mm:
                            ent[key] = [target[0], target[1]]
                            bridged.append(f"{ent.get('name', '?')}.{key}")
            elif etype in ("polyline", "spline", "b_spline"):
                pts_key = (
                    "control_points"
                    if etype == "b_spline" and isinstance(ent.get("control_points"), list)
                    else "points"
                )
                pts = ent.get(pts_key)
                if isinstance(pts, list) and len(pts) >= 2:
                    for end_idx, end_tag in ((0, "start"), (len(pts) - 1, "end")):
                        pt = pts[end_idx]
                        if isinstance(pt, (list, tuple)) and len(pt) == 2:
                            lp = (float(pt[0]), float(pt[1]))
                            if (
                                _distance(lp, p0) <= tolerance_mm
                                or _distance(lp, p1) <= tolerance_mm
                            ):
                                pts[end_idx] = [target[0], target[1]]
                                bridged.append(f"{ent.get('name', '?')}.{end_tag}")

        entry: dict[str, Any] = {
            "name": str(entities[idx].get("name", f"entity_{idx}")),
            "length_mm": round(seg_len, 9),
            "collapsed_to": [round(target[0], 9), round(target[1], 9)],
            "bridged_endpoints": bridged,
        }
        if adjacent_arcs:
            entry["adjacent_arcs"] = adjacent_arcs
            entry["max_arc_residual_mm"] = round(
                max(a["residual_to_target_mm"] for a in adjacent_arcs), 9
            )
        removed.append(entry)

    return repaired, removed


def unify_bspline_shared_vertices(
    entities: list[dict[str, Any]],
    tolerance_mm: float,
    max_move_mm: float | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """BUG-165: Unify shared vertices / micro-gaps involving b_spline or spline entities.

    Clusters non-construction endpoints within ``tolerance_mm`` across ``b_spline``,
    ``spline`` (open), ``line``, and ``arc`` entities (including self-closing
    ``b_spline`` start/end pairs). Any cluster touching at least one ``b_spline``
    or ``spline`` is unified onto a single shared point (anchored to any ``arc``
    endpoint in the cluster so arc circle geometry is never disturbed). Clusters
    exceeding ``max_move_mm`` are left untouched and reported in ``skipped`` for
    pre-failure diagnostics.
    """
    receipt: dict[str, Any] = {
        "applied": False,
        "tolerance_mm": float(tolerance_mm),
        "max_move_mm": float(max_move_mm) if max_move_mm is not None else None,
        "merged_cluster_count": 0,
        "self_closed_entities": [],
        "max_shift_mm": 0.0,
        "merged_clusters": [],
        "skipped": [],
    }
    if not isinstance(entities, list) or not entities or tolerance_mm <= 0.0:
        return entities, receipt

    has_spline = any(
        isinstance(e, dict)
        and not e.get("construction")
        and e.get("type") in ("b_spline", "spline")
        for e in entities
    )
    if not has_spline:
        return entities, receipt

    ends: list[dict[str, Any]] = []
    for idx, ent in enumerate(entities):
        if not isinstance(ent, dict) or ent.get("construction"):
            continue
        etype = ent.get("type")
        ename = str(ent.get("name") or f"{etype}_{idx}")
        if etype == "b_spline":
            cpts = ent.get("control_points")
            if isinstance(cpts, list) and len(cpts) >= 2:
                p0 = (float(cpts[0][0]), float(cpts[0][1]))
                p1 = (float(cpts[-1][0]), float(cpts[-1][1]))
                ends.append(
                    {
                        "idx": idx,
                        "name": ename,
                        "type": etype,
                        "end": "start",
                        "point": p0,
                        "fixed": False,
                    }
                )
                ends.append(
                    {
                        "idx": idx,
                        "name": ename,
                        "type": etype,
                        "end": "end",
                        "point": p1,
                        "fixed": False,
                    }
                )
        elif etype == "spline" and not ent.get("closed"):
            pts = ent.get("points")
            if isinstance(pts, list) and len(pts) >= 2:
                p0 = (float(pts[0][0]), float(pts[0][1]))
                p1 = (float(pts[-1][0]), float(pts[-1][1]))
                ends.append(
                    {
                        "idx": idx,
                        "name": ename,
                        "type": etype,
                        "end": "start",
                        "point": p0,
                        "fixed": False,
                    }
                )
                ends.append(
                    {
                        "idx": idx,
                        "name": ename,
                        "type": etype,
                        "end": "end",
                        "point": p1,
                        "fixed": False,
                    }
                )
        elif etype == "line":
            s_pt, e_pt = ent.get("start"), ent.get("end")
            if (
                isinstance(s_pt, (list, tuple))
                and isinstance(e_pt, (list, tuple))
                and len(s_pt) == 2
                and len(e_pt) == 2
            ):
                ends.append(
                    {
                        "idx": idx,
                        "name": ename,
                        "type": etype,
                        "end": "start",
                        "point": (float(s_pt[0]), float(s_pt[1])),
                        "fixed": False,
                    }
                )
                ends.append(
                    {
                        "idx": idx,
                        "name": ename,
                        "type": etype,
                        "end": "end",
                        "point": (float(e_pt[0]), float(e_pt[1])),
                        "fixed": False,
                    }
                )
        elif etype == "arc":
            try:
                ga = _arc_current_geom(ent)
            except (KeyError, TypeError, ValueError):
                continue
            ends.append(
                {
                    "idx": idx,
                    "name": ename,
                    "type": etype,
                    "end": "start",
                    "point": ga["start"],
                    "fixed": True,
                }
            )
            ends.append(
                {
                    "idx": idx,
                    "name": ename,
                    "type": etype,
                    "end": "end",
                    "point": ga["end"],
                    "fixed": True,
                }
            )

    if len(ends) < 2:
        return entities, receipt

    repaired = copy.deepcopy(entities)
    visited = [False] * len(ends)
    max_shift_overall = 0.0

    for i in range(len(ends)):
        if visited[i]:
            continue
        cluster = [i]
        visited[i] = True
        head = 0
        while head < len(cluster):
            cur = ends[cluster[head]]
            head += 1
            for j in range(len(ends)):
                if visited[j]:
                    continue
                if _distance(cur["point"], ends[j]["point"]) <= tolerance_mm:
                    visited[j] = True
                    cluster.append(j)
        if len(cluster) < 2:
            continue
        if not any(ends[c]["type"] in ("b_spline", "spline") for c in cluster):
            continue

        # Measure pairwise spread in this cluster
        max_gap = 0.0
        for a_i in range(len(cluster)):
            for b_i in range(a_i + 1, len(cluster)):
                d = _distance(ends[cluster[a_i]]["point"], ends[cluster[b_i]]["point"])
                if d > max_gap:
                    max_gap = d
        if max_gap == 0.0:
            continue

        fixed_members = [ends[c] for c in cluster if ends[c]["fixed"]]
        if fixed_members:
            target = fixed_members[0]["point"]
        else:
            tx = sum(ends[c]["point"][0] for c in cluster) / len(cluster)
            ty = sum(ends[c]["point"][1] for c in cluster) / len(cluster)
            target = (tx, ty)

        shifts = [_distance(ends[c]["point"], target) for c in cluster if not ends[c]["fixed"]]
        cluster_max_shift = max(shifts) if shifts else 0.0
        member_tags = [f"{ends[c]['name']}.{ends[c]['end']}" for c in cluster]

        if max_move_mm is not None and cluster_max_shift > max_move_mm:
            receipt["skipped"].append(
                {
                    "members": member_tags,
                    "gap_mm": max_gap,
                    "required_move_mm": cluster_max_shift,
                    "reason": "max_move_exceeded",
                    "hint": (
                        f"B-spline vertex cluster ({', '.join(member_tags)}) has gap "
                        f"{max_gap:.3e} mm (requires {cluster_max_shift:.3e} mm shift > "
                        f"max_endpoint_move_mm={max_move_mm:g}); raise max_endpoint_move_mm "
                        "or fix endpoint coordinates."
                    ),
                }
            )
            continue

        moved_any = False
        for c in cluster:
            if ends[c]["fixed"]:
                continue
            ent = repaired[ends[c]["idx"]]
            if ends[c]["type"] == "b_spline":
                cpts = ent["control_points"]
                if ends[c]["end"] == "start":
                    cpts[0] = [target[0], target[1]]
                else:
                    cpts[-1] = [target[0], target[1]]
                moved_any = True
            elif ends[c]["type"] == "spline":
                pts = ent["points"]
                if ends[c]["end"] == "start":
                    pts[0] = [target[0], target[1]]
                else:
                    pts[-1] = [target[0], target[1]]
                moved_any = True
            elif ends[c]["type"] == "line":
                ent[ends[c]["end"]] = [target[0], target[1]]
                moved_any = True

        if moved_any:
            unique_names = {ends[c]["name"] for c in cluster}
            if len(unique_names) == 1:
                receipt["self_closed_entities"].append(next(iter(unique_names)))
            if cluster_max_shift > max_shift_overall:
                max_shift_overall = cluster_max_shift
            receipt["merged_clusters"].append(
                {
                    "members": member_tags,
                    "gap_mm": max_gap,
                    "max_shift_mm": cluster_max_shift,
                    "target": [target[0], target[1]],
                }
            )

    if receipt["merged_clusters"]:
        receipt["applied"] = True
        receipt["merged_cluster_count"] = len(receipt["merged_clusters"])
        receipt["max_shift_mm"] = max_shift_overall
        receipt["merged_clusters"] = receipt["merged_clusters"][:SAMPLE_LIMIT]
    receipt["skipped"] = receipt["skipped"][:SAMPLE_LIMIT]
    return repaired, receipt


def prepare_operations(operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Refuse a profile the policy rejects, before a job exists.

    "reject" refuses the plan when the requested endpoints could be welded;
    "report" rewrites only sub-micrometre (<= AUTO_MICRO_GAP_SNAP_MM) seams and
    reports them, while wider pairs and explicitly requested welding keep the
    documented policy behaviour. The receipt itself is published with the job
    result, not here, so the plan payload stays the caller's.

    BUG-241: an arc endpoint the normaliser moved onto its declared circle is
    paired against the point the caller drew, so a neighbour follows the arc
    instead of opening a seam nobody can see. With an explicit
    ``snap_endpoints`` request the near-co-circular arcs are also unified onto
    one circle first; without it the co-circular plan is reported and nothing
    moves.
    """
    for operation in operations:
        if operation.get("op") not in SKETCH_OPS:
            continue
        policy = operation.get("endpoint_policy", "report")
        snap = bool(operation.get("snap_endpoints"))
        cluster_tol = operation.get("closure_tolerance_mm")
        max_move = operation.get("max_endpoint_move_mm")
        if policy == "weld" and max_move is None:
            max_move = 0.01
            operation["max_endpoint_move_mm"] = max_move
        entities = operation.get("entities", [])
        repair_degen = bool(operation.get("repair_degenerate_segments"))
        allow_auto_degen = policy != "reject" and not (
            max_move is not None and float(max_move) == 0.0
        )
        if isinstance(entities, list) and entities and (repair_degen or allow_auto_degen):
            if repair_degen:
                degen_tol = max(
                    float(max_move) if max_move is not None else 0.0,
                    float(cluster_tol) if cluster_tol is not None else 0.0,
                    0.01,
                )
            elif snap and max_move is not None:
                degen_tol = max(float(max_move), AUTO_DEGENERATE_SEGMENT_MM)
            else:
                degen_tol = AUTO_DEGENERATE_SEGMENT_MM
            repaired_entities, removed_degen = _repair_degenerate_segments(
                entities, degen_tol, protected=_referenced_entities(operation)
            )
            if removed_degen:
                operation["entities"] = entities = repaired_entities
                max_arc_residual = max(
                    (float(r.get("max_arc_residual_mm", 0.0)) for r in removed_degen),
                    default=0.0,
                )
                arc_drift_warning = max_arc_residual > 0.0
                operation["degenerate_segment_repair"] = {
                    "applied": True,
                    "tolerance_mm": degen_tol,
                    "removed_count": len(removed_degen),
                    "removed_degenerate_segments": removed_degen,
                    "arc_drift_warning": arc_drift_warning,
                    "max_arc_residual_mm": round(max_arc_residual, 9),
                }
                warnings = list(operation.get("sketch_warnings") or [])
                warn_msg = (
                    f"Removed {len(removed_degen)} near-zero-length line segment(s) "
                    f"(<= {degen_tol:g} mm) and bridged adjacent endpoints: "
                    + ", ".join(r["name"] for r in removed_degen)
                )
                if arc_drift_warning:
                    warn_msg += (
                        f" (adjacent arc pair residual up to {max_arc_residual:g} mm; "
                        "may introduce micrometre-level arc radius/volume drift)"
                    )
                warnings.append(
                    {
                        "code": "DEGENERATE_SEGMENT_REMOVED",
                        "message": warn_msg,
                        "removed_degenerate_segments": removed_degen,
                        "arc_drift_warning": arc_drift_warning,
                        "max_arc_residual_mm": round(max_arc_residual, 9),
                    }
                )
                operation["sketch_warnings"] = warnings
        if isinstance(entities, list) and entities:
            micro_upper = (
                min(float(max_move), 0.05)
                if max_move is not None and 0.0 < float(max_move) <= 0.05
                else 0.02
            )
            micro_segs: list[tuple[str, float]] = []
            for ent in entities:
                if not isinstance(ent, dict) or ent.get("construction"):
                    continue
                if ent.get("type") != "line":
                    continue
                s_pt, e_pt = ent.get("start"), ent.get("end")
                if (
                    not isinstance(s_pt, (list, tuple))
                    or not isinstance(e_pt, (list, tuple))
                    or len(s_pt) < 2
                    or len(e_pt) < 2
                ):
                    continue
                seg_len = math.hypot(
                    float(e_pt[0]) - float(s_pt[0]), float(e_pt[1]) - float(s_pt[1])
                )
                if AUTO_DEGENERATE_SEGMENT_MM < seg_len <= micro_upper:
                    micro_segs.append((str(ent.get("name") or "?"), seg_len))
            if micro_segs:
                warnings = list(operation.get("sketch_warnings") or [])
                sample_names = ", ".join(name for name, _ in micro_segs[:5])
                min_len = min(length for _, length in micro_segs)
                warnings.append(
                    {
                        "code": "MICRO_SEGMENT_WARNING",
                        "severity": "info",
                        "count": len(micro_segs),
                        "min_length_mm": round(min_len, 9),
                        "entities": [name for name, _ in micro_segs[:5]],
                        "message": (
                            f"Sketch contains {len(micro_segs)} micro line segment(s) "
                            f"({AUTO_DEGENERATE_SEGMENT_MM:g} mm < length <= {micro_upper:g} mm, "
                            f"min={min_len:g} mm: {sample_names}). Near model accuracy or "
                            "max_endpoint_move_mm, tiny steps can cause Creo regeneration failure; "
                            "keep if intentional (BUG-420), otherwise clean the source sketch or "
                            "pass repair_degenerate_segments=true."
                        ),
                    }
                )
                operation["sketch_warnings"] = warnings
        overrides = _endpoint_overrides(operation)
        normalization = operation.get("arc_endpoint_normalization")
        micro_default = policy == "report" and not snap
        if micro_default:
            pair_tolerance = max(
                float(cluster_tol) if cluster_tol is not None else CLUSTER_TOLERANCE_MM,
                AUTO_MICRO_GAP_SNAP_MM,
            )
        else:
            # BUG-228 / BUG-251: when a caller explicitly opts into snap_endpoints or
            # endpoint_policy='weld' with max_endpoint_move_mm and omits
            # closure_tolerance_mm, search for pairs up to 2 * max_endpoint_move_mm
            # so seams wider than 1e-4 mm are actually candidates.
            if (snap or policy == "weld") and cluster_tol is None and max_move is not None:
                cluster_tol = max(CLUSTER_TOLERANCE_MM, 2.0 * float(max_move))
            pair_tolerance = float(cluster_tol) if cluster_tol is not None else CLUSTER_TOLERANCE_MM
        # BUG-165: unify shared vertices / micro-gaps involving b_spline or spline
        # entities before _plan() runs so multi-entity B-spline profiles close cleanly.
        if (
            isinstance(entities, list)
            and entities
            and policy != "reject"
            and not (max_move is not None and float(max_move) == 0.0)
        ):
            bs_bound = (
                float(max_move)
                if max_move is not None
                else (AUTO_MICRO_GAP_SNAP_MM if micro_default else pair_tolerance)
            )
            bs_entities, bs_receipt = unify_bspline_shared_vertices(
                entities,
                tolerance_mm=pair_tolerance,
                max_move_mm=bs_bound,
            )
            if bs_receipt.get("applied") or bs_receipt.get("skipped"):
                operation["entities"] = entities = bs_entities
                operation["bspline_vertex_merge"] = bs_receipt
        cocircular: dict[str, Any] | None = None
        if isinstance(entities, list) and entities:
            bound = _cocircular_bound(max_move, pair_tolerance)
            if snap:
                rewritten, cocircular = arc_cocircular.apply(entities, bound)
                if cocircular["applied"]:
                    operation["entities"] = entities = rewritten
                    moved = {
                        name for cluster in cocircular["clusters"] for name in cluster["members"]
                    }
                    overrides = {
                        name: value for name, value in overrides.items() if name not in moved
                    }
            else:
                cocircular = arc_cocircular.plan(entities, bound)
            operation["cocircular_receipt"] = cocircular
        if micro_default:
            # Feedback 2026-12-03 S6: close sub-micrometre seams even when the
            # caller left snapping off. Without this, a 2.58e-7 mm gap passed
            # the 1e-4 closure scale untouched and the native sketch refused the
            # profile. Only reports/rewrites joins inside the 1e-3 mm bound; a
            # failed rewrite (e.g. arc-arc) leaves the request unchanged.
            micro = prepare_endpoint_weld(
                entities,
                policy="report",
                max_move_mm=max_move,
                snap=True,
                cluster_tolerance_mm=pair_tolerance,
                overrides=overrides,
                normalization=normalization,
                cocircular=cocircular,
                arc_reseat=operation.get("arc_reseat_receipt"),
                arc_input_audit=operation.get("arc_input_audit"),
            )
            micro_snapped = micro.pop("_snapped_entities", None)
            micro_failure = (micro.get("snap") or {}).get("failure_reason")
            if micro_snapped is not None and not micro_failure:
                micro["applied_by"] = "python_default_microgap"
                micro["note"] = (
                    "endpoint_policy=report left snapping off, so Python closed joins up to "
                    f"{AUTO_MICRO_GAP_SNAP_MM:g} mm that would otherwise be rejected by the "
                    "native sketch epsilon; pass snap_endpoints=false with an explicit "
                    "max_endpoint_move_mm=0 to opt out"
                )
                operation["entities"] = micro_snapped
                operation["snap_endpoint_receipt"] = micro
                operation["endpoint_weld_eligibility"] = weld_eligibility(
                    operation.get("entities", []),
                    max_move,
                    cluster_tolerance_mm=pair_tolerance,
                    overrides=overrides,
                )
            continue
        receipt = prepare_endpoint_weld(
            entities,
            policy=policy,
            max_move_mm=max_move,
            snap=snap,
            cluster_tolerance_mm=cluster_tol,
            overrides=overrides,
            normalization=normalization,
            cocircular=cocircular,
            arc_reseat=operation.get("arc_reseat_receipt"),
            arc_input_audit=operation.get("arc_input_audit"),
        )
        snapped = receipt.pop("_snapped_entities", None)
        # FEAT-039: the same qualification the admission message quotes decides
        # whether the requested policy can be delivered at all.
        eligibility = weld_eligibility(
            operation.get("entities", []),
            operation.get("max_endpoint_move_mm"),
            cluster_tolerance_mm=cluster_tol,
            overrides=overrides,
        )
        snap_failure = (receipt.get("snap") or {}).get("failure_reason")
        if snap and snap_failure:
            # snap_endpoints promised geometry movement the policy layer cannot
            # perform (two arcs, or a rectangle/polyline segment). Publishing an
            # "applied" receipt after a silent no-op is what the feedback saw.
            raise ValueError(
                "snap_endpoints asked the policy layer to snap the profile, but the rewrite was "
                f"refused ({snap_failure}) so no geometry moved. "
                + eligibility_summary(eligibility)
            )
        if snap:
            # The rewrite replaces the request geometry; the receipt keeps the
            # before/after evidence and is published with the job result.
            if snapped is not None:
                operation["entities"] = snapped
            operation["snap_endpoint_receipt"] = receipt
            operation["endpoint_weld_eligibility"] = eligibility
        if policy == "weld":
            if eligibility["verdict"] == "blocked":
                # A pair the policy layer proves it cannot weld is refused here;
                # handing the kernel a pair Python already rejected used to make
                # the job fail after the channel was taken.
                sample = "; ".join(_pair_line(pair) for pair in eligibility["blocking"][:3])
                raise ValueError(
                    "endpoint policy weld: "
                    f"{eligibility['blocking_pairs']} endpoint join(s) cannot be welded by the "
                    f"policy layer ({sample}). " + eligibility_summary(eligibility)
                )
            if (
                not snap
                and eligibility["verdict"] == "not_needed"
                and any(entity.get("type") == "arc" for entity in operation["entities"])
            ):
                # Native regularisation supports lines. Check the finer explicit
                # snap scale so an arc seam cannot silently receive an empty plan.
                _, candidates, _, _ = _plan(
                    operation["entities"],
                    operation.get("max_endpoint_move_mm"),
                    cluster_tol,
                    min_gap_mm=EXACT_TOLERANCE_MM,
                    overrides=overrides,
                )
                if any(not pair["arc_consistent"] for pair in candidates):
                    raise ValueError(
                        "endpoint policy weld cannot regularise arc-arc seams in the native "
                        "worker. Use snap_endpoints=true with max_endpoint_move_mm to request "
                        "bounded coordinate rewriting."
                    )
            # BUG-251: native endpoint_weld.h only regularises line/centerline
            # endpoints and skips line-arc joins. When endpoint_policy='weld'
            # (without explicit snap_endpoints) has accepted line-arc seams (no
            # arc-arc), rewrite those line endpoints onto the arc endpoints in
            # Python so the promise in eligibility_summary() actually closes the
            # profile instead of leaving line-arc seams skipped.
            if not snap and any(entity.get("type") == "arc" for entity in operation["entities"]):
                entity_types = {
                    str(e.get("name") or f"{e.get('type')}_{i}"): e.get("type")
                    for i, e in enumerate(operation["entities"])
                    if isinstance(e, dict)
                }
                has_line_arc = any(
                    {entity_types.get(p.get("entity_a")), entity_types.get(p.get("entity_b"))}
                    == {"line", "arc"}
                    for p in (receipt.get("pairs") or [])
                )
                has_arc_arc = any(
                    entity_types.get(p.get("entity_a")) == "arc"
                    and entity_types.get(p.get("entity_b")) == "arc"
                    for p in (receipt.get("pairs") or [])
                )
                if has_line_arc and not has_arc_arc:
                    line_arc_receipt = prepare_endpoint_weld(
                        operation["entities"],
                        policy=policy,
                        max_move_mm=max_move,
                        snap=True,
                        cluster_tolerance_mm=cluster_tol,
                        overrides=overrides,
                        normalization=normalization,
                        cocircular=cocircular,
                        arc_reseat=operation.get("arc_reseat_receipt"),
                        arc_input_audit=operation.get("arc_input_audit"),
                    )
                    line_arc_snapped = line_arc_receipt.pop("_snapped_entities", None)
                    line_arc_failure = (line_arc_receipt.get("snap") or {}).get("failure_reason")
                    if line_arc_snapped is not None and not line_arc_failure:
                        operation["entities"] = line_arc_snapped
                        operation["snap_endpoint_receipt"] = line_arc_receipt
                        receipt = line_arc_receipt
            # The weld policy hands the native side the pairs to regularise.
            # Python still decides and still reports; the native side owns the
            # coordinates it writes.
            operation["weld_pairs"] = receipt.get("weld_plan") or []
            operation["endpoint_weld_eligibility"] = eligibility
        if receipt["would_reject"]:
            pairs = receipt["pairs"][:SAMPLE_LIMIT]
            raise ValueError(
                "endpoint policy reject: the requested profile has "
                f"{receipt['accepted_pairs']} weldable endpoint pair(s); "
                f"largest gap {receipt['max_move_mm']} mm; sample {pairs}"
            )
    return operations


def annotate_result(result: dict[str, Any], operations: list[dict[str, Any]]) -> None:
    """Publish the endpoint weld receipt on the matching operation result."""
    if not isinstance(result, dict):
        return
    entries = result.get("operations")
    if not isinstance(entries, list):
        return
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        index = entry.get("index")
        if not isinstance(index, int) or not 0 <= index < len(operations):
            continue
        operation = operations[index]
        if operation.get("op") not in SKETCH_OPS:
            continue
        policy = operation.get("endpoint_policy", "report")
        stored = operation.get("snap_endpoint_receipt")
        normalization = operation.get("arc_endpoint_normalization")
        cocircular = operation.get("cocircular_receipt")
        arc_reseat = operation.get("arc_reseat_receipt")
        arc_input_audit = operation.get("arc_input_audit")
        if isinstance(stored, dict):
            receipt = dict(stored)
        else:
            receipt = prepare_endpoint_weld(
                operation.get("entities", []),
                policy=policy,
                max_move_mm=operation.get("max_endpoint_move_mm"),
                cluster_tolerance_mm=operation.get("closure_tolerance_mm"),
                overrides=_endpoint_overrides(operation),
                normalization=normalization if isinstance(normalization, dict) else None,
                cocircular=cocircular if isinstance(cocircular, dict) else None,
                arc_reseat=arc_reseat if isinstance(arc_reseat, dict) else None,
                arc_input_audit=arc_input_audit if isinstance(arc_input_audit, dict) else None,
            )
        # BUG-241: the arc normalization and co-circular moves are published on
        # their own keys as well, so a caller reading only the operation record
        # sees the real maximum move without unpacking the weld receipt.
        if isinstance(normalization, dict):
            entry["arc_endpoint_normalization"] = normalization
        if isinstance(cocircular, dict):
            entry["arc_cocircular"] = cocircular
        # BUG-242/#4: the requested arc audit and the applied re-seat are the
        # input-correction evidence; solver drift stays in geometry_deviation.
        if isinstance(arc_input_audit, dict):
            entry["arc_input_audit"] = arc_input_audit
        if isinstance(arc_reseat, dict):
            entry["arc_reseat_receipt"] = arc_reseat
        bs_merge = operation.get("bspline_vertex_merge")
        if isinstance(bs_merge, dict):
            entry["bspline_vertex_merge"] = bs_merge
        if (
            policy == "report"
            and receipt.get("accepted_pairs", 0) == 0
            and not isinstance(stored, dict)
        ):
            continue
        native_block = entry.get("endpoint_weld_native")
        receipt["native"] = native_block if isinstance(native_block, dict) else None
        native_details = native_block if isinstance(native_block, dict) else {}
        native_count = native_details.get("applied_pairs", 0)
        snap_count = receipt["snap"].get("applied_pair_count", 0)
        receipt["snap_applied_pairs"] = snap_count
        receipt["native_applied"] = native_count > 0
        receipt["welded_pairs"] = native_count
        if native_count:
            receipt["applied"] = True
            receipt["applied_by"] = "python_request_rewrite_and_native" if snap_count else "native"
            receipt["note"] = "Native coordinate regularisation is reported in the native block."
        elif policy == "weld" and not snap_count:
            receipt["failure_reason"] = (
                "native_pairs_skipped"
                if native_details.get("skipped")
                else "no_native_pairs_applied"
            )
        entry["endpoint_weld"] = receipt
