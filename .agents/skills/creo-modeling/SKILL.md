---
name: creo-modeling
description: 调用 MCP_CREO_MechDog 工具在 Creo 中建模、改模、装配或按规格书复建零件时的调用端手册：主流程、决策表与踩坑经验。用于“用 MCP 画零件/做装配/按说明书建模”。不用于修改 MCP 源码或 Toolkit 原生代码（那用 creo-mechdog-dev）。
---

# Creo 调用端建模

面向**调用方**：只通过 MCP 工具建模，不读、不改 MCP 源码。基线版本 **0.115.0**（含 `BUG-362` 修复实体 `revolve` 未在 `raw_operations` 注入 `centerline` 导致 `REVOLVE_SKETCH_POINTS_DISTORTED`；`BUG-363` 区分 `source_cad="creo"`/`extrude_direction_basis="sketch_frame"` 不再误翻 Creo 导出 IR 的拉伸方向；`BUG-364` 修复 `export_ir_source` 漏导双侧 `through_all_both`/非对称 `depth2` 及单侧 `through_all` `reversed` 并支持 `both_sides` 别名；`BUG-365` 基于 `instr_types` 导出真实 `propagate_tangent` 并合批同特征同半径圆角 set；`FEAT-250` 优化装配 IR 拒收为单条可执行指引；`FEAT-251` 在 `creo_get_job(detail="summary")` 透出 `native_bundle` 与不完整告警；`FEAT-252` 精简 >20 节点 `creo_execute_ir(response_detail="compact")` 排队回执、`detail="poll"` 默认省略 `step_verifications` 并补充 `wait_seconds=60..90` 客户端超时提示；`FEAT-253` 更新调用端手册；此前 0.114.0 含 `BUG-359`–`BUG-361`/`FEAT-247`–`FEAT-249`，0.113.0 含 `BUG-356`–`BUG-358`/`FEAT-244`–`FEAT-246`，0.112.0 含 `FEAT-021`/`FEAT-236`/`FEAT-181`，0.111.0 含 `FEAT-040`/`FEAT-013`/`FEAT-124`/`FEAT-119`，0.110.0 含 `FEAT-114`/`FEAT-098`/`FEAT-094`/`FEAT-101`，0.109.0 含 `BUG-165`/`FEAT-234`/`FEAT-235` 与 Profile 1.1.0 32/36 C1 节点，0.108.0 含 `BUG-348`–`BUG-350`/`FEAT-243`，0.107.0 含 `FEAT-231`–`FEAT-233`，0.106.x 含 `BUG-341`–`BUG-347`/`FEAT-240`–`FEAT-242`，0.105.0 含 `FEAT-229`/`FEAT-230`/`FEAT-237`–`FEAT-239`，0.104.0 含 `FEAT-228`，0.103.0 含 `BUG-339`–`BUG-340`/`FEAT-224`–`FEAT-227`，0.102.0 含 `BUG-337`–`BUG-338`/`FEAT-220`–`FEAT-223`，0.101.0 含 `FEAT-217`–`FEAT-219`/`BUG-336`，0.100.0 含 `BUG-333`–`BUG-335`/`FEAT-215`–`FEAT-216`，0.99.0 含 `BUG-332`/`FEAT-212`–`FEAT-214`，0.98.0 含 `BUG-331`/`FEAT-210`–`FEAT-211`，0.97.0 含 `DEV-142`，0.96.1/0.96.0 含 `BUG-330` `constant_normal_follow_axis` 与 `BUG-328`–`BUG-329`/`FEAT-205`–`FEAT-209`，0.95.0 含 `BUG-326`–`BUG-327`/`FEAT-199`–`FEAT-204`，0.93.0 含 `BUG-321`–`BUG-322`/`FEAT-193`–`FEAT-194`）；版本不同时先 `creo_server_info` 核对（并可用 `creo_get_recipe(topic="skill:SKILL.md")` 读取与当前运行服务严格同版本的手册），参数以工具 schema、`creo_capabilities` 与 `creo_get_recipe` 为准，本 skill 只给决策顺序与经验。

## 先分模式

- **跨软件特征级互转**（输入是 SolidWorks Feature Graph / `.analysis.json` 或 `schema_version="0.8.0-mechdog-draft"` 特征图）：直接走 `creo_execute_ir(ir_file=..., verify_mode="final_reload")` 首选互转路径（需当前服务版本 ≥ 0.104.0 或为含 crosscad 的开发分支，先 `creo_server_info` 核对），先读 [crosscad_interop](references/crosscad_interop.md)；它离线失败关闭、严禁跳节点建模，也不要与传统跨软件规格书 `REBUILD-DATA` 混用。
- **探路**（验证 MCP 能力、摸新特征）：允许失败，但产出必须是经验条目（回写 [lessons](references/lessons.md)）和问题清单。
- **生产**（按规格书出零件）：直接消费本 skill；遇到未覆盖的情况，先切回探路，单独做小样，别在生产模型上试错。

