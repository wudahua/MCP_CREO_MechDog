# MCP_CREO_MechDog 0.134.0

上一版本：0.133.0（提交 `64c9de594a7e7796d49c02721fd47d7728b52c41`）。本版 **0.134.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 改动，须重编 creo_worker.exe。交付 `FEAT-270`。

- 用 SMT_THICKNESS 驱动折边偏移，用尺寸关系式联动矩形片体，预分配 ProRelsetRelationsGet 数组并复测无状态二改（`FEAT-270`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.134.0.md)。
