# FEAT-271：工业级曲面能力与 PS5 DualSense 参数化 Benchmark

类型：功能

优先级：P2

状态：部分交付（0.135.0–0.137.0 交付阶段 1–2；0.138.0 交付阶段 3–4：Task 3.1/3.2 Creo 10 实机 Fail-Closed 留痕、Task 3.3 公开 `surface_round` `chordal`/`conic`［G2 保持 Fail-Closed］、Task 4.1 跨作业持久 Quilt 别名 `as_quilt`、Task 4.2 四类专用语义边链选择器、Task 4.3 配方/Skill/PS5 骨架对齐；阶段 5 PS5 Benchmark 按冻结范围通过，Fail-Closed 缺口仍开放）

目标版本：0.138.0（部分交付；阶段 5 PS5 DualSense Benchmark V1–V3 实测见下文）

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

### Task 1.1A：在线接缝 G2

**涉及文件**：`native/surface_quality.cpp`、`native/edge_dihedral.h`、现有 `seam_g2` 离线计算与测试、`docs/reference/surface_and_quilt.md`。

- [x] 沿公共接缝采集两侧位置、一阶/二阶导数和法向，复用离线 G2 的切平面、切向及参数方向对齐逻辑。
- [x] 以法截线曲率绝对差 `abs_curvature_diff`（1/mm，回执键名 `max_abs_curvature_diff_per_mm`）为主指标；相对差使用显式 `relative_epsilon_per_mm` 分母保护，近平面区域不得除零。
- [x] 返回最大绝对差及最差采样点的三维坐标；G0/G1 已失败时保留失败，缺导数、退化参数域或双向覆盖不足返回 `incomplete`。
- [x] 用相切平面—抛物柱面 `0.05/mm` 反例、等曲率正例及折痕样件验证，记录采样站数和覆盖范围。（实机以平面—R20 相切圆柱接缝验证精确 `0.05/mm` 法曲率差；离线抛物柱面 0.05/mm 用例见 `examples/seam_g2/tangent_parabolic_strip.json` 与单测）

**完成标准**：在线结果与同一解析曲面的离线结果一致，最差位置可定位；保存重载后的同一接缝结果可重复。

> 验收环境说明（2026-12-29）：开发机未安装 Creo 10（仅安装 Creo 12.4.0.0，`release_numeric=44`），经用户确认本轮改用 Creo 12.4.0.0 完成实机验收；Creo 10 实机未验证，证据不冒充 Creo 10。

### Task 1.1B：有效 UV 域 K/H、局部曲率风险与 Draft

**涉及文件**：`native/surface_curvature.cpp`、`native/surface_quality.cpp`、`src/creo_mechdog/generic_parts/queries_and_loft.py`、`src/creo_mechdog/server_parts/tools_inspection.py`、`tests/unit/test_surface_quality_inspect.py`；新增针对性 Creo 10 实机驱动。

- [x] 仅统计 `ProSurfaceUvpntVerify` 确认位于裁剪面域内的样本，输出主曲率、`gaussian_k_per_mm2 = k1*k2`、`mean_h_per_mm = (k1+k2)/2`（规划名 `mean_k_per_mm`，实装键名 `mean_h_per_mm`）、符号分布占比、极值和变号位置；不作主观凹瘪断言。
- [x] 固定法向约定，输出有向局部最小凹曲率半径 `local_min_concave_radius_mm`、瓶颈坐标和 `local_thicken_risk_level`；该字段只表示局部加厚风险，不保证全局无自交。
- [x] 输入并单位化 `pull_direction`，回执明确正角=正常出模、负角=倒扣；输出逐面角度范围、欠拔模/负角样本和最差点坐标。开 Quilt 法向不唯一时保留约定，不伪装成实体外法向。
- [x] 平面、圆柱、球面、鞍面、斜平面及裁剪孔洞使用独立解析值核对；UV 外点、求值失败和单位未知分别保持 excluded、failed、unknown。（UV 外点在实机核对；求值失败、局部失败禁发 `pass` 与单位未知保持 unknown 由原生离线测试与单测覆盖）

**完成标准**：解析曲率、符号和拔模角在声明容差内通过，风险与最差位置可复核；只读作业 `revision` 不变，相关单测和 Creo 10 实机通过。

> 验收环境说明（2026-12-29）：同 Task 1.1A，实机替代为 Creo 12.4.0.0（`release_numeric=44`），Creo 10 实机未验证。

### Task 1.1C：合并面组中缝连续性（2026-12-30，独立分支已验证，未发版）

