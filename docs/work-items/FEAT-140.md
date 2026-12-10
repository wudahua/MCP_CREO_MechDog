# FEAT-140：批量 Feature Graph JSON IR（creo_execute_ir）与 C++ ProGeomitem 语义选面

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.64.0

## 背景与目标

参考 `feature-graph.schema.json` 与 `durable_reference.py` / `resolver.py`，在保留现有 Pro/TOOLKIT 通信与全部自由曲面接口的前提下，为 Creo 提供声明式批量特征下发入口 `creo_execute_ir`（`creo-ir/1.0`，mm/度单位）以及 C++ 侧基于几何特征（坐标包围盒、法向量、邻接面法向多重集合、曲线/边长度）的 `ProGeomitem` 语义解析器，替代易漂移的内部几何 ID。

## 改动内容

- 新增 `src/creo_mechdog/contracts/creo-feature-ir.schema.json` 与 `src/creo_mechdog/ir_compiler.py`：离线校验 `schema_version`、`units="mm"`、`angle_units="deg"`、节点 ID 唯一性、前向引用与嵌套 `semantic_ref`，非法 IR 零原生调用拦截；合法 IR 确定性 lowering 至既有原生 `operations` 序列。
- 新增独立 MCP 工具 `creo_execute_ir`（`src/creo_mechdog/server_parts/tools_model.py`）。
- 新增 `native/semantic_geom_resolver.h` / `native/semantic_geom_resolver.cpp` 并接入 `native/generic_refs.cpp`、`src/creo_mechdog/geometry_selectors.py`、`src/creo_mechdog/schema.py`：支持 `{kind:"semantic_ref", target:"surface"|"edge"|"curve", ...}`，严格输出 `RESOLVED` / `AMBIGUOUS` / `UNRESOLVED` 三态，多候选歧义拒绝绝不按索引硬猜。

## 验证与剩余范围

- 离线：`tests/unit/test_ir_compiler.py` 7/7、`tests/unit/test_semantic_geom_selector.py` 7/7 通过。
- Creo 10 实机（2026-12-10，release 42）：
  - 非法 IR 缺 `units` 离线返回 `IR_INVALID_UNITS`、`native_called=false`。
  - 批量 IR（80×50×20 长方体 + R3 圆角仅用 `semantic_ref` 无 ID）实机通过（job `cd10752e…`，`RESOLVED` 命中 `id=61`，体积 `79845.4862 mm³` 误差 `0.000476 mm³`，`saved_file_reloaded_and_verified=true`）。
  - 歧义 `semantic_ref`（仅 `length_mm=80` 命中 5 边）实机返回 `AMBIGUOUS` 并回滚成功（job `148c9299…`，`rollback_succeeded=true`，`rev 1` 不变）。
- 剩余范围：Creo 9 / 12.4 实机与 WorkBuddy 黑盒验收。
