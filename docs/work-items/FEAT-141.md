# FEAT-141：`edge_filter` 同圆弧去重（`merge_same_circle`）与边选择器报错引导统一

分类：**已有修复但待验收** · 优先级：P0 · 目标版本：0.65.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.64.1）四旋翼无人机重建反馈（C1 / U1 / U2 / U7 / U8）：

- **C1**：Creo 会把通孔整圆拆成两段半圆弧；`edge_filter` 仅在 `curve_type="circle"` 时做同圆去重，当使用 `curve_type="arc"` 或省略 `curve_type` 按半径/坐标范围选孔口时，两段半圆弧同时命中并被 `generic_round.cpp` 拒为同圆重复引用。
- **U1**：传入常见直觉键名（如 `edge_types`、`min_length_mm`、`max_length_mm`、`min_radius_mm`、`max_radius_mm`）时仅报 `unknown edge_filter field(s)`，未给出精确改写提示。
- **U2**：在 `round`/`chamfer` 引用槽里直接写 `{"edge_filter": {...}}` 或未包装的 `{"kind": "edge_filter", ...}` 时，缺少直接指向 `{"edge": {"kind": "edge_filter", ...}}` 的纠错提示。
- **U7**：使用 `{"kind": "circular_edge", ...}` 报 `Unsupported model reference kind: circular_edge`，未引导至 `geometry_selector` 或 `edge_filter`。
- **U8**：`edge_filter` 命中数与 `expected_count` 不符时，缺少按曲线类型、长度区间与坐标跨度快速二分的建议摘要。

## 改动范围

1. `src/creo_mechdog/geometry_selectors.py` & `native/geometry_selectors.cpp`：`edge_filter` 新增可选布尔字段 `merge_same_circle`（`None` 时沿用 `curve_type == "circle"` 默认开启；显式 `true` 对任意 `curve_type` 均按圆心+半径容差合并同圆分段弧，确定性保留最小边 ID 并记录 `merged_same_circle` / `dropped_same_circle_ids`；显式 `false` 禁用）。
2. `native/generic_round.cpp`：同圆重复引用报错补充 `merge_same_circle: true` 指引。
3. `src/creo_mechdog/geometry_selectors.py` & `src/creo_mechdog/schema.py`：补齐 U1 字段映射提示、U2 `edge_filter` 包装层提示、U7 `circular_edge` 等常见误写 `kind` 提示。
4. `native/geometry_selectors.cpp`：U8 命中数不符时附加分拆提示（曲线类型分布、长度范围、X/Y/Z 跨度）。

## 验收目标

- 单元测试覆盖 `merge_same_circle` 校验、U1/U2/U7 纠错文案。
- Creo 10 实机：对通孔零件使用 `edge_filter`（不设 `curve_type="circle"`，仅设 `circle_radius_mm` + `merge_same_circle=true`）成功一次性完成孔口倒圆，保存重载通过。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_feedback_20261211_fixes.py`（`Feat141EdgeFilterAndSelectorGuidanceTests` 4/4 通过）。
- Creo 10 实机（`tools/live_tests/test_feedback_20261211_live.py`，模型 `ac93341ca9664f3f978aa0df96dcd649`）：
  - U8 精确不匹配（job `62150e30630b4b03bf501d903b3fa88d`）：返回含 `narrow with` 与 `length_range_mm` 的分拆提示并回滚。
  - C1 `merge_same_circle=true` + `curve_type="arc"` 选中 Ø12.7 通孔顶口（job `fd5e5de145ad4c5ca484cffcfcb67bee`）：自动合并两段半圆弧后一次性完成 R2.0 倒圆（体积 `27279.878 → 27243.219 mm³`，`saved_file_reloaded_and_verified=true`）。
- 剩余范围：Creo 9 / 12.4 实机与 WorkBuddy 黑盒验收。
