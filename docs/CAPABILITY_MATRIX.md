# MCP_CREO_MechDog 功能能力地图（Capability Matrix）

**BUG-422 · CrossCAD-IR v1.4.5**　导入普通边圆角时，Creo 在边的 25%、50%、75% 参数位置检查两侧外法向。三处夹角均不超过 1° 的光滑缝不参与倒圆。启用相切传播时，共享相邻面且两侧成直角的相切直线和圆弧只保留代表边。作业的 `g1_prefilter` 分列光滑缝和同链重复引用，二者均不计入失败。须重编 `creo_worker.exe`。

**BUG-421 · Phase 8.5**　未声明字段、外侧切除、选区锚点和方向不明确的拔模在编译时拒收。圆周阵列可跨依赖草图分组。多边圆角先合批，降级时作业顶层返回 `degraded`、`attempted_edges`、`succeeded_edges`、`skipped_edges` 和高优先级 `edge_warning`，计数限于降级操作的引用。保存成功与几何验收分开记录，`FAIL`、`UNKNOWN` 和降级均返回 `ok=false`。会话状态并发读共享一次探测，启动时提交前最多等待 2 秒，已占用的任务通道仍立即拒绝。

### [FEAT-282 曲面求值、间隙与取景](work-items/FEAT-282_SURFACE_EVAL_CLEARANCE_AND_FOCUS.md)（已交付 0.144.0）

- 曲面检测沿用 `creo_inspect_surface_quality`。传 `queries=[{"origin":[0,0,50],"direction":[0,0,-1]},{"target_point":[0,0,20]}]`，每项可加 `quilt_id`。默认查活动实体面。先判 `evaluations[].hit`，再用毫米坐标、外法向和右手正交切向建草图。面组方向随面定义。投影落在修剪边界或等距多面时拒绝给出唯一标架。
- 装配检测沿用 `creo_check_interference`。传 `pairs=[{"a":"key","b":[40],"min_ok_mm":0.1,"max_ok_mm":0.6}]`，可用标签、唯一顶层零件名或实例特征 ID 路径。输出 `clearances`，按总装坐标系给最近点和最小间隙。干涉距离按零计。指定配对后禁止用包围盒代替 ProFit。
- 预览沿用 `creo_export_model(format="jpeg")`。传 `jpeg_options.focus_box_mm=[[0,0,0],[20,20,10]]`，每侧留量 `padding_ratio` 默认 0.08，不能与目标平移或额外变焦叠加。回执报告取景框、`focus_applied`、`view_restored`。默认 compact 工具数不变。

> FEAT-285（随 0.146.0 交付，CrossCAD-IR #114）升锁 v1.4.2。导出要求显式方向，省略加厚侧别、未标定连续性和无法证明的缝合容差均拒绝。显式容差限两张 XY 矩形片共整边 JOIN，原生执行前复测间距，不改内核精度。平面偏移沿用 FEAT-270 关联填充。需重编 worker。

### Creo 10 闭合轮廓和交付检查

- BUG-401 在放样面板启动前检查目标窗口。安全警告和检索窗口需由操作员判断，出现自动回溯或 IPC -97 应停止投递并保留现场。
- BUG-402 单一闭合 spline 可省略重复首点。无自定义尺寸或约束的闭合折线、闭合 B 样条在 autodim 请求下使用坐标定位，回执记录实际求解方式。surface_fill 核验重生成、唯一面组和正面积。
- BUG-403 面板支持 `{feature_id:97, open_confirmed:true}` 和标签，数字字符串按当前模型特征号解析。导出检查目标修订并返回 `export_source`。STL 仅支持活动实体，开放面组请用 STEP。`bodies` 统计对象，`with_material` 统计具有实体表面的活动体，`connected_lumps` 统计按共享边连接的独立外壳。计数差不能证明某个对象就是源面组。

本文档按**实际建模与工程功能域**汇总当前服务的能力状态、公开 MCP 黑盒回归覆盖（[tools/blackbox/](../tools/blackbox) 共 **61 个自动场景**：`v0.121.0` 在 Creo 10.0.0.0 **56/56** 通过 `run_id=e21456`，`v0.130.0` 新增 `s57`–`s61` 在 Creo 10.0.0.0 **5/5** 通过 `run_id=2a7356`/`7d6e78`）、已知适用边界，以及关联的开放待办（[统一台账](BACKLOG.md)）。

> **0.135.0** 含 C++ 原生变更（须重编 `creo_worker.exe`，无需重编常驻回调 DLL）：部分交付 `FEAT-271`（原分支编号 `FEAT-270`，因 `v0.134.0` 已占用重编号）。`creo_inspect_surface_quality` 新增 Task 1.1A 在线接缝 G2（双侧导数采集与 `relative_epsilon_per_mm` 分母保护）与 Task 1.1B 裁剪有效 UV 域 K/H 曲率、局部凹曲率半径/加厚风险及 `pull_direction` Draft 拔模检测，并修复边界 `PRO_UV_AMBIGUOUS` 端点探测缺陷（Creo 12.4.0.0 实机 44/44 通过，Creo 10 未测；Task 1.2 及阶段 2–5 仍开放）。
>
> **0.134.0** 交付 `FEAT-270`。钣金折边偏移由 `SMT_THICKNESS` 驱动。开放矩形平面偏置通过草图尺寸关系式跟随源宽度，仍使用替代特征 `RELATION_LINKED_PLANAR_OFFSET`，不覆盖任意曲面。须重编 `creo_worker.exe`。

