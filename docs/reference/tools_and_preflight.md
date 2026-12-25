# 工具外层形状、预检与导出参考

> 所属总览：[REFERENCE_SYNTAX.md](../REFERENCE_SYNTAX.md)

## 启动未就绪与持续不可达

自动发现会话时，已观察到 Creo 进程且 Toolkit 返回 `-4`（`PRO_TK_E_NOT_FOUND`），`waiting_for_connection` 与 `diagnosis=session_not_ready` 表示协调器会在原连接截止时间内再查。`probe_attempts` 统计已经返回的连接探针。现有进程在原预算内持续查询失败时，`timeout` 附 `stale_session_needs_restart` 和 `last_lookup_failure`。探针自身超时通过 `native.connection_state=probe_timeout` 表示。 BUG-170

## 各工具的外层形状

| 工具 / 参数 | 完整形状或规则 |
| --- | --- |
| datum_plane.reference | 裸平面/面引用，如 `{"kind":"datum_plane","id":163}`、`{"kind":"datum_plane","axis":"z"}` 或 `{"kind":"datum_feature","label":"plane_label"}`；操作自身的 offset 与引用内部的筛选 offset 分开 |
| revolve.axis | 裸轴引用（`datum_axis_feature`+label 或 `axis`+id）；省略或 null 用草图构造中心线，空对象/缺 kind 在入口拒绝 |
| datum_axis.references | 裸引用数组，如两张基准平面；圆柱面、直边或现有轴需满足实际几何要求 |
| datum_csys / datum_points.reference | 裸坐标系引用，如 `{"kind":"default_csys"}`、几何 csys ID 或 datum_csys_feature 标签 |
| hole.placement/reference1/reference2 | 各自直接传入裸引用，placement 为放置面，reference1/2 为定位参考；平面定位参考可用 `datum_plane.id` 几何 ID |
| hole.standard | `{"series":"ISO","size":"M6","thread_depth":8}`：按安装孔表建螺纹孔。此时 `diameter` 可省略（给了必须等于表内名义直径），`depth` 必填，`thread_depth` 必须严格小于钻尖深度且不超表内上限；回执给 `thread_metadata` 与 `thread_metadata_verified`（只有创建后特征树回读一致才为 true），非标准孔回执不变 |
| draft.surfaces/neutral_plane/pull_direction | surfaces 是裸面引用数组；neutral_plane 和 pull_direction 分别是裸单引用。neutral_plane 优先用 `{kind:"plane",normal,offset}` 或巡检的 `plane`/`surface` 几何 ID；`datum_plane` 的 axis+offset 只在候选唯一时成立，多张平行面会被拒绝并列出候选（BUG-116）。`pull_direction` 省略或为 null 时取中性面法向 |
| draft.angle/flip | `angle` 为带符号的度数。`flip=false`（默认）沿 Creo 的拔模引用方向，`flip=true` 反向。以底面为中性面且拔模方向指向自由端的外圆柱为例，正角缩小自由端，负角扩大自由端。改变 `flip` 或角度符号均反转锥度。`draft_geometry.effective_flip` 来自原生树，平面引用的 `applied_pull_vector` 给出应用反向设置后的模型坐标向量。基准轴的 `pull_vector` 为轴线几何方向，`applied_pull_vector` 为 null。 |
| boolean_bodies.targets/tools | 裸 body 引用数组，须明确不同 body ID；不能传特征 ID。巡检可能返回负 body ID，但当前布尔入口不支持把负 ID 作为目标或工具；这不表示巡检记录无效。正 ID 也不保证能把独立实体并入钣金主体：报告方在 Creo 10 对钣金体与实体做双向 union 均遇到原生 `-1` 并回滚。钣金体加料请走 `sheetmetal_attached_wall`（selected-body Fill 树），不要用布尔体融合 |
| 钣金模型的 extrude/revolve add | 普通 `extrude(mode="add", thin=null, new_body=false)` 在建模前以 `SHEETMETAL_SOLID_ADD_UNSUPPORTED` 拒绝；`new_body=true` 创建的是独立实体，不保证能与钣金主体融合。**需要向既有钣金体加料时改用 `sheetmetal_attached_wall`**：它走 Fill 树的 selected-body 分支，2026-12-05 Creo 10 实测可把 P10 5.5×6.35×2 凸台并入原 body（体积增量 69.85 mm³、body 数不变、保存重载通过）。`thin` 增料与 `revolve` 增料未被该准入规则阻断，但目标 body 与合并结果尚无可靠契约，不能据此视为钣金主体增料 |
| solidify.reference | 裸平面/曲面参考，可用已验证平面的 `plane.id` 几何 ID；平面裁剪示例使用 mode=cut，quilt 分支按既有能力限制验收 |
| surface_fill.sketch | 草图特征标签或特征 ID（字符串或整数），无需 `{kind:...}` 对象 |
| thicken.reference | 裸 quilt 或 quilt_feature 引用 |
| surface_trim.target/tool | target 一个 quilt；tool 一个 quilt、基准面标签或曲线几何 ID；保留侧用 `keep_side`（`one`/`two`，实际依据见 `kept_side_basis`）或 `keep_near_point=[x,y,z]`（mm，投影定侧、切线 0.001 mm 内拒绝、修剪后 `projection_kept` 校验），两者二选一；`offset_mm` 仍拒绝 |
| quilt_merge.mode / 保留点 | `mode` ∈ `join`（默认，两个相接/相交 quilt，只给 target/tool）\| `intersect`（必填 `target_keep_near_point`、`tool_keep_near_point`，join 时禁止）。Creo 10 上交切结果被内核阻断：准入通过但原生按 `intersect_blocked=true`、`intersect_block_reason=kernel_intersect_result_unverifiable` 拒绝并回执两片面积与投影，不建特征（FEAT-102 步骤 3b） |
| project_curve.target/source/direction_ref | target 一个 quilt；source 只接受 `{"kind":"curve","id":N}`（不接受 edge/axis 或曲线标签）；direction_ref 接受 `datum_feature`/`datum_axis_feature` 标签或曲线 ID，不接受 `datum_plane` 标签或裸向量 |
| surface_loft.sections/guides | 每个元素是草图标签/特征 ID，或裸引用 `{"kind":"curve","id":N}`、`{"kind":"edge","id":N}`；只有首/末截面可为一个收敛点 `{"kind":"point","id":N}` / `{"kind":"datum_point_feature","label":...}`。引用形态为 FEAT-065 M3，2026-11-11 Creo 12.4.0.0 实机验收通过 |
| surface_loft.boundary_conditions | 最多 4 个 `{"boundary","condition"}`，每个边界一次；只公开 `tangent`，限 `first_section`/`last_section` 且该截面是只有一个相邻面的 `{"kind":"edge","id":N}`，方向固定为顺着相邻面延伸；`free` 任意边界可用；`curvature`、`normal`、导线边界上的非 `free` 在提交前拒绝（FEAT-065 M4） |
| surface_offset.reference | 裸 quilt 或 quilt_feature 引用；距离字段是 `distance`，结果为会增加实体体积的偏置壁；源 quilt id 不是新结果 quilt，实测距离可用性见 offset_distance_status |
| sheetmetal_flange.edge | 裸引用（计划路径 `operations[i].edge`），两种形态：`{"kind":"edge","id":N}`，`id` 取当前 `creo_inspect_model` 的边 ID；或 `{"kind":"edge_geometry","endpoints_mm":[[x,y,z],[x,y,z]],"tolerance_mm":1e-6}`，用当前模型坐标毫米的两端点点名一条直线边，原生在执行每个 op 时重查当前几何、要求无向唯一匹配，因此计划可跨边 ID 重排。`tolerance_mm` 可省略（默认 1e-6，范围 1e-9..1000），不接受单位字段；0/多候选、非有限坐标、退化边或无法换算模型长度单位时明确拒绝。两种形态都不得再加 edge/reference 包装。首壁来源为 `native_planar` 时，报错只指向 `creo_sheetmetal_planar_wall` 的 frame/envelope；只有 `sheetmetal_wall` 转换首壁才引用 `wall_contract`；来源未知不给旧首壁配方 |
| sheetmetal_base_flange.section | 由两条直线组成的开口 90° 折线：`[{"type":"line","start":[u,v,0],"end":[u,v,0]}, {...}]`，必须按给定顺序 end-to-start 连续、两段互相垂直、条数恰为 2；其余条数、非 90° 折角、共线折返与断链在入口（schema）就拒绝。只取两段长度和 90° 折角：第一段是有标签的 `native_planar` 矩形平面壁（同时生成 `<label>_sk`），第二段挂在壁自由端的 90° 法兰（`<label>_leg2`）。因此这是**两个特征**，结果 `composed_features` 逐一列出两者的特征 ID 与参数，不声称单特征基体法兰，也不等价于 0.24.1 反馈里那个中面加厚的原生基体法兰（体积口径不同）。单侧加厚：板沿 +normal 占 0..thickness，折弯腿在板的另一侧；`second_leg_mm` 是自板外表面起算的自由腿长，故原生法兰高 = `second_leg + thickness`；包络为 `first_leg × width × (second_leg + thickness)`，体积上界 = `(first+second)×width×thickness − (1−π/4)((R+t)²−R²)×width`，实测偏离超过 1 mm³ 或 0.5% 即失败。`radius` 为内半径，`k_factor` ∈ (0,1] 且 Y = K·π/2；`origin=[u0,v0]` 与 `sheetmetal_planar_wall` 同义；label ≤ 22 字符（要留出两个后缀）。实测（Creo 12.4.0.0，2026-11-15）：腿 8/12、t=2、宽 20、R=0.7366、K=0.5 得到 770.1858 mm³、包络 8×20×14，与上界差 6.4e-6 mm³，保存重载核验通过 |
| sheetmetal_unbend/flat_pattern/bend_back.fixed_surface | 裸面引用，如 `{"kind":"surface","id":N}`，取自当前巡检；`references` 省略时作用全部折弯，能否固定由原生执行判定 |
| sheetmetal_flange.flip_thickness | 布尔值，缺省 false。独立于改变伸展方向的 `flip`，启用后在已实测的直边 90° 法兰上让板厚向首壁自由端以外延伸。以包络、弯曲半径、体积及保存重载回执验证几何。 |
| sheetmetal_flange.relief | 可选对象 `{type:"none"\|"rip"\|"stretch"\|"rectangular"\|"obround", ends:"both"\|"side1"\|"side2", width:>0, depth:>=0}`；省略时走 `auto_relief` 探测（见下）。`rectangular`/`obround` 必须给 width 与 depth，`rip`/`stretch`/`none` 不接受尺寸；宽深是**绝对模型单位**、不按板厚缩放。显式 `param`、角部释放与边撕裂（edge rip）不接受。这是 **bend-end relief**，不是 corner relief 或斜接，当前未证明能解决角部重叠；传入它也不会跳过 `adjacent_bend_ends` 创建前拒绝。释放是创建期属性，改它要删除/抑制折边后重建，没有就地改释放的入口 |
| sheetmetal_flange.auto_relief | 布尔值，缺省 true（MCP-P10-01 直接修复，2026-12-05 实机）。`relief` 省略时先按旧的无释放树建折边；创建后测量材料包络，只有相邻材料确实被裁掉时才删除该特征并用 `{type:"rip", ends:"both"}` 重建一次。P10 缺口底边实测：`adjacent_material.status="none"`、包络保持 `44.65×41×30`；P08 侧唇不触发重试，体积/面积与旧树逐位一致。显式 `relief` 或 `auto_relief=false` 跳过探测与重建 |
| sheetmetal_flange.reject_adjacent_material_loss | 布尔值，缺省 false。折边创建后原生测量前后材料包络；任一轴收缩超过 `radius + SMT_THICKNESS + 0.05` 时，`aliases.<label>.adjacent_material` 报 `status="detected"`、轴与移出跨度。设 true 时该检出直接失败并由作业回滚。`auto_relief` 已能修复的 P10 形状不会再触发；遇到 rip 也保不住的形状时才用它做硬闸门（MCP-P10-01，2026-12-05 实机） |
| sheetmetal_bend.height | 可选正数（mm），MCP-P10-02 直接修复。设置后要求折弯线恰为一条直线曲线、其两端点无向唯一匹配一条当前模型自由边；执行器不再创建 Bend，而是在该边上直接生成同角度/同半径的折边（`route="flange_on_free_edge"`），一次调用得到 P10 耳。仅支持 `angle_type="external"`、`radius_side="inside"`；`bend_location/fixed_side/direction` 在该路线不适用。`fallback_flip`（默认 false）控制截面伸展方向，`fallback_tolerance_mm`（默认 1e-3）控制端点匹配容差。不设 height 时保持原 Bend 行为 |
| sheetmetal_attached_wall | 在**既有**钣金 body 内加一块矩形平面墙/凸台（MCP-P10-03 直接修复；工具 `creo_sheetmetal_attached_wall`，也可在 `creo_execute_plan` 中直接使用）。字段：`label`、`length`、`width`、`thickness`、`plane`、`direction`、`origin=[u0,v0]`（草图局部 mm）、可选 `body_id`（取自 `creo_inspect_model` bodies[]；省略时要求恰有一个有材料的钣金 body）。原生使用 Fill 树的 selected-body 分支（`PRO_E_BODY_USE=PRO_BODY_USE_SELECTED` + `PRO_E_BODY_SELECT`），并入目标 body，不新建 body；墙沿用零件板厚，`thickness` 必须等于实测板厚，原生不写 `SMT_THICKNESS`。回执给 `body_id`、`volume_before/after_mm3`、`volume_added_mm3`、`expected_volume_mm3`、`volume_status`（`verified`/`partial_overlap`）与包络。2026-12-05 Creo 10 实测：P10 5.5×6.35×2 回填凸台一次调用加入，体积增量 69.85 mm³、body 数 1→1、保存重载通过 |
| sheetmetal_planar_wall.profile | 可选闭合多边形 `[[u,v],…]`（3…200 点，mm；自动闭合，末点不得重复首点，零面积拒绝），与 `length/width` 互斥。原生用闭合多段线建第一壁，按鞋带面积×厚度验证体积，按 profile 的 u/v 范围验证包络；回执 `form="polygon"`、`profile_area_mm2`、`profile_points`。首版不支持孔/多环/自交轮廓，且多边形壁不能被矩形 resize（MCP-P10-04，2026-12-05 实机 P10 轮廓一次建成） |
| sheetmetal_flange.end_trim_mm | 可选正数（`>0`，上限 100000，布尔拒绝），模型单位；省略时元素树与旧行为逐字一致。**Creo 把它读作「距链端各内缩 setback」还是「自截面起算的壁长」尚未实机确认**，属诊断参数：先在自由壁上用实测体积分类再依赖修剪几何 |
| sheetmetal_flange.miter_cuts | 可选对象 `{width:>0, offset:>=0}`（模型单位，布尔拒绝；`offset` 省略时等于 `width`）。写入折边自身 `PRO_E_SMT_MTR_CUTS` 的 **BLIND（`PRO_DIM_ENTER`）数值**宽度/偏移，创建时由 Creo 切掉墙端与相邻折弯的重叠。**这是 `adjacent_bend_ends` 创建前拒绝的唯一放行方式**：不传 `miter_cuts` 的请求照旧被拒；传入后放行并回显 `miter_cuts` 与放行证据 `adjacent_bend_ends_allowed`。实测（2026-11-06）：GAP 型会被 Creo 重置为 PARAM 且值清 0，故改用 BLIND；四壁盒子四墙均建成并保存重载，但 1 mm 宽度/偏移在自由首壁探针上无可测体积变化，切角量尚未定标 |
| feature_state.action / targets | `action` ∈ `delete`/`suppress`/`resume`；`targets` 是特征标签或非负特征 ID 的数组，同一批目标必须互不相同。仅用于零件/钣金模型；装配组件走 `creo_remove_component` |
| component_placement.component / component_constraints 引用 | 组件**业务标签**（如 `part_alpha`）；标签是业务名不是身份，身份是模型身份 + feature_id，删除重插后旧标签不误指新组件 |
| round/chamfer.references | **集合对象数组**：`[{"edge":{"kind":"edge","id":N}}]`，或 `[{"surfaces":[{"kind":"surface","id":A},{"kind":"surface","id":B}]}]`；裸边数组不等于集合数组 |
| round/chamfer 尺寸字段 | 独立工具 `creo_round.radius`、`creo_chamfer.distance` 与计划操作 `size` 是同一数值（mm）：round 计划也接受 `radius`、chamfer 计划也接受 `distance` 作为 `size` 别名；别名与 `size` 同现或用于另一种操作时明确拒绝。任务提交回显 `operations[].size`，终态 `result.operations[].size` 回显原生应用值（compact 返回同样保留） |
| create_sketch.plane | 主平面字符串 `XY/XZ/YZ`；字典形式为 `{"reference":{"kind":"datum_plane","id":N},"origin":[x,y,z],"u_axis":[x,y,z]}`，reference 也可取已验证平面 `plane`/`surface` 几何 ID 或 `datum_feature` 标签；origin/u_axis 可省略，reference 容器必需 |

