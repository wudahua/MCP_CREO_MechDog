# FEAT-270：工业级曲面能力与 PS5 DualSense 参数化 Benchmark

类型：功能

优先级：P2

状态：待开发（阶段 1.1A 可启动；高风险原生路线先探针）

目标版本：未排期；按可独立验收的增量交付，不一次性绑定全部阶段

来源与关联：用户提供的 `ROADMAP_INDUSTRIAL_SURFACE.md`、`PS5_CONTROLLER_REF_SPECS.md`；`FEAT-099`、`FEAT-101`、`FEAT-259`；[能力地图](../CAPABILITY_MATRIX.md)；[PS5 Benchmark 参考](../../examples/ps5_dualsense/README.md)。

分类依据：测量增强和现有能力去重后的范围已明确，填“待开发”。Loft G2/Normal、原生 VSS、非平面 Fill、独立 Quilt Offset 仍有 SDK 或参照树证据缺口，探针成功前不得开放公开参数或宣称可用。

## 问题或目标

当前服务已经具备基础曲面链、空间曲线、数值曲率测量、放样相切、曲面延伸和实体高阶圆角，但复杂外观面仍缺少在线连续性与拔模反馈、部分三维线网、真正的可变截面扫描、独立偏置面组及稳定的长期拓扑引用。

本条目目标是逐步形成可编辑的 Creo 原生工业曲面能力，并以 PS5 DualSense 风格外壳作为综合 Benchmark。Benchmark 是自包含的参数化测试设计，不是实物测绘或外观尺寸认证；不能用单次手柄建模成功代替各算子的独立单元、解析几何和失败回滚验收。

## 当前基线与不重复开发约定

| 已有能力 | 当前边界 | 本条目安排 |
| --- | --- | --- |
| `creo_curve_from_points`、`composite_curve` | 可建立空间骨架；既有路线不等于逐点尺寸可编辑的原生草绘曲线 | 直接复用，不新建同义工具；只补求交、面上偏移和多段链接口 |
| `creo_inspect_surface_quality` | 已有接缝采样 G1、单面平滑度及离线 G2 快照 | 扩展在线 G2、全 Quilt 曲率和拔模，不新建第二套体检工具 |
| `creo_measure_surface_curvature` | 已有主曲率、方向、半径和 UV 有效区采样 | 复用 `ProSurfacePrincipalCrvtEval` 与单位/失败处理 |
| Loft `boundary_conditions` | `free`、`tangent` 和 `stretch∈(0,5]` 已存在；`curvature`、`normal` 当前 Fail-Closed | 保留 `stretch`，不新增重复的 `tangent_influence`；先探针再开放 |
| `surface_extend` | `same`、`tangent` 已于 `0.122.0` 交付 | 从本路线的新增任务中删除，仅作为后续建模步骤使用 |
| `creo_round` | 实体 Conic/G2 圆角已存在 | 不重复开发；只研究 `creo_surface_round` 的 Quilt 高阶选项 |
| `geometry_selector`、`semantic_ref`、近点选边、标签解析 | 已有通用几何选择与部分结果标签追踪 | 在现有引用层扩展专用开放边环和持久别名，不建立平行选择系统 |
| `surface_offset` | 结果是偏置壁，不是独立 Quilt | 独立 `quilt_offset` 保留为新能力探针 |
| `variable_section_sweep` 配方 | 是多截面 Loft 替代流程，不是原生 VSS/`trajpar` | 保留配方作为回退，另立原生 VSS 探针 |

## 全局工程约束

1. 新算子必须生成可再生的 Creo 原生特征；禁止用外部网格、死面或不可追溯的几何替代目标能力。既有内存空间曲线可用于骨架，但不得据此宣称支持逐点尺寸编辑。
2. 写操作沿用 `expected_revision`、单 Toolkit 通道、失败回滚和 `saved_file_reloaded_and_verified=true`；只读测量不得推进模型修订。
3. 接口统一使用 mm、deg；曲率单位为 1/mm，高斯曲率单位为 1/mm²。所有未知或求值失败保持 `null`/`incomplete`，不得伪造零值。
4. 优先核对目标 SDK 的官方 Element Tree、枚举和示例。使用 Seed/UDF 路线前必须取得真实成功参照、记录指纹并重绑引用；编译成功不等于几何成功。
5. 探针失败时保持 Fail-Closed，记录版本、阶段和原始错误；同一假设失败两次即换路线，不靠重复提交或猜测枚举凑成功。
6. 以本机自动化门禁和 Creo 10 实机为验收基线，不恢复强制 Creo 9/12.4 双版本门槛。其它版本只在有实际反馈时新开缺陷。
7. 每个原生增量独立提交、更新能力地图和参考语法，并按仓库发布流程发版。未交付能力只保留在本工作卡，不提前写成公开能力。

