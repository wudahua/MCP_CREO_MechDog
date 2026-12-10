# Sweep & Variable-Section Surface Workflow (`creo_sweep`)

## 1. Constant-Section Sweep (`creo_sweep`)
- **Trajectory**: sketch label/feature ID or explicit curve/edge reference list (`[{kind: "curve"|"edge", id: N}]` or `semantic_ref`).
- **Profile coordinates**: local `(u, v)` in Creo's generated section frame at the trajectory start point.
- **Modes**:
  - `mode="add"` / `"cut"`: closed profile required; optional `thin` wall thickness (mm) and `new_body=true`.
  - `mode="surface"`: open or closed profile producing a datum surface quilt; set `capped=true` to cap ends on closed profiles.
- Named profile dimensions can be updated later with `creo_set_sketch_dimensions` using the sweep feature's `label`.

## 2. Variable-Section / Freeform Surface Workflow
When section geometry must vary continuously along guide trajectories (variable-section sweep equivalent in this MCP surface):
1. Build ordered cross-section sketches (or projected/3D curves) along the spine/axis.
2. Build 2–8 guide trajectories intersecting every section cleanly (within 0.5 mm).
3. Create the multi-section variable surface via `creo_surface_loft` (see `creo_get_recipe(topic="boundary_blend")`).
4. Trim/merge with `creo_surface_trim` + `creo_quilt_merge`, then convert to solid via `creo_thicken` or `creo_solidify`.
5. Validate continuity and geometry via `creo_inspect_surface_quality` / `creo_measure_surface_curvature` / `creo_get_mass_properties`.
