# 发布记录 v0.64.1

2026-12-11 PATCH，公开工具 123，内置种子 12 枚。上一版本：0.64.0（`v0.64.0`，提交 `2169c642775324a6903327ec3fbd8ad040329a71`）。

## 验收范围

基于 `codex/bug-270-release-body-digests` 合入 `main` 后的工作树（发布提交见 `v0.64.1` 标签）。Windows x64 / Python 3.12.10。本版交付一项发布资产完整性门禁修复：[BUG-270](../work-items/BUG-270.md)（收紧 `release_integrity.validate_release_body()` 要求发布说明同时包含源码包与种子包各自真实 sidecar SHA256，消除无摘要正文误判通过的缺口；补齐单元与 CLI 无摘要负例回归，并在 POSTCHECK 补注 `0.61.4`/`0.61.5`/`0.61.7` 历史正文无摘要说明）。本版不修改原生 C++ 执行器、常驻回调或 MCP 建模工具，Creo 实机与 WorkBuddy 黑盒不在本轮已测范围。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_release_records.py --version 0.64.1` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（841 Python + 103 C++ 文件） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 123） |
| 台账、文档链接与发布记录门禁 | `consistent: true`（408 唯一 ID，431 文档 / 1821 链接 0 断链，0 问题） |
| 发布说明无摘要负例复现 | `tools/check_release_assets.py --body-file release_body_no_digest.md` 返回 `exit 1`，明确报缺源码包与种子包 SHA256；含双摘要正文返回 `exit 0` |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（含 `test_release_assets.py` 37 项） |

未测范围：Creo 9 / 10 / 12.4 实机建模与 GUI 行为（本版仅改离线发布资产门禁，不触及原生代码或几何路径）；WorkBuddy 黑盒验收（无法直接观察内部发布脚本）。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.64.1.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-270](../work-items/BUG-270.md) | 已有修复但待验收 | 0.64.1 | v0.64.1 | 已有修复但待验收 | 已有修复但待验收 | 离线单测、CLI 无摘要负例与全量门禁已通过；待发版后复核。 |

## 附件

- `MCP_CREO_MechDog-0.64.1-source.zip`
- `MCP_CREO_MechDog-0.64.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.64.1-seed-library.zip`
- `MCP_CREO_MechDog-0.64.1-seed-library.zip.sha256`

种子包 SHA256 为 `02dc562d699a1714b782e5f629d37a9cfee9a839584c6b8f3f2f5239b90a37bb`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-11 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.64.1` 退出码 0，两个 sidecar 与 ZIP 摘要一致且 Release body 双摘要自证通过。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.64.1)

## 相对上一正式包核对（上一版本：0.64.0）

上一正式源码包已按 v0.64.0 发布后核对记录验证。两版之间 `native/` 原生源码、第三方头与许可及常驻回调 DLL 均无变更。

| 项目 | 本机核对值 | 对 0.64.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.64.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `54d3d49bd01f4209d64bad4169f8e870dbc85438e6a6e7122c3233e8094268ee` | 原生源码无变更，无需重编 |
| `protk.dat` 与注册路径 | 与上一版一致 | 覆盖源码后直接沿用现有原生注册 |
