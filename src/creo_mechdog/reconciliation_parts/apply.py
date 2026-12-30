"""Recovery apply/run/reconcile entry points and failure recording.

Moved verbatim out of :mod:`creo_mechdog.reconciliation` (DEV-118)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import creo_mechdog.reconciliation as _facade
from creo_mechdog import bridge, inspection_refs, model_registry
from creo_mechdog import generic_bridge as general
from creo_mechdog.reconciliation_parts.actions import _finish, _journal, _native_request, inspect
from creo_mechdog.reconciliation_parts.model import (
    ACTIONS,
    SNAPSHOT_SECONDS,
    TERMINAL_FAILURE_STATUSES,
    RecoveryRefused,
    _read,
    digest,
    identity,
    owned_file,
    recovery_phase_seconds,
)
from creo_mechdog.reconciliation_parts.recovery import (
    _abandon_stalled_intent,
    _abandon_unknown_recovery,
    _ack_model_after,
    _retire_panel_guard,
    _validate_evidence,
    resume_committed,
)
from creo_mechdog.reconciliation_parts.state import _cached_boot_reader


def apply(
    model_id: str,
    action: str,
    expected_revision: int,
    expected_pending_job_id: str | None,
    evidence_token: str,
    idempotency_key: str,
    confirm_zero_mutation: bool = False,
    confirm_failure_ack: bool = False,
    confirm_panel_closed: bool = False,
    confirm_stalled_recovery: bool = False,
    confirm_unknown_recovery: bool = False,
    budget_seconds: int | None = None,
    verify_mode: str | None = None,
) -> dict:
    if (
        action not in ACTIONS
        or isinstance(expected_revision, bool)
        or not isinstance(expected_revision, int)
        or expected_revision < 0
    ):
        raise ValueError("Valid action and nonnegative expected_revision are required")
    if action == "ack_no_mutation" and confirm_zero_mutation is not True:
        raise ValueError(
            "ack_no_mutation records that the failed job changed nothing; inspect the failed "
            "job and the checkpoint, then pass confirm_zero_mutation=true to acknowledge"
        )
    if action == "ack_failure" and confirm_failure_ack is not True:
        raise ValueError(
            "ack_failure records that the failed job is accepted as failed and makes the model "
            "ready again without touching its revision, files or components; inspect the failed "
            "job and the model in Creo, then pass confirm_failure_ack=true to acknowledge"
        )
    if action == "confirm_panel_closed" and confirm_panel_closed is not True:
        raise ValueError(
            "confirm_panel_closed releases the session-wide protection that a resident panel may "
            "still hold, which refuses every native job for every model until it is released. "
            "Check in Creo that no panel or dialog from this job is open (and that the old Creo "
            "session ended if you closed Creo), then pass confirm_panel_closed=true. It never "
            "changes the model's status, revision or pending job."
        )
    if action == "abandon_stalled_recovery" and confirm_stalled_recovery is not True:
        raise ValueError(
            "abandon_stalled_recovery closes one recovery intent that provably never started a "
            "runner or worker (no runner identity, worker_started=false, no native file, launcher "
            "process gone). Inspect the job and pass confirm_stalled_recovery=true to record it as "
            "failed and release recovery_pending; the model's pending job, revision, saved file and "
            "session protection are not touched."
        )
    if action == "abandon_unknown_recovery" and confirm_unknown_recovery is not True:
        raise ValueError(
            "abandon_unknown_recovery releases a recovery_pending reservation held by a terminal "
            "failed/unknown_outcome recovery job once all recorded owners are proven stopped. "
            "Inspect the baseline file and pass confirm_unknown_recovery=true; revision and files "
            "are not changed and disk_state_verified=false is recorded."
        )
    if verify_mode is not None:
        if verify_mode not in ("identity", "full"):
            raise ValueError("verify_mode must be 'identity' or 'full'")
        if action != "restore_baseline":
            raise ValueError("verify_mode is only valid with action='restore_baseline'")
    if budget_seconds is not None:
        # Validate budget bounds up front before touching locks or journals.
        recovery_phase_seconds(None, budget_seconds)
    if expected_pending_job_id is not None and (
        not isinstance(expected_pending_job_id, str)
        or not bridge.JOB_ID.fullmatch(expected_pending_job_id)
    ):
        # An empty or malformed value is a request defect, never model staleness.
        raise ValueError(
            "expected_pending_job_id must be the pending job id returned by inspect, "
            f"or null when inspect returned pending_job=null; received {expected_pending_job_id!r}"
        )
    if not isinstance(idempotency_key, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{8,80}", idempotency_key
    ):
        raise ValueError(
            "idempotency_key must contain 8–80 letters, digits, underscores or hyphens"
        )
    requested_action = action
    arguments = {
        "model_id": model_id,
        "action": requested_action,
        "expected_revision": expected_revision,
        "expected_pending_job_id": expected_pending_job_id,
        "evidence_token": evidence_token,
    }
    if action == "ack_no_mutation":
        # Recorded so a replay with the flag omitted is recognized as the same
        # acknowledged request instead of starting a second transaction.
        arguments["confirm_zero_mutation"] = True
    if action == "ack_failure":
        arguments["confirm_failure_ack"] = True
    if action == "confirm_panel_closed":
        arguments["confirm_panel_closed"] = True
    if action == "abandon_stalled_recovery":
        arguments["confirm_stalled_recovery"] = True
    if action == "abandon_unknown_recovery":
        arguments["confirm_unknown_recovery"] = True
    if budget_seconds is not None:
        arguments["budget_seconds"] = budget_seconds
    if verify_mode is not None:
        arguments["verify_mode"] = verify_mode
    file = _journal(model_id, idempotency_key)
    # A duplicate query does not contend for Toolkit or repeat native work.
    existing = _read(file)
    if existing:
        if existing["arguments"] != arguments:
            raise ValueError("Idempotency key already belongs to another recovery request")
        if existing.get("state") == "committed" and action in (
            "abandon_stalled_recovery",
            "abandon_unknown_recovery",
        ):
            # A metadata-only acknowledgement records its own result; there is no
            # native commit to resume and no job to poll.
            return existing["job_after"]
        resume_committed(existing["job_id"])
        return bridge.get_job(existing["job_id"], "compact")
    if action == "confirm_panel_closed":
        # BUG-120/D4.4: metadata only, and deliberately outside the Toolkit lock —
        # the guard this action retires is exactly what refuses that lock. Nothing
        # about the model's status, revision or pending job changes here.
        record = _validate_evidence(
            model_id, evidence_token, expected_revision, expected_pending_job_id, action
        )
        return _retire_panel_guard(model_id, record, idempotency_key)
    if action == "abandon_stalled_recovery":
        # Metadata only: no worker, no Toolkit call and no channel admission, so
        # a stalled intent can be closed even while Creo itself is unusable.
        record = _validate_evidence(
            model_id, evidence_token, expected_revision, expected_pending_job_id, action
        )
        return _abandon_stalled_intent(model_id, record, idempotency_key, arguments)
    if action == "abandon_unknown_recovery":
        # BUG-166: metadata only, no worker or Toolkit call, so an operator can
        # release a dead recovery_pending reservation even after a Creo restart.
        record = _validate_evidence(
            model_id, evidence_token, expected_revision, expected_pending_job_id, action
        )
        return _abandon_unknown_recovery(model_id, record, idempotency_key, arguments)
    launch_error = None
    try:
        with bridge.toolkit_lock(operation="submit_reconciliation", model_id=model_id):
            # Check again under the one cross-process admission lock.
            if file.exists():
                raise bridge.ToolkitBusy(
                    "Recovery request was concurrently accepted; poll its recovery job"
                )
            holder = bridge.admission_holder()
            if holder:
                raise bridge.ToolkitBusy(holder=holder)
            record = _validate_evidence(
                model_id, evidence_token, expected_revision, expected_pending_job_id, action
            )
            if action == "discard_new":
                # FEAT-134: the native erase path is exactly abandon_new; keep the
                # requested alias in the journal/manifest for traceability while
                # the executor receives the established action.
                action = "abandon_new"
            if action in ("restore_baseline", "accept_live"):
                _facade._check_recovery_session(model_id, action)
            model = record["snapshot"]["model"]
            job_id = uuid.uuid4().hex
            directory = bridge.job_path(job_id)
            (directory / "output").mkdir(parents=True)
            choice = {"action": action}
            # BUG-166: bind session_fingerprint only when accepting live
            # in-memory state (accept_live) or when fresh live preflight
            # evidence was just captured in the current session. Disk-backed
            # restore_baseline / accept_saved and uncommitted abandon_new must
            # remain executable after a Creo restart; native still verifies
            # owned origin, file SHA256 and geometry before mutating anything.
            session = (record.get("live") or {}).get("session_fingerprint")
            if not session and action == "accept_live":
                session = next(
                    (
                        owner["worker"].get("recorded", {}).get("session_fingerprint")
                        for owner in record["snapshot"]["owners"]
                        if owner["worker"].get("recorded", {}).get("session_fingerprint")
                    ),
                    None,
                )
            if session:
                choice["session_fingerprint"] = session
            if action == "restore_baseline":
                choice.update(source_file=model["part_file"])
                choice.update(inspection_refs.request_field(model, "source_inspection"))
                # BUG-157/BUG-166: default to fast identity mode (name/type/
                # units/feature count/volume); callers may opt into full mode.
                choice["verify_mode"] = verify_mode or "identity"
            elif action == "accept_saved":
                candidate = record["snapshot"]["candidate"]
                choice.update(source_file=candidate["identity"]["path"])
                choice.update(inspection_refs.request_field(candidate, "source_inspection"))
                # The accepted candidate's aliases may be a controlled reference
                # (split job result) or a legacy inline payload; exactly one
                # form travels to the executor (BUG-077).
                model = {**model}
                model.pop("aliases", None)
                model.pop("aliases_ref", None)
                if candidate.get("aliases_ref"):
                    model["aliases_ref"] = candidate["aliases_ref"]
                elif candidate.get("aliases"):
                    model["aliases"] = candidate["aliases"]
            elif action == "accept_live":
                choice.update(inspection_refs.request_field(record["live"], "live_inspection"))
            manifest = {
                "job_id": job_id,
                "recovery_id": job_id,
                "kind": "reconciliation",
                "model_id": model_id,
                "status": "queued",
                "action": action,
                "idempotency_key": idempotency_key,
                "created_at": bridge.now(),
                "stage": "intent_persisted",
                "worker_started": False,
                # BUG-146: the runner writes runner_identity as its first durable
                # action. If it never does, this launcher identity is what proves
                # the intent cannot still be executing (PID + creation time).
                "launched_by": _facade.process_identity(os.getpid()),
                "revision": model["revision"],
                "message": "Recovery accepted; poll this job_id; original plan will not be replayed",
            }
            if requested_action != action:
                manifest["requested_action"] = requested_action
            if action in ("ack_no_mutation", "ack_failure"):
                # Metadata transaction only: no worker, no Toolkit, no file
                # write. The journal commit is durable before the registry is
                # updated so polling can finish an interrupted acknowledgement.
                current = general.model_info(model_id)
                expected_statuses = (
                    ("failed",) if action == "ack_no_mutation" else TERMINAL_FAILURE_STATUSES
                )
                if (
                    current.get("revision") != model["revision"]
                    or current.get("status") not in expected_statuses
                ):
                    raise ValueError("Model changed while acknowledging the failure; inspect again")
                prior_job_id = current.get("pending_job") or current.get("last_job")
                prior_job_status = None
                if prior_job_id:
                    try:
                        prior_job_status = bridge.get_job(prior_job_id, "compact").get("status")
                    except (OSError, ValueError):
                        prior_job_status = None
                if action == "ack_failure" and prior_job_status not in TERMINAL_FAILURE_STATUSES:
                    raise ValueError(
                        "Last job is not a terminal failure; inspect the model before acknowledging"
                    )
                after = _ack_model_after(
                    current,
                    job_id,
                    record,
                    idempotency_key,
                    action=action,
                    prior_job_status=prior_job_status,
                    outcome_uncertain=prior_job_status == "unknown_outcome",
                )
                acknowledged_at = after["reconciliation"]["resolved_at"]
                manifest.update(
                    status="succeeded",
                    stage=(
                        "metadata_acknowledged"
                        if action == "ack_no_mutation"
                        else "failure_acknowledged"
                    ),
                    revision=after["revision"],
                    finished_at=acknowledged_at,
                    message=(
                        "Zero-mutation acknowledgement recorded; no worker started and no model "
                        "file was touched"
                        if action == "ack_no_mutation"
                        else "Failure acknowledgement recorded; no worker started, and the "
                        "revision, model file and component bindings were left untouched"
                    ),
                    recovery={
                        "prior_status": current.get("status"),
                        "prior_job_id": prior_job_id,
                        "prior_job_status": prior_job_status,
                        "evidence_token": evidence_token,
                        "acknowledged_at": acknowledged_at,
                    },
                )
                intent = {
                    "state": "committed",
                    "kind": action,
                    "model_id": model_id,
                    "job_id": job_id,
                    "arguments": arguments,
                    "evidence": record,
                    "model_after": after,
                    "job_after": manifest,
                    "created_at": acknowledged_at,
                }
                bridge.write_json(
                    directory / "job.json",
                    {**manifest, "status": "running", "stage": "metadata_acknowledging"},
                    durable=True,
                )
                bridge.write_json(file, intent, durable=True)
                model_registry.write_model(general.model_path(model_id), after)
                bridge.write_json(directory / "job.json", manifest, durable=True)
                return manifest
            request = _native_request(model, choice, budget_seconds=budget_seconds)
            intent = {
                "state": "intent",
                "model_id": model_id,
                "job_id": job_id,
                "arguments": arguments,
                "evidence": record,
                "created_at": bridge.now(),
            }
            bridge.write_json(directory / "request.json", request, durable=True)
            bridge.write_json(directory / "job.json", manifest, durable=True)
            bridge.write_json(file, intent, durable=True)
            reserved = general.model_info(model_id)
            reserved["recovery_pending"] = job_id  # Original pending_job remains unchanged.
            model_registry.write_model(general.model_path(model_id), reserved)
            try:
                with (directory / "runner.log").open("ab") as log:
                    process, detached_from_job = bridge.spawn_detached_runner(
                        [sys.executable, str(bridge.ROOT / "bridge.py"), "run-job", job_id],
                        cwd=bridge.ROOT,
                        log_file=log,
                        popen=subprocess.Popen,
                    )
                manifest["runner_detached_from_job"] = detached_from_job
                if process is not None and isinstance(getattr(process, "pid", None), int):
                    manifest["runner_pid"] = process.pid
                bridge.write_json(directory / "job.json", manifest, durable=True)
            except Exception as error:
                _record_failure(
                    job_id,
                    manifest,
                    file,
                    RecoveryRefused("runner_start_failed", str(error)),
                    locked=True,
                )
                launch_error = error
            if launch_error is None:
                bridge.write_channel_claim(
                    job_id,
                    model_id=model_id,
                    operation="reconcile_model",
                    # BUG-215: the desktop-detached runner path returns no Popen handle.
                    runner_pid=getattr(process, "pid", None),
                )
                return manifest
    except Exception as error:
        if launch_error is None:
            raise
        manifest["channel_finalization_error"] = str(error)
    bridge.write_json(directory / "job.json", manifest, durable=True)
    raise launch_error


def run(job_id: str, manifest: dict) -> None:
    directory = bridge.job_path(job_id)
    file = _journal(manifest["model_id"], manifest["idempotency_key"])
    failure_recorded = False
    try:
        with bridge.toolkit_lock(
            wait_seconds=_facade.RUNNER_CHANNEL_WAIT_SECONDS,
            operation="reconcile_model",
            job_id=job_id,
            model_id=manifest["model_id"],
        ):
            try:
                intent = bridge.read_json(file)
                manifest = _run_locked(job_id, manifest, intent, file)
            except Exception as error:
                if not _record_failure(job_id, manifest, file, error, locked=True):
                    return
                failure_recorded = True
    except Exception as error:
        if failure_recorded:
            manifest["channel_finalization_error"] = str(error)
        elif not _record_failure(job_id, manifest, file, error, locked=False):
            return
    bridge.write_json(directory / "job.json", manifest, durable=True)


def _run_locked(job_id: str, manifest: dict, intent: dict, file: Path) -> dict:
    if intent["state"] == "committed":
        return _finish(intent)
    directory = bridge.job_path(job_id)
    # Revalidate every byte after admission, ignoring only our reservation.
    old = intent["evidence"]["snapshot"]
    bridge.build_native()
    current_model = general.model_info(manifest["model_id"])
    if current_model.get("recovery_pending") != job_id:
        raise RecoveryRefused(
            "reservation_changed", "Recovery reservation no longer belongs to this intent"
        )
    # Reconstruct using original job set, not this active runner.
    _facade._check_execution(intent, current_model)
    result = _facade._native(directory, manifest)
    _facade._check_execution(intent, current_model)
    request = bridge.read_json(directory / "request.json")
    after = {**current_model}
    action = manifest["action"]
    source = None
    if action != "abandon_new":
        if not result.get("saved_file_reloaded_and_verified"):
            raise ValueError("Recovery did not verify a saved/reloaded native model")
        source = identity(owned_file(after, result["part_file"]))
        result["sha256"] = source["sha256"]
        if action == "restore_baseline" and source != old["baseline"]["identity"]:
            raise ValueError("Baseline file changed during recovery")
        after.update(
            status="ready",
            part_file=result["part_file"],
            part_sha256=source["sha256"],
            updated_at=bridge.now(),
        )
        # Registry keeps the summary plus the controlled reference; the aliases
        # arrive inline or as a reference and either form persists through
        # model_registry.write_model (BUG-076/077). BUG-157: identity recovery
        # never claims a full inspection, so the recorded baseline
        # inspection/aliases are preserved instead of being cleared.
        if result.get("verification") != "identity":
            after.pop("aliases", None)
            after.pop("aliases_ref", None)
            for key in ("aliases", "aliases_ref"):
                if key in result:
                    after[key] = result[key]
        after.update(
            {
                key: result[key]
                for key in ("inspection_ref", "inspection_summary", "inspection")
                if key in result
            }
        )
        if action != "restore_baseline":
            after["revision"] += 1
        if result.get("verification") != "identity":
            from creo_mechdog import quilt_aliases

            quilt_aliases.reconcile_model_quilt_aliases(after)
    else:
        after.update(status="abandoned", abandoned_at=bridge.now())
    after.update(
        pending_job=None,
        recovery_pending=None,
        reconciliation={
            "recovery_id": job_id,
            "action": action,
            "original_job_id": current_model.get("pending_job") or current_model.get("last_job"),
            "original_plan_completion_confirmed": False,
            "source_identity": source,
            "resolved_at": bridge.now(),
        },
    )
    manifest.update(
        status="succeeded",
        stage="reconciliation_committed",
        result=result,
        revision=after["revision"],
        finished_at=bridge.now(),
        message="Explicit recovery committed; original job history preserved",
    )
    # Recovery displayed or erased a model; keep the session record accurate
    # (FEAT-043). Informational only, never a condition of the commit.
    try:
        from creo_mechdog.session_models import record_session_change

        if action == "abandon_new":
            record_session_change(
                "creo_reconcile_model",
                f"abandon_new erased unproven copy {manifest.get('model_id')}",
                {"action": action, "model_id": manifest.get("model_id")},
            )
        else:
            record_session_change(
                "creo_reconcile_model",
                f"{action} displayed {manifest.get('model_id')}",
                {"action": action, "model_id": manifest.get("model_id")},
            )
    except (OSError, ValueError):
        pass
    intent.update(
        state="verified",
        model_after=after,
        job_after=manifest,
        result_identity=identity(directory / "native_result.json"),
        request=request,
    )
    bridge.write_json(file, intent, durable=True)
    intent["state"] = "committed"  # Durable decision precedes materialization.
    bridge.write_json(file, intent, durable=True)
    _finish(intent)
    return manifest


def _record_failure(
    job_id: str, manifest: dict, file: Path, error: Exception, *, locked: bool
) -> bool:
    # A committed decision is recoverable by polling; do not replace it with
    # a contradictory failure or release protection before materialization.
    persisted = _read(file) or {}
    if persisted.get("state") == "committed":
        return False
    started = bool(manifest.get("worker_started"))
    refused = isinstance(error, RecoveryRefused) and not started
    manifest.update(
        status="unknown_outcome" if started else "failed",
        stage="reconciliation_refused" if refused else "reconciliation_unconfirmed",
        reason=error.reason
        if isinstance(error, RecoveryRefused)
        else "native_outcome_unconfirmed"
        if started
        else "recovery_execution_failed",
        failure_phase="native_worker_started"
        if started
        else "before_native"
        if locked
        else "channel_admission",
        message=str(error),
        recovery_required=True,
        recovery_pending_released=False,
        finished_at=bridge.now(),
    )
    if started:
        manifest["message"] += (
            "; native worker dispatch began and may have started; "
            "recovery action outcome is not confirmed; protection retained"
        )
    elif locked:
        try:
            model = general.model_info(manifest["model_id"])
            if model.get("recovery_pending") == job_id:
                model["recovery_pending"] = None
                model_registry.write_model(general.model_path(manifest["model_id"]), model)
                manifest["recovery_pending_released"] = True
        except (OSError, ValueError) as cleanup_error:
            # The failed attempt never authorizes clearing another reservation,
            # and a failed cleanup must remain visible for operator inspection.
            manifest["recovery_pending_cleanup_error"] = str(cleanup_error)
    if isinstance(error, bridge.ToolkitBusy):
        manifest["busy"] = error.payload
    return True


def _check_execution(intent: dict, current: dict) -> None:
    """Re-read original evidence under the channel lock before any native work."""
    original = intent["evidence"]["snapshot"]
    normalized = {**current}
    normalized.pop("recovery_pending", None)
    expected = {**original["model"]}
    expected.pop("recovery_pending", None)
    # Compare control semantics, not storage form: a record whose inline
    # details were split into sidecars is the same record (BUG-077).
    if model_registry.semantic_view(normalized) != model_registry.semantic_view(expected):
        raise RecoveryRefused("model_changed", "Model changed after recovery admission")
    if _facade._deployment(time.monotonic() + SNAPSHOT_SECONDS) != original["deployment"]:
        raise RecoveryRefused(
            "deployment_changed", "Deployment changed after recovery admission; inspect again"
        )
    if (
        digest({key: bridge.config().get(key) for key in ("creo_root", "creo_session_id")})
        != original["runtime_selection"]
    ):
        raise RecoveryRefused(
            "session_selection_changed", "Creo session selection changed after recovery admission"
        )
    for file in original["files"]:
        if identity(Path(file["path"])) != file:
            raise RecoveryRefused(
                "job_evidence_changed", "Original job evidence changed after admission"
            )
    verified_boot = _cached_boot_reader()
    for owner in original["owners"]:
        observed = _facade._owners(owner["job_id"], verified_boot)
        if not observed["stopped"]:
            raise RecoveryRefused(
                "original_worker_unconfirmed",
                "Original worker is active or cannot be proven stopped",
            )
        if observed.get("stop_evidence") != owner.get("stop_evidence"):
            raise RecoveryRefused(
                "job_evidence_changed", "Original owner reboot evidence changed after admission"
            )
    for source in (original.get("baseline"), original.get("candidate")):
        if (
            source
            and source.get("identity")
            and identity(Path(source["identity"]["path"])) != source["identity"]
        ):
            raise RecoveryRefused(
                "source_changed", "Selected source changed after recovery admission"
            )


def reconcile(
    model_id: str,
    mode: str = "inspect",
    live: bool = False,
    action: str | None = None,
    expected_revision: int | None = None,
    expected_pending_job_id: str | None = None,
    evidence_token: str | None = None,
    idempotency_key: str | None = None,
    confirm_zero_mutation: bool = False,
    confirm_failure_ack: bool = False,
    confirm_panel_closed: bool = False,
    confirm_stalled_recovery: bool = False,
    confirm_unknown_recovery: bool = False,
    budget_seconds: int | None = None,
    verify_mode: str | None = None,
) -> dict:
    if mode == "inspect":
        if action is not None:
            raise ValueError("Selecting an action requires mode=apply")
        return inspect(model_id, live, budget_seconds=budget_seconds)
    if (
        mode != "apply"
        or action is None
        or expected_revision is None
        or evidence_token is None
        or idempotency_key is None
    ):
        raise ValueError(
            "apply requires action, expected_revision, evidence_token and idempotency_key; "
            "expected_pending_job_id must equal inspect's pending_job "
            "(null or omitted when inspect returned no pending job)"
        )
    return apply(
        model_id,
        action,
        expected_revision,
        expected_pending_job_id,
        evidence_token,
        idempotency_key,
        confirm_zero_mutation,
        confirm_failure_ack,
        confirm_panel_closed,
        confirm_stalled_recovery,
        confirm_unknown_recovery,
        budget_seconds,
        verify_mode,
    )
