# RELEASE-0.154.1 发布记录

上一版本：0.154.0（提交 `c1cd6063a1d5736c0b499454144efae5a0a54309`）。本版 **0.154.1**（2027-01-02 PATCH，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Skill 参考文档变更，无 Python/C++ 源码改动，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-297`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.154.1

- `MCP_CREO_MechDog-0.154.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.154.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.1-seed-library.zip.sha256`。种子包 SHA256 为 `d5c853429d48cc5238e0764d8c1aabda0df57c3091fd77993ce69398df70c3f0`。

2027-01-02 已验证 Release 507297023 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.154.1 --version 0.154.1` 为 exit 0）。官方全量单测 6923 项、跳过 39 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-297 | FEAT | 已完成（0.154.1 交付） | 0.154.1 | v0.154.1 | 扩展 creo-modeling Skill 参考卡片库（新增 accuracy_and_robustness.md、pattern_and_mirror.md、parametric_curves.md，扩充 surface_pitfalls.md 并补充 sweep/round/sketch/planes 与 SKILL.md 路由及 Fail-Closed 边界速查）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.154.0` 的交付边界：扩展 creo-modeling 调用端 Skill 参考文档库：在 surface_pitfalls.md 补齐边界混合控制点、可展开曲面与连续性验收规则，新增精度与鲁棒性、拉伸深度/阵列/镜像、参数化曲线三份专题卡片，增量完善 sweep/round/sketch/planes 并同步 SKILL.md 按需路由与 Fail-Closed 能力边界速查表，不含任何 Python/C++ 源码改动。 纯 Skill 参考文档变更，无 Python/C++ 源码改动，无需重编 creo_worker.exe 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
