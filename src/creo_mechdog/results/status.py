"""Execution/effect status derivation and compaction budget enforcement.

Moved verbatim out of :mod:`creo_mechdog.operation_results` (DEV-118)."""

from __future__ import annotations

from typing import Any

from creo_mechdog.results.limits import (
    EFFECT_STATUSES,
    EXECUTION_STATUSES,
    EXTERNAL_OUTPUT_OPS,
    FAILED_EVIDENCE_KEYS,
    OUTCOME_OPERATION_KEYS,
    PROTECTED_OPERATION_KEYS,
    SAMPLE_LIMIT,
    SURFACE_GROUP_OUTCOME_KEYS,
    compact_loft_precheck,
)


def _execution_counts(operations: list) -> dict[str, int]:
    counts: dict[str, int] = {}
    for operation in operations:
        status = (
            str(operation.get("execution_status")) if isinstance(operation, dict) else "unknown"
        )
        counts[status] = counts.get(status, 0) + 1
    return counts


def _status_core(record: dict[str, Any], *, failed: bool) -> dict[str, Any]:
    keys = (
        PROTECTED_OPERATION_KEYS
        + OUTCOME_OPERATION_KEYS
        # FEAT-101 3A: the precheck verdict is part of a surface_loft outcome, so a
        # passed surface keeps the trimmed block as well; failure evidence stays failed-only.
        + (("precheck",) if record.get("op") == "surface_loft" else ())
        + (FAILED_EVIDENCE_KEYS if failed else ())
    )
    core = {key: record[key] for key in keys if key in record}
    if isinstance(core.get("precheck"), dict):
        core["precheck"] = compact_loft_precheck(core["precheck"])
    if failed and "add_volume_check" in record:
        for key in (
            "volume_before_mm3",
            "volume_after_mm3",
            "material_delta_mm3",
            "material_measurement",
        ):
            if key in record:
                core[key] = record[key]
    placement = record.get("constraint_placement")
    if isinstance(placement, dict):
        core["constraint_placement"] = {
            key: value for key, value in placement.items() if key not in ("transform", "residuals")
        }
    group = record.get("group")
    if record.get("op") == "surface_group_measure" and isinstance(group, dict):
        # FEAT-065 T1b: the measurement lives in the nested group block, which
        # the top-level key sets cannot name; keep its scalars, drop the lists.
        core["group"] = {key: group[key] for key in SURFACE_GROUP_OUTCOME_KEYS if key in group}
    if record.get("op") == "sketch":
        for field, scalars in (
            (
                "profile",
                (
                    "analysis",
                    "area_status",
                    "closed_contour_count",
                    "material_area_mm2",
                    "material_area_basis",
                ),
            ),
            (
                "native_section",
                (
                    "available",
                    "closed_contours",
                    "open_ends",
                    "b_spline_entities",
                    "solved_section_area_mm2",
                ),
            ),
            (
                "geometry_deviation",
                (
                    "available",
                    "max_deviation_mm",
                    "warning_threshold_mm",
                    "exceeds_warning",
                    "enforced",
                    "tolerance_source",
                ),
            ),
        ):
            block = record.get(field)
            if isinstance(block, dict):
                core[field] = {key: block[key] for key in scalars if key in block}
                if field == "geometry_deviation":
                    from creo_mechdog.geometry_deviation import (
                        COMPACT_STAGE_KEYS,
                        displaced_sample,
                    )

                    stages = block.get("stages")
                    if isinstance(stages, dict) and stages:
                        # BUG-241: the per-stage scalars (including the parse and
                        # profile-check stages) are what makes a compact record
                        # say which stage moved the geometry.
                        core[field]["stages"] = {
                            name: {key: stage[key] for key in COMPACT_STAGE_KEYS if key in stage}
                            for name, stage in stages.items()
                            if isinstance(stage, dict)
                        }
                    if block.get("exceeds_warning") is True:
                        moved_items = displaced_sample(block.get("sample"), 5)
                        if moved_items:
                            core[field]["displaced_sample"] = moved_items
        if isinstance(record.get("b_spline_cut_risk"), dict):
            core["b_spline_cut_risk"] = record["b_spline_cut_risk"]
    if failed and isinstance(record.get("geometry_deviation"), dict):
        # BUG-241: a refused record keeps its measured deviation, including the
        # per-stage verdicts, so the compact failure result says which stage
        # refused the geometry and by how much.
        from creo_mechdog.geometry_deviation import compact_geometry_deviation

        core["geometry_deviation"] = compact_geometry_deviation(record["geometry_deviation"])
    dropped_fields = sorted(k for k in record if k not in core and k != "detail_truncated")
    core["detail_truncated"] = True
    if dropped_fields:
        core["truncated_fields"] = dropped_fields[:20]
    core["truncation_warning"] = (
        "Compact view omitted large detail fields to stay within the 32 KiB budget; "
        "fetch full operation fields via creo_get_job(detail='full', section='operations_result') "
        "or section='operations_result[i]'."
    )
    return core


