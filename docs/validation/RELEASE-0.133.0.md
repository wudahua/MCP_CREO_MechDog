# RELEASE-0.133.0 发布记录

上一版本：0.132.0（提交 `616f1de0cc7df4c615d69faabaf67e1ef528dc7f`）。本版 **0.133.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `DEV-154`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.133.0

- `MCP_CREO_MechDog-0.133.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.133.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.133.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.133.0-seed-library.zip.sha256`。种子包 SHA256 为 `49a6e1d6f26085c54ec98b6e6fe8e23358f7c43931fd04f8bd98a7b9f497ef3e`。

2026-12-29 已验证 Release 502259089 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.133.0 --version 0.133.0` 为 exit 0）。官方全量单测 6494 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| DEV-154 | DEV | 已完成（0.133.0 交付） | 0.133.0 | v0.133.0 | 主检出直发（dirty 与风格检查只针对受控文件、打包 tracked-only）、Stage 2 秒级解释器预检、dev_check 风格检查并行（7.3s 降至 1.7s）、消除重复解压冒烟；新增 prepare_release 与 backfill_release 一键脚本并支持 UTF-8 body-file 短卡回读核对；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.132.0` 的交付边界：发版流程主检出直发、秒级解释器预检、一键元数据准备与发布后回填、风格检查并行与打包去重，压缩纯 Python 版本发版耗时。 纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
