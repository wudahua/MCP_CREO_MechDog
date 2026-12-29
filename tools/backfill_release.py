"""Post-release verification, backfill, optional push and UTF-8 short card (DEV-154).

Run after ``tools/release_pipeline.py`` completes its nine stages. Verifies remote
state independently, updates ``docs/releases/<v>.json``, ``docs/validation/RELEASE-<v>.md``
and ``docs/development/RELEASE-POSTCHECK-2026-11-07.md``, runs the post-release
record gates, and optionally commits, pushes ``main`` and posts a UTF-8 ``[FROM:CREO]``
short card via ``gh --body-file`` (never through shell command-line interpolation).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from creo_mechdog import release_integrity, unit_evidence
from creo_mechdog.source_provenance import local_provenance

POSTCHECK = "docs/development/RELEASE-POSTCHECK-2026-11-07.md"
PENDING_NOTE = "发布后执行，当前未验证"


def _read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig")


def _write_text(path: Path, text: str, *, default_newline: str = "\n") -> None:
    raw = path.read_bytes() if path.exists() else b""
    bom = raw.startswith(b"\xef\xbb\xbf")
    newline = ("\r\n" if b"\r\n" in raw else "\n") if raw else default_newline
    normalized = text.replace("\r\n", "\n").replace("\n", newline)
    path.write_bytes(normalized.encode("utf-8-sig" if bom else "utf-8"))


def _write_json(path: Path, data: dict) -> None:
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    _write_text(
        path,
        (json.dumps(data, ensure_ascii=False, indent=2) + "\n").replace("\n", newline),
    )


def _run_proc(args: list[str], *, cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(args)}\n"
            f"{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
        )
    return proc


def _git(root: Path, *args: str, check: bool = True) -> str:
    proc = _run_proc(["git", *args], cwd=root, check=check)
    return proc.stdout.strip()


def _ensure_clean_tracked(root: Path) -> None:
    status = _git(root, "status", "--porcelain", "--untracked-files=no")
    if status:
        raise RuntimeError(f"Working tree has tracked changes before backfill:\n{status}")


def _load_matching_unit_report(root: Path, version: str) -> dict[str, Any] | None:
    report_path = root / "build/unit_test_report.json"
    report = unit_evidence.load_json(report_path)
    state = unit_evidence.load_run(report_path)
    if not report or not state:
        return None
    if report.get("success") is not True or state.get("success") is not True:
        return None
    if state.get("status") != "completed":
        return None
    if report.get("version") != version or state.get("version") != version:
        return None
    if not report.get("run_id") or report.get("run_id") != state.get("run_id"):
        return None
    if int(report.get("failures", 1)) != 0 or int(report.get("errors", 1)) != 0:
        return None
    fp = local_provenance(root).get("source_fingerprint")
    if not fp or (report.get("source") or {}).get("source_fingerprint") != fp:
        return None
    if (state.get("source") or {}).get("source_fingerprint") != fp:
        return None
    return report


def verify_remote_assets(
    root: Path,
    *,
    version: str,
    repo: str,
    assets_dir: Path,
    expected_commit: str,
    run_download_check: bool = True,
) -> dict[str, Any]:
    tag = f"v{version}"
    ls_proc = _run_proc(
        [
            "git",
            "ls-remote",
            "origin",
            f"refs/tags/{tag}",
            f"refs/tags/{tag}^{{}}",
            "refs/heads/main",
        ],
        cwd=root,
    )
    refs: dict[str, str] = {}
    for line in ls_proc.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2:
            refs[parts[1]] = parts[0]
    tag_commit = refs.get(f"refs/tags/{tag}^{{}}") or refs.get(f"refs/tags/{tag}")
    if tag_commit != expected_commit:
        raise RuntimeError(
            f"Remote tag {tag} resolves to {tag_commit}, expected frozen commit {expected_commit}"
        )

    api_proc = _run_proc(["gh", "api", f"repos/{repo}/releases/tags/{tag}"], cwd=root)
    info = json.loads(api_proc.stdout)
    if not isinstance(info, dict) or not info.get("id"):
        raise RuntimeError(f"Unexpected gh api release payload for {tag}")

    local_assets: dict[str, dict[str, Any]] = {}
    for name in release_integrity.expected_assets(version):
        path = Path(assets_dir) / name
        if not path.is_file():
            raise RuntimeError(f"Local release asset missing: {path}")
        data = path.read_bytes()
        local_assets[name] = {
            "path": path,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    remote_assets = {a.get("name"): a for a in info.get("assets") or [] if isinstance(a, dict)}
    for name, entry in local_assets.items():
        remote = remote_assets.get(name)
        if remote is None:
            raise RuntimeError(f"Remote release is missing asset {name}")
        if int(remote.get("size", -1)) != entry["size"]:
            raise RuntimeError(f"Asset {name} remote size differs from local size")
        digest = str(remote.get("digest") or "").lower().removeprefix("sha256:")
        if digest and digest != entry["sha256"]:
            raise RuntimeError(f"Asset {name} remote API digest differs from local sha256")

    download_exit = "skipped (already verified by pipeline Stage 9)"
    if run_download_check:
        _run_proc(
            [
                sys.executable,
                str(root / "tools/check_release_assets.py"),
                "--tag",
                tag,
                "--version",
                version,
            ],
            cwd=root,
        )
        download_exit = "exit 0"

    return {
        "release_id": info["id"],
        "published_at": info.get("published_at") or "",
        "html_url": info.get("html_url") or f"https://github.com/{repo}/releases/tag/{tag}",
        "tag_commit": tag_commit,
        "remote_main": refs.get("refs/heads/main") or "",
        "assets": local_assets,
        "download_check": download_exit,
    }


def apply_backfill_files(
    root: Path,
    *,
    version: str,
    remote: dict[str, Any],
    unit_report: dict[str, Any] | None,
    repo: str,
    today: str | None = None,
) -> list[str]:
    """Update the three post-release documents (idempotent if already verified)."""
    root = Path(root)
    today = today or date.today().isoformat()
    snapshot_rel = f"docs/releases/{version}.json"
    record_rel = f"docs/validation/RELEASE-{version}.md"
    written: list[str] = []

    snapshot_path = root / snapshot_rel
    snapshot = json.loads(_read_text(snapshot_path))
    snapshot["remote_verification"] = "verified"
    _write_json(snapshot_path, snapshot)
    written.append(snapshot_rel)

    seed_digest = release_integrity.trusted_seed_archive_digest(root)
    tag = f"v{version}"

    # Release record
    record_path = root / record_rel
    record_lines = _read_text(record_path).splitlines()
    if unit_report is not None:
        n = int(unit_report["tests_run"])
        s = int(unit_report.get("skipped", 0))
        f = int(unit_report.get("failures", 0))
        e = int(unit_report.get("errors", 0))
        unit_sentence = f"官方全量单测 {n} 项、跳过 {s} 项、{f} 失败 {e} 错误（全量单测通过），"
    else:
        unit_sentence = (
            "官方全量单测由流水线在冻结提交执行（本地绑定单测报告不可用，此处不复述计数），"
        )
    new_record_line = (
        f"{today} 已验证 Release {remote['release_id']} 的四个附件、两份校验文件及正文"
        f"（`tools/check_release_assets.py --tag {tag} --version {version}` 为 exit 0）。"
        f"{unit_sentence}详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。"
    )
    replaced = False
    for idx, line in enumerate(record_lines):
        if PENDING_NOTE in line:
            record_lines[idx] = new_record_line
            replaced = True
            break
        if "已验证 Release" in line and record_rel not in written:
            replaced = True
            break
    if not replaced:
        raise RuntimeError(f"{record_rel} has no pending placeholder line to replace")
    _write_text(record_path, "\n".join(record_lines) + "\n")
    written.append(record_rel)

    # POSTCHECK ### subsection
    post_path = root / POSTCHECK
    post_text = _read_text(post_path)
    section = release_integrity._postcheck_section(post_text, version)
    if section is None:
        raise RuntimeError(f"{POSTCHECK} has no '## v{version}' section")

    asset_rows = "\n".join(
        f"| `{name}` | {entry['size']} | `{entry['sha256']}` |"
        for name, entry in sorted(remote["assets"].items())
    )
    if unit_report is not None:
        unit_block = (
            f"官方全量单测：`version={version}`，`run_id={unit_report['run_id']}`，"
            f"`source_fingerprint={(unit_report.get('source') or {}).get('source_fingerprint')}`，"
            f"共 {int(unit_report['tests_run'])} 项，跳过 {int(unit_report.get('skipped', 0))} 项，"
            f"{int(unit_report.get('failures', 0))} 失败、{int(unit_report.get('errors', 0))} 错误，"
            f"耗时 {float(unit_report.get('duration_seconds', 0.0)):.2f} 秒；"
            f"测试在冻结提交 `{remote['tag_commit']}` 上执行，报告与源码指纹绑定一致。"
        )
    else:
        unit_block = (
            "官方全量单测由 `tools/release_pipeline.py` 在冻结提交上执行；"
            "本地 `build/unit_test_report.json` 不可用或与当前源码指纹不匹配，此处未复述单测计数。"
        )

    subsection_body = (
        f"### {tag} 发布后核对\n\n"
        f"Release {remote['release_id']} 于 `{remote['published_at']}` 发布（{repo}）。"
        f"远端标签 `{tag}` 指向冻结提交 `{remote['tag_commit']}`（`git ls-remote` exit 0）。\n\n"
        f"`git ls-remote`、`gh api repos/{repo}/releases/tags/{tag}`（exit 0）以及 "
        f"`python tools/check_release_assets.py --tag {tag} --version {version}`（{remote['download_check']}）"
        "核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。\n\n"
        "| 附件 | 字节 | 实算 SHA256（与远端一致） |\n"
        "| --- | ---: | --- |\n"
        f"{asset_rows}\n\n"
        f"{unit_block}\n\n"
        f"种子包双构建一致（SHA256 `{seed_digest}`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；"
        f"未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-{version}.md)。\n"
    )

    lines = post_text.splitlines()
    header_idx = next(i for i, line in enumerate(lines) if line.strip() == f"## {tag}")
    end_idx = len(lines)
    for i in range(header_idx + 1, len(lines)):
        if lines[i].startswith("## "):
            end_idx = i
            break
    body_lines = lines[header_idx + 1 : end_idx]
    new_body_lines: list[str] = []
    inserted = False
    skip_sub = False
    for line in body_lines:
        if line.strip() == f"### {tag} 发布后核对":
            skip_sub = True
            if not inserted:
                new_body_lines.extend(subsection_body.rstrip("\n").splitlines())
                inserted = True
            continue
        if skip_sub:
            # Old subsection ends only at next heading (none here since ## loop stops above).
            continue
        if PENDING_NOTE in line:
            new_body_lines.extend(subsection_body.rstrip("\n").splitlines())
            inserted = True
            continue
        new_body_lines.append(line)
    if not inserted:
        new_body_lines.extend(["", *subsection_body.rstrip("\n").splitlines()])
    updated_lines = lines[: header_idx + 1] + new_body_lines + lines[end_idx:]
    _write_text(post_path, re.sub(r"\n{3,}", "\n\n", "\n".join(updated_lines)) + "\n")
    written.append(POSTCHECK)
    return written


def build_card(
    *,
    version: str,
    delivery_ids: list[str],
    summary: str,
    remote: dict[str, Any],
    unit_report: dict[str, Any] | None,
    native_note: str = "纯 Python 变更，无需重编 `creo_worker.exe`",
) -> str:
    tag = f"v{version}"
    lines = [
        f"### `[FROM:CREO]` {tag} 已发布（{'、'.join(delivery_ids)}）",
        f"- Release：{remote['html_url']}；tag `{tag}` 指向 `{remote['tag_commit'][:12]}`（`{remote['tag_commit']}`）",
    ]
    if unit_report is not None:
        lines.append(
            f"- 全量单测 {int(unit_report['tests_run'])} 项、跳过 {int(unit_report.get('skipped', 0))} 项、"
            f"{int(unit_report.get('failures', 0))} 失败 {int(unit_report.get('errors', 0))} 错误"
            f"（run_id `{unit_report['run_id']}`）"
        )
    else:
        lines.append("- 全量单测在发布流水线冻结提交执行（本地绑定报告不可用，详见发布记录）")
    lines.extend(
        [
            "- 四附件与两份 sidecar 经 `check_release_assets.py` 核验一致；种子包双构建哈希一致",
            f"- 交付摘要：{summary}",
            f"- 原生 worker：{native_note}；详细边界见 `docs/validation/RELEASE-{version}.md`",
        ]
    )
    assert len(lines) <= 8, f"Card exceeds 8 lines: {len(lines)}"
    return "\n".join(lines) + "\n"


def post_card_and_verify(root: Path, *, repo: str, issue: int, card_path: Path) -> str:
    proc = _run_proc(
        ["gh", "issue", "comment", str(issue), "--repo", repo, "--body-file", str(card_path)],
        cwd=root,
    )
    url = proc.stdout.strip().splitlines()[-1].strip()
    match = re.search(r"issuecomment-(\d+)", url)
    if not match:
        raise RuntimeError(f"Unexpected gh issue comment output: {proc.stdout!r}")
    api_proc = _run_proc(["gh", "api", f"repos/{repo}/issues/comments/{match.group(1)}"], cwd=root)
    remote_body = (
        str(json.loads(api_proc.stdout).get("body") or "").replace("\r\n", "\n").rstrip("\n")
    )
    local_body = card_path.read_bytes().decode("utf-8").replace("\r\n", "\n").rstrip("\n")
    if remote_body != local_body:
        raise RuntimeError(
            "Posted issue comment body differs from UTF-8 card file (readback mismatch)"
        )
    return url


def backfill(
    root: Path,
    *,
    version: str,
    repo: str = "wudahua/MCP_CREO_MechDog",
    assets_dir: Path | None = None,
    run_download_check: bool = True,
    do_commit: bool = False,
    do_push: bool = False,
    card_out: Path | None = None,
    post_card_issue: int | None = None,
    card_repo: str = "wudahua/CrossCAD-IR",
    card_summary: str | None = None,
    native_note: str = "纯 Python 变更，无需重编 `creo_worker.exe`",
    run_checks: bool = True,
) -> dict[str, Any]:
    root = Path(root).resolve()
    _ensure_clean_tracked(root)

    state_file = root / "build/release-pipeline" / f"state-{version}.json"
    frozen_commit = ""
    pipeline_verified = False
    state_assets_dir: Path | None = None
    if state_file.is_file():
        state = json.loads(_read_text(state_file))
        frozen_commit = str((state.get("frozen") or {}).get("commit") or "")
        vr = (state.get("stages") or {}).get("verify_remote") or {}
        pipeline_verified = (
            vr.get("status") == "completed"
            and (vr.get("detail") or {}).get("remote_verified") is True
        )
        if state.get("assets_dir"):
            state_assets_dir = Path(state["assets_dir"])
    if not pipeline_verified:
        raise RuntimeError(
            f"Pipeline state {state_file} does not show Stage 9 verify_remote completed "
            "(refusing to write 'verified' backfill without pipeline remote verification)"
        )

    resolved_assets = (
        assets_dir or state_assets_dir or (root / "build" / f"release-{version}")
    ).resolve()
    if not frozen_commit:
        frozen_commit = _git(root, "rev-parse", f"v{version}^{{commit}}")

    remote = verify_remote_assets(
        root,
        version=version,
        repo=repo,
        assets_dir=resolved_assets,
        expected_commit=frozen_commit,
        run_download_check=run_download_check,
    )
    unit_report = _load_matching_unit_report(root, version)
    written = apply_backfill_files(
        root, version=version, remote=remote, unit_report=unit_report, repo=repo
    )

    post_problems = release_integrity.validate_post_release_backfill(version, root)
    record_problems = release_integrity.validate_release_records(version, root=root)
    if post_problems or record_problems:
        raise RuntimeError(
            "Post-release record validation failed:\n  - "
            + "\n  - ".join(post_problems + record_problems)
        )

    if run_checks:
        env_clean = {k: v for k, v in __import__("os").environ.items() if k != "PYTHONPATH"}
        for args in (
            [
                sys.executable,
                str(root / "tools/check_release_records.py"),
                "--version",
                version,
                "--root",
                str(root),
                "--post-release",
            ],
            [
                sys.executable,
                str(root / "tools/check_backlog_counts.py"),
                "--file",
                str(root / "docs/BACKLOG.md"),
            ],
            [sys.executable, str(root / "tools/check_doc_links.py"), "--root", str(root)],
        ):
            proc = subprocess.run(
                args,
                cwd=root,
                env=env_clean,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"Backfill gate failed: {Path(args[1]).name}\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
                )

    snapshot = json.loads(_read_text(root / f"docs/releases/{version}.json"))
    delivery_ids = list(snapshot.get("delivery_ids") or [])
    comment_url = None
    if card_out is not None or post_card_issue is not None:
        card_text = build_card(
            version=version,
            delivery_ids=delivery_ids,
            summary=card_summary or f"交付 {', '.join(delivery_ids)}（详见发布说明与发布记录）",
            remote=remote,
            unit_report=unit_report,
            native_note=native_note,
        )
        if card_out is None:
            tmp = Path(tempfile.mkdtemp(prefix="mechdog_card_")) / f"card-{version}.md"
        else:
            tmp = Path(card_out).resolve()
            tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(card_text.encode("utf-8"))
        if post_card_issue is not None:
            comment_url = post_card_and_verify(
                root, repo=card_repo, issue=post_card_issue, card_path=tmp
            )

    commit_sha = _git(root, "rev-parse", "HEAD")
    if do_commit:
        _git(root, "add", "--", *written)
        primary = delivery_ids[0] if delivery_ids else "DEV"
        _git(root, "commit", "-m", f"docs: {primary} 回填 v{version} 四附件与官方单测结果")
        commit_sha = _git(root, "rev-parse", "HEAD")
        _ensure_clean_tracked(root)

    if do_push:
        _git(root, "fetch", "origin", "main")
        ancestor = _run_proc(
            ["git", "merge-base", "--is-ancestor", "origin/main", "HEAD"], cwd=root, check=False
        )
        if ancestor.returncode != 0:
            _git(root, "rebase", "origin/main")
            commit_sha = _git(root, "rev-parse", "HEAD")
        _git(root, "push", "origin", "main")

    return {
        "version": version,
        "release_id": remote["release_id"],
        "tag_commit": remote["tag_commit"],
        "commit": commit_sha,
        "pushed": bool(do_push),
        "unit_report_used": unit_report is not None,
        "comment_url": comment_url,
        "files_written": written,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version", default=None, help="Release version (default: version.py VERSION)"
    )
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--repo", default="wudahua/MCP_CREO_MechDog")
    parser.add_argument("--assets-dir", type=Path, default=None)
    parser.add_argument(
        "--skip-download-check",
        action="store_true",
        help="Trust pipeline Stage 9 download verification + API digest check without re-downloading",
    )
    parser.add_argument("--commit", action="store_true", help="Commit the three backfilled files")
    parser.add_argument(
        "--push", action="store_true", help="Fetch and push main to origin (rebase if needed)"
    )
    parser.add_argument(
        "--card-out",
        type=Path,
        default=None,
        help="Write UTF-8 [FROM:CREO] short card to this path",
    )
    parser.add_argument(
        "--post-card-issue",
        type=int,
        default=None,
        help="Post the card to this issue via gh --body-file",
    )
    parser.add_argument("--card-repo", default="wudahua/CrossCAD-IR")
    parser.add_argument("--card-summary", default=None)
    parser.add_argument("--native-note", default="纯 Python 变更，无需重编 `creo_worker.exe`")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    version = args.version or release_integrity.read_version(root)
    try:
        result = backfill(
            root,
            version=version,
            repo=args.repo,
            assets_dir=args.assets_dir,
            run_download_check=not args.skip_download_check,
            do_commit=args.commit,
            do_push=args.push,
            card_out=args.card_out,
            post_card_issue=args.post_card_issue,
            card_repo=args.card_repo,
            card_summary=args.card_summary,
            native_note=args.native_note,
        )
    except Exception as exc:
        print(f"backfill_release failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
