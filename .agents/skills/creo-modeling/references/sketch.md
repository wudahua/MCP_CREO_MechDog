# 草图：坐标、弧与闭合

基线 0.80.0（含 FEAT-169）。

## 主平面的草图坐标（MCP 约定，以 `creo_extrude` 说明为准）

| 平面 | 法向 | 草图 u | 草图 v | 草图 (u,v) → 世界坐标 |
|---|---|---|---|---|
| XY | +Z | +X | +Y | (u, v, 0) |
| XZ | **−Y** | +X | +Z | (u, 0, v) |
| YZ | +X | +Y | +Z | (0, u, v) |

- XZ 法向是 −Y：`direction="positive"` 朝 −Y 拉伸。
- **规格书的“右视/上视”坐标不一定等于上表**。例如指甲刀 v2.8 规格书用的是 右视 (u,v)→(0,v,−u)、上视 (u,v)→(u,0,−v)。开工前取一个已知点验证一次映射，写进锚点表。

## 弧与闭合

- 一律用**三点弧**时，**过点必须取源有向角区间的中点**（劣弧取劣弧中点，优弧取优弧中点——严禁把 `dir=-1` 的 270° 优弧等强行取劣弧，否则会静默少料且包络短截），端点投影到圆上。不信文字描述的“顺/逆”（P02 规格书 7 处标反）。使用 `three_points=[start, on_arc, end]` 时**不要同时传** `start`/`end`/`start_angle`/`end_angle`/`sweep_deg`，也无需传 `center`/`radius`（三点已唯一确定圆）。
- **恰好 180° 的半圆弧是劣弧规则的盲区（BUG-294 / BUG-296）**：两端点对心对称时两个方向都“合法”。正确做法是**在规格书坐标系内按段表的 `dir` 定中点，再把 start/中点/end 三个点一起映射到草图坐标**——映射含镜像（如“上视 (u,v)→(u,0,−v)”）时手性会翻，直接在映射后坐标系里定侧必错。半圆取反后可能仍构成合法闭合凹形而不触发自交，`closed_contour_count=1`、`max_endpoint_gap_mm=0`、`section_area_agreement` 均全绿，必须核对切除量/体积锚点（P02 槽底 38.97 vs 正确 58.61，job `8a83b458…` → `b2c91243…`）。**BUG-296 起** `ARC_SEMICIRCLE_DIRECTION_AMBIGUOUS` 仅对未传 `dir` 也非 `three_points`（静默默认 `dir=+1`）的 180° 弧发 `severity="high"` 告警；显式给非共线中点的 `three_points` 不再误报。
- **圆角矩形环 / 嵌套轮廓**：门框等圆角矩形环可直接用 8 实体（4 条直线 + 4 段三点弧）分别构造外环与内环（两环无交点/无相切），比 `rounded_rectangle` 语义更透明且在各版本均稳定。
- **同草图内相切/相交的多闭合环会被预检拒绝**：例如 3 个共享边界的矩形拼成 H 标记会触发 `[tangent] contours that touch without crossing`；须先合并成单一外轮廓（如 12 点闭合多边形）再提交。
- **镜像侧弧行的起终点顺序常与遍历方向相反**（0.72.0 实测，指甲刀 v2.8 的 P02）：`P02.S2` 第 9/10 行、`P02.S3` 第 6 行都是"从右往左"写的，而轮廓在该处正向左下行进，于是前后两段的端点对不上（P02.S3 因此出现 **6.23 mm 断口**，正好是两个端点的 u 间距）。
  - **★ 弧自检的"等距判据"抓不到这类错**：对称弧的两个端点与圆心等距，正着写、反着写都通过。必须再补一条**链路连续性检查**：`row[i].p_end == row[i+1].p_start`，或直接把端点按最近邻重连结链、再算面积。
  - 判据是面积/闭合而不是逐行读：按行序硬拼会得到自交多边形，面积离锚点差一个量级（本次侧轮廓一度算出 10.62，正确值 61.399）；重排成链后 `max_gap = 0`。
