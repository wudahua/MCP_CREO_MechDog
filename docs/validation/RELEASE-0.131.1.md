# RELEASE-0.131.1 发布记录

上一版本：0.131.0（提交 `646ed08cd4aa4a5a6193281889a16b38828bd7a4`）。本版 **0.131.1**（2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 与 CI 配置变更，交付 `DEV-152`。PR 单测分四组并行执行，汇总时核对测试清单。发布流水线分九步记录进度，正式发布仍使用单机全量单测报告。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.131.1

- `MCP_CREO_MechDog-0.131.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.131.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.1-seed-library.zip.sha256`。种子包 SHA256 为 `2fdda736111bb93cb7e05e1ef6de38fa42d0c5db60af1d8ca3ea6c33885a9377`。

2026-12-29 已验证 Release 502106258 的四个附件、两份校验文件及正文。九阶段首次执行通过，详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| DEV-152 | DEV | 已完成（0.131.1 交付） | 0.131.1 | v0.131.1 | CI 分片、耗时汇总与可恢复发布流水线。 |

## 验证与前版核对

[PR #31](https://github.com/wudahua/MCP_CREO_MechDog/pull/31) 在 `5fd343a9` 通过 12 项检查，合入提交为 `a4fc82b3`。正式发布由流水线执行全量开发检查，绑定 build/unit_test_report.json，核验种子双构建、解压冒烟与远端四附件。未重跑 Creo 实机建模。

原生文件沿用 0.130.0，本机 build 摘要与记录一致。

| 文件 | SHA256 |
| --- | --- |
| creo_blend_loader.dll | 654d956e39f115860f3dc8e159a25c27f787898373ba81c9830b1ad75e665a3e |
| creo_blend_sync.dll | f6f13573d4c21d67a6977bf41f085b9187e0dcf7cd9950cfa88aab0c413b37b7 |
| creo_worker.exe | 8d50662e2008689368326e6c9022d60355d1e78e1bf9d48b0181619229f6f1e1 |
