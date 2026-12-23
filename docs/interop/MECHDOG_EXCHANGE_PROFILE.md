# MechDog 交换 Profile 规范（MECHDOG_EXCHANGE_PROFILE）

> **Copyright (c) 2026 MechDog Project Contributors**  
> **License**: MIT  
> **Profile Version**: `1.0.0`  
> **Initial Accepted IR `schema_version` Allowlist**: `{"0.8.0-mechdog-draft"}`  
> **Status**: M0 冻结初稿（可作为离线校验器与确定性编译器的实现依据）

---

## 1. 范围、版权声明与失败关闭原则

### 1.1 文档定位

本规范定义「SolidWorks ↔ Creo 双向特征级互转」的公共数据契约约束。它不另起新格式名称，而是直接以米/弧度特征图（Feature Graph IR）的公开互操作语义为基础，追加跨软件交换所需的严格约束（称为 **MechDog 交换 profile**），用于解决以下三类问题：

1. **收紧可选字段**：将单一 CAD 内可省的草图局部坐标系、版本字段等收紧为跨内核必填项。
2. **锁定几何语义**：明确长度、角度、右手坐标系、装配变换矩阵、草图图元参数、循环阵列角度等唯一口径。
3. **统一失败行为**：明确版本白名单、锚点有效性、引用闭合以及 GAP 错误码。

### 1.2 许可证隔离（G9）

本规范完全基于互操作数据语义独立撰写，自有版权并按 **MIT** 许可发布。任何实现本规范的校验器或编译器（例如 MIT 许可的 Creo 侧编译器）：

- **严禁**复制、改写或逐字搬运 AGPL-3.0 仓库的源码、注释、校验报错文本或 JSON Schema 文件。
- 跨仓库一致性通过公共契约样例集验证：同一批样例 JSON 在隔离进程中分别通过源端校验器与本规范校验器。

### 1.3 失败关闭与全量诊断（Fail-Closed, G7）

实现本规范的校验器必须遵守：

- **单遍全量收集**：不得在遇到第一个错误时立即中止；必须遍历完整文档和全部节点，一次性收集全部结构错误（`error`）、警告（`warning`）与能力缺口（`gap`）。
- **整件拒收**：存在任一 `error` 或 `gap` 时，整份图拒收，**零 CAD 调用**，禁止跳过缺口节点继续建模或保存半成品。
- **不猜参数**：校验器与编译器不得为提高通过率而静默猜测缺失坐标、缺失半径、缺失基准或方向符号。

---

## 2. 根对象与版本治理（D16）

### 2.1 根对象必填与可选字段

| 字段 | 必填 | 约束 | 违例错误码 |
| --- | --- | --- | --- |
| `schema_version` | 是 | 非空字符串，且必须属于 §2.2 定义的允许集合（初始 `{"0.8.0-mechdog-draft"}`） | `MISSING_SCHEMA_VERSION` / `UNSUPPORTED_SCHEMA_VERSION` |
| `units` | 是 | 恒为字符串 `"meters"` | `INVALID_UNITS` |
| `nodes` | 是 | 非空数组，按特征树顺序排列（顺序即建模时序） | `MISSING_OR_EMPTY_NODES` |
| `require_sketch_frame` | 否 | 无论根对象是否填写或填何值，本 profile 下恒视为 `true` | — |
| `profile_version` | 否 | 声明遵循的 profile 版本号（语义化版本字符串）；缺省按初始版本 `"1.0.0"` 解释 | `INVALID_PROFILE_VERSION` |
| `auto_generated` | 否 | 审计字段（布尔），原样透传 | — |
| `status` | 否 | 审计字段（如 `"verified"` / `"unverified"` / `"partial_graph"`）。`"unverified"` 允许执行，最终结论仅看几何对比；若含任一 `approximated` 节点，结论最高只能封顶为 `approximated_geometry` | — |
| `material` | 否 | 仅零件图允许：`{"name": <非空字符串>, "library"?: <字符串>}`；装配图出现时拒收 | `INVALID_MATERIAL` / `MATERIAL_IN_ASSEMBLY` |
| `prefer_plane` | 否 | 布尔值，若存在则必须为 `bool` | `INVALID_FIELD_TYPE` |

