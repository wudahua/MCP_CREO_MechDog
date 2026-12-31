# FEAT-282：原生曲面定点/射线求值、装配最小间隙防浮空与局部特写预览

类型：功能
优先级：P1
状态：待合入发版（独立分支实机验收通过）
目标版本：0.144.0
来源与关联：承接 [FEAT-281](FEAT-281_MATERIAL_FINISH_AND_PS5_V5.md)（PS5 V5.1）与 [功能能力地图](../CAPABILITY_MATRIX.md)；属于 PS5 V6 双轨演进方案 2 · 阶段 A。

## 问题与目标

1. 曲面贴合建模（如手柄按键沉孔与键帽姿态）此前依赖 Python 手写近似高度公式，无法直接向 Creo 内核查询真实曲面/面组的精确点坐标、单位法向、局部切向标架与最小曲率半径。
2. `creo_check_interference` 只能检出穿模干涉（体积 > 0），无法检出“浮空/离得太远”的装配贴合缺陷。
3. JPEG 预览导出默认全图留白偏大，缺少按 3D 区域或组件子集拉近拍特写并无损恢复视图的能力。

## 范围与交付

- [x] **能力 A1（曲面定点/射线求值与局部标架，只读）**：扩展 `creo_inspect_surface_quality` / `native/surface_quality.cpp` 与 `native/surface_quality_core.h`，支持实体面与面组 Quilt 的射线 `(origin, direction)` 与目标点最近投影求值，返回 `hit`、`surface_id`、`uv`、`point_mm`、`normal`、`tangent_u`、`tangent_v`、`min_curvature_radius_mm`；未命中或歧义严格 Fail-Closed 返回 `hit=false` 与 `reason`（`no_hit` / `ambiguous_hit`）。
- [x] **能力 A2（装配配对最小间隙防浮空，只读）**：扩展 `creo_check_interference` / `native/assembly_constraints.cpp`，支持按组件对实测最小欧氏距离 `min_distance_mm` 及最近点坐标，并按期望区间输出 `clearance_status`（`ok` / `too_close` / `floating_gap`），严格保持只读修订号不变。
- [x] **能力 A3（JPEG 预览局部聚焦取景）**：扩展 `jpeg_options`（`focus_box_mm` / `focus_components` / `padding_ratio`）与 `native/preview.h`，支持局部特写取景并在导出后以纯旋转矩阵恢复会话视图并回读校验 `view_restored=true`。
- [x] **PS5 V5.2 法向贴合验证**：新增 [v52_fit_check.py](../../examples/ps5_dualsense/v52_fit_check.py)（基于独立托管的 V5.1 开孔前白壳与已完成黑芯副本复验），用实测曲面法向标架重做 10 枚正面按键倾斜沉孔与键帽姿态，并对 14 对部件自动运行“零干涉 + 零浮空（0.10–0.60 mm）”矩阵检查与 3 视角聚焦特写导出。

## 验收与实机证据（Creo 10.0.0.0，release_numeric=42）

- **开发基线与隔离**：独立工作树 `D:\my\mcp-worktrees\feat-282-surface-eval-clearance`，分支 `codex/feat-282-surface-eval-clearance`（基线 `75fbe5f9` / `v0.143.0`）。
- **原生构建**：重编 `creo_worker.exe`（`worker_sha256 = ac298cb820dfb1c779570cff7bd37269c0e5d35804c0d221d7525639ff9d3472`），未改动常驻回调 DLL。
- **独立解析试件精度与负例**（`build/feat282_analytic.json`）：
  - 圆柱试件 `12bf5eba2d0649c08af7f2ffcc94e301`、装配试件 `e684276be5ce4b95b908ab2c222c255b`；
  - 曲面求值 `7effade1eacd49568fada6af4831a74a`：顶面命中 `[0, 0, 10]` 法向 `[0, 0, 1]`、圆柱面命中 `[3, 4, 5]` 法向 `[0.6, 0.8, 0]` 与 `min_curvature_radius_mm=5.0`，漏射返回 `no_hit`、等距歧义返回 `ambiguous_hit`；
  - 间隙检查 `f83c0ba10b2f4f2da1fe5a9af77f63b6`：精确测得 `left<->middle = 0.250000 mm`（`too_close`）、`middle<->right = 0.000000 mm`（穿透干涉 1 对）、`left<->right = 8.000000 mm`（`floating_gap`）。
- **PS5 V5.2 实机贴合与 14 对零干涉/零浮空验证**：
  - 白壳实测标架 `9cde7b7a70db4a77a44620f247ee2bae`（`13/13` 命中，其中圆圈键外法向偏竖直约 38°）；面组 Quilt 实测 `3234354a496b47d79f636334e20fbeac`（`2/2` 命中）。
  - 23 件完整实体总装（`model_id = ba85b2be190941a4b805ae6efee2f74c`，`revision = 3`）复验 `bd2f04465af147a4b3c8ba663ec02697`：`ProFit` 精确干涉 **0 对**（`0.0 mm³`）；10 枚正面键与 `L1/R1` 最小间隙 `0.299993–0.300000 mm`、`L2/R2` 最小间隙 `0.500000 mm`，14/14 全部 `status="ok"`。
- **局部聚焦特写预览（`shaded_with_reflection`，均 `focus_applied=true` 且 `view_restored=true`）**：
  - 全机聚焦轴测：`835fefde7f15422892e85048c01f4c90`（`effective_zoom=3.372`）
  - 动作键特写：`b73bd20b8f2444448f07e965da413c79`（`effective_zoom=11.691`，目视确认 `△○×□` 按局部曲面法向嵌合均匀、无浮空）
  - 十字键特写：`d43cbfa7a5f040758911d8acd6aaa051`（`effective_zoom=11.702`，目视确认 4 枚分体箭头键齐平嵌合、无错位无浮空）

## 升级说明与未测范围

- 含 C++ 原生变更（`native/surface_quality.cpp`、`native/surface_quality_core.h`、`native/point_probe.cpp`、`native/assembly_constraints.cpp`、`native/preview.h`、`native/generic_dispatch.cpp`），合入发版后须重编 `creo_worker.exe`，无需重编常驻回调 DLL。
- 未测范围：未在 Creo 9 / 12.4 重复实机验证；尚未在主检出合入或跑全量 6700+ 单测（留待合入 `main` 发版前执行）；V6 斜截面饱满握把与母曲面分壳留待阶段 B。
