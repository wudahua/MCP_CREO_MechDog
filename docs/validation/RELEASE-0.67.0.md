# 发布记录 v0.67.0

2026-12-11 MINOR，公开工具 125，内置种子 12 枚。上一版本：0.66.0（`v0.66.0`，提交 `4945b63f5b36bc0af40af8854946403ef2de499e`）。

## 验收范围

基于 `codex/feat-150-151-dev-125-modeling-speedup` 合入 `main` 后的工作树（发布提交见 `v0.67.0` 标签）。Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（release 42）。本版交付 6 张工作卡：[DEV-125](../work-items/DEV-125.md)、[FEAT-150](../work-items/FEAT-150.md)、[FEAT-151](../work-items/FEAT-151.md)、[FEAT-152](../work-items/FEAT-152.md)、[FEAT-153](../work-items/FEAT-153.md) 与 [BUG-275](../work-items/BUG-275.md)。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_release_records.py --version 0.67.0` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（Python + C++ 全仓零回归） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 125） |
| 台账、文档链接与发布记录门禁 | `consistent: true`（427 唯一 ID，0 断链，0 问题） |
| Creo 10.0.0.0 原生实机（release 42） | `tools/mcp_gate.py --live` 4/4 通过（热连接 `connect_ms` 4,698→0 ms，连续建模单 7,493→2,852 ms，只读 `dry_run` 7,180→2,294 ms，`preview_ms=0`）；跨单成功→失败回滚→再成功零串扰；同计划 `sketch+extrude+hole(feature_face)+hole(point_on_face)` 体积 `28,159.1151 mm³` 零误差（job `9edcf1f0…`）；端点失配返回 top3 `nearest_candidates`（job `31b8f9de…`）；`expected_material_delta_mm3` 越界回滚（job `a4dfffbe…`）与命中通过（job `f94da511…`），全部 `saved_file_reloaded_and_verified=true` |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（5357 项通过，14 项跳过，0 失败） |

未测范围：Creo 9 / Creo 12.4 实机建模（本机无 Creo 9/12.4 SDK）、90 s 自然空闲自动退出定时观测、标准螺纹孔同计划实机与 WorkBuddy 黑盒复测。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.67.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [DEV-125](../work-items/DEV-125.md) | 已有修复但待验收 | 0.67.0 | v0.67.0 | 已有修复但待验收 | 已有修复但待验收 | 离线与 Creo 10 冷/热对比 4/4 通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-150](../work-items/FEAT-150.md) | 已有修复但待验收 | 0.67.0 | v0.67.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 内联一步返回/免截图实机通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-151](../work-items/FEAT-151.md) | 已有修复但待验收 | 0.67.0 | v0.67.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 热连接/回滚隔离/优雅关闭通过；待 90 s 自然空闲观测、Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-152](../work-items/FEAT-152.md) | 已有修复但待验收 | 0.67.0 | v0.67.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 同单 `feature_face`+`point_on_face` 双孔通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [FEAT-153](../work-items/FEAT-153.md) | 已有修复但待验收 | 0.67.0 | v0.67.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 `nearest_candidates` 及 `expected_material_delta_mm3` 回滚/通过实机通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [BUG-275](../work-items/BUG-275.md) | 已有修复但待验收 | 0.67.0 | v0.67.0 | 已有修复但待验收 | 已有修复但待验收 | 离线单测 5/5 通过；待 WorkBuddy 黑盒能力页复核。 |

## 附件

- `MCP_CREO_MechDog-0.67.0-source.zip`
- `MCP_CREO_MechDog-0.67.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.67.0-seed-library.zip`
- `MCP_CREO_MechDog-0.67.0-seed-library.zip.sha256`

种子包 SHA256 为 `a4557bdf9d2e57228d9a50956acaac604609bbbaae67c0a332eef973d21843cc`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-11 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.67.0` 退出码 0，两个 sidecar 与 ZIP 摘要一致且 Release body 双摘要自证通过。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.67.0)

## 相对上一正式包核对（上一版本：0.66.0）

上一正式源码包已按 v0.66.0 发布后核对记录验证。本版新增 `native/worker_daemon.h/.cpp` 并更新执行器源码，第三方头与许可及常驻回调 DLL 无变更。

| 项目 | 本机核对值 | 对 0.66.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.66.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `521415440a5bfbd050564e47190a66993a02f7280342b0cbba245d9b910669b5` | 升级源码后需执行 `python bridge.py build` 重编执行器并重启 MCP |
| `protk.dat` 与注册路径 | 与上一版一致 | 覆盖源码并重编 worker 后直接沿用现有原生注册 |
