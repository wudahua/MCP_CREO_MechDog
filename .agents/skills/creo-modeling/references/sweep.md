# 扫掠、螺旋螺纹与薄壁放样（sweep / helical_sweep / seed loft）

基线 0.82.0+（BUG-289 / BUG-297 / BUG-298 / FEAT-167 / FEAT-173 / FEAT-174）。参数以 `creo_sweep` / `helical_sweep` / `creo_new_loft_part` schema 为准。

## `sweep` 截面坐标系（section frame）规则

`sweep` 在轨迹起点处由 Creo 构造正交局部截面系 `(origin, u, v, n)`：

- **默认模式（`PRO_FRAME_NORM_ORIGIN` + `PRO_FRAME_MIN` + `PRO_FRAME_DEFAULT_START_X`）**：
  - `origin` 为轨迹起点，`n` 为起点切向量，`v` 遵循右手系 `v = n × u`。
  - **重要纠正（BUG-298）**：Creo 的 `PRO_FRAME_DEFAULT_START_X` **不保证** `u_axis` 指向全局 `+X` 投影（实测在 `-Z` 切向的螺旋上给出 `u_axis≈[-1, 0, 0]` 即 `-X`，恰好反号 180°），且 `PRO_FRAME_MIN` 在 3D 非平面轨迹上会沿挠率累计扭转（螺旋约 `pitch/R` rad/圈）。
  - **必须核对回执**：每次 `sweep` 的实际运行时框架在 `sweep_geometry.section_frame`（含 `u_axis/v_axis/normal/origin`），**0.82.0+ 在 `compact` 裁剪下强制保留**；切勿仅凭记忆假设 `u_axis` 正负号。
  - **起扫端反转与 `profile_frame` 不对齐检查（0.102.0 `BUG-337`）**：Creo 常量截面扫描的链方向**不由草图实体顺序保证**——`section_frame.origin` 可能落在轨迹草图的**另一端**（回执 `sweep_geometry.trajectory_reversed=true`，并给出 `trajectory_start_point_mm`/`trajectory_end_point_mm`）。若显式传入的 `profile_frame` 不在实际起扫端截面平面内（`profile_frame_alignment.reason="requested_frame_not_in_section_plane"`）：
    - **0.102.0 起**：执行器直接失败回滚，并在错误与 `sweep_geometry.section_frame` 中给出实际起扫端的 `origin`/`normal`/`u_axis`/`v_axis` 与 `trajectory_reversed`，不再静默生成错位 90° 的合法实体；
    - **0.106.0 起（`FEAT-242`）**：可直接传 `trajectory_start="start"|"end"`（或 `flip_trajectory=true`，等价 `trajectory_start="end"` 当未显式给 `trajectory_start` 时）请求从链逻辑起点/终点起扫；回执在 `sweep_geometry.trajectory_start_verified`（及 compact op 顶层）报告是否钉住。对 Creo 内核固定起扫端的轨迹，显式起点与实际差 >1 mm 会**快速失败并报 `SWEEP_TRAJECTORY_START_NOT_ACHIEVED`**，错误消息一次性给出实测 origin/normal——此时直接省略 `trajectory_start`、按该实测 `section_frame` 构造 `profile_frame`（`u_axis`/`v_axis` 须与实测 normal 正交）即可，不要反复调整草图实体顺序或线段 start/end 盲试（本机 Creo 10 实测三者均改不了内核默认起点）。
    - **0.116.0 CrossCAD 兼容（`BUG-366` / `FEAT-255`）**：C1 编译 `sweep` 对严格居中的圆/同心圆环截面自动省略 `profile_frame`，规避 3 段开放路径的 `trajectory_reversed=true` 错平面失败；`sweep(path=helix, sketch=...)` 已支持自定义平面截面草图并编译为 `helical_sweep(frame_mode="constant_normal_follow_axis")`（同时兼容 `helix.reverse: true`）。
    - **局部坐标基准与平面法向**：`profile` 的 2D `(u,v)` 坐标是相对于 **`section_frame.origin_mm`（实际起扫点）** 的局部偏移；`profile_frame` 只用来对齐 `u_axis`/`v_axis` 方向（里面写 `origin` 不会把截面移到别处）。标准 `plane="XZ"` 的规范法向是 **`[0,1,-0]` 即 `-Y`**；若显式写解析平面 `normal=[0,1,0]`（`+Y`），`normal` 与默认 `v_axis` 会一起翻转（`frame_mismatch` 不是 bug），请按目标法向一致性选择平面定义。
    - **≤0.101.0 兼容**：`applied=false` 曾会静默 `succeeded` 且 add 体积保护不拦截，因此旧版本务必逐项核对 `profile_frame_alignment.applied == true`、`section_frame.origin` 是否等于预期起点，以及 `sample_points_world_mm` 首/末点与 `P0 + u·eff_u + v·eff_v` 数值一致；若起扫端反转，按实际起扫端切向（`section_frame.normal`）重推 `profile_frame` 的 `u_axis`/`v_axis` 并同步调整 2D 轮廓尺寸。
