# 版本说明 v0.107.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（已重编 `creo_worker.exe`）。上一版本：0.106.1（`v0.106.1`，提交 `e48754897dbe8d859519c1f0e602e2f593157a79`）。

## 交付内容

本版交付 SolidWorks ↔ Creo 跨内核特征级互转 P5 三合一能力扩展（**3** 项：`FEAT-231`、`FEAT-232`、`FEAT-233`），将 C1 自动编译节点总数从 20/32 扩展至 **30/36**（向后兼容 Profile 1.0.0），并附带 SW `v0.26.0` ↔ Creo 10 跨内核实机总联调与定向兼容修补。

- **`FEAT-231` 钣金常规直通（`sheet_metal`、`sketched_bend`、`edge_flange`）**：新增 `src/creo_mechdog/crosscad/sheetmetal_map.py`，将平面首壁、草图折弯与边线法兰纳入 C1 自动编译，显式输出展开长差异告警（`flat_length_equivalence_guaranteed=false`），高级折弯/释放槽选项保持 fail-closed；同步补齐 `native/generic_api.h`、`native/generic_refs.cpp`、`native/generic_run.cpp` 标签清理并重编 `creo_worker.exe`。Creo 10 实机 `tools/test_feat231_sheetmetal_live.py` 3/3 通过（全部 `saved_file_reloaded_and_verified=true`）。
- **`FEAT-232` Profile 1.0.0 空间与曲面补位（`sketch_3d`、`surface_loft`、基准面 `trim_surface`）**：在既有 32 词表内打通单段 3D 直线草图（`curve_from_points`）、同向平行直线放样曲面（精确转曲面拉伸并告警）与偏移基准面裁剪曲面，统一收口于 `src/creo_mechdog/crosscad/surface_exchange.py`。Creo 10 实机 `tools/test_feat232_surface_live.py` 3/3 通过（全部 `saved_file_reloaded_and_verified=true`）。
- **`FEAT-233` Profile 1.1.0 自由曲面扩词（`surface_revolve`、`surface_sweep`、`surface_offset`、`surface_fill` 与直线草图 `trim_surface`）**：升级 `mapping_matrix.json` 与 `profile.py` 至 Profile `1.1.0`（36 节点词表，保留 Profile `1.0.0` 默认门禁与显式 opt-in），与 `FEAT-232` 统一收口于 `surface_exchange.py`；并基于 SW 2026（`v0.26.0`）真实导出 IR 实机联调，放行草图审计字段 `ref`、过滤 `construction: true` 中心线、支持 SW 4 线矩形与右视基准面（`Right`）Z 轴扫描路径、放行 `surface_fill` 合法 `resolution`/`optimize_surface` 元数据，同时在 `compiler.py` 兼容纯旋转 `move_copy_body` 省略 `translate`（缺省 `[0,0,0]`）。Creo 10 实机 `tools/test_feat233_surface_live.py` 6/6 通过，4 项真实 SW `v0.26.0` 导出曲面 IR 与 MechDog `ortabacakservotutucu0xyz` 重导出 IR 实机全部 `geometry_equivalent`（体积误差 `1.32e-16` ~ `4.25e-08`）。

## 已知边界与未测范围

- **SW 侧尚待补齐的上游导出项（SW `v0.26.0` 实测）**：MechDog 21 件中 `alt_servo_tutucu`（`切除-拉伸16`）、`altbacakxyz`（`切除-拉伸5`）及 `roservo`（`切除-拉伸2` 新回归）在 SW `v0.26.0` `save_analysis` 报 `anchor_unresolved`；SW `v0.26.0` 对钣金 `EdgeFlange`/`SketchedBend` 尚未自动映射、`SMBaseFlange` 受展平子草图阻断、独立 3D 草图未产出图、Profile 1.1.0 曲面节点尚未自动写入 `profile_version="1.1.0"`。上述项已归档反馈至 SW 侧。
- **Creo 侧既有边界**：`AyakXYZ` 偏心放样按预期保留同轴限制 GAP（`0.6944 mm > 0.05 mm`）；本机 Creo 会话未手动加载常驻放样回调时，实体 `loft` 需先启用 `creo_callback_status`；Creo 12.4/9/13 实机及全部 `tools/blackbox` 场景未在本版重跑。升级后请重启 MCP 服务并重连 Creo 以加载新 `creo_worker.exe`。

## 相关文档

- [功能能力地图](../CAPABILITY_MATRIX.md)
- [主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md)
- [发布记录](../validation/RELEASE-0.107.0.md) · [上一版版本说明](RELEASE_NOTES_0.106.1.md)
