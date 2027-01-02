# RELEASE-0.162.0 发布记录

上一版本：0.161.0（提交 `b81039319ad6ae25d711d2f008a7b5d28981554d`）。本版 **0.162.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、依赖与 CI 更新，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-307`、`FEAT-308`、`FEAT-309`、`DEV-156`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.162.0

- `MCP_CREO_MechDog-0.162.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.162.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.162.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.162.0-seed-library.zip.sha256`。种子包 SHA256 为 `3438392ead740b226617ef5874876b0138055c2139716711a1c9b73eb3551928`。

2027-01-02 已验证 Release 507772153 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.162.0 --version 0.162.0` 为 exit 0）。官方全量单测 7053 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-307 | FEAT | 已完成（0.162.0 交付） | 0.162.0 | v0.162.0 | #53 分段装配计划绑定源件修订和文件摘要，按已核验的末端基准面连接下一件，源件编辑后须显式刷新装配；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-308 | FEAT | 已完成（0.162.0 交付） | 0.162.0 | v0.162.0 | #54 估算各内部截面两侧的转角，任一采样超限即停止生成跨缝平滑放样候选；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-309 | FEAT | 已完成（0.162.0 交付） | 0.162.0 | v0.162.0 | #55 按轮廓偏差自适应选层并分段，独立核验重载后的采样误差，分界处须提供两侧测量值；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| DEV-156 | DEV | 已完成（0.162.0 交付） | 0.162.0 | v0.162.0 | 依赖清单、锁文件及 CI 一致性样例同步升至 crosscad-ir @v1.5.1，交换 Profile 保持 1.5.0；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.161.0` 的交付边界：MD07 支持按源件版本规划分段装配、筛选跨缝平滑放样、自适应选层并核验接缝两侧采样误差。crosscad-ir 与 CI 样例同步升锁至 @v1.5.1，交换 Profile 保持 1.5.0。 纯 Python、依赖与 CI 更新，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
