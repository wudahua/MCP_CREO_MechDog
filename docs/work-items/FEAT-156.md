# FEAT-156：B 样条向心插值与光顺度/残差回执、切轮廓外原生语义（`cut_side`）、`edge_filter` 全边与排除相切边、镜像能力声明与大扫角弧建议

分类：**已有修复但待验收** · 优先级：P0 · 目标版本：0.69.0

来源：2026-12-11/12 指甲刀 5 件 + 装配跨软件实机重建反馈（0.64.0 现场，第 2/3/4/5/6/8/18.4 节）。

## 改动内容

1. **`b_spline.through_points` 向心参数化 + `fit` 与 `fairness` 指标（§2 / §3）**：
   - `src/creo_mechdog/sketch_primitives.py` / `schemas/entities.py` / `schema.py` / `results/annotations.py`：`BSpline` 新增 `parametrization: Literal["centripetal", "chord"] = "centripetal"`（默认向心 `alpha=0.5`）；回执新增 `bspline_fit`（`max_residual_mm`/`rms_mm`/`method`/`parametrization`）与 `bspline_fairness`（`max_control_polygon_excursion_mm`/`bbox_overshoot_mm`/`sign_changes`/`overshoot_warning`），越界时发出 `BSPLINE_FAIRNESS_WARNING`。
2. **`extrude` `mode="cut"` 原生“切轮廓外”语义与面积基准（§5）**：
   - `src/creo_mechdog/schemas/solid.py` / `server_parts/tools_sketch_solid.py` / `native/generic_solid.cpp`：`ExtrudeOp` 与 `creo_extrude` 新增 `cut_side: Literal["inside", "outside"] = "inside"` 及语义别名 `keep: Literal["outside", "inside"]`；`cut_side="outside"` 写入 `PRO_E_STD_MATRLSIDE = PRO_EXT_MATERIAL_SIDE_ONE` 并回读特征树返回 `material_side_readback`；`profile_diagnostics.py` 补充 `material_area_basis`（`closed_region` / `ring_between_loops`）。
3. **`edge_filter` 支持全边选择与排除 G1 相切边（§6 / §18.4）**：
   - `src/creo_mechdog/geometry_selectors.py` / `native/geometry_selectors.cpp`：`edge_filter` 支持 `expected_count="all"` 与 `exclude_tangent_edges: bool`（通过邻面法向夹角 ≤1° 过滤 G1 相切边）。
4. **特征级镜像能力声明与 `mirror_expanded` 标记（§4）**：
   - `src/creo_mechdog/capabilities_parts/families_surface.py`：在 `mirror` 能力声明 `feature_level_mirror: false` 与替代建议。
   - `src/creo_mechdog/plan_mirror.py`：展开的镜像回执记录 `mirror_expanded: true`。
5. **大扫角圆弧（`sweep > 300°`）高危警告与可复制 `dir` 修正片段（§8）**：
   - `src/creo_mechdog/schema.py`：`ARC_MAJOR_SWEEP` 新增 `severity`（`>300°` 为 `"high"`）与 `suggested_fix: {"name": ..., "dir": -arc_dir}`。

## 验证与未测范围

- 离线：`tests/unit/test_bug278_feat156_nailclipper_fixes.py`（9/9）与全量 `tools/dev_check.py`。
- Creo 10 实机（2026-12-12，`tools/live_tests/test_bug278_feat156_live.py`，证据 `build/bug278_feat156_live_3e7d2a.json`）：
  - 场景 B（`b_spline(through_points)` 向心插值，job `119ffe4536584a64b737f63107ba1b60`）：`bspline_fit.max_residual_mm=1.424e-14 mm`，`bspline_fairness.bbox_overshoot_mm=0.0781 mm`（`overshoot_warning=false`），重载 true。
  - 场景 C（`extrude(mode="cut", cut_side="outside")`，job `ca08549b4ff647ecbe72a7531ccc754a`）：40×40×10 块保留内部 20×20，实测剩余体积 `4000.000 mm³`（切除 `12000.000 mm³`），`material_side_readback={pro_e_std_matrlside: 1, applied_cut_side: "outside", matches_request: true}`，重载 true。
  - 场景 D2（`edge_filter(curve_type="any", expected_count="all", exclude_tangent_edges=true)`，job `01466e81c0b749bfa2f447a62aaba28f`）：全边 15 条 → 排除圆角 G1 相切边后 13 条，精准过滤 2 条相切缝边。
- 未测范围：Creo 9 / 12.4、WorkBuddy 黑盒验收。
