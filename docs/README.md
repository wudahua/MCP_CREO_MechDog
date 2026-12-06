# 文档目录与维护规范

## 1. 核心入口文档（常青维护）

| 文档 | 用途 |
| :--- | :--- |
| [DEVELOPMENT.md](DEVELOPMENT.md) | 开发者入口与当前开发边界 |
| [BACKLOG.md](BACKLOG.md) / [BACKLOG_COMPLETED.md](BACKLOG_COMPLETED.md) | 唯一活跃工作台账 / 已完成台账归档 |
| [INSTALL.md](INSTALL.md) | 安装、环境配置与构建说明 |
| [COMPATIBILITY.md](COMPATIBILITY.md) | Creo 版本与 Toolkit SDK 兼容边界 |
| [REFERENCE_SYNTAX.md](REFERENCE_SYNTAX.md) | 建模计划、选择器与参考语法 |
| [SEED_LIBRARY.md](SEED_LIBRARY.md) | 种子库模板与使用说明 |
| [development/RELEASING.md](development/RELEASING.md) | 分支、版本与 GitHub Release 发布流程 |
| [development/GOVERNANCE_HISTORY.md](development/GOVERNANCE_HISTORY.md) | 治理规则演进与历史例外记录 |
| [development/OPTIMIZATION_PLAN.md](development/OPTIMIZATION_PLAN.md) | 后续工程优化路线图与阶段进度追踪表 |

## 2. 专题与门禁相关目录（受发布/单测门禁约束，勿随意改名或移动）

- `release-notes/RELEASE_NOTES_<version>.md`、`releases/<version>.json`、`validation/RELEASE-<version>.md`、`development/RELEASE-POSTCHECK-2026-11-07.md`：由 `creo_mechdog.release_integrity` 与 `tests/unit/test_release_records.py` 强制校验。工作区主干仅保留当前次版本线（如 `0.60.x`）的发布记录、发布说明、交付快照与发布后核对段落。
- `validation/`：仅保留当前次版本线的发布与实机验证记录；受 `pyproject.toml` Ruff 排除保护。
- `work-items/`：活跃条目工作卡（与 `BACKLOG.md` 状态同步）。

## 3. 历史版本与归档查阅

- 更早版本（`v0.59.0` 及以前）的 `docs/archive/`、历史验证原件、早期 `RELEASE_NOTES_*.md`、`releases/*.json` 与发布后核对段落已从工作区主干移出，不再随源码包重复分发。
- 完整历史原件永久保留在 Git 标签 `archive/pre-docs-cleanup-v0.60.1` 以及各版本对应的 Git Tag / GitHub Release。

## 4. 防膨胀准入规范（后续开发遵守）

1. **过程草稿不入主干**：临时排查笔记、AI 执行计划草稿放本地 scratch 目录，不随 PR 合入 `main`。
2. **变更优先更新现有文档**：新增功能/修复直接更新对应核心文档或工作卡，避免为单次小改动在 `docs/` 根目录新建平级 `.md` 文件。
3. **控制验证产物入库体积**：单次实机测试的大体积原始 JSON/日志（建议 > 100 KB）不直接提交到 `docs/validation/`，仅提交结构化摘要、关键断言与校验指纹。
4. **按次版本线滚动裁剪**：跨次版本升级（如 `0.60.x` → `0.61.x`）并完成发布后，可在确认 Git Tag / Release 归档无误后裁剪工作区更早版本线的历史记录，保持主干与 `source.zip` 轻量。
