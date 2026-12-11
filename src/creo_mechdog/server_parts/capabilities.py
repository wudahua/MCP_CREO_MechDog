"""Capability snapshot assembly for :mod:`creo_mechdog.server` (DEV-119).

Moved verbatim out of ``server.py``; the server module keeps the MCP tool
decorators and the registration order. Names that tests replace with
``patch.object(server, ...)`` are resolved through the facade at call time so the
patch still reaches the running code.
"""

from __future__ import annotations

import sys
from typing import Any

import creo_mechdog.bridge as bridge
import creo_mechdog.generic_bridge as general
import creo_mechdog.server as _facade


def _support_status() -> dict[str, Any]:
    """Explicit capability boundaries so callers need not infer them (FEAT-008)."""
    return _facade.support_status(_facade.families())


def _capabilities_payload(tool_entries: list[dict[str, Any]]) -> dict[str, Any]:
    local_evidence = bridge.ROOT / "build/capability_evidence.json"
    evidence = (
        local_evidence
        if local_evidence.is_file()
        else bridge.ROOT / "docs/validation_development.json"
    )
    verified = bridge.read_json(evidence) if evidence.is_file() else {}
    if not verified:
        verified = {"status": "No historical feature summary installed"}
    loft_evidence = bridge.ROOT / "docs/validation_loft_seed.json"
    smooth_evidence = bridge.ROOT / "docs/validation_loft_smooth.json"
    multisection_evidence = bridge.ROOT / "docs/validation_multisection.json"
    portable_evidence = bridge.ROOT / "docs/validation_portable_modeling.json"
    increment_evidence = bridge.ROOT / "docs/validation_increment_025.json"
    verified = {
        "scope": "v0.2.5 selected-item acceptance is separate from historical feature suites; full Creo coverage is not claimed",
        "portable_modeling": bridge.read_json(portable_evidence)
        if portable_evidence.is_file()
        else {"status": "No portable modeling summary yet"},
        "development_025": bridge.read_json(increment_evidence)
        if increment_evidence.is_file()
        else {"status": "No v0.2.5 acceptance summary installed"},
        "historical_features": verified,
        "loft_seed": bridge.read_json(loft_evidence)
        if loft_evidence.is_file()
        else {"status": "No loft integration summary yet"},
        "loft_smooth": bridge.read_json(smooth_evidence)
        if smooth_evidence.is_file()
        else {"status": "No smooth Blend integration summary yet"},
        "loft_multisection": bridge.read_json(multisection_evidence)
        if multisection_evidence.is_file()
        else {"status": "No multisection Blend integration summary yet"},
    }
    artifacts = _facade.callback_setup_status(bridge.ROOT / "build")
    return {
        "name": "MCP_CREO_MechDog",
        "version": _facade.VERSION,
        "server_version": _facade.VERSION,
        "update": _facade.updates.snapshot(),
        "runtime": {
            "python_executable": sys.executable,
            "server_entry": str(_facade._SERVER_ENTRY),
            "code_root": str(_facade._CODE_ROOT),
            "python_package_root": str(_facade.SOURCE_PATHS.code_root),
            "resource_root": str(_facade.SOURCE_PATHS.resource_root),
            "data_root": str(_facade.SOURCE_PATHS.data_root),
            "job_root": str(bridge.JOBS),
            "model_root": str(general.MODELS),
            "source_fingerprints_at_startup": dict(_facade._LOADED_FINGERPRINTS),
            "source_changed_since_startup": _facade._source_fingerprints()
            != _facade._LOADED_FINGERPRINTS,
        },
        "unit": "mm",
        "angle_unit": "degrees",
        "scheduling": {
            "native_channels": 1,
            "admission": "reject_busy_without_creating_a_job",
            "busy_error": "isError=true with matching JSON text and structuredContent",
            "owner_fields": ["blocking_job_id", "blocking_model_id", "blocking_operation"],
            "retry_after_seconds": 5,
            "retry_interval_is_completion_estimate": False,
            "terminal_contract": "Model finalized under channel lock; job terminal published after release. Another caller may then occupy the channel.",
            "runner_channel_wait_seconds": 120,
            "unknown_outcome": "Reservation retained; inspect job.recovery. Explicit startup retry only rechecks the channel and never commits/replays an unknown job.",
            "disconnect_watchdog_seconds": 20,
            "queue_guarantees": "No public FIFO, capacity or admission-wait guarantee",
            "non_native_queries": [
                "creo_get_job",
                "creo_list_jobs",
                "creo_inspect_model",
                "creo_list_models",
                "creo_reconcile_model (inspect without live)",
            ],
        },
        "tool_count": len(tool_entries),
        "enabled_tool_count": len(tool_entries),
        "disabled_tools_hidden": True,
        "startup": {
            "automatic_by_default": True,
            "status_tool": "creo_startup_status",
            "readiness": "Toolkit connection verified before modeling admission",
            "config": ["auto_start_creo", "creo_startup_timeout_seconds", "creo_startup_psf"],
            "existing_sessions": "Reuse selected/unique session; never close Creo automatically",
            "unreadable_history": "Archive/rebuild only verified previous-boot startup history, with no existing session and under startup/Toolkit locks; preserve unknown job/model reservations",
            "boot_verification_budget_seconds": 5,
        },
        "unavailable_tools": ["creo_" + name for name in _facade.UNAVAILABLE_OPERATIONS],
        "modeling": "Composable native Creo features; geometry is not restricted to a plate recipe",
        "entities": [
            "line",
            "centerline",
            "circle",
            "arc",
            "polyline",
            "rectangle",
            "spline",
            "b_spline",
            "ellipse",
        ],
        "operations": [
            op for op in _facade.REGISTERED_OPERATIONS if op not in _facade.UNAVAILABLE_OPERATIONS
        ],
        "registered_operations": list(_facade.REGISTERED_OPERATIONS),
        "registered_but_unavailable_operations": list(_facade.UNAVAILABLE_OPERATIONS),
        "operations_note": (
            "operations lists currently callable operations; registered_operations also "
            "includes registered_but_unavailable_operations which cannot be invoked."
        ),
        "extrude_modes": ["add", "cut", "surface"],
        "extrude_depth_types": ["blind", "through_all", "to_next", "to_surface"],
        "extrude_directions": ["positive", "negative", "symmetric"],
        "extrude_symmetric_depth_semantics": "total_span",
        "extrude_symmetric_depth_note": (
            "direction='symmetric' depth is the TOTAL span centered on the sketch plane "
            "(Creo native symmetric): depth=74 builds +/-37 mm, each side = depth/2; "
            "the extrude_depth receipt reports depth_semantics/per_side_mm."
        ),
        "extrude_two_sided_asymmetric": True,
        "extrude_into_material": (
            "cut only: the executor measures the solid along the sketch normal and cuts into the "
            "material, publishing cut_direction{requested_direction,applied_direction,"
            "material_interval_mm}; the interval is a conservative oriented box"
        ),
        "extrude_both_sides_alias": "both_sides=true selects direction='symmetric' (depth is total span)",
        "extrude_through_all_modes": ["cut"],
        "revolve_modes": ["add", "cut", "surface"],
        "thin_features": True,
        "frames": {
            "XY": "u=+X,v=+Y,normal=+Z",
            "XZ": "u=+X,v=+Z,normal=-Y",
            "YZ": "u=+Y,v=+Z,normal=+X",
        },
        "frames_note": (
            "Offset datum_plane ops referencing principal axis='x'|'y'|'z' align their default "
            "published normal to frames.YZ/XZ/XY (+X/-Y/+Z) and return plane_frame. Dictionary "
            "sketch planes on arbitrary supports inherit the support normal unless v_axis or "
            "flip=true is supplied, and emit frame_warning (code='frame_mismatch') when an "
            "implicit axis-aligned support normal is opposite to frames.XY/XZ/YZ. "
            "Sketch coordinates deviation tolerance is configured via SketchOp.geometry_tolerance_mm "
            "(not deviation_tolerance_mm); bounding_box_mm is tessellation-based with an inward "
            "method_error_bound_mm relative to legacy_regeneration_outline_mm; runtime_admission=null "
            "alongside runtime_ready=true means all runtime checks passed; use "
            "creo_get_mass_properties_batch for multi-model mass queries."
        ),
        "tools": tool_entries,
        "references": _facade.reference_capabilities(),
        "arbitrary_planar_support": "plane={reference:{kind:surface,id:...},origin:[x,y,z],u_axis:[x,y,z]}",
        "workflow": "submit once -> poll get_job -> inspect model -> choose references -> append using expected_revision",
        "scope": "MCP-owned native part, sheetmetal, assembly and drawing models; plus read-only retrieval/display of existing on-disk models via creo_open_file. Tool availability does not prove every option or Creo operation is supported; consult validation evidence and coverage documentation.",
        "support_status": _support_status(),
        "complete_creo_coverage": False,
        "seed_library": _facade.seeds.list_seeds(),
        "direct_blend_callback": (
            {
                **artifacts,
                **{
                    k: cb_admission[k]
                    for k in ("readiness", "reason", "next_action", "checked_at")
                    if k in cb_admission
                },
                "loft_callable_now": bool(
                    cb_admission.get("readiness") == "ready" or cb_admission.get("admit_to_worker")
                ),
                "callback_readiness_reason": cb_admission.get("reason")
                or cb_admission.get("readiness")
                or "callback_observation_required",
                "manual_setup_checklist": [
                    "1. Verify build/blend_callback_protk.dat exists (generated by bridge.py build).",
                    "2. In Creo: Tools -> Auxiliary Applications -> Register/Start the blend callback once.",
                    "3. For automatic startup across restarts, set allow_resident_callback_autostart=true in config.json and restart Creo.",
                ],
                "callback_free_alternative": "creo_new_loft_part",
                "autostart_config_key": "allow_resident_callback_autostart",
            }
            if (cb_admission := bridge.callback_admission_status(artifacts))
            else {
                **artifacts,
                "loft_callable_now": False,
                "callback_readiness_reason": "callback_observation_required",
                "manual_setup_checklist": [
                    "1. Verify build/blend_callback_protk.dat exists (generated by bridge.py build).",
                    "2. In Creo: Tools -> Auxiliary Applications -> Register/Start the blend callback once.",
                    "3. For automatic startup across restarts, set allow_resident_callback_autostart=true in config.json and restart Creo.",
                ],
                "callback_free_alternative": "creo_new_loft_part",
                "autostart_config_key": "allow_resident_callback_autostart",
            }
        ),
        "release_status": _facade.release_status(_facade.VERSION),
        "families": _facade.project_worker_availability(
            _facade.families(),
            bridge.surface_loft_admission_identity(),
            bridge.channel_health().get("surface_loft_runtime"),
            cb_admission,
        ),
        "known_limitations": list(_facade.KNOWN_LIMITATIONS),
        "plan_examples": list(_facade.PLAN_EXAMPLES),
        "unavailable_operations": _facade.UNAVAILABLE_OPERATIONS,
        "evidence_directory": str(bridge.ROOT / "build"),
        "verified_evidence": verified,
    }
