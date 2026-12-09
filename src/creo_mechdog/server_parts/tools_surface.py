"""Datum, surface, curve, Boolean and rib tools.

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
from creo_mechdog.loft_chain_preflight import preflight as preflight_loft_references
from creo_mechdog.server_parts.base import CREATE


async def creo_datum_csys(
    model_id: str,
    expected_revision: int,
    label: str,
    translation: list[float] | None = None,
    rotation: list[float] | None = None,
    reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create an offset native coordinate system. Offsets use mm; rotations use degrees about successive X,Y,Z axes."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="datum_csys",
                label=label,
                translation=translation or [0, 0, 0],
                rotation=rotation or [0, 0, 0],
                reference=reference or {"kind": "default_csys"},
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_datum_points(
    model_id: str,
    expected_revision: int,
    label: str,
    points: list[dict[str, Any]],
    reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create dimensioned datum points: [{name: 'p1', position: [x,y,z]}], relative to a coordinate system."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="datum_points",
                label=label,
                points=points,
                reference=reference or {"kind": "default_csys"},
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_surface_fill(
    model_id: str, expected_revision: int, label: str, sketch: str | int
) -> dict[str, Any]:
    """Create a native planar fill surface from a closed sketch. Reference its quilt by {kind:'quilt_feature',label:...}."""
    return await _facade.invoke(
        general.submit,
        [dict(op="surface_fill", label=label, sketch=sketch)],
        model_id,
        None,
        expected_revision,
    )


async def creo_surface_offset(
    model_id: str,
    expected_revision: int,
    label: str,
    reference: dict[str, Any],
    distance: float,
    side: Literal["positive", "negative"] = "positive",
) -> dict[str, Any]:
    """Offset a quilt along its surface normal; the result reports the measured offset distance."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="surface_offset",
                label=label,
                reference=reference,
                distance=distance,
                side=side,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_thicken(
    model_id: str,
    expected_revision: int,
    label: str,
    reference: dict[str, Any],
    thickness: float,
    side: Literal["positive", "negative", "symmetric"] = "symmetric",
    mode: Literal["add", "cut"] = "add",
    new_body: bool = False,
) -> dict[str, Any]:
    """Create a native thicken feature from a quilt. Supports solid addition/cut and symmetric thickness."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="thicken",
                label=label,
                reference=reference,
                thickness=thickness,
                side=side,
                mode=mode,
                new_body=new_body,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_solidify(
    model_id: str,
    expected_revision: int,
    label: str,
    reference: dict[str, Any],
    side: Literal["positive", "negative"] = "positive",
    mode: Literal["add", "cut"] = "add",
    new_body: bool = False,
) -> dict[str, Any]:
    """Create native solidify from a quilt, or trim a solid with a datum plane using mode='cut'."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="solidify",
                label=label,
                reference=reference,
                side=side,
                mode=mode,
                new_body=new_body,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_redefine_solidify_body(
    model_id: str,
    expected_revision: int,
    feature: str | int,
    body_strategy: Literal["existing", "body_id", "new"] = "existing",
    body_id: int | None = None,
) -> dict[str, Any]:
    """FEAT-070: rebuild an invalid body reference on an existing solidify/patch (实体化) feature.

    Use this when a solidify feature self-locks because its PRO_E_BODY_SELECT reference is stale
    (PRO_REF_INVALID): Creo GUI refuses to redefine it and the model will not regenerate. This
    tool extracts the feature element tree through Toolkit, validates the current body reference,
    rewrites PRO_E_BODY_USE / PRO_E_BODY_SELECT to a resolvable target body, redefines the feature
    and regenerates. On any failure the job rolls back to the saved checkpoint, so the model is
    never left dirty.

    feature is the target solidify feature id (int) or its Creo feature name (str); obtain it from
    creo_inspect_model. body_strategy selects the replacement body reference:
      - 'existing' (default): point at the part's current active solid body.
      - 'body_id': point at body <body_id>; requires an active/scopable body.
      - 'new': switch PRO_E_BODY_USE to NEW so the feature materializes into a fresh body.

    The finished job echoes the repair receipt in result.operations[0]: old_body (use, ref_type,
    ref_id, ref_status, valid), new_body (strategy, use, ref_type, ref_id, ref_resolved),
    redefine_code, regenerate_code, feature_incomplete, body_count/volume before and after. Run
    creo_get_job to terminal state; success requires status=succeeded and
    saved_file_reloaded_and_verified=true.
    """
    operation = dict(op="redefine_solidify_body", feature=feature, body_strategy=body_strategy)
    if body_id is not None:
        operation["body_id"] = body_id
    return await _facade.invoke(general.submit, [operation], model_id, None, expected_revision)


