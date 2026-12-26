# Batch Feature Graph IR (`creo_execute_ir`) & Semantic References

## 0. Preferred Format: Unified Exchange Profile IR & `creo-analysis/1`
`creo_execute_ir` dispatches by `schema_version`:
- **`crosscad-ir/1.1` / `crosscad-ir/1.0` / `0.8.0-mechdog-draft` (`units="meters"`)**: validated and compiled offline by `src/creo_mechdog/crosscad/` according to `docs/interop/MECHDOG_EXCHANGE_PROFILE.md` and `src/creo_mechdog/contracts/mapping_matrix.json`.
  - Pass either inline `ir` or `ir_file` (absolute local path, max 16 MiB). Supported envelopes: bare graph JSON, SW `.analysis.json` (extracts `ir.graph` — with `out2_recipe.graph` / legacy fallback, **not** `artifact["ir"]`), `crosscad-package/1`, or single-file **`creo-analysis/1`**.
  - **Fail-closed**: any profile error or GAP rejects the entire graph offline with zero Creo calls (`native_called=false`) and returns every GAP (`node_id`, `reason_code`, `hint`) plus per-node `compatibility`.
  - **Dry-run**: `creo_execute_ir(..., dry_run=true)` runs offline compilation and static preflight only (`native_called=false`, returns compiled `operations`, `warnings`, and `compatibility` without submitting a job).
  - **Offline CLI**:
    - `python -m creo_mechdog.crosscad compile <analysis.json|graph.json> --out <plan.json> [--report <gaps.json>]`
    - `python -m creo_mechdog.crosscad export-analysis <ir_source.json> --out <model.creo.analysis.json>`
    - `python -m creo_mechdog.crosscad inspect-analysis <model.creo.analysis.json>`
    - `python -m creo_mechdog.crosscad preflight <model.creo.analysis.json>`
    - `python -m creo_mechdog.crosscad verify <model.creo.analysis.json> --measurement <meas.json> [--inspection <insp.json>] [--out <report.json>]`
    - `python -m creo_mechdog.crosscad plan-assembly <asm.creo.analysis.json> [--registry <reg.json>] [--strict-registry] [--out <plan.json>]`
- **`creo-ir/1.0` (retired in `0.112.0` / `FEAT-236`)**: **removed**. Passing `schema_version="creo-ir/1.0"` is rejected offline with `IR_SCHEMA_VERSION_REMOVED` (`native_called=false`). Migrate all graphs to `crosscad-ir/1.1` / `crosscad-ir/1.0` / `0.8.0-mechdog-draft`.
- **Cross-CAD compilation boundary**: the C1 offline compiler auto-compiles **32/36** profile node types (Profile `1.1.0`):
  - Base 20: `box`, `chamfer`, `circular_pattern`, `combine`, `extrude`, `fillet`, `hole`, `knit_surface`, `linear_pattern`, `loft`, `mirror`, `move_copy_body`, `revolve`, `rib`, `shell`, `sketch`, `surface_extrude`, `surface_planar`, `sweep`, `thicken`.
  - Sheet metal 3: `sheet_metal`, `sketched_bend`, `edge_flange` (plus trailing post-forming solid/datum features such as `sketch` + `extrude(cut)`, `hole`, `fillet`, `chamfer`).
  - Surface & 3D 7: `sketch_3d`, `surface_loft`, `trim_surface`, `surface_revolve`, `surface_sweep`, `surface_offset`, `surface_fill`.
  - Added in `0.109.0` (2): `helix` (with `sweep(path=helix)` -> `helical_sweep`), `curve_pattern` (-> `curve_array_extrude`).
  - Remaining part nodes (`hem`, `mirror_body`) and pure assembly nodes (`component`, `mate`) fail closed with `CROSSCAD_GAP_REJECTED`.
- **Assembly transform convention**: `creo_execute_ir` rejects pure assembly IR graphs with a single concise `GAP_UNSUPPORTED_NODE_V1`. Use `crosscad.compile_assembly_fixed` or `python -m creo_mechdog.crosscad plan-assembly`, which emit explicit 3x3 `rotation_matrix` with `rotation_convention="column"`. If calling `assemble_component` directly with `transform_13`, remember `transform_13[0:9]` is read **row-major**: column-major SW 13-tuples must pass `rotation_convention="row"` or be transposed into `rotation_matrix` with `rotation_convention="column"`.
- **Automatic baseline verification**: when `creo_execute_ir` receives a `creo-analysis/1` envelope or SW `.analysis.json` with a usable volume baseline, it attaches `baseline_verification` / `sw_analysis_baseline_verification` to `ir_compilation` and promotes `BASELINE_DEVIATION_EXCEEDED` to top-level `result["warnings"]` if rebuilt geometry deviates from the embedded baseline (prevents partial-subset IR graphs from silently appearing fully verified).
- **Partial IR subset check**: always compare `ir.graph.nodes` against `recipe.features` / `_note` / `ir.verification.mechdog_report`. Graphs labeled as an "expressible subset" (`com_supplement`, missing `helix`/`hem`/holes) must not be treated as complete deliveries solely on `saved_file_reloaded_and_verified=true`.
- Any other or missing `schema_version`: rejected offline with `IR_INVALID_SCHEMA_VERSION`.

