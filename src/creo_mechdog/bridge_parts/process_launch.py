"""Detached runner launch extracted from ``bridge.py`` (DEV-119).

``_process_in_job`` and ``_REAL_POPEN`` stay patchable on ``creo_mechdog.bridge``
and are resolved through ``runtime.module`` so the facade wrappers remain the
single interception point.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
from pathlib import Path

from creo_mechdog.bridge_runtime import BridgeRuntime

if os.name == "nt":
    from ctypes import wintypes as _job_wintypes

    _job_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _get_current_process = _job_kernel32.GetCurrentProcess
    _get_current_process.argtypes = ()
    _get_current_process.restype = _job_wintypes.HANDLE
    _is_process_in_job = _job_kernel32.IsProcessInJob
    _is_process_in_job.argtypes = (
        _job_wintypes.HANDLE,
        _job_wintypes.HANDLE,
        ctypes.POINTER(_job_wintypes.BOOL),
    )
    _is_process_in_job.restype = _job_wintypes.BOOL


def _process_in_job(handle: object | None = None) -> bool | None:
    """True when the current (or given) Windows process is assigned to a Job Object."""
    if os.name != "nt":
        return False
    if handle is None:
        target = _get_current_process()
    elif isinstance(handle, int) and not isinstance(handle, bool) and handle > 0:
        target = _job_wintypes.HANDLE(handle)
    else:
        return None
    in_job = _job_wintypes.BOOL()
    if not _is_process_in_job(target, None, ctypes.byref(in_job)):
        return None
    return bool(in_job.value)


def spawn_detached_runner(
    runtime: BridgeRuntime, command: list[str], *, cwd: Path, log_file, popen=None
):
    """BUG-174/BUG-199: spawn a background runner detached from the client Job Object.

    On Windows, MCP stdio clients often assign the server process to a Job
    Object with ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``. When running inside a
    Job Object and launching ``bridge.py run-job``, prefer Explorer-mediated
    launch so the runner escapes the client Job Object completely; otherwise
    try ``CREATE_BREAKAWAY_FROM_JOB | CREATE_NEW_PROCESS_GROUP`` and verify via
    ``IsProcessInJob`` whether the spawned child actually escaped any enclosing
    Job Object so ``detached_from_job`` is never overstated.
    """
    module = runtime.module
    factory = subprocess.Popen if popen is None else popen
    is_real_popen = factory is module._REAL_POPEN
    if os.name != "nt":
        proc = factory(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=0,
            close_fds=True,
            start_new_session=True,
        )
        return proc, True
    if (
        is_real_popen
        and module._process_in_job() is True
        and os.environ.get("MECHDOG_DISABLE_DESKTOP_DETACH") != "1"
        and len(command) >= 3
        and Path(command[1]).name == "bridge.py"
        and command[2] == "run-job"
        and isinstance(getattr(log_file, "name", None), str)
    ):
        try:
            launch_mode = module.config().get("creo_worker_launch", "auto")
        except (OSError, ValueError):
            launch_mode = "auto"
        if launch_mode != "direct":
            try:
                from creo_mechdog import desktop_worker

                desktop_worker.launch_detached_command(
                    [*command, "--log-file", str(log_file.name)],
                    cwd=cwd,
                )
                return None, True
            except Exception:
                pass
    new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
    try:
        proc = factory(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=runtime.hidden_flags | new_group | breakaway,
            close_fds=True,
        )
        handle = getattr(proc, "_handle", None)
        if is_real_popen and isinstance(handle, int):
            in_job = module._process_in_job(handle)
            return proc, (in_job is False or in_job is None)
        return proc, True
    except OSError as exc:
        if getattr(exc, "winerror", None) != 5 and not isinstance(exc, PermissionError):
            raise
        proc = factory(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=runtime.hidden_flags | new_group,
            close_fds=True,
        )
        return proc, False
