# 圆角与倒角参考

> 所属总览：[REFERENCE_SYNTAX.md](../REFERENCE_SYNTAX.md)

## 距离+角度倒角

`chamfer` 保持 `size`/`distance`（等距腿）不变；新增 `chamfer_type="distance_angle"`，同时要求 `angle_deg`（0–180，不含端点）与 `angle_reference`（角度所依据、并量取腿距的面）：

```json
{"op": "chamfer", "label": "bevel", "size": 3, "references": [{"edge": {"kind": "geometry_selector", "target": "edge", "endpoints_mm": [[0,0,10],[50,0,10]], "tolerance_mm": 0.001}}], "chamfer_type": "distance_angle", "angle_deg": 70, "angle_reference": {"kind": "geometry_selector", "target": "surface", "axis": [0,0,1], "points_mm": [[25,15,10]], "tolerance_mm": 0.001}}
```

2026-11-15 Creo 12.4 实机测量（50×30×10 块、70°、腿距 3 mm）：`PRO_CHM_ANG_X_D` 的 `PRO_E_RNDCH_LEG1` 是线性腿距、`LEG2` 是角度（写反时特征 status=6）；腿距量在 `angle_reference` 指定的面上，另一面腿长为 3·tan70°=8.2424 mm，去除体积与 0.5·3·8.2424·50 一致，保存重载通过。`chamfer_type` 只是准入别名，native 载荷仍靠 `angle_deg`/`angle_reference` 存在与否区分，等距倒角载荷与旧版一致。

## 两距离不等距倒角（FEAT-071）

`chamfer_type="d1_d2"` 表示两个相邻面分别退距：必须同时给出 `distance_1`、`distance_2`（正数，mm）与 `reference_surface`（显式面引用），并拒绝 `size`/`distance` 及 `angle_deg`/`angle_reference`。原生据此写 `PRO_CHM_D1_X_D2`，`LEG1` 取 `distance_1`、`LEG2` 取 `distance_2`，同时写 SDK 要求的 `PRO_E_RNDCH_REFERENCE_SURFACE`。

```json
{"op": "chamfer", "label": "bevel", "references": [{"edge": {"kind": "geometry_selector", "target": "edge", "endpoints_mm": [[0,0,10],[50,0,10]], "tolerance_mm": 0.001}}], "chamfer_type": "d1_d2", "distance_1": 2, "distance_2": 5, "reference_surface": {"kind": "geometry_selector", "target": "surface", "axis": [0,0,1], "points_mm": [[25,15,10]], "tolerance_mm": 0.001}}
```

SDK 依据：本机 `ProChamfer.h` 声明 `PRO_CHM_D1_X_D2 = 603`，该 schema 要求 `PRO_E_RNDCH_LEG1`、`PRO_E_RNDCH_LEG2` 与 `PRO_E_RNDCH_REFERENCE_SURFACE`。

2026-11-21 本机 Creo 10.0.0.0（release 42）实机（50×30×10 块，顶边 y=0/z=10，`reference_surface`=顶面）：`distance_1`/`distance_2` 分别为 2/5 时，前侧面腿 2.0 mm、顶面腿 5.0 mm；对调为 5/2 时前侧面 5.0 mm、顶面 2.0 mm。即在该参考面组合下 **D1 落在未在 `reference_surface` 指定的相邻面，D2 落在 `reference_surface` 指定的面**，两次去除体积均为 0.5·2·5·50 = 250 mm³，保存重载通过。其他参考面组合、曲面边与其他 Creo 版本未验，本实现仍不从边/面集合顺序或法向推断方向。

**per-set 参考面（FEAT-177）**：`reference_mode="sequential"` 时每个 reference set 可自带 `reference_surface`，逐 reference 成特征时各写自己的 `PRO_E_RNDCH_REFERENCE_SURFACE`，一个 op 即可给不同端面的边配不同参考面。每个 set 的参考面解析顺序为：set 内 `reference_surface` > 操作级 `reference_surface`（向后兼容的回落值）> 两者都缺时报上文错误。非 `sequential`（含默认 single_feature）时 set 内 `reference_surface` 被明确拒绝并提示改用 `reference_mode="sequential"`：单特征只配一个操作级参考面，所有 set 共用。等距与距离+角度倒角不受影响（不读 set 内该键）。同一 Ø8 通孔两端各 1×45° 倒角（d1=d2=1，两腿相等时方向不敏感）、一端参考顶面、一端参考底面，合并为一个 op：

