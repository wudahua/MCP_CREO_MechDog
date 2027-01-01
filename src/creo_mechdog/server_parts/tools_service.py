"""Service status, startup, callback and update tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from mcp.types import ToolAnnotations

import creo_mechdog.server as _facade
from creo_mechdog import bridge
from creo_mechdog.blend_callback import callback_guidance, unknown_readiness
from creo_mechdog.generation_reclaim import reclaim_generations
from creo_mechdog.paths import SOURCE_PATHS
from creo_mechdog.product_rules import build_product_plan
from creo_mechdog.server_parts.base import CREATE, NETWORK_READ, READ
from creo_mechdog.status_projection import compact_status_response


async def creo_plan_product_variant(template_id: str, parameters: dict[str, Any]) -> dict[str, Any]:
    """Plan the sole template box_frame offline in mm. parameters accepts length_mm/width_mm/height_mm/wall_mm; {} defaults to 100/60/40/2. First three range 10..1000, wall 0.5..20; L-2t, W-2t and H-t must be at least 1 mm. Returns four operations for explicit creo_execute_plan use, without connecting or submitting work. executable means static capability/schema admission only; native and saved reload remain not_run."""
    return await _facade.invoke(
        build_product_plan,
        template_id,
        parameters,
        {
            "operations": [
                op
                for op in _facade.REGISTERED_OPERATIONS
                if op not in _facade.UNAVAILABLE_OPERATIONS
            ]
        },
    )


async def creo_check_environment() -> dict[str, Any]:
    """Check Creo executable, Toolkit SDK, metric template and compiler. License presence does not prove usability."""
    return await _facade.invoke(bridge.check_environment)


_session_probes: dict[asyncio.AbstractEventLoop, asyncio.Task] = {}


async def _shared_session_probe():
    """Coalesce overlapping reads in this server loop. Never reuse a finished probe."""
    loop = asyncio.get_running_loop()
    task = _session_probes.get(loop)
    if task is None or task.done():
        task = loop.create_task(_facade.invoke(_facade.startup.session_status))
        _session_probes[loop] = task

        def discard(done):
            if _session_probes.get(loop) is done:
                _session_probes.pop(loop, None)

        task.add_done_callback(discard)
    result = await asyncio.shield(task)
    return dict(result) if isinstance(result, dict) else result


async def creo_session_status(detail: Literal["full", "compact"] = "full") -> dict[str, Any]:
    """Check the configured/unique Creo session through Toolkit using the configured probe timeout, without rebuilding. Every return branch carries server_version. An active panel guard returns its model_id and reconciliation steps. Busy returns its occupying job; probe_timeout returns recovery guidance. During startup return its snapshot promptly without starting another probe. connected=true requires verification; ambiguous/stale session selections never fall back to a random session. Includes a read-only creo_process_snapshot (pid/name/created_at/matches) so a failed probe can be interpreted alongside observed processes. Use creo_startup_status(retry=true) for a bounded recheck of an unconfirmed connection. session_health reuses this completed probe plus already recorded job results; it never adds a connection, save or session probe. Pass detail='compact' for a bounded status summary keeping blockers, panel guard and next steps."""
    result = await _shared_session_probe()
    try:
        health = _facade.session_health(refresh=True)
    except TypeError:
        health = _facade.session_health()
    if (
        isinstance(result, dict)
        and result.get("connected") is True
        and isinstance(health, dict)
        and isinstance(health.get("connection_health"), dict)
        and health["connection_health"].get("status") != "connected"
    ):
        health = {
            **health,
            "connection_health": {
                "status": "connected",
                "observed_at": result.get("checked_at")
                or health["connection_health"].get("observed_at"),
                "age_seconds": 0,
                "toolkit_code": result.get("toolkit_code", 0),
            },
        }
    payload = {**result, "server_version": _facade.VERSION, "session_health": health}
    try:
        source_changed = _facade._source_fingerprints() != _facade._LOADED_FINGERPRINTS
    except Exception:  # noqa: BLE001
        source_changed = False
    if source_changed:
        from creo_mechdog.blend_callback import callback_advisory

        if isinstance(payload.get("callback_advisory"), dict):
            payload["callback_advisory"] = callback_advisory(
                payload["callback_advisory"], source_changed=True
            )
        startup_block = payload.get("startup")
        if isinstance(startup_block, dict) and isinstance(
            startup_block.get("callback_advisory"), dict
        ):
            payload["startup"] = {
                **startup_block,
                "callback_advisory": callback_advisory(
                    startup_block["callback_advisory"], source_changed=True
                ),
            }
    return (
        compact_status_response(payload, tool_name="creo_session_status")
        if detail == "compact"
        else payload
    )


async def creo_callback_status(
    detail: Literal["full", "compact"] = "full",
    enable_autostart: bool = False,
) -> dict[str, Any]:
    """Read resident Blend readiness without building, loading a DLL, launching Creo or changing models.

    Explicit enable_autostart=True saves the preference and republishes prepared
    registry files for future sessions. Check autostart_configuration for progress.
    Creo config.pro is not edited. Only a live probe can establish readiness.

    Each native probe launch has a 9-second budget (a direct worker answering toolkit_code=-4 is retried once through the desktop, like creo_session_status) and verifies a fresh nonce, module/loader hashes, protocol, command and resource root. Returns ready/not_loaded/version_mismatch/unknown with identities, checked_at, affected_operations, unaffected_alternatives and recovery_steps. not_loaded is provable (never loaded, or registered but not running) and its instruction leads with the one-time registration entry; unknown means the loaded state cannot be confirmed. GUI registration stays unknown; busy, unreachable and timeout never imply unregistered. Old protocol-2 registration requires a one-time migration; stable loader upgrades normally require a Creo restart and starting the same registration. A failed probe never changes channel health or startup readiness: it returns unknown with modeling_admission_affected=false and an observation (source, launches, times), so creo_new_part and creo_execute_plan need no retry afterwards. Do not replay unknown_outcome. Pass detail='compact' for a bounded summary."""
    autostart_configuration: dict[str, Any] | None = None
    if enable_autostart:
        from creo_mechdog.blend_callback import configure_callback_autostart

        autostart_configuration = await _facade.invoke(
            configure_callback_autostart, bridge.ROOT, bridge.ROOT / "build", enabled=True
        )
    state = _facade.startup.status()
    if state.get("coordinator_running"):
        payload = unknown_readiness(
            _facade.callback_setup_status(bridge.ROOT / "build"),
            "startup_in_progress",
            startup=state,
            startup_in_progress=True,
            readiness_phase="starting",
            next_action="wait_for_startup_then_requery_callback_status",
        )
        if autostart_configuration is not None:
            payload["autostart_configuration"] = autostart_configuration
        return (
            compact_status_response(payload, tool_name="creo_callback_status")
            if detail == "compact"
            else payload
        )
    result = await _facade.invoke(bridge.callback_status)
    result["service"] = {
        "version": _facade.VERSION,
        "resource_root": str(SOURCE_PATHS.resource_root),
        "source_fingerprints_at_startup": dict(_facade._LOADED_FINGERPRINTS),
        "source_changed_since_startup": _facade._source_fingerprints()
        != _facade._LOADED_FINGERPRINTS,
    }
    try:
        from creo_mechdog.blend_callback import generation_inventory

        result["generation_inventory"] = generation_inventory(
            bridge.ROOT / "build",
            probe_readiness=result.get("readiness") if isinstance(result, dict) else None,
        )
    except (OSError, ValueError) as error:
        result["generation_inventory"] = {"available": False, "reason": str(error)}
    if result["service"]["source_changed_since_startup"]:
        # BUG-288: keep BUG-260's top-level readiness="unknown"/reason="service_source_changed"
        # warning while preserving the underlying live probe verdict so callers can tell
        # whether the callback DLL is actually loaded and admittable in Creo right now.
        prior_readiness = result.get("readiness")
        prior_reason = result.get("reason")
        result["probe_readiness"] = prior_readiness
        result["probe_reason"] = prior_reason
        result["loft_admittable_now"] = prior_readiness == "ready"
        result.update(
            readiness="unknown",
            reason="service_source_changed",
            instruction=(
                "Restart this MCP service to load the deployed code, then query again. "
                "Preserve unknown jobs/models."
                + (
                    " (Underlying live native probe returned readiness='ready'; direct loft/"
                    "surface_loft admission checks the live probe and may still succeed without "
                    "restarting.)"
                    if prior_readiness == "ready"
                    else ""
                )
            ),
        )
    result = {**result, **callback_guidance(result)}
    if autostart_configuration is not None:
        autostart_configuration["effect_scope"] = (
            "protk_dat_delay_start_enabled_for_future_creo_sessions"
        )
        autostart_configuration["current_session_live_note"] = (
            "enable_autostart=true writes delay_start=false into protk.dat so Creo starts "
            "the callback DLL on future launches (Tools > Auxiliary Applications). It does "
            "NOT inject the DLL into an already running Creo process; for a running session, "
            "confirm readiness in `status` (ready / live_identity_verified) and under the "
            "workspace standing authorization restart Creo (or start the registered "
            "auxiliary app manually in UI) before retrying callback routes."
        )
        autostart_configuration["autostart_config_key"] = "allow_resident_callback_autostart"
        result["autostart_configuration"] = autostart_configuration
    return (
        compact_status_response(result, tool_name="creo_callback_status")
        if detail == "compact"
        else result
    )


async def creo_reclaim_generations(
    mode: Literal["inspect", "apply"] = "inspect",
    generation_keys: list[dict[str, Any]] | None = None,
    evidence_token: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Explicitly reclaim selected build generations of this project (DEV-027). No Toolkit connection, no DLL load, no automatic cleanup. generation_keys selects loader/payload generation directories explicitly: [{root: "blend_loader"|"blend_callback", key: <hex generation directory name>}]; only names listed by creo_callback_status.generation_inventory are valid, never paths. inspect(classifies) each target with the existing inventory references and returns per-item status reclaimable|kept with reasons, directory content digest, sizes and a 600-second evidence_token bound to the targets, digests and reference evidence; it deletes nothing. apply(evidence_token, idempotency_key) takes the shared channel lock that builds and generation publication hold (busy rejects immediately), re-verifies that evidence -- an expired token, changed content or changed/new reference refuses the old evidence -- then re-checks each directory (containment in build/blend_loader or build/blend_callback, no symlink/junction/reparse point, owned content only, file occupancy, rollback retention) immediately before deleting it. Current, locally registered, runtime-referenced, rollback-retained and unprovable (missing/corrupt/conflicting records) generations are always kept; 'not current' or 'no record found' never authorizes deletion. Each item reports reclaimed/kept/failed/unknown with reasons and the delete progress; partial deletion is not rolled back. The same idempotency_key replays the recorded result instead of deleting again, and a different target set is refused."""
    return await _facade.invoke(
        reclaim_generations, mode, generation_keys, evidence_token, idempotency_key
    )


