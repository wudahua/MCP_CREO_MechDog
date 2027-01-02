# 圆角 / 倒角（round、chamfer）

基线 0.115.0（含 `BUG-365` 导出真实 `propagate_tangent` 并合批同特征同半径圆角 set；此前 0.113.0 含 `BUG-356`/`BUG-357`/`FEAT-244`，0.111.0 含 `FEAT-040` `variable_radii`，0.100.0 含 `BUG-333`/`BUG-335`/`FEAT-215`，0.99.0 含 `BUG-332`，0.98.0 含 `FEAT-210`，0.93.0 含 `BUG-321`/`BUG-322`/`FEAT-193`）。字段名以 `creo_round` schema 为准（plan `round` op 用 `size`，standalone 别名才是 `radius`）。

## 标准流程（一次成型）

1. **整组先预演（op 级 `dry_run`，不是工具级参数）**：在 `round`/`chamfer` op 字典内写 `"dry_run": true`（standalone `creo_round`/`creo_chamfer` 工具也有 `dry_run=True`），不改 revision 和边 ID。**切勿**写 `creo_execute_plan(dry_run=true)`——`creo_execute_plan` 工具签名没有 `dry_run` 参数，会报 `unknown argument 'dry_run'`。读这几个字段：
   - 实际匹配到的边数（`edge_filter` 选边时尤其要核对是否等于预期）
   - `edge_diagnostics`：逐边诊断
   - `degenerate_full_round`：`{edge_distance_mm, edge_id_1, edge_id_2}`
   - `duplicate_circle_pairs`：同一整圆的两半被同时选中
   - `radius_feasibility_warnings`
2. **判断退化（两类风险分开处置）**：
   - **大半径凹圆角对向重叠退化（`BUG-333` / 0.100.0）**：在正交纺锤/双管凹交线等对向凹谷加超大半径圆角（如 R177.8，远超对向凹谷间距的一半或相邻面宽）时，即使 Creo 勉强建成特征，对向凹圆角面也会自交重叠，导致后续 **STL 导出 `stitch: cannot form a boundary cycle`**、以及**切槽体积零变化被误判为空切**。0.100.0 起 `dry_run` 会在 `precheck.concave_overlap_risk=true` 与 `radius_feasibility_warnings` 给出 `kind="concave_fillet_overlap_risk"`（`severity="error"`、`max_feasible_size_mm`），落地后若质量属性/面求值损坏也会直接回滚报错；看到该告警务必先降半径（如四旋翼机身 A02 降为 R135）。
   - **薄板对向孪生边满板厚退化（`BUG-335` / 0.100.0）**：`edge_distance_mm ≈ 2×R`（5 µm 容差内；0.100.0 起 R1.26 用于 2.54 厚板留 0.02 mm 平边不再误报 `degenerate_full_round`）表示圆角正好吃满局部宽度。**这两条孪生边互斥，绝不能放进同一个普通 `round` 调用**：开放端面的一对等半径孪生边直接用 `surface_type="full_round"`（`references=[{"edges":[e1,e2]}]`）一次成功；复杂闭合薄板周圈按相邻面拆成「一侧一组、另一侧一组」两次独立 `round` 调用。
3. **分组**：按相邻面拆成「一侧一组、另一侧一组」**两次调用**（例如板的正面一圈、反面一圈），每组一个 `round` op，`reference_mode="single_feature"`（若含局部窄角再退 `sequential` + `skip_failed` 并读 `per_edge`）。复杂薄板边缘 `surface_type="full_round"` 常无解，只在简单双边/三面端头尝试，不要当成退化圆角的唯一出口。
4. **加量级断言**：`expected_material_delta_mm3: {min, max}`，量级不对就自动回滚，省得事后发现。
5. **落地后核对**：`reference_application.requested_set_count` 与 `applied_set_count` 应一致；`inspection_summary.round_chamfer_inventory` 可数圆角特征。

## 参数语义

