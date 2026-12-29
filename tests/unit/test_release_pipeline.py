"""Unit tests for DEV-152 resumable release pipeline, report reuse, and remote conflict safety."""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import release_pipeline

from creo_mechdog import release_integrity, unit_evidence
from creo_mechdog.source_provenance import local_provenance
from creo_mechdog.unit_report import build_unit_report


class ReleasePipelineReuseAndConflictTests(unittest.TestCase):
    VERSION = "0.130.4"

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.checkout = self.tmp / "repo"
        (self.checkout / "docs/validation").mkdir(parents=True)
        (self.checkout / "version.py").write_text(f'VERSION = "{self.VERSION}"\n', encoding="utf-8")
        (self.checkout / f"docs/validation/RELEASE-{self.VERSION}.md").write_text(
            "全量 6431 项通过。\n", encoding="utf-8"
        )
        self.report = unit_evidence.report_path(self.checkout)
        self.prov = local_provenance(self.checkout)
        self.prov["commit"] = "a" * 40
        self.prov["dirty"] = False

    def _write_valid_evidence(
        self,
        *,
        run_id: str = "run-1",
        commit: str | None = None,
        fp: str | None = None,
        sharded: bool = False,
        state_status: str = "completed",
        success: bool = True,
    ):
        prov = dict(self.prov)
        if commit is not None:
            prov["commit"] = commit
        if fp is not None:
            prov["source_fingerprint"] = fp
        unit_evidence.start_run(self.report, run_id=run_id, version=self.VERSION, provenance=prov)
        if state_status == "completed":
            unit_evidence.finish_run(self.report, run_id=run_id, success=success)
        elif state_status == "interrupted":
            unit_evidence.interrupt_run(self.report, run_id=run_id, reason="KeyboardInterrupt")

        res = unittest.TestResult()
        res.testsRun = 10
        if not success:
            res.failures.append((unittest.FunctionTestCase(lambda: None), "boom"))
        doc = build_unit_report(
            res, timestamp=1.0, duration_seconds=0.5, provenance=prov, run_id=run_id
        )
        doc["version"] = self.VERSION
        if sharded:
            doc["sharded"] = True
        unit_evidence.write_json_atomic(self.report, doc)

    def test_valid_same_commit_and_fingerprint_report_is_reusable(self):
        self._write_valid_evidence()
        ok, reasons = release_pipeline.can_reuse_unit_report(
            self.checkout, version=self.VERSION, provenance=self.prov
        )
        self.assertTrue(ok, msg=reasons)

    def test_commit_sha_change_invalidates_reuse_even_with_same_fingerprint(self):
        self._write_valid_evidence(commit="b" * 40, fp=self.prov["source_fingerprint"])
        ok, reasons = release_pipeline.can_reuse_unit_report(
            self.checkout, version=self.VERSION, provenance=self.prov
        )
        self.assertFalse(ok)
        self.assertTrue(any("commit" in r for r in reasons))

    def test_sharded_or_interrupted_or_failed_report_is_refused(self):
        self._write_valid_evidence(sharded=True)
        ok, reasons = release_pipeline.can_reuse_unit_report(
            self.checkout, version=self.VERSION, provenance=self.prov
        )
        self.assertFalse(ok)
        self.assertTrue(any("sharded" in r for r in reasons))

        self._write_valid_evidence(state_status="interrupted", success=False)
        ok, _ = release_pipeline.can_reuse_unit_report(
            self.checkout, version=self.VERSION, provenance=self.prov
        )
        self.assertFalse(ok)

    def test_invalidate_from_clears_stage_and_downstream(self):
        state = release_pipeline.new_state(self.VERSION, self.tmp / "assets")
        for s in release_pipeline.STAGE_NAMES:
            state["stages"][s] = {"status": "completed"}
        cleared = release_pipeline.invalidate_from(state, "freeze_source", "commit changed")
        self.assertEqual(
            cleared,
            [
                "freeze_source",
                "full_validation",
                "build_source",
                "unpacked_smoke",
                "publish_release",
                "verify_remote",
            ],
        )
        self.assertEqual(state["stages"]["build_seeds"]["status"], "completed")
        self.assertEqual(state["stages"]["full_validation"]["status"], "pending")

    def test_remote_reconciliation_handles_resume_and_refuses_conflicts(self):
        assets_dir = self.tmp / "assets"
        assets_dir.mkdir()
        local_map = {}
        digests = {}
        for name in release_integrity.expected_assets(self.VERSION):
            p = assets_dir / name
            p.write_bytes(f"payload-{name}".encode("utf-8"))
            local_map[name] = p
            digests[name] = hashlib.sha256(p.read_bytes()).hexdigest()

        # 1. Partial upload (network interruption after 2 of 4 assets) -> resume_upload
        names = release_integrity.expected_assets(self.VERSION)
        plan = release_pipeline.reconcile_remote_state(
            version=self.VERSION,
            expected_commit="a" * 40,
            local_assets=local_map,
            remote_tag_commit="a" * 40,
            remote_release={
                "assets": [
                    {
                        "name": names[0],
                        "size": local_map[names[0]].stat().st_size,
                        "digest": f"sha256:{digests[names[0]]}",
                    },
                    {
                        "name": names[1],
                        "size": local_map[names[1]].stat().st_size,
                        "digest": f"sha256:{digests[names[1]]}",
                    },
                ]
            },
        )
        self.assertEqual(plan["action"], "resume_upload")
        self.assertEqual(sorted(plan["missing_assets"]), sorted(names[2:]))

        # 2. Remote tag points to different commit -> conflict
        plan_tag = release_pipeline.reconcile_remote_state(
            version=self.VERSION,
            expected_commit="a" * 40,
            local_assets=local_map,
            remote_tag_commit="f" * 40,
            remote_release=None,
        )
        self.assertEqual(plan_tag["action"], "conflict")

        # 3. Existing remote asset digest differs -> conflict (never overwrite)
        plan_digest = release_pipeline.reconcile_remote_state(
            version=self.VERSION,
            expected_commit="a" * 40,
            local_assets=local_map,
            remote_tag_commit="a" * 40,
            remote_release={
                "assets": [
                    {
                        "name": names[0],
                        "size": local_map[names[0]].stat().st_size,
                        "digest": "sha256:" + "0" * 64,
                    },
                ]
            },
        )
        self.assertEqual(plan_digest["action"], "conflict")


if __name__ == "__main__":
    unittest.main()
