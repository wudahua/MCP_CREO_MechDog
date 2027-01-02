"""FEAT-299 Phase 2A: Companion Intent Card & executable engineering invariants.

Stores semantic roles and verifiable engineering invariants inside the managed
``model.json`` control record (never mutating ``.prt`` files or ``part_sha256``),
and automatically evaluates invariants against ``saved_reloaded`` inspection
snapshots to produce ``intent_invariant_report``.

Supported invariant kinds:
- ``single_material_solid``
- ``coaxial``
- ``symmetric_about_plane``
- ``through_hole_clear`` (reuses ``axial_check.check_through_hole_z`` when a
  revision-bound point probe is supplied, otherwise checks verified cylindrical
  through-span against solid bounding box, else ``incomplete`` Fail-Closed)
- ``clearance_range`` (consumes revision-bound native pairwise clearance;
  defaults to ``incomplete`` Fail-Closed unless ``allow_bbox_fallback=True``)
- ``seam_g1_max_deg`` (consumes revision-bound ``inspect_surface_quality``
  receipt; returns ``incomplete`` Fail-Closed when absent or not passed)
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from creo_mechdog import axial_check, model_registry
from creo_mechdog.design_intent import check_snapshot_provenance
from creo_mechdog.results.model_summary import (
    _PRO_SRF_TYPE_NAMES,
    _axis_distance,
    _vec_dot,
    _vec_norm,
)

INTENT_CARD_SCHEMA_VERSION = 1
INVARIANT_KINDS = frozenset(
    {
        "single_material_solid",
        "coaxial",
        "symmetric_about_plane",
        "through_hole_clear",
        "clearance_range",
        "seam_g1_max_deg",
    }
)
SEVERITIES = frozenset({"error", "warning"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def _safe_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _vec3(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = [_safe_float(c) for c in value]
    if any(c is None for c in out):
        return None
    return [float(c) for c in out if c is not None]


def _unit_vec3(value: Any) -> list[float] | None:
    v = _vec3(value)
    if v is None:
        return None
    n = _vec_norm(v)
    if n <= 1e-12:
        return None
    return [c / n for c in v]


def _surface_type_name(srf: dict[str, Any]) -> str:
    tn = srf.get("type_name")
    if isinstance(tn, str) and tn.strip():
        return tn.strip().lower()
    t = _safe_int(srf.get("type"))
    if t is not None and t in _PRO_SRF_TYPE_NAMES:
        return _PRO_SRF_TYPE_NAMES[t]
    return "unknown"


def _plane_from_params(params: dict[str, Any]) -> tuple[list[float], list[float]] | None:
    plane = params.get("plane")
    if isinstance(plane, str):
        p = plane.strip().upper()
        offset = _safe_float(params.get("plane_offset_mm")) or 0.0
        if p == "YZ":
            return [offset, 0.0, 0.0], [1.0, 0.0, 0.0]
        if p == "XZ":
            return [0.0, offset, 0.0], [0.0, 1.0, 0.0]
        if p == "XY":
            return [0.0, 0.0, offset], [0.0, 0.0, 1.0]
        return None
    if isinstance(plane, dict):
        origin = _vec3(plane.get("origin") or [0.0, 0.0, 0.0])
        normal = _unit_vec3(plane.get("normal"))
        if origin is not None and normal is not None:
            return origin, normal
    return None


def _reflect_point(pt: list[float], origin: list[float], normal: list[float]) -> list[float]:
    d = _vec_dot([pt[i] - origin[i] for i in range(3)], normal)
    return [pt[i] - 2.0 * d * normal[i] for i in range(3)]


def _cylinder_center(srf: dict[str, Any]) -> list[float] | None:
    return _vec3(srf.get("axis_midpoint_mm")) or _vec3(srf.get("origin"))


def validate_intent_card(card: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a companion Intent Card payload."""
    if not isinstance(card, dict):
        raise ValueError("intent_card must be a mapping")
    version = card.get("schema_version", INTENT_CARD_SCHEMA_VERSION)
    if version != INTENT_CARD_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported intent_card.schema_version={version!r}; expected {INTENT_CARD_SCHEMA_VERSION}"
        )

    roles_in = card.get("semantic_roles") or {}
    if not isinstance(roles_in, dict):
        raise ValueError("intent_card.semantic_roles must be a mapping")
    roles_out: dict[str, dict[str, Any]] = {}
    for role_name, spec in roles_in.items():
        if not isinstance(role_name, str) or not role_name.strip():
            raise ValueError("semantic_roles keys must be non-empty strings")
        if not isinstance(spec, dict):
            raise ValueError(f"semantic_roles[{role_name!r}] must be a mapping")
        roles_out[role_name.strip()] = dict(spec)

    invs_in = card.get("invariants") or []
    if not isinstance(invs_in, list):
        raise ValueError("intent_card.invariants must be a list")
    seen_ids: set[str] = set()
    invs_out: list[dict[str, Any]] = []
    for idx, inv in enumerate(invs_in):
        if not isinstance(inv, dict):
            raise ValueError(f"intent_card.invariants[{idx}] must be a mapping")
        inv_id = inv.get("id")
        if not isinstance(inv_id, str) or not inv_id.strip():
            raise ValueError(f"intent_card.invariants[{idx}].id must be a non-empty string")
        inv_id = inv_id.strip()
        if inv_id in seen_ids:
            raise ValueError(f"Duplicate invariant id: {inv_id!r}")
        seen_ids.add(inv_id)
        kind = inv.get("kind")
        if kind not in INVARIANT_KINDS:
            raise ValueError(
                f"Unknown invariant kind {kind!r}; expected one of {sorted(INVARIANT_KINDS)}"
            )
        params = inv.get("params") or {}
        if not isinstance(params, dict):
            raise ValueError(f"intent_card.invariants[{idx}].params must be a mapping")
        severity = inv.get("severity", "error")
        if severity not in SEVERITIES:
            raise ValueError(f"intent_card.invariants[{idx}].severity must be 'error' or 'warning'")
        invs_out.append(
            {
                "id": inv_id,
                "kind": kind,
                "params": dict(params),
                "severity": severity,
                "description": inv.get("description"),
            }
        )

    return {
        "schema_version": INTENT_CARD_SCHEMA_VERSION,
        "semantic_roles": roles_out,
        "invariants": invs_out,
        "updated_at": _utc_now(),
    }


