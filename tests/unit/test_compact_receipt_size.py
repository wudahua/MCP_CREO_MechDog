"""DEV-149 (R-T07): compact receipt slimming on clean succeeded jobs."""

from __future__ import annotations

import copy
import json
import unittest

from creo_mechdog import bridge, inline_wait


def _json_bytes(payload: dict) -> int:
    return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def _make_sketch_op(index: int, label: str, *, bspline: bool = False) -> dict:
    op = {
        "op": "sketch",
        "index": index,
        "label": label,
        "succeeded": True,
        "execution_status": "succeeded",
        "effect_status": "committed",
        "feature_id": 40 + index,
        "surface_id": 6,
        "origin": [0.0, 0.0, float(index)],
        "normal": [0.0, 0.0, 1.0],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, 1.0, 0.0],
        "arc_cocircular": {
            "bound_mm": 0.001,
            "applied": False,
            "max_move_mm": 0.0,
            "cluster_count": 0,
            "applicable_clusters": 0,
        },
        "profile": {
            "source": "input",
            "method": "analytic-input",
            "analysis": "complete",
            "arc_geometry": [],
            "entity_count": 5504 if bspline else 1,
            "input_entity_count": 1,
            "sampled_segment_count": 5504 if bspline else 1,
            "contour_count": 1,
            "closed_contour_count": 1,
            "open_contour_count": 0,
            "material_area_mm2": 1322.11,
            "material_area_basis": "closed_region",
            "area_status": "complete",
            "area_unavailable_reason": None,
            "unsupported_entities": [],
            "categories": {
                "open": 0,
                "branched": 0,
                "self_intersecting": 0,
                "intersecting": 0,
                "tangent": 0,
                "zero_area": 0,
                "near_tolerance": 0,
                "unsupported": 0,
            },
            "closure_tolerance_mm": 0.0001,
            "max_endpoint_gap_mm": 0.0,
            "near_tolerance_pairs": {"total": 0, "truncated": False, "sample": []},
            "weldability": {
                "available": True,
                "weldable": True,
                "max_endpoint_gap_mm": 0.0,
                "weld_tolerance_mm": 1e-9,
                "tolerance_source": "measured_constant",
                "guarantee_scope": "endpoint_risk_flag",
                "exceeding_pairs": {"total": 0, "truncated": False, "sample": []},
                "note": "max endpoint gap 0 mm is within the 1e-09 mm weld tolerance",
                "kernel_snap_risk": False,
            },
        },
        "native_section": {
            "available": True,
            "b_spline_entities": 1 if bspline else 0,
            "branched_points": 0,
            "closed_contours": 1,
            "construction_entities": 0,
            "contours": 1,
            "curves": 1 if bspline else 0,
            "entities": 1,
            "max_cluster_spread_mm": 0.0,
            "max_endpoint_gap_mm": 0.0,
            "open_end_samples": [],
            "open_end_samples_truncated": False,
            "open_ends": 0,
            "reference_entities": 2,
            "solved_section_area_mm2": 1322.11,
            "standalone_curves": 0,
            "tolerance_mm": 1e-6,
            "tolerance_scope": "diagnostic_endpoint_clustering",
            "unsupported_entities": 0,
        },
        "geometry_deviation": {
            "available": True,
            "max_deviation_mm": 0.0,
            "warning_threshold_mm": 0.0005,
            "exceeds_warning": False,
            "enforced": True,
            "tolerance_source": "input_precision",
            "stages": {
                "complete_feature": {"available": True, "max_deviation_mm": 0.0, "total": 1},
                "section_regenerate": {"available": True, "max_deviation_mm": 0.0, "total": 1},
                "python_profile_check": {"available": True, "max_deviation_mm": 0.0, "total": 1},
            },
        },
        "sketch_shifted": {
            "detected": False,
            "rigid": None,
            "translation_mm": None,
            "max_point_mm": 0.0,
            "point_count": 83,
            "total": 83,
            "sample": [],
            "truncated": False,
            "tolerance_source": "input_precision",
            "accepted_by_request": False,
            "accepted_rigid": False,
        },
        "solver": {
            "requested": "auto",
            "used": "coordinates",
            "selection_reason": "unconstrained_coordinate_profile",
            "stages": {"initial_solve": -1, "autodimension": 0, "section_regenerate": 0},
            "completed": True,
            "recovered": True,
        },
        "section_references": {
            "anchor_count": 2,
            "entity_count": 1,
            "helper_anchor_created": False,
            "helper_orientation_created": False,
            "origin_pin_available": True,
            "origin_pin_u": True,
            "origin_pin_v": True,
            "reference_incomplete": False,
        },
        "section_area_agreement": {
            "analytic_mm2": 1322.11,
            "kernel_mm2": 1322.11,
            "delta_mm2": 0.0,
            "delta_pct": 0.0,
            "threshold_pct": 0.5,
            "status": "ok",
        },
    }
    if bspline:
        op["b_spline_cut_risk"] = {
            "risk": "creo_bspline_cut_zero_or_undercut",
            "b_spline_entities": 1,
            "closed_contours": 1,
            "advisory": True,
            "advice": (
                "Closed sketch contains B-spline entities. Creo can report zero removal "
                "or silent under-cut when extrude mode='cut' consumes a closed B-spline "
                "section; verify cut_volume_check and solved_section_area_mm2 after cutting."
            ),
        }
        op["bspline_fairness"] = [
            {
                "entity": "rim",
                "max_control_polygon_excursion_mm": 0.04,
                "bbox_overshoot_mm": 0.04,
                "curve_overshoot_mm": 0.000588,
                "reference_span_mm": 62.3,
                "sign_changes": 0,
                "overshoot_warning": False,
            }
        ]
    return op


