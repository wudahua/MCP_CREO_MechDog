# FEAT-144：`creo_revolve` 单侧薄壁 `thin_side` 与独立特征删除工具 `creo_delete_feature`

分类：**已有修复但待验收** · 优先级：P0 · 目标版本：0.65.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.64.0）越野车车轮轮胎建模实测反馈（#2、#3）：

- **#2（P0）**：`creo_revolve` 仅暴露 `thin`（固定对称 `both`），无法单侧偏移壁厚，而原生 C++ 层 `native/generic_solid.cpp` 已支持 `PRO_REV_MATERIAL_SIDE_ONE` / `PRO_REV_MATERIAL_SIDE_TWO`。
- **#3（P0）**：模型特征删除/抑制/恢复仅以 `feature_state` 操作内嵌于 `creo_execute_plan`，缺少独立的顶层 MCP 工具，导致走错单步特征时难以快速发现并回滚单个特征。

## 改动范围

1. `src/creo_mechdog/schemas/solid.py` & `src/creo_mechdog/server_parts/tools_sketch_solid.py`：`RevolveOp` 与 `creo_revolve` 新增 `thin_side: Literal["both", "side_one", "side_two"] = "both"` 及依赖校验（`thin_side != "both"` 时要求 `thin` 已设置），对齐 `creo_extrude`。
2. `src/creo_mechdog/server_parts/tools_feature.py`：新增独立 MCP 工具 `creo_delete_feature(model_id, expected_revision, targets, action="delete", include_dependencies=True)`（接受单个标签/ID 或列表，封装 `feature_state` 操作，公开工具 123→124）。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_wheel_feedback_20261211.py`（`RevolveOp.thin_side` 正反例、`creo_delete_feature` 注册与载荷转发通过）。
- Creo 10 实机（`live_verify_20261211.py`）：
  - 开口母线 `r=100, h=20` 薄壁旋转 `thin=3.0` 三对照均 `saved_file_reloaded_and_verified=true`：
    - `both`：柱面半径 `[98.5, 101.5]`，体积 `37699.1118 mm³`
    - `side_one`：柱面半径 `[97.0, 100.0]`，体积 `37133.6252 mm³`
    - `side_two`：柱面半径 `[100.0, 103.0]`，体积 `38264.5985 mm³`
  - 删除 4 孔圆周阵列特征 `pat_holes`：体积精确由 `75398.22 mm³` 恢复至完整圆盘 `78539.82 mm³`，`saved_file_reloaded_and_verified=true`。
- WorkBuddy 黑盒验收（2026-12-11，Creo 10.0.0.0，124 工具）：场景 2A 三对照（job `0430255…`/`8e8f4f5…`/`ae47e22…`，`both` `[98.5,101.5]`、`side_one` `[97,100]`、`side_two` `[100,103]`，3 件均重载 true）与场景 3 `creo_delete_feature`（job `05316d6…`，删阵列后恢复 `50265.4825 mm³`，重载 true）全部通过。
- 剩余范围：Creo 9 / 12.4 实机验收。
