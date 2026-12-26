# MCP_CREO_MechDog 0.120.0 版本说明

发布日期：2026-12-26 · 版本类型：MINOR · 上一版本：0.119.0

## 本版亮点（C++ 原生缺口攻克与挖掘机履带底盘第 7 节全量实机验收）

本版**包含 C++ 原生源码变更，升级后须重新编译 `creo_worker.exe`**；公开工具仍为 130 个，默认工具面维持 `compact=20`，内置种子 12 枚。本版闭环归档 `BUG-369` 并交付 `FEAT-257` 工业件实机子项，全程零手改 JSON、零 SolidWorks 调用。

1. **多环/交叠选区 `region_anchors`（`BUG-369` / `FEAT-257`）**：
   - 新增 `native/section_regions.h` 并接入 `native/ir_source_section.cpp` 与 `src/creo_mechdog/crosscad/regions.py`/`compiler.py`/`profile.py`/`exporter.py`/`analysis_doc.py`，原生输出 `point_2d_mm`、`point_3d_mm`、`boundary_clearance_mm` 与 `excluded_regions`。
   - 稳定支持大圆套五边形、交叠矩形与圆+矩形轮廓（含图元顺序交换），并对边界点、缺锚点与冲突排除项严格离线阻断。
2. **纯曲面 `quilts[]` 原生基准直出（`BUG-369` / `FEAT-257`）**：
   - 升级 `native/ir_source_export.cpp`（`exporter_version="1.3.0"`），在 `export_ir_source` 的 `baseline` 中直接聚合输出 `quilts[]`、`quilt_summary` 与面组面积/包络，不再依赖调用方额外补传 `source_inspection`。
3. **异步任务回执自带 `inertia`（`FEAT-257`）**：
   - 升级 `native/generic_inspection.cpp` 的 `inspection()` 直接输出单位密度几何惯量 `inertia`（`crosscad/baseline.py` 兼容回退），使异步 `creo_get_job` 全部 4 种视图（`full`/`compact`/`poll`/`summary`）无需补调 `creo_get_mass_properties` 即可直接收敛至 `geometry_verified`。
4. **临时副本阵列元数据采集与推断升级（`BUG-369`）**：
   - `native/ir_source_export.cpp` 在 `HistoryCopyGuard` 临时内存副本上调用 `ProPatternElemtreeCreate` 回退（避免在 Creo 10 中把方向/尺寸阵列头标为 `status=6` 未再生污染源件），同时输出旋转不变的 `vertex_centroid_mm` 与 `head_axis_ref`。
   - `src/creo_mechdog/crosscad/exporter.py` 按“权威轴引用 → 容忍单个末端裁切的直线阵列 → 顶点质心圆周回退”升级推断，变距或多处超差继续严格阻断。
5. **多环切除与多特征构件的局部孔检查误报修复（`BUG-369` / `FEAT-257`）**：
   - `src/creo_mechdog/crosscad/analysis_doc.py` 对带 `region_anchors` 的多环切除不再误生成 `hole_cylinder`（改由 `region_selection` 校验）；仅在单主平板零件上附加全局包围盒 `min_span_mm`，消除履带梁通孔被误报 `HOLE_NOT_THROUGH`。
6. **挖掘机履带底盘第 7 节全量实机验收（Creo 10.0.0.0）**：
   - 新增 `tools/live_tests/test_v0120_excavator_section7_live.py`，从源 Creo 模型只读重新导出、零手改 JSON：
     - **5/5 零件全部 `geometry_verified`**：`exc_drive_hub_04`（`vol_err=3.74e-16`）、`exc_idler_wheel`（`vol_err=5.97e-5`）、`exc_sprocket_wheel03`（`vol_err=2.31e-16`）、`exc_track_shoe05`（`vol_err=3.08e-16`）、`exc_chassis_frame`（`vol_err=2.98e-10`，532/532 面、1704/1704 边、10/10 局部检查全过）。
     - **单文件 6 文档 `exc_undercarriage_asm` 断点续建与重开核对通过**：总大小 `1,150,307 B`（远低于 16 MiB 上限），Run 1 暂停 → Run 2 续建零重复建叶，重开核对 **79/79 实例**位姿误差 `0.0 mm / 2e-6°`，总装 `volume_rel_error=3.59e-6`、`cg_err_mm=0.00827 mm`。

## 升级提示与未测范围

- **含 C++ 原生变更，升级后须执行 `python bridge.py build` 重编 `creo_worker.exe` 并重启 MCP 服务**（本机实测执行器哈希与构建证据见 [RELEASE-0.120.0.md](../validation/RELEASE-0.120.0.md)）。
- 完整验收记录与证据见 [RELEASE-0.120.0.md](../validation/RELEASE-0.120.0.md)；全量单测与 Creo 10 实机验收均已通过（以本版绑定的 `tools/test_unit.py` 报告与发布后回填为准）。
- 未测范围与已知差异：独立机器 B 跨机验证、SolidWorks 消费端互通、装配配合关系（`mates`）、其余参数联动类型扩展（拉伸深度/圆角/阵列/显式约束）以及全量 56 场景黑盒本轮未测；`exc_idler_wheel` 存在 `91/94` 面、`212/200` 边的轻度拓扑差异（不影响 5 项 `core_strict` 几何指标与 5/5 局部检查通过）。本版全程零 SolidWorks 调用。