### 按特征标签选面（FEAT-074）

当同一个计划先拉伸出 `base`，再对它拔模时，可在 `surfaces` 与 `neutral_plane` 使用带 `feature:"base"` 的 model-space 面选择器。示例选择经过 `[20,0,5]`、法向与 X 轴平行的面。

```json
{"kind":"geometry_selector","target":"surface","feature":"base","points_mm":[[20,0,5]],"axis":[1,0,0],"tolerance_mm":0.001}
```

执行器先限定到该标签特征直接拥有的原生面，再按几何条件选取唯一匹配。使用当前仍存在的特征标签。需选择多张面时，在 `surfaces` 分别给出选择器。

### 钣金首壁的 width 作用轴（BUG-129）

`creo_sheetmetal_base_flange` 和计划均可使用字典 `plane` 为宽度选择真实支撑面、世界原点与 u 方向。宽度沿解析得到的 v 轴。若支撑法向为 +Y，取 `plane={"reference":{"kind":"datum_plane","axis":"y","offset":0},"origin":[10,0,12],"u_axis":[0,0,-1]}`，宽度沿 −X。首壁可传 `direction:"negative"` 沿 −Y 加厚，`flip_thickness:true` 将折弯厚度伸出首壁自由端。局部 u 包络比原第一腿多一个板厚，体积验收增加 `width × thickness²`。方向断言仍只检查方向，平行或反平行均可匹配。

