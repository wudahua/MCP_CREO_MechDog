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

当前版本为 0.70.0（2026-12-12 MINOR，公开工具 130，内置种子 12 枚）。本版交付 2026-12-12 指甲刀跨软件实建全量 P1–P3 问题汇总修复与能力增强：无引用解析草图平面（`origin+normal/u_axis/v_axis` 直建）、多点 `datum_points` 单点名被 `through_points` 引用、`round` 统一逐边回执 `per_edge` 与 `full_round` 失败双边边距/共享面诊断、`creo_get_job` 单条超预算 op 降级摘要与 `operations_result[i]` 字段子树分页、`edge_filter` 二面角范围与共面边排除、`mirror` 跨任务已有实体拉伸特征 3D 镜像重放、巡检 `merged_counts.logical_edges`、允许归档 `failed` 模型、`mode` 参数与 `compact` 截断告警改进，以及 `creo-modeling` 调用端建模 skill。[FEAT-158](../work-items/FEAT-158.md)、[BUG-279](../work-items/BUG-279.md) · [版本说明](../release-notes/RELEASE_NOTES_0.70.0.md) · [发布记录](../validation/RELEASE-0.70.0.md)

此前的 0.69.0（2026-12-12 MINOR，公开工具 130，内置种子 12 枚）。本版交付工程图原生标注四项工具（DRW 副本导入、原生尺寸公差、形位公差框与 Ra 粗糙度，社区网友“笑哈哈”贡献并经 Creo 10 适配增强）以及两轮跨软件实建反馈修复与能力增强：特征局部包围盒、Body 稳定标签引用、斜基准面草图归一化、跨闭环相交检测与椭圆闭式面积、样条向心插值与防漂移（0.683 mm → 5.68e-14 mm）、`extrude(mode="cut")` 原生 `cut_side="outside"`、`edge_filter` 全边与排除相切边，以及圆角降级回执与工程图重载/热连接稳定性修复。[FEAT-155](../work-items/FEAT-155.md)–[FEAT-157](../work-items/FEAT-157.md)、[BUG-277](../work-items/BUG-277.md)、[BUG-278](../work-items/BUG-278.md) · [版本说明](../release-notes/RELEASE_NOTES_0.69.0.md) · [发布记录](../validation/RELEASE-0.69.0.md)

此前的 0.68.0（2026-12-12 MINOR，公开工具 126，内置种子 12 枚）。本版交付越野车车轮总成跨软件 TXT-only 实建反馈修复与性能优化：修复 `check_interference` 零干涉误回退 AABB 误报与 Creo 10 跨装配缓存串读（`PRO_FIT_PART` + 窗口激活）、`creo_get_job(detail="poll"/"compact")` 透出干涉裁决字段、新增独立只读工具 `creo_check_interference`，以及 `set_material` 纯材料变更轻量化免重复全量巡检（183 特征零件 56.2 s → 1.47 s，提速 38.3×）与改用非弃用 `ProMaterialPropertySet` 修复已有材料更新报 `-2`。[BUG-276](../work-items/BUG-276.md)、[FEAT-154](../work-items/FEAT-154.md) · [版本说明](../release-notes/RELEASE_NOTES_0.68.0.md) · [发布记录](../validation/RELEASE-0.68.0.md)

此前的 0.67.0（2026-12-11 MINOR，公开工具 125，内置种子 12 枚）。本版交付建模提速三件套与娃娃机 16 零件/49 实例装配反馈修复：常驻热连接 `creo_worker.exe daemon`（90 s 空闲休眠、跨单状态清零与无感冷启动降级，`connect_ms` 4.7s→0 ms）、MCP 提交 12 s 有界内联短等待与只读免截图、`creo_server_info` 版本漂移直显、`tools/mcp_gate.py` 真机几何回归与分阶段测速门禁、孔特征同计划 `feature_face`/`point_on_face` 定位、端点选择器 `nearest_candidates`、圆角/倒角 `expected_material_delta_mm3` 量级断言及回调三行排查清单。[DEV-125](../work-items/DEV-125.md)、[FEAT-150](../work-items/FEAT-150.md)–[FEAT-153](../work-items/FEAT-153.md)、[BUG-275](../work-items/BUG-275.md) · [版本说明](../release-notes/RELEASE_NOTES_0.67.0.md) · [发布记录](../validation/RELEASE-0.67.0.md)

此前的 0.66.0（2026-12-11 MINOR，公开工具 125，内置种子 12 枚）。本版交付 4 项 2026-12-11 越野车车轮 v1.8 实测反馈修复与能力增强：草图 `type="offset"` 2D 曲线链偏置实体（含凹侧 `R ≤ distance` 退化圆角自动收尖与端点封口）及薄壁特征 `material_side_probe` 侧向/半径探测、独立材质工具 `creo_set_material`、草图提交回执默认 `compact` 瘦身与 `>180°` 大弧/自交顶层 `warnings[]`、`creo_delete_feature(purge_label=true)` 标签释放与墓碑冲突原因，以及 `counts.pattern_instances`/`native_feature_nodes` 拆分。[FEAT-146](../work-items/FEAT-146.md)–[FEAT-149](../work-items/FEAT-149.md) · [版本说明](../release-notes/RELEASE_NOTES_0.66.0.md) · [发布记录](../validation/RELEASE-0.66.0.md)

