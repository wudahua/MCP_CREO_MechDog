# PS5 DualSense 风格外壳参数化 Benchmark 参考

## V6.1 实体细节与双色键帽

[生成器](v61_parts.py) 复用 V6 的 23 件结构，保留 [V6 原版](v6_parts.py)。[FEAT-284 工作卡](../../docs/work-items/FEAT-284_SURFACE_DETAIL_AND_PS5_V61.md) 记录实机作业和验收数据。

1. 按 `all_v61_part_plans()` 的阶段顺序执行，每阶段使用上次保存后的模型和修订。已有 V6 未雕刻白壳及黑芯实体副本可跳过各自前三阶段。白壳在开孔前对两侧根部做 R4.5 过渡。四枚肩键做 R1.35，十字键和胶囊键顶缘分别做 R0.45、R0.30。
2. 白壳雕刻后，用 `v6_front_key_surface_queries()` 查询 10 个局部标架，再依次执行 `shell_finish_stages(frames)` 的两个阶段，先切孔，再沿两侧的 6 条相切边做 R1.2 圆角。动作键使用相切圆顶，三角、圆和方框采用内外双轮廓，叉号采用单个封闭轮廓。独立着色阶段用 `sym_cut` 和局部 Z 方向挑选刻槽底面。
3. 用 `assembly_stages(parts, frames)` 分三次提交，`parts` 是组件标签到终态模型 ID 的映射。先装 19 件，按完整族表着色，再装入 4 枚双色键，避免整件着色覆盖图标。用 V6 的 `v6_clearance_pairs()` 检查装配，用 `v61_focused_views()` 导出五视图。相机中的 `top` 对应手柄正面。


> 关联工作卡：[FEAT-271](../../docs/work-items/FEAT-271_INDUSTRIAL_SURFACE.md) · 结构化输入：[reference_geometry.json](reference_geometry.json) · 参考计划骨架与断言清单：[benchmark_plan_skeleton.json](benchmark_plan_skeleton.json)

## 1. 数据身份与统一约定

本文件是用于测试工业曲面链的**自包含估算设计**，不是 Sony 官方图纸、实物测绘或量产尺寸依据。所有坐标均为名义设计输入，后续实测偏差必须单独记录，不能回写成“官方规格”。

- 单位：长度 mm，角度 deg。
- 建模侧：**右半模，`X >= 0`**；关于 `X=0`（YZ 平面）镜像得到完整外壳。
- 坐标方向：`+X` 为右侧，`+Y` 为前方，`+Z` 为上方。
- 曲线和曲面必须使用明确坐标架；不能只凭若干点的视觉排列推断唯一三维形状。
- 本目录后续保存冻结的 V1/V2/V3 计划与独立几何断言；运行产生的模型、日志和大体积回执不进入源码包。

## 2. 全局包络与加厚门槛

| 项目 | 名义目标 | 验收解释 |
| --- | ---: | --- |
| 总宽（X） | 约 160 | 半宽 `X_max ≈ 80` |
| 前后总深（Y） | 约 106 | 包络目标 `Y ≈ -60…46` |
| 上下总厚（Z） | 约 66 | 设计包络目标；现有少量标志点不足以独立反推该值 |
| 机身中部厚度 | 约 32–38 | 估算参考，不代替最终包络测量 |
| 握把最低点 | `Z ≈ -44` | 以最终曲面实际极值为准 |
| 名义壁厚 | 2.0 | Shell/Thicken 的目标尺寸，必须测量实际结果 |

结构化输入使用 `local_min_concave_radius_mm` 表示固定法向下的局部最小凹曲率半径，`local_thicken_risk_level` 使用统一门槛：

- `>= 2.5 mm`：`pass`，满足旗舰 Benchmark 的设计目标。
- `2.0 mm < R < 2.5 mm`：`warning`，给出加厚风险警告，不判旗舰通过。
- `<= 2.0 mm`：`hard_fail`，对名义 `2.0 mm` 内加厚判硬失败。

