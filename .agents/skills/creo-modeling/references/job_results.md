# 读 job 结果

基线 0.116.0（含 `BUG-368` `compact`/`poll` 同步透出 `native_bundle` 不完整告警与嵌套子装配干涉叶级标识；此前 0.115.0 含 `FEAT-251`/`FEAT-252`，0.89.0 含 `FEAT-113` / `FEAT-137` / `DEV-141`，0.87.0 含 BUG-306 / BUG-307 / FEAT-179 / FEAT-180，0.83.0 含 DEV-127 / FEAT-175，0.82.1 含 BUG-299 / DEV-126）。字段以 `creo_get_job` schema 为准。

## 读法选择

| 目的 | 调用 |
|---|---|
| 等结果 | `detail="poll"`，`sections=["inspection_summary"]`，`wait_seconds=60`（长轮询不占通道；常见 MCP 客户端超时 ~180 s，建议 `60..90` 循环轮询勿传 `180..300`；不传 `sections` 时 `detail="poll"` 默认省略 `step_verifications`，需查看时显式传 `sections=["step_verifications"]`） |
| 只要体积/包络/保存校验（或 `native_bundle` 完整性，或预览取景 `result.preview`） | `detail="summary"`（0.115.0 `FEAT-251` 起 `native_bundle` 导出任务亦直出 `result.native_bundle` 及不完整 `warning`；BUG-411 起含预览作业直出合并精简后的 `result.preview`，含 `path`/`effective_zoom`/`viewport_model_bbox_mm`） |
| 看各 op 的结果（ΔV、方向、圆角落地数） | `detail="compact"`，`sections=["operations"]`；也可点名单个块，如 `"extrude_depth"`、`"profile"`、`"parameters"` |
| 逐条完整记录 | `detail="full"`，`section="operations_result"`，配 `limit`/`cursor` 翻页 |
| 装配逐组件包围盒/圆柱轴 | `creo_inspect_model(detail="full", section="component_bounds"\|"component_cylindrical_axes")` 读顶层 `data.<section>`（带 `label`/`source_model_id`/`feature_id`/`bounding_box_mm`），或 `creo_get_job(detail="compact", sections=["component_bounds"])` |

- `sections` 只配 compact/poll；`section`/`cursor` 只配 full。写错块名会被拒并列出全部可用名。
- compact 有 32 KiB 预算，可能出现 `detail_truncated: true`（**0.70.0 起**同时输出 `truncated_fields` 与 `truncation_warning`，**DEV-127 起**同时输出 `truncated_tiers`）；**此时 `operations_status_counts` 仍在，别误当完整回执**：
  - `truncated_tiers: ["verbose"]`：仅省略了网格、`metadata`、`parameters`、原始坐标表等冗余大块，所有关键结果标量与诊断明细仍在；
  - `truncated_tiers: ["verbose", "diagnostic"]`（或 `["diagnostic"]`）：警告明细或采样诊断也被省略以保预算，如需完整诊断按 `drill_down` / `creo_get_job(detail="full", section="operations_result[i]")` 读出；
  - **`essential` 字段永不截断**（状态、修订号 `revision`、体积/面积/ΔV、`saved_file_reloaded_and_verified`、回滚与失败证据及 `round/chamfer` `precheck` 摘要、`edge_filter_matches[].matched_count`、`degenerate_full_round`、`sketch` `section_area_agreement`、`material_removed_mm3`/`cut_interval_mm`）；若出现 `result_budget.exceeded=true`，表示仅保底关键证据本身已超 32 KiB 并已完整保留。

## 每次必看字段

- **常规批量建模首提传 `response_detail="summary"`（0.82.0+，0.101.0 口径澄清）**：`creo_execute_plan` 的 `wait_seconds` 上限为 **25 s**——仅当任务在 25 s 内完成（`inline_completed=true`）时，提交回执才直接在顶层出 `volume_mm3`/`center_of_gravity_mm`/`bounding_box_mm`；多数复杂计划耗时 >25 s，首提先返回 `status="running"` 的 compact 排队回执（不含 `volume_mm3`），需等终态后调 **`creo_get_job(job_id, detail="summary")`** 在 `result` 顶层读取上述标量（若用 `detail="poll", sections=["inspection_summary"]`，这些量位于 `result.inspection_summary`）；只在要看逐 op 细节时切 `detail="compact", sections=["operations"]`。

