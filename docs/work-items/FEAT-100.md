# FEAT-100：空间曲线（点列 IBL + 双投影曲线 + 曲面 UV 原型）

类型：功能

优先级：P2

分类：**已有修复但待验收**。0.53.0 交付：`creo_curve_from_points` IBL 点列建线与误差回读、`creo_curve_two_projections` 双投影关联曲线及多分支披露、`curve_from_surface_uv` 原型（离线 16 项与 Creo 10 实机 3 组全过）；剩多分支实机、WorkBuddy 黑盒。

目标版本：0.53.0（已交付）；多分支实机与 WorkBuddy 黑盒未排期

来源与关联：用户任务 2（空间曲线），参考 `native/project_curve.cpp`（[FEAT-039](FEAT-039.md)）与 `ProImportfeat.h`（`ProDatumcurveFromfileCreate`）/ `ProDtmCrv.h`（`PRO_CURVE_TYPE_TWO_PROJ`）。

## 问题或目标

1. **三维点列生成曲线（`creo_curve_from_points` / `curve_from_points`）**：接收 `[x, y, z]` 毫米点列，生成临时 `.ibl` 文件并调用 `ProDatumcurveFromfileCreate(..., PRO_INTF_IBL)` 建线，移除临时文件，逐点测量点到曲线误差（`max_point_error_mm` / `point_errors_mm`），返回可用于放样/扫描的 `curve_id`。本版交付可引用导入曲线；逐点改尺寸单列后续需求。
2. **两张草绘生成空间曲线（`creo_curve_two_projections` / `curve_two_projections`）**：输入正视与侧视两张草绘，使用 `PRO_CURVE_TYPE_TWO_PROJ` 生成关联空间曲线；若产生多分支，明确披露 `multiple_branches`、`branch_count` 与 `branches[]`。
3. **贴着曲面画线**：复用现有 `creo_project_curve` 将草绘投到单张目标面并完成一次 `creo_surface_trim`；另提供 `curve_from_surface_uv` 原型（在目标面上求 UV 对应 3D 点并导入 IBL 曲线，记录跨孔轮廓外点数与非关联边界）。

## 范围

- `native/spatial_curve.cpp` + `native/generic.cpp`
- `src/creo_mechdog/`：`surface_ops.py`、`schema.py`、`job_projection.py`、`capabilities.py`、`server.py`
- 测试：`tests/unit/test_spatial_curves.py`、`tools/live_tests/test_feat100_spatial_curves.py`

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tests/unit/test_spatial_curves.py`、`test_t01_capability_contracts.py`、`test_mcp.py --offline` | schema 校验、工具注册、文档与台账计数全过 |
| 本机 Creo 实机 | `tools/live_tests/test_feat100_spatial_curves.py --confirm-session-usable` | 非共面点列曲线误差极小、删临时文件保存重载后可放样建面；双投影曲线回投对照且改草绘后关联更新；投影曲线完成修剪及 UV 原型验证 |

## 实现与证据

- 分支：`codex/feat-100-spatial-curves`（基于 `main` `42eb4cba`）。
- **离线验证（2026-11-30）**：
  - `unittest tests.unit.test_spatial_curves tests.unit.test_t01_capability_contracts`：16 项全过（`tool_count=114`）。
  - `ruff check`、`tools/check_doc_links.py`（331 文件 / 3360 链接一致）、`tools/check_backlog_counts.py`（297 条目一致）、`tools/test_mcp.py --offline`（`tool_count=114`）全过。
  - `bridge.py build`：成功编译 `build/creo_worker.exe`。
- **实机验证（2026-11-30，Creo release 42）**：
  - 命令：`.\.venv\Scripts\python.exe tools\live_tests\test_feat100_spatial_curves.py --confirm-session-usable`（耗时 `135.3 s`，报告 `build/feat100_live_report.json`）。
  - **三维点列生成曲线**：非共面 4 点生成 `curve_id=41`（`curve_length_mm=73.7879`），`max_point_error_mm=8.70e-15`，临时 `.ibl` 移除、`saved_reloaded_after_ibl=true`，保存重开后扫描建面 `surface_area_mm2=737.8937`、`saved_reloaded_after_surface=true`。
  - **两张草绘双投影曲线**：`curve_id=87`（`branch_count=1`、`length_before_mm=66.8478`），通过 `set_sketch_dimensions` 将 `sk_side` 尺寸从 `20` 改为 `40 mm` 后，依赖该曲线的扫描面面积由 `668.4795` 关联增长至 `753.0566 mm²`，`saved_reloaded=true`。
  - **贴着曲面画线**：`creo_project_curve` 投影至 `R30` 圆柱面（`projected_curve_id=108`）并完成 `surface_trim`（面积 `2513.2741 → 1256.6371 mm²`，`trim_saved_reloaded=true`）；`curve_from_surface_uv` 原型在带孔板上报告 `outside_contour_count=3`、`max_point_error_mm=0.0`、`associative_to_parent_surface=false`。
- 未测范围：双投影多分支实机样件、WorkBuddy 黑盒验收与全量 `tools/dev_check.py`。
- **合入 `main`（2026-11-30）**：合并提交 `925bfe0d`（紧随 FEAT-099 `65d1e08a`，0.53.0 发布另行）。合并后公开工具 112→115（本项 +2），7 处单测 `tool_count` 旧值同步改为 115；两分支带入文件按本机 ruff 0.17.0 / clang-format 23.1.3 就地格式化并以独立提交入库（无行为变化）；合入后 `main` 全量 `tools/dev_check.py` 通过。
