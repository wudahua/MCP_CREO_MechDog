# RELEASE-0.161.0 发布记录

上一版本：0.160.0（提交 `0a229596439ca611f9750048d0ac2e1715756142`）。本版 **0.161.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-306`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.161.0

- `MCP_CREO_MechDog-0.161.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.161.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.161.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.161.0-seed-library.zip.sha256`。种子包 SHA256 为 `b0b301d7925cf5555c2753b0fd1de5e26bfa966ee2cf13683e5f9e173c3d0d7e`。

2027-01-02 已验证 Release 507707822 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.161.0 --version 0.161.0` 为 exit 0）。官方全量单测 7032 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-306 | FEAT | 已完成（0.161.0 交付） | 0.161.0 | v0.161.0 | 新增 emblem_helpers.py（多轮廓矢量徽标、居中错排微孔阵、内部防漏光遮挡板）并更新消费电子配方第 7 节，完成 PS5 DualSense V9.2 27 件中近景精修 Creo 10 实机闭环（ProFit 0 干涉、38/38 间隙全 ok、27 BREP STEP 与 7 视角目视验收）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.160.0` 的交付边界：交付并归档 FEAT-306：新增纯 Python 通用助手 emblem_helpers.py（多闭合轮廓矢量徽标 vector_emblem_loops_entities、居中错排微孔阵 staggered_micro_hole_array_entities、内部防漏光遮挡板 light_blocker_baffle_ops），更新消费电子装配配方第 7 节，并完成 PS5 DualSense V9.2 27 件中近景质感精修总装（珠光白缎面细线动作键、全周圆角盾形方向键与同心异形孔、4 环立体 PS 徽标与可见静音键/5+4 错排扬声器黑孔、降低 3.394 mm 双弧唇摇杆、第 27 件哑光黑防漏光背板与弧形底边扳机；Creo 10.0.0.0 实机 27/27 校验、A1 10/10、ProFit 精确干涉 0 对、38/38 间隙全 ok、3.07 MB 27-BREP STEP 与 7 视角目视验收） 纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
