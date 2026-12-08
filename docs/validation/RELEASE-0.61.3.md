# 发布记录 v0.61.3

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.2（`v0.61.2`，提交 `36792ce2927a7c5fb3c8c3d8810737f8fd3f1f45`）。

## 验收范围

基于 `codex/BUG-247-startup-post-launch-budget` 分支合入 `main` 的工作树（发布提交见 `v0.61.3` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 [BUG-247](../work-items/BUG-247.md)（启动中途拉起新 Creo 后顺延连接预算）与 [BUG-248](../work-items/BUG-248.md)（WorkBuddy 受限宿主同步通道 `-4` 修复、首放样窗口激活 `-8` 竞态修复与零去料诊断增强）。发布条件为全量单测、离线门禁、Creo 10 实机与 WorkBuddy 黑盒复验通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5175 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report.json`（同轮 `build/unit_test_run.json`） |

实机与黑盒验证（Creo 10.0.0.0 release 42）：
- 原生重编译 `build/creo_worker.exe` 成功，实机 `creo_new_loft_part`（`bug248_loft_verify`，job `e2be9f6874444539b0f7d9b7fbe57fc0`）体积 `9760.0 mm³`、`saved_file_reloaded_and_verified=true`；
- WorkBuddy 实机黑盒四步复验全过：`creo_session_status` / `creo_startup_status` / `creo_list_session_models` 全部 `connected=true`、`toolkit_code=0`（无 `-4`），首次 `creo_new_loft_part`（`wb_bug248_loft`，job `f3e58821eb1a473e9363c208d4e9529b`）一次通过（无 `-8`，`9760.0 mm³`），`draft_angle=-10` 拉伸（job `9367ef28bfae407f9f77b946eaa00b2a`）增量 `+2037.21 mm³` 并保存重载验证通过。
- 未测范围：Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.3.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-247](../work-items/BUG-247.md) | 已有修复但待验收 | 0.61.3 | v0.61.3 | 已有修复但待验收 | 已有修复但待验收 | 中途拉起新 Creo 后顺延连接预算已通过 3 项回归单测与全量门禁；待自然超时现场与 Creo 9/12.4 复验。 |
| [BUG-248](../work-items/BUG-248.md) | 已有修复但待验收 | 0.61.3 | v0.61.3 | 已有修复但待验收 | 已有修复但待验收 | WorkBuddy 同步通道 `-4`、首放样窗口激活 `-8` 与零去料诊断已通过单测、Creo 10 实机与 WorkBuddy 四步黑盒复验；待 Creo 9/12.4 验收。 |

## 附件

- `MCP_CREO_MechDog-0.61.3-source.zip`
- `MCP_CREO_MechDog-0.61.3-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.3-seed-library.zip`
- `MCP_CREO_MechDog-0.61.3-seed-library.zip.sha256`

种子包 SHA256 为 `2cf9d0b5d5872842d0b01165e3b83f535bfb77a0aa57a0017f24ac96cc4785f6`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.3)

## 相对上一正式包核对（上一版本：0.61.2）

上一正式源码包已按 v0.61.2 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更，`native/loft_mode.cpp` 有 1 处窗口激活等待增强，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.61.2 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.61.2` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `171f83f68ce506cc4d00870be78dac10c25a95dd19bc020ec3e80c369f9e7771` | 因 `loft_mode.cpp` 改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 当前加载器在主检出 `build/blend_loader/` 已注册代际内 | 升级重启 MCP 服务即可，沿用现有原生注册 |