## 主流程

1. **锚点表前置**：动手前把每个零件、每道工序的目标列成表——该工序 ΔV、累计体积、面积、质心、包络——并标明每个数是**实测值**还是**估算值**。估算值不能当验收值（规格书里“按平均料厚估算”的数可能差 30%）。
2. **几何机读化（按复杂度选路）**：简单规则轮廓（如 < 8–10 段、无多段圆弧换算）**直接写 JSON 提交**，不要强行写脚本（`circle` 支持 `radius` 或 `diameter`）。仅当来自 TXT/点表、单草图 ≥ 8–10 段、或含多段需由圆心+半径换算圆弧时，才写轻量幂等脚本：弧一律写成**三点弧并取劣弧**（不信文字里的“顺/逆”），**相邻两弧求精确交点/相切归一化**，过点样条优先用 `b_spline` + `through_points`（<4 点省略 `degree` 或传 `start_tangent`/`end_tangent` 做三次插值，**保持 `dimensioning="auto"` 或 `"coordinates"`，切勿传 `"autodim"`**）或在需要时改 Sagitta 自适应折线并控单草图 ≤ 25–30 实体，本地自检打印 `max_gap` 与实体数，保持脚本极简、不过度封装（详见 [sketch](references/sketch.md)）。
3. **按需检索低频能力、配方与放样回调决策**：`compact` 模式默认只暴露 20 个核心工具；遇到钣金、工程图、翼型、高级曲面、特征重排序等低频操作时，先调用 `creo_capabilities(category=..., keyword=..., limit=..., cursor=..., verbose=...)`（0.101.0 `FEAT-218` 起精确命中 op 名如 `keyword="sweep"` / `keyword="curve_array_extrude"` 默认仅返回该 op 的 `fields`+`summary` 与 `related_operations`/`related_families` 名称列表，不再塞入大段模糊家族散文；需全量展开传 `verbose=true` 或 `detail="full"`）查出 `matching_operations` 的精确 op 名与必填字段，及 `matching_tools[].route` 指向的 `creo_execute_plan` 计划操作再提交。`creo_capabilities(detail="full", section=..., limit=..., cursor=...)` 翻页时 `cursor` 同时接受 `next_cursor` 与 `"offset:limit"` 简写（如 `"10:50"`）。`creo_get_recipe()` 列主题（**共 14 篇**），相关的读全文：高频零件族与跨软件配方含 `shaft_step_and_keyway`、`flange_and_bolt_hole_pattern`、`thin_wall_housing`、`sheetmetal_bent_bracket`、`assembly_and_interference`、`cross_software_assembly_poses`（13 元组/`det=-1`/SO(3) 阵列）、`helical_spring_and_fastener`（六角/沉头/3D 螺纹弹簧）、`rib_slot_and_curve_array`（筋/`arc_slot`/`start_offset`/曲线阵列/回转镜像），以及原有的曲面/放样/IR 主题。涉及放样/自由曲面时先调 `creo_callback_status`（查看 `readiness`、源码漂移时的 `probe_readiness`/`loft_admittable_now`，以及通道忙时的 `last_verified_readiness`/`last_verified_age_seconds`）：回调未就绪（`not_loaded` 需人工在 Creo Auxiliary Applications 点 Start 或设 `allow_resident_callback_autostart=true` 后重启 Creo）时，直建 `loft`/`surface_loft(resident_panel)` 不可使用，必须改用 `creo_new_loft_part` 或 `creo_capabilities(category="surface")` 顶部的 `callback_free_alternatives`：
   - **`creo_new_loft_part` 可继续追加非放样特征保持单件，并支持镜像对称双支放样**：它不能向已有零件插入放样，但**生成的新零件是普通可编辑零件**（带 `model_id`、`revision=1`），可直接再用 `creo_execute_plan` 追加 `sketch`/`extrude`/`revolve`/`hole`/`datum_axis`/`axis_pattern`/`round` 等特征，或先建单翼放样再用 `mirror(scope="part", plane=...)` 合成对称双支件（见 [sweep](references/sweep.md)），无需拆成多零件总装；只有“同一零件内有多个非对称独立放样体”时才拆件总装。同名试错默认传 `replace_if_exists=true`。
   - **无端相切外凸与回转替代**：`creo_new_loft_part` 支持同族平行主平面 `XY` 沿 Z / `YZ` 沿 X / `XZ` 沿 Y 严格递增偏移，但不暴露端点相切/切线因子控制（3 截面 `smooth` 易中段外鼓，可补中间过渡截面压住外凸）；轴对称/正交纺锤与臂端锥优先用三点圆弧 `revolve(mode="add")` 等价替代（正交相交体直接 `mode="add"` 自动并合，勿绕 `boolean_bodies(union)`）。薄壁 U 形绕尖环带须拆成单舷独立放样件（自交截面会在准入前直接拦截，见 [sweep](references/sweep.md)）。