- **独立积分复核优先于信任规格书的对账表**：用"棱柱求交" `V = ∫ w(z)·t(z) dz` 或 Pappus 在 TXT 段表上重算一遍，再和 Creo 内核结果对；两者一致而对账表不一致时，判文档缺陷（本次裁宽 `−1657.4` 实为 `−1674.1`，差 16.7 mm³；独立积分 781.852 对 Creo 781.881，差 0.004%）。
- **弧-弧接点与相切圆归一化**：相邻两段弧共享端点时，**严禁各自投影回自己的圆**（会裂出 `1e-7 mm` 微缝导致拉伸 `feature_status=6` 失败）。必须求两圆精确交点；若因规格书小数舍入导致本该相切的两圆微相离（`< 1e-3 mm`），微调其中**较大半径**圆弧至严格相切，确保连接点同时落在两圆上（`max_gap == 0`）。
- 规格书读数有约 1 µm 舍入时（三位小数舍入噪声，缝隙 ≤1e-3 mm），默认路径已自动吸附闭合并出 `snap_endpoint_receipt`（BUG-303），无需手写容差；缝隙更大或要精确控制移动时才显式给 `closure_tolerance_mm:0.001` + `endpoint_policy:"weld"`（或 `arc_reseat:"fit_endpoints"` + `max_arc_reseat_mm`——仅对带 `start`/`end` 的圆弧生效，角度形圆弧请改三点弧/端点形）。
- **`endpoint_policy:"weld"` 的 `max_endpoint_move_mm`**：当前版本（BUG-283 起）省略时按保守默认 0.01 mm 处理，0.72.0 等旧版本不给会整条 plan 被拒；显式给非正数仍拒绝。若尺寸链本身是对的（三点弧共用端点、`max_gap` 已到 1e-14），最省事的是**不写 `endpoint_policy`**，走默认 `report` —— 0.72.0 的 P02 五张草图全部如此，一次未闭合都没报。
- **按复杂度决定是否写脚本**：简单规则轮廓（< 8–10 段、无多段圆弧换算）直接拼 JSON 提交，不写生成器；仅当来自 TXT/点表或含多段需换算圆弧时，才写轻量幂等脚本，打印 `max_gap` 和实体数，改错重跑零成本，避免过度封装。

## 样条与实体数上限

- **`circle` 实体支持 `diameter` 别名（FEAT-169 起）**：`{"type":"circle","name":"c1","center":[0,0],"diameter":6.1}` 自动折算为 `radius=3.05`（与 `radius` 互斥，必填 `name`、`center` 与 `radius`/`diameter` 其一）。
- **`b_spline` 闭合周期轮廓（0.106.0 `FEAT-240`）**：用 `periodic=True`（或 `closed=True`）+ N 个**不重复**周期 `control_points` + N+1 个严格递增区间断点 `knots`（省略 `knots` 默认 `[0,1]` 均匀），服务端精确转换为夹持 B 样条（无需手工插节点）。非周期显式 `knots` 长度必须为 `len(control_points) + degree + 1`。`periodic` 不能与 `through_points`/`start_tangent`/`approximation_segments` 混用；转后的 `knots` 是夹持扩展节点向量，长度 `len(clamped_cp) + degree + 1`。
- **过点插值样条优先用 `b_spline` + `through_points`（而非 `spline`）**：
  - `b_spline` 传 `through_points` 在 Python 侧按 Piegl & Tiller 全局插值算出精确 clamped NURBS 控制点与节点向量，并通过 `dimensioning="auto"` 自动走 `coordinates`（`ProSectionSolveRigid` 刚体求解，漂移 `<1e-12 mm`）。
  - **关键禁忌**：含 `b_spline` 的草图**切勿显式传 `dimensioning="autodim"`**（`autodim` 会移动控制点导致大偏差甚至被 `geometry_deviation` 拒绝）；保持默认 `dimensioning="auto"` 或 `"coordinates"`。
  - **少于 4 个点时**：省略 `degree`（自动降为 `len(through_points)-1`），或传可选 2D 端点切矢 `start_tangent`/`end_tangent`（FEAT-169 起，每端切矢增加 1 个控制点，3 点 + 双切矢即可精确做 `degree=3` 三次插值）。
  - Creo 原生 `spline`（`PRO_2D_SPLINE`）与外部 Catmull-Rom/自然三次样条在点间形态可能存在 2–3% 面积差；若必须用 `spline` 且遇到 `SKETCH_AREA_MISMATCH`，改用 `b_spline.through_points` 或 Sagitta 自适应折线（单草图控 ≤ 25–30 实体）。
