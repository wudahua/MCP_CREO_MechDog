# MCP_CREO_MechDog 0.64.1

2026-12-11 PATCH，公开工具 123，内置种子 12 枚。上一版本：0.64.0。

## 修复与改进内容

### 一、发布说明 SHA256 自证门禁收紧（BUG-270）

- 修复 `src/creo_mechdog/release_integrity.py` 中 `validate_release_body()` 仅校验“正文已出现 64 位哈希是否属于 sidecar”、未强制正文实际包含源码包与种子包 SHA256 的缺口（此前将两个摘要全部删除仍返回 `exit 0` 并输出 `release body self-proof verified`）。
- 门禁现要求 GitHub Release 正文必须同时包含源码包与种子包各自对应的真实 sidecar SHA256，同时保留“正文出现的每个 64 位哈希都必须匹配真实 sidecar 摘要”的严格校验；缺少全部摘要、缺少任一 ZIP 摘要、重复单一摘要或 sidecar 摘要映射缺失均直接报错拒绝。
- 在 `tests/unit/test_release_assets.py` 补齐无摘要、缺源码包摘要、缺种子包摘要、重复同一摘要、缺失 sidecar 摘要及 CLI `--body-file` 退出码 `1` 负例回归测试。
- 在 [RELEASE-POSTCHECK-2026-11-07.md](../development/RELEASE-POSTCHECK-2026-11-07.md) 对历史已发布版本 `v0.61.4` / `v0.61.5` / `v0.61.7` 补注当时正文不含 64 位 SHA256 摘要的客观说明（四附件与 sidecar 已独立校验，历史标签、Release 与附件保持冻结不回改）。[BUG-270](../work-items/BUG-270.md)

## 升级与适用范围

本版仅更新 Python 离线发布完整性门禁、单元测试与发布记录补注；原生 C++ 执行器、常驻回调 loader/callback DLL、第三方头文件与许可及 123 个公开 MCP 工具契约相对 0.64.0 均无变更，升级后无需重新编译原生执行器或重新注册回调。

本版在 Windows x64 / Python 3.12.10 上通过全量单元测试、Ruff/clang-format 风格检查、3 项离线验收、台账与文档链接门禁；未涉及 Creo 实机几何与 WorkBuddy 黑盒验收。[本版发布记录](../validation/RELEASE-0.64.1.md)
