"""Read-only top-level window observations; absence never proves a process is dead."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
from typing import Any

GW_OWNER = 4
_FILE_BROWSER_CHILD_CLASSES = frozenset(
    {
        "combobox",
        "comboboxex32",
        "syslistview32",
        "systreeview32",
        "listbox",
        "directuihwnd",
        "edit",
    }
)
_BLOCKING_DIALOG_CATEGORIES = frozenset(
    {
        "security_warning",
        "crash_traceback",
        "crash_recovery",
    }
)
_OPERATOR_ACTIONS = {
    "security_warning": (
        "Review and manually close/answer the Creo security warning dialog in the Creo GUI "
        "(never auto-clicked), then recheck creo_session_status before resubmitting."
    ),
    "crash_traceback": (
        "Preserve PID, trail file, traceback text and worker logs; manually dismiss the "
        "automatic traceback dialog before rechecking creo_session_status."
    ),
    "crash_recovery": (
        "Manually choose Retrieve or Cancel on the Creo crash-recovery dialog in the Creo GUI "
        "(never auto-clicked), then recheck creo_session_status before resubmitting."
    ),
}


def dialog_kind(title: str) -> str | None:
    return {
        "安全警告": "security_warning",
        "security warning": "security_warning",
        "检索": "retrieve_or_recovery",
        "retrieve": "retrieve_or_recovery",
        "自动回溯信息": "crash_traceback",
        "automatic traceback information": "crash_traceback",
    }.get(title.strip().casefold())


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _probe_child_classes(user: Any, hwnd: int) -> list[str]:
    """Read-only child class names for a single allowlisted retrieve/recovery dialog."""
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    enum_children = user.EnumChildWindows
    enum_children.argtypes = (wintypes.HWND, callback_type, wintypes.LPARAM)
    enum_children.restype = wintypes.BOOL
    class_name_fn = user.GetClassNameW
    class_name_fn.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    class_name_fn.restype = ctypes.c_int
    classes: list[str] = []

    @callback_type
    def visit_child(child: int, _param: int) -> bool:
        buf = ctypes.create_unicode_buffer(128)
        if class_name_fn(child, buf, len(buf)):
            classes.append(buf.value)
        return len(classes) < 256

    enum_children(hwnd, visit_child, 0)
    return classes


def _enumerate_windows(pids: set[int]) -> list[dict[str, Any]]:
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
    enabled = user.IsWindowEnabled
    enabled.argtypes = (wintypes.HWND,)
    enabled.restype = wintypes.BOOL
    hung = user.IsHungAppWindow
    hung.argtypes = (wintypes.HWND,)
    hung.restype = wintypes.BOOL
    get_window = user.GetWindow
    get_window.argtypes = (wintypes.HWND, wintypes.UINT)
    get_window.restype = wintypes.HWND
    caption = user.GetWindowTextW
    caption.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    caption.restype = ctypes.c_int
    class_name_fn = user.GetClassNameW
    class_name_fn.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    class_name_fn.restype = ctypes.c_int
    rows: list[dict[str, Any]] = []

    @callback_type
    def observe(handle: int, _parameter: int) -> bool:
        pid = wintypes.DWORD()
        if process_id(handle, ctypes.byref(pid)) and pid.value in pids:
            shown = bool(visible(handle))
            is_enabled = bool(enabled(handle))
            is_hung = bool(hung(handle))
            owner_hwnd = int(get_window(handle, GW_OWNER) or 0)
            cbuf = ctypes.create_unicode_buffer(128)
            cls_name = cbuf.value if class_name_fn(handle, cbuf, len(cbuf)) else ""
            kind: str | None = None
            is_main = False
            child_classes: list[str] | None = None
            if shown:
                buf = ctypes.create_unicode_buffer(96)
                if caption(handle, buf, len(buf)):
                    raw_title = buf.value
                    kind = dialog_kind(raw_title)
                    is_main = "creo parametric" in raw_title.casefold()
                if kind == "retrieve_or_recovery":
                    child_classes = _probe_child_classes(user, handle)
            rows.append(
                {
                    "pid": int(pid.value),
                    "hwnd": int(handle),
                    "owner_hwnd": owner_hwnd,
                    "visible": shown,
                    "enabled": is_enabled,
                    "hung": is_hung,
                    "class_name": cls_name,
                    "dialog_kind": kind,
                    "is_main_window": is_main,
                    "child_classes": child_classes,
                }
            )
        return True

    if not enumerate_windows(observe, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return rows


def _normalize_row(raw: Any) -> dict[str, Any]:
    """Normalize rich window dicts and legacy 3/4-tuple test fixtures."""
    if isinstance(raw, dict):
        return {
            "pid": int(raw["pid"]),
            "hwnd": raw.get("hwnd"),
            "owner_hwnd": raw.get("owner_hwnd"),
            "visible": bool(raw.get("visible")),
            "enabled": raw.get("enabled"),
            "hung": bool(raw.get("hung")),
            "class_name": raw.get("class_name"),
            "dialog_kind": raw.get("dialog_kind"),
            "is_main_window": bool(raw.get("is_main_window")),
            "child_classes": raw.get("child_classes"),
        }
    pid = int(raw[0])
    visible = bool(raw[1])
    hung = bool(raw[2])
    kind = raw[3] if len(raw) > 3 else None
    return {
        "pid": pid,
        "hwnd": None,
        "owner_hwnd": None,
        "visible": visible,
        "enabled": None,
        "hung": hung,
        "class_name": None,
        "dialog_kind": kind if visible else None,
        "is_main_window": False,
        "child_classes": None,
    }


def _classify_retrieve_dialog(
    row: dict[str, Any], main_window_enabled: bool | None
) -> tuple[str, str]:
    """Distinguish crash-recovery retrieve prompt from ordinary file-open/retrieve dialogs.

    Never treat the bare title "检索"/"Retrieve" alone as crash recovery: require
    either explicit structural evidence that it is not a file-browser dialog
    (when child class inspection is available) or an explicit modal block on the
    main window with an owned dialog. When evidence is insufficient, classify as
    ``retrieve_or_recovery`` (ambiguous, not proven crash recovery).
    """
    child_classes = row.get("child_classes")
    if isinstance(child_classes, list):
        lowered = {str(c).casefold() for c in child_classes if c}
        has_browser_ui = (
            bool(lowered & {"syslistview32", "systreeview32", "directuihwnd", "comboboxex32"})
            or ({"combobox", "edit"} <= lowered)
            or ({"listbox", "edit"} <= lowered)
        )
        if has_browser_ui:
            return "ordinary_retrieve_dialog", "child_controls_match_file_browser"
        if main_window_enabled is False:
            return "crash_recovery", "non_browser_modal_retrieve_with_main_window_disabled"
        # Short modal prompt without browser tree/list/combo controls.
        return "crash_recovery", "non_browser_retrieve_prompt"
    if main_window_enabled is False and row.get("owner_hwnd") not in (None, 0):
        return "crash_recovery", "owned_retrieve_dialog_with_main_window_disabled"
    return "retrieve_or_recovery", "title_only_insufficient_for_crash_recovery"


def window_observations(pids: set[int]) -> dict[int, dict]:
    """Inspect this desktop only; retain only allowlisted dialog categories."""
    if not pids:
        return {}
    observed_at = _utc_now()
    try:
        raw_rows = _enumerate_windows(pids)
    except OSError as error:
        return {
            pid: {
                "state": "unknown",
                "observed_at": observed_at,
                "windows_error": getattr(error, "winerror", None),
                "windows_error_message": str(error),
                "possible_dialogs": [],
                "blocking_dialog_details": [],
                "non_blocking_dialogs": [],
                "main_window_enabled": None,
            }
            for pid in pids
        }
    rows = [_normalize_row(raw) for raw in raw_rows]
    result = {}
    for pid in pids:
        pid_rows = [r for r in rows if r["pid"] == pid]
        visible_rows = [r for r in pid_rows if r["visible"]]
        count = len(visible_rows)
        hung = any(r["hung"] for r in pid_rows)
        visible_hung = any(r["hung"] for r in visible_rows)
        main_rows = [r for r in visible_rows if r["is_main_window"] and r["enabled"] is not None]
        if not main_rows:
            main_rows = [
                r
                for r in visible_rows
                if r["dialog_kind"] is None
                and r["owner_hwnd"] in (0, None)
                and r["enabled"] is not None
            ]
        main_enabled: bool | None = (
            all(bool(r["enabled"]) for r in main_rows) if main_rows else None
        )
        possible_dialogs: set[str] = set()
        blocking_details: list[dict[str, Any]] = []
        non_blocking: list[dict[str, Any]] = []
        for r in visible_rows:
            raw_kind = r["dialog_kind"]
            if not raw_kind:
                continue
            possible_dialogs.add(raw_kind)
            if raw_kind == "retrieve_or_recovery":
                resolved_kind, basis = _classify_retrieve_dialog(r, main_enabled)
                if resolved_kind == "crash_recovery":
                    blocking_details.append(
                        {
                            "pid": pid,
                            "category": "crash_recovery",
                            "raw_category": raw_kind,
                            "basis": basis,
                            "visible": True,
                            "owner_present": r["owner_hwnd"] not in (None, 0),
                            "main_window_enabled": main_enabled,
                            "modal_blocking": main_enabled is False,
                            "class_name": r["class_name"],
                            "operator_action": _OPERATOR_ACTIONS["crash_recovery"],
                        }
                    )
                else:
                    non_blocking.append(
                        {
                            "pid": pid,
                            "category": resolved_kind,
                            "raw_category": raw_kind,
                            "basis": basis,
                            "is_crash_recovery": False,
                            "main_window_enabled": main_enabled,
                            "class_name": r["class_name"],
                        }
                    )
            elif raw_kind in _BLOCKING_DIALOG_CATEGORIES:
                blocking_details.append(
                    {
                        "pid": pid,
                        "category": raw_kind,
                        "raw_category": raw_kind,
                        "basis": "allowlisted_caption",
                        "visible": True,
                        "owner_present": r["owner_hwnd"] not in (None, 0),
                        "main_window_enabled": main_enabled,
                        "modal_blocking": main_enabled is False,
                        "class_name": r["class_name"],
                        "operator_action": _OPERATOR_ACTIONS[raw_kind],
                    }
                )
        entry = {
            "state": "visible" if count else "hidden_only" if pid_rows else "none_observed",
            "observed_at": observed_at,
            "top_level_count": len(pid_rows),
            "visible_count": count,
            "hung_window_observed": hung,
            "visible_hung_window_observed": visible_hung,
            "hung_implies_modal": False,
            "main_window_enabled": main_enabled,
            "possible_dialogs": sorted(possible_dialogs),
            "blocking_dialog_details": blocking_details,
            "non_blocking_dialogs": non_blocking,
            "window_title": None,
            "window_title_unavailable_reason": (
                "Window contents are not read. Only known caption categories are retained."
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


def classify_blocking_dialogs(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Summarize UI blocking dialogs for matching Creo processes.

    Distinguishes three explicit states:
    - ``blocking`` (``blocking=True``): confirmed blocking dialog on a matching PID.
    - ``none`` (``blocking=False``): probe succeeded and no blocking dialog was observed.
    - ``probe_failed`` (``blocking=None``): process inventory or window enumeration failed.
    """
    if not isinstance(snapshot, dict):
        return {
            "status": "probe_failed",
            "blocking": None,
            "dialogs": [],
            "non_blocking_dialogs": [],
            "target_pids": [],
            "main_window_enabled": None,
            "observed_at": None,
            "probe_error": "process_snapshot_missing",
            "auto_click_performed": False,
            "guidance": "Window probe unavailable; verify the target Creo GUI manually.",
        }
    observed_at = snapshot.get("observed_at")
    if not snapshot.get("available"):
        return {
            "status": "probe_failed",
            "blocking": None,
            "dialogs": [],
            "non_blocking_dialogs": [],
            "target_pids": [],
            "main_window_enabled": None,
            "observed_at": observed_at,
            "probe_error": snapshot.get("reason") or "process_snapshot_unavailable",
            "auto_click_performed": False,
            "guidance": (
                "Process/window probe failed; absence of reported dialogs does NOT prove "
                "the Creo UI is unblocked. Check the Creo window manually."
            ),
        }
    processes = snapshot.get("processes") if isinstance(snapshot.get("processes"), list) else []
    matching = [p for p in processes if isinstance(p, dict) and p.get("matches")]
    target_pids = [p.get("pid") for p in matching if isinstance(p.get("pid"), int)]
    dialogs: list[dict[str, Any]] = []
    non_blocking: list[dict[str, Any]] = []
    probe_errors: list[dict[str, Any]] = []
    main_enabled_values: list[bool] = []
    for proc in matching:
        win = proc.get("windows") if isinstance(proc.get("windows"), dict) else {}
        if win.get("state") == "unknown":
            probe_errors.append(
                {
                    "pid": proc.get("pid"),
                    "windows_error": win.get("windows_error"),
                    "message": win.get("windows_error_message") or "window_state_unknown",
                }
            )
            continue
        if isinstance(win.get("main_window_enabled"), bool):
            main_enabled_values.append(win["main_window_enabled"])
        pid_val = proc.get("pid")
        details = win.get("blocking_dialog_details")
        if isinstance(details, list) and details:
            for item in details:
                if isinstance(item, dict):
                    dialogs.append(item)
        else:
            # Compatibility with lightweight test fixtures carrying only possible_dialogs.
            for kind in win.get("possible_dialogs") or []:
                if kind in _BLOCKING_DIALOG_CATEGORIES:
                    dialogs.append(
                        {
                            "pid": pid_val,
                            "category": kind,
                            "raw_category": kind,
                            "basis": "possible_dialogs_fixture",
                            "visible": True,
                            "main_window_enabled": win.get("main_window_enabled"),
                            "modal_blocking": win.get("main_window_enabled") is False,
                            "operator_action": _OPERATOR_ACTIONS[kind],
                        }
                    )
        for item in win.get("non_blocking_dialogs") or []:
            if isinstance(item, dict):
                non_blocking.append(item)
    main_window_enabled: bool | None = all(main_enabled_values) if main_enabled_values else None
    if dialogs:
        categories = sorted({str(d.get("category")) for d in dialogs if d.get("category")})
        return {
            "status": "blocking",
            "blocking": True,
            "dialogs": dialogs,
            "non_blocking_dialogs": non_blocking,
            "target_pids": target_pids,
            "main_window_enabled": main_window_enabled,
            "observed_at": observed_at,
            "probe_error": None,
            "auto_click_performed": False,
            "guidance": (
                f"Blocking Creo dialog(s) detected: {categories}. New job submissions are "
                "rejected without creating jobs, invoking the native worker, or clicking any "
                "dialog. Resolve the dialog(s) manually in the Creo GUI, then call "
                "creo_session_status before resubmitting."
            ),
        }
    if probe_errors:
        return {
            "status": "probe_failed",
            "blocking": None,
            "dialogs": [],
            "non_blocking_dialogs": non_blocking,
            "target_pids": target_pids,
            "main_window_enabled": main_window_enabled,
            "observed_at": observed_at,
            "probe_error": probe_errors,
            "auto_click_performed": False,
            "guidance": (
                "Window enumeration failed for one or more matching Creo processes; absence "
                "of dialogs is NOT proven. Inspect the Creo GUI manually if operations stall."
            ),
        }
    return {
        "status": "none",
        "blocking": False,
        "dialogs": [],
        "non_blocking_dialogs": non_blocking,
        "target_pids": target_pids,
        "main_window_enabled": main_window_enabled,
        "observed_at": observed_at,
        "probe_error": None,
        "auto_click_performed": False,
        "guidance": None,
    }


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