def _model_dir(model_id: str) -> Path:
    from creo_mechdog import generic_bridge

    return generic_bridge.model_path(model_id)


def set_intent_card(model_id: str, card: dict[str, Any]) -> dict[str, Any]:
    """Persist an Intent Card in ``model.json`` without modifying ``.prt`` bytes."""
    normalized = validate_intent_card(card)
    directory = _model_dir(model_id)
    model = model_registry.read_control(directory, model_id=model_id)
    before_sha = model.get("part_sha256")
    model["intent_card"] = normalized
    # Re-evaluate immediately if the model already has a verified snapshot.
    inspection = model_registry.inspection_of(model)
    report = evaluate_intent_invariants(model, inspection, intent_card=normalized)
    model["intent_invariant_report"] = report
    model_registry.write_model(directory, model)
    return {
        "model_id": model_id,
        "part_sha256": before_sha,
        "intent_card": normalized,
        "intent_invariant_report": report,
    }


def get_intent_card(model_id: str) -> dict[str, Any] | None:
    """Load the persisted Intent Card for ``model_id``, or ``None`` if absent."""
    directory = _model_dir(model_id)
    model = model_registry.read_control(directory, model_id=model_id)
    card = model.get("intent_card")
    return card if isinstance(card, dict) else None


def _eval_single_material_solid(inv: dict[str, Any], inspection: dict[str, Any]) -> dict[str, Any]:
    has_solid = inspection.get("has_solid") is True
    bc = inspection.get("body_counts") if isinstance(inspection.get("body_counts"), dict) else {}
    with_mat = _safe_int(bc.get("with_material"))
    disconnected = bc.get("disconnected_lump_detected")
    lumps = _safe_int(bc.get("connected_lumps"))
    if with_mat is None and disconnected is None:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": {"has_solid": has_solid, "body_counts": bc or None},
            "expected": {
                "has_solid": True,
                "with_material": 1,
                "disconnected_lump_detected": False,
            },
            "detail": "body_counts unavailable in inspection snapshot",
        }
    ok = has_solid and (with_mat == 1) and (disconnected is False) and (lumps is None or lumps == 1)
    return {
        "id": inv["id"],
        "kind": inv["kind"],
        "severity": inv["severity"],
        "status": "passed" if ok else "failed",
        "source": "native_verified",
        "measured": {
            "has_solid": has_solid,
            "with_material": with_mat,
            "connected_lumps": lumps,
            "disconnected_lump_detected": disconnected,
        },
        "expected": {"has_solid": True, "with_material": 1, "disconnected_lump_detected": False},
        "detail": "single material solid verified" if ok else "solid integrity check failed",
    }


