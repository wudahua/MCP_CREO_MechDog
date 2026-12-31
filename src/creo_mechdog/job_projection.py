"""R04 (FEAT-023/FEAT-039): bounded compact projections for job polls.

``detail=compact`` is the polling view, so it must stay small *and* keep the
measurements that decide whether an operation actually did what was asked.
This module is a pure projection: it copies only keys the native executor
already produced, never computes or backfills a value, and keeps ``null`` and
``reason`` exactly as reported. A missing measurement stays absent; it never
becomes ``0``.

Three projections:

- ``compact_operation``: the operation whitelist. It starts from the shared
  compact operation keys and adds the per-operation criteria of the surface
  chain (``surface_trim`` area before/after, ``surface_offset`` source area and
  measured distance, ``project_curve`` length/endpoints/route evidence and the
  ``solidify`` closure);
- ``compact_progress``: the worker progress receipt (stage, timings,
  availability) without log text;
- ``compact_job_list_item``: the list-view item. A list entry only carries the
  identity, state, times and a short message; full result context is fetched
  through ``creo_get_job`` so a bounded message never hides the failure.

Ordering in ``bridge.compact_job``: the optional ``sections`` selection runs
first, then this projection, then the shared sampling and 32 KiB budget.
"""

from __future__ import annotations

from typing import Any

from creo_mechdog.compact_sections import OPERATION_KEYS
from creo_mechdog.operation_results import (
    FAILED_EVIDENCE_KEYS,
    PROTECTED_OPERATION_KEYS,
    compact_craft_precheck,
    compact_edge_filter_matches,
    compact_precheck,
)

#: Identity, status and failure evidence that never leaves a compact record.
OPERATION_EVIDENCE_KEYS = tuple(
    dict.fromkeys(
        (
            *PROTECTED_OPERATION_KEYS,
            *FAILED_EVIDENCE_KEYS,
            "failed_operation",
            "detail_truncated",
        )
    )
)

#: Keys produced by native/surface_trim.cpp (``area_fields_json`` plus the
#: §4.5 kept-side basis). The status blocks and the null centroids are kept as
#: reported so a rejected or unmeasured side stays visible.
SURFACE_TRIM_KEYS = (
    "target_quilt_id",
    "area_before_mm2",
    "area_before_status",
    "area_after_mm2",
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
    # FEAT-102: the reference-point receipt and the retained area.
    "retained_area_mm2",
    "retained_area_status",
    "keep_near_point",
)

#: Keys produced by native/surfaces.cpp::generic_surface_offset (BUG-112
#: source-area receipt plus the measured distance).
SURFACE_OFFSET_KEYS = (
    "target_quilt_id",
    "source_area_mm2",
    "source_area_status",
    "offset_distance_mm",
    "measured_offset_distance_mm",
    "offset_distance_status",
    "direction",
    "offset_method",
    "volume_before_mm3",
    "volume_after_mm3",
)

#: Keys produced by native/project_curve.cpp: the source measurement, the
#: direction route and the resulting curve/endpoint measurement.
PROJECT_CURVE_KEYS = (
    "source_curve_id",
    "source_length_mm",
    "source_length_status",
    "target_quilt_id",
    "side",
    "direction",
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
    "helper_surfaces",
    "helper_swept_face_ids",
    "curve_feature_id",
    "feature_status",
    "curve_ids",
    "curve_visit_code",
    "edge_ids",
    "edge_visit_code",
    "curve_id",
    "curve_length_mm",
    "curve_length_status",
    "endpoints_mm",
    "endpoints_status",
    "curve_candidates",
    "curve_count",
    "simple_curve_count",
)