| 参数 | 行为 |
|---|---|
| `reference_mode="single_feature"`（默认） | 所有边一个特征；任一边失败则整组回滚 |
| `reference_mode="sequential"` | 每条边一个特征，按顺序建；任一失败仍整体回滚 |
| `on_reference_failure="skip_failed"` | 能单独再生的边保留；回执 `degraded=true`、`skipped_reference_count`、`failed_references`，**0.70.0 起**统一带 `per_edge: [{index, edge_id, status, feature_id?, reason?, error?}]`（`compact` 可见）。与 `single_feature` 合用时会退化为**逐边特征**，特征数会暴涨 |
| `surface_type="full_round"` | **0.102.0 `FEAT-222` 起**支持 `references[]` 传多组边对/三面组、`edge_filter` 选边（匹配 2 条边构成一组，或匹配 `2k` 条对称端面孪生边时自动按共享平面配对为 `k` 组）及 `reference_mode="sequential"`；≤0.101.0 仅接受 1 组显式 `{kind:"edge",id}` 边对且拒绝 `edge_filter`（需先 `creo_inspect_model(detail="full", section="edges", fields=[...])` 取 id 再分 job 执行）。失败时回显 `edge_distance_min_mm`、`shared_surface_ids` 与三面指引 |

- 整圆边：Creo 会拆成两段半圆弧。**0.72.0 起用 `geometry_selector + full_circle:true` 一次锁一个整圆**；不写 `full_circle` 会报下面这条错，且**收紧 `tolerance_mm` 完全无效**（两段弧本来就同圆心同半径）：
  ```
  geometry_selector edge circular matched 2 arcs of one circle (ids 73, 99);
  the rim is reported as several arcs with the same centre and radius, so a
  smaller tolerance_mm cannot separate them - set full_circle:true to pick one
  deterministic arc of the circle, add point_mm on the span you want, or select
  one arc with {kind:'edge',id:N}
  ```
  注意措辞：`full_circle:true` 是"**挑一段确定的弧**"，不是"选中整个圆"——对圆角/倒角够用（同圆两段几何等价），但**别指望它去数边**。
- **`{kind:"circular_edge", ...}` 这个 kind 不存在**，`creo_round` 的 `by_tool` 示例却写它，按示例提交直接 `Unsupported model reference kind: circular_edge; use {"kind":"geometry_selector",...}`。统一用 `{"kind":"geometry_selector","target":"edge","center_mm":[…],"radius_mm":R,"tolerance_mm":0.05,"full_circle":true}`。
- `skip_failed` 成功 ≠ 全部落成：**必须看 `degraded` 和 `skipped_reference_count`**，不要从 inspection 里手数棱边。

## edge_filter 注意

- **0.100.0 起（`FEAT-215`）**：
  - **`length_range_mm` 默认容差扩窗与回执**：`edge_filter` 默认 `tolerance_mm=0.05` 会将 `[min, max]` 双向扩窗为 `[min - tol, max + tol]`（如 `[10.87, 10.92]` 实际匹配 `[10.82, 10.97]`，容易误命中相近长度的边）；需要精确长度筛选时显式收紧 `tolerance_mm`（如 `0.005`）。0.100.0 起 `edge_filter_matches` 回执直出 `tolerance_mm`、`effective_length_window_mm` 与实际 `matched_length_range_mm`，一眼即可发现扩窗误匹配；且开启 `propagate_tangent_chain=true` 时 `expected_count` 按**传播后总数**校验（报错会同时给出 `seed_matched_count`）。
- **0.99.0 起（`BUG-332`）**：
  - **等径双圆柱相贯圆角（如 T PIPE R3）**：Creo 将完整圆柱沿接缝拆成两片半圆柱，两等径圆柱相贯线会被接缝切成 **4 段 G1 相切样条边**；只选其中 2 段半链会在 0.15 mm 接缝短边处失败。0.99.0 起 `adjacent_surface_types: ["cylinder", "cylinder"]` 按**多重集**严格匹配两条不同圆柱面（不再误命中 `plane+cylinder` 管口端缘），`near_point_mm` 支持样条边测距，且 `expected_count_mode="closest"` 与 `propagate_tangent_chain=true` 合用时会**先按 `near_point_mm` 选出种子边再沿 G1 相切链跨双圆柱接缝自动扩全 4 段样条**；也可直接用 `curve_type: "spline"` 或在 `round` op 上设 `propagate: "chain"`。若半链失败，`round_failure_summary` 会直接标出 `open_tangent_chain_detected: true` 与 `missing_tangent_neighbor_ids`。
  - **`near_point_mm` 准入规则**：`near_point_mm` 仅允许与 `expected_count_mode="closest"` 搭配（省略 `expected_count_mode` 时自动推导为 `"closest"`，但仍需提供 `expected_count`；显式传 `"exact"` 或 `"at_least"` 会直接拒收 `only meaningful with expected_count_mode='closest'`）；且 **`near_point_mm` 本身不算几何过滤判据**，`edge_filter` 必须至少同时包含一个几何判据（如 `adjacent_surface_types`、`curve_type`、`on_face`、`exclude_tangent_edges`、`x/y/z_range_mm` 等），否则报 `requires at least one filter criterion`。
