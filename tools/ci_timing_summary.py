"""Record per-job CI timings, enforce mandatory job results, and render summary (DEV-152)."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

# PR #30 (run 52475413820) baseline sample in seconds; clearly labeled as a single sample.
PR30_BASELINE_SECONDS: dict[str, float] = {
    "install": 24.0,
    "style_offline_unit": 289.0,
    "crosscad_l1": 74.0,
    "crosscad_l2": 71.0,
    "overall_wait": 503.0,
}

JOB_DISPLAY_ORDER = (
    "scope",
    "quality",
    "offline",
    "unit-tests",
    "unit-merge",
    "crosscad-parity",
    "crosscad-l1",
    "crosscad-l2",
)


def _parse_iso_epoch(value: str | float | int | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.timestamp()
    except ValueError:
        return None


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evaluate_required_jobs(
    needs_map: dict[str, dict[str, Any]],
    required_jobs: list[str],
) -> tuple[bool, list[str]]:
    """Verify every required job ran and succeeded; never allow accidental skips."""
    problems: list[str] = []
    required_set = set(required_jobs)
    for job in required_jobs:
        info = needs_map.get(job)
        if not isinstance(info, dict):
            problems.append(f"required job '{job}' is missing from workflow needs")
            continue
        result = info.get("result")
        if result != "success":
            problems.append(f"required job '{job}' did not succeed (result={result!r})")
    for job, info in sorted(needs_map.items()):
        if job in required_set or not isinstance(info, dict):
            continue
        result = info.get("result")
        if result not in {"success", "skipped"}:
            problems.append(f"optional job '{job}' failed or was cancelled (result={result!r})")
    return (not problems), problems


def load_timings(timings_dir: Path | None) -> list[dict[str, Any]]:
    if timings_dir is None or not timings_dir.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(timings_dir.rglob("*.json")):
        try:
            data = _load_json(path)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and "job" in data:
            records.append(data)
    return records


def _format_seconds(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.1f}s"


def _format_delta(current: float | None, baseline: float | None) -> str:
    if current is None or baseline is None:
        return "—"
    diff = current - baseline
    pct = (diff / baseline * 100.0) if baseline else 0.0
    sign = "+" if diff > 0 else ""
    return f"{sign}{diff:.1f}s ({sign}{pct:.1f}%)"


def build_summary(
    *,
    needs_map: dict[str, dict[str, Any]],
    scope_data: dict[str, Any] | None,
    timings: list[dict[str, Any]],
    unit_report: dict[str, Any] | None,
    workflow_started_at: float | None,
    now_epoch: float | None = None,
) -> dict[str, Any]:
    now = time.time() if now_epoch is None else now_epoch
    required_jobs: list[str]
    if scope_data and isinstance(scope_data.get("required_jobs"), list):
        required_jobs = [str(j) for j in scope_data["required_jobs"]]
        if "scope" in needs_map and "scope" not in required_jobs:
            required_jobs = ["scope", *required_jobs]
    else:
        required_jobs = [j for j in JOB_DISPLAY_ORDER if j in needs_map]

    passed, problems = evaluate_required_jobs(needs_map, required_jobs)

    # Aggregate runner compute time separately from user wall-clock wait time.
    runner_total_s = 0.0
    install_total_s = 0.0
    by_job: dict[str, list[dict[str, Any]]] = {}
    earliest_start: float | None = workflow_started_at
    latest_finish: float | None = None
    for rec in timings:
        job_name = str(rec.get("job", "unknown"))
        by_job.setdefault(job_name, []).append(rec)
        dur = rec.get("duration_seconds")
        if isinstance(dur, (int, float)):
            runner_total_s += float(dur)
        phases = rec.get("phases") or {}
        if isinstance(phases.get("install_seconds"), (int, float)):
            install_total_s += float(phases["install_seconds"])
        s = _parse_iso_epoch(rec.get("started_at"))
        f = _parse_iso_epoch(rec.get("finished_at"))
        if s is not None and (earliest_start is None or s < earliest_start):
            earliest_start = s
        if f is not None and (latest_finish is None or f > latest_finish):
            latest_finish = f

    wall_clock_s: float | None = None
    if earliest_start is not None:
        end = max(latest_finish or now, now)
        wall_clock_s = max(0.0, round(end - earliest_start, 2))

    # Extract slowest modules if available from unit_report or timing records.
    slowest_modules: list[dict[str, Any]] = []
    if unit_report and isinstance(unit_report.get("module_timings"), dict):
        items = sorted(
            unit_report["module_timings"].items(),
            key=lambda kv: float(kv[1]),
            reverse=True,
        )[:10]
        slowest_modules = [{"module": k, "seconds": round(float(v), 2)} for k, v in items]

    return {
        "passed": passed,
        "problems": problems,
        "scope": scope_data.get("scope") if scope_data else "unknown",
        "scope_mode": scope_data.get("mode") if scope_data else "unknown",
        "required_jobs": required_jobs,
        "job_results": {
            job: (info.get("result") if isinstance(info, dict) else "missing")
            for job, info in sorted(needs_map.items())
        },
        "wall_clock_seconds": wall_clock_s,
        "runner_compute_seconds": round(runner_total_s, 2),
        "install_total_seconds": round(install_total_s, 2),
        "jobs_timing": by_job,
        "unit_summary": (
            {
                "tests_run": unit_report.get("tests_run"),
                "failures": unit_report.get("failures"),
                "errors": unit_report.get("errors"),
                "skipped": unit_report.get("skipped"),
                "duration_seconds": unit_report.get("duration_seconds"),
                "sharded": unit_report.get("sharded", False),
                "shard_count": unit_report.get("shard_count", 1),
                "source_fingerprint": (unit_report.get("source") or {}).get("source_fingerprint"),
            }
            if unit_report
            else None
        ),
        "slowest_modules": slowest_modules,
    }


def render_markdown(summary: dict[str, Any]) -> str:
    lines: list[str] = []
    verdict = "PASS" if summary["passed"] else "FAIL"
    lines.append(f"## Development Checks Summary ({verdict})")
    lines.append("")
    lines.append(f"- **Scope**: `{summary['scope']}` (mode: `{summary['scope_mode']}`)")
    lines.append(
        f"- **Wall-clock wait**: {_format_seconds(summary['wall_clock_seconds'])} "
        f"| **Runner compute total**: {_format_seconds(summary['runner_compute_seconds'])}"
    )
    if summary.get("unit_summary"):
        u = summary["unit_summary"]
        lines.append(
            f"- **Unit tests**: {u['tests_run']} run, {u['failures']} fail, "
            f"{u['errors']} err, {u['skipped']} skipped "
            f"(shards={u['shard_count']}, fingerprint=`{str(u['source_fingerprint'] or '')[:12]}`)"
        )
    if summary["problems"]:
        lines.append("")
        lines.append("### Gate Failures")
        for problem in summary["problems"]:
            lines.append(f"- {problem}")

    lines.append("")
    lines.append("### Per-Job Status & Timing")
    lines.append("| Job | Required | Result | Install | Exec | Total (Runner) |")
    lines.append("| --- | :---: | :---: | ---: | ---: | ---: |")
    required_set = set(summary["required_jobs"])
    all_jobs = list(dict.fromkeys([*JOB_DISPLAY_ORDER, *summary["job_results"].keys()]))
    for job in all_jobs:
        if job not in summary["job_results"] and job not in required_set:
            continue
        req = "yes" if job in required_set else "no"
        res = summary["job_results"].get(job, "missing")
        recs = summary["jobs_timing"].get(job, [])
        if recs:
            inst = sum(float((r.get("phases") or {}).get("install_seconds", 0.0)) for r in recs)
            exe = sum(float((r.get("phases") or {}).get("run_seconds", 0.0)) for r in recs)
            tot = sum(float(r.get("duration_seconds", 0.0)) for r in recs)
            inst_s = _format_seconds(inst) if inst > 0 else "—"
            exe_s = _format_seconds(exe) if exe > 0 else "—"
            tot_s = _format_seconds(tot)
        else:
            inst_s = exe_s = tot_s = "—"
        lines.append(f"| `{job}` | {req} | `{res}` | {inst_s} | {exe_s} | {tot_s} |")

    lines.append("")
    lines.append("### Comparison vs PR #30 Sample (503s)")
    lines.append("| Stage | PR #30 Sample | Current Run | Delta |")
    lines.append("| --- | ---: | ---: | ---: |")

    def _job_max(name: str) -> float | None:
        recs = summary["jobs_timing"].get(name, [])
        if not recs:
            return None
        return max(float(r.get("duration_seconds", 0.0)) for r in recs)

    l1_cur = _job_max("crosscad-l1")
    l2_cur = _job_max("crosscad-l2")
    unit_cur = _job_max("unit-tests")
    wall_cur = summary["wall_clock_seconds"]
    lines.append(f"| Unit tests (max shard) | — | {_format_seconds(unit_cur)} | — |")
    lines.append(
        f"| CrossCAD L1 | {_format_seconds(PR30_BASELINE_SECONDS['crosscad_l1'])} "
        f"| {_format_seconds(l1_cur)} | {_format_delta(l1_cur, PR30_BASELINE_SECONDS['crosscad_l1'])} |"
    )
    lines.append(
        f"| CrossCAD L2 | {_format_seconds(PR30_BASELINE_SECONDS['crosscad_l2'])} "
        f"| {_format_seconds(l2_cur)} | {_format_delta(l2_cur, PR30_BASELINE_SECONDS['crosscad_l2'])} |"
    )
    lines.append(
        f"| Overall wait | {_format_seconds(PR30_BASELINE_SECONDS['overall_wait'])} "
        f"| {_format_seconds(wall_cur)} | {_format_delta(wall_cur, PR30_BASELINE_SECONDS['overall_wait'])} |"
    )

    if summary["slowest_modules"]:
        lines.append("")
        lines.append("### Slowest Unit Modules (Top 10)")
        lines.append("| Module | Duration |")
        lines.append("| --- | ---: |")
        for item in summary["slowest_modules"]:
            lines.append(f"| `{item['module']}` | {item['seconds']:.2f}s |")

    return "\n".join(lines) + "\n"


def _cmd_record(args: argparse.Namespace) -> int:
    started = _parse_iso_epoch(args.started_at)
    finished = _parse_iso_epoch(args.finished_at) or time.time()
    duration = (
        args.duration_seconds
        if args.duration_seconds is not None
        else (round(max(0.0, finished - started), 3) if started is not None else 0.0)
    )
    phases: dict[str, float] = {}
    if args.install_seconds is not None:
        phases["install_seconds"] = round(args.install_seconds, 3)
    if args.run_seconds is not None:
        phases["run_seconds"] = round(args.run_seconds, 3)
    if args.upload_seconds is not None:
        phases["upload_seconds"] = round(args.upload_seconds, 3)
    payload = {
        "schema_version": 1,
        "job": args.job,
        "shard_index": args.shard_index,
        "started_at": started,
        "finished_at": finished,
        "duration_seconds": round(duration, 3),
        "phases": phases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return 0


def _cmd_summarize(args: argparse.Namespace) -> int:
    if args.needs_file is not None:
        needs_map = _load_json(args.needs_file)
    elif args.needs_json:
        needs_map = json.loads(args.needs_json)
    else:
        needs_map = {}

    scope_data = (
        _load_json(args.scope_json) if args.scope_json and args.scope_json.is_file() else None
    )
    timings = load_timings(args.timings_dir)
    unit_report = (
        _load_json(args.unit_report) if args.unit_report and args.unit_report.is_file() else None
    )
    wf_started = _parse_iso_epoch(args.workflow_started_at)
    summary = build_summary(
        needs_map=needs_map,
        scope_data=scope_data,
        timings=timings,
        unit_report=unit_report,
        workflow_started_at=wf_started,
    )
    md = render_markdown(summary)
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.github_summary:
        args.github_summary.parent.mkdir(parents=True, exist_ok=True)
        with args.github_summary.open("a", encoding="utf-8") as handle:
            handle.write(md)
    print(md)
    return 0 if summary["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    rec = sub.add_parser("record", help="Write a per-job timing record JSON")
    rec.add_argument("--job", required=True)
    rec.add_argument("--output", type=Path, required=True)
    rec.add_argument("--shard-index", type=int, default=None)
    rec.add_argument("--started-at", default=None)
    rec.add_argument("--finished-at", default=None)
    rec.add_argument("--duration-seconds", type=float, default=None)
    rec.add_argument("--install-seconds", type=float, default=None)
    rec.add_argument("--run-seconds", type=float, default=None)
    rec.add_argument("--upload-seconds", type=float, default=None)
    rec.set_defaults(func=_cmd_record)

    summ = sub.add_parser("summarize", help="Enforce required jobs and render CI summary")
    summ.add_argument("--needs-json", default=None)
    summ.add_argument("--needs-file", type=Path, default=None)
    summ.add_argument("--scope-json", type=Path, default=None)
    summ.add_argument("--timings-dir", type=Path, default=None)
    summ.add_argument("--unit-report", type=Path, default=None)
    summ.add_argument("--workflow-started-at", default=None)
    summ.add_argument("--output-json", type=Path, default=None)
    summ.add_argument("--github-summary", type=Path, default=None)
    summ.set_defaults(func=_cmd_summarize)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
