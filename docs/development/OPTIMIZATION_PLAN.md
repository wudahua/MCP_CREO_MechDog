# MCP_CREO_MechDog 后续优化计划与进度追踪表

> **基线版本**：`v0.61.0`（`main` @ `512b2926`，2026-12-06）  
> **使用方式**：每完成一项，将 `[ ]` 改为 `[x]` 并在底部「进度日志」记录日期与对应 commit / 证据。涉及代码或门禁元数据的阶段合入 `main` 时，按 [RELEASING.md](RELEASING.md) 走发版或文档直通流程。

---

## 总览进度

| 阶段 | 主题 | 进度 | 风险等级 | 预计收益 | 当前状态 |
| :--- | :--- | :---: | :---: | :--- | :---: |
| **Phase 1** | 仓库与本地环境快清理 | 4 / 4 | 低 | 回收碎片 & 本地空间、清除遗留分支、建安全清理工具 | **已随 v0.61.1 发版** |
| **Phase 2** | 目录结构与发布包再瘦身 | 3 / 3 | 中低 | `tools/` 清爽化、`docs/` & 源码包进一步瘦身 | **已随 v0.61.1 发版** |
| **Phase 3** | 核心超长文件拆分与编译提速 | 4 / 4 | 中 | 降低 AI/人工上下文负担、加速 C++ 增量编译 | **已随 v0.61.1 发版** |
| **Phase 4** | 高优 P1 稳定性修复与补测 | 2 / 4 | 中 | 解决会话 `-11` / 草图挂起 / 切除误报等核心痛点 | **T4.1/T4.2 已随 v0.61.1 发版；T4.3（待反馈方复现）与 T4.4（缺 Creo 9/12.4 与 FEAT-125 黑盒）外部阻塞未关** |

---

## Phase 1：仓库与本地环境快清理（已完成）

- [x] **T1.1 处置遗留分支 `codex/bug-243-nested-link-gate`**
  - **执行结果**：已将 `d72e49b7`（`BUG-243: check nested link labels in the release record gate`）cherry-pick 至 `codex/dev-117-phase1-cleanup`（`df08afff`），`test_release_records.py` 44/44 通过，并删除本地旧分支 `codex/bug-243-nested-link-gate`（远端旧分支待合入 `main` 后按需删除）。

- [x] **T1.2 清理 `.git` 碎片与垃圾对象**
  - **执行结果**：执行 `git gc --prune=now`，松散对象 2,393 个（23.64 MiB）与 1 个异常临时对象（48.95 KiB）全部回收，pack 对象从 55.91 MiB 压缩至 **25.74 MiB**（`count: 0`、`packs: 1`、`garbage: 0`）。

- [x] **T1.3 清理 `build/` 历史临时测试产物**
  - **执行结果**：通过 `tools/cleanup_local_artifacts.py --clean-build --apply` 安全移除 13 项历史测试目录/临时报告与已上传的 `release-0.61.0/`（释放 **15.99 MB**），运行时必需的 `creo_worker.exe`、`creo_blend_*.dll`、`constants.json`、`source.sha256`、`unit_test_*.json`、`worker.obj` 全部保留完好。

- [x] **T1.4 盘点 `models/`（1.09 GB）并新增安全清理脚本**
  - **执行结果**：新增 `tools/cleanup_local_artifacts.py` 与 `tests/unit/test_cleanup_local_artifacts.py`（默认 `--dry-run`，硬性保护 `protected_named` 用户/业务模型）。盘点结果：总计 1,462 目录（1,093.22 MB），其中 **900 个具名模型（847.31 MB，含 `frigate`、`txt_monitor_stand_asm`、`hexapod_final_asm` 等）受保护绝不删除**，**562 个自动化/匿名测试模型（245.91 MB）** 可随时执行 `.venv\Scripts\python.exe tools\cleanup_local_artifacts.py --clean-models --apply` 一键安全清理。

---

## Phase 2：目录结构与发布包再瘦身

