"""FEAT-023/FEAT-008 (Q06/R04): selectable compact result blocks for job polls.

``creo_get_job(detail="compact")`` and ``creo_list_jobs(detail="compact")``
inline the whole bounded result of a job (operation records, preview, geometry
deviation, inspections, recolor receipts and so on). A caller that only polls
for one block still pays for every block. This module owns the optional
``sections`` selector:

- ``sections`` names result blocks (``preview``, ``operations``,
  ``geometry_deviation``) or per-operation blocks (``extrude_depth``,
  ``profile``). Named blocks are kept and unnamed blocks are dropped;
- outcome and recovery evidence is never selected away: ``status``,
  ``revision``, ``message``, ``code``/``toolkit_code``, rollback and
  save/reload fields, plus each operation's identity and failure evidence
  stay visible so a projected poll still identifies the terminal state;
- the response carries ``sections_applied`` (the normalized request) and
  ``omitted_sections`` (the present blocks that were dropped);
- the projection runs before the shared 32 KiB budget enforcement, so it
  never bypasses ``operation_results.enforce_compact_budget``.

Naming ``operations`` keeps complete compact operation records (the pre-feature
shape); naming only per-operation blocks keeps the operations list with each
record reduced to identity, failure evidence and the named blocks. An empty
array selects nothing and leaves only outcome evidence.
"""

from __future__ import annotations

from typing import Any

from creo_mechdog.operation_results import FAILED_EVIDENCE_KEYS, PROTECTED_OPERATION_KEYS

#: Result-level keys of the compact result, in projection order. The
#: ``PROTECTED_RESULT_KEYS`` subset is always carried; the rest are selectable
#: blocks named by ``sections``.
RESULT_KEYS = (
    "success",
    "seed_load_evidence",
    "planar_wall",
    "loft_seed_feature",
    "creo_release_numeric",
    "creo_release_query_code",
    "code",
    "toolkit_code",
    "message",
    "part_file",
    "sha256",
    "saved_file_reloaded_and_verified",
    "verify_mode",
    "export_source",
    "post_reload_window",
    "mutation_state",
    "activation_failure",
    "session_stop_required",
    "native_bundle",
    "step_verifications",
    "warnings",
    "zero_material_delta_count",
    "zero_material_delta_labels",
    "mirror_expanded_count",
    "mirror_expansion_note",
    "feature_level_mirror",
    "name_conflict",
    "replaced_existing",
    "material_fast_path",
    "panel_execution_unconfirmed",
    "rollback_succeeded",
    "rollback_status",
    # BUG-305: the explicit residue outcome of the failed job's own model plus
    # the note that keeps rollback_succeeded=false (never attempted) from
    # reading as residue. Outcome evidence, never a selectable detail block.
    "cleanup_compensated",
    "cleanup_compensation_note",
    # BUG-240: what the native result stated and the reconciliation route for an
    # unverified model state. Outcome evidence, never a selectable detail block.
    "native_outcome",
    "recovery_guidance",
    "model_unchanged",
    "rollback_message",
    "rollback_code",
    # BUG-113: the failed-save call/code and the bounded restored-vs-baseline
    # difference. Both are failure evidence, never a selectable detail block.
    "save_failure",
    "rollback_difference",
    # BUG-120/D5: which route ran and the panel receipt (profile, selection, exit
    # observation, geometry check). Selectable, like the other detail blocks.
    "creation_route",
    "panel_receipt",
    "preview_file",
    "preview_status",
    "preview_code",
    "preview",
    "connected",
    "volume_mm3",
    "expected_volume_mm3",
    "extrude_count",
    "round_count",
    "hole_count",
    "failed_stage",
    "failed_toolkit_call",
    "failed_operation_index",
    # FEAT-012/FEAT-008: the bounded failure context (index, operation, stage,
    # names, raw Toolkit code, bounded message and the echoed placement matrix).
    "failed_operation",
    "inspection_source",
    "adoption",
    "adopted",
    "open_file",
    "session_erase",
    "loaded",
    "session_fingerprint",
    "feature_tombstones",
    "suppressed_features",
    "inspection_warnings",
    "geometry_deviation",
    "failed_model_cleanup",
    # BUG-114: the scoped terminal-effect verdicts (managed model / component
    # bindings / external outputs) ride every failed terminal result.
    "terminal_effect",
    "feature_errors",
    "verify_stages",
    "failed_transform",
    "snapshot_write_back",
    # DEV-122: selectable audit blocks (populated from the full-inspection sidecar
    # when named); kept in the key order so a legacy inline result also shows them.
    "component_bounds",
    "component_cylindrical_axes",
)

