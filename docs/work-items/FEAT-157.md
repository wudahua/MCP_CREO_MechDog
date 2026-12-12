# FEAT-157：工程图副本导入、原生尺寸公差、形位公差框与 Ra 粗糙度标注

分类：**已有修复但待验收** · 优先级：P2 · 目标版本：0.69.0

来源：由社区网友“笑哈哈”基于公开源码 v0.64.1 提供的本地扩展（原标号 FEAT-141，经本人同意合入开源仓库；因与本仓库既有 FEAT-141 冲突故改登 FEAT-157），按本仓库基线适配并修复了 Creo 10 实机暴露的 4 项问题。

## 改动内容

1. **DRW 受管副本导入（`creo_import_drawing` / `drawing_import`）**：
   - `src/creo_mechdog/open_file.py` / `generic_bridge.py` / `native/drawing_annotations.h` / `native/drawing.cpp`：接收本机已保存的 `.drw` / `.drw.N` 绝对路径，做文件哈希与会话同名异源/未保存校验后通过 `ProMdlnameCopy` 创建受管副本，保留原图纸页、视图与模型引用，不改写源 DRW/PRT。
2. **原生尺寸公差（`creo_drawing_dimension_tolerance` / `drawing_dimension_tolerance`）**：
   - 支持按既有图纸自有尺寸 `dimension_id` 或沿零件视图边新建图纸自有尺寸（带可选 `label`）写入 `symmetric` / `plus_minus` / `limits` 公差及小数位；默认开启 `tol_display=yes`（新增可选 `enable_tol_display: bool = True` 并回传 `tolerance_display` / `tolerance_display_changed`）；当目标不是图纸自有尺寸时给出明确引导提示。
3. **原生形位公差框（`creo_drawing_gtol` / `drawing_gtol`）**：
   - 创建单行原生 GD&T 公差框（14 种特性、公差值、最多 3 基准、可选 Ø 直径符号、自由放置或零件视图边引线），写入后回读校验。
4. **原生 Ra 粗糙度符号（`creo_drawing_roughness` / `drawing_roughness`）**：
   - 调用 Creo 自带表面光洁度符号库（`Common Files/symbols/surffins/...`）插入可编辑 Ra（μm）符号，支持三种加工方式与可选边引线，写入后回读校验。
5. **回读、删除、指纹与 Creo 10 实机修复**：
   - `model_queries.py` / `native/drawing_annotations.h`：`creo_inspect_model` 新增 `drawing_dimensions`、`geometric_tolerances`、`surface_roughness` 三个回读段（带旧回执兼容投影）；
   - `schemas/drawing.py` / `server_parts/tools_drawing_edit.py` / `native/drawing.cpp`：`creo_drawing_delete` / `drawing_delete` 扩展支持 `kind="gtol"`（`ProGtolDelete`）与 `kind="roughness"`（`ProDtlsyminstDelete`）；
   - `server.py`：源码指纹列表纳入 `tools_drawing_annotations.py` 与 `native/drawing_annotations.h`；
   - **修复 1（ISO 毫米图小数逗号）**：`add_drawing_roughness` 回读校验对 `,` → `.` 归一化，修复 ISO 模板下 Creo 返回 `"0,8"` 触发误报失败；
   - **修复 2（Creo 10 空窗口/未显示依赖窗死锁）**：`choose_other_drawing_window` 跳过 `owner == nullptr` 的空基础窗，且 `ProObjectwindowMdlnameCreate` 后补齐官方要求的 `ProMdlDisplay(model)`，消除 `creo_new_drawing` 重载时 `ProMdlErase` 死锁；
   - **修复 3（热连接释放）**：`worker_daemon.py` 在工程图/恢复类冷 worker 作业前调用 `shutdown_daemon()` 释放常驻热连接；
   - **修复 4（多条无 `label` 计划校验）**：`schema.py` 计划内标签唯一性校验跳过 `label=None`。

## 能力边界

- 尺寸公差仅面向图纸自有尺寸（不修改引用的零件模型驱动尺寸）。
- 引线仅支持零件视图的边（不支持装配视图引线、多行复合公差框）。
- `geometric_tolerances` / `surface_roughness` 回读当前仅覆盖 MCP 经 aliases 创建的标注，不遍历导入图中原有的公差框/粗糙度符号。
- 基准字母仅做格式校验，不校验图中是否存在对应基准符号。

## 验证与未测范围

- 离线：`tests/unit/test_feat157_drawing_annotations.py`（7/7）、`tools/test_mcp.py --offline`（130 工具）、`tools/check_backlog_counts.py`、`tools/check_doc_links.py` 与全量 `tools/dev_check.py --work-item FEAT-157`。
- Creo 10 实机（2026-12-12，`tools/live_tests/test_feat157_drawing_annotations.py --live --part all`，证据 `build/feat157_live_evidence.json`，16 个作业全通过）：
  - **Part A（英寸 `flange.drw`，`model_id=ce30ca33…`，rev 10）**：导入（`c8c51818…`）→ 新建边尺寸+正负公差（`83e11d42…`）→ 同单修改 symmetric→limits（`a35a108b…`，回读 `+0.13/-0.06` 小数位 2）→ 垂直度 `0.04` 基准 A 带引线（`5c66a262…`）→ 位置度 `Ø0.08` 基准 A/B（`5cc3a1d3…`）→ 3 种工艺 Ra `3.2`/`1.6`/`6.3`（`770ec32a…`/`dc146fdd…`/`79a87693…`）→ 删除 gtol `position_dia`（`40dfbda4…`）与 roughness `ra_machined`（`79b4f471…`）→ 无效边拒绝并回滚（`4aa8ec90…`，`rollback_succeeded=true`）；以上 10 项写操作全部 `saved_file_reloaded_and_verified=true`，源 `flange.drw` 与 `flange.prt` SHA256 前后一致。
  - **Part B（毫米 60×40×12 块 + 新建 ISO 工程图 `e8da386e…`，rev 3）**：新建零件 + `creo_new_drawing`（`374aafee…`）→ 既有工程图视图/投影/注释/表格/改格/改注释回归（`76f10c11…`）→ 同单写毫米边尺寸 `60.0 ±0.05` + 平面度 `0.02` + `Ra 0,8` 引线（`325b9519…`）→ PDF 导出（`e5bc692e…`，产出 `f157_mm_4f3ece.pdf`），写操作全部 `saved_file_reloaded_and_verified=true`。
- 未测范围：Creo 9 / 11 / 12.4（源扩展包有 Creo 11 历史证据但不替代本仓库验证）、装配视图引线、多行复合公差框、WorkBuddy 黑盒验收。
