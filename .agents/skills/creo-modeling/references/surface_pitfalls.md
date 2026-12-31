# Surface Modeling Pitfalls & Fail-Closed Rules

本文件沉淀来自一线 Creo 实战案例的曲面建模避坑规则，已通过 v0.139.1 同模型 A/B 盲测验证（对照组 2.0/5 vs 实验组 5.0/5）。后续新增案例请按相同 `Pitfall-XX` 四段式追加。

## [Pitfall-01] 弯折引导路径导致扫掠连续性退化（G1 → G0）
- **触发场景**：主引导路径存在弯折，且后续需承接扭曲/旋转花纹扫描。
- **反模式（禁止）**：使用 `line + arc`（直线 + 圆角）拼接（切点仅 G1，弯折剧烈处易退化为 G0 导致后续扫掠撕裂或失败）。
- **推荐模式**：使用单条样条曲线（内部 ≥ G2 连续），确保扫描变形后至少维持 G1。
- **MCP 边界与策略**：
  - 优先调用 `creo_curve_from_points` 生成 C2 三次 B 样条，并核对 `max_point_error_mm` 及离线离散切向转角/曲率预检。
  - **当前边界**：MCP 无专门的**曲线** G0/G2 直接连续性量测工具（`creo_inspect_surface_quality` 仅测曲面缝 G1/G2），需在方案中如实标注。

## [Pitfall-02] 渐消/变宽花纹扫描的截面选型（Conic）
- **触发场景**：沿复杂路径扫描纹理，且路径宽度变化明显、存在“最窄处”。
- **推荐模式**：工程上优先选用圆锥曲线（Conic）作为截面，保证起止与最窄处曲率过渡协调。
- **MCP 边界与策略**：
  - **Fail-Closed**：`schemas/entities.py` 无通用 `conic` 截面实体及截面 `rho` 字段；`conic_rho ∈ [0.05, 0.95]` 仅属于 `creo_surface_round` / `creo_round` 圆角。
  - `b_spline` 虽支持 `weights`，但作为 Conic 截面参数化未经实机契约验证，不得当成已验证能力使用。
  - 替代方案：使用 `ellipse(rotation_deg)` 或离散 `b_spline` 扁带 + 多截面 `surface_loft(interpolation="smooth")` + 2–4 条导轨。

## [Pitfall-03] 端部相交草绘的约束冲突
- **触发场景**：通过两个面组相交生成端部连接曲线，且草绘需与参考保持相切。
- **反模式（禁止）**：同时添加“直线与参考相切（`tangent`）”+“水平约束（`horizontal`）”等冗余方向约束。
- **推荐模式**：仅保留 `tangent` 与必要的 `coincident` 约束，移除冗余方向约束。
- **MCP 边界与策略**：带约束草绘需使用 `dimensioning="auto"`（`dimensioning="coordinates"` 在 schema 层禁止附加约束）。

## [Pitfall-04] 复杂过渡区的样式曲面（Style）边界
- **触发场景**：双椭圆混合端部与主体相切、大角度弯折过渡区。
- **推荐模式**：工程上优先采用样式曲面（Style）降低难度并保证 G1。
- **MCP 边界与策略**：
  - **Fail-Closed**：全仓无原生 `style_surface` 类工具/op，严禁臆造工具名。
  - 替代方案：7–9 站位 + 2–4 条导轨 `surface_loft(interpolation="smooth")` 逼近，过渡区配合 `creo_surface_round(chordal/conic)` 与 `creo_inspect_surface_quality` 缝线 G1 实测验收。
