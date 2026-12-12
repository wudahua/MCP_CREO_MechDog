# 发布记录 v0.68.0

2026-12-12 MINOR，公开工具 126，内置种子 12 枚。上一版本：0.67.0（`v0.67.0`，提交 `1a3235df006d4bb40e03a1946dbf4107c01ff81e`）。

## 验收范围

基于 `codex/bug276-interference-poll-material-preview` 合入 `main` 后的工作树（发布提交见 `v0.68.0` 标签）。Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（release 42）。本版交付 2 张工作卡：[BUG-276](../work-items/BUG-276.md) 与 [FEAT-154](../work-items/FEAT-154.md)。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_release_records.py --version 0.68.0` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（Python 855 文件 + C++ 108 文件零回归） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 126） |
| 台账、文档链接与发布记录门禁 | `consistent: true`（429 唯一 ID，0 断链，0 问题） |
| Creo 10.0.0.0 原生实机（release 42） | `wheel_asm` 嵌套零干涉（job `1ff8a82a…`）：`method="pro_fit_exact"`、`has_interference=false`、`0.0 mm³` 且 `poll` 透出完整；碰撞双盒 10×20×20（job `5ef41072…`）：`has_interference=true`、`4000.0 mm³`（1.84 s）；碰撞后紧接复测 `wheel_asm`（job `7548e5b9…`）：`has_interference=false`、`0.0 mm³`（2.81 s，零串读）；`wheel_tire`（183 特征）`set_material` 快路径（job `8690dddd…`）：`native_total_ms` 56,188→1,468 ms（提速 38.3×）、`material_fast_path=true`、`saved_file_reloaded_and_verified=true`、`RUBBER_1000` / `8,302.1349 g` |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（5364 项通过，14 项跳过，0 失败） |

未测范围：Creo 9 / Creo 12.4 实机（本机无 Creo 9/12.4 SDK）、多层子装配（`include_subassemblies=true`）干涉与 WorkBuddy 黑盒复测。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.68.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-276](../work-items/BUG-276.md) | 已有修复但待验收 | 0.68.0 | v0.68.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 三对照（嵌套零干涉 / 碰撞 4000 mm³ / 跨装配零串读）及 `poll` 透出全通过；待 Creo 9/12.4、子装配与 WorkBuddy 黑盒。 |
| [FEAT-154](../work-items/FEAT-154.md) | 已有修复但待验收 | 0.68.0 | v0.68.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 `wheel_tire` 183 特征 `material_fast_path`（56.2 s→1.47 s，重载 true）及已有材料属性更新通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |

## 附件

- `MCP_CREO_MechDog-0.68.0-source.zip`
- `MCP_CREO_MechDog-0.68.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.68.0-seed-library.zip`
- `MCP_CREO_MechDog-0.68.0-seed-library.zip.sha256`

种子包 SHA256 为 `f1e9dfa37eac7513eafbcbd10aa41611601b86adc34923f46b4cec53b62a35d3`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-12 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.68.0` 退出码 0，两个 sidecar 与 ZIP 摘要一致且 Release body 双摘要自证通过。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.68.0)

## 相对上一正式包核对（上一版本：0.67.0）

上一正式源码包已按 v0.67.0 发布后核对记录验证。本版更新了 `native/assembly_constraints.cpp`、`native/generic_run.cpp` 与 `native/generic_hole.cpp`，第三方头与许可及常驻回调 DLL 无变更。

| 项目 | 本机核对值 | 对 0.67.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.67.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `0618eafe6b24190485e9de72d9dacca3d14d99e9698b99ce91b8c39d4aea060b` | 升级源码后需执行 `python bridge.py build` 重编执行器并重启 MCP |
| `protk.dat` 与注册路径 | 与上一版一致 | 覆盖源码并重编 worker 后直接沿用现有原生注册 |
