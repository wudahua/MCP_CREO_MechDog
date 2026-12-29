# RELEASE-0.129.1 发布记录

上一版本：0.129.0（标签 `v0.129.0` 提交 `1ba7168988946fd7efbf59f5de103d7a35f0cc2e`）。2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，含 C++ 原生变更，已重编 `creo_worker.exe`。锁定 CrossCAD-IR v1.3.0，服务声明保持 L2。

## 交付范围与改动说明

本版基于 CherryMx 跨机纯 JSON 原生阶段计划包在 Creo 12.4.0.0 重建的反馈（基线 0.128.10）修复 4 项缺陷并完善 1 项建模 Skill 路由，已合并前版 `v0.129.0`（`FEAT-263`、CrossCAD-IR v1.3.0）。

- `BUG-404`（P1）：之前装配默认 `fit="tight"` 包围盒混入基准/曲线导致取景虚大约 5 倍；现在 `native/solid_bounds.h` `scan_assembly` 在根装配 mm 坐标系下合并组件实体 tessellation 紧包络，回退 `ProSolidOutlineCompute` 排除 5 类基准/曲线项，tight `ratio` 钳制放宽至 `[0.05, 200.0]`，预览回执新增 `viewport_bbox_excludes_hidden_curves`。
- `BUG-405`（P1）：之前 `summary`/`compact` 回执 `preview` 字段缺失或与 `operations[].preview` 重复；现在 `src/creo_mechdog/preview.py` 白名单补取景与曲线隐藏字段，`compact_preview` 精简 `datum_display`（保留 `codes`），`summary_job`、`compact_job` 与 `creo_export_model(response_detail="summary"/"compact")` 统一返回 `result.preview` 并去重操作级重复块，未终态任务带 `poll_hint`。
- `BUG-406`（P2）：组件记录新增 `source_model_name`（`src/creo_mechdog/component_identity.py` 经受管 control 查源零件 `model_name` 并单次缓存），`model_name` 保持 `C_*` 物理副本名，`fields` 白名单可直接投影。
- `BUG-407`（P3）：`ARC_MAJOR_SWEEP` 对 `source=="explicit"` 且 `sweep_deg <= 300.0` 降为 `severity="info"`（含 `source` 字段），默认/自动保持 `medium`、`>300°` 保持 `high`。
- `DEV-148`（P2）：`.agents/skills/creo-modeling/SKILL.md` 新增“原生阶段计划交付包（`plans/*.plan.json`）”5 步路由与第 7 步 body 计数口径说明，同步 `references/assembly.md`、`references/visual_check.md`、`references/job_results.md`；随包及用户级 `~/.workbuddy/skills/creo-modeling` 同步为 `0.129.1`。

## 实机与离线验证证据

- 实机环境：本机 Windows x64 / Creo 12.4.0.0 / Python 3.12（`.venv`），通过独立 stdio MCP 子进程严格串行调用公开工具（每次仅一个在建写作业）。合并 `v0.129.0` 后复验报告为本机 `build/live_bug404_405_406/report_post_merge_v0129.json`（`build/` 不随源码包分发）。
- 版本与身份：合并 `v0.129.0` 后、`version.py` 升号前实机 MCP 服务端实测 `version="0.129.0"`（提交 `eb2b4e59`）、`source_changed_since_startup=false`、`skill_sync.status="up_to_date"`；本次 0.129.1 准备提交仅递增版本号与发布元数据/文档，无新增原生或建模逻辑改动。重编 `creo_worker.exe` 的 SHA256 为 `bf8c24751c61468f85f261765940ecb1e87be12d08ca787a0c8c9601a9850d66`，`bridge.worker_build_identity()` 为 `identity_status="verified"`。
- `BUG-404` 装配实测（默认 `fit="tight"`，无显式 `zoom`，1000×800 等轴测 JPEG）：`asm_mx_pcb` `viewport_model_bbox_mm` 尺寸 `[25.0, 25.0, 25.1492]` mm、`asm_mx_plate` `[15.6, 15.6, 18.6]` mm，`viewport_model_bbox_basis="solid_tessellation"`；主体包围盒宽像素占比由旧版 0.069 提升至 0.341 / 0.342（高占比 0.4075 / 0.3725），优于或持平反馈认可的手动 `zoom=5` 基线（宽 0.329）。新图位于 `jobs/90d6ed132c0349188c4782d34d72f3c1/output/cmx_asm_mx_pcb.jpg` 与 `jobs/a87cbb4c320f433d9504b03d27d89407/output/cmx_asm_mx_plate.jpg`。
- 零件 `fit="tight"` 补充实测：`mx_plate` bbox `[25.0, 25.0, 1.5]` mm（宽占比 0.466 / 高占比 0.36），`mx_spring` bbox `[3.1933, 3.196, 11.2984]` mm，两单 `creo_export_model(response_detail="summary")` 内联 `succeeded` 且带完整 `preview`。
- `BUG-405` 实测：`creo_get_job(detail="summary")` 与 `detail="compact"` 返回一致的 `result.preview`（含 `path`、`effective_zoom`、`viewport_model_bbox_mm` 与精简 `datum_display`），`operations[0]` 不再重复 `preview`；运行中首次回执带 `poll_hint`。
- `BUG-406` 实测：8 组件装配 `source_model_name` 全部正确返回（`cmx_mx_down_pcb`、`cmx_mx_up`、`cmx_up_mx`、`cmx_mx_pin`、`cmx_mx_spring`、`cmx_mx_click`、`cmx_mx_plate`、`cmx_row_4`）。
- 样式/离线门禁：`tools/dev_check.py --skip-unit` 通过（lint 0、未格式化 0，离线验收 `test_update_check`、`test_model_reconciliation`、`test_mcp` 通过）；`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py` 均 `consistent: true`。
- 发布条件为全量单测通过：官方 `tools/test_unit.py` 在普通系统终端（无会话批量删除钩子）完成单进程全量运行，报告与完成态运行记录绑定 `0.129.1` 和受测源码指纹，打包时由 `tools/package.py` 强制核验。补充说明：在 WorkBuddy 会话沙箱内曾以 87 个互斥小批覆盖官方全集 6398 个测试 ID（6369 ok / 25 skip，另 4 个 ID 为会话回收站异常类型替换及 `reg.exe` 黑名单阻断 C++ 编译所致，非代码回归），该沙箱分批结果不冒充官方单进程报告，以系统终端官方报告为准。

