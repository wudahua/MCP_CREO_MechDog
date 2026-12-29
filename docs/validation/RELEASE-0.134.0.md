# RELEASE-0.134.0 发布记录

上一版本：0.133.0（提交 `64c9de594a7e7796d49c02721fd47d7728b52c41`）。本版 **0.134.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 改动，须重编 creo_worker.exe。交付 `FEAT-270`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.134.0

- `MCP_CREO_MechDog-0.134.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.134.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.134.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.134.0-seed-library.zip.sha256`。种子包 SHA256 为 `fdbced89b9b9bff07354b31f333a83ab2828f4514a26e609711ab48e5b78c1a4`。

2026-12-29 已验证 Release 502334583 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.134.0 --version 0.134.0` 为 exit 0）。官方全量单测 6498 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-270 | FEAT | 已完成（0.134.0 交付） | 0.134.0 | v0.134.0 | 用 SMT_THICKNESS 驱动折边偏移，用尺寸关系式联动矩形片体，预分配 ProRelsetRelationsGet 数组并复测无状态二改；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.133.0` 的交付边界：钣金折边偏移跟随板厚，开放平面偏置草图跟随源尺寸，修复追加关系式时的原生崩溃 含 C++ 改动，须重编 creo_worker.exe。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

Creo 10.0.0.0 实机复验（crosscad-ir 1.3.0）。清会话后从磁盘恢复并二改，两项共四步均保存重载通过。mvp_08 板厚 2→3 mm 后体积 17024.6681 mm³、宽度 83 mm。mvp_09 源宽 40→60 mm 后两个开放片体面积均为 2400 mm²，偏置基准仍为 12 mm。RELATION_LINKED_PLANAR_OFFSET 通过草图关系式联动，仅验证矩形平面。
