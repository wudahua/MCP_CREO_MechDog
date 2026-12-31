"""Declarative response field-tier registry for 32 KiB compact budget trimming (DEV-127).

Every operation and model-summary field is classified once into:

- ``essential``: status, identity, revision/rollback/save-reload evidence,
  measured outcome scalars (volume, area, closure, counts, ids), and
  safety/precheck verdicts. Never truncated even if essential evidence alone
  exceeds 32 KiB (reported honestly via ``result_budget.exceeded=true``).
- ``diagnostic``: non-essential structured diagnostics (warnings details,
  deviation stages, geometry/selector/pose diagnostics). Kept when dropping
  ``verbose`` is enough to fit 32 KiB; trimmed in Stage 2b if still over budget.
- ``verbose``: bulk arrays, meshes, element trees, raw coordinate lists,
  ``metadata``, and ``parameters``. Dropped first in Stage 2a. Any unregistered
  operation field also defaults to ``verbose``.

Legacy whitelist tuples in :mod:`creo_mechdog.results.limits` are derived
directly from :data:`FIELD_RULES` so there is one source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Tier = Literal["essential", "diagnostic", "verbose"]
TIER_ORDER: tuple[Tier, ...] = ("essential", "diagnostic", "verbose")

TRUNCATION_MARKER_KEYS: frozenset[str] = frozenset(
    {
        "detail_truncated",
        "truncated_fields",
        "truncated_tiers",
        "truncation_warning",
    }
)


@dataclass(frozen=True)
class FieldRule:
    """Declarative budget-tier rule for a top-level or nested response field."""

    path: str
    tier: Tier
    source_ref: str
    groups: tuple[str, ...] = ()
    op_tiers: tuple[tuple[str, Tier], ...] = ()
    on_failure_tier: Tier | None = None

    def resolve(self, *, op: str | None = None, failed: bool = False) -> Tier:
        resolved = self.tier
        if op is not None and self.op_tiers:
            for target_op, target_tier in self.op_tiers:
                if target_op == op:
                    resolved = target_tier
                    break
        if failed and self.on_failure_tier is not None:
            if TIER_ORDER.index(self.on_failure_tier) < TIER_ORDER.index(resolved):
                resolved = self.on_failure_tier
        return resolved


def _rules_from_keys(
    keys: tuple[str, ...],
    *,
    tier: Tier,
    source_ref: str,
    group: str,
    prefix: str = "",
    on_failure_tier: Tier | None = None,
) -> tuple[FieldRule, ...]:
    return tuple(
        FieldRule(
            path=f"{prefix}{key}",
            tier=tier,
            source_ref=source_ref,
            groups=(group,),
            on_failure_tier=on_failure_tier,
        )
        for key in keys
    )


FIELD_RULES: tuple[FieldRule, ...] = (
    # ------------------------------------------------------------------
    # Essential: protected operation identity/status/message (T02 / BUG-088)
    # ------------------------------------------------------------------
    *_rules_from_keys(
        (
            "op",
            "index",
            "label",
            "succeeded",
            "execution_status",
            "effect_status",
            "unchanged",
            "message",
        ),
        tier="essential",
        source_ref="T02/BUG-088",
        group="protected_operation",
    ),
    # ------------------------------------------------------------------
    # Essential: measured outcome scalars and regression-protected receipts
    # ------------------------------------------------------------------
    *_rules_from_keys(
        (
            "quilt_id",
            "quilt_ids",
            "quilt_count",
            "quilt_closed_native",
            "has_solid",
        ),
        tier="essential",
        source_ref="BUG-118",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "has_solid_before",
            "has_solid_after",
            "created_solid_material",
            "material_bodies_before",
            "material_bodies_after",
            "volume_mm3_before",
            "volume_mm3_after",
        ),
        tier="essential",
        source_ref="BUG-119",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "surface_area_mm2",
            "surface_area_status",
            "section_count",
            "section_curve_ids",
            "guide_count",
            "guide_curve_ids",
        ),
        tier="essential",
        source_ref="BUG-118",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "section_source_kinds",
            "section_geometry_ids",
            "guide_source_kinds",
            "guide_geometry_ids",
            "unverified_input_forms",
        ),
        tier="essential",
        source_ref="FEAT-065/M3",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "piecewise_ruled",
            "interpolation",
            "volume_mm3",
            "curve_id",
            "sweep_geometry",
            "helical_sweep",
            "length_mm",
            "surface_id",
        ),
        tier="essential",
        source_ref="BUG-118/FEAT-174",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "feature_id",
            "leader_id",
            "leader_kind",
            "leader_surface_count",
            "member_count",
        ),
        tier="essential",
        source_ref="BUG-169",
        group="outcome_operation",
    ),
    # rib_diagnostics is protected on both outcome_operation and failed_evidence.
    FieldRule(
        path="rib_diagnostics",
        tier="essential",
        source_ref="BUG-169/FEAT-008",
        groups=("outcome_operation", "failed_evidence"),
    ),
    *_rules_from_keys(
        (
            "material_effect",
            "warnings",
            "zero_material_delta_note",
            "endpoint_weld",
        ),
        tier="essential",
        source_ref="BUG-169",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "arc_endpoint_normalization",
            "arc_cocircular",
        ),
        tier="essential",
        source_ref="BUG-241",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "arc_input_audit",
            "arc_reseat_receipt",
        ),
        tier="essential",
        source_ref="BUG-242/#4",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "dry_run",
            "resolved_count",
            "resolved_references",
            "duplicate_circle_pairs",
            "radius_feasibility_warnings",
        ),
        tier="essential",
        source_ref="FEAT-142",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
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
        ),
        tier="essential",
        source_ref="BUG-272/FEAT-144/FEAT-145/BUG-274/FEAT-173",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "method",
            "exact_check_available",
            "pro_fit_code",
            "has_interference",
            "interference_count",
            "total_interference_volume_mm3",
        ),
        tier="essential",
        source_ref="BUG-276",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "feature_extent_mm",
            "body_label",
            "aabb_overlap_detected",
            "aabb_overlap_count",
            "warning",
        ),
        tier="essential",
        source_ref="FEAT-155/BUG-276",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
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
        ),
        tier="essential",
        source_ref="BUG-278/FEAT-156",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "extrude_direction",
            "direction_may_be_flipped",
            "material_side_warning",
            "cut_interval_mm",
            "deduplicated_same_circle_refs",
            "conic_rho",
            "native_conic_type",
            "native_conic_value",
            "max_feasible_size_mm",
            "limiting_geometry_mm",
        ),
        tier="essential",
        source_ref="FEAT-162/FEAT-163/FEAT-164",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        (
            "edge_filter_matches",
            "degenerate_full_round",
            "section_area_agreement",
            "material_removed_mm3",
        ),
        tier="essential",
        source_ref="BUG-293",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        ("probe_points",),
        tier="essential",
        source_ref="BUG-338",
        group="outcome_operation",
    ),
    *_rules_from_keys(
        ("connectivity",),
        tier="essential",
        source_ref="FEAT-224",
        group="outcome_operation",
    ),
    # ------------------------------------------------------------------
    # Failed-record evidence: diagnostic on success, essential on failure
    # ------------------------------------------------------------------
    *_rules_from_keys(
        (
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
        ),
        tier="diagnostic",
        source_ref="FEAT-008/FEAT-012/FEAT-065",
        group="failed_evidence",
        on_failure_tier="essential",
    ),
    FieldRule(
        path="precheck",
        tier="diagnostic",
        source_ref="FEAT-101/3A,BUG-293",
        groups=("failed_evidence",),
        op_tiers=(
            ("surface_loft", "essential"),
            ("round", "essential"),
            ("chamfer", "essential"),
        ),
        on_failure_tier="essential",
    ),
    # BUG-415 / FEAT-277: resolved feature->curve ref count and craft warnings on
    # surface_loft; continuity_report requested via curve_from_points.
    FieldRule(
        path="resolved_feature_ref_count",
        tier="essential",
        source_ref="BUG-415",
    ),
    FieldRule(
        path="craft_precheck",
        tier="essential",
        source_ref="FEAT-277",
    ),
    FieldRule(
        path="continuity_report",
        tier="essential",
        source_ref="FEAT-278",
    ),
    FieldRule(
        path="result_quilt_id",
        tier="essential",
        source_ref="FEAT-277",
    ),
    FieldRule(
        path="open_boundary_edges",
        tier="essential",
        source_ref="FEAT-277",
    ),
    # ------------------------------------------------------------------
    # Nested sub-block essential keys: precheck / surface_group / sketch
    # ------------------------------------------------------------------
    *_rules_from_keys(
        (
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
        ),
        tier="essential",
        source_ref="FEAT-101/3A",
        group="loft_precheck",
        prefix="precheck.",
    ),
    *_rules_from_keys(
        (
            "non_tangent_edge_count",
            "non_tangent_total_length_mm",
            "estimated_material_delta_mm3",
            "suggested_expected_material_delta_mm3",
            "half_thickness_warning",
            "half_thickness_warning_source",
            "twin_pair_count",
            "min_adjacent_wall_width_mm",
            "half_thickness_note",
        ),
        tier="essential",
        source_ref="BUG-293",
        group="round_precheck",
        prefix="precheck.",
    ),
    *_rules_from_keys(
        (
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
        ),
        tier="essential",
        source_ref="FEAT-065/T1b",
        group="surface_group",
        prefix="group.",
    ),
    *_rules_from_keys(
        (
            "analysis",
            "area_status",
            "closed_contour_count",
            "material_area_mm2",
            "material_area_basis",
        ),
        tier="essential",
        source_ref="FEAT-010/DEV-127",
        group="sketch_profile",
        prefix="profile.",
    ),
    *_rules_from_keys(
        (
            "available",
            "closed_contours",
            "open_ends",
            "b_spline_entities",
            "solved_section_area_mm2",
        ),
        tier="essential",
        source_ref="FEAT-010/DEV-127",
        group="sketch_native_section",
        prefix="native_section.",
    ),
    *_rules_from_keys(
        (
            "available",
            "max_deviation_mm",
            "warning_threshold_mm",
            "exceeds_warning",
            "enforced",
            "tolerance_source",
        ),
        tier="essential",
        source_ref="FEAT-010/DEV-127",
        group="sketch_geometry_deviation",
        prefix="geometry_deviation.",
    ),
    FieldRule(
        path="constraint_placement",
        tier="essential",
        source_ref="FEAT-012/BUG-118",
    ),
    # ------------------------------------------------------------------
    # Diagnostic operation keys: kept in Stage 2a, dropped in Stage 2b
    # ------------------------------------------------------------------
    FieldRule(
        path="b_spline_cut_risk",
        tier="diagnostic",
        source_ref="BUG-241",
        op_tiers=(("sketch", "essential"),),
    ),
    FieldRule(
        path="profile",
        tier="diagnostic",
        source_ref="FEAT-010",
        op_tiers=(("sketch", "essential"),),
    ),
    FieldRule(
        path="native_section",
        tier="diagnostic",
        source_ref="FEAT-010",
        op_tiers=(("sketch", "essential"),),
    ),
    FieldRule(
        path="geometry_deviation",
        tier="diagnostic",
        source_ref="BUG-241",
        op_tiers=(("sketch", "essential"),),
        on_failure_tier="essential",
    ),
    FieldRule(
        path="group",
        tier="verbose",
        source_ref="FEAT-065/T1b",
        op_tiers=(("surface_group_measure", "essential"),),
    ),
    FieldRule(
        path="material_measurement",
        tier="diagnostic",
        source_ref="FEAT-008",
        on_failure_tier="essential",
    ),
    # BUG-345: surface area scalars are primary trim/offset evidence, not
    # optional diagnostics; keep them ahead of the 32 KiB compact byte budget.
    FieldRule(path="area_before_mm2", tier="essential", source_ref="BUG-345"),
    FieldRule(path="area_after_mm2", tier="essential", source_ref="BUG-345"),
    FieldRule(path="retained_area_mm2", tier="essential", source_ref="BUG-345"),
    FieldRule(path="source_area_mm2", tier="essential", source_ref="BUG-345"),
    FieldRule(path="new_body_verified", tier="essential", source_ref="BUG-341"),
    FieldRule(path="trajectory_start_verified", tier="essential", source_ref="FEAT-242"),
    *(
        FieldRule(path=key, tier="diagnostic", source_ref="DEV-127")
        for key in (
            "native_geometry_verified",
            "size",
            "solving_mode",
            "reference_count",
            "file",
            "preserved_feature_id",
            "reordered",
            "sheet",
            "solved_section_area_mm2",
            "cut_volume_check",
            "draft_geometry",
            "loft_geometry",
            "extrude_depth",
            "cut_direction",
            "scope_applied",
            "scope_rejection",
            "reference_application",
            "origin",
            "normal",
            "u_axis",
            "v_axis",
            "plane_frame",
            "frame_warning",
            "datum_axes",
            "axes_query_code",
            "length_unit",
            "feature_state",
            "targets",
            "target_count",
            "requested_target_count",
            "targets_complete",
            "elapsed_seconds",
            "sketch_shifted",
            "solver",
            "section_references",
            "miter_cuts",
            "adjacent_bend_ends_allowed",
            "failed_model_cleanup",
            "geometry_selector_diagnostic",
            "geometry_selector_resolution",
            "parameters",
            "preview",
            "preview_code",
            "depth_basis",
            "depth_scheme_code",
            "depth_scheme_query",
            "thread_metadata",
            "thread_metadata_verified",
            "thread_readback",
            "requested_flip",
            "effective_flip",
            "draft_failure",
            "round_kind",
            "volume_delta_mm3",
            "chamfered_edge_length_mm",
            "created_surface_count",
            "created_surface_area_mm2",
            "g2_verification",
            "body_id",
            "auto_included_dependencies",
            "envelope_mm",
            "u_extension_from_flip_thickness_mm",
            # surface_trim / surface_offset / project_curve / surface_loft /
            # surface_boundary_fill / surface_round / surface_group_measure /
            # surface_curvature / solidify / assembly pose / pattern / curve /
            # regenerate / sheetmetal_planar_wall scalars:
            "target_quilt_id",
            "target_surface_id",
            "area_before_status",
            "area_after_status",
            "keep_side",
            "offset_mm",
            "offset_side",
            "kept_quilt_id",
            "kept_quilt_source",
            "kept_quilt_visit_code",
            "kept_quilt_visit_code_name",
            "kept_quilt_source_note",
            "kept_side_basis",
            "regeneration",
            "retained_area_status",
            "keep_near_point",
            "source_area_status",
            "offset_distance_mm",
            "measured_offset_distance_mm",
            "offset_distance_status",
            "direction",
            "offset_method",
            "source_curve_id",
            "source_length_mm",
            "source_length_status",
            "side",
            "direction_basis",
            "direction_length",
            "target_bounds_known",
            "target_bounds_code",
            "target_bounds_mm",
            "route",
            "source_owner_feature_id",
            "helper_feature_id",
            "helper_sweep_depth",
            "helper_sweep_depth_mm",
            "helper_visit_code",
            "curve_feature_id",
            "feature_status",
            "curve_ids",
            "curve_visit_code",
            "edge_ids",
            "edge_visit_code",
            "curve_length_mm",
            "curve_length_status",
            "endpoints_mm",
            "endpoints_status",
            "curve_count",
            "simple_curve_count",
            "convergence_point",
            "create_code",
            "extract_code",
            "completion_verified_by",
            "completion_unverified_reason",
            "feature_type",
            "surface_type",
            "quilt_visit_code",
            "quilt_init_code",
            "closure",
            "boundary_curve_ids",
            "boundary_edges",
            "boundary_closed",
            "boundary_tolerance_mm",
            "chain_gap_max_mm",
            "add_closed",
            "tree_elements_read",
            "face_count",
            "face_count_status",
            "solid_surface_count",
            "face_ids",
            "radius",
            "face_count_before",
            "face_count_before_status",
            "area_mm2",
            "area_status",
            "closed_before",
            "closed",
            "closed_status",
            "unit_name",
            "length_scale_to_mm",
            "tolerance_mm",
            "gap_search_mm",
            "curvature_unit",
            "radius_unit",
            "samples_per_direction",
            "summary",
            "g1_max_angle_deg",
            "g1_status",
            "g1_threshold_deg",
            "within_g1",
            "rotation_convention",
            "input_rotation_convention",
            "rotation_tolerance",
            "transform",
            "transform_source",
            "transform_code",
            "leader_feature_type",
            "leader_surface_query_code",
            "group_leader",
            "direction_reference",
            "point_count",
            "temp_ibl_removed",
            "max_point_error_mm",
            "parametric_point_edit_supported",
            "first_sketch",
            "second_sketch",
            "branch_count",
            "multiple_branches",
            "branch_notice",
            "associative_to_sketches",
            "prototype",
            "uv_point_count",
            "outside_contour_count",
            "associative_to_parent_surface",
            "prototype_note",
            "components_reloaded",
            "reloaded_component_count",
            "stale_component_sources",
            "note",
            "feature",
            "sketch",
            "form",
            "length",
            "width",
            "thickness",
            "dimension_count",
            "sheetmetal_body",
            "thickness_measured_mm",
            "thickness_verified",
            # Real native sheetmetal_planar_wall diagnostic keys observed in golden fixtures:
            "body_linked",
            "bounds_mm",
            "envelope",
            "frame",
            "material_bodies",
            "profile_area_mm2",
            "sheetmetal_bodies",
            "square",
            "thickness_body_code",
            "thickness_geometry_span_mm",
            "thickness_source",
            "thickness_validation",
            "wall_created_this_job",
        )
    ),
    # ------------------------------------------------------------------
    # Verbose operation keys: dropped first in Stage 2a
    # ------------------------------------------------------------------
    *(
        FieldRule(path=key, tier="verbose", source_ref="DEV-127")
        for key in (
            "metadata",
            "surface_group",
            "extracted_tree",
            "tan_cond_tree",
            "create_element_errors",
            "section_sources",
            "guide_sources",
            "boundary_conditions",
            "sections",
            "guides",
            "boundary",
            "faces",
            "g1_points",
            "interferences",
            "aabb_overlaps",
            "branches",
            "helper_surfaces",
            "helper_swept_face_ids",
            "curve_candidates",
            "reloaded_components",
            "seam",
            "smoothness",
            # Real native bulk geometry/point lists observed in golden fixtures:
            "arc_geometry",
            "axes",
            "profile_points",
        )
    ),
)

_TOP_LEVEL_RULE_BY_PATH: dict[str, FieldRule] = {
    rule.path: rule for rule in FIELD_RULES if "." not in rule.path
}

#: Budget tiers for ``model_queries.enforce_model_summary_budget``.
MODEL_SUMMARY_FIELD_TIERS: dict[str, Tier] = {
    # Essential model identity, revision & core measurement scalars
    "model_id": "essential",
    "model_name": "essential",
    "model_type": "essential",
    "status": "essential",
    "revision": "essential",
    "created_at": "essential",
    "updated_at": "essential",
    "pending_job": "essential",
    "recovery_pending": "essential",
    "part_sha256": "essential",
    "last_job": "essential",
    "last_query_at": "essential",
    "part_file": "essential",
    "archived": "essential",
    "archived_at": "essential",
    "archive_reason": "essential",
    "restored_at": "essential",
    "snapshot": "essential",
    "detail_available": "essential",
    "adopted": "essential",
    "source_kind": "essential",
    "detail": "essential",
    "sections_available": "essential",
    "complete": "essential",
    "inspection.model_type": "essential",
    "inspection.units": "essential",
    "inspection.inspection_available": "essential",
    "inspection.has_solid": "essential",
    "inspection.healthy": "essential",
    "inspection.volume_mm3": "essential",
    "inspection.total_surface_area_mm2": "essential",
    "inspection.center_of_gravity": "essential",
    "inspection.bounding_box_mm": "essential",
    "inspection.bounding_box_source": "essential",
    "inspection.bounding_box_status": "essential",
    "inspection.native_outline_mm": "essential",
    "inspection.primary_envelope_key": "essential",
    "inspection.counts": "essential",
    "inspection.body_counts": "essential",
    "inspection.single_material_solid": "essential",
    "inspection.single_material_solid_reason": "essential",
    "inspection.merged_counts": "essential",
    "inspection.surface_areas_available": "essential",
    "feature_state.tombstone_count": "essential",
    "feature_state.suppressed_count": "essential",
    "feature_state.entries_truncated": "essential",
    # Diagnostic summary blocks (kept if dropping verbose fits budget)
    "reconciliation": "diagnostic",
    "inspection.bounding_box_extremes": "diagnostic",
    "inspection.outline_vs_tessellation": "diagnostic",
    "inspection.round_chamfer_inventory": "diagnostic",
    "inspection.component_bounds": "diagnostic",
    "inspection.component_cylindrical_axes": "diagnostic",
    # Verbose items/prose dropped first on compact model summary overflow
    "inspection.round_chamfer_inventory.items": "verbose",
    "inspection.topology_normalization": "verbose",
    "inspection.counts_convention": "verbose",
    "inspection.envelope_basis_note": "verbose",
    "inspection.component_bounds.items_hint": "verbose",
    "inspection.component_cylindrical_axes.items_hint": "verbose",
    "feature_state.tombstones": "verbose",
    "feature_state.suppressed": "verbose",
}


def derive_keys(group: str, *, strip_prefix: str = "") -> tuple[str, ...]:
    """Derive a compatibility key tuple for ``group`` from :data:`FIELD_RULES`."""
    keys: list[str] = []
    seen: set[str] = set()
    for rule in FIELD_RULES:
        if group not in rule.groups:
            continue
        key = rule.path
        if strip_prefix and key.startswith(strip_prefix):
            key = key[len(strip_prefix) :]
        if key not in seen:
            seen.add(key)
            keys.append(key)
    return tuple(keys)


def effective_tier(key: str, *, op: str | None = None, failed: bool = False) -> Tier:
    """Return the effective budget tier for top-level operation field ``key``.

    Unregistered fields default to ``"verbose"`` so new native payload blobs
    are safely trimmed first rather than crowding out essential evidence.
    """
    rule = _TOP_LEVEL_RULE_BY_PATH.get(key)
    if rule is None:
        return "verbose"
    return rule.resolve(op=op, failed=failed)


def registered_operation_keys() -> frozenset[str]:
    """Return all registered top-level operation field names."""
    return frozenset(_TOP_LEVEL_RULE_BY_PATH.keys())


def find_unregistered_fields(record: dict[str, Any]) -> list[str]:
    """Return sorted top-level keys on ``record`` absent from :data:`FIELD_RULES`."""
    if not isinstance(record, dict):
        return []
    registered = _TOP_LEVEL_RULE_BY_PATH
    return sorted(
        key for key in record if key not in registered and key not in TRUNCATION_MARKER_KEYS
    )


def source_refs_by_key(*, tier: Tier | None = None) -> dict[str, str]:
    """Map rule path -> source_ref (optionally filtered to one base tier)."""
    return {rule.path: rule.source_ref for rule in FIELD_RULES if tier is None or rule.tier == tier}
