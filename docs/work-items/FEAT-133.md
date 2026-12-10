# FEAT-133：坐标草图几何容差按输入小数位自适应，三位小数三点弧不再逐条补字段

分类：**已有修复但待验收**（未排期，0.63.0 候选）。P1。

类型：功能

优先级：P1

状态：已有修复但待验收

目标版本：未排期（0.63.0 候选）

来源与关联：`20261210_CREO_0.62.2_退化圆角与放样截面匹配能力缺口.md` A4/B1/P4；关联 BUG-262（geometry_tolerance_mm 提示）。

分类依据：反馈给出具体偏差数值与默认阈值，现已实现并有离线证据，填「已有修复但待验收」。

## 问题或目标

已证实现象：坐标草图默认几何容差 1e-5 mm。P08 三点弧使用 TXT 三位小数坐标，Creo 解出半径偏差 1.0858e-4 mm，被拒绝并要求手写 `geometry_tolerance_mm`。

预期行为：调用方未显式传 `geometry_tolerance_mm` 时，容差按输入坐标的最小小数位自适应：`tol = max(1e-5, 0.5 * 10^-d)`（d 为输入数值最少小数位，最多统计 6 位；三位小数 → 5e-4 mm）。显式传参仍优先生效；回执继续发布 `effective_tolerance_mm` 与偏差值，来源标注 `input_precision` 或 `explicit`。形状门禁仍保留，不会放过真实几何变形。

## 范围

- `native/sketch_coordinates.cpp`：默认容差推导与回执字段。
- 不含：`dimensioning='autodim'` 语义、弧圆心重定位。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与针对性回归 | 显式容差行为不变；三位小数输入通过且回执标注来源 |
| 本机 Creo 10 | 三位小数坐标三点弧草图（不传 geometry_tolerance_mm） | 草图建成、半径与输入一致；故意超差输入仍被拒绝 |

## 实现与证据

实现：`geometry_deviation.entity_input_lengths` 读取直线/圆/弧（保留 `three_points`/`start`/`end` 原始输入）/矩形/多段线/椭圆/样条/圆角矩形/槽的长度输入，`input_precision_tolerance_mm` 取最少小数位 d（夹 3–6）得 `max(1e-5, 0.5×10^-d)`；`SketchOp`/`SketchGeometryOp` 在未显式给 `geometry_tolerance_mm` 时派生并序列化 `input_precision_tolerance_mm`；`native/sketch_coordinates.cpp` 在 coordinates 模式优先采用并回执 `tolerance_source="input_precision"`，显式值仍优先。

验收（Creo 10，2026-12-10）：D 形截面三点弧（10.239/5.08、0/11.43 三位小数，未传 `geometry_tolerance_mm`）job `bafc2952…` succeeded，sketch op 的 `geometry_deviation` 报 `tolerance_source="input_precision"`、`warning_threshold_mm=5e-4`、`max_deviation_mm=1.0858e-4`、`enforced=true`、`exceeds_warning=false`，`saved_file_reloaded_and_verified=true`；同一输入显式传 `geometry_tolerance_mm=1e-5` 的 job `45dd08b0…` failed，消息报 `maximum deviation mm=1.0858e-4 ... effective_tolerance_mm=1e-05, tolerance_source=request`，证明门禁未被放宽。报告 `build/feedback1210_live/20261210T125242_5ecccdfa/report.json`；离线 `InputPrecisionToleranceTests` 5 项、`test_sketch_geometry_deviation` 26 项与 `dev_check.py`（5252 tests OK，style 0）通过。

基线：分支 `codex/20261210-feedback-batch`，基线 commit `6235e6ff7586`（提交前 dirty 39 文件；live 报告源码指纹 `928e58d6…`；worker 2026-12-10 12:45:37；命令 `.\.venv\Scripts\python.exe tools\test_feedback1210_live.py`，Creo 10 run `20261210T125242_5ecccdfa`）。

未测范围：Creo 9/12.4 与 WorkBuddy 黑盒未验，也未在实机重验。
