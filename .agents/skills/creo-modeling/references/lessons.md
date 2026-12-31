# 复杂建模实战经验精选（creo-modeling）

> 本文档只保留**代码校验无法自动拦截的建模策略**（基线 `v0.99.0`）。更早版本（`0.70.0`–`0.96.0`）的逐轮复盘流水账已归档至 Git 标签 `archive/pre-docs-cleanup-v0.96.1`。

## 1. 草图与回转策略

- **回转（revolve）浅弧/窄槽首选草图内 `centerline`**：在同一草图中显式画出 `centerline` 作为回转轴，并用 `axis: {"type": "centerline"}`（或按规范填 `sketch_points` 的 `start_mm`/`end_mm`），避免基准轴偏移误差。
- **单平面复杂轮廓优先拆步**：同一草图里嵌套过多相交/相切子环时，拆分为“外轮廓加料 + 内腔/槽口切除”，能显著降低再生失败与端点焊接漂移。
- **圆弧切点优先 `three_points`**：`Arc` 在 `center/radius/angles` 出现微小端点偏差时，按 `profile_diagnostics` 提示改用 `three_points`（显式起/中/终点）可彻底消除缝隙。

## 2. 扫描（sweep）与螺旋扫掠（helical_sweep）

- **螺旋花纹/斜筋用 `frame_mode="constant_normal_follow_axis"`**：绕轴螺旋扫掠默认固定法向会让远离轴线的截面外飘；启用 `constant_normal_follow_axis` 并设置合适 `twist_segments`（如 4–8 段）可保证端面平齐且径向贴合（多段内部接缝会自动引入 `<=0.02 mm` 轴向微重叠以防共面再生失败）。
- **显式钉死 0° 基准**：需要与后续 `axis_pattern` 或 `mirror` 对齐时，给 `helical_sweep` 传 `start_direction`，并核对回执中的 `profile_frame_base_u_axis`/`profile_frame_base_v_axis`/`local_u_axis`/`start_point_mm`。
- **扫掠截面方向检查**：首特征或复杂轨迹扫掠后，先查 `sweep_geometry.section_frame` 与 `sample_points_world_mm` 确认截面在世界坐标中的真实落位，再叠下游特征。

## 3. 切除、布尔与特征编辑

- **切穿与偏移优先显式留余量**：通孔/通槽切除用 `through_all` 或在起止面外各留 `>=1 mm` 偏置，避免精确共面引发零去料或残膜；必要时结合 `extrude.start_offset`。
- **先成型主体再切细部**：先完成大体积加料与主腔体，再做局部槽/孔/筋，最后统一倒角/圆角；遇到 `feature_state(action="delete")` 重建时默认会自动清理孤立空体。

## 4. 圆角与倒角

- **批量圆角/倒角前先 `dry_run=true`**：大批量选边（尤其含内凹台阶或相邻圆弧）先预检，重点看 `round_size_reaches_arc_radius`、`concave_chamfer_exceeds_step_width` 与 `duplicate_circle_pairs`。
- **善用 `edge_filter.convexity` 与 `on_reference_failure="skip_failed"`**：用 `convexity: "convex" | "concave"` 精确隔离内外边；多面角非对称倒角优先 `chamfer_type="distance_angle"` + `reference_mode="sequential"` + `angle_reference="auto_planar_neighbor"`。
- **内凹超大倒角/变截面过渡改用 `revolve(mode="cut")` 或扫掠切除**：当倒角尺寸接近环形台阶径向宽度时，原生倒角极易失真或失败，直接旋转切除更稳。

## 5. 放样、曲面与免回调替代

- **无常驻回调（`loft` 不可用）时的替代路线**：简单变径回转体直接用 `revolve(mode="add")`（一次通过 `creo_execute_plan`），多截面异形体优先看内置种子库（`creo_list_seeds`）或调用 `creo_callback_status(enable_autostart=true)` 启用常驻回调。
- **开放面组封口再实体化**：检查 `quilt_closure` 确认所有开放边已封闭后，再执行 `surface_merge` + `solidify`。

