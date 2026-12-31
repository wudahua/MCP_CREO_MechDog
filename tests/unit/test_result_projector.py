"""Offline invariants for the unified declarative ResultProjector (P1 convergence)."""

from __future__ import annotations

import copy
import json
import unittest

from creo_mechdog import operation_results
from creo_mechdog.capabilities import REGISTERED_OPERATIONS
from creo_mechdog.model_queries import RESPONSE_BUDGET, serialized_size
from creo_mechdog.results import field_tiers, limits, status
from creo_mechdog.results.field_tiers import FIELD_RULES, FieldRule, effective_tier
from creo_mechdog.results.projector import (
    DEFAULT_PROJECTOR,
    TRUNCATION_WARNING,
    BudgetLadderStage,
    NestedBlockRule,
    ResultProjector,
    TruncationPolicy,
    build_nested_rules,
    keys_for_groups,
)
from tests.unit.golden_support import REPO_ROOT

_BLOAT = "b" * 40_000


def _operation_record(op: str, *, index: int = 0, failed: bool = False) -> dict:
    return {
        "op": op,
        "index": index,
        "label": f"op_{index:03d}",
        "succeeded": not failed,
        "execution_status": "failed" if failed else "succeeded",
        "effect_status": "rolled_back" if failed else "committed",
        "unchanged": False,
        "message": "blocked" if failed else "ok",
    }


