# Surface Modeling Pitfalls & Fail-Closed Rules

基线版本：**0.153.1**（与仓库当前 `version.py` 对齐）。本文件沉淀曲面与边界混合建模的工程避坑规则与 MCP Fail-Closed 边界；新增规则请统一采用 `Pitfall-XX` 四段式追加。

## [Pitfall-01] 弯折引导路径导致扫掠连续性退化（G1 → G0）
- **触发场景**：主引导路径存在弯折，且后续需承接扭曲/旋转花纹扫描或复杂放样。
- **反模式（禁止）**：使用 `line + arc`（直线 + 圆角）拼接作为主引导路径（切点仅 G1，弯折剧烈处易退化为 G0 导致后续扫掠撕裂、自交或失败）。
- **推荐模式**：使用单条样条曲线（内部 ≥ G2 连续），确保扫描变形后至少维持 G1。
- **MCP 边界与策略**：
  - 优先调用 `creo_curve_from_points` 生成 C2 三次 B 样条，核对 `max_point_error_mm` 及离线离散切向转角/曲率预检。
  - 0.142+（含当前 0.153.1）可传 `include_continuity=True` 读取 `continuity_report`（多分辨率 `180/360/720/1440` 切向跳变收敛比：光滑曲线 ≈ 2，G0 折角 ≈ 1；结合 `min_curvature_radius_mm` 排查局部曲率尖峰）。
  - **当前边界**：`continuity_report` 测的是**拟合生成后的曲线**；因三次 B 样条插值会圆滑输入折角，判别原始分段折线/圆弧是否相切连续仍需离线核对端点切向。曲面缝 G1/G2 则使用 `creo_inspect_surface_quality`（支持 `shared_edge` 与 `seam_plane`）。

## [Pitfall-02] 渐消/变宽花纹扫描的截面选型（Conic）
- **触发场景**：沿复杂路径扫描纹理，且路径宽度变化明显、存在“最窄处”。
- **反模式（禁止）**：强行用普通圆弧/多段拼接替代变曲率截面，或将边缘圆角参数 `conic_rho` 误当成草绘圆锥曲线截面能力。
- **推荐模式**：工程上优先选用圆锥曲线（Conic）作为截面，保证起止与最窄处曲率过渡协调。
- **MCP 边界与策略**：
  - **Fail-Closed**：`schemas/entities.py` 无通用 `conic` 截面实体及截面 `rho` 字段；`conic_rho ∈ [0.05, 0.95]` 仅属于 `creo_surface_round` / `round` 边缘圆角。
  - `b_spline` 虽支持 `weights`，但作为通用 Conic 截面参数化未经实机契约验证，不得当成已验证能力使用。
  - 替代方案：圆/椭圆直接用 `circle` / `ellipse(rotation_deg)`；抛物线/双曲线或扁带渐消截面按精确解析式采样 → `b_spline` / `creo_curve_from_points` + 多截面 `surface_loft(interpolation="smooth")`（≤ 32 站位）+ 2–4 条导轨，并声明为 B 样条插值逼近。

## [Pitfall-03] 端部相交草绘的约束冲突
- **触发场景**：通过两个面组相交生成端部连接曲线，且草绘需与参考保持相切。
- **反模式（禁止）**：同时添加“直线与参考相切（`tangent`）”+“水平约束（`horizontal`）”等冗余方向约束。
- **推荐模式**：仅保留 `tangent` 与必要的 `coincident` 约束，移除冗余方向约束。
- **MCP 边界与策略**：带约束草绘必须使用 `dimensioning="auto"`（`dimensioning="coordinates"` 在 `schemas/sketch.py` 层禁止同时附加 `dimensions`/`constraints`）。

## [Pitfall-04] 复杂过渡区的样式曲面（Style）边界
- **触发场景**：双椭圆混合端部与主体相切、大角度弯折过渡区。
- **反模式（禁止）**：臆造 `style_surface` 类工具/op，或误将 `creo_capabilities(keyword="style")` 命中的工程图视图线型工具 `creo_drawing_view_update` 当作造型曲面工具。
- **推荐模式**：工程上优先采用样式曲面（Style）降低难度并保证 G1。
- **MCP 边界与策略**：
  - **Fail-Closed**：全仓无原生 `style_surface` 类工具/op（已登记于 `fail_closed_catalog.py`）。
  - 替代方案：7–9 站位 + 2–4 条导轨 `surface_loft(interpolation="smooth")` 逼近（简单“曲线 + 点”端部面组也可优先拆成独立收敛点放样，见 [Pitfall-09]），过渡区配合 `creo_surface_round(round_type="chordal"|"conic")` 与 `creo_inspect_surface_quality` 缝线 G1 实测验收。

