"""Merge and strictly verify sharded unit-test reports (DEV-152).

Stage 1: merged shard reports are for PR CI speedups only. Official releases
continue to require a single-machine full ``tools/test_unit.py`` run bound via
``build/unit_test_run.json``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import unittest
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
from creo_mechdog import unit_evidence


def _inventory_digest(case_ids: list[str]) -> str:
    return hashlib.sha256("\n".join(case_ids).encode("utf-8")).hexdigest()


def _count_setup_skipped_cases(assigned_case_ids: list[str], skipped: list[Any]) -> int:
    """Count assigned cases skipped via setUpClass/setUpModule (which unittest omits from testsRun)."""
    prefixes: list[str] = []
    for item in skipped:
        label = (
            str(item[0])
            if isinstance(item, (list, tuple)) and item
            else str(item.get("test", "") if isinstance(item, dict) else "")
        )
        for kind in ("setUpClass (", "setUpModule ("):
            if label.startswith(kind) and label.endswith(")"):
                target = label[len(kind) : -1]
                if target:
                    prefixes.append(target + ".")
    if not prefixes:
        return 0
    return sum(1 for cid in assigned_case_ids if any(cid.startswith(p) for p in prefixes))


def load_shard_files(input_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    problems: list[str] = []
    if not input_dir.is_dir():
        return [], [f"shard input directory does not exist: {input_dir}"]
    files = sorted(input_dir.rglob("*.json"))
    if not files:
        return [], [f"no shard JSON files found under {input_dir}"]
    shards: list[dict[str, Any]] = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            problems.append(f"unreadable shard file {path.name}: {exc}")
            continue
        if not isinstance(data, dict) or "shard_index" not in data or "shard_count" not in data:
            problems.append(f"invalid shard schema in {path.name}")
            continue
        data["_file"] = str(path)
        shards.append(data)
    return shards, problems


def merge_shards(
    shards: list[dict[str, Any]],
    *,
    expected_shards: int | None = None,
    reference_inventory: list[str] | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate and merge shard reports; return ``(merged_report, problems)``."""
    problems: list[str] = []
    if not shards:
        return None, ["no shards provided"]

    counts = {s.get("shard_count") for s in shards}
    if len(counts) != 1 or not isinstance(next(iter(counts)), int) or next(iter(counts)) < 1:
        return None, [
            f"inconsistent or invalid shard_count across shards: {sorted(map(str, counts))}"
        ]
    shard_count = int(next(iter(counts)))
    if expected_shards is not None and shard_count != expected_shards:
        problems.append(f"expected {expected_shards} shards, got shard_count={shard_count}")

    seen_indices: Counter[int] = Counter()
    for s in shards:
        idx = s.get("shard_index")
        if not isinstance(idx, int) or not (0 <= idx < shard_count):
            problems.append(f"invalid shard_index {idx!r} for shard_count={shard_count}")
        else:
            seen_indices[idx] += 1

    for idx in range(shard_count):
        if seen_indices[idx] == 0:
            problems.append(f"missing shard_index {idx} of {shard_count}")
        elif seen_indices[idx] > 1:
            problems.append(f"duplicate shard_index {idx} (found {seen_indices[idx]} copies)")
    if problems:
        return None, problems

    ordered = sorted(shards, key=lambda s: int(s["shard_index"]))
    ref = ordered[0]
    ref_version = ref.get("version")
    ref_plan = ref.get("plan_id")
    ref_source = ref.get("source") or {}
    ref_commit = ref_source.get("commit")
    ref_fp = ref_source.get("source_fingerprint")
    ref_inv = ref.get("full_inventory")
    ref_inv_sha = ref.get("full_inventory_sha256")

    if not isinstance(ref_inv, list) or not ref_inv:
        return None, ["shard 0 has empty or missing full_inventory"]
    if _inventory_digest(ref_inv) != ref_inv_sha:
        problems.append("shard 0 full_inventory_sha256 does not match full_inventory")

    for s in ordered[1:]:
        idx = s["shard_index"]
        src = s.get("source") or {}
        if s.get("version") != ref_version:
            problems.append(f"shard {idx} version {s.get('version')!r} != {ref_version!r}")
        if s.get("plan_id") != ref_plan:
            problems.append(f"shard {idx} plan_id {s.get('plan_id')!r} != {ref_plan!r}")
        if src.get("commit") != ref_commit:
            problems.append(f"shard {idx} commit {src.get('commit')!r} != {ref_commit!r}")
        if src.get("source_fingerprint") != ref_fp:
            problems.append(
                f"shard {idx} source_fingerprint {src.get('source_fingerprint')!r} != {ref_fp!r}"
            )
        if s.get("full_inventory_sha256") != ref_inv_sha or s.get("full_inventory") != ref_inv:
            problems.append(f"shard {idx} full_inventory differs from shard 0")

    # Compare assigned cases across all shards with full_inventory by ID + multiplicity.
    expected_counter = Counter(ref_inv)
    if reference_inventory is not None:
        live_counter = Counter(reference_inventory)
        if live_counter != expected_counter:
            missing_live = list((live_counter - expected_counter).elements())[:5]
            extra_live = list((expected_counter - live_counter).elements())[:5]
            problems.append(
                f"shard inventory differs from live discovery "
                f"(live={len(reference_inventory)}, shards={len(ref_inv)}, "
                f"missing={missing_live}, extra={extra_live})"
            )

    assigned_counter: Counter[str] = Counter()
    all_failures: list[list[str]] = []
    all_errors: list[list[str]] = []
    all_skipped: list[dict[str, str]] = []
    all_unexpected: list[str] = []
    module_timings: dict[str, float] = {}
    total_tests_run = 0
    max_shard_duration = 0.0
    sum_shard_duration = 0.0

    for s in ordered:
        idx = s["shard_index"]
        assigned = s.get("assigned_case_ids")
        if not isinstance(assigned, list):
            problems.append(f"shard {idx} missing assigned_case_ids")
            continue
        assigned_counter.update(assigned)
        shard_run = int(s.get("tests_run", 0))
        shard_errors = s.get("errors") or []
        shard_failures = s.get("failures") or []
        shard_skipped = s.get("skipped") or []
        shard_unexpected = s.get("unexpected_successes") or []
        # A worker crash leaves tests_run < len(assigned) with an error entry;
        # setUpClass/setUpModule skips omit their member methods from testsRun.
        # Any other discrepancy with zero errors is a silent drop!
        setup_skipped = _count_setup_skipped_cases(assigned, shard_skipped)
        if shard_run + setup_skipped != len(assigned) and not shard_errors:
            problems.append(
                f"shard {idx} ran {shard_run} tests (+{setup_skipped} setup-skipped) "
                f"but was assigned {len(assigned)} with no recorded error"
            )
        total_tests_run += shard_run
        all_failures.extend(shard_failures)
        all_errors.extend(shard_errors)
        for item in shard_skipped:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                all_skipped.append({"test": str(item[0]), "reason": str(item[1])})
            elif isinstance(item, dict):
                all_skipped.append(
                    {"test": str(item.get("test", "")), "reason": str(item.get("reason", ""))}
                )
        all_unexpected.extend(str(u) for u in shard_unexpected)
        for mod, dur in (s.get("module_timings") or {}).items():
            module_timings[str(mod)] = round(float(dur), 3)
        dur = float(s.get("duration_seconds", 0.0))
        max_shard_duration = max(max_shard_duration, dur)
        sum_shard_duration += dur

    if assigned_counter != expected_counter:
        missing = list((expected_counter - assigned_counter).elements())[:10]
        overlap = list((assigned_counter - expected_counter).elements())[:10]
        problems.append(
            f"assigned case inventory mismatch (expected={sum(expected_counter.values())}, "
            f"assigned={sum(assigned_counter.values())}, missing={missing}, overlap={overlap})"
        )

    all_passed = (
        not problems
        and not all_failures
        and not all_errors
        and not all_unexpected
        and all(bool(s.get("success")) for s in ordered)
    )

    merged = {
        "schema_version": 1,
        "sharded": True,
        "release_eligible": False,
        "shard_count": shard_count,
        "plan_id": ref_plan,
        "version": ref_version,
        "timestamp": time.time(),
        "tests_run": total_tests_run,
        "expected_tests": len(ref_inv),
        "success": all_passed,
        "failures": len(all_failures),
        "errors": len(all_errors),
        "skipped": len(all_skipped),
        "unexpected_successes": len(all_unexpected),
        "failure_details": all_failures,
        "error_details": all_errors,
        "skipped_tests": all_skipped,
        "duration_seconds": round(max_shard_duration, 3),
        "runner_compute_seconds": round(sum_shard_duration, 3),
        "module_timings": module_timings,
        "full_inventory_sha256": ref_inv_sha,
        "source": ref_source,
        "merge_problems": problems,
    }
    return merged, problems


