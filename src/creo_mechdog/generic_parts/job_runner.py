"""Generic job cancellation, watchdog execution and job runner (DEV-142)."""

from __future__ import annotations

from pathlib import Path


def _gb():
    from creo_mechdog import generic_bridge

    return generic_bridge


def _live_job_owners(job_id: str, manifest: dict, directory: Path) -> list[dict]:
    """Recorded runner/worker pids of this job that are provably still alive."""
    candidates: list[tuple[str, object, object]] = []
    runner_id = manifest.get("runner_identity")
    runner_id_pid = runner_id.get("pid") if isinstance(runner_id, dict) else None
    if isinstance(runner_id_pid, int) and not isinstance(runner_id_pid, bool) and runner_id_pid > 0:
        candidates.append(("runner_identity", runner_id_pid, runner_id))
    manifest_pid = manifest.get("runner_pid")
    if manifest_pid != runner_id_pid or runner_id is None:
        candidates.append(("job_runner", manifest_pid, None))
    claim = _gb().bridge.channel_claim()
    if claim.get("job_id") == job_id:
        claim_pid = claim.get("runner_pid")
        if claim_pid != runner_id_pid or runner_id is None:
            candidates.append(("channel_runner", claim_pid, None))
    owner_file = directory / "native_owner.json"
    owner_record = None
    if owner_file.is_file():
        try:
            owner_record = _gb().bridge.read_json(owner_file)
        except (OSError, ValueError):
            owner_record = None
    worker_pid = (
        owner_record.get("pid")
        if isinstance(owner_record, dict)
        else _gb()._worker_owner_pid(directory)
    )
    candidates.append(("native_worker", worker_pid, owner_record))
    alive = []
    seen_pids: set[int] = set()
    for role, pid, identity in candidates:
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0 or pid in seen_pids:
            continue
        seen_pids.add(pid)
        id_alive = _gb()._identity_alive(identity)
        is_alive = id_alive if id_alive is not None else _gb().bridge._pid_alive(pid)
        if is_alive:
            alive.append({"role": role, "pid": pid})
    return alive


def _release_readonly_reservation(
    job_id: str, manifest: dict, request: dict, *, stop_confirmed: bool = False
) -> dict:
    """Retire a read-only job's model reservation without native work (BUG-149).

    A read-only plan is admitted only with inspection operations, so it can
    change neither geometry nor the revision nor the saved file. A model that
    still names such a job as ``pending_job`` therefore has nothing to
    reconcile: the job's own outcome may be unknown, but the model's is not.
    Only the model record changes - the reservation is cleared and a status the
    read-only job itself set to ``unknown_outcome`` goes back to ``ready`` - and
    only when no recorded runner or worker of that job is alive. A live owner
    keeps the reservation, because it may still be about to write the record.
    ``stop_confirmed`` is the caller's own proof (a successful tree kill) and
    replaces the probe, whose answer can lag that kill by a moment.
    """
    model_id = manifest.get("model_id") or (request.get("model") or {}).get("model_id")
    base: dict = {"job_id": job_id, "model_id": model_id, "readonly": True}
    if not isinstance(model_id, str) or not _gb().bridge.JOB_ID.fullmatch(model_id):
        return {**base, "released": False, "reason": "model_id_unavailable"}
    alive = (
        []
        if stop_confirmed
        else _gb()._live_job_owners(job_id, manifest, _gb().bridge.job_path(job_id))
    )
    if alive:
        return {
            **base,
            "released": False,
            "reason": "runner_or_worker_still_alive",
            "owners": alive,
        }
    try:
        record = _gb().model_info(model_id)
    except (OSError, ValueError) as exc:
        return {**base, "released": False, "reason": "model_record_unreadable", "error": str(exc)}
    if record.get("pending_job") != job_id:
        return {
            **base,
            "released": False,
            "reason": "model_does_not_hold_this_job",
            "pending_job": record.get("pending_job"),
        }
    previous = record.get("status")
    record["pending_job"] = None
    if previous == "unknown_outcome":
        # The read-only job cannot have produced that uncertainty about the
        # model; it only ever marked it while its own query was unresolved.
        record["status"] = "ready"
    record["updated_at"] = _gb().bridge.now()
    _gb().model_registry.write_model(_gb().model_path(model_id), record)
    return {
        **base,
        "released": True,
        "previous_model_status": previous,
        "model_status": record["status"],
        "revision": record.get("revision"),
    }


def _probe_toolkit_lock_free(*, timeout_seconds: float = 2.0) -> dict:
    """FEAT-021: non-blocking probe confirming toolkit.lock is released after termination."""
    from creo_mechdog.lock_files import open_lock_file

    deadline = _gb().time.monotonic() + max(0.0, float(timeout_seconds))
    lock_path = _gb().bridge.ROOT / "toolkit.lock"
    attempts = 0
    last_error: str | None = None
    while True:
        attempts += 1
        try:
            if not lock_path.exists():
                return {"free": True, "attempts": attempts, "lock_file_present": False}
            with open_lock_file(lock_path) as handle:
                if _gb().os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    try:
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            return {"free": True, "attempts": attempts, "lock_file_present": True}
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            if _gb().time.monotonic() >= deadline:
                return {
                    "free": False,
                    "attempts": attempts,
                    "lock_file_present": lock_path.exists(),
                    "error": last_error,
                }
            _gb().time.sleep(0.05)


