"""Server identity, job listing and capability tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

import difflib
import re
import types
from typing import Annotated, Any, Literal, Union, get_args, get_origin

import creo_mechdog.server as _facade
from creo_mechdog import bridge, recipe_loader
from creo_mechdog.capabilities import KNOWN_LIMITATIONS
from creo_mechdog.capability_pages import capabilities_response
from creo_mechdog.config import COMPACT_TOOL_SET
from creo_mechdog.fail_closed_catalog import (
    SURFACE_LOFT_CONTRACT_NOTES,
    matching_fail_closed_entries,
    surface_fail_closed_catalog,
)
from creo_mechdog.model_queries import RESPONSE_BUDGET, serialized_size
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
    from creo_mechdog.validation_errors import ValidationMCPServer

    tools = await _facade.mcp.list_tools()
    if isinstance(_facade.mcp, ValidationMCPServer):
        all_tools = await _facade.mcp.list_all_tools()
        tool_profile, tool_profile_source = _facade.mcp.current_tool_profile()
    else:
        all_tools = tools
        tool_profile, tool_profile_source = ("full", "default")
    cfg = bridge.config() if (bridge.ROOT / "config.json").exists() else {}
    source_version = _read_source_version() or _facade.VERSION
    source_changed = _facade._source_fingerprints() != _facade._LOADED_FINGERPRINTS
    from creo_mechdog import skill_sync
    from creo_mechdog.crosscad.exporter import DEFAULT_SCHEMA_VERSION
    from creo_mechdog.crosscad.profile import crosscad_ir_contract_version

    export_default = (
        DEFAULT_SCHEMA_VERSION.split("/", 1)[-1]
        if "/" in DEFAULT_SCHEMA_VERSION
        else DEFAULT_SCHEMA_VERSION
    )

    skill_sync_state = dict(skill_sync.last_sync_state())
    if source_version != _facade.VERSION:
        skill_sync_state["startup_stale"] = True
        skill_sync_state["hint"] = (
            f"Skill sync snapshot is from MCP startup version "
            f"{skill_sync_state.get('version') or _facade.VERSION} while source tree is "
            f"{source_version}: restart MCP to re-run startup skill sync, or call "
            "creo_get_recipe(topic='skill:SKILL.md') for live source docs."
        )
    payload: dict[str, Any] = {
        "server_name": "MCP_CREO_MechDog",
        "version": _facade.VERSION,
        "startup_version": _facade.VERSION,
        "source_version": source_version,
        "source_changed_since_startup": source_changed,
        "tool_profile": tool_profile,
        "tool_profile_source": tool_profile_source,
        "tool_count": len(tools),
        "total_registered_tool_count": len(all_tools),
        "toolkit_channel_mode": "single_channel_nonblocking",
        "units": {"length": "mm", "angle": "deg"},
        "creo_root": cfg.get("creo_root"),
        "skill_sync": skill_sync_state,
        "crosscad": {
            "package_version": crosscad_ir_contract_version(),
            "profiles_supported": ["1.4", "1.3", "1.2", "1.1", "1.0"],
            "export_default": export_default,
            "extensions_namespace": "creo",
            "conformance_level": "L2",
        },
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


_CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "surface": (
        "surface",
        "loft",
        "sweep",
        "quilt",
        "thicken",
        "solidify",
        "spatial_curve",
        "project_curve",
        "curve",
        "airfoil",
    ),
    "solid": (
        "extrude",
        "revolve",
        "loft",
        "sweep",
        "hole",
        "round",
        "chamfer",
        "shell",
        "draft",
        "mirror",
        "rib",
        "boolean",
    ),
    "sketch": ("sketch", "airfoil", "update_sketch"),
    "sheetmetal": ("sheetmetal", "flange", "wall", "unbend", "bend", "flat_pattern"),
    "assembly": (
        "assembly",
        "assemble",
        "component",
        "placement",
        "constraint",
        "interference",
        "recolor",
    ),
    "drawing": ("drawing", "gtol", "roughness", "dimension_tolerance"),
    "pattern": ("pattern", "transform", "mirror"),
    "datum": ("datum", "plane", "axis", "csys", "point"),
    "feature": (
        "feature",
        "group",
        "reorder",
        "udf",
        "dimension",
        "parameter",
        "relation",
        "material",
    ),
}


_TOOL_TO_PLAN_ROUTE: dict[str, dict[str, Any]] = {
    "creo_create_sketch": {"kind": "plan_op", "tool": "creo_execute_plan", "op": "sketch"},
    "creo_create_airfoil_section": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "airfoil_sketch",
    },
    "creo_set_airfoil_parameters": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "update_airfoil",
    },
    "creo_new_airfoil_blade": {
        "kind": "compact_tool",
        "tool": "creo_new_loft_part",
        "note": "Pass airfoil_sketch sections to creo_new_loft_part.",
    },
    "creo_group_features": {"kind": "plan_op", "tool": "creo_execute_plan", "op": "feature_group"},
    "creo_delete_feature": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "feature_state",
        "note": "Use action='delete'.",
    },
    "creo_transform_geometry": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "geometry_transform",
    },
    "creo_create_feature_tree": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "feature_tree",
    },
    "creo_measure_surface_group": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "surface_group_measure",
    },
    "creo_measure_surface_curvature": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "surface_curvature",
    },
    "creo_measure_edge_nearest": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "edge_nearest",
    },
    "creo_inspect_surface_quality": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "surface_quality_inspect",
    },
    "creo_save_model": {"kind": "plan_op", "tool": "creo_execute_plan", "op": "save"},
    "creo_dump_feature_tree": {"kind": "plan_op", "tool": "creo_execute_plan", "op": "dump_tree"},
    "creo_new_drawing": {
        "kind": "compact_tool",
        "tool": "creo_execute_plan",
        "note": "Pass model_type='drawing' with drawing_* operations.",
    },
    "creo_import_drawing": {
        "kind": "plan_op",
        "tool": "creo_execute_plan",
        "op": "drawing_import",
    },
    "creo_inspect_udf": {"kind": "plan_op", "tool": "creo_execute_plan", "op": "udf_inspect"},
    "creo_create_udf": {"kind": "plan_op", "tool": "creo_execute_plan", "op": "udf_create"},
}


def _format_field_type(annotation: Any) -> str:
    """Render clean JSON-friendly type strings without Pydantic/Python repr leaks."""
    origin = get_origin(annotation)
    if origin is Annotated:
        args = get_args(annotation)
        return _format_field_type(args[0]) if args else "Any"
    if origin is Union or isinstance(annotation, types.UnionType):
        parts = []
        for arg in get_args(annotation):
            label = _format_field_type(arg)
            if label not in parts:
                parts.append(label)
        return " | ".join(parts) if parts else "Any"
    if origin is Literal:
        return f"Literal[{', '.join(repr(a) for a in get_args(annotation))}]"
    if origin in (list, dict, tuple, set, frozenset):
        args = get_args(annotation)
        name = origin.__name__
        if not args:
            return name
        return f"{name}[{', '.join(_format_field_type(a) for a in args)}]"
    if annotation is type(None):
        return "None"
    if annotation is Any:
        return "Any"
    if isinstance(annotation, type):
        return annotation.__name__
    text = str(annotation)
    if "BeforeValidator(" in text or "FieldInfo(" in text or "WithJsonSchema(" in text:
        return _one_line_summary(text, limit=80)
    return text


def _nested_model_fields(annotation: Any) -> dict[str, dict[str, Any]] | None:
    """Expand subfields of small nested Pydantic BaseModel field annotations."""
    from pydantic import BaseModel
    from pydantic_core import PydanticUndefined

    def _unwrap(ann: Any) -> type[BaseModel] | None:
        origin = get_origin(ann)
        if origin is Annotated:
            args = get_args(ann)
            return _unwrap(args[0]) if args else None
        if origin is Union or isinstance(ann, types.UnionType):
            for arg in get_args(ann):
                if arg is type(None):
                    continue
                found = _unwrap(arg)
                if found is not None:
                    return found
            return None
        if isinstance(ann, type) and issubclass(ann, BaseModel):
            return ann
        return None

    model_cls = _unwrap(annotation)
    if model_cls is None:
        return None
    mfields = getattr(model_cls, "model_fields", None)
    if not mfields or len(mfields) > 12:
        return None
    out: dict[str, dict[str, Any]] = {}
    for subname, subinfo in mfields.items():
        entry: dict[str, Any] = {
            "required": subinfo.is_required(),
            "type": _format_field_type(subinfo.annotation),
        }
        if (
            not subinfo.is_required()
            and subinfo.default is not PydanticUndefined
            and subinfo.default_factory is None
        ):
            entry["default"] = subinfo.default
        desc_line = _one_line_summary(subinfo.description, limit=120)
        if desc_line:
            entry["description"] = desc_line
        out[subname] = entry
    return out


def _one_line_summary(text: str | None, *, limit: int = 150) -> str:
    if not isinstance(text, str):
        return ""
    line = " ".join(text.strip().splitlines()[0].split()) if text.strip() else ""
    if len(line) <= limit:
        return line
    return line[: limit - 3].rstrip() + "..."


def _infer_op_category(op_name: str) -> str:
    lower = op_name.lower()
    for cat_name, aliases in _CATEGORY_ALIASES.items():
        if any(alias in lower for alias in aliases):
            return cat_name
    return "general"


def _resolve_tool_route(tool_name: str, op_names: set[str]) -> dict[str, Any]:
    if tool_name in COMPACT_TOOL_SET:
        return {"kind": "compact_tool", "tool": tool_name}
    if tool_name in _TOOL_TO_PLAN_ROUTE:
        return dict(_TOOL_TO_PLAN_ROUTE[tool_name])
    candidate_op = tool_name.removeprefix("creo_")
    if candidate_op in op_names:
        return {"kind": "plan_op", "tool": "creo_execute_plan", "op": candidate_op}
    return {
        "kind": "requires_full_profile",
        "requires_tool_profile": "full",
        "note": "Not exposed in compact profile; set CREO_MCP_TOOL_PROFILE=full to invoke directly.",
    }


def _tokens_match(tokens: list[str], haystack: str) -> bool:
    lower = haystack.lower()
    return all(tok in lower for tok in tokens)


def _enforce_capabilities_query_budget(result: dict[str, Any]) -> dict[str, Any]:
    if serialized_size(result) <= RESPONSE_BUDGET:
        return result

    # Stage 1: trim verbose family prose and per-entry summaries first so
    # ``matching_operations[*]["fields"]`` (the requested parameter syntax) survives.
    families = result.get("matching_families")
    if isinstance(families, dict):
        compact_family_keys = (
            "enabled",
            "usable_now",
            "tool",
            "tools",
            "op",
            "actions",
            "operations",
        )
        for fam_name, fam in list(families.items()):
            if not isinstance(fam, dict):
                continue
            slim_fam = {k: fam[k] for k in compact_family_keys if k in fam}
            if "scope" in fam:
                slim_fam["scope"] = _one_line_summary(str(fam["scope"]), limit=220)
            families[fam_name] = slim_fam
    ops = result.get("matching_operations")
    if isinstance(ops, dict):
        for entry in ops.values():
            if isinstance(entry, dict):
                entry.pop("summary", None)
    tools_list = result.get("matching_tools")
    if isinstance(tools_list, list):
        for item in tools_list:
            if isinstance(item, dict):
                item.pop("summary", None)
    recipes_list = result.get("recipes")
    if isinstance(recipes_list, list):
        slim_recipe_keys = ("topic", "title", "resource_uri")
        result["recipes"] = [
            {k: item[k] for k in slim_recipe_keys if k in item} if isinstance(item, dict) else item
            for item in recipes_list
        ]
    result["truncated"] = True
    result["truncation_note"] = (
        "Query trimmed verbose family/tool/recipe summaries to fit the 32 KiB budget."
    )
    if serialized_size(result) <= RESPONSE_BUDGET:
        return result

    # Stage 1.5 (FEAT-180): drop the one-line field descriptions; the
    # ``fields`` parameter syntax itself survives until stage 2.
    if isinstance(ops, dict):
        for entry in ops.values():
            fields = entry.get("fields") if isinstance(entry, dict) else None
            if isinstance(fields, dict):
                for field in fields.values():
                    if isinstance(field, dict):
                        field.pop("description", None)
                        field.pop("nested_fields", None)
    result["truncation_note"] = (
        "Query trimmed verbose family/tool/recipe summaries and field descriptions to fit the 32 KiB budget."
    )
    if serialized_size(result) <= RESPONSE_BUDGET:
        return result

    # Stage 1.75 (FEAT-180 / v0.90.0): drop supplementary family ``scope`` prose
    # and compact overly verbose Pydantic ``type`` reprs (e.g. Annotated/WithJsonSchema)
    # before the ``fields`` parameter syntax is sacrificed.
    if isinstance(families, dict):
        for fam in families.values():
            if isinstance(fam, dict):
                fam.pop("scope", None)
    if serialized_size(result) <= RESPONSE_BUDGET:
        result["truncation_note"] = (
            "Query trimmed verbose family/tool/recipe summaries and field descriptions to fit the 32 KiB budget."
        )
        if serialized_size(result) <= RESPONSE_BUDGET:
            return result
    if isinstance(ops, dict):
        for entry in ops.values():
            fields = entry.get("fields") if isinstance(entry, dict) else None
            if isinstance(fields, dict):
                for field in fields.values():
                    if isinstance(field, dict) and isinstance(field.get("type"), str):
                        raw_type = field["type"]
                        if len(raw_type) > 120 and (
                            "Annotated[" in raw_type
                            or "BeforeValidator(" in raw_type
                            or "WithJsonSchema(" in raw_type
                            or "FieldInfo(" in raw_type
                        ):
                            field["type"] = _one_line_summary(raw_type, limit=120)
    result["truncation_note"] = (
        "Query trimmed verbose family/tool/recipe summaries, field descriptions, and long type reprs to fit the 32 KiB budget."
    )
    if serialized_size(result) <= RESPONSE_BUDGET:
        return result

    result["truncation_note"] = (
        "Query exceeded 32 KiB budget; pass a narrower category or keyword for full field details."
    )
    highlights = result.get("matching_boundary_highlights")
    if isinstance(highlights, list) and highlights and serialized_size(result) > RESPONSE_BUDGET:
        # The truncation marker is set before capping so its own bytes count
        # toward the fit the loop enforces (same for the stage-3 caps).
        result["matching_boundary_highlights_truncated"] = True
        while highlights and serialized_size(result) > RESPONSE_BUDGET:
            highlights.pop()
    if serialized_size(result) <= RESPONSE_BUDGET:
        return result

    # Stage 2: drop full ``fields`` maps from matching_operations (keep ``required_fields``).
    if isinstance(ops, dict):
        for entry in ops.values():
            if isinstance(entry, dict):
                entry.pop("fields", None)
    result["truncation_note"] = (
        "Query exceeded 32 KiB budget; pass a narrower category or keyword for full field details."
    )
    if serialized_size(result) <= RESPONSE_BUDGET:
        return result

    # Stage 3: cap list/dict item counts deterministically until within 32 KiB.
    if isinstance(tools_list, list) and tools_list and serialized_size(result) > RESPONSE_BUDGET:
        result["matching_tools_truncated"] = True
        while tools_list and serialized_size(result) > RESPONSE_BUDGET:
            tools_list.pop()

    if isinstance(ops, dict) and ops and serialized_size(result) > RESPONSE_BUDGET:
        result["matching_operations_truncated"] = True
        op_keys = list(ops.keys())
        while op_keys and serialized_size(result) > RESPONSE_BUDGET:
            ops.pop(op_keys.pop(), None)

    if isinstance(families, dict) and families and serialized_size(result) > RESPONSE_BUDGET:
        result["matching_families_truncated"] = True
        fam_keys = list(families.keys())
        while fam_keys and serialized_size(result) > RESPONSE_BUDGET:
            families.pop(fam_keys.pop(), None)

    return result


def _category_capabilities_response(
    category: str | None,
    full_payload: dict[str, Any],
    *,
    keyword: str | None = None,
    all_tool_entries: list[dict[str, Any]] | None = None,
    limit: int = 50,
    cursor: str | None = None,
    verbose: bool = False,
) -> dict[str, Any]:
    """Return on-demand operation parameter syntax, hidden-tool routes, and recipes."""
    from creo_mechdog.schema import Operation

    offset = 0
    page_limit = max(1, min(200, int(limit))) if isinstance(limit, int) else 50
    if isinstance(cursor, str) and cursor.strip():
        cand = cursor.strip()
        if ":" in cand:
            parts = cand.split(":", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                offset = int(parts[0])
                page_limit = max(1, min(200, int(parts[1])))
        elif cand.isdigit():
            offset = int(cand)

    cat_key = category.strip().lower() if isinstance(category, str) and category.strip() else None
    cat_keywords = _CATEGORY_ALIASES.get(cat_key, (cat_key,)) if cat_key else ()
    kw_text = keyword.strip() if isinstance(keyword, str) and keyword.strip() else None
    kw_tokens = kw_text.lower().split() if kw_text else []
    kw_compact = kw_text.lower().replace("_", "").replace(" ", "") if kw_text else ""

    # Sketch profile entities are not plan ops (they live inside sketch.entities /
    # sweep.profile / extrude.profile), so index their models for entity keywords
    # like b_spline / BSpline / spline (FEAT-240: previously returned 0 hits).
    from creo_mechdog.schemas import entities as _ent_mod

    matching_entities: dict[str, Any] = {}
    seen_entity_types: set[str] = set()
    for name in sorted(dir(_ent_mod)):
        obj = getattr(_ent_mod, name)
        if not (isinstance(obj, type) and name not in ("SketchConstraint", "SketchDimension")):
            continue
        mfields = getattr(obj, "model_fields", None)
        if not mfields or "type" not in mfields:
            continue
        t_args = get_args(mfields["type"].annotation)
        if not (t_args and len(t_args) == 1 and isinstance(t_args[0], str)):
            continue
        ent_type = t_args[0]
        if ent_type in seen_entity_types:
            continue
        seen_entity_types.add(ent_type)
        desc_blob = " ".join(str(fi.description or "") for k, fi in mfields.items() if k != "type")
        alias_blob = ""
        if ent_type == "b_spline":
            alias_blob = (
                "bspline b spline nurbs 样条 spline periodic closed loop knot span "
                "control_points controlPoints nurbs_control_points interpolation through_points"
            )
        elif ent_type == "spline":
            alias_blob = "spline b_spline 样条"
        hay = f"{ent_type} {name} {' '.join(mfields)} {mfields['type'].description or ''} {desc_blob} {alias_blob}"
        hay_compact = hay.lower().replace("_", "").replace(" ", "")
        if not kw_tokens or not (_tokens_match(kw_tokens, hay) or kw_compact in hay_compact):
            continue
        if (
            cat_keywords
            and not any(kw in ("sketch", "solid", "surface") for kw in cat_keywords)
            and kw_compact != ent_type.replace("_", "")
        ):
            continue
        fsum: dict[str, Any] = {}
        req: list[str] = []
        for fname, finfo in mfields.items():
            if finfo.is_required():
                req.append(fname)
            fsum[fname] = {
                "required": finfo.is_required(),
                "type": _format_field_type(finfo.annotation),
            }
            desc_line = _one_line_summary(finfo.description, limit=140)
            if desc_line:
                fsum[fname]["description"] = desc_line
        e_entry: dict[str, Any] = {
            "type": ent_type,
            "model": name,
            "used_in": ["sketch.entities", "sweep.profile", "extrude.profile"],
            "required_fields": sorted(req),
            "fields": fsum,
        }
        if ent_type == "b_spline":
            e_entry["guidance"] = (
                "Field names are snake_case: 'control_points' (not controlPoints / "
                "nurbs_control_points), 'degree' (1..10), 'knots', 'weights'. "
                "Closed periodic loop: pass 'periodic': true (or 'closed': true) with N unique "
                "periodic control_points and N+1 strictly increasing span 'knots' (or omit knots "
                "for uniform [0,1]); server converts exactly via Boehm knot insertion to a "
                "clamped B-spline (no duplicated endpoints, knot range [u_start, u_end]). "
                "Non-periodic explicit knots: length = len(control_points) + degree + 1. "
                "Interpolation through points: 'through_points' + 'parametrization' "
                "(centripetal/chordal/uniform) instead of control_points."
            )
        matching_entities[ent_type] = e_entry

    families = full_payload.get("families") or {}
    matching_families: dict[str, Any] = {}
    for fam_name in sorted(families):
        fam_val = families[fam_name]
        haystack = (
            f"{fam_name} {fam_val.get('tool', '')} {fam_val.get('scope', '')} "
            f"{' '.join(fam_val.get('operations') or ())}"
        ).lower()
        if cat_keywords and not any(kw in haystack for kw in cat_keywords):
            continue
        if kw_tokens and not _tokens_match(kw_tokens, haystack):
            continue
        matching_families[fam_name] = dict(fam_val) if isinstance(fam_val, dict) else fam_val

    union_type = get_args(Operation)[0] if get_args(Operation) else Operation
    op_classes = list(get_args(union_type))
    all_op_names: set[str] = set()
    matching_ops: dict[str, Any] = {}
    op_entries_raw: list[tuple[str, Any]] = []
    for op_cls in op_classes:
        op_field = getattr(op_cls, "model_fields", {}).get("op")
        if op_field is None:
            continue
        op_args = get_args(op_field.annotation)
        op_name = str(op_args[0]) if op_args else op_cls.__name__
        all_op_names.add(op_name)
        op_entries_raw.append((op_name, op_cls))

    for op_name, op_cls in sorted(op_entries_raw, key=lambda item: item[0]):
        if cat_keywords and not any(kw in op_name.lower() for kw in cat_keywords):
            continue
        field_names = [fname for fname in op_cls.model_fields if fname != "op"]
        op_doc = getattr(op_cls, "__doc__", None)
        op_haystack = f"{op_name} {' '.join(field_names)} {op_doc or ''}"
        if kw_tokens and not _tokens_match(kw_tokens, op_haystack):
            continue
        fields_summary: dict[str, Any] = {}
        required_fields: list[str] = []
        for fname, finfo in op_cls.model_fields.items():
            if fname == "op":
                continue
            is_req = finfo.is_required()
            if is_req:
                required_fields.append(fname)
            fields_summary[fname] = {
                "required": is_req,
                "type": _format_field_type(finfo.annotation),
            }
            # FEAT-180 / BUG-316: concise one-line schema description (<=140 chars).
            desc_line = _one_line_summary(finfo.description, limit=140)
            if desc_line:
                fields_summary[fname]["description"] = desc_line
            nested = _nested_model_fields(finfo.annotation)
            if nested:
                fields_summary[fname]["nested_fields"] = nested
        entry: dict[str, Any] = {
            "op": op_name,
            "category": _infer_op_category(op_name),
            "required_fields": sorted(required_fields),
            "fields": fields_summary,
        }
        summary_line = _one_line_summary(op_doc, limit=160)
        if summary_line:
            entry["summary"] = summary_line
        matching_ops[op_name] = entry

    category_fallback_info: dict[str, Any] | None = None
    if cat_keywords and kw_text and not matching_ops:
        kw_exact = kw_text.strip().lower()
        for op_name, op_cls in op_entries_raw:
            if op_name.lower() != kw_exact:
                continue
            fields_summary = {}
            required_fields = []
            for fname, finfo in op_cls.model_fields.items():
                if fname == "op":
                    continue
                is_req = finfo.is_required()
                if is_req:
                    required_fields.append(fname)
                fields_summary[fname] = {
                    "required": is_req,
                    "type": _format_field_type(finfo.annotation),
                }
                desc_line = _one_line_summary(finfo.description, limit=140)
                if desc_line:
                    fields_summary[fname]["description"] = desc_line
                nested = _nested_model_fields(finfo.annotation)
                if nested:
                    fields_summary[fname]["nested_fields"] = nested
            actual_cat = _infer_op_category(op_name)
            entry = {
                "op": op_name,
                "category": actual_cat,
                "required_fields": sorted(required_fields),
                "fields": fields_summary,
            }
            summary_line = _one_line_summary(getattr(op_cls, "__doc__", None), limit=160)
            if summary_line:
                entry["summary"] = summary_line
            matching_ops[op_name] = entry
            category_fallback_info = {
                "requested_category": category,
                "actual_category": actual_cat,
                "matched_operation": op_name,
                "note": (
                    f"Operation '{op_name}' belongs to category '{actual_cat}', "
                    f"not '{category}'; returned via exact cross-category fallback."
                ),
            }
            break

    all_recipes = recipe_loader.list_recipes().get("recipes") or []
    matching_recipes = sorted(
        (
            r
            for r in all_recipes
            if (
                not cat_keywords
                or any(
                    kw
                    in f"{r.get('topic', '')} {r.get('title', '')} {r.get('summary', '')}".lower()
                    for kw in cat_keywords
                )
            )
            and (
                not kw_tokens
                or _tokens_match(
                    kw_tokens,
                    f"{r.get('topic', '')} {r.get('title', '')} {r.get('summary', '')}",
                )
            )
        ),
        key=lambda item: str(item.get("topic", "")),
    )

    # FEAT-180: surface the boundary highlights whose text matches the keyword
    # so e.g. keyword="chamfer" also explains the D1/D2 face direction and the
    # per-set reference_surface rules instead of leaving them undiscoverable.
    matching_highlights: list[dict[str, Any]] = []
    if kw_text:
        for item in KNOWN_LIMITATIONS:
            hay = (
                f"{item.get('id', '')} {item.get('condition', '')} {item.get('release', '')} "
                f"{item.get('evidence', '')} {item.get('effect', '')}"
            )
            if not _tokens_match(kw_tokens, hay):
                continue
            matching_highlights.append(dict(item))

    tool_source = all_tool_entries if all_tool_entries is not None else []
    all_tool_names: set[str] = set()
    matching_tools: list[dict[str, Any]] = []
    for item in sorted(tool_source, key=lambda entry: str(entry.get("name", ""))):
        tool_name = str(item.get("name", ""))
        if not tool_name:
            continue
        all_tool_names.add(tool_name)
        desc = str(item.get("description") or "")
        route = _resolve_tool_route(tool_name, all_op_names)
        route_op = str(route.get("op") or "")
        haystack = f"{tool_name} {route_op} {desc}"
        if cat_keywords and not any(kw in f"{tool_name} {route_op}".lower() for kw in cat_keywords):
            continue
        if kw_tokens and not _tokens_match(kw_tokens, haystack):
            continue
        matching_tools.append(
            {
                "tool": tool_name,
                "exposed_in_compact": tool_name in COMPACT_TOOL_SET,
                "summary": _one_line_summary(desc, limit=140),
                "route": route,
            }
        )

    result: dict[str, Any] = {
        "category": category,
        "tool_profile": full_payload.get("tool_profile"),
        "available_categories": sorted(_CATEGORY_ALIASES.keys()),
    }
    if kw_text is not None:
        result["keyword"] = kw_text
    if category_fallback_info is not None:
        result["category_fallback"] = category_fallback_info
    # FEAT-279: fail-closed clarity and surface_loft contract notes, attached to
    # `result` so all three keyword return branches and the surface category
    # view carry them consistently.
    fc_hits = matching_fail_closed_entries(kw_text)
    if fc_hits:
        result["fail_closed_capabilities"] = fc_hits
        result["fail_closed_note"] = (
            "These capabilities are NOT verified native tools/operations. Do not confuse "
            "fuzzy matching_operations below (e.g. round conic_rho or drawing line style) "
            "with them; use callback_free_alternatives and state the limitation explicitly."
        )
    if cat_key == "surface" and not kw_text:
        result["fail_closed_capabilities"] = surface_fail_closed_catalog()
        result["surface_loft_contract"] = SURFACE_LOFT_CONTRACT_NOTES
    if cat_key == "surface":
        result["callback_free_alternatives"] = {
            "summary": (
                "When resident Blend callback is unavailable or source_changed_since_startup=true, "
                "direct loft / surface_loft(resident_panel) cannot append to an existing part. "
                "Use these callback-free routes instead:"
            ),
            "routes": [
                {
                    "use_case": "Multi-section solid loft (2-8 parallel XY, YZ, or XZ sections, straight or smooth)",
                    "tool": "creo_new_loft_part",
                    "scope": "new_part_only for the Blend itself (creates a new part; subsequent non-loft features such as sketch/extrude/hole/axis_pattern/round CAN be appended directly to this part via creo_execute_plan without splitting into an assembly; add intermediate sections if 3-section smooth bulges mid-span)",
                },
                {
                    "use_case": "Thin tapered curved wall (surface_loft + thicken alternative)",
                    "tool": "creo_new_loft_part(interpolation='straight')",
                    "scope": "Construct closed thin-band offsets at each Z station as solid loft sections",
                },
                {
                    "use_case": "Same-part tapered transition, axisymmetric spindle/cone, or variable-section solid",
                    "tool": "creo_execute_plan",
                    "scope": "three-point-arc revolve(mode='add') for axisymmetric/orthogonal spindles or arm-end cones (no callback, no Blend overshoot), extrude(draft_angle=...) for tapered walls, or revolve(new_body=true) + extrude(new_body=true) + boolean_bodies(method='intersect')",
                },
            ],
        }
    kw_lower = kw_text.lower() if kw_text else ""
    ordered_op_items = sorted(
        matching_ops.items(),
        key=lambda item: (
            0
            if (kw_lower and item[0].lower() == kw_lower)
            else (1 if (kw_lower and item[0].lower().startswith(kw_lower)) else 2),
            item[0],
        ),
    )

    # FEAT-218: when keyword matches an exact op name and verbose=False (without explicit
    # paging override), return only that op's fields + summary and list related ops/families
    # by name instead of dumping ~14 KB of fuzzy-matched ops and family prose.
    exact_op_name = (
        ordered_op_items[0][0]
        if (kw_lower and ordered_op_items and ordered_op_items[0][0].lower() == kw_lower)
        else None
    )
    use_exact_compact = (
        exact_op_name is not None
        and not verbose
        and cursor is None
        and offset == 0
        and page_limit == 50
    )

    # FEAT-248: when keyword matches an exact sketch entity type (e.g. 'arc',
    # 'b_spline', 'circle') and verbose=False, return the compact entity schema
    # immediately so it is never buried under ~20 KB of sketch/update_sketch ops.
    exact_entity_name = (
        kw_lower
        if (kw_lower and kw_lower in matching_entities)
        else (
            next(
                (
                    et
                    for et in matching_entities
                    if et.replace("_", "") == kw_lower.replace("_", "")
                ),
                None,
            )
            if kw_lower
            else None
        )
    )
    use_exact_entity_compact = (
        exact_entity_name is not None
        and exact_op_name is None
        and not verbose
        and cursor is None
        and offset == 0
        and page_limit == 50
    )
    if use_exact_entity_compact:
        related_entities = sorted(k for k in matching_entities if k != exact_entity_name)
        related_ops = [name for name, _ in ordered_op_items]
        result.update(
            {
                "exact_match": True,
                "match_kind": "sketch_entity",
                "matching_sketch_entity_count": 1,
                "matching_sketch_entities": {
                    exact_entity_name: matching_entities[exact_entity_name]
                },
                "related_sketch_entities": related_entities,
                "related_operations": related_ops,
                "matching_family_count": 0,
                "matching_families": {},
                "matching_operation_count": 0,
                "matching_operations": {},
                "matching_tool_count": 0,
                "matching_tools": [],
                "recipes": [
                    {k: item[k] for k in ("topic", "title", "resource_uri") if k in item}
                    if isinstance(item, dict)
                    else item
                    for item in matching_recipes
                ],
                "verbose_hint": (
                    "Exact sketch entity match returned in compact form; pass verbose=true "
                    "(or detail='full') to expand sketch/update_sketch_geometry ops and families."
                ),
            }
        )
        if matching_highlights:
            result["matching_boundary_highlight_count"] = len(matching_highlights)
            result["matching_boundary_highlights"] = matching_highlights
        return _enforce_capabilities_query_budget(result)

    if use_exact_compact:
        related_ops = [name for name, _ in ordered_op_items[1:]]
        related_families = sorted(matching_families.keys())
        exact_tools = [
            item
            for item in matching_tools
            if item.get("tool") == f"creo_{exact_op_name}"
            or (isinstance(item.get("route"), dict) and item["route"].get("op") == exact_op_name)
        ]
        result.update(
            {
                "exact_match": True,
                "matching_family_count": 0,
                "matching_families": {},
                "related_families": related_families,
                "matching_operation_count": 1,
                "matching_operations": {exact_op_name: matching_ops[exact_op_name]},
                "related_operations": related_ops,
                "matching_tool_count": len(exact_tools),
                "matching_tools": exact_tools,
                "recipes": [
                    {k: item[k] for k in ("topic", "title", "resource_uri") if k in item}
                    if isinstance(item, dict)
                    else item
                    for item in matching_recipes
                ],
                "verbose_hint": (
                    "Exact op match returned in compact form; pass verbose=true (or detail='full') "
                    "to expand matching_families and fuzzy-matched operations."
                ),
            }
        )
        if exact_op_name == "surface_loft":
            result["surface_loft_contract"] = SURFACE_LOFT_CONTRACT_NOTES
        if matching_highlights:
            result["matching_boundary_highlight_count"] = len(matching_highlights)
            result["matching_boundary_highlights"] = matching_highlights
        return _enforce_capabilities_query_budget(result)

    unavail_exact_hits: list[dict[str, Any]] = []
    if kw_lower and exact_op_name is None and exact_entity_name is None and matching_highlights:
        kw_re = re.compile(rf"(?<![a-z0-9_]){re.escape(kw_lower)}(?![a-z0-9_])", re.IGNORECASE)
        for item in matching_highlights:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or "")
            item_cond = str(item.get("condition") or "")
            item_eff = str(item.get("effect") or "")
            is_unavail = "unavailable" in item_id.lower() or "unavailable" in item_eff.lower()
            if is_unavail and (kw_re.search(item_cond) or kw_re.search(item_id)):
                unavail_exact_hits.append(item)
    if unavail_exact_hits:
        result["unavailable_exact_match"] = {
            "keyword": kw_text,
            "available": False,
            "reason": str(
                unavail_exact_hits[0].get("effect") or "Feature is unavailable or unproven."
            ),
            "highlights": unavail_exact_hits,
            "note": (
                f"Exact boundary match: '{kw_text}' is NOT available as a native tool/operation. "
                "Do not confuse fuzzy matches in matching_operations below with native support."
            ),
        }

    total_ops = len(ordered_op_items)
    paged_ops = dict(ordered_op_items[offset : offset + page_limit])
    total_tools = len(matching_tools)
    paged_tools = matching_tools[offset : offset + page_limit]
    has_more = (offset + page_limit) < max(total_ops, total_tools)

    result.update(
        {
            "matching_family_count": len(matching_families),
            "matching_families": matching_families,
            "matching_operation_count": total_ops,
            "matching_operations": paged_ops,
            "matching_tool_count": total_tools,
            "matching_tools": paged_tools,
            "recipes": matching_recipes,
        }
    )
    if offset > 0 or has_more or page_limit < max(total_ops, total_tools):
        result["pagination"] = {
            "offset": offset,
            "limit": page_limit,
            "returned_operations": len(paged_ops),
            "returned_tools": len(paged_tools),
            "next_cursor": f"{offset + page_limit}:{page_limit}" if has_more else None,
        }
    if matching_entities:
        result["matching_sketch_entity_count"] = len(matching_entities)
        result["matching_sketch_entities"] = matching_entities
    if matching_highlights:
        result["matching_boundary_highlight_count"] = len(matching_highlights)
        result["matching_boundary_highlights"] = matching_highlights
    if (
        kw_text
        and not matching_families
        and not matching_ops
        and not matching_recipes
        and not matching_tools
        and not matching_entities
    ):
        corpus = sorted(all_op_names | set(_CATEGORY_ALIASES) | all_tool_names)
        suggestions = difflib.get_close_matches(kw_text.lower(), corpus, n=8, cutoff=0.45)
        result["suggestions"] = suggestions
    if kw_lower == "surface_loft":
        result["surface_loft_contract"] = SURFACE_LOFT_CONTRACT_NOTES
    return _enforce_capabilities_query_budget(result)


async def creo_capabilities(
    detail: Literal["compact", "full"] = "compact",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
    category: str | None = None,
    keyword: str | None = None,
    verbose: bool = False,
) -> dict[str, Any]:
    """Describe capability boundaries, tool families, operation syntax, and hidden-tool routes. Default detail=compact returns one bounded summary page. Pass category ('surface', 'solid', 'sketch', 'sheetmetal', 'assembly', 'drawing', 'pattern', 'datum', 'feature') and/or keyword (e.g. 'flange', 'drawing', 'airfoil') to search execute_plan operation fields, recipes, matching boundary highlights, and compact/full routing on demand; exact op keyword matches default to compact output (pass verbose=true or detail='full' to expand matching_families and fuzzy matches). detail=full pages one section at a time with limit and next_cursor."""
    tool_entries = [
        {"name": tool.name, "description": tool.description}
        for tool in await _facade.mcp.list_tools()
    ]
    has_category = category is not None and bool(category.strip())
    has_keyword = keyword is not None and bool(keyword.strip())
    if has_category or has_keyword:
        if hasattr(_facade.mcp, "list_all_tools"):
            all_tools = await _facade.mcp.list_all_tools()
        else:
            all_tools = await _facade.mcp.list_tools()
        all_tool_entries = [
            {"name": tool.name, "description": tool.description} for tool in all_tools
        ]
        return await _facade.invoke(
            lambda: _category_capabilities_response(
                category if has_category else None,
                _facade._capabilities_payload(tool_entries),
                keyword=keyword if has_keyword else None,
                all_tool_entries=all_tool_entries,
                limit=limit,
                cursor=cursor,
                verbose=bool(verbose or detail == "full"),
            )
        )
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