`sheetmetal_base_flange.width` 固定沿草图 v 轴。命名字典平面的默认帧如下（u 为第一段长度方向，v 为宽度方向）：

| `plane` | u | v / `width` |
| --- | --- | --- |
| `XY` | +X | **+Y** |
| `XZ` | +X | **+Z** |
| `YZ` | +Y | **+Z** |

这是默认帧，不是旋转能力：作业回执的 `width_direction_world` 是原生实测的 v 轴，调用方应以此核对；`expected_width_direction_world` 只做断言并在不匹配时拒绝，**不会**旋转或投影矩形。若需要把 `width` 改到另一根世界轴，必须改变草图方位，属于独立 FEAT，不在本工具内静默改变。`plane="YZ"` 时 20 mm 宽度落在 **+Z**，不是 +Y 或 +X。

### 主平面 offset 与切除方向（DEV-081/F11）

`offset` 是 `plane_coordinate`：主平面在自身轴上的**全局坐标值，不是沿法向的位移**；`direction`（extrude/revolve）才是相对该法向的 `positive`/`negative`。

| plane | origin | normal | u_axis | v_axis | offset 所在的全局轴 |
| --- | --- | --- | --- | --- | --- |
| XY | `[0, 0, offset]` | `[0, 0, 1]` | `+X` | `+Y` | Z |
| YZ | `[offset, 0, 0]` | `[1, 0, 0]` | `+Y` | `+Z` | X |
| XZ | `[0, offset, 0]` | `[0, -1, 0]` | `+X` | `+Z` | Y（negative Y，`direction="negative"` 向 +Y） |

