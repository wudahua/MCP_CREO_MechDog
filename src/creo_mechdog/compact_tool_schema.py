"""Compact-mode MCP tool schema & description slimming (FEAT-175).

Used ONLY by ``ValidationMCPServer.list_tools()`` when ``tool_profile="compact"``
so ``tools/list`` stays deterministic and well under ``COMPACT_TOOLS_MAX_BYTES``
(40 KiB) without mutating full-mode schemas, Pydantic validation inside
``call_tool``, or full-profile docstrings.
"""

from __future__ import annotations

import copy
from typing import Any

COMPACT_TOOLS_MAX_BYTES = 40 * 1024

_COMPACT_DESCRIPTIONS: dict[str, str] = {
    "creo_reconcile_model": (
        "Inspect model recovery evidence first (mode='inspect', live=false). Apply only a "
        "listed action with fresh evidence, matching revision, pending job and confirmations. "
        "Confirm panel closure only after verifying the dialog is closed. Poll accepted jobs."
    ),
    "creo_execute_plan": (
        "Execute an ordered feature plan (max 200 ops). Omit model_id to create a new model "
        "(model_type='part'|'sheetmetal'|'assembly'|'drawing'); existing models require "
        "expected_revision. In compact mode, solid/sheetmetal/surface/drawing ops (round, chamfer, "
        "shell, draft, hole, mirror, linear_pattern, axis_pattern, sweep, feature_state, "
        "drawing_*) run inside operations[]; query exact op syntax via "
        "creo_capabilities(category=..., keyword=...). wait_seconds (default 12, max 25, 0=async) "
        "waits inline and returns a job_id for creo_get_job(detail='poll', wait_seconds=60). "
        "Pass plan_file for large plans, replay_from_model_id to rebuild a fresh model from a "
        "previous model's recorded plan, replace_if_exists=true to overwrite, "
        "verify_mode='memory'|'final_reload'|'every_step_reload', or dry_run=true for offline "
        "validation/preflight without calling Creo. "
        "On failure read message and result.failed_operation (result.operations only holds ops completed before failure)."
    ),
    "creo_new_loft_part": (
        "Create a NEW metric part with a native solid Blend from 2-20 parallel XY/YZ/XZ sections "
        "(new_part_only for the Blend; later features append via creo_execute_plan). Omit "
        "seed_file/seed_feature_id to auto-select a seed matching count and interpolation "
        "('straight'|'smooth'). Pass plan_file for large profiles, replace_if_exists=true to "
        "overwrite, wait_seconds (default 12, max 25) for inline wait, and "
        "response_detail='summary'|'poll'|'compact'|'full'. Query section fields via "
        "creo_capabilities(category='sketch') or creo_get_recipe('solid_blend_and_seeds')."
    ),
    "creo_list_session_models": (
        "Read a frozen Creo inventory (limit 1..50, next_cursor). Find is_current, type, "
        "origin and proven model_id. Never use session_model_id or a display name as "
        "model_id. No activation, adoption, erase or Blend callback required."
    ),
    "creo_adopt_current_model": (
        "Adopt a managed copy of the active independent mm part/sheetmetal. Start with "
        "mode='inspect' and verify the source. For snapshot_required use prepare, poll "
        "creo_get_job and review result.adoption. Apply only with confirmed model_id and "
        "evidence_token and a fresh idempotency_key per prepare/apply. Poll to success "
        "before inspecting the copy. Never save the original."
    ),
    "creo_inspect_stl": (
        "Read an absolute local .stl (binary or single ASCII solid, <=128 MiB, <=2M facets). "
        "Raw unitless bounds, count and sha256. Set limit=1..64 for vertices, then offset="
        "next_offset with expected_sha256. Use diagnose_mesh=true alone for topology "
        "(<=1M faces, 750k vertices, 1.6M edges). For <=50k facets set recognize_geometry=true "
        "without paging for plane, round wall and hole candidates. Confirm length_unit "
        "for results in mm. No Creo connection, import or managed model."
    ),
    "creo_inspect_model": (
        "Read a saved verified model snapshot (compact by default: identity, revision, volume, "
        "area, bounding_box_mm, counts, merged_counts). For full arrays set detail='full' with "
        "section ('features'|'surfaces'|'edges'|'bodies'|'components'|'component_bounds'|"
        "'component_cylindrical_axes'|...) and cursor pagination; supports near=[x,y,z]+limit, "
        "label (features), surface_filter (surfaces), include_extent (features), and "
        "fields=[...] (project keys when detail='full' with a section)."
    ),
    "creo_get_job": (
        "Read modeling progress or result without holding the Toolkit channel lock. detail: "
        "'summary' (smallest scalar/status view), 'compact' (32 KiB bounded view, supports "
        "sections=[...]), 'poll' (lightweight compact poll; recommended with wait_seconds=60 and "
        "sections=['inspection_summary']), or 'full' (default, paginated via section/limit/cursor "
        "including operations_result[i] drill-down). response_detail is a compatibility alias."
    ),
    "creo_startup_status": (
        "Check Creo/Toolkit startup readiness and auto-start or select a unique running Creo "
        "session. Pass retry=true after resolving recheck_required or launching Creo; pass "
        "retry=true, close_unresponsive_sessions=true to terminate only visible Not Responding "
        "session groups before reconnecting; pass detail='compact' for concise status. Never "
        "closes Creo automatically."
    ),
    "creo_export_model": (
        "Export a verified saved model to STEP, STL, IGES, JPEG, PDF, or native_bundle. "
        "stl_options accepts {chord_height_mm, angle_control}; jpeg_options accepts view "
        "(isometric/iso/front/back/top/bottom/left/right or 3x3 row-major right-handed view_matrix "
        "with v_screen = v_model * M: col0=right, col1=up, col2=to-camera), width_px/height_px "
        "(200-2400), fit ('default'|'tight'|'bbox'), zoom (0.1-20.0), and target_mm."
    ),
    "creo_get_mass_properties": (
        "Read native mass, volume, surface area, bounding box, and center of gravity for a model. "
        "Optional density_g_cm3 computes what-if mass without modifying the model."
    ),
    "creo_erase_session_models": (
        "Inspect or erase models currently loaded in Creo session memory (never deletes saved "
        "disk files). Use mode='inspect' first to obtain an evidence_token, then mode='apply' "
        "with targets and idempotency_key."
    ),
    # BUG-302: every compact tool needs a static description here. Falling back to
    # the FastMCP docstring rendering makes description_sha256 drift across mcp /
    # FastMCP versions (multi-paragraph docstrings dedent differently), which broke
    # the golden snapshot in the official 0.83.0 package. Keep these single-source
    # and update the golden snapshot together with any wording change.
    "creo_session_status": (
        "Check the configured/unique Creo session through Toolkit without rebuilding. Every "
        "return branch carries server_version; busy returns its occupying job, probe_timeout "
        "returns recovery guidance, and an active panel guard returns its model_id plus "
        "reconciliation steps. connected=true requires verification; ambiguous or stale session "
        "selections never fall back to a random session. Includes a read-only "
        "creo_process_snapshot (pid/name/created_at/matches). Use creo_startup_status(retry=true) "
        "for a bounded recheck. session_health reuses this completed probe plus already recorded "
        "job results; it never adds a connection, save or session probe. Pass detail='compact' "
        "for a bounded status summary keeping blockers, panel guard and next steps. "
        "Use creo_list_session_models for open models and creo_inspect_stl for disk meshes."
    ),
    "creo_callback_status": (
        "Read resident Blend readiness without building, loading a DLL, launching Creo or "
        "changing models. Each native probe launch has a 9-second budget and verifies a fresh "
        "nonce, module/loader hashes, protocol, command and resource root. Returns "
        "ready/not_loaded/version_mismatch/unknown with identities, affected_operations, "
        "unaffected_alternatives and recovery_steps; not_loaded is provable and its instruction "
        "leads with the one-time registration entry, unknown means the loaded state cannot be "
        "confirmed, and a failed probe never changes channel health "
        "(modeling_admission_affected=false). Old protocol-2 registration requires a one-time "
        "migration. Do not replay unknown_outcome. Pass detail='compact' for a bounded summary."
    ),
    "creo_server_info": (
        "Return read-only server identity, version, tool count, and channel policy without "
        "connecting Toolkit."
    ),
    "creo_capabilities": (
        "Describe capability boundaries, tool families, operation syntax, and hidden-tool routes. "
        "Default detail=compact returns one bounded summary page. Pass category ('surface', "
        "'solid', 'sketch', 'sheetmetal', 'assembly', 'drawing', 'pattern', 'datum', 'feature') "
        "and/or keyword (e.g. 'flange', 'drawing', 'airfoil') to search execute_plan operation "
        "fields, recipes, and compact/full routing on demand. detail=full pages one section at a "
        "time with limit and next_cursor."
    ),
    "creo_get_recipe": (
        "Lazy-load engineering process recipes for complex Creo operations (no Creo connection). "
        "Omit topic to list available recipes with summaries; pass a topic (e.g. "
        "'boundary_blend', 'variable_section_sweep', 'surface_trim_merge', "
        "'solid_blend_and_seeds', 'ir_and_semantic_refs') to read the full rules on demand."
    ),
    "creo_new_part": (
        "Create a new metric native part with datum planes and coordinate system. Returns "
        "model_id and job_id. model_name: 1-31 chars of lowercase letters/digits/underscores, "
        "letter or digit first; uppercase input is normalized to lowercase."
    ),
    "creo_list_seeds": (
        "Discover bundled/registered native Blend seeds and verify their SHA256. available means "
        "matching file bytes only, not current Creo compatibility; listing never connects to "
        "Creo and never trial-loads a seed. seed_build_version is null when provenance is "
        "unknown; native_compatibility contains bounded historical loads tied to seed SHA256 and "
        "native release/session. No manual paths/feature IDs are needed for auto-selected lofts."
    ),
    "creo_execute_ir": (
        "Validate and execute a declarative Feature Graph JSON IR batch using the unified "
        "MechDog Exchange Profile ('crosscad-ir/1.1', 'crosscad-ir/1.0', or "
        "'0.8.0-mechdog-draft', units='meters') via the offline crosscad compiler (fail-closed "
        "on any GAP, zero Creo calls). Pass inline ir or ir_file (absolute path) and optional "
        "model_name for a new part. dry_run=true runs offline compile+preflight only "
        "(native_called=false). response_detail supports 'full'|'compact'|'poll'|'summary'; "
        "infer_missing_datum_frames=true infers canonical Y-up frames for datum-only sketches "
        "omitting frame (emits CROSSCAD_SKETCH_FRAME_INFERRED; default false). "
        "datum_frame_policy='auto'|'as_given'|'sw_canonical' controls flipped-frame extrude.reversed "
        "alignment. Legacy "
        "'creo-ir/1.0' was retired in v0.112.0 (IR_SCHEMA_VERSION_REMOVED). "
        "See creo_get_recipe(topic='ir_and_semantic_refs')."
    ),
    "creo_set_dimensions": (
        "Modify native model dimensions by IDs returned in inspection. values=[{id:int, "
        "value:float, expected_value?:float, expected_symbol?:str, expected_owner?:str|int}]. "
        "Optional expected_* pins are checked against the live dimension before the first write: "
        "a mismatch, an unknown pin target (symbol/owner/value not readable) or a "
        "relation-driven dimension refuses the whole plan, so a stale plan cannot move a shifted "
        "dimension. Regenerate, save and verify."
    ),
    "creo_new_sheetmetal": (
        "Prepare a metric sheetmetal model; `template` decides which first wall it can host. "
        "template='conversion' (default) starts from the solid template, where the first wall "
        "created by creo_sheetmetal_wall converts the body to sheetmetal; template='native_planar' "
        "starts from Creo's own sheetmetal template, the only kind of part that can host "
        "creo_sheetmetal_planar_wall (the native unattached planar wall). Wait for this job's "
        "terminal state before submitting wall operations. creo_execute_plan without model_id "
        "creates a plain part by default and never converts an existing solid part into "
        "sheetmetal implicitly."
    ),
    "creo_new_assembly": (
        "Create a native metric assembly with default datum planes from the locally installed "
        "template. Pass replace_if_exists=true to overwrite a same-name session assembly "
        "(allocates a new model_id at revision 1 rather than incrementing the previous model_id)."
    ),
    "creo_set_sketch_dimensions": (
        "Modify named explicit sketch dimensions, or numeric sketch dimension IDs, and "
        "regenerate dependent features."
    ),
}

