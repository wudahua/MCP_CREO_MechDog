"""FEAT-072: read-only Creo session candidates for an ambiguous connection.

0.35.2 feedback: with two Creo groups running, the Toolkit probe returned
``-36`` (``PRO_TK_E_AMBIGUOUS``) and ``creo_startup_status`` answered
``selection_required``, but no tool listed the sessions a client could choose
from, so an unattended client could only ask a human to close one.

What this module may report is bounded by what is actually observable:

* Process evidence comes from ``process_snapshot`` (pid, image, creation time,
  whether the image matches the configured installation, window state).
* A Toolkit session id is *not* observable for a process. Creo 10's
  ``ProCore.h`` declares ``ProProcessHandle`` as ``PeerIdx`` and
  ``ProEngineerConnectIdGet`` only answers for a connection this worker already
  owns, so there is no PID -> session id mapping to publish.
* Visible captions are classified locally. Raw captions are never published.

A candidate is therefore ``identified`` only when the caller already holds the
id and its fingerprint matches recorded evidence; otherwise it is listed with
``identified: false`` and the reason, which is the honest answer instead of a
guessed id. Selection itself is handled by ``session_choice`` (process-local,
no restart) and is always a target, never a fallback.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

PAGE_LIMIT = 24
JOB_BYTES = 2 * 1024 * 1024
CACHE_SECONDS = 20.0
UNIDENTIFIED = (
    "Toolkit exposes a session id only for a connection this worker already owns; "
    "Creo 10 declares ProProcessHandle as PeerIdx, so a Windows PID cannot be "
    "converted into one. Use the id Creo reports (Session Info) or one that worked "
    "before, then select it explicitly"
)
_CACHE: dict[str, tuple[float, dict]] = {}


def recorded_fingerprint(root: Path) -> dict:
    """Fingerprint of the most recent job that recorded a verified connection.

    Only the hash the native side already publishes is read; the raw id is never
    written by the worker, so it cannot leak from here. Status polling repeats
    this call, so the scan is bounded and cached briefly.
    """
    key = str(root)
    cached = _CACHE.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    value = _scan(root)
    _CACHE[key] = (time.monotonic(), value)
    return value


def _scan(root: Path) -> dict:
    jobs = root / "jobs"
    if not jobs.is_dir():
        return {"available": False, "reason": "no_job_history"}
    try:
        directories = [path for path in jobs.iterdir() if path.is_dir() and not path.is_symlink()]
        directories.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
    except OSError:
        return {"available": False, "reason": "job_directory_unreadable"}
    for directory in directories[:PAGE_LIMIT]:
        manifest = directory / "job.json"
        try:
            if manifest.stat().st_size > JOB_BYTES:
                continue
            value = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        result = value.get("result") if isinstance(value, dict) else None
        if not isinstance(result, dict):
            continue
        fingerprint = result.get("session_fingerprint")
        if isinstance(fingerprint, str) and fingerprint:
            return {
                "available": True,
                "session_fingerprint": fingerprint[:64],
                "job_id": value.get("job_id"),
                "recorded_at": value.get("updated_at") or value.get("created_at"),
                "note": (
                    "Hash recorded by the native worker for the session it connected to. It "
                    "identifies a session but is not accepted as a connect id."
                ),
            }
    return {"available": False, "reason": "no_job_recorded_a_verified_session"}


def _parse_iso_ts(value: Any) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _group_session_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """FEAT-199: Pair parametric.exe + xtop.exe belonging to the same Creo instance.

    Each Creo instance spawns parametric.exe and xtop.exe within a few seconds of
    each other. Grouping them surfaces the real session count (e.g. 2 sessions from
    4 processes) and flags any group with a visible hung (Not Responding) window.
    """
    if not candidates:
        return []
    indexed = []
    for idx, row in enumerate(candidates):
        indexed.append((_parse_iso_ts(row.get("created_at")), idx, row))
    indexed.sort(key=lambda item: (item[0] is None, item[0] or 0.0, item[1]))

    raw_groups: list[list[tuple[float | None, dict[str, Any]]]] = []
    for ts, _, row in indexed:
        name = str(row.get("name") or "").lower()
        placed = False
        if ts is not None:
            for grp in raw_groups:
                grp_names = {str(r.get("name") or "").lower() for _, r in grp}
                grp_ts = [t for t, _ in grp if t is not None]
                if name and name not in grp_names and grp_ts and abs(ts - min(grp_ts)) <= 15.0:
                    grp.append((ts, row))
                    placed = True
                    break
        if not placed:
            raw_groups.append([(ts, row)])

    groups: list[dict[str, Any]] = []
    for g_idx, grp in enumerate(raw_groups, start=1):
        rows = [r for _, r in grp]
        pids = [int(r["pid"]) for r in rows if isinstance(r.get("pid"), int)]
        any_vis_hung = any(bool(r.get("visible_hung_window_observed")) for r in rows)
        any_hidden_hung = any(bool(r.get("hung_window_observed")) for r in rows)
        any_visible = any(r.get("window_state") == "visible" for r in rows)
        if any_vis_hung:
            resp_status = "not_responding"
        elif any_visible:
            resp_status = "responsive"
        elif any_hidden_hung:
            resp_status = "hidden_hung"
        elif any(r.get("window_state") == "hidden_only" for r in rows):
            resp_status = "hidden_only"
        else:
            resp_status = "unknown"
        started_at = next(
            (r.get("created_at") for _, r in grp if isinstance(r.get("created_at"), str)),
            None,
        )
        groups.append(
            {
                "group_id": f"session_group_{g_idx}",
                "pids": pids,
                "processes": [
                    {
                        "pid": r.get("pid"),
                        "name": r.get("name"),
                        "window_state": r.get("window_state"),
                        "main_window_enabled": r.get("main_window_enabled"),
                        "possible_dialogs": r.get("possible_dialogs", []),
                        "visible_hung_window_observed": bool(r.get("visible_hung_window_observed")),
                    }
                    for r in rows
                ],
                "started_at": started_at,
                "matches_configured_installation": all(
                    bool(r.get("matches_configured_installation")) for r in rows
                ),
                "responsive_status": resp_status,
                "visible_hung_window_observed": any_vis_hung,
            }
        )

    has_responsive = any(g["responsive_status"] == "responsive" for g in groups)
    for g in groups:
        if g["responsive_status"] == "not_responding":
            if has_responsive and len(groups) > 1:
                g["recommendation"] = (
                    f"Not Responding session (PIDs {g['pids']}). Safe to isolate/close this "
                    "unresponsive session via creo_startup_status(retry=true, "
                    "close_unresponsive_sessions=true) so the responsive session becomes unique."
                )
            else:
                g["recommendation"] = (
                    f"Visible window is Not Responding (PIDs {g['pids']}). Close or terminate "
                    "this hung session explicitly before retrying."
                )
        elif g["responsive_status"] == "responsive":
            g["recommendation"] = "Responsive session; keep this session if it holds your work."
        else:
            g["recommendation"] = (
                "No visible main window observed on this desktop; verify before closing."
            )
    return groups


def build(snapshot: dict, selection: dict, evidence: dict | None = None) -> dict:
    """Describe every observable Creo process and what can be chosen from it."""
    available = bool(snapshot.get("available"))
    rows = snapshot.get("processes") if isinstance(snapshot.get("processes"), list) else []
    candidates = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        windows = row.get("windows") if isinstance(row.get("windows"), dict) else {}
        candidates.append(
            {
                "pid": row.get("pid"),
                "name": row.get("name"),
                "created_at": row.get("created_at"),
                "matches_configured_installation": row.get("matches"),
                "possible_dialogs": windows.get("possible_dialogs", []),
                "window_state": windows.get("state", "unknown"),
                "main_window_enabled": windows.get("main_window_enabled"),
                "hung_window_observed": bool(windows.get("hung_window_observed", False)),
                "visible_hung_window_observed": bool(
                    windows.get("visible_hung_window_observed", False)
                ),
                "identified": False,
                "session_id": None,
                "session_id_unknown_reason": UNIDENTIFIED,
            }
        )
    groups = _group_session_candidates(candidates)
    unresponsive_groups = [g for g in groups if g["responsive_status"] == "not_responding"]
    responsive_groups = [g for g in groups if g["responsive_status"] == "responsive"]
    unresponsive_warning: str | None = None
    if unresponsive_groups:
        hung_pids = [pid for g in unresponsive_groups for pid in g["pids"]]
        unresponsive_warning = (
            f"Detected {len(unresponsive_groups)} Not Responding Creo session group(s) "
            f"(PIDs {hung_pids}). Call creo_startup_status(retry=true, "
            "close_unresponsive_sessions=true) to terminate only the Not Responding "
            "session group(s) and reconnect, or close them manually."
        )
    evidence = evidence if isinstance(evidence, dict) else {}
    selected_fingerprint = selection.get("session_fingerprint")
    known = evidence.get("session_fingerprint")
    if unresponsive_groups and len(groups) > 1:
        next_step = (
            f"Unresponsive Creo session group(s) detected ({len(unresponsive_groups)} of "
            f"{len(groups)} groups). Call creo_startup_status(retry=true, "
            "close_unresponsive_sessions=true) to terminate only the Not Responding group(s) "
            "and re-verify the remaining session, or pass session_id=... explicitly."
        )
    elif len(candidates) > 1:
        next_step = (
            "If the probe returns toolkit_code=-36, select the intended session with "
            "creo_startup_status(retry=true, session_id=...); the id is validated against that "
            "session and never replaced by another one. Closing the extra Creo remains the "
            "fallback and is never automatic"
        )
    else:
        next_step = (
            "No selection is needed for a single observed process; a configured or "
            "selected id that is absent still refuses to fall back to another session"
        )
    return {
        "read_only": True,
        "diagnostic_only": True,
        "selectable_by_pid": False,
        "available": available,
        "reason": snapshot.get("reason") if not available else None,
        "observed_at": snapshot.get("observed_at"),
        "count": len(candidates),
        "session_group_count": len(groups),
        "responsive_session_count": len(responsive_groups),
        "unresponsive_session_count": len(unresponsive_groups),
        "unresponsive_session_warning": unresponsive_warning,
        "session_groups": groups,
        # One Creo session shows up as parametric.exe plus xtop.exe, so the
        # process count is evidence, not a verdict: only toolkit_code=-36 proves
        # that several sessions actually match.
        "ambiguity": {
            "observed": (
                ("multiple_processes" if len(candidates) > 1 else "single_process")
                if candidates
                else "none_observed"
            )
            if available
            else "unknown",
            "proven_by_toolkit": None,
            "note": (
                "A successful probe means no selection is needed; only toolkit_code=-36 "
                "means several sessions match"
            ),
        },
        "uncertain_identity": bool(snapshot.get("uncertain")),
        "identification": {
            "process_to_session_id": "unsupported",
            "basis": (
                "Creo 10 ProCore.h declares ProProcessHandle as PeerIdx; a session id is "
                "available only through an existing Toolkit connection"
            ),
            "window_titles_read": any(
                isinstance(row, dict)
                and isinstance(row.get("windows"), dict)
                and "possible_dialogs" in row["windows"]
                and row["windows"].get("visible_count", 0) > 0
                for row in rows
            ),
            "window_title_unavailable_reason": (
                "Visible captions are matched locally to known dialog names. No titles are returned."
            ),
            "recorded_session_fingerprint": evidence or None,
            "selected_fingerprint_matches_recorded": (
                None if not (selected_fingerprint and known) else selected_fingerprint == known
            ),
        },
        "selection": selection,
        "candidates": candidates,
        "next_step": next_step,
    }
