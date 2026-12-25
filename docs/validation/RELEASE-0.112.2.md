# 发布记录：MCP_CREO_MechDog 0.112.2

- **版本**：`0.112.2`（PATCH）
- 上一版本：0.112.1（Tag `v0.112.1`，Commit `d629651555937c7750e312f57bb51c2deccd038b`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.2
- **远端核对状态**：已验证（`tools/check_release_assets.py --tag v0.112.2` 退出码 0；四件附件、sidecar 摘要与 Release 正文均已从远端下载复核，详见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版为纯 Python/门禁/测试改动，无 C++ 原生变更，无需重编 `creo_worker.exe`。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.112.2-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.112.2-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.112.2-seed-library.zip` | 12 枚内置混合种子库（SHA256 `17178cdd816a8db19e3c654d10756c8a99fbd8292b6a0a52d656e8f608e7f67c`） |
| `MCP_CREO_MechDog-0.112.2-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-351 | BUG | 已关闭 | 0.112.2 | v0.112.2 | 在 `src/creo_mechdog/release_integrity.py` 补齐 `docs/development/RELEASING.md`「当前版本为」与 `[版本说明]`/`[发布记录]` 同版链接、`docs/seed_package.json` 版本/归档名硬校验，并接入 `--post-release` 回填门禁；新增 `ReleasingVersionEntryGateTest` 正负例单测覆盖源码树、`source.zip` 与回填全链路。 |
| BUG-352 | BUG | 已关闭 | 0.112.2 | v0.112.2 | 在 `tests/unit/test_crosscad_p5_b1_live.py` 新增 `_require_external_fixtures`，缺失外部研究夹具时抛 `unittest.SkipTest` 而非 `FileNotFoundError`；本机夹具存在时断言不变；新增模拟缺失夹具回归单测确认 0 Error。 |

## 离线验收证据

1. 定向回归：`tests/unit/test_crosscad_p5_b1_live.py`、`tests/unit/test_release_records.py`、`tests/unit/test_release_integrity.py` 全部通过（0 失败 0 错误）。
2. 全量门禁：`tools/dev_check.py` 全量单元测试通过（0 失败 0 错误，Ruff 0 问题、clang-format 0 未格式化）；`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_release_records.py --version 0.112.2`、`tools/check_worktree_clean.py` 全部退出码 0（随发布绑定报告详见 `main` 上 POSTCHECK 回填）。

## 已知边界与未测范围

- 本版无建模逻辑或 C++ 原生变更，未重复执行 Creo 10 实机建模回归；开放台账维持 `FEAT-123` 与 `FEAT-032` 两项 PTC SDK 硬边界保留项。
- 历史已发布版本（`< 0.112.2`）按 `RELEASING_VERSION_ENFORCED_FROM = (0, 112, 2)` 保留原状，不回改旧 tag 或附件。