def _match_cylinders(inspection: dict[str, Any], params: dict[str, Any]) -> list[dict[str, Any]]:
    surfaces = [s for s in (inspection.get("surfaces") or ()) if isinstance(s, dict)]
    cyls = [s for s in surfaces if _surface_type_name(s) == "cylinder"]
    ids_filter = params.get("surface_ids")
    if isinstance(ids_filter, list) and ids_filter:
        wanted = {_safe_int(x) for x in ids_filter}
        return [s for s in cyls if _safe_int(s.get("id")) in wanted]
    radius_target = _safe_float(params.get("radius_mm"))
    radius_tol = _safe_float(params.get("radius_tol_mm"))
    if radius_tol is None:
        radius_tol = 0.05
    if radius_target is not None:
        cyls = [
            s
            for s in cyls
            if (r := _safe_float(s.get("radius") or s.get("radius_mm"))) is not None
            and abs(r - radius_target) <= radius_tol
        ]
    axis_filter = _unit_vec3(params.get("axis"))
    if axis_filter is not None:
        cos_tol = math.cos(math.radians(_safe_float(params.get("angle_tol_deg")) or 1.0))
        cyls = [
            s
            for s in cyls
            if (ax := _unit_vec3(s.get("axis"))) is not None
            and abs(_vec_dot(ax, axis_filter)) >= cos_tol
        ]
    return cyls


def _eval_coaxial(inv: dict[str, Any], inspection: dict[str, Any]) -> dict[str, Any]:
    params = inv["params"]
    angle_tol = _safe_float(params.get("angle_tol_deg"))
    if angle_tol is None:
        angle_tol = 0.5
    axis_tol = _safe_float(params.get("axis_tol_mm"))
    if axis_tol is None:
        axis_tol = 0.05
    min_count = _safe_int(params.get("min_surfaces")) or 2

    cyls = _match_cylinders(inspection, params)
    usable = []
    for s in cyls:
        ax = _unit_vec3(s.get("axis"))
        org = _cylinder_center(s)
        if ax is not None and org is not None:
            usable.append((_safe_int(s.get("id")), ax, org))
    if len(usable) < min_count:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": {"matched_surfaces": len(usable)},
            "expected": {
                "min_surfaces": min_count,
                "angle_tol_deg": angle_tol,
                "axis_tol_mm": axis_tol,
            },
            "detail": f"fewer than {min_count} matching cylindrical surfaces with axis/origin",
        }
    _, ref_ax, ref_org = usable[0]
    max_ang = 0.0
    max_dist = 0.0
    for _, ax, org in usable[1:]:
        cos_v = min(1.0, max(-1.0, abs(_vec_dot(ref_ax, ax))))
        ang = math.degrees(math.acos(cos_v))
        dist = _axis_distance(org, ref_org, ref_ax)
        max_ang = max(max_ang, ang)
        max_dist = max(max_dist, dist)
    ok = max_ang <= angle_tol and max_dist <= axis_tol
    return {
        "id": inv["id"],
        "kind": inv["kind"],
        "severity": inv["severity"],
        "status": "passed" if ok else "failed",
        "source": "native_verified",
        "measured": {
            "surface_ids": [u[0] for u in usable],
            "max_angle_deg": round(max_ang, 6),
            "max_axis_distance_mm": round(max_dist, 6),
        },
        "expected": {"angle_tol_deg": angle_tol, "axis_tol_mm": axis_tol},
        "detail": "coaxial alignment satisfied" if ok else "coaxial alignment violated",
    }