## 1. Circle Edge Anchors (`chamfer` / `fillet`) & Revolving Open Axis Contours
- For full circular hole/boss edges in `chamfer.edges[]` or `fillet.edges[]`, prefer a circle selector over a bare `near` point:
  ```json
  {"kind": "circle", "center": [0.01, 0.0, 0.0], "radius": 0.00225, "axis": [0, 0, 1], "full_circle": true}
  ```
  (Meters for `center`/`radius`, or mm for `center_mm`/`radius_mm`.)
- For non-thin `revolve` sketches whose two dangling contour endpoints lie on `revolve.axis` (for example when the source axis edge was marked `construction: true`), the compiler automatically inserts the closing axis line segment and emits `REVOLVE_AXIS_CLOSURE_ADDED`.

## 2. Semantic Geometry Reference (`semantic_ref`, Native Plans)
Use `{kind: "semantic_ref", target: "surface" | "edge" | "curve", ...}` in `creo_execute_plan` instead of brittle internal IDs:
- `bbox_mm`: `{min: [x, y, z], max: [x, y, z]}` in mm (`bbox_mode`: `"contains"` default or `"match"`).
- `normal`: `[nx, ny, nz]` (`normal_mode`: `"directed"` default or `"undirected"`, `normal_tolerance_deg`: default `1.0`).
- `adjacent_normals`: multiset of adjacent planar face normals `[[nx, ny, nz], ...]` (preserves duplicates).
- `length_mm` + `length_tolerance_mm` (or `length_range_mm: [min, max]`) for edges/curves.
- `area_range_mm2: [min, max]` for surfaces; `feature` to scope to one owning feature.
- C++ resolves strictly to `RESOLVED` (exactly 1 match), `AMBIGUOUS` (>1 matches, refused with candidate IDs), or `UNRESOLVED` (0 matches); it never guesses the first candidate by index.

## 3. Single-Job Batching & Fast-Path Tips
- **Choose the right batch entry**: use `creo_execute_plan` whenever a part mixes solids with native `loft`, airfoil sections, `feature_state` delete/suppress, or assembly placement; use `creo_execute_ir` for Exchange Profile / `creo-analysis/1` graphs.
- **Avoid build → inspect → round splits**: combine `sketch` + `extrude`/`revolve` + `round(edge_filter with merge_same_circle=true)` or `semantic_ref` in **one** batch submission. Use `round(dry_run=true)` only when edge topology is uncertain (skips preview rasterization and leaves `revision` unchanged).
- **Inline wait**: submissions automatically wait up to 12 s (`wait_seconds` configurable up to 25 s, or `0` to return immediately). When `inline_completed=true`, read the terminal result directly without calling `creo_get_job`.
- **Before `loft`**: check `creo_capabilities` (`overview.direct_blend_callback.loft_callable_now`); if `false`, use `creo_new_loft_part` (callback-free) or enable `allow_resident_callback_autostart` instead of submitting a doomed `loft` op.

## 4. Offline Static Preflight & Structured Self-Healing Errors (FEAT-176)
`creo_execute_ir` compiles and preflights the lowered operations **before** any job exists or the serial Toolkit channel is touched:
- `IR_SCHEMA_VALIDATION_FAILED` maps each error back to the producing `node_id` with `label`, `field`, and `suggested_fix` — without echoing raw inputs.
- `IR_PREFLIGHT_REJECTED` catches `REFERENCE_DEFINED_LATER`, `REFERENCE_UNRESOLVED` (new-model IRs only, with `close_matches`), and `PARAM_OUT_OF_RANGE`.
- Advisory warnings (`BSPLINE_COLLINEAR`, `REVOLVE_AXIS_CLOSURE_ADDED`, `BASELINE_DEVIATION_EXCEEDED`, ...) are surfaced on `ir_compilation.preflight_warnings` and promoted into top-level `result["warnings"]`.
- Duplicate vertices and zero-length segments are **rejected with a fix, never silently filtered**.
