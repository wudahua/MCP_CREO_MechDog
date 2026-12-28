# MCP_CREO_MechDog 0.128.8 版本说明

2026-12-28 PATCH，上一版本：0.128.7。含 C++ 原生变更，请重编 `creo_worker.exe` 并重连 MCP。公开工具 130，默认 compact 21，服务声明 L2。

## FEAT-262

1. **原生 `angle` 配合解除 Creo 10 D8 拦截**（`native/assembly_constraints.cpp`、`native/constraint_names.h`、`native/generic_api.h`）：将 `"angle"` 映射至 `PRO_ASM_ALIGN_NODEP_ANGLE`（type 30），补齐角度度制回读与二面角校验，并开放 `mate_map.py` 阶段 4 发射。Creo 10 `final_reload` 实测 `30.000°` 误差 `3.55e-15°`。
2. **方向推断原点基准面与嵌套子装配路径重写**（`src/creo_mechdog/crosscad/mate_map.py`）：支持无 `datum` 名称但带 `origin_anchor_verified=true` 与主轴 `dir` 的原点基准面锚点；支持通过可选 `subassembly_graphs` 将 `sub/leaf` 原点基准路径重写至子装配自身基准面（非原点/斜向保持 Fail-Closed）。
3. **`tangent` 柱面轴心锚点避缝壁点派生**（`src/creo_mechdog/crosscad/mate_map.py`）：`enrich_mate_anchors_from_inspections` 对 `tangent` 轴心锚点派生远离同轴兄弟半圆柱包围盒的确定性柱面壁点 `surface_point`，无需放松 `coaxial='any'` 限制。

Creo 10.0.0.0 实机 `final_reload` 回放 CrossCAD-IR PR #40 两套 CATIA 二期进阶装配包（`catia_nested_subasm_datum_assembly` 与 `catia_tangent_angle_assembly`）均获 `PASS_CORE_STRICT`，逐实例位姿误差 `<= 1.41e-23 m` / `0.0°`，配合全部求解通过（4/4 与 7/7）。未测 Creo 9/12、SolidWorks 和 CATIA。
