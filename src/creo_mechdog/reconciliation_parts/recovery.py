"""Recovery resume, evidence validation and stall/unknown abandonment.

Moved verbatim out of :mod:`creo_mechdog.reconciliation` (DEV-118)."""

from __future__ import annotations

import json
import time

import creo_mechdog.reconciliation as _facade
from creo_mechdog import bridge, creo_startup, model_registry, panel_session_guard
from creo_mechdog import generic_bridge as general
from creo_mechdog.reconciliation_parts.actions import _actions, _finish, _journal
from creo_mechdog.reconciliation_parts.model import TOKEN_SECONDS, _binding, _directory, _read
from creo_mechdog.reconciliation_parts.state import _panel_guard_state, _snapshot


def resume_committed(job_id: str) -> dict | None:
    """Polling may finish a committed metadata transaction, never native execution."""
    manifest = bridge.read_json(bridge.job_path(job_id) / "job.json")
    if (
        manifest.get("kind") != "reconciliation"
        or manifest.get("status") == "succeeded"
        or not manifest.get("model_id")
        or not manifest.get("idempotency_key")
    ):
        return None
    file = _journal(manifest["model_id"], manifest["idempotency_key"])
    record = _read(file)
    if not record or record.get("state") != "committed":
        return None
    try:
        with bridge.toolkit_lock(
            operation="finish_reconciliation_commit", job_id=job_id, model_id=manifest["model_id"]
        ):
            terminal = _finish(record)
    except bridge.ToolkitBusy:
        return {
            **manifest,
            "commit_pending": True,
            "message": "Durable recovery commit awaits metadata materialization; poll this job",
        }
    except (OSError, ValueError) as error:
        return {
            **manifest,
            "status": "unknown_outcome",
            "commit_pending": True,
            "recovery_required": True,
            "message": str(error),
        }
    bridge.write_json(bridge.job_path(job_id) / "job.json", terminal, durable=True)
    return terminal


def _validate_evidence(
    model_id: str, token: str, revision: int, pending: str | None, action: str
) -> dict:
    if not bridge.JOB_ID.fullmatch(token):
        raise ValueError("Invalid evidence_token")
    record = _read(_directory(model_id) / f"evidence-{token}.json")
    if not record or time.time() - record["created"] > TOKEN_SECONDS:
        raise ValueError("Evidence token is missing or expired; inspect again")
    current = general.model_info(model_id)
    if current.get("recovery_pending") and current.get("recovery_pending") != record["snapshot"][
        "model"
    ].get("recovery_pending"):
        raise bridge.ToolkitBusy(
            holder={
                "job_id": current["recovery_pending"],
                "model_id": model_id,
                "operation": "reconcile_model",
            }
        )
    snapshot = _snapshot(model_id)
    model = snapshot["model"]
    if model["revision"] != revision:
        raise ValueError(
            f"Stale expected_revision: model revision is {model['revision']}, "
            f"expected {revision}; inspect again"
        )
    if model.get("pending_job") != pending:
        raise ValueError(
            "Stale expected_pending_job_id: model pending_job is "
            f"{model.get('pending_job')!r}, expected {pending!r}; inspect again"
        )
    if _binding(snapshot) != _binding(record["snapshot"]):
        raise ValueError("Stale evidence: registry, files, deployment or process identity changed")
    action_state = _actions(snapshot, record["live"])[action]
    if not action_state["available"]:
        raise ValueError(action_state["reason"])
    return record


def _ack_model_after(
    current: dict,
    job_id: str,
    record: dict,
    idempotency_key: str,
    *,
    action: str = "ack_no_mutation",
    prior_job_status: str | None = None,
    outcome_uncertain: bool = False,
) -> dict:
    """Registry-only transition from failed to ready with an audit block."""
    acknowledged_at = bridge.now()
    prior_job = current.get("pending_job") or current.get("last_job")
    baseline = record["snapshot"].get("baseline") or {}
    audit = {
        "recovery_id": job_id,
        "action": action,
        "original_job_id": prior_job,
        "prior_status": current.get("status"),
        "prior_rollback_status": current.get("rollback_status"),
        "evidence_token": record.get("token"),
        "idempotency_key": idempotency_key,
        "checkpoint_identity": baseline.get("identity"),
        "original_plan_completion_confirmed": False,
        "source_identity": None,
        "acknowledged_at": acknowledged_at,
        "resolved_at": acknowledged_at,
    }
    if action == "ack_failure":
        # BUG-110: state plainly what was and was not verified. The acknowledgement
        # accepts the failure; it does not claim the disk or component state.
        audit.update(
            prior_job_status=prior_job_status,
            outcome_uncertain=outcome_uncertain,
            disk_state_verified=False,
            component_ownership_preserved=True,
        )
    return {
        **current,
        "status": "ready",
        "pending_job": None,
        "recovery_pending": None,
        "updated_at": acknowledged_at,
        "reconciliation": audit,
    }