#: Keys produced by native/surface_loft.cpp: the created quilt id, the measured
#: area and whether it is open/closed, plus the element-tree evidence that a
#: failed boundary-blend regeneration needs. FEAT-065/M3 adds the per-slot
#: source kinds and geometry ids, the per-slot source records, the convergence
#: point block, ``unverified_input_forms`` (kept for compatibility; always empty
#: since the T3 live acceptance) and the structured rejection of an unusable
#: input. FEAT-065/M4 adds the boundary condition records (``status``,
#: ``tnc_index``, ``tan_cond_type``, ``stretch``, ``connect_chain`` once written),
#: the structured refusal of one condition and the bounded PRO_E_BNBLN_TAN_COND
#: sample.
SURFACE_LOFT_KEYS = (
    "sections",
    "section_count",
    "section_curve_ids",
    "section_source_kinds",
    "section_geometry_ids",
    "section_sources",
    "piecewise_ruled",
    "interpolation",
    "guides",
    "guide_count",
    "guide_curve_ids",
    "guide_source_kinds",
    "guide_geometry_ids",
    "guide_sources",
    "convergence_point",
    "unverified_input_forms",
    "failed_loft_input",
    # FEAT-101 3A: the section/guide mesh precheck (per-pair table trimmed).
    "precheck",
    "craft_precheck",
    "resolved_feature_ref_count",
    "boundary_conditions",
    "failed_boundary_condition",
    "tan_cond_tree",
    "route",
    "create_code",
    "create_element_errors",
    "extract_code",
    # BUG-135: a kept feature verified by geometry instead of the element tree
    # must say so in a compact poll, or "job succeeded" would read as a
    # tree-verified completion.
    "completion_verified_by",
    "completion_unverified_reason",
    "extracted_tree",
    "feature_id",
    "feature_type",
    "feature_status",
    "surface_type",
    "quilt_visit_code",
    "quilt_count",
    "quilt_ids",
    "quilt_id",
    "quilt_init_code",
    "surface_area_mm2",
    "surface_area_status",
    "quilt_closed_native",
    "closure",
    "surface_group",
    "has_solid",
    # BUG-119: the pre/post material snapshot. Without these the client cannot
    # tell "the model already had a solid" from "this loft created one".
    "has_solid_before",
    "has_solid_after",
    "created_solid_material",
    "material_bodies_before",
    "material_bodies_after",
    "volume_mm3_before",
    "volume_mm3_after",
)

#: Keys produced by native/surface_boundary_fill.cpp (DEV-074/H09): the echoed
#: ordered chain, the sameness/order evidence, the created quilt id, the
#: measured face count/area/closure and the boundary edge count. The
#: ``surface_group`` block carries the group measurement used for
#: ``boundary_edges``; every measurement keeps its own status.
SURFACE_BOUNDARY_FILL_KEYS = (
    "boundary",
    "boundary_curve_ids",
    "boundary_edges",
    "boundary_closed",
    "boundary_tolerance_mm",
    "chain_gap_max_mm",
    "route",
    "add_closed",
    "create_code",
    "create_element_errors",
    "extract_code",
    "tree_elements_read",
    "feature_id",
    "feature_type",
    "feature_status",
    "surface_type",
    "quilt_visit_code",
    "quilt_count",
    "quilt_ids",
    "quilt_id",
    "quilt_init_code",
    "surface_area_mm2",
    "surface_area_status",
    "quilt_closed_native",
    "closure",
    "face_count",
    "face_count_status",
    "surface_group",
    "has_solid",
    "solid_surface_count",
)

#: Keys produced by native/surface_round.cpp (DEV-074/H08): the result quilt id,
#: the measured face counts/areas before and after, closure, radius and the
#: solid-face evidence. Every measurement keeps its own status, so a compact
#: poll can tell a measured value from an unmeasured one.
SURFACE_ROUND_KEYS = (
    "quilt_id",
    "face_ids",
    "radius",
    "feature_id",
    "feature_status",
    "feature_type",
    "face_count_before",
    "face_count_before_status",
    "face_count",
    "face_count_status",
    "area_before_mm2",
    "area_before_status",
    "area_mm2",
    "area_status",
    "closed_before",
    "closed",
    "closed_status",
    "quilt_closed_native",
    "has_solid",
    "solid_surface_count",
)

