# 文档目录与维护规范

## 1. 核心入口文档（常青维护）

| 文档 | 用途 |
| :--- | :--- |
| [DEVELOPMENT.md](DEVELOPMENT.md) | 开发者入口与当前开发边界 |
| [CAPABILITY_MATRIX.md](CAPABILITY_MATRIX.md) | 按 9 大功能域整理的能力全景、已知边界与黑盒回归映射 |
| [BACKLOG.md](BACKLOG.md) / [BACKLOG_COMPLETED.md](BACKLOG_COMPLETED.md) | 按功能域维护的轻量待办台账 / 已完成台账归档 |
| [INSTALL.md](INSTALL.md) | 安装、环境配置与构建说明 |
| [COMPATIBILITY.md](COMPATIBILITY.md) | Creo 版本与 Toolkit SDK 兼容边界 |
| [REFERENCE_SYNTAX.md](REFERENCE_SYNTAX.md) | 建模计划、选择器与参考语法 |
| [SEED_LIBRARY.md](SEED_LIBRARY.md) | 种子库模板与使用说明 |
| [development/RELEASING.md](development/RELEASING.md) | 分支、版本与 GitHub Release 发布流程 |
| [development/GOVERNANCE_HISTORY.md](development/GOVERNANCE_HISTORY.md) | 治理规则演进与历史例外记录 |
| [development/SURFACE_INTEROP_PLAYBOOK.md](development/SURFACE_INTEROP_PLAYBOOK.md) | 曲面开发与跨端互操作备忘（v2.0：四端比对、PR #110 协议护栏、Creo 替代与 P0/P1/P2 清单、A/B 两级验收、精选试点） |

## 2. 专题与门禁相关目录（受发布/单测门禁约束，勿随意改名或移动）

- `release-notes/RELEASE_NOTES_<version>.md`、`releases/<version>.json`、`validation/RELEASE-<version>.md`、`development/RELEASE-POSTCHECK-2026-11-07.md`：由 `creo_mechdog.release_integrity` 与 `tests/unit/test_release_records.py` 校验四道发布硬门禁。工作区主干仅保留当前正式版的发布记录与发布后核对段落，更早版本随裁剪归档至 Git 标签。
- `validation/`：仅保留当前正式版的发布与实机验证记录；受 `pyproject.toml` Ruff 排除保护。
- `work-items/`：仅按需保留复杂跨模块条目工作卡；日常小问题直接记入 `BACKLOG.md` 功能域表格，不再强迫建卡。

## 3. 历史版本与归档查阅

- 截至 `v0.95.0` 及以前的历史发布说明、交付快照、验收记录与已结项工作卡已从工作区主干滚动裁剪，完整历史原件永久保存在 Git 标签 `archive/pre-docs-cleanup-v0.96.1`（更早保留在 `archive/pre-feature-ledger-v0.87.1`、`archive/pre-docs-cleanup-v0.82.1` 与 `archive/pre-docs-cleanup-v0.60.1`）及对应 GitHub Release。

## 4. 防膨胀准入规范（后续开发遵守）

1. **过程草稿不入主干**：临时排查笔记、AI 执行计划草稿放本地 scratch 目录，不随 PR 合入 `main`。
2. **变更优先更新现有文档**：新增功能/修复直接更新对应核心文档或工作卡，避免为单次小改动在 `docs/` 根目录新建平级 `.md` 文件。
3. **控制验证产物入库体积**：单次实机测试的大体积原始 JSON/日志（建议 > 100 KB）不直接提交到 `docs/validation/`，仅提交结构化摘要、关键断言与校验指纹。
4. **按次版本线滚动裁剪**：跨次版本升级（如 `0.60.x` → `0.61.x`）并完成发布后，可在确认 Git Tag / Release 归档无误后裁剪工作区更早版本线的历史记录，保持主干与 `source.zip` 轻量。
5. **工作卡与台账行**：工作卡首页保留 `分类：`、目标版本、当前结论与余项（发布门禁读取首页状态）；按日期追加的实机流水在条目收口或明显膨胀时压缩为摘要，并以提交号指向 Git 历史中的原文。台账第五列只写下一步与依赖，实测数值和作业号不写入台账行。卡内按模板写的问题、范围、验收标准与修复内容保留，按日期追加的验收/证据/黑盒记录与“原始登记与历史过程”章节收口时归档。
