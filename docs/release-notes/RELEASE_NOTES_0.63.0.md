# MCP_CREO_MechDog 0.63.0

2026-12-10 MINOR，公开工具 121，内置种子 12 枚。上一版本：0.62.2。

## 新增能力与改进内容

### 一、跨软件建模规格书能力缺口补齐（Wave 1–3）

- **草图高级图元（型值点样条 / 正多边形 / 旋转椭圆）**：`BSpline` 新增 `through_points`（弦长参数化全局三次 B 样条插值），新增 `Polygon`（3–64 边内切/外接正多边形），`Ellipse` 支持任意 `rotation_deg`（非轴对齐展开为 4 段非有理三次 B 样条）。[FEAT-138](../work-items/FEAT-138.md)
- **拉伸双向到指定面（`to_surface`）**：`ExtrudeOp` 主反两向支持 `depth_type="to_surface"`（`to_surface_ref` / `depth2_surface_ref`），底层调用 Creo `PRO_EXT_DEPTH_TO_REF` / `PRO_EXT_DEPTH_FROM_REF` 并支持特征树回读。[FEAT-124](../work-items/FEAT-124.md)
- **螺旋扫描与螺纹能力**：新增 `helical_sweep`（自动生成 3D 螺旋轨迹并接入原生 `sweep`，同步修复 `spatial_curve.cpp` 特征标签登记与 2048 点上限）；独立修饰螺纹 `cosmetic_thread` 在 `UNAVAILABLE_OPERATIONS` 诚实门控。[FEAT-123](../work-items/FEAT-123.md)
- **二维线性网格与曲线路径阵列**：`linear_pattern` 支持 `direction2`/`spacing2`/`count2`/`flip2` 双向网格；新增 `curve_array_extrude`（2D 开放/闭合路径按弧长切向对齐阵列 + `skip_instances` 跳站，逐站拉伸兼容空白零件与底座）；原生 `curve_pattern` 诚实门控。[FEAT-032](../work-items/FEAT-032.md)
- **放样防扭曲与特征级选边**：`LoftOp` 与 `creo_loft` 新增 `reverse_sections` 与 `start_vertex_indices`；`edge_filter` 新增 `feature` 按特征精确过滤边（`ProFeatureGeomitemVisit`）。[FEAT-135](../work-items/FEAT-135.md) · [FEAT-136](../work-items/FEAT-136.md)
- **3D 组合曲线、180° 钣金卷边与实体/装配高级能力**：新增 `composite_curve`（3D 线 + 三点弧 + 样条）、`SheetmetalFlangeOp.angle` 放宽至 `<= 180°`、`body_pattern`（圆周/线性实体阵列，支持省略 `body_id`）、`assembly_pattern`（线性/圆周装配阵列）、`replace_component`（支持省略 `label` 自动派生 `_rep`）、`check_interference`（`ProFit` + 世界 AABB 回退）、`set_material`（`ProMaterialCreate` 原生密度赋值）以及 `angle`/`tangent`/`perpendicular` 装配约束。[BUG-164](../work-items/BUG-164.md)

### 二、2026-12-10 反馈批次（圆角 / 选择器 / 精度 / 诊断）

- **全圆圆角 `full_round` 与退化全圆诊断**：`RoundOp`/`creo_round` 新增 `surface_type="full_round"`（边对或三面组全圆圆角）；相邻边间距接近 `2×size` 时识别为 `degenerate_full_round` 并给出全圆重提指引。[BUG-267](../work-items/BUG-267.md) · [BUG-268](../work-items/BUG-268.md)
- **包络弦高容差、打断整圆策略与输入精度容差**：`outline_vs_tessellation` 容差按弦高与包络自适应缩放；`circular_edge` 新增 `circle_policy="largest_arc"`；草图自动派生输入小数位精度容差 `input_precision_tolerance_mm`。[BUG-269](../work-items/BUG-269.md) · [FEAT-132](../work-items/FEAT-132.md) · [FEAT-133](../work-items/FEAT-133.md)
- **新件一键放弃、`summary` 轮询与引用文档补齐**：`creo_reconcile_model` 新增 `discard_new`；`creo_get_job` 新增 `detail="summary"` 且 `compact/poll` 支持 `component_bounds`/`component_cylindrical_axes`；`REFERENCE_SYNTAX` 补齐最新引用配方。[FEAT-134](../work-items/FEAT-134.md) · [DEV-122](../work-items/DEV-122.md) · [DEV-123](../work-items/DEV-123.md)

## 升级与适用范围

本版包含原生 C++ 改动（`native/generic_solid.cpp`、`native/generic_hole.cpp`、`native/generic_refs.cpp`、`native/spatial_curve.cpp`、`native/linear_pattern.cpp`、`native/geometry_selectors.cpp`、`native/assembly_constraints.cpp`、`native/generic_dispatch.cpp`、`native/generic_round.cpp`、`native/generic_inspection.cpp`），从 0.62.2 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数维持 121。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过离线门禁、Creo 10 实机验收与 WorkBuddy Wave 1–3 全套黑盒验收；Creo 9 / Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.63.0.md)
