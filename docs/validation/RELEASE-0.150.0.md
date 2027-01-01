# RELEASE-0.150.0 发布记录

上一版本：0.149.0（提交 `51700d33b592d870f0afa117162a6180dc9862a9`）。本版 **0.150.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，从 0.149.0 升级无需重编 creo_worker.exe 或回调 DLL。交付 `FEAT-290`、`FEAT-291`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.150.0

- `MCP_CREO_MechDog-0.150.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.150.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.150.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.150.0-seed-library.zip.sha256`。种子包 SHA256 为 `072275b010beaa721eca1091b4e340d0c3869b5e94033e252b24ec47219a3590`。

2027-01-01 已验证 Release 506355578 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.150.0 --version 0.150.0` 为 exit 0）。官方全量单测 6865 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-290 | FEAT | 已完成（0.150.0 交付） | 0.150.0 | v0.150.0 | MD06 首批（#42）为 creo_inspect_stl 增加可选的端面、圆柱、截锥、孔及等距阵列识别，最多 50000 面，默认关闭；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-291 | FEAT | 已完成（0.150.0 交付） | 0.150.0 | v0.150.0 | MD06 第二批（#43）提供离线 Python 函数 build_stl_disc_plan，从可信的完整毫米制识别结果生成通孔、沉孔、沉头及同心孔阵列计划，默认仅预检；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.149.0` 的交付边界：合入 MD06 两批功能（PR #42、#43），可从 STL 识别圆形特征和孔阵列，并为规则圆盘生成可预检的 Creo 原生建模计划 纯 Python 变更，从 0.149.0 升级无需重编 creo_worker.exe 或回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
