"""Bounded background Creo startup, coordinated across local MCP processes."""

from __future__ import annotations

import ctypes
import errno
import hashlib
import itertools
import logging
import msvcrt
import os
import subprocess
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

import pythoncom
import pywintypes
import win32com.client
import win32process
import win32security

from creo_mechdog import bridge, panel_session_guard, session_candidates, session_choice
from creo_mechdog.blend_callback import callback_advisory, callback_setup_status
from creo_mechdog.bridge_parts.startup_runner_mixin import CreoStartupRunnerMixin
from creo_mechdog.lock_files import open_lock_file
from creo_mechdog.startup_state import (  # noqa: F401
    StartupStateError,
    archive_preboot_state,
    read_startup_state,
)
from creo_mechdog.window_observations import (
    classify_blocking_dialogs,
    connection_guidance,
    window_observations,
)
from creo_mechdog.windows_boot import BOOT_QUERY_BUDGET_SECONDS, boot_info  # noqa: F401

LOG = logging.getLogger(__name__)
ACTIVE = {
    "checking",
    "waiting_for_channel",
    "building_worker",
    "connecting",
    "starting",
    "waiting_for_connection",
}
PREPARATION_BUDGET = 180
READY_FRESHNESS_SECONDS = 30
# BUG-139: the old hard-coded 2 s probe never let a slow Toolkit handshake
# (observed between 2 s and 9 s) succeed. Default above the measured ceiling
# and let operators raise it for cold hosts.
DEFAULT_PROBE_TIMEOUT_SECONDS = 15
# A recent independent connected probe can keep admission open even when the
# startup coordinator snapshot has regressed to a non-ready terminal state.
RECENT_CONNECTED_GRACE_SECONDS = READY_FRESHNESS_SECONDS
FAILURE_CODES = {
    "disabled": "automatic_startup_disabled",
    "launch_failed": "launch_failed",
    "configuration_error": "configuration_error",
    "selection_required": "session_selection_required",
    "lock_error": "coordination_lock_access",
    "panel_session_locked": "panel_session_locked",
    "timeout": "startup_timeout",
}
_RETRY_ID_LOCK = threading.Lock()
_RETRY_ID_COUNTER = itertools.count(1)


def _session_not_found(native: dict | None) -> bool:
    return bool(
        isinstance(native, dict)
        and not native.get("connected")
        and (
            native.get("toolkit_code") == -4
            or native.get("connection_state") == "not_found_or_unreadable"
        )
    )


def _stale_session_diagnosis(native: dict | None, observed: dict | None) -> dict | None:
    """Report a persistent session lookup failure after the startup recheck."""
    if not _session_not_found(native):
        return None
    if not isinstance(observed, dict) or not observed.get("available"):
        return None
    procs = observed.get("processes")
    if not isinstance(procs, list) or not any(
        isinstance(p, dict) and p.get("matches") is not False for p in procs
    ):
        return None
    return {
        "stale_session_detected": True,
        "diagnosis": "stale_session_needs_restart",
        "reason": (
            "The existing Creo process was still running after repeated Toolkit "
            "session lookup failures within the startup connection budget."
        ),
        "next_steps": [
            "Close the existing Creo window(s) and call creo_startup_status(retry=true) "
            "(preferred; existing Creo processes are never killed automatically).",
            "Alternative: call creo_startup_status(retry=true, force_new_session=true) to launch "
            "a fresh Creo session alongside the unreachable process. Note: if the old process is "
            "still registered with nmsd, Toolkit may then report -36 (selection_required), in "
            "which case either close the older PID(s) listed in session_candidates or pass the "
            "new session_id from Creo Session Info.",
        ],
    }


def _deadline_at(monotonic_deadline: float | None) -> str | None:
    """Convert a monotonic budget deadline to wall-clock ISO-8601 when known."""
    if monotonic_deadline is None:
        return None
    remaining = monotonic_deadline - time.monotonic()
    return (datetime.now(timezone.utc) + timedelta(seconds=remaining)).isoformat()


def _iso_age_seconds(value: object) -> float | None:
    """Seconds since an ISO-8601 timestamp, or None when it is unparseable."""
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - stamp).total_seconds())


def _pid_alive(pid: object) -> bool | None:
    """Whether a recorded pid still runs; None when it cannot be determined."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    try:
        return process_identity(pid) is not None
    except (OSError, RuntimeError):
        return None


def classify_startup_owner(evidence: dict) -> dict:
    """Name who owns the startup build/channel a snapshot describes (BUG-240).

    A fresh client used to see ``building_worker``/``startup_build`` with
    ``coordinator_running=true`` and could not tell its own coordinator from
    another live client or a leftover owner record. The classification uses
    only recorded evidence; nothing here starts, stops or repairs anything.
    """
    own_pid = evidence.get("own_pid")
    own_running = evidence.get("own_coordinator_running") is True
    owner = evidence.get("channel_owner") or {}
    owner_pid = owner.get("pid")
    owner_alive = evidence.get("channel_owner_pid_alive")
    shared = evidence.get("shared_state") or {}
    shared_pid = shared.get("coordinator_pid")
    shared_alive = evidence.get("shared_coordinator_pid_alive")
    shared_active = shared.get("state") in ACTIVE

    if isinstance(owner_pid, int) and not isinstance(owner_pid, bool):
        if owner_pid == own_pid:
            classification, basis = "this_connection", "toolkit_owner_file"
        elif owner_alive is True:
            classification, basis = "other_client", "toolkit_owner_file"
        elif owner_alive is False:
            classification, basis = "stale_owner", "toolkit_owner_file"
        else:
            classification, basis = "unknown", "toolkit_owner_file"
    elif shared_active:
        if isinstance(shared_pid, int) and not isinstance(shared_pid, bool):
            if shared_pid == own_pid or own_running:
                classification, basis = "this_connection", "shared_startup_state"
            elif shared_alive is True:
                classification, basis = "other_client", "shared_startup_state"
            elif shared_alive is False:
                classification, basis = "stale_owner", "shared_startup_state"
            else:
                classification, basis = "unknown", "shared_startup_state"
        else:
            # An active phase without a coordinator pid is a record written
            # before pids were published: it cannot be attributed to a client.
            classification, basis = "stale_owner", "shared_startup_state"
    elif own_running:
        classification, basis = "this_connection", "own_coordinator_thread"
    else:
        classification, basis = "none", "no_recorded_owner"

    interpretations = {
        "this_connection": (
            "The startup build/channel belongs to this MCP connection; keep polling "
            "creo_startup_status until the phase budget ends it. It is not another client."
        ),
        "other_client": (
            "Another live MCP client owns the startup build/channel; this connection is "
            "waiting for it rather than hung. Keep the session connected and poll until "
            "the owner finishes. The owner file names a process, and only a failed lock "
            "acquisition proves contention."
        ),
        "stale_owner": (
            "The recorded owner is not running, so the record is leftover. Do not delete "
            "reservations automatically: inspect jobs/models, then request an explicit "
            "creo_startup_status(retry=true)."
        ),
        "unknown": (
            "An owner is recorded but its liveness cannot be determined; treat the phase "
            "as still in flight and poll before retrying."
        ),
        "none": "No startup build or channel owner is recorded for this snapshot.",
    }
    result = {
        "classification": classification,
        "basis": basis,
        "interpretation": interpretations[classification],
        "own_pid": own_pid,
        "own_coordinator_running": own_running,
    }
    if owner:
        result["channel_owner"] = owner
        result["channel_owner_pid_alive"] = owner_alive
    if shared:
        result["shared_state"] = shared
        result["shared_coordinator_pid_alive"] = shared_alive
    return result


def _retry_explanation(state: str, *, allowed: bool, blocked_by: str | None, running: bool) -> dict:
    """Explain retry timing without inventing a schedule the service cannot keep."""
    if state == "ready":
        reason = "No retry is needed while state=ready; readiness is never rechecked automatically."
    elif allowed:
        reason = (
            "The service never schedules an automatic retry. retry_allowed=true means an "
            "explicit creo_startup_status(retry=true) may be requested now; no future time "
            "is promised."
        )
    else:
        blocked = blocked_by or "the current phase is not terminal"
        reason = (
            f"No retry time can be guaranteed while {blocked}; the service does not "
            "queue or schedule retries. Poll creo_startup_status"
            + (" until the coordinator call returns." if running else " for a terminal phase.")
        )
    return {"next_allowed_retry_at": None, "next_allowed_retry_reason": reason}


def _startup_args(value: object) -> tuple[str, ...]:
    """Extra parametric.exe arguments; a PSF's own RUN= additions are dropped."""
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("creo_startup_args must be an array of strings")
    args: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item:
            raise ValueError("creo_startup_args items must be non-empty strings")
        if any(character in item for character in "\r\n\0"):
            raise ValueError("creo_startup_args items cannot contain control characters")
        args.append(item)
    return tuple(args)


