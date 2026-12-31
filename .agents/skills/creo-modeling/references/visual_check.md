# 建模后视觉与几何自检清单

面向上游 AI 调用端：画完自己看图纠偏，按「先软件契约 → 再几何锚点 → 再看多视角图（或无图数值闭环） → 最后查局部」闭环，不靠猜。基线 0.103.0（含 `FEAT-226` `creo_export_model(response_detail="summary")` 精简预览回执与 `creo_inspect_model(include_summary=false)`、`FEAT-224` `body_counts.connected_lumps` 孤立块检测、`BUG-340` `dry_run` 只读失败无误报保护；此前 0.102.0 含 `BUG-338`/`FEAT-221`，0.101.0 含 `BUG-336`，0.100.0 含无图环境 `component_bounds` 替代路径，0.91.0 含 `FEAT-182`/`FEAT-187`/`FEAT-189`/`BUG-316`）。参数以工具 schema 与 `creo_get_recipe` 为准。

## 0. 一轮自检的固定顺序

1. **契约**：job `status="succeeded"`，正式交付要求 `saved_file_reloaded_and_verified=true`（仅在 `verify_mode="memory"` 的中间草稿迭代时可暂时为 false）；留意 `zero_material_delta_count`、`warnings`、`degraded`。
2. **数值锚点**：拿 `response_detail="summary"` 顶层直出的 `volume_mm3`、`bounding_box_mm`、`center_of_gravity_mm`、`counts` 对照事先按解析式算好的锚点表（实测 vs 估算分开记）。
3. **多视角看图（或无图替代路径）**：用 `creo_export_model(format="jpeg", response_detail="summary")` 导出正交 + 等轴测视图，实际打开/读取 `preview.path`（`creo_export_model` 精简回执顶层 `preview.path`；若是 `creo_get_job(detail="summary")` 轮询回执则在 `result.preview.path`）图像检查形状、朝向、缺件、多料。**若调用端环境无法看图（纯文本 Agent）**：
   - 装配体：调用 `creo_inspect_model(detail="full", section="component_bounds")` 取得每个组件旋转后的紧 AABB（与 STL 紧包络等价），配合规格书判别点（用 R 不对称实例验算 `p_parent = p_local * M + T`）+ 整机标量极值断言 + `creo_check_interference` 完成等价闭环；
   - 复杂单零件（如多孔/槽/阵列凸台）：用 `creo_inspect_model`（体积/包络/质心/计数/`outline_vs_tessellation`）+ `probe_points` **探点组合矩阵**（≤64 点/次，经 `creo_execute_plan(operations=[{"op":"probe_points",...}])` 只读调用不升 revision：批量验证孔心/槽底=空、站间壁/凸台脊背=实、射线区间世界坐标命中设计范围）完成闭环，并仍导出多视角 JPEG 留档。
4. **局部核对**：按需查孔/圆柱面、特征范围、探点空腔、装配干涉（见下文）。
5. **不符就自愈**：同一假设最多试 1 次；失败 2 次必须换策略（读诊断 → `dry_run` → 查配方/references），不要微调参数重交第 3 次。

## 1. 多视角 JPEG 导出（只读，不改 revision）

```json
{
  "model_id": "<model_id>",
  "format": "jpeg",
  "response_detail": "summary",
  "jpeg_options": {
    "view": "isometric",
    "fit": "tight",
    "width_px": 800,
    "height_px": 600
  }
}
```

