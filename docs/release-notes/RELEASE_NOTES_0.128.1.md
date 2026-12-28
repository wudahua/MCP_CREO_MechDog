# MCP_CREO_MechDog 0.128.1 版本说明

发布日期：2026-12-28 · 版本类型：PATCH · 上一版本：0.128.0

## 本版亮点（CrossCAD-IR 官方合规认证与跨端回放 3 项前置修复）

本版为纯 Python Patch 发布（无需重编 `creo_worker.exe`），公开工具维持 **130** 个，默认工具面维持 **`compact=20`**，内置种子 12 枚，内置工程配方 15 篇，CrossCAD Profile 保持 `1.2.0`（`crosscad-ir@v1.2.0`）与服务声明 **`"L2"`**。

1. **`BUG-387`：`circular_pattern.equal_spacing` 缺省值改为 `true`**
   - 将 `src/creo_mechdog/crosscad/compiler.py` 中的 `equal_spacing = bool(node.get("equal_spacing", False))` 修正为 `bool(node.get("equal_spacing", True))`（显式传 `false` 仍走 `increment_deg`）。
   - 修复省略 `equal_spacing` 的 4 孔 360° 均布法兰（`catia_bolt_circle_flange`、`sw_bolt_circle_surface_cut_flange`）被误编译为单步 `increment_deg=360.0` 的问题，现正确输出 `full_circle=True`。
2. **`BUG-388`：放开 `sweep.sketch` 必须紧邻 `sweep` 的旧检查**
   - 与 `crosscad-ir` v1.1.2+ 规范对齐，放开 `_compile_sweep_into` 中残留的 `nodes_order.get(sk_id) != pos - 1` 限制，改为仅要求 `sk_id` 声明在 `sweep` 之前且不等于 `path`。
   - `conformance/valid/core/sweep_non_adjacent_sketch.json` 在 L2 下达到 `compiled=True`。
3. **`DEV-145`：`conformance-adapter --level L2` 支持纯固定位姿装配图离线编译**
   - 在 `_run_conformance_adapter` 的 L2 分支中，对纯 `component`/`mate` 装配图使用确定性占位 `model_id` 注册表路由至现有 `compile_assembly_fixed`（无延后 `mate` 时返回 `compiled=True`；存在延后 `mate` 时诚实报 `GAP_DEFERRED_ASSEMBLY_MATE`）。
   - 单件入口 `compile_sw_graph` 维持 FEAT-250 简洁装配 GAP 拒收口径不变；`core_surface_1_1_revolve` 因缺少显式 `axis` 继续诚实报 `GAP_EXT_PRECONDITION_FAILED`。

## 门禁与验证摘要

- 离线定向单测（`test_crosscad_compiler`、`test_crosscad_loft_sweep`、`test_crosscad_conformance_adapter`）：53 项全部通过。
- 全量 38 件 CrossCAD-IR 合规夹具适配器探测：L1 15 正例 `accept` / 23 负例 `reject`；L2 14 正例 `compiled=True` / 1 正例（`core_surface_1_1_revolve`）诚实 `GAP_EXT_PRECONDITION_FAILED` / 23 负例 `reject`。
- `tools/dev_check.py` 与绑定全量单测报告见 [RELEASE-0.128.1.md](../validation/RELEASE-0.128.1.md) 与 [RELEASE-POSTCHECK-2026-11-07.md](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 升级提示与未测范围

- 本版无 C++ 原生变更，升级后只需拉取源码并重启/重连 MCP 服务即可生效。
- 未测范围：本版发版阶段未重跑 Creo 9/12.4 实机对照与全量 56 场景黑盒；Creo 10 跨端回放与 `handoff/creo/` 原生导出证据将在紧随其后的 CrossCAD-IR PR 中提交核验。