### 几何选择、巡检与可用性约定（BUG-176 / FEAT-078 / FEAT-079 / BUG-177 / BUG-178）

- **整圆棱边选择（BUG-176）**：Creo 将整圆拆分为两段半圆弧。在圆形边选择器（`center_mm` + `radius_mm` + 可选 `axis`）上设 `"full_circle": true` 可确定性选中该圆的最小边 ID（`round`/`chamfer` 会自动沿整圆传播）；若携带 `point_mm` 且点落在两段半圆弧的公共接缝/象限极值点上，同样确定性取最小边 ID（诊断输出 `seam_point_resolved=true`）；仅传 `point_mm` 的单点边选择器同时匹配有限直边与圆弧边。
- **边的近点排序（FEAT-096）**：`creo_inspect_model(detail="full", section="edges", near=[x,y,z])` 按毫米边距排序。保存快照里的非直线、非圆弧实体边用 64 段折线算近点，结果标为 `curve_polyline`。每份快照最多采样 1024 条这类边。旧快照可用 `creo_refresh_model(write_back_snapshot=true)` 补采，再提交查询。`near_filter.skipped_edge_ids` 按快照顺序列出最多 512 条未计距边，`skipped_edge_ids_truncated=true` 表示还有 ID，`skipped_total` 仍是全部未计距条数。折线误差取决于曲率和采样分布，紧公差下可结合邻面与长度筛选。需要精确值时用 `creo_measure_edge_nearest(model_id, point, edges=None, limit=8, max_distance_mm=None, samples=64, local_minima_limit=4)`：它提交一个只读单通道作业，由 Toolkit 在边上按 `samples` 段均匀采样距离，对采样到的每个局部极小夹逼精化（每边最多列出 `local_minima_limit` 个）。搜索只对采样到的极小精确：复杂曲线上若更近的窄谷落在两个单调下降的采样点之间，会被漏掉，`local_minima` 只列找到的极小，不是“没有更近点”的保证；波动大的边提高 `samples`（上限 512）。`edges` 只接受 `{kind:'edge',id:N}`（裸整数或 `{id:N}` 提升为该形状），其它种类、小数/字符串/布尔 ID 或多余键在提交前拒绝，不会改写成别的边引用。回执每边给出 `distance_mm`、`nearest_point_mm`、`parameter`、`method`、`polyline_distance_mm` 与带符号的 `polyline_overestimate_mm`，以及 `kernel_param_eval` 内核对照；样条凹侧折线会低估（Creo 10 夹具实测约 0.005 mm），不能把快照折线值当作紧公差依据。FEAT-096 实机记录
- **模型列表（FEAT-103）**：`creo_list_models(status="failed")` 只显示失败记录，`status="ready"` 只显示就绪记录。分页须继续传相同 `status` 和 `detail`。
- **巡检面积、包围盒与合并计数（FEAT-078）**：`creo_inspect_model` 摘要直接返回 `total_surface_area_mm2`、`bounding_box_mm`（`min`/`max`/`size`，零件与装配均支持）、`merged_counts`（将同轴拆半圆柱面与同圆拆半圆弧边分组计数）与 `counts_convention`；`detail="full", section="surfaces"` 逐面返回 `area_mm2`。
- **多集圆角/倒角失败定位（FEAT-079）**：多引用 `round`/`chamfer` 再生失败时，原生在安全上限（前 20 集）内逐集探测并清理探针，失败回执输出 `failed_reference_index`、`failed_reference` 与 `round_failure`，事务仍完整回滚。
- **优弧张角与样条面积（BUG-177）**：草图 `arc` 支持有符号 `sweep_deg`（`0 < |sweep_deg| < 360`）替代 `end_angle` 表达 >180° 优弧；含 `spline` 的闭合草图通过平滑插值采样给出数值 `material_area_mm2`；`coordinates` 模式超差拒绝消息附带 `shifted_sample`。
- **特征状态依赖展开（BUG-178，S8 默认调整）**：`feature_state` 默认 `"include_dependencies": true`，自动纳入非系统必需的受影响子特征/伴随基准并记录 `auto_included_dependencies`，同时覆盖 Creo 一并删除的 `no_name` 支撑基准；显式 `"include_dependencies": false` 可恢复两段式显式列举，缺依赖拒绝时在回执与消息中给出可直接复制的 `suggested_targets`。

