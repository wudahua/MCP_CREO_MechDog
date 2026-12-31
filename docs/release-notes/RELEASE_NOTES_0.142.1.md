# MCP_CREO_MechDog 0.142.1

上一版本：0.142.0（提交 `9cbb1494b51982cbf9cd05a8bec2f937114ebf14`）。本版 **0.142.1**（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。纯 Skill 参考文档变更，无 Python/C++ 源码改动，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-280`。

- creo-modeling/references/surface_pitfalls.md 与 creo-mechdog-dev/references/surface_pitfalls.md：新增 Pitfall-01~04 曲面避坑卡片（弯折引导路径 G1→G0 退化防护、渐消/变宽花纹 Conic 截面选型边界与替代、端部相交草绘冗余约束与 dimensioning=auto、复杂过渡区 Style 曲面 Fail-Closed 与多站放样替代路线）
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.142.1.md)。
