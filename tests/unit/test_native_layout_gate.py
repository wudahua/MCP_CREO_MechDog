"""DEV-004 native layout gate: a split must not regress silently."""

import tempfile
import unittest
from pathlib import Path

from tools.check_native_layout import (
    NON_WORKER_TUS,
    collect,
    identity_problems,
    include_problems,
    size_problems,
    worker_tu_problems,
)

ROOT = Path(__file__).resolve().parents[2]


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class RepositoryLayoutTest(unittest.TestCase):
    def test_checkout_passes_the_gate(self):
        report = collect(ROOT)
        self.assertEqual(report["problems"], [])
        self.assertTrue(report["consistent"])
        self.assertLessEqual(report["generic_cpp_lines"], 1500)
        self.assertLessEqual(report["largest_tu"]["lines"], 2000)

    def test_service_identity_names_every_native_cpp(self):
        uncovered = collect(ROOT)["coverage"]["server._SOURCE_NAMES"]["uncovered"]
        self.assertEqual([name for name in uncovered if name.endswith(".cpp")], [])


class ViolationDetectionTest(unittest.TestCase):
    def test_detects_implementation_cpp_include(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp)
            write(native / "a.cpp", '#include "b.cpp"\n')
            write(native / "b.cpp", "int b = 0;\n")
            problems = include_problems(native, ["a.cpp"])
        self.assertEqual([problem["check"] for problem in problems], ["implementation_cpp_include"])
        self.assertEqual(problems[0]["included"], ["b.cpp"])

    def test_detects_unresolvable_include(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp)
            write(native / "a.cpp", '#include "missing.h"\n')
            problems = include_problems(native, ["a.cpp"])
        self.assertEqual([problem["check"] for problem in problems], ["unresolvable_include"])
        self.assertEqual(problems[0]["includes"], ["missing.h"])

    def test_missing_generated_constants_include_is_clean(self):
        # DEV-092 keeps native/constants.inc out of the repository and the release
        # archive; tools/generate_constants.py creates it before the first build.
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp)
            write(native / "a.cpp", '#include "constants.inc"\n')
            problems = include_problems(native, ["a.cpp"])
        self.assertEqual(problems, [])

    def test_header_only_closure_is_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp)
            write(native / "a.cpp", '#include "shared.h"\n')
            write(native / "shared.h", "int shared = 0;\n")
            problems = include_problems(native, ["a.cpp"])
        self.assertEqual(problems, [])

    def test_detects_oversized_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp)
            write(native / "generic.cpp", "\n".join(["// line"] * 1501))
            write(native / "domain.cpp", "\n".join(["// line"] * 2001))
            write(native / "small.cpp", "\n".join(["// line"] * 2000))
            problems = size_problems(native)
        self.assertEqual({problem["file"] for problem in problems}, {"generic.cpp", "domain.cpp"})

    def test_detects_worker_tu_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp)
            for name in ("a.cpp", "b.cpp", *NON_WORKER_TUS):
                write(native / name, "int value = 0;\n")
            problems = worker_tu_problems(native, ["a.cpp"])
        checks = {problem["check"] for problem in problems}
        self.assertIn("native_cpp_not_built_as_worker_tu", checks)

    def test_detects_identity_phantom_and_unlisted_worker_tu(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "native" / "a.cpp", "int a = 0;\n")
            lists = {
                "server._SOURCE_NAMES": ["native/a.cpp", "native/ghost.cpp"],
                "reconciliation._deployment": ["native/a.cpp"],
            }
            problems = identity_problems(root, ["a.cpp", "b.cpp"], lists)
        checks = {problem["check"] for problem in problems}
        self.assertIn("identity_phantom", checks)
        self.assertIn("worker_tu_missing_from_service_identity", checks)


if __name__ == "__main__":
    unittest.main()
