"""Model creation, seed and plan-execution tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog import plan_files, seeds
from creo_mechdog.ir_compiler import IRValidationError, compile_ir
from creo_mechdog.schema import (
    AirfoilProfile,
    AirfoilSketchOp,
    AirfoilStation,
    AirfoilValues,
    Operation,
    SketchOp,
    dump_plan_operations,
)
from creo_mechdog.server_parts.base import CREATE, READ


async def creo_new_part(model_name: str | None = None) -> dict[str, Any]:
    """Create a new metric native part with datum planes and coordinate system. Returns model_id and job_id. model_name: 1-31 chars of lowercase letters/digits/underscores, letter or digit first; uppercase input is normalized to lowercase."""
    return await _facade.invoke(general.submit, [], None, model_name)


async def creo_new_loft_part(
    sections: Annotated[list[SketchOp | AirfoilSketchOp], Field(min_length=2, max_length=20)],
    seed_file: str | None = None,
    seed_feature_id: int | None = None,
    label: str = "loft",
    model_name: str | None = None,
    assertions: dict[str, Any] | None = None,
    interpolation: Literal["straight", "smooth"] = "straight",
    response_detail: Literal["full", "compact"] = "full",
) -> dict[str, Any]:
    """Create a NEW metric part with a native solid Blend by rebinding a verified seed (2-20 XY sections).

    Omit seed_file and seed_feature_id to auto-select a bundled seed matching section count and
    interpolation ('straight'|'smooth'). Call creo_list_seeds or creo_get_recipe(topic='solid_blend_and_seeds')
    for verified combinations and limits.
    """
    return await _facade.invoke(
        general.new_loft_part,
        seed_file,
        seed_feature_id,
        [s.model_dump(exclude_none=True) for s in sections],
        label,
        model_name,
        assertions,
        interpolation,
        response_detail,
    )


async def creo_list_seeds() -> dict[str, Any]:
    """Discover bundled/registered native Blend seeds and verify their SHA256. available means matching file bytes only, not current Creo compatibility; listing never connects to Creo and never trial-loads a seed. seed_build_version is null when provenance is unknown; native_compatibility contains bounded historical loads tied to seed SHA256 and native release/session. External Creo 9 reported the tested seeds failing with -16 and a Creo 10 three-section success is on record; the current session and the other seeds are unverified. No manual paths/feature IDs are needed for auto-selected lofts."""
    return await _facade.invoke(seeds.list_seeds)


async def creo_validate_seed(seed_name: str) -> dict[str, Any]:
    """Verify a seed's file hash/provenance without connecting Creo and without trial-loading it. available means matching file bytes only, not current Creo compatibility. Unknown seed_build_version stays null; native_compatibility observations are historical, never proof of current-session compatibility. Native load/type/count/mode are additionally checked on actual loft creation and reported separately from overall modeling success."""
    return await _facade.invoke(seeds.validate_seed, seed_name)


async def creo_install_seed_library(
    directory: str | None = None, archive_file: str | None = None
) -> dict[str, Any]:
    """Register a local verified library, install its original ZIP, or verify the bundled library. Preserves existing files; never downloads or executes code."""
    return await _facade.invoke(seeds.install_seed_library, directory, archive_file)


