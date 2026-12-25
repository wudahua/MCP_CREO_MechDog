# 发布记录：MCP_CREO_MechDog 0.115.0

- **版本**：`0.115.0`（MINOR）
- 上一版本：0.114.0（Tag `v0.114.0`，Commit `952c6d1cc879a3033a5a28309f28d6eb28bb89ab`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.115.0
- **远端核对状态**：已验证（2026-12-25，Release `497280683`；`tools/check_release_assets.py --tag v0.115.0` 从远端逐个下载复核并退出码 0，输出 `v0.115.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`；详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版为纯 Python / Skill / 文档变更，无 C++ 原生源码改动，无需重编 `creo_worker.exe`。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.115.0-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.115.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.115.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `013bfeed671e74f09be45e510f739e8c254d4d84214c42602bebbb9f57bb3d15`） |
| `MCP_CREO_MechDog-0.115.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-362 | BUG | 已关闭 | 0.115.0 | v0.115.0 | `crosscad/compiler.py` 将 `_inject_revolve_centerlines` 移至 `raw_ops = copy.deepcopy(operations)` 之前并原地提升共线 `construction:true` 直线为 `centerline`。单测与 Creo 10 实机（`job_id=eef429414efd4240afcb455bda702cf5`，`saved_file_reloaded_and_verified=true`）通过。 |
| BUG-363 | BUG | 已关闭 | 0.115.0 | v0.115.0 | `crosscad/exporter.py` 导出 `source_cad="creo"` 与 `extrude_direction_basis="sketch_frame"`；`profile.py` 新增 `_detect_source_cad` 自动探测同级 `.baseline.json`/`manifest.json`；`tools_model.py`/`compiler.py` 仅在非 Creo 来源执行 `FEAT-247` 翻转对齐。单测与 Creo 10 实机未改动 `exc_idler_wheel.ir.json` 前缀直通（`job_id=c44e8557f93a4e778683c2c6dbdb4ba0`，`n8` Z 区间 `[0.0, 191.5] mm`，`saved_file_reloaded_and_verified=true`）通过。 |
| BUG-364 | BUG | 已关闭 | 0.115.0 | v0.115.0 | `crosscad/exporter.py` 导出 `through_all_both`、非对称盲深 `depth2`（按 `world_extent_along_zdir_mm` 消歧方向）及单侧 `through_all`/`up_to_next`/`up_to_surface` 的 `reversed`；`profile.py`/`compiler.py` 支持 `both_sides: true` 别名。单测与 Creo 10 实机往返（`build_job_id=fdb8999b94fb41a9856ad33e32db7d9e`、`export_job_id=97689f73f51f4fb98fa7943c71c7a222`）通过。 |
| BUG-365 | BUG | 已关闭 | 0.115.0 | v0.115.0 | `crosscad/exporter.py` 基于 `instr_types`（`101` 单边 vs `102`/`114` 切向链）导出真实 `propagate_tangent`（缺省兼容 `True`）并合批同一 `PRO_FEAT_ROUND` 内同半径同传播模式的 set；`compiler.py` 对 `propagate_tangent=False` 显式下传 `propagate="single"`。单测与 Creo 10 实机往返（`export_job_id=97689f73f51f4fb98fa7943c71c7a222`）通过。 |
| FEAT-250 | FEAT | 已关闭 | 0.115.0 | v0.115.0 | `crosscad/compiler.py` 对纯 `component`/`mate` 装配 IR 离线返回单条简洁 `GAP_UNSUPPORTED_NODE_V1`（带计数与 `creo_new_assembly` + `assemble_component` 指引）。单测通过。 |
| FEAT-251 | FEAT | 已关闭 | 0.115.0 | v0.115.0 | `job_compact.py` 与 `compact_sections.py` 将 `native_bundle` 纳入 `SUMMARY_RESULT_KEYS` 与 `PROTECTED_RESULT_KEYS`，`detail="summary"` 透出 `native_bundle` 及不完整 `warning`。单测通过。 |
| FEAT-252 | FEAT | 已关闭 | 0.115.0 | v0.115.0 | `tools_model.py` 在 `response_detail in ("compact","summary")` 且 >20 节点时截断 `ir_compilation.node_to_labels`/`compatibility` 改出计数摘要；`job_compact.py`/`compact_sections.py` 在 `detail="poll"` 默认省略长 `step_verifications`（支持 `sections=["step_verifications"]`）；`tools_jobs.py` 补充 ~180 s 客户端超时与 `wait_seconds=60..90` 建议。单测通过。 |
| FEAT-253 | FEAT | 已关闭 | 0.115.0 | v0.115.0 | 同步更新 `.agents/skills/creo-modeling/`（`SKILL.md`、`references/crosscad_interop.md`、`references/round.md`、`references/job_results.md`）与 `docs/CAPABILITY_MATRIX.md` 至 `0.115.0`。单测通过。 |

## 实机与离线验收证据

1. **Creo 10.0.0.0（`release_numeric=42`）实机回归**（`tools/live_tests/test_v0115_excavator_ir_feedback_live.py`，3/3 通过）：
   - `BUG-363`：未改动 `exc_idler_wheel.ir.json` 前缀直通 `creo_execute_ir`，自动探测 `source_cad="creo"`，实测 `n8` Z 范围 `[0.0, 191.5] mm`（修复前为 `[191.5, 383.0] mm`），`job_id=c44e8557f93a4e778683c2c6dbdb4ba0`，`saved_file_reloaded_and_verified=true`。
   - `BUG-362`：含共线 `construction: true` 轴线的实体 `revolve` IR 直通 `creo_execute_ir`，`job_id=eef429414efd4240afcb455bda702cf5`，零 `REVOLVE_SKETCH_POINTS_DISTORTED`，`saved_file_reloaded_and_verified=true`。
   - `BUG-364` / `BUG-365`：非对称双侧盲深拉伸（`depth=20, depth2=12`）+ 双侧贯穿切 + `propagate="single"` 单边圆角实机建模（`build_job_id=fdb8999b94fb41a9856ad33e32db7d9e`）→ `export_ir_source`（`export_job_id=97689f73f51f4fb98fa7943c71c7a222`）→ `normalize_creo_ir_source`，产出 `source_cad="creo"`、`extrude_direction_basis="sketch_frame"`、`depth2=0.012`、`end="through_all_both"`、`propagate_tangent=false`。
2. **定向单测与静态检查**：
   - `tests.unit.test_v0115_excavator_ir_feedback_fixes`、`test_v0114_rover_feedback_fixes`、`test_crosscad_compiler`、`test_crosscad_m5_exporter`、`test_crosscad_profile`、`test_ir_contract_golden`、`test_bug242_poll_view`、`test_compact_sections`、`test_v0108_feedback_fixes` 共 96/96 通过（0 失败 0 错误）。
   - `ruff check src tests tools` 全部通过（0 问题）；`ruff format` 已对齐全部修改文件。
3. **发版门禁**：全量 `tools/test_unit.py`（发布提交 `75682529a1e2395ba2e5fa41479397a5cdf8ff2d`，`run_id=c965240b7ff845ec98298e42ea6340f9`，源码指纹 `f74ca641a27354e52f1c278274ddb653217efad9629f3922fffe9c8900ce5451`，工作区因 10 项既有未跟踪 `.md` 标记 `dirty=true`，`6153` 项运行 / `14` 项跳过 / `0` 失败 / `0` 错误）与 `CLEAN_TREE_SMOKE_MODULES` 5 套件源码包解压冒烟（`tools/package.py` 内实跑）均已通过。

## 已知边界与未测范围

- 开放台账维持 `FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项。
- 本版未改动 C++ 原生源码，未重编 `creo_worker.exe`；Creo 内核在邻近已有 G1 圆角转角处对逐边 `round(propagate="single")` 仍可能跨角传播（建议按同半径合并为 `reference_mode="single_feature", propagate="single"`，已写入 `round.md`）。
- 原生 `round(on_reference_failure="skip_failed")` 目前仅兜底 `edge_filter` 0 命中与再生失败，不兜底单个 `geometry_selector` 0 命中（已在 `round.md` 写明）。
- `exc_sprocket_wheel03` / `exc_track_shoe05` / `exc_chassis_frame` 源包本身由修复前 `0.114.0` 导出（已拆散圆角且硬编码 `propagate_tangent=true`、缺 `depth2`），本轮完成 `export_ir_source` 新导出往返实机核验与 `exc_idler_wheel` 前缀直通验证；未用旧包全量重跑 5 件整件直通与 56 场景黑盒。
- 作业 `request.json` 仍保留内部 `defaulted_fields`（已于 `SKILL.md` / `job_results.md` 提示重喂 `creo_execute_plan` 前剥离）；`source.zip` 解压干净树独立 venv 全量单测（DEV-075）在发版流程外按需执行。
