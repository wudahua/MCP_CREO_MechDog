"""Unit tests for DEV-152 unit-test sharding and report merger."""

from __future__ import annotations

import copy
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import merge_unit_reports
import test_unit


def _make_shard(
    idx: int,
    count: int,
    full_inv: list[str],
    assigned: list[str],
    *,
    plan_id: str = "plan-1",
    commit: str = "a" * 40,
    fp: str = "b" * 64,
    version: str = "0.130.4",
    failures=None,
    errors=None,
    skipped=None,
    tests_run: int | None = None,
) -> dict:
    failures = failures or []
    errors = errors or []
    skipped = skipped or []
    return {
        "schema_version": 1,
        "shard_index": idx,
        "shard_count": count,
        "plan_id": plan_id,
        "run_id": f"run-{idx}",
        "version": version,
        "timestamp": 1000.0,
        "duration_seconds": 10.0 + idx,
        "source": {"commit": commit, "source_fingerprint": fp},
        "full_inventory_count": len(full_inv),
        "full_inventory_sha256": test_unit.inventory_digest(full_inv),
        "full_inventory": list(full_inv),
        "assigned_modules": [f"mod_{idx}"],
        "assigned_case_ids": list(assigned),
        "tests_run": len(assigned) if tests_run is None else tests_run,
        "success": not failures and not errors,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "unexpected_successes": [],
        "module_timings": {f"mod_{idx}": 10.0 + idx},
    }


class UnitShardingTests(unittest.TestCase):
    def test_partition_modules_is_complete_disjoint_and_deterministic(self):
        modules = {}
        for i in range(12):
            suite = unittest.TestSuite()
            for j in range(i + 1):
                suite.addTest(unittest.FunctionTestCase(lambda: None))
            modules[f"unit.test_mod_{i:02d}"] = suite

        p1 = test_unit.partition_modules(modules, 4)
        p2 = test_unit.partition_modules(modules, 4)
        self.assertEqual(p1, p2)
        self.assertEqual(len(p1), 4)
        flat = [m for shard in p1 for m in shard]
        self.assertEqual(Counter(flat), Counter(modules.keys()))

    def test_merge_valid_shards_preserves_duplicates_skips_and_timings(self):
        # Include a duplicate case ID to verify multiplicity preservation.
        inv = ["m0.T.a", "m0.T.a", "m1.T.b", "m1.T.c"]
        s0 = _make_shard(0, 2, inv, ["m0.T.a", "m0.T.a"], skipped=[["m0.T.a", "optional"]])
        s1 = _make_shard(1, 2, inv, ["m1.T.b", "m1.T.c"])
        merged, problems = merge_unit_reports.merge_shards(
            [s0, s1], expected_shards=2, reference_inventory=inv
        )
        self.assertEqual(problems, [])
        self.assertTrue(merged["success"])
        self.assertTrue(merged["sharded"])
        self.assertFalse(merged["release_eligible"])
        self.assertEqual(merged["tests_run"], 4)
        self.assertEqual(merged["skipped"], 1)
        self.assertEqual(merged["skipped_tests"][0]["reason"], "optional")
        self.assertEqual(merged["duration_seconds"], 11.0)
        self.assertEqual(merged["runner_compute_seconds"], 21.0)

    def test_merge_rejects_missing_or_duplicate_shard(self):
        inv = ["m0.T.a", "m1.T.b"]
        s0 = _make_shard(0, 2, inv, ["m0.T.a"])
        _, probs = merge_unit_reports.merge_shards([s0], expected_shards=2)
        self.assertTrue(any("missing shard_index 1" in p for p in probs))

        _, probs = merge_unit_reports.merge_shards([s0, copy.deepcopy(s0)], expected_shards=2)
        self.assertTrue(any("duplicate shard_index 0" in p for p in probs))

    def test_merge_rejects_overlap_or_missing_case_in_inventory(self):
        inv = ["m0.T.a", "m1.T.b", "m1.T.c"]
        # Overlap on m1.T.b and missing m1.T.c
        s0 = _make_shard(0, 2, inv, ["m0.T.a", "m1.T.b"])
        s1 = _make_shard(1, 2, inv, ["m1.T.b"])
        _, probs = merge_unit_reports.merge_shards([s0, s1], expected_shards=2)
        self.assertTrue(any("inventory mismatch" in p for p in probs))

    def test_merge_rejects_cross_commit_or_fingerprint_mismatch(self):
        inv = ["m0.T.a", "m1.T.b"]
        s0 = _make_shard(0, 2, inv, ["m0.T.a"], fp="1" * 64)
        s1 = _make_shard(1, 2, inv, ["m1.T.b"], fp="2" * 64)
        _, probs = merge_unit_reports.merge_shards([s0, s1], expected_shards=2)
        self.assertTrue(any("source_fingerprint" in p for p in probs))

    def test_merge_propagates_failure_and_catches_silent_drop(self):
        inv = ["m0.T.a", "m1.T.b"]
        s0 = _make_shard(0, 2, inv, ["m0.T.a"], failures=[["m0.T.a", "AssertionError"]])
        s1 = _make_shard(1, 2, inv, ["m1.T.b"])
        merged, probs = merge_unit_reports.merge_shards([s0, s1], expected_shards=2)
        self.assertEqual(probs, [])
        self.assertFalse(merged["success"])
        self.assertEqual(merged["failures"], 1)

        # Silent drop: assigned 1, ran 0, no error recorded
        s0_drop = _make_shard(0, 2, inv, ["m0.T.a"], tests_run=0)
        merged, probs = merge_unit_reports.merge_shards([s0_drop, s1], expected_shards=2)
        self.assertTrue(any("with no recorded error" in p for p in probs))
        self.assertFalse(merged["success"])

    def test_merge_accounts_for_setup_class_skips_exact_count(self):
        inv = ["m0.C.a", "m0.C.b", "m1.T.c"]
        s0 = _make_shard(
            0,
            2,
            inv,
            ["m0.C.a", "m0.C.b"],
            tests_run=0,
            skipped=[["setUpClass (m0.C)", "no sdk"]],
        )
        s1 = _make_shard(1, 2, inv, ["m1.T.c"])
        merged, probs = merge_unit_reports.merge_shards([s0, s1], expected_shards=2)
        self.assertEqual(probs, [])
        self.assertTrue(merged["success"])
        self.assertEqual(merged["tests_run"], 1)
        self.assertEqual(merged["skipped"], 1)


if __name__ == "__main__":
    unittest.main()
