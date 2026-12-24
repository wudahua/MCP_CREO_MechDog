# Surface Trim, Quilt Merge & Solidify Repair

## 1. Surface Trim (`creo_surface_trim`)
- `target`: one quilt (`{kind: "quilt", id: N}` or `{kind: "quilt_feature", label: "..."}`).
- `tool`: one quilt, one datum plane, one curve (`{kind: "curve", id: N}`, e.g. a projected curve on the target quilt), or a sketch (`{kind: "sketch", label: "..."}` in 0.106.0+, auto-expanded into a curtain extrude).
- Specify **exactly one** of `keep_near_point` or `keep_side`:
  - `keep_near_point=[x, y, z]` (mm, preferred for plane/quilt tools): projected onto the target quilt; signed distance to the tool chooses the kept side. Points within `0.001 mm` of the cut line are refused before feature creation. Not supported for curve tools.
  - `keep_side="one" | "two"`: required for curve tools (`kept_side_basis.side_reference="curve_direction"`).

## 2. Quilt Merge (`creo_quilt_merge`) & Solidify (`creo_solidify`)
- Merge intersecting or boundary-touching quilts into one closed quilt before `creo_solidify(mode="add")`.
- Use `creo_solidify(mode="cut")` with a datum plane or quilt to trim a solid body.
- Use `thicken` (field `reference`) when a single open quilt should become a constant-thickness wall (`side="positive" | "negative" | "symmetric"`, where `symmetric` `thickness` is total wall thickness; `new_body=true` verified in 0.106.0).

## 3. Stale Solidify Body Repair (`creo_redefine_solidify_body`)
- Use when an existing solidify/patch feature self-locks with stale `PRO_E_BODY_SELECT` (`PRO_REF_INVALID`) and fails regeneration.
- Pass `feature` (id or name from `creo_inspect_model`) and `body_strategy`:
  - `"existing"` (default): rebind to the active solid body.
  - `"body_id"`: rebind to explicit `body_id`.
  - `"new"`: switch `PRO_E_BODY_USE` to `NEW` to materialize a fresh body.
- Any failure rolls back to the saved checkpoint without leaving the model dirty.

## 1.5 Thicken 与 surface_trim 易错点（0.106.0）
- `thicken` 引用曲面的字段名是 **`reference`**（如 `"reference": {"kind":"quilt_feature","label":"..."}`），不是 `quilt`；`side="symmetric"` 的 `thickness` 是**总壁厚**（每侧一半）；`new_body=true` 在 0.106.0 起真实新建独立体（仅限 `mode="add"`，回执看 `new_body_verified`）。
- `surface_trim.tool` 支持 `{"kind":"sketch","label":"..."}`（0.106.0 起自动展开为 `<trim_label>_curtain` 曲面拉伸帘面，仅配 `keep_near_point`，可选 `depth`/`direction`），也可传 `quilt`/`quilt_feature` 或 `datum_plane`/`curve` 引用。
- `solidify` 引用曲面的字段名同样是 **`reference`**，保留侧参数名为 **`side`**（不是 `flip`）。
- `redefine_solidify_body` 不适用于 `thicken`（会报 `FEAT070_THICKEN_NOT_REDEFINABLE`，提示改用 `thicken(new_body=true)` 重建）。

## Extended IR & Semantic Ref Example

> Lazy-loaded recipe for trimming quilts, merging intersecting/touching quilts,
> and solidifying closed volumes or cutting existing solids.
> Query live capability limits via `creo_capabilities(category='surface')`.

## 1. Key Modeling Rules
- **Trim (`surface_trim`)**: specify `target` (`{kind: "quilt_feature", label: "..."}`), `tool` (quilt, datum plane, curve, or `{kind: "sketch", label: "..."}` expanded into a curtain surface in 0.106.0), and **exactly one** of `keep_near_point=[x, y, z]` (preferred for plane/quilt/sketch tools) or `keep_side="one"|"two"` (required for curve tools).
- **Merge (`quilt_merge`)**: join intersecting or boundary-touching quilts sequentially into one closed quilt before `solidify(mode="add")`.
- **Solidify (`solidify`)**:
  - `mode="add"`: turns a closed quilt into solid volume.
  - `mode="cut"`: trims an existing solid body with an open quilt or datum plane.
- **Thicken (`thicken`)**: converts a single open quilt (referenced via **`reference`**) into a constant-thickness wall (`side="positive"|"negative"|"symmetric"`; for `symmetric`, `thickness` is the **total** wall thickness). `new_body=true` (0.106.0 verified) places the wall into a newly created body.

## 2. Standard `creo_execute_plan` Example (Native Operations)
> Note: `creo-ir/1.0` is deprecated; use native `creo_execute_plan` operations directly (or `0.8.0-mechdog-draft` / `crosscad-ir/1.1` on `creo_execute_ir` for cross-CAD Feature Graph IR).

```json
[
  {
    "op": "sketch",
    "label": "base_sk",
    "plane": "XY",
    "entities": [
      {"type": "rectangle", "name": "r0", "min": [-30.0, -20.0], "max": [30.0, 20.0]}
    ]
  },
  {
    "op": "extrude",
    "label": "base",
    "sketch": "base_sk",
    "mode": "add",
    "depth": 20.0
  },
  {
    "op": "sketch",
    "label": "cut_sk",
    "plane": "XZ",
    "offset": 0.0,
    "entities": [
      {"type": "arc", "name": "a0", "center": [0, 35], "radius": 25, "start_angle": 210, "end_angle": 330}
    ]
  },
  {
    "op": "extrude",
    "label": "cut_quilt",
    "sketch": "cut_sk",
    "mode": "surface",
    "direction": "symmetric",
    "depth": 50.0
  },
  {
    "op": "solidify",
    "label": "trim_top",
    "reference": {"kind": "quilt_feature", "label": "cut_quilt"},
    "mode": "cut",
    "side": "positive"
  }
]
```

### 2.1 Legacy `creo-ir/1.0` Reference (Deprecated, Compatibility Only)
```json
{
  "schema_version": "creo-ir/1.0",
  "units": "mm",
  "model_name": "quilt_solidify_demo",
  "nodes": [
    {"id": "base", "type": "box", "width": 60.0, "depth": 40.0, "height": 20.0},
    {
      "id": "cut_sk",
      "type": "sketch",
      "plane": "XZ",
      "offset": 0.0,
      "entities": [
        {"type": "arc", "name": "a0", "center": [0, 35], "radius": 25, "start_angle": 210, "end_angle": 330}
      ]
    },
    {"id": "cut_quilt", "type": "extrude", "sketch": "cut_sk", "mode": "surface", "direction": "symmetric", "depth": 50.0},
    {"id": "trim_top", "type": "solidify", "reference": {"kind": "quilt_feature", "label": "cut_quilt"}, "mode": "cut", "side": "positive"}
  ]
}
```

## 3. Topological Selector (`semantic_ref`) Pattern
Select the trimmed top face or boundary edges robustly after `solidify`:
```json
{
  "edge": {
    "kind": "semantic_ref",
    "target": "edge",
    "bbox_mm": {"min": [-31.0, 19.0, 9.0], "max": [31.0, 21.0, 21.0]}
  }
}
```
