# 常用特征与工艺配方索引（features）

基线 0.101.0。覆盖 23 份说明书与 H-845 / 履带等实机复建中高频出现的草图图元、实体特征、阵列、钣金与机械常用件写法。

## 草图高阶图元（Python 侧零歧义展开）

| 图元 `type` | 适用场景 | 关键字段 |
| --- | --- | --- |
| `rounded_rectangle` | 圆角矩形板/盒 | `min`, `max`, `corner_radius` |
| `slot` | 直槽口/腰型孔 | `start`, `end`, `radius` |
| `arc_slot`（0.90.0） | 弧形调节槽（如电机座/夹具） | `center`, `arc_radius`, `start_angle`, `end_angle`, `dir`（`1`/`-1`）, `slot_radius`（`< arc_radius`） |
| `polygon` | 六角头/螺母/多边形凸台 | `center`, `radius`, `sides`, `inscribed`（`true`=外接圆顶点距，`false`=内切圆对边半宽 AF/2）, `rotation_deg` |
| `ellipse` | 椭圆孔/壳体截面 | `center`, `x_radius`, `y_radius`, `rotation_deg` |
| `b_spline` | 过点插值曲线或闭合周期 NURBS | 过点：`through_points`（可选 `start_tangent`/`end_tangent`）；闭合周期（0.106.0）：`periodic=true` + N 个不重复 `control_points` + N+1 断点 `knots`；保持 `dimensioning="auto"` 或 `"coordinates"` |
| `offset` | 轮廓等距/薄壁环 | `distance`, `side`, `source_entities`, `cap_ends`, `keep_original` |

## 实体特征与修改

- **偏移起始拉伸（0.90.0 `start_offset`）**：在 `extrude` 中传 `start_offset`（mm），沿草图平面正法向（`XY:+Z`、`YZ:+X`、`XZ:-Y`、解析平面 `+n`）平移起始平面后再拉伸，等价于 SolidWorks “Offset from sketch plane”，支持与 `direction="symmetric"` 组合。
- **终止条件**：`blind`（可配 `depth2` / `depth2_type`）、`through_all`（仅 cut）、`to_next`、`to_surface`（配 `to_surface_ref`）。
- **薄壁与拔模**：`extrude(thin=t, thin_side="both"|"side_one"|"side_two", draft_angle=deg)`（正值外张、负值内收）；`revolve` 同样支持 `thin`/`thin_side` 与 `angle`/`angle_rad`。**旋转轴首选草图内直接画 `{"type":"centerline","name":"cl","start":[u1,v1],"end":[u2,v2]}` 并省略 `axis`**——在含圆弧/浅弧的草图上使用外部 `axis: {"kind": "sketch_points", "start_mm": [u1, v1], "end_mm": [u2, v2]}` 容易因插入轴点触发草图重求解移位（`REVOLVE_SKETCH_POINTS_DISTORTED`）。**`revolve.direction` 手性注意**：`"positive"` 沿**草图平面 `+normal`** 方向扫掠（而非绕旋转轴右手定则）；在自定义解析平面（如 `normal=[0,-1,0]`）上务必核对 `+normal` 方向，反了改 `"negative"`。
- **加强筋（`rib`）**：开放直线/折线草图 + `rib(sketch=..., thickness=t, side="symmetric"|"positive"|"negative", flip=false)`。
- **孔特征（`hole`）**：
  - 沉头孔：`counterbore={"diameter": D_cb, "depth": h_cb}`
  - 埋头孔：`countersink={"diameter": D_cs, "angle": 90}`
  - 螺纹标准孔：`standard={"series": ..., "size": ..., "thread_depth": ...}`（与 `counterbore`/`countersink` 互斥）
- **抽壳（`shell`）**：`thickness`, `remove_surfaces`, `outward`, `body_id`（多实体）。
- **倒角（`chamfer`）**：`equal_distance`（`size`）、`distance_angle`（`distance` + `angle_deg` + `angle_reference`，0.91.0 起支持 `angle_reference="auto_planar_neighbor"` 及 `sequential` 逐边覆盖）、`d1_d2`（`distance_1` + `distance_2` + `reference_surface`，支持 per-set 与共面分离面消歧）。内凹倒角尺寸大于相邻台阶宽时优先改用 `revolve(mode="add")`（避免 Creo 畸变锥面）。
- **镜像（`mirror`，0.94.0–0.113.0 扩展）**：支持 `extrude`、`revolve`（中心线或 `sketch_points` 轴）、**`sweep`、`helical_sweep`（0.96.0 `BUG-328`）、`axis_pattern` 与 `linear_pattern`（0.113.0 `FEAT-245` 起支持同计划与跨计划/任意偏移平面递归镜像源特征并反射 `direction`/`direction2`）**以及纯 `geometry_selector` 的 `round`/`chamfer`；同计划展开与跨计划持久化镜像回放（`mirror_expanded=true`）均已支持。
- **删除特征清理空体（0.94.0 `BUG-324`）**：`feature_state(action="delete")` 默认 `clean_orphan_bodies=true`，删除特征并再生后自动回收 `without_material` 孤立空体（至少保留 1 个实体 body），并在回执中返回 `cleaned_orphan_body_count` / `cleaned_orphan_body_ids`。
- **近零长度退化线段自动清理（0.94.0 `FEAT-197`）**：导入的草图（如 TXT P17 n5 的 0.000175 mm 退化段）在默认 `report` / `snap_endpoints=true` 模式下自动剔除 `<= 1e-3 mm`（或 `repair_degenerate_segments=true` 下 `<= 0.01 mm`）的退化微线段并桥接邻边端点，同时输出 `DEGENERATE_SEGMENT_REMOVED` 告警。

