"""Prepare all version-bound release metadata in one step (DEV-154).

Updates ``version.py``, both seed manifests and the rebuilt seed archive digest,
README / RELEASING.md / SKILL.md version declarations, archives ``--delivery-ids``
from ``docs/BACKLOG.md`` into ``docs/BACKLOG_COMPLETED.md`` (recomputing counts),
and writes the delivery snapshot, release notes, release record and POSTCHECK
section in their frozen pre-publication (``pending``) shape.

Every generated record is validated with ``release_integrity.validate_release_records``
before any commit. ``--commit`` commits only the explicit list of written files;
``--run-unit`` then executes ``tools/test_unit.py`` on that frozen commit so
``tools/release_pipeline.py`` can strictly reuse the matching unit evidence.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from creo_mechdog import backlog_counts, release_integrity

SKILL_MD = ".agents/skills/creo-modeling/SKILL.md"
RELEASING_MD = "docs/development/RELEASING.md"
POSTCHECK = "docs/development/RELEASE-POSTCHECK-2026-11-07.md"
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    return raw.decode("utf-8-sig")


def _write_text(path: Path, text: str, *, default_newline: str | None = None) -> None:
    """Write UTF-8 text, preserving existing BOM and newline convention."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raw = path.read_bytes()
        bom = raw.startswith(b"\xef\xbb\xbf")
        newline = "\r\n" if b"\r\n" in raw else "\n"
    else:
        bom = False
        newline = default_newline or ("\r\n" if sys.platform == "win32" else "\n")
    normalized = text.replace("\r\n", "\n").replace("\n", newline)
    encoding = "utf-8-sig" if bom else "utf-8"
    path.write_bytes(normalized.encode(encoding))


def _write_json(path: Path, data: dict, *, default_newline: str = "\n") -> None:
    _write_text(
        path, json.dumps(data, ensure_ascii=False, indent=2) + "\n", default_newline=default_newline
    )


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}"
        )
    return proc.stdout.strip()


def ensure_clean_tracked(root: Path) -> None:
    status = _git(root, "status", "--porcelain", "--untracked-files=no")
    if status:
        raise RuntimeError(
            "Working tree has uncommitted tracked changes; commit or stash them before "
            f"preparing release metadata:\n{status}"
        )


def _version_tuple(text: str) -> tuple[int, int, int]:
    if not VERSION_RE.fullmatch(text):
        raise ValueError(f"Version {text!r} must be MAJOR.MINOR.PATCH")
    major, minor, patch = (int(part) for part in text.split("."))
    return major, minor, patch


def _bump_kind(previous: str, version: str) -> str:
    p_major, p_minor, _ = _version_tuple(previous)
    c_major, c_minor, _ = _version_tuple(version)
    if c_major != p_major:
        return "MAJOR"
    if c_minor != p_minor:
        return "MINOR"
    return "PATCH"


def _clean_cell(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.replace("|", "/")).strip()
    return cleaned.rstrip("。")


def _parse_open_rows(backlog: str) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    for line in backlog.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and re.fullmatch(r"(?:BUG|FEAT|DEV)-\d+", cells[0]):
            if cells[0] in rows:
                raise RuntimeError(f"Duplicate open ID in docs/BACKLOG.md: {cells[0]}")
            rows[cells[0]] = {
                "id": cells[0],
                "priority": cells[1],
                "status": cells[2],
                "target": cells[3],
                "goal": cells[4] if len(cells) >= 5 else "",
                "line": line,
            }
    return rows


def _update_backlog_counts(text: str) -> str:
    _, section_counts, _ = backlog_counts._parse_sections(text)
    per_prefix = Counter(prefix for prefix, _ in backlog_counts._ID_ROW.findall(text))
    total = sum(per_prefix.values())
    declared = (
        f"当前唯一 ID **{total}**（BUG **{per_prefix['BUG']}**、FEAT **{per_prefix['FEAT']}**、"
        f"DEV **{per_prefix['DEV']}**）"
    )
    text, n = backlog_counts._DECLARED.subn(lambda _: declared, text, count=1)
    if n != 1:
        raise RuntimeError("docs/BACKLOG.md is missing the declared count line")

    section = backlog_counts._COUNTS_SECTION.search(text)
    if section is None:
        raise RuntimeError("docs/BACKLOG.md is missing '## 使用与计数'")

    def repl_row(match: re.Match[str]) -> str:
        category = match.group(2).strip()
        if category not in section_counts:
            return match.group(0)
        return (
            f"{match.group(1)}{category}{match.group(3)}{section_counts[category]}{match.group(5)}"
        )

    updated_block = re.sub(
        r"^(\|\s*)([^|\n]+?)(\s*\|\s*)(\d+)(\s*\|\s*)$",
        repl_row,
        section.group(1),
        flags=re.MULTILINE,
    )
    return text[: section.start(1)] + updated_block + text[section.end(1) :]


