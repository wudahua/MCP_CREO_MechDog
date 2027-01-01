# Repository Guidelines

## 项目结构与模块职责

新业务放在 `src/creo_mechdog/`，根级 Python 入口只转发或启动 CLI。服务 stdout 仅承载 MCP 协议。原生执行器采用 C++17；模块分工与进程链见[架构](docs/development/ARCHITECTURE.md)。

`.venv/`、`build/`、`jobs/`、`models/`、根 `seed_registry.json`、`toolkit.lock` 及下文列出的本机配置与生成物不得进入源码包或发布附件。

## 运行时边界与开发准入

- **Toolkit 单通道**：通道忙碌时立即拒绝新提交（`isError=true`、`status="busy"`，携带 `blocking_job_id`/`blocking_model_id`/`blocking_operation` 与重试指引），不排队、不自动重试；已接受任务只轮询 `creo_get_job`。未新增队列前（参见 BUG-009）不要假设 FIFO 或容量保证。
- **台账与能力地图**：以 [开发入口](docs/DEVELOPMENT.md) 为流程入口、[功能能力地图](docs/CAPABILITY_MATRIX.md) 为 9 大建模域能力全景、[统一台账](docs/BACKLOG.md) 为轻量活跃待办（按功能域分组）；日常小缺陷/小改进直接记一行（不强迫建独立 `docs/work-items/<ID>.md`），仅复杂跨模块任务按需使用[工作卡模板](docs/templates/WORK_ITEM.md)。Toolkit API 查证见 [中文开发指南](docs/development/CREO_TOOLKIT_GUIDE.md) 与 `.agents/skills/creo-mechdog-dev/SKILL.md`。
- **文档规范**：历史演进与背景说明见 [GOVERNANCE_HISTORY.md](docs/development/GOVERNANCE_HISTORY.md)；文档归档与防膨胀规则见 [docs/README.md](docs/README.md)。
- **复杂自由曲面按需路由**：遇到复杂自由曲面需求（边界混合、可变截面扫描、曲面合并实体化等）时，先按需读取 `src/creo_mechdog/recipes/`（或 `creo://recipes/{topic}` / `creo_get_recipe`）对应配方，或调用 `creo_capabilities(category="surface")` 获取操作参数语法与版本边界。开发/修复曲面节点、曲面质量检查或 CrossCAD 曲面互转前，先读 [曲面开发与跨端互操作备忘](docs/development/SURFACE_INTEROP_PLAYBOOK.md)（v2.0：四端比对、PR #110 协议护栏、Creo 侧替代与 P0/P1/P2 清单、A/B 两级验收、精选 S01/S02/S03/S06 + S12 试点）。

## 本仓团队 PR 协作（DEV-151）

