# MCP_CREO_MechDog 0.128.3 版本说明

发布日期：2026-12-28 · 版本类型：PATCH · 上一版本：0.128.2

## 本版亮点（升锁 `crosscad-ir@v1.2.1` 与 PR #25 CATIA 交接包适配）

本版为纯 Python Patch 发布（无需重编 `creo_worker.exe`），公开工具维持 **130** 个，默认工具面维持 **`compact=20`**，内置种子 12 枚，内置工程配方 15 篇，CrossCAD Profile 保持 `1.2.0`（依赖升锁至 **`crosscad-ir@v1.2.1`**），服务声明维持 **`"L2"`**。

1. **`DEV-146`：升锁 `crosscad-ir@v1.2.1` 与装配圆柱锚点补全辅助函数**
   - 将 `requirements.txt`、`requirements.lock.txt`、`.github/workflows/checks.yml`、`docs/INSTALL.md` 与契约单测断言统一升锁至 `wudahua/CrossCAD-IR@v1.2.1`（38 夹具对拍 47/47 零差异）。
   - 在 `src/creo_mechdog/crosscad/mate_map.py` 新增并导出 `enrich_cylinder_anchors_from_inspections`，在不放松 `validate_mate_anchor` 严格校验的前提下，依据 `creo_inspect_model` 的圆柱面信息补齐缺失的 `radius`/`dir`，打通纯 Layer 1 装配样板 `catia_block_pin_assembly` 的原生 `insert` + `mate` + `lock` 求解。
2. **`BUG-392`：`loft` 截面中心提取支持 `ellipse` 与 `cx`/`cy` 矩形**
   - 在 `src/creo_mechdog/crosscad/compiler.py` 的 `_profile_local_center_2d` 中支持 `ellipse` 与 `cx`/`cy` 形式 `rectangle`，使 `catia_loft_combine_adapter` 离线编译零错误、零缺口、零告警。
3. **`BUG-393`：`rib` 支持 `symmetric` 别名并将法向/CATIA 默认垂直筋降级为原生薄壁 `extrude(depth_type="to_next")`**
   - 保持 `mode="from_side"` 剖面筋走原生 `op="rib"`；对 `is_norm_to_sketch=true` / `mode="from_top"` / `rib_type="trajectory"` 及 CATIA 默认垂直筋（非 `from_side`）直接降级为原生薄壁拉伸至下一面（无需改动 C++ 执行器），一次性通过 `catia_shelled_rib_bracket`。

## 实机与离线验证摘要

- Creo 10.0.0.0 预跑 PR #25 新增 **3/3** 套 CATIA v1.5+ 交接包全部 `PASS_CORE_STRICT`（`verify_mode="final_reload"`）：
  - `catia_shelled_rib_bracket`：`volume_rel=6.57e-10`、`surface_area_rel=2.30e-10`、`bbox_abs_m=0.0`、`cg_dist_m=4.96e-08`
  - `catia_loft_combine_adapter`（免回调 `creo_new_loft_part` + `creo_execute_plan`）：`volume_rel=2.25e-06`、`surface_area_rel=1.18e-06`、`bbox_abs_m=1.17e-06`、`cg_dist_m=4.51e-08`
  - `catia_block_pin_assembly`（首个纯 Layer 1 装配样板，5/5 节点含原生 `lock`/`insert`/`mate`）：`volume_rel=2.18e-09`、`surface_area_rel=9.47e-10`、`bbox_abs_m=0.0`、`cg_dist_m=3.35e-08`
- 离线验证：47/47 CrossCAD-IR v1.2.1 夹具对拍零差异，L1/L2 官方合规报告与全量单测见 [RELEASE-0.128.3.md](../validation/RELEASE-0.128.3.md)。

## 升级提示与未测范围

- 依赖升级：`requirements.txt` / `requirements.lock.txt` 已更新为 `crosscad-ir @ git+https://github.com/wudahua/CrossCAD-IR@v1.2.1`，请同步更新虚拟环境依赖；本版无 C++ 原生变更，无需重编 `creo_worker.exe`。
- 未测范围：未重跑 Creo 9/12.4 实机对照与全量 56 场景公开黑盒；`catia_loft_combine_adapter` 在常驻回调未加载时使用免回调种子放样路线验证（未测常驻回调 `creo_loft` 直插路径）。
