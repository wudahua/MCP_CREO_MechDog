"""DEV-083: the release-record gate refuses stale or placeholder documents."""

import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from creo_mechdog.release_integrity import release_delivery_ids, validate_release_records

VERSION = "0.23.1"
DIGEST = "a" * 64
POSTCHECK = "docs/development/RELEASE-POSTCHECK-2026-11-07.md"
RECORD = f"docs/validation/RELEASE-{VERSION}.md"
NOTES = f"docs/RELEASE_NOTES_{VERSION}.md"
RELEASE_URL = f"https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v{VERSION}"
ASSETS = [
    f"MCP_CREO_MechDog-{VERSION}-source.zip",
    f"MCP_CREO_MechDog-{VERSION}-source.zip.sha256",
    f"MCP_CREO_MechDog-{VERSION}-seed-library.zip",
    f"MCP_CREO_MechDog-{VERSION}-seed-library.zip.sha256",
]


def _asset_table() -> str:
    rows = "\n".join(f"| `{name}` | `{'b' * 64}` |" for name in ASSETS)
    return f"| 附件 | SHA256 |\n| --- | --- |\n{rows}"


def _fixture_files() -> dict[str, str]:
    return {
        "version.py": f'VERSION = "{VERSION}"\n',
        "README.md": f"# MCP_CREO_MechDog {VERSION}\n\n当前正式版 **{VERSION}**\n",
        "docs/seed_package.json": (
            f'{{"compatible_server_version": "{VERSION}", "seed_archive_sha256": "{DIGEST}"}}\n'
        ),
        "docs/seed_manifest.json": f'{{"compatible_server_version": "{VERSION}"}}\n',
        "seed_library/seed_manifest.json": f'{{"compatible_server_version": "{VERSION}"}}\n',
        NOTES: (
            f"# {VERSION} 版本说明\n\n"
            f"- [BUG-119](work-items/BUG-119.md)\n"
            f"- [发布记录](validation/RELEASE-{VERSION}.md)\n"
            f"- [版本文件](../version.py)\n"
        ),
        POSTCHECK: (
            "# 发布后附件核对记录\n\n"
            f"## v{VERSION}（预发布）\n\n"
            f"- Release：[v{VERSION}]({RELEASE_URL})\n"
            f"- 种子包 SHA256 `{DIGEST}`\n\n"
            f"{_asset_table()}\n"
        ),
        RECORD: (
            f"# 发布记录 {VERSION}\n\n"
            f"- Release URL：{RELEASE_URL}\n"
            f"- 种子包 SHA256 `{DIGEST}`\n"
            "- source.zip 摘要见同名 sidecar。\n\n"
            f"{_asset_table()}\n\n"
            "## 逐 ID 状态核对\n\n"
            "| ID | 技术状态 | 卡首页 | 主台账 | 差异说明 |\n"
            "| --- | --- | --- | --- | --- |\n"
            f"| [BUG-119](../work-items/BUG-119.md) | 已实现并实机验收 | 已交付 {VERSION} "
            f"| 已交付 {VERSION} | 无 |\n"
        ),
        "docs/BACKLOG.md": (
            "# 台账\n\n"
            "| ID / 工作卡 | 优先级 | 当前状态 | 目标版本 | 简短剩余工作 |\n"
            "| --- | --- | --- | --- | --- |\n"
            f"| [BUG-119](work-items/BUG-119.md) | P1 | 已交付 {VERSION} | {VERSION} | 已交付。 |\n"
        ),
        "docs/work-items/BUG-119.md": (
            f"# BUG-119 surface_loft 实体判定\n\n- 分类：已交付 {VERSION}\n"
        ),
    }


