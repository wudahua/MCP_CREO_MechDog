# 曲面开发与跨端互操作备忘（v2.0 · 四端比对辩证吸收版）

> 来源：《四家MCP曲面能力比对评价与CrossCAD-IR曲面专项实施方案（v2.0）》（2026-12-31，协议基线 [wudahua/CrossCAD-IR](https://github.com/wudahua/CrossCAD-IR) `main @ 2ed2f4f`，PR #101–#110 已合入、`unittest 100/100`；关联活跃看板 [Issue #107](https://github.com/wudahua/CrossCAD-IR/issues/107)）。v1.0 原件副本保留于 `D:\机械三维软件互通项目研究\四家MCP曲面能力比对评价与CrossCAD-IR曲面专项实施方案.md` 只读归档。
> 本仓核查基线：Creo `v0.141.1 · 5ce12098`（源码行号已核对至该提交，与原 `0.139.1` 位置一致）。**注意版本差异**：本仓 [requirements.txt](../../requirements.txt) 当前仍锁定 `crosscad-ir@v1.4.0`（报告表误写为 `1.4.1`），待上游发布 `v1.4.2` 后随 §7 P0 一起升锁。报告未启动 CAD，实机结论来自归档回执；本文同样不构成实测证据。
> 适用时机：开发/修复任何曲面节点（`surface_*`、`thicken`、`knit_surface`、`trim_surface`、`surface_cut`）、曲面质量检查或 CrossCAD 曲面互转前先读本文，再按 [AGENTS](../../AGENTS.md) 路由读 `src/creo_mechdog/recipes/` 对应配方。

## 1. 最新现状与 v1.0 → v2.0 核心决策（`main @ 2ed2f4f`）

### 1.1 三个核心真实数字

- **`11/12` 跨端含曲面 L3（6 份输入，终态全为实体）**：17 条记录（14 严格 / 3 近似），仅缺 `freecad -> catia`（`#107`）。跨端 `1.4` 曲面 L4 已达 **`8/12`**（全部 `task_satisfied`），Creo 参与其中 **5 条**：`sw -> creo`（`R70→80`，差 `0.40 ppm`）、`creo -> catia/solidworks/freecad`（`R75→85`，差 `1.08–2.11 ppm`）、`freecad -> creo`（`R65→75`，与 SW 差 `3.22 ppm`）。
- **`2/26` 份声明为完整特征（FreeCAD 入站口径）**：`evidence/freecad/` 的 26 份跨端回执中仅 SW 圆弧支架与 Creo 圆弧安装座标为 `feature`，其余 **24 份**为 `hybrid`（17 份备注 `mode=brep`）。**L3 几何重放通过数绝不等同于原生特征树可编辑交付数**。
- **`6/11` 中立曲面节点跨端顶层 L3 为 `0/12`**：`surface_offset`、`surface_revolve`、`surface_loft`、`surface_fill`、`surface_extrude`、`knit_surface` 尚无跨软件顶层 L3 证据（不等于端侧不能建，只是缺证据）。已覆盖的 5 节点：`surface_sweep`（11/12，14 条）、`thicken`（11/12，14 条，均为 `both` 双侧加厚）、`surface_planar`（6/12，9 条）、`trim_surface`（3/12，6 条，均非互裁）、`surface_cut`（3/12，3 条）。

6 份跨端含曲面输入：`sw_bolt_circle_surface_cut_flange`、`sw_assoc_curved_bracket_v14`、`creo_assoc_curved_mount_v14`、`catia_curved_visor_shell_v13`、`catia_assoc_curved_visor_v14`（3 条近似全来自该件的 6 点周期样条开窗）、`freecad_assoc_curved_bracket_v14`。

### 1.2 v1.0 → v2.0 辩证取舍（避免按旧稿走弯路）

- **主线优先，不搞 10 周重型 Class-A 专项**：首要动作是收官 `#107`（CATIA `freecad -> catia`）并发布 `v1.4.2`；通用机械 80%+ 刚需在实体/装配/功能面。
- **不新建平行 `surface_trials/` 目录**：复用既有五目录（`conformance/`、`handoff/`、`evidence/`、`matrix/`、`trials/`），直接用 `crosscad-evidence/1` 新增可选字段 `output_kind` + `open_sheet_metrics` 承载。
- **拒绝 COM 万点二阶曲率采样引擎**：改用 **A 级解析/功能面校验（已上线）+ B 级无头 FreeCAD/OCCT 统一中立裁判（按需启用）**，不在 SW/CATIA COM 内跑数千点二阶曲率查询。
- **暂缓双向边界网、A 级 G2 接缝认证与局部 STEP 混合包协议化**：真正的扩词（`RFC-004`）由 **Phase 7（300–1,000 份开源参数化模型无头压测）** 跑出的高频真实痛点决定。
- **严守认知红线**：不宣称“曲面已全面互通”、不把几何通过等同可编辑、不因面罩差异一刀切放宽全局容差、冻结资产零改动。

## 2. 四端分工与 11 节点速查（不设综合名次）

可比单位始终是“同一输入、同一目标、同一验收条件下完成的任务”。

| 端 | 强项 | 交换/交付必须盯的点 |
| --- | --- | --- |
| SolidWorks | 特征图编排投影/交线/填充/边界网/延伸，原生 IR 面广 | 放样 `g1/tangent/g2/curvature` 合流映射同一 `swTangencyAllFaces`；边界曲面设置连续性异常可能继续执行或静默回退放样；直纹面不等同双截面线性放样 |
| **Creo（本仓）** | 采样式 G1/G2、曲率、加厚风险、合并后跨缝检查；修改后引用追踪 | 区分 Creo 版本、回调路线、采样覆盖；编译期替代（见 §3）要逐项披露；`thicken` 缺省 `both`（2T）与其他三端 `side1`（T）相反 |
| CATIA | 多截面、支撑面相切、修补、闭合成实体 | 白名单 28 节点，**缺 `surface_extrude`/`knit_surface`（两大 Core 节点）及 `surface_loft`/`surface_fill`**；`surface_offset` 旧用 `reverse`；有界平面切工具改用基准面；互裁仅传前两对象；`Heal` 不能承诺 G1/G2 |
| FreeCAD | 无界面批量重放、Phase 7 压测与 **B 级中立几何裁判宿主** | `adapter.py`（L2）与 `_freecad_worker.py`（L3）分离，6 类曲面节点“仅计划”；纯片体终态抛 `Part IR produced no solid geometry`；入站 24/26 为 `hybrid`（多数 `mode=brep`） |

## 3. Creo 侧已知替代与代码位置（核对至 `v0.141.1 · 5ce12098`）

| 主题 | 现状（代码位置） | 开发 / 验收要求 |
| --- | --- | --- |
| 平移放样 → 曲面拉伸 | [surface_exchange.py#L451-L490](../../src/creo_mechdog/crosscad/surface_exchange.py#L451-L490)、[#L1551-L1556](../../src/creo_mechdog/crosscad/surface_exchange.py#L1551-L1556)：仅两条严格法向平移、同向直线、无引导线；报 `TRANSLATED_LOFT_AS_SURFACE_EXTRUDE`，深度编译期固定 | 改第二截面**不会**随动。合同要求“改第二截面后随动”时编辑验收判失败；仅几何交付可严格通过但必须披露替代。非平移/反向/偏斜必须拒绝而非套用 |
| 开放偏置 → 关系联动平面填充 | [surface_exchange.py#L1587-L1615](../../src/creo_mechdog/crosscad/surface_exchange.py#L1587-L1615)：单个 XY 矩形，`RELATION_LINKED_PLANAR_OFFSET`，距离 > 0.01 mm，`reversed` 取负 Z | 不覆盖任意曲面；不得用产生实体壁的 `PRO_THIN` 冒充开放片体。独立 quilt 偏置原生仍受限（0.138.0 说明） |
| 加厚侧别缺省 | [compiler.py#L2296](../../src/creo_mechdog/crosscad/compiler.py#L2296)、[#L4812](../../src/creo_mechdog/crosscad/compiler.py#L4812)：省略 `side` 取 `both`；**SW/CATIA/FreeCAD 取 `side1`** | 跨端歧义源头。新导出必须显式写 `side`；待升锁 `@v1.4.2` 时配合 §7 P0 取消省略静默取 `both`。固定口径：`both` 每侧 T、总厚 2T（`PRO_THICKEN_BOTH_SIDES` + `thickness_mm = m_to_mm(T) * 2`） |
| 扫掠截面 | [surface_exchange.py#L1550-L1579](../../src/creo_mechdog/crosscad/surface_exchange.py#L1550-L1579)：内嵌截面保留路径关联；外部截面草图需单测 | 区分“改路径”和“改独立截面”两类 L4；非共面多段路径明确拒绝（约 L315-L330）；两点导入只处理本就是单直线的输入（约 L430-L450） |
| 缝合 | [compiler.py#L4760-L4809](../../src/creo_mechdog/crosscad/compiler.py#L4760-L4809)：把多片拆成连续两两 `quilt_merge`，**当前未透传 `knit_tolerance`** | 需核实并透传自定义缝合容差，逐步复核剩余自由边；`0.02 mm` 间隙 + `0.01 mm` 容差严禁被系统默认更大容差偷合 |
| 旋转曲面 | [surface_exchange.py#L680](../../src/creo_mechdog/crosscad/surface_exchange.py#L680)：单竖线、显式轴、整周圆柱等限制 | 非整周或 `reversed` 明确拒绝 |
| 修剪 | 非互裁，基准/草图等受限路线 | 互裁、保留侧相反的对照例尚缺 |
| 原生放样 | 2～32 截面、2～8 引导线、离线交叉预检；受限控制点仅常驻回调、两开放截面、无导引线、1～2 组配对（0.136.0） | 边界条件与版本/回调路径各有限制，勿泛化 |
| 质量检查 | 缝隙、法向夹角、法曲率差、高斯/平均曲率、加厚风险、拔模；0.139.0 加共享内部边 `shared_edge` 与 `seam_plane` 跨缝采样 | 作为可选诊断附件，不设为四端必选门禁。闭合截线、多分支、其他版本需另验；G2 圆角、非平面边界补面仍受限（0.138.0） |

> 近期本仓进展（`v0.140.0`～`v0.141.1`）：`FEAT-271` 阶段 5（PS5 DualSense Benchmark V1/V2/V3/V3.1）与 `FEAT-275`（V4 23 零件产品级外观装配）已收口归档；`BUG-414` 修复非周期闭合 clamped B 样条等正权重归一化，避免 Creo 10 `surface_fill` 端盖失败。

## 4. 协议层已清零债务（PR #110 `2ed2f4f`）与遗留归因

### 4.1 已在 CrossCAD-IR PR #110 落地的 4 项护栏（零破坏冻结资产）

| 已清零项 | 落地位置 | 效果 |
| --- | --- | --- |
| **`surface_offset` 方向键统一** | `normalize.py`、`validate.py`、`EXCHANGE_PROFILE.md` | 新增 `surface_offset.reverse_to_reversed` 单义布尔迁移；`1.3/1.4` 禁用 `reverse`；`reversed` 与 `reverse` 冲突一律 Fail-Closed 拒收；`1.1/1.2` 非冲突别名发告警 |
| **`thicken.side` 缺省护栏** | `codes.json`、`validate.py`、`self_heal_check.py` | 新增 `THICKEN_SIDE_OMITTED` 与 `ADVISORY_THICKEN_SIDE_OMITTED`；非法枚举报错；`normalize` **绝不**代猜补填 |
| **G1/G2 连续性 Fail-Closed** | `validate.py`、`error_self_heal_playbook.md` | `loft` / `surface_loft` / `surface_fill` 携带未标定非平凡连续性请求时直接报 `GAP_EXT_PRECONDITION_FAILED`，禁止静默降级 `G2 → G1` |
| **开放片体比较器与证据统一** | `baseline.py`、`evidence.py`、`matrix.py`、`cli.py`、`crosscad-evidence.schema.json` | 建立 `output_kind`（`solid`/`open_sheet`/`assembly`）单一事实源与图结构推断；支持零体积片体严格通过、假实体拒收、反法向失败、缺测判 `UNKNOWN`；新增可选 `open_sheet_metrics`、`audit_evidence_completeness()`、`--output-kind`、`--strict-completeness`；无损标出历史 SW/CATIA `surface_offset_open_v13` 分别缺 `cg_dist_m` / `bbox_abs_m` |

### 4.2 CATIA `v14` 面罩跨核差异归因法（严禁放宽全局容差）

同一 `catia_assoc_curved_visor_v14` 目标体积相对源端差异：SW **`+12.26 mm³`**、Creo **`+12.27 mm³`**、FreeCAD **`+17.19 mm³`**（包围盒差仅纳米级，体积相对误差 `0.07%–0.10%`）。**严禁**一刀切放宽全局 `core_strict` 容差，应采用：

1. **四站快照**：扫掠后测片体 → 裁剪后测轮廓 → 加厚后测壁厚与体积 → 开窗镜像后测去料量。
2. **三变体对照**：同一前序图分别跑 **无开窗 / 圆窗 / 6 点周期样条窗**，锁定误差首次跃迁步骤。

### 4.3 `hybrid` 与 `mode=brep` 披露准则

回执中同时出现 `transfer_tier=hybrid` 与 `mode=brep` 时，须逐包写明哪些节点是原生参数化对象、哪些参数实测可写、哪些区域仅几何只读。绝不把单个 `Part::Feature` Result 宣传为“全参数化特征树”，也不混同于尚未立项的“局部 STEP 混合包”。

## 5. 务实分层的曲面验收体系（复用五目录 + 两级架构）

### 5.1 四维独立结论

复用现有 `conformance/`、`handoff/`、`evidence/`、`matrix/`、`trials/` 五套账本（**不开** `surface_trials/`）：

1. **几何精度**（`crosscad-evidence/1`）：按 `output_kind` 判 `PASS_CORE_STRICT` / `PASS_APPROXIMATED` / `GAP` / `FAIL` / `UNKNOWN`（必测项缺测必报 `UNKNOWN`，不得填 0）。
2. **特征语义**（`crosscad-edit-trial/1` `feature_substitutions[]`）：记录请求节点、实际原生构造、替代原因与失效边界；`approximated=True` 只改变容差档，不能用来表示“特征被替代”。
3. **编辑关联**（`crosscad-edit-trial/1`）：只对重开后唯一定位、改值、重载验过的参数作可编辑承诺。
4. **证据完整性**：绑定 `fixture_sha256`、`baseline_sha256`、`verify_mode="final_reload"`、工具版本与拒写对照。

### 5.2 现行 SI 基线容差（CrossCAD-IR `baseline.py`）

| 指标 | 严格 | 近似（须预先获准） |
| --- | ---: | ---: |
| 体积 / 面积相对误差 | 1e-4 / 1e-4 | 2e-3 / 3e-3 |
| 紧包围盒分量差、质心距离 | 0.01 mm | 0.05 mm |
| 主惯量相对误差 | 1e-4 | 2e-3 |
| 主轴角差 | 0.01° | 0.5° |

### 5.3 两级几何测量架构（取代 COM 万点二阶曲率采样）

| 级别 | 适用对象 | 测量方法与门槛 | 执行宿主 |
| --- | --- | --- | --- |
| **A 级（现已上线）** | 解析曲面与工程功能面（平面、圆柱、拉伸、矩形偏置、简单扫掠/加厚/切割） | `surface_area_rel ≤ 1e-4`、`bbox_abs_m ≤ 1e-5 m`、`cg_dist_m ≤ 1e-5 m`（`area_centroid_m`）、`solid_count == 0`、`boundary_loops` / `connected_components` 匹配、`signed_shift_abs_m ≤ 1e-5 m`、**5–11 个关键站** `max_normal_deg ≤ 0.5°` 且 `normal_reversed == false` | 四端各自原生导出 + `crosscad-ir baseline compare --output-kind open_sheet` |
| **B 级（按需启用）** | 自由 NURBS、周期样条、复杂放样与接缝 G1/G2 争议件 | 各端导出高精 STEP/BREP，由**单一无头中立裁判**统一做点到裁剪面距离（P95/max）与跨缝采样；不在 SW/CATIA COM 内跑数千点二阶曲率查询 | **无头 FreeCAD / OCCT**（或独立离线几何脚本） |

新开放片体 L3 证据关键字段：`output_kind: "open_sheet"`、`metrics: { volume_rel: null, surface_area_rel, bbox_abs_m, cg_dist_m, principal_inertia_rel: null, principal_axis_deg: null }`、`open_sheet_metrics: { solid_count: 0, boundary_loops, connected_components, max_normal_deg, normal_reversed, signed_shift_abs_m }`。

复核命令（在 CrossCAD-IR 仓根目录执行）：

~~~powershell
python -m crosscad_ir.cli baseline compare expected.json actual.json --output-kind open_sheet
python -m crosscad_ir.cli evidence verify evidence/ --strict-completeness
~~~

## 6. 三档分级实施路线与精选试点样件

| 档位 | 目标与范围 | 放行条件 |
| --- | --- | --- |
| **第 1 档**（当前～1–2 周） | 1. 契约仓 PR #110 已合入（`2ed2f4f`）。<br>2. CATIA 收官 [Issue #107](https://github.com/wudahua/CrossCAD-IR/issues/107) 最后 1 链 `freecad -> catia` 并发布 **`v1.4.2`**。<br>3. 四端并行合入 §7 P0 安全补丁（Creo 同步升锁 `requirements.txt` 至 `@v1.4.2`）。 | 12/12 圆弧支架族全连通；四端不再静默吞掉 `reverse`/`side`/G2 风险 |
| **第 2 档**（2–4 周轻量试点） | 仅精选 **4 套最小开放片体 + 1 项误差归因**（复用现有 `evidence/` 与 `trials/`）：<br>- `S01` 有限平面（XY 40×20，宽改 60）<br>- `S02` 正负双向偏置（±5→12，源宽 40→60）<br>- `S03` 开口直线拉伸（40×20，深改 30）<br>- `S06` 两片缝合（间隙 0 / 0.005 / 0.02，容差 0.01，禁自动扩容差）<br>- `S12` CATIA `v14` 面罩 4 站归因<br>顺带补测 `S07` 非平移/反向截面拒绝替代，以及 R65 支架可选 **L4 Step 2（厚度 3→2.5 mm）+ 3 项拒写反例**（R65 L3 与 L4 Step 1 `R65→R75` 已完成，跨核差 `3.22 ppm`）。 | 新回执全带 `output_kind` 与 `open_sheet_metrics`，通过 `evidence verify --strict-completeness`；打破“6 节点跨端 L3 为 0” |
| **Phase 7**（错峰压测） | 独立脚本/仓抽样 **300–1,000 份**开源参数化模型（`FreeCAD-library` / `DeepCAD` / `Fusion 360 Gallery`），跑 `validate` + 无头 FreeCAD 覆盖率报告 | 不将外部大批量模型塞入主仓；以高频真实失败聚类决定 `RFC-004` 扩词优先级 |
| **第 3 档**（明确暂缓） | 暂缓 10 周重型自由曲面专项、SW/CATIA COM 万点曲率采样器、双向边界网中立化、A 级 G2 接缝认证、局部 STEP 混合包协议化 | 除非 Phase 7 数据或高价值业务订单明确提出强需求 |

## 7. Creo 侧曲面开发与跨端对接清单

### 7.1 四侧通用对接铁律（升锁 `@v1.4.2` 前必过）

1. **显式字段，禁止依赖默认**：导出 `thicken` 显式写 `side ∈ {"side1","side2","both"}`；`surface_offset` 统一写布尔 `reversed`（禁用 `reverse`）；`surface_cut` 显式写 `side ∈ {"positive","negative"}`。
2. **严格 Fail-Closed**：未标定 G1/G2 连续性、支撑面不接触、选点等距多解、缝合超容差等一律报错或上报 `GAP_EXT_PRECONDITION_FAILED`，严禁静默降级、自动放大容差或回退替代后仍报 `PASS`。
3. **自报产物类型与开放片指标**：新增 L3 证据显式填 `output_kind`；纯片体必报实测 `surface_area_rel`、`bbox_abs_m`、`cg_dist_m`（面域质心）与 `open_sheet_metrics`，缺测一律报 `UNKNOWN`。
4. **L2 计划与 L3 执行共享单一能力表**：凡 L2 宣称“可编译”，L3 执行器须有对应分支与重载测试。
5. **替代与可编辑性如实入账**：拉伸代平移放样、关系代偏置、基准面代有限片或只读 `brep/Result`，须在 `feature_substitutions[]` 与 `notes` 写清等价编辑域与失效边界。

### 7.2 Creo 侧行动项（P0 / P1 / P2）

- **P0（升锁 `@v1.4.2` 时立即完成）**：
  1. [compiler.py](../../src/creo_mechdog/crosscad/compiler.py)（L2296 / L4812）取消省略 `thicken.side` 时静默取 `both`（总厚 `2T`）的行为——收到缺省 `side` 的新图直接发出告警或按目标版本显式拒猜；显式 `side="both"` 继续保持已标定的 `PRO_THICKEN_BOTH_SIDES` + `thickness_mm = m_to_mm(T) * 2` 映射。
  2. 检查所有反向导出路径，确保 `thicken.side` 显式、`surface_offset.reversed` 规范；对非 `none/g0` 的未标定连续性请求在 L2 显式报 `GAP_EXT_PRECONDITION_FAILED`。
- **P1（迎接第 2 档试点）**：
  1. 补齐开放片体实测 `area_centroid_m`（替代历史靠对称性推算的质心）、`tight_bbox_m`、`boundary_loops`、`connected_components` 与关键站法向，输出完整 `open_sheet_metrics`。
  2. `S06` 缝合重点验证自定义 `knit_tolerance` 是否**真实传入** Creo `quilt_merge`（确保 `0.02 mm` 间隙不被系统默认更大容差偷合），并报告合并后剩余自由边数。
  3. 扩大 `S01` / `S02`（`5→12 mm`、源宽 `40→60 mm` + 正负反向对照）/ `S03` / `S06` 实机回执、`S07` 非平移/反向截面拒绝替代对照，以及 `S12` 面罩 4 站快照。
  4. 现有采样质量诊断工具（法向夹角、法曲率差、加厚风险）作为可选诊断附件输出，不设为四端必选门禁。
- **P2（红线与避坑）**：
  1. **严禁**用产生实体壁的 `PRO_THIN` 冒充开放片体 `surface_offset`。
  2. 区分“原生放样”与“同向双直线转固定深度拉伸”：后者回执必须写明“第二截面未驱动深度”，若合同要求第二截面随动则编辑验收直接判失败。
  3. 遵守 [AGENTS](../../AGENTS.md) AG-01 第 5 条：Layer 1 语义改动先在 `wudahua/CrossCAD-IR` 提 PR，不得在本仓单边修改。

上述条目开工时按 [BACKLOG](../BACKLOG.md)“曲面、放样与种子库”域登记，本文不替代台账。

## 8. 放行标准与对外表述口径（`2ed2f4f`）

| 可对外发布的结论 | 最低证据条件 |
| --- | --- |
| 某端可创建某原生曲面 | 指定版本、参数范围、正反例、保存重载后 `output_kind` 检查（仅 L1/L2 计划须明确写“离线阶段”） |
| 某方向某操作已验证 | 源端导出 + 目标端重建 + 独立测量该操作输出（区分工具面与交付片体）；整图通过只能称“含该操作的样件通过” |
| 四端某样件族可重建 | 同一设计意图下 `12/12` 方向均有合入 `main` 的有效 L3，逐方向披露严格/近似/替代/`feature` vs `hybrid` |
| 四端某样件族可原位编辑 | 前项成立且 12 方向均完成指定参数无状态二改与拒写对照；只测过半径就只宣称半径可编辑 |
| 某开放片体已通过严格验收 | `output_kind="open_sheet"` 且必测 `surface_area_rel`/`bbox_abs_m`/`cg_dist_m` 与 `open_sheet_metrics` 全实测通过 `evidence verify --strict-completeness` |

**标准表述口径（随 CATIA `#107` 合入同步更新）：**

> 在 **SolidWorks / Creo / CATIA / FreeCAD** 四核间，**单圆弧路径 + 圆弧截面扫掠后双侧加厚**的工程样件族已完成 **`11/12`** 个有向跨端 L3 重建（14 严格 / 3 近似，仅余 `freecad -> catia` 待收官）与 **`8/12`** 个跨端冷启动无状态 L4 改参（全 `task_satisfied`，跨核体积差 `0.10–3.22 ppm`）。协议层已于 PR #110（`2ed2f4f`）上线 `surface_offset` 方向统一、`thicken.side` 缺省告警、G1/G2 Fail-Closed 守卫与开放片体比较器。独立开放片体（`S01/S02/S03/S06`）跨端互操作与自由曲面一般性承诺仍待后续按实测分批放行；FreeCAD 入站 26 份回执中 `2` 份为 `feature`、`24` 份为 `hybrid`（多数为 `mode=brep`）。
