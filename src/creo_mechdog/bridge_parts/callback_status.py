"""Callback readiness probes extracted from ``session_probe`` (DEV-119).

The probe shares ``_record_probe_result``/``_desktop_probe`` with the session
status path through ``runtime.module``; the bridge facade re-exports every name.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from creo_mechdog.bridge_runtime import BridgeRuntime

CALLBACK_PROBE_BUDGET_SECONDS = 9


def _callback_context(
    runtime: BridgeRuntime, build: Path, artifacts: dict
) -> tuple[str, dict | None]:
    """Bind a probe to the selection, live processes, deployment and Start/Stop records."""
    from creo_mechdog import creo_startup

    settings = creo_startup.Settings.load()
    observed = creo_startup.inventory(settings)
    if observed["uncertain"]:
        raise ValueError("incomplete Creo process inventory")
    hosts = sorted(
        (p["pid"], p["created"], p["image"], p["matches"])
        for p in observed["processes"]
        if Path(p["image"]).name.lower() == "xtop.exe"
    )
    target = runtime.module.selected_session(runtime.module.config())
    single_local_host = len(hosts) == 1 and not target and hosts[0][3]
    lifecycle = []
    current = None
    loader = Path(artifacts["loader_file"])
    for directory in sorted((build / "blend_loader").iterdir()):
        path = directory / "callback_result.json"
        try:
            with path.open("rb") as stream:
                data = stream.read()
                stamp = os.fstat(stream.fileno()).st_mtime_ns
        except (FileNotFoundError, NotADirectoryError):
            continue
        lifecycle.append((directory.name, stamp, hashlib.sha256(data).hexdigest()))
        if directory == loader.parent and single_local_host:
            pid, created, _, _ = hosts[0]
            record = json.loads(data)
            # Windows creation time is in 100 ns ticks from 1601. A recycled PID
            # cannot corroborate an initialization written by the previous process.
            if (
                isinstance(record, dict)
                and record.get("process_id") == pid
                and stamp >= (created - 116444736000000000) * 100
            ):
                current = record
    worker = (build / "creo_worker.exe").stat()
    binding = (target, hosts, artifacts, lifecycle, worker.st_size, worker.st_mtime_ns)
    if not lifecycle and single_local_host:
        current = {}
    return hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest(), current


def callback_admission_status(runtime: BridgeRuntime, artifacts: dict | None = None) -> dict:
    """Read local admission evidence only. The worker still performs live identity verification."""
    build = runtime.root / "build"
    if artifacts is None:
        artifacts = runtime.module.callback_setup_status(build)
    if not isinstance(artifacts, dict) or artifacts.get("artifact_status") != "prepared":
        # Keep the existing bootstrap path: the executor may still need to be built.
        return artifacts if isinstance(artifacts, dict) else {}
    unknown = {
        "readiness": "unknown",
        "reason": "callback_observation_required",
        "next_action": "query creo_callback_status",
        "registry_file": artifacts["registry_file"],
    }
    try:
        binding, record = _callback_context(runtime, build, artifacts)
    except (OSError, ValueError, KeyError, TypeError):
        return unknown
    health = runtime.module.channel_health()
    cached = health.get("callback_runtime")
    if isinstance(cached, dict) and cached.get("binding") == binding:
        if runtime.module.connection_failure_invalidates(health, cached.get("checked_at")):
            state = health.get("connection_state")
            ambiguous = state == "ambiguous" or health.get("toolkit_code") == -36
            return {
                **unknown,
                "reason": "session_selection_required"
                if ambiguous
                else "session_connection_unverified",
                "connection_state": state,
                "next_action": (
                    "creo_startup_status(retry=true, session_id=...) then creo_callback_status"
                    if ambiguous
                    else "query creo_session_status then creo_callback_status"
                ),
            }
        return {**unknown, **cached}
    if record is None:
        return unknown
    if not record:
        return {
            **unknown,
            "readiness": "not_loaded",
            "reason": "no_runtime_identity_record",
            "next_action": "start_or_register_application_manually",
        }
    if record.get("terminated") is True:
        return {
            **unknown,
            "readiness": "not_loaded",
            "reason": "recorded_application_not_active",
            "next_action": "start_or_register_application_manually",
        }
    keys = (
        "loader_file",
        "module_file",
        "loader_sha256",
        "dll_sha256",
        "protocol",
        "contract",
        "command",
        "resource_root",
        "loader_abi",
    )
    if record.get("initialize_code") == 0 and record.get("terminated") is False:
        if any(record.get(key) != artifacts[key] for key in keys):
            return {
                **unknown,
                "readiness": "version_mismatch",
                "reason": "loaded_deployment_differs",
            }
        # A matching initialization permits the normal cold-start submit path.
        # Only an explicit live probe may advertise readiness as verified.
        return {**unknown, "reason": "matching_local_initialization", "admit_to_worker": True}
    return unknown


def callback_status(
    runtime: BridgeRuntime,
) -> dict:
    """Read-only native probe; no build, DLL loading or GUI launch.

    BUG-204 (0.50.0-0.51.0 feedback): this probe used to write its own failure
    into ``build/toolkit_health.json``, so a -4 from the worker revoked the
    verified startup readiness and the next creo_new_part / creo_execute_plan was
    refused until creo_startup_status(retry=true). It now records only what it
    proved: a connected answer still refreshes the channel, a failed answer
    reports ``modeling_admission_affected=false`` and leaves channel health alone.
    Only the modeling channel itself (creo_session_status, a job's outcome) can
    invalidate readiness.

    Each worker launch has a nine-second budget. Like session_status(), a direct
    worker answering toolkit_code=-4 is retried once through the desktop (BUG-127):
    the MCP host's process tree may not see the Toolkit channel, which is not a
    statement about the callback. The returned ``observation`` keeps the source,
    the launches and their times so an ``unknown`` can be attributed.
    """
    build = runtime.root / "build"
    artifacts = runtime.module.callback_setup_status(build)
    if artifacts["artifact_status"] != "prepared":
        return {
            **artifacts,
            "reason": artifacts.get("reason", "artifacts_not_prepared"),
            "checked_at": runtime.module.now(),
            "snapshot": True,
        }
    exe = build / "creo_worker.exe"
    if not exe.is_file():
        return runtime.module.unknown_readiness(artifacts, "worker_unavailable")
    budget = runtime.module.CALLBACK_PROBE_BUDGET_SECONDS
    command = [str(exe), "callback-status", "2"]
    observation: dict[str, Any] = {
        "source": "creo_worker callback-status",
        "budget_seconds_per_launch": budget,
        "launches": [],
    }
    try:
        with runtime.module.toolkit_lock(operation="callback_status"):
            try:
                before, _ = _callback_context(runtime, build, artifacts)
            except (OSError, ValueError, KeyError, TypeError):
                before = None
            env = runtime.module.native_environment()
            mode = runtime.module._worker_launch_mode_for_readonly_probe()
            session = None
            if mode != "desktop":
                started = runtime.module.now()
                result = subprocess.run(
                    command,
                    cwd=build,
                    env=env,
                    capture_output=True,
                    timeout=budget,
                    creationflags=runtime.hidden_flags,
                )
                session = runtime.module._record_probe_result(
                    result, record_health=False, observed_at=started
                )
                session["worker_launch"] = "direct"
                observation["started_at"] = started
                observation["launches"].append(
                    {
                        "launch": "direct",
                        "started_at": started,
                        "finished_at": runtime.module.now(),
                        "connected": session.get("connected"),
                        "toolkit_code": session.get("toolkit_code"),
                        "worker_exit_code": result.returncode,
                    }
                )
            if mode == "desktop" or (
                mode == "auto" and session is not None and session.get("toolkit_code") == -4
            ):
                started = runtime.module.now()
                desktop = runtime.module._desktop_probe(
                    command, env, budget, None, record_health=False
                )
                launch: dict[str, Any] = {"launch": "desktop", "started_at": started}
                observation["launches"].append(launch)
                observation.setdefault("started_at", started)
                launch["finished_at"] = runtime.module.now()
                if "desktop_error" in desktop:
                    launch["error"] = desktop["desktop_error"]
                    if session is None:
                        return runtime.module.unknown_readiness(
                            artifacts,
                            "worker_unavailable",
                            desktop_retry_reason=desktop["desktop_error"],
                            probe_budget_seconds=budget,
                            observation=observation,
                            modeling_admission_affected=False,
                        )
                    session["desktop_retry"] = "unavailable"
                    session["desktop_retry_reason"] = desktop["desktop_error"]
                elif (
                    mode == "desktop"
                    or desktop.get("connected")
                    or desktop.get("toolkit_code") != -4
                ):
                    desktop["worker_launch"] = "desktop"
                    session = desktop
                else:
                    launch["connected"] = desktop.get("connected")
                    launch["toolkit_code"] = desktop.get("toolkit_code")
                    session["desktop_retry"] = {
                        "connected": desktop.get("connected"),
                        "toolkit_code": desktop.get("toolkit_code"),
                    }
    except runtime.module.ToolkitBusy as exc:
        return runtime.module.unknown_readiness(
            artifacts, "channel_busy", session=exc.payload, probe_budget_seconds=budget
        )
    except subprocess.TimeoutExpired:
        # A read-only probe running out of time says nothing about the modeling
        # channel; it must not be recorded as a channel failure.
        return runtime.module.unknown_readiness(
            artifacts,
            "probe_timeout",
            probe_budget_seconds=budget,
            observation={**observation, "finished_at": runtime.module.now(), "timed_out": True},
            modeling_admission_affected=False,
        )
    except (OSError, RuntimeError) as exc:
        return runtime.module.unknown_readiness(
            artifacts,
            "probe_failed",
            probe_error=str(exc),
            probe_budget_seconds=budget,
            observation={**observation, "finished_at": runtime.module.now()},
            modeling_admission_affected=False,
        )
    observation["finished_at"] = runtime.module.now()
    native = session.pop("direct_blend_callback", None)
    if not session.get("connected"):
        return runtime.module.unknown_readiness(
            artifacts,
            session.get("connection_state", "connection_failed"),
            session=session,
            probe_budget_seconds=budget,
            observation=observation,
            modeling_admission_affected=False,
        )
    if not isinstance(native, dict) or native.get("readiness") not in (
        "ready",
        "not_loaded",
        "version_mismatch",
        "unknown",
    ):
        return runtime.module.unknown_readiness(artifacts, "invalid_probe_result", session=session)
    if runtime.module.callback_setup_status(build) != artifacts:
        return runtime.module.unknown_readiness(
            artifacts, "deployment_changed_during_probe", session=session
        )
    try:
        after, _ = _callback_context(runtime, build, artifacts)
    except (OSError, ValueError, KeyError, TypeError):
        after = None
    payload = {
        **artifacts,
        **native,
        "session": session,
        "checked_at": runtime.module.now(),
        "snapshot": True,
        "probe_budget_seconds": budget,
        "observation": observation,
        "worker_launch": session.get("worker_launch"),
    }
    runtime.module.record_channel_health(
        True,
        observed_at=observation.get("started_at") or observation.get("finished_at"),
        callback_runtime={
            "binding": after if before == after else None,
            "next_action": native.get("next_action") or native.get("instruction"),
            "readiness": native.get("readiness"),
            "reason": native.get("reason"),
            "checked_at": payload["checked_at"],
        },
    )
    return payload
