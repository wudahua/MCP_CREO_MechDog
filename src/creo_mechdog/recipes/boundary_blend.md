# Boundary Blend Surface Loft (`creo_surface_loft`)

## 1. Sections & Guides
- **Sections**: 2–32 ordered entries (index 0 is the start section).
  - Sketch label or integer feature ID must own **one non-composite curve** (two curves allowed only for one closed profile); no entry may repeat across sections and guides.
  - **FEAT-065 M3 (Creo 12.4.0.0 live-verified)**: existing curve `{kind:'curve',id:N}` or quilt edge `{kind:'edge',id:N}` (read quilt edges via `creo_measure_surface_group` `open_edge_records`, not `creo_inspect_model` which enumerates solid edges only). `id` for `curve` is a **PRO_CURVE geometry ID (type 62)**, not a feature ID (`curve_from_points` receipt `curve_id`, or `creo_inspect_model(detail='full', section='features', include_geometry_ids=True)` → `curve_geometry_ids`). With BUG-415 and later an id hitting a `PRO_FEATURE` with exactly one non-composite `PRO_CURVE` auto-resolves and reports `section_sources[].resolved_from_feature_id`; non-curve or multi-curve features and unknown geometry IDs fail before create with `SURFACE_LOFT_INPUT_REJECTED` (and `candidate_curve_ids` where applicable). Older 0.139.1–0.141.1 builds misread a feature ID as a curve (`curve_type=-1`) and failed later at `CompleteFeature=-1`.
  - **Hard limits and craft precheck (`BUG-415`/`FEAT-277`)**: `sections` cap **32 including any convergence point**; at most **1** convergence point, first or last slot only; end-cap stations must extrapolate along the end tangent (`C_end + n_end*(s-S_TOTAL)`) — adjacent coincident non-point sections are refused with `SURFACE_LOFT_PRECHECK_REJECTED` before any feature is created. Read `craft_precheck.warnings` (area drop >20%, area growth >25%, centroid-path bend radius < section radius, dominant lobe phase step >0.30 cycles/station) and verify volume/area before `solidify`. For patterned handle/sweep work call `creo_get_recipe("fluted_l_handle")`.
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
- Published conditions (`v0.138.0`): Only condition='tangent' is published for non-free continuity.
  - `'free'`: accepted on any boundary (kernel default).
  - `'tangent'`: published ONLY at `boundary='first_section' or 'last_section'`, where that section is an edge {kind:'edge',id:N} with a single adjacent face (quilt boundary edge). Optional `stretch` in `(0, 5]` (default `1.0`) scales tangent influence. The direction is fixed: the surface leaves the boundary continuing the neighbouring face.
  - Example: `boundary_conditions=[{boundary:'first_section', condition:'tangent'}, {boundary:'last_section', condition:'tangent'}]` (Creo 12.4.0.0 measured `982.5888 mm2` arch with `G1 0.0 deg` at both seams vs `800 mm2` plane at 90 deg).
- **Fail-Closed boundaries (`v0.138.0`)**: `'curvature'` (G2), `'normal'`, and non-free conditions on `first_guide/last_guide` are refused before a job is queued (`SURFACE_LOFT_BOUNDARY_CONDITION_REJECTED`). Do not assume "lying on a symmetry plane" implies `normal`.

## 3. Creation Routes, Restricted `control_points` & Creo Version Boundaries
- `creation_route="element_tree"` (default):
  - Requires SDK symbols `PRO_E_BNBLN_*` (otherwise `SURFACE_LOFT_SDK_UNAVAILABLE`).
  - Supports `boundary_conditions` (`free`/`tangent`), curve/edge/point inputs, and `guides`.
  - **Creo 10 (release 42) note**: `element_tree` leaves the blend incomplete (`SURFACE_LOFT_ACCEPT_INCOMPLETE` even with `accept_unverified_completion=true`). Use `creation_route="resident_panel"` on Creo 10.
- `creation_route="resident_panel"`:
  - Replays recorded Creo UI commands through the verified resident callback (`protocol=4`, verify via `creo_callback_status`).
  - Each 1st-direction section (2–8) and 2nd-direction guide (up to 8) accepts `{label: "...", open_confirmed: true}` or `{feature_id: 97, open_confirmed: true}` (at most 11 total selections; one end may be `{kind: "datum_point_feature", label: "..."}`, never mixed with `guides` in the same feature).
  - Use a sketch, ordinary datum curve or curve-only import (including `curve_from_points`) owning one open non-composite curve. Numeric labels (including integer 97 and string "97") are local feature IDs. Check `model_id`, `revision`, owning feature and curve ID together. Repeated owners are rejected.
  - For coincident copies, filter selections to curves, cycle candidates with Query Select, then check the owner in the model tree and compare its ID with `inspect_model`. Matching length and endpoints alone cannot establish identity.
  - Does not support `boundary_conditions` or `template`. Check `creo_capabilities(detail="full", section="runtime")` for `surface_loft_panel` readiness.
