"""DEV-154 regression tests for fast, main-checkout release tooling."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import backlog_counts, release_integrity, unit_evidence
from creo_mechdog.source_provenance import local_provenance

ROOT = Path(__file__).resolve().parents[2]


def _load_tool(module_name: str, filename: str):
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, ROOT / "tools" / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


dev_check = _load_tool("dev_check", "dev_check.py")
pkg_mod = _load_tool("mechdog_pkg_dev154", "package.py")
pipeline = _load_tool("release_pipeline", "release_pipeline.py")
prepare_mod = _load_tool("prepare_release_dev154", "prepare_release.py")
backfill_mod = _load_tool("backfill_release_dev154", "backfill_release.py")


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True, encoding="utf-8"
    )
    return proc.stdout.strip()


def _init_git(root: Path) -> None:
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "dev154@example.invalid")
    _git(root, "config", "user.name", "DEV-154 Test")
    _git(root, "config", "commit.gpgsign", "false")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_release_fixture_repo(root: Path) -> None:
    _init_git(root)
    _write(root / "version.py", 'VERSION = "0.1.0"\n')
    _write(root / "LICENSE", "MIT License\n")
    (root / "seed_library").mkdir(parents=True, exist_ok=True)
    _write(root / "seed_library/LICENSE", "MIT License\n")
    seed_bytes = b"fake native seed bytes\n"
    (root / "seed_library/demo_seed.prt.1").write_bytes(seed_bytes)
    import hashlib

    manifest = {
        "name": "fixture seeds",
        "compatible_server_version": "0.1.0",
        "seeds": [
            {
                "name": "demo_seed",
                "relative_path": "demo_seed.prt.1",
                "sha256": hashlib.sha256(seed_bytes).hexdigest(),
            }
        ],
    }
    for rel in ("docs/seed_manifest.json", "seed_library/seed_manifest.json"):
        _write(root / rel, json.dumps(manifest, indent=2) + "\n")
    _write(
        root / "docs/seed_package.json",
        json.dumps(
            {
                "compatible_server_version": "0.1.0",
                "seed_archive_name": "MCP_CREO_MechDog-0.1.0-seed-library.zip",
                "seed_archive_sha256": "0" * 64,
            },
            indent=2,
        )
        + "\n",
    )
    _write(
        root / "docs/distribution_evidence.json",
        json.dumps({"schema_version": 1, "files": []}) + "\n",
    )
    _write(
        root / "README.md",
        "# MCP_CREO_MechDog 0.1.0\n\n"
        "![version](https://img.shields.io/badge/version-0.1.0-blue)\n\n"
        "当前正式版 **0.1.0**（2026-12-01 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。"
        "交付 `FEAT-100`。 [版本说明](docs/release-notes/RELEASE_NOTES_0.1.0.md)\n",
    )
    _write(
        root / "docs/development/RELEASING.md",
        "# 发布流程\n\n## 版本约定\n\n"
        "当前版本为 0.1.0（公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。 "
        "[版本说明](../release-notes/RELEASE_NOTES_0.1.0.md) · [发布记录](../validation/RELEASE-0.1.0.md)\n",
    )
    _write(root / ".agents/skills/creo-modeling/SKILL.md", "基线版本 **0.1.0**（测试）。\n")
    _write(
        root / "docs/BACKLOG.md",
        "# 统一开发台账（按功能域）\n\n## 使用与计数\n\n"
        "当前唯一 ID **2**（BUG **0**、FEAT **1**、DEV **1**）；按功能域统计如下（供 `tools/check_backlog_counts.py` 自检）：\n\n"
        "| 当前分类 | 唯一 ID 数 |\n| --- | --- |\n| 基础实体与特征编辑 | 1 |\n| MCP 协议、IR 与工程治理 | 1 |\n\n"
        "## 基础实体与特征编辑\n\n| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |\n| --- | --- | --- | --- | --- |\n"
        "| FEAT-101 | P2 | 开发中 | 0.3.0 | 保留的开放项 |\n\n"
        "## MCP 协议、IR 与工程治理\n\n| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |\n| --- | --- | --- | --- | --- |\n"
        "| DEV-154 | P1 | 开发中 | 0.2.0 | 发版提速 |\n\n"
        "## 近期动态\n\n- 2026-12-01（v0.1.0）初始版本。\n",
    )
    _write(
        root / "docs/BACKLOG_COMPLETED.md",
        "# 完成档案\n\n| ID | 优先级 | 状态 | 目标版本 | 完成摘要与证据 |\n| --- | --- | --- | --- | --- |\n"
        "| FEAT-100 | P1 | 已完成（0.1.0 交付） | 0.1.0 | 旧条目 |\n",
    )
    _write(
        root / "docs/development/RELEASE-POSTCHECK-2026-11-07.md",
        "# 发布后核对\n\n## v0.1.0\n\n旧版本段落。\n",
    )
    _write(root / "docs/release-notes/RELEASE_NOTES_0.1.0.md", "# 0.1.0\n")
    _write(root / "docs/validation/RELEASE-0.1.0.md", "# RELEASE-0.1.0\n")
    (root / "tools").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "tools/package_seeds.py", root / "tools/package_seeds.py")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial v0.1.0")
    _git(root, "tag", "v0.1.0")
    _git(root, "commit", "-q", "--allow-empty", "-m", "post-tag commit")


class DirtyTrackedSemanticsTests(unittest.TestCase):
    def test_untracked_files_do_not_make_provenance_dirty_or_change_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git(root)
            _write(root / "version.py", 'VERSION = "0.1.0"\n')
            _write(root / "src/pkg/mod.py", "X = 1\n")
            _git(root, "add", "-A")
            _git(root, "commit", "-q", "-m", "init")
            clean = local_provenance(root)
            self.assertFalse(clean["dirty"])

            _write(root / "notes.md", "local note\n")
            _write(root / "scratch/untracked.py", "not formatted\n")
            untracked = local_provenance(root)
            self.assertFalse(untracked["dirty"])
            self.assertEqual(untracked["source_fingerprint"], clean["source_fingerprint"])

            _write(root / "src/pkg/mod.py", "X = 2\n")
            tracked_dirty = local_provenance(root)
            self.assertTrue(tracked_dirty["dirty"])
            self.assertNotEqual(tracked_dirty["source_fingerprint"], clean["source_fingerprint"])


class CollectStylesFilterAndParallelTests(unittest.TestCase):
    def test_untracked_lint_and_format_findings_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "requirements-dev.txt", "ruff==0.0.0\nclang-format==0.0.0\n")
            _write(root / "pyproject.toml", "[tool.ruff]\n")
            _write(root / ".clang-format", "BasedOnStyle: LLVM\n")
            _write(root / "src/a.py", "x = 1\n")
            _write(root / "scratch/bad.py", "import os\n")
            (root / "native").mkdir()
            _write(root / "native/tracked.cpp", "int main() { return 0; }\n")

            tracked_rel = {"src/a.py", "native/tracked.cpp"}
            clang_out = dev_check.read_source(root / "native/tracked.cpp")

            def fake_command(args, *, cwd, accepted=(0,)):
                if "--show-files" in args:
                    return str(root / "src/a.py") + "\n" + str(root / "scratch/bad.py") + "\n"
                if "format" in args and "--check" in args:
                    return json.dumps(
                        [
                            {"filename": str(root / "src/a.py")},
                            {"filename": str(root / "scratch/bad.py")},
                        ]
                    )
                if "check" in args:
                    return json.dumps(
                        [
                            {
                                "code": "F401",
                                "filename": str(root / "scratch/bad.py"),
                                "message": "unused import",
                                "location": {"row": 1, "column": 1},
                            }
                        ]
                    )
                if "clang-format" in str(args[0]) or "--style=file" in args:
                    return clang_out
                raise AssertionError(f"Unexpected command: {args}")

            with (
                patch.object(dev_check, "tracked_relative_paths", return_value=tracked_rel),
                patch.object(dev_check, "command", side_effect=fake_command),
            ):
                (root / "requirements-dev.txt").write_text("", encoding="utf-8")
                styles = dev_check.collect_styles(root)

            self.assertEqual(styles["lint"], [])
            self.assertIn("src/a.py", styles["unformatted"])  # fake format listed it, we pass hash
            self.assertNotIn("scratch/bad.py", styles["unformatted"])
            self.assertEqual(styles["cpp_files_checked"], 1)
            self.assertEqual(styles["python_files_checked"], 1)


class TrackedOnlyPackageTests(unittest.TestCase):
    def test_source_files_tracked_only_filters_to_git_tracked_paths(self):
        all_files = pkg_mod.source_files(ROOT)
        tracked = pkg_mod.tracked_paths(ROOT)
        filtered = pkg_mod.source_files(ROOT, tracked_only=True)
        self.assertEqual(
            filtered, [p for p in all_files if p.resolve().relative_to(ROOT).as_posix() in tracked]
        )
        self.assertTrue(filtered)

    def test_tracked_only_requires_git_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                pkg_mod.tracked_paths(Path(tmp))


class InterpreterPreflightTests(unittest.TestCase):
    def test_current_checkout_passes_preflight(self):
        result = pipeline.check_interpreter_matches_root(ROOT)
        self.assertTrue(result["creo_mechdog"].startswith(str((ROOT / "src").resolve())))

    def test_foreign_editable_install_is_rejected_immediately(self):
        fake = subprocess.CompletedProcess(
            [],
            0,
            stdout=json.dumps(
                {
                    "creo_mechdog": str(Path("D:/other/.wt/src/creo_mechdog/__init__.py")),
                    "bridge": str(Path("D:/other/.wt/bridge.py")),
                }
            ),
            stderr="",
        )
        with patch.object(pipeline.subprocess, "run", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "Interpreter/checkout mismatch"):
                pipeline.check_interpreter_matches_root(ROOT)


class PrepareAndBackfillEndToEndTests(unittest.TestCase):
    def test_full_cycle_passes_official_record_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_release_fixture_repo(root)
            prev_tag_commit = _git(root, "rev-parse", "v0.1.0^{commit}")
            self.assertNotEqual(prev_tag_commit, _git(root, "rev-parse", "HEAD"))

            written = prepare_mod.prepare_metadata(
                root,
                version="0.2.0",
                delivery_ids=["DEV-154"],
                summary="发版元数据一键准备与主检出直发提速",
                item_summaries={"DEV-154": "主检出直发与一键准备回填脚本"},
                today="2026-12-29",
            )
            self.assertIn("docs/releases/0.2.0.json", written)
            self.assertEqual(release_integrity.validate_release_records("0.2.0", root=root), [])
            report = backlog_counts.summarize(
                (root / "docs/BACKLOG.md").read_text(encoding="utf-8")
            )
            self.assertTrue(report["consistent"], report)
            backlog = (root / "docs/BACKLOG.md").read_text(encoding="utf-8")
            self.assertIn("FEAT-101", backlog)
            self.assertNotIn("DEV-154", backlog.split("## 近期动态")[0])
            archive = (root / "docs/BACKLOG_COMPLETED.md").read_text(encoding="utf-8")
            self.assertIn("已完成（0.2.0 交付）", archive)
            self.assertEqual(
                json.loads((root / "docs/releases/0.2.0.json").read_text(encoding="utf-8"))[
                    "previous_release_commit"
                ],
                prev_tag_commit,
            )
            skill = (root / ".agents/skills/creo-modeling/SKILL.md").read_text(encoding="utf-8")
            self.assertIn("基线版本 **0.2.0**", skill)
            self.assertEqual(
                release_integrity._releasing_version_problems(
                    "0.2.0",
                    lambda rel: (
                        (root / rel).read_text(encoding="utf-8") if (root / rel).is_file() else None
                    ),
                    "test",
                ),
                [],
            )

            # Unknown delivery ID fails cleanly.
            with self.assertRaisesRegex(RuntimeError, "not open rows"):
                prepare_mod.archive_delivery_ids(
                    backlog,
                    archive,
                    ["DEV-9999"],
                    version="0.2.1",
                    item_summaries={},
                    summary="x",
                    native_note="",
                    today="2026-12-29",
                )

            # Commit frozen metadata (simulates prepare_release.py --commit).
            _git(root, "add", "-A")
            _git(root, "commit", "-q", "-m", "DEV-154 prepare v0.2.0")
            frozen_commit = _git(root, "rev-parse", "HEAD")

            # Write unit evidence bound to this exact frozen source & version.
            prov = local_provenance(root)
            report_path = unit_evidence.report_path(root)
            run_id = "a" * 32
            unit_evidence.start_run(report_path, run_id=run_id, version="0.2.0", provenance=prov)
            unit_evidence.write_json_atomic(
                report_path,
                {
                    "version": "0.2.0",
                    "run_id": run_id,
                    "tests_run": 6500,
                    "success": True,
                    "failures": 0,
                    "errors": 0,
                    "skipped": 12,
                    "duration_seconds": 110.5,
                    "source": unit_evidence.source_identity(prov),
                },
            )
            unit_evidence.finish_run(report_path, run_id=run_id, success=True)

            # Create 4 fake local assets + pipeline state marking verify_remote completed.
            assets_dir = root / "build/release-0.2.0"
            assets_dir.mkdir(parents=True, exist_ok=True)
            for name in release_integrity.expected_assets("0.2.0"):
                (assets_dir / name).write_bytes(f"asset:{name}\n".encode("utf-8"))

            import hashlib

            state_dir = root / "build/release-pipeline"
            state_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "state-0.2.0.json").write_text(
                json.dumps(
                    {
                        "version": "0.2.0",
                        "assets_dir": str(assets_dir),
                        "frozen": {"commit": frozen_commit},
                        "stages": {
                            "verify_remote": {
                                "status": "completed",
                                "detail": {"remote_verified": True},
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            _git(root, "tag", "v0.2.0")

            def fake_run_proc(args, *, cwd, check=True):
                if args[:2] == ["git", "ls-remote"]:
                    out = f"{frozen_commit}\trefs/tags/v0.2.0\n{frozen_commit}\trefs/heads/main\n"
                    return subprocess.CompletedProcess(args, 0, out, "")
                if args[:2] == ["gh", "api"]:
                    assets_payload = []
                    for name in release_integrity.expected_assets("0.2.0"):
                        data = (assets_dir / name).read_bytes()
                        assets_payload.append(
                            {
                                "name": name,
                                "size": len(data),
                                "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                            }
                        )
                    return subprocess.CompletedProcess(
                        args,
                        0,
                        json.dumps(
                            {
                                "id": 555001,
                                "published_at": "2026-12-29T12:00:00Z",
                                "html_url": "https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.2.0",
                                "assets": assets_payload,
                            }
                        ),
                        "",
                    )
                if any("check_release_assets.py" in a for a in args):
                    return subprocess.CompletedProcess(args, 0, "ok", "")
                proc = subprocess.run(
                    args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=False
                )
                if check and proc.returncode != 0:
                    raise AssertionError(f"Command failed: {args}: {proc.stderr}")
                return proc

            with patch.object(backfill_mod, "_run_proc", side_effect=fake_run_proc):
                result = backfill_mod.backfill(
                    root, version="0.2.0", run_download_check=True, run_checks=False
                )

            self.assertEqual(result["release_id"], 555001)
            self.assertTrue(result["unit_report_used"])
            self.assertEqual(release_integrity.validate_post_release_backfill("0.2.0", root), [])
            self.assertEqual(release_integrity.validate_release_records("0.2.0", root=root), [])
            snap = json.loads((root / "docs/releases/0.2.0.json").read_text(encoding="utf-8"))
            self.assertEqual(snap["remote_verification"], "verified")
            postcheck = (root / backfill_mod.POSTCHECK).read_text(encoding="utf-8")
            self.assertIn("### v0.2.0 发布后核对", postcheck)
            self.assertIn("6500 项", postcheck)

            card = backfill_mod.build_card(
                version="0.2.0",
                delivery_ids=["DEV-154"],
                summary="提速与一键回填",
                remote={
                    "html_url": "https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.2.0",
                    "tag_commit": frozen_commit,
                },
                unit_report={
                    "tests_run": 6500,
                    "skipped": 12,
                    "failures": 0,
                    "errors": 0,
                    "run_id": run_id,
                },
            )
            self.assertLessEqual(len(card.strip().splitlines()), 8)
            self.assertIn("`", card)

    def test_card_readback_mismatch_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            card = Path(tmp) / "card.md"
            card.write_bytes("第一行 `bf4efd6`\n第二行 trials/\n".encode("utf-8"))

            def fake_proc(args, *, cwd, check=True):
                if args[:3] == ["gh", "issue", "comment"]:
                    return subprocess.CompletedProcess(
                        args, 0, "https://github.com/o/r/issues/53#issuecomment-123\n", ""
                    )
                return subprocess.CompletedProcess(
                    args, 0, json.dumps({"body": "第一行 f4efd6"}), ""
                )

            with patch.object(backfill_mod, "_run_proc", side_effect=fake_proc):
                with self.assertRaisesRegex(RuntimeError, "readback mismatch"):
                    backfill_mod.post_card_and_verify(
                        Path(tmp), repo="o/r", issue=53, card_path=card
                    )


if __name__ == "__main__":
    unittest.main()
