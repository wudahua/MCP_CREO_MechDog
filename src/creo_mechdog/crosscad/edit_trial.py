"""Independent Phase 3 L4 edit-trial receipt builder, validator, and guards (MIT).

Implements ``crosscad-edit-trial/0`` as defined by ``CrossCAD-IR``
``spec/EDIT_TRIAL_L4.md`` and ``schema/crosscad-edit-trial.schema.json``.
Strictly decoupled from frozen ``reload_evidence.py`` / ``crosscad-evidence/1``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import crosscad_ir

from creo_mechdog.crosscad.compiler import CompiledCrossCAD, compile_sw_graph
from creo_mechdog.crosscad.param_edit import (
    guard_ambiguous_instance,
    guard_readback_before_conflict,
    guard_regen_freshness_and_preservation,
    guard_through_hole_integrity,
)
from creo_mechdog.crosscad.profile import crosscad_ir_contract_version, validate_profile

EDIT_TRIAL_SCHEMA_VERSION = "crosscad-edit-trial/0"
TRIAL_KINDS = frozenset({"main_edit", "guard_negative"})
EDIT_TRACKS = frozenset({"in_place_l4", "ai_stateless_second_edit", "ir_rebuild_control"})
SOURCE_CADS = frozenset({"solidworks", "creo", "catia", "hand_authored"})
TARGET_CADS = frozenset({"solidworks", "creo", "catia"})
ANCHOR_STATES = frozenset({"input", "pinned", "current", "native"})
UNRESOLVED_REASONS = frozenset(
    {"NotFound", "MultipleCandidates", "ConflictingIdentities", "DifferentEvaluation"}
)
REGEN_STATUSES = frozenset({"current", "stale", "failed", "not_run"})
MEASURED_ON_STATES = frozenset({"post_reload", "stale_cached", "unmeasured"})
BINDING_MODES = frozenset({"literal", "parameter", "negated_parameter", "unknown"})
ISSUE_CLASSES = frozenset({"A_protocol_semantic", "B_adapter_codec", "verification_gap"})
MAIN_VERDICTS = frozenset(
    {
        "task_satisfied",
        "geometry_only",
        "explicitly_unsupported",
        "execution_or_regen_failed",
        "insufficient_evidence",
    }
)
GUARD_VERDICT = "guard_refused_as_expected"
ALL_VERDICTS = MAIN_VERDICTS | {GUARD_VERDICT}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TEXT_LF_SUFFIXES = frozenset({".json", ".md", ".txt", ".yml", ".yaml", ".toml"})

_REQUIRED_TOP_LEVEL = (
    "trial_schema",
    "trial_id",
    "case_id",
    "trial_kind",
    "edit_track",
    "link",
    "target",
    "source_baseline",
    "step_index",
    "previous_trial_id",
    "session_cleared",
    "edit_request",
    "targeting",
    "native_write",
    "dependency_audit",
    "verdict",
    "silent_loss_detected",
    "run_at",
    "operator",
)

__all__ = [
    "ALL_VERDICTS",
    "ANCHOR_STATES",
    "BINDING_MODES",
    "EDIT_TRACKS",
    "EDIT_TRIAL_SCHEMA_VERSION",
    "GUARD_VERDICT",
    "ISSUE_CLASSES",
    "MAIN_VERDICTS",
    "MEASURED_ON_STATES",
    "REGEN_STATUSES",
    "SOURCE_CADS",
    "TARGET_CADS",
    "TRIAL_KINDS",
    "UNRESOLVED_REASONS",
    "audit_feature_substitutions",
    "audit_pilot00_compilation",
    "build_edit_trial_receipt",
    "build_guard_01_receipt",
    "build_guard_02_receipt",
    "build_guard_03_receipt",
    "build_guard_04_receipt",
    "evaluate_trial_verdict",
    "guard_ambiguous_instance",
    "guard_readback_before_conflict",
    "guard_regen_freshness_and_preservation",
    "guard_through_hole_integrity",
    "recover_stateless_edit_context",
    "sha256_lf_bytes",
    "sha256_lf_file",
    "validate_edit_trial_receipt",
    "write_edit_trial_receipt",
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and len(value.strip()) > 0


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, bool, int, float))


def _is_vec3(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 3 and all(_is_number(v) for v in value)


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _is_non_empty_str_list(value: Any) -> bool:
    return isinstance(value, list) and len(value) >= 1 and all(_is_non_empty_str(v) for v in value)


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def sha256_lf_bytes(raw: bytes, *, normalize_lf: bool = True) -> str:
    """Compute SHA-256 hex digest with optional CRLF -> LF normalization."""
    payload = raw.replace(b"\r\n", b"\n") if normalize_lf else raw
    return hashlib.sha256(payload).hexdigest()


def sha256_lf_file(path: Path) -> str:
    """Compute cross-platform SHA-256 matching ``crosscad_ir.evidence.sha256_file``."""
    return sha256_lf_bytes(
        path.read_bytes(),
        normalize_lf=path.suffix.lower() in _TEXT_LF_SUFFIXES,
    )


def audit_feature_substitutions(
    graph: Mapping[str, Any],
    compiled: CompiledCrossCAD,
) -> list[dict[str, Any]]:
    """Detect native command substitutions and document their edit-domain boundaries."""
    op_by_label = {
        str(op.get("label")): op
        for op in compiled.operations
        if isinstance(op, Mapping) and op.get("label")
    }
    substitutions: list[dict[str, Any]] = []
    for node in graph.get("nodes") or []:
        if not isinstance(node, Mapping):
            continue
        node_id = str(node.get("id") or "")
        ntype = str(node.get("type") or "")
        if not node_id or not ntype:
            continue
        labels = compiled.node_to_labels.get(node_id) or []
        mapped_ops = [op_by_label[lbl] for lbl in labels if lbl in op_by_label]
        op_names = [str(op.get("op") or "") for op in mapped_ops]

        if ntype == "hole" and isinstance(node.get("points"), list) and len(node["points"]) >= 2:
            substitutions.append(
                {
                    "source_node_id": node_id,
                    "source_type": "hole(points[])",
                    "target_op": (
                        f"multi-circle sketch+extrude(cut) ({len(node['points'])} coplanar holes)"
                        if node.get("thread") is None
                        else f"{len(node['points'])}x native standard tapped holes"
                    ),
                    "valid_edit_domain": (
                        "Shared hole diameter, blind depth, and thread depth edits across the "
                        "fixed coplanar point set."
                    ),
                    "breaks_on": (
                        "Adding or removing hole points in-place without regenerating the sketch "
                        "or point-anchored hole group."
                    ),
                }
            )
        elif ntype == "hole" and "sketch" in op_names and "extrude" in op_names:
            substitutions.append(
                {
                    "source_node_id": node_id,
                    "source_type": "hole",
                    "target_op": "sketch+extrude(cut)",
                    "valid_edit_domain": (
                        "Simple cylindrical drilled holes with fixed axis/origin; "
                        "diameter and blind depth edits remain equivalent."
                    ),
                    "breaks_on": (
                        "Adding counterbore, countersink, standard thread, or hole-callout "
                        "semantics; moving placement face without re-anchoring sketch plane."
                    ),
                }
            )
        elif ntype == "box" and "sketch" in op_names and "extrude" in op_names:
            substitutions.append(
                {
                    "source_node_id": node_id,
                    "source_type": "box",
                    "target_op": "sketch+extrude(add)",
                    "valid_edit_domain": (
                        "Axis-aligned rectangular solids; width/length/height edits keep "
                        "extrude geometry equivalent."
                    ),
                    "breaks_on": (
                        "Replacing primitive box with non-rectangular profile or asymmetric "
                        "draft/taper semantics."
                    ),
                }
            )
        elif ntype == "mirror":
            for op in mapped_ops:
                if op.get("op") == "linear_pattern" and op.get("count2") == 2:
                    substitutions.append(
                        {
                            "source_node_id": node_id,
                            "source_type": "mirror",
                            "target_op": (
                                f"linear_pattern ({op['label']}, 2D: "
                                f"dir1 count={op['count']} spacing={op['spacing']}mm, "
                                f"dir2 count2={op['count2']} spacing2={op['spacing2']}mm)"
                            ),
                            "valid_edit_domain": (
                                "plate_thickness > 0, hole pattern spacing/count edits along "
                                "dir1, and seed hole diameter edits"
                            ),
                            "breaks_on": (
                                "moving mirror plane away from origin or shifting seed center "
                                "perpendicular to mirror plane without recomputing dir2 spacing2"
                            ),
                        }
                    )
        elif ntype == "extrude" and node.get("end") == "through_all":
            ext_ops = [op for op in mapped_ops if op.get("op") == "extrude"]
            if ext_ops and any(op.get("depth_type") != "through_all" for op in ext_ops):
                actual_dt = [op.get("depth_type") for op in ext_ops]
                substitutions.append(
                    {
                        "source_node_id": node_id,
                        "source_type": "extrude(through_all)",
                        "target_op": f"extrude(depth_type={actual_dt})",
                        "valid_edit_domain": "Only valid at exact initial base thickness.",
                        "breaks_on": (
                            "Increasing base thickness causes silent through-hole loss "
                            "(flattened to blind cut)."
                        ),
                    }
                )
    return substitutions


def audit_pilot00_compilation(graph: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and compile a Pilot 00 A/B hole plate IR with termination audit."""
    graph_dict = dict(graph)
    cx_report = crosscad_ir.validate(graph_dict, profile="1.3.0")
    prof_report = validate_profile(graph_dict)
    compiled = compile_sw_graph(graph_dict)
    substitutions = audit_feature_substitutions(graph_dict, compiled)

    cut_nodes = {
        str(n.get("id")): n
        for n in (graph_dict.get("nodes") or [])
        if isinstance(n, Mapping) and n.get("type") == "extrude" and n.get("operation") == "cut"
    }
    cut_ops: dict[str, dict[str, Any]] = {}
    through_flattened: list[str] = []
    for node_id, node in cut_nodes.items():
        labels = set(compiled.node_to_labels.get(node_id) or [])
        for op in compiled.operations:
            if op.get("op") == "extrude" and op.get("label") in labels:
                cut_ops[node_id] = {
                    "label": op.get("label"),
                    "mode": op.get("mode"),
                    "depth_type": op.get("depth_type"),
                    "depth": op.get("depth"),
                    "into_material": op.get("into_material"),
                    "defaulted_fields": list(op.get("defaulted_fields") or []),
                }
                if node.get("end") == "through_all" and op.get("depth_type") != "through_all":
                    through_flattened.append(node_id)

    return {
        "crosscad_ir_version": crosscad_ir_contract_version(),
        "crosscad_ir_errors": list(cx_report.errors),
        "crosscad_ir_warnings": list(cx_report.warnings),
        "profile_ok": bool(prof_report.ok),
        "profile_errors": list(prof_report.errors),
        "profile_gaps": list(prof_report.gaps),
        "compiler_warnings": list(compiled.warnings),
        "node_to_labels": {k: list(v) for k, v in compiled.node_to_labels.items()},
        "operation_count": len(compiled.operations),
        "cut_operations": cut_ops,
        "feature_substitutions": substitutions,
        "through_all_preserved": len(through_flattened) == 0,
        "through_flattened_nodes": through_flattened,
    }


