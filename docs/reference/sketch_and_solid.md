# 草图、阵列与实体特征参考

> 所属总览：[REFERENCE_SYNTAX.md](../REFERENCE_SYNTAX.md)

## 轴阵列

`creo_axis_pattern.axis` 接受以下三种裸对象，不增加 `reference` 或 `edge` 包装：

```json
{"kind": "axis", "id": 83}
{"kind": "datum_axis_feature", "label": "t82_da1"}
{"kind": "datum_feature", "label": "t82_da1"}
```

第一种是几何轴 ID；第二种是明确的轴特征标签，推荐使用。第三种是为报告 §7-N1 增加的兼容写法：**仅在 axis_pattern.axis 中**按轴参数上下文转换为 datum_axis_feature。它不会把一个实际基准平面变成轴；标签指向的特征仍必须包含一根可解析的轴。

圆角用作 `axis_pattern.leader` 时，Creo 10 对照中的四孔盘（孔缘 R1、盘缘 R2）在 Toolkit 创建阶段返回 `-25` 并回滚，与再生方式无关；`creo_axis_pattern` 新增可选 `regen_method`（`general` / `varying` / `identical`，默认 `general`，与历史行为一致）。先做圆角再以孔为 leader 的阵列正常。已有各个孔缘时，可在一次 `creo_round` 的 `references` 中逐个传入边引用以应用同半径圆角。同圆拆分边选一个代表 ID。BUG-211 实机记录

其它参数中的 datum_feature 继续代表基准平面。`{"kind":"datum_plane","axis":"z"}` 的 axis 表示平面法向，不能用作旋转轴。阵列轴必须先于 leader；必要时创建独立基准轴，再用 creo_reorder_features 调整顺序。高层工具和 execute_plan 使用同一规范化逻辑，非法轴类型、缺少 ID/标签会在入队前返回可操作示例，revision 防护保持有效。

## 方向（线性）阵列

计划操作 `linear_pattern` 用模型坐标单位向量表达方向，不接收轴引用：

```json
{"op": "linear_pattern", "label": "rows", "leader": "hole", "direction": [1, 0, 0], "spacing": 42, "count": 2, "flip": false}
```

`leader` 必须指向拥有实体几何的特征（例如 `extrude`、`hole`、`sweep` 或 `feature_group`）。指向草图或基准特征会在提交前（或原生建特征前）以 `LINEAR_PATTERN_NON_SOLID_LEADER` 拒绝，避免静默生成 ΔV=0 的空转阵列；成功回执返回 `feature_id`、`leader_id`、`leader_kind`、`leader_surface_count` 与 `member_count`（BUG-169）。

`direction` 必须是长度 1 的 `[x,y,z]`（容差 1e-6），`spacing` 为大于 0 的毫米中心距，`count` 含首例且至少 2，`flip` 只反转方向。Creo 仍需要一个真实方向参考，因此原生把向量绑定到与其平行（余弦 1-1e-9）的第一条直边（按 id 升序），没有直边时绑定到法向平行的第一个平面；参考自身的朝向决定元素树 flip，`flip` 不依赖假设的边方向。绑不到任何参考时明确拒绝并给出候选数，不发明基准轴。2026-11-15 Creo 12.4 实机：100×30×10 板上 Ø4 通孔沿 +X、间距 42、数量 2，两孔中心 x=10/52；`flip=true` 时同一 leader 从 x=52 得到 x=52/10，均保存重载通过。

## 加料体积保护与实体包围盒

`extrude`、`revolve`、`sweep`、`loft` 的 `mode="add"` 会在再生后、保存前核对总体积。允许零净增量。下降超过 `max(1e-6 mm³, 加料前体积 × 1e-12)` 时返回 `add_reduced_volume`，可靠测量无法建立时返回 `add_volume_unverified`。写作业按原检查点整单回滚。`volume_before_mm3`、`volume_after_mm3`、`material_delta_mm3` 和 `add_volume_check` 提供测量和判据。 BUG-191

零件和装配的 `bounding_box_mm` 在当前模型坐标系内从裁剪后的实体面网格取边界。旋转装配先把实体面网格变换至装配坐标系再求极值。`bounding_box_source="solid_face_tessellation"`，`bounding_box_status` 披露采样目标弦高，以及 `measured`、`no_solid` 或 `unavailable`。旧快照的历史轮廓保存在 `legacy_regeneration_outline_mm`，用 `creo_refresh_model` 可重新测量。 FEAT-078