def _write_tree(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _write_zip(path: Path, files: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in files.items():
            archive.writestr(f"MCP_CREO_MechDog/{name}", text)


def _partial_backlog() -> str:
    return (
        "# 台账\n\n"
        "| ID / 工作卡 | 优先级 | 当前状态 | 目标版本 | 简短剩余工作 |\n"
        "| --- | --- | --- | --- | --- |\n"
        f"| [BUG-119](work-items/BUG-119.md) | P1 | 部分交付，剩余待验收 | {VERSION} | 待验收。 |\n"
    )


class ReleaseRecordGateTest(unittest.TestCase):
    def test_complete_fixture_passes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, _fixture_files())
            self.assertEqual(validate_release_records(VERSION, root=root), [])

    def test_missing_postcheck_section_is_rejected(self):
        files = _fixture_files()
        files[POSTCHECK] = "# 发布后附件核对记录\n\n## v0.23.0（2026-11-12）\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
            self.assertTrue(any("no '## v0.23.1' section" in problem for problem in problems))

    def test_placeholder_in_section_is_rejected(self):
        files = _fixture_files()
        files[POSTCHECK] += "\n- 附件摘要：待回填\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
            self.assertTrue(any("placeholder" in problem for problem in problems))

    def test_source_tree_rejects_placeholder_record(self):
        files = _fixture_files()
        files[RECORD] += "\n- 发布核对：待发布后回填\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
            self.assertTrue(any("placeholder" in problem for problem in problems))

    def test_stale_documents_inside_source_zip_are_rejected(self):
        files = _fixture_files()
        files[POSTCHECK] = "# 发布后附件核对记录\n\n## v0.23.0（2026-11-12）\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, _fixture_files())
            source = root / ASSETS[0]
            _write_zip(source, files)
            problems = validate_release_records(VERSION, source, root=root)
            self.assertTrue(any("POSTCHECK" in problem for problem in problems))

    def test_claiming_delivered_while_backlog_developing_is_rejected(self):
        files = _fixture_files()
        files["docs/BACKLOG.md"] = (
            "# 台账\n\n"
            "| ID / 工作卡 | 优先级 | 当前状态 | 目标版本 | 简短剩余工作 |\n"
            "| --- | --- | --- | --- | --- |\n"
            f"| [BUG-119](work-items/BUG-119.md) | P1 | 开发中 | {VERSION} | 仍在开发。 |\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
            self.assertTrue(any("claims 已交付" in problem for problem in problems))

    def test_broken_release_note_link_is_rejected(self):
        files = _fixture_files()
        files[NOTES] += "\n- [错误](../work-items/BUG-119.md)\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
            self.assertTrue(any("broken local link" in problem for problem in problems))

    def test_broken_nested_release_note_link_is_rejected(self):
        files = _fixture_files()
        files[NOTES] += "\n- [[MCP-P10-01]](../missing.md)\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
            self.assertTrue(any("broken local link" in problem for problem in problems))

    def test_nested_link_escaping_the_package_is_rejected(self):
        files = _fixture_files()
        files[NOTES] += "\n- [[MCP-P10-01]](../../outside.md)\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
            self.assertTrue(any("escapes the package" in problem for problem in problems))

    def test_existing_nested_release_note_link_passes(self):
        files = _fixture_files()
        files[NOTES] += "\n- [[MCP-P10-01]](work-items/BUG-119.md)\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            self.assertEqual(validate_release_records(VERSION, root=root), [])

    def test_broken_link_inside_source_zip_is_rejected(self):
        files = _fixture_files()
        files[NOTES] += "\n- [错误](../work-items/BUG-119.md)\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, _fixture_files())
            source = root / ASSETS[0]
            _write_zip(source, files)
            problems = validate_release_records(VERSION, source, root=root)
            self.assertTrue(any("broken local link" in problem for problem in problems))

    def test_version_before_enforcement_skips_record_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(validate_release_records("0.23.0", root=Path(temp)), [])

    def test_non_semver_version_is_rejected(self):
        self.assertTrue(validate_release_records("0.23", root=Path(".")))


VERSION2 = "0.26.0"
PREVIOUS = "0.25.0"
PREVIOUS_COMMIT = "38bee48692d67d7f962d21ad713abbaa821c2fa7"
SNAPSHOT = f"docs/releases/{VERSION2}.json"
EVIDENCE = "docs/evidence.txt"
EVIDENCE_BYTES = b"evidence"
EVIDENCE_DIGEST = hashlib.sha256(EVIDENCE_BYTES).hexdigest()


def _snapshot(**overrides) -> str:
    document = {
        "schema_version": 1,
        "version": VERSION2,
        "previous_version": PREVIOUS,
        "previous_release_tag": f"v{PREVIOUS}",
        "previous_release_commit": PREVIOUS_COMMIT,
        "remote_verification": "pending",
        "delivery_ids": ["BUG-150"],
    }
    document.update(overrides)
    return json.dumps(document, indent=2) + "\n"


def _evidence_manifest() -> str:
    return (
        json.dumps(
            {
                "schema_version": 1,
                "files": [
                    {
                        "path": EVIDENCE,
                        "bytes": len(EVIDENCE_BYTES),
                        "sha256": EVIDENCE_DIGEST,
                    }
                ],
            },
            indent=2,
        )
        + "\n"
    )


def _snapshot_files() -> dict[str, str]:
    return {
        "version.py": f'VERSION = "{VERSION2}"\n',
        "README.md": f"# MCP_CREO_MechDog {VERSION2}\n\n当前正式版 **{VERSION2}**\n",
        "docs/seed_package.json": (
            f'{{"compatible_server_version": "{VERSION2}", "seed_archive_sha256": "{DIGEST}"}}\n'
        ),
        "docs/seed_manifest.json": f'{{"compatible_server_version": "{VERSION2}"}}\n',
        "seed_library/seed_manifest.json": f'{{"compatible_server_version": "{VERSION2}"}}\n',
        SNAPSHOT: _snapshot(),
        "docs/distribution_evidence.json": _evidence_manifest(),
        EVIDENCE: EVIDENCE_BYTES.decode("utf-8"),
        f"docs/RELEASE_NOTES_{VERSION2}.md": (
            f"# {VERSION2} 版本说明\n\n"
            f"- 上一版本：{PREVIOUS}\n"
            f"- [BUG-150](work-items/BUG-150.md)\n"
            f"- [发布记录](validation/RELEASE-{VERSION2}.md)\n"
            f"- [版本文件](../version.py)\n"
        ),
        POSTCHECK: (
            "# 发布后附件核对记录\n\n"
            f"## v{VERSION2}（预发布）\n\n"
            f"- Release：[v{VERSION2}]({_release_url(VERSION2)})\n"
            f"- 种子包 SHA256 `{DIGEST}`\n\n"
            f"{_version_asset_table(VERSION2)}\n"
        ),
        f"docs/validation/RELEASE-{VERSION2}.md": (
            f"# 发布记录 {VERSION2}\n\n"
            f"- 上一版本：{PREVIOUS}\n"
            f"- Release URL：{_release_url(VERSION2)}\n"
            f"- 种子包 SHA256 `{DIGEST}`\n"
            "- source.zip 摘要见同名 sidecar。\n"
            "- 发布后核对：发布后执行，当前未验证。\n\n"
            f"{_version_asset_table(VERSION2)}\n\n"
            "## 逐 ID 状态核对\n\n"
            "| ID | 技术状态 | 交付版本 | 卡首页 | 主台账 | 差异说明 | 实际 Release |\n"
            "| --- | --- | --- | --- | --- | --- | --- |\n"
            f"| [BUG-150](../work-items/BUG-150.md) | 已交付 {VERSION2} | {VERSION2} "
            f"| 已交付 {VERSION2} | 已交付 {VERSION2} | 无 | v{VERSION2} |\n"
        ),
        "docs/BACKLOG.md": (
            "# 台账\n\n"
            "| ID / 工作卡 | 优先级 | 当前状态 | 目标版本 | 简短剩余工作 |\n"
            "| --- | --- | --- | --- | --- |\n"
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 已交付 {VERSION2} | {VERSION2} "
            "| 已交付。 |\n"
        ),
        "docs/BACKLOG_COMPLETED.md": (
            "# 开发台账完成事项归档\n\n"
            "| ID | 优先级 | 状态 | 目标版本 | 完成摘要与证据 |\n"
            "| --- | --- | --- | --- | --- |\n"
        ),
        "docs/work-items/BUG-150.md": (f"# BUG-150 snapshot gate\n\n- 分类：已交付 {VERSION2}\n"),
    }


def _release_url(version: str) -> str:
    return f"https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v{version}"


def _version_asset_table(version: str) -> str:
    rows = "\n".join(
        f"| `MCP_CREO_MechDog-{version}-{name}` | `{'b' * 64}` |"
        for name in (
            "source.zip",
            "source.zip.sha256",
            "seed-library.zip",
            "seed-library.zip.sha256",
        )
    )
    return f"| 附件 | SHA256 |\n| --- | --- |\n{rows}"


class DeliverySnapshotGateTest(unittest.TestCase):
    """DEV-083 R1/R2: a frozen delivery snapshot makes the table prove itself."""

    def run_gate(self, files: dict[str, str]) -> list[str]:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            return validate_release_records(VERSION2, root=root)

    def test_complete_snapshot_fixture_passes(self):
        self.assertEqual(self.run_gate(_snapshot_files()), [])

    def test_release_delivery_ids_reads_the_frozen_set(self):
        files = _snapshot_files()

        def read(name: str) -> str | None:
            return files.get(name)

        self.assertEqual(release_delivery_ids(VERSION2, read), {"BUG-150"})

    def test_replaced_delivery_id_is_rejected(self):
        files = _snapshot_files()
        files[f"docs/validation/RELEASE-{VERSION2}.md"] = files[
            f"docs/validation/RELEASE-{VERSION2}.md"
        ].replace("[BUG-150]", "[BUG-005]")
        files["docs/BACKLOG.md"] += (
            f"| [BUG-005](work-items/BUG-005.md) | P1 | 已交付 {VERSION2} | {VERSION2} | 已交付。 |\n"
        )
        files["docs/work-items/BUG-005.md"] = f"# BUG-005\n\n- 分类：已交付 {VERSION2}\n"
        problems = self.run_gate(files)
        self.assertTrue(any("missing frozen delivery id" in problem for problem in problems))
        self.assertTrue(any("not in the frozen delivery set" in problem for problem in problems))

    def test_missing_and_extra_delivery_ids_are_rejected(self):
        files = _snapshot_files()
        files[SNAPSHOT] = _snapshot(delivery_ids=["BUG-150", "BUG-151"])
        problems = self.run_gate(files)
        self.assertTrue(any("BUG-151" in problem and "missing" in problem for problem in problems))
        files = _snapshot_files()
        files[f"docs/validation/RELEASE-{VERSION2}.md"] = files[
            f"docs/validation/RELEASE-{VERSION2}.md"
        ].replace(
            f"| [BUG-150](../work-items/BUG-150.md) | 已交付 {VERSION2} | {VERSION2} "
            f"| 已交付 {VERSION2} | 已交付 {VERSION2} | 无 | v{VERSION2} |",
            f"| [BUG-150](../work-items/BUG-150.md) | 已交付 {VERSION2} | {VERSION2} "
            f"| 已交付 {VERSION2} | 已交付 {VERSION2} | 无 | v{VERSION2} |\n"
            f"| [BUG-005](../work-items/BUG-005.md) | 已交付 {VERSION2} | {VERSION2} "
            f"| 已交付 {VERSION2} | 已交付 {VERSION2} | 无 | v{VERSION2} |",
        )
        files["docs/BACKLOG.md"] += (
            f"| [BUG-005](work-items/BUG-005.md) | P1 | 已交付 {VERSION2} | {VERSION2} | 已交付。 |\n"
        )
        files["docs/work-items/BUG-005.md"] = f"# BUG-005\n\n- 分类：已交付 {VERSION2}\n"
        problems = self.run_gate(files)
        self.assertTrue(any("not in the frozen delivery set" in problem for problem in problems))

    def test_duplicate_snapshot_ids_are_rejected(self):
        files = _snapshot_files()
        files[SNAPSHOT] = _snapshot(delivery_ids=["BUG-150", "BUG-150"])
        problems = self.run_gate(files)
        self.assertTrue(any("more than once" in problem for problem in problems))

    def test_delivery_version_and_release_columns_are_checked(self):
        files = _snapshot_files()
        record = f"docs/validation/RELEASE-{VERSION2}.md"
        files[record] = files[record].replace(
            f"| {VERSION2} | 已交付 {VERSION2} | 已交付 {VERSION2} | 无 | v{VERSION2} |",
            f"| 0.25.0 | 已交付 {VERSION2} | 已交付 {VERSION2} | 无 | v0.25.0 |",
        )
        problems = self.run_gate(files)
        self.assertTrue(any("交付版本" in problem for problem in problems))
        self.assertTrue(any("实际 Release" in problem for problem in problems))

    def test_delivery_id_without_standalone_work_card_is_accepted(self):
        files = _snapshot_files()
        del files["docs/work-items/BUG-150.md"]
        for key in (
            f"docs/RELEASE_NOTES_{VERSION2}.md",
            f"docs/validation/RELEASE-{VERSION2}.md",
            "docs/BACKLOG.md",
        ):
            files[key] = (
                files[key]
                .replace("[BUG-150](../work-items/BUG-150.md)", "BUG-150")
                .replace("[BUG-150](work-items/BUG-150.md)", "BUG-150")
            )
        self.assertEqual(self.run_gate(files), [])

    def test_ledger_cell_wording_difference_is_allowed(self):
        files = _snapshot_files()
        record = f"docs/validation/RELEASE-{VERSION2}.md"
        files[record] = files[record].replace(
            f"| 已交付 {VERSION2} | 已交付 {VERSION2} | 无 | v{VERSION2} |",
            f"| 已交付 {VERSION2} | 已完成 | 轻量台账措辞可简化 | v{VERSION2} |",
        )
        self.assertEqual(self.run_gate(files), [])

    def test_archived_delivery_id_is_accepted(self):
        files = _snapshot_files()
        files["docs/BACKLOG.md"] = files["docs/BACKLOG.md"].replace(
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 已交付 {VERSION2} | {VERSION2} "
            "| 已交付。 |\n",
            "",
        )
        files["docs/BACKLOG_COMPLETED.md"] += (
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 已完成（{VERSION2} 交付） | "
            f"{VERSION2} | 已交付。 |\n"
        )
        self.assertEqual(self.run_gate(files), [])

    def test_batch_archived_delivery_id_is_accepted(self):
        files = _snapshot_files()
        files["docs/BACKLOG.md"] = files["docs/BACKLOG.md"].replace(
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 已交付 {VERSION2} | {VERSION2} "
            "| 已交付。 |\n",
            "",
        )
        files["docs/BACKLOG_COMPLETED.md"] += (
            "| 历史归档：旧版本结项（BUG） | — | 已完成（历史归档） | <=0.87.1 | BUG-150 |\n"
        )
        self.assertEqual(self.run_gate(files), [])

    def test_unknown_archived_state_is_not_delivered(self):
        files = _snapshot_files()
        files["docs/BACKLOG.md"] = files["docs/BACKLOG.md"].replace(
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 已交付 {VERSION2} | {VERSION2} "
            "| 已交付。 |\n",
            "",
        )
        files["docs/BACKLOG_COMPLETED.md"] += (
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 开发中 | {VERSION2} | 仍在开发。 |\n"
        )
        problems = self.run_gate(files)
        self.assertTrue(any("not a delivered class" in problem for problem in problems))

    def test_post_release_archived_delivery_id_keeps_frozen_ledger_cell_valid(self):
        files = _snapshot_files()
        files[SNAPSHOT] = _snapshot(remote_verification="verified")
        files["docs/BACKLOG.md"] = files["docs/BACKLOG.md"].replace(
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 已交付 {VERSION2} | {VERSION2} "
            "| 已交付。 |\n",
            "",
        )
        files["docs/BACKLOG_COMPLETED.md"] += (
            f"| [BUG-150](work-items/BUG-150.md) | P1 | 已完成（{VERSION2} 交付） | "
            f"{VERSION2} | 已交付。 |\n"
        )
        self.assertEqual(self.run_gate(files), [])

    def test_packaged_record_does_not_claim_future_remote_verification(self):
        files = _snapshot_files()
        record = f"docs/validation/RELEASE-{VERSION2}.md"
        files[record] = files[record].replace(
            "发布后核对：发布后执行，当前未验证。",
            f"发布后核对：`tools/check_release_assets.py --tag v{VERSION2}` → exit 0。",
        )
        problems = self.run_gate(files)
        self.assertTrue(any("claims remote verification" in problem for problem in problems))

    def test_pending_record_must_state_the_current_status(self):
        files = _snapshot_files()
        record = f"docs/validation/RELEASE-{VERSION2}.md"
        files[record] = files[record].replace("- 发布后核对：发布后执行，当前未验证。\n", "")
        problems = self.run_gate(files)
        self.assertTrue(any("发布后执行，当前未验证" in problem for problem in problems))

    def test_previous_version_mismatch_is_rejected(self):
        files = _snapshot_files()
        record = f"docs/validation/RELEASE-{VERSION2}.md"
        files[record] = files[record].replace(f"上一版本：{PREVIOUS}", "上一版本：0.24.0")
        problems = self.run_gate(files)
        self.assertTrue(any("上一版本" in problem for problem in problems))

    def test_snapshot_previous_tag_and_commit_are_checked(self):
        files = _snapshot_files()
        files[SNAPSHOT] = _snapshot(previous_release_tag="v0.24.0")
        self.assertTrue(any("previous_release_tag" in p for p in self.run_gate(files)))
        files = _snapshot_files()
        files[SNAPSHOT] = _snapshot(previous_release_commit="not-a-commit")
        self.assertTrue(any("previous_release_commit" in p for p in self.run_gate(files)))

    def test_missing_distribution_evidence_is_rejected(self):
        files = _snapshot_files()
        del files["docs/distribution_evidence.json"]
        problems = self.run_gate(files)
        self.assertTrue(any("distribution_evidence.json" in problem for problem in problems))

    def test_changed_approved_evidence_is_rejected(self):
        files = _snapshot_files()
        files[EVIDENCE] = "tampered\n"
        problems = self.run_gate(files)
        self.assertTrue(any("Approved evidence" in problem for problem in problems))

    def test_snapshot_checks_run_inside_the_source_zip(self):
        files = _snapshot_files()
        files[f"docs/validation/RELEASE-{VERSION2}.md"] = files[
            f"docs/validation/RELEASE-{VERSION2}.md"
        ].replace("[BUG-150]", "[BUG-005]")
        files["docs/BACKLOG.md"] += (
            f"| [BUG-005](work-items/BUG-005.md) | P1 | 已交付 {VERSION2} | {VERSION2} | 已交付。 |\n"
        )
        files["docs/work-items/BUG-005.md"] = f"# BUG-005\n\n- 分类：已交付 {VERSION2}\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, _snapshot_files())
            source = root / "source.zip"
            _write_zip(source, files)
            problems = validate_release_records(VERSION2, source, root=root)
        self.assertTrue(any("frozen delivery" in problem for problem in problems))


class UnitReportGateTest(unittest.TestCase):
    """BUG-137: a 全量通过 release claim requires a success=true unit report."""

    def _write_report(self, root: Path, **fields) -> None:
        report = {
            "version": VERSION,
            "tests_run": 10,
            "success": True,
            "failures": 0,
            "errors": 0,
            "skipped": 0,
        }
        report.update(fields)
        build = root / "build"
        build.mkdir(exist_ok=True)
        (build / "unit_test_report.json").write_text(json.dumps(report), encoding="utf-8")

    def _tree_with_claim(self, claim: str) -> dict[str, str]:
        files = _fixture_files()
        files[RECORD] = files[RECORD].rstrip() + f"\n\n## 离线结果\n\n- {claim}\n"
        return files

    def test_full_pass_claim_with_success_report_is_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, self._tree_with_claim("全量 unittest 10 项通过（0 跳过）"))
            self._write_report(root, success=True, tests_run=10)
            self.assertEqual(validate_release_records(VERSION, root=root), [])

    def test_full_pass_claim_with_failing_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, self._tree_with_claim("全量 unittest 4078 项通过（6 跳过）"))
            self._write_report(root, success=False, failures=0, errors=3, skipped=4)
            problems = validate_release_records(VERSION, root=root)
        self.assertTrue(
            any("全量 unittest 通过" in p and "success=False" in p for p in problems), problems
        )
        self.assertTrue(any("errors=3" in p and "skipped=4" in p for p in problems), problems)

    def test_full_pass_claim_without_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, self._tree_with_claim("全量 unittest 通过"))
            problems = validate_release_records(VERSION, root=root)
        self.assertTrue(any("missing or unreadable" in p for p in problems), problems)

    def test_record_without_a_pass_claim_does_not_require_a_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, _fixture_files())
            self.assertEqual(validate_release_records(VERSION, root=root), [])

    def test_negated_pass_claim_is_not_treated_as_a_claim(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = _fixture_files()
            files[RECORD] = files[RECORD].rstrip() + (
                "\n\n## 离线结果\n\n- 本机全量单测未跑，不宣称全量通过。\n"
            )
            _write_tree(root, files)
            problems = validate_release_records(VERSION, root=root)
        self.assertFalse(any("全量 unittest 通过" in p for p in problems), problems)

    def test_release_notes_in_release_notes_subdir_are_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = _fixture_files()
            del files[NOTES]
            files[f"docs/release-notes/RELEASE_NOTES_{VERSION}.md"] = (
                f"# {VERSION} 版本说明\n\n"
                f"- [BUG-119](../work-items/BUG-119.md)\n"
                f"- [发布记录](../validation/RELEASE-{VERSION}.md)\n"
                f"- [版本文件](../../version.py)\n"
            )
            _write_tree(root, files)
            self.assertEqual(validate_release_records(VERSION, root=root), [])


class PostReleaseBackfillGateTest(unittest.TestCase):
    """DEV-105: validate_post_release_backfill must reject pending snapshots or incomplete tables."""

    @staticmethod
    def _verified_postcheck(version: str = "0.47.1") -> str:
        a = "a" * 64
        b = "b" * 64
        c = "937dd2b289c28a2d77b845a23c47e7773bb92721"
        return (
            "# 发布后附件核对记录\n\n"
            f"## v{version}（2026-11-26，打包时点）\n\n"
            "- 远端校验发布后执行，当前未验证。\n\n"
            f"### v{version} 发布后核对\n\n"
            f"- 正式 Release `459515636` 发布于 2026-11-26 14:22:21 UTC，指向提交 `{c}`。\n"
            f"- `tools/check_release_assets.py --tag v{version}` 退出码 0：\n"
            f"| `MCP_CREO_MechDog-{version}-source.zip` | 100 | `{a}` |\n"
            f"| `MCP_CREO_MechDog-{version}-source.zip.sha256` | 10 | 一致 |\n"
            f"| `MCP_CREO_MechDog-{version}-seed-library.zip` | 100 | `{b}` |\n"
            f"| `MCP_CREO_MechDog-{version}-seed-library.zip.sha256` | 10 | 一致 |\n"
        )

    @staticmethod
    def _verified_snapshot(version: str = "0.47.1", status: str = "verified") -> str:
        return json.dumps(
            {"schema_version": 1, "version": version, "remote_verification": status},
            indent=2,
        )

    def test_valid_backfill_passes(self):
        from creo_mechdog.release_integrity import validate_post_release_backfill

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(
                root,
                {
                    "docs/releases/0.47.1.json": self._verified_snapshot(),
                    "docs/development/RELEASE-POSTCHECK-2026-11-07.md": self._verified_postcheck(),
                },
            )
            self.assertEqual(validate_post_release_backfill("0.47.1", root=root), [])

    def test_pending_snapshot_and_missing_subsection_fail(self):
        from creo_mechdog.release_integrity import validate_post_release_backfill

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(
                root,
                {
                    "docs/releases/0.47.1.json": self._verified_snapshot(status="pending"),
                    "docs/development/RELEASE-POSTCHECK-2026-11-07.md": "# 发布后附件核对记录\n",
                },
            )
            problems = validate_post_release_backfill("0.47.1", root=root)
        joined = "\n".join(problems)
        self.assertIn("remote_verification", joined)
        self.assertIn("发布后核对", joined)

    def test_subsection_missing_sha256_or_commit_fails(self):
        from creo_mechdog.release_integrity import validate_post_release_backfill

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bad = (
                "# 发布后附件核对记录\n\n"
                "### v0.47.1 发布后核对\n\n"
                "- 正式 Release 459515636，退出码 0\n"
                "| `MCP_CREO_MechDog-0.47.1-source.zip` |\n"
                "| `MCP_CREO_MechDog-0.47.1-source.zip.sha256` |\n"
                "| `MCP_CREO_MechDog-0.47.1-seed-library.zip` |\n"
                "| `MCP_CREO_MechDog-0.47.1-seed-library.zip.sha256` |\n"
            )
            _write_tree(
                root,
                {
                    "docs/releases/0.47.1.json": self._verified_snapshot(),
                    "docs/development/RELEASE-POSTCHECK-2026-11-07.md": bad,
                },
            )
            problems = validate_post_release_backfill("0.47.1", root=root)
        joined = "\n".join(problems)
        self.assertIn("40-hex", joined)
        self.assertIn("SHA256", joined)


class ReleasingVersionEntryGateTest(unittest.TestCase):
    """BUG-351: RELEASING.md and entry-point versions enforced pre-release, ZIP, and post-release."""

    VER = "0.112.2"
    PREV = "0.112.1"
    PREV_COMMIT = "d629651555937c7750e312f57bb51c2deccd038b"
    SEED_SHA = "c" * 64

    def _assets(self) -> list[str]:
        return [
            f"MCP_CREO_MechDog-{self.VER}-source.zip",
            f"MCP_CREO_MechDog-{self.VER}-source.zip.sha256",
            f"MCP_CREO_MechDog-{self.VER}-seed-library.zip",
            f"MCP_CREO_MechDog-{self.VER}-seed-library.zip.sha256",
        ]

    def _files(self, *, remote_verification: str = "pending") -> dict[str, str]:
        ver = self.VER
        prev = self.PREV
        assets = self._assets()
        asset_rows = "\n".join(f"| `{name}` | `{'d' * 64}` |" for name in assets)
        url = f"https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v{ver}"
        evidence_bytes = b"ok"
        evidence_sha = hashlib.sha256(evidence_bytes).hexdigest()
        return {
            "version.py": f'VERSION = "{ver}"\n',
            "README.md": f"# MCP_CREO_MechDog {ver}\n\n当前正式版 **{ver}**\n",
            "docs/seed_manifest.json": f'{{"compatible_server_version": "{ver}"}}\n',
            "seed_library/seed_manifest.json": f'{{"compatible_server_version": "{ver}"}}\n',
            "docs/seed_package.json": json.dumps(
                {
                    "compatible_server_version": ver,
                    "seed_archive_name": f"MCP_CREO_MechDog-{ver}-seed-library.zip",
                    "seed_archive_sha256": self.SEED_SHA,
                },
                indent=2,
            )
            + "\n",
            "docs/distribution_evidence.json": json.dumps(
                {
                    "schema_version": 1,
                    "files": [
                        {
                            "path": "docs/ev.txt",
                            "bytes": len(evidence_bytes),
                            "sha256": evidence_sha,
                        }
                    ],
                }
            )
            + "\n",
            "docs/ev.txt": "ok",
            "docs/development/RELEASING.md": (
                "# 分支、版本与源码发布\n\n"
                "## 版本约定\n\n"
                f"当前版本为 {ver}（2026-12-25 PATCH）。版本说明与证据见"
                f"[版本说明](../release-notes/RELEASE_NOTES_{ver}.md)与"
                f"[发布记录](../validation/RELEASE-{ver}.md)。\n\n"
                f"此前的 {prev}（2026-12-25 PATCH）。[版本说明](../release-notes/RELEASE_NOTES_{prev}.md)\n"
            ),
            f"docs/releases/{ver}.json": json.dumps(
                {
                    "schema_version": 1,
                    "version": ver,
                    "previous_version": prev,
                    "previous_release_tag": f"v{prev}",
                    "previous_release_commit": self.PREV_COMMIT,
                    "remote_verification": remote_verification,
                    "delivery_ids": ["BUG-351"],
                },
                indent=2,
            )
            + "\n",
            f"docs/release-notes/RELEASE_NOTES_{ver}.md": (
                f"# {ver} 版本说明\n\n上一版本：{prev}\n\n"
                f"- [发布记录](../validation/RELEASE-{ver}.md)\n"
            ),
            f"docs/validation/RELEASE-{ver}.md": (
                f"# 发布记录 {ver}\n\n"
                f"- 上一版本：{prev}（Tag `v{prev}`，Commit `{self.PREV_COMMIT}`）\n"
                f"- Release URL：{url}\n"
                "- 远端核对状态：发布后执行，当前未验证。\n"
                f"- 种子包 SHA256 `{self.SEED_SHA}`\n"
                "- 源码包摘要见同名 sidecar。\n\n"
                f"| 附件 | SHA256 |\n| --- | --- |\n{asset_rows}\n\n"
                "## 逐 ID 状态核对\n\n"
                "| ID | 交付版本 | 实际 Release |\n"
                "| --- | --- | --- |\n"
                f"| BUG-351 | {ver} | v{ver} |\n"
            ),
            "docs/development/RELEASE-POSTCHECK-2026-11-07.md": (
                "# 发布后附件核对记录\n\n"
                f"## v{ver}\n\n"
                f"### v{ver} 发布后核对\n\n"
                f"- Release: {url}\n"
                f"- Release `496911833`，提交 `{self.PREV_COMMIT}`，退出码 0\n"
                f"- 种子包 SHA256 `{self.SEED_SHA}`\n\n"
                f"| 附件 | SHA256 |\n| --- | --- |\n{asset_rows}\n"
            ),
            "docs/BACKLOG.md": "# 台账\n",
            "docs/BACKLOG_COMPLETED.md": (
                "# 完成档案\n\n"
                "| ID | 优先级 | 状态 | 目标版本 | 完成摘要与证据 |\n"
                "| --- | --- | --- | --- | --- |\n"
                f"| BUG-351 | P1 | 已完成（{ver} 交付） | {ver} | ok |\n"
            ),
        }

    def test_aligned_releasing_and_entries_pass_all_gates(self):
        from creo_mechdog.release_integrity import validate_post_release_backfill

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, self._files(remote_verification="pending"))
            source_zip = root / self._assets()[0]
            _write_zip(source_zip, self._files(remote_verification="pending"))
            self.assertEqual(validate_release_records(self.VER, source_zip, root=root), [])

            _write_tree(root, self._files(remote_verification="verified"))
            self.assertEqual(validate_post_release_backfill(self.VER, root=root), [])

    def test_stale_releasing_current_version_rejected_everywhere(self):
        from creo_mechdog.release_integrity import validate_post_release_backfill

        files = self._files(remote_verification="pending")
        files["docs/development/RELEASING.md"] = files["docs/development/RELEASING.md"].replace(
            f"当前版本为 {self.VER}", f"当前版本为 {self.PREV}", 1
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_tree(root, files)
            tree_problems = validate_release_records(self.VER, root=root)
            self.assertTrue(any("当前版本为" in p and self.PREV in p for p in tree_problems))

            source_zip = root / self._assets()[0]
            _write_zip(source_zip, files)
            _write_tree(root, self._files(remote_verification="pending"))
            zip_problems = validate_release_records(self.VER, source_zip, root=root)
            self.assertTrue(any(self._assets()[0] in p and "当前版本为" in p for p in zip_problems))

            verified_files = dict(files)
            verified_files[f"docs/releases/{self.VER}.json"] = self._files(
                remote_verification="verified"
            )[f"docs/releases/{self.VER}.json"]
            _write_tree(root, verified_files)
            post_problems = validate_post_release_backfill(self.VER, root=root)
            self.assertTrue(any("当前版本为" in p and self.PREV in p for p in post_problems))

    def test_stale_releasing_notes_or_record_link_rejected_everywhere(self):
        from creo_mechdog.release_integrity import validate_post_release_backfill

        for target, replacement, token in (
            (
                f"../release-notes/RELEASE_NOTES_{self.VER}.md",
                f"../release-notes/RELEASE_NOTES_{self.PREV}.md",
                f"RELEASE_NOTES_{self.VER}.md",
            ),
            (
                f"../validation/RELEASE-{self.VER}.md",
                f"../validation/RELEASE-{self.PREV}.md",
                f"RELEASE-{self.VER}.md",
            ),
        ):
            with self.subTest(token=token):
                files = self._files(remote_verification="pending")
                files["docs/development/RELEASING.md"] = files[
                    "docs/development/RELEASING.md"
                ].replace(target, replacement, 1)
                with tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    _write_tree(root, files)
                    problems = validate_release_records(self.VER, root=root)
                    self.assertTrue(any(token in p and "RELEASING.md" in p for p in problems))

                    files[f"docs/releases/{self.VER}.json"] = self._files(
                        remote_verification="verified"
                    )[f"docs/releases/{self.VER}.json"]
                    _write_tree(root, files)
                    post_problems = validate_post_release_backfill(self.VER, root=root)
                    self.assertTrue(any(token in p and "RELEASING.md" in p for p in post_problems))

    def test_post_release_rejects_stale_readme_and_seed_metadata(self):
        from creo_mechdog.release_integrity import validate_post_release_backfill

        mutations = (
            (
                "README.md",
                f"# MCP_CREO_MechDog {self.PREV}\n\n当前正式版 **{self.PREV}**\n",
                "README",
            ),
            (
                "docs/seed_package.json",
                json.dumps(
                    {
                        "compatible_server_version": self.PREV,
                        "seed_archive_name": f"MCP_CREO_MechDog-{self.PREV}-seed-library.zip",
                        "seed_archive_sha256": self.SEED_SHA,
                    }
                ),
                "seed_package.json",
            ),
            (
                "docs/seed_manifest.json",
                f'{{"compatible_server_version": "{self.PREV}"}}\n',
                "docs/seed_manifest.json",
            ),
            (
                "seed_library/seed_manifest.json",
                f'{{"compatible_server_version": "{self.PREV}"}}\n',
                "seed_library/seed_manifest.json",
            ),
        )
        for path, bad_text, expected in mutations:
            with self.subTest(path=path):
                files = self._files(remote_verification="verified")
                files[path] = bad_text
                with tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    _write_tree(root, files)
                    problems = validate_post_release_backfill(self.VER, root=root)
                    self.assertTrue(any(expected in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
