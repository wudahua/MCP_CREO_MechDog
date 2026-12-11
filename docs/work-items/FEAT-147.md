# FEAT-147：暴露独立材质工具 `creo_set_material` 并验证零件与装配质量属性

分类：**已有修复但待验收** · 优先级：P2 · 目标版本：0.66.0

## 背景与目标

来源于 2026-12-11 Creo 10.0.0.0（MCP_CREO_MechDog 0.65.0）越野车车轮轮胎 v1.8 重建反馈（M2）：

- `creo_capabilities` 的 `supported_features` 已列出 `set_material`，原生执行器 `generic_set_material()` 与 `SetMaterialOp` 也已实现，但公开工具集（124 工具）中缺少独立的 `creo_set_material` 工具。
- 导致无法通过独立工具为不同零件分别赋密度（如轮盘钢 7.87 g/cm³、轮胎橡胶 1.00 g/cm³），装配体 `creo_get_mass_properties` 只能返回 `mass_g: null`（`material_density_unavailable`），无法直接复现多材质装配体的质量、惯量与质量质心。

## 改动范围

1. `src/creo_mechdog/server_parts/tools_model.py`、`server_parts/registry.py`、`server.py`：新增独立公开工具 `creo_set_material(model_id, expected_revision, name, density_g_cm3, young_modulus_mpa=None, poisson_ratio=None)`（公开工具 124 → 125）。
2. `native/generic_hole.cpp`（如实机核验发现 `ProMaterialCreate` / 单位换算或质量属性回读缺陷则一并修复）：核验并确保设置材质后保存重载、`creo_get_mass_properties` 正确读回非空 `mass_g`、惯量及多材质装配体质量质心。
3. 更新工具列表、能力说明与单测。

## 验证记录（2026-12-11，Creo 10.0.0.0 release 42）

- 离线单测：`tests/unit/test_feat146_149_wheel_v18_fixes.py`（`creo_set_material` 注册、参数封装与公开工具数 125 校验通过）。
- Creo 10 实机（`tools/live_tests/test_feat146_149_live.py` Case 3）：
  - 20 mm 钢块（`STEEL_787`, `7.87 g/cm³`, job `aac07b9d5c7644e993165a9d5ea7813d`）：`mass_g=62.96 g`、`density_source="model_material"`、`inertia.about_cg.ixx=4197.3333 g·mm²`，重载 true。
  - 20 mm 橡胶块（`RUBBER_100`, `1.00 g/cm³`, job `217a5c15971a4ee3973327d29fe1cbbe`）：`mass_g=8.00 g`，重载 true。
  - 两材质装配体（job `37029f8c6f25402b9c4ec9c799ccd086`）：总质量 `70.96 g`、质量质心 `[14.5096, 10.0, 10.0] mm`（解析加权期望 `14.5096 mm`，逐位吻合），重载 true。
- WorkBuddy 黑盒验收（2026-12-11，Creo 10.0.0.0，125 工具）：场景 3 独立调用 `creo_set_material`（job `0270c96e…`/`89003739…`）赋 `STEEL_787`/`RUBBER_100`，单件质量 `62.96 g`/`8.00 g`，装配体（mass job `0f739754…`）总质量 `70.96 g`、密度加权质心 `X=14.5096 mm`（体积质心 `30.0 mm`），全部写操作重载 true。
- 剩余范围：Creo 9 / 12.4 实机验收。
