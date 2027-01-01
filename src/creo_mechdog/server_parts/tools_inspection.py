"""Measurement, model inspection and save/export tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog import model_archive
from creo_mechdog.server_parts.base import CREATE, READ
from creo_mechdog.sheetmetal import project_wall_contour
from creo_mechdog.stl_inspection import inspect_stl


async def creo_get_mass_properties(
    model_id: str, density_g_cm3: float | None = None
) -> dict[str, Any]:
    """Read the model's own mass properties (volume, area, mass, density, centres).

    Volume, surface area and the geometric centre come from the model geometry;
    the centre of volume is measured with unit density, so an assembly whose
    components carry different densities reports it separately from the mass
    centre. Mass uses the density of the model's material when that material
    carries one; otherwise pass density_g_cm3 for an explicit what-if and the
    receipt reports density_source=request. With neither, mass is null with a
    hint - it is never filled in from an assumed density. mass_g is grams and
    density_g_cm3 is g/cm3; mass_value_unit is always g. native_mass_unit and
    the compatibility mass_unit field name the model unit; only g/kg/tonne are
    converted. mass_source is native, computed_from_density or none. Centroids
    are reported in center_of_mass_mm / center_of_volume_mm (unlike
    creo_inspect_model which reports center_of_gravity in model units). When a
    density is active, inertia.unit is 'g*mm^2'; without density, inertia.unit
    is 'mm^5' (unit-density geometric inertia, matching creo_inspect_model;
    numerical values differ by density_g_cm3 / 1000). The
    returned job_id identifies the finished execution record; this synchronous
    call needs no polling.
    When mass is null, mass_unavailable_reason names the broken link
    (no_density, unsupported_mass_unit, material_density_unavailable,
    material_query_failed, volume_unavailable). A part publishes material
    {name, material_code, density_mass, density_g_cm3, density_query_code,
    length_unit, mass_unit} as the kernel reports it, so "a material is
    assigned" is checkable and material_density_unavailable names the zero or
    unreadable density it found (for example the PTC_SYSTEM_MTRL_PROPS
    placeholder).
    Parts and assemblies are supported. For an assembly, mass is only reported
    when a read-only occurrence scan proves every active component has a
    material and resolved; otherwise the reason is component_material_missing,
    component_unavailable, component_scan_incomplete or no_components, and the
    component_scan block lists the occurrence paths. Suppressed components are
    skipped as Creo skips them. component_materials lists one bounded record per
    occurrence ({occurrence_path, model_name, state, material}; at most 256,
    components_truncated marks a longer tree) and missing_material lists the
    occurrences with no assigned material, so an assembly-level density failure
    names the components. An assembly built from mixed materials reports
    density_g_cm3 as total mass over total volume with
    density_is_effective_average=true; it is not a component material density.
    For several models use creo_get_mass_properties_batch, which keeps one
    receipt per model and bounds the whole call.
    """
    return await _facade.invoke(general.get_mass_properties, model_id, density_g_cm3)


async def creo_get_mass_properties_batch(
    model_ids: Annotated[list[str], Field(min_length=1, max_length=16)],
    density_g_cm3: float | None = None,
    time_budget_seconds: Annotated[int, Field(ge=10, le=600)] = 180,
) -> dict[str, Any]:
    """Read mass properties for up to 16 models in one bounded, serial call.

    Each model is read with its own read-only job on the single Toolkit channel,
    one after another; this tool adds no native concurrency. Every item keeps
    the same receipt fields as creo_get_mass_properties plus status=succeeded,
    so a caller parses one shape. A single item that fails does not cancel the
    others: invalid model ids give error_kind=invalid_request, a failed native
    query gives query_failed, and each failed item carries its error text and
    blocking_job_id (null unless the channel was busy). An occupied channel or a
    query that overruns its wait stops new items, and the remaining ones are
    returned as status=skipped with reason=toolkit_busy, timeout or
    time_budget_exhausted. requested/succeeded/failed/skipped count every item
    and all_succeeded is true only when every requested model was read. The
    density_g_cm3 fallback applies to every item that has no usable material
    density; each receipt still reports its own density_source. Read-only: no
    revision or source file changes. Prefer creo_get_mass_properties for a
    single model.
    """
    return await _facade.invoke(
        general.get_mass_properties_batch, model_ids, density_g_cm3, time_budget_seconds
    )


async def creo_measure_surface_group(
    model_id: str,
    references: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=8)],
    tolerance_mm: float = 0.01,
    gap_search_mm: float = 1.0,
) -> dict[str, Any]:
    """Measure a surface group's real boundary: open edges, seam gap and overlap.

    references is one or more quilts ({kind:'quilt',id:N} or
    {kind:'quilt_feature',label:...}); every member face of every quilt is part
    of the group. The measurement is read-only: it writes nothing and does not
    change the revision. group.state is 'closed', 'open', 'micro_gap' or
    'overlap' and describes the member seams; group.boundary_closed says whether
    the group boundary itself is a closed shell (open_edges == 0). tolerance_mm
    (0.01 by default) is the join/flush tolerance; gap_search_mm (1 mm by
    default) bounds which boundary-to-boundary distance still counts as a seam
    gap. Each value has its own status: an unmeasurable value is null with a
    reason, never 0. overlap_area_mm2 is an estimate from the kernel's face
    tessellation, not a boolean intersection. If the boundary cannot be visited
    the call returns a structured isError payload carrying job_id, model_id,
    status, group.state_reason (for example contour_edge_visit_failed) and a
    re-read hint instead of a bare message.

    group.open_edge_records lists the open boundary edges themselves (FEAT-065
    T1b, live-verified on Creo 12.4.0.0): edge_id, surface_id, quilt_id,
    length_mm, endpoints_mm [[x,y,z],[x,y,z]], midpoint_mm [x,y,z], surface
    normal [nx,ny,nz] at the midpoint, and inward_direction [ix,iy,iz] (the
    unit vector tangent to the face pointing from the edge into the material).
    This is where a quilt
    edge id for creo_surface_loft {kind:'edge',id:N} comes from, since
    creo_inspect_model lists solid edges only; pick the edge by its endpoints. At most 32 records
    are listed; open_edge_records_total always equals open_edges and
    open_edge_records_truncated=true means some were left out, so measure fewer
    quilts to see the rest. An unknown unit scale keeps length_mm/endpoints_mm
    null while the ids stay listed.
    """
    return await _facade.invoke(
        general.measure_surface_group, model_id, references, tolerance_mm, gap_search_mm
    )


async def creo_measure_surface_curvature(
    model_id: str,
    target: dict[str, Any],
    faces: Annotated[list[Any], Field(min_length=1, max_length=2)],
    samples_per_direction: int = 12,
    include_samples: bool = False,
) -> dict[str, Any]:
    """Analyse principal curvature and G1 numerically (read-only).

    Creo Toolkit has no zebra-stripe or curvature-comb visualization API, so
    this tool returns the equivalent numbers instead of an image. target is one
    quilt ({kind:'quilt',id:N} or {kind:'quilt_feature',label:...}). faces names
    one or two member faces, each as {kind:'surface',id:N} or a zero-based member
    index; two faces add the shared-edge G1 analysis. samples_per_direction is
    the UV raster density per direction (5..50, default 12). A merged quilt can
    be retrimmed to fewer faces, so read face_count from creo_inspect_model
    before asking for a second member index.

    For every sample inside the trimmed face the receipt reports u/v, the
    maximum and minimum principal curvature (1/mm), their radii (mm) and
    principal directions. summary carries max_abs_curvature_per_mm and
    min_curvature_radius_mm with sample/failure counts. The per-sample rows are
    omitted by default because a 12x12 grid exceeds the MCP result budget; the
    response carries samples_included=false, omitted_sample_count and a note,
    and include_samples=true returns every point. The full rows always remain in
    the read-only job record. With two faces, g1_max_angle_deg is the maximum
    normal angle across the shared edge and g1_points carries the per-sample
    angles; g1_threshold_deg is 0.5 and within_g1 is only a marker, never a
    replacement for the measured angle. Each value has its own status: a failed
    query is a null value with a reason, never 0, and an unknown unit scale
    keeps 1/mm and mm values null. The query changes nothing and does not
    advance the revision.
    """
    return await _facade.invoke(
        general.measure_surface_curvature,
        model_id,
        target,
        faces,
        samples_per_direction,
        include_samples,
    )


async def creo_measure_edge_nearest(
    model_id: str,
    point: Annotated[list[float], Field(min_length=3, max_length=3)],
    edges: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=64)] | None = None,
    limit: int = 8,
    max_distance_mm: float | None = None,
    samples: int = 64,
    local_minima_limit: int = 4,
) -> dict[str, Any]:
    """Measure the exact nearest point on edges for one point (read-only).

    creo_inspect_model(near=...) ranks edges from the stored 64-point polyline
    and never connects to Creo; this tool is the explicit single-channel job
    that measures the live kernel curve. Use it to confirm a spline edge the
    polyline picked, to resolve two near-equal candidates, or when the distance
    must be exact rather than an upper bound. point is [x, y, z] in mm (the
    parameter is named point). edges is an optional list (max 64) whose items
    are {kind:'edge',id:N}; a bare integer N or {id:N} is lifted to that shape,
    and anything else (another kind, a fractional, string or boolean id, extra
    keys, a repeated id) is refused before a job exists instead of being
    rewritten into a different edge reference. Omitted, every edge of the
    active bodies is measured (native budget 1024, edge_budget_exhausted tells
    when that cap hit). limit (1..64) bounds the emitted edges, not the scan;
    max_distance_mm drops farther edges. samples (8..512, default 64) is the
    coarse bracket density before refinement. local_minima_limit (1..16) bounds
    the listed minima per edge.

    The search is exact only inside the basins it finds. Each edge is evaluated
    at samples+1 uniformly spaced parameters and every sampled local minimum
    of the distance gets its own refined bracket, so a closer point whose
    narrow basin lies between two descending samples of a complex spline is
    missed; local_minima lists the minima that were found (at most
    local_minima_limit per edge), not a guarantee that none was skipped. Raise
    samples for wiggly edges, and compare polyline_distance_mm, the endpoints
    and neighbouring edges before acting on a ranking.

    Edges come back sorted by exact distance_mm. Each carries nearest_point_mm,
    the normalized parameter and the method that produced it: golden_section,
    newton_polish (kernel derivatives) or kernel_param_eval (ProEdgeParamEval
    beat the search). local_minima lists every distinct stationary point found,
    so a point inside a U-shaped spline or between two edges shows both
    candidates with their distances instead of one silently chosen answer.
    endpoints carry parameter 0 and 1 with their distances, which is where a
    query beyond the end of an edge lands. polyline_distance_mm is what the
    snapshot would have answered and polyline_overestimate_mm is the gap.
    kernel_param_eval keeps the kernel's own code/parameter/distance separate
    so a disagreement with the refined search stays visible. A failed edge is
    listed under failed with its reason and code, never as a zero distance; an
    unknown unit scale keeps every mm value null. The query changes nothing and
    does not advance the revision.
    """
    return await _facade.invoke(
        general.measure_edge_nearest,
        model_id,
        point,
        edges,
        limit,
        max_distance_mm,
        samples,
        local_minima_limit,
    )


async def creo_probe_points(
    model_id: str,
    points: Annotated[list[list[float]], Field(min_length=1, max_length=64)],
    direction: Annotated[
        list[float] | None,
        Field(
            default=None,
            description=(
                "Optional [dx, dy, dz] ray direction vector. When provided, each point result "
                "includes signed ray_hits_mm and material_intervals_mm [[t0, t1], ...] measured as "
                "signed offsets along the unit direction from point_mm (NOT global coordinates), "
                "plus interval_origin_mm and material_intervals_world_mm [{start_mm, end_mm, offset_mm, length_mm}]."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Probe whether 3D points (mm) lie inside the active solid and optionally find material intervals along a ray (read-only).

    Uses Creo's ProSolidRayIntersectionCompute against active solid body surfaces
    (excluding datum planes and open quilts). Three non-axis-aligned rays vote on
    inside_solid and on_boundary for each point. Pass direction=[dx, dy, dz] to
    measure exact signed material_intervals_mm along a planned cut or drill axis
    without submitting trial cuts. Read-only: writes nothing and does not advance
    the revision.
    """
    return await _facade.invoke(general.probe_points, model_id, points, direction)


