# FEAT-127 `extrude` 薄壁支持显式偏移侧 `thin_side`（`both` / `side_one` / `side_two`）

分类：**已有修复但待验收**（0.61.5）。P2。来源：2026-12-08 Creo 10 护卫舰第二轮实建反馈（P2-b，20 mm 舷墙薄壁默认居中导致船宽由 ±6900 外撑至 ±6910）。

## 实现内容

- SDK 核对：`native/constants.inc` 已定义 `PRO_EXT_MATERIAL_SIDE_ONE`、`PRO_EXT_MATERIAL_SIDE_TWO`、`PRO_EXT_MATERIAL_BOTH_SIDES`（及 `PRO_REV_MATERIAL_*`）。
- `src/creo_mechdog/schemas/solid.py`（`ExtrudeOp`）与 `src/creo_mechdog/server_parts/tools_sketch_solid.py`（`creo_extrude`）：新增可选字段 `thin_side: Literal["both", "side_one", "side_two"] = "both"`；未设置 `thin` 而显式传入非默认 `thin_side` 时在提交前拒绝。
- `native/generic_solid.cpp`：`PRO_E_STD_MATRLSIDE` 按 `thin_side` 映射至 `PRO_EXT_MATERIAL_BOTH_SIDES` / `PRO_EXT_MATERIAL_SIDE_ONE` / `PRO_EXT_MATERIAL_SIDE_TWO`，并在操作结果中回传 `thin_side`。

## 验收方式与实机记录

- 单测 `tests/unit/test_frigate_round2_fixes.py`（`ExtrudeThinSideTests` 3 项）通过；
- Creo 10（`release_numeric=42`）实机三对照验证通过（同一开放直线 `X=[0,100], Y=0`，`thin=20, depth=10`）：
  - `thin_side="both"`（作业 `9a94e700c5294179a75172e031c00736`，`model_id=72543236920b47e8a924a2ad8a243888`）：Y 包围盒 `[-10.0, +10.0]`、体积 `20,000.00 mm³`、`saved_file_reloaded_and_verified=true`；
  - `thin_side="side_one"`（作业 `feff4c735d654bd4aface3c4b1002735`，`model_id=0f6ebdf7595a4e6f87cecaeb142e8fea`）：Y 包围盒 `[0.0, +20.0]`、体积 `20,000.00 mm³`、`saved_file_reloaded_and_verified=true`；
  - `thin_side="side_two"`（作业 `61fe8f892520494993988e102ba2a187`，`model_id=078e4f82ca95470dab88e8701168d527`）：Y 包围盒 `[-20.0, 0.0]`、体积 `20,000.00 mm³`、`saved_file_reloaded_and_verified=true`；
- WorkBuddy 实机黑盒验收通过：`wb_feat127_both`（job `7f83c687…`，Y `[-10,+10]`）、`wb_feat127_s1`（job `a8175bb4…`，Y `[0,+20]`）、`wb_feat127_s2`（job `1c670a4a…`，Y `[-20,0]`）三件体积均 `20,000.00 mm³` 且 `saved_file_reloaded_and_verified=true`，无 `thin` 仅传 `thin_side` 负例被提交前拦截；待 Creo 9/12.4 验收。
