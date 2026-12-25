# MCP_CREO_MechDog 0.112.3 版本说明

发布日期：2026-12-25 · 版本类型：PATCH · 上一版本：0.112.2

## 本版亮点（SW 2026 ↔ Creo 10 双向/双跳联调修复）

1. **`helix.defined_by` 兼容 SW 规范枚举与 `curve_pattern` 字段对齐（`BUG-353`）**：
   - `src/creo_mechdog/crosscad/compiler.py` 使 `_compile_helix_into` 同时接受规范值（`pitch_and_revolution`、`height_and_revolution`、`height_and_pitch`）与历史短别名，默认 `pitch_and_revolution`；
   - `_compile_curve_pattern_into` 改为优先读取规范字段 `end`（回退 `end_condition`），确保 `end="through_all"` 无需虚填 `depth`。
2. **修复真实 Creo 10 `PRO_FEAT_DATUM_SURF` 反向导出 `sheet_metal` 与 `surface_fill`（`BUG-354`）**：
   - `src/creo_mechdog/crosscad/exporter.py` 识别 Creo 10 实机输出的 `PRO_FEAT_DATUM_SURF`（无 `revolve`/`extrude` 且带 `section`），有正 `SMT_THICKNESS` 且未输出过首壁时映射为 `sheet_metal`，否则在 `crosscad-ir/1.1` 映射为 `surface_fill`（`1.0` 为 `surface_planar`）。
3. **补齐 `FEAT-235` 草图设计意图 0 基图元索引（`BUG-355`）**：
   - `_extract_sketch_design_intent` 在保留 `refs` 的同时为 `constraints[]` 补齐 `entity_index1`/`entity_index2`，为 `dimensions[]` 补齐 `entity_index`/`entity_index2`，直接兼容 SW `lowering.py` 约束/尺寸下发。

## 升级提示

- 本版本为纯 Python 变更，无 C++ 原生变更，无需重编 `creo_worker.exe`。
- 完整验收记录见 [RELEASE-0.112.3.md](../validation/RELEASE-0.112.3.md)；全量单元测试通过。
