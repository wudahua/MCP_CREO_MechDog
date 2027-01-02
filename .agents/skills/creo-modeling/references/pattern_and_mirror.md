# Extrude Depth, Patterns, Mirrors & Tree Simplification

基线版本：**0.154.1**。本文件沉淀拉伸深度选项、镜像依赖风险、径向/几何/表/均布阵列与特征树简化规则，统一采用 `Pitfall-XX` / `Pattern-XX` 四段式。

## [Pitfall-01] 拉伸「到下一个（`to_next`）」的边界与误用
- **触发场景**：需将拉伸特征终止于既有实体的首个交截曲面，而不想写死盲深值。
- **反模式（禁止）**：
  - 把**基准平面**当作 `to_next` 终止面（基准平面不能被自动识别为 `to_next` 截至面）。
  - 拉伸**长料（`add`）**时让草图轮廓超出目标终止面的边界投影（轮廓必须完全落在终止面边界内，否则无法封闭截断）。
  - 对**曲面面组拉伸（`mode="surface"`）**使用 `to_next`（不支持）。
  - 误以为长料与减料（`cut`）自动匹配的是同一个“下一个面”（二者判定方向与首个实体面交截语义不同，减料会穿过当前封闭壁直至匹配首个贯穿终止面）。
- **推荐模式**：
  - 仅在“实体长料/减料 + 轮廓完全落入首个实体终止面内”时使用 `to_next`。
  - 终止目标是**基准平面、指定曲面、面组**时，改用 `to_surface`（配合 `to_surface_ref`）。
- **MCP 边界与策略**：
  - `schemas/solid.py` 中 `ExtrudeOp.depth_type` 支持 `"blind" | "through_all" | "to_next" | "to_surface"`（`depth2_type` 支持 `"blind" | "to_next" | "to_surface"`）；**无** `"to_reference"` 枚举值，也**无** Creo GUI“到参考 → 偏移 / 平移”独立子选项参数。
  - `to_next` 与 `direction="symmetric"` 互斥；仅适用于 `mode="add"|"cut"` 实体拉伸。需要“到曲面并偏移/平移”时，先建偏置 `datum_plane` / `surface_offset` 再 `to_surface`，或直接算精确 `blind` 深度。

## [Pitfall-02] 镜像「部分从属（Partial Dependent）」的隐形断链风险
- **触发场景**：对特征（尤其是**阵列特征**）执行镜像后，在后续改型中修改源特征尺寸、阵列参数或终止深度类型，发现镜像侧不同步更新。
- **反模式（禁止）**：
  - 默认以为所有镜像都是“完全从属（源动则影必动）”。当镜像对象本身是**阵列特征**时，Creo 仅允许**部分从属**（仅尺寸与注释细节从属），由此带来三类隐形风险：
    1. 删除源阵列时，镜像特征**不会同步删除**且无常规子项删除告警；
    2. 修改源阵列尺寸/实例数时，镜像特征**不会自动更新**；
    3. 修改源特征深度截止方式（如盲孔改贯通）时，镜像特征**不会自动跟随**。
- **推荐模式**：改型或删除源特征后，必须显式核对镜像侧几何、孔数、体积与深度是否同步；高一致性对称件优先在计划层面用“源特征 + 显式对称重建 / 关联参数”管控，并在验收时核对两侧对称特征计数与 `center_of_gravity_mm`。
- **MCP 边界与策略**：
  - `mirror` op 支持 `associative=true`（默认 `false`）：开启时将镜像侧驱动尺寸通过原生 Creo 参数关系绑定到源特征，改源尺寸再生后可联动更新。
  - 但 `mirror`（包括展开重放 `mirror_expanded=true`、`feature_level_mirror=false`）**无**原生 `partial_dependent` 开关；因 PTC `ProMirror.h` SDK 禁止将 `PRO_FEATURE` 传给原生镜像接口，特征级镜像默认按显式特征展开重放（若需保留原生 Mirror 树节点，请使用单主体整件 `mirror(references=[{"kind":"part"}])`）。对“源特征深度类型变更/删除”，仍应在修订计划时同步重新生成镜像侧，并用体积/质心验收。

## [Pitfall-03] 径向/刻度阵列因草绘求解多解导致端点跨圆心翻转
- **触发场景**：制作钟表刻度、表盘分度线、径向加强筋等沿圆周分布且端点落在构造圆上的特征阵列，部分实例的短/长刻度内端点突然跳到圆心另一侧、穿过圆心连到表盘对面。
- **反模式（禁止）**：仅用“构造圆直径 + 线段两端落在圆上”约束径向线段就做尺寸阵列——半径/长度尺寸**只约束距离，不约束端点在圆心的哪一侧**；成员带变化尺寸重求解草绘时，迭代求解器可能收敛到另一侧对称解。
- **推荐模式**（三选一锁死唯一解）：
  1. 补一条从刻度线延伸并约束重合于圆心的构造线（锁定共线方向）；
  2. 给线段两个端点**分别**标注角度尺寸并约束为同一角度值（锁死极角方位）；
  3. 用显式线性定位/相对角度坐标替代浮动构造圆约束。
