# MCP_CREO_MechDog 0.62.0

2026-12-09 MINOR，公开工具 121（+1），内置种子 12 枚。上一版本：0.61.7。

## 新增与修复内容

- **新增只读点在实体内与射线材料区间探测工具 `creo_probe_points`**：新增 `native/point_probe.cpp`，基于 Creo SDK `ProSolidRayIntersectionCompute` 对活跃实体表面求交（排除基准面与开放面组），单次支持 1–64 个 3D 点三倾斜射线多数投票输出 `inside_solid` / `on_boundary`；传入可选 `direction=[dx, dy, dz]` 时沿该方向返回精确的有符号 `material_intervals_mm`，一次只读调用即可定位规划切割方向上的实体材料区间。[FEAT-129](../work-items/FEAT-129.md)
- **`extrude cut` 必填元素树补全、再生失败透传与对称建议修复**：`native/generic_solid.cpp` 为非薄壁 Solid Cut 显式补齐 `ProExtrude.h` 必填的 `PRO_E_FEAT_FORM_IS_THIN = PRO_EXT_FEAT_FORM_NO_THIN` 与 `PRO_E_STD_MATRLSIDE = PRO_EXT_MATERIAL_SIDE_TWO`；零去料时回读 `ProFeatureStatusGet`，若特征处于非活跃状态（如 `PRO_FEAT_UNREGEN=6`）则写入 `feature_regeneration_failed=true` 与 `created_feature_status` 并明确指出内核再生失败而非空切；`cut_geometry_context.py` 修正 `direction="symmetric"` 自相矛盾提示与不存在的 `depth_type="symmetric"` 笔误。[BUG-257](../work-items/BUG-257.md)
- **`feature_state` 支持同一次 plan 内删除/抑制/恢复本次新建的特征**：`feature_state.py` `validate_plan()` 按序追踪同 plan 更早 op 创建的标签及其状态，允许“创建探针特征 + 同批清理”单次提交，同时保留重复删除与未抑制恢复拦截。[BUG-258](../work-items/BUG-258.md)
- **`poll` 视图去重、section 引导、更新文案与工具能力描述对齐**：`poll_job()` 在未传 `sections` 且 `inspection == inspection_summary` 时去除重复块；`compact_sections` 在误传 `operations_result` 时引导改用 `sections=["operations"]`；`update_check` 本地版本高于线上公开版本时同时列出双版本号；同步对齐 `creo_execute_plan`（同计划坐标拉伸镜像自动展开）、`creo_round`（整圆半圆弧去重与分批建议）、`creo_new_loft_part`（不支持端点相切约束）与 `creo_inspect_model`（`bounding_box_mm` 内逼近与 `native_outline_mm` 差异）文档说明。[BUG-259](../work-items/BUG-259.md)

## 升级与适用范围

本版包含原生 C++ 改动（新增 `native/point_probe.cpp` 与更新 `native/generic_solid.cpp`、`native/generic_dispatch.cpp`、`native/generic_api.h`），从 0.61.7 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数由 120 增至 121。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过全量单元测试（5,210 项）、离线门禁、Creo 10 实机几何验收与 WorkBuddy 纯黑盒全套复验；Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.62.0.md)
