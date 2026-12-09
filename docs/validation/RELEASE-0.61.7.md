# 发布记录 v0.61.7

2026-12-09 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.5（`v0.61.5`，提交 `717c1839eab5e6d538b9626c8ce8f5073b283da5`；`v0.61.6` 标签因 `test_compact_capabilities_maps_verified_ops_to_families` 快照隔离修复未发布 GitHub Release，本版在补齐 `reset_snapshot()` 后完成正式发布）。

## 验收范围

基于 `codex/BUG-253-frigate-round3-fixes` 合入 `main` 并补齐单测隔离后的工作树（发布提交见 `v0.61.7` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 [BUG-253](../work-items/BUG-253.md)（`mirror_plane` 与特征镜像二维反射自动翻转 `thin_side`）、[BUG-254](../work-items/BUG-254.md)（`creo_new_loft_part`/放样失败附带实测 Z 区间与 `>180°` 反绕弧定位诊断）、[BUG-255](../work-items/BUG-255.md)（`creo_capabilities` 会话已验证能力路径与家族映射修复）与 [BUG-256](../work-items/BUG-256.md)（多操作计划校验报错统一附带 `[label='...']`）。发布条件为全量单测、离线门禁、Creo 10 实机与 WorkBuddy 黑盒复验通过。使用 `tools/test_unit.py` 生成当轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5199 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report.json`（同轮 `build/unit_test_run.json`） |

实机与黑盒验证（Creo 10.0.0.0 release 42）：
- 原生重编译 `build/creo_worker.exe` 成功，Creo 10 实机验证通过：BUG-253 镜像薄壁（`5ee8f673…`，Y `[-6900, +6900]`，`4,000,000 mm³`）与叠加镜像盲切（`f9801a20…`，`3,600,000 mm³`）均 `saved_file_reloaded_and_verified=true`；BUG-255 `build/session_verified_ops.json` 自动落盘；
- WorkBuddy 实机纯黑盒四项全过：BUG-253（`e08abb44…`/`440eb60e…`，`flipped_thin_side=true`，Y `[-6900,+6900]`，体积 `4,000,000→3,600,000 mm³`，重载 true）；BUG-256（提交前拒绝返回 `operations[1]... [label='wing_pos']` 且未创建作业）；BUG-255（`5f25dd08…` 后返回 `verified_in_session_count=2`、`["sketch_dimensioning", "surface_solid"]`、`["extrude", "sketch"]`）；BUG-254（`96d541f0…` 返回 `measured Z=[-5.32907e-15, 30] mm vs requested section Z=[0, 100] mm` 与 `section 'sec_bot' arc 'bow_arc2' (sweep=348.0 deg, dir=1)`）。
- 未测范围：Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.7.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-253](../work-items/BUG-253.md) | 已有修复但待验收 | 0.61.7 | v0.61.7 | 已有修复但待验收 | 已有修复但待验收 | 镜像薄壁二维反射自动翻转 `thin_side` 已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-254](../work-items/BUG-254.md) | 已有修复但待验收 | 0.61.7 | v0.61.7 | 已有修复但待验收 | 已有修复但待验收 | 种子放样失败实测 Z 区间与 `>180°` 反绕弧定位已通过单测与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-255](../work-items/BUG-255.md) | 已有修复但待验收 | 0.61.7 | v0.61.7 | 已有修复但待验收 | 已有修复但待验收 | `creo_capabilities` 会话已验证能力路径与家族映射已通过单测、Creo 10 实机与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |
| [BUG-256](../work-items/BUG-256.md) | 已有修复但待验收 | 0.61.7 | v0.61.7 | 已有修复但待验收 | 已有修复但待验收 | 多操作计划校验报错 `[label='...']` 已通过单测与 WorkBuddy 黑盒验收；待 Creo 9/12.4 验收。 |

## 附件

- `MCP_CREO_MechDog-0.61.7-source.zip`
- `MCP_CREO_MechDog-0.61.7-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.7-seed-library.zip`
- `MCP_CREO_MechDog-0.61.7-seed-library.zip.sha256`

种子包 SHA256 为 `8394710b484d4273004704e80eaf7c7db12a22e520278454b8e7f6df0b227368`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.7)

## 相对上一正式包核对（上一版本：0.61.5）

上一正式源码包已按 v0.61.5 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更，`native/generic_verify.cpp` 有原生更新，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.61.5 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.61.5` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `fc11f20c3f0b62254d042cf65083485c3e87a4af8e509f4f663e1285b3033fee` | 因种子放样端面校验诊断原生改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 与上一版一致，支持默认 `delay_start true` 与 opt-in `allow_resident_callback_autostart` | 升级重启 MCP 服务即可，沿用现有原生注册 |
