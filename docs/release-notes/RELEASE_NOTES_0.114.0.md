# MCP_CREO_MechDog 0.114.0 版本说明

发布日期：2026-12-25 · 版本类型：MINOR · 上一版本：0.113.0

## 本版亮点（火星车结构原型实机反馈修复：递归打包、跨作业螺旋阵列、共面 3D 草图降级与 Skill 更新）

1. **修复 `native_bundle` 漏收嵌套子装配快照并在 `summary` 回执透出不完整告警（`BUG-359`）**：
   - `src/creo_mechdog/assembly_bundle.py` 新增 `_snapshot_records` / `_records_from_aliases` 与 `walk_alias_children`，当巡检树缺少内嵌 `components` 时递归读取 `component_aliases`，完整收集多级子装配与叶零件快照（保留 `node["components"]` 优先、`comp_count == 0` 空子装语义与 `nested_closure_unknown` / `unresolved_identity` fail-closed 保护）；
   - `src/creo_mechdog/server_parts/tools_model_io.py` 在 `creo_export_model(response_detail="summary"|"compact")` 中透出 `native_bundle` 摘要并在 `complete=false` 时直接返回顶层 `warning`。
2. **修复跨作业 `helical_sweep` 逻辑父标签无法被阵列或镜像引用（`BUG-360`）**：
   - `src/creo_mechdog/sketch_primitives.py` 新增 `_derive_prior_helical_multi_labels(prior_aliases)` 与 `expand_helical_sweep_ops(..., prior_aliases=...)`，自动识别连续保存的分块标签（`_c0.._cN` `sweep` 与 `_s0.._sN` `axis_pattern`），在跨作业提交 `axis_pattern` 或 `mirror` 时按逻辑父标签自动展开；
   - `src/creo_mechdog/generic_bridge.py` 经 `model_info(model_id)` + `model_registry.aliases_of` 安全传入历史别名。
3. **补齐 compact 模式下 `verify_mode="memory"` 基线校验与回滚特征数不匹配指引（`BUG-361`）**：
   - `src/creo_mechdog/reconciliation_parts/model.py` 在保留原有 `model_reconciliation_required: no verified saved baseline; inspect creo_reconcile_model` 前缀的前提下，补充 `verify_mode='final_reload'` / `replace_if_exists=true` 恢复提示；
   - `src/creo_mechdog/rollback_status.py` 对 `"Saved feature/body count changed"` 回滚拒收场景给出专属诊断与 compact/full 双模式恢复指引。
4. **扩展 CrossCAD C1 支持共面多段 `sketch_3d` 降级与翻转 `frame` 告警（`FEAT-247`）**：
   - `src/creo_mechdog/crosscad/surface_exchange.py` 新增 `_coplanar_sketch_3d`，将共面（偏差 ≤1e-6 m）且 ≥2 段的 `line`/`arc_3point` 链自动降级为 2D 解析平面 `sketch`（轴对齐时优先使用规范右手法 XY/XZ/YZ 坐标系）；单段空间直线维持 `curve_from_points`，非共面/共线/含样条链保持 fail-closed；
   - `src/creo_mechdog/crosscad/compiler.py` 允许 `sweep` 路径引用已降级的 `sketch_3d`，并在翻转 `frame` 导致显式 `reversed` 被取反时发出 `CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED` 告警（保持既有契约行为不变）。
5. **精简 `creo_capabilities` 精确草图实体关键字检索（`FEAT-248`）**：
   - `src/creo_mechdog/server_parts/tools_server.py` 新增 `use_exact_entity_compact`：当 `keyword` 精确匹配草图实体类型（如 `arc`、`b_spline`）且 `verbose=false` 时直接返回紧凑 `matching_sketch_entities`（`match_kind="sketch_entity"`），避免被 ~20 KB 的 `sketch`/`update_sketch_geometry` 操作字段淹没。
6. **同步更新 `creo-modeling` 调用端手册与能力地图（`FEAT-249`）**：
   - 更新 `.agents/skills/creo-modeling/`（`SKILL.md`、`references/sweep.md`、`references/assembly.md`、`references/crosscad_interop.md`）与 `docs/CAPABILITY_MATRIX.md`（第 7、9 域）至 `0.114.0`。

## 升级提示

- 本版本为纯 Python / Skill / 文档变更，无 C++ 原生源码变更，无需重编 `creo_worker.exe`（沿用上一版二进制）。
- 完整验收记录与证据见 [RELEASE-0.114.0.md](../validation/RELEASE-0.114.0.md)；全量单测报告将在发布门禁中绑定校验。
