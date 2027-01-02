# MCP_CREO_MechDog 0.156.0

上一版本：0.155.0（提交 `d823eaba3fedee078b8e950ef356387211c0acc1`）。本版 **0.156.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生只读采集变更（native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-299`。

- 完成模型设计意图理解全部 5 阶段（section='design_intent' DAG 与影响半径、Intent Card 6 类工程不变量自动校验、原生关系式与草图约束摘要采集、零残留参数扰动沙箱、B-Rep 哑模型意图反推与装配功能自由度图），保持 compact 24 工具与 32 KiB 预算，Creo 10.0.0.0 全阶段实机闭环通过。（`FEAT-299`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.156.0.md)。
