# RELEASE-0.142.1 发布记录

上一版本：0.142.0（提交 `9cbb1494b51982cbf9cd05a8bec2f937114ebf14`）。本版 **0.142.1**（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。纯 Skill 参考文档变更，无 Python/C++ 源码改动，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-280`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.142.1

- `MCP_CREO_MechDog-0.142.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.142.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.1-seed-library.zip.sha256`。种子包 SHA256 为 `fce3c0a37f83c4253eb44dbf1da097fcd1910194399cdd4cd1ca7bdf04d3cc68`。

2026-12-31 已验证 Release 504993754 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.142.1 --version 0.142.1` 为 exit 0）。官方全量单测 6759 项、跳过 31 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-280 | FEAT | 已完成（0.142.1 交付） | 0.142.1 | v0.142.1 | 新增曲面建模避坑参考卡片 surface_pitfalls.md 并同步收录至 creo-modeling 与 creo-mechdog-dev 的 references 目录；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.142.0` 的交付边界：在 creo-modeling 与 creo-mechdog-dev 两个 Skill 中新增曲面建模避坑参考卡片 surface_pitfalls.md（引导路径连续性选型、Conic 截面 Fail-Closed 与替代、端部草绘约束冲突、Style 曲面边界与替代路线），不含任何 Python/C++ 代码变更。 纯 Skill 参考文档变更，无 Python/C++ 源码改动，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
