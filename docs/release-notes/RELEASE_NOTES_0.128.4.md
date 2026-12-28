# MCP_CREO_MechDog 0.128.4 版本说明

发布日期：2026-12-28 · 版本类型：PATCH · 上一版本：0.128.3

## 本版亮点（扩展装配配合锚点补全，打通 6 类配合纯 Layer 1 SW 装配包）

本版为纯 Python Patch 发布（无需重编 `creo_worker.exe`），公开工具维持 **130** 个，默认工具面维持 **`compact=20`**，内置种子 12 枚，内置工程配方 15 篇，CrossCAD Profile 保持 `1.2.0`（`crosscad-ir@v1.2.1`），服务声明维持 **`"L2"`**。

1. **`DEV-147`：新增并导出 `enrich_mate_anchors_from_inspections`**
   - 在 `src/creo_mechdog/crosscad/mate_map.py` 中扩展原圆柱锚点补全辅助函数，新增 `enrich_mate_anchors_from_inspections` 同时支持：
     - `kind="cylinder"` 锚点缺失 `radius`/`dir` 时从 `PRO_SRF_CYL`（36 / `"cylinder"`）表面确定性补全；
     - `kind="plane"` 锚点缺失 `normal`/`dir`/`axis` 时从 `PRO_SRF_PLANE`（34 / `"plane"`）表面确定性补全法向，满足 `parallel` 配合计算 D8 基准面间距（`align_offset`/`mate_offset`）所需信息。
   - 保留 `enrich_cylinder_anchors_from_inspections` 作为向后兼容封装；`validate_mate_anchor` 严格门禁保持不变。

## 实机与离线验证摘要

- Creo 10.0.0.0 实机预跑两套纯 Layer 1 SolidWorks 装配交接包全部 **`PASS_CORE_STRICT`**（`verify_mode="final_reload"`，0 告警 / 0 缺口）：
  - `sw_flanged_bushing_assembly`（2 组件 / 3 配合：`lock`/`concentric`/`coincident`）：`volume_rel=2.65e-12`、`surface_area_rel=2.42e-10`、`bbox_abs_m=6.94e-18`、`cg_dist_m=1.18e-11`
  - `sw_multi_mate_bracket_assembly`（3 组件 / 7 配合 / **6 类配合**：`lock`/`concentric`/`coincident`/`distance`/`parallel`/`perpendicular`）：`volume_rel=1.25e-08`、`surface_area_rel=1.71e-10`、`bbox_abs_m=0.0`、`cg_dist_m=2.47e-10`
- 全量单元测试与发布记录见 [RELEASE-0.128.4.md](../validation/RELEASE-0.128.4.md) 与 [RELEASE-POSTCHECK-2026-11-07.md](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 升级提示与未测范围

- 本版无 C++ 原生变更，升级后重启/重连 MCP 服务即可生效。
- 未测范围：未重跑 Creo 9/12.4 实机对照与全量 56 场景公开黑盒。
