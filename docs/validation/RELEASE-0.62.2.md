# 发布记录 v0.62.2

2026-12-09 PATCH，公开工具 121，内置种子 12 枚。上一版本：0.62.1（`v0.62.1`，提交 `ec88cc10dbe70cbe7ea42874bf860b3859a2380f`）。

## 验收范围

基于 `codex/feedback-20261209-edge-selection` 合入 `main` 后的工作树（发布提交见 `v0.62.2` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付 [BUG-263](../work-items/BUG-263.md)（`edge_filter` 命中数模式与逐边摘要）、[BUG-264](../work-items/BUG-264.md)（round/chamfer sequential 失败逐 reference 探测）、[FEAT-130](../work-items/FEAT-130.md)（`on_reference_failure="skip_failed"` 逐边降级）、[BUG-265](../work-items/BUG-265.md)（`reference_mode="batch"` 别名）、[FEAT-131](../work-items/FEAT-131.md)（`inspection_summary.round_chamfer_inventory`）、[BUG-266](../work-items/BUG-266.md)（边记录 `length_mm`/`curve_radius_mm`）与 [DEV-121](../work-items/DEV-121.md)（references 能力页分页预算 4 倍）。发布条件为全量单测、离线门禁与 Creo 10 实机验证通过；WorkBuddy 黑盒与 Creo 9/12.4 实机不在本轮已测范围。使用 `tools/test_unit.py` 生成本轮测试证据，源码包由 `tools/package.py` 读取同轮报告与运行状态。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`，风格检查与全量单测见下表；单测报告与运行状态同源，源码包阶段按受测源码指纹复核。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0 |
| 全量单测 | 通过（5223 项 / 跳过 14 / 0 失败 / 0 错误） |
| 单测报告 | `build/unit_test_report.json`（同轮 `build/unit_test_run.json`） |

实机验证（Creo 10.0.0.0 release 42，`tools/live_tests/test_bug263_feat131_live.py` 第 7 次运行，模型 `d9abbda8ba1a4515845a800deb04328c`）：

- `expected_count=99` 的 exact 拒绝消息含 8 条命中边逐条端点与长度，`edge_filter_matches` 随回执返回；
- `expected_count_mode="closest"` + `near_point_mm=[60,30,20]` + `reference_mode="batch"` 一次建成 4 条孔口圆边 R2，`saved_file_reloaded_and_verified=true`；
- sequential 圆角失败返回 `reference_probe` 与失败 `reference_index`；`on_reference_failure="skip_failed"` 实测 1 边跳过、2 边保留且重载 true；
- `inspection_summary.round_chamfer_inventory` 聚合出 R2×1 / R3×2 / 倒角 2.54×45°；`inspect_model(edges)` 返回圆弧 25.13 / 半径 8.00、直边 120.00；
- references 能力页 11 类引用语法离线整读单页 complete（无翻页）。

未测范围：WorkBuddy 黑盒未做；Creo 9 与 Creo 12.4 实机未验；P03 桨尖原件场景与 R177.8 大圆角原件场景未复建（以同机制等价场景验证）；`at_least` 模式与多失败 `skip_failed`、chamfer 的 `skip_failed` 仅单测覆盖；失败 job 回执的 matches 保留未单独断言；真实目录 references 序列化保持在 32 KiB 内，未实机构造 >32 KiB 翻页。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.62.2.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [BUG-263](../work-items/BUG-263.md) | 已有修复但待验收 | 0.62.2 | v0.62.2 | 已有修复但待验收 | 已有修复但待验收 | 命中数模式与逐边摘要已通过单测与 Creo 10 实机；待 WorkBuddy 黑盒与 Creo 9/12.4。 |
| [BUG-264](../work-items/BUG-264.md) | 已有修复但待验收 | 0.62.2 | v0.62.2 | 已有修复但待验收 | 已有修复但待验收 | 逐 reference 探测已通过单测与 Creo 10 实机单失败分支；多失败分支待验。 |
| [FEAT-130](../work-items/FEAT-130.md) | 已有修复但待验收 | 0.62.2 | v0.62.2 | 已有修复但待验收 | 已有修复但待验收 | `skip_failed` 已通过单测与 Creo 10 实机（1 跳 2 留）；chamfer 分支与多失败场景待验。 |
| [BUG-265](../work-items/BUG-265.md) | 已有修复但待验收 | 0.62.2 | v0.62.2 | 已有修复但待验收 | 已有修复但待验收 | `batch` 别名已通过单测与 Creo 10 实机；其他非法值入口未逐项复核。 |
| [FEAT-131](../work-items/FEAT-131.md) | 已有修复但待验收 | 0.62.2 | v0.62.2 | 已有修复但待验收 | 已有修复但待验收 | 圆角/倒角清单已通过单测与 Creo 10 实机；TXT 自动比对不在范围。 |
| [BUG-266](../work-items/BUG-266.md) | 已有修复但待验收 | 0.62.2 | v0.62.2 | 已有修复但待验收 | 已有修复但待验收 | 边长与圆弧半径已通过单测与 Creo 10 实机；单位未知场景按不输出处理。 |
| [DEV-121](../work-items/DEV-121.md) | 已有修复但待验收 | 0.62.2 | v0.62.2 | 已有修复但待验收 | 已有修复但待验收 | 分页预算已通过单测与离线整读；>32 KiB 实机构造待验。 |

## 附件

- `MCP_CREO_MechDog-0.62.2-source.zip`
- `MCP_CREO_MechDog-0.62.2-source.zip.sha256`
- `MCP_CREO_MechDog-0.62.2-seed-library.zip`
- `MCP_CREO_MechDog-0.62.2-seed-library.zip.sha256`

种子包 SHA256 为 `28d7defb01d61cf3eaa0d005a9b951645fa12bf2e4cf414f7b9a9af7ac22d9a0`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-10 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.62.2` 退出码 0，两个 sidecar 与 ZIP 摘要一致。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.2)

## 相对上一正式包核对（上一版本：0.62.1）

上一正式源码包已按 v0.62.1 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更；`native/generic_round.cpp`、`native/geometry_selectors.cpp` 与 `native/generic_inspection.cpp` 有原生改动，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.62.1 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.62.1` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `4c6f69f4dddee2da810c138fc03683607f11a4f54c9c357dd5b7740dac70c969` | 因圆角/边选择器/边检查原生改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 与上一版一致，支持默认 `delay_start true` 与 opt-in `allow_resident_callback_autostart` | 升级重启 MCP 服务即可，沿用现有原生注册 |
