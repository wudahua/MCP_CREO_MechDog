# MCP_CREO_MechDog 0.128.6 版本说明

2026-12-28 PATCH，上一版本：0.128.5。含 C++ 原生变更，已重编 `creo_worker.exe`。公开工具 130，默认 compact 20，服务声明 L2。

## BUG-395

修复 CrossCAD-IR 1.2 装配导出中的 3 项跨内核契约与几何朝向问题（响应 CrossCAD-IR PR #39 评审意见）：

1. **平面外法向朝向符号**（`native/ir_source_section.cpp`）：`sample_surface` 读取 `ProSurfacedata.orient`，输出 `surface_orient`（`"out"` / `"in"` / `"none"`），并对 `PRO_SURF_ORIENT_IN` 的实体面将法向乘以 `-1.0`（保留基准面/曲面片 `PRO_SURF_ORIENT_NONE` 原法向），消除贴合底面外法向反向问题。
2. **无向同轴 `concentric` 规范化**（`src/creo_mechdog/crosscad/assembly_export.py`）：`crosscad-ir/1.2` 装配导出对 `concentric` 省略 `"alignment"`（避免与 `coincident` 极性矛盾），并将无向圆柱轴 `dir` 归一化至正半空间（消除 `-0.0`）。
3. **补齐 `sides[].kind`**（`src/creo_mechdog/crosscad/assembly_export.py`）：`crosscad-ir/1.2` 装配导出为 `concentric` 两侧补 `"kind": "axis"`、为 `coincident` 等面配合两侧补 `"kind": "face"`，与 `lock` 的 `"kind": "component"` 及仓内既有纯 Layer 1 装配包结构一致。

已通过 Creo 10.0.0.0 重编 worker 只读重导出 `p2a_bushing.asm` 与独立自回放 `PASS_CORE_STRICT` 6/6 零偏差验收。升级方需使用新 `creo_worker.exe` 并重连 MCP。未测 Creo 9/12、SolidWorks 和 CATIA。

见[发布记录](../validation/RELEASE-0.128.6.md)。
