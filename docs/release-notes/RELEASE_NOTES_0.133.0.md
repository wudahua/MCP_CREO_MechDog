# MCP_CREO_MechDog 0.133.0

上一版本：0.132.0（提交 `616f1de0cc7df4c615d69faabaf67e1ef528dc7f`）。本版 **0.133.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `DEV-154`。

- 主检出直发与打包隔离：local_provenance 的 dirty 与 dev_check 风格检查只统计 Git 受控文件（未追踪本地笔记不再阻塞冻结或触发风格误报）；release_pipeline Stage 6 改用 package.py tracked-only，未追踪文件不进入源码包；Stage 7 不再重复执行 package.py 已跑过的解压冒烟。
- 秒级解释器预检与并行风格检查：Stage 2 在剥离 PYTHONPATH 的干净子进程核验 creo_mechdog 与 bridge 来自当前检出，editable 指向错误时 1 秒内失败；4 个只读文档门禁并发执行；collect_styles 并发跑 Ruff 与 clang-format，实测 7.3s 降至 1.73s。
- 一键准备与一键回填：新增 tools/prepare_release.py（自动生成并校验全部发版元数据、归档台账重算计数、仅提交生成文件，支持 run-unit 在冻结提交预生成全量单测报告供流水线严格复用）与 tools/backfill_release.py（独立核对远端 tag/API digest/四附件并重跑下载核验，回填三份文件、跑 post-release 门禁、提交推送并支持 UTF-8 body-file 短卡回读比对）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.133.0.md)。