def cancel_job(
    job_id: str,
    *,
    auto_recover: bool = False,
    reason: str | None = None,
) -> dict:
    """Cancel a queued/running job. Cancellation is not a rollback.

    The job record is the authority: a terminal job is reported unchanged. A
    job killed after its worker started becomes ``unknown_outcome`` and keeps
    the model reservation, because geometry may already have been applied. Only
    a job killed before any worker start returns the model to its prior state.

    BUG-149: a read-only job is the exception. Its plan can only read, so it
    never applies geometry and its reservation is retired on the same call -
    including for a job that already reached a terminal status, which is the
    state a client that exited mid-query used to leave behind.
    """
    if not isinstance(job_id, str) or not _gb().bridge.JOB_ID.fullmatch(job_id):
        raise ValueError("job_id must be the 32-character id returned by a modeling tool")
    directory = _gb().bridge.job_path(job_id)
    manifest_file = directory / "job.json"
    if not manifest_file.is_file():
        raise ValueError(f"Unknown job_id {job_id}; it has no job record")
    manifest = _gb().bridge.read_json(manifest_file)
    status = manifest.get("status")
    request = _gb()._job_request(directory)
    readonly = _gb()._job_readonly(manifest, request)
    if status in _gb().CANCEL_TERMINAL_STATUSES:
        result = {
            "job_id": job_id,
            "status": status,
            "cancelled": False,
            "message": "Job already reached a terminal status; nothing was cancelled",
        }
        if readonly:
            # BUG-149: the caller's model may still be locked by a read-only job
            # that ended while nobody could release it. Reporting "nothing to
            # cancel" without naming that exit is what made the state permanent.
            release = _gb()._release_readonly_reservation(job_id, manifest, request)
            result["readonly_release"] = release
            if release.get("released"):
                result["model_id"] = release.get("model_id")
                result["model_status"] = release.get("model_status")
                result["message"] = (
                    "Job already reached a terminal status; it was read-only, so its model "
                    "reservation was retired without native work"
                )
                result["next_steps"] = [
                    "The model is reusable; re-run the read-only query when ready"
                ]
            elif release.get("reason") != "model_does_not_hold_this_job":
                result["next_steps"] = [
                    "creo_inspect_model: read pending_job and the job's recorded owners",
                    "Retry creo_cancel_job once no runner or worker of that job is alive",
                ]
        return result
    if status not in _gb().CANCEL_ACTIVE_STATUSES:
        raise ValueError(f"Job status {status!r} is not cancellable")
    requested_at = _gb().bridge.now()
    manifest["cancel_requested_at"] = requested_at
    _gb().bridge.write_json(manifest_file, manifest, durable=True)
    claim = _gb().bridge.channel_claim()
    runner_id = manifest.get("runner_identity")
    runner_pid = runner_id.get("pid") if isinstance(runner_id, dict) else None
    if isinstance(runner_pid, bool) or not isinstance(runner_pid, int) or runner_pid <= 0:
        runner_pid = manifest.get("runner_pid")
    if (
        isinstance(runner_pid, bool) or not isinstance(runner_pid, int) or runner_pid <= 0
    ) and claim.get("job_id") == job_id:
        runner_pid = claim.get("runner_pid")
    if isinstance(runner_pid, bool) or not isinstance(runner_pid, int) or runner_pid <= 0:
        runner_pid = None
    has_native_artifacts = any(
        (directory / name).exists()
        for name in ("native_owner.json", "native_checkpoint.json", "native_result.json")
    )
    started = bool(manifest.get("worker_started")) or has_native_artifacts
    termination = _gb()._terminate_process_tree(runner_pid)
    worker_pid = _gb()._worker_owner_pid(directory)
    if worker_pid is not None and worker_pid != runner_pid and _gb().bridge._pid_alive(worker_pid):
        termination["worker_termination"] = _gb()._terminate_process_tree(worker_pid)
    daemon_termination = None
    if started:
        from creo_mechdog import worker_daemon

        daemon_termination = worker_daemon.terminate_active_daemon(
            root=_gb().bridge.ROOT,
            reason=reason or "job_cancelled",
        )
        if daemon_termination.get("terminated") or daemon_termination.get("state_cleared"):
            termination["daemon_termination"] = daemon_termination
    confirmed = termination.get("returncode") == 0 or runner_pid is None
    if not confirmed and _gb().os.name == "nt" and termination.get("returncode") == 128:
        if not _gb()._live_job_owners(job_id, manifest, directory):
            confirmed = True
            termination["already_exited"] = True
    if readonly and runner_pid is None:
        # A missing runner pid is not evidence that the runner stopped. The
        # read-only release below is metadata-only, so it may only run on the
        # same positive evidence that nothing of this job is still alive.
        confirmed = not _gb()._live_job_owners(job_id, manifest, directory)
    # The runner is the only writer of a terminal job record; re-read it so a job
    # that finished between the check and the kill keeps its real outcome.
    latest = _gb().bridge.read_json(manifest_file)
    if latest.get("status") in _gb().CANCEL_TERMINAL_STATUSES:
        return {
            "job_id": job_id,
            "status": latest["status"],
            "cancelled": False,
            "termination": termination,
            "message": "Job finished before the cancellation took effect; inspect its result",
        }
    if not confirmed:
        manifest["stage"] = "cancel_requested"
        _gb().bridge.write_json(manifest_file, manifest, durable=True)
        return {
            "job_id": job_id,
            "status": status,
            "cancelled": False,
            "cancel_requested_at": requested_at,
            "termination": termination,
            "message": (
                "Cancellation was recorded but the runner could not be terminated; "
                "poll the job or stop the process before retrying"
            ),
        }
    outcome = "unknown_outcome" if started else "cancelled"
    finished = _gb().bridge.now()
    geometry_may_have_changed = started and not readonly
    manifest.update(
        status=outcome,
        stage="cancel_unconfirmed" if started else "cancelled_before_worker",
        finished_at=finished,
        cancelled_at=finished,
        message=(
            "Cancelled after the native worker started. The plan was read-only, so no "
            "geometry, revision or saved file changed and the model reservation was retired; "
            "only the query result is unknown."
            if readonly and started
            else "Cancelled after the native worker started; geometry may already have been applied. "
            "Inspect the model, then finish with creo_session_status and creo_reconcile_model."
            if started
            else "Cancelled before any native worker started; no geometry was submitted."
        ),
        cancellation={
            "requested_at": requested_at,
            "runner_pid": runner_pid,
            "worker_started": started,
            "readonly": readonly,
            "geometry_may_have_changed": geometry_may_have_changed,
            "auto_recover": bool(auto_recover),
            **({"reason": reason} if reason else {}),
            "termination": termination,
        },
    )
    _gb().bridge.write_json(manifest_file, manifest, durable=True)
    if outcome == "unknown_outcome":
        from creo_mechdog import flight_recorder

        flight_recorder.record_event(
            phase="job_cancelled_unknown_outcome",
            job_id=job_id,
            model_id=manifest.get("model_id"),
            operation="cancel_job",
            process_state="unknown_outcome",
            note=manifest.get("message"),
        )
        flight_recorder.dump_job_timeline(
            directory,
            job_id=job_id,
            model_id=manifest.get("model_id"),
            status="unknown_outcome",
            reason="cancelled_after_worker_started",
        )
    channel_claim_cleared = False
    if termination.get("returncode") == 0 or confirmed:
        _gb().bridge.clear_channel_claim(job_id)
        channel_claim_cleared = True
    lock_probe = _probe_toolkit_lock_free(timeout_seconds=2.0 if confirmed else 0.0)
    if not started:
        # BUG-120/D4.4: a job cancelled before any worker existed cannot have opened a
        # panel, so its reserve is retired on that positive evidence. A job killed
        # after the worker started keeps the guard: the dialog may still be open.
        _gb()._retire_panel_guard_for_cancel(job_id)
    model_id = manifest.get("model_id") or (request.get("model") or {}).get("model_id")
    model_status = None
    release = None
    auto_reconciled = False
    auto_reconcile_action: str | None = None
    if isinstance(model_id, str) and _gb().bridge.JOB_ID.fullmatch(model_id):
        if readonly:
            # BUG-149: read-only work cannot leave a model that needs recovery,
            # so the reservation goes now instead of becoming a dead end. A
            # confirmed tree kill already proves the owner stopped.
            release = _gb()._release_readonly_reservation(
                job_id,
                manifest,
                request,
                stop_confirmed=termination.get("returncode") == 0,
            )
            model_status = release.get("model_status")
            auto_reconciled = bool(release.get("released"))
            if auto_reconciled:
                auto_reconcile_action = "readonly_release"
        else:
            try:
                record = _gb().model_info(model_id)
            except (OSError, ValueError):
                record = None
            if record is not None and record.get("pending_job") == job_id:
                if started:
                    # FEAT-021: controlled auto_recover retires reservation only when
                    # provably safe (brand-new unsaved model revision==0, or no native
                    # artifacts written). Existing models with native activity remain
                    # fail-closed in unknown_outcome for explicit creo_reconcile_model.
                    if (
                        auto_recover
                        and lock_probe.get("free")
                        and request.get("new")
                        and int(record.get("revision") or 0) == 0
                    ):
                        record["pending_job"] = None
                        record["status"] = "failed"
                        auto_reconciled = True
                        auto_reconcile_action = "abandon_new"
                    elif auto_recover and lock_probe.get("free") and not has_native_artifacts:
                        record["pending_job"] = None
                        record["status"] = "ready"
                        auto_reconciled = True
                        auto_reconcile_action = "ack_no_mutation"
                    else:
                        record["status"] = "unknown_outcome"
                        if auto_recover:
                            auto_reconcile_action = "reconcile_required"
                else:
                    record["pending_job"] = None
                    record["status"] = "failed" if request.get("new") else "ready"
                    auto_reconciled = True
                    auto_reconcile_action = "cancelled_before_worker"
                record["updated_at"] = finished
                _gb().model_registry.write_model(_gb().model_path(model_id), record)
                model_status = record["status"]
    channel_recovery = {
        "channel_claim_cleared": channel_claim_cleared,
        "toolkit_lock_free": bool(lock_probe.get("free")),
        "lock_probe": lock_probe,
        "daemon_terminated": bool(daemon_termination and daemon_termination.get("terminated")),
        "auto_recover_requested": bool(auto_recover),
        "auto_reconciled": auto_reconciled,
        "auto_reconcile_action": auto_reconcile_action,
        "channel_ready_for_next_job": bool(channel_claim_cleared and lock_probe.get("free")),
    }
    result = {
        "job_id": job_id,
        "status": outcome,
        "cancelled": True,
        "model_id": model_id,
        "model_status": model_status,
        "worker_started": started,
        "readonly": readonly,
        "geometry_may_have_changed": geometry_may_have_changed,
        "termination": termination,
        "channel_recovery": channel_recovery,
        "next_steps": (
            ["The model is reusable; re-run the read-only query when ready"]
            if readonly
            else [
                "New unsaved model reservation was retired (abandon_new); submit a new plan when ready"
            ]
            if auto_reconciled and auto_reconcile_action == "abandon_new"
            else ["Model reservation was retired (ack_no_mutation); submit a new plan when ready"]
            if auto_reconciled and auto_reconcile_action == "ack_no_mutation"
            else [
                "creo_session_status: confirm the live model state",
                "creo_reconcile_model: inspect and resolve the unknown outcome",
            ]
            if started
            else ["The model is reusable; submit a new plan when ready"]
        ),
    }
    if release is not None:
        result["readonly_release"] = release
    return result


