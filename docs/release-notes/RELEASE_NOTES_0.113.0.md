# MCP_CREO_MechDog 0.113.0 版本说明

发布日期：2026-12-25 · 版本类型：MINOR · 上一版本：0.112.3

## 本版亮点（挖掘机履带底盘实机反馈修复：圆锥圆角、镜像线性阵列、CrossCAD 互转扩展与 dry_run 修复）

1. **修复 `verify_mode="memory"` 模型上只读 `dry_run` 误报 `unknown_outcome` 与误锁（`BUG-356`）**：
   - 在 `src/creo_mechdog/generic_parts/job_runner.py` 放行未落盘 `memory` 模型的只读查询（原生 `part_file=""` 不再触发 `"Unexpected native output file"` 与通道 `recheck_required`），并将 `part_file` 规范化为 `None`、跳过 `sha256`；
   - 在 `src/creo_mechdog/generic_bridge.py` 为干净 `memory` 模型（`status="ready"` 且无 `part_file`）豁免 `validate_baseline`，允许继续提交后续建模修改；异常非 `memory` 模型仍严格保持 Fail-Closed。
2. **修复圆边 `round` 的 `deduplicate_same_circle` 死循环并改进切向链传播（`BUG-357`）**：
   - `native/round_preview.h` 在显式传 `deduplicate_same_circle=false` 时直接跳过同圆去重并原样提交双半弧至 Creo，不再抛出 Catch-22 拒收；
   - `native/generic_hole.cpp` 的 `curve_collection_with_propagation(propagate_chain=true)` 改用直接绑定到种子引用的 `PRO_CURVCOLL_TAN_INSTR`（替换原先空 `PRO_CURVCOLL_ADD_TANGENT_INSTR`），并改进 `native/generic_round.cpp` 开放切向链失败诊断文案。
3. **修复 CrossCAD `FRAME_REF_CONFLICT` 误告警与 `circular_pattern` 假阳性（`BUG-358`）**：
   - `src/creo_mechdog/crosscad/profile.py` 统一基准面法向为 SW/Creo Y-up（`front=+Z`、`top=+Y`、`right=+X`），消除合法草图的大量误告警，并增强 `FAKE_ZERO_ANCHOR` 与 `MISSING_SKETCH_FRAME` 修复提示；
   - `src/creo_mechdog/crosscad/compiler.py` 对 `feature`/`features[]` 含 `fillet` 或 `chamfer` 的 `circular_pattern` 在离线阶段精准报 `GAP_UNSUPPORTED_SUBMODE`（不再假阳性标为 `compiled`）。
4. **新增原生圆锥曲线圆角 `round.conic_rho` 与 CrossCAD C1 降级扩展（`FEAT-244`）**：
   - `RoundOp` / `creo_round` / `native/generic_round.cpp` 新增 `conic_rho ∈ [0.05, 0.95]`（写入 `ProRound.h` 的 `PRO_ROUND_CONIC_ENABLE` + `PRO_E_RNDCH_CONIC_VALUE` + `PRO_ROUND_CONIC_INDEPENDENT`，回执回读 `native_conic_type`/`native_conic_value` 并纳入 compact `essential` 与 `ROUND` 投影）；
   - `crosscad/compiler.py` 自动下传 `fillet(conic_type=1, conic_rho=...)`、3 单面组 `fillet(mode="full_round")`（按 `[side1, center, side2]` → Creo `[side1, side2, center]` 重排）、单主体 `mirror(bodies=[0])`（整件镜像 + `CROSSCAD_MIRROR_BODIES_AS_PART` 告警），并将 `mirror` 可展开特征扩展至 `revolve`/`sweep`/`linear_pattern`/`circular_pattern`。
5. **新增 `mirror` 展开/回放 `linear_pattern`、`creo_execute_ir(model_name=...)` 与基准单复数别名兼容（`FEAT-245`）**：
   - `src/creo_mechdog/plan_mirror.py`、`native/linear_pattern.cpp` 与 `native/mirror_draft_sweep.cpp` 完整支持同计划与跨计划/任意偏移平面镜像 1D/2D `linear_pattern`（递归镜像 leader 并反射 `direction`/`direction2`）；
   - `creo_execute_ir` 新增可选 `model_name` 参数（与 `model_id` 互斥），同步更新 `compact_tool_schema.py` 与 `compact_tool_surface.json` 快照；
   - `datum_plane` / `datum_axis` 支持互容单复数别名 `references=[{...}]` / `reference={...}`（禁止同时传）。
6. **同步更新 `creo-modeling` 调用端手册与能力地图（`FEAT-246`）**：
   - 修正 `.agents/skills/creo-modeling/references/crosscad_interop.md` 与 `SKILL.md` 的版本矛盾（明确 `creo-ir/1.0` 已于 `0.112.0` 退场并报 `IR_SCHEMA_VERSION_REMOVED`），基线统一升级至 `0.113.0`（C1 `32/36`），补充 SW `frame.xdir × ydir` vs `ref.datum` 法向符号陷阱、`round.conic_rho`、`mirror(linear_pattern)`、`memory` + `dry_run` 与基准别名说明。

## 升级提示

- 本版本包含 C++ 原生变更，升级后需执行 `setup.ps1` 或 `bridge.py build` 重编 `creo_worker.exe`（常驻回调 DLL 与 `protk.dat` 注册路径未变）。
- 完整验收记录与 Creo 12.4 实机证据见 [RELEASE-0.113.0.md](../validation/RELEASE-0.113.0.md)；全量单测通过。