- 每个 op：`execution_status` / `effect_status`、`material_delta_mm3`（或 `material_removed_mm3`）
- 草图：`section_area_agreement`（**注意盲区**：解析面积与内核面积用同一份输入计算，若 180° 半圆弧方向反转形成合法凹轮廓，两者会一起算错且 `section_area_agreement` 仍通过——它只证明求解器未漂移，不能代替体积/面积锚点核对）；解析平面草图同时核对 `plane_reused` / `origin_normal_offset_mm` 与拉伸后的 `feature_extent_mm`
- 镜像展开（FEAT-170 起）：plan 内 `mirror` 展开出的每条 op 均带 `mirror_expanded=true`、`mirror_source_label`、`feature_level_mirror=false`，作业顶层带 `mirror_expanded_count` 与 `mirror_expansion_note`（明确特征树未生成独立镜向特征）
- 轴阵列（FEAT-145 / FEAT-173）：`axis_origin_mm`、`axis_direction`、`instance_count`、`angles_deg`、`leader_has_cut`、`unexpected_volume_sign`，以及 FEAT-173 新增的 `axis_auto_reordered` / `auto_reordered_feature_ids`
- 圆角：`degraded`、`skipped_reference_count`、`failed_references`、`reference_application.applied_set_count`
- 零件圆柱面巡检（FEAT-170 起）：`surfaces[]` 中的圆柱面 `origin` 标明 `axis_origin_kind="surface_frame"`（面参考系原点，可能偏离孔位），判孔心/轴段直接读 `axis_midpoint_mm` / `axis_start_mm` / `axis_end_mm` / `axis_span_mm`
- 整体：`revision`、`saved_file_reloaded_and_verified`、`warnings`（含 `ARC_SEMICIRCLE_DIRECTION_AMBIGUOUS` / `ANALYTIC_PLANE_REUSED_PRINCIPAL`）及同名冲突/覆写时的 `name_conflict` / `replaced_existing`（区分 `session_model` 与 `registry_record_exists`）

## 单条记录超预算

- **0.70.0 起**：单条 op 记录超 32 KiB 预算时不再抛错，而是返回保留标量的超限摘要并附 `drill_down`；直接用 `detail="full", section="operations_result[i]"`（或 `operations_result_entries` / `operations_input[i]`）按字段子树分页读完，无需读盘旁路。
- **0.69.0**：`full` 仅按记录条数分页，单条超预算会报 `Single operations_result record exceeds the response budget`；先用 compact 加更窄 `sections`，仍不行再读 `jobs/<job_id>/native_result.json` 并注明“旁路读盘”。**不要每个作业重写解析脚本**。

## 其他