- `jpeg_options.view` 可取 `isometric`（别名 `iso`）、`front`、`back`、`top`、`bottom`、`left`、`right`（`right` 为沿 -X 看 YZ 面）。
- 自定义视角用 `view_matrix`（3×3 右手正交旋转矩阵，行主序，`v_screen = v_model * M`）；非正交矩阵会被拒。
- `fit="tight"`（或 `"bbox"`）按 8 角点投影贴边取景，宽/竖屏自动过采样居中裁切；`fit_scope="solids"`（默认）下**零件和装配都按激活非构造实体 tessellation 紧包络**计算（装配为各组件实体并集，回执 `viewport_model_bbox_basis="solid_tessellation"`、`viewport_bbox_excludes_hidden_curves=true`），不再把远端草图/内部曲线或 `ProSolidOutlineGet` 的虚大装配轮廓混进取景框（`0.128.10` 及更早版本装配曾因此把 ~25 mm 实体框成 ~135 mm，模型在图上只占 ~13% 宽）。无实体曲面的纯曲面件回退到排除基准与曲线的轮廓（`solid_outline_excluding_datums_curves`）；只有 `fit_scope="all_geometry"` 才取全几何窗口轮廓。可选 `zoom`（0.1–20）与 `target_mm`（模型坐标 mm，居中目标点）。
- `width_px` / `height_px` 各为 200–2400。建议至少导出 `isometric` + `front` + `right` + `top` 四张（大长宽比零件可把长边定向到横屏）。
- **预览块的准确读取路径（BUG-411 起统一）**：
  - `creo_export_model(format="jpeg", response_detail="summary")`（或 `"compact"`）：若作业在 `wait_seconds` 内联完成（`status="succeeded"`），直接读回执**顶层 `preview`**（如 `preview.path`；同时提供扁平别名 `preview_path`、`preview_status`），以及 `preview.effective_zoom`、`preview.requested_fit`、`preview.requested_zoom`、`preview.fit_scope`、`preview.aspect_crop_applied`、`preview.viewport_model_bbox_mm`、`preview.viewport_model_bbox_basis`、`preview.datum_display`。若返回 `status="running"`（带 `poll_hint`），**不要当成失败或没有图**，调 `creo_get_job(job_id, detail="summary")` 轮询到终态后读 **`result.preview`**（不是顶层 `preview`）。
  - `creo_get_job(detail="compact")` 同样只输出一份合并完整的 `result.preview`；与 `result.preview` 同路径的 `operations[0].preview` 不再重复出现（`operations[0].preview_code` 仍保留）。精简 `preview` 去掉了 `datum_display.options` 逐项配置表和 `file_check` 以控制体积，但完整保留 `hide_status`/`restore_status`/`hidden_curve_feature_count`/`hidden_curve_geomitem_count`；需要原始逐项回执可传 `detail="full"`。
  - 字段判读：
    - `status="written"` 才看 `path` 对应图像；
    - `status="skipped_no_geometry"` 表示没有可渲染几何（建模实际失败或为空件）；
    - `status="failed"` 时看 `failed_step` / `failed_code`，不要继续把它当“图没生成”忽略；
    - 只读预览会自动隐藏基准/草图曲线并恢复，核对 `datum_display.hide_status="hidden"` 与 `restore_status="restored"`；`hidden_curve_feature_count` 是本次临时隐藏的曲线特征数（正常非零计数，不是未恢复告警）；用 `view_matrix` 时核对 `view_matrix_matches=true`。
  - **旧版兼容注意**：在 ≤0.128.10 旧构建上，`normalize_preview` 曾把 `effective_zoom`/`viewport_model_bbox_mm` 从顶层 `result.preview` 过滤掉（只剩 `operations[0].preview` 里有），且装配 `tight` 取景框虚大时可用显式 `zoom` 临时补偿并看图确认。
- **只读预览隐藏基准与坐标系（`FEAT-187`）**：Creo 10 中旧选项 `DISPLAY_COORDINATE_SYS` 不控制默认坐标系三角架显示；原生预览已补齐 Creo 10 实际配置项（`DISPLAY_COORD_SYS`、`DISPLAY_COORD_SYS_TAGS`、`DISPLAY_PLANES`、`DISPLAY_AXES`、`DISPLAY_POINTS`、`SPIN_CENTER_DISPLAY` 等），核对 `datum_display.hide_status="hidden"` 与 `restore_status="restored"`，并实际看图确认无遮挡。
- **Y-up 模型视角映射提醒**：Creo 默认世界系按 Z-up 解读 `front`/`top`/`left`/`right` 预设视角；当规格书为 **Y-up**（如四旋翼机身/斯图尔特平台顶面在 `+Y`、水平面在 XZ）时，预设 `top` 拍到的是侧视（看 XY 面），预设 `front` 拍到的是仰/俯视。需要严格 Y-up 视图时，直接传自定义 `jpeg_options.view_matrix`（3×3 行主序右手正交矩阵，`v_screen = v_model * M`：**第 0 列 = 屏幕右、第 1 列 = 屏幕上、第 2 列 = 朝向镜头**）：
  | 期望 Y-up 视图 | 推荐 `view_matrix` | 说明 |
  |---|---|---|
  | 俯视（看 XZ 平面，`+Y` 朝镜头） | `[[1,0,0],[0,0,1],[0,-1,0]]` | 屏幕右 `+X`、上 `-Z` |
  | 前视（看 XY 平面，`+Z` 朝镜头） | `[[1,0,0],[0,1,0],[0,0,1]]` | 屏幕右 `+X`、上 `+Y` |
  | 右视（看 YZ 平面，`+X` 朝镜头） | `[[0,0,1],[0,1,0],[-1,0,0]]` | 屏幕右 `-Z`、上 `+Y` |
  > 传 `view_matrix` 时 `creo_export_model` 会省略默认 `"view":"isometric"` 回显，并以 `preview.requested_view="custom_matrix"` + `view_matrix_matches=true` 确认生效。
