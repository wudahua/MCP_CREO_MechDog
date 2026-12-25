# MCP_CREO_MechDog 0.112.2 版本说明

发布日期：2026-12-25 · 版本类型：PATCH · 上一版本：0.112.1

## 本版亮点（发布门禁版本入口加固与干净源码树单测修复）

1. **补齐 `RELEASING.md` 与发布后全量版本入口一致性硬门禁（`BUG-351`）**：
   - 在 `src/creo_mechdog/release_integrity.py`（由 `tools/check_release_records.py`、`tools/package.py` 与 `validate_post_release_backfill` 共用）新增 `RELEASING_VERSION_ENFORCED_FROM=(0, 112, 2)`，强校验 `docs/development/RELEASING.md`「## 版本约定」下的「当前版本为 X.Y.Z」字面量与 `[版本说明](../release-notes/RELEASE_NOTES_<ver>.md)`、`[发布记录](../validation/RELEASE-<ver>.md)` 链接均指向目标版本且不残留旧版链接；
   - 同步在 `_version_problems` 增补 `docs/seed_package.json` 的 `compatible_server_version` 与 `seed_archive_name` 校验，并令 `--post-release` 回填门禁同步运行完整 `_version_problems`，堵住「回填通过但开发入口文档停在上一版」的盲区；
   - 在 `tests/unit/test_release_records.py`（`ReleasingVersionEntryGateTest`）补充正例与多场景负例回归测试。
2. **修复 `tests/unit/test_crosscad_p5_b1_live.py` 干净源码树缺失外部夹具的 4 项 Error（`BUG-352`）**：
   - 当官方 `source.zip` 解压后的干净树环境缺少外部 CrossCAD 研究夹具文件时，4 项测试改为抛清晰的 `unittest.SkipTest` 并指明缺失路径，不再抛 `FileNotFoundError`；本机夹具存在时保留全部原有断言不变；
   - 新增自包含测试验证模拟无外部夹具时 4 项测试稳定跳过、0 Error。

## 升级提示

- 本版本为纯 Python/门禁/测试改动，无 C++ 原生变更，无需重编 `creo_worker.exe`。
- 完整验收记录见 [RELEASE-0.112.2.md](../validation/RELEASE-0.112.2.md)；全量单元测试通过。
