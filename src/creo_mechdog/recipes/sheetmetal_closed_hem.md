# 180° 闭合卷边（Closed Hem）实体等效配方

适用：Creo 原生 `hem` 特征不可用（且 CrossCAD C1 编译器仍将其标为 fail-closed GAP）期间，需要按精确几何构建带 45° 斜接缝的四边 180° 闭合卷边板件（如屋顶盖板、柜门包边、伸缩梯滑轨翻边）。

## 1. 几何参数约定（单位：mm）

设基板尺寸为 `L_x × L_y`、板厚 `t`、顶面 `z = 0`（底面 `z = -t`），内折弯半径 `ri`，外折弯半径 `ro = ri + t`，同心圆心高度 `zc = ri`，卷边回折直段总伸入长度 `L_hem`（外缘 `s = 0` 向板内测算，需满足 `L_hem > ro`），斜接间隙 `g`（单边退让 `c_half = g / sqrt(2)`）。

| 参数 | 示例值 | 几何含义 |
| --- | --- | --- |
| `L_x × L_y` | `100 × 60` | 基板外包络（`x ∈ [-50, 50]`，`y ∈ [-30, 30]`） |
| `t` | `1.0` | 料厚（基板占 `z ∈ [-1, 0]`） |
| `ri` / `ro` | `1.0 / 2.0` | 180° 卷边内/外折弯半径（`ro = ri + t`） |
| `zc` | `1.0` | 同心折弯圆心高（`z = ri`，底切 `z = 0` 与 `z = -t`，顶达 `z = zc + ro = 3.0`） |
| `L_hem` | `8.0` | 从外缘切线向板内延伸的卷边总深度（`s_tip = 8.0`） |
| `g` / `c_half` | `0.2 / 0.141421` | 四角 45° 斜接缝宽与单侧退让 |

## 2. 四步实体等效范式

1. **基板拉伸**：在 `XY` 平面拉伸 `100 × 60` 矩形，`direction="negative"`，`depth=t`（底板占 `z ∈ [-t, 0]`）。
2. **4 条独立卷边体**：使用显式解析平面在四条外边各建 1 个 180° 同心卷边截面并 `extrude(mode="add", new_body=true)`：
   - 截面局部坐标 `(u, v)`：`u = s`（从外缘 `0` 向板内），`v = z`（板顶 `0`、板底 `-t`、圆心 `(ro, ri)`、顶面 `zc + ro`）。
   - 用 45° 半圆弧（`arc` 过中点）+ 直回折段组成闭合截面；四条卷边独立成体，避免尚未裁切时相互融合。
3. **45° 梯形棱柱斜接裁切**：在 `XY` 平面（`start_offset = -1.0`、`depth = zc + ro + 2.0`）为每条边建 1 个 45° 梯形棱柱（按 `c_half = g / sqrt(2)` 退让留斜接缝），用 `boolean_bodies(method="intersect")` 分别与对应卷边体求交，**不切基板与邻边**。
4. **并集融合（可选外圆角）**：用 `boolean_bodies(method="union")` 将基板与 4 条已裁斜接卷边合并为单一流形实体（`connected_lumps = 1`）。

> **提示**：如实际业务为普通 90°/锐角钣金翻边而非 180° 闭合卷边，请优先使用 [sheetmetal_bent_bracket](sheetmetal_bent_bracket.md) 原生钣金链路（`creo_new_sheetmetal` + `sheetmetal_flange`）。

## 3. 可直接校验的 `creo_execute_plan` 示例

下面示例先创建基板、左侧卷边体、右侧卷边体与左侧 45° 斜接棱柱，完成左侧斜接裁切后与基板并集（其余 3 条边按相同解析平面与梯形公式对称追加即可）：

