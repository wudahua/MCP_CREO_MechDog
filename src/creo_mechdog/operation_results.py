"""Terminal operation result projection shared by native and job views (T02).

The native executor publishes one terminal record per requested operation with
a zero-based ``index``, an ``execution_status`` and an ``effect_status``. This
module keeps the persisted job result on the same contract: it only fills the
two status fields for records that predate the native change (legacy jobs and
synthetic fixtures) and never invents records or upgrades unknown outcomes.

Existing ``succeeded`` stays a report of the execution fact. It never implies
that the transaction committed; ``effect_status`` carries that meaning.
"""

from __future__ import annotations

import math  # noqa: F401
from typing import Any  # noqa: F401

from creo_mechdog.cut_geometry_context import annotate_cut_geometry_context  # noqa: F401
from creo_mechdog.results.annotations import (  # noqa: F401
    _ARC_ACTUAL_FIELDS,
    _ARC_MEASURED_FIELDS,
    _OPEN_EDGE_RECORD_KEYS,
    _REVOLVE_AXIS_FRAMES,
    _REVOLVE_AXIS_KINDS,
    _REVOLVE_AXIS_RESOLUTION_FIELDS,
    _REVOLVE_AXIS_SOURCES,
    _SKETCH_ORIGIN_DIAGNOSTIC_FIELDS,
    ALIAS_RECEIPT_KEYS,
    CURVATURE_VALUE_KEYS,
    EXTRUDE_DEPTH_DEFAULTED,
    EXTRUDE_DEPTH_FIELDS,
    EXTRUDE_DEPTH_SOURCES,
    EXTRUDE_DEPTH_TYPES,
    KEPT_SIDE_STATUS_DIAGNOSTICS,
    KEPT_SIDE_VALUE_KEYS,
    MATERIAL_EFFECT_TOLERANCE_MM3,
    OFFSET_DISTANCE_SOURCES,
    SURFACE_CURVATURE_SAMPLE_NOTE,
    SURFACE_GROUP_OPEN_EDGE_RECORD_LIMIT,
    SURFACE_GROUP_STATES,
    SURFACE_QUALITY_SAMPLE_NOTE,
    _axis_code,
    _bbox_value,
    _finite_scalar,
    _finite_vector,
    _kept_side_value,
    _normalize_open_edge_record,
    _normalize_open_edge_records,
    _null_curvature_values,
    _open_edge_point,
    _profile_summary,
    _quilt_id,
    _source_for,
    _status_is_available,
    _unknown_arc_actual,
    _unknown_revolve_axis,
    _unknown_sketch_origin_diagnostics,
    alias_receipts_needed,
    annotate_alias_receipts,
    annotate_arc_geometry,
    annotate_cut_volume_check,
    annotate_extrude_depth,
    annotate_feature_errors,
    annotate_feature_state,
    annotate_geometry_deviation,
    annotate_kept_side_basis,
    annotate_material_effect,
    annotate_mirror_expansion,
    annotate_name_conflict_registry,
    annotate_native_result,
    annotate_offset_distance_status,
    annotate_plane_reuse_warnings,
    annotate_profiles,
    annotate_quilt_result_ids,
    annotate_revolve_axis,
    annotate_save_recovery,
    annotate_sketch_origin_diagnostics,
    annotate_sketch_shifted,
    annotate_source_area_status,
    annotate_standard_hole,
    annotate_surface_curvature,
    annotate_surface_group,
    annotate_surface_quality,
    annotate_symmetric_depth_semantics,
    material_effect_from_delta,
    normalize_extrude_depth,
    normalize_kept_side_basis,
    normalize_offset_distance_status,
    normalize_region_measurement_status,
    normalize_revolve_axis,
    normalize_sketch_origin_diagnostics,
    normalize_source_area_status,
    normalize_surface_curvature,
    normalize_surface_curvature_face,
    normalize_surface_group,
    normalize_surface_quality,
    project_arc_echo,
    surface_curvature_readout,
    surface_group_failure_payload,
    surface_quality_readout,
)
from creo_mechdog.results.errors import (  # noqa: F401
    ROLLBACK_DIFFERENCE_STATUSES,
    _normalize_collection_difference,
    _normalize_id_block,
    _normalize_readability,
    _normalize_volume_difference,
    normalize_feature_errors,
    normalize_rollback_difference,
    normalize_save_failure,
)
from creo_mechdog.results.field_tiers import (  # noqa: F401
    FIELD_RULES,
    FieldRule,
    Tier,
    effective_tier,
)
from creo_mechdog.results.limits import (  # noqa: F401
    EFFECT_STATUSES,
    EXECUTION_STATUSES,
    EXTERNAL_OUTPUT_OPS,
    FAILED_EVIDENCE_KEYS,
    FEATURE_ERROR_SAMPLE_LIMIT,
    LOFT_PRECHECK_COMPACT_KEYS,
    OUTCOME_OPERATION_KEYS,
    PROTECTED_OPERATION_KEYS,
    ROUND_PRECHECK_COMPACT_KEYS,
    SAMPLE_LIMIT,
    SECTION_ERROR_SAMPLE_LIMIT,
    SURFACE_GROUP_OUTCOME_KEYS,
    _bounded_block,
    _bounded_count,
    _bounded_generic_block,
    _bounded_truncated,
    _finite_number,
    _text_or_none,
    bounded_entries,
    bounded_summary,
    compact_craft_precheck,
    compact_edge_filter_matches,
    compact_loft_precheck,
    compact_precheck,
)
from creo_mechdog.results.status import (  # noqa: F401
    _effect_status,
    _execution_counts,
    _execution_status,
    _status_core,
    enforce_compact_budget,
    normalize_operations,
)
from creo_mechdog.seam_g1 import assess_seam  # noqa: F401


# ---------------------------------------------------------------------------
# BUG-113: save and rollback failure evidence.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# FEAT-008 / BUG-088 (Q13): one bounded-summary contract for compact results.
# ---------------------------------------------------------------------------
