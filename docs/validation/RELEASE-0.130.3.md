# RELEASE-0.130.3 发布记录

上一版本：0.130.2（提交 `01f3330601a0aa834eb74d25af88fbf870d8e345`）。2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，团队协作流程与 CI 配置变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.3

- `MCP_CREO_MechDog-0.130.3-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.3-source.zip.sha256`。
- `MCP_CREO_MechDog-0.130.3-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.3-seed-library.zip.sha256`。种子包 SHA256 为 `f0d7f7a19f598b6c24103251063b41f765dfd805ad6209c07e6efab4d1e9944f`。

远端核对完成。Release `502055269` 于 `2026-12-29T08:03:32Z` 发布，标签提交 `033855b937572a538b623634fb1e055ea97293fe`，四附件实算摘要均与 API 一致。详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| DEV-151 | DEV | 已完成（0.130.3 交付） | 0.130.3 | v0.130.3 | 看板派单、检查分流与合入回执。 |

## 验证与前版核对

- 开发基线 `314468c8869f5ee9226020ac8166b1282191fa56`，Windows x64，Python 3.12.10，Node 24.24.0。
- 5 组通知模拟测试通过，覆盖 Fork、旧提交、重跑、正文、草稿和关闭回执。发布提交使用 `tools/dev_check.py` 全量报告绑定打包。
- 原生源码、第三方文件及注册路径未变。未运行 Creo 实机。首次合入时 GitHub 拒绝启动 pull_request_target，发布前改用无写权限的 PR 事件和 workflow_run，真实 Fork 与状态切换待验证。
