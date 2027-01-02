# RELEASE-0.159.0 发布记录

上一版本：0.158.0（提交 `2b7bddbe479eed37606fc8e344abf8686347cd1c`）。本版 **0.159.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-304`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.159.0

- `MCP_CREO_MechDog-0.159.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.159.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.159.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.159.0-seed-library.zip.sha256`。种子包 SHA256 为 `57c4d71addfe5e7eefb1870f3898aaa2c7ce02d6eece612ac1417bafe674816b`。

2027-01-02 已验证 Release 507623267 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.159.0 --version 0.159.0` 为 exit 0）。官方全量单测 7004 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-304 | FEAT | 已完成（0.159.0 交付） | 0.159.0 | v0.159.0 | 扩展 parting_helpers.py（多顶点圆角、同源互补双色分壳、共形肩槽键帽）并更新消费电子配方第 6 节，完成 PS5 DualSense V9.1 26 件总装 Creo 10 实机闭环（ProFit 0 干涉、33/33 间隙全 ok、肩键 4 站突出量 3.18–3.63 mm、2.89 MB STEP 与 6 视角目视验收）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.158.0` 的交付边界：交付并归档 FEAT-304：扩展 parting_helpers.py（多顶点圆角轮廓 rounded_polygon_entities、同源互补双色分壳切除 complementary_dual_tone_cut_ops、共形槽帽 conformal_bay_and_cap_entities），更新消费电子装配配方第 6 节，并完成 PS5 DualSense V9.1 26 件流线轮廓与贯通式黑白夹心分色总装（Creo 10.0.0.0 实机 26/26 保存重载、A1 10/10、ProFit 精确干涉 0 对、33/33 间隙全 ok、肩键 4 站突出量 3.18–3.63 mm、2.89 MB STEP 与 6 视角目视验收）。 纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
