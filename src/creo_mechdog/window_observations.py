"""Read-only top-level window observations; absence never proves a process is dead."""

from __future__ import annotations

import ctypes
from ctypes import wintypes


def dialog_kind(title: str) -> str | None:
    return {
        "安全警告": "security_warning",
        "security warning": "security_warning",
        "检索": "retrieve_or_recovery",
        "retrieve": "retrieve_or_recovery",
        "自动回溯信息": "crash_traceback",
        "automatic traceback information": "crash_traceback",
    }.get(title.strip().casefold())


def _enumerate_windows(pids: set[int]) -> list[tuple[int, bool, bool, str | None]]:
    user = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    enumerate_windows = user.EnumWindows
    enumerate_windows.argtypes = (callback_type, wintypes.LPARAM)
    enumerate_windows.restype = wintypes.BOOL
    process_id = user.GetWindowThreadProcessId
    process_id.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    process_id.restype = wintypes.DWORD
    visible = user.IsWindowVisible
    visible.argtypes = (wintypes.HWND,)
    visible.restype = wintypes.BOOL
    hung = user.IsHungAppWindow
    hung.argtypes = (wintypes.HWND,)
    hung.restype = wintypes.BOOL
    caption = user.GetWindowTextW
    caption.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    caption.restype = ctypes.c_int
    rows = []

    @callback_type
    def observe(handle: int, parameter: int) -> bool:
        pid = wintypes.DWORD()
        if process_id(handle, ctypes.byref(pid)) and pid.value in pids:
            shown = bool(visible(handle))
            buf = ctypes.create_unicode_buffer(96)
            kind = dialog_kind(buf.value) if shown and caption(handle, buf, len(buf)) else None
            rows.append((pid.value, shown, bool(hung(handle)), kind))
        return True

    if not enumerate_windows(observe, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return rows


def window_observations(pids: set[int]) -> dict[int, dict]:
    """Inspect this desktop only; retain only allowlisted dialog categories."""
    if not pids:
        return {}
    try:
        rows = _enumerate_windows(pids)
    except OSError as error:
        return {
            pid: {"state": "unknown", "windows_error": getattr(error, "winerror", None)}
            for pid in pids
        }
    result = {}
    for pid in pids:
        owned = [(visible, hung) for owner, visible, hung, *_ in rows if owner == pid]
        count = sum(visible for visible, _ in owned)
        hung = any(value for _, value in owned)
        visible_hung = any(visible and value for visible, value in owned)
        entry = {
            "state": "visible" if count else "hidden_only" if owned else "none_observed",
            "top_level_count": len(owned),
            "visible_count": count,
            "hung_window_observed": hung,
            "visible_hung_window_observed": visible_hung,
            "hung_implies_modal": False,
            "possible_dialogs": sorted({r[3] for r in rows if r[0] == pid and len(r) > 3 and r[3]}),
            "window_title": None,
            "window_title_unavailable_reason": (
                "Window contents are not read. Only known caption categories are retained "
                "and must not activate windows or send messages."
            ),
            "scope": "current Windows desktop; window absence does not prove process failure",
        }
        if hung and not visible_hung:
            # 0.49.0 feedback: the hidden launcher window's message timeout is
            # routinely read as "Creo is unresponsive" even while jobs succeed.
            entry["hung_window_note"] = (
                "hung_window_observed is a hidden-window message-timeout signal, not proof "
                "that the Creo session is unresponsive or modal; visible_hung_window_observed "
                "is the visible-window signal."
            )
        result[pid] = entry
    return result


_PRECHECKS = (
    "Before any recovery step, confirm the intended Windows session/desktop and target "
    "Creo process, account for unsaved models and unknown or pending jobs, and keep "
    "diagnostics (this snapshot, trail files and worker logs) for later analysis."
)
_OPERATOR_ONLY_ENDING = (
    "Ending a Creo process is an explicit operator recovery choice only: it is never "
    "performed automatically and is never a precondition for retry."
)


def connection_guidance(snapshot: dict) -> str:
    matching = [p for p in snapshot.get("processes", []) if p.get("matches")]
    windows = [p.get("windows", {}) for p in matching]
    dialogs = {d for w in windows for d in w.get("possible_dialogs", [])}
    if dialogs:
        return (
            f"Possible Creo dialog(s) {sorted(dialogs)}. Stop submissions. "
            "The operator decides security warnings and recovery prompts. "
            "For a traceback preserve PID, trail, traceback and worker timeline. " + _PRECHECKS
        )
    states = [w.get("state", "unknown") for w in windows]
    if any(w.get("visible_hung_window_observed") for w in windows):
        return (
            "A visible matching Creo window was observed hung. A hung window is a "
            "different condition from an active feature Dashboard or modal "
            "warning/dialog (those keep the window responsive), and observing it does "
            "not prove the root cause of the connection failure; finish or cancel any "
            "reachable Dashboard or dialog manually. "
            + _PRECHECKS
            + " "
            + _OPERATOR_ONLY_ENDING
            + " This snapshot does not authorize clearing any protection."
        )
    if states and all(s in ("hidden_only", "none_observed") for s in states):
        hidden_hung = (
            " Hung hidden windows were observed on matching processes; hidden launcher "
            "windows are reported separately from visible main windows and do not by "
            "themselves prove the whole Creo session is stuck or its root cause."
            if any(w.get("hung_window_observed") for w in windows)
            else ""
        )
        return (
            "Matching Creo processes have no visible top-level window on this desktop. "
            "Check the intended Windows desktop/session and startup state; this does "
            "not prove a dead process and does not authorize ending it."
            + hidden_hung
            + " "
            + _PRECHECKS
            + " "
            + _OPERATOR_ONLY_ENDING
        )
    if "visible" in states:
        return (
            "Check Creo for an active feature Dashboard or modal warning/dialog "
            "(distinct from a hung window), finish or cancel it manually, then "
            "explicitly recheck readiness; a visible window does not prove Toolkit "
            "readiness. " + _PRECHECKS
        )
    return (
        "Window state is unconfirmed; check the intended Creo session and startup "
        "dialogs before retrying. " + _PRECHECKS
    )
