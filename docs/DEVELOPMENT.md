# 开发入口

在[功能能力地图](CAPABILITY_MATRIX.md)查看各建模域能力边界与黑盒回归，在[轻量台账](BACKLOG.md)按功能域查看当前开放待办。仓库约束见 [AGENTS](../AGENTS.md)，当前版本见 [version.py](../version.py)。

## 准入与日常维护

1. 先核对分支与工作树。从可交付的 `main` 建开发分支；修复小问题或补能力时直接在[轻量台账](BACKLOG.md)对应功能域记一行（不强迫单建独立工作卡），仅跨模块大改动按需使用[工作卡模板](templates/WORK_ITEM.md)。
2. 行为变更与纯整理尽量分离提交；核心能力变化同步更新[功能能力地图](CAPABILITY_MATRIX.md)与[轻量台账](BACKLOG.md)。
3. 已取消 WorkBuddy 人工黑盒抽检与 Creo 9/12.4 跨版本对照要求（DEV-140）：只要自动化门禁（`dev_check.py` + `tools/blackbox` / 本机 Creo 10 实机）通过，且 AI Agent 实际建新模型视觉与几何合理即可关闭。其他 Creo 版本收到实际报错后再新开缺陷。

## 团队 PR 协作

[总看板 #29](https://github.com/wudahua/MCP_CREO_MechDog/issues/29) 只派单、认领和汇总进度。角色及读取命令见 [AGENTS](../AGENTS.md#本仓团队-pr-协作dev-151)。维护者与贡献者可直接套用以下短消息，按实际情况替换尖括号内容。

| 位置 | 消息 |
| --- | --- |
| 看板派单 | `[TO:QA] <条目> <目标> · main <SHA> · 交付 <路径> · 禁改 <范围> · 必跑 <命令与预期>` |
| 看板认领 | `<条目> <角色/执行者> 已认领，分支 codex/<条目>-<主题>` |
| PR 审阅 | `[CHANGES_REQUESTED] 必改 <文件、问题、期望> · 补验 <命令> · 可选 <建议>` |
| PR 复核 | `<修复 SHA> <逐项答复与验证链接> · 遗留 <范围>` |
| PR 交接 | `[MERGED & NEXT] <合入 SHA> · <主干检查链接> · <下一卡链接>` |

机器人在同一条评论更新当前提交的状态，点 Development checks 查看日志。缺少独立的 `Refs #29` 行或检查未通过时标 `needs-fix`。修改正文即可重新核对关联。检查未完成或草稿待提交时显示 `[CI:PENDING]`，通过后非草稿显示 `[CI:READY_FOR_REVIEW]` 并标 `ready-for-review`。关闭清除两类标签，仅合入才发 `[MERGED]`。标签不强制阻止合并，也不代替人工批准或 Release。

正文编辑、草稿切换及关闭由无写权限的 `pr-collab-event.yml` 传递事件。若事件因冲突或 Fork 审批未运行，维护者可用 `gh workflow run pr-collab-notify.yml --ref main -f pr_number=<PR号>` 按实时状态补发。通知配置在 `.github/workflows/pr-collab-notify.yml`，只读取 GitHub 元数据，使用内置令牌。当前只汇总 `checks.yml` 的 PR 运行。新增独立 CI 工作流时同步调整监听与汇总逻辑。修改通知后执行 `node --test .github/tests/pr-collab.test.cjs`，上线按[验收卡](https://github.com/wudahua/MCP_CREO_MechDog/issues/29#issuecomment-8178250500)复核。

## 架构与环境

- 查服务调用链、原生编译单元或模块职责，读[架构](development/ARCHITECTURE.md)。代码风格见[编码规范](development/CODING_STANDARD.md)。
- 查 Pro API、元素树或新增建模操作，按[Toolkit 指南](development/CREO_TOOLKIT_GUIDE.md)选择对应章节；Git 检出可使用 `$creo-mechdog-dev`。
- 开发使用 Windows x64 / Python 3.12+；原生构建另需匹配的 Creo、SDK、许可与 MSVC x64。版本支持和已测环境见[兼容矩阵](COMPATIBILITY.md)。本机 MCP 加载目录核对方法见[联调入口](../AGENTS.md#构建测试与开发命令)。

## 命令与检查

以下命令在仓库根目录用 PowerShell 执行。首次配置见[安装说明](INSTALL.md)。已有虚拟环境用 `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` 安装开发依赖；包布局变动后用 `-m pip install --no-deps -e .` 同步可编辑包。

| 改动或目的 | 命令 |
| --- | --- |
| 文档、台账 | `.\.venv\Scripts\python.exe tools\check_doc_links.py` 和 `.\.venv\Scripts\python.exe tools\check_backlog_counts.py` |
| Python / 原生源码统一检查 | `.\.venv\Scripts\python.exe tools\dev_check.py`；含语言、风格基线、离线验收与全部单测。`--skip-unit` 跳过单测，`--strict --skip-unit` 可查全部存量诊断 |
| 定位单个回归 | `.\.venv\Scripts\python.exe -m unittest tests.unit.<module>.<Case>.<test_method>`；根 `tests/` 下的历史用例用 `-m unittest discover -s tests -p test_job_query.py` |
| 单独运行全部单测 | `.\.venv\Scripts\python.exe tools\test_unit.py` 默认按模块并行（CPU 逻辑核数减 2，最少 2、最多 8），用 `-j N` / `--jobs N` 覆盖 `CREO_MCP_UNIT_JOBS`，`-j 1` 串行排查，`-v` 查看逐项结果。PR 分片支持 `--shard-index`/`--shard-count` 与 `tools\merge_unit_reports.py` 汇总核验（正式发布仍用单机完整报告）。主进程输出 `build/unit_test_report.json`；直接发现用 `-m unittest discover -s tests -v` |
| CI 范围与耗时看板 | `.\.venv\Scripts\python.exe tools\ci_change_scope.py`（保守判定 PR 检查范围，未知/CI/发布元数据默认全量）与 `tools\ci_timing_summary.py`（汇总必跑作业并输出耗时看板） |
| 统一发布与断点恢复 | `.\.venv\Scripts\python.exe tools\release_pipeline.py --version <X.Y.Z>` 与 `--resume`（9 阶段状态落盘于 `build/release-pipeline/`，严格校验提交与指纹复用报告，远端对账不覆盖） |
| 一键发版准备与回填 | `.\.venv\Scripts\python.exe tools\prepare_release.py --version <X.Y.Z> --delivery-ids <ID1,ID2> --summary "..." --commit --run-unit` 生成全部元数据并在冻结提交预跑单测；随后 `git push origin main`、`tools\release_pipeline.py --version <X.Y.Z>`（主检出直发，严格同提交同指纹复用单测）、`tools\backfill_release.py --version <X.Y.Z> --commit --push`（DEV-154，详见[发布流程](development/RELEASING.md#一键元数据与主检出直发dev-154)） |
| MCP 契约或会话 | `.\.venv\Scripts\python.exe tools\test_mcp.py --offline` 已纳入统一检查；`--legacy-entry` 测根入口，`--protocol-only` 仅测协议。默认模式等候会话就绪，`--create` 或 `--create --simple` 追加建模 |
| 原生构建、服务与建模 | `.\.venv\Scripts\python.exe bridge.py build` 编译或复用执行器；`.\.venv\Scripts\python.exe -m creo_mechdog` 启动服务。用 `.\.venv\Scripts\python.exe tools\live_tests\test_general.py` 或相应特征驱动验收 |

统一报告在 `build/development_check.json`。单元阶段默认 900 秒，可用 `--unit-timeout-seconds 1200 --work-item <ID>` 调整。超时按未通过记录。单测隔离外部进程和 Toolkit 通道，冻结源码后的统一检查覆盖全量；定向运行用于定位问题。各阶段失败不再提前退出（DEV-129）：风格回归或离线验收失败只记入阶段错误，离线验收与单测照跑并汇总进 `report["error"]`，任一阶段失败整体退出码 1，`unit_tests` 不再停在 `not_run`（`--skip-unit` 显式跳过除外）。

实机驱动的开关以各自 `--help` 为准。例如 `tools/test_surface_chain.py` 需同时传 `--live --confirm-session-usable` 才进入实机模式；`tools/test_assembly_pose.py` 编译原生辅助头的用例只提供离线证据。

## 验收与交付

| 改动 | 必要证据 |
| --- | --- |
| 文档 | `check_doc_links.py`、`check_backlog_counts.py`；涉及工具或配置时补对应回归 |
| Python 校验/调度/保护 | `dev_check.py` 统一检查及专项回归；外部进程/会话行为另取实机证据 |
| C++/建模/黑盒 | 匹配 SDK 构建、`tools/blackbox` 公开 MCP 黑盒或对应实机脚本、几何断言与 `saved_file_reloaded_and_verified=true` |
| 合入 main | 未发布新版本、版本元数据、四道发布硬门禁（元数据/种子/全量单测报告/解压 golden 冒烟）与远端 SHA256 核对 |

原生成功须任务成功、特征有效、几何断言通过且 `saved_file_reloaded_and_verified=true`。拒绝、超时、unknown、编译通过均不能代替建模成功。

发布步骤和附件核对见[发布流程](development/RELEASING.md)。历史版本按[版本说明](release-notes/)或 Git 标签 `archive/pre-feature-ledger-v0.87.1` 查询。

<a id="workbuddy-测试约定"></a>

> 注（DEV-140，2026-12-17）：原“WorkBuddy 人工黑盒 + Creo 9/12.4 跨版本对照”前置验收要求已正式废止，本锚点仅作历史兼容保留。