此前的 0.65.0（2026-12-11 MINOR，公开工具 124，内置种子 12 枚）。本版交付 9 项 2026-12-11 实机反馈修复与建模能力增强：修复 `creo_recolor_assembly` 跨编译单元 `static` 全局变量死锁、修复 `creo_revolve` `sketch_points` 轴触发 `autodim` 致闭合截面失真、补齐 `creo_revolve` 单侧薄壁 `thin_side` 与独立特征删除工具 `creo_delete_feature`、`edge_filter.merge_same_circle`、`round`/`chamfer` `dry_run` 只读预演、零件六向 `bounding_box_extremes`、`axis_pattern` 回执与告警、`shell.remove_surfaces` 圆柱几何选择器与 `surfaces` 过滤，以及薄壁旋转退化圆弧诊断与 `compact` 透出修复。[BUG-271](../work-items/BUG-271.md)–[BUG-274](../work-items/BUG-274.md)、[FEAT-141](../work-items/FEAT-141.md)–[FEAT-145](../work-items/FEAT-145.md) · [版本说明](../release-notes/RELEASE_NOTES_0.65.0.md) · [发布记录](../validation/RELEASE-0.65.0.md)

此前的 0.64.1（2026-12-11 PATCH，公开工具 123，内置种子 12 枚）。本版收紧 `release_integrity.validate_release_body()` 发布说明自证门禁，强制要求 GitHub Release 正文同时包含源码包与种子包各自对应的真实 sidecar SHA256（保留陌生 64-hex 拒绝），补齐单元与 CLI 无摘要负例回归，并在 POSTCHECK 补注 `0.61.4`/`0.61.5`/`0.61.7` 历史正文无摘要说明。[BUG-270](../work-items/BUG-270.md) · [版本说明](../release-notes/RELEASE_NOTES_0.64.1.md) · [发布记录](../validation/RELEASE-0.64.1.md)

此前的 0.64.0（2026-12-10 MINOR，公开工具 123，内置种子 12 枚）。本版在保留现有 PTC Creo Pro/TOOLKIT C++ 执行器与自由曲面接口的前提下，新增 C++ 执行入口状态守卫（Win32 互斥锁、`ProModeCurrentGet` 草绘挂起拦截、活跃模型与句柄校验、结构化前置拒绝错误码）、独立批量特征 JSON IR 工具 `creo_execute_ir` 与 C++ `ProGeomitem` 语义解析器 `semantic_ref`（包围盒/法向/邻接法向/曲线长度与 `RESOLVED`/`AMBIGUOUS`/`UNRESOLVED` 三态），以及复杂自由曲面/扫掠/IR 工艺配方懒加载工具 `creo_get_recipe`（含 MCP Resource `creo://recipes/{topic}`）与默认 System Prompt 精简。[FEAT-139](../work-items/FEAT-139.md)、[FEAT-140](../work-items/FEAT-140.md)、[DEV-124](../work-items/DEV-124.md) · [版本说明](../release-notes/RELEASE_NOTES_0.64.0.md) · [发布记录](../validation/RELEASE-0.64.0.md)

此前的 0.63.0（2026-12-10 MINOR，公开工具 121，内置种子 12 枚）。本版交付 23 份建模规格书能力缺口补齐（Wave 1–3：草图型值点样条/多边形/旋转椭圆、拉伸双向 `to_surface`、`helical_sweep` 螺旋扫描、2D 线性阵列与 `curve_array_extrude`、`body_pattern`、放样防扭曲与 `edge_filter.feature`、3D `composite_curve`、180° 钣金折弯、`assembly_pattern`/`replace_component`/`check_interference`/`set_material` 与 `angle`/`tangent`/`perpendicular` 约束）及 2026-12-10 反馈批次（`full_round` 边对/面组全圆圆角、退化全圆诊断、包络弦高容差、`circle_policy="largest_arc"`、输入精度容差、`discard_new`、`creo_get_job(detail="summary")` 与装配包围盒分页、引用文档补齐）。[FEAT-138](../work-items/FEAT-138.md)、[FEAT-124](../work-items/FEAT-124.md)、[FEAT-123](../work-items/FEAT-123.md)、[FEAT-032](../work-items/FEAT-032.md)、[FEAT-135](../work-items/FEAT-135.md)、[FEAT-136](../work-items/FEAT-136.md)、[BUG-164](../work-items/BUG-164.md)、[BUG-267](../work-items/BUG-267.md)、[BUG-268](../work-items/BUG-268.md)、[BUG-269](../work-items/BUG-269.md)、[FEAT-132](../work-items/FEAT-132.md)、[FEAT-133](../work-items/FEAT-133.md)、[FEAT-134](../work-items/FEAT-134.md)、[DEV-122](../work-items/DEV-122.md)、[DEV-123](../work-items/DEV-123.md) · [版本说明](../release-notes/RELEASE_NOTES_0.63.0.md) · [发布记录](../validation/RELEASE-0.63.0.md)

此前的 0.62.2（2026-12-09 PATCH，公开工具 121，内置种子 12 枚）。本版增强圆角/倒角边选择与失败诊断：`edge_filter` 新增 `expected_count_mode`（`exact`/`at_least`/`closest`，配 `near_point_mm`）与命中数不符时逐边长度/端点摘要，`round`/`chamfer` 新增 `on_reference_failure="skip_failed"` 逐边降级与 sequential 失败逐 reference 探测，`reference_mode` 接受 `batch` 别名，`inspection_summary` 新增 `round_chamfer_inventory`，`creo_inspect_model(edges)` 补边长与圆弧半径，references 能力页分页预算放宽。[BUG-263](../work-items/BUG-263.md)、[BUG-264](../work-items/BUG-264.md)、[BUG-265](../work-items/BUG-265.md)、[BUG-266](../work-items/BUG-266.md)、[FEAT-130](../work-items/FEAT-130.md)、[FEAT-131](../work-items/FEAT-131.md)、[DEV-121](../work-items/DEV-121.md) · [版本说明](../release-notes/RELEASE_NOTES_0.62.2.md) · [发布记录](../validation/RELEASE-0.62.2.md)

