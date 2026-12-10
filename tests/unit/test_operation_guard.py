"""Unit tests for C++ operation_guard error normalization and pre-flight protection."""

from __future__ import annotations

import unittest

from creo_mechdog.generic_bridge import failed_model_status
from creo_mechdog.results.annotations import annotate_native_result
from creo_mechdog.results.errors import (
    PREFLIGHT_GUARD_ERROR_CODES,
    is_preflight_guard_rejection,
    normalize_guard_receipt,
)


class OperationGuardTests(unittest.TestCase):
    def test_preflight_sketch_active_keeps_model_ready(self) -> None:
        raw = {
            "success": False,
            "error_code": "ERR_SKETCH_ACTIVE",
            "message": "Creo is currently in suspended Sketcher mode",
            "guard": {
                "error_code": "ERR_SKETCH_ACTIVE",
                "pre_flight_rejection": True,
                "mutation_started": False,
                "lock_acquired": True,
                "abandoned_lock_recovered": False,
                "creo_mode": 0,
                "creo_mode_name": "sketcher",
                "mode_query_code": 0,
                "has_active_model": True,
                "active_model": "bracket",
                "active_model_type": 2,
            },
        }
        annotated = annotate_native_result(raw, readonly=False, inputs=[{"op": "extrude"}])
        self.assertTrue(annotated.get("model_unchanged"))
        self.assertTrue(is_preflight_guard_rejection(annotated))
        self.assertEqual(annotated["guard"]["creo_mode_name"], "sketcher")

        model = {"part_file": "D:/models/bracket.prt.1", "revision": 3}
        status = failed_model_status({"readonly": False}, annotated, model)
        self.assertEqual(status, "ready")

    def test_post_mutation_guard_failure_does_not_claim_preflight(self) -> None:
        raw = {
            "success": False,
            "error_code": "ERR_MODEL_HANDLE_INVALID",
            "guard": {
                "error_code": "ERR_MODEL_HANDLE_INVALID",
                "pre_flight_rejection": True,  # must be overridden because mutation_started=True
                "mutation_started": True,
                "lock_acquired": True,
            },
        }
        normalized = normalize_guard_receipt(raw["guard"])
        self.assertIsNotNone(normalized)
        assert normalized is not None
        self.assertFalse(normalized["pre_flight_rejection"])
        self.assertTrue(normalized["mutation_started"])

        annotated = annotate_native_result(raw, readonly=False, inputs=[{"op": "extrude"}])
        self.assertNotIn("model_unchanged", annotated)
        self.assertFalse(is_preflight_guard_rejection(annotated))
        model = {"part_file": "D:/models/bracket.prt.1", "revision": 3}
        self.assertEqual(failed_model_status({"readonly": False}, annotated, model), "failed")

    def test_execution_locked_is_preflight(self) -> None:
        self.assertIn("ERR_EXECUTION_LOCKED", PREFLIGHT_GUARD_ERROR_CODES)
        raw = {
            "success": False,
            "error_code": "ERR_EXECUTION_LOCKED",
            "guard": {
                "error_code": "ERR_EXECUTION_LOCKED",
                "pre_flight_rejection": True,
                "mutation_started": False,
                "lock_acquired": False,
            },
        }
        annotated = annotate_native_result(raw, readonly=False, inputs=[])
        self.assertTrue(is_preflight_guard_rejection(annotated))
        self.assertTrue(annotated["model_unchanged"])

    def test_legacy_result_without_guard_stays_untouched(self) -> None:
        raw = {"success": True, "toolkit_code": 0}
        annotated = annotate_native_result(raw, readonly=True, inputs=[])
        self.assertNotIn("guard", annotated)
        self.assertFalse(is_preflight_guard_rejection(annotated))


if __name__ == "__main__":
    unittest.main()
