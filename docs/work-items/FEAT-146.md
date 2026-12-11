# FEAT-146：草图 2D 曲线链偏置（`offset` 实体）与薄壁回转侧向探测

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.66.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.65.0）越野车车轮轮胎 v1.8 重建反馈（M1）：

- 轮辋 S01 开口截面含两处 R3 圆角且壁厚为 3 mm，Creo 原生薄壁旋转向凹侧偏移时圆角退化（`ProFeatureWithoptionsCreate=-1`），而 `creo_create_sketch` 缺少 `offset` 偏置实体，导致 3 mm 等壁回转薄壳无法在 MCP 内原位表达。
- `creo_revolve` / `creo_extrude` 的 `thin_side` 仅有 `both`/`side_one`/`side_two`，薄壁创建成功后缺少直接的侧向探测回执（壁在轴的哪一侧、最小/最大半径或包围盒偏移），调用方难以在不额外检查的情况下判别方向。

## 改动范围

1. **草图 `offset` 实体**（`schemas/entities.py`、`sketch_primitives.py`、`schema.py`）：
   - 新增 `Offset` 草图实体（`type="offset"`），支持按 `source_entities`（默认前置全部非构造几何体）、`distance`（mm）、`side`（`"left"` / `"right"` / `"toward_point"` / `"away_from_point"`，配合 `side_point`）生成等距偏置链；
   - 支持 `cap_ends`（默认 `true`，自动与原链两端封口组成闭合壁板轮廓）与 `keep_original`（默认 `true`）；
   - 当凹侧圆弧半径 `R <= distance` 发生退化时，自动按相邻偏置段求交（含切点容差）收成尖角，并在 `offset_receipt` 中回报 `collapsed_arcs`、`generated_entities`、`closed_wall`。
2. **薄壁回转/拉伸侧向探测与 `material_side_probe`**（`native/generic_solid.cpp`、`compact_sections.py`、`results/limits.py`）：
   - `revolve` / `extrude` 启用 `thin` 成功创建后，回传 `material_side_probe`（`thin_side`、`thickness_mm`、实测 `bounding_box_mm` 及回转时的 `min_radius_mm`/`max_radius_mm` 与轴向跨距），并在 `compact` 视图透出。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_feat146_149_wheel_v18_fixes.py`（S01 轮辋 17 段 3 mm 偏置自动收尖 `s01_a06` 并闭合无自交、`toward_point`/`away_from_point` 方向自动选择、非法组合拒绝全部通过）。
- Creo 10 实机（`tools/live_tests/test_feat146_149_live.py`）：
  - Case 1 轮辋 S01 3 mm 等壁回转（job `6a0c11b80c18492fa5ffbac0bd4da5e5`）：零外部脚本，直接通过草图 `offset` 实体闭合回转，体积 `563,238.201 mm³`（源 TXT `563,200 mm³`，+0.007%）、包络 `250.00 × 259.34 × 249.82 mm`，`saved_file_reloaded_and_verified=true`。
  - Case 2 薄壁回转 `material_side_probe`（job `f81cb8e2dd094dcda9301b5994a0cca3`）：`thin=4.0, thin_side="side_one"`，通过裁剪边采样精确回报 `min_radius_mm=46.000`、`max_radius_mm=50.000`、`axial_min_mm=0.0`、`axial_max_mm=40.0`，`saved_file_reloaded_and_verified=true`。
- WorkBuddy 黑盒验收（2026-12-11，Creo 10.0.0.0，125 工具）：
  - 场景 1 轮辋 S01 3 mm `offset` 零外部脚本重建（草图 job `3143d7c4…`、`offset_receipt` 确认 `closed_wall=true` 且 `collapsed_arcs` 点名 `s01_a06`；旋转 job `b219c435…`，`volume_after_mm3=563,238.2008`，包络 `250.0 × 259.3400 × 249.9978 mm`，重载 true）。
  - 场景 2 薄壁回转 `material_side_probe`（job `7956de03…`，`compact` 视图回报 `thin_side=side_one`、`thickness_mm=4.0`、`min_radius_mm=46.0`、`max_radius_mm=50.0`、`axial=[0, 40.0]`，重载 true）。
- 剩余范围：Creo 9 / 12.4 实机验收。
