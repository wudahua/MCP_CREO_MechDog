# Batch Feature Graph IR (`creo_execute_ir`) & Semantic References

## 1. IR Document Structure (`creo-ir/1.0`)
```json
{
  "schema_version": "creo-ir/1.0",
  "units": "mm",
  "angle_units": "deg",
  "model_type": "part",
  "model_name": "bracket_v1",
  "assertions": {"require_solid": true},
  "nodes": [
    {"id": "base", "type": "box", "width_mm": 80, "depth_mm": 50, "height_mm": 20},
    {
      "id": "top_fillet",
      "type": "fillet",
      "radius": 2.0,
      "references": [
        {
          "edge": {
            "kind": "semantic_ref",
            "target": "edge",
            "bbox_mm": {"min": [-41, 24, 19], "max": [41, 26, 21]},
            "length_mm": 80.0,
            "length_tolerance_mm": 0.1,
            "adjacent_normals": [[0, 0, 1], [0, 1, 0]]
          }
        }
      ]
    }
  ]
}
```
- All structural, unit, schema-version, node-ID, and reference checks run **offline** before touching Creo (invalid IR produces zero Creo calls and zero revision changes).
- Supported node types include `box`, `sketch`, `extrude`, `revolve`, `hole`, `round`/`fillet`, `chamfer`, `shell`, `draft`, `rib`, `mirror`, `linear_pattern`, `axis_pattern`, `datum_*`, `sweep`, `surface_loft`, `surface_trim`, `quilt_merge`, `thicken`, `solidify`, `project_curve`, `curve_from_points`, and `boolean_bodies`.

## 2. Semantic Geometry Reference (`semantic_ref`)
Use `{kind: "semantic_ref", target: "surface" | "edge" | "curve", ...}` instead of brittle internal IDs:
- `bbox_mm`: `{min: [x, y, z], max: [x, y, z]}` in mm (`bbox_mode`: `"contains"` default or `"match"`).
- `normal`: `[nx, ny, nz]` (`normal_mode`: `"directed"` default or `"undirected"`, `normal_tolerance_deg`: default `1.0`).
- `adjacent_normals`: multiset of adjacent planar face normals `[[nx, ny, nz], ...]` (preserves duplicates).
- `length_mm` + `length_tolerance_mm` (or `length_range_mm: [min, max]`) for edges/curves.
- `area_range_mm2: [min, max]` for surfaces; `feature` to scope to one owning feature.
- C++ resolves strictly to `RESOLVED` (exactly 1 match), `AMBIGUOUS` (>1 matches, refused with candidate IDs), or `UNRESOLVED` (0 matches); it never guesses the first candidate by index.

## 3. Single-Job Batching & Fast-Path Tips
- **Choose the right batch entry**: use `creo_execute_plan` whenever a part mixes solids with sheetmetal, assembly, `loft`, airfoil sections, or `feature_state` delete/suppress; use `creo_execute_ir` for declarative solid/surface graphs with `semantic_ref`.
- **Avoid build → inspect → round splits**: combine `sketch` + `extrude`/`revolve` + `round(edge_filter with merge_same_circle=true)` or `semantic_ref` in **one** batch submission. Use `round(dry_run=true)` only when edge topology is uncertain (skips preview rasterization and leaves `revision` unchanged).
- **Inline wait**: submissions automatically wait up to 12 s (`wait_seconds` configurable up to 25 s, or `0` to return immediately). When `inline_completed=true`, read the terminal result directly without calling `creo_get_job`.
- **Before `loft`**: check `creo_capabilities` (`overview.direct_blend_callback.loft_callable_now`); if `false`, use `creo_new_loft_part` (callback-free) or enable `allow_resident_callback_autostart` instead of submitting a doomed `loft` op.
