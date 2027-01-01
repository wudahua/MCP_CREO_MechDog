"""Runtime configuration helpers including MCP tool profile resolution."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

ToolProfile = Literal["compact", "full"]
VALID_TOOL_PROFILES: tuple[str, ...] = ("compact", "full")
DEFAULT_TOOL_PROFILE: ToolProfile = "compact"
TOOL_PROFILE_ENV_VAR = "CREO_MCP_TOOL_PROFILE"

#: Core MCP tools exposed via ``tools/list`` when ``tool_profile="compact"``.
#: All 125+ atomic operations remain available inside ``creo_execute_plan`` /
#: ``creo_execute_ir`` and queryable via ``creo_capabilities(category=...)``.
COMPACT_TOOL_WHITELIST: tuple[str, ...] = (
    # Session, status, callback & job polling
    "creo_startup_status",
    "creo_session_status",
    "creo_callback_status",
    "creo_server_info",
    "creo_get_job",
    "creo_list_session_models",
    "creo_adopt_current_model",
    "creo_erase_session_models",
    "creo_reconcile_model",
    # Batch modeling primary entry points
    "creo_execute_plan",
    "creo_execute_ir",
    # Model creation, callback-free seed loft & direct parameter edits
    "creo_new_part",
    "creo_new_sheetmetal",
    "creo_new_assembly",
    "creo_new_loft_part",
    "creo_list_seeds",
    "creo_set_dimensions",
    "creo_set_sketch_dimensions",
    # Inspection, mass properties, export, recipes & capability discovery
    "creo_inspect_model",
    "creo_inspect_stl",
    "creo_get_mass_properties",
    "creo_export_model",
    "creo_capabilities",
    "creo_get_recipe",
)
COMPACT_TOOL_SET: frozenset[str] = frozenset(COMPACT_TOOL_WHITELIST)


def normalize_tool_profile(value: str | None) -> ToolProfile:
    """Validate and normalize a tool_profile string."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return DEFAULT_TOOL_PROFILE
    if not isinstance(value, str):
        raise ValueError(
            f"tool_profile must be one of {list(VALID_TOOL_PROFILES)}, got {type(value).__name__}"
        )
    normalized = value.strip().lower()
    if normalized not in VALID_TOOL_PROFILES:
        raise ValueError(
            f"Unknown tool_profile {value!r}; expected one of {list(VALID_TOOL_PROFILES)}"
        )
    return normalized  # type: ignore[return-value]


def resolve_tool_profile(
    *,
    config_dict: dict | None = None,
    config_path: Path | None = None,
) -> tuple[ToolProfile, str]:
    """Resolve effective tool_profile and its source.

    Precedence:
    1. Environment variable ``CREO_MCP_TOOL_PROFILE`` (if set and non-empty).
    2. ``tool_profile`` key in ``config_dict`` or ``config_path`` (config.json).
    3. Default ``"compact"``.
    """
    env_val = os.environ.get(TOOL_PROFILE_ENV_VAR)
    if env_val is not None and env_val.strip():
        return normalize_tool_profile(env_val), f"env:{TOOL_PROFILE_ENV_VAR}"

    if isinstance(config_dict, dict) and config_dict.get("tool_profile") is not None:
        return normalize_tool_profile(config_dict.get("tool_profile")), "config:tool_profile"

    if config_path is not None and config_path.is_file():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and data.get("tool_profile") is not None:
                return normalize_tool_profile(data.get("tool_profile")), "config:tool_profile"
        except (OSError, ValueError):
            pass

    return DEFAULT_TOOL_PROFILE, "default"