### 2.2 词表隔离与装配节点顺序

32 种合法节点类型划分为两个互斥词表（完整清单见 `src/creo_mechdog/contracts/mapping_matrix.json`）：

- **零件词表（30 种）**：`box`, `sketch`, `sketch_3d`, `helix`, `extrude`, `revolve`, `sweep`, `rib`, `hole`, `fillet`, `chamfer`, `shell`, `loft`, `linear_pattern`, `circular_pattern`, `curve_pattern`, `sheet_metal`, `sketched_bend`, `mirror`, `edge_flange`, `hem`, `surface_extrude`, `surface_loft`, `surface_planar`, `knit_surface`, `thicken`, `mirror_body`, `combine`, `trim_surface`, `move_copy_body`。
- **装配词表（2 种）**：`component`, `mate`。

硬约束：

1. 同一张图中不得混用零件词表与装配词表节点（`MIXED_VOCABULARY`）。装配体通过 `component` 引用独立零件文件或子装配件，不得内联混入零件特征。
2. 装配图中所有 `component` 节点必须排在所有 `mate` 节点之前（`COMPONENT_AFTER_MATE`）。

### 2.3 `schema_version` 白名单与递增约定（D16）

当前源端结构校验器暂不校验 `schema_version` 字段值，因此**本 profile 校验器是 `schema_version` 的唯一权威守门人**。

- **初始允许集合**：`ALLOWED_SCHEMA_VERSIONS = {"0.8.0-mechdog-draft"}`。缺失或不在集合内的取值一律离线拒收，零 CAD 调用。
- **递增规则（SemVer 风格，两仓同步）**：
  1. **主版本（Major）**：破坏性字段结构或语义变更（如重命名字段、改变单位、移除 `-mechdog-draft` 正式定稿至 `1.0.0`），目标端校验器必须在更新实现与契约样例后再把新版本加入白名单。
  2. **次版本（Minor）**：向后兼容的词表扩展（如未来按 D10 新增 `draft` 节点）或新增可选字段。
  3. **profile 版本（`profile_version`）**：仅收紧交换约束、不改线上字段语义时递增 `profile_version`（初始 `"1.0.0"`），并附迁移说明。
- **变更门禁**：任何版本串变更或新增允许值，必须同步跑通跨仓契约样例测试。

---

## 3. 单位、坐标系与角度规则

### 3.1 数值合法性

- 所有数值字段必须为有限实数（拒绝 `bool`、`NaN`、`+Inf`、`-Inf`；错误码 `INVALID_NUMBER`）。
- 长度单位恒为**米（m）**。目标端若使用毫米（如 Creo 内部编译阶段），仅在边界转换层统一乘以 `1000.0`。

### 3.2 角度规则（关键例外显式写死）

本 profile 采用以下唯一角度口径，无例外：

- **默认规则**：除 `circular_pattern.angle_deg` 外，**全部角度字段均为弧度（rad）**。目标端需度数时仅在边界转换层做 `math.degrees(...)`。
- **唯一度数例外（D9）**：`circular_pattern.angle_deg` 为**度数（deg）**，取值范围 `(0, 360]`。

显式枚举：