XZ 的法向是 negative Y，因此 `direction="positive"` 会让实体向更小的 Y 增长；切料方向与草图全局位置必须同时核对。字典引用内部的 `offset`（平面筛选条件，见上文）与本表的 `plane_coordinate` 不是同一个字段。

这些集合和坐标包装承载不同的参数含义，不能简单地给所有裸引用增加同一层包装。此修复兼容报告中的轴标签、补齐引用契约，不更改原生执行器或创建额外几何。

实现与当前验收范围见 BUG-006 和 本次证据。

### TXT/SolidWorks 视图 → MCP 草图框架

跨软件 TXT 常用 SolidWorks 的 Top/Front/Right 视图描述草图，而 MCP 主平面有自己的 u/v 与法向。换算助手 `python -m creo_mechdog.sketch_frame_mapping [top|front|right]` 输出下表（`src/creo_mechdog/sketch_frame_mapping.py`）；`map_point()` 与 `extrude_direction()` 给出同一换算，未验证的视图不会被标成实测。

| TXT 视图 | MCP 平面 | u/v（MCP 实测） | 点换算 | TXT 正法向 → MCP `direction` |
| --- | --- | --- | --- | --- |
| Top | XZ | `u=+X, v=+Z, normal=-Y` | `u_mcp=+u_txt`, `v_mcp=-v_txt` | TXT 正拉伸沿 +Y，与 MCP 法向相反 → `direction="negative"` |
| Front | XY | `u=+X, v=+Y, normal=+Z` | 恒等 | TXT 正拉伸 → `direction="positive"` |
| Right | YZ | `u=+Y, v=+Z, normal=+X` | `u_mcp=-u_txt`, `v_mcp=+v_txt` | TXT 正拉伸 → `direction="positive"` |

