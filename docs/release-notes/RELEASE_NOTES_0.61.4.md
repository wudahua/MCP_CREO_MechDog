# MCP_CREO_MechDog 0.61.4

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.3。

## 新增能力与诊断增强

- **拉伸原生 `depth_type="to_next"` 与方向二 `depth2_type="to_next"`**：`ExtrudeOp` 与 `creo_extrude` 新增原生 `to_next` 深度模式（对应 `PRO_EXT_DEPTH_TO_NEXT` / `PRO_EXT_DEPTH_FROM_NEXT`），支持单侧到下一个相交面或“方向一盲拉带拔模 + 方向二自动贴合曲面/实体”；未显式指定 `scope` 的 `to_next` 切除自动绑定默认实体（`PRO_BODY_USE_SELECTED`）避免 Creo 多实体下生成零体积特征；特征树回读与 `creo_capabilities` 同步保留并声明 `to_next`。[FEAT-126](../work-items/FEAT-126.md)
- **扫掠截面求解失败诊断增强**：`native/mirror_draft_sweep.cpp` 在 `sweep()` 截面求解/自动标注失败时安全释放元素树，并在错误信息中附带轨迹标签、截面实体数、原始错误码以及检查轨迹连续性、自交与 `>180°` 反绕弧（`arc_direction_resolved` / `dir=-1` vs `dir=1`）的明确指引，消除裸 `AutodimensionSketch -1` 误导。[BUG-249](../work-items/BUG-249.md)

## 升级与适用范围

本版包含原生 C++ 改动（`native/generic_solid.cpp`、`native/generic_refs.cpp`、`native/generic_hole.cpp`、`native/mirror_draft_sweep.cpp`），从 0.61.3 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`（或手动运行 `build_native()`）；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数为 120。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过全量单元测试、离线门禁、Creo 10 实机几何验收与 WorkBuddy 四步纯黑盒验收；Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.61.4.md)
