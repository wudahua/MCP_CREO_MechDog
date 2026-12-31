# MCP_CREO_MechDog 0.141.1

上一版本：0.141.0（提交 `40c2158721f7c29f7af0772a191c13419d9779f8`）。本版 **0.141.1**（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-276`、`BUG-414`。

- MD02 第三批（PR #35）：新增离线只读函数 plan_flange_probes 并扩展 check_flange_holes（extra_witness_offsets_mm / expected_steps）与 _hole_profile.py，按重载几何规划测线并核验缺孔、多孔、平底沉孔、锥形沉头与同轴阶梯孔，附 22 项合成回归单测与 Creo 10 实机 10 件/538 测线/894 异常副本验证。（`FEAT-276`）。
- BUG-405 后续（PR #36）：在 schemas/entities.py BSpline 校验末尾对首尾控制点完全重合且全部权重严格相等的非周期 clamped B 样条归一化省略权重，避免 Creo 10 surface_fill 触发 SURFACE_FILL_NO_GEOMETRY，开放/非等权曲线保持原值，附 4 项回归单测与 Creo 10 实机 4 计划 6 端盖验证。（`BUG-414`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.141.1.md)。