#: Outcome/evidence fields that ``sections`` never removes (failure reason,
#: revision evidence, rollback and save/reload proof, and geometry counts).
PROTECTED_RESULT_KEYS = (
    "success",
    "creo_release_numeric",
    "creo_release_query_code",
    "code",
    "toolkit_code",
    "message",
    "part_file",
    "sha256",
    "saved_file_reloaded_and_verified",
    "verify_mode",
    "export_source",
    "post_reload_window",
    "mutation_state",
    "activation_failure",
    "session_stop_required",
    "native_bundle",
    "warnings",
    "zero_material_delta_count",
    "zero_material_delta_labels",
    "mirror_expanded_count",
    "mirror_expansion_note",
    "feature_level_mirror",
    "name_conflict",
    "replaced_existing",
    "loft_seed_feature",
    "material_fast_path",
    "panel_execution_unconfirmed",
    "rollback_succeeded",
    "rollback_status",
    # BUG-305: the explicit residue outcome plus its semantics note are outcome
    # evidence and are never removed by a ``sections`` selection.
    "cleanup_compensated",
    "cleanup_compensation_note",
    # BUG-240: what the native result stated and the reconciliation route for an
    # unverified model state. Outcome evidence, never a selectable detail block.
    "native_outcome",
    "recovery_guidance",
    "model_unchanged",
    "rollback_message",
    "rollback_code",
    # BUG-113: the failed-save call/code and the bounded restored-vs-baseline
    # difference. Both are failure evidence, never a selectable detail block.
    "save_failure",
    "rollback_difference",
    "preview_file",
    "preview_status",
    "preview_code",
    "connected",
    "volume_mm3",
    "expected_volume_mm3",
    "extrude_count",
    "round_count",
    "hole_count",
    "failed_stage",
    "failed_toolkit_call",
    "failed_operation_index",
    # FEAT-012/FEAT-008: the bounded failure context (index, operation, stage,
    # names, raw Toolkit code, bounded message and the echoed placement matrix).
    "failed_operation",
    "inspection_source",
    "adopted",
    # BUG-114: the scoped terminal-effect verdicts are outcome evidence and are
    # never removed by a ``sections`` selection.
    "terminal_effect",
    # Population markers the compact projection already publishes for the
    # operations list; they stay even when the records themselves are filtered.
    "operations_total",
    "operations_truncated",
    "snapshot_write_back",
)

#: Selectable result-level blocks. ``inspection*``, ``live``, ``recolor``,
#: ``alias_count`` and ``operations`` are added dynamically by ``compact_job``
#: and are selectable here too.
RESULT_SECTIONS = (
    "seed_load_evidence",
    "planar_wall",
    "loft_seed_feature",
    "step_verifications",
    "preview",
    "inspection",
    "inspection_summary",
    "inspection_ref",
    "aliases_ref",
    "alias_count",
    "live",
    "recolor",
    "operations",
    "geometry_deviation",
    "feature_errors",
    "failed_model_cleanup",
    "verify_stages",
    "failed_transform",
    "inspection_warnings",
    "feature_tombstones",
    "suppressed_features",
    "adoption",
    "open_file",
    "session_erase",
    "loaded",
    "session_fingerprint",
    # DEV-122: per-component audit blocks read from the verified full-inspection
    # sidecar when explicitly selected (compact/poll only).
    "component_bounds",
    "component_cylindrical_axes",
    # FEAT-155: symmetric drafted extrude expansion map and aggregated failure preset.
    "expansion_map",
    "failure",
)