- **防扭转与确定性对齐（0.82.0+，`FEAT-174`；0.92.0+，`FEAT-190`）**：
  - 传入 `pivot_direction`（如 `{"kind":"datum_plane","axis":"y"}` 或 `datum_feature`/`datum_axis`）启用 Creo 原生 `PRO_FRAME_PIVOT_DIR` + `PRO_FRAME_CONSTANT`，截面**包含**枢轴方向（用于弹簧/螺纹轴向截面）、零累计扭转。
  - 传入 `constant_normal_direction`（0.92.0+ `FEAT-190`，0.94.0 起 `helical_sweep` 与 `sweep` 统一支持该字段及 `pivot_direction`/`profile_frame`，如 `{"kind":"datum_plane","axis":"z"}`）启用 Creo 原生 `PRO_FRAME_CONST_Z_DIR` + `PRO_FRAME_MIN`，截面**法向恒定**（垂直于指定轴、始终平行于 FRONT/XY 平面）。**注意几何语义**：`PRO_FRAME_CONST_Z_DIR` + `PRO_FRAME_MIN` 在 Creo 中保持截面法向恒定且**不绕法向旋转**（纯平行平移），在大跨度（≥30°）螺旋胎面/斜筋上会导致中段径向外飘；**0.96.0（`FEAT-205`）起改用 `helical_sweep(frame_mode="constant_normal_follow_axis", twist_segments=...)`**，自动拆成多段相位连续且按各段中点角绕轴旋转的 `constant_normal` 子扫掠（端面仍平齐且消除径向外飘，并自动兼容下游 `axis_pattern` 与 `mirror`；**0.114.0 `BUG-360` 起**同时支持同计划与**跨作业**直接引用逻辑父标签，如 `axis_pattern(leader="lug_top")`，在 `<=0.113.0` 上仅同计划会自动展开，跨作业须显式传 `_c0.._cN`）。
  - **`constant_normal` / `constant_normal_follow_axis` 截面基与段间重叠（`BUG-330`）**：Z 平行螺旋在未传 `profile_frame` 时默认以**世界 XY `([1,0,0],[0,1,0])`**（相对 `start_point_mm`）为截面基，而非 `local_u_axis`/`local_v_axis`；若截面写在局部 `(u,v)` 系中须显式传 `profile_frame={"u_axis":..., "v_axis":...}`（回执直出 `profile_frame_base_u_axis`、`profile_frame_base_v_axis` 与 `profile_frame_source`）。实体/切除模式下多段内部接缝自动加入 `<=0.02 mm` 轴向微小重叠（回执 `segment_overlap_mm`）消除共面布尔再生失败，同时保持首尾端面精确零超界。
  - **`helical_sweep` 反向轴 `start_angle_deg` 与 `start_direction`（0.96.0 `FEAT-206`）**：默认局部参考基为 `u = +X`（或 `+Y`）、`v = axis × u`，因此当 `axis=[0,0,-1]` 时 `v = [0,-1,0]`（`-Y`），`start_angle_deg=135` 会落到世界 XY 的 `225°` 而非 `135°`。0.96.0 起可显式传 `start_direction=[dx,dy,dz]` 钉死 `0°` 方向，并在回执 `helical_sweep` 中直出 `local_u_axis`、`local_v_axis`、`axis_unit`、`start_point_mm`、`end_point_mm` 供核对。
  - 传入 `profile_frame={"u_axis":[...], "v_axis":[...]}` 可让原生执行器在写草图前自动按 Creo 实际截面系做精确 2×2 正交对齐（回执见 `sweep_geometry.profile_frame_alignment`；0.94.0 `FEAT-196` 起 `sweep_geometry` 额外直出 `section_frame.origin_mm`/`u_world`/`v_world`/`normal_world` 与 `profile_point_to_world_mapping`，含公式 `P_world = origin_mm + u * effective_u_world + v * effective_v_world` 及前 3 个截面顶点的实际 3D 世界坐标 `sample_points_world_mm`，无需再试错猜轴向）。

- **连续折线 / 弧线轨迹**：多段首尾相接的 `polyline` / `line` + `arc` 可作为单条轨迹一次扫出 U 形圆杆（如护板 Ø60 外框，实测 `afa5d2cc…`）或曲面薄墙（实测 `e6f104df…`）。
- **闭环平面轨迹 + 跨软件截面 `v` 基准换算固定检查步骤**：
  1. `sweep` 的 `profile` 始终是**轨迹起点截面系内相对轨迹起点**的局部 `(u, v)`，不是相对世界原点 `(0, 0, 0)`。当规格书说明“截面 `v=0` 在世界 `Y=0`（而轨迹起点在 `Y=-28.46`）”时，必须先平移：`v_local = v_txt - y_start`（即 `v_txt + 28.460`）。
  2. 显式传 `profile_frame={"u_axis":..., "v_axis":...}`（如 XY 平面轨迹底段切向 `+X` 时传 `{"u_axis":[0,0,1],"v_axis":[0,1,0]}`）；即使目标系与 Creo 实际截面系手性相反（回执 `profile_frame_alignment.det=-1`），执行器也会自动完成 2×2 正交对齐。
  3. 扫掠完成后**立即核对两项**：① `sweep_geometry.profile_point_to_world_mapping.sample_points_world_mm[0]` 首点世界坐标与预期截面顶点一致；② `bounding_box_mm` 在径向/带宽极值与规格书实测锚点一致。
