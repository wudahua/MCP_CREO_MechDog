# FEAT-099：查边与接缝体检（开放边方向 + 双边接缝 + 面光顺）

类型：功能

优先级：P2

分类：**已有修复但待验收**。0.53.0 交付：开放边方向 / 双边接缝 / 面光顺体检（`surface_quality` 回执，`inspect_page` 分页时输出 `surface_quality_summary`）、Creo 10 实机三组夹具与离线回归。0.58.0 交付双向采样 G1 判定和历史回执重放。剩 WorkBuddy 黑盒与 Creo 9/12.4。

目标版本：0.53.0（曲面体检）；0.58.0（采样 G1）；WorkBuddy 黑盒复测未排期

来源与关联：用户任务 1（查边与接缝体检），复用 `native/surface_group.cpp`（[FEAT-039](FEAT-039.md) / [FEAT-065](FEAT-065.md)）与 `native/surface_curvature.cpp`（DEV-074/H08）。

## 问题或目标

1. 扩展 `creo_measure_surface_group` 的 `group.open_edge_records`：沿用已有 `edge_id`、`surface_id`、`quilt_id`，补充边中点 `midpoint_mm`、该点面法向 `normal` 及“从边往面里走”的单位向量 `inward_direction`。
2. 新增只读 MCP 工具 `creo_inspect_surface_quality`（`op="surface_quality_inspect"`）：
   - 第一版接收两条明确指定的开放边 `{kind:"edge",id:N}`，沿两条边双向采样，返回 `max_gap_mm`、`max_normal_angle_deg`、最坏位置（`worst_gap_mm` / `worst_angle`）、有效采样数与实际覆盖范围（`coverage[].ranges` / `covered_length_mm`）。
   - 支持单张面光顺检查（`faces: [{kind:"surface",id:N}]`）：在面上分布 UV 采样点并检查相邻采样点主曲率跳变，同时用绝对阈值与中位跳变倍数过滤正常弯曲（平面、均匀圆柱面、缓变抛物柱面），只标出曲率突变热点（`hotspots`）。

## 范围

- `native/surface_quality_core.h`：无 Toolkit 依赖的几何算法核（`edge_frame`、`inspect_edge_pair`、`inspect_smoothness`）。
- `native/surface_quality_toolkit.h`：Creo TOOLKIT `ProEdge` / `ProSurface` 适配器。
- `native/surface_group.cpp`：开放边记录追加 `midpoint_mm`、`normal`、`inward_direction`（仅 `with_open_edge_records=true` 路径）。
- `native/surface_quality.cpp` + `native/generic.cpp`：接入 `surface_quality_inspect` 只读操作。
- `src/creo_mechdog/`：`surface_ops.py`、`schema.py`、`operation_results.py`、`job_projection.py`、`capabilities.py`、`generic_bridge.py`、`server.py`。
- 离线单测：`tests/native/test_surface_quality_core.cpp`、`tests/unit/test_surface_quality_inspect.py`、`tests/unit/test_surface_group_open_edges.py`。

2026-12-03 离线补充：在既有双边接缝回执中判定整条接缝采样 G1，验证双向覆盖、间隙、最差折角、数据不足及旧回执重放。通过公开回执投影和离线 CLI 复用同一算法，使用已保存的典型样件验收。

### 2026-12-03 整条接缝的采样 G1 离线验收

