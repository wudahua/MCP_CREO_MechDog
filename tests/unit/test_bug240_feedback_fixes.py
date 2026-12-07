"""BUG-240: repairs made from the 2026-12-04 live-modelling feedback.

The source is
``docs/validation/2026-12-04_CREO_0.58.0_复杂钣金特征与草图求解及装配验收缺口.md``.
These cases cover the six Python-side fixes: a definite native failure is no
longer reported as an unknown outcome, the sheetmetal template and leftover
model-name failures carry their next action, a zero-material cut publishes
direction suggestions and a compact summary line, a failed mass query names the
broken link, the topology normalization rules are published with the counts, and
``iso`` is accepted as an export view alias.
"""

import unittest

from pydantic import ValidationError

from creo_mechdog import reconciliation, rollback_status
from creo_mechdog.creo_startup import classify_startup_owner
from creo_mechdog.cut_geometry_context import (
    annotate_cut_geometry_context,
    attach_failed_operation_summary,
    normalize_cut_geometry_context,
)
from creo_mechdog.mass_properties import normalize_mass_properties
from creo_mechdog.model_queries import inspection_summary
from creo_mechdog.schema import JpegOptions
from creo_mechdog.status_projection import compact_status_response


def cut_receipt(**overrides):
    """A blind 5 mm XZ cut whose frame, axis and endpoints are recomputable."""
    origin = [0.0, 10.0, 0.0]
    receipt = {
        "status": "no_material_removed",
        "operation": "extrude",
        "mode": "cut",
        "sketch": "deck_cut",
        "direction": "negative",
        "direction_sign": -1,
        "sketch_frame": {
            "available": True,
            "source": "sketch_alias",
            "reason": None,
            "origin_mm": origin,
            "normal": [0.0, -1.0, 0.0],
            "u_axis": [1.0, 0.0, 0.0],
            "v_axis": [0.0, 0.0, 1.0],
            "surface_id": 42,
            "section_normal_sign": 1,
        },
        "extrude_depth": {
            "source": "feature_tree",
            "query_code": 0,
            "requested_depth_type": "blind",
            "requested_depth_mm": 5.0,
            "effective_depth_type": "blind",
            "effective_depth_mm": 5.0,
            "defaulted_fields": [],
        },
        "depth_interval_mm": {
            "available": True,
            "source": "feature_tree_and_sketch_alias",
            "reason": None,
            "axis": [0.0, 1.0, 0.0],
            "origin_mm": origin,
            "start_offset_mm": 0.0,
            "end_offset_mm": 5.0,
            "start_point_mm": origin,
            "end_point_mm": [0.0, 15.0, 0.0],
            "effective_depth_type": "blind",
            "effective_depth_mm": 5.0,
            "direction_sign": -1,
        },
        "volume_mm3": {
            "before": 1000.0,
            "after": 1000.0,
            "removed": 0.0,
            "zero_material_threshold": 1e-9,
        },
        "note": "derived from the created feature and the sketch frame",
    }
    receipt.update(overrides)
    return receipt


def mass_reading(**overrides):
    base = {
        "volume_mm3": 6000.0,
        "mass_g": 47.1,
        "density_g_cm3": 7.85,
        "density_source": "request",
        "center_of_mass_mm": [5.0, 10.0, 15.0],
        "material_assigned": True,
        "mass_unit": "kg",
        "hint": None,
        "volume_query_code": 0,
        "mass_query_code": 0,
        "units_query_code": 0,
    }
    base.update(overrides)
    return base


def part_inspection():
    """Two coaxial half-cylinders and two co-circular arcs, as Creo reports them."""
    half = {
        "axis": [0.0, 0.0, 1.0],
        "origin": [0.0, 0.0, 0.0],
        "radius": 5.0,
        "bbox": [[-5.0, -5.0, 0.0], [5.0, 5.0, 10.0]],
    }
    arc = {
        "arc": {
            "origin": [0.0, 0.0, 0.0],
            "v1": [1.0, 0.0, 0.0],
            "v2": [0.0, 1.0, 0.0],
            "radius": 5.0,
        }
    }
    return {
        "model_type": "part",
        "bounding_box": [[-5.0, -5.0, 0.0], [5.0, 5.0, 10.0]],
        "surfaces": [dict(half), dict(half)],
        "edges": [dict(arc), dict(arc)],
    }