- **0.98.0 起（`FEAT-210`）**：`edge_filter` 新增 `propagate_tangent_chain: true`，从命中种子边出发沿 G1 相切连续邻边自动 BFS 扩展完整圆角链（遵循 `on_face`/`convexity`/`exclude_tangent_edges`/`adjacent_surface_types` 范围，并在 `edge_filter_matches` 返回 `seed_matched_count`/`propagated_edge_count`/`propagated_edge_ids`）；`round` `dry_run` 若检测到所选边停在 G1 相切过渡处但漏选相切邻边，会在 `radius_feasibility_warnings` 输出 `kind: "open_tangent_chain"` 与 `missing_tangent_neighbor_ids`。
- **0.93.0 起（`FEAT-193`）**：`edge_filter` 新增 `convexity: "convex" | "concave"` 过滤（可在一张平面上直接区分外轮廓凸边与内凸台根部凹边），且 `exclude_tangent_edges: true` / `exclude_coplanar_edges: true` 可单独作为有效过滤条件（配合 `expected_count` 保护）。
- **0.70.0 起**：`edge_filter` 支持 `min_dihedral_deg` / `max_dihedral_deg`（相邻面法向夹角 `[0, 180]`）与 `exclude_coplanar_edges`（单独排除 180° 共面假边），一条过滤即可筛出逻辑锐边；**0.69.0** 无二面角过滤，需用 `adjacent_surface_ids` 自己算法向夹角再手选。
- `curve_type` 支持 `arc`/`circle`/`line`/`spline`/`any`（0.99.0 起新增 `spline` 匹配相贯/自由曲线边）。

## semantic_ref 选边：`bbox_mm` 必须包住整条边（0.84.0+，2026-12-17 实战陷阱）

`semantic_ref`（edge）默认 `bbox_mode="contains"`——`bbox_mm` 要求**整条边两端点都被完全包含**，只框边中点附近（如边 `[0,3]` 只传 `[0.9, 2.1]`）会直接 `semantic_ref (edge) is UNRESOLVED`。正确做法：从 `creo_inspect_model(detail="full", section="edges")` 抄整条边的两端点范围放大一点再传；或退用 `{kind:"edge", id:N}` / `edge_filter`。

## 倒角 d1_d2 / distance_angle 的参考面（FEAT-177 / FEAT-180，0.85.0 / 0.87.0）

