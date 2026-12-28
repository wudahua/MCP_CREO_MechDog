# MCP_CREO_MechDog 0.128.2 版本说明

发布日期：2026-12-28 · 版本类型：PATCH · 上一版本：0.128.1

## 本版亮点（CrossCAD-IR 跨端实机回放 3 项编译映射修复）

本版为纯 Python Patch 发布（无需重编 `creo_worker.exe`），公开工具维持 **130** 个，默认工具面维持 **`compact=20`**，内置种子 12 枚，内置工程配方 15 篇，CrossCAD Profile 保持 `1.2.0`（`crosscad-ir@v1.2.0`）与服务声明 **`"L2"`**。

1. **`BUG-389`：SolidWorks 点轴通孔补齐 `into_material=true`**
   - 在 `src/creo_mechdog/crosscad/compiler.py` 中，使 `source_cad="solidworks"` 的 `hole(point, axis, through=True)` 与 `catia` 一样设置 `into_material=True`（`creo` 来源保持 `False`），消除 `sw_plate_with_hole_fillet` 通孔朝外切空问题。
2. **`BUG-390`：`var_fillet` 3D `control_points[].point` 先建 `datum_points`**
   - 原生 `generic_round.cpp` 要求 `variable_radii[].point` 为 `ProSelection` 对象而非裸 `[x, y, z]` 坐标数组。`compiler.py` 现对每个 3D 控制点先发射 `datum_points` 操作并传入 `{"kind": "datum_point_feature", "label": ...}`，打通 `catia_block_with_var_fillet`。
3. **`BUG-391`：`kind="circle"` + `near` 边锚点转 `edge_filter`**
   - 在 `src/creo_mechdog/crosscad/refs_map.py` 中，当边锚点仅含 `near` 且 `kind="circle"` 时，映射为 `{"edge": {"kind": "edge_filter", "curve_type": "circle", "near_point_mm": ..., "expected_count": 1, "expected_count_mode": "closest", "merge_same_circle": True}}`，消除回转接缝顶点（双半圆弧+直缝线）3 边歧义，打通 `sw_revolved_flanged_shaft`。

## 实机与离线验证摘要

- Creo 10.0.0.0 跨端实机回放 **7/7** 全部 `PASS_CORE_STRICT`（6/6 全非空指标、`verify_mode="final_reload"`）：
  - `catia_bolt_circle_flange`（`v0.128.1`）：`volume_rel=9.95e-10`
  - `sw_stepped_block_with_var_fillet`（`v0.128.1`）：`volume_rel=6.59e-6`，`COG_z` 锥度方向精确吻合
  - `catia_block_with_var_fillet`（`BUG-390`）：`volume_rel=1.11e-5`
  - `sw_plate_with_hole_fillet`（`BUG-389`）：`volume_rel=3.12e-9`
  - `sw_revolved_flanged_shaft`（`BUG-391`）：`volume_rel=7.12e-10`
  - `sw_bolt_circle_surface_cut_flange`：`volume_rel=2.50e-16`
  - `sweep_non_adjacent_sketch`：`volume_rel=2.16e-16`
- 全量单元测试与发布记录见 [RELEASE-0.128.2.md](../validation/RELEASE-0.128.2.md) 与 [RELEASE-POSTCHECK-2026-11-07.md](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 升级提示与未测范围

- 本版无 C++ 原生变更，升级后只需拉取源码并重启/重连 MCP 服务即可生效。
- 未测范围：未重跑 Creo 9/12.4 实机对照与全量 56 场景公开黑盒。