装配另外发布几何审计块（零件不发布）：`component_bounds` 给出每个实例的世界包围盒（`feature_id`/`path`/`depth`/`state`/`cylindrical_axis_count`/`bounding_box_mm`，上界 1024 个实例，超出只截断列表并标记 `truncated`）；`bounding_box_extremes` 按轴给出 `min`/`max` 的 `value_mm`、`point_mm`（产生该极值的网格顶点）、`feature_id`、`surface_id` 与 `path`，即"极值点 → 实例 → 面"反查；`component_cylindrical_axes` 给出逐实例世界坐标圆柱面轴（`surface_id`/`radius_mm`/`axis_world` 单位向量/`origin_mm`/`span_mm`/`start_mm`/`end_mm`，每实例 64、全装配 512 条上限）；`envelope_consistency` 比较已发布包络与组件盒并集（`state`=`consistent`/`mismatch`、`max_delta_mm`）；`native_outline_mm` 是内核再生轮廓，`outline_vs_tessellation` 给出它与 tessellated 包络的 `state`/`max_delta_mm`/`tolerance_mm`，用于三口径对照。圆柱面不等于孔，`span_mm` 是该面沿轴的跨距。`creo_inspect_model` 摘要只带 `component_bounds` 与 `component_cylindrical_axes` 的计数与 `items_hint`，逐实例明细用 `detail="full"` 读取。 FEAT-120

## 扫描（sweep）截面坐标系与偏差校验

`sweep` 使用 Creo 恒定截面扫描帧（`PRO_FRAME_NORM_ORIGIN` + `PRO_FRAME_MIN` + `PRO_FRAME_DEFAULT_START_X`）：

- `origin`：轨迹起点。
- `normal`：轨迹起点的切向向量。
- `u_axis`：全局 `+X` 轴在截面法平面内的投影（当轨迹起点切向平行于 `X` 轴时退回全局 `Y` 轴投影）。
- `v_axis`：`normal × u_axis`（右手坐标系）。

例如 Creo 10 实测沿 `+Y` 方向的直线轨迹：`normal = (0, 1, 0)`，`u_axis = (-1, 0, 0)`，`v_axis = (0, 0, 1)`。实际运行时由 Creo 返回的真实截面坐标系与顶点偏差校验结果会记录在操作回执的 `sweep_geometry`（包含 `section_frame`、`max_vertex_deviation_mm`、`post_check_passed`）中；未加显式尺寸/约束且求解顶点偏离请求轮廓超过容差时，返回 `SWEEP_PROFILE_DEVIATION` 并回滚，避免静默生成翻转轮廓。

## 回转轴（revolve.axis，BUG-083）

`creo_revolve.axis` 与 execute_plan 的 `revolve` 操作 `axis` 字段接受以下两种裸对象，不增加 `reference`/`entity`/`edge` 包装：

```json
{"kind": "datum_axis_feature", "label": "axis_label"}
{"kind": "axis", "id": 83}
```

第一种引用同一模型中**先创建**的基准轴特征（例如先用 `datum_axis` 操作或 `creo_datum_axis` 创建，再回转引用其标签），推荐使用；第二种是模型巡检取得的几何轴 ID。axis_pattern 专用的 `datum_feature` 兼容别名不适用于回转。

**省略 axis 或显式传 null**：回转轴取草图自身的构造中心线，此时草图必须恰含一条 centerline（示例 [examples/turned_part.json](../../examples/turned_part.json)）。**空对象 `{}`、缺 `kind` 的结构（如 `{"entity":"ax"}`）、非轴 kind、缺失 id/label 会在入口被拒绝**：错误信息含字段路径与上述可用示例，且不派发原生作业；`{"entity":"ax"}` 不会被静默猜测为外部轴。原生执行器对同类非法结构保留第二道边界防御，作业以结构化错误结束（含失败阶段与操作序号），不再透出 nlohmann JSON 异常文本。高层工具与 execute_plan 使用同一规范化逻辑，revision 防护保持有效；显式外部轴示例见 [examples/revolve_external_axis.json](../../examples/revolve_external_axis.json)。

## 选择性切除作用域（DEV-081/F08）

多实体零件的 `extrude` 切除可以只作用于指定的一个或多个实体：

| 字段 | 取值 |
| --- | --- |
| `scope.kind` | 只接受 `"bodies"` |
| `scope.body_ids` | 1–100 个实体 ID，取自当前零件的 `creo_inspect_model` → `bodies[].id`；不得重复。接受 32 位正整数及 Creo 初始实体 ID `-5778`（0.35.8，BUG-150）。 |