#: Keys produced by native/surface_group.cpp (FEAT-039/H04). The whole group
#: block is kept together: every value carries its own status, so a compact
#: poll can still tell a measured zero from an unmeasured seam.
SURFACE_GROUP_KEYS = (
    "unit_name",
    "length_scale_to_mm",
    "tolerance_mm",
    "gap_search_mm",
    "group",
)

#: Keys produced by native/surface_curvature.cpp (DEV-074/H08). The face blocks,
#: the aggregate summary and the G1 block each keep their own status, so a
#: compact poll can tell a measured zero curvature from an unmeasured sample.
SURFACE_CURVATURE_KEYS = (
    "unit_name",
    "length_scale_to_mm",
    "curvature_unit",
    "radius_unit",
    "quilt_id",
    "samples_per_direction",
    "faces",
    "summary",
    "g1_max_angle_deg",
    "g1_status",
    "g1_threshold_deg",
    "within_g1",
    "g1_points",
)

SURFACE_QUALITY_KEYS = (
    "evaluations",
    "unit_name",
    "length_scale_to_mm",
    "seam",
    "smoothness",
)

#: Keys produced by native/surfaces.cpp::generic_surface_solid. ``closure`` is
#: the measured ProQuiltVolumeEval receipt (available/query_code/reason).
SOLIDIFY_KEYS = (
    "target_quilt_id",
    "closure",
    "side",
    "volume_before_mm3",
    "volume_after_mm3",
)

#: R05 (BUG-045/FEAT-012): the placement receipt from
#: ``native/advanced.cpp::assembly_pose_receipt``. ``rotation_convention`` names
#: the published row-vector mapping; ``transform``, ``transform_source``,
#: ``transform_code`` and ``length_unit`` are the pose read back from the
#: kernel. A failed readback keeps ``transform=null`` with its raw query code,
#: so compact never turns "unread" into a copied request pose.
ASSEMBLY_POSE_KEYS = (
    "rotation_convention",
    "input_rotation_convention",
    "rotation_tolerance",
    "transform",
    "transform_source",
    "transform_code",
    "length_unit",
)

#: FEAT-014: the miter request echo and the adjacency evidence that it released.
#: Both are the flange's own judgement fields, so a compact poll keeps them
#: instead of silently dropping the only record of the guard decision.
FLANGE_MITER_KEYS = (
    "miter_cuts",
    "adjacent_bend_ends_allowed",
)

#: BUG-169: leader identity, feature type, surface count and created member
#: count so a compact poll can distinguish a solid pattern from a silent no-op.
LINEAR_PATTERN_KEYS = (
    "leader_id",
    "leader_kind",
    "leader_feature_type",
    "leader_surface_count",
    "leader_surface_query_code",
    "group_leader",
    "member_count",
    "direction_reference",
)

CURVE_FROM_POINTS_KEYS = (
    "label",
    "feature_id",
    "curve_id",
    "curve_ids",
    "point_count",
    "closed",
    "closed_requested",
    "input_repeated_start",
    "endpoint_gap_mm",
    "closure_verified",
    "tangent_continuous",
    "endpoint_tangent_angle_deg",
    "implementation",
    "external_reference",
    "atb_linked",
    "temp_ibl_removed",
    "unit_name",
    "length_scale_to_mm",
    "curve_length_mm",
    "endpoints_mm",
    "max_point_error_mm",
    "parametric_point_edit_supported",
    "continuity_report",
)

CURVE_TWO_PROJECTIONS_KEYS = (
    "label",
    "first_sketch",
    "second_sketch",
    "feature_id",
    "curve_id",
    "curve_ids",
    "branch_count",
    "multiple_branches",
    "branch_notice",
    "branches",
    "curve_length_mm",
    "unit_name",
    "length_scale_to_mm",
    "associative_to_sketches",
)