_COMPACT_PROPERTY_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "creo_execute_plan": {
        "operations": (
            "Ordered list of feature operations (each dict has 'op'). "
            "Query exact fields on demand with creo_capabilities(category=..., keyword=...)."
        ),
    },
    "creo_new_loft_part": {
        "sections": (
            "2-20 parallel XY/YZ/XZ sketch or airfoil_sketch operations. "
            "Query exact fields via creo_capabilities(category='sketch') or "
            "creo_get_recipe(topic='solid_blend_and_seeds')."
        ),
    },
    "creo_get_job": {
        "detail": (
            "Response view: 'full' (default, paginated), 'compact' (<=32 KiB, supports sections), "
            "'poll' (lightweight compact poll), 'summary' (smallest scalar view). Alias: response_detail."
        ),
        "section": (
            "detail='full' section ('operations_input', 'operations_result', 'result_entries', "
            "'status', 'operations_result_entries', 'operations_input_entries', or 'operations_result[i]')."
        ),
        "cursor": "Opaque pagination cursor for detail='full'.",
        "sections": (
            "Compact/poll block filter (e.g. ['operations', 'inspection_summary', 'component_bounds']); "
            "[] keeps outcome/revision/save evidence only."
        ),
        "wait_seconds": "Long-poll persisted job record 0-300 s without locking Toolkit channel.",
        "response_detail": "Compatibility alias for detail (do not pass conflicting values).",
    },
    "creo_inspect_model": {
        "near": "Optional [x,y,z] mm anchor (requires detail='full', section='edges'|'surfaces').",
        "max_distance_mm": "Optional non-negative mm distance ceiling paired with near.",
        "label": "Exact feature label lookup (requires detail='full', section='features').",
        "surface_filter": (
            "Geometric filter for detail='full', section='surfaces': "
            "{type:'cylinder'|'plane', radius_mm, radius_tolerance_mm, axis, normal, "
            "normal_directed, axis_tolerance_deg, body_id}."
        ),
        "include_extent": "When detail='full', section='features', include per-feature 3D extent_mm.",
    },
    "creo_export_model": {
        "stl_options": "STL quality options: {chord_height_mm, angle_control}.",
        "jpeg_options": (
            "JPEG options: {view|view_matrix, width_px, height_px, fit, zoom, target_mm}."
        ),
    },
    "creo_execute_ir": {
        "response_detail": "Response view: 'full' (default), 'compact', 'poll', or 'summary'.",
        "infer_missing_datum_frames": (
            "When true, infer canonical Y-up frame for datum-only sketches omitting frame."
        ),
        "datum_frame_policy": (
            "Flipped-frame extrude.reversed policy: 'auto' (default), 'as_given', or 'sw_canonical'."
        ),
        "dry_run": "When true, run offline compile+preflight only (native_called=false).",
    },
}

