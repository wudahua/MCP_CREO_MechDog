# 发布记录 v0.62.0

2026-12-09 MINOR，公开工具 121，内置种子 12 枚。上一版本：0.61.7（`v0.61.7`，提交 `ce20baa680c541a652f3bc8e0044532c82f53f37`）。

## 验收范围

基于 `codex/bug257-creo10-feedback-fixes` 合入 `main` 后的工作树（发布提交见 `v0.62.0` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 [FEAT-129](../work-items/FEAT-129.md)（只读点在实体内与射线材料区间探测工具 `creo_probe_points`）、[BUG-257](../work-items/BUG-257.md)（`extrude cut` 必填元素树补全、再生失败透传与 `direction="symmetric"` 建议修复）、[BUG-258](../work-items/BUG-258.md)（`feature_state` 同计划新建特征删除/抑制/恢复）与 [BUG-259](../work-items/BUG-259.md)（`poll` 视图去重、section 引导、更新文案与工具能力描述对齐）。发布条件为全量单测、离线门禁、Creo 10 实机与 WorkBuddy 黑盒复验通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5210 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report_0.62.0.json`（同轮 `build/unit_test_run_0.62.0.json`） |

实机与黑盒验证（Creo 10.0.0.0 release 42）：
- 原生重编译 `build/creo_worker.exe` 成功，Creo 10 实机 `tools/live_tests/test_bug257_feat129_live.py` 6/6 全过：立方体 `probe_points`（job `c6e1f02c…`）、同 plan 新建+删除 `probe_cut`（job `fc1dd04e…`，体积恢复 `1,000,000.000 mm³`，重载 `true`）、立方体悬空切 `20,000.00 mm³` + 对称切 `40,000.00 mm³`（job `048c9f16…`，重载 `true`）、`drone_body.prt.6` 副本 `probe_points`（job `e83bf0ec…`，沿 `+X` 精确区间 `[-72.890, +69.435] mm`）及 `PRO_FEAT_UNREGEN` 再生失败诊断（job `1510b62c…`，`feature_regeneration_failed=true`、`created_feature_status=6`）；
- WorkBuddy 实机纯黑盒全套通过（会话指纹 `3271497899478441180`，model `cc3b3687275a448eb35b0989a622ca4e`）：工具总数 121 与 4 处工具描述命中；FEAT-129（job `8d11a96e…`，内/外/边界与 `[[-50,50]]`/`[[50,150]]`/`[[0,100]]` 全准）；BUG-258（job `c7efac6e…`，同 plan 建删 `probe_cut` 恢复 `1,000,000 mm³`，重载 `true`）；BUG-257（job `2f11105c…` 悬空切 `20,000 mm³` + 对称切 `40,000 mm³` 重载 `true`；job `cfe1b081…` 空切负例回滚通过且无误导建议）；BUG-259（`detail="poll"` 无重复 `result.inspection`，`sections=["operations_result"]` 精确引导至 `sections=["operations"]`）。
- 未测范围：Creo 9 与 Creo 12.4 实机仍按工作卡跟踪；`update_check` 本地超前分支由单测覆盖。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.62.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [FEAT-129](../work-items/FEAT-129.md) | 已有修复但待验收 | 0.62.0 | v0.62.0 | 已有修复但待验收 | 已有修复但待验收 | 只读点在实体内与射线材料区间探测工具 `creo_probe_points` 已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-257](../work-items/BUG-257.md) | 已有修复但待验收 | 0.62.0 | v0.62.0 | 已有修复但待验收 | 已有修复但待验收 | `extrude cut` 必填元素树、再生失败透传与对称建议修复已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-258](../work-items/BUG-258.md) | 已有修复但待验收 | 0.62.0 | v0.62.0 | 已有修复但待验收 | 已有修复但待验收 | `feature_state` 同 plan 新建特征操作已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-259](../work-items/BUG-259.md) | 已有修复但待验收 | 0.62.0 | v0.62.0 | 已有修复但待验收 | 已有修复但待验收 | `poll` 去重、section 引导、更新文案与 4 处工具描述对齐已通过单测与 WorkBuddy 黑盒验收。 |

## 附件

- `MCP_CREO_MechDog-0.62.0-source.zip`
- `MCP_CREO_MechDog-0.62.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.62.0-seed-library.zip`
- `MCP_CREO_MechDog-0.62.0-seed-library.zip.sha256`

种子包 SHA256 为 `b6ff583b15b2ddc68394bdd83f29fd37bc83e47827e28acbf9d815858ef566e2`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.0)

## 相对上一正式包核对（上一版本：0.61.7）

上一正式源码包已按 v0.61.7 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更，新增 `native/point_probe.cpp` 并更新 `native/generic_solid.cpp`/`native/generic_dispatch.cpp`/`native/generic_api.h`，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.61.7 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.61.7` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `956931ffb72f9a0e66cd5a08df3b8220db0092efa60edc1d6eca151f2bbc2f85` | 因新增 `point_probe.cpp` 与 `generic_solid.cpp` 改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 与上一版一致，支持默认 `delay_start true` 与 opt-in `allow_resident_callback_autostart` | 升级重启 MCP 服务即可，沿用现有原生注册 |
