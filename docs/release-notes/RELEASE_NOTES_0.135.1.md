# MCP_CREO_MechDog 0.135.1

上一版本：0.135.0（提交 `9430e0ad0bae2504e95ef019437e8deb99041304`）。本版 **0.135.1**（2026-12-30 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-265`、`FEAT-272`。

- 新增离线只读函数 check_through_hole_z 与 check_boss_height_z，抽离共享 +Z 探针解析 _z_probe.py 并保留 check_blind_hole_z 兼容性（PR #28）。（`FEAT-265`）。
- MD02 首批：新增离线只读函数 compare_hole_pattern，按独立设计逐孔核验圆孔/方孔孔型、直径、中心位置与方位角并保留每孔偏差（PR #32）。（`FEAT-272`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.135.1.md)。