_STUB_PROPERTIES: dict[str, dict[str, dict[str, Any]]] = {
    "creo_execute_plan": {
        "operations": {
            "anyOf": [
                {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"op": {"type": "string"}},
                        "required": ["op"],
                        "additionalProperties": True,
                    },
                },
                {"type": "null"},
            ],
            "default": None,
        },
    },
    "creo_new_loft_part": {
        "sections": {
            "anyOf": [
                {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {
                                "type": "string",
                                "enum": ["sketch", "airfoil_sketch"],
                            }
                        },
                        "required": ["op"],
                        "additionalProperties": True,
                    },
                },
                {"type": "null"},
            ],
            "default": None,
        },
    },
}


def slim_compact_tool(tool: Any) -> Any:
    """Return a compact-mode copy of ``tool`` with slimmed schema & descriptions.

    Leaves ``tool`` untouched if it has no compact overrides. Full Pydantic
    validation still runs inside ``call_tool`` on the registered tool model.
    """
    name = getattr(tool, "name", "")
    updates: dict[str, Any] = {}
    if name in _COMPACT_DESCRIPTIONS:
        updates["description"] = _COMPACT_DESCRIPTIONS[name]

    schema = getattr(tool, "input_schema", None)
    if isinstance(schema, dict):
        stubs = _STUB_PROPERTIES.get(name, {})
        prop_descs = _COMPACT_PROPERTY_DESCRIPTIONS.get(name, {})
        if "$defs" in schema or stubs or prop_descs:
            slim_schema = {k: copy.deepcopy(v) for k, v in schema.items() if k != "$defs"}
            props = dict(slim_schema.get("properties") or {})
            for prop_name, stub in stubs.items():
                if prop_name in props:
                    props[prop_name] = copy.deepcopy(stub)
            for prop_name, short_desc in prop_descs.items():
                if prop_name in props and isinstance(props[prop_name], dict):
                    prop_copy = dict(props[prop_name])
                    prop_copy["description"] = short_desc
                    props[prop_name] = prop_copy
            slim_schema["properties"] = props
            updates["input_schema"] = slim_schema

    if not updates:
        return tool
    return tool.model_copy(update=updates)