## 阶段 1：观测能力与 Loft 边界

### Task 1.1A：全 Quilt 曲率与加厚风险测量

**涉及文件**：`native/surface_curvature.cpp`、`native/surface_quality.cpp`、`src/creo_mechdog/generic_parts/queries_and_loft.py`、`src/creo_mechdog/server_parts/tools_inspection.py`、`tests/unit/test_surface_quality_inspect.py`；新增针对性 Creo 10 实机驱动。

- [ ] 在现有质量工具中支持一个 Quilt 的多面 UV 采样，输出各点主曲率、`gaussian_k_per_mm2 = k1*k2`、`mean_k_per_mm = (k1+k2)/2` 和有效样本计数。
- [ ] 聚合 `min_curvature_radius_mm`、瓶颈点 `bottleneck_point_mm`、所在 `surface_id` 和采样覆盖；输出 `requested_thickness_mm` 时的 `local_radius_margin_mm`。
- [ ] 字段命名使用 `local_radius_margin_mm` 和 `offset_risk`，禁止把局部半径包装成全局 `max_safe_inward_thicken_mm`。曲率变号只报告事实，不自动等同凹瘪。
- [ ] 平面、圆柱、球面、鞍面和故意急弯样件使用独立解析值核对；修剪 UV 外点、求值失败和单位未知分别保持 excluded、failed、unknown。

**完成标准**：解析曲率/半径在声明容差内通过，风险点可定位；只读作业 `revision` 不变，相关单测和 Creo 10 实机通过。

### Task 1.1B：拔模角数值检查

**涉及文件**：现有质量工具包装、原生面法向采样、能力登记、单测和 Creo 10 实机驱动。

- [ ] 输入单位化 `pull_direction`、`min_draft_angle_deg` 和可选面集；回执显式记录法向来源、角度约定及采样覆盖。
- [ ] 输出逐面最小/最大带符号拔模角、欠拔模样本、负角样本和最差点坐标。开 Quilt 法向不唯一时只报告带符号角度；没有可靠外法向时不得直接判定实体倒扣。
- [ ] `+Z` 与 `-Z`、斜平面、圆柱面、近平行于开模方向及缺法向样例分别覆盖；证据不足返回 `incomplete`。

**完成标准**：解析平面的角度和符号正确，欠拔模与负角列表可复核；不得用“有负角”替代完整 DFM 结论。

### Task 1.1C：在线接缝 G2

**涉及文件**：`native/surface_quality.cpp`、`native/edge_dihedral.h`、现有 `seam_g2` 离线计算与测试、`docs/reference/surface_and_quilt.md`。

- [ ] 沿公共接缝采集两侧位置、一阶/二阶导数和法向，复用离线 G2 的切平面、切向及参数方向对齐逻辑。
- [ ] 以有符号法曲率绝对差 `max_jump_per_mm` 为主指标；相对跳变只作补充，近平面区域不得除以近零曲率。
- [ ] G0/G1 已失败时保留失败，不得给出 G2 通过；端点、退化参数域、缺导数或双向覆盖不足返回 `incomplete`。
- [ ] 用相切平面—抛物柱面 `0.05/mm` 反例、等曲率正例及折痕样件验证，记录采样站数和覆盖范围。

**完成标准**：在线结果与同一解析曲面的离线结果一致，最差位置可定位；保存重载后的同一接缝结果可重复。

### Task 1.2：Loft Normal/G2 与控制配对探针

**涉及文件**：`native/surface_loft.cpp`、`src/creo_mechdog/surface_ops.py`、`src/creo_mechdog/capabilities_parts/families_surface.py`、相关回归和实机驱动。

- [ ] 先核对 `Probbl.h`、真实成功特征树和既有失败记录，分别验证 `normal`、`curvature`，不得仅修改准入枚举后交付。
- [ ] 只有独立几何测量证明目标连续性后才开放对应 Schema；失败则保留现有拒绝并记录探针边界。
- [ ] `control_points` 作为独立子任务验证截面配对、点数一致性、越界和歧义拒绝；不与 Normal/G2 捆成一次不可定位的大提交。
- [ ] 继续使用现有 `boundary_conditions[].stretch∈(0,5]`，不新增同义权重字段。

