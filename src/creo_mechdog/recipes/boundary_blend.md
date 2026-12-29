# Boundary Blend Surface Loft (`creo_surface_loft`)

## 1. Sections & Guides
- **Sections**: 2–32 ordered entries (index 0 is the start section).
  - Sketch label or integer feature ID must own **one non-composite curve** (two curves allowed only for one closed profile); no entry may repeat across sections and guides.
  - **FEAT-065 M3 (Creo 12.4.0.0 live-verified)**: existing curve `{kind:'curve',id:N}` or quilt edge `{kind:'edge',id:N}` (read quilt edges via `creo_measure_surface_group` `open_edge_records`, not `creo_inspect_model` which enumerates solid edges only). Wrong IDs fail with `SURFACE_LOFT_INPUT_REJECTED`.
  - Optional convergence point `{kind: "point", id: N}` or `{kind: "datum_point_feature", label: "..."}` allowed at **first or last section only** (never a guide, never both ends).
- **Interpolation**:
  - 2 sections: ruled (`interpolation="straight"` is exact).
  - 3+ sections: one smooth blend through every section (`interpolation="smooth"` required; `"straight"` is refused above 2).
- **Guides (2nd direction, `PRO_E_BNBLN_2DIR`)**:
  - Optional 2–8 distinct sketches/curves/edges (never points; 1 guide alone never regenerates).
  - **Mesh precheck (FEAT-101 3A/3B)**: every guide must cross every open section **once** in the **same order** (tolerance 0.5 mm). Violations fail before feature creation with `SURFACE_LOFT_PRECHECK_REJECTED`. A guide stored in reverse direction is informational (`blocking=false`); the kernel aligns it automatically.
  - Offline preflight: call `creo_surface_loft(mode="preflight_references", reference_snapshot={model_id, revision, geometry, check_guide_intersections: true})` with `polyline_mm` samples before submitting a job.

## 2. Boundary Conditions (`boundary_conditions`, element_tree only)
- Up to 4 `{boundary, condition}` items (`first_section | last_section | first_guide | last_guide`).
- Published conditions:
  - `'free'`: accepted on any boundary (kernel default).
  - Only condition='tangent' is published, at `boundary='first_section' or 'last_section'`, where that section is an `edge {kind:'edge',id:N} with a single adjacent face` (quilt boundary edge). The direction is fixed: the surface leaves the boundary continuing the neighbouring face (no flip/weight).
  - Example: `boundary_conditions=[{boundary:'first_section', condition:'tangent'}, {boundary:'last_section', condition:'tangent'}]` (Creo 12.4.0.0 measured `982.5888 mm2` arch with `G1 0.0 deg` at both seams vs `800 mm2` plane at 90 deg).
- `'curvature'`, `'normal'`, and non-free conditions on `first_guide/last_guide` are refused before a job is queued (`SURFACE_LOFT_BOUNDARY_CONDITION_REJECTED`).

## 3. Creation Routes & Creo Version Boundaries
- `creation_route="element_tree"` (default):
  - Requires SDK symbols `PRO_E_BNBLN_*` (otherwise `SURFACE_LOFT_SDK_UNAVAILABLE`).
  - Supports `boundary_conditions`, curve/edge/point inputs, and `guides`.
  - **Creo 10 (release 42) note**: `element_tree` leaves the blend incomplete (`SURFACE_LOFT_ACCEPT_INCOMPLETE` even with `accept_unverified_completion=true`). Use `creation_route="resident_panel"` on Creo 10.
- `creation_route="resident_panel"`:
  - Replays recorded Creo UI commands through the verified resident callback.
  - Each 1st-direction section (2–8) and 2nd-direction guide (up to 8) accepts `{label: "...", open_confirmed: true}` or `{feature_id: 97, open_confirmed: true}` (at most 11 total selections; one end may be `{kind: "datum_point_feature", label: "..."}`).
  - Use a sketch, ordinary datum curve or curve-only import (including curve_from_points) owning one open non-composite curve. Numeric labels (including integer 97 and string "97") are local feature IDs. A geometry ID or a feature ID copied from a different model can name a different object. Check model_id, revision, owning feature and curve ID together. Repeated owners are rejected.
  - For coincident copies, filter selections to curves, cycle candidates with Query Select, then check the owner in the model tree and compare its ID with inspect_model. Matching length and endpoints alone cannot establish identity.
  - Does not support `boundary_conditions` or `template`. Check `creo_capabilities(detail="full", section="runtime")` for `surface_loft_panel` readiness.

## Extended Workflow Examples

> Lazy-loaded recipe for complex freeform boundary-blend surfaces.
> Query live capability limits via `creo_capabilities(category='surface')`.

## 1. Key Modeling Rules
- **Sections (1st direction)**: 2–32 ordered sketches, spatial curves (`{kind: "curve", id: N}`), or quilt boundary edges (`{kind: "edge", id: N}`).
  - 2 sections: `interpolation="straight"` (ruled) or `"smooth"`.
  - 3+ sections: `interpolation="smooth"` required.
- **Guides (2nd direction)**: optional 2–8 distinct sketches/curves/edges (every guide must intersect every section once within 0.5 mm).
- **Boundary Conditions (`element_tree` route)**: `'free'` or `'tangent'` (on `first_section` / `last_section` quilt boundary edges).
- **Creo 10 note**: For `element_tree` limitations on release 42, use `creation_route="resident_panel"` or `creo_surface_fill` / `creo_new_loft_part` depending on geometry topology.

## 2. Standard `creo_execute_ir` JSON Example
```json
{
  "schema_version": "creo-ir/1.0",
  "units": "mm",
  "model_name": "freeform_patch_demo",
  "nodes": [
    {
      "id": "sec_1",
      "type": "sketch",
      "plane": "XY",
      "offset": 0.0,
      "dimensioning": "autodim",
      "geometry_tolerance_mm": 0.001,
      "entities": [
        {"type": "spline", "name": "s1", "points": [[-30, 0], [0, 8], [30, 0]]}
      ]
    },
    {
      "id": "sec_2",
      "type": "sketch",
      "plane": "XY",
      "offset": 40.0,
      "dimensioning": "autodim",
      "geometry_tolerance_mm": 0.001,
      "entities": [
        {"type": "spline", "name": "s2", "points": [[-30, 0], [0, 16], [30, 0]]}
      ]
    },
    {
      "id": "patch",
      "type": "surface_loft",
      "sections": ["sec_1", "sec_2"],
      "interpolation": "straight"
    }
  ]
}
```

## 3. Topological Selector (`semantic_ref`) Pattern
When referencing generated quilt edges or faces in downstream rounds, trims, or tangency constraints, prefer `semantic_ref` over brittle raw IDs:
```json
{
  "edge": {
    "kind": "semantic_ref",
    "target": "edge",
    "length_mm": 60.0,
    "bbox_mm": {"min": [-31.0, -1.0, -1.0], "max": [31.0, 10.0, 1.0]}
  }
}
```
