# FEAT-122　可恢复地归档已被取代的托管模型

**分类：已有修复但待验收**（目标版本：0.60.0）

优先级 P2 · 状态 已交付首期归档/恢复（2026-12-05，随 0.60.0 发布） · 目标版本 0.60.0 · 来源为 Spider Bot 反馈 §5 · [六项反馈修复顺序](BUG-242.md)

P11 试建后两个健康、有实体的版本都出现在默认模型列表，用户需要能找到采用件，并追溯曾参与装配的旧件。当前的 `reconcile_model` 处理异常模型恢复，`erase_session_models` 处理会话对象；0.59.0 的 `allow_empty_managed` 面向空残留。为已保存的健康模型规划独立的归档标记，与运行状态和几何 revision 分开存储。旧登记缺此字段时按可见处理。

**首期方案。** 按稳定 `model_id` 归档和恢复。默认列表沿用现有状态筛选并排除归档项，显式查询可列出归档项，按 ID 可读历史。已有装配保有源 ID 和引用，历史作业可追溯。接口实现前核定已有引用的显示方式、新装配选择归档件的拒绝提示以及分页游标失效条件。物理删除和磁盘改名另行评估。

| 验收用例 | 可判断的结果 |
| --- | --- |
| 两个近似名称的已保存件，把旧件归档两次并重启服务 | 默认列表只出现采用件，归档查询只返回一个旧件；恢复两次也只出现一条登记。 |
| 归档前建一份引用旧件的装配，归档后重载装配并尝试新增引用 | 原实例的源 ID、特征 ID 和变换一致；新选择明确提示归档状态和恢复入口。 |
| 重复或并发请求、过期 revision、模型有活跃作业或处于恢复保护 | 变更原子且幂等；有冲突或保护时拒绝，保留原登记和恢复依据。 |
| 归档和恢复前后核对保存文件、路径、revision 与列表分页 | 文件 SHA256、路径与几何 revision 一致；旧游标能识别可见性变化，恢复后仍可按原 ID 查件。 |

开发先用隔离注册表覆盖旧数据与部分失败，再用专用测试模型验已有装配重载。当前仅登记方案，未对任何模型执行归档或清理。

## 交付（2026-12-05）

**实现。** 新增 [model_archive.py](../../src/creo_mechdog/model_archive.py) 与 `creo_set_model_archived(model_id, archived=True, expected_revision=None, reason=None)`。归档只写 `archived`、`archived_at`、`archive_reason`、`restored_at` 和至多 10 条的 `archive_history`，不改 `status`、`revision`、`part_file`、`part_sha256`。归档/恢复用共享 `toolkit.lock` 串行；有活跃作业、`recovery_pending`、`unknown`/`recovering` 等未验证状态时拒绝；仅健康且登记了存在文件与 64 位 SHA256 的 `ready` 模型可归档。相同状态的重复请求返回 `changed=false`；真正变更先校验 `expected_revision`，过期即拒绝且登记不变。

**列表与引用。** `creo_list_models` 默认排除归档项；`status='archived'` 只列归档项；`include_archived=true` 混排。状态视图和摘要都带 `archived/archived_at/archive_reason/restored_at`；旧记录缺字段按可见处理。分页游标身份包含归档过滤与模型列表指纹，归档/恢复会使旧游标要求重开。`inspect_model` 仍按稳定 `model_id` 读取归档项。新增装配选择归档件时在提交前拒绝，给出 `creo_set_model_archived(..., archived=False)` 恢复入口；同一装配中已绑定同源组件的标签继续放行（重载），见 [模型摘要](../../src/creo_mechdog/model_queries.py) 与 [装配准入](../../src/creo_mechdog/generic_bridge.py)。

**离线验收。** [test_feat122_model_archive.py](../../tests/unit/test_feat122_model_archive.py) 9 项：默认隐藏/显式列出/恢复；幂等；过期 revision；活跃作业与恢复保护；未验证文件与状态；旧记录缺字段可见；可见性变化使旧游标失效；新引用拒绝而已绑定标签放行。`tools/dev_check.py` 通过（`success=true`，`unit_tests=passed`，lint 0 / unformatted 0，726 Python / 79 C++）。

**实机验收（Creo 10.0.0.0，0.59.0 源码加本分支）。** 驱动 [test_feat122_archive_live.py](../../tools/live_tests/test_feat122_archive_live.py)，报告 `build/feat122_archive_live/20261206T010049_0eb8e3d3/report.json`，实测 `dirty=true`，源码提交 `7781e04d`，交付提交 `388d56e8`，worker SHA256 `b0f689f566a2645717320965ce6d102cdb4affd28179e454cf2be08b75ff0806`，Windows AMD64 + Python 3.12.10。

- 两个近似名称的已保存件：旧件 `d1f14032…`（`feat122_old_0a1181`，revision 1）、采用件 `7ce31991…`；默认列表只含采用件，`status="archived"` 只返回旧件，`include_archived=true` 混排。
- 归档前装配 `b2c132d8…` 已引用旧件：实例 `legacy_inst` 为 feature ID 40、源 ID `d1f14032…`、源 revision 1、`transform_source=component_to_assembly`、平移 `(25,0,0)`。归档后保存重载装配（作业 `cfb92a98…`，`saved_file_reloaded_and_verified=true`，revision 2），该实例的源 ID、特征 ID、源 revision 与 4×4 变换逐项不变。
- 归档经公开工具 `creo_set_model_archived` 完成：`changed=true`、`archived=true`；`status=ready`、revision 1、`part_file`（`models/d1f14032…/output/feat122_old_0a1181.prt.2`）与 `part_sha256=f1973d57…` 均未变，磁盘文件 SHA256 前后一致。重复归档返回 `changed=false`。
- 尝试给同一装配新增指向归档旧件的 `assemble_component`，在提交阶段被拒，无作业；信息含 “is archived and cannot be added as a new component” 与 `creo_set_model_archived(model_id='d1f14032…', archived=False)` 恢复入口。
- 恢复：`changed=true`、`archived=false`，同 ID、revision 1、路径与 SHA256 不变，默认列表重新出现；重复恢复 `changed=false`。恢复后以 `restored_inst` 新增引用成功（作业 `f5fdcb21…`），feature ID 43、源 ID 与平移 `(50,0,0)` 正确。

**未覆盖。** 归档/恢复的并发竞争由共享锁保护但未做多进程压力测试；物理删除与磁盘改名按计划不在本期；未验证服务重启后旧游标与列表的跨进程行为（注册表持久化由同一磁盘记录支撑）。WorkBuddy 复测待补。