- **D1/D2 落面方向**：`reference_surface` 是 SDK（`ProChamfer.h PRO_CHM_D1_X_D2`）强制要求的方向参考。0.71.0 起实测（Creo 10 块探针）：**D1 落在未被 `reference_surface` 命名的另一相邻面，D2 落在 `reference_surface` 上**；换 `distance_1`/`distance_2` 会交换两条腿长。非轴对齐面、曲边与其他 Creo 版本未复核——方向存疑时建完看 `cg` 反推或拆小样验证（`creo_capabilities(keyword="chamfer")` 的 `chamfer_d1_d2_direction` 高亮有完整依据）。
- **一个 op 倒多组不同参考面（FEAT-177 / FEAT-189）**：`reference_mode="sequential"` 下每条 `references[]` 可自带 `reference_surface`（`d1_d2`）或 `angle_reference`（`distance_angle`）（set 值优先，操作级值兜底）；非 sequential 下 set 级键会被拒。
- **跨多面批量 `distance_angle` 倒角（0.91.0 / FEAT-189）**：六角/圆周阵列上数十条朝向各异的边，直接传 `angle_reference="auto_planar_neighbor"`（或 `{"kind":"auto_planar_neighbor","prefer":"largest_area"|"smallest_area"|"planar","prefer_normal":[nx,ny,nz]}`）+ `reference_mode="sequential"`，由原生按每条边的邻接平面自动选择参考面。
- **同一平面被空腔切成多块分离面（FEAT-180）**：`reference_surface` 传 `{kind:"plane", normal:[…], offset:N}` 时，0.87.0 起按**每条待倒角边自身的两个相邻面**消歧——每条边唯一命中自己那块共面面片，一个 op 即可同时处理上下两条棱，不必再拆两个 `chamfer` op 用 `semantic_ref`+`bbox_mm` 分别锚定。相邻面 0 个或 2 个命中仍会拒绝并列出相邻面 id 与法向；要指名具体面片用 `{kind:"surface", id:N}`。`round`（圆角）无参考面概念，不受影响。
- **延后倒角/圆角时的 `near` 点重算（0.103.0 实战）**：若上游 IR 中倒角/圆角位于某切除特征之前，而调用端把它延后到切除之后执行，原边的 `near` 锚点可能正好落在被切掉的缺口中段，导致 `geometry_selector(point_mm)` 命中 0 条边；此时应按**当前剩余短边的中点**重新选边（用 `creo_inspect_model(detail="full", section="edges", near=[...], include_summary=false)` 查找最近边）。
- **SolidWorks 倒角相切传播**：SolidWorks 倒角默认沿 G1 相切边自动传播到相连圆弧（例如只给直边 `near` 点但实测把指尖半圆弧一起倒成锥面）；Creo 倒角默认不自动传播相切弧，复现时须把同一链上的 `直边 + 相切圆弧 + 直边` 一并选入（或配合 `edge_filter.propagate_tangent_chain=true`）。

## 反例（P02 压力杆，R0.5，板厚 1.0）

| 做法 | 结果 |
|---|---|
| 30 边一个特征 | 失败 |
| 32 边 `sequential` + `skip_failed` | 成功但只落 14 条、生成 17 个特征，需回滚 |
| 28 边、26 边、`full_round` 一对边 | 各失败一次 |
| **按相邻面分两组，各 `single_feature`（9 + 9 边）** | **一次成功**（−6.034 / −6.408 mm³） |

前 4 次失败约 8–9 分钟，诊断里早就有 `degenerate_full_round: edge_distance_mm=1.0 = 2×0.5`。**先预演、看到 2×R 就分组。**

### 0.70.0 复核（2026-12-13，同一零件）

同一分组在 0.70.0 一次成功：`f01_round_top` 9/9 边 → −6.4084 mm³、27 个新建面；`f01_round_bot` 9/9 边 → −6.0344 mm³、29 个新建面；合计 −12.4428（规格书解析 −12.30 / 实测 −12.296），成品 ΔV +0.259%、重心 0.065 mm。job `29e8bc590bcc4166a5d43adf67244ab0`。

注意 **0.70.0 的 compact profile 没有 `creo_get_job`**，`dry_run` 的 `degenerate_full_round` / `edge_diagnostics` 读不到（`response_detail="full"` 也会被静默降级）。此时只能靠：

1. `dry_run=true` 提交后看回执的 `execution_status` / `effect_status`（能过就是选边合法，但**不证明不退化**）；
2. 直接按"按相邻面 9+9"分组提交，用 `per_edge[].status` + `material_delta_mm3` 验收。

### 选边：先剔相切链，再分组

"周边全部棱边"不等于"某个面上的全部边"。平板的两大面（y = ±0.5）各挂 10 条边，其中 1 条是侧视轮廓折弯处的**相切边**（相邻两面 G1 相切，那里根本没有棱）。对相切边做 R 圆角是**加料**而不是去料。

判据：看 `adjacent_surfaces` 的两个面在该边处是否共切（G1）。本例 20 条里剔掉 2 条，得 9 + 9；未剔除时会得到 10 + 10 并使体积增量转正。

### 0.72.0：一条 edge_filter 直接锁死「某一大面的一圈边」（2026-12-13 实测）

比逐条枚举更可靠：按**面的几何 id** 选它挂的全部边，再剔相切边、并声明预期条数。

```json
{"op": "round", "label": "p02_round_bot", "size": 0.5,
 "references": [{"edge": {"kind": "edge_filter",
                          "on_face": {"kind": "surface", "id": 81},
                          "exclude_tangent_edges": true,
                          "expected_count": 9,
                          "expected_count_mode": "exact"}}],
 "reference_mode": "single_feature"}
```

