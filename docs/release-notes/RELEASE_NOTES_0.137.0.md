# MCP_CREO_MechDog 0.137.0

上一版本：0.136.0（提交 `2e58ca8ed2f77a3d3acd4952b195c87ff388ebea`）。本版 **0.137.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。**含 C++ 原生变更，升级后须重编 `creo_worker.exe`（无需重编常驻回调 DLL）**。部分交付 `FEAT-271` 阶段 2（Task 2.1 + Task 2.2）。

## FEAT-271 Task 2.1：公开 `intersect_curve` 与受限公开 `surface_curve_offset`

- **`intersect_curve`（Quilt–Quilt 与 Quilt–基准面求交）**：正式移出 `UNAVAILABLE_OPERATIONS` 并开放公开计划入口；支持 `all_branches`（多分支不静默合并）、`require_single`（多解报 `INTERSECT_BRANCH_AMBIGUOUS`）与 `nearest_midpoint`（等距平局报 `INTERSECT_BRANCH_SELECTION_AMBIGUOUS`）；Quilt–基准面路径固定锁定已实机验证的 `PRO_CURVE_TYPE_MULTIPLE_SEL + PRO_SURFACE`。
- **受限公开 `surface_curve_offset`（沿面法向偏移）**：显式限定 `offset_semantics="kernel_normal_to_surface"`（内核法向偏移，不冒充测地沿面距离），支持正负双侧精确偏移与源方向保留；测地距离偏移（`offset_semantics="geodesic"` / `OFFSET_IN_QUILT` / `PRO_OFFSET_BOUNDARY`）因无 C TOOLKIT 创建树继续 Fail-Closed。
- **Creo 10 实机证据**：完成 15/15 探针场景与 7/7 公开 `creo_execute_plan` 黑盒 E2E（含 Quilt–Quilt 求交、Quilt–基准面求交、`±6 mm` 法向偏移、保存重载及已保存模型断言失败回滚）；`project_curve_chain` 与 `wireframe_chain_loft` 继续保持 Fail-Closed。

## FEAT-271 Task 2.2：原生 VSS 离线校验与 Creo 10 实机 `trajpar` GAP 留痕（保持 Fail-Closed）

- **私有离线契约与 `trajpar` 解析器**：新增私有模块 `src/creo_mechdog/vss_probe.py`、单测 `tests/unit/test_feat271_task22_vss.py` 与可复现探针驱动 `tools/live_tests/test_feat271_task22_vss_probe.py`，覆盖结构化轨迹/退化/关系式拒绝与 `sd3 = 25 + 10 * sin(trajpar * 180)` 五站理论解析基准。
- **Creo 10 实机探针 4/6 + 2/6 结论**：Creo 10 实机证实纯 Element Tree 可创建并保留 `PRO_SWEEP_VARIABLE_SECTION (0)`、双轨迹 `PRO_E_OPT_TRAJ` 与 `PRO_FRAME_CONST_Z_DIR / PRO_FRAME_MIN`（4/6 分支通过），但 `ProSection` 不在 `ProRelObjType` 中，特征级 `ProRelset` 无法绑定草绘截面内部 `trajpar` 关系（独立 3D 曲面面积与五站直径零变化，2/6 分支确认为真实 C TOOLKIT API 硬缺口）。
- **Fail-Closed 策略**：原生 VSS 保持未开放状态，继续保留 `variable_section_sweep` 多截面 `creo_surface_loft` 配方作为回退。

## 升级注意与未开放/未测范围

- **原生执行器重编**：本版修改了 `native/spatial_curve.cpp`、`native/generic_dispatch.cpp`、`native/generic_api.h` 并新增 `native/wireframe_chain_math.h`，升级后**须重编 `creo_worker.exe`**；未修改常驻回调 DLL 协议，**无需重编常驻回调 DLL**。
- **未开放范围**：`FEAT-271` 仍为部分交付，保留在开放台账不归档；`project_curve_chain`、测地沿面偏移、`wireframe_chain_loft`、原生 VSS、Loft `normal`/`curvature`（G2）及阶段 3–5 继续保持 Fail-Closed。
- **未测范围**：本次实机验收仅在 Windows x64 + Creo Parametric 10.0.0.0 执行，未在 Creo 9 与 Creo 12.4.0.0 上重跑实机；详细验证口径与边界见[发布记录](../validation/RELEASE-0.137.0.md)。
