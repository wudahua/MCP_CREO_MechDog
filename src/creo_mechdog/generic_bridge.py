"""Persistent owned models and composable general feature jobs."""

from __future__ import annotations

import copy  # noqa: F401
import hashlib
import json
import math  # noqa: F401
import os
import re
import shutil
import subprocess
import sys
import threading  # noqa: F401
import time  # noqa: F401
import uuid
from pathlib import Path
from typing import Any

from creo_mechdog import (
    bridge,
    component_changes,  # noqa: F401
    feature_state,
    model_archive,
    model_registry,
    operation_results,  # noqa: F401
    panel_session_guard,
    panel_wait,  # noqa: F401
)
from creo_mechdog.capabilities import (
    WORKER_CONDITIONAL_OPERATIONS,
    is_panel_route,
    probe_permit_for_operations,
    require_available,
    require_kernel_completion,
    require_panel_directions,
    require_panel_route,
    require_worker_availability,
)
from creo_mechdog.generic_parts.batch import (  # noqa: F401
    MASS_PROPERTIES_BATCH_BUDGET_SECONDS,
    MASS_PROPERTIES_BATCH_LIMIT,
    MASS_PROPERTIES_BATCH_MAX_BUDGET_SECONDS,
    MASS_PROPERTIES_BATCH_MIN_BUDGET_SECONDS,
    MASS_PROPERTIES_BATCH_MIN_ITEM_SECONDS,
    _batch_budget,
    _batch_failure,
    _batch_model_ids,
    _checkpoint_present,
    _component_summary,
    _edge_nearest_reference,
    _request_view,
)
from creo_mechdog.generic_parts.panel import (  # noqa: F401
    PANEL_PHASE_SECONDS,
    TERMINATION_SECONDS,
    _panel_exit_evidence,
    _panel_wait_identity,
    _retire_panel_guard_after_result,
    _retire_panel_guard_for_cancel,
    _terminate_process_tree,
    _worker_owner_pid,
)
from creo_mechdog.generic_parts.preflight import (  # noqa: F401
    _PANEL_COMPOSITE_TYPES,
    _PANEL_SINGLE_CURVE_TYPES,
    _check_draft_collapse,
    _check_loft_sections,
    _check_panel_surface_loft_sections,
    _check_revolve_axis_collinear_split,
    _check_revolve_axis_missing,
    _sketch_plane_normal_and_offset,
    callback_free_route_hint,
)
from creo_mechdog.model_queries import inspect_page, list_page  # noqa: F401
from creo_mechdog.schema import (
    Assertions,
    LoftOp,  # noqa: F401
    validate_linear_pattern_leaders,
    validate_operations,
)
from creo_mechdog.sketch_regions import adapt_region_extrudes

MODELS = bridge.ROOT / "models"

#: BUG-121: operations that cannot change the model. A plan made only of these is
#: admitted as a read-only job, so a saved baseline that drifted (a GUI edit and
#: save between MCP jobs) cannot refuse a read the caller is entitled to.
INSPECTION_ONLY_OPERATIONS = (
    "dump_tree",
    "export",
    "udf_inspect",
    "mass_properties",
    "surface_group_measure",
    "surface_curvature",
    "surface_quality_inspect",
    "edge_nearest",
    "probe_points",
    "export_ir_source",
    "check_interference",
)


class SurfaceGroupMeasurementFailed(RuntimeError):
    """Read-only group measurement failed; the payload keeps the job identity.

    ``server.invoke`` publishes any exception whose text equals its JSON payload
    as a structured MCP error, so the caller receives job_id/model_id/status and
    the native reason instead of a bare message (2026-11-08 Creo 10 feedback).
    """

    def __init__(self, payload: dict):
        self.payload = payload
        super().__init__(json.dumps(payload, ensure_ascii=False))


def model_path(model_id: str) -> Path:
    if not bridge.JOB_ID.fullmatch(model_id):
        raise ValueError("Invalid model_id")
    path = MODELS / model_id
    if path.is_symlink() or path.is_junction():
        raise ValueError("Model directories cannot be links")
    return path


def model_info(model_id: str) -> dict:
    return model_registry.read_control(model_path(model_id))


# FEAT-033 (2026-11-10 0.19.3 feedback, batch B): an accepted job may carry its
# own executor budget. Bounds keep the value meaningful: below the minimum a
# legitimate native run cannot even build and load, above the maximum it stops
# being an upper bound and starts pinning the serial Toolkit channel for hours.
EXECUTOR_TIMEOUT_MIN_SECONDS = 60
EXECUTOR_TIMEOUT_MAX_SECONDS = 7200


def validate_executor_timeout(value: int | None) -> int | None:
    """Return a validated per-job budget, or None for the server default.

    Bool is rejected explicitly: ``True`` is an ``int`` in Python and would
    otherwise become a silent one-second budget.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            "timeout_seconds must be an integer number of seconds, "
            f"{EXECUTOR_TIMEOUT_MIN_SECONDS}-{EXECUTOR_TIMEOUT_MAX_SECONDS}; no job was created"
        )
    if not EXECUTOR_TIMEOUT_MIN_SECONDS <= value <= EXECUTOR_TIMEOUT_MAX_SECONDS:
        raise ValueError(
            f"timeout_seconds={value} is outside {EXECUTOR_TIMEOUT_MIN_SECONDS}-"
            f"{EXECUTOR_TIMEOUT_MAX_SECONDS}; omit it to use the server budget, "
            "or pick a value inside the range; no job was created"
        )
    return value


def validate_save_position(operations: list[dict]) -> None:
    """Refuse a mid-plan ``save`` that would look like a checkpoint (FEAT-121).

    The executor saves once after the last operation, and a later failure rolls
    the job back to the verified baseline. A ``save`` followed by more
    operations therefore persists nothing midway: it is a silent no-op that a
    caller can mistake for a local checkpoint (gap 5.3 suggestion 4, whose
    in-job multi-checkpoint semantics remain frozen). A terminal ``save`` or a
    save-only plan keeps the old behaviour, including the documented
    ``creo_save_model`` route.
    """
    positions = [
        index
        for index, operation in enumerate(operations)
        if isinstance(operation, dict) and operation.get("op") == "save"
    ]
    if positions and positions[-1] != len(operations) - 1:
        raise ValueError(
            f"operations[{positions[-1]}].save is terminal: the job saves once after the last "
            "operation, so a save followed by more operations creates no checkpoint. Remove the "
            "mid-plan save and split the plan into separate jobs with expected_revision "
            "(the FEAT-121 recipe); recover a failed job with creo_reconcile_model and "
            "restore_baseline. No job was created."
        )


def job_timeout_seconds(request: dict) -> int:
    """The budget the runner enforces for an accepted request.

    The frozen value on the request wins; a legacy request without it falls
    back to the server setting, so already-queued jobs keep their behaviour.
    """
    value = request.get("timeout_seconds")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return int(bridge.config().get("generic_timeout_seconds", 600))


#: BUG-131: cancellation is its own terminal status; every other terminal value
#: is reported as-is, so a second cancel never invents a new outcome.
CANCEL_TERMINAL_STATUSES = ("succeeded", "failed", "unknown_outcome", "cancelled")
CANCEL_ACTIVE_STATUSES = ("queued", "running")
#: BUG-131: a native worker whose log stops growing for this long counts as
#: stalled. The regular job budget still applies; 0 disables the watchdog.
STALL_WATCHDOG_SECONDS = 600
WORKER_POLL_SECONDS = 2.0


class WorkerStalled(RuntimeError):
    """The native worker wrote nothing for the whole stall budget."""


def stall_watchdog_seconds() -> int:
    value = bridge.config().get("generic_stall_seconds", STALL_WATCHDOG_SECONDS)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return STALL_WATCHDOG_SECONDS
    return value


def panel_phase_seconds() -> int:
    """BUG-120/D4.3: how long a trusted panel wait phase may stay silent.

    A bounded constant, not a knob a client or a sidecar can extend: the watcher
    measures the phase from its own clock and the job budget still caps it.
    """
    value = bridge.config().get("generic_panel_phase_seconds", PANEL_PHASE_SECONDS)
    # Unlike generic_stall_seconds, 0 is not "disabled" here: a zero-length phase
    # window would terminate on the first tick, so a non-positive value keeps the
    # default bounded window instead of quietly changing the contract.
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return PANEL_PHASE_SECONDS
    return min(value, EXECUTOR_TIMEOUT_MAX_SECONDS)


def _job_request(directory: Path) -> dict:
    """This job's own request view, or an empty one when it cannot be read."""
    try:
        value = bridge.read_json(directory / "request.json")
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _job_readonly(manifest: dict, request: dict) -> bool:
    """Whether this job could only read (BUG-149).

    The manifest carries the admitted flag. A legacy job without it is judged by
    its own request, and anything unreadable counts as mutation-capable: an
    unknown plan must never free a reservation it might have used.
    """
    recorded = manifest.get("readonly")
    if isinstance(recorded, bool):
        return recorded
    return request.get("readonly") is True


