# RELEASE-0.157.0 发布记录

上一版本：0.156.0（提交 `7ef9a8a64e5f175e1d2df9b3c80103ebc01efab1`）。本版 **0.157.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python、单测与 CI 门禁变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-302`、`DEV-155`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.157.0

- `MCP_CREO_MechDog-0.157.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.157.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.157.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.157.0-seed-library.zip.sha256`。种子包 SHA256 为 `b0edbd9ee6bc04d029c2247885b67d330dcf6ca2a913fe45af84020b20ee7f34`。

2027-01-02 已验证 Release 507424344 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.157.0 --version 0.157.0` 为 exit 0）。官方全量单测 6985 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-302 | FEAT | 已完成（0.157.0 交付） | 0.157.0 | v0.157.0 | MD07 第三阶段（PR #51）：新增只读 Python 规划器 stl_regions.plan_section_runs 并复用 stl_sections._loft_args，按截面连续性分区并生成共用端环的分段原生放样计划（含 9 项合成测试）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| DEV-155 | DEV | 已完成（0.157.0 交付） | 0.157.0 | v0.157.0 | 升锁 crosscad-ir @ v1.4.6（8fde7fa7），在 CI crosscad-l1 接入零 CAD package verify（--strict-export --strict-intent --strict-fields --check-dof）与 dof-audit --strict 门禁，并新增自包含单测 test_crosscad_v146_package_gate.py；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.156.0` 的交付边界：合入 PR #51（FEAT-302 / MD07 第三阶段）：新增只读 Python 分段放样规划器 stl_regions.plan_section_runs 并复用 stl_sections._loft_args，按截面连续性分区并生成共用端环的分段原生放样计划；交付 DEV-155：升锁 crosscad-ir @ v1.4.6（8fde7fa7），在 CI crosscad-l1 接入零 CAD package verify（严格导出/意图/字段/DOF）与 dof-audit --strict 门禁，并补充自包含回归单测 test_crosscad_v146_package_gate.py。 纯 Python、单测与 CI 门禁变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