class NativeOutcomeTests(unittest.TestCase):
    def test_definite_native_failure_is_not_reported_as_unknown(self):
        manifest = {
            "status": "unknown_outcome",
            "result": {"success": False, "rollback_status": "failed", "toolkit_code": -1},
        }
        rollback_status.ensure_native_outcome(manifest)
        # The protective status stays: the model state is still unverified.
        self.assertEqual(manifest["status"], "unknown_outcome")
        self.assertEqual(manifest["native_outcome"], "failed")
        self.assertEqual(manifest["result"]["native_outcome"], "failed")
        guidance = manifest["recovery_guidance"]
        self.assertIn('creo_reconcile_model(mode="inspect", live=true)', guidance)
        self.assertIn("restore_baseline", guidance)
        self.assertIn("evidence_token", guidance)
        self.assertIn("Do not replay", guidance)

    def test_success_claim_on_a_terminal_job_stays_unknown(self):
        manifest = {
            "status": "unknown_outcome",
            "result": {"success": True, "rollback_status": "failed"},
        }
        rollback_status.ensure_native_outcome(manifest)
        self.assertEqual(manifest["native_outcome"], "unknown")
        self.assertNotIn("recovery_guidance", manifest)

    def test_missing_result_stays_unknown(self):
        manifest = {"status": "unknown_outcome"}
        rollback_status.ensure_native_outcome(manifest)
        self.assertEqual(manifest["native_outcome"], "unknown")
        self.assertNotIn("recovery_guidance", manifest)

    def test_named_failed_stage_is_a_definite_failure(self):
        manifest = {
            "status": "failed",
            "result": {"failed_stage": "SectionRegenerate", "rollback_status": "succeeded"},
        }
        rollback_status.ensure_native_outcome(manifest)
        self.assertEqual(manifest["native_outcome"], "failed")
        # A restored checkpoint needs no reconciliation route.
        self.assertNotIn("recovery_guidance", manifest)

    def test_failed_rollback_on_a_delivered_failure_gets_the_recovery_route(self):
        manifest = {
            "status": "failed",
            "result": {"success": False, "rollback_status": "failed"},
        }
        rollback_status.ensure_native_outcome(manifest)
        self.assertEqual(manifest["native_outcome"], "failed")
        self.assertIn("restore_baseline", manifest["recovery_guidance"])

    def test_non_terminal_job_is_never_annotated(self):
        manifest = {"status": "succeeded", "result": {"success": True}}
        rollback_status.ensure_native_outcome(manifest)
        self.assertNotIn("native_outcome", manifest)
        self.assertNotIn("native_outcome", manifest["result"])


class AdmissionFailureActionTests(unittest.TestCase):
    PLANAR_WALL = (
        "sheetmetal_planar_wall needs a sheetmetal part: the native unattached planar wall only "
        "regenerates in one (ProMdlSubtypeGet=0); create the model from the sheetmetal template"
    )

    def test_planar_wall_on_a_conversion_model_names_the_template(self):
        hinted = reconciliation.admission_failure_message(self.PLANAR_WALL)
        self.assertIn('creo_new_sheetmetal(template="native_planar")', hinted)
        self.assertIn("sheetmetal_wall", hinted)
        self.assertIn("creo_erase_session_models", hinted)
        # The native wording is kept and the action is appended once.
        self.assertTrue(hinted.startswith(self.PLANAR_WALL))
        self.assertEqual(reconciliation.admission_failure_message(hinted), hinted)

    def test_leftover_model_name_names_the_erase_limits(self):
        native = "New model name already exists in the Creo session"
        hinted = reconciliation.admission_failure_message(native)
        self.assertIn("empty model", hinted)
        self.assertIn("creo_erase_session_models", hinted)
        self.assertIn("creo_reconcile_model", hinted)
        self.assertEqual(reconciliation.admission_failure_message(hinted), hinted)

    def test_unrelated_failure_is_untouched(self):
        native = "Extrude cut removes no material"
        self.assertEqual(reconciliation.admission_failure_message(native), native)

    def test_reconciliation_action_is_still_appended_once(self):
        native = "model_reconciliation_required: Saved feature/body count changed"
        hinted = reconciliation.admission_failure_message(native)
        self.assertIn("creo_reconcile_model", hinted)
        self.assertEqual(reconciliation.admission_failure_message(hinted), hinted)