- **MCP 边界与策略**：
  - 调用端优先使用 **`axis_pattern`（配 `full_circle=true` 或 `total_angle_deg`）** 或 **`curve_array_extrude`（`plane_mode="planar"|"radial"`）**——底层刚体复制/显式解析坐标生成，从根源消除每个成员重解浮动草绘带来的跨圆心翻向。
  - 若确需使用 `dimension_pattern`，必须先用 `dimensioning="coordinates"` 或补充唯一方位约束并逐例核对包络/预览。

## [Pitfall-04] 几何阵列（Geometry Pattern）不支持下游装配参考阵列
- **触发场景**：零件中存在大量分散特征，为加速再生将它们做“几何阵列”，随后在装配体中试图以该阵列为参考自动装配紧固件（参考阵列）。
- **反模式（禁止）**：将后续**需要被其他零件/装配用于参考阵列**的特征做成几何阵列——几何阵列仅复制几何曲面而不复制特征数据，虽然再生快且无需提前打组，但**不支持作为下游装配参考阵列的源**。
- **推荐模式**：
  - 将来要驱动装配紧固件/孔位参考阵列 → 用**普通特征阵列**；
  - 仅用于零件内部外观/散热筋/孔群且不作下游参考阵列源 → 可用几何阵列提速。
  - **表阵列限制**：Creo 中几何阵列无法直接以“表阵列”创建；必须先建方向阵列或轴阵列，再编辑切换为表阵列，以实现不等距批量排布。
- **MCP 边界与策略**：
  - **Fail-Closed**：`schemas/pattern.py` 当前**无** `geometry_pattern` 开关及 `table_pattern` op（已支持的原生阵列 op 为：`axis_pattern`、`linear_pattern`、`curve_pattern`［支持 `regen_method="general"|"varying"|"identical"`］、`dimension_pattern`、`body_pattern`、`curve_array_extrude`、`assembly_pattern`）。
  - 需要**不等距表格式排布**（如可变节距散热筋/槽）时，离线 Python 生成坐标列表后用 `curve_array_extrude`（配 `skip_instances` / 显式站位）或在单次 `creo_execute_plan` 中批量提交对应位置特征；装配端使用 `assembly_pattern` + SO(3) 位姿数组。

## [Pattern-01] 均布元素关系驱动阵列（边界与取整公式）
- **场景**：如楼梯踏板、等距隔板、孔排等均布结构，需随总跨度 `DISTANCE` 和允许最大间距 `HS_MAX` 自动计算数量与实际均布间距，且顶/底端可选保留（`TOP_FLAG`, `BOTTOM_FLAG ∈ {0, 1}`）。
- **核心公式**：
  - 两端都有（`TOP=1, BOTTOM=1`）：
    - `N = ceil(DISTANCE / HS_MAX) + 1`（向上取整确保实际间距 ≤ `HS_MAX`，含首尾加 1）
    - `spacing = DISTANCE / (N - 1)`（总跨度除以**间隔数 `N - 1`**，切勿除以 `N`）
    - `start_offset = 0`
  - 仅保留一端或两端都不留时，按相同“先向上取整求间隔数，再按端偏移与实际件数扣减”推导。
- **MCP 落地策略**：
  - 可用 `set_relations` 写入简单算术关系（支持 `ceil`/`floor`/`abs`/`sin`/`cos`/`mod`/`min`/`max` 等），或直接在离线 Python 算好精确整数 `count` 与 `spacing` 后传给 `linear_pattern` / `axis_pattern` / `curve_array_extrude`（注意 `set_relations` schema 仅接受**单行简单算术赋值**，**不支持 `IF...ENDIF` 分支语句**，条件分支必须在离线 Python 算完）。

## [Pattern-02] 内嵌特征（Embedded）与特征树精简
- **场景**：大量重复特征（如台阶/翼片/凸台阵列）每个都依赖一个独立偏移基准面时，特征树会迅速膨胀。
- **工程做法**：在 GUI 中可将辅助基准面与主特征预先“打组”或将基准面作为**内嵌特征**拖入拉伸内部后再阵列，显著压缩特征树顶层节点数。
- **MCP 落地策略**：
  - 对偏移平面拉伸，优先直接传 `extrude.start_offset`（0.90.0+），**省去独立的偏移 `datum_plane` 特征**；
  - 对多特征组合阵列或需收拢树层级时，使用 `feature_group`（`include_support_planes=true`）将特征与支撑面打组；
  - 对沿路径重复的切割/凸台，优先用 `curve_array_extrude(batch_mode="auto"|"single_sketch")`，将数十站合并为 1 张多轮廓草图 + 1 次 `extrude`，特征树与再生耗时同步大幅压缩。
