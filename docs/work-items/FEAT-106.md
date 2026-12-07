# FEAT-106：草图快捷原语（`rounded_rectangle`/`slot`）、`creo_new_loft_part` 精简回执、B 样条切除采样与回调诊断分层

**分类：已有修复但待验收**（目标版本：0.55.0）

## 目标与范围

1. **草图快捷原语**：在 `schema.py` 与 `sketch_primitives.py` 新增 `rounded_rectangle`（`min`/`max`/`corner_radius`）与 `slot`（`start`/`end`/`radius`），验证后确定性展开为闭合的原生 `line`+`arc` 实体，全链路草图/拉伸/扫掠/放样零 C++ 改动直接复用。
2. **`creo_new_loft_part` 支持 `response_detail="compact"`**：对齐 `creo_execute_plan`，精简回包中的 `operations` 与 `seed_preflight`，保留 `job_id`/`model_id`/`revision`/`seed` 摘要。
3. **`b_spline` 切除可选采样适配**：`ExtrudeOp` 新增 `b_spline_cut_approximation_segments`（`mode="cut"` 有效），在 `plan_mirror.adapt_bspline_cut_extrudes` 中派生带 `approximation_segments` 的草图并回传 `b_spline_cut_adaptation`，避免整批计划因原生闭合 B 样条零去料回滚。
4. **回调状态诊断分层**：`blend_callback.callback_guidance` 在 `reason="service_source_changed"` 时返回 `next_action="restart_mcp_service"`，与 Creo UI 手动启动回调明确区分。

## 实测与验证证据（2026-12-02）

- **分支与环境**：`codex/feat-106-frigate-mcp-improvements`（基于 `db5d217a`），Windows + Python 3.12 + Creo 10.0.0.0（release 42）。
- **离线单测**：`tests/unit/test_feat106_to_109.py` 10/10 通过。
- **Creo 10 实机验收**（`tools/live_tests/test_feat106_to_109_live.py`）：
  - `rounded_rectangle` + `slot` 拉伸与贯通切除：`102261.946 mm³`（解析期望 `102261.947 mm³`），`saved_file_reloaded_and_verified=True`。
  - `b_spline_cut_approximation_segments=32` 三次 Bézier 切除：体积 `2693765.14 mm³`（`< 3000000`），`saved_file_reloaded_and_verified=True`。
  - `creo_new_loft_part(response_detail="compact")` + `rounded_rectangle`：回执省略 `operations` 并返回精简 `seed_preflight`，体积 `23061.50 mm³`，`saved_file_reloaded_and_verified=True`。
- **未测范围**：Creo 9 / 12.4 实机与 WorkBuddy 黑盒验收待排期。
