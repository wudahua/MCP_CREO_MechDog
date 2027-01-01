"""Build the public MIT source release from an explicit allowlist."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
from creo_mechdog.release_integrity import (
    approved_evidence_files,
    panel_profile_library_files,
    seed_library_files,
    template_library_files,
    validate_asset_paths,
    validate_release_inputs,
    validate_release_records,
    write_sidecar,
)
from version import VERSION

NAME = "MCP_CREO_MechDog"


def source_files(root: Path | None = None, *, tracked_only: bool = False):
    """Collect allowlisted source files; with ``tracked_only`` exclude untracked files.

    Official release builds pass ``tracked_only=True`` so local untracked notes
    under ``docs/`` or ``.agents/skills/`` never leak into the source archive.
    """
    root = Path(root) if root is not None else ROOT
    names = (
        "README.md",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "server.py",
        "bridge.py",
        "seeds.py",
        "airfoil.py",
        "profile_checks.py",
        "schema.py",
        "version.py",
        "capabilities.py",
        "config.example.json",
        "client-config.example.json",
        "requirements.txt",
        "requirements.lock.txt",
        "requirements-dev.txt",
        "setup.ps1",
        ".gitignore",
        ".gitattributes",
        "AGENTS.md",
        ".github/tests/pr-collab.test.cjs",
        "pyproject.toml",
        ".clang-format",
        ".editorconfig",
        "docs/images/radial_five.jpg",
        "docs/images/roller_chain.jpg",
        "docs/images/planetary_gearset.jpg",
        "tools/test_result_delivery.cpp",
        "tools/test_recovery_deadline.cpp",
        "tools/test_callback_payload.cpp",
    )
    files = [root / name for name in names]
    for directory, extensions in {
        "src/creo_mechdog": {".py", ".json", ".md"},
        "native": {".cpp", ".hpp", ".h"},
        "tools": {".py"},
        "tests": {".py"},
        "examples": {".json", ".py", ".md"},
        "docs": {".md", ".json"},
    }.items():
        files.extend(
            p
            for p in (root / directory).rglob("*")
            if p.is_file() and p.suffix in extensions and "__pycache__" not in p.parts
        )
    golden_root = root / "tests/unit/golden"
    if golden_root.is_dir():
        files.extend(p for p in golden_root.rglob("*.json") if p.is_file())
    fixtures_root = root / "tests/unit/fixtures"
    if fixtures_root.is_dir():
        files.extend(
            p for p in fixtures_root.rglob("*") if p.is_file() and p.suffix in {".txt", ".json"}
        )
    bb_scenarios_root = root / "tools/blackbox/scenarios"
    if bb_scenarios_root.is_dir():
        files.extend(p for p in bb_scenarios_root.glob("*.json") if p.is_file())
    files.append(root / "native/third_party/LICENSE.nlohmann-json")
    files.extend(
        path
        for path in (root / "tests/native").glob("test_*")
        if path.is_file() and path.suffix in {".cpp", ".h", ".hpp"}
    )
    files.extend(
        p
        for p in (root / ".github").rglob("*")
        if p.is_file() and p.suffix in {".md", ".yml", ".yaml"}
    )
    # BUG-290 / DEV-142: ship agent modeling/dev skills (recipes live under
    # src/creo_mechdog/recipes/ as single source of truth).
    for extra_dir in (".agents/skills",):
        extra_root = root / extra_dir
        if extra_root.is_dir():
            files.extend(p for p in extra_root.rglob("*") if p.is_file() and p.suffix == ".md")
    files.extend(seed_library_files(root))
    # BUG-123: element tree templates ship with their manifest, which is also the
    # allowlist and the digest record checked by validate_release_inputs().
    files.extend(template_library_files(root))
    # BUG-120/D1: resident-panel UI profiles ship the same way; an unreferenced
    # file is not packaged, and a refused library fails before the ZIP exists.
    files.extend(panel_profile_library_files(root))
    # DEV-083 (0.25.0 feedback P2-1): reviewed TXT evidence ships byte-exact from
    # its own manifest instead of widening the `docs` allowlist to every .txt.
    files.extend(approved_evidence_files(root))
    for path in files:
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing source file or unexpected symlink: {path}")
    if tracked_only:
        tracked = tracked_paths(root)
        files = [p for p in files if p.resolve().relative_to(root.resolve()).as_posix() in tracked]
    return sorted(set(files))


def tracked_paths(root: Path) -> set[str]:
    """Return ``git ls-files`` relative POSIX paths for ``root`` (must be a Git root)."""
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if proc.returncode != 0:
        raise ValueError(f"tracked_only requires a Git checkout at {root}: {proc.stderr.strip()}")
    top = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != root.resolve():
        raise ValueError(f"tracked_only requires {root} to be the Git repository root")
    return {name for name in proc.stdout.split("\0") if name}


#: DEV-130: golden-snapshot suites that must pass from the unpacked source ZIP.
#: 0.83.0 shipped a snapshot that only matched the authoring environment, so the
#: official clean tree failed its own deterministic test (BUG-302).
GOLDEN_SMOKE_MODULES = (
    "tests.unit.test_compact_tool_surface",
    "tests.unit.test_field_tiers",
    "tests.unit.test_result_projection_golden",
    "tests.unit.test_ir_contract_golden",
)

#: BUG-311: clean-tree smoke modules executed from the unpacked source ZIP
#: (golden snapshot suites plus environment-independent query-index checks).
CLEAN_TREE_SMOKE_MODULES = (
    *GOLDEN_SMOKE_MODULES,
    "tests.unit.test_feat113_query_index",
    "tests.unit.test_feat271_panel_auto",
)


def _check_unit_import_closure(unpacked: Path, env: dict[str, str], archive_name: str) -> list[str]:
    """Import every packaged tests/unit/test_*.py module inside the unpacked archive.

    Catches missing helper modules (e.g. examples/ps5_dualsense/*.py) that unit tests
    import at collection time before any release archive is uploaded.
    """
    script = (
        "import importlib, pathlib, sys\n"
        "mods = sorted(\n"
        "    p.with_suffix('').as_posix().replace('/', '.')\n"
        "    for p in pathlib.Path('tests/unit').glob('test_*.py')\n"
        ")\n"
        "failures = []\n"
        "for mod in mods:\n"
        "    try:\n"
        "        importlib.import_module(mod)\n"
        "    except Exception as exc:\n"
        "        failures.append(f'{mod}: {type(exc).__name__}: {exc}')\n"
        "if failures:\n"
        "    for line in failures[:30]:\n"
        "        print(line, file=sys.stderr)\n"
        "    sys.exit(1)\n"
        "print(f'imported {len(mods)} unit test modules')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=unpacked,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if completed.returncode != 0:
        tail = (completed.stdout + completed.stderr).strip().splitlines()[-30:]
        return [
            f"{archive_name}: unit-test import closure failed in unpacked tree"
            + (f": {' | '.join(tail)}" if tail else "")
        ]
    return []


def smoke_test_unpacked_archive(archive: Path, *, expect_tests: bool = True) -> list[str]:
    """Run the clean-tree smoke suites from the unpacked source ZIP (DEV-130, BUG-311).

    Returns human-readable problems; an empty list means the packaged tree
    passes its own snapshot and clean-tree smoke tests (or ships no test suite
    at all, when ``expect_tests`` is false — asset-gate fixtures package stub
    trees on purpose). The archive's own files are the only input, so a snapshot
    or unit test that drifted from the packaged code turns into a red gate
    before anything is published.
    """
    if not expect_tests:
        return []
    problems: list[str] = []
    bundle = Path(archive)  # keep the name off "ZipFile(archive" on purpose
    with tempfile.TemporaryDirectory(prefix="mcp_pkg_smoke_") as tmp:
        with zipfile.ZipFile(bundle) as zf:
            zf.extractall(tmp)
        unpacked = Path(tmp) / NAME
        if not (unpacked / "tests" / "unit").is_dir():
            return [f"{archive.name}: unpacked tree has no tests/unit directory"]
        env = dict(os.environ)
        env["CREO_MCP_TOOL_PROFILE"] = "full"
        env["PYTHONPATH"] = os.pathsep.join([str(unpacked), str(unpacked / "src")])
        command = [sys.executable, "-B", "-m", "unittest", "-v", *CLEAN_TREE_SMOKE_MODULES]
        completed = subprocess.run(
            command,
            cwd=unpacked,
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        if completed.returncode != 0:
            tail = (completed.stdout + completed.stderr).strip().splitlines()[-25:]
            problems.append(
                f"{archive.name}: clean-tree smoke tests failed from the unpacked tree"
                + (f": {' | '.join(tail)}" if tail else "")
            )
        problems.extend(_check_unit_import_closure(unpacked, env, archive.name))
        # The packaged tree must also carry its own source identity; a smoke run
        # against a mutated working tree can never substitute for the ZIP.
        if not (unpacked / "version.py").is_file():
            problems.append(f"{archive.name}: unpacked tree has no version.py")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed-archive",
        type=Path,
        required=True,
        help="Seed library ZIP published with this release; its digest must match the "
        "trusted seed package record",
    )
    parser.add_argument(
        "--stage", type=Path, help="Also copy public files into a new empty upload directory"
    )
    parser.add_argument(
        "--output", type=Path, help="New ZIP path; refuses to overwrite an existing archive"
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        help="Source tree to package (defaults to this checkout; used by isolated tests)",
    )
    parser.add_argument(
        "--unit-report",
        type=Path,
        help="Unit test evidence file; defaults to <source-root>/build/unit_test_report.json",
    )
    parser.add_argument(
        "--tracked-only",
        action="store_true",
        help="Only package Git-tracked files (exclude untracked local notes/scratch)",
    )
    args = parser.parse_args()
    source_root = args.source_root.resolve() if args.source_root else ROOT
    unit_report = args.unit_report.resolve() if args.unit_report else None
    seed_archive = args.seed_archive.resolve()
    try:
        summary = validate_release_inputs(source_root, seed_archive)
    except ValueError as error:
        print(f"Source package refused: {error}", file=sys.stderr)
        raise SystemExit(2) from None
    try:
        files = (
            source_files(source_root, tracked_only=True)
            if args.tracked_only
            else source_files(source_root)
        )
    except ValueError as error:
        print(f"Source package refused: {error}", file=sys.stderr)
        raise SystemExit(2) from None
    # BUG-144: the release record and its unit evidence are checked before the
    # ZIP, sidecar or stage directory exists, so a stale report cannot leave a
    # package that looks complete.
    problems = validate_release_records(VERSION, root=source_root, unit_report=unit_report)
    if problems:
        print("Release record gate rejected this package:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    if args.stage:
        stage = args.stage.resolve()
        if stage == source_root or source_root in stage.parents or stage in source_root.parents:
            raise ValueError("Upload directory must be separate from the working project")
        if stage.exists() and (not stage.is_dir() or any(stage.iterdir())):
            raise ValueError(
                "Upload directory must be new or empty; existing files are never deleted"
            )
        stage.mkdir(parents=True, exist_ok=True)
        for source in files:
            destination = stage / source.relative_to(source_root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    archive = (
        args.output.resolve()
        if args.output
        else source_root.parent / f"{NAME}-{VERSION}-source.zip"
    )
    if args.output and archive.exists():
        raise ValueError("Explicit output archive already exists; choose a new path")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
        for source in files:
            output.write(source, f"{NAME}/" + source.relative_to(source_root).as_posix())
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    sidecar = archive.with_suffix(".zip.sha256")
    write_sidecar(sidecar, checksum, archive.name)
    # DEV-130: the archive must pass its own golden snapshot tests from a clean
    # unpack before any asset is offered for upload. Only enforce it when the
    # package actually ships the test suite (BUG-290's allowlist does).
    packaged_tests = any(
        source.relative_to(source_root).as_posix().startswith("tests/") for source in files
    )
    problems = smoke_test_unpacked_archive(archive, expect_tests=packaged_tests)
    if problems:
        print("Unpacked-archive smoke gate rejected this package:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(f"Delete {archive} and rebuild it after fixing the packaged tests.", file=sys.stderr)
        return 1
    print(
        "Unpacked-archive smoke gate: "
        f"{len(CLEAN_TREE_SMOKE_MODULES)} clean-tree smoke suites pass from the source ZIP"
    )
    seed_sidecar = seed_archive.with_suffix(".zip.sha256")
    print(f"Public source: {archive}; {len(files)} files; SHA256 {checksum}")
    print(
        f"Seed archive: {summary['seed_archive']}; "
        f"{summary['seed_count']} seeds; SHA256 {summary['seed_archive_sha256']}"
    )
    print("Release assets (upload all four; never a *.zip glob):")
    for path in (archive, sidecar, seed_archive, seed_sidecar):
        print(f"  {path}")
    if args.stage:
        print(f"GitHub upload directory: {args.stage.resolve()}")
    if not seed_sidecar.is_file():
        print(f"ERROR: missing seed checksum sidecar: {seed_sidecar}", file=sys.stderr)
        print(
            "Rebuild the seed archive first: python tools/package_seeds.py --output "
            f'"{seed_archive}"',
            file=sys.stderr,
        )
        return 2
    problems = validate_asset_paths([archive, sidecar, seed_archive, seed_sidecar], VERSION)
    if problems:
        print("Release asset gate rejected this package:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print("Release asset gate: four assets present; both sidecars match their ZIP digests")
    # root=source_root lets the source-tree gate (including the BUG-137/BUG-144
    # unit evidence check) run against the tree that built this archive.
    problems = validate_release_records(VERSION, archive, root=source_root, unit_report=unit_report)
    if problems:
        print("Release record gate rejected this package:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(f"Delete {archive} and rebuild it after fixing the records.", file=sys.stderr)
        return 1
    print("Release record gate: POSTCHECK, release record and per-ID states are current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