此前的 0.62.1（2026-12-09 PATCH，公开工具 121，内置种子 12 枚）。本版统一 `creo_session_status` 与 `creo_callback_status` 的源码变更判定源、补充 `creo_round` 失败分类与 `geometry_selector` 部分圆弧端点/空匹配最近候选边诊断，并补齐草图坐标容差提示、主轴平面三元组声明与多体并集文档对齐。[BUG-260](../work-items/BUG-260.md)、[BUG-261](../work-items/BUG-261.md)、[BUG-262](../work-items/BUG-262.md) · [版本说明](../release-notes/RELEASE_NOTES_0.62.1.md) · [发布记录](../validation/RELEASE-0.62.1.md)

此前的 0.62.0（2026-12-09 PATCH，公开工具 121，内置种子 12 枚）。本版新增只读点在实体内与射线材料区间探测工具 `creo_probe_points`，修复 `extrude cut` 必填元素树、内核再生失败透传与对称切建议、`feature_state` 同计划新建特征操作，以及 `poll` 视图去重与 section 引导。[FEAT-129](../work-items/FEAT-129.md)、[BUG-257](../work-items/BUG-257.md)、[BUG-258](../work-items/BUG-258.md)、[BUG-259](../work-items/BUG-259.md) · [版本说明](../release-notes/RELEASE_NOTES_0.62.0.md) · [发布记录](../validation/RELEASE-0.62.0.md)

此前的 0.61.3（2026-12-08 PATCH，公开工具 120，内置种子 12 枚）。本版修复启动循环中途拉起新 Creo 后未顺延连接预算导致探针即刻超时、WorkBuddy 受限宿主下同步只读通道报 `-4`、首次 `creo_new_loft_part` 窗口激活 `-8` 竞态，以及零去料切除的 B 样条与缺失目标实体诊断。[BUG-247](../work-items/BUG-247.md)、[BUG-248](../work-items/BUG-248.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.3.md) · [发布记录](../validation/RELEASE-0.61.3.md)

此前的 0.61.2（2026-12-08 PATCH，公开工具 120，内置种子 12 枚）。本版修复 `creo_capabilities` 会话已验证族统计 `verified_in_session_count` / `verified_in_session_families` 在分离 runner 下恒为 0 及非同名族无法按 `operations` 匹配的问题（MCP-9）。[BUG-246](../work-items/BUG-246.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.2.md) · [发布记录](../validation/RELEASE-0.61.2.md)

此前的 0.61.1（2026-12-08 PATCH，公开工具 120，内置种子 12 枚）。本版交付原生 46 TU 增量编译与核心 Python 模块按域拆分、仓库与发布包再瘦身及安全清理工具、`-11` 会话重启恢复指引与面板三连验收、草图偏差拒收二次释放挂起修复、零去料前序切割诊断提示、嵌套链接门禁补齐及 `creo_create_sketch` 圆弧输入字段保真补修。[DEV-117](../work-items/DEV-117.md)、[DEV-118](../work-items/DEV-118.md)、[DEV-119](../work-items/DEV-119.md)、[DEV-120](../work-items/DEV-120.md)、[BUG-214](../work-items/BUG-214.md)、[BUG-220](../work-items/BUG-220.md)、[BUG-217](../work-items/BUG-217.md)、[BUG-243](../work-items/BUG-243.md) 与 [BUG-246](../work-items/BUG-246.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.1.md) · [发布记录](../validation/RELEASE-0.61.1.md)

此前的 0.61.0（2026-12-06 MINOR，公开工具 120，内置种子 12 枚）。本版交付钣金法兰原生 `bend_position`（含 `bend_outside`）、折弯 `dry_run` 试探与余量回执、`sheetmetal_attached_wall` 多边形 `profile`、`round`/`chamfer` 批量几何选边 `edge_filter`、近共线三点圆弧退化告警与 `fallback_to_line`、开放轮廓诊断增强、会话已验证族计数及工作区历史文档瘦身。[FEAT-125](../work-items/FEAT-125.md)、[BUG-246](../work-items/BUG-246.md) 与 [DEV-116](../work-items/DEV-116.md) · [版本说明](../release-notes/RELEASE_NOTES_0.61.0.md) · [发布记录](../validation/RELEASE-0.61.0.md)

此前的 0.60.1（2026-12-06 PATCH，公开工具 120，内置种子 12 枚）。本版交付含弧刚体求解去多余自动标注、`auto` 含弧坐标求解与挂死会话强制拉起，以及多特征链式镜像、同计划圆角/倒角镜像展开、圆孔接缝点圆柱接缝边过滤与装配 `component_bounds`/`component_cylindrical_axes` 分段分页。[BUG-244](../work-items/BUG-244.md) 与 [BUG-245](../work-items/BUG-245.md) · [版本说明](../release-notes/RELEASE_NOTES_0.60.1.md) · [发布记录](../validation/RELEASE-0.60.1.md)

此前的 0.60.0（2026-12-06 MINOR，公开工具 120，内置种子 12 枚）。交付含弧坐标轮廓的刚体求解与显式重定圆心、共点弧输入诊断、插值样条标注提示与有界自动标注、可恢复的托管模型归档，以及位姿分页与 `creo_get_job(detail="poll")` 轻量轮询。[BUG-242](../work-items/BUG-242.md)、[FEAT-122](../work-items/FEAT-122.md)、[FEAT-023](../work-items/FEAT-023.md) 与 [BUG-236](../work-items/BUG-236.md) · [版本说明](../release-notes/RELEASE_NOTES_0.60.0.md) · [发布记录](../validation/RELEASE-0.60.0.md)

