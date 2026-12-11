# 发布记录 v0.66.0

2026-12-11 MINOR，公开工具 125，内置种子 12 枚。上一版本：0.65.0（`v0.65.0`，提交 `07e1106ea7bf1adebda88ab68b032fbf05cc38d0`）。

## 验收范围

基于 `codex/feat-146-149-wheel-audit-fixes` 合入 `main` 后的工作树（发布提交见 `v0.66.0` 标签）。Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（release 42）。本版交付 4 张工作卡：[FEAT-146](../work-items/FEAT-146.md)–[FEAT-149](../work-items/FEAT-149.md)，涵盖草图 `offset` 曲线链偏置实体与薄壁 `material_side_probe`、独立材质工具 `creo_set_material`、草图提交回执默认 `compact` 瘦身与 `>180°` 大弧/自交顶层 `warnings[]`、`creo_delete_feature(purge_label=true)` 释放标签与墓碑原因，以及 `counts.pattern_instances` / `native_feature_nodes` 拆分。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_release_records.py --version 0.66.0` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（847 Python + 106 C++ 文件） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 125） |
| 台账、文档链接与发布记录门禁 | `consistent: true`（421 唯一 ID，0 断链，0 问题） |
| Creo 10.0.0.0 原生实机（release 42） | 4 张工作卡均通过 `tools/live_tests/test_feat146_149_live.py` 实机几何断言与 `saved_file_reloaded_and_verified=true`（S01 轮辋 3 mm `offset` 回转 `563,238.20 mm³`、薄壁 `material_side_probe` `R=[46.00, 50.00]`、钢/橡胶双材质装配体 `70.96 g` / `CG_X=14.5096 mm`、`ARC_MAJOR_SWEEP` + `purge_label` + `features=17/pattern_instances=3/native_feature_nodes=14`） |
| WorkBuddy 黑盒验收（Creo 10.0.0.0，125 工具） | 场景 0–4 共 20 个写作业全通过：`FEAT-146`（`3143d7c4…`/`b219c435…`/`7956de03…`）、`FEAT-147`（`0270c96e…`/`89003739…`/`0f739754…`）、`FEAT-148`（`3143d7c4…`/`9e44f620…`）、`FEAT-149`（`e8a321c4…`/`59091588…`），均 `saved_file_reloaded_and_verified=true` |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（5340 项通过，14 项跳过，0 失败） |

未测范围：Creo 9 / Creo 12.4 实机建模与 GUI 行为（本机无 Creo 9/12.4 SDK）。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.66.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [FEAT-146](../work-items/FEAT-146.md) | 已有修复但待验收 | 0.66.0 | v0.66.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |
| [FEAT-147](../work-items/FEAT-147.md) | 已有修复但待验收 | 0.66.0 | v0.66.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |
| [FEAT-148](../work-items/FEAT-148.md) | 已有修复但待验收 | 0.66.0 | v0.66.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |
| [FEAT-149](../work-items/FEAT-149.md) | 已有修复但待验收 | 0.66.0 | v0.66.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |

## 附件

- `MCP_CREO_MechDog-0.66.0-source.zip`
- `MCP_CREO_MechDog-0.66.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.66.0-seed-library.zip`
- `MCP_CREO_MechDog-0.66.0-seed-library.zip.sha256`

种子包 SHA256 为 `7f22dfb2ff61f394184cb1806ec8f27ae3595f5506e1ec016c5bd13b32b58baf`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-11 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.66.0` 退出码 0，两个 sidecar 与 ZIP 摘要一致且 Release body 双摘要自证通过。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.66.0)

## 相对上一正式包核对（上一版本：0.65.0）

上一正式源码包已按 v0.65.0 发布后核对记录验证。本版修改了 `native/` 执行器源码（`generic_solid.cpp`、`feature_state.cpp`、`section_diagnostics.h`），第三方头与许可及常驻回调 DLL 无变更。

| 项目 | 本机核对值 | 对 0.65.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.65.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `30cf335814e550a5710e4ea10552aac92f18ab88a6803058127a959fbb258cb0` | 升级源码后需执行 `python bridge.py build` 重编执行器并重启 MCP |
| `protk.dat` 与注册路径 | 与上一版一致 | 覆盖源码并重编 worker 后直接沿用现有原生注册 |