@dataclass(frozen=True)
class Settings:
    executable: Path
    psf: Path
    auto_start: bool
    timeout: int
    selected: bool
    args: tuple[str, ...] = ()
    probe_timeout: int = DEFAULT_PROBE_TIMEOUT_SECONDS
    total_budget: int = PREPARATION_BUDGET + 120

    @classmethod
    def load(cls) -> Settings:
        value = bridge.config()
        auto = value.get("auto_start_creo", True)
        timeout = value.get("creo_startup_timeout_seconds", 120)
        probe_timeout = value.get("creo_probe_timeout_seconds", DEFAULT_PROBE_TIMEOUT_SECONDS)
        total_budget = value.get("startup_total_budget_seconds")
        if not isinstance(auto, bool):
            raise ValueError("auto_start_creo must be a boolean")
        if isinstance(timeout, bool) or not isinstance(timeout, int) or not 10 <= timeout <= 600:
            raise ValueError("creo_startup_timeout_seconds must be an integer from 10 to 600")
        if (
            isinstance(probe_timeout, bool)
            or not isinstance(probe_timeout, int)
            or not 1 <= probe_timeout <= 60
        ):
            raise ValueError("creo_probe_timeout_seconds must be an integer from 1 to 60")
        if total_budget is None:
            total_budget = timeout + PREPARATION_BUDGET
        elif (
            isinstance(total_budget, bool)
            or not isinstance(total_budget, int)
            or not 60 <= total_budget <= 1800
            or total_budget < timeout
        ):
            raise ValueError(
                "startup_total_budget_seconds must be an integer from 60 to 1800, "
                "at least creo_startup_timeout_seconds"
            )
        if not isinstance(value.get("creo_root"), str) or not value["creo_root"]:
            raise ValueError("creo_root must be an absolute installation path")
        root = Path(value["creo_root"])
        if not root.is_absolute():
            raise ValueError("creo_root must be absolute")
        executable = root / "Parametric/bin/parametric.exe"
        configured_psf = value.get("creo_startup_psf")
        if configured_psf is not None and not isinstance(configured_psf, str):
            raise ValueError("creo_startup_psf must be an absolute .psf path")
        psf = Path(configured_psf or root / "Parametric/bin/parametric.psf")
        if not psf.is_absolute() or psf.suffix.lower() != ".psf":
            raise ValueError("creo_startup_psf must be an absolute .psf path")
        selected = value.get("creo_session_id", "")
        if not isinstance(selected, str) or any(c in selected for c in "\r\n\0"):
            raise ValueError("creo_session_id must be a string without control characters")
        # FEAT-072: a session selected at runtime outranks config.json for this
        # process, so a client can leave `selection_required` without a restart.
        effective = session_choice.selected(value) or ""
        args = _startup_args(value.get("creo_startup_args"))
        # Missing launch files do not prevent reuse or manual connection when
        # automatic startup is disabled; validate them immediately before launch.
        return cls(
            executable.resolve(),
            psf.resolve(),
            auto,
            timeout,
            bool(effective),
            args,
            probe_timeout=probe_timeout,
            total_budget=total_budget,
        )


_kernel = ctypes.WinDLL("kernel32", use_last_error=True)


class _ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("pid", wintypes.DWORD),
        ("heap", ctypes.c_size_t),
        ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("name", wintypes.WCHAR * 260),
    ]


def _api(name: str, arguments: tuple, result: type):
    fn = getattr(_kernel, name)
    fn.argtypes = arguments
    fn.restype = result
    return fn


_snapshot = _api("CreateToolhelp32Snapshot", (wintypes.DWORD, wintypes.DWORD), wintypes.HANDLE)
_first = _api("Process32FirstW", (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)), wintypes.BOOL)
_next = _api("Process32NextW", (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)), wintypes.BOOL)
_close = _api("CloseHandle", (wintypes.HANDLE,), wintypes.BOOL)
_open = _api("OpenProcess", (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE)
_image = _api(
    "QueryFullProcessImageNameW",
    (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)),
    wintypes.BOOL,
)
_session = _api(
    "ProcessIdToSessionId", (wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)), wintypes.BOOL
)
_times = _api(
    "GetProcessTimes", (wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)), wintypes.BOOL
)
_terminate = _api("TerminateProcess", (wintypes.HANDLE, wintypes.UINT), wintypes.BOOL)


