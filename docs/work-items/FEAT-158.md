# FEAT-158：无引用解析草图平面、多点基准点单点引用、棱边二面角筛选、跨任务实体拉伸镜像重放与逻辑棱边统计

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.70.0

来源：`2026-12-12+Creo10.0.0.0+MCP_CREO_MechDog-0.69.0+核心问题汇总.md`（P1-1 / P2-1 / P2-2 / P2-3 / P2-4）。

## 改动内容

1. **P1-1 无引用解析草图平面**：
   - `src/creo_mechdog/references.py` / `schemas/sketch.py`：`validate_sketch_plane_frame()` 放行无 `reference` 的解析平面 `{origin, normal?, u_axis?, v_axis?, flip?}`，校验正交与右手系。
   - `native/generic_sketch.cpp`：`sketch_frame()` 自动构建支撑基准面（与主平面重合时直接复用 0 辅助特征，否则以单特征多点 `datum_points` + `through_points_plane` 建面）并按请求法向与双轴定系。
2. **P2-1 多点 `datum_points` 单点名被 `through_points` 引用**：
   - `src/creo_mechdog/schema.py`：`validate_operations()` 追踪多点 `datum_points` 内各点 `name` 并校验唯一性与顺序。
   - `native/surfaces.cpp` / `native/generic_pattern.cpp`：`generic_points()` 在 alias 记录逐点 `point_id` 与名称，`resolve_through_point()` 支持直接按单点 `name` 解析 `PRO_POINT`。
3. **P2-2 `edge_filter` 二面角范围与共面边排除**：
   - `src/creo_mechdog/geometry_selectors.py` / `native/geometry_selectors.cpp`：新增 `min_dihedral_deg`、`max_dihedral_deg` 与 `exclude_coplanar_edges`。
4. **P2-3 跨任务已有实体拉伸特征 3D 镜像重放**：
   - 经 Creo 10 实测确认 `ProFlexMirror`（`PRO_FEAT_GROUP_HEAD` + `PRO_E_MGF_REFS`）返回 `-1`，与 `ProMirror.h` 禁止原始 `PRO_FEATURE` 一致。
   - `native/generic_solid.cpp`：在 `extrude` alias 持久化 `extrude_spec`。
   - `native/mirror_draft_sweep.cpp`：`generic_mirror()` 读取任意平面镜像面（主/偏置/斜/三点基准面或平面实体面）真实 3D 法向与原点，精确反射已有拉伸特征的草图坐标系与 2D 实体并在解析草图面上重放拉伸（回执诚实标注 `implementation="solid_extrude_mirror_replay"`、`feature_level_mirror=false`、`mirror_expanded=true`）。
5. **P2-4 逻辑棱边统计**：
   - `src/creo_mechdog/model_queries.py`：`_merged_topology_counts()` 新增 `logical_edges` 与 `seam_or_coplanar_edges_excluded`，排除 180° 共面假边与同轴圆柱接缝边。

## 验证与未测范围

- 离线：`tests/unit/test_feat158_bug279_p1_p3_fixes.py`（9/9）、`tools/dev_check.py`、`tools/check_doc_links.py`、`tools/check_backlog_counts.py`。
- Creo 10 实机（2026-12-12，`tools/live_tests/test_feat158_bug279_live.py`，证据 `build/feat158_bug279_live_evidence.json`）：
  - 场景 1（无引用解析斜平面草图 + 双向贯穿切除，job `2cc3c3ec3cb349bd965a95b151c9855e`）：`V=7200.000 mm³`，重载 true。
  - 场景 2（单 op 3 点 `datum_points` → `through_points` 建面拉伸，job `b4bf90d47ed2443284ae95258a82b7c2`）：`V=1000.000 mm³`，重载 true。
  - 场景 3c（`edge_filter(min_dihedral_deg=45, exclude_coplanar_edges=True)` + `merged_counts.logical_edges`）：从 17 条原始边精准筛出 13 条锐边，`logical_edges` 正常输出。
  - 场景 4（跨任务已有切除特征 `pit_pos` 镜像，impl=`solid_extrude_mirror_replay`）：`V 7892.000 → 7784.000 mm³`（精确 `−108.000 mm³`），重载 true。
- 未测范围：Creo 9 / 12.4、WorkBuddy 黑盒验收、完整指甲刀 5 件重跑。