- 受测分支 `codex/FEAT-099-offline-seam-g1` 基于 `main@21593418`，版本 0.55.1。工具和 CLI 均返回采样结论、原因及有明细时每条边的首个未测全位置。[回执与运行方法](../REFERENCE_SYNTAX.md#双边接缝的采样-g1)
- 用 MSVC C++17 编译运行 `tests/native/test_surface_quality_core.cpp`，解析几何用例全部通过。将其中两块共面、边方向相反的板生成的 66 个采样站送入 CLI，最大折角 0°、最大间隙 1.13×10⁻¹¹ mm，结果为 `passed`。
- 四份历史原生回执经 Python 及 MCP 工具读数路径离线回放（作业提交用本地夹具替代）。0.5 mm 间隙、30° 折角和只配对 26/66 站的局部重合均为 `failed`。贴合样件 66 站全部配对，但只有 62 站取得角度，返回 `incomplete`。摘要与明细各四次结果一致。来源作业 ID 和 SHA256 保存在本机 `build/feat099_g1_replay.json`。
- Windows / Python 3.12.10，`.venv/Scripts/python.exe tools/dev_check.py --work-item FEAT-099` 在 `3f1d6987060a5c0e303782fc2b64de98e79f3e45`、`dirty=false` 上通过。4854 项单测含 15 项跳过，失败 0、错误 0。三项离线验收全部通过。门禁源码 SHA256 为 `225e9def815dabcf267e48f44dc4dad512ab042639925dbf55c5ee2aa34d8a42`，单测源码指纹为 `fc96d9fb12009ff34ed132428c70b005d1be7f2b73f7986bb87114a572bc5384`。报告为 `build/feat099_g1_development_check.json` 与 `build/feat099_g1_unit_test_report.json`。本轮未启动 Creo，未做新的实机或 WorkBuddy 黑盒验收。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / C++17 离线核 | `tests/native/test_surface_quality_core.cpp` | 矩形板/带孔板（含顺逆时针孔边）、贴合/渐变缝隙/渐变折角/局部重合/远离双边、平面/圆柱/缓变曲面/局部高斯波纹全部通过 |
| Windows / Python | `tools/dev_check.py` 与 `tests/unit/test_surface_quality_inspect.py` | 校验、投影、预算裁剪、能力登记与 MCP 工具列表全部通过 |
| 本机 Creo 12.4 / 匹配 SDK | `tools/live_tests/test_feat099_surface_quality.py --confirm-session-usable` | 矩形板/带孔板开放边方向、贴合/0.5 mm 缝隙/30° 折角/局部重合双边、平面/R20 圆柱/局部波纹面实机全过 |

## 实现与证据

- 分支：`codex/feat-099-surface-quality`（基于 `main` `702cef03`，独立工作树 `D:\my\wt-surface-quality`，未改动主工作树 `D:\my\MCP_CREO_MechDog`）。
- 离线验证（2026-11-30）：
  - `tests/native/test_surface_quality_core.cpp`：`cl /nologo /std:c++17 /EHsc /utf-8` 编译并运行通过（`surface quality core: all checks passed`）。
  - `unittest tests.unit.test_surface_quality_inspect tests.unit.test_surface_group_open_edges tests.unit.test_t01_capability_contracts`：41 项全过（含 `test_surface_group_open_edges.cpp` 独立编译运行与 `test_surface_quality_core.cpp` 编译运行）。
  - `ruff check`：修改及新增 Python 文件全部通过。
  - `tools/check_doc_links.py`（328 文件、3325 链接 `consistent: true`）与 `tools/check_backlog_counts.py`（294 条目 `consistent: true`）全部通过。
  - `bridge.py build`：匹配本地 Creo SDK 编译 `build\creo_worker.exe` 通过。
- **实机验证（2026-11-30，Creo release 42，分支 `codex/feat-099-surface-quality`）**：
  - 命令：`.\.venv\Scripts\python.exe tools\live_tests\test_feat099_surface_quality.py --confirm-session-usable`（耗时 `281.11 s`，报告 `build/feat099_live_report.json`）。
  - **开放边方向**：100×60 矩形板 4 边与 R10 中心孔板（`saved_file_reloaded_and_verified=true`）实测通过；孔边两半圆中点 `[40,30,0]` / `[60,30,0]` 的 `inward_direction` 分别为 `[-1,0,0]` / `[1,0,0]`，均背离孔心指向板材。
  - **双边接缝体检**：贴合组 `state="joined"`（`max_gap_mm=1.13e-11`、`max_normal_angle_deg=0.0`、`paired_samples=66`）；0.5 mm 缝隙组 `state="gap"`（`max_gap_mm=0.5000000000000001`、`worst_gap_mm.midpoint_mm=[46.875,0.25,0.0]`）；30° 折角组 `state="crease"`（`max_normal_angle_deg=29.999999999999993`、`worst_angle.midpoint_mm=[48.4375,0.0,0.0]`）；局部重合组 `paired_samples=26`、`covered_length_mm=18.75`（`coverage_ratio=0.375`）。
  - **整面光顺检查**：平面 `smooth=true`（`flagged_pairs=0`、`max_abs_curvature_per_mm=0.0`）；R20 圆柱面 `smooth=true`（`flagged_pairs=0`、`max_abs_curvature_per_mm=0.05`）；x=50 局部波纹面 `smooth=false`（`flagged_pairs=300`、`max_jump_per_mm=0.0728`，最坏热点 `[50.48,0.74,18.4]`）。
- 未测范围：WorkBuddy 黑盒验收与 `tools/dev_check.py` 全量单测（已跑定向 41 项、doc/backlog 校验、MCP 离线与 `bridge.py build`）。
- **合入 `main`（2026-11-30）**：合并提交 `65d1e08a`（与 FEAT-100 同批合入，0.53.0 发布另行）。合并后公开工具 112→115（本项 +1），7 处单测 `tool_count` 旧值同步改为 115；两分支带入文件按本机 ruff 0.17.0 / clang-format 23.1.3 就地格式化并以独立提交入库（无行为变化）；合入后 `main` 全量 `tools/dev_check.py` 通过。