| 节点类型 | 字段 | 单位 | 取值约束 |
| --- | --- | --- | --- |
| `circular_pattern` | `angle_deg` | **度（deg）** | `0 < angle_deg <= 360` |
| `revolve` | `angle`, `angle2` | 弧度（rad） | `> 0`（省略 `angle` 表示整圈 `2*pi`） |
| `extrude` | `draft_angle` | 弧度（rad） | `0 <= draft_angle < pi/2` |
| `chamfer` | `angle` | 弧度（rad） | `> 0`（`distance_angle` 省略表示 `pi/4`） |
| `sketched_bend` | `angle` | 弧度（rad） | `> 0`（省略表示 `pi/2`） |
| `edge_flange` | `angle` | 弧度（rad） | `> 0`（省略表示 `pi/2`） |
| `hem` | `angle` | 弧度（rad） | `> 0` |
| `helix` | `start_angle` | 弧度（rad） | 任意有限实数 |
| `helix` | `taper_angle` | 弧度（rad） | `>= 0` |
| `mate` (`mate_type="angle"`) | `value` | 弧度（rad） | 任意有限实数 |
| `move_copy_body` | `rotate` | 弧度（rad） | 3 元有限向量（欧拉角顺序见 D7，M2 实测冻结） |

### 3.3 坐标系与草图 `frame` 必填正交性（D4）

- 全部坐标采用**右手笛卡尔坐标系**。零件内节点使用零件局部坐标；装配 `mate` 锚点使用各自组件局部坐标。
- **每个 `sketch` 节点必须提供 `frame`**（优先放在 `node.frame`；兼容放在 `node.ref.frame`，两者同时存在时以 `node.frame` 为准）。缺失则报 `MISSING_SKETCH_FRAME`。
- `frame` 结构：

```json
{
  "origin": [ox, oy, oz],
  "xdir": [xx, xy, xz],
  "ydir": [yx, yy, yz]
}
```

- **正交与单位长度检验**（错误码 `INVALID_SKETCH_FRAME`）：
  1. `origin`、`xdir`、`ydir` 均必须是长度为 3 的有限实数数组。
  2. `| ||xdir|| - 1.0 | <= 1e-6`。
  3. `| ||ydir|| - 1.0 | <= 1e-6`。
  4. `| dot(xdir, ydir) | <= 1e-6`。
  5. 法向由右手定则派生：`normal = xdir × ydir`（无需额外存储，确保与 `xdir`/`ydir` 严格正交）。
- **D4 权威性决议**：`sketch.frame` 是草图平面与 2D `(u, v)` 坐标解释的**唯一权威来源**。`ref.datum` / `ref.offset` / `ref.face` 仅作审计与人类可读提示；若两者不一致，发出 warning，并以 `frame` 为准，不得靠 `"front"`/`"top"`/`"right"` 名称猜测轴向。
- **边界映射**：映射至 Creo 时直接生成解析平面 `plane = {"origin": origin * 1000, "u_axis": xdir, "v_axis": ydir}`。

### 3.4 装配实例位姿 `component.transform`（D5）

- `component.transform` 为长度 **13** 的有限实数数组：
  `[r00, r01, r02, r10, r11, r12, r20, r21, r22, tx, ty, tz, scale]`。
- **变换语义（D5 已源码确认）**：默认 `rotation_order = "row_major"`，满足 `P_parent = R · P_local + T`，其中 `R` 为 3×3 行主序矩阵（其**列**为局部基向量在父系中的方向），`[tx, ty, tz]` 为米制平移，`scale` 为比例因子（常规刚体为 `1.0`）。仅当旧节点显式标记 `"rotation_order": "column_major"` 时，才需先对 `R` 转置。
- **正交与手性校验**（错误码 `INVALID_TRANSFORM`）：
  - `R^T · R` 必须逼近单位矩阵 `I`（逐元素误差 `<= 1e-5`）。
  - `det(R)` 必须逼近 `+1.0`（`|det(R) - 1.0| <= 1e-5`）。严禁静默翻转 `det = -1` 的镜像矩阵。
  - `scale` 必须为正有限数（通常 `== 1.0`）。
- **边界映射**：与 Creo `assemble_component(placement="fixed")` 的 `rotation_convention="column"` / `transform_13`（配合米制标记）直接同构。

### 3.5 循环阵列语义（D9）