- **严格串行**：单通道架构下一次只发一个 MCP 工具调用（包括多张只读 `creo_export_model`）；并行调用会被 `toolkit_busy` 拒绝。

## 2. 每个视角看什么

| 视角 | 重点检查 |
|---|---|
| `isometric` | 整体比例、台阶/凸台/孔是否出现、是否有明显缺料/多料、对称性、方向是否反了 |
| `front`（-Y→+Y 或 +Y 视图按实现） | X/Z 尺寸与台阶高度、键槽/槽口是否在预期侧、孔是否贯穿 |
| `right`（沿 -X 看 YZ） | 截面轮廓、圆柱/法兰外径、抽壳壁厚是否均匀、开口方向 |
| `top` | 平面轮廓、孔阵列分布与数量、圆角矩形角部、薄壁开口面 |
| `bottom` / `back` / `left` | 验证底部凸台、盲孔深度、背面是否误加/漏切 |

- 草图平面映射固定：`XY` → `(u,v)=(X,Y)`、法向 +Z；`XZ` → `(X,Z)`、法向 **-Y**；`YZ` → `(Y,Z)`、法向 +X。图上的位置与预期不符时，先查草图平面与 `offset` 语义：
  - 主平面 `offset` 是**全局坐标**（XY→Z、YZ→X、XZ→Y），不是沿法向的位移；
  - 解析平面 `{"origin":[x,y,z],"normal":[...],"u_axis":[...]}` 的法向偏距是 `dot(origin, normal)`；非零 `origin` 若法向偏距为 0 会复用主平面并发出 `plane_reuse_warning`。
- `extrude(direction="symmetric")` 的 `depth` 是总跨度（每侧 depth/2）；`XZ` 平面 `direction="positive"` 朝 **-Y**。
- 草图旋转/镜像错了常表现为“零件合法但左右反了”：核对 `feature_extent_mm`（逐 op）或 `bounding_box_mm` 的 min/max 与锚点表。

## 3. 数值与几何自检

