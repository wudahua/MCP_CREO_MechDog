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
    """Rebuild an invalid body reference (PRO_E_BODY_SELECT) on an existing solidify/patch feature.

    body_strategy: 'existing' (active solid body), 'body_id' (explicit body_id), or 'new'.
    Rolls back to the saved checkpoint on failure. See creo_get_recipe(topic='surface_trim_merge').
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
    """Trim one quilt with another quilt, a datum plane, or a curve.

    Provide target quilt, tool (quilt/plane/curve), and exactly one of keep_near_point ([x,y,z] mm,
    plane/quilt tools only) or keep_side ('one'|'two'). Call creo_get_recipe(topic='surface_trim_merge')
    for side-resolution rules and error boundaries.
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
    boundary_conditions: Annotated[list[dict[str, Any]], Field(max_length=4)] | None = None,
    control_points: Annotated[
        list[list[dict[str, Any]]] | None,
        Field(
            description=(
                "FEAT-271 restricted public control point sets (creation_route='resident_panel' "
                "only): 1-2 sets, each [{'section': 0, 't': <0..1>}, {'section': 1, 't': <0..1>}]. "
                "Requires exactly 2 open curve sections, no guides, and a ready resident callback."
            )
        ),
    ] = None,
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
    """Create a boundary blend from 2-32 sections and optional 2-8 guides.

    Creo 10 requires resident_panel. Use {feature_id:97, open_confirmed:true} or
    {label:"outline", open_confirmed:true} for an open sketch or curve. Numeric
    labels are local feature IDs. For element_tree, boundary_conditions, point
    ends and mode='preflight_references' see creo_get_recipe(topic='boundary_blend').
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
    if control_points is not None:
        operation["control_points"] = control_points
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
    round_type: Literal["constant", "chordal", "conic", "g2"] | None = None,
    chordal_length_mm: float | None = None,
    conic_rho: float | None = None,
) -> dict[str, Any]:
    """Round the edge shared by two member faces of one quilt (constant, chordal or conic).

    target is one quilt ({kind:'quilt',id:N} or {kind:'quilt_feature',label:...}).
    references is exactly one set: [{'surfaces': [{kind:'surface',id:N},
    {kind:'surface',id:M}]}], matching the face-pair form creo_round already takes.
    Both faces must be distinct member faces of that quilt; a solid face or another
    quilt's face is refused natively before the feature is created. radius is a finite
    positive value in mm. Optional FEAT-271 Task 3.3 high-order modes (Creo 10 live-verified):
    - Chordal: pass round_type='chordal' and chordal_length_mm (> 0, <= 10000 mm).
    - Conic: pass round_type='conic' and conic_rho in [0.05, 0.95] (uses radius as leg length).
    G2 (round_type='g2') remains Fail-Closed (SURFACE_ROUND_G2_UNVERIFIED). Variable radius,
    full/through-curve radius, edge chains, transitions and multiple sets are refused before a
    job exists.
    """
    op_payload: dict[str, Any] = dict(
        op="surface_round",
        label=label,
        target=target,
        references=references,
        radius=radius,
    )
    if round_type is not None:
        op_payload["round_type"] = round_type
    if chordal_length_mm is not None:
        op_payload["chordal_length_mm"] = chordal_length_mm
    if conic_rho is not None:
        op_payload["conic_rho"] = conic_rho
    return await _facade.invoke(
        general.submit,
        [op_payload],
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
    """Project one curve onto a quilt or one verified solid face.

    target also accepts {kind:'surface',surface_selector:{feature:'cap',surface_filter:{type:44}}}.
    source accepts {kind:'curve',id:...} or a single-curve {kind:'sketch',label:...}.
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
    include_continuity: bool = False,
) -> dict[str, Any]:
    """Create a 3D datum curve from ordered [x, y, z] mm coordinates (FEAT-100, BUG-399).

    Fits a C2 cubic B-spline (periodic when closed=true, or an exact line for 2
    open points) and creates the curve in memory via
    ProImportfeatCreate(PRO_INTF_NEUTRAL) with zero temporary .ibl file or ATB
    link, then measures every input point against the resulting curve
    (max_point_error_mm and point_errors_mm). Returns curve_id (the PRO_CURVE
    geometry ID, type 62, directly usable as surface_loft {kind:'curve',id}) and
    feature_id. Pass include_continuity=True for continuity_report (multi-resolution
    tangent-jump ratios, ratio-based g0_degenerated, peak curvature and minimum
    curvature radius mm) to verify a spine has not degenerated to G0. This creates
    an imported datum curve without per-point parametric dimension editing.
    """
    op: dict[str, Any] = dict(
        op="curve_from_points",
        label=label,
        points=points,
        closed=closed,
    )
    if include_continuity:
        op["include_continuity"] = True
    return await _facade.invoke(
        general.submit,
        [op],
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
    """Create a parametric multi-body Boolean feature using {kind:'body', id:<int>} or {kind:'body', label:'<creating_feature_label>'}.

    Body labels resolve to the active body created by that feature label (including earlier
    new_body=true extrude/revolve operations in the same plan, or bodies[].label from
    creo_inspect_model), enabling callback-free boolean intersect/subtract/union without
    hardcoding integer body IDs.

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
