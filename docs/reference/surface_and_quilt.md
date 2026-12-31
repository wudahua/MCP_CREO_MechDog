# 曲面、曲线与面组参考

> 所属总览：[REFERENCE_SYNTAX.md](../REFERENCE_SYNTAX.md)

## 曲面链引用（surface trim / project curve / surface offset，FEAT-039 / DEV-069）

三个已发布曲面工具都只接受**裸引用对象**，不增加 `reference`/`entity` 包装。几何对象用几何 ID，特征标签用 `quilt_feature`；`quilt`、`curve` 等几何 kind 不接受 `label`。下面的 ID 仅为类型示例，实际值须从目标模型本次巡检取得。

```json
// creo_surface_trim：target 是 quilt；tool 是 quilt、基准面标签或曲线几何 ID
{"target": {"kind": "quilt", "id": 21},
 "tool": {"kind": "quilt_feature", "label": "trim_fill"},
 "keep_side": "one"}

// 或者用参考点命名要保留的一侧（与 keep_side 二选一，坐标 mm）
{"target": {"kind": "quilt_feature", "label": "patch"},
 "tool": {"kind": "datum_plane", "label": "cut_plane"},
 "keep_near_point": [5, 10, 0]}

// tool 也可以是基准面标签或曲线 ID（曲线修剪走 use-curve 变体）
{"target": {"kind": "quilt_feature", "label": "blade_quilt"},
 "tool": {"kind": "datum_plane", "label": "FRONT"},
 "keep_side": "two"}
{"target": {"kind": "quilt", "id": 21}, "tool": {"kind": "curve", "id": 41}, "keep_side": "one"}
```

`keep_side` 只有 `one`/`two`，表示保留哪一侧，不是 GUI 视图名。终态 `kept_side_basis` 报告实际依据：quilt 或基准面工具为 `side_reference="tool_plane_normal"`，曲线工具为 `"curve_direction"`（反向曲线会交换保留区域）；`tool_normal` 只在基准面工具上是真实向量。`target` 与 `tool` 必须不同，且只接受一个 tool。

> **裁剪面组的镜像方式（BUG-374，Creo 12.4 实机验证）**：`surface_trim` 是原位重修剪目标面组，不拥有独立 `PRO_QUILT` 几何项（特征自身遍历 `PRO_QUILT` 返回空，回执里 `kept_quilt_visit_code=-4` 属正常回退）。因此**不要**用 `mirror` 的 `references=[{"kind":"quilt_feature","label":"<trim_label>"}]`（或 `kind='feature'`）镜像裁剪特征标签——原生必报 `mirror could not resolve solid feature ...`，同计划内的这种引用会在提交前被预检拒绝。正确做法分两步：① 先执行 `surface_trim`（原生 `tool` 也可用 `{"kind":"sketch","label":...}`，计划适配器会自动展开成对称帘面 `FEAT-241`）；② 从回执取 `kept_quilt_id`（或 `result_quilt_id`），在下一计划阶段执行 `{"op":"mirror","label":"...","plane":"YZ","references":[{"kind":"quilt","id":<kept_quilt_id>}],"keep_original":true}`，随后 `thicken` 加厚该镜像面组（Creo 12.4 实测加厚体积与源侧相差 <0.001 mm³，`saved_file_reloaded_and_verified=true`）。若目标是加厚后的独立实体（如 `mirror_body(merge_solids=false)`），因镜像加厚体原生只支持重放生成特征，也同样推荐「镜像裁剪面组 + 对新面组加厚」路线。另外，CrossCAD C1 的 `trim_surface` 只自动降级 XY 矩形 `surface_planar`/`surface_fill` 的平面裁剪级联；对 `surface_sweep` 等自由曲面目标的裁剪请在原生计划中显式写出上述 `surface_trim` 参数。

`keep_near_point=[x,y,z]`（mm）与 `keep_side` 二选一，只接受基准面或 quilt 刀具（曲线无确定法向，`offset_mm` 也不参与）。原生把参考点投影到目标 quilt 的成员面上，按投影相对刀具的带符号距离决定保留侧（曲面刀具在**最近面**定侧，回执给 `tool_face_count`/`tool_face_id`）；距离绝对值 ≤0.001 mm 即视为落在切线上，**建模前**拒绝并报“无法判断保留侧”，模型不变。修剪后把同一投影再投到保留面组：不属于则作业失败回滚，属于则 `keep_near_point.projection_kept=true` 并给 `retained_area_mm2`。参考点只影响保留侧，同一样件换点即换片；翻转刀具法向不改变“哪一片被保留”。

```json
// creo_project_curve：一张 quilt、一条曲线几何 ID、一个能读出真实方向的方向引用
{"target": {"kind": "quilt", "id": 21},
 "source": {"kind": "curve", "id": 7},
 "direction_ref": {"kind": "datum_feature", "label": "TOP"},
 "side": "positive"}
```

`direction_ref` 接受 `datum_feature`/`datum_axis_feature` 标签，或直的 `{"kind":"curve","id":N}`。`side` 只翻转该方向，只有 `positive`/`negative`。投影按“源草图沿方向扫掠 + 官方相交曲线”构造，模型会多一个辅助曲面特征，其 ID 由 `helper_feature_id` 返回；方向须平行于源草图平面法向，目标须在请求一侧，源曲线须属于曲线特征。`source` 接受 `curve` 几何 ID 或单曲线草图 `{"kind":"sketch","label":"stripe"}`，**不接受** `edge` 或 `axis`；`direction_ref` **不接受** `{"kind":"datum_plane","label":...}`（该解析器会丢掉标签并取默认平面）或裸向量。

### FEAT-284 单张实体面与局部光学着色

先保存并验证基体，再用当前修订号另提计划。以下是两个独立的操作示例。

```json
{"op":"project_curve","label":"mark",
 "target":{"kind":"surface","surface_selector":{"feature":"b_surf_cut","surface_filter":{"type":44}}},
 "source":{"kind":"sketch","label":"stripe"},
 "direction_ref":{"kind":"datum_feature","label":"dir_plane"},"side":"negative"}
```

```json
{"op":"recolor_part","assignments":[
 {"target":{"kind":"part"},"rgb":[0.11,0.15,0.22],"material":"satin"},
 {"target":{"kind":"surface","surface_selector":{"feature":"sym_cut","surface_filter":{"type":"plane","normal":[0,0,1],"normal_directed":false}}},
  "rgb":[0.92,0.98,1.0],"material":"emissive"}]}
```

`feature` 是可选的已登记特征标签。`surface_filter` 沿用实体面查询条件，如平面法向、圆柱轴线和半径、Creo 面类型（示例中的 44 是面类型）。必须恰好命中一面。多面链、无快照、同一计划内先改几何再选面都会被拒绝。投影不接受裸面 ID，原有 Quilt 引用继续可用。投影返回 `target_surface_id`、正长度和两端点。

`surface_selector_resolutions` 记录模型、修订、操作与槽位、原条件和 `surface_ids`。零件着色按顺序覆盖，后写的局部颜色生效。默认保存重载后在完整结果的 `part_appearance_after_reload` 中检查逐面 RGB、六项 optical 和最大误差，容差为 1e-6。装配着色时将双色零件排除在整件覆盖之外。

```json
// creo_surface_offset：源 quilt，沿曲面法向偏移
{"reference": {"kind": "quilt_feature", "label": "fill_label"},
 "distance": 5.0,
 "side": "positive"}
```

