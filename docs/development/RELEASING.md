# 分支、版本与源码发布

`main` 保持可交付，开发使用 `codex/<条目>-<主题>` 短分支。提交标题指明 ID 和具体改变，例如 `BUG-002: retry atomic registry replacement`；无需引入复杂的长期分支或强制 Conventional Commits。

## 合入 main 必须同步发布

自 2026-10-16 起，每次将变更合入或直接提交到 `main`，必须在同一次交付流程中生成并发布对应版本的 GitHub Release。功能、修复、文档和工程配置变更均适用；开发分支上的普通提交不要求发布。

1. 合入前确定尚未发布的目标版本，按下述版本约定同步 `version.py`、相关版本元数据和版本说明；已有版本已发布时必须递增版本号，不能复用旧版本承载新的主干变更。
2. 合入前完成下述适用发布门槛和附件准备；合入后，以本次变更对应的实际主干提交建立 `v<版本号>` 标签，版本号必须与该提交的 `version.py` 一致。最终附件必须由该提交源码生成。
3. 发布同名版本的 GitHub Release，附版本说明、验收摘要、实际环境、未测范围、源码包、种子包及各自 SHA256。Pre-release 按项目成熟度设置；草稿不算已发布。
4. 核对远端主干提交、标签指向、Release 版本及附件校验和，在 POSTCHECK 对应版本段回填提交号、版本号、Release 链接和附件校验结果。

仅完成合并、推送或标签不能视为交付完成。Release 发布失败或附件缺失时，记录原因并继续补齐；完成报告必须明确尚未交付，不能将发布另列为可选后续工作。历史发布与验收记录保留原日期和实际范围。

### 0.53.0 起：文档直通（纯叙述文档可直接提交 main）

上述「合入 main 必须发版」针对的是会影响发布包身份或门禁结论的内容。纯叙述文档按下表与条件走直通，不触发新版本：

| 类别 | 范围 | 处理 |
| --- | --- | --- |
| 门禁消费的元数据与版本标识 | `version.py`；`docs/releases/*.json`；`docs/seed_package.json`；`docs/seed_manifest.json` 与 `seed_library/seed_manifest.json`；主台账行的状态与目标版本单元格；工作卡首页 `分类：`/目标版本行；README 标题、badge 与当前版本段；本文件「版本约定」的当前版本行；随包模板与示例配置 | 必须随版本发布 |
| 纯叙述文档 | 本文件其余段落、`AGENTS.md`、`GOVERNANCE_HISTORY.md`、`ARCHITECTURE.md`、`CODING_STANDARD.md`、`CREO_TOOLKIT_GUIDE.md`、教程与指南、`RELEASE-POSTCHECK-*.md` 历史段、工作卡正文（首页状态行以外）、主台账「近期动态」段落、历史版本说明 | 可直接提交 `main` |

直通条件，缺一不可；任何一条不满足即回到完整发布流程：

1. `git diff --name-only <最新标签>..main` 只含 `.md`，且不触及上表第一类；当前版本发布后回填按第 4 步写入的 `docs/releases/<当前版本>.json`、POSTCHECK 与发布记录属于发布流程本身，不计入直通；
2. 提交标题以 `docs:` 开头，正文写明所属 ID 或「发布复盘」；
3. 提交后在 `main` 运行 `tools/check_release_records.py --version <当前版本> --post-release` 与 `tools/check_backlog_counts.py` 均通过——这两道门禁守着台账单元格、卡首页与 releases 记录，越界改动会在此被拦下；改动了链接的再跑 `tests/unit/test_doc_links*.py`；
4. 不改动任何版本标识。下一次发版时这些文档随源码包自然带出，无需额外动作。

已发布 Release、标签与附件保持原样；直通只影响 `main` 上的文档，不回填旧版本。

