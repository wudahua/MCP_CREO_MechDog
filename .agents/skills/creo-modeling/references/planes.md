# 草图平面与平面引用

基线 0.69.0。核心认知：**引用里的 `offset` 是“按位置匹配已有的面”，不会新建面**。

## 决策表

| 情况 | 写法 | 说明 |
|---|---|---|
| 主基准面原位 | `plane="XY"` / `"XZ"` / `"YZ"`，或 `{kind:"datum_plane", axis}` | 最常见 |
| 模型里**已有**的平面（如板面 y=0.5） | `{kind:"plane", normal:[0,1,0], offset:0.5}` | 匹配既有平面；找不到报 `0 candidate surface(s) match` |
| 与主平面平行、但该高度**没有任何面** | 先 `datum_plane` op：`reference` 指向主基准面，op 级 `offset=h` 新建 → 草图用 `{kind:"datum_feature", label}` | 依据工具说明，P02 未实测；首次使用后回写 lessons |
| 绕某轴转角的斜面 | `datum_plane` 的 `angle` + `axis` | `angle` 与非零 `offset` 不能同时用：先建斜面，再从它偏移 |
| **任意方位**平面（规格书只给点 + 法线） | **0.70.0 起**：直接在 `sketch.plane` 传 `{"origin":[...], "normal":[...], "u_axis"?:[...], "v_axis"?:[...]}`（或 `origin+u_axis+v_axis`） | 无引用直建，自动生成支撑面；0.69.0 用下方三点法 |

## 任意方位平面：0.70.0 无引用直建 vs 三点法

**0.70.0 起推荐（1 个 op）**：

```jsonc
{"op":"sketch","label":"s_notch",
 "plane":{"origin":[0,27.559,-34.061],
          "normal":[0,0.629004,-0.777402],
          "u_axis":[-1,0,0]},
 "entities":[ ... ]}
```

- 也可只传 `origin + u_axis + v_axis`（法向自动取 `u × v`）。与主平面重合时复用主基准面（0 辅助节点），斜平面自动创建支撑面。

**需要显式基准面（或 0.69.0）时的三点法**：

```jsonc
[
 {"op":"datum_points","label":"notch_pts","reference":{"kind":"default_csys"},
  "points":[{"name":"n_v1","position":[x1,y1,z1]},
            {"name":"n_v2","position":[x2,y2,z2]},
            {"name":"n_v3","position":[x3,y3,z3]}]},
 {"op":"datum_plane","label":"p_notch",
  "reference":{"kind":"through_points","points":["n_v1","n_v2","n_v3"]}},
 {"op":"sketch","label":"s_notch",
  "plane":{"reference":{"kind":"datum_feature","label":"p_notch"},
           "origin":[...],"u_axis":[...],"v_axis":[...]},
  "entities":[ ... ]}
]
```

- **0.70.0 起**：1 条多点 `datum_points` op 的各点 `name` 可直接被 `through_points` 引用；**0.69.0** 仍需一个点一个 `datum_points` op 且引用 op 的 `label`。
- 三点不要与既有顶点重合；草图一律显式给 `origin`/`u_axis`/`v_axis`，方向才可预测。
- 斜面上的草图缺垂直锚定参考时，执行器会自动补辅助基准面（BUG-173），无需手建。

## 解析平面的轴系规则（0.72.0 实测，最关键的一条）

- **`revolve.direction` 手性提醒（0.91.0）**：`revolve(direction="positive")` 沿草图平面 **`+normal`** 方向扫掠，**不是**绕旋转轴右手定则；例如 `origin=[0,46,-19], u_axis=[1,0,0], v_axis=[0,0,1], normal=[0,-1,0]` 上 `direction="positive"` 会向 `-Y` 扫掠，需切 `+Y` 侧应传 `"negative"`。

`{origin, normal, u_axis}` 只给两轴时，**`v` 不是"随便选一个垂直方向"，而是 `v = n × u`**。

推论（直接决定规格书能不能原样提交）：

| 想要的平面 | 写法 | v 实际等于 | 与规格书坐标的关系 |
|---|---|---|---|
| normal=+Y、u=+X | `{"origin":[…],"normal":[0,1,0],"u_axis":[1,0,0]}` | **(0,0,−1)** | 恰好等于"上视 (u,v)→(u,0,−v)"，**段表可恒等提交（`kind="xy"`）** |
| 主平面 `"XZ"` | `plane="XZ"` | +Z | `(u,0,+v)`，段表若是"上视"须先做 `v'=−v` |

- 因此**"规格书上视坐标"最省事的落地方式是解析平面 + `normal=[0,1,0]` + `u_axis=[1,0,0]`**，不要为了省一个支撑面去用 `"XZ"` 再手工翻 v —— 翻错一次整条轮廓会镜像，而截面面积/闭合检查都不报错。
- **解析平面 `origin` 分量易错提醒（BUG-294 起带显式回执与告警）**：解析平面的 `origin` 是 3D 世界坐标 `[x, y, z]`，**法向偏距等于 `dot(origin, normal)`**。若法向为 `[0, 1, 0]`（XZ 类平面）却误写 `origin=[0, 0, 1.9]`（把 1.9 写进了 Z 分量而非 Y 分量），其法向偏距实为 0，只是面内原点平移，支撑面仍复用 `Y=0` 的 XZ 主平面（`surface_id=4`）。**BUG-294 起**解析平面回执新增 `plane_reused`、`reused_principal_plane`、`origin_normal_offset_mm`，当非零 `origin` 法向偏距为 0 复用主平面时会自动发出 `plane_reuse_warning`（并透出至顶层 `warnings`）。实务建议：
  - 目标平面与主平面**平行且带偏距**时，优先用 `plane="XZ"|"XY"|"YZ"` + `offset`（直觉不易写错分量）；用解析平面时须把偏距放在法向对应分量（如 `normal=[0,1,0]` 配 `origin=[0,1.9,0]`）；
  - 偏移草图建完并拉伸后，顺手核对 `feature_extent_mm` 的绝对 X/Y/Z 区间，不要只看回执里的 `origin`/`normal`。
