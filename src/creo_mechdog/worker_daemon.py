"""FEAT-151: Warm-connection Creo worker daemon client with automatic cold fallback.

Reuses a persistent ``creo_worker.exe daemon`` process over a local Win32 Named
Pipe so consecutive generic modeling jobs skip the ~4.7 s ``ProEngineerConnect``
handshake. Automatically retires stale binaries, shuts down after idle timeout
(default 90 s), and falls back to cold ``creo_worker.exe generic`` on any error.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

from creo_mechdog import bridge

DEFAULT_DAEMON_IDLE_SECONDS = 90
MIN_DAEMON_IDLE_SECONDS = 5
MAX_DAEMON_IDLE_SECONDS = 3600
STARTUP_WAIT_SECONDS = 18.0
PIPE_CONNECT_TIMEOUT_MS = 1500

_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_OPEN_EXISTING = 3
_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
_ERROR_PIPE_BUSY = 231

if os.name == "nt":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CreateFileW = _kernel32.CreateFileW
    _CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    _CreateFileW.restype = wintypes.HANDLE

    _WaitNamedPipeW = _kernel32.WaitNamedPipeW
    _WaitNamedPipeW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD)
    _WaitNamedPipeW.restype = wintypes.BOOL

    _WriteFile = _kernel32.WriteFile
    _WriteFile.argtypes = (
        wintypes.HANDLE,
        wintypes.LPCVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    )
    _WriteFile.restype = wintypes.BOOL

    _ReadFile = _kernel32.ReadFile
    _ReadFile.argtypes = (
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    )
    _ReadFile.restype = wintypes.BOOL

    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = (wintypes.HANDLE,)
    _CloseHandle.restype = wintypes.BOOL


def daemon_idle_seconds() -> int:
    """Resolve daemon idle timeout in seconds (0 disables the warm daemon)."""
    if os.name != "nt":
        return 0
    if os.environ.get("MECHDOG_DISABLE_WORKER_DAEMON") == "1":
        return 0
    env_raw = os.environ.get("MECHDOG_WORKER_DAEMON_IDLE_SECONDS")
    if env_raw is not None and env_raw.strip() != "":
        try:
            val = int(env_raw)
            return (
                0 if val <= 0 else max(MIN_DAEMON_IDLE_SECONDS, min(MAX_DAEMON_IDLE_SECONDS, val))
            )
        except ValueError:
            pass
    try:
        cfg = bridge.config() if (bridge.ROOT / "config.json").is_file() else {}
        val = cfg.get("worker_daemon_idle_seconds")
        if isinstance(val, int) and not isinstance(val, bool):
            return (
                0 if val <= 0 else max(MIN_DAEMON_IDLE_SECONDS, min(MAX_DAEMON_IDLE_SECONDS, val))
            )
    except (OSError, ValueError):
        pass
    return DEFAULT_DAEMON_IDLE_SECONDS


def daemon_pipe_name(root: Path | None = None, session_id: str | None = None) -> str:
    base = str((root or bridge.ROOT).resolve()).lower()
    user = os.environ.get("USERNAME", "user").lower()
    sid = (
        session_id if session_id is not None else os.environ.get("MECHDOG_CREO_SESSION_ID", "")
    ).strip()
    digest = hashlib.sha256(f"{base}|{user}|{sid}".encode("utf-8")).hexdigest()[:16]
    return rf"\\.\pipe\mechdog_creo_worker_{digest}"


def daemon_state_file(root: Path | None = None) -> Path:
    return (root or bridge.ROOT) / "build" / "worker_daemon.json"


def _file_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _read_state(path: Path) -> dict[str, Any]:
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        pass
    return {}


def terminate_active_daemon(
    root: Path | None = None, *, reason: str = "job_cancelled"
) -> dict[str, Any]:
    """FEAT-021: terminate any live warm worker daemon and clear its stale state file."""
    state_path = daemon_state_file(root)
    state = _read_state(state_path)
    pid = state.get("pid")
    valid_pid = isinstance(pid, int) and not isinstance(pid, bool) and pid > 0
    terminated = False
    returncode: int | None = None
    if valid_pid and bridge._pid_alive(pid):
        try:
            if os.name == "nt":
                proc = subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    creationflags=bridge.HIDDEN,
                    check=False,
                )
                returncode = proc.returncode
                terminated = proc.returncode == 0 or not bridge._pid_alive(pid)
            else:
                os.kill(pid, 9)
                terminated = True
                returncode = 0
        except (OSError, subprocess.SubprocessError):
            terminated = not bridge._pid_alive(pid)
    state_cleared = False
    try:
        if state_path.exists():
            state_path.unlink()
            state_cleared = True
    except OSError:
        state_cleared = False
    return {
        "found": bool(state),
        "pid": pid if valid_pid else None,
        "terminated": terminated,
        "returncode": returncode,
        "state_cleared": state_cleared,
        "reason": reason,
    }


def _pipe_exchange(
    pipe_name: str, payload: dict[str, Any], *, timeout_ms: int = PIPE_CONNECT_TIMEOUT_MS
) -> dict[str, Any] | None:
    if os.name != "nt":
        return None
    handle = _CreateFileW(
        pipe_name,
        _GENERIC_READ | _GENERIC_WRITE,
        0,
        None,
        _OPEN_EXISTING,
        0,
        None,
    )
    if handle == _INVALID_HANDLE_VALUE:
        err = ctypes.get_last_error()
        if err == _ERROR_PIPE_BUSY and _WaitNamedPipeW(pipe_name, timeout_ms):
            handle = _CreateFileW(
                pipe_name,
                _GENERIC_READ | _GENERIC_WRITE,
                0,
                None,
                _OPEN_EXISTING,
                0,
                None,
            )
    if handle == _INVALID_HANDLE_VALUE:
        return None
    try:
        raw_out = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        written = wintypes.DWORD(0)
        if not _WriteFile(handle, raw_out, len(raw_out), ctypes.byref(written), None):
            return None
        chunks: list[bytes] = []
        buf = ctypes.create_string_buffer(4096)
        while True:
            read_n = wintypes.DWORD(0)
            ok = _ReadFile(handle, buf, len(buf), ctypes.byref(read_n), None)
            if read_n.value > 0:
                chunks.append(buf.raw[: read_n.value])
                joined = b"".join(chunks)
                if b"\n" in joined:
                    line = joined.split(b"\n", 1)[0].decode("utf-8", "replace").strip()
                    return json.loads(line) if line else None
            if not ok:
                break
        if chunks:
            line = b"".join(chunks).decode("utf-8", "replace").strip()
            return json.loads(line) if line else None
        return None
    except (OSError, ValueError):
        return None
    finally:
        _CloseHandle(handle)


def _spawn_daemon(
    exe: Path, pipe_name: str, idle_seconds: int, state_path: Path, env: dict[str, str]
) -> bool:
    cmd = [str(exe), "daemon", pipe_name, str(idle_seconds), str(state_path)]
    new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
    cwd = exe.parent
    try:
        subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=bridge.HIDDEN | new_group | breakaway,
            close_fds=True,
        )
        return True
    except OSError:
        try:
            subprocess.Popen(
                cmd,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=bridge.HIDDEN | new_group,
                close_fds=True,
            )
            return True
        except OSError:
            return False


def _ensure_daemon_ready(exe: Path, env: dict[str, str], idle_seconds: int) -> str | None:
    from creo_mechdog import flight_recorder

    session_id = env.get("MECHDOG_CREO_SESSION_ID", "")
    pipe = daemon_pipe_name(bridge.ROOT, session_id)
    state_path = daemon_state_file(bridge.ROOT)
    meta_path = state_path.with_suffix(".meta.json")
    exe_sha = _file_sha256(exe)

    # Retire running daemon if worker binary changed since daemon started.
    meta = _read_state(meta_path)
    if exe_sha and meta.get("exe_sha256") and meta.get("exe_sha256") != exe_sha:
        flight_recorder.record_event(
            phase="daemon_retire_stale",
            operation="daemon",
            daemon_state="retiring",
        )
        _pipe_exchange(pipe, {"cmd": "shutdown"}, timeout_ms=500)
        time.sleep(0.15)

    ping = _pipe_exchange(pipe, {"cmd": "ping"}, timeout_ms=400)
    if isinstance(ping, dict) and ping.get("ok") is True:
        flight_recorder.record_event(
            phase="daemon_connect_warm",
            operation="daemon",
            daemon_state="warm",
        )
        return pipe

    t0 = time.monotonic()
    if not _spawn_daemon(exe, pipe, idle_seconds, state_path, env):
        flight_recorder.record_event(
            phase="daemon_spawn_failed",
            operation="daemon",
            daemon_state="spawn_failed",
        )
        return None
    if exe_sha:
        try:
            meta_path.write_text(
                json.dumps({"exe_sha256": exe_sha, "pipe_name": pipe}), encoding="utf-8"
            )
        except OSError:
            pass

    deadline = time.monotonic() + STARTUP_WAIT_SECONDS
    while time.monotonic() < deadline:
        ping = _pipe_exchange(pipe, {"cmd": "ping"}, timeout_ms=400)
        if isinstance(ping, dict) and ping.get("ok") is True:
            flight_recorder.record_event(
                phase="daemon_spawn_ready",
                operation="daemon",
                duration_ms=(time.monotonic() - t0) * 1000.0,
                daemon_state="warm",
            )
            return pipe
        time.sleep(0.12)
    flight_recorder.record_event(
        phase="daemon_startup_timeout",
        operation="daemon",
        duration_ms=(time.monotonic() - t0) * 1000.0,
        daemon_state="startup_timeout",
    )
    return None


def shutdown_daemon(root: Path | None = None) -> bool:
    """Gracefully stop any active warm daemon for this workspace."""
    pipe = daemon_pipe_name(root)
    resp = _pipe_exchange(pipe, {"cmd": "shutdown"}, timeout_ms=500)
    return bool(isinstance(resp, dict) and resp.get("ok"))


def is_eligible_for_daemon(request: dict[str, Any]) -> bool:
    if not isinstance(request, dict):
        return False
    if request.get("reconciliation"):
        return False
    model = request.get("model")
    if isinstance(model, dict) and model.get("model_type") == "drawing":
        return False
    return True


def run_generic_via_daemon(
    exe: Path,
    directory: Path,
    request: dict[str, Any],
) -> int | None:
    """Attempt to execute a generic job via the warm worker daemon.

    Returns the worker returncode on completion, or ``None`` if the daemon is
    disabled, ineligible, unavailable, or requests cold-worker fallback.
    """
    from creo_mechdog import flight_recorder

    job_id = directory.name
    model_obj = request.get("model") if isinstance(request, dict) else None
    model_id = model_obj.get("model_id") if isinstance(model_obj, dict) else None

    idle = daemon_idle_seconds()
    if idle <= 0:
        return None
    if not is_eligible_for_daemon(request):
        # Drawing and reconciliation jobs run in a cold worker and may cycle the
        # Toolkit connection during checkpoint reload; release any warm daemon
        # connection first so Creo never sees two concurrent async connections.
        flight_recorder.record_event(
            phase="daemon_fallback",
            job_id=job_id,
            model_id=model_id,
            operation="generic",
            daemon_state="ineligible",
            note="reconciliation_or_drawing",
        )
        shutdown_daemon()
        return None
    real_popen = getattr(bridge, "_REAL_POPEN", None)
    if real_popen is not None and getattr(subprocess, "Popen", None) is not real_popen:
        return None
    if not exe.is_file():
        return None
    env = bridge.native_environment()
    pipe = _ensure_daemon_ready(exe, env, idle)
    if not pipe:
        flight_recorder.record_event(
            phase="daemon_fallback",
            job_id=job_id,
            model_id=model_id,
            operation="generic",
            daemon_state="unavailable",
            note="daemon_not_ready",
        )
        return None
    t0 = time.monotonic()
    resp = _pipe_exchange(
        pipe,
        {"cmd": "generic", "job_dir": str(directory)},
        timeout_ms=2000,
    )
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    if not isinstance(resp, dict):
        flight_recorder.record_event(
            phase="daemon_fallback",
            job_id=job_id,
            model_id=model_id,
            operation="generic",
            duration_ms=elapsed_ms,
            daemon_state="pipe_error",
            note="empty_or_invalid_pipe_response",
        )
        return None
    if resp.get("fallback_cold") or not resp.get("ok"):
        flight_recorder.record_event(
            phase="daemon_fallback",
            job_id=job_id,
            model_id=model_id,
            operation="generic",
            duration_ms=elapsed_ms,
            daemon_state="fallback_cold",
            note=str(resp.get("reason") or "daemon_requested_cold_fallback"),
        )
        return None
    rc = resp.get("returncode")
    if isinstance(rc, int) and not isinstance(rc, bool):
        flight_recorder.record_event(
            phase="daemon_dispatch_done",
            job_id=job_id,
            model_id=model_id,
            operation="generic",
            duration_ms=elapsed_ms,
            returncode=rc,
            daemon_state="warm",
        )
        return rc
    flight_recorder.record_event(
        phase="daemon_fallback",
        job_id=job_id,
        model_id=model_id,
        operation="generic",
        duration_ms=elapsed_ms,
        daemon_state="invalid_returncode",
    )
    return None
