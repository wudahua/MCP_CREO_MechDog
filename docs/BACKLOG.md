# 统一开发台账（按功能域）

最新正式版 **0.113.0**（2026-12-25 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。基于挖掘机履带底盘实机建模反馈交付 `BUG-356`–`BUG-358`、`FEAT-244`–`FEAT-246`（全部移入[完成档案](BACKLOG_COMPLETED.md)）：修复 `memory` 模型只读 `dry_run` 误锁与后续改模、修复 `round` `deduplicate_same_circle=false` 死循环并改用 `PRO_CURVCOLL_TAN_INSTR` 传播、修复 CrossCAD `FRAME_REF_CONFLICT` 与 `circular_pattern` 含圆角假阳性；新增原生 `round.conic_rho`（0.05..0.95）及 C1 `full_round`/圆锥圆角/单主体 `mirror.bodies` 降级；新增 `mirror` 展开/回放 `linear_pattern`、`creo_execute_ir(model_name=...)`、基准单复数别名兼容，并同步更新 `creo-modeling` 手册至 `0.113.0`。开放台账维持 **2** 项受 PTC SDK 硬边界阻塞的保留项（`FEAT-123`、`FEAT-032`）。历史交付详情见[完成档案](BACKLOG_COMPLETED.md)。

## 使用与计数

- **轻量规则（DEV-140）**：本台账只追踪**真正待办或尚未合入发版**的事项，按 9 大功能域分组；日常小缺陷/小改进直接记一行（可不建独立 `docs/work-items/<ID>.md`），仅跨模块/大改动按需建卡。
- **验收标准**：本地自动化门禁（`tools/dev_check.py` + `tools/blackbox/` 公开 MCP 黑盒 / Creo 10 实机）+ AI Agent 实际建新模型、视觉与几何合理即可关闭；已取消 WorkBuddy 人工黑盒与 Creo 9/12.4 跨版本对照门槛（收到新反馈再开新缺陷）。

当前唯一 ID **2**（BUG **0**、FEAT **2**、DEV **0**）；按功能域统计如下（供 `tools/check_backlog_counts.py` 自检）：

| 当前分类 | 唯一 ID 数 |
| --- | --- |
| 草图与约束 | 0 |
| 基础实体与特征编辑 | 1 |
| 圆角与倒角 | 0 |
| 阵列、镜像与多实体 | 1 |
| 曲面、放样与种子库 | 0 |
| 钣金 | 0 |
| 装配与干涉 | 0 |
| 工程图、检测与视觉预览 | 0 |
| MCP 协议、IR 与工程治理 | 0 |

## 草图与约束

当前无开放待办（`FEAT-114` 已于 `0.110.0` 交付并归档至[完成档案](BACKLOG_COMPLETED.md)）。

## 基础实体与特征编辑

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-123 | P2 | 受 SDK 边界阻塞（0.111.0 探针固化） | 未排期 | `0.111.0` 已按 `ProThread.h` 补齐 `PRO_E_FEATURE_FORM=PRO_EXTRUDE` 与 `PRO_E_THRD_TYPE_OPT_NEW=PRO_B_FALSE`，但 Creo 10 实机探针（`c18bd18e`/`5d01647f`，`flip=false/true`）创建 `PRO_FEAT_THREAD` 后再生仍报 `status=6`（`unregenerated`）；保持 Fail-Closed（螺纹孔请继续使用 `hole(standard=...)`）。 |

## 圆角与倒角

当前无开放待办（`FEAT-040` 已于 `0.111.0` 交付并归档至[完成档案](BACKLOG_COMPLETED.md)）。

## 阵列、镜像与多实体

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-032 | P2 | 受 SDK 边界阻塞（0.111.0 探针固化） | 未排期 | `0.111.0` 已补齐 leader 准入守卫与 `PRO_FEATURE` 曲线引用路径，但 Creo 10 实机探针（`f9fef7ba` 拉伸、`bf1d3f29` 孔 leader）在无交互原点绑曲线上下文下再生仍将 leader 置 `status=6`（`unregenerated`）；保持 Fail-Closed（曲线阵列请继续使用 `curve_array_extrude`）。 |

## 曲面、放样与种子库

当前无开放待办（`FEAT-101` 已于 `0.112.1` 完成 Creo 10 常驻回调实机闭环并归档至[完成档案](BACKLOG_COMPLETED.md)）。

## 钣金

当前无开放待办（`FEAT-119` 已于 `0.111.0` 交付并归档至[完成档案](BACKLOG_COMPLETED.md)）。

## 装配与干涉

当前无开放待办（`FEAT-124` 已于 `0.111.0` 交付并归档至[完成档案](BACKLOG_COMPLETED.md)）。

## 工程图、检测与视觉预览

当前无开放待办（`FEAT-013` 已于 `0.111.0` 交付并归档至[完成档案](BACKLOG_COMPLETED.md)）。

## MCP 协议、IR 与工程治理

当前无开放待办（`FEAT-021` 与 `FEAT-236` 已于 `0.112.0` 交付并归档至[完成档案](BACKLOG_COMPLETED.md)）。

## 近期动态

