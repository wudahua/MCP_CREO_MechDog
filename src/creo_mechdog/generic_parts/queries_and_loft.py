"""Read-only model queries, measurements and seed-loft entrypoints (DEV-142)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _gb():
    from creo_mechdog import generic_bridge

    return generic_bridge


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
    from creo_mechdog import query_index

    all_summaries = query_index.load_model_summaries(_gb().MODELS, _gb().bridge.read_json)
    models = []
    for summary in all_summaries:
        archived = summary.get("archived") is True
        if archived_only:
            keep = archived
        else:
            keep = (status is None or summary.get("status") == status) and (
                include_archived or not archived
            )
        if keep:
            models.append(summary)
    response = _gb().list_page(
        models,
        _gb().model_info,
        detail,
        limit,
        cursor,
        status=status,
        include_archived=include_archived,
    )
    if detail != "full" and isinstance(response.get("models"), list):
        response["models"] = [_gb().copy.deepcopy(item) for item in response["models"]]
    return response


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
    return _gb()._mass_properties_receipt(
        model_id, density_g_cm3, _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
    )


def _mass_properties_receipt(
    model_id: str, density_g_cm3: float | None, wait_seconds: float
) -> dict:
    """Submit one read-only mass job and return its normalized receipt."""
    from creo_mechdog.mass_properties import normalize_mass_properties

    operation: dict = {"op": "mass_properties"}
    if density_g_cm3 is not None:
        operation["density_g_cm3"] = float(density_g_cm3)
    accepted = _gb().submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = _gb().time.monotonic() + wait_seconds
    record: dict = {}
    while True:
        path = _gb().bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = _gb().bridge.read_json(path)
            if record.get("status") in _gb()._MASS_PROPERTIES_TERMINAL:
                break
        if _gb().time.monotonic() > deadline:
            raise _gb().MassPropertiesTimeout(f"Mass properties query did not finish: job {job_id}")
        _gb().time.sleep(0.25)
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
    time_budget_seconds: float = _gb().MASS_PROPERTIES_BATCH_BUDGET_SECONDS,
) -> dict:
    """FEAT-073: bounded read-only mass properties for several models.

    The models are read serially, one job each, on the single Toolkit channel.
    Every item keeps its own receipt, so one invalid id, one failed model or one
    query that never finishes cannot erase the readings already taken and cannot
    turn a partial answer into a silent success (``all_succeeded`` stays false).
    A busy channel or a timeout stops new items: the rest are reported as
    ``skipped`` with that reason instead of queueing behind an occupied channel.
    """
    ids = _gb()._batch_model_ids(model_ids)
    budget = _gb()._batch_budget(time_budget_seconds)
    started = _gb().time.monotonic()
    deadline = started + budget
    items: list[dict] = []
    stop_reason: str | None = None
    for model_id in ids:
        remaining = deadline - _gb().time.monotonic()
        if stop_reason is None and remaining < _gb().MASS_PROPERTIES_BATCH_MIN_ITEM_SECONDS:
            stop_reason = "time_budget_exhausted"
        if stop_reason is not None:
            items.append({"model_id": model_id, "status": "skipped", "reason": stop_reason})
            continue
        wait_seconds = min(_gb().MASS_PROPERTIES_TIMEOUT_SECONDS, remaining)
        try:
            receipt = _gb()._mass_properties_receipt(model_id, density_g_cm3, wait_seconds)
        except _gb().bridge.ToolkitBusy as error:
            stop_reason = "toolkit_busy"
            items.append(
                _gb()._batch_failure(
                    model_id,
                    "toolkit_busy",
                    error,
                    blocking_job_id=error.payload.get("blocking_job_id"),
                )
            )
        except _gb().MassPropertiesTimeout as error:
            # A cut-short wait leaves the job running; only report it as the
            # item's own timeout when the whole per-item budget was available.
            stop_reason = (
                "timeout"
                if wait_seconds >= _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
                else "time_budget_exhausted"
            )
            items.append(_gb()._batch_failure(model_id, "timeout", error))
        except (ValueError, OSError, RuntimeError) as error:
            kind = "invalid_request" if isinstance(error, ValueError) else "query_failed"
            items.append(_gb()._batch_failure(model_id, kind, error))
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
        "elapsed_seconds": round(_gb().time.monotonic() - started, 3),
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
    accepted = _gb().submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = _gb().time.monotonic() + _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = _gb().bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = _gb().bridge.read_json(path)
            if record.get("status") in _gb()._MASS_PROPERTIES_TERMINAL:
                break
        if _gb().time.monotonic() > deadline:
            raise RuntimeError(f"Surface group measurement did not finish: job {job_id}")
        _gb().time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Surface group measurement failed: job {job_id}"
        raise _gb().SurfaceGroupMeasurementFailed(
            _gb().operation_results.surface_group_failure_payload(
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
    raise _gb().SurfaceGroupMeasurementFailed(
        _gb().operation_results.surface_group_failure_payload(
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
    accepted = _gb().submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = _gb().time.monotonic() + _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = _gb().bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = _gb().bridge.read_json(path)
            if record.get("status") in _gb()._MASS_PROPERTIES_TERMINAL:
                break
        if _gb().time.monotonic() > deadline:
            raise RuntimeError(f"Surface curvature analysis did not finish: job {job_id}")
        _gb().time.sleep(0.25)
    if record.get("status") != "succeeded":
        message = record.get("message") or f"Surface curvature analysis failed: job {job_id}"
        raise RuntimeError(str(message))
    for entry in (record.get("result") or {}).get("operations") or []:
        if isinstance(entry, dict) and entry.get("op") == "surface_curvature":
            return _gb().operation_results.surface_curvature_readout(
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
    curvature_tolerance_per_mm: float = 0.005,
    relative_epsilon_per_mm: float = 1e-9,
    pull_direction: list[float] | None = None,
    draft_tolerance_deg: float = 0.0,
    wall_thickness_mm: float = 2.5,
    curvature_epsilon_per_mm: float = 1e-9,
    shared_edge: dict[str, Any] | None = None,
    seam_plane: dict[str, Any] | None = None,
    seam_faces: list[dict[str, Any]] | None = None,
    seam_quilt: dict[str, Any] | None = None,
    queries: list[dict] | None = None,
) -> dict:
    """FEAT-099/270: read-only two-edge seam G1/G2 and face smoothness check."""
    operation: dict = {
        "op": "surface_quality_inspect",
        "edge_samples": int(edge_samples),
        "tolerance_mm": float(tolerance_mm),
        "gap_search_mm": float(gap_search_mm),
        "angle_tolerance_deg": float(angle_tolerance_deg),
        "smoothness_density": int(smoothness_density),
        "curvature_jump_threshold_per_mm": float(curvature_jump_threshold_per_mm),
        "curvature_relative_factor": float(curvature_relative_factor),
        "curvature_tolerance_per_mm": float(curvature_tolerance_per_mm),
        "relative_epsilon_per_mm": float(relative_epsilon_per_mm),
        "draft_tolerance_deg": float(draft_tolerance_deg),
        "wall_thickness_mm": float(wall_thickness_mm),
        "curvature_epsilon_per_mm": float(curvature_epsilon_per_mm),
    }
    for key, value in dict(
        shared_edge=shared_edge,
        seam_plane=seam_plane,
        seam_faces=seam_faces,
        seam_quilt=seam_quilt,
        queries=queries,
    ).items():
        if value is not None:
            operation[key] = value
    if pull_direction is not None:
        operation["pull_direction"] = list(pull_direction)
    if edges is not None:
        operation["edges"] = edges
    if faces is not None:
        operation["faces"] = faces
    accepted = _gb().submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = _gb().time.monotonic() + _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = _gb().bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = _gb().bridge.read_json(path)
            if record.get("status") in _gb()._MASS_PROPERTIES_TERMINAL:
                break
        if _gb().time.monotonic() > deadline:
            raise RuntimeError(f"Surface quality inspection did not finish: job {job_id}")
        _gb().time.sleep(0.25)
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
            if "evaluations" in entry:
                payload["evaluations"] = entry["evaluations"]
            if "seam" in entry:
                payload["seam"] = entry["seam"]
            if "smoothness" in entry:
                payload["smoothness"] = entry["smoothness"]
            return _gb().operation_results.surface_quality_readout(payload, include_samples)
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
            _gb()._edge_nearest_reference(ref, index) for index, ref in enumerate(edges)
        ]
    if max_distance_mm is not None:
        operation["max_distance_mm"] = max_distance_mm
    accepted = _gb().submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = _gb().time.monotonic() + _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = _gb().bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = _gb().bridge.read_json(path)
            if record.get("status") in _gb()._MASS_PROPERTIES_TERMINAL:
                break
        if _gb().time.monotonic() > deadline:
            raise RuntimeError(f"Edge nearest-point measurement did not finish: job {job_id}")
        _gb().time.sleep(0.25)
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
    accepted = _gb().submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = _gb().time.monotonic() + _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = _gb().bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = _gb().bridge.read_json(path)
            if record.get("status") in _gb()._MASS_PROPERTIES_TERMINAL:
                break
        if _gb().time.monotonic() > deadline:
            raise RuntimeError(f"Point probe did not finish: job {job_id}")
        _gb().time.sleep(0.25)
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
    pairs: list[dict] | None = None,
) -> dict:
    """BUG-276: read-only native assembly solid interference check.

    Runs ``check_interference`` (``ProFitGlobalinterferenceCompute``) as a
    read-only job on the single Toolkit channel without mutating the assembly,
    bumping revision, saving/reloading, or rasterizing a preview.
    """
    model = _gb().model_info(model_id)
    if model.get("model_type") != "assembly":
        raise ValueError("Assembly model required")
    operation: dict = {
        "op": "check_interference",
        "include_subassemblies": bool(include_subassemblies),
        **({"pairs": pairs} if pairs is not None else {}),
    }
    accepted = _gb().submit([operation], model_id=model_id, readonly=True)
    job_id = accepted["job_id"]
    deadline = _gb().time.monotonic() + _gb().MASS_PROPERTIES_TIMEOUT_SECONDS
    record: dict = {}
    while True:
        path = _gb().bridge.job_path(job_id) / "job.json"
        if path.exists():
            record = _gb().bridge.read_json(path)
            if record.get("status") in _gb()._MASS_PROPERTIES_TERMINAL:
                break
        if _gb().time.monotonic() > deadline:
            raise RuntimeError(f"Interference check did not finish: job {job_id}")
        _gb().time.sleep(0.25)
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
                "clearances",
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
    fields: list[str] | None = None,
    include_summary: bool = True,
    include_geometry_ids: bool = False,
) -> dict:
    return _gb().inspect_page(
        _gb().model_info(model_id),
        detail,
        section,
        limit,
        cursor,
        near=near,
        max_distance_mm=max_distance_mm,
        label=label,
        surface_filter=surface_filter,
        include_extent=include_extent,
        fields=fields,
        include_summary=include_summary,
        include_geometry_ids=include_geometry_ids,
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
    for alias in _gb().model_registry.aliases_of(source).values():
        child = alias.get("source_model_id")
        if child:
            result.update(_gb().component_graph(_gb().model_info(child), target_id, seen))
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
    replace_if_exists: bool = False,
) -> dict:
    """Create a new part by rebinding a native Blend seed with matching section count."""
    sections = _gb().validate_operations(sections)
    if not 2 <= len(sections) <= 20 or any(
        s["op"] not in ("sketch", "airfoil_sketch") for s in sections
    ):
        raise ValueError("Between 2 and 20 sketch operations are required")
    valid_planes = {"XY", "YZ", "XZ"}
    section_planes = {s.get("plane") for s in sections if isinstance(s.get("plane"), str)}
    if (
        any(not isinstance(s.get("plane"), str) or s["plane"] not in valid_planes for s in sections)
        or len(section_planes) != 1
        or any(a["offset"] >= b["offset"] for a, b in zip(sections, sections[1:]))
    ):
        raise ValueError(
            "This workflow requires parallel sketches on the same principal plane "
            "('XY', 'YZ', or 'XZ') with strictly increasing offsets"
        )
    section_plane = next(iter(section_planes))
    from creo_mechdog import airfoil, endpoint_welding
    from creo_mechdog.profile_checks import closed_profile
    from creo_mechdog.profile_diagnostics import (
        CLOSURE_TOLERANCE_MM as profile_CLOSURE_TOLERANCE_MM,
    )

    # BUG-228: run endpoint snapping / weld eligibility on a scratch copy before
    # checking closure so snap_endpoints=true and endpoint_policy='weld' actually
    # take effect in creo_new_loft_part preflight (previously closed_profile ran
    # on raw un-snapped entities before submit() called prepare_operations).
    checked_sections = endpoint_welding.prepare_operations(_gb().copy.deepcopy(sections))
    for section in checked_sections:
        for warning in section.get("sketch_warnings") or []:
            code = warning.get("code")
            if code in ("SKETCH_SELF_INTERSECTION", "SKETCH_CONTOUR_INTERSECTION"):
                ent_list = warning.get("entities") or []
                ent_text = f" ({', '.join(str(e) for e in ent_list)})" if ent_list else ""
                raise ValueError(
                    f"Section {section['label']}: {code}{ent_text} — solid Blend sections "
                    "must be simple non-self-intersecting closed loops (a self-intersecting "
                    "section leaves the seed Blend unregenerated). suggested_fix: fix "
                    "crossing segments/arc directions, or for thin U-shaped/hairpin closed "
                    "bands wrapping a sharp tip, split into two separate single-side "
                    "closed-band loft parts (e.g. port and starboard)."
                )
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
    binding = (
        _gb()
        .LoftOp.model_validate(
            {
                "op": "loft",
                "label": label,
                "sections": [s["label"] for s in sections],
                "interpolation": interpolation,
            }
        )
        .model_dump()
    )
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
        or not _gb().re.fullmatch(r"[A-Za-z0-9_]{1,31}\.prt(?:\.\d+)?", source.name, _gb().re.I)
    ):
        raise ValueError("seed_file must be an absolute path to a native .prt or .prt.N file")
    binding = {
        "label": label,
        "sections": binding["sections"],
        "feature_id": seed_feature_id,
        "source_file": str(source.resolve()),
        "interpolation": binding["interpolation"],
        "section_plane": section_plane,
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
    result = _gb().submit(
        sections,
        model_name=model_name,
        assertions=assertions,
        loft_seed=binding,
        response_detail=response_detail,
        replace_if_exists=replace_if_exists,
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