| 检查目标 | 调用与读取 |
|---|---|
| 体积/面积/质心/包络 | `creo_execute_plan(response_detail="summary")` 顶层 `volume_mm3`、`center_of_gravity_mm`、`bounding_box_mm`、`saved_file_reloaded_and_verified`；或 `creo_get_job(job_id, detail="summary")` |
| 持久化快照巡检 | `creo_inspect_model(model_id, detail="compact")` → `inspection.bounding_box_mm`、`volume_mm3`、`total_surface_area_mm2`、`counts`、`merged_counts`、`outline_vs_tessellation` |
| 逐特征范围 | `creo_inspect_model(detail="full", section="features", label="<label>", include_extent=true)` → `extent_mm`（按当前合并后的 owned surfaces；单步刚建完的局部包络看作业回执 `feature_extent_mm`） |
| 孔位 / 圆柱面 | `creo_inspect_model(detail="full", section="surfaces", surface_filter={"type":"cylinder","radius_mm":R,"axis":[0,0,1],"axis_tolerance_deg":0.5})`；读 `axis_start_mm`/`axis_end_mm`/`axis_midpoint_mm`/`axis_span_mm`，不要用 `origin` 当孔心 |
| 近距离找边/面 | `creo_inspect_model(detail="full", section="edges"|"surfaces", near=[x,y,z], max_distance_mm=...)` |
| 查大边集（压缩载荷） | `creo_inspect_model(detail="full", section="edges", limit=200, fields=["id","type_name","length_mm","midpoint_mm"], include_summary=false)`（`FEAT-187`/`FEAT-189`/`FEAT-226` 字段投影、省略重复 ~8 KiB 摘要，且翻页 cursor 不再绑定 `fields`） |
| 质量/密度/惯量 | `creo_get_mass_properties(model_id, density_g_cm3=7.85)` → `volume_mm3`、`surface_area_mm2`、`mass_g`、`density_source`、`center_of_mass_mm`、`center_of_volume_mm`、`inertia.about_cg`/`principal_moments`；未指定密度且无材料时 `mass_g=null` 并给出 `mass_unavailable_reason`，不要假定质量 |
| 曲面质量 / 在线 G2 / 凹半径 / 拔模角 | `creo_inspect_surface_quality(model_id, edges=[...], faces=[{"kind":"surface","id":N},...], wall_thickness_mm=2.5, pull_direction=[0,0,1])`（只读不升 `revision`，`v0.135.0` `FEAT-271` Task 1.1A/1.1B，Creo 12.4 实机通过、Creo 10 未测）→ 接缝 `seam.sampled_g1` / `seam.sampled_g2`（`max_abs_curvature_diff_per_mm`、`worst_station.point_mm`）、逐面 `smoothness.faces[]` 的 `gaussian_k_per_mm2` / `mean_h_per_mm`、`local_min_concave_radius_mm` / `local_thicken_risk_level`（仅局部加厚风险筛查，不保证全局无自交）与 `draft`（正角=正常出模、负角=倒扣，开 Quilt 法向按内核参数化） |
| 实体内部/空腔/壁厚 | `creo_probe_points`（或 compact 下 `creo_execute_plan(operations=[{"op":"probe_points","points":[[x,y,z],...],"direction":[0,0,1]}])`，≤64 点/次，只读不升 revision；**0.102.0 `FEAT-221`/`BUG-338` 起同时支持零件与装配体并在 compact 回执直接保留 `probe_points`**；≤0.101.0 仅支持 part 且需 `creo_get_job(detail="full", section="operations_result[0]")` 读取）→ `results[].inside_solid`（三非轴向射线投票）、`on_boundary`、装配模式额外返回 `hit_components`、`material_intervals_mm`（**沿单位射线相对探点 `point_mm` 的有符号偏移 `t`，非全局坐标**）、`interval_origin_mm` 与 **`material_intervals_world_mm`**（`start_mm`/`end_mm`/`length_mm`） |
| 装配干涉 | `creo_check_interference(model_id)`（**默认 `compact` 模式未暴露独立工具，改走 `creo_execute_plan(model_id=..., expected_revision=..., operations=[{"op": "check_interference"}])`**） → `method`、`exact_check_available`、`has_interference`、`interference_count`、`total_interference_volume_mm3`、`interferences[].part_1/part_2`（`label`/`source_model_id`/`source_revision`/`label_state`） |
| 装配组件包围盒/位姿 | `creo_inspect_model(detail="full", section="component_bounds", limit=..., cursor=...)`；或 `creo_list_components(model_id, fields=["label","model_name","source_model_name","source_model_id","transform"], limit=..., cursor=...)`，翻页到 `complete=true`（`source_model_name` 为源零件 `model_name`，`model_name` 为 `C_*` 物理副本名） |
| 尺寸修改与再生（低频） | `creo_lookup_constants(prefix=...)` 查常量；`creo_create_feature_tree` 属高级低层入口，普通建模优先 `creo_execute_plan` |

- 对账顺序：先 `Σ material_delta_mm3`（含 `material_removed_mm3`）与目标体积差，再与 `creo_get_mass_properties.volume_mm3` 闭合；对不上先查哪一步的 ΔV=0（切在空区/被前序特征吞掉）或方向反了，不要先写外部积分器。
- 抽壳/薄壁件用探点验证空腔与壁厚，单看体积可能被“外扩+内缩抵消”骗过。
- 阵列/镜像件核对特征数与实例数：`axis_pattern` 看 `instance_count`、`angles_deg`、`leader_has_cut`、`unexpected_volume_sign`；`mirror` 展开看 `mirror_expanded=true` 与顶层 `mirror_expanded_count`（展开的是几何等价特征，树里没有独立镜向特征）。

