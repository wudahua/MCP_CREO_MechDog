# FEAT-149：`creo_delete_feature` 支持 `purge_label` 复用标签与特征树节点数去阵列展开计数

分类：**已有修复但待验收** · 优先级：P3 · 目标版本：0.66.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.65.0）越野车车轮轮胎 v1.8 重建反馈（U3、U4）：

- **U3**：删除特征后其 label 成为墓碑（tombstone），重用同名草图/特征时报错未明确标注 `label_blocked_reason="tombstone_of_feature_<id>"`，且无显式释放同名标签的路径。
- **U4**：`creo_inspect_model` 的 `counts.features` 将阵列展开后的全部实例算作独立节点（如 28 实例阵列展开使特征数从 15 暴涨到 45），无法直接与跨软件特征树节点数口径对照。

## 改动范围

1. **U3 墓碑原因与 `purge_label`**（`src/creo_mechdog/feature_state.py`、`src/creo_mechdog/schemas/feature.py`、`src/creo_mechdog/server_parts/tools_feature.py`、`native/feature_state.cpp`）：
   - 墓碑冲突报错显式包含 `label_blocked_reason='tombstone_of_feature_<id>'`；
   - `FeatureStateOp`（`action="delete"`）与 `creo_delete_feature` 新增可选 `purge_label: bool = False`（默认 `false` 保持既有墓碑保护；设为 `true` 时在成功删除后清除被删目标的墓碑记录，允许后续同模型重建复用该标签，并在回执中记录 `purged_labels`）。
2. **U4 特征树节点数拆分**（`src/creo_mechdog/model_queries.py`、`src/creo_mechdog/compact_sections.py`）：
   - `inspection_summary` 的 `counts` 在保留 `features` 原口径的同时，新增 `pattern_instances`（`pattern_status == 2` 或 `grppattern_status == 2` 的展开实例数）与 `native_feature_nodes`（`features - pattern_instances`，不含阵列展开实例的特征树节点数）。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_feat146_149_wheel_v18_fixes.py`（墓碑报错携带 `label_blocked_reason='tombstone_of_feature_44'`、`purge_label=true` 仅允许配合 `action='delete'`、`counts.pattern_instances` 与 `counts.native_feature_nodes` 拆分全部通过）。
- Creo 10 实机（`tools/live_tests/test_feat146_149_live.py` Case 4）：
  - 删除 `sk_reuse` 带 `purge_label=true`（job `ca556cb10f524b0ba1500ad866b61963`）返回 `purged_labels=["sk_reuse"]`，重载 true；
  - 随即以完全相同的标签 `sk_reuse` 重建矩形板并做 4×90° 孔圆周阵列（job `5a45dad1f4154e94abd520e9fef896f6`）成功，回读 `counts={features: 17, pattern_instances: 3, native_feature_nodes: 14}`，重载 true。
- WorkBuddy 黑盒验收（2026-12-11，Creo 10.0.0.0，125 工具）：场景 4 `creo_delete_feature(targets="sk_reuse", purge_label=true)`（job `e8a321c4…`）回报 `purged_labels=["sk_reuse"]`、`tombstone_count=0`，同名 `sk_reuse` 立即重建并完成 4×90° 孔阵列（job `59091588…`），`counts={features: 17, pattern_instances: 3, native_feature_nodes: 14}`，全部写操作重载 true。
- 剩余范围：Creo 9 / 12.4 实机验收。