## 版本约定
当前版本为 0.162.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、依赖与 CI 更新，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-307`、`FEAT-308`、`FEAT-309`、`DEV-156`：MD07 支持按源件版本规划分段装配、筛选跨缝平滑放样、自适应选层并核验接缝两侧采样误差。crosscad-ir 与 CI 样例同步升锁至 @v1.5.1，交换 Profile 保持 1.5.0。 [版本说明](../release-notes/RELEASE_NOTES_0.162.0.md) · [发布记录](../validation/RELEASE-0.162.0.md)

此前的 0.161.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-306`：交付并归档 FEAT-306：新增纯 Python 通用助手 emblem_helpers.py（多闭合轮廓矢量徽标 vector_emblem_loops_entities、居中错排微孔阵 staggered_micro_hole_array_entities、内部防漏光遮挡板 light_blocker_baffle_ops），更新消费电子装配配方第 7 节，并完成 PS5 DualSense V9.2 27 件中近景质感精修总装（珠光白缎面细线动作键、全周圆角盾形方向键与同心异形孔、4 环立体 PS 徽标与可见静音键/5+4 错排扬声器黑孔、降低 3.394 mm 双弧唇摇杆、第 27 件哑光黑防漏光背板与弧形底边扳机；Creo 10.0.0.0 实机 27/27 校验、A1 10/10、ProFit 精确干涉 0 对、38/38 间隙全 ok、3.07 MB 27-BREP STEP 与 7 视角目视验收） [版本说明](../release-notes/RELEASE_NOTES_0.161.0.md) · [发布记录](../validation/RELEASE-0.161.0.md)此前的 0.160.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_round.cpp、native/geometry_selectors.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-305`、`BUG-423`、`BUG-424`、`BUG-425`、`BUG-426`：修复 0.153.0 履带滑板车反馈中的核心阻断与契约痛点：升级 C1 curve_pattern 支持单元素 features、开放/闭合 2D 直线+圆弧链、种子平面偏移继承与常规闭合平面种子轮廓（FEAT-305），修复原生 round/chamfer skip_failed 兜底 geometry_selector 解析歧义并增强混合面/单位误填诊断（BUG-423），新增 creo_execute_ir datum_frame_policy 与 Layer 1 迁移提示（BUG-424），修正 180° 精确半圆 ARC_MAJOR_SWEEP 误报与微短边预检告警（BUG-425），并同步更新 creo-modeling Skill 手册（BUG-426）。 [版本说明](../release-notes/RELEASE_NOTES_0.160.0.md) · [发布记录](../validation/RELEASE-0.160.0.md)此前的 0.159.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、配方、示例、单测与文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-304`：交付并归档 FEAT-304：扩展 parting_helpers.py（多顶点圆角轮廓 rounded_polygon_entities、同源互补双色分壳切除 complementary_dual_tone_cut_ops、共形槽帽 conformal_bay_and_cap_entities），更新消费电子装配配方第 6 节，并完成 PS5 DualSense V9.1 26 件流线轮廓与贯通式黑白夹心分色总装（Creo 10.0.0.0 实机 26/26 保存重载、A1 10/10、ProFit 精确干涉 0 对、33/33 间隙全 ok、肩键 4 站突出量 3.18–3.63 mm、2.89 MB STEP 与 6 视角目视验收）。 [版本说明](../release-notes/RELEASE_NOTES_0.159.0.md) · [发布记录](../validation/RELEASE-0.159.0.md)此前的 0.158.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_coordinates.cpp、native/sketch_solver.cpp、native/geometry_selectors.cpp、native/geometry_selectors_filter.cpp、native/import_geometry.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-303`：合入 PR #52（FEAT-303 / CrossCAD-IR RFC-004 Profile 1.5.0 正式升锁）：统一锁定 crosscad-ir @ v1.5.0（Profile 1.5.0 frozen，d276d28），支持 P0-1a 拔模外切、P0-1b 非对称双侧/不等厚双向薄壁组合降级、P0-2 纯净 2D 选区锚点、P0-3 草图 virtual_sharp 虚拟交点与漂移回滚删点、P0-4 full_loop/adjacent_normals 整圈选边、P1-3 base_brep 混合基座导入及 P1-1/P1-2b 诚实 GAP 拒收，官方 L1/L2 70/70 与 Creo 10 实机 L3 6/6 + L4 2/2 闭环（CrossCAD-IR PR #144 已合入）。 [版本说明](../release-notes/RELEASE_NOTES_0.158.0.md) · [发布记录](../validation/RELEASE-0.158.0.md)此前的 0.157.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、单测与 CI 门禁变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-302`、`DEV-155`：合入 PR #51（FEAT-302 / MD07 第三阶段）：新增只读 Python 分段放样规划器 stl_regions.plan_section_runs 并复用 stl_sections._loft_args，按截面连续性分区并生成共用端环的分段原生放样计划；交付 DEV-155：升锁 crosscad-ir @ v1.4.6（8fde7fa7），在 CI crosscad-l1 接入零 CAD package verify（严格导出/意图/字段/DOF）与 dof-audit --strict 门禁，并补充自包含回归单测 test_crosscad_v146_package_gate.py。 [版本说明](../release-notes/RELEASE_NOTES_0.157.0.md) · [发布记录](../validation/RELEASE-0.157.0.md)此前的 0.156.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生只读采集变更（native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-299`：交付并归档 FEAT-299（模型设计意图理解 Phase 1–4B）：新增只读虚拟 section='design_intent'（父子特征 DAG、影响半径、尺寸分层、启发式聚类与装配邻接，保持 compact 24 工具与 32 KiB 预算），新增伴生 Intent Card 语义角色与 6 类可执行工程不变量（final_reload 自动输出 intent_invariant_report 且零改写 .prt），在 native/generic_inspection.cpp 补充只读模型/特征关系式（ProRelsetRelationsGet）与草图约束类型摘要（ProSectionConstraintsGet），新增零残留参数扰动健壮性沙箱（intent_perturbation.py，PASS/BROKEN_CHILD_FEATURE/INVARIANT_VIOLATED/SILENT_NOOP），并补齐 B-Rep 无历史导入件意图反推（brep_intent_infer.py）与装配定位图/剩余自由度/间隙预警，全 5 阶段通过 Creo 10.0.0.0 实机闭环。 [版本说明](../release-notes/RELEASE_NOTES_0.156.0.md) · [发布记录](../validation/RELEASE-0.156.0.md)此前的 0.155.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_round.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-300`、`FEAT-301`：交付并归档 FEAT-300 与 FEAT-301：修复 round(variable_radii=...) 多边独立控制点求值（支持对称自由曲面相切链变半径圆角），新增离线分壳与共形雕塑助手 parting_helpers.py 与薄壁分壳/螺柱/尖头方向键/爆炸装配助手 enclosure_helpers.py，更新消费电子与薄壁外壳配方，并完成 PS5 DualSense V7（23 件流线分色）与 V8（26 件可拆 2.0 mm 薄壁内构、全量拔模 DFM、纤细方向键与双爆炸视图，Creo 10 ProFit 干涉 0 对、30/30 间隙全 ok）实机闭环。 [版本说明](../release-notes/RELEASE_NOTES_0.155.0.md) · [发布记录](../validation/RELEASE-0.155.0.md)此前的 0.154.1（2027-01-02 PATCH，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Skill 参考文档变更，无 Python/C++ 源码改动，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-297`：扩展 creo-modeling 调用端 Skill 参考文档库：在 surface_pitfalls.md 补齐边界混合控制点、可展开曲面与连续性验收规则，新增精度与鲁棒性、拉伸深度/阵列/镜像、参数化曲线三份专题卡片，增量完善 sweep/round/sketch/planes 并同步 SKILL.md 按需路由与 Fail-Closed 能力边界速查表，不含任何 Python/C++ 源码改动。 [版本说明](../release-notes/RELEASE_NOTES_0.154.1.md) · [发布记录](../validation/RELEASE-0.154.1.md)此前的 0.154.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/project_curve.cpp、native/appearance.h），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-284`：交付并归档 FEAT-284：扩展 project_curve 支持单曲线草图向单张实体面投影，为 recolor_part 接入快照语义面选择器与重载光学逐面核验，并完成 PS5 DualSense V6.1/V6.2 23 件总装精修（反序双 R=8.0 过渡圆角与 48 边高密圆环图标，Creo 10 ProFit 精确干涉 0 对、24/24 配对间隙达标）。 [版本说明](../release-notes/RELEASE_NOTES_0.154.0.md) · [发布记录](../validation/RELEASE-0.154.0.md)此前的 0.153.1（2027-01-02 PATCH，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。升级后须重编 `creo_worker.exe`，无需重编常驻回调 DLL。交付 `BUG-422`：锁定 CrossCAD-IR v1.4.5，导入圆角时分别提示光滑接缝与相切链重复引用，避免误报降级。 [版本说明](../release-notes/RELEASE_NOTES_0.153.1.md) · [发布记录](../validation/RELEASE-0.153.1.md)此前的 0.153.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-295`、`FEAT-296`：合入 MD07 第一、二批功能（PR #48、#49），为 creo_inspect_stl 增加可选的大网格拓扑与边界只读诊断（默认关闭，最多 100 万面），并新增只读边界分类与平行截面局部原生放样规划助手。纯 Python 变更，从 0.152.0 升级无需重编 creo_worker.exe 或回调 DLL。 [版本说明](../release-notes/RELEASE_NOTES_0.153.0.md) · [发布记录](../validation/RELEASE-0.153.0.md)此前的 0.152.0（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-292`、`FEAT-293`、`FEAT-294`：合入 MD06 第三至五批功能（PR #45、#46、#47），支持倾斜/翻转圆盘自动配准与非规则通孔群、同盘混合孔型（通孔/平底盲孔/平底沉孔/锥形沉头孔）及双面孔与多级阶梯孔的原生孔规划。纯 Python 变更，从 0.151.0 升级无需重编 creo_worker.exe 或回调 DLL。 [版本说明](../release-notes/RELEASE_NOTES_0.152.0.md) · [发布记录](../validation/RELEASE-0.152.0.md)此前的 0.151.0（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含原生选边变更，升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-421`：CrossCAD-IR v1.4.4 严格校验与 Creo 10 实机回归。拒收未声明字段、未经标定的外侧切除和选区锚点。修复多特征圆周阵列分组与圆柱接缝选边，披露圆角降级和跳边计数，补齐检测摘要与启动保护。 [版本说明](../release-notes/RELEASE_NOTES_0.151.0.md) · [发布记录](../validation/RELEASE-0.151.0.md)此前的 0.150.0（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，从 0.149.0 升级无需重编 creo_worker.exe 或回调 DLL。交付 `FEAT-290`、`FEAT-291`：合入 MD06 两批功能（PR #42、#43），可从 STL 识别圆形特征和孔阵列，并为规则圆盘生成可预检的 Creo 原生建模计划 [版本说明](../release-notes/RELEASE_NOTES_0.150.0.md) · [发布记录](../validation/RELEASE-0.150.0.md)此前的 0.149.0（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_run.cpp、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-420`：合入 PR #41（BUG-420 / CrossCAD-IR Phase 8 Wave 2 修复）：将隐式退化短线清理阈值收紧至 1 um 保留 R12 真实 2 um 短边，草图求解期间临时提高 Creo 推断尺寸小数位数并修复两点水平约束坐标映射与超阈值回滚保护，修复顶层 design_intent_metrics 聚合回执，补齐回归单测与黑盒场景。 [版本说明](../release-notes/RELEASE_NOTES_0.149.0.md) · [发布记录](../validation/RELEASE-0.149.0.md)此前的 0.148.1（2027-01-01 PATCH，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-289`：合入 PR #40（FEAT-289 / MD02 第四批）：新增离线只读入口 creo_mechdog.hole_edit_check.check_native_hole_edit 与 20 项回归单测，比对原生孔或单组轴阵列改参前后的相邻 final_reload 修订，核验带保护 set_dimensions、特征身份/父项、成员继承尺寸、基体未指定尺寸及重载后几何响应。 [版本说明](../release-notes/RELEASE_NOTES_0.148.1.md) · [发布记录](../validation/RELEASE-0.148.1.md)此前的 0.148.0（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_solver.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-288`：合入 PR #39（CrossCAD-IR Phase 8 Step 8.3）：升锁 crosscad-ir@v1.4.3，落地草图设计意图规范导出（sketch_map.py、exporter.py）与消费端单条约束回滚沙箱（native/generic_sketch.cpp、native/sketch_solver.cpp），并补齐跨端草图设计意图单测回归。 [版本说明](../release-notes/RELEASE_NOTES_0.148.0.md) · [发布记录](../validation/RELEASE-0.148.0.md)此前的 0.147.0（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/geometry_selectors.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-418`、`BUG-419`、`FEAT-287`：修复官方源码 ZIP 漏打包 examples/ps5_dualsense/*.py 与 tests/unit/fixtures/ 夹具并新增解压树全量单元测试导入闭包门禁（BUG-418）；修复 CrossCAD 装配 mate_map 缺失 circle 锚点分支导致 coincident(circle, circle) 被静默降级为平面配合的问题（BUG-419）；为 creo_execute_plan 新增顶层 dry_run 离线校验与缓存面片 bbox 预检，在原生 geometry_selectors.cpp 补充 bbox_rejected_surfaces 越界诊断并同步 geometry_selectors.py 文档，同时完善 session_assembly 分页语义字段、质量属性单位说明、creo_new_assembly 新建 model_id 说明、model.json last_write_job/last_read_job 追溯与 endpoint_welding 退化线段邻接弧漂移告警（FEAT-287）。 [版本说明](../release-notes/RELEASE_NOTES_0.147.0.md) · [发布记录](../validation/RELEASE-0.147.0.md)此前的 0.146.0（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/quilt_merge.cpp、native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-285`、`BUG-417`、`FEAT-286`：合入 PR #37（BUG-417）、PR #38（FEAT-286）与本地曲面互转分支（FEAT-285）：升锁 CrossCAD-IR v1.4.2 并严查曲面方向、未标定连续性与显式缝合间距（原生 quilt_merge 复测间距并统计剩余自由边），更新 SURFACE_INTEROP_PLAYBOOK.md 至 v2.0；修复回调自动启动配置的 UTF-8 BOM 读取、注册诊断与加载器缓存复用；在默认 compact 模式暴露会话模型发现与当前模型接管并新增只读 creo_inspect_stl 工具（compact 21→24，full 130→131）。 [版本说明](../release-notes/RELEASE_NOTES_0.146.0.md) · [发布记录](../validation/RELEASE-0.146.0.md)此前的 0.145.0（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。纯 Python / 配方 / 示例 / 单测 / 文档变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-283`：交付并归档 FEAT-283：新增斜截面非平行放样离线等参重采样与防扭转对齐辅助（section_rebuild.py），沉淀 4 条消费电子分壳/刀具切齐工程配方（拆面不硬挤、16–20 点等参采样+双 3D 侧导轨、基准刀面完全穿透切齐肩键/接口、放大实体刀具切出 0.5–1.0 mm 嵌入式灯带沉槽），并完成 PS5 DualSense V6 23 件实体总装实机闭环（Creo 10 中缝 G1 1.207e-6°、ProFit 精确干涉 0 对、24/24 配对间隙全 ok、STEP 1,393,054 B、全套光学材质 5 视角聚焦图目视通过）。 [版本说明](../release-notes/RELEASE_NOTES_0.145.0.md) · [发布记录](../validation/RELEASE-0.145.0.md)此前的 0.144.0（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（surface_quality.cpp、surface_quality_core.h、point_probe.cpp、assembly_constraints.cpp、preview.h、generic_dispatch.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-282`：交付并归档 FEAT-282：新增原生曲面定点/射线求值与局部法向标架查询（实体面与面组 Quilt，未命中/歧义 Fail-Closed）、装配指定组件对最小间隙防浮空体检（返回 min_distance_mm 与 ok/too_close/floating_gap）、JPEG 预览局部聚焦取景（focus_box_mm/focus_components/padding_ratio 与视图纯旋转恢复回读），并完成 PS5 DualSense V5.2 按真实曲面法向倾斜嵌合的 23 件实体总装实机验收（Creo 10 ProFit 干涉 0 对、14 对关键间隙 0.30–0.50 mm 全部 ok）。 [版本说明](../release-notes/RELEASE_NOTES_0.144.0.md) · [发布记录](../validation/RELEASE-0.144.0.md)此前的 0.143.0（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（appearance.h、preview.h、generic_dispatch.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL交付 `FEAT-281`：交付并归档 FEAT-281：装配/零件光学材质预设（recolor_assembly materials、recolor_part material：matte/satin/gloss/piano_black/translucent/emissive/metallic 与显式光学参数，回读新增 optical）、JPEG jpeg_options.display_style（shaded/shaded_with_edges/shaded_with_reflection，会话 display 选项临时切换并恢复），并按壳体曲面解析高度重做 PS5 DualSense V5.1 正面 10 枚贴面按键（23 件总装 Creo 10 ProFit 精确干涉 0 对）。 [版本说明](../release-notes/RELEASE_NOTES_0.143.0.md) · [发布记录](../validation/RELEASE-0.143.0.md)此前的 0.142.1（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。纯 Skill 参考文档变更，无 Python/C++ 源码改动，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-280`：在 creo-modeling 与 creo-mechdog-dev 两个 Skill 中新增曲面建模避坑参考卡片 surface_pitfalls.md（引导路径连续性选型、Conic 截面 Fail-Closed 与替代、端部草绘约束冲突、Style 曲面边界与替代路线），不含任何 Python/C++ 代码变更。 [版本说明](../release-notes/RELEASE_NOTES_0.142.1.md) · [发布记录](../validation/RELEASE-0.142.1.md)此前的 0.142.0（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（surface_loft 曲线引用核验与工艺预检、曲线连续性采样报告、预览曲线导入特征临时隐藏、quilt_merge 闭合回执），已重编 creo_worker.exe（无需重编常驻回调 DLL）。交付 `BUG-415`、`FEAT-277`、`FEAT-278`、`FEAT-279`、`BUG-416`：修复 surface_loft 特征 ID 被当作曲线几何 ID 导致特征不完整；新增放样工艺预检与相邻重合拒绝、曲线连续性多分辨率报告、features 曲线几何 ID 直出、预览纯曲线导入特征临时隐藏、未开放曲面能力 Fail-Closed 显式目录与 fluted_l_handle 配方及 creo-modeling Skill 护栏。 [版本说明](../release-notes/RELEASE_NOTES_0.142.0.md) · [发布记录](../validation/RELEASE-0.142.0.md)此前的 0.141.1（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-276`、`BUG-414`：合入 PR #35（FEAT-276 / MD02 第三批：新增离线只读入口 plan_flange_probes 并扩展 check_flange_holes，按重载几何规划测线并核验缺孔、多孔、平底沉孔、锥形沉头与同轴阶梯孔，补齐 22 项回归单测）与 PR #36（BUG-414 / BUG-405 后续：非周期闭合 clamped B 样条在校验权重后将完全一致的正权重归一化为省略权重，避免 Creo 10 surface_fill 端盖失败，补齐 4 项回归单测）。 [版本说明](../release-notes/RELEASE_NOTES_0.141.1.md) · [发布记录](../validation/RELEASE-0.141.1.md)此前的 0.141.0（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python / 示例 / 配方 / 单测变更，无需重编 creo_worker.exe 或常驻回调 DLL交付 `FEAT-275`：交付并归档 FEAT-275（PS5 DualSense 产品级外观建模与工业细节装配 V4）：基于 v0.140.0 公开能力完成 23 个独立单实体零件零硬编码 ID 建模与 8 组材质分色总装（白翼包黑芯 + 椭球回转握把端盖 + L1/R1/L2/R2 + USB-C + 12° 触摸板与双冰蓝光条 + 双凹顶蘑菇摇杆 + 动作键与分体十字键 + 功能小键与扬声器微孔阵），Creo 10 ProFit 精确干涉 0 对（0.0 mm³）、STEP 685,000 B，并回流第 16 篇消费电子多件装配工程配方与离线单测。 [版本说明](../release-notes/RELEASE_NOTES_0.141.0.md) · [发布记录](../validation/RELEASE-0.141.0.md)此前的 0.140.0（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python / 示例 / 单测 / 文档变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。正式收口并归档 `FEAT-271`（阶段 5 PS5 DualSense Benchmark V1/V2/V3/V3.1 全部 Creo 10 实机闭环）。 [版本说明](../release-notes/RELEASE_NOTES_0.140.0.md) · [发布记录](../validation/RELEASE-0.140.0.md)此前的 0.139.1（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-274`：合入 PR #33（FEAT-274 / MD02 第二批）：新增离线只读入口 creo_mechdog.flange_evidence.check_flange_holes，联查重载后的法兰双半圆柱孔壁、上下孔口、轴对齐方孔反例及 +Z 五线净空与四周材料探针回执，抽离 hole_pattern_check._validate_design 并补齐 16 项回归单测。 [版本说明](../release-notes/RELEASE_NOTES_0.139.1.md) · [发布记录](../validation/RELEASE-0.139.1.md)

