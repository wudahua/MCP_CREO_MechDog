# 薄壁外壳：抽壳、圆角与薄壁特征配方（`creo_execute_plan` / `creo_execute_ir`）

适用：矩形/圆角矩形外壳、盒体、需要移除顶面/侧面开口的薄壁件、带过渡圆角的机壳。
核心命令是计划内的 `shell`、`round`、`extrude(thin=...)`，无需独立 `creo_shell` 工具。

## 1. 建模顺序

1. **封闭外实体**：`sketch` + `extrude(mode="add", depth=高度)`。外轮廓用 `rounded_rectangle`（`min`、`max`、`corner_radius`）可直接得到竖直圆角，省去后补选边。
2. **抽壳 `shell`**：
   - `thickness` 为壁厚（正数），向内偏置（`outward=false` 默认）；需要向外加厚时设 `outward=true`。
   - `remove_surfaces` 指定要移除的开口面：主平面用 `{"kind":"plane","axis":"z","offset":顶面Z}`（示例 `z=30`，即移除顶面）；也可从 `creo_inspect_model` 取 `{"kind":"surface","id":N}`。
   - 多实体零件用 `body_id` 指定目标实体（来自 `creo_inspect_model` 的 `bodies[]`）。
   - 抽壳失败先检查 `thickness` 是否小于最小外廓尺寸的一半、开口面是否确实存在。
3. **圆角 `round`**：
   - 圆角/倒角均写 `size`（mm），不要同时写 `radius`/`distance` 别名。
   - 选边优先 `edge_filter`：`on_face`（解析平面或面 id）+ `exclude_tangent_edges=true` + `expected_count`（整数或 `"all"`）。**先传 `dry_run=true`**，读 `precheck`（`non_tangent_edge_count`、`tangent_edge_count`、`estimated_material_delta_mm3`、`half_thickness_warning`）与 `edge_filter_matches[].matched_count` 再正式提交。
   - 看到 `degenerate_full_round` / `half_thickness_warning`（2×R 吃满板壁厚）按相邻面拆成两组分别做，不要硬交一组。
   - 失败诊断 `radius_too_large` 会带 `failed_reference_index` 与 `max_feasible_size_mm`；按上限降半径或拆组。
   - `reference_mode="single_feature"`（默认）一组一个特征，任一边失败整体回滚；`"sequential"` 逐边建特征；`on_reference_failure="skip_failed"` 保留能单独再生的边并回执 `degraded=true`、`per_edge[]`，**必须检查 `degraded`**。
4. **薄壁拉伸替代**：只需局部围板/凸缘时，用开放折线草图 + `extrude(thin=壁厚, thin_side="side_one"|"side_two"|"both")`；`thin` 必须 > 0，且不能与 `draft_angle` / `cut_side="outside"` 混用。

## 2. 标准 `creo_execute_plan` 示例

80×50×30 圆角矩形盒（角半径 8），壁厚 2，移除顶面，外底边做 R1 圆角：

```json
{
  "model_name": "thin_wall_housing",
  "replace_if_exists": true,
  "response_detail": "summary",
  "wait_seconds": 25,
  "operations": [
    {
      "op": "sketch",
      "label": "sk_box",
      "plane": "XY",
      "entities": [
        {
          "type": "rounded_rectangle",
          "name": "outline",
          "min": [0, 0],
          "max": [80, 50],
          "corner_radius": 8
        }
      ]
    },
    {"op": "extrude", "label": "housing", "sketch": "sk_box", "depth": 30, "mode": "add"},
    {
      "op": "shell",
      "label": "hollow",
      "thickness": 2,
      "remove_surfaces": [{"kind": "plane", "axis": "z", "offset": 30}]
    },
    {
      "op": "round",
      "label": "bottom_edges",
      "size": 1.0,
      "references": [
        {
          "edge": {
            "kind": "edge_filter",
            "on_face": {"kind": "plane", "normal": [0, 0, 1], "offset": 0.0},
            "expected_count": "all"
          }
        }
      ]
    }
  ]
}
```