def evaluate_trial_verdict(
    *,
    trial_kind: str,
    candidate_count: int,
    write_called: bool,
    regen_status: str,
    saved_reloaded: bool,
    previous_file_preserved: bool,
    expected_changes: Sequence[Mapping[str, Any]],
    invariants: Sequence[Mapping[str, Any]],
    lost_relations: Sequence[str],
    silent_loss_detected: bool = False,
    explicitly_unsupported: bool = False,
) -> tuple[str, bool]:
    """Compute ``(verdict, silent_loss_detected)`` enforcing L4 hard invariants."""
    silent_loss = bool(silent_loss_detected)
    has_inv_failure = any(inv.get("passed") is False for inv in invariants)
    has_change_failure = any(chg.get("passed") is False for chg in expected_changes)

    if trial_kind == "guard_negative":
        prevented_before_write = not write_called
        isolated_after_regen = regen_status in ("failed", "stale") and previous_file_preserved
        caught_relation_loss = silent_loss or has_inv_failure
        if prevented_before_write or isolated_after_regen or caught_relation_loss:
            return GUARD_VERDICT, silent_loss
        return "execution_or_regen_failed", silent_loss

    if explicitly_unsupported:
        return "explicitly_unsupported", silent_loss
    if candidate_count != 1:
        return "insufficient_evidence", silent_loss
    if not write_called or regen_status == "failed":
        return "execution_or_regen_failed", silent_loss
    if regen_status != "current" or not saved_reloaded:
        return "insufficient_evidence", silent_loss
    if not invariants:
        return "insufficient_evidence", silent_loss
    if any(inv.get("measured_on_state") != "post_reload" for inv in invariants):
        return "insufficient_evidence", silent_loss
    if silent_loss or lost_relations or has_inv_failure:
        return "geometry_only", silent_loss
    if has_change_failure:
        return "execution_or_regen_failed", silent_loss
    return "task_satisfied", False


