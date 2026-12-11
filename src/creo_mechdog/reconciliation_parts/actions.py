"""Recovery action reachability and the read-only inspection entry.

Moved verbatim out of :mod:`creo_mechdog.reconciliation` (DEV-118)."""

from __future__ import annotations

import subprocess
import time
import uuid
from pathlib import Path

import creo_mechdog.reconciliation as _facade
from creo_mechdog import bridge, inspection_refs, model_registry, panel_session_guard
from creo_mechdog import generic_bridge as general
from creo_mechdog.reconciliation_parts.model import (
    HASH_SECONDS,
    RECOVERY_PHASE_MARGIN_SECONDS,
    SNAPSHOT_SECONDS,
    TERMINAL_FAILURE_STATUSES,
    TOKEN_SECONDS,
    WORKER_SECONDS,
    _binding,
    _directory,
    _read,
    digest,
    identity,
    recovery_phase_seconds,
)
from creo_mechdog.reconciliation_parts.state import (
    _panel_guard_state,
    _readonly_pending,
    _recovery_wait,
    _snapshot,
)


def _actions(snapshot: dict, live: dict | None) -> dict:
    model = snapshot["model"]
    # BUG-131 live cancel: a job cancelled before the worker started releases
    # pending_job and may leave no job evidence at all, so owners is empty.
    # There is then no runner/worker to stop; requiring a non-empty owner list
    # turned a successful cancel into "cannot be proven stopped" and blocked
    # every recovery action. Empty owners is vacuously stopped.
    stopped = all(owner["stopped"] for owner in snapshot["owners"])
    baseline = snapshot["baseline"] or {}
    candidate = snapshot["candidate"] or {}
    health = inspection_refs.summary_of(live).get("healthy") is True
    model_type = model.get("model_type", "part")
    part_family = model_type in ("part", "sheetmetal")
    # BUG-157: an assembly may be restored to its verified baseline and may
    # accept a saved/live state; drawings keep refusing every component action.
    recovery_supported = part_family or model_type == "assembly"
    uncommitted = not model.get("part_file") and model.get("revision") == 0
    # BUG-131: a brand-new assembly has no committed geometry and no component
    # ownership to preserve, so erasing it is exactly abandon_new's contract.
    # A committed assembly keeps the part/sheetmetal limit for erasure.
    abandon_supported = part_family or (model_type == "assembly" and uncommitted)
    # An assembly always has component dependencies, so admission reads the
    # owned-directory answer instead of the part-level "dependency free" one.
    dependencies_ok = (
        (
            bool(live.get("dependency_free"))
            if part_family
            else live.get("dependencies_owned") is True
        )
        if live
        else False
    )
    conditions = {
        "restore_baseline": baseline.get("verified")
        and bool(model.get("inspection") or model.get("inspection_ref")),
        "accept_saved": bool(candidate.get("identity"))
        and candidate.get("identity", {}).get("path") != model.get("part_file"),
        "accept_live": live
        and live.get("loaded")
        and live.get("owned")
        and health
        and live.get("millimeter_units")
        and dependencies_ok,
        "abandon_new": uncommitted,
    }
    action_supported = {
        "restore_baseline": recovery_supported,
        "accept_saved": recovery_supported,
        "accept_live": recovery_supported,
        "abandon_new": abandon_supported,
    }
    if model.get("status") == "adopt_pending":
        # Adoption requires explicit confirmation, not recovery acceptance of
        # its saved candidate (including an uncertain partially prepared copy).
        for action in ("restore_baseline", "accept_saved", "accept_live"):
            conditions[action] = False
    states = {
        action: {
            "available": bool(
                stopped and action_supported[action] and ok and model.get("status") != "abandoned"
            ),
            "reason": (
                "Previous runner/worker is active or cannot be proven stopped"
                if not stopped
                else (
                    "Drawing reconciliation is not supported; preserve component ownership"
                    if model_type == "drawing"
                    else "Abandoning a committed assembly is refused; restore its verified "
                    "baseline instead"
                )
                if not action_supported[action]
                else "Model is already abandoned"
                if model.get("status") == "abandoned"
                else (
                    "restore_baseline requires a verified baseline file and its recorded "
                    "inspection; the current part_file does not match the baseline hash"
                    if action == "restore_baseline" and model_type == "assembly"
                    else "Required baseline/candidate/owned healthy live evidence is unavailable"
                )
                if not ok
                else "Explicit apply with matching evidence and idempotency key required"
            ),
        }
        for action, ok in conditions.items()
    }
    # BUG-105: a failed job that provably changed nothing may be acknowledged
    # back to ready without native work. This is a metadata transaction only,
    # so assembly/drawing models are eligible too: component ownership is never
    # touched. Any contrary evidence keeps the model unrecoverable here.
    # BUG-131: a new assembly whose only job already ended in failure still owns
    # that job as pending_job, so requiring no pending job left it with no exit.
    # The reservation blocks only while it can still finish; a terminal failure
    # on an uncommitted assembly is exactly what these acknowledgements accept.
    recoverable_new_assembly = (
        model.get("model_type") == "assembly"
        and uncommitted
        and not model.get("recovery_pending")
        and _facade._pending_job_status(model) in TERMINAL_FAILURE_STATUSES
    )
    pending = bool(model.get("pending_job") or model.get("recovery_pending"))
    pending_blocks = pending and not recoverable_new_assembly
    ack_ready = (
        model.get("status") == "failed"
        and not pending_blocks
        and model.get("rollback_status") != "failed"
        and baseline.get("verified") is True
    )
    states["ack_no_mutation"] = {
        "available": bool(stopped and ack_ready),
        "reason": (
            "Previous runner/worker is active or cannot be proven stopped"
            if not stopped
            else "Only a failed model can acknowledge zero mutation"
            if model.get("status") != "failed"
            else "Model still owns a pending or recovery job"
            if pending_blocks
            else "Rollback of the failed job did not succeed; zero mutation cannot be proven"
            if model.get("rollback_status") == "failed"
            else "Checkpoint identity is unavailable or has changed; zero mutation cannot be proven"
            if baseline.get("verified") is not True
            else "Explicit apply with confirm_zero_mutation=true, matching evidence and an "
            "idempotency key required"
        ),
    }
    # BUG-110: a failed job whose model must not re-own its components had no
    # other exit than hand-editing model.json. This acknowledgement records that
    # the failure is accepted and puts the model back to ready; it is metadata
    # only, so assembly/drawing models are eligible, and it never claims the disk
    # state was verified.
    ack_failure_ready = (
        model.get("status") in TERMINAL_FAILURE_STATUSES
        and not pending_blocks
        and model.get("rollback_status") != "failed"
    )
    states["ack_failure"] = {
        "available": bool(stopped and ack_failure_ready),
        "reason": (
            "Previous runner/worker is active or cannot be proven stopped"
            if not stopped
            else "Only a model whose last job ended in failure can acknowledge a failure"
            if model.get("status") not in TERMINAL_FAILURE_STATUSES
            else "Model still owns a pending or recovery job"
            if pending_blocks
            else "Rollback of the failed job did not succeed; inspect before acknowledging"
            if model.get("rollback_status") == "failed"
            else "Explicit apply with confirm_failure_ack=true, matching evidence and an "
            "idempotency key required"
        ),
    }
    guard = _panel_guard_state(model, snapshot.get("owners"))
    # BUG-146: a recovery intent that provably never started a runner or worker
    # holds recovery_pending forever, and every other action reports it as an
    # owner that "cannot be proven stopped". Closing it is metadata only: the
    # model's own pending job, revision, saved file and session stay protected.
    stalled = snapshot.get("stalled_recovery") or {}
    stalled_target = bool(
        stalled.get("proven")
        and stalled.get("job_id")
        and model.get("recovery_pending") == stalled.get("job_id")
    )
    states["abandon_stalled_recovery"] = {
        "available": bool(stopped and stalled_target),
        "reason": (
            "Previous runner/worker is active or cannot be proven stopped"
            if not stopped
            else "No recovery intent is provably stalled; this action only closes an intent "
            "that recorded no started worker and no native file, whose stage is still before "
            "the worker, and whose recorded runner and launcher are provably gone"
            if not stalled_target
            else "Explicit apply with confirm_stalled_recovery=true, matching evidence and an "
            "idempotency key required"
        ),
        "stalled_intent": stalled or None,
    }
    terminal = general.CANCEL_TERMINAL_STATUSES
    # BUG-166: operator exit when a recovery job itself ended in terminal
    # unknown_outcome/failed/aborted/cancelled and still holds recovery_pending
    # (for example after recovery_phase_timeout or a Creo restart), so
    # abandon_stalled_recovery (pre-worker only) and ack_failure (requires no
    # recovery_pending) cannot fire. Metadata-only: clears recovery_pending,
    # never advances revision or modifies disk files, and records
    # disk_state_verified=false / session_state_verified=false.
    rec_job_id = model.get("recovery_pending")
    rec_job_status = _facade._job_status(rec_job_id) if rec_job_id else None
    has_saved_file = bool(model.get("part_file"))
    baseline_ok = (not has_saved_file) or (baseline.get("verified") is True)
    unknown_rec_eligible = bool(
        rec_job_id
        and rec_job_status in ("failed", "unknown_outcome", "aborted", "cancelled")
        and baseline_ok
    )
    states["abandon_unknown_recovery"] = {
        "available": bool(stopped and unknown_rec_eligible),
        "reason": (
            "Previous runner/worker is active or cannot be proven stopped"
            if not stopped
            else "No recovery_pending reservation is held on this model"
            if not rec_job_id
            else f"Recovery job {rec_job_id} has status {rec_job_status!r}; wait until it reaches "
            "a terminal failed/unknown_outcome/aborted/cancelled status"
            if rec_job_status not in ("failed", "unknown_outcome", "aborted", "cancelled")
            else "Saved baseline checkpoint hash is missing or does not match; inspect the file "
            "before releasing recovery_pending"
            if not baseline_ok
            else "Explicit apply with confirm_unknown_recovery=true, matching evidence and an "
            "idempotency key required; clears recovery_pending without advancing revision or "
            "modifying files (disk_state_verified=false)"
        ),
        "recovery_job_id": rec_job_id,
        "recovery_job_status": rec_job_status,
        "baseline_hash_verified": baseline.get("verified") if has_saved_file else None,
    }
    # FEAT-134 / BUG-274: when a new, uncommitted model has no saved baseline /
    # acknowledgement exit left, discard_new offers the one-step erase+release
    # even when accept_live is available (a failed new-model shell in session
    # should still be discardable in one step instead of forcing abandon_new).
    safer_exit = any(
        states[name]["available"]
        for name in (
            "restore_baseline",
            "accept_saved",
            "ack_no_mutation",
            "ack_failure",
        )
    )
    discard_eligible = uncommitted and not safer_exit
    states["discard_new"] = {
        "available": bool(states["abandon_new"]["available"] and discard_eligible),
        "reason": (
            "Only a new, uncommitted model with no safer restore/accept/acknowledge exit can be "
            "discarded in one step"
            if not discard_eligible
            else states["abandon_new"]["reason"]
        ),
        "same_as": "abandon_new",
    }
    panel_job_done_or_dead = guard.get("status") in terminal or (
        guard.get("owners_recorded") is True and guard.get("owners_stopped") is True
    )
    states["confirm_panel_closed"] = {
        "available": bool(
            guard.get("active")
            and guard.get("readable")
            and guard.get("mine")
            and panel_job_done_or_dead
        ),
        "reason": (
            "No resident panel guard holds the Creo session"
            if not guard.get("active")
            else "The panel guard cannot be read; a tool cannot retire it"
            if not guard.get("readable")
            else f"The active panel guard belongs to model {guard.get('model_id')!r}; confirm "
            "the panel on that model"
            if not guard.get("mine")
            else "The panel job has not reached a terminal status, so the dialog may still be "
            "driven; retry after the job ends"
            if not panel_job_done_or_dead
            else "Explicit apply with confirm_panel_closed=true, matching evidence, and all "
            "recorded owners stopped (job still non-terminal; cancel/reconcile pending_job "
            "afterwards if needed)"
            if guard.get("status") not in terminal
            else "Explicit apply with confirm_panel_closed=true, matching evidence and an "
            "idempotency key required"
        ),
    }
    return states