正式提交前把第 4 个 op 的 `"dry_run": true` 单独跑一次（不会改 revision），确认 `matched_count` 与 `precheck` 后再去掉 `dry_run` 提交。

## 3. 验收与常见自愈

- **体积锚点（抽壳）**：示例外形截面积 `A_out = 80·50 − (4−π)·8² ≈ 3945.06 mm²`，外实体 `V_out ≈ 118352 mm³`；抽壳后内腔从 Z=2 到 Z=30（高 28），内截面积 `A_in = 76·46 − (4−π)·6² ≈ 3465.1 mm²`，`V ≈ V_out − A_in·28 ≈ 21329 mm³`。用 `result.volume_mm3` 核对；顶面圆角后再减去圆角去料量。
- **包络与质心**：`bounding_box_mm` 应为 80×50×30（含 `size` 与 `min/max`）；顶面开口后 `center_of_gravity_mm` 应比实心盒略低。
- **拓扑核对**：`creo_inspect_model(detail="compact")` 查看 `counts`、`total_surface_area_mm2`；`detail="full", section="surfaces"` 配合 `surface_filter={"type":"plane","normal":[0,0,1]}` 检查开口面是否确实消失（注意 `normal` 默认有向匹配，需要正反两面时设 `normal_directed=false`）。
- **探点验证空腔**：`creo_probe_points(model_id=..., points=[[40,25,15]], direction=[0,0,1])` 中心点应 `inside_solid=false`，并读 `material_intervals_mm` 验证顶/底壁厚区间。
- **常见失败自愈**：
  - 抽壳报 `unregenerated`/失败：检查 `thickness` 是否超过最小壁面允许值，或开口面选到了非平面；
  - 圆角 `radius_too_large`：读 `max_feasible_size_mm`，降到可行值或按边分组；
  - 圆角后体积反而变大：选中了相切边（G1 边不是棱边），给 `edge_filter` 加 `exclude_tangent_edges: true` 或 `min_dihedral_deg: 5`；
  - 两个贴合薄壁倒圆报 `degenerate_full_round`：按相邻面拆两次 `round` 调用。

## 4. 可拆上下壳、内构螺柱/PCB/电池与爆炸图（FEAT-301）

面向消费电子分壳工程验收，可直接复用 `creo_mechdog.enclosure_helpers`（零硬编码拓扑 ID）：

- **内构螺柱与加强筋**：`screw_boss_ops(prefix, positions_xy, base_z=..., top_z=..., outer_radius_mm=..., pilot_radius_mm=..., gusset_count=...)`；生成前先用 `creo_probe_points` 实测目标 XY 处的壳体内壁 Z 坐标，避免螺柱穿破 A 面或与 PCB 干涉。
- **贴合方向键与异形键孔**：`directional_arrow_key_ops`、`directional_arrow_pocket_entities` 与 `directional_arrow_finish_op` 生成带内凹拇指弧面、浅刻方向三角（`dp_sym_cut`）与 C2 双色材质的尖头五边形方向键及同形偏移孔位。
- **分壳壁厚与拔模 DFM 验收**：
  - 若自由曲面握把尖端令原生 `shell` 报错（最多试 2 次），切回 `inset_mm=壁厚` 的内腔减去法，并用 `creo_probe_points(..., direction=...)` 实测内腔 `inside_solid=false` 与多点壁厚区间；
  - 对上下壳分批（每次 ≤8 面）调用 `creo_inspect_surface_quality(pull_direction=[0,0,1] / [0,0,-1], draft_tolerance_deg=1.0, wall_thickness_mm=2.0)`，诚实汇报覆盖率、负角样点数与最差坐标（曲面握把出现倒扣属真实几何事实，不得宣称量产免侧抽芯）。
- **爆炸装配图**：`exploded_assembly_ops(ops, z_offsets_by_label)` 在不改动源零件与旋转标架的前提下按 Z 层级拉开上下壳、PCB、电池与按键，并在 `recolor_assembly` 之后再装入 C2 双色键帽以保留面级材质。
