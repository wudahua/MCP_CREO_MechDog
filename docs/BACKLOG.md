# 统一开发台账（按功能域）

最新正式版 **0.104.0**（2026-12-23 MINOR，公开工具 130 / 默认 compact 20，内置种子 12 枚，重编 `creo_worker.exe`）。交付 `FEAT-228`：SolidWorks ↔ Creo 双向特征级互转（M1–M7 + P2 对齐 SW `v0.17.4` + P3 SW 2026 ↔ Creo 10 实机联调）。新增 MechDog Exchange Profile `1.0.0`（双 `schema_version` 白名单 `crosscad-ir/1.0` / `0.8.0-mechdog-draft`、32 节点词表为 SW `v0.17.4` 49 词表的子集并显式声明 17 个扩展节点）、C1 18 Core 零件节点离线确定性编译与失败关闭 GAP 拒收、原生只读 plan op `export_ir_source` 与 `normalize_creo_ir_source`（含 Mode B 外部基线对比）、`compile_assembly_fixed` + `compile_assembly_mates` 四阶段装配管线、几何基线对比与跨内核噪声底标定 `calibrated_sw2026_creo10` 冻结严格容差、`creo-ir/1.0` 弃用警告按 D19 保留，以及纯 MIT 离线 CI、R9/R12 门禁与 `creo-modeling` `crosscad_interop.md` 手册。详见[版本说明](release-notes/RELEASE_NOTES_0.104.0.md)。

## 使用与计数

- **轻量规则（DEV-140）**：本台账只追踪**真正待办或尚未合入发版**的事项，按 9 大功能域分组；日常小缺陷/小改进直接记一行（可不建独立 `docs/work-items/<ID>.md`），仅跨模块/大改动按需建卡。
- **验收标准**：本地自动化门禁（`tools/dev_check.py` + `tools/blackbox/` 公开 MCP 黑盒 / Creo 10 实机）+ AI Agent 实际建新模型、视觉与几何合理即可关闭；已取消 WorkBuddy 人工黑盒与 Creo 9/12.4 跨版本对照门槛（收到新反馈再开新缺陷）。

当前唯一 ID **24**（BUG **1**、FEAT **23**、DEV **0**）；按功能域统计如下（供 `tools/check_backlog_counts.py` 自检）：

| 当前分类 | 唯一 ID 数 |
| --- | --- |
| 草图与约束 | 2 |
| 基础实体与特征编辑 | 2 |
| 圆角与倒角 | 1 |
| 阵列、镜像与多实体 | 2 |
| 曲面、放样与种子库 | 2 |
| 钣金 | 1 |
| 装配与干涉 | 1 |
| 工程图、检测与视觉预览 | 1 |
| MCP 协议、IR 与工程治理 | 12 |

## 草图与约束

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-114 | P2 | 待规划 | 未排期 | 同草图相切/相交轮廓 2D 布尔外环合并进阶用例与 `feature_state delete` 自动处理伴随基准面。 |
| BUG-165 | P1 | 待规划 | 未排期 | 复杂多实体 B 样条极少见“内核判未闭合”场景下的共享顶点/端段合并增强。 |

## 基础实体与特征编辑

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-181 | P3 | 待规划 | 未排期 | 评估原生 `PRO_E_HELICAL_SWEEP` 连续解析螺旋特征（对比当前稳定的 `helical_sweep`，按需决策）。 |
| FEAT-123 | P2 | 待规划 | 未排期 | 评估独立修饰螺纹特征 `cosmetic_thread`（`PRO_FEAT_THREAD`）元素树与选面契约。 |

## 圆角与倒角

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-040 | P2 | 待规划 | 未排期 | 评估变半径圆角与复杂边界过渡收尾控制；当前恒定半径与全圆圆角保持稳定。 |

## 阵列、镜像与多实体

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-032 | P2 | 待规划 | 未排期 | 评估 Creo 原生曲线驱动阵列 `PRO_GENPAT_CRV_DRIVEN`（现有 `curve_array_extrude` 与 `linear_pattern` 已可用）。 |
| FEAT-098 | P1 | 待规划 | 未排期 | 关联式特征镜像（修改阵列/源尺寸后镜像侧随动更新，避开已知 `PRO_FEATURE` 挂死路径）。 |

## 曲面、放样与种子库

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-094 | P2 | 待规划 | 未排期 | 评估已有零件免常驻回调追加 loft 路线以及 7+ 截面/导线放样边界扩展。 |
| FEAT-101 | P1 | 待规划 | 未排期 | 评估边界混合原生 `resident_panel` 与曲率连续控制扩展（基础多截面放样与离散 G2 检测已可用）。 |

## 钣金

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-119 | P2 | 待规划 | 未排期 | 复杂钣金折边/角部让空下游切除稳定性补充（首壁、弯边、`flange_profile` 已可用并过 `s24`/`s55`）。 |

## 装配与干涉

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-124 | P2 | 待规划 | 未排期 | 大装配同源零件冻结快照复用与复杂约束恢复增强。 |

## 工程图、检测与视觉预览

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-013 | P2 | 待规划 | 未排期 | 工程图剖视图、局部放大图与自动 BOM 明细表（基础视图与标注已过 `s56`）。 |

## MCP 协议、IR 与工程治理