class CutSuggestionTests(unittest.TestCase):
    def test_zero_material_cut_publishes_direction_interval_and_normal(self):
        entry = normalize_cut_geometry_context(cut_receipt())
        suggestions = entry["suggestions"]
        self.assertTrue(any('direction="positive"' in item for item in suggestions))
        self.assertTrue(any("[0.000000, 5.000000] mm" in item for item in suggestions))
        self.assertTrue(any("-1.000000" in item for item in suggestions))
        self.assertIn("no material removed", entry["summary"])
        self.assertIn("negative", entry["summary"])
        self.assertTrue(
            any("earlier cut already removed" in item for item in suggestions),
            suggestions,
        )

    def test_unrecorded_frame_is_named_instead_of_guessed(self):
        receipt = cut_receipt()
        receipt["sketch_frame"] = {
            "available": False,
            "source": "unavailable",
            "reason": "no_alias",
        }
        entry = normalize_cut_geometry_context(receipt)
        self.assertTrue(any("was not recorded" in item for item in entry["suggestions"]))

    def test_missing_receipt_carries_no_suggestions(self):
        entry = normalize_cut_geometry_context(None)
        self.assertEqual(entry["suggestions"], [])
        self.assertIsNone(entry["summary"])

    def test_summary_reaches_the_bounded_failed_operation_block(self):
        result = {
            "failed_operation": {"index": 0, "operation": "extrude"},
            "operations": [{"op": "extrude", "cut_geometry_context": cut_receipt()}],
        }
        annotate_cut_geometry_context(result)
        attach_failed_operation_summary(result)
        self.assertIn("no material removed", result["failed_operation"]["cut_geometry_summary"])

    def test_summary_is_absent_without_a_failing_index(self):
        result = {"failed_operation": {"operation": "extrude"}, "operations": []}
        attach_failed_operation_summary(result)
        self.assertNotIn("cut_geometry_summary", result["failed_operation"])


class MassDiagnosisTests(unittest.TestCase):
    def test_assigned_material_query_failure_is_a_density_read_failure(self):
        result = normalize_mass_properties(
            mass_reading(
                mass_g=None,
                density_g_cm3=None,
                density_source="none",
                mass_unavailable_reason="material_query_failed",
                mass_query_code=-1,
            )
        )
        self.assertEqual(result["diagnosis"], "material_assigned_density_query_failed")
        self.assertIn("density read failure", result["hint"])
        self.assertIn("ProSolidMassPropertyWithDensityGet", result["hint"])

    def test_unassigned_material_is_told_apart_from_a_density_failure(self):
        result = normalize_mass_properties(
            mass_reading(
                mass_g=None,
                density_g_cm3=None,
                density_source="none",
                mass_unavailable_reason="material_query_failed",
                mass_query_code=-1,
                material_assigned=False,
            )
        )
        self.assertEqual(result["diagnosis"], "material_not_assigned")
        self.assertIn("No material is assigned", result["hint"])

    def test_available_mass_carries_no_diagnosis(self):
        result = normalize_mass_properties(mass_reading())
        self.assertIsNone(result["diagnosis"])


