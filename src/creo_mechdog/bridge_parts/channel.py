"""Toolkit channel reservation and lock extracted from ``bridge.py`` (DEV-119).

A submission reserves the single Toolkit channel until its job finishes
(BUG-100/BUG-215), and every native entry passes through ``toolkit_lock``. All
storage, clock and collaborator lookups resolve through ``runtime.module`` at
call time, so ``patch.object(bridge, name)`` still reaches what this module
executes.
"""

from __future__ import annotations

import errno
import msvcrt
import os
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from creo_mechdog.bridge_runtime import BridgeRuntime
from creo_mechdog.lock_files import open_lock_file

#: Re-exported by bridge.py; read through ``runtime.module`` so a patched
#: ``bridge.CHANNEL_CLAIM_FILE`` keeps naming the file actually used.
CHANNEL_CLAIM_FILE = "toolkit-channel.json"


def toolkit_owner(runtime: BridgeRuntime) -> dict:
    """Best-effort owner snapshot; only a failed OS lock proves channel contention."""
    try:
        value = runtime.module.read_json(runtime.root / "toolkit-owner.lock")
    except (OSError, ValueError):
        return {}
    if not isinstance(value, dict):
        return {}
    return {
        key: value[key]
        for key in ("job_id", "model_id", "operation", "pid", "since")
        if key in value
    }


def channel_claim(runtime: BridgeRuntime) -> dict:
    """The accepted job currently holding the channel reservation (BUG-100)."""
    try:
        value = runtime.module.read_json(runtime.root / runtime.module.CHANNEL_CLAIM_FILE)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def admission_holder(runtime: BridgeRuntime) -> dict | None:
    """Holder a new submission must be rejected against, or None if free.

    BUG-100: submit releases the Toolkit lock before its spawned runner
    acquires the channel, so a back-to-back submission in that window used to
    be accepted and queued. The claim closes the window: any accepted-but-
    unfinished job rejects new submissions immediately. A claim is stale — and
    the channel freed — when its job already reached a terminal status or its
    runner provably died before taking the channel; the job itself keeps its
    own state for inspection either way. A claim that cannot be evaluated is
    unknown ownership and keeps blocking.
    """
    claim = channel_claim(runtime)
    if not claim:
        return None
    job_id = claim.get("job_id")
    if not isinstance(job_id, str) or not job_id:
        return {"operation": claim.get("operation") or "channel_reservation"}
    try:
        manifest = runtime.module.read_json(runtime.module.job_path(job_id) / "job.json")
        status = manifest.get("status") if isinstance(manifest, dict) else None
    except (OSError, ValueError):
        status = None
    if status is None:
        # A partially written or inaccessible manifest is not proof of release.
        return {
            "job_id": job_id,
            "model_id": claim.get("model_id"),
            "operation": claim.get("operation") or "channel_reservation",
        }
    if status not in ("queued", "running"):
        runtime.module.clear_channel_claim(job_id)
        return None
    if not runtime.module._pid_alive(claim.get("runner_pid")):
        runtime.module.clear_channel_claim(job_id)
        return None
    return {
        "job_id": job_id,
        "model_id": claim.get("model_id"),
        "operation": claim.get("operation") or "execute_plan",
    }


def write_channel_claim(
    runtime: BridgeRuntime,
    job_id: str,
    *,
    model_id: str | None = None,
    operation: str = "execute_plan",
    runner_pid: object = None,
) -> None:
    """Reserve the channel for an accepted job until its runner finishes."""
    pid = runner_pid if isinstance(runner_pid, int) else None
    runtime.module.write_json(
        runtime.root / runtime.module.CHANNEL_CLAIM_FILE,
        {
            "job_id": job_id,
            "model_id": model_id,
            "operation": operation,
            "runner_pid": pid,
            "since": runtime.module.now(),
        },
    )


def clear_channel_claim(runtime: BridgeRuntime, job_id: str) -> None:
    """Free the reservation only when it still names this job."""
    module = runtime.module
    clock = runtime.clock
    path = runtime.root / module.CHANNEL_CLAIM_FILE
    deadline = clock.monotonic() + module.JSON_UNLINK_RETRY_TIMEOUT
    delay = 0.01
    for attempt in range(1, module.JSON_UNLINK_MAX_ATTEMPTS + 1):
        # Re-check ownership before every unlink attempt so a newer job that
        # acquired the channel during backoff is never evicted.
        if channel_claim(runtime).get("job_id") != job_id:
            return
        try:
            path.unlink(missing_ok=True)
            return
        except OSError as exc:
            winerror = getattr(exc, "winerror", None)
            retryable = os.name == "nt" and winerror in (5, 32, 33)
            if retryable and winerror == 5 and module._is_readonly_file(path):
                retryable = False
            remaining = deadline - clock.monotonic()
            if not retryable or remaining <= 0 or attempt == module.JSON_UNLINK_MAX_ATTEMPTS:
                raise
            clock.sleep(min(delay, remaining))
            delay = min(delay * 2, 0.05)