此前的 0.139.0（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。部分交付 `FEAT-271` Task 1.1C（在 `creo_inspect_surface_quality` 中新增共享内部边 `shared_edge` 与对称面/剖切面只读跨缝采样 `seam_plane`，完成合并面组中缝 G1/G2 连续性测量并闭环 PS5 小样 2 合并后复验）。 [版本说明](../release-notes/RELEASE_NOTES_0.139.0.md) · [发布记录](../validation/RELEASE-0.139.0.md)

此前的 0.138.0（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。部分交付 `FEAT-271` 阶段 3–4（Task 3.1/3.2 Creo 10 实机 Fail-Closed 留痕；Task 3.3 公开 `surface_round` `chordal`/`conic`［G2 保持 Fail-Closed］；Task 4.1 跨作业 `as_quilt` 持久别名；Task 4.2 四类专用语义边链选择器；Task 4.3 工业曲面配方、Skill 与 PS5 骨架对齐）。 [版本说明](../release-notes/RELEASE_NOTES_0.138.0.md) · [发布记录](../validation/RELEASE-0.138.0.md)

此前的 0.137.0（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。部分交付 `FEAT-271` 阶段 2（Task 2.1 + Task 2.2）：公开 `intersect_curve` 与受限公开 `surface_curve_offset`（显式 `kernel_normal_to_surface` 法向偏移），并完成原生 VSS 离线校验与 Creo 10 实机 `trajpar` GAP 留痕（保持 Fail-Closed）。 [版本说明](../release-notes/RELEASE_NOTES_0.137.0.md) · [发布记录](../validation/RELEASE-0.137.0.md)

此前的 0.136.0（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生与常驻回调 DLL 变更，须重编 `creo_worker.exe` 与常驻回调 DLL。交付 `FEAT-273`、部分交付 `FEAT-271`：合入 PR #34（CrossCAD-IR `@v1.4.0` 冻结 Profile 1.4 升锁、L1/L2 58/58 合规与实机修复）与 `FEAT-271` Task 1.2 方案 A（受限公开 `resident_panel` `control_points` 与 Creo 10 多窗口 E2E）。 [版本说明](../release-notes/RELEASE_NOTES_0.136.0.md) · [发布记录](../validation/RELEASE-0.136.0.md)

此前的 0.135.1（2026-12-30 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-265`、`FEAT-272`：合入 PR #28 与 PR #32，交付离线通孔五线净空与凸台外露高度核验（FEAT-265）及安装孔孔型/直径/阵列位置逐孔比对（FEAT-272 / MD02）。 [版本说明](../release-notes/RELEASE_NOTES_0.135.1.md) · [发布记录](../validation/RELEASE-0.135.1.md)此前的 0.135.0（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 creo_worker.exe（无需重编常驻回调 DLL）。交付 `FEAT-271`：部分交付 FEAT-271（Task 1.1A 在线接缝 G2 与 Task 1.1B 有效 UV 域 K/H 曲率、局部凹半径/加厚风险与 Draft 拔模），修复边界 PRO_UV_AMBIGUOUS 端点探针缺陷并补齐 PS5 DualSense 参考几何基准与实机驱动；Task 1.2 及阶段 2–5 仍开放。 [版本说明](../release-notes/RELEASE_NOTES_0.135.0.md) · [发布记录](../validation/RELEASE-0.135.0.md)此前的 0.134.0（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 改动，须重编 creo_worker.exe。交付 `FEAT-270`：钣金折边偏移跟随板厚，开放平面偏置草图跟随源尺寸，修复追加关系式时的原生崩溃 [版本说明](../release-notes/RELEASE_NOTES_0.134.0.md) · [发布记录](../validation/RELEASE-0.134.0.md)此前的 0.133.0（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `DEV-154`：发版流程主检出直发、秒级解释器预检、一键元数据准备与发布后回填、风格检查并行与打包去重，压缩纯 Python 版本发版耗时。 [版本说明](../release-notes/RELEASE_NOTES_0.133.0.md) · [发布记录](../validation/RELEASE-0.133.0.md)此前的 0.132.0（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-269`（Wave 4 MVP-10 Creo 10 实机 L4 运行器与 CrossCAD C1 编译器 L4 可编辑性改进：单圆弧/单腰形槽草图 `autodim`、点轴 `through_all` 通孔 `both_sides=True`）。 [版本说明](../release-notes/RELEASE_NOTES_0.132.0.md) · [发布记录](../validation/RELEASE-0.132.0.md)此前的 0.131.2（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，已重编 `creo_worker.exe`。交付 `BUG-410`、`BUG-411`、`BUG-412`、`BUG-413` 与 `DEV-153`：装配 `fit="tight"` 改按实体紧包络取景，`summary`/`compact` 统一精简 `preview` 并去重，组件新增 `source_model_name`，显式 `dir` 的 ≤300° 大弧告警降为 `info`，手册补齐原生阶段计划交付包重放路由。 [版本说明](../release-notes/RELEASE_NOTES_0.131.2.md) · [发布记录](../validation/RELEASE-0.131.2.md)

此前的 0.131.1（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 与 CI 配置变更，交付 `DEV-152`。PR 单测分四组并行执行，汇总时核对测试清单。发布流水线分九步记录进度，正式发布仍使用单机全量单测报告。 [版本说明](../release-notes/RELEASE_NOTES_0.131.1.md) · [发布记录](../validation/RELEASE-0.131.1.md)

此前的 0.131.0（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 交付 `FEAT-266`、`FEAT-267`、`FEAT-268`。独立 L4 试验 `crosscad-edit-trial/0` 检查改参后原模型能否继续编辑。Pilot #0–#3 已有 Creo 10 回执 23/23，服务能力声明保持 L2。 [版本说明](../release-notes/RELEASE_NOTES_0.131.0.md) · [发布记录](../validation/RELEASE-0.131.0.md)