async def creo_surface_trim(
    model_id: str,
    expected_revision: int,
    label: str,
    target: dict[str, Any],
    tool: dict[str, Any],
    keep_side: Literal["one", "two"] | None = None,
    keep_near_point: list[float] | None = None,
) -> dict[str, Any]:
    """Trim one quilt with another quilt, a datum plane or a curve.

    target is one quilt ({kind:'quilt',id:...} or {kind:'quilt_feature',label:...});
    tool is one quilt, one datum plane or one curve ({kind:'curve',id:...}, which is
    how a projected curve trims the quilt it was projected onto). Exactly one of
    keep_side ('one'/'two') or keep_near_point ([x,y,z] in mm, FEAT-102) names the
    side to keep: the point is projected onto the target quilt, the signed distance
    of that projection to the tool decides the flag, and the receipt reports
    keep_near_point.projection_kept plus retained_area_mm2. A projection on or
    within 0.001 mm of the cut line is refused with "无法判断保留侧" before any
    feature is built. keep_near_point needs a datum plane or a quilt tool (no
    curve, no offset); for a quilt tool the side is read at the tool face
    closest to the projection (keep_near_point.side_basis='tool_quilt_face_normal',
    tool_face_count/tool_face_id). With keep_side, the physical side is read back
    through kept_side_basis instead of being named after a GUI view. For a curve
    tool the two sides follow the curve direction, so kept_side_basis reports
    side_reference='curve_direction' and no tool_normal.
    """
    operation = dict(op="surface_trim", label=label, target=target, tool=tool)
    if keep_near_point is not None:
        operation["keep_near_point"] = keep_near_point
    else:
        operation["keep_side"] = keep_side
    return await _facade.invoke(general.submit, [operation], model_id, None, expected_revision)