CURVE_FROM_SURFACE_UV_KEYS = (
    "prototype",
    "label",
    "surface_id",
    "feature_id",
    "curve_id",
    "uv_point_count",
    "outside_contour_count",
    "closed",
    "closed_requested",
    "input_repeated_start",
    "endpoint_gap_mm",
    "closure_verified",
    "tangent_continuous",
    "endpoint_tangent_angle_deg",
    "implementation",
    "external_reference",
    "atb_linked",
    "max_point_error_mm",
    "curve_length_mm",
    "associative_to_parent_surface",
    "prototype_note",
)

#: BUG-276: native assembly interference check verdict and pair details.
#: Without this whitelist compact/poll silently strips every interference field.
CHECK_INTERFERENCE_KEYS = (
    "clearances",
    "method",
    "exact_check_available",
    "pro_fit_code",
    "has_interference",
    "interference_count",
    "total_interference_volume_mm3",
    "interferences",
    "aabb_overlap_detected",
    "aabb_overlap_count",
    "aabb_overlaps",
    "warning",
)

REGENERATE_KEYS = (
    "components_reloaded",
    "reloaded_component_count",
    "reloaded_components",
    "stale_component_sources",
    "note",
)

#: BUG-299: per-operation summary keys for ``sheetmetal_planar_wall`` from native/planar_wall.cpp.
SHEETMETAL_PLANAR_WALL_KEYS = (
    "feature",
    "sketch",
    "form",
    "length",
    "width",
    "thickness",
    "direction",
    "origin",
    "dimension_count",
    "volume_mm3",
    "sheetmetal_body",
    "thickness_measured_mm",
    "thickness_verified",
)

QUILT_MERGE_KEYS = (
    "knit_tolerance_mm",
    "measured_separation_mm",
    "feature_id",
    "result_quilt_id",
    "closed",
    "closed_status",
    "quilt_closed_native",
    "open_boundary_edges",
    "area_mm2",
    "area_status",
    "merge_type",
)

_OPERATION_CRITERIA: dict[str, tuple[str, ...]] = {
    "regenerate": REGENERATE_KEYS,
    "assemble_component": ASSEMBLY_POSE_KEYS,
    "component_placement": ASSEMBLY_POSE_KEYS,
    "check_interference": CHECK_INTERFERENCE_KEYS,
    "surface_trim": SURFACE_TRIM_KEYS,
    "surface_loft": SURFACE_LOFT_KEYS,
    "quilt_merge": QUILT_MERGE_KEYS,
    "surface_boundary_fill": SURFACE_BOUNDARY_FILL_KEYS,
    "surface_round": SURFACE_ROUND_KEYS,
    "surface_group_measure": SURFACE_GROUP_KEYS,
    "surface_curvature": SURFACE_CURVATURE_KEYS,
    "surface_quality_inspect": SURFACE_QUALITY_KEYS,
    "surface_offset": SURFACE_OFFSET_KEYS,
    "project_curve": PROJECT_CURVE_KEYS,
    "curve_from_points": CURVE_FROM_POINTS_KEYS,
    "curve_two_projections": CURVE_TWO_PROJECTIONS_KEYS,
    "curve_from_surface_uv": CURVE_FROM_SURFACE_UV_KEYS,
    "intersect_curve": (
        "mode",
        "datum_plane_selection_type",
        "branch_policy",
        "branch_count",
        "multiple_branches",
        "ambiguous",
        "unique_branch_resolved",
        "never_merged",
        "curve_id",
        "selected_curve_ids",
        "selected_indices",
        "branches",
        "branch_selection",
    ),
    "surface_curve_offset": (
        "offset_semantics",
        "geodesic_verified",
        "on_surface_offset_verified",
        "requested_distance_mm",
        "side",
        "source_curve_id",
        "branch_policy",
        "branch_count",
        "multiple_branches",
        "ambiguous",
        "unique_branch_resolved",
        "curve_id",
        "selected_curve_ids",
        "branches",
        "sample_distances_mm",
        "max_sample_distance_mm",
    ),
    "solidify": SOLIDIFY_KEYS,
    "thicken": (
        "thickness",
        "side",
        "mode",
        "new_body",
        "new_body_requested",
        "new_body_verified",
        "body_id",
        "body_label",
        "area_before_mm2",
        "area_after_mm2",
        "source_area_mm2",
        "volume_before_mm3",
        "volume_after_mm3",
        "volume_delta_mm3",
        "regeneration",
    ),
    "sweep": (
        "trajectory_start",
        "flip_trajectory",
        "trajectory_start_verified",
        "trajectory_reversed",
        "sweep_geometry",
        "section_path",
        "volume_before_mm3",
        "volume_after_mm3",
    ),
    "round": (
        "size",
        "surface_type",
        "round_kind",
        "conic_rho",
        "native_conic_type",
        "native_conic_value",
        "deduplicated_same_circle_refs",
        "volume_before_mm3",
        "volume_after_mm3",
        "material_delta_mm3",
        "reference_application",
    ),
    "sheetmetal_flange": FLANGE_MITER_KEYS,
    "sheetmetal_planar_wall": SHEETMETAL_PLANAR_WALL_KEYS,
    "linear_pattern": LINEAR_PATTERN_KEYS,
}