| ID | 优先级 | 状态 | 目标版本 | 简短目标 / 下一步 |
| --- | --- | --- | --- | --- |
| FEAT-021 | P1 | 待规划 | 未排期 | 受控长任务安全取消契约与通道中断恢复状态机（如后续确有长操作刚需再实施）。 |
| FEAT-229 | P1 | 分支验证通过（未合入、未发版） | P5-B1 | `loft` 纳入 C1 自动编译（受限同轴 2 截面直纹）：恰好 2 个互异更早草图剖面且轮廓中心横向偏心 ≤0.05 mm、平行平面沿法向严格单调、`interpolation` 省略/`straight`、boss 合并默认实体 → 原生 `LoftOp`（路线 B，运行期仍需常驻回调就绪）；>2 截面、`smooth`、偏心（>0.05 mm）、引导线/闭合/切薄/切向控制/非合并均报 `GAP_EXT_PRECONDITION_FAILED`（`native_called=false`）。分支实机：同轴 loft 2/2 `geometry_equivalent` 且保存重载通过；含真实 AyakXYZ 偏心 loft（约 0.694 mm 偏心）在内 5/5 负例实机 fail-closed |
| FEAT-230 | P1 | 分支验证通过（未合入、未发版） | P5-B1 | `sweep` 纳入 C1 自动编译：固定截面无扭转、无引导线/薄壁 + 简单平面线弧开放路径 + 紧邻剖面草图（过路径起点且垂直起点切向）或 `circular_diameter` → 原生 `sweep` op；高级选项 fail-closed GAP。分支实机：4/4 `geometry_equivalent`（圆截面弯管、矩形 L 杆、`circular_diameter` 销、扫掠切槽）且 `native_executed`/`saved_reloaded` 全通过 |
| FEAT-231 | P1 | 待办 | P5 后续批次 | P5-B2 钣金常规直通：`sheet_metal`、`sketched_bend`、`edge_flange` 纳入 C1，展开长差异显式标注；高级选项保持 fail-closed |
| FEAT-232 | P2 | 待办 | P5 后续批次 | P5 在 Profile 32 词表内补位（如 `surface_loft`、`trim_surface`）冲刺 C1 ≥25 节点，不扩 Profile 词表 |
| FEAT-233 | P1 | 待办 | P5 后续批次 | P5 自由曲面双向互通与 Profile 词表扩词评审：对接 SW 49 词表的 `surface_loft`、`surface_offset`、`surface_revolve`、`surface_sweep`、`trim_surface` 与 Creo 原生曲面 op；扩词须按 Minor 版本与映射矩阵/桥接契约同步升级 |
| FEAT-234 | P2 | 待办 | P5 后续批次 | P5 M3/M4 推进至 20–50 件真实 MechDog 整机装配压测，监控耗时、内存与 checkpoint 回滚 |
| FEAT-235 | P2 | 待办 | P5 后续批次 | P5 Creo→SW 草图设计意图试点：基于 C3 Spike 4 把草图关键驱动尺寸与约束写入 `sketch.constraints[]`/`sketch.dimensions[]`（坐标系变换与采样护栏）并联动 SW `sketch_mode` |
| FEAT-236 | P2 | 待办 | P5 跟踪项（D19） | D19 `creo-ir/1.0` 旧路由清理条件跟踪：仅在 `v0.104.0` 完整发版周期已过（不早于 `0.105.0`）且补齐剩余 30 节点/`semantic_ref` 等价能力后，单开 PR 移除 |
| FEAT-239 | P1 | 分支验证通过（未合入、未发版） | P5 | 复杂选区、SW 默认方向与原生深度回读。原输入编译 17/21，SW 补齐选区后 20/21 实机几何等价，重导出 17 件、复用输入 3 件，偏心放样保留 GAP。证据见 crosscad_bridge/reports/p5/feat239_live。 |
| FEAT-238 | P1 | 分支验证通过（未合入、未发版） | P5 | SW 会话与重载保护、惯量与判定、独立圆选区、矩形底面及整排镜像。SW 2026 ↔ Creo 10 复测 15/21（原 10/21），16/16 保存重载，SW 重导出 12/13 等价，复用输入 3/3。保留 5 件 GAP、1 件尺寸舍入超差，冻结容差不变。证据见 crosscad_bridge/reports/p5/feat238_live。 |
| FEAT-237 | P1 | 分支验证通过（未合入、未发版） | P5（选项 B，Core 实机硬化） | 真实 MechDog 21 件 Core 直通硬化：①`revolve` 的 `sketch_points` 轴线由 C1 同轴写入草图 `centerline`，原生命中"复用已有中心线"分支，不再向已求解草图插轴（AyakXYZ `n13` 曾因重解漂移 0.0225 mm 被 `REVOLVE_SKETCH_POINTS_DISTORTED` 拒绝）；②`move_copy_body` 单轴旋转放开（欧拉顺序无关，pivot 折算进平移 `t+(o-Ro)`），多轴仍 fail-closed；③21 件实机复跑运行器（`tools/crosscad_p5_core_realparts_live.py`，ASCII key 修复 SW 打包 `package_error`）。离线 C1 可编译 12→13；实机 13 件全部 `native_executed`/`saved_reloaded`，10 件 `geometry_equivalent`（76.9%，基线 12 件 9 通过）。遗留 3 件已定位精确指标：`3lu_pin` 主轴角 0.01199°>0.01°（体/面/包围盒/重心均 1e-9 级一致）、`cpu1_smt` 最小主惯性矩 0.145%、`ortabacakservotutucu1xyz` 体积 +0.0141%（疑似 ≤10 µm 端点焊接），冻结容差未放宽 |

## 近期动态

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