async def creo_surface_loft(
    model_id: str,
    expected_revision: int,
    label: str,
    sections: Annotated[list[str | int | dict[str, Any]], Field(min_length=2, max_length=32)],
    interpolation: Literal["straight", "smooth"] = "straight",
    guides: Annotated[list[str | int | dict[str, Any]], Field(max_length=8)] | None = None,
    boundary_conditions: Annotated[list[dict[str, str]], Field(max_length=4)] | None = None,
    creation_route: Literal["element_tree", "resident_panel"] | None = None,
    accept_unverified_completion: Annotated[
        bool,
        Field(
            description=(
                "element_tree route only. On Creo 10 (release 42), this flag does NOT produce a "
                "usable surface: the kernel leaves the feature incomplete and the job still fails "
                "with SURFACE_LOFT_ACCEPT_INCOMPLETE and rolls back; use creation_route='resident_panel' "
                "with a ready callback on Creo 10."
            )
        ),
    ] = False,
    mode: Literal["create", "preflight_references"] = "create",
    reference_snapshot: Annotated[
        dict[str, Any] | None,
        Field(
            description=(
                "Offline snapshot with model_id, revision, geometry and optional tolerance_mm. "
                "Set check_guide_intersections=true and supply ordered polyline_mm XYZ samples "
                "on the curve/edge rows to measure section-guide crossings."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Create a native boundary-blend surface quilt through section sketches.

    mode='preflight_references' checks supplied endpoints against the proposed sections
    and guides. Pass reference_snapshot with the request's model_id and revision.
    Set reference_snapshot.check_guide_intersections=true to measure intersections of
    the supplied model-space polylines in mm. guide_mesh identifies pairs by zero-based
    section_index and guide_index, plus the order of intersections on each guide.
    The offline report describes the supplied samples, with live_verified=false.

    Requires a Toolkit SDK whose ProElemId.h declares the PRO_E_BNBLN_* boundary-blend
    element ids. Missing support returns
    SURFACE_LOFT_SDK_UNAVAILABLE and creates no loft feature.

    sections accepts 2-32 entries in loft order (index 0 is the start section).
    A sketch label or integer feature ID must own one non-composite curve (two
    curves only as one closed profile); no entry may repeat. Two sections are
    ruled, so interpolation='straight' is exact there; three or more are one
    smooth blend through every section and require 'smooth'.

    FEAT-065 M3 (Creo 12.4.0.0 live-verified): a section may also be one
    existing curve {kind:'curve',id:N} (e.g. a project_curve curve_id) or edge
    {kind:'edge',id:N}, and the first or last section may be one convergence
    point {kind:'point',id:N} or {kind:'datum_point_feature',label:...}. A wrong
    id fails the job with SURFACE_LOFT_INPUT_REJECTED and a failed_loft_input
    block.

    guides is the optional second direction: 2-8 distinct sketches (one curve
    each) or curve/edge references, never points, that the surface is built
    through as well (a single guide never regenerates). A guide that the precheck
    lets through but the kernel still refuses fails regeneration instead of being
    ignored. The result is one open datum-surface quilt (quilt_id, surface_area_mm2,
    quilt_closed_native, guide_count, section_source_kinds, boundary_conditions); no
    solid material is created. unverified_input_forms stays in the receipt for
    compatibility and is always empty. Closed surfaces are refused before a job
    is queued.

    FEAT-101 3A/3B (both routes, before any feature exists or dialog opens): with
    guides, the worker samples the resolved sections and guides (curves or edges;
    a point section keeps its slot) and checks the mesh. Every guide must cross
    every open section exactly once and all guides must cross the sections in the
    same order. The verdict is the operation's precheck block (summary, orders,
    findings, suggested_reverse, closed_unchecked, unverified; pairs in the full
    record). A blocked mesh fails with SURFACE_LOFT_PRECHECK_REJECTED and
    findings such as "第 2 条导线漏过第 2 个截面（最近距离 5.00 mm）" or "第 2 条导线与第 2
    个截面相交 2 次（导线参数 t=0.40, 0.60）". A guide running against the majority is
    reported, never blocking (blocking=false, e.g. "第 2 条导线方向（reverse）与第 1 条导线
    （forward）相反，不阻断（放样按截面顺序对齐导线）"): the kernel aligns it by itself -
    measured on the panel route, a rectangle with guide 2 stored reverse builds the
    identical face to 0.0 mm - and the finding is informational (a spline's stored
    direction follows its geometry, not its point order, so redrawing cannot
    always remove it). A closed section or a curve that cannot be sampled is
    listed, not judged, and does not block. Tolerance 0.5 mm. Without guides
    there is no mesh and precheck.status is 'skipped'.

    boundary_conditions (FEAT-065 M4): up to 4 {boundary, condition}, each
    boundary once. Only condition='tangent' is published, at
    boundary='first_section' or 'last_section', and that section must be an
    edge {kind:'edge',id:N} with a single adjacent face (a quilt boundary edge,
    e.g. from creo_measure_surface_group open_edge_records). The direction is
    fixed: the surface leaves the boundary continuing the neighbouring face;
    there is no flip or weight. Example: sections=[{kind:'edge',id:53},
    {kind:'edge',id:85}], boundary_conditions=[{boundary:'first_section',
    condition:'tangent'}, {boundary:'last_section', condition:'tangent'}].
    Measured on Creo 12.4.0.0: two vertical 40x10 mm strips 20 mm apart bridged
    this way became a 982.5888 mm2 arch with G1 0.0 deg at both seams (the free
    bridge is the 800 mm2 plane at 90 deg). condition='free' is accepted on any
    boundary and keeps the kernel default. 'curvature' (the candidate value kept
    a 90 deg seam), 'normal' (indistinguishable from free on that geometry) and
    any non-free condition on first_guide/last_guide (not measured) are refused
    before a job is queued. These conditions are written through the element
    tree, so they are element_tree only: on a Creo 10 host that route cannot
    complete the blend (BUG-135), and the panel route has no recorded
    Constraints-page step (FEAT-101 3C), so tangency is not reachable there; a
    panel request that asks for boundary_conditions is refused before a job.

    creation_route (BUG-120/D1) chooses the creation path. Omitted or
    'element_tree' keeps everything above. 'resident_panel' replays recorded Creo UI
    commands through the resident callback instead of building an element tree. In
    this version each first-direction position is 2-8 MCP-owned sketches written as
    {label:'...', open_confirmed:true}: a bare label is refused before a job exists,
    because this build cannot read whether a standalone curve is closed and must not
    assume it. Up to 8 guides ({label, open_confirmed} too) may follow as the second
    direction, and one end may be a convergence point
    {kind:'datum_point_feature',label:'...'} (a point needs no openness proof). At
    most 11 positions are selected per run. boundary_conditions and template stay on
    the element_tree route. A request is refused before a job unless the loaded
    worker declares a panel backend and a certified UI profile for this release
    exists; read creo_capabilities(detail="full", section="runtime") for the
    surface_loft_panel block and both facts. The worker displays the requested model
    before the dialog opens, so the caller does not have to switch the Creo window
    first. It never falls back to the element tree.

    accept_unverified_completion (element_tree route only) keeps the created quilt
    when this Creo release creates the blend but refuses ProFeatureElemtreeExtract
    with -18. Nothing is silently upgraded: the receipt reports
    kernel_completion="unsupported", completion_verified_by="geometry" and the
    measured feature_incomplete value, and the remaining verdict still comes from
    the feature status, quilt count, area and openness. Because that readback is
    refused, the worker also tries the deprecated ProFeatureElemtreeCreate, a
    redefine with the creation tree and ProSolidRegenerate; on a release where the
    kernel leaves the feature incomplete after all three, the job fails with
    SURFACE_LOFT_ACCEPT_INCOMPLETE instead of calling an empty feature a success
    (reported on releases 41 and 42). On those releases, element_tree requests are
    refused before a job unless the worker has recorded successful kernel completion.
    The resident_panel route requires a certified profile for the host release and
    a ready callback. This option also requires omitting boundary_conditions and template.
    """
    if mode != "create" or reference_snapshot is not None:
        if mode != "preflight_references" or reference_snapshot is None:
            raise ToolError("Use mode='preflight_references' together with reference_snapshot.")
        if (
            reference_snapshot.get("model_id") != model_id
            or reference_snapshot.get("revision") != expected_revision
        ):
            raise ToolError(
                "reference_snapshot must match the requested model_id and expected_revision."
            )
        if "sections" in reference_snapshot or "guides" in reference_snapshot:
            raise ToolError(
                "Pass sections and guides as tool arguments, outside reference_snapshot."
            )
        return await _facade.invoke(
            preflight_loft_references,
            {**reference_snapshot, "sections": sections, "guides": guides or []},
        )
    operation: dict[str, Any] = dict(
        op="surface_loft", label=label, sections=sections, interpolation=interpolation
    )
    if guides:
        operation["guides"] = guides
    if boundary_conditions:
        operation["boundary_conditions"] = boundary_conditions
    if creation_route is not None:
        operation["creation_route"] = creation_route
    if accept_unverified_completion:
        operation["accept_unverified_completion"] = True
    return await _facade.invoke(
        general.submit,
        [operation],
        model_id,
        None,
        expected_revision,
    )


async def creo_surface_boundary_fill(
    model_id: str,
    expected_revision: int,
    label: str,
    boundary: Annotated[list[dict[str, Any]], Field(min_length=3, max_length=200)],
) -> dict[str, Any]:
    """Fill one closed non-planar boundary given as an ordered chain of curves.

    boundary is at least three distinct curve geometry ids in loop order, each
    {kind:'curve',id:N} from creo_inspect_model. The native executor samples
    each curve's endpoints and refuses an open boundary, a chain whose curves do
    not meet in the submitted order, a repeated curve and an unknown length
    unit, with a message naming the alternative (surface_loft for two curves,
    project_curve to build a missing edge). The boundary blend is closed across
    its single direction by the kernel. The result is one open datum-surface
    quilt; the receipt reports quilt_id, face_count, surface_area_mm2,
    quilt_closed_native, boundary_edges and has_solid with their statuses.
    Holes, second loops and solid output are refused before a job exists, and
    the planar sketch-based creo_surface_fill is unchanged. On 2026-11-08 the
    closed single-direction chain created and extracted but regenerated to no
    quilt on Creo 12.4.0.0, so the operation stays in UNAVAILABLE_OPERATIONS and
    this tool is removed from the MCP surface.
    """
    return await _facade.invoke(
        general.submit,
        [dict(op="surface_boundary_fill", label=label, boundary=boundary)],
        model_id,
        None,
        expected_revision,
    )


async def creo_surface_round(
    model_id: str,
    expected_revision: int,
    label: str,
    target: dict[str, Any],
    references: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=1)],
    radius: float,
) -> dict[str, Any]:
    """Round the edge shared by two member faces of one quilt with a constant radius.

    target is one quilt ({kind:'quilt',id:N} or {kind:'quilt_feature',label:...}).
    references is exactly one set: [{'surfaces': [{kind:'surface',id:N},
    {kind:'surface',id:M}]}], matching the face-pair form creo_round already takes.
    Both faces must be distinct member faces of that quilt; a solid face or another
    quilt's face is refused natively before the feature is created. radius is one
    constant value in mm and must be finite and greater than zero. Variable radius,
    full/chordal/through-curve radius, edge chains, transitions and multiple sets are
    refused before a job exists. Adjacency (one shared edge) is decided by the kernel:
    the 2026-11-08 H08 probe measured a non-adjacent pair failing regeneration and
    rolling back to the saved checkpoint. The receipt reports quilt_id, the measured
    face counts and areas before/after with their statuses, closure, radius, the
    solid-face evidence and reference_application; the result stays on the same quilt
    and is not a solid. This route was proved on Creo 12.4.0.0; other versions are
    unverified.
    """
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="surface_round",
                label=label,
                target=target,
                references=references,
                radius=radius,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_quilt_merge(
    model_id: str,
    expected_revision: int,
    label: str,
    target: dict[str, Any],
    tool: dict[str, Any],
    mode: Literal["join", "intersect"] = "join",
    target_keep_near_point: list[float] | None = None,
    tool_keep_near_point: list[float] | None = None,
) -> dict[str, Any]:
    """Join two quilts, or intersect them keeping one region of each (FEAT-102 3b).

    Both sides must be explicit quilt references ({kind:'quilt',id:...} or
    {kind:'quilt_feature',label:...}) and must be distinct. mode='join' (the
    default) creates a two-quilt JOIN; a call with more than two quilts is
    refused. mode='intersect' trims both quilts against their common
    intersection and requires target_keep_near_point and tool_keep_near_point
    ([x, y, z] in mm): each point is projected onto its own quilt, the signed
    offset of that projection to the other quilt decides that member's side,
    and the receipt reports merge_type='intersect' plus members[] with each
    point, signed_offset_mm, decided_keep_side and projection_kept. A point on
    the intersection line is refused with "无法判断保留侧" before any feature is
    built; a side written backwards makes a projection miss the merged quilt and
    the job fails and rolls back.

    The tool quilt is always consumed and the target is consumed unless the
    kernel grew it in place, so the receipt reports consumed_quilt_ids and
    merged_surface_ids next to result_quilt_id and result_quilt_source
    ('retrimmed_target_quilt' when the target quilt was retrimmed in place; that
    fallback applies to a JOIN only).

    input_area_mm2 is the sum of both input quilt areas before the merge; it is
    not the merged area, so compare it with area_mm2 rather than using it as the
    result. area_mm2, input_area_mm2 and closed each carry their own status. A
    feature that does not regenerate, a result with no owning quilt and an
    unmeasurable result area fail and roll back instead of returning a partial
    merge.
    """
    operation = dict(op="quilt_merge", label=label, target=target, tool=tool, mode=mode)
    if target_keep_near_point is not None:
        operation["target_keep_near_point"] = target_keep_near_point
    if tool_keep_near_point is not None:
        operation["tool_keep_near_point"] = tool_keep_near_point
    return await _facade.invoke(
        general.submit,
        [operation],
        model_id,
        None,
        expected_revision,
    )


async def creo_project_curve(
    model_id: str,
    expected_revision: int,
    label: str,
    target: dict[str, Any],
    source: dict[str, Any],
    direction_ref: dict[str, Any],
    side: Literal["positive", "negative"] = "positive",
) -> dict[str, Any]:
    """Project one curve onto one quilt along an explicit direction.

    target is one quilt, source is one curve id ({kind:'curve',id:...}) and
    direction_ref must read a real vector: {kind:'datum_feature',label:...},
    {kind:'datum_axis_feature',label:...} or a straight {kind:'curve',id:...}.
    side flips that direction and is named after the measured basis, not a GUI
    view. The result reports curve_id, the measured curve_length_mm and the two
    endpoints_mm; a multi-branch or empty projection fails instead of returning
    a partial curve.

    Construction is reported, not hidden: the projection is built as a real
    sweep of the source sketch along the direction plus the documented Creo
    intersect curve, so the model also gains a helper surface feature whose id
    is returned as helper_feature_id. The direction must therefore be parallel
    to the source sketch plane normal, the target must lie on the requested
    side, and the source curve must belong to a curve feature; each of those is
    refused with a measured reason instead of being approximated.
    """
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="project_curve",
                label=label,
                target=target,
                source=source,
                direction_ref=direction_ref,
                side=side,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_curve_from_points(
    model_id: str,
    expected_revision: int,
    label: str,
    points: Annotated[list[list[float]], Field(min_length=2, max_length=512)],
    closed: bool = False,
) -> dict[str, Any]:
    """Create a 3D datum curve from ordered [x, y, z] mm coordinates (FEAT-100).

    Generates a temporary .ibl file in model units, calls
    ProDatumcurveFromfileCreate(PRO_INTF_IBL), removes the temporary file, and
    measures every input point against the resulting curve (max_point_error_mm
    and point_errors_mm). Returns curve_id usable by downstream surface_loft
    or sweep. This creates an imported datum curve without per-point
    parametric dimension editing.
    """
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="curve_from_points",
                label=label,
                points=points,
                closed=closed,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_curve_two_projections(
    model_id: str,
    expected_revision: int,
    label: str,
    first_sketch: str,
    second_sketch: str,
) -> dict[str, Any]:
    """Create an associative 3D curve from two sketches (PRO_CURVE_TYPE_TWO_PROJ).

    Combines two distinct sketches (e.g. front and side views) into a 3D
    datum curve that updates when either parent sketch changes. Reports
    curve_id, curve_ids, branch_count and multiple_branches/branch_notice if
    the intersection produces multiple branches.
    """
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="curve_two_projections",
                label=label,
                first_sketch=first_sketch,
                second_sketch=second_sketch,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_boolean_bodies(
    model_id: str,
    expected_revision: int,
    label: str,
    method: Literal["union", "subtract", "intersect"],
    targets: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    keep_tools: bool = False,
) -> dict[str, Any]:
    """Create a parametric multi-body Boolean feature using {kind:'body',id:...}.

    operation='union' merges tool bodies into the target body (there is no 'union_keep_bodies'
    mode; pass keep_tools=true only to retain copies of the tool bodies alongside the merged
    target, or keep separate overlapping bodies via new_body=true without running union).

    Active primary/legacy body id=-5778 reported by creo_inspect_model is supported when active;
    empty bodies (-5778 with zero volume/surfaces) and all other negative body IDs are rejected.
    Sheetmetal-to-solid fusion is refused by the Creo kernel (tested both sides):
    a union with the sheetmetal body as target returns ProFeatureWithoptionsCreate=-1
    on Creo 12.4 (2026-11-07) and Creo 10.0.0.0 (release 42, 2026-11-28, job
    3298360c095d402dbfd62a7793e6ffd3, rollback verified); separate
    new_body solids are not a promise of a later union into the sheetmetal body.
    """
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="boolean_bodies",
                label=label,
                method=method,
                targets=targets,
                tools=tools,
                keep_tools=keep_tools,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_rib(
    model_id: str,
    expected_revision: int,
    label: str,
    sketch: str | int,
    thickness: float,
    side: Literal["positive", "negative", "symmetric"] = "symmetric",
    flip: bool = False,
) -> dict[str, Any]:
    """Create a native profile rib from an open sketch intersecting the target solid. flip changes material side."""
    return await _facade.invoke(
        general.submit,
        [dict(op="rib", label=label, sketch=sketch, thickness=thickness, side=side, flip=flip)],
        model_id,
        None,
        expected_revision,
    )


TOOLS = (
    (creo_datum_csys, CREATE),
    (creo_datum_points, CREATE),
    (creo_surface_fill, CREATE),
    (creo_surface_offset, CREATE),
    (creo_thicken, CREATE),
    (creo_solidify, CREATE),
    (creo_redefine_solidify_body, CREATE),
    (creo_surface_trim, CREATE),
    (creo_surface_loft, CREATE),
    (creo_surface_boundary_fill, CREATE),
    (creo_surface_round, CREATE),
    (creo_quilt_merge, CREATE),
    (creo_project_curve, CREATE),
    (creo_curve_from_points, CREATE),
    (creo_curve_two_projections, CREATE),
    (creo_boolean_bodies, CREATE),
    (creo_rib, CREATE),
)
