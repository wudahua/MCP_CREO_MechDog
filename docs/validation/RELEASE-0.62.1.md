# 发布记录 v0.62.1

2026-12-09 PATCH，公开工具 121，内置种子 12 枚。上一版本：0.62.0（`v0.62.0`，提交 `2a427c50ef01808b7d83addf3a8a90e7b7bdee80`）。

## 验收范围

基于 `codex/bug260-drone-full-asm-fixes` 合入 `main` 后的工作树（发布提交见 `v0.62.1` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 [BUG-260](../work-items/BUG-260.md)（`creo_session_status` 与 `creo_callback_status` 共用源码变更判定源消除互斥指引）、[BUG-261](../work-items/BUG-261.md)（`creo_round` 失败分类与 `geometry_selector` 部分圆弧端点/空匹配最近候选边诊断）与 [BUG-262](../work-items/BUG-262.md)（草图坐标偏差提示 `geometry_tolerance_mm`、主轴平面三元组声明与 `creo_boolean_bodies` 文档对齐）。发布条件为全量单测、离线门禁、Creo 10 实机与 WorkBuddy 黑盒验收通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5215 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report.json`（同轮 `build/unit_test_run.json`） |

实机与黑盒验证（Creo 10.0.0.0 release 42）：
- 原生重编译 `build/creo_worker.exe` 成功，Creo 10 实机验证通过：`point_mm` 空匹配返回 `nearest edge(s)` 与 `3.000 mm`（job `2bb24c3d…`）；`full_circle=true` 部分圆弧返回 `arc endpoints_mm: #113 [20.000,15.000,10.000]->[20.000,5.000,10.000]`（job `14a76996…`）；`round` 半径过大返回 `failure_class=radius_too_large`、`adjacent_surface_ids=[69, 67]` 与降半径建议（job `82f1a037…`）；
- WorkBuddy 实机纯黑盒验收通过（会话指纹 `3271497899478441180`，model `dde05d17d9bf44b595bb4e0cbffe79ba`）：`principal_planes` 三元组精确匹配、`callback_advisory` 与 `creo_callback_status` 语义一致、`creo_boolean_bodies` 文档命中、`point_mm` 0 命中返回 `#62 (3.000 mm, edge)`（job `88609365…`，回滚通过）、`full_circle=true` 部分弧返回精确端点（job `3286d08b…`，回滚通过）。
- 未测范围：Creo 9 与 Creo 12.4 实机仍按工作卡跟踪；`service_source_changed`、`tangent_intersection`、`geometry_tolerance_mm` 坐标微漂移在干净黑盒中未触发（其中 `service_source_changed` 由单测覆盖，`radius_too_large` 由开发者 Creo 10 实机 job `82f1a037…` 验证）。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.62.1.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-260](../work-items/BUG-260.md) | 已有修复但待验收 | 0.62.1 | v0.62.1 | 已有修复但待验收 | 已有修复但待验收 | `creo_session_status` 与 `creo_callback_status` 源码变更判定统一已通过单测与 WorkBuddy 黑盒一致性核验；待 Creo 9/12.4 验收。 |
| [BUG-261](../work-items/BUG-261.md) | 已有修复但待验收 | 0.62.1 | v0.62.1 | 已有修复但待验收 | 已有修复但待验收 | `creo_round` 失败分类与 `geometry_selector` 部分圆弧端点/空匹配最近边诊断已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-262](../work-items/BUG-262.md) | 已有修复但待验收 | 0.62.1 | v0.62.1 | 已有修复但待验收 | 已有修复但待验收 | 草图坐标偏差提示、主轴平面三元组声明与多体并集文档对齐已通过单测与 WorkBuddy 黑盒验收。 |

## 附件

- `MCP_CREO_MechDog-0.62.1-source.zip`
- `MCP_CREO_MechDog-0.62.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.62.1-seed-library.zip`
- `MCP_CREO_MechDog-0.62.1-seed-library.zip.sha256`

种子包 SHA256 为 `41d0fd75c228e78a2055f4350d682b85ad367291b2decda900cc3195919ddc69`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.1)

## 相对上一正式包核对（上一版本：0.62.0）

上一正式源码包已按 v0.62.0 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更，`native/generic_round.cpp`、`native/geometry_selectors.cpp` 与 `native/sketch_coordinates.cpp` 有原生诊断更新，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.62.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.62.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `c61c195c98f0c12c2887aa0b1f56291111769fc7c53f749572570054ade02c1d` | 因圆角/边选择器/草图诊断原生改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 与上一版一致，支持默认 `delay_start true` 与 opt-in `allow_resident_callback_autostart` | 升级重启 MCP 服务即可，沿用现有原生注册 |
