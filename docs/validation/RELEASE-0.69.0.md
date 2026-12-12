# 发布记录 v0.69.0

2026-12-12 MINOR，公开工具 130，内置种子 12 枚。上一版本：0.68.0（`v0.68.0`，提交 `c3179b6b6dc899908dce2e951c96b13aab1d9272`）。

## 验收范围

基于 `codex/bug278-nailclipper-feedback-fixes` 合入 `main` 后的工作树（发布提交见 `v0.69.0` 标签）。Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（release 42）。本版交付 5 张工作卡：[FEAT-155](../work-items/FEAT-155.md)、[BUG-277](../work-items/BUG-277.md)、[BUG-278](../work-items/BUG-278.md)、[FEAT-156](../work-items/FEAT-156.md) 与 [FEAT-157](../work-items/FEAT-157.md)。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_release_records.py --version 0.69.0` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（Python 862 文件 + C++ 109 文件零回归） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 130） |
| 台账、文档链接与发布记录门禁 | `consistent: true`（434 唯一 ID，0 断链，0 问题） |
| Creo 10.0.0.0 原生实机（release 42） | FEAT-157 工程图标注 16 作业全通过（英寸法兰 `ce30ca33…` rev 10 含导入/尺寸公差/垂直度/位置度/3 种 Ra/删除 gtol 与 roughness/无效边回滚与源 DRW/PRT SHA256 不变；毫米 60×40×12 块新建 ISO 工程图 `e8da386e…` rev 3 含既有视图/投影/注释/表格/更新/PDF 回归 + `60.0 ±0.05` / 平面度 `0.02` / `Ra 0,8` 引线）；BUG-278/FEAT-156（样条漂移 `5.68e-14 mm`、`cut_side="outside"` 剩余 `4000.000 mm³`、`edge_filter` 15→13 边）；FEAT-155/BUG-277（特征局部包围盒、Body 标签、椭圆面积 `6283.1695 mm³`），写操作全部 `saved_file_reloaded_and_verified=true` |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（5390 项通过，14 项跳过，0 失败） |

未测范围：Creo 9 / 11 / 12.4 实机（本机无对应 SDK）、装配视图引线、多行复合公差框与 WorkBuddy 黑盒复测。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.69.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [FEAT-155](../work-items/FEAT-155.md) | 已有修复但待验收 | 0.69.0 | v0.69.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 实机通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [BUG-277](../work-items/BUG-277.md) | 已有修复但待验收 | 0.69.0 | v0.69.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 实机通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [BUG-278](../work-items/BUG-278.md) | 已有修复但待验收 | 0.69.0 | v0.69.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 实机通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-156](../work-items/FEAT-156.md) | 已有修复但待验收 | 0.69.0 | v0.69.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 实机通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-157](../work-items/FEAT-157.md) | 已有修复但待验收 | 0.69.0 | v0.69.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 英寸法兰 + 毫米新建图与回归 16 作业全通过；待 Creo 9/11/12.4 与 WorkBuddy 黑盒。 |

## 附件

- `MCP_CREO_MechDog-0.69.0-source.zip`
- `MCP_CREO_MechDog-0.69.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.69.0-seed-library.zip`
- `MCP_CREO_MechDog-0.69.0-seed-library.zip.sha256`

种子包 SHA256 为 `5e2d1be18e2f5e1ea4b338f759be86074a62423ccf3c2b25f63c66055579bb70`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-12 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.69.0` 退出码 0，两个 sidecar 与 ZIP 摘要一致且 Release body 双摘要自证通过。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.69.0)

## 相对上一正式包核对（上一版本：0.68.0）

上一正式源码包已按 v0.68.0 发布后核对记录验证。本版更新了 `native/drawing.cpp`、`native/drawing_annotations.h`、`native/generic_round.cpp`、`native/generic_sketch.cpp`、`native/generic_solid.cpp`、`native/geometry_selectors.cpp` 与 `native/sketch_coordinates.cpp`，第三方头与许可及常驻回调 DLL 无变更。

| 项目 | 本机核对值 | 对 0.68.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.68.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `048e9debe49629e7054bc06fb79bc85376b2d9a8c62e090ebcb89b79c8ae1d13` | 升级源码后需执行 `python bridge.py build` 重编执行器并重启 MCP |
| `protk.dat` 与注册路径 | 与上一版一致 | 覆盖源码并重编 worker 后直接沿用现有原生注册 |
