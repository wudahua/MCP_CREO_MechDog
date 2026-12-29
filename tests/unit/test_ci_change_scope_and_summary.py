"""Unit tests for DEV-152 CI change-scope classifier and timing summary gate."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import ci_change_scope
import ci_timing_summary


class ChangeScopeTests(unittest.TestCase):
    def test_pure_narrative_docs_select_docs_only(self):
        decision = ci_change_scope.classify_paths(
            ["docs/INSTALL.md", "docs/development/ARCHITECTURE.md", "AGENTS.md"],
            event_name="pull_request",
            mode="enforce",
        )
        self.assertEqual(decision["scope"], "docs_only")
        self.assertEqual(decision["required_jobs"], ["quality", "unit-tests"])
        self.assertEqual(decision["unit_test_mode"], "docs")
        self.assertNotIn("crosscad-l1", decision["required_jobs"])

    def test_gate_metadata_docs_force_full(self):
        for path in (
            "README.md",
            "docs/BACKLOG.md",
            "docs/development/RELEASING.md",
            "docs/validation/RELEASE-0.130.3.md",
            "docs/release-notes/RELEASE_NOTES_0.130.3.md",
        ):
            decision = ci_change_scope.classify_paths([path], mode="enforce")
            self.assertEqual(decision["scope"], "full", msg=path)
            self.assertEqual(decision["required_jobs"], list(ci_change_scope.ALL_JOBS))

    def test_ci_gate_or_lock_changes_force_full(self):
        for path in (
            ".github/workflows/checks.yml",
            "tools/ci_change_scope.py",
            "requirements.lock.txt",
            "pyproject.toml",
            "version.py",
        ):
            decision = ci_change_scope.classify_paths([path], mode="enforce")
            self.assertEqual(decision["scope"], "full", msg=path)

    def test_union_of_docs_and_core_forces_full(self):
        decision = ci_change_scope.classify_paths(
            ["docs/INSTALL.md", "src/creo_mechdog/server.py"],
            mode="enforce",
        )
        self.assertEqual(decision["scope"], "full")
        self.assertIn("pure_narrative_doc", decision["matched_rules"])
        self.assertIn("mcp_core", decision["matched_rules"])

    def test_native_change_forces_full_and_flags_creo_live(self):
        decision = ci_change_scope.classify_paths(["native/generic_round.cpp"], mode="enforce")
        self.assertEqual(decision["scope"], "full")
        self.assertTrue(decision["creo_live_recommended"])

    def test_unrecognized_path_or_diff_error_forces_full(self):
        unknown = ci_change_scope.classify_paths(["mystery/custom.bin"], mode="enforce")
        self.assertEqual(unknown["scope"], "full")
        self.assertIn("unrecognized_path", unknown["matched_rules"])

        errored = ci_change_scope.classify_paths([], mode="enforce", diff_error="git failed")
        self.assertEqual(errored["scope"], "full")
        self.assertIn("diff_unavailable", errored["matched_rules"])

    def test_non_pr_event_always_forces_full(self):
        decision = ci_change_scope.classify_paths(
            ["docs/INSTALL.md"], event_name="push", mode="enforce"
        )
        self.assertEqual(decision["scope"], "full")

    def test_observe_mode_records_recommendation_but_runs_full(self):
        decision = ci_change_scope.classify_paths(
            ["docs/INSTALL.md"], event_name="pull_request", mode="observe"
        )
        self.assertEqual(decision["recommended_scope"], "docs_only")
        self.assertEqual(decision["scope"], "full")
        self.assertEqual(decision["required_jobs"], list(ci_change_scope.ALL_JOBS))

    def test_rename_checks_both_old_and_new_paths(self):
        parsed = ci_change_scope.parse_name_status(
            "R100\tREADME.md\tdocs/archived_readme.md\nD\tversion.py\n"
        )
        self.assertEqual(parsed, ["README.md", "docs/archived_readme.md", "version.py"])
        decision = ci_change_scope.classify_paths(parsed, mode="enforce")
        self.assertEqual(decision["scope"], "full")


class TimingSummaryGateTests(unittest.TestCase):
    def test_required_job_failure_missing_or_accidental_skip_blocks_green(self):
        required = ["quality", "offline", "unit-tests"]
        # Failure
        ok, probs = ci_timing_summary.evaluate_required_jobs(
            {
                "quality": {"result": "success"},
                "offline": {"result": "failure"},
                "unit-tests": {"result": "success"},
            },
            required,
        )
        self.assertFalse(ok)
        self.assertTrue(any("offline" in p for p in probs))

        # Accidental skip of required job
        ok, probs = ci_timing_summary.evaluate_required_jobs(
            {
                "quality": {"result": "success"},
                "offline": {"result": "skipped"},
                "unit-tests": {"result": "success"},
            },
            required,
        )
        self.assertFalse(ok)
        self.assertTrue(any("offline" in p and "skipped" in p for p in probs))

        # Missing required job
        ok, probs = ci_timing_summary.evaluate_required_jobs(
            {"quality": {"result": "success"}},
            required,
        )
        self.assertFalse(ok)
        self.assertTrue(any("missing" in p for p in probs))

    def test_explicitly_excluded_optional_job_may_be_skipped(self):
        ok, probs = ci_timing_summary.evaluate_required_jobs(
            {
                "quality": {"result": "success"},
                "unit-tests": {"result": "success"},
                "offline": {"result": "skipped"},
                "crosscad-l1": {"result": "skipped"},
            },
            ["quality", "unit-tests"],
        )
        self.assertTrue(ok, msg=probs)
        self.assertEqual(probs, [])

    def test_summary_renders_wall_clock_separately_from_runner_compute(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "a.json").write_text(
                json.dumps(
                    {
                        "job": "unit-tests",
                        "started_at": 1000.0,
                        "finished_at": 1100.0,
                        "duration_seconds": 100.0,
                        "phases": {"install_seconds": 15.0, "run_seconds": 80.0},
                    }
                ),
                encoding="utf-8",
            )
            (tdir / "b.json").write_text(
                json.dumps(
                    {
                        "job": "crosscad-l1",
                        "started_at": 1005.0,
                        "finished_at": 1080.0,
                        "duration_seconds": 75.0,
                        "phases": {"install_seconds": 14.0, "run_seconds": 60.0},
                    }
                ),
                encoding="utf-8",
            )
            timings = ci_timing_summary.load_timings(tdir)
            summary = ci_timing_summary.build_summary(
                needs_map={
                    "unit-tests": {"result": "success"},
                    "crosscad-l1": {"result": "success"},
                },
                scope_data={
                    "scope": "full",
                    "mode": "enforce",
                    "required_jobs": ["unit-tests", "crosscad-l1"],
                },
                timings=timings,
                unit_report={
                    "tests_run": 6431,
                    "failures": 0,
                    "errors": 0,
                    "skipped": 4,
                    "duration_seconds": 80.0,
                    "sharded": True,
                    "shard_count": 2,
                    "source": {"source_fingerprint": "a" * 64},
                    "module_timings": {"unit.test_slow": 12.34},
                },
                workflow_started_at=1000.0,
                now_epoch=1110.0,
            )
            self.assertTrue(summary["passed"])
            self.assertEqual(summary["wall_clock_seconds"], 110.0)
            self.assertEqual(summary["runner_compute_seconds"], 175.0)
            md = ci_timing_summary.render_markdown(summary)
            self.assertIn("Wall-clock wait", md)
            self.assertIn("Runner compute total", md)
            self.assertIn("unit.test_slow", md)


class ChecksWorkflowContractTests(unittest.TestCase):
    def test_checks_workflow_preserves_name_concurrency_and_readonly_permissions(self):
        text = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
        self.assertIn("name: Development checks", text)
        self.assertNotIn('"codex/**"', text)
        self.assertIn("checks-${{ github.event.pull_request.number || github.run_id }}", text)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", text)
        self.assertIn("contents: read", text)
        self.assertNotIn("pull_request_target", text)
        self.assertIn("summary:", text)


if __name__ == "__main__":
    unittest.main()
