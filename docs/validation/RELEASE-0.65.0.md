# 发布记录 v0.65.0

2026-12-11 MINOR，公开工具 124，内置种子 12 枚。上一版本：0.64.1（`v0.64.1`，提交 `b501290514aea0e016a95171c53ea07bd7739339`）。

## 验收范围

基于 `codex/20261211-feedback-fixes` 合入 `main` 后的工作树（发布提交见 `v0.65.0` 标签）。Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（release 42）。本版交付 9 张工作卡：[BUG-271](../work-items/BUG-271.md)–[BUG-274](../work-items/BUG-274.md) 与 [FEAT-141](../work-items/FEAT-141.md)–[FEAT-145](../work-items/FEAT-145.md)，涵盖装配上色 `creo_recolor_assembly` 跨编译单元死锁修复、`creo_revolve` `sketch_points` 零漂移守卫与 `thin_side` 单侧薄壁、独立删特征工具 `creo_delete_feature`、薄壁旋转退化圆弧诊断、`axis_pattern` 回执与告警、`shell` 圆柱几何选择器、`surfaces` 过滤、`edge_filter.merge_same_circle`、`round`/`chamfer` `dry_run` 与零件六向 `bounding_box_extremes`。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_release_records.py --version 0.65.0` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（844 Python + 106 C++ 文件） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 124） |
| 台账、文档链接与发布记录门禁 | `consistent: true`（417 唯一 ID，0 断链，0 问题） |
| Creo 10.0.0.0 原生实机（release 42） | 9 张工作卡均通过实机几何断言与 `saved_file_reloaded_and_verified=true`（含 `creo_recolor_assembly` 首涂 `ca4aa1d2…` 与 `refresh_baseline` `86391718…`、`revolve` 漂移 `1.59e-14 mm`、`thin_side` 三对照、`shell` 圆柱选择器 `71420b60…`、薄壁退化圆弧 `12068078…`、`edge_filter` `fd5e5de1…`、`round dry_run` `6dde6d11…` 等） |
| WorkBuddy 黑盒验收（Creo 10.0.0.0，124 工具） | 场景 0–5 全通过：`BUG-272`（`07e6c977…`）、`FEAT-144`（`0430255…`/`8e8f4f5…`/`ae47e22…`/`05316d6…`）、`BUG-274`（`64a66c0…`/`1c8e42b…`）、`FEAT-145`（`958adc0…`/`dad08b9…`）、`BUG-273`（`3714aec…`/`5e52982…`，双向回读 `abs_err=0.0`） |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（5330 项通过，14 项跳过，0 失败） |

未测范围：Creo 9 / Creo 12.4 实机建模与 GUI 行为（本机无 Creo 9/12.4 SDK）；`FEAT-141`/`FEAT-142`/`FEAT-143`/`BUG-271` 的 WorkBuddy 黑盒验收。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.65.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-271](../work-items/BUG-271.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机与单测通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [BUG-272](../work-items/BUG-272.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |
| [BUG-273](../work-items/BUG-273.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |
| [BUG-274](../work-items/BUG-274.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |
| [FEAT-141](../work-items/FEAT-141.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机与单测通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-142](../work-items/FEAT-142.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机与单测通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-143](../work-items/FEAT-143.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机与单测通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-144](../work-items/FEAT-144.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |
| [FEAT-145](../work-items/FEAT-145.md) | 已有修复但待验收 | 0.65.0 | v0.65.0 | 已有修复但待验收 | 已有修复但待验收 | Creo 10 实机、WorkBuddy 黑盒与单测通过；待 Creo 9/12.4。 |

## 附件

- `MCP_CREO_MechDog-0.65.0-source.zip`
- `MCP_CREO_MechDog-0.65.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.65.0-seed-library.zip`
- `MCP_CREO_MechDog-0.65.0-seed-library.zip.sha256`

种子包 SHA256 为 `7baf58358e8550b273c708ae795d770a840769dc18a40568b138090f48964023`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-11 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.65.0` 退出码 0，两个 sidecar 与 ZIP 摘要一致且 Release body 双摘要自证通过。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.65.0)

## 相对上一正式包核对（上一版本：0.64.1）

上一正式源码包已按 v0.64.1 发布后核对记录验证。本版修改了 `native/` 执行器源码（`appearance.h`、`generic_solid.cpp`、`generic_sketch.cpp`、`generic_round.cpp`、`generic_dispatch.cpp`、`placement.cpp`、`geometry.cpp`、`geometry_selectors.cpp`、`solid_bounds.h` 及新增 `shell_selectors.h`/`section_diagnostics.h`），第三方头与许可及常驻回调 DLL 无变更。

| 项目 | 本机核对值 | 对 0.64.1 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.64.1` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `17f3ff9306f456a5b83f46081ec908008d3c18cfe4082a7d02781ff63d570a74` | 升级源码后需执行 `python bridge.py build` 重编执行器并重启 MCP |
| `protk.dat` 与注册路径 | 与上一版一致 | 覆盖源码并重编 worker 后直接沿用现有原生注册 |