此前的 0.59.0（2026-12-05 MINOR，公开工具 119，内置种子 12 枚）。交付钣金局部折弯与成形加料直接能力（`sheetmetal_flange.auto_relief`、`sheetmetal_bend.height` 自由边折边、`sheetmetal_attached_wall`）、监视器支架 TXT 反馈收口、草图三点圆弧与失败诊断、装配级几何审计、mid-plan `save` 拒绝与 `sheetmetal_flange_profile` 实机解锁。[BUG-240](../work-items/BUG-240.md)、[BUG-241](../work-items/BUG-241.md)、[FEAT-119](../work-items/FEAT-119.md)、[FEAT-120](../work-items/FEAT-120.md)、[FEAT-121](../work-items/FEAT-121.md) 与 [DEV-078](../work-items/DEV-078.md) · 版本说明 · 发布记录

此前的 0.58.0（2026-12-04 MINOR，公开工具 118，内置种子 12 枚）。交付放样导线与截面折线的交点和顺序预检、接缝双向采样 G1 相切判定、G2 曲率差检查与开放边自动配对。[FEAT-099](../work-items/FEAT-099.md) 与 [FEAT-101](../work-items/FEAT-101.md) · 版本说明 · 发布记录

此前的 0.57.0（2026-12-03 MINOR，公开工具 118，内置种子 12 枚）。交付 [BUG-237](../work-items/BUG-237.md)–[BUG-239](../work-items/BUG-239.md) 与 [FEAT-117](../work-items/FEAT-117.md)–[FEAT-118](../work-items/FEAT-118.md)（实体 `loft` 任意平行截面/闭合预检与面板取消/包围盒与顶点对应防扭曲后验、`plan_file` `PLAN_FILE_NOT_ARRAY` 结构化工具错误、再生失败特征名与原因、原生质量属性回退与完整 `inertia` 惯性张量、`sweep` 截面帧文档与偏差校验、切除多实体作用域 `scope.body_ids`、特征级与 `quilt_feature` 镜像及 `inspect quilts` 暴露 `id`/`name`、对称带拔模自动拆分与圆角自交预检、同草图相接闭合环自动并集、轻量 `status` 视图、`feature_state` 默认包含依赖及 `round` 集合链标记/装配副本口径）。版本说明 · 发布记录

此前的 0.56.0（2026-12-03 MINOR，公开工具 118，内置种子 12 枚）。交付 [BUG-230](../work-items/BUG-230.md)–[BUG-236](../work-items/BUG-236.md) 与 [FEAT-115](../work-items/FEAT-115.md)–[FEAT-116](../work-items/FEAT-116.md)（`axis_pattern`/`linear_pattern` 体积回执与 `identical` 未合并告警、多组 `round` 一次性巡检缓存与 `reference_mode="sequential"` 及探测心跳、`full_circle: true` 严格整圆校验、`revolve` 缺中心线 `REVOLVE_AXIS_MISSING`、`operations_received`/`operations_accepted` 与计划示例、`arc`/`plane` 字段建议、`creo_get_job` 精简轮询建议、显式 `rotation_input="orthonormalize"` 及独立工具 `creo_linear_pattern`）。版本说明 · 发布记录

此前的 0.55.1（2026-12-03 PATCH，公开工具 117，内置种子 12 枚）。交付 [BUG-221](../work-items/BUG-221.md)–[BUG-229](../work-items/BUG-229.md) 与 [FEAT-112](../work-items/FEAT-112.md)（拉伸 `through_all`/对称总深与 `draft_angle` 收缩退化预检、草图焊接参数耦合与斜壁 `u_axis`/`v_axis` 推导规则、`creo_list_components` 非法字段诊断、`creo_get_job(detail="full")` 每页顶层 `saved_file_reloaded_and_verified`、`creo_new_loft_part` `snap_endpoints`/`weld` 预检修复、`BLEND_CALLBACK_SETUP_REQUIRED` 12 枚种子与装配替代路径、`rotation_matrix` 客户端正交化示例及 `creo_get_job` 长任务/`sections=[]` 说明）。版本说明 · 发布记录

此前的 0.55.0（2026-12-02 MINOR，公开工具 117，内置种子 12 枚）。交付 [FEAT-106](../work-items/FEAT-106.md)–[FEAT-110](../work-items/FEAT-110.md)（草图 `rounded_rectangle`/`slot`、`creo_new_loft_part(response_detail="compact")`、`ExtrudeOp.b_spline_cut_approximation_segments`、原生 `ExtrudeOp.draft_angle`、`ExtrudeOp.mirror_plane`、单零件分色 `creo_recolor_part` 及 12 枚验证种子）与 [FEAT-086](../work-items/FEAT-086.md)/[FEAT-029](../work-items/FEAT-029.md)（`creo_surface_loft(mode="preflight_references")` 离线端点预检与放样前就绪诊断）。版本说明 · 发布记录

此前的 0.54.2（2026-12-02 PATCH，公开工具 116）。交付 [FEAT-105](../work-items/FEAT-105.md) 草图 `Arc` 端点坐标构造（`center + start + end + dir`）与 `execute_plan` / `axis_pattern` 引导完善。版本说明 · 发布记录

此前的 0.54.1（2026-12-01 PATCH，公开工具 116）。交付 [BUG-216](../work-items/BUG-216.md) `geometry_selector(point_mm)` 支持样条边匹配、[BUG-218](../work-items/BUG-218.md) `datum_feature` 支持系统默认基准面名 `RIGHT`/`TOP`/`FRONT` 回退，以及 [BUG-219](../work-items/BUG-219.md) 回调就绪状态口径统一。版本说明 · 发布记录