def _eval_symmetric_about_plane(inv: dict[str, Any], inspection: dict[str, Any]) -> dict[str, Any]:
    params = inv["params"]
    tol = _safe_float(params.get("tol_mm"))
    if tol is None:
        tol = 0.1
    plane = _plane_from_params(params)
    if plane is None:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": {"tol_mm": tol},
            "detail": "missing or invalid symmetry plane specification",
        }
    origin, normal = plane
    cog = _vec3(inspection.get("center_of_gravity"))
    if cog is None:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": {"tol_mm": tol},
            "detail": "center_of_gravity unavailable in inspection snapshot",
        }
    cog_dist = abs(_vec_dot([cog[i] - origin[i] for i in range(3)], normal))
    ok = cog_dist <= tol
    measured: dict[str, Any] = {"cog_plane_distance_mm": round(cog_dist, 6)}

    pair_radius = _safe_float(params.get("pair_cylinder_radius_mm"))
    if pair_radius is not None:
        cyls = _match_cylinders(inspection, {"radius_mm": pair_radius, "radius_tol_mm": 0.05})
        centers = [_cylinder_center(c) for c in cyls]
        valid_centers = [c for c in centers if c is not None]
        if not valid_centers:
            return {
                "id": inv["id"],
                "kind": inv["kind"],
                "severity": inv["severity"],
                "status": "incomplete",
                "source": "native_verified",
                "measured": measured,
                "expected": {"tol_mm": tol, "pair_cylinder_radius_mm": pair_radius},
                "detail": "no matching cylinder faces for paired symmetry check",
            }
        max_pair_err = 0.0
        for pt in valid_centers:
            refl = _reflect_point(pt, origin, normal)
            nearest = min(
                math.sqrt(sum((refl[i] - q[i]) ** 2 for i in range(3))) for q in valid_centers
            )
            max_pair_err = max(max_pair_err, nearest)
        measured["max_pair_reflection_error_mm"] = round(max_pair_err, 6)
        ok = ok and max_pair_err <= tol

    return {
        "id": inv["id"],
        "kind": inv["kind"],
        "severity": inv["severity"],
        "status": "passed" if ok else "failed",
        "source": "native_verified",
        "measured": measured,
        "expected": {"tol_mm": tol, "plane": params.get("plane")},
        "detail": "symmetry satisfied" if ok else "symmetry tolerance exceeded",
    }


def _eval_through_hole_clear(
    inv: dict[str, Any],
    model: dict[str, Any],
    inspection: dict[str, Any],
    extra_evidence: dict[str, Any] | None,
) -> dict[str, Any]:
    params = inv["params"]
    xy = params.get("xy_mm") or [0.0, 0.0]
    if not isinstance(xy, (list, tuple)) or len(xy) != 2:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": params,
            "detail": "xy_mm must be a 2-element coordinate",
        }
    offset_mm = _safe_float(params.get("offset_mm")) or 0.5
    base_z = _safe_float(params.get("base_z_mm"))
    top_z = _safe_float(params.get("top_z_mm"))
    bb = inspection.get("bounding_box_mm")
    if (base_z is None or top_z is None) and isinstance(bb, dict):
        lo = _vec3(bb.get("min"))
        hi = _vec3(bb.get("max"))
        if lo is not None and hi is not None:
            base_z = lo[2] if base_z is None else base_z
            top_z = hi[2] if top_z is None else top_z

    # Preferred path: revision-bound point_probe via axial_check.check_through_hole_z.
    probe = None
    if isinstance(extra_evidence, dict):
        cand = extra_evidence.get("point_probe")
        if isinstance(cand, dict):
            probe = cand
        elif isinstance(extra_evidence.get("point_probes"), dict):
            probe = extra_evidence["point_probes"].get(inv["id"])
    if probe is not None and base_z is not None and top_z is not None and base_z < top_z:
        check = axial_check.check_through_hole_z(
            probe,
            model_id=str(model.get("model_id") or ""),
            revision=int(model.get("revision") or 0),
            xy_mm=(float(xy[0]), float(xy[1])),
            offset_mm=offset_mm,
            base_z_mm=base_z,
            top_z_mm=top_z,
        )
        status_map = {"PASS": "passed", "FAIL": "failed", "UNKNOWN": "incomplete"}
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": status_map.get(check["status"], "incomplete"),
            "source": "native_verified",
            "measured": {"check_code": check["code"], "method": "point_probe_z"},
            "expected": {"base_z_mm": base_z, "top_z_mm": top_z, "xy_mm": list(xy)},
            "detail": f"axial_check.check_through_hole_z -> {check['code']}",
        }

    # Secondary path: B-Rep cylindrical surface full-span check against solid Z bounds.
    if base_z is None or top_z is None or base_z >= top_z:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": params,
            "detail": "missing Z bounds and point_probe evidence",
        }
    tol = _safe_float(params.get("tol_mm"))
    if tol is None:
        tol = 0.05
    radius_target = _safe_float(params.get("radius_mm"))
    cyls = _match_cylinders(
        inspection,
        {"radius_mm": radius_target, "radius_tol_mm": tol} if radius_target is not None else {},
    )
    z_spans: list[tuple[float, float, Any]] = []
    for s in cyls:
        ax = _unit_vec3(s.get("axis"))
        start = _vec3(s.get("axis_start_mm"))
        end = _vec3(s.get("axis_end_mm"))
        if ax is None or start is None or end is None:
            continue
        if abs(ax[2]) < math.cos(math.radians(1.0)):
            continue
        mid_xy = (0.5 * (start[0] + end[0]), 0.5 * (start[1] + end[1]))
        if math.hypot(mid_xy[0] - float(xy[0]), mid_xy[1] - float(xy[1])) > max(0.5, tol * 4):
            continue
        z_spans.append((min(start[2], end[2]), max(start[2], end[2]), s.get("id")))
    if not z_spans:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "failed",
            "source": "native_verified",
            "measured": {"matched_cylinders": 0, "method": "brep_span_fallback"},
            "expected": {"xy_mm": list(xy), "base_z_mm": base_z, "top_z_mm": top_z},
            "detail": "no matching through-hole cylindrical wall found at target xy_mm",
        }
    min_z = min(z[0] for z in z_spans)
    max_z = max(z[1] for z in z_spans)
    ok = min_z <= base_z + tol and max_z >= top_z - tol
    return {
        "id": inv["id"],
        "kind": inv["kind"],
        "severity": inv["severity"],
        "status": "passed" if ok else "failed",
        "source": "native_verified",
        "measured": {
            "method": "brep_span_fallback",
            "observed_z_mm": [round(min_z, 6), round(max_z, 6)],
            "surface_ids": [z[2] for z in z_spans],
        },
        "expected": {"base_z_mm": base_z, "top_z_mm": top_z, "tol_mm": tol},
        "detail": (
            "through-hole cylinder spans full solid thickness"
            if ok
            else "through-hole cylinder does not span full solid thickness"
        ),
    }


