# 版本说明 v0.105.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，无 C++ 原生变更（无需重编 `creo_worker.exe`，沿用 `v0.104.0` 同源码构建产物）。上一版本：0.104.0（`v0.104.0`，提交 `f1d171812f94840aeca6808a33b2d0b7c398496c`）。

## 交付内容

本版交付 **5** 项：`FEAT-229`、`FEAT-230`、`FEAT-237`、`FEAT-238`、`FEAT-239`（SolidWorks ↔ Creo 双向特征级互转 P5 第一阶段 `loft`/`sweep` 扩词与真实 MechDog Core 零件直通硬化；`FEAT-231`–`FEAT-236` 仍为后续待办）。

- **`FEAT-229` `loft` C1 受限自动编译**：仅当图含恰好 2 个互异且严格更早的草图剖面、轮廓代表中心横向偏心 ≤0.05 mm、剖面平面平行且沿法向严格单调、`interpolation` 省略或为 `straight`、默认 `boss` 合并实体且无引导线/薄壁/闭合/切向控制时，C1 将其离线编译为原生 `loft` 计划 op（路线 B，运行期仍需常驻回调就绪）。不满足任一条件离线报 `GAP_EXT_PRECONDITION_FAILED`（`native_called=false`），不盲目生成偏心/多截面 B 样条放样（实测 SW 无 ruled 参数，3 截面平行圆差 3.93%、5 mm 偏心差 9.66%）。
- **`FEAT-230` `sweep` C1 受限自动编译**：固定截面、无扭转、无引导线、无薄壁，`path` 为单条不闭合平面线/圆弧链草图，剖面为紧邻剖面草图（编译时对齐路径起点局部坐标并传 `profile_frame`）或 `circular_diameter`，支持 `boss`/`cut` 合并/切除；其余高级选项 fail-closed GAP。C1 自动编译集合 `_CORE_COMPILED_NODES` 由 18 扩至 **20 / 32** 节点。
- **`FEAT-237` Core 真实件硬化**：`revolve` 的 `sketch_points` 轴线写入草图 `centerline` 以复用原生中心线，避免对已求解草图插轴重解漂移（解决 AyakXYZ 曾出现的 0.0225 mm 漂移拒绝）；`move_copy_body` 放开单轴旋转（欧拉顺序无关，支点折算进平移 `t+(o-Ro)`），多轴旋转仍 fail-closed；实机复跑运行器 `tools/crosscad_p5_core_realparts_live.py` 修复非 ASCII key 触发的 SW 打包 `package_error`。
- **`FEAT-238` 会话/重载/选区保护**：加固 SW 会话与保存重载流程、惯量与对比判定、独立圆选区、矩形底面核验与末端整排直线阵列镜像；阶段复测 live-gated 16 件中 15 件 `geometry_equivalent`、16/16 保存重载。
- **`FEAT-239` 复杂草图选区与深度核验**：新增 `src/creo_mechdog/crosscad/regions.py`，在线段/圆/圆弧交点处精确分段并按切线顺序遍历有界区域，支持相邻选区公共边消去、边数/周长/长度加权中点唯一匹配及解析圆弧保留；SW 侧重导出补齐选区与默认拉伸方向，联调侧只读核验 SW 重载件对称拉伸深度。

## 实机验收证据（SW 2026 ↔ Creo 10）

证据归档于外部桥接目录 `crosscad_bridge/reports/p5/`（本仓不含外部 `.SLDPRT`/`.prt` 原始模型，源文件 SHA-256 全程不变）：

