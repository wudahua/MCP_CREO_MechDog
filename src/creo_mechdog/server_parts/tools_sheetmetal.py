"""Sheetmetal wall, flange, unbend and flat-pattern tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.server_parts.base import CREATE


async def creo_new_sheetmetal(
    model_name: str | None = None,
    template: Literal["conversion", "native_planar"] = "conversion",
    replace_if_exists: bool = False,
) -> dict[str, Any]:
    """Prepare a metric sheetmetal model. `template` decides which first wall it can host.

    template="conversion" (default) starts from the solid template; the first wall is created
    by creo_sheetmetal_wall, whose thin extrusion converts the body to sheetmetal.
    template="native_planar" starts from Creo's own sheetmetal template, which is the only kind
    of part that can host creo_sheetmetal_planar_wall (the native unattached planar wall); a
    solid-template part cannot be switched to the sheetmetal subtype later. Wait for this job's
    terminal state before submitting wall operations. creo_execute_plan without model_id creates
    a plain part by default and never converts an existing solid part into sheetmetal implicitly.
    """
    receipt = await _facade.invoke(
        general.submit,
        [],
        None,
        model_name,
        model_type="sheetmetal",
        template_name=("mmns_part_sheetmetal_abs.prt" if template == "native_planar" else None),
        replace_if_exists=replace_if_exists,
    )
    if isinstance(receipt, dict):
        # BUG-240: the default template cannot host the native planar wall, and
        # the failure only surfaced later at the wall operation. Name the route
        # this model can host so the caller does not have to rediscover it.
        receipt["sheetmetal_template"] = template
        receipt["native_template_file"] = (
            "mmns_part_sheetmetal_abs.prt"
            if template == "native_planar"
            else "mmns_part_solid_abs.prt"
        )
        receipt["first_wall_route"] = (
            "creo_sheetmetal_planar_wall" if template == "native_planar" else "creo_sheetmetal_wall"
        )
        receipt["supported_first_wall_ops"] = (
            ["sheetmetal_planar_wall", "sheetmetal_base_flange"]
            if template == "native_planar"
            else ["sheetmetal_wall"]
        )
        if template != "native_planar":
            receipt["template_hint"] = (
                "This model uses the conversion template: build its first wall with "
                "creo_sheetmetal_wall. creo_sheetmetal_planar_wall needs a model created with "
                'creo_new_sheetmetal(template="native_planar").'
            )
    return receipt


async def creo_sheetmetal_wall(
    model_id: str,
    expected_revision: int,
    label: str,
    sketch: str | int,
    depth: float,
    thickness: float,
    direction: Literal["positive", "negative"] = "positive",
) -> dict[str, Any]:
    """Create the first flat sheetmetal wall from an open straight-line sketch, depth and thickness.

    Frame contract: depth grows one-sided along the signed sketch normal (direction=positive
    grows toward +normal, direction=negative toward -normal); thickness is the sheet gauge
    spread centered on the sketch line, in-plane perpendicular to it. Standard horizontal
    base plate (185x232x1, bbox X+-92.5/Y+-116/Z[0,1], COG (0,0,0.5)): sketch on YZ with
    offset 92.5, one open line (-116,0.5)->(116,0.5), then depth=185, thickness=1,
    direction=negative (see examples/sheetmetal_base_yz.json). The wall_contract echo
    reports the measured frame (frame.sketch_normal/depth_direction/thickness_direction/
    material_side), wall_face_ids (the green/white faces a flange attaches to) and the
    measured part thickness - volume alone cannot reveal a swapped depth/thickness pair or
    the wrong wall-face orientation, so compare the echo against your target axes. When
    thickness >= depth a non-blocking parameter_hint restates the measured axes; legal
    thick gauges are never rejected. The native tree contains the driving sketch, thin
    extrusion and sheetmetal conversion. Use flange tools for subsequent bent walls.
    Curved or closed first-wall sketches are not validated.
    """
    return await _facade.invoke(
        general.submit,
        [
            {
                "op": "sheetmetal_wall",
                "label": label,
                "sketch": sketch,
                "depth": depth,
                "thickness": thickness,
                "direction": direction,
            }
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_sheetmetal_planar_wall(
    model_id: str,
    expected_revision: int,
    label: str,
    thickness: float,
    length: float | None = None,
    width: float | None = None,
    profile: list[list[float]] | None = None,
    plane: Literal["XY", "XZ", "YZ"] = "XY",
    direction: Literal["positive", "negative"] = "positive",
    origin: list[float] | None = None,
) -> dict[str, Any]:
    """Create the first sheetmetal wall as a native unattached planar wall.

    The wall is Creo's Fill tree with the sheetmetal branch, so it needs a model created by
    creo_new_sheetmetal(template="native_planar") that still has no geometry; this direct route
    needs the sheetmetal subtype, so a solid-template sheetmetal model is refused natively (it
    keeps its revision and stays editable). The rectangle runs 0..length along the sketch u axis
    and 0..width along v on `plane`; direction=positive grows toward the reported sketch normal,
    direction=negative toward the opposite side, verified on XY, XZ and YZ. `origin=[u0,v0]` (mm,
    optional) starts the rectangle at u0,v0 instead, e.g. origin=[-92.5,-116] with
    185x232x1 spans [-92.5,-116]..[92.5,116] around the model origin; the plane frame and the
    growth direction are unchanged and a resize keeps the recorded origin. The op also creates
    the feature <label>_sk, so both names must be free (the plan is refused when either name
    exists, was deleted, or repeats inside the same plan). Verification is measured, not echoed:
    read the planar_wall block on the job result (creo_get_job detail=compact keeps it) with
    feature_id, origin, dimension_count (4+ point dimensions, so a square is not silently
    under-constrained), volume_mm3, thickness_validation (status, source, value_mm, reason,
    context), and the signed envelope (envelope.u/v/n min/max). thickness_validation is the
    source-aware gauge verdict. thickness_measured_mm/thickness_verified describe only the body
    API readback; they can remain null/false when geometry_normal_span verifies the gauge.
    thickness_api_scope/thickness_api_reason and thickness_fallback_source explain that case. Use
    creo_resize_sheetmetal_planar_wall to change the rectangle; do not rebuild the wall. A flange
    can attach to this wall, which then makes the wall a parent of that feature.

    MCP-P10-04: pass `profile` ([[u,v],...], closed automatically, no repeated final point,
    3..200 points) instead of length/width to build a non-rectangular first wall in one feature;
    the receipt reports form="polygon", profile_area_mm2 and the measured envelope. Holes are not
    supported yet, and a polygon wall cannot be resized in place.
    """
    operation: dict[str, Any] = {
        "op": "sheetmetal_planar_wall",
        "label": label,
        "plane": plane,
        "thickness": thickness,
        "direction": direction,
        "origin": list(origin) if origin is not None else [0.0, 0.0],
    }
    if profile is not None:
        operation["profile"] = [list(point) for point in profile]
    else:
        operation["length"] = length
        operation["width"] = width
    payload = await _facade.invoke(
        general.submit,
        [operation],
        model_id,
        None,
        expected_revision,
    )
    return payload


async def creo_sheetmetal_attached_wall(
    model_id: str,
    expected_revision: int,
    label: str,
    thickness: float,
    length: float | None = None,
    width: float | None = None,
    profile: list[list[float]] | None = None,
    plane: Literal["XY", "XZ", "YZ"] = "XY",
    direction: Literal["positive", "negative"] = "positive",
    origin: list[float] | None = None,
    body_id: int | None = None,
) -> dict[str, Any]:
    """Add a rectangular or closed-polygon planar wall (pad/boss) into an existing sheetmetal body.

    MCP-P10-03 / FEAT-125 (MCP-12): Creo's Fill tree documents the selected-body branch
    (PRO_E_BODY_USE=PRO_BODY_USE_SELECTED + PRO_E_BODY_SELECT), so this op merges the
    new wall's material into one existing sheetmetal body instead of creating a second
    body or failing like a solid extrude add. Pass either length+width (rectangle) or
    profile=[[u,v], ...] (closed polygon, 3..200 vertices). The wall inherits the part
    sheet gauge; `thickness` is checked against the measured gauge and never re-drives
    SMT_THICKNESS.
    """
    operation: dict[str, Any] = {
        "op": "sheetmetal_attached_wall",
        "label": label,
        "thickness": thickness,
        "plane": plane,
        "direction": direction,
        "origin": list(origin) if origin is not None else [0.0, 0.0],
    }
    if profile is not None:
        operation["profile"] = profile
    if length is not None:
        operation["length"] = length
    if width is not None:
        operation["width"] = width
    if body_id is not None:
        operation["body_id"] = body_id
    return await _facade.invoke(general.submit, [operation], model_id, None, expected_revision)


async def creo_resize_sheetmetal_planar_wall(
    model_id: str,
    expected_revision: int,
    feature: str,
    length: float,
    width: float,
) -> dict[str, Any]:
    """Resize a native planar wall in place, keeping its feature identity and gauge.

    The resize drives the wall's own sketch coordinate dimensions, so the wall feature id and
    the sheet thickness do not change and unrelated constraints are not rebuilt. Only walls
    created by creo_sheetmetal_planar_wall can be resized; a wall with downstream dependencies
    (child features, e.g. a flange attached to it), an unknown label or a wall made by another
    operation is refused before a job exists instead of being silently rebuilt. Before editing,
    the gauge is re-read from the saved file, so a wall whose thickness did not survive a
    save/reload is refused too. Verify with the planar_wall block on the job result (creo_get_job
    detail=compact keeps it): feature_id must equal feature_id_before, feature_id_unchanged must
    be true, volume_mm3 must equal length*width*thickness, both thickness_validation and
    thickness_loaded_validation must verify the recorded gauge in their stated contexts, and
    the signed envelope must match the recorded direction. thickness_measured_mm and
    thickness_loaded_mm are body API readbacks only; either can be null when a validated
    geometry_normal_span fallback is used. The corresponding *_api_scope, *_api_reason and
    *_fallback_source fields explain the API result and fallback.
    """
    payload = await _facade.invoke(
        general.submit,
        [
            {
                "op": "resize_sheetmetal_planar_wall",
                "feature": feature,
                "length": length,
                "width": width,
            }
        ],
        model_id,
        None,
        expected_revision,
    )
    return payload


async def creo_sheetmetal_base_flange(
    model_id: str,
    expected_revision: int,
    label: str,
    section: list[dict[str, Any]],
    width: float,
    thickness: float,
    radius: float = 1.0,
    k_factor: float = 0.5,
    plane: Literal["XY", "XZ", "YZ"] | dict[str, Any] = "XY",
    origin: list[float] | None = None,
    expected_width_direction_world: list[float] | None = None,
    width_direction_tolerance_deg: float = 0.5,
    direction: Literal["positive", "negative"] = "positive",
    flip_thickness: StrictBool = False,
) -> dict[str, Any]:
    """Create a first sheetmetal wall from an open two-line (90 degree) chain, as two features.

    This is a COMPOSED operation, not one base-flange feature. `section` must be exactly two
    straight lines sharing one endpoint and perpendicular to each other (90 degree bend only);
    each line is {type:"line", start:[u,v,0], end:[u,v,0]} in sketch coordinates. The first leg
    becomes a native unattached planar wall (label, plus its sketch label_sk) and the second leg
    becomes a 90 degree flange (label_leg2) attached to that wall's free end edge - the edge is
    found by geometry from the wall's own measured frame, never by a guessed element id.

    Default contract (Creo 12.4.0.0, DEV-089 T3):
    - the sheet is thickened one-sided along +normal; the flange grows on the opposite side of
      the plate and its gauge stays inside the plate's end face;
    - `second_leg_mm` is the free second leg measured from the plate's outer face, so the native
      flange height is second_leg + thickness;
    - the composed envelope is first_leg x width x (second_leg + thickness);
    - Y = k_factor * pi / 2 is passed to the flange; k_factor must be in (0, 1];
    - the composed volume is (first_leg + second_leg) * width * thickness minus the quarter
      annulus between radius and radius + thickness, and the job fails if the measured volume or
      the signed envelope leaves that bound (1 mm3 or 0.5%, whichever is larger).
    Only the chain's leg lengths and its 90 degree corner reach the features; `origin=[u0,v0]`
    shifts the whole rectangle in the sketch frame like creo_sheetmetal_planar_wall. Because the
    wall is a first wall, the model must be an empty sheetmetal model from
    creo_new_sheetmetal(template="native_planar"). The label is limited to 22 characters (the
    operation also creates <label>_sk and <label>_leg2), and all three names must be free.
    Verification is measured: read the operation result's composed_features (the two real
    features with their ids), first_leg_mm/second_leg_mm/width_mm/thickness_mm/radius_mm/
    k_factor/y_factor, volume_mm3 against expected_volume_mm3, and envelope.u/v/n.

    A dictionary plane sets a verified support reference and optional origin/u_axis;
    width runs along the resulting v axis, including model X on a suitable frame.
    direction selects the initial wall's signed gauge side. flip_thickness=true
    extends the flange gauge past the first wall's free end by the sheet thickness.

    expected_width_direction_world / width_direction_tolerance_deg are the same assertion
    creo_execute_plan accepts (BUG-129): when the measured width direction differs from the
    expected world vector by more than the tolerance, the job fails and rolls back. They only
    assert; they never rotate the wall, so a mismatch means choosing another plane or the
    planar_wall + flange path.
    """
    operation: dict[str, Any] = {
        "op": "sheetmetal_base_flange",
        "label": label,
        "plane": plane,
        "section": section,
        "width": width,
        "thickness": thickness,
        "radius": radius,
        "k_factor": k_factor,
        "origin": list(origin) if origin is not None else [0.0, 0.0],
    }
    if direction != "positive":
        operation["direction"] = direction
    if flip_thickness is not False:
        operation["flip_thickness"] = flip_thickness
    if expected_width_direction_world is not None:
        operation["expected_width_direction_world"] = list(expected_width_direction_world)
        operation["width_direction_tolerance_deg"] = width_direction_tolerance_deg
    payload = await _facade.invoke(
        general.submit,
        [operation],
        model_id,
        None,
        expected_revision,
    )
    return payload


async def creo_sheetmetal_flange(
    model_id: str,
    expected_revision: int,
    label: str,
    edge: Annotated[
        dict[str, Any],
        Field(
            description=(
                "Bare edge selection without a reference/edge wrapper. Use {kind:'edge',id:N} "
                "with the current id from creo_inspect_model, or {kind:'edge_geometry',"
                "endpoints_mm:[[x,y,z],[x,y,z]],tolerance_mm:1e-6} naming the two straight-edge "
                "endpoints in millimetres: the native side re-queries the model on every "
                "operation and requires exactly one undirected match, so the plan survives a "
                "rebuild that renumbers edges."
            )
        ),
    ],
    height: float,
    angle: float = 90,
    radius: float = 1,
    flip: bool = False,
    y_factor: float = 0.5,
    relief: Annotated[
        dict[str, Any] | None,
        Field(
            description=(
                "Optional bend-end relief {type:'none'|'rip'|'stretch'|'rectangular'|'obround', "
                "ends:'both'|'side1'|'side2', width:model units, depth:model units}. "
                "Omit it for the previous behaviour (no relief on either end). rectangular "
                "and obround require width>0 and depth>=0 (absolute model units, not "
                "scaled by the sheet thickness); rip and stretch take no width/depth. "
                "param, corner relief and edge rips are not supported; miter cuts are only "
                "the flange-time miter_cuts section, never bend-end relief. "
                "Relief is fixed when the flange is created: change it by "
                "deleting/re-creating the flange, not in place."
            )
        ),
    ] = None,
    end_trim_mm: Annotated[
        float | None,
        Field(
            description=(
                "Optional positive length in model units: shorten the wall at both chain "
                "ends (both depth sides become blind with this offset). Omit it for the "
                "full-edge wall. Diagnostic use first: run one free-wall probe before "
                "trusting the trimmed geometry."
            )
        ),
    ] = None,
    miter_cuts: Annotated[
        dict[str, Any] | None,
        Field(
            description=(
                "Optional native miter cuts {width:model units>0, offset:model units>=0; "
                "offset defaults to width}, written as the literal BLIND width/offset of "
                "the flange's own PRO_E_SMT_MTR_CUTS section. This is the only way a flange "
                "whose attachment-edge ends abut existing bends passes the "
                "adjacent_bend_ends guard (without it the wall is still refused before "
                "create). The element-tree echo is read back from the created feature; the "
                "geometry a given width/offset removes is not quantified yet."
            )
        ),
    ] = None,
    flip_thickness: StrictBool = False,
    bend_position: Literal[
        "profile_on_edge", "bend_outside", "offset_bend_apex", "offset_bend_start"
    ] = "profile_on_edge",
    bend_position_offset_mm: float | None = None,
    auto_relief: StrictBool = True,
) -> dict[str, Any]:
    """Attach a native bent flange to a sheetmetal edge. The section exposes named height for dimension edits.

    height is the total flange depth in mm from the parent wall's outer reference face to
    the flange free edge (including the bend zone). flip reverses the flange fold direction
    (up vs down relative to the attachment face). flip_thickness=true places the flange
    gauge past the free end of the parent wall on the validated straight 90-degree route;
    by default the gauge stays within the end face. bend_position sets native
    PRO_E_SMT_WALL_HEIGHT_TYPE (ProBendPosition): 'profile_on_edge' (default) places the
    flange profile on the edge; 'bend_outside' (PRO_BEND_POSITION_BEND_OUTSIDE) appends the
    bend outside the attachment edge without widening the blank; 'offset_bend_apex' and
    'offset_bend_start' offset the bend by bend_position_offset_mm.

    A wall whose attachment-edge end is adjacent to an existing bend is rejected before
    creation (failure_reason=adjacent_bend_ends) unless the request carries miter_cuts.
    Attachable edges are the boundaries of the green/white wall faces (wall_contour_check
    in creo_inspect_model reports eligible|ineligible|unknown per edge); an edge shared by
    two side/rim surfaces is refused with PRO_TK_BAD_CONTEXT (-8). Optional relief adds
    bend-end relief; auto_relief (default true) rebuilds once with rip/both only when
    adjacent material loss is measured.
    """
    operation: dict[str, Any] = {
        "op": "sheetmetal_flange",
        "label": label,
        "edge": edge,
        "height": height,
        "angle": angle,
        "radius": radius,
        "flip": flip,
        "y_factor": y_factor,
        "bend_position": bend_position,
        "auto_relief": auto_relief,
    }
    if bend_position_offset_mm is not None:
        operation["bend_position_offset_mm"] = bend_position_offset_mm
    if flip_thickness is not False:
        operation["flip_thickness"] = flip_thickness
    if relief is not None:
        operation["relief"] = relief
    if end_trim_mm is not None:
        operation["end_trim_mm"] = end_trim_mm
    if miter_cuts is not None:
        operation["miter_cuts"] = miter_cuts
    return await _facade.invoke(general.submit, [operation], model_id, None, expected_revision)


async def creo_sheetmetal_unbend(
    model_id: str,
    expected_revision: int,
    label: str,
    fixed_surface: dict[str, Any],
    references: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Unbend a native sheetmetal part about a fixed surface. Omit references to unbend all bends.

    fixed_surface is a bare reference object such as {"kind":"surface","id":N} taken from
    model inspection: the geometry kept fixed while the selected bends unfold. references
    selects individual bends to unbend; omitting them targets all bends. A datum_plane or
    edge reference is rejected before any feature exists. wall_contract.wall_face_ids of
    the base wall lists the wall faces; whether the chosen geometry can actually stay
    fixed is decided by the native executor and must be proven per case - there is no
    blanket "any surface works" guarantee."""
    return await _facade.invoke(
        general.submit,
        [
            {
                "op": "sheetmetal_unbend",
                "label": label,
                "fixed_surface": fixed_surface,
                "references": references or [],
            }
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_sheetmetal_flat_pattern(
    model_id: str, expected_revision: int, label: str, fixed_surface: dict[str, Any]
) -> dict[str, Any]:
    """Create a native flat-pattern feature about a fixed sheetmetal surface.

    fixed_surface is a bare reference object such as {"kind":"surface","id":N} taken from
    model inspection; a datum_plane or edge reference is rejected before any feature
    exists, and the native executor decides whether that geometry can stay fixed (proven
    per case, no blanket guarantee)."""
    return await _facade.invoke(
        general.submit,
        [
            {
                "op": "sheetmetal_flat_pattern",
                "label": label,
                "fixed_surface": fixed_surface,
                "references": [],
            }
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_sheetmetal_bend_back(
    model_id: str,
    expected_revision: int,
    label: str,
    fixed_surface: dict[str, Any],
    references: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Refold previously unbent sheetmetal about a fixed surface. Omit references to bend back all bends.

    fixed_surface is a bare reference object such as {"kind":"surface","id":N} taken from
    model inspection; a datum_plane or edge reference is rejected before any feature
    exists, and the native executor decides whether that geometry can stay fixed (proven
    per case, no blanket guarantee)."""
    return await _facade.invoke(
        general.submit,
        [
            {
                "op": "sheetmetal_bend_back",
                "label": label,
                "fixed_surface": fixed_surface,
                "references": references or [],
            }
        ],
        model_id,
        None,
        expected_revision,
    )


TOOLS = (
    (creo_new_sheetmetal, CREATE),
    (creo_sheetmetal_wall, CREATE),
    (creo_sheetmetal_planar_wall, CREATE),
    (creo_sheetmetal_attached_wall, CREATE),
    (creo_resize_sheetmetal_planar_wall, CREATE),
    (creo_sheetmetal_base_flange, CREATE),
    (creo_sheetmetal_flange, CREATE),
    (creo_sheetmetal_unbend, CREATE),
    (creo_sheetmetal_flat_pattern, CREATE),
    (creo_sheetmetal_bend_back, CREATE),
)
