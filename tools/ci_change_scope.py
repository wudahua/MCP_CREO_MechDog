"""Conservative PR change-scope classifier for Development checks (DEV-152).

Determines which CI jobs are required for a pull request based on the actual
git diff against the base branch. Unknown paths, unreadable diffs, CI/gate
changes, release metadata, and non-PR events always fall back to the full suite.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

ALL_JOBS = (
    "quality",
    "offline",
    "unit-tests",
    "crosscad-parity",
    "crosscad-l1",
    "crosscad-l2",
)

# Gate-consumed markdown files that must NEVER be treated as pure narrative docs.
GATE_METADATA_DOCS = (
    "README.md",
    "docs/BACKLOG.md",
    "docs/BACKLOG_COMPLETED.md",
    "docs/development/RELEASING.md",
    "docs/development/RELEASE-POSTCHECK-*.md",
    "docs/release-notes/*",
    "docs/validation/*",
)

# CI, dependency, release, packaging, and test infrastructure -> always FULL.
ALWAYS_FULL_PATTERNS = (
    ".github/workflows/checks.yml",
    "requirements*.txt",
    "pyproject.toml",
    ".clang-format",
    ".editorconfig",
    ".gitattributes",
    ".gitignore",
    "version.py",
    "docs/development/style-baseline.json",
    "docs/releases/*",
    "docs/seed_package.json",
    "docs/seed_manifest.json",
    "docs/distribution_evidence.json",
    "seed_library/*",
    "seed_library/**",
    "templates/*",
    "templates/**",
    "tools/package.py",
    "tools/package_seeds.py",
    "tools/release_pipeline.py",
    "tools/test_unit.py",
    "tools/merge_unit_reports.py",
    "tools/dev_check.py",
    "tools/ci_change_scope.py",
    "tools/ci_timing_summary.py",
    "tools/check_release_records.py",
    "tools/check_release_assets.py",
    "tools/check_worktree_clean.py",
    "tools/crosscad_*.py",
    "src/creo_mechdog/**",
    "native/**",
    "tests/**",
    "examples/**",
    "*.py",
)

PR_TEMPLATE_PATTERNS = (
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/PULL_REQUEST_TEMPLATE/*",
)

NOTIFY_WORKFLOW_PATTERNS = (
    ".github/workflows/pr-collab-notify.yml",
    ".github/workflows/pr-collab-event.yml",
    ".github/tests/pr-collab.test.cjs",
)

STANDALONE_TOOL_TESTS: dict[str, tuple[str, ...]] = {
    "tools/check_doc_links.py": ("tests.unit.test_doc_links",),
    "tools/check_doc_drift.py": ("tests.unit.test_doc_drift",),
    "tools/check_backlog_counts.py": ("tests.unit.test_backlog_counts",),
}

DOCS_UNIT_MODULES = (
    "tests.unit.test_doc_links",
    "tests.unit.test_doc_drift",
    "tests.unit.test_backlog_counts",
)


def _norm(path: str) -> str:
    return path.strip().replace("\\", "/").lstrip("./")


def _matches_any(path: str, patterns: tuple[str, ...]) -> bool:
    for pat in patterns:
        if fnmatch.fnmatch(path, pat):
            return True
    return False


def _is_pure_narrative_doc(path: str) -> bool:
    if not path.endswith(".md"):
        return False
    if _matches_any(path, GATE_METADATA_DOCS):
        return False
    if path == "AGENTS.md":
        return True
    if path.startswith("docs/") or path.startswith(".agents/skills/"):
        return True
    return False


def parse_name_status(output: str) -> list[str]:
    """Parse ``git diff --name-status -M`` output, keeping both old and new paths on renames."""
    paths: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0]
        if status.startswith(("R", "C")) and len(parts) >= 3:
            paths.append(_norm(parts[1]))
            paths.append(_norm(parts[2]))
        else:
            paths.append(_norm(parts[1]))
    return sorted(set(p for p in paths if p))


def git_changed_files(base: str, head: str, root: Path = ROOT) -> tuple[list[str], str | None]:
    """Return ``(changed_files, error_message)`` from ``git diff --name-status -M``."""
    if not base or not head:
        return [], "missing base or head revision"
    try:
        proc = subprocess.run(
            ["git", "diff", "--name-status", "-M", f"{base}...{head}"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if proc.returncode != 0:
            proc = subprocess.run(
                ["git", "diff", "--name-status", "-M", base, head],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            if proc.returncode != 0:
                return [], f"git diff failed ({proc.returncode}): {proc.stderr.strip()}"
        return parse_name_status(proc.stdout), None
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"git diff exception: {exc}"


def classify_paths(
    changed_files: list[str],
    *,
    event_name: str = "pull_request",
    mode: str = "enforce",
    diff_error: str | None = None,
    unit_shards: int = 1,
) -> dict[str, Any]:
    """Classify changed paths into conservative required CI jobs and test scope."""
    normalized = sorted(set(_norm(p) for p in changed_files if _norm(p)))
    matched_rules: set[str] = set()
    reasons: list[str] = []
    rec_jobs: set[str] = {"quality"}
    targeted_modules: set[str] = set()
    force_full = False
    creo_live_recommended = False

    if event_name != "pull_request":
        force_full = True
        matched_rules.add("non_pr_event")
        reasons.append(f"event '{event_name}' always requires full validation")

    if diff_error:
        force_full = True
        matched_rules.add("diff_unavailable")
        reasons.append(f"diff unavailable ({diff_error}); falling back to full")
    elif not normalized:
        force_full = True
        matched_rules.add("empty_diff")
        reasons.append("empty changed file list; falling back to full conservatively")

    for path in normalized:
        if _matches_any(path, GATE_METADATA_DOCS):
            force_full = True
            matched_rules.add("release_metadata_doc")
            reasons.append(f"{path}: gate-consumed metadata requires full checks")
        elif _matches_any(path, NOTIFY_WORKFLOW_PATTERNS):
            matched_rules.add("notify_workflow")
            rec_jobs.update({"quality", "offline", "unit-tests"})
            targeted_modules.update(DOCS_UNIT_MODULES)
            reasons.append(
                f"{path}: PR notification workflow requires quality + offline + collab tests"
            )
        elif _matches_any(path, PR_TEMPLATE_PATTERNS):
            matched_rules.add("pr_template")
            rec_jobs.update({"quality", "unit-tests"})
            targeted_modules.update(DOCS_UNIT_MODULES)
            reasons.append(f"{path}: PR template requires doc/template checks")
        elif _is_pure_narrative_doc(path):
            matched_rules.add("pure_narrative_doc")
            rec_jobs.update({"quality", "unit-tests"})
            targeted_modules.update(DOCS_UNIT_MODULES)
        elif path in STANDALONE_TOOL_TESTS:
            matched_rules.add("standalone_tool")
            rec_jobs.update({"quality", "offline", "unit-tests"})
            targeted_modules.update(STANDALONE_TOOL_TESTS[path])
        elif _matches_any(path, ALWAYS_FULL_PATTERNS):
            force_full = True
            if path.startswith("native/"):
                matched_rules.add("native_cpp")
                creo_live_recommended = True
            elif "crosscad" in path:
                matched_rules.add("crosscad")
            elif path.startswith("src/creo_mechdog/"):
                matched_rules.add("mcp_core")
            else:
                matched_rules.add("ci_or_release_infra")
        else:
            force_full = True
            matched_rules.add("unrecognized_path")
            reasons.append(f"{path}: unrecognized path falls back to full")

    if force_full:
        recommended_scope = "full"
        recommended_jobs = list(ALL_JOBS)
        unit_test_mode = "full"
        unit_test_modules: list[str] = []
    elif matched_rules <= {"pure_narrative_doc", "pr_template"}:
        recommended_scope = "docs_only"
        recommended_jobs = [j for j in ALL_JOBS if j in rec_jobs]
        unit_test_mode = "docs"
        unit_test_modules = sorted(targeted_modules)
    else:
        recommended_scope = "targeted"
        recommended_jobs = [j for j in ALL_JOBS if j in rec_jobs]
        unit_test_mode = "targeted"
        unit_test_modules = sorted(targeted_modules)

    if mode == "observe":
        effective_scope = "full"
        effective_jobs = list(ALL_JOBS)
        effective_unit_mode = "full"
        effective_unit_modules: list[str] = []
        reasons.append(
            f"observe mode active: running full suite (would have selected '{recommended_scope}')"
        )
    else:
        effective_scope = recommended_scope
        effective_jobs = recommended_jobs
        effective_unit_mode = unit_test_mode
        effective_unit_modules = unit_test_modules

    effective_shards = (
        max(1, int(unit_shards))
        if effective_unit_mode == "full" and "unit-tests" in effective_jobs
        else 1
    )
    if effective_shards > 1 and "unit-merge" not in effective_jobs:
        idx = effective_jobs.index("unit-tests") + 1
        effective_jobs = [*effective_jobs[:idx], "unit-merge", *effective_jobs[idx:]]

    return {
        "schema_version": 1,
        "event_name": event_name,
        "mode": mode,
        "scope": effective_scope,
        "recommended_scope": recommended_scope,
        "changed_files": normalized,
        "changed_file_count": len(normalized),
        "matched_rules": sorted(matched_rules),
        "required_jobs": effective_jobs,
        "recommended_required_jobs": recommended_jobs,
        "unit_test_mode": effective_unit_mode,
        "unit_test_modules": effective_unit_modules,
        "unit_shard_count": effective_shards,
        "unit_shard_matrix": list(range(effective_shards)),
        "creo_live_recommended": creo_live_recommended,
        "reasons": reasons,
    }


def write_github_outputs(path: Path, decision: dict[str, Any]) -> None:
    req = set(decision["required_jobs"])
    lines = [
        f"scope={decision['scope']}",
        f"recommended_scope={decision['recommended_scope']}",
        f"mode={decision['mode']}",
        f"run_quality={'true' if 'quality' in req else 'false'}",
        f"run_offline={'true' if 'offline' in req else 'false'}",
        f"run_unit_tests={'true' if 'unit-tests' in req else 'false'}",
        f"run_unit_merge={'true' if 'unit-merge' in req else 'false'}",
        f"run_crosscad_parity={'true' if 'crosscad-parity' in req else 'false'}",
        f"run_crosscad_l1={'true' if 'crosscad-l1' in req else 'false'}",
        f"run_crosscad_l2={'true' if 'crosscad-l2' in req else 'false'}",
        f"unit_test_mode={decision['unit_test_mode']}",
        f"unit_test_modules={' '.join(decision['unit_test_modules'])}",
        f"unit_shard_count={decision['unit_shard_count']}",
        f"unit_shard_matrix={json.dumps(decision['unit_shard_matrix'])}",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="", help="Base git ref or SHA")
    parser.add_argument("--head", default="HEAD", help="Head git ref or SHA")
    parser.add_argument(
        "--changed-files",
        nargs="*",
        default=None,
        help="Explicit changed file list (skips git diff; for testing)",
    )
    parser.add_argument(
        "--event-name",
        default="pull_request",
        help="GitHub event name (pull_request, push, workflow_dispatch)",
    )
    parser.add_argument(
        "--mode",
        choices=("observe", "enforce"),
        default="enforce",
        help="observe records recommendation while running full; enforce applies scope",
    )
    parser.add_argument(
        "--unit-shards",
        type=int,
        default=1,
        help="Unit test shard count for full runs (default: 1)",
    )
    parser.add_argument("--output-json", type=Path, default=None)
    parser.add_argument("--github-output", type=Path, default=None)
    args = parser.parse_args(argv)

    diff_error: str | None = None
    if args.changed_files is not None:
        changed = list(args.changed_files)
    elif args.event_name != "pull_request":
        changed = []
    else:
        changed, diff_error = git_changed_files(args.base, args.head, ROOT)

    decision = classify_paths(
        changed,
        event_name=args.event_name,
        mode=args.mode,
        diff_error=diff_error,
        unit_shards=args.unit_shards,
    )
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(
            json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.github_output:
        write_github_outputs(args.github_output, decision)
    print(json.dumps(decision, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
