# RELEASE-0.131.2 发布记录

上一版本：0.131.1（提交 `24cc036c21c5aa95aa3420a8ef497773ac2fce74`）。本版 **0.131.2**（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，已重编 `creo_worker.exe`。交付 `BUG-410`、`BUG-411`、`BUG-412`、`BUG-413` 与 `DEV-153`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.131.2

- `MCP_CREO_MechDog-0.131.2-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.2-source.zip.sha256`。
- `MCP_CREO_MechDog-0.131.2-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.2-seed-library.zip.sha256`。种子包 SHA256 为 `0e96d9574b8aa8cb3ce6ddd665b1dd2560166b665400824fc6bd6307b148a508`。

2026-12-29 已验证 Release 502154427 的四个附件、两份校验文件及正文。官方全量单测 6485 项、跳过 29 项、0 失败 0 错误，详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-410 | BUG | 已完成（0.131.2 交付） | 0.131.2 | v0.131.2 | 装配默认 `fit="tight"` 按组件实体 tessellation 并集紧包络取景，Creo 12.4 实测两套装配包围盒与期望一致、宽像素占比约 0.34。 |
| BUG-411 | BUG | 已完成（0.131.2 交付） | 0.131.2 | v0.131.2 | `summary`/`compact` 与导出回执统一一份合并精简 `preview` 并去重，保留取景字段与 `datum_display` 隐藏/恢复计数。 |
| BUG-412 | BUG | 已完成（0.131.2 交付） | 0.131.2 | v0.131.2 | 组件记录新增 `source_model_name`，Creo 12.4 实测 8 个组件全部返回本机源零件名。 |
| BUG-413 | BUG | 已完成（0.131.2 交付） | 0.131.2 | v0.131.2 | 显式 `dir` 且 ≤300° 的 `ARC_MAJOR_SWEEP` 降为 `info`，自动推断大弧与 >300° 保持原级别。 |
| DEV-153 | DEV | 已完成（0.131.2 交付） | 0.131.2 | v0.131.2 | `creo-modeling` 手册补齐 `plans/*.plan.json` 原生阶段计划交付包重放路由与命名/取景口径。 |

## 验证与前版核对

本机 Windows x64 / Creo 12.4.0.0 实机复验（`build/live_bug404_405_406/report_v0.131.2.json`，`success=true`）：两套装配 `asm_mx_pcb`（包围盒 `[25.0, 25.0, 25.1492]` mm）与 `asm_mx_plate`（`[15.6, 15.6, 18.6]` mm）默认 `fit="tight"` 导出均 `status=succeeded`，`viewport_model_bbox_basis=solid_tessellation`、`viewport_bbox_excludes_hidden_curves=true`，JPEG 模型宽像素占比 `0.341`/`0.342`；`creo_inspect_model(section="components")` 8 个组件全部带 `source_model_name`（`cmx_mx_down_pcb` 等），`creo_list_components` 一致；`creo_get_job(detail="compact")` 的 `result.preview` 与 `summary` 完全相等且 `operations[0]` 无重复 `preview`，`datum_display` 保留 `option_count=13`/`hidden_count=13`/`restored_count=13` 与隐藏曲线计数（32/1506）。

本记录不宣称全量单测通过；官方单测由发布流程在合入 `main` 后于普通 PowerShell 运行并绑定 `build/unit_test_report.json`。

原生文件本机重编摘要如下（`worker_build_identity.identity_status=verified`）：

| 文件 | SHA256 |
| --- | --- |
| creo_blend_loader.dll | 059c9101ffad6e6bf9b45f48f717d98a297023f3fa5f982da8e1fc14d538bd29 |
| creo_blend_sync.dll | 25aa0c9e471c38706fac04b70ac16334288ed47341306b84f4b3142729635f8d |
| creo_worker.exe | c8e8c9fe3ee1f711c4e43f8959b3f43a61b3bc4fad3f6578989b6e4aaa7f65dd |
