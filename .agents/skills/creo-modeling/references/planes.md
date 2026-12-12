# 草图平面与平面引用

基线 0.69.0。核心认知：**引用里的 `offset` 是“按位置匹配已有的面”，不会新建面**。

## 决策表

| 情况 | 写法 | 说明 |
|---|---|---|
| 主基准面原位 | `plane="XY"` / `"XZ"` / `"YZ"`，或 `{kind:"datum_plane", axis}` | 最常见 |
| 模型里**已有**的平面（如板面 y=0.5） | `{kind:"plane", normal:[0,1,0], offset:0.5}` | 匹配既有平面；找不到报 `0 candidate surface(s) match` |
| 与主平面平行、但该高度**没有任何面** | 先 `datum_plane` op：`reference` 指向主基准面，op 级 `offset=h` 新建 → 草图用 `{kind:"datum_feature", label}` | 依据工具说明，P02 未实测；首次使用后回写 lessons |
| 绕某轴转角的斜面 | `datum_plane` 的 `angle` + `axis` | `angle` 与非零 `offset` 不能同时用：先建斜面，再从它偏移 |
| **任意方位**平面（规格书只给点 + 法线） | 见下方三点法 | 0.69.0 无 origin+normal 直建入口 |

## 任意方位平面：三点法

```jsonc
[
 {"op":"datum_points","label":"n_v1","reference":{"kind":"default_csys"},
  "points":[{"name":"n_v1","position":[x1,y1,z1]}]},
 {"op":"datum_points","label":"n_v2", "...": "同上，一个点一个 op"},
 {"op":"datum_points","label":"n_v3", "...": "同上"},
 {"op":"datum_plane","label":"p_notch",
  "reference":{"kind":"through_points","points":["n_v1","n_v2","n_v3"]}},
 {"op":"sketch","label":"s_notch",
  "plane":{"reference":{"kind":"datum_feature","label":"p_notch"},
           "origin":[...],"u_axis":[...],"v_axis":[...]},
  "entities":[ ... ]}
]
```

- **一个点一个 `datum_points` op**，`through_points` 引用的是 **op 的 label**；多点 op 里各点的 `name` 不能被引用。
- 三点不要与既有顶点重合；草图一律显式给 `origin`/`u_axis`/`v_axis`，方向才可预测。
- 斜面上的草图缺垂直锚定参考时，执行器会自动补辅助基准面（BUG-173），无需手建。

## 易错

- `{kind:"datum_plane", axis:"y", offset:0.5}` 只能命中**恰好在那个高度**的基准面，不会新建。
- `creo_capabilities` 示例默认给 `datum_plane+offset`，按位置找面时第一次最容易踩。