def _retire_panel_guard(model_id: str, record: dict, idempotency_key: str) -> dict:
    """Release the session guard after a human confirmed the panel is closed.

    The evidence names the guard's own job, nonce and profile plus the reconcile
    token that was current when the operator looked, so a later reader can tell which
    guard was retired and on whose word. The model's unknown outcome is untouched.
    """
    guard = panel_session_guard.inspect(bridge.ROOT)
    if not isinstance(guard, dict) or guard.get("status") != "active":
        raise ValueError(
            "No active resident panel guard to retire; nothing was changed. The Toolkit "
            "channel is already usable again."
        )
    if guard.get("model_id") != model_id:
        raise ValueError(
            f"The active panel guard belongs to model {guard.get('model_id')!r}, not {model_id!r}; "
            "confirm the panel on the model whose job opened it"
        )
    guard_state = _panel_guard_state(record["snapshot"]["model"], record["snapshot"].get("owners"))
    try:
        retired = panel_session_guard.retire(
            guard["job_id"],
            reason="a human confirmed the resident panel is closed",
            evidence={
                "ui_closed_confirmed": True,
                "operator_confirmed": True,
                "evidence_token": record.get("token"),
                "idempotency_key": idempotency_key,
                "confirmed_via": "creo_reconcile_model.confirm_panel_closed",
                "guard_nonce": guard.get("nonce"),
                "guard_profile_id": guard.get("profile_id"),
                "guard_model_id": guard.get("model_id"),
                "job_status_at_confirm": guard_state.get("status"),
                "owners_stopped": guard_state.get("owners_stopped"),
            },
            root=bridge.ROOT,
        )
    except panel_session_guard.PanelSessionLocked as exc:
        raise ValueError(str(exc)) from None
    model = record["snapshot"]["model"]
    return {
        "model_id": model_id,
        "action": "confirm_panel_closed",
        "panel_session_guard": {
            "state": "retired",
            "job_id": retired.get("job_id"),
            "profile_id": retired.get("profile_id"),
            "retired_at": retired.get("retired_at"),
        },
        "revision": model.get("revision"),
        "status": model.get("status"),
        "pending_job": model.get("pending_job"),
        "model_unchanged": True,
        "automatic_replay_allowed": False,
        "message": (
            "The panel guard is retired, so Toolkit entries are no longer refused. The model's "
            "own outcome was not touched: its status, revision and pending job are unchanged, so "
            "if it is still unknown_outcome finish it with its own reconciliation action after "
            "checking the geometry."
        ),
    }


def _abandon_stalled_intent(
    model_id: str, record: dict, idempotency_key: str, arguments: dict
) -> dict:
    """BUG-146: close one recovery intent that provably never started.

    Metadata only: it records the intent as failed, releases ``recovery_pending``
    and leaves ``pending_job``, the revision, the saved file and every session
    protection exactly as they were.

    The order is deliberate: the reservation is released before the job record is
    rewritten, so an interrupted call can only leave an orphan job record -- never
    a reservation pointing at a terminal job that would look "unproven" again.
    The idempotency journal is recorded last because this action has no external
    side effect to protect: both writes are re-verifiable from the model record,
    and a replayed key returns the recorded result.
    """
    snapshot = record["snapshot"]
    job_id = snapshot["model"].get("recovery_pending")
    stalled = snapshot.get("stalled_recovery") or {}
    if not job_id or not stalled.get("proven") or stalled.get("job_id") != job_id:
        raise ValueError("No provably stalled recovery intent is reserved; inspect again")
    directory = bridge.job_path(job_id)
    manifest = _read(directory / "job.json") or {}
    if manifest.get("model_id") != model_id:
        raise ValueError("Recovery job evidence is not bound to this model")
    model = general.model_info(model_id)
    if model.get("recovery_pending") != job_id:
        raise ValueError("Recovery reservation changed; inspect again")
    if model.get("revision") != snapshot["model"]["revision"]:
        raise ValueError("Model revision changed after inspection; inspect again")
    finished = bridge.now()
    journal = _journal(model_id, idempotency_key)
    released = {**model, "recovery_pending": None, "updated_at": finished}
    model_registry.write_model(general.model_path(model_id), released)
    terminal = {
        **manifest,
        "status": "failed",
        "stage": "intent_abandoned",
        "reason": "recovery_intent_never_started",
        "failure_phase": "before_native",
        "finished_at": finished,
        "recovery_pending_released": True,
        "abandoned_intent": stalled,
        "message": (
            "Recovery intent abandoned: it recorded no started worker and no native file, "
            f"its stage was {stalled.get('stage') or 'pre-worker'}, and every recorded process "
            f"identity is gone ({stalled.get('basis')}). The model, its saved file, revision, "
            "pending job and session protection were not touched"
        ),
    }
    bridge.write_json(directory / "job.json", terminal, durable=True)
    result = {
        "model_id": model_id,
        "action": "abandon_stalled_recovery",
        "job_id": job_id,
        "status": "failed",
        "stage": "intent_abandoned",
        "revision": released.get("revision"),
        "pending_job": released.get("pending_job"),
        "recovery_pending": None,
        "model_unchanged": True,
        "recovery_pending_released": True,
        "original_plan_replayed": False,
        "stalled_intent": stalled,
        "message": (
            "The stalled recovery intent is closed and recovery_pending is released. The "
            "original pending job and revision are unchanged, so the model still needs its own "
            "reconciliation action after inspecting the geometry"
        ),
    }
    bridge.write_json(
        journal,
        {
            "state": "committed",
            "action": "abandon_stalled_recovery",
            "model_id": model_id,
            "job_id": job_id,
            "arguments": arguments,
            "evidence": record,
            "model_after": released,
            "job_after": result,
            "created_at": finished,
        },
        durable=True,
    )
    return result