此前的 0.54.0（2026-12-01 MINOR，公开工具 116）。交付 [FEAT-096](../work-items/FEAT-096.md) 快照近邻曲线边折线与只读工具 `creo_measure_edge_nearest`、[FEAT-030](../work-items/FEAT-030.md) 种子文件头版本与同哈希历史披露、[FEAT-103](../work-items/FEAT-103.md) 模型列表按状态过滤、[FEAT-104](../work-items/FEAT-104.md) 组件按 `label` 移除、[BUG-205](../work-items/BUG-205.md) release 41 元素树前置拒绝修正，以及 [BUG-212](../work-items/BUG-212.md) `creo_axis_pattern.regen_method`、[BUG-213](../work-items/BUG-213.md) 最近点入口严格校验、[BUG-215](../work-items/BUG-215.md) 桌面脱离恢复 runner 崩溃修复。版本说明 · 发布记录

此前的 0.53.0（2026-12-01 MINOR，公开工具 115）。交付 [FEAT-099](../work-items/FEAT-099.md) 面质量体检（`creo_inspect_surface_quality`）、[FEAT-100](../work-items/FEAT-100.md) 空间曲线（`creo_curve_from_points` / `creo_curve_two_projections`）、[FEAT-101](../work-items/FEAT-101.md) 放样预检/面板方向报告（3A/3B）、[BUG-210](../work-items/BUG-210.md) 面板退出括号重复注册修复，以及 [FEAT-102](../work-items/FEAT-102.md) 修剪/合并按点保留区域（步骤 1、2、3a 与 3b API）。版本说明 · 发布记录

此前的 0.52.0（2026-11-30 MINOR，公开工具 112）。交付 [FEAT-096](../work-items/FEAT-096.md) 近邻查询距离来源/最近点/跳过计数披露，以及 [FEAT-097](../work-items/FEAT-097.md) `geometry_selector` 按两侧邻面取交线选边（`on_faces` + `length_range_mm` + `expected_count`）。版本说明 · 发布记录

此前的 0.51.1（2026-11-29 PATCH，公开工具 112）。交付 [BUG-014](../work-items/BUG-014.md)/[BUG-196](../work-items/BUG-196.md)/[BUG-201](../work-items/BUG-201.md)/[DEV-115](../work-items/DEV-115.md) 审查 P1 收尾，以及 [BUG-204](../work-items/BUG-204.md)、[BUG-207](../work-items/BUG-207.md)、[BUG-187](../work-items/BUG-187.md)、[BUG-153](../work-items/BUG-153.md)、[BUG-208](../work-items/BUG-208.md)、[BUG-205](../work-items/BUG-205.md)、[FEAT-072](../work-items/FEAT-072.md) 等 0.50 系列反馈七卡。版本说明 · 发布记录

此前的 0.51.0（2026-11-28 MINOR，公开工具 112）。交付 [BUG-014](../work-items/BUG-014.md)、[BUG-196](../work-items/BUG-196.md)、[BUG-204](../work-items/BUG-204.md) 与 [BUG-201](../work-items/BUG-201.md)/[BUG-193](../work-items/BUG-193.md) 的回读与能力页收尾。版本说明 · 发布记录

此前的 0.50.1（2026-11-28 PATCH，公开工具 112）。交付 [DEV-114](../work-items/DEV-114.md) 的 Windows CI runner 工厂识别修复。版本说明 · 发布记录

此前的 0.50.0（2026-11-28 MINOR，公开工具 112）。交付 [BUG-202](../work-items/BUG-202.md)–[BUG-209](../work-items/BUG-209.md)、[DEV-113](../work-items/DEV-113.md)、[FEAT-094](../work-items/FEAT-094.md) 与 [FEAT-095](../work-items/FEAT-095.md)。版本说明 · 发布记录

此前的 0.48.4（2026-11-28 PATCH）。[DEV-112](../work-items/DEV-112.md) 精简开发文档与台账。版本说明 · 发布记录

此前的 0.48.3（2026-11-27 PATCH）。交付 [DEV-108](../work-items/DEV-108.md)–[DEV-111](../work-items/DEV-111.md) 四项工程优化，并补齐 [BUG-131](../work-items/BUG-131.md) 在 Creo 10.0.0.0 上的 `revision == 0` 新装配收尾实机验收。 版本说明 · 发布记录

此前的 0.48.2（2026-11-27 PATCH，公开工具 112）。Windows CI 在整个 Python 作业中启用 UTF-8，使离线检查能输出中文 JSON 并继续运行全量单测。 版本说明 · 发布记录

此前的 0.48.1（2026-11-27 PATCH，补修 [BUG-196](../work-items/BUG-196.md) 分拆 `inspection_ref` 零件快照 `surfaces[].area_mm2` 过期检出与装配体 `merged_counts` 误报，并合入交付 [DEV-106](../work-items/DEV-106.md) 三批台账整理与 115 份活跃非冻结文档 364 处迁移断链修复，公开工具 112）。 版本说明 · 发布记录

此前的 0.48.0（2026-11-27 MINOR，交付 [BUG-196](../work-items/BUG-196.md) 只读快照回写与过期字段提示、[BUG-197](../work-items/BUG-197.md) 包围盒口径/compact 摘要/示例/健康拆分与 [DEV-105](../work-items/DEV-105.md) 发布后回填门禁，同步合入 [DEV-103](../work-items/DEV-103.md) 校验冷数据归档剥离，公开工具 112）。 版本说明 · 发布记录