#: Per-operation keys of a compact result, in projection order.
OPERATION_KEYS = (
    "op",
    "index",
    "label",
    "succeeded",
    "execution_status",
    "effect_status",
    "unchanged",
    "native_geometry_verified",
    "size",
    "solving_mode",
    "reference_count",
    "file",
    "feature_id",
    "quilt_id",
    "preserved_feature_id",
    "reordered",
    "sheet",
    "parameters",
    "metadata",
    "material_removed_mm3",
    "solved_section_area_mm2",
    "b_spline_cut_risk",
    "cut_volume_check",
    "volume_before_mm3",
    "volume_after_mm3",
    "material_delta_mm3",
    "material_effect",
    "degraded",
    "degraded_to_per_edge",
    "applied_feature_count",
    "skipped_reference_count",
    "degradation_reason",
    "per_edge",
    "round_degradation",
    "cut_side",
    "material_side_readback",
    "mirror_expanded",
    "mirror_source_label",
    "mirror_label",
    "feature_level_mirror",
    "mirrored_features",
    "expansion_map",
    "plane_reused",
    "reused_principal_plane",
    "origin_normal_offset_mm",
    "plane_reuse_warning",
    "bspline_fit",
    "bspline_fairness",
    "endpoint_weld",
    # BUG-241: the real move of the arc normaliser and of co-circular snapping,
    # so a compact poll can see how far the submitted geometry is from the
    # requested one without unpacking the full weld receipt.
    "arc_endpoint_normalization",
    "arc_cocircular",
    "material_measurement",
    "draft_geometry",
    "loft_geometry",
    "sweep_geometry",
    "helical_sweep",
    "extrude_depth",
    "cut_direction",
    "scope_applied",
    "scope_rejection",
    "reference_application",
    "surface_id",
    "origin",
    "normal",
    "u_axis",
    "v_axis",
    "plane_frame",
    "frame_warning",
    "datum_axes",
    "axes_query_code",
    "length_unit",
    "profile",
    "native_section",
    "preview_code",
    "preview",
    "feature_state",
    "targets",
    "target_count",
    "requested_target_count",
    "targets_complete",
    "elapsed_seconds",
    "message",
    "geometry_deviation",
    "sketch_shifted",
    "solver",
    "section_references",
    "miter_cuts",
    "adjacent_bend_ends_allowed",
    "feature_errors",
    "failed_model_cleanup",
    "edge_geometry_diagnostic",
    "geometry_selector_diagnostic",
    "geometry_selector_resolution",
    "constraint_placement",
    "depth_basis",
    "depth_scheme_code",
    "depth_scheme_query",
    "thread_metadata",
    "thread_metadata_verified",
    "thread_readback",
    "requested_flip",
    "effective_flip",
    "draft_failure",
    "failed_reference_index",
    "failed_reference",
    "round_failure",
    "round_kind",
    "volume_delta_mm3",
    "chamfered_edge_length_mm",
    "created_surface_count",
    "surface_area_mm2",
    "created_surface_area_mm2",
    "rib_diagnostics",
    "g2_verification",
    "body_id",
    "suggested_targets",
    "auto_included_dependencies",
    "envelope_mm",
    "u_extension_from_flip_thickness_mm",
    # BUG-272 / FEAT-144 / FEAT-145 / BUG-274: preserve revolve thin_side/drift,
    # axis_pattern axis/instance/angle/warning evidence and shell resolved faces
    # in compact/poll sections=['operations'] views.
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
    "axis_auto_reordered",
    "auto_reordered_feature_ids",
    "unexpected_volume_sign",
    "regen_method",
    "resolved_remove_surface_ids",
    # FEAT-155: per-feature measured extent and created body label.
    "feature_extent_mm",
    "body_label",
    # FEAT-162 / FEAT-163 / FEAT-164: extrude into_material receipt, disconnected-add warning,
    # cut_interval_mm, same-circle dedup receipt, and round max_feasible_size_mm.
    "extrude_direction",
    "direction_may_be_flipped",
    "material_side_warning",
    "cut_interval_mm",
    "deduplicated_same_circle_refs",
    "max_feasible_size_mm",
    "limiting_geometry_mm",
    # BUG-293: preserve round/chamfer dry-run fields and sketch area agreement in compact.
    "dry_run",
    "resolved_count",
    "edge_filter_matches",
    "degenerate_full_round",
    "radius_feasibility_warnings",
    "section_area_agreement",
    # BUG-299: align compact_operation whitelist with OUTCOME_OPERATION_KEYS.
    "volume_mm3",
    "length_mm",
    "warnings",
    "zero_material_delta_note",
    "arc_input_audit",
    "arc_reseat_receipt",
    "resolved_references",
    "duplicate_circle_pairs",
    "material_area_basis",
    # BUG-338: preserve probe_points results in compact/poll sections=['operations'] views.
    "probe_points",
    # M5 C3: preserve read-only export_ir_source payload when requested via sections.
    "ir_source",
    # FEAT-224: preserve extrude(mode="add") disconnected lump connectivity check.
    "connectivity",
)

#: Selectable per-operation blocks; identity, status, message and failure
#: evidence always remain on each record.
OPERATION_SECTIONS = tuple(
    key
    for key in OPERATION_KEYS
    if key not in PROTECTED_OPERATION_KEYS and key not in FAILED_EVIDENCE_KEYS
)