- 2026-12-25（v0.113.0）：基于挖掘机履带底盘（5 零件 + 79 件总装，Creo 12.4.0.0）实机反馈交付 `BUG-356`–`BUG-358`、`FEAT-244`–`FEAT-246`（全部移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：`BUG-356` 修复 `verify_mode="memory"` 模型上只读 `round(dry_run=true)` 抛出 `"Unexpected native output file"` 与误锁（`job_runner.py` 放行空 `part_file`、`generic_bridge.py` 豁免干净 `memory` 模型 `validate_baseline`）；`BUG-357` 修复 `round` `deduplicate_same_circle=false` Catch-22 拒收并改用绑定种子的 `PRO_CURVCOLL_TAN_INSTR` 切向链传播；`BUG-358` 修正 CrossCAD `FRAME_REF_CONFLICT` 为 SW/Creo Y-up 法向、强化 `FAKE_ZERO_ANCHOR`/`MISSING_SKETCH_FRAME` 提示，并对含 `fillet`/`chamfer` 的 `circular_pattern` 离线拒收 GAP；`FEAT-244` 新增原生 `round.conic_rho ∈ [0.05, 0.95]` 与树回读，扩展 C1 编译器支持 `fillet(conic_type=1, conic_rho)`、3 单面组 `full_round` 与单主体 `mirror.bodies`；`FEAT-245` 新增同计划与跨计划/偏移基准面 `mirror(linear_pattern)`、`creo_execute_ir(model_name=...)` 与 `datum_plane`/`datum_axis` 单复数别名兼容；`FEAT-246` 同步更新 `creo-modeling` 手册（消除 `creo-ir/1.0` 文档矛盾）与 `CAPABILITY_MATRIX.md`。Creo 12.4 实机 `tools/live_tests/test_v0113_excavator_feedback_live.py` 4/4 全通过（全部写操作 `saved_file_reloaded_and_verified=true`）。

- 2026-12-25（v0.112.3）：基于 SW 2026（`v0.26.11` / `253dccd`）↔ Creo 10 双向/双跳总联调，修复 3 项 Creo 侧纯 MIT CrossCAD 缺陷（`BUG-353`、`BUG-354`、`BUG-355`，移入[完成档案](BACKLOG_COMPLETED.md)，纯 Python 变更无需重编 `creo_worker.exe`）：`BUG-353` 在 `compiler.py` 使 `helix.defined_by` 兼容 SW 规范枚举（`pitch_and_revolution`/`height_and_revolution`/`height_and_pitch`）及历史短别名，并使 `curve_pattern` 优先读取 `end` 字段；`BUG-354` 在 `exporter.py` 识别真实 Creo 10 的 `PRO_FEAT_DATUM_SURF` 首壁（带 `SMT_THICKNESS`）与平面填充面，反向导出 `sheet_metal` / `surface_fill`；`BUG-355` 在 `exporter.py` 的 `FEAT-235` 设计意图导出中保留 `refs` 并补齐 `entity_index1`/`entity_index2`/`entity_index`。实机联调通过：`ortabacakservotutucu0xyz`、`surf_fill_thick`、`surf_offset_thick`、`feat235_profile_only` 双跳回环（Hop 0→1→2 均 `geometry_equivalent`），`c1_helix_sw_enum` 体积误差 `5.28e-05`、`feat235_hybrid` 通过 `n1` 全部 8 条约束；SW 上游残余缺陷已单独输出至 `20261225+SW34.0.0+MCP0.26.11+跨端联调选区锚点残余、草图框架与设计意图接收缺口.md`。

- 2026-12-25（v0.112.2）：修复两项外部核验缺陷（`BUG-351`、`BUG-352`，均移入[完成档案](BACKLOG_COMPLETED.md)，纯 Python/门禁/测试变更无需重编 `creo_worker.exe`）：`BUG-351` 在 `src/creo_mechdog/release_integrity.py` 新增 `RELEASING_VERSION_ENFORCED_FROM=(0,112,2)`、`docs/development/RELEASING.md`「当前版本为」字面量与 `[版本说明]`/`[发布记录]` 同版链接硬校验、`docs/seed_package.json` 版本/归档名校验，并接入 `validate_post_release_backfill` 使发版前/打包/ZIP/`--post-release` 回填全链受检；`BUG-352` 在 `tests/unit/test_crosscad_p5_b1_live.py` 增加外部研究夹具存在性检查，干净源码树缺失夹具时清晰 `unittest.SkipTest` 而非抛 `FileNotFoundError`，补充模拟无夹具回归单测。

- 2026-12-25（v0.112.1）：完成文档收口、仓库卫生清理与 `FEAT-101` Creo 10 常驻回调 DLL 实机闭环（移入[完成档案](BACKLOG_COMPLETED.md)，开放台账收敛至 `FEAT-123`/`FEAT-032` 两项 PTC SDK 硬边界保留项）：清理 `docs/CAPABILITY_MATRIX.md` 第 9 域过期表述（对齐 C1 `32/36`、`creo_cancel_job` 已交付、`creo-ir/1.0` 已退场）；在 `docs/reference/` 与 `docs/REFERENCE_SYNTAX.md` 补齐 `import_geometry`、`drawing_view`/`drawing_projection`（剖视/局部放大）、`drawing_table(bom_model)`、`round.variable_radii`、`mirror(associative=true)`、`creo_cancel_job(auto_recover)` 与 `boundary_conditions.stretch` 最小合法示例；安全移除旧 worktree `feat232`/`feat233` 并删除 11 个已合入 `main` 的本地旧分支；修复独立工具 `creo_surface_loft` `boundary_conditions` 类型注解（`dict[str, str]`→`dict[str, Any]`）；激活 Creo 10 常驻回调 DLL（`readiness=ready`/`live_identity_verified`）并新增跑通 `tools/live_tests/test_feat101_resident_panel_live.py`（2 截面无导线/带弯曲导线 `2117.919→2790.208 mm²`，3 截面+2 导线 `2854.707 mm²`，`creo_measure_surface_curvature` `max_abs_k=0.033298/mm`/`min_R=30.0322 mm`，`thicken` `V=5710.173 mm³`、`rel_err=0.00013` 全部 `saved_file_reloaded_and_verified=true`；实证 Creo 10 已完成特征 `creo_dump_feature_tree=-18`，G2 `curvature`/非法 `stretch`/导线切矢均在作业创建前精确 Fail-Closed 拒收）。

