"""Offline CLI for compiling SW Feature Graph IR or .analysis.json to Creo plan JSON (MIT).

Usage:
    python -m creo_mechdog.crosscad compile <analysis.json|graph.json> --out <plan.json> [--report <gaps.json>]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from creo_mechdog.crosscad.analysis_doc import (
    build_creo_analysis_doc,
    build_verification_report,
    plan_creo_analysis_assembly_build,
    summarize_analysis_doc,
    validate_creo_analysis_doc,
    verify_analysis_baseline,
)
from creo_mechdog.crosscad.compiler import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source
from creo_mechdog.crosscad.profile import (
    ALLOWED_SCHEMA_VERSIONS,
    MAX_IR_FILE_BYTES,
    _no_duplicate_json_keys,
    _reject_json_constant,
    load_ir_document,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _read_strict_json(path: Path) -> object:
    raw = path.read_bytes()
    if len(raw) > MAX_IR_FILE_BYTES:
        raise ValueError(f"file is {len(raw)} bytes; limit is {MAX_IR_FILE_BYTES} bytes")
    return json.loads(
        raw.decode("utf-8-sig"),
        object_pairs_hook=_no_duplicate_json_keys,
        parse_constant=_reject_json_constant,
    )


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

    exp_an_cmd = sub.add_parser(
        "export-analysis",
        help="Build a single-file creo-analysis/1 document from raw export_ir_source JSON.",
    )
    exp_an_cmd.add_argument("input_file", type=Path, help="Path to raw export_ir_source JSON")
    exp_an_cmd.add_argument(
        "--out", required=True, type=Path, help="Output path for *.creo.analysis.json"
    )
    exp_an_cmd.add_argument("--doc-key", default=None, help="Optional root document key")
    exp_an_cmd.add_argument(
        "--schema-version",
        default="crosscad-ir/1.1",
        choices=sorted(ALLOWED_SCHEMA_VERSIONS),
        help="Inner IR schema_version (default: crosscad-ir/1.1)",
    )
    exp_an_cmd.add_argument(
        "--include-raw-snapshot",
        action="store_true",
        help="Use detail='forensic' and embed sanitized evidence.source_snapshot",
    )
    exp_an_cmd.add_argument(
        "--source-sha256", default=None, help="Optional SHA-256 hex digest of source model file"
    )
    exp_an_cmd.add_argument(
        "--require-intent",
        action="store_true",
        help="Block executable graph if explicit sketch constraints/dimensions do not enter the plan",
    )

    insp_an_cmd = sub.add_parser(
        "inspect-analysis",
        help="Deterministically summarize a creo-analysis/1 document (offline, zero Creo calls).",
    )
    insp_an_cmd.add_argument("input_file", type=Path, help="Path to *.creo.analysis.json")
    insp_an_cmd.add_argument("--doc-key", default=None, help="Optional document key")
    insp_an_cmd.add_argument("--node-id", default=None, help="Optional node id to inspect")

    pref_cmd = sub.add_parser(
        "preflight",
        help="Validate a creo-analysis/1 document offline (zero Creo calls).",
    )
    pref_cmd.add_argument("input_file", type=Path, help="Path to *.creo.analysis.json")

    verify_cmd = sub.add_parser(
        "verify",
        help="Verify a target measurement against the baseline embedded in creo-analysis/1.",
    )
    verify_cmd.add_argument("analysis_file", type=Path, help="Path to *.creo.analysis.json")
    verify_cmd.add_argument(
        "--measurement",
        required=True,
        type=Path,
        help="Path to Creo mass properties or job receipt JSON",
    )
    verify_cmd.add_argument(
        "--inspection",
        type=Path,
        default=None,
        help="Optional path to Creo inspection JSON (bbox/topology)",
    )
    verify_cmd.add_argument(
        "--doc-key",
        default=None,
        help="Optional document key inside payload.documents (default: root)",
    )
    verify_cmd.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional output path for verification report JSON",
    )
    verify_cmd.add_argument(
        "--not-saved-reloaded",
        action="store_true",
        help="Mark saved-reload verification as not completed (produces built_unverified)",
    )
    verify_cmd.add_argument(
        "--job-receipt",
        type=Path,
        default=None,
        help="Optional job receipt JSON carrying job_id, model_id, revision, and saved_file_reloaded_and_verified",
    )
    verify_cmd.add_argument(
        "--expected-model-id",
        default=None,
        help="Expected 32-hex model_id that the job receipt must match",
    )
    verify_cmd.add_argument(
        "--expected-revision",
        type=int,
        default=None,
        help="Expected model revision that the job receipt must match",
    )

    plan_asm_cmd = sub.add_parser(
        "plan-assembly",
        help="Plan offline bottom-up assembly build order from a creo-analysis/1 assembly file.",
    )
    plan_asm_cmd.add_argument("analysis_file", type=Path, help="Path to *.creo.analysis.json")
    plan_asm_cmd.add_argument(
        "--registry",
        type=Path,
        default=None,
        help="Optional JSON mapping doc_key -> 32-hex model_id (or {model_id: ...})",
    )
    plan_asm_cmd.add_argument(
        "--strict-registry",
        action="store_true",
        help="Disallow placeholder model IDs; fail closed if any child doc_key is unregistered",
    )
    plan_asm_cmd.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional output path for the staged assembly build plan JSON",
    )

    args = parser.parse_args(argv)
    if args.command == "export-analysis":
        try:
            raw_obj = _read_strict_json(args.input_file)
            if not isinstance(raw_obj, dict):
                raise ValueError("Input JSON top level must be an object.")
            doc = build_creo_analysis_doc(
                raw_obj,
                doc_key=args.doc_key,
                detail="forensic" if args.include_raw_snapshot else "standard",
                schema_version=args.schema_version,
                source_sha256=args.source_sha256,
                require_intent=args.require_intent,
            )
            _write_json(args.out, doc)
        except ValueError as exc:
            err = {
                "status": "failed",
                "error_code": "ANALYSIS_EXPORT_FAILED",
                "message": str(exc),
                "native_called": False,
            }
            print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1
        root_key = doc["payload"]["root"]
        root_doc = doc["payload"]["documents"][root_key]
        out_summary = {
            "status": doc["status"]["export"],
            "delivery": doc["status"]["delivery"],
            "output_file": str(args.out),
            "root": root_key,
            "detail": doc["detail"],
            "payload_sha256": doc["integrity"]["payload_sha256"],
            "has_executable_graph": root_doc["ir"]["graph"] is not None,
            "gap_count": len(root_doc["diagnostics"]["gaps"]),
        }
        print(json.dumps(out_summary, ensure_ascii=False, indent=2))
        return 0 if root_doc["ir"]["graph"] is not None else 1

    if args.command == "inspect-analysis":
        try:
            doc_obj = _read_strict_json(args.input_file)
            if not isinstance(doc_obj, dict):
                raise ValueError("Input JSON top level must be an object.")
            summary_out = summarize_analysis_doc(
                doc_obj, doc_key=args.doc_key, node_id=args.node_id
            )
        except ValueError as exc:
            err = {"status": "failed", "error_code": "ANALYSIS_INSPECT_FAILED", "message": str(exc)}
            print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1
        print(json.dumps(summary_out, ensure_ascii=False, indent=2))
        return 0

    if args.command == "preflight":
        try:
            doc_obj = _read_strict_json(args.input_file)
            report = validate_creo_analysis_doc(doc_obj, run_compile_preflight=True)
        except ValueError as exc:
            report = {
                "ok": False,
                "status": "failed",
                "errors": [{"code": "INVALID_JSON", "message": str(exc)}],
                "gaps": [],
                "warnings": [],
                "native_called": False,
            }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    if args.command == "verify":
        try:
            doc_obj = _read_strict_json(args.analysis_file)
            if not isinstance(doc_obj, dict):
                raise ValueError("Analysis JSON top level must be an object.")
            val = validate_creo_analysis_doc(doc_obj, run_compile_preflight=False)
            if val["errors"]:
                err_report = {
                    "status": "failed",
                    "error_code": "INVALID_ANALYSIS_DOC",
                    "errors": val["errors"],
                    "gaps": val["gaps"],
                    "warnings": val["warnings"],
                    "native_called": False,
                }
                if args.out is not None:
                    _write_json(args.out, err_report)
                print(json.dumps(err_report, ensure_ascii=False, indent=2))
                return 1

            raw_analysis_bytes = args.analysis_file.read_bytes()
            import hashlib as _hashlib

            input_sha256 = _hashlib.sha256(raw_analysis_bytes).hexdigest()
            meas_obj = _read_strict_json(args.measurement)
            if not isinstance(meas_obj, dict):
                raise ValueError("Measurement JSON top level must be an object.")
            receipt_obj: dict[str, object] | None = None
            if args.job_receipt is not None:
                raw_rec = _read_strict_json(args.job_receipt)
                if not isinstance(raw_rec, dict):
                    raise ValueError("Job receipt JSON top level must be an object.")
                receipt_obj = raw_rec
            inner_meas = (
                meas_obj.get("result") if isinstance(meas_obj.get("result"), dict) else meas_obj
            )
            if args.inspection is not None:
                insp_obj = _read_strict_json(args.inspection)
                if not isinstance(insp_obj, dict):
                    raise ValueError("Inspection JSON top level must be an object.")
                inner_insp = (
                    insp_obj.get("result") if isinstance(insp_obj.get("result"), dict) else insp_obj
                )
                mp_part = (
                    inner_meas.get("mass_properties")
                    if isinstance(inner_meas.get("mass_properties"), dict)
                    else inner_meas
                )
                insp_part = (
                    inner_insp.get("inspection")
                    if isinstance(inner_insp.get("inspection"), dict)
                    else inner_insp
                )
                meas_bundle: dict[str, object] = {
                    "mass_properties": mp_part,
                    "inspection": insp_part,
                }
            else:
                meas_bundle = dict(meas_obj)

            # Propagate identity & saved_file_reloaded_and_verified strictly from evidence.
            inner_rec = (
                receipt_obj.get("result")
                if (isinstance(receipt_obj, dict) and isinstance(receipt_obj.get("result"), dict))
                else (receipt_obj or {})
            )
            if isinstance(receipt_obj, dict):
                for key in ("status", "job_id", "model_id", "revision"):
                    if key in receipt_obj and key not in meas_bundle:
                        meas_bundle[key] = receipt_obj[key]
            explicit_reload = (
                (
                    isinstance(receipt_obj, dict)
                    and receipt_obj.get("saved_file_reloaded_and_verified") is True
                )
                or inner_rec.get("saved_file_reloaded_and_verified") is True
                or meas_obj.get("saved_file_reloaded_and_verified") is True
                or inner_meas.get("saved_file_reloaded_and_verified") is True
            )
            explicit_reload_false = (
                args.not_saved_reloaded
                or (
                    isinstance(receipt_obj, dict)
                    and receipt_obj.get("saved_file_reloaded_and_verified") is False
                )
                or inner_rec.get("saved_file_reloaded_and_verified") is False
                or meas_obj.get("saved_file_reloaded_and_verified") is False
                or inner_meas.get("saved_file_reloaded_and_verified") is False
            )
            saved_reloaded: bool = False if explicit_reload_false else explicit_reload
            if saved_reloaded and "saved_file_reloaded_and_verified" not in meas_bundle:
                meas_bundle["saved_file_reloaded_and_verified"] = True
            verify_res = verify_analysis_baseline(
                doc_obj,
                meas_bundle,
                doc_key=args.doc_key,
                native_executed=True,
                saved_reloaded=saved_reloaded,
                expected_model_id=args.expected_model_id,
                expected_revision=args.expected_revision,
            )
            report = build_verification_report(
                doc_obj,
                verify_res,
                input_sha256=input_sha256,
                job_receipt=receipt_obj
                or (meas_obj if ("job_id" in meas_obj or "status" in meas_obj) else None),
            )
            # Keep top-level comparison/local_checks fields accessible to existing callers
            if "comparison" in verify_res:
                report["comparison"] = verify_res["comparison"]
            if "failed_metrics" in verify_res:
                report["failed_metrics"] = verify_res["failed_metrics"]
            if "failed_checks" in verify_res:
                report["failed_checks"] = verify_res["failed_checks"]
            if "missing_checks" in verify_res:
                report["missing_checks"] = verify_res["missing_checks"]
            if "missing_metrics" in verify_res:
                report["missing_metrics"] = verify_res["missing_metrics"]
        except (OSError, ValueError) as exc:
            report = {
                "status": "failed",
                "error_code": "ANALYSIS_VERIFY_FAILED",
                "message": str(exc),
                "native_called": False,
            }
        if args.out is not None:
            _write_json(args.out, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report.get("status") == "geometry_verified" else 1

    if args.command == "plan-assembly":
        try:
            doc_obj = _read_strict_json(args.analysis_file)
            if not isinstance(doc_obj, dict):
                raise ValueError("Analysis JSON top level must be an object.")
            reg_obj = None
            if args.registry is not None:
                raw_reg = _read_strict_json(args.registry)
                if not isinstance(raw_reg, dict):
                    raise ValueError("Registry JSON top level must be an object.")
                reg_obj = raw_reg
            plan = plan_creo_analysis_assembly_build(
                doc_obj,
                part_registry=reg_obj,
                allow_placeholder_ids=not args.strict_registry,
            )
        except (OSError, ValueError) as exc:
            plan = {
                "ok": False,
                "status": "rejected",
                "error_code": "ASSEMBLY_PLAN_FAILED",
                "errors": [{"code": "ASSEMBLY_PLAN_FAILED", "message": str(exc)}],
                "gaps": [],
                "warnings": [],
                "native_called": False,
            }
        if plan.get("ok") and args.out is not None:
            _write_json(args.out, plan)
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0 if plan.get("ok") else 1

    if args.command == "normalize-creo":
        raw_obj = json.loads(args.input_file.read_text(encoding="utf-8"))
        raw_ir = raw_obj.get("ir_source", raw_obj) if isinstance(raw_obj, dict) else {}
        exported = normalize_creo_ir_source(
            raw_ir,
            source_sha256=args.source_sha256,
            allow_approximated=args.allow_approximated,
            schema_version=args.schema_version,
        )
        if exported.ok:
            _write_json(args.out, exported.graph)
            if args.baseline_out is not None:
                _write_json(args.baseline_out, exported.baseline)
        summary = {
            "status": "exported" if exported.ok else "gap_blocked",
            "output_graph": str(args.out) if exported.ok else None,
            "output_baseline": (
                str(args.baseline_out) if (exported.ok and args.baseline_out) else None
            ),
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
