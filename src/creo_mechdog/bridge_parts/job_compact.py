"""Compact/poll job projections (DEV-119).

Split out of ``jobs_view``; the bridge facade re-exports both names, and
``poll_job`` reaches ``compact_job`` through ``runtime.module`` so the existing
patch targets keep working.
"""

from __future__ import annotations

from creo_mechdog.bridge_runtime import BridgeRuntime
from creo_mechdog.compact_sections import RESULT_KEYS, apply_sections, resolve_sections
from creo_mechdog.job_projection import (
    FULL_DETAIL_HINT,
    compact_operation,
    compact_progress,
    operation_keys,
)


def compact_job(runtime: BridgeRuntime, manifest: dict, sections: list[str] | None = None) -> dict:
    """Bound polling payloads without losing the outcome or recovery information.

    FEAT-008/BUG-088: every value is projected through the shared bounded
    summary (``operation_results.bounded_summary``) and the finished summary
    is held to the 32 KiB response budget. Failure reasons, revision, rollback
    and save/reload evidence are never cut; truncations carry their
    total/truncated markers.

    FEAT-023: an optional ``sections`` selection keeps only the named result
    blocks (``compact_sections``) and adds ``sections_applied`` plus
    ``omitted_sections`` to the response. The projection runs before the
    budget enforcement, so it never bypasses the shared trimming.

    R04: the operation records are projected onto the shared whitelist
    (``job_projection.compact_operation``), which keeps the surface-chain
    criteria the native executor measured. Raw log text (top-level
    ``native_log_tail`` and any nested ``log_tail``) is not part of compact;
    ``detail=full`` keeps the original log and pagination path.
    """
    from creo_mechdog.operation_results import bounded_summary, enforce_compact_budget

    if sections is not None:
        sections = resolve_sections(sections)
    manifest = dict(manifest)
    runtime.module.apply_terminal_stage(manifest)
    keys = (
        "job_id",
        "kind",
        "model_id",
        "status",
        "stage",
        "revision",
        "readonly",
        "created_at",
        "started_at",
        "finished_at",
        "message",
        "reason",
        "reason_details",
        "failure_read_budget_exceeded",
        "commit_read_budget_exceeded",
        "failure_phase",
        "retry_recommended",
        "retry_after_seconds",
        "retry_reason",
        "failed_operation_index",
        "failed_stage",
        "native_result_path",
        "round_failure_summary",
        "recovery_pending_released",
        "recovery_pending_cleanup_error",
        "channel_finalization_error",
        "construction",
        "busy",
        "recovery_required",
        "recovery",
        "runner_identity",
        "recovery_id",
        "commit_pending",
        "action",
        "idempotency_key",
        "adoption_action",
        "parent_job_id",
        "batch_id",
        "items",
        "item_count",
        "item_counts",
        "all_adopted",
        "partial_result",
        "evidence_token",
        "expires_in_seconds",
        "available",
        "model_evidence_error",
        "component_changes",
        "inspection_warnings",
        "native_progress",
        "stall_watchdog",
        "owner_liveness",
        "flight_timeline",
        # BUG-158: the budget pair travels with the compact view too; dropping it
        # here would make the terminal projection disagree with the receipt.
        "budgets",
        # FEAT-155 / BUG-277: preserve plan expansion map and top-level sketch warnings.
        "expansion_map",
        "warnings",
        # Stage 3B / FEAT-257: consistent baseline_verification across sync & async views.
        "baseline_verification",
    )
    summary = {key: manifest[key] for key in keys if key in manifest}
    summary["detail"] = "compact"
    summary["operation_count"] = len(manifest.get("operations", []))
    result = manifest.get("result")
    if result:
        native = {key: result[key] for key in RESULT_KEYS if key in result}
        bundle = native.get("native_bundle")
        if (
            isinstance(bundle, dict)
            and bundle.get("complete") is False
            and "warning" not in summary
        ):
            summary["warning"] = (
                f"native_bundle is INCOMPLETE (complete=false, missing={bundle.get('missing')}); "
                f"inspect {bundle.get('manifest')} for unresolved_references."
            )
        from creo_mechdog.model_queries import (
            assembly_counts_projection,
            inspection_summary,
            normalize_summary,
        )

        # Legacy results inline a full inspection; split results carry only a
        # summary plus a controlled reference (BUG-076). Both stay small here.
        # BUG-196 (0.51.0 review P1-2): an explicit
        # `sections=["inspection_summary"]` request must always find a block,
        # and the verdict must be derived from full per-surface records when
        # they exist. Before this, inline-only results published no
        # `inspection_summary` at all, and an older stored summary sitting
        # beside complete inline data won with `unknown` from the lack of a
        # flag in the legacy summary.
        inline = result.get("inspection")
        stored = result.get("inspection_summary")
        inline_summary = (
            assembly_counts_projection(inspection_summary(inline))
            if isinstance(inline, dict) and inline
            else None
        )
        stored_summary = normalize_summary(stored) if isinstance(stored, dict) and stored else None
        if inline_summary is not None and inline_summary.get("inspection_available"):
            authoritative = inline_summary
        elif stored_summary is not None and stored_summary.get("inspection_available"):
            authoritative = stored_summary
        else:
            authoritative = (
                inline_summary
                or stored_summary
                or assembly_counts_projection(inspection_summary({}))
            )
        native["inspection"] = authoritative
        # BUG-196: publish the explicit `inspection_summary` block only when the
        # stored result already carries one (the split/legacy shape, kept for
        # compatibility) or when the caller explicitly selects that section.
        # An inline-only result used to publish no such block; adding it to the
        # default payload would change the exact pre-feature compact shape and
        # `sections=[]` omitted_sections contract frozen by FEAT-023.
        summary_requested = sections is not None and "inspection_summary" in sections
        if "inspection_summary" in result or summary_requested:
            native["inspection_summary"] = dict(authoritative)
        # BUG-307: a split result used to publish the identical authoritative
        # summary twice (result.inspection AND result.inspection_summary, about
        # 5.3 KB duplicated on a two-op part and enough to trip the 32 KiB host
        # spill). When the caller selected no sections, keep the
        # `inspection_summary` copy the polling views already prefer and drop
        # the duplicate `inspection` block; an explicit sections request still
        # sees both names (apply_sections filters afterwards).
        if (
            sections is None
            and "inspection_summary" in native
            and native.get("inspection") == native["inspection_summary"]
        ):
            native.pop("inspection", None)
        if "inspection_ref" in result:
            native["inspection_ref"] = result["inspection_ref"]
        # DEV-122/BUG-263: the per-component audit lives only in the full
        # inspection sidecar. A caller that explicitly selects it pays for those
        # blocks inside the compact budget instead of fetching the whole full result.
        selected_blocks = set(sections or ())
        component_blocks = selected_blocks & {"component_bounds", "component_cylindrical_axes"}
        if component_blocks:
            from creo_mechdog import inspection_refs

            try:
                full = inspection_refs.full_inspection(result)
            except inspection_refs.InspectionRefInvalid:
                full = None
            if isinstance(full, dict):
                for block in component_blocks:
                    if isinstance(full.get(block), dict):
                        native[block] = full[block]
        if "aliases_ref" in result:
            # Split job results carry a controlled aliases reference (BUG-077).
            native["aliases_ref"] = result["aliases_ref"]
            native["alias_count"] = result.get("alias_count")
        live = result.get("live")
        if isinstance(live, dict):
            visible = dict(live)
            inline = visible.pop("inspection", None)
            if inline is not None:
                visible.setdefault("inspection_summary", inspection_summary(inline))
            native["live"] = visible
        # R04: carry every compact key plus the surface-chain criteria so the
        # optional ``sections`` selection sees the full set before projection.
        native["operations"] = [
            {key: op[key] for key in operation_keys(op) if key in op}
            for op in result.get("operations", [])
        ]
        # BUG-405: publish one complete merged preview block instead of the
        # stripped top-level copy (duplicated again under operations[0].preview).
        from creo_mechdog.preview import compact_preview

        merged_preview = compact_preview(result)
        if merged_preview is not None:
            native["preview"] = merged_preview
        if "operations" in native:
            # Population markers stay visible even before any trim; the budget
            # enforcement updates them when a cut actually happens.
            native["operations_total"] = len(native["operations"])
            native["operations_truncated"] = False
        if "recolor" in result:
            # FEAT-052: compact keeps counts and verification status only;
            # the full per-component readbacks stay on detail=full.
            from creo_mechdog.appearance import compact_recolor

            native["recolor"] = compact_recolor(result["recolor"])
        for key in list(native):
            # DEV-122: explicitly selected component audit blocks are bounded by
            # the 32 KiB response budget in enforce_compact_budget rather than
            # the generic 20-item SAMPLE_LIMIT, so a 24-instance assembly returns
            # all 24 component boxes intact inside detail="compact"/"poll".
            if key not in ("operations", "component_bounds", "component_cylindrical_axes"):
                native[key] = bounded_summary(native[key])
        summary["result"] = native
    if "native_progress" in summary:
        summary["native_progress"] = compact_progress(summary["native_progress"])
    summary["full_result_available"] = bool(result)
    summary["full_detail_hint"] = FULL_DETAIL_HINT
    for key in list(summary):
        if key not in ("result", "full_detail_hint"):
            summary[key] = bounded_summary(summary[key])
    if sections is not None:
        summary = apply_sections(summary, sections)
    # R04: sections select blocks first; the operation whitelist and sampling
    # run afterwards, so a named block is never re-expanded and failure
    # evidence stays on every record.
    projected_result = summary.get("result")
    if isinstance(projected_result, dict) and isinstance(projected_result.get("preview"), dict):
        # Drop only operation preview copies already represented by result.preview
        # (matching path); distinct multi-export previews stay untouched.
        top_path = projected_result["preview"].get("path")
        for op_item in (
            projected_result["operations"]
            if isinstance(projected_result.get("operations"), list)
            else []
        ):
            if isinstance(op_item, dict) and isinstance(op_item.get("preview"), dict):
                if top_path is not None and op_item["preview"].get("path") == top_path:
                    op_item.pop("preview", None)
    if isinstance(projected_result, dict) and isinstance(projected_result.get("operations"), list):
        projected_result["operations"] = [
            bounded_summary(compact_operation(op)) for op in projected_result["operations"]
        ]
    return enforce_compact_budget(summary)