`creo_surface_offset` 的结果是会增加实体体积的**偏置壁**，不是独立偏置 quilt。`target_quilt_id` 指向源 quilt，不代表新产生、可供下游修剪或合并的 quilt。只有单一平面源、偏置前体积近零等计量条件满足时才以体积÷面积发布实测距离；其他情况实测距离为 null，原因见 `offset_distance_status`。`creo_thicken`/`creo_solidify` 保留各自从 quilt 生成实体的独立契约。`side` 只回显请求侧，几何 z 符号不回读。该工具用 `distance`，不吃 `offset_mm`；`surface_trim` 的 `offset_mm` 是另一条被门禁的薄修剪路线，当前拒绝文案为：

> surface_trim offset_mm is not published: the documented Thin tree (PRO_SURF_TRIM_THIN with PRO_E_THICKNESS/PRO_E_SRF_OFFS_METHOD) only removes a band of that thickness when the tool is a quilt, keeps both sides instead of the requested keep_side, and offset_side has no observable effect (2026-11-06 six direction variants all produced the same band; negative thickness fails regeneration)

## 曲面面组圆角（`surface_round` / `creo_surface_round`，FEAT-271 Task 3.3）

对同一面组内共享公共边的两个成员面执行圆角，结果保留在同一面组中（不生成实体体积）。除常量圆角外，Creo 10 实机已验收开放 **Chordal（弦长圆角）** 与 **Conic（二次曲线圆角）**，**G2 曲率连续保持 Fail-Closed**：

```json
// Chordal 弦长圆角：PRO_ROUND_TYPE_CHORDAL，chordal_length_mm 为两切点间弦长 (0, 10000] mm
{"op": "surface_round", "label": "sr_chordal",
 "target": {"kind": "quilt", "id": 69},
 "references": [{"surfaces": [{"kind": "surface", "id": 61}, {"kind": "surface", "id": 87}]}],
 "radius": 5.0, "round_type": "chordal", "chordal_length_mm": 7.0}

// Conic 二次曲线圆角：PRO_ROUND_CONIC_ENABLE + INDEPENDENT + LEG2 + ROLLING_BALL，conic_rho ∈ [0.05, 0.95]
{"op": "surface_round", "label": "sr_conic",
 "target": {"kind": "quilt", "id": 69},
 "references": [{"surfaces": [{"kind": "surface", "id": 61}, {"kind": "surface", "id": 87}]}],
 "radius": 5.0, "round_type": "conic", "conic_rho": 0.3}
```

- **边界与拒绝**：仅接受单组双成员面（边链返回 `SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED`，非相邻面/异面组/超大尺寸再生失败并回滚）；`chordal` / `conic` / `g2` 互斥；`round_type="g2"` / `g2=true` / `curvature_continuous=true` 继续以 `SURFACE_ROUND_G2_UNVERIFIED` Fail-Closed 拒绝（Creo 10 实测 `PRO_ROUND_CURV_CONTINUOUS` 在 90° 平面 L 角接缝处残余曲率跳变 `0.033761 /mm > 0.005 /mm`）。

## 三维求交曲线与面上法向偏移（`intersect_curve` / `surface_curve_offset`，FEAT-271 Task 2.1）

两者均通过 `creo_execute_plan` 的 `operations` 提交（不新增独立 MCP 顶层工具），已通过 Creo 10 实机保存重载与失败回滚验证：

```json
// intersect_curve：Quilt–Quilt 求交（默认 all_branches，多支逐条返回且 curve_id=null，不静默合并）
{"op": "intersect_curve",
 "label": "int_qq",
 "mode": "quilt_quilt",
 "first": {"kind": "quilt_feature", "label": "q_cyl"},
 "second": {"kind": "quilt_feature", "label": "q_plane"},
 "branch_policy": "all_branches"}

// intersect_curve：多分支时按最近弦中点单选（前两名距离差须严格大于 selection_margin_mm）
{"op": "intersect_curve",
 "label": "int_qq_pick",
 "mode": "quilt_quilt",
 "first": {"kind": "quilt_feature", "label": "q_cyl"},
 "second": {"kind": "quilt_feature", "label": "q_plane"},
 "branch_policy": "nearest_midpoint",
 "near_point_mm": [10.0, 28.0, 30.0],
 "selection_margin_mm": 1.0}

// intersect_curve：Quilt–基准面求交（原生固定锁定 PRO_CURVE_TYPE_MULTIPLE_SEL + PRO_SURFACE）
{"op": "intersect_curve",
 "label": "int_dp",
 "mode": "quilt_datum_plane",
 "first": {"kind": "quilt_feature", "label": "q_cyl"},
 "second": {"kind": "datum_feature", "label": "plane_xz"},
 "branch_policy": "all_branches"}
```

- `branch_policy` 支持 `all_branches`（默认，逐支列出且多支时 `curve_id=null`）、`require_single`（多支时回滚并报 `INTERSECT_BRANCH_AMBIGUOUS`）与 `nearest_midpoint`（配合 `near_point_mm` 与可选 `selection_margin_mm`，等距平局或余量不足时回滚并报 `INTERSECT_BRANCH_SELECTION_AMBIGUOUS`）。
- `mode="quilt_datum_plane"` 内部固定走 `PRO_CURVE_TYPE_MULTIPLE_SEL + PRO_SURFACE`，`second` 接受 `{"kind":"datum_feature","label":...}` 或 `{"kind":"datum_plane","id"|"name"|"axis"|"normal":...}`（不支持 `datum_plane.label`）。

```json
// surface_curve_offset：显式沿参考面法向偏移（非测地沿面距离）
{"op": "surface_curve_offset",
 "label": "off_pos",
 "source": {"kind": "feature", "label": "src_crv"},
 "surface": {"kind": "quilt_feature", "label": "q_plane"},
 "distance_mm": 6.0,
 "side": "positive",
 "offset_semantics": "kernel_normal_to_surface",
 "branch_policy": "require_single"}
```

- `offset_semantics` 为必填且仅接受 `"kernel_normal_to_surface"`（底层 `PRO_CURVE_TYPE_OFFSET` / `PRO_OFFSET_FROM_SURFACE` 最小树型），`distance_mm` 为内核法向偏移值（mm），**不是**沿曲面的测地距离或曲面弧长；回执固定标注 `geodesic_verified=false`、`on_surface_offset_verified=false`。
- 请求测地沿面偏移、边界偏移（`OFFSET_IN_QUILT` / `PRO_OFFSET_BOUNDARY`）或传入 `kind="edge"` 源引用均在提交前结构化拒绝（`SURFACE_OFFSET_SEMANTICS_UNSUPPORTED` / `SURFACE_OFFSET_SOURCE_UNSUPPORTED`）。`project_curve_chain` 与 `wireframe_chain_loft` 继续保持 Fail-Closed，未开放公开调用。

```json
// creo_surface_loft：2—32 个截面草图，可选 2—8 条第二方向导线
{"sections": ["sec_a", "sec_b"],
 "interpolation": "straight",
 "guides": ["guide_left", "guide_right"]}
```

### 离线检查放样引用

0.55.0 起可用 `creo_surface_loft(mode="preflight_references")` 检查同一零件、同一修订的端点快照。下面两段曲线在 `[5,1,0]` 相接，第二段按反向使用。预期 `status="passed"`，第一截面 `junction_gaps_mm=[0.0]`。计算仅使用快照，`live_verified=false`。