def archive_delivery_ids(
    backlog: str,
    archive: str,
    delivery_ids: list[str],
    *,
    version: str,
    item_summaries: dict[str, str],
    summary: str,
    native_note: str,
    today: str,
) -> tuple[str, str]:
    """Move ``delivery_ids`` from BACKLOG.md to BACKLOG_COMPLETED.md and recompute counts."""
    open_rows = _parse_open_rows(backlog)
    missing = [wid for wid in delivery_ids if wid not in open_rows]
    if missing:
        raise RuntimeError(
            f"delivery_ids {missing} are not open rows in docs/BACKLOG.md; "
            "refusing to archive IDs that are not tracked as open"
        )

    new_archive_rows: list[str] = []
    for wid in delivery_ids:
        info = open_rows[wid]
        raw_summary = item_summaries.get(wid) or summary or info["goal"] or wid
        summary_cell = _clean_cell(raw_summary)
        new_archive_rows.append(
            f"| {wid} | {info['priority']} | 已完成（{version} 交付） | {version} | "
            f"{summary_cell}。见[发布记录](validation/RELEASE-{version}.md)。 |"
        )

    remove_lines = {open_rows[wid]["line"] for wid in delivery_ids}
    chunks = re.split(r"(?m)(?=^##\s+)", backlog)
    rebuilt_chunks: list[str] = []
    id_row_re = re.compile(r"^\|\s*(?:BUG|FEAT|DEV)-\d+", re.MULTILINE)
    for chunk in chunks:
        heading_match = re.match(r"^##\s+(.+?)\s*$", chunk, re.MULTILINE)
        title = heading_match.group(1) if heading_match else ""
        filtered = "\n".join(line for line in chunk.splitlines() if line not in remove_lines)
        if title and title != "使用与计数" and not id_row_re.search(filtered):
            sub = re.split(r"(?m)(?=^\|)", filtered)
            if len(sub) > 1 and sub[0].strip():
                # Replace the leftover empty markdown table with a plain sentence.
                non_table = "\n".join(part for part in sub if not part.lstrip().startswith("|"))
                filtered = (
                    non_table.rstrip("\n")
                    + "\n\n当前无开放待办（本版已归档，详见[完成档案](BACKLOG_COMPLETED.md)）。\n\n"
                )
                filtered = re.sub(r"\n{3,}", "\n\n", filtered)
        rebuilt_chunks.append(filtered.rstrip("\n") + "\n\n")

    new_backlog = re.sub(r"\n{3,}", "\n\n", "".join(rebuilt_chunks)).lstrip("\n")
    total = len(backlog_counts._ID_ROW.findall(new_backlog))

    ids_label = "、".join(f"`{wid}`" for wid in delivery_ids)
    dynamic_entry = (
        f"- {today}（v{version}）交付并归档 {ids_label}：{summary}。{native_note}"
        f"开放台账维持 **{total}** 项。\n"
    )
    heading_match = re.search(r"^## 近期动态\s*$", new_backlog, flags=re.MULTILINE)
    if heading_match is not None:
        insert_at = heading_match.end()
        new_backlog = (
            new_backlog[:insert_at]
            + "\n\n"
            + dynamic_entry.rstrip("\n")
            + "\n\n"
            + new_backlog[insert_at:].lstrip("\n")
        )

    new_backlog = _update_backlog_counts(new_backlog)
    report = backlog_counts.summarize(new_backlog)
    if not report["consistent"]:
        raise RuntimeError(f"Updated BACKLOG.md failed count check: {report['problems']}")

    archive_lines = archive.splitlines()
    sep_index = None
    for index, line in enumerate(archive_lines):
        if (
            line.strip().startswith("|")
            and set(line.replace("|", "").replace("-", "").replace(":", "").strip()) == set()
        ):
            if "-" in line:
                sep_index = index
                break
    if sep_index is None:
        raise RuntimeError("docs/BACKLOG_COMPLETED.md table separator not found")
    archive_lines[sep_index + 1 : sep_index + 1] = new_archive_rows
    return new_backlog, "\n".join(archive_lines) + "\n"


