# MCP_CREO_MechDog 0.161.0

上一版本：0.160.0（提交 `0a229596439ca611f9750048d0ac2e1715756142`）。本版 **0.161.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-306`。

- 新增 emblem_helpers.py（多轮廓矢量徽标、居中错排微孔阵、内部防漏光遮挡板）并更新消费电子配方第 7 节，完成 PS5 DualSense V9.2 27 件中近景精修 Creo 10 实机闭环（ProFit 0 干涉、38/38 间隙全 ok、27 BREP STEP 与 7 视角目视验收）（`FEAT-306`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.161.0.md)。
