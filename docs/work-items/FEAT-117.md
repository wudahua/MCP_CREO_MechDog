# FEAT-117：切除多实体作用域 `scope.body_ids`、特征级与 `quilt_feature` 镜像及 `inspect quilts` 暴露 ID/名称

**分类：已有修复但待验收**（2026-12-03 开发分支 `codex/v0.57.0-feedback1203-fixes`；目标版本：0.57.0）

## 问题与范围

- **来源**：2026-12-03 Creo 10.0.0.0 + `0.56.0` 护卫舰反馈（S3 / S4）与机械爪反馈（问题 2）。
- **修复**：
  - `f08_contract.MAX_BODY_IDS` 放开至 100；原生 `body_options` 对多实体切除走 `ProElementReferencesSet`，`scope_applied_report` 用 `ProElementReferencesGet` 回读并校验非目标实体未变。
  - `plan_mirror.adapt_feature_mirrors` 支持同计划坐标拉伸特征跨主平面（XY/XZ/YZ）镜像与链式二次镜像；原生 `generic_mirror` 安全将 `quilt_feature`/`feature` 解析为所属 `PRO_QUILT`/`PRO_CURVE`（绝不向 Creo 传裸 `PRO_FEATURE`）。
  - `native/quilt_query.h` 与 `model_queries.py` 在 `section="quilts"` 暴露 `id` 与 `name`/`feature_names`。

## 验收

- Creo 10.0.0.0 实机 `tools/live_tests/test_feedback1203_live.py` 验证三实体单次切除 `[52, 92]`（`V=10000.00 mm³`、`non_target_bodies_unchanged=true`）、实体特征镜像（`V=52000.00 mm³`）与 `quilt_feature` 镜像 + `inspect quilts` ID（`[82, 95]`），均 `saved_file_reloaded_and_verified=true`；全量单测通过；待 WorkBuddy 黑盒与 Creo 9/12.4 验收。
