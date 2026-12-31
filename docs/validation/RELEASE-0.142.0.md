# RELEASE-0.142.0 发布记录

上一版本：0.141.1（提交 `5b9a5ac2b56f8005e65823a0e5814f518aafa0fa`）。本版 **0.142.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（surface_loft 曲线引用核验与工艺预检、曲线连续性采样报告、预览曲线导入特征临时隐藏、quilt_merge 闭合回执），已重编 creo_worker.exe（无需重编常驻回调 DLL）。交付 `BUG-415`、`FEAT-277`、`FEAT-278`、`FEAT-279`、`BUG-416`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.142.0

- `MCP_CREO_MechDog-0.142.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.142.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.0-seed-library.zip.sha256`。种子包 SHA256 为 `a2bad79679c7f7788e7696213f401f93c3053e31f627f1d87ce7bf8e9aca0629`。

2026-12-31 已验证 Release 504974827 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.142.0 --version 0.142.0` 为 exit 0）。官方全量单测 6759 项、跳过 31 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-415 | BUG | 已完成（0.142.0 交付） | 0.142.0 | v0.142.0 | surface_loft 核验真实 PRO_CURVE 曲线类型，唯一单曲线特征自动解引用并披露 resolved_from_feature_id；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-277 | FEAT | 已完成（0.142.0 交付） | 0.142.0 | v0.142.0 | surface_loft 新增 craft_precheck 非阻断工艺告警、相邻重合截面硬拒绝与 32 截面上限契约披露；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-278 | FEAT | 已完成（0.142.0 交付） | 0.142.0 | v0.142.0 | curve_from_points(include_continuity=True) 多分辨率切向跳变收敛比、G0 判据与最小曲率半径报告；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-279 | FEAT | 已完成（0.142.0 交付） | 0.142.0 | v0.142.0 | creo_inspect_model features 支持 include_geometry_ids 直出曲线几何 ID，view_matrix 报错写明约定，creo_capabilities 补 Fail-Closed 目录与回调 enable_autostart 生效边界说明；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-416 | BUG | 已完成（0.142.0 交付） | 0.142.0 | v0.142.0 | 预览临时隐藏并恢复纯曲线导入特征（curve_from_points 辅助曲线不再遮挡截图），回执披露 hidden_curve_import_feature_count；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.141.1` 的交付边界：修复 surface_loft 特征 ID 被当作曲线几何 ID 导致特征不完整；新增放样工艺预检与相邻重合拒绝、曲线连续性多分辨率报告、features 曲线几何 ID 直出、预览纯曲线导入特征临时隐藏、未开放曲面能力 Fail-Closed 显式目录与 fluted_l_handle 配方及 creo-modeling Skill 护栏。 含 C++ 原生变更（surface_loft 曲线引用核验与工艺预检、曲线连续性采样报告、预览曲线导入特征临时隐藏、quilt_merge 闭合回执），已重编 creo_worker.exe（无需重编常驻回调 DLL）。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
