# MCP_CREO_MechDog 功能能力地图（Capability Matrix）

本文档按**实际建模与工程功能域**汇总当前服务的能力状态、公开 MCP 黑盒回归覆盖（[tools/blackbox/](../tools/blackbox) 共 **56 个自动场景**，`v0.121.0` 在 Creo 10.0.0.0 **56/56** 通过，`run_id=e21456`，耗时 `320.578s`）、已知适用边界，以及关联的开放待办（[统一台账](BACKLOG.md)）。

> **验收原则（DEV-140）**：以“自动化单测 + 公开 MCP 黑盒 / Creo 10 实机 + AI Agent 真实建新模型视觉与几何合理”为准；不再要求 WorkBuddy 人工黑盒或 Creo 9/12.4 跨版本对照，其他环境收到具体问题再新开缺陷。

## 总览表

| 功能域 | 公开能力摘要 | 黑盒场景数 | 当前开放待办 |
| --- | --- | ---: | --- |
| [1. 草图与约束](#1-草图与约束) | 直线、矩形、圆、圆角矩形、槽、`arc_slot` 弧形槽、`polygon` 多边形、圆弧、椭圆、`b_spline` 样条（含多实体共享顶点自动合并与收敛恢复）、构造线、自动焊接闭环、解析线+圆弧 2D 布尔外环合并（`contour_union`）、倾斜解析平面、子区域拉伸 | 9 | [0 项](BACKLOG.md#草图与约束) |
| [2. 基础实体与特征编辑](#2-基础实体与特征编辑) | 拉伸（盲深/`to_next`/`to_surface`/`start_offset`/拔模/薄壁/双侧）、旋转、标准/螺纹孔、螺旋扫描、`feature_state` 删改与参数改写 | 8 | [1 项](BACKLOG.md#基础实体与特征编辑) |
| [3. 圆角与倒角](#3-圆角与倒角) | 恒定半径圆角、圆锥曲线圆角（`conic_rho∈[0.05,0.95]`）、变半径圆角（`variable_radii` + `transitions`）、全圆圆角、G2 曲率连续圆角、`d1_d2` per-set 参考面/共面消歧、`distance_angle` `auto_planar_neighbor`/逐边参考面、环形台阶宽度与凹边符号预检、`deduplicate_same_circle=false` 直通与 `PRO_CURVCOLL_TAN_INSTR` 切向链传播、`export_ir_source` 真实 `propagate_tangent` 导出与同特征同半径合批（`BUG-365`）、零匹配跳过与失败诊断 | 8 | [0 项](BACKLOG.md#圆角与倒角) |
| [4. 阵列、镜像与多实体](#4-阵列镜像与多实体) | 轴阵列（含基准轴自动重排与 `full_circle`/`total_angle_deg`）、2D 线性阵列、曲线阵列拉伸、特征镜像（含同计划/跨计划 `revolve`/`sweep`/`axis_pattern`/`linear_pattern` 镜像与 `associative=true` 关系式关联镜像）、多实体新建/`body_labels` 作用域/布尔运算/抽壳 | 5 | [1 项](BACKLOG.md#阵列镜像与多实体) |
| [5. 曲面、放样与种子库](#5-曲面放样与种子库) | 12 枚免回调混合种子放样（含旋转截面+追加实体特征，以及 `loft_append`+`import_geometry(mode="add"|"cut"|"new_body")` 向已有零件免回调追加 2–8 截面平滑放样）、空间 3D 曲线、边界混合（含 Creo 10 `resident_panel` 常驻回调实机闭环、`tangent` `stretch∈(0,5]` 与导线边界）/填充/修剪/合并/实体化 | 2 | [0 项](BACKLOG.md#曲面放样与种子库) |
| [6. 钣金](#6-钣金) | 新建钣金、原生平面首壁、附着折边法兰（`bend_outside` / `corner_relief` / `miter_cuts`，`creo_capabilities` 展开 `nested_fields`）、180° 闭合卷边实体等效配方（`sheetmetal_closed_hem`）、折弯/切口/展平与折回 | 2 | [0 项](BACKLOG.md#钣金) |
| [7. 装配与干涉](#7-装配与干涉) | 装配创建、`default`/`packaged` 位姿约束（含 `transform_13` 13 元组、正交化与手性诊断）、同源零件冻结快照复用（`reuse_snapshot`）与去重重载零漂移校验、嵌套子装配递归 `native_bundle` 打包与同步/异步摘要透出（`BUG-359`/`FEAT-251`/`BUG-368`）、嵌套子装配干涉叶级标识（`BUG-368`）、SO(3) 组件阵列、删件与替换、分色、实例包围盒、干涉检查与分页 | 4 | [0 项](BACKLOG.md#装配与干涉) |
| [8. 工程图、检测与视觉预览](#8-工程图检测与视觉预览) | 质量属性/what-if 密度/惯量张量、点/射线探测、空间弧长/距离查询、`surface_type_summary`、`edges` 统一 `type_name`/`midpoint_mm` 与 `fields` 投影、JPEG 正交与自定义视图矩阵导出（含 Creo 10 隐藏坐标系）、`list_jobs`/`list_models` 增量索引、工程图视图/剖视图/局部放大图/装配自动 BOM 与标注 | 9 | [0 项](BACKLOG.md#工程图检测与视觉预览) |
| [9. MCP 协议、IR 与工程治理](#9-mcp-协议ir-与工程治理) | compact/full 工具面、能力按需检索（`cursor` 兼容 `offset:limit`、草图图元精确紧凑回执 `FEAT-248`、`sheetmetal_flange` 嵌套 `nested_fields` 展开 `FEAT-258`）、15 篇零件/曲面/钣金/跨软件配方（含 `sheetmetal_closed_hem`）、视觉自检与建模参考 Skill（`0.121.0`）、静态预检、受控长任务取消与通道恢复状态机（`creo_cancel_job(auto_recover=...)`）、`creo_execute_ir`（统一 crosscad 路由、`dry_run=true`、`compact`/`summary`/`poll` 离线拒收压缩与 `*.ir_skeleton.json` 骨架识别 `BUG-371`、内联解包 `creo-analysis/1` 单文件分析信封阶段 3B/4B/4C、`apply_graph_parameter_edit` / `verify_pattern_edit_topology` 4 类参数联动扩展与 `plan-assembly`、多环/交叠 `region_anchors`、纯曲面 `quilts[]` 基准直出、异步回执自带 `inertia`、`source_cad`/`extrude_direction_basis` 区分 `BUG-363`、实体/曲面 `revolve` 中心线注入 `BUG-362`、双侧 `through_all_both`/`depth2`/`both_sides` `BUG-364`、居中圆环 `sweep` 省略 `profile_frame` `BUG-366`、外偏移翻转帧保留与顶层 `warnings` 提升 `BUG-367`、`response_detail="summary"|"poll"` 与可选 `infer_missing_datum_frames` `FEAT-254`、装配 IR 单条指引 `FEAT-250`）、`BUG-369` 挖掘机履带底盘 5/5 零件 `geometry_verified` + 79/79 实例总装重开验收、逆向导出 `1.3.0`、C1 节点编译（**32/36**，含 `helix.reverse` 与自定义截面螺旋扫掠 `FEAT-255`）、`compact` 更新检查提示修复（`BUG-372`）、跨仓双端契约/R9/R12 离线门禁、`ResultProjector`、飞行记录器、静态 C++ 分派表与四道发版硬门禁 | 10 | [1 项](BACKLOG.md#mcp-协议ir-与工程治理) |

---

## 1. 草图与约束

- **核心能力与代表工具**：`creo_create_sketch` 或在 `creo_execute_plan` 内嵌 `sketch`；支持 `line`、`rectangle`、`circle`、`rounded_rectangle`、`slot`、`arc`（端点/角度/大圆弧 `sweep_deg`）、`ellipse`、`b_spline`（`through_points` + 起止切矢，或 `periodic=true` 周期闭合控制点+区间断点精确转夹持）、`construction` 构造线；默认 `endpoint_policy="weld"` 自动焊接 `<=1e-3 mm` 缝隙（含 3 位小数圆弧），支持参考无关解析倾斜平面与多轮廓 `contour_union` / `region` 子区域选择。
- **已知边界**：极端复杂度多实体样条偶发需要显式控点或拆草图；语法详见[参考语法](REFERENCE_SYNTAX.md)。
- **黑盒回归（`s06`、`s07`、`s09`、`s31`–`s36`）**：
  - `s06_arc_3decimal_seam_autoweld`：三位小数圆弧端点默认自动焊闭环
  - `s07_bspline_through_points_tangents`：闭合 `b_spline` 起止切矢放样成体
  - `s09_analytic_tilted_plane_sketch`：解析倾斜平面无参照草图与对称贯穿切
  - `s31_sketch_rounded_rect_slot_and_construction`：圆角矩形、槽口、构造线与精度容差
  - `s32_sketch_arc_sweep_deg_major_and_endpoint_form`：大角度圆弧与共圆弧不重叠校验
  - `s33_sketch_ellipse_and_spline_coordinates`：椭圆闭式面积与插值样条
  - `s34_sketch_endpoint_weld_and_line_arc_snap`：线弧微缝焊接与端点吸附
  - `s35_extrude_region_closed_chain_and_interior_point`：多区域草图子域内点选择拉伸
  - `s36_sketch_contour_union_touching_polygons`：相触矩形轮廓自动外环合并
- **当前开放项**：当前无开放待办（`FEAT-114` 已于 `0.110.0` 交付）。

## 2. 基础实体与特征编辑

- **核心能力与代表工具**：`creo_extrude`（盲深、`through_all`、`to_next`、`to_surface`、双侧 `depth2`、拔模 `draft_angle`、薄壁 `thin_side`、`cut_side`、`into_material`、`mirror_plane`）、`creo_revolve`、`creo_hole`、`helical_sweep`、`creo_feature_state`（同计划含依赖删除/抑制/恢复）、`creo_set_dimensions` / `creo_set_sketch_dimensions`。
- **已知边界**：`helical_sweep` 采用空间螺旋线 + 原生扫描（精度稳定）；独立修饰螺纹特征尚未接入；多实体拉伸需配合 `new_body` / `body_labels`（见第 4 域）。
- **黑盒回归（`s05`、`s08`、`s10`、`s11`、`s13`、`s21`、`s30`、`s38`、`s39`、`s42`）**：
  - `s05_plate_hole_summary_and_compact_dedup`、`s08_cut_side_outside_and_into_material`、`s10_hole_feature_face_and_point_on_face`、`s11_revolve_and_shell`、`s13_verify_mode_memory_and_replace_if_exists`、`s21_helical_sweep_constant_axis_thread`、`s30_creo_execute_ir_with_semantic_ref_live`、`s38_extrude_depth2_and_to_next`、`s39_extrude_draft_and_thin_side`、`s42_feature_state_same_plan_and_dependency_delete`。
- **当前开放项**：[BACKLOG#基础实体与特征编辑](BACKLOG.md#基础实体与特征编辑)（`FEAT-123`；`FEAT-181` 已于 `0.112.0` 经 SDK 实证评估结项）。

## 3. 圆角与倒角

- **核心能力与代表工具**：`creo_round`、`creo_chamfer` 与计划内 `round`/`chamfer`；支持 `geometry_selector`（端点/近点自动 closest）、`edge_filter`（`on_face` 解析平面、`merge_same_circle`、`full_circle`）、`full_round` 边对、`curvature_continuous` G2 圆角、`d1_d2` per-set `reference_surface`（共面分离面按边邻接消歧）、`dry_run` 预检、`sequential` / `skip_failed` 与结构化失败诊断（`radius_too_large` / `degenerate_full_round` / `adjacent_surface_ids`）。
- **已知边界**：变半径圆角已于 `0.111.0` 通过 `variable_radii` + `transitions` 交付；非轴对齐斜面的 `d1_d2` D1/D2 落面方向需结合 `resolved_references` 预览确认。
- **黑盒回归（`s15`–`s18`、`s46`–`s49`）**：
  - `s15_round_dry_run_and_derived_closest`、`s16_chamfer_per_set_reference_surface`、`s17_chamfer_coplanar_split_face_and_zero_hit`、`s18_edge_filter_on_face_plane`、`s46_round_batch_alias_skip_failed_and_inventory`、`s47_round_full_round_and_g2_verification`、`s48_round_failure_diagnostics_degenerate_and_radius_too_large`、`s49_chamfer_propagate_and_on_faces_selector`。
- **当前开放项**：当前无开放待办（`FEAT-040` 已于 `0.111.0` 交付）。

## 4. 阵列、镜像与多实体

- **核心能力与代表工具**：`creo_axis_pattern`（支持自动将引用基准轴重排到 leader 之前，并显式拒绝圆角 leader）、`creo_linear_pattern`、`creo_curve_array_extrude`、`creo_mirror`（`extrude`/`revolve`/`sweep` 等特征回放镜像与曲面 quilt 镜像；`kind='body'` 明确不支持并指引替代）、多实体创建/布尔/作用域切除/分色与抽壳（`body_labels` / `body_id`，含非法作用域错误诊断 `F08_SCOPE_RESOLVE_FAILED`）。
- **已知边界**：原生曲线驱动阵列尚未接入；关联式特征镜像（`mirror(associative=true)`）已于 `0.110.0` 交付，通过原生回放 + `ProRelset` 关系式绑定源/镜像尺寸实现修改源尺寸后镜像侧自动对称随动。
- **黑盒回归（`s19`、`s40`、`s41`、`s50`）**：
  - `s19_axis_pattern_auto_reorder_and_mirror`、`s40_multibody_scope_cut_boolean_extent_recolor`、`s41_multibody_shell_by_body_id_and_invalid_scope`、`s50_axis_pattern_unsupported_round_leader_and_linear_pattern`。
- **当前开放项**：[BACKLOG#阵列镜像与多实体](BACKLOG.md#阵列镜像与多实体)（`FEAT-032`）。

## 5. 曲面、放样与种子库

- **核心能力与代表工具**：12 枚免常驻回调混合种子库（`creo_list_seeds`、`creo_new_loft_part`：直线 2–6 截面 / 平滑 2–8 截面，支持 XZ/YZ/XY 平面新建并追加实体特征；`0.110.0` 新增 `loft_append.append_loft_callback_free` + `import_geometry(mode="add"|"cut"|"new_body")` 基于 `ProImportfeatCreate` 免回调向已有零件追加 2–8 截面平滑或 2–6 截面直纹放样）；常驻回调就绪时支持 `creo_loft`、`creo_surface_loft`（含 `tangent` `stretch∈(0,5]` 与 `first_guide`/`last_guide` 切矢支持）、`creo_quilt_merge`、`creo_surface_round`、`creo_solidify`、`thicken`（`reference` 引用，`symmetric` 总壁厚，`new_body=true` 独立体已修复）、`surface_trim`（支持草图 `tool` 自动展开帘面）、`creo_new_airfoil_blade`、`creo_measure_surface_curvature` 及[配方索引](../src/creo_mechdog/recipes/)。
- **已知边界**：免回调放样严格限定直纹 2–6 截面、平滑 2–8 截面且无引导线（超限报 `LOFT_CALLBACK_FREE_LIMIT_EXCEEDED` / `LOFT_CALLBACK_FREE_GUIDES_UNSUPPORTED`）；`surface_loft` G2 `curvature` 连续与导线切矢受 PTC SDK `Probbl.h` 上限限制保持 Fail-Closed，Creo 10（`release_numeric=42`）即使在已完成 `resident_panel` 特征上调用 `ProFeatureElemtreeExtract` 仍返回 `-18`（ODUI Constraints 页亦未录制），故 `tangent`+`stretch` 仅在支持元素树提取的宿主（如 Creo 12.4）可用；`resident_panel` 本身已于 `0.112.1` 通过 Creo 10 常驻回调实机回归（`tools/live_tests/test_feat101_resident_panel_live.py`）。
- **黑盒回归（`s20`、`s29`、`s45`）**：
  - `s20_new_loft_part_yz_and_append_extrude`、`s29_seeds_12_and_missing_combo_rejection`、`s45_spatial_curve_from_points_and_edge_inspect`。
- **当前开放项**：当前无开放待办（`FEAT-101` 已于 `0.112.1` 完成 Creo 10 常驻回调实机闭环并归档）。

## 6. 钣金

- **FEAT-231 分支**：C1 新建矩形首壁，可选一次 90° 整边折边或贯穿直线折弯。后者自动分两次提交，先保存重载折线。展开长需独立核对，高级释放与多段折弯离线拒绝。详见 [Profile 第 3 节](interop/MECHDOG_EXCHANGE_PROFILE.md) 与 `tools/test_feat231_sheetmetal_live.py`。

- **核心能力与代表工具**：`creo_new_sheetmetal`（`native_planar` 模板）、`creo_sheetmetal_planar_wall`、`creo_sheetmetal_flange`（含 `bend_outside` 等止口/折弯选项；`0.121.0` `FEAT-258` 起 `creo_capabilities` 直接展开 `FlangeMiterCuts`/`FlangeRelief`/`FlangeCornerRelief` 嵌套 `nested_fields`）、`creo_sheetmetal_bend`、`creo_sheetmetal_rip`、`creo_sheetmetal_flat_pattern` 与 `creo_execute_plan` 内嵌钣金首壁/折边；原生 `hem` 不可用时可通过 `creo_get_recipe("sheetmetal_closed_hem")` 使用 180° 闭合卷边实体等效配方（基板 + 4 条独立卷边体 + 45° 梯形棱柱 `intersect` 斜接裁切 + `union` 并集）。
- **已知边界**：冲压成形类（百叶窗/凸包/铰链）无 Toolkit 原生创建 API，已作为能力边界显式门控与说明。
- **黑盒回归（`s24`、`s55`）**：
  - `s24_sheetmetal_wall`、`s55_sheetmetal_planar_wall_and_flange`。
- **当前开放项**：当前无开放待办（`FEAT-119` 已于 `0.111.0` 交付）。

## 7. 装配与干涉

- **核心能力与代表工具**：`creo_new_assembly`、`creo_assemble_component`（`default` 禁止非零平移准入，`packaged` 零约束位姿与旋转矩阵正交化 `orthonormalize`，`reuse_snapshot=true` 多实例同源零件冻结快照缓存复用与去重 `reload_components` 零漂移校验）、`creo_remove_component`、`creo_replace_component`、`creo_list_components`、`creo_recolor_assembly`、`creo_check_interference`（直接返回组件业务身份）、`creo_set_model_archived`。
- **已知边界**：组件列表大数据自动走分页；跨会话复用以 `(source_model_id, revision)` 强绑定，修改源零件后通过 `reload_components` 去重重载同步。
- **黑盒回归（`s22`、`s23`、`s52`、`s53`）**：
  - `s22_assembly_interference_identity_and_paging_cursor`、`s23_assembly_default_placement_rejects_pose`、`s52_assembly_packaged_orthonormalize_and_bounds_audit`、`s53_assembly_remove_component_and_model_archive_restore`。
- **当前开放项**：当前无开放待办（`FEAT-124` 已于 `0.111.0` 交付）。

## 8. 工程图、检测与视觉预览

- **核心能力与代表工具**：`creo_inspect_model`（含紧凑单块包络与圆柱 `radius_mm`、`recommended_envelope_key`、全负坐标六向极值）、`creo_get_mass_properties`（含 `set_material` 快速材质与惯量张量、what-if 密度计算）、`creo_probe_points`（内外点与射线材料区间）、`creo_export_model`（STEP/IGES/STL/JPEG/PDF 预览：`fit=tight`、正交视角与自定义 3×3 视图矩阵、隐匿基准显示并恢复；0.106.0 起栅格化期间额外 `ProModelitemHide` 可见基准轴并在出图后恢复）、工程图创建视图/投影/剖视图（`section`）/局部放大图（`detail`）/装配自动 BOM 表（`drawing_table.bom_model`）/注解/几何公差/粗糙度（`s56`）。
- **已知边界**：局部放大图自动继承父视图显示样式；复杂自定义 BOM 模板与多级展开明细按需通过自定义表行构建。
- **黑盒回归（`s12`、`s14`、`s37`、`s43`、`s44`、`s54`、`s56`）**：
  - `s12_cylinder_envelope_and_mass_properties`、`s14_export_preview_tight_fit`、`s37_negative_coord_bbox_and_datum_plane_fallback`、`s43_set_material_fast_path_and_inertia_tensor`、`s44_probe_points_and_ray_intervals`、`s54_preview_ortho_views_datum_hide_and_view_matrix`、`s56_drawing_new_view_and_annotations`。
- **当前开放项**：当前无开放待办（`FEAT-013` 已于 `0.111.0` 交付）。

## 9. MCP 协议、IR 与工程治理

- **核心能力与代表工具**：`compact`（20 工具轻量暴露，`tools/list` ~23 KiB）与 `full` 双配置、130 个公开工具、`creo_capabilities`（`keyword=` 按需搜索、`cursor` 兼容 `offset:limit` 与不透明游标）、`creo_get_recipe` 15 篇工程配方 + `.agents/skills/creo-modeling/` 多视角视觉自检闭环、Python 端静态预检、`creo_execute_ir`、统一声明式 `ResultProjector`、`list_jobs`/`list_models` 增量索引缓存（`FEAT-113`）、异常自动落盘飞行记录器（200 条环形缓冲）、C++ `generic_dispatch.cpp` 静态 op 分派表与四道发版硬门禁。
- **FEAT-239 复杂草图选区（随 0.105.0 交付）** 支持按锚点选择连通线弧草图的区域。旧区域序号须由 SW 实机重导出补足几何信息。联调脚本可只读核验重载件的对称拉伸深度。[适用范围与限制](interop/MECHDOG_EXCHANGE_PROFILE.md)。
- **FEAT-238 真实件复测硬化（随 0.105.0 交付）**：增加可唯一匹配的独立圆选区、末端整排直线阵列镜像，以及矩形底面原点的几何核验。无几何依据的区域序号仍拒收。详见[互转边界](interop/MECHDOG_EXCHANGE_PROFILE.md)。
- **FEAT-231 + FEAT-232 + FEAT-233（随 `0.107.0` 交付，`0.109.0` 扩展收口）**：Profile 1.1.0 扩至 36 项词表（兼容 1.0.0 的 32 项），叠加钣金 3 项（`sheet_metal`/`sketched_bend`/`edge_flange`）、32 词表内补位 3 项（`sketch_3d`/`surface_loft`/基准面 `trim_surface`）与自由曲面扩词 4 项（`surface_revolve`/`surface_sweep`/`surface_offset`/`surface_fill`，另扩充直线草图 `trim_surface`，见[曲面评审](interop/FEAT-233_SURFACE_REVIEW.md)），`0.107.0` C1 自动编译达 30/36，`0.109.0` 进一步扩至 **32/36** 并补齐 `surface_revolve`/`sheet_metal`/`surface_fill` 反向导出。
- **CrossCAD 双向互转（随 0.104.0 正式版交付，`FEAT-228`）**：首选 `schema_version="0.8.0-mechdog-draft"` / `"crosscad-ir/1.0"`（Profile `1.0.0` 32 词表）及 `"crosscad-ir/1.1"`（Profile `1.1.0` 36 词表，米/弧度、`circular_pattern.angle_deg` 例外）经 `creo_execute_ir(ir_file=..., verify_mode="final_reload")` 或离线 CLI `python -m creo_mechdog.crosscad compile` 编译；C1 离线确定性编译当前支持 **32/36** 节点（Profile 1.1.0，兼容 1.0.0），非 C1 节点或不满足前置条件的图仍整件离线拒收（零 Creo 调用）；只读 plan op `export_ir_source`（原生 C++ 导出特征/截面/锚点/基准）+ `normalize_creo_ir_source` 支持 Creo→SW graph 归一化与 Mode B 外部基线对比；装配走 `compile_assembly_fixed`（`placement="fixed"`）后由 `compile_assembly_mates` / 桥接管线分 4 阶段施加配合；CI 接入 `test_crosscad_*.py`（纯 MIT、禁依赖 SW 代码）、`check_doc_links.py`、`check_doc_drift.py`、`check_worktree_clean.py`（R9），跨仓全量双校验与 R12 一键复查固化在独立桥接 `crosscad_bridge/tests/verify_full_drift.py`。手册与迁移对照见 [`crosscad_interop.md`](../.agents/skills/creo-modeling/references/crosscad_interop.md)。
- **已知边界**：单通道架构一次仅执行一个建模写作业（`busy` 立即拒绝不排队）；受控长任务取消与通道恢复已于 `0.112.0` 通过 `creo_cancel_job(auto_recover=..., reason=...)` 交付（已有模型写活动仍坚持 Fail-Closed `unknown_outcome`）；crosscad 噪声底标定与真 SW 2026 跨端腿已在 P3 完成实机标定与验收并随 `0.104.0` 交付（`calibrated_sw2026_creo10`），其余边界为 C1 自动编译节点 **32/36**（`mirror_body`/`hem`/偏心 `loft`/D7 多轴旋转保持 fail-closed）、`loft` 原生路线 B 依赖常驻回调就绪、内联无 `source` 子装配固定编译报 `MISSING_PART_SOURCE`；旧 `creo-ir/1.0` 执行路由已于 `0.112.0` 正式退场（离线拒收 `IR_SCHEMA_VERSION_REMOVED`）。
- **黑盒回归（`s01`–`s04`、`s25`–`s28`、`s30`、`s51`）**：
  - `s01_protocol_server_and_compact_surface`、`s02_capabilities_keyword_search_and_boundaries`、`s03_static_preflight_sketch_rejections`、`s04_ir_compiler_preflight_rejection`、`s25_validation_unknown_arg_and_suggestions`、`s26_capabilities_recipes_and_paging_budgets`、`s27_get_job_and_list_models_arg_guards`、`s28_sketch_thin_multi_open_and_arc_preflight`、`s30_creo_execute_ir_with_semantic_ref_live`、`s51_job_paging_poll_and_full_terminal_cursor`。
- **Phase 1 收口（0.109.0 交付）**：C1 自动编译扩展至 **32/36**（新增 `helix`→`curve_from_points`/`helical_sweep` 与 `curve_pattern`→`curve_array_extrude`）；`exporter.py` 落地 `FEAT-235` 草图设计意图导出（`sketch.constraints[]`/`sketch.dimensions[]` 与 `sketch_mode`）及 `surface_revolve`/`sheet_metal`/`surface_fill` 反向导出；`FEAT-234` 完成 24 件 MechDog 整机装配实机压测与热守护 `reconcile` 修复；`mirror_body`/`hem`/偏心 `loft`/D7 多轴旋转保持明确 fail-closed GAP。
- **Phase 4 收官（0.112.0 交付）**：`FEAT-021` 落地 `creo_cancel_job(auto_recover=..., reason=...)` 受控取消与通道恢复状态机（终止热守护 `creo_worker.exe`、探测 `toolkit.lock` 释放与安全回收未保存模型）；`FEAT-236` 正式退场 `creo_execute_ir` 的旧 `creo-ir/1.0` 路由（离线拒收 `IR_SCHEMA_VERSION_REMOVED`）并迁移黑盒 `s04`/`s30` 至 `crosscad-ir/1.0`；`FEAT-181` 经 Creo 10/13.4 SDK 核查正式结项。
- **0.119.0–0.121.0 进展**：`0.119.0` 交付 `creo-analysis/1` 阶段 3B/4B/4C 严格闭环、`creo_execute_ir(dry_run=true)`、`plan-assembly` 与 `channel.py` Windows 锁重试；`0.120.0` 交付多环/交叠 `region_anchors`、纯曲面 `quilts[]` 原生基准直出（`exporter_version="1.3.0"`）、异步回执自带 `inertia` 与临时副本 `ProPatternElemtreeCreate`，并通过 Creo 10.0.0.0 挖掘机履带底盘 5/5 零件 `geometry_verified` + 单文件 6 文档 `exc_undercarriage_asm` 79/79 实例重开位姿验收（零手改 JSON、零 SW 调用）；`0.120.1` 交付 `creo_execute_ir` `compact`/`summary`/`poll` 离线拒收聚合压缩与 `*.ir_skeleton.json` 启发式识别（`BUG-371`），并对齐配方摘要、`SKILL.md`/`crosscad_interop.md`、`compact` 更新检查提示与 `check_doc_drift.py` 防回归守卫（`BUG-372`）；`0.121.0` 扩展 `FEAT-257` 阶段 4B 参数联动（双侧拉伸 `depth`/`depth2`、圆角/倒角 `radius`/`distance`/`distance2`/`angle` 与消费角柱面回退校验、线性/圆周阵列 `count`/`spacing`/`angle` 与 `verify_pattern_edit_topology`、草图显式驱动尺寸 `FEAT-235` 确定性同步与重放及 `apply_graph_parameter_edit`），Creo 10 实机 `tools/live_tests/test_v0121_feat257_param_edit_live.py` 4/4 全通过（`88.99s`，4 组恢复误差均为 `0.0 mm³`），同时交付 `FEAT-258`（`sheetmetal_flange` 嵌套 `nested_fields`、`sheetmetal_closed_hem` 配方及 Creo 10 全量 **56/56** 公开 MCP 黑盒回归 `run_id=e21456`，`320.578s`）。
- **当前开放项**：[BACKLOG#MCP 协议、IR 与工程治理](BACKLOG.md#mcp-协议ir-与工程治理)（当前仅 `FEAT-257` 部分交付项待独立机器 B / SW 消费端跨端复核；`BUG-369` 已于 `0.120.0` 闭环归档，`BUG-371`/`BUG-372` 已于 `0.120.1` 交付归档，`FEAT-258` 已于 `0.121.0` 交付归档，`BUG-370` 已于 `0.118.0` 闭环归档，`FEAT-021` 与 `FEAT-236` 已于 `0.112.0` 交付）。