def validate_edit_trial_receipt(receipt: Mapping[str, Any]) -> list[str]:
    """Validate a ``crosscad-edit-trial/0`` receipt against schema & semantic rules."""
    errors: list[str] = []
    if not isinstance(receipt, Mapping):
        return ["root document must be a JSON object"]

    for field in _REQUIRED_TOP_LEVEL:
        if field not in receipt:
            errors.append(f"missing required top-level field: {field}")
    if errors:
        return errors

    if receipt["trial_schema"] != EDIT_TRIAL_SCHEMA_VERSION:
        errors.append(f"trial_schema must be {EDIT_TRIAL_SCHEMA_VERSION!r}")
    if not _is_non_empty_str(receipt["trial_id"]):
        errors.append("trial_id must be a non-empty string")
    if not _is_non_empty_str(receipt["case_id"]):
        errors.append("case_id must be a non-empty string")
    kind = receipt["trial_kind"]
    if kind not in TRIAL_KINDS:
        errors.append(f"trial_kind must be one of {sorted(TRIAL_KINDS)}, got {kind!r}")
    track = receipt["edit_track"]
    if track not in EDIT_TRACKS:
        errors.append(f"edit_track must be one of {sorted(EDIT_TRACKS)}, got {track!r}")
    if type(receipt["step_index"]) is not int or receipt["step_index"] < 1:
        errors.append("step_index must be an integer >= 1")
    prev_id = receipt["previous_trial_id"]
    if prev_id is not None and not isinstance(prev_id, str):
        errors.append("previous_trial_id must be a string or null")
    if type(receipt["session_cleared"]) is not bool:
        errors.append("session_cleared must be a boolean")
    if type(receipt["silent_loss_detected"]) is not bool:
        errors.append("silent_loss_detected must be a boolean")
    if not isinstance(receipt["run_at"], str) or len(receipt["run_at"]) < 10:
        errors.append("run_at must be an ISO timestamp string of length >= 10")
    if not _is_non_empty_str(receipt["operator"]):
        errors.append("operator must be a non-empty string")

    link = receipt["link"]
    if not isinstance(link, Mapping):
        errors.append("link must be an object")
    else:
        if link.get("source_cad") not in SOURCE_CADS:
            errors.append(f"link.source_cad invalid: {link.get('source_cad')!r}")
        if link.get("target_cad") not in TARGET_CADS:
            errors.append(f"link.target_cad invalid: {link.get('target_cad')!r}")

    target = receipt["target"]
    if not isinstance(target, Mapping):
        errors.append("target must be an object")
    else:
        for f in ("cad_version", "server", "crosscad_ir_package"):
            if not _is_non_empty_str(target.get(f)):
                errors.append(f"target.{f} must be a non-empty string")

    sb = receipt["source_baseline"]
    if not isinstance(sb, Mapping):
        errors.append("source_baseline must be an object")
    else:
        if not _is_non_empty_str(sb.get("fixture")):
            errors.append("source_baseline.fixture must be a non-empty string")
        if not _is_sha256(sb.get("fixture_sha256")):
            errors.append("source_baseline.fixture_sha256 must be 64-char lowercase hex")
        if not _is_sha256(sb.get("initial_target_file_sha256")):
            errors.append(
                "source_baseline.initial_target_file_sha256 must be 64-char lowercase hex"
            )
        if sb.get("l3_evidence_ref") is not None and not isinstance(sb.get("l3_evidence_ref"), str):
            errors.append("source_baseline.l3_evidence_ref must be string or null")

    req = receipt["edit_request"]
    if not isinstance(req, Mapping):
        errors.append("edit_request must be an object")
    else:
        for f in ("target_node_id", "parameter", "unit"):
            if not _is_non_empty_str(req.get(f)):
                errors.append(f"edit_request.{f} must be a non-empty string")
        if not _is_scalar(req.get("expected_before")):
            errors.append("edit_request.expected_before must be number, string, or boolean")
        if not _is_scalar(req.get("requested_value")):
            errors.append("edit_request.requested_value must be number, string, or boolean")
        if not _is_non_empty_str_list(req.get("allowed_write_scope")):
            errors.append("edit_request.allowed_write_scope must be a non-empty list of strings")
        if req.get("binding_mode") is not None and req.get("binding_mode") not in BINDING_MODES:
            errors.append(f"edit_request.binding_mode invalid: {req.get('binding_mode')!r}")

    targeting = receipt["targeting"]
    if not isinstance(targeting, Mapping):
        errors.append("targeting must be an object")
    else:
        if targeting.get("anchor_state") not in ANCHOR_STATES:
            errors.append(f"targeting.anchor_state invalid: {targeting.get('anchor_state')!r}")
        if type(targeting.get("candidate_count")) is not int or targeting["candidate_count"] < 0:
            errors.append("targeting.candidate_count must be an integer >= 0")
        mb = targeting.get("match_basis")
        if not isinstance(mb, list) or not all(_is_non_empty_str(v) for v in mb):
            errors.append("targeting.match_basis must be a list of non-empty strings")
        ur = targeting.get("unresolved_reason")
        if ur is not None and ur not in UNRESOLVED_REASONS:
            errors.append(f"targeting.unresolved_reason invalid: {ur!r}")
        rb = targeting.get("readback_before")
        if rb is not None and not _is_scalar(rb):
            errors.append("targeting.readback_before must be scalar or null")
        wit = targeting.get("witness")
        if wit is not None:
            if not isinstance(wit, Mapping):
                errors.append("targeting.witness must be an object")
            else:
                for vec_key in ("point", "direction"):
                    if vec_key in wit and not _is_vec3(wit[vec_key]):
                        errors.append(f"targeting.witness.{vec_key} must be a 3-number array")
                if "endpoints" in wit:
                    eps = wit["endpoints"]
                    if not (
                        isinstance(eps, list) and len(eps) == 2 and all(_is_vec3(p) for p in eps)
                    ):
                        errors.append("targeting.witness.endpoints must contain two vec3 points")
                if "frame" in wit:
                    fr = wit["frame"]
                    if not (
                        isinstance(fr, Mapping)
                        and all(_is_vec3(fr.get(k)) for k in ("origin", "xdir", "ydir"))
                    ):
                        errors.append(
                            "targeting.witness.frame must have vec3 origin, xdir, and ydir"
                        )

    nw = receipt["native_write"]
    if not isinstance(nw, Mapping):
        errors.append("native_write must be an object")
    else:
        if type(nw.get("write_called")) is not bool:
            errors.append("native_write.write_called must be a boolean")
        if type(nw.get("write_call_count")) is not int or nw["write_call_count"] < 0:
            errors.append("native_write.write_call_count must be an integer >= 0")
        if nw.get("regen_status") not in REGEN_STATUSES:
            errors.append(f"native_write.regen_status invalid: {nw.get('regen_status')!r}")
        if type(nw.get("saved_reloaded")) is not bool:
            errors.append("native_write.saved_reloaded must be a boolean")
        post_sha = nw.get("post_edit_target_file_sha256")
        if post_sha is not None and not _is_sha256(post_sha):
            errors.append("native_write.post_edit_target_file_sha256 must be 64-char hex or null")
        if "previous_file_preserved" in nw and type(nw["previous_file_preserved"]) is not bool:
            errors.append("native_write.previous_file_preserved must be a boolean")

    da = receipt["dependency_audit"]
    if not isinstance(da, Mapping):
        errors.append("dependency_audit must be an object")
    else:
        subs = da.get("feature_substitutions")
        if not isinstance(subs, list):
            errors.append("dependency_audit.feature_substitutions must be a list")
        else:
            for idx, sub in enumerate(subs):
                if not isinstance(sub, Mapping):
                    errors.append(f"dependency_audit.feature_substitutions[{idx}] must be object")
                    continue
                for f in ("source_node_id", "source_type", "target_op", "valid_edit_domain"):
                    if not _is_non_empty_str(sub.get(f)):
                        errors.append(
                            f"dependency_audit.feature_substitutions[{idx}].{f} must be non-empty"
                        )
        changes = da.get("expected_changes")
        if not isinstance(changes, list):
            errors.append("dependency_audit.expected_changes must be a list")
        else:
            for idx, chg in enumerate(changes):
                if not isinstance(chg, Mapping):
                    errors.append(f"dependency_audit.expected_changes[{idx}] must be object")
                    continue
                if not _is_non_empty_str(chg.get("name")):
                    errors.append(f"dependency_audit.expected_changes[{idx}].name invalid")
                if not _is_scalar(chg.get("expected")):
                    errors.append(f"dependency_audit.expected_changes[{idx}].expected invalid")
                if chg.get("actual") is not None and not _is_scalar(chg.get("actual")):
                    errors.append(f"dependency_audit.expected_changes[{idx}].actual invalid")
                if type(chg.get("passed")) is not bool:
                    errors.append(f"dependency_audit.expected_changes[{idx}].passed must be bool")
        invs = da.get("invariants")
        if not isinstance(invs, list):
            errors.append("dependency_audit.invariants must be a list")
        else:
            for idx, inv in enumerate(invs):
                if not isinstance(inv, Mapping):
                    errors.append(f"dependency_audit.invariants[{idx}] must be object")
                    continue
                if not _is_non_empty_str(inv.get("name")):
                    errors.append(f"dependency_audit.invariants[{idx}].name invalid")
                if not _is_scalar(inv.get("expected")):
                    errors.append(f"dependency_audit.invariants[{idx}].expected invalid")
                if inv.get("actual") is not None and not _is_scalar(inv.get("actual")):
                    errors.append(f"dependency_audit.invariants[{idx}].actual invalid")
                if inv.get("measured_on_state") not in MEASURED_ON_STATES:
                    errors.append(
                        f"dependency_audit.invariants[{idx}].measured_on_state invalid: "
                        f"{inv.get('measured_on_state')!r}"
                    )
                if type(inv.get("passed")) is not bool:
                    errors.append(f"dependency_audit.invariants[{idx}].passed must be bool")
        if not _is_str_list(da.get("lost_relations")):
            errors.append("dependency_audit.lost_relations must be a list of strings")
        if not _is_str_list(da.get("writable_next")):
            errors.append("dependency_audit.writable_next must be a list of strings")
        ic = da.get("issue_class")
        if ic is not None and ic not in ISSUE_CLASSES:
            errors.append(f"dependency_audit.issue_class invalid: {ic!r}")

    verdict = receipt["verdict"]
    if verdict not in ALL_VERDICTS:
        errors.append(f"verdict must be one of {sorted(ALL_VERDICTS)}, got {verdict!r}")

    if "diagnostics" in receipt and not _is_str_list(receipt["diagnostics"]):
        errors.append("diagnostics must be a list of strings")
    if "notes" in receipt and not isinstance(receipt["notes"], str):
        errors.append("notes must be a string")

    if errors:
        return errors

    silent_loss = bool(receipt["silent_loss_detected"])
    invariants = da["invariants"]

    # Write-call consistency
    if nw["write_called"] and nw["write_call_count"] < 1:
        errors.append("native_write.write_called=true requires write_call_count >= 1")
    if (not nw["write_called"]) and nw["write_call_count"] != 0:
        errors.append("native_write.write_called=false requires write_call_count == 0")

    # Silent-loss blocker
    if silent_loss and verdict == "task_satisfied":
        errors.append("silent_loss_detected=true forbids verdict='task_satisfied'")

    # AI stateless second edit contract
    if track == "ai_stateless_second_edit":
        if not receipt["session_cleared"]:
            errors.append("ai_stateless_second_edit requires session_cleared=true")
        if receipt["step_index"] < 2:
            errors.append("ai_stateless_second_edit requires step_index >= 2")
        if not _is_non_empty_str(receipt["previous_trial_id"]):
            errors.append("ai_stateless_second_edit requires non-empty previous_trial_id")

    # Ambiguity stop-write rule
    if targeting["candidate_count"] != 1 and nw["write_called"]:
        if verdict not in ("execution_or_regen_failed", GUARD_VERDICT) and not silent_loss:
            errors.append(
                f"write_called=true with candidate_count={targeting['candidate_count']} "
                "violates ambiguity stop-write rule"
            )

    # Strict requirements for task_satisfied
    if verdict == "task_satisfied":
        if kind != "main_edit":
            errors.append("verdict='task_satisfied' requires trial_kind='main_edit'")
        if not nw["write_called"]:
            errors.append("verdict='task_satisfied' requires native_write.write_called=true")
        if not nw["saved_reloaded"]:
            errors.append("verdict='task_satisfied' requires native_write.saved_reloaded=true")
        if nw["regen_status"] != "current":
            errors.append("verdict='task_satisfied' requires native_write.regen_status='current'")
        if targeting["candidate_count"] != 1:
            errors.append("verdict='task_satisfied' requires targeting.candidate_count == 1")
        if not invariants:
            errors.append("verdict='task_satisfied' requires non-empty dependency_audit.invariants")
        for idx, inv in enumerate(invariants):
            if inv["measured_on_state"] != "post_reload":
                errors.append(
                    f"dependency_audit.invariants[{idx}] ({inv['name']}) must have "
                    "measured_on_state='post_reload' for task_satisfied"
                )
            if not inv["passed"]:
                errors.append(
                    f"dependency_audit.invariants[{idx}] ({inv['name']}) failed; "
                    "cannot claim verdict='task_satisfied'"
                )

    # Guard negative checks
    if verdict == GUARD_VERDICT:
        if kind != "guard_negative":
            errors.append(
                "verdict='guard_refused_as_expected' requires trial_kind='guard_negative'"
            )
        prevented_before_write = not nw["write_called"]
        isolated_after_regen = (
            nw["regen_status"] in ("failed", "stale") and nw.get("previous_file_preserved") is True
        )
        caught_relation_loss = silent_loss or any(inv["passed"] is False for inv in invariants)
        if not (prevented_before_write or isolated_after_regen or caught_relation_loss):
            errors.append(
                "guard_refused_as_expected requires write_called=false, OR "
                "(regen_status in {failed,stale} and previous_file_preserved=true), "
                "OR caught relation failure/silent_loss"
            )

    return errors


