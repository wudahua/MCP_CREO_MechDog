"""BUG-113: offline diagnostics for a failed save and a failed rollback check.

Nothing here connects to Creo. The projection tests feed synthetic native
blocks; the native assertions read ``native/generic.cpp`` to lock the wiring.
The four offline classes are: a failed ``ProMdlnameBackup``, a checkpoint that
cannot be reloaded, a restored state whose feature count differs while the
volume matches, and a successful rollback whose semantics stay untouched.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import bridge
from creo_mechdog import generic_bridge as general
from creo_mechdog import operation_results
from tools.native_code import read_native

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "native"
SAMPLE_LIMIT = operation_results.SAMPLE_LIMIT


def native_source() -> str:
    return read_native("generic.cpp")


def region(source: str, start: str, stop: str) -> str:
    begin = source.index(start)
    return source[begin : source.index(stop, begin)]


def compact(source: str) -> str:
    """Whitespace-free view so markers survive clang-format line breaks."""
    return "".join(source.split())


def save_failure_block(**overrides) -> dict:
    block = {
        "call": "ProMdlnameBackup",
        "code": -1,
        "stage": "verify_model_save",
        "destination": "wb_srf.prt",
        "source_checkpoint": "wb_srf.prt.4",
        "candidate_files": {
            "available": True,
            "total": 1,
            "truncated": False,
            "sample": ["wb_srf.prt.4"],
        },
    }
    block.update(overrides)
    return block


def collection(before_ids: list[int], after_ids: list[int], **overrides) -> dict:
    missing = [feature_id for feature_id in before_ids if feature_id not in after_ids]
    added = [feature_id for feature_id in after_ids if feature_id not in before_ids]
    block = {
        "available": True,
        "before": len(before_ids),
        "after": len(after_ids),
        "missing_ids": {"total": len(missing), "truncated": False, "sample": missing},
        "added_ids": {"total": len(added), "truncated": False, "sample": added},
        "reason": None,
    }
    block.update(overrides)
    return block


def unavailable_collection(reason: str) -> dict:
    return {
        "available": False,
        "before": None,
        "after": None,
        "missing_ids": None,
        "added_ids": None,
        "reason": reason,
    }


def difference_block(**overrides) -> dict:
    block = {
        "available": True,
        "status": "mismatch",
        "reason": "Saved feature/body count changed",
        "features": collection([1, 2, 3], [1, 2, 3, 4]),
        "bodies": collection([10], [10]),
        "volume_mm3": {"available": True, "before": 1000.0, "after": 1000.0, "reason": None},
    }
    block.update(overrides)
    return block


def failed_result(**overrides) -> dict:
    result = {
        "success": False,
        "saved_file_reloaded_and_verified": False,
        "rollback_succeeded": False,
        "message": "Toolkit call ProMdlnameBackup(board, destination) failed with code -1 "
        "during verify_model_save",
        "toolkit_code": -1,
        "operations": [
            {
                "op": "trim",
                "index": 0,
                "label": "trim_srf",
                "succeeded": False,
                "execution_status": "failed",
            }
        ],
    }
    result.update(overrides)
    return result


class SaveFailureReceiptTests(unittest.TestCase):
    def test_native_records_the_failed_save_call_before_the_throw(self):
        generic = native_source()
        body = region(
            generic,
            "std::wstring save_managed_checkpoint(",
            "J read_inspection_ref(const J &ref) {",
        )
        for save_call in ("ProMdlSave(board)", "ProMdlnameBackup(board, target)"):
            with self.subTest(save_call=save_call):
                after_call = body[body.index(save_call) :]
                self.assertLess(
                    after_call.index('report["save_failure"]'),
                    after_call.index("check(code, call)"),
                )
        self.assertIn("saved == previous", body)

    def test_checkpoint_reload_requires_absence_and_the_expected_file(self):
        body = region(
            native_source(),
            "void reload_managed_checkpoint(",
            "J save_failure_report(",
        )
        self.assertLess(body.index("ProMdlInit("), body.index("CK(ProMdlFiletypeLoad("))
        self.assertIn("found == PRO_TK_E_NOT_FOUND", body)
        self.assertIn("std::filesystem::equivalent(origin, checkpoint_file", body)

    def test_native_block_carries_the_fixed_keys_and_stays_bounded(self):
        generic = native_source()
        body = region(generic, "J save_failure_report(", "static bool collect_ids(")
        for expected in (
            '"call", call',
            '"code", code',
            '"stage", stage',
            '"destination"',
            '"source_checkpoint"',
            '"source_checkpoint_readable"',
            '"candidate_files"',
            '"candidate_readability"',
        ):
            self.assertIn(expected, body)
        self.assertIn("managed_relative_name(checkpoint, directory)", body)
        bounded = region(
            generic, "static J bounded_ids(", "static J rollback_collection_difference("
        )
        self.assertIn("RECOVERY_SAMPLE_LIMIT", bounded)

    def test_projection_keeps_the_raw_code_call_and_stage(self):
        normalized = operation_results.normalize_save_failure(save_failure_block())
        self.assertEqual(normalized["call"], "ProMdlnameBackup")
        self.assertEqual(normalized["code"], -1)
        self.assertEqual(normalized["stage"], "verify_model_save")
        self.assertEqual(normalized["destination"], "wb_srf.prt")
        self.assertEqual(normalized["source_checkpoint"], "wb_srf.prt.4")

    def test_candidate_files_are_capped_with_totals_kept(self):
        names = [f"wb_srf.prt.{index}" for index in range(25)]
        block = save_failure_block(
            candidate_files={"available": True, "total": 25, "truncated": True, "sample": names}
        )
        normalized = operation_results.normalize_save_failure(block)
        files = normalized["candidate_files"]
        self.assertEqual(len(files["sample"]), SAMPLE_LIMIT)
        self.assertEqual(files["total"], 25)
        self.assertTrue(files["truncated"])

    def test_readability_probes_stay_bounded_and_unfabricated(self):
        probes = [
            {"name": f"wb_srf.prt.{index}", "readable": index % 2 == 0} for index in range(25)
        ]
        probes.append({"readable": True})
        normalized = operation_results.normalize_save_failure(
            save_failure_block(source_checkpoint_readable=False, candidate_readability=probes)
        )
        self.assertFalse(normalized["source_checkpoint_readable"])
        items = normalized["candidate_readability"]
        self.assertEqual(len(items), SAMPLE_LIMIT)
        self.assertTrue(all(set(item) == {"name", "readable"} for item in items))
        self.assertEqual(items[0], {"name": "wb_srf.prt.0", "readable": True})

    def test_new_block_does_not_override_the_failure_message(self):
        result = failed_result(save_failure=save_failure_block())
        annotated = operation_results.annotate_native_result(result, readonly=False)
        self.assertEqual(annotated["save_failure"]["code"], -1)
        self.assertIn("ProMdlnameBackup", annotated["message"])
        self.assertIn("code -1", annotated["message"])
        self.assertEqual(annotated["toolkit_code"], -1)
        self.assertFalse(annotated["rollback_succeeded"])

    def test_legacy_result_without_the_block_is_not_given_one(self):
        annotated = operation_results.annotate_native_result(failed_result(), readonly=False)
        self.assertNotIn("save_failure", annotated)
        self.assertNotIn("rollback_difference", annotated)


class RollbackLoadFailureTests(unittest.TestCase):
    def load_failure_block(self) -> dict:
        reason = "checkpoint reload failed with code -27"
        return {
            "available": False,
            "status": "unavailable",
            "reason": reason,
            "features": unavailable_collection("baseline inspection carries no features"),
            "bodies": unavailable_collection("baseline inspection carries no bodies"),
            "volume_mm3": {
                "available": False,
                "before": None,
                "after": None,
                "reason": "volume was not measured on both sides, so geometry cannot be compared",
            },
        }

    def test_native_load_failure_publishes_an_unavailable_difference(self):
        generic = native_source()
        body = region(generic, "J rollback_baseline = nullptr;", "// BUG-096")
        self.assertLess(
            body.index("reload_managed_checkpoint(checkpoint"),
            body.index("J restored = inspection();"),
        )
        catch = body[body.index("catch (ProError e)") :]
        self.assertIn('report["rollback_code"] = e;', catch)
        self.assertIn('report["rollback_difference"]', catch)
        self.assertIn("Checkpoint rollback failed at", catch)

    def test_projection_reports_unavailable_with_the_reason(self):
        normalized = operation_results.normalize_rollback_difference(self.load_failure_block())
        self.assertFalse(normalized["available"])
        self.assertEqual(normalized["status"], "unavailable")
        self.assertIn("code -27", normalized["reason"])
        self.assertFalse(normalized["features"]["available"])
        self.assertIsNone(normalized["features"]["missing_ids"])
        self.assertFalse(normalized["volume_mm3"]["available"])
        self.assertIsNone(normalized["volume_mm3"]["before"])

    def test_failed_load_keeps_the_existing_rollback_evidence(self):
        result = failed_result(
            rollback_code=-27,
            rollback_message="Restored file could not be regenerated and verified "
            "against its saved baseline",
            rollback_difference=self.load_failure_block(),
        )
        annotated = operation_results.annotate_native_result(result, readonly=False)
        self.assertFalse(annotated["rollback_succeeded"])
        self.assertEqual(annotated["rollback_code"], -27)
        self.assertEqual(
            annotated["rollback_message"],
            "Restored file could not be regenerated and verified against its saved baseline",
        )
        self.assertEqual(annotated["rollback_difference"]["status"], "unavailable")
        self.assertEqual(annotated["operations"][0]["effect_status"], "unknown")
        self.assertEqual(
            general.failed_model_status({}, annotated, {"part_file": "wb_srf.prt.4"}), "failed"
        )


class RollbackMismatchTests(unittest.TestCase):
    def test_count_difference_with_equal_volume_is_a_mismatch(self):
        block = difference_block(
            features=collection([1, 2, 3], [1, 2, 3, 4]),
            bodies=collection([10], [10]),
            volume_mm3={"available": True, "before": 1000.0, "after": 1000.0, "reason": None},
        )
        normalized = operation_results.normalize_rollback_difference(block)
        self.assertEqual(normalized["status"], "mismatch")
        self.assertEqual(normalized["features"]["before"], 3)
        self.assertEqual(normalized["features"]["after"], 4)
        self.assertEqual(normalized["features"]["missing_ids"]["total"], 0)
        self.assertEqual(normalized["features"]["added_ids"]["sample"], [4])
        self.assertEqual(normalized["volume_mm3"]["before"], 1000.0)
        self.assertEqual(normalized["volume_mm3"]["after"], 1000.0)

    def test_mismatch_does_not_make_the_model_ready_or_roll_back_effects(self):
        result = failed_result(
            rollback_message="Saved feature/body count changed",
            rollback_difference=difference_block(),
        )
        annotated = operation_results.annotate_native_result(result, readonly=False)
        self.assertFalse(annotated["rollback_succeeded"])
        self.assertEqual(annotated["rollback_difference"]["status"], "mismatch")
        self.assertEqual(annotated["operations"][0]["effect_status"], "unknown")
        self.assertEqual(
            general.failed_model_status({}, annotated, {"part_file": "wb_srf.prt.4"}), "failed"
        )

    def test_malformed_ids_degrade_to_unavailable_instead_of_a_verdict(self):
        block = difference_block(features=collection([1, 2, 3], [1, 2, 3], missing_ids="1,2"))
        normalized = operation_results.normalize_rollback_difference(block)
        self.assertEqual(normalized["status"], "unavailable")
        self.assertFalse(normalized["available"])
        self.assertIsNone(normalized["features"]["missing_ids"])
        self.assertIn("malformed", normalized["features"]["reason"])


class SuccessfulRollbackTests(unittest.TestCase):
    def matched_block(self) -> dict:
        return difference_block(
            status="matched",
            reason=None,
            features=collection([1, 2, 3], [1, 2, 3]),
            bodies=collection([10], [10]),
        )

    def test_matched_evidence_leaves_rollback_semantics_unchanged(self):
        result = failed_result(rollback_succeeded=True, rollback_difference=self.matched_block())
        annotated = operation_results.annotate_native_result(result, readonly=False)
        self.assertTrue(annotated["rollback_succeeded"])
        self.assertEqual(annotated["rollback_difference"]["status"], "matched")
        self.assertEqual(annotated["operations"][0]["effect_status"], "rolled_back")
        self.assertEqual(
            general.failed_model_status({}, annotated, {"part_file": "wb_srf.prt.4"}), "ready"
        )

    def test_native_sets_rollback_succeeded_only_after_verify_saved(self):
        generic = native_source()
        body = region(generic, "J rollback_baseline = nullptr;", "// BUG-096")
        self.assertLess(
            body.index("rollback_restored = restored;"),
            body.index("verify_saved(rollback_baseline, restored);"),
        )
        self.assertLess(
            body.index("verify_saved(rollback_baseline, restored);"),
            body.index('report["rollback_succeeded"] = true;'),
        )
        self.assertEqual(body.count('report["rollback_succeeded"]'), 1)

    def test_difference_report_never_decides_the_rollback(self):
        generic = native_source()
        body = region(
            generic,
            "J rollback_difference_report(",
            "static void failed_placement_matrix(",
        )
        self.assertNotIn("rollback_succeeded", body)
        self.assertNotIn('verified"', body)


class DirectedReproVerdictTests(unittest.TestCase):
    """R02/BUG-113: the frozen matrix and the saved-identity gate.

    The driver's offline mode replays the four classes above and applies this
    decision table. A failed job may be ready only when the existing native
    rule allows it and every saved identity field is unchanged; equal counts
    or equal volume are diagnostics and never clear the protection.
    """

    def baseline(self, **overrides) -> dict:
        model = {
            "model_id": "m" * 32,
            "status": "ready",
            "part_file": r"E:\models\recovery\output\wb.prt.4",
            "part_sha256": "a" * 64,
            "revision": 7,
        }
        model.update(overrides)
        return model

    def matched(self) -> dict:
        return difference_block(
            status="matched",
            reason=None,
            features=collection([1, 2, 3], [1, 2, 3]),
            bodies=collection([10], [10]),
            volume_mm3={"available": True, "before": 1000.0, "after": 1000.0, "reason": None},
        )

    def test_the_directed_matrix_is_frozen_and_never_resubmits(self):
        from tools.test_surface_save_recovery import frozen_cases

        cases = frozen_cases()
        self.assertEqual(len(cases), 12)
        self.assertFalse(any(case["resubmit_on_failure"] for case in cases))
        self.assertTrue(all(case["max_attempts_per_submission"] == 1 for case in cases))
        for route in ("single_plan", "incremental"):
            for tool in ("independent_plane", "projected_dependency"):
                selected = [
                    case for case in cases if case["route"] == route and case["tool"] == tool
                ]
                self.assertEqual(len(selected), 3)
                self.assertEqual(len({case["model_index"] for case in selected}), 3)

    def test_unknown_outcome_keeps_the_protection_even_with_matched_counts(self):
        from tools.test_surface_save_recovery import baseline_snapshot, failure_verdict

        baseline = baseline_snapshot(self.baseline())
        verdict = failure_verdict(
            {},
            {"status": "unknown_outcome"},
            failed_result(rollback_difference=self.matched()),
            baseline,
            baseline,
        )
        self.assertEqual(verdict["model_status"], "unknown_outcome")
        self.assertEqual(verdict["protection"], "unknown_outcome")
        self.assertIn("do not resubmit", " ".join(verdict["reasons"]))

    def test_matched_counts_without_a_verified_restore_stay_failed(self):
        from tools.test_surface_save_recovery import baseline_snapshot, failure_verdict

        annotated = operation_results.annotate_native_result(
            failed_result(rollback_succeeded=False, rollback_difference=self.matched()),
            readonly=False,
        )
        baseline = baseline_snapshot(self.baseline())
        verdict = failure_verdict({}, {"status": "failed"}, annotated, baseline, baseline)
        self.assertEqual(verdict["model_status"], "failed")
        self.assertEqual(verdict["difference_status"], "matched")
        self.assertIn("diagnostic only", " ".join(verdict["reasons"]))
        self.assertNotEqual(verdict["rule_status"], "ready")

    def test_equal_volume_alone_does_not_clear_the_protection(self):
        from tools.test_surface_save_recovery import baseline_snapshot, failure_verdict

        equal_volume = difference_block(
            features=collection([1, 2, 3], [1, 2, 3, 4]),
            volume_mm3={"available": True, "before": 1000.0, "after": 1000.0, "reason": None},
        )
        annotated = operation_results.annotate_native_result(
            failed_result(rollback_difference=equal_volume), readonly=False
        )
        baseline = baseline_snapshot(self.baseline())
        verdict = failure_verdict({}, {"status": "failed"}, annotated, baseline, baseline)
        self.assertEqual(verdict["model_status"], "failed")
        self.assertEqual(verdict["difference_status"], "mismatch")

    def test_a_changed_baseline_hash_blocks_ready(self):
        from tools.test_surface_save_recovery import baseline_snapshot, failure_verdict

        annotated = operation_results.annotate_native_result(
            failed_result(rollback_succeeded=True, rollback_difference=self.matched()),
            readonly=False,
        )
        verdict = failure_verdict(
            {},
            {"status": "failed"},
            annotated,
            baseline_snapshot(self.baseline()),
            baseline_snapshot(self.baseline(part_sha256="b" * 64)),
        )
        self.assertEqual(verdict["model_status"], "failed")
        self.assertFalse(verdict["baseline"]["checks"]["part_sha256"])
        self.assertIn("part_sha256", " ".join(verdict["reasons"]))

    def test_a_changed_baseline_revision_blocks_ready(self):
        from tools.test_surface_save_recovery import baseline_snapshot, failure_verdict

        annotated = operation_results.annotate_native_result(
            failed_result(rollback_succeeded=True, rollback_difference=self.matched()),
            readonly=False,
        )
        verdict = failure_verdict(
            {},
            {"status": "failed"},
            annotated,
            baseline_snapshot(self.baseline()),
            baseline_snapshot(self.baseline(revision=8)),
        )
        self.assertEqual(verdict["model_status"], "failed")
        self.assertFalse(verdict["baseline"]["checks"]["revision"])

    def test_all_invariants_with_a_verified_restore_allow_ready(self):
        from tools.test_surface_save_recovery import baseline_snapshot, failure_verdict

        annotated = operation_results.annotate_native_result(
            failed_result(rollback_succeeded=True, rollback_difference=self.matched()),
            readonly=False,
        )
        baseline = baseline_snapshot(self.baseline())
        verdict = failure_verdict({}, {"status": "failed"}, annotated, baseline, baseline)
        self.assertEqual(verdict["model_status"], "ready")
        self.assertTrue(verdict["baseline"]["unchanged"])

    def test_a_new_model_failure_keeps_the_failed_verdict(self):
        from tools.test_surface_save_recovery import baseline_snapshot, failure_verdict

        verdict = failure_verdict(
            {},
            {"status": "failed"},
            failed_result(save_failure=save_failure_block()),
            baseline_snapshot(None),
            baseline_snapshot({"part_file": None, "part_sha256": None, "revision": 0}),
        )
        self.assertEqual(verdict["model_status"], "failed")
        self.assertIsNone(verdict["baseline"]["after"]["part_sha256"])


class CompactVisibilityTests(unittest.TestCase):
    def manifest(self) -> dict:
        return {
            "job_id": "a" * 32,
            "kind": "generic",
            "model_id": "c" * 32,
            "status": "failed",
            "stage": "verify_model_save",
            "revision": 4,
            "readonly": False,
            "created_at": "2026-11-06T00:00:00+00:00",
            "finished_at": "2026-11-06T00:01:00+00:00",
            "message": "failed",
            "operations": [{"op": "trim", "label": "trim_srf"}],
            "result": failed_result(
                rollback_message="Saved feature/body count changed",
                rollback_code=None,
                save_failure=save_failure_block(),
                rollback_difference=difference_block(),
                part_file=r"E:\models\c\output\wb_srf.prt.4",
                sha256="b" * 64,
            ),
        }

    def test_empty_sections_selection_keeps_both_failure_blocks(self):
        summary = bridge.compact_job(self.manifest(), sections=[])
        result = summary["result"]
        self.assertEqual(summary["sections_applied"], [])
        self.assertIn("save_failure", result)
        self.assertIn("rollback_difference", result)
        self.assertEqual(result["save_failure"]["code"], -1)
        self.assertEqual(result["rollback_difference"]["status"], "mismatch")
        self.assertIn("ProMdlnameBackup", result["message"])
        self.assertEqual(result["rollback_message"], "Saved feature/body count changed")
        self.assertNotIn("inspection", result)

    def test_unnamed_selection_still_carries_the_failure_evidence(self):
        summary = bridge.compact_job(self.manifest(), sections=["preview"])
        result = summary["result"]
        self.assertEqual(summary["sections_applied"], ["preview"])
        self.assertIn("save_failure", result)
        self.assertIn("rollback_difference", result)

    def test_compact_never_fabricates_the_blocks_for_legacy_results(self):
        manifest = self.manifest()
        manifest["result"] = failed_result()
        result = bridge.compact_job(manifest, sections=[])["result"]
        self.assertNotIn("save_failure", result)
        self.assertNotIn("rollback_difference", result)


if __name__ == "__main__":
    unittest.main()
