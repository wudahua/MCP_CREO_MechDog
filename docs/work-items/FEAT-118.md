# FEAT-118：对称拔模自动拆分与圆角自交预检、同草图相接闭合环自动并集、轻量 `status` 视图及 `round`/装配口径完善

**分类：已有修复但待验收**（2026-12-03 开发分支 `codex/v0.57.0-feedback1203-fixes`；目标版本：0.57.0）

## 问题与范围

- **来源**：2026-12-03 Creo 10.0.0.0 + `0.56.0` 护卫舰反馈（S7 / S9）与机械爪反馈（问题 4 / 5 / 6）。
- **修复**：
  - `plan_mirror.adapt_symmetric_draft_extrudes` 自动将 `direction="symmetric"` 带拔模的盲深拉伸拆为正/负两段 `depth/2`；`_check_draft_collapse` 增加圆角矩形/腰孔/凸圆弧 `DRAFT_FILLET_SELF_INTERSECTION` 预检。
  - 新增 `contour_union.py` 对同草图内相接/重叠的合法闭合多边形自动求 2D 精确并集。
  - 为 `creo_inspect_model`/`creo_get_job` 增加 `section="status"`、为 `creo_list_models` 增加 `detail="status"`（<1 KB 标量视图）。
  - 原生 `generic_round` 回执新增 `solving_mode`（`single_set_chain` / `single_edge`）与 `reference_count`；`server.py` 与 `docs/REFERENCE_SYNTAX.md` 文档化圆角集合链求解语义与装配每实例物理副本磁盘口径。

## 验收

- Creo 10.0.0.0 实机 `tools/live_tests/test_feedback1203_live.py` 验证 H 形 3 矩形自动并集拉伸（`V=48000.00 mm³`）与对称带拔模自动拆分（`V=46556.37 mm³`），均 `saved_file_reloaded_and_verified=true`；全量单测通过；待 WorkBuddy 黑盒与 Creo 9/12.4 验收。
