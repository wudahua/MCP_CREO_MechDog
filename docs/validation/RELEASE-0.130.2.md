# RELEASE-0.130.2 发布记录

上一版本：0.130.1（提交 `e603a15deefdab6a5f6b3cf56c074c59cfa43891`）。2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇，纯 Python 测试与文档变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.2

- `MCP_CREO_MechDog-0.130.2-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.2-source.zip.sha256`。
- `MCP_CREO_MechDog-0.130.2-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.2-seed-library.zip.sha256`。种子包 SHA256 为 `33bde46da5aeaa2d0a85dacae003aa3df4e0a1d631854bc8ffdeb1a3cb858777`。

远端核对完成。Release `501993062` 于 `2026-12-29T07:02:41Z` 发布，标签提交 `01f3330601a0aa834eb74d25af88fbf870d8e345`，四附件实算摘要均与 API 一致。详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| DEV-150 | DEV | 已完成（0.130.2 交付） | 0.130.2 | v0.130.2 | 按模块并行执行，保留串行模式、报告绑定及打包解压冒烟。 |

## 验证与前版核对

- 开发基线 `85c969ad98642c4d99f8ff2c05c4c36bb68a4689`，Windows x64，Python 3.12.10，full 工具集，dirty=false。
- 全量单测通过。串行 432.37 秒，两轮并行 102.23 秒、105.75 秒，均为 6,418 项，跳过 23 项，失败与错误均为 0。发布提交另以同一份代码的 `tools/dev_check.py` 报告绑定打包。
- 与前版相比，原生源码、第三方文件及注册路径未变，无需重编或重新注册。安装校验单模块有时超过 45 秒。
- 未测范围包括 Creo 实机、跨版本建模及 GitHub Actions 四核性能。
