# FEAT-138：2D 草图过点插值 B 样条、旋转椭圆与正多边形原语

分类：**已有修复但待验收**（0.63.0，Wave 1.1）。P1。

类型：功能

优先级：P1

状态：已有修复但待验收

目标版本：0.63.0

来源与关联：23 份跨软件三维建模自然语言说明文档能力缺口评估（Wave 1.1 / A1）；关联 FEAT-066（精确 NURBS `b_spline`）、FEAT-106（`rounded_rectangle`/`slot` 原语展开）。

## 问题或目标

23 份建模规格书中大量存在三类 2D 草图输入需求：
1. **过点插值样条**（如 `风力仿生兽机构` P12 叶片 81 穿点样条、`指甲刀` 压杆过点样条、`四足行走机构` 8 段样条、`直列四缸发动机` 活塞穹顶）：原 `BSpline` 仅接受 `control_points`，直接传入穿点会收缩变形；而原 `spline`（`PRO_2D_SPLINE`）不支持 `dimensioning="coordinates"` 与 `b_spline_cut_approximation_segments`。
2. **正多边形**（如 `M113装甲车履带`、`监视器支架`、`手动伸缩梯`、`液压缸` 中的六角螺母/螺栓头/凸台）：需手工计算顶点坐标。
3. **旋转椭圆**：Creo 原生 `Pro2dEllipsedef` 仅支持与草图坐标轴对齐的椭圆，无法直接绘制带倾斜角的椭圆。

预期行为：
- `BSpline` 支持 `through_points`（与 `control_points` 二选一），在 Python 校验层用弦长参数化全局三次 B 样条插值算法（Piegl & Tiller Algorithm A9.1）精确反算 `control_points` 与 clamped `knots`（插值最大残差 < 1e-9 mm），自动兼容 `dimensioning="coordinates"`、`b_spline_cut_approximation_segments` 与曲面放样。
- 新增 `Polygon`（`type="polygon"`）原语，支持 `center`、`radius`、`sides`（3–64）、`inscribed`（默认 `True` 外接圆半径；`False` 内切圆半径/对边距之半）与 `rotation_deg`，确定性展开为 `sides` 条闭合 `line`。
- `Ellipse` 新增可选 `rotation_deg`（默认 `0.0` 保持原生 `PRO_2D_ELLIPSE` 不变；非轴对齐角度时确定性展开为 4 段非有理三次 B 样条四分之一椭圆弧，规避 Creo `Pro2dBSplinedef` 有理权重的齐次坐标缩放歧义）。

## 实现与证据

- **离线验证**：新增 [test_feat138_sketch_primitives.py](file:///d:/my/MCP_CREO_MechDog/tests/unit/test_feat138_sketch_primitives.py)（12/12 通过，含 81 穿点叶片曲线插值残差 < 1e-9 mm、外接/内切六边形、30° 旋转椭圆展开与镜像）；全量 `tools/dev_check.py` 通过（5,267 tests OK、0 lint/format 回归、离线验收 3/3 通过）。
- **Creo 10 实机验收**（2026-12-10，`tools/live_tests/test_feat138_sketch_live.py`，报告 `build/feat138_live/report_20261210T160252.json`）：
  1. `through_points` 11 点正弦拱板拉伸（job `fbf64060…`）：实测体积 `3055.848 mm³` vs 解析 `3055.775 mm³`（误差 `0.0024%`），`saved_file_reloaded_and_verified=true`。
  2. `polygon` M10 内切圆六角柱拉伸（job `4504f55c…`）：实测体积 `2217.025034 mm³` vs 解析 `2217.025034 mm³`（误差 `0.0%`），`saved_file_reloaded_and_verified=true`。
  3. `ellipse(rotation_deg=30)` 旋转椭圆柱拉伸（job `d816f7c3…`）：实测体积 `6282.761 mm³` vs 解析 `6283.185 mm³`（误差 `0.0068%`），旋转包围盒半宽 `(18.0266, 13.2286)` mm vs 解析 `(18.0278, 13.2288)` mm，`saved_file_reloaded_and_verified=true`。
- **未测范围**：Creo 9/12.4、WorkBuddy 黑盒验收；未提交、未发版。