def enforce_compact_budget(summary: dict[str, Any], *, budget: int | None = None) -> dict[str, Any]:
    """Bound one compact job summary to the shared response budget.

    A summary that already fits is returned untouched. Over budget the
    optional detail is removed in stages and every cut carries its markers:

    1. the operation records are capped at ``SAMPLE_LIMIT`` plus one failed
       record outside that window (``operations_total`` /
       ``operations_truncated`` / ``operations_status_counts`` record the
       population), so a failure at the end of a long plan keeps its evidence;
    2. optional detail fields are dropped from the kept records, the failed
       record last (``detail_truncated`` marks each stripped record).

    Failure reasons, revision, rollback, save/reload evidence and the measured
    outcome scalars in ``OUTCOME_OPERATION_KEYS`` (area, closure, counts, ids)
    are never cut: they are small, and without them a trimmed surface receipt
    says nothing but ``detail_truncated``. If that evidence alone still exceeds
    the budget the summary reports the real sizes in ``result_budget`` instead
    of hiding it.
    """
    from creo_mechdog.model_queries import RESPONSE_BUDGET, serialized_size

    limit = RESPONSE_BUDGET if budget is None else budget
    if serialized_size(summary) <= limit:
        return summary
    result = summary.get("result")
    # DEV-122: if explicitly selected per-component audit blocks push a large
    # assembly over the compact byte budget, trim their items to the largest
    # prefix that fits instead of cutting them at the 20-item SAMPLE_LIMIT.
    if isinstance(result, dict):
        for block_key in ("component_cylindrical_axes", "component_bounds"):
            if serialized_size(summary) <= limit:
                return summary
            block = result.get(block_key)
            if not isinstance(block, dict) or not isinstance(block.get("items"), list):
                continue
            items = block["items"]
            total_items = len(items)
            lo, hi = 0, total_items
            block["truncated"] = True
            block["total_count"] = total_items
            while lo < hi:
                mid = (lo + hi + 1) // 2
                block["items"] = items[:mid]
                block["returned_count"] = mid
                if serialized_size(summary) <= limit:
                    lo = mid
                else:
                    hi = mid - 1
            block["items"] = items[:lo]
            block["returned_count"] = lo
        if serialized_size(summary) <= limit:
            return summary
    operations = result.get("operations") if isinstance(result, dict) else None
    if not isinstance(operations, list) or not operations:
        # Everything list-shaped is already sample-bounded; whatever is left
        # is protected evidence or a single oversized block. Report honestly.
        if isinstance(result, dict):
            result["result_budget"] = {
                "budget_bytes": limit,
                "serialized_bytes": serialized_size(summary),
                "exceeded": True,
                "note": (
                    "protected failure/rollback/save evidence or one oversized block "
                    "kept in full; use detail=full sections for the rest"
                ),
            }
        return summary
    failed_index = result.get("failed_operation_index")
    failed_index = failed_index if isinstance(failed_index, int) else None
    if failed_index is not None and not 0 <= failed_index < len(operations):
        failed_index = None
    # Stage 1: cap the detailed records at SAMPLE_LIMIT plus one failed record.
    keep = list(operations[:SAMPLE_LIMIT])
    failed_outside = None
    for position in range(SAMPLE_LIMIT, len(operations)):
        record = operations[position]
        if isinstance(record, dict) and record.get("execution_status") == "failed":
            failed_outside = position
            break
    if failed_index is not None and failed_index >= SAMPLE_LIMIT:
        failed_outside = failed_index
    if failed_outside is not None:
        keep.append(operations[failed_outside])
    result["operations_total"] = len(operations)
    result["operations_truncated"] = len(keep) < len(operations)
    result["operations_status_counts"] = _execution_counts(operations)
    result["operations"] = keep
    if serialized_size(summary) <= limit:
        return summary
    # Stage 2: drop optional detail from the kept records, failed records last.
    for position in range(len(keep) - 1, -1, -1):
        record = keep[position]
        if not isinstance(record, dict):
            continue
        if all(key in PROTECTED_OPERATION_KEYS for key in record):
            continue
        is_failed = (failed_index is not None and operations[failed_index] is record) or record.get(
            "execution_status"
        ) == "failed"
        keep[position] = _status_core(record, failed=is_failed)
        if serialized_size(summary) <= limit:
            return summary
    # Stage 3: protected evidence alone exceeds the budget. Keep it whole.
    result["result_budget"] = {
        "budget_bytes": limit,
        "serialized_bytes": serialized_size(summary),
        "exceeded": True,
        "note": (
            "protected failure/rollback/save evidence kept in full; "
            "use detail=full sections for the rest"
        ),
    }
    return summary


