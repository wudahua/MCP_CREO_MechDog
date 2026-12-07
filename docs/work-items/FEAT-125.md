# FEAT-125 钣金原生折弯位置、异形附着壁与批量几何选边

分类：**已有修复但待验收**（0.61.0）。P1。来源：2026-12-06 Creo 10.0.0.0 / 0.59.0 监视器支架 20 零件 + 46 实例装配实建反馈（MCP-1、MCP-4、MCP-6、MCP-10、MCP-11、MCP-12）。

## 实机验收记录（2026-12-06，Creo 10.0.0.0 / release 42）

驱动 `tools/live_tests/test_bug246_feat125_live.py`，4/4 全部通过且 `saved_file_reloaded_and_verified=true`：
1. **`sheetmetal_flange(bend_position="bend_outside")`**：41×151×2 mm 原始毛坯（未放宽）在 `X=-20.5` 棱上折 90° R1.905 `height=6.0`，实测 `X min = -24.405001 mm`（精确到达 `-24.405`）、`bend_allowance_mm = 4.563163 mm`（模型 `ca1045182825458cb183b30f5156295b`）。
2. **`sheetmetal_bend(dry_run=True)`**：100×40×2 mm 平板在 `X=50` 折 90° R1 探测，回执输出 `bend_effect.fold_direction_world=[0, 0, -1]`、`grown_axes=["-z"]`、`shrunk_axes=["+x"]`、`bend_allowance_mm=3.141593 mm`，探测后自动删除临时特征，保存重载后平板包围盒保持 `[0..100, 0..40, -2..0]` 未受污染（模型 `e5ef88ddaef440208b968fdda4603c44`）。
3. **`sheetmetal_attached_wall(profile=...)`**：梯形闭合多边形 `[[60,5],[80,10],[80,30],[60,35]]` 厚 2 mm 成形态补料，实测 `form="polygon"`、`volume_status="verified"`、增重 `1000.000 mm³`（理论 1000.0 mm³）（模型 `216fc6a093404c9daf44af900c9e0832`）。
4. **`round` + `edge_filter`**：60×60×10 mm 带 Ø20 通孔板使用 `{kind:"edge_filter", curve_type:"circle", circle_radius_mm:10.0, z_range_mm:[9,11], expected_count:1}` 一次选中顶面孔口圆边（`matched_edge_ids=[64]`）并完成 R1 整圆倒圆角，体积由 32858.41 mm³ 降至 32844.622 mm³（模型 `0a206ae8215e49d7ba33918c0421ff5a`）。

未测范围：Creo 9 / Creo 12.4 实机与 WorkBuddy 黑盒验收待补。

## 范围与实现设计

1. **MCP-1 / MCP-6（`sheetmetal_flange` 原生 `bend_position` 与法兰回执/文档）**：
   - 依据 `ProSmtFlangeWall.h` 的 `ProBendPosition`（`PRO_E_SMT_WALL_HEIGHT_TYPE`），为 `sheetmetal_flange` 增加 `bend_position`: `profile_on_edge`（默认，向后兼容 `PRO_BEND_POSITION_PROF_ON_EDGE`）、`bend_outside`（`PRO_BEND_POSITION_BEND_OUTSIDE`）、`offset_bend_apex`、`offset_bend_start` 及可选 `bend_position_offset_mm`；
   - 法兰回执补充 `bend_position`、`flange_depth_semantics="total_depth_from_outer_face"`、`attachment_edge_endpoints_mm`、`envelope`（`before`/`after`/`growth_mm`）与 `bend_allowance_mm` / `bend_deduction_mm` / `k_factor`；
   - 同步更新工具文档与能力页，写明 `height` 总深口径与 `bend_outside` 用法。
2. **MCP-10 / MCP-11（`sheetmetal_bend` 折弯效果与折弯余量回执）**：
   - `sheetmetal_bend` 回执补充 `bend_effect`（`fold_direction_world`、`grown_axes`、`shrunk_axes`、`before_bbox_mm`、`after_bbox_mm`）及 `bend_allowance_mm`、`bend_deduction_mm`、`k_factor`、`setback_mm`；
   - 支持 `dry_run: bool = False`：在原生侧创建并量测 `bend_effect` 后立即删除该临时特征并还原模型状态，避免 4 种 `fixed_side`/`direction` 组合试错污染模型。
3. **MCP-12（`sheetmetal_attached_wall` 多边形 `profile` 支持）**：
   - `SheetmetalAttachedWallOp` 与 `native/planar_wall.cpp` 复用 `sheetmetal_planar_wall` 的闭合多边形 `profile` 逻辑，支持成形态在选定钣金体上直接补建异形壁板（保持 `length`/`width` 矩形向后兼容）。
4. **MCP-4（`round`/`chamfer` 批量几何选边 `edge_filter`）**：
   - `RoundOp.edges` / `ChamferOp.edges` 新增 `{kind: "edge_filter", ...}`，支持按 `curve_type`（`arc`/`circle`/`line`/`any`）、`circle_radius_mm` / `radius_range_mm`、`length_range_mm`、`x_range_mm`/`y_range_mm`/`z_range_mm`、`on_face`、`adjacent_surface_ids`、`expected_count` 一次批量展开全部匹配边，并在回执记录 `matched_edge_ids`。

## 验收方式

- 单元测试覆盖全部 schema 校验与回归用例；
- 编译 `creo_worker.exe` 后在 Creo 10 实机验证：
  1. `sheetmetal_flange(bend_position="bend_outside")` 在 41×151×2 毛坯上原生折出 X=±24.405 侧唇边并保存重载；
  2. `sheetmetal_bend(dry_run=True)` 零副作用输出 `bend_effect` 与 `bend_allowance_mm`；
  3. `sheetmetal_attached_wall(profile=...)` 异形多边形补料并保存重载；
  4. `round` 使用 `edge_filter(curve_type="arc", ...)` 批量选中圆弧边倒圆角并保存重载。
- `python tools/dev_check.py` 全量通过。

## WorkBuddy 黑盒提示词（可直接粘贴）

```text
请只通过已连接的 MCP_CREO_MechDog 工具做黑盒验收，不读源码、不运行本地脚本；每一步把工具的原始 JSON 回执贴回，不要概括。参数不确定时先调用 creo_capabilities 查该工具必填项。

1. 新建钣金件（41×151×2 mm，按 creo_new_sheetmetal 的回执指引选模板与首壁），用 sheetmetal_flange 在任一侧边以 bend_position="bend_outside" 建法兰。回传 bend_position、flange_depth_semantics、bend_allowance_mm、envelope 与保存重载结果。
2. 对同一法兰执行 sheetmetal_bend(dry_run=true)。回传 bend_effect、bend_allowance_mm，并对比 dry-run 前后模型特征数与体积是否不变。
3. 用 sheetmetal_attached_wall 以闭合多边形 profile 在钣金体上补建异形壁板。回传回执与保存重载结果。
4. 对含圆弧边的模型执行 round，使用 edge_filter（curve_type="arc"）批量选边。回传命中边数、圆角体积变化与保存重载结果。

若某一步被拒绝，直接贴回原始错误与当前工具参数，不要连续改写超过一次。
```
