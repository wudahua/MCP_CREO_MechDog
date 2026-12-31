"""Shared bounds, keys and small clamping helpers for operation results.

Moved verbatim out of :mod:`creo_mechdog.operation_results` (DEV-118)."""

from __future__ import annotations

import math
from typing import Any

from creo_mechdog.results.field_tiers import derive_keys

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
#: reason beside the terminal state. Derived from ``field_tiers.FIELD_RULES``.
PROTECTED_OPERATION_KEYS = derive_keys("protected_operation")


#: BUG-118 / BUG-299: measured outcome scalars and regression-protected receipts
#: preserved across 32 KiB compact trimming. Derived from ``field_tiers.FIELD_RULES``.
OUTCOME_OPERATION_KEYS = derive_keys("outcome_operation")


#: Failure diagnostics kept in full on the failed record itself.
#: Derived from ``field_tiers.FIELD_RULES``.
FAILED_EVIDENCE_KEYS = derive_keys("failed_evidence")


#: FEAT-101 3A: the keys of a loft precheck block that a compact poll keeps.
#: Derived from ``field_tiers.FIELD_RULES``.
LOFT_PRECHECK_COMPACT_KEYS = derive_keys("loft_precheck", strip_prefix="precheck.")


#: BUG-293: scalar/summary keys preserved for a round/chamfer dry-run precheck
#: block in compact/poll responses. Derived from ``field_tiers.FIELD_RULES``.
ROUND_PRECHECK_COMPACT_KEYS = derive_keys("round_precheck", strip_prefix="precheck.")


def compact_loft_precheck(block: dict[str, Any]) -> dict[str, Any]:
    """Drop the per-pair table from a precheck block; keep the verdict."""
    if not isinstance(block, dict):
        return block
    return {key: block[key] for key in LOFT_PRECHECK_COMPACT_KEYS if key in block}


def compact_precheck(block: dict[str, Any], *, op: str | None = None) -> dict[str, Any]:
    """Project either a round/chamfer or surface_loft precheck block compactly (BUG-293)."""
    if not isinstance(block, dict):
        return block
    is_round = op in ("round", "chamfer") or (
        "non_tangent_edge_count" in block or "half_thickness_warning" in block
    )
    if not is_round:
        return compact_loft_precheck(block)
    out = {key: block[key] for key in ROUND_PRECHECK_COMPACT_KEYS if key in block}
    if "concave_overlap_risk" in block:
        out["concave_overlap_risk"] = block["concave_overlap_risk"]
    tangent_ids = block.get("tangent_edge_ids")
    if isinstance(tangent_ids, list):
        out["tangent_edge_count"] = len(tangent_ids)
        out["tangent_edge_ids"] = (
            bounded_entries(tangent_ids) if len(tangent_ids) > SAMPLE_LIMIT else list(tangent_ids)
        )
    thin_ids = block.get("thin_wall_edge_ids")
    if isinstance(thin_ids, list):
        out["thin_wall_edge_count"] = len(thin_ids)
        if len(thin_ids) <= SAMPLE_LIMIT:
            out["thin_wall_edge_ids"] = list(thin_ids)
    groups = block.get("suggested_groups")
    if isinstance(groups, list):
        out["suggested_groups_count"] = len(groups)
        out["suggested_group_sizes"] = [
            len(g.get("edge_ids", [])) for g in groups if isinstance(g, dict)
        ]
    return out