def _abandon_unknown_recovery(
    model_id: str, record: dict, idempotency_key: str, arguments: dict
) -> dict:
    """BUG-166: release recovery_pending after a terminal failed/unknown recovery job.

    Metadata-only operator exit when a previous recovery job itself reached a
    terminal unknown_outcome/failed/aborted/cancelled status (e.g. timeout or
    session restart) while all recorded owners are proven stopped. Clears
    ``recovery_pending`` and returns the model to ``ready`` when ``pending_job``
    is null, never advancing revision or touching files, and records explicit
    ``disk_state_verified=false`` and ``session_state_verified=false`` in the
    reconciliation audit block.
    """
    snapshot = record["snapshot"]
    job_id = snapshot["model"].get("recovery_pending")
    if not job_id:
        raise ValueError("No recovery_pending reservation is held on this model; inspect again")
    rec_status = _facade._job_status(job_id)
    if rec_status not in ("failed", "unknown_outcome", "aborted", "cancelled"):
        raise ValueError(
            f"Recovery job {job_id} has status {rec_status!r}; cannot abandon until terminal"
        )
    baseline = snapshot.get("baseline") or {}
    has_saved_file = bool(snapshot["model"].get("part_file"))
    if has_saved_file and baseline.get("verified") is not True:
        raise ValueError("Baseline file hash is not verified; inspect the file before releasing")
    model = general.model_info(model_id)
    if model.get("recovery_pending") != job_id:
        raise ValueError("Recovery reservation changed; inspect again")
    if model.get("revision") != snapshot["model"]["revision"]:
        raise ValueError("Model revision changed after inspection; inspect again")
    finished = bridge.now()
    journal = _journal(model_id, idempotency_key)
    prior_status = model.get("status")
    next_status = (
        "ready"
        if model.get("pending_job") is None and prior_status in ("unknown_outcome", "ready")
        else prior_status
    )
    audit = {
        "action": "abandon_unknown_recovery",
        "abandoned_recovery_job_id": job_id,
        "prior_recovery_job_status": rec_status,
        "prior_model_status": prior_status,
        "baseline_hash_verified": baseline.get("verified") if has_saved_file else None,
        "disk_state_verified": False,
        "session_state_verified": False,
        "idempotency_key": idempotency_key,
        "at": finished,
    }
    released = {
        **model,
        "status": next_status,
        "recovery_pending": None,
        "reconciliation": audit,
        "updated_at": finished,
    }
    model_registry.write_model(general.model_path(model_id), released)
    result = {
        "model_id": model_id,
        "action": "abandon_unknown_recovery",
        "job_id": job_id,
        "abandoned_recovery_job_id": job_id,
        "prior_recovery_job_status": rec_status,
        "status": next_status,
        "stage": "unknown_recovery_abandoned",
        "revision": released.get("revision"),
        "pending_job": released.get("pending_job"),
        "recovery_pending": None,
        "recovery_pending_released": True,
        "baseline_hash_verified": audit["baseline_hash_verified"],
        "disk_state_verified": False,
        "session_state_verified": False,
        "original_plan_replayed": False,
        "reconciliation": audit,
        "message": (
            "Released recovery_pending from terminal recovery job without advancing revision or "
            "modifying saved files (disk_state_verified=false, session_state_verified=false). "
            "Verify the model in Creo or run creo_refresh_model before making further edits."
        ),
    }
    bridge.write_json(
        journal,
        {
            "state": "committed",
            "action": "abandon_unknown_recovery",
            "model_id": model_id,
            "job_id": job_id,
            "arguments": arguments,
            "evidence": record,
            "model_after": released,
            "job_after": result,
            "created_at": finished,
        },
        durable=True,
    )
    return result


class RecoverySessionAbsent(ValueError):
    def __init__(self, model_id: str, action: str):
        self.payload = {
            "status": "rejected",
            "reason": "no_creo_session",
            "failure_phase": "before_native",
            "worker_started": False,
            "model_id": model_id,
            "action": action,
            "message": "No Creo process is running in this Windows session. "
            "Call creo_startup_status(retry=true), then inspect the model again.",
        }
        super().__init__(json.dumps(self.payload, ensure_ascii=False))


def _check_recovery_session(model_id: str, action: str) -> None:
    # An explicit session may be reachable beyond this process inventory.
    try:
        settings = creo_startup.Settings.load()
        if settings.selected:
            return
        observed = creo_startup.inventory(settings)
    except (ValueError, OSError, RuntimeError):
        return
    if observed.get("uncertain") is False and observed.get("processes") == []:
        raise RecoverySessionAbsent(model_id, action)
