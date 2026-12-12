"""Server identity, job listing and capability tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Any, Literal

import creo_mechdog.server as _facade
from creo_mechdog import bridge, recipe_loader
from creo_mechdog.capability_pages import capabilities_response
from creo_mechdog.server_parts.base import READ


async def creo_list_jobs(
    limit: int = 10,
    detail: Literal["compact", "full"] = "compact",
    sections: list[str] | None = None,
) -> dict[str, Any]:
    """List recent jobs, including jobs that continue after their MCP client disconnects. detail=compact returns one bounded item per job (job_id, model_id, status, stage, created/finished times, outcome classification and a message capped at 200 characters and by bytes); call creo_get_job with that job_id for result blocks, revision, rollback, save/reload evidence, failure context or pagination. limit is 1-50. sections is accepted for compatibility only and applies to creo_get_job detail=compact, not to these fixed list items; an unknown block name is still rejected with isError listing every known name."""
    return {"jobs": await _facade.invoke(bridge.list_jobs, limit, detail, sections)}


def _read_source_version() -> str | None:
    version_file = _facade._CODE_ROOT / "version.py"
    try:
        text = version_file.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("VERSION") and "=" in stripped:
            raw = stripped.split("=", 1)[1].strip().strip('"').strip("'")
            if raw:
                return raw
    return None


async def creo_server_info() -> dict[str, Any]:
    """Return read-only server identity, version, tool count, and channel policy without connecting Toolkit."""
    tools = await _facade.mcp.list_tools()
    cfg = bridge.config() if (bridge.ROOT / "config.json").exists() else {}
    source_version = _read_source_version() or _facade.VERSION
    source_changed = _facade._source_fingerprints() != _facade._LOADED_FINGERPRINTS
    payload: dict[str, Any] = {
        "server_name": "MCP_CREO_MechDog",
        "version": _facade.VERSION,
        "startup_version": _facade.VERSION,
        "source_version": source_version,
        "source_changed_since_startup": source_changed,
        "tool_count": len(tools),
        "toolkit_channel_mode": "single_channel_nonblocking",
        "units": {"length": "mm", "angle": "deg"},
        "creo_root": cfg.get("creo_root"),
    }
    if source_changed:
        payload["warnings"] = [
            {
                "code": "SERVICE_SOURCE_CHANGED_SINCE_STARTUP",
                "message": (
                    f"Running MCP service ({_facade.VERSION}) differs from source tree "
                    f"({source_version}). Resident callback tools (creo_loft, creo_surface_loft) "
                    "are blocked until the MCP service is restarted and creo_callback_status "
                    "reports readiness='ready'."
                ),
                "next_action": "restart_mcp_service_and_wait_callback_ready",
            }
        ]
    return payload


async def creo_capabilities(
    detail: Literal["compact", "full"] = "compact",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Describe capability boundaries, tool families, reference syntax and test evidence. Default detail=compact returns one bounded summary page (name/version/tool_count/scope/support_status/operation list/family index/pagination guide). detail=full pages one section at a time with limit and next_cursor from a frozen in-process snapshot (600 s; cursors from an older snapshot or another process are rejected). Pages stay within 32 KiB; a single oversized entry is reported as an oversize marker instead of being truncated. Migration: before 0.4.2 this tool returned the whole document; page detail=full sections (e.g. references, families, evidence) to rebuild it."""
    tool_entries = [
        {"name": tool.name, "description": tool.description}
        for tool in await _facade.mcp.list_tools()
    ]
    return await _facade.invoke(
        capabilities_response,
        lambda: _facade._capabilities_payload(tool_entries),
        detail=detail,
        section=section,
        limit=limit,
        cursor=cursor,
    )


async def creo_get_recipe(topic: str | None = None) -> dict[str, Any]:
    """Lazy-load engineering process recipes for complex Creo operations (no Creo connection).

    Omit topic to list available recipes with summaries; pass a topic (e.g.
    'boundary_blend', 'variable_section_sweep', 'surface_trim_merge',
    'solid_blend_and_seeds', 'ir_and_semantic_refs') to read the full rules on demand.
    """
    if topic is None or not topic.strip():
        return recipe_loader.list_recipes()
    return recipe_loader.get_recipe(topic.strip())


TOOLS = (
    (creo_list_jobs, READ),
    (creo_server_info, READ),
    (creo_capabilities, READ),
    (creo_get_recipe, READ),
)
