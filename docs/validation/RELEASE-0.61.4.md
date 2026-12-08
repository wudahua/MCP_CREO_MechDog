# 发布记录 v0.61.4

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.3（`v0.61.3`，提交 `7fdd058f6374f36a04f09fe63f054237a3068bd5`）。

## 验收范围

基于 `codex/FEAT-126-extrude-to-next-and-sweep-diag` 分支合入 `main` 的工作树（发布提交见 `v0.61.4` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 [FEAT-126](../work-items/FEAT-126.md)（拉伸原生 `depth_type="to_next"` 与方向二 `depth2_type="to_next"`、未指定 `scope` 切除自动绑定默认实体与特征树回读）与 [BUG-249](../work-items/BUG-249.md)（`creo_sweep` 截面求解/自动标注失败轨迹与反绕弧诊断）。发布条件为全量单测、离线门禁、Creo 10 实机与 WorkBuddy 四步黑盒复验通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5179 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report.json`（同轮 `build/unit_test_run.json`） |

实机与黑盒验证（Creo 10.0.0.0 release 42）：
- 原生重编译 `build/creo_worker.exe` 成功，Creo 10 实机 FEAT-126 加料（job `08d8e7ba3a314e3890c5e4ceddd05fe0`：`to_next` `+6000.00 mm³`、`depth=10/draft_angle=-5/depth2_type="to_next"` `+10482.09 mm³`）、未指定 `scope` 的 `to_next` 切除（job `04b62ddc4dac4c51ad99bbd187cc550b`：`-2000.00 mm³`）、BUG-249 反例（job `19ab2524ef6d4943ba8ce8f6378c9f9c`：明确诊断 + `rollback_succeeded=true`）与 5 段复合轨迹正例（job `144a6a88bbce4a9bbef4369374f0ec41`：`13,126,297.52 mm³`）均通过且 `saved_file_reloaded_and_verified=true`；
- WorkBuddy 实机纯黑盒四步验收全过：`extrude_depth_types` 含 `"to_next"`；`wb_feat126_verify`（job `241b751289f448dfbfc326d50b2947c7`）总体积 `214,482.09 mm³` 且 `effective_depth_type="to_next"` / `effective_depth2_type="to_next"` 准确回读；`wb_bug249_verify` 反例（job `20377743ecd74ba782bb5f754e8635c3`）输出含 `"traj_fail"` 与 `dir=-1 vs dir=1` 指引并干净回滚，同零件复用跑 5 段复合轨迹正例一次通过（体积 `13,126,297.52 mm³`，`saved_file_reloaded_and_verified=true`）。
- 未测范围：Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.4.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [FEAT-126](../work-items/FEAT-126.md) | 已有修复但待验收 | 0.61.4 | v0.61.4 | 已有修复但待验收 | 已有修复但待验收 | 拉伸 `to_next` 与 `depth2_type="to_next"` 已通过单测、Creo 10 实机与 WorkBuddy 四步黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-249](../work-items/BUG-249.md) | 已有修复但待验收 | 0.61.4 | v0.61.4 | 已有修复但待验收 | 已有修复但待验收 | 扫掠截面求解失败诊断增强已通过 Creo 10 实机与 WorkBuddy 正反例黑盒验收；待 Creo 9/12.4 验收。 |

## 附件

- `MCP_CREO_MechDog-0.61.4-source.zip`
- `MCP_CREO_MechDog-0.61.4-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.4-seed-library.zip`
- `MCP_CREO_MechDog-0.61.4-seed-library.zip.sha256`

种子包 SHA256 为 `12bd55c56f5d5a621a68a0edd3ee16f7414adeb9f72976394b2c1fed8348ca68`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.4)

## 相对上一正式包核对（上一版本：0.61.3）

上一正式源码包已按 v0.61.3 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更，`native/generic_solid.cpp`、`native/generic_refs.cpp`、`native/generic_hole.cpp`、`native/mirror_draft_sweep.cpp` 有原生更新，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.61.3 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.61.3` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `789c2fb061208c20a5917068d8adc7574dd84a8313bdba394facfd57967bc198` | 因拉伸/扫掠原生改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 当前加载器在主检出 `build/blend_loader/` 已注册代际内 | 升级重启 MCP 服务即可，沿用现有原生注册 |