#: Progress receipt keys from ``native_stage.stall_report``. Log text and any
#: other nested value are not part of the polling projection.
PROGRESS_KEYS = (
    "readable",
    "log_bytes",
    "tail_bytes",
    "truncated",
    "log_over_soft_limit",
    "stage",
    "sub_stage",
    "elapsed_ms",
    "since_start_ms",
    "idle_seconds",
    "log_age_seconds",
    "stages_seen",
    "marker_scan_bytes",
    "marker_source",
    "dominant_tail_line",
    "dominant_tail_line_count",
    "reason",
    "operation_index",
    "operation_total",
    "operation_label",
    "operation_state",
    "progress_elapsed_ms",
    "progress_text",
)

#: List-view identity and state. ``job_id`` is the detail entry: the caller
#: reads the result with ``creo_get_job(job_id, detail=...)``.
LIST_ITEM_KEYS = (
    "job_id",
    "model_id",
    "status",
    "stage",
    "created_at",
    "started_at",
    "finished_at",
)

#: Success/failure classification of the manifest status.
OUTCOMES = {
    "succeeded": "success",
    "failed": "failure",
    "unknown_outcome": "unknown",
    "queued": "pending",
    "running": "pending",
}

#: A single list item stays at or below this serialized size. The 640 B target
#: leaves room for the list framing, so 50 items stay inside 32768 B.
LIST_ITEM_BUDGET = 620
#: A list message is cut to this many characters first, then to the item budget.
LIST_MESSAGE_MAX_CHARS = 200

#: Compact points at the paginated full view with the exact parameters.
FULL_DETAIL_HINT = (
    "Compact omits raw logs and unnamed blocks. Use creo_get_job(job_id, "
    'detail="full", section="operations_result", limit=50, cursor=<next_cursor>) '
    "for every operation record; omit section for the whole view, or use "
    "section=operations_input/result_entries for the other pages."
)


def operation_keys(operation: dict[str, Any]) -> tuple[str, ...]:
    """Every key ``compact_operation`` may copy for one operation record."""
    criteria = _OPERATION_CRITERIA.get(operation.get("op"), ())
    return tuple(dict.fromkeys((*OPERATION_KEYS, *OPERATION_EVIDENCE_KEYS, *criteria)))


