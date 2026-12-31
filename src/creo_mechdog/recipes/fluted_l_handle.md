# 花纹 L 形门把手与多站放样工艺护栏（`fluted_l_handle`）

适用场景：弯管 / L 形把手、带周向波纹（`k` 瓣凸棱）并沿弯管扭转过渡的外观件；没有可用常驻 Blend Callback、没有原生 VSS/`trajpar`、也没有原生草绘 Conic 或 Style 曲面时，用 **曲线截面 + `surface_loft`（element_tree）** 离散逼近。

本配方对应 2026-12-31 花纹 L 形门把手实战反馈（MCP 0.139.1 / Creo 12.4.0.0）：体积虚报翻倍、`CompleteFeature=-1` 空诊断、截面混叠成串珠、端帽 `clamp` 后体积缩水一半、辅助曲线污染所有截图。含 BUG-415 / BUG-416 / FEAT-277 / FEAT-278 护栏的版本会自动拦截部分错误并在回执给出证据；旧版本（≤0.141.1）请按本文手工规避。

## 1. 先做 Fail-Closed 边界声明（不自造算子、不猜参数）

先用 `creo_capabilities(keyword="fail_closed")` 或 `creo_capabilities(category="surface")` 查看 `fail_closed_capabilities` 块。四类常见需求的正确口径：

| 需求 | 真实状态与消歧 | 允许的回退（替代方案） | 禁止做法 |
| --- | --- | --- | --- |
| 截面草绘 **Conic**（圆锥曲线） | **Fail-Closed 未开放**。`keyword="conic"` 命中的 `round` / `surface_round` 是**边缘圆角横截面 `conic_rho`**（该圆角功能本身已开放），**不是草绘 Conic 曲线** | 圆/椭圆直接用草绘圆、椭圆或圆弧（精确）；抛物线/双曲线按解析式取密采样点 → `curve_from_points`（B-spline 插值，报告须声明为采样逼近并核对 `max_point_error_mm`） | 传 `round_type="conic"` 假装做了 Conic 截面 |
| 原生 **Style** 曲面 | **Fail-Closed 未开放**。`keyword="style"` 命中的是工程图视图线型 `creo_drawing_view_update` | 多截面 `surface_loft(interpolation="smooth")` 或 `boundary_blend`；跨端曲面用 CrossCAD-IR 显式导入并核对 GAP | 自造 `style` 工具名或拿工程图操作充数 |
| 可变截面扫描 **VSS / `trajpar`** | **Fail-Closed**（FEAT-271 Task 2.2 已实测记录 `trajpar` 关系式 C TOOLKIT API 硬缺口 GAP）。`creo_sweep` 是**定截面**扫描 | 站位离散为显式截面曲线 → `surface_loft`（本文第 3–5 节）；通用回退另见 `creo_get_recipe("variable_section_sweep")` | 往 `sweep` 塞自定义 `trajpar` 字段或猜测原生 VSS 参数名 |
| 独立 `curve` 截面的端切向 / G2 边界 | **部分 Fail-Closed**：`boundary_conditions` 仅对已验证的首尾 `edge` 截面 `tangent` 开放（依赖所属面）；`normal`/`curvature`（G2）保持 Fail-Closed | 在几何上预先用过渡截面或切向延申截面逼近并检查 `creo_inspect_surface_quality`；如实披露非原生切向边界约束 | 对 `kind="curve"` 硬传 `tangent` 或 `normal` |

**标准 Fail-Closed 声明模板**（对需求方/验收报告的固定句式）：
> 「当前 MCP（版本 `<实测 version>`）未验证支持 `<目标原生能力 X>`；`keyword` 命中结果里的 `<易混工具>` 是 `<其实际功能>`，不能当作 X。本次采用免 Callback 替代路线 `<替代路线>`，其几何差异/未证明项为 `<近似点或缺测边界>`；未虚构任何工具名、计划 `op` 名或参数名。」

