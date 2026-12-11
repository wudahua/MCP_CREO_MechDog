# FEAT-153：端点选择器空匹配返回 nearest_candidates 与圆角/倒角体积量级断言

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.67.0

来源与关联：2026-12-11 娃娃机 16 零件 + 49 实例装配反馈（§二 布尔合并后端点选择器静默失效/静默错配）。

## 改动内容

- `native/geometry_selectors.cpp`：`geometry_selector(target="edge", endpoints_mm=...)` 匹配 0 条边时，按两端点对称距离排序输出 top 3 `nearest_candidates`（含 `edge_id`/`id`、`endpoints_mm`、`length_mm`、`curve_type`、`endpoint_distance_mm`）并写入错误消息。
- `src/creo_mechdog/schemas/solid.py`、`src/creo_mechdog/server_parts/tools_sketch_solid.py`、`native/generic_dispatch.cpp`：`RoundOp`/`ChamferOp` 与 `creo_round` 新增 `expected_material_delta_mm3: {"min": float, "max": float}` 量级断言，实测体积改变量越界时触发报错并原子回滚。

## 验证与未测范围

- 离线：`tests/unit/test_feat152_153_hole_selector.py` 通过。
- Creo 10.0.0.0 实机（2026-12-11，release 42）：
  - 失配端点选择器（job `31b8f9de…`）返回 `nearest edge(s): ...` 候选边提示；
  - `expected_material_delta_mm3` 越界（job `a4dfffbe…`）触发原子回滚 `rollback_succeeded=true`，区间匹配（job `f94da511…`）一次通过、`revision=2`、`saved_file_reloaded_and_verified=true`。
- 未测范围：Creo 9 / Creo 12.4 实机与 WorkBuddy 黑盒验收。
