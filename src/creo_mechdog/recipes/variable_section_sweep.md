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

## Extended Workflow Examples

> Lazy-loaded recipe for open/closed surface sweeps and variable-section workflows.
> Query live capability limits via `creo_capabilities(category='surface')`.

## 1. Key Modeling Rules
- **Trajectory**: one open or closed sketch / spatial curve (`{kind: "curve", id: N}`).
- **Section frame**: local `(u, v)` coordinates lie perpendicular to the trajectory start tangent.
- **Surface vs Solid**: set `mode="surface"` for open profile walls, then cap with `surface_fill` + `quilt_merge` + `solidify`, or use `thicken` (`reference={"kind":"quilt_feature","label":...}`) for constant-thickness shells. For `thicken(side="symmetric")`, `thickness` is the **total** wall thickness; `new_body=true` (verified in 0.106.0) creates a separate body and returns `body_id`/`body_label`/`new_body_verified`.
- **Varying cross-sections**: when section profile changes along the spine, use multi-section `surface_loft` with 2–8 guide trajectories.

## 2. Standard `creo_execute_ir` JSON Example
```json
{
  "schema_version": "creo-ir/1.0",
  "units": "mm",
  "model_name": "sweep_duct_demo",
  "nodes": [
    {
      "id": "traj",
      "type": "sketch",
      "plane": "XZ",
      "offset": 0.0,
      "entities": [
        {"type": "line", "name": "t0", "start": [0, 0], "end": [40, 0]},
        {"type": "arc", "name": "t1", "center": [40, 20], "radius": 20, "start_angle": -90, "end_angle": 0}
      ]
    },
    {
      "id": "duct_wall",
      "type": "sweep",
      "trajectory": "traj",
      "mode": "surface",
      "profile": [
        {"type": "circle", "name": "c0", "center": [0, 0], "radius": 10.0}
      ]
    },
    {
      "id": "duct_solid",
      "type": "thicken",
      "reference": {"kind": "quilt_feature", "label": "duct_wall"},
      "thickness": 2.0,
      "side": "positive",
      "new_body": false
    }
  ]
}
```

## 3. Topological Selector (`semantic_ref`) Pattern
Target the swept end rim edge or outer cylindrical surface cleanly without guessing raw IDs:
```json
{
  "surface": {
    "kind": "semantic_ref",
    "target": "surface",
    "normal": [0.0, 0.0, 1.0],
    "bbox_mm": {"min": [-12.0, -12.0, 19.0], "max": [12.0, 12.0, 21.0]}
  }
}
```