#: DEV-122: minimal polling view. Only outcome identity, revision, the measured
#: scalars (volume/area/envelope), topology counts and save/reload evidence plus
#: failure/recovery coordinates survive; it never carries operations or aliases.
SUMMARY_RESULT_KEYS = (
    "success",
    "part_file",
    "preview_file",
    "preview_status",
    "sha256",
    "saved_file_reloaded_and_verified",
    "export_source",
    "post_reload_window",
    "mutation_state",
    "activation_failure",
    "session_stop_required",
    "native_bundle",
    "volume_mm3",
    "expected_volume_mm3",
    "total_surface_area_mm2",
    "center_of_gravity_mm",
    "bounding_box_mm",
    "counts",
    "body_counts",
    "envelope_consistency",
    "code",
    "toolkit_code",
    "message",
    "rollback_succeeded",
    "rollback_status",
    # BUG-305: the residue outcome of the failed job's own model and its
    # semantics note, so the summary never shows rollback_succeeded=false
    # beside an erased cleanup without the explanation.
    "cleanup_compensated",
    "cleanup_compensation_note",
    "rollback_message",
    "native_outcome",
    "model_unchanged",
    "loft_seed_feature",
    "zero_material_delta_count",
    "zero_material_delta_labels",
    "mirror_expanded_count",
    "mirror_expansion_note",
    "feature_level_mirror",
    "name_conflict",
    "replaced_existing",
)