async def creo_inspect_surface_quality(
    model_id: str,
    edges: Annotated[list[dict[str, Any]], Field(min_length=2, max_length=2)] | None = None,
    faces: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=8)] | None = None,
    edge_samples: int = 33,
    tolerance_mm: float = 0.01,
    gap_search_mm: float = 1.0,
    angle_tolerance_deg: float = 0.5,
    smoothness_density: int = 15,
    curvature_jump_threshold_per_mm: float = 0.005,
    curvature_relative_factor: float = 3.0,
    include_samples: bool = False,
    curvature_tolerance_per_mm: Annotated[float, Field(gt=0.0)] = 0.005,
    relative_epsilon_per_mm: Annotated[float, Field(gt=0.0)] = 1e-9,
    offline_g2_snapshot: Annotated[
        dict[str, Any] | None,
        Field(
            description=(
                "Offline only: matching model_id, curvature_tolerance_per_mm and either two cubic "
                "Bezier patches or a saved seam receipt with paired model-space surface derivatives."
            )
        ),
    ] = None,
    pull_direction: Annotated[
        list[float] | None,
        Field(
            min_length=3,
            max_length=3,
            description="Optional non-unit-accepted [dx,dy,dz]; normalized before signed Draft sampling.",
        ),
    ] = None,
    draft_tolerance_deg: Annotated[float, Field(ge=0.0)] = 0.0,
    wall_thickness_mm: Annotated[float, Field(gt=0.0)] = 2.5,
    curvature_epsilon_per_mm: Annotated[float, Field(gt=0.0)] = 1e-9,
    shared_edge: dict[str, Any] | None = None,
    seam_plane: dict[str, Any] | None = None,
    seam_faces: list[dict[str, Any]] | None = None,
    seam_quilt: dict[str, Any] | None = None,
    queries: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Inspect two-edge seam quality and/or face smoothness (read-only).

    queries accepts up to 128 {origin,direction} forward rays or {target_point}
    nearest projections (mm). Optional quilt_id selects a quilt instead of solid faces.
    Use evaluations[].hit before reading point_mm, normal and tangent_u/v.
    Alternatively use shared_edge (one edge with two distinct adjacent faces),
    or seam_plane={origin:[x,y,z],normal:[nx,ny,nz]} in mm with seam_faces
    (1-2 surface refs) or seam_quilt (including a persistent quilt_alias).
    The three seam modes are mutually exclusive. Missing sides stay incomplete.
    Pass edges (two explicit open boundary edges as {kind:'edge',id:N}) for
    bidirectional seam sampling: max_gap_mm, max_normal_angle_deg, worst
    positions, valid sample counts and partial-overlap coverage ranges.
    seam.sampled_g1 reports passed, failed or incomplete for both entire sampled
    boundaries using the recorded gap and angle tolerances. seam.sampled_g2 uses
    the same stations and both surfaces' first/second derivatives to compare the
    normal-curvature tensors after tangent-plane alignment. Its primary metric is
    max_abs_curvature_diff_per_mm; relative_curvature_diff_at_worst divides by
    max(both tensor norms, relative_epsilon_per_mm), so near-plane stations never
    divide by zero. curvature_tolerance_per_mm sets the absolute G2 threshold and
    worst_station carries the measured 3D point. Missing derivatives or incomplete
    bilateral coverage stay incomplete. Pass
    faces (1-8 {kind:'surface',id:N} items) for trimmed-UV curvature analysis.
    Besides curvature-jump smoothness, each face reports gaussian_k_per_mm2,
    mean_h_per_mm, convex/concave/saddle/near_planar ratios, extrema and sign-change
    positions without making subjective shape claims. local_min_concave_radius_mm
    uses positive principal curvature under kernel_surface_normal;
    local_thicken_risk_level compares that local radius with wall_thickness_mm and
    0.8*wall_thickness_mm. It is null on any UV failure and is not a global
    Offset/Shell self-intersection guarantee. Optional pull_direction enables
    Draft=asin(dot(kernel_surface_normal,unit_pull_direction)) in degrees:
    positive=normal_release, negative=undercut; draft_tolerance_deg counts samples
    below the required angle. Open-quilt normals are not claimed to be solid
    outward normals. Per-sample arrays are omitted by default to stay within the
    MCP response budget; set include_samples=true to receive every sample.
    Read-only: writes nothing and does not advance the revision.
    """
    if offline_g2_snapshot is not None:
        from creo_mechdog.seam_g2 import analyze_snapshot

        if (
            any(x is not None for x in (shared_edge, seam_plane, seam_faces, seam_quilt, queries))
            or edges is not None
            or faces is not None
            or include_samples
            or pull_direction is not None
            or (draft_tolerance_deg, wall_thickness_mm, curvature_epsilon_per_mm)
            != (0.0, 2.5, 1e-9)
            or (
                edge_samples,
                tolerance_mm,
                gap_search_mm,
                angle_tolerance_deg,
                smoothness_density,
                curvature_jump_threshold_per_mm,
                curvature_relative_factor,
                curvature_tolerance_per_mm,
                relative_epsilon_per_mm,
            )
            != (33, 0.01, 1.0, 0.5, 15, 0.005, 3.0, 0.005, 1e-9)
        ):
            raise ToolError(
                "Pass geometry and tolerances inside offline_g2_snapshot for offline inspection."
            )
        if offline_g2_snapshot.get("model_id") != model_id:
            raise ToolError("offline_g2_snapshot.model_id must match model_id")
        report = await _facade.invoke(
            analyze_snapshot,
            offline_g2_snapshot,
            offline_g2_snapshot.get("curvature_tolerance_per_mm"),
        )
        return {"model_id": model_id, "live_verified": False, "sampled_g2": report}
    return await _facade.invoke(
        general.inspect_surface_quality,
        model_id,
        edges,
        faces,
        edge_samples,
        tolerance_mm,
        gap_search_mm,
        angle_tolerance_deg,
        smoothness_density,
        curvature_jump_threshold_per_mm,
        curvature_relative_factor,
        include_samples,
        curvature_tolerance_per_mm,
        relative_epsilon_per_mm,
        pull_direction,
        draft_tolerance_deg,
        wall_thickness_mm,
        curvature_epsilon_per_mm,
        **{
            k: v
            for k, v in dict(
                shared_edge=shared_edge,
                seam_plane=seam_plane,
                seam_faces=seam_faces,
                seam_quilt=seam_quilt,
                queries=queries,
            ).items()
            if v is not None
        },
    )


async def creo_inspect_stl(
    file_path: str,
    offset: Annotated[int, Field(ge=0, strict=True)] = 0,
    limit: Annotated[int, Field(ge=0, le=64, strict=True)] = 0,
    expected_sha256: str | None = None,
    recognize_geometry: Annotated[bool, Field(strict=True)] = False,
    length_unit: Literal["mm", "cm", "m", "in"] | None = None,
    diagnose_mesh: Annotated[bool, Field(strict=True)] = False,
) -> dict[str, Any]:
    """Read one absolute local ASCII or binary .stl without Creo, import or adoption.

    Return SHA-256, triangle count and bounds in raw file coordinates (units unknown).
    Limit 0 returns summary only. To page through vertices, start with limit=1..64,
    then send next_offset as offset and the initial sha256 as expected_sha256. Each
    call rescans the file. Maximum 128 MiB, 2 million facets, single ASCII solid.
    Set diagnose_mesh=true alone (no paging, recognition or units) to count exact
    edge incidence, components and boundary loops. Maximum 1M faces, 750k vertices,
    1.6M edges. Above 50k boundary edges only the loop graph is skipped. No repair.
    Set recognize_geometry=true with offset=limit=0 for up to 50000 facets. Returns
    candidate end planes, round walls, straight through bores and regular circular
    patterns on parallel-ended parts. Supply confirmed length_unit to get recognition
    coordinates in mm. Otherwise units are unknown. Bounds and pages always stay raw.
    Candidates do not certify a solid, design intent or suitability for machining.
    A displayed faceted part does not establish its source STL. For the active window
    use creo_list_session_models and inspect eligibility via creo_adopt_current_model.
    """
    return await _facade.invoke(
        inspect_stl,
        file_path,
        offset,
        limit,
        expected_sha256,
        recognize_geometry,
        length_unit,
        diagnose_mesh,
    )


async def creo_inspect_model(
    model_id: str,
    detail: Literal["compact", "full"] = "compact",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
    near: Annotated[
        list[float] | None,
        Field(
            default=None,
            description=(
                "Optional [x, y, z] mm anchor coordinate (FEAT-076). Requires detail='full' "
                "and section='edges' or 'surfaces'; returns records sorted ascending by 3D "
                "distance_mm (use limit=k for top-k nearest items without paging thousands of edges)."
            ),
        ),
    ] = None,
    max_distance_mm: Annotated[
        float | None,
        Field(
            default=None,
            description=(
                "Optional non-negative distance ceiling in mm paired with near=[x, y, z]; "
                "omits edges or surfaces farther than this distance."
            ),
        ),
    ] = None,
    label: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "Feedback 2026-12-03 S10: exact feature label lookup. Requires detail='full' "
                "and section='features'; returns only records whose label (or name) matches."
            ),
        ),
    ] = None,
    surface_filter: Annotated[
        dict[str, Any] | None,
        Field(
            default=None,
            description=(
                "FEAT-145 / FEAT-169: geometric surface filter for detail='full' and section='surfaces'. "
                "Accepts {type:'cylinder'|'plane', radius_mm, radius_tolerance_mm, axis, normal, "
                "normal_directed, axis_tolerance_deg, body_id} to find matching face groups without "
                "paging all surfaces. 'normal' is directed by default (normal_directed=true matches "
                "only +normal; pass normal_directed=false to match both ±normal), while 'axis' is undirected."
            ),
        ),
    ] = None,
    include_extent: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "FEAT-155: when detail='full' and section='features', aggregate each feature's "
                "3D bounding box in mm (extent_mm: {min, max, surface_count}) from its owned "
                "surfaces to quickly locate out-of-bounds features."
            ),
        ),
    ] = False,
    include_geometry_ids: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "FEAT-279: when detail='full' and section='features', attach geometry_ids and "
                "curve_geometry_ids (type=62 PRO_CURVE ids directly usable as surface_loft "
                "{kind:'curve',id}) to each feature record from the same inspection snapshot."
            ),
        ),
    ] = False,
    fields: Annotated[
        list[str] | None,
        Field(
            default=None,
            description=(
                "FEAT-187: optional list of record keys to keep per item when detail='full' and "
                "a specific section is requested (e.g. section='edges', "
                "fields=['id','type','length_mm','midpoint_mm']), allowing more items per 32 KiB page."
            ),
        ),
    ] = None,
    include_summary: Annotated[
        bool,
        Field(
            default=True,
            description=(
                "FEAT-226: when detail='full' and a specific section is requested, set "
                "include_summary=false to omit the repeated top-level inspection summary block "
                "(~8 KiB per page) and return only pagination metadata plus data.<section>."
            ),
        ),
    ] = True,
) -> dict[str, Any]:
    """Read a saved verified snapshot, compact by default (identity/revision/status/volume/total_surface_area_mm2/bounding_box_mm/counts/merged_counts).

    bounding_box_mm uses the tessellated_solid_union basis (an inward approximation of trimmed
    solid faces in the model or assembly frame, so curved extremes can sit ~0.001-0.03 mm
    inward from the exact CAD surface). Compare with native_outline_mm (the kernel's
    regeneration outline) and outline_vs_tessellation when verifying overall envelopes;
    bounding_box_source and bounding_box_status disclose the basis, source, query_code and
    sampling target. Both parts (FEAT-143) and assemblies (FEAT-120) publish
    bounding_box_extremes with per-axis min/max value_mm, point_mm and owning surface_id
    (assemblies also add owning component feature_id and path).
    For older snapshots missing 0.41.0+ fields (total_surface_area_mm2, bounding_box_mm,
    merged_counts, per-surface area_mm2), snapshot.stale_fields and snapshot.refresh_hint
    appear: call creo_refresh_model(model_id, write_back_snapshot=True) to backfill the
    snapshot without changing revision or model file bytes, or read live results via
    creo_get_job(detail='compact', sections=['inspection_summary']) / detail='full'.
    For legacy outlines, legacy_regeneration_outline_mm carries the historical outline.
    Assemblies report part-level counts.surfaces/edges/bodies/quilts and merged_counts as null
    with counts_applicability='not_applicable_for_assembly'; counts.components and the measured
    volume/area stay real, so "not measured" is never confused with a measured zero.
    An assembly additionally publishes the geometry audit: component_bounds (one world
    bounding_box_mm per component occurrence, with feature_id/path; the summary carries only the
    counts and items_hint, detail='full' carries the boxes), bounding_box_extremes (per axis the
    min/max value, the tessellated point, the owning component feature_id/path and the owning
    surface_id), envelope_consistency (published envelope versus the union of the component boxes),
    component_cylindrical_axes (bounded world-space cylinder faces per occurrence: surface_id,
    radius_mm, unit axis_world, origin_mm and the span_mm/start_mm/end_mm measured on that face;
    these are cylinder faces, not necessarily holes) and native_outline_mm with
    outline_vs_tessellation (the kernel's regeneration outline compared with the tessellated
    bounds, so the audit is a three-way check). When outline_vs_tessellation.state='mismatch',
    the summary adds recommended_envelope_key (bounding_box_extremes, or bounding_box_mm when
    extremes are absent) and envelope_basis_note flags that native_outline_mm under-reports
    cylinder envelopes.
    surface_areas_available (with surface_areas_state complete|partial|unknown) states whether
    every surfaces[].area_mm2 is readable; the compact job inspection_summary carries the same
    verdict. snapshot.at is the original save timestamp; snapshot.measured_at (with
    measured_at_source save|refresh) says when the data was last measured, and refreshed_at is
    added after a read-only write_back_snapshot refresh, which preserves revision and file bytes.
    Query refresh_model for a new live inspection or save_model to advance revision.

    Use detail=full for geometry; large snapshots return data grouped by section,
    complete=false and next_cursor. Repeat with the same detail/section and cursor.
    When section is specified, the paged items are returned at the top of the response under
    data.<section> (with label and source_model_id attached on component_bounds and
    component_cylindrical_axes).
    Sections: features, dimensions, surfaces, edges, quilts, bodies, datum_planes, datum_axes,
    parameters, aliases, components, component_bounds, component_cylindrical_axes,
    feature_geometry, sketch_dimensions.
    For assembly component poses, use the dedicated paging entry
    creo_list_components(model_id, fields=['label','source_model_id','feature_id','transform'],
    limit=40) and follow next_cursor; it returns only the requested record keys, while this
    components section carries the full records and pages at the same 32 KiB budget.
    When section is 'edges' or 'surfaces', pass near=[x,y,z] (and optional max_distance_mm)
    to retrieve the nearest items sorted by distance_mm in one call. For curved solid edges,
    distance_source='curve_polyline' denotes an approximation from saved edge samples.
    Use creo_refresh_model(write_back_snapshot=True) to acquire samples for older snapshots.
    near_filter lists up to 512 skipped_edge_ids and indicates whether the list is truncated.
    For an exact feature lookup, pass label='feature_label' with section='features' and
    detail='full'; only records whose label or name matches are returned and
    label_filter reports matched_total.
    Drawings also support sheets/views/notes/tables/models/shown_dimensions;
    metadata preserves additional inspection fields.
    Feature sections omit nested collections, available separately. Pages are
    bound to the snapshot and limited to 32 KiB, default 50/max 200 records.
    Model changes invalidate cursors. Use refresh_model for live Creo inspection.
    """
    response = await _facade.invoke(
        general.inspect_model,
        model_id,
        detail,
        section,
        limit,
        cursor,
        near,
        max_distance_mm,
        label,
        surface_filter,
        include_extent,
        fields,
        include_summary,
        include_geometry_ids,
    )
    if detail != "full" or not isinstance(response, dict):
        return response

    # Keep the saved native inspection immutable. Project only the public
    # wall-contour record, keyed by edge id, with this snapshot's revision.
    def checked(block: Any) -> dict[str, Any]:
        projected = project_wall_contour({"wall_contour_check": block}, response.get("revision"))
        return {
            **projected["wall_contour_check"],
            "edges": projected["wall_contour_records"],
        }

    inspection = response.get("inspection")
    if isinstance(inspection, dict) and isinstance(inspection.get("wall_contour_check"), dict):
        response["inspection"] = {
            **inspection,
            "wall_contour_check": checked(inspection["wall_contour_check"]),
        }
    metadata = (
        response.get("data", {}).get("metadata") if isinstance(response.get("data"), dict) else None
    )
    if isinstance(metadata, list):
        for entry in metadata:
            if (
                isinstance(entry, dict)
                and entry.get("name") == "wall_contour_check"
                and isinstance(entry.get("value"), dict)
            ):
                entry["value"] = checked(entry["value"])
    return response


async def creo_refresh_model(
    model_id: str,
    write_back_snapshot: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "Optional read-only metadata backfill (BUG-196): when true and disk part_sha256 "
                "is unchanged, writes the live inspection snapshot back into the model registry "
                "so subsequent creo_inspect_model calls see newer fields without advancing "
                "revision or modifying the native file on disk."
            ),
        ),
    ] = False,
) -> dict[str, Any]:
    """Query live native model through Toolkit. Returns a job_id; poll get_job(detail='compact', sections=['inspection_summary']) or detail='full' for the live snapshot. Pass write_back_snapshot=True to also backfill the model's inspect snapshot without advancing revision."""
    return await _facade.invoke(
        general.submit,
        [],
        model_id,
        None,
        None,
        None,
        True,
        write_back_snapshot=write_back_snapshot,
    )


