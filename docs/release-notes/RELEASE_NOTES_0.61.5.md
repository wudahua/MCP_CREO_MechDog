# MCP_CREO_MechDog 0.61.5

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.4。

## 新增能力与修复

- **拉伸薄壁显式偏移侧 `thin_side`**：`ExtrudeOp`、`creo_extrude` 与 `native/generic_solid.cpp` 新增 `thin_side: "both" | "side_one" | "side_two"`（默认 `"both"`），接入 Creo SDK `PRO_EXT_MATERIAL_BOTH_SIDES` / `PRO_EXT_MATERIAL_SIDE_ONE` / `PRO_EXT_MATERIAL_SIDE_TWO` 并在回执回传 `thin_side`；未传 `thin` 时传非默认 `thin_side` 在提交前拒绝。[FEAT-127](../work-items/FEAT-127.md)
- **薄壁拉伸多条开放链预检与原生单链诊断**：同计划多条开放链 `extrude(thin=...)` 提交前直接报 `THIN_MULTIPLE_OPEN_CONTOURS`；跨作业原生失败不再误报“非闭合轮廓”，而是明确提示单链要求与拆分建议。[BUG-250](../work-items/BUG-250.md)
- **`[near_tolerance]` 与 `endpoint_policy="weld"` 一致性修复**：`validate_operations()` 对 `endpoint_policy="weld"` 同步预演可焊缝隙（未填 `closure_tolerance_mm` 时自动按 `2*max_endpoint_move_mm` 匹配），`prepare_operations()` 在 `policy="weld"` 下补齐直线-圆弧微缝的受限吸附（不改圆弧圆心/半径/角度），同时保留不同圆心双弧须显式 `snap_endpoints=true` 的既有契约。[BUG-251](../work-items/BUG-251.md)
- **`F08_SCOPE_RESOLVE_FAILED` 回传可用实体 ID**：`native/generic_refs.cpp` 遍历零件实体时顺手收集活动实体 ID，在非法 `scope.body_ids` 报错中直接输出 `available_body_ids=[...]`。[BUG-252](../work-items/BUG-252.md)
- **常驻回调显式 opt-in 自动启动配置**：`config.json` 新增默认关闭的 `"allow_resident_callback_autostart": false`；仅在显式配置为 `true` 时在 `protk.dat` 写入 `delay_start false` 并落盘元数据，`callback_guidance()` 同步补充 opt-in 说明，默认安全边界不变。[FEAT-128](../work-items/FEAT-128.md)

## 升级与适用范围

本版包含原生 C++ 改动（`native/generic_solid.cpp`、`native/generic_sketch.cpp`、`native/generic_refs.cpp`），从 0.61.4 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数为 120。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过全量单元测试、离线门禁、Creo 10 实机几何验收与 WorkBuddy 五步纯黑盒验收；Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.61.5.md)