该判据只是局部风险筛查。全局自交、相邻面偏置后相交和实际 Shell 结果仍需独立验证，不能从 `Rmin` 推导“绝对安全壁厚”。

## 3. 对称中轴截面（X=0）

### 正面中脊线

按下列顺序通过点：

1. 顶部前端：`(0, 44, 8)`
2. 触摸板前缘附近：`(0, 36, 16)`
3. 触摸板后缘/摇杆区域附近：`(0, 0, 15)`
4. 下腹收尾点：`(0, -24, 6)`

### 背面底脊线

按下列顺序通过点：

1. 顶部前端：`(0, 44, -10)`
2. 背部微凹区：`(0, 12, -16)`
3. 下腹收尾点：`(0, -24, 2)`

这些点是插值约束，不唯一决定中间形状。V1 冻结计划时必须记录实际样条类型、端部切矢和求解结果；中轴铺面的 Normal 约束由曲面边界条件显式给出，不能由“位于对称面”自动推定。

## 4. 三维握把骨架与截面坐标架

### 脊线点

| 点 | 坐标 | 含义 |
| --- | --- | --- |
| P0 | `(52, 8, 0)` | 接机身根部 |
| P1 | `(64, -22, -14)` | 虎口握持中段 |
| P2 | `(70, -52, -32)` | 尾端收口前 |
| P3 | `(68, -58, -38)` | 握把末端收敛点 |

脊线默认使用经过 P0–P3 的平滑三维曲线。实际端部切矢须在 V1 计划中冻结并写入回执；如果修改点列或切矢，应作为新 Benchmark 修订，不与旧结果直接比较。

### 截面尺寸与方向

`reference_geometry.json` 统一使用半轴字段 `semi_major_mm` / `semi_minor_mm`；下表不是全轴长：

| 截面 | 半长轴 | 半短轴 | 说明 |
| --- | ---: | ---: | --- |
| P0 根部 | 19 | 15 | 接机身过渡，对应全轴长 38 × 30 |
| P1 中段 | 17 | 14 | 外侧略鼓、内侧贴合手掌，对应全轴长 34 × 28 |
| P2 尾端 | 12 | 10 | 向末端收拢，对应全轴长 24 × 20 |
| P3 | — | — | 收敛点/半球状封口，不再定义椭圆 |

为消除“只有椭圆尺寸、没有截面朝向”的歧义，V1 默认采用以下局部坐标架：

1. 切向 `T`：P0/P3 使用相邻点差分，P1/P2 使用前后点中心差分并单位化。
2. 长轴方向 `U`：把全局 `+X=[1,0,0]` 投影到垂直于 `T` 的截面平面并单位化，即 `U = normalize(X - dot(X,T)*T)`。
3. 短轴方向 `V`：`V = normalize(cross(T,U))`，长轴沿 `U`、短轴沿 `V`。
4. 若投影长度小于 `1e-6`，该截面坐标架无效并拒绝建模，不得自动换轴而不记录。

这是本 Benchmark 的初始防扭转约定，不是实物测量结果。`reference_geometry.json` 已直接保存 P0–P2 的 `origin_mm`、单位化 `normal`、`major_axis_dir`、`minor_axis_dir` 数值，不依赖消费者重新推导。若后续为了外观调整而改用旋转最小化标架或显式扭转角，必须记录坐标架版本和各截面旋转角。

## 5. 分件与特征参考

### 正面触摸板

- 近似倒梯形：前缘全宽约 62（半宽 31），后缘全宽约 52（半宽 26），前后长度约 36。
- 名义前倾角取 12，可在 V3 改参验收中按 `12→15→12` 往返。
- 中轴标志点的 Z 差不足以定义该倾角；触摸板必须使用独立局部平面和倾斜坐标架，不能从这些中轴点反推 12–15°。
- V2 计划需冻结触摸板中心、局部 X/Y 轴及其与外壳的求交/投影方式。

### 摇杆

