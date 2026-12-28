"""Parametrized >32 KiB budget trimming & full compact_job regression tests (DEV-126/BUG-299)."""

from __future__ import annotations

import copy
import unittest

import bridge
from creo_mechdog.compact_sections import (
    OPERATION_KEYS,
    PROTECTED_RESULT_KEYS,
    apply_sections,
)
from creo_mechdog.job_projection import _OPERATION_CRITERIA
from creo_mechdog.model_queries import RESPONSE_BUDGET, serialized_size
from creo_mechdog.results.limits import (
    FAILED_EVIDENCE_KEYS,
    OUTCOME_OPERATION_KEYS,
    PROTECTED_OPERATION_KEYS,
    SAMPLE_LIMIT,
)
from creo_mechdog.results.status import enforce_compact_budget

EXPECTED_PROTECTED_OPERATION_KEYS = frozenset(
    {
        "op",
        "index",
        "label",
        "succeeded",
        "execution_status",
        "effect_status",
        "unchanged",
        "message",
    }
)

EXPECTED_FAILED_EVIDENCE_KEYS = frozenset(
    {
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
        "precheck",
    }
)

EXPECTED_PROTECTED_RESULT_KEYS = frozenset(
    {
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
        "cleanup_compensated",
        "cleanup_compensation_note",
        "native_outcome",
        "recovery_guidance",
        "model_unchanged",
        "rollback_message",
        "rollback_code",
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
        "failed_operation",
        "inspection_source",
        "adopted",
        "terminal_effect",
        "operations_total",
        "operations_truncated",
        "snapshot_write_back",
    }
)

EXPECTED_OUTCOME_OPERATION_KEYS = frozenset(
    {
        "quilt_id",
        "quilt_ids",
        "quilt_count",
        "quilt_closed_native",
        "has_solid",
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
        "section_source_kinds",
        "section_geometry_ids",
        "guide_source_kinds",
        "guide_geometry_ids",
        "unverified_input_forms",
        "piecewise_ruled",
        "interpolation",
        "volume_mm3",
        "curve_id",
        "sweep_geometry",
        "helical_sweep",
        "length_mm",
        "surface_id",
        "feature_id",
        "leader_id",
        "leader_kind",
        "leader_surface_count",
        "member_count",
        "rib_diagnostics",
        "material_effect",
        "warnings",
        "zero_material_delta_note",
        "endpoint_weld",
        "arc_endpoint_normalization",
        "arc_cocircular",
        "arc_input_audit",
        "arc_reseat_receipt",
        "dry_run",
        "resolved_count",
        "resolved_references",
        "duplicate_circle_pairs",
        "radius_feasibility_warnings",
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
        "method",
        "exact_check_available",
        "pro_fit_code",
        "has_interference",
        "interference_count",
        "total_interference_volume_mm3",
        "feature_extent_mm",
        "body_label",
        "aabb_overlap_detected",
        "aabb_overlap_count",
        "warning",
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
        "edge_filter_matches",
        "degenerate_full_round",
        "section_area_agreement",
        "material_removed_mm3",
        "probe_points",
        "connectivity",
    }
)


def _op_for_outcome_key(key: str) -> str:
    if key in OPERATION_KEYS or key in PROTECTED_OPERATION_KEYS or key in FAILED_EVIDENCE_KEYS:
        return "extrude"
    for op_name, criteria_keys in _OPERATION_CRITERIA.items():
        if key in criteria_keys:
            return op_name
    return "extrude"


def _base_op(index: int = 0, *, op: str = "extrude", failed: bool = False) -> dict:
    return {
        "op": op,
        "index": index,
        "label": f"op_{index:03d}",
        "succeeded": not failed,
        "execution_status": "failed" if failed else "succeeded",
        "effect_status": "rolled_back" if failed else "committed",
        "unchanged": False,
        "message": "failed" if failed else "ok",
    }


def _sample_value_for_key(key: str):
    if key == "edge_filter_matches":
        return [
            {
                "kind": "edge_filter",
                "scanned_edges": 12,
                "matched_count": 4,
                "matched_edge_ids": [1, 2, 3, 4],
                "expected_count_mode": "exact",
                "merge_same_circle": True,
                "exclude_tangent_edges": False,
            }
        ]
    if key == "endpoint_weld":
        return {"policy": "weld", "applied": True}
    if key == "arc_endpoint_normalization":
        return {"max_move_mm": 0.0001, "endpoint_count": 2}
    if key == "arc_cocircular":
        return {"bound_mm": 0.001, "applied": True}
    if key == "precheck":
        return {
            "non_tangent_edge_count": 4,
            "estimated_material_delta_mm3": -3.25,
            "half_thickness_warning": False,
        }
    if key in ("succeeded", "unchanged", "dry_run", "has_interference", "axis_auto_reordered"):
        return True
    if key in ("index", "resolved_count", "operations_total"):
        return 3
    if key in ("warnings", "angles_deg", "quilt_ids", "purged_labels", "feature_errors"):
        return [f"sample_{key}"]
    return f"sentinel_{key}"


