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

## 3. Industrial Surfacing & Tooling-Split Rules (v0.144.0+ / FEAT-283)

Four live-verified rules for eliminating "pointy small-ball grips, boxy shoulder keys, and floating flat touchpads":

1. **Split surfaces instead of forcing one parallel loft (拆面不硬挤)**:
   - Model the central body (`X = 0` symmetry zone) and oblique ergonomic grips as **separate surface domains** that meet and merge cleanly, rather than forcing a single stack of parallel `YZ` sections to bend sharply down into an angled handle.
   - Keep `s0` and `s1` tangent-orthogonal to `X = 0` on the central body, mirror across `X = 0`, and verify midline `G1/G2` continuity with `creo_inspect_surface_quality(mode="seam_plane")` before solidifying.
   - Loft each oblique grip along its true 3D spine (`P0 → P1 → P2 → P2b → P3`) on non-parallel right-handed oblique datum planes (`plane={"origin": ..., "u_axis": ..., "v_axis": ...}`), finishing with a smooth tapered intermediate ring + convergent tip cap instead of a flat end cap or tacked-on small sphere.
2. **Uniform 16–20 point isoparametric resampling to prevent loft twist (等参 16–20 点统一采样防放样扭转)**:
   - Before submitting oblique multi-section `surface_loft`, preprocess every closed cross-section with `creo_mechdog.section_rebuild` (`align_oblique_sections_3d(..., count=20)` + `split_section_for_panel_loft(...)`): uniform arc-length resampling (16 or 20 points), consistent CCW winding, Fail-Closed self-intersection/normal-flip checks, and minimum-twist 3D start-point alignment.
   - On Creo 10 `resident_panel`, split each rebuilt even-count section into matching `(top_half, bottom_half)` open B-spline arcs sharing exact `+u` / `-u` endpoints, **and pass two shared 3D `curve_from_points` side rail `guides` through the aligned `+u` and `-u` endpoints** so upper and lower non-parallel oblique quilts share mathematically identical side boundaries and `quilt_merge` joins cleanly with zero gap.
3. **Datum knife surface + full-penetration trim for shoulder keys & ports (基准刀面 + 完全穿透切齐肩键/接口)**:
   - For curved shoulder bumpers/triggers (`L1/R1/L2/R2`), first build an extruded curved knife quilt (`extrude(mode="surface")`) following the outer shell's shoulder/back arc, extrude the key blank **completely through** the knife surface, and slice it flush using `solidify(mode="cut")` (`surface_cut`) so the key top hugs the shell contour instead of looking like a flat rectangular block.
   - Cut top USB-C slots, bottom charging/headset jacks, and speaker micro-holes with **completely through-penetrating** cutting bodies so no thin residual membranes remain.
4. **Oversized solid cutter for `0.5–1.0 mm` embedded lightbar recess (放大实体刀具切出 `0.5–1.0 mm` 嵌入式灯带沉槽)**:
   - Cut the outer shell touchpad bay using a uniformly enlarged touchpad contour (`+0.5–1.0 mm` perimeter channel around the touchpad) tilted to the exact touchpad plane (`12°`), then seat the sloped touchpad flush inside the bay and embed the dual `emissive` ice-blue lightbar strips directly inside the recessed channel — eliminating the "floating flat plate" look.

## 4. True-Silhouette Dual-Tone Parting, Variable Blends & Conformal Sculpting (v0.154.0+ / FEAT-300)

Four additional rules for eliminating the remaining "CAD-assembled" cues on flagship handheld enclosures:

1. **Curved U/V parting loop with signed shadow-gap offset (`parting_helpers.curved_parting_loop_entities`)**:
   - Replace straight vertical dual-tone chin cuts with a symmetric curved parting contour wrapping smoothly around joystick bases (`symmetric_arc_parting_points`). Generate the inner-core complementary relief by offsetting the exact same contour by `-0.50` to `-0.60 mm` so the shadow gap stays uniform around every curve.
2. **Multi-edge independent `variable_radii` blends (V7-M1)**:
   - On symmetric pairs of grip/shoulder intersection edges, `round(variable_radii=[...])` now evaluates ratio-based datum control points **independently on each resolved edge**, enabling smooth palm-to-shoulder radius gradients (e.g., `R=9.5 -> R=7.0 mm`) in a single feature instead of constant-radius fillets.
   - Apply large shoulder return rounds (`R=8.0`) **before** carving control pockets so tangent chains stay unbroken and shading splits disappear in side views.
3. **Envelope-flush shoulder bumpers & hooked triggers**:
   - Lower the `L1/R1` upper knife surface to match the white wing shoulder tangent rather than proud rectangular ears; sweep `L2/R2` back knife surfaces with a flared lower finger lip and `R=1.35 mm` perimeter rolls.
4. **Conformal dished D-pad & 48-gon engraved circle rings**:
   - Carve split D-pad keycaps with `conformal_dish_cut_ops` so all four arrows share a continuous thumb-cupping concave arc; emit small circular icon engravings via `high_density_circle_ring_entities(..., segments=48)` so viewport shading never facets them into low-side polygons, and pair with `C2` semantic-surface bi-color optical finishes (`recolor_part` with `surface_selector`).

## 5. Product-Level Verification Checklist