- 右半模摇杆中心约 `(21, -4, 14)`，镜像得到另一侧；该坐标不是同时描述两个不同世界坐标的摇杆。
- 火山口开口直径约 19，外环混接过渡直径约 27。
- V3 改参验收使用开口直径 `19→20→19`，每次均需检查外环过渡和下游开孔。

### 按键组

- 右侧动作键组参考中心约 `(48, 14, 13)`；镜像侧用于十字键布局。
- 不把同一右半坐标同时解释为完整模型中动作键和十字键的两个中心。
- 各键独立轮廓、间隙和开孔尺寸在 V3 计划中展开，当前中心点只负责区域定位。

## 6. Benchmark 文件与验收原则

- V1 验证主要曲面、镜像、实体化和 `2.0 mm` 抽壳；V2 验证长链语义引用、分壳和独立偏置；V3 验证开孔、分型、改参和 DFM，详见主工作卡。
- V3 核心安全摄动为总宽 `155/165/160 mm`、握把尾端下垂量 `34/42/38 mm`、摇杆中心距 `40/44/42 mm`；完整驱动列表及另外四组参数见 `reference_geometry.json.parameter_edit_acceptance`。
- 每关计划应包含输入参数版本、特征标签、预期包络、曲率/连续性、体积或面积、干涉和保存重载断言。
- 预期几何必须来自本文件、独立解析计算或明确设计约束，不能只把本次工具回执复制成预期值。
- 未完成的能力在计划中保持 GAP/未执行，不允许通过外部死面、网格替换或删除失败断言获得“通过”。

## 7. 参考计划骨架与 V1–V3 独立几何断言清单（基线 `v0.138.0`）

完整的机器可读阶段骨架、能力对齐矩阵与定量断言清单见 [benchmark_plan_skeleton.json](benchmark_plan_skeleton.json)。当前状态如下：

### 7.1 当前验证状态（严禁伪造通过记录）

| 关卡 | Creo 10.0.0.0 | 运行时 | 实测结论与范围 |
| --- | --- | --- | --- |
| [V1](V1.md) | 通过 | 0.139.0 | 合并后中缝、全 10 面、2 mm 抽壳和壁厚探针通过，握把使用非退化端盖。 |
| [V2](V2.md) | 通过 | 0.139.0 | 42 条操作，7 次零件续接，精确干涉为零。覆盖式中框后缘悬空。 |
| [V3](V3.md) | 通过 | 0.139.1 | 四件总装、131 面拔模、七组共 17 次改参及恢复。总宽与 P1 在独立试件验证。 |

每关计一次完整验收，分批作业与调试不重复计数。早期骨架中的路径为设计参考，实测范围以各关冻结计划和 [工作卡](../../docs/work-items/FEAT-271_INDUSTRIAL_SURFACE.md) 为准。通过不代表未开放的曲面能力已解锁，也不代表已达到开模条件。

### 7.2 与 `v0.138.0` 公开能力的对齐边界

- **已可直接调用的 `main` 能力**：
  - 质量观测：`creo_inspect_surface_quality`（在线接缝 G2、裁剪有效 UV 域 K/H、`local_min_concave_radius_mm` / `local_thicken_risk_level` 与 `pull_direction` Draft；Creo 12.4 实机通过、Creo 10 已补测在线 G2 预言机）、`creo_measure_surface_group`（`boundary_closed` / `open_edge_records`）。
  - 线网与构面：`creo_curve_from_points`、`composite_curve`、`intersect_curve`（Quilt–Quilt / Quilt–基准面，多支不合并）、受限 `surface_curve_offset`（仅 `offset_semantics="kernel_normal_to_surface"` 法向偏移，非测地）、`creo_surface_loft`（含 Creo 10 `resident_panel` 受限 `control_points`：2 开放非复合曲线、无导线、1–2 组）、`creo_surface_fill`（平面闭合草图）、`creo_surface_trim`、`creo_quilt_merge`、`surface_extend`（`same`/`tangent`）、`creo_surface_round`（常量半径 + `round_type="chordal"` `chordal_length_mm` + `round_type="conic"` `conic_rho ∈ [0.05, 0.95]`）、`creo_mirror`、`creo_solidify`、`creo_thicken`、`creo_shell`、`creo_check_interference`、`creo_export_model`。
  - 持久拓扑引用（`v0.138.0` 新增）：Task 4.1 跨作业 Quilt 别名（`as_quilt` + `{"kind": "quilt_alias", "alias": "..."}`，`trim`/`merge`/`mirror`/`delete_quilt` 自动更新或作废 `QUILT_ALIAS_INVALIDATED`）；Task 4.2 四类专用语义边链选择器（`open_loop_nearest`、`shared_interface_edges`、`facing_direction_edges`、`bbox_slice_edges`，执行前解析并输出 `semantic_edge_selector_resolutions` 审计回执；注意纯面组模型在 Creo 10 下 `inspection["edges"]` 为空，开放面组边链须通过 `creo_measure_surface_group` 的 `open_edge_records` 提供）。