> **0.132.0** 纯 Python 变更（无需重编 `creo_worker.exe`）：交付 `FEAT-269`（CrossCAD C1 单圆弧/单腰形槽草图改用 `autodim` 暴露可编辑尺寸，点轴 `through_all` 通孔 `both_sides=True` 双向贯穿支撑宿主加厚后改参，新增 Wave 4 MVP-10 Creo 10 实机 L4 运行器；Creo 10 实机 8/8 任务产出 16 份回执，6/8 两步全绿，2/8 Step 2 如实记 `geometry_only`/`B_adapter_codec`）。
>
> **0.131.2** 含 C++ 原生变更（重编 `creo_worker.exe`）：装配默认 `fit="tight"` 改按组件实体 tessellation 并集紧包络取景（`BUG-410`），`summary`/`compact` 与导出回执统一合并精简 `preview` 并去重（`BUG-411`），组件记录新增 `source_model_name`（`BUG-412`），显式 `dir` 且 ≤300° 的 `ARC_MAJOR_SWEEP` 降为 `info`（`BUG-413`），`creo-modeling` 手册补齐 `plans/*.plan.json` 原生阶段计划重放路由（`DEV-153`）。
>
> **0.131.1** `DEV-152` 更新 CI 与发布流程，建模能力不变。
>
> **0.131.0** 独立 L4 试验 `crosscad-edit-trial/0` 检查改参后原模型能否继续编辑。Pilot #0–#3 已有 Creo 10 回执 23/23，服务能力声明保持 L2。弯管支持圆弧路径 `surface_sweep` 和以 `surface_planar` 为工具的 `trim_surface`。
>
> **0.130.3** `DEV-151` 启用[团队看板 #29](https://github.com/wudahua/MCP_CREO_MechDog/issues/29)，在 PR 中同步检查状态、审阅意见和合入回执。建模能力与前版一致。

> **0.130.2** `DEV-150` 将全量单测改为按模块多进程执行，保留 `--jobs 1` 串行诊断和主进程统一写入的发布证据。建模能力与前版一致。

> **0.130.1** 纯 Python PATCH（无需重编 `creo_worker.exe`）：合入 PR #27 交付 `FEAT-264`（离线平底盲孔 `+Z` 轴向材料区间核验 `check_blind_hole_z`）与 `BUG-409`（`.gitattributes` 固定 9 份既有 CRLF 种子报告原字节并隔离 `test_stl_export_solid_gate.py` 通道占位文件，修复 Windows R9 误报）。此前 **0.130.0** 交付 Wave 1 Creo 10 回归修复（`BUG-404`–`BUG-408`、`DEV-148`、`DEV-149`，重编 `creo_worker.exe` 与常驻回调 DLL）：崩溃恢复/安全警告弹窗实时拦截（`blocking_dialogs`）、83 点闭合周期 B 样条 `surface_fill` 端盖修复、Creo 10 `resident_panel` 放样截面/导线引用与提示统一、纯曲面 STL 导出前置拒绝（`STL_REQUIRES_ACTIVE_SOLID`）、`inspection_summary.single_material_solid` 判定、`.ibl` 过时说明清理，以及无警告成功 `compact` 回执压缩（-45%～-47%）。此前 **0.129.0** 交付 `FEAT-263`，锁定 CrossCAD-IR v1.3.0。

> **验收原则（DEV-140）**：以“自动化单测 + 公开 MCP 黑盒 / Creo 10 实机 + AI Agent 真实建新模型视觉与几何合理”为准；不再要求 WorkBuddy 人工黑盒或 Creo 9/12.4 跨版本对照，其他环境收到具体问题再新开缺陷。

## 总览表

| 功能域 | 公开能力摘要 | 黑盒场景数 | 当前开放待办 |
| --- | --- | ---: | --- |
| [1. 草图与约束](#1-草图与约束) | 直线、矩形、圆、圆角矩形、槽、`arc_slot` 弧形槽、`polygon` 多边形、圆弧、椭圆、`b_spline` 样条（含多实体共享顶点自动合并与收敛恢复）、构造线、自动焊接闭环、解析线+圆弧 2D 布尔外环合并（`contour_union`）、倾斜解析平面、子区域拉伸 | 9 | [0 项](BACKLOG.md#草图与约束) |
| [2. 基础实体与特征编辑](#2-基础实体与特征编辑) | 拉伸（盲深/`to_next`/`to_surface`/`start_offset`/拔模/薄壁/双侧）、旋转、标准/螺纹孔、螺旋扫描、`feature_state` 删改与参数改写 | 8 | [1 项](BACKLOG.md#基础实体与特征编辑) |
| [3. 圆角与倒角](#3-圆角与倒角) | 恒定半径圆角、圆锥曲线圆角（`conic_rho∈[0.05,0.95]`）、变半径圆角（`variable_radii` + `transitions`）、全圆圆角、G2 曲率连续圆角、`d1_d2` per-set 参考面/共面消歧、`distance_angle` `auto_planar_neighbor`/逐边参考面、环形台阶宽度与凹边符号预检、`deduplicate_same_circle=false` 直通与 `PRO_CURVCOLL_TAN_INSTR` 切向链传播、`export_ir_source` 真实 `propagate_tangent` 导出与同特征同半径合批（`BUG-365`）、零匹配跳过与失败诊断 | 8 | [0 项](BACKLOG.md#圆角与倒角) |
| [4. 阵列、镜像与多实体](#4-阵列镜像与多实体) | 轴阵列（含基准轴自动重排与 `full_circle`/`total_angle_deg`）、2D 线性阵列、曲线阵列拉伸、特征镜像（含同计划/跨计划 `revolve`/`sweep`/`axis_pattern`/`linear_pattern` 镜像与 `associative=true` 关系式关联镜像）、多实体新建/`body_labels` 作用域/布尔运算/抽壳 | 5 | [1 项](BACKLOG.md#阵列镜像与多实体) |
| [5. 曲面、放样与种子库](#5-曲面放样与种子库) | 12 枚免回调混合种子放样（内部辅助 `loft_append.append_loft_callback_free` 非公开 MCP 入口，公开路线见第 5 节）、空间 3D 曲线、边界混合（含 Creo 10 `resident_panel` 常驻回调实机闭环、`tangent` `stretch∈(0,5]` 与导线边界）/填充/修剪（`BUG-115` 同计划链路已解除）/合并/实体化、`surface_extend`（`same=2`/`tangent=3`）、`delete_body`/`delete_quilt`、`extrude(mode="surface")` 拔模与 `depth2_type="blind"/"to_surface"` | 4 | [1 项](BACKLOG.md#曲面放样与种子库) |
| [6. 钣金](#6-钣金) | 新建钣金、原生平面首壁、附着折边法兰（`bend_outside` / `corner_relief` / `miter_cuts`，`creo_capabilities` 展开 `nested_fields`）、180° 闭合卷边实体等效配方（`sheetmetal_closed_hem`）、折弯/切口/展平与折回 | 2 | [0 项](BACKLOG.md#钣金) |
| [7. 装配与干涉](#7-装配与干涉) | 装配创建、`default`/`packaged` 位姿约束（含 `transform_13` 13 元组、正交化与手性诊断）、同源零件冻结快照复用（`reuse_snapshot`）与去重重载零漂移校验、嵌套子装配递归 `native_bundle` 打包与同步/异步摘要透出（`BUG-359`/`FEAT-251`/`BUG-368`）、嵌套子装配干涉叶级标识（`BUG-368`）、SO(3) 组件阵列、删件与替换、分色、实例包围盒、干涉检查与分页 | 4 | [0 项](BACKLOG.md#装配与干涉) |
| [8. 工程图、检测与视觉预览](#8-工程图检测与视觉预览) | 质量属性/what-if 密度/惯量张量、点/射线探测、离线平底盲孔 `+Z` 材料区间核验（`check_blind_hole_z`）、通孔五线净空与凸台外露高度核验（`check_through_hole_z`/`check_boss_height_z`）、安装孔孔型/直径/阵列位置逐孔比对（`compare_hole_pattern`）、空间弧长/距离查询、`surface_type_summary`、`single_material_solid` 判定、`edges` 统一 `type_name`/`midpoint_mm` 与 `fields` 投影、JPEG 正交与自定义视图矩阵导出（含 Creo 10 隐藏坐标系）、纯曲面 STL 导出前置拒绝（`STL_REQUIRES_ACTIVE_SOLID`）、`list_jobs`/`list_models` 增量索引、工程图视图/剖视图/局部放大图/装配自动 BOM 与标注 | 11 | [0 项](BACKLOG.md#工程图检测与视觉预览) |
| [9. MCP 协议、IR 与工程治理](#9-mcp-协议ir-与工程治理) | compact/full 工具面、能力按需检索、16 篇零件/曲面/钣金/跨软件配方、视觉自检与建模参考 Skill（`0.132.0`）。独立 L4 试验 `crosscad-edit-trial/0` 检查改参后原模型能否继续编辑。Pilot #0–#3 已有 Creo 10 回执 23/23，服务能力声明保持 L2。弯管支持圆弧路径 `surface_sweep` 和以 `surface_planar` 为工具的 `trim_surface`。另含崩溃恢复/安全警告弹窗实时拦截（`blocking_dialogs`）、无警告成功 `compact` 回执压缩（`DEV-149`）、静态预检、受控长任务取消与通道恢复状态机（`creo_cancel_job(auto_recover=...)`）、`creo_server_info.crosscad` L2 能力声明（`CR-07`）、`creo_execute_ir`（统一 crosscad 路由、`dry_run=true`、`compact`/`summary`/`poll` 离线拒收压缩与 `*.ir_skeleton.json` 骨架识别 `BUG-371`、内联解包 `creo-analysis/1`、升锁 MIT `wudahua/CrossCAD-IR@v1.3.0` 零豁免 Layer 1 契约校验与离线 `conformance-adapter` L1/L2 CI 门禁、Profile `1.2.0` / `crosscad-ir/1.2` 冻结 `surface_cut`/`var_fillet`/严格 `extrude_direction_basis`/缺省 `box` `front` `+Z` 与 `extensions_used`/`extensions_required` 完整语义 `CR-03`/`CR-05`、导出器按需扩展声明与写盘前 `crosscad_ir.validate()` 硬自检 `CR-04`、级联 `trim_surface`）、逆向导出 `1.3.0`、C1 节点编译（**36/39**，含 `FEAT-263` 受限 `draft`、 `FEAT-260` 开放截面 `surface_sweep`、`FEAT-261` 受限 `mirror_body`、`helix.reverse` 与自定义截面螺旋扫掠 `FEAT-255`）、C00–C05 离线硬核验与整装 `run_analysis_file` 入口、`compact` 更新检查提示修复（`BUG-372`）、跨仓双端契约/R9/R12 离线门禁、Creo 10 7/7 L3 实机证据（含首次真实 `catia -> creo` 两套交接包）、`ResultProjector`、飞行记录器、静态 C++ 分派表与四道发版硬门禁 | 11 | [1 项](BACKLOG.md#mcp-协议ir-与工程治理) |
---

## 1. 草图与约束

- **BUG-420**　隐式退化线清理保护约束或尺寸引用的短线及两端相切的连接线，焊接不跨过已连接的短边。新建带微小连接线的设计意图零件使用绝对精度 0.0001 mm。求解后超出回滚阈值时，撤销该截面的约束和尺寸并按原坐标重建，在 `design_intent_receipt` 报告实际损失。等半径圆角轮廓的微小直边和跨度辅助尺寸单列，不计入导入尺寸。IR 作业按原生回执汇总保留数，支持分页与轮询。[回归用例](../tests/unit/test_bug420_sketch_intent.py)
- **BUG-414（BUG-405 后续）**　非周期 `b_spline` 首尾控制点完全相同时，校验权重数量、有限性与正值后，将完全一致的正权重按省略权重处理。保留原节点和控制点，不转成周期曲线。开放曲线与非等权曲线保持原值。用于避免 Creo 10 对闭合草图执行 `surface_fill` 时无有效几何。[回归用例](../tests/unit/test_b_spline_schema.py)
- BUG-398：周期 B 样条在 Toolkit 锁外执行端点和轮廓预检。全 1 权重与无权重走同一采样路径。过密输入超出采样或候选比较预算时拒绝，建议拆分草图。

- **核心能力与代表工具**：`creo_create_sketch` 或在 `creo_execute_plan` 内嵌 `sketch`；支持 `line`、`rectangle`、`circle`、`rounded_rectangle`、`slot`、`arc`（端点/角度/大圆弧 `sweep_deg`）、`ellipse`、`b_spline`（`through_points` + 起止切矢，或 `periodic=true` 周期闭合控制点+区间断点精确转夹持）、`construction` 构造线；默认 `endpoint_policy="weld"` 自动焊接 `<=1e-3 mm` 缝隙（含 3 位小数圆弧），支持参考无关解析倾斜平面与多轮廓 `contour_union` / `region` 子区域选择。
- **已知边界**：极端复杂度多实体样条偶发需要显式控点或拆草图；语法详见[参考语法](REFERENCE_SYNTAX.md)。
- **黑盒回归（`s06`、`s07`、`s09`、`s31`–`s36`）**：
  - `s06_arc_3decimal_seam_autoweld`：三位小数圆弧端点默认自动焊闭环
  - `s07_bspline_through_points_tangents`：闭合 `b_spline` 起止切矢放样成体
  - `s09_analytic_tilted_plane_sketch`：解析倾斜平面无参照草图与对称贯穿切
  - `s31_sketch_rounded_rect_slot_and_construction`：圆角矩形、槽口、构造线与精度容差
  - `s32_sketch_arc_sweep_deg_major_and_endpoint_form`：大角度圆弧与共圆弧不重叠校验
  - `s33_sketch_ellipse_and_spline_coordinates`：椭圆闭式面积与插值样条
  - `s34_sketch_endpoint_weld_and_line_arc_snap`：线弧微缝焊接与端点吸附
  - `s35_extrude_region_closed_chain_and_interior_point`：多区域草图子域内点选择拉伸
  - `s36_sketch_contour_union_touching_polygons`：相触矩形轮廓自动外环合并
- **当前开放项**：当前无开放待办（`FEAT-114` 已于 `0.110.0` 交付）。

## 2. 基础实体与特征编辑

**MD07 第二阶段 · 边界分类与局部放样（FEAT-296，0.153.0）**　[只读 Python 助手](../src/creo_mechdog/stl_sections.py)处理已排序的点列，不读写模型。输入的边界路径须由实际网格邻接关系确定，不能把开放边界当作造型截面自动封闭。

- `classify_boundary(points, planarity_tolerance=tol)` 使用源坐标单位。仅首尾精确相同表示环。沿面积向量法向测量顶点相对均值平面的最大偏差，区分开链、近似平面环、空间环和不确定环。最长 50,000 条边，不判断自交、开口用途或能否补洞。
- `build_section_loft_plan(rings_mm, chord_tolerance_mm=tol)` 接受 2–6 层按 Z 递增的局部 XY 截面。每层 3–512 个逆时针采样点，末尾再重复首点。须提前确认单位、对齐接缝和采样对应关系。各层共用简化索引，保留首点，默认每层至多 64 段。拒绝超差、交叉和部分扭转。中间层抽查不能排除所有自交。
- 人工核对 `max_sample_error_mm`、`retained_indices` 以及 `first_z_mm` 后，可用 `loft_args` 和新模型名显式调用 `creo_new_loft_part`。该调用会创建带人工端盖的局部实体。首层移到 Z=0，需保留源坐标变换。弦差仅针对输入点列，须在 Creo 重载后另做独立截面核验。见[合成测试](../tests/unit/test_stl_sections.py)。

**MD06 第五批 · 双面孔与多级阶梯孔（FEAT-294，0.152.0）**　将已确认长度单位、开启几何识别的完整可信 `creo_inspect_stl` 回执交给 [Python 规划器](../src/creo_mechdog/stl_stepped_bores.py)。摘要只核对源文件，不能验证回执真伪。

```python
from creo_mechdog.stl_stepped_bores import build_stepped_bore_plan

plan = build_stepped_bore_plan(inspection, expected_sha256=digest)
args = plan["execute_args"]  # 交给 creo_execute_plan 预检
```

沿识别主轴将单圆盘配准到模型 Z 轴，保留双向毫米变换 `registration`。各孔位 `sites` 记录贯穿、盲孔或相对盲孔，`web_mm` 标明两侧盲孔间的剩余厚度。每段直壁对应一个独立原生孔，`cuts` 将特征名与入口端、来源壁面和底面或台阶面配对。贯穿时先打通最小孔径，再从两端由深到浅扩孔。所有深度均从各自端面量起。各级定位尺寸独立，移动孔位时须同步修改同轴各级。默认预检、禁止覆盖、要求实体及保存重载核验。确认计划后另取新模型名并显式关闭 `dry_run`。

支持圆柱直壁、平底和环形台阶，要求有阶梯或两端盲孔。平面和壁面各至多 16 段，外壁计入上限。反向扩径形成的内腔、相交孔、锥壁、缺失台阶或无法分辨的薄隔层会被拒绝。见[合成样例与拒绝测试](../tests/unit/test_stl_stepped_bores.py)。未增加 MCP 工具。

**MD06 第二批 · 原生圆盘计划（FEAT-291，0.150.0）**　离线 Python [build_stl_disc_plan](../src/creo_mechdog/stl_disc_plan.py) 将[首批识别](https://github.com/wudahua/MCP_CREO_MechDog/pull/42)的完整回执转换为新零件的草绘、拉伸、原生孔及可选的基准轴与轴阵列。使用可信的本地识别回执和独立记录的 STL 摘要。摘要只核对源文件标识，无法证明回执内容未被修改。

```python
from creo_mechdog.stl_disc_plan import build_stl_disc_plan

plan = build_stl_disc_plan(inspection, expected_sha256=source_sha256)
args = plan["execute_args"]  # 传给 creo_execute_plan，默认 dry_run=True
```

- 仅接受已确认单位、完整归类且无拓扑异常的单圆盘，底面中心在原点，沿 +Z 拉伸。限单个直通孔、顶侧平底沉孔或锥形沉头通孔、以原点为中心的等径等距通孔阵列。拒绝盲孔、缺孔形成的不规则组、附加台阶和未配准坐标。几何一致性阈值 0.001 mm，壁高与直径须大于 0.01 mm 且不超过 100,000 mm。
- 圆柱直径取两端平均值，锥形入口按高差和直径差反求夹角。阵列取实测首孔，逐孔核对生成位置，保持测量值，不猜公称尺寸。证据不足或冲突抛出 `ValueError`，不返回部分计划。详见[合成用例](../tests/unit/test_stl_disc_plan.py)。
- 函数不读文件、不调用 Creo。先核对尺寸和预检结果，再显式指定新名称并将 `dry_run` 改为 `False`，保留禁止覆盖、实体断言及保存重载验证。成功后仍需复验实际孔位与尺寸。无新增 MCP 工具。

- **核心能力与代表工具**：`creo_extrude`（盲深、`through_all`、`to_next`、`to_surface`、双侧 `depth2`、拔模 `draft_angle`、薄壁 `thin_side`、`cut_side`、`into_material`、`mirror_plane`）、`creo_revolve`、`creo_hole`、`helical_sweep`、`creo_feature_state`（同计划含依赖删除/抑制/恢复）、`creo_set_dimensions` / `creo_set_sketch_dimensions`。
- **已知边界**：`helical_sweep` 采用空间螺旋线 + 原生扫描（精度稳定）；独立修饰螺纹特征尚未接入；多实体拉伸需配合 `new_body` / `body_labels`（见第 4 域）。
- **黑盒回归（`s05`、`s08`、`s10`、`s11`、`s13`、`s21`、`s30`、`s38`、`s39`、`s42`）**：
  - `s05_plate_hole_summary_and_compact_dedup`、`s08_cut_side_outside_and_into_material`、`s10_hole_feature_face_and_point_on_face`、`s11_revolve_and_shell`、`s13_verify_mode_memory_and_replace_if_exists`、`s21_helical_sweep_constant_axis_thread`、`s30_creo_execute_ir_with_semantic_ref_live`、`s38_extrude_depth2_and_to_next`、`s39_extrude_draft_and_thin_side`、`s42_feature_state_same_plan_and_dependency_delete`。
- **当前开放项**：[BACKLOG#基础实体与特征编辑](BACKLOG.md#基础实体与特征编辑)（`FEAT-123`；`FEAT-181` 已于 `0.112.0` 经 SDK 实证评估结项）。

## 3. 圆角与倒角

- **核心能力与代表工具**：`creo_round`、`creo_chamfer` 与计划内 `round`/`chamfer`；支持 `geometry_selector`（端点/近点自动 closest）、`edge_filter`（`on_face` 解析平面、`merge_same_circle`、`full_circle`）、`full_round` 边对、`curvature_continuous` G2 圆角、`d1_d2` per-set `reference_surface`（共面分离面按边邻接消歧）、`dry_run` 预检、`sequential` / `skip_failed` 与结构化失败诊断（`radius_too_large` / `degenerate_full_round` / `adjacent_surface_ids`）。
- **已知边界**：变半径圆角已于 `0.111.0` 通过 `variable_radii` + `transitions` 交付；非轴对齐斜面的 `d1_d2` D1/D2 落面方向需结合 `resolved_references` 预览确认。
- **黑盒回归（`s15`–`s18`、`s46`–`s49`）**：
  - `s15_round_dry_run_and_derived_closest`、`s16_chamfer_per_set_reference_surface`、`s17_chamfer_coplanar_split_face_and_zero_hit`、`s18_edge_filter_on_face_plane`、`s46_round_batch_alias_skip_failed_and_inventory`、`s47_round_full_round_and_g2_verification`、`s48_round_failure_diagnostics_degenerate_and_radius_too_large`、`s49_chamfer_propagate_and_on_faces_selector`。
- **当前开放项**：当前无开放待办（`FEAT-040` 已于 `0.111.0` 交付）。

## 4. 阵列、镜像与多实体

**MD06 第三批 · 圆盘配准与非规则通孔群（FEAT-292，0.152.0）**　离线 Python [build_registered_hole_group_plan](../src/creo_mechdog/stl_hole_group.py) 接收[首批识别](https://github.com/wudahua/MCP_CREO_MechDog/pull/42)生成的可信完整回执。使用独立保存的源文件摘要配对，摘要不能验证派生数据真实性。

```python
from creo_mechdog.stl_hole_group import build_registered_hole_group_plan

plan = build_registered_hole_group_plan(inspection, expected_sha256=source_sha256)
args = plan["execute_args"]  # 传给 creo_execute_plan，默认仅 dry_run
```

- 自动建立右手局部系。外圆柱首端中心为原点，识别主轴为 +Z。投影源 X 作为局部 X，主轴与源 X 的点积绝对值 ≥0.95 时改用源 Y。圆盘绕轴朝向无唯一解，模型采用约定朝向。新件在局部 XY 建模，`registration` 的 `source_mm_to_model_mm` 和 `model_mm_to_source_mm` 为逐行存储的 4×4 矩阵，左乘齐次列向量。原始 STL 坐标先乘 `scale_to_mm`，已换算的识别回执无需再次换算。
- 仅限两个平行端面、单外圆柱和 2 至 15 个贯穿直孔。允许孔径、半径和角距不同。按局部 X、Y 排序，孔位取两端中心的平面投影均值，直径取两端平均值，`hole_sources` 记录本次标签与源首面索引。始终逐孔建 Hole，忽略阵列提示，不补孔。若需原生等距轴阵列，另见[第二批](https://github.com/wudahua/MCP_CREO_MechDog/pull/43)。
- 几何一致性阈值 0.001 mm。拒绝未知单位、局部网格、端面不符、盲孔、沉孔、相交或接触边缘的孔。证据异常抛出 `ValueError`。函数不操作 Creo。预检通过并复核尺寸后，另指定新名称、显式关闭 dry_run，保留禁止覆盖、实体断言与重载核验。无新增 MCP 工具。[单测](../tests/unit/test_stl_hole_group.py)

- **核心能力与代表工具**：`creo_axis_pattern`（支持自动将引用基准轴重排到 leader 之前，并显式拒绝圆角 leader）、`creo_linear_pattern`、`creo_curve_array_extrude`、`creo_mirror`（`extrude`/`revolve`/`sweep` 等特征回放镜像与曲面 quilt 镜像；`kind='body'` 明确不支持并指引替代）、多实体创建/布尔/作用域切除/分色与抽壳（`body_labels` / `body_id`，含非法作用域错误诊断 `F08_SCOPE_RESOLVE_FAILED`）。
- **已知边界**：原生曲线驱动阵列尚未接入；关联式特征镜像（`mirror(associative=true)`）已于 `0.110.0` 交付，通过原生回放 + `ProRelset` 关系式绑定源/镜像尺寸实现修改源尺寸后镜像侧自动对称随动。
- **黑盒回归（`s19`、`s40`、`s41`、`s50`）**：
  - `s19_axis_pattern_auto_reorder_and_mirror`、`s40_multibody_scope_cut_boolean_extent_recolor`、`s41_multibody_shell_by_body_id_and_invalid_scope`、`s50_axis_pattern_unsupported_round_leader_and_linear_pattern`。
- **当前开放项**：[BACKLOG#阵列镜像与多实体](BACKLOG.md#阵列镜像与多实体)（`FEAT-032`）。

## 5. 曲面、放样与种子库

**MD07 第五阶段 · 局部跨缝平滑放样（FEAT-308，0.162.0）**　[只读 Python 规划器](../src/creo_mechdog/stl_seam.py) `plan_seam_blend(levels, seam_index=..., max_gap_mm=..., max_shift_mm=..., max_angle_deg=...)` 沿用下方连续截面的毫米制输入。选取同一区域连续 3–6 层，共用截面只保留一次，`seam_index` 为从 0 起算的内部层索引。断层、跳过或分区时拒绝跨接。

- `straight_estimates` 在每个内部截面各边的两端与中点估算前后直纹面的有向法向夹角（度，按相同绕向计算）。这是按对应点直线插值得到的采样基准，不能代替真实曲面测量。由调用方先确认允许光顺的区域和角度上限，任何内部层超限均列入 `blocked_indices` 并返回 `loft_args=None`。
- 通过筛选后可将 `loft_args` 与新模型名交给 `creo_new_loft_part`。以 `base_z_mm` 还原局部轴向位置。该候选将窗口内截面放入同一个原生平滑 Blend，带人工端盖，不修改原分段或装配。需在保存重载后核对跨缝法向、留出截面误差及编辑再生。不能据此宣称全局 G1、G2 或消除截面多边形的纵向棱线。

**MD07 第三阶段 · 连续截面分区与分段放样（FEAT-302，0.157.0）**　[只读 Python 规划器](../src/creo_mechdog/stl_regions.py) `plan_section_runs(levels, max_gap_mm=..., max_shift_mm=..., max_sections=6)` 处理同一坐标系下 2–256 个严格递增的 `(z_mm, paths)` 层。逐层传入全部有序 XY 点列，包括空层。单环采用可比的等弧长采样，3–128 点，末尾精确重复首点。上游须确认单位、切片邻接和采样精度，分叉层按不可用层传入。

- 空层、多路径、开链、无效环及孤立层记录在 `skipped`。按逆时针统一绕向，循环移动起点以最小化最大对应点位移。层距超限、采样数变化、位移超限或中间层抽查异常时断开，在 `breaks` 记录断开后的首层。索引从 0 开始，首尾均包含。
- `regions` 内按区间数均衡拆段，每段 2–6 层。相邻段共用完整端环。每段单独使用新模型名与 `loft_args` 显式调用 `creo_new_loft_part`，按 `base_z_mm` 放回公共坐标。结果为独立封端实体，未自动装配、布尔合并或保证切向连续。抽查不能证明连续曲面无自交，须另行复核导出几何及实际接缝。

**MD07 第六阶段 · 自适应选层与分区误差核验（FEAT-309，0.162.0）**　[只读 Python 助手](../src/creo_mechdog/stl_adaptive.py)面向已确认允许平滑的单个连续区域。在同一毫米坐标系中提供 3–256 层与 FEAT-302 同格式的单环截面。断层、多路径或无法对应时拒绝跨接。

- `plan_adaptive_lofts(levels, max_gap_mm=..., max_shift_mm=..., tolerance_mm=..., max_sections=6, required_indices=())` 保留首尾、靠近中间高度的一层和指定索引，再按实际层高逐段插入对应点线性预测偏差最大的超限层。层距限制用于原序列，点位移限制同时用于保留层。每件预算可设 4–6 层，均衡分段后每件至少 3 层。相邻件复用同一轮廓及点序。各段的 `loft_args` 配新模型名交给 `creo_new_loft_part`，按 `base_z_mm` 还原轴向位置。各件有人工端盖，未创建装配或跨件相切约束。
- `linear_peak_mm` 只反映输入层的线性估算。另排包含留出层的测量表，在重载后验证零件版本及切片位置，逐层测双向轮廓偏差。用 `check_section_errors(expected_z_mm, measurements, tolerance_mm=...)` 核验整张表。预定高度递增，分界高度写两次，实测项按顺序传入 `(从零起算的段号, 名义高度, 最大偏差)`。缺项、错序或重复同侧均拒绝。返回峰值及超限行号，行号对应测量表，须按高度映射回候选层，必要时补切后再通过 `required_indices` 指定。测量表通过只覆盖已查样点，不保证全曲面公差或 G1。

[FEAT-306](work-items/FEAT-306_PS5_V92_REALISM_AND_EMBLEM.md)（v0.161.0）新增纯 Python 通用助手 [emblem_helpers.py](../src/creo_mechdog/emblem_helpers.py)（多闭合轮廓矢量徽标 `vector_emblem_loops_entities`、居中错排微孔阵 `staggered_micro_hole_array_entities`、内部防漏光遮挡板 `light_blocker_baffle_ops`），更新消费电子装配配方第 7 节，并完成 PS5 DualSense V9.2 27 件中近景精修实机闭环（Creo 10 `ProFit` 0 干涉、38/38 间隙全 ok、27 BREP STEP、7 视角目视通过）。

[FEAT-304](work-items/FEAT-304_PS5_V91_TRUE_SILHOUETTE.md)（v0.159.0）扩展 [parting_helpers.py](../src/creo_mechdog/parting_helpers.py)，按顶点生成圆角、同源互补切除和共形槽帽。输出供 `creo_execute_plan` 使用的草绘实体与操作，不增加原生算子。实际干涉与装配间隙须另测。

[FEAT-301](work-items/FEAT-301_V8_THIN_WALL_ENCLOSURE_AND_DPAD.md)（v0.155.0）新增薄壁分壳与方向键助手 [enclosure_helpers.py](../src/creo_mechdog/enclosure_helpers.py)（双向螺柱/导向孔/加强筋、尖头五边形方向键与精确同形异形孔、C2 双色方向标识及 Z 向爆炸装配位姿），同步更新[薄壁外壳配方](../src/creo_mechdog/recipes/thin_wall_housing.md)第 4 节。

[FEAT-300](work-items/FEAT-300_V7_TRUE_DUALSENSE_AND_VAR_ROUND.md)（v0.155.0）修复 `round(variable_radii=...)` 多边独立控制点求值（每条匹配边各自绑定 `PRO_E_STD_POINT_COLLECTION_APPL`，配合顶层 `propagate="chain"` 可作用于对称自由曲面相切链），并新增离线分壳与共形雕塑助手 [parting_helpers.py](../src/creo_mechdog/parting_helpers.py)（弯曲 U/V 分色偏移、向心球面内凹刀具、48 边高密圆环）。

[FEAT-284](work-items/FEAT-284_SURFACE_DETAIL_AND_PS5_V61.md)（v0.154.0）支持把单曲线草图投到一张实体面。投影和零件光学着色共用[快照选面](reference/surface_and_quilt.md)，零命中或歧义拒绝执行。

- **FEAT-271 Task 1.1C（v0.155.0）**：[合并面组中缝测量](reference/surface_and_quilt.md#合并面组中缝测量)。`creo_inspect_surface_quality` 支持单条 `shared_edge` 或 `seam_plane` 加 `seam_faces` / `seam_quilt`。单面要求唯一开放截线，双面要求唯一位于截面内的共享边。位置、夹角、曲率和两侧有效站数分别报告。回归见 [Creo 10 驱动](../tools/live_tests/test_feat271_task11c_merged_seam_live.py)。

- BUG-397：原生准入阶段拒绝且未派发、未修改时，按作业和随机令牌释放本次放样面板保护。模型基线冲突仍须对账。compact 已提供 `creo_reconcile_model`，先使用 `mode="inspect", live=false` 检查证据。

- **核心能力与代表工具**：12 枚免常驻回调混合种子库（`creo_list_seeds`、`creo_new_loft_part`：直线 2–6 截面 / 平滑 2–8 截面，支持 XZ/YZ/XY 平面新建并追加实体特征；`0.110.0` 内部 Python 辅助函数 `loft_append.append_loft_callback_free` + `import_geometry(mode="add"|"cut"|"new_body")` 可免回调向已有零件追加放样（**注意：该辅助函数没有对应的公开 MCP 工具或 plan op**，仅能被同进程 Python 脚本直接调用，见 `BUG-378` 纠偏；通过 MCP 工具追加截面/放样的公开路线是：常驻回调 `creo_surface_loft`/`creo_loft`（先 `creo_callback_status(enable_autostart=true)`），或用 `creo_new_loft_part` 新建带 2–8 截面放样的零件后用 `extrude`/`mirror`/`boolean_bodies` 组合））；常驻回调就绪时支持 `creo_loft`、`creo_surface_loft`（含 `tangent` `stretch∈(0,5]` 与 `first_guide`/`last_guide` 切矢支持）；`0.122.0`（`FEAT-259`）新增原生 **`surface_extend`**（`PRO_FEAT_EXTEND=989`，`extend_type="same" [2] | "tangent" [3]`，支持 `quilt`+`edge_near`/`all_boundary_edges` 及显式 `edge` 引用）、**`delete_body`**（`PRO_FEAT_REMOVEBODY=1307`）、**`delete_quilt`**（`PRO_FEAT_RM_SURF=1243` + `PRO_SURFCOLL_QUILT_SRFS`）、放开 `extrude(mode="surface")` 的 `draft_angle` 与 `depth2_type="blind"/"to_surface"`，并解除 `BUG-115` 同计划 `surface_fill -> surface_trim -> thicken` 限制；`FEAT-271` Task 2.1 在 `creo_execute_plan` 公开 **`intersect_curve`**（Quilt–Quilt 与 Quilt–基准面求交，基准面固定 `PRO_CURVE_TYPE_MULTIPLE_SEL + PRO_SURFACE`，支持 `all_branches` 不合并 / `require_single` 拒绝多解 / `nearest_midpoint` 等距平局拒绝）与受限公开 **`surface_curve_offset`**（显式限定 `offset_semantics="kernel_normal_to_surface"` 沿参考面法向偏移，非测地沿面距离，固定最小树型）；`FEAT-271` Task 3.3 在 `creo_surface_round` / `surface_round` 公开 **Chordal（弦长圆角，`round_type="chordal"` + `chordal_length_mm`）** 与 **Conic（二次曲线圆角，`round_type="conic"` + `conic_rho∈[0.05,0.95]`）**（Creo 10 实机通过）；另支持 `creo_quilt_merge`、`creo_solidify`、`thicken`、`creo_new_airfoil_blade`、`creo_measure_surface_curvature` 及[配方索引](../src/creo_mechdog/recipes/)。
- **已知边界**：免回调放样严格限定直纹 2–6 截面、平滑 2–8 截面且无引导线；**免常驻回调 `surface_boundary_fill`（四边两方向）经 `v0.122.0` Creo 10 实机双路径探针证实被内核阻塞**：Route A（`INCOMPLETE` + `ProFeatureElemtreeExtract`）返回 `create_code=0 / extract_code=-18`，Route B（直建 `Probbl.h` 完整树）在 `TAN_COND_TYPE=0/1/2` 均返回 `create_code=-2`（`TAN_COND_FREE` 未在 Creo 10/13.4 SDK 定义），因此保持 Fail-Closed 门控，区别于可用的常驻回调 `surface_loft`（`usable_now=true`）；`surface_extend` 实测 `type=0` 再生 `status=6`、`type=1` `create_code=-1`，仅开放 `same=2` 与 `tangent=3`；`delete_quilt` 移除全部面后 Creo 仍在 `ProSolidQuiltVisit` 保留 0 面空槽，回执以 `target_quilt_removed=true` 与 `after_non_empty_quilt_count` 判定。`surface_loft` G2 `curvature` 连续、Normal 与导线切矢受 PTC SDK `Probbl.h` 上限限制保持 Fail-Closed；`resident_panel` 已于 `0.112.1` 通过 Creo 10 常驻回调实机回归（`tools/live_tests/test_feat101_resident_panel_live.py`），并随 `FEAT-271` Task 1.2 开放受限公开 `control_points`（仅 2 开放曲线截面、无导线、1–2 组控制点、常驻回调就绪；超界提交前返回 `LOFT_CP_*` Fail-Closed）。`FEAT-271` Task 2.1 中 `surface_curve_offset` 仅覆盖法向偏移，测地沿面偏移（`OFFSET_IN_QUILT` / `PRO_OFFSET_BOUNDARY`）、`project_curve_chain`（Project 无 C TOOLKIT 元素树）与 `wireframe_chain_loft`（Creo 10 `element_tree` 多段链铺面完成返回 `-1`）继续保持 Fail-Closed。`FEAT-271` Task 3.3 中 `surface_round` G2（`round_type="g2"` / `curvature_continuous`）因 Creo 10 实机接缝曲率差测得 `0.033761 /mm`（超 `0.005 /mm` 容差），继续保持 `SURFACE_ROUND_G2_UNVERIFIED` Fail-Closed。
- **黑盒回归（`s20`、`s29`、`s45`）**：
  - `s20_new_loft_part_yz_and_append_extrude`、`s29_seeds_12_and_missing_combo_rejection`、`s45_spatial_curve_from_points_and_edge_inspect`。
- **当前开放项**：[FEAT-271 工业级曲面能力与 PS5 Benchmark](work-items/FEAT-271_INDUSTRIAL_SURFACE.md)。先扩展测量（Task 1.1A/1.1B 已随 `0.135.0` 部分交付），再按探针结果开放 Loft Normal/G2、VSS、非平面 Fill 和独立 Quilt Offset；规划内容不计入当前公开能力。

- **多站放样与花纹把手护栏（`BUG-415`、`FEAT-277`、`FEAT-278`、`FEAT-279`、`BUG-416`）**：`surface_loft` `{kind:'curve',id}` 核验真实 `PRO_CURVE` 曲线类型，唯一单曲线 `PRO_FEATURE` ID 自动解引用并披露 `resolved_from_feature_id`（非曲线/多曲线特征提前 `SURFACE_LOFT_INPUT_REJECTED` 并给 `candidate_curve_ids`），`sections` 32 上限（含收敛点）公开进 schema 与 `creo_capabilities`；提交前 `craft_precheck` 提供面积骤降 >20%/增长 >25%、中心线弯半径/截面半径 <1、主导瓣谐波相位步进 >0.30 混叠等非阻断告警，并对相邻非点截面重合硬拒绝（`SURFACE_LOFT_PRECHECK_REJECTED`）。`curve_from_points(include_continuity=True)` 输出 180/360/720/1440 多分辨率切向跳变收敛比、`g0_degenerated`（比值法非固定角度阈值）、`min_curvature_radius_mm` 与 `g2_consistent` 采样证据。`creo_inspect_model(detail='full', section='features', include_geometry_ids=True)` 直出 `geometry_ids` 与 `curve_geometry_ids`；`quilt_merge` compact 回执含 `closed`/`quilt_closed_native`/`open_boundary_edges`。`creo_capabilities` 新增 `fail_closed_capabilities` 显式目录与 `conic`/`style`/`trajpar` 关键词消歧（草绘 Conic 截面、原生 Style 曲面、VSS `trajpar` 保持 Fail-Closed 并提供免 Callback 替代路线）；`preview.h` 临时隐藏并恢复无曲面纯曲线导入特征（`curve_from_points` 辅助曲线不再污染预览 JPEG，回执 `hidden_curve_import_feature_count`）。配套第 16 个独立配方文件 `fluted_l_handle`（第 17 个 topic）与 `creo-modeling` Skill Fail-Closed 声明模板。

## 6. 钣金

- **FEAT-231 分支**：C1 新建矩形首壁，可选一次 90° 整边折边或贯穿直线折弯。后者自动分两次提交，先保存重载折线。展开长需独立核对，高级释放与多段折弯离线拒绝。详见 [Profile 第 3 节](interop/MECHDOG_EXCHANGE_PROFILE.md) 与 `tools/test_feat231_sheetmetal_live.py`。

- **核心能力与代表工具**：`creo_new_sheetmetal`（`native_planar` 模板）、`creo_sheetmetal_planar_wall`、`creo_sheetmetal_flange`（含 `bend_outside` 等止口/折弯选项；`0.121.0` `FEAT-258` 起 `creo_capabilities` 直接展开 `FlangeMiterCuts`/`FlangeRelief`/`FlangeCornerRelief` 嵌套 `nested_fields`）、`creo_sheetmetal_bend`、`creo_sheetmetal_rip`、`creo_sheetmetal_flat_pattern` 与 `creo_execute_plan` 内嵌钣金首壁/折边；原生 `hem` 不可用时可通过 `creo_get_recipe("sheetmetal_closed_hem")` 使用 180° 闭合卷边实体等效配方（基板 + 4 条独立卷边体 + 45° 梯形棱柱 `intersect` 斜接裁切 + `union` 并集）。
- **已知边界**：冲压成形类（百叶窗/凸包/铰链）无 Toolkit 原生创建 API，已作为能力边界显式门控与说明。
- **黑盒回归（`s24`、`s55`）**：
  - `s24_sheetmetal_wall`、`s55_sheetmetal_planar_wall_and_flange`。
- **当前开放项**：当前无开放待办（`FEAT-119` 已于 `0.111.0` 交付）。

## 7. 装配与干涉

**MD07 第四阶段 · 分段放样装配（FEAT-307，0.162.0）**　[只读 Python 规划器](../src/creo_mechdog/stl_assembly.py) `plan_segment_assembly(regions)` 接受按连续区间分组的零件记录列表，总计最多 32 件。每条记录提供 `model_id`、`revision`、`part_sha256`、`base_z_mm` 与对应的原始 `sections`。有后继零件时，用末截面偏置尺寸的归属特征号匹配同版 `datum_planes[].feature_id`，核对唯一平面的法向与高度，再将其几何号 `id` 传入 `end_plane_id`，防止误选等高基准面。调用方需先验证零件和截面对应关系，采用同一坐标系、局部 XY 直线轮廓及从零向 +Z 递增的偏置。

- 每区首件固定。相邻件须共享相同高度及同起点、同向的完整端环，使用上游 X/Y 零位和末截面 Z 基准平面作三组对齐约束。独立区间要求轴向分离。用新模型名和 `assembly_args` 显式调用 `creo_execute_plan`，装配准入复查绑定的源件版本与摘要。
- 源件编辑后，须显式执行 `creo_regenerate(reload_components=true)` 刷新装配快照。核对重载后的组件版本、变换及约束，再用 `joint_pairs` 调用 `creo_check_interference` 检查间距和精确干涉。仅匹配输入端环不能证明实际接缝连续，仍须复核真实端面。未保证切向、曲率连续或自动合并实体。

- **核心能力与代表工具**：`creo_new_assembly`、`creo_assemble_component`（`default` 禁止非零平移准入，`packaged` 零约束位姿与旋转矩阵正交化 `orthonormalize`，`reuse_snapshot=true` 多实例同源零件冻结快照缓存复用与去重 `reload_components` 零漂移校验）、`creo_remove_component`、`creo_replace_component`、`creo_list_components`、`creo_recolor_assembly`、`creo_check_interference`（直接返回组件业务身份）、`creo_set_model_archived`。
- **已知边界**：组件列表大数据自动走分页；跨会话复用以 `(source_model_id, revision)` 强绑定，修改源零件后通过 `reload_components` 去重重载同步。
- **黑盒回归（`s22`、`s23`、`s52`、`s53`）**：
  - `s22_assembly_interference_identity_and_paging_cursor`、`s23_assembly_default_placement_rejects_pose`、`s52_assembly_packaged_orthonormalize_and_bounds_audit`、`s53_assembly_remove_component_and_model_archive_restore`。
- **当前开放项**：当前无开放待办（`FEAT-124` 已于 `0.111.0` 交付）。

## 8. 工程图、检测与视觉预览

**MD07 第一阶段 · 大网格只读诊断（FEAT-295，0.153.0）**　用 `creo_inspect_stl(file_path="D:/samples/part.stl", diagnose_mesh=true)` 获取 `mesh_diagnostics`。可传 `expected_sha256` 绑定原件。单次顺序读取，不启动 Creo，不焊接、补洞或修改模型。默认关闭。单独使用，不能同时分页、指定长度单位或开启特征识别。原有 5 万面识别上限不变。

- 按精确顶点和共边统计连通域。零面积面单列并排除。单次出现的边为边界边，恰有两个同向面共边计为绕向冲突，超过两面共边计为非流形边。边界图中所有顶点度数为 2 的连通分量计为环。环不代表平面孔口，零开放边也不能证明实体有效。
- 面积和三个绝对投影面积累加值使用原坐标单位的平方。投影依次为 YZ、XZ、XY，重叠区域会重复累计。结果不包含自交、重复面或设计特征判定。
- 文件仍限 128 MiB。诊断最多 100 万面、75 万个有效顶点、160 万条唯一边，任一超限即报错。索引占用随网格增大。边界边超过 5 万时保留精确计数，`boundary_graph.status=skipped_limit`，不报告环数。见[诊断实现](../src/creo_mechdog/stl_diagnostics.py)和[合成测试](../tests/unit/test_stl_diagnostics.py)。

**MD06 第四批 · 混合孔型规划（FEAT-293，0.152.0）**　将确认单位、开启几何识别的完整可信 `creo_inspect_stl` 回执传给 Python 函数 [build_mixed_hole_plan](../src/creo_mechdog/stl_mixed_holes.py)`(inspection, expected_sha256=digest)`。摘要用于核对源文件，不能鉴别回执真伪。返回双向毫米变换 `registration`、相对识别轴的入口端 `entry_side`、各孔的面索引 `hole_sources` 和 `execute_args`。将后者交给 `creo_execute_plan` 先预检，确认后另设新模型名并显式关闭 `dry_run`。每个孔独立生成，默认要求实体与保存重载验证。未新增 MCP 工具。

适用范围为单圆盘上的通孔、平底盲孔、带贯穿底孔的平底沉孔和锥形沉头孔，至少两种孔型，入口须能统一到同一端。识别器沿跨高度的网格边归组，允许底孔两端有不同的圆周分段数。按轴线及高度配对，结合孔心与半径区分同高的盲孔底面和环形台阶。含外壁最多 16 段壁面、最多 16 个平面，每孔至多两段壁面。双面入口、缺失或多余的底面、相切或相交的孔口均拒绝规划。见[合成网格测试](../tests/unit/test_stl_mixed_holes.py)。

**MD06 首批 · STL 圆形特征候选（FEAT-290，0.150.0）**　对具有平行端面的单壳体，在本地调用 `creo_inspect_stl(file_path="D:/samples/part.stl", recognize_geometry=true, length_unit="mm")`。只对完整网格启用，`offset=limit=0`，最多 50,000 面。可传 `expected_sha256` 绑定文件。原始摘要与分页单位不变，只有确认 `mm/cm/m/in` 后，`recognition` 中长度才换算为毫米，省略单位则按原坐标分析。

- 按面积估计主轴，保留原坐标系。输出与主轴垂直的平面、两端完整圆环支持的内外圆柱或截锥壁。圆环至少 12 个顶点，相邻角间隔不超过 45°。残差是顶点拟合误差，不等于曲面最大偏差。面索引从 0 开始。
- 仅单段内圆柱跨越两端才列为直通孔。平底盲孔须有对应的封底面。沉孔和沉头按段保留，不推断切除顺序。完整等径直通孔等角分布才报告阵列候选，不补孔、不调整孔心。每类最多 16 项，超出标明 `truncated`。
- 精确共边，无自动焊接或补洞。开放边、非流形边、绕向冲突或多壳体不输出孔候选。未识别的面计入 `unclassified_faces`。适用于规则两环壁面，未覆盖自由曲面、复杂过渡、多排轴向采样及语义配准。候选不能代替实体或设计验收。无 Creo 写入，工具数量不变。[实现](../src/creo_mechdog/stl_recognition.py) · [用例](../tests/unit/test_stl_recognition.py)

**FEAT-286（MD02 会话发现、接管与原始 STL 检查，随 0.146.0 交付）**

当前版本以 `tools/list` 为准，compact 新列出会话清单、当前模型接管和 STL 检查，共 24 个工具。full 新增 STL 检查，共 131 个工具。以下入口均不依赖放样回调。会话操作需要 Toolkit 连接，读取本地 STL 无需连接。

1. 在 Creo 打开过模型时，调用 `creo_list_session_models()`，按 `next_cursor` 翻完同一快照，检查 `complete`、`truncated` 和 `is_current`。切换窗口后不带游标重新列举。不要用擦除工具查找模型。名称与 `session_model_id` 不能用于接管或充当 `model_id`。
2. 如有已确认的 `model_id`，用 `creo_inspect_model` 读取托管快照。`managed_revision` 只表示已核验文件关联的就绪修订，未知时为 null。未保存的窗口编辑不在快照中。`adopted_copy_model_id` 指向另一份副本。
3. 未托管时，先在 Creo 激活目标，调用 `creo_adopt_current_model(mode="inspect")` 再核对来源。仅支持健康、无外部依赖的毫米制独立零件或钣金。已保存来源可在核对证据后 apply。仅当返回 `snapshot_required` 才用 prepare 冻结未保存来源，轮询 `creo_get_job` 并核对 `result.adoption`。apply 需要核实的 `model_id` 和 `evidence_token`，两阶段各用新幂等键。接受任务后只轮询，成功后再检查副本。其他拒绝或未知状态不得自动重试。
4. 需要网格时，调用 `creo_inspect_stl(file_path="D:/samples/part.stl", limit=16)`。原始坐标无单位，使用前另行确认比例。默认只返回包围盒、三角形总数、字节数及 SHA-256。取顶点时每页 1–64 个三角形，下一页传入 `offset=next_offset`、相同 limit，并将 `expected_sha256` 设为首份回执的 `sha256`。每次重读并比对文件，变化后从头复核。仅支持本地绝对路径、二进制或单实体块 ASCII、最多 128 MiB 和 200 万个三角形。

Creo 打开的分面模型、导入特征和普通零件均按当前会话对象接受检查。接管不会把分面转换成可编辑特征，也无法根据窗口推断原始 STL 路径。网格读取不执行导入、实体判定或特征重建。打开磁盘上的原生零件或装配仍使用 full 中的 `creo_open_file`。

实测 Creo 10 导入同一四面体，默认英寸时返回 `non_millimeter_units`，不得按名称猜测或自动换算。在已知毫米尺度的独立对照件上，未保存分面零件经 prepare 和 apply 后重载为修订 1。此例 `has_solid=false`，实体包围盒和体积为空，`native_outline_mm` 的 30 × 20 × 10 mm 再生外廓可与网格范围对照。仅凭外廓无法证明形状相同。

- **FEAT-274（MD02 第二批，离线 Python 函数）**　离线调用 [check_flange_holes](../src/creo_mechdog/flange_evidence.py)，传入 `final_reload` 完整作业、同一修订的全部面和边分页、专用 +Z 探针批次及采集方的文件核验记录。按独立设计限定孔心半径范围，核对上下孔口、侧壁、五线净空和四周材料，输出每孔偏差及关联面边 ID。缺页、跨修订、证据冲突或不支持的拓扑返回 `UNKNOWN`。仅覆盖毫米制单实体平板上两半圆柱壁组成的直通孔及轴对齐方孔反例。通过只表示所验几何与采样相符，不能排除测线间的局部缺陷。无新增 MCP 工具。[合成回执示例](../tests/unit/test_flange_evidence.py)

- **FEAT-276（MD02 第三批，离线 Python 函数）**　[plan_flange_probes 和 check_flange_holes](../src/creo_mechdog/flange_evidence.py) 共用独立孔位清单与完整重载面边证据。指定 `extra_witness_offsets_mm` 启用缺孔和多孔材料复核。先按实测的未匹配孔心补点，计划为 `READY` 时再按原修订调用一次 `creo_probe_points`，最后核对完整回执。缺孔要求该孔位所有测线证实整段板厚。即使总数相同，也分别报告缺孔与多孔。

  `expected_steps` 按从 0 开始的设计孔序列出同轴平底沉孔或阶梯孔的入口直径和自顶面向下的累计深度，也可指定一个锥形沉头的入口直径和夹角。每级需双侧材料测线，锥面另需两个不同半径。仅覆盖毫米制单实体平板、顶侧扩孔、分半孔壁和轴向贯通底孔。单批最多 64 线，超限、歧义或回执冲突返回 `UNKNOWN`。不自动拆批，不写模型，无新增 MCP 工具。[合成回执与边界用例](../tests/unit/test_hole_profiles.py)

- **FEAT-289（MD02 第四批，离线 Python 函数）**　离线调用 [check_native_hole_edit](../src/creo_mechdog/hole_edit_check.py)。按原生尺寸 ID 提供独立目标值，传入同一零件相邻修订的完整 `final_reload` 作业、单页全量特征与尺寸、按各自设计得到的 `check_flange_holes` 原始结果。调用方先核实两份 PRT 文件和写入前的修订。仅接受一次带原值、符号和所有者保护的 `set_dimensions`。核对主孔、轴阵列、成员继承尺寸、基体尺寸及重载后孔形，孔径与沉头角还须逐孔跟随目标。位置、深度和角间距依赖独立几何设计验证。

  限毫米制单实体上的一个原生 Hole 或一组轴阵列。回读不符、意外改值或几何未变为 `FAIL`，证据不全、冲突或超出范围为 `UNKNOWN`。`PASS` 只证明本次修改与观测相符，不保证任意改参都可再生。无新增 MCP 工具。[合成回执与改参用例](../tests/unit/test_hole_edit_check.py)

- **FEAT-272（MD02，离线 Python 函数）**　`creo_mechdog.hole_pattern_check.compare_hole_pattern` 将已核实的完整孔口清单与同一坐标系内、同一直径的圆孔设计逐孔比对。输入圆孔直径或方孔边长及 XY 孔心（mm），分别检查孔型、直径、中心距离与方位角（度）。搜索半径只用于匹配。报告保留每孔偏差和未匹配孔口，整组平移不抵消超差。缺孔、多孔或超差为 `FAIL`，观测无效或候选不唯一为 `UNKNOWN`。调用方负责证据完整性，缺页时不能传空清单。`PASS` 仅表示孔口对照通过，不证明贯通。无新增 MCP 工具。

- BUG-396：STL 发布前按同一模型的内核体积复核最终文件有符号体积。相对误差限按弦高 × 表面积 / 体积取 0.5%～2%，缺基准或超限拒绝发布。体积通过不保证孔洞拓扑正确。偏差仅覆盖补片前表面采样，未测量时 `deviation_measured=false`。

- **FEAT-264（离线 Python 核验）**　将单零件 `creo_probe_points` 的原始回执传给 `creo_mechdog.blind_hole_check.check_blind_hole_z`。例如底面 Z=0、顶面 Z=15、向下深 6 mm 的平底盲孔，沿 +Z 的预期材料为 [0,9]。若测得 [0,4] 和 [10,15]，返回 `FAIL / BLIND_CLOSED` 并报告 5 mm 封层。测量失败、版本不符或交点无法配对返回 `UNKNOWN`。调用者应从预期模型与设计要求提供版本和尺寸，不能从待验回执反推。仅检查指定直线，不验证整孔或改变 MCP 工具和作业状态。

  ```python
  from creo_mechdog.blind_hole_check import check_blind_hole_z

  check = check_blind_hole_z(
      probe,
      model_id=expected_id,
      revision=expected_revision,
      xy_mm=(-12, -25),
      base_z_mm=0,
      top_z_mm=15,
      depth_mm=6,
      tolerance_mm=0.01,
  )
  ```

- **核心能力与代表工具**：`creo_inspect_model`（含紧凑单块包络与圆柱 `radius_mm`、`recommended_envelope_key`、全负坐标六向极值）、`creo_get_mass_properties`（含 `set_material` 快速材质与惯量张量、what-if 密度计算）、`creo_probe_points`（内外点与射线材料区间）、`creo_export_model`（STEP/IGES/STL/JPEG/PDF 预览：`fit=tight`、正交视角与自定义 3×3 视图矩阵、隐匿基准显示并恢复；0.106.0 起栅格化期间额外 `ProModelitemHide` 可见基准轴并在出图后恢复）、工程图创建视图/投影/剖视图（`section`）/局部放大图（`detail`）/装配自动 BOM 表（`drawing_table.bom_model`）/注解/几何公差/粗糙度（`s56`）。
- **已知边界**：局部放大图自动继承父视图显示样式；复杂自定义 BOM 模板与多级展开明细按需通过自定义表行构建。
- **黑盒回归（`s12`、`s14`、`s37`、`s43`、`s44`、`s54`、`s56`）**：
  - `s12_cylinder_envelope_and_mass_properties`、`s14_export_preview_tight_fit`、`s37_negative_coord_bbox_and_datum_plane_fallback`、`s43_set_material_fast_path_and_inertia_tensor`、`s44_probe_points_and_ray_intervals`、`s54_preview_ortho_views_datum_hide_and_view_matrix`、`s56_drawing_new_view_and_annotations`。
- **FEAT-265（离线 Python 核验）**　`creo_mechdog.axial_check` 复用同一份单零件 +Z 原始回执。模型和修订取自已确认的作业，预期坐标和尺寸由设计给出。长度单位为 mm。
  - `check_through_hole_z` 检查指定孔心与 ±X、±Y 四个孔内偏置点。沿 Z 轴与要求净空区间有正长度交集的材料记入每条线的 `blocked_z_mm`。任一有效测线受阻即 FAIL，其他测线的缺测信息保留。其余情况下缺测、重复或无活动实体依据返回 UNKNOWN。五线 PASS 仅说明路径畅通，方孔或偏移孔也可能通过。另验孔壁、孔径、孔位和阵列数量。
  - `check_boss_height_z` 在避开孔洞的两处实心位置检查共同底面、板顶及凸台外露高度。两条测线须各有一段连续材料。例如板面 Z=15，凸台顶面 Z=30，实际外露 15，要求 20 时报告 `BOSS_HEIGHT_MISMATCH`。

  ```python
  from creo_mechdog.axial_check import check_boss_height_z, check_through_hole_z

  part = dict(model_id=expected_id, revision=expected_revision, base_z_mm=0)
  center = check_through_hole_z(probe, xy_mm=(0, 0), offset_mm=6, top_z_mm=35, **part)
  boss = check_boss_height_z(
      probe,
      plate_xy_mm=(38, 0),
      boss_xy_mm=(16, 3),
      top_z_mm=15,
      height_mm=20,
      tolerance_mm=0.01,
      **part,
  )
  ```

- **当前开放项**：当前无开放待办（`FEAT-265`、`FEAT-272` 已于 `0.135.1` 交付归档，`FEAT-264` 已于 `0.130.1` 交付归档）。

## 9. MCP 协议、IR 与工程治理

- **BUG-417（FEAT-201 后续，随 0.146.0 交付）**　`creo_callback_status(enable_autostart=true)` 与工具模式选择均支持带或不带 BOM 的 UTF-8 配置。完整和紧凑回执均保留 `autostart_configuration.configuration_stage`。仅保存偏好时为 `preference_saved`，发布注册文件后为 `registry_published`。仅改变自动启动偏好或所选会话不会触发原生重编译。旧版构建首次切换可能更新加载器，需复核注册路径。请核对 Creo 实际使用的 `config.pro` 中的 `protkdat` 项。工具不会改写 Creo 启动文件或启动 DLL。重启后用独立探针确认 `readiness=ready`。Toolkit 已连接不能证明回调就绪。
- **核心能力与代表工具**：`compact`（24 工具轻量暴露）与 `full` 双配置、131 个公开工具、`creo_capabilities`（`keyword=` 按需搜索、`cursor` 兼容 `offset:limit` 与不透明游标）、`creo_get_recipe` 16 篇工程配方 + `.agents/skills/creo-modeling/` 多视角视觉自检闭环、Python 端静态预检、`creo_execute_ir`、统一声明式 `ResultProjector`、`list_jobs`/`list_models` 增量索引缓存（`FEAT-113`）、异常自动落盘飞行记录器（200 条环形缓冲）、C++ `generic_dispatch.cpp` 静态 op 分派表与四道发版硬门禁。
- **FEAT-239 复杂草图选区（随 0.105.0 交付）** 支持按锚点选择连通线弧草图的区域。旧区域序号须由 SW 实机重导出补足几何信息。联调脚本可只读核验重载件的对称拉伸深度。[适用范围与限制](interop/MECHDOG_EXCHANGE_PROFILE.md)。
- **FEAT-238 真实件复测硬化（随 0.105.0 交付）**：增加可唯一匹配的独立圆选区、末端整排直线阵列镜像，以及矩形底面原点的几何核验。无几何依据的区域序号仍拒收。详见[互转边界](interop/MECHDOG_EXCHANGE_PROFILE.md)。
- **FEAT-231 + FEAT-232 + FEAT-233（随 `0.107.0` 交付，`0.109.0` 扩展收口）**：Profile 1.1.0 扩至 36 项词表（兼容 1.0.0 的 32 项），叠加钣金 3 项（`sheet_metal`/`sketched_bend`/`edge_flange`）、32 词表内补位 3 项（`sketch_3d`/`surface_loft`/基准面 `trim_surface`）与自由曲面扩词 4 项（`surface_revolve`/`surface_sweep`/`surface_offset`/`surface_fill`，另扩充直线草图 `trim_surface`，见[曲面评审](interop/FEAT-233_SURFACE_REVIEW.md)），`0.107.0` C1 自动编译达 30/36，`0.109.0` 进一步扩至 **32/36** 并补齐 `surface_revolve`/`sheet_metal`/`surface_fill` 反向导出。
- **0.125.0**：CrossCAD-IR M3（`CR-09`、`CR-08`）支持 CATIA 来源方向解析和点轴通孔，新增 L3 证据生成器。Creo 10 实机 7 个夹具均通过保存重载和六项几何比较。服务声明保持 L2。见[实测记录](validation/RELEASE-0.125.0.md)。
- **CrossCAD 双向互转（随 0.104.0 交付，`0.129.0` 升至 Profile `1.3.0`）**：首选 `schema_version="crosscad-ir/1.3"`（Profile `1.3.0` **39** 词表，向后兼容 `"crosscad-ir/1.2"` / `"crosscad-ir/1.1"` / `"crosscad-ir/1.0"` / `"0.8.0-mechdog-draft"`）经 `creo_execute_ir(ir_file=..., verify_mode="final_reload")` 或离线 CLI `python -m creo_mechdog.crosscad compile` 编译；C1 离线确定性编译支持 **36/39** 节点（`0.126.0` 为 35/38，`0.125.1` 及以前正式版为 34/38；`FEAT-261` 新增受限 `mirror_body`，另有级联 `trim_surface`、`surface_cut`、`var_fillet`、`surface_extrude` 拔模及 `FEAT-260` 多段开放线弧路径/截面 `surface_sweep`），非 C1 节点或不满足前置条件的图仍整件离线拒收（零 Creo 调用）；只读 plan op `export_ir_source`（原生 C++ 导出特征/截面/锚点/基准）+ `normalize_creo_ir_source` 支持 Creo→SW graph 归一化与 Mode B 外部基线对比；装配走 `compile_assembly_fixed`（`placement="fixed"`）后由 `compile_assembly_mates` / 桥接管线分 4 阶段施加配合；CI 接入 `test_crosscad_*.py`（纯 MIT、禁依赖 SW 代码）、`check_doc_links.py`、`check_doc_drift.py`、`check_worktree_clean.py`（R9），跨仓全量双校验与 R12 一键复查固化在独立桥接 `crosscad_bridge/tests/verify_full_drift.py`。手册与迁移对照见 [`crosscad_interop.md`](../.agents/skills/creo-modeling/references/crosscad_interop.md)。
- **已知边界**：单通道架构一次仅执行一个建模写作业（`busy` 立即拒绝不排队）；受控长任务取消与通道恢复已于 `0.112.0` 通过 `creo_cancel_job(auto_recover=..., reason=...)` 交付（已有模型写活动仍坚持 Fail-Closed `unknown_outcome`）；crosscad 噪声底标定与真 SW 2026 跨端腿已在 P3 完成实机标定与验收并随 `0.104.0` 交付（`calibrated_sw2026_creo10`），其余边界为 C1 自动编译节点 **36/39**（`0.129.0` 起）（`hem`/超前置条件子集的 `mirror_body`（如单边 `side1`/`side2` `thicken` 或非独立源 `thicken` 的 `merge_solids=false` 镜像）/偏心 `loft`/D7 多轴旋转保持 fail-closed；独立对称 `thicken` 镜像（上游源曲面草图/曲面 op 重放）与自由曲面草图 `trim_surface` 子集已于 `0.128.0` 扩展（BUG-380/381））、`loft` 原生路线 B 依赖常驻回调就绪、内联无 `source` 子装配固定编译报 `MISSING_PART_SOURCE`；旧 `creo-ir/1.0` 执行路由已于 `0.112.0` 正式退场（离线拒收 `IR_SCHEMA_VERSION_REMOVED`）。
- **黑盒回归（`s01`–`s04`、`s25`–`s28`、`s30`、`s51`）**：
  - `s01_protocol_server_and_compact_surface`、`s02_capabilities_keyword_search_and_boundaries`、`s03_static_preflight_sketch_rejections`、`s04_ir_compiler_preflight_rejection`、`s25_validation_unknown_arg_and_suggestions`、`s26_capabilities_recipes_and_paging_budgets`、`s27_get_job_and_list_models_arg_guards`、`s28_sketch_thin_multi_open_and_arc_preflight`、`s30_creo_execute_ir_with_semantic_ref_live`、`s51_job_paging_poll_and_full_terminal_cursor`。
- **Phase 1 收口（0.109.0 交付）**：C1 自动编译扩展至 **32/36**（新增 `helix`→`curve_from_points`/`helical_sweep` 与 `curve_pattern`→`curve_array_extrude`）；`exporter.py` 落地 `FEAT-235` 草图设计意图导出（`sketch.constraints[]`/`sketch.dimensions[]` 与 `sketch_mode`）及 `surface_revolve`/`sheet_metal`/`surface_fill` 反向导出；`FEAT-234` 完成 24 件 MechDog 整机装配实机压测与热守护 `reconcile` 修复；`mirror_body`/`hem`/偏心 `loft`/D7 多轴旋转保持明确 fail-closed GAP。
- **Phase 4 收官（0.112.0 交付）**：`FEAT-021` 落地 `creo_cancel_job(auto_recover=..., reason=...)` 受控取消与通道恢复状态机（终止热守护 `creo_worker.exe`、探测 `toolkit.lock` 释放与安全回收未保存模型）；`FEAT-236` 正式退场 `creo_execute_ir` 的旧 `creo-ir/1.0` 路由（离线拒收 `IR_SCHEMA_VERSION_REMOVED`）并迁移黑盒 `s04`/`s30` 至 `crosscad-ir/1.0`；`FEAT-181` 经 Creo 10/13.4 SDK 核查正式结项。
- **0.119.0–0.122.0 进展**：`0.119.0` 交付 `creo-analysis/1` 阶段 3B/4B/4C、`dry_run=true`、`plan-assembly` 与 `channel.py` Windows 锁重试；`0.120.0` 交付多环/交叠 `region_anchors`、纯曲面 `quilts[]` 基准直出（`exporter_version="1.3.0"`）、异步回执 `inertia` 与临时副本 `ProPatternElemtreeCreate` 及挖掘机底盘 5/5 零件 + 79/79 实例验收；`0.120.1` 交付 `BUG-371`/`BUG-372`；`0.121.0` 交付 `FEAT-257` 阶段 4B 扩展与 `FEAT-258` 全量 **56/56** 黑盒回归（`run_id=e21456`，`320.578s`）；`0.122.0`（`FEAT-259`，重编 `creo_worker.exe`）交付 PS5 第一梯队自由曲面与片体编辑原生能力（`surface_extend`、`delete_body`、`delete_quilt`、`extrude(mode="surface")` 拔模与 `depth2_type="blind"/"to_surface"`、解除 `BUG-115` 同计划链路限制，固化 `surface_boundary_fill` Creo 10 探针边界［Route A `extract=-18`、Route B `create=-2`］）并升级 CrossCAD Profile `1.2.0`（`crosscad-ir/1.2`、38 词表、C1 **34/38**、级联 `trim_surface`、`surface_cut`、`var_fillet`），Creo 10 实机 `tools/live_tests/test_v0122_surface_tier1_live.py` 7/7 全通过（`41.15s`）。
- **0.127.0**：`DEV-144`、`BUG-379` 与 `FEAT-257` Creo 侧补证合入：升锁 `crosscad-ir@v1.2.0`（38 夹具对拍 **47/47** 零差异、L1 16/16、L2 14/14），拆除预览豁免严格执行冻结 `surface_cut`/`var_fillet` 契约，缺省 `box` 基准面统一为 `front`（`+Z`）；合入首凸台方向、重开选区、快照实例绑定与装配惯量导出（`native/ir_source_assembly.cpp`）。Creo 10 实机 **7/7** 目标全部 `PASS_CORE_STRICT`（BR-03 `N1~N4`、`surface_cut_var_fillet.json` 与首次真实 `catia -> creo` 两套 CATIA `v1.1.0` 原生交接包），全部 6/6 全非空指标、`verify_mode="final_reload"`。服务声明保持 `"L2"`。见[实测记录](validation/RELEASE-0.127.0.md)。
- **0.128.0**：针对 Creo 12.4 / MCP 0.127.0 运动眼镜 IR 直通与预览反馈交付 `BUG-380`–`BUG-386`（重编 `creo_worker.exe`，C1 节点仍 **35/38**，`trim_surface` 与 `mirror_body` 子集扩大）：`trim_surface` C1 `surface_bodies`/存活未消耗片解析与草图帘面直裁、NURBS `knots` 优先（BUG-380）；`mirror_body` `combine`/cut 别名账本追踪与独立对称 `thicken` 草图/曲面 op 重放（BUG-381）；`thicken` 单侧半厚/总壁厚口径与 `README_REBUILD.md` 警示（BUG-382）；skill 两类 GAP 区分、`crosscad-package/1` 原生 `.stages.json` 内联 `creo_execute_plan` 串行配方与 `package_route_hint`（BUG-383）；原生 `mirror` 无 `scope`、不支持 `kind='body'`、`plane.axis` 法向勘误（BUG-384）；`combine` cut 标签误告警消除与 compact ≤8 GAP 完整 `message`（BUG-385）；JPEG `fit='tight'` `fit_scope` 实体紧包络与草图/曲线隐藏恢复（BUG-386）。本机 Creo 10 实机 5/5 场景通过；上游 SW 导出器的 `README_REBUILD.md` 模板措辞与 `.ir.json` `surface_bodies`/`manifest` 导出字段属上游生成器职责，已移交上游仓库跟踪。见[发布记录](validation/RELEASE-0.128.0.md)。
- **当前开放项**：[BACKLOG#MCP 协议、IR 与工程治理](BACKLOG.md#mcp-协议ir-与工程治理)（当前仅 `FEAT-257` 部分交付项待独立机器 B / SW 消费端跨端复核；`DEV-144`/`BUG-379` 已于 `0.127.0` 交付归档，`FEAT-259` 已于 `0.122.0` 交付归档，`FEAT-258` 已于 `0.121.0` 交付归档，`BUG-371`/`BUG-372` 已于 `0.120.1` 交付归档，`BUG-369` 已于 `0.120.0` 闭环归档，`BUG-370` 已于 `0.118.0` 闭环归档，`FEAT-021` 与 `FEAT-236` 已于 `0.112.0` 交付）。