def summary_job(manifest: dict) -> dict:
    """DEV-122: the `detail="summary"` polling view.

    Field-level fixed shape: identity/status/revision, the measurement scalars,
    topology counts, save/reload and rollback evidence, and the failure
    coordinates. It is derived from the already authoritatively summarized
    inspection (``inspection_summary`` or a legacy inline ``inspection``), so a
    split result never needs a sidecar read just to answer "how big is it".
    """
    from creo_mechdog.operation_results import bounded_summary

    manifest = dict(manifest)
    keys = (
        "job_id",
        "kind",
        "model_id",
        "status",
        "stage",
        "revision",
        "readonly",
        "created_at",
        "started_at",
        "finished_at",
        "message",
        "reason",
        "failure_phase",
        "retry_recommended",
        "retry_after_seconds",
        "retry_reason",
        "failed_operation_index",
        "failed_stage",
        "native_result_path",
        "round_failure_summary",
        "recovery_required",
        "recovery",
        "recovery_pending_released",
        "flight_timeline",
        "budgets",
        "baseline_verification",
    )
    summary = {key: manifest[key] for key in keys if key in manifest}
    summary["detail"] = "summary"
    result = manifest.get("result")
    if isinstance(result, dict):
        from creo_mechdog.model_queries import (
            assembly_counts_projection,
            inspection_summary,
            normalize_summary,
        )

        stored = result.get("inspection_summary")
        stored_summary = normalize_summary(stored) if isinstance(stored, dict) and stored else None
        inline = result.get("inspection")
        inline_summary = (
            assembly_counts_projection(inspection_summary(inline))
            if isinstance(inline, dict) and inline
            else None
        )
        source = stored_summary or inline_summary
        if stored_summary is None and inline_summary is None:
            source = assembly_counts_projection(inspection_summary({}))
        projected = {key: result[key] for key in SUMMARY_RESULT_KEYS if key in result}
        # BUG-405: detail="summary" also exposes the compact framing preview
        # (result.preview.path / effective_zoom / viewport_model_bbox_mm).
        from creo_mechdog.preview import compact_preview

        merged_preview = compact_preview(result)
        if merged_preview is not None:
            projected["preview"] = merged_preview
        if isinstance(source, dict):
            for key in (
                "volume_mm3",
                "total_surface_area_mm2",
                "bounding_box_mm",
                "counts",
                "body_counts",
                "envelope_consistency",
                "saved_file_reloaded_and_verified",
            ):
                if key in source and key not in projected:
                    projected[key] = source[key]
            if (
                "center_of_gravity_mm" not in projected
                and source.get("center_of_gravity") is not None
            ):
                projected["center_of_gravity_mm"] = source["center_of_gravity"]
        summary["result"] = bounded_summary(projected)
        bundle = projected.get("native_bundle")
        if (
            isinstance(bundle, dict)
            and bundle.get("complete") is False
            and "warning" not in summary
        ):
            summary["warning"] = (
                f"native_bundle is INCOMPLETE (complete=false, missing={bundle.get('missing')}); "
                f"inspect {bundle.get('manifest')} for unresolved_references."
            )
    summary["full_detail_hint"] = (
        'Use detail="compact" for operation outcomes or detail="full" for the complete result.'
    )
    return bounded_summary(summary)