def _identity_alive(recorded: object) -> bool | None:
    """Check {pid, created} liveness; None if recorded lacks creation timestamp."""
    if not isinstance(recorded, dict):
        return None
    pid = recorded.get("pid")
    created = recorded.get("created")
    if (
        isinstance(pid, bool)
        or not isinstance(pid, int)
        or pid <= 0
        or not isinstance(created, int)
    ):
        return None
    if os.name != "nt":
        return bridge._pid_alive(pid)
    try:
        current = bridge.process_identity(pid)
    except OSError:
        return True
    return bool(current and current.get("created") == created)


def submit(
    operations: list[dict],
    model_id: str | None = None,
    model_name: str | None = None,
    expected_revision: int | None = None,
    assertions: dict | None = None,
    readonly: bool = False,
    model_type: str = "part",
    loft_seed: dict | None = None,
    template_name: str | None = None,
    timeout_seconds: int | None = None,
    response_detail: str = "full",
    write_back_snapshot: bool = False,
    verify_mode: str = "final_reload",
    replace_if_exists: bool = False,
    skip_preview: bool = False,
    allow_unavailable_probe_ops: tuple[str, ...] = (),
) -> dict:
    # FEAT-023: the detail level is validated before any job exists, so a
    # malformed value can never reserve a model or a Toolkit channel.
    from creo_mechdog import schema as _schema
    from creo_mechdog import submission_receipts

    detail = submission_receipts.normalize_detail(response_detail)
    verify_mode = _schema.normalize_verify_mode(verify_mode)
    timeout_seconds = validate_executor_timeout(timeout_seconds)
    # BUG-234: record the caller's raw operation count before any plan expansion
    # (region / b_spline_cut / mirror_plane) so submission receipts always show
    # operations_received beside operation_count.
    operations_received = len(operations) if isinstance(operations, list) else 0
    # FEAT-069/P1: an extrude.region is resolved against the plan's own sketch
    # and replaced by a derived single-loop sketch before admission, so the
    # worker never receives an operation it cannot interpret.
    operations, region_adaptation = adapt_region_extrudes(operations)
    from creo_mechdog.contour_union import auto_union_touching_contours
    from creo_mechdog.plan_mirror import (
        adapt_bspline_cut_extrudes,
        adapt_feature_mirrors,
        adapt_mirrored_extrudes,
        adapt_start_offset_extrudes,
        adapt_surface_trim_sketch_tools,
        adapt_symmetric_draft_extrudes,
    )

    operations, _start_offset_adaptation = adapt_start_offset_extrudes(operations)
    operations, bspline_cut_adaptation = adapt_bspline_cut_extrudes(operations)
    operations, surface_trim_sketch_adaptation = adapt_surface_trim_sketch_tools(operations)
    # BUG-328 / FEAT-205 / BUG-360: expand helical_sweep ops before
    # adapt_feature_mirrors so same-plan and cross-job axis_pattern/mirror ops
    # targeting a logical helical_sweep parent label see concrete _c0.._cN ops.
    from creo_mechdog.sketch_primitives import expand_helical_sweep_ops

    prior_aliases_for_expand: dict[str, Any] | None = None
    if model_id is not None:
        try:
            _pm = model_info(model_id)
            prior_aliases_for_expand = model_registry.aliases_of(_pm)
        except Exception:  # noqa: BLE001 - defer missing/invalid model_id to normal admission
            prior_aliases_for_expand = None
    operations = expand_helical_sweep_ops(operations, prior_aliases=prior_aliases_for_expand)
    operations, mirror_adaptation = adapt_mirrored_extrudes(operations)
    operations, feature_mirror_adaptation = adapt_feature_mirrors(operations)
    if feature_mirror_adaptation:
        mirror_adaptation = list(mirror_adaptation) + list(feature_mirror_adaptation)
    operations, _symmetric_draft_adaptation = adapt_symmetric_draft_extrudes(operations)
    operations, _contour_union_adaptation = auto_union_touching_contours(operations)
    operations = validate_operations(operations)
    validate_save_position(operations)
    # FEAT-271 Task 2.1: probe-only candidates stay blocked by default. The non-MCP
    # Python kwarg above is bound exactly to new-model probe ops and injected into
    # request.json only (never operation dicts or manifest.operations).
    probe_permit_ops = probe_permit_for_operations(
        operations, allow_unavailable_probe_ops, new=(model_id is None)
    )
    if probe_permit_ops:
        require_available(operations, allow_probe_ops=frozenset(probe_permit_ops))
    else:
        require_available(operations)
    # BUG-124/C1: the documented importer creates the model itself. A plan that
    # points it at an existing model, mixes it with other operations, or runs it
    # read-only has no meaning on that API, so it is refused before a job exists.
    if any(op["op"] == "import_geometry" for op in operations):
        new_part_imports = [
            op
            for op in operations
            if op["op"] == "import_geometry" and op.get("mode", "new_part") == "new_part"
        ]
        in_part_imports = [
            op
            for op in operations
            if op["op"] == "import_geometry" and op.get("mode", "new_part") != "new_part"
        ]
        if new_part_imports:
            if model_id is not None:
                raise ValueError(
                    "import_geometry creates its own new part; submit it as the only operation of a "
                    "new plan (omit model_id) and place the result with assemble_component"
                )
            if len(operations) != 1:
                raise ValueError(
                    "import_geometry must be the only operation of its plan: the import call creates "
                    "the model, so nothing can run before it and no label exists for anything after it"
                )
            if readonly:
                raise ValueError("import_geometry creates a model and cannot run read-only")
            if model_type != "part":
                raise ValueError(
                    f"import_geometry imports into a part model, not into a {model_type}"
                )
        if in_part_imports:
            if model_id is None and any(op.get("mode") == "cut" for op in in_part_imports):
                raise ValueError(
                    "import_geometry with mode='cut' requires an existing part model_id"
                )
            if readonly:
                raise ValueError("import_geometry mutates the target part and cannot run read-only")
            if model_type != "part":
                raise ValueError(
                    f"import_geometry imports into a part model, not into a {model_type}"
                )
    drawing_import = next((op for op in operations if op["op"] == "drawing_import"), None)
    if drawing_import is not None:
        if model_id is not None or readonly or model_type != "drawing" or len(operations) != 1:
            raise ValueError("drawing_import must be the only operation of a new writable drawing")
        from creo_mechdog.open_file import _identity, select_file

        path, _, _ = select_file(drawing_import["source_path"], kinds={"drw": "drawing"})
        identity = _identity(path)
        if not identity["stable_during_hash"]:
            raise ValueError("The source drawing changed while it was read")
        drawing_import.update(source_path=identity["path"], source_sha256=identity["sha256"])
    for op in operations:
        if op["op"] == "drawing_roughness":
            relative_symbol = {
                "unspecified": "generic/standard.sym",
                "material_removal_required": "machined/standard1.sym",
                "material_removal_prohibited": "unmachined/standard2.sym",
            }[op["process"]]
            symbol = (
                Path(bridge.config()["creo_root"])
                / "Common Files/symbols/surffins"
                / relative_symbol
            )
            if not symbol.is_file():
                raise ValueError(f"The Creo surface-finish symbol is unavailable: {symbol}")
            op["symbol_file"] = str(symbol)
    panel_requests = [op for op in operations if is_panel_route(op)]
    panel_admission = None
    panel_identity = None
    if panel_requests or any(op["op"] in WORKER_CONDITIONAL_OPERATIONS for op in operations):
        identity = bridge.surface_loft_admission_identity()
        panel_identity = identity
        # BUG-120/D1: the tree gates cover the element_tree route only, so a panel
        # request never inherits the boundary-blend element-id refusal.
        require_worker_availability(operations, identity)
        require_kernel_completion(operations, identity)
        if panel_requests:
            # The panel route needs its own worker declaration and a versioned UI
            # profile admitted for this request; either one missing refuses here,
            # before a job or the Toolkit channel is touched. The admission record
            # travels with the request so the job names the profile and mode it ran.
            panel_admission = require_panel_route(identity)
            require_panel_directions(panel_requests, panel_admission)
    loft_requests = [op for op in operations if op.get("op") == "loft"]
    if panel_requests or loft_requests:
        # BUG-193: pre-check resident callback readiness before taking the Toolkit
        # channel or creating a job, so not_loaded/version_mismatch rejects cleanly
        # without queueing a doomed native job.
        cb = bridge.callback_admission_status()
        if (
            cb.get("artifact_status") not in ("not_prepared", "legacy")
            and cb.get("readiness") != "ready"
            and not cb.get("admit_to_worker")
        ):
            route_hint = callback_free_route_hint(
                has_loft=bool(loft_requests), has_panel=bool(panel_requests)
            )
            stale_hint = ""
            try:
                srv = sys.modules.get("creo_mechdog.server")
                if (
                    srv is not None
                    and hasattr(srv, "_source_fingerprints")
                    and hasattr(srv, "_LOADED_FINGERPRINTS")
                    and srv._source_fingerprints() != srv._LOADED_FINGERPRINTS
                ):
                    stale_hint = (
                        " [SERVICE_SOURCE_CHANGED_SINCE_STARTUP]: running MCP service differs "
                        "from source tree on disk; restart the MCP service and call "
                        "creo_callback_status first."
                    )
            except Exception:
                pass
            raise ValueError(
                "BLEND_CALLBACK_SETUP_REQUIRED (before-job preflight): "
                f"readiness={cb.get('readiness')!r}, reason={cb.get('reason')!r}, "
                f"next_action={cb.get('next_action') or cb.get('instruction')!r}, "
                f"registry_file={cb.get('registry_file')!r}. "
                "To enable automatic callback startup for future Creo sessions, call "
                "creo_callback_status(enable_autostart=true) and restart Creo (or Start the "
                "registered app manually in Creo Auxiliary Applications). "
                "Callback-free alternatives available immediately: "
                "(1) creo_new_loft_part for a new multi-section solid loft part (subsequent "
                "features can append directly to that part), or "
                "(2) revolve / extrude(draft_angle=...) / sweep on an existing part."
                f"{stale_hint}{route_hint}"
            )
    assertions = Assertions.model_validate(assertions or {}).model_dump(exclude_none=True)
    if loft_seed and (model_id is not None or readonly or model_type != "part"):
        raise ValueError("Native loft seed initialization is only available for a new part")
    if not isinstance(write_back_snapshot, bool):
        raise ValueError("write_back_snapshot must be a boolean")
    if write_back_snapshot and (not readonly or operations or model_id is None):
        raise ValueError(
            "write_back_snapshot is only supported for read-only refresh_model queries on an "
            "existing model"
        )

    if readonly and any(
        op["op"] not in INSPECTION_ONLY_OPERATIONS
        and not (op["op"] in ("round", "chamfer") and op.get("dry_run") is True)
        for op in operations
    ):
        raise ValueError("Read-only requests may only inspect/export")
    # BUG-121 / FEAT-142: a plan that cannot modify the model (including
    # round/chamfer dry_run previews) is admitted read-only even when the
    # caller did not say so. The baseline compare guards the writable path only, so an
    # export, tree dump, or dry_run preview must not mutate revision or roll back IDs.
    readonly_source = "request"
    if (
        not readonly
        and model_id is not None
        and operations
        and all(
            op["op"] in INSPECTION_ONLY_OPERATIONS
            or (op["op"] in ("round", "chamfer") and op.get("dry_run") is True)
            for op in operations
        )
    ):
        readonly = True
        readonly_source = "inspection_only_plan"
    # Do not spend a dense sketch preflight behind an already busy channel.
    # Release this non-blocking probe immediately. Real admission checks again.
    if (
        (bridge.toolkit_owner() or bridge.channel_claim())
        and isinstance(operations, list)
        and any(
            isinstance(op, dict)
            and op.get("op") in ("sketch", "update_sketch_geometry")
            and isinstance(op.get("entities"), list)
            and any(
                isinstance(entity, dict) and entity.get("type") == "b_spline"
                for entity in op["entities"]
            )
            for op in operations
        )
    ):
        with bridge.toolkit_lock(operation="preflight_probe", model_id=model_id):
            holder = bridge.admission_holder()
            if holder:
                raise bridge.ToolkitBusy(holder=holder)
    # BUG-398: only profile geometry is frozen here. The remaining adaptations
    # under the lock affect component bindings, appearance and hole metadata.
    from creo_mechdog import airfoil, endpoint_welding
    from creo_mechdog.static_preflight import collect_profile_issues, run_static_preflight

    operations = airfoil.prepare(operations, prior_aliases_for_expand or {})
    operations = endpoint_welding.prepare_operations(operations)
    _check_loft_sections(operations)
    _check_panel_surface_loft_sections(operations)
    _check_draft_collapse(operations)
    profile_issues = collect_profile_issues(operations)
    pre_job_id = uuid.uuid4().hex
    with bridge.toolkit_lock(operation="submit", job_id=pre_job_id, model_id=model_id):
        new = model_id is None
        if new:
            if model_type not in ("part", "sheetmetal", "assembly", "drawing"):
                raise ValueError("Unsupported model_type")
            if model_name is not None:
                model_name = bridge.normalize_model_name(model_name)
            model_id = uuid.uuid4().hex
            path = model_path(model_id)
            model = {
                "model_id": model_id,
                "model_name": model_name or f"ai_part_{model_id[:12]}",
                "revision": 0,
                "created_at": bridge.now(),
                "status": "new",
                "aliases": {},
                "model_type": model_type,
                "output_directory": str(path / "output"),
                "part_file": None,
            }
            if len(model["output_directory"]) > 220:
                raise ValueError("Project path is too long for Creo Toolkit")
        else:
            path = model_path(model_id)
            model = model_info(model_id)
            if model.get("pending_job") or model.get("recovery_pending"):
                # BUG-166 (Issue C): report the actual blocking field so callers
                # blocked by recovery_pending do not pass that id as expected_pending_job_id.
                pending_id = model.get("pending_job")
                recovery_id = model.get("recovery_pending")
                blocking_op = (
                    "recovery_pending" if recovery_id and not pending_id else "pending_job"
                )
                blocking_id = recovery_id or pending_id
                blocking_job_status = None
                blocking_runner_alive = None
                if isinstance(blocking_id, str) and bridge.JOB_ID.fullmatch(blocking_id):
                    try:
                        bjob = bridge.read_json(bridge.job_path(blocking_id) / "job.json")
                    except (OSError, ValueError):
                        bjob = None
                    if isinstance(bjob, dict):
                        blocking_job_status = bjob.get("status")
                        runner_id = bjob.get("runner_identity")
                        if isinstance(runner_id, dict):
                            blocking_runner_alive = _identity_alive(runner_id)
                        elif isinstance(bjob.get("runner_pid"), int):
                            blocking_runner_alive = bridge._pid_alive(bjob["runner_pid"])
                busy_message = (
                    f"Model has a pending recovery job (recovery_pending={recovery_id}; "
                    "pending_job=null). Inspect with creo_reconcile_model and pass "
                    "expected_pending_job_id=null when applying."
                    if blocking_op == "recovery_pending"
                    else "Model has a pending job"
                )
                if blocking_op == "pending_job" and blocking_runner_alive is False:
                    busy_message += (
                        f" (blocking_job_id={blocking_id}, status={blocking_job_status!r}, "
                        "runner_alive=false). Call creo_cancel_job(job_id=...) or "
                        "creo_reconcile_model(model_id=...) to clear the reservation."
                    )
                holder_payload = {
                    "job_id": blocking_id,
                    "model_id": model_id,
                    "operation": blocking_op,
                    "pending_job": pending_id,
                    "recovery_pending": recovery_id,
                }
                if blocking_job_status is not None:
                    holder_payload["blocking_job_status"] = blocking_job_status
                if blocking_runner_alive is not None:
                    holder_payload["blocking_runner_alive"] = blocking_runner_alive
                from creo_mechdog import flight_recorder

                flight_recorder.record_event(
                    phase="submit_channel_busy",
                    job_id=pre_job_id,
                    model_id=model_id,
                    operation=blocking_op,
                    process_state="busy",
                    note=f"blocking_job_id={blocking_id}",
                )
                raise bridge.ToolkitBusy(busy_message, holder=holder_payload)
            if model["status"] != "ready":
                raise ValueError("Model is not ready; inspect its last job before recovery")
            if expected_revision is None and not readonly:
                raise ValueError(
                    "Provide expected_revision from creo_inspect_model to prevent stale edits"
                )
            if expected_revision is not None and expected_revision != model["revision"]:
                # FEAT-005: name both sides and the model so the caller can tell
                # which version it lost without a second inspect. The request is
                # still refused before any job exists.
                raise ValueError(
                    "Stale revision: "
                    f"model_id={model_id} "
                    f"current_revision={model['revision']} "
                    f"expected_revision={expected_revision}; "
                    "no job was created"
                )
            is_clean_memory_model = (
                model.get("verify_mode") == "memory"
                and not model.get("part_file")
                and model.get("status") == "ready"
            )
            if not readonly and not is_clean_memory_model:
                from creo_mechdog.reconciliation import validate_baseline

                validate_baseline(model)
        actual_type = model.get("model_type", "part")
        assembly_ops = {
            "assemble_component",
            "component_placement",
            "component_constraints",
            "remove_component",
            "recolor_assembly",
            "check_interference",
        }
        for op in operations:
            if op["op"].startswith("drawing_") and actual_type != "drawing":
                raise ValueError("Drawing operations require an MCP drawing")
            if actual_type == "drawing" and not (
                op["op"].startswith("drawing_") or op["op"] in {"regenerate", "save", "export"}
            ):
                raise ValueError("This operation requires a solid model")
            if op["op"] == "export":
                if op["format"] == "native_bundle" and actual_type != "assembly":
                    raise ValueError("native_bundle requires an assembly")
                if actual_type == "drawing" and op["format"] not in {"pdf", "jpeg"}:
                    raise ValueError("Drawing export supports PDF and JPEG")
                if actual_type == "drawing" and "jpeg_options" in op:
                    raise ValueError("jpeg_options is available for part and assembly JPEG exports")
                if actual_type != "drawing" and op["format"] == "pdf":
                    raise ValueError("PDF export requires a drawing")
            if op["op"] in assembly_ops and actual_type != "assembly":
                raise ValueError("Assembly operations require an MCP assembly model")
            if op["op"] == "recolor_part" and actual_type not in {"part", "sheetmetal"}:
                raise ValueError("recolor_part requires an MCP part or sheetmetal model")
            if op["op"].startswith("sheetmetal_") and actual_type != "sheetmetal":
                raise ValueError("Sheetmetal operations require an MCP sheetmetal model")
            if actual_type == "assembly" and op["op"] not in assembly_ops | {
                "datum_plane",
                "datum_axis",
                "datum_csys",
                "datum_points",
                "set_parameters",
                "set_relations",
                "set_dimensions",
                "regenerate",
                "save",
                "export",
                "dump_tree",
                "mass_properties",
                "feature_tree",
                "probe_points",
                "export_ir_source",
            }:
                raise ValueError("This operation requires a part model")
        # BUG-046 / DEV-051 T04: adding solid material into a sheetmetal body is
        # refused by Creo with a bare -1, so the plan is rejected here with an
        # identifiable code and viable tool guidance instead.
        if actual_type == "sheetmetal":
            from creo_mechdog.sheetmetal import solid_add_on_sheetmetal_problem

            problem = solid_add_on_sheetmetal_problem(operations)
            if problem:
                raise ValueError(problem)
        components = {}
        for op in operations:
            if op["op"] in ("assemble_component", "drawing_model"):
                source = model_info(op["source_model_id"])
                components.update(component_graph(source, model_id))
                # BUG-156: a nested assembly is a valid component source; only a
                # drawing cannot be placed (component_graph above already
                # enforced containment cycles and readiness for its children).
                if source.get("model_type") == "drawing":
                    raise ValueError(
                        "A drawing cannot be inserted as an assembly component; "
                        "insert an owned part, sheetmetal or assembly model"
                    )
            elif op["op"] == "regenerate" and not new and actual_type == "assembly":
                # BUG-280 / FEAT-220: inspect assembly component aliases for newer source
                # revisions or same-name replacements (replace_if_exists=true) and explicit
                # component_source_overrides.
                asm_aliases = model_registry.aliases_of(model)
                rebind_by_name = bool(op.get("rebind_by_name"))
                overrides = op.get("component_source_overrides") or {}
                do_reload = bool(op.get("reload_components")) or rebind_by_name or bool(overrides)
                if do_reload:
                    op["reload_components"] = True

                # Build latest-by-(model_name_lower, model_type) index of ready non-archived models.
                latest_by_name: dict[tuple[str, str], dict] = {}
                if MODELS.exists():
                    for cand_dir in MODELS.iterdir():
                        if not cand_dir.is_dir() or not bridge.JOB_ID.fullmatch(cand_dir.name):
                            continue
                        try:
                            cand = model_registry.read_control(cand_dir)
                        except Exception:
                            continue
                        if cand.get("status") != "ready" or cand.get("archived"):
                            continue
                        cname = cand.get("model_name")
                        ctype = cand.get("model_type", "part")
                        if not isinstance(cname, str) or not cname:
                            continue
                        key = (cname.lower(), str(ctype))
                        stamp = str(cand.get("updated_at") or cand.get("created_at") or "")
                        prev = latest_by_name.get(key)
                        prev_stamp = (
                            str(prev.get("updated_at") or prev.get("created_at") or "")
                            if prev
                            else ""
                        )
                        if prev is None or stamp > prev_stamp:
                            latest_by_name[key] = cand

                stale_sources: list[dict] = []
                reload_targets: list[dict] = []
                for comp_label, entry in asm_aliases.items():
                    if not isinstance(entry, dict) or entry.get("op") != "assemble_component":
                        continue
                    src_id = entry.get("source_model_id")
                    snap_name = entry.get("snapshot_name")
                    old_rev = entry.get("source_revision")
                    if not isinstance(src_id, str) or not isinstance(snap_name, str):
                        continue
                    orig_model: dict | None = None
                    try:
                        orig_model = model_info(src_id)
                    except Exception:
                        orig_model = None

                    # Determine whether a newer same-name model exists (e.g. from replace_if_exists).
                    orig_name = (
                        orig_model.get("model_name")
                        if isinstance(orig_model, dict)
                        else entry.get("source_model_name")
                    )
                    orig_type = (
                        orig_model.get("model_type", "part")
                        if isinstance(orig_model, dict)
                        else entry.get("source_model_type", "part")
                    )
                    newer_same_name: dict | None = None
                    if isinstance(orig_name, str) and orig_name:
                        cand = latest_by_name.get((orig_name.lower(), str(orig_type)))
                        if cand and cand.get("model_id") != src_id:
                            orig_stamp = (
                                str(
                                    orig_model.get("updated_at")
                                    or orig_model.get("created_at")
                                    or ""
                                )
                                if isinstance(orig_model, dict)
                                else ""
                            )
                            cand_stamp = str(cand.get("updated_at") or cand.get("created_at") or "")
                            if not orig_stamp or cand_stamp >= orig_stamp:
                                newer_same_name = cand

                    resolved_src_id = src_id
                    if comp_label in overrides:
                        resolved_src_id = overrides[comp_label]
                    elif src_id in overrides:
                        resolved_src_id = overrides[src_id]
                    elif rebind_by_name and newer_same_name is not None:
                        resolved_src_id = str(newer_same_name["model_id"])

                    try:
                        src_model = model_info(resolved_src_id)
                    except Exception as exc:
                        if resolved_src_id != src_id:
                            raise ValueError(
                                f"Replacement source model {resolved_src_id!r} for component "
                                f"{comp_label!r} could not be loaded: {exc}"
                            ) from None
                        continue
                    if src_model.get("model_type") == "drawing":
                        raise ValueError(
                            f"Replacement source model {resolved_src_id!r} for component "
                            f"{comp_label!r} cannot be a drawing"
                        )
                    new_rev = src_model.get("revision")
                    rebound = resolved_src_id != src_id
                    if not rebound and new_rev == old_rev and newer_same_name is None:
                        continue
                    stale_entry: dict = {
                        "label": comp_label,
                        "source_model_id": src_id,
                        "snapshot_revision": old_rev,
                        "latest_source_revision": new_rev,
                    }
                    if newer_same_name is not None:
                        stale_entry["newer_same_name_model_id"] = newer_same_name.get("model_id")
                        stale_entry["newer_same_name_revision"] = newer_same_name.get("revision")
                    stale_sources.append(stale_entry)
                    if do_reload and (rebound or new_rev != old_rev):
                        components.update(component_graph(src_model, model_id))
                        reload_targets.append(
                            {
                                "label": comp_label,
                                "feature_id": entry.get("feature_id"),
                                "snapshot_name": snap_name,
                                "source_model_id": resolved_src_id,
                                "old_source_model_id": src_id,
                                "source_model_type": src_model.get(
                                    "model_type", entry.get("source_model_type", "part")
                                ),
                                "old_source_revision": old_rev,
                                "new_source_revision": new_rev,
                            }
                        )
                if do_reload:
                    op["reload_targets"] = reload_targets
                elif stale_sources:
                    op["stale_component_sources"] = stale_sources
        # DEV-047 T09: a replay plan binds the source revision/file digest it was
        # planned against. Re-read the registry and file bytes under the channel
        # lock so a source edit or external byte change is refused before a job
        # exists; the native executor re-checks the revision again before loading.
        from creo_mechdog.assembly_replay import validate_source_bindings

        validate_source_bindings(operations, models_root=MODELS)
        aliases = model_registry.aliases_of(model) if not new else {}
        from creo_mechdog import geometry_selectors as _geometry_selectors
        from creo_mechdog.surface_targets import resolve_surface_targets

        face_audit = resolve_surface_targets(operations, None if new else model, aliases)
        semantic_edge_selector_resolutions: list[dict[str, Any]] = []
        if _geometry_selectors.has_semantic_edge_selectors(operations):
            if new:
                raise _geometry_selectors.SemanticEdgeSelectorError(
                    "MISSING_SNAPSHOT_DATA",
                    "Semantic edge selectors require an existing model_id with a verified "
                    "inspection snapshot; create base geometry first, then reference its edges",
                )
            from creo_mechdog import inspection_refs as _inspection_refs

            saved_inspection = _inspection_refs.full_inspection(model)
            if not isinstance(saved_inspection, dict) or not saved_inspection:
                raise _geometry_selectors.SemanticEdgeSelectorError(
                    "MISSING_SNAPSHOT_DATA",
                    f"Model {model_id} has no verified inspection snapshot for semantic edge "
                    "selector resolution; run creo_inspect_model first",
                )
            resolution_snapshot: dict[str, Any] = {
                **saved_inspection,
                "model_id": model_id,
                "revision": model["revision"],
                "aliases": aliases,
            }
            if isinstance(model.get("quilt_aliases"), dict):
                resolution_snapshot["quilt_aliases"] = model["quilt_aliases"]
            operations, semantic_edge_selector_resolutions = (
                _geometry_selectors.prepare_operations_semantic_edge_selectors(
                    operations,
                    resolution_snapshot,
                    expected_revision=(
                        expected_revision if expected_revision is not None else model["revision"]
                    ),
                    expected_model_id=model_id,
                )
            )
        if any(op["op"] == "update_airfoil" for op in operations) and aliases != (
            prior_aliases_for_expand or {}
        ):
            raise ValueError("Model aliases changed during airfoil preflight; inspect the model")
        # FEAT-122: an archived model is retired from new selection but keeps
        # resolving for the occurrences already bound in this assembly. A label
        # that already names the same source is a reload, not a new choice.
        for op in operations:
            if op["op"] != "assemble_component":
                continue
            source = model_info(op["source_model_id"])
            problem = model_archive.archived_component_problem(op, source, aliases)
            if problem:
                raise ValueError(problem)
        # Deleted labels are tombstones: they can never name a new feature
        # (FEAT-027), so they are reserved exactly like existing aliases.
        feature_state.reject_tombstoned_labels(model if not new else None, operations)
        reserved = set(aliases) | (feature_state.tombstone_labels(model) if not new else set())
        # FEAT-058 review: an operation may create more than its own label (the
        # planar wall also creates its driving sketch `<label>_sk`). Every name a
        # plan introduces is protected, against the model and against the plan
        # itself.
        from creo_mechdog import native_planar_wall

        names = native_planar_wall.declared_names(operations)
        internal = [
            name
            for operation in operations
            for name in native_planar_wall.internal_labels(operation)
        ]
        # DEV-089 T3: the composed base flange creates its wall, that wall's
        # sketch and a flange label, so all three names are protected the same way.
        from creo_mechdog import sheetmetal as sheetmetal_contract

        names.extend(sheetmetal_contract.declared_base_flange_names(operations))
        duplicate = reserved.intersection(names)
        if duplicate:
            raise ValueError(f"Feature labels already exist: {sorted(duplicate)}")
        feature_state.reject_tombstoned_labels(
            model if not new else None,
            [{"op": "internal", "label": name} for name in internal],
        )
        conflict = native_planar_wall.name_conflict(names, set())
        if conflict:
            raise ValueError(
                "This plan declares the same feature name more than once: "
                f"{conflict}; a planar wall also creates its driving sketch <label>_sk"
            )
        # Part feature lifecycle admission: resolve explicit targets against
        # the saved inspection, refuse system objects/members, and require every
        # affected dependency to be listed (native re-checks before executing).
        feature_state.validate_plan(model if not new else None, operations)
        # FEAT-058: the native unattached planar wall is the *first* sheetmetal
        # wall and only regenerates in an empty sheetmetal part; its resize must
        # not rebuild features that depend on the wall, and a plan may create a
        # wall and resize it in the same breath. All of it is refused here,
        # before a job exists (the native executor re-checks subtype, emptiness,
        # names and children before it writes anything).
        features = None
        if not new and any(
            operation.get("op") == native_planar_wall.PLANAR_WALL_RESIZE_OP
            for operation in operations
        ):
            # A recorded child means a downstream feature depends on the wall.
            # The saved inspection is only read for a resize plan; an unreadable
            # reference leaves the native ProFeatureChildrenGet check authoritative.
            from creo_mechdog import inspection_refs

            try:
                saved = inspection_refs.full_inspection(model)
            except (ValueError, OSError):
                saved = None
            if isinstance(saved, dict) and isinstance(saved.get("features"), list):
                features = saved["features"]
        native_planar_wall.validate_plan(model if not new else None, operations, aliases, features)
        # BUG-169: reject linear_pattern leaders pointing at known sketch/datum
        # aliases before creating a job (native also checks ProFeatureTypeGet).
        validate_linear_pattern_leaders(operations, aliases)
        # DEV-089 T3: the composed base flange hosts the same first planar wall,
        # so it needs the same "empty sheetmetal model" admission up front.
        sheetmetal_contract.validate_base_flange_plan(
            model if not new else None, operations, aliases
        )
        # FEAT-052: recolor_assembly admission and payload resolution share one
        # path for the standalone tool and execute_plan (the verified
        # checkpoint, appearance baseline, family grouping and complete
        # palette are checked here, before a job exists).
        from creo_mechdog import appearance

        operations = appearance.prepare_recolor_operations(model if not new else None, operations)
        # BUG-233: fail fast when revolve omits an explicit axis and its sketch
        # has no construction centerline (instead of opaque native -1).
        _check_revolve_axis_missing(operations, aliases)
        _check_revolve_axis_collinear_split(operations, aliases)
        # FEAT-035: native receives the frozen hole-table row (fastener id, tap
        # drill, nominal, limit) instead of deriving any of it itself.
        from creo_mechdog import hole_standards, quilt_aliases

        operations = hole_standards.prepare(operations)
        # FEAT-271 Task 4.1: validate as_quilt declarations and resolve
        # cross-job/same-plan quilt_alias references Fail-Closed before preflight
        # and native dispatch.
        operations, quilt_alias_plan = quilt_aliases.prepare_plan(
            model if not new else None, operations
        )
        # Initialize from a solid template. Native first-wall conversion creates
        # the sheetmetal body; the stock empty SMT body breaks attached walls.
        templates = {
            "part": "mmns_part_solid_abs.prt",
            "sheetmetal": "mmns_part_solid_abs.prt",
            "assembly": "mmns_asm_design_abs.asm",
            "drawing": "a4_drawing.drw",
        }
        # FEAT-058 probe only: a native unattached planar wall needs a real
        # sheetmetal part, and only the sheetmetal template produces one (a part
        # cannot be switched to the sheetmetal subtype). Accepted flows keep the
        # solid template, so the default path is unchanged.
        if template_name is not None:
            if not new or actual_type not in ("part", "sheetmetal"):
                raise ValueError("template_name is only available for a new part/sheetmetal model")
            if Path(template_name).name != template_name:
                raise ValueError("template_name must be a bare file name in the Creo templates")
        selected = template_name or templates[actual_type]
        template = Path(bridge.config()["creo_root"]) / "Common Files/templates" / selected
        if not template.is_file():
            raise ValueError(f"Missing local model template: {selected}")
        # Resolve references against current aliases and check the final payload.
        preflight = run_static_preflight(
            operations,
            known_labels=set(aliases),
            check_unresolved=bool(new and template_name is None),
            include_warnings=False,
            include_profile=False,
        )
        preflight.errors.extend(profile_issues)
        preflight.raise_if_blocking()
        # BUG-100: acceptance releases the submit lock before the spawned
        # runner acquires the channel; an accepted-but-unfinished job must
        # reject here instead of letting this one queue behind it. Everything
        # above is validation without side effects, so no partial state exists.
        holder = bridge.admission_holder()
        if holder:
            from creo_mechdog import flight_recorder

            flight_recorder.record_event(
                phase="submit_channel_busy",
                job_id=pre_job_id,
                model_id=model_id,
                operation="admission_holder",
                process_state="busy",
                note=f"blocking_job_id={holder.get('job_id')}",
            )
            raise bridge.ToolkitBusy(holder=holder)
        # BUG-407 (R-T04): reject STL export for confirmed pure-surface models
        # using the active revision's verified inspection summary before creating
        # a job or touching any file. Missing/stale/memory inspections proceed to
        # the native executor, which re-verifies the live revision before writing.
        if (
            not new
            and actual_type in ("part", "sheetmetal")
            and model.get("status") == "ready"
            and model.get("verify_mode") != "memory"
            and any(op["op"] == "export" and op.get("format") == "stl" for op in operations)
        ):
            from creo_mechdog.results.model_summary import summary_of_model

            _summary = summary_of_model(model)
            _bc = _summary.get("body_counts") if isinstance(_summary, dict) else None
            if (
                isinstance(_summary, dict)
                and _summary.get("inspection_available") is True
                and _summary.get("has_solid") is False
                and isinstance(_bc, dict)
                and _bc.get("with_material") == 0
            ):
                raise ValueError(
                    "STL_REQUIRES_ACTIVE_SOLID: model has no active material-bearing solid body "
                    f"(model_id={model_id}, revision={model.get('revision')}, "
                    f"with_material=0, quilts={(_summary.get('counts') or {}).get('quilts')}). "
                    "Export format='step' (or 'iges') for pure surface/quilt models, or "
                    "solidify/thicken the closed quilt into a solid before exporting STL. "
                    "No job was created and no STL file was written."
                )
        # BUG-404 (R-T01): check for confirmed blocking Creo UI dialogs only
        # after confirming the single Toolkit channel is free, and strictly
        # before creating any job directory, touching model.json or spawning a
        # worker. Probe failures (blocking=None) never falsely block offline or
        # unreadable-desktop runs; only blocking=True rejects.
        from creo_mechdog import creo_startup as _creo_startup

        _dialogs = _creo_startup.check_blocking_dialogs()
        if _dialogs.get("blocking") is True:
            raise _creo_startup.BlockingDialogError(_dialogs)
        udf_files = {}
        for index, op in enumerate(operations):
            if op["op"] in ("udf_inspect", "udf_create"):
                source = Path(op["file_path"]).expanduser()
                if (
                    not source.is_absolute()
                    or not source.is_file()
                    or not re.search(r"\.gph(?:\.\d+)?$", source.name, re.I)
                ):
                    raise ValueError(
                        "UDF file_path must be an absolute path to an existing .gph or .gph.N file"
                    )
                udf_files[index] = source.resolve()
        if loft_seed:
            source = Path(loft_seed["source_file"])
            try:
                seed_payload = source.read_bytes()
            except OSError as exc:
                raise ValueError(
                    "Seed could not be read after preflight. No job was created."
                ) from exc
            digest = hashlib.sha256(seed_payload).hexdigest()
            if loft_seed.get("snapshot_sha256") not in (None, digest):
                raise ValueError("Seed bytes changed after preflight. No job was created.")
        if new:
            (path / "output").mkdir(parents=True)
        job_id = pre_job_id
        directory = bridge.job_path(job_id)
        directory.mkdir(parents=True)
        (directory / "output").mkdir()
        if loft_seed:
            inputs = directory / "input" / "loft_seed"
            inputs.mkdir(parents=True)
            template = inputs / source.name.lower()
            template.write_bytes(seed_payload)
            # The seed identity travels with the request so a native load failure
            # can name the seed and its bytes (FEAT-030/BUG-034).
            entry = None
            try:
                from creo_mechdog import seeds

                entry = seeds.manifest_entry_by_digest(digest)
            except (OSError, ValueError):
                entry = None
            loft_seed = {
                **loft_seed,
                "snapshot_sha256": digest,
                "seed_name": entry["name"] if entry else loft_seed.get("seed_name"),
                "seed_manifest_sha256": (
                    entry["sha256"] if entry else loft_seed.get("seed_manifest_sha256")
                ),
                "seed_source": str(source),
            }
        for index, source in udf_files.items():
            inputs = directory / "input" / str(index)
            inputs.mkdir(parents=True)
            snapshot = inputs / "library.gph"
            shutil.copyfile(source, snapshot)
            operations[index]["file_path"] = str(snapshot)
        model["pending_job"] = job_id
        # FEAT-033: freeze the effective budget on the request so the runner and
        # the outer watchdog cannot disagree about how long the job may live.
        server_budget = int(bridge.config().get("generic_timeout_seconds", 600))
        effective_timeout = timeout_seconds if timeout_seconds is not None else server_budget
        timeout_source = "job" if timeout_seconds is not None else "server"
        # Splitting at reservation time also lazily migrates a legacy inline
        # record, so request.json never carries an unbounded payload (BUG-077).
        model_registry.write_model(path, model)
        request = {
            "new": new,
            "model": _request_view(model),
            "operations": operations,
            "readonly": readonly,
            "readonly_source": readonly_source,
            "verify_mode": verify_mode,
            "replace_if_exists": bool(replace_if_exists),
            "skip_preview": bool(skip_preview),
            "write_back_snapshot": write_back_snapshot,
            "components": {sid: _request_view(source) for sid, source in components.items()},
            "template_file": str(template),
            "assertions": assertions or {},
            "timeout_seconds": effective_timeout,
            "timeout_source": timeout_source,
        }
        if probe_permit_ops:
            request["native_probe_permit_ops"] = probe_permit_ops
        if loft_seed:
            request["loft_seed"] = loft_seed
        if region_adaptation:
            request["region_adaptation"] = region_adaptation
        if bspline_cut_adaptation:
            request["b_spline_cut_adaptation"] = bspline_cut_adaptation
        if surface_trim_sketch_adaptation:
            request["surface_trim_sketch_adaptation"] = surface_trim_sketch_adaptation
        if mirror_adaptation:
            request["mirror_adaptation"] = mirror_adaptation
        if _symmetric_draft_adaptation:
            request["expansion_map"] = _symmetric_draft_adaptation
        if quilt_alias_plan:
            request["quilt_alias_plan"] = quilt_alias_plan
        if face_audit:
            request["surface_selector_resolutions"] = face_audit
        if semantic_edge_selector_resolutions:
            request["semantic_edge_selector_resolutions"] = semantic_edge_selector_resolutions
        if panel_admission:
            # BUG-120/D1: which frozen profile and which mode (certified or
            # candidate) this job was admitted with. The native side ignores it; it
            # is the job's own record so a receipt never reads as released support
            # when the run was a candidate.
            request["panel_admission"] = panel_admission
        manifest = {
            "job_id": job_id,
            "kind": "generic",
            "model_id": model_id,
            "status": "queued",
            "worker_started": False,
            "readonly": readonly,
            "readonly_source": readonly_source,
            "verify_mode": verify_mode,
            "replace_if_exists": bool(replace_if_exists),
            "skip_preview": bool(skip_preview),
            "write_back_snapshot": write_back_snapshot,
            "created_at": bridge.now(),
            # R04/0.14.0: the accepted plan is echoed after validate_operations
            # (defaults applied, extrude omissions marked in defaulted_fields).
            # Label it so a receipt reader never mistakes it for the raw request.
            "operations": operations,
            "operations_received": operations_received,
            "operations_accepted": len(operations),
            "operations_view": "normalized",
            "job_directory": str(directory),
            "output_directory": str(directory / "output"),
            # FEAT-033: the accepted receipt states the budget that will be
            # enforced and where it came from, so a long model can be planned
            # against a real number instead of a guess.
            "timeout_seconds": effective_timeout,
            "timeout_source": timeout_source,
            # BUG-158: the stall watchdog is a separate budget. Report it next to
            # the job budget so a caller can tell whether timeout_seconds also
            # moved the stall window (it never does).
            "stall_watchdog_seconds": stall_watchdog_seconds(),
            "stall_watchdog_source": "config:generic_stall_seconds",
            "watch_files": ["worker.log", "native.log"],
            "message": (
                "Poll creo_get_job with this job_id; do not resubmit the operation. This "
                "receipt is the queue state: its revision is the value at submission (0 for "
                "a newly created model), so read the terminal revision from the job"
            ),
        }
        if loft_seed:
            manifest["construction"] = "native_multisection_blend_seed_rebinding"
        if region_adaptation:
            manifest["region_adaptation"] = region_adaptation
        if bspline_cut_adaptation:
            manifest["b_spline_cut_adaptation"] = bspline_cut_adaptation
        if surface_trim_sketch_adaptation:
            manifest["surface_trim_sketch_adaptation"] = surface_trim_sketch_adaptation
        if mirror_adaptation:
            manifest["mirror_adaptation"] = mirror_adaptation
        if _symmetric_draft_adaptation:
            manifest["expansion_map"] = _symmetric_draft_adaptation
        if quilt_alias_plan:
            manifest["quilt_alias_plan"] = quilt_alias_plan
        if face_audit:
            manifest["surface_selector_resolutions"] = face_audit
        if semantic_edge_selector_resolutions:
            manifest["semantic_edge_selector_resolutions"] = semantic_edge_selector_resolutions
        plan_warnings: list[dict] = []
        for op_entry in operations:
            if isinstance(op_entry, dict) and isinstance(op_entry.get("sketch_warnings"), list):
                plan_warnings.extend(op_entry["sketch_warnings"])
        if plan_warnings:
            manifest["warnings"] = plan_warnings
        if panel_admission:
            # BUG-120/D4.4: the session guard is written before the worker that may
            # open UI exists. The nonce is generated here, stored in the request and
            # bound to the guard, so a later marker can prove which run wrote it.
            request["panel_nonce"] = uuid.uuid4().hex
            # BUG-120/D3: the panel route's native half reads one block per operation:
            # the run identity the payload binds its tickets to, plus the recorded
            # dialog macro a certified profile supplies. With no profile macro the
            # worker refuses (PANEL_OPEN_MACRO_MISSING) instead of guessing a command
            # sequence, so an uncertified release cannot silently drive the dialog.
            for operation in operations:
                if (
                    operation.get("op") != "surface_loft"
                    or operation.get("creation_route") != "resident_panel"
                ):
                    continue
                operation["panel"] = {
                    "job_id": job_id,
                    "request_id": str(request.get("request_id") or job_id),
                    "nonce": request["panel_nonce"],
                    # BUG-134: the native guard compares the live model with this
                    # name; without it the same name check never ran, so a panel
                    # could select curves in whatever model happened to be live.
                    "model_name": str(model.get("model_name") or ""),
                    "profile_id": str(panel_admission.get("profile_id") or ""),
                    "open_macro": str(panel_admission.get("open_macro") or ""),
                    "second_direction_macro": str(
                        panel_admission.get("second_direction_macro") or ""
                    ),
                    "select_command": str(panel_admission.get("select_command") or ""),
                    "done_macro": str(panel_admission.get("done_macro") or ""),
                    "done_command": str(panel_admission.get("done_command") or ""),
                }
                if operation.get("control_points") is not None:
                    operation["panel"]["control_points"] = operation.pop("control_points")
            try:
                guard = panel_session_guard.reserve(
                    job_id,
                    nonce=request["panel_nonce"],
                    profile_id=str(panel_admission.get("profile_id") or ""),
                    mode=str(panel_admission.get("mode") or ""),
                    model_id=model_id,
                    executor_identity=(
                        {
                            "worker_sha256": panel_identity.get("worker_sha256"),
                            "source_digest": panel_identity.get("source_digest"),
                        }
                        if isinstance(panel_identity, dict)
                        else None
                    ),
                    root=bridge.ROOT,
                )
            except panel_session_guard.PanelSessionLocked:
                bridge.write_json(directory / "request.json", request)
                model.update(status="failed" if new else "ready", pending_job=None)
                model_registry.write_model(path, model)
                manifest.update(
                    status="failed",
                    message="A resident panel still owns the Creo session; no native job was started",
                    finished_at=bridge.now(),
                )
                bridge.write_json(directory / "job.json", manifest)
                raise
            request["panel_guard"] = {
                "job_id": guard["job_id"],
                "nonce": guard["nonce"],
                "created_at": guard["created_at"],
            }
        bridge.write_json(directory / "request.json", request)
        bridge.write_json(directory / "job.json", manifest)
        try:
            with (directory / "runner.log").open("ab") as log:
                proc, detached_from_job = bridge.spawn_detached_runner(
                    [sys.executable, str(bridge.ROOT / "bridge.py"), "run-job", job_id],
                    cwd=bridge.ROOT,
                    log_file=log,
                    popen=subprocess.Popen,
                )
        except Exception as exc:
            if panel_admission:
                # The runner never started, so no dialog could have opened. That is
                # positive local evidence, not an inference from a dead pid.
                try:
                    panel_session_guard.retire(
                        job_id,
                        reason="runner did not start",
                        evidence={"no_ui_started_confirmed": True, "source": "runner_spawn_failed"},
                        root=bridge.ROOT,
                    )
                except (ValueError, OSError, panel_session_guard.PanelSessionLocked):
                    pass
            model.update(status="failed" if new else "ready", pending_job=None)
            model_registry.write_model(path, model)
            manifest.update(status="failed", message=str(exc), finished_at=bridge.now())
            bridge.write_json(directory / "job.json", manifest)
            from creo_mechdog import flight_recorder

            flight_recorder.record_event(
                phase="submit_spawn_failed",
                job_id=job_id,
                model_id=model_id,
                operation="execute_plan",
                process_state="spawn_failed",
                note=f"{type(exc).__name__}: {exc}",
            )
            flight_recorder.dump_job_timeline(
                directory,
                job_id=job_id,
                model_id=model_id,
                status="failed",
                reason="runner_spawn_failed",
            )
            raise
        # Still inside the submit lock: the reservation is visible to the next
        # admission before this call returns (BUG-100).
        manifest["runner_detached_from_job"] = detached_from_job
        if proc is not None and isinstance(getattr(proc, "pid", None), int):
            manifest["runner_pid"] = proc.pid
        if not detached_from_job:
            manifest["runner_lifecycle_note"] = (
                "Host Job Object denied CREATE_BREAKAWAY_FROM_JOB; this job's runner "
                "depends on the MCP server/client staying alive until completion."
            )
            manifest["message"] = (
                f"{manifest['message'].rstrip('.')}. Keep this MCP session connected until the job "
                "reaches a terminal status because the host Job Object prevents runner detachment."
            )
        bridge.write_json(directory / "job.json", manifest)
        bridge.write_channel_claim(
            job_id,
            model_id=model_id,
            operation="execute_plan",
            runner_pid=getattr(proc, "pid", None),
        )
        from creo_mechdog import flight_recorder

        flight_recorder.record_event(
            phase="submit_accepted",
            job_id=job_id,
            model_id=model_id,
            operation="execute_plan",
            process_state="queued",
        )
        # FEAT-023: job.json above keeps the normalized operations; only the
        # returned receipt depends on response_detail.
        accepted = {**manifest, "model_name": model["model_name"], "revision": model["revision"]}
        return submission_receipts.project_receipt(accepted, detail)


