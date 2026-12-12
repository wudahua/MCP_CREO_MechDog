# FEAT-155：特征局部包围盒定位、Body 稳定标签引用、倾斜基准面草图快捷引用与失败/展开诊断增强

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.69.0

来源：2026-12-12 护卫舰实机重建反馈（`2026-12-12+Creo10.0.0.0+MCP_CREO_MechDog-0.67.0+放样不可用与body-id不可引用.md`），涵盖 P0-3、P0-4、P1-1、P1-6、P2-1 及 P1-7/P2-5 入口澄清。

## 改动内容

1. **特征局部包围盒与越界溯源（P1-1）**：
   - `native/generic_solid.cpp`：`extrude`/`revolve` 回执新增实测 `feature_extent_mm: {"min", "max", "surface_count"}`（通过 `ProFeatureGeomitemVisit` + `ProSurfaceDataGet` 合并并按 `length_scale_to_mm` 换算），同步加入 `compact_sections.py` 与 `results/limits.py` 保留名单。
   - `src/creo_mechdog/model_queries.py`、`generic_bridge.py`、`tools_inspection.py`：`creo_inspect_model(detail="full", section="features", include_extent=True)` 从 `surfaces[].bbox` + `features[].geometry_items` 聚合每个特征的 `extent_mm`；`inspection_summary` 自动为零件 `bounding_box_extremes` 各轴极值反查 `surface_id` 归属并附带 `feature_id` 与 `feature_label`。
2. **Body 稳定标签引用（P0-3）**：
   - `native/generic_inspection.cpp`：`inspect_bodies` 经 `ProSolidBodyFeaturesGet` 输出 `label`、`created_by_feature_id` 与 `feature_labels`；`native/generic_solid.cpp` 为 `new_body=True` 特征回传 `body_id` 与 `body_label`。
   - `native/generic_refs.cpp`、`surfaces.cpp`、`appearance.h` 及 `f08_contract.py`、`schemas/solid.py`、`schemas/recolor.py`：新增 `resolve_body_label_to_id()`，支持 `scope.body_labels`（可单用或与 `body_ids` 混用）、`boolean_bodies` 的 `{"kind": "body", "label": "..."}` 与 `recolor_part` 的 `{"kind": "body", "label": "..."}`。
3. **倾斜基准面草图快捷引用（P0-4）**：
   - `src/creo_mechdog/schemas/sketch.py`：`SketchOp.plane` 自动将裸 `{"kind": "datum_feature", "label": "..."}` 与 `{"kind": "surface", "id": N}` 归一化为 `{"reference": ...}`。
4. **`symmetric` 拔模展开映射与 `sections=["failure"]`（P1-6 / P2-1）**：
   - `src/creo_mechdog/plan_mirror.py` 与 `generic_bridge.py`：透出 `expansion_map`（含 `input_index`、`expanded_indices`、`expanded_labels`）。
   - `src/creo_mechdog/compact_sections.py`：新增 `"failure"` 聚合 section，一键拉取失败操作与诊断块并过滤 `preview`。

## 验证与未测范围

- 离线：`tests/unit/test_feat155_bug277_frigate_fixes.py`（9/9）、`test_f08_contract.py`、`test_t06_multi_contours.py` 与全量 `tools/dev_check.py`。
- Creo 10 实机（2026-12-12，`tools/live_tests/test_feat155_bug277_live.py`）：
  - 场景 A（job `55cc6df701914e308c553f7b9c242a2d`）：同单零随机 ID 多体创建（`wing_body_id=90`、`feature_extent_mm.max=[20,120,15]`）、`scope.body_labels=["wing"]` 定向切割（去料 1500 mm³）、`boss_sym` 展开映射 `expansion_map`、`boolean_bodies` 按 label 合并、`recolor_part` 按 label 上 RGB、`bounding_box_extremes.y.max` 附 `feature_id=49`/`feature_label="BASE"`、`include_extent=True` 与 `bodies[].label="base"` 全部通过，`saved_file_reloaded_and_verified=true`。
  - 场景 B（job `a9c06281975a4d0d94d7ede46521a328`）：法线 `(0.683, -0.683, -0.259)` 倾斜基准面 + 快捷 `plane={"kind":"datum_feature","label":"tilt_plane"}` 拉伸 30×20×5 窗片，实测体积 `3000.000 mm³`，`saved_file_reloaded_and_verified=true`。
  - 失败回滚（job `1d1354620c9742b4aba8f4f38937e0de`）：不存在 `body_labels=["ghost_body"]` 原生拒绝且 `rollback_succeeded=true`，`sections=["failure"]` 聚合返回 1 条失败操作并省略 `preview`。
- 未测范围：Creo 9 / 12.4、WorkBuddy 黑盒验收。