- `circular_pattern` 必填字段：
  - 引用目标：`feature`（单种子）、`features`（多种子）或 `bodies` 三选一互斥；
  - `axis`: `{"datums": [d1, d2]}`，两个**互异**的规范基准面名（取值自 `{"front", "top", "right"}`）；
  - `count`: 整数且 `>= 2`（含种子实例）；
  - `angle_deg`: **度数**，满足 `0 < angle_deg <= 360`；
  - `equal_spacing`: 可选布尔。
- **边界映射至 Creo `axis_pattern`**：
  - `equal_spacing=true` 且 `angle_deg == 360` → `full_circle = true`（每步 `360 / count`）；
  - `equal_spacing=true` 且 `angle_deg < 360` → `total_angle_deg = angle_deg`（每步 `angle_deg / (count - 1)`）；
  - `equal_spacing=false` → `increment_deg = angle_deg`。

---

## 4. 节点标识与后向引用闭合

### 4.1 节点 `id` 规则

- 每个节点必须提供字符串 `id`，匹配正则：

  ```regex
  ^[a-z][a-z0-9_]{0,27}$
  ```

  （小写字母开头，仅含小写字母、数字与下划线，总长 1–28 字符；同时满足两端命名与日志归因约束。）
- `id` 在整张图的 `nodes[]` 中必须唯一。
- 不合法报 `INVALID_NODE_ID`，重复报 `DUPLICATE_NODE_ID`。**严禁**校验器或编译器静默改名。

### 4.2 零件逻辑键与文件名

- 跨软件交换包中零件逻辑键 `part_key` 遵循小写字母/数字/下划线（1–31 字符），与源文件名（如含 Unicode 字符）的映射由包 `manifest.json` 维护。

### 4.3 后向引用闭合

- 任意节点引用其他节点时，目标 `id` **必须在当前节点之前已声明**（严格满足 `target_index < current_index`），从结构上天然杜绝前向引用与循环引用。
  - 未出现或出现在当前节点之后：报 `FORWARD_OR_UNKNOWN_REF`。
  - 目标节点类型不符合引用角色：报 `INVALID_REF_TYPE`。
- **紧邻草图消费约束**（错误码 `SKETCH_NOT_PRECEDING`）：以下节点消费“当前活跃草图”，其 `sketch` 引用的节点必须就是紧邻的前一个节点（`nodes[pos - 1]`）：
  - `extrude`
  - `revolve`
  - `rib`
  - `helix`
  - `sweep`（未提供 `circular_diameter` 时）
  - `sheet_metal`
  - `sketched_bend`
  - `surface_extrude`
- **常见引用字段生产者约束**：
  - `sweep.path`: 必须指向更早的 `sketch` / `sketch_3d` / `helix`，且不得与 `sweep.sketch` 相同。
  - `loft.profiles` / `surface_loft.profiles`: ≥2 个更早的 `sketch`。
  - `surface_planar.sketch`: 更早的 `sketch`（不必紧邻）。
  - `linear_pattern.feature` / `circular_pattern.feature(s)` / `curve_pattern.feature(s)` / `mirror.features`: 更早的特征生成节点（`FEATURE_PRODUCERS`）。
  - `curve_pattern.curve`: 更早的 `sketch` / `sketch_3d` / `helix`。
  - `knit_surface.surfaces` / `thicken.surface`: 更早的曲面生成节点（`SURFACE_PRODUCERS`）。
  - `combine.main_body` / `combine.tool_bodies` / `mirror_body.bodies` / `move_copy_body.bodies`: 更早的实体或曲面生成节点（且 `tool_bodies` 不得包含 `main_body`）。
  - `mate.sides[].component`: 更早的 `component` 节点 id、`"<earlier_component_id>/<child_name>"` 或 `"@assembly"`。

---

## 5. 几何锚点与禁止 `[0,0,0]` 假锚点规则

### 5.1 锚点类型