- **与 `extrude(thin=...)` 的选型**：等高竖直折线薄墙优先用 `extrude(thin=厚度)`（无需换算 section frame）；需要沿 3D/曲线扫出圆杆或非竖直截面时用 `sweep`。

## `helical_sweep` 与真实 3D 螺纹（BUG-298 / FEAT-174）

- **0.82.0+ 默认 `frame_mode="constant_axis"`（推荐）**：
  - 底层自动绑定 `pivot_direction`（沿螺旋 `axis`）与 `profile_frame`（**`u` = 径向向外 `+radial_outward`，`v` = `+axis`**），截面在每一圈都严格处于**轴向平面**内，**零扭转**、**不反号**。
  - **规格书轴向牙型 1:1 直接代入**：若螺旋轨迹半径为 `R_helix`，规格书轴向牙型上的点 `(r, y_offset)` 直接写成 `u = r - R_helix`（外侧为正、牙底向轴心为负）、`v = y_offset`，无需换算升角或翻转符号。
  - **长螺纹自动分块（`auto_chunk=true`，默认）**：当 `turns * points_per_turn > 2047` 时，不再静默降采样，而是自动拆成相位严格连续的多段 `curve_from_points` + `sweep`（如 360 圈 × 16 点/圈 = 5760 段 → 3 段，× 34 点/圈 = 12240 段 → 6 段，无需拆成 360 个单圈特征）。回执中 `helical_sweep` 字段直出 `requested_points_per_turn`、`effective_points_per_turn`、`effective_segments`、`chunk_count`、`truncated` 与 `estimated_max_chord_error_mm`（应远小于牙深）。**细牙高精度建议**：默认 `points_per_turn=16` 的弦高误差约 `0.0192×R`（M6×0.25 约 0.056 mm，约占牙深 41%，体积偏差 ~−0.09%）；对细牙高精度件建议显式传 `points_per_turn=32..36`（如 34 点/圈弦高误差降至 0.0125 mm）。
- **外螺纹 `mode="cut"` 必守规则——外缘越过圆柱表皮**：
  - 截面外缘若与圆柱外径相切或仅超出 ~1 µm（如 r=3.0013 切 Ø6），Creo 扫掠切除易报 `unregenerated`（实测 `a014edfa…`）。
  - **正确做法**：沿牙侧斜率（如 30° 牙型角）把外缘外延 **+0.02～0.05 mm** 越过圆柱表面（如 Ø6 杆外延到 `r=3.05`，保持 `r=3.0` 处槽口宽不变），再生稳定且不改变实际切出的槽口宽度与外径。
- **真实螺纹验收红线（切勿只看体积 `V`）**：
  - 若 `u` 轴反号，扫掠会在表皮底下挖出“内部螺旋空腔”——体积 `V` 恰好吻合但表面光滑无螺纹（0.81.0 复盘 `b593c35d…`）。
  - **必须同时核对三项**：① `creo_inspect_model(section="surfaces")` 查外圆柱面残面积明显小于完整 `2πRL`（证明槽口切穿表皮）；② `native_outline_mm` 径向极值精确等于公称外径（不外凸）；③ `sweep_geometry.section_frame` 与 `profile_frame_alignment.applied=true`。
  - **cut_tip 越界量与 V/A 偏差的关系（DEV-131，勿把“越界即可达标”当承诺）**：越界牙型切掉的材料是真实存在的——M6×0.25×90 mm、0.03 mm 越界实测 V 比规格书 +0.41%、A +1.46～1.48%；把 `points_per_turn` 从 16 提到 32 不收敛（残差来自牙型越界与截面定位口径，不是采样不足）。要逼近规格书的 V/A，只能把越界量压到再生稳定下限并让槽口宽保持不变，验收时按实测值对照而非按规格书理想牙型。
- **旧版本（≤0.81.0）兼容说明**：无 `constant_axis` 与自动分块，默认 `normal_to_trajectory` 下 `u_axis` 可能为 `-X` 且每圈扭转约 `pitch/R` rad（M6×0.25 约 4.9°/圈），必须先读 `sweep_geometry.section_frame` 确认符号并按单圈分段。

## 薄壁放样（`creo_new_loft_part`）：U 形薄环带必须拆单舷

