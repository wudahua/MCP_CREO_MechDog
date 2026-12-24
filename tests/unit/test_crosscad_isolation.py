"""Guard that MIT Creo crosscad unit tests never depend on the AGPL SW repo."""

from __future__ import annotations

import unittest
from pathlib import Path


class CrossCADLicenseIsolationTests(unittest.TestCase):
    def test_crosscad_tests_have_no_sw_repo_dependency(self) -> None:
        unit_dir = Path(__file__).resolve().parent
        forbidden = (
            "MCP_Solidworks",
            "compiler/solidworks",
            "SW_REPO",
            "import ir_schema",
            "from pycompiler",
        )
        self_path = Path(__file__).resolve()
        for path in sorted(unit_dir.glob("test_crosscad_*.py")):
            if path.resolve() == self_path:
                continue
            text = path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, text, msg=f"{path.name} references SW-only token {token!r}")

    def test_c2_reference_table_covers_30_legacy_and_all_core_nodes(self) -> None:
        from creo_mechdog.crosscad.compiler import _CORE_COMPILED_NODES
        from creo_mechdog.ir_compiler import SUPPORTED_NODE_TYPES

        ref = (
            Path(__file__).resolve().parents[2]
            / ".agents/skills/creo-modeling/references/crosscad_interop.md"
        ).read_text(encoding="utf-8")
        self.assertEqual(len(SUPPORTED_NODE_TYPES), 30)
        self.assertEqual(len(_CORE_COMPILED_NODES), 30)
        for legacy_type in SUPPORTED_NODE_TYPES:
            self.assertIn(
                f"`{legacy_type}`", ref, msg=f"Missing legacy mapping row for {legacy_type}"
            )
        for core_type in _CORE_COMPILED_NODES:
            self.assertIn(f"`{core_type}`", ref, msg=f"Missing Core node {core_type}")
        self.assertIn("D19", ref)
        self.assertIn("calibrated_sw2026_creo10", ref)


if __name__ == "__main__":
    unittest.main()
