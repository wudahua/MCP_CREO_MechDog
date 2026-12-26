"""DEV-142: detect drift between registered operations/schemas and Markdown docs/recipes/skills.

Run from any working directory::

    python tools/check_doc_drift.py
    python tools/check_doc_drift.py --root <checkout> [--strict]

Exit 0 when no unknown/misspelled ``"op"`` names appear in docs/recipes/skills
(and, under ``--strict``, when every registered operation is documented at least
once across ``docs/reference/``, ``src/creo_mechdog/recipes/`` or
``.agents/skills/creo-modeling/``).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    from creo_mechdog import capabilities
except ModuleNotFoundError:  # unpacked source tree without editable install
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from creo_mechdog import capabilities

ROOT = Path(__file__).resolve().parents[1]

_JSON_OP_PATTERN = re.compile(r'"op"\s*:\s*"([a-z][a-z0-9_]*)"')
#: Placeholder names intentionally used in syntax templates (not real operations).
_PLACEHOLDER_OPS = frozenset({"your_op", "op_name", "example_op"})
#: Retired/stale summary phrases barred from src/creo_mechdog/recipes/index.json (BUG-372).
_STALE_RECIPE_SUMMARY_PHRASES = (
    "C1 18-Node",
    "legacy creo-ir/1.0 (deprecated",
    "deprecation warning retained per D19",
)


def _check_recipe_index_stale_summaries(root: Path) -> list[dict]:
    index_path = root / "src" / "creo_mechdog" / "recipes" / "index.json"
    if not index_path.is_file():
        return []
    rel = index_path.relative_to(root).as_posix()
    try:
        data = json.loads(index_path.read_text(encoding="utf-8", errors="replace"))
    except ValueError as exc:
        return [{"file": rel, "topic": None, "phrase": f"invalid JSON: {exc}"}]
    findings: list[dict] = []
    for entry in data.get("recipes") or ():
        if not isinstance(entry, dict):
            continue
        topic = entry.get("topic")
        summary = str(entry.get("summary") or "")
        for phrase in _STALE_RECIPE_SUMMARY_PHRASES:
            if phrase in summary:
                findings.append({"file": rel, "topic": topic, "phrase": phrase})
    return findings


def _doc_targets(root: Path) -> list[Path]:
    targets: list[Path] = []
    for rel in (
        "docs/REFERENCE_SYNTAX.md",
        "docs/reference",
        "src/creo_mechdog/recipes",
        ".agents/skills/creo-modeling",
    ):
        path = root / rel
        if path.is_file():
            targets.append(path)
        elif path.is_dir():
            targets.extend(sorted(p for p in path.rglob("*.md") if p.is_file()))
    return sorted(set(targets))


def check_doc_drift(root: Path) -> dict:
    registered = set(capabilities.REGISTERED_OPERATIONS)
    files = _doc_targets(root)
    unknown_ops: list[dict] = []
    mentioned_ops: set[str] = set()

    for path in files:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for op in registered:
            if re.search(rf"\b{re.escape(op)}\b", text):
                mentioned_ops.add(op)
        for lineno, line in enumerate(text.splitlines(), 1):
            for match in _JSON_OP_PATTERN.finditer(line):
                op_name = match.group(1)
                if op_name in _PLACEHOLDER_OPS:
                    continue
                if op_name not in registered:
                    unknown_ops.append({"file": rel, "line": lineno, "op": op_name})
                else:
                    mentioned_ops.add(op_name)

    undocumented = sorted(registered - mentioned_ops)
    stale_recipe_summaries = _check_recipe_index_stale_summaries(root)
    return {
        "root": str(root),
        "files_scanned": len(files),
        "registered_op_count": len(registered),
        "documented_op_count": len(mentioned_ops),
        "unknown_ops_in_docs": unknown_ops,
        "stale_recipe_summaries": stale_recipe_summaries,
        "undocumented_ops": undocumented,
        "consistent": (not unknown_ops) and (not stale_recipe_summaries),
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Also fail when any registered operation is absent from docs/recipes/skills.",
    )
    args = parser.parse_args(argv)
    report = check_doc_drift(args.root.resolve())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["consistent"]:
        return 1
    if args.strict and report["undocumented_ops"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