async def creo_startup_status(
    retry: bool = False,
    force_ready: bool = False,
    session_id: str | None = None,
    clear_session_id: bool = False,
    force_new_session: bool = False,
    close_unresponsive_sessions: bool = False,
    detail: Literal["full", "compact"] = "full",
) -> dict[str, Any]:
    """Read a background snapshot with verified_at, verification_age_seconds and stale. retry=true rechecks the channel within 180s preparation plus configured startup budget; overlapping retries share coordination. In automatic discovery, a running Creo process with toolkit_code=-4 (PRO_TK_E_NOT_FOUND) stays waiting_for_connection with diagnosis='session_not_ready' while the coordinator retries within the connection deadline. Repeated lookup failures for an existing session at the deadline report timeout and diagnosis='stale_session_needs_restart'. probe_attempts counts completed connection probes within that startup attempt. For persistent failure, next_steps include retry=true with force_new_session=true to explicitly launch a fresh session while preserving existing processes. session_id with retry=true selects the Creo session to connect to for this process (FEAT-072): it is validated by that connection, applies to every following worker, is never written to config.json, never survives a restart and is never replaced by another session when it is absent; clear_session_id=true with retry=true drops the selection and falls back to config.json. session_selection reports which source applies and its fingerprint (the raw id is never echoed); session_candidates lists the observed Creo processes as diagnostic_only (selectable_by_pid=false), because a Toolkit session id cannot be derived from a Windows PID. force_ready=true is an operator override that opens modeling admission despite a non-ready snapshot (sets force_ready/force_ready_at; verify Toolkit connectivity before modeling); force_ready=false clears it. Unreadable startup history can be archived/rebuilt only when it predates a verified Windows reboot, both recovery locks are held and no Creo session exists; startup_recovery identifies the backup. Same-boot/unverified history requires manual reconciliation. waiting_for_channel includes busy details. startup_owner names who owns the startup build or channel in this snapshot: this_connection, other_client (another live MCP client; this connection is waiting, not hung), stale_owner (the recorded pid is not running), unknown or none, with the evidence it used. Never closes Creo, clears unknown job/model reservations or replays jobs. Poll until ready; inspect recovery guidance otherwise. session_health is a read-only evidence summary (unknown/suspected_damage/no_failure_observed) built from recorded save/connection results; it opens no connection, saves nothing and is not a health guarantee. Pass detail='compact' for a bounded summary keeping state, blockers, panel guard, callback advisory and next steps."""
    if force_ready and (
        session_id is not None
        or clear_session_id
        or force_new_session
        or close_unresponsive_sessions
    ):
        raise ValueError(
            "session_id, clear_session_id, force_new_session and close_unresponsive_sessions "
            "control connection/launch behavior and cannot be combined with force_ready, which "
            "only overrides admission"
        )
    if close_unresponsive_sessions:
        if not retry:
            raise ValueError(
                "close_unresponsive_sessions=true requires retry=true to clean up Not Responding "
                "Creo sessions and immediately re-verify the connection"
            )
        if session_id is not None or clear_session_id or force_new_session:
            raise ValueError(
                "close_unresponsive_sessions=true cannot be combined with session_id, "
                "clear_session_id or force_new_session"
            )
    unresponsive_cleanup: dict[str, Any] | None = None
    if close_unresponsive_sessions:
        from creo_mechdog import creo_startup

        unresponsive_cleanup = await _facade.invoke(creo_startup.close_unresponsive_sessions)
        result = await _facade.invoke(_facade.startup.start, retry=True)
    elif force_new_session:
        result = await _facade.invoke(_facade.startup.start, retry, None, force_new_session=True)
    elif session_id is not None or clear_session_id:
        # Both knobs re-verify one target; a read-only snapshot must not change
        # which session this process would use.
        result = await _facade.invoke(
            _facade.startup.start, True, session_id, clear_session_id=clear_session_id
        )
    elif force_ready:
        result = await _facade.invoke(_facade.startup.force_ready, enabled=True)
    elif retry:
        result = await _facade.invoke(_facade.startup.start, retry=True)
    else:
        result = await _facade.invoke(_facade.startup.status)
    payload = {
        **result,
        **await asyncio.to_thread(_facade.startup.session_keys),
        "update": _facade.updates.snapshot(),
        "session_health": _facade.session_health(),
    }
    if unresponsive_cleanup is not None:
        payload["unresponsive_cleanup"] = unresponsive_cleanup
    return (
        compact_status_response(payload, tool_name="creo_startup_status")
        if detail == "compact"
        else payload
    )


