# RELEASE-0.148.1 发布记录

上一版本：0.148.0（提交 `e039e8a08647d7d846d4a916b508f6509e6530a0`）。本版 **0.148.1**（2027-01-01 PATCH，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-289`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.148.1

- `MCP_CREO_MechDog-0.148.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.148.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.1-seed-library.zip.sha256`。种子包 SHA256 为 `080eeb154d6f483cd9f54fa3b4396a6c9c41641190278c379c2132dedd24ae86`。

远端核对将在发布后执行，当前未验证。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-289 | FEAT | 已完成（0.148.1 交付） | 0.148.1 | v0.148.1 | 合入 PR #40（FEAT-289 / MD02 第四批）：新增离线只读入口 creo_mechdog.hole_edit_check.check_native_hole_edit 与 20 项回归单测，比对原生孔或单组轴阵列改参前后的相邻 final_reload 修订，核验带保护 set_dimensions、特征身份/父项、成员继承尺寸、基体未指定尺寸及重载后几何响应；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.148.0` 的交付边界：合入 PR #40（FEAT-289 / MD02 第四批）：新增离线只读入口 creo_mechdog.hole_edit_check.check_native_hole_edit 与 20 项回归单测，比对原生孔或单组轴阵列改参前后的相邻 final_reload 修订，核验带保护 set_dimensions、特征身份/父项、成员继承尺寸、基体未指定尺寸及重载后几何响应。 纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