class BudgetTrimmingRegressionTests(unittest.TestCase):
    def test_protected_key_sets_match_frozen_contracts_without_duplicates(self) -> None:
        self.assertEqual(len(PROTECTED_OPERATION_KEYS), len(set(PROTECTED_OPERATION_KEYS)))
        self.assertEqual(len(OUTCOME_OPERATION_KEYS), len(set(OUTCOME_OPERATION_KEYS)))
        self.assertEqual(len(FAILED_EVIDENCE_KEYS), len(set(FAILED_EVIDENCE_KEYS)))
        self.assertEqual(len(PROTECTED_RESULT_KEYS), len(set(PROTECTED_RESULT_KEYS)))

        self.assertEqual(set(PROTECTED_OPERATION_KEYS), EXPECTED_PROTECTED_OPERATION_KEYS)
        self.assertEqual(set(OUTCOME_OPERATION_KEYS), EXPECTED_OUTCOME_OPERATION_KEYS)
        self.assertEqual(set(FAILED_EVIDENCE_KEYS), EXPECTED_FAILED_EVIDENCE_KEYS)
        self.assertEqual(set(PROTECTED_RESULT_KEYS), EXPECTED_PROTECTED_RESULT_KEYS)

    def test_every_outcome_key_is_admitted_by_compact_operation(self) -> None:
        all_criteria = set().union(*_OPERATION_CRITERIA.values())
        admitted = (
            set(OPERATION_KEYS)
            | set(PROTECTED_OPERATION_KEYS)
            | set(FAILED_EVIDENCE_KEYS)
            | all_criteria
        )
        missing = sorted(set(OUTCOME_OPERATION_KEYS) - admitted)
        self.assertEqual(missing, [])

    def test_every_protected_operation_key_survives_32k_trim(self) -> None:
        for key in PROTECTED_OPERATION_KEYS:
            with self.subTest(key=key):
                op = _base_op()
                op["bloat"] = "x" * 40_000
                expected = copy.deepcopy(op[key])
                summary = {"result": {"success": True, "operations": [op]}}
                self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)

                trimmed = enforce_compact_budget(summary)
                self.assertLessEqual(serialized_size(trimmed), RESPONSE_BUDGET)
                kept = trimmed["result"]["operations"][0]
                self.assertNotIn("bloat", kept)
                self.assertTrue(kept["detail_truncated"])
                self.assertEqual(kept[key], expected)

    def test_every_outcome_operation_key_survives_32k_trim(self) -> None:
        for key in OUTCOME_OPERATION_KEYS:
            with self.subTest(key=key):
                op = _base_op()
                value = _sample_value_for_key(key)
                op[key] = value
                op["bloat"] = "x" * 40_000
                summary = {"result": {"success": True, "operations": [op]}}
                self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)

                trimmed = enforce_compact_budget(summary)
                self.assertLessEqual(serialized_size(trimmed), RESPONSE_BUDGET)
                kept = trimmed["result"]["operations"][0]
                self.assertNotIn("bloat", kept)
                self.assertTrue(kept["detail_truncated"])
                self.assertEqual(kept[key], value)

    def test_full_compact_job_pipeline_preserves_every_outcome_key_under_32k_budget(self) -> None:
        for key in OUTCOME_OPERATION_KEYS:
            with self.subTest(key=key):
                op_name = _op_for_outcome_key(key)
                op = _base_op(op=op_name)
                value = _sample_value_for_key(key)
                op[key] = value
                # ``metadata`` is admitted by compact_operation so the manifest stays
                # >32 KiB into enforce_compact_budget Stage 2, exercising the full
                # compact_job -> compact_operation -> _status_core chain.
                op["metadata"] = {"bulk_trace": "m" * 40_000}
                manifest = {
                    "job_id": "a" * 32,
                    "kind": "generic",
                    "model_id": "b" * 32,
                    "status": "succeeded",
                    "stage": "verified",
                    "revision": 1,
                    "readonly": False,
                    "created_at": "2026-12-16T00:00:00+00:00",
                    "finished_at": "2026-12-16T00:00:05+00:00",
                    "message": "ok",
                    "operations": [{"op": op_name, "label": "op_000"}],
                    "result": {
                        "success": True,
                        "code": 0,
                        "message": "ok",
                        "saved_file_reloaded_and_verified": True,
                        "operations": [op],
                    },
                }

                compact = bridge.compact_job(manifest)
                self.assertLessEqual(serialized_size(compact), RESPONSE_BUDGET)
                kept = compact["result"]["operations"][0]
                self.assertNotIn("metadata", kept)
                self.assertTrue(kept["detail_truncated"])
                self.assertEqual(kept[key], value)

    def test_every_protected_result_key_survives_sections_and_32k_trim(self) -> None:
        for key in PROTECTED_RESULT_KEYS:
            with self.subTest(key=key):
                op = _base_op()
                op["bloat"] = "x" * 40_000
                result_block = {
                    "success": True,
                    "code": 0,
                    "message": "ok",
                    "saved_file_reloaded_and_verified": True,
                    "preview": {"path": "preview.jpg"},
                    "operations": [op],
                }
                value = _sample_value_for_key(key)
                result_block.setdefault(key, value)
                expected = copy.deepcopy(result_block[key])

                summary = {"job_id": "a" * 32, "status": "succeeded", "result": result_block}
                projected = apply_sections(summary, [])
                self.assertIn(key, projected["result"])
                self.assertEqual(projected["result"][key], expected)

                projected_with_ops = apply_sections(summary, ["operations"])
                self.assertGreater(serialized_size(projected_with_ops), RESPONSE_BUDGET)
                trimmed = enforce_compact_budget(projected_with_ops)
                self.assertLessEqual(serialized_size(trimmed), RESPONSE_BUDGET)
                self.assertIn(key, trimmed["result"])
                if key == "operations_total":
                    self.assertEqual(trimmed["result"][key], 1)
                elif key == "operations_truncated":
                    self.assertFalse(trimmed["result"][key])
                else:
                    self.assertEqual(trimmed["result"][key], expected)

    def test_every_failed_evidence_key_survives_32k_trim_on_failed_record(self) -> None:
        for key in FAILED_EVIDENCE_KEYS:
            with self.subTest(key=key):
                op = _base_op(op="round" if key == "precheck" else "extrude", failed=True)
                value = _sample_value_for_key(key)
                op[key] = value
                op["bloat"] = "x" * 40_000
                summary = {
                    "result": {
                        "success": False,
                        "failed_operation_index": 0,
                        "operations": [op],
                    }
                }
                self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)

                trimmed = enforce_compact_budget(summary)
                self.assertLessEqual(serialized_size(trimmed), RESPONSE_BUDGET)
                kept = trimmed["result"]["operations"][0]
                self.assertNotIn("bloat", kept)
                self.assertEqual(kept[key], value)

    def test_multi_op_60_ops_with_tail_failure_keeps_failed_record_within_budget(self) -> None:
        ops = []
        for idx in range(60):
            is_failed = idx == 55
            rec = _base_op(idx, failed=is_failed)
            rec["bloat"] = "z" * 1_200
            if is_failed:
                rec["failed_stage"] = "regeneration"
                rec["feature_errors"] = {"total": 1, "truncated": False, "sample": [{"code": -1}]}
            ops.append(rec)

        summary = {
            "result": {
                "success": False,
                "failed_operation_index": 55,
                "operations": ops,
            }
        }
        self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)

        trimmed = enforce_compact_budget(summary)
        self.assertLessEqual(serialized_size(trimmed), RESPONSE_BUDGET)
        res = trimmed["result"]
        self.assertEqual(res["operations_total"], 60)
        self.assertTrue(res["operations_truncated"])
        self.assertEqual(len(res["operations"]), SAMPLE_LIMIT + 1)
        tail = res["operations"][-1]
        self.assertEqual(tail["index"], 55)
        self.assertEqual(tail["execution_status"], "failed")
        self.assertEqual(tail["failed_stage"], "regeneration")
        self.assertEqual(tail["feature_errors"]["sample"][0]["code"], -1)

    def test_round_precheck_nested_trimming_under_32k_budget(self) -> None:
        precheck = {
            "non_tangent_edge_count": 50,
            "non_tangent_total_length_mm": 210.5,
            "estimated_material_delta_mm3": -14.2,
            "suggested_expected_material_delta_mm3": {"min": -18.0, "max": -10.0},
            "half_thickness_warning": True,
            "half_thickness_warning_source": "twin_pairs",
            "twin_pair_count": 3,
            "tangent_edge_ids": list(range(1, 51)),
            "suggested_groups": [
                {"name": "group_a", "edge_ids": [1, 2]},
                {"name": "group_b", "edge_ids": [3, 4, 5]},
            ],
        }
        op = _base_op(op="round")
        op["dry_run"] = True
        op["precheck"] = precheck
        op["bloat"] = "b" * 40_000
        summary = {"result": {"success": True, "operations": [op]}}

        trimmed = enforce_compact_budget(summary)
        self.assertLessEqual(serialized_size(trimmed), RESPONSE_BUDGET)
        kept_pre = trimmed["result"]["operations"][0]["precheck"]
        for k in (
            "non_tangent_edge_count",
            "non_tangent_total_length_mm",
            "estimated_material_delta_mm3",
            "suggested_expected_material_delta_mm3",
            "half_thickness_warning",
            "half_thickness_warning_source",
            "twin_pair_count",
        ):
            self.assertEqual(kept_pre[k], precheck[k])
        self.assertEqual(kept_pre["tangent_edge_count"], 50)
        self.assertTrue(kept_pre["tangent_edge_ids"]["truncated"])
        self.assertEqual(len(kept_pre["tangent_edge_ids"]["sample"]), SAMPLE_LIMIT)
        self.assertEqual(kept_pre["suggested_groups_count"], 2)
        self.assertEqual(kept_pre["suggested_group_sizes"], [2, 3])

    def test_edge_filter_matches_overflow_compaction_under_32k_budget(self) -> None:
        matches = []
        for i in range(25):
            entry = {
                "kind": "edge_filter",
                "scanned_edges": 60,
                "matched_count": 30,
                "expected_count_mode": "exact",
                "merge_same_circle": True,
                "exclude_tangent_edges": True,
                "matched_edge_ids": list(range(1000 + i * 30, 1000 + (i + 1) * 30)),
                "matched_edge_summaries": [
                    {"id": eid, "type": "line", "length_mm": 15.0} for eid in range(30)
                ],
            }
            if i == 0:
                entry["dropped_same_circle_ids"] = list(range(2000, 2025))
            if i == 1:
                entry["selected_edge_ids"] = list(range(3000, 3025))
            matches.append(entry)
        op = _base_op(op="round")
        op["edge_filter_matches"] = matches
        op["bloat"] = "m" * 40_000
        summary = {"result": {"success": True, "operations": [op]}}

        trimmed = enforce_compact_budget(summary)
        self.assertLessEqual(serialized_size(trimmed), RESPONSE_BUDGET)
        compacted = trimmed["result"]["operations"][0]["edge_filter_matches"]
        self.assertEqual(compacted["total"], 25)
        self.assertTrue(compacted["truncated"])
        self.assertEqual(len(compacted["sample"]), SAMPLE_LIMIT)
        first = compacted["sample"][0]
        self.assertEqual(first["kind"], "edge_filter")
        self.assertEqual(first["scanned_edges"], 60)
        self.assertEqual(first["matched_count"], 30)
        self.assertTrue(first["merge_same_circle"])
        self.assertTrue(first["exclude_tangent_edges"])
        self.assertNotIn("matched_edge_summaries", first)
        self.assertEqual(first["matched_edge_summaries_count"], 30)
        self.assertEqual(first["matched_edge_ids"]["total"], 30)
        self.assertTrue(first["matched_edge_ids"]["truncated"])
        self.assertEqual(len(first["matched_edge_ids"]["sample"]), SAMPLE_LIMIT)
        self.assertEqual(first["dropped_same_circle_ids"]["total"], 25)
        self.assertTrue(first["dropped_same_circle_ids"]["truncated"])
        self.assertEqual(len(first["dropped_same_circle_ids"]["sample"]), SAMPLE_LIMIT)
        second = compacted["sample"][1]
        self.assertEqual(second["selected_edge_ids"]["total"], 25)
        self.assertTrue(second["selected_edge_ids"]["truncated"])
        self.assertEqual(len(second["selected_edge_ids"]["sample"]), SAMPLE_LIMIT)

    def test_stage3_honest_budget_overflow_keeps_protected_evidence(self) -> None:
        op = _base_op(failed=True)
        op["material_removed_mm3"] = 123.45
        op["failed_stage"] = "regeneration"
        op["bloat"] = "z" * 1_000
        summary = {
            "result": {
                "success": False,
                "failed_operation_index": 0,
                "message": "Protected failure context must remain intact",
                "saved_file_reloaded_and_verified": False,
                "rollback_succeeded": True,
                "operations": [op],
            }
        }
        trimmed = enforce_compact_budget(summary, budget=256)
        res = trimmed["result"]
        self.assertTrue(res["result_budget"]["exceeded"])
        self.assertEqual(res["result_budget"]["budget_bytes"], 256)
        self.assertGreater(res["result_budget"]["serialized_bytes"], 256)
        self.assertEqual(res["message"], "Protected failure context must remain intact")
        self.assertTrue(res["rollback_succeeded"])
        self.assertEqual(res["operations"][0]["material_removed_mm3"], 123.45)
        self.assertEqual(res["operations"][0]["failed_stage"], "regeneration")


if __name__ == "__main__":
    unittest.main()