## 6. 装配、位姿与视觉自检

- **跨软件位姿矩阵约定**：外部说明书给出列向量变换 `P_root = A · P_local + T` 时，必须设 `rotation_convention="column"`；若直接提供 13 元组，优先用 `AssemblyPose.transform_13`（注意单位默认 `"m"`）。
- **严禁负行列式镜像矩阵**：若 `det(R) ≈ -1`（`CHIRAL_MIRROR_TRANSFORM`），不能靠装配位姿强行镜像，必须另建镜像零件 `.prt` 后再装配。
- **装配与复杂零件必做多视角视觉自检**：按 [visual_check.md](visual_check.md) 导出正交 + 等轴测 JPEG，结合 `mass_properties`、`bounding_box`、`surface_type_summary` 与 `check_interference` 联合验证。

## 7. 代表性复杂项目实战备忘

- **四旋翼无人机（11 件 / 24 实例，v0.99.0 实战 → v0.100.0 已修复并并入对应手册）**：
  - **跨软件 13 元组位姿直接摄入（已并入 `assembly.md`）**：`assemble_component` 直接传 `transform_13` 原值 + `transform_13_length_unit="m"` + `rotation_input="orthonormalize"`，无需手工转置；用 R 不对称实例的规格书判别点验算全局坐标。
  - **大半径凹圆角退化（已并入 `round.md`，v0.100.0 `BUG-333` 已拦截）**：对向凹谷 R177.8 导致圆角面重叠退化、STL 断链与切槽零去料误报；0.100.0 起 `dry_run` 报 `concave_fillet_overlap_risk`、`round` 落地自检质量属性与面求值、STL 失败附带断链锚点与排障提示。
  - **`body_pattern`（flex_move）多实例修复（v0.100.0 `BUG-334` 已修复）**：0.99.0 及以前因未快照原体面列表导致 `b1→b2→b3` 指数翻倍报 `unregenerated`；0.100.0 已按组快照原体面列表修复，极复杂多特征体仍可退特征级 `axis_pattern`。
  - **`round` 孪生边（已并入 `round.md`，v0.100.0 `BUG-335` 已收紧容差）**：0.100.0 起 2.54 厚板 R1.26 不再误报 `degenerate_full_round`；等半径满板厚开放端面直接用 `full_round` edge-pair。
  - **`edge_filter` 长度扩窗（已并入 `round.md`，v0.100.0 `FEAT-215` 已增强回执）**：默认 `tolerance_mm=0.05` 双向扩窗，0.100.0 回执直出 `tolerance_mm`/`effective_length_window_mm`/`matched_length_range_mm`。
  - **无图装配自检（已并入 `visual_check.md`）**：AI 无法看图时用 `creo_inspect_model(section="component_bounds")` 紧 AABB + 判别点验算替代视觉看图。
  - **回转体与扫掠机身**优先检查 `axis_auto_reordered` 回执。
- **H-845 斯图尔特平台（精密法兰与多面角倒角）**：环形台阶内凹倒角先核对 `radial_step_width_mm`，六角/多边形斜面倒角用 `distance_angle` + `sequential` 逐边指定邻面。
- **火星车结构原型（17 零件 / 4 装配）**：轮胎人字花纹采用 `helical_sweep(constant_normal_follow_axis, points_per_turn=32, twist_segments=6)`（实测体积误差 `-0.024%`、质心误差 `<=0.001 mm`）+ `axis_pattern` + 同计划 `mirror` 一次成型；P14 `cup` 等自洽 TXT 坐标直接按原值执行无需手工重推；T PIPE 等径双圆柱相贯 R3 用 `adjacent_surface_types=["cylinder","cylinder"]` + `exclude_tangent_edges=true` + `propagate_tangent_chain=true` 一次过；跨零件装配走 `rotation_convention="column"`、`placement="fixed_with_constraints"`（保留配合且零漂移）与 `obb_corners_bounding_box_mm` / `check_interference` 闭环核验。

