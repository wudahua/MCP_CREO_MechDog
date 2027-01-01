# RELEASE-0.148.0 发布记录

上一版本：0.147.0（提交 `e0f51e9d422813646f817b1b19ceedf626970c25`）。本版 **0.148.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-288`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.148.0

- `MCP_CREO_MechDog-0.148.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.148.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.0-seed-library.zip.sha256`。种子包 SHA256 为 `0d5f59f3ebe924fe55c5049ba2704908cc19b73474cab33a08518688ddf10099`。

2027-01-01 已验证 Release 506029587 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.148.0 --version 0.148.0` 为 exit 0）。官方全量单测 6811 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-288 | FEAT | 已完成（0.148.0 交付） | 0.148.0 | v0.148.0 | 合入 PR #39（CrossCAD-IR Phase 8 Step 8.3）：升锁 crosscad-ir@v1.4.3，落地草图设计意图规范导出、单条约束回滚沙箱与回归单测；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.147.0` 的交付边界：合入 PR #39（CrossCAD-IR Phase 8 Step 8.3）：升锁 crosscad-ir@v1.4.3，落地草图设计意图规范导出（sketch_map.py、exporter.py）与消费端单条约束回滚沙箱（native/generic_sketch.cpp、native/sketch_solver.cpp），并补齐跨端草图设计意图单测回归。 含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
