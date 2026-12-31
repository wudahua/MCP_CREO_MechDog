# RELEASE-0.141.0 发布记录

上一版本：0.140.0（提交 `f4832466d60829fc4e0fdb9e6ad11dd77485236d`）。本版 **0.141.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python / 示例 / 配方 / 单测变更，无需重编 creo_worker.exe 或常驻回调 DLL交付 `FEAT-275`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.141.0

- `MCP_CREO_MechDog-0.141.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.141.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.0-seed-library.zip.sha256`。种子包 SHA256 为 `1da8f3ef76af5fbba940bba7efe2d93e59294f97e44142d7caced0c6d7480e27`。

2026-12-31 已验证 Release 504889851 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.141.0 --version 0.141.0` 为 exit 0）。官方全量单测 6721 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-275 | FEAT | 已完成（0.141.0 交付） | 0.141.0 | v0.141.0 | PS5 DualSense 产品级 23 件外观装配（V4）与消费电子多件装配工程配方回流，Creo 10 ProFit 精确干涉 0 对；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.140.0` 的交付边界：交付并归档 FEAT-275（PS5 DualSense 产品级外观建模与工业细节装配 V4）：基于 v0.140.0 公开能力完成 23 个独立单实体零件零硬编码 ID 建模与 8 组材质分色总装（白翼包黑芯 + 椭球回转握把端盖 + L1/R1/L2/R2 + USB-C + 12° 触摸板与双冰蓝光条 + 双凹顶蘑菇摇杆 + 动作键与分体十字键 + 功能小键与扬声器微孔阵），Creo 10 ProFit 精确干涉 0 对（0.0 mm³）、STEP 685,000 B，并回流第 16 篇消费电子多件装配工程配方与离线单测。 纯 Python / 示例 / 配方 / 单测变更，无需重编 creo_worker.exe 或常驻回调 DLL种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