- **简易机械爪夹具（11 零件 / 25 实例，v0.101.0 实战 → v0.102.0 已修）**：
  - **`sweep` 起扫端反转与 `profile_frame`（已并入 `sweep.md`，v0.102.0 `BUG-337` 已修）**：0.102.0 起 `profile_frame_alignment.applied=false` 直接失败回滚并报出实际 `section_frame` 与 `trajectory_reversed`；≤0.101.0 须人工核对 `section_frame.origin`、`applied=true` 与 `sample_points_world_mm`。
  - **贴面凸台先精确试建（已并入 `spec_parsing.md`）**：耳板 5 mm 与扫掠臂 Y=±4 贴面精确并合 `bodies=1`；盲目微伸 0.25 mm 挤入 8 mm 连杆空档导致 50.80 mm³ 干涉，去微伸后 0 干涉。
  - **`full_round` 选边与多组（已并入 `round.md`，v0.102.0 `FEAT-222` 已支持）**：0.102.0 起支持 `edge_filter`、2k 对称孪生边自动配对与多组 `references[]`；≤0.101.0 需先查边 id 再分 job 提交。
  - **`probe_points` compact 与装配支持（已并入 `visual_check.md`，v0.102.0 `BUG-338`/`FEAT-221` 已修）**：0.102.0 起支持装配体根坐标系跨组件探点（带 `hit_components`）并在 compact 直出结果；≤0.101.0 仅支持 part 且需 `detail="full"` 读取。
  - **零件 `replace_if_exists` 后刷新装配（已并入 `assembly.md`，v0.102.0 `FEAT-220` 已支持）**：0.102.0 起可用 `creo_regenerate(reload_components=true, rebind_by_name=true)` 或 `component_source_overrides` 原地重绑新 `model_id`，`creo_new_assembly` 亦支持 `replace_if_exists=true`。
  - **SolidWorks GetBox 包络对账（已并入 `spec_parsing.md` / `assembly.md`）**：总装跨软件包络核对 `obb_corners_bounding_box_mm`（六边界吻合 ≤0.0022 mm）。
