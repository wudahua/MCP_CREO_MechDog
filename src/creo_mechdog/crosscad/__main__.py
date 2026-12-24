"""Offline CLI for compiling SW Feature Graph IR or .analysis.json to Creo plan JSON (MIT).

Usage:
    python -m creo_mechdog.crosscad compile <analysis.json|graph.json> --out <plan.json> [--report <gaps.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from creo_mechdog.crosscad.compiler import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source
from creo_mechdog.crosscad.profile import ALLOWED_SCHEMA_VERSIONS, load_ir_document


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        prog="python -m creo_mechdog.crosscad",
        description="Offline SW Feature Graph IR -> Creo plan compiler (zero Creo calls).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    compile_cmd = sub.add_parser(
        "compile",
        help="Compile a graph or .analysis.json to Creo operations or staged sheet metal jobs.",
    )
    compile_cmd.add_argument("input_file", help="Path to graph.json or .analysis.json")
    compile_cmd.add_argument(
        "--out", required=True, type=Path, help="Output path for the Creo plan JSON"
    )
    compile_cmd.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional output path for full compilation/GAP report JSON",
    )
    compile_cmd.add_argument(
        "--allow-external-refs",
        action="store_true",
        help="Allow references to labels defined on an existing target model",
    )

    norm_cmd = sub.add_parser(
        "normalize-creo",
        help="Normalize raw export_ir_source JSON into MechDog Exchange Profile IR + baseline JSON.",
    )
    norm_cmd.add_argument("input_file", type=Path, help="Path to raw export_ir_source JSON")
    norm_cmd.add_argument("--out", required=True, type=Path, help="Output path for SW graph JSON")
    norm_cmd.add_argument(
        "--baseline-out", type=Path, default=None, help="Output path for external baseline JSON"
    )
    norm_cmd.add_argument(
        "--source-sha256", default=None, help="Optional SHA-256 hex digest of source .prt file"
    )
    norm_cmd.add_argument(
        "--allow-approximated",
        action="store_true",
        help="Allow approximated expansion of unsupported Creo pattern types",
    )
    norm_cmd.add_argument(
        "--schema-version",
        default=None,
        choices=sorted(ALLOWED_SCHEMA_VERSIONS),
        help="Output IR schema_version (default: crosscad-ir/1.0)",
    )

    args = parser.parse_args(argv)
    if args.command == "normalize-creo":
        raw_obj = json.loads(args.input_file.read_text(encoding="utf-8"))
        raw_ir = raw_obj.get("ir_source", raw_obj) if isinstance(raw_obj, dict) else {}
        exported = normalize_creo_ir_source(
            raw_ir,
            source_sha256=args.source_sha256,
            allow_approximated=args.allow_approximated,
            schema_version=args.schema_version,
        )
        _write_json(args.out, exported.graph)
        if args.baseline_out is not None:
            _write_json(args.baseline_out, exported.baseline)
        summary = {
            "status": "exported" if exported.ok else "gap_blocked",
            "output_graph": str(args.out),
            "output_baseline": str(args.baseline_out) if args.baseline_out else None,
            "node_count": len(exported.graph.get("nodes") or []),
            "gaps": exported.gaps,
            "warnings": exported.warnings,
            "omitted_features": exported.omitted_features,
            "approximated": exported.approximated,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if exported.ok else 1

    try:
        graph, source_record = load_ir_document(args.input_file, require_absolute=False)
    except ValueError as exc:
        err_payload = {
            "status": "rejected",
            "error_code": "IR_INVALID_FILE",
            "message": str(exc),
            "errors": [{"code": "IR_INVALID_FILE", "message": str(exc)}],
            "gaps": [],
            "native_called": False,
        }
        if args.report is not None:
            _write_json(args.report, err_payload)
        print(json.dumps(err_payload, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    try:
        compiled = compile_sw_graph(graph, allow_external_refs=args.allow_external_refs)
    except CrossCADCompilationError as exc:
        report_payload = {**exc.payload, "source": source_record}
        if args.report is not None:
            _write_json(args.report, report_payload)
        print(json.dumps(report_payload, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    # A bend cannot run in the same job as its driving sketch.
    if compiled.model_type == "sheetmetal":
        _write_json(
            args.out,
            {
                "model_type": compiled.model_type,
                "template_name": compiled.template_name,
                "stages": compiled.stages,
            },
        )
    else:
        _write_json(args.out, compiled.raw_operations)
    ok_report = {
        "status": "compiled",
        "source": source_record,
        "output_plan": str(args.out),
        "schema_version": compiled.schema_version,
        "profile_version": compiled.profile_version,
        "units": compiled.units,
        "operation_count": len(compiled.operations),
        "model_type": compiled.model_type,
        "stage_count": len(compiled.stages),
        "node_to_labels": compiled.node_to_labels,
        "compatibility": compiled.compatibility,
        "warnings": compiled.warnings,
        "native_called": False,
    }
    if args.report is not None:
        _write_json(args.report, ok_report)
    print(json.dumps(ok_report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
