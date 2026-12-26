# 钣金折弯支架零件族配方（`creo_new_sheetmetal` + `creo_execute_plan`）

适用：L 形/U 形钣金支架、平板折边、带折弯半径与 K 因子的折弯件、需要展平核对的钣金件。
钣金模型必须先单独创建并等到终态，再提交壁/法兰操作。

## 1. 标准流程

1. **新建钣金**：`creo_new_sheetmetal(model_name="bracket_sm", template="native_planar")`。
   - `template="native_planar"` 使用 Creo 原生钣金模板，支持 `sheetmetal_planar_wall` 与 `sheetmetal_base_flange`；
   - `template="conversion"`（默认）从实体模板起，只能走 `sheetmetal_wall`（薄壁拉伸转钣金）；
   - 等该 job 到达 `status="succeeded"`，读取 `model_id` 与 `revision`。
   - `creo_execute_plan` **不会**把已有实体件自动转成钣金，也不会自动建钣金模板。
2. **第一壁 `sheetmetal_planar_wall`**：矩形板 `length`（沿 u）、`width`（沿 v）、`thickness`（料厚）、`plane`、`direction`（料厚增长方向）、`origin=[u0,v0]`（把矩形摆到模型坐标原点附近）。
   - XY 平面：u=+X、v=+Y；`direction="negative"` 时料厚向 -Z 生长（示例板顶面在 Z=0）。
   - 也支持 `profile=[[u,v],...]` 闭合多边形首壁（不带 `length`/`width`，末端不重复首点，至少 3 点），可一次做出带缺口/凸耳的底板；多边形壁不支持 `resize_sheetmetal_planar_wall`。
3. **附着法兰 `sheetmetal_flange`**：
   - `edge` 用 `{kind:"edge_geometry", endpoints_mm:[[x1,y1,z1],[x2,y2,z2]], tolerance_mm:0.05}` 按两端点匹配当前模型中**唯一一条直线自由外边界**；不要用内部共享边或圆角后的边，也不必依赖会重编号的 `{kind:"edge", id:N}`。
   - 附着边必须是板体的**自由外边界**（如首壁矩形的四条外边）；若选了内部共享边，轮廓坐标系会扭曲导致轮廓不匹配。
   - `height` 是板外参考面到法兰自由边的总高度（含折弯区）；`angle` 为折弯角（默认 90°）；`radius` 为内/外折弯半径；`y_factor` 为 K 因子（示例取 π/4 ≈ 0.785398）。
   - `flip` 控制折弯方向（相对附着面向上/向下）；`flip_thickness` 翻转料厚落在法兰轮廓的哪一侧。
   - `bend_position="bend_outside"` 把折弯区放在附着边外侧且不撑宽展开毛坯（示例采用）；默认 `"profile_on_edge"` 把轮廓放在附着边上。`offset_bend_apex` / `offset_bend_start` 需同时给 `bend_position_offset_mm`。
   - `auto_relief=true`（默认）在检测到相邻材料被裁时自动用 `{type:"rip", ends:"both"}` 重建；需要硬门禁可设 `reject_adjacent_material_loss=true`，或显式给 `relief`（`none`/`rip`/`stretch`/`rectangular`/`obround`，其中 `rectangular`/`obround` 必须带 `width` 与 `depth`）。
   - 附着边两端与已有折弯相邻时，必须显式给 `miter_cuts={"width":..., "offset":...}` 才能通过相邻折弯端保护。
4. **局部折弯 `sheetmetal_bend`**（非自由边处的折弯线）：
   - 折弯线草图必须在**上一个已保存的 job** 中建好（Creo 10 对同 job 草图折弯再生失败）；`curves=[{kind:"curve",id:N}]` 或 `sketch` + 可选 `surface`，两者互斥。
   - 若折弯线正好落在当前自由边上，直接给 `height` 参数即可在内部改走同参数法兰路线，避免局部折弯失败；`fallback_flip` 控制该路线的翻转方向。
   - 先传 `dry_run=true` 只测 `bend_effect`（前后包围盒、折弯方向、折弯余量）并删除临时特征，确认 `fixed_side`/`direction` 后再正式提交。
5. **展平 / 折回**：`sheetmetal_flat_pattern` / `sheetmetal_unbend` 用 `fixed_surface` 指定固定面；`sheetmetal_bend_back` 折回。折弯与法兰之后再追加孔/切除，避免折弯区拓扑变化导致展平失败。

## 2. 标准钣金支架示例

底板 120×60×2，XY 平面，顶面 Z=0；在 X=-60 的自由边向上折 25 mm 高法兰：

