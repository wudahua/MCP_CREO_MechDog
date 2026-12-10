# FEAT-123：原生螺旋扫描（Helical Sweep）与修饰螺纹（Cosmetic Thread）支持

分类：**部分交付，剩余待规划**（目标版本：0.63.0 已交付子项，剩余未排期）

## 来源与缺口

- **来源**：2026-12-06 夹爪总装（team 7570 gripper v1.7）纯 TXT 建模报告与 23 份规格书 Wave 1.3 评估（`手动伸缩梯` P14 螺旋弹簧、`gripper` P01 真实 60° 螺纹）。
- **已交付（`helical_sweep`）**：新增 `HelicalSweepOp`（支持 `origin`/`axis`/`radius`/`pitch`/`turns` 或 `height`/`handedness`/`points_per_turn`/`profile`/`mode="add"|"cut"|"surface"`），确定性展开为 3D `curve_from_points` 螺旋轨迹 + 原生 `sweep`，并修复 `spatial_curve.cpp` 中 `generic_curve_from_points` 遗漏 `remember(op, feat)` 的缺陷。
- **实机验收（Creo 10，2026-12-10，`tools/live_tests/test_feat123_helical_and_thread.py`，报告 `build/feat123_live/report_20261210T164231.json`）**：
  1. Ø20×Ø4 五圈螺旋弹簧（job `dc18defd…`）：实测体积 `3997.218 mm³` vs 解析 `3997.529 mm³`（误差 `0.0078%`），`saved_file_reloaded_and_verified=true`。
  2. Ø12 轴身 60° 螺旋螺纹切削 4 圈（job `712f7457…`）：去料 `28.064 mm³`，`saved_file_reloaded_and_verified=true`。
- **剩余待规划（独立 `cosmetic_thread`）**：`ProThread.h`（`PRO_FEAT_THREAD`）树在 Creo 10 实测四组方向/终止参数均滞留 `PRO_FEAT_UNREGENERATED`，已在 `UNAVAILABLE_OPERATIONS` 诚实门控，待后续在 Creo 10 GUI 手动建参照特征提取完整元素树后放开（攻丝孔已有 `HoleOp(standard=...)`）。