- **`step_verifications`（0.72.0 起已修复，0.115.0 `FEAT-252` 优化 poll 体积）**：包含 `0..N-1` 全部算子的逐步核查记录（早期 0.70/0.71 版本曾少最后一条，0.72.0 起已补齐）；0.115.0 起 `detail="poll"` 未传 `sections` 时默认省略该长数组（留 `step_verifications_count`/`step_verifications_omitted`），需要时传 `sections=["step_verifications"]` 或 `detail="compact"` 读取。
- **排障回放 `request.json` 与 `creo_execute_ir` 排队体积（0.115.0 `FEAT-252`）**：`creo_execute_ir(response_detail="compact"|"summary")` 在 >20 节点时自动截断 `ir_compilation.node_to_labels` 与 `compatibility` 明细（改出计数摘要）；从 `jobs/<id>/request.json` 复用操作喂给 `creo_execute_plan` 时，须先剥离 `extrude` 等 op 上的内部 `defaulted_fields` 键（否则报 `Extra inputs are not permitted`）。
- **`counts.surfaces`**：反映圆角/切口落盘后的真实拓扑面数（例如 1.0 mm 薄板上下两侧做 R0.5+R0.5 满板厚圆角时，中间 9 个竖直侧壁会被完全吃掉，29 − 9 = 20 即为正确面数，并非缓存未刷新）。拓扑 id 在特征改动后仍可能重编号，**不要跨作业复用旧 id**（或改用 `edge_filter.on_face: {kind:"plane", normal, offset}` 几何定位）。
- 失败或残留的会话模型：同名重建直接传 `replace_if_exists=true`（`creo_execute_plan` 与 `creo_new_loft_part` 均支持）；需要手动清理 Creo 会话残留时，`compact` 工具集已暴露 `creo_erase_session_models`（FEAT-166 起，20 工具）；模型台账隐藏可用 `creo_set_model_archived(model_id, archived=True)`。
- **compact 20 工具集与计划 op 能力**：`compact` 模式下不暴露 `creo_round`/`creo_chamfer`/`creo_shell`/`creo_draft` 等独立工具，但 **`round`、`chamfer`、`shell`、`draft`（及 `extrude.draft_angle`）、`hole`、`mirror`、`linear_pattern`/`pattern`、`sweep`、`extrude(thin=...)` 全部可直接在 `creo_execute_plan` 的 `operations[]` 中调用**（已实测 `draft_angle`、`thin`、`sweep`、`linear_pattern`），并非能力缺失。
- **诊断包围盒口径说明（BUG-296 / FEAT-172）**：
  - `loft_seed_feature.before_save_geometry.bbox_mm` 在 0.80.0 及之前因轴初始化缺陷会把全负区间 Z/Y 上限误报为 `0.0`（BUG-296 已修复）；在 0.81.0 及之前因取 `ProSolidBodyOutlineGet` 带 ~0.12 mm 轮廓余量而与保存重载后的 `bounding_box_mm`（`solid_face_tessellation`）略有差异（**BUG-297 起**已统一优先采用 `solid_face_tessellation` 口径并标注 `bbox_mm.source`）；最终几何验收一律以保存重载后的 `reloaded_geometry` 或 `inspection_summary.bounding_box_mm` 为准；
  - `creo_inspect_model(section="features", include_extent=true)` 返回 `extent_basis="current_owned_surfaces"`，反映**当前 revision 合并后**该特征名下拓扑面的包围盒（若后续特征与该特征共面合并，范围会随合并面扩大）；核对单步特征刚建完时的局部包络请读作业回执 `operations_result[].feature_extent_mm`。
- **`response_detail="summary"|"poll"` 的排队与内联回执（FEAT-171 起对齐）**：若作业在 `wait_seconds` 内完成（`inline_completed=true`），回执直接按 `summary`/`poll` 投影并回显 `response_detail`；若超时转为后台运行（`inline_completed=false`），排队回执采用 `compact` 形态并附 `requested_response_detail` 与 `response_detail_note`，后续轮询请传 `creo_get_job(job_id, detail="summary"|"poll")`。
- **字段别名与重复块（0.87.0 / BUG-307）**：`inspection_summary` 质心现在同时出 `center_of_gravity`（历史键）与 `center_of_gravity_mm`（与 `detail="summary"` 顶层同名）；`creo_inspect_model(section="surfaces")` 的 `surfaces[]` 同时出 `radius` 与 `radius_mm`（与 `surface_filter.radius_mm` 同名）。默认 compact/poll 对分裂结果不再重复携带两份相同摘要（只留 `inspection_summary`）；要 `inspection` 块名请显式 `sections=["inspection"]`。
- **`check_interference` 直出业务身份（0.87.0 / FEAT-179；0.116.0 / BUG-368）**：干涉对 `part_1`/`part_2` 除 `component_path`/`model_name`（Creo 内部拷贝名）外直接带 `label`、`source_model_id`、`source_revision`、`label_state`（顶层组件；多绑定/未绑定 `label=null`）；嵌套子装配路径保持 `label=null` 与 `top_component_label`/`top_source_model_id` 不误绑，并额外递归解析 `nested_label_path`（如 `"n39/n1"`）、`leaf_component_label`、`leaf_source_model_id`、`leaf_source_revision`（任一层缺失时为 `null`）。
- **只读查询不再打断翻页（0.87.0 / BUG-306）**：`check_interference`、`export` 等只读作业改写模型簿记键不再使 `creo_inspect_model` 的 `next_cursor` 报 `Snapshot or query changed`；真正改模（`revision`/`part_sha256`/快照刷新/`feature_state`）仍会使游标失效。注意 `creo_list_models` 按 `mtime` 排序，任何 `model.json` 重写若**重排**了列表顺序，列表游标仍会按设计拒绝续页。
- **通道恢复 SOP（`recheck_required`）与共享 Creo 并发（`toolkit_busy`）**：
  - 遇到 `recheck_required` 时执行：`creo_startup_status(retry=true)` → 等待完成 → `creo_session_status` 确认 `connected=true` → 原样重提（**BUG-295 起**每次成功作业会自动刷新 `toolkit_health.json` 为 `connected=true`，不再被历史失败残留持续阻断）；若 `creo_server_info` 提示 `source_changed_since_startup=true`，通知用户重启 MCP 服务。
  - 遇到 `toolkit_busy` 且 `blocking_model_id` 不属于当前任务（多客户端共享同一 Creo）时，**不要轮询修改或恢复对方模型**，等待 `retry_after_seconds`（默认 5 s）后重提即可；绝不重提已返回 `job_id` 的任务。
