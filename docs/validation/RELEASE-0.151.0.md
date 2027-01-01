# RELEASE-0.151.0 发布记录

上一版本：0.150.0（提交 `cd99d1ff08223d41624be87d8184321420821a84`）。本版 **0.151.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含原生选边变更，升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-421`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.151.0

- `MCP_CREO_MechDog-0.151.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.151.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.151.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.151.0-seed-library.zip.sha256`。种子包 SHA256 为 `2d30ecc810d5f6be431700130b5d49d9d4def35d61ebb7c4855a44595f08c835`。

2027-01-01 已验证 Release 506489862 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.151.0 --version 0.151.0` 为 exit 0）。官方全量单测 6869 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-421 | BUG | 已完成（0.151.0 交付） | 0.151.0 | v0.151.0 | CrossCAD-IR v1.4.4 严格校验与 Creo 10 实机回归。拒收未声明字段、未经标定的外侧切除和选区锚点。修复多特征圆周阵列分组与圆柱接缝选边，披露圆角降级和跳边计数，补齐检测摘要与启动保护；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.150.0` 的交付边界：CrossCAD-IR v1.4.4 严格校验与 Creo 10 实机回归。拒收未声明字段、未经标定的外侧切除和选区锚点。修复多特征圆周阵列分组与圆柱接缝选边，披露圆角降级和跳边计数，补齐检测摘要与启动保护。 含原生选边变更，升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
