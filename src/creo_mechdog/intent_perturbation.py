"""FEAT-299 Phase 3: Zero-residue Parameter Perturbation Gate (Perturbation Sandbox).

Tests whether a parametric model genuinely carries its declared design intent
under controlled driving-dimension perturbations (±δ% or explicit trial values):

1. Verifies the source model's ``saved_reloaded`` baseline (``status=="ready"``,
   ``verify_mode!="memory"``, disk ``.prt`` SHA-256 == ``model["part_sha256"]``).
2. Journals the sandbox session with ``model_transaction``.
3. Executes every trial on an isolated temporary clone (never mutating the source
   ``model_id``, ``model.json``, or ``.prt`` file).
4. Classifies each trial into one of 4 verdicts:
   - ``BROKEN_CHILD_FEATURE``
   - ``INVARIANT_VIOLATED``
   - ``SILENT_NOOP``
   - ``PASS``
5. In ``finally``, deletes temporary sandbox artifacts, closes the transaction,
   and re-verifies source ``revision`` + disk ``.prt`` SHA-256 byte-for-byte
   (``rollback_verified=True`` only on exact match).
"""

from __future__ import annotations

import hashlib
import math
import shutil
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from creo_mechdog import (
    bridge,
    generic_bridge,
    intent_card,
    model_registry,
    model_transaction,
)

SCHEMA_VERSION = 1
VERDICTS = ("PASS", "BROKEN_CHILD_FEATURE", "INVARIANT_VIOLATED", "SILENT_NOOP")
_VERDICT_PRIORITY = {
    "BROKEN_CHILD_FEATURE": 3,
    "INVARIANT_VIOLATED": 2,
    "SILENT_NOOP": 1,
    "PASS": 0,
}


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def _file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _find_dimension(
    inspection: dict[str, Any], spec: dict[str, Any]
) -> tuple[int, str | None, float] | None:
    """Resolve a target dimension ``(id, symbol, value)`` from baseline inspection."""
    want_id = spec.get("dimension_id")
    want_sym = spec.get("symbol")
    want_sym_l = (
        want_sym.strip().lower() if isinstance(want_sym, str) and want_sym.strip() else None
    )
    want_owner = spec.get("feature_label") or spec.get("feature_name")
    want_owner_l = (
        want_owner.strip().lower() if isinstance(want_owner, str) and want_owner.strip() else None
    )

    for feat in inspection.get("features") or ():
        if not isinstance(feat, dict):
            continue
        fname = str(feat.get("name") or "").strip().lower()
        if want_owner_l and fname != want_owner_l:
            continue
        for dim in feat.get("dimensions") or ():
            if not isinstance(dim, dict):
                continue
            did = dim.get("id")
            val = _safe_float(dim.get("value"))
            if isinstance(did, bool) or not isinstance(did, int) or val is None:
                continue
            sym = dim.get("symbol")
            sym_l = sym.strip().lower() if isinstance(sym, str) else None
            if want_id is not None and did == want_id:
                return did, sym, val
            if want_sym_l is not None and sym_l == want_sym_l:
                return did, sym, val
    return None


def _trial_values_for(spec: dict[str, Any], baseline_value: float) -> list[float]:
    explicit = spec.get("trial_values")
    if isinstance(explicit, list) and explicit:
        out: list[float] = []
        for item in explicit:
            v = _safe_float(item)
            if v is None:
                raise ValueError(f"Invalid trial_values entry: {item!r}")
            out.append(v)
        return out
    delta_pct = _safe_float(spec.get("delta_pct"))
    if delta_pct is None:
        delta_pct = 5.0
    if delta_pct <= 0:
        raise ValueError("delta_pct must be positive")
    frac = delta_pct / 100.0
    return [round(baseline_value * (1.0 - frac), 6), round(baseline_value * (1.0 + frac), 6)]


