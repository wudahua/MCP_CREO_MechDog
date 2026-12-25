# MCP_CREO_MechDog 0.116.0 版本说明

发布日期：2026-12-25 · 版本类型：MINOR · 上一版本：0.115.0

## 本版亮点（在 `v0.115.0` 挖掘机 IR 修复基础上，合入火星车结构原型 IR 全量实测修复）

1. **修复 C1 `sweep` 居中圆/同心圆环在 3 段开放路径遭遇 `trajectory_reversed=true` 失败（`BUG-366`）**：
   - `src/creo_mechdog/crosscad/compiler.py`（`_compile_sweep_into`）对平移后严格居中圆/圆环截面（`hypot(cx, cy) <= 1e-6`）省略易碎的 `profile_frame`，使 `elbow_box`/`elbow`/`elbow_45` 等 3 段开放路径免疫 Creo 起扫端反向引起的 `requested_frame_not_in_section_plane`（偏心圆与非圆截面仍保留 `profile_frame`）。
2. **修复 SW 外偏移面翻转帧（`motor.n5`/`n6`）静默丢料并将编译告警提升至顶层 `warnings`（`BUG-367`）**：
   - `src/creo_mechdog/crosscad/compiler.py` 在保留 `v0.115.0` `source_cad="creo"` / `extrude_direction_basis="sketch_frame"` 不翻转行为的同时，对 SW 外偏移面翻转帧（`abs(offset) > 1e-12` 且 `offset * dot(f_normal, d_normal) > 0`）保留显式 `reversed` 原意并发出 `CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT`；
   - `src/creo_mechdog/server_parts/tools_model.py` 将 `compiled.warnings` 合并提升至顶层 `result["warnings"]`（保留 `ir_compilation.preflight_warnings`），消除静默漏检风险。
3. **补齐嵌套子装配干涉叶级标识与 `compact`/`poll` 异步 `native_bundle` 不完整告警（`BUG-368`）**：
   - `src/creo_mechdog/component_identity.py` 优先遍历父别名 `component_aliases`（并回退只读 `model_loader`/`model_registry.read_control`），在保持 `label=None`/`label_state="nested_path"`/`top_component_label`/`top_source_model_id` 与原始 `model_name` 不误绑的前提下，新增 `nested_label_path`、`leaf_component_label`、`leaf_source_model_id` 与 `leaf_source_revision`；
   - `src/creo_mechdog/bridge_parts/job_compact.py` 在 `compact_job`（同步覆盖 `poll_job`）补齐 `native_bundle.complete=false` 时的顶层 `warning`。
4. **增强 `creo_execute_ir` 可用性与 SW `0.26.6` 缺失基准帧兼容（`FEAT-254`）**：
   - `creo_execute_ir` 支持 `response_detail="summary"|"poll"|"compact"|"full"` 与可选 `infer_missing_datum_frames=false`（开启时仅推导无面锚点的标准 `front`/`top`/`right` Y-up 基准帧并逐条发出 `CROSSCAD_SKETCH_FRAME_INFERRED`，默认保持严格 `MISSING_SKETCH_FRAME` 拒收）；
   - 清理 `src/creo_mechdog/crosscad/profile.py` 中 `GAP_DEFERRED_ASSEMBLY_MATE` 的内部 `"M4"` 代号，同步更新 `compact_tool_schema.py` 与 `compact_tool_surface.json`。
5. **扩展 CrossCAD C1 `helix.reverse` 与自定义平面截面螺旋扫掠（`FEAT-255`）**：
   - `crosscad/compiler.py` 支持 SW `0.26.6` `helix.reverse: true` 别名并按 `v = axis × start_direction` 同步换算 `helical_sweep` 反向轴 `start_angle_deg`/`handedness`；允许 `sweep(path=helix, sketch=...)`（法向平行螺旋轴、平面过螺旋起点）编译为 `helical_sweep(frame_mode="constant_normal_follow_axis", profile_frame=...)`。
6. **同步更新 `creo-modeling` 调用端手册与能力地图（`FEAT-256`）**：
   - 在保留 `v0.115.0` 挖掘机说明的前提下，更新 `.agents/skills/creo-modeling/`（`SKILL.md`、`references/crosscad_interop.md`、`references/job_results.md`、`references/assembly.md`、`references/sweep.md`）与 `docs/CAPABILITY_MATRIX.md` 至 `0.116.0`。

## 升级提示

- 本版本为纯 Python / Skill / 文档变更，无 C++ 原生源码变更，无需重编 `creo_worker.exe`（沿用上一版二进制）。
- 完整验收记录与 Creo 12.4 实机证据见 [RELEASE-0.116.0.md](../validation/RELEASE-0.116.0.md)；全量单测与 Creo 12.4 实机回归均已通过。