- **症状**：把双舷 + 艏尖绕成一个闭合 U 形薄带环（如 20 mm 厚、19 m 长、7 实体在艏尖处尖角掉头）交给 `creo_new_loft_part`，若内弧在艏尖处交叉自交，Creo 的 `ProFeatureReferenceEdit` + `ProSolidRegenerate` 可能静默不重建新截面，残留原始种子棱台几何（实测 Z=[0, 30] mm）。
  - **0.78.0（BUG-289）起**：失败回执会显式给出 `blend_rebuild_status="unregenerated"`、`seed_residual_geometry=true` 与 `suggested_fix` / `affected_alternatives`。
  - **BUG-291 起**：截面存在 `SKETCH_SELF_INTERSECTION` / `SKETCH_CONTOUR_INTERSECTION` 时，在提交到 Creo 前的准入阶段即直接拒绝并点名交叉实体与拆单舷 `suggested_fix`，不再空耗 60 s。
- **正确做法**：把双舷薄环带按对称面**拆成左右单舷两个独立的闭合薄带环零件**（每舷 4 实体：外弧、艏尖封口、内弧、艉端封口，不再绕尖点掉头），各自 `creo_new_loft_part(interpolation="straight", replace_if_exists=true)` 一次成型，再在总装里组装（实测 job `78143e31…`/`761b174c…` 双舷失败 → `03337a98…`/`1f537643…`/`5b1ef9ad…` 单舷一次通过）。
- **非 XY 截面放样（`YZ` / `XZ` 平行平面族）**：
  - **FEAT-168 起**：`creo_new_loft_part` 原生支持同族平行主平面 **`XY`（沿 Z 递增）、`YZ`（沿 X 递增）、`XZ`（沿 Y 递增）**（注意字面量只接受 `"XY"`/`"YZ"`/`"XZ"`，不接受 `"RIGHT"`/`"FRONT"`/`"TOP"`）。其中 `"YZ"` 平面的 2D `(u, v)` 映射到世界 3D 为 **`(y = u, z = v)`**；若上游来自 SolidWorks `Right` 平面 `(u_sw = -z, v_sw = y)`，须先做 `(u_creo, v_creo) = (v_sw, -u_sw)` 坐标换算再写入截面。
  - **免回调直齿锥齿轮/多齿槽放样布尔减配方（0.108.0 实战）**：当常驻放样回调为 `not_loaded` 且需要建带偏心轴 `(y0, z0)` 的多齿直齿锥齿轮时，先将单齿槽两截面平移至齿轮轴 = 全局 X 轴，用 `creo_new_loft_part(plane="YZ", interpolation="straight")` 建单齿槽，再在同零件 `creo_execute_plan` 中依次执行 `datum_axis(TOP∩FRONT)` → `axis_pattern(leader="tooth_loft", count=Z)` → `revolve(mode="add", new_body=true)` 建毛坯 → `boolean_bodies(method="subtract")` 一刀切出全部 Z 齿 → 追加内/外花键与轮毂 → 最后 `geometry_transform(translation=[0, y0, z0], keep_original=false)` 平移回原齿轮轴心（单件单实体、零回调、100% 精确）。
  - **多截面光滑球鼻艏配方（无回调实测）**：采用 `creo_new_loft_part(interpolation="smooth")` + `YZ` 平行截面；每个对称截面由两条闭合 `b_spline` 组成（正半曲线控制点/节点原样，负半将控制点按 Y 镜像并反序、节点按 `1-k` 反序），起终点闭合于 `Y=0`；前端收敛尖点无点截面时，用末截面微缩（如缩放 0.045）近似收口（BUG-296 起米级大坐标 B 样条自动按比例放宽容差，无需手工反复加 `geometry_tolerance_mm`；实测 job `cfa16ce…`）。
  - **双弧曲面薄墙配方（无回调实测）**：上下两缘各做 20 mm 向内偏置的单舷闭合薄带环（4 实体：外弧+艏尖封口+内弧+艉端封口），用 `creo_new_loft_part(interpolation="straight")` 建成左右舷独立零件，再在零件上切长孔并总装（实测 jobs `3ca046c4…`/`9c529cc5…` + `d4471271…`/`a9ebe792…`）。
  - **旧版本（≤0.78.0）绕行**：仅接受 XY 水平截面时，在局部 XY 坐标系按 Z 递增建好独立零件，再在总装中用 `placement="fixed"` + `rotation_matrix` 旋转对齐。

## 种子放样后追加特征、轴阵列与无回调替代（BUG-297 / FEAT-173）