def poll_job(runtime: BridgeRuntime, manifest: dict, sections: list[str] | None = None) -> dict:
    """Explicit lightweight polling view (BUG-242/#6).

    Starts from :func:`compact_job`, so the 32 KiB budget, operation sampling,
    and the failure/rollback/saved-reload evidence stay exactly the same. It
    removes only the per-poll overhead a caller did not ask for:

    * ``runner_identity`` (operator process evidence; ``detail=compact`` or
      ``detail=full`` still returns it),
    * ``budgets.watch_files`` (the timeout and stall-watchdog values remain),
    * ``full_detail_hint`` and, when ``sections`` was explicit,
      ``omitted_sections``.

    ``revision``, ``recovery``, failure coordinates, rollback status, and
    ``saved_file_reloaded_and_verified`` are never removed.
    """
    summary = runtime.module.compact_job(manifest, sections)
    summary["detail"] = "poll"
    summary.pop("runner_identity", None)
    summary.pop("full_detail_hint", None)
    if sections is not None:
        summary.pop("omitted_sections", None)
    else:
        # P2-1: avoid duplicating identical inspection and inspection_summary blocks
        # in the lightweight poll view when the caller did not explicitly select sections.
        projected = summary.get("result")
        if (
            isinstance(projected, dict)
            and "inspection_summary" in projected
            and "inspection" in projected
            and projected["inspection"] == projected["inspection_summary"]
        ):
            projected.pop("inspection", None)
        # FEAT-252: omit bulky step_verifications by default in detail="poll";
        # callers can opt in with sections=["step_verifications"] or detail="compact".
        if isinstance(projected, dict) and "step_verifications" in projected:
            sv = projected.pop("step_verifications")
            if isinstance(sv, list):
                projected["step_verifications_count"] = len(sv)
            projected["step_verifications_omitted"] = True
    budgets = summary.get("budgets")
    if isinstance(budgets, dict):
        stripped = {key: value for key, value in budgets.items() if key != "watch_files"}
        if stripped:
            summary["budgets"] = stripped
        else:
            summary.pop("budgets", None)
    return summary
