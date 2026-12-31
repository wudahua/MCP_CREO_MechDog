# Consumer Electronics Multi-Block Shell & Multi-Part Control Assembly

Use this recipe for consumer electronics product-level appearance assemblies (game controllers, wireless earbuds cases, ergonomic mice, handhelds, drone shells) built on `v0.140.0+` public MCP capabilities.

## 1. Architecture: Multi-Block Split vs Single Soft Shell

When a product requires crisp dual-tone shadow gaps, recessed control bays, and proud tactile controls, avoid modeling the entire enclosure as one monolithic soft loft with flat end caps:

- **Outer shell (white wing / primary skin)**:
  - Loft the right half (`X >= 0`) with tangent-orthogonal profiles at the symmetry plane `X = 0`, mirror across `plane={"kind": "datum_plane", "axis": "x"}`, `quilt_merge`, and `solidify(mode="add")`.
  - **Eliminate flat end caps**: end the lofted arm/grip in an exact circular/semicircular profile of radius `R`, then `revolve(mode="add", angle=360.0)` a matching 4-point cubic Bézier quarter-ellipse (`rx`, `ry = R`) around the grip tip axis to form a smooth tangent ellipsoidal dome.
  - Carve dual-tone bays (touchpad bay, lower U-chin, shoulder trigger bays, recessed button wells, speaker blind micro-holes) with explicit clearance margins (`>= 0.4 mm`) relative to the inner core.
- **Inner core (piano-black chassis / recessed frame)**:
  - Offset the inner core `0.8–1.2 mm` inward relative to the outer shell to create a consistent `0.3–0.5 mm` visual shadow gap.
  - Apply explicit relief cuts (`extrude(mode="cut")`) under outer-shell bosses, craters, and wing overhangs so `creo_check_interference` reaches **0 exact interference pairs** (`ProFit`).
- **Independent control parts (16–25+ solid parts)**:
  - Build each tactile control as its own single-material solid `.prt` in the shared world coordinate frame so assembly placement is exact with zero manual coordinate drift:
    - **Curved shoulder bumpers & triggers**: XZ-plane contoured profiles with `extrude(mode="add")` + ergonomic finger-hook overhang.
    - **Tilted touchpads & lightbars**: sloped XZ slab with top-surface offset trims; pair left/right `1.2 mm` ice-blue lightbar strips with `0.3–0.5 mm` gap to both touchpad and outer shell.
    - **Revolved thumbsticks**: 360° revolve combining spherical dust dome + cylindrical stalk + concave-top mushroom cap (`b_spline` or tangent arc) positioned inside volcano craters with `>= 0.5 mm` radial clearance.
    - **Proud action buttons & split D-pad**: 4 proud dome-topped action keys and 4 independent inward-tilted D-pad wedges (separate D-pad pockets by `>= 0.4 mm` in the same sketch so closed loops never share a vertex / trigger `branched` contour preflight).

## 2. Creo 10 Sketch & Assembly Pitfalls Verified Live

- **`XZ` sketch plane normal**: In Creo, `XZ` normal points toward `-Y` (`(0, -1, 0)`). Cutting from `offset = +55.0` inward (`Y: +55 -> -60`) requires `direction="positive"`.
- **Async assembly creation**: `creo_new_assembly` returns an async `job_id`; always poll `creo_get_job` to `succeeded` before submitting `assemble_component` operations.
- **Fixed world-frame placement**: Omit `constraint_type` on `assemble_component` when assembling parts built in the shared world coordinate frame.
- **Fresh material family names on recolor**: When iterating on `creo_recolor_assembly` within the same Creo session, use unique family names (e.g., `v40_white`, `v40_black`, `v40_iceblue`) so Creo does not reuse cached RGB appearances from earlier assemblies.
- **Zero-hardcoded-ID discipline**: Never hardcode integer `edge_id` or `quilt_id` in plan generators; use `as_quilt` + `{"kind": "quilt_alias", "alias": "..."}` or semantic edge selectors (`bbox_slice_edges`, `facing_direction_edges`, `shared_interface_edges`, `open_loop_nearest`).

## 3. Product-Level Verification Checklist

1. **Single-material solids**: Every part finishes with `saved_file_reloaded_and_verified=true` and `inspection_summary.single_material_solid=true`.
2. **Exact interference**: Run `creo_check_interference(model_id=asm_id)` and require `interference_count == 0` (`ProFit`).
3. **STEP & multi-view visual audit**: Export `creo_export_model(format="step")` (verify non-empty STEP) and serial `creo_export_model(format="jpeg", response_detail="summary")` across `isometric`, `top`, `front`, `right`, `left`, `back`, `bottom` (`fit="tight"`), inspecting every image visually before declaring completion.