- [x] **T2.1 整理 `tools/` 下 195 个 `test_*.py` 实机脚本**
  - **现状**：`tools/` 根目录有 241 个 `.py`（其中 195 个为 `test_*.py`），在 `0.61.0` 源码包中占 4.10 MB（超过 `src/` 的 2.81 MB）。
  - **动作**：将历史实机脚本归拢到 `tools/live_tests/`（或按版本归档早期一次性脚本），让 `tools/` 根目录只保留构建、检查、打包与发版工具。
  - **验收**：所有文档/脚本引用同步更新，`dev_check.py` 与 `check_doc_links.py` 零报错。
  - **执行结果（2026-12-07，DEV-120）**：以「被 `tests/`、`src/`、门禁脚本或留守脚本引用」为保留判据做引用闭包，195 个脚本中 127 个迁入 `tools/live_tests/`，68 个门禁/契约驱动留在 `tools/` 根目录。同步把迁移脚本的 `ROOT` 从 `parents[1]` 修正为 `parents[2]`，改写仓内模块导入、路径字符串与文档引用；`pyproject.toml` 增加 `tools/live_tests/*.py` 的 E402 豁免。全量单测 5,158 项通过，`ruff check`/`format --check` 与 `check_doc_links.py` 均通过。

- [x] **T2.2 归档 `0.60.0` 之前已完结的 `docs/work-items/`**
  - **现状**：`docs/work-items/` 共 353 个文件 / 2.55 MB，占整个 `docs/` 体积的 74%。
  - **动作**：沿用 [DEV-116](../work-items/DEV-116.md) 的 Git tag 归档方案，将早于 `0.60.0` 且已关闭的历史工作卡迁出主干，仅保留当前活跃与 `0.60.x+` 工作卡。
  - **验收**：`check_backlog_counts.py`、`check_doc_links.py`、`check_release_records.py` 全部通过。
  - **执行结果（2026-12-07，DEV-120）**：核对后实际有 357 个文件，其中 345 个仍被 `BACKLOG.md` 活跃表引用，不是「已关闭」。仅 12 个真正已关闭或无引用（BUG-077/BUG-080/BUG-111/BUG-133/BUG-175/DEV-052/DEV-065/DEV-075/DEV-079/FEAT-056 与两份 DEV-053 交接稿）。已在 `a63094a7` 打标签 `archive/pre-workitems-cleanup-v0.61.0` 后迁出这 12 个文件，活跃文档中的链接转为纯文本；其余活跃卡保留不改。

- [x] **T2.3 清理无引用旧 `docs/validation_*.json`**
  - **现状**：`docs/validation_install_fix.json` 已零引用；另有 9 个 `0.2.x` 时期的 `validation_*.json` 仅被旧摘要脚本或 `server.py` 部分引用。
  - **动作**：删除零引用的 `validation_install_fix.json`，核查其余 9 个文件是否可并入历史归档并同步清理冗余引用。
  - **验收**：全量单元测试与文档链接检查通过。
  - **执行结果（2026-12-07，DEV-120）**：复核查证只有 `validation_install_fix.json` 零引用并已删除；其余 9 个仍被 `capabilities.py` 或活跃文档（`COMPATIBILITY.md`、`LOFT_SEED.md`、`SEED_LIBRARY.md` 等）引用，保留不动。

---

## Phase 3：核心超长文件拆分与编译提速（工程提效）