- **贴合式太阳眼镜（单件多体 3 实体：曲面扫掠+对称加厚+独立镜片+镜像构造，MCP 0.104.0 / Creo 12.4.0.0 实战）**：
  - **`dry_run` 的作用域（0.104.0 踩坑 → 0.106.0 文档与 schema 明确）**：`creo_execute_plan` **工具本身没有 `dry_run` 参数**（传 `creo_execute_plan(dry_run=true)` 报 `unknown argument 'dry_run'`）；`dry_run=true` 只能写在 **`round` / `chamfer` / `sheetmetal_bend` 的 op 字典内部**（如 `{"op":"round","dry_run":true,...}`）。其它计划只能本地静态校验 + 临时探针模型实测，不要传工具级 `dry_run`。
  - **周期闭合 B 样条（0.106.0 `FEAT-240` 已原生支持）**：直接传 `{"type":"b_spline","name":"bs_per","degree":3,"periodic":true,"control_points":[...N 个不重复控制点...],"knots":[...N+1 个区间断点...]}`（`name` 为草图内实体名，必填）（`knots` 省略则取 [0,1] 均匀；`closed:true` 等价 `periodic:true`），服务端用 Boehm 插节点精确转夹持 B 样条（本机实测与原周期曲线点态误差 `~1e-14 mm`），无需手工预插节点。字段名是 **`control_points`**（不是 `controlPoints`/`nurbs_control_points`）；参数语法可在线查 `creo_capabilities(category="sketch", keyword="b_spline")`（0.106.0 已支持实体关键字检索）。0.106.0 同步加密了原生/Python B 样条面积采样并给 `sketch_shifted` 设 1e-6 mm 噪声下限，旧版 ~0.17% `SKETCH_AREA_DRIFT_WARNING` 假漂移与单开放曲线两端自配端点噪声已消除。
  - **`thicken`（0.106.0 `BUG-341` 已修复 `new_body=true`）**：`side="symmetric"` 的 `thickness` 是**总壁厚**（每侧 `thickness/2`；CrossCAD `side="both"` 会自动传 `2T`）。`new_body=True` 在 0.104.0 被 Creo 静默忽略并并入当前激活体，0.106.0 起原生在加厚前新建并激活独立 body（元素树不写 `PRO_E_BODY`），完成后校验新体非空、自动清理空默认体，回执返回 `body_id`/`body_label`/`new_body_verified=true` 与 `source_area_mm2`/`area_after_mm2`；`new_body=True` 仅限 `mode="add"`。`redefine_solidify_body` 对 thicken 明确报 `FEAT070_THICKEN_NOT_REDEFINABLE` 并指引改用 `thicken(new_body=true)` 重建（不再报难懂的 `PRO_E_BODY` -1）。0.104.0 的“微种子 extrude 吸收”绕法不再必需；若引用体优先用回执 `body_id` 或回执核对的体标识。
  - **`mirror` 边界与诊断（0.106.0 `BUG-342`）**：不支持 `kind:"body"`（schema 直接拒绝并给出替代路径）；`kind="feature"`/`"extrude"` 只给 `"id"` 时 0.106.0 起会反查 label 别名命中特征镜像回放。对镜像对称规格书，直接镜像坐标重建仍是最稳路线之一。关于 12.4 上 `quilt_feature` 报 `ProFeatureWithoptionsCreate=-1`：本机 Creo 10 实测普通曲面 `extrude` quilt 原生镜像成功，L 形裁剪 quilt 的 12.4 失败未能在本机复现（12.4 未实机回归）——遇到失败不要盲重试，读 compact 回执的 **`failed_operation`** 块（含 `index`/`operation`/`message`/`toolkit_code`）和顶层 `message`；注意 **`result.operations` 只列失败前已完成的 op**，统计其中失败项会得到 `operations_failed_count=0` 的假象。
  - **`surface_trim` 草图工具（0.106.0 `FEAT-241` 已支持）**：可直接传 `tool={"kind":"sketch","label":"trim_sk"}`（仅允许 `keep_near_point`、不传 `offset_mm`；可选 `depth` 默认 200、`direction` 默认 `symmetric`），计划适配器自动在 trim 前插入帘面曲面拉伸 `<trim_label>_curtain` 并把 tool 改写为该 quilt，回执保留 `area_before_mm2`/`area_after_mm2`（0.106.0 已把四个面积字段提升为 compact essential 字段）。
  - **镜像路径 `sweep` 与 `trajectory_start`/`flip_trajectory`（0.106.0 `FEAT-242`）**：Creo 内核常固定草图链起扫端（调整草图实体书写顺序、交换线段 start/end 或 `ProCollection` 顺序均不改变本机实测 L 轨迹的默认起点）。0.106.0 起 `sweep` 接受 `trajectory_start="start"|"end"` 与 `flip_trajectory: bool`（`trajectory_start` 未给时，`flip_trajectory=true` 等价 `trajectory_start="end"`），回执给出 `sweep_geometry.trajectory_start_verified`；若显式请求的起点与实测 `section_frame.origin_mm` 相差 >1 mm，直接失败并报 `SWEEP_TRAJECTORY_START_NOT_ACHIEVED`，**错误消息一次性给出实测 origin 与 normal**（不再 3–4 次盲试）。此时省略 `trajectory_start` 并按实测 `section_frame` 写 `profile_frame`（`u_axis`/`v_axis` 必须与实测 normal 正交）与 `profile`（局部坐标相对 `section_frame.origin_mm`；`profile_frame` 里写 `origin` 不会移动截面原点）即可。另外 `sketch` 的 `plane="XZ"` 规范法线为 `-Y`，自定义解析平面传 `normal=[0,1,0]` 会同时翻转 normal 与默认 v 轴方向，注意核对 `frame_mismatch`/法向。
  - **体包络、面积字段与 JPEG 基准轴（0.106.0 / 0.108.0 修复）**：`creo_inspect_model(section="bodies")` 的 `bbox` 仍是内核保守再生盒（现在附 `conservative_bbox_mm`/`bbox_basis` 标识），紧包络看顶层 `bounding_box_mm`；多体零件总体积用各实体体体积求和或对账 `body_counts.with_material`。`creo_export_model(format="jpeg")` 与自动预览在 0.106.0 起隐藏可见 `PRO_AXIS`，0.108.0 起进一步递归装配子组件并隐藏独立草图曲线 `PRO_CURVE`（截图后按原可见性精确恢复）。（注：0.107.0 在 Creo 12.4.0.0 曾实测 4 视角导出仍混入细青线，0.108.0 已新增 `PRO_CURVE` 隐藏但 12.4 待复测；看图时优先用 `body_counts` 与 `native_outline_mm` 排除多余几何，勿凭青线误判实体毛刺。）
