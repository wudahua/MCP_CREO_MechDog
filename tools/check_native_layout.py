"""DEV-004 native layout gate: implementation includes, file sizes and identity coverage.

The worker build chain must not textually include an implementation ``.cpp``; the
split domain files must stay inside their line budgets; and every worker
translation unit must stay visible to the service identity list. Run from any
working directory::

    python tools/check_native_layout.py
    python tools/check_native_layout.py --root <checkout>

Exit 0 when no hard problem is found; exit 1 with a JSON report otherwise.
Identity coverage of the curated ``reconciliation._deployment`` list is reported
for visibility but never fails the gate: widening that list changes deployment
fingerprints and belongs to its own decision, not to a layout check.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

try:
    from creo_mechdog import bridge
except ModuleNotFoundError:  # unpacked source distribution without an editable install
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from creo_mechdog import bridge

ROOT = Path(__file__).resolve().parents[1]

#: Native sources built outside the worker link: the PCH input and the two callback DLLs.
NON_WORKER_TUS = ("pch.cpp", "blend_sync.cpp", "blend_loader.cpp")
#: DEV-004 P3 budgets: generic.cpp stays the dispatcher shell, domain files stay reviewable.
GENERIC_LINE_LIMIT = 1500
TU_LINE_LIMIT = 2000


def native_sources(native: Path, suffix: str) -> list[Path]:
    """Project sources under ``native`` excluding the vendored third-party tree."""
    return sorted(
        path
        for path in native.rglob(f"*{suffix}")
        if "third_party" not in path.relative_to(native).parts
    )


def _string_tuple(node: ast.AST) -> list[str]:
    if not isinstance(node, ast.Tuple):
        return []
    return [
        element.value
        for element in node.elts
        if isinstance(element, ast.Constant) and isinstance(element.value, str)
    ]


def _assign_targets(node: ast.Assign) -> list[str]:
    return [target.id for target in node.targets if isinstance(target, ast.Name)]


def module_constant(module: Path, name: str) -> list[str]:
    """String constants of a module-level tuple assignment."""
    tree = ast.parse(module.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and name in _assign_targets(node):
            return _string_tuple(node.value)
    return []


def function_local(module: Path, function: str, variable: str) -> list[str]:
    """String constants of a tuple assigned inside ``function``."""
    tree = ast.parse(module.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Assign) and variable in _assign_targets(inner):
                return _string_tuple(inner.value)
    return []


def identity_lists(root: Path) -> dict[str, list[str]]:
    """Read both identity lists from source so the gate never imports the MCP server."""
    return {
        "server._SOURCE_NAMES": module_constant(
            root / "src/creo_mechdog/server.py", "_SOURCE_NAMES"
        ),
        "reconciliation._deployment": function_local(
            root / "src/creo_mechdog/reconciliation.py", "_deployment", "names"
        ),
    }


def include_problems(native: Path, tus: list[str]) -> list[dict]:
    """A worker TU may not reach another implementation ``.cpp`` through quoted includes.

    The closure comes from the build itself, so the gate and ``build_native()``
    always agree on what the worker build chain is.
    """
    problems: list[dict] = []
    for name in tus:
        source = native / name
        if not source.is_file():
            continue
        closure, missing = bridge._native_include_closure(source)
        included = sorted(
            path.name for path in closure if path.suffix == ".cpp" and path != source.resolve()
        )
        if included:
            problems.append(
                {"check": "implementation_cpp_include", "tu": name, "included": included}
            )
        if missing:
            problems.append({"check": "unresolvable_include", "tu": name})
    return problems


def size_problems(native: Path) -> list[dict]:
    """generic.cpp keeps the dispatcher budget; every other TU keeps the domain budget."""
    problems: list[dict] = []
    for path in native_sources(native, ".cpp"):
        lines = len(path.read_text(encoding="utf-8").splitlines())
        limit = GENERIC_LINE_LIMIT if path.name == "generic.cpp" else TU_LINE_LIMIT
        if lines > limit:
            problems.append(
                {"check": "file_size", "file": path.name, "lines": lines, "limit": limit}
            )
    return problems


def worker_tu_problems(native: Path, tus: list[str]) -> list[dict]:
    """Every native implementation file is either a worker TU or a declared non-worker TU."""
    problems: list[dict] = []
    duplicates = sorted({name for name in tus if tus.count(name) > 1})
    if duplicates:
        problems.append({"check": "duplicate_worker_tu", "tus": duplicates})
    inventory = {path.name for path in native_sources(native, ".cpp")}
    absent = sorted(name for name in tus if name not in inventory)
    if absent:
        problems.append({"check": "worker_tu_missing_on_disk", "tus": absent})
    unlisted = sorted(inventory - set(tus) - set(NON_WORKER_TUS))
    if unlisted:
        problems.append({"check": "native_cpp_not_built_as_worker_tu", "files": unlisted})
    stale = sorted(name for name in NON_WORKER_TUS if name not in inventory)
    if stale:
        problems.append({"check": "non_worker_tu_missing", "files": stale})
    return problems


def identity_problems(root: Path, tus: list[str], lists: dict[str, list[str]]) -> list[dict]:
    """Identity lists may not name a missing file, and must keep every worker TU visible."""
    problems: list[dict] = []
    for label, names in lists.items():
        phantom = sorted(
            name for name in names if name.startswith("native/") and not (root / name).is_file()
        )
        if phantom:
            problems.append({"check": "identity_phantom", "list": label, "entries": phantom})
    service = set(lists.get("server._SOURCE_NAMES", []))
    unlisted = sorted(f"native/{name}" for name in tus if f"native/{name}" not in service)
    if unlisted:
        problems.append({"check": "worker_tu_missing_from_service_identity", "entries": unlisted})
    return problems


def coverage(root: Path, names: list[str]) -> dict:
    """How much of ``native`` an identity list names; informational only."""
    native = root / "native"
    sources = sorted(
        path.relative_to(root).as_posix()
        for suffix in (".cpp", ".h", ".hpp")
        for path in native_sources(native, suffix)
    )
    listed = set(names)
    uncovered = [name for name in sources if name not in listed]
    return {"covered": len(sources) - len(uncovered), "total": len(sources), "uncovered": uncovered}


def collect(root: Path) -> dict:
    native = root / "native"
    tus = list(bridge.NATIVE_TUS)
    lists = identity_lists(root)
    problems = [
        *include_problems(native, tus),
        *size_problems(native),
        *worker_tu_problems(native, tus),
        *identity_problems(root, tus, lists),
    ]
    sizes = {
        path.name: len(path.read_text(encoding="utf-8").splitlines())
        for path in native_sources(native, ".cpp")
    }
    largest = max(sizes.items(), key=lambda item: item[1]) if sizes else ("", 0)
    return {
        "root": str(root),
        "worker_tus": len(tus),
        "native_cpp": len(sizes),
        "generic_cpp_lines": sizes.get("generic.cpp", 0),
        "largest_tu": {"file": largest[0], "lines": largest[1]},
        "limits": {"generic_cpp": GENERIC_LINE_LIMIT, "translation_unit": TU_LINE_LIMIT},
        "coverage": {label: coverage(root, names) for label, names in lists.items()},
        "problems": problems,
        "consistent": not problems,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    report = collect(args.root.resolve())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["consistent"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