Top 视图的 `v_mcp=-v_txt` 来自 2026-12-04 监视器支架实建（P13–P17 首版朝向相反，重建后一致），是唯一实机验证的视图；Front/Right 只按源工具轴定义给出，标为未验证。换算只负责坐标与方向，不改几何：`direction` 的正负仍由调用方决定，或改用下面的高层语义。

`extrude` 新增两个高层方向字段（与 `direction` 同一契约，几何仍由原生确证）：

- `both_sides=true`：等价于 `direction="symmetric"`（`depth` 为总长，两侧各 `depth/2`）；省略 `direction`，显式给 `positive`/`negative` 会拒绝，避免两个入口冲突。原生回执 `extrude_depth.depth_span_mm` 始终给出实际区间（`start`/`end`，沿草图法向，`depth_meaning="total_span"`；通孔标 `not_applicable`），所以“跨了多远”不再靠空切错误反推（MCP-P10-05）。
- `into_material=true`（仅 `mode="cut"`）：原生在创建切除前沿草图法向测量现有实体的材料区间，自动把方向翻到有材料的一侧，并在操作结果 `cut_direction` 发布 `requested_direction`、`applied_direction` 与 `material_interval_mm`。测量用定向包围盒（排除基准与曲线），区间是保守值；无实体或无法测量时在创建前拒绝并给出查询码。它也是“在面上画草图、往零件里切”的配方；与 `both_sides`、`direction="symmetric"` 互斥。

### Arc `dir` 约定与 TXT 转换（DEV-131）

MCP 的 `Arc.dir` 是 **sketch-local 从 `start_angle` 到 `end_angle` 的扫掠方向**：`+1` 逆时针（CCW），`-1` 顺时针（CW），缺省 `+1`。跨软件 TXT 规格书里的 `dir` 常是另一套约定（例如“沿某视图观察的顺/逆”或长/短弧标志），**不要照搬**，按下面顺序转换：

1. **按走向定 `dir`**：先固定 `start`→`end`（或 `start_angle`→`end_angle`），再看要画的那段弧从起点到终点是 CCW 还是 CW，取 `+1`/`-1`。
2. **不确定就用三点弧**：`three_points=[start, on_arc, end]` 完全不需要 `dir`，过点决定唯一圆与劣弧/优弧；或用 `start`/`end` 端点形（FEAT-105）免去手算角度。
3. **加守卫**：`arc_policy="minor"`（扫掠 <180°）或 `"major"`（>180°）在歧义时直接拒绝或翻转到预期一侧；`sweep_deg` 可带符号显式给出扫掠角。

转换示例（2026-12-16 gripper P07）：a4 圆心 `(10, 9.293)`、R5、从 `(5.050, 10)`（极角约 171.86°）到 `(5, 9.293)`（180°），要画的是 8.1° 劣弧 → `dir=+1`。若按 TXT 原样传 `dir=-1`，MCP 会解成 351.9° 优弧（a1/a2/a3 同理被判 270°），轮廓即错。拿不准时先 `dry_run` 看 `arc_direction_resolved` / `ARC_MAJOR_SWEEP` 告警再实建。

## Python 静态预检与结构化自愈回执（FEAT-176）