```json
{
  "model_id": "example_part",
  "expected_revision": 1,
  "label": "offline_loft",
  "mode": "preflight_references",
  "sections": [{"kind":"curve_chain","ids":[0,1]}, {"kind":"edge","id":0}],
  "reference_snapshot": {
    "model_id":"example_part", "revision":1, "tolerance_mm":0.01,
    "geometry":[
      {"curve_id":0,"endpoints_mm":[[0,0,0],[5,1,0]]},
      {"curve_id":1,"endpoints_mm":[[10,0,0],[5,1,0]]},
      {"edge_id":0,"endpoints_mm":[[0,0,5],[10,0,5]]}
    ]
  }
}
```

每条链的 `ids` 按绘制顺序列出曲线 ID。独立边使用 `kind="edge"`，即使编号与曲线相同也可区分。可直接复用空间曲线回执的 `endpoints_mm` 或面组测量的 `open_edge_records` 行。`measured_positions` 和 `total_positions` 表明端点覆盖情况。部分位置只有草绘标签和开放声明时，回执为 `incomplete`。断链、分叉或缺少所引用的几何记录会写入 `findings`。

**检查导线穿过截面的位置和顺序（0.58.0 起）**。在 MCP 的 `reference_snapshot` 中设置 `"check_guide_intersections":true`，并在各开放曲线或边的 `geometry` 行增加 `polyline_mm`。每行放 2–1025 个按曲线方向排列的模型坐标系 XYZ 毫米点。首末样点按顺序分别落在 `endpoints_mm` 两端的 `tolerance_mm` 内（默认 0.01 mm）。组链时预检会按端点结果翻转成员，两段折线相接处的采样坐标须相同。MCP 的 `sections` 和 `guides` 放在快照外。CLI 的 JSON 则将它们与 `geometry`、`revision` 和开关放在同一层。省略开关时按端点检查。

已有 `creo_inspect_surface_quality(include_samples=true)` 边接缝回执时，从同一模型和修订的 `seam.samples` 按 `edge_id` 分组、按 `t_self` 升序排列。每条边应有 `seam.samples_per_edge` 个完整的 `point_self_mm`，参数覆盖 0 到 1，再将其作为该边的 `polyline_mm`。`point_other_mm` 是对侧最近点。空间样条的输入控制点和单独的端点也不足以确定曲线内部走向。

新增回执 `guide_mesh.pairs[]` 按从 0 起的 `section_index` 和 `guide_index` 定位输入。已测的每一对都给出 `minimum_distance_mm`、最近点 `section_point_mm` / `guide_point_mm` 及其沿折线的归一化弧长 `section_t` / `guide_t`。各导线的 `orders[].section_order` 按实际穿过顺序列出截面下标。

| `guide_mesh.status` | 如何解读 |
| --- | --- |
| `passed` | 每对折线有唯一可确认的交点（`single`），每条导线按截面正序或倒序穿过。整体反向标为 `reverse`。 |
| `failed` | 某对漏交（`missed`）或多交（`multi_crossing`），或一条导线穿过截面的顺序混乱（`mixed`）。按下标和最近点坐标定位需要调整的几何。 |
| `incomplete` | 缺导线、缺样点、闭环、采样接缝有间隙、切触或重合、两条曲线仅在容差内接近，或多个截面在导线上同一位置相交。位置缺失看 `unmeasured_positions`，相交歧义看 `pairs[].reason`，顺序歧义看 `orders[].direction`。已确认的失败优先报告。 |

单个快照最多提交 32768 个样点。截面总段数乘以导线总段数超过 65536 时，`guide_mesh.reason` 为 `segment_pair_budget_exceeded`，该次检查为 `incomplete`。结果只覆盖所给采样折线，采样间的样条形状、曲面再生和相切条件须由 Creo 核验。

在仓库根目录可直接运行以下两份快照。正例的四对折线各有一个交点。负例只将第二条导线的一个内部样点抬高 1 mm，回执中 `section_index=1, guide_index=1` 为 `missed`，最近距离约 0.84 mm。CLI 在通过时退出码为 0，失败或证据不足时为 1。将文件路径改为 `-` 可从标准输入读取 JSON。`--example` 输出端点检查的输入样例。[正例快照](../../examples/loft_preflight/cover_pass.json) · [负例快照](../../examples/loft_preflight/cover_missed.json)

```powershell
python -m creo_mechdog.loft_chain_preflight examples/loft_preflight/cover_pass.json
python -m creo_mechdog.loft_chain_preflight examples/loft_preflight/cover_missed.json
```

### 创建放样曲面

`creo_surface_loft`（`surface_loft`）已公开：2—32 个截面草图按提交顺序建一张边界混合曲面，两截面为直纹（`interpolation="straight"`），三截面及以上由内核拟合成一张光滑面，必须显式 `interpolation="smooth"`。`guides` 是可选第二方向：2—8 个草图、每条恰好一条非复合曲线、不得与截面重复；只给一条导线在校验层直接拒绝（实测单条 2DIR 曲线能建特征但不再生）。导线是否穿过截面由内核判定，不穿过就再生失败而不是被忽略。`creo_loft` 本身仍只接受 `mode="add"`，`mode="surface"`、`cut` 与 `new_body=true` 都在入队前拒绝，实体放样与曲面放样是两条独立路线。

**`creation_route`（BUG-120）**：省略或传 `element_tree` 时保持上面的 2—32 截面、2—8 导线与边界条件语义。`resident_panel` 是 Creo 10 / release 42 的独立后端。0.28.0 的认证 profile 是 `creo10-bbl-candidate-2`（仅第一方向 2—8 个草图标签）；2026-11-19 起公开认证 profile 为 `creo10-bbl-candidate-3`（candidate-2 的超集，后者保留为独立认证记录）：第一方向 **2—8 个 MCP 自有草图标签**（每个标签一条开放非复合曲线），或把一个只在首/末的收敛点 `{"kind":"datum_point_feature","label":"..."}` 作为端点（每个放样最多一个）；可选第二方向 **2—8 条导线**；单次最多 **11 个位置**（7 曲线 + 1 点 + 3 导线的上限；已分别验收 7 曲线 + 3 导线 = 10 与 7 曲线 + 1 点 = 8）；2 截面直纹，3 截面及以上需 `interpolation="smooth"`；不接受边界条件或模板。**点与导线不能同时出现在一个特征里**：Creo 10 在该组合上选择成功后再生失败，所以点收敛段要作为共享末截面的第二个放样提交（两段式球鼻艏实例见 BUG-120 T-D）。它需要已部署并注册的 panel callback（protocol 4 / loader ABI 2），缺 profile、部署不匹配或形式超出认证范围时在**提交前**拒绝（profile 没有 `second_direction_macro` 时，带 `guides` 的请求不会建作业），**不回退** `element_tree`。`creo10-bbl-candidate-1` 仍是未认证录制件，仅供开发驱动 `CREO_MECHDOG_PANEL_CANDIDATE` 使用。

