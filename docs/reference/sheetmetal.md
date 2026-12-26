# 钣金参考

> 所属总览：[REFERENCE_SYNTAX.md](../REFERENCE_SYNTAX.md)

## 钣金展开固定面（fixed_surface，P05）

`sheetmetal_unbend`/`sheetmetal_flat_pattern`/`sheetmetal_bend_back` 的 `fixed_surface` 是一个**裸面引用**（与其他引用同一解析语义），如：

```json
{"kind": "surface", "id": 11}
```

它指定展开/折回过程中保持固定的几何；`references` 省略时作用于全部折弯。选中的几何能否真正固定由原生执行器判定，Python 侧不预判。

### 草图折弯与折弯端让空（FEAT-119）

`sheetmetal_bend` 沿一条直线折弯：`sketch`（墙面上已保存的草图，取其直线曲线）或 `curves`（显式直线曲线）；`angle_deg`、`radius`、`angle_type`、`radius_side`、`fixed_side`/`bend_location`/`direction`（`ProBendSide` 的 `one`/`two`/**`both`**）。`y_factor` 强制写入原生 `PRO_E_SMT_DEV_LEN_Y_FACTOR`（默认 `π/4≈0.7854`，对 SolidWorks K=0.5）；该因子控制折弯展开区落在固定侧还是活动侧——`bend_location="one"` 会将整个展开区压到固定侧，使舌片全部悬在折弯下方；`bend_location="two"` 将展开区放在活动侧，折后舌片从板侧自然伸出。一个折弯特征只承载一条直线；两条平行线的实测结果是 `ProFeatureWithoptionsCreate=-1`，多段折弯请拆成多个特征。

`relief` 复用 `sheetmetal_flange` 的折弯端让空契约，支持四种类型：

```json
{"type": "rectangular", "ends": "both", "width": 2.0, "depth": 2.0}
{"type": "rip", "ends": "both"}
{"type": "stretch", "ends": "both"}
{"type": "obround", "ends": "both", "width": 2.0, "depth": 2.0}
```

`rectangular` 和 `obround` 需要 `width`/`depth`（模型单位绝对值，不按板厚缩放），`depth` 为盲深；`ends` 可取 `both`/`side1`/`side2`。`rip` 和 `stretch` 仅需 `ends`。执行器在创建后从特征树回读 `PRO_E_SMT_BEND_RELIEF`，两侧让空的 `type`/`depth_type`/`width`/`depth` 必须与请求一致；任一项被 Creo 默认值覆盖就整体回滚。`param`、corner relief 与 edge rip 仍不支持并明确拒绝。

### 常规撕裂（sheetmetal_rip，FEAT-119）

`sheetmetal_rip` 构建 Creo 的 Regular Rip（`PRO_FEAT_RIP` + `PRO_SMT_RIP_REGULAR`）。`sketch` 必须是一个**已保存**的草图特征（与折弯相同，同作业截面会再生 unregenerated，执行器在建特征前拒绝）；`normal_dir` 取 `green`（驱动面法向）或 `white`（偏置面法向），`projection` 取 `one`/`two`，`material_side` 取 `one`/`two`，`body` 省略时选当前默认实体。

```json
{"op": "sheetmetal_rip", "label": "tear", "sketch": "rip_line",
 "normal_dir": "green", "projection": "one", "material_side": "one"}
```

撕裂不切除材料。2026-12-04 Creo 10 实测：120×80×2 壁的全宽截面撕裂后体积 `19200 mm³`、包络 `120×80×2 mm` 不变、保存重载通过。边界：截面两端都必须到达板边界（内部端点截面再生 status 6）；`projection="both"` 同样 unregenerated，已在准入拒绝。由于必须边界到边界，常规撕裂不能隔离内部舌片做局部折弯；局部折弯仍用“边界到达的切除让空 + `sheetmetal_bend`”。

### 分割区域（sheetmetal_split_area，FEAT-119）

`sheetmetal_split_area` 构建 Creo 的 Deform Area（`PRO_FEAT_DEFORM_AREA` + `PRO_SMT_SPLIT_AREA`）。它**不在板上切任何材料**，而是在板的一个区域边界内隔离出一个“可折叠”的子区域，使后续 `sheetmetal_bend` 只作用于这个子区域（局部折弯的前置）。`sketch` 必须是一个**已保存**的草图特征（同作业截面会再生 unregenerated，执行器在建特征前拒绝），其轮廓完全落在板的当前边界内；`normal_dir` 取 `green`（驱动面法向）或 `white`（偏置面法向），`projection` 取 `one`/`two`/**`both`**，`material_side` 取 `one`/`two`。

```json
{"op": "sheetmetal_split_area", "label": "ear_zone", "sketch": "ear_patch",
 "normal_dir": "green", "projection": "both", "material_side": "one"}
```

Creo 10 实测：120×120×2 壁 → `split_area`（X 40..80 矩形，位于板内部）→ 区域内 `sheetmetal_bend`（Y=60、R1、90°、`bend_location="two"`）成功，折叠面全部留在 X 40..80 内；但**折弯线必须严格位于区域内部**（区域边界上的折弯失败，Creo 会把它当作整张面的折弯）。2026-12-04 P08 双竖耳路线确认：每个耳一个 patch，耳间共享边不切材料，后续折弯独立。

### 自定义线轮廓折边（sheetmetal_flange_profile）

`sheetmetal_flange_profile` 在一条自由边上扫掠 2-32 段线段截面；截面从 `[0,0]` 开始、按顺序连续、开放且不自交。截面 **+x 是父墙面法向，+y 在父墙内**：90° 外腿写 `[0,0]→[10,0]`，再折一次唇边写 `[10,0]→[10,10]`。`radius` 是折弯内半径，`flip` 控制截面相对附着面的伸展方向。

```json
{"op": "sheetmetal_flange_profile", "label": "ear",
 "edge": {"kind": "edge", "id": 59},
 "profile": {"entities": [
   {"type": "line", "name": "leg", "start": [0, 0], "end": [10, 0]},
   {"type": "line", "name": "lip", "start": [10, 0], "end": [10, 10]}
 ]},
 "radius": 1.0, "flip": false}
```

2026-12-04 Creo 10 实测：200×100×1 壁 + 该 L 截面折后包络 `210×100×11 mm`、体积 `21871.238898 mm³`，`sheetmetal_flat_pattern` 展平 `218.14×100×1 mm`、体积 `21814.159265 mm³`，两次保存重载均通过。当前只准入线段截面；弧段（以及 hem/joggle、该路径上的 relief/miter）未实测，弧段在准入时拒绝。

### `sheetmetal_flange` 嵌套字段结构（`FlangeMiterCuts` / `FlangeRelief` / `FlangeCornerRelief`）

自 `0.121.0` 起，调用 `creo_capabilities(keyword="sheetmetal_flange")` 或 `creo_capabilities(category="sheetmetal")` 会直接展开以下嵌套 Pydantic 模型的 `nested_fields`（类型、默认值与说明）：

#### `miter_cuts`（`FlangeMiterCuts`）

| 子字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `width` | `float` | 是 | — | 斜接间隙宽度（模型单位 mm，`> 0`） |
| `offset` | `float \| None` | 否 | 等于 `width` | 斜接偏移量（mm，`>= 0`） |

#### `relief`（`FlangeRelief`，折弯端释放）

| 子字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `type` | `"none" \| "rip" \| "stretch" \| "rectangular" \| "obround"` | 否 | `"none"` | 释放类型 |
| `ends` | `"both" \| "side1" \| "side2"` | 否 | `"both"` | 仅非 `"none"` 时可选 |
| `width` | `float \| None` | 条件 | `None` | 仅 `"rectangular"` / `"obround"` 必填（`> 0` mm） |
| `depth` | `float \| None` | 条件 | `None` | 仅 `"rectangular"` / `"obround"` 必填（`>= 0` mm） |

#### `corner_relief`（`FlangeCornerRelief`，角部释放）

| 子字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `type` | `"none" \| "v_notch" \| "circular" \| "rectangular" \| "obround" \| "square" \| "normal"` | 否 | `"circular"` | 角部释放类型 |
| `width` | `float \| None` | 否 | `None` | 可选正数 mm |
| `depth` | `float \| None` | 否 | `None` | 可选正数 mm |

#### 关闭默认斜接与自动释放示例

```json
{
  "op": "sheetmetal_flange",
  "label": "plain_lip",
  "edge": {"kind": "edge_geometry", "endpoints_mm": [[-60, -30, 0], [-60, 30, 0]], "tolerance_mm": 0.05},
  "height": 20,
  "angle": 90,
  "radius": 1.5,
  "bend_position": "bend_outside",
  "miter_cuts": null,
  "relief": {"type": "none"},
  "corner_relief": {"type": "none"},
  "auto_relief": false
}
```

> 若需要原生 `hem` 不可用时的 **180° 闭合卷边实体等效**标准方案（基板 + 4 条独立卷边体 + 45° 斜接交集裁切 + 并集），请读取配方 `creo_get_recipe("sheetmetal_closed_hem")`。
