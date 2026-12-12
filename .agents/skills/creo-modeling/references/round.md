# 圆角 / 倒角（round、chamfer）

基线 0.69.0。字段名以 `creo_round` schema 为准。

## 标准流程（一次成型）

1. **整组先预演**：`dry_run=true`，不改 revision 和边 ID。读这几个字段：
   - 实际匹配到的边数（`edge_filter` 选边时尤其要核对是否等于预期）
   - `edge_diagnostics`：逐边诊断
   - `degenerate_full_round`：`{edge_distance_mm, edge_id_1, edge_id_2}`
   - `duplicate_circle_pairs`：同一整圆的两半被同时选中
   - `radius_feasibility_warnings`
2. **判断退化**：`edge_distance_mm ≈ 2×R` 表示圆角正好吃满局部宽度（薄板 R = 半板厚最典型）。**这两条边不能放进同一个圆角特征。**
3. **分组**：按相邻面分组（例如板的正面一圈、反面一圈），每组一个 `round` op，`reference_mode="single_feature"`。确实想要“整圆”时才用 `surface_type="full_round"`，且只传一对边。
4. **加量级断言**：`expected_material_delta_mm3: {min, max}`，量级不对就自动回滚，省得事后发现。
5. **落地后核对**：`reference_application.requested_set_count` 与 `applied_set_count` 应一致；`inspection_summary.round_chamfer_inventory` 可数圆角特征。

## 参数语义

| 参数 | 行为 |
|---|---|
| `reference_mode="single_feature"`（默认） | 所有边一个特征；任一边失败则整组回滚 |
| `reference_mode="sequential"` | 每条边一个特征，按顺序建；任一失败仍整体回滚 |
| `on_reference_failure="skip_failed"` | 能单独再生的边保留；回执 `degraded=true`、`skipped_reference_count`、`failed_references`，**0.70.0 起**统一带 `per_edge: [{index, edge_id, status, feature_id?, reason?, error?}]`（`compact` 可见）。与 `single_feature` 合用时会退化为**逐边特征**，特征数会暴涨 |
| `surface_type="full_round"` | 只接受一组边对或三面组；**0.70.0 起**失败时回显 `edge_distance_min_mm`、`shared_surface_ids` 与三面指引（0.69.0 诊断很少） |

- 整圆边：Creo 会拆成两段半圆弧，**每个圆只传一段**。
- `skip_failed` 成功 ≠ 全部落成：**必须看 `degraded` 和 `skipped_reference_count`**，不要从 inspection 里手数棱边。

## edge_filter 注意

- **0.70.0 起**：`edge_filter` 支持 `min_dihedral_deg` / `max_dihedral_deg`（相邻面法向夹角 `[0, 180]`）与 `exclude_coplanar_edges`（单独排除 180° 共面假边），一条过滤即可筛出逻辑锐边；**0.69.0** 无二面角过滤，需用 `adjacent_surface_ids` 自己算法向夹角再手选。
- `curve_type` 没有“整圆”语义，只有 `arc`/`circle`。

## 反例（P02 压力杆，R0.5，板厚 1.0）

| 做法 | 结果 |
|---|---|
| 30 边一个特征 | 失败 |
| 32 边 `sequential` + `skip_failed` | 成功但只落 14 条、生成 17 个特征，需回滚 |
| 28 边、26 边、`full_round` 一对边 | 各失败一次 |
| **按相邻面分两组，各 `single_feature`（9 + 9 边）** | **一次成功**（−6.034 / −6.408 mm³） |

前 4 次失败约 8–9 分钟，诊断里早就有 `degenerate_full_round: edge_distance_mm=1.0 = 2×0.5`。**先预演、看到 2×R 就分组。**