## [Pitfall-05] 边界混合控制点模式误选（自然 / 弧长 / 点至点 / 段至段 / 可延展）
- **触发场景**：多段或不等长边界之间构建边界混合曲面（`surface_loft` / Boundary Blend），出现扭转、多余碎面、边界脱开或不可展开。
- **反模式（禁止）**：
  - 忽视控制点匹配条件，盲目用**点至点（Point-to-Point）**——该模式要求两侧样条插值点数量严格相等，且生成的曲面**不保证与原始边界曲线重合**（仅连接对应点集）。
  - 两侧边界分段数不一致时强行要求**段至段（Segment-to-Segment）**，导致模式不可用或强行插点产生扭曲。
  - 直线/圆弧边界期待“自然”与“弧长”产生明显差异（直线与圆弧默认即弧长参数化，二者几乎无差）。
- **推荐模式**：
  - 常规无约束边界用**自然（默认）**；两侧存在明显对应分段（且段数严格相等）时用**段至段**以消除多余控制点、减少碎面。
  - 需保证曲面理论可展（高斯曲率 $K \equiv 0$）且边界为相切连续曲线时，用**可延展（Developable）**，内核会按直纹面逻辑连接对应点集。
- **MCP 边界与策略**：
  - `creo_surface_loft`（`v0.136.0+`）仅在 `creation_route="resident_panel"`、**2 条开放非复合曲线、无 `guides`、1–2 组**时开放受限 `control_points`（按弧长比例 `t ∈ [0,1]` 严格递增绑点，如 `[[{"section":0,"t":0.79},{"section":1,"t":0.50}]]`）。
  - **Fail-Closed**：原生“点至点 / 段至段 / 可延展”枚举模式未作为通用 schema 字段开放；需要精确分段对应或直纹过渡时，请在离线端按相同参数 `t` 或分段端点拆成多段 `surface_loft` 子面（每对子边界 2 段，`interpolation="straight"` 生成直纹面）再 `creo_quilt_merge` 合并。

## [Pitfall-06] 边界混合「内部边相切」与「侧曲线影响」生效前提
- **触发场景**：多段内部边界拼接构成的链参与混合，且需要对主链端部施加 `tangent` 相切边界条件。
- **反模式（禁止）**：未先设置主边界的 `tangent` 条件，或链内不含内部边界/邻接侧边，却期待边界自动保持内部平滑或侧边相切连续。
- **推荐模式**：
  - 链内包含多段内部边界时，先对首/尾边界施加相切条件，再启用内部边相切约束以平滑内部连接处。
  - 当混合曲面的侧边紧邻既有参考面边时，通过侧曲线相切影响让侧边界自动过渡为 G1，并用曲面缝连续性分析复核。
- **MCP 边界与策略**：
  - `surface_loft` 的 `boundary_conditions` 仅在 `element_tree` 路线下对首尾 `edge` 截面（`{kind:'edge', id:N}` 且仅 1 个相邻面）开放 `condition="tangent"`（可选 `stretch ∈ (0, 5]`）。
  - **Fail-Closed**：独立 `curve` 截面的端切向、`first_guide`/`last_guide` 非 `free` 条件、以及 `normal`/`curvature`（G2）边界均保持 Fail-Closed；“内部边相切 / 侧曲线影响”无独立布尔开关字段。替代方案：拆分为四边子面并在 `creo_inspect_surface_quality` 中逐缝核查 G1 夹角（目标 `< 0.1°`）。

## [Pitfall-07] 天圆地方过渡面误用普通放样导致不可展开
- **触发场景**：方形端与圆形端（或带圆角方形与类圆）之间构建薄壁过渡件、漏斗或钣金接头，需要展平下料。
- **反模式（禁止）**：直接使用普通“自然”控制点边界混合或整圈 `surface_loft(interpolation="smooth")` 一次包完——生成的双曲过渡面高斯曲率 $K \neq 0$，理论上**不可展开**（强行展平会出现面积不守恒与严重拉伸皱折）。
- **推荐模式**：
  - 几何曲面方案：按 1/4 对称拆分，将方角对应圆弧段用**可延展直纹面**逻辑分成 4 个角部锥面过渡 + 4 个平面三角面（保证处处 $K \approx 0$）。
  - 钣金可展方案：方端改为带圆角矩形（如 R10），**“圆”端改用接近圆的大圆角矩形**（如 `75×75` 倒 `4×R37`，保留极短直边段供钣金折弯/扯裂缝识别），上下圆角对应构建过渡面、合并 4 份对称片体并向内加厚（如 1 mm），再切开扯裂缝并展平验证面积守恒。