- **单草图总实体数控制在 ≤ 25–30 段**：盲目密化到 50+ 段易触发 autodim 过约束导致拉伸失败。
- **有 ≥2 段样条的轮廓，核对 `section_area_agreement`**：回执在 `compact` 下已直接保留 `section_area_agreement`（解析面积 vs 内核 `solved_section_area_mm2`），**不能只看 `geometry_deviation`**——对 `spline` 它只反映型值点，不反映点间形态。
- **闭合 `b_spline` 草图用于 `extrude(mode="cut")` 易报 `ProFeatStatus=6` 或零去料**：实测 Creo 10 船艉三次贝塞尔切除即使闭合偏差 `1.49e-11 mm` 仍失败回滚；直接给 `b_spline` 配 `approximation_segments`（如 `20`–`32`）或在 `extrude` 上设 `b_spline_cut_approximation_segments` 离散后一次通过。

## 拉伸深度与回转轮廓

- `direction="symmetric"` 的 `depth` 是**总跨度**（depth=74 即 ±37）；回执 `extrude_depth.per_side_mm` 可核对。
- 两侧不等深：`depth` + `depth2`（仅 blind + positive/negative）。
- **`extrude.draft_angle` 正负号约定（Creo 10 实测）**：中性面为草图平面，**正值（如 `+15`）沿拉伸方向向外张开（flare），负值（如 `-15`、`-42`）向内收窄（taper）**；落盘后可用 `creo_inspect_model(..., section="features", label=..., include_extent=true)` 立即核对局部包络。
- **回转轮廓轴线与 `centerline` 首选**：新建回转草图优先直接在草图内放一条 `{"type":"centerline","name":"cl_axis","start":[...],"end":[...]}` 并省略 `revolve.axis`（避免事后用 `axis:{kind:"sketch_points",start_mm:[...],end_mm:[...]}` 往含大半径浅弧的草图里补插轴线触发 `REVOLVE_SKETCH_POINTS_DISTORTED`）；回转轮廓沿回转轴的边必须是单条直线，把轴线边拆成两段共线线段（如 `(0,17.272)→(0,7.62)→(0,0)`）会导致 Creo 报 `unregenerated`，务必合并成 `(0,17.272)→(0,0)`（BUG-286 起提交前即以 `REVOLVE_AXIS_COLLINEAR_SPLIT` 拦截并给出合并起终点）。
- **草图 `branched` 报错优先排查重复顶点/重边**：BUG-286 起 `branched` 诊断会区分 `cause="duplicate_vertex"`（零长度自环）、`cause="duplicate_edge"`（同端点重边）与真实 `t_junction`，直接按 `hint` 删掉多余点/段即可。
- **开放折线薄壁拉伸与圆杆扫掠（0.76.0 实测可用）**：薄壁舷墙/围板压顶可直接用开放折线草图 + `extrude(thin=厚度)`；护板外框等细长圆杆可用 `sweep` 沿闭合/开放轨迹扫掠圆截面并配合 `linear_pattern` 阵列。
- **弧形槽 `arc_slot` 与偏移起始 `start_offset`（0.90.0 / FEAT-184）**：曲线调节槽直接用 `{"type":"arc_slot","name":...,"center":[cx,cy],"arc_radius":R,"start_angle":a0,"end_angle":a1,"dir":1,"slot_radius":r}`（自动展开为 4 段严格 G1 相切圆弧、零间隙闭合）；从草图平面沿正法向偏移后再拉伸直接传 `extrude.start_offset`（`XY:+Z`、`YZ:+X`、`XZ:-Y`、解析平面 `+n`，支持配合 `direction="symmetric"`）。
- **镜像含 `arc` 的草图安全写法（0.108.0 实战）**：将含圆弧的草图做局部 `u → -u` 镜像时，先将每段 `arc` 转为 `three_points`（起点、原弧中点、终点分别做 `u → -u`），可避免起止角/方向未翻转导致弓高反向，实测链端点闭合间隙 `<=1.42e-14 mm`。

## 约束冲突与尺寸锁定防线

- **严禁叠加冗余方向约束**：在带 `tangent`（相切）约束的直线/圆弧上，**不要**再叠加 `horizontal` / `vertical` 等冗余方向约束，以免过约束求解失败（详见 [surface_pitfalls.md](surface_pitfalls.md) `[Pitfall-03]`）。
- **带约束草绘必须配合 `dimensioning="auto"`**：`dimensioning="coordinates"` 在 `schemas/sketch.py` 层明确禁止同时传入 `dimensions`/`constraints`。
- **防止形状尺寸漂移**：若轮廓只允许整体定位移动而禁止形状被求解器拉伸（等价于交互草绘“尺寸锁定”理念），优先使用 `dimensioning="coordinates"`（刚体求解）而非可自由变形的自动标注（见 [accuracy_and_robustness.md](accuracy_and_robustness.md) `[Pitfall-05]`）。