- **单件继续追加特征（勿多余拆件）**：`creo_new_loft_part` 仅限制“不能向已有零件插入放样”，其产物仍是标准可编辑零件（`model_id`, `revision=1`）。可用 `creo_execute_plan` 继续追加 `sketch`、`extrude`（加料/切除）、`revolve`、`hole`、`datum_axis`、`axis_pattern`、`round` 等全部非放样特征，最终保持单件单实体（如桨叶放样 + 轮毂 + 中心孔 + 180° 轴阵列为 1 个零件）。
- **对放样特征做 `axis_pattern`**：Creo 要求阵列轴在特征树中位于 `leader` 之前。**FEAT-173 起**若 `axis_pattern` 引用的独立 `datum_axis`（及其纯基准祖先）建在 `leader` 之后且不依赖 `leader`，执行器会自动将它们重排到 `leader` 之前（回执 `axis_auto_reordered=true`）；在 **≤0.81.0** 上须在 `axis_pattern` 前显式执行 `datum_axis` → `reorder_features(["axis_label"], before="loft_label")` → `axis_pattern`（实测 `f4d5810d…`）。
- **无端点相切外鼓与回转等价替代**：`creo_new_loft_part` 底层为 Creo 普通 Solid Blend，不暴露起止相切/切线因子控制。3 截面 `smooth`（如桨叶）若因无端相切出现中段外鼓，可增加中间截面（4–8 截面）压住插值过冲；对轴对称/正交纺锤与臂端锥，优先用三点圆弧 `revolve(mode="add")` 替代放样（零外鼓且两正交体直接 `mode="add"` 自动并合）。
- **无回调对称双支放样配方（如双叶螺旋桨 P03）**：单次 `creo_new_loft_part` 仅能生成 1 支放样体；对中心对称双叶/双支件，推荐：① 用 `creo_new_loft_part` 建单叶放样（必要时加过渡截面控制厚度）；② 同零件 `creo_execute_plan` 先补轮毂与中心孔，再调 `mirror`（或 180° `axis_pattern`，独立基准轴会自动前置重排 `FEAT-173`）生成对称第二叶，保持单件单实体、无需拆成多件总装。**`mirror` 正确写法勘误**：`mirror` op 没有 `scope` 参数，`references[].kind` 也不支持 `"body"`。整件镜像合并写 `{"op":"mirror","label":"blade_pair","plane":{"kind":"datum_plane","axis":"y"},"references":[{"kind":"part"}],"keep_original":true}`（`plane.axis` 是**法向**：`axis="x"` 为 YZ 面、`axis="y"` 为 XZ 面、`axis="z"` 为 XY 面）；仅镜像某个可回放源特征写 `references=[{"kind":"feature","label":"<源特征label>"}]`；Creo 实体镜像用 `kind="feature"` 回放源特征或 `kind="part"` 整件镜像，不要传 `kind="body"` 或 `scope="part"`。

## 工业自由曲面工程实践（基线 0.137.0，`FEAT-271`）

面向外观壳体/多面组曲面建模，严格按 `main`（`v0.137.0`）已公开能力执行，不依赖未交付算子：

1. **对称中面控制**：优先只建右半模（`X >= 0`），关于 `X=0`（`YZ` 平面）镜像合并。当前 Loft `normal` 与 `curvature`（G2）边界条件仍保持 **Fail-Closed**（提交前报 `SURFACE_LOFT_BOUNDARY_CONDITION_REJECTED`），不得假定“曲线落在对称面即自动正交”。实际做法是在截面草图/空间曲线端把跨中轴切矢设为垂直 `X=0`（或在支持 `element_tree` `tangent` 的宿主上加对称面辅助薄带并设 `condition="tangent"`），镜像 + `quilt_merge` 后必须调用 `creo_inspect_surface_quality(edges=[...])` 实测中缝 `max_g1_angle_deg < 0.1°` 与在线 `sampled_g2`。
2. **优先四边大面、避免退化极点**：主壳体按清晰四边拓扑拆片（`surface_loft` 2–8 截面 + 2–8 导线，先用 `mode="preflight_references"` 检查网格相交与顺序），避免把大片自由曲面强行收束到单极点导致法向退化或抽壳崩溃。确实需要尖端收口（如握把尾端 `P3`）时，把主体铺到次末截面（`P2`）后**单独建一个共享边界截面的收敛点放样**（Creo 10 `resident_panel` 严禁在同特征内同时传收敛点与 `guides`）。2 开放非复合曲线且无导线时，可在 `resident_panel` 使用受限公开 `control_points`（`v0.136.0`，1–2 组、`t` 严格递增、常驻回调 `protocol=4` 就绪；超界返回 `LOFT_CP_*` Fail-Closed）抑制扭转。
3. **三维线网与变截面回退边界（`v0.137.0`）**：
   - 已公开：`creo_curve_from_points`、`composite_curve`、`intersect_curve`（`quilt_quilt` / `quilt_datum_plane`，`branch_policy="all_branches"|"require_single"|"nearest_midpoint"`，多支绝不静默合并）、受限 `surface_curve_offset`（必填 `offset_semantics="kernel_normal_to_surface"`，沿参考面法向偏移，**非测地沿面距离**，`geodesic_verified=false`）。
   - 仍 Fail-Closed：原生可变截面扫描 VSS/`trajpar`（Task 2.2 Creo 10 实机 4/6 通过、2/6 截面 `trajpar` 关系无公开 C TOOLKIT API 阻塞）→ **统一回退多截面 `surface_loft` 配方**（`creo_get_recipe("variable_section_sweep")`）；测地沿面偏移（`OFFSET_IN_QUILT` / `PRO_OFFSET_BOUNDARY`）、多段 `project_curve_chain`、`wireframe_chain_loft`、非平面 N 边 Fill（Task 3.1）、独立 `quilt_offset`（Task 3.2，注意 `creo_surface_offset` 产出偏置实体壁而非独立面组）保持 Fail-Closed，严禁提前调用或假定可用（勘误：`surface_round` 边缘圆角的 `chordal` 与 `conic`（`conic_rho`）后续版本已开放，仅 `surface_round` G2 圆角仍 Fail-Closed；圆角 `conic_rho` 是圆角横截面参数，**不是草绘截面 Conic 曲线**）。
