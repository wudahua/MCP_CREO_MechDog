"""Native, sketch and surface result annotations.

Moved verbatim out of :mod:`creo_mechdog.operation_results` (DEV-118).
These annotators reference each other (a profile annotation reuses the
surface group readout), so they stay together in one module."""

from __future__ import annotations

import math
from typing import Any

from creo_mechdog.cut_geometry_context import annotate_cut_geometry_context
from creo_mechdog.results.errors import (
    normalize_feature_errors,
    normalize_guard_receipt,
    normalize_rollback_difference,
    normalize_save_failure,
)
from creo_mechdog.results.limits import _finite_number
from creo_mechdog.results.status import normalize_operations
from creo_mechdog.seam_g1 import assess_seam


def annotate_feature_errors(result: dict[str, Any]) -> dict[str, Any]:
    """Project the bounded CompleteFeature error receipt on a failed result.

    Both the report-level block and each operation record's block share the
    same normalization; records without a block are left untouched so legacy
    results never gain synthetic error entries.
    """
    if "feature_errors" in result:
        result["feature_errors"] = normalize_feature_errors(result.get("feature_errors"))
    operations = result.get("operations")
    if isinstance(operations, list):
        for operation in operations:
            if isinstance(operation, dict) and "feature_errors" in operation:
                operation["feature_errors"] = normalize_feature_errors(
                    operation.get("feature_errors")
                )
    return result


