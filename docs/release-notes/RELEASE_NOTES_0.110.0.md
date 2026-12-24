# MCP_CREO_MechDog 0.110.0 版本说明

发布日期：2026-12-25 · 上一版本：0.109.0 · 版本类型：MINOR（有 C++ 原生变更，已重编 `creo_worker.exe`；公开工具 130 / 默认 compact 20；内置种子 12 枚；`creo-modeling` 手册已同步至 `0.110.0`）。

## 一、核心交付（Phase 2 核心建模突破）

1. **FEAT-114｜草图 2D 布尔外环合并进阶与伴随基准面自动清理**
   - `src/creo_mechdog/contour_union.py` 新增混合线段/圆/圆弧解析 2D 布尔外环合并：精确求解线-圆与圆-圆交点，按中点内外判别过滤内部段，直接输出解析 `line` + `arc(three_points=...)`，避免折线离散误差。
   - `native/feature_state.cpp` 与 `schemas/feature_ops.py` 为 `feature_state(action="delete")` 新增 `clean_orphan_datums: bool = True`（默认开启）：删除特征后自动识别并清理零下游的非系统伴随基准面，同时严格保留被其他剩余特征引用的共享基准面与系统默认基准。
2. **FEAT-098｜关联式特征镜像（`mirror(associative=true)`）**
   - 严格遵循 PTC SDK `ProMirror.h` Note 1（禁用 `PRO_FEATURE` 避免 Creo 10 主线程挂死），在 `schemas/pattern.py`、`plan_mirror.py` 与 `native/mirror_draft_sweep.cpp` 实现原生回放镜像 + `ProFeatureDimensionVisit` + `ProRelset` 逐行验证写入 `<mir_sym> = <src_sym>` 关系式，并输出 `bound_relations`/`bound_dimension_pairs`。
   - 修改源特征尺寸（如 `creo_set_dimensions` 修改源凸台深度 `12→24 mm`）并再生后，镜像侧自动对称随动更新。
3. **FEAT-094｜已有零件免常驻回调追加放样与 7+ 截面/导线边界**
   - `native/import_geometry.cpp` 接入 PTC 官方 `ProImportfeatCreate`（`ProImportfeat.h`），为 `import_geometry` 新增 `mode="add"|"cut"|"new_body"`（保留默认 `mode="new_part"` 100% 向后兼容）。
   - 新增 `src/creo_mechdog/loft_append.py`（`append_loft_callback_free`），经 12 枚免回调种子 `creo_new_loft_part` → STEP 解析 B-Rep 导出 → `import_geometry(mode=...)` 免回调向已有零件追加 2–8 截面平滑放样（含 7/8 截面）与 2–6 截面直纹放样，并清理临时会话件；对 9+ 平滑、7+ 直纹与引导线做明确 Fail-Closed（`LOFT_CALLBACK_FREE_LIMIT_EXCEEDED` / `LOFT_CALLBACK_FREE_GUIDES_UNSUPPORTED`）。
4. **FEAT-101｜边界混合连续性参数扩展（部分交付，保留 SDK 边界）**
   - `src/creo_mechdog/surface_ops.py` 与 `native/surface_loft.cpp` 扩展 `surface_loft` `tangent` 切线拉伸因子 `stretch ∈ (0, 5]` 与 `first_guide`/`last_guide` 导线边界切矢支持。
   - G2 `curvature` 连续受 PTC SDK `Probbl.h` 上限（仅公开 `TAN_COND_FREE` 且 FEAT-065 T2b 实测值 3 未产生 G2）限制保持明确 Fail-Closed；本机 Creo 10 会话 `resident_panel` 未加载，常驻面板边界混合联调保留在 `BACKLOG.md` 待加载常驻 DLL 后补跑。

## 二、验证摘要

- **Creo 10.0.0.0 实机专项验证**（`tools/live_tests/test_v0110_phase2_live.py`，全部 `saved_file_reloaded_and_verified=true`）：
  - `FEAT-114`：圆+矩形耳片 `V=3266.285 mm³`（相对误差 `0.0`）、双圆 8 字 `V=5388.595 mm³`（相对误差 `0.0`）；删除孤立特征后 `DP_ORPHAN` 自动清除且共享基准面 `DP_SHARED` 保留。
  - `FEAT-098`：源凸台深度 `d38: 12→24 mm` 后体积 `18400.0→20800.0 mm³`（双侧同步增长），质心 `cg_x=0.0000 mm` 严格对称。
  - `FEAT-094`：7 截面平滑放样免回调追加至既有方块 `36000.0→70393.51 mm³`（`+34393.51 mm³`）。
  - `FEAT-101`：Creo 10 `element_tree` Fail-Closed 门控核验通过，自由曲面拉伸与加厚 `V=2781.89 mm³` 通过。
- **公开 MCP 黑盒回归**（`tools/blackbox/` `run_id=e62db2`）：`s09`、`s19`、`s20`、`s29`、`s36`、`s42` **6/6 通过**（0 失败，耗时 `46.016 s`）。
- **离线门禁**：`tools/dev_check.py`（Ruff 0 问题、clang-format 0 未格式化、离线验收 3/3、全量单测 0 失败 0 错误）、`check_backlog_counts.py`、`check_doc_links.py`、`check_doc_drift.py` 全部退出码 0。

## 三、升级提示

本版包含 `native/feature_state.cpp`、`native/mirror_draft_sweep.cpp`、`native/surface_loft.cpp`、`native/import_geometry.cpp` 原生变更，升级后请重编 `creo_worker.exe` 并重启 MCP 服务以加载最新二进制。
