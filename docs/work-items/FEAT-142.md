# FEAT-142：`round`/`chamfer` 只读预演模式（`dry_run`）与回滚后陈旧几何 ID 诊断

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.65.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.64.1）四旋翼无人机重建反馈（C2 / U3）：

- **C2**：`round`/`chamfer` 缺少只读预演模式（preview-then-commit），选错边或半径不合理只能提交后触发整单回滚。
- **U3**：失败回滚后旧边/面 ID 失效，用旧 ID 重试仅返回裸 `ProModelitemInit failed with code -23`，既不说明是哪个 ID/类型，也不提示回滚可能导致 ID 重排。

## 改动范围

1. `src/creo_mechdog/schemas/solid.py`、`src/creo_mechdog/server_parts/tools_sketch_solid.py`、`src/creo_mechdog/generic_bridge.py`：为 `RoundOp` / `ChamferOp` / `creo_round` / `creo_chamfer` 新增 `dry_run: bool = False`；计划内全部操作均为只读（含 `round`/`chamfer` `dry_run=true`）时按只读路径准入，不递增 revision、不落盘修改、不破坏现有边 ID。
2. `native/generic_round.cpp`：`dry_run=true` 时完成全部引用解析（`edge_filter` / `geometry_selector` / `semantic_ref` / 显式 ID），输出 `resolved_references`、`edge_diagnostics`、`duplicate_circle_pairs`、`degenerate_full_round` 与 `radius_feasibility_warnings`，不创建特征。
3. `native/geometry.cpp`：`selection(id, type)` 在 `ProModelitemInit` 失败时附带类型名、ID 与回滚重排提示及替代选择器建议。

## 验收目标

- 单元测试覆盖 `RoundOp`/`ChamferOp` `dry_run` 校验与只读准入判定。
- Creo 10 实机：`round(dry_run=true)` 返回解析出的边 ID 与诊断信息，模型 revision 与几何零变化；随后使用不存在的边 ID 触发 `ProModelitemInit -23` 并返回带 ID 与重排提示的报错。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_feedback_20261211_fixes.py`（`Feat142RoundChamferDryRunTests` 2/2 通过）。
- Creo 10 实机（`tools/live_tests/test_feedback_20261211_live.py`，模型 `ac93341ca9664f3f978aa0df96dcd649`）：
  - `dry_run=true` + `merge_same_circle=false`（job `6dde6d11f5c34bb4ad727da5cf808460`）：只读执行，revision 不变，检出 `resolved_count=2` 与 1 组 `duplicate_circle_pairs`。
  - `dry_run=true` + `merge_same_circle=true` + R25.0（job `107c9b21f8bd4524890461d24bdcb9fd`）：只读执行，revision 不变，`resolved_count=1` 且 `radius_feasibility_warnings` 预警 `radius_exceeds_adjacent_surface_width`。
  - U3 陈旧边 ID `999999`（job `e7758443069c49799f7eeb48071396d8`）：返回 `ProModelitemInit failed with code -23 for edge id=999999` 并附回滚重排与替代选择器提示。
- 剩余范围：Creo 9 / 12.4 实机与 WorkBuddy 黑盒验收。