def annotate_save_recovery(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the save/rollback diagnostics without fabricating missing blocks."""
    if "save_failure" in result:
        result["save_failure"] = normalize_save_failure(result.get("save_failure"))
    if "rollback_difference" in result:
        result["rollback_difference"] = normalize_rollback_difference(
            result.get("rollback_difference")
        )
    return result


ALIAS_RECEIPT_KEYS = {
    "sheetmetal_flange": ("miter_cuts", "adjacent_bend_ends_allowed"),
}


def alias_receipts_needed(result: dict[str, Any]) -> bool:
    """Whether executed operations lack a receipt that may exist in aliases."""
    return (
        any(
            isinstance(op, dict)
            and isinstance(op.get("op"), str)
            and (
                op.get("execution_status") == "succeeded"
                or ("execution_status" not in op and op.get("succeeded") is True)
            )
            and isinstance(op.get("label"), str)
            and any(key not in op for key in ALIAS_RECEIPT_KEYS.get(op.get("op"), ()))
            for op in result.get("operations", [])
        )
        if isinstance(result.get("operations"), list)
        else False
    )


def annotate_alias_receipts(result: dict[str, Any], aliases: Any = None) -> None:
    """Copy actual per-feature evidence to its successful operation record.

    Old executors put some receipts only in aliases. Do not infer them from
    requests, borrow an alias for a failed step, or overwrite a native record.
    The query path may supply verified sidecar aliases; this helper does no IO.
    """
    aliases = result.get("aliases") if aliases is None else aliases
    if not isinstance(aliases, dict) or not isinstance(result.get("operations"), list):
        return
    for op in result["operations"]:
        if not isinstance(op, dict):
            continue
        execution = op.get("execution_status")
        if execution != "succeeded" and not (execution is None and op.get("succeeded") is True):
            continue
        label = op.get("label")
        alias = aliases.get(label) if isinstance(label, str) else None
        if not isinstance(alias, dict):
            continue
        kind = op.get("op")
        for key in ALIAS_RECEIPT_KEYS.get(kind, ()) if isinstance(kind, str) else ():
            if key not in op and isinstance(alias.get(key), dict):
                op[key] = alias[key]


def _quilt_id(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def annotate_quilt_result_ids(result: dict[str, Any]) -> None:
    """Publish only quilt ids tied to the operation by native evidence (BUG-143).

    Merge aliases and operation details are recorded by the native implementation
    after visiting or opening the result quilt. Fill/mirror can instead be
    identified from the final native inspection's exact feature ownership. Zero
    or several matching quilts stay unidentified; geometry similarity, face
    counts, bounding boxes and record order are not evidence.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return
    aliases = result.get("aliases")
    inspection = result.get("inspection")
    quilts = inspection.get("quilts") if isinstance(inspection, dict) else None
    for record in operations:
        if not isinstance(record, dict):
            continue
        kind = record.get("op")
        if not isinstance(kind, str) or kind not in {"mirror", "surface_fill", "quilt_merge"}:
            continue
        if (
            record.get("execution_status") != "succeeded"
            or record.get("effect_status") != "committed"
        ):
            continue
        label = record.get("label")
        alias = aliases.get(label) if isinstance(aliases, dict) and isinstance(label, str) else None
        if not isinstance(alias, dict) or alias.get("op") != kind:
            alias = None
        feature_id = _quilt_id(record.get("feature_id"))
        alias_feature_id = _quilt_id(alias.get("feature_id")) if alias is not None else None
        if feature_id is None:
            feature_id = alias_feature_id

        quilt_id = None
        if kind == "quilt_merge":
            native_id = _quilt_id(record.get("result_quilt_id"))
            alias_id = _quilt_id(alias.get("quilt_id")) if alias is not None else None
            if native_id is not None and alias_id is not None and native_id != alias_id:
                continue
            quilt_id = native_id if native_id is not None else alias_id
        else:
            quilt_id = _quilt_id(record.get("quilt_id"))
            alias_id = _quilt_id(alias.get("quilt_id")) if alias is not None else None
            if quilt_id is not None and alias_id is not None and quilt_id != alias_id:
                continue
            if quilt_id is None and feature_id is not None and isinstance(quilts, list):
                matches = set()
                for quilt in quilts:
                    if not isinstance(quilt, dict):
                        continue
                    candidate = _quilt_id(quilt.get("quilt_id"))
                    owners = quilt.get("feature_ids")
                    if (
                        candidate is not None
                        and isinstance(owners, list)
                        and any(type(owner) is int and owner == feature_id for owner in owners)
                    ):
                        matches.add(candidate)
                if len(matches) == 1:
                    quilt_id = matches.pop()
        if quilt_id is None:
            continue
        record["quilt_id"] = quilt_id
        if alias is not None and (alias_feature_id is None or alias_feature_id == feature_id):
            alias["quilt_id"] = quilt_id


MATERIAL_EFFECT_TOLERANCE_MM3 = 1e-9


def material_effect_from_delta(delta: Any) -> str | None:
    """BUG-192: derive 'added' / 'removed' / 'unchanged' from measured material_delta_mm3."""
    if isinstance(delta, bool) or not isinstance(delta, (int, float)):
        return None
    value = float(delta)
    if not math.isfinite(value):
        return None
    if value > MATERIAL_EFFECT_TOLERANCE_MM3:
        return "added"
    if value < -MATERIAL_EFFECT_TOLERANCE_MM3:
        return "removed"
    return "unchanged"


def annotate_material_effect(result: dict[str, Any]) -> None:
    """Attach material_effect alongside material_delta_mm3 on measured operations."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return
    for record in operations:
        if not isinstance(record, dict):
            continue
        if "material_delta_mm3" not in record and record.get("op") != "draft":
            continue
        record["material_effect"] = material_effect_from_delta(record.get("material_delta_mm3"))


def annotate_guard_result(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize C++ operation_guard fields and propagate pre-flight unchanged evidence."""
    if "guard" in result:
        normalized = normalize_guard_receipt(result.get("guard"))
        if normalized is not None:
            result["guard"] = normalized
            if normalized["error_code"] and not result.get("error_code"):
                result["error_code"] = normalized["error_code"]
            if normalized["pre_flight_rejection"] and not normalized["mutation_started"]:
                result["model_unchanged"] = True
    return result


def annotate_native_result(
    result: dict[str, Any],
    *,
    readonly: bool,
    inputs: list[dict[str, Any]] | None = None,
    is_new_model: bool = False,
) -> dict[str, Any]:
    """Normalize an accepted native result before it is persisted on the job."""
    # BUG-097 L2: the error receipt is projected even when no operation list
    # exists (a worker-level failure may still carry the structured block).
    annotate_feature_errors(result)
    annotate_guard_result(result)
    # BUG-113: the save/rollback diagnostics keep their raw codes and bounded
    # difference visible on the persisted terminal state.
    annotate_save_recovery(result)
    # FEAT-012/FEAT-008: the bounded failure context rides every failed result,
    # including a failure that never reached an operation (index stays null).
    from creo_mechdog.failure_context import annotate_failed_operation

    annotate_failed_operation(result, inputs)
    operations = result.get("operations")
    if not isinstance(operations, list):
        # No operation record exists (for example the worker never delivered a
        # result). Do not synthesize executed outcomes; leave the field absent.
        return result
    failed_index = result.get("failed_operation_index")
    from creo_mechdog.terminal_effect import cleanup_is_trusted

    result["operations"] = normalize_operations(
        operations,
        job_status="succeeded" if result.get("success") else "failed",
        rollback_confirmed=result.get("rollback_succeeded") is True,
        readonly=readonly,
        failed_index=failed_index if isinstance(failed_index, int) else None,
        cleanup_confirmed=cleanup_is_trusted(result, is_new_model=is_new_model),
    )
    annotate_alias_receipts(result)
    annotate_quilt_result_ids(result)
    from creo_mechdog.geometry_deviation import normalize_solver_receipt

    for operation in result["operations"]:
        if "solver" in operation:
            operation["solver"] = normalize_solver_receipt(operation["solver"])
    annotate_revolve_axis(result)
    annotate_extrude_depth(result, inputs)
    annotate_source_area_status(result)
    annotate_offset_distance_status(result)
    annotate_kept_side_basis(result)
    annotate_surface_group(result)
    annotate_surface_curvature(result)
    annotate_surface_quality(result)
    annotate_sketch_origin_diagnostics(result)
    annotate_sketch_shifted(result)
    annotate_cut_geometry_context(result)
    # BUG-241: the parse and analytic profile-check stages reach the result next
    # to the native ones, so a refused sketch can be told apart from a profile
    # that was already open before the solver ran.
    if inputs is not None:
        from creo_mechdog.geometry_deviation import attach_python_stage_evidence

        attach_python_stage_evidence(result, inputs)
    # BUG-240: keep one line of the cut receipt on the bounded failure block so
    # a zero-material cut is diagnosable from the compact summary.
    from creo_mechdog.cut_geometry_context import attach_failed_operation_summary

    attach_failed_operation_summary(result)
    # BUG-241: the same for the measured geometry deviation of the failing record.
    from creo_mechdog.geometry_deviation import attach_failed_operation_geometry_deviation

    attach_failed_operation_geometry_deviation(result)
    annotate_material_effect(result)
    if inputs is not None:
        annotate_profiles(result, inputs)
        annotate_cut_volume_check(result, inputs)
        annotate_arc_geometry(result, inputs)
        annotate_feature_state(result, inputs)
        annotate_standard_hole(result, inputs)
    if result.get("panel_execution_unconfirmed") is True:
        # The panel exit did not confirm the requested operation. Native
        # success and rollback claims cannot establish its final effect, even
        # when they were supplied explicitly on an operation record. Apply
        # this before any job detail is split or persisted.
        for operation in result["operations"]:
            if operation.get("effect_status") in ("committed", "rolled_back"):
                operation["effect_status"] = "unknown"
    return result


def annotate_cut_volume_check(
    result: dict[str, Any], inputs: list[dict[str, Any]]
) -> dict[str, Any]:
    """BUG-174/BUG-183: compare finite cut removal against analytic or solved prism volume.

    Advisory diagnostic only (never fails or rolls back a partial-overlap cut).
    Flags ``low_removal_warning=true`` when a blind or symmetric cut removes less
    than 5% of ``section_area_mm2 * effective_depth_mm`` (using analytic
    ``profile.material_area_mm2`` or native ``solved_section_area_mm2`` fallback
    for B-spline sections). Also annotates closed B-spline sketches with an
    advisory ``b_spline_cut_risk`` receipt.

    A ``through_all`` (or other non-prism) cut has no analytic depth, so the
    expected volume and ratio stay null instead of the receipt vanishing: the
    measured ``material_removed_mm3`` (and, when the native probe published it,
    the ``material_delta_mm3`` cross-check) must stay visible in the compact
    view — a cut whose fields all disappeared was exactly the BUG-153 blind spot.
    """
    operations = result.get("operations")
    if not isinstance(operations, list) or not isinstance(inputs, list):
        return result
    from creo_mechdog import profile_checks

    sketch_areas: dict[str, float] = {}
    sketch_solved_areas: dict[str, float] = {}
    sketch_bsplines: dict[str, int] = {}
    for record in operations:
        if not isinstance(record, dict) or record.get("op") != "sketch":
            continue
        label = record.get("label")
        profile = record.get("profile")
        area = profile.get("material_area_mm2") if isinstance(profile, dict) else None
        if isinstance(label, str) and label and type(area) in (int, float) and area > 0:
            sketch_areas[label] = float(area)
        native_sec = record.get("native_section")
        if isinstance(native_sec, dict):
            solved_area = _finite_number(native_sec.get("solved_section_area_mm2"))
            if isinstance(label, str) and label and solved_area is not None and solved_area > 0:
                sketch_solved_areas[label] = solved_area
            bspline_count = native_sec.get("b_spline_entities")
            closed_count = native_sec.get("closed_contours")
            if isinstance(bspline_count, int) and bspline_count > 0:
                if isinstance(label, str) and label:
                    sketch_bsplines[label] = bspline_count
                if isinstance(closed_count, int) and closed_count > 0:
                    record.setdefault(
                        "b_spline_cut_risk",
                        {
                            "risk": "creo_bspline_cut_zero_or_undercut",
                            "b_spline_entities": bspline_count,
                            "closed_contours": closed_count,
                            "advisory": True,
                            "advice": (
                                "Closed sketch contains B-spline entities. Creo can report zero "
                                "removal or silent under-cut when extrude mode='cut' consumes a "
                                "closed B-spline section; verify cut_volume_check and "
                                "solved_section_area_mm2 after cutting, or create the B-spline "
                                "with approximation_segments if an approximation is acceptable."
                            ),
                        },
                    )
    aliases = result.get("aliases")
    if isinstance(aliases, dict):
        for label, entry in aliases.items():
            if label in sketch_areas or not isinstance(entry, dict):
                continue
            geom = entry.get("geometry")
            if isinstance(geom, list) and geom:
                try:
                    summary = profile_checks.inspect_profile({"entities": geom})
                except Exception:
                    continue
                area = summary.get("material_area_mm2") if isinstance(summary, dict) else None
                if type(area) in (int, float) and area > 0:
                    sketch_areas[label] = float(area)

    for position, record in enumerate(operations):
        if not isinstance(record, dict) or record.get("op") != "extrude":
            continue
        source = inputs[position] if position < len(inputs) else None
        if not isinstance(source, dict) or source.get("mode") != "cut":
            continue
        removed = _finite_number(record.get("material_removed_mm3"))
        if removed is None or removed <= 0:
            # Fallback: a cut whose removal only reached the before/after probe.
            delta = _finite_number(record.get("material_delta_mm3"))
            if delta is not None and delta < 0:
                removed = -delta
        if removed is None or removed <= 0:
            continue
        depth_block = record.get("extrude_depth")
        depth_type = (
            depth_block.get("effective_depth_type")
            if isinstance(depth_block, dict)
            else source.get("depth_type", "blind")
        )
        depth = (
            _finite_number(depth_block.get("effective_depth_mm"))
            if isinstance(depth_block, dict)
            else _finite_number(source.get("depth"))
        )
        depth2 = (
            _finite_number(depth_block.get("effective_depth2_mm"))
            if isinstance(depth_block, dict)
            else _finite_number(source.get("depth2"))
        )
        if depth_type == "blind" and depth is not None and depth2 is not None and depth2 > 0:
            depth = depth + depth2
        sketch_ref = source.get("sketch")
        analytic_area = sketch_areas.get(sketch_ref) if isinstance(sketch_ref, str) else None
        rec_native_sec = record.get("native_section")
        solved_area = _finite_number(record.get("solved_section_area_mm2"))
        if solved_area is None and isinstance(rec_native_sec, dict):
            solved_area = _finite_number(rec_native_sec.get("solved_section_area_mm2"))
        if solved_area is None and isinstance(sketch_ref, str):
            solved_area = sketch_solved_areas.get(sketch_ref)
        if analytic_area is not None and analytic_area > 0:
            area = analytic_area
            area_source = "analytic_profile"
        elif solved_area is not None and solved_area > 0:
            area = solved_area
            area_source = "native_solved_section"
        else:
            continue
        bsplines = 0
        if isinstance(rec_native_sec, dict) and isinstance(
            rec_native_sec.get("b_spline_entities"), int
        ):
            bsplines = rec_native_sec["b_spline_entities"]
        elif isinstance(sketch_ref, str):
            bsplines = sketch_bsplines.get(sketch_ref, 0)
        depth2_type = (
            depth_block.get("effective_depth2_type")
            if isinstance(depth_block, dict)
            else source.get("depth2_type")
        )
        prism_expected = (
            depth_type in ("blind", "symmetric")
            and depth2_type not in ("to_next", "to_surface")
            and depth is not None
            and depth > 0
        )
        if prism_expected:
            expected = area * depth
            if expected <= 0 or not math.isfinite(expected):
                continue
            ratio: float | None = removed / expected
            low: bool | None = ratio < 0.05
            note = (
                "Cut removed less than 5% of the expected prism volume "
                "(profile_area_mm2 * effective_depth_mm); verify cut direction and "
                "whether the sketch profile overlaps the solid body"
                if low
                else "Cut removal ratio is within normal partial/full intersection range"
            )
        else:
            expected = None
            ratio = None
            low = None
            note = (
                f"depth_type={depth_type} has no analytic prism depth; expected volume and "
                "removal ratio are not evaluated. Compare material_removed_mm3 against "
                "solved_section_area_mm2 times the real penetrated thickness"
            )
        if bsplines > 0:
            note += (
                "; section contains B-spline entities (Creo can silently under-cut closed "
                "B-spline profiles — compare solved_section_area_mm2 against actual_removed_mm3 / "
                "effective_depth_mm or use approximation_segments)"
            )
        check_block: dict[str, Any] = {
            "profile_area_mm2": area,
            "area_source": area_source,
            "solved_section_area_mm2": solved_area,
            "effective_depth_mm": depth,
            "depth_type": depth_type,
            "expected_prism_volume_mm3": expected,
            "actual_removed_mm3": removed,
            "removal_ratio": ratio,
            "low_removal_warning": low,
            "warning_threshold_ratio": 0.05 if prism_expected else None,
            "note": note,
        }
        delta = _finite_number(record.get("material_delta_mm3"))
        if delta is not None:
            check_block["material_delta_mm3"] = delta
            consistent = math.isclose(-delta, removed, rel_tol=1e-6, abs_tol=1e-6)
            check_block["delta_matches_removed"] = consistent
        if bsplines > 0:
            check_block["b_spline_entities"] = bsplines
            check_block["b_spline_cut_risk"] = True
        record["cut_volume_check"] = check_block
    return result


def annotate_standard_hole(result: dict[str, Any], inputs: list[dict[str, Any]]) -> dict[str, Any]:
    """FEAT-035: compose the frozen standard-hole receipt from table plus readback.

    ``thread_metadata`` names the applied table row (series, size, thread depth,
    table identity). ``thread_metadata_verified`` is decided only by the native
    readback of the created feature: a missing or mismatched readback stays
    ``false`` and is never inferred from the request.
    """
    operations = result.get("operations")
    if not isinstance(operations, list) or not isinstance(inputs, list):
        return result
    from creo_mechdog.hole_standards import resolve_standard_hole

    for position, record in enumerate(operations):
        if not isinstance(record, dict) or record.get("op") != "hole":
            continue
        source = inputs[position] if position < len(inputs) else None
        standard = source.get("standard") if isinstance(source, dict) else None
        if not isinstance(standard, dict):
            continue
        try:
            row = resolve_standard_hole(str(standard.get("series")), str(standard.get("size")))
        except ValueError:
            continue
        readback = record.get("thread_readback")
        record["thread_metadata"] = {
            "series": row["series"],
            "size": row["size"],
            "thread_depth_mm": standard.get("thread_depth"),
            "table_id": row["table_id"],
            "table_sha256": row["table_sha256"],
        }
        record["thread_metadata_verified"] = bool(
            isinstance(readback, dict) and readback.get("verified") is True
        )
        if isinstance(readback, dict):
            record["thread_readback"] = readback
    return result


def annotate_feature_state(result: dict[str, Any], inputs: list[dict[str, Any]]) -> dict[str, Any]:
    """Project each feature_state input's target detail onto its own record.

    T02 keeps one terminal record per input; the per-target before/after list
    is a specialized field of that single record. The native executor owns the
    detail, so a missing list stays missing and is never fabricated here.
    """
    from creo_mechdog import feature_state

    operations = result.get("operations")
    if not isinstance(operations, list) or not isinstance(inputs, list):
        return result
    for position, operation in enumerate(operations):
        if not isinstance(operation, dict) or operation.get("op") != "feature_state":
            continue
        source = inputs[position] if position < len(inputs) else None
        if not (isinstance(source, dict) and source.get("op") == "feature_state"):
            continue
        targets = source.get("targets")
        if isinstance(targets, list):
            feature_state.project_operation(operation, targets)
    return result


def _profile_summary(entities: list[dict[str, Any]], tolerance: float | None) -> dict[str, Any]:
    from creo_mechdog.profile_diagnostics import CLOSURE_TOLERANCE_MM, analyze_profile
    from creo_mechdog.weldability import weldability_from_report

    report = analyze_profile(entities, tolerance or CLOSURE_TOLERANCE_MM)
    near = report["categories"]["near_tolerance"]
    # BUG-049/N03: keep bounded endpoint-gap observability in the public
    # projection. The items list is already capped and truncated by the
    # analyzer; the total count and the truncation flag survive the projection
    # so a bounded sample never hides the population size.
    return {
        "source": "input",
        # P-A (2026-11-08 Creo 10 feedback): this area comes from the supplied
        # sketch entities, not from the kernel's removed section. The method
        # label keeps a downstream volume check from treating it as native.
        "method": report.get("method", "analytic-input"),
        "analysis": report["analysis"],
        "arc_geometry": report.get("arc_geometry", []),
        "entity_count": report["entity_count"],
        "contour_count": report["contour_count"],
        "closed_contour_count": report["closed_contour_count"],
        "open_contour_count": report["open_contour_count"],
        "material_area_mm2": report["material_area_mm2"],
        "material_area_basis": report.get("material_area_basis"),
        "area_status": report.get(
            "area_status", "complete" if report.get("analysis") == "complete" else "partial"
        ),
        "area_unavailable_reason": report.get("area_unavailable_reason"),
        "unsupported_entities": report.get("unsupported_entities", []),
        "categories": {name: entry["count"] for name, entry in report["categories"].items()},
        "closure_tolerance_mm": report["closure_tolerance_mm"],
        "max_endpoint_gap_mm": max(
            (contour["max_join_gap_mm"] for contour in report["contours"]), default=0.0
        ),
        "near_tolerance_pairs": {
            "total": near["count"],
            "truncated": near["truncated"],
            "sample": [
                {"entities": item["entities"], "gap_mm": item["gap_mm"]} for item in near["items"]
            ],
        },
        # BUG-101: closure at 1e-4 mm is not weldability. Report the measured
        # endpoint-welding verdict (and the bounded pairs behind it) at sketch
        # time so a caller is not surprised by a later extrude -1.
        "weldability": weldability_from_report(report),
    }


def _source_for(
    operation: dict[str, Any], inputs: list[dict[str, Any]], position: int
) -> dict[str, Any] | None:
    """Locate the input record behind one operation result, if it is unambiguous."""

    def same_label(item: dict[str, Any]) -> bool:
        # Geometry updates carry no label on either side while the native
        # record reports the empty string (FEAT-034/T02).
        return str(item.get("label") or "") == str(operation.get("label") or "")

    source = inputs[position] if position < len(inputs) else None
    if not (
        isinstance(source, dict) and source.get("op") == operation.get("op") and same_label(source)
    ):
        matches = [
            item
            for item in inputs
            if isinstance(item, dict) and item.get("op") == operation.get("op") and same_label(item)
        ]
        source = matches[0] if len(matches) == 1 else None
    return source if isinstance(source, dict) else None


def annotate_profiles(result: dict[str, Any], inputs: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach the analytic input contour report to every sketch result (T06).

    The native section summary is a separate field supplied by the executor;
    this report describes the supplied coordinates and never replaces it.
    """
    operations = result.get("operations")
    if not isinstance(operations, list) or not isinstance(inputs, list):
        return result
    for position, operation in enumerate(operations):
        if not isinstance(operation, dict) or operation.get("op") != "sketch":
            continue
        source = _source_for(operation, inputs, position)
        if isinstance(source, dict):
            if isinstance(source.get("bspline_fit"), list) and source["bspline_fit"]:
                operation["bspline_fit"] = source["bspline_fit"]
            if isinstance(source.get("bspline_fairness"), list) and source["bspline_fairness"]:
                operation["bspline_fairness"] = source["bspline_fairness"]
        entities = source.get("entities") if isinstance(source, dict) else None
        if not isinstance(entities, list) or not entities:
            continue
        try:
            operation["profile"] = _profile_summary(
                entities, source.get("closure_tolerance_mm") if source else None
            )
        except (KeyError, TypeError, ValueError):
            # Diagnostics must never turn a delivered native result into a
            # failure; record that the input report is unavailable instead.
            operation["profile"] = {"source": "input", "analysis": "unavailable"}
    return result


_ARC_ACTUAL_FIELDS = (
    "query_code",
    "frame",
    "start_uv",
    "end_uv",
    "center_uv",
    "radius_mm",
    "start_tangent_uv",
    "end_tangent_uv",
    "dir",
    "sweep_deg",
)


_ARC_MEASURED_FIELDS = (
    "start_uv",
    "end_uv",
    "start_tangent_uv",
    "end_tangent_uv",
    "dir",
    "sweep_deg",
)


def _unknown_arc_actual(query_code: Any = None) -> dict[str, Any]:
    entry: dict[str, Any] = {"source": "unknown", "query_code": query_code, "frame": None}
    entry.update({key: None for key in _ARC_ACTUAL_FIELDS if key not in entry})
    return entry


def project_arc_echo(entities: list[dict[str, Any]], measured: Any) -> list[dict[str, Any]]:
    """Project the executor's measured arc geometry onto the input arcs (FEAT-034).

    Reported values are only ever the executor's own query result (``source=
    "native"``) or explicitly unknown with the raw query code. Requested input
    values are never echoed here as measured geometry.
    """
    by_name: dict[str, dict[str, Any]] = {}
    if isinstance(measured, list):
        for item in measured:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                by_name[item["name"]] = item
    projection: list[dict[str, Any]] = []
    for entity in entities:
        if not isinstance(entity, dict) or entity.get("type") != "arc":
            continue
        name = str(entity.get("name"))
        record = by_name.get(name)
        if isinstance(record, dict) and record.get("source") in ("native", "unknown"):
            entry = {"name": name, "source": record["source"]}
            entry.update({key: record.get(key) for key in _ARC_ACTUAL_FIELDS})
            if entry["source"] == "native" and any(
                entry[key] is None for key in _ARC_MEASURED_FIELDS
            ):
                entry = {"name": name, **_unknown_arc_actual(record.get("query_code"))}
            projection.append(entry)
        else:
            projection.append({"name": name, **_unknown_arc_actual()})
    return projection


_REVOLVE_AXIS_SOURCES = ("explicit", "internal_centerline", "unknown")


_REVOLVE_AXIS_KINDS = ("datum_axis", "surface", "section_centerline", "unknown")


_REVOLVE_AXIS_FRAMES = ("model", "sketch_local")


_REVOLVE_AXIS_RESOLUTION_FIELDS = (
    "feature_axis_query_code",
    "axis_item_query_code",
    "axis_surface_query_code",
    "section_centerline_count",
    "section_query_code",
)


def _finite_vector(value: Any, size: int) -> list[float] | None:
    if not isinstance(value, list) or len(value) != size:
        return None
    if any(type(item) not in (int, float) or not math.isfinite(item) for item in value):
        return None
    return [float(item) for item in value]


def _axis_code(value: Any) -> int | None:
    return value if type(value) is int else None


def _unknown_revolve_axis() -> dict[str, Any]:
    return {
        "source": "unknown",
        "kind": "unknown",
        "id": None,
        "frame": None,
        "origin": None,
        "direction": None,
        "length_unit": None,
        "geometry_known": False,
        "query_code": None,
        "resolution": {key: None for key in _REVOLVE_AXIS_RESOLUTION_FIELDS},
    }


def normalize_revolve_axis(block: Any) -> dict[str, Any] | None:
    """Validate the executor's resolved revolve-axis report (FEAT-008/T09B).

    Values are only ever the executor's own query results; request parameters
    are never echoed as measured geometry. A record whose measured fields
    cannot be trusted degrades to explicit unknown (null values plus the raw
    query codes) instead of keeping numbers of unclear provenance. A missing
    block stays missing (legacy jobs) and is never fabricated from inputs.
    """
    if not isinstance(block, dict):
        return _unknown_revolve_axis()
    source = block.get("source")
    kind = block.get("kind")
    frame = block.get("frame")
    entry = _unknown_revolve_axis()
    entry["source"] = source if source in _REVOLVE_AXIS_SOURCES else "unknown"
    entry["kind"] = kind if kind in _REVOLVE_AXIS_KINDS else "unknown"
    feature_id = block.get("id")
    entry["id"] = feature_id if type(feature_id) is int and feature_id >= 0 else None
    entry["length_unit"] = (
        block.get("length_unit") if isinstance(block.get("length_unit"), dict) else None
    )
    entry["query_code"] = _axis_code(block.get("query_code"))
    resolution = block.get("resolution")
    if isinstance(resolution, dict):
        for key in _REVOLVE_AXIS_RESOLUTION_FIELDS:
            entry["resolution"][key] = _axis_code(resolution.get(key))
    frame_ok = frame in _REVOLVE_AXIS_FRAMES
    size = 3 if frame == "model" else 2
    origin = _finite_vector(block.get("origin"), size) if frame_ok else None
    direction = _finite_vector(block.get("direction"), size) if frame_ok else None
    known = block.get("geometry_known") is True
    if known and frame_ok and origin is not None and direction is not None:
        entry["frame"] = frame
        entry["origin"] = origin
        entry["direction"] = direction
        entry["geometry_known"] = True
    return entry


def annotate_revolve_axis(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the revolve_axis block on each revolve operation record.

    The request's axis is never read here: an unreported or uninterpretable
    axis stays unknown rather than being backfilled from the request.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") != "revolve":
            continue
        if "revolve_axis" not in operation:
            continue
        operation["revolve_axis"] = normalize_revolve_axis(operation.get("revolve_axis"))
    return result


# W05: frozen receipt of "what the caller asked for" vs "what the created
# feature tree stored". A null request field means the field was omitted (the
# omission is captured before schema defaults are applied); a null effective
# field means the tree did not yield a value. Neither side is backfilled from
# the other, and through_all never gains a fabricated blind depth.
EXTRUDE_DEPTH_FIELDS = (
    "source",
    "query_code",
    "requested_depth_type",
    "requested_depth_mm",
    "effective_depth_type",
    "effective_depth_mm",
    "defaulted_fields",
)


EXTRUDE_DEPTH_TYPES = ("blind", "through_all", "symmetric", "to_next", "to_surface")
EXTRUDE_DEPTH2_TYPES = ("blind", "to_next", "to_surface")


EXTRUDE_DEPTH_SOURCES = ("feature_tree", "unknown")


EXTRUDE_DEPTH_DEFAULTED = ("depth", "depth_type")


def _finite_scalar(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def normalize_extrude_depth(block: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {key: None for key in EXTRUDE_DEPTH_FIELDS}
    entry["source"] = "unknown"
    entry["defaulted_fields"] = []
    if not isinstance(block, dict):
        return entry
    source = block.get("source")
    entry["source"] = source if source in EXTRUDE_DEPTH_SOURCES else "unknown"
    code = block.get("query_code")
    entry["query_code"] = code if type(code) is int else None
    requested_type = block.get("requested_depth_type")
    entry["requested_depth_type"] = (
        requested_type if requested_type in EXTRUDE_DEPTH_TYPES else None
    )
    entry["requested_depth_mm"] = _finite_scalar(block.get("requested_depth_mm"))
    effective_type = block.get("effective_depth_type")
    entry["effective_depth_type"] = (
        effective_type if effective_type in EXTRUDE_DEPTH_TYPES else None
    )
    entry["effective_depth_mm"] = _finite_scalar(block.get("effective_depth_mm"))
    for extra_key in (
        "requested_depth2_mm",
        "effective_depth2_mm",
        "effective_total_depth_mm",
        "requested_draft_angle_deg",
        "effective_draft_angle_deg",
    ):
        val = _finite_scalar(block.get(extra_key))
        if val is not None:
            entry[extra_key] = val
    for depth2_type_key in ("requested_depth2_type", "effective_depth2_type"):
        val_str = block.get(depth2_type_key)
        if val_str in EXTRUDE_DEPTH2_TYPES:
            entry[depth2_type_key] = val_str
    if isinstance(block.get("draft_enabled"), bool):
        entry["draft_enabled"] = block["draft_enabled"]
    defaulted = block.get("defaulted_fields")
    if isinstance(defaulted, list):
        entry["defaulted_fields"] = [
            field for field in EXTRUDE_DEPTH_DEFAULTED if field in defaulted
        ]
    # 0.50.1 feedback report II-1 (Creo 9 dispatch B): direction="symmetric"
    # carries the TOTAL span (Creo PRO_EXT_DEPTH_SYMMETRIC semantics), so
    # depth=74 builds +/-37 mm. Spell the interpretation out on the receipt
    # so both sides can be verified without re-deriving the convention.
    if entry["effective_depth_type"] == "symmetric":
        value = entry["effective_depth_mm"]
        if value is not None:
            entry["depth_semantics"] = "total_span"
            entry["per_side_mm"] = value / 2.0
    return entry


def annotate_symmetric_depth_semantics(entry: dict[str, Any], direction: Any) -> None:
    """Label the request side of a direction="symmetric" extrude.

    The public API spells the symmetric depth mode as ``direction`` (depth_type
    is only blind/through_all), so the requested breakdown is derived from the
    operation's direction when the depth block alone cannot know it. Only real
    request values are halved; nothing is backfilled.
    """
    if direction != "symmetric":
        return
    entry.setdefault("depth_semantics", "total_span")
    requested = entry.get("requested_depth_mm")
    if isinstance(requested, (int, float)) and not isinstance(requested, bool):
        entry.setdefault("requested_per_side_mm", float(requested) / 2.0)


def annotate_extrude_depth(result: dict[str, Any], inputs: Any = None) -> dict[str, Any]:
    """Normalize the extruded feature's depth receipt on its own record.

    A record without the block (legacy jobs or a failed create) is left alone;
    the projection never invents a receipt from the request.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    input_list = inputs if isinstance(inputs, list) else []
    for position, operation in enumerate(operations):
        if not isinstance(operation, dict) or operation.get("op") != "extrude":
            continue
        if "extrude_depth" not in operation:
            continue
        entry = normalize_extrude_depth(operation.get("extrude_depth"))
        direction = operation.get("direction")
        if direction is None and position < len(input_list):
            source = input_list[position]
            if isinstance(source, dict):
                direction = source.get("direction")
        annotate_symmetric_depth_semantics(entry, direction)
        operation["extrude_depth"] = entry
    return result


# BUG-112: surface_offset reports the source quilt area beside this receipt.
# ``available`` is only ever the executor's own success flag; a failed Init, a
# successful Init without a handle, or a failed measurement stays unavailable
# with its code and reason. A record with an unavailable area can never keep a
# finite measured offset distance: the two measurements are one claim.
def normalize_source_area_status(block: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "available": False,
        "init_code": None,
        "query_code": None,
        "reason": None,
    }
    if not isinstance(block, dict):
        entry["reason"] = "source_area_status_missing"
        return entry
    init_code = block.get("init_code")
    entry["init_code"] = init_code if type(init_code) is int else None
    query_code = block.get("query_code")
    entry["query_code"] = query_code if type(query_code) is int else None
    reason = block.get("reason")
    entry["reason"] = reason if isinstance(reason, str) and reason else None
    entry["available"] = block.get("available") is True
    if not entry["available"] and entry["reason"] is None:
        entry["reason"] = "source_area_unavailable"
    return entry


def annotate_source_area_status(result: dict[str, Any]) -> dict[str, Any]:
    """Project the surface_offset source-area receipt onto its own record.

    A record without the block stays untouched (legacy jobs are never given a
    synthetic receipt). When the receipt says the area is unavailable, the
    source area and the derived offset distance are nulls: neither may outlive
    the evidence that produced them.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") != "surface_offset":
            continue
        if "source_area_status" not in operation:
            continue
        status = normalize_source_area_status(operation.get("source_area_status"))
        operation["source_area_status"] = status
        if not status["available"]:
            operation["source_area_mm2"] = None
            operation["measured_offset_distance_mm"] = None
        elif "measured_offset_distance_mm" in operation:
            operation["measured_offset_distance_mm"] = _finite_scalar(
                operation.get("measured_offset_distance_mm")
            )
    return result


# FEAT-039/R01: the offset distance is a derived measurement, not the request
# echo. The executor only publishes it when the source is a single planar face
# and the part had no solid before the offset; every other shape keeps the value
# null with a reason. The receipt below says which basis produced it.
OFFSET_DISTANCE_SOURCES = ("volume_over_source_area",)


def normalize_offset_distance_status(block: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "available": False,
        "source": None,
        "query_code": None,
        "reason": None,
    }
    if not isinstance(block, dict):
        entry["reason"] = "offset_distance_status_missing"
        return entry
    code = block.get("query_code")
    entry["query_code"] = code if type(code) is int else None
    reason = block.get("reason")
    entry["reason"] = reason if isinstance(reason, str) and reason else None
    entry["available"] = block.get("available") is True
    source = block.get("source")
    entry["source"] = source if source in OFFSET_DISTANCE_SOURCES else None
    if entry["available"] and entry["source"] is None:
        entry["available"] = False
        entry["reason"] = entry["reason"] or "offset_distance_source_unknown"
    if not entry["available"] and entry["reason"] is None:
        entry["reason"] = "offset_distance_unavailable"
    return entry


def annotate_offset_distance_status(result: dict[str, Any]) -> dict[str, Any]:
    """Project the surface_offset distance receipt onto its own record.

    A record without the block stays untouched (legacy jobs are never given a
    synthetic receipt). An unavailable or malformed receipt nulls the measured
    distance and a non-finite "available" measurement is downgraded: the number
    may never outlive the basis that produced it.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") != "surface_offset":
            continue
        if "offset_distance_status" not in operation:
            continue
        status = normalize_offset_distance_status(operation.get("offset_distance_status"))
        measured = _finite_scalar(operation.get("measured_offset_distance_mm"))
        if status["available"] and (measured is None or measured < 0):
            status["available"] = False
            status["reason"] = status["reason"] or "offset_distance_not_finite"
        operation["offset_distance_status"] = status
        operation["measured_offset_distance_mm"] = measured if status["available"] else None
    return result


# FEAT-039/H06: the §4.5 kept-side evidence of surface_trim. The executor now
# samples the target and retained regions (tessellation triangles) and reports
# the centroid, axis-aligned bounds and world normal beside the status that
# produced each one. This projection only enforces the frozen rule that a value
# never outlives its status: an unavailable status nulls its value, a point or
# bbox without a known unit scale stays null, and a non-planar region has no
# direction. Blocks that were never reported stay untouched (legacy jobs are
# never given a synthetic receipt).
KEPT_SIDE_VALUE_KEYS = (
    ("target_centroid", "target_centroid_status", "point"),
    ("kept_centroid", "kept_centroid_status", "point"),
    ("target_bbox_mm", "target_bbox_status", "bbox"),
    ("kept_bbox_mm", "kept_bbox_status", "bbox"),
    ("target_direction", "target_direction_status", "direction"),
    ("kept_direction", "kept_direction_status", "direction"),
)


#: Diagnostics reported beside the measurement status. They ride through
#: unchanged: this projection never derives or repairs them.
KEPT_SIDE_STATUS_DIAGNOSTICS = (
    "source",
    "planar",
    "face_count",
    "triangle_count",
    "tessellation_complete",
    "max_normal_deviation_deg",
)


def _finite_vector(value: Any, size: int) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    entries: list[float] = []
    for item in value:
        scalar = _finite_scalar(item)
        if scalar is None:
            return None
        entries.append(scalar)
    return entries


def _bbox_value(value: Any) -> dict[str, list[float]] | None:
    if not isinstance(value, dict):
        return None
    minimum = _finite_vector(value.get("min"), 3)
    maximum = _finite_vector(value.get("max"), 3)
    size = _finite_vector(value.get("size"), 3)
    if minimum is None or maximum is None or size is None:
        return None
    return {"min": minimum, "max": maximum, "size": size}


def normalize_region_measurement_status(block: Any, key: str) -> dict[str, Any]:
    """One measurement status of the kept-side evidence (§4.4.1 shape)."""
    label = key[:-7] if key.endswith("_status") else key
    entry: dict[str, Any] = {
        "available": False,
        "reason": None,
        "query_code": None,
        "scale_to_mm_known": False,
        "unit_name": None,
    }
    if not isinstance(block, dict):
        entry["reason"] = f"{label}_missing"
        return entry
    entry["available"] = block.get("available") is True
    reason = block.get("reason")
    entry["reason"] = reason if isinstance(reason, str) and reason else None
    code = block.get("query_code")
    entry["query_code"] = code if type(code) is int else None
    unit = block.get("unit_name")
    entry["unit_name"] = unit if isinstance(unit, str) and unit else None
    entry["scale_to_mm_known"] = block.get("scale_to_mm_known") is True
    for diagnostic in KEPT_SIDE_STATUS_DIAGNOSTICS:
        if diagnostic in block:
            entry[diagnostic] = block.get(diagnostic)
    if not entry["available"] and entry["reason"] is None:
        entry["reason"] = f"{label}_unavailable"
    return entry


def _kept_side_value(
    value: Any, shape: str, status: dict[str, Any]
) -> list[float] | dict[str, list[float]] | None:
    if not status["available"]:
        return None
    if shape == "point":
        if not status["scale_to_mm_known"]:
            return None
        return _finite_vector(value, 3)
    if shape == "bbox":
        if not status["scale_to_mm_known"]:
            return None
        return _bbox_value(value)
    # A direction is unitless, but a non-planar region has no single normal.
    if status.get("planar") is not True:
        return None
    return _finite_vector(value, 3)


def normalize_kept_side_basis(basis: Any) -> dict[str, Any] | None:
    """Normalize one surface_trim ``kept_side_basis`` block.

    Unknown keys (keep_side, tool_normal, ...) pass through unchanged; the
    measured values are only ever dropped, never invented or repaired.
    """
    if not isinstance(basis, dict):
        return None
    cleaned = dict(basis)
    for value_key, status_key, shape in KEPT_SIDE_VALUE_KEYS:
        if status_key not in cleaned and value_key not in cleaned:
            continue
        status = normalize_region_measurement_status(cleaned.get(status_key), status_key)
        cleaned[status_key] = status
        cleaned[value_key] = _kept_side_value(cleaned.get(value_key), shape, status)
    if "centroid_status" in cleaned:
        cleaned["centroid_status"] = normalize_region_measurement_status(
            cleaned.get("centroid_status"), "centroid_status"
        )
    target = _finite_vector(cleaned.get("target_centroid"), 3)
    kept = _finite_vector(cleaned.get("kept_centroid"), 3)
    if "centroid_delta_mm" in cleaned:
        cleaned["centroid_delta_mm"] = (
            _finite_vector(cleaned.get("centroid_delta_mm"), 3)
            if target is not None and kept is not None
            else None
        )
    if "signed_offset_status" in cleaned:
        status = normalize_region_measurement_status(
            cleaned.get("signed_offset_status"), "signed_offset_status"
        )
        measured = _finite_scalar(cleaned.get("signed_offset_mm"))
        if status["available"] and (measured is None or not status["scale_to_mm_known"]):
            status["available"] = False
            status["reason"] = status["reason"] or (
                "signed_offset_not_finite" if measured is None else "unit_scale_unknown"
            )
        cleaned["signed_offset_status"] = status
        cleaned["signed_offset_mm"] = measured if status["available"] else None
    elif cleaned.get("signed_offset_mm") is not None:
        # A number without a status is an unbacked claim.
        cleaned["signed_offset_mm"] = None
    return cleaned


def annotate_kept_side_basis(result: dict[str, Any]) -> dict[str, Any]:
    """Project the surface_trim kept-side evidence before it is persisted."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") != "surface_trim":
            continue
        if "kept_side_basis" not in operation:
            continue
        basis = normalize_kept_side_basis(operation.get("kept_side_basis"))
        if basis is not None:
            operation["kept_side_basis"] = basis
    return result


# FEAT-039/H04: the group-level boundary receipt of surface_group_measure (and
# of the surface_loft block that carries the same shape). The native executor
# measures the real boundary; this projection only enforces §4.4.1 — a value
# never outlives its own status, and an unknown unit scale keeps the mm value
# null. It never computes a gap, an overlap or a state.
SURFACE_GROUP_STATES = ("closed", "open", "micro_gap", "overlap")


#: FEAT-065 T1b: the bound of ``group.open_edge_records`` (native/surface_group.cpp
#: SURFACE_GROUP_OPEN_EDGE_RECORD_LIMIT). The projection re-applies it, so a
#: receipt never lists more records than the bound it advertises.
SURFACE_GROUP_OPEN_EDGE_RECORD_LIMIT = 32


_OPEN_EDGE_RECORD_KEYS = (
    "open_edge_records",
    "open_edge_records_total",
    "open_edge_records_truncated",
    "open_edge_records_status",
)


def _open_edge_point(value: Any) -> list[float] | None:
    if not isinstance(value, list) or len(value) != 3:
        return None
    coordinates = [_finite_scalar(item) for item in value]
    return None if any(item is None for item in coordinates) else coordinates


def _normalize_open_edge_record(record: dict[str, Any], mm_known: bool) -> dict[str, Any]:
    """Keep one open edge record's ids; mm values only with a known unit scale."""
    item = dict(record)
    for key in ("edge_id", "surface_id", "quilt_id"):
        value = item.get(key)
        item[key] = value if type(value) is int and value >= 0 else None
    length = _finite_scalar(item.get("length_mm"))
    item["length_mm"] = length if mm_known and length is not None and length > 0.0 else None
    ends = item.get("endpoints_mm")
    points = [_open_edge_point(end) for end in ends] if isinstance(ends, list) else []
    valid = len(points) == 2 and all(point is not None for point in points)
    item["endpoints_mm"] = points if mm_known and valid else None
    if "midpoint_mm" in item:
        mid = _open_edge_point(item.get("midpoint_mm"))
        item["midpoint_mm"] = mid if mm_known else None
    if "normal" in item:
        item["normal"] = _open_edge_point(item.get("normal"))
    if "inward_direction" in item:
        item["inward_direction"] = _open_edge_point(item.get("inward_direction"))
    return item


def _normalize_open_edge_records(cleaned: dict[str, Any], open_available: bool) -> None:
    """FEAT-065 T1b: the open boundary edge list never outlives its status.

    The list shares the boundary visit of ``open_edges``: an unavailable visit
    nulls the list, its total and its truncation marker. An unknown unit scale
    keeps the ids and nulls every mm value. More records than the bound are cut
    and marked truncated; the native total is kept when it is consistent.
    """
    status = cleaned.get("open_edge_records_status")
    records = cleaned.get("open_edge_records")
    if not (
        open_available
        and isinstance(status, dict)
        and status.get("available") is True
        and isinstance(records, list)
    ):
        cleaned["open_edge_records"] = None
        cleaned["open_edge_records_total"] = None
        cleaned["open_edge_records_truncated"] = None
        return
    mm_known = status.get("scale_to_mm_known") is True
    kept = [
        _normalize_open_edge_record(record, mm_known)
        for record in records[:SURFACE_GROUP_OPEN_EDGE_RECORD_LIMIT]
        if isinstance(record, dict)
    ]
    total = cleaned.get("open_edge_records_total")
    if type(total) is not int or total < len(records):
        total = None
    cleaned["open_edge_records"] = kept
    cleaned["open_edge_records_total"] = total
    cleaned["open_edge_records_truncated"] = (
        cleaned.get("open_edge_records_truncated") is True
        or len(kept) < len(records)
        or (total is not None and total > len(kept))
    )


def normalize_surface_group(group: Any) -> dict[str, Any] | None:
    """Normalize one native ``group`` block; unknown keys pass through."""
    if not isinstance(group, dict):
        return None
    cleaned = dict(group)
    open_status = cleaned.get("open_edges_status")
    open_available = isinstance(open_status, dict) and open_status.get("available") is True
    open_edges = cleaned.get("open_edges")
    cleaned["open_edges"] = (
        open_edges if open_available and type(open_edges) is int and open_edges >= 0 else None
    )
    if any(key in cleaned for key in _OPEN_EDGE_RECORD_KEYS):
        _normalize_open_edge_records(cleaned, open_available)

    gap_status = cleaned.get("gap_max_status")
    gap_available = isinstance(gap_status, dict) and gap_status.get("available") is True
    gap = _finite_scalar(cleaned.get("gap_max_mm"))
    cleaned["gap_max_mm"] = gap if gap_available and gap is not None else None

    overlap_status = cleaned.get("overlap_status")
    overlap_available = isinstance(overlap_status, dict) and overlap_status.get("available") is True
    area = _finite_scalar(cleaned.get("overlap_area_mm2"))
    cleaned["overlap_area_mm2"] = area if overlap_available and area is not None else None
    if isinstance(overlap_status, dict) and not overlap_available:
        # `detected` is a conclusion drawn from the measurement, so an
        # unavailable measurement cannot keep a conclusion.
        overlap_status = dict(overlap_status)
        overlap_status["detected"] = None
        cleaned["overlap_status"] = overlap_status

    state = cleaned.get("state")
    if state not in SURFACE_GROUP_STATES:
        cleaned["state"] = None
        if cleaned.get("state_reason") is None:
            cleaned["state_reason"] = "surface_group_state_unknown"
    boundary_closed = cleaned.get("boundary_closed")
    cleaned["boundary_closed"] = boundary_closed if isinstance(boundary_closed, bool) else None
    return cleaned


def annotate_surface_group(result: dict[str, Any]) -> dict[str, Any]:
    """Project the group boundary receipt before it is persisted."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict):
            continue
        if operation.get("op") == "surface_group_measure":
            if "group" in operation:
                group = normalize_surface_group(operation.get("group"))
                if group is not None:
                    operation["group"] = group
        elif operation.get("op") in ("surface_loft", "surface_boundary_fill"):
            block = operation.get("surface_group")
            if isinstance(block, dict) and "group" in block:
                group = normalize_surface_group(block.get("group"))
                if group is not None:
                    block["group"] = group
    return result


CURVATURE_VALUE_KEYS = (
    "max_abs_curvature_per_mm",
    "min_curvature_radius_mm",
    "max_curvature_per_mm",
    "min_curvature_per_mm",
    "max_radius_mm",
    "min_radius_mm",
)


def _status_is_available(status: Any) -> bool:
    return isinstance(status, dict) and status.get("available") is True


def _null_curvature_values(record: dict[str, Any]) -> dict[str, Any]:
    for key in CURVATURE_VALUE_KEYS:
        if key in record:
            record[key] = None
    return record


def normalize_surface_curvature_face(face: Any) -> Any:
    """Enforce §4.4.1 on one member face block; unknown keys pass through."""
    if not isinstance(face, dict):
        return face
    cleaned = dict(face)
    for key, status_key in (
        ("max_abs_curvature_per_mm", "max_abs_curvature_status"),
        ("min_curvature_radius_mm", "min_curvature_radius_status"),
    ):
        if key not in cleaned:
            continue
        available = _status_is_available(cleaned.get(status_key))
        value = cleaned.get(key)
        cleaned[key] = (
            value
            if available and isinstance(value, (int, float)) and not isinstance(value, bool)
            else None
        )
    points = cleaned.get("points")
    if isinstance(points, list):
        projected = []
        for point in points:
            if not isinstance(point, dict):
                projected.append(point)
                continue
            point_cleaned = dict(point)
            if not _status_is_available(point_cleaned.get("status")):
                _null_curvature_values(point_cleaned)
            projected.append(point_cleaned)
        cleaned["points"] = projected
    return cleaned


def normalize_surface_curvature(receipt: Any) -> dict[str, Any] | None:
    """Normalize the native curvature/G1 receipt; no value is recomputed."""
    if not isinstance(receipt, dict):
        return None
    cleaned = dict(receipt)
    faces = cleaned.get("faces")
    if isinstance(faces, list):
        cleaned["faces"] = [normalize_surface_curvature_face(face) for face in faces]
    summary = cleaned.get("summary")
    if isinstance(summary, dict):
        summary = dict(summary)
        summary["max_abs_curvature_per_mm"] = (
            summary.get("max_abs_curvature_per_mm")
            if _status_is_available(summary.get("max_abs_curvature_status"))
            and isinstance(summary.get("max_abs_curvature_per_mm"), (int, float))
            and not isinstance(summary.get("max_abs_curvature_per_mm"), bool)
            else None
        )
        summary["min_curvature_radius_mm"] = (
            summary.get("min_curvature_radius_mm")
            if _status_is_available(summary.get("min_curvature_radius_status"))
            and isinstance(summary.get("min_curvature_radius_mm"), (int, float))
            and not isinstance(summary.get("min_curvature_radius_mm"), bool)
            else None
        )
        cleaned["summary"] = summary
    angle = cleaned.get("g1_max_angle_deg")
    threshold = cleaned.get("g1_threshold_deg")
    if not _status_is_available(cleaned.get("g1_status")):
        cleaned["g1_max_angle_deg"] = None
        cleaned["within_g1"] = None
    else:
        cleaned["g1_max_angle_deg"] = (
            angle if isinstance(angle, (int, float)) and not isinstance(angle, bool) else None
        )
        # The threshold only labels the measured angle; the angle itself is
        # never replaced by the marker.
        if (
            cleaned["g1_max_angle_deg"] is not None
            and isinstance(threshold, (int, float))
            and not isinstance(threshold, bool)
        ):
            cleaned["within_g1"] = cleaned["g1_max_angle_deg"] <= threshold
        else:
            cleaned["within_g1"] = None
    points = cleaned.get("g1_points")
    if isinstance(points, list):
        projected = []
        for point in points:
            if not isinstance(point, dict):
                projected.append(point)
                continue
            point_cleaned = dict(point)
            angle = point_cleaned.get("angle_deg")
            point_cleaned["angle_deg"] = (
                angle if isinstance(angle, (int, float)) and not isinstance(angle, bool) else None
            )
            projected.append(point_cleaned)
        cleaned["g1_points"] = projected
    return cleaned


def annotate_surface_curvature(result: dict[str, Any]) -> dict[str, Any]:
    """Project the curvature/G1 receipt before it is persisted."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if isinstance(operation, dict) and operation.get("op") == "surface_curvature":
            cleaned = normalize_surface_curvature(operation)
            if cleaned is not None:
                operation.clear()
                operation.update(cleaned)
    return result


def annotate_arc_geometry(result: dict[str, Any], inputs: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach the measured arc echo to sketch creation and update records."""
    operations = result.get("operations")
    if not isinstance(operations, list) or not isinstance(inputs, list):
        return result
    for position, operation in enumerate(operations):
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "update_sketch_geometry",
        ):
            continue
        source = _source_for(operation, inputs, position)
        if isinstance(source, dict):
            if isinstance(source.get("bspline_fit"), list) and source["bspline_fit"]:
                operation["bspline_fit"] = source["bspline_fit"]
            if isinstance(source.get("bspline_fairness"), list) and source["bspline_fairness"]:
                operation["bspline_fairness"] = source["bspline_fairness"]
        entities = source.get("entities") if isinstance(source, dict) else None
        if not isinstance(entities, list) or not entities:
            continue
        operation["arc_geometry"] = project_arc_echo(entities, operation.get("arc_geometry"))
    return result


# BUG-095: frozen contract of the executor's sketch-origin rejection evidence.
# Fields are computed by the executor from the actual support plane; this
# projection only validates their shape and never recomputes or backfills them
# from the request.
_SKETCH_ORIGIN_DIAGNOSTIC_FIELDS = (
    "status",
    "distance_to_plane_mm",
    "signed_distance_to_plane_mm",
    "origin_tolerance_mm",
    "support_plane",
    "requested_origin",
    "suggested_origin",
)


def _unknown_sketch_origin_diagnostics() -> dict[str, Any]:
    entry: dict[str, Any] = {key: None for key in _SKETCH_ORIGIN_DIAGNOSTIC_FIELDS}
    entry["status"] = "unknown"
    return entry


def normalize_sketch_origin_diagnostics(block: Any) -> dict[str, Any]:
    """Validate the executor's sketch-origin rejection evidence (BUG-095).

    Values are only ever the executor's own measurements against the actual
    support plane; the request's origin is never echoed here as evidence. A
    record whose numbers cannot be trusted degrades to explicit unknown (null
    fields plus the raw status) instead of keeping values of unclear
    provenance. A missing block stays missing (legacy jobs) and is never
    fabricated.
    """
    if not isinstance(block, dict):
        return _unknown_sketch_origin_diagnostics()
    status = block.get("status")
    entry: dict[str, Any] = {
        "status": status if isinstance(status, str) and status else "unknown",
        "distance_to_plane_mm": _finite_number(block.get("distance_to_plane_mm")),
        "signed_distance_to_plane_mm": _finite_number(block.get("signed_distance_to_plane_mm")),
        "origin_tolerance_mm": _finite_number(block.get("origin_tolerance_mm")),
        "support_plane": None,
        "requested_origin": _finite_vector(block.get("requested_origin"), 3),
        "suggested_origin": _finite_vector(block.get("suggested_origin"), 3),
    }
    plane = block.get("support_plane")
    if isinstance(plane, dict):
        normal = _finite_vector(plane.get("normal"), 3)
        constant = _finite_number(plane.get("constant_mm"))
        # The executor normalizes the support normal; a non-unit normal means
        # the block cannot be trusted as reported.
        if (
            normal is not None
            and constant is not None
            and abs(sum(item * item for item in normal) - 1) <= 1e-6
        ):
            entry["support_plane"] = {"normal": normal, "constant_mm": constant}
    distance = entry["distance_to_plane_mm"]
    signed = entry["signed_distance_to_plane_mm"]
    if distance is not None and signed is not None and abs(abs(signed) - distance) > 1e-12:
        entry["distance_to_plane_mm"] = None
        entry["signed_distance_to_plane_mm"] = None
    return entry


def annotate_sketch_origin_diagnostics(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the sketch_origin_diagnostics block on failed sketch records.

    The request's plane/origin are never read here: an unreported or
    uninterpretable block stays absent or degrades to unknown rather than
    being backfilled from the request.
    """
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "airfoil_sketch",
        ):
            continue
        if "sketch_origin_diagnostics" not in operation:
            continue
        operation["sketch_origin_diagnostics"] = normalize_sketch_origin_diagnostics(
            operation.get("sketch_origin_diagnostics")
        )
    return result


def annotate_sketch_shifted(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the top-level post-solve shift block on sketch records (BUG-108).

    A record without the block stays without it (legacy jobs are never
    fabricated), and a malformed block degrades to an explicit unmeasured state.
    """
    from creo_mechdog.geometry_deviation import normalize_sketch_shifted

    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "update_sketch_geometry",
        ):
            continue
        if "sketch_shifted" not in operation:
            continue
        operation["sketch_shifted"] = normalize_sketch_shifted(operation.get("sketch_shifted"))
    return result


def annotate_geometry_deviation(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the post-solve fidelity block on sketch create/edit records.

    The executor owns the measurement; this projection only validates the
    reported shape. A missing block stays missing (legacy jobs are never
    fabricated), and a malformed or contradictory record degrades to an
    explicit unavailable state with a reason instead of zeros.
    """
    from creo_mechdog.geometry_deviation import normalize_geometry_deviation

    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in (
            "sketch",
            "update_sketch_geometry",
        ):
            continue
        if "geometry_deviation" not in operation:
            continue
        operation["geometry_deviation"] = normalize_geometry_deviation(
            operation.get("geometry_deviation")
        )
    return result


SURFACE_CURVATURE_SAMPLE_NOTE = (
    "Per-sample rows are omitted by default because a 12x12 grid exceeds the MCP "
    "result budget; call again with include_samples=true to receive every point."
)


def surface_curvature_readout(receipt: dict[str, Any], include_samples: bool = False) -> dict:
    """Publish the curvature summary; per-sample rows only on explicit request.

    The native receipt is never rewritten: every value keeps its own status and
    the aggregate ``summary``/G1 blocks stay. This projection drops
    ``faces[].points`` and reports how many rows were omitted, so the default
    read-only call stays inside the MCP response budget (2026-11-08 Creo 10
    feedback: 144 samples produced 99,512 characters).
    """
    result = dict(receipt)
    faces = receipt.get("faces")
    omitted = 0
    if isinstance(faces, list):
        projected = []
        for face in faces:
            if not isinstance(face, dict):
                projected.append(face)
                continue
            points = face.get("points")
            count = len(points) if isinstance(points, list) else 0
            trimmed = {key: value for key, value in face.items() if key != "points"}
            if include_samples:
                trimmed["points"] = points
            else:
                omitted += count
                trimmed["points_omitted"] = count
            projected.append(trimmed)
        result["faces"] = projected
    result["samples_included"] = include_samples
    result["omitted_sample_count"] = 0 if include_samples else omitted
    if not include_samples:
        result["samples_note"] = SURFACE_CURVATURE_SAMPLE_NOTE
    return result


def surface_group_failure_payload(
    job_id: str,
    model_id: str,
    status: Any,
    revision: Any,
    message: str,
) -> dict[str, Any]:
    """Structured failure receipt for a read-only surface-group measurement.

    2026-11-08 Creo 10 feedback: a group whose boundary cannot be visited used
    to surface as a bare tool error, so the caller lost the job identity and
    could not distinguish it from an admission refusal. The payload keeps the
    job id, the terminal status and the native reason, and names the re-read
    workaround instead of guessing a group state.
    """
    text = str(message)
    reason = (
        "contour_edge_visit_failed" if "contour_edge_visit_failed" in text else "measurement_failed"
    )
    return {
        "job_id": job_id,
        "model_id": model_id,
        "revision": revision,
        "readonly": True,
        "status": status if isinstance(status, str) else "unknown",
        "group": {"state": None, "state_reason": reason},
        "error": text,
        "hint": (
            "No group receipt was published. Re-read the quilt members with "
            "creo_inspect_model(section='quilts') and retry with the quilt that "
            "owns the measured boundary; this failure writes nothing and keeps no lock."
        ),
    }


SURFACE_QUALITY_SAMPLE_NOTE = (
    "Per-sample rows are omitted by default to stay within the MCP result budget; "
    "call again with include_samples=true to receive every point."
)


def normalize_surface_quality(receipt: Any) -> dict[str, Any] | None:
    """Enforce §4.4.1 on one surface_quality_inspect receipt (FEAT-099)."""
    if not isinstance(receipt, dict):
        return None
    cleaned = dict(receipt)
    seam = cleaned.get("seam")
    if isinstance(seam, dict):
        s = dict(seam)
        status = s.get("status")
        mm_known = isinstance(status, dict) and status.get("scale_to_mm_known") is True
        gap_ok = _status_is_available(status) and status.get("gap_available") is True and mm_known
        ang_ok = _status_is_available(status) and status.get("angle_available") is True and mm_known
        gap_val = _finite_scalar(s.get("max_gap_mm"))
        s["max_gap_mm"] = gap_val if gap_ok and gap_val is not None else None
        if not gap_ok:
            s["worst_gap_mm"] = None
        ang_val = _finite_scalar(s.get("max_normal_angle_deg"))
        s["max_normal_angle_deg"] = ang_val if ang_ok and ang_val is not None else None
        if not ang_ok:
            s["worst_angle"] = None
        s["sampled_g1"] = assess_seam(s)
        cleaned["seam"] = s
    smoothness = cleaned.get("smoothness")
    if isinstance(smoothness, dict):
        sm = dict(smoothness)
        sm_status = sm.get("status")
        sm_ok = _status_is_available(sm_status) and sm_status.get("scale_to_mm_known") is True
        if not sm_ok:
            sm["all_smooth"] = None
        faces = sm.get("faces")
        if isinstance(faces, list):
            projected = []
            for face in faces:
                if not isinstance(face, dict):
                    projected.append(face)
                    continue
                fc = dict(face)
                f_ok = _status_is_available(fc.get("status")) and sm_ok
                for key in (
                    "max_abs_curvature_per_mm",
                    "max_jump_per_mm",
                    "median_jump_per_mm",
                    "threshold_used_per_mm",
                ):
                    val = _finite_scalar(fc.get(key))
                    fc[key] = val if f_ok and val is not None else None
                if not f_ok:
                    fc["smooth"] = None
                    fc["flagged_pairs"] = None
                    fc["flagged_samples"] = None
                    fc["hotspots"] = []
                projected.append(fc)
            sm["faces"] = projected
        cleaned["smoothness"] = sm
    return cleaned


def annotate_surface_quality(result: dict[str, Any]) -> dict[str, Any]:
    """Project surface_quality_inspect receipts before persistence."""
    operations = result.get("operations")
    if not isinstance(operations, list):
        return result
    for operation in operations:
        if isinstance(operation, dict) and operation.get("op") == "surface_quality_inspect":
            cleaned = normalize_surface_quality(operation)
            if cleaned is not None:
                operation.clear()
                operation.update(cleaned)
    return result


def surface_quality_readout(receipt: dict[str, Any], include_samples: bool = False) -> dict:
    """Publish seam/smoothness summary; per-sample rows only on explicit request."""
    result = normalize_surface_quality(receipt) or dict(receipt)
    omitted = 0
    seam = result.get("seam")
    if isinstance(seam, dict):
        s = dict(seam)
        samples = s.pop("samples", None)
        if include_samples and samples is not None:
            s["samples"] = samples
        elif isinstance(samples, list):
            omitted += len(samples)
            s["samples_omitted"] = len(samples)
        result["seam"] = s
    smoothness = result.get("smoothness")
    if isinstance(smoothness, dict):
        sm = dict(smoothness)
        faces = sm.get("faces")
        if isinstance(faces, list):
            projected = []
            for face in faces:
                if not isinstance(face, dict):
                    projected.append(face)
                    continue
                fc = dict(face)
                samples = fc.pop("samples", None)
                if include_samples and samples is not None:
                    fc["samples"] = samples
                elif isinstance(samples, list):
                    omitted += len(samples)
                    fc["samples_omitted"] = len(samples)
                projected.append(fc)
            sm["faces"] = projected
        result["smoothness"] = sm
    result["samples_included"] = include_samples
    result["omitted_sample_count"] = 0 if include_samples else omitted
    if not include_samples:
        result["samples_note"] = SURFACE_QUALITY_SAMPLE_NOTE
    return result
