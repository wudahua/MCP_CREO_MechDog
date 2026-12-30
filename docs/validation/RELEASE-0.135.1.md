# RELEASE-0.135.1 发布记录

上一版本：0.135.0（提交 `9430e0ad0bae2504e95ef019437e8deb99041304`）。本版 **0.135.1**（2026-12-30 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-265`、`FEAT-272`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.135.1

- `MCP_CREO_MechDog-0.135.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.135.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.1-seed-library.zip.sha256`。种子包 SHA256 为 `c84eceb6203ca81b563d51b96ae1999e242c23e7e805cfe5d7db72cda25bafb8`。

2026-12-30 已验证 Release 503241365 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.135.1 --version 0.135.1` 为 exit 0）。官方全量单测 6531 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-265 | FEAT | 已完成（0.135.1 交付） | 0.135.1 | v0.135.1 | 新增离线只读函数 check_through_hole_z 与 check_boss_height_z，抽离共享 +Z 探针解析 _z_probe.py 并保留 check_blind_hole_z 兼容性（PR #28）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-272 | FEAT | 已完成（0.135.1 交付） | 0.135.1 | v0.135.1 | MD02 首批：新增离线只读函数 compare_hole_pattern，按独立设计逐孔核验圆孔/方孔孔型、直径、中心位置与方位角并保留每孔偏差（PR #32）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.135.0` 的交付边界：合入 PR #28 与 PR #32，交付离线通孔五线净空与凸台外露高度核验（FEAT-265）及安装孔孔型/直径/阵列位置逐孔比对（FEAT-272 / MD02）。 纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
