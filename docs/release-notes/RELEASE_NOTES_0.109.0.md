# 版本说明 v0.109.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（已重编 `creo_worker.exe`）。上一版本：0.108.0（`v0.108.0`，提交 `e5ac68c3a6bce7415343fdb9e57a693c5a8e9e70`）。

## 交付内容

完成 Phase 1 待完善能力计划，本版交付 **3** 项主干条目（`BUG-165`、`FEAT-234`、`FEAT-235`）及 CrossCAD Profile 1.1.0 剩余零件节点/反向导出收口：

- **`BUG-165` 复杂多实体 B 样条闭合增强**：
  - Python `endpoint_welding.py` 与 `static_preflight.py` 新增 `unify_bspline_shared_vertices`，支持多实体 `b_spline`↔`b_spline`/`line`/`arc` 共享顶点合并与单条 `b_spline` 自闭合（圆弧端保持圆心与半径不动），超界微缝保留并输出结构化 `skipped` 诊断；
  - 原生 `native/endpoint_weld.h` 与 `native/generic_sketch.cpp` 扩展 `PRO_2D_B_SPLINE`/`PRO_2D_SPLINE` 端点焊接、投影前共享顶点统一、`selected()` 选择支持，以及求解后开放端点自动 `PRO_CONSTRAINT_SAME_POINT` + 刚体收敛重试与 `bspline_closure_diagnostic` 诊断。
- **`FEAT-234` 24 件真实 MechDog 整机装配实机压测与热守护对账修复**：
  - 基于 `compile_assembly_fixed` + `compile_assembly_mates` 跑通 24 组件（6 零件族）总装与 12 项分阶段配合（`concentric` 4/4、`coincident` 4/4、`ext/lock` 4/4，100% 通过；总耗时 `168.899 s`，`xtop.exe` 内存增量 `+23.40 MB`，详见[压测报告](../interop/FEAT-234_ASSEMBLY_STRESS_REPORT.md)）；
  - 压测中定位并修复常驻热守护 `creo_worker.exe` 模式下 `reconciliation_parts/state.py` 将空闲守护进程误判为未停止而锁死 `reconcile` 恢复动作的状态机缺陷，完成故障注入 + `ack_no_mutation` 对账恢复 + `final_reload` 闭环验证。
- **`FEAT-235` Creo→SW 草图设计意图试点与 Profile 1.1.0 收口**：
  - 原生 `native/ir_source_section.cpp` 接入 `ProSecdimReferencesGet`/`ProSecdimLocationGet` 导出尺寸实体引用与位置，`native/ir_source_export.cpp` 补齐 `revolve.is_surface` 与 `SMT_THICKNESS`；
  - `exporter.py`/`profile.py` 导出并校验带几何漂移护栏（`1e-5 m` / `1e-4 rad`）的 `sketch.constraints[]`/`sketch.dimensions[]`（米/弧度）、图元 `eid` 与 SW `sketch_mode`（Creo 10 回环体积相对误差 `1.137e-16`）；
  - CrossCAD C1 自动编译新增 `helix`（`curve_from_points` 及下游 `sweep(path=helix, circular_diameter)` → `helical_sweep`）与 `curve_pattern`（→ `curve_array_extrude`），总数由 30/36 提升至 **32/36**，并补齐 `surface_revolve`/`sheet_metal`/`surface_fill` 反向导出；`mirror_body`/`hem`/偏心 `loft`/D7 多轴旋转保持明确 Fail-Closed GAP。

## 已知边界与未测范围

- `mirror_body`（`GAP_EXT_PRECONDITION_FAILED`）、`hem`（`GAP_UNSUPPORTED_NODE_V1`）、偏心/多截面 `loft` 及 D7 `move_copy_body` 多轴旋转继续保持 Fail-Closed，等待后续内核标定；
- 本机 Creo 10.0.0.0 已完成全套实机验收，Creo 12.4/9/13 实机与全部 `tools/blackbox` 场景未在本版重跑。升级后请重启 MCP 服务并重连 Creo 以加载新 `creo_worker.exe`。

## 相关文档

- [功能能力地图](../CAPABILITY_MATRIX.md) · [FEAT-234 压测报告](../interop/FEAT-234_ASSEMBLY_STRESS_REPORT.md)
- [主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md)
- [发布记录](../validation/RELEASE-0.109.0.md) · [上一版版本说明](RELEASE_NOTES_0.108.0.md)
