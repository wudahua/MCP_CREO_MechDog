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

## 4. Surface Extend, Body/Quilt Delete & Drafted Surface Extrude (`v0.122.0`)
- **`surface_extend`** (`PRO_FEAT_EXTEND=989`): extend one-sided quilt boundary edges via `quilt` + `edge_near=[x,y,z]` (or `all_boundary_edges=true`, or explicit `reference`/`edges`), positive `distance` (mm), and Creo 10 verified `extend_type`: `"same"` (2, default circular/curvature continuation) or `"tangent"` (3, linear tangent).
- **`delete_body`** (`PRO_FEAT_REMOVEBODY=1307`): remove one or more active solid bodies via `body_label`, `body_id`, or `bodies[]`.
- **`delete_quilt`** (`PRO_FEAT_RM_SURF=1243`): strip all surfaces of a target quilt via `reference` (`PRO_SURFCOLL_QUILT_SRFS`). Note Creo keeps a 0-face empty quilt slot in `ProSolidQuiltVisit`; verify `target_quilt_removed=true` and `after_non_empty_quilt_count`.
- **Same-plan chaining (`BUG-115` resolved in `v0.122.0`)**: `surface_fill -> surface_trim -> surface_trim -> thicken` now runs reliably in ONE `creo_execute_plan` (or `creo_execute_ir` via cascaded `trim_surface`).
- **`extrude(mode="surface")`**: now allows `draft_angle` (degrees) and `depth2_type="blind"|"to_surface"` (as well as `start_offset` and `depth_type="to_surface"`).

## 5. Pre-Thicken / Pre-Shell Quality Gate, Save-Reload & `v0.138.0` Boundaries
- **Check topological closure first**: verify `creo_measure_surface_group` (`boundary_closed`, `open_edge_records`) before `solidify(mode="add")`; do not rely on `closure` alone.
- **Run `creo_inspect_surface_quality` before `thicken` or `shell` (`v0.135.0`, read-only, `revision` unchanged)**:
  - Pass `edges=[edge_a, edge_b]` to inspect online G1 + `seam.sampled_g2` (`max_abs_curvature_diff_per_mm`, `worst_station.point_mm`).
  - Pass `faces=[{"kind":"surface","id":N}, ...]`, `wall_thickness_mm=...`, and `pull_direction=[0,0,1]` to inspect trimmed-domain K/H (`gaussian_k_per_mm2`, `mean_h_per_mm`), `local_min_concave_radius_mm` / `local_thicken_risk_level` (`<= 0.8*t` `hard_fail`, `< t` `warning`, else `pass`), and `draft.negative_samples`.
  - `local_thicken_risk_level` is a **local curvature screen only**; actual `thicken`/`shell` success and global self-intersection must still be verified on the resulting solid.
- **Save and reload before long chains**: after stabilizing primary quilts or completing a major `mirror -> quilt_merge`, commit with `verify_mode="final_reload"` (`saved_file_reloaded_and_verified=true`).
- **New `v0.138.0` promoted capabilities**:
  - `surface_round` / `creo_surface_round`: now supports `round_type="chordal"` (`chordal_length_mm`) and `round_type="conic"` (`conic_rho ∈ [0.05, 0.95]`). G2 (`round_type="g2"` / `g2=true` / `curvature_continuous=true`) remains Fail-Closed (`SURFACE_ROUND_G2_UNVERIFIED`).
  - Cross-job persistent quilt aliases (`as_quilt`, Task 4.1): surface-producing ops accept optional `as_quilt="<alias>"` and downstream ops accept `{"kind": "quilt_alias", "alias": "<alias>"}`; `surface_trim`/`quilt_merge`/`mirror`/`delete_quilt` deterministically update or invalidate aliases (`QUILT_ALIAS_INVALIDATED`).
  - Semantic edge-chain selectors (Task 4.2): `open_loop_nearest`, `shared_interface_edges`, `facing_direction_edges`, `bbox_slice_edges` resolve against verified `inspection` snapshots before execution and record audit receipts in `semantic_edge_selector_resolutions`. Note Creo 10 boundary: pure-quilt models (no solid body) have empty `inspection["edges"]`; open quilt boundary edges must be obtained via `creo_measure_surface_group` (`open_edge_records`).
- **Current Fail-Closed boundaries (`v0.138.0`)**:
  - `creo_surface_offset` produces an offset **solid wall**, NOT an independent quilt; standalone `quilt_offset` (Task 3.2), non-planar N-sided Fill (Task 3.1), and `surface_round` G2 (Task 3.3) remain Fail-Closed.

## 1.5 Thicken 与 surface_trim 易错点（0.106.0）
- `thicken` 引用曲面的字段名是 **`reference`**（如 `"reference": {"kind":"quilt_feature","label":"..."}`），不是 `quilt`；`side="symmetric"` 的 `thickness` 是**总壁厚**（每侧一半）；`new_body=true` 在 0.106.0 起真实新建独立体（仅限 `mode="add"`，回执看 `new_body_verified`）。注意区分：**IR `thicken` 节点**在 `side="both"` 时的 `thickness`（米）是**单侧半厚 T**，总壁厚 `2T`，C1 编译器会自动乘 2 转成原生 `symmetric` 的总壁厚 mm；手工写原生 `thicken` 时则直接写总壁厚 mm（例如镜框 IR `0.0022` m `side="both"` → 原生 `thickness=4.4` mm，镜片 IR `0.001` m `side="both"` → 原生 `thickness=2.0` mm），不要盲抄 `README_REBUILD.md` 里把单侧值误称为“总壁厚”的文字。
- 镜像裁剪后的独立加厚体：不要对 `surface_trim` 标签用 `mirror(references=[{"kind":"feature"/"quilt_feature","label":...}])`（`BUG-374` 预检拒绝），也不要传 `kind="body"`。C1 `mirror_body` 已自动为独立对称 `thicken` 生成“镜像上游源曲面特征 + 镜像草图重裁 + 对称加厚”；手工原生路线在**跨阶段**按 `mirror(references=[{"kind":"feature","label":"<上游未裁剪源曲面>"}], keep_original=True)` → `surface_trim(镜像片, 镜像工具, 镜像 keep_near_point)` → `thicken(new_body=True)` 执行（同计划 `kind="feature"` 会被 Python 实体回放适配拦截；`kind="quilt_feature"` 在 Creo 10 走 `PRO_FEAT_SRF_MDL` 镜像曲面片实机报 `ProError -1`）。C1 的 `mirror_body` 自动回放不依赖 ProMirror 面组镜像，而是镜像源曲面草图/截面并用原生 `sweep`/`surface_fill` 重建镜像片后重裁加厚。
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