## 2. 先分清特征 ID 与几何 ID（问题 1 根因）

- `curve_from_points` 回执同时返回：
  - `feature_id`：特征 ID（`PRO_FEATURE`，类型 3），`id` 传给 `{kind:'curve'}` 时，**0.139.1~0.141.1 会把它误当 `PRO_CURVE` 句柄**（实测 `ProCurveTypeGet` 得到 `curve_type=-1`），最后 `CompleteFeature=-1`，`section_errors.available=false` 报 `no section solve ran before this failure`。
  - `curve_id`：**真正的 `PRO_CURVE` 几何 ID（item 类型 62）**，也是放样 `{kind:'curve', id:...}` 期望的 `id`。
- **正确拿 ID 的方式（推荐顺序）**：
  1. 直接取 `curve_from_points` 回执的 `curve_id`（单曲线回执即主曲线）。
  2. 一次查全模型曲线映射：`creo_inspect_model(model_id=..., detail="full", section="features", include_geometry_ids=True)` → 每条特征的 `curve_geometry_ids`（类型 62）与 `geometry_ids`。（`include_geometry_ids` 自含 BUG-415 的版本提供；更早版本用 `section="feature_geometry"` 过滤 `type==62`。）
  3. 带 BUG-415 及以后的版本：误传单曲线特征 ID 时自动解引用到其唯一非复合 `PRO_CURVE`，并在 `section_sources[]` 披露 `resolved_from_feature_id`；若特征不含曲线或含多条曲线，提交前即报 `SURFACE_LOFT_INPUT_REJECTED` 并附 `candidate_curve_ids` / `use_instead`。
- 闭合双弧草图截面请直接传草图 `label` 或裸整数特征 ID（不带 `kind:'curve'`），让它走草图双曲线分支；不要拆其中一个弧的 ID 单独当整个截面。

## 3. 截面数量、非光滑段数与收敛点硬约束（必须提前设计站位）

`surface_loft` 原生与 schema 硬限制（写入 schema 描述与 `surface_loft_contract`）：
- `sections` **2～32 个**（**包含首尾收敛点**，`sections_max_includes_point=true`）；`resident_panel` 路线最多 8 个。
- 非 `smooth` 插值段（例如想分段 `straight`）不支持超过 2 段——`surface_loft` 是一个整体特征，`interpolation` 只有一个值；要把直段与弯段拼起来请拆成**多个独立特征 + `quilt_merge`**（直管段用 `extrude` / `revolve` 或独立 2 截面放样，弯管花纹段单独一次 `surface_loft`，共享边界曲线或做 `mirror`）。
- 收敛点 `{kind:'point',...}` **最多 1 个**，且只能在 `sections[0]` 或 `sections[-1]`（不能两端各一个、不能放中间；两端都收口改为「微缩末截面（面积 ≥ 小阈值）+ 圆角/端盖」或两次共边放样）。

### 超过 32 站或密花纹的取舍顺序（不要直接砍断截面相位）

1. **先保波形采样密度、压缩扭转圈数**：令每站的主导瓣谐波相位步进（以「瓣周期」计）满足 `p_i = |Δarg C_k| / (2π) ≤ 0.30`（0.33 是 Nyquist 临界，留余量取 0.25～0.30）。其中 `k` 为周向凸棱瓣数，`Δφ_lobe` 为相邻两站花纹物理旋转角，则 `p_i = k·|Δφ_lobe| / (2π)`。
2. 若 `N` 站总长要走的总扭转角 `Φ` 与瓣数 `k` 使得 `k·Φ / (2π) > 0.30·(N-1)`：
   - **首选**：降低 `k`（瓣数）或减小 `Φ`（总扭转角）——让设计参数本身进入采样容量内，形状几何仍可解释。
   - 次选：把放样沿弧长拆成 2 段接力放样（**段间必须有明确的衔接切向/过渡带**，不能硬把两个独立 quilt 拼出折痕；先用 `creo_get_recipe("boundary_blend")` 核对共享截面边界）。