- **面锚点类型**：`plane`, `cylinder`, `cone`, `sphere`, `datum_plane`, `swept_surface`, `set`, `origin`。
- **边锚点类型**：`line`, `circle`。
- 推荐的可移植锚点属性：`near`（米制 3D 采样点）、`kind`、`dir`（单位法向或轴向）、`radius`（正米）、`length`（正米）、`adjacent_normals`、`source_state`（如 `"after:n12"`）、`anchor_source`（`final` / `virtual_sharp` / `history_sample`）。
- **内核依赖提示**：`face_index`、`edge_index`、`edge_indices` 仅在同内核同拓扑顺序下有效，跨内核交换优先使用几何锚点 `near` + 附加特征过滤。

### 5.2 禁止 `[0,0,0]` 假锚点（`FAKE_ZERO_ANCHOR`）

在几何锚点中，`[0.0, 0.0, 0.0]` 常是未解析成功时落下的默认占位值，极易在目标内核误命中错误边/面。本 profile 强制规定：

- 任意几何锚点坐标 `near`（以及 `region_anchors[].center` / `region_anchors[].near`）若满足 `||p|| <= 1e-12`（米），**一律离线拒收**并报 `FAKE_ZERO_ANCHOR`，除非该锚点对象**显式携带 `"origin_anchor_verified": true`**（声明该几何特征真实经过原点且已人工或工具核验）。
- **推荐做法**：源端采样边或面锚点时优先取非原点的内部采样点（如边中点偏移、面重心偏移）。

### 5.3 未解析锚点显式拒收（`ANCHOR_UNRESOLVED`）

- 任意节点或锚点对象带有 `"anchor_unresolved": true` 时，校验器必须将该节点判为 `GAP` / 报错 `ANCHOR_UNRESOLVED`，并在诊断信息中提示重新采样或由 AI 补图。
- 严禁源端静默省略解析失败的边/面锚点或用 `[0,0,0]` 代替。

### 5.4 必须执行反假锚点与未解析检查的路径清单

- `fillet.edges[]`、`fillet.edge_conditions.near`、`fillet.edge_conditions.face.near`、`fillet.face_sets[][]`
- `chamfer.edges[]`、`chamfer.edge_conditions.near`、`chamfer.edge_conditions.face.near`
- `shell.remove_faces[]`（对象形态时）
- `extrude.up_to.face.near`、`extrude.region_anchors[].center` / `.near`
- `sketch.ref.face.near`、`box.ref.face.near`
- `hole.on.face.near`
- `mirror.plane.face.near`
- `sketched_bend.fixed.near`
- `edge_flange.edge.near`、`edge_flange.edges[].near`
- `hem.edges[].near`
- `mate.sides[].anchor.near`

---

## 6. 草图轮廓图元规范（D1 / D2 / D3 / D18）

### 6.1 2D 草图图元（10 种）

所有 2D 图元可选布尔字段 `construction`（构造线标志）。

| `kind` | 必填字段（米制） | 可选字段 | 跨软件语义与边界规则 |
| --- | --- | --- | --- |
| `rectangle` | `width > 0`, `height > 0` | `cx=0`, `cy=0` | **D1 已确认**：唯一合法写法为**中心 + 宽高** |
| `circle` | `diameter > 0` | `cx=0`, `cy=0` | 双校验线上必须给 `diameter`；目标端按需换算半径 |
| `line` | `x1, y1, x2, y2` | `construction` | 2D 直线段 |
| `arc` | `cx, cy, x1, y1, x2, y2, dir` | `construction` | `dir` 仅限 `1`（CCW）或 `-1`（CW）；编译端按源 `(u,v)` 求真实中点转三点弧，禁止按文字猜旋向 |
| `arc_3point` | `x1, y1, xm, ym, x2, y2` | `construction` | 跨软件首选圆弧表达 |
| `slot` | `x1, y1, x2, y2, width > 0` | `construction` | **D2 已确认**：两圆心 + 总宽；无原生槽口原语的目标端展开为 2 直线 + 2 半圆弧（端点焊接上限 `0.01 mm`） |
| `slot_arc` | `x1, y1, xm, ym, x2, y2, width > 0` | `construction` | **D2 已确认**：三点中线弧 + 总宽；展开规则同 `slot` |
| `ellipse` | `cx, cy, x1, y1, x2, y2` | `construction` | **D3 已确认**：中心 + 长轴端点 `(x1,y1)` + 短轴端点 `(x2,y2)`；可无损解析转换为 `(center, x_radius, y_radius, rotation_deg)` |
| `spline` | 见 **D18** | `closed`, `control_points`, `knots`, `degree`, `construction` | **D18 已确认**：显式区分精确 NURBS 与插值点两种表达（详见 §6.2） |
| `point` | `x, y` | `construction` | 2D 参考点 |

