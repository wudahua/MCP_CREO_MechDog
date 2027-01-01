# MCP_CREO_MechDog 0.148.0

上一版本：0.147.0（提交 `e0f51e9d422813646f817b1b19ceedf626970c25`）。本版 **0.148.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-288`。

- 合入 PR #39（CrossCAD-IR Phase 8 Step 8.3）：升锁 crosscad-ir@v1.4.3，落地草图设计意图规范导出、单条约束回滚沙箱与回归单测。（`FEAT-288`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.148.0.md)。