- 开工先用 `gh issue view 29 --repo wudahua/MCP_CREO_MechDog --comments` 读[置顶总看板](https://github.com/wudahua/MCP_CREO_MechDog/issues/29)。按最新适用的 `[TO:PYTHON]`、`[TO:NATIVE]`、`[TO:QA]`、`[TO:DOCS]` 或 `[TO:ALL]` 卡片认领，先核对已有认领与 PR，避免重复。派单、阶段进度留在看板，条目状态仍以 docs/BACKLOG.md 为准。
- 本仓团队 PR 指向 main，正文独立一行写 `Refs #29`，附卡片链接、条目、变更摘要、版本、门禁证据和未测范围。不要关闭看板。跨仓任务按目标仓库的协议关联。
- 修补前用 `gh pr view <PR号> --repo wudahua/MCP_CREO_MechDog --comments` 阅读 `[CI:NEEDS_FIX]` 和 `[CHANGES_REQUESTED]`，逐项修复并推回原分支。核对最新评论中的提交号与实际 PR HEAD。
- 维护者用 `gh pr list --repo wudahua/MCP_CREO_MechDog --label ready-for-review` 查待审。绿标只表示通过自动检查，仍须复核人工意见、实机与发布要求。收到 `[MERGED]` 或 `[MERGED & NEXT]` 后核对合入提交并刷新 origin/main，再读下一卡。详见[协作流程](docs/DEVELOPMENT.md#团队-pr-协作)。

## CrossCAD-IR 规则（AG-01，必须遵守）

1. 规范的唯一事实源是 [wudahua/CrossCAD-IR](https://github.com/wudahua/CrossCAD-IR)，本仓库不维护独立规范副本（`docs/interop/` 兼容副本除外，保留至 Creo `0.13x`）。
2. 协议标识保持小写：`crosscad-ir/1.x`、`crosscad-package/1`；项目/规范/仓库名写作 `CrossCAD-IR`。
3. 本仓库导出的任何 Layer 1 IR，写盘前必须通过 `crosscad_ir.validate()`（与本仓校验器）自检；不通过则报 GAP，不得静默输出不合格图。
4. 私有参数统一放在 `extensions.creo` 下；影响几何结果的参数必须列进 `extensions_required`，仅说明性元数据列进 `extensions_used`。
5. 改动 Layer 1 Profile 语义（字段、单位、取值、错误码）必须先在 `wudahua/CrossCAD-IR` 提 PR，不得仅在本仓单边修改；依赖以 PEP 508 git tag 直链锁定（禁止未发 PyPI 前使用无源范围写法或指向 `main`）。
6. 同一个 GAP 最多修 3 轮；同一假设失败 2 次立即换策略。
7. 实机互转验收必须产出 `crosscad-evidence/1` 证据（`verify_mode != "memory"`，LF 归一化 SHA-256），并提交至 `CrossCAD-IR/evidence/creo/`。
8. 每完成一次 CrossCAD-IR 里程碑（PR 绿通交卷 / 卡点需拍板 / 切下一阶段），**无需等待用户提醒，直接按下方异步协同规则向活跃 `collab-board` 总看板发 ≤8 行 ``### `[FROM:CREO]` `` 短卡**（中文/反引号统一用 UTF-8 文件配合 `--body-file`，实测明细放 PR 评论区），并在回复中贴出评论链接（不再给待复制转发的 QQ 文案）。

### CrossCAD-IR 异步协同（免 QQ）

- 开工先按 `collab-board` 标签动态查活跃总看板：`gh issue list --repo wudahua/CrossCAD-IR --label collab-board --state open --limit 1 --json number,title`，再跑 `gh issue view <看板号> --repo wudahua/CrossCAD-IR --comments`，仅处理最新 `[TO:CREO]` 或 `[TO:ALL]` 卡片。
- 提 PR 正文必须包含 `Refs #<看板号>`、改动摘要、门禁结果与实测版本；若改动 `trials/` 回执，分支内同步跑 `python -m crosscad_ir.cli edit-trial summary trials/ --out-md trials/SUMMARY.md`。
- 修补被打回或 CI 红叉 PR 前先读：`gh pr view <PR号> --repo wudahua/CrossCAD-IR --comments`，按 `[CI:NEEDS_FIX]` / `[CHANGES_REQUESTED]` 逐条修复后推送原分支。
- 向活跃总看板发 `[FROM:CREO]` 仅发 ≤8 行里程碑短卡（PR 绿通交卷 / 卡点需拍板 / 切下一阶段；明细放 PR 评论区），发中文/反引号内容统一用 UTF-8 文件配合 `--body-file`；看到 PR 评论区 `[MERGED]` 后再拉取最新 `origin/main` 领取下一张任务卡。

## 构建、测试与开发命令

按改动类型选择[开发命令与检查](docs/DEVELOPMENT.md#命令与检查)。

服务标识统一为 `MCP_CREO_MechDog`；Git 主检出路径随环境而异（开发机可为 `D:\my\MCP_CREO_MechDog`，其它工作站可为 `E:\Projects\MCP_CREO_MechDog`），**切勿仅凭文档里的路径字符串判断 MCP 是否加载了正确代码**——一律以 `creo_server_info` / `creo_capabilities(detail="full", section="runtime")` 实测返回的 `code_root`、`server_entry`、`python_executable` 与 `source_changed_since_startup` 为准。本机开发联调若使用独立调试项 `MCP_CREO_MechDog_dev`（或直接配置 `MCP_CREO_MechDog`），应指向 `D:\my\MCP_CREO_MechDog` 并禁用旧 C 盘副本和 test 项；不得擅自改动其他 agent 正在使用的客户端配置或会话。核查当前服务实际加载目录与入口的只读方法：1) 查看客户端 MCP 配置的 `command`/`args`/`cwd`（如 `C:\Users\Administrator\.workbuddy\mcp.json`、`C:\Users\Administrator\.codex\config.toml`）；2) 用 `Get-CimInstance Win32_Process` 查看运行中 Python MCP 进程命令行；3) 调用 MCP 工具 `creo_capabilities(detail="full", section="runtime")` 或 `creo_server_info` 核对 `code_root`、`server_entry`、`python_executable` 与 `source_changed_since_startup`。

## 代码风格、单位与测试约定

- **代码风格**：Python 4 空格缩进（`snake_case` / `PascalCase`，Ruff 配置见 `pyproject.toml`）；C++17 与 Toolkit 命名（`.clang-format`）；详见 `docs/development/CODING_STANDARD.md`。`docs/development/style-baseline.json` 仅记录历史存量，禁止新增诊断或自动重建；`docs/validation/` 历史反馈原件保持逐字节一致（已在 Ruff 排除）。
- **单位与标签**：长度 mm，角度度；特征标签以小写字母开头，仅含小写字母、数字和下划线，最多 28 字符。
- **单元测试与验收口径（DEV-140）**：`tests/unit/test_*.py`，修改校验或保护逻辑时补充回归用例；修改原生代码或建模逻辑后运行对应 `tools/test_*.py` 或 `tools/blackbox/` 公开 MCP 黑盒场景，确认 `saved_file_reloaded_and_verified=true`。**取消 WorkBuddy 人工黑盒抽检与 Creo 9/12.4 跨版本对照门槛**：本机自动化门禁（`tools/dev_check.py` + `tools/blackbox/` / Creo 10 实机）与 AI Agent 实际建新模型视觉/几何合理即可闭环结项，其他环境收到具体真实反馈再新开缺陷跟踪。

## 沟通与汇报风格（白话总结优先）

每次完成功能开发、缺陷修复、排查或整理后，回复用户必须遵循“先白话、后追溯、明边界”的三段式结构（细则见 [白话改动说明](docs/development/CREO_CHANGE_EXPLANATION.md)）：

1. **一、白话改动摘要**：默认读者熟悉软件工程但不熟悉机械/Creo 术语；按条用「**之前** → **现在** → **实测效果**」讲清改了什么、解决了什么痛点、为什么有效，首次提到必要 Creo/几何术语时顺手解释。
2. **二、主要改动文件与台账追溯**：列出关键代码/配置/测试文件及对应工作卡 ID（`BUG-xxx` / `FEAT-xxx` / `DEV-xxx`）。
3. **三、验证证据与未测范围**：明确写出源码基线（commit / dirty / 源码指纹）、实机与离线门禁结果，并诚实单列未测范围与当前是否已提交/发版。

## 提交、合入 main 与 Release（项目全局）

- 开发使用 `codex/<条目>-<主题>` 短分支，提交标题指明条目 ID 与变更。能力变化同步更新文档。
- 合入或直接提交 `main` 的代码、工程配置与门禁消费的元数据（`version.py`、`docs/releases/*.json`、`docs/seed_package.json`、`docs/seed_manifest.json` / `seed_library/seed_manifest.json`、发布说明/记录、README 当前版本段）必须同流程发布新版本 GitHub Release，守住四道硬安全门禁（版本元数据一致、种子 SHA256 与四附件、全量单测报告绑定、源码包解压 golden 冒烟，不再强制独立工作卡文件与字面主台账单元格同步）；纯叙述文档满足[文档直通](docs/development/RELEASING.md)条件的可直接提交 `main` 不发版。版本以 `version.py` 为准；准备、验收及收尾见[发布流程](docs/development/RELEASING.md)。

## 配置、许可与本机实机常设授权

- `config.json`、`client-config.json`、`native/constants.inc`（由 `tools/generate_constants.py` 生成）不得提交或进入发布包；保留第三方许可，不提交 PTC SDK/许可数据（DEV-092 `references/creo13.4.0.0-sdk/` 仅作本地查证例外，见 [GOVERNANCE_HISTORY.md](docs/development/GOVERNANCE_HISTORY.md)）。
- **本机实机常设授权（2026-11-19）**：无需逐次确认，即可新建 Toolkit 连接、启动/重启 Creo 与 nmsd、结束卡死或异常 Creo/worker 进程（先确认无残留 worker 并记录原因）、清理残留 `toolkit.lock` 与 `unknown` 保护状态、编译执行器、建模、GUI 操作及几何/保存重载验收；不得删除或改写用户模型与已发布远端产物（Git Tag / GitHub Release）。工作区主干仅保留当前正式版的发布记录与极简工作卡，历史版本卡、`0.87.0` 及以前记录均通过 Git 标签 `archive/pre-feature-ledger-v0.87.1`（更早 `archive/pre-docs-cleanup-v0.82.1`、`archive/pre-docs-cleanup-v0.60.1`）与对应 Release 追溯。