class MaterialProjectionTests(unittest.TestCase):
    """Feedback 5.9: the receipt names the material and its reported density."""

    def test_a_part_publishes_the_material_name_and_zero_density(self):
        result = normalize_mass_properties(
            mass_reading(
                mass_g=None,
                density_g_cm3=None,
                density_source="none",
                mass_unavailable_reason="material_density_unavailable",
                mass_query_code=-1,
                material={
                    "name": "PTC_SYSTEM_MTRL_PROPS",
                    "material_code": 0,
                    "density_mass": 0.0,
                    "density_g_cm3": None,
                    "density_query_code": 0,
                    "length_unit": "mm",
                    "mass_unit": "tonne",
                },
            )
        )
        self.assertEqual(result["diagnosis"], "material_density_unavailable")
        self.assertEqual(result["material"]["name"], "PTC_SYSTEM_MTRL_PROPS")
        self.assertEqual(result["material"]["density_mass"], 0.0)
        self.assertIsNone(result["material"]["density_g_cm3"])

    def test_an_assembly_publishes_one_record_per_component(self):
        result = normalize_mass_properties(
            mass_reading(
                model_type="assembly",
                mass_g=None,
                density_g_cm3=None,
                density_source="none",
                mass_unavailable_reason="material_density_unavailable",
                mass_query_code=-1,
                material_assigned=False,
                component_scan={
                    "occurrences": 2,
                    "suppressed": 0,
                    "with_material": 2,
                    "without_material": [],
                    "missing_material": [],
                    "components": [
                        {
                            "occurrence_path": [40],
                            "model_name": "C_9F7888B39AE34921_0",
                            "state": "material",
                            "material": {
                                "material_code": 0,
                                "name": "PTC_SYSTEM_MTRL_PROPS",
                                "density_mass": 0.0,
                                "density_g_cm3": None,
                                "density_query_code": 0,
                                "length_unit": "mm",
                                "mass_unit": "tonne",
                            },
                        }
                    ],
                    "components_truncated": False,
                    "unresolved": [],
                    "truncated": False,
                    "visit_codes": [],
                    "complete": True,
                },
            )
        )
        self.assertEqual(result["with_material"], 2)
        self.assertEqual(len(result["component_materials"]), 1)
        record = result["component_materials"][0]
        self.assertEqual(record["occurrence_path"], [40])
        self.assertEqual(record["material"]["name"], "PTC_SYSTEM_MTRL_PROPS")
        self.assertFalse(result["component_materials_truncated"])
        self.assertNotIn("components", result["component_scan"])

    def test_a_malformed_component_record_is_refused(self):
        with self.assertRaises(ValueError):
            normalize_mass_properties(
                mass_reading(
                    model_type="assembly",
                    component_scan={
                        "occurrences": 1,
                        "suppressed": 0,
                        "without_material": [],
                        "unresolved": [],
                        "truncated": False,
                        "visit_codes": [],
                        "complete": True,
                        "components": [{"occurrence_path": [40], "state": "unknown"}],
                    },
                )
            )

    def test_a_zero_density_hint_names_the_placeholder_material(self):
        result = normalize_mass_properties(
            mass_reading(
                mass_g=None,
                density_g_cm3=None,
                density_source="none",
                mass_unavailable_reason="material_density_unavailable",
                mass_query_code=-1,
                hint="The assigned material 'PTC_SYSTEM_MTRL_PROPS' reports zero density",
            )
        )
        self.assertIn("PTC_SYSTEM_MTRL_PROPS", result["hint"])


class TopologyNormalizationTests(unittest.TestCase):
    def test_rules_are_published_next_to_the_merged_counts(self):
        summary = inspection_summary(part_inspection())
        self.assertEqual(summary["merged_counts"]["surfaces"], 1)
        normalization = summary["topology_normalization"]
        self.assertEqual(normalization["applies_to"], "merged_counts")
        self.assertEqual(normalization["native_counts_key"], "counts")
        self.assertFalse(normalization["seam_edges_filtered"])
        self.assertFalse(normalization["vertices_normalized"])
        self.assertTrue(any("seam edges" in rule for rule in normalization["rules"]))
        self.assertIn("not proven", normalization["limitation"])

    def test_assembly_summary_has_no_part_normalization(self):
        state = part_inspection()
        state["model_type"] = "assembly"
        summary = inspection_summary(state)
        self.assertNotIn("topology_normalization", summary)