```json
{"op": "chamfer", "label": "hole_break", "chamfer_type": "d1_d2", "distance_1": 1, "distance_2": 1, "reference_mode": "sequential", "references": [{"edge": {"kind": "geometry_selector", "target": "edge", "center_mm": [25, 15, 10], "radius_mm": 4, "axis": [0, 0, 1], "tolerance_mm": 0.001, "full_circle": true}, "reference_surface": {"kind": "geometry_selector", "target": "surface", "axis": [0, 0, 1], "points_mm": [[25, 25, 10]], "tolerance_mm": 0.001}}, {"edge": {"kind": "geometry_selector", "target": "edge", "center_mm": [25, 15, 0], "radius_mm": 4, "axis": [0, 0, 1], "tolerance_mm": 0.001, "full_circle": true}, "reference_surface": {"kind": "geometry_selector", "target": "surface", "axis": [0, 0, 1], "points_mm": [[25, 25, 0]], "tolerance_mm": 0.001}}]}
```

set 内 `reference_surface` 与操作级同契约：显式面引用（`{"kind":"surface","id":N}`，ID 来自本次巡检）或指向单一平面的 `geometry_selector`；`coaxial='any'` 一类多面歧义选择仍被拒绝。

独立工具 `creo_chamfer` 与计划操作共用同一契约：`distance`（或 `size`）对应等距，`chamfer_type`/`angle_deg`/`angle_reference` 对应距离+角度，`distance_1`/`distance_2`/`reference_surface` 对应 `d1_d2`；等距与距离+角度的旧载荷与行为不变。

## 圆角/倒角多边集合链与装配实例副本口径

- **单次 `round` / `chamfer` 的多边集合求解**：在同一次 `round` 或 `chamfer` 操作中传入的多条相邻边会作为一个连续边集合联合求解（回执 `solving_mode="single_set_chain"`，`reference_count=N`），角部自动做球面/扫掠过渡；若拆成 N 条独立操作顺序求解，角部拓扑与总表面积会不同。
- **特征级镜像配方**：
  - 同计划内对坐标草图拉伸的特征镜像：直接使用 `mirror`（`references=[{"kind":"feature","label":"<extrude>"}]`）或 `ExtrudeOp.mirror_plane`，支持跨主平面（XY/XZ/YZ）及链式两次镜像（先跨 x=0 再跨 y=0）。
  - 曲面特征镜像：可直接传 `{"kind":"quilt_feature","label":"<surf_feat>"}`，原生自动解析为所属 `PRO_QUILT`；或在 `creo_inspect_model(section="quilts")` 读取 `id`/`name`。
  - 历史已保存实体特征：Creo `PRO_E_MIRROR_REF_ITEMS` 不接受裸 `PRO_FEATURE`，可改用整件镜像 `{"kind":"part"}`、独立实体镜像后 `boolean_bodies` 合并，或显式镜像草图重建。
- **装配插入的物理副本磁盘口径**：每次 `assemble_component` 均在装配目录生成独立的物理副本（`c_<job>_<n>.prt.1`），同一零件插入 N 次会产生 N 份副本文件，源件后续修改不会自动同步到既有装配实例。

### 全圆（surface_type="full_round"，BUG-267）

当两段半径相加正好吃满局部宽度（例如 2.54 mm 厚叶尖两侧各 R1.27，成形后不留平面）时，普通 constant-radius 圆角在几何上是**退化全圆**，多集会报 `interaction conflict between sets`，拆成 `sequential` 又会在相邻边上失败。此时改用显式全圆：

```json
{"op": "round", "label": "tip_full", "size": 1.27, "surface_type": "full_round",
 "references": [{"edges": [{"kind": "edge", "id": 345}, {"kind": "edge", "id": 346}]}]}
```

或面-面-面全圆（第 3 个面是 `REPLACE_SURFACE`）：

```json
{"op": "round", "label": "tip_full", "surface_type": "full_round",
 "references": [{"surfaces": [{"kind": "surface", "id": 11},
                              {"kind": "surface", "id": 12},
                              {"kind": "surface", "id": 13}]}]}
```

全圆只允许 **1 个 set**：边对 2 条或面组 3 个；`size`/`radius` 可省略（保留时仅作回执追溯，不写半径元素），`curvature_continuous`、`reference_mode`、`on_reference_failure` 会在提交前拒绝。回执标 `surface_type="full_round"`、`round_kind="full"`。普通 2×R 失败时，错误消息会直接给出 `failure_class="degenerate_full_round"`、两条边的间距与全圆重提样例（BUG-268），不再只提示切换 `reference_mode`。