def _geometry_changed(
    before: dict[str, Any],
    after: dict[str, Any],
    metric: str,
    tol: float,
) -> bool:
    def _num_diff(key: str) -> bool:
        a = _safe_float(before.get(key))
        b = _safe_float(after.get(key))
        if a is None or b is None:
            return False
        return abs(b - a) > tol

    def _bbox_diff() -> bool:
        ba = before.get("bounding_box_mm")
        bb = after.get("bounding_box_mm")
        if not isinstance(ba, dict) or not isinstance(bb, dict):
            return False
        for k in ("min", "max"):
            va = ba.get(k)
            vb = bb.get(k)
            if isinstance(va, list) and isinstance(vb, list) and len(va) == 3 and len(vb) == 3:
                for i in range(3):
                    fa, fb = _safe_float(va[i]), _safe_float(vb[i])
                    if fa is not None and fb is not None and abs(fb - fa) > tol:
                        return True
        return False

    if metric == "volume_mm3":
        return _num_diff("volume_mm3")
    if metric == "total_surface_area_mm2":
        return _num_diff("total_surface_area_mm2")
    if metric == "bounding_box_mm":
        return _bbox_diff()
    return _num_diff("volume_mm3") or _num_diff("total_surface_area_mm2") or _bbox_diff()


def _has_broken_features(inspection: dict[str, Any]) -> list[int]:
    broken: list[int] = []
    for feat in inspection.get("features") or ():
        if not isinstance(feat, dict):
            continue
        status = feat.get("status")
        incomplete = feat.get("incomplete") is True
        if status == 6 or incomplete:  # 6 = PRO_FEAT_UNREGENERATED
            fid = feat.get("id")
            if isinstance(fid, int) and not isinstance(fid, bool):
                broken.append(fid)
    return broken


def _classify_trial(
    *,
    outcome: dict[str, Any],
    dim_id: int,
    baseline_value: float,
    baseline_inspection: dict[str, Any],
    model_stub: dict[str, Any],
    card: dict[str, Any] | None,
    expected_metric: str,
    noop_tol: float,
) -> dict[str, Any]:
    if not outcome.get("success"):
        return {
            "verdict": "BROKEN_CHILD_FEATURE",
            "reason": outcome.get("message") or "native_regeneration_or_edit_failed",
            "broken_feature_ids": [],
            "disconnected_lump": None,
            "geometry_changed": False,
            "dimension_readback": None,
            "invariant_report": None,
        }
    after_insp = outcome.get("inspection")
    if not isinstance(after_insp, dict):
        return {
            "verdict": "BROKEN_CHILD_FEATURE",
            "reason": "missing_post_trial_inspection",
            "broken_feature_ids": [],
            "disconnected_lump": None,
            "geometry_changed": False,
            "dimension_readback": None,
            "invariant_report": None,
        }
    broken_ids = _has_broken_features(after_insp)
    bc = after_insp.get("body_counts") if isinstance(after_insp.get("body_counts"), dict) else {}
    disconnected = bc.get("disconnected_lump_detected") is True
    if broken_ids or disconnected:
        return {
            "verdict": "BROKEN_CHILD_FEATURE",
            "reason": (
                "disconnected_lump_detected"
                if disconnected
                else f"unregenerated_or_incomplete_features:{broken_ids}"
            ),
            "broken_feature_ids": broken_ids,
            "disconnected_lump": disconnected,
            "geometry_changed": _geometry_changed(
                baseline_inspection, after_insp, expected_metric, noop_tol
            ),
            "dimension_readback": None,
            "invariant_report": None,
        }

    # Check Phase 2A engineering invariants against post-trial snapshot
    inv_report = None
    if isinstance(card, dict) and card.get("invariants"):
        trial_model = {
            **model_stub,
            "revision": outcome.get("revision", model_stub.get("revision")),
            "part_sha256": outcome.get("part_sha256") or model_stub.get("part_sha256"),
            "verify_mode": "final_reload",
        }
        inv_report = intent_card.evaluate_intent_invariants(
            trial_model,
            after_insp,
            intent_card=card,
            extra_evidence=outcome.get("extra_evidence"),
        )
        if inv_report["overall_status"] == "failed":
            failed_ids = [r["id"] for r in inv_report["results"] if r["status"] == "failed"]
            return {
                "verdict": "INVARIANT_VIOLATED",
                "reason": f"invariant_failed:{failed_ids}",
                "broken_feature_ids": [],
                "disconnected_lump": False,
                "geometry_changed": _geometry_changed(
                    baseline_inspection, after_insp, expected_metric, noop_tol
                ),
                "dimension_readback": None,
                "invariant_report": inv_report,
            }

    # Check for silent no-op (dimension unchanged OR geometry unchanged)
    readback = None
    for feat in after_insp.get("features") or ():
        if not isinstance(feat, dict):
            continue
        for dim in feat.get("dimensions") or ():
            if isinstance(dim, dict) and dim.get("id") == dim_id:
                readback = _safe_float(dim.get("value"))
                break
        if readback is not None:
            break
    dim_changed = readback is not None and abs(readback - baseline_value) > noop_tol
    geo_changed = _geometry_changed(baseline_inspection, after_insp, expected_metric, noop_tol)
    if not dim_changed and not geo_changed:
        return {
            "verdict": "SILENT_NOOP",
            "reason": "dimension_and_geometry_unchanged_after_regen",
            "broken_feature_ids": [],
            "disconnected_lump": False,
            "geometry_changed": False,
            "dimension_readback": readback,
            "invariant_report": inv_report,
        }
    return {
        "verdict": "PASS",
        "reason": "regen_ok_geometry_responded_invariants_ok",
        "broken_feature_ids": [],
        "disconnected_lump": False,
        "geometry_changed": geo_changed,
        "dimension_readback": readback,
        "invariant_report": inv_report,
    }