4. **合并提交与 `plan_file`**：每次提交都有固定的保存→重载→检查开销（约 40–90 s）。同一零件的低风险特征尽量放进一个 `creo_execute_plan`；对称特征在同一 plan 里用镜像展开（见 [cut](references/cut.md)）。大模型/多阶段计划或大截面放样优先写本地**裸 JSON 数组文件 `[...]`**（**不要外包 `{"operations":[...]}`**，否则报 `PLAN_FILE_NOT_ARRAY`），通过 `plan_file` 提交（`creo_execute_plan` 与 `creo_new_loft_part` 均支持 `plan_file`、`replace_if_exists`、`wait_seconds`），避免内联大载荷。
5. **高风险操作先预演（注意 `dry_run` 位置）**：圆角/倒角的 `dry_run=true` 写在 **`round`/`chamfer` op 字典内**（或 standalone `creo_round`/`creo_chamfer` 工具参数），**`creo_execute_plan` 工具级没有 `dry_run` 参数**（传了报 `unknown argument 'dry_run'`）。op 级预演后看 `compact` 直出的 `precheck`（位于 `result.operations[0]`：`evaluated_edge_count`、`non_tangent_edge_count`、`convex_edge_count`/`concave_edge_count`、`estimated_material_delta_mm3`（圆角/倒角凹边均按 `+ΔV` 计）、`half_thickness_warning`、`concave_overlap_risk`、`same_face_tangent_warning`）、`radius_feasibility_warnings`（含 `concave_fillet_overlap_risk` 大半径凹圆角对向重叠风险与 `concave_chamfer_exceeds_step_width`）与 `edge_filter_matches[]`（含 `matched_count`、`tolerance_mm`、`effective_length_window_mm`、`matched_length_range_mm`）再提交；查大量边用 `creo_inspect_model(detail="full", section="edges", fields=["id","type_name","length_mm","midpoint_mm"], include_summary=false)` 压缩单页载荷（0.103.0 `FEAT-226` 起翻页游标不再绑定 `fields`）。已报 `concave_overlap_risk` 必须降半径防退化；已报 `half_thickness_warning` / `degenerate_full_round`（对向薄壁 2×R 满板厚）用 `surface_type="full_round"`（开放端面边对）或按相邻面拆两次调用，绝不硬交整组（见 [round](references/round.md)）。
6. **轮询与读结果**：`creo_execute_plan` 的 `wait_seconds` 上限为 **25 s**——仅当短计划在 25 s 内完成（`inline_completed=true`）时，`response_detail="summary"` 才会直接返回终态顶层 `volume_mm3`/`bounding_box_mm`/`center_of_gravity_mm`；多数批量计划耗时 >25 s，提交先返回 `status="running"` 的 compact 排队回执（不含 `volume_mm3`），此时用 `creo_get_job(job_id, detail="poll", wait_seconds=60)` 等终态（常见 MCP 客户端单次调用超时为 180 s，建议用 `wait_seconds=60..90` 循环轮询，切勿传 `180..300`），终态 `detail="poll"` 默认省略长 `step_verifications`（需要时显式传 `sections=["step_verifications"]` 或 `sections=[]` 进一步压小）；再调 `creo_get_job(job_id, detail="summary")` 在 `result` 顶层读取 `volume_mm3`/`bounding_box_mm`/`center_of_gravity_mm`（`native_bundle` 导出任务亦会在 `detail="summary"` 直出 `result.native_bundle` 与不完整 `warning`）；要看单个 op 的细节再用 `detail="compact"` 加 `sections=["operations"]`（见 [job_results](references/job_results.md)）；从作业 `request.json` 提取操作重喂 `creo_execute_plan` 时，先剥离 `extrude` 等 op 上的内部 `defaulted_fields` 键以免触发 `Extra inputs are not permitted`。
7. **逐工序验收**：每个 op 的 `material_delta_mm3` 对锚点表打勾，留意顶层 `zero_material_delta_count` / `warnings`（加料 op 落入已有实体内部会触发 `zero_material_delta` 告警）；最后核对体积、面积、质心（在 `creo_get_job(detail="summary")` 的 `result` 顶层直出 `volume_mm3`/`bounding_box_mm`/`center_of_gravity_mm`）与 `saved_file_reloaded_and_verified=true`。JPEG 预览用 `fit="tight"` 已按 8 角点投影自适应贴边留边距，宽/竖屏大长宽比自动过采样居中裁切（回执顶层带 `effective_zoom`、`aspect_crop_applied` 与 `viewport_model_bbox_mm` 便于自查）。
8. **多视角视觉与几何自检（画完自己看图纠偏）**：按 [visual_check](references/visual_check.md) 执行闭环——`creo_export_model(format="jpeg", response_detail="summary")` 串行导出 `isometric` + `front` + `right` + `top`（`fit="tight"`，直读精简回执 `preview.path` 实际看图）→ 用 `volume_mm3` / `bounding_box_mm` / `center_of_gravity_mm` / `body_counts.connected_lumps` / `saved_file_reloaded_and_verified` 对锚点表 → 按需查圆柱面/孔位、`creo_probe_points` 空腔、装配 `creo_check_interference`；**若调用端无法看图**，改走 `creo_inspect_model(section="component_bounds")` 逐组件紧 AABB + 规格书判别点/标量断言验算（等价闭环）→ 不符时按常见失败自愈表换策略，同一假设失败 2 次必须停手重读诊断。
9. **收尾回写**：按下文规则追加经验条目。