3. **如实声明平滑插值性质**：`interpolation="smooth"` 是穿过离散截面曲线的 B-spline 曲面插值，**不是解析螺旋律函数**，不能声称「严格解析相位、零混叠」。验收以 `craft_precheck.warnings` 和实测几何（体积、面积、截面抽检）为准。

## 4. 生成截面点列：连续主脊线 + 端帽切向直线外推（问题 2 / 7）

### 4.1 主脊线与主路径先验连续性

生成主路径后，用连续性报告确认没有 G0 折点（尤其是把两段三次样条端点硬拼、或直线接圆弧时切矢方向跳变）：

- 工具：`creo_curve_from_points(model_id, expected_revision, label, points, closed=False, include_continuity=True)`（或直接 plan op `{"op":"curve_from_points", ..., "include_continuity": true}`；`include_continuity` 自 FEAT-278 版本起支持）。
- 读回执 `continuity_report`：
  - `g0_degenerated`：按 `median_tangent_jump_convergence_ratio < 1.5` 且最细分辨率（1440 区间）最大弦向跳变角 `> 1.0°` 判定。**不要再用「单分辨率 5° 跳变」判 G0**：实测光滑圆弧在 180 区间采样下弦切向跳变就有 2.0°，而真正的 2° 折角在四档加密下跳变恒为 2°（比值 ≈1）。
  - 正常光滑曲线：180/360/720/1440 区间的最大跳变角逐级减半（比值 `~1.95~2.0`）。
  - `min_curvature_radius_mm` 与 `peak_curvature_per_mm`：与最大截面半径比较，中心线弯曲半径应 ≥ 截面最大半径（留安全裕度建议 ≥1.3），否则弯管内壁褶皱/折死风险高。
  - 语义边界：报告测的是**拟合后的曲线**。`curve_from_points` 本身用 C2 三次 B-spline 拟合，会把输入折角圆滑化，所以对带折点的输入点列也可能报 `g0_degenerated=false`——此时 `min_curvature_radius_mm` 过窄就是危险信号。若需要判原始折线/圆弧段之间的相切连续性，直接计算相邻段端点切向夹角。

### 4.2 截面点列参数化约定（保持一致！）

- 闭合截面曲线按统一角度参数 `θ ∈ [0, 2π)` 生成，例如：
  `r(θ, s) = R(s) + A(s)·cos(k·(θ - φ(s)))`，`P(s, θ) = C(s) + r(θ, s)·(cosθ·u(s) + sinθ·v(s))`。
- 同一截面组内各站保持相同的 `θ` 起点相位参考轴（`u(s)` 沿 Frenet 平行标架或固定参考方向连续旋转），避免 `curve_from_points` 拟合时相邻站起点角度错位造成截面「错位扭转」。
- 首尾端帽要收束时：**沿端切矢做直线外推**，例如 `C(s) = C_end + n_end·(s - S_TOTAL)`（`s > S_TOTAL`），半径或振幅平滑外推。
  - **严禁**把 `s` 直接 `min(max(s,0),S_TOTAL)` 夹紧到端点——那会产生 2～4 个几何完全重合的截面，触发三阶 B-spline 端部剧烈过冲。
  - 含 BUG-415/FEAT-277 的版本会在创建前检测相邻非点截面重合（质心距 <0.02 mm 且对应点最大偏差 <0.05 mm），直接报 `SURFACE_LOFT_PRECHECK_REJECTED` 并**不创建任何特征**。

## 5. 提交放样与逐项核对回执（不要只看 `feature_status`）