- **差速器齿轮箱（8 零件 + 7 组件总装，v0.107.0 实战 → v0.108.0 已修复）**：
  - **免回调直齿锥齿轮（已并入 `sweep.md`）**：`creo_new_loft_part(plane="YZ")` 仅接受 `"YZ"`（2D `(u,v) -> (y=u, z=v)`），配合全局 X 轴居中 `axis_pattern` + `revolve(new_body=true)` + `boolean_bodies(subtract)` + `geometry_transform` 可免常驻回调单件造出精确 13 齿锥齿轮。
  - **大批量跨软件圆角与相贯样条边（v0.108.0 `BUG-348`/`BUG-350` 已修复）**：>10 边 CrossCAD `fillet` 自动启用 `reference_mode="sequential"` + `on_reference_failure="skip_failed"` 防相切边整批回滚；`geometry_selector(point_mm)` 新增超预算样条边 3 点兜底，复杂相贯边亦可继续用 `edge_filter(near_point_mm=..., expected_count=1, expected_count_mode="closest")`。
  - **本地经验回写分离（v0.108.0 `FEAT-243`）**：日常新踩坑优先追加到 `references/local_lessons.md`（永不被启动同步器覆盖），官方 `references/lessons.md` 随 MCP 版本自动同步更新。

## 8. CrossCAD 外部自由曲面 IR 与镜像重建补充（0.107.0 / Creo 12.4.0.0 实战，已按 0.108.0+ 对齐）