- **仍保持 Fail-Closed 的能力与回退**：
  - Loft `normal`/`curvature`（G2）→ Fail-Closed；当前回退为截面在 `X=0` 正交切向构面 + 镜像合并后用 `creo_inspect_surface_quality` 实测中缝。
  - 原生 VSS（`trajpar`）→ Fail-Closed；当前回退为多截面 `surface_loft` 配方（`creo_get_recipe("variable_section_sweep")`）。
  - 测地沿面偏移（`OFFSET_IN_QUILT` / `PRO_OFFSET_BOUNDARY`）、多段 `project_curve_chain`、`wireframe_chain_loft` → Fail-Closed。
  - 非平面 N 边 Fill（Task 3.1，Creo 10 实机证 Fail-Closed）→ 优先拆四边大面 / 边界混合。
  - 独立 `quilt_offset`（Task 3.2，Creo 10 `PRO_FEAT_OFFSET` 无读树支持，Fail-Closed；注意 `creo_surface_offset` 是实体偏置壁而非独立 Quilt）。
  - `surface_round` G2（Task 3.3，`SURFACE_ROUND_G2_UNVERIFIED` Fail-Closed；仅开放 `constant` / `chordal` / `conic`）。

### 7.3 独立几何断言摘要（摘自 `benchmark_plan_skeleton.json`）

- **V1（`V1-A1`–`V1-A5`）**：包络 `X ≈ 160 mm`、`Y ≈ [-60, 46] mm`、`Z ≈ 66 mm`、握把最低 `Z ≈ -44 mm`；中缝全覆盖 `max_g1_angle_deg < 0.1°`；`local_min_concave_radius_mm >= 2.5 mm` 为旗舰通过（`2.0–2.5` 警告、`<= 2.0` 硬失败，仅局部筛查）；`2.0 mm` 抽壳成功、无非预期自交且探点验证壁厚；`saved_file_reloaded_and_verified=true` 与 `single_material_solid=true`。
- **V2（`V2-A1`–`V2-A4`）**：`>= 30` 步分面/偏置/加厚/圆角链路中计划零硬编码整数 `edge_id`/`quilt_id`，跨保存重载无断链；触摸板独立倾角 `12°`（前宽 `62` / 后宽 `52` / 长 `36 mm`）；精确干涉检查非预期干涉为 `0`，设计接触/间隙用几何测量记录；全件保存重载通过。
- **V3（`V3-A1`–`V3-A4`）**：摇杆中心 `(±21, -4, 14)`、开口 `Ø19` / 外过渡 `Ø27 mm`，动作键/十字键中心 `(±48, 14, 13)`；上下壳 `+Z/-Z` 拔模报告完整覆盖并记录最差点；7 组安全摄动（总宽 `155/165/160`、握把下垂 `34/42/38`、摇杆距 `40/44/42`、壁厚 `2.2/2.0`、触摸板倾角 `15/12`、摇杆开口 `20/19`、握把中段长轴 `35/34`）再生与下游有效并恢复名义值重载；导出完整 `.asm`、STEP 及多视角 JPEG。