## 4. 常见失败 → 快速自愈路径

### 4.1 静态预检拒绝（没调用 Creo，直接改输入）

- 返回 `error_code="PYTHON_PREFLIGHT_REJECTED"` / `IR_PREFLIGHT_REJECTED` 且 `native_called=false`：读 `errors[].code`、`field`、`suggested_fix`（如 `SKETCH_SELF_INTERSECTION`、开放断口、`REFERENCE_DEFINED_LATER`、`PARAM_OUT_OF_RANGE`）。
- 不要原样重提同一计划；按 `suggested_fix` 改几何/字段/顺序后一次提交。
- 重复顶点、零长度线段是拒收而不是静默过滤：直接删点/改坐标。
- `b_spline` 草图保持 `dimensioning="auto"`（或 `coordinates`），**不要传 `"autodim"`**；闭合 B 样条切除失败/零去料时，可设 `b_spline_cut_approximation_segments`（如 24–64）或实体上的 `approximation_segments`。

### 4.2 草图与特征位置

- 切不到材料：检查草图 `offset` 语义与 `direction`；在面上画草图往里切用 `extrude(mode="cut", into_material=true)`（不能与 `symmetric`/`both_sides` 同用）。
- 贯穿切：`depth_type="through_all"` **只允许 `mode="cut"`**；双侧 `direction="symmetric"`（或 `both_sides=true`，depth 为总跨度）。
- 只保留轮廓内部/裁外形：`keep="inside"` 等价 `cut_side="outside"`（只用于实体 cut，不能配 `thin`）。
- 回转体异常：回转轴上必须是一条完整直线边（不可拆共线段）；台阶轴优先单个闭合 `polyline` 轮廓一次 `revolve`。
- 解析斜面/三点基准面：草图有漂移时看回执 `geometry_deviation.max_deviation_mm` 与 `origin/normal/u_axis/v_axis` 回读，而不是只看图片。

### 4.3 圆角 / 倒角失败

- 先 `dry_run=true`：读 `precheck`（`non_tangent_edge_count`、`tangent_edge_count`、`estimated_material_delta_mm3`、`half_thickness_warning`）与 `edge_filter_matches[].matched_count`、`degenerate_full_round`、`radius_feasibility_warnings`。
- `degenerate_full_round`（`edge_distance_mm ≈ 2×R` 或 `half_thickness_warning`）：按相邻面拆成两次独立 `round`，绝不要硬交整组。
- `radius_too_large`：诊断带 `failed_reference_index` 与 `max_feasible_size_mm`，按上限降半径或拆边。
- 圆角后体积反而增加：选中了相切边（G1 不是棱边）——`edge_filter` 加 `exclude_tangent_edges: true` 或 `min_dihedral_deg: 5`。
- 多组边互相干扰：`reference_mode="sequential"` + `on_reference_failure="skip_failed"`（必须看 `degraded` 与 `per_edge[]`）。
- 整圆被拆成两段弧：`edge_filter` 用 `merge_same_circle: true`（或 `geometry_selector.full_circle: true`）；被打断的圆边用 `circle_policy: "all_arcs"` / `"largest_arc"`。
- `semantic_ref`（edge）默认 `bbox_mode="contains"`：`bbox_mm` 必须包住整条边两端点，只框中点附近会 `UNRESOLVED`。
- 倒角 `d1_d2`：必须给 `reference_surface`；`sequential` 下可每组自带 `reference_surface`；同一平面被空腔切成多块时按边相邻面消歧（FEAT-180）。

### 4.4 阵列 / 镜像

- `axis_pattern` leader 不能用 `sketch`、`datum_*` 或 `round`/`chamfer`（返回 `AXIS_PATTERN_UNSUPPORTED_LEADER`）；用实体切除/拉伸/孔。
- 实例相互重叠时用 `regen_method="general"`；`"identical"` 在重叠时产生非流形壳并虚增体积。
- `linear_pattern` leader 不能是草图/基准特征；2D 网格必须把 `direction2`/`spacing2`/`count2` 成组给全；`direction` 必须是单位向量。
- `body_pattern`（0.100.0 / `BUG-334` 已修复多实例 `flex_move` 累加翻倍导致 `BP_DISC_B3 unregenerated` 的问题）；若对极复杂多特征体 `flex_move` 仍失败，改用特征级 `axis_pattern` 或 `linear_pattern`。