在创建作业、占用 Toolkit 串行通道之前，Python 侧对计划/IR 做纯数学与拓扑预检（零 Creo 进程开销）。拦截到问题时返回结构化自愈回执：MCP 边界为 `CallToolResult(is_error=true, structured_content=<payload>)`（JSON 文本同 payload），payload 含 `status="rejected"`、`error_code`、`stage="python_preflight"`、`native_called=false`、`job_created=false`、`message`（人类可读旧文案）与逐条 `errors[]`/`warnings[]`；每条 issue 带 `code`、`severity`、`op_index`、`op`、`label`、`field`、`reason` 与 `suggested_fix`（`action` + 可直接照抄的修正参数）。`str(exc)` 保持旧文案，`assertRaisesRegex(ValueError, ...)` 契约不变。

- 阻断类错误码：`SKETCH_OPEN_CONTOUR`、`SKETCH_NO_CLOSED_CONTOUR`、`SKETCH_BRANCHED`、`SKETCH_DUPLICATE_VERTEX`、`SKETCH_DUPLICATE_EDGE`、`SKETCH_SELF_INTERSECTION`、`SKETCH_CONTOUR_INTERSECTION`、`SKETCH_TANGENT_CONTOUR`、`SKETCH_ZERO_AREA`、`SKETCH_NEAR_TOLERANCE`（坐标模式放宽规则同旧文案）、`THIN_MULTIPLE_OPEN_CONTOURS`、`SHEETMETAL_FIRST_WALL_SECTION`、`LOFT_SECTION_NOT_CLOSED`、`REFERENCE_DEFINED_LATER`（同计划引用后定义的标签；被同名既有别名遮蔽的删除-重建计划放行）、`REFERENCE_UNRESOLVED`（仅新建模型：计划外非内置标签，`suggested_fix.close_matches` 给相近标签；已有模型仍由原生名称解析兜底）、`REFERENCE_SELF`、`PARAM_OUT_OF_RANGE`（按各操作字段自身的 schema 边界复核构造出的参数，含非有限值）。
- 告警类（不阻断，进 `sketch_warnings` / manifest `warnings` / IR `ir_compilation.preflight_warnings`）：`BSPLINE_COLLINEAR`（控制点或插值点共线退化，阈值 `max(1e-6, 1e-9·span)` mm）、`BSPLINE_TANGENT_DIRECTION_CONFLICT`（`start_tangent`/`end_tangent` 与局部弦方向点积 < -0.2，`suggested_fix` 给翻转向量）。
- **重复点/零长度线段一律拒绝并给修正建议，不静默过滤**：删点会改变实体名、尺寸引用与成形几何；唯一例外仍是既有的 `arc_degenerate_fallback`（见其 receipts）。草图闭合判定沿用 `analyze_profile` 与端点策略预览（`snap_endpoints`/`endpoint_policy`/micro-gap），判定口径与提交路径逐字一致。
- IR 编译期错误：结构/schema 失败仍为 `IR_SCHEMA_VALIDATION_FAILED`（`errors[]` 逐条带 `node_id`/`label`/`field`/`suggested_fix`，不透出输入值），预检层拒绝为 `IR_PREFLIGHT_REJECTED`，既有 `IR_INVALID_*`、`IR_UNRESOLVED_NODE_REF` 码不变。`CompiledIR.warnings` 同步挂到回执 `ir_compilation.preflight_warnings`。
- 批次内延迟磁盘重载不受影响：`verify_mode` 默认 `final_reload`（批内中间步骤仅内存再生，末步一次保存重载校验），`every_step_reload` 强制逐步落盘，单步工具行为不变（FEAT-159）。

## 产品规则只读规划（FEAT-063）

`creo_plan_product_variant(template_id="box_frame", parameters={})` 使用 READ 注解。
参数仅 length_mm/width_mm/height_mm/wall_mm，默认 100/60/40/2 mm；前三项范围
[10,1000]，壁厚 [0.5,20]，内腔每向至少 1 mm。拒绝 bool、字符串、非有限数、
未知字段和模板路径。服务从当前启用操作构造快照，不接受调用方能力声明。
返回 plan.operations、解析 expected_geometry 和 blocking_items；缺 sketch/extrude 时
executable=false、plan=null。完整 JSON 上限 32768 UTF-8 字节，超限拒绝而不截断。
executable 仅表示静态能力/schema 准入；native/saved_reload 恒为 not_run。
无连接、提交、job_id/model_id/revision；原生模板未验。详见 [产品规则](../PRODUCT_RULES.md)。

## JPEG 导出视图（FEAT-074）

`creo_export_model` 可选 `timeout_seconds`（整数 60–7200 秒）。作业预算与独立停滞预算见 `creo_get_job.budgets`。STL 执行阶段见 `native_progress.sub_stage`。网格通过校验后才发布，超时留下的未校验暂存文件不可作交付件。

零件和装配可用 `creo_export_model(format="jpeg", jpeg_options={"view":"top","width_px":1600,"height_px":900})` 单独导出预览。视图支持 `isometric`、`front` 和 `top`，每边可选 200–2400 像素。一次作业输出一张图，沿用当前模型 revision。