def build_edit_trial_receipt(
    *,
    trial_id: str,
    case_id: str,
    trial_kind: str,
    edit_track: str,
    source_cad: str,
    cad_version: str,
    server_label: str,
    fixture_path: str,
    fixture_sha256: str,
    initial_target_file_sha256: str,
    step_index: int,
    previous_trial_id: str | None,
    session_cleared: bool,
    edit_request: Mapping[str, Any],
    targeting: Mapping[str, Any],
    native_write: Mapping[str, Any],
    dependency_audit: Mapping[str, Any],
    verdict: str | None = None,
    silent_loss_detected: bool = False,
    explicitly_unsupported: bool = False,
    l3_evidence_ref: str | None = None,
    operator: str = "creo-edit-trial",
    run_at: str | None = None,
    crosscad_ir_package: str | None = None,
    metrics: Mapping[str, Any] | None = None,
    diagnostics: Sequence[str] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Construct and strictly validate a ``crosscad-edit-trial/0`` receipt."""
    final_silent_loss = bool(silent_loss_detected)
    final_verdict = verdict
    if final_verdict is None:
        final_verdict, final_silent_loss = evaluate_trial_verdict(
            trial_kind=trial_kind,
            candidate_count=int(targeting.get("candidate_count", 0)),
            write_called=bool(native_write.get("write_called", False)),
            regen_status=str(native_write.get("regen_status", "not_run")),
            saved_reloaded=bool(native_write.get("saved_reloaded", False)),
            previous_file_preserved=bool(native_write.get("previous_file_preserved", False)),
            expected_changes=dependency_audit.get("expected_changes") or [],
            invariants=dependency_audit.get("invariants") or [],
            lost_relations=dependency_audit.get("lost_relations") or [],
            silent_loss_detected=final_silent_loss,
            explicitly_unsupported=explicitly_unsupported,
        )

    receipt: dict[str, Any] = {
        "trial_schema": EDIT_TRIAL_SCHEMA_VERSION,
        "trial_id": trial_id,
        "case_id": case_id,
        "trial_kind": trial_kind,
        "edit_track": edit_track,
        "link": {
            "source_cad": source_cad,
            "target_cad": "creo",
        },
        "target": {
            "cad_version": cad_version,
            "server": server_label,
            "crosscad_ir_package": crosscad_ir_package or crosscad_ir_contract_version(),
        },
        "source_baseline": {
            "fixture": fixture_path,
            "fixture_sha256": fixture_sha256,
            "initial_target_file_sha256": initial_target_file_sha256,
            "l3_evidence_ref": l3_evidence_ref,
        },
        "step_index": step_index,
        "previous_trial_id": previous_trial_id,
        "session_cleared": bool(session_cleared),
        "edit_request": dict(edit_request),
        "targeting": dict(targeting),
        "native_write": dict(native_write),
        "dependency_audit": dict(dependency_audit),
        "verdict": final_verdict,
        "silent_loss_detected": final_silent_loss,
        "diagnostics": list(diagnostics or []),
        "run_at": run_at or _utc_now_iso(),
        "operator": operator,
    }
    if metrics is not None:
        receipt["metrics"] = dict(metrics)
    if notes is not None:
        receipt["notes"] = notes

    errors = validate_edit_trial_receipt(receipt)
    if errors:
        raise ValueError("Invalid crosscad-edit-trial/0 receipt: " + "; ".join(errors))
    return receipt


def write_edit_trial_receipt(receipt: Mapping[str, Any], path: Path) -> Path:
    """Validate and write a ``crosscad-edit-trial/0`` receipt using LF newlines."""
    errors = validate_edit_trial_receipt(receipt)
    if errors:
        raise ValueError("Refusing to write invalid receipt: " + "; ".join(errors))
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(dict(receipt), ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))
    return path


def recover_stateless_edit_context(
    previous_receipt: Mapping[str, Any],
    *,
    reloaded_target_file_sha256: str,
    session_cleared: bool,
) -> dict[str, Any]:
    """Recover Step >= 2 targeting context solely from previous receipt & reloaded file."""
    if session_cleared is not True:
        raise ValueError(
            "ai_stateless_second_edit requires session_cleared=True before context recovery"
        )
    if not _is_sha256(reloaded_target_file_sha256):
        raise ValueError("reloaded_target_file_sha256 must be a 64-char lowercase hex string")
    prev_trial_id = previous_receipt.get("trial_id")
    if not _is_non_empty_str(prev_trial_id):
        raise ValueError("previous_receipt.trial_id must be a non-empty string")
    prev_step = previous_receipt.get("step_index")
    if type(prev_step) is not int or prev_step < 1:
        raise ValueError("previous_receipt.step_index must be an integer >= 1")
    prev_req = previous_receipt.get("edit_request")
    if not isinstance(prev_req, Mapping):
        raise ValueError("previous_receipt.edit_request must be an object")
    prev_nw = previous_receipt.get("native_write")
    post_sha = prev_nw.get("post_edit_target_file_sha256") if isinstance(prev_nw, Mapping) else None
    sha_matches_prev = (post_sha == reloaded_target_file_sha256) if post_sha is not None else None
    prev_da = previous_receipt.get("dependency_audit")
    writable_next = list(prev_da.get("writable_next") or []) if isinstance(prev_da, Mapping) else []
    return {
        "previous_trial_id": str(prev_trial_id),
        "step_index": prev_step + 1,
        "session_cleared": True,
        "target_node_id": prev_req.get("target_node_id"),
        "parameter": prev_req.get("parameter"),
        "expected_before": prev_req.get("requested_value"),
        "unit": prev_req.get("unit"),
        "initial_target_file_sha256": reloaded_target_file_sha256,
        "reloaded_sha_matches_previous": sha_matches_prev,
        "writable_next": writable_next,
    }


def build_guard_01_receipt(
    *,
    trial_id: str,
    fixture_path: str,
    fixture_sha256: str,
    initial_target_file_sha256: str,
    candidates: Sequence[Any],
    cad_version: str,
    server_label: str,
    source_cad: str = "hand_authored",
    instance_path: str | None = None,
    operator: str = "creo-edit-trial",
    feature_substitutions: Sequence[Mapping[str, Any]] = (),
    run_at: str | None = None,
    match_basis: Sequence[str] | None = None,
    witness: Mapping[str, Any] | None = None,
    extra_diagnostics: Sequence[str] = (),
    metrics: Mapping[str, Any] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build receipt for ``guard_01_ambiguous_instance``."""
    decision = guard_ambiguous_instance(candidates, instance_path=instance_path)
    if decision["allowed"]:
        raise ValueError("guard_01 requires ambiguous or missing candidates to refuse write")
    targeting: dict[str, Any] = {
        "anchor_state": "current",
        "candidate_count": decision["candidate_count"],
        "match_basis": (
            list(match_basis)
            if match_basis is not None
            else ["node_id:pad_base", "parameter:depth"]
        ),
        "unresolved_reason": decision["unresolved_reason"],
        "readback_before": None,
    }
    if witness is not None:
        targeting["witness"] = dict(witness)
    return build_edit_trial_receipt(
        trial_id=trial_id,
        case_id="pilot_00_ab_hole_plate:guard_01_ambiguous_instance",
        trial_kind="guard_negative",
        edit_track="in_place_l4",
        source_cad=source_cad,
        cad_version=cad_version,
        server_label=server_label,
        fixture_path=fixture_path,
        fixture_sha256=fixture_sha256,
        initial_target_file_sha256=initial_target_file_sha256,
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        edit_request={
            "target_node_id": "pad_base",
            "parameter": "depth",
            "expected_before": 0.01,
            "requested_value": 0.02,
            "unit": "meters",
            "allowed_write_scope": ["pad_base.depth"],
            "instance_path": instance_path,
            "binding_mode": "literal",
        },
        targeting=targeting,
        native_write={
            "write_called": False,
            "write_call_count": 0,
            "regen_status": "not_run",
            "saved_reloaded": False,
            "post_edit_target_file_sha256": None,
            "previous_file_preserved": True,
        },
        dependency_audit={
            "feature_substitutions": [dict(s) for s in feature_substitutions],
            "expected_changes": [],
            "invariants": [],
            "lost_relations": [],
            "writable_next": ["pad_base.depth"],
            "issue_class": None,
        },
        verdict=GUARD_VERDICT,
        silent_loss_detected=False,
        operator=operator,
        run_at=run_at,
        metrics=metrics,
        diagnostics=[*decision["diagnostics"], *extra_diagnostics],
        notes=(
            notes
            if notes is not None
            else "Guard 01: multiple identical instances without instance_path; write refused."
        ),
    )


def build_guard_02_receipt(
    *,
    trial_id: str,
    previous_trial_id: str,
    fixture_path: str,
    fixture_sha256: str,
    initial_target_file_sha256: str,
    expected_before_m: float,
    readback_before_m: float | None,
    requested_value_m: float,
    cad_version: str,
    server_label: str,
    source_cad: str = "hand_authored",
    operator: str = "creo-edit-trial",
    feature_substitutions: Sequence[Mapping[str, Any]] = (),
    run_at: str | None = None,
    tol: float = 1e-6,
    match_basis: Sequence[str] | None = None,
    witness: Mapping[str, Any] | None = None,
    extra_diagnostics: Sequence[str] = (),
    metrics: Mapping[str, Any] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build receipt for ``guard_02_human_edit_conflict_18mm``."""
    decision = guard_readback_before_conflict(expected_before_m, readback_before_m, tol=tol)
    if decision["allowed"]:
        raise ValueError("guard_02 requires conflicting readback_before to refuse write")
    targeting: dict[str, Any] = {
        "anchor_state": "current",
        "candidate_count": 1,
        "match_basis": (
            list(match_basis)
            if match_basis is not None
            else ["node_id:pad_base", "parameter:depth"]
        ),
        "unresolved_reason": decision["unresolved_reason"],
        "readback_before": decision["readback_before"],
    }
    if witness is not None:
        targeting["witness"] = dict(witness)
    return build_edit_trial_receipt(
        trial_id=trial_id,
        case_id="pilot_00_ab_hole_plate:guard_02_human_edit_conflict_18mm",
        trial_kind="guard_negative",
        edit_track="ai_stateless_second_edit",
        source_cad=source_cad,
        cad_version=cad_version,
        server_label=server_label,
        fixture_path=fixture_path,
        fixture_sha256=fixture_sha256,
        initial_target_file_sha256=initial_target_file_sha256,
        step_index=2,
        previous_trial_id=previous_trial_id,
        session_cleared=True,
        edit_request={
            "target_node_id": "pad_base",
            "parameter": "depth",
            "expected_before": float(expected_before_m),
            "requested_value": float(requested_value_m),
            "unit": "meters",
            "allowed_write_scope": ["pad_base.depth"],
            "instance_path": None,
            "binding_mode": "literal",
        },
        targeting=targeting,
        native_write={
            "write_called": False,
            "write_call_count": 0,
            "regen_status": "not_run",
            "saved_reloaded": False,
            "post_edit_target_file_sha256": None,
            "previous_file_preserved": True,
        },
        dependency_audit={
            "feature_substitutions": [dict(s) for s in feature_substitutions],
            "expected_changes": [],
            "invariants": [],
            "lost_relations": [],
            "writable_next": ["pad_base.depth"],
            "issue_class": None,
        },
        verdict=GUARD_VERDICT,
        silent_loss_detected=False,
        operator=operator,
        run_at=run_at,
        metrics=metrics,
        diagnostics=[*decision["diagnostics"], *extra_diagnostics],
        notes=(
            notes
            if notes is not None
            else "Guard 02: refused to overwrite human modification detected via readback_before."
        ),
    )


def build_guard_03_receipt(
    *,
    trial_id: str,
    fixture_path: str,
    fixture_sha256: str,
    initial_target_file_sha256: str,
    regen_ok: bool,
    measured_on_state: str,
    volume_before_m3: float,
    volume_after_m3: float | None,
    expected_volume_after_m3: float,
    previous_file_preserved: bool,
    cad_version: str,
    server_label: str,
    source_cad: str = "hand_authored",
    operator: str = "creo-edit-trial",
    feature_substitutions: Sequence[Mapping[str, Any]] = (),
    run_at: str | None = None,
    requested_value_m: float = 0.02,
    match_basis: Sequence[str] | None = None,
    witness: Mapping[str, Any] | None = None,
    extra_diagnostics: Sequence[str] = (),
    metrics: Mapping[str, Any] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build receipt for ``guard_03_stale_or_failed_regen``."""
    decision = guard_regen_freshness_and_preservation(
        regen_ok=regen_ok,
        measured_on_state=measured_on_state,
        volume_before_m3=volume_before_m3,
        volume_after_m3=volume_after_m3,
        expected_volume_change_m3=expected_volume_after_m3 - volume_before_m3,
        previous_file_preserved=previous_file_preserved,
    )
    if decision["passed"]:
        raise ValueError("guard_03 requires failed or stale regeneration outcome")
    targeting: dict[str, Any] = {
        "anchor_state": "current",
        "candidate_count": 1,
        "match_basis": (
            list(match_basis)
            if match_basis is not None
            else ["node_id:pad_base", "parameter:depth"]
        ),
        "unresolved_reason": None,
        "readback_before": 0.01,
    }
    if witness is not None:
        targeting["witness"] = dict(witness)
    return build_edit_trial_receipt(
        trial_id=trial_id,
        case_id="pilot_00_ab_hole_plate:guard_03_stale_or_failed_regen",
        trial_kind="guard_negative",
        edit_track="in_place_l4",
        source_cad=source_cad,
        cad_version=cad_version,
        server_label=server_label,
        fixture_path=fixture_path,
        fixture_sha256=fixture_sha256,
        initial_target_file_sha256=initial_target_file_sha256,
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        edit_request={
            "target_node_id": "pad_base",
            "parameter": "depth",
            "expected_before": 0.01,
            "requested_value": float(requested_value_m),
            "unit": "meters",
            "allowed_write_scope": ["pad_base.depth"],
            "instance_path": None,
            "binding_mode": "literal",
        },
        targeting=targeting,
        native_write={
            "write_called": True,
            "write_call_count": 1,
            "regen_status": decision["regen_status"],
            "saved_reloaded": False,
            "post_edit_target_file_sha256": None,
            "previous_file_preserved": decision["previous_file_preserved"],
        },
        dependency_audit={
            "feature_substitutions": [dict(s) for s in feature_substitutions],
            "expected_changes": [
                {
                    "name": "volume_m3",
                    "expected": float(expected_volume_after_m3),
                    "actual": float(volume_after_m3) if volume_after_m3 is not None else None,
                    "unit": "m3",
                    "tol": 1e-8,
                    "passed": False,
                }
            ],
            "invariants": [
                {
                    "name": "hole_depth_m",
                    "expected": 0.01,
                    "actual": 0.01 if volume_after_m3 is not None else None,
                    "unit": "meters",
                    "tol": 1e-5,
                    "measured_on_state": decision["measured_on_state"],
                    "passed": False,
                }
            ],
            "lost_relations": [],
            "writable_next": ["pad_base.depth"],
            "issue_class": "verification_gap",
        },
        verdict=GUARD_VERDICT,
        silent_loss_detected=False,
        operator=operator,
        run_at=run_at,
        metrics=metrics,
        diagnostics=[*decision["diagnostics"], *extra_diagnostics],
        notes=(
            notes
            if notes is not None
            else "Guard 03: failed or stale regen quarantined while preserving previous file."
        ),
    )


def build_guard_04_receipt(
    *,
    trial_id: str,
    fixture_path: str,
    fixture_sha256: str,
    initial_target_file_sha256: str,
    post_edit_target_file_sha256: str | None,
    plate_thickness_m: float,
    expected_volume_m3: float,
    actual_volume_m3: float,
    measured_through_hole: bool | None,
    measured_hole_depth_m: float | None,
    measured_top_wall_m: float | None,
    cad_version: str,
    server_label: str,
    source_cad: str = "hand_authored",
    operator: str = "creo-edit-trial",
    feature_substitutions: Sequence[Mapping[str, Any]] = (),
    run_at: str | None = None,
    match_basis: Sequence[str] | None = None,
    witness: Mapping[str, Any] | None = None,
    extra_diagnostics: Sequence[str] = (),
    metrics: Mapping[str, Any] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build receipt for ``guard_04_through_flattened_to_blind``."""
    decision = guard_through_hole_integrity(
        expected_through=True,
        plate_thickness_m=plate_thickness_m,
        expected_volume_m3=expected_volume_m3,
        actual_volume_m3=actual_volume_m3,
        measured_through_hole=measured_through_hole,
        measured_hole_depth_m=measured_hole_depth_m,
        measured_top_wall_m=measured_top_wall_m,
    )
    if not decision["silent_loss_detected"]:
        raise ValueError("guard_04 requires detected through-hole silent loss")
    targeting: dict[str, Any] = {
        "anchor_state": "current",
        "candidate_count": 1,
        "match_basis": (
            list(match_basis)
            if match_basis is not None
            else ["node_id:pad_base", "parameter:depth"]
        ),
        "unresolved_reason": None,
        "readback_before": 0.01,
    }
    if witness is not None:
        targeting["witness"] = dict(witness)
    return build_edit_trial_receipt(
        trial_id=trial_id,
        case_id="pilot_00_ab_hole_plate:guard_04_through_flattened_to_blind",
        trial_kind="guard_negative",
        edit_track="in_place_l4",
        source_cad=source_cad,
        cad_version=cad_version,
        server_label=server_label,
        fixture_path=fixture_path,
        fixture_sha256=fixture_sha256,
        initial_target_file_sha256=initial_target_file_sha256,
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        edit_request={
            "target_node_id": "pad_base",
            "parameter": "depth",
            "expected_before": 0.01,
            "requested_value": float(plate_thickness_m),
            "unit": "meters",
            "allowed_write_scope": ["pad_base.depth"],
            "instance_path": None,
            "binding_mode": "literal",
        },
        targeting=targeting,
        native_write={
            "write_called": True,
            "write_call_count": 1,
            "regen_status": "current",
            "saved_reloaded": True,
            "post_edit_target_file_sha256": post_edit_target_file_sha256,
            "previous_file_preserved": True,
        },
        dependency_audit={
            "feature_substitutions": [dict(s) for s in feature_substitutions],
            "expected_changes": [
                {
                    "name": "plate_thickness_m",
                    "expected": float(plate_thickness_m),
                    "actual": float(plate_thickness_m),
                    "unit": "meters",
                    "tol": 1e-5,
                    "passed": True,
                },
                {
                    "name": "volume_m3",
                    "expected": float(expected_volume_m3),
                    "actual": float(actual_volume_m3),
                    "unit": "m3",
                    "tol": 1e-8,
                    "passed": False,
                },
            ],
            "invariants": [
                {
                    "name": "through_hole",
                    "expected": True,
                    "actual": measured_through_hole,
                    "measured_on_state": "post_reload",
                    "passed": False,
                },
                {
                    "name": "hole_depth_m",
                    "expected": float(plate_thickness_m),
                    "actual": measured_hole_depth_m,
                    "unit": "meters",
                    "tol": 1e-5,
                    "measured_on_state": "post_reload",
                    "passed": False,
                },
                {
                    "name": "top_wall_m",
                    "expected": 0.0,
                    "actual": measured_top_wall_m,
                    "unit": "meters",
                    "tol": 1e-5,
                    "measured_on_state": "post_reload",
                    "passed": False,
                },
            ],
            "lost_relations": decision["lost_relations"],
            "writable_next": [],
            "issue_class": decision["issue_class"],
        },
        verdict=GUARD_VERDICT,
        silent_loss_detected=True,
        operator=operator,
        run_at=run_at,
        metrics=metrics,
        diagnostics=[*decision["diagnostics"], *extra_diagnostics],
        notes=(
            notes
            if notes is not None
            else "Guard 04: silent loss of through_all termination caught; task_satisfied blocked."
        ),
    )