**完成标准**：对称半模的 Normal 边界镜像合并后，完整覆盖的中缝采样 `max_g1_angle_deg < 0.1°`；G2 只有在绝对曲率差达标时通过。所有新增分支保存重载并验证失败回滚。

## 阶段 2：三维线网与原生 VSS

### Task 2.1：求交、面上偏移与多段线网

- [ ] 复用现有空间点和复合曲线，不重复创建 `datum_curve_points` 同义入口。
- [ ] 新增 Quilt–Quilt、Quilt–基准面求交曲线，返回分支、方向和歧义；多分支不得静默合成一条。
- [ ] 新增面上曲线/边界按曲面距离偏移，明确测地距离或内核原生选项的实际语义，不以三维直线距离冒充。
- [ ] 放宽 `project_curve` 的多段源链和多面目标，并补 Loft 截面/导线所需的多段链方向与闭环预检。
- [ ] 对断链、分叉、重复边、非共点链和多解选择提供结构化拒绝。

**完成标准**：不借助平行 2D 草图建立闭合四边三维线框，经多段链引用铺出曲面；几何、分支数、保存重载和失败回滚通过。

### Task 2.2：原生可变截面扫描 VSS

- [ ] 核对官方树或取得最小成功 Seed，验证 `origin_trajectory`、1–N 条辅助轨迹和截面平面/方向。
- [ ] 支持截面关系式中的 `trajpar∈[0,1]`，回读关系式实际归属和尺寸，不将多截面 Loft 改名为 VSS。
- [ ] 至少覆盖无辅助轨迹拒绝、轨迹不相交、关系式错误、截面退化和再生失败回滚。
- [ ] 用三维脊线和 `sd3 = 25 + 10 * sin(trajpar * 180)` 生成渐变握把曲面，在 0、0.25、0.5、0.75、1 参数站核对截面尺寸。

**完成标准**：特征树保留真实 VSS 与关系式，各站几何符合独立预期，修改关系式后可再生且保存重载通过。探针失败则保留 Loft 配方回退并明确 GAP。

## 阶段 3：补面、独立偏置与 Quilt 高阶圆角

### Task 3.1：非平面 N 边 Fill

- [ ] 先取得三边、五边非平面闭合链的成功参照，验证原生 Fill 与边界混合的适用差异。
- [ ] 支持边界链方向、闭合容差及与邻面的 `tangent`/`curvature` 约束；约束未证明前保持拒绝。
- [ ] 三岔缺口分别验证 G0 位置、G1 法向和 G2 曲率，不能只凭正面积或特征创建成功判通过。

### Task 3.2：独立 `quilt_offset`

- [ ] 复用 `modeling_recipes.reference_route("standard_quilt_offset")` 的参照清单，走标准曲面 Offset 树或真实 UDF/Seed，不走柔性建模 Offset。
- [ ] 返回与源 Quilt 不同的新 `quilt_id`，源面保持不变，两者均可被后续 Trim 引用；不得返回偏置壁或实体体积充数。
- [ ] 球面 `R8 + 1.5 mm -> R9.5` 作为解析正例；另测源尺寸联动、过大偏置、自交和失败回滚。

### Task 3.3：`surface_round` 高阶选项

- [ ] 在现有 Quilt 常量圆角上分别探针 Chordal、Conic 和 G2，不重复开发已完成的 `surface_extend` 或实体圆角。
- [ ] 回读 Conic 参数和实际面数；Chordal 核对弦长，G2 使用 Task 1.1C 的接缝曲率检查。
- [ ] 非相邻面、退化边、过大尺寸和不支持的边链保持明确拒绝并回滚。

**阶段完成标准**：每类算子均有独立解析几何证据、保存重载和失败回滚；任一子项未通过不阻塞其它已独立交付子项，也不得越级宣称阶段全部完成。

## 阶段 4：持久拓扑引用与工程配方

### Task 4.1：跨作业 Quilt 别名

- [ ] 在现有 reconciliation/引用账本中支持可选 `as_quilt`，绑定模型身份、修订、来源特征和当前存活 `quilt_id`。
- [ ] `trim`、`merge`、镜像及删除后逐项更新、保留或作废别名；无法唯一追踪时拒绝，不按包围盒猜测。
- [ ] 跨作业和保存重载后验证别名；旧整数 ID 输入继续兼容，但不要求新 Benchmark 使用。

### Task 4.2：专用语义边链选择器

