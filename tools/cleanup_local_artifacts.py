"""Safe local workspace artifact auditor and cleaner (build/ test dirs & models/ test dirs).

Design principles:
- Dry-run by default: never deletes anything unless ``--apply`` is explicitly passed.
- User models are strictly protected: only explicitly test-named or anonymous ``ai_*_<hex>``
  model directories are ever eligible for deletion; all other named models (``protected_named``)
  are reported as protected and cannot be deleted by this tool.
- Runtime build outputs (``creo_worker.exe``, ``creo_blend_*.dll``, ``constants.json``,
  ``source.sha256``, ``unit_test_*.json``, ``worker.obj``, etc.) are preserved.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import pathlib
import re
import shutil
import sys
from dataclasses import asdict, dataclass

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

# Only well-known disposable test / historical staging directories inside build/.
BUILD_TEMP_DIR_PATTERNS: tuple[str, ...] = (
    "*_test",
    "dev[0-9]*",
    "t[0-9]*_*",
    "bug[0-9]*",
    "feat[0-9]*",
    "release-*",
)

# Extra build/ files that are disposable test reports (not runtime binaries/metadata).
BUILD_TEMP_FILE_PATTERNS: tuple[str, ...] = (
    "feat[0-9]*-*.json",
    "mcp_offline_test.json",
)

# Runtime-critical build/ paths that must never be deleted by this tool.
BUILD_PROTECTED_NAMES: frozenset[str] = frozenset(
    {
        "creo_worker.exe",
        "creo_worker.lib",
        "creo_worker.exp",
        "worker.obj",
        "creo_blend_loader.dll",
        "creo_blend_loader.lib",
        "creo_blend_loader.exp",
        "creo_blend_sync.dll",
        "creo_blend_sync.lib",
        "creo_blend_sync.exp",
        "blend_loader",
        "blend_callback",
        "creo_session",
        "constants.json",
        "source.sha256",
        "build.cmd",
        "build.log",
        "generate_constants.log",
        "blend_loader_build.json",
        "blend_sync_build.json",
        "blend_callback_setup.json",
        "blend_callback.config.pro",
        "blend_callback_protk.dat",
        "toolkit_health.json",
        "development_check.json",
        "unit_test_report.json",
        "unit_test_run.json",
    }
)

_AI_ANON_RE = re.compile(r"^ai_(?:part|asm|sm|drw)_[0-9a-f]{8,}$", re.IGNORECASE)
_EXPLICIT_TEST_PREFIX_RE = re.compile(
    r"^(?:test_|bug\d+|feat\d+|dev\d+|repro_|smoke_|live_|t\d+_|p\d+_|wb_|verify_|probe_|check_)",
    re.IGNORECASE,
)
_EXPLICIT_TEST_SUFFIX_RE = re.compile(
    r"_(?:test|repro|smoke|probe|verify|live|tmp|temp)(?:_|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ModelAuditEntry:
    model_id: str
    model_name: str
    category: str
    size_bytes: int
    created_at: str
    age_days: float
    protected: bool
    protect_reason: str | None = None


@dataclass(frozen=True)
class BuildCleanupEntry:
    name: str
    is_dir: bool
    size_bytes: int


def _dir_size_bytes(path: pathlib.Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += child.stat().st_size
            except OSError:
                pass
    return total


def classify_model_name(model_name: str) -> str:
    """Classify a model name into ``ai_anonymous``, ``explicit_test``, or ``protected_named``."""
    cleaned = (model_name or "").strip()
    if not cleaned:
        return "protected_named"
    if _AI_ANON_RE.match(cleaned):
        return "ai_anonymous"
    if _EXPLICIT_TEST_PREFIX_RE.search(cleaned) or _EXPLICIT_TEST_SUFFIX_RE.search(cleaned):
        return "explicit_test"
    return "protected_named"


def _parse_created_at(raw: str, fallback_mtime: float) -> dt.datetime:
    if raw:
        try:
            normalized = raw.replace("Z", "+00:00")
            parsed = dt.datetime.fromisoformat(normalized)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return parsed
        except ValueError:
            pass
    return dt.datetime.fromtimestamp(fallback_mtime, tz=dt.timezone.utc)


def audit_models(
    models_dir: pathlib.Path,
    *,
    protect_patterns: tuple[str, ...] = (),
    now: dt.datetime | None = None,
) -> list[ModelAuditEntry]:
    """Scan ``models_dir`` and classify each UUID model directory."""
    if not models_dir.exists():
        return []
    ref_now = now or dt.datetime.now(tz=dt.timezone.utc)
    entries: list[ModelAuditEntry] = []
    for child in sorted(models_dir.iterdir(), key=lambda p: p.name):
        if not child.is_dir():
            continue
        model_json = child / "model.json"
        model_name = ""
        created_raw = ""
        if model_json.is_file():
            try:
                payload = json.loads(model_json.read_text(encoding="utf-8"))
                model_name = str(payload.get("model_name") or "").strip()
                created_raw = str(payload.get("created_at") or "").strip()
            except (OSError, json.JSONDecodeError):
                model_name = ""
        category = classify_model_name(model_name)
        created_dt = _parse_created_at(created_raw, child.stat().st_mtime)
        age_days = max(0.0, (ref_now - created_dt).total_seconds() / 86400.0)
        protected = category == "protected_named"
        protect_reason = "named_user_or_project_model" if protected else None
        if not protected and protect_patterns:
            for pattern in protect_patterns:
                if fnmatch.fnmatch(model_name.lower(), pattern.lower()) or fnmatch.fnmatch(
                    child.name.lower(), pattern.lower()
                ):
                    protected = True
                    protect_reason = f"matched_protect:{pattern}"
                    break
        entries.append(
            ModelAuditEntry(
                model_id=child.name,
                model_name=model_name or "<unnamed>",
                category=category,
                size_bytes=_dir_size_bytes(child),
                created_at=created_dt.date().isoformat(),
                age_days=round(age_days, 2),
                protected=protected,
                protect_reason=protect_reason,
            )
        )
    return entries


def find_cleanable_build_entries(build_dir: pathlib.Path) -> list[BuildCleanupEntry]:
    """List disposable test/staging entries in ``build_dir`` while protecting runtime binaries."""
    if not build_dir.exists():
        return []
    candidates: list[BuildCleanupEntry] = []
    for child in sorted(build_dir.iterdir(), key=lambda p: p.name):
        if child.name in BUILD_PROTECTED_NAMES:
            continue
        matched = False
        if child.is_dir():
            matched = any(fnmatch.fnmatch(child.name, pat) for pat in BUILD_TEMP_DIR_PATTERNS)
        elif child.is_file():
            matched = any(fnmatch.fnmatch(child.name, pat) for pat in BUILD_TEMP_FILE_PATTERNS)
        if matched:
            candidates.append(
                BuildCleanupEntry(
                    name=child.name,
                    is_dir=child.is_dir(),
                    size_bytes=_dir_size_bytes(child),
                )
            )
    return candidates


def select_cleanable_models(
    entries: list[ModelAuditEntry],
    *,
    categories: tuple[str, ...] = ("explicit_test", "ai_anonymous"),
    older_than_days: float = 0.0,
) -> list[ModelAuditEntry]:
    """Filter audited models to only unprotected entries matching requested categories & age."""
    allowed = set(categories) - {"protected_named"}
    selected: list[ModelAuditEntry] = []
    for entry in entries:
        if entry.protected:
            continue
        if entry.category not in allowed:
            continue
        if entry.age_days < older_than_days:
            continue
        selected.append(entry)
    return selected


def _remove_path(path: pathlib.Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def _format_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Audit and safely clean disposable build/ test artifacts and test-only models/ "
            "directories. Dry-run by default; pass --apply to actually delete."
        )
    )
    parser.add_argument(
        "--root",
        type=pathlib.Path,
        default=REPO_ROOT,
        help="Repository root directory (defaults to MCP_CREO_MechDog root).",
    )
    parser.add_argument(
        "--clean-build",
        action="store_true",
        help="Include disposable build/ test & staging directories.",
    )
    parser.add_argument(
        "--clean-models",
        action="store_true",
        help="Include test-only models/ directories (never touches protected_named models).",
    )
    parser.add_argument(
        "--categories",
        nargs="+",
        choices=("explicit_test", "ai_anonymous"),
        default=["explicit_test", "ai_anonymous"],
        help="Model categories eligible for cleanup when --clean-models is set.",
    )
    parser.add_argument(
        "--older-than-days",
        type=float,
        default=0.0,
        help="Only select models at least N days old (default: 0).",
    )
    parser.add_argument(
        "--protect",
        action="append",
        default=[],
        help="Glob pattern (model_name or model_id) to protect from model cleanup. Repeatable.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete selected entries. Without --apply, runs in dry-run preview mode.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output machine-readable JSON summary.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.clean_build and not args.clean_models:
        args.clean_build = True
        args.clean_models = True

    root = args.root.resolve()
    build_dir = root / "build"
    models_dir = root / "models"

    build_candidates = find_cleanable_build_entries(build_dir) if args.clean_build else []
    model_audit = (
        audit_models(models_dir, protect_patterns=tuple(args.protect)) if args.clean_models else []
    )
    model_candidates = (
        select_cleanable_models(
            model_audit,
            categories=tuple(args.categories),
            older_than_days=args.older_than_days,
        )
        if args.clean_models
        else []
    )

    deleted_build: list[str] = []
    deleted_models: list[str] = []
    if args.apply:
        for b_entry in build_candidates:
            _remove_path(build_dir / b_entry.name)
            deleted_build.append(b_entry.name)
        for m_entry in model_candidates:
            _remove_path(models_dir / m_entry.model_id)
            deleted_models.append(m_entry.model_id)

    summary_by_cat: dict[str, dict[str, int]] = {}
    for entry in model_audit:
        bucket = summary_by_cat.setdefault(entry.category, {"count": 0, "size_bytes": 0})
        bucket["count"] += 1
        bucket["size_bytes"] += entry.size_bytes

    report = {
        "mode": "apply" if args.apply else "dry_run",
        "root": str(root),
        "build": {
            "enabled": args.clean_build,
            "candidate_count": len(build_candidates),
            "candidate_bytes": sum(e.size_bytes for e in build_candidates),
            "deleted_count": len(deleted_build),
            "candidates": [asdict(e) for e in build_candidates],
        },
        "models": {
            "enabled": args.clean_models,
            "total_dirs": len(model_audit),
            "total_bytes": sum(e.size_bytes for e in model_audit),
            "by_category": summary_by_cat,
            "protected_count": sum(1 for e in model_audit if e.protected),
            "protected_bytes": sum(e.size_bytes for e in model_audit if e.protected),
            "candidate_count": len(model_candidates),
            "candidate_bytes": sum(e.size_bytes for e in model_candidates),
            "deleted_count": len(deleted_models),
        },
    }

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    mode_label = "APPLY (DELETED)" if args.apply else "DRY-RUN (NO FILES DELETED)"
    print(f"=== Local Artifacts Audit [{mode_label}] ===")
    if args.clean_build:
        b_total = report["build"]["candidate_bytes"]
        print(f"\n[build/] cleanable entries: {len(build_candidates)} ({_format_mb(b_total)})")
        for b_entry in build_candidates:
            kind = "dir " if b_entry.is_dir else "file"
            print(f"  - [{kind}] {b_entry.name:35s} {_format_mb(b_entry.size_bytes)}")
    if args.clean_models:
        m_info = report["models"]
        print(
            f"\n[models/] total: {m_info['total_dirs']} dirs ({_format_mb(m_info['total_bytes'])})"
        )
        for cat, stats in sorted(summary_by_cat.items(), key=lambda item: -item[1]["size_bytes"]):
            print(f"  - {cat:18s}: {stats['count']:4d} dirs  {_format_mb(stats['size_bytes'])}")
        print(
            f"  Protected (never deleted): {m_info['protected_count']} dirs "
            f"({_format_mb(m_info['protected_bytes'])})"
        )
        print(
            f"  Cleanable candidates     : {m_info['candidate_count']} dirs "
            f"({_format_mb(m_info['candidate_bytes'])})"
        )
        if not args.apply and m_info["candidate_count"] > 0:
            print(
                "\nTip: to clean ONLY test models while protecting all named models, run:\n"
                "  .venv\\Scripts\\python.exe tools\\cleanup_local_artifacts.py "
                "--clean-models --apply"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
