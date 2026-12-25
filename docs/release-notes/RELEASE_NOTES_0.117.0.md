# MCP_CREO_MechDog 0.117.0 版本说明

发布日期：2026-12-25 · 版本类型：MINOR · 上一版本：0.116.0

## 本版亮点（离线纯 Python 逆向导出核心修复与 `creo-analysis/1` 单文件信封）

1. **逆向导出核心保真与残图硬阻断（`BUG-369` 离线子项）**：
   - `src/creo_mechdog/crosscad/__main__.py`：`normalize-creo` 仅在 `exported.ok` 为 `True` 时才写出目标图与基线文件，失败返回退出码 1 与 `"output_graph": null`，杜绝残图流出。
   - `src/creo_mechdog/crosscad/exporter.py`：自动剔除 `is_system_axis=True` 及 `coord_sys` 伴生对称正交系统中心线（覆盖拉伸、回转、钣金与曲面填充分支）；`revolve.axis` 优先对齐复用草图内共线的用户中心线（仅无共线中心线时补写合成轴）；放开全部非对称切除（`blind`/`through_all`/`up_to_next`/`up_to_surface`）的 `std_direction` 兜底；对混合双向拉伸报 `GAP_MIXED_TWO_SIDED_EXTRUDE`；修正 `_safe_edge_anchor` 仅在弧长闭合于整圆 `2πR`（1% 容差）内才标 `"kind": "circle"`（否则 `"arc"`）；装配图补 `"source_cad": "creo"`；`sketch.ref` 附带 `normal_flipped_vs_datum` 提示；前向兼容 `extrude.up_to.face`、`full_round` 3 面组（带分组守卫）与 `mirror` 导出；补齐 `feature_map` 与 `intent_accounting`。
2. **钣金与曲面合法面内旋转 XY 帧及元数据自洽兼容（`BUG-370` 离线子项）**：
   - `src/creo_mechdog/crosscad/sheetmetal_map.py` 与 `src/creo_mechdog/crosscad/surface_exchange.py` 新增 `_xy_frame_2d`/`_local_to_world_xy` 与 `_xy_plane_frame`/`_to_world_xy`，接受带面内旋转的右手正交 XY 帧（如 Creo `FRONT` 平面 `xdir=[0,-1,0], ydir=[1,0,0]`）及非几何审计元数据（`eid`/`ref`/`constraints`/`dimensions`/`sketch_mode`），在世界 XY 系校验并保持 `revolve.axis` 局部坐标与既有负例拦截。
3. **`creo-analysis/1` 单文件分析信封与隔离加载（`FEAT-257` 离线子项）**：
   - 新增 `src/creo_mechdog/crosscad/analysis_doc.py`（`detail="standard"|"forensic"`、`canonical_payload_sha256`、阻断态强制 `ir.graph=null` 与 `diagnostics.partial_nodes`、`parameters[]`、`dependencies[]`、装配多文档闭包/DAG 环校验、确定性中文摘要与 `verify_analysis_baseline`），并在 `crosscad/__init__.py` 统一导出。
   - `src/creo_mechdog/crosscad/profile.py` 在 `load_ir_with_envelope` 中优先识别 `creo-analysis/1` 并禁用全部同目录伴生文件探测；`src/creo_mechdog/server_parts/tools_model.py` 在 `creo_execute_ir` 内联解包并离线拦截非法信封（`IR_INVALID_ANALYSIS_ENVELOPE`、`native_called=False`），保持默认 `compact=20` 工具预算及原函数签名/文档串不变。
   - `src/creo_mechdog/crosscad/__main__.py` 新增原子写入 `_write_json`、严格 JSON 解析 `_read_strict_json`（16 MiB 上限、禁重复键与 `NaN`/`Inf`）及 `export-analysis`/`inspect-analysis`/`preflight` 三个 CLI 子命令。

## 升级提示与未测范围

- 本版本为纯 Python / 文档变更，无 C++ 原生源码变更，零 SolidWorks 调用，无需重编 `creo_worker.exe`（沿用上一版二进制）。
- 完整验收记录与证据见 [RELEASE-0.117.0.md](../validation/RELEASE-0.117.0.md)；全量单测与离线门禁均已通过。
- 后续实机/C++ 阶段未包含在本版中：阶段 1B C++ 原生采集增强（`native/ir_source_section.cpp` 与 `native/ir_source_export.cpp`、重编 `creo_worker.exe`）、阶段 2 原生 `up_to_surface`/`full_round`/`mirror` 提取与挖掘机 5 零件 Creo 10 实机往返、阶段 3/4 Creo 10 隔离目录单文件/装配实机与副本改型联动。