async def creo_execute_plan(
    operations: list[Operation] | None = None,
    model_id: str | None = None,
    model_name: str | None = None,
    expected_revision: int | None = None,
    assertions: dict[str, Any] | None = None,
    model_type: Literal["part", "sheetmetal", "assembly", "drawing"] = "part",
    timeout_seconds: int | None = None,
    plan_file: str | None = None,
    response_detail: Literal["full", "compact"] = "full",
    wait_seconds: float | None = None,
) -> dict[str, Any]:
    """Execute an ordered general feature plan. Omit model_id to create a new model of
    model_type ("part" by default).

    timeout_seconds optionally raises this job's executor budget above the
    server default (generic_timeout_seconds, normally 600) for large models;
    accepted range 60-7200, omitted = server default and unchanged behaviour. The
    job report echoes the effective budget and whether it came from the job or
    the server. A longer budget is an upper bound only: a job stops when it
    finishes, and it is still only one serial Toolkit channel.

    Sheetmetal work must first create the model with creo_new_sheetmetal and wait for its
    terminal job state, then submit wall/flange operations with model_id and
    expected_revision; execute_plan never converts an existing solid part into sheetmetal
    implicitly.

    Sketch/extrude/revolve and later features reference earlier feature labels.
    Existing models require expected_revision. Stops at first error; existing models
    roll back to their saved checkpoint. assertions supports require_solid and volume_mm3.

    An extrude may name one closed region of an earlier sketch with
    region={signature_yz_mm, frame?, tolerance_mm?} instead of consuming the whole
    sketch (FEAT-069/P1). The signature is matched offline against the sketch's own
    entity endpoints; exactly one loop must match. A derived sketch with the same
    plane and copied entities is inserted immediately before the extrude, and the
    response/job record carries region_adaptation (source label, derived label,
    signature hash, entity names). Only coordinate-defined sketches with simple
    closed loops are accepted; circles/rectangles/ellipses cannot be named by a
    boundary signature, and this is not a native sketch-region selection.

    Main-plane offset is a plane_coordinate: XY -> origin [0,0,offset], normal [0,0,1];
    YZ -> origin [offset,0,0], normal [1,0,0]; XZ -> origin [0,offset,0], normal
    [0,-1,0] (negative Y). Extrude/revolve direction ("positive"/"negative") is
    relative to that normal, so on XZ "positive" moves toward smaller Y. The plane
    offset is a global model coordinate on the plane's own axis, not a distance
    along the normal.
    Sketch dimensioning: an interpolating entity type "spline" cannot use
    dimensioning="coordinates" (Creo's standard point references expose no internal
    interpolation-point index). Use dimensioning="autodim" with an explicit
    geometry_tolerance_mm, for example 0.001; the solved curve is still measured against
    every input point and an over-tolerance solve is refused. The exact "b_spline"
    control-point form does accept coordinates; reusing the same points as b_spline
    control_points changes the curve.
    Extrude depth_type="through_all" is cut-only; an add/surface extrusion with it is
    refused before any job exists (use blind with the known total length, or
    direction="symmetric" with depth = total length for a both-sides boss). With
    direction="symmetric" depth is the total length: depth/2 on each side.
    Assembly poses (assemble_component / component_placement) take translation in mm
    and either XYZ Euler degrees or a row-vector 3x3 rotation_matrix
    (p_parent = p_local * rotation_matrix + translation, rows = local X/Y/Z axes),
    orthogonal with det +1 within 1e-7 and never repaired: orthonormalize a pose table
    rounded to a few decimals on the client first (x = normalize(X);
    y = normalize(Y - (Y.x)*x); z = cross(x, y); rows = [x, y, z]).
    Each accepted input yields one result with a zero-based index, execution_status
    (succeeded/failed/not_executed/unknown) and effect_status
    (committed/rolled_back/no_effect/unknown); succeeded only reports execution, not
    the final transaction outcome.
    feature_state delete/suppress/resume changes existing part/sheetmetal features by
    explicit label or nonnegative feature ID. By default (include_dependencies=true),
    non-system-required dependent/companion features are included automatically and
    reported in auto_included_dependencies; this also covers the auto-created no_name
    support datums Creo removes with the parent. Set include_dependencies=false to
    require every affected dependency to be listed (a missing one returns the
    dependency list and a copyable suggested_targets array). Deleted labels
    are tombstones and cannot be reused; resume applies only to suppressed targets.
    round/chamfer use `size` (mm); as a standalone-tool alias they also accept
    radius (round) or distance (chamfer), but providing the alias together with
    size is rejected instead of silently preferring one.
    reorder_features is supported inside operations alongside datum_axis,
    axis_pattern and linear_pattern. mirror supports geometry/whole-part references
    natively (ProMirror.h disallows raw PRO_FEATURE items), while inside
    creo_execute_plan a mirror op referencing same-plan coordinate extrude(s) (or
    ExtrudeOp.mirror_plane) is automatically expanded into mirrored sketch + extrude
    across principal planes (XY/XZ/YZ), including chained mirrors.
    Quick field examples for common plan-only/lifecycle ops:
    - feature_state: {"op":"feature_state","action":"delete"|"suppress"|"resume","targets":["label_or_id",...],"include_dependencies":true}
    - linear_pattern: {"op":"linear_pattern","label":"pat","leader":"feat_label","direction":[1,0,0],"spacing":20.0,"count":4}
    - axis_pattern: {"op":"axis_pattern","label":"pat","leader":"feat_label","axis":{"kind":"datum_axis_feature","label":"ax"},"count":4,"increment_deg":90,"regen_method":"general"}
    - mirror: {"op":"mirror","label":"mir","plane":{"kind":"datum_feature","label":"RIGHT"}}
    A plan supports at most 200 operations (hard limit; exceeding 200 raises an
    error and is never truncated). Receipts report operations_received alongside
    operation_count/operations_accepted.

    plan_file is an alternative to operations: an absolute local JSON file holding
    just the operations array, for example:
        [
          {"op": "sketch", "label": "sk1", "plane": "XY", "entities": [...]},
          {"op": "extrude", "label": "b1", "sketch": "sk1", "depth": 10}
        ]
    Do NOT wrap the file in {"operations": [...]}; an object wrapper is rejected
    with PLAN_FILE_NOT_ARRAY. The file is read once (UTF-8, optional BOM), its
    bytes are hashed and reported back as plan_file.sha256, and duplicate keys,
    non-finite numbers, UNC/device paths and files over 16 MiB are refused. The
    parsed array then passes the same capability, revision, busy and transaction
    admission as an inline plan. Providing both operations and plan_file is
    rejected.

    response_detail="compact" (FEAT-023) returns job_id/model_id/status/revision,
    operation_count, the file inputs with their paths and already computed
    sha256, and the job/output directories instead of echoing the normalized
    operations. job_id, status and revision keep the same meaning and the job
    record keeps the full operation array, so creo_get_job still returns it.
    The default "full" is unchanged.

    The accepted receipt is the queue state, not the result: its revision is the
    value at submission (0 for a newly created model). Read the terminal
    revision, status and operation results from creo_get_job with this job_id.
    """
    plan_file_record: dict[str, Any] | None = None
    try:
        if plan_file is not None:
            if operations:
                raise ValueError(
                    "creo_execute_plan accepts either operations or plan_file, not both"
                )
            operations, plan_file_record = plan_files.load_plan_operations(plan_file)
            payload = operations
        else:
            if not operations:
                hint_tool = {
                    "assembly": "creo_new_assembly",
                    "sheetmetal": "creo_new_sheetmetal",
                    "drawing": "creo_new_drawing",
                }.get(model_type, "creo_new_part")
                raise ValueError(
                    "creo_execute_plan requires a non-empty operations list or plan_file; "
                    f"to create an empty {model_type} model use {hint_tool}"
                )
            payload = dump_plan_operations(operations)
    except (ValueError, OSError) as exc:
        raise ToolError(str(exc)) from None
    result = await _facade.invoke(
        general.submit,
        payload,
        model_id,
        model_name,
        expected_revision,
        assertions,
        model_type=model_type,
        timeout_seconds=timeout_seconds,
        response_detail=response_detail,
        _wait_seconds=wait_seconds,
    )
    if plan_file_record is not None and isinstance(result, dict):
        result["plan_file"] = plan_file_record
    return result


