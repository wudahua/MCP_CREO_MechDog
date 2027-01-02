# RELEASE-0.156.0 发布记录

上一版本：0.155.0（提交 `d823eaba3fedee078b8e950ef356387211c0acc1`）。本版 **0.156.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生只读采集变更（native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-299`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.156.0

- `MCP_CREO_MechDog-0.156.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.156.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.156.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.156.0-seed-library.zip.sha256`。种子包 SHA256 为 `680cf2b7a97b5aabbff5f3a3fc6ed751f7e0c28827c465a9807e8ff66ca1372d`。

2027-01-02 已验证 Release 507414664 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.156.0 --version 0.156.0` 为 exit 0）。官方全量单测 6972 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-299 | FEAT | 已完成（0.156.0 交付） | 0.156.0 | v0.156.0 | 完成模型设计意图理解全部 5 阶段（section='design_intent' DAG 与影响半径、Intent Card 6 类工程不变量自动校验、原生关系式与草图约束摘要采集、零残留参数扰动沙箱、B-Rep 哑模型意图反推与装配功能自由度图），保持 compact 24 工具与 32 KiB 预算，Creo 10.0.0.0 全阶段实机闭环通过；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.155.0` 的交付边界：交付并归档 FEAT-299（模型设计意图理解 Phase 1–4B）：新增只读虚拟 section='design_intent'（父子特征 DAG、影响半径、尺寸分层、启发式聚类与装配邻接，保持 compact 24 工具与 32 KiB 预算），新增伴生 Intent Card 语义角色与 6 类可执行工程不变量（final_reload 自动输出 intent_invariant_report 且零改写 .prt），在 native/generic_inspection.cpp 补充只读模型/特征关系式（ProRelsetRelationsGet）与草图约束类型摘要（ProSectionConstraintsGet），新增零残留参数扰动健壮性沙箱（intent_perturbation.py，PASS/BROKEN_CHILD_FEATURE/INVARIANT_VIOLATED/SILENT_NOOP），并补齐 B-Rep 无历史导入件意图反推（brep_intent_infer.py）与装配定位图/剩余自由度/间隙预警，全 5 阶段通过 Creo 10.0.0.0 实机闭环。 含 C++ 原生只读采集变更（native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
