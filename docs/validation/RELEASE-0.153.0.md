# RELEASE-0.153.0 发布记录

上一版本：0.152.0（提交 `e2a9f1ebdab9bef40a5e829bb7b10521d6f886c5`）。本版 **0.153.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-295`、`FEAT-296`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.153.0

- `MCP_CREO_MechDog-0.153.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.153.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.0-seed-library.zip.sha256`。种子包 SHA256 为 `f939aaed07b2cb8cd312449aa7ca027ca994ad189bef2dac3c20a5913e11d56b`。

2027-01-02 已验证 Release 507082131 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.153.0 --version 0.153.0` 为 exit 0）。官方全量单测 6924 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-295 | FEAT | 已完成（0.153.0 交付） | 0.153.0 | v0.153.0 | MD07 第一阶段（#48）为 creo_inspect_stl 增加默认关闭的 diagnose_mesh 大网格只读诊断，统计连通域、开放边、非流形边、绕向冲突与边界环，最多 100 万面；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-296 | FEAT | 已完成（0.153.0 交付） | 0.153.0 | v0.153.0 | MD07 第二阶段（#49）新增离线只读函数 classify_boundary 与 build_section_loft_plan，分类有序边界点列并从匹配平行截面生成共用索引的局部原生放样计划；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.152.0` 的交付边界：合入 MD07 第一、二批功能（PR #48、#49），为 creo_inspect_stl 增加可选的大网格拓扑与边界只读诊断（默认关闭，最多 100 万面），并新增只读边界分类与平行截面局部原生放样规划助手。纯 Python 变更，从 0.152.0 升级无需重编 creo_worker.exe 或回调 DLL。 纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
