# RELEASE-0.145.0 发布记录

上一版本：0.144.0（提交 `11f3d5579e8acfdf4fe02c9def60f29c9179a6f3`）。本版 **0.145.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。纯 Python / 配方 / 示例 / 单测 / 文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-283`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.145.0

- `MCP_CREO_MechDog-0.145.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.145.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.145.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.145.0-seed-library.zip.sha256`。种子包 SHA256 为 `b7294bbfa207fc0a83a792e7d1bcc035c995e88ac14149d7e9df183b2b46007b`。

2026-12-31 已验证 Release 505276392 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.145.0 --version 0.145.0` 为 exit 0）。官方全量单测 6769 项、跳过 26 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-283 | FEAT | 已完成（0.145.0 交付） | 0.145.0 | v0.145.0 | 斜截面非平行放样等参防扭转预处理、消费电子分壳/刀具切齐 4 条配方与 PS5 DualSense V6 23 件实体总装实机闭环（ProFit 干涉 0 对、24/24 间隙全 ok）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.144.0` 的交付边界：交付并归档 FEAT-283：新增斜截面非平行放样离线等参重采样与防扭转对齐辅助（section_rebuild.py），沉淀 4 条消费电子分壳/刀具切齐工程配方（拆面不硬挤、16–20 点等参采样+双 3D 侧导轨、基准刀面完全穿透切齐肩键/接口、放大实体刀具切出 0.5–1.0 mm 嵌入式灯带沉槽），并完成 PS5 DualSense V6 23 件实体总装实机闭环（Creo 10 中缝 G1 1.207e-6°、ProFit 精确干涉 0 对、24/24 配对间隙全 ok、STEP 1,393,054 B、全套光学材质 5 视角聚焦图目视通过）。 纯 Python / 配方 / 示例 / 单测 / 文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