def _execution_status(op: dict[str, Any], job_status: str, failed_index: int | None) -> str:
    if op.get("execution_status") in EXECUTION_STATUSES:
        return str(op["execution_status"])
    # Legacy record: derive only what the retained evidence states. A failed
    # operation index marks exactly that input; everything else stays unknown
    # unless the whole job succeeded.
    index = op.get("index")
    if op.get("succeeded") is True:
        return "succeeded"
    if isinstance(index, int) and failed_index is not None and index == failed_index:
        return "failed"
    if job_status == "succeeded":
        return "succeeded"
    return "unknown"


def _effect_status(
    op: dict[str, Any],
    execution: str,
    job_status: str,
    rollback_confirmed: bool,
    readonly: bool,
    cleanup_confirmed: bool = False,
) -> str:
    if op.get("effect_status") in EFFECT_STATUSES:
        return str(op["effect_status"])
    if execution == "not_executed":
        return "no_effect"
    if job_status == "succeeded" and execution == "succeeded":
        # A successful writable plan saved, reloaded and advanced one revision;
        # a read-only plan confirms that the model itself was not written.
        return "no_effect" if readonly else "committed"
    if rollback_confirmed and execution in ("succeeded", "failed"):
        return "rolled_back"
    # BUG-114: only the managed-model scope is released by a trusted cleanup;
    # external outputs already written are not deleted with the model.
    if (
        cleanup_confirmed
        and execution in ("succeeded", "failed")
        and op.get("op") not in EXTERNAL_OUTPUT_OPS
    ):
        return "no_effect"
    return "unknown"


def normalize_operations(
    operations: Any,
    *,
    job_status: str,
    rollback_confirmed: bool = False,
    readonly: bool = False,
    failed_index: int | None = None,
    cleanup_confirmed: bool = False,
) -> list[dict[str, Any]]:
    """Fill index and the two status fields without fabricating outcomes.

    ``operations`` must already be the native record list. The function never
    adds or drops records, so a job that never produced operation results keeps
    an empty list rather than a synthetic success trail.
    """
    if not isinstance(operations, list):
        return []
    normalized: list[dict[str, Any]] = []
    for position, raw in enumerate(operations):
        op = dict(raw) if isinstance(raw, dict) else {}
        if not isinstance(op.get("index"), int):
            op["index"] = position
        execution = _execution_status(op, job_status, failed_index)
        op["execution_status"] = execution
        op["effect_status"] = _effect_status(
            op, execution, job_status, rollback_confirmed, readonly, cleanup_confirmed
        )
        normalized.append(op)
    return normalized