此前的 0.46.1（2026-11-26 PATCH，交付 [BUG-193](../work-items/BUG-193.md) 的提交前零锁 callback 预检，公开工具 111）。 版本说明 · 发布记录

此前的 0.46.0（2026-11-26 MINOR，交付 [BUG-192](../work-items/BUG-192.md)、[FEAT-090](../work-items/FEAT-090.md)、[BUG-193](../work-items/BUG-193.md) 与 [DEV-102](../work-items/DEV-102.md)，公开工具 111）。 版本说明 · 发布记录

此前的 0.45.2（2026-11-26 PATCH，交付 DEV-002 的服务包化、新安装入口与 AI Agent 兼容说明，公开工具 111）。 版本说明 · 发布记录

此前的 0.45.1（2026-11-25 PATCH，交付 BUG-130 的 STL 细化、接缝与诊断，公开工具 111）。 版本说明 · 发布记录

此前的 0.45.0（2026-11-25 MINOR，交付加料保护、实体包围盒、草图默认保真、拔模方向、基准面角度与启动探针，公开工具 111）。 版本说明 · 发布记录

0.44.1 及更早版本的逐版约定记录已归档至 版本约定历史流水账。

## 发布门槛

1. 明确本版条目、验收范围及未完成项；完成条目链接本次证据。记录受测提交和源码指纹，工作区有修改时不得仅用提交号代表源码。
2. 运行 `tools/dev_check.py`，检查所有适用单元回归。存量风格基线需显式说明，不宣称全库严格格式通过。
3. 在本机 Windows x64 / Creo 12.4.0.0 / 匹配 SDK 和编译器环境运行原生发布回归。根据改动影响选择当前和历史套件，逐项记录命令、几何断言、参数编辑、保存擦除重载与适用回滚结果。完整回归未执行时列出具体未测模块，不把旧版本通过数改标为本版通过数。
4. 核对工具列表与 `capabilities.py`、`creo_capabilities` compact/full 的支持摘要、32 KiB 分页预算、文档、版本、种子数、种子指纹及兼容矩阵。本地 `release_status` 应符合 `version.py` 的候选后缀，完整覆盖声明与远端 `update.is_prerelease` 分开核对。新增单位相关接口应列出毫米、英寸、混合和未知单位证据，保留实际单位名、换算、原始查询码；未知为 null，不把未执行查询填成成功。按用户 2026-10-15 要求，Creo 10 独立复测和双版本验收不作为发布门槛；其他环境收到具体反馈后再登记跟进。Creo 9 与匹配 Toolkit 9 已按 2026-10-16 决定纳入支持/要求范围，BUG-033 编译探测修复已实现；本机无 Creo 9 SDK，实机编译与运行时均未验收；发布说明须如实标注该状态。已有不同版本的测试事实分别保留，不跨环境外推通过。
5. 使用 `tools/package.py` 与 `tools/package_seeds.py` 制作源码和种子附件；检查分发白名单、第三方许可、配置模板、开发配置、种子及 SHA256。两个打包脚本各自在 ZIP 同目录生成 `<zip>.sha256`（内容为 `<完整 SHA256>  <文件名>` 一行），该文件是发布附件的一部分，不是本地临时产物。种子附件与源码包必须成对发布，顺序固定：先用 `tools/package_seeds.py --output <new-seed.zip>` 确定性构建种子包，把实测 SHA256 显式回填到 `docs/seed_package.json` 的 `seed_archive_sha256`（同时写 `compatible_server_version`），再重建一次确认哈希不变，最后用 `tools/package.py --seed-archive <new-seed.zip> --output <new-source.zip>` 制作源码包。**DEV-061 起 `tools/package_seeds.py` 构包后默认校验 `docs/seed_package.json`**：未回填或版本不符时保留归档、打印应回填的摘要并以非零退出（`--allow-record-mismatch` 只能用于准备回填，不得用于发布）；`tests/unit/test_seed_record_gate.py` 也在单元阶段守同一件事。`tools/package.py` 的 `--seed-archive` 是必填项：缺参、摘要不符、版本不符、两份种子清单不一致或 README 当前版本段滞后都在写出任何源码包或 stage 文件之前失败（exit 非零）。旧调用不静默猜选父目录 ZIP，须补该显式参数；从新目录解压并运行适用检查，随后在具备 SDK 的环境验收安装和建模。**DEV-075 起把「官方 `source.zip` 解压后跑全量单测」作为独立门禁**：解压目录没有 `.git/`，`local_provenance()` 等工作树来源记录允许降级为目录遍历并标记 `git_unavailable`，但测试结论必须与 git 工作树结果分开记录，不能用工作树的通过数代替源码包结论。运行方式（0.53.0 复盘，DEV-075）：新建独立 venv 后**必须在解压根目录内**执行 `python -m pip install -r requirements-dev.txt`——该文件的 `-e .` 按当前目录解析，在仓库根目录执行会把 editable 装到主检出；安装后先核对 `python -c "import creo_mechdog; print(creo_mechdog.__file__)"` 位于解压目录，再运行 `python tools/test_unit.py`。不得直接用仓库 `.venv` 跑解压树：其 editable 指向主检出，`require_entry_checkout` 会按设计拒绝（表现为大量导入失败），属于运行方式错误，不是源码包缺陷。
6. 核对实际验收源码与本次变更对应的 `main` 提交一致，从该提交建立版本标签并发布 GitHub Release，附版本说明、验收摘要、环境与范围限制。核对附件及校验和，并回填 Release 链接。发布平台标记 Pre-release 与项目成熟度一致。
7. **Release body 必须直接列出源码包与种子包的文件名及完整 SHA256，Release 附件必须固定为四个文件**（DEV-045：0.4.1～0.4.3 的好做法在 0.4.4 漏写，升级者只能去主干 `docs/validation/RELEASE-*.md` 另找一步；DEV-045/C01：0.11.7 与 0.12.0 只上传两个 ZIP，漏传两个 `.zip.sha256` sidecar）。四个附件是 `MCP_CREO_MechDog-<版本>-source.zip`、同名的 `.zip.sha256`、`MCP_CREO_MechDog-<版本>-seed-library.zip` 与同名的 `.zip.sha256`；sidecar 由打包脚本生成，文件名必须是 `<zip 文件名>.sha256`。上传命令须逐个列出四个文件，例如 `gh release create v<版本> <source.zip> <source.zip.sha256> <seed-library.zip> <seed-library.zip.sha256> --title ... --notes-file ...`；不要用 `*.zip` 通配代替清单（通配会漏掉 sidecar）。发布后用 `gh release view <tag> --json assets` 或 `tools/check_release_assets.py --tag <tag>` 核对远端恰有这四个附件、两个 sidecar 的哈希与对应远端 ZIP 摘要一致，再报告交付完成；核对结果写入发布记录。已发布 Release 与附件保持原样，不回填旧版本。**Release body 中只能出现两个 ZIP 的 SHA256（DEV-097）**：`tools/check_release_assets.py` 的 body 自证会把 body 里每个 64 位十六进制值与 sidecar 比对，证据 JSON 等非附件摘要写进 body 即判失败。版本说明若带证据摘要，发布时另组 body（`build/release-<版本>/release-body.md`：版本说明正文去掉非附件摘要 + `## 附件与 SHA256` 四条），把证据摘要改为指向仓库 `docs/validation/RELEASE-<版本>.md`，再以 `--notes-file` 上传；仓库内版本说明不受此限。
8. 文档与状态一致性逐 ID 核对：`version.py`、当前版本说明的标题与正文、[docs/DEVELOPMENT.md 当前入口](../DEVELOPMENT.md)、本文件「版本约定」段的「当前版本为 X」行、主台账（含完成档案）、本版交付 ID 的工作卡首页及远端 GitHub Release（已发布／草稿／不存在）必须一致。**“本版交付 ID”同时包含功能/接口卡（FEAT）、工程整理卡（DEV）与缺陷修复卡（BUG）**（DEV-077，对应 0.18.2 反馈 P1-1）：本版新增或扩展的能力，其 FEAT 卡首页状态与目标版本必须与 `capabilities.py`、README 和版本说明一致；DEV/工程卡与 BUG 卡同样按本版实际交付范围核对，能力已发布而卡仍写“开发中/未排期”或逐 ID 表写“无开放项 / 一致”却保留“开发中”均视为本项未通过（DEV-062，对应 0.11.0 反馈 F02 §4）。合入前按候选状态核对一次，发布后按实际状态再核对一次；不允许旧版本遗留的"未发布"描述继续出现在当前入口、主台账或版本说明首部。核对时对本版交付的每个 ID 分别记录：技术状态、实际交付版本、仍开放范围，以及卡首页／主台账／版本说明／开发入口／实际 Release 五处链接。**0.23.2 起状态只按五类比较**（DEV-083）：`delivered`（已交付）、`partial`（部分交付／待验收／待复现／已有修复／观察中／待核实）、`developing`（开发中）、`unplanned`（未排期／待规划）、`other`（技术描述，如「已实现并实机验收」，不参与一致性判定）。工作卡状态只读首页 `分类：` 行的粗体词，不读同行的证据句；逐 ID 表的「卡首页」「技术状态」按类比较，「主台账」列必须与真实台账单元格逐字一致。确需保留更保守的措辞时，在该行「差异说明」列写明原因，门禁放行并在发布记录中保留。除发布记录表内 ID 外，主台账所有 `work-items/` 活动行中状态类为 `partial`/`delivered` 的 ID 也必须与工作卡一致，不只检查本版列表。本项为手动清单核对，不为此编写新发布工具、不联网代替人工确认；`tools/check_backlog_counts.py` 只自检台账声明/表行/分类表计数一致，不替代逐 ID 人工核对（DEV-077）。
9. 相对上一正式包的身份核对：以最近一个已发布版本的正式源码包为基准，比较 `native/third_party/**` 原字节（至少含 `json.hpp` 与第三方许可）、回调指纹（沿用 `sha256-repo-lf-v1` 的 CRLF→LF 归一化算法，不因比较而改算法）、DLL 身份（loader／callback／worker 的 SHA256）与注册路径（`protk.dat`、实际注册表项及安装目录）。哈希相同只说明字节未变；内容确有变更时，按实际影响说明是否需要重新注册、迁移或重启，不以"所有哈希必须永远相同"阻止合理更新。本项同样为人工核对，不新增发布工具，不把外部报告中的字节数当作本机受测指纹。