- `dry_run` 在 `compact` 下直接返回 `precheck` 摘要（`non_tangent_edge_count`、`tangent_edge_count`、`estimated_material_delta_mm3`、`half_thickness_warning`、`min_adjacent_wall_width_mm`）与 `edge_filter_matches[].matched_count`（BUG-293 起不再被折叠为 `{}`，无需强制 `detail="full"` 翻页）；
- 正式提交 9/9 全 `succeeded`，`reference_application.applied_set_count=9`；本例 −6.0344（y=−0.5 面）/ −6.4084（y=+0.5 面）；
- **`on_face` 支持 `{kind:'surface', id:N}` 与 `{kind:'plane', normal, offset}`**。若按拓扑面 id 选面，落盘后整个面表会重编号，**第二个面必须重新 `creo_inspect_model(detail="full", section="surfaces", surface_filter={"type":"plane","normal":[0,1,0]})` 再抓 id**，不能沿用旧 id；FEAT-169 起 `surface_filter.normal` 默认**有向匹配**（`normal_directed=true`，只命中 `+normal`，不再混入 `-normal` 反向平行面；需同时匹配正反两面时显式传 `normal_directed:false`）；
- 一条过滤就能筛出「逻辑锐边」的替代写法：`min_dihedral_deg: 5`（相切处夹角 0°，直接排除），与 `exclude_tangent_edges` 等价。

**满板厚/退化圆角验收口径**：当圆角半径恰好等于凸缘/板厚（如 P05 凸缘厚 1.2 + R1.2 整圆再打 Ø6.1 通孔），Creo 不会保留零宽/退化细条圆柱面；验收以体积、面积与包络的解析几何核对为准，**不要将拓扑面数或退化细条面当作硬验收判据**。

## 对称圆角组、被打断圆边、倒角对齐与上限建议（0.75.0+ / FEAT-164）

- **`axis_pattern` 不能以独立圆角/倒角为种子**：Creo TOOLKIT 对 `PRO_FEAT_ROUND`/`PRO_FEAT_CHAMFER` 作轴阵列 leader 恒报 `-25`（已明确返回 `AXIS_PATTERN_UNSUPPORTED_LEADER`）。对称圆角组不要先做一条再阵列，直接用一个 `round` + `edge_filter`（配合 `on_face` / `min_dihedral_deg` / `expected_count`）一次选中全部对称边。
- **被打断的圆边不要裸传 `full_circle:true`**：当圆缘被相邻凸台/锥段切成多段弧（如 331.93° + 28.07°），默认 `circle_policy:"strict"` 会拒收；改为显式传 `circle_policy:"all_arcs"`（展开同圆全部断开弧段，≥0.75.0）或 `circle_policy:"largest_arc"`（仅取最长弧）。
- **整圆与半圆 `geometry_selector` 规范**：圆边务必使用 `center_mm + radius_mm + axis + tolerance_mm + full_circle:true`（**`axis` 是圆所在平面的法向**，如 YZ 平面半圆的 `axis` 为 `[1,0,0]`，切勿误写成 `[0,1,0]`），不要把圆心坐标传给 `point_mm`（`point_mm` 仅匹配边曲线上的点，不匹配圆心）。
- **同一连续圆的重复弧引用与 `single_feature` 组合规则（0.113.0 `BUG-357`）**：默认 `deduplicate_same_circle=true` 自动去重同圆连续弧（保留最小边 ID 并在回执报 `deduplicated_same_circle_refs`），在 `reference_mode="single_feature"` 下直接成功。若显式传 `deduplicate_same_circle=false` 把同一整圆的两段半圆弧同时塞进 `single_feature`，Creo 可能报 `interaction conflict between sets`——此时请改回默认 `deduplicate_same_circle=true` 或切换为 `reference_mode="sequential"`；同时 `round.propagate="chain"` 已改用 `PRO_CURVCOLL_TAN_INSTR` 绑定到种子边引用。
- **G1 预筛（0.153.1 `BUG-422`）与 `skip_failed` 选边兜底（0.160.0 `BUG-423`）**：`round(prefilter_g1=true)`（C1 导入圆角默认开启）会在送入内核前预筛光滑接缝与 G1 相切链重复边，并在 `g1_prefilter` 回执中单独报告（不计入失败跳边）。自 `0.160.0` 起，`on_reference_failure="skip_failed"` 除兜底内核再生失败与零匹配 `edge_filter` 外，还会跳过解析失败/歧义的单个 `geometry_selector` 引用，并在 `degraded=true`、`skipped_reference_count` 与 `failed_references[]`（`reason="reference_resolution_failed"`）中如实披露（全部引用都失败时仍 fail-closed 报错）。
- **圆锥曲线圆角 `conic_rho`（0.113.0 `FEAT-244`）**：`round` 新增可选 `conic_rho ∈ [0.05, 0.95]`（写入 `ProRound.h` `PRO_ROUND_CONIC_ENABLE` + `PRO_E_RNDCH_CONIC_VALUE` + `PRO_ROUND_CONIC_INDEPENDENT`，与 `surface_type="full_round"` 及 `curvature_continuous=true` 互斥）；回执透出 `native_conic_type` 与 `native_conic_value`。
- **`verify_mode="memory"` 预演（0.113.0 `BUG-356`）**：未落盘的 `memory` 模型已支持直接执行只读 `round(dry_run=true)` 与后续编辑，不再触发 `unknown_outcome` 或 `model_reconciliation_required`。
- **凸圆弧等径圆角退化（`BUG-322` / 0.93.0）**：当目标边为凸圆弧且 `size >= arc_radius_mm`（如在 `R3` 外角弧上做 `R3` 圆角），Creo 滚球会命中零半径球极而失败；0.93.0 起 `dry_run` 的 `radius_feasibility_warnings` 会报 `round_size_reaches_arc_radius` 并给出 `max_feasible_size_mm`，可将半径微调至略小于 `arc_radius_mm`（如 `2.95`）。
- **`radius_too_large` 与 `dry_run` 可行上限**：FEAT-164 起当半径超相邻边长或相邻面有效宽度时，失败诊断与 `dry_run.radius_feasibility_warnings` 直接返回 `limiting_geometry_mm` 与保守可用上限 `max_feasible_size_mm`，无需手工试错二分。
- **`chamfer` 对齐 `reference_mode`**：FEAT-164 起 `chamfer` 与 `round` 同样支持 `reference_mode:"single_feature"|"sequential"`（及 `"batch"` 别名）。

