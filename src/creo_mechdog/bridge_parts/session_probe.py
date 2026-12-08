"""Session and callback status probes extracted from ``bridge.py`` (DEV-119).

Both probes pass through ``toolkit_lock`` and the shared channel-health record.
Every collaborator a test may replace on ``creo_mechdog.bridge`` is resolved
through ``runtime.module`` per call, so ``patch.object(bridge, name)`` keeps
reaching the executing code.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

from creo_mechdog.bridge_runtime import BridgeRuntime

WORKER_LAUNCH_MODES = ("auto", "direct", "desktop")
TOOLKIT_HINTS = {
    0: "Toolkit connection verified",
    -4: (
        "PRO_TK_E_NOT_FOUND: Toolkit could not find the requested Creo session or read "
        "its registration. Check startup readiness and the configured session selection"
    ),
    -8: "PRO_TK_BAD_CONTEXT: this Toolkit call has no valid context",
    -11: (
        "PRO_TK_COMM_ERROR: the Creo session refused the Toolkit connection because its "
        "application initialization failed. Restart Creo before retrying; retries against "
        "the same process keep returning -11"
    ),
    -36: "Multiple Creo sessions match; configure creo_session_id before retrying",
    -38: (
        "PRO_TK_E_BUSY: Creo's message loop is blocked, typically by a modal dialog "
        "such as a GPU driver error window. Check the xtop.exe window title before "
        "retrying; a retry cannot clear the dialog"
    ),
}


def worker_launch_mode(
    runtime: BridgeRuntime,
) -> str:
    """How the status probe starts the worker; see BUG-127."""
    value = runtime.module.config().get("creo_worker_launch")
    if value is None:
        return "auto"
    if not isinstance(value, str) or value not in runtime.module.WORKER_LAUNCH_MODES:
        raise ValueError("creo_worker_launch must be 'auto', 'direct' or 'desktop'")
    return value


def toolkit_hint(runtime: BridgeRuntime, value: dict) -> str:
    """Actionable text for a Toolkit return code without exposing local paths."""
    message = runtime.module.TOOLKIT_HINTS.get(
        value.get("toolkit_code"),
        f"Toolkit returned {value.get('toolkit_code')}; inspect native.log and the Creo session",
    )
    if value.get("worker_exit_code"):
        message += (
            f". The probe exited {value['worker_exit_code']}; exit 20 is its convention "
            "for any failed connection, not a separate Creo error"
        )
    return message


def _worker_launch_mode_for_readonly_probe(runtime: BridgeRuntime) -> str:
    """Launch mode for a read-only probe; an unreadable config must not fail it.

    The startup path keeps raising (it needs the config anyway). A read-only
    status probe falls back to ``auto``: direct worker, then one desktop retry
    on -4, which is the safest sequence for a probe that changes nothing.
    """
    try:
        return runtime.module.worker_launch_mode()
    except (OSError, ValueError):
        return "auto"


def _configured_psf_path(runtime: BridgeRuntime) -> Path | None:
    """Return the configured Creo parametric.psf when present on disk."""
    try:
        creo_root = runtime.module.config().get("creo_root")
    except (OSError, ValueError):
        return None
    if not isinstance(creo_root, str) or not creo_root:
        return None
    candidate = Path(creo_root) / "Parametric/bin/parametric.psf"
    return candidate if candidate.is_file() else None


def _desktop_probe(
    runtime: BridgeRuntime,
    command: list[str],
    env: dict[str, str],
    budget: float,
    identity: dict | None,
    *,
    record_health: bool = True,
    observed_at: str | None = None,
) -> dict:
    """Probe once through Explorer; report a launch failure separately from Toolkit."""
    from creo_mechdog import desktop_worker

    psf_path = _configured_psf_path(runtime)
    try:
        if psf_path is not None:
            result = desktop_worker.run(
                command,
                runtime.root / "build",
                env,
                budget,
                runtime.root / "build/desktop_runs",
                psf_path=psf_path,
            )
        else:
            result = desktop_worker.run(
                command, runtime.root / "build", env, budget, runtime.root / "build/desktop_runs"
            )
    except desktop_worker.DesktopUnavailable as exc:
        return {"desktop_error": str(exc)}
    try:
        payload = json.loads(result.stdout.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"desktop_error": "Desktop worker output was not valid status JSON"}
    if not isinstance(payload, dict) or not isinstance(payload.get("connected"), bool):
        return {"desktop_error": "Desktop worker did not return a connection status"}
    return _record_probe_result(
        runtime,
        result,
        worker_identity=identity,
        record_health=record_health,
        observed_at=observed_at,
    )


def _probe_timeout_result(
    runtime: BridgeRuntime, budget: float, *, observed_at: str | None = None
) -> dict:
    return runtime.module.record_channel_health(
        False,
        observed_at=observed_at,
        connection_state="probe_timeout",
        toolkit_code=None,
        probe_budget_seconds=budget,
        message="Toolkit connection probe ran out of time. "
        "Inspect Creo dialogs and occupying jobs; preserve unknown jobs/models, then "
        "request creo_startup_status(retry=true). No Creo process was closed.",
    )


def session_status(
    runtime: BridgeRuntime,
    connect_timeout_seconds: int = 30,
    *,
    build_worker: bool = True,
    deadline: float | None = None,
) -> dict:
    if (
        isinstance(connect_timeout_seconds, bool)
        or not isinstance(connect_timeout_seconds, int)
        or not 1 <= connect_timeout_seconds <= 60
    ):
        raise ValueError("connect_timeout_seconds must be 1–60")
    mode = runtime.module.worker_launch_mode()
    with runtime.module.toolkit_lock(operation="session_status"):
        exe = (
            runtime.module.build_native()
            if build_worker
            else runtime.root / "build/creo_worker.exe"
        )
        if not build_worker and not exe.is_file():
            return {
                "connected": False,
                "connection_state": "worker_unavailable",
                "message": "Native worker is unavailable; request creo_startup_status(retry=true)",
            }
        default_budget = connect_timeout_seconds + min(connect_timeout_seconds, 15) + 5

        def probe_limits() -> tuple[list[str], float]:
            budget = (
                default_budget
                if deadline is None
                else max(0.0, min(default_budget, deadline - runtime.clock.monotonic()))
            )
            seconds = min(connect_timeout_seconds, max(1, math.ceil(budget)))
            return [str(exe), "status", str(seconds)], budget

        env = runtime.module.native_environment()
        identity = runtime.module.worker_build_identity()
        value = None
        if mode != "desktop":
            command, budget = probe_limits()
            if not budget:
                return _probe_timeout_result(runtime, budget)
            try:
                started = runtime.module.now()
                result = subprocess.run(
                    command,
                    cwd=runtime.root / "build",
                    env=env,
                    capture_output=True,
                    timeout=budget,
                    creationflags=runtime.hidden_flags,
                )
            except subprocess.TimeoutExpired:
                return _probe_timeout_result(runtime, budget, observed_at=started)
            value = _record_probe_result(
                runtime, result, worker_identity=identity, observed_at=started
            )
            value["worker_launch"] = "direct"
        # A worker that cannot see the Toolkit channel in this process tree can
        # still connect when explorer.exe starts it outside the MCP host's job.
        if mode == "desktop" or (
            mode == "auto" and value is not None and value.get("toolkit_code") == -4
        ):
            command, budget = probe_limits()
            started = runtime.module.now()
            desktop = (
                _desktop_probe(runtime, command, env, budget, identity, observed_at=started)
                if budget
                else {"desktop_error": "No startup probe budget remains"}
            )
            if "desktop_error" in desktop:
                reason = desktop["desktop_error"]
                if value is None:
                    if deadline is not None and runtime.clock.monotonic() >= deadline:
                        return _probe_timeout_result(runtime, budget, observed_at=started)
                    return runtime.module.record_channel_health(
                        False,
                        observed_at=started,
                        connection_state="worker_unavailable",
                        desktop_retry_reason=reason,
                        message="Toolkit worker could not be started through the desktop; check "
                        "the interactive Explorer session, or set creo_worker_launch to direct",
                    )
                value["desktop_retry"] = "unavailable"
                value["desktop_retry_reason"] = reason
            elif mode == "desktop" or desktop.get("connected") or desktop.get("toolkit_code") != -4:
                desktop["worker_launch"] = "desktop"
                value = desktop
            else:
                value["desktop_retry"] = {
                    "connected": desktop.get("connected"),
                    "toolkit_code": desktop.get("toolkit_code"),
                }
        value["toolkit_hint"] = toolkit_hint(runtime, value)
        return value


def _parse_probe_result(runtime: BridgeRuntime, result: subprocess.CompletedProcess) -> dict:
    """Normalize one worker status object without touching channel health."""
    try:
        value = json.loads(result.stdout.decode("utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("connected"), bool):
            raise ValueError("Invalid status object")
    except (ValueError, UnicodeDecodeError):
        return {
            "connected": False,
            "connection_state": "invalid_probe_result",
            "worker_exit_code": result.returncode,
            "message": "Toolkit worker returned no valid status result; inspect the Creo session and runtime libraries, then request explicit startup retry",
        }
    value["worker_exit_code"] = result.returncode
    if result.returncode != 0 and value.get("connected"):
        value.update(connected=False, connection_state="probe_worker_failed")
    if value.get("disconnect_code") not in (None, 0):
        value.update(connected=False, connection_state="disconnect_failed")
    return value


def _record_probe_result(
    runtime: BridgeRuntime,
    result: subprocess.CompletedProcess,
    *,
    worker_identity: dict | None = None,
    record_health: bool = True,
    observed_at: str | None = None,
) -> dict:
    """Record one status probe.

    ``record_health=False`` only parses: a read-only probe that must not turn its
    own failure into a channel fact (BUG-204, creo_callback_status) still gets the
    same normalization as the modeling-channel probe.
    """
    value = _parse_probe_result(runtime, result)
    if value.get("connection_state") == "invalid_probe_result":
        if not record_health:
            return value
        # Same return value as before: the written record, without identity.
        return runtime.module.record_channel_health(
            False,
            observed_at=observed_at,
            connection_state="invalid_probe_result",
            worker_exit_code=result.returncode,
            message=value["message"],
        )
    if worker_identity is not None:
        identity = dict(worker_identity)
        features = identity.get("features")
        feature = features.get("surface_loft") if isinstance(features, dict) else None
        if isinstance(feature, dict):
            identity["features"] = {
                **features,
                "surface_loft": {
                    **feature,
                    **runtime.module.surface_loft_runtime_observation(identity),
                },
            }
        value["worker_build_identity"] = identity
        runtime.module.record_probe_host_release(identity, value)
    if record_health:
        runtime.module.record_channel_health(
            bool(value.get("connected")),
            observed_at=observed_at,
            **{k: v for k, v in value.items() if k != "connected"},
        )
    return value
