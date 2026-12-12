# MCP_CREO_MechDog 0.69.0 版本说明

2026-12-12 MINOR · 公开工具 **130** · 内置种子 **12** 枚 · 上一版本：0.68.0。

本版交付**工程图原生标注四项工具**（由社区网友“笑哈哈”贡献并经 Creo 10 实机适配与增强）以及**两轮跨软件实建反馈修复与建模能力增强**（特征局部包围盒与 Body 标签、样条向心插值与防漂移、切轮廓外原生语义、全边/排除相切边选择、跨闭环相交与椭圆面积分析）。

## 一、工程图副本导入与原生公差/粗糙度标注（[FEAT-157](../work-items/FEAT-157.md)）

- **新增 4 个公开工具（公开工具 126 → 130）**：
  - `creo_import_drawing`：从本机已保存的 `.drw` / `.drw.N` 创建受管副本，保留原图纸页、视图与模型引用，通过文件哈希与会话同名异源/未保存校验，绝不改写源 DRW/PRT；
  - `creo_drawing_dimension_tolerance`：对图纸自有尺寸或沿零件视图边新建的图纸自有尺寸写入 `symmetric` / `plus_minus` / `limits` 公差与小数位，支持可选 `label` 与 `enable_tol_display`（默认开启并回报 `tolerance_display_changed`）；
  - `creo_drawing_gtol`：创建可编辑单行原生形位公差框（14 种特性、公差值、最多 3 基准、可选 Ø 符号与零件视图边引线）；
  - `creo_drawing_roughness`：调用 Creo 自带表面光洁度符号库（`Common Files/symbols/surffins/...`）插入可编辑 Ra（μm）符号，支持三种加工方式与可选边引线。
- **回读、删除与 Creo 10 稳定性修复**：
  - `creo_inspect_model` 新增 `drawing_dimensions`、`geometric_tolerances`、`surface_roughness` 三个回读段；
  - `creo_drawing_delete` 扩展支持删除 `gtol`（`ProGtolDelete`）与 `roughness`（`ProDtlsyminstDelete`）；
  - 修复 ISO 毫米工程图粗糙度小数逗号回读（`"0,8"`）、Creo 10 空窗/未显示依赖窗擦除死锁（跳过空窗 + `ProMdlDisplay`），以及冷工程图作业前释放常驻热连接（`worker_daemon.shutdown_daemon()`）。

## 二、草图样条与高精度弧防漂移、切轮廓外与全边选择（[BUG-278](../work-items/BUG-278.md)、[FEAT-156](../work-items/FEAT-156.md)）

- **样条与高精度弧修复**：修复样条预检伪自交（真向心 Catmull-Rom）、修复样条与 `b_spline.through_points` 0.683 mm 漂移（`ProSectionSolveRigid` + `auto` 路由 `coordinates`，实测漂移降至 `5.68e-14 mm`）、修复 `arc_reseat` 等距半径差与 6 位小数弧刚体求解容差、补齐 `round` 单特征降级回执与 `compact` ΔV 透出。
- **建模能力增强**：`b_spline.through_points` 默认向心参数化并回传 `bspline_fit` / `bspline_fairness`；`extrude(mode="cut")` 新增原生 `cut_side="outside"` / `keep="inside"` 与 `material_area_basis`；`edge_filter` 支持 `expected_count="all"` 与 `exclude_tangent_edges`；镜像能力声明 `feature_level_mirror=false` 与 `mirror_expanded`；`ARC_MAJOR_SWEEP` 新增 `severity` 与 `suggested_fix`。

## 三、特征局部包围盒、Body 稳定标签与草图诊断增强（[FEAT-155](../work-items/FEAT-155.md)、[BUG-277](../work-items/BUG-277.md)）

- 新增特征局部包围盒（`feature_extent_mm` / `include_extent` / `bounding_box_extremes.feature_label`）、Body 稳定标签引用（`body_labels` / `{kind:"body", label}`）、`sketch.plane` 裸 datum 归一化、`expansion_map` 与 `sections=["failure"]`。
- 新增跨闭环草图相交检测 `SKETCH_CONTOUR_INTERSECTION`、椭圆闭式面积与轮廓分析（`area_status="complete"`）、开放轮廓 `min_open_gap_mm` / `snap_endpoints` 提示及 `source_changed_since_startup` 顶层告警。

## 四、验收摘要与未测范围

- **Creo 10.0.0.0（release 42）实机验收**：
  - 工程图标注 16 作业全通过（英寸法兰导入/尺寸公差/垂直度/位置度/3 种 Ra/删除 gtol 与 roughness/无效边回滚 + 源 DRW/PRT SHA256 不变；毫米 60×40×12 块新建 ISO 工程图 + 既有视图/投影/注释/表格/PDF 回归 + `60.0 ±0.05` / 平面度 `0.02` / `Ra 0,8`），写操作全部 `saved_file_reloaded_and_verified=true`；
  - 样条向心插值（漂移 `5.68e-14 mm`）、`cut_side="outside"`（剩余体积 `4000.000 mm³`）、`edge_filter(expected_count="all", exclude_tangent_edges=true)`（15→13 边）、特征局部包围盒、Body 标签、椭圆面积与跨闭环相交均通过 Creo 10 实机验收并重载通过。
- **离线门禁**：全量单元测试（5,390 项通过，14 项跳过，0 失败）、风格基线（0 lint / 0 unformatted）、离线 MCP（130 工具）/更新/对账验收、台账与文档链接门禁全通过。
- **未测范围**：Creo 9 / 11 / 12.4 实机、装配视图引线、多行复合公差框与 WorkBuddy 黑盒验收。详情见 [发布记录 v0.69.0](../validation/RELEASE-0.69.0.md)。

## 五、升级提示

本版更新了 `native/drawing.cpp`、`native/drawing_annotations.h`、`native/generic_round.cpp`、`native/generic_sketch.cpp`、`native/generic_solid.cpp`、`native/geometry_selectors.cpp` 与 `native/sketch_coordinates.cpp`，升级后需运行 `python bridge.py build` 重新编译 `creo_worker.exe` 并重启 MCP 服务；常驻回调与 loader DLL 无变更，无需重新注册。
