"""DEV-150: verify real spawn workers with a small, isolated discovery tree."""

import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from tools import test_unit


class ParallelUnitRunnerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tests = self.root / "tests"
        nested = self.tests / "runner_fixture"
        nested.mkdir(parents=True)
        (nested / "__init__.py").touch()
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        self.enterContext(patch.object(test_unit, "ROOT", self.root))
        self.enterContext(patch.object(test_unit, "local_provenance", return_value={}))
        self.enterContext(patch.object(unittest, "defaultTestLoader", unittest.TestLoader()))
        log = self.enterContext(tempfile.TemporaryFile(mode="w+", encoding="utf-8"))
        self.enterContext(redirect_stderr(log))

    def fixture(self, path, body):
        name = path.replace("/", ".")
        self.addCleanup(sys.modules.pop, name, None)
        self.addCleanup(sys.modules.pop, "runner_fixture", None)
        (self.tests / (path + ".py")).write_text(
            "import unittest, os\nfrom pathlib import Path\n" + body, encoding="utf-8"
        )

    def report(self, jobs, code):
        self.assertEqual(test_unit.main(["-j", str(jobs)]), code)
        report = self.root / "build/unit_test_report.json"
        data = json.loads(report.read_text(encoding="utf-8"))
        state = test_unit.unit_evidence.load_run(report)
        self.assertEqual(state["run_id"], data["run_id"])
        self.assertEqual(state["status"], "completed")
        self.assertEqual(state["success"], code == 0)
        return data

    def test_discovery_and_results_match_in_both_modes(self):
        self.fixture(
            "test_fast_top",
            """
class Top(unittest.TestCase):
    def test_pass(self):
        import sys
        os.fstat(sys.stderr.fileno())
    def test_fail(self): self.fail("fixture")
""",
        )
        self.fixture(
            "runner_fixture/test_nested",
            """
class Nested(unittest.IsolatedAsyncioTestCase):
    async def test_error(self): raise RuntimeError("fixture")
    @unittest.skip("offline")
    def test_skip(self): pass
""",
        )
        self.fixture("test_fast_broken", "raise ImportError('fixture import failure')")
        serial = self.report(1, 1)
        parallel = self.report(2, 1)
        for key, expected in dict(
            tests_run=5, failures=1, errors=2, skipped=1, success=False
        ).items():
            self.assertEqual(serial[key], expected)
            self.assertEqual(parallel[key], expected)
        self.assertEqual(serial["skipped_tests"], parallel["skipped_tests"])
        self.assertEqual(parallel["skipped_tests"][0]["reason"], "offline")

    def test_serial_tail_runs_in_parent_after_all_workers(self):
        # A later discovery import can put a same-named tool ahead of tests.
        (self.root / "test_fast_left.py").write_text("raise ImportError('shadow')")
        self.fixture(
            "test_fast_shadow", "import sys\nsys.path.insert(0, str(Path(__file__).parent.parent))"
        )
        for name in ("left", "right"):
            self.fixture(
                "test_fast_" + name,
                f"""
class Worker(unittest.TestCase):
    def test_worker(self):
        self.assertNotEqual(os.getpid(), {os.getpid()})
        Path(__file__).with_suffix(".done").touch()
""",
            )
        self.fixture(
            "test_fast_barrier",
            f"""
class Tail(unittest.TestCase):
    def test_tail(self):
        self.assertEqual(os.getpid(), {os.getpid()})
        self.assertEqual(len(list(Path(__file__).parent.glob("*.done"))), 2)
""",
        )
        with patch.object(test_unit, "SERIAL_MODULES", {"test_fast_barrier"}):
            self.assertEqual(self.report(2, 0)["tests_run"], 3)

    def test_worker_count_precedence_and_validation(self):
        with patch.dict(os.environ, CREO_MCP_UNIT_JOBS="3"):
            self.assertEqual(test_unit.parse_args([]).jobs, 3)
            self.assertEqual(test_unit.parse_args(["--jobs", "1"]).jobs, 1)
            with self.assertRaises(SystemExit):
                test_unit.parse_args(["-j", "0"])
