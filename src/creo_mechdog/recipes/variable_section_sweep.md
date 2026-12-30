# Sweep & Variable-Section Surface Workflow (`creo_sweep`)

## 1. Constant-Section Sweep (`creo_sweep`)
- **Trajectory**: sketch label/feature ID or explicit curve/edge reference list (`[{kind: "curve"|"edge", id: N}]` or `semantic_ref`).
- **Profile coordinates**: local `(u, v)` in Creo's generated section frame at the trajectory start point.
- **Modes**:
  - `mode="add"` / `"cut"`: closed profile required; optional `thin` wall thickness (mm) and `new_body=true`.
  - `mode="surface"`: open or closed profile producing a datum surface quilt; set `capped=true` to cap ends on closed profiles.
- Named profile dimensions can be updated later with `creo_set_sketch_dimensions` using the sweep feature's `label`.

## 2. Variable-Section / Freeform Surface Workflow (Multi-Section Loft Fallback)
> **Capability Boundary (`v0.138.0`, `FEAT-271` Task 2.2)**: Native Variable-Section Sweep (VSS) with section-level `trajpar` relations remains **Fail-Closed** (Creo 10 probe verified 4/6 element-tree branches, but C TOOLKIT exposes no public API to bind section-level `trajpar` relations). Do not call an unregistered VSS op or assume `creo_sweep` evaluates `trajpar`.

When section geometry must vary continuously along guide trajectories, use the verified multi-section `surface_loft` fallback:
1. Build ordered cross-section sketches on explicit local frames (orthogonal to spine tangent, with a consistent anti-twist major axis) or 3D wireframe curves (`curve_from_points`, `composite_curve`, `intersect_curve`).
2. Build 2–8 guide trajectories intersecting every section cleanly (within 0.5 mm; verify with `creo_surface_loft(mode="preflight_references")`).
3. Create the multi-section variable surface via `creo_surface_loft` (see `creo_get_recipe(topic="boundary_blend")`). On Creo 10, use `creation_route="resident_panel"`; for 2 open non-composite sections without guides, restricted `control_points` (1–2 sets) is available on `resident_panel` (`v0.136.0`) to control twist.
4. Save and reload (`verify_mode="final_reload"`) before long downstream `surface_trim` / `quilt_merge` / `thicken` / `solidify` chains.
5. Validate continuity, curvature, local concave radius, and draft BEFORE thickening/shelling via `creo_inspect_surface_quality` (online G2 + K/H + `local_min_concave_radius_mm` + `pull_direction` Draft) and `creo_get_mass_properties`.

## 3. Published 3D Wireframe Ops & Fail-Closed Boundaries (`v0.138.0`)
- **`intersect_curve` (`creo_execute_plan` op, published)**: Quilt–Quilt (`mode="quilt_quilt"`) or Quilt–Datum Plane (`mode="quilt_datum_plane"`). Supports `branch_policy="all_branches" | "require_single" | "nearest_midpoint"` (with `near_point_mm` and optional `selection_margin_mm`); multi-branch results are never silently merged.
- **`surface_curve_offset` (`creo_execute_plan` op, restricted)**: Requires `offset_semantics="kernel_normal_to_surface"` (offsets normal to the reference surface, **NOT** geodesic/on-surface arc distance; receipts report `geodesic_verified=false`, `on_surface_offset_verified=false`).
- **Fail-Closed (`v0.138.0`)**: Geodesic on-surface curve offset (`OFFSET_IN_QUILT` / `PRO_OFFSET_BOUNDARY`), multi-segment `project_curve_chain`, and `wireframe_chain_loft` are refused before queuing. Use single-curve `project_curve` or `intersect_curve` + `composite_curve` instead.

## 4. Native `creo_execute_plan` Example (Constant-Section Surface Sweep + Thicken)
> Note: `creo-ir/1.0` was removed in `0.112.0` (`IR_SCHEMA_VERSION_REMOVED`). Use native `creo_execute_plan` arrays directly.

```json
[
  {
    "op": "sketch",
    "label": "traj",
    "plane": "XZ",
    "offset": 0.0,
    "entities": [
      {"type": "line", "name": "t0", "start": [0, 0], "end": [40, 0]},
      {"type": "arc", "name": "t1", "center": [40, 20], "radius": 20, "start_angle": -90, "end_angle": 0}
    ]
  },
  {
    "op": "sweep",
    "label": "duct_wall",
    "trajectory": "traj",
    "mode": "surface",
    "profile": [
      {"type": "circle", "name": "c0", "center": [0, 0], "radius": 10.0}
    ]
  },
  {
    "op": "thicken",
    "label": "duct_solid",
    "reference": {"kind": "quilt_feature", "label": "duct_wall"},
    "thickness": 2.0,
    "side": "positive",
    "new_body": false
  }
]
```

## 5. Topological Selector (`semantic_ref`) Pattern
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

### 4.1 Legacy `creo-ir/1.0` Reference (Deprecated, Compatibility Only)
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