1. **Single-material solids**: Every part finishes with `saved_file_reloaded_and_verified=true` and `inspection_summary.single_material_solid=true`.
2. **Surface normal seating (A1) & zero-floating clearance matrix (A2)**: Query real shell contact frames via `creo_inspect_surface_quality(queries=...)` to orient tilted button pockets and caps, then run `creo_check_interference(model_id=asm_id, pairs=...)` requiring `interference_count == 0` (`ProFit`) and `clearance_status == "ok"` for every paired control/housing interface.
3. **STEP & focused multi-view optical audit (A3)**: Apply optical materials (`satin` / `piano_black` / `matte` / `emissive` / `translucent`), export `creo_export_model(format="step")` (verify non-empty STEP), and export serial focused `creo_export_model(format="jpeg", response_detail="summary")` views under `display_style="shaded_with_reflection"` (`focus_applied=true`, `view_restored=true`), inspecting every image visually before declaring completion.

## 6. Through-body dual-tone split, inset shoulders and rounded touch surfaces (FEAT-304)

1. Finish the shared exterior and root blends first. Use identical coordinates on all copies.
   Trace the colour boundary beyond both grip tips and close the return outside the material.
   Select a Z range enclosing the entire tilted handle. Apply the first plan from
   `complementary_dual_tone_cut_ops` to both jacket halves and the second to the intact core.
   Parallel lines and concentric arcs each retreat by half the specified gap. Use positive
   radii at exposed turns. Sharp miters give the nominal distance only on straight runs.
2. Assign ports and ribs to the remaining material. Check that the liner connects across the
   bridge after clearing the PCB and battery, and that both jacket halves remain connected.
   The XY offset specifies tool spacing. Verify actual 3D distances and ProFit separately.
3. Supply the shoulder arc control polygon including its return to
   `conformal_bay_and_cap_entities`. Cut both halves with the bay, extrude the inset
   cap and trim with a transverse surface knife. Set more inset on the rear trigger.
4. Use `rounded_polygon_entities` on the same inclined plane for the pad and its enlarged
   seat. Shift the cutter along the plane normal. Use a shallow crown and check clearance
   at both ends of each narrow light guide. Specify coordinates once per vertex, in order.
   Reject self-crossings, reversed edges, collapsed radii and overlapping tangent lengths.
5. Run the resulting stages via `creo_execute_plan` with final reload, then check front
   and rear seam continuity, shoulder projection and a focused touchpad view.

## 7. Crystal Fine-Line Keycaps, Multi-Loop Vector Emblems, Staggered Micro-Holes & Light Blockers (FEAT-306)

Use `creo_mechdog.emblem_helpers` when upgrading consumer-electronics assemblies from silhouette
validation to mid/close-up product realism without introducing hardcoded surface or edge IDs:

1. **Glossy crystal keycaps with fine-line engraved icons**:
   - For pearl-white crystal action keycaps, avoid the dark-tuned `"gloss"` preset
     (`ambient=0.22, diffuse=0.48`, which turns white caps medium gray under Creo studio lighting).
     Use `"satin"` (`ambient=0.40, diffuse=0.75`, e.g., `rgb=[0.94, 0.955, 0.98]`) so caps stay
     luminous pearl-white alongside the enclosure without triggering appearance readback mismatches.
   - Narrow double-loop engraved icon strokes (e.g., `1.12 / 0.86` outer/inner scale for triangles
     and squares, matched arm width for crosses, `segments=48` for rings) via
     `vector_emblem_loops_entities` and `high_density_circle_ring_entities`.
   - Color both the engraving feature (`target={"kind": "feature", "label": "sym_cut"}`) and its
     floor face (`surface_selector`) in cool `matte` gray (`rgb=[0.28, 0.31, 0.36]`) so oblique
     close-ups stay crisp without side-wall glare.
2. **Multi-loop 3D vector emblems (`vector_emblem_loops_entities`)**:
   - Pass disjoint islands and nested holes (e.g., a raised `P` outer + inner hole + split `S`
     wings) as separate 2D closed point loops. The helper enforces non-zero area, `min_edge_mm`,
     optional corner filleting, and cross-loop non-intersection via `validate_solid_profile`.
   - Use `recolor_part` with `target={"kind": "feature", "label": "<emblem_add>"}` for contrasting
     bi-color emblems (`surface_selector` requires exactly one face, whereas `kind="feature"`
     reliably paints multi-island 3D reliefs with zero hardcoded IDs).
3. **Centered staggered micro-hole arrays (`staggered_micro_hole_array_entities`)**:
   - Replace plain rectangular hole grids with centered staggered rows (e.g., `[(5, 2.4), (4, 0.2)]`)
     sized to stay clearly readable in front product renders (`Ø1.1–1.2 mm`). Pairwise spacing is
     checked against `2 * radius_mm + min_web_mm` before any native sketch solve.
4. **Internal matte-black light-blocker baffles (`light_blocker_baffle_ops`)**:
   - When button wells, speaker grilles, joystick bores, or touchpad seams expose green PCB
     reflections inside the enclosure, add a dedicated `0.7–0.8 mm` matte-black baffle plate
     positioned strictly above PCB components (`Z > pot/connector height`) and below the inner
     core/shell clearance envelope. Cut circular boss keep-outs cleanly around coaxial screw
     standoffs, then verify both `ProFit` exact zero interference and paired clearances against
     the PCB, inner core, upper shell, and joystick dust skirts.
