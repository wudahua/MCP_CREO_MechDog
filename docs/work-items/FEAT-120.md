# FEAT-120：装配级几何审计（逐组件包围盒、圆柱轴与极值反查）

**分类：已有修复但待验收**（目标版本：0.59.0）

## 问题与范围

- **来源**：2026-12-04 监视器支架 TXT 建模缺口 5.5。46 实例装配的包络 Z 最小恰为 `-42.0`（`18-60`）、X 下界与期望差 0.938 mm，无法定位到具体实例：现有装配包围盒只有 tessellation 全局并集（`bounding_box_source="solid_face_tessellation"`），`creo_list_components` 只有位姿、没有局部包围盒，`near` 空间过滤仅零件级 edges/surfaces。
- **范围**：
  1. 逐组件世界坐标包围盒与包络来源标注。
  2. 孔轴/圆柱测量在装配级的可用形式。
  3. 极值点 → component/feature/surface 反查，用于定位异常实例。
  4. 装配包络与各实例位姿的自洽校验（位姿、快照副本与包络一致性）。

## 已交付（范围 1、2、3、4；Creo 10 实机 + 单测通过）

1. **逐组件世界包围盒**（`native/solid_bounds.h`）：装配扫描不再把每个实例直接并入全局盒，而是先按实例测量（`Bounds local`）再 `merge_bounds` 合并；`inspection.component_bounds` 发布 `source="solid_face_tessellation"`、`applicability="assembly_only"`、`component_count`/`measured_component_count`/`truncated` 与逐实例 `feature_id`/`path`/`depth`/`state`/`reason`/`faces`/`facets`/`cylindrical_axis_count`/`bounding_box_mm`（上界 `max_component_boxes=1024`，超出只截断列表并标记）。
2. **孔轴/圆柱测量**（范围 2）：每实例扫描时读取 `PRO_SRF_CYL` 面的 `ProCylinderdata`，按实例矩阵变换到世界毫米，并用该面自身的网格顶点测量沿轴的跨距；`inspection.component_cylindrical_axes` 发布 `axis_count`/`returned_count`/`truncated` 与逐面 `feature_id`/`path`/`depth`/`surface_id`/`radius_mm`/`axis_world`（单位向量）/`origin_mm`/`span_mm`/`start_mm`/`end_mm`（每实例 64 条、全装配 512 条上限）。这些是圆柱面，不必然是孔；`note` 明确 `span_mm` 是该面而非整个孔的跨距。
3. **极值反查**：`Bounds` 记录产生每个轴向极值的网格顶点与所属 `surface_id`；`inspection.bounding_box_extremes` 按轴给出 `min`/`max` 的 `value_mm`、`point_mm`、`feature_id`、`surface_id` 与 `path`，即"极值点 → 实例 → 面"反查。
4. **包络自洽与三口径对照**：`envelope_consistency` 比较已发布包络与组件盒并集（`state`/`max_delta_mm`/`basis="union_of_component_boxes"`）；`native_outline_mm` 发布内核 `ProSolidOutlineCompute` 的再生轮廓（排除基准/曲线，按长度单位换算到 mm），`outline_vs_tessellation` 给出它与 tessellated 包络的 `state`/`max_delta_mm`/`tolerance_mm=0.05`，形成原生轮廓、逐轴极值与 tessellation 三口径。
5. **Python 投影**：`model_queries.inspection_summary` 在摘要中发布 `component_bounds` 与 `component_cylindrical_axes` 的计数/`items_hint`（不带逐实例明细）、`bounding_box_extremes`、`envelope_consistency`、`native_outline_mm` 与 `outline_vs_tessellation`；零件不发布装配审计字段。

回归用例：`tests/unit/test_feat120_component_bounds.py`（3 项）；实机验收：`tools/live_tests/test_feat120_component_bounds.py`（三实例装配）与 `tools/live_tests/test_feat120_assembly_axes.py`（带孔装配）。

### 实机证据

- 2026-12-04，三实例装配（40×30×6 与 10×10×20 两零件、含一次绕 Z 旋转）：逐实例世界盒与解析期望偏差 ≤0.02 mm、包络等于组件并集、六个极值全部反查到实例且数值与实例盒一致、`envelope_consistency=consistent`、compact 摘要带计数与极值。
- 同一构建对缺口文档的 46 实例装配（`TXT_MONITOR_STAND_ASM`，只读刷新，作业 `1683fcacb49c4aacb63e18ebbdd0cf70`）实测：Z 最小 `-42.0` 由 **component `feature_id=76`** 在点 `(-0.126, -1.996, -42.0)` 产生；X 最小 `-202.54` 由 `feature_id=127` 在 `(-202.54, -46.539, 18.0)` 产生；X 最大 `20.5` 与 Y `±75.4989` 由 `feature_id=175` 产生；Z 最大 `100.0` 由 `feature_id=172` 产生。**缺口文档 5.5 的"疑似包围盒变换或快照 tessellation 问题"由此证伪：极值是真实的实例世界几何，包络口径本身没有问题，异常来自实例位姿/几何。** 同次扫描发布 `component_cylindrical_axes.axis_count=205`（`returned_count=205`、`truncated=false`，未触及 512 上限），`native_outline_mm` 可用且 `outline_vs_tessellation=consistent`（`max_delta_mm=0.042894`，容差 0.05）。
- 2026-12-04，带孔装配（40×30×6 + Ø10 通孔，两次实例：原点与绕 Z 90° 后平移 [60,0,0]）：`component_cylindrical_axes.axis_count=4`（每个实例两个半圆柱面，`surface_id` 102/103），`radius_mm=5`、`span_mm=[0,6]`、`axis_world=[0,0,1]`；原点实例轴原点 `(10,5,0)`，旋转实例 `(55,10,0)`（局部 `(10,5)` 按行向量矩阵旋转后再平移），证明逐实例变换正确；六个极值均带整数 `surface_id`；`native_outline_mm` 可用且 `outline_vs_tessellation=consistent`（`max_delta_mm=0.0`）；compact 摘要带轴计数与轮廓对照。作业 `cd1e99a3…`（零件 A）、`a37a664c…`（零件 B）、`100a6da7…`（装配）。

## 剩余待规划

- WorkBuddy 黑盒验收与 Creo 9/12.4 复测。
- 圆柱面是"面"而非"孔"：若需要判定通孔/盲孔、配对面配对或孔轴全长，还需额外的轴向端面/相邻面规则；当前输出明确标注这一边界。

## 验收

- 给定装配与期望包络，能输出每个实例的世界包围盒，并指出每个超差极值对应的实例与特征；包络来源可区分原生实体与 tessellation；单测覆盖投影与反查逻辑，实机在 Creo 10 复核。