class ProjectorWiringTests(unittest.TestCase):
    def test_legacy_entry_points_delegate_to_the_default_projector(self) -> None:
        record = _operation_record("extrude")
        record["material_delta_mm3"] = 12.5
        record["extrude_depth"] = {"depth_mm": 10.0}
        record["metadata"] = {"trace": "x" * 100}
        failed = dict(record, execution_status="failed", succeeded=False)

        self.assertEqual(
            status._status_core(copy.deepcopy(record), failed=False),
            DEFAULT_PROJECTOR.status_core(copy.deepcopy(record), failed=False),
        )
        self.assertEqual(
            status._drop_verbose(copy.deepcopy(failed), failed=True),
            DEFAULT_PROJECTOR.drop_verbose(copy.deepcopy(failed), failed=True),
        )
        self.assertIs(operation_results.enforce_compact_budget, status.enforce_compact_budget)
        self.assertIs(status._TRUNCATION_WARNING, TRUNCATION_WARNING)
        self.assertIs(field_tiers.effective_tier, effective_tier)

    def test_protected_whitelists_match_the_legacy_key_sets(self) -> None:
        self.assertEqual(
            DEFAULT_PROJECTOR.protected_operation_keys, limits.PROTECTED_OPERATION_KEYS
        )
        self.assertEqual(DEFAULT_PROJECTOR.outcome_operation_keys, limits.OUTCOME_OPERATION_KEYS)
        self.assertEqual(DEFAULT_PROJECTOR.failed_evidence_keys, limits.FAILED_EVIDENCE_KEYS)
        self.assertEqual(
            keys_for_groups(FIELD_RULES, "surface_group", strip_prefix="group."),
            limits.SURFACE_GROUP_OUTCOME_KEYS,
        )
        self.assertEqual(
            DEFAULT_PROJECTOR.protected_keys,
            tuple(
                dict.fromkeys(
                    (
                        *limits.PROTECTED_OPERATION_KEYS,
                        *limits.OUTCOME_OPERATION_KEYS,
                        *limits.FAILED_EVIDENCE_KEYS,
                    )
                )
            ),
        )
        self.assertEqual(
            [rule.field for rule in build_nested_rules()],
            [
                "precheck",
                "craft_precheck",
                "edge_filter_matches",
                "constraint_placement",
                "group",
                "profile",
                "native_section",
                "geometry_deviation",
                "geometry_deviation",
            ],
        )

    def test_tier_resolution_matches_the_legacy_registry_for_every_rule(self) -> None:
        top_level = [rule.path for rule in FIELD_RULES if "." not in rule.path]
        ops = ("extrude", "sketch", "surface_loft", "round", "chamfer", "surface_group_measure")
        for key in top_level:
            for op in ops:
                for failed in (False, True):
                    with self.subTest(key=key, op=op, failed=failed):
                        self.assertEqual(
                            DEFAULT_PROJECTOR.tier_of(key, op=op, failed=failed),
                            effective_tier(key, op=op, failed=failed),
                        )

    def test_unknown_fields_default_to_verbose_and_trim_before_diagnostics(self) -> None:
        key = "future_unknown_native_blob"
        self.assertNotIn(key, field_tiers.registered_operation_keys())
        for op in ("extrude", "surface_loft", "sketch"):
            for failed in (False, True):
                self.assertEqual(DEFAULT_PROJECTOR.tier_of(key, op=op, failed=failed), "verbose")

        record = _operation_record("extrude")
        record[key] = _BLOAT
        record["extrude_depth"] = {"depth_mm": 20.0}
        summary = {"result": {"success": True, "operations": [record]}}
        self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)

        out = DEFAULT_PROJECTOR.enforce_budget(summary)
        self.assertLessEqual(serialized_size(out), RESPONSE_BUDGET)
        kept = out["result"]["operations"][0]
        self.assertNotIn(key, kept)
        self.assertEqual(kept["extrude_depth"], {"depth_mm": 20.0})
        self.assertEqual(kept["truncated_tiers"], ["verbose"])
        self.assertIn(key, kept["truncated_fields"])
        self.assertTrue(kept["detail_truncated"])
        self.assertEqual(kept["truncation_warning"], TRUNCATION_WARNING)

    def test_projector_is_composable_with_custom_rules_rungs_and_policy(self) -> None:
        custom_rules = (
            *FIELD_RULES,
            FieldRule(path="future_blob", tier="diagnostic", source_ref="TEST"),
            FieldRule(path="custom_block", tier="diagnostic", source_ref="TEST"),
        )
        projector = ResultProjector(
            field_rules=custom_rules,
            nested_rules=(
                NestedBlockRule(
                    "custom_block",
                    lambda value, _op: (
                        {"kept": value.get("kept")} if isinstance(value, dict) else value
                    ),
                ),
            ),
            policy=TruncationPolicy(truncation_warning="custom warning"),
        )
        self.assertEqual(projector.tier_of("future_blob"), "diagnostic")
        self.assertEqual(DEFAULT_PROJECTOR.tier_of("future_blob"), "verbose")

        record = _operation_record("extrude")
        record["custom_block"] = {"kept": 7, "dropped": "x" * 100}
        projected, dropped = projector.drop_verbose(record, failed=False)
        self.assertEqual(projected["custom_block"], {"kept": 7})
        self.assertEqual(dropped, ["custom_block"])
        self.assertEqual(projected["truncation_warning"], "custom warning")

        single_rung = ResultProjector(
            ladder=(
                BudgetLadderStage(
                    name="diagnostic",
                    keep_tiers=("essential",),
                    mark_tier="diagnostic",
                    always_mark=True,
                ),
            )
        )
        heavy = _operation_record("extrude")
        heavy["solver"] = _BLOAT
        summary = {"result": {"success": True, "operations": [heavy]}}
        out = single_rung.enforce_budget(summary)
        self.assertLessEqual(serialized_size(out), RESPONSE_BUDGET)
        kept = out["result"]["operations"][0]
        self.assertNotIn("solver", kept)
        self.assertEqual(kept["truncated_tiers"], ["diagnostic"])
        self.assertNotIn("result_budget", out["result"])

    def test_protected_group_wins_even_if_a_rule_mislabels_the_tier(self) -> None:
        projector = ResultProjector(
            field_rules=(
                *FIELD_RULES,
                FieldRule(
                    path="custom_metric",
                    tier="verbose",
                    source_ref="TEST",
                    groups=("outcome_operation",),
                ),
            )
        )
        self.assertIn("custom_metric", projector.protected_keys)
        record = _operation_record("extrude")
        record["custom_metric"] = 42
        core = projector.status_core(record, failed=False)
        self.assertEqual(core["custom_metric"], 42)
        self.assertTrue(core["detail_truncated"])


