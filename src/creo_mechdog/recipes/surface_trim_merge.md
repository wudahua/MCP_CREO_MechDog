# Surface Trim, Quilt Merge & Solidify Repair

## 1. Surface Trim (`creo_surface_trim`)
- `target`: one quilt (`{kind: "quilt", id: N}` or `{kind: "quilt_feature", label: "..."}`).
- `tool`: one quilt, one datum plane, or one curve (`{kind: "curve", id: N}`, e.g. a projected curve on the target quilt).
- Specify **exactly one** of `keep_near_point` or `keep_side`:
  - `keep_near_point=[x, y, z]` (mm, preferred for plane/quilt tools): projected onto the target quilt; signed distance to the tool chooses the kept side. Points within `0.001 mm` of the cut line are refused before feature creation. Not supported for curve tools.
  - `keep_side="one" | "two"`: required for curve tools (`kept_side_basis.side_reference="curve_direction"`).

## 2. Quilt Merge (`creo_quilt_merge`) & Solidify (`creo_solidify`)
- Merge intersecting or boundary-touching quilts into one closed quilt before `creo_solidify(mode="add")`.
- Use `creo_solidify(mode="cut")` with a datum plane or quilt to trim a solid body.
- Use `creo_thicken` when a single open quilt should become a constant-thickness wall (`side="positive" | "negative" | "symmetric"`).

## 3. Stale Solidify Body Repair (`creo_redefine_solidify_body`)
- Use when an existing solidify/patch feature self-locks with stale `PRO_E_BODY_SELECT` (`PRO_REF_INVALID`) and fails regeneration.
- Pass `feature` (id or name from `creo_inspect_model`) and `body_strategy`:
  - `"existing"` (default): rebind to the active solid body.
  - `"body_id"`: rebind to explicit `body_id`.
  - `"new"`: switch `PRO_E_BODY_USE` to `NEW` to materialize a fresh body.
- Any failure rolls back to the saved checkpoint without leaving the model dirty.
