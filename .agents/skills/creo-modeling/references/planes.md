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

## 易错

- `{kind:"datum_plane", axis:"y", offset:0.5}` 只能命中**恰好在那个高度**的基准面，不会新建。
- `creo_capabilities` 示例默认给 `datum_plane+offset`，按位置找面时第一次最容易踩。
