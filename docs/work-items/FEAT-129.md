# FEAT-129 新增只读点在实体内与射线材料区间探测工具 `creo_probe_points`

分类：**已有修复但待验收**（0.62.0）。P1。来源：2026-12-09 Creo 10 / 0.61.6 四旋翼机身 P01 实建反馈（P1-6）。

## 设计与实现

- 新增原生编译单元 `native/point_probe.cpp`，基于 Creo SDK `ProSolidRayIntersectionCompute`（`ProSolid.h`，注意遵循官方所有权约定不释放内核复用的 `p_sel_arr`，`aperture_radius` 按像素传 `0.0`），仅保留活跃实体 body 的 `PRO_SURFACE` 交点（过滤基准面、开放面组与边重复命中）。
- 对每个查询点（最多 64 点/次）发射 3 条非轴对齐倾斜射线做奇偶穿越多数投票，输出 `inside_solid`、`on_boundary` 与 `votes`；当调用方传入可选 `direction=[dx, dy, dz]` 时，沿该方向额外返回有符号 `ray_hits_mm` 与成对 `material_intervals_mm`，一次只读调用即可定位规划切割方向上的实体材料区间。
- 接入 `native/generic_api.h`、`native/generic_dispatch.cpp`、`bridge_parts/native_build.py`、`surface_ops.py`（`ProbePointsOp`）、`schema.py`、`generic_bridge.py`（`probe_points` + `INSPECTION_ONLY_OPERATIONS`）、`server_parts/tools_inspection.py`（`creo_probe_points`，总公开工具数 120→121）与 `capabilities`。

## 验收方式与实机记录

- 单测 `tests/unit/test_bug257_feat129_creo10_feedback.py`（`ProbePointsSchemaTests`）及全量 `tools/dev_check.py`（5,210 项全过）通过；
- Creo 10（`release_numeric=42`）实机 `tools/live_tests/test_bug257_feat129_live.py` 通过：立方体内部 `(50,50,50)`、外部 `(-50,50,50)`（`material_intervals_mm=[[50.0, 150.0]]`）、边界 `(0,50,50)` 全部精准判定（job `c6e1f02c93944293931b714153c57c6d`）；`drone_body.prt.6` 副本从 `(-70,2,92)` 与 `(-254,2,92)` 沿 `+X` 探测得完全一致的实体 X 区间 `[-72.890, +69.435]` mm（job `e83bf0ec304743d99dcc00730c8f179f`）。
- 2026-12-09 WorkBuddy 黑盒（Creo 10，会话指纹 `3271497899478441180`，model `cc3b3687275a448eb35b0989a622ca4e`，job `8d11a96e55954c68b5e5d2e1cf720641`）通过：`status="measured"`、`readonly=true`、rev 不变；P0 `inside=true/[[-50,50]]`、P1 `inside=false/[[50,150]]`、P2 `on_boundary=true/[[0,100]]`。待 Creo 9/12.4 验收。