def _open_toolkit_lock(runtime: BridgeRuntime, path: Path) -> BinaryIO:
    """Open via the shared lock-file discipline (BUG-057: OPEN_EXISTING, then
    CREATE_NEW, one shared-open fallback on the first-create race)."""
    return open_lock_file(path)


@contextmanager
def toolkit_lock(
    runtime: BridgeRuntime,
    wait_seconds: float = 0,
    *,
    operation: str = "native_operation",
    job_id: str | None = None,
    model_id: str | None = None,
):
    """Serialize all native calls across MCP clients and detached jobs."""
    # BUG-120/D4.4: a resident panel that may still be open holds the whole Creo
    # session, not one model. This is the single place every Toolkit entry passes,
    # so the guard is checked here as well as being advertised in status.
    from creo_mechdog import panel_session_guard

    module = runtime.module
    clock = runtime.clock
    panel_session_guard.require_clear(job_id=job_id, operation=operation, root=runtime.root)
    lock = runtime.root / "toolkit.lock"
    with module._open_toolkit_lock(lock) as f:
        # Windows byte-range locking also covers empty files; no pre-lock write.
        deadline = clock.monotonic() + wait_seconds
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    from creo_mechdog import flight_recorder

                    flight_recorder.record_event(
                        phase="channel_lock_error",
                        job_id=job_id,
                        model_id=model_id,
                        operation=operation,
                        process_state="os_error",
                        note=f"errno={exc.errno}: {exc}",
                    )
                    raise
                if clock.monotonic() >= deadline:
                    from creo_mechdog import flight_recorder

                    holder = module.toolkit_owner()
                    flight_recorder.record_event(
                        phase="channel_lock_busy",
                        job_id=job_id,
                        model_id=model_id,
                        operation=operation,
                        process_state="busy",
                        note=f"blocking_job_id={holder.get('job_id')}",
                    )
                    raise module.ToolkitBusy(holder=holder) from None
                clock.sleep(0.25)
        try:
            module.write_json(
                runtime.root / "toolkit-owner.lock",
                {
                    "job_id": job_id,
                    "model_id": model_id,
                    "operation": operation,
                    "pid": os.getpid(),
                    "since": module.now(),
                },
            )
            yield
        finally:
            try:
                # Remove before unlock: deleting afterwards could erase the next owner.
                module._unlink_with_retry(runtime.root / "toolkit-owner.lock")
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


class ToolkitBusy(RuntimeError):
    """A native call is active; startup must wait without launching another Creo."""

    def __init__(self, message: str | None = None, *, holder: dict | None = None):
        holder = holder or {}
        job_id = holder.get("job_id")
        holder_pid = holder.get("pid")
        same_client_process = holder_pid == os.getpid() if isinstance(holder_pid, int) else None
        if same_client_process is True:
            guidance = (
                f"A parallel MCP tool call from this same client session is holding the single "
                f"Toolkit channel (blocking_job_id={job_id!r}); do not invoke multiple MCP tools "
                "in parallel—wait for the in-flight call to finish before issuing the next one. "
            )
        elif job_id:
            guidance = (
                f"Poll creo_get_job(job_id='{job_id}', detail='compact') until terminal "
                "(if blocking_model_id belongs to another client/model sharing this Creo session, "
                "simply wait retry_after_seconds and retry instead of modifying their model); "
                "inspect unknown_outcome before retrying. "
            )
        else:
            guidance = (
                "No occupying job could be determined; the owner may be a session probe, "
                "build or another client. "
            )
        guidance += (
            "This request was not accepted. A suggested retry interval is 5 seconds, not "
            "a completion estimate; retry only when the occupying operation has finished. "
            "Re-read the model revision before writing. "
            "Do not resubmit an already accepted job."
        )
        self.payload = {
            "status": "busy",
            "code": "toolkit_busy",
            "accepted": False,
            "blocking_job_id": job_id,
            "blocking_model_id": holder.get("model_id"),
            "blocking_operation": holder.get("operation"),
            "same_client_process": same_client_process,
            "owner_snapshot": holder or None,
            "owner_determined": bool(holder),
            "retry_after_seconds": 5,
            "retry_guidance": guidance,
            "message": message or "Creo Toolkit is busy with another operation",
        }
        if "blocking_job_status" in holder:
            self.payload["blocking_job_status"] = holder["blocking_job_status"]
        if "blocking_runner_alive" in holder:
            self.payload["blocking_runner_alive"] = holder["blocking_runner_alive"]
        super().__init__(f"{self.payload['message']}. {guidance}")
