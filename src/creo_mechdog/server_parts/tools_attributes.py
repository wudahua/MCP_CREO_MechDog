"""Appearance, dimension, parameter and relation tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import bridge
from creo_mechdog import generic_bridge as general
from creo_mechdog.appearance import preview_recolor, submit_recolor
from creo_mechdog.schema import VerifyMode
from creo_mechdog.server_parts.base import CREATE, READ


async def creo_recolor_assembly(
    model_id: str,
    expected_revision: int,
    palette: dict[str, Any] | None = None,
    families: dict[str, Any] | None = None,
    refresh_baseline: bool = False,
    random: bool = False,
    dry_run: bool = False,
    limit: int = Field(default=50, ge=1, le=50),
    cursor: str | None = None,
    materials: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Paint the components of an MCP-managed single-level assembly by part family (FEAT-052); colors are written at the assembly component level and source part files keep their exact bytes. Optional materials maps family names to finish presets ('matte', 'satin', 'gloss', 'piano_black', 'translucent', 'emissive', 'metallic') or explicit optical dicts (ambient/diffuse/highlite/shininess/transparency/reflection/highlight_color). Omit families for automatic grouping by the component binding's unique source_model_id (palette keys may be those source model ids or a unique component label, which resolves to its single source family; a label covering several families is refused with the conflicting ids); pass families={family: [component labels or feature IDs]} for explicit families whose names follow the project label rule (lowercase start, [a-z0-9_], at most 28 characters). The family table must assign every checkpoint component exactly once: duplicated or omitted components are refused with their identities listed, an entry matching no component is reported as unmatched (never invented or guessed), an ambiguous label that matches several components is refused (select those by feature ID), and in execute_plan an entry naming a component created by the same plan's assemble_component is refused - only components that already exist before the plan runs may be painted. Automatic grouping refuses components with missing or conflicting sources (multi-bound or unlabeled) and asks for an explicit family table instead. RGB colors are three finite numbers in 0..1; booleans are refused even nested in lists. random=true replaces the palette with deterministic per-family colors (golden-ratio hue stepping over the sorted family set) and is mutually exclusive with palette; both dry_run and execute echo palette_source (explicit, family_label or random) and the resolved palette, and the job always records explicit colors so a replay never re-runs the generator. The execute_plan recolor_assembly operation keeps accepting an explicit palette only. dry_run=true previews the grouping, per-family counts, unmatched entries and appearance-baseline readiness from persisted registry data only (component bindings plus the verified checkpoint): no Toolkit connection, no job, no revision change and no channel lock; the palette may be omitted or partial there, limit (1-50, default 50) pages the groups within 32 KiB, and next_cursor is bound to the revision and request content so registry, revision or request changes invalidate old cursors (restart without cursor). dry_run=false submits one job on the single Toolkit channel (busy rejects immediately with blocking_job_id and retry guidance; nothing queues) and requires a palette covering every family exactly (extra, missing and unknown keys refuse); pagination parameters are preview-only and refused here. Poll creo_get_job: full detail reports painted count, unmatched items, per-family counts and both per-component readbacks (after the write and again after save/erase/reload) plus the component appearance baseline; compact keeps counts and verification status only. Success always saves and advances the revision by exactly one. Only MCP-managed assemblies with a verified checkpoint of at least one component are accepted; a stale expected_revision, a non-assembly model, an assembly without components, or a checkpoint whose component snapshot predates the appearance baseline are refused before any job exists: establish a new checkpoint with creo_save_model, or pass refresh_baseline=true to adopt the current live pre-job appearance as this job's rollback baseline (reported as baseline_source=adopted_live; only that missing-appearance gap is relaxed, component identity gaps still refuse). dry_run reports the same baseline readiness and returns next_action with the refresh call when the baseline is missing. Component readback values and the on-screen display are verified separately."""
    if dry_run:
        return await _facade.invoke(
            preview_recolor,
            model_id,
            expected_revision,
            palette,
            families,
            limit,
            cursor,
            refresh_baseline,
            random,
        )
    if materials is not None:
        return await _facade.invoke(
            submit_recolor,
            model_id,
            expected_revision,
            palette,
            families,
            limit,
            cursor,
            refresh_baseline,
            random,
            materials,
        )
    return await _facade.invoke(
        submit_recolor,
        model_id,
        expected_revision,
        palette,
        families,
        limit,
        cursor,
        refresh_baseline,
        random,
    )