- [ ] 在现有 `geometry_selector`/引用解析层增加 `open_loop_nearest`、`shared_interface_edges`、`facing_direction_edges`、`bbox_slice_edges`。
- [ ] 每种选择器返回候选、实际几何 ID、方向和消歧依据；零匹配、多匹配、跨修订和容差不明确时 Fail-Closed。
- [ ] 连续执行不少于 20 个 `loft -> trim -> merge -> fill -> round` 操作，计划文件不硬编码整数 `edge_id`/`quilt_id`，运行回执可保留实际 ID 供审计。

### Task 4.3：配方与建模 Skill

- [ ] 更新现有 `.agents/skills/creo-modeling/` 和 `src/creo_mechdog/recipes/`，沉淀对称中面 Normal、优先四边大面、避免退化极点、加厚前检查局部半径及先保存重载再长链操作。
- [ ] PS5 计划放入 `examples/ps5_dualsense/`，不新建第二套系统级 Skill 或重复配方索引。

**阶段完成标准**：20+ 步长链全语义引用跑通，跨作业与保存重载无断链；文档示例与公开能力一致。

## 阶段 5：PS5 DualSense 综合 Benchmark

基准坐标与参数见[参考文档](../../examples/ps5_dualsense/README.md)。每一关先冻结计划和独立几何断言，再执行建模；不能用被测工具自己的输出反推唯一预期。

### Benchmark V1：单色流线白模母体

- [ ] 右半模建立中轴截面、三维握把骨架和主要曲面，镜像合并后 Solidify、`2.0 mm` Shell。
- [ ] 抽壳成功且无非预期自交；中缝完整采样 `max_g1_angle_deg < 0.1°`。
- [ ] `Rmin >= 2.5 mm` 为旗舰通过目标；`2.0 < Rmin < 2.5 mm` 不判旗舰通过并给警告，`Rmin <= 2.0 mm` 硬失败。局部半径仍不替代实际抽壳结果。
- [ ] 检查包络、拓扑闭合、壁厚和保存重载，不只检查正体积或预览图。

### Benchmark V2：双色壳、触摸板与渐消棱线

- [ ] 全程使用持久别名和语义选边，完成不少于 30 步的分面、偏置、加厚与独立壳体装配。
- [ ] 计划中零硬编码整数边/Quilt ID；保存重载后继续执行后续步骤，验证跨作业引用。
- [ ] 非预期干涉对为空；设计接触和间隙逐项用几何测量记录，不以“严丝合缝”作为验收数据。

### Benchmark V3：按键、火山口、分型与 DFM

- [ ] 建立双摇杆火山口、按键开孔、上下壳分型和 `+Z/-Z` 拔模报告，导出完整 `.asm` 与 STEP。
- [ ] 至少验证四组驱动尺寸往返修改并再生：`wall_thickness_mm 2.0→2.2→2.0`、`touchpad_tilt_deg 12→15→12`、`joystick_opening_diameter_mm 19→20→19`、握把中段长轴 `34→35→34 mm`。
- [ ] 每次修改核对目标几何和下游特征有效性；最终恢复名义值后保存重载。不要求任意尺寸、任意范围都必须再生成功。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与每个新增 Schema、校验、选择器的定向单测 | 无新增诊断，正反例和回滚分支通过 |
| 原生离线核心 | 解析曲面、方向对齐、容差和退化输入测试 | 数值与独立解析值一致，未知不伪造通过 |
| 本机 Creo 10 / 匹配 SDK | 每个原生增量的针对性实机驱动 | 特征有效、几何断言正确、保存重载通过；只读工具修订不变，写失败回滚 |
| 公开 MCP 黑盒 | 受影响场景及新增最小公开场景 | 契约、compact/full 必要字段和既有场景无回归 |
| PS5 V1–V3 | 对应目录中的冻结计划和独立断言 | 分关满足上述指标；未执行关卡保持“未验证” |

## 实现与证据

2026-12-29 仅完成任务重排与文档登记，源码基线为 `main` / `b5ff01f5`，本分支为 `codex/feat270-industrial-surface-plan`。本轮不修改 Python/C++ 建模代码，不运行 Creo，不将任何规划项写成已交付能力。

文档门禁：`check_doc_links.py` 检查 450 个链接无断链，`check_backlog_counts.py` 确认 4 个开放 FEAT 且分类一致，`check_doc_drift.py` 返回 `consistent=true`，变更文件无编辑器诊断。未运行全量单测、原生构建或实机建模，因为本轮没有代码变化。

下一步为 Task 1.1A。实际开发时应从最新 `main` 新建对应子任务分支，在本卡只追加当前结论、提交号和压缩后的证据摘要；完整日志放构建产物或对应发布记录，避免本卡按日膨胀。
