# FEAT-124：凸台到面/贯穿终止条件（`up_to_surface`/`up_to_next`）与装配同源快照复用

分类：**部分交付，剩余待规划**（目标版本：0.63.0 已交付子项，剩余未排期）

## 来源与背景

- **来源**：2026-12-06 六足蜘蛛爬行机器人（v1.6，19 零件 + 100 实例总装）纯 TXT 黑盒实机建模报告（问题 4 与问题 6），以及 23 份建模规格书 Wave 1.2 评估。
- **缺口 1（已交付，待跨版/黑盒验收）**：`extrude` 终止条件 `to_surface`（`PRO_EXT_DEPTH_TO_REF`）与第二侧 `depth2_type="to_surface"`（`PRO_EXT_DEPTH_FROM_REF`），配套 `to_surface_ref` / `depth2_surface_ref` 引用解析（支持基准面、实体面与 `geometry_selector`）及特征树回读。
- **缺口 2（待规划）**：大规模同源件装配（如 100 实例中含 18 个舵机、12 个连接上/下）每次 `assemble_component` 均复制一份物理 `.prt.1` 文件，导致磁盘副本膨胀与单作业耗时偏高（100 实例约 145 s）。

## 已交付子项与实机证据（缺口 1：`to_surface`）

- **代码改动**：`src/creo_mechdog/schemas/solid.py`、`src/creo_mechdog/server_parts/tools_sketch_solid.py`、`src/creo_mechdog/results/annotations.py`、`src/creo_mechdog/server_parts/capabilities.py`、`native/generic_solid.cpp`、`native/generic_hole.cpp`、`native/generic_refs.cpp`。
- **离线验证**：`tests/unit/test_feat124_extrude_to_surface.py`（4/4 通过）。
- **Creo 10 实机验收**（2026-12-10，`tools/live_tests/test_feat124_extrude_to_surface.py`，报告 `build/feat124_live/report_20261210T161415.json`）：
  1. 拉伸至偏置基准面 Z=25（job `7c7810bb…`）：实测体积 `2500.0 mm³`、`effective_depth_type="to_surface"`、`saved_file_reloaded_and_verified=true`。
  2. R10 圆柱凸台通过 `geometry_selector` 拉伸至斜顶实体面 $z=30+0.5x$（job `52cb24c6…`）：实测体积 `17424.739 mm³` vs 解析 `17424.778 mm³`（相对误差 `2.24e-6`）、`saved_file_reloaded_and_verified=true`。
  3. 双向 `to_surface` 至 Z=+20 与 Z=-15（job `8c6942d5…`）：实测体积 `3500.0 mm³`、`effective_depth_type="to_surface"`、`effective_depth2_type="to_surface"`、`saved_file_reloaded_and_verified=true`。
- **未测范围**：Creo 9/12.4 与 WorkBuddy 黑盒未验；缺口 2 尚未实施。

## 剩余待规划事项

1. 评估同一装配体内对相同 `(source_model_id, source_revision)` 复用同一份冻结只读零件快照文件的并发/隔离与重载边界，降低大装配磁盘占用与装配耗时。