同一草图切除会作用到 `body_ids` 中的**每个**实体；全量和分页巡检在 `bodies[]` 返回 `cut_scope_id_eligible`，表示原始 `id` 是否满足作用域的格式要求。选择目标时还需核对 `state_name="active"` 和 `material=true`。初始实体在有材料和空体状态下都可能保有 `-5778`，执行器会在目标零件内按该 ID 查找活动实体，并由特征树回读确认实际选中 ID。见 BUG-150。

省略 `scope` 时行为不变，切除对全部实体生效。自 0.38.0（FEAT-075）起，`scope` 同时支持 `depth_type="blind"` 与 `depth_type="through_all"`（含 `positive`、`negative`、`symmetric` 与初始实体 ID `-5778`）。以下组合仍在提交前拒绝，不产生作业：`kind` 不是 `bodies`、空的或重复的实体 ID、非 `cut` 模式、`new_body=true`、`revolve` 带 scope。多实体同孔示例：

```json
{"op": "extrude", "label": "bolt_hole", "sketch": "hole_profile", "mode": "cut",
 "depth_type": "through_all", "direction": "symmetric",
 "scope": {"kind": "bodies", "body_ids": [52, 90]}}
```

切除体积口径说明：拉伸切除实际移除的体积为「扫掠体 ∩ 已有实体材料」，而不是无条件等于「草图面积 × 深度」。若草图平面位于实体外部（空切段）或切削穿过曲面壁面，实测 `material_removed_mm3` 只计真正与材料相交的体积。

多闭环实体拉伸边界：同一草图支持多个**互不相交或嵌套**的闭合轮廓（例如外框套内孔或多个独立岛），但 Creo 实体拉伸内核不接受彼此交叉（`intersecting`）或相切（`tangent`）的闭环。遇到相交/相切拒绝时，请修剪为单一无自交外轮廓，或拆分为多条 `extrude` 增料操作让 Creo 自动并入实体。

成功作业的该操作结果带 `scope_applied`：`requested_body_ids`、`applied_body_ids`（从创建后的特征树回读）、`source`、`query_code`、`non_target_bodies_unchanged`。`non_target_bodies_unchanged` 比较其余实体的面数与包围盒；任一侧查询无法完成时为 `null`，不会填 `true`。回读到的实体与请求不一致或特征中没有该选择时作业失败并回滚，错误码 `F08_SCOPE_RESOLVE_FAILED`；非目标实体发生变化时为 `F08_SCOPE_NON_TARGET_CHANGED`。

本机实机验收（Creo 12.4.0.0）：两实体零件只切 body 52，body 90 的面数与包围盒不变，总体积 39214.6018 mm³（40000 − 250π），保存重载通过。装配内切除、三个以上实体与回读不匹配路径尚未实机验证，见 DEV-081。

## 回转轴回显（revolve_axis）

`revolve` 操作结果带 `revolve_axis` 块（只增不改；旧作业与失败作业没有该块，不补）。字段与语义：

| 字段 | 含义 |
| --- | --- |
| `source` | `explicit`（请求显式轴）/ `internal_centerline`（省略或 null 轴）/ `unknown` |
| `kind` | `datum_axis`（无归属面的基准轴）/ `surface`（轴由几何面解析）/ `section_centerline`（草图内部中心线）/ `unknown`；按实测分类，不按请求文本 |
| `id` | 实际解析 id：基准轴/面轴为模型轴几何项 id（可用于 `{"kind":"axis","id":N}`），内部中心线为草图 section 实体 id；无法判定为 `null` |
| `origin` / `direction` | 只来自实际轴或 section 中心线查询；`frame="model"` 为模型坐标 3 元，`frame="sketch_local"` 为草图 (u,v) 2 元；未知为 `null`，**不回填请求值** |
| `frame` | `model` / `sketch_local` / `null`；实测优先 `model`（能取回转特征自身轴时），`sketch_local` 只是回退 |
| `length_unit` | 与基准轴同形的真实单位查询块（`name`/`query_code`/`scale_to_mm`…），失败为 `null` + 原码 |
| `geometry_known` | 严格布尔；仅当 frame 合法且 origin/direction 都是实测有效向量时为 `true` |
| `query_code` / `resolution` | 产出几何值的查询码与辅助证据（`feature_axis_query_code`、`axis_item_query_code`、`axis_surface_query_code`、`section_centerline_count`、`section_query_code`） |
| `section_centerline_count` | 实测**用户中心线**根数。2026-10-30 修正计数口径：草图构建器必写的两条系统投影参考不再计入（此前一条用户线被计成 3），修复后一条用户线计 1 并给出 id；真实多中心线仍保留 `id=null`，不武断选第一条 |

