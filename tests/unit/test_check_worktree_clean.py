"""Unit tests for tools/check_worktree_clean.py (R9 offline gate)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))
import check_worktree_clean as cw  # noqa: E402


class WorktreeCleanTests(unittest.TestCase):
    def _git(self, root: Path, *args: str) -> None:
        subprocess.run(
            ["git", "-C", str(root), *args],
            env=dict(os.environ),
            capture_output=True,
            text=True,
            check=True,
        )

    def test_tracked_and_untracked_detection_and_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._git(root, "init")
            self._git(root, "config", "user.email", "test@example.com")
            self._git(root, "config", "user.name", "Test")
            seed = root / "seed_library" / "validation"
            seed.mkdir(parents=True)
            (seed / "sample.json").write_text('{"ok": true}\n', encoding="utf-8")
            self._git(root, "add", ".")
            self._git(root, "commit", "-m", "init")

            self.assertEqual(cw.collect_status(root, include_untracked=True), [])
            (root / "local_note.txt").write_text("pre-existing\n", encoding="utf-8")
            self.assertEqual(cw.collect_status(root, include_untracked=False), [])
            self.assertEqual(len(cw.collect_status(root, include_untracked=True)), 1)

            snap = root / ".git" / "snapshot.json"
            rc = cw.main(["--root", str(root), "--snapshot", str(snap)])
            self.assertEqual(rc, 0)

            # Dirty a tracked seed validation artifact: R9 must catch it.
            (seed / "sample.json").write_text('{"ok": false}\n', encoding="utf-8")
            self.assertEqual(len(cw.collect_status(root, include_untracked=False)), 1)
            self.assertEqual(cw.main(["--root", str(root), "--compare-to", str(snap)]), 1)

            # Restore tracked file and also drop the untracked file -> clean.
            self._git(root, "checkout", "--", "seed_library/validation/sample.json")
            (root / "local_note.txt").unlink()
            self.assertEqual(cw.main(["--root", str(root), "--include-untracked"]), 0)


if __name__ == "__main__":
    unittest.main()
