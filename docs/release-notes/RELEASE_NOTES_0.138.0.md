# MCP_CREO_MechDog 0.138.0

上一版本：0.137.0（提交 `38fe8815ee223a3af83bf9be73a33911fa70e9a9`）。本版 **0.138.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。**含 C++ 原生变更，升级后须重编 `creo_worker.exe`（无需重编常驻回调 DLL）**。部分交付 `FEAT-271` 阶段 3–4（Task 3.1 / 3.2 / 3.3 / 4.1 / 4.2 / 4.3）。

## FEAT-271 阶段 3：高阶面组圆角转正与补面/偏置 Fail-Closed 留痕

- **Task 3.3 公开转正 `surface_round` `chordal` 与 `conic`（G2 保持 Fail-Closed）**：
  - `surface_round` / `creo_surface_round` 新增公开 `round_type="chordal"`（`chordal_length_mm`）与 `round_type="conic"`（`conic_rho ∈ [0.05, 0.95]`）；Creo 10.0.0.0 实机探针（22/23 PASS）与公开黑盒 E2E（4/4 PASS）实测 Chordal 7.0 mm 三站弦长精确 `7.0 mm`（误差 `0.0 mm`），Conic `rho=0.3` 元素树回读精确 `conic_type=1 / conic_value=0.3`、面数 `2→3`，异常负例干净回滚。
  - G2（`PRO_ROUND_CURV_CONTINUOUS`）经 `creo_inspect_surface_quality` 66/66 站实测接缝最大法曲率差 `0.033761 /mm > 0.005 /mm`（常量圆角对照 `0.2 /mm` 证实测量链有效），严格保持 `SURFACE_ROUND_G2_UNVERIFIED` Fail-Closed。
- **Task 3.1 非平面 N 边 Fill（Creo 10 实机 Fail-Closed 留痕）**：合入离线非平面 N 边拓扑核心 `native/surface_boundary_topology.h`（42/42 PASS）、`boundary_fill_probe.py` 与 Creo 10 实机探针证据（三边/五边/四边非平面原生回滚验证通过 + `creo_inspect_surface_quality` 3/3 连续性预言机通过）；`surface_boundary_fill` 与邻面 `tangent`/`curvature`/`normal` 继续保持 Fail-Closed。
- **Task 3.2 独立 `quilt_offset`（Creo 10 实机 Fail-Closed 留痕）**：合入 `quilt_offset_probe.py`、`quilt_offset_unavailable` 拒绝守卫与 Creo 10 SDK/实机 `PRO_FEAT_OFFSET=941` 探针证据（无 `ProOffset.h`、`ProFeatureElemtreeExtract=-18`、`PRO_E_SRF_OFFS_REFQUILT` 通信中断 `-11`）；严禁走柔性建模或偏置壁充数，公开 `quilt_offset` 保持 Fail-Closed。

## FEAT-271 阶段 4：持久拓扑引用、语义选边与工业曲面配方对齐

- **Task 4.1 跨作业持久 Quilt 别名（`as_quilt`）**：合入 `quilt_aliases.py` 与模型控制记录/对账集成，曲面产出操作支持 `as_quilt="<alias>"`，下游操作与只读查询支持 `{"kind": "quilt_alias", "alias": "..."}`；`surface_trim`/`quilt_merge`/`mirror`/`delete_quilt` 确定性更新或作废别名（复引报 `QUILT_ALIAS_INVALIDATED`），并在 Creo 10 实机 6/6 跨作业链路中修复原位裁剪/合并保留原创建特征 ID 的内核归属特性。
- **Task 4.2 四类专用语义边链选择器**：合入 `semantic_edge_selectors.py` 与 `generic_bridge.submit()` 运行期执行前解析接线，支持 `open_loop_nearest`、`shared_interface_edges`、`facing_direction_edges`、`bbox_slice_edges`，计划输入零硬编码整数 `edge_id`/`quilt_id`，解析候选与消歧依据完整写入 `semantic_edge_selector_resolutions` 审计回执；Creo 10 实机 6/6 PASS 并如实记录纯面组模型 `inspection["edges"]` 为空的内核边界（开放面组边链须通过 `creo_measure_surface_group` 的 `open_edge_records` 获取）。
- **Task 4.3 配方、建模 Skill 与 PS5 骨架对齐**：更新 `.agents/skills/creo-modeling/`、`src/creo_mechdog/recipes/` 与 `examples/ps5_dualsense/`（新增机器可读 `benchmark_plan_skeleton.json` 与定量断言清单），与 `v0.138.0` 真实公开边界及 Fail-Closed 回退策略严格对齐。

## 升级注意与未开放/未测范围

- **原生执行器重编**：本版修改了 `native/surface_round.cpp` 并新增 `native/surface_round_math.h`、`native/surface_boundary_topology.h`，升级后**须重编 `creo_worker.exe`**；未修改常驻回调 DLL 协议，**无需重编常驻回调 DLL**。
- **未开放范围**：`FEAT-271` 仍为部分交付，保留在开放台账不归档；阶段 5（PS5 DualSense V1–V3）尚未实机执行；非平面 N 边 Fill、独立 `quilt_offset`、`surface_round` G2、Loft `normal`/`curvature` G2、原生 VSS、测地沿面偏移、`project_curve_chain` 与 `wireframe_chain_loft` 继续保持 Fail-Closed。
- **未测范围**：本次实机验收仅在 Windows x64 + Creo Parametric 10.0.0.0 执行，未在 Creo 9 与 Creo 12.4.0.0 上重跑实机；详细验证口径与边界见[发布记录](../validation/RELEASE-0.138.0.md)。
