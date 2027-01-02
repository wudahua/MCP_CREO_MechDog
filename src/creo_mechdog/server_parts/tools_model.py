"""Model creation, seed and plan-execution tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import crosscad, model_replay, plan_files, seeds
from creo_mechdog import generic_bridge as general
from creo_mechdog.crosscad.compiler import detect_skeleton_ir
from creo_mechdog.ir_compiler import IRValidationError
from creo_mechdog.schema import (
    AirfoilProfile,
    AirfoilSketchOp,
    AirfoilStation,
    AirfoilValues,
    Operation,
    SketchOp,
    VerifyMode,
    dump_plan_operations,
)
from creo_mechdog.server_parts.base import CREATE, READ


async def creo_new_part(model_name: str | None = None) -> dict[str, Any]:
    """Create a new metric native part with datum planes and coordinate system. Returns model_id and job_id. model_name: 1-31 chars of lowercase letters/digits/underscores, letter or digit first; uppercase input is normalized to lowercase."""
    return await _facade.invoke(general.submit, [], None, model_name)


async def creo_new_loft_part(
    sections: Annotated[list[SketchOp | AirfoilSketchOp], Field(min_length=2, max_length=20)]
    | None = None,
    seed_file: str | None = None,
    seed_feature_id: int | None = None,
    label: str = "loft",
    model_name: str | None = None,
    assertions: dict[str, Any] | None = None,
    interpolation: Literal["straight", "smooth"] = "straight",
    response_detail: Literal["full", "compact", "poll", "summary"] = "full",
    plan_file: str | None = None,
    wait_seconds: float | None = None,
    replace_if_exists: bool = False,
) -> dict[str, Any]:
    """Create a NEW metric part with a native solid Blend by rebinding a verified seed (2-20 parallel XY/YZ/XZ sections).

    Scope is new_part_only for the Blend feature itself (creo_new_loft_part cannot insert a Blend
    into an already-existing part; when the resident callback is unavailable and you need multiple
    independent lofts, build each lofted body as a separate part and assemble with placement='fixed').
    Once created, the resulting part IS a normal editable part (model_id, revision=1) and CAN have
    subsequent non-loft features (sketch, extrude, revolve, hole, datum_axis, axis_pattern, round,
    etc.) appended directly via creo_execute_plan to stay a single part / single body.
    All sections must share one principal plane family ('XY' along Z, 'YZ' along X, or 'XZ' along Y)
    with strictly increasing offsets and simple non-self-intersecting closed loops (self-intersecting
    sections are rejected at admission time before launching Creo).
    Omit seed_file and seed_feature_id to auto-select a bundled seed matching section count and
    interpolation ('straight'|'smooth'). Ordinary Solid Blend exposes no endpoint tangency or
    tangent-stretch controls (3-section 'smooth' may bulge mid-span; add intermediate sections or
    use three-point-arc revolve(mode='add') for axisymmetric/orthogonal spindles). Call
    creo_list_seeds or creo_get_recipe(topic='solid_blend_and_seeds') for verified combinations
    and limits. Pass plan_file (an absolute local JSON array of 2-20 sketch/airfoil_sketch ops)
    instead of inline sections for large profiles, replace_if_exists=true to overwrite an existing
    same-name model in session, wait_seconds (default 12 s, capped at 25 s) for bounded inline
    waiting, and response_detail='summary'|'poll' for a minimal inline terminal receipt.
    """
    plan_file_record: dict[str, Any] | None = None
    try:
        if plan_file is not None:
            if sections:
                raise ValueError(
                    "creo_new_loft_part accepts either sections or plan_file, not both"
                )
            section_payload, plan_file_record = plan_files.load_plan_operations(plan_file)
        else:
            if not sections:
                raise ValueError(
                    "creo_new_loft_part requires 2-20 sections or a plan_file containing a JSON "
                    "array of 2-20 sketch/airfoil_sketch operations"
                )
            section_payload = [s.model_dump(exclude_none=True) for s in sections]
    except (ValueError, OSError) as exc:
        raise ToolError(str(exc)) from None
    submit_detail = "full" if response_detail == "full" else "compact"
    result = await _facade.invoke(
        general.new_loft_part,
        seed_file,
        seed_feature_id,
        section_payload,
        label,
        model_name,
        assertions,
        interpolation,
        submit_detail,
        replace_if_exists=replace_if_exists,
        _wait_seconds=wait_seconds,
        _inline_detail=response_detail,
    )
    if plan_file_record is not None and isinstance(result, dict):
        result["plan_file"] = plan_file_record
    if (
        isinstance(result, dict)
        and response_detail in ("summary", "poll")
        and result.get("response_detail") != response_detail
        and not result.get("inline_completed")
    ):
        result["requested_response_detail"] = response_detail
        result.setdefault(
            "response_detail_note",
            f"Queued submit receipts use {result.get('response_detail', 'compact')} shape while "
            "the job is running (wait_seconds max is 25s; volume_mm3/bounding_box_mm are omitted "
            f"until completion); poll creo_get_job(job_id=..., detail='{response_detail}') once "
            "completed to read top-level result.volume_mm3/bounding_box_mm/center_of_gravity_mm.",
        )
    return result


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
    replay_from_model_id: str | None = None,
    response_detail: Literal["full", "compact", "poll", "summary"] = "full",
    wait_seconds: float | None = None,
    verify_mode: VerifyMode = "final_reload",
    replace_if_exists: bool = False,
    skip_preview: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute an ordered general feature plan. Omit model_id to create a new model of
    model_type ("part" by default).

    Pass dry_run=true to run offline schema validation, plan adaptation, static preflight,
    and cached surface geometry_selector bbox checks without touching Creo or creating a job
    (returns native_called=false, valid=true/false). Operation-level dry_run inside
    round/chamfer/sheetmetal_bend dicts remains supported independently. On execution failure,
    read message and result.failed_operation; result.operations contains only the
    operations that completed before the failing one.

    In the compact tool profile, solid dress-ups and thin/shell features such as
    round, chamfer, shell, draft, hole, mirror, pattern, and extrude(thin=...) are all
    available directly as operations inside creo_execute_plan without separate standalone tools.

    wait_seconds controls bounded inline waiting on submit (default 12 s, capped at 25 s; pass
    wait_seconds=0 to return the queued job_id immediately). For longer jobs that return
    status='running', poll with creo_get_job(job_id, detail='poll', wait_seconds=60).

    assertions.volume_tolerance (alias volume_tolerance_mm3) is an ABSOLUTE tolerance in mm^3
    (default 0.01 mm^3, not a relative fraction).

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
    Use placement="fixed" (default) or "packaged" whenever passing a non-identity pose;
    placement="default" snaps to the assembly origin (PRO_ASM_DEF_PLACEMENT) and rejects
    non-zero translation or non-identity rotation/rotation_matrix.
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
    axis_pattern and linear_pattern. When axis_pattern references an independent
    datum_axis (and pure datum ancestors) created after the leader without
    depending on the leader, axis_pattern automatically reorders it before the
    leader and reports axis_auto_reordered=true. mirror supports geometry/whole-part references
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
    replay_record: dict[str, Any] | None = None
    try:
        source_modes = sum(
            [bool(operations), plan_file is not None, replay_from_model_id is not None]
        )
        if source_modes > 1:
            raise ValueError(
                "creo_execute_plan accepts only one of operations, plan_file, or "
                "replay_from_model_id"
            )
        if replay_from_model_id is not None:
            if model_id is not None:
                raise ValueError(
                    "replay_from_model_id creates a fresh rebuilt model and cannot be combined "
                    "with model_id (omit model_id so the original model is preserved)"
                )
            extracted = model_replay.extract_model_replay_plan(replay_from_model_id)
            if not extracted.get("replayable"):
                raise ValueError(
                    f"Cannot replay model {replay_from_model_id!r}: "
                    f"{extracted.get('reason') or 'plan not replayable'}"
                )
            payload = extracted["operations"]
            if extracted.get("source_model_type") in ("part", "assembly", "sheetmetal", "drawing"):
                model_type = extracted["source_model_type"]
            replay_record = {
                "source_model_id": extracted["source_model_id"],
                "source_model_name": extracted.get("source_model_name"),
                "source_revision": extracted.get("source_revision"),
                "source_job_ids": extracted.get("source_job_ids", []),
                "replayed_operation_count": extracted["operation_count"],
                "source_metrics": extracted.get("source_metrics"),
            }
        elif plan_file is not None:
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
                    "creo_execute_plan requires a non-empty operations list, plan_file, or "
                    f"replay_from_model_id; to create an empty {model_type} model use {hint_tool}"
                )
            payload = dump_plan_operations(operations)
    except (ValueError, OSError) as exc:
        raise ToolError(str(exc)) from None
    if dry_run:
        result = general.dry_run_plan(
            payload,
            model_id=model_id,
            model_name=model_name,
            expected_revision=expected_revision,
            assertions=assertions,
            model_type=model_type,
            timeout_seconds=timeout_seconds,
            verify_mode=verify_mode,
        )
        if plan_file_record is not None:
            result["plan_file"] = plan_file_record
        return result
    submit_detail = "full" if response_detail == "full" else "compact"
    result = await _facade.invoke(
        general.submit,
        payload,
        model_id,
        model_name,
        expected_revision,
        assertions,
        model_type=model_type,
        timeout_seconds=timeout_seconds,
        response_detail=submit_detail,
        verify_mode=verify_mode,
        replace_if_exists=replace_if_exists,
        skip_preview=skip_preview,
        _wait_seconds=wait_seconds,
        _inline_detail=response_detail,
    )
    if plan_file_record is not None and isinstance(result, dict):
        result["plan_file"] = plan_file_record
    if replay_record is not None and isinstance(result, dict):
        src_metrics = replay_record.get("source_metrics") or {}
        res_block = result.get("result") if isinstance(result.get("result"), dict) else None
        if res_block is not None:
            new_vol = res_block.get("volume_mm3")
            src_vol = src_metrics.get("volume_mm3")
            if isinstance(new_vol, (int, float)) and isinstance(src_vol, (int, float)):
                replay_record["volume_delta_mm3"] = round(float(new_vol) - float(src_vol), 6)
            new_area = res_block.get("total_surface_area_mm2")
            src_area = src_metrics.get("total_surface_area_mm2")
            if isinstance(new_area, (int, float)) and isinstance(src_area, (int, float)):
                replay_record["area_delta_mm2"] = round(float(new_area) - float(src_area), 6)
        result["replay_source"] = replay_record
    if (
        isinstance(result, dict)
        and response_detail in ("summary", "poll")
        and result.get("response_detail") != response_detail
        and not result.get("inline_completed")
    ):
        result["requested_response_detail"] = response_detail
        result.setdefault(
            "response_detail_note",
            f"Queued submit receipts use {result.get('response_detail', 'compact')} shape while "
            "the job is running (wait_seconds max is 25s; volume_mm3/bounding_box_mm are omitted "
            f"until completion); poll creo_get_job(job_id=..., detail='{response_detail}') once "
            "completed to read top-level result.volume_mm3/bounding_box_mm/center_of_gravity_mm.",
        )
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


_IR_COMPACT_REJECTION_MAX_ITEMS = 20
_IR_COMPACT_REJECTION_MAX_BYTES = 7800


def _crosscad_package_route_info(ir_file: str | None) -> dict[str, Any]:
    """Surface crosscad-package/1 manifest route metadata and native stage recipes on IR GAPs."""
    if not ir_file or not isinstance(ir_file, str):
        return {}
    try:
        from pathlib import Path

        p = Path(ir_file).expanduser()
        base = p.parent.resolve()
        info: dict[str, Any] = {}
        manifest: dict[str, Any] | None = None
        for folder in (base, base.parent):
            mpath = folder / "manifest.json"
            if mpath.is_file():
                try:
                    loaded = json.loads(mpath.read_text(encoding="utf-8"))
                except Exception:
                    loaded = None
                if isinstance(loaded, dict) and (
                    loaded.get("package_schema") == "crosscad-package/1"
                    or loaded.get("schema") == "crosscad-package/1"
                    or loaded.get("package") == "crosscad-package/1"
                ):
                    manifest = loaded
                    break
        if manifest is not None:
            if isinstance(manifest.get("recommended_route"), str):
                info["manifest_recommended_route"] = manifest["recommended_route"]
            if isinstance(manifest.get("creo_ir_direct_supported"), bool):
                info["manifest_creo_ir_direct_supported"] = manifest["creo_ir_direct_supported"]

        stem_name = p.name[: -len(".ir.json")] if p.name.endswith(".ir.json") else p.stem
        sibling_stages = base / f"{stem_name}.stages.json"
        stage_files = sorted(base.glob("*.stages.json")) if base.is_dir() else []
        if sibling_stages.is_file():
            info["native_stages_file"] = str(sibling_stages)
        elif stage_files:
            info["native_stages_files"] = [str(s) for s in stage_files[:5]]

        if manifest is not None or "native_stages_file" in info or "native_stages_files" in info:
            stages_hint = (
                f" Native stage recipes exist (e.g. {info['native_stages_file']})"
                if "native_stages_file" in info
                else " Cross-package native stage recipes (*.stages.json, mechdog-native-stages/1) exist"
            )
            info["package_route_hint"] = (
                "crosscad-package/1 package detected: crosscad_ir.validate() L1 pass does NOT "
                "guarantee creo_execute_ir C1 compilability. Never rewrite node geometry/topology "
                "to squeeze into a C1 subset on GAP."
                + stages_hint
                + ". Execute stages strictly in serial order via "
                "creo_execute_plan(operations=<stage['operations']> from <key>.stages.json, "
                "model_name=<key> on the first stage then model_id + expected_revision on later "
                "stages, verify_mode='final_reload'), or extract each bare operations array to a "
                "temp file outside the package for plan_file (plan_file rejects dict wrappers). "
                "Do not modify the original package files."
            )
        return info
    except Exception:
        return {}


def _compact_ir_rejection_payload(
    payload: dict[str, Any],
    *,
    response_detail: str,
    max_items: int = _IR_COMPACT_REJECTION_MAX_ITEMS,
    max_bytes: int = _IR_COMPACT_REJECTION_MAX_BYTES,
) -> dict[str, Any]:
    """Bound offline IR rejection payloads for compact/summary/poll responses (BUG-371).

    Preserves gaps[].message and node_id for <=8 GAPs by compacting compatibility entries
    and trimming long hints first instead of dropping whole GAP messages (BUG-385).
    """
    compact: dict[str, Any] = {}
    for key in (
        "status",
        "error_code",
        "node_id",
        "message",
        "native_called",
        "suspected_skeleton_ir",
        "hint",
        "skeleton_ir_stats",
        "package_route_hint",
        "native_stages_file",
        "native_stages_files",
        "manifest_recommended_route",
        "manifest_creo_ir_direct_supported",
    ):
        if key in payload:
            compact[key] = payload[key]
    compact["response_detail"] = response_detail

    def _copy_item(item: Any) -> Any:
        if not isinstance(item, dict):
            return item
        return {k: v for k, v in item.items() if v is not None}

    raw_errors = payload.get("errors")
    total_errors = 0
    if isinstance(raw_errors, list):
        total_errors = len(raw_errors)
        error_summary: dict[str, int] = {}
        for item in raw_errors:
            code = str(item.get("code") or "UNKNOWN") if isinstance(item, dict) else "UNKNOWN"
            error_summary[code] = error_summary.get(code, 0) + 1
        compact["error_summary"] = error_summary
        compact["total_error_count"] = total_errors
        compact["errors"] = [_copy_item(it) for it in raw_errors[:max_items]]
        compact["truncated_error_count"] = max(0, total_errors - len(compact["errors"]))

    raw_gaps = payload.get("gaps")
    total_gaps = 0
    if isinstance(raw_gaps, list):
        total_gaps = len(raw_gaps)
        gap_summary: dict[str, int] = {}
        for item in raw_gaps:
            code = (
                str(item.get("reason_code") or item.get("code") or "UNKNOWN")
                if isinstance(item, dict)
                else "UNKNOWN"
            )
            gap_summary[code] = gap_summary.get(code, 0) + 1
        compact["gap_summary"] = gap_summary
        compact["total_gap_count"] = total_gaps
        compact["gaps"] = [_copy_item(it) for it in raw_gaps[:max_items]]
        compact["truncated_gap_count"] = max(0, total_gaps - len(compact["gaps"]))

    def _lookup_issue_message(node_id: Any, reason_code: Any, pool: list[Any]) -> Any:
        if not isinstance(node_id, str):
            return None
        cands = [x for x in pool if isinstance(x, dict) and x.get("node_id") == node_id]
        for c in cands:
            if c.get("code") == reason_code or c.get("reason_code") == reason_code:
                if c.get("message"):
                    return c.get("message")
        return cands[0].get("message") if cands else None

    raw_compat = payload.get("compatibility")
    compat_status_counts: dict[str, int] = {}
    if isinstance(raw_compat, list):
        for entry in raw_compat:
            st = str(entry.get("status") or "unknown") if isinstance(entry, dict) else "unknown"
            compat_status_counts[st] = compat_status_counts.get(st, 0) + 1
        if len(raw_compat) > max_items:
            compact["compatibility_truncated"] = True
            compact["total_compatibility_count"] = len(raw_compat)
            compact["compatibility_summary"] = compat_status_counts
        else:
            projected_compat: list[dict[str, Any]] = []
            for entry in raw_compat:
                if not isinstance(entry, dict):
                    continue
                item: dict[str, Any] = {}
                for k in ("node_id", "node_type", "status"):
                    if entry.get(k) is not None:
                        item[k] = entry[k]
                if entry.get("status") in ("gap", "error"):
                    reason_code = entry.get("reason_code")
                    if reason_code is not None:
                        item["reason_code"] = reason_code
                    msg = entry.get("message")
                    if not msg:
                        pool = raw_gaps if entry.get("status") == "gap" else raw_errors
                        msg = _lookup_issue_message(entry.get("node_id"), reason_code, pool or [])
                    if msg:
                        item["message"] = msg
                projected_compat.append(item)
            compact["compatibility"] = projected_compat

    raw_warnings = payload.get("warnings")
    total_warnings = 0
    if isinstance(raw_warnings, list):
        total_warnings = len(raw_warnings)
        compact["warnings"] = [_copy_item(it) for it in raw_warnings[:max_items]]
        if total_warnings > max_items or compact["warnings"]:
            compact["total_warning_count"] = total_warnings
            compact["truncated_warning_count"] = max(0, total_warnings - len(compact["warnings"]))

    def _encoded_size(doc: dict[str, Any]) -> int:
        return len(json.dumps(doc, ensure_ascii=False).encode("utf-8"))

    # Step 1: shorten long hints rather than dropping GAP messages.
    if _encoded_size(compact) > max_bytes:
        for list_key in ("gaps", "errors"):
            items = compact.get(list_key)
            if isinstance(items, list):
                for it in items:
                    if (
                        isinstance(it, dict)
                        and isinstance(it.get("hint"), str)
                        and len(it["hint"]) > 160
                    ):
                        it["hint"] = it["hint"][:160] + "..."

    # Step 2: if <=8 GAPs are present, summarize compatibility list before losing any GAP.
    if (
        _encoded_size(compact) > max_bytes
        and total_gaps <= 8
        and isinstance(compact.get("compatibility"), list)
    ):
        compact.pop("compatibility", None)
        compact["compatibility_truncated"] = True
        compact["total_compatibility_count"] = (
            len(raw_compat) if isinstance(raw_compat, list) else 0
        )
        compact["compatibility_summary"] = compat_status_counts

    # Step 3: drop hint strings from gaps/errors while keeping node_id + message + code.
    if _encoded_size(compact) > max_bytes:
        for list_key in ("gaps", "errors"):
            items = compact.get(list_key)
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict):
                        it.pop("hint", None)

    # Step 4: hard byte budget fallback, trimming sample lists progressively.
    trunc_meta = (
        ("warnings", total_warnings, "truncated_warning_count"),
        ("gaps", total_gaps, "truncated_gap_count"),
        ("errors", total_errors, "truncated_error_count"),
    )
    while _encoded_size(compact) > max_bytes and any(
        isinstance(compact.get(k), list) and compact[k] for k, _, _ in trunc_meta
    ):
        non_empty = [t for t in trunc_meta if isinstance(compact.get(t[0]), list) and compact[t[0]]]
        # Trim warnings first, then largest remaining sample list.
        chosen = next(
            (t for t in non_empty if t[0] == "warnings"),
            None,
        ) or max(non_empty, key=lambda t: len(compact[t[0]]))
        compact[chosen[0]].pop()
        _, total_count, trunc_key = chosen
        compact[trunc_key] = max(0, total_count - len(compact[chosen[0]]))
        if chosen[0] == "warnings":
            compact["total_warning_count"] = total_warnings

    return compact


def _resolve_deferred_import_paths(
    stages: list[list[dict[str, Any]]], ir_file: str | None
) -> dict[str, Any] | None:
    """Resolve package-relative deferred ``import_geometry`` paths against ``ir_file``.

    Returns an error payload dict when a deferred path is unsafe or missing on disk,
    or ``None`` when every deferred operation resolved to an existing regular file.
    """
    if not ir_file:
        return None
    ir_parent = Path(ir_file).resolve().parent
    roots = (ir_parent, ir_parent.parent)
    for stage in stages:
        for op in stage:
            if op.get("op") != "import_geometry" or not op.get("deferred_package_path"):
                continue
            raw_file = str(op.get("file") or "").strip()
            parts = raw_file.split("/")
            if (
                not raw_file
                or "\\" in raw_file
                or ":" in raw_file
                or raw_file.startswith("/")
                or any(seg in ("", ".", "..") for seg in parts)
            ):
                return {
                    "status": "rejected",
                    "error_code": "IR_IMPORT_FILE_MISSING",
                    "node_id": op.get("label"),
                    "message": f"Unsafe deferred import_geometry path: {raw_file!r}",
                    "errors": [
                        {
                            "code": "IR_IMPORT_FILE_MISSING",
                            "message": f"Unsafe deferred import_geometry path: {raw_file!r}",
                        }
                    ],
                    "native_called": False,
                }
            resolved_path: Path | None = None
            for root in roots:
                root_resolved = root.resolve()
                candidate = (root_resolved / raw_file).resolve()
                try:
                    candidate.relative_to(root_resolved)
                except ValueError:
                    continue
                if candidate.is_file():
                    resolved_path = candidate
                    break
            if resolved_path is None:
                return {
                    "status": "rejected",
                    "error_code": "IR_IMPORT_FILE_MISSING",
                    "node_id": op.get("label"),
                    "message": (
                        f"Deferred import_geometry file not found relative to {ir_parent}: "
                        f"{raw_file!r}"
                    ),
                    "errors": [
                        {
                            "code": "IR_IMPORT_FILE_MISSING",
                            "message": f"Deferred import_geometry file not found: {raw_file!r}",
                        }
                    ],
                    "native_called": False,
                }
            op["file"] = str(resolved_path)
            op["deferred_package_path"] = False
    return None


async def creo_execute_ir(
    ir: dict[str, Any] | None = None,
    model_id: str | None = None,
    expected_revision: int | None = None,
    timeout_seconds: int | None = None,
    response_detail: Literal["full", "compact", "poll", "summary"] = "full",
    wait_seconds: float | None = None,
    verify_mode: VerifyMode = "final_reload",
    replace_if_exists: bool = False,
    skip_preview: bool = False,
    ir_file: str | None = None,
    model_name: str | None = None,
    infer_missing_datum_frames: bool = False,
    dry_run: bool = False,
    apply_sketch_intent: bool = True,
    datum_frame_policy: Literal["auto", "as_given", "sw_canonical"] = "auto",
) -> dict[str, Any]:
    """Validate and execute a declarative Feature Graph JSON IR batch.

    Format: Feature Graph IR with schema_version='crosscad-ir/1.1', 'crosscad-ir/1.0' or
    '0.8.0-mechdog-draft' and units='meters' (compiled via the offline crosscad
    compiler; fail-closed on any GAP with zero Creo calls). Pass either inline
    ``ir`` or ``ir_file`` (an absolute local path to a graph JSON, a SW
    ``.analysis.json`` reading ``ir['graph']``, a ``creo-analysis/1`` envelope,
    or a crosscad-package/1 ``parts/<key>.ir.json``). Set ``dry_run=true`` to
    run offline compilation and static preflight only (returns compiled
    operations, warnings, and compatibility with ``native_called=false`` without
    submitting a job). Optional ``model_name`` overrides the generated name for a
    new part (mutually exclusive with ``model_id``). ``response_detail`` supports
    ``'full'``, ``'compact'``, ``'poll'``, and ``'summary'``. Set
    ``infer_missing_datum_frames=true`` to infer canonical Y-up frames for
    datum-only sketches omitting ``frame`` (each inference emits
    ``CROSSCAD_SKETCH_FRAME_INFERRED``); default ``false`` keeps strict
    ``MISSING_SKETCH_FRAME`` rejection. ``datum_frame_policy`` controls flipped-frame
    ``extrude.reversed`` alignment (``'auto'`` follows ``extrude_direction_basis`` /
    ``source_cad``; ``'as_given'`` keeps ``reversed`` relative to ``sketch.frame``;
    ``'sw_canonical'`` aligns against SW canonical datum normals). Legacy
    ``schema_version='creo-ir/1.0'``
    was retired in v0.112.0 (D19 / FEAT-236) and is rejected offline with
    ``IR_SCHEMA_VERSION_REMOVED``.
    C1 sheet metal creates a new sheet part. A sketched bend waits for the first
    job to save and reload before submitting the bend. wait_seconds applies to
    the final job. A failed second stage leaves the saved blank available.
    """
    if (ir is not None) == (ir_file is not None):
        payload = {
            "status": "rejected",
            "error_code": "IR_INVALID_INPUT",
            "node_id": None,
            "message": "Provide exactly one of 'ir' or 'ir_file' (not both and not neither).",
            "errors": [
                {
                    "code": "IR_INVALID_INPUT",
                    "message": "Provide exactly one of 'ir' or 'ir_file'.",
                }
            ],
            "native_called": False,
        }
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
            structured_content=payload,
        )

    if model_name is not None and model_id is not None:
        payload = {
            "status": "rejected",
            "error_code": "IR_INVALID_INPUT",
            "node_id": None,
            "message": "Provide either model_id (existing model) or model_name (new model), not both.",
            "errors": [
                {
                    "code": "IR_INVALID_INPUT",
                    "message": "Provide either model_id (existing model) or model_name (new model), not both.",
                }
            ],
            "native_called": False,
        }
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
            structured_content=payload,
        )

    ir_file_record: dict[str, Any] | None = None
    raw_ir_envelope: dict[str, Any] | None = None
    inline_analysis_meta: dict[str, Any] | None = None
    if ir_file is not None:
        try:
            ir_doc, raw_ir_envelope, ir_file_record = crosscad.load_ir_with_envelope(
                ir_file, require_absolute=True
            )
        except ValueError as exc:
            payload = {
                "status": "rejected",
                "error_code": "IR_INVALID_FILE",
                "node_id": None,
                "message": str(exc),
                "errors": [{"code": "IR_INVALID_FILE", "message": str(exc)}],
                "native_called": False,
            }
            return CallToolResult(
                is_error=True,
                content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
                structured_content=payload,
            )
    elif isinstance(ir, dict) and ir.get("schema_version") == "creo-analysis/1":
        try:
            ir_doc, inline_analysis_meta = crosscad.extract_graph_from_creo_analysis(ir)
        except ValueError as exc:
            payload = {
                "status": "rejected",
                "error_code": "IR_INVALID_ANALYSIS_ENVELOPE",
                "node_id": None,
                "message": str(exc),
                "errors": [{"code": "IR_INVALID_ANALYSIS_ENVELOPE", "message": str(exc)}],
                "native_called": False,
            }
            return CallToolResult(
                is_error=True,
                content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
                structured_content=payload,
            )
    else:
        ir_doc = ir

    if not isinstance(ir_doc, dict):
        payload = {
            "status": "rejected",
            "error_code": "IR_INVALID_DOCUMENT",
            "node_id": None,
            "message": "IR document must be a JSON object.",
            "errors": [
                {"code": "IR_INVALID_DOCUMENT", "message": "IR document must be a JSON object."}
            ],
            "native_called": False,
        }
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
            structured_content=payload,
        )

    schema_version = ir_doc.get("schema_version")
    allow_external = model_id is not None
    compiler_name = "crosscad"
    deprecation_info: dict[str, Any] | None = None
    compatibility: list[dict[str, Any]] | None = None
    profile_version: str | None = None

    try:
        if schema_version == "creo-ir/1.0":
            raise IRValidationError(
                "schema_version='creo-ir/1.0' was retired in v0.112.0 (D19 / FEAT-236). "
                "Migrate to the unified MechDog Exchange Profile ('crosscad-ir/1.1', "
                "'crosscad-ir/1.0', or '0.8.0-mechdog-draft', units='meters'); see "
                "docs/interop/MECHDOG_EXCHANGE_PROFILE.md.",
                code="IR_SCHEMA_VERSION_REMOVED",
            )
        elif isinstance(schema_version, str) and schema_version in crosscad.ALLOWED_SCHEMA_VERSIONS:
            compiler_name = "crosscad"
            effective_source_cad = (
                ir_file_record.get("source_cad")
                if ir_file_record
                else (inline_analysis_meta.get("source_cad") if inline_analysis_meta else None)
            )
            compiled = crosscad.compile_sw_graph(
                ir_doc,
                allow_external_refs=allow_external,
                source_cad=effective_source_cad,
                infer_missing_datum_frames=infer_missing_datum_frames,
                apply_sketch_intent=apply_sketch_intent,
                datum_frame_policy=datum_frame_policy,
            )
            if compiled.model_type == "sheetmetal" and model_id is not None:
                raise IRValidationError(
                    "C1 sheet metal requires a new part. Omit model_id.", code="IR_INVALID_INPUT"
                )
            compatibility = compiled.compatibility
            profile_version = compiled.profile_version
        else:
            allowed_list = sorted(crosscad.ALLOWED_SCHEMA_VERSIONS)
            raise IRValidationError(
                f"Unsupported or missing schema_version: {schema_version!r}; "
                f"expected one of {allowed_list}",
                code="IR_INVALID_SCHEMA_VERSION",
            )
    except IRValidationError as exc:
        payload = dict(exc.payload)
        payload.update(_crosscad_package_route_info(ir_file))
        if "suspected_skeleton_ir" not in payload:
            skeleton_info = detect_skeleton_ir(ir_doc)
            if skeleton_info is not None:
                payload["suspected_skeleton_ir"] = True
                payload["hint"] = skeleton_info["hint"]
                payload["skeleton_ir_stats"] = skeleton_info["skeleton_ir_stats"]
        if response_detail in ("compact", "summary", "poll"):
            payload = _compact_ir_rejection_payload(payload, response_detail=response_detail)
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
            structured_content=payload,
        )

    stages = getattr(compiled, "stages", [compiled.raw_operations or compiled.operations])
    options = {}
    if getattr(compiled, "template_name", None):
        options["template_name"] = compiled.template_name
    saved_stage = None
    effective_model_name = model_name if model_name is not None else compiled.model_name
    is_compact_view = response_detail in ("compact", "poll", "summary")
    analysis_meta = inline_analysis_meta or (
        ir_file_record
        if ir_file_record and ir_file_record.get("source_format") == "creo_analysis_v1"
        else None
    )
    if dry_run:
        dry_compilation: dict[str, Any] = {
            "compiler": compiler_name,
            "schema_version": compiled.schema_version,
            "units": compiled.units,
            "node_count": len(ir_doc.get("nodes") or ()),
            "operation_count": len(compiled.operations),
        }
        if is_compact_view and len(compiled.node_to_labels) > 20:
            dry_compilation["node_to_labels_truncated"] = True
            dry_compilation["node_to_labels_count"] = len(compiled.node_to_labels)
        else:
            dry_compilation["node_to_labels"] = compiled.node_to_labels
        if profile_version is not None:
            dry_compilation["profile_version"] = profile_version
        if compatibility is not None:
            dry_compilation["compatibility"] = compatibility
        if deprecation_info is not None:
            dry_compilation["deprecation"] = deprecation_info
        if compiled.warnings:
            dry_compilation["preflight_warnings"] = compiled.warnings
        if ir_file_record is not None:
            dry_compilation["ir_file"] = ir_file_record
        if analysis_meta is not None:
            dry_compilation["creo_analysis"] = {
                "root": analysis_meta.get("analysis_root"),
                "detail": analysis_meta.get("analysis_detail"),
                "payload_sha256": analysis_meta.get("analysis_payload_sha256"),
                "document_count": analysis_meta.get("analysis_document_count"),
            }
        raw_ops_all = list(compiled.raw_operations or compiled.operations)
        dry_payload: dict[str, Any] = {
            "status": "dry_run",
            "native_called": False,
            "model_type": compiled.model_type,
            "model_name": effective_model_name,
            "stage_count": len(stages),
            "operation_count": len(raw_ops_all),
            "operations": raw_ops_all if response_detail == "full" else raw_ops_all[:50],
            "operations_truncated": response_detail != "full" and len(raw_ops_all) > 50,
            "ir_compilation": dry_compilation,
            "design_intent_metrics": getattr(compiled, "design_intent_metrics", {}),
            "warnings": list(compiled.warnings),
        }
        if response_detail == "full" and len(stages) > 1:
            dry_payload["stages"] = stages
        if ir_file_record is not None:
            dry_payload["ir_file"] = ir_file_record
        return dry_payload

    resolve_err = _resolve_deferred_import_paths(stages, ir_file)
    if resolve_err is not None:
        return CallToolResult(
            is_error=True,
            content=[TextContent(type="text", text=json.dumps(resolve_err, ensure_ascii=False))],
            structured_content=resolve_err,
        )

    if len(stages) == 2:
        from creo_mechdog.server_parts.tools_jobs import creo_get_job

        first = await _facade.invoke(
            general.submit,
            stages[0],
            None,
            effective_model_name,
            expected_revision,
            model_type=compiled.model_type,
            timeout_seconds=timeout_seconds,
            response_detail="compact",
            verify_mode="final_reload",
            replace_if_exists=replace_if_exists,
            skip_preview=True,
            _wait_seconds=0,
            **options,
        )
        if not isinstance(first, dict) or not first.get("job_id"):
            return first
        while True:
            saved = await creo_get_job(first["job_id"], detail="poll", limit=50, wait_seconds=60)
            if not isinstance(saved, dict) or saved.get("status") not in ("queued", "running"):
                break
        if not isinstance(saved, dict) or saved.get("status") != "succeeded":
            return saved
        if (
            (saved.get("result") or {}).get("saved_file_reloaded_and_verified") is not True
            or not saved.get("model_id")
            or saved["model_id"] != first.get("model_id")
            or saved.get("revision") is None
        ):
            raise ToolError(
                f"Missing saved bend sketch evidence for job {first['job_id']}. Bend not submitted."
            )
        model_id, expected_revision = saved["model_id"], saved["revision"]
        saved_stage = {
            "job_id": first["job_id"],
            "model_id": model_id,
            "revision": expected_revision,
            "saved_file_reloaded_and_verified": True,
        }
        options.clear()
        replace_if_exists = False

    submit_detail = "full" if response_detail == "full" else "compact"
    result = await _facade.invoke(
        general.submit,
        stages[-1],
        model_id,
        effective_model_name if model_id is None else None,
        expected_revision,
        getattr(compiled, "assertions", None),
        model_type=compiled.model_type,
        timeout_seconds=timeout_seconds,
        response_detail=submit_detail,
        verify_mode=verify_mode,
        replace_if_exists=replace_if_exists,
        skip_preview=skip_preview,
        _wait_seconds=wait_seconds,
        _inline_detail=response_detail,
        **options,
    )
    if saved_stage and isinstance(result, CallToolResult) and result.structured_content:
        result.structured_content["saved_sketch_stage"] = saved_stage
    if isinstance(result, dict):
        is_compact_view = response_detail in ("compact", "poll", "summary")
        compilation: dict[str, Any] = {
            "compiler": compiler_name,
            "schema_version": compiled.schema_version,
            "units": compiled.units,
            "node_count": len(ir_doc.get("nodes") or ()),
            "operation_count": len(compiled.operations),
        }
        if is_compact_view and len(compiled.node_to_labels) > 20:
            compilation["node_to_labels_truncated"] = True
            compilation["node_to_labels_count"] = len(compiled.node_to_labels)
        else:
            compilation["node_to_labels"] = compiled.node_to_labels
        if saved_stage:
            compilation["saved_sketch_stage"] = saved_stage
        if profile_version is not None:
            compilation["profile_version"] = profile_version
        if compatibility is not None:
            if is_compact_view and len(compatibility) > 20:
                status_counts: dict[str, int] = {}
                for entry in compatibility:
                    st = (
                        str(entry.get("status") or "unknown")
                        if isinstance(entry, dict)
                        else "unknown"
                    )
                    status_counts[st] = status_counts.get(st, 0) + 1
                compilation["compatibility_truncated"] = True
                compilation["compatibility_summary"] = status_counts
            else:
                compilation["compatibility"] = compatibility
        if deprecation_info is not None:
            compilation["deprecation"] = deprecation_info
        if compiled.warnings:
            compilation["preflight_warnings"] = compiled.warnings
            # BUG-367: promote IR compilation warnings to top-level result["warnings"]
            # so callers checking status + warnings never miss flipped-frame or inferred-frame notes.
            existing_warnings = result.get("warnings")
            merged_warnings: list[Any] = (
                list(existing_warnings) if isinstance(existing_warnings, list) else []
            )
            seen = {
                json.dumps(item, ensure_ascii=False, sort_keys=True) for item in merged_warnings
            }
            for item in compiled.warnings:
                sig = json.dumps(item, ensure_ascii=False, sort_keys=True)
                if sig not in seen:
                    merged_warnings.append(item)
                    seen.add(sig)
            result["warnings"] = merged_warnings
        result["design_intent_metrics"] = crosscad.aggregate_design_intent_metrics(
            ir_doc,
            result,
            sketch_intent_metas=getattr(compiled, "sketch_intent_metas", None),
        )
        # BUG-420: inline full responses may already be paged, with native
        # receipts replaced by drill-down markers. Preserve the compile counts
        # for asynchronous polling and join before projecting native results.
        metas = getattr(compiled, "sketch_intent_metas", None)
        job_id = result.get("job_id")
        if metas and isinstance(job_id, str):
            from creo_mechdog import bridge
            from creo_mechdog.crosscad.sketch_map import job_intent_metrics

            if bridge.JOB_ID.fullmatch(job_id):
                directory = bridge.job_path(job_id)
                source = crosscad.aggregate_design_intent_metrics(ir_doc)
                context = {
                    "job_id": job_id,
                    "metas": metas,
                    "source": {
                        key: value
                        for key, value in source.items()
                        if key.endswith(("_total", "_source", "_exported"))
                        or key.startswith("dropped_")
                    },
                }
                try:
                    bridge.write_json(directory / "sketch_intent.json", context)
                    if result.get("status") in ("succeeded", "failed"):
                        manifest = bridge.read_json(directory / "job.json")
                        result["design_intent_metrics"] = job_intent_metrics(context, manifest)
                except (OSError, ValueError, KeyError, TypeError):
                    result["design_intent_metrics_error"] = "INTENT_CONTEXT_UNAVAILABLE"
        if ir_file_record is not None:
            compilation["ir_file"] = ir_file_record
            result["ir_file"] = ir_file_record
        analysis_meta = inline_analysis_meta or (
            ir_file_record
            if ir_file_record and ir_file_record.get("source_format") == "creo_analysis_v1"
            else None
        )
        # Persist analysis verification context sidecar so async creo_get_job
        # produces the exact same six-state baseline_verification across all detail modes.
        if (
            analysis_meta is not None
            and isinstance(result.get("job_id"), str)
            and result.get("job_id")
        ):
            try:
                from creo_mechdog import bridge as _bridge

                if _bridge.JOB_ID.fullmatch(result["job_id"]):
                    ctx_path = _bridge.job_path(result["job_id"]) / "analysis_context.json"
                    if ctx_path.parent.is_dir():
                        ctx_payload = {
                            "source_format": "creo_analysis_v1",
                            "input_sha256": (
                                ir_file_record.get("sha256")
                                if ir_file_record
                                else analysis_meta.get("analysis_payload_sha256")
                            ),
                            "payload_sha256": analysis_meta.get("analysis_payload_sha256"),
                            "analysis_root": analysis_meta.get("analysis_root"),
                            "analysis_root_kind": analysis_meta.get("analysis_root_kind"),
                            "analysis_geometry_kind": analysis_meta.get("analysis_geometry_kind"),
                            "baseline": analysis_meta.get("baseline"),
                            "checks": analysis_meta.get("checks") or [],
                            "feature_map": analysis_meta.get("feature_map") or [],
                            "approximation_used": bool(analysis_meta.get("approximation_used")),
                            "graph": analysis_meta.get("graph"),
                            "expected_model_id": result.get("model_id"),
                            "expected_job_id": result["job_id"],
                            "expected_revision": result.get("revision")
                            if result.get("status") == "succeeded"
                            else None,
                        }
                        _bridge.write_json(ctx_path, ctx_payload)
            except (OSError, ValueError):
                pass
        failed_bv: dict[str, Any] | None = None
        if analysis_meta is not None or (
            ir_file_record is not None
            and ir_file_record.get("source_format") == "analysis_json"
            and isinstance(raw_ir_envelope, dict)
        ):
            job_for_verify = result
            if (
                str(result.get("status") or "").lower() == "succeeded"
                and not isinstance(result.get("result"), dict)
                and isinstance(result.get("job_id"), str)
                and result.get("job_id")
            ):
                try:
                    from creo_mechdog import bridge as _bridge

                    if _bridge.JOB_ID.fullmatch(result["job_id"]):
                        disk_job = _bridge.read_json(
                            _bridge.job_path(result["job_id"]) / "job.json"
                        )
                        if isinstance(disk_job, dict) and isinstance(disk_job.get("result"), dict):
                            job_for_verify = disk_job
                except (OSError, ValueError):
                    job_for_verify = result
        else:
            job_for_verify = result

        if analysis_meta is not None:
            # If the persisted split job result only carries inspection_ref, enrich
            # with the full inspection sidecar so local checks (surfaces) match CLI & creo_get_job.
            res_for_bv = (
                job_for_verify.get("result")
                if isinstance(job_for_verify.get("result"), dict)
                else None
            )
            if (
                isinstance(res_for_bv, dict)
                and not (
                    isinstance(res_for_bv.get("inspection"), dict)
                    and isinstance(res_for_bv["inspection"].get("surfaces"), list)
                )
                and res_for_bv.get("inspection_ref")
            ):
                try:
                    from creo_mechdog import inspection_refs

                    full_insp = inspection_refs.full_inspection(res_for_bv)
                    if isinstance(full_insp, dict) and full_insp:
                        res_copy = dict(res_for_bv)
                        res_copy["inspection"] = full_insp
                        job_for_verify = dict(job_for_verify)
                        job_for_verify["result"] = res_copy
                except (OSError, ValueError):
                    pass
            bv = crosscad.verify_embedded_baseline_from_job_result(
                analysis_meta,
                job_for_verify,
                compact=is_compact_view,
                expected_model_id=result.get("model_id"),
                expected_revision=job_for_verify.get("revision"),
                expected_job_id=result.get("job_id"),
            )
            compilation["creo_analysis"] = {
                "root": analysis_meta.get("analysis_root"),
                "detail": analysis_meta.get("analysis_detail"),
                "payload_sha256": analysis_meta.get("analysis_payload_sha256"),
                "document_count": analysis_meta.get("analysis_document_count"),
                "baseline_verification": bv,
            }
            if (
                bv.get("status") == "failed"
                and str(result.get("status") or "").lower() == "succeeded"
            ):
                failed_bv = bv
        elif (
            ir_file_record is not None
            and ir_file_record.get("source_format") == "analysis_json"
            and isinstance(raw_ir_envelope, dict)
        ):
            sw_bv = crosscad.verify_sw_analysis_job_result(
                raw_ir_envelope, job_for_verify, compact=is_compact_view
            )
            if sw_bv is not None:
                compilation["sw_analysis_baseline_verification"] = sw_bv
                if (
                    sw_bv.get("status") == "failed"
                    and str(result.get("status") or "").lower() == "succeeded"
                ):
                    failed_bv = sw_bv
        verification = (
            compilation.get("creo_analysis", {}).get("baseline_verification")
            or compilation.get("sw_analysis_baseline_verification")
            or {}
        )
        if (
            failed_bv is not None
            or str(verification.get("verdict")).upper() in ("FAIL", "FAILED", "UNKNOWN")
            or verification.get("status") == "built_unverified"
        ):
            result.update(ok=False, baseline_verdict="FAIL" if failed_bv is not None else "UNKNOWN")
        if failed_bv is not None:
            deviation_warn: dict[str, Any] = {
                "code": "BASELINE_DEVIATION_EXCEEDED",
                "message": (
                    "Rebuilt geometry deviated from embedded analysis baseline "
                    f"(reason={failed_bv.get('reason')}, "
                    f"failed_metrics={failed_bv.get('failed_metrics')}). "
                    "Verify the IR graph is not a partial subset."
                ),
            }
            if failed_bv.get("failed_metrics"):
                deviation_warn["failed_metrics"] = list(failed_bv["failed_metrics"])
            if failed_bv.get("volume_rel_error") is not None:
                deviation_warn["volume_rel_error"] = failed_bv["volume_rel_error"]
            existing_warnings = result.get("warnings")
            merged_warnings = list(existing_warnings) if isinstance(existing_warnings, list) else []
            seen = {
                json.dumps(item, ensure_ascii=False, sort_keys=True) for item in merged_warnings
            }
            sig = json.dumps(deviation_warn, ensure_ascii=False, sort_keys=True)
            if sig not in seen:
                merged_warnings.append(deviation_warn)
            result["warnings"] = merged_warnings
        result["ir_compilation"] = compilation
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
