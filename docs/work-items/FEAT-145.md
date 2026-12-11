# FEAT-145：`axis_pattern` 轴/实例/体积符号诊断、`shell` 几何选面、`surfaces` 过滤与 compact 回执增强

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.65.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.64.0）越野车车轮轮胎建模实测反馈（#6、#7、#8、#9、#10、#12）：

- **#6 / #7（P1）**：`creo_axis_pattern` 缺少实际旋转轴回读、实例数/角度表回执，且 leader 含切除特征却出现正体积变化时无告警。
- **#8（P1）**：`creo_shell.remove_surfaces` 仅支持显式面 ID，无法按几何选择器自动匹配 Creo 拆成的两个半圆柱面。
- **#9 / #10（P2）**：`creo_inspect_model(section='surfaces')` 缺少按类型/半径/轴向过滤能力；`compact` 视图中 `native_outline_mm` 与 `bounding_box_mm` 主次不够醒目。
- **#12（P2）**：`creo_execute_plan(response_detail='compact')` 不回显各操作规范化摘要。

## 改动范围

1. `native/placement.cpp` & `native/generic_dispatch.cpp`：`generic_axis_pattern()` 回读选中旋转轴的 `axis_id`、`axis_origin_mm`、`axis_direction`，输出 `instance_count`、`angles_deg`、`leader_has_cut`（含本地特征组内 `ProGroupFeatureVisit` 扫描），并在 `leader_has_cut=true` 且 `volume_delta_mm3 > 1e-6` 时发出 `unexpected_volume_sign` 告警。
2. `native/generic_round.cpp`、`src/creo_mechdog/schema.py`、`src/creo_mechdog/server_parts/tools_sketch_solid.py`：`shell.remove_surfaces` 支持 `{kind:'cylinder', radius_mm, axis, ...}` 与 `{kind:'surface_filter', ...}` 几何选择器，自动展开命中目标实体上的全部匹配面（含两半圆柱）并在回执回报 `resolved_remove_surface_ids`。
3. `src/creo_mechdog/model_queries.py`、`src/creo_mechdog/generic_bridge.py`、`src/creo_mechdog/server_parts/tools_inspection.py`：`creo_inspect_model` 新增 `surface_filter` 参数（支持 `type`/`radius_mm`/`axis`/`normal`/`body_id` 及容差）；`compact` 摘要新增 `primary_envelope_key="native_outline_mm"` 与 `envelope_basis_note`。
4. `src/creo_mechdog/submission_receipts.py`：`project_receipt(..., detail="compact")` 新增轻量 `operations_summary`。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_wheel_feedback_20261211.py`（`shell` 几何选择器校验、`surface_filter`、`primary_envelope_key`、`operations_summary` 全部通过）。
- Creo 10 实机：
  - 4×90° 孔圆周阵列：`instance_count=4`、`angles_deg=[0,90,180,270]`、`axis_direction=[0,0,-1]`、`leader_has_cut=true`、`volume_delta_mm3=-2356.1945 mm³`，重载 true。
  - 环形件 `surface_filter={type:'cylinder', radius_mm:20, axis:[0,0,1]}` 精确命中两半圆柱 `[68, 70]`；`shell(thickness=2.0, remove_surfaces=[{kind:'cylinder', radius_mm:20, axis:[0,0,1]}])`（job `71420b6081e54f39b5436577f605155f`）自动展开 `resolved_remove_surface_ids=[68, 70]`，体积 `113097.34 → 27821.94 mm³`，重载 true；`compact` 摘要返回 `primary_envelope_key="native_outline_mm"`。
- WorkBuddy 黑盒验收（2026-12-11，Creo 10.0.0.0，124 工具）：场景 3 阵列 `compact` 回执（job `958adc0…`，`instance_count=4`/`angles_deg=[0,90,180,270]`/`axis_direction=[0,0,-1]`/`leader_has_cut=true`）、场景 4 `surface_filter` 命中 `[68, 70]` + `creo_shell` 自动展开 `resolved_remove_surface_ids=[68, 70]`（job `dad08b9…`，体积 `113097.34→27821.94 mm³`，重载 true）与 `compact` `primary_envelope_key`/`operations_summary` 全部通过。
- 剩余范围：Creo 9 / 12.4 实机验收。
