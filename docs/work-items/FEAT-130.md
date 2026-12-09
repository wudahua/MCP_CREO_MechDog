# FEAT-130：round/chamfer 逐边降级模式（skip_failed），整单失败变部分成功+失败清单

分类：**已有修复但待验收**（0.62.2）。P1。

类型：功能

优先级：P1

状态：已有修复但待验收

目标版本：0.62.2

来源与关联：`2026-12-09-CREO-0.62.1-已有零件放样不可用与边选择歧义即失败.md` P1-b 建议 2；关联 BUG-263、BUG-264。

分类依据：反馈明确要求，方案已与需求方确认（默认关、显式开启；跳过后作业仍算成功并标注），填「开发中」。

## 问题或目标

现状：round/chamfer 多条 reference 中任意一条原生失败 → 整单失败、整批回滚。反馈场景（P01 四凹角大圆角、P05 四组根部圆角）因此全部放弃。

目标：round/chamfer op 新增 `on_reference_failure: "fail_all"(默认) | "skip_failed"`。`skip_failed` 时逐条（或逐小批）尝试，成功的保留，失败的跳过并记入回执失败清单；作业整体仍成功，但回执标注降级发生（含 `succeeded_edge_ids` / `failed`（含 per-edge 诊断）/ `skipped_count`），`isError=false` 且附带醒目降级说明，防止调用方误以为全量建成。

## 范围

- `schemas/solid.py` RoundOp/ChamferOp 新增字段；`tools_sketch_solid.py` 注解与文档；`native/generic_round.cpp` 执行语义（single_feature 与 sequential 两种 reference_mode 下的降级策略）。
- 回执契约新增字段经 `job_projection.py`/compact 通道透出。
- 不含：edge_filter 语义（BUG-263）、失败原因诊断增强（BUG-264）；跨 op 的降级（仅单 op 内 references）。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与针对性单测 | 默认 fail_all 行为不变；skip_failed 离线校验与回执契约字段通过 |
| 本机 Creo 10 | 含 2 可倒 + 2 不可倒边的 round，`on_reference_failure="skip_failed"` | 2 条建成、2 条入失败清单，模型可保存重载，回执含降级标注；对照默认模式整单回滚 |

## 实现与证据

实现：round/chamfer op 新增 `on_reference_failure: "fail_all"（默认，行为不变）| "skip_failed"`；skip_failed 下逐条尝试、失败跳过，作业整体成功并标注降级——回执 op 级 `degraded=true`、`skipped_reference_count`、`failed_references`（含逐条失败位置与原因）；`schemas/solid.py` 校验、`server_parts/tools_sketch_solid.py` 注解与文档、`native/generic_round.cpp` 执行语义同步。变更：提交 `36e5b2cd`（单测与 BUG-265 共用）。

验收：

- Windows / Python：round/chamfer 接受 `skip_failed`、`fail_all`，其他值拒绝（单测）；全量 `tools/test_unit.py` 5,222 项通过（`1630bf5d` 树）。
- 本机 Creo 10（live 脚本步骤 5/6 对照）：同场景默认模式整单失败回滚；`skip_failed` 建成 2 条边、跳过 1 条，`degraded=true`、`skipped_reference_count=1`、`failed_references` 1 条，`saved_file_reloaded_and_verified=true`。
- 未测范围：≥2 条跳过的多失败场景未实机触发；chamfer 的 skip_failed 未实机触发（实机仅验 round，chamfer 共用同一原生路径）；Creo 9/12.4 未验；WorkBuddy 黑盒未做。