async def creo_list_models(
    limit: int = 10,
    detail: Literal["compact", "full", "status"] = "compact",
    cursor: str | None = None,
    status: str | None = None,
    include_archived: bool = False,
) -> dict[str, Any]:
    """List owned models, compact by default. Pass detail='status' for a lightweight scalar-only
    view (<300 bytes/model: id, name, type, status, revision, volume, area, bbox, counts, archived).
    Optional status matches exactly (e.g. 'failed' or 'ready'). Archived (superseded or failed)
    models are hidden by default: call creo_set_model_archived(model_id, archived=True) to hide
    superseded or failed (revision=0) models from the default list; pass include_archived=true to
    mix them in, or status='archived' to list only archived models. Each item reports
    archived/archived_at/archive_reason; a model_id stays readable through inspect_model, and its
    revision and saved file do not change on archiving. Repeat next_cursor with the same detail,
    status and include_archived.

    limit remains 1–50; 32 KiB budget can return fewer models. complete describes
    the list page, while each full model may have its own inspection next_cursor.
    Use inspect_model(detail=full, section=...) for model detail. Model changes
    (including archive or restore) invalidate the list cursor; snapshots are saved
    states, not live queries.
    """
    return await _facade.invoke(
        general.list_models, limit, detail, cursor, status, include_archived
    )