**受限公开 `control_points`（FEAT-271，仅 `resident_panel`）**：仅支持 **2 个开放非复合曲线截面、无导线、1—2 组控制点、且常驻回调就绪（`protocol=4`）**。写法为 `[[{"section": 0, "t": 0.79}, {"section": 1, "t": 0.50}]]`（每组覆盖截面 `0` 与 `1`，`t∈[0, 1]`，同截面多组 `t` 严格递增）。执行器自动按弧长比例创建曲线基准点并写入面板控制点表。超出任一边界（非 `resident_panel`、`>=3` 截面、带 `guides`、`>=3` 组、含收敛点截面、回调未就绪或参数越界/重复/逆序）均在提交前返回结构化错误码（`LOFT_CP_ROUTE` / `LOFT_CP_SECTION_COUNT` / `LOFT_CP_GUIDES_UNSUPPORTED` / `LOFT_CP_SET_COUNT` / `LOFT_CP_POINT_SECTION` / `LOFT_CP_RANGE` / `LOFT_CP_DUPLICATE` / `LOFT_CP_ORDER` / `BLEND_CALLBACK_SETUP_REQUIRED`），禁止静默降级。`normal`/`curvature`（G2）仍保持 Fail-Closed。

已识别为 release 41 或 42 的会话中，`element_tree` 仅在当前执行器已有内核完成成功记录时开放。默认请求和 `accept_unverified_completion=true` 使用同一门槛。查询 `creo_capabilities` 可分别检查元素树准入与面板认证状态。

**截面/导线的已有几何引用（FEAT-065 M3；2026-11-11 Creo 12.4.0.0 实机验收通过）**：`sections`/`guides` 的元素除草图标签或特征 ID 外，还接受下列既有裸引用，不加 `reference`/`chain` 包装，每个元素对应一个链容器：

```json
// 截面：已有曲线（如 project_curve 回执的 curve_id）或边；首/末截面可为一个收敛点
{"sections": [{"kind": "edge", "id": 12}, {"kind": "edge", "id": 13}],
 "guides": ["guide_left", "guide_right"]}
{"sections": [{"kind": "curve", "id": 41}, "sec_b"]}
{"sections": ["sec_a", "sec_b", "sec_c", {"kind": "datum_point_feature", "label": "tip"}],
 "interpolation": "smooth"}
```

- `{"kind":"curve","id":N}`：一条 `PRO_CURVE` 几何 ID（`creo_inspect_model(section="feature_geometry")` 中 type 62，或 `project_curve` 的 `curve_id`）；复合曲线不拒绝，回执 `section_sources[i].composite` 标出。
- `{"kind":"edge","id":N}`：一条边的几何 ID；回执给出 `adjacent_surface_ids`（边两侧的面，quilt 边界边只有一侧）。`creo_inspect_model` 的 `edges` 只枚举实体面上的边；**quilt 边的 ID 从 `creo_measure_surface_group` 回执的 `group.open_edge_records` 取**（FEAT-065 T1b，2026-11-11 Creo 12.4.0.0 实机验证：两张曲面带的 8 条开放边全部列出，按端点取到两条顶边）：每条开放边给出 `edge_id`、`surface_id`、所属 `quilt_id`、`length_mm` 与两端点 `endpoints_mm`，按端点坐标挑边。最多列 32 条，`open_edge_records_total` 恒等于 `open_edges`，`open_edge_records_truncated=true` 表示有边没列出，减少一次测量的 quilt 数即可看到其余边；模型单位换算未知时 mm 值为 null、ID 照列。
- 收敛点 `{"kind":"point","id":N}` 或 `{"kind":"datum_point_feature","label":...}`（单点 `datum_points` 特征）：只能放在 `sections` 第一项或最后一项，每个放样最多一个，不能作导线。原生用 `ProCrvcollection.h` 文档化的 `PRO_CURVCOLL_ADD_POINT_INSTR` 把点放进链容器；`Probbl.h` 没有说明链容器能装点，这条路线由 2026-11-11 实机证明可用。
- 每个元素一个几何项：一个截面只装一条曲线或一条边，多条边拼成的闭合截面暂不支持（草图截面仍可是两条曲线的闭合轮廓）。
- 提交前拒绝：点出现在中间位置或导线里、两个点、几何 kind 带 `label`、多余字段、`quilt`/`surface` 等非链 kind、同一引用重复或既作截面又作导线。只有原生能判定的（ID 不存在、类型不对、标签不是单点基准点）在作业中以 `SURFACE_LOFT_INPUT_REJECTED` 失败并回滚，失败记录带 `failed_loft_input`（`role`、`index`、`slot`、`request`、`reason`、`query_code`、`use_instead`）；ID 实际是另一种几何时，消息直接给出可用写法。
- 回执新增 `section_source_kinds`/`guide_source_kinds`（`sketch`/`curve`/`edge`/`point`）、`section_geometry_ids`/`guide_geometry_ids`（每个链容器实际装入的几何 ID）、`section_sources`/`guide_sources`（逐项来源记录，曲线/边/点来源带 `live_verified=true`）与 `convergence_point`。`unverified_input_forms` 为兼容旧回执保留，四种形态均已实机验证，恒为 `[]`。`section_curve_ids`/`guide_curve_ids` 保持原义，只列曲线 ID。旧的纯草图计划行为与回执原有字段不变。
- 实机数值（2026-11-11，Creo 12.4.0.0，40 项检查全部通过）：两条曲面带顶边作截面、两条草图导线，补面 800 mm²，接缝 gap 0，截面边不再是开放边；`project_curve` 曲线作首截面，直纹面积 1131.37 mm²；三个 YZ 椭圆截面沿 X 排列 2075.38 mm²，末端加收敛点后 2415.05 mm²、x 延伸到 60 mm；不存在的边 ID 以 `SURFACE_LOFT_INPUT_REJECTED` 失败，中间位置的点在提交前拒绝。四个成功用例均通过保存重载核验。

**边界相切（FEAT-065 M4，`boundary_conditions`；2026-11-11 Creo 12.4.0.0 实机测定）**：截面来源是边时，可以让放样面在首、末截面处与该边所在的面相切。

```json
// 两张曲面带的顶边作首、末截面，两端都与各自曲面带相切
{"sections": [{"kind": "edge", "id": 53}, {"kind": "edge", "id": 85}],
 "boundary_conditions": [{"boundary": "first_section", "condition": "tangent"},
                         {"boundary": "last_section", "condition": "tangent"}]}
```

