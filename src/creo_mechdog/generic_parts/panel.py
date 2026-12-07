"""Panel guard retirement and process-tree termination helpers.

Moved verbatim out of :mod:`creo_mechdog.generic_bridge` (DEV-118)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from creo_mechdog import bridge, panel_session_guard

#: BUG-120/D4.3: a verified panel wait phase may be silent for this long before the
#: job is treated as stalled. It never extends the job budget; see panel_wait.py.
PANEL_PHASE_SECONDS = 300


TERMINATION_SECONDS = 30


def _panel_wait_identity(request: dict | None) -> dict | None:
    """The job/nonce/profile a panel wait marker must carry to count as progress."""
    if not isinstance(request, dict):
        return None
    guard = request.get("panel_guard")
    admission = request.get("panel_admission")
    if not isinstance(guard, dict) or not isinstance(admission, dict):
        return None
    values = {
        "job_id": guard.get("job_id"),
        "nonce": guard.get("nonce"),
        "profile_id": admission.get("profile_id"),
    }
    if not all(isinstance(value, str) and value for value in values.values()):
        return None
    return values


def _terminate_process_tree(pid: object) -> dict:
    """Kill a runner and its worker child; report what was actually attempted.

    ``taskkill /T /F`` is the only reliable way to include the native worker on
    Windows. A missing pid is not an error: the job may already be gone.
    """
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return {"attempted": False, "reason": "no_runner_pid"}
    command = (
        ["taskkill", "/PID", str(pid), "/T", "/F"]
        if os.name == "nt"
        else ["kill", "-TERM", str(pid)]
    )
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=TERMINATION_SECONDS,
            creationflags=bridge.HIDDEN,
        )
    except Exception as exc:  # noqa: BLE001 - reported as termination evidence
        return {"attempted": True, "pid": pid, "error": str(exc)}
    raw = completed.stdout or completed.stderr or b""
    encoding = "mbcs" if os.name == "nt" else "utf-8"
    output = (
        raw.decode(encoding, errors="replace").strip()
        if isinstance(raw, bytes)
        else str(raw).strip()
    )
    reason = (
        "terminated"
        if completed.returncode == 0
        else "process_not_found"
        if os.name == "nt" and completed.returncode == 128
        else "termination_failed"
    )
    return {
        "attempted": True,
        "pid": pid,
        "returncode": completed.returncode,
        "reason": reason,
        "output": output[-400:],
    }


def _retire_panel_guard_for_cancel(job_id: str) -> None:
    """Release a panel reserve whose job was cancelled before any worker started."""
    guard = panel_session_guard.inspect(bridge.ROOT)
    if guard is None or guard.get("status") != "active" or guard.get("job_id") != job_id:
        return
    try:
        panel_session_guard.retire(
            job_id,
            reason="cancelled before any worker started",
            evidence={
                "no_ui_started_confirmed": True,
                "source": "cancel_before_worker",
                "job_id": job_id,
            },
            root=bridge.ROOT,
        )
    except (ValueError, OSError, panel_session_guard.PanelSessionLocked):
        # The guard stays: an unproven release is worse than a refused job.
        return


def _panel_exit_evidence(result: object) -> dict | None:
    """Positive native evidence that the resident panel closed during this run."""
    if not isinstance(result, dict) or result.get("panel_execution_unconfirmed") is True:
        return None
    operations = result.get("operations")
    if not isinstance(operations, list):
        return None
    for entry in operations:
        if not isinstance(entry, dict) or entry.get("op") != "surface_loft":
            continue
        observation = entry.get("exit_observation")
        if isinstance(observation, dict) and observation.get("closed") is True:
            return {
                "ui_closed_confirmed": True,
                "source": "native_exit_observation",
                "method": observation.get("method"),
                "job_id": result.get("job_id"),
            }
        preopen = entry.get("panel_preopen")
        if (
            isinstance(preopen, dict)
            and preopen.get("no_dialog_opened") is True
            and preopen.get("macro_submitted") is False
        ):
            # BUG-120 task 2: the worker refused before it submitted a macro. The
            # attestation names this job, nonce and profile, so it proves the
            # dialog never existed without inferring it from a silent log.
            return {
                "no_ui_started_confirmed": True,
                "source": "native_preopen_refusal",
                "phase": preopen.get("phase"),
                "job_id": preopen.get("job_id"),
                "nonce": preopen.get("nonce"),
            }
    return None


def _retire_panel_guard_after_result(job_id: str, result: object) -> None:
    """Retire the session guard only for its holder and only on native evidence.

    Anything else — an unconfirmed exit, another job's guard, an unreadable record —
    leaves the protection in place, because the model-level cleanup paths must not
    silently free a session that may still hold a dialog.
    """
    guard = panel_session_guard.inspect(bridge.ROOT)
    if guard is None or guard.get("status") != "active" or guard.get("job_id") != job_id:
        return
    evidence = _panel_exit_evidence(result)
    if evidence is None:
        return
    if evidence.get("source") == "native_preopen_refusal":
        # The attestation must name this guard's job and nonce; anything else is
        # not evidence about this session.
        if evidence.get("job_id") != job_id or evidence.get("nonce") != guard.get("nonce"):
            return
    try:
        panel_session_guard.retire(
            job_id,
            reason=(
                "native panel never opened"
                if evidence.get("source") == "native_preopen_refusal"
                else "native panel exit observed"
            ),
            evidence=evidence,
            root=bridge.ROOT,
        )
    except (ValueError, OSError, panel_session_guard.PanelSessionLocked):
        return


def _worker_owner_pid(directory: Path) -> int | None:
    """The native worker's own recorded pid, written before it touches Creo."""
    try:
        owner = bridge.read_json(directory / "native_owner.json")
    except (OSError, ValueError):
        return None
    pid = owner.get("pid")
    return pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 else None
