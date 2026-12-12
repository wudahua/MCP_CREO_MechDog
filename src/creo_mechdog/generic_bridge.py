"""Persistent owned models and composable general feature jobs."""

from __future__ import annotations

import copy
import hashlib
import json
import math  # noqa: F401
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from creo_mechdog import (
    bridge,
    component_changes,
    feature_state,
    model_archive,
    model_registry,
    operation_results,
    panel_session_guard,
    panel_wait,
)
from creo_mechdog.capabilities import (
    WORKER_CONDITIONAL_OPERATIONS,
    is_panel_route,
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
    _check_revolve_axis_missing,
    _sketch_plane_normal_and_offset,
    callback_free_route_hint,
)
from creo_mechdog.model_queries import inspect_page, list_page, model_summary
from creo_mechdog.schema import (
    Assertions,
    LoftOp,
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


def list_models(
    limit: int = 10,
    detail: str = "compact",
    cursor: str | None = None,
    status: str | None = None,
    include_archived: bool = False,
) -> dict:
    if not 1 <= limit <= 50:
        raise ValueError("limit must be 1–50")
    if status is not None and (not isinstance(status, str) or not status.strip()):
        raise ValueError("status must be a non-empty model status")
    if type(include_archived) is not bool:
        raise ValueError("include_archived must be true or false")
    # FEAT-122: "archived" is a visibility filter, not a runtime status. The
    # default list keeps the existing status behaviour but hides archived
    # entries; status="archived" lists only them, and include_archived mixes
    # both into any status query.
    archived_only = status == "archived"
    paths = sorted(MODELS.glob("*/model.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    models = []
    for path in paths:
        # A single broken entry must not hide the registry listing; show a
        # placeholder pointing at the maintenance tools instead (BUG-077).
        try:
            if path.stat().st_size > model_registry.BUDGET_BYTES:
                raise model_registry.RegistryBudgetExceeded(file=path, failed_stage="list_models")
            model = bridge.read_json(path)
            if not isinstance(model, dict):
                raise ValueError("not an object")
        except (ValueError, OSError) as error:
            model = {
                "model_id": path.parent.name,
                "status": "registry_entry_unreadable",
                "registry_error": str(error),
            }
        archived = model.get("archived") is True
        if archived_only:
            keep = archived
        else:
            keep = (status is None or model.get("status") == status) and (
                include_archived or not archived
            )
        if keep:
            models.append(model_summary(model))
    return list_page(
        models,
        model_info,
        detail,
        limit,
        cursor,
        status=status,
        include_archived=include_archived,
    )


MASS_PROPERTIES_TIMEOUT_SECONDS = 120.0
_MASS_PROPERTIES_TERMINAL = (
    "succeeded",
    "failed",
    "aborted",
    "cancelled",
    "unknown_outcome",
)


class MassPropertiesTimeout(RuntimeError):
    """The read-only mass query never reached a terminal state in its budget."""


def get_mass_properties(model_id: str, density_g_cm3: float | None = None) -> dict:
    """FEAT-057: read the model's mass properties through a read-only job.

    Synchronous on purpose: the query writes nothing, so the caller gets the
    normalized receipt instead of a job id it would have to poll. The material
    density decides the mass when it exists; ``density_g_cm3`` is only the
    explicit fallback, and the receipt always says which one was used. Assembly
    totals are reported only when the native occurrence scan vouches for every
    active component, so an unmaterialed or unresolved component never turns
    into a silently understated sum.
    """
    return _mass_properties_receipt(model_id, density_g_cm3, MASS_PROPERTIES_TIMEOUT_SECONDS)


def _mass_properties_receipt(
    model_id: str, density_g_cm3: float | None, wait_seconds: float
) -> dict:
    """Submit one read-only mass job and return its normalized receipt."""
    from creo_mechdog.mass_properties import normalize_mass_properties

    operation: dict = {"op": "mass_properties"}
    if density_g_cm3 is not None:
        operation["density_g_cm3"] = float(density_g_cm3)
    accepted = submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = time.monotonic() + wait_seconds
    record: dict = {}
    while True:
        path = bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = bridge.read_json(path)
            if record.get("status") in _MASS_PROPERTIES_TERMINAL:
                break
        if time.monotonic() > deadline:
            raise MassPropertiesTimeout(f"Mass properties query did not finish: job {job_id}")
        time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Mass properties query failed: job {job_id}"
        raise RuntimeError(str(message))
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and isinstance(entry.get("mass_properties"), dict):
            receipt = normalize_mass_properties(entry["mass_properties"])
            return {
                "job_id": job_id,
                "model_id": model_id,
                "revision": record.get("revision"),
                **receipt,
            }
    raise RuntimeError(f"Mass properties query returned no reading: job {job_id}")


def get_mass_properties_batch(
    model_ids: list[str],
    density_g_cm3: float | None = None,
    time_budget_seconds: float = MASS_PROPERTIES_BATCH_BUDGET_SECONDS,
) -> dict:
    """FEAT-073: bounded read-only mass properties for several models.

    The models are read serially, one job each, on the single Toolkit channel.
    Every item keeps its own receipt, so one invalid id, one failed model or one
    query that never finishes cannot erase the readings already taken and cannot
    turn a partial answer into a silent success (``all_succeeded`` stays false).
    A busy channel or a timeout stops new items: the rest are reported as
    ``skipped`` with that reason instead of queueing behind an occupied channel.
    """
    ids = _batch_model_ids(model_ids)
    budget = _batch_budget(time_budget_seconds)
    started = time.monotonic()
    deadline = started + budget
    items: list[dict] = []
    stop_reason: str | None = None
    for model_id in ids:
        remaining = deadline - time.monotonic()
        if stop_reason is None and remaining < MASS_PROPERTIES_BATCH_MIN_ITEM_SECONDS:
            stop_reason = "time_budget_exhausted"
        if stop_reason is not None:
            items.append({"model_id": model_id, "status": "skipped", "reason": stop_reason})
            continue
        wait_seconds = min(MASS_PROPERTIES_TIMEOUT_SECONDS, remaining)
        try:
            receipt = _mass_properties_receipt(model_id, density_g_cm3, wait_seconds)
        except bridge.ToolkitBusy as error:
            stop_reason = "toolkit_busy"
            items.append(
                _batch_failure(
                    model_id,
                    "toolkit_busy",
                    error,
                    blocking_job_id=error.payload.get("blocking_job_id"),
                )
            )
        except MassPropertiesTimeout as error:
            # A cut-short wait leaves the job running; only report it as the
            # item's own timeout when the whole per-item budget was available.
            stop_reason = (
                "timeout"
                if wait_seconds >= MASS_PROPERTIES_TIMEOUT_SECONDS
                else "time_budget_exhausted"
            )
            items.append(_batch_failure(model_id, "timeout", error))
        except (ValueError, OSError, RuntimeError) as error:
            kind = "invalid_request" if isinstance(error, ValueError) else "query_failed"
            items.append(_batch_failure(model_id, kind, error))
        else:
            items.append({"status": "succeeded", **receipt})
    succeeded = sum(1 for item in items if item["status"] == "succeeded")
    failed = sum(1 for item in items if item["status"] == "failed")
    skipped = sum(1 for item in items if item["status"] == "skipped")
    return {
        "requested": len(ids),
        "succeeded": succeeded,
        "failed": failed,
        "skipped": skipped,
        "all_succeeded": succeeded == len(ids),
        "time_budget_seconds": budget,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "items": items,
    }


def measure_surface_group(
    model_id: str,
    references: list[dict],
    tolerance_mm: float = 0.01,
    gap_search_mm: float = 1.0,
) -> dict:
    """FEAT-039/H04: read the group-level boundary measurement synchronously.

    The query is a read-only job: it writes nothing, does not regenerate and does
    not advance the revision, so the caller gets the receipt instead of a job id
    it would have to poll. The native executor measures the real boundary
    topology; nothing here recomputes or defaults a value.
    """
    operation: dict = {
        "op": "surface_group_measure",
        "references": references,
        "tolerance_mm": float(tolerance_mm),
        "gap_search_mm": float(gap_search_mm),
    }
    accepted = submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = time.monotonic() + MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = bridge.read_json(path)
            if record.get("status") in _MASS_PROPERTIES_TERMINAL:
                break
        if time.monotonic() > deadline:
            raise RuntimeError(f"Surface group measurement did not finish: job {job_id}")
        time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Surface group measurement failed: job {job_id}"
        raise SurfaceGroupMeasurementFailed(
            operation_results.surface_group_failure_payload(
                job_id,
                model_id,
                record.get("status"),
                record.get("revision"),
                str(message),
            )
        )
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == "surface_group_measure":
            return {
                "job_id": job_id,
                "model_id": model_id,
                "revision": record.get("revision"),
                "readonly": True,
                "unit_name": entry.get("unit_name"),
                "length_scale_to_mm": entry.get("length_scale_to_mm"),
                "tolerance_mm": entry.get("tolerance_mm"),
                "gap_search_mm": entry.get("gap_search_mm"),
                "group": entry.get("group"),
            }
    raise SurfaceGroupMeasurementFailed(
        operation_results.surface_group_failure_payload(
            job_id,
            model_id,
            record.get("status"),
            record.get("revision"),
            f"Surface group measurement returned no reading: job {job_id}",
        )
    )


def measure_surface_curvature(
    model_id: str,
    target: dict,
    faces: list,
    samples_per_direction: int = 12,
    include_samples: bool = False,
) -> dict:
    """DEV-074/H08: read the numerical curvature/G1 analysis synchronously.

    The query is a read-only job: it creates no feature, does not regenerate and
    does not advance the revision. The native executor samples the kernel's
    principal curvature and the seam normals; nothing here recomputes, rounds or
    defaults a value. There is no zebra-stripe or curvature-comb image API in
    Toolkit, so this receipt is the declared numeric equivalent.

    Per-sample rows stay in the job record; the default response publishes the
    summary and omits ``faces[].points`` so a 12x12 grid does not exceed the MCP
    result budget. ``include_samples=True`` returns every point (2026-11-08).
    """
    operation: dict = {
        "op": "surface_curvature",
        "target": target,
        "faces": faces,
        "samples_per_direction": int(samples_per_direction),
    }
    accepted = submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = time.monotonic() + MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = bridge.read_json(path)
            if record.get("status") in _MASS_PROPERTIES_TERMINAL:
                break
        if time.monotonic() > deadline:
            raise RuntimeError(f"Surface curvature analysis did not finish: job {job_id}")
        time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Surface curvature analysis failed: job {job_id}"
        raise RuntimeError(str(message))
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == "surface_curvature":
            return operation_results.surface_curvature_readout(
                {
                    "job_id": job_id,
                    "model_id": model_id,
                    "revision": record.get("revision"),
                    "readonly": True,
                    "unit_name": entry.get("unit_name"),
                    "length_scale_to_mm": entry.get("length_scale_to_mm"),
                    "curvature_unit": entry.get("curvature_unit"),
                    "radius_unit": entry.get("radius_unit"),
                    "quilt_id": entry.get("quilt_id"),
                    "samples_per_direction": entry.get("samples_per_direction"),
                    "faces": entry.get("faces"),
                    "summary": entry.get("summary"),
                    "g1_max_angle_deg": entry.get("g1_max_angle_deg"),
                    "g1_status": entry.get("g1_status"),
                    "g1_threshold_deg": entry.get("g1_threshold_deg"),
                    "within_g1": entry.get("within_g1"),
                    "g1_points": entry.get("g1_points"),
                },
                include_samples,
            )
    raise RuntimeError(f"Surface curvature analysis returned no reading: job {job_id}")


def inspect_surface_quality(
    model_id: str,
    edges: list[dict] | None = None,
    faces: list[dict] | None = None,
    edge_samples: int = 33,
    tolerance_mm: float = 0.01,
    gap_search_mm: float = 1.0,
    angle_tolerance_deg: float = 0.5,
    smoothness_density: int = 15,
    curvature_jump_threshold_per_mm: float = 0.005,
    curvature_relative_factor: float = 3.0,
    include_samples: bool = False,
) -> dict:
    """FEAT-099: read-only two-edge seam inspection and face smoothness check."""
    operation: dict = {
        "op": "surface_quality_inspect",
        "edge_samples": int(edge_samples),
        "tolerance_mm": float(tolerance_mm),
        "gap_search_mm": float(gap_search_mm),
        "angle_tolerance_deg": float(angle_tolerance_deg),
        "smoothness_density": int(smoothness_density),
        "curvature_jump_threshold_per_mm": float(curvature_jump_threshold_per_mm),
        "curvature_relative_factor": float(curvature_relative_factor),
    }
    if edges is not None:
        operation["edges"] = edges
    if faces is not None:
        operation["faces"] = faces
    accepted = submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = time.monotonic() + MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = bridge.read_json(path)
            if record.get("status") in _MASS_PROPERTIES_TERMINAL:
                break
        if time.monotonic() > deadline:
            raise RuntimeError(f"Surface quality inspection did not finish: job {job_id}")
        time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Surface quality inspection failed: job {job_id}"
        raise RuntimeError(str(message))
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == "surface_quality_inspect":
            payload: dict = {
                "job_id": job_id,
                "model_id": model_id,
                "revision": record.get("revision"),
                "readonly": True,
                "unit_name": entry.get("unit_name"),
                "length_scale_to_mm": entry.get("length_scale_to_mm"),
            }
            if "seam" in entry:
                payload["seam"] = entry["seam"]
            if "smoothness" in entry:
                payload["smoothness"] = entry["smoothness"]
            return operation_results.surface_quality_readout(payload, include_samples)
    raise RuntimeError(f"Surface quality inspection returned no reading: job {job_id}")


def measure_edge_nearest(
    model_id: str,
    point: list[float],
    edges: list[dict] | None = None,
    limit: int = 8,
    max_distance_mm: float | None = None,
    samples: int = 64,
    local_minima_limit: int = 4,
) -> dict:
    """FEAT-096/097: exact nearest edge point for one query point (read-only).

    Runs as a read-only job through the single Toolkit channel; the snapshot
    ``near`` query itself stays a pure registry read. The receipt is the native
    payload under ``edge_nearest`` (status, query, scanned/measured totals and
    the ranked edges with every local minimum); nothing is recomputed here.
    ``edges`` takes {kind:'edge',id:N} (a bare N or {id:N} is lifted to it);
    any other shape is refused here, never rewritten into an edge reference.
    """
    operation: dict = {
        "op": "edge_nearest",
        "point": list(point),
        "limit": limit,
        "samples": samples,
        "local_minima_limit": local_minima_limit,
    }
    if edges is not None:
        # Bare edge ids and {"id": n} are lifted to {kind:'edge',id:n}; every
        # other shape fails here. The knobs pass through unchanged so the
        # schema's pre-coercion validators, not int()/float(), decide.
        operation["edges"] = [
            _edge_nearest_reference(ref, index) for index, ref in enumerate(edges)
        ]
    if max_distance_mm is not None:
        operation["max_distance_mm"] = max_distance_mm
    accepted = submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = time.monotonic() + MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = bridge.read_json(path)
            if record.get("status") in _MASS_PROPERTIES_TERMINAL:
                break
        if time.monotonic() > deadline:
            raise RuntimeError(f"Edge nearest-point measurement did not finish: job {job_id}")
        time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Edge nearest-point measurement failed: job {job_id}"
        raise RuntimeError(str(message))
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == "edge_nearest":
            payload: dict = {
                "job_id": job_id,
                "model_id": model_id,
                "revision": record.get("revision"),
                "readonly": True,
            }
            payload.update(entry.get("edge_nearest") or {})
            return payload
    raise RuntimeError(f"Edge nearest-point measurement returned no reading: job {job_id}")


def probe_points(
    model_id: str,
    points: list[list[float]],
    direction: list[float] | None = None,
) -> dict:
    """P1-6 / FEAT-129: read-only point-in-solid and ray-material-interval probe.

    Runs as a read-only job through the single Toolkit channel using
    ``ProSolidRayIntersectionCompute`` against active solid body surfaces.
    Returns ``inside_solid``, ``on_boundary``, ray voting counts, and (when
    ``direction`` is supplied) ``ray_hits_mm`` / ``material_intervals_mm`` along
    the requested direction.
    """
    operation: dict = {
        "op": "probe_points",
        "points": [list(pt) for pt in points],
    }
    if direction is not None:
        operation["direction"] = list(direction)
    accepted = submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = time.monotonic() + MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = bridge.read_json(path)
            if record.get("status") in _MASS_PROPERTIES_TERMINAL:
                break
        if time.monotonic() > deadline:
            raise RuntimeError(f"Point probe did not finish: job {job_id}")
        time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Point probe failed: job {job_id}"
        raise RuntimeError(str(message))
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == "probe_points":
            payload: dict = {
                "job_id": job_id,
                "model_id": model_id,
                "revision": record.get("revision"),
                "readonly": True,
            }
            payload.update(entry.get("probe_points") or {})
            return payload
    raise RuntimeError(f"Point probe returned no reading: job {job_id}")


def check_interference(
    model_id: str,
    include_subassemblies: bool = False,
) -> dict:
    """BUG-276: read-only native assembly solid interference check.

    Runs ``check_interference`` (``ProFitGlobalinterferenceCompute``) as a
    read-only job on the single Toolkit channel without mutating the assembly,
    bumping revision, saving/reloading, or rasterizing a preview.
    """
    model = model_info(model_id)
    if model.get("model_type") != "assembly":
        raise ValueError("Assembly model required")
    operation: dict = {
        "op": "check_interference",
        "include_subassemblies": bool(include_subassemblies),
    }
    accepted = submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = time.monotonic() + MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = bridge.read_json(path)
            if record.get("status") in _MASS_PROPERTIES_TERMINAL:
                break
        if time.monotonic() > deadline:
            raise RuntimeError(f"Interference check did not finish: job {job_id}")
        time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Interference check failed: job {job_id}"
        raise RuntimeError(str(message))
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == "check_interference":
            payload: dict = {
                "job_id": job_id,
                "model_id": model_id,
                "revision": record.get("revision"),
                "readonly": True,
            }
            for key in (
                "method",
                "exact_check_available",
                "pro_fit_code",
                "has_interference",
                "interference_count",
                "total_interference_volume_mm3",
                "interferences",
                "aabb_overlap_detected",
                "aabb_overlap_count",
                "aabb_overlaps",
                "warning",
            ):
                if key in entry:
                    payload[key] = entry[key]
            return payload
    raise RuntimeError(f"Interference check returned no reading: job {job_id}")


def inspect_model(
    model_id: str,
    detail: str = "compact",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
    near: list[float] | None = None,
    max_distance_mm: float | None = None,
    label: str | None = None,
    surface_filter: dict | None = None,
    include_extent: bool = False,
) -> dict:
    return inspect_page(
        model_info(model_id),
        detail,
        section,
        limit,
        cursor,
        near=near,
        max_distance_mm=max_distance_mm,
        label=label,
        surface_filter=surface_filter,
        include_extent=include_extent,
    )


def component_graph(source: dict, target_id: str, seen: set[str] | None = None) -> dict[str, dict]:
    """Check all assembly descendants before a native job is queued."""
    seen = set() if seen is None else seen
    sid = source["model_id"]
    if sid == target_id:
        raise ValueError("Assembly containment cycle is not allowed")
    if sid in seen:
        return {}
    seen.add(sid)
    if source["status"] != "ready" or source.get("pending_job"):
        raise ValueError("Every component source must be ready with no pending mutation")
    if not source.get("part_file") or not Path(source["part_file"]).is_file():
        raise ValueError("Every component source needs a verified saved native file")
    result = {sid: source}
    for alias in model_registry.aliases_of(source).values():
        child = alias.get("source_model_id")
        if child:
            result.update(component_graph(model_info(child), target_id, seen))
    return result


def new_loft_part(
    seed_file: str | None,
    seed_feature_id: int | None,
    sections: list[dict],
    label: str = "loft",
    model_name: str | None = None,
    assertions: dict | None = None,
    interpolation: str = "straight",
    response_detail: str = "full",
) -> dict:
    """Create a new part by rebinding a native Blend seed with matching section count."""
    sections = validate_operations(sections)
    if not 2 <= len(sections) <= 20 or any(
        s["op"] not in ("sketch", "airfoil_sketch") for s in sections
    ):
        raise ValueError("Between 2 and 20 sketch operations are required")
    if any(s["plane"] != "XY" for s in sections) or any(
        a["offset"] >= b["offset"] for a, b in zip(sections, sections[1:])
    ):
        raise ValueError("This workflow requires XY sketches with strictly increasing Z offsets")
    from creo_mechdog import airfoil, endpoint_welding
    from creo_mechdog.profile_checks import closed_profile
    from creo_mechdog.profile_diagnostics import (
        CLOSURE_TOLERANCE_MM as profile_CLOSURE_TOLERANCE_MM,
    )

    # BUG-228: run endpoint snapping / weld eligibility on a scratch copy before
    # checking closure so snap_endpoints=true and endpoint_policy='weld' actually
    # take effect in creo_new_loft_part preflight (previously closed_profile ran
    # on raw un-snapped entities before submit() called prepare_operations).
    checked_sections = endpoint_welding.prepare_operations(copy.deepcopy(sections))
    for section in checked_sections:
        entities = (
            airfoil.entities(section["profile"])
            if section["op"] == "airfoil_sketch"
            else section["entities"]
        )
        if not (section.get("dimensions") or section.get("constraints")):
            base_tol = section.get("closure_tolerance_mm") or profile_CLOSURE_TOLERANCE_MM
            tol = float(base_tol)
            if (
                section.get("endpoint_policy") == "weld"
                and section.get("max_endpoint_move_mm") is not None
            ):
                tol = max(tol, 2.0 * float(section["max_endpoint_move_mm"]))
            try:
                closed_profile(entities, tolerance=tol)
            except ValueError as error:
                raise ValueError(f"Section {section['label']}: {error}") from error
    binding = LoftOp.model_validate(
        {
            "op": "loft",
            "label": label,
            "sections": [s["label"] for s in sections],
            "interpolation": interpolation,
        }
    ).model_dump()
    if label in binding["sections"]:
        raise ValueError("Loft and sketch labels must be distinct")
    if (seed_file is None) != (seed_feature_id is None):
        raise ValueError(
            "Supply both seed_file and seed_feature_id, or omit both for automatic selection"
        )
    expected_seed_sha = None
    if seed_file is None:
        from creo_mechdog import seeds

        selected = seeds.select_seed(len(sections), interpolation)
        seed_file, seed_feature_id = selected["seed_file"], selected["seed_feature_id"]
        expected_seed_sha = selected["sha256"]
    if (
        isinstance(seed_feature_id, bool)
        or not isinstance(seed_feature_id, int)
        or not 0 <= seed_feature_id <= 2147483647
    ):
        raise ValueError("seed_feature_id must be a nonnegative 32-bit native feature ID")
    source = Path(seed_file).expanduser()
    if (
        not source.is_absolute()
        or not source.is_file()
        or not re.fullmatch(r"[A-Za-z0-9_]{1,31}\.prt(?:\.\d+)?", source.name, re.I)
    ):
        raise ValueError("seed_file must be an absolute path to a native .prt or .prt.N file")
    binding = {
        "label": label,
        "sections": binding["sections"],
        "feature_id": seed_feature_id,
        "source_file": str(source.resolve()),
        "interpolation": binding["interpolation"],
    }
    from creo_mechdog import seed_preflight

    preflight = seed_preflight.preflight(
        len(sections), binding["interpolation"], binding["source_file"], seed_feature_id
    )
    if preflight["verdict"] == "incompatible":
        raise ValueError(
            "Seed preflight rejected before any job was submitted: "
            + "; ".join(preflight["reasons"])
        )
    checked_sha = preflight["seed"]["sha256"]
    if checked_sha is None:
        raise ValueError("Seed bytes could not be read during preflight. No job was created.")
    if expected_seed_sha is not None and checked_sha != expected_seed_sha:
        raise ValueError("Seed bytes changed after automatic selection. No job was created.")
    binding["snapshot_sha256"] = checked_sha
    binding["creo_file_version"] = preflight["seed_file_diagnostic"]["creo_file_version"]
    result = submit(
        sections,
        model_name=model_name,
        assertions=assertions,
        loft_seed=binding,
        response_detail=response_detail,
    )
    if isinstance(result, dict):
        if response_detail == "compact":
            seed_info = preflight.get("seed") or {}
            compact_preflight = {
                "verdict": preflight.get("verdict"),
                "section_count": preflight.get("section_count"),
                "interpolation": preflight.get("interpolation"),
                "callback_required": preflight.get("callback_required"),
                "seed": {
                    "name": seed_info.get("name"),
                    "seed_feature_id": seed_info.get("seed_feature_id"),
                    "sha256": seed_info.get("sha256"),
                },
            }
            return {**result, "seed_preflight": compact_preflight}
        return {**result, "seed_preflight": preflight}
    return result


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


def _live_job_owners(job_id: str, manifest: dict, directory: Path) -> list[dict]:
    """Recorded runner/worker pids of this job that are provably still alive."""
    candidates: list[tuple[str, object, object]] = []
    runner_id = manifest.get("runner_identity")
    runner_id_pid = runner_id.get("pid") if isinstance(runner_id, dict) else None
    if isinstance(runner_id_pid, int) and not isinstance(runner_id_pid, bool) and runner_id_pid > 0:
        candidates.append(("runner_identity", runner_id_pid, runner_id))
    manifest_pid = manifest.get("runner_pid")
    if manifest_pid != runner_id_pid or runner_id is None:
        candidates.append(("job_runner", manifest_pid, None))
    claim = bridge.channel_claim()
    if claim.get("job_id") == job_id:
        claim_pid = claim.get("runner_pid")
        if claim_pid != runner_id_pid or runner_id is None:
            candidates.append(("channel_runner", claim_pid, None))
    owner_file = directory / "native_owner.json"
    owner_record = None
    if owner_file.is_file():
        try:
            owner_record = bridge.read_json(owner_file)
        except (OSError, ValueError):
            owner_record = None
    worker_pid = (
        owner_record.get("pid") if isinstance(owner_record, dict) else _worker_owner_pid(directory)
    )
    candidates.append(("native_worker", worker_pid, owner_record))
    alive = []
    seen_pids: set[int] = set()
    for role, pid, identity in candidates:
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0 or pid in seen_pids:
            continue
        seen_pids.add(pid)
        id_alive = _identity_alive(identity)
        is_alive = id_alive if id_alive is not None else bridge._pid_alive(pid)
        if is_alive:
            alive.append({"role": role, "pid": pid})
    return alive


def _release_readonly_reservation(
    job_id: str, manifest: dict, request: dict, *, stop_confirmed: bool = False
) -> dict:
    """Retire a read-only job's model reservation without native work (BUG-149).

    A read-only plan is admitted only with inspection operations, so it can
    change neither geometry nor the revision nor the saved file. A model that
    still names such a job as ``pending_job`` therefore has nothing to
    reconcile: the job's own outcome may be unknown, but the model's is not.
    Only the model record changes - the reservation is cleared and a status the
    read-only job itself set to ``unknown_outcome`` goes back to ``ready`` - and
    only when no recorded runner or worker of that job is alive. A live owner
    keeps the reservation, because it may still be about to write the record.
    ``stop_confirmed`` is the caller's own proof (a successful tree kill) and
    replaces the probe, whose answer can lag that kill by a moment.
    """
    model_id = manifest.get("model_id") or (request.get("model") or {}).get("model_id")
    base: dict = {"job_id": job_id, "model_id": model_id, "readonly": True}
    if not isinstance(model_id, str) or not bridge.JOB_ID.fullmatch(model_id):
        return {**base, "released": False, "reason": "model_id_unavailable"}
    alive = [] if stop_confirmed else _live_job_owners(job_id, manifest, bridge.job_path(job_id))
    if alive:
        return {
            **base,
            "released": False,
            "reason": "runner_or_worker_still_alive",
            "owners": alive,
        }
    try:
        record = model_info(model_id)
    except (OSError, ValueError) as exc:
        return {**base, "released": False, "reason": "model_record_unreadable", "error": str(exc)}
    if record.get("pending_job") != job_id:
        return {
            **base,
            "released": False,
            "reason": "model_does_not_hold_this_job",
            "pending_job": record.get("pending_job"),
        }
    previous = record.get("status")
    record["pending_job"] = None
    if previous == "unknown_outcome":
        # The read-only job cannot have produced that uncertainty about the
        # model; it only ever marked it while its own query was unresolved.
        record["status"] = "ready"
    record["updated_at"] = bridge.now()
    model_registry.write_model(model_path(model_id), record)
    return {
        **base,
        "released": True,
        "previous_model_status": previous,
        "model_status": record["status"],
        "revision": record.get("revision"),
    }


def cancel_job(job_id: str) -> dict:
    """Cancel a queued/running job. Cancellation is not a rollback.

    The job record is the authority: a terminal job is reported unchanged. A
    job killed after its worker started becomes ``unknown_outcome`` and keeps
    the model reservation, because geometry may already have been applied. Only
    a job killed before any worker start returns the model to its prior state.

    BUG-149: a read-only job is the exception. Its plan can only read, so it
    never applies geometry and its reservation is retired on the same call -
    including for a job that already reached a terminal status, which is the
    state a client that exited mid-query used to leave behind.
    """
    if not isinstance(job_id, str) or not bridge.JOB_ID.fullmatch(job_id):
        raise ValueError("job_id must be the 32-character id returned by a modeling tool")
    directory = bridge.job_path(job_id)
    manifest_file = directory / "job.json"
    if not manifest_file.is_file():
        raise ValueError(f"Unknown job_id {job_id}; it has no job record")
    manifest = bridge.read_json(manifest_file)
    status = manifest.get("status")
    request = _job_request(directory)
    readonly = _job_readonly(manifest, request)
    if status in CANCEL_TERMINAL_STATUSES:
        result = {
            "job_id": job_id,
            "status": status,
            "cancelled": False,
            "message": "Job already reached a terminal status; nothing was cancelled",
        }
        if readonly:
            # BUG-149: the caller's model may still be locked by a read-only job
            # that ended while nobody could release it. Reporting "nothing to
            # cancel" without naming that exit is what made the state permanent.
            release = _release_readonly_reservation(job_id, manifest, request)
            result["readonly_release"] = release
            if release.get("released"):
                result["model_id"] = release.get("model_id")
                result["model_status"] = release.get("model_status")
                result["message"] = (
                    "Job already reached a terminal status; it was read-only, so its model "
                    "reservation was retired without native work"
                )
                result["next_steps"] = [
                    "The model is reusable; re-run the read-only query when ready"
                ]
            elif release.get("reason") != "model_does_not_hold_this_job":
                result["next_steps"] = [
                    "creo_inspect_model: read pending_job and the job's recorded owners",
                    "Retry creo_cancel_job once no runner or worker of that job is alive",
                ]
        return result
    if status not in CANCEL_ACTIVE_STATUSES:
        raise ValueError(f"Job status {status!r} is not cancellable")
    requested_at = bridge.now()
    manifest["cancel_requested_at"] = requested_at
    bridge.write_json(manifest_file, manifest, durable=True)
    claim = bridge.channel_claim()
    runner_id = manifest.get("runner_identity")
    runner_pid = runner_id.get("pid") if isinstance(runner_id, dict) else None
    if isinstance(runner_pid, bool) or not isinstance(runner_pid, int) or runner_pid <= 0:
        runner_pid = manifest.get("runner_pid")
    if (
        isinstance(runner_pid, bool) or not isinstance(runner_pid, int) or runner_pid <= 0
    ) and claim.get("job_id") == job_id:
        runner_pid = claim.get("runner_pid")
    if isinstance(runner_pid, bool) or not isinstance(runner_pid, int) or runner_pid <= 0:
        runner_pid = None
    has_native_artifacts = any(
        (directory / name).exists()
        for name in ("native_owner.json", "native_checkpoint.json", "native_result.json")
    )
    started = bool(manifest.get("worker_started")) or has_native_artifacts
    termination = _terminate_process_tree(runner_pid)
    worker_pid = _worker_owner_pid(directory)
    if worker_pid is not None and worker_pid != runner_pid and bridge._pid_alive(worker_pid):
        termination["worker_termination"] = _terminate_process_tree(worker_pid)
    confirmed = termination.get("returncode") == 0 or runner_pid is None
    if not confirmed and os.name == "nt" and termination.get("returncode") == 128:
        if not _live_job_owners(job_id, manifest, directory):
            confirmed = True
            termination["already_exited"] = True
    if readonly and runner_pid is None:
        # A missing runner pid is not evidence that the runner stopped. The
        # read-only release below is metadata-only, so it may only run on the
        # same positive evidence that nothing of this job is still alive.
        confirmed = not _live_job_owners(job_id, manifest, directory)
    # The runner is the only writer of a terminal job record; re-read it so a job
    # that finished between the check and the kill keeps its real outcome.
    latest = bridge.read_json(manifest_file)
    if latest.get("status") in CANCEL_TERMINAL_STATUSES:
        return {
            "job_id": job_id,
            "status": latest["status"],
            "cancelled": False,
            "termination": termination,
            "message": "Job finished before the cancellation took effect; inspect its result",
        }
    if not confirmed:
        manifest["stage"] = "cancel_requested"
        bridge.write_json(manifest_file, manifest, durable=True)
        return {
            "job_id": job_id,
            "status": status,
            "cancelled": False,
            "cancel_requested_at": requested_at,
            "termination": termination,
            "message": (
                "Cancellation was recorded but the runner could not be terminated; "
                "poll the job or stop the process before retrying"
            ),
        }
    outcome = "unknown_outcome" if started else "cancelled"
    finished = bridge.now()
    geometry_may_have_changed = started and not readonly
    manifest.update(
        status=outcome,
        stage="cancel_unconfirmed" if started else "cancelled_before_worker",
        finished_at=finished,
        cancelled_at=finished,
        message=(
            "Cancelled after the native worker started. The plan was read-only, so no "
            "geometry, revision or saved file changed and the model reservation was retired; "
            "only the query result is unknown."
            if readonly and started
            else "Cancelled after the native worker started; geometry may already have been applied. "
            "Inspect the model, then finish with creo_session_status and creo_reconcile_model."
            if started
            else "Cancelled before any native worker started; no geometry was submitted."
        ),
        cancellation={
            "requested_at": requested_at,
            "runner_pid": runner_pid,
            "worker_started": started,
            "readonly": readonly,
            "geometry_may_have_changed": geometry_may_have_changed,
            "termination": termination,
        },
    )
    bridge.write_json(manifest_file, manifest, durable=True)
    if termination.get("returncode") == 0 or confirmed:
        bridge.clear_channel_claim(job_id)
    if not started:
        # BUG-120/D4.4: a job cancelled before any worker existed cannot have opened a
        # panel, so its reserve is retired on that positive evidence. A job killed
        # after the worker started keeps the guard: the dialog may still be open.
        _retire_panel_guard_for_cancel(job_id)
    model_id = manifest.get("model_id") or (request.get("model") or {}).get("model_id")
    model_status = None
    release = None
    if isinstance(model_id, str) and bridge.JOB_ID.fullmatch(model_id):
        if readonly:
            # BUG-149: read-only work cannot leave a model that needs recovery,
            # so the reservation goes now instead of becoming a dead end. A
            # confirmed tree kill already proves the owner stopped.
            release = _release_readonly_reservation(
                job_id,
                manifest,
                request,
                stop_confirmed=termination.get("returncode") == 0,
            )
            model_status = release.get("model_status")
        else:
            try:
                record = model_info(model_id)
            except (OSError, ValueError):
                record = None
            if record is not None and record.get("pending_job") == job_id:
                if started:
                    record["status"] = "unknown_outcome"
                else:
                    record["pending_job"] = None
                    record["status"] = "failed" if request.get("new") else "ready"
                record["updated_at"] = finished
                model_registry.write_model(model_path(model_id), record)
                model_status = record["status"]
    result = {
        "job_id": job_id,
        "status": outcome,
        "cancelled": True,
        "model_id": model_id,
        "model_status": model_status,
        "worker_started": started,
        "readonly": readonly,
        "geometry_may_have_changed": geometry_may_have_changed,
        "termination": termination,
        "next_steps": (
            ["The model is reusable; re-run the read-only query when ready"]
            if readonly
            else [
                "creo_session_status: confirm the live model state",
                "creo_reconcile_model: inspect and resolve the unknown outcome",
            ]
            if started
            else ["The model is reusable; submit a new plan when ready"]
        ),
    }
    if release is not None:
        result["readonly_release"] = release
    return result


def _run_worker_with_watchdog(
    exe: Path, directory: Path, request: dict, manifest: dict, log
) -> int:
    """Run the native worker under the job budget and the stall watchdog."""
    budget = job_timeout_seconds(request)
    stall = stall_watchdog_seconds()
    stop = threading.Event()
    stall_state: dict = {}
    watcher = None
    if stall:
        watcher = threading.Thread(
            target=_watch_worker_log,
            args=(directory, stop, stall_state),
            kwargs={"request": request, "job_deadline_at": time.monotonic() + budget},
            name="creo-worker-watchdog",
            daemon=True,
        )
        watcher.start()
    try:
        from creo_mechdog import worker_daemon

        daemon_rc = worker_daemon.run_generic_via_daemon(exe, directory, request)
        if daemon_rc is not None:
            returncode = daemon_rc
        else:
            proc = subprocess.run(
                [str(exe), "generic", str(directory)],
                cwd=directory,
                env=bridge.native_environment(),
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=budget,
                creationflags=bridge.HIDDEN,
            )
            returncode = proc.returncode
    finally:
        stop.set()
        if watcher is not None:
            watcher.join(timeout=TERMINATION_SECONDS)
    if stall_state.get("stalled"):
        # The watcher keeps its own monotonic clock in this state; only measured
        # facts belong in the job evidence a client reads.
        stall_state.pop("last_growth", None)
        manifest["stall_watchdog"] = stall_state
        raise WorkerStalled(str(stall_state.get("message")))
    return returncode


def _watch_worker_log(
    directory: Path,
    stop: threading.Event,
    state: dict,
    *,
    request: dict | None = None,
    job_deadline_at: float | None = None,
) -> None:
    """Kill a native worker whose log stopped growing for the stall budget.

    The worker records its pid in ``native_owner.json`` before it opens Creo, so
    a log that goes silent can be attributed to a live process instead of
    waiting for the much larger job budget. Without a recorded pid nothing is
    killed; the job budget remains the backstop.

    BUG-120/D4.3: a panel wait legitimately writes no ``worker.log`` bytes. Only a
    marker that names this job, nonce and profile, advances its ``seq`` and names a
    trusted phase replaces the stall budget — with a phase deadline measured from
    this watcher's own clock, never from the sidecar and never past the job budget.
    """
    budget = stall_watchdog_seconds()
    phase_budget = panel_phase_seconds()
    last_size = 0
    last_worker = 0
    last_native = 0
    last_growth = time.monotonic()
    last_growth_source = None
    identity = _panel_wait_identity(request)
    state.setdefault("last_growth", last_growth)
    while not stop.wait(WORKER_POLL_SECONDS):
        now = time.monotonic()
        try:
            worker_bytes = (directory / "worker.log").stat().st_size
        except OSError:
            worker_bytes = 0
        try:
            native_bytes = (directory / "native.log").stat().st_size
        except OSError:
            native_bytes = 0
        # BUG-157: the native executor writes its phase/progress log to
        # native.log; worker.log only carries stdout/stderr. Watching worker.log
        # alone read 0 bytes for the whole run and killed healthy long jobs.
        size = max(worker_bytes, native_bytes)
        state["worker_log_bytes"] = worker_bytes
        state["native_log_bytes"] = native_bytes
        if size > last_size:
            last_size = size
            last_growth = now
            worker_grew = worker_bytes > last_worker
            native_grew = native_bytes > last_native
            last_growth_source = (
                "both"
                if worker_grew and native_grew
                else "native.log"
                if native_grew
                else "worker.log"
                if worker_grew
                else None
            )
        last_worker = worker_bytes
        last_native = native_bytes
        state["last_growth"] = last_growth
        state["last_growth_source"] = last_growth_source
        record = None
        if identity is not None:
            candidate = panel_wait.read_marker(directory / panel_wait.WAIT_FILE)
            if panel_wait.matches(candidate, **identity):
                record = candidate
        verdict = panel_wait.tick(
            state,
            record,
            now,
            stall_budget=budget,
            phase_budget=phase_budget,
            job_deadline_at=job_deadline_at,
        )
        if verdict["action"] == "continue":
            continue
        reason = verdict["reason"]
        termination = _terminate_process_tree(_worker_owner_pid(directory))
        evidence = verdict.get("evidence") or {}
        if reason == "stall":
            state.update(
                stalled=True,
                budget_seconds=budget,
                silent_seconds=evidence.get("silent_seconds"),
                log_bytes=last_size,
                worker_log_bytes=state.get("worker_log_bytes"),
                native_log_bytes=state.get("native_log_bytes"),
                last_growth_source=state.get("last_growth_source"),
                source="generic_stall_seconds",
                termination=termination,
                message=(
                    f"Worker and native logs stopped growing for {evidence.get('silent_seconds')} s "
                    f"(budget {budget} s); the worker was terminated and the outcome is unknown. "
                    "Inspect the model and finish with creo_reconcile_model"
                ),
            )
        else:
            state.update(
                stalled=True,
                source="generic_panel_phase_seconds"
                if reason == "panel_phase_deadline"
                else "job_timeout_seconds",
                wait_evidence=evidence,
                termination=termination,
                message=(
                    "The resident panel wait did not finish within its "
                    f"{'phase' if reason == 'panel_phase_deadline' else 'job'} budget "
                    f"({evidence}); the worker was terminated and the outcome is unknown. "
                    "The panel is not proven closed: confirm it in Creo before resolving the "
                    "model with creo_reconcile_model"
                ),
            )
            if reason == "panel_phase_deadline":
                state["budget_seconds"] = phase_budget
        return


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
) -> dict:
    # FEAT-023: the detail level is validated before any job exists, so a
    # malformed value can never reserve a model or a Toolkit channel.
    from creo_mechdog import submission_receipts

    detail = submission_receipts.normalize_detail(response_detail)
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
        adapt_symmetric_draft_extrudes,
    )

    operations, bspline_cut_adaptation = adapt_bspline_cut_extrudes(operations)
    operations, mirror_adaptation = adapt_mirrored_extrudes(operations)
    operations, feature_mirror_adaptation = adapt_feature_mirrors(operations)
    if feature_mirror_adaptation:
        mirror_adaptation = list(mirror_adaptation) + list(feature_mirror_adaptation)
    operations, _symmetric_draft_adaptation = adapt_symmetric_draft_extrudes(operations)
    operations, _contour_union_adaptation = auto_union_touching_contours(operations)
    operations = validate_operations(operations)
    validate_save_position(operations)
    require_available(operations)
    # BUG-124/C1: the documented importer creates the model itself. A plan that
    # points it at an existing model, mixes it with other operations, or runs it
    # read-only has no meaning on that API, so it is refused before a job exists.
    if any(op["op"] == "import_geometry" for op in operations):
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
            raise ValueError(f"import_geometry imports into a part model, not into a {model_type}")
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
            raise ValueError(
                "BLEND_CALLBACK_SETUP_REQUIRED (before-job preflight): "
                f"readiness={cb.get('readiness')!r}, reason={cb.get('reason')!r}, "
                f"next_action={cb.get('next_action') or cb.get('instruction')!r}, "
                f"registry_file={cb.get('registry_file')!r}.{route_hint}"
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
    with bridge.toolkit_lock(operation="submit", model_id=model_id):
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
            if not readonly:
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
        # DEV-047 T09: a replay plan binds the source revision/file digest it was
        # planned against. Re-read the registry and file bytes under the channel
        # lock so a source edit or external byte change is refused before a job
        # exists; the native executor re-checks the revision again before loading.
        from creo_mechdog.assembly_replay import validate_source_bindings

        validate_source_bindings(operations, models_root=MODELS)
        aliases = model_registry.aliases_of(model) if not new else {}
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
        from creo_mechdog import airfoil

        operations = airfoil.prepare(operations, aliases)
        # FEAT-039/W01: the endpoint weld policy is checked before a job exists,
        # so a profile the policy rejects never reaches the executor.
        from creo_mechdog import endpoint_welding

        operations = endpoint_welding.prepare_operations(operations)
        # Feedback 2026-12-03 C2/S1: Blend and resident-panel section inputs
        # that hang the dashboard or raise PANEL_CURVE_AMBIGUOUS are refused
        # here, before a job exists.
        _check_loft_sections(operations)
        _check_panel_surface_loft_sections(operations)
        # BUG-226: fail fast when an inward draft_angle collapses the section.
        _check_draft_collapse(operations)
        # BUG-233: fail fast when revolve omits an explicit axis and its sketch
        # has no construction centerline (instead of opaque native -1).
        _check_revolve_axis_missing(operations, aliases)
        # FEAT-035: native receives the frozen hole-table row (fastener id, tap
        # drill, nominal, limit) instead of deriving any of it itself.
        from creo_mechdog import hole_standards

        operations = hole_standards.prepare(operations)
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
        # BUG-100: acceptance releases the submit lock before the spawned
        # runner acquires the channel; an accepted-but-unfinished job must
        # reject here instead of letting this one queue behind it. Everything
        # above is validation without side effects, so no partial state exists.
        holder = bridge.admission_holder()
        if holder:
            raise bridge.ToolkitBusy(holder=holder)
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
        job_id = uuid.uuid4().hex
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
            "write_back_snapshot": write_back_snapshot,
            "components": {sid: _request_view(source) for sid, source in components.items()},
            "template_file": str(template),
            "assertions": assertions or {},
            "timeout_seconds": effective_timeout,
            "timeout_source": timeout_source,
        }
        if loft_seed:
            request["loft_seed"] = loft_seed
        if region_adaptation:
            request["region_adaptation"] = region_adaptation
        if bspline_cut_adaptation:
            request["b_spline_cut_adaptation"] = bspline_cut_adaptation
        if mirror_adaptation:
            request["mirror_adaptation"] = mirror_adaptation
        if _symmetric_draft_adaptation:
            request["expansion_map"] = _symmetric_draft_adaptation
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
        if mirror_adaptation:
            manifest["mirror_adaptation"] = mirror_adaptation
        if _symmetric_draft_adaptation:
            manifest["expansion_map"] = _symmetric_draft_adaptation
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
        # FEAT-023: job.json above keeps the normalized operations; only the
        # returned receipt depends on response_detail.
        accepted = {**manifest, "model_name": model["model_name"], "revision": model["revision"]}
        return submission_receipts.project_receipt(accepted, detail)


def failed_model_status(request: dict, result: dict, model: dict) -> str:
    """Registry status after a failed native job (BUG-105).

    Only positive evidence keeps the model ready: a read-only job, a verified
    rollback, or the native executor's "no operation was dispatched" marker.
    Every other failure (partially dispatched plan, missing rollback evidence)
    stays ``failed`` and must be resolved through ``creo_reconcile_model``. A
    model without a checkpoint has nothing to fall back to and also fails.
    """
    from creo_mechdog.results.errors import is_preflight_guard_rejection

    if not model.get("part_file"):
        return "failed"
    if (
        request.get("readonly")
        or result.get("rollback_succeeded")
        or result.get("model_unchanged") is True
        or is_preflight_guard_rejection(result)
    ):
        return "ready"
    return "failed"


def run_generic_job(job_id: str, manifest: dict):
    directory = bridge.job_path(job_id)
    request = bridge.read_json(directory / "request.json")
    model = request["model"]
    path = model_path(model["model_id"])
    # BUG-149: a read-only plan can only inspect, so no failure of it may ever
    # leave the model in a state that needs reconciliation. ``admitted_status``
    # is the status admission proved (ready for an existing model); the job's
    # own outcome still records that the query did not deliver.
    readonly = request.get("readonly") is True
    admitted_status = model.get("status") or "ready"
    # Pre-job verified state snapshot for the bounded component change
    # summary, captured BEFORE the worker can mutate the control record, and
    # ONLY when the request actually targets components — plain part jobs
    # never touch the alias/inspection sidecars. A read failure is recorded
    # and later degrades the summary to status=unavailable; it never affects
    # the native run or the confirmed terminal state.
    prior_state = {"aliases": None, "inspection": None, "error": None}
    if any(op.get("op") in component_changes.CHANGE_OPS for op in request["operations"]):
        try:
            prior = model_registry.read_control(path)
        except (OSError, ValueError):
            # Seed/recovery fixtures may run without a persisted control
            # record; fall back to the request view (which may carry detail
            # references instead of payloads).
            prior = model
        try:
            prior_state["aliases"] = model_registry.aliases_of(prior)
            prior_state["inspection"] = model_registry.inspection_of(prior)
        except Exception as exc:  # noqa: BLE001 - summary-only read failure
            prior_state["error"] = exc
    result_aliases = None
    result_inspection = None
    result = None
    worker_started = False
    returncode = None
    try:
        with bridge.toolkit_lock(
            wait_seconds=120, operation="execute_plan", job_id=job_id, model_id=model["model_id"]
        ):
            try:
                manifest.update(
                    status="running",
                    stage="building_worker",
                    started_at=bridge.now(),
                    worker_started=False,
                )
                bridge.write_json(directory / "job.json", manifest)
                exe = bridge.build_native()
                manifest["stage"] = "executing_feature_plan"
                bridge.write_json(directory / "job.json", manifest)
                with (directory / "worker.log").open("wb") as log:
                    worker_started = True
                    manifest["worker_started"] = True
                    bridge.write_json(directory / "job.json", manifest)
                    returncode = _run_worker_with_watchdog(exe, directory, request, manifest, log)
                result_file = directory / "native_result.json"
                if not result_file.exists():
                    manifest.update(
                        status="unknown_outcome",
                        message=(
                            f"Native worker exited {returncode} without a result. The plan was "
                            "read-only, so nothing about the model changed and the model stays "
                            "reusable; only this query's result is unknown"
                            if readonly
                            else f"Native worker exited {returncode} without a result; inspect Creo before retrying"
                        ),
                    )
                    model["status"] = admitted_status if readonly else "unknown_outcome"
                else:
                    result = operation_results.annotate_native_result(
                        bridge.read_json(result_file),
                        readonly=request["readonly"],
                        inputs=request["operations"],
                        is_new_model=bool(request.get("new")),
                    )
                    # BUG-120/D4.4: a confirmed panel exit is the only result-side
                    # evidence that frees the session guard.
                    _retire_panel_guard_after_result(job_id, result)
                    # BUG-120/D5: a resident-panel run is only successful when its
                    # exit was observed and the product is this run's. The projection
                    # also downgrades a claimed tree completion.
                    from creo_mechdog import panel_receipt

                    panel_receipt.annotate(
                        result,
                        admission=request.get("panel_admission"),
                        inputs=request["operations"],
                        prior_inspection=prior_state.get("inspection"),
                        route=next(
                            (
                                op.get("creation_route")
                                for op in request["operations"]
                                if op.get("op") == "surface_loft"
                            ),
                            None,
                        ),
                    )
                    # FEAT-052: project the native recolor block into the
                    # stable result shape (missing fields stay unknown and are
                    # never fabricated).
                    from creo_mechdog import appearance

                    appearance.annotate_recolor(result)
                    # FEAT-058: publish the planar wall verdict (feature
                    # identity, dimension count, signed frame envelope) on the
                    # result the client polls, because the tool returns the
                    # queued job rather than the finished one.
                    from creo_mechdog import native_planar_wall

                    native_planar_wall.annotate_result(result)
                    # FEAT-039/W01: publish the endpoint weld receipt per sketch
                    # operation; it is computed from the requested geometry and
                    # never claims the kernel welded anything.
                    from creo_mechdog import endpoint_welding

                    endpoint_welding.annotate_result(result, request["operations"])
                    # Shared preview projection (T07): raw capture codes live on
                    # the result, a failed image stays a failed image, and the
                    # model save/revision outcome is never altered by it.
                    from creo_mechdog import preview

                    preview.apply_preview_projection(result, directory=directory)
                    # BUG-020: Creo writes <model>__out.log.N next to STEP/IGES
                    # output. Move only this job's log excerpts into
                    # output/diagnostics and report both lists.
                    from creo_mechdog import export_artifacts

                    export_artifacts.apply(result, directory, request["operations"])
                    if result.get("success") and any(
                        op.get("op") == "export" and op.get("format") == "native_bundle"
                        for op in request["operations"]
                    ):
                        from creo_mechdog.assembly_bundle import create_bundle

                        try:
                            result["native_bundle"] = create_bundle(
                                model,
                                result.get("inspection", {}),
                                directory / "output",
                                path / "output",
                            )
                        except (OSError, ValueError) as exc:
                            result["success"] = False
                            result["message"] = f"native_bundle failed: {exc}"
                    result_aliases = result.get("aliases")
                    result_inspection = result.get("inspection")
                    # Job manifests keep only summaries and controlled references;
                    # a repeated full-payload result would regrow the read budget
                    # problem inside job.json (BUG-077).
                    model_registry.split_job_result(result, directory)
                    manifest["result"] = result
                    if request.get("loft_seed"):
                        from creo_mechdog import seed_compatibility

                        evidence = seed_compatibility.observe_load(request, result, job_id)
                        result["seed_load_evidence"] = evidence
                        if isinstance(evidence, dict) and evidence.get("status") == "load_failed":
                            # Keep the native wording and add the seed identity,
                            # stage and session release behind it.
                            result["native_message"] = result.get("message")
                            result["message"] = seed_compatibility.load_failure_message(result)
                    if result.get("panel_execution_unconfirmed") is True:
                        # BUG-120: a panel can exit without confirming the
                        # requested operation, even if transport and save
                        # delivery look successful. Keep the reservation until
                        # a human reconciles the actual Creo model.
                        manifest.update(
                            status="unknown_outcome",
                            message=(
                                "Native panel exit and requested operation were not confirmed; "
                                "inspect Creo and the checkpoint before recovery"
                            ),
                        )
                        model["status"] = "unknown_outcome"
                    elif (
                        result.get("disconnect_code") not in (None, 0)
                        or result.get("delivery_complete") is False
                    ):
                        manifest.update(
                            status="unknown_outcome",
                            message=(
                                "Native finalization was not confirmed. The plan was read-only, "
                                "so the model itself is unchanged and stays reusable; only this "
                                "query's result is unknown"
                                if readonly
                                else "Native finalization was not confirmed; preserve saved files and inspect the checkpoint"
                            ),
                        )
                        model["status"] = admitted_status if readonly else "unknown_outcome"
                    elif returncode == 0 and result.get("success"):
                        if not request["readonly"] and not result.get(
                            "saved_file_reloaded_and_verified"
                        ):
                            raise RuntimeError("Saved model was not verified")
                        part = Path(result["part_file"])
                        if (
                            part.parent.resolve() != (path / "output").resolve()
                            or not part.is_file()
                        ):
                            raise RuntimeError("Unexpected native output file")
                        result["sha256"] = hashlib.sha256(part.read_bytes()).hexdigest()
                        if request["readonly"]:
                            model.update(status="ready", last_query_at=bridge.now())
                            # The result was split above; keep whichever live
                            # detail form exists under the last_live_* names.
                            model.pop("last_live_inspection", None)
                            model.pop("last_live_inspection_ref", None)
                            if "inspection" in result:
                                model["last_live_inspection"] = result["inspection"]
                            if "inspection_ref" in result:
                                model["last_live_inspection_ref"] = result["inspection_ref"]
                            if request.get("write_back_snapshot") is True:
                                expected_sha = model.get("part_sha256")
                                if (
                                    isinstance(expected_sha, str)
                                    and expected_sha
                                    and expected_sha == result.get("sha256")
                                ):
                                    live_payload = (
                                        result_inspection
                                        if isinstance(result_inspection, dict) and result_inspection
                                        else None
                                    )
                                    if live_payload is not None or "inspection_ref" in result:
                                        model.pop("inspection", None)
                                        model.pop("inspection_ref", None)
                                        model.pop("inspection_summary", None)
                                        if live_payload is not None:
                                            model["inspection"] = live_payload
                                        else:
                                            model["inspection_ref"] = result["inspection_ref"]
                                            if "inspection_summary" in result:
                                                model["inspection_summary"] = result[
                                                    "inspection_summary"
                                                ]
                                        refreshed_at = bridge.now()
                                        model["snapshot_source"] = "refresh_verified"
                                        model["snapshot_refreshed_at"] = refreshed_at
                                        result["snapshot_write_back"] = {
                                            "applied": True,
                                            "revision": model["revision"],
                                            "part_sha256": model["part_sha256"],
                                            "refreshed_at": refreshed_at,
                                        }
                                    else:
                                        result["snapshot_write_back"] = {
                                            "applied": False,
                                            "reason": "live_inspection_unavailable",
                                        }
                                else:
                                    result["snapshot_write_back"] = {
                                        "applied": False,
                                        "reason": "part_sha256_mismatch_or_missing",
                                    }
                        else:
                            model["revision"] += 1
                            model.pop("snapshot_source", None)
                            model.pop("snapshot_refreshed_at", None)
                            model.update(
                                status="ready",
                                part_file=result["part_file"],
                                part_sha256=result["sha256"],
                                updated_at=bridge.now(),
                                last_job=job_id,
                            )
                            # Detail references come straight from the split
                            # result; stale legacy inline keys never survive an
                            # edit (BUG-077).
                            for key in model_registry.DETAIL_KEYS:
                                model.pop(key, None)
                                model.pop(f"{key}_ref", None)
                            for key in (
                                "aliases",
                                "aliases_ref",
                                "inspection",
                                "inspection_ref",
                                "inspection_summary",
                            ):
                                if key in result:
                                    model[key] = result[key]
                            # Deleted-label tombstones and the intentional
                            # suppression set are part of the model identity;
                            # a failed job never rewrites them.
                            feature_state.apply_result(model, result)
                        manifest.update(
                            status="succeeded",
                            stage="verified",
                            message="General feature plan completed",
                            revision=model["revision"],
                        )
                        from creo_mechdog.capability_pages import record_session_verified_ops

                        record_session_verified_ops(
                            [
                                str(op.get("op"))
                                for op in (request.get("operations") or ())
                                if isinstance(op, dict) and op.get("op")
                            ],
                            persist=True,
                        )
                    else:
                        from creo_mechdog.reconciliation import admission_failure_message

                        model["status"] = failed_model_status(request, result, model)
                        native_message = result.get(
                            "message", f"Toolkit code {result.get('toolkit_code')}"
                        )
                        hinted = admission_failure_message(native_message)
                        loft_arc_diags = _loft_arc_failure_diagnostics(request)
                        if loft_arc_diags:
                            result["loft_arc_diagnostics"] = loft_arc_diags
                            summary_items = "; ".join(
                                f"section '{d['section']}' arc '{d['entity']}' "
                                f"(sweep={d['resolved_sweep_deg']:.1f} deg, dir={d['dir']})"
                                for d in loft_arc_diags[:4]
                            )
                            hinted = (
                                f"{hinted} Large-sweep arc(s) detected in loft section(s): "
                                f"{summary_items}. Verify dir=-1 vs dir=1 or swap "
                                "start_angle/end_angle if a shorter arc was intended."
                            )
                        if hinted != native_message:
                            result["native_message"] = native_message
                            result["message"] = hinted
                        fail_update: dict[str, object] = {"status": "failed", "message": hinted}
                        if isinstance(result.get("error_code"), str) and result["error_code"]:
                            fail_update["error_code"] = result["error_code"]
                        if isinstance(result.get("guard"), dict):
                            fail_update["guard"] = result["guard"]
                        manifest.update(**fail_update)
            except subprocess.TimeoutExpired:
                budget = job_timeout_seconds(request)
                manifest.update(
                    status="unknown_outcome" if worker_started else "failed",
                    message=(
                        f"Native worker exceeded its {budget}s budget. The plan was read-only, so "
                        "nothing about the model changed and the model stays reusable; only this "
                        "query's result is unknown. A larger timeout_seconds only raises the "
                        "upper bound of a future attempt; it is not a completion estimate"
                        if readonly
                        else f"Native worker exceeded its {budget}s budget; inspect Creo and the "
                        "native checkpoint before retrying. A larger timeout_seconds only "
                        "raises the upper bound of a future attempt; it is not a completion "
                        "estimate and never proves this attempt finished"
                    )
                    if worker_started
                    else f"Native build exceeded its {budget}s subprocess budget; inspect build logs. No native modeling worker started.",
                )
                model["status"] = (
                    admitted_status
                    if readonly
                    else "unknown_outcome"
                    if worker_started
                    else ("ready" if model.get("part_file") else "failed")
                )
            except WorkerStalled as exc:
                # BUG-131: a silent worker is killed and reported as unknown; the
                # watchdog evidence (budget, silent seconds, log bytes) already
                # rides on the manifest so the stall is visible while polling.
                manifest.update(status="unknown_outcome", message=str(exc))
                model["status"] = admitted_status if readonly else "unknown_outcome"
            except Exception as exc:
                manifest.update(
                    status="unknown_outcome" if worker_started else "failed", message=str(exc)
                )
                model["status"] = (
                    admitted_status
                    if readonly
                    else "unknown_outcome"
                    if worker_started
                    else ("ready" if model.get("part_file") else "failed")
                )
            # A killed helper or a saved checkpoint is not a confirmed operation outcome.
            # BUG-149: a read-only job has no model outcome to be uncertain about, so
            # it never keeps the reservation even when its own result is unknown.
            model["pending_job"] = (
                job_id if manifest["status"] == "unknown_outcome" and not readonly else None
            )
            model["last_job"] = job_id
            bridge.apply_terminal_stage(manifest)
            bridge.note_native_outcome(manifest)
            bridge.record_host_release(manifest)
            bridge.record_surface_loft_runtime(manifest)
            model_registry.write_model(path, model)
    except bridge.ToolkitBusy as exc:
        # No worker ran. Never rewrite a model while another owner holds the channel.
        manifest.update(
            status="failed",
            message=str(exc),
            busy=exc.payload,
            recovery_required="Model reservation retained; inspect before recovery",
        )
        if readonly:
            # BUG-149: the holder is another model's job (this model's reservation
            # refuses a second submission), and this job never dispatched anything,
            # so retiring its own read-only reservation cannot clobber the holder.
            manifest["readonly_release"] = _release_readonly_reservation(job_id, manifest, request)
            if manifest["readonly_release"].get("released"):
                manifest["recovery_required"] = (
                    "None: the plan was read-only and never dispatched, so its reservation "
                    "was retired"
                )
    # The summary is auxiliary: it rides on the confirmed terminal state and
    # native evidence, and a summary failure must never rewrite that state or
    # leave a persisted job stuck in running. All reads that exist ONLY for
    # the summary are failure-isolated; sidecar failures or read-budget
    # errors degrade to component_changes.status=unavailable.
    try:
        summary = _component_summary(
            request,
            manifest,
            result,
            worker_started,
            result_aliases,
            result_inspection,
            prior_state,
        )
    except Exception as exc:  # noqa: BLE001 - auxiliary path, state stays authoritative
        summary = component_changes.unavailable(exc)
    if summary is not None:
        manifest["component_changes"] = summary
    # BUG-114: publish the scoped terminal effect (managed model, component
    # bindings, external outputs) on the same result the client polls. The
    # three verdicts come from the shared decision table; the job terminal
    # status, per-operation execution statuses and the legacy rollback fields
    # are never rewritten.
    if isinstance(result, dict) and manifest["status"] in ("failed", "unknown_outcome"):
        from creo_mechdog import terminal_effect

        terminal_effect.apply_to_result(
            result,
            job_status=manifest["status"],
            is_new_model=bool(request.get("new")),
            checkpoint_present=_checkpoint_present(request),
            operations=request["operations"],
        )
    manifest["finished_at"] = bridge.now()
    bridge.write_json(directory / "job.json", manifest)


def _loft_arc_failure_diagnostics(request: dict) -> list[dict]:
    """BUG-254: scan loft / loft_seed / seed_binding section sketches for >180 deg arcs on failure."""
    ops = request.get("operations")
    if not isinstance(ops, list):
        return []
    section_labels: list[str] = []
    for seed_key in ("loft_seed", "seed_binding"):
        seed_info = request.get(seed_key)
        if isinstance(seed_info, dict) and isinstance(seed_info.get("sections"), list):
            section_labels.extend(str(s) for s in seed_info["sections"] if isinstance(s, str))
    for op in ops:
        if isinstance(op, dict) and op.get("op") in ("loft", "surface_loft"):
            for s in op.get("sections") or ():
                if isinstance(s, str):
                    section_labels.append(s)
                elif isinstance(s, dict) and isinstance(s.get("label"), str):
                    section_labels.append(s["label"])
    if not section_labels:
        return []
    label_set = set(section_labels)
    section_order = {lbl: idx for idx, lbl in enumerate(section_labels)}
    diags: list[dict] = []
    for op in ops:
        if not isinstance(op, dict) or op.get("op") != "sketch":
            continue
        lbl = op.get("label")
        if not isinstance(lbl, str) or lbl not in label_set:
            continue
        for idx, ent in enumerate(op.get("entities") or ()):
            if not isinstance(ent, dict) or ent.get("type") != "arc":
                continue
            sa = ent.get("start_angle")
            ea = ent.get("end_angle")
            if not isinstance(sa, (int, float)) or not isinstance(ea, (int, float)):
                continue
            d = int(ent.get("dir", 1))
            sweep = (float(ea) - float(sa)) % 360.0 if d >= 0 else (float(sa) - float(ea)) % 360.0
            if sweep <= 1e-12:
                sweep = 360.0
            if sweep > 180.0 + 1e-6:
                diags.append(
                    {
                        "section_index": section_order.get(lbl, -1),
                        "section": lbl,
                        "entity": str(ent.get("name") or f"arc_{idx}"),
                        "dir": d,
                        "start_angle": float(sa),
                        "end_angle": float(ea),
                        "resolved_sweep_deg": round(sweep, 6),
                    }
                )
    return diags
