# MCP_CREO_MechDog 0.130.0 版本说明

上一版本：0.129.0。2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇。本次含 C++ 原生变更，已重编 `creo_worker.exe` 与常驻回调 DLL。

## Wave 1 Creo 10 回归修复（`BUG-404`–`BUG-408`、`DEV-148`、`DEV-149`）

- **`BUG-404`（P1）崩溃恢复/安全警告弹窗实时检测与提交保护**：`creo_session_status` 的 `compact`/`full` 均返回 `blocking_dialogs`（区分 `blocking`/`none`/`probe_failed`，识别 Creo 10 `HCS16139P` 无子控件 `检索` 恢复框），分离连接、回调与 UI 阻塞状态。提交新作业前实时拦截阻塞，不建作业、不调执行器、不自动点击（通道 `busy` 优先）；运行中作业查询亦透出 `blocking_dialogs` 与 `ui_blocking_hint`。
- **`BUG-405`（P1）闭合周期 B 样条 `surface_fill` 端盖修复**：`bspline_periodic.py` 将全一致正权重归一化为 `None` 并将 `1e-9 mm` 内闭合首尾点精确对齐；原生 `native/generic_api.h`、`generic_internal.h`、`generic_sketch.cpp`、`sketch_coordinates.cpp` 同步容差比较。Creo 10 实测 83 点周期三次 B 样条（默认尺寸 & 全 1 权重 `autodim`）、81 点闭合 `spline`、80 点闭合 `polyline` 全部封盖并实体化重载通过，开放轮廓按预期拒绝。
- **`BUG-406`（P2）统一 Creo 10 `surface_loft` `resident_panel` 截面/导线引用**：统一支持 `{label, open_confirmed:true}`、`{feature_id:<int|str>, open_confirmed:true}` 与数字字符串标签；`sections` 与 `guides` 共用一致的错误提示，消除被禁 `element_tree`/裸字符串误导，明确 `PRO_CURVE` 与 `PRO_FEATURE` 区别。Creo 10 六类矩阵 8 拒收（零新作业）+ 8 接受（草图/曲线各自面积完全一致）全通过。
- **`BUG-407`（P2）纯曲面模型导出 STL 前置拒绝**：Python 与原生 `write_stl()` 双层拦截无活动实体模型，返回 `STL_REQUIRES_ACTIVE_SOLID` 并引导导出 STEP 或先实体化；普通实体、带孔实体、多体及实体+曲面共存件正常导出。
- **`DEV-148`（P2）可解释的单实体判定**：保留原始体计数并新增 `inspection_summary.single_material_solid` 与 `single_material_solid_reason`（`true`/`false`/`null`），`lump_connectivity.h` 补充边端点包络采样；覆盖空体+单实体、纯曲面、双有效体、单体多块与缺失/冲突数据。
- **`BUG-408`（P3）清理临时 `.ibl` 文件过时说明**：更新能力元数据与工具描述，区分 `curve_from_points` 内存 `PRO_INTF_NEUTRAL` 直建与 `composite_curve`/`helical_sweep` 展开口径，补一致性单测。
- **`DEV-149`（P3）缩小无警告成功 `compact` 回执**：对无警告、无阻塞且全步成功的默认 `compact` 回执压缩冗余阶段耗时与静态说明（保留 `blocking_dialogs`、`single_material_solid`、作业/修订/警告/重载核验、`preview.codes`、`section_area_agreement` 及取回详情路径）。固定 8 步回执 `21,390 B → 11,414 B`（**-46.6%**）、12 步回执 `28,854 B → 15,804 B`（**-45.2%**）。

## 实机与边界说明

- 验证环境：Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（`release_numeric=42`）。
- 公开 MCP 黑盒新增 `s57`–`s61`（总 61 场景），Creo 10 实机 **5/5** 通过（`s57`/`s59`/`s60`/`s61` run `2a7356`，`s58` run `7d6e78`）。
- 未测范围：Creo 9 / Creo 12.4 未在本轮重测；`BUG-404` 真实弹窗仅覆盖 Creo 10 隔离会话崩溃恢复框与安全警告框，未覆盖所有可能的模态对话框类型。
