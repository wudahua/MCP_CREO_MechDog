"""Shared bounds, keys and small clamping helpers for operation results.

Moved verbatim out of :mod:`creo_mechdog.operation_results` (DEV-118)."""

from __future__ import annotations

import math
from typing import Any

EXECUTION_STATUSES = ("succeeded", "failed", "not_executed", "unknown")


EFFECT_STATUSES = ("committed", "rolled_back", "no_effect", "unknown")


#: BUG-114: operations that write files outside the managed model. Erasing the
#: session model (or restoring a checkpoint) never withdraws this effect, so a
#: cleanup-proven new-model erasure leaves these records ``unknown``.
EXTERNAL_OUTPUT_OPS = ("export", "dump_tree")


#: BUG-097 L2: the native executor caps the element/section error samples; the
#: projection re-applies the same bound defensively and keeps totals visible.
FEATURE_ERROR_SAMPLE_LIMIT = 20


SECTION_ERROR_SAMPLE_LIMIT = 20


def _bounded_count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _bounded_truncated(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _text_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _bounded_generic_block(value: Any) -> dict[str, Any] | None:
    """Validate one ``{total, truncated, sample}`` block without inventing facts.

    The producer owns the population and only ever reports entries it observed;
    this re-applies the shared 20-entry cap defensively (the same contract as
    ``bounded_entries``) and keeps the producer's totals.
    """
    if not isinstance(value, dict):
        return None
    sample = value.get("sample")
    if not isinstance(sample, list):
        return None
    total = _bounded_count(value.get("total"))
    truncated = _bounded_truncated(value.get("truncated"))
    items = sample[:SAMPLE_LIMIT]
    if len(sample) > SAMPLE_LIMIT:
        truncated = True
    return {"total": total, "truncated": truncated, "sample": items}


#: Sample cap shared with the existing diagnostics contract (Q02
#: ``geometry_deviation`` and Q06 ``feature_errors`` both cap samples at 20).
SAMPLE_LIMIT = 20


#: Status fields kept on every compact operation record. The budget trim in
#: ``enforce_compact_budget`` never removes them, so a failure keeps its
#: reason beside the terminal state.
PROTECTED_OPERATION_KEYS = (
    "op",
    "index",
    "label",
    "succeeded",
    "execution_status",
    "effect_status",
    "unchanged",
    "message",
)


#: BUG-118: measured outcome scalars that make a surface receipt readable at
#: all. They are tiny next to the geometry blocks the trim exists to cut, so a
#: compact poll keeps "what came out" (area, closure, counts, ids) even when the
#: bulky ``surface_group``/``profile`` blocks are dropped. Measured 2026-11-11:
#: a three-section guided loft lost every one of these to the trim, leaving a
#: record that only said ``detail_truncated``.
OUTCOME_OPERATION_KEYS = (
    "quilt_id",
    "quilt_ids",
    "quilt_count",
    "quilt_closed_native",
    "has_solid",
    # BUG-119: the pre/post material snapshot must survive the budget trim, or
    # a compact poll cannot judge whether this loft added solid material.
    "has_solid_before",
    "has_solid_after",
    "created_solid_material",
    "material_bodies_before",
    "material_bodies_after",
    "volume_mm3_before",
    "volume_mm3_after",
    "surface_area_mm2",
    "surface_area_status",
    "section_count",
    "section_curve_ids",
    "guide_count",
    "guide_curve_ids",
    # FEAT-065/M3: which form each loft slot used and which geometry ids went
    # into its chain holder. ``unverified_input_forms`` stays protected for
    # receipt compatibility; every form is live-verified, so it is always [].
    "section_source_kinds",
    "section_geometry_ids",
    "guide_source_kinds",
    "guide_geometry_ids",
    "unverified_input_forms",
    "piecewise_ruled",
    "interpolation",
    "volume_mm3",
    "curve_id",
    "length_mm",
    "surface_id",
    # BUG-169: preserve created feature_id and linear_pattern leader/member
    # diagnostics across compact budget trimming.
    "feature_id",
    "leader_id",
    "leader_kind",
    "leader_surface_count",
    "member_count",
    "rib_diagnostics",
    "material_effect",
    "endpoint_weld",
    # BUG-241: the arc normalization / co-circular moves are small scalars next
    # to the geometry blocks the trim cuts, and they are the only evidence of
    # how far the submitted profile is from the requested one.
    "arc_endpoint_normalization",
    "arc_cocircular",
    # BUG-242/#4: the requested-arc audit and the explicit re-seat receipt are
    # the input-correction evidence; they stay separate from solver drift.
    "arc_input_audit",
    "arc_reseat_receipt",
    # FEAT-142: round/chamfer dry_run preview summary fields.
    "dry_run",
    "resolved_count",
    "resolved_references",
    "duplicate_circle_pairs",
    "radius_feasibility_warnings",
    # BUG-272 / FEAT-144 / FEAT-145 / BUG-274: preserve revolve thin_side/drift,
    # axis_pattern axis/instance/angle/warning evidence and shell resolved faces
    # across compact/poll budget trimming.
    "thin_side",
    "material_side_probe",
    "offset_receipt",
    "sketch_warnings",
    "material_name",
    "density_g_cm3",
    "purged_labels",
    "sketch_points_axis_drift_mm",
    "instance_count",
    "angles_deg",
    "angles_truncated",
    "axis_id",
    "axis_origin_mm",
    "axis_direction",
    "leader_has_cut",
    "unexpected_volume_sign",
    "regen_method",
    "resolved_remove_surface_ids",
    # BUG-276: preserve check_interference verdicts across compact/poll trimming.
    "method",
    "exact_check_available",
    "pro_fit_code",
    "has_interference",
    "interference_count",
    "total_interference_volume_mm3",
    # FEAT-155: preserve feature extent and created body label across compact trimming.
    "feature_extent_mm",
    "body_label",
    "aabb_overlap_detected",
    "aabb_overlap_count",
    "warning",
    # BUG-278 / FEAT-156: preserve per-op material delta, round degradation, cut_side,
    # mirror expansion, and b_spline fit/fairness receipts across compact trimming.
    "volume_before_mm3",
    "volume_after_mm3",
    "material_delta_mm3",
    "degraded",
    "degraded_to_per_edge",
    "applied_feature_count",
    "skipped_reference_count",
    "degradation_reason",
    "per_edge",
    "round_degradation",
    "cut_side",
    "material_side_readback",
    "material_area_basis",
    "mirror_expanded",
    "feature_level_mirror",
    "bspline_fit",
    "bspline_fairness",
)


#: Failure diagnostics kept in full on the failed record itself. A per-record
#: ``failed_operation`` block is failure evidence too (FEAT-012/FEAT-008).
#: B2/F11: the zero-material-cut geometry receipt is failure evidence as well,
#: so a polling compact view keeps it instead of falling back to text only.
#: FEAT-065/M3: ``failed_loft_input`` names the rejected loft slot, its request,
#: the reason, the raw query code and the form to use instead. FEAT-065/M4:
#: ``failed_boundary_condition`` does the same for one boundary condition.
FAILED_EVIDENCE_KEYS = (
    "feature_errors",
    "edge_geometry_diagnostic",
    "failed_stage",
    "failed_toolkit_call",
    "failed_operation",
    "cut_geometry_context",
    "add_volume_check",
    "failed_loft_input",
    "failed_boundary_condition",
    "failed_reference_index",
    "failed_reference",
    "round_failure",
    "suggested_targets",
    "rib_diagnostics",
    # FEAT-101 3A: the surface_loft section/guide mesh precheck (native/
    # loft_precheck_sdk.h). Its findings name the blocked curve, so it is
    # failure evidence like failed_loft_input; the per-pair table is trimmed.
    "precheck",
)


#: FEAT-101 3A: the keys of a precheck block that a compact poll keeps. The full
#: block also carries every section/guide pair; the orders, findings and
#: suggested reversals already name every blocked curve.
LOFT_PRECHECK_COMPACT_KEYS = (
    "contract",
    "method",
    "tolerance_mm",
    "tolerance_native",
    "unit_scale_to_mm",
    "samples",
    "status",
    "reason",
    "blocking",
    "blocking_reason",
    "summary",
    "orders",
    "findings",
    "suggested_reverse",
    "closed_unchecked",
    "unverified",
)


def compact_loft_precheck(block: dict[str, Any]) -> dict[str, Any]:
    """Drop the per-pair table from a precheck block; keep the verdict."""
    if not isinstance(block, dict):
        return block
    return {key: block[key] for key in LOFT_PRECHECK_COMPACT_KEYS if key in block}


def bounded_entries(items: list, *, limit: int = SAMPLE_LIMIT) -> dict[str, Any]:
    """Project a list as the unified ``{total, truncated, sample}`` summary."""
    return {
        "total": len(items),
        "truncated": len(items) > limit,
        "sample": list(items[:limit]),
    }


def _bounded_block(block: dict[str, Any], limit: int) -> dict[str, Any]:
    """Re-cap an existing diagnostics block without inventing missing facts.

    The producer's ``total`` is preserved; ``truncated`` only ever turns true,
    and a missing total stays missing when the producer never reported one.
    """
    out = dict(block)
    raw = block.get("sample")
    if isinstance(raw, list) and len(raw) > limit:
        out["sample"] = list(raw[:limit])
        out["truncated"] = True
    return out


def bounded_summary(value: Any, *, limit: int = SAMPLE_LIMIT) -> Any:
    """Project any compact value through the shared bounded-summary contract.

    - lists longer than ``limit`` become ``{total, truncated, sample}`` blocks;
    - dicts already carrying a ``sample`` list (``geometry_deviation``,
      ``feature_errors``, ``failed_model_cleanup`` detail and future
      color/surface receipts) keep their shape and are only re-capped
      defensively;
    - other containers get the same treatment for nested lists;
    - scalars and lists at or below the limit pass through unchanged, so
      existing compact shapes stay byte-identical until a sample overflows.

    Failure reasons, revision, rollback and save/reload evidence are scalars
    and are never touched here.
    """
    if isinstance(value, list):
        return bounded_entries(value, limit=limit) if len(value) > limit else list(value)
    if isinstance(value, dict):
        if isinstance(value.get("sample"), list):
            return _bounded_block(value, limit)
        return {key: bounded_summary(item, limit=limit) for key, item in value.items()}
    return value


#: FEAT-065 T1b: what a compact budget trim keeps of a surface_group_measure
#: ``group`` block (``_status_core``). The block is nested, so the top-level
#: ``OUTCOME_OPERATION_KEYS`` cannot protect it; these measured scalars and the
#: size of the open-edge list survive, the faces/overlap/edge lists do not.
SURFACE_GROUP_OUTCOME_KEYS = (
    "quilt_ids",
    "quilt_count",
    "face_count",
    "boundary_edges",
    "joined_edges",
    "open_edges",
    "gap_max_mm",
    "overlap_area_mm2",
    "state",
    "state_reason",
    "boundary_closed",
    "open_edge_records_total",
    "open_edge_records_truncated",
)


def _finite_number(value: Any) -> float | None:
    return float(value) if type(value) in (int, float) and math.isfinite(value) else None
