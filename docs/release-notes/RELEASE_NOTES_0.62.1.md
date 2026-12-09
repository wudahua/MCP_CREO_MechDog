# MCP_CREO_MechDog 0.62.1

2026-12-09 PATCH，公开工具 121，内置种子 12 枚。上一版本：0.62.0。

## 修复内容

- **统一 `creo_session_status` 与 `creo_callback_status` 的源码变更判定源**：当磁盘源码相对已启动进程发生变化时，`creo_session_status.callback_advisory`（含 `startup.callback_advisory`）与 `creo_callback_status` 统一收敛为 `readiness="unknown"`、`reason="service_source_changed"`、`next_action="restart_mcp_service"`，并保留 `service_source_changed` 专属重启提示，消除 `not_loaded` 与 `unknown` 两条互斥指引。[BUG-260](../work-items/BUG-260.md)
- **`creo_round` 失败分类与 `geometry_selector` 部分圆弧/空匹配诊断增强**：`native/generic_round.cpp` 在 `round_failure` 新增 `failure_class`（`tangent_intersection` / `radius_too_large` / `kernel_rejected`）、`adjacent_surface_ids` 与替代建议；`native/geometry_selectors.cpp` 在 `full_circle=true` 遇部分圆弧拒绝时通过 `ProEdgeXyzdataEval(0.0/1.0)` 返回 `partial_arc_endpoints_mm` 精确端点坐标，在 `point_mm` 0 命中时扫描并返回 `nearest_distance_mm` 与最近 3 条候选边。[BUG-261](../work-items/BUG-261.md)
- **草图坐标偏差提示 `geometry_tolerance_mm`、主轴平面三元组声明与多体并集文档对齐**：`native/sketch_coordinates.cpp` 坐标偏差拒绝报错追加 `geometry_tolerance_mm` 重试提示；`creo_capabilities` 在 `families.sketch_dimensioning.principal_planes` 集中公布 `XY` / `XZ`（`normal=[0,-1,0]`） / `YZ` 轴系三元组；`creo_boolean_bodies` 文档明确不支持 `union_keep_bodies` 模式。[BUG-262](../work-items/BUG-262.md)

## 升级与适用范围

本版包含原生 C++ 改动（`native/generic_round.cpp`、`native/geometry_selectors.cpp`、`native/sketch_coordinates.cpp`），从 0.62.0 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数维持 121。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过全量单元测试（5,215 项）、离线门禁、Creo 10 实机诊断验收与 WorkBuddy 黑盒验收；Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.62.1.md)
