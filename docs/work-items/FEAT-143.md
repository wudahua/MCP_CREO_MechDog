# FEAT-143：零件级 `bounding_box_extremes` 六向真值驻点发布

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.65.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.64.1）四旋翼无人机重建反馈（C4）：

- `native/solid_bounds.h` 的 `scan_part` 已基于 `ProSurfaceTessellationGet`（弦高 0.001 mm）计算零件六向极值点与对应 `surface_id`，但目前仅在 `assembly` 分支发布 `bounding_box_extremes`，单个零件（如含 B 样条曲面的桨叶）无法直接获得 `±X/±Y/±Z` 真实表面驻点坐标与 `surface_id` 用于与 `native_outline_mm` 互证。

## 改动范围

1. `native/solid_bounds.h`：当 `!assembly && measured` 时同样发布 `inspection["bounding_box_extremes"]`（`x`/`y`/`z` 的 `min`/`max`，含 `value_mm`、`point_mm`、`surface_id`、`source: "solid_face_tessellation"`）。
2. `src/creo_mechdog/model_queries.py` / `src/creo_mechdog/server_parts/tools_inspection.py`：确保零件巡检与摘要正确透传 `bounding_box_extremes` 并更新说明。

## 验收目标

- 单元测试覆盖零件级 `bounding_box_extremes` 投影与透传。
- Creo 10 实机：对零件执行 `creo_inspect_model`，确认返回 `bounding_box_extremes` 全部 6 向极值点（含 `value_mm`、`point_mm`、`surface_id`），且与 `bounding_box_mm` 逐轴吻合。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_feedback_20261211_fixes.py`（`Feat143PartBoundingBoxExtremesTests` 1/1 通过）。
- Creo 10 实机（`tools/live_tests/test_feedback_20261211_live.py`，模型 `ac93341ca9664f3f978aa0df96dcd649`，job `68ff456f48bb42aeb564ccad64d2fcfd`）：
  - `inspect_model` 返回全部 6 向 `bounding_box_extremes`（`x:[0.0, 60.0]`、`y:[0.0, 40.0]`、`z:[0.0, 12.0]`，含 `point_mm`、`surface_id`、`source="solid_face_tessellation"`），与实体尺寸逐轴一致。
- 剩余范围：Creo 9 / 12.4 实机与 WorkBuddy 黑盒验收。
