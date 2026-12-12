# MCP_CREO_MechDog 0.70.0 版本说明

2026-12-12 MINOR · 公开工具 **130** · 内置种子 **12** 枚 · 上一版本：0.69.0。

本版交付 **2026-12-12 指甲刀跨软件实建全量 P1–P3 问题修复与建模能力增强**，并随仓库正式发布调用端建模手册 skill `creo-modeling`（`.agents/skills/creo-modeling/`）。

## 一、解析草图面、多点基准点引用、二面角筛选与跨任务镜像（[FEAT-158](../work-items/FEAT-158.md)）

- **无引用解析草图平面（P1-1）**：`sketch.plane` 直接支持无引用的解析平面 `{"origin": [...], "normal"?: [...], "u_axis"?: [...], "v_axis"?: [...], "flip"?: ...}`，原生自动复用重合的主基准面或通过单特征多点 `datum_points` + `through_points` 建支撑面并锁死局部坐标系，不再需要 4 步手建基准点/基准面绕行。
- **多点 `datum_points` 单点名引用（P2-1）**：`datum_plane(through_points)` 可直接引用同计划或已有模型中单条多点 `datum_points` 操作内各点的 `name`，将三点建面从 3 个 op 合并为 1 个 op。
- **`edge_filter` 二面角与共面边排除（P2-2）**：新增 `min_dihedral_deg`、`max_dihedral_deg`（`[0, 180]`）与 `exclude_coplanar_edges`，一条过滤即可精准区分锐边、G1 相切边与 180° 共面假边。
- **跨任务已有实体拉伸特征镜像（P2-3）**：拉伸特征创建时自动持久化 `extrude_spec`；后续 `mirror` 指向已有拉伸特征时，原生直接读取任意平面镜像面（主/偏置/斜/三点基准面或平面实体面）真实 3D 法向与原点，精确反射草图并重放拉伸（回执标注 `implementation="solid_extrude_mirror_replay"`、`feature_level_mirror=false`、`mirror_expanded=true`）。
- **逻辑棱边统计（P2-4）**：模型巡检 `merged_counts` 新增 `logical_edges` 与 `seam_or_coplanar_edges_excluded`，扣除 180° 共面假边与同轴圆柱接缝边。

## 二、圆角逐边回执与全圆诊断、单条超预算 op 分页及 P3 体验修复（[BUG-279](../work-items/BUG-279.md)）

- **圆角逐边回执与全圆失败诊断（P1-2）**：所有边圆角路径（`single_feature` 正常成功、`sequential`、`skip_failed` 补救）统一输出 `per_edge: [{index, edge_id, status, feature_id?, reason?, error?}]` 并在 `compact` 透出（失败原因分类：`degenerate_full_round` / `tangent_intersection` / `radius_too_large` / `kernel_rejected`）；`surface_type="full_round"` 失败时补充双边实测间距 `edge_distance_min_mm`/`edge_distance_max_mm`、共享面 ID `shared_surface_ids` 及三面形式指引。
- **`creo_get_job` 单条超预算 op 字段子树分页（P1-3）**：修复单条记录接近/超过 32 KiB 预算时抛 `Single operations_result record exceeds the response budget` 的问题，改为返回保留标量的超限摘要并附 `drill_down`；新增 `section="operations_result[i]"` / `operations_input[i]` / `operations_result_entries` / `operations_input_entries` 按 `{path, value}` 字段子树分页，彻底消除读盘旁路。
- **P3 易踩坑修复**：`creo_execute_plan` 误传 `mode` 不再误导提示 `did you mean 'model_id'?`；`creo_capabilities` 明确区分 `datum_plane+offset` 与 `plane+normal+offset`；`detail="compact"` 发生截断时输出 `truncated_fields` 与 `truncation_warning`；`creo_set_model_archived` 放行 `status="failed"` 模型归档清理列表噪音。

## 三、调用端建模手册 Skill（`creo-modeling`）

- 新增 `.agents/skills/creo-modeling/`（主流程、红线及 `round`/`planes`/`sketch`/`cut`/`job_results`/`lessons` 按需参考文件），已同步更新至 0.70.0 新能力。

## 四、验收摘要与未测范围

- **Creo 10.0.0.0（release 42）实机验收**（`tools/live_tests/test_feat158_bug279_live.py`）：
  - 无引用解析斜平面草图 + 双向贯穿切除（`V=7200.000 mm³`）、单 op 3 点 `datum_points` → `through_points` 建面拉伸（`V=1000.000 mm³`）、`full_round` 失败双边距离与共享面诊断、`sequential + skip_failed` 逐边 `per_edge` 回执（含 `radius_too_large` 分类）、`edge_filter(min_dihedral_deg=45, exclude_coplanar_edges=True)`（13/17 锐边）与 `logical_edges`、跨任务已有切除特征 3D 镜像重放（`V 7892.000 → 7784.000 mm³`，精确 `−108.000 mm³`），写操作全部 `saved_file_reloaded_and_verified=true`。
- **离线门禁**：全量单元测试（5,399 项通过，14 项跳过，0 失败）、风格基线（0 lint / 0 unformatted）、原生布局门禁（全 `.cpp` ≤ 2000 行）、离线 MCP（130 工具）/更新/对账验收、台账与文档链接门禁全通过。
- **未测范围**：Creo 9 / 11 / 12.4 实机与 WorkBuddy 黑盒复测。详情见 [发布记录 v0.70.0](../validation/RELEASE-0.70.0.md)。

## 五、升级提示

本版更新了 `native/generic_sketch.cpp`、`native/generic_round.cpp`、`native/generic_pattern.cpp`、`native/generic_solid.cpp`、`native/geometry_selectors.cpp`、`native/mirror_draft_sweep.cpp`、`native/surfaces.cpp` 并新增 3 个头文件（`round_per_edge.h`、`sketch_analytic_plane.h`、`edge_dihedral.h`），升级后需运行 `python bridge.py build` 重新编译 `creo_worker.exe` 并重启 MCP 服务；常驻回调与 loader DLL 无变更，无需重新注册。
