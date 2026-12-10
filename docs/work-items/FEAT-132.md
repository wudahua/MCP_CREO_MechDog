# FEAT-132：geometry_selector 圆边新增 circle_policy=largest_arc，被打断的整圆可直接取最长弧

分类：**已有修复但待验收**（未排期，0.63.0 候选）。P1。

类型：功能

优先级：P1

状态：已有修复但待验收

目标版本：未排期（0.63.0 候选）

来源与关联：`20261210_CREO_0.62.2_退化圆角与放样截面匹配能力缺口.md` A6/P5；关联 BUG-232（full_circle 严格校验）。

分类依据：反馈带实机 job 与原始错误，现已实现并有离线证据，填「已有修复但待验收」。

## 问题或目标

已证实现象：P01 盘缘 R12.7 的整圆被臂端锥管打断 28°，`full_circle=true` 报 `found only partial arc(s) (ids 345, total_sweep_deg=331.93 …)` 并拒绝；调用方只能人工在圆周上另找点。

预期行为：circular edge selector 新增 `circle_policy: "largest_arc"`（仅在 `full_circle=true` 时有效）：当同一圆被裁剪/打断、总包角 < 359° 时，选择包角最大的弧并回执 `circle_policy`、`selected_sweep_deg`、`total_sweep_deg`、`total_length_mm`；不传 `circle_policy` 时保持 BUG-232 的严格拒绝。`union`（多段弧合并为一条边）不在本次范围，登记为后续。

## 范围

- `geometry_selectors.py`：selector 形状校验与文档。
- `native/geometry_selectors.cpp`：partial arc 选择与诊断。
- `capabilities_parts/data.py` / `docs/REFERENCE_SYNTAX.md`：用法示例。
- 不含：`union` 多弧返回、`exclude_sweep_deg`。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与针对性回归 | 未传 circle_policy 仍拒绝 partial circle；largest_arc 通过且诊断字段完整 |
| 本机 Creo 10 | 对被打断的盘缘圆用 `full_circle=true, circle_policy="largest_arc"` 建 R12.7 | 命中 331.93° 弧、特征建成、保存重载通过 |

## 实现与证据

实现：`geometry_selectors.validate_geometry_selector` 接受 `circle_policy`（仅 `full_circle=true`，取值 `strict`/`largest_arc`）；`native/geometry_selectors.cpp` 在 partial 圆拒绝分支前按 `sweep_deg` 选最大弧并返回 `selected_sweep_deg`/`selected_length_mm`/`total_sweep_deg`/`total_length_mm`/`partial_circle="interrupted"`；不传策略仍走 BUG-232 拒绝。

验收（Creo 10，2026-12-10）：R10 盘缘被 23° 缺口打断，inspection 量得两段弧 id 155/154、总包角 336.926°。未传 `circle_policy` 时 job `6ab7027d…` failed，消息为 `found only partial arc(s) ... total_sweep_deg=336.93`（严格拒绝保持）；传 `full_circle=true, circle_policy="largest_arc"` 后 job `ca425596…` succeeded，`geometry_selector_resolution` 回执 `circle_policy="largest_arc"`、`partial_circle="interrupted"`、`matched_geometry_id=154`、`selected_sweep_deg=168.463`、`total_sweep_deg=336.926`，R1 圆角建成，体积 3132.934→3120.479 mm³，`saved_file_reloaded_and_verified=true`。报告 `build/feedback1210_live/20261210T125242_5ecccdfa/report.json`；离线 `CirclePolicyTests` 与 `dev_check.py`（5252 tests OK，style 0）通过。

基线：分支 `codex/20261210-feedback-batch`，基线 commit `6235e6ff7586`（提交前 dirty 39 文件；live 报告源码指纹 `928e58d6…`；worker 2026-12-10 12:45:37；命令 `.\.venv\Scripts\python.exe tools\test_feedback1210_live.py`，Creo 10 run `20261210T125242_5ecccdfa`）。

未测范围：原反馈 R12.7/331.93° 盘缘与原始模型未验（本机用 336.93° 打断圆类比）；`union` 多弧合并与 `exclude_sweep_deg` 未实现；Creo 9/12.4 与 WorkBuddy 黑盒未验。