def _native_request(model: dict, choice: dict, budget_seconds: int | None = None) -> dict:
    # Reference-first view: a split registry record sends aliases/inspection
    # as controlled references; a legacy inline record keeps its payload
    # (BUG-077).
    view = dict(model)
    for key in model_registry.DETAIL_KEYS:
        if f"{key}_ref" in view:
            view.pop(key, None)
    return {
        "new": False,
        "model": view,
        "operations": [],
        "readonly": True,
        "template_file": "",
        "components": {},
        "reconciliation": choice,
        # BUG-157/BUG-166: assembly dependencies are owned when they live under
        # the managed models root; the phase budget adapts to edge count or an
        # explicit per-call budget_seconds and is clamped by the executor.
        "managed_root": str(bridge.ROOT / "models"),
        "recovery_phase_seconds": recovery_phase_seconds(model, budget_seconds),
    }


def _native(directory: Path, manifest: dict) -> dict:
    manifest["worker_started"] = False
    exe = bridge.build_native()
    manifest.update(stage="reconciling_native_model", status="running")
    bridge.write_json(directory / "job.json", manifest, durable=True)
    # BUG-157: the executor owns the recovery phase budget; this wrapper must
    # not terminate a healthy worker before that budget expires.
    timeout = bridge.utility_worker_timeout_seconds(default_seconds=WORKER_SECONDS)
    try:
        phase = int(bridge.read_json(directory / "request.json").get("recovery_phase_seconds", 0))
    except (OSError, ValueError, TypeError):
        phase = 0
    if phase > 0:
        timeout = max(timeout, phase + RECOVERY_PHASE_MARGIN_SECONDS)
    with (directory / "worker.log").open("wb") as log:
        manifest["worker_started"] = True
        bridge.write_json(directory / "job.json", manifest, durable=True)
        proc = subprocess.run(
            [str(exe), "generic", str(directory)],
            cwd=directory,
            env=bridge.native_environment(),
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=bridge.HIDDEN,
        )
    result = _read(directory / "native_result.json")
    if result:
        inspection_refs.split_result(result, directory)
        manifest["result"] = result
        warnings = inspection_refs.warnings_of(result)
        if warnings:
            manifest["inspection_warnings"] = warnings
    if (
        not result
        or result.get("delivery_complete") is not True
        or result.get("disconnect_code") != 0
    ):
        checkpoint = _read(directory / "native_checkpoint.json") or {}
        stage = (result or {}).get("completion_stage") or checkpoint.get("completion_stage")
        budget = (result or {}).get("phase_budget_seconds") or checkpoint.get(
            "phase_budget_seconds"
        )
        if stage == "recovery_phase_timeout":
            budget_text = f" ({budget} s)" if budget is not None else ""
            raise RuntimeError(
                f"Recovery outcome is unconfirmed (recovery_phase_timeout{budget_text}); "
                "reservation retained; retry restore_baseline with verify_mode='identity' or "
                "a larger budget_seconds (up to 1800), or release recovery_pending with "
                "abandon_unknown_recovery"
            )
        raise RuntimeError(
            "Recovery outcome is unconfirmed; reservation retained; inspect native checkpoint"
        )
    if proc.returncode != 0 or not result.get("success"):
        raise RuntimeError(result.get("message", "Native recovery failed; reservation retained"))
    return result


