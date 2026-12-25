# MCP_CREO_MechDog 0.115.0 版本说明

发布日期：2026-12-25 · 版本类型：MINOR · 上一版本：0.114.0

## 本版亮点（挖掘机履带底盘 `Out_IR` 实机反馈修复：IR 方向、双侧拉伸、回转中心线、圆角传播合批与回执精简）

1. **修复实体 `revolve` 未在 `raw_operations` 注入 `centerline`（`BUG-362`）**：
   - `src/creo_mechdog/crosscad/compiler.py` 将 `_inject_revolve_centerlines(operations)` 移到 `raw_ops = copy.deepcopy(operations)` 之前，覆盖实体与曲面全部 `revolve` 特征；若草图内已存在端点重合的 `construction: true` 构造线则原地提升为 `centerline` 实体，避免重复叠加及触发 `REVOLVE_SKETCH_POINTS_DISTORTED`。
2. **修复 `FEAT-247` 误翻 Creo 导出 IR 的翻转草图拉伸方向（`BUG-363`）**：
   - `src/creo_mechdog/crosscad/exporter.py` 在导出图根显式写入 `"source_cad": "creo"` 与 `"extrude_direction_basis": "sketch_frame"`；
   - `src/creo_mechdog/crosscad/profile.py` 新增 `_detect_source_cad`，在未显式声明时自动从同级 `.baseline.json` 与 `manifest.json` 探测 `source_cad`；
   - `src/creo_mechdog/crosscad/compiler.py` 与 `src/creo_mechdog/server_parts/tools_model.py` 仅在非 Creo（SW 标称基准面约定）来源下执行 `FEAT-247` 翻转对齐，不再双重翻转 Creo 导出 IR。
3. **补齐 `export_ir_source` 双侧拉伸与单侧 `through_all` 方向导出（`BUG-364`）**：
   - `src/creo_mechdog/crosscad/exporter.py` 完整导出双侧贯穿 `through_all_both`、非对称双侧盲深 `depth2`（结合 `world_extent_along_zdir_mm` 自动消歧正反方向）及单侧 `through_all`/`up_to_next`/`up_to_surface` 的 `reversed`；
   - `src/creo_mechdog/crosscad/profile.py` 与 `compiler.py` 同步支持 `extrude.both_sides: true` 别名。
4. **修复圆角/倒角 `propagate_tangent` 硬编码并合批同特征同半径圆角 set（`BUG-365`）**：
   - `src/creo_mechdog/crosscad/exporter.py` 读取 PTC `ProCrvcollection.h` 的 `instr_types`（`101` 单边 vs `102`/`114` 切向链）推导真实 `propagate_tangent`（缺省兼容 `True`），并将同一 `PRO_FEAT_ROUND` 内同半径、同传播模式的 set 合批为单个 `fillet` 节点（去重重复锚点）；
   - `src/creo_mechdog/crosscad/compiler.py` 在 `propagate_tangent=False` 时显式下传 `propagate="single"`。
5. **优化纯装配 IR 离线拒收提示（`FEAT-250`）**：
   - `creo_execute_ir` 遇到纯 `component`/`mate` 装配图时，改为返回单条简洁 `GAP_UNSUPPORTED_NODE_V1`（带 `component`/`mate` 计数与 `creo_new_assembly` + `assemble_component` 指引），不再铺数十条重复 GAP 噪音。
6. **`creo_get_job(detail="summary")` 透出 `native_bundle`（`FEAT-251`）**：
   - `job_compact.py` 与 `compact_sections.py` 将 `native_bundle` 纳入 `SUMMARY_RESULT_KEYS` 与 `PROTECTED_RESULT_KEYS`，并在 `complete=false` 时附顶层 `warning`。
7. **精简 `creo_execute_ir` 排队回执与 `detail="poll"` 终态体积（`FEAT-252`）**：
   - `tools_model.py` 在 `response_detail in ("compact", "summary")` 且节点/兼容性项超过 20 时改出 `node_to_labels_truncated` 与 `compatibility_summary`；
   - `job_compact.py` / `compact_sections.py` 在 `detail="poll"` 未显式传 `sections` 时默认省略长 `step_verifications`（可显式传 `sections=["step_verifications"]` 或 `detail="compact"` 读取）；
   - `tools_jobs.py` 在 `wait_seconds` 描述中明确提示常见 MCP 客户端 ~180 s 超时上限并建议 `wait_seconds=60..90`。
8. **同步更新 `creo-modeling` 调用端手册与能力地图（`FEAT-253`）**：
   - 更新 `.agents/skills/creo-modeling/`（`SKILL.md`、`references/crosscad_interop.md`、`references/round.md`、`references/job_results.md`）与 `docs/CAPABILITY_MATRIX.md` 至 `0.115.0`。

## 升级提示

- 本版本为纯 Python / Skill / 文档变更，无 C++ 原生源码变更，无需重编 `creo_worker.exe`（沿用上一版二进制）。
- 完整验收记录与证据见 [RELEASE-0.115.0.md](../validation/RELEASE-0.115.0.md)；全量单测与 Creo 10 实机回归均已通过。