def _build_seed_digest(root: Path) -> tuple[str, str]:
    spec = importlib.util.spec_from_file_location(
        "mechdog_package_seeds", root / "tools/package_seeds.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="prepare_seeds_") as tmp:
        p1 = Path(tmp) / "s1.zip"
        p2 = Path(tmp) / "s2.zip"
        d1 = module.build_seed_archive(root, p1)
        d2 = module.build_seed_archive(root, p2)
    if d1 != d2:
        raise RuntimeError(f"Seed archive rebuild is not deterministic: {d1} != {d2}")
    return d1, f"MCP_CREO_MechDog-{release_integrity.read_version(root)}-seed-library.zip"


def _parse_id_summaries(pairs: list[str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise ValueError(f"--item-summary expects ID=文本, got {pair!r}")
        key, value = pair.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Z]+-\d+", key):
            raise ValueError(f"Invalid ID in --item-summary: {key!r}")
        result[key] = value.strip()
    return result


def prepare_metadata(
    root: Path,
    *,
    version: str,
    delivery_ids: list[str],
    summary: str,
    item_summaries: dict[str, str] | None = None,
    change_bullets: list[str] | None = None,
    native_note: str = "纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。",
    today: str | None = None,
    force: bool = False,
) -> list[str]:
    """Write all pre-release metadata files and return relative POSIX paths written."""
    root = Path(root).resolve()
    item_summaries = item_summaries or {}
    today = today or date.today().isoformat()
    previous = release_integrity.read_version(root)
    if _version_tuple(version) <= _version_tuple(previous):
        raise RuntimeError(f"Target version {version} must be newer than current {previous}")
    if summary.strip() == "":
        raise ValueError("summary must not be empty")

    snapshot_rel = f"docs/releases/{version}.json"
    notes_rel = f"docs/release-notes/RELEASE_NOTES_{version}.md"
    record_rel = f"docs/validation/RELEASE-{version}.md"
    for rel in (snapshot_rel, notes_rel, record_rel):
        if (root / rel).exists() and not force:
            raise RuntimeError(f"{rel} already exists; pass --force to overwrite release metadata")
    postcheck_path = root / POSTCHECK
    postcheck_text = _read_text(postcheck_path)
    if (
        f"## v{version}\n" in postcheck_text
        or f"## v{version} " in postcheck_text
        or f"## v{version}\r\n" in postcheck_text
    ):
        if not force:
            raise RuntimeError(f"{POSTCHECK} already has a '## v{version}' section")

    previous_commit = _git(root, "rev-parse", f"v{previous}^{{commit}}")
    if not re.fullmatch(r"[0-9a-f]{40}", previous_commit):
        raise RuntimeError(f"Cannot resolve tag v{previous} to a 40-hex commit")

    written: list[str] = []

    def write_rel(rel: str, content: str, *, default_newline: str | None = None) -> None:
        _write_text(root / rel, content, default_newline=default_newline)
        if rel not in written:
            written.append(rel)

    # 1. version.py + seed manifests + rebuilt seed digest + seed_package.json
    vtext = _read_text(root / "version.py")
    vtext, n = re.subn(
        r"^VERSION\s*=\s*['\"][^'\"]+['\"]",
        f'VERSION = "{version}"',
        vtext,
        count=1,
        flags=re.MULTILINE,
    )
    if n != 1:
        raise RuntimeError("version.py has no literal VERSION assignment")
    write_rel("version.py", vtext)

    for manifest_rel in ("docs/seed_manifest.json", "seed_library/seed_manifest.json"):
        manifest_path = root / manifest_rel
        if manifest_path.is_file():
            manifest = json.loads(_read_text(manifest_path))
            manifest["compatible_server_version"] = version
            _write_json(manifest_path, manifest)
            if manifest_rel not in written:
                written.append(manifest_rel)

    seed_digest, seed_name = _build_seed_digest(root)
    seed_record_path = root / release_integrity.TRUSTED_RECORD
    seed_record = json.loads(_read_text(seed_record_path))
    seed_record["compatible_server_version"] = version
    seed_record["seed_archive_name"] = seed_name
    seed_record["seed_archive_sha256"] = seed_digest
    _write_json(seed_record_path, seed_record)
    written.append(release_integrity.TRUSTED_RECORD)

    # Counts phrase preserved from README current paragraph so tool/seed counts stay real.
    readme_path = root / "README.md"
    readme_text = _read_text(readme_path)
    counts_match = re.search(
        r"公开工具 \d+ / 默认 compact \d+，内置种子 \d+ 枚，内置工程配方 \d+ 篇", readme_text
    )
    counts_phrase = counts_match.group(0) if counts_match else "内置能力矩阵保持不变"
    bump_kind = _bump_kind(previous, version)
    ids_inline = "、".join(f"`{wid}`" for wid in delivery_ids)
    ids_bt = ids_inline

    # 2. README.md
    readme_text = re.sub(
        r"^#\s+MCP_CREO_MechDog\s+\S+",
        f"# MCP_CREO_MechDog {version}",
        readme_text,
        count=1,
        flags=re.MULTILINE,
    )
    readme_text = readme_text.replace(f"version-{previous}-blue", f"version-{version}-blue", 1)
    new_readme_current = (
        f"当前正式版 **{version}**（{today} {bump_kind}，{counts_phrase}）。{native_note}"
        f"交付 {ids_inline}：{summary} "
        f"[版本说明](docs/release-notes/RELEASE_NOTES_{version}.md) · "
        f"[发布记录](docs/validation/RELEASE-{version}.md) · "
        f"[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v{version}) · "
        f"[上一版 {previous}](docs/release-notes/RELEASE_NOTES_{previous}.md)"
    )
    readme_text, n = re.subn(
        r"^当前正式版\s*\*\*[^*]+\*\*[^\n]*$",
        lambda _: new_readme_current,
        readme_text,
        count=1,
        flags=re.MULTILINE,
    )
    if n != 1:
        raise RuntimeError("README.md current release paragraph not found")
    write_rel("README.md", readme_text)

    # 3. RELEASING.md
    releasing_path = root / RELEASING_MD
    releasing_text = _read_text(releasing_path)
    heading = release_integrity._RELEASING_VERSION_HEADING.search(releasing_text)
    if heading is None:
        raise RuntimeError(f"{RELEASING_MD} missing '## 版本约定'")
    rest = releasing_text[heading.end() :]
    next_h = re.search(r"^##\s+", rest, re.MULTILINE)
    sec_end = heading.end() + (next_h.start() if next_h else len(rest))
    section = releasing_text[heading.end() : sec_end]
    paragraphs = re.split(r"(\r?\n\s*\r?\n)", section)
    replaced_lead = False
    for i in range(0, len(paragraphs), 2):
        if "当前版本为" in paragraphs[i]:
            old_lead = paragraphs[i].strip()
            prev_lead = (
                "此前的 " + old_lead[len("当前版本为") :].lstrip()
                if old_lead.startswith("当前版本为")
                else old_lead
            )
            lead = (
                f"当前版本为 {version}（{today} {bump_kind}，{counts_phrase}）。{native_note}"
                f"交付 {ids_bt}：{summary} "
                f"[版本说明](../release-notes/RELEASE_NOTES_{version}.md) · "
                f"[发布记录](../validation/RELEASE-{version}.md)"
            )
            sep = paragraphs[i + 1] if i + 1 < len(paragraphs) else "\n\n"
            lead_prefix = re.match(r"\s*", paragraphs[i]).group(0)
            paragraphs[i : i + 2] = [lead_prefix + lead, sep, prev_lead]
            replaced_lead = True
            break
    if not replaced_lead:
        raise RuntimeError(f"{RELEASING_MD} '当前版本为' paragraph not found")
    new_section = "".join(paragraphs)
    write_rel(
        RELEASING_MD, releasing_text[: heading.end()] + new_section + releasing_text[sec_end:]
    )

    # 4. SKILL.md baseline version
    skill_path = root / SKILL_MD
    if skill_path.is_file():
        skill_text = _read_text(skill_path)
        skill_text, n = re.subn(
            r"基线版本\s*\*\*[^*]+\*\*", f"基线版本 **{version}**", skill_text, count=1
        )
        if n != 1:
            raise RuntimeError(f"{SKILL_MD} missing '基线版本 **X.Y.Z**'")
        write_rel(SKILL_MD, skill_text)

    # 5. BACKLOG.md + BACKLOG_COMPLETED.md
    backlog_path = root / "docs/BACKLOG.md"
    archive_path = root / "docs/BACKLOG_COMPLETED.md"
    new_backlog, new_archive = archive_delivery_ids(
        _read_text(backlog_path),
        _read_text(archive_path),
        delivery_ids,
        version=version,
        item_summaries=item_summaries,
        summary=summary,
        native_note=native_note,
        today=today,
    )
    write_rel("docs/BACKLOG.md", new_backlog)
    write_rel("docs/BACKLOG_COMPLETED.md", new_archive)

    # 6. Snapshot JSON (LF to match sibling files and .gitattributes)
    snapshot = {
        "schema_version": 1,
        "version": version,
        "previous_version": previous,
        "previous_release_tag": f"v{previous}",
        "previous_release_commit": previous_commit,
        "remote_verification": "pending",
        "delivery_ids": list(delivery_ids),
        "frozen_on": today,
    }
    write_rel(
        snapshot_rel,
        json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n",
        default_newline="\n",
    )

    # 7. Release notes
    notes_header = (
        f"上一版本：{previous}（提交 `{previous_commit}`）。本版 **{version}**（{today} {bump_kind}，"
        f"{counts_phrase}）。{native_note}交付 {ids_inline}。\n\n"
    )
    bullets = change_bullets or [
        f"{item_summaries.get(wid) or summary}（`{wid}`）。" for wid in delivery_ids
    ]
    notes_body = "\n".join(f"- {b}" for b in bullets)
    notes_body += f"\n- 已知边界与验证口径见[发布记录](../validation/RELEASE-{version}.md)。\n"
    write_rel(
        notes_rel,
        f"# MCP_CREO_MechDog {version}\n\n{notes_header}{notes_body}",
        default_newline="\n",
    )

    # 8. Release record (pre-publication pending state)
    src_zip, src_sc, seed_zip, seed_sc = release_integrity.expected_assets(version)
    rows_md = []
    for wid in delivery_ids:
        desc = _clean_cell(item_summaries.get(wid) or summary)
        rows_md.append(
            f"| {wid} | {wid.split('-', 1)[0]} | 已完成（{version} 交付） | {version} | v{version} | "
            f"{desc}；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |"
        )
    record_text = (
        f"# RELEASE-{version} 发布记录\n\n"
        f"上一版本：{previous}（提交 `{previous_commit}`）。本版 **{version}**（{today} {bump_kind}，"
        f"{counts_phrase}）。{native_note}交付 {ids_inline}。\n\n"
        f"GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v{version}\n\n"
        f"- `{src_zip}` 的摘要见同名 sidecar `{src_sc}`。\n"
        f"- `{seed_zip}` 的摘要见同名 sidecar `{seed_sc}`。种子包 SHA256 为 `{seed_digest}`。\n\n"
        "远端核对将在发布后执行，当前未验证。\n\n"
        "## 逐 ID 状态核对\n\n"
        "| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        + "\n".join(rows_md)
        + f"\n\n## 验证与前版核对\n\n"
        f"本版相对 `v{previous}` 的交付边界：{summary} {native_note}"
        "种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。\n\n"
        "本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，"
        "发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。\n"
    )
    write_rel(record_rel, record_text, default_newline="\n")

    # 9. POSTCHECK section
    section_text = (
        f"## v{version}\n\n"
        f"GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v{version}\n\n"
        f"- `{src_zip}` 的摘要见同名 sidecar `{src_sc}`。\n"
        f"- `{seed_zip}` 的摘要见同名 sidecar `{seed_sc}`。种子包 SHA256 为 `{seed_digest}`。\n\n"
        "远端核对将在发布后执行，当前未验证。\n\n"
    )
    first_h = re.search(r"^##\s+v", postcheck_text, flags=re.MULTILINE)
    if first_h is None:
        updated_postcheck = postcheck_text.rstrip("\n") + "\n\n" + section_text
    else:
        updated_postcheck = (
            postcheck_text[: first_h.start()] + section_text + postcheck_text[first_h.start() :]
        )
    write_rel(POSTCHECK, updated_postcheck)

    problems = release_integrity.validate_release_records(version, root=root)
    if problems:
        raise RuntimeError(
            "Generated release records failed validation:\n  - " + "\n  - ".join(problems)
        )
    return written


def run_preflight_checks(root: Path, version: str) -> None:
    env = dict(__import__("os").environ)
    env.pop("PYTHONPATH", None)
    commands = [
        [
            sys.executable,
            str(root / "tools/check_release_records.py"),
            "--version",
            version,
            "--root",
            str(root),
        ],
        [
            sys.executable,
            str(root / "tools/check_backlog_counts.py"),
            "--file",
            str(root / "docs/BACKLOG.md"),
        ],
        [sys.executable, str(root / "tools/check_doc_links.py"), "--root", str(root)],
        [sys.executable, str(root / "tools/check_doc_drift.py"), "--root", str(root)],
    ]
    for cmd in commands:
        proc = subprocess.run(
            cmd,
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Preflight check failed ({proc.returncode}): {Path(cmd[1]).name}\n"
                f"{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
            )
        print(f"[OK] {Path(cmd[1]).name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Target release version X.Y.Z")
    parser.add_argument(
        "--delivery-ids", required=True, help="Comma-separated work IDs to deliver and archive"
    )
    parser.add_argument("--summary", required=True, help="One-paragraph release summary")
    parser.add_argument(
        "--item-summary",
        action="append",
        default=[],
        help="Repeatable ID=摘要 for archive/per-ID rows",
    )
    parser.add_argument(
        "--change",
        action="append",
        default=[],
        help="Repeatable release-note bullet (default: derived from summaries)",
    )
    parser.add_argument(
        "--native-note",
        default="纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。",
        help="Native rebuild statement used in notes/README/RELEASING",
    )
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting already generated files for this version",
    )
    parser.add_argument(
        "--no-check",
        action="store_true",
        help="Skip subprocess doc checks (in-process record gate still runs)",
    )
    parser.add_argument(
        "--commit", action="store_true", help="Commit only the generated metadata files"
    )
    parser.add_argument(
        "--run-unit",
        action="store_true",
        help="Run tools/test_unit.py after commit so release_pipeline can reuse the matching report",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    delivery_ids = [part.strip() for part in args.delivery_ids.split(",") if part.strip()]
    if not delivery_ids:
        parser.error("--delivery-ids must list at least one ID")

    try:
        ensure_clean_tracked(root)
        written = prepare_metadata(
            root,
            version=args.version,
            delivery_ids=delivery_ids,
            summary=args.summary,
            item_summaries=_parse_id_summaries(args.item_summary),
            change_bullets=args.change or None,
            native_note=args.native_note,
            force=args.force,
        )
        if not args.no_check:
            run_preflight_checks(root, args.version)

        commit_sha = None
        if args.commit:
            _git(root, "add", "--", *written)
            title = f"{delivery_ids[0]}: 准备 v{args.version} 发布元数据（交付 {', '.join(delivery_ids)}）"
            _git(root, "commit", "-m", title)
            commit_sha = _git(root, "rev-parse", "HEAD")
            ensure_clean_tracked(root)
            print(f"[OK] committed metadata at {commit_sha}")

        if args.run_unit:
            print("[RUN] tools/test_unit.py on frozen commit ...", flush=True)
            proc = subprocess.run([sys.executable, str(root / "tools/test_unit.py")], cwd=root)
            if proc.returncode != 0:
                raise RuntimeError(f"tools/test_unit.py failed with exit code {proc.returncode}")

        print(
            json.dumps(
                {
                    "version": args.version,
                    "delivery_ids": delivery_ids,
                    "commit": commit_sha or _git(root, "rev-parse", "HEAD"),
                    "files_written": written,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except Exception as exc:
        print(f"prepare_release failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
