"""Regression tests for BUG-276 (check_interference compact/poll & standalone tool) and FEAT-154."""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

from creo_mechdog import compact_sections, generic_bridge, job_projection, operation_results, server
from creo_mechdog.server_parts import registry, tools_assembly, tools_attributes


class TestCheckInterferenceProjectionAndTool(unittest.TestCase):
    def test_compact_operation_preserves_exact_interference_verdict(self) -> None:
        raw = {
            "op": "check_interference",
            "index": 2,
            "label": "",
            "succeeded": True,
            "execution_status": "succeeded",
            "effect_status": "committed",
            "method": "pro_fit_exact",
            "exact_check_available": True,
            "pro_fit_code": 0,
            "has_interference": False,
            "interference_count": 0,
            "total_interference_volume_mm3": 0.0,
            "interferences": [],
        }
        compact = job_projection.compact_operation(raw)
        self.assertEqual(compact["method"], "pro_fit_exact")
        self.assertIs(compact["exact_check_available"], True)
        self.assertEqual(compact["pro_fit_code"], 0)
        self.assertIs(compact["has_interference"], False)
        self.assertEqual(compact["interference_count"], 0)
        self.assertEqual(compact["total_interference_volume_mm3"], 0.0)
        self.assertEqual(compact["interferences"], [])

    def test_compact_operation_preserves_aabb_proxy_warning_without_false_positive(self) -> None:
        raw = {
            "op": "check_interference",
            "index": 0,
            "label": "",
            "succeeded": True,
            "execution_status": "succeeded",
            "effect_status": "committed",
            "method": "aabb_proxy_only",
            "exact_check_available": False,
            "pro_fit_code": -1,
            "has_interference": None,
            "interference_count": None,
            "total_interference_volume_mm3": None,
            "interferences": [],
            "aabb_overlap_detected": True,
            "aabb_overlap_count": 1,
            "aabb_overlaps": [{"volume_mm3": 16212301.27}],
            "warning": "ProFitGlobalinterferenceCompute failed (code=-1); AABB overlap is a coarse proxy.",
        }
        compact = job_projection.compact_operation(raw)
        self.assertEqual(compact["method"], "aabb_proxy_only")
        self.assertIs(compact["exact_check_available"], False)
        self.assertIsNone(compact["has_interference"])
        self.assertIs(compact["aabb_overlap_detected"], True)
        self.assertEqual(compact["aabb_overlap_count"], 1)
        self.assertIn("coarse proxy", compact["warning"])

    def test_budget_trim_protects_interference_scalar_verdict(self) -> None:
        summary = {
            "job_id": "test-job",
            "status": "succeeded",
            "result": {
                "success": True,
                "operations": [
                    {
                        "op": "check_interference",
                        "index": 0,
                        "label": "",
                        "succeeded": True,
                        "execution_status": "succeeded",
                        "effect_status": "committed",
                        "method": "pro_fit_exact",
                        "exact_check_available": True,
                        "pro_fit_code": 0,
                        "has_interference": True,
                        "interference_count": 1,
                        "total_interference_volume_mm3": 4000.0,
                        "interferences": [{"blob": "x" * 2000}],
                    }
                ],
            },
        }
        trimmed = operation_results.enforce_compact_budget(summary, budget=600)
        op = trimmed["result"]["operations"][0]
        self.assertEqual(op["method"], "pro_fit_exact")
        self.assertIs(op["has_interference"], True)
        self.assertEqual(op["interference_count"], 1)
        self.assertEqual(op["total_interference_volume_mm3"], 4000.0)
        self.assertTrue(op.get("detail_truncated"))

    def test_check_interference_is_inspection_only_and_registered_readonly(self) -> None:
        self.assertIn("check_interference", generic_bridge.INSPECTION_ONLY_OPERATIONS)
        registered = {fn.__name__: ann for fn, ann in registry.TOOLS}
        self.assertIn("creo_check_interference", registered)
        self.assertTrue(registered["creo_check_interference"].read_only_hint)

    def test_creo_check_interference_rejects_non_assembly(self) -> None:
        with patch.object(generic_bridge, "model_info", return_value={"model_type": "part"}):
            with self.assertRaisesRegex(ValueError, "Assembly model required"):
                generic_bridge.check_interference("0" * 32)

    def test_creo_check_interference_delegates_to_bridge(self) -> None:
        expected = {
            "job_id": "j1",
            "model_id": "a" * 32,
            "revision": 1,
            "readonly": True,
            "method": "pro_fit_exact",
            "has_interference": False,
            "interference_count": 0,
        }
        with patch.object(server.general, "check_interference", return_value=expected) as mock_fn:
            result = asyncio.run(tools_assembly.creo_check_interference("a" * 32, True))
        self.assertEqual(result, expected)
        mock_fn.assert_called_once_with("a" * 32, True)

    def test_material_fast_path_key_and_batch_tip(self) -> None:
        self.assertIn("material_fast_path", compact_sections.RESULT_KEYS)
        self.assertIn("material_fast_path", compact_sections.PROTECTED_RESULT_KEYS)
        self.assertIn("creo_execute_plan", tools_attributes.creo_set_material.__doc__ or "")


if __name__ == "__main__":
    unittest.main()