def _run_worker_with_watchdog(
    exe: Path, directory: Path, request: dict, manifest: dict, log
) -> int:
    """Run the native worker under the job budget and the stall watchdog."""
    from creo_mechdog import flight_recorder

    budget = _gb().job_timeout_seconds(request)
    stall = _gb().stall_watchdog_seconds()
    stop = _gb().threading.Event()
    stall_state: dict = {}
    watcher = None
    job_id = manifest.get("job_id") or directory.name
    model_obj = request.get("model") if isinstance(request, dict) else None
    model_id = model_obj.get("model_id") if isinstance(model_obj, dict) else None
    exec_mode = "unknown"
    t0 = _gb().time.monotonic()
    flight_recorder.record_event(
        phase="worker_start",
        job_id=job_id,
        model_id=model_id,
        operation="execute_plan",
        process_state="starting",
    )
    if stall:
        watcher = _gb().threading.Thread(
            target=_gb()._watch_worker_log,
            args=(directory, stop, stall_state),
            kwargs={"request": request, "job_deadline_at": _gb().time.monotonic() + budget},
            name="creo-worker-watchdog",
            daemon=True,
        )
        watcher.start()
    try:
        from creo_mechdog import worker_daemon

        daemon_rc = worker_daemon.run_generic_via_daemon(exe, directory, request)
        if daemon_rc is not None:
            exec_mode = "warm_daemon"
            returncode = daemon_rc
        else:
            exec_mode = "cold_worker"
            proc = _gb().subprocess.run(
                [str(exe), "generic", str(directory)],
                cwd=directory,
                env=_gb().bridge.native_environment(),
                stdout=log,
                stderr=_gb().subprocess.STDOUT,
                timeout=budget,
                creationflags=_gb().bridge.HIDDEN,
            )
            returncode = proc.returncode
    except _gb().subprocess.TimeoutExpired:
        flight_recorder.record_event(
            phase="worker_timeout",
            job_id=job_id,
            model_id=model_id,
            operation="execute_plan",
            duration_ms=(_gb().time.monotonic() - t0) * 1000.0,
            daemon_state=exec_mode,
            process_state="timeout",
            note=f"budget_s={budget}",
        )
        raise
    finally:
        stop.set()
        if watcher is not None:
            watcher.join(timeout=_gb().TERMINATION_SECONDS)
    elapsed_ms = (_gb().time.monotonic() - t0) * 1000.0
    if stall_state.get("stalled"):
        # The watcher keeps its own monotonic clock in this state; only measured
        # facts belong in the job evidence a client reads.
        stall_state.pop("last_growth", None)
        manifest["stall_watchdog"] = stall_state
        flight_recorder.record_event(
            phase="worker_stalled",
            job_id=job_id,
            model_id=model_id,
            operation="execute_plan",
            duration_ms=elapsed_ms,
            daemon_state=exec_mode,
            process_state="stalled",
            note=str(stall_state.get("source") or "stall_watchdog"),
        )
        raise _gb().WorkerStalled(str(stall_state.get("message")))
    flight_recorder.record_event(
        phase="worker_done",
        job_id=job_id,
        model_id=model_id,
        operation="execute_plan",
        duration_ms=elapsed_ms,
        returncode=returncode,
        daemon_state=exec_mode,
        process_state="exited",
    )
    return returncode


