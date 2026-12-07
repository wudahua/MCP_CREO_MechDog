# FEAT-107：`creo_extrude` / `ExtrudeOp` 原生拔模角（`draft_angle`）

**分类：已有修复但待验收**（目标版本：0.55.0）

## 目标与范围

1. 基于 Creo 10 C TOOLKIT `ProExtrude.h`（`PRO_E_EXT_COMP_DRFT_ANG` / `PRO_E_EXT_DRFT_ANG` / `PRO_E_EXT_DRFT_ANG_VAL`），在 `ExtrudeOp` 与 `creo_extrude` 新增可选 `draft_angle`（`-85°..+85°`，仅限实心 `blind` 拉伸，与 `surface`/`through_all`/`thin` 互斥）。
2. 在 `native/generic.cpp` 写入拔模元素树并回读 `draft_enabled`/`requested_draft_angle_deg`/`effective_draft_angle_deg`，经 `operation_results.normalize_extrude_depth` 透传至回执。

## 实测与验证证据（2026-12-02）

- **分支与环境**：`codex/feat-106-frigate-mcp-improvements`，Creo 10.0.0.0（release 42）。
- **Creo 10 实机验收**（`tools/live_tests/test_feat106_to_109_live.py`，100×100×50 mm 方棱台）：
  - `draft_angle=+15.0`（外张）：实测 `645940.72 mm³` vs 解析公式 `645940.73 mm³`，`draft_enabled=True`，`saved_file_reloaded_and_verified=True`。
  - `draft_angle=-15.0`（内收）：实测 `377991.53 mm³` vs 解析公式 `377991.54 mm³`，`draft_enabled=True`，`saved_file_reloaded_and_verified=True`。
- **未测范围**：Creo 9 / 12.4 实机与 WorkBuddy 黑盒验收待排期。
