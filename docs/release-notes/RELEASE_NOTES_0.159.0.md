# MCP_CREO_MechDog 0.159.0

上一版本：0.158.0（提交 `2b7bddbe479eed37606fc8e344abf8686347cd1c`）。本版 **0.159.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-304`。

- 扩展 parting_helpers.py（多顶点圆角、同源互补双色分壳、共形肩槽键帽）并更新消费电子配方第 6 节，完成 PS5 DualSense V9.1 26 件总装 Creo 10 实机闭环（ProFit 0 干涉、33/33 间隙全 ok、肩键 4 站突出量 3.18–3.63 mm、2.89 MB STEP 与 6 视角目视验收）。（`FEAT-304`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.159.0.md)。
