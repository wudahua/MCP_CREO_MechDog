# Batch Feature Graph IR (`creo_execute_ir`) & Semantic References

## 0. Preferred Format: SW Feature Graph IR (`0.8.0-mechdog-draft`, MechDog Exchange Profile)
`creo_execute_ir` dispatches by `schema_version`:
- **`0.8.0-mechdog-draft` (preferred, `units="meters"`)**: validated and compiled offline by `src/creo_mechdog/crosscad/` according to `docs/interop/MECHDOG_EXCHANGE_PROFILE.md` and `src/creo_mechdog/contracts/mapping_matrix.json`.
  - Pass either inline `ir` or `ir_file` (absolute local path to a graph JSON or a SW `.analysis.json` envelope; `.analysis.json` extracts `artifact["ir"]`).
  - **Fail-closed**: any profile error or GAP rejects the entire graph offline with zero Creo calls and returns every GAP (`node_id`, `reason_code`, `hint`) plus per-node `compatibility`.
  - Offline CLI: `python -m creo_mechdog.crosscad compile <analysis.json|graph.json> --out <plan.json> [--report <gaps.json>]`.
- **`creo-ir/1.0` (deprecated, `units="mm"`)**: routed to the legacy `ir_compiler.py` path and returns `ir_compilation.deprecation` warning (`replacement_schema="0.8.0-mechdog-draft"`). Do not invest new workflows in `creo-ir/1.0`. Per D19 (M7 decision), the warning is retained (not deleted) until at least one full formal release cycle of the warning has shipped and missing node/selector parity is complete.
- **Cross-cad compilation boundary**: the C1 offline compiler auto-compiles 20 node types (the 18 Core types plus `loft` and `sweep` when their preconditions hold: `box`, `chamfer`, `circular_pattern`, `combine`, `extrude`, `fillet`, `hole`, `knit_surface`, `linear_pattern`, `loft`, `mirror`, `move_copy_body`, `revolve`, `rib`, `shell`, `sketch`, `surface_extrude`, `surface_planar`, `sweep`, `thicken`); other profile part nodes or out-of-scope options fail closed with `CROSSCAD_GAP_REJECTED` and must use `creo_execute_plan` (route A `creo_new_loft_part` or route B resident-callback `LoftOp` for loft). Assemblies compile fixed poses first and apply staged mates afterwards (never pass `mate` nodes to part compilation). Full 30-node legacy mapping, `semantic_ref` comparison, tolerances and GAP repair (<=3 rounds) are in `.agents/skills/creo-modeling/references/crosscad_interop.md`.
- Any other or missing `schema_version`: rejected offline with `IR_INVALID_SCHEMA_VERSION`.

## 1. Legacy IR Document Structure (`creo-ir/1.0`, Deprecated)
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

## 4. Offline Static Preflight & Structured Self-Healing Errors (FEAT-176)
`creo_execute_ir` compiles and preflights the lowered operations **before** any job exists or the serial Toolkit channel is touched:
- `IR_SCHEMA_VALIDATION_FAILED` keeps its code for operation schema failures, but now carries per-issue `errors[]` with `node_id` (mapped from the op index back to the producing node, including `box` sketch/extrude splits), `label`, `field`, and `suggested_fix` — without echoing raw inputs.
- `IR_PREFLIGHT_REJECTED` is raised by the static preflight layer: `REFERENCE_DEFINED_LATER` (a node references a label produced by a later node of the same IR), `REFERENCE_UNRESOLVED` (new-model IRs only: labels outside the plan and built-in template names, with `close_matches` suggestions), and `PARAM_OUT_OF_RANGE` (numeric fields violating their own schema bounds).
- Advisory warnings (`BSPLINE_COLLINEAR`, `BSPLINE_TANGENT_DIRECTION_CONFLICT`, ...) never block; they are returned on the compiled IR and surfaced as `ir_compilation.preflight_warnings`, and also ride along `sketch_warnings` in the plan manifest.
- Every issue's `suggested_fix` is directly actionable (`action`, `field`, `suggested_value`, or `reorder_operations` with op indexes). Duplicate vertices and zero-length segments are **rejected with a fix, never silently filtered** — dropping geometry would change entity names, dimension references, and the built shape.
