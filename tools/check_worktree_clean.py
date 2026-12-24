"""Verify that test runs do not leave tracked or unexpected worktree changes (R9).

Usage:
    python tools/check_worktree_clean.py [--include-untracked]
    python tools/check_worktree_clean.py --snapshot <snapshot.json>
    python tools/check_worktree_clean.py --compare-to <snapshot.json> [--include-untracked]

Default (no options): fail when ``git status --porcelain`` has tracked changes.
With ``--include-untracked``: also fail on untracked, non-ignored files (CI clean checkout).
With ``--snapshot`` / ``--compare-to``: record or compare porcelain status against a
pre-test baseline (useful on developer machines with pre-existing untracked files).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def collect_status(root: Path, *, include_untracked: bool = True) -> list[str]:
    cmd = ["git", "-C", str(root), "status", "--porcelain=v1", "--untracked-files=all"]
    # Windows putenv drops empty Git config values after a patched environment
    # is restored. Pass Python's full mapping, including intentional empty strings.
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", check=False, env=dict(os.environ)
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git status failed: {proc.stderr.strip()}")
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if not include_untracked:
        lines = [line for line in lines if not line.startswith("?? ")]
    return sorted(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--include-untracked", action="store_true")
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--compare-to", type=Path)
    args = parser.parse_args(argv)

    root = args.root.resolve()
    current = collect_status(root, include_untracked=True)

    if args.snapshot is not None:
        snap = args.snapshot.resolve()
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_text(
            json.dumps({"root": str(root), "porcelain": current}, ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        print(json.dumps({"snapshot": str(snap), "entry_count": len(current)}))
        return 0

    if args.compare_to is not None:
        baseline = json.loads(args.compare_to.read_text(encoding="utf-8"))["porcelain"]
        added = sorted(set(current) - set(baseline))
        removed = sorted(set(baseline) - set(current))
        # Pre-existing entries are allowed only if they are untracked and unchanged.
        baseline_tracked = {line for line in baseline if not line.startswith("?? ")}
        newly_dirty_tracked = sorted(line for line in added if not line.startswith("?? "))
        ok = not added and not removed
        payload = {
            "ok": ok,
            "added": added,
            "removed": removed,
            "newly_dirty_tracked": newly_dirty_tracked,
            "preexisting_tracked_dirty": sorted(baseline_tracked),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    checked = collect_status(root, include_untracked=args.include_untracked)
    print(json.dumps({"ok": not checked, "changes": checked}, ensure_ascii=False, indent=2))
    return 0 if not checked else 1


if __name__ == "__main__":
    sys.exit(main())
