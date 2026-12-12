# 草图：坐标、弧与闭合

基线 0.69.0。

## 主平面的草图坐标（MCP 约定，以 `creo_extrude` 说明为准）

| 平面 | 法向 | 草图 u | 草图 v | 草图 (u,v) → 世界坐标 |
|---|---|---|---|---|
| XY | +Z | +X | +Y | (u, v, 0) |
| XZ | **−Y** | +X | +Z | (u, 0, v) |
| YZ | +X | +Y | +Z | (0, u, v) |

- XZ 法向是 −Y：`direction="positive"` 朝 −Y 拉伸。
- **规格书的“右视/上视”坐标不一定等于上表**。例如指甲刀 v2.8 规格书用的是 右视 (u,v)→(0,v,−u)、上视 (u,v)→(u,0,−v)。开工前取一个已知点验证一次映射，写进锚点表。

## 弧与闭合

- 一律用**三点弧**：由圆心、半径取**劣弧**，端点投影到圆上，中点取弧中点。不信文字描述的“顺/逆”（P02 规格书 7 处标反）。
- 规格书读数有约 1 µm 舍入时，按字面值提交会报“未闭合”。推荐：`dimensioning:"auto"`、`closure_tolerance_mm:0.001`、`endpoint_policy:"weld"`。
- 草图生成器要幂等，每次打印 `max_gap` 和实体数，改错重跑零成本。

## 拉伸深度

- `direction="symmetric"` 的 `depth` 是**总跨度**（depth=74 即 ±37）；回执 `extrude_depth.per_side_mm` 可核对。
- 两侧不等深：`depth` + `depth2`（仅 blind + positive/negative）。