- **`dry_run` 作用域与导出回执路径（0.106.0 澄清）**：`creo_execute_plan` **工具级没有 `dry_run`**（传了报 `unknown argument 'dry_run'`）；`dry_run=true` 写在 **`round`/`chamfer`/`sheetmetal_bend` 的 op 字典内**（如 `{"op":"round","dry_run":true,...}`），其操作结果位于 `result.operations[0]`（`detail="full", section="operations_result"` 分页时为 `operations_result`）；只读 `dry_run` 失败时 `recovery_guidance` 明确提示模型未变更且未被保护，可直接改参重试无需 `creo_reconcile_model`。`creo_export_model(format="jpeg", response_detail="summary")` 直出 `preview.path` 与关键导出字段（避免 ~700 行冗余 JSON 截断）；`creo_get_job(detail="summary")` 对导出任务亦直出 `preview_file` 与 `preview_status`。
- **失败回执里读失败原因的正确位置（0.106.0 说明）**：任务失败时 `result.operations` 只含失败前已完成的 op，**不要**靠 `operations` 里 `status` 统计失败数（会得到 `0`）。失败详情在顶层 `message` 以及 compact 保留的 `failed_operation`（含 `index`、`operation`、`stage`、`message`、`toolkit_code`）和 `failed_operation_index`。`thicken`/`surface_trim` 的 `area_before_mm2`/`area_after_mm2`/`source_area_mm2`/`retained_area_mm2` 在 0.106.0 起属于 compact essential 字段，`thicken(new_body=true)` 的 `body_id`/`body_label`/`new_body_verified` 也直接保留。
- **`body_counts.connected_lumps` 与孤立块告警（0.103.0 `FEAT-224`）**：零件 `inspection.body_counts` 除 `with_material` 外新增 `connected_lumps`、`connected_shells` 与 `disconnected_lump_detected`；`extrude(mode="add", new_body=false)` 产生悬空不连通实体块时会在 op 回执输出 `connectivity` 并在顶层 `warnings` 发出 `DISCONNECTED_LUMP_DETECTED`。
- **`flight_timeline` 异常飞行记录器（0.89.0 / DEV-141）**：作业进入 `failed` 或 `unknown_outcome` 时，`creo_get_job` 会透出 `flight_timeline` 摘要（指向该作业目录下的 `flight_timeline.json`），记录最近 200 条关键阶段事件用于定位卡死/超时。
- **`surface_type_summary` 按面型汇总（0.90.0 / FEAT-185）**：调用 `creo_inspect_model`（零件、`compact`/`full` 总览或 `section="surfaces"`）直接返回 `surface_type_summary`（如 `{"plane":{"count":6,"area_mm2":...},"cylinder":{...}}`），无需翻页即可与跨软件规格书按面型对账。
- **列表查询增量索引（0.89.0 / FEAT-113）**：`creo_list_models` 与 `creo_list_jobs(detail="compact")` 通过 `models/`、`jobs/` 下的 `_query_index.json` 侧车索引避免重复解析历史 JSON，外改/损坏时自动重建（活跃作业仍实时读取，不缓存）。
- `jobs/` 下按 `<run_id>/` 分目录并记录 manifest（第几次尝试、为什么、结果），重试时不易拿错文件。
