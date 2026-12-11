# FEAT-152：孔特征支持同计划前序特征面（feature_face）与点位定位（point_on_face）

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.67.0

来源与关联：2026-12-11 娃娃机 16 零件 + 49 实例装配反馈（§一 `hole` 无点位/前序面定位）；关联 [BUG-275](BUG-275.md)。

## 改动内容

- `native/generic_refs.cpp`：`resolve()` 新增 `{kind: "feature_face", feature: "<label_or_id>", face?: "top"|"bottom"|"front"|"back"|"left"|"right", normal?: [nx,ny,nz]}` 与 `{kind: "point_on_face", point_mm: [x,y,z], normal?: [nx,ny,nz], tolerance_mm?: 0.1}`，支持直接解析同计划前序特征的平面面或按空间点位落点解析平面。
- `native/generic_hole.cpp`、`src/creo_mechdog/schemas/solid.py`、`src/creo_mechdog/server_parts/tools_sketch_solid.py`、`src/creo_mechdog/schema.py`：当 `hole.placement` 为 `point_on_face` 且省略 `reference1`/`reference2` 时，原生自动选取两张与平面法向最正交的系统基准面并由 `point_mm` 计算 `offset1`/`offset2`，实现“挤出 + 打孔”同计划一次提交。

## 验证与未测范围

- 离线：`tests/unit/test_feat152_153_hole_selector.py` 通过。
- Creo 10.0.0.0 实机（2026-12-11，release 42）：单次 `creo_execute_plan`（job `9edcf1f0…`）同单完成 `sketch + extrude(60×40×12) + hole(feature_face="top", Ø8×6) + hole(point_on_face=[15,0,12], Ø6 通孔)`，`inline_completed=true`、实测体积 `28,159.1151 mm³` 与解析真值 `28,159.1151 mm³` 逐位一致且 `saved_file_reloaded_and_verified=true`。
- 未测范围：Creo 9 / Creo 12.4 实机、标准螺纹孔/沉孔同计划实机与 WorkBuddy 黑盒验收。