- **`dry_run` 全量预检与凹凸符号（`BUG-314`）**：`edge_diagnostics` 响应仍最多展示前 10 条（带 `edge_diagnostics_total` / `edge_diagnostics_truncated`），但 `precheck` 与 `radius_feasibility_warnings` 现在基于**全部选中边**（上限 256）计算，并通过 `edge_convexity`（`convex`/`concave`/`tangent`/`unknown`）区分凸去料（`-ΔV`）与凹加料（`+ΔV`）。凹圆角触发的 `radius_exceeds_adjacent_edge` 会标记 `advisory:true, severity:"info"`，仅作提示不代表必败（如十字纺锤 `R177.8` 可一次成功）；顶点邻边长度已区分切向拆分边（`min_non_tangent_adjacent_edge_mm`）。
- **同面圆弧 vs 对向薄板 `half_thickness_warning`（`BUG-314`）**：当两段圆弧在同一平面上相距 `≈2×R`（例如厚板孔缘与同心外圆弧），`precheck` 置 `half_thickness_warning:false` 并改报 `same_face_tangent_warning:true`（`single_feature` 常可一次成功，不适用 `full_round`）；仅对向薄壁孪生边才触发 `half_thickness_warning:true` / `degenerate_full_round`。
- **`sequential` 自动去重对账（`BUG-314`）**：同圆两半弧自动去重后，`per_edge` 会追加 `status:"deduplicated"` 记录（含 `kept_edge_id`），并给出 `requested_reference_count` / `executed_reference_count` / `deduplicated_reference_count`，不再出现 `resolved_count=14` 而 `per_edge` 仅 12 条的困惑。
- **失败摘要直出上限（`BUG-314`）**：`creo_get_job(detail="compact")` 的 `round_failure_summary` 直接包含 `failure_class`、`limiting_geometry_mm`、`max_feasible_size_mm`、`guidance`（紧邻已有圆角面干扰时也会提示先做大圆角或降半径）。
- **内凹台阶倒角超宽警告（`BUG-315`）**：`chamfer` 在内凹 90° 台阶上尺寸超过相邻面宽度时，`dry_run` 已按凹凸性正确输出**正 `+ΔV`** 并报 `concave_chamfer_exceeds_step_width`（`severity:"warning", advisory:false`）。Creo 与 SolidWorks 在此类超宽内凹倒角上行为不同（可能静默伸出畸变锥面），遇到该警告时优先改用 `revolve(mode="add")` 精确构造斜锥台。
- **零匹配 `edge_filter` 与 `skip_failed`（`BUG-315` / `BUG-423`）**：0.91.0 起 `on_reference_failure="skip_failed"` 会跳过匹配 0 条边的 `edge_filter`（返回 `degraded=true`, `degradation_reason="edge_filter_matched_zero_edges_skipped"`），不再回滚整批计划。**0.160.0 起（`BUG-423`）** `skip_failed` 同时兜底单个 `geometry_selector`（如 `point_mm` 0 命中或顶点多边歧义）的解析失败并写入 `failed_references[]`（`reason="reference_resolution_failed"`）；若全部引用都失败仍会 fail-closed 拒收，避免静默产出空圆角。
- **旧版 IR 拆散圆角与 G1 跨角传播经验（0.115.0 `BUG-365`）**：在邻近已有 G1 圆角转角处，按单边顺序逐个调用 `round(propagate="single")` 仍可能受 Creo 内核影响跨角吞边且耗时极长；遇到密集同半径圆角（如导出的多边圆角被拆散），优先合并为单个 `round(reference_mode="single_feature", propagate="single")` 一次落成（实测可提速 ~15× 并避免跨角吞边）。
- **大量边列表压缩读取（`FEAT-187`/`FEAT-189`）**：查 60+ 条边时传 `creo_inspect_model(detail="full", section="edges", limit=200, fields=["id","type_name","length_mm","midpoint_mm"])`，原生与 Python 均已统一提供可读 `type_name` 与 `midpoint_mm`。