- [x] **T3.1 拆分 `native/generic.cpp`（13,017 行）与 `native/advanced.cpp`（4,121 行）并支持增量编译（已完成）**
  - **现状**：当前单编译单元编出 50.5 MB `build/worker.obj`，改一行 C++ 需全量重编。
  - **动作**：按建模域（草图 / 实体特征 / 钣金 / 曲面 / 装配 / 查询）拆为独立 `.cpp` 翻译单元，改造 `bridge.build_native()` 支持按文件增量编译（原计划中的 `tools/build_native.py` 不存在）。
  - **进展**：`worker.cpp` / `geometry.cpp` / `generic.cpp` / `drawing.cpp` 已拆为四个独立 TU，新增 `native/pch.h`、`native/pch.cpp` 与 `native/worker_core.h`，按 TU 依赖闭包 + PCH/编译器/SDK 签名做变更集编译；P3 首刀将 `surface_loft.cpp` 拆为第五个 TU（共享声明集中在新增 `native/generic_api.h`），改该文件仅重编 surface_loft + worker，实测约 4.0 s（全量基线 11.64 s）；全部实现 `.cpp` 已独立成 TU，`native/` 内已无任何 `.cpp` 文本包含，`check_native_layout.py` 报告 46 个 worker TU、`generic.cpp` 318 行、最大 TU `generic_sketch.cpp` 1,990 行、`problems=[]`。
  - **验收**：全量与增量编译均通过，单测 + 核心实机回归（含 `test_bug246_feat125_live.py`）全过，单文件改动的重编耗时显著下降。
  - **验收结果（2026-12-07）**：强制失效聚合缓存后全量编译 17.13 s；给 `native/surface_loft.cpp` 追加一行注释后仅重编 surface_loft + worker，5.42 s（降低约 68%）；恢复注释后再编 5.08 s，工作树无残留。`tools/live_tests/test_bug246_feat125_live.py` 在 Creo 10、worker 经 Explorer 启动下 4/4 通过且 `saved_file_reloaded_and_verified=true`（法兰 `X=-24.405`、`dry_run` 零污染、异形壁 +1000 mm³、`edge_filter` 命中 1 条边）。

- [x] **T3.2 拆分 `src/creo_mechdog/schema.py`（4,851 行）**
  - **现状**：所有操作的参数 Schema 集中在单文件，修改和阅读成本高。
  - **动作**：按工具域拆为 `src/creo_mechdog/schemas/` 子包，`schema.py` 保留聚合导出以保证外部导入 100% 兼容。
  - **进展**：2026-12-07 分批把 `schema.py` 按域迁入 `schemas/`：`entities`（实体联合与圆弧审计 helper）、`sketch`（`SketchOp`/`SketchGeometryOp`、翼型、焊接与重座文案）、`pattern`（轴向/线性/尺寸阵列、镜像、特征组与重排）、`solid`（拉伸/旋转/孔/圆角/倒角/扫描/放样/拔模/布尔/筋）、`datum_shell`（基准面/轴/坐标系/点与抽壳）、`attributes`（尺寸值/尺寸/草图尺寸/参数/关系）、`transform`（旋转矩阵、装配位姿、几何变换）、`sheetmetal_ops`（钣金壁/法兰/折弯/撕裂/展开）、`assembly`（装配约束与组件增删）、`surface`（填充/加厚/偏移/实体化）、`recolor`（外观族与重着色）、`feature_ops`（特征状态与通用特征）、`assertions`、`export_import`、`drawing`、`query`。`schema.py` 5,357→805 行，仅保留 `Operation`/`OPERATIONS`/`dump_plan_operations`/`validate_operations` 与全部兼容再导出；`pyproject` packages 与 `server._SOURCE_NAMES` 已同步，每步 MCP 契约快照（120 个工具的名称/顺序/描述/入参 schema 与 `OPERATIONS` JSON schema）逐字节一致。`server.py`/`operation_results.py`/`reconciliation.py`/`generic_bridge.py`/`bridge.py` 的拆分已分别由 T3.3/T3.4 与 DEV-119 完成；解压源码树验证见下。
  - **验收**：全量单元测试（5,145+ 用例）通过，无循环导入。
  - **验收结果（2026-12-07）**：用 `git archive HEAD` 叠加当前未提交修改，导出无 `.git`、无 `config.json` 的独立源码树；独立 venv（Python 3.12.10）`pip install -e` 后运行 `tools/test_unit.py`：**5,157 项、0 失败、0 错误、24 跳过**（351.2 s），无循环导入。

