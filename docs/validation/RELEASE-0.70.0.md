# 发布记录 v0.70.0

2026-12-12 MINOR，公开工具 130，内置种子 12 枚。上一版本：0.69.0（`v0.69.0`，提交 `0136edc233449e2c20f53c24db2c96d2ff83fae9`）。

## 验收范围

基于 `codex/feat158-bug279-v070-fixes` 合入 `main` 后的工作树（发布提交见 `v0.70.0` 标签）。Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（release 42）。本版交付 2 张工作卡：[FEAT-158](../work-items/FEAT-158.md) 与 [BUG-279](../work-items/BUG-279.md)，并合入调用端建模 skill `creo-modeling`。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_release_records.py --version 0.70.0` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（Python 864 文件 + C++ 112 文件零回归） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 130） |
| 台账、文档链接与发布记录门禁 | `consistent: true`（436 唯一 ID，0 断链，0 问题） |
| Creo 10.0.0.0 原生实机（release 42） | `tools/live_tests/test_feat158_bug279_live.py` 全 4 组场景通过：P1-1 无引用解析斜平面草图切除（job `52d037e1…`，`V=7200.000 mm³`）、P2-1 单 op 多点 `datum_points` → `through_points` 建面拉伸（job `3bc63284…`，`V=1000.000 mm³`）、P1-2 `full_round` 失败双边边距/共享面诊断与 `sequential + skip_failed` `per_edge` 回执（含 `radius_too_large` 分类）、P2-2 `edge_filter(min_dihedral_deg=45, exclude_coplanar_edges=True)`（13/17 锐边）与 P2-4 `logical_edges`、P2-3 跨任务已有切除特征 3D 镜像重放（`V 7892.000 → 7784.000 mm³`，精确 `−108.000 mm³`），写操作全部 `saved_file_reloaded_and_verified=true` |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（5399 项通过，14 项跳过，0 失败） |

未测范围：Creo 9 / 11 / 12.4 实机（本机无对应 SDK）与 WorkBuddy 黑盒复测。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.70.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [FEAT-158](../work-items/FEAT-158.md) | 已有修复但待验收 | 0.70.0 | v0.70.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 实机 4 组场景全通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |
| [BUG-279](../work-items/BUG-279.md) | 已有修复但待验收 | 0.70.0 | v0.70.0 | 已有修复但待验收 | 已有修复但待验收 | 单测与 Creo 10 实机通过；待 Creo 9/12.4 与 WorkBuddy 黑盒。 |

## 附件

- `MCP_CREO_MechDog-0.70.0-source.zip`
- `MCP_CREO_MechDog-0.70.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.70.0-seed-library.zip`
- `MCP_CREO_MechDog-0.70.0-seed-library.zip.sha256`

种子包 SHA256 为 `3faaf0ebfe61a825a45aa54a5ecc9a2dcd0a0de997aa0862985be008ea361e75`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-12 通过 `gh release download v0.70.0` 从远端 Release 逐个下载复核，`tools/check_release_assets.py --tag v0.70.0 --dir ... --body-file ...` 退出码 0，两个 sidecar 与 ZIP 摘要一致且 Release body 双摘要自证通过。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.70.0)

## 相对上一正式包核对（上一版本：0.69.0）

上一正式源码包已按 v0.69.0 发布后核对记录验证。本版更新了 `native/generic_sketch.cpp`、`native/generic_round.cpp`、`native/generic_pattern.cpp`、`native/generic_solid.cpp`、`native/geometry_selectors.cpp`、`native/mirror_draft_sweep.cpp`、`native/surfaces.cpp` 并新增 `native/round_per_edge.h`、`native/sketch_analytic_plane.h`、`native/edge_dihedral.h`，第三方头与许可及常驻回调 DLL 无变更。

| 项目 | 本机核对值 | 对 0.69.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.69.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `b2bdf86e787ee5a2bf0d5b85b213816bd3ee84af5cb948cd63ddb2ddea4dd414` | 升级源码后需执行 `python bridge.py build` 重编执行器并重启 MCP |
| `protk.dat` 与注册路径 | 与上一版一致 | 覆盖源码并重编 worker 后直接沿用现有原生注册 |
