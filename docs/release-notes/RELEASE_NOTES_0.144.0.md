# MCP_CREO_MechDog 0.144.0

上一版本：0.143.0（提交 `803c50b1de8bd2112ab84ed9f3eff68cbaada496`）。本版 **0.144.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（surface_quality.cpp、surface_quality_core.h、point_probe.cpp、assembly_constraints.cpp、preview.h、generic_dispatch.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-282`。

- 原生曲面求值（能力 A1）：扩展 creo_inspect_surface_quality 与 native/surface_quality.cpp，支持实体面与面组 Quilt 的射线与最近投影求值，返回精确点、外法向、正交切向标架与最小曲率半径，未命中/歧义 Fail-Closed。
- 装配配对最小间隙防浮空（能力 A2）：扩展 creo_check_interference 与 native/assembly_constraints.cpp，支持按组件对实测最小距离与最近点，按区间输出 ok/too_close/floating_gap，只读不改修订号。
- JPEG 局部聚焦取景（能力 A3）：扩展 jpeg_options（focus_box_mm/focus_components/padding_ratio）与 native/preview.h，支持局部特写取景并以纯旋转矩阵无损恢复会话视图。
- PS5 DualSense V5.2 实机验收：新增 examples/ps5_dualsense/v52_fit_check.py，用实测曲面标架重做 10 枚正面按键倾斜沉孔与姿态，Creo 10 实测 23 件总装 ProFit 干涉 0 对、14 对间隙 0.30–0.50 mm 全部 ok，三视角聚焦特写目视无浮空。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.144.0.md)。
