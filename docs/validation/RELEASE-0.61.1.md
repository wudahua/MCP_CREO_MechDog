# 发布记录 v0.61.1

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.0（`v0.61.0`，提交 `21777e363194031a4bfa446b0dfcff9a1cfc9faf`）。

## 验收范围

基于 `codex/dev-117-phase1-cleanup` 分支合入 `main` 的工作树（发布提交见 `v0.61.1` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付优化计划 Phase 1–3 与 Phase 4 已完成项：[DEV-117](../work-items/DEV-117.md)、[DEV-118](../work-items/DEV-118.md)、[DEV-119](../work-items/DEV-119.md)、[DEV-120](../work-items/DEV-120.md)、[BUG-214](../work-items/BUG-214.md)、[BUG-217](../work-items/BUG-217.md)、[BUG-220](../work-items/BUG-220.md)、[BUG-243](../work-items/BUG-243.md) 与 [BUG-246](../work-items/BUG-246.md) 补修。发布条件为全量单测与离线门禁通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py --unit-report` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py` 与 `tools/test_unit.py --report build/release-0.61.1/unit_test_report.json`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5165 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/release-0.61.1/unit_test_report.json`（同轮 `build/release-0.61.1/unit_test_report.json.run.json`） |

实机与独立源码树验收证据（Creo 10.0.0.0 / release 42，2026-12-07）：

- **原生 46 TU 增量编译与回归（DEV-118）**：`check_native_layout.py` 报告 `worker_tus=46`、`generic.cpp=318` 行、最大 TU `generic_sketch.cpp=1,990` 行、`problems=[]`；强制全量重编 17.13 s，单 TU 修改增量重编 5.42 s（约 -68%）；`tools/live_tests/test_bug246_feat125_live.py` 4/4 通过且 `saved_file_reloaded_and_verified=true`。
- **`-11` 面板三连实机（BUG-214）**：配置注入自动加载面板回调后，`tools/test_surface_loft.py --live --confirm-session-usable --creation-route resident_panel` 连续三轮 5 作业全部 `succeeded`、23/23 断言通过、`saved_file_reloaded_and_verified=true`（run `20261207-202445-c150c4`、`20261207-202731-2886c0`、`20261207-203015-5e22cc`），未再现 `-11`。
- **草图偏差拒收与重建（BUG-220）**：修复二次 `ProSelectionFree` 后，槽形 `r=5.025` + `geometry_tolerance_mm=0.001` 拒收作业 `50918d46…` 在 28.58 s 内干净 `failed`（修复前 600 s 挂起），同标签 `sk_rej` 重建作业 `b25d7e8d…` 在 9.19 s 内成功、revision 2。
- **零去料前序切割提示（BUG-217）**：`qd_p01_body` 独立副本重复同一切割，首次成功（job `7a8380de…`），第二次 `removed=0.0` 失败（job `59a4777a…`），消息与 `cut_geometry_context.suggestions` 均包含前序切割提示。
- **BUG-246 WorkBuddy 黑盒（Creo 10 / WorkBuddy 5.12.3）**：作业 `96e2d2b4…`、`26029847…`、`7fc9d38d…`、`2b018de5…` 实测确认 `arc_degenerate`、`arc_degenerate_fallback`、`arc_direction_resolved` 与开放轮廓拒绝原文，同步补修 `creo_create_sketch` 的 `to_plan_payload` 并新增 2 项回归单测。

本版拆分并修改原生 `native/` 编译单元及 `native/generic_sketch.cpp`，升级需重新编译 worker 并重启 MCP 服务。Creo 9、Creo 12.4 实机、FEAT-125 WorkBuddy 黑盒、BUG-246 其余子项（含 MCP-9 分离 runner 会话统计）及 BUG-217 原 8 条栅缝轮廓复现仍未覆盖。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.1.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-214](../work-items/BUG-214.md) | 观察中 | 0.61.1 | v0.61.1 | 观察中 | 观察中 | `-11` 重启指引单测与面板三连实机三轮通过；真实 `-11` 现场不可控，保持观察。 |
| [BUG-217](../work-items/BUG-217.md) | 待复现/待核实 | 0.61.1 | v0.61.1 | 待复现/待核实 | 待复现/待核实 | 前序切割零去料诊断提示已实机验证；原 8 条栅缝轮廓待反馈方用全新模型复现。 |
| [BUG-220](../work-items/BUG-220.md) | 观察中 | 0.61.1 | v0.61.1 | 观察中 | 观察中 | 同型拒收二次释放挂起已修复并实机验证；A44 原始 82 mm 轮廓未复现，保持观察。 |
| [BUG-243](../work-items/BUG-243.md) | 已有修复但待验收 | 0.61.1 | v0.61.1 | 已有修复但待验收 | 已有修复但待验收 | 嵌套链接门禁与 3 项回归单测通过。 |
| [BUG-246](../work-items/BUG-246.md) | 已有修复但待验收 | 0.61.1 | v0.61.1 | 已有修复但待验收 | 已有修复但待验收 | `creo_create_sketch` `to_plan_payload` 补修与 MCP-3/7/8 WorkBuddy 黑盒通过；剩其余子项黑盒与 MCP-9。 |
| [DEV-117](../work-items/DEV-117.md) | 已有修复但待验收 | 0.61.1 | v0.61.1 | 已有修复但待验收 | 已有修复但待验收 | Phase 1 清理、安全清理工具与优化路线图已落地并通过单测。 |
| [DEV-118](../work-items/DEV-118.md) | 已有修复但待验收 | 0.61.1 | v0.61.1 | 已有修复但待验收 | 已有修复但待验收 | Phase 3 原生 46 TU 增量编译与核心 Python 模块按域拆分已完成并通过全量单测与实机回归。 |
| [DEV-119](../work-items/DEV-119.md) | 已有修复但待验收 | 0.61.1 | v0.61.1 | 已有修复但待验收 | 已有修复但待验收 | `server.py` 工具注册表与 `bridge.py` 依赖注入拆分完成，120 工具契约快照一致。 |
| [DEV-120](../work-items/DEV-120.md) | 已有修复但待验收 | 0.61.1 | v0.61.1 | 已有修复但待验收 | 已有修复但待验收 | Phase 2 `tools/live_tests/` 迁移、12 卡归档、零引用清理与 `constants.inc` 门禁修复完成。 |

## 附件

- `MCP_CREO_MechDog-0.61.1-source.zip`
- `MCP_CREO_MechDog-0.61.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.1-seed-library.zip`
- `MCP_CREO_MechDog-0.61.1-seed-library.zip.sha256`

种子包 SHA256 为 `d8b34d175286e132453786c6b03c2f3fc9669b57ba9c030c8a4920b3e0c82725`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.1)

## 相对上一正式包核对（上一版本：0.61.0）

上一正式源码包已按 v0.61.0 发布后核对记录验证。两版之间 `native/` 全部实现文件拆分为 46 个独立 TU 并修改 `native/generic_sketch.cpp`，第三方头与许可未修改。

| 项目 | 本机核对值 | 对 0.61.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.61.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版记录一致，可复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版记录一致，可复用 |
| worker EXE | `15573fbd0462e405bc9bdf856c8d7f676b664dab2d09385f4d4acacf9098f780` | 因原生 TU 拆分与 `generic_sketch.cpp` 修复已重建；升级需重新编译 worker |
| `protk.dat` 与注册路径 | 当前加载器在主检出 `build/blend_loader/` 已注册代际内 | 升级需重启 MCP 服务，沿用现有原生注册 |