### 6.2 样条双形态约定（D18）

`spline` 图元支持两种互不混淆的数学表达：

1. **精确 NURBS 形态（目标端无损首选）**：同时提供 `control_points`（2D 控制点数组）、`knots`（非递减节点矢量）与 `degree`（正整数阶数）。目标端（如 Creo `BSpline`）直通原生控制点/节点定义。
2. **插值点形态（兼容双校验基线）**：提供平坦数组 `points = [x1, y1, x2, y2, ...]`（偶数长度且 `>= 4`，至少 2 个点）。

互操作规则：

- 严禁把控制点塞入 `points` 或把插值点塞入 `control_points`。
- 若需要同时通过尚未升级的源端校验器与实现无损 NURBS 传输，可同时提供两种形态；目标端编译器检测到完整 NURBS 三元组时**优先采用精确 NURBS**。
- `closed: true` 的周期闭合样条在 v1 标记为 `GAP` 或近似（最高判 `approximated_geometry`）。

### 6.3 3D 草图图元（4 种）

`sketch_3d.profile[]` 仅允许 `line`（`x1,y1,z1,x2,y2,z2`）、`spline`（平坦 `points` 长度 `>= 6` 且为 3 的倍数）、`arc_3point`（`x1,y1,z1,x2,y2,z2,xm,ym,zm`）、`point`（`x,y,z`）。

### 6.4 封闭性与微缝焊接上限

- 进入实体拉伸的轮廓不得自相交。
- 跨内核微缝焊接上限为 `0.01 mm`（`1e-5 m`）；超限必须报错拒收，不得强行吸合。

---

## 7. `.analysis.json` 基准提取规范（D17）

当离线编译器或验收器直接读取源端导出的 `.analysis.json` 时，按以下固定路径取值：

| 逻辑内容 | JSON 路径 | 单位与口径说明 | 已知待补元数据（S3） |
| --- | --- | --- | --- |
| 特征图（IR） | `artifact["ir"]` | 本规范定义的米/弧度特征图 | — |
| 质量属性 | `recipe.mass_properties` | 体积/表面积/质心/惯性张量 `inertia_com_kg_m2`（`Ixx..Iyz`）。**符号注意**：SW 导出惯性积沿用工程符号 `+∫xy dm`（与物理张量 `-∫xy dm` 相反） | 缺 `inertia_product_sign`；对比器优先比较主惯性矩特征值，或显式对惯性积取反 |
| 包围盒 | `recipe.bbox` | 米制 min/max。**口径注意**：当前源端在面数 `<= 300` 时用 `GetExtremePoint`、`> 300` 时切至 `GetBodyBox` | 缺 `bbox_basis`；不一致时该项判 `UNKNOWN`，严禁跨口径混比 |

---

## 8. 扩展字段与设计意图层（预留）

- 厂商特定扩展统一放入 `node["extensions"]["solidworks"]` 或 `node["extensions"]["creo"]`。
- **剥离铁律**：移除全部 `extensions` 后，目标端仍必须能够重建出几何正确的模型。
- 设计意图层预留字段（可选）：图元 `eid`、`sketch.constraints[]`、`sketch.dimensions[]`（米/弧度）、零件级 `parameters[]`、`relations`（仅作文本留存，不执行）。几何始终以 `profile` 显式坐标为准；施加约束导致几何位移超过 `1e-6 m` 时必须撤销该约束并记录。