def _wait_terminal_job(job_id: str, timeout_s: float = 120.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        info = bridge.get_job(job_id, detail="poll", limit=50)
        if info.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled"):
            return bridge.get_job(job_id, detail="full", limit=50)
        time.sleep(0.5)
    raise TimeoutError(f"Sandbox job {job_id} timed out after {timeout_s}s")


def _default_live_trial_executor(
    source_model: dict[str, Any],
    source_inspection: dict[str, Any],
    dim_id: int,
    trial_value: float,
    *,
    sandbox_ids: list[str],
    expected_symbol: str | None = None,
) -> dict[str, Any]:
    """Run one perturbation trial on a fresh isolated Creo model (zero source mutation).

    Preferred route: replay the source model's recorded feature plan onto a uniquely
    named disposable part and apply ``set_dimensions`` in the same isolated job so
    Creo never hits a same-name session-origin conflict.
    """
    from creo_mechdog import model_replay

    source_id = str(source_model["model_id"])
    dim_entry: dict[str, Any] = {"id": dim_id, "value": float(trial_value)}
    if expected_symbol:
        dim_entry["expected_symbol"] = expected_symbol

    extracted = model_replay.extract_model_replay_plan(source_id)
    if extracted.get("replayable") and isinstance(extracted.get("operations"), list):
        sb_name = f"f299sb_{uuid.uuid4().hex[:10]}"
        ops = [*extracted["operations"], {"op": "set_dimensions", "values": [dim_entry]}]
        sub = generic_bridge.submit(
            operations=ops,
            model_name=sb_name,
            model_type=str(source_model.get("model_type") or "part"),
            verify_mode="final_reload",
            replace_if_exists=True,
            skip_preview=True,
        )
        sb_id = sub.get("model_id")
        if isinstance(sb_id, str) and sb_id:
            sandbox_ids.append(sb_id)
        job = (
            sub
            if sub.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled")
            else _wait_terminal_job(sub["job_id"])
        )
        if job.get("status") != "succeeded":
            return {
                "success": False,
                "job_id": job.get("job_id"),
                "sandbox_model_id": sb_id,
                "message": job.get("message") or f"sandbox job status={job.get('status')}",
            }
        if not isinstance(sb_id, str) or not sb_id:
            sb_id = str(job.get("model_id") or "")
            if sb_id:
                sandbox_ids.append(sb_id)
        sb_dir = generic_bridge.model_path(sb_id)
        sb_after = model_registry.read_control(sb_dir, model_id=sb_id)
        after_insp = model_registry.inspection_of(sb_after)
        return {
            "success": True,
            "job_id": job.get("job_id"),
            "sandbox_model_id": sb_id,
            "revision": sb_after.get("revision"),
            "part_sha256": sb_after.get("part_sha256"),
            "inspection": after_insp,
        }

    # Non-replayable fallback (e.g. adopted/imported part): clone managed directory.
    sandbox_id = uuid.uuid4().hex
    sandbox_ids.append(sandbox_id)
    src_prt = Path(str(source_model["part_file"]))
    sb_dir = generic_bridge.model_path(sandbox_id)
    sb_out = sb_dir / "output"
    sb_out.mkdir(parents=True, exist_ok=True)
    sb_prt = sb_out / src_prt.name
    shutil.copy2(src_prt, sb_prt)
    sb_sha = _file_sha256(sb_prt)

    sb_model: dict[str, Any] = {
        k: v
        for k, v in source_model.items()
        if k
        not in (
            "inspection",
            "inspection_ref",
            "inspection_summary",
            "aliases",
            "aliases_ref",
            "last_live_inspection",
            "last_live_inspection_ref",
            "pending_job",
            "last_job",
        )
    }
    sb_model.update(
        {
            "model_id": sandbox_id,
            "model_name": source_model.get("model_name"),
            "model_type": source_model.get("model_type") or "part",
            "status": "ready",
            "revision": int(source_model["revision"]),
            "verify_mode": "final_reload",
            "output_directory": str(sb_out),
            "part_file": str(sb_prt),
            "part_sha256": sb_sha,
            "pending_job": None,
            "inspection": source_inspection,
        }
    )
    aliases = model_registry.aliases_of(source_model)
    if aliases:
        sb_model["aliases"] = aliases
    model_registry.write_model(sb_dir, sb_model)

    sub = generic_bridge.submit(
        operations=[{"op": "set_dimensions", "values": [dim_entry]}],
        model_id=sandbox_id,
        expected_revision=int(source_model["revision"]),
        verify_mode="final_reload",
        skip_preview=True,
    )
    job = (
        sub
        if sub.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled")
        else _wait_terminal_job(sub["job_id"])
    )
    if job.get("status") != "succeeded":
        return {
            "success": False,
            "job_id": job.get("job_id"),
            "sandbox_model_id": sandbox_id,
            "message": job.get("message") or f"sandbox job status={job.get('status')}",
        }
    sb_after = model_registry.read_control(sb_dir, model_id=sandbox_id)
    after_insp = model_registry.inspection_of(sb_after)
    return {
        "success": True,
        "job_id": job.get("job_id"),
        "sandbox_model_id": sandbox_id,
        "revision": sb_after.get("revision"),
        "part_sha256": sb_after.get("part_sha256"),
        "inspection": after_insp,
    }


def run_perturbation_gate(
    model_id: str,
    perturbations: list[dict[str, Any]],
    *,
    intent_card_override: dict[str, Any] | None = None,
    trial_executor: Callable[..., dict[str, Any]] | None = None,
    transaction_root: Path | None = None,
) -> dict[str, Any]:
    """Execute zero-residue perturbation checks and emit ``intent_robustness_report``."""
    model_dir = generic_bridge.model_path(model_id)
    source_model = model_registry.read_control(model_dir, model_id=model_id)
    baseline_rev = source_model.get("revision")
    baseline_sha = source_model.get("part_sha256")
    part_file = source_model.get("part_file")
    baseline_insp = model_registry.inspection_of(source_model)

    # Strict Fail-Closed baseline verification
    if (
        source_model.get("status") != "ready"
        or source_model.get("verify_mode") == "memory"
        or not isinstance(baseline_rev, int)
        or isinstance(baseline_rev, bool)
        or not isinstance(baseline_sha, str)
        or not part_file
        or not Path(str(part_file)).is_file()
        or _file_sha256(Path(str(part_file))) != baseline_sha
        or not isinstance(baseline_insp, dict)
    ):
        return {
            "schema_version": SCHEMA_VERSION,
            "model_id": model_id,
            "baseline_revision": baseline_rev,
            "baseline_part_sha256": baseline_sha,
            "rollback_verified": False,
            "overall_status": "unverified_baseline",
            "message": (
                "Perturbation gate requires a ready, saved_reloaded model whose disk .prt "
                "matches model.part_sha256."
            ),
            "parameter_reports": [],
            "trial_reports": [],
        }

    if not perturbations:
        raise ValueError("perturbations must be a non-empty list")

    raw_card = (
        intent_card_override
        if intent_card_override is not None
        else source_model.get("intent_card")
    )
    card = intent_card.validate_intent_card(raw_card) if isinstance(raw_card, dict) else None
    tx = model_transaction.prepare_model_transaction(
        [model_id], {model_id: baseline_rev}, root=transaction_root
    )
    sandbox_ids: list[str] = []
    trial_reports: list[dict[str, Any]] = []
    parameter_reports: list[dict[str, Any]] = []
    tx_error: str | None = None

    try:
        for spec in perturbations:
            resolved = _find_dimension(baseline_insp, spec)
            if resolved is None:
                parameter_reports.append(
                    {
                        "spec": spec,
                        "verdict": "BROKEN_CHILD_FEATURE",
                        "reason": "target_dimension_not_found_in_baseline",
                        "trial_count": 0,
                    }
                )
                continue
            dim_id, dim_sym, base_val = resolved
            trials = _trial_values_for(spec, base_val)
            metric = str(spec.get("expected_metric") or "any")
            noop_tol = _safe_float(spec.get("noop_tol"))
            if noop_tol is None:
                noop_tol = 1e-6

            worst_verdict = "PASS"
            param_trial_verdicts: list[str] = []
            for tval in trials:
                if trial_executor is not None:
                    outcome = trial_executor(
                        source_model,
                        baseline_insp,
                        dim_id,
                        tval,
                        expected_symbol=dim_sym,
                    )
                else:
                    outcome = _default_live_trial_executor(
                        source_model,
                        baseline_insp,
                        dim_id,
                        tval,
                        sandbox_ids=sandbox_ids,
                        expected_symbol=dim_sym,
                    )
                classified = _classify_trial(
                    outcome=outcome,
                    dim_id=dim_id,
                    baseline_value=base_val,
                    baseline_inspection=baseline_insp,
                    model_stub=source_model,
                    card=card,
                    expected_metric=metric,
                    noop_tol=noop_tol,
                )
                trial_reports.append(
                    {
                        "dimension_id": dim_id,
                        "symbol": dim_sym,
                        "baseline_value": base_val,
                        "trial_value": tval,
                        "job_id": outcome.get("job_id"),
                        **classified,
                    }
                )
                v = classified["verdict"]
                param_trial_verdicts.append(v)
                if _VERDICT_PRIORITY[v] > _VERDICT_PRIORITY[worst_verdict]:
                    worst_verdict = v

            parameter_reports.append(
                {
                    "dimension_id": dim_id,
                    "symbol": dim_sym,
                    "baseline_value": base_val,
                    "trial_values": trials,
                    "trial_verdicts": param_trial_verdicts,
                    "verdict": worst_verdict,
                    "trial_count": len(trials),
                }
            )
    except Exception as exc:  # noqa: BLE001 - ensure finally verifies zero residue
        tx_error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        for sb_id in sandbox_ids:
            sb_dir = generic_bridge.model_path(sb_id)
            if sb_dir.exists():
                shutil.rmtree(sb_dir, ignore_errors=True)
        after_model = model_registry.read_control(model_dir, model_id=model_id)
        after_rev = after_model.get("revision")
        after_sha = _file_sha256(Path(str(after_model.get("part_file") or "")))
        rollback_ok = (after_rev == baseline_rev) and (after_sha == baseline_sha)
        model_transaction.finish_model_transaction(
            tx["transaction_id"],
            {
                "models": {
                    model_id: {
                        "saved": False,
                        "verified": rollback_ok,
                        "revision": after_rev,
                    }
                },
                "rollback": {
                    "verified_models": [model_id] if rollback_ok else [],
                    "unproven_models": [] if rollback_ok else [model_id],
                },
                "registry": {"published": False, "error": tx_error},
            },
            root=transaction_root,
        )

    overall = "PASS"
    for pr in parameter_reports:
        v = pr["verdict"]
        if _VERDICT_PRIORITY.get(v, 3) > _VERDICT_PRIORITY.get(overall, 0):
            overall = v

    return {
        "schema_version": SCHEMA_VERSION,
        "transaction_id": tx["transaction_id"],
        "model_id": model_id,
        "baseline_revision": baseline_rev,
        "baseline_part_sha256": baseline_sha,
        "rollback_verified": rollback_ok,
        "sandbox_models_cleaned": len(sandbox_ids),
        "overall_status": overall,
        "parameter_reports": parameter_reports,
        "trial_reports": trial_reports,
    }
