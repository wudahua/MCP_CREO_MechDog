# FEAT-134：creo_reconcile_model 新增一步 discard_new，新建失败模型无需 inspect→apply 两步

分类：**已有修复但待验收**（未排期，0.63.0 候选）。P1。

类型：功能

优先级：P1

状态：已有修复但待验收

目标版本：未排期（0.63.0 候选）

来源与关联：`20261210_CREO_0.62.2_退化圆角与放样截面匹配能力缺口.md` A3/B3/P6；关联 BUG-240（native_outcome 与恢复路线）。

分类依据：反馈给出两次 P05 失败回执（rollback 未完成、baseline=null），现已实现并有离线证据，填「已有修复但待验收」。

## 问题或目标

已证实现象：新建模型（revision 0、无 baseline）失败且回滚未完成时，`restore_baseline`/`accept_saved`/`accept_live`/`ack_no_mutation` 全部不可用，只剩 `abandon_new`，且需 inspect → apply → poll recovery 三步。

预期行为：`creo_reconcile_model(mode="inspect")` 在仅 `abandon_new` 可用的保护态下直接返回 `discard_new` 动作；`apply(action="discard_new")` 一步完成会话内模型擦除与保护释放（内部复用 abandon_new 的擦除/恢复路径），回执标注 `discarded=true`、擦除结果与恢复 job。对仍可 restore/accept 的模型不提供该动作。

## 范围

- `reconciliation_parts/actions.py`、`apply.py`、`state.py`：动作登记与执行。
- `server_parts/tools_model.py`（creo_reconcile_model 文档）与 `job_projection.py` 透出。
- 不含：已保存文件的物理删除；已有 baseline 的模型恢复语义变更。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与针对性回归 | 只有 abandon_new 可用时出现 discard_new；其它状态拒绝 |
| 本机 Creo 10 | 新建模型失败进入保护态后一次 apply | 模型从会话擦除、保护释放、后续同名新建可用；recovery 结果可轮询 |

## 实现与证据

实现：`reconciliation_parts/model.py` 登记 `discard_new`；`actions.py` 仅在新件未提交（`revision==0` 且无 `part_file`）且 `restore_baseline`/`accept_saved`/`accept_live`/`ack_no_mutation`/`ack_failure` 全部不可用时提供（`same_as="abandon_new"`）；`apply.py` 在证据校验后把 `discard_new` 归一为既有 `abandon_new` 原生擦除路径，manifest 保留 `requested_action`，journal 记录用户请求动作。

验收：`tests/unit/test_feedback1210_fixes.py::DiscardNewActionTests` 2 项通过（新件保护态同时给出 abandon_new 与 discard_new）；`test_reconciliation`/`test_reconciliation_mcp` 既有 100+ 项与 `dev_check.py`（5252 tests OK，style 0）通过。

基线：分支 `codex/20261210-feedback-batch`，基线 commit `6235e6ff7586`（提交前 dirty 39 文件；`dev_check.py` checked_source_sha256 `bea4ca13…`）；命令 `.\.venv\Scripts\python.exe tools\dev_check.py`（5252 tests OK、style 0）。

未测范围：Creo 10 实机失败新建模型的一步擦除、保护释放与后续同名新建未验（本批次未制造确定性的“回滚未完成”现场）；Creo 9/12.4 与 WorkBuddy 黑盒未验；已保存文件与有 baseline 的模型不提供该动作。