此前的 0.130.3（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，团队协作流程与 CI 配置变更，无需重编 `creo_worker.exe` 或常驻回调 DLL）。`DEV-151` 启用[团队看板 #29](https://github.com/wudahua/MCP_CREO_MechDog/issues/29)，在 PR 中同步检查状态、审阅意见和合入回执。 [版本说明](../release-notes/RELEASE_NOTES_0.130.3.md) · [发布记录](../validation/RELEASE-0.130.3.md)

此前的 0.130.2（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，纯 Python 测试与文档变更，无需重编 `creo_worker.exe` 或常驻回调 DLL）。`DEV-150` 将全量单测改为按模块多进程执行，保留 `--jobs 1` 串行诊断和主进程统一写入的发布证据。 [版本说明](../release-notes/RELEASE_NOTES_0.130.2.md) · [发布记录](../validation/RELEASE-0.130.2.md)

此前的 0.130.1（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，纯 Python 变更，无需重编 `creo_worker.exe`）。合入 PR #27 交付 `FEAT-264`（离线平底盲孔 `+Z` 材料区间核验 `check_blind_hole_z`）与 `BUG-409`（修复 9 份 CRLF 种子报告与 `test_stl_export_solid_gate.py` R9 测试残留）。 [版本说明](../release-notes/RELEASE_NOTES_0.130.1.md) · [发布记录](../validation/RELEASE-0.130.1.md)

此前的 0.130.0（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，重编 `creo_worker.exe` 与常驻回调 DLL）。交付 Wave 1 Creo 10 回归修复 `BUG-404`–`BUG-408`、`DEV-148`、`DEV-149`。 [版本说明](../release-notes/RELEASE_NOTES_0.130.0.md) · [发布记录](../validation/RELEASE-0.130.0.md)

此前的 0.129.0（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，无需重编 `creo_worker.exe`）。交付 `FEAT-263`，锁定 CrossCAD-IR v1.3.0。识别 Profile 1.3 的 39 种节点，其中 36 种可在满足前置条件时离线编译。拉伸终止方式统一写作 `end`。 [版本说明](../release-notes/RELEASE_NOTES_0.129.0.md) · [发布记录](../validation/RELEASE-0.129.0.md)

此前的 0.128.8（2026-12-28 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，含 C++ 原生变更，已重编 `creo_worker.exe`）。交付 `FEAT-262`：打通 CrossCAD-IR 1.2 方向推断原点 `datum_plane`、嵌套子装配路径重写、`tangent` 柱面轴心锚点避缝壁点派生，并将原生 `angle` 配合切至 `PRO_ASM_ALIGN_NODEP_ANGLE`（Creo 10 `final_reload` 实测 `30.000°` 误差 `3.55e-15°`），PR #40 两套 CATIA 二期进阶装配包均通过 `PASS_CORE_STRICT`。服务声明保持 L2。见[版本说明](../release-notes/RELEASE_NOTES_0.128.8.md)与[发布记录](../validation/RELEASE-0.128.8.md)。

此前的 0.128.7（2026-12-28 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，含 C++ 原生变更，已重编 `creo_worker.exe`）。交付 `BUG-396`、`BUG-397`、`BUG-398`，补齐 STL 体积检查、放样预检恢复和周期样条预检性能保护。服务声明保持 L2。见[版本说明](../release-notes/RELEASE_NOTES_0.128.7.md)与[发布记录](../validation/RELEASE-0.128.7.md)。

此前的 0.128.6（2026-12-28 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，含 C++ 原生变更，已重编 `creo_worker.exe`）。交付 `BUG-395`，修复 CrossCAD-IR 1.2 装配导出平面外法向朝向符号、`concentric` 省略 `alignment` 与轴向正半空间归一化，并补齐 `sides[].kind`（`"axis"` / `"face"`）。服务声明保持 L2。见[版本说明](../release-notes/RELEASE_NOTES_0.128.6.md)与[发布记录](../validation/RELEASE-0.128.6.md)。

此前的 0.128.5（2026-12-28 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，纯 Python 变更，无需重编 `creo_worker.exe`）。交付 `BUG-394`，修复 CrossCAD-IR 1.2 装配导出。显式写出装配类型、行主序和固定配合，支持按原模型名绑定包内路径，按圆柱轴线定位同轴配合，统一浮点零的符号。服务声明保持 L2。见[版本说明](../release-notes/RELEASE_NOTES_0.128.5.md)与[发布记录](../validation/RELEASE-0.128.5.md)。

此前的 0.128.4（2026-12-28 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，纯 Python 变更，无需重编 `creo_worker.exe`）。交付 `DEV-147`：`enrich_mate_anchors_from_inspections` 同时补全圆柱与平面配合锚点，支撑 2 套纯 Layer 1 SolidWorks 装配包（含 6 类配合 `sw_multi_mate_bracket_assembly`）在 Creo 10 实机闭环（`PASS_CORE_STRICT`），服务声明保持 `"L2"`。见[版本说明](../release-notes/RELEASE_NOTES_0.128.4.md)与[发布记录](../validation/RELEASE-0.128.4.md)。

此前的 0.128.3（2026-12-28 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，纯 Python 变更，无需重编 `creo_worker.exe`）。升锁 `crosscad-ir@v1.2.1`，并交付 PR #25 CATIA 交接包（含首个纯 Layer 1 装配样板）3 项适配：`BUG-392`（`loft` 截面中心支持 `ellipse` 与 `cx`/`cy` `rectangle`）、`BUG-393`（`rib` `symmetric` 别名与法向筋转薄壁 `extrude(depth_type="to_next")`）与 `DEV-146`（`enrich_cylinder_anchors_from_inspections` 圆柱面锚点补全辅助函数），服务声明保持 `"L2"`。见[版本说明](../release-notes/RELEASE_NOTES_0.128.3.md)与[发布记录](../validation/RELEASE-0.128.3.md)。

此前的 0.128.2（2026-12-28 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，纯 Python 变更，无需重编 `creo_worker.exe`）。修复 CrossCAD-IR 跨端实机回放 3 项编译映射缺陷：`BUG-389`（SolidWorks 点轴通孔 `into_material=true`）、`BUG-390`（`var_fillet` 3D `control_points[].point` 先建 `datum_points`）与 `BUG-391`（`kind="circle"`+`near` 转 `edge_filter`），Creo 10 实机 7/7 全部 `PASS_CORE_STRICT`，服务声明保持 `"L2"`。见[版本说明](../release-notes/RELEASE_NOTES_0.128.2.md)与[发布记录](../validation/RELEASE-0.128.2.md)。

此前的 0.128.1（2026-12-28 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，纯 Python 变更，无需重编 `creo_worker.exe`）。修复 `BUG-387`（`circular_pattern.equal_spacing` 缺省值改为 `true`）、`BUG-388`（放开 `sweep.sketch` 紧邻约束允许非紧邻前序草图）与 `DEV-145`（`conformance-adapter --level L2` 支持纯固定位姿装配离线编译路由），服务声明保持 `"L2"`。见[版本说明](../release-notes/RELEASE_NOTES_0.128.1.md)与[发布记录](../validation/RELEASE-0.128.1.md)。

此前的 0.128.0（2026-12-27 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，重编 `creo_worker.exe`）。交付 `BUG-380`–`BUG-386` 运动眼镜 IR 直通与预览反馈修复：`trim_surface` C1 `surface_bodies`/存活片解析与草图帘面直裁、NURBS `knots` 优先（BUG-380），`mirror_body` `combine`/cut 别名账本追踪与独立对称 `thicken` 确定性重放（BUG-381），`thicken` 单侧/总壁厚口径与 `crosscad-package/1` 原生阶段串行配方及手册勘误（BUG-382~BUG-384），`combine` cut 标签误告警消除与 compact GAP `message` 保留（BUG-385），JPEG `fit_scope` 实体紧包络取景与草图/曲线隐藏恢复（BUG-386）。Creo 10 实机 5/5 场景通过且保存重载核验通过，服务声明保持 `"L2"`。见[版本说明](../release-notes/RELEASE_NOTES_0.128.0.md)与[发布记录](../validation/RELEASE-0.128.0.md)。

此前的 0.127.0（2026-12-27 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇；合入 `FEAT-257` 含 `native/ir_source_assembly.cpp` 1 行惯量导出并已重编 `creo_worker.exe`）。交付 `DEV-144`、`BUG-379` 与 `FEAT-257` Creo 侧补证子项：升锁 `crosscad-ir@v1.2.0`、零豁免执行 Profile `1.2.0` 冻结 `surface_cut`/`var_fillet` 契约、缺省 `box` 基准面统一为 `front`（`+Z`）、修正手写夹具出处与解析基准，Creo 10 实机 **7/7** 目标（BR-03 `N1~N4`、`surface_cut_var_fillet.json` 与 2 套 `catia -> creo` 交接包）全部 `PASS_CORE_STRICT`（6/6 非空指标、`final_reload`），服务声明保持 `"L2"`。见[版本说明](../release-notes/RELEASE_NOTES_0.127.0.md)与[发布记录](../validation/RELEASE-0.127.0.md)。

此前的 0.126.0（2026-12-27 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，重编 `creo_worker.exe`）。交付 `FEAT-260`、`FEAT-261` 与 `BUG-373`–`BUG-378` 运动眼镜 CrossCAD IR 反馈快赢包：C1 新增开放 `line`/`arc` 截面 `surface_sweep` 与受限 `mirror_body`（C1 **35/38**），并完善裁剪目标诊断、`surface_trim` 面组 `kind='quilt'` 镜像预检指引、`sweep.profile` 报错提示、裁剪回执加性字段与 Skill 基线版本门禁；同时合并已发布的 `0.125.1`（`DEV-143`）与 `0.125.0`（CrossCAD-IR M3）。见[版本说明](../release-notes/RELEASE_NOTES_0.126.0.md)与[发布记录](../validation/RELEASE-0.126.0.md)。

当前版本为 0.125.1（2026-12-27 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，无需重编 `creo_worker.exe`）。`DEV-143` 将 README 的三件单零件示例换成按零件分色的 Creo 实机装配图，源码包同步收录三张原图。见[版本说明](../release-notes/RELEASE_NOTES_0.125.1.md)与[发布记录](../validation/RELEASE-0.125.1.md)。

此前的 0.125.0（2026-12-27 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置工程配方 15 篇，无需重编 `creo_worker.exe`）。CrossCAD-IR M3（`CR-09`、`CR-08`）支持 CATIA 来源方向解析和点轴通孔，新增 L3 证据生成器。Creo 10 实机 7 个夹具均通过保存重载和六项几何比较。服务声明保持 L2。见[版本说明](../release-notes/RELEASE_NOTES_0.125.0.md)与[发布记录](../validation/RELEASE-0.125.0.md)。

此前的 0.124.0（2026-12-27 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置配方 15 篇，纯 Python / 文档 / 测试变更，无需重编 `creo_worker.exe`）。完成 CrossCAD-IR 阶段二（M2 Profile `1.2` 批：`CR-05` 全面拉齐 `crosscad-ir/1.2` `MISSING_EXTRUDE_DIRECTION_BASIS` 与 `TOPOLOGY_INDEX_IN_EXCHANGE` 规则并对拍 36/36 零偏差、`CR-03` 落地 `extensions_used`/`extensions_required` 完整离线处理与告警、`CR-04` 实现导出器按需扩展声明与写盘前 `crosscad_ir.validate()` 强制自检及默认 `1.0` 闸门、`CR-07` 在 `creo_server_info` 新增 `crosscad` L2 能力声明）。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.124.0.md)与[发布记录](../validation/RELEASE-0.124.0.md)。

此前的 0.123.0（2026-12-27 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置配方 15 篇，纯 Python / 文档 / Skill / CI 变更，无需重编 `creo_worker.exe`）。接入跨软件规范唯一事实源 `wudahua/CrossCAD-IR@v1.1.2`（MIT）完成 M1 改造（`CR-01` 文档重定向与 `check_doc_drift.py` 对齐门禁、`CR-02` `crosscad_ir.validate()` 双阶段接入与 `tools/crosscad_parity_check.py` 32/32 零偏差对拍、`CR-06` 离线 `conformance-adapter` L1 9/9 + L2 7/7 CI 门禁、`AG-01` 规则），并合并 `FEAT-257` 离线互操作加固（C00–C05 显式布尔重载与作业/修订强绑定、断线连续 `running` 防重提、选区独立重开截面测量、双向 `interior_point`/方向统一、`run_analysis_file` 整装单文件入口与 K01–K02 开发 Skill 更新）。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.123.0.md)与[发布记录](../validation/RELEASE-0.123.0.md)。

此前的 0.122.0（2026-12-27 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置配方 15 篇，重编 `creo_worker.exe`）。交付 `FEAT-259`（PS5 第一梯队自由曲面与片体编辑原生能力：`surface_extend`、`delete_body`、`delete_quilt`、`extrude(mode="surface")` 拔模与 `depth2_type="blind"/"to_surface"`、解除 `BUG-115` 同计划修剪链路限制，固化 `surface_boundary_fill` Creo 10 探针边界，并升级 CrossCAD Profile `1.2.0`［38 词表、C1 34/38、级联 `trim_surface`、`surface_cut`、`var_fillet`］，Creo 10 实机 `test_v0122_surface_tier1_live.py` 7/7 全通过）。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.122.0.md)与[发布记录](../validation/RELEASE-0.122.0.md)。

此前的 0.121.0（2026-12-26 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，内置配方 15 篇，纯 Python / Skill / 配方 / 文档变更，无需重编 `creo_worker.exe`）。交付 `FEAT-257` 阶段 4B 参数联动扩展（双侧拉伸 `depth`/`depth2`、圆角/倒角 `radius`/`distance`/`distance2`/`angle` 与消费角柱面回退校验、线性/圆周阵列 `count`/`spacing`/`angle` 与拓扑核验、草图显式驱动尺寸 `FEAT-235` 确定性同步与重放，Creo 10 实机 `test_v0121_feat257_param_edit_live.py` 4/4 全通过且恢复误差均为 `0.0 mm³`；保留独立机器 B / SW 消费端跨端复核余项）与 `FEAT-258`（`sheetmetal_flange` 嵌套 `nested_fields` 展开、180° 闭合卷边实体等效配方 `sheetmetal_closed_hem` 及 Creo 10 全量 56/56 公开 MCP 黑盒回归 `run_id=e21456`、`320.578s`）。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.121.0.md)与[发布记录](../validation/RELEASE-0.121.0.md)。

此前的 0.120.1（2026-12-26 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，纯 Python / Skill / 文档变更，无需重编 `creo_worker.exe`）。交付 `BUG-371`（Q-04：`creo_execute_ir` `compact`/`summary`/`poll` 离线拒收错误聚合压缩与 `*.ir_skeleton.json` 骨架启发式识别，553 条错误样本回执 3,326 B）与 `BUG-372`（Q-05：`recipes/index.json` 过期摘要修正、`SKILL.md`/`crosscad_interop.md`/`CAPABILITY_MATRIX.md` 对齐至 `0.120.1`、`compact` 工具面更新检查提示修复、`tools/check_doc_drift.py` 防回归守卫及已合入旧分支/worktree 清理）。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.120.1.md)与[发布记录](../validation/RELEASE-0.120.1.md)。

