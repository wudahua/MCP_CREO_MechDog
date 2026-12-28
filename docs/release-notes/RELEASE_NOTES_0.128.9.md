# MCP_CREO_MechDog 0.128.9 版本说明

2026-12-28 PATCH，上一版本：0.128.8。含 C++ 原生变更，请重编 `creo_worker.exe` 并重连 MCP。公开工具 130，默认 compact 21，服务声明 L2。

## BUG-399 & BUG-400

1. **空间曲线内存直建、C2 周期闭合与零 ATB 外链（`BUG-399`）**：将 `curve_from_points` 与 `curve_from_surface_uv` 从临时 `.ibl` 文件导入（`ProDatumcurveFromfileCreate`）切换为内存 `PRO_INTF_NEUTRAL` C2 三次 B 样条直建（`native/spatial_curve_math.h` + `ProImportfeatCreate`）。支持自动去重闭合首尾重复点、2 点直线解析构造、实测端点间隙/切矢夹角与 `ProModelListTIMFeatures` ATB 链接核查（未闭合直接 Fail-Closed 拒绝），不再虚报 `temp_ibl_removed=true`。
2. **STL 默认官方边共享导出、B-rep 朝向与防孔洞封盖（`BUG-400`）**：常规模型默认路由至 Creo 原生 `ProIntfSliceFileWithOptionsMdlnameExport`（仅 `diag/chord_native > 50000` 或 `MECHDOG_STL_PER_SURFACE=1` 走 `per_surface`）；`per_surface` 补齐 `ProSurfaceDataGet` `PRO_SURF_ORIENT_IN` 朝向符号、宏观边界环防扇形封盖守卫与连通分量多数投票；`validate_ascii_stl` 为 ≤250k 面网格输出轻量拓扑审计（`topology_checked`/`vertex_count`/`edge_count`/`open_boundary_edges`/`non_manifold_edges`/`euler_number`/`is_watertight`）。

Creo 10.0.0.0 实机验收通过：`BUG-399` R25 40/41 点闭合圆弧长 `157.0795 mm`、间隙 `0.0`、夹角 `0.0°`、`atb_linked=false`，三维样条扫掠/UV 曲线/螺旋扫掠/跨计划镜像回放及重开再生均通过且零 ATB 错误；`BUG-400` 多孔法兰 GT1/GT2 欧拉数 `-8`、体积误差 `0.126%`、零封孔、内孔壁点积 `-0.9994`，薄壁/内腔/小孔/多实体 6/6 全过。未测 Creo 9/12、SolidWorks 和 CATIA。