## 8. 后续演进：V4–V6.2 产品级外观与工业曲面细节

- V4（`FEAT-275`，`v0.141.0`）、V5–V5.2（`FEAT-281`/`FEAT-282`，`v0.143.0`–`v0.144.0`）、V6（`FEAT-283`，`v0.145.0`）已完成 23 件独立单实体总装、光学材质、A1 法向标架、A2 零干涉/24 对间隙及斜截面 20 点等参握把重建。
- `FEAT-284`（`v0.154.0`，`v61_parts.py` / `v62_parts.py`）在保留 V6/V6.1 的基础上，已交付 C1 实体面投影、C2 语义面级双色光学着色、反序 `R=8.0` 肩侧与握把根部相切链大圆角及 48 边高密圆环 `○` 图标，详见 [FEAT-284 工作卡](../../docs/work-items/FEAT-284_SURFACE_DETAIL_AND_PS5_V61.md)。
- `FEAT-300`（`v0.155.0`，`v7_parts.py`）进一步打通多边独立 `variable_radii`（配合 `"propagate": "chain"`）与 [parting_helpers.py](../../src/creo_mechdog/parting_helpers.py)，完成真机流线分色 V7（弯曲 U/V 黑白分界线包裹双摇杆、`p2c` 圆润收口、齐平肩键与外翘弧唇扳机、向心球面内凹十字键、C2 金属银 PS 徽标），详见 [FEAT-300 工作卡](../../docs/work-items/FEAT-300_V7_TRUE_DUALSENSE_AND_VAR_ROUND.md)。
- `FEAT-301`（`v0.155.0`，`v8_parts.py`）推进路线 B 可拆 `2.0 mm` 薄壁工程外壳与左侧方向键重设计：新增 [enclosure_helpers.py](../../src/creo_mechdog/enclosure_helpers.py)（螺柱/加强筋、纤细尖头五边形方向键及 `+0.30 mm` 同形异形孔位、Z 向爆炸装配），完成 26 件总装（`ProFit` 0 干涉、30/30 间隙合格、2.58 MB STEP）、全量上下壳拔模 DFM、扬声器孔上移至 PS 键上方、白色触摸板及 8 视角（含双爆炸图）Creo 10 实机闭环，详见 [FEAT-301 工作卡](../../docs/work-items/FEAT-301_V8_THIN_WALL_ENCLOSURE_AND_DPAD.md)。
- [FEAT-304 V9.1 工作卡](../../docs/work-items/FEAT-304_PS5_V91_TRUE_SILHOUETTE.md) · [生成器](v91_parts.py) 提供 26 件分阶段计划。先执行 `all_v91_part_plans()`，上壳完成后以 `v8_front_key_surface_queries()` 取 10 个命中坐标架，追加 `v8_upper_shell_normal_pockets_ops(frames)`。用最新零件 ID 生成 `v91_assembly_stages(parts, frames)`，按 `v91_clearance_pairs()` 检查 33 对间隙，再按 `v91_focused_views()` 串行导出六视图。实机状态以工作卡为准。
- [FEAT-306 V9.2 工作卡](../../docs/work-items/FEAT-306_PS5_V92_REALISM_AND_EMBLEM.md) · [生成器](v92_parts.py) 在保留 V6–V9.1 零改动的基础上扩展至 **27 件**中近景精修总装（新增 `light_blocker` 防漏光背板），并引入通用助手 [emblem_helpers.py](../../src/creo_mechdog/emblem_helpers.py)。执行 `all_v92_part_plans()`（上壳完成后改用 `v92_upper_shell_normal_pockets_ops(frames)` 切圆角盾形孔），用 `v92_assembly_stages(parts, frames)` 总装、`v92_clearance_pairs()` 检查 38 对间隙，再按 `v92_focused_views()` 串行导出 7 视角 `1920×1080` 渲染。