async def creo_create_airfoil_section(
    model_id: str,
    expected_revision: int,
    label: str,
    profile: AirfoilProfile,
    plane: Literal["XY", "XZ", "YZ"] | dict[str, Any] = "XY",
    offset: float = 0,
) -> dict[str, Any]:
    """Create a native symmetric NACA 00xx spline sketch. chord/origin are mm, twist is degrees about pivot_fraction of chord; finite trailing edge. Parameters can later be updated in place."""
    return await _facade.invoke(
        general.submit,
        [
            dict(
                op="airfoil_sketch",
                label=label,
                plane=plane,
                offset=offset,
                profile=profile.model_dump(),
            )
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_new_airfoil_blade(
    stations: Annotated[list[AirfoilStation], Field(min_length=2, max_length=20)],
    model_name: str | None = None,
    label: str = "blade_blend",
    interpolation: Literal["straight", "smooth"] = "smooth",
) -> dict[str, Any]:
    """Create a new native Blend from varying chord/thickness/twist NACA 00xx sections. Offset is span along +Z, sections lie on XY. Automatically selects a verified matching seed; 2 straight/smooth and 5 smooth are packaged. A failed native load keeps the original API, error code and stage plus the seed identity, SHA256 and the session release; the error alone never names the cause."""
    sections = []
    for index, station in enumerate(stations):
        profile = station.model_dump()
        offset = profile.pop("offset")
        sections.append(
            dict(
                op="airfoil_sketch",
                label=f"blade_section_{index + 1}",
                plane="XY",
                offset=offset,
                profile=profile,
            )
        )
    return await _facade.invoke(
        general.new_loft_part,
        None,
        None,
        sections,
        label,
        model_name,
        {"require_solid": True},
        interpolation,
    )


async def creo_set_airfoil_parameters(
    model_id: str, expected_revision: int, sketch: str, values: AirfoilValues
) -> dict[str, Any]:
    """Update an existing airfoil's chord, thickness_ratio, twist_deg, origin or pivot_fraction. Redefines the original native sketch and regenerates its dependents; does not recreate the Blend."""
    return await _facade.invoke(
        general.submit,
        [dict(op="update_airfoil", sketch=sketch, values=values.model_dump(exclude_none=True))],
        model_id,
        None,
        expected_revision,
    )


async def creo_execute_ir(
    ir: dict[str, Any],
    model_id: str | None = None,
    expected_revision: int | None = None,
    timeout_seconds: int | None = None,
    response_detail: Literal["full", "compact"] = "full",
    wait_seconds: float | None = None,
) -> dict[str, Any]:
    """Validate and execute a declarative Creo Feature Graph JSON IR batch.

    Requires schema_version='creo-ir/1.0', units='mm', and ordered nodes with
    unique labels and optional semantic_ref selectors (bbox_mm, normal, length_mm).
    Invalid IR is rejected offline with zero Creo calls. Call
    creo_get_recipe(topic='ir_and_semantic_refs') for the full IR grammar and examples.
    """
    try:
        compiled = compile_ir(ir, allow_external_refs=model_id is not None)
    except IRValidationError as exc:
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=str(exc))],
            structured_content=exc.payload,
        )
    result = await _facade.invoke(
        general.submit,
        compiled.operations,
        model_id,
        compiled.model_name if model_id is None else None,
        expected_revision,
        compiled.assertions,
        model_type=compiled.model_type,
        timeout_seconds=timeout_seconds,
        response_detail=response_detail,
        _wait_seconds=wait_seconds,
    )
    if isinstance(result, dict):
        result["ir_compilation"] = {
            "schema_version": compiled.schema_version,
            "units": compiled.units,
            "node_count": len(ir.get("nodes") or ()),
            "operation_count": len(compiled.operations),
            "node_to_labels": compiled.node_to_labels,
        }
    return result


TOOLS = (
    (creo_new_part, CREATE),
    (creo_new_loft_part, CREATE),
    (creo_list_seeds, READ),
    (creo_validate_seed, READ),
    (creo_install_seed_library, CREATE),
    (creo_execute_plan, CREATE),
    (creo_execute_ir, CREATE),
    (creo_create_airfoil_section, CREATE),
    (creo_new_airfoil_blade, CREATE),
    (creo_set_airfoil_parameters, CREATE),
)