def _eval_clearance_range(
    inv: dict[str, Any],
    model: dict[str, Any],
    extra_evidence: dict[str, Any] | None,
) -> dict[str, Any]:
    params = inv["params"]
    comp_a = params.get("comp_a")
    comp_b = params.get("comp_b")
    min_mm = _safe_float(params.get("min_mm"))
    max_mm = _safe_float(params.get("max_mm"))
    if not comp_a or not comp_b or min_mm is None or max_mm is None:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": params,
            "detail": "clearance_range requires comp_a, comp_b, min_mm, and max_mm",
        }
    rev = _safe_int(model.get("revision"))
    report = None
    if isinstance(extra_evidence, dict):
        report = extra_evidence.get("pairwise_clearances")
    if report is None:
        saved = model.get("last_clearance_report")
        if isinstance(saved, dict) and _safe_int(saved.get("revision")) == rev:
            report = saved.get("pairs")
    if not isinstance(report, list):
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": {"comp_a": comp_a, "comp_b": comp_b, "min_mm": min_mm, "max_mm": max_mm},
            "detail": "no revision-bound native pairwise clearance evidence available (Fail-Closed)",
        }
    pair_key = {str(comp_a), str(comp_b)}
    match = None
    for row in report:
        if not isinstance(row, dict):
            continue
        if {str(row.get("comp_a")), str(row.get("comp_b"))} == pair_key:
            match = row
            break
    if match is None or _safe_float(match.get("distance_mm")) is None:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": {"comp_a": comp_a, "comp_b": comp_b, "min_mm": min_mm, "max_mm": max_mm},
            "detail": f"pair ({comp_a}, {comp_b}) missing from clearance evidence",
        }
    dist = float(match["distance_mm"])
    ok = min_mm <= dist <= max_mm
    return {
        "id": inv["id"],
        "kind": inv["kind"],
        "severity": inv["severity"],
        "status": "passed" if ok else "failed",
        "source": str(match.get("source") or "native_verified"),
        "measured": {"distance_mm": round(dist, 6), "comp_a": comp_a, "comp_b": comp_b},
        "expected": {"min_mm": min_mm, "max_mm": max_mm},
        "detail": "clearance within range" if ok else "clearance outside declared range",
    }


