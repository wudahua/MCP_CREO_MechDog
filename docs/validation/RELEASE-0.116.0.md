# 发布记录：MCP_CREO_MechDog 0.116.0

- **版本**：`0.116.0`（MINOR）
- 上一版本：0.115.0（Tag `v0.115.0`，Commit `75682529a1e2395ba2e5fa41479397a5cdf8ff2d`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.116.0
- **远端核对状态**：已验证（2026-12-25，Release `497360834`；`tools/check_release_assets.py --tag v0.116.0` 从远端逐个下载复核并退出码 0，输出 `v0.116.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`；详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版为纯 Python / Skill / 文档变更，无 C++ 原生源码改动，无需重编 `creo_worker.exe`。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.116.0-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.116.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.116.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `8f8a4a2010de32352f34dbb6cd1b78e8880862a36b672b9d4c590d867132015d`） |
| `MCP_CREO_MechDog-0.116.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-366 | BUG | 已关闭 | 0.116.0 | v0.116.0 | `crosscad/compiler.py` 对居中圆/同心圆环 `sweep` 省略 `profile_frame`，规避 3 段开放路径（`elbow_box`/`elbow`/`elbow_45`）的 `trajectory_reversed=true` / `requested_frame_not_in_section_plane`。单测及 Creo 12.4 实机 `elbow 45.graph.json`（`job_id=aefd294240ee4c03b228b7c0c737573d`、`V=12218.093 mm³`、`dV=+0.000001%`）与 `elbow box.graph.json`（`job_id=1690e8014b7047ca8aba814999ea8b0a`、`V=13259.661 mm³`、`dV=+0.000002%`）通过。 |
| BUG-367 | BUG | 已关闭 | 0.116.0 | v0.116.0 | `crosscad/compiler.py` 在保留 `v0.115.0` `source_cad="creo"` 不翻转的前提下，对 SW 外偏移面翻转帧（如 `motor.n5`/`n6`）保留显式 `reversed` 并发出 `CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT`；`tools_model.py` 将 `compiled.warnings` 提升合并至顶层 `result["warnings"]`。单测及 Creo 12.4 实机未改原件 `motor.graph.json`（`job_id=446ff27ebdc94ffc8f300fed4fe1754f`、`V=5711.415 mm³`、`dV=+0.000008%`、`saved_file_reloaded_and_verified=true`）通过。 |
| BUG-368 | BUG | 已关闭 | 0.116.0 | v0.116.0 | `component_identity.py` 递归遍历父别名 `component_aliases`（回退只读 `model_loader`/`model_registry.read_control`），新增 `nested_label_path`/`leaf_component_label`/`leaf_source_model_id`/`leaf_source_revision`；`bridge_parts/job_compact.py` 在 `compact_job`/`poll_job` 补齐 `native_bundle.complete=false` 顶层 `warning`。单测通过。 |
| FEAT-254 | FEAT | 已关闭 | 0.116.0 | v0.116.0 | `creo_execute_ir` 支持 `response_detail="summary"|"poll"|"compact"|"full"` 与可选 `infer_missing_datum_frames=false`（开启时推导无面锚点标准 `front`/`top`/`right` Y-up 基准帧并告警 `CROSSCAD_SKETCH_FRAME_INFERRED`，默认仍严格 `MISSING_SKETCH_FRAME`）；清理 `profile.py` `"apply mates in M4"` 提示；更新 `compact_tool_schema.py` 与 `compact_tool_surface.json`。单测及 Creo 12.4 实机 `cup.graph.json`（`job_id=bc3e4261e2804f60b4da6bdd868724ae`、`V=7000.351 mm³`、`dV=-0.000244%`）与 `10.graph.json`（`job_id=7f1913f4373f4a22bb1046a997a320e9`、`V=6691.592 mm³`、`dV=+0.000005%`、`detail="summary"`）通过。 |
| FEAT-255 | FEAT | 已关闭 | 0.116.0 | v0.116.0 | `crosscad/compiler.py` 支持 SW `helix.reverse: true` 并换算 `helical_sweep` 反向轴 `start_angle_deg`/`handedness`；支持 `sweep(path=helix, sketch=...)` 编译为 `helical_sweep(frame_mode="constant_normal_follow_axis", profile_frame=...)`。单测与真实 `tyre.graph.json` 离线全图编译（0 错误 0 GAP）通过。 |
| FEAT-256 | FEAT | 已关闭 | 0.116.0 | v0.116.0 | 在保留 `v0.115.0` 挖掘机说明的基础上，同步更新 `.agents/skills/creo-modeling/`（`SKILL.md`、`references/crosscad_interop.md`、`references/job_results.md`、`references/assembly.md`、`references/sweep.md`）与 `docs/CAPABILITY_MATRIX.md` 至 `0.116.0`。单测通过。 |

## 实机与离线验收证据

1. **Creo 12.4.0.0 实机 IR 回归（5/5 一次通过，全部 `saved_file_reloaded_and_verified=true`）**：
   - `motor.graph.json`（原样未改，`infer=false`，`detail="full"`）：`job_id=446ff27ebdc94ffc8f300fed4fe1754f`，`V=5711.415444 mm³`（目标 `5711.415`，`ΔV=+0.000008%`），顶层 `warnings` 含 `CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED` 与 `CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT`。
   - `cup.graph.json`（`infer=true`，`detail="summary"`）：`job_id=bc3e4261e2804f60b4da6bdd868724ae`，`V=7000.350918 mm³`（目标 `7000.368`，`ΔV=-0.000244%`）。
   - `elbow 45.graph.json`（`infer=true`，`detail="summary"`）：`job_id=aefd294240ee4c03b228b7c0c737573d`，`V=12218.093151 mm³`（目标 `12218.093`，`ΔV=+0.000001%`）。
   - `elbow box.graph.json`（`infer=true`，`detail="summary"`）：`job_id=1690e8014b7047ca8aba814999ea8b0a`，`V=13259.661212 mm³`（目标 `13259.661`，`ΔV=+0.000002%`）。
   - `10.graph.json`（`infer=true`，`detail="summary"`）：`job_id=7f1913f4373f4a22bb1046a997a320e9`，`V=6691.592352 mm³`（目标 `6691.592`，`ΔV=+0.000005%`）。
2. **离线全图编译与定向单测**：
   - `tyre.graph.json` 离线全图编译通过（`ops=37`, `raw=21`, `frame_mode=constant_normal_follow_axis`, `start_angle_deg=-135.0`, `handedness=right`，0 错误 0 GAP）。
   - 定向单测（`test_v0116_rover_ir_fixes`、`test_v0115_excavator_ir_feedback_fixes`、`test_v0114_rover_feedback_fixes`、`test_budget_trimming_regression`、`test_crosscad_compiler`、`test_crosscad_loft_sweep`、`test_compact_tool_surface`、`test_result_projection_golden`、`test_ir_contract_golden`）109/109 通过；`ruff check` 0 问题，`ruff format` 已对齐。
3. **发版门禁**：全量 `tools/test_unit.py`（发布提交 `774b87d580b2e380fc45470fa050d1cc4f78078e`，`run_id=9c4705a35de44d80afc53ebd36805a1a`，源码指纹 `89890a8b51d6d9b52a8c2e79fa520b552b5116a264f0d127db01a0a89e4cafe4`，工作区因既有未跟踪 `.md` 文件与 `tmp_plans/` 标记 `dirty=true`，`6165` 项运行 / `16` 项跳过 / `0` 失败 / `0` 错误）与 `CLEAN_TREE_SMOKE_MODULES` 5 套件源码包解压冒烟（`tools/package.py` 内实跑）均已通过。

## 已知边界与未测范围

- 开放台账维持 `FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项。
- 原生/架构项超出本版纯 Python 范围，留待后续版本：正交圆柱接缝顶点 6 边打平消歧（`t_pipe.n7`，`geometry_selector.cpp`）、`creo_execute_ir` 装配 IR 直通、`helical_sweep` 6 实体分块合块与性能。
- `tyre.graph.json` 本轮已通过离线全图编译，未在本轮重跑长达 ~258 s 的 `tyre` 全模型 Creo 12.4 再生。
- 全量 56 场景黑盒本轮未重跑。
