"""Run the full offline suite and publish release evidence from the parent only."""

import argparse
import hashlib
import io
import multiprocessing
import os
import sys
import time
import traceback
import unittest
import uuid
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path

# Discovery and spawned workers both need the legacy full tool surface.
os.environ.setdefault("CREO_MCP_TOOL_PROFILE", "full")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from creo_mechdog import unit_evidence
from creo_mechdog.source_provenance import local_provenance
from creo_mechdog.unit_report import build_unit_report
from version import VERSION

# DEV-150 Windows baseline, longest first. Guarded runs use private temp roots.
HEAVY_MODULES_FIRST = (
    "unit.test_setup_native_stderr",
    "unit.test_reconciliation_mcp",
    "unit.test_guarded_live_run",
    "unit.test_adoption",
    "unit.test_release_integrity",
    "unit.test_stdio_lifecycle",
    "unit.test_setup_prerequisite_stderr",
    "unit.test_model_registry",
    "test_creo_startup",
    "unit.test_job_query_protocol",
    "unit.test_release_package_stage",
    "tests.test_creo_startup",
    "unit.test_release_package_default",
    # Avoid simultaneous venv creation and the initial full checkout copies.
    "test_installation_validation",
    "unit.test_dev040_blackbox_fixture",
    "unit.test_toolkit_channel",
    "tests.unit.test_toolkit_channel",
)
SERIAL_MODULES = {
    "unit.test_unit_evidence",
    "unit.test_v068_perf_and_compact",
    "unit.test_feat113_query_index",
    "unit.test_worker_daemon",
    "unit.test_window_observations",
}

# Measured Windows CI/local weights (seconds) for deterministic LPT shard balancing.
MODULE_WEIGHT_HINTS: dict[str, float] = {
    "unit.test_model_registry": 46.0,
    "unit.test_reconciliation_mcp": 36.0,
    "test_installation_validation": 30.0,
    "unit.test_adoption": 28.0,
    "tests.test_creo_startup": 26.0,
    "test_creo_startup": 25.0,
    "unit.test_stdio_lifecycle": 25.0,
    "unit.test_job_query_protocol": 24.0,
    "unit.test_guarded_live_run": 24.0,
    "unit.test_file_adoption": 24.0,
    "unit.test_release_integrity": 23.0,
    "unit.test_setup_prerequisite_stderr": 22.0,
    "unit.test_release_package_stage": 21.0,
    "unit.test_setup_native_stderr": 20.0,
    "unit.test_release_package_default": 16.0,
    "unit.test_dev040_blackbox_fixture": 14.0,
    "unit.test_toolkit_channel": 12.0,
    "tests.unit.test_toolkit_channel": 12.0,
}


def inventory_case_ids(suite: unittest.TestSuite) -> list[str]:
    """Return every discovered case ID in discovery order, keeping duplicates and loader errors."""
    return [case.id() for case in iter_cases(suite)]


def inventory_digest(case_ids: list[str]) -> str:
    payload = "\n".join(case_ids).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def partition_modules(
    modules: dict[str, unittest.TestSuite],
    shard_count: int,
) -> list[list[str]]:
    """Deterministically partition modules across ``shard_count`` shards via LPT bin-packing."""
    if shard_count < 1:
        raise ValueError("shard_count must be positive")
    if shard_count == 1:
        return [list(modules.keys())]
    # Weight each module by historical hint or case count, tie-breaking by module name.
    weighted: list[tuple[float, str]] = []
    for name, suite in modules.items():
        case_count = sum(1 for _ in iter_cases(suite))
        weight = MODULE_WEIGHT_HINTS.get(name, max(1.0, case_count * 0.05))
        weighted.append((weight, name))
    weighted.sort(key=lambda item: (-item[0], item[1]))

    bins: list[list[str]] = [[] for _ in range(shard_count)]
    loads = [0.0] * shard_count
    for weight, name in weighted:
        idx = min(range(shard_count), key=lambda i: (loads[i], i))
        bins[idx].append(name)
        loads[idx] += weight

    # Preserve original discovery order inside each shard for deterministic output.
    order = {name: i for i, name in enumerate(modules)}
    for shard in bins:
        shard.sort(key=lambda name: order[name])
    return bins


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    default = min(8, max(2, (os.cpu_count() or 4) - 2))
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=os.environ.get("CREO_MCP_UNIT_JOBS", default),
        help="Worker count (1 runs serially, default from CREO_MCP_UNIT_JOBS or CPU count)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument(
        "--shard-index",
        type=int,
        default=0,
        help="Zero-based shard index when splitting across multiple runners",
    )
    parser.add_argument(
        "--shard-count",
        type=int,
        default=1,
        help="Total number of shards (1 runs the full suite and writes release evidence)",
    )
    parser.add_argument(
        "--shard-output",
        type=Path,
        default=None,
        help="Output path for shard JSON (default: build/shards/shard_<idx>_of_<count>.json)",
    )
    parser.add_argument(
        "--plan-id",
        default=None,
        help="Shared CI run/plan identifier bound into shard reports",
    )
    parser.add_argument(
        "--modules",
        nargs="+",
        default=None,
        help="Run only specific test module names (PR targeted mode; never writes release evidence)",
    )
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.shard_count < 1:
        parser.error("--shard-count must be positive")
    if not (0 <= args.shard_index < args.shard_count):
        parser.error("--shard-index must satisfy 0 <= shard-index < shard-count")
    if args.modules and args.shard_count > 1:
        parser.error("--modules cannot be combined with --shard-count > 1")
    return args


