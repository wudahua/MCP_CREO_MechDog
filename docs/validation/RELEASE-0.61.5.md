# 发布记录 v0.61.5

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.4（`v0.61.4`，提交 `5673f68a686d2b25ee93ddc95a653d6a0536e4d3`）。

## 验收范围

基于 `codex/BUG-250-frigate-round2-fixes` 分支合入 `main` 的工作树（发布提交见 `v0.61.5` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 [FEAT-127](../work-items/FEAT-127.md)（`extrude` 原生薄壁偏移侧 `thin_side`）、[FEAT-128](../work-items/FEAT-128.md)（常驻回调 opt-in `allow_resident_callback_autostart`）、[BUG-250](../work-items/BUG-250.md)（薄壁多条开放链预检与原生单链诊断）、[BUG-251](../work-items/BUG-251.md)（`[near_tolerance]` 与 `endpoint_policy="weld"` 线-弧吸附一致性）与 [BUG-252](../work-items/BUG-252.md)（`F08_SCOPE_RESOLVE_FAILED` 回传 `available_body_ids`）。发布条件为全量单测、离线门禁、Creo 10 实机与 WorkBuddy 五步黑盒复验通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5189 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report.json`（同轮 `build/unit_test_run.json`） |

实机与黑盒验证（Creo 10.0.0.0 release 42）：
- 原生重编译 `build/creo_worker.exe` 成功，Creo 10 实机验证全部通过：FEAT-127 三对照（`9a94e700…` `both` Y `[-10,+10]`、`feff4c73…` `side_one` Y `[0,+20]`、`61fe8f89…` `side_two` Y `[-20,0]`，三件体积均 `20,000.00 mm³`，重载 true）、BUG-250 跨作业多开放链失败并准确输出单链拆分诊断（`b8cfed70…`，`rollback_succeeded=true`）、BUG-251 含 `4.38e-05 mm` 线-弧微缝草图仅用 `endpoint_policy="weld"` 拉伸成功（`881b0e8b…`，体积 `78,539.816 mm³`，重载 true）、BUG-252 非法 `body_ids:[999999]` 返回 `F08_SCOPE_RESOLVE_FAILED` 与 `available_body_ids=[51]`（`3e407662…`，`rollback_succeeded=true`）；
- WorkBuddy 实机纯黑盒五步验收全过：第 1 步确认 `code_root` / `source_changed_since_startup=false` / `connected=true` 及 `not_loaded` 引导含 `delay_start=true` 与 `allow_resident_callback_autostart`；第 2 步 `wb_feat127_both`/`s1`/`s2`（`7f83c687…`/`a8175bb4…`/`1c670a4a…`）三对照 Y 包围盒 `[-10,+10]`/`[0,+20]`/`[-20,0]` 且负例提交前拦截；第 3 步同计划 `THIN_MULTIPLE_OPEN_CONTOURS` 预检拦截与跨作业 `2d1a4b85…` 原生单链诊断 + 回滚；第 4 步默认 `[near_tolerance]` 拒绝与 `endpoint_policy="weld"`（`87301982…`，体积 `78,539.816 mm³`，重载 true）；第 5 步 `384663f9…` 返回 `available_body_ids=[51]` 且回滚后体积不变。
- 未测范围：FEAT-128 启用 `allow_resident_callback_autostart=true` 后的 Creo 10 冷启动实机链路，以及 Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.5.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [FEAT-127](../work-items/FEAT-127.md) | 已有修复但待验收 | 0.61.5 | v0.61.5 | 已有修复但待验收 | 已有修复但待验收 | `extrude` 薄壁 `thin_side` 已通过单测、Creo 10 实机与 WorkBuddy 黑盒三对照验收；待 Creo 9/12.4 验收。 |
| [FEAT-128](../work-items/FEAT-128.md) | 已有修复但待验收 | 0.61.5 | v0.61.5 | 已有修复但待验收 | 已有修复但待验收 | 常驻回调 opt-in `allow_resident_callback_autostart` 已通过单测与 WorkBuddy 引导文案验收；待 Creo 10 冷启动实机验收。 |
| [BUG-250](../work-items/BUG-250.md) | 已有修复但待验收 | 0.61.5 | v0.61.5 | 已有修复但待验收 | 已有修复但待验收 | 薄壁多条开放链预检与原生单链诊断已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-251](../work-items/BUG-251.md) | 已有修复但待验收 | 0.61.5 | v0.61.5 | 已有修复但待验收 | 已有修复但待验收 | `[near_tolerance]` 与 `endpoint_policy="weld"` 线-弧吸附一致性已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-252](../work-items/BUG-252.md) | 已有修复但待验收 | 0.61.5 | v0.61.5 | 已有修复但待验收 | 已有修复但待验收 | `F08_SCOPE_RESOLVE_FAILED` 回传 `available_body_ids` 已通过 Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |

## 附件

- `MCP_CREO_MechDog-0.61.5-source.zip`
- `MCP_CREO_MechDog-0.61.5-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.5-seed-library.zip`
- `MCP_CREO_MechDog-0.61.5-seed-library.zip.sha256`

种子包 SHA256 为 `8d7b6fd5e8ea03f745c067eb9c63b32fc25363ceb167eaae2c5c945d32a9d1c7`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.5)

## 相对上一正式包核对（上一版本：0.61.4）

上一正式源码包已按 v0.61.4 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更，`native/generic_solid.cpp`、`native/generic_sketch.cpp`、`native/generic_refs.cpp` 有原生更新，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.61.4 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.61.4` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `e551b488a0894a46036a000c036fac5229b9fdaddfea03d5e5ff0d9137a3912b` | 因拉伸薄壁/草图诊断/范围实体原生改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 默认仍为 `delay_start true`；显式配置 `allow_resident_callback_autostart=true` 可切换为 `delay_start false` | 升级重启 MCP 服务即可，沿用现有原生注册 |