class ExportViewAliasTests(unittest.TestCase):
    def test_iso_alias_normalizes_to_the_canonical_view(self):
        self.assertEqual(JpegOptions(view="iso").view, "isometric")
        self.assertEqual(JpegOptions(view=" ISO ").view, "isometric")
        self.assertEqual(JpegOptions(view="isometric").view, "isometric")
        self.assertEqual(JpegOptions().view, "isometric")

    def test_unknown_view_is_still_refused(self):
        with self.assertRaises(ValidationError):
            JpegOptions(view="sideways")


class StartupOwnerClassificationTests(unittest.TestCase):
    def test_own_coordinator_and_own_channel_owner_are_this_connection(self):
        own = classify_startup_owner(
            {
                "own_pid": 4242,
                "own_coordinator_running": True,
                "shared_state": {"state": "building_worker", "coordinator_pid": 4242},
                "shared_coordinator_pid_alive": True,
            }
        )
        self.assertEqual(own["classification"], "this_connection")
        self.assertEqual(own["basis"], "shared_startup_state")

        held = classify_startup_owner(
            {
                "own_pid": 4242,
                "own_coordinator_running": False,
                "channel_owner": {"pid": 4242, "operation": "startup_build"},
                "channel_owner_pid_alive": True,
            }
        )
        self.assertEqual(held["classification"], "this_connection")
        self.assertEqual(held["basis"], "toolkit_owner_file")

    def test_another_live_client_is_named_instead_of_looking_hung(self):
        other = classify_startup_owner(
            {
                "own_pid": 4242,
                "own_coordinator_running": True,
                "channel_owner": {"pid": 5150, "operation": "startup_build"},
                "channel_owner_pid_alive": True,
            }
        )
        self.assertEqual(other["classification"], "other_client")
        self.assertEqual(other["channel_owner"]["pid"], 5150)
        self.assertIn("waiting for it rather than hung", other["interpretation"])

    def test_dead_and_unattributable_owners_are_leftovers(self):
        dead = classify_startup_owner(
            {
                "own_pid": 4242,
                "own_coordinator_running": False,
                "shared_state": {"state": "building_worker", "coordinator_pid": 5150},
                "shared_coordinator_pid_alive": False,
            }
        )
        self.assertEqual(dead["classification"], "stale_owner")

        legacy = classify_startup_owner(
            {
                "own_pid": 4242,
                "own_coordinator_running": False,
                "shared_state": {"state": "building_worker"},
            }
        )
        self.assertEqual(legacy["classification"], "stale_owner")
        self.assertEqual(legacy["basis"], "shared_startup_state")

    def test_unknown_liveness_and_no_owner_stay_explicit(self):
        unknown = classify_startup_owner(
            {
                "own_pid": 4242,
                "own_coordinator_running": False,
                "channel_owner": {"pid": 5150},
                "channel_owner_pid_alive": None,
            }
        )
        self.assertEqual(unknown["classification"], "unknown")
        none = classify_startup_owner({"own_pid": 4242, "own_coordinator_running": False})
        self.assertEqual(none["classification"], "none")

    def test_compact_status_keeps_the_owner_block(self):
        compact = compact_status_response(
            {
                "state": "building_worker",
                "coordinator_running": True,
                "startup_owner": {"classification": "other_client", "basis": "toolkit_owner_file"},
            },
            tool_name="creo_startup_status",
        )
        self.assertEqual(compact["startup_owner"]["classification"], "other_client")


if __name__ == "__main__":
    unittest.main()
