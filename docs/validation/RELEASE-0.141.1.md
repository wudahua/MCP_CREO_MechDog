# RELEASE-0.141.1 发布记录

上一版本：0.141.0（提交 `40c2158721f7c29f7af0772a191c13419d9779f8`）。本版 **0.141.1**（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-276`、`BUG-414`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.141.1

- `MCP_CREO_MechDog-0.141.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.141.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.1-seed-library.zip.sha256`。种子包 SHA256 为 `6c2c62f18f39582ef804321f4bf8ce9e37da9562c5e7616abb0b66159f3face4`。

2026-12-31 已验证 Release 504926442 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.141.1 --version 0.141.1` 为 exit 0）。官方全量单测 6747 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-276 | FEAT | 已完成（0.141.1 交付） | 0.141.1 | v0.141.1 | MD02 第三批（PR #35）：新增离线只读函数 plan_flange_probes 并扩展 check_flange_holes（extra_witness_offsets_mm / expected_steps）与 _hole_profile.py，按重载几何规划测线并核验缺孔、多孔、平底沉孔、锥形沉头与同轴阶梯孔，附 22 项合成回归单测与 Creo 10 实机 10 件/538 测线/894 异常副本验证；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-414 | BUG | 已完成（0.141.1 交付） | 0.141.1 | v0.141.1 | BUG-405 后续（PR #36）：在 schemas/entities.py BSpline 校验末尾对首尾控制点完全重合且全部权重严格相等的非周期 clamped B 样条归一化省略权重，避免 Creo 10 surface_fill 触发 SURFACE_FILL_NO_GEOMETRY，开放/非等权曲线保持原值，附 4 项回归单测与 Creo 10 实机 4 计划 6 端盖验证；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.141.0` 的交付边界：合入 PR #35（FEAT-276 / MD02 第三批：新增离线只读入口 plan_flange_probes 并扩展 check_flange_holes，按重载几何规划测线并核验缺孔、多孔、平底沉孔、锥形沉头与同轴阶梯孔，补齐 22 项回归单测）与 PR #36（BUG-414 / BUG-405 后续：非周期闭合 clamped B 样条在校验权重后将完全一致的正权重归一化为省略权重，避免 Creo 10 surface_fill 端盖失败，补齐 4 项回归单测）。 纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