def _make_manifest(step_count: int) -> dict:
    ops = [_make_sketch_op(i, f"sk_{i}", bspline=(i < 2)) for i in range(step_count)]
    datum_opts = [
        {
            "get_code": 0,
            "hidden": True,
            "hide_code": 0,
            "name": f"OPT_{i}",
            "previous_value": "NO",
            "restore_code": 0,
            "restored": True,
        }
        for i in range(13)
    ]
    return {
        "job_id": "a" * 32,
        "kind": "generic",
        "model_id": "b" * 32,
        "status": "succeeded",
        "stage": "verified",
        "revision": 3,
        "readonly": False,
        "created_at": "2026-12-29T00:00:00+00:00",
        "finished_at": "2026-12-29T00:00:10+00:00",
        "message": "ok",
        "blocking_dialogs": {"status": "none", "blocking": False, "dialogs": []},
        "operations": [{"op": "sketch", "label": f"sk_{i}"} for i in range(step_count)],
        "result": {
            "success": True,
            "code": 0,
            "toolkit_code": 0,
            "part_file": r"D:\models\sample.prt",
            "saved_file_reloaded_and_verified": True,
            "verify_mode": "final_reload",
            "post_reload_window": {"active": True, "window_id": 1},
            "verify_stages": [
                {"name": f"stage_{i}", "elapsed_ms": 100, "since_start_ms": i * 100}
                for i in range(15)
            ],
            "step_verifications": [
                {
                    "label": f"sk_{i}",
                    "mode": "final_reload",
                    "operation_index": i,
                    "regenerated": True,
                    "reloaded": False,
                    "volume_mm3": 0.0,
                }
                for i in range(step_count)
            ],
            "preview": {
                "status": "written",
                "path": r"D:\jobs\a\output\preview.jpg",
                "bytes": 10473,
                "file_verified": True,
                "source": "native",
                "codes": {"display": 0, "raster": 0},
                "failed_step": None,
                "failed_code": 0,
                "file_check": {"stage": "after_raster", "exists": True, "size": 10473},
                "datum_display": {
                    "model_type": "part",
                    "applicable": True,
                    "attempted": True,
                    "hide_status": "hidden",
                    "restore_status": "restored",
                    "options": datum_opts,
                    "config_file_written": False,
                },
            },
            "inspection_summary": {
                "inspection_available": True,
                "healthy": True,
                "has_solid": True,
                "units": "mm",
                "counts": {"features": step_count, "surfaces": 6, "edges": 12, "bodies": 2},
                "body_counts": {"bodies": 2, "with_material": 1, "without_material": 1},
                "single_material_solid": True,
                "single_material_solid_reason": "single_material_body_single_connected_lump",
                "topology_normalization": {
                    "applies_to": "merged_counts",
                    "rules": ["rule 1", "rule 2", "rule 3"],
                    "limitation": "logical grouping explanation boilerplate" * 6,
                },
                "counts_convention": "Creo reports full cylindrical faces as 2 half-cylinders." * 3,
                "envelope_basis_note": "native_outline_mm is Creo's kernel regeneration outline."
                * 4,
                "round_chamfer_inventory": {
                    "source": "inspection_features",
                    "feature_count": 0,
                    "returned_count": 0,
                    "items": [],
                },
            },
            "operations": ops,
        },
    }


