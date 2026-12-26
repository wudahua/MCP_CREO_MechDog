"""Unit tests for tools/check_doc_drift.py (DEV-142)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_doc_drift  # noqa: E402


class DocDriftTests(unittest.TestCase):
    def test_current_repository_has_no_unknown_ops_in_docs(self) -> None:
        report = check_doc_drift.check_doc_drift(ROOT)
        self.assertTrue(report["consistent"], report["unknown_ops_in_docs"])
        self.assertEqual(report["unknown_ops_in_docs"], [])
        self.assertEqual(report["stale_recipe_summaries"], [])
        self.assertGreater(report["files_scanned"], 0)
        self.assertGreater(report["documented_op_count"], 20)

    def test_stale_recipe_summary_fails_api_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe_dir = root / "src" / "creo_mechdog" / "recipes"
            recipe_dir.mkdir(parents=True)
            (recipe_dir / "index.json").write_text(
                '{"schema_version":"creo-recipes/1.0","recipes":[{"topic":"ir_and_semantic_refs","file":"ir.md","title":"IR","summary":"C1 18-Node legacy creo-ir/1.0 (deprecated, deprecation warning retained per D19)"}]}',
                encoding="utf-8",
            )
            report = check_doc_drift.check_doc_drift(root)
            self.assertFalse(report["consistent"])
            self.assertEqual(len(report["stale_recipe_summaries"]), 3)
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "check_doc_drift.py"), "--root", str(root)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn('"consistent": false', proc.stdout)

    def test_unknown_op_in_recipe_fails_api_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe_dir = root / "src" / "creo_mechdog" / "recipes"
            recipe_dir.mkdir(parents=True)
            (recipe_dir / "bad.md").write_text(
                '# Bad\n\n```json\n{"op": "nonexistent_magic_op"}\n```\n',
                encoding="utf-8",
            )
            report = check_doc_drift.check_doc_drift(root)
            self.assertFalse(report["consistent"])
            self.assertEqual(len(report["unknown_ops_in_docs"]), 1)
            self.assertEqual(report["unknown_ops_in_docs"][0]["op"], "nonexistent_magic_op")

            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "check_doc_drift.py"), "--root", str(root)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn('"consistent": false', proc.stdout)


if __name__ == "__main__":
    unittest.main()
