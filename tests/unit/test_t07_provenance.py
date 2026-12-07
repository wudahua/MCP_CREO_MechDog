"""The preview acceptance report remains usable from a source archive."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import git_evidence, source_provenance
from tools import test_t07_preview as driver


class PreviewProvenanceTests(unittest.TestCase):
    def assert_git_unavailable(self, provenance):
        """Accept the merged drivers' two provenance shapes.

        ``git_evidence`` reports ``provenance_mode``/``git_unavailable`` and empty
        commit/branch; ``source_provenance.local_provenance`` reports
        ``git_status`` and None commit/branch.
        """
        self.assertIsNone(provenance["dirty"])
        if "provenance_mode" in provenance:
            self.assertEqual(provenance["provenance_mode"], "filesystem")
            self.assertTrue(provenance["git_unavailable"])
            self.assertEqual(provenance["commit"], "")
            self.assertEqual(provenance["branch"], "")
        else:
            self.assertEqual(provenance["git_status"], "unavailable")
            self.assertIsNone(provenance["commit"])
            self.assertIsNone(provenance["branch"])

    def test_no_git_repository_reports_unknown_identity_and_source_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (
                "server.py",
                "tools/test_t07_preview.py",
                "tests/unit/test_t07_preview.py",
                "src/creo_mechdog/preview.py",
                "native/example.cpp",
            ):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(name, encoding="utf-8")
            with (
                patch.object(driver, "ROOT", root),
                patch.object(
                    git_evidence.subprocess,
                    "run",
                    side_effect=subprocess.CalledProcessError(128, "git"),
                ),
            ):
                provenance = driver.local_provenance()
            self.assert_git_unavailable(provenance)
            self.assertEqual(len(provenance["source_sha256"]), 5)
            self.assertTrue(provenance["source_fingerprint"])

    def test_git_executable_missing_is_also_supported(self):
        with patch.object(git_evidence.subprocess, "run", side_effect=FileNotFoundError("git")):
            provenance = driver.local_provenance()
        self.assert_git_unavailable(provenance)
        self.assertIn("commit", provenance)

    def test_other_offline_report_drivers_share_the_missing_git_fallback(self):
        from importlib import import_module

        names = (
            "tools.test_arc_direction",
            "tools.live_tests.test_datum_plane_contract",
            "tools.test_datum_plane_through_points",
            "tools.test_detail_feature_observation",
            "tools.test_dev048_plane_frame",
            "tools.test_dev049_profile_replay",
            "tools.test_dev049_tilted_cut",
            "tools.live_tests.test_draft_regression",
            "tools.live_tests.test_endpoint_weld_gate",
            "tools.test_installation_loft",
            "tools.test_plan_performance",
            "tools.test_profile_endpoint_diagnostics",
            "tools.test_sheetmetal_contract",
            "tools.test_sheetmetal_flange",
            "tools.live_tests.test_sheetmetal_overlap",
            "tools.live_tests.test_sheetmetal_relief",
            "tools.live_tests.test_sketch_origin_diagnostics",
            "tools.test_t05_native",
            "tools.live_tests.test_t06_native",
            "tools.test_t07_preview",
            "tools.live_tests.test_t08_feature_state",
            "tools.live_tests.test_t09_assembly_replay",
            "tools.live_tests.test_t12_examples",
            "tools.test_tilted_sketch_3pt",
            "tools.live_tests.test_tilted_sketch_lifecycle",
        )
        modules = [import_module(name) for name in names]
        with (
            patch.object(git_evidence.subprocess, "run", side_effect=FileNotFoundError("git")),
            patch.object(source_provenance.subprocess, "run", side_effect=FileNotFoundError("git")),
        ):
            for module in modules:
                with self.subTest(driver=module.__name__):
                    collector = getattr(module, "local_provenance", None) or module.provenance
                    provenance = collector()
                    self.assert_git_unavailable(provenance)
                    self.assertTrue(provenance["source_fingerprint"])
                    if "source_sha256" in provenance:
                        self.assertIn(
                            module.__name__.replace(".", "/") + ".py",
                            provenance["source_sha256"],
                        )


if __name__ == "__main__":
    unittest.main()