def iter_cases(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from iter_cases(test)
        else:
            yield test


def group_modules(suite):
    # Keep every discovered case, including duplicates and loader errors.
    # Reloading by module name can add imported TestCases a second time.
    modules = {}
    for case in iter_cases(suite):
        name = type(case).__module__
        if name not in modules:
            modules[name] = unittest.TestSuite()
        modules[name].addTest(case)
    return modules


def run_module(name, suite, verbose):
    started = time.monotonic()
    stream = io.StringIO()
    if verbose:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    else:
        result = unittest.TestResult()
        # Protocol clients may retain stderr.fileno() across modules.
        # Keep stderr live for the full worker lifetime.
        with redirect_stdout(stream):
            suite.run(result)
    return {
        "module": name,
        "elapsed_s": time.monotonic() - started,
        "tests_run": result.testsRun,
        "failures": [(str(test), tb) for test, tb in result.failures],
        "errors": [(str(test), tb) for test, tb in result.errors],
        "skipped": [(str(test), reason) for test, reason in result.skipped],
        "unexpected": [str(test) for test in result.unexpectedSuccesses],
        "output": stream.getvalue() if verbose or not result.wasSuccessful() else "",
    }


def init_worker(tests_dir):
    # Discovery imports can prepend tools/live_tests, which also contains
    # test_creo_startup.py. Restore discovery precedence before resolving case IDs.
    sys.path.insert(0, tests_dir)


def run_discovered(name, case_ids, verbose):
    # IsolatedAsyncioTestCase instances contain an unpicklable Context.
    # Resolve each discovered ID, preserving order and multiplicity.
    suite = unittest.TestLoader().loadTestsFromNames(case_ids)
    if [case.id() for case in iter_cases(suite)] != case_ids:
        raise RuntimeError(f"{name}: discovered test IDs changed in worker: {suite}")
    return run_module(name, suite, verbose)


def run_parallel(modules, jobs, verbose):
    # unittest.loader holds synthetic import failures and skips. Their
    # exceptions need not pickle, so run these original objects locally.
    parallel = [m for m in modules if m not in SERIAL_MODULES and m != "unittest.loader"]
    if jobs == 1 or len(modules) == 1 or not parallel:
        return {}
    priority = {name: i for i, name in enumerate(HEAVY_MODULES_FIRST)}
    parallel.sort(key=lambda name: priority.get(name, len(priority)))
    results = {}
    with ProcessPoolExecutor(
        max_workers=jobs,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=init_worker,
        initargs=(str(ROOT / "tests"),),
    ) as pool:
        pending = {
            name: pool.submit(run_discovered, name, [case.id() for case in modules[name]], verbose)
            for name in parallel
        }
        for name, future in pending.items():
            error = future.exception()
            if error is None:
                results[name] = future.result()
            else:
                # Count a serialization or worker failure without claiming its tests ran.
                results[name] = dict(
                    module=name,
                    elapsed_s=0,
                    tests_run=0,
                    failures=[],
                    errors=[(name, "".join(traceback.format_exception(error)))],
                    skipped=[],
                    unexpected=[],
                    output="",
                )
    return results


def run_modules(modules, jobs, verbose=False):
    results = run_parallel(modules, jobs, verbose)
    # Pool shutdown is a barrier. Merge in discovery order so skipped_tests
    # stays identical even when completion order changes.
    total = unittest.TestResult()
    timings = {}
    for name, suite in modules.items():
        part = results[name] if name in results else run_module(name, suite, verbose)
        total.testsRun += part["tests_run"]
        total.failures.extend(part["failures"])
        total.errors.extend(part["errors"])
        total.skipped.extend(part["skipped"])
        total.unexpectedSuccesses.extend(part["unexpected"])
        timings[name] = part["elapsed_s"]
        if part["output"]:
            print(part["output"], file=sys.stderr, end="")
        if not verbose or not part["output"]:
            for test, tb in part["failures"] + part["errors"]:
                print(f"{test}\n{tb}", file=sys.stderr)
            for test in part["unexpected"]:
                print(f"UNEXPECTED SUCCESS: {test}", file=sys.stderr)
    return total, timings


def _run_targeted_modules(args, source: dict) -> int:
    started = time.monotonic()
    suite = unittest.defaultTestLoader.loadTestsFromNames(args.modules)
    modules = group_modules(suite)
    result, timings = run_modules(modules, args.jobs, args.verbose)
    duration = time.monotonic() - started
    out_path = args.shard_output or (ROOT / "build" / "targeted_unit_report.json")
    unit_evidence.write_json_atomic(
        out_path,
        {
            "schema_version": 1,
            "mode": "targeted",
            "version": VERSION,
            "modules_requested": list(args.modules),
            "tests_run": result.testsRun,
            "success": result.wasSuccessful(),
            "failures": len(result.failures),
            "errors": len(result.errors),
            "skipped": len(result.skipped),
            "skipped_tests": [{"test": str(t), "reason": r} for t, r in result.skipped],
            "duration_seconds": duration,
            "module_timings": timings,
            "source": unit_evidence.source_identity(source),
        },
    )
    print(
        f"Ran {result.testsRun} targeted tests in {duration:.2f}s "
        f"(modules={len(args.modules)}, failures={len(result.failures)}, "
        f"errors={len(result.errors)}, skipped={len(result.skipped)})",
        file=sys.stderr,
    )
    return 0 if result.wasSuccessful() else 1


def _run_sharded(args, source: dict) -> int:
    started = time.monotonic()
    run_id = uuid.uuid4().hex
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    full_inventory = inventory_case_ids(suite)
    inv_sha = inventory_digest(full_inventory)
    plan_id = args.plan_id or inv_sha[:16]
    all_modules = group_modules(suite)
    partitions = partition_modules(all_modules, args.shard_count)
    assigned_module_names = partitions[args.shard_index]
    shard_modules = {name: all_modules[name] for name in assigned_module_names}
    assigned_case_ids = [
        case.id() for name in assigned_module_names for case in iter_cases(all_modules[name])
    ]

    result, timings = run_modules(shard_modules, args.jobs, args.verbose)
    duration = time.monotonic() - started
    out_path = args.shard_output or (
        ROOT / "build" / "shards" / f"shard_{args.shard_index}_of_{args.shard_count}.json"
    )
    payload = {
        "schema_version": 1,
        "shard_index": args.shard_index,
        "shard_count": args.shard_count,
        "plan_id": plan_id,
        "run_id": run_id,
        "version": VERSION,
        "timestamp": time.time(),
        "duration_seconds": duration,
        "source": unit_evidence.source_identity(source),
        "full_inventory_count": len(full_inventory),
        "full_inventory_sha256": inv_sha,
        "full_inventory": full_inventory,
        "assigned_modules": assigned_module_names,
        "assigned_case_ids": assigned_case_ids,
        "tests_run": result.testsRun,
        "success": result.wasSuccessful(),
        "failures": [[str(t), tb] for t, tb in result.failures],
        "errors": [[str(t), tb] for t, tb in result.errors],
        "skipped": [[str(t), reason] for t, reason in result.skipped],
        "unexpected_successes": [str(t) for t in result.unexpectedSuccesses],
        "module_timings": timings,
    }
    unit_evidence.write_json_atomic(out_path, payload)
    print(
        f"Shard {args.shard_index}/{args.shard_count}: ran {result.testsRun} tests "
        f"(assigned {len(assigned_case_ids)}) in {duration:.2f}s (jobs={args.jobs}, "
        f"failures={len(result.failures)}, errors={len(result.errors)}, "
        f"skipped={len(result.skipped)}, unexpected={len(result.unexpectedSuccesses)})",
        file=sys.stderr,
    )
    return 0 if result.wasSuccessful() else 1


def main(argv=()) -> int:
    args = parse_args(argv)
    if args.modules:
        return _run_targeted_modules(args, local_provenance(ROOT))
    if args.shard_count > 1:
        return _run_sharded(args, local_provenance(ROOT))

    report = unit_evidence.report_path(ROOT)
    run_id = uuid.uuid4().hex
    try:
        unit_evidence.acquire(report, run_id=run_id)
    except unit_evidence.UnitRunBusy as error:
        print(f"Refusing to start: {error}", file=sys.stderr)
        return 3
    try:
        source = local_provenance(ROOT)
        unit_evidence.start_run(report, run_id=run_id, version=VERSION, provenance=source)
        started = time.monotonic()
        try:
            suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
            result, timings = run_modules(group_modules(suite), args.jobs, args.verbose)
            duration = time.monotonic() - started
            doc = build_unit_report(
                result,
                timestamp=time.time(),
                duration_seconds=duration,
                provenance=source,
                run_id=run_id,
            )
            doc["module_timings"] = {k: round(v, 3) for k, v in timings.items()}
            unit_evidence.write_json_atomic(report, doc)
            unit_evidence.finish_run(report, run_id=run_id, success=result.wasSuccessful())
        except BaseException as error:
            unit_evidence.interrupt_run(report, run_id=run_id, reason=type(error).__name__)
            raise
    finally:
        unit_evidence.release(report, run_id=run_id)

    print(
        f"Ran {result.testsRun} tests in {duration:.2f}s (jobs={args.jobs}, "
        f"failures={len(result.failures)}, errors={len(result.errors)}, "
        f"skipped={len(result.skipped)}, unexpected successes={len(result.unexpectedSuccesses)})",
        file=sys.stderr,
    )
    print("Slowest modules (top 10):", file=sys.stderr)
    for name in sorted(timings, key=timings.get, reverse=True)[:10]:
        print(f"{timings[name]:8.2f}s  {name}", file=sys.stderr)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