- **跨 CAD 自由曲面“半 IR 半原生”桥接路线**：当 SolidWorks 来源的 `0.8.0-mechdog-draft` 图同时含多段圆弧/样条轨迹 `surface_sweep`、非末端 `trim_surface` 与 `mirror_body` 时，一键 `creo_execute_ir` 必报 6 GAP（补 `profile_version="1.1.0"` 也无法把 2 弧+1 线轨迹变成单直线，`mirror_body` 不在 C1）。正确做法：只用 `creo_execute_ir` 编译纯 `sketch` 节点拿到服务端精确插值的 `b_spline` 参数（job `46a91e097743477fa73c5f24a8ab681d`），再写原生 `creo_execute_plan` 分阶段建模。细节见 [crosscad_interop §5 / §10](crosscad_interop.md)。
- **`trajectory_start` 失败可能先被 `profile_frame` 对齐报错掩盖**：`lessons` 前文说显式起点未达成会报 `SWEEP_TRAJECTORY_START_NOT_ACHIEVED`；0.107.0 实测在**同时给了错误的 `profile_frame`（钉在桥点）和 `trajectory_start="start"`** 时，镜像路径仍从左外端 `[-72.5,0,-34]` 起扫，但先触发的报错是 `Sweep profile_frame alignment failed (reason=requested_frame_not_in_section_plane, det=0.045031) (trajectory_reversed=true...)`（job `c129562def0944a3b280d21568d00579`，`rollback_succeeded=true`）。`0.108.0`（`BUG-350`）起该报错已直出 `trajectory_start` 未钉住起扫端的提示；遇到 `det!=1` 或 `not_in_section_plane` 时仍应核对回执里的 `trajectory_reversed` 是否与假设起点相反，修正时省略 `trajectory_start`，按实际起扫外端的 `normal=[0.04503097,0,0.99898559]` 给正交 `u_axis=[0,1,0]`、`v_axis=[-0.99898559,0,0.04503097]`，`profile` 局部点不变即可一次通过（job `f8f617bdf6044cdd922408ce6d44fbb9`）。
- **按 `mirror_body` 语义做坐标镜像重建的细节**（替代 `mirror_body` 的原生做法（原生 `mirror` 的 `references.kind` 不支持 `"body"`，传了会被 schema 拒绝））：
  - 平行草图局部坐标对 `line`/`b_spline` 直接 `u → -u`；`arc` 建议改用 `three_points`（start/mid/end 分别镜像 `u`），避免镜像后圆弧绕向反转导致弓高反向（实测链端点间隙 `0.0` / `1.42e-14 mm`）。
  - 沿 Z 双向对称的拉伸体镜像时只需翻转 `direction`（如右镜腿侧块 `positive` depth 120 → 左侧 `negative` depth 120）；`surface_trim` 的 `keep_near_point` 同步取负 X（如 `[30,-22,14]` → `[-30,-22,14]`）。
  - 合并左侧框与右侧框用 `boolean_bodies(op="union")`（targets 用已验证 body `id`，tools 用左侧体 `label`），左镜片保持独立 `thicken(new_body=true)` 不 union。全框 label 会保留 targets 侧旧 label（本例最终框 label 仍为 `frame_blank`），后续引用别按“想当然的新 label”写。
  - **查 `mirror` 参数时分类陷阱**：`mirror` 归在 **`solid`** 分类；`0.108.0`（`BUG-349`）起 `creo_capabilities(category="feature", keyword="mirror")` 已支持跨分类自动回退，但旧版仍须用 `category="solid"` 或省略 `category` 只传 `keyword` 检索。
- **`surface_trim` 草图工具限制与预检差异**：`FEAT-241` 已让服务端支持 `tool={"kind":"sketch",...}` 并自动预展开 `<label>_curtain`，`0.108.0`（`BUG-349`）起进一步将该预展开统一接入 `schema.validate_operations`（仅 `<=0.107.0` 离线单独调用时会误报 `ValueError: Unsupported model reference kind: sketch`）；另注意 `target` 仍不支持 `sketch`，只支持已有曲面/quilt。
- **坐标系视角名与实物朝向对应**：本例镜片窗口在 XY 平面、镜腿朝 `-Z` 延伸，Creo `front`（沿 Y 看 XZ）看到的是上框弧线与镜腿俯视投影，**正对镜片的“正视图”反而是 `top`（沿 +Z 看 XY）**。跨 CAD 规格书看图验收时以 `sketch.frame` 的世界轴方向为准，不凭视图名字猜。

## 9. 花纹 L 形门把手建模反馈与闭环改进（2026-12-31 实战，已并入 `sweep.md` 与 `fluted_l_handle` 配方）