1. 单次放样 `sections` ≤ 32 项，全部使用 `curve_id`（或已核对的 `curve_geometry_ids`）。`interpolation="smooth"`。
2. 查回执：
   - `section_sources[]`：确认每项 `ids` 都是预期的 `PRO_CURVE` ID；若发生了特征→曲线自动解析，检查 `resolved_from_feature_id` 是否确实是你想引用的那个特征（出现意料外的 `resolved_feature_ref_count > 0` 立即停下核对）。
   - `craft_precheck.warnings`（非阻断，但每一条都要处理或书面解释）：
     - `section area drops ... < 0.80`（面积骤降 >20%）：查振幅 `A(s)` 是否过大导致截面内凹自折、或相邻截面缩放跳变；
     - `area grows ... > 1.25`（增长 >25%）：警惕 smooth 放样端部鼓包过冲；
     - `oriented section normals oppose`：核对相邻曲线起点/绕向是否一致（曲线反向参数化也会翻转有向 Newell 法向）；
     - `loft section-centreline minimum curvature radius ... ratio < 1.0`：中心线弯曲半径小于截面半径，增大弯管半径；
     - `dominant lobe harmonic ... > 0.30 cycles per station (aliasing)`：典型混叠成「串珠」信号，按第 3 节减瓣/减扭/加采样容量（在 ≤32 上限内重分配站位，把站位向高扭转区集中）；
     - `measured surface area is only ...% of the section-perimeter integral estimate`：放样后面积比预估周长积分低 >20%，提示截面塌缩/扁平化，立即暂停实体化并排查截面自折或参数起点错位。
   - `quilt_merge` 的紧凑回执现在直接给出 `closed`、`quilt_closed_native`（`"open"`/`"closed"`/`"unknown"`）与 `open_boundary_edges`（未闭合时是开放边数；需要逐边几何用 `creo_measure_surface_group` 的 `open_edge_records`）。**先确认合并 quilt 闭合且体积/面积合理，再 `solidify` / `thicken`**——不要拿开放 quilt 去碰 solidify 报 `ProQuiltVolumeEval=-18`。
3. **实体体积与面积合理性硬核对**：
   - 手柄/弯管杆部体积可用截面积沿中心线弧长积分做量级估算：`V_est ≈ Σ 0.5·(A_i + A_{i+1})·Δs_centroid`。放样 `feature_status` 返回「完成」但实测体积偏离 `V_est` 超过 ±20%、或相邻阶段体积减半/翻倍，一律视为建模失败处理（例如合并进了错误基体、或曲面自折后厚度方向反向）。
   - 实体化/加厚后立即查 `creo_inspect_model(section="bodies")`：材料体数 `with_material` 必须为预期值（把手应为 **1** 个体），并检查 `volume_mm3`、`bbox`。

## 6. 预览与截图验收（问题 4 / 8）

- 新版（含 BUG-416）自动预览和 `creo_export_model(format="jpeg")` 会在截图期间隐藏所有纯曲线导入特征（`PRO_FEAT_IMPORT` 且不含 `PRO_SURFACE`、含 `PRO_CURVE`，正是 `curve_from_points` 的产物）以及 `PRO_FEAT_CURVE` 草图曲线，截图后立即恢复可见性；回执看 `preview.datum_display.hidden_curve_feature_count` 和 `hidden_curve_import_feature_count`（前者应 >0 且包含你的曲线数，`restore_status` 应为恢复成功）。
- 若使用 ≤0.141.1 旧版，或截图里仍看到辅助曲线：先用 `creo_inspect_model(detail="full", section="features")` 查特征的 `type_name` / `ftype` 是否为 `PRO_FEAT_IMPORT`（纯曲线导入特征），截图后人工复核图片，不要把曲线网格误当成实体毛刺去倒圆角。
- 自定义 `jpeg_options.view_matrix`：`M` 为 3×3，校验按 `M·Mᵀ = I`（1e-4 内）和 `det = +1`；行 0/1/2 对应相机右方向/上方向/观察方向（行向量约定 `v' = v·M`）。用叉积做 Gram-Schmidt 构造 `[u,v,w]` 时，若把三个向量放成列导致报错，把基向量逐行写（或做转置）再提交。