| 批次 | 证据目录 | 实机结果 |
| --- | --- | --- |
| P5-B1（`FEAT-229`/`FEAT-230`） | `crosscad_bridge/reports/p5/b1/p5_b1_live_report.json` | 正例 8/8 `geometry_equivalent`（同轴 loft 2/2、sweep 4/4、Core 回归 2/2），全部 `native_executed=true`、`saved_reloaded=true`、`saved_file_reloaded_and_verified=true`；负例 5/5 实机 fail-closed（含 AyakXYZ 0.694 mm 偏心 loft） |
| `FEAT-239` 最终真实件复测 | `crosscad_bridge/reports/p5/feat239_live/p5_core_realparts_live_report.json` | 21 件真实零件：原输入离线 C1 编译 17/21；SW 重导出补齐选区后离线编译 20/21；实机 `all_parts` 20/21 `geometry_equivalent`（**95.24%**），live-gated 20/20 等价且 20/20 `native_executed=true`、`saved_reloaded=true`（另 `saved_file_reloaded_and_verified=true`）；17 件 SW 重导出 17/17 等价、复用原输入 3/3 等价；`live_failed=0` |

冻结严格几何容差沿用 `calibrated_sw2026_creo10` 未放宽。离线门禁含新增回归 `test_crosscad_loft_sweep.py`、`test_crosscad_core_hardening.py`、`test_crosscad_regions.py` 等。

## 已知边界与未测范围

- **C1 20/32 编译边界**：32 词表内仍有 10 个零件节点不被 C1 自动编译（`sketch_3d`、`helix`、`curve_pattern`、`sheet_metal`、`sketched_bend`、`edge_flange`、`hem`、`surface_loft`、`mirror_body`、`trim_surface`，`FEAT-231`–`FEAT-233` 后续排期）；`draft` 不在 32 词表（用 `extrude.draft_angle`）。无 `source` 内联子装配固定编译报 `MISSING_PART_SOURCE`。
- **本版遗留 1 件 GAP**：21 件中 `AyakXYZ` 含横向偏心约 0.694 mm 的放样剖面，超出 `FEAT-229` 同轴 ≤0.05 mm 阈值，C1 按设计离线拒收（`loft:GAP_EXT_PRECONDITION_FAILED`），未放宽判据凑通过率。
- **`loft` 运行期条件**：路线 B 计划 op 仍需常驻回调就绪；未就绪时 Creo 预检以 `BLEND_CALLBACK_SETUP_REQUIRED` 拒绝（模型零改动），可改用路线 A `creo_new_loft_part` 另建后装配。
- **D8 配合与上游 SW 只读问题（同 0.104.0）**：`angle` GAP（`ANGLE_READBACK_UNVERIFIED_IN_CREO10`）、`gear` GAP（`GEAR_MATE_GAP_V1`）、`width` 近似（封顶 `approximated_geometry`）、`perpendicular` 仅保持已正交基线；SW `v0.17.4` 包内 baseline CG/惯量 `null`（以重载 `.SLDPRT` 精度 9 `analyze_model` 为准）与 `_evaluate_crosscad_tier` 拓扑键名前缀误报 `failed`（编排器透明重算并保留原回执）仍在，未修改 SW 仓。
- **D19 旧格式**：`creo-ir/1.0` 仍保留弃用警告不删除（跟踪项 `FEAT-236` 仍在 BACKLOG；虽然版本号已进入 ≥0.105.0，剩余节点/`semantic_ref` 等价补齐条件尚未满足）。
- **环境与回归覆盖**：仅实测 SolidWorks 2026（`34.0.0`，MCP SW `v0.17.4`）↔ Creo 10.0.0.0；未实测 Creo 9/12.4/13 或其他 SW 版本（DEV-140 不设跨版本门槛）。本版 `native/` 相对 `v0.104.0` 零文件变更，未重编 `creo_worker.exe`，未重跑全部 `tools/blackbox` 场景（发布门禁实跑全量离线单测与解压冒烟/DEV-075 结果见[发布记录](../validation/RELEASE-0.105.0.md)）。若实机运行新 `loft` 编译产物，请确保常驻回调处于就绪状态。

## 相关文档

- [功能能力地图](../CAPABILITY_MATRIX.md)
- [Profile 与互转边界](../interop/MECHDOG_EXCHANGE_PROFILE.md)
- [主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md)
- [发布记录](../validation/RELEASE-0.105.0.md)
