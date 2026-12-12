# 读 job 结果

基线 0.69.0。字段以 `creo_get_job` schema 为准。

## 读法选择

| 目的 | 调用 |
|---|---|
| 等结果 | `detail="poll"`，`sections=["inspection_summary"]`，`wait_seconds=60`（长轮询，不占通道） |
| 只要体积/包络/保存校验 | `detail="summary"` |
| 看各 op 的结果（ΔV、方向、圆角落地数） | `detail="compact"`，`sections=["operations"]`；也可点名单个块，如 `"extrude_depth"`、`"profile"`、`"parameters"` |
| 逐条完整记录 | `detail="full"`，`section="operations_result"`，配 `limit`/`cursor` 翻页 |

- `sections` 只配 compact/poll；`section`/`cursor` 只配 full。写错块名会被拒并列出全部可用名。
- compact 有 32 KiB 预算，可能出现 `detail_truncated: true`（**0.70.0 起**同时输出 `truncated_fields` 与 `truncation_warning`）；**此时 `operations_status_counts` 仍在，别误当完整回执**。

## 每次必看字段

- 每个 op：`execution_status` / `effect_status`、`material_delta_mm3`（或 `material_removed_mm3`）
- 圆角：`degraded`、`skipped_reference_count`、`failed_references`、`reference_application.applied_set_count`
- 整体：`revision`、`saved_file_reloaded_and_verified`

## 单条记录超预算

- **0.70.0 起**：单条 op 记录超 32 KiB 预算时不再抛错，而是返回保留标量的超限摘要并附 `drill_down`；直接用 `detail="full", section="operations_result[i]"`（或 `operations_result_entries` / `operations_input[i]`）按字段子树分页读完，无需读盘旁路。
- **0.69.0**：`full` 仅按记录条数分页，单条超预算会报 `Single operations_result record exceeds the response budget`；先用 compact 加更窄 `sections`，仍不行再读 `jobs/<job_id>/native_result.json` 并注明“旁路读盘”。**不要每个作业重写解析脚本**。

## 其他

- 失败的 probe 模型：**0.70.0 起**可直接调 `creo_set_model_archived(model_id, archived=True)` 归档隐藏，不再污染 `creo_list_models`（0.69.0 仅支持归档 `ready` 模型，起名带 `probe_` 便于区分）。
- `jobs/` 下按 `<run_id>/` 分目录并记录 manifest（第几次尝试、为什么、结果），重试时不易拿错文件。