## 几何导入（`import_geometry`，BUG-124 / FEAT-094）

`import_geometry` 支持导入单个 STEP（`.stp`/`.step`）或 IGES（`.igs`/`.iges`）文件；`v0.110.0+` 基于 PTC 官方 `ProImportfeatCreate` 新增 `add`/`cut`/`new_body` 模式，支持向已有零件原地追加几何（亦为 `loft_append.append_loft_callback_free` 免回调向已有零件追加 2–8 截面平滑 / 2–6 截面直纹放样的底层能力）。

| 字段 | 规则 |
| --- | --- |
| `file` | 必填，本地存在文件的绝对路径，扩展名必须匹配 `format` |
| `format` | 必填，`"step"` 或 `"iges"` |
| `mode` | 默认 `"new_part"`；可选 `"add"`、`"cut"`、`"new_body"` |
| `file_sha256` | 可选，64 位小写 hex；省略时提交前按磁盘文件自动计算，原生导入前复核防篡改 |
| `profile` / `profile_sha256` | 可选，导入配置文件绝对路径及其 SHA256；省略时沿用 Creo 默认导入设置 |

最小合法示例：

```json
{"op": "import_geometry", "file": "D:/work/part.step", "format": "step", "mode": "new_part"}
```

```json
{"op": "import_geometry", "file": "D:/work/loft_patch.step", "format": "step", "mode": "add"}
```

## 工程图剖视图、局部放大图与装配自动 BOM（`drawing_view` / `drawing_projection` / `drawing_table`，FEAT-013）

`v0.111.0+` 扩展工程图计划操作，支持平面 2D 剖视图、局部放大图及装配自动 BOM 明细表（`drawing_model` 现同时支持 `.asm` 装配体）：

- **`drawing_view.section`**：可选 `{"name": str, "plane": "FRONT"|"TOP"|"RIGHT"|<datum_name>, "arrow_view"?: <view_label_or_id>}`，通过 `ProXSectionPlanarCreate` + `ProDrawingView2DSectionSet` 创建剖视图。
- **`drawing_projection.section` / `detail`**：`section` 同上；`detail` 为 `{"center_mm": [x, y, z], "radius_mm": >0, "scale"?: >0}`，调用 `ProDrawingViewDetailCreate` 创建局部放大图（详图自动继承父视图显示样式）。
- **`drawing_table.bom_model`**：指向已注册的 `drawing_model` 标签（装配或零件），自动递归汇总 `ITEM` / `PART NAME` / `QTY`；与 `cells` 二选一，且要求 `columns` 恰为 3 列。

最小合法示例：

```json
{
  "op": "drawing_view",
  "label": "v_sec",
  "model": "m_prt",
  "sheet": 1,
  "position": [160.0, 130.0],
  "orientation": "right",
  "scale": 1.5,
  "display": "no_hidden",
  "section": {"name": "SEC_A", "plane": "RIGHT"}
}
```

```json
{
  "op": "drawing_projection",
  "label": "v_det",
  "parent": "v_front",
  "position": [230.0, 130.0],
  "display": "no_hidden",
  "detail": {"center_mm": [0.0, 0.0, 5.0], "radius_mm": 6.0, "scale": 3.0}
}
```

```json
{
  "op": "drawing_table",
  "label": "tbl_bom",
  "sheet": 1,
  "position": [20.0, 70.0],
  "columns": [18.0, 62.0, 18.0],
  "row_height": 8.0,
  "bom_model": "m_asm"
}
```

## 受控长任务取消与通道恢复（`creo_cancel_job`，FEAT-021）

`v0.112.0+` 为独立 MCP 工具 `creo_cancel_job` 新增 `auto_recover` 与 `reason` 参数。取消运行中作业时会同步终止活跃热守护 `creo_worker.exe daemon` 并清理 `build/worker_daemon.json`，通过非阻塞 `toolkit.lock` 探测返回 `channel_recovery` 结构化回执。

| 参数 | 类型 / 默认值 | 说明 |
| --- | --- | --- |
| `job_id` | `str`（必填） | 待取消的任务 ID |
| `auto_recover` | `bool`（默认 `false`） | 为 `true` 时，确认 worker/daemon 已终止且 `toolkit.lock` 空闲后，仅对全新未保存模型（`revision==0` → `abandon_new`）或无原生落盘任务（`ack_no_mutation`）自动释放模型保护；**已有模型写活动保持 Fail-Closed `unknown_outcome`** |
| `reason` | `str \| null`（默认 `null`） | 可选取消原因，写入任务取消元数据 |

调用参数示例（独立 MCP 工具，非 plan op）：

```json
{
  "job_id": "9a92c6d4ec3c4624ab32a40db47f795e",
  "auto_recover": true,
  "reason": "user_aborted_long_rebuild"
}
```

取消不是自动回滚：已启动原生 worker 的写作业若未触发安全自动回收，仍保持 `unknown_outcome` 与模型保留，需通过 `creo_session_status` 与 `creo_reconcile_model` 收尾。
