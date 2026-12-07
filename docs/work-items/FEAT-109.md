# FEAT-109：单零件分色工具 `creo_recolor_part`（按零件/实体/特征/面）

**分类：已有修复但待验收**（目标版本：0.55.0）

## 目标与范围

1. 新增公开工具 `creo_recolor_part` 与计划操作 `recolor_part`（`supported_features` 同步登记，公开工具 116→117），支持对单个受管零件/钣金件按 `part`、`body`、`feature`、`surface` 目标写 RGB 外观。
2. 原生实现位于 `native/appearance.h`（`recolor_part`），采用 `ProMdlVisibleSideAppearancepropsSet` / `ProMdlVisibleSideAppearancepropsGet`（`ProAsmitem`），特征目标自动过滤已合并消费的内部面，逐面校验回读误差 `≤ 1e-6`。

## 实测与验证证据（2026-12-02）

- **分支与环境**：`codex/feat-106-frigate-mcp-improvements`，Creo 10.0.0.0（release 42）。
- **Creo 10 实机验收**（`tools/live_tests/test_feat106_to_109_live.py`）：
  - 单零件同时按 `kind="part"` 与 `kind="feature"(label="boss_ext")` 分色，共涂装 `29` 个活动可见面，`readback_all_within_tolerance=True`，`saved_file_reloaded_and_verified=True`。
- **未测范围**：Creo 9 / 12.4 实机与 WorkBuddy 黑盒验收待排期。
