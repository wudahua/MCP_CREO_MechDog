# MCP_CREO_MechDog 0.131.2

上一版本：0.131.1（提交 `24cc036c21c5aa95aa3420a8ef497773ac2fce74`）。本版 **0.131.2**（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，已重编 `creo_worker.exe`。交付 `BUG-410`、`BUG-411`、`BUG-412`、`BUG-413` 与 `DEV-153`。

- `BUG-410`：装配默认 `fit="tight"`（`fit_scope="solids"`）改按各组件激活非构造实体 tessellation 并集的紧包络取景，不再使用会虚大约 5 倍的 `ProSolidOutlineGet` 装配轮廓；回执给出 `viewport_model_bbox_basis="solid_tessellation"` 与 `viewport_bbox_excludes_hidden_curves=true`。
- `BUG-411`：`creo_get_job(detail="summary"|"compact")` 与 `creo_export_model(response_detail="summary")` 统一输出一份合并后的精简 `preview`（含 `effective_zoom`、`viewport_model_bbox_mm`、`fit_scope` 等取景字段与 `datum_display` 隐藏/恢复计数），不再在 `operations[0].preview` 重复；`compact` 保留 `codes` 与选项计数但不带逐项 `options` 表，显式 `sections` 选择仍保留完整选中块。
- `BUG-412`：`creo_list_components` 与 `creo_inspect_model(section="components")` 的组件记录新增 `source_model_name`，返回 `source_model_id` 指向的本机源零件模型名；`model_name` 仍为受管 `C_*` 物理副本名，`fields` 白名单支持 `source_model_name`。
- `BUG-413`：草图圆弧显式给出 `dir` 且扫掠角 ≤300° 时，`ARC_MAJOR_SWEEP` 告警降为 `info` 并注明已按显式方向执行；自动推断方向的大弧与 >300° 仍保留 `medium`/`high`。
- `DEV-153`：`creo-modeling` 手册补齐原生阶段计划交付包（`plans/*.plan.json`）重放路由、组件 `C_*` 副本名与 `source_model_name` 判读、以及取景/单实体计数口径。