- **MCP 边界与策略**：
  - 离线按“平面三角 + 圆锥展开直纹扇面”划分边界，用 `creo_surface_loft`（2 截面 `interpolation="straight"` 生成直纹片体）构建 1/4 面组，再用 `mirror` / 旋转拷贝与 `creo_quilt_merge` 合并；验收用 `creo_inspect_surface_quality` 检查 `gaussian_k_per_mm2` 是否趋近 `0`。

## [Pitfall-08] Oloid 等宽可展曲面的分段对齐要点
- **触发场景**：在两个相互垂直、圆心距等于半径 $r$ 的等径圆周之间构建最小凸包可展曲面（各圆截取 $2/3$ 圆弧，即 $240^\circ$）。
- **反模式（禁止）**：把两段完整的 $240^\circ$ 圆弧直接丢给默认“自然”比例匹配——滚动接触线在两段弧上的对应节奏错位，导致直纹母线扭歪、局部高斯曲率不为 0、展平面积失真。
- **推荐模式**：先按滚动几何关系找出对应接触线段（将两条 $240^\circ$ 弧按特征点精确**打断**为对应子段），再以“段至段”方式逐段构建直纹混合，即可得到高斯曲率处处接近 0、展平面积误差极小（$< 0.001\%$）的可展曲面。
- **MCP 边界与策略**：离线精确计算两圆切线接触点参数，按成对子弧段分别生成 `creo_surface_loft(sections=[sub_arc_a, sub_arc_b], interpolation="straight")`（2 截面直纹面），然后 `creo_quilt_merge` 合并，并实测 `gaussian_k_per_mm2` 与面组面积。

## [Pitfall-09] 简单端部收口误用重型自由造型流程
- **触发场景**：规则曲线截面收口到一个偏置端点的过渡盖/把手端帽（例如无需多向导轨雕塑的封闭端部）。
- **反模式（禁止）**：动辄拆出复杂多片拼接或依赖不可用的 Style 造型曲面，增加特征数与失败面。
- **推荐模式**：改用**“曲线 + 基准点”边界混合（放样）**一步收口：先在目标端位置建偏置基准点，再过该点建平行参考基准面，最后以闭合轮廓链为首截面、基准点为末截面做放样（在支持切向约束的路线下为点端指定平行基准面的 `tangent` 约束并微调切线权重）。
- **MCP 边界与策略**：
  - `creo_surface_loft` 支持首/尾单端收敛点 `{kind:"point", id:N}` 或 `{kind:"datum_point_feature", label:"..."}`（**最多 1 个**且不能与 `guides` 同特征混用；`resident_panel` 亦不可设 `boundary_conditions`）。
  - 若需要严格控制端帽圆润度又受限于无端点 `tangent` 权重：改用 1–2 个按解析轮廓外推的过渡截面 + 极小非零微缩末截面（**严禁 clamp 重合相邻截面**）执行 `interpolation="smooth"` 放样，最后封口并核对 `craft_precheck` 与体积/面积。

## [Pitfall-10] 混用「曲线连续性」与「曲面缝连续性」验收口径
- **触发场景**：凸轮、翼型、扫掠引导线或对称外观壳体交付验收，需要证明 G0/G1/G2 连续性。
- **反模式（禁止）**：
  - 仅凭肉眼顺滑或单点坐标吻合宣称 G2 连续（G0 = 位置连续，G1 = 切向连续但曲率可突变，G2 = 曲率连续，G3 = 挠率连续）。
  - 对分段凸轮曲线未校核终点加速度（二阶导）是否归零就宣称曲率连续——例如单停留修正梯形末端曲率/加速度非零时，G0/G1 通过但 **G2 必不连续**。
- **推荐模式**：
  - **2D/3D 引导曲线**：先做离线解析/差分验证（检查切向跳变角、二阶导/曲率突变及凸轮加速度端值），生成后调用 `creo_curve_from_points(..., include_continuity=True)` 检查收敛比与 `min_curvature_radius_mm`。
  - **曲面拼接缝 / 对称中缝**：用 `creo_inspect_surface_quality`（支持 `edges`、`shared_edge`、`seam_plane`）实测 `max_g1_angle_deg`（工程目标 `< 0.1°`）与 `sampled_g2.max_abs_curvature_diff_per_mm`。
- **MCP 边界与策略**：报告中明确区分“解析连续性”“离线离散采样证据”“拟合曲线 `continuity_report`”与“曲面缝实测 `creo_inspect_surface_quality`”，不跨维度混报。