- **Restricted `control_points` (`v0.136.0`, `resident_panel` ONLY)**:
  - Strictly limited to **2 open non-composite curve sections**, **no `guides`**, **1–2 control-point sets**, and **resident callback ready (`protocol=4`)**.
  - Format: `[[{"section": 0, "t": 0.79}, {"section": 1, "t": 0.50}]]` (`t` in `[0, 1]`, strictly increasing per section across sets). The worker creates arc-length curve datum points and binds them in the panel control-point table.
  - Out-of-scope requests (non-`resident_panel`, `>=3` sections, with `guides`, `>=3` sets, convergence-point section, or invalid/duplicate/out-of-order `t`) fail closed before queuing with `LOFT_CP_*` / `BLEND_CALLBACK_SETUP_REQUIRED`.

## 4. Industrial Surface Engineering Practices (`v0.138.0`)
1. **Symmetry-plane control (对称中面控制)**:
   - Model the right half (`X >= 0`) and mirror across `X=0` (`YZ` plane).
   - Because Loft `normal` and `curvature` (G2) are still Fail-Closed on `v0.138.0`, control symmetry tangency at the wireframe/section level: make cross-section start/end tangents orthogonal to `X=0` (or, on `element_tree` hosts supporting `tangent`, build a thin auxiliary helper surface normal to `X=0` and constrain `tangent` to its edge).
   - After `mirror` + `quilt_merge`, always measure the actual midline seam with `creo_inspect_surface_quality(edges=[...])` (target `max_g1_angle_deg < 0.1°` and check online `sampled_g2`).
2. **Prefer 4-sided primary patches (优先四边大面)**:
   - Decompose major exterior shells into clean, untwisted 4-sided patches (2–8 sections + 2–8 intersecting guides) before trimming secondary cutouts.
   - Multi-segment `wireframe_chain_loft` and non-planar N-sided `surface_fill` remain Fail-Closed on `v0.138.0`; use single-chain sections/guides or `composite_curve` + `resident_panel` `surface_loft` / planar `surface_fill`.
3. **Avoid degenerate poles (避免退化极点)**:
   - Do not pinch an entire primary patch into a zero-length pole; keep pole curvature isolated.
   - When a convergent tip is required (e.g., grip end `P3`), build the main body as a 4-sided patch up to the penultimate section (`P2`) and add the convergent tip as a separate `surface_loft` sharing the boundary section (and never combine a convergence point with `guides` in one `resident_panel` loft).
4. **Pre-thicken / pre-shell quality gate (加厚/抽壳前先体检)**:
   - Before `thicken` or `solidify -> shell`, run read-only `creo_inspect_surface_quality` on key seams (`edges=[...]`) and faces (`faces=[{"kind":"surface","id":N}, ...]`, `wall_thickness_mm=...`, `pull_direction=[0,0,1]`).
   - Check `seam.sampled_g2.max_abs_curvature_diff_per_mm`, trimmed-domain `gaussian_k_per_mm2` / `mean_h_per_mm`, `local_min_concave_radius_mm` / `local_thicken_risk_level`, and `draft.negative_samples`.
   - Remember `local_thicken_risk_level` is a **local oriented-curvature screening metric only**—it does not guarantee global self-intersection-free thickening or shelling.
5. **Save and reload before long-chain operations (长链操作前先保存重载)**:
   - Commit primary wireframe and base quilts with `verify_mode="final_reload"` and confirm `saved_file_reloaded_and_verified=true` before chaining downstream `surface_trim`, `quilt_merge`, `surface_round`, `solidify`, or `shell`.
   - Re-inspect `creo_inspect_model(section="quilts")` / `creo_measure_surface_group` (`open_edge_records`) across jobs instead of assuming pre-merge `quilt_id` / `edge_id` values survive.

## 5. Native `creo_execute_plan` Example (Two-Section Surface Loft)
> Note: `creo-ir/1.0` was removed in `0.112.0` (`IR_SCHEMA_VERSION_REMOVED`). Use native `creo_execute_plan` arrays directly.

```json
[
  {
    "op": "sketch",
    "label": "sec_1",
    "plane": "XY",
    "offset": 0.0,
    "dimensioning": "coordinates",
    "geometry_tolerance_mm": 0.001,
    "entities": [
      {"type": "b_spline", "name": "s1", "through_points": [[-30, 0], [0, 8], [30, 0]]}
    ]
  },
  {
    "op": "sketch",
    "label": "sec_2",
    "plane": "XY",
    "offset": 40.0,
    "dimensioning": "coordinates",
    "geometry_tolerance_mm": 0.001,
    "entities": [
      {"type": "b_spline", "name": "s2", "through_points": [[-30, 0], [0, 16], [30, 0]]}
    ]
  },
  {
    "op": "surface_loft",
    "label": "patch",
    "sections": [
      {"label": "sec_1", "open_confirmed": true},
      {"label": "sec_2", "open_confirmed": true}
    ],
    "interpolation": "straight",
    "creation_route": "resident_panel"
  }
]
```

## 6. Topological Selector (`semantic_ref`) Pattern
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