4. **加厚 / 抽壳前先做曲面体检**：在 `thicken` 或 `solidify -> shell` 前，先调只读 `creo_inspect_surface_quality`（`revision` 不变）：
   - 传 `edges=[边A, 边B]` 核对在线 G1 与 `seam.sampled_g2`（`max_abs_curvature_diff_per_mm`、`worst_station.point_mm`）；
   - 传 `faces=[{"kind":"surface","id":N}, ...]`、`wall_thickness_mm` 与 `pull_direction` 核对裁剪有效 UV 域 K/H 曲率、`local_min_concave_radius_mm` / `local_thicken_risk_level` 与拔模角 `draft`（正角=正常出模、负角=倒扣）。注意 `local_thicken_risk_level` 只是**局部有向凹曲率风险筛查**，不保证全局加厚/抽壳无自交。
5. **长链操作前先保存重载**：大面骨架与关键 `mirror -> quilt_merge` 完成后，先用 `verify_mode="final_reload"` 落盘确认 `saved_file_reloaded_and_verified=true`，再用 `creo_inspect_model(section="quilts")` / `creo_measure_surface_group`（`open_edge_records`）确认当前拓扑与开放边 ID，再接下游 `surface_trim` / `surface_round` / `solidify` / `shell`（跨作业持久 `as_quilt` 别名与专用边链选择器 Task 4.1/4.2 尚未合入 `main`）。参考配方：`creo_get_recipe("boundary_blend")`、`creo_get_recipe("surface_trim_merge")`、`creo_get_recipe("variable_section_sweep")`。

## 多站放样花纹把手与截面工艺护栏（BUG-415 / FEAT-277 / FEAT-278 / BUG-416 / FEAT-279）

> 完整造型流程、参数权衡与验收清单直接调用 `creo_get_recipe(topic="fluted_l_handle")`（配方文件 `fluted_l_handle.md`）。本节给调用时的速查规则。

### A. 截面上限 32 与密花纹相位混叠规避
- `surface_loft` `sections` **2～32（含首尾收敛点）**；`resident_panel` 上限 8；非 `smooth` 插值段 >2 会被拒（要把直段与弯段组合请拆成独立特征后 `quilt_merge`，不要传 `straight` 给 >2 截面）。
- 收敛点 `{kind:'point',...}` **最多 1 个**，只能在 `sections[0]` 或 `sections[-1]`；两端都要收口时用「微缩末截面（面积非零）+ 端盖/圆角」或两次共边界放样，不要传双端点。
- **相位步进判据**：对 `k` 瓣周向花纹，相邻两站花纹物理转角 `Δφ` 对应的每站瓣周期相位步进为 `p = k·|Δφ|/(2π)`。B-spline 插值在 `p > 0.33`（Nyquist 极限）必混叠成「串珠」，工程控制线取 **`p ≤ 0.30`**（新版 `craft_precheck.phase_aliasing.max_phase_step_cycles_per_station` 会直接算给你并给出 >0.30 告警）。
  - `N` 站（上限 32 含端点）放不下高瓣数 × 大总扭转时：优先**减少瓣数 `k` 或减小总扭转角 `Φ`**，并把站位向扭转变化剧烈区集中；不要为了塞下而砍断单段内波形。`interpolation="smooth"` 是离散截面的 B-spline 逼近，报告中如实声明「非解析螺旋律严格无混叠」，以 `craft_precheck` 和实测体积/面积为证。
- **端帽禁止 `clamp` 截面位置**：用 `C_end + n_end·(s - S_TOTAL)` 沿端切矢直线外推。把 `s` 夹紧到 `S_TOTAL` 会产生多个完全重合的截面，导致 smooth 放样端部剧烈过冲/体积缩水一半。新版在创建前对相邻非点截面重合（质心距 <0.02 mm 且对应点最大偏差 <0.05 mm）直接报 `SURFACE_LOFT_PRECHECK_REJECTED`，不创建特征。