## 圆角/倒角尺寸字段对照与部署核对（BUG-019）

三个入口的尺寸数值是同一个值（mm），只是入口字段名不同：独立工具 `creo_round.radius`、`creo_chamfer.distance` 在提交时转换为计划操作的 `size`；`creo_execute_plan` 的 round/chamfer 操作以 `size` 为主字段，并分别接受 `radius`/`distance` 作为 `size` 的别名（别名与 `size` 同现、或用于另一种操作时明确拒绝，不做静默优先）。别名自 0.3.7（DEV-042）起可用。

三个入口的等价请求示例（同一 3 mm 圆角）：

```json
// 独立工具 creo_round（参数名 radius）
{"model_id":"<id>","expected_revision":7,"label":"fillet","radius":3.0,
 "references":[{"edge":{"kind":"edge","id":9}}]}

// execute_plan 旧式（主字段 size）
{"model_id":"<id>","expected_revision":7,
 "operations":[{"op":"round","label":"fillet","size":3.0,
               "references":[{"edge":{"kind":"edge","id":9}}]}]}

// execute_plan 别名（round 的 radius，与上一条等价；chamfer 对应别名是 distance）
{"model_id":"<id>","expected_revision":7,
 "operations":[{"op":"round","label":"fillet","radius":3.0,
               "references":[{"edge":{"kind":"edge","id":9}}]}]}
```

无论入口如何，任务提交回显 `operations[].size`，终态 `result.operations[].size` 回显原生特征实际应用的值（compact 返回同样保留），可与调用输入直接对照。

部署核对方法（仅用公开 MCP 接口，不读源码）：

1. 用 `creo_capabilities`（或 `creo_check_update`）读当前部署的 `version`/`current_version`：低于 0.3.7 的部署没有计划别名，独立工具的 `radius`/`distance` 参数一直可用。
2. 在客户端 `tools/list` 或 `creo_capabilities` 的 tools 分节核对 schema：`creo_round` 输入为 `radius`（无 `size`），`creo_chamfer` 以 `distance`（或 `size`）表示等距，并在 FEAT-071 之后同时接受 `chamfer_type`/`angle_deg`/`angle_reference` 与 `distance_1`/`distance_2`/`reference_surface`（见「两距离不等距倒角」），`creo_execute_plan` 的 round/chamfer 操作含 `size` 与别名字段。
3. 实测一条最小请求：任一入口提交成功后，提交返回与终态均出现 `operations[].size` 且数值等于输入；给 round 同时传 `size` 与 `radius`（或给 round 传 `distance`）应被明确拒绝。

早期反馈中的参数名差异来自别名引入前的部署；在核对真实请求与受测部署身份之前，不把这些旧反馈计为当前实现的回归。

## 变半径圆角与过渡控制（`round.variable_radii`，FEAT-040）

`round`（`v0.111.0+`）通过 `variable_radii` 创建原生 `PRO_ROUND_TYPE_VARIABLE` 变半径圆角，无需预先手工建参考点（原生自动用 `ProEdgeXyzdataEval` 在边上生成内部参考点并写入 `PRO_E_STD_POINT_COLLECTION_APPL`）；可选 `transitions` 覆写 `PRO_E_RNDCH_TRANSITIONS` 过渡类型：

- `variable_radii`：2–32 个控制点对象，每项必填 `radius`（`>0`，mm），并二选一提供 `ratio`（`[0.0, 1.0]` 边参数比）或 `point`（`{"kind":"point","id":N}` / `{"kind":"datum_point_feature","label":"..."}`）。与 `surface_type="full_round"` 互斥；省略 `size` 时默认取控制点最大半径。
- `transitions`（可选，最多 16 项）：每项 `{"type": "intersect"|"blend"|"stop"|"continue"|"sphere_corner"|"patch"|"rball", "cap": false}`。

最小合法示例（R2 → R6 → R2 变半径圆角）：

```json
{
  "op": "round",
  "label": "vr_top",
  "references": [
    {
      "edge": {
        "kind": "geometry_selector",
        "target": "edge",
        "point_mm": [30.0, 0.0, 30.0],
        "tolerance_mm": 0.5
      }
    }
  ],
  "variable_radii": [
    {"ratio": 0.0, "radius": 2.0},
    {"ratio": 0.5, "radius": 6.0},
    {"ratio": 1.0, "radius": 2.0}
  ],
  "transitions": [{"type": "blend", "cap": false}]
}
```