## GitHub Release 与附件

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.129.1

- `MCP_CREO_MechDog-0.129.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.129.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.129.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.129.1-seed-library.zip.sha256`。两次构建 SHA256 均为 `593f3afda95d5a15497c45c75805f2f228bd2a9530eeae19b4cf8e2df05e6c42`。

附件固定为四件：`MCP_CREO_MechDog-0.129.1-source.zip`、`MCP_CREO_MechDog-0.129.1-source.zip.sha256`、`MCP_CREO_MechDog-0.129.1-seed-library.zip`、`MCP_CREO_MechDog-0.129.1-seed-library.zip.sha256`。远端四附件下载与摘要核对见主干[POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md)。

远端核对：发布后执行，当前未验证。

## 未测范围与兼容边界

- 默认 `fit="tight"` 像素宽度占比约 34%（不与手动 `zoom=5` 之外的满屏 90% 缩放公式强绑定，以免改变零件既有 tight 行为）。
- `ARC_MAJOR_SWEEP` 分级由离线校验与单元回归覆盖，本版未为其另起建模作业；跨版本弹簧微小体积漂移与空 body 计数未改几何算法，仅按手册与回执口径说明。
- 本版实机验收在 Creo 12.4.0.0 完成；未重跑 Creo 10 全套黑盒（沿用在先发布记录），无 Creo 9 SDK 环境，Creo 9 实机编译与运行均未验收。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-404 | BUG | 已完成（0.129.1 交付） | 0.129.1 | v0.129.1 | 装配 tight 实体紧包络取景修复，Creo 12.4 实测 bbox 与像素占比达标，已归档至 BACKLOG_COMPLETED。 |
| BUG-405 | BUG | 已完成（0.129.1 交付） | 0.129.1 | v0.129.1 | 回执 preview 白名单与 summary/compact/导出内联统一去重，实机与单测通过，已归档至 BACKLOG_COMPLETED。 |
| BUG-406 | BUG | 已完成（0.129.1 交付） | 0.129.1 | v0.129.1 | 组件 source_model_name 投影与字段契约，实机 8 组件全对，已归档至 BACKLOG_COMPLETED。 |
| BUG-407 | BUG | 已完成（0.129.1 交付） | 0.129.1 | v0.129.1 | 显式方向圆弧告警分级调整及单测覆盖，已归档至 BACKLOG_COMPLETED。 |
| DEV-148 | DEV | 已完成（0.129.1 交付） | 0.129.1 | v0.129.1 | 原生阶段计划交付包路由与手册更新，链接与同步检查通过，已归档至 BACKLOG_COMPLETED。 |

## 相对上一正式包核对

上一版本标签 `v0.129.0` 的 `previous_release_commit` 为 `1ba7168988946fd7efbf59f5de103d7a35f0cc2e`（提交记录不含 POSTCHECK 回填）。`native/third_party/json.hpp`（`aaf127c04cb31c406e5b04a63f1ae89369fccde6d8fa7cdda1ed4f32dfc5de63`）与 `LICENSE.nlohmann-json`（`b9715282b2f1db1359a919bb3a542dd4362fd9e38ae72d421367eb11abe62eec`）原字节未变；`native/preview.h` 与 `native/solid_bounds.h` 有变更，已重编 `creo_worker.exe`（回调 `creo_blend_sync` 源码未改，DLL 为本地重编产物）。升级后建议重启 MCP 服务与 Creo 会话以加载新 worker，注册路径 `protk.dat` 无需迁移。

| 本机构建文件 | SHA256 |
| --- | --- |
| `creo_blend_loader.dll` | `059c9101ffad6e6bf9b45f48f717d98a297023f3fa5f982da8e1fc14d538bd29` |
| `creo_blend_sync.dll` | `25aa0c9e471c38706fac04b70ac16334288ed47341306b84f4b3142729635f8d` |
| `creo_worker.exe` | `bf8c24751c61468f85f261765940ecb1e87be12d08ca787a0c8c9601a9850d66` |

相关入口：[版本说明](../release-notes/RELEASE_NOTES_0.129.1.md) · [完成档案](../BACKLOG_COMPLETED.md)