### B. 曲线 ID 命名空间与 `surface_loft` 提交前核对
- `curve_from_points` 回执里 **`curve_id` 才是 `PRO_CURVE` 几何 ID（type 62）**，`feature_id` 是 `PRO_FEATURE` 特征 ID（type 3）。
- 批量映射一次查：`creo_inspect_model(detail="full", section="features", include_geometry_ids=True)` → 每条特征的 `geometry_ids` 与 `curve_geometry_ids`（FEAT-279 新增参数）。不带该参数的旧版用 `section="feature_geometry"` 过滤 `type == 62`。
- **BUG-415 起**：`{kind:'curve', id}` 若 `id` 命中 `PRO_FEATURE` 且恰有 1 个非复合 `PRO_CURVE`，自动解析并在 `section_sources[].resolved_from_feature_id` 披露；若特征是点/面等非曲线特征或有 ≥2 条非复合曲线，提前报 `SURFACE_LOFT_INPUT_REJECTED`（附 `candidate_curve_ids` 和 `use_instead`）。闭合双弧草图截面仍优先传草图 `label` 或裸整数 ID（不带 `kind:'curve'`）。
- 旧版（0.139.1～0.141.1）误传特征 ID 时，`ProModelitemInit` 不会报类型错，会一路走到 `CompleteFeature=-1`，`section_errors.available=false` 并显示 `no section solve ran before this failure`（放样引用外部曲线，本来就没有 `ProSectionSolve` 截面求解阶段）。新版把真实原因和已解析 ID 对照写进 `unavailable_reason` 并在 `section_sources` / `craft_precheck` 中给出上下文。
- 放样回执重点核对（不要只看 `feature_status`）：`section_sources[].ids` 与 `resolved_feature_ref_count`、`craft_precheck.warnings`（面积骤降 >20%、面积增长 >25%、中心线最小弯半径/最大截面半径 <1.0、相位步进 >0.30、法向绕向相反、面积低于周长积分预估 80%）；`quilt_merge` 回执 compact 直接给 `closed`、`quilt_closed_native`、`open_boundary_edges`，**闭合且体积合理后再 `solidify`/`thicken`**。杆部体积用 `Σ 0.5·(A_i+A_{i+1})·Δs` 做量级核对，偏差 >20% 或实体数不符预期立即停线排查。

### C. 主脊线 G0 内部连续性：看收敛比，不看固定角度阈值
- 对放样/扫掠主脊线调用 `creo_curve_from_points(..., include_continuity=True)`（或 plan op `curve_from_points` 传 `"include_continuity": true`，FEAT-278），读 `continuity_report`：
  - 采样区间数 `180 / 360 / 720 / 1440`；`tangent_jump_convergence_ratios` 按「粗分辨率跳变 / 细分辨率跳变」计算，**光滑 G1 曲线比值 ≈ 2**，真正 G0 折角比值 ≈ 1。
  - `g0_degenerated` 判定规则：比值中位数 `< 1.5` 且最细分辨率最大跳变角 `> 1.0°`。因此光滑圆弧在 180 区间下本来就有约 2° 弦切角跳变不会误判，而 2° 的小折角（传统 5° 阈值会漏掉）也能识别。
  - 辅助指标：`peak_curvature_per_mm`、`min_curvature_radius_mm`、`g2_consistent`（采样证据，非解析 C2 证明；失败时 `measured=false` 且不给伪造的 `false` 标志）。
  - 注意语义边界：`continuity_report` 测的是**拟合生成后的曲线**。`curve_from_points` 用三次 C2 B-spline 插值，输入折角会被圆滑过渡，因此它对输入折点通常报 `g0_degenerated=false`，此时要看 `min_curvature_radius_mm` 是否过小而暴露局部曲率尖峰；要判断分段直线/圆弧本身是否相切连续，应对原始点列分段端点另行核对。

### D. 四类曲面 Fail-Closed 与标准声明模板
查 `creo_capabilities(keyword="fail_closed")` 或 `creo_capabilities(category="surface")` 的 `fail_closed_capabilities` 数组；关键词消歧已由 FEAT-279 内置：

1. **草绘 Conic 截面曲线**：`fail_closed_unsupported`。`keyword="conic"` 返回的 `round`/`surface_round` 是边缘圆角 `conic_rho`，不是草绘 Conic。替代：圆/椭圆用精确草图圆/椭圆/弧；抛物线/双曲线按解析式密采样 → `curve_from_points` 并声明为 B-spline 插值逼近（核对 `max_point_error_mm`）。
2. **原生 Style 曲面**：`fail_closed_unsupported`。`keyword="style"` 只命中工程图线型 `creo_drawing_view_update`。替代：多截面 `surface_loft` / `boundary_blend`，或 CrossCAD-IR 显式交换。
3. **VSS / `trajpar` 可变截面扫描**：`fail_closed_unsupported`（FEAT-271 Task 2.2 已留 `trajpar` 关系式 API 硬缺口 GAP）。`keyword="sweep"` 只返回定截面 `creo_sweep`；`trajpar` 零命中也不许猜字段。替代：离散站位截面曲线 + 多截面 `surface_loft`（本节前 A–C 护栏）。
4. **独立 `curve` 截面端切向约束 / Loft `normal`、`curvature` G2 边界**：`partial_fail_closed` / `fail_closed`。`boundary_conditions` 的 `tangent` 只支持首尾 `edge` 截面（借所属面定切向）。替代：用几何过渡截面逼近并在结果中声明非原生边界约束，或实测 `creo_inspect_surface_quality` 核对中缝 G1/G2。