---

## 9. 标准错误码与 GAP 原因码表

### 9.1 Profile 结构错误码（`error`）

| 错误码 | 含义 |
| --- | --- |
| `INVALID_ROOT` | 根文档不是 JSON 对象 |
| `MISSING_SCHEMA_VERSION` | 缺少 `schema_version` |
| `UNSUPPORTED_SCHEMA_VERSION` | `schema_version` 不在允许白名单内 |
| `INVALID_PROFILE_VERSION` | `profile_version` 非法 |
| `INVALID_UNITS` | `units` 不等于 `"meters"` |
| `MISSING_OR_EMPTY_NODES` | `nodes` 缺失或为空数组 |
| `MIXED_VOCABULARY` | 混用零件词表与装配词表 |
| `COMPONENT_AFTER_MATE` | 装配图中 `component` 出现在 `mate` 之后 |
| `INVALID_MATERIAL` / `MATERIAL_IN_ASSEMBLY` | `material` 结构非法或出现在装配图 |
| `INVALID_NODE_ID` | `id` 不符合 `^[a-z][a-z0-9_]{0,27}$` |
| `DUPLICATE_NODE_ID` | 节点 `id` 重复 |
| `UNKNOWN_NODE_TYPE` | `type` 不在 32 节点注册表内 |
| `INVALID_FIELD_TYPE` / `INVALID_NUMBER` | 字段类型错误或非有限实数 / bool 冒充数字 |
| `MISSING_REQUIRED_FIELD` | 节点或图元缺少必填字段 |
| `INVALID_ENUM` | 枚举值非法 |
| `MUTUALLY_EXCLUSIVE_FIELDS` | 互斥字段同时出现 |
| `MISSING_SKETCH_FRAME` | `sketch` 缺少 `frame`（本 profile 恒强制） |
| `INVALID_SKETCH_FRAME` | `frame` 结构非法、非单位向量或非正交 |
| `INVALID_TRANSFORM` | `component.transform` 非 13 元组、非正交、`det != +1` 或 `scale <= 0` |
| `FORWARD_OR_UNKNOWN_REF` | 引用了未出现或更靠后的节点（前向/循环引用） |
| `INVALID_REF_TYPE` | 被引用节点类型不符合要求 |
| `SKETCH_NOT_PRECEDING` | 消费活跃草图的特征未紧邻其 `sketch` 节点 |
| `FAKE_ZERO_ANCHOR` | 锚点坐标为 `[0,0,0]` 且未声明 `origin_anchor_verified: true` |
| `INVALID_ANGLE_RANGE` | 角度超出合法区间或疑似单位混淆 |
| `INVALID_PROFILE_PRIMITIVE` | 草图图元字段缺失或类型错误 |

### 9.2 典型能力缺口码（`gap`）

| 缺口码 | 含义 |
| --- | --- |
| `ANCHOR_UNRESOLVED` | 锚点带 `anchor_unresolved: true`，无法确定目标边/面 |
| `GAP_UNSUPPORTED_NODE_V1` | v1 无原生对应节点（如 `hem`） |
| `GAP_DEFERRED_ASSEMBLY_MATE` | v1 装配仅做 fixed 位姿，配合（`mate`）延后至后续里程碑 |
| `GAP_PERIODIC_SPLINE` | 闭合周期样条暂不直接支持 |
| `GAP_EXT_PRECONDITION_FAILED` | `Ext` 分级节点未满足白名单前置条件 |
| `GAP_ANCHOR_MATCH_FAILED` | 锚点在目标内核未能唯一匹配 |

---

## 附录

- 装配配合方向、偏置符号与 FEAT-225 锁死实机标定真值表：[`MATE_ALIGNMENT_CALIBRATION.md`](MATE_ALIGNMENT_CALIBRATION.md)（D8 实测）。