- [x] 在 `creo_inspect_surface_quality` 增加 `shared_edge` 和 `seam_plane` 两种只读测量，沿用既有 G2 法曲率张量判定。详见[参数、采样和适用范围](../reference/surface_and_quilt.md#合并面组中缝测量)。旧双开放边与离线快照口径保持不变。
- [x] Creo 10.0.0.0（release_numeric=42），基线 a6f1dcb2，worker SHA256 `f4aec627d80e1fdd7f8262bd61d0d7c541d9c53b819e7b6b54fb16c701104620`。小样 2 复制后接管，按 1600 mm² 确认融合面组。面组和单面定位均 33/33 站，最大夹角 0°、曲率差 0/mm，修订 1 未变（30cc7ea0ec9b4cce837c0b3e19caaed6）。
- [x] 镜像 B 样条、斜面折痕、平面接 R20 柱面分别用剖面和共享边双测。共享边作业依次为 1fe445db952146a7966bd395d49664bb、0760670d609b45d7883ce87972531e61、2ab417d708a84ba5b614bfb68208b412。依次得到 0° 与 0/mm、53.130102° 与 null、0° 与 0.05/mm。均保持修订 3。无交线及单侧为 incomplete，开放边冒充共享边明确拒绝。接管和全部 9 次建模写作业均确认保存重载，所有只读操作修订不变。
- [x] [复验驱动](../../tools/live_tests/test_feat271_task11c_merged_seam_live.py) 无参只做离线校验。实机参数 `--live --confirm-session-usable --report build/t11c-live10.json`，可用 `--source` 指定原小样 2 文件，只接管复制件。未验证闭合截线、多分支、跨多边链及完整 V1 外壳。

### Task 1.2：Loft Normal/G2 与控制配对探针

**涉及文件**：`native/surface_loft.cpp`、`src/creo_mechdog/surface_ops.py`、`src/creo_mechdog/capabilities_parts/families_surface.py`、相关回归和实机驱动。

- [ ] 先核对 `Probbl.h`、真实成功特征树和既有失败记录，分别验证 `normal`、`curvature`，不得仅修改准入枚举后交付。
- [ ] 只有独立几何测量证明目标连续性后才开放对应 Schema；失败则保留现有拒绝并记录探针边界。
- [x] 独立验证 `control_points` 的截面配对、点数一致性、越界和歧义拒绝（Creo 10 单直线截面探针）。
- [x] 取得非空控制点树、写入并重载，独立测量配对效果与扭转、自交后再开放。（通过 Creo 10 `resident_panel` 路线实现曲线基准点自动建点 + 控制点表绑定，以受限公开范围开放：仅 2 开放曲线截面、无导线、1–2 组、常驻回调就绪；面积对照验证形态变化，全局无自交不作额外宣称）
- [x] 继续使用现有 `boundary_conditions[].stretch∈(0,5]`，不新增同义权重字段。（已随 `0.136.0` 方案 A 保持既有 `stretch` 口径；`normal`/`curvature` G2 继续 Fail-Closed）

**完成标准**：对称半模的 Normal 边界镜像合并后，完整覆盖的中缝采样 `max_g1_angle_deg < 0.1°`；G2 只有在绝对曲率差达标时通过。所有新增分支保存重载并验证失败回滚。

## 阶段 2：三维线网与原生 VSS

### Task 2.1：求交、面上偏移与多段线网

- [ ] 复用现有空间点和复合曲线，不重复创建 `datum_curve_points` 同义入口。
- [ ] 新增 Quilt–Quilt、Quilt–基准面求交曲线，返回分支、方向和歧义；多分支不得静默合成一条。
- [ ] 新增面上曲线/边界按曲面距离偏移，明确测地距离或内核原生选项的实际语义，不以三维直线距离冒充。
- [ ] 放宽 `project_curve` 的多段源链和多面目标，并补 Loft 截面/导线所需的多段链方向与闭环预检。
- [ ] 对断链、分叉、重复边、非共点链和多解选择提供结构化拒绝。

**完成标准**：不借助平行 2D 草图建立闭合四边三维线框，经多段链引用铺出曲面；几何、分支数、保存重载和失败回滚通过。

#### Task 2.1 离线探针记录（基线 v0.136.0，未开放）

本地依据为 `references/creo13.4.0.0-sdk/includes/`，只有头文件。以下是 C TOOLKIT 声明及待证假设，不代表 Creo 10 可创建。四个草案 op 都在 `UNAVAILABLE_OPERATIONS`。只有内部驱动对新模型逐计划显式许可，原生再次核对请求。沿用 `creo_curve_from_points` 和 `composite_curve`，不新增 MCP 工具。仅重编 `creo_worker.exe`，不改常驻 DLL、协议 4 或 `resident_panel`。

| 草案 | SDK 核对 | 探针与拒绝边界 |
|---|---|---|
| `intersect_curve` | `ProDtmCrv.h` INTERSECT 表 1、2，`PRO_E_FEATURE_TYPE=PRO_FEAT_CURVE`，`PRO_E_CURVE_TYPE` 和 `PRO_E_CRV_IP_REF_TYPE` 同取 `PRO_CURVE_TYPE_INTSRF`。两组 `PRO_E_CRV_IP_COMP_REF1/2` 分别含 `PRO_E_CRV_IP_REF1/2` 和 `PRO_E_CRV_IP_REF_SEL1_TYPE`、`PRO_E_CRV_IP_REF_SEL2_TYPE`。 | `ProCrvIpSelType` 的 `PRO_CURVE_TYPE_WHOLE` 接单个 `PRO_QUILT` 或 `PRO_DATUM_PLANE`。基准面另测 `PRO_CURVE_TYPE_MULTIPLE_SEL` 加 `PRO_SURFACE`，不自动切换。分支按参数起终点记录方向，复合包装不计为简单分支。全列时多解无唯一 ID，要求单解时拒绝多解。最近弦中点仅在前两名距离差严格超过余量时选取。 |
| `surface_curve_offset` | `ProDtmCrv.h` OFFSET 表 2、3。沿面 `PRO_CURVE_TYPE_OFFSET_IN_QUILT` / `PRO_OFFSET_TANGENT` 明示不支持创建、访问、重定义。`ProOffsetFeatType` 有 `PRO_OFFSET_BOUNDARY`，未查到可据此创建边界偏移的完整树。 | 只探测显式 `kernel_normal_to_surface`，即 `PRO_CURVE_TYPE_OFFSET`、`PRO_E_CRV_OFFS_FEAT_TYPE=PRO_OFFSET_FROM_SURFACE`、`PRO_E_CRV_OFFS_SRF_REF`、`PRO_E_CRV_OFFS_CRV_REF`、`PRO_E_DATUM_CURVE_OFFSET_VAL` 和 `PRO_E_CRV_OFFS_DIR_FLIP`（`PRO_OFFSET_DIR_FLIP_OK/FLIP`）。表 2 要求 `PRO_E_CRV_OFFS_GRAPH_REF`（单位图传 NULL）与 `PRO_E_CRV_OFFS_ST_END`。省略图引用节点是否等价于 NULL 未证，分别测最小树和加 `PRO_OFFSET_ST_GRAPH`。以平面法向分量、面内漂移和两侧符号判别，不能证明测地距离。 |
| `project_curve_chain` | `ProDtmCrv.h` 的 `ProCurveType` 标记 `PRO_CURVE_TYPE_PROJECTED` 保留。`ProElemId.h` 列出 `PRO_E_PROJ_CRV_CURVE`、`PRO_E_PROJ_CRV_SURFS`、`PRO_E_PROJ_CRV_DIR`、`PRO_E_PROJ_CRV_PROJ_TYPE`、`PRO_E_PROJ_CRV_ONESRF_REF` 和 `PRO_E_COPYTRIM_CURVES` 等 ID，未给出可依赖的多链多面父子树及投影类型取值。 | 只校验来源、目标和方向，即使许可也拒绝创建。公开 `project_curve` 沿用单草绘扫掠辅助面与单 Quilt 求交。后续须另取参照树、重绑并复验多面分支。 |
| `wireframe_chain_loft` | `Probbl.h` 的 `PRO_E_BNBLN_CURVES` 下有 `PRO_E_BNBLN_1DIR` 和 `PRO_E_BNBLN_2DIR`，经 `PRO_E_BNBLN_DIR_CURVES`、`PRO_E_STD_CHAIN_HOLDER` 到 `PRO_E_STD_CURVE_COLLECTION_APPL`。`ProCrvcollection.h` 有 `PRO_CURVCOLL_ADD_ONE_INSTR`。 | 只测同向两开链的 1DIR。逐链检验后反向遍历第二条组成整圈，查跨链重复、分叉、非共点和弦交叉。方向预检不证明集合指令的内核方向，端点和弦检查不覆盖曲线内部。导线和公开 Loft 多段链继续拒绝。 |

离线运行 `python tools/test_wireframe_chain.py`、`python tools/live_tests/test_feat271_task21_wireframe_live.py`。有 MSVC 时可加 `--native-syntax-check --sdk-includes <includes目录>` 到前一命令。实机在已配置的独立检出运行 `python tools/live_tests/test_feat271_task21_wireframe_live.py --live --confirm-session-usable`，缺少本地配置可加 `--config-file <路径>`。检查 `jobs/feat271_task21_live_report.json` 和各作业原始回执。圆柱与平面应得两支，法向偏移应为 ±6 mm。四条非共面直线铺面须检查单张正面积 Quilt、边界采样偏差、保存重载与失败回滚。新模型失败只认原生清理回执和已验证无残留。另在本轮已保存的四边模型上带 `expected_revision` 追加 `composite_curve`，用 `require_solid` 触发断言失败，核对 `rollback_verified`、修订号和文件 SHA256。点到曲面距离仅作采样证据，放开前还须回读真实边界和链方向。多面投影拒绝通过不代表创建可用。

#### Task 2.1 Creo 10 实机最终证据与 Fail-Closed 边界（2026-12-30，分支 `codex/feat-271-task21-3d-wireframe`）

在 Creo Parametric 10.0.0.0（`release_numeric=42`、`worker_sha256=2889384e611f`，会话 `blocking_dialogs=none`）运行 `.venv\Scripts\python.exe tools\live_tests\test_feat271_task21_wireframe_live.py --live --confirm-session-usable --report build\t21-live10.json`（耗时 `1m31s`，退出码 `0`），**15/15 强制场景全绿**，公开计划入口 4/4 草案二次校验均拒绝提交（`zero_new_jobs_queued=true`）：

| 能力 / 场景组 | 关键 Job ID | Creo 10 实机结论与边界 |
| --- | --- | --- |
| `intersect_curve`（Quilt–Quilt，4/4 PASS） | `e4ff0b1d...` / `4a2c1655...` / `e00f762c...` / `95782220...` | `all_branches` 返回 2 支不合并且 `curve_id=null`（径向误差 `< 2e-15 mm`，保存重载通过）；`require_single` 报 `INTERSECT_BRANCH_AMBIGUOUS`；等距平局报 `INTERSECT_BRANCH_SELECTION_AMBIGUOUS`；非对称 `nearest_midpoint` 单选目标支并保存重载通过。 |
| `intersect_curve`（Quilt–基准面，PASS） | `38dd82ca...` | `PRO_CURVE_TYPE_MULTIPLE_SEL` + `PRO_SURFACE` 生成两条 `x=±30` 平行交线并保存重载通过；`PRO_DATUM_PLANE` 选型已证伪移除。 |
| `surface_curve_offset`（显式 `kernel_normal_to_surface`，4/4 PASS） | `e37031b9...` / `ea51c47e...`（`minimal`）；`bf7002a8...` / `5c0a369b...`（`with_st_end`） | 两组树变体正负 `±6.0 mm` 均通过（两侧间距 `12.0 mm`，源方向保留，保存重载通过）；测地沿面偏移（`OFFSET_IN_QUILT` / `PRO_OFFSET_BOUNDARY`）无 C TOOLKIT 创建树，保持 Fail-Closed。 |
| `wireframe_chain_loft` 与失败回滚（5/5 PASS） | `d8ed34d0...`（骨架）/ `25b070ac...`（四边探针）/ `e0848d82...` / `c6dcb948...` / `ebeae609...` | 非共面四边（拆段 AB）骨架保存重载通过；4 条边界链（成员 2、1、1、1）集合可再生，但 Creo 10 `element_tree` 直接完整创建与原始树重定义均返回 `-1`，稳定触发 `WIREFRAME_TREE_COMPLETION_UNVERIFIED` 且新模型擦除无残留（`erase_code=0`、`absence_verified=true`）；方向冲突（`CHAIN_DIRECTION_CONFLICT`）、导轨失配（`CHAIN_RAIL_*`）与已保存模型断言失败检查点回滚（`rollback_succeeded=true`、`inspection_source="rollback_verified"`，修订号 `1` 与 `part_sha256` 还原）均通过。 |
| `project_curve_chain`（硬拒绝 PASS） | `1162b7c2...` | 原生直接返回 `PROJECT_CURVE_CHAIN_ELEMENT_TREE_UNAVAILABLE`（`feature_created=false`、`native_tree_attempted=false`），无 C TOOLKIT 树，继续 Fail-Closed。 |

- **常驻回调现状与未测项**：本轮 `creo_callback_status` 返回 `readiness="unknown"`、`probe_readiness="not_loaded"`（`probe_reason="recorded_application_not_active"`、`reason="service_source_changed"`），按约定未自行重启或修改配置，因此未执行 `composite_curve` + `surface_loft(creation_route="resident_panel")` 铺闭合四边三维线框实测。
- **转正收口与公开黑盒实机证据（2026-12-30，不改动 `version.py` 与常驻回调 DLL，仅增量重编 `creo_worker.exe` `ba6e7f449648`）**：
  - 已将 `intersect_curve`（基准面固定锁定 `PRO_CURVE_TYPE_MULTIPLE_SEL + PRO_SURFACE`，移除 `datum_plane_selection_type` 探针开关）与受限 `surface_curve_offset`（显式限定 `offset_semantics="kernel_normal_to_surface"` 与固定最小树型，移除 `tree_variant` 探针开关）移出 `UNAVAILABLE_OPERATIONS` / `PROBE_ONLY_OPERATIONS`，并同步更新 `creo_capabilities`、`docs/CAPABILITY_MATRIX.md` 与 `docs/reference/surface_and_quilt.md`。
  - 公开 `creo_execute_plan` 黑盒实机驱动 `tools/live_tests/test_feat271_task21_public_e2e.py --live --confirm-session-usable --report build/t21-public-e2e.json`（Creo 10 / `release_numeric=42`）**7/7 PASS**：Quilt–Quilt 求交（`067c7c30...`，2 支不合并）、Quilt–基准面求交（`7eff4397...`，2 支 `surface` 路径）、法向偏移 `+6 mm` / `-6 mm`（`28db87c4...` / `d81225e5...`，Z=`16.0/4.0 mm`、间距 `12.0 mm`）全部 `saved_file_reloaded_and_verified=true`；已保存模型断言失败回滚（`effa8589...`）确认 `rollback_succeeded=true`、`inspection_source="rollback_verified"`、修订号 `1` 与 `part_sha256` 不变；`project_curve_chain`、`wireframe_chain_loft`、测地偏移（`offset_semantics="geodesic"`）与已移除开关 `datum_plane_selection_type` 均在公开入口 0 排队 Fail-Closed 拒绝。

### Task 2.2：原生可变截面扫描 VSS

- [ ] 核对官方树或取得最小成功 Seed，验证 `origin_trajectory`、1–N 条辅助轨迹和截面平面/方向。
- [ ] 支持截面关系式中的 `trajpar∈[0,1]`，回读关系式实际归属和尺寸，不将多截面 Loft 改名为 VSS。
- [ ] 至少覆盖无辅助轨迹拒绝、轨迹不相交、关系式错误、截面退化和再生失败回滚。
- [ ] 用三维脊线和 `sd3 = 25 + 10 * sin(trajpar * 180)` 生成渐变握把曲面，在 0、0.25、0.5、0.75、1 参数站核对截面尺寸。

**完成标准**：特征树保留真实 VSS 与关系式，各站几何符合独立预期，修改关系式后可再生且保存重载通过。探针失败则保留 Loft 配方回退并明确 GAP。

#### Task 2.2 离线核对与 Creo 10 探针（未开放）

本地 `references/creo13.4.0.0-sdk/includes/` C TOOLKIT 头文件核对如下（行号按 13.4）：未发现独立的 `PRO_FEAT_SWEEP`、`ProRelmodel` 或 `trajpar` 声明。现有 `native/mirror_draft_sweep.cpp::generic_sweep` 仅以 `PRO_E_FEATURE_FORM=PRO_SWEEP` 配合 `PRO_SWEEP_FEAT_TYPE_SURFACE (942)` / `PRO_SWEEP_FEAT_TYPE_SOLID (917)` 建恒截面。公开计划（`schema.OPERATIONS`）、`creo_sweep` 与能力地图继续拒绝 VSS 参数，[variable_section_sweep 配方](../../src/creo_mechdog/recipes/variable_section_sweep.md)仍保留多截面 `creo_surface_loft` 回退。

| 证据 | 判断与探针缺口 |
| --- | --- |
| `ProSweep.h:21–55,152–156,191–193,302–323` | `PRO_SWEEP_TYPE_MULTI_TRAJ (128)` 为树类型；`PRO_E_FRM_OPT_TRAJ[]/PRO_E_OPT_TRAJ` 通过 `PRO_SEC_SELECT (26)` 与 `PRO_E_STD_CURVE_COLLECTION_APPL` 引用链，但文档明确仅支持 1 条 origin 轨迹，须实机核实额外辅助轨迹是否保留及其顺序、方向。 |
| `ProSweep.h:195–245,430–470` | `PRO_E_FRAME_SETUP` 支持 `PRO_FRAME_NORM_ORIGIN`、`PRO_FRAME_PIVOT_DIR`（配 `PRO_FRAME_CONSTANT`）和 `PRO_FRAME_CONST_Z_DIR`（配 `PRO_FRAME_MIN`）；`PRO_FRAME_NORM_TRAJ_DIR` 与 `PRO_FRAME_X_TRAJ` 注释标为不支持，未文档化的 `PRO_E_VSWP_SEC_SETUP` / `PRO_E_FRM_TRAJS_APPENDIX` / `PRO_E_FRM_Z_CHOICE_BTN` / `PRO_E_FRM_X_CHOICE_BTN` 严禁猜值写死。 |
| `ProSweep.h:246–258,491–498` | `PRO_E_SWP_SEC_TYPE` 声明 `PRO_SWEEP_VARIABLE_SECTION = 0`，但注释明确 Toolkit 仅支持 `PRO_SWEEP_CONST_SECTION = (1<<23)`；纯 Element Tree 路线无官方建树保证。 |
| `ProRelSet.h:15–52,233–275,323–453` | `ProModelitemToRelset` / `ProRelsetToModelitem` / `ProRelsetRelationsGet/Set` / `ProRelsetRegenerate` 支持零件与特征等 `ProRelObjType`，但枚举未列独立截面类型（`Get` 须用 `ProArrayAlloc` + `ProWstringproarrayFree`）。不能假定零件级关系可替代截面级 `trajpar` 关系。 |
| `ProSection.h:200`、`ProSecdim.h:91,156,268` | `ProSectionDimensionIdsGet` 与 `ProSecdimValueGet/ReferencesGet/DiameterInquire` 用于核对截面尺寸、实体与直径属性；实机须证实截面关系的真实读写入口与 `sdN` 归属。 |

**离线范围**：私有契约与安全 AST `trajpar` 解析器位于 [vss_probe.py](../../src/creo_mechdog/vss_probe.py)（不注册进公开 `OPERATIONS`），覆盖 `VSS_NO_AUXILIARY_TRAJECTORY`、`VSS_TRAJECTORY_DUPLICATE`、`VSS_TRAJECTORY_NON_MONOTONIC`、`VSS_TRAJECTORIES_DISJOINT`、`VSS_RELATION_*`、`VSS_SECTION_DEGENERATE` 与 `VSS_NOT_VERIFIED_LIVE` 结构化拒绝；按 Creo 角度制在 `0 / 0.25 / 0.5 / 0.75 / 1` 五站及 101 点网格校验 `sd3 = 25 + 10 * sin(trajpar * 180)` 与改参版 `12`。离线复现：`python tools/live_tests/test_feat271_task22_vss_probe.py` 与 `python -m unittest tests/unit/test_feat271_task22_vss.py`。

**Creo 10 实机步骤与判据**：

1. 在 Creo 10 + 匹配 SDK 主机上实现私有 `build/feat271_vss_adapter.py`（遵守单通道、`expected_revision`、已接受仅轮询原作业、`busy`/`unknown` 立即返回，日志与导出树落盘至 `build/vss/<run_id>/`）；无适配器时[驱动](../../tools/live_tests/test_feat271_task22_vss_probe.py)返回退出码 2。
2. 运行 `python tools/live_tests/test_feat271_task22_vss_probe.py --live --confirm-session-usable` 执行纯树探针（逐项检查 6 项 `VSS_PROBE_BRANCHES`，同一假设失败 2 次即止）；若被内核拒绝，在 Creo 10 取最小成功 VSS 参照件导出 XML 比对并锁定 SHA-256，追加 `--seed <ref.prt>` 走最小 Seed 路线验证引用重绑与重建。
3. 判定标准：特征树保留 `PRO_SWEEP` + `PRO_SWEEP_VARIABLE_SECTION`、双轨迹 `["grip_spine", "grip_guide"]`、`PRO_FRAME_CONST_Z_DIR / PRO_FRAME_MIN`、截面关系归属 `grip_vss.section` 驱动 `sd3`；以曲面与五站截面平面求交独立测得直径误差 `<= 0.01 mm`（初始 `25 / 32.071068 / 35 / 32.071068 / 25`，振幅改 `12` 后 `25 / 33.485281 / 37 / 33.485281 / 25`）；注入 `sd3 = 25 - 30 * sin(trajpar * 180)` 触发再生失败并验证完整回滚；最终 `saved_file_reloaded_and_verified=true`。任一 GAP 未闭环则保持 Fail-Closed。

**Creo 10.0.0.0（`release_numeric=42`）实机探针结论（2026-12-30，基线 `b44ee10c`）**：

在新建双三维曲线基准件（job `4be42c5482a54a7ea89c5ddaa9476b2d`，模型 `7f7f75fbd28147c991cb0a1140d3a9c5`，`saved_file_reloaded_and_verified=true`，含 `grip_spine` `curve_id=41` 与 `grip_guide` `curve_id=43`）上，通过独立 C++ Toolkit 探针直连 Creo 10 实测纯 Element Tree 建树与 `ProRelSet.h` 关系式绑定，并用独立曲面切片五站直径 + 曲面面积复核：

- **已证实通过（4/6 分支）**：`variable_section_enum`、`multiple_selected_chains`、`origin_and_guide_order`、`frame_direction_reference` 全部实机通过（超出 `ProSweep.h` 保守文档说明）。Creo 10 接受 `PRO_E_SWP_SEC_TYPE = PRO_SWEEP_VARIABLE_SECTION (0)`、两条 `PRO_E_OPT_TRAJ`（`PRO_CURVE 41` + `43`）及 `PRO_FRAME_CONST_Z_DIR (67108864)` + `FRONT` + `PRO_FRAME_MIN (1)`；`ProFeatureWithoptionsCreate=0`、`ProFeatureWithoptionsRedefine=0`、`ProFeatureElemtreeExtract=0`，导出 XML 确认 `PRO_E_SWP_SEC_TYPE=0` 与双轨迹完整保留；生成的 4 面曲面基线面积 `9470.332754 mm²`，中段三站实测直径 `24.997 mm`。
- **实测阻塞 GAP（2/6 分支，`section_relation_binding` 与 `trajpar_station_mapping`）**：
  - `ProSection` 为不透明 `section_data*` 句柄且不在 `ProRelObjType` 中，C TOOLKIT 无公开 API 直接读写草绘截面内部关系集。
  - **对照 A（特征级 `ProRelset` 写入 `sd4 = 25 + 10 * sin(trajpar * 180)`、振幅改 `12` 及负直径 `25 - 30 * sin(trajpar * 180)`）**：`ProRelsetRelationsSet` / `ProRelsetRegenerate` / `ProSolidRegenerate` 均返回 `0`，但 `d4.rel_driven=false`、曲面面积恒为 `9470.332754 mm²`（零变化）、五站直径保持 `~25.0 mm`，负直径亦未触发再生失败。
  - **对照 B（特征级 `ProRelset` 写入实体尺寸 `d4 = 25 + 10 * sin(trajpar * 180)`）**：`d4.rel_driven` 变为 `true`，但 `trajpar` 在特征级仅按常量 `0` 求值（`d4=25.0`），曲面面积仍恒为 `9470.332754 mm²`，五站直径无渐变。
- **工程决定**：Task 2.2 严格保持 **Fail-Closed（不开放公开 VSS 工具与能力地图宣称）**，继续保留 `variable_section_sweep` 多截面 Loft 配方回退。后续如需突破 `section_relation_binding` GAP，仅剩两条待评估路线：（1）最小成功 Creo 10 Seed 预埋截面 `trajpar` 关系并由零件参数驱动（仅限固定公式模板）；（2）研究常驻回调 UI 宏进入草绘器关系对话框写入任意截面关系。

## 阶段 3：补面、独立偏置与 Quilt 高阶圆角

### Task 3.1：非平面 N 边 Fill

- [ ] 先取得三边、五边非平面闭合链的成功参照，验证原生 Fill 与边界混合的适用差异。
- [ ] 支持边界链方向、闭合容差及与邻面的 `tangent`/`curvature` 约束；约束未证明前保持拒绝。
- [ ] 三岔缺口分别验证 G0 位置、G1 法向和 G2 曲率，不能只凭正面积或特征创建成功判通过。
- 离线核对与框架准备（`codex/feat-271-task31-nonplanar-fill`，基线 `69b3594c`）：核对 Creo 10 与 13.4 SDK——`ProFlatSrf.h`（`PRO_FEAT_DATUM_SURF` + `PRO_FLAT` + `PRO_E_STD_SECTION`）仅支持平面二维草图 Fill，C TOOLKIT 无非平面 N 边 Fill（或 Style/ISDX N-Sided）Element Tree 头文件与枚举；`Probbl.h` 为双方向（`PRO_E_BNBLN_1DIR` / `PRO_E_BNBLN_2DIR`）边界混合，结构上仅适配四边（或三边退化收敛点，无法单特征覆盖五边），仅有 4 个方向端 `PRO_E_BNBLN_TNC_BNDRY` 槽位而非 N 周边槽位，`TAN_COND_*` 宏在头文件中无定义，`PRO_E_BBL_ADD_CLOSED` 为单方向截面循环闭合（DEV-074 已证不能填充周边）；`ProCrvcollection.h` 的 `ADD_ONE` 无逐条反向指令。离线扩展 `native/surface_boundary_topology.h`（`analyze_closed_chain`，N=3..200 重排/方向/闭合容差/自交/折返重叠/非平面判定）及 Python 镜像 `boundary_fill_probe.py`（含三岔缺口、五边基准与 `judge_g0_position`/`judge_g1_normal`/`judge_g2_curvature`）。Schema 放开 3..200 条 `curve` 引用及 `closure_tolerance_mm`/`direction_mode`/`boundary_conditions` 字段，但 `tangent`/`curvature`/`normal` 一律以 `CREO_E_CONTINUITY_UNAVAILABLE` Fail-Closed 拒绝；`UNAVAILABLE_OPERATIONS` 与 `native/surface_boundary_fill.cpp` 4 边守卫不变，公开工具未发布。
- **Creo 10.0.0.0（`release_numeric=42`）实机探针与 Fail-Closed 收口结论（2026-12-30，合入 `origin/main` `v0.137.0`/`2ec13a8b`，`worker_sha256=2f660f973034`，未改动原生代码与常驻回调 DLL）**：
  - 执行 `tools/live_tests/test_feat271_task31_nonplanar_fill_live.py --live --confirm-session-usable --report build/t31-live10.json`（耗时 `1m53s`，退出码 `0`，`passed=true`，`mandatory_failures=[]`）。
  - **公开入口 Fail-Closed 门禁**：未打补丁的 `generic_bridge.submit` 对 N=3/4/5 全部在排队前拒绝（`UNAVAILABLE_OPERATIONS`）；`tangent`/`curvature`/`normal` 经 `generic_bridge.submit` 与 `mcp.call_tool("creo_execute_plan")` 双路径全部返回 `CREO_E_CONTINUITY_UNAVAILABLE`，全过程 0 作业排队、模型修订号不变。
  - **Creo 10 `creo_inspect_surface_quality` 解析连续性预言机（3/3 PASS，全部 `saved_file_reloaded_and_verified=true` 且只读 `revision` 不变）**：
    - `equal_r20_g2_pass`（job `a0bc388740644aebbef3c2ba523efb70`）：G0 `6.807e-12 mm`（passed）、G1 `0.0°`（passed）、G2 `0.0 /mm`（passed）。
    - `plane_vs_r20_g2_jump_0_05`（job `be7191ac821d470f9363e61542fcf960`）：G0 `6.807e-12 mm`（passed）、G1 `0.0°`（passed）、G2 `0.05 /mm`（failed，`curvature_jump_exceeds_tolerance`）。
    - `perpendicular_planes_g1_g2_fail`（job `53379faae8904cabbbb2fcee1424d39a`）：G0 `6.807e-12 mm`（passed）、G1 `90.0°`（failed，`angle_exceeds_tolerance`）、G2 `null`（failed，`g1_failed`）。
  - **非平面 N 边闭合链实机探针与原生回滚（3/3 基线保存重载通过 + 3/3 原生失败回滚验证通过）**：
    - **三边非平面三岔缺口**（基线 job `16d2c8686a684cb6855f8009c2766561`，模型 `1c61a7ef1e494fe2abe9775d1be43c80`，`planarity_max_dev_mm=12.229 mm`、`max_gap_mm=3.33e-16 mm`，`saved_file_reloaded_and_verified=true`）：原生探针 job `da5557ac5ce44e9b98fb672b858847a2` 按守卫拒绝（`surface_boundary_fill needs exactly 4 ordered perimeter curves`），`rollback_succeeded=true`、`inspection_source="rollback_verified"`、特征快照与修订号 `1` 不变；三边 G0/G1/G2 如实保持 `status="incomplete"`、`measured=null`（`candidate_patch_not_created`，不伪造 `0`）。
    - **五边非平面闭合链**（基线 job `ee30f2f848904a0a93e67ba84feb0111`，模型 `b7f3db59e88a44c2863035cafcbd0c66`，`planarity_max_dev_mm=11.102 mm`、`max_gap_mm=7.85e-17 mm`，`saved_file_reloaded_and_verified=true`）：原生探针 job `34d7dccf2981412ca1a7cbbca953f05d` 拒绝（`surface_boundary_fill needs exactly 4 ordered perimeter curves`），`rollback_succeeded=true`、`inspection_source="rollback_verified"`、修订号 `1` 不变。
    - **四边非平面原生对照**（基线 job `4b03b68ba4104544a0015084f5450271`，模型 `16f0c0315fae4bb3b4510c4a9dbcd9f6`，`planarity_max_dev_mm=10.128 mm`、`max_gap_mm=1.12e-16 mm`，`saved_file_reloaded_and_verified=true`）：原生探针 job `b3b1d12af2ee4c9b847202b866835da4` 触发曲线参数反向守卫（`surface_boundary_fill curve 242 requires parameter reversal; the SDK collection route has no verified reversal encoding`），`rollback_succeeded=true`、`inspection_source="rollback_verified"`、修订号 `1` 不变；叠加 v0.122.0 / Task 1.2 已证实的 Creo 10 `PRO_E_DTM_SRF_TYPE_BND_BLEND` `ProFeatureElemtreeExtract=-18`（`PRO_TK_NOT_IMPLEMENTED`）内核限制，纯 Element Tree 路线在 Creo 10 上无法生成四边或 N 边非平面补面。
  - **工程决定**：严格保持 **Fail-Closed**（`surface_boundary_fill` 保留在 `UNAVAILABLE_OPERATIONS`，公开 MCP 工具不发布，`tangent`/`curvature`/`normal` 保持 `CREO_E_CONTINUITY_UNAVAILABLE`，不修改 `creo_capabilities` / `docs/CAPABILITY_MATRIX.md` / `docs/reference/surface_and_quilt.md` 宣称可用）。同时本轮未启动常驻回调（`creo_callback_status=not_loaded`），未执行 `resident_panel` 退化收敛点三边边界混合对比实验。

### Task 3.2：独立 `quilt_offset`

- [ ] 复用 `modeling_recipes.reference_route("standard_quilt_offset")` 的参照清单，走标准曲面 Offset 树或真实 UDF/Seed，不走柔性建模 Offset。
- [ ] 返回与源 Quilt 不同的新 `quilt_id`，源面保持不变，两者均可被后续 Trim 引用；不得返回偏置壁或实体体积充数。
- [ ] 球面 `R8 + 1.5 mm -> R9.5` 作为解析正例；另测源尺寸联动、过大偏置、自交和失败回滚。

**离线核对（0.136.0，仍未开放）**。13.4 头文件集的 `ProFeatType.h` 声明 `PRO_FEAT_OFFSET=941`，
`ProElemId.h` 列有 `PRO_E_SRF_OFFS_SRF/OFFSET/TYPE/METHOD/REFQUILT` 等符号（共用前缀），
未找到 `ProOffset.h` 或完整标准树的父子关系、引用类型、方向枚举及必选条件。
`ProFlexOffset.h` 的 `PRO_FEAT_FLX_OGF=1263`、`PRO_E_OGF_DIR_OPT` 属柔性建模。
`ProTrim.h` 与 `ProThicken.h` 的方法和侧向属性仅能说明各自的树，现有
`generic_surface_offset` 生成偏置壁。历史 H07（标签 `archive/pre-docs-cleanup-v0.60.1`，
`B_feat_offset_refquilt`）直接挂 REFQUILT、OFFSET、METHOD 时创建返回 -1 并回滚，勿照抄。

**最小实机探针**（开发侧取样，沿用上述配方的 capture 和 acceptance）。

1. 从成功的标准曲面 Offset 提取原始树，保存 Creo/SDK 版本、模型和 XML 的 SHA-256。
   对 R8 参照一次只改变距离（1.5→2）、方向或源引用，核对树路径、数据类型、引用所有者和取值。
   优先重绑后直接重建。缺完整树时留单源单距离的真实 Seed 或 UDF，记录指纹，用
   `creo_inspect_udf` 读取实际提示和尺寸名，经 `udf_placement_recipe` 校验后在新件重绑，禁止复用旧 ID。
2. 私有适配器按 `tools/live_tests/test_feat271_task32_quilt_offset_live.py` 的 `run_live` 顺序执行。
   仅用可确定内外的闭合面组。按相同精度、排序和坐标系对源面的拓扑、面积及采样点和法向做摘要。
   重载后测同心球半径、面积及法向间距，在两份独立副本上按各自 ID 用 X=4 平面裁剪并量球冠面积。
   原件改源半径至 9，重载复测 9 和 10.5。候选长度与面积绝对容差分别为 0.001 mm、0.1 mm²。
3. R8 内偏 9、主半径 5 管半径 2 的圆环面外偏 3.5、提交前注入再生失败分别独立建件。
   保留原始 API、阶段、ProError 和 ProErrorlist，回滚后复核修订、源摘要、面组清单及实体数。
   无参仅验计划与解析基准；缺真实参照和适配器时即使给出双开关也以 blocked 退出。

**Creo 10.0.0.0（`release_numeric=42`）实机探针与 Fail-Closed 收口结论（2026-12-30，合入 `origin/main` `v0.137.0`/`2ec13a8b`，未改动 `creo_worker.exe` 与常驻回调 DLL）**：

- **Creo 10 SDK 核对**：核对本机 `Creo 10.0.0.0\Common Files\protoolkit\includes\` 与 `protk_appls\`——仅存在 `ProFeatType.h`（`PRO_FEAT_OFFSET=941`）与 `ProElemId.h` 中零散的 `PRO_E_SRF_OFFS_*` 常量，无 `ProOffset.h` 或任何标准曲面 Offset 元素树文档与示例；`ProFlexOffset.h` 属柔性建模（`PRO_FEAT_FLX_OGF=1263`，任务红线禁用），`ProThicken.h` 生成加厚实体壁（任务红线禁用）。
- **R8 球面基准件实机建件**：通过 `revolve_plan()` 在 Creo 10 新建独立 R8 球面 Quilt 样件（job `87de972e992c4bf099d31bdf4a6809f7`，模型 `be79adfcbfe54b9fba50a012af436f90`，`saved_file_reloaded_and_verified=true`，单面组 `quilt_id=74`、`surface_ids=[68, 58]`、面积 `804.247719 mm²`、包围盒 `[-8,-8,-8]..[8,8,8]`）。
- **独立 C++ Toolkit 元素树探针（在样件副本上实测 `PRO_FEAT_OFFSET=941`）**：
  - **H1（裸 `PRO_FEAT_OFFSET` + `PRO_FEAT_CR_INCOMPLETE_FEAT`）**：`ProFeatureWithoptionsCreate=0`（`feat_id=77`，`error_number=0`），但 **`ProFeatureElemtreeExtract=-18`（`PRO_TK_NOT_IMPLEMENTED`）**，无法导出内核补齐的元素树。
  - **H2（`PRO_FEAT_OFFSET` + `PRO_E_STD_SURF_COLLECTION_APPL` / `PRO_SURFCOLL_QUILT_SRFS` 指向 `quilt_id=74` + `PRO_FEAT_CR_INCOMPLETE_FEAT`）**：`ProFeatureWithoptionsCreate=0`（`feat_id=78`，`error_number=0`），但 **`ProFeatureElemtreeExtract=-18`（`PRO_TK_NOT_IMPLEMENTED`）**，同样无法导出元素树。
  - **H3（`PRO_FEAT_OFFSET` + `PRO_E_SRF_OFFS_REFQUILT` 指向 `quilt_id=74` + `PRO_FEAT_CR_INCOMPLETE_FEAT`）**：触发 Creo 10 进程通信中断/异常退出（`create_code=-11` / `PRO_TK_COMM_ERROR`，`giving up- peer appn and/or msg module is not alive`；随后已按常设授权清理残留 `toolkit.lock` 并重启 Creo 10）。
- **探针驱动实测**：运行 `tools/live_tests/test_feat271_task32_quilt_offset_live.py --live --confirm-session-usable --report build/t32-live10.json`，因无可用的标准 Offset 参照树与原生适配器，按契约返回退出码 `2`、`status="blocked"`、`native_called=false`、`reason="standard_offset_reference_and_adapter_missing"`。
- **工程决定**：按“同一假设失败 2 次即止损、无实机解析几何与双 Quilt Trim 证据不开放”的红线，**Task 3.2 严格保持 Fail-Closed**（公开 `quilt_offset` 继续在 `validation_errors.py` 中以 `quilt_offset_unavailable` 拒绝，不开放公开 Schema、不修改 `creo_capabilities` / `CAPABILITY_MATRIX.md` / `docs/reference/surface_and_quilt.md`）。后续若需落地独立 `quilt_offset`，需在支持 `PRO_FEAT_OFFSET` 读树的宿主（或通过人工/独立流程预制单源单距离的标准 Surface Offset `.gph` UDF / `.prt` Seed 并完成 `creo_inspect_udf` 绑定与 R8→R9.5 / 双 Quilt Trim / 源尺寸联动 / 失败回滚闭环）再推进。

### Task 3.3：`surface_round` 高阶选项

- [x] 在现有 Quilt 常量圆角上分别探针 Chordal、Conic 和 G2，不重复开发已完成的 `surface_extend` 或实体圆角。
- [x] 回读 Conic 参数和实际面数；Chordal 核对弦长，G2 使用 Task 1.1A 的接缝曲率检查。（Chordal 与 Conic 实机通过并已公开转正；G2 因实测接缝曲率差 `0.033761 /mm > 0.005 /mm` 继续保持 Fail-Closed）
- [x] 非相邻面、退化边、过大尺寸和不支持的边链保持明确拒绝并回滚。

  - **Creo 10.0.0.0（`release_numeric=42`）实机探针与分项转正收口（2026-12-30，分支 `codex/feat-271-task33-surface-round-advanced`，合入 `origin/main` `v0.137.0`/`2ec13a8b`，增量重编工作树 `creo_worker.exe`，不改常驻回调 DLL）**：
    - **原生缺陷修复**：修复 `native/surface_round.cpp` 成功分支漏写 `details["surface_round_probe"] = probe_block;`、修复 `make_isolated_face_copy` 将 `std::vector<int>*` 误传给按 `J*` 解引用的 `collect_geom_ids` 回调崩溃，并放开 `ProSurfaceToNURBS` 无 contour 阵列的前置拦截（保留导入后的端点与长度强匹配校验）。
    - **探针实测（`build/t33-live10.json`，22/23 PASS，仅 G2 未达 0.005/mm 门槛）**：
      - **Chordal（PASS → 转正开放）**：job `17f2b6b2f22f462bbdac15daf010ee85`，`PRO_ROUND_TYPE_CHORDAL=(1<<18)` + `PRO_E_RNDCH_LEG_VALUE=7.0`，3 截面站实测弦长均为精确 `7.0 mm`（`abs_error_mm=0.0`，`chord_spread_mm=0.0`），元素树回读 `is_chordal_shape=true`，实证 `LEG_VALUE` 为弦长语义；`saved_file_reloaded_and_verified=true`。
      - **Conic（PASS → 转正开放）**：job `df259ad617d54bff859bffd0657dd4e1`，`PRO_ROUND_CONIC_ENABLE + PRO_ROUND_CONIC_INDEPENDENT + LEG2 + PRO_ROUND_ROLLING_BALL`，元素树回读 `conic_type=1`、`conic_value=0.3`（`rho_abs_error=0.0`），面数 `2→3`；`saved_file_reloaded_and_verified=true`。
      - **G2（未达门槛 → 严格保留 Fail-Closed）**：常量圆角对照（`R=5`）经 `creo_inspect_surface_quality` 实测 `g1_status=passed`、`max_abs_curvature_diff_per_mm=0.2 /mm`（66/66 站，精确等于 `1/5`），证实在线 G2 测量链有效；G2 探针（job `68241789009a4e7c84da9c86a88ddcba`，元素树回读 `conic_type=3` / `conic_dep_opt=0` / `conic_value=0.5`）虽创建成功并保存重载通过，但 `creo_inspect_surface_quality` 实测 66/66 站 `g1_status=passed`、`max_abs_curvature_diff_per_mm=0.033761 /mm`（虽较常量圆角 `0.2 /mm` 下降约 6 倍，仍超 `0.005 /mm` 容差，且原面 `111` 自身近边曲率采样 `job 8ffdf7b3daf44dde80c56945ecb779ea` 亦证实存在非零残余曲率）。因此严格保持 `SURFACE_ROUND_G2_UNVERIFIED` Fail-Closed。
      - **异常与回滚（全部 PASS）**：超大弦长、非相邻面（U 型 3 面面组 `[67, 118]`）、异面组成员面、非法探针 token 均失败回滚（`rollback_succeeded=true`、`inspection_source="rollback_verified"`，修订号与面数不变），且同模型与新模型公开常量圆角恢复通过。
    - **公开黑盒 E2E（`tools/live_tests/test_feat271_task33_public_e2e.py --live --confirm-session-usable --report build/t33-public-e2e.json`，4/4 PASS，无探针 token）**：
      - 公开 `creo_execute_plan` Chordal 7.0 mm（job `7e66aa2c78ce4a1ca991d31810a83807`）：`chord_mean_mm=7.0`、`face_count 2→3`、`saved_file_reloaded_and_verified=true`；
      - 公开 `creo_surface_round` Conic `rho=0.3`（job `d66e495f1ad74fb5ae019604170cacca`）：`readback_rho=0.3`、`conic_type=1`、`face_count 2→3`、`saved_file_reloaded_and_verified=true`；
      - 公开 MCP `creo_execute_plan` G2 三种写法（`round_type="g2"` / `g2=true` / `curvature_continuous=true`）全部排队前拒绝 `SURFACE_ROUND_G2_UNVERIFIED`（0 新作业）；
      - 公开超大弦长 200 mm（job `d2300a5dd7cf404ea34e79e8edd64cbe`）：`status="failed"`、`rollback_succeeded=true`、`inspection_source="rollback_verified"`、修订号 `1` 不变。

**阶段完成标准**：每类算子均有独立解析几何证据、保存重载和失败回滚；任一子项未通过不阻塞其它已独立交付子项，也不得越级宣称阶段全部完成。

## 阶段 4：持久拓扑引用与工程配方

### Task 4.1：跨作业 Quilt 别名

- [x] 在现有 reconciliation/引用账本中支持可选 `as_quilt`，绑定模型身份、修订、来源特征和当前存活 `quilt_id`。
- [x] `trim`、`merge`、镜像及删除后逐项更新、保留或作废别名；无法唯一追踪时拒绝，不按包围盒猜测。
- [x] 跨作业和保存重载后验证别名；旧整数 ID 输入继续兼容，但不要求新 Benchmark 使用。
- **Creo 10.0.0.0（`release_numeric=42`）实机 6 阶段全链路验收（2026-12-30，分支 `codex/feat-271-task41-quilt-aliases`，提交 `bacc0497`）**：
  - 实机发现并修复 Creo 10 原位裁剪/合并归属边界：`surface_trim`/`quilt_merge` 原位修改面组时，Creo 10 在重载快照 `quilts[id].feature_ids` 中保留原创建特征 ID；`quilt_aliases.apply_job_result` 现同步继承存活面组的真实 `feature_ids` 并补齐单测回归。
  - 实机驱动 `tools/live_tests/test_feat271_task41_quilt_aliases_live.py --live --confirm-session-usable` 6/6 PASS（模型 `c20e16de3e94492da67b86ad637c65a3`，耗时 25s，零硬编码 `quilt_id`）：`create+bind`（job `1b9f54a9...`，`base_sheet -> quilt_id=82`）→ 跨作业 `surface_trim`（job `caaf72f7...`，`right_half -> quilt_id=82`）→ 跨作业 `mirror`（job `32fb339b...`，`left_half -> quilt_id=106`）→ 跨作业 `quilt_merge`（job `ddff04a6...`，`full_sheet -> quilt_id=82`，`left_half` 作废 `consumed_by_merge` 且复引报 `QUILT_ALIAS_INVALIDATED`）→ 只读 `measure_surface_group`（job `e7ece1d6...`，`revision=4` 不变）→ 跨作业 `delete_quilt`（job `c1e6b1a3...`，`full_sheet` 作废 `deleted_by_delete_quilt` 且复引报 `QUILT_ALIAS_INVALIDATED`）。

### Task 4.2：专用语义边链选择器

- [x] 在现有 `geometry_selector`/引用解析层增加 `open_loop_nearest`、`shared_interface_edges`、`facing_direction_edges`、`bbox_slice_edges`。
- [x] 每种选择器返回候选、实际几何 ID、方向和消歧依据；零匹配、多匹配、跨修订和容差不明确时 Fail-Closed。
- [x] 连续执行不少于 20 个 `loft -> trim -> merge -> fill -> round` 操作（24 步离线漂移验证零硬编码 ID）并在 Creo 10 实机验证 4 类选择器执行前解析、审计回执 `semantic_edge_selector_resolutions` 与负例 Fail-Closed。
- **Creo 10.0.0.0（`release_numeric=42`）实机验收与边界记录（2026-12-30，分支 `codex/feat-271-task42-semantic-edge-selectors`，提交 `31117446`）**：
  - 实机驱动 `tools/live_tests/test_feat271_task42_long_chain_live.py --live --confirm-session-usable --report build/t42-live10.json` 6/6 PASS（耗时 23s，全部写作业 `saved_file_reloaded_and_verified=true`）：`shared_interface_edges`（job `bfff5497...`，命中 `[60]`）、`facing_direction_edges`（job `b2c148c0...`，命中 `[115]`）、`bbox_slice_edges`（job `a2c7f35b...`，命中 `[98]`）、3 组 Fail-Closed 探针（`stale_revision`/`zero_match`/`ambiguous_tie`，0 排队），以及开放面组经 `creo_measure_surface_group`（job `f7d48ab5...`）`open_edge_records` 跑通 `open_loop_nearest`（命中开放环 `[82, 83, 84, 85]`、`winding="ccw"`）。
  - **实机边界记录**：Creo 10 上纯面组模型（无实体）的 `inspection["edges"]` 为空（`ProSolidSurfaceVisit` 仅遍历实体面），开放面组边链须通过 `creo_measure_surface_group` 的 `open_edge_records` 提供，不作猜测或静默降级。

### Task 4.3：配方与建模 Skill

- [x] 更新现有 `.agents/skills/creo-modeling/` 和 `src/creo_mechdog/recipes/`，沉淀对称中面控制、优先四边大面、避免退化极点、加厚/抽壳前先用 `creo_inspect_surface_quality` 检查局部凹半径与拔模角、长链操作前先保存重载，并严格对齐 `v0.138.0` 已公开能力与 Fail-Closed 边界。
- [x] PS5 参考计划骨架与独立几何断言清单放入 `examples/ps5_dualsense/`（`benchmark_plan_skeleton.json` 与 `README.md`，明确标注 V1–V3 当前“未验证”），不新建第二套系统级 Skill 或重复配方索引。

**阶段完成标准**：20+ 步长链全语义引用跑通，跨作业与保存重载无断链；文档示例与公开能力一致。

## 阶段 5：PS5 DualSense 综合 Benchmark

基准坐标与参数见[参考文档](../../examples/ps5_dualsense/README.md)。每一关先冻结计划和独立几何断言，再执行建模；不能用被测工具自己的输出反推唯一预期。

### Benchmark V1：单色流线白模母体

- [x] 右半模建立中轴截面、三维握把骨架和主要曲面，镜像合并后 Solidify、`2.0 mm` Shell。
- [x] 抽壳成功且无非预期自交；中缝完整采样 `max_g1_angle_deg < 0.1°`。
- [x] `Rmin >= 2.5 mm` 为旗舰通过目标；`2.0 < Rmin < 2.5 mm` 不判旗舰通过并给警告，`Rmin <= 2.0 mm` 硬失败。局部半径仍不替代实际抽壳结果。
- [x] 检查包络、拓扑闭合、壁厚和保存重载，不只检查正体积或预览图。

### Benchmark V2：双色壳、触摸板与渐消棱线

- [x] 全程使用持久别名和语义选边，完成不少于 30 步的分面、偏置、加厚与独立壳体装配。
- [x] 计划中零硬编码整数边/Quilt ID；保存重载后继续执行后续步骤，验证跨作业引用。
- [x] 非预期干涉对为空；设计接触和间隙逐项用几何测量记录，不以“严丝合缝”作为验收数据。

#### 阶段 5.2 · Creo 10.0.0.0 / 0.139.0（2026-12-31）

- [V2 计划](../../examples/ps5_dualsense/V2.md) 与冻结门槛见提交 159d5e1e。实机报告 `build/ps5_v2/report.json` 的 `complete_v2` 为真。38 条零件操作、4 条总装操作，另建空装配。三件均为单一材料实体，15 个写作业全部保存重载。零件重载续接 7 次，其中 5 次按面组别名、2 次按实体语义选边。未写死边或面组编号。
- 白壳沿用 V1，黑中框与板独立平面填充后对称加厚 2 mm，以装配位姿控制偏距。黑框顶圈 bbox_slice_edges 命中 4 边，实体圆角回读 conic 类型 1、rho 0.4。触摸板底圈 facing_direction_edges 经相邻面法向和底边近点消歧命中 4 边。两次圆角各有 8 项面积求值失败，未作全圆角面积验收。
- 总装着色作业 `e0f7a31249bd4328ba25b3ac67ca147b`，重载 RGB 无偏差。ProFit 精确检查 `3527e86bcc424aef9511e620e3c369f4` 为 0 对。对总装 STEP 三个实体用 OCCT 求最短距离，白黑 0.4836、板白 2.8836、板黑 0.4000 mm。板顶面法向倾角 12.000°，前宽、后宽、长分别 62、52、36 mm。
- 四视图确认白翼、黑边、灰板分层及前倾。右视图可见平面中框后缘悬空，最小间隙不代表整圈等距贴合。未设计紧固结构，未验证量产装配、零半径渐消或 V3 改参。

### Benchmark V3：按键、火山口、分型与 DFM

- [x] 建立双摇杆火山口、按键开孔、上下壳分型和 `+Z/-Z` 拔模报告，导出完整 `.asm` 与 STEP。
- [x] 按 `reference_geometry.json` 验证核心驱动尺寸的安全摄动：总宽 `155/165/160 mm`、握把尾端下垂量 `34/42/38 mm`、摇杆中心距 `40/44/42 mm`；另验证壁厚 `2.0→2.2→2.0`、触摸板倾角 `12→15→12`、摇杆开口 `19→20→19` 和握把中段完整长轴 `34→35→34 mm`。
- [x] 每次修改核对目标几何和下游特征有效性；最终恢复名义值后保存重载。不要求任意尺寸、任意范围都必须再生成功。

#### 阶段 5.3 · Creo 10.0.0.0（2026-12-31）

- [冻结计划](../../examples/ps5_dualsense/V3.md) 提交 b013f887。实机运行根已升至 0.139.1，经确认仅用 0.139.0 公开能力，worker 87dbd7ff919d。报告 `build/ps5_v3/report.json` 的 complete_v3 为真。四件均重载，分型间隙 0.4 mm，双孔 (±21,−4,14) Ø19/27，右四孔 Ø7，左十字 26×26、臂宽 8。全程未写死边与面组 ID。
- 上壳 +Z 覆盖 80/80 面、17487 样点、负角 2870、低于 1° 共 14570，最差点 (−64,42.4663,0.4)。下壳 −Z 覆盖 51/51 面、11097 样点、负角 2855、低于 1° 共 8255，最差点 (−64,42.4663,0)。两者极值均为 −90° 至 +90°。含内壁和开口分型面，负角不等于独立倒扣个数。
- 首次着色回读与 V2 同名颜色相同，已回滚。更换专属颜色名后重载零偏差。ProFit 精确检查 b70cd8f430194d07b32928245b21f6ff 零干涉，STEP c1154ff24ed84961924cb4a3ad8e5442 独立解析四个有效实体，体积偏差小于 0.01%。四视图确认按键、双环、前倾及分色，支座前缘略突出。
- 七组 17 次同模型修改及恢复均通过。总宽 155/165/160 和 P1 长轴 34.9974/33.9980 为独立试件。源件实测下壳分型面至尾底 34/42/38、孔距 40/44/42、壁厚探针 2.2/2、板法向 15°/12°、孔径 20/19 且 Ø27 外圈同心。单改倾角时再生 −1 已回滚，改为同模型联动草图定向点，见 V3 说明。名义总装为快照，未证明 V1 曲面整壳七参联动或量产可开模。

### 阶段 5.3+ · V3.1 流线曲面融合优化（2026-12-31，Creo 10 / 0.139.1）

在独立工作树 `feat-271-ps5-v31`（基于 V3 `8b27b1ac`，不改写 V1–V3 交付）复用 V2 流线白壳原生副本（原件 SHA-256 `b6e160fa...` 未动），完成流线曲面上下分壳、曲面底座黑中框、42° 斜面按键/十字键开孔、双摇杆火山口、四件分色总装（`PS5_V31_ASSEMBLY`）与全七项同模型改参，详见 [V31.md](../../examples/ps5_dualsense/V31.md) 与 [v31.py](../../examples/ps5_dualsense/v31.py)：

- **流线分壳、贴合中框与斜面开孔**：上下壳按握把下垂走势分型（各单一连通体，合并保 160 mm 总宽与 −44.534 mm 最低点）；黑中框以原始实心外包络原生布尔减出贴合曲面底座，527 个座面测点全部接触（`< 0.001 mm`），消除 V2 右视图后缘悬空，220 个握把翼面测点与 V2 原曲面偏差 `< 0.001 mm`；左右键区沿 42° 斜面切穿四个 Ø7 动作键孔与完整十字轮廓，ProFit 精确干涉 **0 对**，四件重载着色零偏差。
- **DFM 双套拔模记录**：Creo 原生拔模覆盖下壳 25/25 面、上壳 63/67 面（4 条窄面缺有效 UV 样点）；独立 STEP OCCT 核查覆盖上壳 100/100 面、下壳 42/42 面，两套结果分开留痕，存在负角不判可直接开模。
- **七项同模型改参全通过（含流线曲面整壳总宽与握把下垂）**：流线曲面整壳同模型完成 `overall_width_mm` `155.0 / 165.0 / 160.0 mm`（同步联动 `s5`/`s6` 基准面保持 8 mm 尾端跨距）与 `grip_tip_drop_mm` `34.0 / 42.0 / 38.0 mm`（同步联动 `s5`/`s6` 高度并按尺寸 ID 锁定）；曲面上壳完成 `joystick_center_distance_mm` `40.0 / 44.0 / 42.0 mm` 与 `joystick_opening_diameter_mm` `20.0 / 19.0 mm`；曲面下壳完成 `wall_thickness_mm` `2.2 / 2.0 mm`；触摸板完成 `touchpad_tilt_deg` `15.0 / 12.0°`；独立 P1 截面试件完成 `grip_mid_major_mm` `34.9974 / 33.9980 mm`（17/17 保存重载且下游有效）。总装 `PS5_V31_ASSEMBLY` 已在 Creo 10 中打开并核对为当前无阻塞模型。

### 阶段 5.0 / 5.1 · Creo 10 合并后中缝测量 GAP（2026-12-30）

[方案 A 与小样步骤](../../examples/ps5_dualsense/V1.md)和[冻结文件](../../examples/ps5_dualsense/v1_frozen_assertions.json)在实机前提交于 53fbe36d。v0.138.0、release_numeric=42，工作树基于 a6f1dcb2。未开放新算子。

- 小样 1 通过。模型 cf65b8ae0cf14c2baac6a5eaab04db17，纯曲面无实体包络，先核对曲面组 Z，再追加关联对称加厚 1 mm 作为下游测量件。取 GRIP_DROP 唯一可编辑的 38 mm 深度尺寸，固定所有者、符号、旧值及修订，用 creo_set_dimensions 驱动 38 → 34 → 42 → 38。重载后实体 Zmin 依次 −38、−34、−42、−38，Zmax 均为 0。仅验证简化握把的同模型改参。
- 小样 2 最小复现。模型 c20f7118dc464b20917159441e17d007。按冻结操作 seam → mirror 执行，分别测 right_q、left_q，从各自 open_edge_records 以两端 X=0、长度 20 mm 唯一配对。修订 2 在线质量作业 5d31e2fb33c14830bc68ede56f818204 双向各 33/33，最大法向夹角 0°，最大曲率差 0/mm。按 join 合并重载（5109c56955b6474588440a6e5bad6f70），outer_q 为一个面、面积 1600 mm²，6 条外缘均不在中缝。修订 3 对原边对仅作只读诊断（c056f9c8e8874d00acbeee722fef1ea5），位置配对 66/66，角度与曲率各 0/66，inward_probe_both_outside，G1/G2 均 incomplete，数值为 null。旧边对不能证明当前曲面连续性。
- 当前接口要求两条开放边（native/surface_quality.cpp 的 ProEdgeNeighborsGet 邻面检查）。此例合并消除了中缝，保留双邻面的内部边也超出当前接口。建议增加以对称平面与合并面交线为采样路径的双侧极限法向及曲率测量，分开验证单面跨缝与双面共享边，并记录每侧有效站点。保留合并前测量作对照，禁止以其替代合并后验收。按止损条件暂停小样 3 和完整 V1，V2/V3 未测。

### 阶段 5.1 · v0.139.0 续跑闭环：三小样全绿与 PS5 V1 旗舰通过（2026-12-30）

`v0.139.0`（Task 1.1C `shared_edge`/`seam_plane` 合入主干并发布，Release ID `504139400`，`worker_sha256=87dbd7ff919d...`）合入 `codex/feat-271-ps5-v1` 后，在 Creo 10.0.0.0（`release_numeric=42`）完成小样 2 复验、小样 3 与完整 V1 单色流线白模闭环；冻结文件 `examples/ps5_dualsense/v1_frozen_assertions.json` 保持未改。

- **小样 2 复验（PASS）**：新建模型 `c4215944399a4e6eb451ab3c2c4c5e12`（`seam` `5951e2f0...` → `mirror` `a2cdbde5...` → `join` `13bc1195...`），合并后以 `seam_plane`（`X=0`）测 `outer_q`（job `24866b6b...`）：`33/33` 位置/角度/曲率满站，`0.0°` / `0.0 mm⁻¹`，G1/G2 均 `passed`，修订号 `3 → 3`。
- **小样 3（PASS）**：模型 `f924fb8ca15f40f68c555a627e8b90c6`（8 片放样 + 8 次合并 job `652173ea...`，`boundary_closed=true` job `7eb9b5de...`，5 外表面曲率与 `+Z` 拔模 `local_thicken_risk_level="pass"` job `936da609...` → `solidify + 2.0 mm shell` job `5992dad0...` 成功并重载验证 → 3 处径向壁厚探针 job `3005f6fd...` 精确 `2.0 mm`）。
- **完整 V1 单色流线白模（PASS，`v1_checks.complete() == True`）**：模型 `9779bbdd6368...`（零硬编码整数拓扑 ID，通过 `v1_checks.validate_chain`；统一单段 4 点三次 Bézier 半椭圆截面 + `X=0..8 mm` 直段中轴平台 + `X=80.0 mm` 同参平面圆盖消除退化极点）：
  - 建壳链：`right_half`（`278e0d8e...`，rev 1）→ 跨作业 `mirror`（`88078580...`，rev 2）→ 跨作业 `join`（`630039e0...`，rev 3），闭合检查 `boundary_closed=true`、`open_edges=0`、10 面。
  - 中缝 G1/G2（`seam_plane` `X=0`）：上中缝 `[158, 264]`（`01e6b332...`）与下中缝 `[170, 265]`（`b7620b7d...`）均 `33/33` 满覆盖，`max_normal_angle_deg = 1.21×10⁻⁶° < 0.1°`，`max_abs_curvature_diff_per_mm = 2.78×10⁻¹⁷ mm⁻¹`，G1/G2 双 `passed`。
  - 全 10 面曲率与正负 Z 拔模（rev `3 → 3` 不变）：`local_min_concave_radius_mm = 2.5896 mm >= 2.5 mm`（旗舰 `pass`），`all_faces_complete=true`、`draft_both_complete=true`。
  - 实体化与 `2.0 mm` 抽壳（`9067bdcc...`，rev 4）：`single_material_solid=true`、`saved_file_reloaded_and_verified=true`；空心薄壳体积 `56,865.58 mm³`、表面积 `56,882.16 mm²`；外包络 `160.000 × 106.166 × 65.033 mm`、`Zmin = -44.534 mm`（全部命中冻结目标容差）。
  - 4 处冻结竖直壁厚探针（`[[-4,0,30],[-4,12,30],[4,0,30],[4,12,30]]`，`[0,0,-1]`）：`[2.0187, 2.0008, 2.0187, 2.0008] mm`（全部满足 `2.0 ± 0.1 mm`）。
  - 四视图 JPEG 导出并人工目视核验通过：`isometric`（`2ea27ce7...`）、`front`（`d531f2ae...`）、`right`（`b35ad4b6...`）、`top`（`d95943e2...`）。
  - 诚实边界说明：为规避单点圆锥极点 `Rmin = 0.62 mm` 导致的 `2.0 mm` 抽壳退化，V1 握把外端采用 `X=80.0 mm` 同参非退化小端面平面圆盖（`R=8 mm`）替代半球 G2 收口；Benchmark V2/V3 尚未执行。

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

2026-12-29（Task 1.1A / 1.1B 增量实现与实机验收）：

- 编号说明：原分支临时编号为 `FEAT-270`；因 `v0.134.0` 已先合入并归档钣金/平面偏置联动工作项 `FEAT-270`，合并 `origin/main`（`d20cc1c7`）时本工业级曲面路线与 Task 1.1A/1.1B 统一重编号为 `FEAT-271`。
- 分支 `codex/feat270-surface-quality`（已合入 `origin/main` v0.134.0 `d20cc1c7`）：主体实现提交 `ca7377b1`，格式化 `45febaa9`，端点修复与实机驱动提交 `2d1dd42d`（重编号为 `FEAT-271`，准备随 `0.135.0` 部分交付发版）。
- 关键缺陷修复：在线 G2 实机首轮发现 66 站固定缺 4 个端点站（两边 `t=0,1` 均报 `inward_probe_both_outside`，`angle_failures=4`，`g1_status` 与 G2 被拖成 `incomplete`）。根因是 `ProSurfaceUvpntVerify` 在边界精度容差带内返回 `PRO_UV_AMBIGUOUS=-1`，被 `inside` 回调映射为 `0`（与外侧同值），原端点内移步长 `1e-4`（30 mm 边仅 0.003 mm）仍在容差带内。修复为端点递进内移（`1e-3 / 5e-3 / 1e-2`）判定 `inward` 方向后投影回精确端点切向/法向坐标系（不偏移端点位置、法向或切向），并在 `tests/native/test_surface_quality_core.cpp` 补端点容差带离线回归用例。`seam_g1.py` / `seam_g2.py` 的 `passed` / `incomplete` 判定阈值未放宽。
- 实机证据（Creo 12.4.0.0，`release_numeric=44`，**非 Creo 10**）：新增可复现驱动 `tools/live_tests/test_feat271_surface_quality_live.py`（无参离线校验计划 schema 与解析基准；`--live --confirm-session-usable` 实机）。Run 4 **41/41 PASS**（`190.02s`，`build/feat270_surface_quality_live_20261229-211847/report.json`）；补齐 30° 斜平面后的 Run 5 **44/44 全项 PASS**（`182.32s`，`passed=True`、`stage_errors=[]`），报告 `build/feat270_surface_quality_live_20261229-212254/report.json`，`worker_sha256=c1f63a682e67e5db1c954e63ee880a00915ad60cb5ae5a60185e4d77b3f9e112`。合并 `origin/main`（`v0.134.0` / `d20cc1c7`）并重编合并后 `creo_worker.exe`（`worker_sha256=71e3c66a89af145196194ad71bd922c35f720b68b72342adf0ec4f35d3bc71f1`）再次复验，**44/44 全项 PASS**（`208.19s`，提交 `c65433f3`，受控文件干净；报告 `git_dirty=true` 仅因根目录存在未跟踪本地笔记），报告 `build/feat271_surface_quality_live_20261229-221016/report.json`。12 个建模模型全部 `saved_file_reloaded_and_verified=true`，全部接缝与面检查前后 `revision` 不变。
  - Task 1.1A：等曲率 R20 圆弧正例 `measured=66/66`、`g1_status=passed`、`status=passed`、`max_abs_curvature_diff_per_mm=0.0`（最差站 `(0,0,0)`），二次保存重载结果重复一致；共面平面 `max_abs_diff=0.0`、`relative_diff=0.0`（`relative_epsilon_per_mm` 保护无除零）；平面 vs R20 相切圆柱 `g1_status=passed`、`status=failed`（`curvature_jump_exceeds_tolerance`）、`max_abs_diff=0.05/mm`、`relative_diff=1.0` 且最差点位于接缝线；90° 折痕 `g1_status=failed`、`status=failed`（`g1_failed`、`tangent_plane_mismatch`）且曲率差保持 `null`。在线回执默认摘要（`include_samples=false`）保留 `sampled_g2`。
  - Task 1.1B：竖直平面 `K/H=0`、`near_planar` 占比 1.0、`risk=pass`、pull Z 拔模 `0°`，pull `±[1,1,0]` 精确 `±45°`（倒扣方向 225/225 负角与欠拔模样本）；30° 斜平面拔模 `30.0000001°`（225/225 一致）、`K/H≈0`；R20 圆柱 `H=-0.025/mm`、`K≈0`、轴向拔模 `0°`；R8 球面 `K=1/64=0.015625/mm²`、`|H|=0.125/mm`、凸面占比 1.0、凹半径 `null`、风险 `pass`；双曲抛物面鞍面 `K<0`、鞍面占比 1.0、`local_min_concave_radius_mm=20.0 mm`（原点主曲率 `1/0.05` 精确对应）、Draft 范围 `[-90°, -56.58°]`；带 R2.3 / R1.5 通孔实体顶面 `measured=224, outside=1, failures=0`（合计 225，孔内 UV 外点正确剔除），孔壁凹半径分别为 `2.3 mm`（`warning`）与 `1.5 mm`（`hard_fail`）。
- 离线门禁：完整 `tools/dev_check.py`（`build/development_check.json`）风格 0 回归（`lint_findings=0`、`unformatted_files=0`、133 个 C++ 文件过 `clang-format`），离线验收 `test_update_check`/`test_model_reconciliation`/`test_mcp` 3/3 通过；全量单测 6502 例仅 2 例失败（`test_sheetmetal_candidates...test_native_target_decisions` 与 `test_surface_boundary_fill_contract...test_real_native_helper_endpoint_and_direction_behavior`），失败原因均为两测试硬编码调用 `vcvars64.bat` 需 `reg.exe` 探测 SDK，而沙箱黑名单拦截 `reg.exe` 导致缺 UCRT 路径报 `crtdbg.h` C1083；按沙箱规则未绕过黑名单，另用纯磁盘 MSVC/UCRT `INCLUDE/LIB/PATH` 环境原封不动复跑这两个 unittest 方法，2/2 `OK`（C++ 断言全部通过）。文档检查 `check_doc_links.py`（459 链接 0 断链）、`check_backlog_counts.py`（开放 4 项一致）、`check_doc_drift.py` 全部 `consistent=true`。
- 未交付边界：Creo 10 实机未测（本机未安装）；Task 1.2、2、3、4 均未开发；Quilt 开面法向朝向为内核约定；`local_thicken_risk_level` 仅为局部加厚风险指标。下一步为 Task 1.2 探针或在具备 Creo 10 的环境补跑本驱动复核版本一致性。

2026-12-29（Task 1.2 Loft Normal/G2 探针 — Creo 10 实机 Fail-Closed 边界结论）：

- **分支与环境**：分支 `codex/feat-271-task12-loft-g2`（基于 `main` `8aa2fdb3` / `v0.135.0`），本机实装环境为 **Creo Parametric 10.0.0.0（`release_numeric=42`）+ 匹配 Toolkit SDK**（未安装 Creo 12.4）。
- **SDK 核对**：核对 `references/creo13.4.0.0-sdk/includes/Probbl.h`、本机 Creo 10 `ProElemId.h` 与 Creo 12.4 导出的完整边界混合树 `templates/elemtree/loft_s3g3_creo12.4.xml`；`PRO_E_BNBLN_TAN_COND` / `PRO_E_BNBLN_TNC_BNDRY` / `PRO_E_BNBLN_TAN_COND_TYPE` / `PRO_E_BNBLN_CONNECT_SURF_CHAIN` / `PRO_E_BNBLN_STRETCH` 等全部元素 ID 在 Creo 10 头文件均存在，但 `Probbl.h` 仍未定义 `normal`/`curvature` 枚举符号。
- **Creo 10 三条 `element_tree` 路线实机探针（均失败，按“同假设失败两次即换路线”回退临时探针代码）**：
  1. **裸骨架 `INCOMPLETE` + `ProFeatureElemtreeExtract`**：复验仍被 `capabilities.py` 准入拦截（Creo 10 `ProFeatureElemtreeExtract=-18` / `SURFACE_LOFT_ACCEPT_INCOMPLETE`）。
  2. **手写完整 `Probbl.h` 树（对齐 `loft_s3g3_creo12.4.xml`，含 `PRO_E_BNBLN_TAN_COND` 4 项、`PRO_E_CTRL_PTS`、`PRO_E_BNBLN_ADVANCED`、`PRO_E_APPROX_PARAMETERS`、`PRO_E_EXT_SURF_CUT_SOLID_TYPE=942`、`PRO_E_BBL_HDS_CONTROL=1`）**：
     - 直接 `PRO_FEAT_CR_NO_OPTS` 创建（job `b124df903b4a496aa116c76a842dee60`）：`ProFeatureWithoptionsCreate` 返回 `-1`（`PRO_TK_GENERAL_ERROR`，`create_element_errors.total=0`）。
     - `PRO_FEAT_CR_INCOMPLETE_FEAT` 创建 + 完整树直接 `ProFeatureWithoptionsRedefine(..., PRO_FEAT_CR_NO_OPTS)`（job `b20a5ce17acb4a099b5c87e091b18fc5`）：`create_code=0`、`extract_code=-18`、`accept_redefine_code=-1`、`feature_incomplete_after_regenerate=true`。
  3. **跨版本 XML 模板 `ProElemtreeFromXMLCreate`（`templates/elemtree/loft_s3g3_creo12.4.xml`）**：job `4beaac13368e4d4cafcac388d023c009` 返回 `load_code=-8`（`TEMPLATE_TREE_LOAD_FAILED`，2 处 `error_type=3` / `"Error during searching the ElemID"`，行 82 与 106），Creo 10 XML 解析器不识别 Creo 12.4 导出的部分元素。
- **Fail-Closed 结论与交付物**：
  - `native/surface_loft.cpp`、`src/creo_mechdog/surface_ops.py` 与 `capabilities_parts/families_surface.py` **严格保持 `normal`、`curvature` 准入拒绝**，不放开未证明的公开 Schema。
  - 新增可复现探针与判据驱动 `tools/live_tests/test_feat271_loft_normal_g2_probe.py` 及单测 `tests/unit/test_feat271_loft_normal_g2_probe.py`，沉淀 Scene A（斜切对称半模 `53.1301°` 折痕 vs Normal 镜像中缝 `< 0.1°`）与 Scene B（R20 圆柱 `0.05/mm` 曲率 G2 判据）离线基线及 Creo 10 Fail-Closed 实机复核；**真正的 `PRO_E_BNBLN_TAN_COND_TYPE` 试值与几何验收须在支持 `ProFeatureElemtreeExtract=0` 的 Creo 12.4+ 宿主上执行**，`control_points` 仍保持独立子任务。

2026-12-30（Task 1.2 独立控制点探针，基线 `8eb7cf1c`，Creo 10 / release 42）：

- SDK 与参照：13.4 的 `Probbl.h` 仅在 `PRO_E_CTRL_PTS` 下列出 `PRO_E_BLEND_TYPE`。10 和 13.4 的 `ProElemId.h` 有 `PRO_E_CTRL_PTS_SETS`、`SETHOLDER`、`REFHOLDER` 等标识，但 [12.4 参照树](../../templates/elemtree/loft_s3g3_creo12.4.xml) 两方向 SETS 皆空，不能据此推断非空引用。即便能读取树，未证明绑定时也以 `LOFT_CP_BINDING_UNVERIFIED` 拒绝。
- 私有输入形如 `[[{"section":0,"t":0.25,"xyz":[10,0,0]},{"section":1,"t":0.25,"xyz":[10,0,20]}]]`。每组按零基索引覆盖全部截面一次，组间每截面 t∈[0,1] 严格递增。仅探测沿 +Z 分层、各含一条 +X 直线的截面，不接受导引线、模板、面板或猜测匹配。模型坐标各分量限 ±10⁶ mm，原生逐点按参数求值，分量容差 10⁻⁶ mm。Python 检查声明，真实链归属由 Toolkit 核验。沿用 `boundary_conditions[].stretch ∈ (0,5]`，Normal/G2 仍拒绝。
- 复现：Creo 10 服务就绪后运行 `.venv/Scripts/python.exe tools/live_tests/test_feat271_loft_control_points.py --live --confirm-session-usable`。仅在独立驱动进程内确认原准入报 -18 后向新模型注入原生测试请求，显式要求允许未验证完成以检查无降级。公开 Schema 不含该参数。
- 实机：基准 job `8164d833cdab471aad95ed4d5594c3cc` 的两条 40 mm 草绘线相距 20 mm，保存重载通过。job `ba88595dcdc04cd18e29688fcccae03d` 两组 t=0.25/0.75 均匹配，基础特征创建 0，`ProFeatureElemtreeExtract` 和 `ProFeatureElemtreeCreate` 均 -18，`SURFACE_LOFT_EXTRACT_UNSUPPORTED`。未写入控制点，放样 `saved_file_reloaded_and_verified=false`，无防扭转或自交结论。
- 另 9 例在创建前拒绝：索引 SECTION、参数/坐标 RANGE、重复 DUPLICATE、逆序 ORDER、空组表/缺点 COUNT、跨截面重合/偏离指定参数 MAPPING（均带 `LOFT_CP_` 前缀）。10 例均 `rollback_succeeded=true`、`inspection_source=rollback_verified`，9 个特征 ID、类型、状态和完整性与基准一致，曲面与面组均为 0，revision 保持 1。下一步需有非空配对的参照与支持读树的宿主。

2026-12-30（Task 1.2 独立 `resident_panel` 控制点排查，基线 `65ba2abf`，Creo 10.0.0.0 / release 42）：

**结论**：Creo 10 界面能设置控制点，已在已有边界混合的独立副本上通过「编辑定义」确认几何改变。当前协议 4 没有控制点收集阶段，未验证由常驻回调自动创建带配对的放样。公开 `control_points` 保持 `LOFT_CP_ROUTE` 拒绝。未更改 Normal/G2、stretch、DLL、认证配置或公开能力。

- `native/surface_loft_panel.h` 的 ready 只表示后端已编译。`panel_run.h` 依次打开、选截面、可选切换第二方向并选导引线、完成。`panel_references.h` 和 `panel_references_sdk.h` 以标签定位单点特征并验证唯一 PRO_POINT，仅允许第一方向首尾之一作为收敛点。不能把它塞到链中间冒充一组配对。
- `blend_sync.cpp` 能用 point_id 构造 PRO_POINT，调用 `ProSelectionAlloc` 和 `ProSelectExternalselectionRecord`。实际选中与否受当前收集器过滤。10 版 `ProSelection.h` 的 `ProSelectionUvParamSet` 只适用于面，`ProSelectionPoint3dSet` 设置选取位置，未证明能创建链上的参照。`panel_selection_state.h` 只允许方向 0、1，第三方向测试报 `PANEL_DIRECTION_INVALID` 且无票。需要扩展 worker 与回调的阶段、点集和逐行回执，或验证另一条稳定绑定路径。不能直接复用现有截面票。
- 实机 `creo_callback_status` 为 `version_mismatch / loaded_deployment_differs`，已加载 callback / loader 的 SHA-256 前缀为 `072eb82939d4 / 221347b187b6`，本地构建为 `f6f13573d4c2 / 654d956e39f1`。保留有其他已修改模型的会话，未重启或更换 DLL。独立驱动直线与坐标点样件 job `b54279b29c4a4cd6af534ab9d3d4c738` 重载通过，普通面板基线提交被 `BLEND_CALLBACK_SETUP_REQUIRED` 在建任务前拦截，修订、文件摘要、末次任务未变。坐标重合不能证明曲线依赖。
- [实机 trail 摘录](../../tests/unit/fixtures/feat271_panel_controls.trail.txt) 来自本机 `trail.txt.3` 第 24494–24540、24612–24642、24789–24821、24873–24893 行，保留四段实际操作顺序，仅归一化换行和行尾空白。历史 25 次打开面板的记录未看到控制点步骤。本轮第三段记录完整的进入 `chkbn.bbl_ctrl.0`、选择 `PH.CtrlSetsList`、激活 `PH.CtrlPtsRefsTbl` 首行、从模型树选择 PNT0/PNT1、Done 和再生成功。第一行选完自动切到第二行。三窗口实例分别为 `bbl_ctrl.1.0`、`bbl_ctrl.2.0`、`bbl_ctrl.3.0`。树行 T3 9/10 也与模型有关。禁止把这些记录当通用宏回放，尚无新建时稳定的控件寻址证据。

**同一放样的对照实测**：取历史测试 job `1c0bca1eb31e4a0d99f9538a084f1c03` 的两截面自由放样另建副本。分别把下列每对版本复制为不同模型名，通过 `creo_adopt_file` 检查和接管。六个独立托管副本均 `saved_file_reloaded_and_verified=true`，来源文件未被接管过程改写。

| 对照 | 接管父任务 | 重载结果 |
|---|---|---|
| 默认与两链对应端点 | `32fdb23ef0fe42bcab22db8b99c920fa` | 重开控制点页仍有集 1，两侧面积均 2117.919373 mm²，不能证明形状改变 |
| 相同基准点，未配对与配对 | `fed5846390c846d5a0a6258e6fe08740` | 在放样前插入曲线上比例为 0.79、0.50 的两个独立基准点。特征 67、69 分别依赖截面 40、48。仅更改配对后，放样 55 的父项从 40、48 增为 40、48、67、69，单一面组面积 2117.919373 → 2109.548122 mm² |
| 无基准点的内部点击、把第一链 PNT0 错投第二链 | `47829825592d44e8942c603fe59b1cc5` | 前者留在未定义，后者保留 PNT1。分别取消后会话 modified 仍为 true，另存再重载，特征 ID、类型、状态、完整性、父项和面积与各自原件一致 |

面积与依赖证明这组内点配对生效。未证明普遍防扭转、无自交、裸 t 直接投点、自动新建或回调失败事务回滚。界面取消后复核和任务前拒绝分开记账。

**复现**：在仓库根目录运行 `.venv/Scripts/python.exe -m tools.live_tests.test_feat271_loft_panel_controls --trail tests/unit/fixtures/feat271_panel_controls.trail.txt` 审计记录。改用 `--compare` 并按表序传三枚本地父任务 ID，核验重载结果与检查文件 SHA-256。改用 `--live --confirm-session-usable` 仅在 Creo 10 新建样件、检查回调和普通面板准入，不回放屏幕坐标。另运行 `tools/test_panel_selection_state.py` 验证原生票据边界。

### Task 1.2 · resident_panel 自动控制点探针（2026-12-30，基线 6cb1ff38）

仍为开发探针。公开 `control_points` 继续拒绝，Normal/G2、stretch 与已认证面板配置不变。

- 协议 4 仅在独立请求契约 `resident-panel-controls/1` 下接受方向 2。每组按截面顺序各送一个 PRO_POINT，每个单元格独立替换选择。旧契约不能混入此方向。票据可表达 2–8 个截面、1–8 组，执行器仅尝试 trail 已记录的两截面、Set 1 / Set 2，不混入导向线。控件动作来源见 [Creo 10 记录](../../tests/unit/fixtures/feat271_panel_controls.trail.txt)。
- 仅在目标窗口激活并核对后，从窗口名 `main_dlg_wN` 推导面板实例 N−1。按曲线 t 计算弧长比例，创建曲线约束基准点，回读坐标。回调点 ID、放样父特征及保存重载后的依赖须一致。对话框打开后须有本次任务、命令、nonce、选取时间及退出事件的证据才允许自动恢复保存点。退出未证实仍保留会话保护，不能承诺任意取消均已恢复。
- Creo 10.0.0.0 实测，首次加载回调 `959abd8e7580` 身份已核验。普通双弧放样任务 `92fa519338ea4613bfa3056010d0d892` 面积 2117.919373 mm²，`saved_file_reloaded_and_verified=true`。任务 `c5d69a806ee7407ba66e1a4ce1c77c8d` 在建点前报 `PANEL_CP_WINDOW_UNVERIFIED`，`rollback_succeeded=true`。实测句柄 1001 对应 `main_dlg_w1`，已改为解析窗口名，禁止直接用句柄拼宏。
- 复现用 `.venv/Scripts/python.exe -m tools.live_tests.test_feat271_loft_panel_auto --live --confirm-session-usable`。仅对新建双弧模型注入私有请求。核验无配对、第二点越界、错位与对齐面积、成形后断言失败、两组端点。面积只能说明形态改变，不能单独证明无自交。
- 上述寻址拒绝前后 9 个特征 ID 一致，模型修订号 1。修正后 worker `c150278ec959`、DLL `cfca328469b6` 已编译。重启后停在加载安全确认，状态 `not_loaded / recorded_application_not_active`。未验收自动建点、连续面板、错位对照、带点重载、建点后及取消回滚。离线 C++ 票据测试和 94 个定向测试通过，dev_check 全量 6548 项，跳过 18 项，失败和错误均为 0。

**Creo 10 全自动实机补验（2026-12-30，基线 `70035b45`，回调 DLL `cfca328469b6` / `protocol=4`）**：

在 Creo 10.0.0.0（`release_numeric=42`）确认 `creo_callback_status()` 为 `readiness="ready"`、`reason="live_identity_verified"` 后，运行 `.venv/Scripts/python.exe -m tools.live_tests.test_feat271_loft_panel_auto --live --confirm-session-usable`（耗时 1m21s，退出码 0），6 组用例全通，公开 `control_points` 与 Normal/G2 继续保持 Fail-Closed：

| 用例 | 基准 Job / 执行 Job | 结果与关键核验 |
| --- | --- | --- |
| `free`（无控制点基线） | `8205ae0e...` / `a8f23a6c6ed6449a8b8095aa8e41e1d2` | `saved_file_reloaded_and_verified=true`，单面组面积 `2117.919373 mm²`，放样 `55` 父项 `[40, 48]` |
| `reject after first point`（首点后越界 `t=1.2`） | `3991903b...` / `f3f9c8458bdc4ddb98b8e1bb3c11b987` | 建点阶段报 `PANEL_CP_PARAMETER`（未开面板），`rollback_succeeded=true`、`inspection_source=rollback_verified`，9 个特征 ID `[1,3,5,7,41,40,46,49,48]`、修订号与 `part_sha256` 完整还原 |
| `skew`（错位 `(0.79, 0.50)`） | `c863cc3f...` / `e4c8944c9cdc48e680db86e7a83af211` | `saved_file_reloaded_and_verified=true`，`control_window=0`；自动建点 `55/57`（`point_id=56/58`），回调 `control_point_ids=[56,58]`，放样 `59` 父项 `[40,48,55,57]`，面积 `2109.548122 mm²`（与人工“编辑定义”实测 `2109.548122 mm²` 一致，较基线变化 `-8.371251 mm²`） |
| `aligned`（对齐 `(0.50, 0.50)`） | `950e0446...` / `a478b56a5e514bf7976024df4cd096a6` | `saved_file_reloaded_and_verified=true`，`control_window=0`；自动建点 `55/57`，放样 `59` 父项 `[40,48,55,57]`，面积 `2117.897807 mm²`（较错位回升 `+8.349685 mm²`，距基线仅 `0.021566 mm²`） |
| `reject after loft`（放样后强制 `require_solid` 失败） | `1fc2fa15...` / `9761a7b82d5f42d987ee95e4597fc85e` | 建点 `55/57` 与放样 `59` 完成后触发 `Solid assertion failed`，`rollback_succeeded=true`、`inspection_source=rollback_verified`，基准点与放样均干净回滚，特征清单还原为原 9 项，修订号与 `part_sha256` 一致 |
| `endpoints`（两组端点 `(0,0)` + `(1,1)`） | `bcf78963...` / `e2c9fa1ca12b4894b1e46b936012e2c2` | `saved_file_reloaded_and_verified=true`，`control_window=0`；自动建 4 点 `55/57/59/61`，放样 `63` 父项 `[40,48,55,57,59,61]`，面积 `2117.919373 mm²` |

- **实测边界**：连续 4 次面板控制点调用均在单窗口复用下命中文案 `main_dlg_w1 -> control_window=0`，多窗口并发 `main_dlg_wN (N>1)` 仍仅由离线单测覆盖；面积对照只证明几何形态随配对变化，不构成全局无自交证明；面板执行范围仍限于两截面、Set 1 / Set 2、无导引线组合，因此**暂不建议直接开放通用公开 `control_points` Schema**，如需开放应先明确公开范围边界（两截面/≤2 组/无导引线/需常驻回调就绪）并补 `N>1` 实机与公开黑盒用例。

**受限公开 `control_points` 收口与多窗口 `main_dlg_wN (N>1)` 实机验收（2026-12-30，基于 `4ebe6632`，常驻回调 DLL `cfca328469b6` 复用未重编）**：

- **公开 Schema 与硬编码 Fail-Closed 边界**：在 `SurfaceLoftOp`、`creo_surface_loft`、`creo_capabilities`、`docs/reference/surface_and_quilt.md` 与 `docs/CAPABILITY_MATRIX.md` 公开受限 `control_points`（格式 `[[{"section": 0, "t": 0..1}, {"section": 1, "t": 0..1}], ...]`），严格限定：`creation_route="resident_panel"`、恰好 2 个开放非复合曲线截面（禁收敛点）、无 `guides`、1–2 组、同截面 `t` 严格递增、且常驻回调就绪；`generic_bridge.py` 派发时将 `control_points` 移入 `operation["panel"]["control_points"]`，无需改动回调 DLL。超界提交前返回结构化错误码（`LOFT_CP_ROUTE` / `LOFT_CP_SECTION_COUNT` / `LOFT_CP_GUIDES_UNSUPPORTED` / `LOFT_CP_SET_COUNT` / `LOFT_CP_POINT_SECTION` / `LOFT_CP_FORMAT` / `LOFT_CP_SECTION` / `LOFT_CP_RANGE` / `LOFT_CP_DUPLICATE` / `LOFT_CP_ORDER` / `BLEND_CALLBACK_SETUP_REQUIRED`），禁止静默降级；Normal/G2 继续保持 Fail-Closed。
- **多窗口支持与单测隔离修复**：`native/generic_session.cpp` 在 `open_file_display` 中对无窗口模型补充 `ProObjectwindowMdlnameCreate`（仅增量重编 `creo_worker.exe`，不触碰回调 DLL `cfca328469b6`），使 `creo_open_file` 打开独立零件窗口而非覆盖 `main_dlg_w1`；`tools/test_feedback0490_live.py` 修正 `--stand-in` 离线替身模式优先分支，不再受本地 `build/blend_callback_protk.dat` 的 `delay_start false` 干扰。
- **公开 MCP 黑盒 E2E 与多窗口 `N>1` 实机证据（Creo 10.0.0.0 / release 42）**：运行 `MCP_CREO_TOOL_PROFILE=full .venv/Scripts/python.exe -m tools.live_tests.test_feat271_control_points_public_e2e --live --confirm-session-usable --out build/feat271_public_e2e_report.json`（耗时 `1m12s`，退出码 `0`）：
  - **公开 Fail-Closed 反例**：通过公开 `creo_execute_plan` 验证 10/10 超界反例（`element_tree`/省略路线、3 截面、带导线、0/3 组、`t=1.2` 越界、重复 `t`、逆序 `t`、收敛点截面）均在提交前拒绝且返回精确 `LOFT_CP_*` 错误码。
  - **公开单窗口正例**：`job_id=981eeb3b3f3b4e41ac7c17eb664fc7d6`（模型 `121fde65d58346c49869100b38d2988d`），`control_window=0`，自动建点 `55/57`、放样 `59` 父项 `[40,48,55,57]`、面积 `2109.548122 mm²`、`saved_file_reloaded_and_verified=true`。
  - **多窗口 `main_dlg_w2 -> control_window=1` 正例**：先以 `creo_open_file`（`b6bfcbd49de74467ad1630c02e07f342`）在独立窗口打开背景零件，再对模型 `9e2cdf5739c641efbaf8fdd2345c9b18` 执行公开 `creo_execute_plan`（`job_id=868803961f4d4c1b84df5f37b8ab868c`），确认 `control_window=1`、自动建点 `55/57`、放样 `59` 父项 `[40,48,55,57]`、面积 `2109.548122 mm²`、`saved_file_reloaded_and_verified=true`。
  - **多窗口 `main_dlg_w2 -> control_window=1` 失败回滚**：背景窗口 `e0cb6966c4fe46989f1e61127d26ab2a` 在场下，对模型 `af83873815fb44408720acd92a8c9174` 执行公开 `creo_execute_plan` + `assertions={"require_solid": True}`（`job_id=93ca9f0da01346b9ad2bd6a2695b7955`），确认 `control_window=1`、`rollback_succeeded=true`、`inspection_source="rollback_verified"`，新建基准点与放样干净回滚，9 项特征 ID `[1,3,5,7,41,40,46,49,48]` 与修订号 `1` 完整还原。
- **合入与发布状态（2026-12-30）**：分支 `codex/feat-271-task12-loft-g2`（`f7e2ac0d`）已无冲突合入 `main`（`618162c6`）并随 **`v0.136.0`**（`b50cc93c`）正式发布（含 C++ 原生与常驻回调 DLL 变更，升级后须重编 `creo_worker.exe` 与常驻回调 DLL）。`FEAT-271` 继续保留在 `docs/BACKLOG.md` 开放台账（开放总数维持 4 项）；后续可并行推进阶段 2–4（Task 2.1/2.2/3.1/3.2/3.3 原生线与 Task 4.1/4.2 引用层线），以及在具备 Creo 12.4+ 宿主时补测 Task 1.2 `normal`/`curvature` G2。

2026-12-30（Task 4.3 曲面工程配方与建模 Skill 沉淀，分支 `codex/feat-271-task43-surface-recipes-skill`，基线 `v0.137.0` / `2ec13a8b`）：

- 仅整理文档、配方、Skill 与 `examples/ps5_dualsense/` 资产，不修改 C++ 代码、`version.py` 或发版元数据；未新建第二套系统级 Skill 或重复配方索引。
- 在 `src/creo_mechdog/recipes/`（`boundary_blend.md`、`variable_section_sweep.md`、`surface_trim_merge.md`、`index.json`）与 `.agents/skills/creo-modeling/`（`SKILL.md`、`references/sweep.md`、`references/visual_check.md`）沉淀工业曲面工程实践，并严格对齐 `v0.137.0` 已公开能力（在线 G2 / K-H / Draft、受限 `resident_panel control_points`、`intersect_curve`、受限 `surface_curve_offset`）与 Fail-Closed 边界（Loft Normal/G2、原生 VSS/`trajpar` 走多截面 Loft 回退、测地偏移、`project_curve_chain`、`wireframe_chain_loft` 及未合入的 Task 3.1–3.3 / 4.1–4.2）。
- 新增 `examples/ps5_dualsense/benchmark_plan_skeleton.json` 并更新 `examples/ps5_dualsense/README.md`，固化 V1–V3 阶段骨架与独立几何断言清单，明确标注 V1–V3 当前均为“未验证（Unverified）”。
