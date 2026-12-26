# MCP_CREO_MechDog 0.118.0 版本说明

发布日期：2026-12-26 · 版本类型：MINOR · 上一版本：0.117.0

## 本版亮点（阶段 1B/2 C++ 原生逆向导出 `1.2.0` 与 Creo 10 实机 5/5 闭环）

1. **C++ 原生采集增强（`export_ir_source` `1.2.0`，`BUG-369` 阶段 1B/2 子项）**：
   - `native/ir_source_section.cpp`：新增 `ProSectionEntityReferenceGet` 与 `coord_sys_pair` 系统坐标轴中心线原生标记（`is_system_axis=true`），并补齐 `PRO_FEAT_GEN_MERGE`/`PRO_FEAT_SRF_MDL` 类型名。
   - `native/ir_source_export.cpp`：读取 `{PRO_E_STD_SECTION, PRO_E_SEC_USE_SKETCH}` 直连父草图 ID（`used_sketch_source="PRO_E_SEC_USE_SKETCH"`）；切除最终面消失时在内存副本回滚至自身刚生成态（`history_after_self`）补采 extent；抽壳、圆角、倒角改为**历史态优先采样**（并把 `ProCrvcollectionRegenerate` 返回边重新绑定到 `hguard.copy`）；新增 `up_to_surface` 的 `depth_to_ref`/`depth_from_ref` 历史优先采样、`PRO_ROUND_TYPE_FULL` 三面组历史采样（边对自动通过 `ProEdgeNeighborsGet` 解析公共替换面）与 `PRO_FEAT_GEN_MERGE`/`PRO_SURF_TRANS_TYPE_PART_MIRROR` 原生 `mirror` 导出。
2. **钣金与曲面自洽回环实机闭环（`BUG-370` 已关闭）**：
   - 在 `0.117.0` 合法面内旋转 XY 帧与非几何元数据兼容基础上，Creo 10.0.0.0 实机通过 `sheet_metal`（`80×50×2 mm` 重建 `7999.999999999998 mm³`）与 `surface_fill` 往返闭环验收（均 `saved_file_reloaded_and_verified=true`）。
3. **装配闭包修复与单文件信封实机闭环（`FEAT-257` 阶段 3/4 子项）**：
   - `src/creo_mechdog/crosscad/analysis_doc.py`：新增 `name_to_doc_key_lower` 大小写无关 `child_sources` 查找回退，兼容 Creo 返回大写子件名（如 `C_<hex>_0`）。
   - `src/creo_mechdog/crosscad/assembly_map.py`：`_resolve_part_key` 支持 `source.doc_key`，使 `creo-analysis/1` 内嵌装配图可直接经 `compile_assembly_fixed` 编译。
   - Creo 10.0.0.0 实机通过空目录单文件重建、参数化副本改参 `R=8→9→8 mm`（实测 `ΔV=-1068.1415022205329 mm³`，误差 `3.2e-12 mm³`）与 3 文档单文件装配闭包（源/重建总体积均 `27141.592653589785 mm³`）。

## 升级提示与未测范围

- **本版本包含 C++ 原生源码变更，升级后须在本机重新运行 `setup.ps1` 或 `python bridge.py build` 重编 `creo_worker.exe`**。
- 完整验收记录与证据见 [RELEASE-0.118.0.md](../validation/RELEASE-0.118.0.md)；全量单测与 Creo 10 实机 5 场景验收均已通过。
- 未测范围：挖掘机 5 零件（含 130 节点车架）及 79 件 `exc_undercarriage_asm` 真实工业件重导出与实机直通、重叠多环 `region_anchors` 采样、全量 56 场景黑盒本轮未重跑；另记 Windows 下极短间隔连跑时 `toolkit-channel.json` 偶发 `[WinError 5]` 锁竞争（建议后续单开小修为短退避原子替换）。本版全程零 SolidWorks 调用。
