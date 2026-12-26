# MCP_CREO_MechDog 0.121.0 版本说明

发布日期：2026-12-26 · 版本类型：MINOR · 上一版本：0.120.1

## 本版亮点（`FEAT-257` 阶段 4B 参数联动扩展、钣金嵌套 schema / 闭合卷边配方与全量 56 场景黑盒回归）

本版为**纯 Python / Skill / 配方 / 文档变更，无需重编 `creo_worker.exe`**；公开工具仍为 130 个，默认工具面维持 `compact=20`，内置种子 12 枚，内置工程配方增至 **15 篇**。

1. **`FEAT-257` 阶段 4B Fail-Closed 参数联动扩展（部分交付，保留独立机器 B / SW 消费端跨端复核余项）**：
   - 在 `src/creo_mechdog/crosscad/analysis_doc.py` 与 `param_edit.py` 基础上，沿统一 RFC 6901 JSON Pointer + `locator` + `semantic` 契约扩展支持：
     - **拉伸深度（`extrude_depth` / `extrude_depth2`）**：支持盲深单侧/双侧安全绑定；对 `through_all` 等非盲深、等深双侧（`depth == depth2`）以及节点重排一律 Fail-Closed（`native_write_allowed=False`）。
     - **圆角/倒角尺寸（`fillet_radius` / `chamfer_distance` / `chamfer_distance2` / `chamfer_angle`）**：结合特征标签与 `edge_anchors_mm` 定位校验；支持真实 Creo 10 消费角圆角柱面回退校验（错半径/远端柱面/空曲面仍阻断），多边独立半径或等距 D1==D2 歧义一律拒收。
     - **阵列数量与间距/角度（`linear_pattern_count` / `linear_pattern_spacing` / `circular_pattern_count` / `circular_pattern_angle`）**：严格校验整数数量 `2..500` 与角度界限，`full_circle=true` 的 360° 角度标为 `derived_only`；新增 `verify_pattern_edit_topology` 对比包络跨度、圆柱面数与面数变化。
     - **草图显式驱动尺寸（`FEAT-235` `sketch_length` / `sketch_distance` / `sketch_angle`）**：识别 `driving=false` / `driven=true` / `reference=true`、未绑定 `eid` 及重复冲突约束并 Fail-Closed；新增 `apply_graph_parameter_edit` 支持对无歧义轴对齐四边矩形/单直线/圆同步几何、重跑 `compile_sw_graph` 预检并刷新 `parameters[]` 与 `integrity.payload_sha256`。
   - **Creo 10 实机闭环（`tools/live_tests/test_v0121_feat257_param_edit_live.py`，耗时 `88.99s`，4/4 全通过且全部 `saved_file_reloaded_and_verified=true`）**：
     - 双侧拉伸（`n2_depth=20→30→20`、`n2_depth2=10→15→10`）：`96,600→128,800→96,600 mm³` 与 `96,600→112,700→96,600 mm³`，恢复误差均为 `0.0 mm³`；等深双侧负例拦截为 `AMBIGUOUS_EXTRUDE_DEPTH_SIDES`。
     - 单边圆角（`n3_radius=4→6→4`）：`locator_verified=true`，`ΔV=-85.8405 mm³`（精确解析 `-85.8407 mm³`，误差 `0.000273 mm³`），恢复误差 `0.0 mm³`。
     - 线性阵列（`n5_count=3→4`、`n5_spacing=25→20`）：`ΔV=-785.3982 mm³`，`bbox_span_delta_mm=[0,0,0]`，`cylinder_count_delta=+2`（Creo 每圆孔为 2 张半圆柱面），恢复误差 `0.0 mm³`。
     - 草图显式驱动尺寸（`n1_dim0_length=60→80→60`）：`36,000→48,000→36,000 mm³`，X 跨度 `60→80 mm`，恢复误差 `0.0 mm³`。
2. **手动伸缩梯反馈剩余 2 项低成本优化（`FEAT-258`）**：
   - **`sheetmetal_flange` 嵌套 schema 展开**：补全 `SheetmetalFlangeOp.{relief, miter_cuts, corner_relief}` 字段说明，并在 `creo_capabilities` 新增 `_nested_model_fields` 自动展开 `FlangeMiterCuts` / `FlangeRelief` / `FlangeCornerRelief` 子字段（`keyword="sheetmetal_flange"` 回执 `6,272 B`，`category="sheetmetal"` `28,475 B`，均在 32 KiB 预算内）；同步更新 `docs/reference/sheetmetal.md`。
   - **180° 闭合卷边实体等效配方**：新增 `src/creo_mechdog/recipes/sheetmetal_closed_hem.md`（基板 + 4 条独立 `new_body=true` 卷边体 + 45° 梯形棱柱 `boolean_bodies(method="intersect")` 按 `c_half = g / sqrt(2)` 斜接裁切 + `union` 并集），同步 `recipes/index.json`、`sheetmetal_bent_bracket.md` 与 `creo-modeling` 手册（配方共 **15 篇**）。
3. **Creo 10 全量 56 场景公开 MCP 黑盒回归（`FEAT-258`）**：
   - 在 Creo 10.0.0.0 上串行执行 `python -m tools.blackbox --all`，**56/56 全部通过**（`run_id=e21456`，0 失败 / 0 跳过 / 0 错误，耗时 `320.578s`）。

## 升级提示、门禁与未测范围

- **无 C++ 源码变更，无需重编 `creo_worker.exe`**；更新 Python 源码并重启 MCP 服务即可生效。
- 本版全量单测已通过（以本版绑定的 `tools/test_unit.py` 报告与发布后回填为准）；`tools/dev_check.py`、`check_backlog_counts.py`、`check_doc_links.py`、`check_doc_drift.py` 与 `check_worktree_clean.py` 均通过，完整记录见 [RELEASE-0.121.0.md](../validation/RELEASE-0.121.0.md)。
- 未测范围：`FEAT-257` 仍待独立机器 B / SolidWorks 消费端跨端复核；本轮未执行 Creo 9 / 12.4 跨版本复测与 `creo_worker.exe` 重编。