此前的 0.120.0（2026-12-26 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-369`（已关闭）与 `FEAT-257` 工业件实机子项：完成 3 项 C++ 原生缺口（多环/交叠 `region_anchors`、纯曲面 `quilts[]` 基准直出、异步回执自带 `inertia`）、临时副本 `ProPatternElemtreeCreate`（不污染源件）+ 顶点质心/轴引用阵列推断、`analysis_doc.py` 局部孔检查误报修复，并通过 Creo 10.0.0.0 挖掘机履带底盘 5/5 零件 `geometry_verified` 与单文件 6 文档 `exc_undercarriage_asm` 79/79 实例重开位姿验收（零手改 JSON、零 SW 调用）。[版本说明](../release-notes/RELEASE_NOTES_0.120.0.md) · [发布记录](../validation/RELEASE-0.120.0.md)

此前的 0.119.0（2026-12-26 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，纯 Python / Skill / 文档与测试变更，无需重编 `creo_worker.exe`）。交付 `BUG-369`、`FEAT-257` 的 `PLAN.md` V2 阶段 3B/4B/4C 严格闭环与阶段 2 实机子项、2026-12-26 手动伸缩梯反馈修复（`dry_run=true`、`replace_if_exists=true`、`unavailable_exact_match`、钣金尾随切除、圆边倒角、`revolve` 轴自动闭合、`up_to_surface` 基准面停止面自动生成、装配 CG 审计、`plan-assembly`）及 `channel.py` Windows 锁退避重试。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.119.0.md)与[发布记录](../validation/RELEASE-0.119.0.md)。

此前的 0.118.0（2026-12-26 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-369`、`FEAT-257` 的阶段 1B/2/3/4 C++ 原生与 Creo 10 实机子项并闭环归档 `BUG-370`（`export_ir_source` `1.2.0` 原生系统轴/草图引用/历史态优先采样/`up_to_surface`/`full_round`/`mirror`，修复 `analysis_doc.py` 大小写子件查找与 `assembly_map.py` `source.doc_key` 支持，Creo 10 实机 5/5 场景通过）。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.118.0.md)与[发布记录](../validation/RELEASE-0.118.0.md)。

此前的 0.117.0（2026-12-25 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，纯 Python/文档变更，无需重编 `creo_worker.exe`）。交付 `BUG-369`、`BUG-370`、`FEAT-257` 的离线纯 Python 子项（逆向导出核心保真与残图硬阻断、钣金/曲面合法面内旋转 XY 帧与元数据自洽兼容、`creo-analysis/1` 单文件分析信封与读取隔离及 CLI 子命令，保持默认 `compact=20`）。[版本说明](../release-notes/RELEASE_NOTES_0.117.0.md) · [发布记录](../validation/RELEASE-0.117.0.md)

此前的 0.116.0（2026-12-25 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，纯 Python/Skill/文档变更，无需重编 `creo_worker.exe`）。交付 `BUG-366`–`BUG-368`、`FEAT-254`–`FEAT-256`（火星车结构原型 IR 反馈修复：居中圆/同心圆环 `sweep` 省略 `profile_frame`、SW 外偏移面翻转帧保留与顶层 `warnings` 提升、嵌套子装配干涉叶级标识与 `compact`/`poll` `native_bundle` 不完整告警、`creo_execute_ir` `response_detail="summary"|"poll"` 与可选 `infer_missing_datum_frames`、`helix.reverse` 与自定义截面螺旋扫掠、`creo-modeling` 手册同步）。[版本说明](../release-notes/RELEASE_NOTES_0.116.0.md) · [发布记录](../validation/RELEASE-0.116.0.md)

此前的 0.115.0（2026-12-25 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，纯 Python/Skill/文档变更，无需重编 `creo_worker.exe`）。交付 `BUG-362`–`BUG-365`、`FEAT-250`–`FEAT-253`（挖掘机履带底盘 `Out_IR` 反馈修复：实体 `revolve` 中心线注入顺序修复、区分 `source_cad="creo"`/`extrude_direction_basis="sketch_frame"` 不再误翻 Creo 导出 IR 拉伸方向、`export_ir_source` 完整导出双侧 `through_all_both`/非对称 `depth2`/单侧 `through_all` `reversed` 并支持 `both_sides` 别名、基于 `instr_types` 导出真实 `propagate_tangent` 并合批同特征同半径圆角、纯装配 IR 单条简洁拒收指引、`creo_get_job(detail="summary")` 透出 `native_bundle` 与不完整告警、精简 >20 节点 `creo_execute_ir(response_detail="compact")` 排队回执与 `detail="poll"` 默认省略 `step_verifications`，并同步 `creo-modeling` 手册至 `0.115.0`）。[版本说明](../release-notes/RELEASE_NOTES_0.115.0.md) · [发布记录](../validation/RELEASE-0.115.0.md)

此前的 0.114.0（2026-12-25 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，纯 Python/Skill/文档变更，无需重编 `creo_worker.exe`）。交付 `BUG-359`–`BUG-361`、`FEAT-247`–`FEAT-249`（火星车结构原型反馈修复：`native_bundle` 递归子装配闭包与 `summary` 告警、跨作业 `helical_sweep` `_c0.._cN`/`_s0.._sN` 逻辑父标签展开、compact 模式 `memory` 基线与回滚特征数不匹配指引、共面多段 `sketch_3d` 降级为 2D 解析平面草图、`CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED` 告警、`creo_capabilities` 精确草图实体紧凑回执与 `creo-modeling` 手册同步）。[版本说明](../release-notes/RELEASE_NOTES_0.114.0.md) · [发布记录](../validation/RELEASE-0.114.0.md)

此前的 0.113.0（2026-12-25 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-356`–`BUG-358`、`FEAT-244`–`FEAT-246`（挖掘机履带底盘反馈修复：`memory` 模型 `dry_run` 与后续改模、`round` `deduplicate_same_circle=false` 与 `PRO_CURVCOLL_TAN_INSTR`、`FRAME_REF_CONFLICT` 与 `circular_pattern` 圆角 GAP、原生 `round.conic_rho` 与 CrossCAD C1 `full_round`/`conic_rho`/单主体 `mirror.bodies`、`mirror(linear_pattern)`、`creo_execute_ir(model_name)`、基准单复数别名与 `creo-modeling` 手册同步）。[版本说明](../release-notes/RELEASE_NOTES_0.113.0.md) · [发布记录](../validation/RELEASE-0.113.0.md)

此前的 0.112.3（2026-12-25 PATCH，纯 Python 变更，无需重编 `creo_worker.exe`）。基于 SW 2026（`v0.26.11`）↔ Creo 10 双向/双跳总联调，修复 `BUG-353`（`helix.defined_by` 兼容 SW 规范枚举与 `curve_pattern` 读取 `end`）、`BUG-354`（`PRO_FEAT_DATUM_SURF` 反向导出真实 Creo 10 `sheet_metal`/`surface_fill`）与 `BUG-355`（`FEAT-235` 设计意图导出补齐 `entity_index1`/`entity_index2`/`entity_index`）。[版本说明](../release-notes/RELEASE_NOTES_0.112.3.md) · [发布记录](../validation/RELEASE-0.112.3.md)

此前的 0.112.2（2026-12-25 PATCH，纯 Python/门禁/测试变更）。修复外部核验反馈的 `BUG-351`（补齐 `RELEASING.md` 与 `docs/seed_package.json` 版本入口硬校验，覆盖发版前/打包/ZIP/`--post-release` 回填）与 `BUG-352`（`test_crosscad_p5_b1_live.py` 缺失外部研究夹具时清晰 `unittest.SkipTest`）。[版本说明](../release-notes/RELEASE_NOTES_0.112.2.md) · [发布记录](../validation/RELEASE-0.112.2.md)

此前的 0.112.1（2026-12-25 PATCH，无 C++ 原生源码变更）。完成文档残留收口、核心新 op 参考语法补齐、已合入旧分支/worktree 清理，以及 Creo 10 常驻回调 DLL 实机闭环验证 `FEAT-101`（`resident_panel` 多边界混合、曲率测量、`thicken` 实体化与 `Probbl.h` G2/Creo 10 `Extract=-18` Fail-Closed 边界）。[版本说明](../release-notes/RELEASE_NOTES_0.112.1.md) · [发布记录](../validation/RELEASE-0.112.1.md)

此前的 0.112.0（2026-12-25 MINOR，无 C++ 原生变更）。完成 Phase 4 架构治理与台账收官，交付 `FEAT-021`（受控取消与通道恢复）、`FEAT-236`（D19 `creo-ir/1.0` 退场）并评估结项 `FEAT-181`，Creo 10 全量 56/56 黑盒通过。[版本说明](../release-notes/RELEASE_NOTES_0.112.0.md) · [发布记录](../validation/RELEASE-0.112.0.md)

此前的 0.111.0（2026-12-25 MINOR，重编 `creo_worker.exe`）。完成 Phase 3 工程域深化，交付 `FEAT-040`（变半径圆角）、`FEAT-013`（工程图剖视/局部放大/自动 BOM）、`FEAT-124`（大装配同源快照复用）、`FEAT-119`（钣金角部让空）并固化 `FEAT-123`/`FEAT-032` SDK 边界。[版本说明](../release-notes/RELEASE_NOTES_0.111.0.md) · [发布记录](../validation/RELEASE-0.111.0.md)

此前的 0.110.0（2026-12-25 MINOR，重编 `creo_worker.exe`）。完成 Phase 2 核心建模突破，交付 `FEAT-114`、`FEAT-098`、`FEAT-094` 与 `FEAT-101` 首期 `tangent` `stretch∈(0,5]`。[版本说明](../release-notes/RELEASE_NOTES_0.110.0.md) · [发布记录](../validation/RELEASE-0.110.0.md)

此前的 0.109.0（2026-12-24 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。完成 Phase 1 待完善能力计划，交付 `BUG-165`、`FEAT-234`、`FEAT-235` 与 Profile 1.1.0 收口：多实体 B 样条共享顶点合并与刚体收敛恢复；24 件 MechDog 整机装配实机压测与热守护 `reconcile` 状态机修复；Creo→SW 草图设计意图导出（`sketch.constraints[]`/`sketch.dimensions[]`/`sketch_mode`）；C1 新增 `helix` 与 `curve_pattern` 达 32/36 并补齐 `surface_revolve`/`sheet_metal`/`surface_fill` 反向导出。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.109.0.md)与[发布记录](../validation/RELEASE-0.109.0.md)。

此前的 0.108.0（2026-12-24 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。基于差速器齿轮箱与运动太阳镜两份 `0.107.0` 实机建模反馈，交付 `BUG-348`、`BUG-349`、`BUG-350`、`FEAT-243`：修复 CrossCAD C1 多体映射、`.analysis.json` 信封/`0.8.0-draft`/`spline.order`/周期样条兼容及大批量圆角顺序容错；统一 `surface_trim` 草图预展开与 `creo_capabilities` 精确跨类回退；修复原生 `datum_plane.name`、`geometry_selector` 样条兜底、`sweep.trajectory_start` 冲突诊断与 JPEG 递归隐藏草图曲线；新增同源 Skill 分发与安全启动自动同步器，同步升级 `creo-modeling` 手册至 `0.108.0`。版本说明与证据见[版本说明](../release-notes/RELEASE_NOTES_0.108.0.md)与[发布记录](../validation/RELEASE-0.108.0.md)。

此前的 0.107.0（2026-12-24 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `FEAT-231`、`FEAT-232`、`FEAT-233`：SolidWorks ↔ Creo 跨内核特征级互转 P5 三合一能力扩展，C1 自动编译节点由 20/32 扩至 30/36（Profile 1.1.0，兼容 Profile 1.0.0），纳入钣金常规直通（`sheet_metal`/`sketched_bend`/`edge_flange`）与空间/自由曲面统一编译（`surface_exchange.py`），并通过 SW 2026（`v0.26.0`）↔ Creo 10 跨端实机总联调与兼容修补。[版本说明](../release-notes/RELEASE_NOTES_0.107.0.md) · [发布记录](../validation/RELEASE-0.107.0.md)

此前的 0.106.1（2026-12-24 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-346`、`BUG-347`：`bspline_periodic.py` 修复周期闭合 `b_spline` 带 `weights` 时未周期扩展权重导致的 `IndexError`（补充长度/有限正数校验与回归用例）；`native/preview.h` 在 JPEG 导出/预览隐藏 `PRO_AXIS` 前先调用 `ProModelitemIsHidden`，避免出图恢复时误打开用户原本已隐藏的基准轴。[版本说明](../release-notes/RELEASE_NOTES_0.106.1.md) · [发布记录](../validation/RELEASE-0.106.1.md)