- `v_axis` 显式给出时**照用不误**（不校验是否等于 `n×u`，但会校验正交/单位化）。0.72.0 实测：给 `v_axis:[0,0,−1]` 回读仍是 `v=(0,0,−1)`。
- **倾斜解析平面草图求解（BUG-295 / BUG-339 0.103.0 增强）**：0.80.0 及之前，纯直线轮廓在倾斜解析平面上易退回 `ProSectionAutodim` 产生数十 mm 漂移；`BUG-295` 启用了 `ProSectionSolveRigid` 优先求解，但在 0.102.0 中当倾斜面使用过质心的辅助锚定面（锚定线偏离截面原点 `(0,0)`）且含大半径/G1 相切圆弧链时，未先钉住坐标系原点会导致 `ProSectionSolveRigid` 返回 `-1` 退回坐标尺寸并产生 ~0.157 mm 非刚体漂移。**0.103.0（`BUG-339`）起**：刚体求解失败时自动先钉住 `csid` 原点并重试 `ProSectionSolveRigid`，并在 `solver.rigid_solve` 回显尝试状态、错误码与截面错误信息、报错附带 `worst_entity`，同时对 `section_area_agreement` >0.05% 的面积差发出 `SKETCH_AREA_DRIFT_WARNING` 顶层提示。若极端相切大半径弧链仍出现 `rigid=false`，优先把大半径弧拆成较短的 `three_points` 段再提交，验收务必核对 `native_section.solved_section_area_mm2` 与解析面积差（不要只看 `section_area_agreement.status`）。
- **face-anchored 面草图 `frame` 手性与拉伸方向（0.103.0 `FEAT-224` 实战铁律）**：SolidWorks 面草图的默认拉伸正向是**该面的外法向（face outward normal）**，**不一定等于** IR 中 `frame.xdir × ydir`（部分面草图的 `xdir × ydir` 指向实体内部，如蜂鸟翼板 Body7）。若直接按 `reversed ⇒ direction="negative"` 映射而未核对外法向，可能把加料薄板放到面外悬空形成不连通独立块——Creo 仍报 `bodies=1`，体积几乎无差，极易漏检。正确做法：用 `ref.face.near` 与既有棱柱/配合件归属先判定面外法向再定 `direction`；建完后核对 **`body_counts.connected_lumps`**、操作回执 `connectivity.disconnected_lump_detected`（0.103.0 起孤立块自动发 `DISCONNECTED_LUMP_DETECTED` 顶层告警）以及 `total_surface_area_mm2` 与 `counts.surfaces`（相切并合会隐藏接触面积并减少面数）。
- 每份计划落地后先读回执里该 sketch op 的 `origin/normal/u_axis/v_axis`（与提交值逐位比对）和 `geometry_deviation.max_deviation_mm`：本次 P02 三次局部坐标草图分别为 `5.77e-13` / `2.39e-13` / `0.0` mm，即"轴系被原样采纳、轮廓无漂移"。`sketch_shifted.detected=false` 加这条，比肉眼看预览可靠。

## 易错

- **解析平面不要写 `"kind": "analytic"`**：解析平面直接传 `{"origin":[...], "normal":[...], "u_axis":[...]}`，合法字段仅有 `origin`、`normal`、`u_axis`、`v_axis`、`flip`；多传 `kind` 会被直接拒收。
- `{kind:"datum_plane", axis:"y", offset:0.5}` 只能命中**恰好在那个高度**的基准面，不会新建。
- `creo_capabilities` 示例默认给 `datum_plane+offset`，按位置找面时第一次最容易踩。
- **角度基准面（`angle` + `axis`）转向预判**：旋转轴矢方向 + 0° 参考面 + 右手定则唯一决定正角落在哪一侧（详见 [accuracy_and_robustness.md](accuracy_and_robustness.md) `[Pitfall-02]`）；能用解析平面直建时优先传 `{origin, normal, u_axis, v_axis}` 避免翻向。
- **`datum_plane` / `datum_axis` 单复数字段（0.113.0 `FEAT-245`）**：规范字段为 `datum_plane.reference`（单数 dict）与 `datum_axis.references`（1–2 元素 list），自 `0.113.0` 起亦容忍互用单复数别名（`datum_plane.references=[{...}]` 或 `datum_axis.reference={...}`，禁止同时传）。
- `section_location.uv_mapping="location_matrix"` 且 `matrix_identity=false` 是**正常现象**（Creo 内部截面矩阵本就不是单位阵），不代表轴系被改动；判据看回读轴向量与 `geometry_deviation`。
