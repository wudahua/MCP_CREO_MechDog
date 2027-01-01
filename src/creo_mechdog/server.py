"""MCP_CREO_MechDog: Creo 10 native-feature server. stdout is reserved for MCP messages."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from creo_mechdog import bridge, creo_startup, seeds, update_check  # noqa: F401
from creo_mechdog import generic_bridge as general
from creo_mechdog.appearance import submit_recolor
from creo_mechdog.blend_callback import callback_setup_status  # noqa: F401
from creo_mechdog.capabilities import (
    # DEV-119: re-exported for server_parts.capabilities, which resolves these
    # through this module so patch.object(server, name) keeps reaching the code.
    KNOWN_LIMITATIONS,  # noqa: F401
    PLAN_EXAMPLES,  # noqa: F401
    REGISTERED_OPERATIONS,  # noqa: F401
    UNAVAILABLE_OPERATIONS,
    project_worker_availability,  # noqa: F401
)
from creo_mechdog.capabilities import (
    families as _capability_families,
)
from creo_mechdog.capability_summary import release_status, support_status  # noqa: F401
from creo_mechdog.open_file import open_file as submit_open_file
from creo_mechdog.paths import SOURCE_PATHS
from creo_mechdog.references import reference_capabilities  # noqa: F401
from creo_mechdog.schema import AirfoilProfile, SketchOp  # noqa: F401
from creo_mechdog.server_parts.base import CREATE, NETWORK_READ, READ, Hole  # noqa: F401
from creo_mechdog.server_parts.capabilities import (  # noqa: F401
    _capabilities_payload,
    _support_status,
)
from creo_mechdog.server_parts.registry import TOOLS as _TOOL_REGISTRY
from creo_mechdog.session_health import snapshot as session_health  # noqa: F401
from creo_mechdog.validation_errors import ValidationMCPServer
from version import VERSION


def _configure_utf8_stderr() -> None:
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


_configure_utf8_stderr()
logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
startup = creo_startup.CreoStartup()
updates = update_check.UpdateChecker(config_path=bridge.ROOT / "config.json")
# DEV-119: server_parts.capabilities resolves the capability family list through
# this module, so keep it as a module attribute; the component-listing tool's
# own `families` parameter is function-local and unrelated.
families = _capability_families
_CODE_ROOT = SOURCE_PATHS.resource_root
_SERVER_ENTRY = _CODE_ROOT / "server.py"
_ROOT_SHIM_SOURCES = (
    "server.py",
    "bridge.py",
    "version.py",
    "schema.py",
    "profile_checks.py",
    "airfoil.py",
    "seeds.py",
    "capabilities.py",
    "tools/generate_constants.py",
    "examples/product_rules/box_frame.json",
    "native/inspection_units.h",
    "native/assembly_pose.h",
    "native/constraint_placement.h",
    "native/planar_wall.h",
    "native/axis_geometry.h",
    "native/assembly_units.h",
    "native/adoption_source.h",
)

_NON_RUNTIME_MODULES = frozenset(
    {
        "backlog_counts.py",
        "doc_links.py",
        "release_download.py",
        "release_integrity.py",
        "source_provenance.py",
        "unit_evidence.py",
        "unit_report.py",
        "__init__.py",
    }
)


def _discover_source_names(root: Path) -> tuple[str, ...]:
    """DEV-142: auto-discover runtime source files for server provenance fingerprinting."""
    found: set[str] = set()
    for rel in _ROOT_SHIM_SOURCES:
        if (root / rel).is_file():
            found.add(rel)
    pkg_root = root / "src/creo_mechdog"
    if pkg_root.is_dir():
        for path in pkg_root.rglob("*.py"):
            if (
                path.is_file()
                and "__pycache__" not in path.parts
                and path.name not in _NON_RUNTIME_MODULES
            ):
                found.add(path.relative_to(root).as_posix())
    native_root = root / "native"
    if native_root.is_dir():
        for path in native_root.glob("*.cpp"):
            if path.is_file():
                found.add(path.relative_to(root).as_posix())
    return tuple(sorted(found))


_SOURCE_NAMES = _discover_source_names(_CODE_ROOT)


def _source_fingerprints() -> dict[str, str]:
    return {
        name: hashlib.sha256((_CODE_ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for name in _SOURCE_NAMES
    }


_LOADED_FINGERPRINTS = _source_fingerprints()


@asynccontextmanager
async def server_lifespan(app):
    startup.start()
    updates.start()
    try:
        yield {}
    finally:
        await updates.stop()
        startup.stop()


mcp = ValidationMCPServer(
    "MCP_CREO_MechDog",
    version=VERSION,
    lifespan=server_lifespan,
    config_path=bridge.ROOT / "config.json",
    instructions="Native parametric modeling in PTC Creo (units: mm, degrees). "
    "Wait for creo_startup_status ready. Batch multi-feature builds into ONE creo_execute_plan "
    "or creo_execute_ir (default verify_mode='final_reload'; use verify_mode='memory' for rapid "
    "in-memory iteration) using edge_filter(merge_same_circle=true) / semantic_ref; pass "
    "expected_revision on edits. Mutations wait inline up to 12s: if inline_completed=true, the "
    "terminal compact receipt is returned directly. Success requires status='succeeded' and "
    "saved_file_reloaded_and_verified=true (or verify_mode='memory' for in-memory drafts). "
    "Single Toolkit channel: busy/guard rejections leave models unchanged; never retry "
    "unknown_outcome without inspection. For complex freeform surfaces (boundary blend, sweep, "
    "trim/merge/solidify), call creo_get_recipe / load creo://recipes/{topic} or call "
    "creo_capabilities(category='surface'). Check creo_startup_status updates (remind once per latest_version).",
)


@mcp.resource("creo://recipes/{topic}")
def _recipe_resource(topic: str) -> str:
    """Lazy-load a Creo modeling recipe as an MCP resource."""
    from creo_mechdog import recipe_loader

    return recipe_loader.get_recipe(topic)["content_markdown"]


async def invoke(fn, *args, **kwargs):
    wait_seconds = kwargs.pop("_wait_seconds", None)
    inline_detail_override = kwargs.pop("_inline_detail", None)
    try:
        is_async_mutation = fn in (
            bridge.create_job,
            general.submit,
            general.new_loft_part,
            submit_open_file,
            submit_recolor,
        )
        if is_async_mutation or fn is general.get_mass_properties_batch:
            # Only a running coordinator can advance readiness before admission.
            if not bridge.channel_claim():
                await asyncio.to_thread(startup.wait_for_initial_probe, 2.0)
            startup.require_ready()
        result = await asyncio.to_thread(fn, *args, **kwargs)
        if is_async_mutation:
            from creo_mechdog import inline_wait

            requested_detail = (
                inline_detail_override
                if inline_detail_override is not None
                else kwargs.get("response_detail")
            )
            inline_detail = (
                requested_detail
                if requested_detail in ("full", "compact", "poll", "summary")
                else "compact"
            )
            result = await inline_wait.await_terminal_if_requested(
                result, wait_seconds=wait_seconds, detail=inline_detail
            )
        return result
    except bridge.ToolkitBusy as exc:
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=json.dumps(exc.payload, ensure_ascii=False))],
            structured_content=exc.payload,
        )
    except creo_startup.BlockingDialogError as exc:
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=json.dumps(exc.payload, ensure_ascii=False))],
            structured_content=exc.payload,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        # A structured payload (e.g. AdoptionMetadataBudgetExceeded) keeps the
        # same JSON text and structuredContent contract as busy errors.
        payload = getattr(exc, "payload", None)
        if isinstance(payload, dict) and (
            getattr(exc, "preflight_rejected", False)
            or str(exc) == json.dumps(payload, ensure_ascii=False)
        ):
            # FEAT-176: PreflightError keeps its human text on str(exc) while
            # the payload carries per-issue label/reason/suggested_fix, so the
            # JSON text is published for both channels alike.
            text = (
                json.dumps(payload, ensure_ascii=False)
                if getattr(exc, "preflight_rejected", False)
                else str(exc)
            )
            return CallToolResult(
                is_error=True,
                content=[TextContent(type="text", text=text)],
                structured_content=payload,
            )
        raise ToolError(str(exc)) from None


# DEV-119: tool handlers live in server_parts/tools_*.py; registry.py fixes
# the declaration order so mcp.list_tools() stays byte-for-byte identical.
for _tool, _tool_annotations in _TOOL_REGISTRY:
    mcp.add_tool(_tool, annotations=_tool_annotations)
    globals()[_tool.__name__] = _tool
del _tool, _tool_annotations


for _unavailable in UNAVAILABLE_OPERATIONS:
    # Some offline candidates have only a plan operation, never a standalone
    # tool. Remove an existing wrapper without inventing a public placeholder.
    if "creo_" + _unavailable in globals():
        mcp.remove_tool("creo_" + _unavailable)


def main(*, entry_file: str | Path = _CODE_ROOT / "server.py") -> None:
    from creo_mechdog.stdio_lifecycle import StdioExitGuard

    _configure_utf8_stderr()
    global _SERVER_ENTRY
    _SERVER_ENTRY = Path(entry_file).resolve()
    try:
        from creo_mechdog import skill_sync

        cfg = bridge.config() if (bridge.ROOT / "config.json").exists() else {}
        skill_sync.sync_user_skills(config=cfg, mcp_version=VERSION)
    except Exception:  # noqa: BLE001
        pass
    # BUG-092: watch the wire stdin and bound self-exit after client EOF, so a
    # stuck stdio write can never leave this process holding the pipes. Install
    # before mcp.run() claims fd 0.
    StdioExitGuard().install()
    mcp.run(transport="stdio")
