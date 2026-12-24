"""Recovery state inspection: stalled intent, owners, deployment and snapshot.

Moved verbatim out of :mod:`creo_mechdog.reconciliation` (DEV-118)."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import creo_mechdog.reconciliation as _facade
from creo_mechdog import bridge, inspection_refs, panel_session_guard
from creo_mechdog import generic_bridge as general
from creo_mechdog.legacy_recovery import previous_boot_evidence
from creo_mechdog.reconciliation_parts.model import (
    ACTIONABLE_NATIVE_FAILURES,
    SNAPSHOT_SECONDS,
    STALLED_INTENT_SECONDS,
    RecoveryMetadataBudgetExceeded,
    _baseline_hash,
    _read,
    digest,
    identity,
    owned_file,
)


def admission_failure_message(message: str) -> str:
    """BUG-121: name the action a writable plan needs after a baseline compare.

    The native admission compare reports the symptom ("Saved feature/body count
    changed") and the caller is left to guess that read-only reads are unaffected
    and which reconciliation action unblocks an edit. The native text is kept and
    the actionable part is appended once; a message that already names the tool is
    returned unchanged.

    BUG-240 extends the same rule to two native failures whose remedy is not in
    the message: a planar wall attempted on a conversion-template model and a
    model name still occupied by a leftover session model.
    """
    if not isinstance(message, str) or not message:
        return message
    if message.startswith("model_reconciliation_required:"):
        if "creo_reconcile_model" in message:
            return message
        return (
            message + " Action: read-only reads (creo_export_model, creo_dump_feature_tree, "
            "creo_measure_*) are not gated by this compare; to keep editing, run "
            "creo_reconcile_model to see the available actions and apply one (restore_baseline keeps "
            "the saved file, accept_saved adopts the file the GUI saved), then retry with the "
            "revision it returns."
        )
    for needle, action in ACTIONABLE_NATIVE_FAILURES:
        if needle in message and action not in message:
            return message + action
    return message


def _stopped(recorded: dict | None) -> dict:
    if (
        not isinstance(recorded, dict)
        or type(recorded.get("pid")) is not int
        or recorded["pid"] <= 0
    ):
        return {"stopped": False, "reason": "No recorded process identity"}
    observed = _facade.process_identity(recorded["pid"])
    if observed.get("alive") is False:
        stopped = True
    elif (
        observed.get("alive") is True
        and type(recorded.get("created")) is int
        and recorded["created"] > 0
        and type(observed.get("created")) is int
        and observed["created"] > 0
    ):
        stopped = recorded["created"] != observed["created"]
    else:
        stopped = False
    return {"recorded": recorded, "observed": observed, "stopped": stopped}


def _legacy_identity_incomplete(recorded: dict | None) -> bool:
    """Missing PID/creation fields may use reboot proof; malformed values may not."""
    if recorded is None:
        return True
    if not isinstance(recorded, dict):
        return False
    pid, created = recorded.get("pid"), recorded.get("created")
    missing_pid = pid is None
    missing_created = created is None or (type(created) is int and created == 0)
    return (
        (missing_pid or type(pid) is int and pid > 0)
        and (missing_created or type(created) is int and created > 0)
        and (missing_pid or missing_created)
    )


def _age_seconds(value: object) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - moment).total_seconds())


def _stalled_intent(directory: Path, job: dict) -> dict:
    """BUG-146: prove that a persisted recovery intent never started anything.

    0.34.0 feedback: a recovery job stayed ``queued``/``intent_persisted`` while
    its owner PID was gone, and every action reported "cannot be proven
    stopped", so the model was unrecoverable even though its disk baseline was
    healthy. A job that never recorded a runner, never reported a started
    worker and has no native identity cannot be stopped by a live process *if*
    the process that wrote the intent is provably gone. Nothing is assumed:

    * a started worker or any native file keeps the ordinary identity rules --
      this proof never overrides a record;
    * a recorded runner is not trusted either way: it must be provably exited
      (gone, or the same PID with a different creation time) before the intent
      counts as stalled. A live or unreadable runner keeps the job protected;
    * the launcher identity must be present and readable; a live launcher with
      the same creation time protects the job, and a reused PID (same number,
      different creation time) counts as exited;
    * the intent must be older than the runner's own first-write window.
    """
    if job.get("kind") != "reconciliation":
        return {"proven": False, "reason": "not_a_recovery_intent"}
    # Both stages are still before the native worker: a runner that died after
    # reserving the channel (``waiting_for_channel``) is exactly as stuck as one
    # that died before its first write, and the real 2026-11-21 case landed
    # there.
    if job.get("stage") not in ("intent_persisted", "waiting_for_channel"):
        return {"proven": False, "reason": "stage_advanced"}
    if job.get("status") not in ("queued", "waiting_for_channel"):
        return {"proven": False, "reason": "job_is_not_pending"}
    if job.get("worker_started") is not False:
        return {"proven": False, "reason": "worker_start_undetermined"}
    runner = job.get("runner_identity")
    runner_exited = False
    if runner is not None:
        if (
            not isinstance(runner, dict)
            or type(runner.get("pid")) is not int
            or type(runner.get("created")) is not int
            or runner["pid"] <= 0
            or runner["created"] <= 0
        ):
            return {"proven": False, "reason": "runner_identity_unreadable", "runner": runner}
        seen_runner = _facade.process_identity(runner["pid"])
        if seen_runner.get("alive") is None:
            return {
                "proven": False,
                "reason": "runner_identity_unreadable",
                "runner": runner,
                "runner_observed": seen_runner,
            }
        if seen_runner.get("alive") and seen_runner.get("created") == runner["created"]:
            return {
                "proven": False,
                "reason": "runner_still_alive",
                "runner": runner,
                "runner_observed": seen_runner,
            }
        runner_exited = True
    for name in ("native_owner.json", "native_checkpoint.json", "native_result.json"):
        if (directory / name).is_file():
            return {"proven": False, "reason": f"{name}_present"}
    launcher = job.get("launched_by")
    if (
        not isinstance(launcher, dict)
        or type(launcher.get("pid")) is not int
        or launcher["pid"] <= 0
        or type(launcher.get("created")) is not int
        or launcher["created"] <= 0
    ):
        # Intents written before this field existed stay protected; the reboot
        # evidence chain is their only route.
        return {"proven": False, "reason": "launcher_identity_unavailable"}
    observed = _facade.process_identity(launcher["pid"])
    if observed.get("alive") is None:
        return {
            "proven": False,
            "reason": "launcher_identity_unreadable",
            "launcher": launcher,
            "observed": observed,
        }
    reused = bool(observed.get("alive")) and observed.get("created") != launcher["created"]
    if observed.get("alive") and not reused:
        return {
            "proven": False,
            "reason": "launcher_still_alive",
            "launcher": launcher,
            "observed": observed,
        }
    age = _age_seconds(job.get("created_at"))
    if age is None:
        return {"proven": False, "reason": "intent_age_unknown"}
    if age < STALLED_INTENT_SECONDS:
        return {
            "proven": False,
            "reason": "within_startup_window",
            "age_seconds": round(age, 3),
        }
    return {
        "proven": True,
        "job_id": job.get("job_id"),
        "basis": (
            "runner_exited"
            if runner_exited
            else ("launcher_pid_reused" if reused else "launcher_exited")
        ),
        "stage": job.get("stage"),
        "runner": runner,
        "launcher": launcher,
        "observed": observed,
        "age_seconds": round(age, 3),
        "grace_seconds": STALLED_INTENT_SECONDS,
        "evidence": (
            "No started worker and no native file were recorded, every recorded process "
            "identity (runner and launcher) is provably gone, so nothing can still be "
            "executing this intent"
            if runner_exited
            else (
                "No runner identity, no started worker and no native file were recorded; the "
                "process that persisted the intent is provably gone, so nothing can still be "
                "executing it"
            )
        ),
        "limits": (
            "This proves the intent never started; it never accepts a model state, changes a "
            "revision or releases the model's own pending job"
        ),
    }


def _owners(
    job_id: str,
    boot_reader: Callable[[], dict | None] | None = None,
    *,
    read_metadata: Callable[[Path], dict | None] | None = None,
) -> dict:
    directory = bridge.job_path(job_id)
    reader = read_metadata or _read
    job = reader(directory / "job.json") or {}
    runner = _stopped(job.get("runner_identity"))
    owner = (
        reader(directory / "native_owner.json")
        if (directory / "native_owner.json").is_file()
        else None
    )
    checkpoint = (
        (reader(directory / "native_checkpoint.json") or {})
        if (directory / "native_checkpoint.json").is_file()
        else {}
    )
    worker_identity = owner or (
        {"pid": checkpoint["native_pid"]} if checkpoint.get("native_pid") else None
    )
    if owner:
        worker = _stopped(owner)
        # FEAT-234: a persistent warm daemon (identified by session_fingerprint)
        # stays alive between jobs. When the job's runner has exited cleanly,
        # job.status is terminal "failed" (never running/unknown_outcome), and
        # native_result.json was written, this job's native execution has
        # provably completed even though the shared daemon remains idle.
        if (
            not worker["stopped"]
            and runner["stopped"]
            and job.get("status") == "failed"
            and owner.get("session_fingerprint")
            and (directory / "native_result.json").is_file()
        ):
            worker = {
                **worker,
                "stopped": True,
                "warm_daemon_idle": True,
                "reason": (
                    "Persistent warm worker completed this failed job "
                    "(runner stopped and native_result.json present)"
                ),
            }
    else:
        if job.get("worker_started") is False and runner["stopped"]:
            worker = {"stopped": True, "reason": "Runner ended before native worker started"}
        elif job.get("worker_terminated_on_timeout") is True and runner["stopped"]:
            worker = {
                "stopped": True,
                "reason": "Native worker was terminated by runner on timeout",
            }
        elif (
            job.get("worker_started") is None
            and runner["stopped"]
            and job.get("stage")
            in (
                "queued",
                "intent_persisted",
                "waiting_for_channel",
                "building_worker",
                "cancel_requested",
            )
            and not any(
                (directory / name).exists()
                for name in (
                    "native_owner.json",
                    "native_checkpoint.json",
                    "native_result.json",
                    "worker.log",
                    "native.log",
                )
            )
        ):
            worker = {
                "stopped": True,
                "reason": "Runner ended before starting any native worker (no ownership artifact)",
            }
        elif checkpoint.get("native_pid"):
            worker = _stopped({"pid": checkpoint["native_pid"]})
        else:
            # A runner without native ownership evidence may have died between
            # spawning a legacy worker and persisting its PID. Do not guess.
            worker = {"stopped": False, "reason": "Native owner identity is unavailable"}
    result = {
        "job_id": job_id,
        "runner": runner,
        "worker": worker,
        "stopped": runner["stopped"] and worker["stopped"],
    }
    # BUG-146: a recovery intent that provably never started is stopped by
    # definition. The proof is recorded either way so a client can see why an
    # intent is still protected instead of only reading "cannot be proven".
    stalled = _stalled_intent(directory, job)
    result["stalled_intent"] = stalled
    if not result["stopped"] and stalled["proven"]:
        runner.update(stopped=True, reason="The recovery intent never started a runner")
        worker.update(stopped=True, reason="The recovery intent never started a worker")
        result["stopped"] = True
    # A complete but live/unreadable recorded identity never gets a time-based override.
    missing_runner = not runner["stopped"] and _legacy_identity_incomplete(
        job.get("runner_identity")
    )
    missing_worker = not worker["stopped"] and _legacy_identity_incomplete(worker_identity)
    eligible = (runner["stopped"] or missing_runner) and (worker["stopped"] or missing_worker)
    if not result["stopped"] and eligible:
        proof = previous_boot_evidence(directory, job, (boot_reader or _facade.boot_info)())
        if proof["stopped"]:
            result["stop_evidence"] = proof
            for missing, value in ((missing_runner, runner), (missing_worker, worker)):
                if missing:
                    value.update(stopped=True, reason="Historical owner predates verified OS boot")
            result["stopped"] = runner["stopped"] and worker["stopped"]
        else:
            result["reason"] = proof["reason"]
            result["guidance"] = (
                "Preserve job/model files. Missing legacy identities require all job records "
                "to predate an independently verified Windows boot. After an operator-controlled "
                "restart, inspect again; no action can bypass uncertain ownership."
            )
    return result


def _deployment(deadline: float) -> str:
    names = (
        "bridge.py",
        "server.py",
        "src/creo_mechdog/bridge.py",
        "src/creo_mechdog/server.py",
        "src/creo_mechdog/generic_bridge.py",
        "version.py",
        "src/creo_mechdog/reconciliation.py",
        "src/creo_mechdog/legacy_recovery.py",
        "src/creo_mechdog/windows_boot.py",
        "src/creo_mechdog/adoption.py",
        "src/creo_mechdog/file_adoption.py",
        "native/adoption_source.h",
        "native/inspection_sidecar.h",
        "native/generic.cpp",
        "native/generic_api.h",
        # DEV-004 P3: generic.cpp is split into domain translation units.
        "native/generic_internal.h",
        "native/generic_inspection.cpp",
        "native/generic_refs.cpp",
        "native/generic_sketch.cpp",
        "native/generic_solid.cpp",
        "native/generic_hole.cpp",
        "native/generic_round.cpp",
        "native/generic_pattern.cpp",
        "native/generic_dispatch.cpp",
        "native/generic_verify.cpp",
        "native/generic_session.cpp",
        "native/generic_run.cpp",
        "native/geometry_selectors.cpp",
        "native/sketch_coordinates.cpp",
        "native/sketch_solver.cpp",
        "native/surfaces.cpp",
        "native/surface_curvature.cpp",
        "native/surface_quality.cpp",
        "native/spatial_curve.cpp",
        "native/edge_nearest.cpp",
        "native/point_probe.cpp",
        "native/surface_round.cpp",
        "native/udf.cpp",
        "native/loft_mode.cpp",
        "native/sketch_edit.cpp",
        "native/base_flange.cpp",
        "native/placement.cpp",
        "native/linear_pattern.cpp",
        "native/feature_state.cpp",
        "native/surface_loft.cpp",
        # FEAT-058: the deployment identity has to move with the planar wall,
        # otherwise a service running new wall code reports the old fingerprint.
        "src/creo_mechdog/native_planar_wall.py",
        "native/planar_wall.cpp",
        "native/planar_wall.h",
        "native/result_delivery.h",
        "native/worker_result_delivery.h",
        "native/recovery_deadline.h",
        "src/creo_mechdog/blend_callback.py",
        "native/worker.cpp",
        "native/pch.h",
        "native/pch.cpp",
        "native/worker_core.h",
        "native/blend_create.cpp",
        "native/blend_sync.cpp",
        "native/blend_loader.cpp",
        "native/callback_runtime.h",
        "native/callback_api.h",
        "native/callback_identity.h",
    )
    values = [identity(bridge.ROOT / name, deadline) for name in names]
    setup = bridge.ROOT / "build/blend_callback_setup.json"
    values.append(identity(setup, deadline) if setup.is_file() else {"callback": "not_prepared"})
    worker = bridge.ROOT / "build/creo_worker.exe"
    values.append(identity(worker, deadline) if worker.is_file() else {"worker": "not_built"})
    return digest(values)


def _cached_boot_reader() -> Callable[[], dict | None]:
    observations = []

    def read() -> dict | None:
        if not observations:
            observations.append(_facade.boot_info())
        return observations[0]

    return read


def _snapshot(model_id: str) -> dict:
    deadline = time.monotonic() + SNAPSHOT_SECONDS
    model = general.model_info(model_id)
    if (
        Path(model["output_directory"]).resolve()
        != (general.model_path(model_id) / "output").resolve()
    ):
        raise ValueError("Model output registration is not owned")
    job_ids = list(
        dict.fromkeys(
            j
            for j in (
                model.get("recovery_pending"),
                model.get("pending_job"),
                model.get("last_job"),
            )
            if j
        )
    )
    files = []
    owners = []
    candidate = None
    stalled_recovery = None
    verified_boot = _cached_boot_reader()

    for job_id in job_ids:
        directory = bridge.job_path(job_id)
        job = (
            _read(
                directory / "job.json",
                failed_stage="recovery_snapshot",
                job_id=job_id,
                model_id=model_id,
            )
            or {}
        )
        request = (
            _read(
                directory / "request.json",
                failed_stage="recovery_snapshot",
                job_id=job_id,
                model_id=model_id,
            )
            or {}
        )
        if job.get("model_id") != model_id or request.get("model", {}).get("model_id") != model_id:
            raise ValueError("Job evidence is not bound to this model")
        owners.append(_facade._owners(job_id, verified_boot))
        if model.get("recovery_pending") == job_id:
            stalled_recovery = owners[-1].get("stalled_intent")
        for name in (
            "job.json",
            "request.json",
            "native_checkpoint.json",
            "native_result.json",
            "native_owner.json",
        ):
            file = directory / name
            if file.is_file():
                files.append(identity(file, deadline))
        for name in ("native_result.json", "native_checkpoint.json"):
            # Oversized raw native files are skipped, not fatal: the split job
            # manifest result (references only) can still supply the candidate
            # (BUG-077). Both sources are checked below in order.
            try:
                raw_results = [
                    _read(
                        directory / name,
                        failed_stage="recovery_snapshot",
                        job_id=job_id,
                        model_id=model_id,
                    )
                ]
            except RecoveryMetadataBudgetExceeded:
                raw_results = []
            sources = []
            if isinstance(job.get("result"), dict):
                sources.append(("job.json", job["result"]))
            sources.extend((name, value) for value in raw_results if value is not None)
            for evidence_name, result in sources:
                if not isinstance(result, dict):
                    continue
                if (
                    candidate is None
                    and result.get("success")
                    and result.get("saved_file_reloaded_and_verified")
                    and result.get("part_file")
                    and (result.get("inspection") or result.get("inspection_ref"))
                ):
                    try:
                        file = owned_file(model, result["part_file"])
                        candidate = {
                            "job_id": job_id,
                            "evidence": evidence_name,
                            "identity": identity(file, deadline),
                            # New results carry a controlled reference (BUG-076);
                            # legacy results inline the payload. Keep whichever
                            # form exists; consumers resolve both.
                            "inspection": result.get("inspection"),
                            "inspection_ref": result.get("inspection_ref"),
                            "aliases": result.get("aliases", {}),
                            "aliases_ref": result.get("aliases_ref"),
                        }
                        warnings = inspection_refs.warnings_of(result)
                        if warnings:
                            candidate["inspection_warnings"] = warnings
                        # A recorded reference whose sidecar was removed is not
                        # published as readable; the candidate keeps its identity
                        # and reports why the payload is unavailable (DEV-048 T02).
                        if candidate.get("inspection_ref") is not None:
                            try:
                                inspection_refs.verify_ref(candidate["inspection_ref"])
                            except inspection_refs.InspectionRefInvalid as error:
                                candidate.pop("inspection_ref", None)
                                inspection_refs.add_warning(
                                    candidate,
                                    stage="verified",
                                    reason_code="inspection_ref_invalid",
                                    fallback_status="not_attempted",
                                    message=(
                                        "Recorded inspection reference is no longer "
                                        f"readable: {error}"
                                    ),
                                )
                    except (OSError, ValueError) as error:
                        candidate = {"error": str(error)}
    baseline = None
    if model.get("part_file"):
        try:
            baseline = {
                "identity": identity(owned_file(model, model["part_file"]), deadline),
                "expected_sha256": _baseline_hash(model),
            }
            baseline["verified"] = baseline["identity"]["sha256"] == baseline["expected_sha256"]
        except (OSError, ValueError) as error:
            baseline = {"verified": False, "error": str(error)}
    if time.monotonic() > deadline:
        raise ValueError("Recovery snapshot exceeded its 12 second budget")
    return {
        "model": model,
        "owners": owners,
        "files": files,
        "baseline": baseline,
        "candidate": candidate,
        "stalled_recovery": stalled_recovery,
        "deployment": _facade._deployment(deadline),
        "runtime_selection": digest(
            {key: bridge.config().get(key) for key in ("creo_root", "creo_session_id")}
        ),
    }


def _job_status(job_id: object) -> str | None:
    """Status of one job record, or None when it cannot be read."""
    if not isinstance(job_id, str) or not bridge.JOB_ID.fullmatch(job_id):
        return None
    try:
        return bridge.get_job(job_id, "compact").get("status")
    except (OSError, ValueError):
        return None


def _pending_job_status(model: dict) -> str | None:
    """Status of the model's pending job, or None when it cannot be read."""
    return _facade._job_status(model.get("pending_job"))


def _readonly_pending(model: dict) -> dict | None:
    """BUG-149: name the exit for a reservation held by a read-only job.

    A read-only plan only inspects, so a model that still names one as
    ``pending_job`` has no geometry to reconcile - the reservation is metadata
    that ``creo_cancel_job`` retires without native work. That path is reported
    here because this is the tool an operator opens when the model looks stuck,
    and the ordinary recovery actions cannot clear it.
    """
    job_id = model.get("pending_job")
    if not isinstance(job_id, str) or not bridge.JOB_ID.fullmatch(job_id):
        return None
    try:
        manifest = bridge.read_json(bridge.job_path(job_id) / "job.json")
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("readonly") is not True:
        return None
    return {
        "job_id": job_id,
        "job_status": manifest.get("status"),
        "readonly_source": manifest.get("readonly_source"),
        "reason": (
            "The pending job was read-only: it could not change geometry, the revision or the "
            "saved file, so the model has no unknown outcome to reconcile"
        ),
        "next_step": (
            "creo_cancel_job with this job_id retires the reservation once no recorded runner or "
            "worker of that job is alive; it performs no native work"
        ),
    }


def _panel_guard_state(model: dict, owners: list[dict] | None = None) -> dict:
    """The resident panel guard as it applies to this model.

    BUG-120/D4.4 + BUG-199: a guard blocks every Toolkit entry, including the
    actions above, so the only way out is an action that takes no Toolkit call.
    It stays model-scoped: the operator confirms a panel that a job of this model
    opened, once that job reached a terminal status OR all recorded owners
    (starting from runner_identity) are provably stopped so nothing can still
    drive the dialog.
    """
    guard = panel_session_guard.inspect(bridge.ROOT)
    if guard is None:
        return {"active": False, "job_id": None, "status": None, "available": False}
    if guard.get("status") != "active":
        return {
            "active": True,
            "readable": False,
            "job_id": None,
            "status": None,
            "available": False,
            "reason": guard.get("reason"),
        }
    job_id = guard.get("job_id")
    mine = guard.get("model_id") == model.get("model_id")
    owners_recorded = False
    owners_stopped = False
    if mine and isinstance(job_id, str) and bridge.JOB_ID.fullmatch(job_id):
        try:
            guard_job = bridge.read_json(bridge.job_path(job_id) / "job.json")
        except (OSError, ValueError):
            guard_job = None
        if isinstance(guard_job, dict) and isinstance(guard_job.get("runner_identity"), dict):
            owners_recorded = True
            matched = next(
                (entry for entry in (owners or []) if entry.get("job_id") == job_id),
                None,
            )
            if matched is None:
                matched = _facade._owners(job_id)
            owners_stopped = bool(matched.get("stopped"))
    return {
        "active": True,
        "readable": True,
        "job_id": job_id,
        "model_id": guard.get("model_id"),
        "profile_id": guard.get("profile_id"),
        "since": guard.get("created_at"),
        "status": _facade._job_status(job_id),
        "mine": mine,
        "owners_recorded": owners_recorded,
        "owners_stopped": owners_stopped,
    }


def _recovery_wait(snapshot: dict) -> dict | None:
    """BUG-146: say why a reserved recovery job has not advanced.

    0.34.0 feedback reported only ``queued``/``intent_persisted`` for six
    minutes. This block names the observed cause and the one action that fits,
    and never claims the model's own outcome was decided.
    """
    job_id = snapshot["model"].get("recovery_pending")
    if not job_id:
        return None
    stalled = snapshot.get("stalled_recovery") or {}
    if stalled.get("proven"):
        basis = stalled.get("basis")
        return {
            "job_id": job_id,
            "state": "stalled_intent_proven",
            "reason": (
                "The recovery runner exited before a native worker started, and nothing else "
                "holds the intent"
                if basis == "runner_exited"
                else (
                    "The recovery intent never started a runner or worker, and the process that "
                    "persisted it is gone"
                )
            ),
            "detail": {
                key: stalled.get(key)
                for key in (
                    "basis",
                    "stage",
                    "age_seconds",
                    "grace_seconds",
                    "runner",
                    "launcher",
                    "observed",
                )
                if stalled.get(key) is not None
            },
            "next_step": (
                "abandon_stalled_recovery with confirm_stalled_recovery=true closes this intent "
                "without touching the model's pending job, revision, file or session"
            ),
        }
    reason = stalled.get("reason") or "The recovery intent's ownership is still unproven"
    rec_status = _facade._job_status(job_id)
    if rec_status in ("failed", "unknown_outcome", "aborted", "cancelled"):
        return {
            "job_id": job_id,
            "state": "terminal_unconfirmed",
            "job_status": rec_status,
            "reason": (
                f"Recovery job {job_id} already ended with terminal status {rec_status!r} while "
                "holding recovery_pending"
            ),
            "detail": {
                key: stalled.get(key)
                for key in (
                    "stage",
                    "age_seconds",
                    "grace_seconds",
                    "runner",
                    "runner_observed",
                    "launcher",
                    "observed",
                )
                if stalled.get(key) is not None
            },
            "next_step": (
                "Do not poll creo_get_job further (the recovery job is already terminal). "
                "Once all recorded owners are stopped, call creo_reconcile_model with "
                "action='restore_baseline' (default verify_mode='identity', or pass a larger "
                "budget_seconds up to 1800) or release recovery_pending via "
                "action='abandon_unknown_recovery' with confirm_unknown_recovery=true"
            ),
        }
    next_step = {
        "stage_advanced": (
            "The job advanced past the pre-worker stages, so its runner is the only source of "
            "truth now: poll creo_get_job and read its stage"
        ),
        "runner_still_alive": (
            "The recorded runner process is still alive; poll the job until it exits or reports "
            "a terminal stage"
        ),
        "launcher_still_alive": (
            "The process that persisted this intent is still alive; a retry from that client is "
            "the shortest route"
        ),
        "within_startup_window": (
            "The intent is younger than the startup window; poll again after the grace period "
            "before concluding it is stuck"
        ),
    }.get(
        reason,
        "Poll the job; while a recorded process identity is alive or unreadable no action can "
        "prove the intent stopped",
    )
    return {
        "job_id": job_id,
        "state": "protected",
        "reason": reason,
        "detail": {
            key: stalled.get(key)
            for key in (
                "stage",
                "age_seconds",
                "grace_seconds",
                "runner",
                "runner_observed",
                "launcher",
                "observed",
            )
            if stalled.get(key) is not None
        },
        "next_step": next_step,
    }