## 红线

- **同一假设失败 2 次必须换策略**：停下来读诊断字段（失败任务读顶层 `message` 与 `result.failed_operation`，不要统计只含成功 op 的 `result.operations`）、对 `round`/`chamfer` 跑 op 级 `dry_run`、查 references，不要微调参数再交第 3 次。
- **0.106.0 曲面/样条关键契约**：`thicken` 的 `reference` 引用曲面，`side="symmetric"` 的 `thickness` 是**总壁厚**，`new_body=True` 已修复为真实新建独立体（回执 `new_body_verified`），但不可与 `redefine_solidify_body` 混改（后者明确拒绝）；闭合周期样条用 `b_spline` 的 `periodic=true` + N 个不重复 `control_points` + N+1 断点 `knots`（实体字段语法用 `creo_capabilities(category="sketch", keyword="b_spline")` 查询）；`surface_trim.tool` 可直接传 `{"kind":"sketch","label":...}`（自动展开帘面）；`sweep` 支持 `trajectory_start`/`flip_trajectory` 起点请求，无法钉住时会快速报错并给出实测 `section_frame`（`profile` 局部坐标相对 `section_frame.origin_mm`）；`mirror` 不支持 `kind:"body"`。详见 [lessons](references/lessons.md) 与 [sweep](references/sweep.md)。
- **严禁在同一助手回合内并行调用多个 MCP 工具**（包括多个只读 `creo_export_model` 预览或 `creo_execute_plan`）：Creo Toolkit 为严格单通道，并行发起的后继请求会被立即拒绝返回 `toolkit_busy`（FEAT-172 起回执带 `same_client_process=true` 与 `blocking_job_id`）；务必串行等待前一次返回后再发下一次。
- **严禁尝试直接调用 `tools/list` 中未列出的独立工具**：`compact` 模式下未暴露的工具（如 `creo_sheetmetal_*`、`creo_drawing_*`、`creo_adopt_*`）请先查 `creo_capabilities(keyword=...)` 的 `matching_tools[].route`——若返回 `plan_op` 则改走 `creo_execute_plan(operations=[{"op": ...}])`，若标注 `requires_tool_profile="full"` 则明确提示用户将环境变量 `CREO_MCP_TOOL_PROFILE=full` 开启后重连。
- 修改已有模型必须带最新 `expected_revision`；返回 `busy` 时不要循环重提，只轮询已接受的 job。
- `creo_execute_plan` 没有 `mode` 参数；它返回 job，之后用 `creo_get_job` 轮询。
- **装配传位姿必须用 `placement="fixed"`（或 `"packaged"`）**：`placement="default"` 固定对齐装配原点，BUG-288 起传入非零 `translation` 或非单位 `rotation`/`rotation_matrix`/`transform_13` 会被准入拒绝（0.76.0 及更早版本曾静默丢弃位姿）。13 元组位姿表直接用 `transform_13`（默认 `"m"`）+ `rotation_input="orthonormalize"`；遇到 `CHIRAL_MIRROR_TRANSFORM`（`det ≈ -1`）必须新建镜像零件 `.prt`，严禁改符号凑 `det=+1`。
- **同草图内相切/相交闭合环会被拒绝**：共享边或相交的多矩形（如 H 标记）须先并成单一外轮廓，不能拆成多个相切闭环塞进同一草图。
- 自己的几何和规格书对不上时，先拿 `material_delta_mm3` 逐项相加对账，不要先写独立积分器；积分器属于事后核对。
- **crosscad 互转红线**：`creo_execute_ir` 的 `ir`/`ir_file` 必须二选一且 `ir_file` 用绝对路径，支持可选 `model_name`（0.113.0 `FEAT-245`，与 `model_id` 互斥）指定新零件名；统一使用 `crosscad-ir/1.1`/`crosscad-ir/1.0`/`0.8.0-mechdog-draft`（米/弧度，`circular_pattern.angle_deg` 例外用度），旧 `creo-ir/1.0` 已于 0.112.0 正式退场（离线拒收 `IR_SCHEMA_VERSION_REMOVED`）；遇 GAP/错误整图离线拒收（零 Creo 调用），按 `gaps[].reason_code`/`hint` 写新修订文件修复且 **≤3 轮**；验收只用 `verify_mode="final_reload"`（`memory` 仅探路，0.113.0 起已支持只读 `dry_run` 与后续继续建模），严禁并行、严禁把装配 `mate` 塞进零件图直接编译——装配必须先 `fixed` 位姿后分阶段配合。详见 [crosscad_interop](references/crosscad_interop.md)。

