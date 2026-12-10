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
  - Each 1st-direction section (2–8) and 2nd-direction guide (up to 8) must be written as `{label: "...", open_confirmed: true}` (at most 11 total selections; one end may be `{kind: "datum_point_feature", label: "..."}`).
  - Does not support `boundary_conditions` or `template`. Check `creo_capabilities(detail="full", section="runtime")` for `surface_loft_panel` readiness.