0.2.5 的文件名和上传示例见[历史发布说明](../PUBLISH_GITHUB.md)。

### DEV-072：逐 ID 回填与发布后证据

第 8 步沿用人工清单，但必须逐行填值，不能仅写“文档已同步”。对本版涉及的每个 ID，读取主台账该行第 3 列（状态）、第 4 列（目标版本）及卡首页的状态/目标版本；在下表记录字面值与开放范围。已交付子项而整卡仍有余项时，主台账写“已交付 <版本> 子项；<具体余项> 未排期”。卡或台账仍把已发布实现写成“未实现/待规划”、已实机范围写成“未实机”，均不通过。候选态与发布后各核一次。

| ID | 主台账状态 / 目标版本 | 卡首页状态 / 目标版本 | 本版实际交付 | 仍开放范围 | 差异说明 | 一致 / 待修正 |
| --- | --- | --- | --- | --- | --- | --- |
| DEV-075 | 已交付 0.18.2 子项；本分支后续修复未发布 / 0.18.2（已发布子项） | 已交付 0.18.2 子项（离线门禁及来源降级）；本分支后续离线修复已完成、未发布 / 0.18.2（已发布子项）；后续未排期 | t07 provenance 无 git 降级、附件 asset API 二级通道、发布规范与逐 ID/POSTCHECK 回填、FEAT-059 措辞 | 本分支后续离线修复未发布；Creo 实机与远端余项开放 | — | 一致（DEV-077 回填） |
| [DEV-066](../work-items/DEV-066.md) | 部分交付，剩余待规划 / 未排期 | 部分交付 / t07 子项 0.18.2，剩余未排期 | `tools/test_t07_preview.py` 降级与源码包解压全量门禁 | 其余 `tools/` 离线驱动的 git 依赖、负例输出与前置说明 | — | 一致 |
| [FEAT-059](../work-items/FEAT-059.md) | 其它 agent 处理范围（已交付 0.18.0 子项）/ 未排期（剩余范围） | 已交付 0.18.0 子项 / 0.18.0（已发布）；剩余未排期 | 多模型事务日志底座（0.18.0） | 原生骨架创建、受管身份/依赖、完整多模型事务 | 「其它 agent」行按 `other` 不计入一致性比较 | 一致 |

