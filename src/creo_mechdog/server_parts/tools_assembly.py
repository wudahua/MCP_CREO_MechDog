"""Assembly creation, component placement and constraint tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.schema import RotationMatrix
from creo_mechdog.server_parts.base import CREATE, READ


async def creo_new_assembly(
    model_name: str | None = None,
    replace_if_exists: bool = False,
) -> dict[str, Any]:
    """Create a native metric assembly with default datum planes from the locally installed template.

    Pass replace_if_exists=true to overwrite an existing same-name assembly in the active Creo
    session instead of failing with conflict_source='session_model' (FEAT-220). Note: this
    always allocates a new model_id at revision 1 rather than incrementing the revision of any
    previous model record.
    """
    return await _facade.invoke(
        general.submit,
        [],
        None,
        model_name,
        model_type="assembly",
        replace_if_exists=replace_if_exists,
    )


async def creo_assemble_component(
    model_id: str,
    expected_revision: int,
    label: str,
    source_model_id: str,
    translation: list[float] | None = None,
    rotation: list[float] | None = None,
    placement: Literal[
        "fixed", "default", "constraints", "packaged", "fixed_with_constraints"
    ] = "fixed",
    constraints: list[dict[str, Any]] | None = None,
    rotation_matrix: RotationMatrix | None = None,
    rotation_input: Literal["as_given", "orthonormalize"] | None = None,
) -> dict[str, Any]:
    """Insert a revision snapshot of a verified MCP part/sheetmetal model as a native assembly component.

    Translation is XYZ mm; rotation is XYZ Euler degrees, applied X then Y then Z.
    Alternatively use a nested 3x3 rotation_matrix: row vectors, local to parent,
    p_parent = p_local * rotation_matrix + translation. Matrix and explicit Euler
    are mutually exclusive; matrix must be finite, orthogonal and det +1 within 1e-7.
    By default (rotation_input="as_given") the matrix is applied verbatim without
    repair (orthonormalize on the client first: x = normalize(X);
    y = normalize(Y - (Y.x)*x); z = cross(x, y); rows = [x, y, z]); or pass
    rotation_input="orthonormalize" (FEAT-115) to explicitly Gram-Schmidt
    orthonormalize a rounded right-handed pose table (residual <= 1e-3)
    and record {applied, original_residual, final_residual, max_angle_deg,
    max_scale_error} in orthonormalized.
    Sources must be ready and saved; later source edits do not update the component snapshot.
    Disk footprint note: each assemble_component call creates an independent physical copy
    (c_<job>_<n>.prt.1) inside the assembly output directory — N instances of the same source
    part produce N physical copy files (not shared references).
    Native placement modes: 'fixed' (default, applies translation/rotation/rotation_matrix and freezes with PRO_ASM_FIX — use this whenever specifying a pose), 'fixed_with_constraints' (FEAT-213, locks the authoritative pose with PRO_ASM_FIX and records the supplied constraints as non-solving inactive mates in the Creo tree without altering the transform), 'packaged' (positioned at the given transform with zero constraints; note Creo requires the first component to have a real placement), 'default' (snaps to assembly origin via PRO_ASM_DEF_PLACEMENT and rejects non-zero translation or non-identity rotation/rotation_matrix), or 'constraints' (mate/align/insert/csys). A managed assembly may also be a source: it is copied like a part, so its own file and components are never moved, and the receipt names source_model_type, source_snapshot and component_count (drawings are refused).
    """
    return await _facade.invoke(
        general.submit,
        [
            {
                "op": "assemble_component",
                "label": label,
                "source_model_id": source_model_id,
                "translation": translation or [0, 0, 0],
                **({"rotation": rotation} if rotation is not None else {}),
                **({"rotation_matrix": rotation_matrix} if rotation_matrix is not None else {}),
                **({"rotation_input": rotation_input} if rotation_input is not None else {}),
                "placement": placement,
                "constraints": constraints or [],
            }
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_component_placement(
    model_id: str,
    expected_revision: int,
    component: str | int,
    translation: list[float],
    rotation: list[float] | None = None,
    rotation_matrix: RotationMatrix | None = None,
    rotation_input: Literal["as_given", "orthonormalize"] | None = None,
) -> dict[str, Any]:
    """Replace component constraints with fixed placement. Translation is XYZ mm.

    Use XYZ Euler rotation degrees (X then Y then Z), or a nested 3x3 rotation_matrix,
    never both. Row-vector mapping: p_parent = p_local * rotation_matrix + translation.
    Matrix requires finite real numbers, orthogonality and det +1 within 1e-7; by
    default (rotation_input="as_given") it is applied verbatim (client formula:
    x = normalize(X); y = normalize(Y - (Y.x)*x); z = cross(x, y); rows = [x, y, z]),
    or pass rotation_input="orthonormalize" (FEAT-115) to explicitly Gram-Schmidt
    orthonormalize a rounded right-handed pose table (residual <= 1e-3).
    """
    return await _facade.invoke(
        general.submit,
        [
            {
                "op": "component_placement",
                "component": component,
                "translation": translation,
                **({"rotation": rotation} if rotation is not None else {}),
                **({"rotation_matrix": rotation_matrix} if rotation_matrix is not None else {}),
                **({"rotation_input": rotation_input} if rotation_input is not None else {}),
            }
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_component_constraints(
    model_id: str,
    expected_revision: int,
    component: str | int,
    constraints: list[dict[str, Any]],
    preserve_fixed_pose: bool = False,
) -> dict[str, Any]:
    """Replace native component placement with mate/align/offset/insert/csys constraints to assembly references.

    When preserve_fixed_pose=True (FEAT-213), keeps PRO_ASM_FIX to lock the component's authoritative
    pose and records the supplied constraints as non-solving inactive mates in the Creo tree.
    """
    return await _facade.invoke(
        general.submit,
        [
            {
                "op": "component_constraints",
                "component": component,
                "constraints": constraints,
                **({"preserve_fixed_pose": True} if preserve_fixed_pose else {}),
            }
        ],
        model_id,
        None,
        expected_revision,
    )


async def creo_remove_component(
    model_id: str,
    expected_revision: int,
    component: str | int | None = None,
    label: str | None = None,
) -> dict[str, Any]:
    """Remove a component feature while preserving its source model and native file.

    Pass either label (from assemble_component) or component (label or native feature ID).
    """
    return await _facade.invoke(
        general.submit,
        [{"op": "remove_component", "component": component, "label": label}],
        model_id,
        None,
        expected_revision,
    )


async def creo_list_components(
    model_id: str,
    fields: list[str] | None = Field(
        default=None,
        description=(
            "Record keys to return (omit for every key). Keys present depend on the verified "
            "native inspection; common keys: identity, label, labels, label_state, feature_id, "
            "model_name (physical C_* copy name), source_model_name (source part name), "
            "model_type, source_model_id, source_revision, bindings, transform "
            "(4x4 row-vector matrix: translation = transform[3][0:3], rotation rows = "
            "transform[0:3][0:3]), initial_transform, transform_source, constraints, packaged, "
            "underconstrained, appearance. An unknown key is refused with the unknown names and "
            "the full known list of this assembly."
        ),
    ),
    limit: int = Field(
        default=50,
        ge=1,
        le=200,
        description=(
            "Upper bound on records per page, not a fixed page size: a page stops earlier when "
            "the 32 KiB response budget is reached (a 49-record list can arrive as 18/17/14 "
            "records), so follow next_cursor until complete=true."
        ),
    ),
    cursor: str | None = None,
) -> dict[str, Any]:
    """Read the last verified assembly component list, native transforms and placement status.

    A list that fits the 32 KiB response budget is returned whole, in the
    historical shape. A larger list is returned page by page: every page states
    total/offset/returned_count/complete and carries next_cursor until the end.
    The cursor is bound to the model revision, the field projection and a
    snapshot of the records, so a revision change refuses the old cursor instead
    of re-slicing a different list. fields selects the record keys to return
    (omit for every key; common keys are identity, label, labels, feature_id,
    model_name (physical C_* copy name), source_model_name (source part name),
    source_model_id, transform, constraints, packaged, underconstrained - the
    translation of a component is transform[3][0:3] of its 4x4 row-vector
    matrix, the rotation rows are transform[0:3][0:3]); an unknown key is
    refused with the unknown names and the full known list of this assembly.
    limit is an upper bound per page: a page stops earlier when the 32 KiB
    budget is reached, so follow next_cursor until complete. A single record
    above the entry budget is reported as an oversize marker rather than
    truncated.
    """
    from creo_mechdog import component_identity, component_pages, model_registry

    model = await _facade.invoke(general.model_info, model_id)
    if model.get("model_type") != "assembly":
        raise ToolError("Assembly model required")
    # FEAT-023/T09A: business labels and source identity are projected onto the
    # component records by model identity + feature_id; the physical c_<job>
    # copy names stay as reported by the native inspection.
    projection = component_identity.project_component_identities(
        model, (model_registry.inspection_of(model) or {}).get("components", [])
    )
    # BUG-223: the pager raises ValueError for an unknown field. Route it through
    # invoke so it becomes a ToolError with the unknown/known field lists; a bare
    # ValueError would be masked by the SDK as "Error executing tool".
    return await _facade.invoke(
        component_pages.component_page,
        model_id,
        model["revision"],
        projection["components"],
        aliases=model_registry.aliases_of(model),
        deleted_identities=projection["deleted_identities"],
        identity_key=projection["identity_key"],
        fields=fields,
        limit=limit,
        cursor=cursor,
    )


async def creo_check_interference(
    model_id: str,
    include_subassemblies: bool = False,
    pairs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run a read-only native assembly solid interference check via ProFitGlobalinterferenceCompute (BUG-276).

    Optional pairs=[{a,b,min_ok_mm?,max_ok_mm?}] use labels, part names or feature ID paths.
    clearances reports ProFit minimum distance and closest points in root assembly mm.

    Does not modify the assembly, advance revision, save/reload, or rasterize a preview.
    When ProFitGlobalinterferenceCompute succeeds (pro_fit_code=0), returns method="pro_fit_exact",
    exact_check_available=true, has_interference, interference_count, total_interference_volume_mm3,
    and per-pair interference details. Only if ProFit itself fails does it report method="aabb_proxy_only"
    with exact_check_available=false, has_interference=null, aabb_overlap_detected, and a warning
    (coarse AABB overlap never fabricates solid interference for nested/hollow components).
    """
    return await _facade.invoke(
        general.check_interference,
        model_id,
        include_subassemblies,
        **({"pairs": pairs} if pairs is not None else {}),
    )


TOOLS = (
    (creo_new_assembly, CREATE),
    (creo_assemble_component, CREATE),
    (creo_component_placement, CREATE),
    (creo_component_constraints, CREATE),
    (
        creo_remove_component,
        ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    ),
    (creo_list_components, READ),
    (creo_check_interference, READ),
)