### 4.5 钣金

- 先 `creo_new_sheetmetal(template="native_planar")` 并等终态，再提交 `sheetmetal_planar_wall`/`sheetmetal_flange`；不要试图用 `creo_execute_plan` 把实体转钣金。
- 顺序：先法兰、后圆角；法兰必须附着在**自由外边界**，用 `edge_geometry` 两端点匹配，避免内部共享边。
- `auto_relief` 默认 true；若相邻材料被裁会自动以 `rip/both` 重建，硬门禁用 `reject_adjacent_material_loss=true`；附着边端部靠已有折弯时显式给 `miter_cuts`。
- `sheetmetal_bend` 折弯线草图必须在上一已保存 job；若折弯线落在当前自由边，直接传 `height` 走同参数法兰路线；先 `dry_run=true` 看 `bend_effect`。

### 4.6 装配

- 给非零位姿必须 `placement="fixed"` 或 `"packaged"`；`placement="default"` 会拒绝非零平移/非单位旋转。
- `rotation_matrix` 必须正交且 det+1（1e-7）；四舍五入位姿表用 `rotation_input="orthonormalize"`（残差 ≤ 1e-3）并看 `orthonormalized` 回执。
- 装配组件是独立物理快照：源零件改版后需 `creo_regenerate(reload_components=true)` 或删件重装。
- `creo_check_interference` 降级为 `aabb_proxy_only` 时 `has_interference=null`，只能说明 AABB 重叠，不能宣称精确干涉结果。
- 列表/包围盒超预算会分页：跟踪 `next_cursor` 到 `complete=true`，不要只读首页。

### 4.7 作业与协议

- 通道忙 `isError=true` + `status="busy"`：不排队、不自动重试；按 `blocking_job_id`/`retry_after_seconds` 处理。已接受任务只轮询 `creo_get_job`。
- 长作业先 `creo_get_job(detail="poll", wait_seconds=60)`；看逐 op 用 `detail="compact"` + `sections=[...]`；compact 出现 `detail_truncated=true` 时看 `truncated_tiers` 并 `drill_down` 或 `detail="full"` 分页，不要把截断回执当完整证据。
- `creo_capabilities(detail="full", section=..., limit=..., cursor=...)` 的 `cursor` 除 `next_cursor` 外还接受 `"offset:limit"` 简写（如 `"10:50"`，limit 1–200，非法格式会明确报错）；`compact` 只返回单页摘要，不接受 `section`/`cursor`。
- 同名重建用 `replace_if_exists=true`；会话残留可用 `creo_erase_session_models`（compact 已暴露）。

## 5. 预览辅助曲线遮挡与自定义视角矩阵（BUG-416 / FEAT-279 补充）

- **细青曲线满屏但 `datum_display` 显示已隐藏基准面/轴**：`curve_from_points` 创建的是导入型曲线特征（`PRO_FEAT_IMPORT`），旧版预览守卫只隐藏 `PRO_FEAT_CURVE` 独立草图曲线，因此 `hidden_curve_feature_count` 可能不含它们。**含 BUG-416 起**：纯曲线导入特征（0 `PRO_SURFACE`、≥1 `PRO_CURVE`）会在光栅化期间临时隐藏并在截图后恢复；查 `preview.datum_display.hidden_curve_import_feature_count`、`hidden_curve_feature_count` 与 `restore_status`。若 `hidden_curve_import_feature_count=0` 且画面仍有细线，先用 `creo_inspect_model(detail='full', section='features')` 核对特征类型——带 `PRO_SURFACE` 面的导入实体/曲面特征绝不能被隐藏。
- **`jpeg_options.view_matrix` 报 `must be orthonormal` / `must be right-handed`**：校验是 `M·Mᵀ = I`（1e-4）与 `det = +1`（行向量约定 `v' = v·M`）。行 0 = 右、行 1 = 上、行 2 = 视线方向；用叉积做正交化得到的基向量 `u, v, w` 要逐行作为 `[u, v, w]` 写入，不要把它们当列向量堆成 3×3。提交前自检 `max_{i,j} |(M·Mᵀ)_{ij} - δ_{ij}| ≤ 1e-4`。