- [x] **T3.3 拆分 `src/creo_mechdog/server.py`（4,602 行）**
  - **现状**：MCP 工具声明、参数转发、回执组装高度耦合在单文件。
  - **动作**：按领域拆分工具处理器模块，`server.py` 仅保留服务入口与注册表装配。
  - **进展**：2026-12-07 第一批（保守）把能力快照装配 `_capabilities_payload` 与 `_support_status` 迁入 `server_parts/capabilities.py`（198 行）；第二批把 121 个 `@mcp.tool` 处理函数按连续域迁入 `server_parts/tools_*.py`（15 个模块），`READ`/`CREATE`/`NETWORK_READ`/`Hole` 迁入 `server_parts/base.py`，`server_parts/registry.py` 按原声明顺序拼接工具。`server.py` 5,039→392 行，只保留服务入口、`invoke`、`_SOURCE_NAMES`、集中注册循环与 `main`；`mcp.list_tools()` 的 120 个工具名称/顺序/描述/入参 schema 快照逐字节一致。`families`/`VERSION`/`updates`/`_CODE_ROOT`/`_source_fingerprints`/`REGISTERED_OPERATIONS`/`callback_setup_status`/`invoke` 等被 `patch.object(server, ...)` 覆盖的名字在工具体内经 facade 取属性。`bridge.py` DI 已由 [DEV-119](../work-items/DEV-119.md) 完成；解压源码树验证见 T3.2。
  - **验收**：全量单元测试 + `creo_capabilities` / MCP 工具列表快照与拆分前完全一致。
  - **验收结果（2026-12-07）**：解压源码树 + 独立 venv 全量单测 5,157 项通过（同 T3.2 证据）；拆分各步的 120 个工具名称/顺序/描述/入参 schema 快照均逐字节一致。

- [x] **T3.4 评估并按需拆分其余 2,000+ 行核心模块**
  - **对象**：`generic_bridge.py`（3,171 行）、`bridge.py`（3,318 行）、`reconciliation.py`（2,581 行）、`operation_results.py`（2,583 行）、`capabilities.py`（2,121 行）。
  - **动作**：优先随业务改动顺手拆分，避免无收益的大规模纯搬家。
  - **进展**：2026-12-07 已拆 `operation_results.py`（→`results/`：limits/status/errors/annotations，约 340 行 facade）、`reconciliation.py`（→`reconciliation_parts/`：model/state/actions/recovery/apply，约 190 行 facade）、`generic_bridge.py`（→`generic_parts/`：batch/panel/preflight，约 2,520 行 facade）。测试对 `reconciliation.process_identity`/`boot_info`/`_deployment`/`_native`/`_pending_job_status` 与 `generic_bridge._terminate_process_tree` 的 `patch` 已改为经 facade 取属性，保持生效。
  - **状态**：`server.py` 已由 [DEV-119](../work-items/DEV-119.md) 完成工具实现与注册表拆分（5,039→392 行，`patch` 目标经 facade 取属性）；`bridge.py`（3,318→248 行）与 `capabilities.py`（2,174→1,001 行）已完成依赖注入边界与功能域拆分：`bridge_parts/` 含 `channel`、`json_io`、`observations`、`jobs_view`、`job_compact`、`environment`、`process_launch`、`session_probe`、`callback_status`、`native_build`、`job_submit`、`model_spec`、`win32_file_api`、`cli`；`capabilities_parts/` 含 `data` 与 `families_service/modeling/surface/assembly`，`families()` 按原顺序聚合且输出逐字节一致。`bridge.py` 仅剩模块级可变状态、常量再导出、`runtime()` 快照依赖的模块属性与统一的 `_expose()` 绑定表（组合根在 `bridge_runtime`，服务入口在 `bridge_parts/cli`）。
  - **验收**：每次拆分保持对应模块单测全绿。
  - **验收结果（2026-12-07）**：解压源码树 + 独立 venv 全量单测 5,157 项通过（同 T3.2 证据）；`results/`、`reconciliation_parts/`、`generic_parts/`、`bridge_parts/`、`capabilities_parts/` 在无 `.git` 源码树中均可正常导入并保持原 facade 行为。