async def creo_recolor_part(
    model_id: str,
    expected_revision: int,
    assignments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Paint surfaces of a single MCP-managed part or sheetmetal model by part, body, feature or surface (FEAT-109).

    Each item in assignments is ``{"target": {...}, "rgb": [r, g, b]}`` where
    ``rgb`` channels are finite numbers in ``0.0..1.0`` and ``target`` is one of:
    - ``{"kind": "part"}``: all active solid surfaces of the part;
    - ``{"kind": "body", "id": N}``: all surfaces of body ``N`` (positive or ``-5778``);
    - ``{"kind": "feature", "label": "..."}`` or ``{"kind": "feature", "id": N}``: all surfaces owned by that feature;
    - ``{"kind": "surface", "id": N}`` or a unique snapshot match using
      ``{"kind":"surface","surface_selector":{"feature":"sym_cut","surface_filter":{"normal":[0,0,1]}}}``.

    Optional material uses the same finish presets as assembly coloring. Final RGB
    and optical properties use ProMdlVisibleSideAppearancepropsGet after reload.
    RGB is checked both before save and after
    save/reload within ``1e-6`` tolerance.
    """
    return await _facade.invoke(
        general.submit,
        [{"op": "recolor_part", "assignments": assignments}],
        model_id,
        None,
        expected_revision,
    )


async def creo_set_sketch_dimensions(
    model_id: str,
    expected_revision: int,
    sketch: str | int,
    values: dict[str, float],
    verify_mode: VerifyMode = "final_reload",
) -> dict[str, Any]:
    """Modify named explicit sketch dimensions, or numeric sketch dimension IDs, and regenerate dependent features."""
    return await _facade.invoke(
        general.submit,
        [{"op": "set_sketch_dimensions", "sketch": sketch, "values": values}],
        model_id,
        None,
        expected_revision,
        verify_mode=verify_mode,
    )


async def creo_set_parameters(
    model_id: str, expected_revision: int, values: dict[str, float | str | bool | int]
) -> dict[str, Any]:
    """Create/update native part parameters. Supports numbers, booleans and strings."""
    return await _facade.invoke(
        general.submit,
        [{"op": "set_parameters", "values": values}],
        model_id,
        None,
        expected_revision,
    )


async def creo_set_relations(
    model_id: str, expected_revision: int, lines: list[str]
) -> dict[str, Any]:
    """Set native part relations using simple arithmetic assignments, e.g. d12 = SIZE / 2. Replaces the relation set."""
    return await _facade.invoke(
        general.submit, [{"op": "set_relations", "lines": lines}], model_id, None, expected_revision
    )


async def creo_set_material(
    model_id: str,
    expected_revision: int,
    name: str,
    density_g_cm3: float,
    young_modulus_mpa: float | None = None,
    poisson_ratio: float | None = None,
) -> dict[str, Any]:
    """Assign a native material and density to a part model via ProMaterialCreate/ProMaterialCurrentSet (FEAT-147).

    Sets the active part material density (in g/cm^3, converted to the part's native mass/length
    units) so creo_get_mass_properties computes real mass_g, center_of_gravity_mm and inertia
    both on the part and in multi-material assemblies. name must be 1-31 characters; density_g_cm3
    must be in (0, 50]. Optional young_modulus_mpa (> 0) and poisson_ratio (0 < v < 0.5) are
    written to ProMaterialdata when provided.
    Tip: you can also include {"op": "set_material", "name": ..., "density_g_cm3": ...} as the
    final operation of a creo_execute_plan to batch material assignment with modeling in one job.
    """
    op: dict[str, Any] = {
        "op": "set_material",
        "name": name,
        "density_g_cm3": density_g_cm3,
    }
    if young_modulus_mpa is not None:
        op["young_modulus_mpa"] = young_modulus_mpa
    if poisson_ratio is not None:
        op["poisson_ratio"] = poisson_ratio
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


async def creo_create_feature_tree(
    model_id: str, expected_revision: int, label: str, tree: dict[str, Any]
) -> dict[str, Any]:
    """Advanced native feature creation from Toolkit element tree JSON. Nodes: id, integer/double/string/reference/references, children.

    Element IDs and integer enum values can be symbolic SDK constants. Use creo_lookup_constants.
    Reference existing native sketches/model items. Feature-specific trees must follow installed
    SDK documentation. This low-level route does not automatically supply missing sections/collections.
    """
    return await _facade.invoke(
        general.submit,
        [{"op": "feature_tree", "label": label, "tree": tree}],
        model_id,
        None,
        expected_revision,
    )


async def creo_lookup_constants(prefix: str, limit: int = 100) -> dict[str, Any]:
    """Look up installed SDK element IDs and feature enum constants for advanced element-tree operations."""
    if not 1 <= limit <= 500:
        raise ToolError("limit must be 1–500")
    path = bridge.ROOT / "build/constants.json"
    if not path.exists():
        raise ToolError("Call creo_session_status to build the native worker first")
    constants = bridge.read_json(path)
    items = {k: v for k, v in constants.items() if k.startswith(prefix)}
    return {"constants": dict(list(items.items())[:limit]), "total_matches": len(items)}


TOOLS = (
    (creo_recolor_assembly, CREATE),
    (creo_recolor_part, CREATE),
    (creo_set_sketch_dimensions, CREATE),
    (creo_set_parameters, CREATE),
    (creo_set_relations, CREATE),
    (creo_set_material, CREATE),
    (creo_create_feature_tree, CREATE),
    (creo_lookup_constants, READ),
)
