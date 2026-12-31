# RELEASE-0.139.1 发布记录

上一版本：0.139.0（提交 `af7bb0b3f7a8c1898f568bb651b9888f129645fb`）。本版 **0.139.1**（2026-12-31 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-274`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.139.1

- `MCP_CREO_MechDog-0.139.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.139.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.1-seed-library.zip.sha256`。种子包 SHA256 为 `8e3321bd22de806b69af3dda9ec02a9ce8f555bfac20a25bc4d946423d40ef91`。

2026-12-31 已验证 Release 504704840 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.139.1 --version 0.139.1` 为 exit 0）。官方全量单测 6701 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-274 | FEAT | 已完成（0.139.1 交付） | 0.139.1 | v0.139.1 | MD02 第二批：新增离线只读函数 check_flange_holes 与 _hole_geometry.py，联查重载法兰孔壁、上下孔口、五线净空与四向材料探针，附 16 项单测与 Creo 10 两轮实机 10 件/异常注入验证（PR #33）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.139.0` 的交付边界：合入 PR #33（FEAT-274 / MD02 第二批）：新增离线只读入口 creo_mechdog.flange_evidence.check_flange_holes，联查重载后的法兰双半圆柱孔壁、上下孔口、轴对齐方孔反例及 +Z 五线净空与四周材料探针回执，抽离 hole_pattern_check._validate_design 并补齐 16 项回归单测。 纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
