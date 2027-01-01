# RELEASE-0.149.0 发布记录

上一版本：0.148.1（提交 `272d52db322eb927aeacc14f2ea08c6f91083afb`）。本版 **0.149.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_run.cpp、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-420`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.149.0

- `MCP_CREO_MechDog-0.149.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.149.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.149.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.149.0-seed-library.zip.sha256`。种子包 SHA256 为 `aacdccc040bce969a722977d96e1e9b94fa4e83c81698b906353409a96745dd5`。

2027-01-01 已验证 Release 506153405 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.149.0 --version 0.149.0` 为 exit 0）。官方全量单测 6835 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-420 | BUG | 已完成（0.149.0 交付） | 0.149.0 | v0.149.0 | 收紧退化短线清理阈值至 1 um、草图求解临时提精度并修复水平约束映射与顶层 design_intent_metrics 聚合，Creo 10 实机 8Bar_Elevator 13/13 单件全 PASS_CORE_STRICT；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.148.1` 的交付边界：合入 PR #41（BUG-420 / CrossCAD-IR Phase 8 Wave 2 修复）：将隐式退化短线清理阈值收紧至 1 um 保留 R12 真实 2 um 短边，草图求解期间临时提高 Creo 推断尺寸小数位数并修复两点水平约束坐标映射与超阈值回滚保护，修复顶层 design_intent_metrics 聚合回执，补齐回归单测与黑盒场景。 含 C++ 原生变更（native/generic_run.cpp、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