服务准入仍限一条草图中心线，因此「真实多用户中心线」夹具无法经本服务构造，需外部手工草绘模型；计数口径的验收记录见 FEAT-008。

## 精确 NURBS 草图实体（b_spline，FEAT-066）

Creo 10 的部分闭合 B 样条轮廓会生成切除特征但量测去料为零。允许折线近似时，可在该草图实体显式传入 `"approximation_segments": 21`，取值 2–199。执行器在结点域等参数采样，保留端点，并按 `<name>_0` 等线段名创建草图。回执 `b_spline_approximations` 给出实际采用的段数。段数只规定采样密度，`geometry_deviation` 核查草图相对折线输入的求解偏移。需要控制曲线与折线之间的误差时，请按目标公差选取段数或提供已有误差界的折线。

`spline` 只接收插值点，由 Creo 拟合曲线，无法 1:1 复现 TXT 的次数/节点/权重。
`b_spline` 直接映射 Toolkit `Pro2dBSplinedef`（`PRO_2D_B_SPLINE`，见 SDK
`Pro2dEntdef.h`），把控制点、节点和可选权重按原值写入草图：

```json
{"type": "b_spline", "name": "side_guide", "degree": 3,
 "control_points": [[0, 0], [10, 8], [30, 9], [45, 2], [50, 0]],
 "knots": [0, 0, 0, 0, 0.595088181, 1, 1, 1, 1],
 "weights": [1, 1, 1, 1, 1]}
```

- 坐标是草图局部毫米；`degree` 默认 3，范围 1—10 且必须小于控制点数。
- `knots` 省略时生成 clamped uniform 节点；给出时必须满足
  `len(knots) == len(control_points) + degree + 1`、非降、首尾各 `degree+1`
  个值相等。节点值原样传给 Creo，不做归一化。
- `weights` 省略时按非有理曲线写出；给出时长度等于控制点数且全部大于 0。
- 不支持 `closed`：周期 B 样条需要周期节点，请改用 `spline` 的
  `closed=true`。`dimensioning="coordinates"` 仍只接受
  line/centerline/rectangle/polyline/circle/arc，`b_spline` 走 autodim。
- `b_spline` 会让草图的 `profile` 报告变成 `analysis="partial"`：该报告只展开
  line/arc/circle/rectangle/polyline，`b_spline`/`spline`/`ellipse` 只记入
  `categories.unsupported`，因此 `entity_count`/`contour_count`/
  `closed_contour_count` 是**下界**。两条首末相接的闭合 `b_spline` 可以同时出现
  `profile.entity_count=0` 与 `native_section.entities=2`，这不是内核丢轮廓，也不是
  草图没闭合：判断闭合看 `native_section`（`closed_contours`/`open_ends`）或只读
  `creo_measure_surface_group`。不要用 `profile` 计数否证一次已成功的草图提交。
- `b_spline` 仅支持创建；`update_sketch_geometry` 不能改写其 degree/knots/weights，
  需要变更时重建草图。
- 可用性不依赖 `Probbl.h`；草图实体写入只需要 `Pro2dEntdef.h` 的
  `PRO_2D_B_SPLINE` 定义。

## 关联式特征镜像（`mirror.associative`，FEAT-098）

`mirror`（`v0.110.0+`）支持可选 `associative: true`。它严格避开 `ProMirror.h` 禁用的 `PRO_FEATURE` 挂死路径，在原生回放镜像特征后遍历源/镜像特征及草图活跃尺寸（`ProFeatureDimensionVisit`），并通过 `ProRelset` 逐行校验写入 `<mir_sym> = <src_sym>` 参数关系式，使后续 `creo_set_dimensions` 修改源特征尺寸并再生时镜像侧自动对称随动。

最小合法示例：

```json
{
  "op": "mirror",
  "label": "mir_boss",
  "plane": {"kind": "datum_plane", "axis": "x"},
  "references": [{"kind": "feature", "label": "ext_boss"}],
  "associative": true
}
```

- `associative=false`（默认）保持原有静态计划展开回放语义。
- 不支持 `kind="body"`；请引用特征标签（`{"kind":"feature","label":"..."}`）、曲面特征（`{"kind":"quilt_feature","label":"..."}`）或几何引用。