**标准声明模板（回复用户与验收报告统一句式）**：
> 当前 MCP `<实测版本>` 未验证支持 `<X>`（`creo_capabilities(keyword=...)` 返回的模糊命中 `<Y>` 实际是 `<Y的真实功能>`，不能当 `<X>` 用）。本次采用免 Callback 替代 `<Z>`，其近似点/未证明项是 `<如实列出>`；全程未虚构工具名、计划 `op` 名或参数名。

### E. 预览辅助曲线与自定义视角（问题 4 / 8）
- `curve_from_points` 用 `ProImportfeatCreate` 生成的是 `PRO_FEAT_IMPORT`（特征类型码随版本，勿只按固定整数硬编码判断），旧版 `preview.h` 只隐藏 `PRO_FEAT_CURVE` 导致截面线污染所有预览图。BUG-416 起预览守卫把「0 个 `PRO_SURFACE` 且 ≥1 个 `PRO_CURVE` 的纯曲线导入特征」一并临时隐藏、截图后恢复，回执 `datum_display` 给 `hidden_curve_feature_count`（含导入曲线）与 `hidden_curve_import_feature_count`，并保留 `restore_status`。
- `jpeg_options.view_matrix` 为 3×3 正交矩阵：按 `M·Mᵀ=I`（容差 1e-4）与 `det=+1` 校验，行向量约定 `v' = v·M`，三行分别是相机的右/上/观察方向单位轴。用叉积做 Gram-Schmidt 得到基向量 `u, v, w` 后要逐行写入（不要把三个基向量堆成三列），提交前本地自检 `max(abs(M·Mᵀ - I)) <= 1e-4`。

## 扫掠路径合并、X 轨迹定向与空间折弯规范化

- **多段离散曲线先合并为单一连续曲线再用于扫描**：
  - 将螺旋线、过渡样条、圆弧等多段轨迹先合为一条单一连续曲线再供 `sweep` 或拉伸引用：不仅能减少碎面、提升下游倒圆成功率，而且未来替换局部段时只需改合并曲线本身，下游特征结构更稳定。
  - **MCP 落地**：多段 3D 线/弧/样条优先使用 `composite_curve`（内存直建 `PRO_INTF_NEUTRAL`，无外链）或离线统一采样后单次 `creo_curve_from_points` 生成单条 C2 样条；涉及高扭转花纹扫描时严禁用 `line+arc` 拼接替代单样条（见 [surface_pitfalls.md](surface_pitfalls.md)）。
- **可变截面扫描的「水平/竖直控制（X 轨迹）」与 `trajpar` 分段思路**：
  - 工程场景（如圆柱凸轮运动槽）中，仅靠默认“法向于原点轨迹 + 自动水平/竖直”会导致截面绕切向自旋扭转；需要额外引入辅助方向链（X 轨迹）锁死截面 X 轴朝向。
  - `trajpar ∈ [0, 1]` 分段驱动思路（如飘带波浪边：两端区间按 `sin(360*trajpar*k)` 波动、中间区间恒定）在原生 VSS 中受 `trajpar` 关系控制。
  - **MCP 边界与替代**：原生 VSS/`trajpar` 仍保持 **Fail-Closed**（无 `trajpar` 关系绑定 API）；截面姿态防扭转优先使用 `creo_sweep` 的 `pivot_direction` / `profile_frame`（定截面），截面形状沿路径分段变化时改用离线按 `t ∈ [0, 1]` 采样生成多站位截面曲线 + `creo_surface_loft(interpolation="smooth")`（≤ 32 站位，详见 [parametric_curves.md](parametric_curves.md)）。
- **空间折弯管材/护套/线材的路线选型**：
  - **最小步骤空间线材（如回形针/异形弯钩）**：能用单条 3D 样条轨迹（`creo_curve_from_points`）+ 一次圆截面 `sweep` 完成的，不要绕道做辅助投影曲面再求交曲线。
  - **胶管螺旋护套**：Creo 交互建模常用“双重扫描法”（先扫一条旋转角度线面再提取螺旋边界扫护套）与“骨架折弯法”（先建直护套再沿管线边链折弯，再生更快）；**MCP 边界**：无原生骨架折弯（`spinal_bend`）工具，需直接离线计算沿 3D 中心线叠加螺旋偏置的护套轨迹点列 → `creo_curve_from_points` → `sweep`（详见 [parametric_curves.md](parametric_curves.md)）。
  - **热管/管路规范化**：统一采用“标准截面规格表 + 中心路径驱动 + 固定坐标系装配”范式，保持数据流单向向下、避免外部参照闭环（见 [accuracy_and_robustness.md](accuracy_and_robustness.md)）。
