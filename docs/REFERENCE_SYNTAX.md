# 模型引用格式（BUG-006）

模型引用首先区分**几何对象**和**特征标签**，再区分单条引用与参数外层容器。`creo_capabilities.references` 保留原有示例键，新增 `syntax` 与 `by_tool`，应按具体工具和参数选用示例。工具列表中的 schema 和描述也给出轴、边、倒圆集合和草图支撑面的格式。

示例中的 ID 只说明 JSON 类型，实际值必须从当前模型巡检取得；几何 ID 和特征 ID 不能互换。标签必须是该模型已有的 MCP 别名。原生几何是否符合要求仍需实际解析、再生和保存重载验证。

## 分域参考目录

本参考已按建模域拆分至 `docs/reference/`，按需查阅对应主题：

| 专题文档 | 涵盖内容 |
| :--- | :--- |
| [选择器、基准面与坐标系参考](reference/selectors_and_planes.md) | 显式平面几何 ID、平面 axis/normal 筛选器、基准面角度的正负与位置、任意平面 coordinates 标注、坐标容差与旋转范围、组件身份查询、零匹配边选择器的诊断范围 |
| [草图、阵列与实体特征参考](reference/sketch_and_solid.md) | 轴阵列、方向、加料体积保护与实体包围盒、扫描、回转轴、选择性切除作用域、回转轴回显、精确 NURBS 草图实体、关联式特征镜像（`mirror(associative=true)`） |
| [圆角与倒角参考](reference/round_and_chamfer.md) | 距离+角度倒角、两距离不等距倒角、圆角/倒角多边集合链与装配实例副本口径、圆角/倒角尺寸字段对照与部署核对、变半径圆角与过渡控制（`round.variable_radii`） |
| [曲面、曲线与面组参考](reference/surface_and_quilt.md) | 曲面链引用（含 `boundary_conditions.stretch` 与免回调追加放样指引）、双边接缝的采样 G1、双边接缝的采样 G2、quilt closure 的三种含义、已验证的分步曲面路径：开放壳体封口并实体化 |
| [钣金参考](reference/sheetmetal.md) | 钣金展开固定面 |
| [装配位姿与约束参考](reference/assembly.md) | 装配位姿矩阵与约束组 |
| [工具外层形状、预检与导出参考](reference/tools_and_preflight.md) | 启动未就绪与持续不可达、各工具的外层形状、Python 静态预检与结构化自愈回执、产品规则只读规划、JPEG 导出视图、几何导入（`import_geometry`）、工程图剖视/局部放大/自动 BOM（`drawing_view`/`drawing_projection`/`drawing_table(bom_model)`）、受控长任务取消与通道恢复（`creo_cancel_job(auto_recover)`） |