- 每项是 `{"boundary": ..., "condition": ...}`，最多 4 项，同一边界只能出现一次。
- 只公开 `condition="tangent"`，且只能用于 `first_section`/`last_section`；该截面必须是 `{"kind":"edge","id":N}`，且这条边只有一个相邻面（quilt 边界边，ID 从 `open_edge_records` 取）。相邻面由原生按边自动解析，不另给参数。
- 相切方向固定为「顺着相邻面延伸」，没有翻转或权重参数。方向由边界决定，与边的走向、面的法向无关：把其中一张曲面带的草图线反画（边方向和面法向都翻转），结果完全相同。
- `condition="free"` 可用于任何边界，不写入任何元素，等同于省略。
- 提交前拒绝：`curvature`（候选值实测把形状改成 915.99 mm²，但接缝仍是 90°，不是曲率连续）、`normal`（候选值在实测几何上与 `free` 一样仍是平面，无法区分）、`first_guide`/`last_guide` 上的非 `free` 条件（导线边界未测）、来源不是边的截面上的 `tangent`。原生在建特征之前再检查一次，手写计划绕过校验时以 `SURFACE_LOFT_BOUNDARY_CONDITION_REJECTED`（`reason="not_available"`）拒绝；边有两个相邻面时以同一前缀、`reason="adjacent_face_count"` 失败，均不产生特征。
- 回执 `boundary_conditions[]` 逐项回显 `boundary`、`condition`、`edge_id`、`surface_id`；写入的项另有 `status="written"`、`tnc_index`、`tan_cond_type`、`stretch`、`connect_chain="kernel_default"`。`LoftBoundaryCondition` 可选 `stretch∈(0,5]`（缺省 `1.0`），用于调节 `first_section`/`last_section` 的 `tangent` 拉伸权重；`0`、`<=0` 或 `>5` 在提交前拒绝。
- 已有零件免常驻回调追加放样（`v0.110.0+`，`FEAT-094`）：可通过 `loft_append.append_loft_callback_free（内部 Python 辅助函数，非公开 MCP 工具或 plan op）` 配合 `import_geometry(mode="add"|"cut"|"new_body")`（见 [工具外层形状、预检与导出参考](tools_and_preflight.md#几何导入import_geometrybug-124--feat-094)）向已有零件原地追加 2–8 截面平滑或 2–6 截面直纹放样。
- 实测：两张 40×10 mm 竖直曲面带相距 20 mm，用两条顶边作截面、不加导线。自由时补面为 800 mm² 平面，与曲面带成 90°；两端 `tangent` 时补面成拱形，982.5888 mm²，包围盒 z 最高 15.12 mm，与两张曲面带分别 JOIN 后用 `creo_measure_surface_curvature` 测得接缝法向夹角均为 0.0°（`within_g1=true`）。

**建面前网格预检（FEAT-101 3A/3B，`precheck`；两条路线共用，原生核心 `native/loft_precheck.h` 离线验证，实机证据见 FEAT-101）**：请求带导线时，原生在特征尚未存在（面板路线：对话框尚未打开）时，按各路线已解析的真实几何采样截面与导线（曲线 `ProCurveXyzdataEval`、边 `ProEdgeXyzdataEval`；点截面保留位置不采样），检查每条导线是否与每个开放截面**恰好相交一次**、各导线穿过截面的**顺序是否一致**。

- 判定：最近距离 ≤ 0.5 mm（`tolerance_mm`，按模型单位换算为 `tolerance_native`）记一次相交，相邻采样段上的同一交点合并；折线报 0 次相交的对再用真实曲线做一次最小距离复核，擦边（相切）也算一次相交，不算漏交。漏交（`missed`）、多交（`multi_crossing`）、穿过顺序与截面顺序不一致（`mixed`）阻断；与多数导线方向相反（`reversed`）**只报告不阻断**：FEAT-101 3B 在本机 Creo 10 面板路线实测，同一条直线导线分别按正向与反向存储，放样得到的面在 400 个 UV 采样点、8 种 UV 朝向下最大偏差 0.0 mm、内部截线一致（`kernel_aligns_reversed_guide`），即内核按截面顺序自行对齐导线，因此该 finding 永远 `blocking=false`，`report.blocking` 也不因 `suggested_reverse` 非空而为真，`suggested_reverse` 仅作参考；全部导线同向（含全反向）同样不阻断。闭合截面（草图两曲线闭合轮廓，或采样端点重合）记 `closed_unchecked`、无法采样的曲线记 `unverified`，只列出不判定、不阻断。
- 成功与失败记录都带 `precheck`：`summary`（`sections`/`guides`/`pairs`/`ok_pairs`/`missed_pairs`/`multi_crossing_pairs`/`closed_unchecked_pairs`/`unverified_pairs`/`findings`/`suggested_reverse`）、`orders[]`（每条导线的 `direction`=`forward|reverse|mixed|single|unknown`、`guide_parameters`、`section_numbers`、`section_order`、`reason`）、`findings[]`（`kind`、导线/截面序号与标签、`curve_id`/`feature_id`、`crossings`、`min_gap_mm`、`guide_t`/`section_t`、中文 `message`）、`suggested_reverse[]`（`index`/`number`，按请求的导线列表计）、`closed_unchecked[]`、`unverified[]`。完整记录另有逐对 `pairs[]`（`kind`、`crossings`、`min_gap_mm`、`hits[]` 含交点参数与 mm 坐标、`grazing`）；`creo_get_job` 紧凑视图与失败状态去掉 `pairs`。没有导线时 `status="skipped"`。
- 阻断时作业以 `SURFACE_LOFT_PRECHECK_REJECTED` 失败，消息列出每条 finding 的中文文案与处置指引，例如 `第 2 条导线漏过第 2 个截面（最近距离 5.00 mm）`、`第 2 条导线与第 2 个截面相交 2 次（导线参数 t=0.40, 0.60）`、`第 2 条导线穿过截面的顺序为 2,3,1，与截面顺序不一致`；序号按请求里的截面/导线列表从 1 计（点截面占位）。此时不产生特征、面板未打开。`reversed` 不在其中：它出现在**成功**记录的 `findings[]`（`blocking=false`）里，文案为 `第 2 条导线方向（reverse）与第 1 条导线（forward）相反，不阻断（放样按截面顺序对齐导线）`，`orders[]` 如实记录该导线的 `direction="reverse"` 与 `section_order=[3,2,1]`，`suggested_reverse=[{index: 1, number: 2}]` 仍列出供调用方参考；作业照常放样、保存并重载验证。样条导线的存储方向由几何决定而非绘制点序（3B 样条组实测点序反转后存储方向与面均不变），因此想改变 `reversed` 报告只能改导线几何本身，但无需为此修改：面不受影响。元素树路线共用同一策略，但本机 Creo 10 的树路线放样本身无法完成 blend（BUG-135），其 reversed 行为未经实机验证。
- **路线能力与相切边界（FEAT-101 3C）**：`resident_panel` 的录制序列只覆盖 Curves 页，没有 Constraints 页步骤，因此 `boundary_conditions` 与 `template` 在准入阶段（`surface_ops`）即被拒绝，消息为 `creation_route='resident_panel' does not accept boundary_conditions …`，不产生作业、面板不打开；本次实机复核确认 `refused=true`、`new_jobs=0`。相切边界只能走元素树路线（FEAT-065 M4），而本机 Creo 10 的元素树放样无法完成 blend（BUG-135），所以**本机无法获得相切边界**；能力声明见 `creo_capabilities` 的 `surface_loft.routes.resident_panel.capabilities`（`precheck=true`、`auto_reverse=false`、`guide_tangent=false`）与 `unsupported`。Constraints 页的控件名已在 Creo 资源中找到线索（`bbl_tanconds`、`BoundariesTbl`、`Ybbl_tanconds#edge_alignment@PANEL`），但仪表板属于 ODUI 功能区，本机合成输入无法点击、也无法通过 GUI 录制，故该原型停在“未验证”，不据此开放能力。

`extrude(mode="surface")`、`revolve(mode="surface")`（含局部角度）以及曲面特征上的 `axis_pattern` 已有 Creo 10 报告方实机正证据；它们不替代多截面放样或 quilt 合并。`creo_quilt_merge` 自 0.19.0（FEAT-039 H03）起已公开：只支持两片相接/相交 quilt 的 JOIN，在 `target` 上原地重剪（`result_quilt_source="retrimmed_target_quilt"`）。**merge/mirror/trim 的结果在 BUG-143 起可由特征标签重新引用**：原生把该标签解析为操作实测的结果 quilt（同计划内），回执同时给出 `quilt_id`；无法唯一定位结果 quilt 时明确拒绝并附候选，不按 bbox 或最近 quilt 猜测。2026-11-21 本机 Creo 10 实机：`quilt_merge` 结果标签被同计划的 `solidify` 消费，`target_quilt_id=71`、体积 785.3981633974481 mm³、保存重载通过；`surface_fill` 标签同样可被引用（开放 quilt 被正确拒绝）。`creo_surface_loft` 的 `resident_panel` 路线自 2026-12-01（BUG-034）起同样登记放样标签：此前该路线从不登记别名，同计划 `trim` 与后续作业的 `thicken` 都报 `Unknown feature label`；修复后本机 Creo 10 实测同计划修剪 400 mm²、跨作业加厚 1600 mm³，均重载通过。该路线的放样记录同时给出保存重载后测得的 `surface_area_mm2`、`quilt_closed_native`、`feature_type`、`quilt_ids` 与 `has_solid_before`/`has_solid_after`（`outcome_measurement_source="saved_reloaded"`，同计划放样后再修剪时面积为修剪后的值）。标签别名按作业持有，**跨作业**应使用前一次回执发布的 `quilt_id`，或继续引用**原始 target** 的标签或几何 ID；旧版本解析 merge 特征标签会得到 `ProFeatureGeomitemVisit -4`（2026-11-10 Creo 10 上报，见 BUG-115）。修剪结果 quilt 通过特征标签再次引用、弯曲 quilt 的偏置距离读回与保留侧的几何判据仍未闭环；需要从当前模型的 `inspect_model(section="quilts")` 获取实际几何 ID，不能把请求值当成实测值。

## 合并面组中缝测量

FEAT-271 Task 1.1C 开发分支。先用合并后当前修订的面、面组或边定位接缝。合并可能抹掉内部边，旧边 ID 仍能配对位置也不能证明新面的平顺性。

`creo_inspect_surface_quality` 的三种接缝输入互斥，均可另传 `faces` 做面质量检查。离线快照不能混用在线目标。

|几何状态|输入与定位|
|---|---|
|两个独立开放边|沿用 `edges=[e1,e2]` 双向采样。|
|两个不同邻面的共享边|传 `shared_edge={"kind":"edge","id":N}`，按边参数从 0 到 1 采样。若仅一个邻面则拒绝。|
|中缝融合或保留为内边|传 `seam_plane={"origin":[0,0,0],"normal":[1,0,0]}` 和一个目标。原点单位 mm，法向非零，正负两侧分别记 A/B。|

目标可为 `seam_faces=[{"kind":"surface","id":N}]`（一个面或两个相邻面），也可为 `seam_quilt={"kind":"quilt_alias","alias":"outer_q"}`，支持现有面组引用。更大的面组请显式选取中缝附近的一对面。纯面组的开放边可从 `creo_measure_surface_group` 的 `open_edge_records` 获取，内部边不在该表中。双面模式成功时可从 `seam.edge_ids` 读取当前共享边，单面截线没有边 ID。

单面模式求裁剪边界与平面的交点，以两端弦向参数和剖切平面方程在曲面参数域内求根。要求单一开放分支且能用弦向坐标排序。闭环、多分支、相切退化、多个共享边和跨多条边的链不在验收范围。双面模式要求所选两面有唯一位于该剖面内的共享边。探测使用面内有效性检查，端点仅沿路径内移辅助判别，测量位置保留端点。测量不建特征、不保存、不推进修订。

新增模式每站检查两侧一次，`edge_samples` 默认 33（5–129），不重复计为 66。核对 `position_samples`、`side_a_valid_samples`、`side_b_valid_samples`、`angle_samples`、`curvature_samples`。G1 读取 `max_normal_angle_deg` 与 `sampled_g1.status`。G2 读取 `sampled_g2` 下的 `max_abs_curvature_diff_per_mm`、`relative_curvature_diff_at_worst` 和 `worst_station`。缺侧或覆盖不足返回 `incomplete`，导数不足不能判 G2 通过。折痕导致 G1 失败时 G2 失败、曲率差为 null。摘要保留结论和计数，`include_samples=true` 提供逐站导数。有限采样不证明站间连续性。

## 双边接缝的采样 G1

用 `creo_inspect_surface_quality` 指定两条各有一个邻面的开放边。相切接续要求两侧沿接缝贴合，横跨接缝时切平面方向连续。回执 `seam.sampled_g1` 使用本次测量的间隙容差 `tolerance_mm` 和横向折角容差 `angle_tolerance_deg`，默认分别为 0.01 mm 和 0.5°。与限值相等时算作容差内。

| `status` | 含义 |
| --- | --- |
| `passed` | 两个方向均从参数 0 到 1 连续配对，每个采样站都有有效间隙和折角，两项最大值均在容差内。曲边弦长近似可能使 `coverage_ratio` 略小于 1，完整覆盖按参数范围及采样数判断。 |
| `failed` | 至少一处已测间隙或折角超限，或存在已成功求得最近点却无法配对的采样站。即使其他位置角度缺失，这些反例仍成立。用同一回执的 `worst_gap_mm`、`worst_angle` 和双向 `coverage[].ranges` 定位。 |
| `incomplete` | 剩余证据不足以判断整条接缝。例如四个端点均缺角度时，内部测得 0° 也只能说明已测位置贴合。详见 `reasons`，有明细时 `first_unmeasured_by_edge` 给出每条边首个未测全的参数。 |

默认摘要包含结论，`include_samples=true` 可取得各采样站。原有 `seam.state` 描述配对部分。采样间的连续性和 G2 曲率连续性超出本检查范围。

用安装项目的 Python 可重放保存的工具回执、单个操作或仅含一个接缝检查的原生结果。输入路径可换为 `-` 读取标准输入。退出码 0 表示通过，1 表示不通过或证据不足，2 表示输入无效。

```powershell
python -m creo_mechdog.seam_g1 native_result.json
```

## 双边接缝的采样 G2

在线模式（FEAT-271 Task 1.1A）直接调用 `creo_inspect_surface_quality(model_id=..., edges=[边A, 边B], ...)` 且不传 `offline_g2_snapshot`：原生在接缝配对采样的同时采集两侧 `jet_self` / `jet_other`（含 `du, dv, duu, duv, dvv`），并在本地由同一 `seam_g2` 判定逻辑输出 `seam.sampled_g2`。默认摘要（`include_samples=false`）保留 `seam.sampled_g2` 结论、最大绝对曲率差 `max_abs_curvature_diff_per_mm`、相对差 `relative_curvature_diff_at_worst`、`worst_station.point_mm` 与 `measured_stations` / `expected_stations`；传 `include_samples=true` 可额外取得 `seam.samples` 明细与双侧导数。`curvature_tolerance_per_mm`（默认 `0.005` 1/mm）控制法曲率跳变限值，`relative_epsilon_per_mm`（默认 `1e-9` 1/mm）保护相对差分母，两侧曲率均接近零时不会除零。要求 `g1_status="passed"` 且双向覆盖完整才返回 `passed`；G0/G1 已失败保留 `failed` 并将 `max_abs_curvature_diff_per_mm` 置 `null`（仅 G1 折角超限判 `tangent_plane_mismatch` 时已测曲率差仍按实测报告）；缺导数、参数化退化或覆盖不全且无已证实反例时返回 `incomplete`。

离线模式在 `creo_inspect_surface_quality` 的 `offline_g2_snapshot` 中传入与工具参数相同的 `model_id`、项目指定的 `curvature_tolerance_per_mm`（单位 1/mm）以及下列一种几何输入。这个模式在本地计算，不连接 Creo。返回值在 `sampled_g2` 中。

- **两张双三次 Bézier 曲面片**。用 `patches` 提供两张非有理曲面片，每张的 `control_points_mm[u][v]` 为 4×4 个模型坐标系 XYZ 控制点。`boundary` 取 `u0`、`u1`、`v0` 或 `v1`，指定固定哪个参数以及取 0 端还是 1 端。为两条开放边分别按弧长取站，再在另一条三次边界上寻找最近点。程序自动判断同向或反向并检查两侧覆盖。可保留 `reverse` 以指定参数读数方向。默认每侧 33 站，可在 5–129 之间设置 `stations`。快照中的 `tolerance_mm` 默认为 0.01，`angle_tolerance_deg` 默认为 0.5。
- **带双侧导数的测量回执**。保留原始 `seam`、双向覆盖和 `seam.samples` 明细；每个已配对站的 `jet_self`、`jet_other` 分别对应本行 `point_self_mm`、`point_other_mm`。两者均含 `du,dv,duu,duv,dvv` 五个模型空间 XYZ 向量，即曲面位置对各自局部 UV 的一、二阶导数，位置单位统一为 mm。更早的原生历史回执未采集这五个向量（当前在线 `edges` 回执已采集）；仅有面内 UV 栅格的主曲率摘要无法补齐接缝数据。

先检验两侧贴合和相切，再比较同一切平面方向的有符号法曲率。计算会对齐法向，并通过最小旋转对齐容差内的两侧切平面；`max_jump_per_mm` 是所有已测站及所有单位切向上的最大绝对曲率差。数值等于容差时通过。查看 `worst_station` 可定位最差站，`measured_stations` 和 `expected_stations` 表明覆盖情况。已证实的 G1 失败或超限曲率差返回 `failed`；没有反例但缺导数、参数化退化或覆盖不全时返回 `incomplete`；所有采样站通过才返回 `passed`。采样站之间的行为仍需另验。

曲面片回执中的 `pairing.direction` 为 `forward` 或 `reverse`，方向未定时为 `null`。`pairing.max_sample_gap_mm` 是双向采样所见的最大最近距离。`worst_station.point_mm` 定位 G2 差异，`t_self`、`t_other` 分别是该位置在两侧的参数；改变控制点间距后参数值可以不同。容差内有多个局部最近点、端点方向不明或配对顺序折返时，详见 `pairing.issues`。缺少唯一对应而又没有确定反例时返回 `incomplete`。若曲率差在浮点舍入精度内并列，以模型坐标字典序选择报告位置。对曲面片的正角度及曲率限值，比较时保留 16 个浮点末位单位的舍入余量，实测值照常输出。

下列样例将平面与抛物柱面沿一条直线相切连接。接缝处两侧法向一致，横向法曲率分别为 0 和 0.05/mm。在 0.001/mm 容差下应返回 `g1_status="passed"`、`status="failed"`。将第二张片四行控制点的 X 坐标依次从 `[0,1,2,3]` 改为 `[3,2.7,0.3,0]`，17 站仍全部配对，方向为 `reverse`，曲率差仍约为 0.05/mm。[控制点示例](../../examples/seam_g2/tangent_parabolic_strip.json)

```powershell
python -m creo_mechdog.seam_g2 examples/seam_g2/tangent_parabolic_strip.json --tolerance-per-mm 0.001
```

CLI 也可读取保存的质量回执或单接缝 `native_result.json`。输入路径换成 `-` 可从标准输入读取。退出码 0 表示通过，1 表示失败或证据不足，2 表示输入无效。

## 裁剪面域 K/H、局部凹曲率半径与 Draft

FEAT-271 Task 1.1B 起，`creo_inspect_surface_quality` 传入 `faces=[{"kind": "surface", "id": <面ID>}, ...]`（每次 1–8 个面，可与 `edges` 同传或单传）即可检查逐面曲率、局部加厚风险与拔模角，结果在 `smoothness.faces[]`（只读，`revision` 不变）：

- **有效 UV 域采样**：按 `[u_min, u_max] × [v_min, v_max]` 取 `smoothness_density`（默认 15，共 `density²` 个点）的 UV 中心栅格，先用 `ProSurfaceUvpntVerify` 判定裁剪面域归属。只有确认在面域内的点计入 `measured_samples` 与曲率统计；面域外点计入 `outside_contour_count`（不进入曲率计算）；`inside` 查询失败或曲率求值失败计入 `failure_count`。守恒关系为 `measured_samples + outside_contour_count + failure_count == density²`。
- **曲率 `curvature`**：主曲率 `kmax >= kmin` 来自 `ProSurfaceXyzdataEval` 导数与法向（长度量纲已按单位比例换算为 mm，曲率为 1/mm，`gaussian_k_per_mm2` 为 1/mm²）。`curvature` 输出高斯曲率 K 与平均曲率 `H=(k1+k2)/2`（`mean_h_per_mm`）的最小/最大值及对应三维点/UV（`min/max_gaussian_k_per_mm2`、`min/max_mean_h_per_mm` 及 `_point_mm`/`_uv` 字段）、`shape_distribution`（`convex`/`concave`/`saddle`/`near_planar` 的样本数与占比）和符号变号 `sign_changes`（`gaussian_k` 或 `mean_h` 变号的相邻点对与 `midpoint_mm`）。`complete` 为 `true` 仅当无失败样本。面级另输出 `max_abs_curvature_per_mm`、相邻点曲率跳变 `max_jump_per_mm`/`median_jump_per_mm` 和 `hotspots`。只陈述实测分布，不作主观凹瘪结论。
- **局部凹曲率与加厚风险**：约定 `kernel_surface_normal`（`smoothness.normal_convention` 字段注明），正主曲率视为凹（`positive_principal_curvature_is_concave`）。`local_min_concave_radius_mm = 1/kmax` 取正主曲率样本中的最小凹半径，瓶颈位置在 `local_min_concave_radius_point_mm`；全部为凸/近平面时凹半径为 `null`，风险为 `pass`。有凹半径时：半径 `<= 0.8 * wall_thickness_mm` 判 `hard_fail`，`< wall_thickness_mm` 判 `warning`，其余为 `pass`；存在 UV/曲率求值失败时不发布风险结论（为 `null`）。`wall_thickness_mm` 默认 `2.5` mm，`curvature_epsilon_per_mm` 默认 `1e-9` 1/mm。该等级只表示局部加厚风险，不保证全局加厚无自交。
- **拔模角 `draft`**：传入非零 `pull_direction`（自动单位化）后启用。`draft_angle = asin(dot(kernel_surface_normal, unit_pull_direction))`（度），正角=正常出模方向，负角=倒扣（`draft.convention` 与 `smoothness.draft_convention` 说明）。输出 `min_angle_deg`、`max_angle_deg`、`measured_samples`、`failure_count`、`negative_samples`、`below_tolerance_samples`（小于 `draft_tolerance_deg`，默认 `0.0`°）及最小角位置 `worst.point_mm`/`worst.angle_deg`、`max_angle_point_mm`。开 Quilt 的法向朝向由内核曲面参数化决定，不伪装成实体外法向；需要按固定外法向解读时应先确认曲面朝向。

## quilt closure 的三种含义（DEV-098）

`closure`（`creo_inspect_model(section="quilts")`、`quilt_merge`、`solidify` 回执）
来自原生 `ProQuiltVolumeEval`（`native/surface_measure.h`），只有三类结果：

| 回执 | 含义 | 不能推出 |
| --- | --- | --- |
| `available=true`、`query_code=0` | 内核返回了体积 | 边界拓扑闭合（单片封盖面也可返回体积） |
| `reason="quilt_is_open"`（内核码 `PRO_TK_INVALID_TYPE`） | 该 quilt 对体积求值开放 | 一定不能实体化 |
| `reason="quilt_volume_eval_failed"`（外部 Creo 10 实测 `-62`） | 体积求值失败 | 边界不闭合，或 `solidify` 一定失败 |
| 缺块 / `unit_scale_unknown` | 未知 | 任何 true/false |

已记录的实测（0.32.0 外部 Creo 10）：3 面壳体 `closure` 为 `-62`/
`quilt_volume_eval_failed`，同一 quilt 的**单步** `solidify` 仍 `succeeded` +
`committed`；单片封盖 `surface_fill` 报 `closed: true`，几何上并不是闭合壳体。
因此：

- **拓扑闭合**看只读 `creo_measure_surface_group`（`state`、`boundary_closed`、
  `open_edge_records`），不是 `closure`；
- **能否实体化**只看实际 `solidify` 记录的 `execution_status`/`effect_status`；
- 未知保持 `null`；`creo_mechdog.diagnostic_semantics.closure_semantics()` 与本文件
  都不把它折算成 true/false。

## 已验证的分步曲面路径：开放壳体封口并实体化（DEV-098 引用）

来源是 0.32.0 外部报告（Creo 10.0.0.0，`release_numeric=42`）的球鼻艏案例，
原件已归档（Git 标签 `archive/pre-docs-cleanup-v0.60.1` 下的 `docs/validation/feedback-0.33.0-2026-11-21/`）；**本仓库本批未实机复验**，
不能当作本机或当前版本已验收。

`surface_boundary_fill` 仍不可用（见 `UNAVAILABLE_OPERATIONS`；`v0.122.0` Creo 10.0.0.0 实机双路径探针证实免常驻回调 Route A `create_code=0 / extract_code=-18`、Route B `Probbl.h` 直建 `create_code=-2`［`TAN_COND_TYPE=0/1/2`］）；开放壳体封口用常驻回调 `creo_surface_loft` 或「闭合双 `b_spline` 草图 + `surface_fill` + `quilt_merge`」。

## 曲面延伸、删除体与删除面组（`v0.122.0` / `FEAT-259`）

- **`surface_extend`**（`PRO_FEAT_EXTEND=989`，Creo 10 `INCOMPLETE` + `ProFeatureElemtreeExtract` 实测元素树）：通过 `quilt` + `edge_near=[x,y,z]`（或 `all_boundary_edges=true`，或显式 `reference`/`edges`）延伸单侧开放边界边。仅开放 Creo 10 实测验证的两种 `extend_type`：`"same"`（2，默认，同曲率延伸）与 `"tangent"`（3，线性相切延伸）；`type=0`（再生 `status=6`）与 `type=1`（`create_code=-1`）保持 Fail-Closed。
- **`delete_body`**（`PRO_FEAT_REMOVEBODY=1307`）：通过 `body_label`、`body_id` 或 `bodies[]` 移除多实体零件中的指定活动实体，保留其余实体与历史可再生。
- **`delete_quilt`**（`PRO_FEAT_RM_SURF=1243` + `PRO_SURFCOLL_QUILT_SRFS`）：移除目标面组全部表面。Creo 会在 `ProSolidQuiltVisit` 保留 0 面空槽，回执以 `target_quilt_removed=true`、`target_quilt_after_face_count=0` 与 `after_non_empty_quilt_count` 判定。
- **`extrude(mode="surface")` 与同计划修剪链**：`ProExtrude.h` 表 4.2/注 4 允许曲面拉伸使用 `draft_angle` 与 `depth2_type="blind"/"to_surface"`（已放开校验并实机验证）；旧版 `BUG-115` 同计划 `surface_fill -> surface_trim -> thicken` 拦截已于 `0.122.0` 解除（Creo 10 实机 `1200 -> 900 -> 600 mm² -> 1200.0 mm³`）。

| 步骤 | 工具 | 关键参数 | 该报告中的产出 |
| --- | --- | --- | --- |
| 1 | `creo_surface_loft`（`creation_route:"resident_panel"`） | 7 截面 + 末端点 | quilt 144 / 490,915.028962 mm² |
| 2 | `creo_mirror` | `target:{kind:"quilt",id:144}`、`plane:{id:4}` | quilt 155 |
| 3 | `creo_quilt_merge` | target 144 + tool 155 | quilt 144 → 2 面 / 981,830.165755 mm² |
| 4 | `creo_create_sketch` + `surface_fill` | 闭合双 `b_spline`（plane id 41） | quilt 196 / 59,827.268099 mm² |
| 5 | `creo_quilt_merge` | target 144 + tool 196 | quilt 144 → 3 面 / 1,041,657.460478 mm² |
| 6 | `solidify` | `reference:{kind:"quilt",id:144}`、`mode:"add"`、`new_body:true`、`side:"positive"` | 实体，54,905,286.63066032 mm³ |

三条规则（同一报告实测）：

1. `merge`/`mirror`/`trim` 的结果在 BUG-143 起可继续用 feature label 引用：原生把该 label 解析为操作实际测量到的结果 quilt，回执同时给出 `quilt_id`；无法唯一确定结果 quilt 时在提交前或执行中明确拒绝并附候选，不按 bbox/最近 quilt 猜测。该解析在目标 Creo 实机核对前，`{kind:"quilt",id:N}` 仍是唯一已证实的引用方式（旧版本解析 label 会 `ProFeatureGeomitemVisit -4`）；
2. 不要把这几步放进同一个 `operations` 数组；
3. 每次 `quilt_merge` 后重新 `creo_inspect_model(section="quilts")` 取当前
   `quilt_id`，不复用合并前的假设。

`creo_mirror` 的 `references` 只接受镜像项：`curve`、`axis`、`quilt`、`csys`、
`point`、`datum_plane`、`datum_feature`、`datum_axis_feature`，或单独一个
`part`。`{kind:"feature"}` 不在 `PRO_E_MIRROR_REF_ITEMS` 里（`ProMirror.h` 明确把
`PRO_FEATURE` 排除在镜像项之外），2026-11-21 在 Creo 10 上两次把主线程卡死：作业停在
`mirror:<label>` 330 s / 240 s、Creo CPU 不增长，随后 `toolkit_code=-38`、worker
退出码 20。现在契约与原生都在创建特征之前拒绝，并同时给出可行路线——整体镜像用
`{"kind":"part"}`（不能与其他引用混用），曲面特征改用 `creo_inspect_model(section="quilts")`
得到的 `{"kind":"quilt","id":N}`。

封盖草图在该报告中为两条闭合 `b_spline`，`native_section` 给出 `closed_contours=1`、
`open_ends=0`、端点偏差 2.84e-14 mm；其 `profile` 因 `b_spline` 不受支持而是
`partial`，计数不能用来反驳——见上文 b_spline 一节。
