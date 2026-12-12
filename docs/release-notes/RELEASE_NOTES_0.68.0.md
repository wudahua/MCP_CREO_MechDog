# MCP_CREO_MechDog 0.68.0 版本说明

2026-12-12 MINOR · 公开工具 **126** · 内置种子 **12** 枚 · 上一版本：0.67.0。

本版交付 **2026-12-12 越野车车轮总成跨软件 TXT-only 实建反馈修复与性能优化**，解决装配体干涉检查误报/跨装配缓存串读、`poll`/`compact` 静默裁剪、独立只读干涉工具缺失，以及复杂零件 `creo_set_material` 赋材料耗时过长与重写已有材料报 `-2` 的问题。

## 一、装配体干涉检查修复与独立只读工具（[BUG-276](../work-items/BUG-276.md)）

- **消除嵌套零干涉装配体 AABB 误报**：
  - 修复 `native/assembly_constraints.cpp` 将 `ProFitGlobalinterferenceCompute` 正常返回 0 干涉（`count == 0`）误判为失败并回退 `aabb_overlap_fallback` 的逻辑，改为仅当 `ProFitGlobalinterferenceCompute` 自身返回非零错误码时才回退；
  - 回退时诚实返回 `method="aabb_proxy_only"`、`exact_check_available=false`、`has_interference=null`、`aabb_overlap_detected` 与 `warning`，绝不以粗略外接盒伪造实体干涉结论。
- **消除 Creo 10 跨装配干涉缓存串读**：
  - 改用 `PRO_FIT_PART` / `PRO_FIT_SUB_ASSEMBLY`（替代会纳入零体积相切对的 `*_DETAILED`），并在计算前绑定并激活目标装配窗口（`ProMdlDisplay` + `ProWindowCurrentSet` + `ProWindowActivate` + `ProWindowRepaint`）。
- **新增独立只读工具 `creo_check_interference`（公开工具 125 → 126）**：
  - 将 `"check_interference"` 纳入 `INSPECTION_ONLY_OPERATIONS`，暴露 `creo_check_interference(model_id, include_subassemblies=False)`，不修改装配、不推进 revision、不保存重载、不截预览图。
- **`poll` / `compact` 完整透出干涉裁决**：
  - 在 `job_projection.py` 与 `results/limits.py` 登记并保护 `CHECK_INTERFERENCE_KEYS`，`creo_get_job(detail="poll"/"compact", sections=["operations"])` 及 32 KiB 预算裁剪后完整保留 `method`、`exact_check_available`、`pro_fit_code`、`has_interference`、`interference_count`、`total_interference_volume_mm3` 与 `interferences`。

## 二、`set_material` 轻量化快路径与已有材料更新修复（[FEAT-154](../work-items/FEAT-154.md)）

- **纯材料变更免 3 次全量几何网格巡检（提速 38.3×）**：
  - `native/generic_run.cpp` 对非只读已有零件的纯 `set_material` 作业启用 `material_fast_path=true`：通过 `ProSolidMassPropertyGet` 校验前后体积与表面积一致，完成 `save → erase → reload → regenerate` 后以 `ProMaterialCurrentGet`/`ProMaterialDataGet` + `ProSolidMassPropertyGet` 校验重载后的材料密度与几何量并复用已验证几何快照，保持 `saved_file_reloaded_and_verified=true`；
  - 183 特征 / 406 面的轮胎零件 `wheel_tire` 原生耗时由 **`56,188 ms` 降至 `1,468 ms`**。
- **修复更新已有材料名报 `-2`**：
  - `native/generic_hole.cpp` 在材料已存在（`PRO_TK_E_FOUND`）时改用官方非弃用接口 `ProMaterialPropertySet`（`PRO_RP_MATERIAL` + `PRO_MATPROP_MASS_DENSITY`/`YOUNG_MODULUS`/`POISSON_RATIO`），替代会拒绝未填字段的弃用 `ProMaterialDataSet`。
- **合批指引**：`creo_set_material` 文档补充可在 `creo_execute_plan` 末步追加 `{"op": "set_material", ...}` 同单合批。

## 三、验收摘要与未测范围

- **Creo 10.0.0.0（release 42）实机验收**：
  - `wheel_asm` 嵌套零干涉（job `1ff8a82a…`）：`method="pro_fit_exact"`、`has_interference=false`、`interference_count=0`、`0.0 mm³`，`detail="poll"` 完整透出；
  - 碰撞双盒 10×20×20（job `5ef41072…`）：精准检出 `has_interference=true`、`total_interference_volume_mm3=4000.0 mm³`（1.84 s）；
  - 碰撞双盒后紧接复测 `wheel_asm`（job `7548e5b9…`）：稳定返回 `has_interference=false`、`0.0 mm³`（2.81 s，零串读）；
  - `wheel_tire` 183 特征材料快路径（job `8690dddd…`）：`native_total_ms=1,468 ms`（原 56,188 ms，提速 38.3×）、`material_fast_path=true`、`saved_file_reloaded_and_verified=true`，质量属性回读 `RUBBER_1000` / `8,302.1349 g`。
- **离线门禁**：全量单元测试（5,364 项通过，14 项跳过，0 失败）、风格基线（0 lint / 0 unformatted）、离线 MCP/更新/对账验收、台账与文档链接门禁全通过。
- **未测范围**：Creo 9 / Creo 12.4 实机、多层子装配（`include_subassemblies=true`）干涉与 WorkBuddy 黑盒复测。详情见 [发布记录 v0.68.0](../validation/RELEASE-0.68.0.md)。

## 四、升级提示

本版更新了 `native/assembly_constraints.cpp`、`native/generic_run.cpp` 与 `native/generic_hole.cpp`，升级后需运行 `python bridge.py build` 重新编译 `creo_worker.exe` 并重启 MCP 服务；常驻回调与 loader DLL 无变更，无需重新注册。