def _live(model: dict, budget_seconds: int | None = None) -> dict:
    with bridge.toolkit_lock(operation="reconciliation_preflight", model_id=model["model_id"]):
        job_id = uuid.uuid4().hex
        directory = bridge.job_path(job_id)
        (directory / "output").mkdir(parents=True)
        manifest = {
            "job_id": job_id,
            "kind": "reconciliation_preflight",
            "model_id": model["model_id"],
            "status": "running",
            "created_at": bridge.now(),
        }
        bridge.write_json(
            directory / "request.json",
            _native_request(model, {"action": "inspect"}, budget_seconds=budget_seconds),
        )
        try:
            result = _facade._native(directory, manifest)
            manifest.update(status="succeeded", result=result)
            live = dict(result["live"])
            warnings = inspection_refs.warnings_of(result)
            if warnings:
                live["inspection_warnings"] = warnings
            return live
        except Exception as error:
            manifest.update(status="failed", message=str(error))
            return {"confirmed": False, "reason": str(error)}
        finally:
            manifest["finished_at"] = bridge.now()
            bridge.write_json(directory / "job.json", manifest)


def inspect(model_id: str, live: bool = False, budget_seconds: int | None = None) -> dict:
    snapshot = _snapshot(model_id)
    phase_budget = recovery_phase_seconds(snapshot["model"], budget_seconds)
    realtime = _facade._live(snapshot["model"], budget_seconds=budget_seconds) if live else None
    # A model/worker may have changed while a live query held the channel.
    if _binding(snapshot) != _binding(_snapshot(model_id)):
        raise ValueError("Evidence changed during preflight; inspect again")
    token = uuid.uuid4().hex
    record = {"snapshot": snapshot, "live": realtime, "created": time.time(), "token": token}
    directory = _directory(model_id)
    bridge.write_json(directory / f"evidence-{token}.json", record)
    model = snapshot["model"]
    candidate = snapshot["candidate"]
    if candidate and (candidate.get("inspection") or candidate.get("inspection_ref")):
        candidate = {
            **{
                key: value
                for key, value in candidate.items()
                if key not in ("inspection", "inspection_ref", "aliases")
            },
            "inspection": inspection_refs.summary_of(candidate),
        }
    visible_live = realtime
    if realtime and (realtime.get("inspection") or realtime.get("inspection_ref")):
        # The visible copy is a summary; the evidence record keeps the full
        # payload (or its controlled reference) for a later apply.
        visible_live = {
            **realtime,
            "inspection_summary": inspection_refs.summary_of(realtime),
        }
        visible_live.pop("inspection", None)
    return {
        "model_id": model_id,
        "status": model["status"],
        "revision": model["revision"],
        "pending_job": model.get("pending_job"),
        "recovery_pending": model.get("recovery_pending"),
        "original_job_id": model.get("pending_job") or model.get("last_job"),
        "baseline": snapshot["baseline"],
        "candidate": candidate,
        "owners": snapshot["owners"],
        "stalled_recovery": snapshot.get("stalled_recovery"),
        "recovery_wait": _recovery_wait(snapshot),
        # BUG-149: a read-only reservation has its own one-call exit; every
        # action in ``actions`` requires evidence about a mutation that this
        # kind of job can never have made.
        "readonly_pending": _readonly_pending(model),
        "live": visible_live,
        "actions": _actions(snapshot, realtime),
        # BUG-120/D4.4: a resident panel that may still be open holds the whole Creo
        # session, so the state is reported here as well as in the action list.
        "panel_session_guard": panel_session_guard.summary(bridge.ROOT),
        "evidence_token": token,
        "evidence_at": bridge.now(),
        "expires_in_seconds": TOKEN_SECONDS,
        "resolution": model.get("reconciliation"),
        "automatic_replay_allowed": False,
        "budgets": {
            "snapshot_seconds": SNAPSHOT_SECONDS,
            "file_hash_seconds": HASH_SECONDS,
            # BUG-157/BUG-166: native recovery phase budget adapts to edge count
            # or an explicit per-call budget_seconds and matches _native().
            "native_phase_seconds": phase_budget,
            "disconnect_seconds": 20,
            "outer_seconds": max(WORKER_SECONDS, phase_budget + RECOVERY_PHASE_MARGIN_SECONDS),
        },
    }