def _watch_worker_log(
    directory: Path,
    stop: _gb().threading.Event,
    state: dict,
    *,
    request: dict | None = None,
    job_deadline_at: float | None = None,
) -> None:
    """Kill a native worker whose log stopped growing for the stall budget.

    The worker records its pid in ``native_owner.json`` before it opens Creo, so
    a log that goes silent can be attributed to a live process instead of
    waiting for the much larger job budget. Without a recorded pid nothing is
    killed; the job budget remains the backstop.

    BUG-120/D4.3: a panel wait legitimately writes no ``worker.log`` bytes. Only a
    marker that names this job, nonce and profile, advances its ``seq`` and names a
    trusted phase replaces the stall budget — with a phase deadline measured from
    this watcher's own clock, never from the sidecar and never past the job budget.
    """
    budget = _gb().stall_watchdog_seconds()
    phase_budget = _gb().panel_phase_seconds()
    last_size = 0
    last_worker = 0
    last_native = 0
    last_growth = _gb().time.monotonic()
    last_growth_source = None
    identity = _gb()._panel_wait_identity(request)
    state.setdefault("last_growth", last_growth)
    while not stop.wait(_gb().WORKER_POLL_SECONDS):
        now = _gb().time.monotonic()
        try:
            worker_bytes = (directory / "worker.log").stat().st_size
        except OSError:
            worker_bytes = 0
        try:
            native_bytes = (directory / "native.log").stat().st_size
        except OSError:
            native_bytes = 0
        # BUG-157: the native executor writes its phase/progress log to
        # native.log; worker.log only carries stdout/stderr. Watching worker.log
        # alone read 0 bytes for the whole run and killed healthy long jobs.
        size = max(worker_bytes, native_bytes)
        state["worker_log_bytes"] = worker_bytes
        state["native_log_bytes"] = native_bytes
        if size > last_size:
            last_size = size
            last_growth = now
            worker_grew = worker_bytes > last_worker
            native_grew = native_bytes > last_native
            last_growth_source = (
                "both"
                if worker_grew and native_grew
                else "native.log"
                if native_grew
                else "worker.log"
                if worker_grew
                else None
            )
        last_worker = worker_bytes
        last_native = native_bytes
        state["last_growth"] = last_growth
        state["last_growth_source"] = last_growth_source
        record = None
        if identity is not None:
            candidate = _gb().panel_wait.read_marker(directory / _gb().panel_wait.WAIT_FILE)
            if _gb().panel_wait.matches(candidate, **identity):
                record = candidate
        verdict = _gb().panel_wait.tick(
            state,
            record,
            now,
            stall_budget=budget,
            phase_budget=phase_budget,
            job_deadline_at=job_deadline_at,
        )
        if verdict["action"] == "continue":
            continue
        reason = verdict["reason"]
        termination = _gb()._terminate_process_tree(_gb()._worker_owner_pid(directory))
        evidence = verdict.get("evidence") or {}
        if reason == "stall":
            state.update(
                stalled=True,
                budget_seconds=budget,
                silent_seconds=evidence.get("silent_seconds"),
                log_bytes=last_size,
                worker_log_bytes=state.get("worker_log_bytes"),
                native_log_bytes=state.get("native_log_bytes"),
                last_growth_source=state.get("last_growth_source"),
                source="generic_stall_seconds",
                termination=termination,
                message=(
                    f"Worker and native logs stopped growing for {evidence.get('silent_seconds')} s "
                    f"(budget {budget} s); the worker was terminated and the outcome is unknown. "
                    "Inspect the model and finish with creo_reconcile_model"
                ),
            )
        else:
            state.update(
                stalled=True,
                source="generic_panel_phase_seconds"
                if reason == "panel_phase_deadline"
                else "job_timeout_seconds",
                wait_evidence=evidence,
                termination=termination,
                message=(
                    "The resident panel wait did not finish within its "
                    f"{'phase' if reason == 'panel_phase_deadline' else 'job'} budget "
                    f"({evidence}); the worker was terminated and the outcome is unknown. "
                    "The panel is not proven closed: confirm it in Creo before resolving the "
                    "model with creo_reconcile_model"
                ),
            )
            if reason == "panel_phase_deadline":
                state["budget_seconds"] = phase_budget
        return


def failed_model_status(request: dict, result: dict, model: dict) -> str:
    """Registry status after a failed native job (BUG-105).

    Only positive evidence keeps the model ready: a read-only job, a verified
    rollback, or the native executor's "no operation was dispatched" marker.
    Every other failure (partially dispatched plan, missing rollback evidence)
    stays ``failed`` and must be resolved through ``creo_reconcile_model``. A
    model without a checkpoint has nothing to fall back to and also fails.
    """
    from creo_mechdog.results.errors import is_preflight_guard_rejection

    if not model.get("part_file"):
        return "failed"
    if (
        request.get("readonly")
        or result.get("rollback_succeeded")
        or result.get("model_unchanged") is True
        or is_preflight_guard_rejection(result)
    ):
        return "ready"
    return "failed"