def _user_sid(handle: int) -> str:
    token = win32security.OpenProcessToken(handle, 8)  # TOKEN_QUERY
    try:
        return win32security.ConvertSidToStringSid(
            win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        )
    finally:
        token.Close()


class DesktopLaunch:
    """Explorer does not expose a launcher handle; readiness remains unconfirmed."""

    returncode = None

    def poll(self) -> None:
        return None


def launch_creo(settings: Settings, directory: Path) -> DesktopLaunch:
    """Ask the existing interactive Explorer to launch outside MCP cleanup jobs."""
    pythoncom.CoInitialize()
    desktop = shell = None
    try:
        desktop = (
            win32com.client.Dispatch("Shell.Application").Windows().FindWindowSW(0, 0, 8, 0, 1)
        )
        if desktop is None:
            raise RuntimeError(
                "The interactive Explorer desktop is unavailable; open Creo manually"
            )
        tid, pid = win32process.GetWindowThreadProcessId(desktop.HWND)
        if not tid or pid <= 0:
            raise RuntimeError(
                "Cannot verify the interactive Explorer window from this desktop; open Creo manually"
            )
        session_id = wintypes.DWORD()
        if not _session(pid, ctypes.byref(session_id)) or session_id.value != windows_session():
            raise RuntimeError("Explorer belongs to another Windows session; open Creo manually")
        identity = process_identity(pid)
        expected = Path(os.environ["SYSTEMROOT"]) / "explorer.exe"
        if not identity or os.path.normcase(identity["image"]) != os.path.normcase(str(expected)):
            raise RuntimeError("Cannot verify the interactive Explorer process; open Creo manually")
        handle = _open(0x1000, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if _user_sid(handle) != _user_sid(-1):
                raise RuntimeError("Explorer belongs to another user; open Creo manually")
        finally:
            _close(handle)
        shell = desktop.Document.Application
        # Explorer supplies its normal desktop environment and starts Creo
        # outside the stdio host's KILL_ON_JOB_CLOSE tree. Its installed PSF
        # supplies GUI runtime/license settings; worker-specific DLL paths are
        # kept out of the GUI process. ShellExecute's return is NOT readiness.
        # Extra arguments must follow the PSF on parametric.exe; the PSF's own
        # RUN= line ignores them, and copying the PSF breaks %CREOAPP_DIRECTORY%.
        shell.ShellExecute(
            str(settings.executable),
            subprocess.list2cmdline([str(settings.psf), *settings.args]),
            str(directory),
            "open",
            1,
        )
        return DesktopLaunch()
    except pywintypes.com_error as exc:
        raise RuntimeError(
            f"Explorer launch request failed (HRESULT={exc.hresult}); inspect the desktop"
        ) from None
    finally:
        shell = desktop = None
        pythoncom.CoUninitialize()


def windows_session() -> int:
    value = wintypes.DWORD()
    if not _session(os.getpid(), ctypes.byref(value)):
        raise ctypes.WinError(ctypes.get_last_error())
    return value.value


def process_identity(pid: int) -> dict | None:
    handle = _open(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        if ctypes.get_last_error() in (87, 1168):
            return None
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        name = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(name))
        created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if not _image(handle, 0, name, ctypes.byref(size)) or not _times(
            handle,
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if exited.dwLowDateTime or exited.dwHighDateTime:
            return None
        return {
            "pid": pid,
            "created": created.dwLowDateTime | (created.dwHighDateTime << 32),
            "image": name.value,
        }
    finally:
        _close(handle)


def process_snapshot(settings: Settings, observed: dict | None = None) -> dict:
    """Best-effort read-only Creo process identities for probe reports.

    A failed connection alone cannot distinguish "Creo exited" from "the IPC
    endpoint died while the process survives"; this snapshot makes the
    difference observable without connecting Toolkit."""
    try:
        observed = inventory(settings) if observed is None else observed
    except (OSError, RuntimeError) as exc:
        return {"available": False, "reason": f"inventory_failed_{type(exc).__name__}"}
    windows = window_observations({p["pid"] for p in observed["processes"]})
    processes = []
    for identity in observed["processes"]:
        created = identity.get("created")
        created_at = None
        if isinstance(created, int):
            try:
                created_at = (
                    datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=created / 10)
                ).isoformat()
            except (OverflowError, OSError, ValueError):
                created_at = None
        image = identity.get("image") or ""
        processes.append(
            {
                "pid": identity.get("pid"),
                "name": Path(image).name if image else None,
                "created_at": created_at,
                "created_filetime": created,
                "image": image,
                "matches": identity.get("matches"),
                "windows": windows.get(identity.get("pid"), {"state": "unknown"}),
            }
        )
    return {
        "available": True,
        "observed_at": bridge.now(),
        "uncertain": observed["uncertain"],
        "processes": processes,
    }


def close_unresponsive_sessions(
    settings: Settings | None = None,
    *,
    wait_seconds: float = 3.0,
) -> dict:
    """FEAT-199: Explicitly terminate only Creo session groups observed Not Responding.

    Never called automatically; requires explicit caller opt-in via
    ``creo_startup_status(retry=true, close_unresponsive_sessions=true)``.
    Only groups with ``responsive_status == "not_responding"`` (a visible
    top-level window reported hung by ``IsHungAppWindow``) are targeted, and
    each PID's creation timestamp is re-checked immediately before termination
    to guard against PID reuse.
    """
    cfg = settings if settings is not None else Settings.load()
    snap = process_snapshot(cfg)
    if not snap.get("available"):
        return {
            "requested": True,
            "terminated_groups": [],
            "terminated_pids": [],
            "skipped_reason": snap.get("reason") or "process_snapshot_unavailable",
            "errors": [],
        }
    selection = session_choice.describe(bridge.config())
    candidates_payload = session_candidates.build(snap, selection)
    groups = candidates_payload.get("session_groups") or []
    unresponsive = [g for g in groups if g.get("responsive_status") == "not_responding"]
    if not unresponsive:
        return {
            "requested": True,
            "terminated_groups": [],
            "terminated_pids": [],
            "skipped_reason": "no_visible_unresponsive_session_observed",
            "session_group_count": len(groups),
            "errors": [],
        }

    created_by_pid = {
        int(row["pid"]): row.get("created_filetime")
        for row in snap.get("processes", [])
        if isinstance(row, dict) and isinstance(row.get("pid"), int)
    }
    terminated_pids: list[int] = []
    terminated_groups: list[dict] = []
    errors: list[dict] = []
    for grp in unresponsive:
        grp_terminated: list[int] = []
        for pid in grp.get("pids") or []:
            try:
                ident = process_identity(pid)
                if ident is None:
                    continue
                expected_created = created_by_pid.get(pid)
                if expected_created is not None and ident.get("created") != expected_created:
                    errors.append({"pid": pid, "reason": "pid_reused_before_terminate"})
                    continue
                handle = _open(0x0001, False, pid)  # PROCESS_TERMINATE
                if not handle:
                    err = ctypes.get_last_error()
                    if err not in (87, 1168):
                        errors.append({"pid": pid, "reason": f"open_failed_winerror_{err}"})
                    continue
                try:
                    if _terminate(handle, 1):
                        terminated_pids.append(pid)
                        grp_terminated.append(pid)
                    else:
                        err = ctypes.get_last_error()
                        errors.append({"pid": pid, "reason": f"terminate_failed_winerror_{err}"})
                finally:
                    _close(handle)
            except OSError as exc:
                errors.append({"pid": pid, "reason": f"os_error_{type(exc).__name__}: {exc}"})
        if grp_terminated:
            terminated_groups.append(
                {
                    "group_id": grp.get("group_id"),
                    "started_at": grp.get("started_at"),
                    "terminated_pids": grp_terminated,
                }
            )

    if terminated_pids and wait_seconds > 0:
        deadline = time.monotonic() + min(float(wait_seconds), 5.0)
        while time.monotonic() < deadline:
            still_alive = [p for p in terminated_pids if _pid_alive(p) is True]
            if not still_alive:
                break
            time.sleep(0.15)

    return {
        "requested": True,
        "terminated_groups": terminated_groups,
        "terminated_pids": terminated_pids,
        "skipped_reason": None if terminated_pids else "no_matching_unresponsive_pid_terminated",
        "errors": errors,
    }


def inventory(settings: Settings) -> dict:
    """Check exact executable paths in this Windows session, without WMI/shells."""
    snapshot = _snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    processes = []
    uncertain = False
    session_id = windows_session()
    expected = {
        os.path.normcase(str(settings.executable)),
        os.path.normcase(
            str(settings.executable.parents[2] / "Common Files/x86e_win64/obj/xtop.exe")
        ),
    }
    try:
        entry = _ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        more = _first(snapshot, ctypes.byref(entry))
        while more:
            if entry.name.lower() in ("xtop.exe", "parametric.exe"):
                target_session = wintypes.DWORD()
                if not _session(entry.pid, ctypes.byref(target_session)):
                    try:
                        # None means OpenProcess proved the pid absent or
                        # GetProcessTimes reported its exit. Any live identity
                        # or query error remains an identity conflict.
                        if process_identity(entry.pid) is not None:
                            uncertain = True
                    except OSError:
                        uncertain = True
                elif target_session.value == session_id:
                    try:
                        identity = process_identity(entry.pid)
                        if identity:
                            processes.append(
                                {
                                    **identity,
                                    "matches": os.path.normcase(identity["image"]) in expected,
                                }
                            )
                    except OSError:
                        uncertain = True
            more = _next(snapshot, ctypes.byref(entry))
        if ctypes.get_last_error() not in (0, 18):  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        _close(snapshot)
    return {"processes": processes, "uncertain": uncertain}


class BlockingDialogError(RuntimeError):
    """Structured rejection when a matching Creo process shows a blocking UI dialog (BUG-404)."""

    def __init__(self, blocking_dialogs: dict):
        self.payload = {
            "status": "blocked_by_dialog",
            "error_code": "CREO_UI_BLOCKING_DIALOG",
            "job_created": False,
            "worker_invoked": False,
            "auto_clicked": False,
            "blocking_dialogs": blocking_dialogs,
            "message": (
                blocking_dialogs.get("guidance")
                or "Blocking Creo dialog detected; resolve it manually before resubmitting."
            ),
        }
        super().__init__(self.payload["message"])


def check_blocking_dialogs(settings: Settings | None = None) -> dict:
    """Read-only check for blocking dialogs on matching Creo processes."""
    try:
        cfg = Settings.load() if settings is None else settings
        snap = process_snapshot(cfg)
    except (ValueError, OSError, RuntimeError) as exc:
        return {
            "status": "probe_failed",
            "blocking": None,
            "dialogs": [],
            "non_blocking_dialogs": [],
            "target_pids": [],
            "main_window_enabled": None,
            "observed_at": bridge.now(),
            "probe_error": f"settings_or_snapshot_error_{type(exc).__name__}",
            "auto_click_performed": False,
            "guidance": (
                "Could not probe Creo windows before submission; absence of dialogs is not proven."
            ),
        }
    return classify_blocking_dialogs(snap)


class CoordinatorBusy(RuntimeError):
    pass


class CoordinatorLockError(RuntimeError):
    """The startup lock file could not be opened (BUG-057).

    An open failure is a lock access error, never channel contention and never
    a configuration verdict; ``payload`` keeps the original OS error code.
    """

    def __init__(self, payload: dict):
        super().__init__(
            f"Startup coordination lock could not be opened ({payload.get('phase')}, "
            f"winerror={payload.get('winerror')}); this is a lock access error, not a "
            "configuration error and not another coordinator holding the lock"
        )
        self.payload = payload


@contextmanager
def coordination_lock(directory: Path) -> Iterator[None]:
    directory.mkdir(parents=True, exist_ok=True)
    try:
        stream = open_lock_file(directory / "startup.lock")
    except OSError as exc:
        raise CoordinatorLockError(
            {
                "kind": "lock_access_error",
                "phase": "open",
                "winerror": getattr(exc, "winerror", None),
                "errno": exc.errno,
                "filename": str(directory / "startup.lock"),
                "message": str(exc),
            }
        ) from exc
    with stream:
        # Windows permits locking past EOF. Writing an initial byte before the
        # lock races with another first-time coordinator already holding it.
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise CoordinatorLockError(
                    {
                        "kind": "lock_access_error",
                        "phase": "byte_lock",
                        "winerror": getattr(exc, "winerror", None),
                        "errno": exc.errno,
                        "filename": str(stream.name),
                        "message": str(exc),
                    }
                ) from exc
            raise CoordinatorBusy(
                "Another MCP process is checking/starting this Creo target"
            ) from exc
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


class CreoStartup(CreoStartupRunnerMixin):
    def __init__(self, directory: Path | None = None):
        self._directory_override = directory
        self._mutex = threading.RLock()
        self._thread: threading.Thread | None = None
        self._retry_requested = False
        self._retry_for_attempt: int | None = None
        self._stop = threading.Event()
        self._directory: Path | None = None
        self._attempt_deadline: float | None = None
        self._attempt_started: float | None = None
        self._phase_deadline: float | None = None
        self._requested_at = bridge.now()
        self._retry_id = self._new_retry_id()
        self._prior_shared_retry_id: str | None = None
        self._prior_shared_updated_at: str | None = None
        self._expired = False
        # BUG-139: operator override and a recent independent connected probe can
        # keep admission open when the coordinator snapshot is not ready.
        self._force_ready = False
        self._force_ready_at: str | None = None
        self._last_connected_monotonic: float | None = None
        self._state = {
            "state": "checking",
            "phase": "checking",
            "connected": False,
            "message": "Startup detection has not completed",
            "retry_allowed": False,
            "retry_id": self._retry_id,
            "started_at": self._requested_at,
            "deadline_at": None,
            "phase_deadline_at": None,
            "failure_code": None,
            "terminal_reason": None,
            "retry_blocked_by": "startup_in_progress",
            "budget_scope": "total",
            "phase_budget_scope": "phase",
            **_retry_explanation(
                "checking", allowed=False, blocked_by="startup_in_progress", running=True
            ),
        }

    @staticmethod
    def _new_retry_id() -> str:
        """Stable identity for one explicit startup/retry attempt."""
        with _RETRY_ID_LOCK:
            seq = next(_RETRY_ID_COUNTER)
        material = f"{os.getpid()}:{seq}:{time.perf_counter_ns()}:{bridge.now()}"
        return hashlib.sha256(material.encode()).hexdigest()[:12]

    def _shared_satisfies_attempt(self, shared: dict) -> bool:
        """Return True only when a terminal shared snapshot was produced for or after this attempt."""
        if shared.get("state") in ACTIVE:
            return False
        updated_at = shared.get("updated_at", "")
        if updated_at < self._requested_at:
            return False
        if (
            self._prior_shared_retry_id is not None
            and shared.get("retry_id") == self._prior_shared_retry_id
        ):
            return False
        if (
            self._prior_shared_retry_id is None
            and self._prior_shared_updated_at is not None
            and updated_at == self._prior_shared_updated_at
        ):
            return False
        return True

    def _publish(self, state: str, message: str, *, shared: bool = True, **fields) -> dict:
        with self._mutex:
            # A ready publish carrying verified_at is a genuine Toolkit handshake
            # that landed in this process; it must not be downgraded to timeout
            # just because the deadline ticked over while the probe was running
            # (BUG-139 race: success right before the budget expires).
            verified_ready = state == "ready" and fields.get("verified_at") is not None
            if any(
                time.monotonic() >= limit
                for limit in (self._attempt_deadline, self._phase_deadline)
                if limit is not None
            ):
                self._expired = True
            if self._expired and not verified_ready and (state in ACTIVE or state == "ready"):
                state = "timeout"
                fields.pop("diagnosis", None)
                message = "Startup total budget expired; inspect the in-flight phase and occupying job before retrying. Existing Creo and reservations were preserved."
            retained = {
                key: self._state[key]
                for key in (
                    "launch_reserved",
                    "launch_attempt",
                    "auto_start_enabled",
                    "selected_session_configured",
                    "coordination_error",
                    "launch_state_known",
                    "automatic_launch_allowed",
                    "startup_recovery",
                )
                if key in self._state
            }
            if state == "timeout":
                retained.update(
                    {
                        key: self._state[key]
                        for key in ("busy", "native", "in_flight_phase", "probe_attempts")
                        if key in self._state
                    }
                )
            retry_allowed = state not in ACTIVE and state != "ready"
            blocked_by = fields.get("retry_blocked_by")
            if blocked_by is None and state in ACTIVE:
                blocked_by = "startup_in_progress"
            previous_phase = self._state.get("phase") or self._state.get("state")
            phase = (
                retained.get("in_flight_phase") or previous_phase or state
                if state == "timeout"
                else state
            )
            value = {
                **retained,
                "state": state,
                "phase": phase,
                "connected": state == "ready",
                "message": message,
                "retry_allowed": retry_allowed,
                "retry_id": self._retry_id,
                "started_at": self._requested_at,
                "deadline_at": _deadline_at(self._attempt_deadline),
                "phase_deadline_at": _deadline_at(self._phase_deadline),
                "failure_code": FAILURE_CODES.get(state),
                "terminal_reason": message if retry_allowed else None,
                "retry_blocked_by": blocked_by,
                "budget_scope": "total",
                "phase_budget_scope": "phase",
                **_retry_explanation(
                    state, allowed=retry_allowed, blocked_by=blocked_by, running=True
                ),
                "updated_at": bridge.now(),
                "coordinator_pid": os.getpid(),
                "phase_deadline_monotonic": self._phase_deadline,
                **fields,
            }
            self._state = value
        if shared and self._directory:
            bridge.write_json(self._directory / "state.json", value, durable=True)
            with (self._directory / "startup.log").open("a", encoding="utf-8") as log:
                log.write(
                    f"{value['updated_at']} state={state} connected={value['connected']} message={message}\n"
                )
        return value

    def status(self) -> dict:
        with self._mutex:
            value = dict(self._state)
            running = bool(self._thread and self._thread.is_alive())
            if running and self._attempt_deadline is not None:
                phase_deadline = self._phase_deadline or value.get("phase_deadline_monotonic")
                effective_deadline = (
                    min(self._attempt_deadline, phase_deadline)
                    if phase_deadline is not None
                    else self._attempt_deadline
                )
                value["remaining_budget_seconds"] = max(
                    0, self._attempt_deadline - time.monotonic()
                )
                value["deadline_at"] = _deadline_at(self._attempt_deadline)
                if phase_deadline is not None:
                    value["phase_remaining_budget_seconds"] = max(
                        0, phase_deadline - time.monotonic()
                    )
                    value["phase_deadline_at"] = _deadline_at(phase_deadline)
                if time.monotonic() >= effective_deadline and value.get("state") in ACTIVE:
                    self._expired = True
                    value.update(
                        state="timeout",
                        phase=value.get("in_flight_phase") or value.get("phase") or "timeout",
                        connected=False,
                        retry_allowed=False,
                        in_flight_phase=self._state.get(
                            "in_flight_phase", self._state.get("state")
                        ),
                        failure_code=FAILURE_CODES["timeout"],
                        diagnosis=None,
                        message="Startup phase/total budget expired while the coordinator call is still in flight. No second coordinator or Creo will be started; inspect its phase, occupying job and build logs. Retry after that call returns. If it never returns, preserve jobs/models and restart the MCP connector; do not delete reservations or terminate Creo as automatic recovery.",
                    )
                    self._state = dict(value)
            health = bridge.channel_health()
            verified_at = value.get("verified_at")
            # Only an observation made after the verification may revoke it. A
            # record written later but observed earlier (a job that failed before
            # a subsequent retry succeeded) is stale (BUG-204).
            if value.get("connected") and bridge.connection_failure_invalidates(
                health, verified_at
            ):
                value.update(
                    state="timeout",
                    connected=False,
                    retry_allowed=not running,
                    message=(
                        "Toolkit verification was invalidated by a subsequent failure; inspect "
                        "channel_health and request explicit retry "
                        f"({bridge.channel_failure_source(health)})"
                    ),
                    channel_health=health,
                )
                self._state = dict(value)
            age = None
            if verified_at:
                age = max(
                    0,
                    (
                        datetime.now(timezone.utc) - datetime.fromisoformat(verified_at)
                    ).total_seconds(),
                )
            value.update(
                snapshot=True,
                verification_age_seconds=age,
                stale=not value.get("connected") or age is None or age > READY_FRESHNESS_SECONDS,
                coordinator_running=running,
            )
            value["startup_owner"] = self._startup_owner(running)
            # ready/connected describe the stored observation for compatibility;
            # a read-only status call cannot establish a current connection.
            value["connection_verification"] = (
                "unverified_stale_snapshot" if value["stale"] else "recent_snapshot"
            )
            value["current_connected"] = None if value["stale"] else value.get("connected")
            if value["stale"] and value.get("connected"):
                value["message"] = (
                    "Startup snapshot expired; current connection is unverified. "
                    "state/connected describe the last verification only. "
                    "Use creo_session_status for an explicit current check."
                )
            if self._phase_deadline is not None:
                value["phase_deadline_at"] = _deadline_at(self._phase_deadline)
            value.setdefault("retry_id", self._retry_id)
            value.setdefault("started_at", self._requested_at)
            value.setdefault("phase", value.get("state"))
            value.setdefault("deadline_at", None)
            value.setdefault("phase_deadline_at", None)
            value.setdefault("remaining_budget_seconds", None)
            value.setdefault("phase_remaining_budget_seconds", None)
            value["budget_scope"] = "total"
            value["phase_budget_scope"] = "phase"
            value["budget_active"] = running and self._attempt_deadline is not None
            current_state = value.get("state")
            allowed = bool(value.get("retry_allowed")) and not running
            value["retry_allowed"] = allowed
            blocked_by = None
            if not allowed and current_state != "ready":
                blocked_by = (
                    "coordinator_running"
                    if running
                    else "startup_in_progress"
                    if current_state in ACTIVE
                    else None
                )
            value["retry_blocked_by"] = blocked_by
            value.update(
                _retry_explanation(
                    current_state, allowed=allowed, blocked_by=blocked_by, running=running
                )
            )
            terminal = current_state not in ACTIVE and current_state != "ready"
            value["failure_code"] = FAILURE_CODES.get(current_state) if terminal else None
            value["terminal_reason"] = value.get("message") if terminal else None
            value["force_ready"] = self._force_ready
            value["force_ready_at"] = self._force_ready_at
            recent_probe = self._recent_connected_probe()
            value["recent_connected_probe"] = recent_probe
            # BUG-320: when the coordinator is in an active checking phase while
            # the underlying Toolkit channel already reported connected, make it
            # explicit that job admission is open and no retry is needed.
            identity_conflict = current_state == "selection_required"
            admission_open = bool(
                value.get("connected")
                or (self._force_ready and not identity_conflict)
                or (recent_probe.get("available") and not identity_conflict)
            )
            if health.get("toolkit_code") == -97 and bridge.connection_failure_invalidates(
                health, verified_at
            ):
                value["session_stop_required"] = True
                admission_open = False
            else:
                value.pop("session_stop_required", None)
            value["admission_open"] = admission_open
            if current_state in ACTIVE:
                est_rem = value.get("phase_remaining_budget_seconds")
                if est_rem is None and self._phase_deadline is not None:
                    est_rem = round(max(0.0, self._phase_deadline - time.monotonic()), 1)
                value["estimated_remaining_seconds"] = est_rem
                if recent_probe.get("available") and not identity_conflict:
                    value["recommended_action"] = "proceed_or_wait"
                    value["retry_next_step"] = (
                        "Underlying Toolkit channel is already connected (admission_open=true); "
                        "you can submit jobs now or wait briefly for the background check to finish "
                        "without calling retry=true."
                    )
            if value.get("current_connected") and current_state == "ready":
                advisory = self._callback_advisory_status()
                if advisory is not None:
                    value["callback_advisory"] = advisory
            value.pop("phase_deadline_monotonic", None)
            return value

    @staticmethod
    def _callback_advisory_status() -> dict | None:
        try:
            artifacts = callback_setup_status(bridge.ROOT / "build")
            return callback_advisory(bridge.callback_admission_status(artifacts))
        except (OSError, ValueError, RuntimeError):
            return None

    def _startup_owner(self, running: bool) -> dict:
        """Gather read-only owner evidence and classify it (BUG-240, gap 5.10)."""
        evidence: dict = {
            "own_pid": os.getpid(),
            "own_coordinator_running": running,
        }
        try:
            owner = bridge.toolkit_owner()
        except (OSError, ValueError):
            owner = {}
        if owner:
            evidence["channel_owner"] = owner
            evidence["channel_owner_pid_alive"] = _pid_alive(owner.get("pid"))
        directory = self._directory or self._directory_override
        if directory is not None:
            try:
                shared = read_startup_state(directory / "state.json", bridge.read_json)
            except (StartupStateError, OSError, ValueError):
                shared = {}
            if shared:
                evidence["shared_state"] = {
                    key: shared[key]
                    for key in ("state", "phase", "coordinator_pid", "retry_id", "updated_at")
                    if key in shared
                }
                evidence["shared_coordinator_pid_alive"] = _pid_alive(shared.get("coordinator_pid"))
        return classify_startup_owner(evidence)

    def start(
        self,
        retry: bool = False,
        session_id: str | None = None,
        *,
        clear_session_id: bool = False,
        force_new_session: bool = False,
    ) -> dict:
        if force_new_session:
            if not retry:
                raise ValueError(
                    "force_new_session=true requires retry=true to probe and launch a fresh Creo session"
                )
            if session_id is not None or clear_session_id:
                raise ValueError(
                    "force_new_session=true cannot be combined with session_id or clear_session_id"
                )
        # FEAT-072: a retry may name the session to connect to. The choice is
        # process-local, applies to every worker this service starts and never
        # lands in config.json; without a retry nothing would be re-verified, so
        # the two cannot be separated.
        if session_id is not None or clear_session_id:
            if not retry:
                raise session_choice.SelectionError(
                    "Selecting a Creo session rechecks the connection: pass retry=true with "
                    "session_id, or retry=true with clear_session_id=true"
                )
            if session_id is not None and clear_session_id:
                raise session_choice.SelectionError(
                    "Pass either session_id or clear_session_id=true, not both"
                )
            if session_id is not None:
                session_choice.set_override(session_id)
            else:
                session_choice.clear_override()
        with self._mutex:
            prior_snapshot: dict | None = None
            directory = self._directory or self._directory_override
            state_path = directory / "state.json" if directory else None
            if retry:
                if directory is None:
                    try:
                        directory = self._target_directory(Settings.load())
                    except (ValueError, OSError):
                        directory = None
                state_path = directory / "state.json" if directory else None
                try:
                    prior = (
                        read_startup_state(state_path, bridge.read_json)
                        if state_path
                        else self._state
                    )
                    prior_snapshot = prior
                    self._retry_for_attempt = prior.get("launch_attempt", 0)
                except StartupStateError:
                    # Start a bounded, non-launching recheck instead of throwing
                    # synchronously from the public retry tool. Never authorize
                    # replacing an unknown launch reservation with attempt zero.
                    self._retry_for_attempt = None
            if self._thread and self._thread.is_alive():
                # A client may request retry while startup is still checking a
                # previous reservation. Keep the request instead of dropping it.
                self._retry_requested |= retry
                return self.status()
            if prior_snapshot is None:
                if state_path:
                    try:
                        prior_snapshot = read_startup_state(state_path, bridge.read_json)
                    except (StartupStateError, ValueError, OSError):
                        prior_snapshot = self._state
                else:
                    prior_snapshot = self._state
            self._prior_shared_retry_id = (
                prior_snapshot.get("retry_id") if isinstance(prior_snapshot, dict) else None
            )
            self._prior_shared_updated_at = (
                prior_snapshot.get("updated_at") if isinstance(prior_snapshot, dict) else None
            )
            self._retry_requested = retry
            self._expired = False
            self._attempt_started = time.monotonic()
            self._requested_at = bridge.now()
            # One identity per started attempt; polling status never creates a new one.
            self._retry_id = self._new_retry_id()
            self._attempt_deadline = None
            self._phase_deadline = None
            self._stop.clear()
            self._state = {
                "state": "checking",
                "phase": "checking",
                "connected": False,
                "message": "Checking Creo startup and connection",
                "retry_allowed": False,
                "retry_id": self._retry_id,
                "started_at": self._requested_at,
                "deadline_at": None,
                "phase_deadline_at": None,
                "failure_code": None,
                "terminal_reason": None,
                "retry_blocked_by": "startup_in_progress",
                "budget_scope": "total",
                "phase_budget_scope": "phase",
                **_retry_explanation(
                    "checking", allowed=False, blocked_by="startup_in_progress", running=True
                ),
            }
            self._thread = threading.Thread(
                target=self._run,
                args=(retry, force_new_session),
                name="creo-startup",
                daemon=True,
            )
            self._thread.start()
            return dict(self._state)

    def stop(self) -> None:
        # Do not kill Creo, cancel an in-flight native call, or block MCP shutdown.
        self._stop.set()

    def _recent_connected_probe(self) -> dict:
        """Return whether a recent shared probe observed an open Toolkit channel.

        ``bridge.channel_health`` is written by every probe (the coordinator loop
        and the live ``creo_session_status`` tool), so a connected observation
        there can keep admission open even when this coordinator snapshot has
        regressed to a non-ready terminal state (BUG-139 admission downgrade).
        """
        try:
            health = bridge.channel_health()
        except (OSError, ValueError):
            return {"available": False, "checked_at": None, "age_seconds": None}
        checked_at = health.get("checked_at")
        age = _iso_age_seconds(checked_at)
        available = (
            bool(health.get("connected"))
            and age is not None
            and age <= RECENT_CONNECTED_GRACE_SECONDS
        )
        return {"available": available, "checked_at": checked_at, "age_seconds": age}

    def force_ready(self, *, enabled: bool) -> dict:
        """Operator override to open admission despite a non-ready snapshot.

        The override is a flag only: it does not rewrite the coordinator
        snapshot, so clearing it restores the real readiness picture and a
        genuine probe can still overwrite the state normally.
        """
        with self._mutex:
            self._force_ready = bool(enabled)
            if enabled:
                self._force_ready_at = bridge.now()
                self._last_connected_monotonic = time.monotonic()
            else:
                self._force_ready_at = None
        return self.status()

    def wait_for_initial_probe(self, seconds: float) -> None:
        """Join only the initial startup thread. Never wait for a modeling job."""
        with self._mutex:
            thread = self._thread
            state = self._state.get("state")
        if (
            thread
            and thread.is_alive()
            and state in ("building_worker", "checking", "waiting_for_connection")
        ):
            thread.join(timeout=seconds)

    def require_ready(self) -> None:
        value = self.status()
        if value.get("session_stop_required"):
            raise RuntimeError(
                "Creo IPC -97. Stop submissions and preserve PID, trail, traceback and worker logs. "
                "Verify session health before reconnecting."
            )
        if value["connected"]:
            return
        identity_conflict = value["state"] == "selection_required"
        if self._force_ready and not identity_conflict:
            return
        recent = value.get("recent_connected_probe") or {}
        if recent.get("available") and not identity_conflict:
            return
        native = value.get("native") or {}
        try:
            probe_timeout = Settings.load().probe_timeout
        except (ValueError, OSError):
            probe_timeout = DEFAULT_PROBE_TIMEOUT_SECONDS
        toolkit_code = native.get("toolkit_code")
        if toolkit_code == -11:
            recovery = (
                "Recovery: the Creo session refused the Toolkit connection "
                "(PRO_TK_COMM_ERROR, -11). Restart Creo, then call "
                "creo_startup_status(retry=true) and resubmit; retries against the same "
                "process keep returning -11. No modeling job was queued."
            )
        else:
            recovery = (
                "Recovery: call creo_startup_status(retry=true) to re-verify the channel "
                "(add force_new_session=true only when the session must be relaunched), "
                "then resubmit. No modeling job was queued."
            )
        raise RuntimeError(
            f"Creo is not ready ({value['state']}): {value['message']}; "
            f"last toolkit_code={toolkit_code!r}, connect_timeout_seconds={probe_timeout}. "
            f"{recovery}"
        )

    def session_report(self, snapshot: dict | None = None) -> dict:
        """Read-only selection and candidate view (FEAT-072).

        Never probes Toolkit, changes a selection or launches Creo; ``status()``
        stays cheap because admission calls it on every submission, so this is
        attached only where a client explicitly asks about sessions.
        """
        try:
            settings = Settings.load()
            observed = process_snapshot(settings) if snapshot is None else snapshot
        except (ValueError, OSError, RuntimeError) as exc:
            return {
                "selection": session_choice.describe({}),
                "candidates": {
                    "read_only": True,
                    "available": False,
                    "reason": f"configuration_or_inventory_error_{type(exc).__name__}",
                    "count": 0,
                },
                "blocking_dialogs": classify_blocking_dialogs(
                    {
                        "available": False,
                        "reason": f"configuration_or_inventory_error_{type(exc).__name__}",
                    }
                ),
            }
        try:
            selection = session_choice.describe(bridge.config())
            evidence = session_candidates.recorded_fingerprint(bridge.ROOT)
        except (ValueError, OSError, RuntimeError):
            selection = session_choice.describe({})
            evidence = {"available": False, "reason": "evidence_unreadable"}
        blocking_dialogs = classify_blocking_dialogs(observed)
        return {
            "selection": selection,
            "candidates": session_candidates.build(observed, selection, evidence),
            "blocking_dialogs": blocking_dialogs,
            "dialog_guidance": connection_guidance(observed)
            if blocking_dialogs.get("blocking") is True
            or any(
                p.get("windows", {}).get("possible_dialogs") for p in observed.get("processes", [])
            )
            else None,
        }

    def session_keys(self, snapshot: dict | None = None) -> dict:
        report = self.session_report(snapshot)
        return {
            "session_selection": report["selection"],
            "session_candidates": report["candidates"],
            **(
                {"blocking_dialogs": report["blocking_dialogs"]}
                if "blocking_dialogs" in report
                else {}
            ),
            **(
                {"dialog_guidance": report["dialog_guidance"]}
                if report.get("dialog_guidance")
                else {}
            ),
        }

    def _publish_panel_lock(self, exc: panel_session_guard.PanelSessionLocked) -> dict:
        holder = {
            key: exc.holder[key]
            for key in (
                "model_id",
                "job_id",
                "profile_id",
                "state",
                "status",
                "reason",
                "created_at",
            )
            if key in exc.holder
        }
        model_id = holder.get("model_id")
        steps = (
            [
                f"Call creo_reconcile_model(model_id={model_id!r}, mode='inspect').",
                "After confirming the panel is closed, follow the available "
                "confirm_panel_closed action with confirm_panel_closed=true.",
            ]
            if model_id
            else [str(exc)]
        )
        return self._publish(
            "panel_session_locked",
            f"{exc} " + " ".join(steps) if model_id else str(exc),
            shared=False,
            panel_session_guard=holder or None,
            next_steps=steps,
        )

    def session_status(self) -> dict:
        with self._mutex:
            running = bool(self._thread and self._thread.is_alive())
        if running:
            state = self.status()
            return {
                **(state.get("native") or {}),
                **state,
                "mode": "startup_snapshot",
                "live_probe": {
                    "performed": False,
                    "queued": False,
                    "reason": "startup coordinator is running; no second Toolkit probe was started",
                },
                "startup": state,
                **self.session_keys(),
            }
        try:
            settings = Settings.load()
            snapshot = process_snapshot(settings)
        except (ValueError, OSError) as exc:
            settings = None
            snapshot = {"available": False, "reason": f"configuration_error_{type(exc).__name__}"}
        probe_timeout = (
            settings.probe_timeout if settings is not None else DEFAULT_PROBE_TIMEOUT_SECONDS
        )
        try:
            native = bridge.session_status(
                connect_timeout_seconds=probe_timeout, build_worker=False
            )
        except bridge.ToolkitBusy as exc:
            return {
                "connected": False,
                "connection_state": "busy",
                **exc.payload,
                "mode": "explicit_live",
                "channel_policy": "busy_rejects_immediately",
                "live_probe": {
                    "performed": False,
                    "busy": True,
                    "queued": False,
                    "second_channel_opened": False,
                    "reason": (
                        "another operation holds the single Toolkit channel; this probe "
                        "returned immediately without queueing, retrying or opening a second channel"
                    ),
                },
                "creo_process_snapshot": snapshot,
                "blocking_dialogs": classify_blocking_dialogs(snapshot),
                "startup": self.status(),
            }
        except panel_session_guard.PanelSessionLocked as exc:
            self._publish_panel_lock(exc)
            state = self.status()
            return {
                **state,
                "mode": "explicit_live",
                "connection_state": "panel_session_locked",
                "live_probe": {"performed": False, "busy": False, "queued": False},
                "creo_process_snapshot": snapshot,
                "startup": state,
                **self.session_keys(snapshot),
            }
        except (RuntimeError, OSError) as exc:
            native = {
                "connected": False,
                "connection_state": "probe_failed",
                "message": f"Toolkit probe failed ({type(exc).__name__}); inspect the session and worker, then request explicit retry",
            }
        if native.get("connected"):
            self._last_connected_monotonic = time.monotonic()
            self._publish(
                "ready",
                "Toolkit connection verified",
                shared=False,
                native=native,
                verified_at=bridge.now(),
            )
        else:
            stale = (
                _stale_session_diagnosis(native, snapshot)
                if self.status().get("diagnosis") == "stale_session_needs_restart"
                else None
            )
            base_guidance = connection_guidance(snapshot)
            if stale is not None:
                native["stale_session_detected"] = True
                native["diagnosis"] = stale["diagnosis"]
                native["next_steps"] = stale["next_steps"]
                native["connection_guidance"] = stale["next_steps"][0] + " " + base_guidance
            else:
                native["connection_guidance"] = base_guidance
            self._publish(
                "timeout",
                (
                    "Existing Creo process is unreachable (toolkit_code=-4 / PRO_TK_E_NOT_FOUND); "
                    "close Creo and call creo_startup_status(retry=true), or pass "
                    "creo_startup_status(retry=true, force_new_session=true)"
                    if stale is not None
                    else "Toolkit connection is no longer available; inspect Creo and request creo_startup_status(retry=true)"
                ),
                shared=False,
                native=native,
                **(
                    {
                        "stale_session_detected": True,
                        "diagnosis": stale["diagnosis"],
                        "next_steps": stale["next_steps"],
                    }
                    if stale is not None
                    else {}
                ),
            )
        # This read-only tool can recognize a manually opened session, but must
        # not turn a failed query into an implicit GUI launch/recovery request.
        result = {
            **native,
            "mode": "explicit_live",
            "channel_policy": "single_channel_busy_rejects_immediately",
            "live_probe": {"performed": True, "busy": False, "queued": False},
            "creo_process_snapshot": snapshot,
            "startup": self.status(),
            **self.session_keys(snapshot),
        }
        if native.get("connected"):
            advisory = self._callback_advisory_status()
            if advisory is not None:
                result["callback_advisory"] = advisory
        return result
