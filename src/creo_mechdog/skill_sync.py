"""Same-source skill serving and safe startup auto-sync (FEAT-243).

Serves the bundled ``creo-modeling`` skill directly from the running MCP code
root (via ``creo_get_recipe(topic='skill:SKILL.md')`` / ``skill:references/...``)
and optionally synchronizes user-installed skill copies (such as
``~/.workbuddy/skills/creo-modeling``) without touching symlinks/junctions,
``_user_meta.json``, or user-owned ``references/local_lessons.md``.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MANIFEST_FILENAME = ".mechdog-skill-manifest.json"
PRESERVED_REL_PATHS = frozenset({"_user_meta.json", "references/local_lessons.md"})
_LAST_SYNC_STATE: dict[str, Any] = {
    "status": "not_run",
    "version": None,
    "targets": [],
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def locate_skill_source(skill_name: str = "creo-modeling") -> Path | None:
    """Return the bundled skill source directory for the active code root."""
    candidates = [
        _repo_root() / ".agents" / "skills" / skill_name,
        Path(__file__).resolve().parent / "skill_data" / skill_name,
    ]
    for candidate in candidates:
        if (candidate / "SKILL.md").is_file():
            return candidate
    return None


def _is_link_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        file_attr_reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(attrs & file_attr_reparse)
    except OSError:
        return False


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _collect_managed_files(source_dir: Path) -> dict[str, bytes]:
    managed: dict[str, bytes] = {}
    for file_path in sorted(source_dir.rglob("*.md")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(source_dir).as_posix()
        if rel in PRESERVED_REL_PATHS:
            continue
        managed[rel] = file_path.read_bytes()
    return managed


def list_skill_documents(skill_name: str = "creo-modeling") -> dict[str, Any]:
    """List available markdown documents in the bundled skill."""
    src = locate_skill_source(skill_name)
    if src is None:
        return {
            "skill": skill_name,
            "available": False,
            "documents": [],
            "message": f"Bundled skill {skill_name!r} was not found under active code root.",
        }
    files = sorted(p.relative_to(src).as_posix() for p in src.rglob("*.md") if p.is_file())
    return {
        "skill": skill_name,
        "available": True,
        "source_dir": str(src),
        "documents": [
            {
                "topic": f"skill:{rel}",
                "relative_path": rel,
                "resource_uri": f"creo://skill/{skill_name}/{rel}",
            }
            for rel in files
        ],
    }


def read_skill_document(rel_path: str, *, skill_name: str = "creo-modeling") -> dict[str, Any]:
    """Read one markdown file from the bundled skill (strictly blocks path traversal)."""
    cleaned = rel_path.strip().replace("\\", "/")
    if cleaned in ("", "list", "index"):
        return list_skill_documents(skill_name)
    if cleaned.startswith("/") or ".." in Path(cleaned).parts or not cleaned.endswith(".md"):
        raise ValueError(
            f"Invalid skill document path {rel_path!r}; expected 'SKILL.md' or 'references/<name>.md'."
        )
    src = locate_skill_source(skill_name)
    if src is None:
        raise ValueError(f"Bundled skill {skill_name!r} is unavailable in this installation.")
    target = (src / cleaned).resolve()
    src_resolved = src.resolve()
    try:
        target.relative_to(src_resolved)
    except ValueError:
        raise ValueError(f"Skill path escapes source root: {rel_path!r}") from None
    if not target.is_file():
        avail = [d["topic"] for d in list_skill_documents(skill_name).get("documents", [])]
        raise ValueError(f"Unknown skill document {rel_path!r}; available: {avail}")
    return {
        "topic": f"skill:{cleaned}",
        "skill": skill_name,
        "relative_path": cleaned,
        "resource_uri": f"creo://skill/{skill_name}/{cleaned}",
        "content_markdown": target.read_text(encoding="utf-8"),
    }


def _sync_one_target(
    source_dir: Path,
    target_dir: Path,
    managed: dict[str, bytes],
    *,
    mcp_version: str,
) -> dict[str, Any]:
    if _is_link_or_junction(target_dir):
        return {
            "target": str(target_dir),
            "status": "skipped_link",
            "detail": "Target is a symlink or directory junction (already live-linked).",
        }
    if not target_dir.parent.exists():
        return {
            "target": str(target_dir),
            "status": "skipped_absent_parent",
            "detail": "Client skills parent directory does not exist.",
        }
    if not target_dir.exists():
        return {
            "target": str(target_dir),
            "status": "skipped_not_installed",
            "detail": "User skill copy not installed at this target.",
        }

    manifest_path = target_dir / MANIFEST_FILENAME
    prev_files: dict[str, str] = {}
    if manifest_path.is_file():
        try:
            prev_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(prev_manifest.get("files"), dict):
                prev_files = {
                    str(k): str(v) for k, v in prev_manifest["files"].items() if isinstance(v, str)
                }
        except Exception:  # noqa: BLE001
            prev_files = {}

    backup_root: Path | None = None
    updated = 0
    backed_up = 0
    removed = 0
    new_hashes: dict[str, str] = {}

    for rel, src_bytes in managed.items():
        src_hash = _sha256_bytes(src_bytes)
        new_hashes[rel] = src_hash
        dst_file = target_dir / rel
        if dst_file.is_file():
            dst_bytes = dst_file.read_bytes()
            dst_hash = _sha256_bytes(dst_bytes)
            if dst_hash == src_hash:
                continue
            prev_hash = prev_files.get(rel)
            if prev_hash is not None and dst_hash != prev_hash:
                if backup_root is None:
                    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                    backup_root = target_dir.parent / ".backups" / f"{target_dir.name}-{stamp}"
                bpath = backup_root / rel
                bpath.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst_file, bpath)
                backed_up += 1
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = dst_file.with_name(f".{dst_file.name}.{os.getpid()}.tmp")
        tmp_file.write_bytes(src_bytes)
        os.replace(tmp_file, dst_file)
        updated += 1

    # Remove files previously managed by us that no longer exist in source.
    for old_rel in sorted(set(prev_files.keys()) - set(managed.keys())):
        if old_rel in PRESERVED_REL_PATHS:
            continue
        old_path = target_dir / old_rel
        if old_path.is_file():
            old_path.unlink(missing_ok=True)
            removed += 1

    manifest_payload = {
        "schema": "mechdog-skill-manifest/1",
        "mcp_version": mcp_version,
        "source_dir": str(source_dir),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "files": new_hashes,
    }
    tmp_manifest = manifest_path.with_name(f".{MANIFEST_FILENAME}.{os.getpid()}.tmp")
    tmp_manifest.write_text(
        json.dumps(manifest_payload, indent=2, sort_keys=True), encoding="utf-8"
    )
    os.replace(tmp_manifest, manifest_path)

    return {
        "target": str(target_dir),
        "status": "synced" if (updated or removed) else "up_to_date",
        "updated_files": updated,
        "removed_files": removed,
        "backed_up_files": backed_up,
        "backup_dir": str(backup_root) if backup_root is not None else None,
    }


def sync_user_skills(
    *,
    config: dict[str, Any] | None = None,
    mcp_version: str | None = None,
    targets: list[str | Path] | None = None,
) -> dict[str, Any]:
    """Safely synchronize bundled creo-modeling skill to installed user copies."""
    global _LAST_SYNC_STATE
    try:
        cfg = config if isinstance(config, dict) else {}
        if cfg.get("skill_auto_sync") is False:
            state = {
                "status": "disabled",
                "version": mcp_version,
                "targets": [],
            }
            _LAST_SYNC_STATE = state
            return state

        src = locate_skill_source("creo-modeling")
        if src is None:
            state = {
                "status": "source_missing",
                "version": mcp_version,
                "targets": [],
            }
            _LAST_SYNC_STATE = state
            return state

        if mcp_version is None:
            try:
                from creo_mechdog import VERSION as pkg_ver

                mcp_version = str(pkg_ver)
            except Exception:  # noqa: BLE001
                mcp_version = "unknown"

        managed = _collect_managed_files(src)
        resolved_targets: list[Path] = []
        if targets is not None:
            resolved_targets = [Path(t).expanduser() for t in targets]
        else:
            raw_cfg_targets = cfg.get("skill_sync_targets")
            if isinstance(raw_cfg_targets, list) and raw_cfg_targets:
                resolved_targets = [Path(str(t)).expanduser() for t in raw_cfg_targets]
            else:
                home = Path.home()
                resolved_targets = [
                    home / ".workbuddy" / "skills" / "creo-modeling",
                    home / ".codex" / "skills" / "creo-modeling",
                ]

        results = [
            _sync_one_target(src, tdir, managed, mcp_version=mcp_version)
            for tdir in resolved_targets
        ]
        statuses = {r["status"] for r in results}
        overall = (
            "synced"
            if "synced" in statuses
            else ("up_to_date" if "up_to_date" in statuses else "skipped")
        )
        state = {
            "status": overall,
            "version": mcp_version,
            "source_dir": str(src),
            "checked_at": time.time(),
            "targets": results,
        }
        _LAST_SYNC_STATE = state
        return state
    except Exception as exc:  # noqa: BLE001
        print(f"[creo-mcp] skill_sync warning: {exc}", file=sys.stderr)
        state = {
            "status": "failed",
            "version": mcp_version,
            "error": str(exc),
            "targets": [],
        }
        _LAST_SYNC_STATE = state
        return state


def last_sync_state() -> dict[str, Any]:
    """Return a copy of the latest skill sync status for creo_server_info."""
    return dict(_LAST_SYNC_STATE)