def _discover_live_inventory() -> list[str]:
    import os

    os.environ.setdefault("CREO_MCP_TOOL_PROFILE", "full")
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))

    def _iter(s):
        for item in s:
            if isinstance(item, unittest.TestSuite):
                yield from _iter(item)
            else:
                yield item.id()

    return list(_iter(suite))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Directory containing shard JSON files",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build" / "unit_test_report_merged.json",
        help="Merged report JSON output path",
    )
    parser.add_argument(
        "--expected-shards",
        type=int,
        default=None,
        help="Assert exact shard count",
    )
    parser.add_argument(
        "--verify-inventory",
        action="store_true",
        help="Re-discover tests on this checkout and assert exact ID+multiplicity match",
    )
    args = parser.parse_args(argv)

    shards, load_problems = load_shard_files(args.input)
    if load_problems:
        for p in load_problems:
            print(f"ERROR: {p}", file=sys.stderr)
        return 1

    ref_inv = _discover_live_inventory() if args.verify_inventory else None
    merged, problems = merge_shards(
        shards,
        expected_shards=args.expected_shards,
        reference_inventory=ref_inv,
    )
    if merged is not None:
        unit_evidence.write_json_atomic(args.output, merged)

    if problems:
        print("Shard merge validation FAILED:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1

    assert merged is not None
    print(
        f"Merged {merged['shard_count']} shards: {merged['tests_run']} tests "
        f"(failures={merged['failures']}, errors={merged['errors']}, "
        f"skipped={merged['skipped']}, max_shard={merged['duration_seconds']:.2f}s, "
        f"runner_total={merged['runner_compute_seconds']:.2f}s)",
        file=sys.stderr,
    )
    return 0 if merged["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