## 按需读取

| 遇到 | 读 |
|---|---|
| 13 元组位姿、`det=-1` 镜像件、SO(3) 组件阵列、大装配分批验收 | [references/assembly.md](references/assembly.md) |
| 跨软件规格书（`REBUILD-DATA`/G.1–G.12）、基准面映射、`surface_type_summary` 对账 | [references/spec_parsing.md](references/spec_parsing.md) |
| SolidWorks ↔ Creo 特征图互转（`crosscad-ir/1.1`/`1.0`/`0.8.0-mechdog-draft`、`ir_file`、`model_name`、C1 32/36 节点、`full_round`/`conic_rho`/`mirror.bodies`、SW 法向符号陷阱、装配先 fixed 后配合） | [references/crosscad_interop.md](references/crosscad_interop.md) |
| 沉头/螺纹孔、筋、`arc_slot`、`polygon`、`start_offset`、阵列选型、钣金/齿轮 | [references/features.md](references/features.md) |
| 圆角/倒角、退化、`on_reference_failure="skip_failed"`、`edge_filter` | [references/round.md](references/round.md) |
| 草图放哪个面、非基准面高度、任意斜面 | [references/planes.md](references/planes.md) |
| 坐标换算、弧闭合、`symmetric` 深度 | [references/sketch.md](references/sketch.md) |
| 切除方向、`through_all`、`into_material`、`cut_side`、镜像 | [references/cut.md](references/cut.md) |
| 扫掠 section frame、`helical_sweep` 真实 3D 螺纹、薄壁 U 形放样拆单舷、非 XY 放样 | [references/sweep.md](references/sweep.md) |
| 读 job 结果、结果太大、截断 | [references/job_results.md](references/job_results.md) |
| 建模后多视角视觉/几何自检、常见失败快速自愈 | [references/visual_check.md](references/visual_check.md) |
| 未归类的新经验、装配矩阵、规格书口径 | [references/lessons.md](references/lessons.md) |

## 经验回写（让本 skill 持续变好）

- **触发**：某一类问题耗时超过 5 分钟，或同一操作失败 2 次以上，任务结束时将经验追加到用户本地经验区 `references/local_lessons.md`（永不被启动同步器覆盖；不要直接覆盖受管的官方 `references/lessons.md`），需合入官方手册时随反馈整理至仓库 `lessons.md`。
- **格式**：`症状 → 正确做法 → 证据（MCP 版本 / job_id）→ 适用版本`，不写叙述。
- **整理**：同主题条目稳定后并入对应 `references/*.md`，并在 lessons 里标“已并入”；成熟到对所有客户端都适用的，提给维护者转成 `creo_get_recipe` 主题。
- **瘦身**：MCP 修复某个痛点后，把对应绕行做法改成“直接用新参数”或删除，并注明从哪个版本起生效。
