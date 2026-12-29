"""Check language regressions against reviewed debt, then run Windows unit tests."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import runpy
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/development/style-baseline.json")
CONFIG_FILES = ("pyproject.toml", ".clang-format", "requirements-dev.txt")
DEFAULT_UNIT_TIMEOUT_SECONDS = 900
DEFAULT_OFFLINE_TIMEOUT_SECONDS = 240
# Independent acceptance scripts that must keep passing offline (no Creo, no
# network). BUG-138: their tool-count assertions used to be hard-coded and were
# never covered by any gate, so they rotted silently across versions. Each entry
# is (display name, argv relative to the repo root).
OFFLINE_ACCEPTANCE_SCRIPTS = (
    ("test_update_check", ["tools/test_update_check.py", "--network-failure"]),
    ("test_model_reconciliation", ["tools/test_model_reconciliation.py", "--offline"]),
    ("test_mcp", ["tools/test_mcp.py", "--offline"]),
)


def positive_seconds(text: str) -> int:
    """Parse a positive integer second budget, rejecting everything else."""
    try:
        seconds = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"must be a positive integer number of seconds: {text!r}"
        ) from None
    if seconds <= 0:
        raise argparse.ArgumentTypeError(f"must be a positive number of seconds: {seconds}")
    return seconds


def read_source(path: Path) -> str:
    """Normalize checkout line endings so Windows Git settings do not alter the baseline."""
    return path.read_text(encoding="utf-8-sig")


def source_hash(path: Path) -> str:
    return hashlib.sha256(read_source(path).encode("utf-8")).hexdigest()


def command(args: list[str], *, cwd: Path, accepted: tuple[int, ...] = (0,)) -> str:
    result = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode not in accepted:
        raise RuntimeError(f"Command failed ({result.returncode}): {args}\n{result.stderr}")
    return result.stdout


def lint_entries(diagnostics: list[dict], root: Path) -> list[dict]:
    entries: Counter[tuple[str, str, str, str]] = Counter()
    for item in diagnostics:
        code = item.get("code")
        if not code or code == "invalid-syntax":
            raise RuntimeError("Python syntax errors cannot be accepted into the style baseline")
        path = Path(item["filename"]).resolve()
        relative = path.relative_to(root.resolve()).as_posix()
        lines = read_source(path).splitlines()
        row = item["location"]["row"]
        context = lines[row - 1].strip() if 1 <= row <= len(lines) else ""
        entries[(relative, code, item["message"], context)] += 1
    return [
        {"path": path, "code": code, "message": message, "source": context, "count": count}
        for (path, code, message, context), count in sorted(entries.items())
    ]


def tracked_relative_paths(root: Path) -> set[str] | None:
    """Return Git-tracked POSIX relative paths, or ``None`` outside a Git root."""
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return {name for name in proc.stdout.split("\0") if name}


def collect_styles(root: Path) -> dict:
    # Import lazily: guard tests can run without launching a formatter or Creo.
    from clang_format import get_executable

    root = root.resolve()
    tracked = tracked_relative_paths(root)

    def is_tracked(path: Path) -> bool:
        if tracked is None:
            return True
        try:
            rel = path.resolve().relative_to(root).as_posix()
        except ValueError:
            return False
        return rel in tracked

    tool_versions = {name: importlib.metadata.version(name) for name in ("ruff", "clang-format")}
    for line in (root / "requirements-dev.txt").read_text(encoding="utf-8").splitlines():
        if "==" in line:
            name, expected = line.strip().split("==", 1)
            if name in tool_versions and tool_versions[name] != expected:
                raise RuntimeError(f"Install requirements-dev.txt: {name} must be {expected}")
    ruff = [sys.executable, "-m", "ruff"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        lint_future = pool.submit(
            command, ruff + ["check", ".", "--output-format", "json"], cwd=root, accepted=(0, 1)
        )
        format_future = pool.submit(
            command,
            ruff + ["format", "--check", "--output-format", "json", "."],
            cwd=root,
            accepted=(0, 1),
        )
        show_future = pool.submit(command, ruff + ["check", "--show-files", "."], cwd=root)
        lint = [
            item for item in json.loads(lint_future.result()) if is_tracked(Path(item["filename"]))
        ]
        formatted = [
            item
            for item in json.loads(format_future.result())
            if is_tracked(Path(item["filename"]))
        ]
        python_lines = show_future.result().splitlines()

    formatting = {}
    for item in formatted:
        path = Path(item["filename"]).resolve()
        formatting[path.relative_to(root).as_posix()] = source_hash(path)
    python_files = [
        Path(line).resolve() for line in python_lines if line.strip() and is_tracked(Path(line))
    ]
    cpp_files = sorted(
        path
        for path in (root / "native").rglob("*")
        if path.suffix in {".cpp", ".h", ".hpp", ".c", ".cxx"}
        and "third_party" not in path.relative_to(root / "native").parts
        and is_tracked(path)
    )
    clang_format_bin = get_executable("clang-format")

    def cpp_unformatted(path: Path) -> tuple[Path, bool]:
        rendered = command(
            [clang_format_bin, "--style=file", "--fallback-style=none", str(path)],
            cwd=root,
        )
        return path, rendered != read_source(path)

    with ThreadPoolExecutor(max_workers=min(16, (os.cpu_count() or 4))) as pool:
        for path, mismatched in pool.map(cpp_unformatted, cpp_files):
            if mismatched:
                formatting[path.relative_to(root).as_posix()] = source_hash(path)
    source = hashlib.sha256()
    for path in sorted(python_files + cpp_files):
        source.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        source.update(source_hash(path).encode("ascii") + b"\n")
    return {
        "schema_version": 1,
        "tool_versions": tool_versions,
        "configuration": {name: source_hash(root / name) for name in CONFIG_FILES},
        "lint": lint_entries(lint, root),
        "unformatted": dict(sorted(formatting.items())),
        "cpp_files_checked": len(cpp_files),
        "python_files_checked": len(python_files),
        "source_sha256": source.hexdigest(),
    }


def lint_counter(entries: list[dict]) -> Counter:
    return Counter(
        {
            (item["path"], item["code"], item["message"], item["source"]): item["count"]
            for item in entries
        }
    )


def regressions(current: dict, baseline: dict) -> list[str]:
    errors = []
    for key in ("schema_version", "tool_versions", "configuration"):
        if current[key] != baseline.get(key):
            errors.append(f"Baseline {key} differs; review the change before updating the baseline")
    for (path, code, message, context), count in (
        lint_counter(current["lint"]) - lint_counter(baseline.get("lint", []))
    ).items():
        errors.append(f"{path}: {code} {message} ({count} new): {context}")
    for path, digest in current["unformatted"].items():
        if baseline.get("unformatted", {}).get(path) != digest:
            errors.append(f"{path}: new or changed file must pass its formatter")
    return errors


def git_state(root: Path) -> dict:
    from creo_mechdog.source_provenance import local_provenance

    evidence = local_provenance(root)
    return {
        "commit": evidence["commit"],
        "dirty": evidence["dirty"],
        "git_status": evidence["git_status"],
    }


def save_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_offline_acceptance(
    root: Path, timeout_seconds: int = DEFAULT_OFFLINE_TIMEOUT_SECONDS
) -> dict:
    """Run independent acceptance scripts in their offline, no-Creo mode.

    Returns a per-script result dict; failures (non-zero exit or timeout) are
    recorded with tail output so the gate report is self-diagnosing. The caller
    decides whether to fail the overall check.
    """
    results: dict = {}
    for name, rel_args in OFFLINE_ACCEPTANCE_SCRIPTS:
        started = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, *rel_args],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            results[name] = {
                "status": "timed_out",
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }
            break
        entry = {
            "status": "passed" if proc.returncode == 0 else "failed",
            "exit_code": proc.returncode,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
        if proc.returncode:
            entry["stdout_tail"] = proc.stdout[-2000:]
            entry["stderr_tail"] = proc.stderr[-4000:]
        results[name] = entry
        if proc.returncode:
            break
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict", action="store_true", help="Reject all debt, ignoring the baseline"
    )
    parser.add_argument("--skip-unit", action="store_true", help="Skip unit validation stage")
    parser.add_argument(
        "--skip-style", action="store_true", help="Skip Ruff and clang-format style checks"
    )
    parser.add_argument(
        "--skip-offline", action="store_true", help="Skip offline acceptance scripts"
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Output JSON report path (default: build/development_check.json)",
    )
    parser.add_argument(
        "--unit-timeout-seconds",
        type=positive_seconds,
        default=DEFAULT_UNIT_TIMEOUT_SECONDS,
        help="Positive unit-test budget in seconds (default: %(default)s)",
    )
    parser.add_argument(
        "--write-baseline", action="store_true", help="Explicit reviewed debt snapshot"
    )
    parser.add_argument("--reason", help="Work-item ID and rationale for a baseline change")
    parser.add_argument("--work-item", help="Work-item ID for this validation run")
    args = parser.parse_args(argv)
    if args.write_baseline and (not args.reason or not args.reason.strip()):
        parser.error("--write-baseline requires --reason with the work-item ID and rationale")
    if args.write_baseline and args.strict:
        parser.error("--write-baseline cannot be combined with --strict")
    if args.write_baseline and args.skip_style:
        parser.error("--write-baseline cannot be combined with --skip-style")
    run_started = time.monotonic()
    stage_timings: dict[str, float] = {}
    report = {
        "work_item": args.work_item,
        "version": runpy.run_path(str(ROOT / "version.py"))["VERSION"],
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {"os": platform.system(), "python": platform.python_version()},
        "source": git_state(ROOT),
        "native_validation": "not_run",
        "offline_acceptance": "not_run",
        "unit_tests": "not_run",
        "unit_test_timeout_seconds": args.unit_timeout_seconds,
        "stage_timings_seconds": stage_timings,
        "success": False,
    }
    # DEV-129: a failing stage is recorded, never a short-circuit. Style
    # regressions or an offline-acceptance failure used to raise before the
    # unit stage, leaving unit_tests="not_run" on CI so one style regression
    # hid every later signal. Every stage runs and report["error"] aggregates
    # all stage verdicts; any failure keeps the exit code at 1.
    stage_errors: list[str] = []
    try:
        if not args.skip_style:
            style_started = time.monotonic()
            current = collect_styles(ROOT)
            stage_timings["style"] = round(time.monotonic() - style_started, 3)
            report["style_summary"] = {
                "lint_findings": sum(item["count"] for item in current["lint"]),
                "unformatted_files": len(current["unformatted"]),
                "cpp_files_checked": current["cpp_files_checked"],
                "python_files_checked": current["python_files_checked"],
            }
            report["source"]["checked_source_sha256"] = current["source_sha256"]
            report["tools"] = current["tool_versions"]
            report["configuration"] = current["configuration"]
            if args.write_baseline:
                baseline = {
                    **current,
                    "reason": args.reason,
                    "timestamp_utc": report["timestamp_utc"],
                    "source": report["source"],
                }
                save_json(ROOT / BASELINE, baseline)
                report["baseline_written"] = True
            elif args.strict:
                if current["lint"] or current["unformatted"]:
                    stage_errors.append(
                        "Strict style checks failed; see style_summary for remaining debt"
                    )
            else:
                baseline = json.loads((ROOT / BASELINE).read_text(encoding="utf-8"))
                errors = regressions(current, baseline)
                if errors:
                    report["regressions"] = errors
                    stage_errors.append(
                        f"{len(errors)} style regression(s); see build/development_check.json"
                    )
        # Offline gate (BUG-138): independent acceptance scripts run without Creo
        # or network so their tool-count consistency assertions cannot rot across
        # versions. Runs unless --skip-offline is explicitly requested.
        if not args.skip_offline:
            offline_started = time.monotonic()
            report["offline_acceptance"] = run_offline_acceptance(ROOT)
            stage_timings["offline_acceptance"] = round(time.monotonic() - offline_started, 3)
            failed = [
                name
                for name, entry in report["offline_acceptance"].items()
                if entry.get("status") != "passed"
            ]
            if failed:
                detail = report["offline_acceptance"][failed[0]]
                stage_errors.append(
                    f"Offline acceptance failed for {', '.join(failed)}; "
                    f"see build/development_check.json. stderr tail: "
                    f"{detail.get('stderr_tail', '')}"
                )
        if not args.skip_unit:
            if os.name != "nt":
                stage_errors.append("Run unit validation on Windows; --skip-unit is styles only")
            else:
                report["unit_tests"] = "running"
                unit_started = time.monotonic()
                try:
                    result = subprocess.run(
                        [sys.executable, str(ROOT / "tools/test_unit.py")],
                        cwd=ROOT,
                        timeout=args.unit_timeout_seconds,
                    )
                except subprocess.TimeoutExpired:
                    stage_timings["unit_tests"] = round(time.monotonic() - unit_started, 3)
                    report["unit_tests"] = "timed_out"
                    stage_errors.append("Unit validation timed out")
                else:
                    stage_timings["unit_tests"] = round(time.monotonic() - unit_started, 3)
                    report["unit_tests"] = "passed" if result.returncode == 0 else "failed"
                    if result.returncode:
                        stage_errors.append("Unit validation failed")
        report["success"] = not stage_errors
    except (OSError, ValueError, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        stage_errors.append(str(exc))
    stage_timings["total"] = round(time.monotonic() - run_started, 3)
    if stage_errors:
        report["error"] = "; ".join(stage_errors)
    report_path = args.report if args.report is not None else ROOT / "build/development_check.json"
    if not report_path.is_absolute():
        report_path = ROOT / report_path
    save_json(report_path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