async def creo_check_update(force: bool = False) -> dict[str, Any]:
    """Check public GitHub Releases, including prereleases, against the running version.

    Returns the same update object as capabilities.update and startup_status.update:
    status (not_checked/checking/update_available/up_to_date/failed/unknown),
    current_version/latest_version/is_prerelease/release_url/download_url,
    checked_at/last_success_at/from_cache/stale/message/error. Times are UTC ISO 8601.
    Uses a process-local 24-hour cache; force=true bypasses completed caches, including
    failure/unknown results. Ordinary retries retain their 15-minute cooldown.
    Concurrent checks share one request. A fresh check has one total network budget
    across all pages: default 5 seconds, configurable through the startup environment
    MECHDOG_UPDATE_TIMEOUT_SECONDS (finite 1..30). network_timeout_seconds,
    cache_age_seconds and retry_after_at describe the actual budget and cache; other tools never wait
    for it. A failed check reports that latest version information was not obtained;
    it never means the installation is up to date, never blocks modeling, and may
    retain previous successful links only as cache marked with stale=true.
    Only accesses the public GitHub API; never downloads, installs or changes files.
    """
    return await _facade.updates.check(force)


TOOLS = (
    (creo_plan_product_variant, READ),
    (creo_check_environment, READ),
    (creo_session_status, READ),
    (creo_callback_status, READ),
    (
        creo_reclaim_generations,
        ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    ),
    (creo_startup_status, CREATE),
    (creo_check_update, NETWORK_READ),
)
