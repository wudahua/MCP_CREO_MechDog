# RELEASE-0.136.0 发布记录

上一版本：0.135.1（提交 `16417c279ba58174c7e814ad894cf08b106f100f`）。本版 **0.136.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生与常驻回调 DLL 变更，须重编 `creo_worker.exe` 与常驻回调 DLL。交付 `FEAT-273`，部分交付 `FEAT-271`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.136.0

- `MCP_CREO_MechDog-0.136.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.136.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.136.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.136.0-seed-library.zip.sha256`。种子包 SHA256 为 `8234b8d544aaa6a01e920408c27c15981afa4c3c4f9a02f5fe868cec60bc16bf`。

2026-12-30 已验证 Release 503517322 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.136.0 --version 0.136.0` 为 exit 0）。官方全量单测 6552 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-273 | FEAT | 已完成（0.136.0 交付） | 0.136.0 | v0.136.0 | 合入 PR #34：`crosscad-ir` 正式锁定 `wudahua/CrossCAD-IR@v1.4.0`（`Profile 1.4.0` `frozen`），声明 `profiles_supported=["1.4","1.3","1.2","1.1","1.0"]`，离线对拍 67/67 零偏差、L1/L2 58/58 PASS；修复 `cosmetic_thread` 同轴选面、平底盲孔内螺纹与 `driving_radius` 圆弧锁定，通过 Creo 10 跨端 L3/L4 与原生 1.4 交接包导出自回放验真；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-271 | FEAT | 部分交付（0.135.0 交付 Task 1.1A/1.1B；0.136.0 交付 Task 1.2 方案 A；其余阶段开放） | 0.136.0 | v0.136.0 | 部分交付 Task 1.2 方案 A：放开受限公开 `resident_panel` `control_points`（硬编码 2 截面、无导引线、1–2 组、回调就绪边界，超界 Fail-Closed），补齐多窗口 `main_dlg_wN -> N-1` 动态控件寻址与 Creo 10 多窗口 E2E / 公开黑盒验收（`saved_file_reloaded_and_verified=true`）；`normal`/`curvature` G2 及阶段 2–5 仍开放并保持 Fail-Closed；详见[工作卡](../work-items/FEAT-271_INDUSTRIAL_SURFACE.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.135.1` 的交付边界：合入 PR #34（`FEAT-273`：CrossCAD-IR `@v1.4.0` 升锁、Profile 1.4 支持与实机编译修复）与 `codex/feat-271-task12-loft-g2`（`FEAT-271` Task 1.2 方案 A 受限公开 `resident_panel` `control_points`）。含 C++ 原生与常驻回调 DLL 变更，须重编 `creo_worker.exe` 与常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

实机验证（Windows x64 / **Creo Parametric 10.0.0.0**）：
- **CrossCAD-IR Profile 1.4（`FEAT-273`）**：4 套 CATIA/SW 原生 1.4 交接包 `final_reload` 实机回放（3 套 `PASS_CORE_STRICT` + 1 套 `catia_assoc_curved_visor_v14` 三核闭合样条插值对照 `PASS_APPROXIMATED`）、1 例真跨端冷启动无状态 L4 改参（`sw_assoc_curved_bracket_v14` `R=70 → 80 mm`），以及 2 套 Creo 10 原生 1.4 交接包（`creo_threaded_manifold_block_v14`、`creo_assoc_curved_mount_v14`）导出与独立 `final_reload` 自回放 `PASS_CORE_STRICT`（6 项指标均为 `0.0`）。
- **FEAT-271 Task 1.2 方案 A**：使用已就绪常驻回调 DLL（`cfca328469b6`）完成 Creo 10 全自动控制点放样、多窗口 `main_dlg_w2 -> control_window=1` 正例/回滚，以及公开 MCP 黑盒 `tools/live_tests/test_feat271_control_points_public_e2e.py` 正反例验收（`saved_file_reloaded_and_verified=true`）。
- **未测范围**：Creo 9 与 Creo 12.4.0.0 未执行本版实机；`FEAT-271` `normal`/`curvature` G2 与阶段 2–5 仍未开放并保持 Fail-Closed。