- **曲面放样把 `feature_id` 当曲线 ID（问题 1）**：`curve_from_points` 后把 `feature_id`（42）传给 `{kind:'curve',id:42}`，旧版报 `CompleteFeature=-1`、`section_errors.available=false`（`no section solve ran before this failure`），被迫绕路 `feature_geometry` 找 43/45/47。根因是 `ProModelitemInit` 只按传入类型填句柄不校验真实对象，`ProCurveTypeGet` 对非曲线留下 `curve_type=-1`。正确做法：传回执 `curve_id`，或用 `creo_inspect_model(detail='full', section='features', include_geometry_ids=True)` 拿 `curve_geometry_ids`；带 BUG-415 的版本对唯一单曲线特征 ID 自动解引用并回执 `resolved_from_feature_id`，非曲线/多曲线特征直接 `SURFACE_LOFT_INPUT_REJECTED` 并给 `candidate_curve_ids`。（BUG-415 起；证据：Creo 12.4.0.0 job `cb2c7a296c6249e7abdf3d6d096e7f24` 失败回执 `curve_type=-1` 与 `section_sources`）
- **复杂自由曲面 Fail-Closed 状态查询与标准声明（问题 2/3）**：旧版 `creo_capabilities(keyword="conic")` 只命中圆角 `surface_round`，`keyword="style"` 只命中工程图视图线型 `drawing_view_update`，`keyword="trajpar"` 零命中，容易诱导模型硬试不存在的参数。正确做法：先查 `creo_capabilities(keyword="fail_closed")`（FEAT-279）的 `fail_closed_capabilities` 与 `callback_free_alternatives`；草绘 Conic 截面、原生 Style 曲面、VSS `trajpar`（FEAT-271 Task 2.2 关系式 API 硬缺口 GAP）、独立 `curve` 端切向与 Loft G2 边界四类严格 Fail-Closed，按统一声明模板向用户说明「未验证支持 X + keyword 易混项消歧 + 已用免 Callback 替代 Y + 未虚构工具/op/参数名」。
- **多站放样截面上限 32 与花纹混叠/端帽过冲（问题 2/6/7）**：26 站 210° 扭转可成形但实体化前后体积变化异常、29 站 250° 变「串珠」混叠、端帽把 `s` 夹紧到 `S_TOTAL` 造成多截面重合导致体积缩水一半。`surface_loft` 硬上限 **32 截面（含点，收敛点最多 1 个在首尾）**，非 `smooth` 段 >2 不支持。正确做法：按 `p = k·Δφ/(2π) ≤ 0.30` 瓣周期/站配平瓣数 `k`、扭转角 `Φ` 与站位数（优先减瓣/减扭，再考虑分段接力放样并留过渡）；端帽用切向直线外推 `C_end + n_end·(s-S_TOTAL)` 绝不 `clamp`；提交后逐条处理 `craft_precheck.warnings`（FEAT-277）并核对实测体积（与截面积沿中心线积分估算比对，偏差 >20% 视为异常）和 `quilt_merge` 回执的 `closed`/`open_boundary_edges` 后再实体化。
- **主脊线 G0 连续性误判（问题 5）**：固定 5° 切向跳变阈值既会把 180 区间采样的光滑圆弧（弦切角 ~2°）误判为 G0，又会漏掉 <5° 的小折角，而拟合曲线回执的 `tangent_continuous` 指输入端点一阶连续，不代表曲线内部无 G0 拐点。正确做法：用 `curve_from_points(..., include_continuity=True)` 的 `continuity_report`（FEAT-278）：180/360/720/1440 四档最大弦切跳变比「粗/细」光滑曲线 ≈2、G0 折角 ≈1，`g0_degenerated` 按比值中位数 <1.5 且最细跳变 >1° 判定，同时参考 `min_curvature_radius_mm` 与 `peak_curvature_per_mm`。
- **预览图被辅助曲线遮挡（问题 4）**：截面辅助曲线用 `curve_from_points`（`ProImportfeatCreate`，特征为 `PRO_FEAT_IMPORT` 而非 `PRO_FEAT_CURVE`），预览隐藏只认 `PRO_FEAT_CURVE` 导致 `hidden_curve_feature_count=0`、每张预览图满是曲线网格。正确做法：含 BUG-416 的版本自动临时隐藏并恢复「无 `PRO_SURFACE` 且有 `PRO_CURVE` 的纯曲线导入特征」，检查 `preview.datum_display.hidden_curve_import_feature_count` 与 `restore_status`；旧版看图时结合 `body_counts`/bbox 判定实体轮廓，别凭细青线误判毛刺。
- **自定义视角矩阵正交报错（问题 8）**：`jpeg_options.view_matrix` 用叉积 Gram-Schmidt 拼基后报 `must be orthonormal` 多次，常见原因是把 `[u,v,w]` 按列排成矩阵（行不再单位正交）或手写四舍五入坐标破坏了正交性。按行向量约定 `v' = v·M`、行 0/1/2 = 相机右/上/观察方向逐行写单位正交向量，提交前本地算 `M·Mᵀ` 与 `det=+1`（schema 报错信息已附排错说明）。