def _match_surface_selector_offline(
    selector: dict[str, Any], surfaces: list[dict[str, Any]]
) -> dict[str, Any]:
    """Offline mirror of native match_geometry_surface_selector for dry_run pre-checking."""
    tol = float(selector.get("tolerance_mm", 0.01))
    axis_tol = float(selector.get("axis_tolerance_deg", 0.5))
    cos_limit = math.cos(math.radians(axis_tol))
    req_axis = selector.get("axis")
    req_axis_u: tuple[float, float, float] | None = None
    if isinstance(req_axis, (list, tuple)) and len(req_axis) == 3:
        n = math.sqrt(sum(float(c) ** 2 for c in req_axis))
        if n > 0:
            req_axis_u = (float(req_axis[0]) / n, float(req_axis[1]) / n, float(req_axis[2]) / n)

    req_radius = selector.get("radius_mm")
    req_center = selector.get("center_mm")
    req_points = selector.get("points_mm")
    coaxial_any = selector.get("coaxial") == "any"

    matches: list[int] = []
    match_types: list[str] = []
    bbox_rejected: list[dict[str, Any]] = []

    for srf in surfaces:
        if not isinstance(srf, dict):
            continue
        raw_type = srf.get("type")
        is_plane = raw_type in ("plane", 34)
        is_cyl = raw_type in ("cylinder", 35)
        if not (is_plane or is_cyl):
            continue
        s_axis_raw = srf.get("normal") if is_plane else srf.get("axis")
        s_axis_u: tuple[float, float, float] | None = None
        if isinstance(s_axis_raw, (list, tuple)) and len(s_axis_raw) == 3:
            sn = math.sqrt(sum(float(c) ** 2 for c in s_axis_raw))
            if sn > 0:
                s_axis_u = (
                    float(s_axis_raw[0]) / sn,
                    float(s_axis_raw[1]) / sn,
                    float(s_axis_raw[2]) / sn,
                )
        if req_axis_u is not None:
            if s_axis_u is None:
                continue
            dot_v = sum(a * b for a, b in zip(s_axis_u, req_axis_u, strict=True))
            if abs(dot_v) < cos_limit:
                continue
        if (req_radius is not None or req_center is not None) and not is_cyl:
            continue
        if req_radius is not None:
            sr = srf.get("radius_mm", srf.get("radius"))
            if sr is None or abs(float(sr) - float(req_radius)) > tol:
                continue
        origin_raw = srf.get("origin_mm", srf.get("origin"))
        origin = (
            (float(origin_raw[0]), float(origin_raw[1]), float(origin_raw[2]))
            if isinstance(origin_raw, (list, tuple)) and len(origin_raw) == 3
            else (0.0, 0.0, 0.0)
        )
        if req_center is not None:
            if s_axis_u is None:
                continue
            d = (
                float(req_center[0]) - origin[0],
                float(req_center[1]) - origin[1],
                float(req_center[2]) - origin[2],
            )
            proj = sum(d[i] * s_axis_u[i] for i in range(3))
            perp = math.sqrt(sum((d[i] - proj * s_axis_u[i]) ** 2 for i in range(3)))
            if perp > tol:
                continue
        if isinstance(req_points, list) and req_points:
            all_on = True
            all_in_bbox = True
            max_off = 0.0
            max_ovf = 0.0
            bbox_raw = srf.get("bbox_mm", srf.get("bbox"))
            has_bbox = (
                isinstance(bbox_raw, (list, tuple))
                and len(bbox_raw) == 2
                and len(bbox_raw[0]) == 3
                and len(bbox_raw[1]) == 3
            )
            for pt in req_points:
                p = (float(pt[0]), float(pt[1]), float(pt[2]))
                if is_plane and s_axis_u is not None:
                    off = abs(sum((p[i] - origin[i]) * s_axis_u[i] for i in range(3)))
                elif is_cyl and s_axis_u is not None:
                    sr = srf.get("radius_mm", srf.get("radius"))
                    if sr is None:
                        all_on = False
                        break
                    d = (p[0] - origin[0], p[1] - origin[1], p[2] - origin[2])
                    proj = sum(d[i] * s_axis_u[i] for i in range(3))
                    perp = math.sqrt(sum((d[i] - proj * s_axis_u[i]) ** 2 for i in range(3)))
                    off = abs(perp - float(sr))
                else:
                    all_on = False
                    break
                if off > tol:
                    all_on = False
                    break
                max_off = max(max_off, off)
                if has_bbox:
                    low = [float(c) for c in bbox_raw[0]]
                    high = [float(c) for c in bbox_raw[1]]
                    for i in range(3):
                        if p[i] < low[i] - tol:
                            all_in_bbox = False
                            max_ovf = max(max_ovf, low[i] - p[i])
                        elif p[i] > high[i] + tol:
                            all_in_bbox = False
                            max_ovf = max(max_ovf, p[i] - high[i])
            if not all_on:
                continue
            if not all_in_bbox:
                bbox_rejected.append(
                    {
                        "id": srf.get("id"),
                        "type": "plane" if is_plane else "cylinder",
                        "on_surface_error_mm": round(max_off, 6),
                        "bbox_overflow_mm": round(max_ovf, 6),
                        "bbox_mm": bbox_raw,
                    }
                )
                continue
        matches.append(int(srf["id"]))
        match_types.append("plane" if is_plane else "cylinder")

    if len(matches) == 1:
        return {"matched": True, "matched_id": matches[0]}
    if len(matches) > 1 and coaxial_any and all(t == "cylinder" for t in match_types):
        return {"matched": True, "matched_id": min(matches), "coaxial_any": True}
    bbox_rejected.sort(key=lambda item: (item["bbox_overflow_mm"], item.get("id") or 0))
    return {
        "matched": False,
        "matched_ids": matches,
        "bbox_rejected_surfaces": bbox_rejected[:5],
    }


