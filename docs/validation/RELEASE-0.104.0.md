# 发布记录 v0.104.0

2026-12-23 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，重编 `creo_worker.exe`。上一版本：0.103.0（`v0.103.0`，提交 `647cd6eaeee427a00f43d7f44f83d1ba9b51cf4e`）。

## 验收范围

发布分支 `codex/release-0.104.0`（基于 P3 提交 `60b2ad8df716afd12db8c17d41e1d3c056a6a9ac`，该提交位于 `codex/crosscad-p3-live-interop`，已包含 P2 `9a6292d735ddd448ac12898146a60892691d64cb` 与 P3 全部成果）。最终发布提交为在干净 worktree 上冻结本记录、`docs/releases/0.104.0.json` 与 `version.py` 后的 HEAD；包外门禁证据（`build/release-0.104.0/` 与外部 stage 目录的 JSON 副本）记录精确 commit、源码指纹、单测 `run_id` 与源码包摘要。Windows x64 / Python 3.12 / MSVC 14.29 / Creo 10.0.0.0（release 42）/ SolidWorks 2026（`34.0.0.5070`）。本版交付 **1** 项：`FEAT-228`（M1–M7 提交标题中的非数字别名不纳入 `delivery_ids`，按检查单只登记 `FEAT-228`；P2/P3 未新增其他台账 ID）。

## 验证

冻结源码后在无未跟踪干扰的干净发布 worktree（`git status --porcelain` 为空，`dirty=false`）依次执行四道硬安全门禁；相对 `v0.103.0` 的第三方字节、回调源码指纹与原生二进制 SHA256 已在本节下方「相对上一正式包核对」表中记录。

