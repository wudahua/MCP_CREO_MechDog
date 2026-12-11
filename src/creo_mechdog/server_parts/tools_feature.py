"""Feature groups, reorder, patterns and transforms.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.references import PatternAxis
from creo_mechdog.schema import Entity
from creo_mechdog.server_parts.base import CREATE


async def creo_update_sketch_geometry(
    model_id: str,
    expected_revision: int,
    sketch: str,
    entities: list[Entity],
    dimensioning: Literal["auto", "autodim", "coordinates"] = "auto",
    geometry_tolerance_mm: Annotated[
        float | None,
        Field(
            description=(
                "Optional post-solve acceptance threshold in mm. Auto with coordinates enforces "
                "an absolute cap (enforced=true), including translation. When omitted, the "
                "coordinates default follows the printed precision of the supplied lengths "
                "(three decimals -> 0.0005 mm, never below 1e-5 mm). Mode autodim enforces a "
                "supplied tolerance. Explicit coordinates retains its documented "
                "rigid-translation allowance."
            )
        ),
    ] = None,
    snap_endpoints: bool = False,
    endpoint_policy: Literal["report", "reject", "weld"] = "report",
    max_endpoint_move_mm: float | None = None,
    closure_tolerance_mm: float | None = None,
    arc_reseat: Literal["off", "fit_endpoints"] = "off",
    max_arc_reseat_mm: float | None = None,
    response_detail: Literal["compact", "full"] = "compact",
) -> dict[str, Any]:
    """Replace native sketch geometry in place, preserving the sketch feature ID. Expanded entity names/types must match. The replacement clears old named dimensions/constraints. Arc and ellipse editing need local validation. Changing an interpolating spline's points in place is not supported: Creo cannot coordinate-dimension spline interpolation points, and the rebuilt autodim section stays unregenerated. Submit identical geometry (verified, no re-solve) or create a new sketch feature with dimensioning="autodim" and an explicit geometry_tolerance_mm such as 0.001.
    On any valid sketch plane, auto selects coordinates for supported line, centerline, rectangle, polyline, circle and arc profiles. The default absolute deviation limit follows the printed precision of the supplied lengths (three decimals -> 0.0005 mm, 1e-5 mm floor), including rigid translation; a positive geometry_tolerance_mm sets that limit explicitly. Spline and ellipse use autodim. An explicit autodim edit may use the existing coordinate upgrade on compatible sections; the solver reports requested and used modes.
    Set snap_endpoints=true (optionally with max_endpoint_move_mm and closure_tolerance_mm) to snap near-coincident line/arc endpoints (including different-center arc-arc seams) into shared coordinates before submission; the receipt reports every shift and radius delta.
    arc_reseat="fit_endpoints" (with max_arc_reseat_mm) keeps arcs' requested endpoints fixed and moves each centre onto its chord's perpendicular bisector when the declared circle misses them; the receipt reports every centre shift, its direction and the radius change.
    geometry_deviation reports both solver and completed-feature measurements. An identical geometry verified against its actual section can skip re-solving. Missing measurements carry a reason. The explicit coordinates mode retains its rigid-translation allowance. Failed replacement rolls back to the saved model."""
    op: dict[str, Any] = dict(
        op="update_sketch_geometry",
        sketch=sketch,
        entities=[e.model_dump() for e in entities],
        dimensioning=dimensioning,
        geometry_tolerance_mm=geometry_tolerance_mm,
    )
    if snap_endpoints:
        op["snap_endpoints"] = True
    if endpoint_policy != "report":
        op["endpoint_policy"] = endpoint_policy
    if max_endpoint_move_mm is not None:
        op["max_endpoint_move_mm"] = max_endpoint_move_mm
    if closure_tolerance_mm is not None:
        op["closure_tolerance_mm"] = closure_tolerance_mm
    if arc_reseat != "off":
        op["arc_reseat"] = arc_reseat
    if max_arc_reseat_mm is not None:
        op["max_arc_reseat_mm"] = max_arc_reseat_mm
    return await _facade.invoke(
        general.submit,
        [op],
        model_id,
        None,
        expected_revision,
        response_detail=response_detail,
    )


async def creo_group_features(
    model_id: str,
    expected_revision: int,
    label: str,
    features: list[str | int],
    include_between: bool = False,
    include_support_planes: bool = True,
) -> dict[str, Any]:
    """Create a native local feature group. Members must be contiguous; include_between explicitly includes intervening features. Can include the selected sketches' automatically created support planes."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="feature_group",
                label=label,
                features=features,
                include_between=include_between,
                include_support_planes=include_support_planes,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_reorder_features(
    model_id: str,
    expected_revision: int,
    features: list[str | int],
    before: str | int | None = None,
    after: str | int | None = None,
) -> dict[str, Any]:
    """Reorder owned native features before or after an anchor; dependency conflicts fail and restore the saved checkpoint."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="reorder_features",
                features=features,
                **{k: v for k, v in {"before": before, "after": after}.items() if v is not None},
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_axis_pattern(
    model_id: str,
    expected_revision: int,
    label: str,
    leader: str | int,
    axis: PatternAxis,
    count: int = 2,
    increment_deg: float = 180,
    regen_method: Literal["general", "varying", "identical"] = "general",
) -> dict[str, Any]:
    """Create a native angular pattern of a feature or MCP feature group.

    To pattern multiple features together (e.g. a boss + counterbore hole as one seed), first
    group them with creo_group_features (or a feature_group op) and pass the group's label as
    leader (Creo native PRO_GROUP_PATTERN).

    axis is a bare {kind:'axis',id:N} geometry selection or
    {kind:'datum_axis_feature',label:'axis_label'}. For compatibility, a
    {kind:'datum_feature',label:'axis_label'} in this parameter means an axis
    and is normalized to datum_axis_feature. A datum_plane or surface cannot
    substitute for an axis. Axis must precede the leader; use an independent
    datum axis and creo_reorder_features (or put datum_axis, reorder_features and
    axis_pattern in one creo_execute_plan) if necessary.

    regen_method is the pattern's native regeneration option (BUG-211/BUG-230):
    'general' (default; boolean-merges intersecting instances with the model),
    'varying' (instances may vary in size but may not intersect each other) or
    'identical' (skips geometry intersection and produces non-manifold overlapping
    shells with ~count*volume if instances intersect — always use 'general' when
    instances overlap). Each pattern receipt reports volume_before_mm3,
    volume_after_mm3, volume_delta_mm3 and regen_method (with
    non_merged_overlap_warning if identical produces ~count*volume).
    """
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="axis_pattern",
                label=label,
                leader=leader,
                axis=axis,
                count=count,
                increment_deg=increment_deg,
                regen_method=regen_method,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_linear_pattern(
    model_id: str,
    expected_revision: int,
    label: str,
    leader: str | int,
    direction: list[float],
    spacing: float,
    count: int = 2,
    flip: bool = False,
) -> dict[str, Any]:
    """Create a native direction-driven linear pattern of a solid feature or MCP feature group.

    direction is a unit vector [dx,dy,dz] in model coordinates (bound to an
    existing straight edge or planar face normal); spacing is centre-to-centre
    distance in mm; count includes the leader (>= 2); flip reverses direction.
    Always regenerates with PRO_PAT_GENERAL so overlapping instances boolean-merge
    and reports volume_before_mm3, volume_after_mm3, volume_delta_mm3.
    """
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="linear_pattern",
                label=label,
                leader=leader,
                direction=direction,
                spacing=spacing,
                count=count,
                flip=flip,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_transform_geometry(
    model_id: str,
    expected_revision: int,
    label: str,
    references: list[dict[str, Any]],
    translation: list[float] | None = None,
    rotation: list[float] | None = None,
    coordinate_system: dict[str, Any] | None = None,
    keep_original: bool = False,
) -> dict[str, Any]:
    """Create a native rigid transform of whole solid bodies or quilts/datums/curves. Rotation X,Y,Z precedes translation, about fixed supplied csys axes. Each rotation component must stay inside -180..180 degrees: a larger request is refused before submission and the error names the equivalent angle (225 becomes -135), because the kernel only uses that interval. keep_original copies are native features that accumulate inside the same body: every copy takes the whole current body, so an appended copy can fail when it overlaps the copies already there. The failure follows the model state and the angle, not the copy count, and splitting the copies into smaller batches does not avoid it (measured on Creo 12.4), so keep one copy set in one plan and use a separate model when a fixed-original copy is needed. A failure carries failed_transform with the backend, requested and normalized angles, reference count, keep_original and a bounded selection block (requested body ids, selected surface count, model counts at op start); the whole plan rolls back. Body moves use FlexMove and may require Flexible Modeling license. Does not rotate the camera."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="geometry_transform",
                label=label,
                references=references,
                translation=[0, 0, 0] if translation is None else translation,
                rotation=[0, 0, 0] if rotation is None else rotation,
                coordinate_system={"kind": "default_csys"}
                if coordinate_system is None
                else coordinate_system,
                keep_original=keep_original,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_set_geometry_transform(
    model_id: str,
    expected_revision: int,
    feature: str,
    translation: list[float],
    rotation: list[float],
) -> dict[str, Any]:
    """Change a native transform's translation and rotation in place; preserves its feature ID and regenerates downstream geometry. Rotation components share the -180..180 degree range and report the equivalent angle when out of range."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="set_geometry_transform",
                feature=feature,
                translation=translation,
                rotation=rotation,
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_delete_feature(
    model_id: str,
    expected_revision: int,
    targets: list[str | int] | str | int,
    action: Literal["delete", "suppress", "resume"] = "delete",
    include_dependencies: bool = True,
    purge_label: bool = False,
) -> dict[str, Any]:
    """Delete, suppress or resume one or more features in a part/sheetmetal model (FEAT-144/FEAT-149).

    Wraps the native feature_state operation as a direct tool so callers can roll back or remove
    a single mistaken feature without rebuilding the whole part. targets accepts a single feature
    label / native feature ID or a list of them. action defaults to 'delete' (also accepts
    'suppress' and 'resume'). include_dependencies=True (default) automatically expands dependent
    child features and auto-created support datums; set False for strict explicit-only deletion.
    By default deleted labels become tombstones and cannot be reused; pass purge_label=True with
    action='delete' to release the deleted labels so they can be reused for a clean rebuild.
    After deletion the job receipt reports the updated volume_mm3, total_surface_area_mm2 and counts."""
    target_list = targets if isinstance(targets, list) else [targets]
    op: dict[str, Any] = dict(
        op="feature_state",
        action=action,
        targets=target_list,
        include_dependencies=include_dependencies,
    )
    if purge_label:
        op["purge_label"] = True
    return await _facade.invoke(
        general.submit,
        [op],
        model_id,
        None,
        expected_revision,
    )


TOOLS = (
    (creo_update_sketch_geometry, CREATE),
    (creo_group_features, CREATE),
    (creo_reorder_features, CREATE),
    (creo_delete_feature, CREATE),
    (creo_axis_pattern, CREATE),
    (creo_linear_pattern, CREATE),
    (creo_transform_geometry, CREATE),
    (creo_set_geometry_transform, CREATE),
)
