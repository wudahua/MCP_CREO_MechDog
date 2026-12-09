# MCP_CREO_MechDog 0.62.2

2026-12-09 PATCH，公开工具 121，内置种子 12 枚。上一版本：0.62.1。

## 修复与改进内容

- **`edge_filter` 支持命中数模式与逐边摘要**：新增 `expected_count_mode="exact"`（默认，保持现行为）/`"at_least"`/`"closest"`，`closest` 必须携带 `near_point_mm` 并按边最近点距离升序取前 N 条；命中数与预期不符的拒绝消息改为逐边摘要（`id` / `curve_type` / `length_mm` / 端点坐标），可直接抄成显式 `geometry_selector`；原生展开失败路径补 try/catch，`edge_filter_matches` 诊断不再丢失。[BUG-263](../work-items/BUG-263.md)
- **`round`/`chamfer` sequential 失败逐 reference 探测**：原生失败后逐条测试 reference，错误消息指明失败 `reference_index`、确认唯一失败边，并在 `round_failure` 诊断中返回 `reference_probe` 与剔除候选，给出 `skip_failed` 重试指引。[BUG-264](../work-items/BUG-264.md)
- **`round`/`chamfer` 新增 `on_reference_failure="skip_failed"` 逐边降级**：默认 `fail_all` 不变；`skip_failed` 下逐条尝试并保留成功边，回执 `degraded=true`、`skipped_reference_count` 与 `failed_references`，全部失败仍整单失败。[FEAT-130](../work-items/FEAT-130.md)
- **`reference_mode` 接受 `batch` 别名**：`round` 的 `reference_mode="batch"` 归一化为 `single_feature`（原生本就按单特征建），原先的非法值拒绝路径不再触发；`edge_filter` 相关文档同步补充。[BUG-265](../work-items/BUG-265.md)
- **`inspection_summary` 新增圆角/倒角清单**：`round_chamfer_inventory` 从原生特征尺寸派生特征级半径/距离/角度，按毫米换算并聚合 active 计数，便于对照设计要求的圆角组是否齐全；装配体返回 `not_applicable`，超 400 项截断。[FEAT-131](../work-items/FEAT-131.md)
- **`creo_inspect_model(section="edges")` 补充边长与圆弧半径**：直线边 `length_mm` 取端点距、圆弧边按半径×扫角计算，并输出 `curve_radius_mm`；单位未知时不输出，口径与边选择器一致。[BUG-266](../work-items/BUG-266.md)
- **references 能力页分页预算放宽**：`creo_capabilities(detail="full", section="references")` 的单页预算提升为 4×32 KiB，11 类引用语法可一次取全，`_metadata` 按 section 广告实际 `page_bytes`。[DEV-121](../work-items/DEV-121.md)

## 升级与适用范围

本版包含原生 C++ 改动（`native/generic_round.cpp`、`native/geometry_selectors.cpp`、`native/generic_inspection.cpp`），从 0.62.1 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数维持 121。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过全量单元测试（5,223 项）、离线门禁与 Creo 10 实机验证；WorkBuddy 黑盒与 Creo 9 / Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.62.2.md)