def compact_craft_precheck(block: dict[str, Any]) -> dict[str, Any]:
    """FEAT-277 compact surface_loft craft_precheck: keep verdicts and anomalies.

    Full per-section and per-pair tables stay available via ``detail='full'``.
    Never fabricates flags: ratios or curvature fields absent in the native
    block stay absent (or keep their explicit ``None``).
    """
    if not isinstance(block, dict):
        return block
    out = {
        key: block[key]
        for key in (
            "contract",
            "checked",
            "status",
            "blocking",
            "warning_count",
            "min_centroid_spacing_mm",
            "max_area_drop_fraction",
            "max_section_radius_mm",
            "coincident_sections",
            "surface_area_mm2",
            "surface_area_to_lateral_estimate_ratio",
            "collapse_ratio_warn_below",
            "method",
        )
        if key in block
    }
    warnings = block.get("warnings")
    if isinstance(warnings, list):
        out["warnings"] = bounded_entries(warnings) if len(warnings) > 8 else list(warnings)
    for sub_key in ("centerline_curvature", "guide_curvature", "lateral_area_estimate"):
        sub = block.get(sub_key)
        if isinstance(sub, dict):
            keep = {
                k: sub[k]
                for k in (
                    "available",
                    "min_curvature_radius_mm",
                    "radius_to_section_radius_ratio",
                    "expected_lateral_area_mm2",
                )
                if k in sub
            }
            out[sub_key] = keep
    phase = block.get("phase_aliasing")
    if isinstance(phase, dict):
        out["phase_aliasing"] = {
            k: phase[k]
            for k in (
                "checked",
                "dominant_harmonic_order",
                "max_phase_step_cycles_per_station",
                "limit_cycles_per_station",
            )
            if k in phase
        }
    pairs = block.get("adjacent_pairs")
    if isinstance(pairs, list):
        flagged = [
            {
                k: p[k]
                for k in ("number_a", "number_b", "area_ratio", "centroid_distance_mm")
                if k in p
            }
            for p in pairs
            if isinstance(p, dict)
            and (
                (isinstance(p.get("area_ratio"), (int, float)) and p["area_ratio"] < 0.80)
                or (isinstance(p.get("area_ratio"), (int, float)) and p["area_ratio"] > 1.25)
                or (
                    isinstance(p.get("centroid_distance_mm"), (int, float))
                    and p["centroid_distance_mm"] < 0.2
                )
            )
        ]
        out["flagged_adjacent_pair_count"] = len(flagged)
        if flagged:
            out["flagged_adjacent_pairs"] = flagged[:SAMPLE_LIMIT]
    return out


def compact_edge_filter_matches(matches: Any) -> Any:
    """Keep per-filter match counts and bounded edge IDs in compact responses (BUG-293/BUG-299)."""
    if not isinstance(matches, list):
        return matches
    out: list[Any] = []
    for item in matches[:SAMPLE_LIMIT]:
        if not isinstance(item, dict):
            out.append(item)
            continue
        entry = {
            key: item[key]
            for key in (
                "kind",
                "scanned_edges",
                "reference_index",
                "filter_index",
                "label",
                "matched_count",
                "expected_count",
                "expected_count_mode",
                # FEAT-178: keeps the derived-mode marker visible in compact receipts.
                "expected_count_mode_source",
                "merge_same_circle",
                "exclude_tangent_edges",
                "propagate_tangent_chain",
                "seed_matched_count",
                "propagated_edge_count",
                "tolerance_mm",
                "effective_length_window_mm",
                "matched_length_range_mm",
                "convexity",
                "selected_count",
                "excluded_tangent_count",
                "excluded_coplanar_count",
            )
            if key in item
        }
        for list_key in (
            "matched_edge_ids",
            "dropped_same_circle_ids",
            "selected_edge_ids",
            "propagated_edge_ids",
        ):
            vals = item.get(list_key)
            if isinstance(vals, list):
                entry[list_key] = bounded_entries(vals) if len(vals) > SAMPLE_LIMIT else list(vals)
        summaries = item.get("matched_edge_summaries")
        if isinstance(summaries, list):
            entry["matched_edge_summaries_count"] = len(summaries)
        out.append(entry)
    if len(matches) > SAMPLE_LIMIT:
        return {"total": len(matches), "truncated": True, "sample": out}
    return out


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
#: ``group`` block (``_status_core``). Derived from ``field_tiers.FIELD_RULES``.
SURFACE_GROUP_OUTCOME_KEYS = derive_keys("surface_group", strip_prefix="group.")


def _finite_number(value: Any) -> float | None:
    return float(value) if type(value) in (int, float) and math.isfinite(value) else None
