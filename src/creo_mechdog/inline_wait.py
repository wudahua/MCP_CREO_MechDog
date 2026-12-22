"""FEAT-150: Bounded inline wait-on-submit for MCP mutation tools.

When a modeling job completes within the bounded wait budget (default 12 s,
max 25 s), the MCP submit tool returns the compact terminal receipt directly so
the caller avoids an extra LLM round-trip to poll ``creo_get_job``.

Safety and compatibility invariants:
- Single Toolkit channel, job.json persistence, and unknown_outcome protection
  are untouched.
- If ``wait_seconds <= 0`` or the job directory/manifest does not exist on disk
  (e.g. unit tests mocking ``general.submit``), returns the original receipt
  immediately with zero delay.
- If the job is still running when the budget expires, returns the non-terminal
  receipt with ``inline_completed=False`` and the same ``job_id`` so the caller
  continues polling ``creo_get_job`` cleanly.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any

from creo_mechdog import bridge

DEFAULT_INLINE_WAIT_SECONDS = 12.0
MAX_INLINE_WAIT_SECONDS = 25.0
POLL_STEP_SECONDS = 0.08
TERMINAL_STATUSES = frozenset({"succeeded", "failed", "unknown_outcome", "cancelled"})
_JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_PRESERVED_SUBMIT_KEYS = ("ir_compilation", "ir_file", "plan_file", "expansion_map", "warnings")


def resolve_wait_seconds(explicit: float | None = None) -> float:
    """Resolve effective bounded wait seconds from explicit arg, env, or config."""
    if explicit is not None:
        return min(MAX_INLINE_WAIT_SECONDS, max(0.0, float(explicit)))
    env_raw = os.environ.get("MECHDOG_INLINE_WAIT_SECONDS")
    if env_raw is not None and env_raw.strip() != "":
        try:
            return min(MAX_INLINE_WAIT_SECONDS, max(0.0, float(env_raw)))
        except ValueError:
            pass
    try:
        cfg = bridge.config() if (bridge.ROOT / "config.json").is_file() else {}
        cfg_val = cfg.get("inline_wait_seconds")
        if isinstance(cfg_val, (int, float)) and not isinstance(cfg_val, bool):
            return min(MAX_INLINE_WAIT_SECONDS, max(0.0, float(cfg_val)))
    except (OSError, ValueError):
        pass
    return DEFAULT_INLINE_WAIT_SECONDS


def _job_manifest_exists(job_id: str) -> bool:
    if not _JOB_ID_RE.fullmatch(job_id):
        return False
    try:
        return (bridge.job_path(job_id) / "job.json").is_file()
    except (OSError, ValueError):
        return False


def _merge_terminal_receipt(
    submit_receipt: dict[str, Any],
    terminal: dict[str, Any],
    elapsed_ms: int,
    detail: str | None = None,
) -> dict[str, Any]:
    merged = dict(terminal)
    for key in _PRESERVED_SUBMIT_KEYS:
        if key in submit_receipt and key not in merged:
            merged[key] = submit_receipt[key]
    res = merged.get("result")
    if isinstance(res, dict):
        for key in ("saved_file_reloaded_and_verified", "verify_mode", "rollback_succeeded"):
            if key not in merged and key in res:
                merged[key] = res[key]
    if detail:
        merged["response_detail"] = detail
    merged["inline_completed"] = True
    merged["inline_wait_ms"] = elapsed_ms
    merged["wait_mode"] = "inline"
    merged["waited_seconds"] = round(elapsed_ms / 1000.0, 3)
    return merged


def _is_mocked_runner_environment() -> bool:
    """Detect offline unit tests that mock subprocess.Popen so no real runner exists."""
    from creo_mechdog import generic_bridge

    real_popen = getattr(bridge, "_REAL_POPEN", None)
    if real_popen is None:
        return False
    if getattr(generic_bridge.subprocess, "Popen", None) is not real_popen:
        return True
    if getattr(bridge.subprocess, "Popen", None) is not real_popen:
        return True
    return False


async def await_terminal_if_requested(
    receipt: Any,
    *,
    wait_seconds: float | None = None,
    detail: str = "compact",
) -> Any:
    """Wait up to ``wait_seconds`` for a newly submitted job to reach terminal state."""
    if not isinstance(receipt, dict):
        return receipt
    status = receipt.get("status")
    if status in TERMINAL_STATUSES:
        return receipt
    if wait_seconds is None and _is_mocked_runner_environment():
        return receipt
    job_id = receipt.get("job_id")
    if not isinstance(job_id, str) or not _job_manifest_exists(job_id):
        return receipt
    budget = resolve_wait_seconds(wait_seconds)
    if budget <= 0.0:
        return receipt

    start = time.monotonic()
    deadline = start + budget
    latest_status = status

    while True:
        try:
            current = await asyncio.to_thread(bridge.get_job, job_id, detail)
        except Exception:
            current = None
        if isinstance(current, dict):
            latest_status = current.get("status", latest_status)
            if latest_status in TERMINAL_STATUSES:
                elapsed_ms = int(round((time.monotonic() - start) * 1000))
                return _merge_terminal_receipt(receipt, current, elapsed_ms, detail=detail)
        remaining = deadline - time.monotonic()
        if remaining <= 0.0:
            break
        await asyncio.sleep(min(POLL_STEP_SECONDS, remaining))

    elapsed_ms = int(round((time.monotonic() - start) * 1000))
    out = dict(receipt)
    if latest_status:
        out["status"] = latest_status
    out["inline_completed"] = False
    out["inline_wait_ms"] = elapsed_ms
    if detail and out.get("response_detail") != detail:
        out["requested_response_detail"] = detail
        out["response_detail_note"] = (
            f"Queued submit receipts use {out.get('response_detail', 'compact')} shape while the "
            f"job is running; pass detail='{detail}' to creo_get_job once completed."
        )
    return out
