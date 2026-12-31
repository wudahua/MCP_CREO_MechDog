# MCP_CREO_MechDog 0.139.1

上一版本：0.139.0（提交 `af7bb0b3f7a8c1898f568bb651b9888f129645fb`）。本版 **0.139.1**（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-274`。

- MD02 第二批：新增离线只读函数 check_flange_holes 与 _hole_geometry.py，联查重载法兰孔壁、上下孔口、五线净空与四向材料探针，附 16 项单测与 Creo 10 两轮实机 10 件/异常注入验证（PR #33）。（`FEAT-274`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.139.1.md)。