---

## Phase 4：高优 P1 稳定性缺陷修复与补测（可与上面穿插）

- [x] **T4.1 修复 [BUG-214](../work-items/BUG-214.md)：Creo 会话连接 `-11` 明确提示重启 Creo**
  - **目标**：会话拒绝连接（`-11`）时给出清晰的“需重启 Creo 会话”恢复指引，替代模糊的 `recheck_required`。
  - **执行结果（2026-12-07）**：`TOOLKIT_HINTS[-11]` 给出 `PRO_TK_COMM_ERROR` 与重启指引；`note_native_outcome` 对 -11 记录 `session_refused_connection` 并附重启文案；`require_ready` 的 -11 分支不再建议原会话重试。新增 3 项单测，相关提示/会话状态测试全部通过。
  - **实机破坏复测（2026-12-07，用户授权）**：依次尝试结束 `nmsd`、启动早期探测、启动期打断、冻结 `xtop`、`WM_CLOSE`、无效 license、无 PSF 启动、强杀 `xtop` 等，结果只会得到 `-4` 或 `probe_timeout`，未产生 `-11`；重启后手工以 `build` 为工作目录启动，`connected=true / toolkit_code=0 / release_numeric=42`。
  - **面板三连实机验收（2026-12-07）**：用 `config.pro` 注入 `protkdat`（`delay_start false`）让面板回调随 Creo 启动自动加载，`creo_callback_status` 为 `ready / live_identity_verified`；`tools/test_surface_loft.py --live --confirm-session-usable --creation-route resident_panel` 连续三轮，每轮 5 作业全部 `succeeded`、23/23 断言通过、`saved_file_reloaded_and_verified=true`（800/400/400 mm²、加厚 1600 mm³），三轮均未出现 `-11`。本沙箱内作业 worker 需 `creo_worker_launch=direct` 才能看到通道（测试环境差异，已恢复默认）。细节见 [BUG-214](../work-items/BUG-214.md#2026-12-07-面板三连实机验收-11-未复现)。

- [x] **T4.2 修复 [BUG-220](../work-items/BUG-220.md)：多圆弧草图偏差拒收后 `sketch` 阶段挂起 175+ s**
  - **目标**：排查 `GEOMETRY_DEVIATION_REJECTED` 后的清理/返回链与非正交圆弧 `snap_endpoints` 偏移，确保拒收后秒级干净退出。
  - **执行结果（2026-12-07）**：`generic_sketch.cpp` 三个失败分支不再以 `feature_committed` 跳过清理，只要本次尝试创建了特征（`f.id > 0`）就删除并再生，避免已提交但被拒收的特征残留。新增原生源码守卫单测，增量编译通过。另用四组 1e-9 强制容差轮廓实机探针（job `0ae8be77…`/`f523b080…`/`9016df9f…`/`68f11460…`）验证求解/焊接后的目标与实测一致（样条偏差仅 `3.55e-15`），未触达拒收分支，模型均约 8.2 s 完成且后续操作正常；原 82 mm 拒收现场仍需 A44 原始轮廓。
  - **同型拒收真实复现与二次修复（2026-12-07）**：槽形 `r=5.025` + `autodim` + `geometry_tolerance_mm=0.001` 稳定触发 `GEOMETRY_DEVIATION_REJECTED max=0.005`。首轮 job `5abe72f4…` 拒收后日志静止、worker 空闲 20 分钟，直到 600 s 看门狗才结束——根因是正常路径已 `ProSelectionFree` 支持选择但未置空，catch 再次释放同一句柄导致 Toolkit 二次释放永久阻塞，上一轮的特征删除回滚根本未执行到。修复为释放后置空、catch 仅在仍持有时释放。重编后 job `50918d46…` 在 **28.58 s** 内 `failed`，同标签 `sk_rej` 的普通草图+拉伸 job `b25d7e8d…` 在 **9.19 s** 内成功、revision 2，验收标准满足。

- [ ] **T4.3 修复 [BUG-217](../work-items/BUG-217.md)：远距起切 `extrude(mode="cut")` 误报 `no_material_removed`**
  - **目标**：抽特征树复现多轮廓/放样体远距切除场景，修复误判或补齐显式诊断。
  - **执行结果（2026-12-07）**：两份夹具的**全新副本**都未复现远切失败：`test_bug216_218` 副本 `offset=-200, depth=182.22` 成功（job `91f1253e…`），原报告模型 `qd_p01_body` 副本 `offset=-254, depth=236.22` 也成功（job `fa872d46…`，revision 2）。只有“先近切再远切”时远切报 `removed=0`，原因是两区间共享的 `x∈[-38.2,-17.78]` 材料已被近切移除。已补“前序切割可能已移除该区间”的失败建议，并把 BUG-217 转入“待复现/待核实”；待反馈方用全新模型与原始 8 条栅缝轮廓单切复现后再决定是否继续排查。
- **新增提示实机验证（2026-12-07）**：在 `qd_p01_body` 独立副本上重复同一切割，第一次成功（job `7a8380de…`），第二次 `removed=0.0` 失败（job `59a4777a…`），失败消息与 `cut_geometry_context.suggestions` 均包含“前序切割可能已移除该区间”的新提示，证明诊断在真实回执中生效。

- [ ] **T4.4 补齐 `v0.61.0` 未测范围验收**
  - **清单**：独立解压 `MCP_CREO_MechDog-0.61.0-source.zip` 跑全量单测；Creo 9 / Creo 12.4 实机回归；WorkBuddy 黑盒验收 [BUG-246](../work-items/BUG-246.md) / [FEAT-125](../work-items/FEAT-125.md)。
  - **执行结果（2026-12-07）**：用 `git archive HEAD` 导出无 `.git` 的独立源码树，在独立 venv 中 `pip install -e .` 后运行 `tools/test_unit.py`：**5,154 项、0 失败、0 错误、24 跳过、`success=true`**（Git 不可用导致的跳过与 DEV-075 口径一致）。该轮同时暴露并修复原生布局门禁把生成的 `native/constants.inc` 当作缺失头文件的问题（提交 `f9bf39c1`）。
  - **真实发布包复验（2026-12-07）**：从 GitHub Release `v0.61.0` 下载 `MCP_CREO_MechDog-0.61.0-source.zip`（6,428,549 B），SHA256 `fc88f2a718305d8e503d4c6f3f049019c8a7bb382c2f6ad0727bef9f7513a1c4` 与随附 `.sha256` 一致；包内 1,346 项、单顶层目录，未含 `config.json`、`client-config.json`、`native/constants.inc`、`seed_registry.json`、`toolkit.lock`、`.venv`、`build`、`jobs`、`models`、`.git`。解压到 `build/release0610_tree` 后在独立 venv（Python 3.12.10）中 `pip install --no-deps --no-build-isolation -e .` 并运行 `tools/test_unit.py`：**5,134 项、0 失败、0 错误、24 跳过、exit 0**（321 s，日志 `build/release0610_unit.log`）。
  - **WorkBuddy 黑盒（BUG-246，2026-12-07）**：Creo 10 / 0.61.0 / WorkBuddy 5.12.3，作业 `96e2d2b4…`、`26029847…`、`7fc9d38d…`、`2b018de5…`：`arc_degenerate`、`arc_degenerate_fallback`、`arc_direction_resolved` 均在真实 `creo_create_sketch` 回执中出现；开放轮廓在 `creo_extrude` 失败消息中给出 `Nearest open ends` 与 0.5 mm 缺口。黑盒同时暴露并修复 `creo_create_sketch` 用 `model_dump()` 丢失 `three_points`/`sweep_deg`/`fallback_to_line` 的缺口（`to_plan_payload` + 2 项回归单测）。细节见 [BUG-246](../work-items/BUG-246.md)。
  - **仍受阻**：Creo 9 / 12.4 未安装（本机仅 `D:\Program Files\PTC\Creo 10.0.0.0`）；[FEAT-125](../work-items/FEAT-125.md) 钣金/edge_filter 的 WorkBuddy 黑盒尚未执行。WorkBuddy 宿主下 `direct` 因沙箱无法访问 Toolkit IPC（`-4`）、`desktop` 需宿主具备 `PTC_D_LICENSE_FILE`，本轮以临时 `desktop` + venv `sitecustomize` 完成验收后已恢复本地配置。
  - **移交准备（2026-12-07）**：两张验收卡已各附一段可直接粘贴的 WorkBuddy 黑盒提示词，覆盖近共线圆弧降级/开放端点/`dir` 诊断/会话统计，以及钣金法兰 `bend_outside`、折弯 `dry_run`、异形壁板与圆弧边批量倒圆；提示词只给 MCP 场景、输入、预期回执与报告要求，不读源码、不跑本地脚本。

---

## 进度日志

| 日期 | 任务编号 | 变更摘要 | 关联 Commit / 证据 | 状态 |
| :--- | :---: | :--- | :--- | :---: |
| 2026-12-06 | 初始化 | 基于 `v0.61.0` 全仓体检生成优化计划表 | `main` @ `512b2926` | 已建档 |
| 2026-12-06 | T1.1 | cherry-pick `BUG-243`（嵌套链接门禁）并清理本地旧分支 | `df08afff`（`test_release_records` 44/44） | 已完成 |
| 2026-12-06 | T1.2 | `git gc --prune=now` 回收 2,393 松散对象 + 1 垃圾对象，`.git` 对象压至 25.74 MiB | 本地验证 `count: 0, garbage: 0` | 已完成 |
| 2026-12-06 | T1.3–T1.4 | 新增 `tools/cleanup_local_artifacts.py` + 单测，清理 `build/` 13 项（15.99 MB），盘点 `models/` 保护 900 具名模型 | `DEV-117`（`codex/dev-117-phase1-cleanup`） | 已完成 |
| 2026-12-07 | T2.1 | 127 个未被单测/门禁引用的历史实机脚本迁入 `tools/live_tests/`，68 个门禁/契约驱动留在 `tools/`；同步修正 `ROOT` 与全部仓内引用 | `DEV-120`；单测 5,158 项 0 失败 0 错误 14 跳过 | 已完成 |
| 2026-12-07 | T2.2 | 复核 357 个工作卡仅 12 个真正已关闭，打标签 `archive/pre-workitems-cleanup-v0.61.0` 后迁出并转链接为纯文本 | `DEV-120`；`check_doc_links` 1,661 链接 0 断链 | 已完成 |
| 2026-12-07 | T2.3 | 删除零引用 `docs/validation_install_fix.json`；其余 9 个仍被 `capabilities.py`/活跃文档引用，保留 | `DEV-120`；全量单测通过 | 已完成 |
| 2026-12-07 | T4.1 | -11 显式给出“会话拒绝连接，需重启 Creo”，作业回执改记 `session_refused_connection` | `BUG-214`；3 项新增单测，相关测试全通过 | 已修复待验收 |
| 2026-12-07 | T4.1 复测 | 用户授权破坏会话：结束 `nmsd`、启动期打断、冻结 `xtop`、`WM_CLOSE`、无效 license/无 PSF、强杀 `xtop` 等均只得到 `-4`/`probe_timeout`，未产生 `-11`；重启后 `connected=true / 0 / release 42` | `BUG-214` 实机破坏表 | 未复现 |
| 2026-12-07 | T4.1 验收 | 配置注入自动加载面板回调后，`resident_panel` 三连连续三轮 5 作业全 succeeded、23/23 断言、保存重载 true，未再现 -11 | `BUG-214`；run `20261207-202445-c150c4`、`20261207-202731-2886c0`、`20261207-203015-5e22cc` | 已验收（-11 现场除外） |
| 2026-12-07 | T4.2 | 草图拒收后无论是否已提交都删除本次创建的草图特征并再生 | `BUG-220`；原生源码守卫单测 + 增量编译通过 | 已修复待验收 |
| 2026-12-07 | T4.2 复现 | 槽形 `r=5.025` + `0.001` 容差稳定触发拒收；首轮 job `5abe72f4…` 挂起 600 s，定位为正常路径释放后未置空、catch 二次 `ProSelectionFree` | `BUG-220`；`BUG220_TRACE` 日志 | 根因确认 |
| 2026-12-07 | T4.2 验收 | 释放后置空 + catch 守卫重编；拒收 job `50918d46…` 28.58 s failed，同标签重建 job `b25d7e8d…` 9.19 s 成功 revision 2 | `BUG-220`；实机探针 `build/bug220_reject_probe.py` | 已验收 |
| 2026-12-07 | T4.3 实机 | `qd_p01_body` 副本重复同一切割：首次成功、第二次 `removed=0` 失败，消息与 `suggestions` 均含“前序切割已移除该区间”提示 | `BUG-217`；job `7a8380de…`、`59a4777a…` | 诊断已验证；根因待反馈方 |
| 2026-12-07 | T4.4 复验 | 从 GitHub `v0.61.0` 下载真实 source ZIP，SHA256 与 sidecar 一致、无禁止入库文件；独立解压树全量单测 5,134 项 0 失败 0 错误 24 跳过 | `build/release0610_unit.log`；包 SHA256 `fc88f2a7…` | 发布包已验收；Creo 9/12.4 与 WorkBuddy 仍受阻 |
| 2026-12-07 | T4.3 | 两份夹具全新副本远切均成功；仅先近后远时因材料耗尽报 0，补失败建议并转入待复现 | `BUG-217`；job `91f1253e…`、`fa872d46…` 成功 | 待反馈方复现 |
| 2026-12-07 | T4.4 | 无 `.git` 独立源码树 + 独立 venv 全量单测 5,154 项通过；修复生成文件 `constants.inc` 被门禁误判 | `f9bf39c1`；Creo 9/12.4 与 FEAT-125 仍受阻 | 部分完成 |
| 2026-12-07 | T4.4 黑盒 | WorkBuddy（Creo 10 / 0.61.0）四份作业：退化弧 `arc_degenerate`、降级 `arc_degenerate_fallback`、方向 `arc_direction_resolved` 均出现；开放轮廓 extrude 失败含 `Nearest open ends` 0.5 mm；同时修复 `creo_create_sketch` dump 丢字段缺口 | `BUG-246`；job `96e2d2b4…`、`26029847…`、`7fc9d38d…`、`2b018de5…`；单测 11/11 | 黑盒通过（FEAT-125 未执行） |
| 2026-12-07 | T3.1 | native 全部实现 `.cpp` 已独立成 TU（46 个，无文本包含）；强制全量重编 17.13 s，单 TU 增量 5.42 s（约 -68%）；Creo 10 实机 BUG-246/FEAT-125 4/4 通过 | `check_native_layout.py` `problems=[]`；`test_bug246_feat125_live.py` 4/4、`saved_reloaded=true` | 已完成 |
| 2026-12-07 | T3.2–T3.4 | 无 `.git` 解压源码树 + 独立 venv 可编辑安装，全量单测 5,157 项 0 失败 0 错误 24 跳过 | 351.2 s；树内无 `config.json`；主树 `dev_check` 5,165 项通过 | 已完成 |
| 2026-12-08 | 发版收尾 | Phase 1–3、T4.1/T4.2 与 BUG-246 补修合入 `main` 并发布 `v0.61.1`；T4.3 与 T4.4 保持外部阻塞跟踪 | `v0.61.1` Release | 已合入发版（13/15） |