_KNOWN_SECTIONS = frozenset(RESULT_SECTIONS) | frozenset(OPERATION_SECTIONS)
_KNOWN_MESSAGE = f"known compact sections: {sorted(_KNOWN_SECTIONS)}"


def resolve_sections(sections: Any) -> list[str]:
    """Validate and normalize a ``sections`` request; raise ValueError on bad names.

    Duplicates are removed while the request order is preserved. The error text
    always names the rejected value and lists every known block.
    """
    if isinstance(sections, str) or not isinstance(sections, (list, tuple)):
        raise ValueError("sections must be an array of compact block names; " + _KNOWN_MESSAGE)
    normalized: list[str] = []
    for item in sections:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("sections entries must be non-empty block names; " + _KNOWN_MESSAGE)
        name = item.strip()
        if name not in _KNOWN_SECTIONS:
            hint = ""
            if name in ("operations_result", "operations_input", "result_entries"):
                hint = (
                    f' (note: "{name}" is a detail="full" pagination section; for '
                    'detail="compact"/"poll" without inspection dumps, use sections=["operations"])'
                )
            raise ValueError(f"Unknown compact section {name!r}{hint}; {_KNOWN_MESSAGE}")
        if name not in normalized:
            normalized.append(name)
    return normalized


def known_sections() -> list[str]:
    """Every valid ``sections`` name, sorted."""
    return sorted(_KNOWN_SECTIONS)


def apply_sections(summary: dict[str, Any], sections: list[str]) -> dict[str, Any]:
    """Return a copy of one compact summary projected onto the named blocks.

    ``summary`` is the default compact shape (already bounded by
    ``bounded_summary``); this function only removes unnamed blocks, adds no
    data, and never mutates the input. The caller still runs
    ``enforce_compact_budget`` afterwards.
    """
    selected = set(sections)
    projected = dict(summary)
    result = summary.get("result")
    omitted: set[str] = set()
    if not isinstance(result, dict):
        projected["sections_applied"] = list(sections)
        projected["omitted_sections"] = []
        return projected
    operations = result.get("operations")
    records = (
        [record for record in operations if isinstance(record, dict)]
        if isinstance(operations, list)
        else []
    )
    keep_full_operations = "operations" in selected
    keep_failure_view = "failure" in selected
    operation_selected = [name for name in sections if name in OPERATION_SECTIONS]
    failure_result_keys = frozenset(
        {
            "feature_errors",
            "failed_model_cleanup",
            "failed_transform",
            "verify_stages",
            "geometry_deviation",
            "inspection_warnings",
        }
    )
    failure_op_keys = frozenset(
        {
            "solver",
            "feature_errors",
            "failed_model_cleanup",
            "round_failure",
            "draft_failure",
            "scope_rejection",
            "failed_reference_index",
            "failed_reference",
            "native_section",
            "profile",
            "sketch_warnings",
            "edge_geometry_diagnostic",
            "geometry_selector_diagnostic",
            "cut_direction",
            "geometry_deviation",
        }
    )
    kept: dict[str, Any] = {}
    for key, value in result.items():
        if key == "operations":
            continue
        if (
            key in PROTECTED_RESULT_KEYS
            or key in selected
            or (keep_failure_view and key in failure_result_keys)
        ):
            kept[key] = value
        elif key in _KNOWN_SECTIONS:
            omitted.add(key)
    if keep_full_operations:
        kept["operations"] = list(operations) if isinstance(operations, list) else []
    elif keep_failure_view and not operation_selected:
        failed_ops = [
            {
                key: value
                for key, value in record.items()
                if key in PROTECTED_OPERATION_KEYS
                or key in FAILED_EVIDENCE_KEYS
                or key in failure_op_keys
            }
            for record in records
            if record.get("succeeded") is False
            or any(
                k in record
                for k in ("feature_errors", "round_failure", "draft_failure", "scope_rejection")
            )
        ]
        if failed_ops:
            kept["operations"] = failed_ops
        elif isinstance(operations, list) and operations:
            omitted.add("operations")
    elif operation_selected:
        kept["operations"] = [
            {
                key: value
                for key, value in record.items()
                if key in PROTECTED_OPERATION_KEYS or key in FAILED_EVIDENCE_KEYS or key in selected
            }
            for record in records
        ]
        for name in OPERATION_SECTIONS:
            if name not in selected and any(name in record for record in records):
                omitted.add(name)
    elif isinstance(operations, list) and operations:
        omitted.add("operations")
    projected["result"] = kept
    projected["sections_applied"] = list(sections)
    projected["omitted_sections"] = sorted(omitted)
    return projected
