"""Regression tests for BUG-290 (PKG-0770-001): source ZIP ships .agents/skills and templates/recipes."""

from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import package as pkg_tool  # noqa: E402


class TestBug290PackageAllowlist(unittest.TestCase):
    REQUIRED_REL_PATHS = (
        ".agents/skills/creo-modeling/SKILL.md",
        ".agents/skills/creo-modeling/references/sketch.md",
        ".agents/skills/creo-modeling/references/cut.md",
        ".agents/skills/creo-modeling/references/round.md",
        ".agents/skills/creo-modeling/references/sweep.md",
        ".agents/skills/creo-mechdog-dev/SKILL.md",
        "src/creo_mechdog/recipes/boundary_blend.md",
        "src/creo_mechdog/recipes/variable_section_sweep.md",
        "src/creo_mechdog/recipes/surface_trim_merge.md",
        "examples/ps5_dualsense/v1_checks.py",
        "examples/ps5_dualsense/v2_checks.py",
        "examples/ps5_dualsense/v3_checks.py",
        "examples/ps5_dualsense/v31.py",
        "examples/ps5_dualsense/v4_parts.py",
        "examples/ps5_dualsense/v5_parts.py",
        "examples/ps5_dualsense/v6_parts.py",
        "examples/ps5_dualsense/v52_fit_check.py",
        "examples/ps5_dualsense/V1.md",
        "tests/unit/fixtures/feat271_panel_controls.trail.txt",
    )

    def test_source_files_include_skills_and_template_recipes(self) -> None:
        files = pkg_tool.source_files(REPO_ROOT)
        rels = {p.relative_to(REPO_ROOT).as_posix() for p in files}
        for required in self.REQUIRED_REL_PATHS:
            self.assertIn(required, rels, f"Missing {required} from tools/package.py allowlist")

    def test_extracted_source_zip_preserves_required_skill_and_recipe_fixtures(self) -> None:
        files = pkg_tool.source_files(REPO_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            zip_path = tmp_dir / "smoke-source.zip"
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for rel in self.REQUIRED_REL_PATHS:
                    src = REPO_ROOT / rel
                    self.assertIn(src, files)
                    zf.write(src, f"{pkg_tool.NAME}/{rel}")
            extract_dir = tmp_dir / "extracted"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)
            extracted_root = extract_dir / pkg_tool.NAME
            for rel in self.REQUIRED_REL_PATHS:
                dst = extracted_root / rel
                self.assertTrue(dst.is_file(), f"Missing extracted file: {rel}")
                self.assertEqual(dst.read_bytes(), (REPO_ROOT / rel).read_bytes())

    def test_clean_tree_smoke_modules_include_golden_and_query_index(self) -> None:
        self.assertTrue(
            set(pkg_tool.GOLDEN_SMOKE_MODULES) <= set(pkg_tool.CLEAN_TREE_SMOKE_MODULES)
        )
        self.assertIn("tests.unit.test_feat113_query_index", pkg_tool.CLEAN_TREE_SMOKE_MODULES)


if __name__ == "__main__":
    unittest.main()