def _eval_seam_g1_max_deg(
    inv: dict[str, Any],
    model: dict[str, Any],
    extra_evidence: dict[str, Any] | None,
) -> dict[str, Any]:
    params = inv["params"]
    threshold = _safe_float(params.get("threshold_deg"))
    if threshold is None or threshold <= 0:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": params,
            "detail": "seam_g1_max_deg requires positive threshold_deg",
        }
    rev = _safe_int(model.get("revision"))
    quality = None
    if isinstance(extra_evidence, dict) and isinstance(extra_evidence.get("surface_quality"), dict):
        quality = extra_evidence["surface_quality"]
    elif isinstance(model.get("last_surface_quality_report"), dict):
        saved = model["last_surface_quality_report"]
        if _safe_int(saved.get("revision")) == rev:
            quality = saved
    if not isinstance(quality, dict):
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": None,
            "expected": {"threshold_deg": threshold},
            "detail": "no revision-bound surface quality evidence available (Fail-Closed)",
        }
    q_rev = _safe_int(quality.get("revision"))
    if q_rev is not None and rev is not None and q_rev != rev:
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": {"evidence_revision": q_rev, "model_revision": rev},
            "expected": {"threshold_deg": threshold},
            "detail": "surface quality evidence revision does not match model revision",
        }
    angle = _safe_float(quality.get("max_angle_deg"))
    g1_status = quality.get("g1_status")
    if angle is None or g1_status not in ("passed", "failed"):
        return {
            "id": inv["id"],
            "kind": inv["kind"],
            "severity": inv["severity"],
            "status": "incomplete",
            "source": "native_verified",
            "measured": {"max_angle_deg": angle, "g1_status": g1_status},
            "expected": {"threshold_deg": threshold},
            "detail": "surface quality report lacks complete G1 measurement",
        }
    ok = g1_status == "passed" and angle < threshold
    return {
        "id": inv["id"],
        "kind": inv["kind"],
        "severity": inv["severity"],
        "status": "passed" if ok else "failed",
        "source": "native_verified",
        "measured": {"max_angle_deg": round(angle, 6), "g1_status": g1_status},
        "expected": {"threshold_deg": threshold},
        "detail": "seam G1 continuity passed" if ok else "seam G1 angle exceeded threshold",
    }


def evaluate_intent_invariants(
    model: dict[str, Any],
    inspection: dict[str, Any] | None,
    *,
    intent_card: dict[str, Any] | None = None,
    extra_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate all invariants in an Intent Card against a verified snapshot."""
    card = intent_card if intent_card is not None else model.get("intent_card")
    provenance = check_snapshot_provenance(model, inspection)
    base: dict[str, Any] = {
        "schema_version": INTENT_CARD_SCHEMA_VERSION,
        "model_id": model.get("model_id"),
        "revision": provenance["revision"],
        "part_sha256": provenance["part_sha256"],
        "verify_mode": provenance["verify_mode"],
        "evaluated_at": _utc_now(),
    }
    if not isinstance(card, dict) or not card.get("invariants"):
        return {
            **base,
            "overall_status": "no_invariants",
            "counts": {"passed": 0, "failed": 0, "incomplete": 0},
            "results": [],
        }
    if not provenance["snapshot_verified"] or not isinstance(inspection, dict):
        return {
            **base,
            "overall_status": "unverified_snapshot",
            "reason": provenance["reason"],
            "counts": {"passed": 0, "failed": 0, "incomplete": len(card["invariants"])},
            "results": [],
        }

    results: list[dict[str, Any]] = []
    for inv in card["invariants"]:
        kind = inv["kind"]
        if kind == "single_material_solid":
            results.append(_eval_single_material_solid(inv, inspection))
        elif kind == "coaxial":
            results.append(_eval_coaxial(inv, inspection))
        elif kind == "symmetric_about_plane":
            results.append(_eval_symmetric_about_plane(inv, inspection))
        elif kind == "through_hole_clear":
            results.append(_eval_through_hole_clear(inv, model, inspection, extra_evidence))
        elif kind == "clearance_range":
            results.append(_eval_clearance_range(inv, model, extra_evidence))
        elif kind == "seam_g1_max_deg":
            results.append(_eval_seam_g1_max_deg(inv, model, extra_evidence))

    counts = {
        "passed": sum(1 for r in results if r["status"] == "passed"),
        "failed": sum(1 for r in results if r["status"] == "failed"),
        "incomplete": sum(1 for r in results if r["status"] == "incomplete"),
    }
    if counts["failed"] > 0:
        overall = "failed"
    elif counts["incomplete"] > 0:
        overall = "incomplete"
    else:
        overall = "passed"
    return {
        **base,
        "overall_status": overall,
        "counts": counts,
        "results": results,
    }