```json
{
  "model_id": "<bracket_sm_model_id>",
  "expected_revision": 1,
  "response_detail": "compact",
  "wait_seconds": 25,
  "operations": [
    {
      "op": "sheetmetal_planar_wall",
      "label": "base_wall",
      "length": 120,
      "width": 60,
      "thickness": 2,
      "plane": "XY",
      "direction": "negative",
      "origin": [-60, -30]
    },
    {
      "op": "sheetmetal_flange",
      "label": "lip_left",
      "edge": {
        "kind": "edge_geometry",
        "endpoints_mm": [[-60, -30, 0], [-60, 30, 0]],
        "tolerance_mm": 0.05
      },
      "height": 25,
      "angle": 90,
      "radius": 1.905,
      "flip": false,
      "flip_thickness": false,
      "bend_position": "bend_outside",
      "y_factor": 0.7853981633974483
    }
  ]
}
```

提交前先调用 `creo_new_sheetmetal(model_name="bracket_sm_<run>", template="native_planar")` 并等待成功；不要对实体零件调用 `creo_execute_plan(model_type="sheetmetal")` 期望自动转换。

## 3. 验收与常见自愈

- **体积锚点**：示例底板 `120·60·2 = 14400 mm³`，90° 翻边（不计圆角重叠）约 `25·60·2 = 3000 mm³`，总重约 17.0–17.4k mm³。读 `result.inspection_summary.volume_mm3` 或 `creo_get_mass_properties` 核对；折弯区会带来少量圆角体积差。
- **特征顺序红线**：先法兰、后圆角/倒角；自由边圆角后会导致法兰再生失败。先完成所有附着边操作，再对非附着边倒圆。
- **附着边选错**（报轮廓不匹配/坐标系异常）：改用 `edge_geometry` 端点精确匹配自由外边界；端点坐标从首壁 `origin`、`length`、`width` 和 `plane` 推出（XY: X=[-60,60]、Y=[-30,30]、Z=0）。
- **展平失败**：检查是否缺 `fixed_surface`，或折弯/法兰后特征改动了折弯区；先展平核对再继续加切孔。
- **单件单通道**：`creo_new_sheetmetal` 与后续 `creo_execute_plan` 必须串行执行，等前一个 job 结束再提交；通道忙时返回 `busy` 不要循环重试。

## 4. `sheetmetal_flange` 嵌套字段速查（`miter_cuts` / `relief` / `corner_relief`）

- **`miter_cuts`**（`FlangeMiterCuts`）：`{"width": <正数 mm>, "offset": <可选 >=0 mm>}`。附着边两端紧邻已有折弯时必须显式提供以通过 `adjacent_bend_ends` 护栏。
- **`relief`**（`FlangeRelief`，折弯端释放）：
  - `type`: `"none"` | `"rip"` | `"stretch"` | `"rectangular"` | `"obround"`（默认 `"none"`）
  - `ends`: `"both"` | `"side1"` | `"side2"`（仅非 `"none"` 时可选）
  - `width` / `depth`: 仅 `"rectangular"` / `"obround"` 必填（模型单位 mm）。
- **`corner_relief`**（`FlangeCornerRelief`，角部释放，`FEAT-119`）：
  - `type`: `"none"` | `"v_notch"` | `"circular"` | `"rectangular"` | `"obround"` | `"square"` | `"normal"`（默认 `"circular"`）
  - `width` / `depth`: 可选正数 mm。

## 5. 闭合卷边（Hem）实体等效配方（原生 `hem` 不可用期间替代方案）

Creo 原生 `hem` 特征当前不可用。跨软件源 JSON 含 180° 闭合卷边（例如 `thickness=t`, 内折弯半径 `ri`, `length=L`, `miter_gap=g`, `position="material_inside"`）时，可按以下高精度实体等效方案一次建完（实测 `ml_roof_cover`：`dV=+0.00425%`、`dA=+0.0100%`、`CG_z` 误差 `0.000058 mm`）：

1. 同心折弯圆心高 `zc = ri`，内半径 `ri`（底切基板顶面 `z=0`），外半径 `ro = ri + t`（底切基板底面 `z=-t`，顶达 `z = zc + ro`）。
2. 用 1 个基板拉伸 + 4 条独立卷边截面拉伸（各 `new_body=true`，外缘切线向内 `s_c = ro`，回折直段止于 `s_tip = L`）。
3. 每条卷边用 45° 梯形棱柱（每边按 `c_half = g / sqrt(2)` 退让留斜接缝）执行 `boolean_bodies(intersect)` 单独裁斜接，避免误切底板与邻边。
4. 最后对基板与 4 条已裁卷边执行一次 `boolean_bodies(union)` 合并为单实体（`connected_lumps=1`）。