def _journal(model_id: str, key: str) -> Path:
    return _directory(model_id) / f"intent-{digest(key)}.json"


def _finish(record: dict) -> dict:
    """Materialize a durable commit; never invoke Toolkit or overwrite later edits."""
    model = general.model_info(record["model_id"])
    after = record["model_after"]
    if record.get("kind") in ("ack_no_mutation", "ack_failure"):
        # Metadata-only transaction: a later revision means someone else edited
        # the model in between, so the acknowledgement must not overwrite it.
        if model.get("revision") != after.get("revision"):
            raise ValueError("Model revision changed after the acknowledgement; inspect again")
        model_registry.write_model(general.model_path(record["model_id"]), after)
        return record["job_after"]
    if model.get("recovery_pending") == record["job_id"]:
        if (
            identity(bridge.job_path(record["job_id"]) / "native_result.json")
            != record["result_identity"]
        ):
            raise ValueError("Committed native evidence changed; keep recovery protection")
        source = after["reconciliation"].get("source_identity")
        if source and identity(Path(source["path"])) != source:
            raise ValueError("Committed saved model changed; keep recovery protection")
        model_registry.write_model(general.model_path(record["model_id"]), after)
    elif (model.get("reconciliation") or {}).get("recovery_id") != record["job_id"]:
        raise ValueError("Committed recovery conflicts with current registry; preserve audit")
    return record["job_after"]