此前的 0.106.0（2026-12-24 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-341`–`BUG-345`、`FEAT-240`–`FEAT-242`：修复 `thicken(new_body=true)` 静默并入当前体（改创建前新建激活体 + 落体校验 + 空体清理，`redefine_solidify_body` 明确拒绝 thicken）、周期 `b_spline` 原生精确转夹持与 `creo_capabilities` 实体关键字检索、草图面积假漂移与位移/自配对噪声、`surface_trim` 草图帘面工具、`sweep` 起点核验与快速失败诊断、JPEG 导出基准轴栅格期隐藏并恢复、compact 面积/体标识 essential 字段与失败上下文回显，修正 recipe `reference`/`profile`/`side` 字段与建模手册。[版本说明](../release-notes/RELEASE_NOTES_0.106.0.md) · [发布记录](../validation/RELEASE-0.106.0.md)

此前的 0.105.0（2026-12-24 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，无 C++ 原生变更）。交付 `FEAT-229`、`FEAT-230`、`FEAT-237`–`FEAT-239`：C1 自动编译纳入受限 `loft`/`sweep`（20/32 节点），21 件 Core 实机 20/21 `geometry_equivalent`。[版本说明](../release-notes/RELEASE_NOTES_0.105.0.md)

此前的 0.104.0（2026-12-23 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `FEAT-228`：SolidWorks ↔ Creo 双向特征级互转（M1–M7 + P2 对齐 SW `v0.17.4` + P3 SW 2026 ↔ Creo 10 实机联调）。新增 MechDog Exchange Profile `1.0.0`（双 `schema_version` 白名单 `crosscad-ir/1.0` / `0.8.0-mechdog-draft`、32 节点词表为 SW `v0.17.4` 49 词表的子集并显式声明 17 个扩展节点）、C1 18 Core 零件节点离线确定性编译与失败关闭 GAP 拒收、原生只读 plan op `export_ir_source` 与 `normalize_creo_ir_source`（含 Mode B 外部基线对比）、`compile_assembly_fixed` + `compile_assembly_mates` 四阶段装配管线、几何基线对比与跨内核噪声底标定 `calibrated_sw2026_creo10` 冻结严格容差、`creo-ir/1.0` 弃用警告按 D19 保留，以及纯 MIT 离线 CI、R9/R12 门禁与 `creo-modeling` `crosscad_interop.md` 手册。版本说明与实机/门禁证据见[版本说明](../release-notes/RELEASE_NOTES_0.104.0.md)与[发布记录](../validation/RELEASE-0.104.0.md)。

此前的 0.103.0（2026-12-22 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-339`、`BUG-340`、`FEAT-224`、`FEAT-225`、`FEAT-226`、`FEAT-227`：基于蜂鸟翅膀扑动机（8 零件 + 23 组件总装）两份 `0.102.0` 实机建模反馈，修复倾斜解析平面含大半径/相切圆弧链草图因未先钉住坐标系原点导致 `ProSectionSolveRigid` 退化漂移 0.157 mm（实测降至 `1.97e-13 mm`）、修复只读 `dry_run` 失败 `recovery_guidance` 误报锁定保护、新增 `body_counts.connected_lumps` 与 `extrude(mode="add")` 孤立不连通实体块检测告警、新增装配 `component_constraints` `lock`/`fixed` 语义别名、新增 `creo_export_model(response_detail="summary")` 与 `creo_inspect_model(include_summary=false)` 且游标解耦 `fields`，同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.103.0.md) · [发布记录](../validation/RELEASE-0.103.0.md)

此前的 0.102.0（2026-12-22 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-337`、`FEAT-220`、`BUG-338`、`FEAT-221`、`FEAT-222`、`FEAT-223`：基于简易机械爪夹具（11 零件 + 25 实例总装）在 `0.101.0` 上的端到端 TXT-only 实机建模反馈，修复 `sweep` `profile_frame_alignment.applied=false` 静默错位（改为快速失败回滚并输出实际 `section_frame` 与 `trajectory_reversed`）、新增 `creo_new_assembly(replace_if_exists=true)` 与 `creo_regenerate(reload_components=true, rebind_by_name=true)`/`component_source_overrides` 原地重绑刷新装配组件源、修复 `probe_points` compact 丢失并扩展至装配体根坐标系跨组件探点、扩展 `full_round` 支持 `edge_filter`/孪生边自动配对/多组 `references[]`，同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.102.0.md) · [发布记录](../validation/RELEASE-0.102.0.md)

此前的 0.101.0（2026-12-22 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `FEAT-217`、`BUG-336`、`FEAT-218`、`FEAT-219`：基于履带（节距 86 mm / 63 节 / 30 站 90 块胎面凸台）在 `0.100.0` 上的端到端 TXT-only 实机建模反馈，增强 `curve_array_extrude`（2000 点上限、不重叠切除默认单草图批处理 `batch_mode`、径向法向平面阵列 `plane_mode="radial"` 与周期多站型 `station_profiles`）、补齐 `probe_points` 世界坐标区间与口径说明、精简 `creo_capabilities` 精确 op 匹配输出并澄清 `execute_plan` 25 s 排队回执层级，同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.101.0.md) · [发布记录](../validation/RELEASE-0.101.0.md)

此前的 0.100.0（2026-12-22 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-333`、`BUG-334`、`BUG-335`、`FEAT-215`、`FEAT-216`：基于四旋翼无人机（TXT v1.4，11 零件 + 24 实例总装）在 `0.99.0` 上的端到端 TXT-only 实机建模反馈，新增大半径凹圆角退化重叠拦截与切槽/STL 连锁诊断、修复 `body_pattern` 多实例 `flex_move` 面数翻倍、收紧孪生边 `degenerate_full_round` 5 µm 容差、补齐 `edge_filter` 长度容差回执/报错示例/`creo_capabilities` 关键字分页，并同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.100.0.md) · [发布记录](../validation/RELEASE-0.100.0.md)

此前的 0.99.0（2026-12-21 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-332`、`FEAT-212`、`FEAT-213`、`FEAT-214`：基于火星车结构原型（TXT v1.5，17 零件 + 4 装配）在 `0.98.0` 上的端到端 TXT-only 实机建模反馈，修复 `edge_filter` 邻面类型多重集匹配、样条边 `near_point_mm` 测距、`closest`+`propagate_tangent_chain` 顺序与双圆柱接缝 G1 传播，打通 T PIPE R3 相贯圆角并新增 `round.propagate="chain"` 与 `open_tangent_chain_detected` 失败摘要；新增装配 `obb_corners_bounding_box_mm` 跨 CAD 包络对账口径与 `fixed_with_constraints`/`preserve_fixed_pose` 非求解配合记录，并同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.99.0.md) · [发布记录](../validation/RELEASE-0.99.0.md)

此前的 0.98.0（2026-12-21 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-331`、`FEAT-210`、`FEAT-211`：基于简易单级齿轮泵（TXT v5，11 零件 + 18 组件总装）在 `0.97.0` 上的端到端 TXT-only 实机建模反馈，修复内联 `creo_execute_plan` 静默丢弃 `extrude.start_offset` 缺陷，新增 `edge_filter.propagate_tangent_chain` G1 相切链自动传播与 `round dry_run` `open_tangent_chain` 缺口预警，并同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.98.0.md) · [发布记录](../validation/RELEASE-0.98.0.md)

此前的 0.97.0（2026-12-21 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `DEV-142`：仓库瘦身与 AI 研发工程治理（滚动裁剪历史发布记录与 134 个无引用旧实机脚本、按域拆分 `REFERENCE_SYNTAX.md`、统一 `src/creo_mechdog/recipes/` 单一数据源、新增 `.ignore` 与 `tools/check_doc_drift.py`、拆分 4 个贴线 C++ TU 与 4 个 2,000+ 行 Python 热点模块、`NATIVE_TUS`/`_SOURCE_NAMES` 自动发现、浓缩 6 份历史验证 JSON）。[版本说明](../release-notes/RELEASE_NOTES_0.97.0.md) · [发布记录](../validation/RELEASE-0.97.0.md)

此前的 0.96.1（2026-12-21 PATCH，公开工具 130 / 默认 compact 20，内置种子 12 枚，无 C++ 原生变更）。交付 `BUG-330`、`FEAT-208`、`FEAT-209`：基于火星车结构原型（TXT v1.5，17 零件 + 4 装配）在 `0.96.0` 上的端到端 TXT-only 实机建模反馈，修复 `helical_sweep(frame_mode="constant_normal_follow_axis")` 实体/切除多段内部接缝共面再生失败并输出 `profile_frame_base_*`/`profile_frame_source`/`segment_overlap_mm` 回执，在 `creo_capabilities` 补齐高频嵌套字段最小合法示例，并同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.96.1.md) · [发布记录](../validation/RELEASE-0.96.1.md)

此前的 0.96.0（2026-12-20 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `BUG-328`–`BUG-329`、`FEAT-205`–`FEAT-207`：基于火星车结构原型（TXT v1.5，17 零件 + 4 装配）在 `0.95.0` 上的端到端实机建模反馈，新增 `helical_sweep(frame_mode="constant_normal_follow_axis", twist_segments=...)` 随螺旋绕轴旋转扫掠、`helical_sweep.start_direction` 与局部基/起终点回执、打通同计划 `mirror` 展开 `helical_sweep` 及其 `axis_pattern` 并更新过期报错文案、首特征 `sweep` 自动清理 `without_material` 孤立空体，并同步更新 `creo-modeling` 手册。[版本说明](../release-notes/RELEASE_NOTES_0.96.0.md) · [发布记录](../validation/RELEASE-0.96.0.md)

更早版本（`0.95.0` 及以前）的版本说明、交付快照、验收记录与已结项工作卡已随 `DEV-142` 滚动裁剪出工作区主干，完整历史保留在 Git 标签 `archive/pre-docs-cleanup-v0.96.1`（更早保留在 `archive/pre-feature-ledger-v0.87.1`、`archive/pre-docs-cleanup-v0.82.1` 与 `archive/pre-docs-cleanup-v0.60.1`）及对应版本的 GitHub Release。

## 发布门槛