class FullOperationProjectionInvariantTests(unittest.TestCase):
    """Every registered operation keeps its protected evidence inside 32 KiB."""

    def _assert_projection(
        self,
        op: str,
        record: dict,
        expected: dict,
        *,
        failed: bool,
    ) -> None:
        summary = {"result": {"success": not failed, "message": "ok", "operations": [record]}}
        if failed:
            summary["result"]["failed_operation_index"] = 0
        self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)
        out = DEFAULT_PROJECTOR.enforce_budget(summary)
        self.assertLessEqual(serialized_size(out), RESPONSE_BUDGET)
        kept = out["result"]["operations"][0]
        for key, value in expected.items():
            with self.subTest(op=op, key=key, failed=failed):
                self.assertIn(key, kept)
                self.assertEqual(kept[key], value)
        self.assertTrue(kept["detail_truncated"])
        self.assertEqual(kept["truncated_tiers"], ["verbose", "diagnostic"])
        self.assertNotIn("metadata", kept)
        self.assertNotIn("solver", kept)
        self.assertNotIn("future_unknown_blob", kept)
        self.assertNotIn("result_budget", out["result"])

    def test_all_ops_success_projection_keeps_protected_and_outcome_fields(self) -> None:
        expected_keys = (
            *DEFAULT_PROJECTOR.protected_operation_keys,
            *DEFAULT_PROJECTOR.outcome_operation_keys,
        )
        for op in REGISTERED_OPERATIONS:
            with self.subTest(op=op):
                record = _operation_record(op)
                expected = {
                    key: (record[key] if key in record else f"sentinel_{key}")
                    for key in expected_keys
                }
                record.update(expected)
                record["metadata"] = "m" * 40_000
                record["solver"] = "s" * 40_000
                record["future_unknown_blob"] = "u" * 40_000
                self._assert_projection(op, record, expected, failed=False)

    def test_all_ops_failure_projection_keeps_failed_evidence_fields(self) -> None:
        expected_keys = (
            *DEFAULT_PROJECTOR.protected_operation_keys,
            *DEFAULT_PROJECTOR.outcome_operation_keys,
            *DEFAULT_PROJECTOR.failed_evidence_keys,
        )
        for op in REGISTERED_OPERATIONS:
            with self.subTest(op=op):
                record = _operation_record(op, failed=True)
                expected = {
                    key: (record[key] if key in record else f"sentinel_{key}")
                    for key in expected_keys
                }
                record.update(expected)
                record["metadata"] = "m" * 40_000
                record["solver"] = "s" * 40_000
                record["future_unknown_blob"] = "u" * 40_000
                self._assert_projection(op, record, expected, failed=True)


