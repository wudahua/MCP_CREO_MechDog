# FEAT-148：草图提交回执瘦身与圆弧 >180° / 自交顶层 `warnings[]` 告警

分类：**已有修复但待验收** · 优先级：P2 · 目标版本：0.66.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.65.0）越野车车轮轮胎 v1.8 重建反馈（U1、U2）：

- **U1**：`creo_create_sketch` 提交 18–35 实体草图时，提交回执默认完整回显 `operations[0].entities` 与全部嵌套诊断块（且 `snap_endpoint_receipt` 内部又重复 `arc_endpoint_normalization`），单次提交回执达 12–26 KB，占用大量上下文。
- **U2**：草图圆弧方向写反导致扫角 `sweep_deg > 180°`（如 335.4°）或闭合链自交时，提交回执不发顶层告警，仅埋在 `arc_direction_resolved` 中，错误延迟到下游特征阶段才暴露。

## 改动范围

1. `src/creo_mechdog/endpoint_welding.py`：消除 `snap_endpoint_receipt` 对 `arc_endpoint_normalization` 的重复嵌套。
2. `src/creo_mechdog/server_parts/tools_sketch_solid.py` & `src/creo_mechdog/submission_receipts.py`：`creo_create_sketch` 新增 `response_detail: Literal["compact", "full"] = "compact"`（默认返回精简排队回执 + `operations_summary` + 顶层 `warnings`，完整 `operations` 与诊断块保留在 `job.json`，可通过 `creo_get_job(sections=["operations"])` 或 `response_detail="full"` 按需拉取）。
3. `src/creo_mechdog/schema.py` & `src/creo_mechdog/generic_bridge.py`：草图提交前检测 `sweep_deg > 180°` 圆弧（`ARC_MAJOR_SWEEP`）与多段轮廓自交（`SKETCH_SELF_INTERSECTION`），汇聚到顶层 `warnings[]` 并在 `compact` 回执与 `creo_get_job` 结果中透出。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_feat146_149_wheel_v18_fixes.py`（`creo_create_sketch` 默认 `response_detail="compact"`、35 实体草图 compact 回执 < 2 KB、335° 大弧 `ARC_MAJOR_SWEEP` 与领结自交 `SKETCH_SELF_INTERSECTION` 顶层告警全部通过）。
- Creo 10 实机（`tools/live_tests/test_feat146_149_live.py`）：
  - Case 1 轮辋 35 实体草图 `compact` 提交回执仅 **1,817 B**（原 `full` 约 25.9 KB，压缩 >93%）。
  - Case 4a 335° 大弧草图（job `03b8cab3e95344e6a9383a62f6c7cf9d`）提交回执顶层 `warnings` 明确包含 `ARC_MAJOR_SWEEP` 且不拦截合法大弧，重载 true。
- WorkBuddy 黑盒验收（2026-12-11，Creo 10.0.0.0，125 工具）：场景 1 默认 `response_detail="compact"` 省略完整 `entities` 数组仅回报 `operations_summary`（`entity_count=36`）；场景 4 335° 大弧（job `9e44f620…`）提交回执顶层 `warnings[]` 精确报出 `ARC_MAJOR_SWEEP`（`sweep_deg=334.999998`）并正常创建，重载 true。
- 剩余范围：Creo 9 / 12.4 实机验收。