1. 明确本版条目、验收范围及未完成项；完成条目链接本次证据。记录受测提交和源码指纹，工作区有修改时不得仅用提交号代表源码。
2. 运行 `tools/dev_check.py`，检查所有适用单元回归。存量风格基线需显式说明，不宣称全库严格格式通过。
3. 在本机 Windows x64 / Creo 12.4.0.0 / 匹配 SDK 和编译器环境运行原生发布回归。根据改动影响选择当前和历史套件，逐项记录命令、几何断言、参数编辑、保存擦除重载与适用回滚结果。完整回归未执行时列出具体未测模块，不把旧版本通过数改标为本版通过数。
4. 核对工具列表与 `capabilities.py`、`creo_capabilities` compact/full 的支持摘要、32 KiB 分页预算、文档、版本、种子数、种子指纹及兼容矩阵。本地 `release_status` 应符合 `version.py` 的候选后缀，完整覆盖声明与远端 `update.is_prerelease` 分开核对。新增单位相关接口应列出毫米、英寸、混合和未知单位证据，保留实际单位名、换算、原始查询码；未知为 null，不把未执行查询填成成功。按用户 2026-10-15 要求，Creo 10 独立复测和双版本验收不作为发布门槛；其他环境收到具体反馈后再登记跟进。Creo 9 与匹配 Toolkit 9 已按 2026-10-16 决定纳入支持/要求范围，BUG-033 编译探测修复已实现；本机无 Creo 9 SDK，实机编译与运行时均未验收；发布说明须如实标注该状态。已有不同版本的测试事实分别保留，不跨环境外推通过。
5. 使用 `tools/package.py` 与 `tools/package_seeds.py` 制作源码和种子附件；检查分发白名单、第三方许可、配置模板、开发配置、种子及 SHA256。两个打包脚本各自在 ZIP 同目录生成 `<zip>.sha256`（内容为 `<完整 SHA256>  <文件名>` 一行），该文件是发布附件的一部分，不是本地临时产物。种子附件与源码包必须成对发布，顺序固定：先用 `tools/package_seeds.py --output <new-seed.zip>` 确定性构建种子包，把实测 SHA256 显式回填到 `docs/seed_package.json` 的 `seed_archive_sha256`（同时写 `compatible_server_version`），再重建一次确认哈希不变，最后用 `tools/package.py --seed-archive <new-seed.zip> --output <new-source.zip>` 制作源码包。**DEV-061 起 `tools/package_seeds.py` 构包后默认校验 `docs/seed_package.json`**：未回填或版本不符时保留归档、打印应回填的摘要并以非零退出（`--allow-record-mismatch` 只能用于准备回填，不得用于发布）；`tests/unit/test_seed_record_gate.py` 也在单元阶段守同一件事。`tools/package.py` 的 `--seed-archive` 是必填项：缺参、摘要不符、版本不符、两份种子清单不一致或 README 当前版本段滞后都在写出任何源码包或 stage 文件之前失败（exit 非零）。旧调用不静默猜选父目录 ZIP，须补该显式参数；从新目录解压并运行适用检查，随后在具备 SDK 的环境验收安装和建模。**DEV-075 起把「官方 `source.zip` 解压后跑全量单测」作为独立门禁**：解压目录没有 `.git/`，`local_provenance()` 等工作树来源记录允许降级为目录遍历并标记 `git_unavailable`，但测试结论必须与 git 工作树结果分开记录，不能用工作树的通过数代替源码包结论。运行方式（0.53.0 复盘，DEV-075）：新建独立 venv 后**必须在解压根目录内**执行 `python -m pip install -r requirements-dev.txt`——该文件的 `-e .` 按当前目录解析，在仓库根目录执行会把 editable 装到主检出；安装后先核对 `python -c "import creo_mechdog; print(creo_mechdog.__file__)"` 位于解压目录，再运行 `python tools/test_unit.py`。不得直接用仓库 `.venv` 跑解压树：其 editable 指向主检出，`require_entry_checkout` 会按设计拒绝（表现为大量导入失败），属于运行方式错误，不是源码包缺陷。
6. 核对实际验收源码与本次变更对应的 `main` 提交一致，从该提交建立版本标签并发布 GitHub Release，附版本说明、验收摘要、环境与范围限制。核对附件及校验和，并回填 Release 链接。发布平台标记 Pre-release 与项目成熟度一致。
7. **Release body 必须直接列出源码包与种子包的文件名及完整 SHA256，Release 附件必须固定为四个文件**（DEV-045：0.4.1～0.4.3 的好做法在 0.4.4 漏写，升级者只能去主干 `docs/validation/RELEASE-*.md` 另找一步；DEV-045/C01：0.11.7 与 0.12.0 只上传两个 ZIP，漏传两个 `.zip.sha256` sidecar）。四个附件是 `MCP_CREO_MechDog-<版本>-source.zip`、同名的 `.zip.sha256`、`MCP_CREO_MechDog-<版本>-seed-library.zip` 与同名的 `.zip.sha256`；sidecar 由打包脚本生成，文件名必须是 `<zip 文件名>.sha256`。上传命令须逐个列出四个文件，例如 `gh release create v<版本> <source.zip> <source.zip.sha256> <seed-library.zip> <seed-library.zip.sha256> --title ... --notes-file ...`；不要用 `*.zip` 通配代替清单（通配会漏掉 sidecar）。发布后用 `gh release view <tag> --json assets` 或 `tools/check_release_assets.py --tag <tag>` 核对远端恰有这四个附件、两个 sidecar 的哈希与对应远端 ZIP 摘要一致，再报告交付完成；核对结果写入发布记录。已发布 Release 与附件保持原样，不回填旧版本。**Release body 中只能出现两个 ZIP 的 SHA256（DEV-097）**：`tools/check_release_assets.py` 的 body 自证会把 body 里每个 64 位十六进制值与 sidecar 比对，证据 JSON 等非附件摘要写进 body 即判失败。版本说明若带证据摘要，发布时另组 body（`build/release-<版本>/release-body.md`：版本说明正文去掉非附件摘要 + `## 附件与 SHA256` 四条），把证据摘要改为指向仓库 `docs/validation/RELEASE-<版本>.md`，再以 `--notes-file` 上传；仓库内版本说明不受此限。
8. 文档与状态一致性核对（DEV-140 轻量化门槛）：保持四道核心安全门禁——`version.py`、版本说明/发布记录、`docs/releases/<version>.json` 交付集合、`BACKLOG.md`/`BACKLOG_COMPLETED.md` 条目存在性以及全量单测报告与源码包解压 golden 冒烟一致。**不再强制要求独立 `docs/work-items/<ID>.md` 文件、卡片前 12 行状态对齐与 `主台账` 单元格字面复制**，也不要求 WorkBuddy 人工黑盒或 Creo 9/12.4 跨版本对照。日常小问题直接在 `BACKLOG.md` 对应功能域登记并在 `RELEASE-*.md` 列出 ID 即可；已发布的交付 ID 移入 `BACKLOG_COMPLETED.md`（含历史批次归档行）后继续视为有效来源。`tools/check_backlog_counts.py` 只自检台账声明/功能域表计数一致。
9. 相对上一正式包的身份核对：以最近一个已发布版本的正式源码包为基准，比较 `native/third_party/**` 原字节（至少含 `json.hpp` 与第三方许可）、回调指纹（沿用 `sha256-repo-lf-v1` 的 CRLF→LF 归一化算法，不因比较而改算法）、DLL 身份（loader／callback／worker 的 SHA256）与注册路径（`protk.dat`、实际注册表项及安装目录）。哈希相同只说明字节未变；内容确有变更时，按实际影响说明是否需要重新注册、迁移或重启，不以"所有哈希必须永远相同"阻止合理更新。本项同样为人工核对，不新增发布工具，不把外部报告中的字节数当作本机受测指纹。

### DEV-072：逐 ID 回填与发布后证据

第 8 步沿用人工清单，但必须逐行填值，不能仅写“文档已同步”。对本版涉及的每个 ID，读取主台账该行第 3 列（状态）、第 4 列（目标版本）及卡首页的状态/目标版本；在下表记录字面值与开放范围。已交付子项而整卡仍有余项时，主台账写“已交付 <版本> 子项；<具体余项> 未排期”。卡或台账仍把已发布实现写成“未实现/待规划”、已实机范围写成“未实机”，均不通过。候选态与发布后各核一次。

逐 ID 表的现行填写示例见当前版本发布记录（`docs/validation/RELEASE-<当前版本>.md` 的「逐 ID 状态核对」）；早期版本留下的示例表已归档至 Git 历史。

第 7 步的发布后核对必须执行 `python tools/check_release_assets.py --tag v<版本>`；`gh` 不可用或失败时，工具使用 GitHub API 精确 tag 的下载备用路线。自动下载未成功时，人工下载四附件并用 `--dir` 检查，只能记“本地下载目录已校验”，远端发布元数据和 Release body 另行核对。