| 项目 | 结果 |
| --- | --- |
| 原生构建（`creo_worker.exe`） | 从干净发布 worktree 全量编译所有原生 TU 成功（非增量缓存复用），产物 `creo_worker.exe` SHA256 `1d7379d5ab8a3c5ab06544dc5e1bc4a37cdd70b013d714915338e7b17ed878d5`（14,945,280 bytes）；loader/callback 同步重链产物 SHA256 见下方身份核对表 |
| 台账、文档链接与漂移 | `tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_native_layout.py` 全部通过 |
| 门禁 1：记录与版本元数据一致 | `tools/check_release_records.py --version 0.104.0`（CLI 不带 `--unit-report`）在打包前通过；源码包写出后另以 `--source-zip` 核对包内快照 |
| 历史测试时序抖动修正（测试夹具，非产品逻辑变更） | 门禁准备阶段一次全量运行出现 `test_bug306_readonly_cursor_stability.test_list_cursor_rejects_when_a_write_reorders_the_listing` 单发失败；隔离重复 15 次复现 6 次失败，根因为测试把基准件 mtime 设为 `now+5s` 后重写旧件依赖墙钟 mtime 排序（落入 query index racy 缓存窗口/时间戳竞争），未稳定改变页序。仅修改测试夹具显式 `os.utime(older, stamp+10)` 保证严格重排，产品代码未改动；修正后隔离压力复测与冻结后完整门禁报告均为 0 失败、0 错误 |
| DEV-075 配置隔离测试修正（测试夹具，非产品逻辑变更） | 首轮 DEV-075 官方 `source.zip`（无 `.git`、按安全规则不含 `config.json`）独立 venv 实跑 5,970 项：`failures=0`、`errors=1`、`skipped=24`，唯一 error 为 `test_v095_acceptance_fixes.test_feat199_close_unresponsive_sessions_skips_when_all_responsive` 漏打桩 `bridge.config()` 导致读取本机 `config.json` 报 `Missing config.json`（git 树因本地有 `config.json` 而掩盖）；仅在该测试 `with patch.object` 中补 `patch.object(creo_startup.bridge, "config", return_value={})`，产品代码未改动；另记录 git 解压树因无 `.git` 比工作树多 10 项跳过（24 vs 14）、总运行数相应少 8 项（5,970 vs 5,978），属正常环境差异 |
| 门禁 2：种子包 SHA256 确定性 | 首遍 `tools/package_seeds.py --allow-record-mismatch` 取摘要回填 `docs/seed_package.json` 与本记录，第二遍正式路径复建（不带 `--allow-record-mismatch`）SHA256 与 `H_seed` 完全一致，sidecar 自动生成 |
| 门禁 3：全量单元测试与源码绑定 | 全量单测通过口径由本轮实跑报告绑定：`tools/test_unit.py` 在最终干净发布提交上运行并固定写 `build/unit_test_report.json`，要求 `version="0.104.0"`、`success=true`、`dirty=false`、`failures=0`、`errors=0`；报告与同轮 `unit_test_run.json` 同步备份并以 `--unit-report` 传给 `tools/package.py` 绑定（若实测未满足则不发布）。实测 `run_id`、tests_run/skipped 计数与源码指纹记录于包外门禁证据 JSON（不在冻结包内伪写自引用摘要） |
| 门禁 4：源码打包与干净树冒烟 | `tools/package.py --seed-archive <seed.zip> --unit-report <backup.json> --output <source.zip>` 通过版本/种子/记录/单测证据预检、ZIP 内记录门禁与 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟 |
| DEV-075 官方源码包独立全量单测 | 将官方 `source.zip` 解压到全新临时目录（无 `.git/`），在解压目录内新建独立 `.venv` 并执行 `python -m pip install -r requirements-dev.txt`，核对 `creo_mechdog.__file__` 位于解压目录后运行 `tools/test_unit.py`；结论与 git 工作树报告分开记录于包外门禁证据 JSON（解压树允许 `git_unavailable`） |
| P3 跨内核实机证据（归档于 `D:\机械三维软件互通项目研究\crosscad_bridge\reports\p3\`） | 噪声底标定 `calibrated_sw2026_creo10`：12/12 跨内核成功；SW→Creo：`conversion_report.json` Core 10/10 `geometry_equivalent` + 2 工程件等价 + 子装配 `assembly_fixed_pass`；Creo→SW：`creo_to_sw_report.json` Mode B 有效四档 8/8（含子装配 1/1）；双跳：`roundtrip_report.json` Chain A 5/5、Chain B 5/5；全部 `native_executed=true`、`saved_reloaded=true`，源文件 SHA-256 全不变 |
| P3 代码侧已知修复落点 | 包内 baseline 缺 CG/惯量时主判定改用 SW 重载 `.SLDPRT` 精度 9 `analyze_model`；自带 3D frame 草图 `ref.datum` 归一；单向 `through_all` 孔切除 `into_material=True`；Creo 装配 `assemble_component` 参数（`source_model_id`/`label`/`expected_revision`）与实例 `ir_source` label 映射修正；IR 包导出 `status` 复位修复随原生源码重编进入本版 `creo_worker.exe` |

**未测范围与已知边界（同发布说明，发布正文显著保留）**：

- **C1 18/32 Core 编译边界**：Profile 32 词表中 12 个零件节点（`sketch_3d`、`helix`、`sweep`、`loft`、`curve_pattern`、`sheet_metal`、`sketched_bend`、`edge_flange`、`hem`、`surface_loft`、`mirror_body`、`trim_surface`）不被 C1 自动编译，整图 `CROSSCAD_GAP_REJECTED`（`loft` 需走 `creo_new_loft_part` 或常驻回调 plan `loft`）；`draft` 不在 32 词表内。无 `source` 内联子装配固定编译报 `MISSING_PART_SOURCE`。
- **D8 配合受限项**：`angle` GAP（`ANGLE_READBACK_UNVERIFIED_IN_CREO10`）、`gear` GAP（`GEAR_MATE_GAP_V1`）、`width` 为 `approximated_mate` 近似、`perpendicular` 仅保持已正交基线；`approximated` / `omitted_features` 最高封顶 `approximated_geometry`。
- **SW `v0.17.4` 上游只读问题（未修改 SW 仓）**：`BUG-SW-P3-1`（包内 baseline `center_of_mass_m`/`inertia_com_kg_m2` 为 `null`，主判定以重载 `.SLDPRT` 精度 9 `analyze_model` 为准）与 `BUG-SW-P3-2`（`_evaluate_crosscad_tier` 拓扑键名缺 `topology.` 前缀导致原始 `crosscad_verdict` 误报 `failed/FAIL`，编排器透明重算有效四档并保留原字段）。
- **口径边界**：跨内核面合并/缝合边差异使部分结果处于 `geometry_equivalent` 而非 `strict_topology_pass`；Chain B Hop2 的 SW `save_analysis` IR 在 SW 侧标记 `ir_verification.status="unverified"`，但已在 Creo 实机重建并保存重载验证；历史 M3/M4 包 10 个 `source.part_key` 装配图仍被 SW `ir_schema.validate` 拒收（正式交换用相对 `source.path`）；C4 非精确归一化封顶 `approximated_geometry`。
- **环境未覆盖**：仅实测 SolidWorks 2026（`v0.17.4` 适配层与官方 `v0.17.4` 执行器，`eb537e53`）↔ Creo 10.0.0.0；未覆盖 SW 其他版本与 Creo 9/12.4/13 实机对照（DEV-140），未穷举非 Core 节点组合或重跑全部 `tools/blackbox` 场景；M6 历史 5 件自回环结论不回溯算作跨内核实机证据。D19 决议保留 `creo-ir/1.0` 弃用警告，最早 `0.105.0` 再评估删除。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.104.0.md) · [Profile 与互转手册](../interop/MECHDOG_EXCHANGE_PROFILE.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- |
| FEAT-228 | 已实现并经单元测试与 SW 2026 ↔ Creo 10 实机跨内核验证（含 P1 至 M7 引擎/装配、P2 SW v0.17.4 对齐与 P3 跨内核噪声底/双向/双跳） | 0.104.0 | v0.104.0 | 已完成（0.104.0 交付） | M1–M7 提交使用的非数字别名不写入 `delivery_ids`；全部跨内核与配合/编译已知 GAP 及 SW 上游问题见上节「未测范围与已知边界」，不再作为未测阻断遗留。 |

## 附件

- `MCP_CREO_MechDog-0.104.0-source.zip`
- `MCP_CREO_MechDog-0.104.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.104.0-seed-library.zip`
- `MCP_CREO_MechDog-0.104.0-seed-library.zip.sha256`

种子包 SHA256 为 `5293868b1e1df9a4a9453a153b0a82ca4749adbb56b33b33d3c74811e244f649`（`docs/seed_package.json` 同步记录该值；种子库内容沿用 12 枚种子共 30 个文件，`compatible_server_version` 对齐为 `0.104.0`），两次独立构包字节一致。两个 ZIP 的摘要分别写入各自的 `.sha256` sidecar 文件（源码包摘要位于源码包同名 sidecar，因包内记录不能自包含源码包摘要）；两个 sidecar 是各自 ZIP 摘要的文本文件，发布时四个文件逐一上传。目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.104.0 。远端四附件、sidecar 与 body 自证核对：发布后执行，当前未验证。

## 相对上一正式包核对（上一版本：0.103.0）

核对基准为 GitHub Release `v0.103.0` 官方 `MCP_CREO_MechDog-0.103.0-source.zip`（SHA256 `e85d1de453b84fb5f214f6cf1a86e95f3480f5ab2527cb632e4c435933b9125d`，与 API digest 一致）以及 `v0.103.0` 发布记录登记的原生二进制摘要；本版为上述干净发布 worktree 从最终提交全量重编产物。回调与 loader 规范化指纹按 `native_build` 的 `sha256-repo-lf-v1` 口径（依赖 CRLF→LF 归一化 + SDK 头与构建 settings 的 ABI 摘要）由本次构建 stamp（`build/blend_sync_build.json`、`build/blend_loader_build.json`）给出，与源码依赖一致性核对一致。

| 项目 | v0.103.0 | 本版 0.104.0 | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party/**` 原字节（含 `json.hpp`、`LICENSE.nlohmann-json`） | 与官方 `v0.103.0` `source.zip` 逐字节一致（2 个文件） | 与 `v0.103.0` 完全相同 | 无变化；第三方头与许可无需迁移 |
| 回调规范化指纹（`sha256-repo-lf-v1`） | `1fb8391ed94c2c92f6843d445b580603459c1141e8e1f2ce24d9daedbbb4aa6c`（loader 依赖指纹 `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102`） | `1fb8391ed94c2c92f6843d445b580603459c1141e8e1f2ce24d9daedbbb4aa6c`（loader 依赖指纹 `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102`） | 回调与 loader 全部源文件相对 `v0.103.0` ZIP 归一化后字节一致，源码级指纹未变；loader generation 键保持 `88414c13…`，已注册 loader 目录路径不变 |
| loader DLL SHA256 | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1`（3,267,584 bytes，`v0.103.0` 记录） | `dc0112b974a16c4edab52bca5b1d19dab565a88032bd5ff54d460fbb335edc26`（3,267,584 bytes，干净 worktree 重链） | 源码未变但干净重链 PE 内嵌链接时间戳/PDB 路径导致文件字节更新；源码级 generation 未变，无需手工改注册路径，首次由新构建目录准备回调元数据时生成不可变副本 |
| callback DLL SHA256 | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8`（453,632 bytes，`v0.103.0` 记录） | `d2c40e47d3ee79ecf008d05fcdd013a57bda1e2cb978f3647244f24ba092e98c`（453,632 bytes，干净 worktree 重链） | 源码未变、PE 重链字节更新；若按本发布提交重编部署，重启 MCP 与 Creo 后按既有注册流程加载新 payload 即可，不需迁移契约 |
| worker EXE SHA256 | `8140fb1650e20dafbb8f95704119c3d9f2803f2e535854d763b6b066a9a8597e`（14,726,144 bytes，`v0.103.0` 发布记录） | `1d7379d5ab8a3c5ab06544dc5e1bc4a37cdd70b013d714915338e7b17ed878d5`（14,945,280 bytes，最终提交全量重编） | 预期变化：本版新增 `export_ir_source` 原生导出模块（相对 `v0.103.0` 共 6 个 native 文件变更，+2160/-1 行）并嵌入本提交源码摘要；升级后须重启 MCP 服务并使用本版重编的 `creo_worker.exe` |
| `protk.dat` 与注册路径 | 主检出注册代目录 `build/blend_loader/88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102/`，含 `protk.dat` 与 `loader.dll`（另 `build/blend_callback_protk.dat` 为辅助注册入口） | 同一 loader generation `88414c13…` 与同名注册文件名；worktree 构建在自身 `build/` 下生成对应 `protk.dat` 与 `blend_loader/88414c13…/` | 注册格式、loader ABI、代目录键与相对路径均未变；仅 `exec_file`/`text_dir` 根路径随实际安装目录决定。若沿用主检出安装目录则原注册项继续有效；若换目录部署则按新路径注册并重启 Creo |
| 实际注册影响 | — | — | 不需要迁移 `protk.dat` 契约或手工清理旧注册表；worker 每次任务由服务按版本/摘要调度，升级后重启 MCP 服务并确保首次原生构建完成；跨目录全新部署或更换回调 payload 时重启 Creo 并启动已注册辅助应用 |