class CompactReceiptSizeTests(unittest.TestCase):
    def test_clean_success_compact_shrinks_over_30_percent_and_preserves_diagnostics(self) -> None:
        for steps in (8, 12):
            manifest = _make_manifest(steps)
            full_size = _json_bytes(manifest)
            unslimmed = copy.deepcopy(manifest)
            unslimmed["status"] = "succeeded"
            # Explicit selection of all verbose blocks provides the unslimmed compact baseline.
            explicit = bridge.compact_job(
                unslimmed,
                sections=[
                    "verify_stages",
                    "step_verifications",
                    "preview",
                    "inspection_summary",
                    "operations",
                ],
            )
            compact = bridge.compact_job(manifest)
            merged = inline_wait._merge_terminal_receipt(
                {"job_id": manifest["job_id"], "status": "queued"},
                compact,
                1200,
                detail="compact",
            )
            summary = bridge.summary_job(manifest)

            explicit_size = _json_bytes(explicit)
            compact_size = _json_bytes(compact)
            merged_size = _json_bytes(merged)
            summary_size = _json_bytes(summary)

            self.assertLess(summary_size, compact_size)
            self.assertLess(compact_size, full_size)
            self.assertLessEqual(compact_size, explicit_size * 0.70, f"steps={steps}")
            self.assertLessEqual(merged_size, explicit_size * 0.70, f"steps={steps}")

            # Essential diagnostics and detail-fetch path stay intact.
            self.assertEqual(compact["job_id"], manifest["job_id"])
            self.assertEqual(compact["model_id"], manifest["model_id"])
            self.assertEqual(compact["revision"], 3)
            self.assertEqual(compact["blocking_dialogs"]["status"], "none")
            self.assertTrue(compact["full_result_available"])
            self.assertTrue(compact["full_detail_hint"])
            res = compact["result"]
            self.assertTrue(res["saved_file_reloaded_and_verified"])
            self.assertEqual(res["verify_mode"], "final_reload")
            self.assertEqual(res["post_reload_window"]["window_id"], 1)
            self.assertTrue(res["verify_stages_omitted"])
            self.assertEqual(res["verify_stages_count"], 15)
            self.assertTrue(res["step_verifications_omitted"])
            self.assertEqual(res["step_verifications_count"], steps)
            self.assertEqual(res["preview"]["datum_display"]["option_count"], 13)
            self.assertNotIn("options", res["preview"]["datum_display"])
            insp = res["inspection_summary"]
            self.assertTrue(insp["single_material_solid"])
            self.assertEqual(
                insp["single_material_solid_reason"],
                "single_material_body_single_connected_lump",
            )
            self.assertIn("counts", insp)
            self.assertIn("body_counts", insp)

    def test_explicit_sections_keep_full_selected_blocks(self) -> None:
        manifest = _make_manifest(4)
        compact = bridge.compact_job(
            manifest,
            sections=["verify_stages", "step_verifications", "preview", "inspection_summary"],
        )
        res = compact["result"]
        self.assertIn("verify_stages", res)
        self.assertIn("step_verifications", res)
        self.assertIn("options", res["preview"]["datum_display"])
        self.assertIn("topology_normalization", res["inspection_summary"])

    def test_warning_failure_and_degraded_receipts_are_not_slimmed(self) -> None:
        # Top-level warning
        warn_m = _make_manifest(3)
        warn_m["warnings"] = ["sketch drift warning"]
        warn_c = bridge.compact_job(warn_m)
        self.assertIn("verify_stages", warn_c["result"])
        self.assertIn("step_verifications", warn_c["result"])

        # Inspection warning
        iwarn_m = _make_manifest(3)
        iwarn_m["result"]["inspection_warnings"] = ["open surface edge"]
        iwarn_c = bridge.compact_job(iwarn_m)
        self.assertIn("verify_stages", iwarn_c["result"])

        # Operation-level warning / exceeds_warning
        owarn_m = _make_manifest(3)
        owarn_m["result"]["operations"][0]["geometry_deviation"]["exceeds_warning"] = True
        owarn_m["result"]["operations"][0]["sketch_warnings"] = ["endpoint snapped"]
        owarn_c = bridge.compact_job(owarn_m)
        self.assertIn("verify_stages", owarn_c["result"])
        self.assertIn("stages", owarn_c["result"]["operations"][0]["geometry_deviation"])

        # Partial failure / degraded op
        deg_m = _make_manifest(3)
        deg_m["result"]["operations"][1]["degraded"] = True
        deg_c = bridge.compact_job(deg_m)
        self.assertIn("verify_stages", deg_c["result"])

        # Failed job
        fail_m = _make_manifest(3)
        fail_m["status"] = "failed"
        fail_m["result"]["success"] = False
        fail_m["result"]["operations"][2]["succeeded"] = False
        fail_m["result"]["operations"][2]["execution_status"] = "failed"
        fail_c = bridge.compact_job(fail_m)
        self.assertIn("verify_stages", fail_c["result"])

    def test_running_and_busy_states_are_untouched(self) -> None:
        running = {
            "job_id": "c" * 32,
            "kind": "generic",
            "status": "running",
            "stage": "executing_feature_plan",
            "blocking_dialogs": {"status": "blocking", "blocking": True},
        }
        compact_running = bridge.compact_job(running)
        self.assertEqual(compact_running["status"], "running")
        self.assertTrue(compact_running["blocking_dialogs"]["blocking"])

        busy = {"job_id": "d" * 32, "kind": "generic", "status": "busy", "busy": True}
        compact_busy = bridge.compact_job(busy)
        self.assertEqual(compact_busy["status"], "busy")
        self.assertTrue(compact_busy["busy"])


if __name__ == "__main__":
    unittest.main()