- 2026-12-25（v0.112.0）：完成 Phase 4 架构治理与台账收官，交付 `FEAT-021`、`FEAT-236` 并正式评估结项 `FEAT-181`（全部移入[完成档案](BACKLOG_COMPLETED.md)，开放台账收敛至 3 项 PTC SDK 硬边界保留项）：`FEAT-021` 在 `worker_daemon.py`、`generic_parts/job_runner.py` 与 `server_parts/tools_jobs.py` 实现受控取消与通道恢复状态机（`creo_cancel_job(auto_recover=..., reason=...)`，终止热守护 `creo_worker.exe daemon` 并清理 `worker_daemon.json`、非阻塞探测 `toolkit.lock` 释放、对全新未保存模型自动执行 `abandon_new`、对已有模型写活动保持 Fail-Closed `unknown_outcome`，Creo 10 实机中途取消 `9a92c6d4` 零僵尸进程且紧接着提交 `d4f4b889` 一次通过 `V=24000.0 mm³`）；`FEAT-236` 按 D19 退场 `creo_execute_ir` 旧 `creo-ir/1.0` 路由（离线拒收 `IR_SCHEMA_VERSION_REMOVED` 并指引 `crosscad-ir/1.1`/`1.0`，迁移黑盒 `s04`/`s30` 至 `crosscad-ir/1.0`，177/177 `test_crosscad_*.py` 与 Creo 10 实机 `158bbb28` 通过）；`FEAT-181` 核查 Creo 10 与 Creo 13.4 SDK `ProElemId.h` 证实仅存 13 个无文档 `PRO_E_HLSWP_*` 整数宏且无 `ProHelicalSweep.h`/特征类型宏/枚举定义，正式结项维持现有稳定 `helical_sweep` 路线；修复 `contour_union.py` 单点外切圆非流形守卫，Creo 10 全量公开黑盒 **56/56**（`run_id=2e4bb1` 54/56 + `run_id=66157b` `s28`/`s36` 2/2）全部通过。