## 放样体/大弧边的批量筛选（0.78.0+ / BUG-289 & FEAT-167）

- **无需手查 edge id 即可批量选放样体下缘边**：`edge_filter` 支持组合使用几何坐标范围（`x_range_mm`/`y_range_mm`/`z_range_mm`）、`length_range_mm`、`on_face`（支持 `{kind:"plane", normal, offset}`）与 **`adjacent_surface_types`**（支持 `"plane"`、`"non_planar"`、`"cylinder"`、`"cone"`、`"torus"`、`"ruled"`、`"revolved"`、`"spline"`/`"freeform"`）：
  ```json
  {"edge": {"kind": "edge_filter",
            "z_range_mm": [-6601, -6599],
            "adjacent_surface_types": ["plane", "non_planar"],
            "exclude_tangent_edges": true,
            "expected_count_mode": "at_least",
            "expected_count": 2}}
  ```
- **0.78.0 修复**：`x/y/z_range_mm` 不再误用圆弧圆心（大半径艏弧圆心可远在 16 m 外），改为校验弧起/中/终点；自由曲线（样条）边也已纳入 `x/y/z_range_mm` 与 `length_range_mm` 过滤。

## 齿轮齿廓端面统一倒角实践

- **环边（Loop）一次选择**：对直齿/斜齿轮所有齿顶、齿廓与齿根端面棱边统一倒角时，优先将整个端面的外环边作为一次连续环链选中倒角（而非逐齿手工建 2×Z 个倒角特征），避免跨齿根圆角干涉与特征树膨胀。
- **MCP 落地**：在 `chamfer` 中使用 `edge_filter` 绑定端面 `on_face`（配合 `exclude_tangent_edges=true` 或 `min_dihedral_deg` 与 `expected_count`）先跑 `dry_run=true` 核对匹配边数、凹边重叠风险（`concave_chamfer_exceeds_step_width`）与预计 `ΔV`，再以 `reference_mode="single_feature"` 一次落成。若齿廓含极小齿根过渡宽度导致倒角超宽报错，优先缩小倒角距离或改用轴对称 `revolve(mode="cut")` 在端面统一削出齿顶倒角锥面。
- **边界说明**：Creo 边倒角不支持直接“点选一个端面自动推导全部外轮廓环边”的快捷语义（不同于部分其他 CAD 软件）；在 MCP 侧统一用 `edge_filter(on_face=...)` 达到等价效果。