## 阵列选型

| 需求 | 推荐操作 | 关键参数 |
| --- | --- | --- |
| 圆周特征阵列 | `axis_pattern` | **0.90.0 支持 `full_circle=true` 或 `total_angle_deg`**（自动算 `increment_deg`）；引用独立 `datum_axis` 自动前置重排；不支持圆角/倒角作 leader |
| 1D/2D 线性特征阵列 | `linear_pattern` | `direction`/`spacing`/`count` + 可选 `direction2`/`spacing2`/`count2` + `skip_instances` |
| 沿 2D 路径切向/径向阵列（履带窗口/分切/防滑凸台） | `curve_array_extrude` | `path_points`（2–2000 点折线弧长等分）, `closed`, `count`/`spacing`, `align_tangent`, `batch_mode`, `plane_mode="planar"\|"radial"`, `radial_side`, `radial_offset`, `station_profiles`, `draft_angle`, `skip_instances`（1-based） |
| 多实体拷贝阵列 | `body_pattern` | `body_id`, `mode="circular"|"linear"`（展开为 `geometry_transform(keep_original=true)`） |
| 装配组件阵列 | `assembly_pattern` | **0.90.0 SO(3) 精确旋转合成**、`rotation_matrix` 保留、`full_circle`/`total_angle_deg`/`skip_instances` |

### `curve_array_extrude` 详细口径（0.101.0 / `FEAT-217`）

- **路径采样上限与语义**：`path_points` 接受 **2–2000 个 `[x, y]` mm 点**（0.100.0 及更早上限为 500 点），内核按**折线弧长等分**采样站位；若上游曲线采样超 2000 点，先在本地按曲率/弦高重采样。`closed=true` 自动首尾闭合并将整周长等分为 `count` 段（不重复起点）。
- **平面模式（`plane_mode="planar"`，默认）局部坐标系与批处理**：
  - 轮廓 `(x, y)` 原点在站心路径点，**`+x` 沿路径切向、`+y` 沿切向左法向 `(-t_y, t_x)`**（例如 XY 平面底直段切向 `+X` 时，`+y = +Y` 指向闭环内侧）。
  - `batch_mode` 默认 `"auto"`：当 `mode="cut"` 且各站 2D 轮廓包围盒互不重叠时，自动合并为 **1 张多轮廓草图 + 1 次 `extrude`**（2 个 op，避免 63 站展开为 126 个 op 导致特征树与耗时线性膨胀）；传 `batch_mode="single_sketch"` 可强制单草图（`add`/`cut` 均可），传 `batch_mode="per_instance"` 强制逐站独立 `sketch`+`extrude`。
- **径向/法向平面模式（`plane_mode="radial"`，履带胎面凸台/履齿/防滑块）**：
  - 每站在路径站心处自动构造垂直路径切向的右手解析平面 `{origin, normal, u_axis, v_axis}`：`normal` 沿 `radial_side`（`"outer"`/`"inner"` 对闭合路径自动按带符号面积判绕向，也支持显式 `"left"`/`"right"`），`origin = P + radial_offset * normal`，`v_axis` 沿基面法向（XY 路径即 `[0,0,1]` 带宽方向），`u_axis` 沿 `±tangent`（满足 `u × v = normal`）。
  - 支持 `draft_angle`（如 `direction="negative", draft_angle=25` 向带体拔模）与 `station_profiles`（周期交替多组站型，如 `[甲型轮廓列表, 乙型轮廓列表]`，一次 op 声明交错胎面阵列，无需手算 30 组解析平面）。
- **与 `sweep` 选型边界**：沿路径连续等截面扫出主体（如履带带体、管件）用 `sweep`；沿路径在离散站位切窗口/节距槽或做径向带拔模凸台阵列用 `curve_array_extrude`。

## 钣金与典型机械件边界

- **钣金标准链**：`creo_new_sheetmetal(template="native_planar")` → `sheetmetal_planar_wall` → `sheetmetal_flange`（含 `bend_outside`、`y_factor`、`auto_relief`、`miter_cuts`、`relief`、`corner_relief`；可用 `creo_capabilities(keyword="sheetmetal_flange")` 直接看展开的 `nested_fields`；无需斜接/释放时省略 `miter_cuts` 或传 `null` 并设 `relief={"type":"none"}`、`auto_relief=false`）→ `sheetmetal_bend` / `sheetmetal_corner_relief` / `sheetmetal_rip` → 孔槽切除 → `sheetmetal_flat_pattern` / `sheetmetal_bend_back`。
- **180° 闭合卷边（Hem）**：Creo 原生 `hem` 不可用期间，直接读取配方 `creo_get_recipe("sheetmetal_closed_hem")` 按“基板 + 4 条独立 `new_body=true` 卷边体 + 45° 梯形棱柱 `intersect` 斜接裁切 + `union` 并集”实体等效方案构建。
- **冲压成形（百叶窗/凸包/铰链成形）**：Creo Toolkit 无原生直接创建 API；遇到配电箱/机箱百叶窗等需在交付中声明，并用切口+薄壁凸台/折边近似或等待参考 UDF。
- **齿轮/花键**：若规格书给出完整齿形坐标直接用闭合 `polyline`/`b_spline` 拉伸；若仅给出模数/齿数/压力角，在本地生成渐开线采样点（控制单草图或单齿 `extrude` + `axis_pattern(full_circle=true, count=Z)`）。
- **弹簧与真实 3D 螺纹**：见配方 `creo_get_recipe("helical_spring_and_fastener")` 与 [sweep.md](sweep.md)。
- **O 型圈/密封槽**：用矩形/槽形截面的 `revolve(mode="cut")`（注意轴线边保持单条直线）。
