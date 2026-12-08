# 发布记录 v0.61.2

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.1（`v0.61.1`，提交 `ed63d9fc456e7cb9d8fdb19807ed647e2e72c47e`）。

## 验收范围

基于 `codex/bug-246-mcp9-session-verified-count` 分支合入 `main` 的工作树（发布提交见 `v0.61.2` 标签）。Windows x64 / Python 3.12.10。本版交付 [BUG-246](../work-items/BUG-246.md) 的 MCP-9 跨进程会话已验证族统计修复。发布条件为全量单测与离线门禁通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5167 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report.json`（同轮 `build/unit_test_run.json`） |

本版未修改任何原生 C/C++ 文件，无需重新编译 worker，升级仅需重启 MCP 服务。WorkBuddy 实机黑盒、Creo 9 与 Creo 12.4 实机均未覆盖。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.2.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-246](../work-items/BUG-246.md) | 已有修复但待验收 | 0.61.2 | v0.61.2 | 已有修复但待验收 | 已有修复但待验收 | MCP-9 跨进程持久化、会话边界过滤与 `operations` 匹配修复已通过回归单测与全量门禁；剩其余子项黑盒与 Creo 9/12.4 验收。 |

## 附件

- `MCP_CREO_MechDog-0.61.2-source.zip`
- `MCP_CREO_MechDog-0.61.2-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.2-seed-library.zip`
- `MCP_CREO_MechDog-0.61.2-seed-library.zip.sha256`

种子包 SHA256 为 `cbcce534cc022ccd4a07b655438ddd32f32e018c485f8efcdee40bc43988f8ed`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.2)

## 相对上一正式包核对（上一版本：0.61.1）

上一正式源码包已按 v0.61.1 发布后核对记录验证。两版之间原生 `native/` 代码、第三方头与许可均无任何变更。

| 项目 | 本机核对值 | 对 0.61.1 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.61.1` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `15573fbd0462e405bc9bdf856c8d7f676b664dab2d09385f4d4acacf9098f780` | 与上一版一致，无需重编 |
| `protk.dat` 与注册路径 | 当前加载器在主检出 `build/blend_loader/` 已注册代际内 | 升级仅需重启 MCP 服务，沿用现有原生注册 |
