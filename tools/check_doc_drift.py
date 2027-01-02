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
#: Canonical CrossCAD-IR repository URL expected in local interop redirect banners (CR-01).
_CROSSCAD_IR_CANONICAL_URL = "https://github.com/wudahua/CrossCAD-IR"
_CROSSCAD_IR_REDIRECT_DOCS = (
    "docs/interop/MECHDOG_EXCHANGE_PROFILE.md",
    "docs/interop/MATE_ALIGNMENT_CALIBRATION.md",
)
_CROSSCAD_IR_PIN_RE = re.compile(
    r"^\s*crosscad-ir\s*@\s*git\+https://github\.com/wudahua/CrossCAD-IR@(?:v(\d+\.\d+\.\d+)|([0-9a-f]{7,40}))\s*$",
    re.MULTILINE,
)


def _check_crosscad_ir_doc_alignment(root: Path) -> list[dict]:
    """CR-01: verify local interop docs point to CrossCAD-IR and version pins agree."""
    findings: list[dict] = []
    for rel in _CROSSCAD_IR_REDIRECT_DOCS:
        doc_path = root / rel
        if not doc_path.is_file():
            continue
        text = doc_path.read_text(encoding="utf-8", errors="replace")
        if _CROSSCAD_IR_CANONICAL_URL not in text:
            findings.append(
                {
                    "file": rel,
                    "issue": "missing_crosscad_ir_redirect",
                    "expected": _CROSSCAD_IR_CANONICAL_URL,
                }
            )

    req_pins: dict[str, str | None] = {}
    pin_is_tag: dict[str, bool] = {}
    for req_rel in ("requirements.txt", "requirements.lock.txt"):
        req_path = root / req_rel
        if not req_path.is_file():
            continue
        req_text = req_path.read_text(encoding="utf-8", errors="replace")
        match = _CROSSCAD_IR_PIN_RE.search(req_text)
        if match is None:
            req_pins[req_rel] = None
            findings.append(
                {
                    "file": req_rel,
                    "issue": "missing_or_unpinned_crosscad_ir_tag",
                    "expected": "crosscad-ir @ git+https://github.com/wudahua/CrossCAD-IR@vX.Y.Z or @<7-40 hex sha>",
                }
            )
        elif match.group(1) is not None:
            req_pins[req_rel] = match.group(1)
            pin_is_tag[req_rel] = True
        else:
            req_pins[req_rel] = match.group(2)
            pin_is_tag[req_rel] = False

    pinned_versions = {v for v in req_pins.values() if v is not None}
    if len(pinned_versions) > 1:
        findings.append(
            {
                "file": "requirements.txt",
                "issue": "crosscad_ir_pin_mismatch",
                "pins": req_pins,
            }
        )
    elif len(pinned_versions) == 1 and all(pin_is_tag.values()):
        expected_ver = next(iter(pinned_versions))
        try:
            import crosscad_ir  # type: ignore[import-not-found]

            installed_ver = getattr(crosscad_ir, "__version__", None)
            if installed_ver and installed_ver != expected_ver:
                findings.append(
                    {
                        "file": "requirements.lock.txt",
                        "issue": "crosscad_ir_installed_version_mismatch",
                        "pinned": expected_ver,
                        "installed": installed_ver,
                    }
                )
        except ImportError:
            pass

    return findings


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


def _check_skill_baseline_version(root: Path) -> list[dict]:
    """BUG-377: SKILL.md '基线版本 **X.Y.Z**' must match version.py VERSION."""
    version_path = root / "version.py"
    skill_path = root / ".agents" / "skills" / "creo-modeling" / "SKILL.md"
    if not version_path.is_file() or not skill_path.is_file():
        return []
    try:
        vtext = version_path.read_text(encoding="utf-8", errors="replace")
        stext = skill_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    vm = re.search(r"^VERSION\s*=\s*['\"]([^'\"]+)['\"]", vtext, flags=re.M)
    sm = re.search(r"基线版本\s*\*\*([^*]+)\*\*", stext)
    if vm is None or sm is None:
        return []
    expected = vm.group(1).strip()
    actual = sm.group(1).strip()
    if expected == actual:
        return []
    rel = skill_path.relative_to(root).as_posix()
    return [
        {
            "file": rel,
            "expected_version": expected,
            "actual_version": actual,
        }
    ]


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
    skill_baseline_mismatches = _check_skill_baseline_version(root)
    crosscad_ir_doc_alignment = _check_crosscad_ir_doc_alignment(root)
    return {
        "root": str(root),
        "files_scanned": len(files),
        "registered_op_count": len(registered),
        "documented_op_count": len(mentioned_ops),
        "unknown_ops_in_docs": unknown_ops,
        "stale_recipe_summaries": stale_recipe_summaries,
        "skill_baseline_mismatches": skill_baseline_mismatches,
        "crosscad_ir_doc_alignment": crosscad_ir_doc_alignment,
        "undocumented_ops": undocumented,
        "consistent": (
            (not unknown_ops)
            and (not stale_recipe_summaries)
            and (not skill_baseline_mismatches)
            and (not crosscad_ir_doc_alignment)
        ),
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