def run_generic_job(job_id: str, manifest: dict):
    directory = _gb().bridge.job_path(job_id)
    request = _gb().bridge.read_json(directory / "request.json")
    model = request["model"]
    path = _gb().model_path(model["model_id"])
    # BUG-149: a read-only plan can only inspect, so no failure of it may ever
    # leave the model in a state that needs reconciliation. ``admitted_status``
    # is the status admission proved (ready for an existing model); the job's
    # own outcome still records that the query did not deliver.
    readonly = request.get("readonly") is True
    admitted_status = model.get("status") or "ready"
    # Pre-job verified state snapshot for the bounded component change
    # summary, captured BEFORE the worker can mutate the control record, and
    # ONLY when the request actually targets components — plain part jobs
    # never touch the alias/inspection sidecars. A read failure is recorded
    # and later degrades the summary to status=unavailable; it never affects
    # the native run or the confirmed terminal state.
    prior_state = {"aliases": None, "inspection": None, "error": None}
    if any(op.get("op") in _gb().component_changes.CHANGE_OPS for op in request["operations"]):
        try:
            prior = _gb().model_registry.read_control(path)
        except (OSError, ValueError):
            # Seed/recovery fixtures may run without a persisted control
            # record; fall back to the request view (which may carry detail
            # references instead of payloads).
            prior = model
        try:
            prior_state["aliases"] = _gb().model_registry.aliases_of(prior)
            prior_state["inspection"] = _gb().model_registry.inspection_of(prior)
        except Exception as exc:  # noqa: BLE001 - summary-only read failure
            prior_state["error"] = exc
    from creo_mechdog import flight_recorder

    result_aliases = None
    result_inspection = None
    result = None
    worker_started = False
    returncode = None
    abnormal_reason: str | None = None
    job_t0 = _gb().time.monotonic()
    try:
        with _gb().bridge.toolkit_lock(
            wait_seconds=120, operation="execute_plan", job_id=job_id, model_id=model["model_id"]
        ):
            flight_recorder.record_event(
                phase="channel_acquired",
                job_id=job_id,
                model_id=model.get("model_id"),
                operation="execute_plan",
                process_state="running",
            )
            try:
                manifest.update(
                    status="running",
                    stage="building_worker",
                    started_at=_gb().bridge.now(),
                    worker_started=False,
                )
                _gb().bridge.write_json(directory / "job.json", manifest)
                exe = _gb().bridge.build_native()
                manifest["stage"] = "executing_feature_plan"
                _gb().bridge.write_json(directory / "job.json", manifest)
                with (directory / "worker.log").open("wb") as log:
                    worker_started = True
                    manifest["worker_started"] = True
                    _gb().bridge.write_json(directory / "job.json", manifest)
                    returncode = _gb()._run_worker_with_watchdog(
                        exe, directory, request, manifest, log
                    )
                result_file = directory / "native_result.json"
                if not result_file.exists():
                    manifest.update(
                        status="unknown_outcome",
                        message=(
                            f"Native worker exited {returncode} without a result. The plan was "
                            "read-only, so nothing about the model changed and the model stays "
                            "reusable; only this query's result is unknown"
                            if readonly
                            else f"Native worker exited {returncode} without a result; inspect Creo before retrying"
                        ),
                    )
                    model["status"] = admitted_status if readonly else "unknown_outcome"
                    abnormal_reason = "missing_native_result"
                    flight_recorder.record_event(
                        phase="job_unknown_outcome",
                        job_id=job_id,
                        model_id=model.get("model_id"),
                        operation="execute_plan",
                        returncode=returncode,
                        process_state="unknown_outcome",
                        note="missing_native_result",
                    )
                else:
                    result = _gb().operation_results.annotate_native_result(
                        _gb().bridge.read_json(result_file),
                        readonly=request["readonly"],
                        inputs=request["operations"],
                        is_new_model=bool(request.get("new")),
                    )
                    # FEAT-170: propagate plan-level mirror expansion metadata onto
                    # each expanded op and job summary, and bubble BUG-294 analytic
                    # plane reuse warnings into top-level warnings.
                    _gb().operation_results.annotate_mirror_expansion(
                        result, request.get("mirror_adaptation")
                    )
                    _gb().operation_results.annotate_plane_reuse_warnings(result)
                    # FEAT-179: the native interference report only carries copy
                    # names and component paths; project the managed business
                    # identity onto each pair here so creo_check_interference
                    # and creo_execute_plan + creo_get_job read the same
                    # decorated result.
                    from creo_mechdog import component_identity

                    for entry in result.get("operations") or []:
                        if (
                            isinstance(entry, dict)
                            and entry.get("op") == "check_interference"
                            and isinstance(entry.get("interferences"), list)
                        ):
                            entry["interferences"] = component_identity.decorate_interference_parts(
                                model, entry["interferences"]
                            )
                    if isinstance(result.get("name_conflict"), dict) or isinstance(
                        result.get("replaced_existing"), dict
                    ):
                        target_name = str(model.get("model_name") or "").lower()
                        current_id = str(model.get("model_id") or "")
                        reg_matches: list[dict] = []
                        if target_name and _gb().MODELS.is_dir():

                            def _safe_mtime(p: Path) -> float:
                                try:
                                    return p.stat().st_mtime
                                except OSError:
                                    return 0.0

                            for reg_path in sorted(
                                _gb().MODELS.glob("*/model.json"),
                                key=_safe_mtime,
                                reverse=True,
                            ):
                                try:
                                    rec = _gb().bridge.read_json(reg_path)
                                except Exception:
                                    continue
                                if (
                                    isinstance(rec, dict)
                                    and str(rec.get("model_name") or "").lower() == target_name
                                    and str(rec.get("model_id") or "") != current_id
                                ):
                                    reg_matches.append(
                                        {
                                            "model_id": rec.get("model_id"),
                                            "status": rec.get("status"),
                                            "updated_at": rec.get("updated_at")
                                            or rec.get("created_at"),
                                            "last_job": rec.get("last_job"),
                                        }
                                    )
                                    if len(reg_matches) >= 5:
                                        break
                        _gb().operation_results.annotate_name_conflict_registry(
                            result, registry_matches=reg_matches
                        )
                    # BUG-120/D4.4: a confirmed panel exit is the only result-side
                    # evidence that frees the session guard.
                    _gb()._retire_panel_guard_after_result(job_id, result)
                    # BUG-120/D5: a resident-panel run is only successful when its
                    # exit was observed and the product is this run's. The projection
                    # also downgrades a claimed tree completion.
                    from creo_mechdog import panel_receipt

                    panel_receipt.annotate(
                        result,
                        admission=request.get("panel_admission"),
                        inputs=request["operations"],
                        prior_inspection=prior_state.get("inspection"),
                        route=next(
                            (
                                op.get("creation_route")
                                for op in request["operations"]
                                if op.get("op") == "surface_loft"
                            ),
                            None,
                        ),
                    )
                    # FEAT-052: project the native recolor block into the
                    # stable result shape (missing fields stay unknown and are
                    # never fabricated).
                    from creo_mechdog import appearance

                    appearance.annotate_recolor(result)
                    # FEAT-058: publish the planar wall verdict (feature
                    # identity, dimension count, signed frame envelope) on the
                    # result the client polls, because the tool returns the
                    # queued job rather than the finished one.
                    from creo_mechdog import native_planar_wall

                    native_planar_wall.annotate_result(result)
                    # FEAT-039/W01: publish the endpoint weld receipt per sketch
                    # operation; it is computed from the requested geometry and
                    # never claims the kernel welded anything.
                    from creo_mechdog import endpoint_welding

                    endpoint_welding.annotate_result(result, request["operations"])
                    # Shared preview projection (T07): raw capture codes live on
                    # the result, a failed image stays a failed image, and the
                    # model save/revision outcome is never altered by it.
                    from creo_mechdog import preview

                    preview.apply_preview_projection(result, directory=directory)
                    # BUG-020: Creo writes <model>__out.log.N next to STEP/IGES
                    # output. Move only this job's log excerpts into
                    # output/diagnostics and report both lists.
                    from creo_mechdog import export_artifacts

                    export_artifacts.apply(result, directory, request["operations"])
                    if result.get("success") and any(
                        op.get("op") == "export" and op.get("format") == "native_bundle"
                        for op in request["operations"]
                    ):
                        from creo_mechdog.assembly_bundle import create_bundle

                        try:
                            result["native_bundle"] = create_bundle(
                                model,
                                result.get("inspection", {}),
                                directory / "output",
                                path / "output",
                            )
                        except (OSError, ValueError) as exc:
                            result["success"] = False
                            result["message"] = f"native_bundle failed: {exc}"
                    result_aliases = result.get("aliases")
                    result_inspection = result.get("inspection")
                    # Job manifests keep only summaries and controlled references;
                    # a repeated full-payload result would regrow the read budget
                    # problem inside job.json (BUG-077).
                    _gb().model_registry.split_job_result(result, directory)
                    manifest["result"] = result
                    if request.get("loft_seed"):
                        from creo_mechdog import seed_compatibility

                        evidence = seed_compatibility.observe_load(request, result, job_id)
                        result["seed_load_evidence"] = evidence
                        if isinstance(evidence, dict) and evidence.get("status") == "load_failed":
                            # Keep the native wording and add the seed identity,
                            # stage and session release behind it.
                            result["native_message"] = result.get("message")
                            result["message"] = seed_compatibility.load_failure_message(result)
                    if -97 in (
                        result.get("toolkit_code"),
                        result.get("disconnect_code"),
                        result.get("rollback_code"),
                    ):
                        result["session_stop_required"] = True
                        _gb().bridge.record_channel_health(
                            False,
                            toolkit_code=-97,
                            connection_state="communication_failure",
                            job_id=job_id,
                        )
                    if result.get("panel_execution_unconfirmed") is True:
                        # BUG-120: a panel can exit without confirming the
                        # requested operation, even if transport and save
                        # delivery look successful. Keep the reservation until
                        # a human reconciles the actual Creo model.
                        manifest.update(
                            status="unknown_outcome",
                            message=(
                                "Native panel exit and requested operation were not confirmed; "
                                "inspect Creo and the checkpoint before recovery"
                            ),
                        )
                        model["status"] = "unknown_outcome"
                        abnormal_reason = "panel_execution_unconfirmed"
                        flight_recorder.record_event(
                            phase="job_unknown_outcome",
                            job_id=job_id,
                            model_id=model.get("model_id"),
                            operation="execute_plan",
                            returncode=returncode,
                            toolkit_code=result.get("toolkit_code")
                            if isinstance(result.get("toolkit_code"), int)
                            else None,
                            process_state="unknown_outcome",
                            note="panel_execution_unconfirmed",
                        )
                    elif (
                        result.get("session_stop_required") is True
                        or result.get("disconnect_code") not in (None, 0)
                        or result.get("delivery_complete") is False
                    ):
                        manifest.update(
                            status="unknown_outcome",
                            message=(
                                "Native finalization was not confirmed. The plan was read-only, "
                                "so the model itself is unchanged and stays reusable; only this "
                                "query's result is unknown"
                                if readonly
                                else "Native finalization was not confirmed; preserve saved files and inspect the checkpoint"
                            ),
                        )
                        model["status"] = admitted_status if readonly else "unknown_outcome"
                        abnormal_reason = "finalization_unconfirmed"
                        flight_recorder.record_event(
                            phase="job_unknown_outcome",
                            job_id=job_id,
                            model_id=model.get("model_id"),
                            operation="execute_plan",
                            returncode=returncode,
                            toolkit_code=result.get("toolkit_code")
                            if isinstance(result.get("toolkit_code"), int)
                            else None,
                            process_state="unknown_outcome",
                            note=f"disconnect_code={result.get('disconnect_code')}",
                        )
                    elif returncode == 0 and result.get("success"):
                        job_verify_mode = request.get("verify_mode", "final_reload")
                        result.setdefault("verify_mode", job_verify_mode)
                        is_memory_only = not request["readonly"] and job_verify_mode == "memory"
                        if (
                            not request["readonly"]
                            and not is_memory_only
                            and not result.get("saved_file_reloaded_and_verified")
                        ):
                            raise RuntimeError("Saved model was not verified")
                        if is_memory_only:
                            result["verify_mode"] = "memory"
                            result["saved_file_reloaded_and_verified"] = False
                            raw_part = result.get("part_file")
                            if isinstance(raw_part, str) and raw_part:
                                part = Path(raw_part)
                                if (
                                    part.parent.resolve() == (path / "output").resolve()
                                    and part.is_file()
                                ):
                                    result["sha256"] = (
                                        _gb().hashlib.sha256(part.read_bytes()).hexdigest()
                                    )
                                else:
                                    result["part_file"] = model.get("part_file")
                            else:
                                result["part_file"] = model.get("part_file")
                            model["revision"] += 1
                            model.pop("snapshot_source", None)
                            model.pop("snapshot_refreshed_at", None)
                            model.update(
                                status="ready",
                                verify_mode="memory",
                                updated_at=_gb().bridge.now(),
                                last_job=job_id,
                            )
                            if result.get("part_file"):
                                model["part_file"] = result["part_file"]
                            if result.get("sha256"):
                                model["part_sha256"] = result["sha256"]
                        else:
                            raw_part = result.get("part_file")
                            is_memory_readonly = (
                                request["readonly"]
                                and model.get("verify_mode") == "memory"
                                and not model.get("part_file")
                                and not (isinstance(raw_part, str) and raw_part)
                            )
                            if is_memory_readonly:
                                result["part_file"] = None
                                result.pop("sha256", None)
                            else:
                                part = Path(result["part_file"])
                                if (
                                    part.parent.resolve() != (path / "output").resolve()
                                    or not part.is_file()
                                ):
                                    raise RuntimeError("Unexpected native output file")
                                result["sha256"] = (
                                    _gb().hashlib.sha256(part.read_bytes()).hexdigest()
                                )
                            if request["readonly"]:
                                model.update(status="ready", last_query_at=_gb().bridge.now())
                                # The result was split above; keep whichever live
                                # detail form exists under the last_live_* names.
                                model.pop("last_live_inspection", None)
                                model.pop("last_live_inspection_ref", None)
                                if "inspection" in result:
                                    model["last_live_inspection"] = result["inspection"]
                                if "inspection_ref" in result:
                                    model["last_live_inspection_ref"] = result["inspection_ref"]
                                if request.get("write_back_snapshot") is True:
                                    if is_memory_readonly:
                                        result["snapshot_write_back"] = {
                                            "applied": False,
                                            "reason": "memory_model_no_saved_baseline",
                                        }
                                    else:
                                        expected_sha = model.get("part_file") and model.get(
                                            "part_sha256"
                                        )
                                        if (
                                            isinstance(expected_sha, str)
                                            and expected_sha
                                            and expected_sha == result.get("sha256")
                                        ):
                                            live_payload = (
                                                result_inspection
                                                if isinstance(result_inspection, dict)
                                                and result_inspection
                                                else None
                                            )
                                            if (
                                                live_payload is not None
                                                or "inspection_ref" in result
                                            ):
                                                model.pop("inspection", None)
                                                model.pop("inspection_ref", None)
                                                model.pop("inspection_summary", None)
                                                if live_payload is not None:
                                                    model["inspection"] = live_payload
                                                else:
                                                    model["inspection_ref"] = result[
                                                        "inspection_ref"
                                                    ]
                                                    if "inspection_summary" in result:
                                                        model["inspection_summary"] = result[
                                                            "inspection_summary"
                                                        ]
                                                refreshed_at = _gb().bridge.now()
                                                model["snapshot_source"] = "refresh_verified"
                                                model["snapshot_refreshed_at"] = refreshed_at
                                                result["snapshot_write_back"] = {
                                                    "applied": True,
                                                    "revision": model["revision"],
                                                    "part_sha256": model["part_sha256"],
                                                    "refreshed_at": refreshed_at,
                                                }
                                            else:
                                                result["snapshot_write_back"] = {
                                                    "applied": False,
                                                    "reason": "live_inspection_unavailable",
                                                }
                                        else:
                                            result["snapshot_write_back"] = {
                                                "applied": False,
                                                "reason": "part_sha256_mismatch_or_missing",
                                            }
                            else:
                                model["revision"] += 1
                                model.pop("snapshot_source", None)
                                model.pop("snapshot_refreshed_at", None)
                                model.update(
                                    status="ready",
                                    verify_mode=job_verify_mode,
                                    part_file=result["part_file"],
                                    part_sha256=result["sha256"],
                                    updated_at=_gb().bridge.now(),
                                    last_job=job_id,
                                )
                        if not request["readonly"]:
                            # Detail references come straight from the split
                            # result; stale legacy inline keys never survive an
                            # edit (BUG-077).
                            for key in _gb().model_registry.DETAIL_KEYS:
                                model.pop(key, None)
                                model.pop(f"{key}_ref", None)
                            for key in (
                                "aliases",
                                "aliases_ref",
                                "inspection",
                                "inspection_ref",
                                "inspection_summary",
                            ):
                                if key in result:
                                    model[key] = result[key]
                            # Deleted-label tombstones and the intentional
                            # suppression set are part of the model identity;
                            # a failed job never rewrites them.
                            _gb().feature_state.apply_result(model, result)
                            # FEAT-271 Task 4.1: update, preserve, or invalidate
                            # persistent quilt aliases against the reloaded inspection.
                            from creo_mechdog import quilt_aliases

                            quilt_aliases.apply_job_result(
                                model,
                                request["operations"],
                                result,
                                quilt_alias_plan=request.get("quilt_alias_plan"),
                                inspection=result_inspection,
                            )
                            # FEAT-299 Phase 2A: auto-evaluate companion Intent Card
                            # invariants on every saved/reloaded write without altering
                            # .prt bytes or compact tool count.
                            if (
                                not is_memory_only
                                and result.get("saved_file_reloaded_and_verified") is True
                                and isinstance(model.get("intent_card"), dict)
                                and model["intent_card"].get("invariants")
                            ):
                                from creo_mechdog import intent_card

                                inv_report = intent_card.evaluate_intent_invariants(
                                    model, result_inspection
                                )
                                model["intent_invariant_report"] = inv_report
                                result["intent_invariant_report"] = inv_report
                        manifest.update(
                            status="succeeded",
                            stage="verified",
                            message="General feature plan completed",
                            revision=model["revision"],
                        )
                        from creo_mechdog.capability_pages import record_session_verified_ops

                        record_session_verified_ops(
                            [
                                str(op.get("op"))
                                for op in (request.get("operations") or ())
                                if isinstance(op, dict) and op.get("op")
                            ],
                            persist=True,
                        )
                    else:
                        from creo_mechdog.reconciliation import admission_failure_message

                        model["status"] = _gb().failed_model_status(request, result, model)
                        native_message = result.get(
                            "message", f"Toolkit code {result.get('toolkit_code')}"
                        )
                        hinted = admission_failure_message(native_message)
                        loft_arc_diags = _gb()._loft_arc_failure_diagnostics(request)
                        if loft_arc_diags:
                            result["loft_arc_diagnostics"] = loft_arc_diags
                            summary_items = "; ".join(
                                f"section '{d['section']}' arc '{d['entity']}' "
                                f"(sweep={d['resolved_sweep_deg']:.1f} deg, dir={d['dir']})"
                                for d in loft_arc_diags[:4]
                            )
                            hinted = (
                                f"{hinted} Large-sweep arc(s) detected in loft section(s): "
                                f"{summary_items}. Verify dir=-1 vs dir=1 or swap "
                                "start_angle/end_angle if a shorter arc was intended."
                            )
                        if hinted != native_message:
                            result["native_message"] = native_message
                            result["message"] = hinted
                        fail_update: dict[str, object] = {"status": "failed", "message": hinted}
                        if isinstance(result.get("error_code"), str) and result["error_code"]:
                            fail_update["error_code"] = result["error_code"]
                        if isinstance(result.get("guard"), dict):
                            fail_update["guard"] = result["guard"]
                        manifest.update(**fail_update)
            except _gb().subprocess.TimeoutExpired:
                budget = _gb().job_timeout_seconds(request)
                manifest.update(
                    status="unknown_outcome" if worker_started else "failed",
                    message=(
                        f"Native worker exceeded its {budget}s budget. The plan was read-only, so "
                        "nothing about the model changed and the model stays reusable; only this "
                        "query's result is unknown. A larger timeout_seconds only raises the "
                        "upper bound of a future attempt; it is not a completion estimate"
                        if readonly
                        else f"Native worker exceeded its {budget}s budget; inspect Creo and the "
                        "native checkpoint before retrying. A larger timeout_seconds only "
                        "raises the upper bound of a future attempt; it is not a completion "
                        "estimate and never proves this attempt finished"
                    )
                    if worker_started
                    else f"Native build exceeded its {budget}s subprocess budget; inspect build logs. No native modeling worker started.",
                )
                model["status"] = (
                    admitted_status
                    if readonly
                    else "unknown_outcome"
                    if worker_started
                    else ("ready" if model.get("part_file") else "failed")
                )
                abnormal_reason = "worker_timeout"
                flight_recorder.record_event(
                    phase="job_timeout",
                    job_id=job_id,
                    model_id=model.get("model_id"),
                    operation="execute_plan",
                    duration_ms=(_gb().time.monotonic() - job_t0) * 1000.0,
                    process_state=manifest.get("status"),
                    note=f"budget_s={budget};worker_started={worker_started}",
                )
            except _gb().WorkerStalled as exc:
                # BUG-131: a silent worker is killed and reported as unknown; the
                # watchdog evidence (budget, silent seconds, log bytes) already
                # rides on the manifest so the stall is visible while polling.
                manifest.update(status="unknown_outcome", message=str(exc))
                model["status"] = admitted_status if readonly else "unknown_outcome"
                abnormal_reason = "worker_stalled"
                flight_recorder.record_event(
                    phase="job_stalled",
                    job_id=job_id,
                    model_id=model.get("model_id"),
                    operation="execute_plan",
                    duration_ms=(_gb().time.monotonic() - job_t0) * 1000.0,
                    process_state="unknown_outcome",
                    note=str(exc),
                )
            except Exception as exc:
                manifest.update(
                    status="unknown_outcome" if worker_started else "failed", message=str(exc)
                )
                model["status"] = (
                    admitted_status
                    if readonly
                    else "unknown_outcome"
                    if worker_started
                    else ("ready" if model.get("part_file") else "failed")
                )
                abnormal_reason = "job_exception"
                flight_recorder.record_event(
                    phase="job_exception",
                    job_id=job_id,
                    model_id=model.get("model_id"),
                    operation="execute_plan",
                    duration_ms=(_gb().time.monotonic() - job_t0) * 1000.0,
                    process_state=manifest.get("status"),
                    note=f"{type(exc).__name__}: {exc}",
                )
            # A killed helper or a saved checkpoint is not a confirmed operation outcome.
            # BUG-149: a read-only job has no model outcome to be uncertain about, so
            # it never keeps the reservation even when its own result is unknown.
            model["pending_job"] = (
                job_id if manifest["status"] == "unknown_outcome" and not readonly else None
            )
            model["last_job"] = job_id
            if readonly:
                model["last_read_job"] = job_id
            else:
                model["last_write_job"] = job_id
            _gb().bridge.apply_terminal_stage(manifest)
            _gb().bridge.note_native_outcome(manifest)
            _gb().bridge.record_host_release(manifest)
            _gb().bridge.record_surface_loft_runtime(manifest)
            _gb().model_registry.write_model(path, model)
    except _gb().bridge.ToolkitBusy as exc:
        # No worker ran. Never rewrite a model while another owner holds the channel.
        manifest.update(
            status="failed",
            message=str(exc),
            busy=exc.payload,
            recovery_required="Model reservation retained; inspect before recovery",
        )
        abnormal_reason = "channel_busy"
        flight_recorder.record_event(
            phase="channel_busy",
            job_id=job_id,
            model_id=model.get("model_id"),
            operation="execute_plan",
            process_state="busy",
            note=f"blocking_job_id={exc.payload.get('blocking_job_id')}",
        )
        if readonly:
            # BUG-149: the holder is another model's job (this model's reservation
            # refuses a second submission), and this job never dispatched anything,
            # so retiring its own read-only reservation cannot clobber the holder.
            manifest["readonly_release"] = _gb()._release_readonly_reservation(
                job_id, manifest, request
            )
            if manifest["readonly_release"].get("released"):
                manifest["recovery_required"] = (
                    "None: the plan was read-only and never dispatched, so its reservation "
                    "was retired"
                )
    # The summary is auxiliary: it rides on the confirmed terminal state and
    # native evidence, and a summary failure must never rewrite that state or
    # leave a persisted job stuck in running. All reads that exist ONLY for
    # the summary are failure-isolated; sidecar failures or read-budget
    # errors degrade to component_changes.status=unavailable.
    try:
        summary = _gb()._component_summary(
            request,
            manifest,
            result,
            worker_started,
            result_aliases,
            result_inspection,
            prior_state,
        )
    except Exception as exc:  # noqa: BLE001 - auxiliary path, state stays authoritative
        summary = _gb().component_changes.unavailable(exc)
    if summary is not None:
        manifest["component_changes"] = summary
    # BUG-114: publish the scoped terminal effect (managed model, component
    # bindings, external outputs) on the same result the client polls. The
    # three verdicts come from the shared decision table; the job terminal
    # status, per-operation execution statuses and the legacy rollback fields
    # are never rewritten.
    if isinstance(result, dict) and manifest["status"] in ("failed", "unknown_outcome"):
        from creo_mechdog import terminal_effect

        terminal_effect.apply_to_result(
            result,
            job_status=manifest["status"],
            is_new_model=bool(request.get("new")),
            checkpoint_present=_gb()._checkpoint_present(request),
            operations=request["operations"],
        )
    manifest["finished_at"] = _gb().bridge.now()
    flight_recorder.record_event(
        phase="job_terminal",
        job_id=job_id,
        model_id=model.get("model_id"),
        operation="execute_plan",
        duration_ms=(_gb().time.monotonic() - job_t0) * 1000.0,
        returncode=returncode,
        toolkit_code=(
            result.get("toolkit_code")
            if isinstance(result, dict) and isinstance(result.get("toolkit_code"), int)
            else None
        ),
        process_state=manifest.get("status"),
    )
    if abnormal_reason is not None or manifest.get("status") == "unknown_outcome":
        flight_recorder.dump_job_timeline(
            directory,
            job_id=job_id,
            model_id=model.get("model_id"),
            status=manifest.get("status"),
            reason=abnormal_reason or "unknown_outcome",
        )
    _gb().bridge.write_json(directory / "job.json", manifest)


