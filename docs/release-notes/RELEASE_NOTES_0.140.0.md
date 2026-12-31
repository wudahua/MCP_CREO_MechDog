# MCP_CREO_MechDog 0.140.0

上一版本：0.139.1（提交 `13c289df30a03e9816ccc9ee594cb98f64512f5e`）。本版 **0.140.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。**纯 Python / 示例 / 单测 / 文档变更，无需重编 `creo_worker.exe` 或常驻回调 DLL**。正式收口并归档 `FEAT-271`（工业级曲面能力与 PS5 DualSense 参数化 Benchmark 阶段 1–5 全部闭环）。

## FEAT-271 阶段 5 交付：PS5 DualSense 参数化 Benchmark V1–V3.1 全闭环

- **Benchmark V1（单色流线白模母体，`v1_checks.complete() == True`）**：在 `examples/ps5_dualsense/` 交付事前冻结计划与独立核验套件（`V1.md`、`v1_frozen_assertions.json`、`v1_checks.py`、`test_ps5_v1.py`）。Creo 10.0.0.0 实机零硬编码拓扑 ID 完成单段 4 点 Bézier 流线白壳：上下中缝 `seam_plane` 满站 `1.21×10⁻⁶° < 0.1°`（G1/G2 双 `passed`）、全 10 面最小凹半径 `2.590 mm >= 2.5 mm`（旗舰 `pass`）、`solidify + 2.0 mm shell` 一次通过（空心薄壳 `56.87 cm³`、外包络 `160.000 × 106.166 × 65.033 mm`、`Zmin=-44.534 mm`）、4 处冻结壁厚探针 `[2.019, 2.001, 2.019, 2.001] mm` 与四视图目视核验通过。
- **Benchmark V2（双色壳、12° 触摸板与圆锥过渡，`complete_v2() == True`）**：交付 `V2.md`、`v2_frozen_assertions.json`、`v2_checks.py`、`test_ps5_v2.py`。Creo 10 实机 42 条写操作、7 次跨重载续接、零硬编码 ID，三件双色总装（白壳 + 黑中框 + 12.000° 倒梯形 `62×52×36 mm` 触摸板）精确干涉 **0 对**，OCCT 独立实测三组最小间隙 `0.4836 / 2.8836 / 0.4000 mm`，实机跑通 `as_quilt`、`bbox_slice_edges`（`conic rho=0.4`）与 `facing_direction_edges`。
- **Benchmark V3（双摇杆火山口、按键开孔、上下分型、DFM 与七参摄动，`complete_v3() == True`）**：交付 `V3.md`、`v3_frozen_assertions.json`、`v3_checks.py`、`test_ps5_v3.py`。Creo 10 实机完成双摇杆火山口 `(±21, -4, 14)`（`Ø19 / Ø27 mm`）、右侧 4 枚动作键孔与左侧十字键开口、上下壳 `0.400 mm` 分型间隙、四件分色总装精确干涉 **0 对**、STEP 独立解析 4 实体（体积偏差 `< 0.01%`）、131 面（上壳 `+Z` 80/80 + 下壳 `-Z` 51/51）完整拔模报告与 7 项核心驱动共 17 次同模型改参恢复。
- **Benchmark V3.1（流线曲面融合优化与曲面整壳七参联动）**：交付 `V31.md`、`v31.py`、`test_ps5_v31.py`。在 V2 流线白壳原生副本上完成流线上下分壳、布尔减曲面底座黑中框（527 处座面测点 `< 0.001 mm` 贴合，消除 V2 右视图后缘悬空；220 处握把翼面偏差 `< 0.001 mm`）、42° 斜面按键/十字键开孔、双套 DFM 拔模（原生 + 独立 STEP 100/100 & 42/42），并在流线曲面整壳上同模型实测通过 `overall_width_mm`（`155/165/160 mm`）与 `grip_tip_drop_mm`（`34/42/38 mm`）等全部 7 项 17 次改参。

## 升级注意与归档口径

- **无需重编原生组件**：本版无 C++ 或常驻回调 DLL 变更，直接复用 `v0.139.0` 编译的 `creo_worker.exe` 与常驻回调 DLL。
- **台账归档与诚实边界**：`FEAT-271` 正式归档至 `docs/BACKLOG_COMPLETED.md`（开放台账由 4 项降至 3 项）。既有 Creo 10 Fail-Closed 缺口（Loft `normal`/G2、原生 VSS `trajpar`、非平面 N 边 Fill、独立 `quilt_offset`、`surface_round` G2）及 V3/V3.1 拔模负角与单件快照边界均已如实留痕，后续按需在 Creo 12.4+ 或新条目中独立跟踪。详细验证口径见[发布记录](../validation/RELEASE-0.140.0.md)。
