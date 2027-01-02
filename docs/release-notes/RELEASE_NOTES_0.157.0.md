# MCP_CREO_MechDog 0.157.0

上一版本：0.156.0（提交 `7ef9a8a64e5f175e1d2df9b3c80103ebc01efab1`）。本版 **0.157.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、单测与 CI 门禁变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-302`、`DEV-155`。

- MD07 第三阶段（PR #51）：新增只读 Python 规划器 stl_regions.plan_section_runs 并复用 stl_sections._loft_args，按截面连续性分区并生成共用端环的分段原生放样计划（含 9 项合成测试）。（`FEAT-302`）。
- 升锁 crosscad-ir @ v1.4.6（8fde7fa7），在 CI crosscad-l1 接入零 CAD package verify（--strict-export --strict-intent --strict-fields --check-dof）与 dof-audit --strict 门禁，并新增自包含单测 test_crosscad_v146_package_gate.py。（`DEV-155`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.157.0.md)。
