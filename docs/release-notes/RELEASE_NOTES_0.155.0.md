# MCP_CREO_MechDog 0.155.0

上一版本：0.154.1（提交 `db6dca3b48c2676737e7f678eba741d0888363a8`）。本版 **0.155.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_round.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-300`、`FEAT-301`。

- 修复 native/generic_round.cpp 多边 variable_radii 独立控制点求值，新增 parting_helpers.py 与 PS5 DualSense V7 23 件真机流线分色总装（Creo 10 ProFit 0 干涉、24/24 间隙全 ok）（`FEAT-300`）。
- 新增薄壁分壳/螺柱/尖头方向键/爆炸装配助手 enclosure_helpers.py 与薄壁外壳配方第 4 节，完成 PS5 DualSense V8 26 件可拆 2.0 mm 薄壁工程总装、全量拔模 DFM 与双爆炸图（Creo 10 ProFit 0 干涉、30/30 间隙全 ok）（`FEAT-301`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.155.0.md)。
