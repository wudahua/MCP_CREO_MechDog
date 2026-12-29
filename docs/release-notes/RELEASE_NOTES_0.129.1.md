# MCP_CREO_MechDog 0.129.1 版本说明

上一版本：0.129.0。2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，含 C++ 原生变更，已重编 `creo_worker.exe`。锁定 CrossCAD-IR v1.3.0，服务声明保持 L2。

## BUG-404 · 装配默认 tight 取景虚大约 5 倍

- 之前：装配导出 JPEG 使用 `fit="tight"` 时取景包围盒偏大，主体只占画面约 7% 宽度。
- 现在：原生 `solid_bounds::scan_assembly` 在根装配坐标系下按组件实体 tessellation 合并紧包络，回退轮廓用 `ProSolidOutlineCompute` 排除基准/曲线项，放宽 tight `ratio` 钳制并透出 `viewport_bbox_excludes_hidden_curves`（基准隐藏见[发布记录](../validation/RELEASE-0.129.1.md)）。

## BUG-405 · 回执 preview 字段统一与去重

- `preview` 白名单补透传 `effective_zoom`、`aspect_crop_applied`、`viewport_model_bbox_mm`、`fit_scope` 及曲线隐藏计数。
- `creo_get_job(detail="summary"/"compact")` 与 `creo_export_model(response_detail="summary"/"compact")` 统一输出精简完整的 `result.preview`，去掉 `operations[].preview` 重复块；任务未终态时返回 `poll_hint`。路径规则见 `visual_check.md`（取 `result.preview.path`）。

## BUG-406 · 组件源零件名 source_model_name

- `creo_inspect_model(section="components")` 与 `creo_list_components` 记录新增 `source_model_name`（受管源零件 `model_name`，单次调用缓存，失败/多绑定为 `None`），支持 `fields` 投影。
- `model_name` 仍保留物理副本名（`C_*`），既有引用不受影响；详见 `assembly.md`。

## BUG-407 · ARC_MAJOR_SWEEP 告警分级

- 显式指定方向 `dir`（`source="explicit"`）且扫掠角 ≤300° 时，`ARC_MAJOR_SWEEP` 降为 `severity="info"` 并带 `source` 字段；默认/自动方向保持 `medium`，>300° 保持 `high`。

## DEV-148 · 建模 Skill 原生阶段计划交付包路由

- `creo-modeling` 手册新增 `plans/*.plan.json` 原生阶段计划交付包 5 步重放路由：抽取各阶段 `plan` 裸数组写包外临时文件（不改原包并核对 `stages_sha256`）、多阶段带 `model_id`+`expected_revision`、装配占位 `source_model_id` 替换，以及跨版本 `connected_lumps`/`with_material` 验收口径说明。

## 升级与验证边界

升级后请重启 MCP 服务并确认 `creo_server_info.version` 为 `0.129.1`、`crosscad.package_version` 为 `1.3.0`。本版已重编 `creo_worker.exe`，并同步建模手册至 `0.129.1`。详细实机证据、完整回归报告绑定与未测范围见[发布记录](../validation/RELEASE-0.129.1.md)。
