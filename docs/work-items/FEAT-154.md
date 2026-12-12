# FEAT-154：`set_material` 纯材料变更轻量化免重复全量巡检与已有材料属性更新修复

分类：**已有修复但待验收** · 优先级：P2 · 目标版本：0.68.0

来源：2026-12-12 越野车车轮总成（`wheel_tire`，job `8ab74a751f5a4f89ae54fccf1b5a2003`）实建反馈：183 特征零件单独调用 `creo_set_material` 耗时 56.2 s（`solve_ms=140 ms`，三次全量 `inspection()` 占 55.3 s）；实机复测同时暴露重写已有材料名时弃用 `ProMaterialDataSet` 返回 `-2`。

## 改动内容

- `native/generic_run.cpp`：非只读已有零件作业若仅包含 `set_material` 且存在已验证 `admission` 几何快照，通过 `ProSolidMassPropertyGet` 校验体积与表面积一致后启用轻量化材料快路径（`material_fast_path=true`），完成 `save → erase → reload → regenerate` 后以 `ProMaterialCurrentGet`/`ProMaterialDataGet` + `ProSolidMassPropertyGet` 校验重载后的密度与几何量并复用几何快照，保持 `saved_file_reloaded_and_verified=true`。
- `native/generic_hole.cpp`（`generic_set_material`）：将材料名统一转大写，已有材料（`PRO_TK_E_FOUND`）改用官方非弃用 API `ProMaterialPropertySet`（`PRO_RP_MATERIAL` + `PRO_MATPROP_MASS_DENSITY`/`YOUNG_MODULUS`/`POISSON_RATIO`），修复更新已有材料报 `ProMaterialDataSet=-2`。
- `src/creo_mechdog/compact_sections.py` 与 `src/creo_mechdog/server_parts/tools_attributes.py`：在 `compact`/`poll` 保护 `material_fast_path` 标志，并在 `creo_set_material` 文档中补充可在 `creo_execute_plan` 末步合批说明。

## 验证与未测范围

- 离线：`tests/unit/test_bug276_feat154_interference_material.py`（7/7）与全量 `dev_check.py`。
- Creo 10 实机（2026-12-12，`wheel_tire` 183 特征 / 406 面，job `8690ddddbbb64717bbb5ff3d087cb345`）：
  - `native_total_ms` 由 `56,188 ms` 降至 **`1,468 ms`**（提速 **38.3×**），`solve_ms=93 ms`；
  - `material_fast_path=true`、`saved_file_reloaded_and_verified=true`；
  - 质量属性回读 `RUBBER_1000`、`density_g_cm3=1.0`、`mass_g=8,302.1349 g`。
- 未测范围：Creo 9 / 12.4、含 `young_modulus_mpa`/`poisson_ratio` 同步更新与 WorkBuddy 黑盒验收。