第 7 步的发布后核对必须执行 `python tools/check_release_assets.py --tag v<版本>`；`gh` 不可用或失败时，工具使用 GitHub API 精确 tag 的下载备用路线。自动下载未成功时，人工下载四附件并用 `--dir` 检查，只能记“本地下载目录已校验”，远端发布元数据和 Release body 另行核对。

核对结果写入[唯一发布后核对入口与收尾](#dev-076唯一发布后核对入口与收尾)指定的版本段。PR 和 Release 可引用该段。

发布后标签与同名附件冻结；发现已上传内容不一致时保留原物和已知旧/新摘要、大小、取值方式与时间，并在该版本核对段说明事实和未确认处。修复通过新版本发布；不能删除重传同名附件或移动旧 tag。缺少取值时间的历史 API 摘要，不得推断其必定对应某个替换前包。

### 0.23.1 起：回填前移（DEV-083）

0.22.0 与 0.23.0 都是先打标签、后回填 POSTCHECK，已发布的 `source.zip` 内因此留下准备态记录。从 0.23.1 起按以下顺序执行，任何一步不通过都不得发布：

1. 提交版本、版本说明、发布记录与 POSTCHECK 段。预发布阶段就要写满：版本、范围、验证命令与结果、四个附件名、种子包 SHA256、两份 sidecar 是各自 ZIP 摘要的说明、Release URL 模板。包内不写 `source.zip` 自身 SHA256（ZIP 不能包含自身摘要），也不写打包时还不存在的 Release id/发布时间。**0.23.2 起这三份文档的本地相对链接必须可解析**：门禁同时检查工作树与源码 ZIP 内的同一批链接，外链、纯锚点和站点绝对路径跳过，`..` 逃出包根的链接直接判失败。
2. `tools/package_seeds.py --output <new-seed.zip>` → 把实测摘要回填 `docs/seed_package.json` → 再构建一次确认哈希不变 → `tools/package.py --seed-archive <new-seed.zip> --output <new-source.zip>`。`package.py` 写出源码 ZIP 和 stage 前检查当前源码的发布记录及适用的单测证据，写出后复核四附件及 ZIP 内记录。
3. 打标签、发布、逐个上传四个附件；**不重传、不改 tag**。
4. `tools/check_release_assets.py --tag vX.Y.Z` 必须 exit 0；版本 ≥ 0.23.1 时该命令会解压源码包并再次运行记录门禁。Release id 与发布时间只回填到 `main` 的 POSTCHECK，不要求进入已冻结的包。发布并完成回填后，在 `main` 上运行 `tools/check_release_records.py --version X.Y.Z --post-release`（[DEV-105](../work-items/DEV-105.md)），确认 `docs/releases/X.Y.Z.json` 已更新为 `"verified"` 且 `### vX.Y.Z 发布后核对` 已完整写入并推送远端 `main`。
5. 发布说明或发布记录声明全量单测通过时，先运行 `tools/test_unit.py --report <本轮新路径>`，再将同一路径作为 `--unit-report` 传给 `tools/package.py` 和可选预检 `tools/check_release_records.py --version X.Y.Z`。每次尝试使用一个新报告路径；测试中断时报告保持 `running`，重新运行会拒绝覆盖旧报告。门禁核对完成状态、统计、版本、提交和受测源码指纹。常规 `build/unit_test_report.json` 继续提供开发诊断。只校验远端附件时，源码 ZIP 不包含本机报告，仍按包内记录和四附件检查。版本低于 0.23.1 时记录门禁跳过。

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
- 门禁要求逐 ID 表的 ID 集合与快照完全相等，`交付版本` 列必须精确等于本版，`实际 Release` 列必须为 `v<version>`。替换成合法但非交付的 ID、漏行、多行都会拒绝。
- 已移入 `docs/BACKLOG_COMPLETED.md` 的交付 ID 视为有效来源，但归档状态必须是已交付/部分交付类；未知状态不会被当作已交付。
- 「差异说明」只解释明确的技术状态/卡首页类别差异，不再豁免主台账字面比对。
- 表外的活动行同样扫描：主台账为开发中/未排期而工作卡首页已写已交付，视为矛盾。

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