def compact_operation(operation: dict[str, Any]) -> dict[str, Any]:
    """Project one native operation record onto its compact whitelist.

    Only keys already present on the record are copied; values (including
    ``null`` and nested ``reason`` fields) are never rewritten, measured or
    defaulted.
    """
    if not isinstance(operation, dict):
        return {}
    projected = {key: operation[key] for key in operation_keys(operation) if key in operation}
    seam = projected.get("seam")
    if isinstance(seam, dict) and seam.get("seam_mode") in ("shared_edge", "seam_plane"):
        # Preserve the bilateral verdict under the compact budget, without mutating full evidence.
        if isinstance(seam.get("samples"), list):
            summary = dict(seam)
            summary["samples_omitted"] = len(summary.pop("samples"))
            projected["seam"] = summary
    weld = projected.get("endpoint_weld")
    if isinstance(weld, dict):
        projected_weld = {
            key: weld[key]
            for key in (
                "policy",
                "applied",
                "applied_by",
                "native_applied",
                "snap_applied_pairs",
                "welded_pairs",
                "candidate_pairs",
                "accepted_pairs",
                "refused_pairs",
                "failure_reason",
                # BUG-241: the largest move actually applied to the profile.
                "max_geometry_move_mm",
            )
            if key in weld
        }
        refused_items = weld.get("refused")
        if isinstance(refused_items, list) and refused_items:
            projected_weld["refused"] = refused_items[:4]
        projected["endpoint_weld"] = projected_weld
    normalization = projected.get("arc_endpoint_normalization")
    if isinstance(normalization, dict):
        projected["arc_endpoint_normalization"] = {
            key: normalization[key]
            for key in ("max_move_mm", "endpoint_count")
            if key in normalization
        }
    cocircular = projected.get("arc_cocircular")
    if isinstance(cocircular, dict):
        projected["arc_cocircular"] = {
            key: cocircular[key]
            for key in (
                "bound_mm",
                "applied",
                "applied_cluster_count",
                "refused_cluster_count",
                "max_move_mm",
                "cluster_count",
                "applicable_clusters",
            )
            if key in cocircular
        }
    precheck = projected.get("precheck")
    if isinstance(precheck, dict):
        projected["precheck"] = compact_precheck(precheck, op=projected.get("op"))
    craft_precheck = projected.get("craft_precheck")
    if isinstance(craft_precheck, dict):
        projected["craft_precheck"] = compact_craft_precheck(craft_precheck)
    if "edge_filter_matches" in projected:
        projected["edge_filter_matches"] = compact_edge_filter_matches(
            projected["edge_filter_matches"]
        )
    return projected


def compact_progress(progress: dict[str, Any]) -> dict[str, Any]:
    """Project a progress receipt onto its stage/timing keys, dropping log text."""
    if not isinstance(progress, dict):
        return {}
    return {key: progress[key] for key in PROGRESS_KEYS if key in progress}


def _fit_message(item: dict[str, Any], text: str) -> None:
    """Bound one list message by characters and then by the item byte budget."""
    from creo_mechdog.model_queries import serialized_size

    prefix = text[:LIST_MESSAGE_MAX_CHARS]
    truncated = len(text) > LIST_MESSAGE_MAX_CHARS
    while True:
        item["message"] = prefix + ("…" if truncated else "")
        if truncated:
            item["message_truncated"] = True
        else:
            item.pop("message_truncated", None)
        if serialized_size(item) <= LIST_ITEM_BUDGET or not prefix:
            return
        prefix = prefix[:-1]
        truncated = True


def compact_job_list_item(manifest: dict[str, Any]) -> dict[str, Any]:
    """Project one job manifest onto the bounded list item.

    The item carries identity, status, times, the success/failure
    classification and a bounded ``message``. The result, revision, rollback
    and failure context stay on ``creo_get_job``; the ``job_id`` is the entry.
    """
    if not isinstance(manifest, dict):
        return {}
    item = {key: manifest[key] for key in LIST_ITEM_KEYS if key in manifest}
    item["outcome"] = OUTCOMES.get(manifest.get("status"), "unknown")
    message = manifest.get("message")
    if isinstance(message, str) and message:
        _fit_message(item, message)
    return item