核对结果写入[唯一发布后核对入口与收尾](#dev-076唯一发布后核对入口与收尾)指定的版本段。PR 和 Release 可引用该段。

发布后标签与同名附件冻结；发现已上传内容不一致时保留原物和已知旧/新摘要、大小、取值方式与时间，并在该版本核对段说明事实和未确认处。修复通过新版本发布；不能删除重传同名附件或移动旧 tag。缺少取值时间的历史 API 摘要，不得推断其必定对应某个替换前包。

### 0.23.1 起：回填前移（DEV-083）

0.22.0 与 0.23.0 都是先打标签、后回填 POSTCHECK，已发布的 `source.zip` 内因此留下准备态记录。从 0.23.1 起按以下顺序执行，任何一步不通过都不得发布：

1. 提交版本、版本说明、发布记录与 POSTCHECK 段。预发布阶段就要写满：版本、范围、验证命令与结果、四个附件名、种子包 SHA256、两份 sidecar 是各自 ZIP 摘要的说明、Release URL 模板。包内不写 `source.zip` 自身 SHA256（ZIP 不能包含自身摘要），也不写打包时还不存在的 Release id/发布时间。**0.23.2 起这三份文档的本地相对链接必须可解析**：门禁同时检查工作树与源码 ZIP 内的同一批链接，外链、纯锚点和站点绝对路径跳过，`..` 逃出包根的链接直接判失败。
2. `tools/package_seeds.py --output <new-seed.zip>` → 把实测摘要回填 `docs/seed_package.json` → 再构建一次确认哈希不变 → `tools/package.py --seed-archive <new-seed.zip> --output <new-source.zip>`。`package.py` 写出源码 ZIP 和 stage 前检查当前源码的发布记录及适用的单测证据，写出后复核四附件及 ZIP 内记录。**DEV-130 起**：ZIP 写出后还会把它解压到临时目录跑 golden 快照类单测（`GOLDEN_SMOKE_MODULES`：compact 工具面/字段分级/结果投影/IR 契约四个快照套件）；**BUG-311 起**扩展为 `CLEAN_TREE_SMOKE_MODULES`（在 4 个 golden 套件基础上纳入 `test_feat113_query_index`），任一失败即门禁红并要求删除 ZIP 重建——0.83.0 的「包内测试基准与代码不同步」与 0.89.0 的「依赖特定磁盘环境的默认耗时断言」不得流入 Release。默认离线单测必须断言确定性机制指标（如读盘/索引解析次数与结果等价），可选的墙钟耗时基准门槛仅通过 `CREO_MCP_ENFORCE_PERF_BENCH=1` 开启（同时尊重 `CREO_MCP_SKIP_PERF_BENCH=1`）。
3. 打标签、发布、逐个上传四个附件；**不重传、不改 tag**。
4. `tools/check_release_assets.py --tag vX.Y.Z` 必须 exit 0；版本 ≥ 0.23.1 时该命令会解压源码包并再次运行记录门禁。Release id 与发布时间只回填到 `main` 的 POSTCHECK，不要求进入已冻结的包。发布并完成回填后，在 `main` 上运行 `tools/check_release_records.py --version X.Y.Z --post-release`（DEV-105），确认 `docs/releases/X.Y.Z.json` 已更新为 `"verified"` 且 `### vX.Y.Z 发布后核对` 已完整写入并推送远端 `main`。
5. 发布说明或发布记录声明全量单测通过时，先运行 `tools/test_unit.py --report <本轮新路径>`，再将同一路径作为 `--unit-report` 传给 `tools/package.py` 和可选预检 `tools/check_release_records.py --version X.Y.Z`。每次尝试使用一个新报告路径；测试中断时报告保持 `running`，重新运行会拒绝覆盖旧报告。门禁核对完成状态、统计、版本、提交和受测源码指纹。常规 `build/unit_test_report.json` 继续提供开发诊断。只校验远端附件时，源码 ZIP 不包含本机报告，仍按包内记录和四附件检查。版本低于 0.23.1 时记录门禁跳过。

### 一键元数据与主检出直发（DEV-154）

从 0.133.0 起，纯 Python 与工程治理版本可直接在**主检出 `main`** 发版，无需再建临时 worktree，也无需手工逐个改十余份版本文件：

- **主检出直发的安全边界**：`local_provenance()` 的 `dirty` 与 `source_fingerprint` 只覆盖 Git 受控文件（与 `check_worktree_clean.py` 默认口径一致），未追踪本地笔记不影响冻结；风格检查 `collect_styles` 同样只统计受控文件并并发跑 Ruff / clang-format（约 7.3s 降至约 1.7s）；流水线 Stage 6 调用 `package.py --tracked-only` 打包，未追踪文件绝不进入源码包。Stage 4 仍拒绝任何受控文件未提交改动，且要求真实 Git 提交。Stage 7 不再重复跑 `package.py` 已对同一 ZIP 字节执行过的 5 套解压冒烟，改为核对 ZIP SHA256 未变并执行 `validate_release_records`。
- **秒级解释器预检**：Stage 2 在剥离 `PYTHONPATH`、加 `-P -E` 的子进程中检查 `creo_mechdog` 位于 `<root>/src` 且 `bridge` 位于 `<root>` 内；若 `.venv` editable 装到了其他 checkout，1 秒内直接报错并给出 `pip install --no-deps -e .` 修复提示，不再白跑全量单测。

标准命令序列（主检出 `main` 上执行）：

1. `python tools/prepare_release.py --version <X.Y.Z> --delivery-ids <ID1,ID2> --summary "<本版摘要>" --item-summary "ID1=<归档摘要>" --commit --run-unit`
   - 自动更新 `version.py`、两份 `seed_manifest.json` 的 `compatible_server_version` 并双构建种子包算出确定性 SHA256 写入 `docs/seed_package.json`；同步 README 标题与当前正式版段、`RELEASING.md` 当前版本段、`SKILL.md` 基线版本；把 `--delivery-ids` 从 `BACKLOG.md` 移入 `BACKLOG_COMPLETED.md` 并重算计数；生成 `docs/releases/<v>.json`、`RELEASE_NOTES_<v>.md`、`RELEASE-<v>.md`（含 `不宣称全量单测通过` 与「发布后执行，当前未验证」准备态字样）和 POSTCHECK `## v<v>` 段。
   - 先跑进程内 `validate_release_records` 与 4 个文档/台账只读门禁，再 `--commit` **仅暂存本次生成的文件清单**提交；`--run-unit` 在该冻结提交上执行 `tools/test_unit.py` 生成正式单机全量报告（不加 `--run-unit` 也可稍后在发布前手工运行 `tools/test_unit.py`）。
2. `git push origin main`：确保远端 `main` 已包含冻结提交。
3. `python tools/release_pipeline.py --version <X.Y.Z>`：主检出直跑 9 阶段。Stage 5 通过 `can_reuse_unit_report` 严格核对报告的 `version`、`commit`、`source_fingerprint`、`dirty`、`run_id` 与 `run_state` 全部匹配且成功时才复用单测报告（只补跑 `dev_check.py --skip-unit`）；任一不匹配自动在流水线内现场跑完整全量检查，绝不跨提交或跨版本复用。
4. `python tools/backfill_release.py --version <X.Y.Z> --commit --push`：要求流水线 Stage 9 `remote_verified=true`，独立核对 `git ls-remote`、Release API digest 与本地四附件 SHA256，默认再跑一次 `tools/check_release_assets.py` 下载核验；回填 `remote_verification="verified"`、发布记录和 POSTCHECK `### v<v> 发布后核对` 小节（本地 `build/unit_test_report.json` 与源码指纹匹配时才写入带计数的全量通过结论，否则如实说明不编造计数），跑 `check_release_records.py --post-release` 等门禁后仅提交这 3 个文件并推送 `main`（若 `origin/main` 有新提交自动 rebase 后再推）。如需发 `[FROM:CREO]` 短卡，加 `--card-out <卡片.md>` 生成 ≤8 行 UTF-8 文件；再加 `--post-card-issue <issue号> --card-repo <owner/repo>` 通过 `gh --body-file` 发送并回读 API 比对正文一致，避免 PowerShell 反引号转义丢字。

### 打包调用迁移（DEV-053 P04 / BUG-089 防复发）

`tools/package.py` 新增必填 `--seed-archive`，源码包不再在缺少种子附件时生成：

| 旧调用 | 新调用 |
| --- | --- |
| `python tools/package.py --output <new-source.zip>` | `python tools/package.py --seed-archive <new-seed.zip> --output <new-source.zip>` |
| `python tools/package.py --output <new-source.zip> --stage <dir>` | `python tools/package.py --seed-archive <new-seed.zip> --output <new-source.zip> --stage <dir>` |

`--seed-archive` 接受本地 ZIP 路径。校验不通过时命令 exit 非零，不创建源码 ZIP、不写 stage 目录，也不回退为警告继续；既有"拒绝覆盖既有输出"和"stage 目录必须为空且与工程分离"的保护保持不变。

## 发布回归记录模板

每个发布候选在 `docs/validation/` 保存可审查摘要，完整机器日志保留在忽略的 `build/`。

```text
版本与条目：
提交、dirty 标志、受测源码指纹：
日期与 Windows/Python/Creo/SDK/MSVC 环境：
命令及结果（单元 / 原生 / 安装 / 源码包）：
原生修改保存重载、参数编辑、回滚证据：
未测模块、失败用例、兼容限制：
源码包及种子包 SHA256（文件名与完整哈希，写入 Release body）：
Release 附件清单（四个：两个 ZIP 及各自的 `.zip.sha256`；逐个记录远端名称与存在性）：
发布候选验收结论：
合入 main 的提交、版本标签及指向：
GitHub Release 链接与发布状态：
远端附件与 SHA256 核对结果（四个附件逐项一致，含 sidecar 内容与对应 ZIP 摘要）：

逐 ID 状态核对（候选态 / 发布后各一次）：
| ID | 技术状态 | 交付版本 | 剩余范围 | 卡首页 | 主台账 | 差异说明 | 版本说明 | 开发入口 | 实际 Release |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

发布说明、发布记录与 POSTCHECK 的本地相对链接核对（0.23.2 起，必须全部可解析；外链与纯锚点跳过，逃出包根的链接直接判失败）：
相对上一正式包核对（上一版本：____）：
| 项目 | 上一版 | 本版 | 结论 / 注册影响 |
| --- | --- | --- | --- |
| native/third_party 原字节（含 json.hpp、第三方许可） | | | |
| 回调指纹（sha256-repo-lf-v1） | | | |
| loader DLL SHA256 | | | |
| callback DLL SHA256 | | | |
| worker SHA256 | | | |
| protk.dat / 注册表路径 | | | |
| 实际注册影响（未变 / 需重新注册 / 需迁移 / 需重启） | — | — | |
```

## DEV-076：唯一发布后核对入口与收尾

发布后核对唯一入口为[RELEASE-POSTCHECK-2026-11-07.md](RELEASE-POSTCHECK-2026-11-07.md)。分散在validation的旧核对原件保持字节不变，在入口逐版链接实证；不能只留“见发布记录/待回填”。每版分别记录来源和实际检查时间（UTC及+08:00）、本地/远端标签与提交、四件名称/大小/API digest/实算SHA256/sidecar/body、命令和退出码；本地标签与报告方陈述不能充当本轮远端核对。**0.23.1 起，包内 POSTCHECK 与发布记录是打包时点快照**：已冻结包内的同版本段落不再回改，完整结论与后续补记以 `main` 上的同名段为准；新增证据只追加到 `main`，不重传或覆盖已发布附件。

交付ID核对同时包含FEAT能力卡、DEV工程卡和BUG修复卡，逐卡检查首页状态/已交付版本/开放余项与完成档案。核对时间未知时明确unknown，不把准备时间或近似00:5x改写成虚构的发布后时刻。exit0后必须将结果和来源加入上述入口并消除当前收尾记录占位，才能报告交付完成。历史发布前模板保留原貌，用入口所链的新勘误补记，不回写已发布tag或附件。

## 0.26.0 起：交付快照、审定 TXT 与发布前后证据

本节规则从首次采用交付快照的版本生效；没有 `docs/releases/<version>.json` 的历史版本继续按 0.23.1—0.25.0 的旧检查核验，不回补、不重打包。

### 交付范围快照

- 打包前由人/开发 AI 从本次实际变更、`docs/BACKLOG.md`（或完成档案）和工作卡冻结 `docs/releases/<version>.json`：`schema_version=1`、`version`、`previous_version`、`previous_release_tag`、`previous_release_commit`、`remote_verification`、无重复的 `delivery_ids`。
- 快照是发布范围记录，**不得**从待检查的逐 ID 表自行推导；它也不取代 BACKLOG 的当前状态。
- 门禁要求逐 ID 表的 ID 集合与快照完全相等，`交付版本` 列必须精确等于本版，`实际 Release` 列必须为 `v<version>`，且所有 ID 须出现在 `BACKLOG.md` 或 `BACKLOG_COMPLETED.md`（未保留 `developing`/`unplanned` 冲突）；已归档 ID 须为已交付/部分交付类（含历史批次归档行），不再强迫保留独立工作卡文件或主台账字面同步。

### 上一版本基线

- `previous_version/tag/commit` 在冻结时显式审核；`previous_release_tag` 必须为 `v<previous_version>`，`previous_release_commit` 为 40 位提交号。
- 版本说明与发布记录中的每个 `上一版本：X` 都必须等于快照的前版；`main` 上要保留「与直接前版」和「跨版功能对照」的区别，不能只改标题而沿用不相符的 worker 摘要。

### 发布前后证据

- 冻结包的 `remote_verification` 为 `pending`，发布记录必须写「发布后执行，当前未验证」；包内不得出现 `--tag … exit 0`、「four assets downloaded and verified」等远端已验措辞，也不得虚构 Release id/时间。
- 发布后把真实列表、标签指向、附件摘要和 `exit 0` 结果追加到 `main` 的 POSTCHECK；冻结包内快照不回写。发布后检查按「打包阶段快照 + 远端独立证据」两段记录，避免流程互锁。

### 审定 TXT 分发

- `docs/distribution_evidence.json` 是 TXT 的唯一白名单，每项记录 `path`、`bytes`、`sha256`；路径必须位于 `docs/` 下、以 `.txt` 结尾、不得逃根或指向符号链接。
- `tools/package.py` 在打包前逐文件校验字节与摘要；缺失或变更即拒绝。未列入的 TXT 一律不入包，仍不扩大到配置、日志、用户模型、SDK/许可数据。
- 新增证据只追加清单，不改写历史 manifest；已发布包的附件不重传。
