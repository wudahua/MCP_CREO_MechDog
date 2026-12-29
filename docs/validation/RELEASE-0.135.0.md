# RELEASE-0.135.0 发布记录

上一版本：0.134.0（提交 `da1c5ff9198ad5a437d57cfaf151761ec63048ec`）。本版 **0.135.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 creo_worker.exe（无需重编常驻回调 DLL）。交付 `FEAT-271`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.135.0

- `MCP_CREO_MechDog-0.135.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.135.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.0-seed-library.zip.sha256`。种子包 SHA256 为 `3dbcb5ece150eaca964d7d9860d1519a9e76d75f3534a8ffa1398842ea402d36`。

2026-12-29 已验证 Release 502499674 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.135.0 --version 0.135.0` 为 exit 0）。官方全量单测 6506 项、跳过 31 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-271 | FEAT | 部分交付（Task 1.1A/1.1B 已交付 0.135.0；其余阶段开放） | 0.135.0 | v0.135.0 | 部分交付 Task 1.1A 在线接缝 G2、Task 1.1B 有效 UV 域 K/H 曲率/局部加厚风险/Draft 拔模、端点容差带探针修复及 PS5 DualSense 几何基准（Creo 12.4.0.0 实机 44/44 通过，Creo 10 未测；Task 1.2 及阶段 2–5 待开发）；详见[工作卡](../work-items/FEAT-271_INDUSTRIAL_SURFACE.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.134.0` 的交付边界：部分交付 FEAT-271（Task 1.1A 在线接缝 G2 与 Task 1.1B 有效 UV 域 K/H 曲率、局部凹半径/加厚风险与 Draft 拔模），修复边界 PRO_UV_AMBIGUOUS 端点探针缺陷并补齐 PS5 DualSense 参考几何基准与实机驱动；Task 1.2 及阶段 2–5 仍开放。 含 C++ 原生变更，须重编 creo_worker.exe（无需重编常驻回调 DLL）。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

实机验证（**Creo 12.4.0.0，`release_numeric=44`，非 Creo 10**；本机未安装 Creo 10，经用户确认以 Creo 12.4.0.0 替代验收，Creo 10 未测）：`tools/live_tests/test_feat271_surface_quality_live.py --live --confirm-session-usable` 运行 Run 4（41/41 通过，`190.02s`，`build/feat270_surface_quality_live_20261229-211847/report.json`）、补齐 30° 斜平面后的 Run 5（44/44 通过，`182.32s`，`build/feat270_surface_quality_live_20261229-212254/report.json`），以及合并 `v0.134.0` 重编 `creo_worker.exe`（`worker_sha256=71e3c66a89af145196194ad71bd922c35f720b68b72342adf0ec4f35d3bc71f1`）后的复验（44/44 通过，`208.19s`，`build/feat271_surface_quality_live_20261229-221016/report.json`）；12 个模型均 `saved_file_reloaded_and_verified=true`，全部只读检查前后 `revision` 不变。未交付范围：Task 1.2（Loft Normal/G2 探针）及阶段 2–5 仍未开发并保持 Fail-Closed。