async def creo_set_model_archived(
    model_id: str,
    archived: bool = True,
    expected_revision: int | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """Archive (default) or restore one managed model by its stable model_id.

    Archiving is a visibility change only: status, revision, native file and SHA256 stay
    unchanged, the default list hides the model, and existing assemblies that reference it
    keep resolving. Restore with archived=false; both directions are idempotent and return
    changed=false when the model already has the requested state. A real change checks
    expected_revision first and refuses atomically on mismatch. Models with a pending job,
    a pending recovery or an unknown runtime state are refused and keep their record intact.
    New assembly selection of an archived model is refused with a restore hint; already
    bound assembly references remain valid.
    """
    return await _facade.invoke(
        model_archive.set_archived,
        model_id,
        archived,
        expected_revision=expected_revision,
        reason=reason,
    )


TOOLS = (
    (creo_get_mass_properties, READ),
    (creo_get_mass_properties_batch, READ),
    (creo_measure_surface_group, READ),
    (creo_measure_surface_curvature, READ),
    (creo_measure_edge_nearest, READ),
    (creo_probe_points, READ),
    (creo_inspect_surface_quality, READ),
    (creo_inspect_model, READ),
    (creo_inspect_stl, READ),
    (creo_refresh_model, READ),
    (creo_list_models, READ),
    (creo_set_model_archived, CREATE),
)