class BudgetHardCapTests(unittest.TestCase):
    def test_trimmable_summary_stays_under_32k_with_both_tiers_marked(self) -> None:
        operations = []
        for index in range(24):
            op = "sketch" if index % 2 == 0 else "extrude"
            record = _operation_record(op, index=index)
            record["feature_id"] = 100 + index
            record["metadata"] = "m" * 2_000
            record["solver"] = {"trace": "s" * 2_000}
            operations.append(record)
        summary = {"result": {"success": True, "operations": operations}}
        self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)

        out = DEFAULT_PROJECTOR.enforce_budget(summary)
        self.assertLessEqual(serialized_size(out), RESPONSE_BUDGET)
        result = out["result"]
        self.assertNotIn("result_budget", result)
        self.assertEqual(result["operations_total"], 24)
        self.assertTrue(result["operations_truncated"])
        self.assertEqual(result["operations_status_counts"], {"succeeded": 24})
        self.assertLessEqual(len(result["operations"]), limits.SAMPLE_LIMIT)
        saw_diagnostic_trim = False
        for record in result["operations"]:
            self.assertNotIn("metadata", record)
            self.assertTrue(record["detail_truncated"])
            if "solver" in record:
                self.assertEqual(record["truncated_tiers"], ["verbose"])
            else:
                saw_diagnostic_trim = True
                self.assertEqual(record["truncated_tiers"], ["verbose", "diagnostic"])
        self.assertTrue(saw_diagnostic_trim)

    def test_failed_record_outside_sample_window_keeps_failure_evidence(self) -> None:
        operations = []
        for index in range(30):
            failed = index == 25
            record = _operation_record("extrude", index=index, failed=failed)
            record["bloat"] = "z" * 1_500
            if failed:
                record["failed_stage"] = "regeneration"
                record["feature_errors"] = {
                    "total": 1,
                    "truncated": False,
                    "sample": [{"code": -1}],
                }
            operations.append(record)
        summary = {
            "result": {
                "success": False,
                "failed_operation_index": 25,
                "operations": operations,
            }
        }
        self.assertGreater(serialized_size(summary), RESPONSE_BUDGET)

        out = DEFAULT_PROJECTOR.enforce_budget(summary)
        self.assertLessEqual(serialized_size(out), RESPONSE_BUDGET)
        result = out["result"]
        self.assertEqual(result["operations_total"], 30)
        self.assertTrue(result["operations_truncated"])
        self.assertEqual(len(result["operations"]), limits.SAMPLE_LIMIT + 1)
        kept_failed = result["operations"][-1]
        self.assertEqual(kept_failed["index"], 25)
        self.assertEqual(kept_failed["failed_stage"], "regeneration")
        self.assertEqual(kept_failed["feature_errors"]["sample"][0]["code"], -1)

    def test_essential_only_overflow_reports_results_budget_honestly(self) -> None:
        protected_message = "Protected failure context " + "x" * (40 * 1024)
        record = _operation_record("extrude", failed=True)
        record["message"] = protected_message
        record["failed_stage"] = "regeneration"
        record["material_removed_mm3"] = 123.45
        summary = {
            "result": {
                "success": False,
                "failed_operation_index": 0,
                "message": protected_message,
                "operations": [record],
            }
        }
        out = DEFAULT_PROJECTOR.enforce_budget(summary)
        result = out["result"]
        self.assertGreater(serialized_size(out), RESPONSE_BUDGET)
        budget = result["result_budget"]
        self.assertTrue(budget["exceeded"])
        self.assertEqual(budget["budget_bytes"], RESPONSE_BUDGET)
        self.assertGreater(budget["serialized_bytes"], RESPONSE_BUDGET)
        self.assertEqual(result["message"], protected_message)
        self.assertEqual(result["operations"][0]["message"], protected_message)
        self.assertEqual(result["operations"][0]["failed_stage"], "regeneration")
        self.assertEqual(result["operations"][0]["material_removed_mm3"], 123.45)

    def test_component_audit_blocks_binary_search_under_custom_budget(self) -> None:
        items = [
            {"id": index, "label": f"component_{index:03d}", "extra": "x" * 32}
            for index in range(80)
        ]
        summary = {
            "result": {
                "success": True,
                "component_bounds": {
                    "total_count": len(items),
                    "returned_count": len(items),
                    "truncated": False,
                    "items": copy.deepcopy(items),
                },
            }
        }
        out = DEFAULT_PROJECTOR.enforce_budget(summary, budget=2_048)
        self.assertLessEqual(serialized_size(out), 2_048)
        block = out["result"]["component_bounds"]
        self.assertTrue(block["truncated"])
        self.assertEqual(block["total_count"], len(items))
        self.assertLess(block["returned_count"], len(items))
        self.assertEqual(len(block["items"]), block["returned_count"])
        self.assertEqual(block["items"], items[: block["returned_count"]])


class GoldenProjectionTests(unittest.TestCase):
    def test_golden_full_records_keep_every_essential_field_in_core_projection(self) -> None:
        results_dir = REPO_ROOT / "tests" / "unit" / "golden" / "results"
        payloads = sorted(results_dir.glob("*_full.json"))
        self.assertTrue(payloads)
        for path in payloads:
            payload = json.loads(path.read_text(encoding="utf-8"))
            for record in payload.get("operations") or []:
                if not isinstance(record, dict):
                    continue
                op = record.get("op")
                failed = (
                    record.get("execution_status") == "failed" or record.get("succeeded") is False
                )
                core = DEFAULT_PROJECTOR.status_core(record, failed=failed)
                self.assertEqual(core, status._status_core(record, failed=failed))
                for key in record:
                    if key in field_tiers.TRUNCATION_MARKER_KEYS:
                        continue
                    if DEFAULT_PROJECTOR.tier_of(key, op=op, failed=failed) != "essential":
                        continue
                    with self.subTest(path=path.name, op=op, key=key):
                        self.assertIn(key, core)
                for key in DEFAULT_PROJECTOR.protected_operation_keys:
                    if key in record:
                        with self.subTest(path=path.name, op=op, protected=key):
                            self.assertEqual(core[key], record[key])


if __name__ == "__main__":
    unittest.main()
