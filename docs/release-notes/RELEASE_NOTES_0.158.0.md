# MCP_CREO_MechDog 0.158.0

上一版本：0.157.0（提交 `cfa6c2a6ecdf0507067731e4361e44ba39898554`）。本版 **0.158.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_coordinates.cpp、native/sketch_solver.cpp、native/geometry_selectors.cpp、native/geometry_selectors_filter.cpp、native/import_geometry.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-303`。

- 升锁 CrossCAD-IR@v1.5.0（Profile 1.5.0 frozen），交付 RFC-004 P0-1a/P0-1b/P0-2/P0-3/P0-4/P1-3 编译/导出/原生执行能力（L1/L2 70/70，Creo 10 实机 L3 6/6 + L4 2/2 通过，CrossCAD-IR PR #144 已合入）（`FEAT-303`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.158.0.md)。