- 2026-12-25（v0.111.0）：完成 Phase 3 工程域深化，交付 `FEAT-040`、`FEAT-013`、`FEAT-124`、`FEAT-119`（移入[完成档案](BACKLOG_COMPLETED.md)）并固化 `FEAT-123`/`FEAT-032` 的 Creo 10 SDK 实机边界，重编 `creo_worker.exe`：`FEAT-040` 在 `schemas/solid.py` 与 `native/generic_round.cpp` 实现变半径圆角（`variable_radii` 多点参数/半径表 + `transitions`，自动通过 `ProEdgeXyzdataEval` 建参考点并以 `PRO_ROUND_TYPE_VARIABLE` 写入 `PRO_E_STD_POINT_COLLECTION_APPL`，Creo 10 实测 R2→R6→R2 变半径圆角 `ΔV=-297.32 mm³`）；`FEAT-013` 在 `schemas/drawing.py` 与 `native/drawing.cpp` 新增工程图剖视图（`ProXSectionPlanarCreate` + `ProDrawingView2DSectionSet`）、局部放大图（`ProDrawingViewDetailCreate`，详图自动继承父视图显示样式）与装配自动 BOM 明细表（`drawing_table.bom_model`，含 PDF 导出实测）；`FEAT-124` 在 `schemas/assembly.py` 与 `native/assembly_constraints.cpp` 新增同源零件冻结快照缓存复用（`reuse_snapshot=true`，10 实例装配耗时 `5.89 s`）与 `reload_components` 去重零漂移校验（`V=10000→15000 mm³`）；`FEAT-119` 在 `schemas/sheetmetal_ops.py` 与 `native/smt_flange.cpp` 新增 `corner_relief`（`PRO_E_SMT_CORNER_RELIEF`）并跑通首壁→双折边+角部让空+斜接切口→下游切除→展平/折回全链路（`V=13265.91 mm³`）；`FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）经 Creo 10 实机探针确认再生仍置 `status=6`（`unregenerated`），诚实保持 Fail-Closed。Creo 10 实机 `tools/live_tests/test_v0111_phase3_live.py` 4/4 与 `tools/blackbox/` 17/17（`s15`–`s18`/`s22`–`s24`/`s46`–`s50`/`s52`–`s56`，`run_id=578c00` + `93ddea`）全部通过（全部 `saved_file_reloaded_and_verified=true`）。

- 2026-12-25（v0.110.0）：完成 Phase 2 核心建模突破，交付 `FEAT-114`、`FEAT-098`、`FEAT-094`（移入[完成档案](BACKLOG_COMPLETED.md)）与 `FEAT-101`（部分交付保留 SDK 边界余项），重编 `creo_worker.exe`：`FEAT-114` 在 `contour_union.py` 新增混合线/圆/圆弧解析 2D 布尔外环合并（精确输出 `line`+`arc(three_points)`，Creo 10 实测圆+矩形耳片 `V=3266.285 mm³` 与双圆 8 字 `V=5388.595 mm³` 相对误差均 `0.0`），并在 `native/feature_state.cpp` 为 `feature_state(action="delete")` 新增 `clean_orphan_datums=true` 自动清理零下游孤立伴随基准面（保留共享基准面与系统基准）；`FEAT-098` 在 `native/mirror_draft_sweep.cpp` 落地 `mirror(associative=true)`（避开 `ProMirror.h` 禁用的 `PRO_FEATURE`，通过回放镜像+逐行校验 `ProRelset` 关系式绑定源/镜像尺寸，Creo 10 实测 `creo_set_dimensions` 修改源凸台深度 `d38: 12→24 mm` 后 `V=18400.0→20800.0 mm³`、质心 `cg_x=0.0000 mm` 严格对称随动）；`FEAT-094` 在 `native/import_geometry.cpp` 接入官方 `ProImportfeatCreate` 支持 `import_geometry(mode="add"|"cut"|"new_body")`，配合 `src/creo_mechdog/loft_append.py` 实现免常驻回调向已有零件追加 7–8 截面平滑放样（Creo 10 实测 7 截面平滑放样叠加到既有方块 `36000.0→70393.51 mm³`，9+ 平滑/7+ 直纹/导线明确 Fail-Closed）；`FEAT-101` 扩展 `surface_loft` `tangent` `stretch∈(0,5]` 与 `first_guide`/`last_guide` 切矢支持（G2 `curvature` 依 `Probbl.h` 保持 Fail-Closed）。Creo 10 实机 `tools/live_tests/test_v0110_phase2_live.py` 4/4 与 `tools/blackbox/` 6/6（`s09`/`s19`/`s20`/`s29`/`s36`/`s42`，`run_id=e62db2`）全项通过（全部 `saved_file_reloaded_and_verified=true`）。

- 2026-12-24（v0.109.0）：完成 Phase 1 待完善能力计划，交付 `BUG-165`、`FEAT-234`、`FEAT-235` 与 Profile 1.1.0 剩余零件节点/反向导出收口（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：`BUG-165` 在 Python 预检/焊接与原生 `endpoint_weld.h`/`generic_sketch.cpp` 补齐 B 样条共享顶点合并、自闭合与 post-solve 刚体收敛恢复；`FEAT-234` 完成 24 件 MechDog 整机装配实机压测（12/12 分阶段配合 100% 通过，总耗时 `168.9 s`，`xtop.exe` 内存增量 `+23.4 MB`，详见[压测报告](interop/FEAT-234_ASSEMBLY_STRESS_REPORT.md)）并修复热守护模式下 `reconciliation_parts/state.py` 误锁缺陷；`FEAT-235` 原生 `ir_source_section.cpp` 接入 `ProSecdimReferencesGet`/`ProSecdimLocationGet`，`exporter.py` 导出带漂移护栏的 `sketch.constraints[]`/`sketch.dimensions[]` 与 `sketch_mode`（Creo 10 回环体积相对误差 `1.137e-16`）；Profile 1.1.0 C1 新增 `helix`（含 `sweep(path=helix)`→`helical_sweep`）与 `curve_pattern`（→`curve_array_extrude`）达 **32/36**，并补齐 `surface_revolve`/`sheet_metal`/`surface_fill` 反向导出（`mirror_body`/`hem`/D7 多轴旋转保持明确 fail-closed）。Creo 10 实机 `tools/live_tests/test_v0109_phase1_live.py` 全项通过（全部 `saved_file_reloaded_and_verified=true`）。

- 2026-12-24（v0.108.0）：基于差速器齿轮箱（8 零件 + 7 组件总装）与运动太阳镜（3 实体自由曲面件）两份 0.107.0 实机反馈，交付 `BUG-348`、`BUG-349`、`BUG-350`、`FEAT-243`（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：修复 CrossCAD `merge_result:false -> new_body:true` 映射与静态体一致性告警、`.analysis.json` 信封与 `"0.8.0-draft"` 归一化、`spline.order`/周期 `periodic=true` 兼容及 >10 边大批量 `fillet` 自动 `sequential+skip_failed`；统一 `surface_trim` 草图帘面预展开进 `validate_operations`、增强 `creo_capabilities` 跨类精确回退并更新 `surface_trim_merge` 配方；修复原生 `datum_plane.name` 解析、`geometry_selector(point_mm)` 样条 3 点兜底、`sweep.trajectory_start` 冲突诊断与 JPEG 递归隐藏草图曲线；新增 `creo_get_recipe(topic="skill:...")` 同源手册分发、`skill_sync.py` 安全启动自动同步器，并升级 `creo-modeling` 手册至 `0.108.0`。Creo 10 实机 `tools/live_tests/test_v0108_feedback_fixes_live.py` 全项通过（`saved_file_reloaded_and_verified=true`）。
- 2026-12-24（v0.107.0）：交付 `FEAT-231`、`FEAT-232`、`FEAT-233`，移入[完成档案](BACKLOG_COMPLETED.md)；C1 自动编译节点扩至 **30/36**（Profile 1.1.0，兼容 Profile 1.0.0），重编 `creo_worker.exe` 并完成 SW 2026（`v0.26.0`）↔ Creo 10 跨端实机总联调（MechDog 18/18 门禁件全过、`ortabacakservotutucu0xyz` 与 4 项真实 SW 导出曲面 IR 均直通 `geometry_equivalent`，Creo 单端 `FEAT-231` 3/3、`FEAT-232` 3/3、`FEAT-233` 6/6 全过）。
- 2026-12-24（v0.105.0）：交付 `FEAT-229`、`FEAT-230`、`FEAT-237`、`FEAT-238`、`FEAT-239`，移入[完成档案](BACKLOG_COMPLETED.md)；C1 自动编译扩至 20/32 Core 词表节点（新增受限 `loft`/`sweep`），21 件真实 MechDog Core 零件实机 20/21 `geometry_equivalent`（95.24%，余 1 件 AyakXYZ 偏心放样保留 GAP），冻结容差未放宽、源文件 SHA-256 不变。

- 2026-12-24（P5 Core 实机硬化分支 `codex/feat-237-core-realparts`，未合 main 未发版）：`FEAT-237` 真实 MechDog 21 件失败/GAP 复跑与清理。离线 C1 可编译 12→13（`move_copy_body` 单轴旋转放开）；SW 2026 ↔ Creo 10 实机 13 件全部 `native_executed`/`saved_reloaded`、10 件 `geometry_equivalent`（76.9%，基线 12 件 9 通过），源文件 SHA256 零变化、冻结容差未改。遗留 3 件精确指标已记录（主轴角 0.01199°、最小主惯性矩 0.145%、体积 +0.0141%），另修复运行器 ASCII key 导致的 SW 打包 `package_error`。证据 `crosscad_bridge/reports/p5/core_realparts_final/p5_core_realparts_live_report.json`。

- 2026-12-23（P5-B1 分支 `codex/feat-229-loft-sweep`，未合 main 未发版）：登记 `FEAT-229`–`FEAT-236`；实现 `loft`/`sweep` 受限 C1 自动编译（`_CORE_COMPILED_NODES` 分支内 18 → 20）。SW 2026 ↔ Creo 10 实机门禁（证据 `crosscad_bridge/reports/p5/b1/p5_b1_live_report.json`）：正例 8/8 `geometry_equivalent`（loft 2/2 同轴 2 截面直纹、sweep 4/4、Core 回归 2/2）且 `native_executed=true`、`saved_reloaded=true`、`saved_file_reloaded_and_verified=true`，负例 5/5 实机 fail-closed（含真实 AyakXYZ 偏心 loft），源文件 SHA256 零变化，冻结容差未改。实测确认 SW `loft` 无 ruled 参数且偏心/多截面 B 样条与 Creo 直纹差 3.93%~9.66%，故 `FEAT-229` 严格收敛同轴 2 截面。

- 2026-12-23（v0.104.0）：交付 `FEAT-228` SolidWorks ↔ Creo 双向特征级互转（M1–M7 + P2 对齐 SW `v0.17.4` + P3 SW 2026 实机跨端标定与双向/双跳验收），移入[完成档案](BACKLOG_COMPLETED.md)；C1 自动编译 18/32 Core 节点、D8 `angle`/`gear` GAP、`width` 近似与 SW `v0.17.4` 上游问题作为已知边界保留在发布说明与能力地图。

- 2026-12-23（crosscad M7 固化候选，未合 main 未发版）：完成 SolidWorks ↔ Creo 双向特征级互转 M7 工程固化——Creo CI 接入纯 MIT 离线 `test_crosscad_*.py`（移除 M5/M6 测试内跨仓 subprocess 依赖并加许可证隔离守卫）、`check_doc_drift.py` 与测试前后 R9 工作树 clean 断言（新增 `tools/check_worktree_clean.py`）；桥接层新增 `tests/verify_full_drift.py`（37 规范图样例、24 个 M3/M4 包零件、10 个历史包装配 fixed+配合延后、4 负例 + Mode B/装配导出跨仓校验 + R12 指纹对比）与运行 `README.md`；新增 `creo-modeling` `references/crosscad_interop.md`（含 30 节点/`semantic_ref` 对照与 D19 保留弃用警告决议）、双向版本兼容矩阵与冻结容差状态说明；`creo-ir/1.0` 在 M7 保留弃用警告不删除。发布检查单归档于桥接层 `crosscad_bridge/reports/m7/`，合 main / Tag / GitHub Release 均待负责人批准。

- 2026-12-22（v0.103.0）：发布 `v0.103.0` MINOR，交付 `BUG-339`、`BUG-340`、`FEAT-224`、`FEAT-225`、`FEAT-226`、`FEAT-227`（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：基于蜂鸟翅膀扑动机（8 零件 + 23 组件总装）两份 `0.102.0` 实机建模反馈，修复倾斜解析平面含大半径/相切圆弧链草图因辅助锚定面偏离截面原点导致 `ProSectionSolveRigid` 返回 `-1` 退化漂移 0.157 mm 的缺陷（先钉住 `csid` 原点重试后漂移降至 `1.97e-13 mm`），并补齐 `rigid_solve`/`worst_entity`/>0.05% `SKETCH_AREA_DRIFT_WARNING`；修复只读 `dry_run` 失败时 `recovery_guidance` 误报“模型被锁定保护需 reconcile”；新增 `body_counts.connected_lumps` 与 `extrude(mode="add")` 悬空不连通实体块检测及 `DISCONNECTED_LUMP_DETECTED` 顶层告警；新增 `component_constraints` `lock`/`fixed` 语义别名自动折叠为 `PRO_ASM_FIX` 并回执 `lock_as_fixed=true`；新增 `creo_export_model(response_detail="summary")` 精简预览回执、`creo_inspect_model(include_summary=false)` 与游标解耦 `fields`；同步更新 `creo-modeling` 手册；Creo 10 实机 `tools/live_tests/test_v0103_hummingbird_feedback_live.py` 3/3 全项通过（全部 `saved_file_reloaded_and_verified=true`）。

- 2026-12-22（v0.102.0）：发布 `v0.102.0` MINOR，交付 `BUG-337`、`FEAT-220`、`BUG-338`、`FEAT-221`、`FEAT-222`、`FEAT-223`（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：基于简易机械爪夹具（11 零件 + 25 实例总装）在 `0.101.0` 上的端到端 TXT-only 实机建模反馈，修复 `sweep` `profile_frame_alignment.applied=false` 静默生成错位 90° 实体的问题（改为快速失败回滚并输出实际 `section_frame` 与 `trajectory_reversed`）；新增 `creo_new_assembly(replace_if_exists=true)` 与 `creo_regenerate(reload_components=true, rebind_by_name=true)`/`component_source_overrides` 支持零件替换后原地重绑装配组件源；修复 `probe_points` 在 compact 回执中被丢弃的问题并扩展至支持装配体根坐标系跨组件探点（带 `hit_components` 与合并世界区间）；扩展 `full_round` 支持 `edge_filter`、2k 对称孪生边自动配对及多组 `references[]`；同步更新 `creo-modeling` 手册；Creo 10 实机 `tools/live_tests/test_v0102_claw_feedback_live.py` 3/3 全项通过（全部 `saved_file_reloaded_and_verified=true`）。

- 2026-12-22（v0.101.0）：发布 `v0.101.0` MINOR，交付 `FEAT-217`、`BUG-336`、`FEAT-218`、`FEAT-219`（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：基于履带（节距 86 mm / 63 节 / 30 站 90 块胎面凸台）在 `0.100.0` 上的端到端 TXT-only 实机建模反馈，将 `curve_array_extrude` 路径点上限提至 2000 并明文标注局部坐标系，新增不重叠切除自动单草图批处理 `batch_mode`（126 op → 2 op）及径向法向平面阵列 `plane_mode="radial"` + 周期多站型 `station_profiles`；`probe_points` 新增 `interval_basis`/`inside_solid_method`/`interval_origin_mm`/`material_intervals_world_mm`；`creo_capabilities` 精确 op 匹配默认返回精简回执（`verbose=true` 展开模糊家族）并澄清 `execute_plan` 25 s 排队回执层级；同步更新 `creo-modeling` 手册；Creo 10 实机 `tools/live_tests/test_v0101_track_feedback_live.py` 全项通过（621 点 24 站单草图切除 `ΔV=-92160.00 mm³` 零误差、8 站甲/乙交错径向拔模凸台单实体并合、`probe_points` 世界坐标区间精确匹配，全部 `saved_file_reloaded_and_verified=true`）。

- 2026-12-22（v0.100.0）：发布 `v0.100.0` MINOR，交付 `BUG-333`、`BUG-334`、`BUG-335`、`FEAT-215`、`FEAT-216`（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：基于四旋翼无人机（TXT v1.4，11 零件 + 24 实例总装）在 `0.99.0` 上的端到端 TXT-only 实机建模反馈，新增大半径凹圆角对向重叠预警 `concave_fillet_overlap_risk`、圆角落地质量/面求值完整性自检、切槽退化诊断与 STL 断链锚点；修复 `body_pattern` 多实例 `flex_move` 累加翻倍导致 `BP_DISC_B3 unregenerated`；收紧 `degenerate_full_round` 5 µm 判据消除 R1.26 误报并置顶 `full_round` 引导；补齐 `edge_filter` 长度容差回执、`creo_erase_session_models`/`feature_state` 报错示例及 `creo_capabilities` 关键字分页与精确 op 优先，并同步 `creo-modeling` 手册；Creo 10 实机 `tools/live_tests/test_v0100_drone_feedback_live.py` 3/3 通过（`saved_file_reloaded_and_verified=true`）。

- 2026-12-21（v0.99.0）：发布 `v0.99.0` MINOR，交付 `BUG-332`、`FEAT-212`、`FEAT-213`、`FEAT-214`（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：基于火星车结构原型（TXT v1.5，17 零件 + 4 装配）在 `0.98.0` 上的端到端 TXT-only 实机建模反馈，修复 `edge_filter.adjacent_surface_types` 多重集匹配、样条边 `near_point_mm` 测距、`closest`+`propagate_tangent_chain` 执行顺序与双圆柱接缝 G1 传播，新增 `curve_type="spline"`、`round.propagate="chain"` 与失败摘要 `open_tangent_chain_detected`（实机一次打通 T PIPE R3 相贯圆角）；新增装配 `obb_corners_bounding_box_mm` 跨 CAD 包络对账口径、`placement="fixed_with_constraints"` 与 `component_constraints(preserve_fixed_pose=true)`（`PRO_ASM_FIX` + `PRO_ASM_CONSTR_ATTR_INACTIVE` 零漂移保留配合），并同步更新 `creo-modeling` 手册；Creo 10 实机 `tools/live_tests/test_v099_rover_feedback_live.py` 3/3 通过（`saved_file_reloaded_and_verified=true`）。

- 2026-12-21（v0.98.0）：发布 `v0.98.0` MINOR，交付 `BUG-331`、`FEAT-210`、`FEAT-211`（移入[完成档案](BACKLOG_COMPLETED.md)）并重编 `creo_worker.exe`：基于简易单级齿轮泵（TXT v5，11 零件 + 18 组件总装）在 `0.97.0` 上的端到端 TXT-only 实机建模反馈，修复 `schema.dump_plan_operations` 遗漏 `ExtrudeOp.start_offset` 导致内联 `creo_execute_plan` 静默忽略偏移拉伸的缺陷，为 `edge_filter` 新增 `propagate_tangent_chain`（沿共享面自动 BFS 扩展 G1 相切连续邻边并在回执返回 `seed_matched_count`/`propagated_edge_count`/`propagated_edge_ids`）与 `round dry_run` `open_tangent_chain` 预警，并修正 `creo-modeling` 手册基线版本与 `cut.md` 解析平面字段名（`u_axis`/`v_axis`）；Creo 10 实机 `tools/live_tests/test_v098_gearpump_feedback_live.py` 2/2 通过（`saved_file_reloaded_and_verified=true`）。

- 2026-12-21（v0.97.0）：发布 `v0.97.0` MINOR，交付 `DEV-142`（移入[完成档案](BACKLOG_COMPLETED.md)）：完成仓库瘦身与 AI 研发工程治理——在 `archive/pre-docs-cleanup-v0.96.1` 归档后滚动裁剪 10 个旧版本发布记录、过期规划与 8 份已结项工作卡及 134 个无引用 `tools/live_tests/` 脚本；按 7 个建模域拆分 `REFERENCE_SYNTAX.md` 并将 `lessons.md`（44.6→3.7 KB）与 `BACKLOG_COMPLETED.md`（92.9→15.9 KB）大幅压缩；移除双份漂移的 `templates/recipes/` 统一由 `src/creo_mechdog/recipes/` 提供；新增 `.ignore` 隔离 `references/` 检索噪声并统一 Markdown/JSON LF 行尾；拆分 4 个贴线 C++ TU（`generic_round.cpp`、`generic_solid.cpp`、`generic_sketch.cpp`、`geometry_selectors.cpp`）及 `stl_export.h` 并重编 `creo_worker.exe`；拆分 4 个 2,000+ 行 Python 热点模块（`generic_bridge.py`、`model_queries.py`、`creo_startup.py`、`results/annotations.py`）；`NATIVE_TUS` 与 `server._SOURCE_NAMES` 改为自动发现；6 份历史 `docs/validation_*.json` 浓缩为 `contracts/evidence_summary.json`；新增 `tools/check_doc_drift.py` 文档漂移检查；Creo 10 公开 MCP 黑盒 8/8（`run_id=a2992a`）通过。

- 2026-12-21（v0.96.1）：发布 `v0.96.1` PATCH，交付 `BUG-330`、`FEAT-208`、`FEAT-209`（移入[完成档案](BACKLOG_COMPLETED.md)）：修复 `helical_sweep(frame_mode="constant_normal_follow_axis")` 在实体/切除多段内部接缝处因精确共面导致的布尔再生失败（`c > 0` 段自动引入 `<=0.02 mm` 轴向微小重叠，首尾端面零超界）并在回执直出 `profile_frame_base_u_axis`/`profile_frame_base_v_axis`/`profile_frame_source`/`segment_overlap_mm`；在 `creo_capabilities` 补齐 `revolve.axis`、`mirror.plane`、`datum_axis.references`、`helical_sweep.profile_frame` 最小合法示例；同步更新 `creo-modeling` 手册（`sweep.md`/`sketch.md`/`assembly.md`/`lessons.md`）。全量单测 5827 项通过，Creo 10 实机 `test_bug330_helical_profile_frame_live.py` 1/1 通过（`job_id=669dbaeaa7e64ef19da6315986ae930f`，`saved_file_reloaded_and_verified=true`）。

- 2026-12-20（v0.96.0）：发布 `v0.96.0` MINOR，交付 `BUG-328`–`BUG-329`、`FEAT-205`–`FEAT-207`（移入[完成档案](BACKLOG_COMPLETED.md)）：基于火星车结构原型（TXT v1.5，17 零件 + 4 装配）0.95.0 端到端实机建模反馈并重编 `creo_worker.exe`——新增 `helical_sweep(frame_mode="constant_normal_follow_axis", twist_segments=...)` 随螺旋绕轴旋转扫掠、`helical_sweep.start_direction` 与局部基/起终点回执、修复同计划 `mirror` 展开 `helical_sweep` 及其 `axis_pattern` 并更新过期报错文案、修复首特征 `sweep` 残留 `without_material` 孤立空体，并同步更新 `creo-modeling` 手册；Creo 10 实机 `test_v096_rover_feedback_live.py` 2/2 通过。

- 2026-12-20（v0.95.0）：发布 `v0.95.0` MINOR，交付 `BUG-326`–`BUG-327`、`FEAT-199`–`FEAT-204`（移入[完成档案](BACKLOG_COMPLETED.md)）：基于 `0.94.0` 验收报告反馈并重编 `creo_worker.exe`——新增多会话 `session_groups` 分组与 `Not Responding` 告警及 `close_unresponsive_sessions=true` 受控收敛、`mirror` 同计划/跨计划完整输出 `expansion_map`（含 `plan_mirror.py` 兼容归一化 `increment_deg` 整圆阵列）、`creo_callback_status(enable_autostart=true)` 一键配置 autostart 与 `loft` 结构化不可用提示、`creo_capabilities(section="operations_index")` 全量 op 速查、`creo_execute_plan(replay_from_model_id=...)` 基于历史 job 链跨版本重建新模型、`cross_cad_surface_summary` 跨 CAD 面型别名映射、`sweep_geometry` 圆弧/样条世界坐标采样与 Front 平面示例，以及 5 微米草图退化微段自动清理；Creo 10 实机 `test_v095_acceptance_live.py` 4/4 通过（重放模型体积差 `0.000000 mm³`）。

- 2026-12-20（v0.94.0）：发布 `v0.94.0` MINOR，交付 `BUG-323`–`BUG-325`、`FEAT-195`–`FEAT-198`（移入[完成档案](BACKLOG_COMPLETED.md)）：基于火星车结构原型（TXT v1.5，P17 轮胎）0.93.0 实机验收反馈并重编 `creo_worker.exe`——扩展 `mirror` 支持 `sweep`/`axis_pattern` 同计划与跨计划特征级镜像回放、在 `sweep_geometry` 输出 `profile_point_to_world_mapping` 与样本世界坐标、统一 `helical_sweep` 与 `sweep` schema、`feature_state(delete)` 默认清理 `without_material` 孤立空体、修复 `force_new_session` 双进程识别与 `-36` 指引、草图自动清理近零长度退化线段，并补充 `unusable_reason` 与 `creo-modeling` 手册；Creo 10 实机 `test_v094_rover_p17_live.py` 3/3 通过。

- 2026-12-20（v0.93.0）：发布 `v0.93.0` MINOR，交付 `BUG-321`、`BUG-322`、`FEAT-193`、`FEAT-194`（移入[完成档案](BACKLOG_COMPLETED.md)）：基于简易单级齿轮泵（11 零件 + 18 组件装配）全链路实机反馈并重编 `creo_worker.exe`——修复 `round_preview.h::detect_duplicate_circle_pairs` 未校验端点相连导致断开同圆弧段误报重复半圆的缺陷，新增凸圆弧等径圆角退化预警 `round_size_reaches_arc_radius`（`limiting_geometry_mm` / `max_feasible_size_mm`），`edge_filter` 新增 `convexity: "convex" | "concave"` 并支持 `exclude_tangent_edges`/`exclude_coplanar_edges` 独立准入，更新 `creo-modeling` 手册；Creo 10 实机 `test_v093_round_edgefilter_live.py` 4/4 通过。

- 2026-12-19（v0.92.0）：发布 `v0.92.0` MINOR，交付 `BUG-317`–`BUG-320`、`FEAT-190`–`FEAT-192`（移入[完成档案](BACKLOG_COMPLETED.md)）：汇总火星车结构原型与简易单级齿轮泵 0.90.0 实机反馈并重编 `creo_worker.exe`——新增 `sweep.constant_normal_direction`（`PRO_FRAME_CONST_Z_DIR`）与 `helical_sweep(frame_mode="constant_normal", trajectory=...)`，修复 `Arc` 二次校验误报与 `transform_entity_2d`/`reflect_entity_v` 圆弧角旋转缺陷，增强 `hole point_on_face` 候选平面与反向外法向诊断、会话能力验证升级与 `submittable_family_count`、`startup_status` 检查期准入提示，支持 `Rectangle(center/width/height)`、`arc_reseat` 推荐 `three_points` 中点与跨计划 `revolve` 镜像回放；Creo 10 实机 `test_v092_rover_gearpump_feedback_live.py` 3/3 通过（`constant_normal` 螺旋扫掠 `z_range=[0.0, 12.5]` 零超差、跨计划 `revolve` 镜像精确 2.0×）。

- 2026-12-19（v0.91.0）：发布 `v0.91.0` MINOR，交付 `BUG-313`–`BUG-316`、`FEAT-187`–`FEAT-189`（移入[完成档案](BACKLOG_COMPLETED.md)）：汇总四旋翼与 H-845 斯图尔特平台 0.90.0 实机复建反馈并重编 `creo_worker.exe`——零去料诊断补齐、`round`/`chamfer` 全边预检与凹凸 `+ΔV` 符号、同心环形台阶真实径向宽度 `radial_step_width_mm` 与超宽内凹倒角警告、`skip_failed` 跳过零匹配 `edge_filter`、`distance_angle` 倒角支持 `auto_planar_neighbor` 与逐边 `angle_reference`、`edges` 统一 `type_name`/`midpoint_mm`、`creo_inspect_model` `fields` 投影与 Creo 10 预览隐藏坐标系、清理 `creo_capabilities` 类型 `repr` 泄露并修正 `server.py` / `JpegOptions` / `summary_job` 与 `creo-modeling` 手册；Creo 10 实机 5/5 通过（六角 25° 倒角 `ΔV = -229.715389 mm³` 与解析误差 `0.000000 mm³`）。
- 2026-12-19（v0.90.0）：发布 `v0.90.0` MINOR，交付 `BUG-312`、`FEAT-183`–`FEAT-186`（移入[完成档案](BACKLOG_COMPLETED.md)）：修复 `assembly_pattern` SO(3) 旋转合成与 `rotation_matrix` 保留，新增 `transform_13` 直传与 `CHIRAL_MIRROR_TRANSFORM` 手性诊断、`arc_slot`、`extrude.start_offset`、`axis_pattern.full_circle`/`total_angle_deg`、同计划 `revolve` 镜像、`surface_type_summary` 按面型汇总（含 `ProSrftype` 枚举解码），以及 3 篇新配方（总数 11→14）与 `creo-modeling` 三篇参考手册；Creo 10.0.0.0 实机零件与装配端到端通过（零件体积差 `0.0010 mm³`、`surface_type_summary` 面积和误差 `0.000000 mm²`）。
- 2026-12-18（v0.89.1）：发布 `v0.89.1` PATCH，交付 `BUG-311`（移入[完成档案](BACKLOG_COMPLETED.md)）：修复 `FEAT-113` 查询索引 500 条目基准单测在普通 Windows 下的确定性失败（改为零读盘/索引解析计数等确定性断言并增加 `CREO_MCP_ENFORCE_PERF_BENCH`/`CREO_MCP_SKIP_PERF_BENCH` 开关），延迟 `query_index._scan_target_files` `Path` 构造，将 `test_feat113_query_index` 纳入 `tools/package.py` 的 `CLEAN_TREE_SMOKE_MODULES` 解压冒烟，并同步开发/建模 skill。
- 2026-12-17（v0.89.0）：三路并行合流发布 `v0.89.0` MINOR，交付 `FEAT-113`、`FEAT-137`、`FEAT-182`、`DEV-141`（移入[完成档案](BACKLOG_COMPLETED.md)）：扩充 5 篇零件族配方与视觉自检闭环、`creo_capabilities` 支持 `offset:limit`、`list_jobs`/`list_models` 增量索引与异常飞行记录器、统一声明式 `ResultProjector` 及 `generic_dispatch.cpp` 静态分派注册表（Creo 10 重编 `creo_worker.exe` 全量黑盒 `run_id=c5dd1e` 56/56 通过）。
- 2026-12-17（v0.88.0）：合并并发布 `v0.88.0` MINOR，完成 `DEV-136`–`DEV-140`、`BUG-309`、`BUG-310` 交付（移入 [完成档案](BACKLOG_COMPLETED.md)）：建立 56 场景公开 MCP 黑盒自动化回归体系（`run_id=5b0c68` 56/56 通过）、9 大功能域 [功能能力地图](CAPABILITY_MATRIX.md) 与轻量化台账流程（废止 WorkBuddy/多 Creo 前置门槛并简化 `release_integrity` 门禁），修复 `creo_execute_ir` 二次校验拒绝与已核验发布归档门禁误拒。
- 2026-12-17（DEV-139、BUG-309、BUG-310）：新增第二批 32 个黑盒场景（`s25`–`s56`，全量 `run_id=5b0c68` 56/56 在 Creo 10 实机通过），并修复 `creo_execute_ir` 二次校验拒绝与已核验发布事后归档打包门禁误拒。
- 2026-12-17（v0.87.1）：修复 `v0.87.0` 新增实机脚本 Ruff 回归，全库 0 风格问题并发布 GitHub Release `v0.87.1`。

## 历史资料

- [功能能力地图](CAPABILITY_MATRIX.md) · [完成档案](BACKLOG_COMPLETED.md) · [开发入口](DEVELOPMENT.md)
- 完整 485 份历史工作卡、`0.82.0`–`0.87.0` 发布记录与改版前 497 行全量台账，永久保存在 Git 标签 `archive/pre-feature-ledger-v0.87.1`（更早历史保留在 `archive/pre-docs-cleanup-v0.82.1` 与 `archive/pre-docs-cleanup-v0.60.1`）。