def _cached_model_surfaces(model_id: str | None) -> list[dict[str, Any]] | None:
    if not model_id:
        return None
    try:
        info = model_info(model_id)
    except Exception:  # noqa: BLE001
        return None
    insp = info.get("last_live_inspection")
    if isinstance(insp, dict) and isinstance(insp.get("surfaces"), list) and insp["surfaces"]:
        return insp["surfaces"]
    return None


def _static_check_plan_selectors(
    operations: list[dict[str, Any]],
    *,
    model_id: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Check surface geometry_selectors against cached model inspections when available."""
    issues: list[dict[str, Any]] = []
    skipped = 0
    comp_to_model: dict[str, str] = {}
    surface_cache: dict[str, list[dict[str, Any]] | None] = {}

    def _surfaces_for(mid: str | None) -> list[dict[str, Any]] | None:
        if not mid:
            return None
        if mid not in surface_cache:
            surface_cache[mid] = _cached_model_surfaces(mid)
        return surface_cache[mid]

    for op_idx, op in enumerate(operations):
        if not isinstance(op, dict):
            continue
        if op.get("op") == "assemble_component":
            lbl = op.get("label")
            src = op.get("source_model_id")
            if isinstance(lbl, str) and isinstance(src, str):
                comp_to_model[lbl] = src
            constraints = op.get("constraints")
            if not isinstance(constraints, list):
                continue
            for c_idx, constr in enumerate(constraints):
                if not isinstance(constr, dict):
                    continue
                pairs = (
                    ("component_reference", src if isinstance(src, str) else None),
                    (
                        "assembly_reference",
                        comp_to_model.get(constr.get("assembly_component", ""))
                        if isinstance(constr.get("assembly_component"), str)
                        else None,
                    ),
                )
                for ref_key, target_mid in pairs:
                    ref = constr.get(ref_key)
                    if not (
                        isinstance(ref, dict)
                        and ref.get("kind") == "geometry_selector"
                        and ref.get("target") == "surface"
                        and ref.get("coordinate_space", "model") == "model"
                    ):
                        continue
                    surfaces = _surfaces_for(target_mid)
                    if surfaces is None:
                        skipped += 1
                        continue
                    outcome = _match_surface_selector_offline(ref, surfaces)
                    if not outcome["matched"]:
                        msg = (
                            f"operations[{op_idx}].constraints[{c_idx}].{ref_key}: "
                            "offline surface geometry_selector matched no face"
                        )
                        if outcome.get("bbox_rejected_surfaces"):
                            top = outcome["bbox_rejected_surfaces"][0]
                            msg += (
                                f"; closest on-surface face rejected by face bbox: "
                                f"{{kind:'surface',id:{top['id']}}} ({top['type']}, "
                                f"bbox_overflow_mm={top['bbox_overflow_mm']})"
                            )
                        issues.append(
                            {
                                "operation_index": op_idx,
                                "constraint_index": c_idx,
                                "field": ref_key,
                                "target_model_id": target_mid,
                                "message": msg,
                                "diagnostic": outcome,
                            }
                        )
        elif model_id is not None:
            surfaces = _surfaces_for(model_id)
            for key, val in op.items():
                if not (
                    isinstance(val, dict)
                    and val.get("kind") == "geometry_selector"
                    and val.get("target") == "surface"
                ):
                    continue
                if surfaces is None:
                    skipped += 1
                    continue
                outcome = _match_surface_selector_offline(val, surfaces)
                if not outcome["matched"]:
                    msg = (
                        f"operations[{op_idx}].{key}: offline surface geometry_selector "
                        "matched no face"
                    )
                    if outcome.get("bbox_rejected_surfaces"):
                        top = outcome["bbox_rejected_surfaces"][0]
                        msg += (
                            f"; closest on-surface face rejected by face bbox: "
                            f"{{kind:'surface',id:{top['id']}}} ({top['type']}, "
                            f"bbox_overflow_mm={top['bbox_overflow_mm']})"
                        )
                    issues.append(
                        {
                            "operation_index": op_idx,
                            "field": key,
                            "target_model_id": model_id,
                            "message": msg,
                            "diagnostic": outcome,
                        }
                    )
    return issues, skipped


def dry_run_plan(
    operations: list[dict],
    model_id: str | None = None,
    model_name: str | None = None,
    expected_revision: int | None = None,
    assertions: dict | None = None,
    model_type: str = "part",
    timeout_seconds: int | None = None,
    verify_mode: str = "final_reload",
) -> dict[str, Any]:
    """Offline validation and static preflight for ``creo_execute_plan(dry_run=True)``.

    Never touches the Creo Toolkit channel, never reserves a model, and never
    creates a job directory. Returns a structured receipt with ``native_called=False``.
    """
    from creo_mechdog import airfoil, endpoint_welding
    from creo_mechdog import schema as _schema
    from creo_mechdog.contour_union import auto_union_touching_contours
    from creo_mechdog.plan_mirror import (
        adapt_bspline_cut_extrudes,
        adapt_feature_mirrors,
        adapt_mirrored_extrudes,
        adapt_start_offset_extrudes,
        adapt_surface_trim_sketch_tools,
        adapt_symmetric_draft_extrudes,
    )
    from creo_mechdog.static_preflight import collect_profile_issues, run_static_preflight

    operations_received = len(operations) if isinstance(operations, list) else 0
    errors: list[str] = []
    warnings: list[dict[str, Any]] = []
    selector_issues: list[dict[str, Any]] = []
    selector_checks_skipped = 0
    expanded_count = operations_received
    preflight_report: dict[str, Any] = {"errors": [], "warnings": []}

    try:
        verify_mode = _schema.normalize_verify_mode(verify_mode)
        validate_executor_timeout(timeout_seconds)
        if model_id is None and model_name is not None:
            model_name = _schema.validate_model_name(model_name)
        if model_id is not None and expected_revision is None:
            raise ValueError("Existing models require expected_revision")
        ops, _ = adapt_region_extrudes(operations)
        ops, _ = adapt_start_offset_extrudes(ops)
        ops, _ = adapt_bspline_cut_extrudes(ops)
        ops, _ = adapt_surface_trim_sketch_tools(ops)
        from creo_mechdog.sketch_primitives import expand_helical_sweep_ops

        prior_aliases: dict[str, Any] = {}
        if model_id is not None:
            try:
                _pm = model_info(model_id)
                prior_aliases = model_registry.aliases_of(_pm)
            except Exception:  # noqa: BLE001
                prior_aliases = {}
        ops = expand_helical_sweep_ops(ops, prior_aliases=prior_aliases or None)
        ops, _ = adapt_mirrored_extrudes(ops)
        ops, _ = adapt_feature_mirrors(ops)
        ops, _ = adapt_symmetric_draft_extrudes(ops)
        ops, _ = auto_union_touching_contours(ops)
        ops = validate_operations(ops)
        validate_save_position(ops)
        require_available(ops)
        ops = airfoil.prepare(ops, prior_aliases)
        ops = endpoint_welding.prepare_operations(ops)
        _check_loft_sections(ops)
        _check_panel_surface_loft_sections(ops)
        expanded_count = len(ops)
        profile_issues = collect_profile_issues(ops)
        pf = run_static_preflight(
            ops,
            known_labels=set(prior_aliases),
            check_unresolved=(model_id is None),
            include_warnings=True,
            include_profile=False,
        )
        pf.errors.extend(profile_issues)
        preflight_report = {
            "errors": [str(e) for e in pf.errors],
            "warnings": [str(w) for w in pf.warnings],
        }
        errors.extend(preflight_report["errors"])
        for w in pf.warnings:
            warnings.append({"source": "static_preflight", "message": str(w)})
        for idx, op in enumerate(ops):
            for sw in op.get("sketch_warnings") or []:
                warnings.append({"source": "sketch", "operation_index": idx, **sw})
        selector_issues, selector_checks_skipped = _static_check_plan_selectors(
            ops, model_id=model_id
        )
        for item in selector_issues:
            errors.append(item["message"])
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))

    valid = len(errors) == 0
    return {
        "dry_run": True,
        "native_called": False,
        "status": "dry_run_ok" if valid else "dry_run_failed",
        "valid": valid,
        "model_id": model_id,
        "model_type": model_type,
        "verify_mode": verify_mode,
        "operations_received": operations_received,
        "operation_count": expanded_count,
        "preflight": preflight_report,
        "selector_issues": selector_issues,
        "selector_checks_skipped_no_cache": selector_checks_skipped,
        "warnings": warnings,
        "errors": errors,
    }


# DEV-142: re-export split query/loft and job-runner entrypoints on the facade.
from creo_mechdog.generic_parts.job_runner import (  # noqa: E402, F401
    _live_job_owners,
    _loft_arc_failure_diagnostics,
    _release_readonly_reservation,
    _run_worker_with_watchdog,
    _watch_worker_log,
    cancel_job,
    failed_model_status,
    run_generic_job,
)
from creo_mechdog.generic_parts.queries_and_loft import (  # noqa: E402, F401
    _MASS_PROPERTIES_TERMINAL,
    MASS_PROPERTIES_TIMEOUT_SECONDS,
    MassPropertiesTimeout,
    _mass_properties_receipt,
    check_interference,
    component_graph,
    get_mass_properties,
    get_mass_properties_batch,
    inspect_model,
    inspect_surface_quality,
    list_models,
    measure_edge_nearest,
    measure_surface_curvature,
    measure_surface_group,
    new_loft_part,
    probe_points,
)
