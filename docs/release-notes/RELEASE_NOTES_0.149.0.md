# MCP_CREO_MechDog 0.149.0

上一版本：0.148.1（提交 `272d52db322eb927aeacc14f2ea08c6f91083afb`）。本版 **0.149.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_run.cpp、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-420`。

- 收紧退化短线清理阈值至 1 um、草图求解临时提精度并修复水平约束映射与顶层 design_intent_metrics 聚合，Creo 10 实机 8Bar_Elevator 13/13 单件全 PASS_CORE_STRICT。（`BUG-420`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.149.0.md)。