def _loft_arc_failure_diagnostics(request: dict) -> list[dict]:
    """BUG-254: scan loft / loft_seed / seed_binding section sketches for >180 deg arcs on failure."""
    ops = request.get("operations")
    if not isinstance(ops, list):
        return []
    section_labels: list[str] = []
    for seed_key in ("loft_seed", "seed_binding"):
        seed_info = request.get(seed_key)
        if isinstance(seed_info, dict) and isinstance(seed_info.get("sections"), list):
            section_labels.extend(str(s) for s in seed_info["sections"] if isinstance(s, str))
    for op in ops:
        if isinstance(op, dict) and op.get("op") in ("loft", "surface_loft"):
            for s in op.get("sections") or ():
                if isinstance(s, str):
                    section_labels.append(s)
                elif isinstance(s, dict) and isinstance(s.get("label"), str):
                    section_labels.append(s["label"])
    if not section_labels:
        return []
    label_set = set(section_labels)
    section_order = {lbl: idx for idx, lbl in enumerate(section_labels)}
    diags: list[dict] = []
    for op in ops:
        if not isinstance(op, dict) or op.get("op") != "sketch":
            continue
        lbl = op.get("label")
        if not isinstance(lbl, str) or lbl not in label_set:
            continue
        for idx, ent in enumerate(op.get("entities") or ()):
            if not isinstance(ent, dict) or ent.get("type") != "arc":
                continue
            sa = ent.get("start_angle")
            ea = ent.get("end_angle")
            if not isinstance(sa, (int, float)) or not isinstance(ea, (int, float)):
                continue
            d = int(ent.get("dir", 1))
            sweep = (float(ea) - float(sa)) % 360.0 if d >= 0 else (float(sa) - float(ea)) % 360.0
            if sweep <= 1e-12:
                sweep = 360.0
            if sweep > 180.0 + 1e-6:
                diags.append(
                    {
                        "section_index": section_order.get(lbl, -1),
                        "section": lbl,
                        "entity": str(ent.get("name") or f"arc_{idx}"),
                        "dir": d,
                        "start_angle": float(sa),
                        "end_angle": float(ea),
                        "resolved_sweep_deg": round(sweep, 6),
                    }
                )
    return diags