```json
{
  "operations": [
    {
      "op": "sketch",
      "label": "sk_base",
      "plane": "XY",
      "entities": [
        {"type": "line", "name": "b1", "start": [-50.0, -30.0], "end": [50.0, -30.0]},
        {"type": "line", "name": "b2", "start": [50.0, -30.0], "end": [50.0, 30.0]},
        {"type": "line", "name": "b3", "start": [50.0, 30.0], "end": [-50.0, 30.0]},
        {"type": "line", "name": "b4", "start": [-50.0, 30.0], "end": [-50.0, -30.0]}
      ]
    },
    {
      "op": "extrude",
      "label": "base_plate",
      "sketch": "sk_base",
      "depth": 1.0,
      "mode": "add",
      "direction": "negative"
    },
    {
      "op": "sketch",
      "label": "sk_hem_left",
      "plane": {
        "origin": [-50.0, -30.0, 0.0],
        "u_axis": [1.0, 0.0, 0.0],
        "v_axis": [0.0, 0.0, 1.0],
        "normal": [0.0, -1.0, 0.0]
      },
      "entities": [
        {"type": "arc", "name": "outer_arc", "three_points": [[2.0, -1.0], [0.0, 1.0], [2.0, 3.0]]},
        {"type": "line", "name": "top_leg", "start": [2.0, 3.0], "end": [8.0, 3.0]},
        {"type": "line", "name": "tip_edge", "start": [8.0, 3.0], "end": [8.0, 2.0]},
        {"type": "line", "name": "bot_leg", "start": [8.0, 2.0], "end": [2.0, 2.0]},
        {"type": "arc", "name": "inner_arc", "three_points": [[2.0, 2.0], [1.0, 1.0], [2.0, 0.0]]},
        {"type": "line", "name": "root_close", "start": [2.0, 0.0], "end": [2.0, -1.0]}
      ]
    },
    {
      "op": "extrude",
      "label": "hem_left",
      "sketch": "sk_hem_left",
      "depth": 60.0,
      "mode": "add",
      "direction": "negative",
      "new_body": true
    },
    {
      "op": "sketch",
      "label": "sk_miter_left",
      "plane": "XY",
      "entities": [
        {"type": "line", "name": "m1", "start": [-50.0, -29.858579], "end": [-42.0, -21.858579]},
        {"type": "line", "name": "m2", "start": [-42.0, -21.858579], "end": [-42.0, 21.858579]},
        {"type": "line", "name": "m3", "start": [-42.0, 21.858579], "end": [-50.0, 29.858579]},
        {"type": "line", "name": "m4", "start": [-50.0, 29.858579], "end": [-50.0, -29.858579]}
      ]
    },
    {
      "op": "extrude",
      "label": "miter_left",
      "sketch": "sk_miter_left",
      "start_offset": -1.5,
      "depth": 6.0,
      "mode": "add",
      "direction": "positive",
      "new_body": true
    },
    {
      "op": "boolean_bodies",
      "label": "hem_left_trim",
      "method": "intersect",
      "targets": [{"kind": "body", "label": "hem_left"}],
      "tools": [{"kind": "body", "label": "miter_left"}],
      "keep_tools": false
    },
    {
      "op": "boolean_bodies",
      "label": "hem_union",
      "method": "union",
      "targets": [{"kind": "body", "label": "base_plate"}],
      "tools": [{"kind": "body", "label": "hem_left_trim"}],
      "keep_tools": false
    }
  ]
}
```

> 另 3 条卷边对称构造：
> - **右侧（`x=+50`）**：`plane={origin:[50,-30,0], u_axis:[-1,0,0], v_axis:[0,0,1], normal:[0,1,0]}`, `direction="positive", depth=60`；梯形 `x` 取 `50 → 42`。
> - **前侧（`y=-30`）**：`plane={origin:[-50,-30,0], u_axis:[0,1,0], v_axis:[0,0,1], normal:[1,0,0]}`, `direction="positive", depth=100`；梯形 `y` 取 `-30 → -22`。
> - **后侧（`y=+30`）**：`plane={origin:[-50,30,0], u_axis:[0,-1,0], v_axis:[0,0,1], normal:[-1,0,0]}`, `direction="negative", depth=100`；梯形 `y` 取 `30 → 22`。
> - 4 条全部裁切完毕后一次 `boolean_bodies(method="union", targets=[base_plate], tools=[hem_left_trim, hem_right_trim, hem_front_trim, hem_back_trim])`。

## 4. 验收锚点与边界

- **拓扑核对**：`creo_inspect_model` 检查 `connected_lumps == 1`、`saved_file_reloaded_and_verified == true`。
- **包络核对**：`X ∈ [-50, 50]`、`Y ∈ [-30, 30]`、`Z ∈ [-t, zc + ro]`（示例为 `[-1.0, 3.0]` mm）。
- **体积锚点**：
  - 单条卷边截面积：$\frac{\pi}{2}(r_o^2 - r_i^2) + (L_{\text{hem}} - r_o)\cdot t$（示例：$\frac{\pi}{2}(4 - 1) + 6 \times 1 \approx 10.712389\text{ mm}^2$）。
  - 四边斜接后无角部重叠，实测与源端 180° 闭合卷边对比（历史 `ml_roof_cover` 案例）：`dV = +0.00425%`、`dA = +0.0100%`、`CG_z` 误差 `0.000058 mm`。
- **常见错误**：
  - 忘了传 `new_body: true` 导致 4 条卷边与基板提前熔合，斜接交集裁切会把底板一起切掉；
  - 梯形 `z` 区间未完全包住 `[-t, zc + ro]` 导致卷边上下缘被误切；
  - 使用了 `c_half = g` 而非 `g / sqrt(2)` 导致 45° 法向间隙偏宽 `1.414×`。
