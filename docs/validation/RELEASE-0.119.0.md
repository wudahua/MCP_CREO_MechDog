# 发布记录：MCP_CREO_MechDog 0.119.0

- **版本**：`0.119.0`（MINOR）
- 上一版本：0.118.0（Tag `v0.118.0`，Commit `2735d07db1964ca3306bb2378277e80f9532b0de`）
- **发布日期**：2026-12-26
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.119.0
- **远端核对状态**：已核对通过（2026-12-26，`tools/check_release_assets.py --tag v0.119.0` 退出码 0；Release ID `498008257`，`createdAt=2026-12-26T03:42:19Z`，`publishedAt=2026-12-26T03:42:40Z`，附注标签 `d896db5c9559fe95f3ef716caa056529ef72a0af`，目标提交 `785301674417ad2c1befea604fa6ee0ebdb45cf1`，详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版为纯 Python / Skill / 文档与测试变更，无 C++ 原生源码变更，无需重编 `creo_worker.exe`（沿用 `0.118.0` 同源执行器）。

## 四件发布附件

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.119.0-source.zip` | 6,312,703 | `2c6661ae80add648fd8369810b9f0e574df6be9ee1a6e2446e4abc105bcf366f` |
| `MCP_CREO_MechDog-0.119.0-source.zip.sha256` | 102 | `59e5ac08b06e7e0fe1e6f7bd77573711d5dd0d0d9898c1be111f9f38b2fabb20` |
| `MCP_CREO_MechDog-0.119.0-seed-library.zip` | 672,555 | `88bf3c3460a37d8ce84d9dbeda895681280ca89037f12f235e63162ef8314094` |
| `MCP_CREO_MechDog-0.119.0-seed-library.zip.sha256` | 108 | `13cbe64964cfda3357abc487e1c82c3eb1e70878210cc2ead090c5e774a17c18` |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-369 | BUG | 部分交付（0.119.0 逆向保真、嵌套导出与反馈修复子项） | 0.119.0 | v0.119.0 | 交付 `assembly_export.py` 嵌套子装配 `source.path` 修复、`up_to_surface` 基准面停止面自动生成、`rt_surface_revolve` 开放面组核验、`history_after_self` 实机验证、2026-12-26 反馈（纯装配提示、钣金尾随切除、圆边倒角、`revolve` 轴自动闭合、`hem` 检索、`sheetmetal_map` 辅助键/构造线过滤、`audit_assembly_transforms_against_recipe`）与 `channel.py` Windows 锁退避重试；待 C++ 多环 `region_anchors`、原生纯曲面 quilt 基准直出与挖掘机 5 零件实机。 |
| FEAT-257 | FEAT | 部分交付（0.119.0 3B/4B/4C 与干跑子项） | 0.119.0 | v0.119.0 | 交付 `PLAN.md` V2 阶段 3B（16 MiB 分文档计量、严格预检、局部 `checks[]`、纯曲面 `quilts[]`、`creo-verification-report/1`、跨视图一致 `analysis_context.json`）、阶段 4B（RFC 6901 参数绑定与 `param_edit.py` 单孔/等径双孔消歧改参）、阶段 4C（递归导出、`assembly_runner.py` 断点续建与 `verify_reopened_assembly_instances` 9/9 位姿核对），以及 `creo_execute_ir(dry_run=true)`、`creo_new_sheetmetal(replace_if_exists=true)`、`plan-assembly`；待挖掘机 79 件总装实机与其余参数类型扩展。 |

## 实机与离线验收证据

1. **Creo 10.0.0.0 实机验收（全部临时模型 `v0119_*`，零用户模型改动，零 SW 调用）**：
   - `tools/live_tests/test_v0119_plan_v2_live.py`：**4/4 PASS**（报告 `build/v0119_plan_v2_live_report.json`）：
     - Case 1（3B 中文隔离目录 + 冲突旁文件）：CLI `verify` 为 `geometry_verified`（`n2_plate_thickness` + `n4_e1_hole` 全过，作业 `268939d65a074af2bdebdee7b88c97dc`）；异步 `creo_get_job` 四视图一致报 `built_unverified`（回执缺 `principal_inertia`）且 `local_checks_summary.all_required_passed=true`；镜像孔反例同时触发 `cg` 与 `n4_e1_hole` 失败。
     - Case 2（4B 单孔与等径双孔）：单孔 `n3_e1_radius` `R=8→9→8 mm`（`dv_error_mm3=3.18e-12`、`restore_error_mm3=0.0`、`source_models_preserved=true`）；等径双孔只改右孔（左 `8.0 mm`、右 `9.0 mm`），过期修订拒写。
     - Case 3（阶段 2）：`up_to_surface` 基准面停止面 `b9923e6051ad4fec811efa64f39476e0`（源/重建 `30000.0 mm³`）；`rt_surface_revolve` 开放圆柱曲面 `209fa3e3c92f43a0a65fd579923a8efb`（`600π mm²`、`volume=NOT_APPLICABLE`、`geometry_verified`）；`history_after_self` 中 `CUT_HS` 命中历史态并重建匹配 `48000.0 mm³`。
     - Case 4（4C 3 层嵌套装配）：4 个唯一定义，叶件暂停/恢复零重复建叶，9/9 实例位姿误差 `0.0 mm / 0.0°`，`+2 mm` 错位与错引用反例均报 `failed`。
   - `tools/live_tests/test_v0119_live.py`：前序提交 `c4299b71` 下 **6/6 PASS**；严格 3B 升级后 Case 2–6 回归 **5/5 PASS**，Case 1 补齐 `--job-receipt` 与完整 `surfaces[]` 后独立复跑验证。
   - `tools/live_tests/test_v0119_real_samples_live.py`：真实 `Out_IR-手动伸缩梯` 与 `exc_track_shoe05.graph.json` **5/5 PASS**（`d42e2739`）。
2. **离线门禁**：
   - `ruff check` 与 `ruff format --check`（改动范围）：0 错误。
   - `check_doc_links.py`、`check_doc_drift.py`、`check_backlog_counts.py`：全部通过。
   - 专项单测（`test_crosscad_offline_reverse_ir.py`、`test_crosscad_plan_v2.py`、`test_compact_tool_surface.py`、`test_job_projection.py`）：**56/56 OK**；默认 `compact=20` 工具面未膨胀。
   - 全量 `tools/test_unit.py`（发布提交 `785301674417ad2c1befea604fa6ee0ebdb45cf1`，`run_id=b62728e41bca41cebf9cb52bbe3a618d`，源码指纹 `c33d05f4e857286f5db4aa15a79842801e2c010736003e333c4097a9b5f2ff36`，工作区因既有未跟踪 `.md` 文件标记 `dirty=true`）：**6206 项通过，0 失败，0 错误，14 跳过**（耗时 `452.828s`）；`tools/package.py` 内 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过；`tools/check_release_assets.py --tag v0.119.0` 退出码 0（`v0.119.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`）。

## 已知边界与未测范围

- 开放台账仍为 4 项：`FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项，以及 `BUG-369`、`FEAT-257` 两项部分交付项。
- 尚未执行：重叠多环 `region_anchors`（C++）、`native/ir_source_export.cpp` 纯曲面 `quilts[]` 基准直出、异步任务回执直带 `mass_properties.inertia`、参数联动其余类型扩展（拉伸深度/圆角/阵列/显式约束）、挖掘机 5 零件及 79 实例总装全量实机、全量 56 场景黑盒、独立机器 B 与 SolidWorks 消费端验证。
- 本版全程零 SolidWorks 调用。
