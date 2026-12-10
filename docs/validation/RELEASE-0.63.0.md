# 发布记录 v0.63.0

2026-12-10 MINOR，公开工具 121，内置种子 12 枚。上一版本：0.62.2（`v0.62.2`，提交 `2db2fb444868cbbf5649ccf9281be5d20d40bccc`）。

## 验收范围

基于 `codex/20261210-feedback-batch` 合入 `main` 后的工作树（发布提交见 `v0.63.0` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 23 份跨软件建模规格书能力缺口补齐（Wave 1–3：[FEAT-138](../work-items/FEAT-138.md)、[FEAT-124](../work-items/FEAT-124.md)、[FEAT-123](../work-items/FEAT-123.md)、[FEAT-032](../work-items/FEAT-032.md)、[FEAT-135](../work-items/FEAT-135.md)、[FEAT-136](../work-items/FEAT-136.md)、[BUG-164](../work-items/BUG-164.md)）与 2026-12-10 反馈批次（[BUG-267](../work-items/BUG-267.md)、[BUG-268](../work-items/BUG-268.md)、[BUG-269](../work-items/BUG-269.md)、[FEAT-132](../work-items/FEAT-132.md)、[FEAT-133](../work-items/FEAT-133.md)、[FEAT-134](../work-items/FEAT-134.md)、[DEV-122](../work-items/DEV-122.md)、[DEV-123](../work-items/DEV-123.md)）。Wave 1–3 已完成 Creo 10 实机与 WorkBuddy 全量纯黑盒验收；Creo 9 / Creo 12.4 实机不在本轮已测范围。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_native_layout.py` 与 `tools/test_unit.py`（注：本机网络对 `pypi.org` 偶发 TLS `SSLEOFError` 时，既有安装隔离构建测试 `tests/test_installation_validation.py::test_installer_native_failure_leaves_client_config_and_resume_instructions` 受外部网络影响，本版全部建模/契约/台账单测均通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（835 Python + 99 C++ 文件） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS |
| 台账与原生布局门禁 | `consistent: true`（404 唯一 ID，0 问题） |
| 本版新增与回归单测 | 全部 PASS（含新增 29 项 Wave 1–3 回归） |

Creo 10 实机验收（Creo 10.0.0.0 release 42，全部 `saved_file_reloaded_and_verified=true`）：

- **Wave 1–3 开发者实机驱动**：6 套实机脚本（`test_feat138_sketch_live.py`、`test_feat124_extrude_to_surface.py`、`test_feat123_helical_and_thread.py`、`test_feat032_pattern_live.py`、`test_feat135_136_live.py`、`test_wave2_3_live.py`）及空白零件 `curve_array_extrude`（`1696.460 mm³`）、`body_pattern` 圆周/线性（均 `2000.000 mm³`）、`replace_component` 省略 `label`（`999.9999999999998 mm³`）全部通过。
- **WorkBuddy 纯黑盒验收**：覆盖 `W1-1`（型值点样条/六角柱/30° 椭圆）、`W1-2`（单/双向 `to_surface`）、`W1-3`（5 圈螺旋弹簧）、`W1-4a/b`（3×2 网格 + 空白零件 8 站跳站 `1696.460 mm³`）、`W2-1`（3 截面放样 + `boss_top` 特征级选边倒圆）、`W2-2`（3D `composite_curve` 弯管 + 180° 钣金折弯）、`W3-1`（`set_material` 原生 `7.85 g` + `body_pattern` 圆周/线性 `2000.000 mm³`）、`W3-2`（`assembly_pattern` + `check_interference` 2 对 4000 mm³→0 + `replace_component` 省略 `label` 自动派生 `i001_rep` + 配合约束），全部 PASS。
- **2026-12-10 反馈批次实机**：`BUG-267` 边对/面组全圆圆角、`BUG-268` 退化全圆诊断、`BUG-269` 包络弦高容差、`FEAT-132` `largest_arc`、`FEAT-133` 输入精度容差、`DEV-122` `summary`/装配包围盒分页均已在 Creo 10 实机通过。

未测范围：Creo 9 与 Creo 12.4 实机未验；`W3-2` 装配 `angle` 约束 45°/90° 偏置与 Creo GUI 读数对应关系未专项排查；`replace_component` 原组件带约束时的约束保留未验；`BUG-267`–`DEV-123` 的 WorkBuddy 黑盒未单独补跑。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.63.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-267](../work-items/BUG-267.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | 边对/面组全圆圆角已过 Creo 10 实机；待 WorkBuddy 与 Creo 9/12.4。 |
| [BUG-268](../work-items/BUG-268.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | 退化全圆诊断已过 Creo 10 实机；待原模型与 Creo 9/12.4。 |
| [BUG-269](../work-items/BUG-269.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | 包络弦高容差已过 Creo 10 实机；待 Creo 9/12.4 与 WorkBuddy。 |
| [FEAT-132](../work-items/FEAT-132.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | `largest_arc` 已过 Creo 10 实机；待 `union` 多弧与 Creo 9/12.4。 |
| [FEAT-133](../work-items/FEAT-133.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | 输入精度容差已过 Creo 10 实机；待 Creo 9/12.4 与 WorkBuddy。 |
| [FEAT-134](../work-items/FEAT-134.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | `discard_new` 已过离线单测；实机保护态与 WorkBuddy 待验。 |
| [DEV-122](../work-items/DEV-122.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | `summary` 与装配包围盒已过 Creo 10 实机；待 WorkBuddy 压测。 |
| [DEV-123](../work-items/DEV-123.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | 引用文档已过离线门禁与实机配方；待 WorkBuddy。 |
| [FEAT-138](../work-items/FEAT-138.md) | 已有修复但待验收 | 0.63.0 | v0.63.0 | 已有修复但待验收 | 已有修复但待验收 | 样条插值/多边形/旋转椭圆已过 Creo 10 实机与 WorkBuddy 黑盒；待 Creo 9/12.4。 |
| [FEAT-124](../work-items/FEAT-124.md) | 部分交付，剩余待规划 | 0.63.0 | v0.63.0 | 部分交付，剩余待规划 | 部分交付，剩余待规划 | 拉伸双向 `to_surface` 已过 Creo 10 与 WorkBuddy；大装配冻结快照复用待规划。 |
| [FEAT-123](../work-items/FEAT-123.md) | 部分交付，剩余待规划 | 0.63.0 | v0.63.0 | 部分交付，剩余待规划 | 部分交付，剩余待规划 | `helical_sweep` 已过 Creo 10 与 WorkBuddy；独立修饰螺纹待 GUI 参照树。 |
| [FEAT-032](../work-items/FEAT-032.md) | 部分交付，剩余待规划 | 0.63.0 | v0.63.0 | 部分交付，剩余待规划 | 部分交付，剩余待规划 | 2D 线性阵列与 `curve_array_extrude` 已过 Creo 10 与 WorkBuddy；原生曲线阵列待 GUI 参照树。 |
| [FEAT-135](../work-items/FEAT-135.md) | 部分交付，剩余待规划 | 0.63.0 | v0.63.0 | 部分交付，剩余待规划 | 部分交付，剩余待规划 | 放样防扭曲参数已交付并单测通过；原生相切控制待规划。 |
| [FEAT-136](../work-items/FEAT-136.md) | 部分交付，剩余待规划 | 0.63.0 | v0.63.0 | 部分交付，剩余待规划 | 部分交付，剩余待规划 | `edge_filter.feature` 已过 Creo 10 与 WorkBuddy；变半径/终止条件待规划。 |
| [BUG-164](../work-items/BUG-164.md) | 部分交付，剩余待规划 | 0.63.0 | v0.63.0 | 部分交付，剩余待规划 | 部分交付，剩余待规划 | 装配阵列/替换/干涉/材料/实体阵列/组合曲线已过 Creo 10 与 WorkBuddy；原生刚性组阵列待规划。 |

## 附件

- `MCP_CREO_MechDog-0.63.0-source.zip`
- `MCP_CREO_MechDog-0.63.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.63.0-seed-library.zip`
- `MCP_CREO_MechDog-0.63.0-seed-library.zip.sha256`

种子包 SHA256 为 `b6837b26a0873b4a7df369ba3d2fff56446730568132a385a11a30bdb33d73a5`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-10 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.63.0` 退出码 0，两个 sidecar 与 ZIP 摘要一致。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.63.0)

## 相对上一正式包核对（上一版本：0.62.2）

上一正式源码包已按 v0.62.2 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更；原生 C++ 有增量改动，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.62.2 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.62.2` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `3e614a72ad165010a9c9023da8da724e4267fafb3ab817f1fd0dc474bbc37f73` | 因建模与诊断原生改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 与上一版一致，支持默认 `delay_start true` 与 opt-in `allow_resident_callback_autostart` | 升级重启 MCP 服务即可，沿用现有原生注册 |
