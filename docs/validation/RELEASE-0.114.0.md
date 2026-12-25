# 发布记录：MCP_CREO_MechDog 0.114.0

- **版本**：`0.114.0`（MINOR）
- 上一版本：0.113.0（Tag `v0.113.0`，Commit `c74113fa2d898f5f14faef3aba27f064b46fe16d`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.114.0
- **远端核对状态**：已验证（2026-12-25，Release `497145537`；`tools/check_release_assets.py --tag v0.114.0` 从远端逐个下载复核并退出码 0，输出 `v0.114.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`；详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版为纯 Python / Skill / 文档变更，无 C++ 原生源码改动，无需重编 `creo_worker.exe`。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.114.0-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.114.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.114.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `9418617a4a055117b7184fb26d385b36eac9b24993952ccb65917100e2226e7f`） |
| `MCP_CREO_MechDog-0.114.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-359 | BUG | 已关闭 | 0.114.0 | v0.114.0 | `assembly_bundle.py` 递归解析 `component_aliases` 补齐嵌套子装配快照闭包，`tools_model_io.py` 在 `summary`/`compact` 透出 `native_bundle` 与不完整 `warning`。单测及火星车真机总装 `73c9f4b55826439b8294b4a278caa7ce` 离线打包实测（`complete=true`、`missing=0`、`4 asm + 17 prt = 21` 文件）通过。 |
| BUG-360 | BUG | 已关闭 | 0.114.0 | v0.114.0 | `sketch_primitives.py` 新增 `_derive_prior_helical_multi_labels(prior_aliases)` 与 `expand_helical_sweep_ops(..., prior_aliases=...)`，`generic_bridge.py` 经 `model_info(model_id)` + `aliases_of` 传入历史别名，打通跨作业 `axis_pattern`/`mirror` 展开；单测通过。 |
| BUG-361 | BUG | 已关闭 | 0.114.0 | v0.114.0 | `reconciliation_parts/model.py` 与 `rollback_status.py` 补充 compact 模式下 `verify_mode="memory"` 基线校验与 `"Saved feature/body count changed"` 回滚拒收专属恢复指引；单测通过。 |
| FEAT-247 | FEAT | 已关闭 | 0.114.0 | v0.114.0 | `crosscad/surface_exchange.py` 新增 `_coplanar_sketch_3d`（共面 ≥2 段直线/3 点圆弧降级 2D 解析平面 `sketch`，单段维持 `curve_from_points`，非共面 fail-closed）；`crosscad/compiler.py` 支持 `sweep` 路径引用已降级 `sketch_3d` 并对翻转 `frame` 显式 `reversed` 反转发出 `CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED` 告警；单测通过。 |
| FEAT-248 | FEAT | 已关闭 | 0.114.0 | v0.114.0 | `server_parts/tools_server.py` 新增 `use_exact_entity_compact`，精确匹配草图实体名（如 `arc`/`b_spline`）时默认返回紧凑 `matching_sketch_entities`；单测通过。 |
| FEAT-249 | FEAT | 已关闭 | 0.114.0 | v0.114.0 | 同步更新 `.agents/skills/creo-modeling/`（`SKILL.md`、`references/sweep.md`、`references/assembly.md`、`references/crosscad_interop.md`）与 `docs/CAPABILITY_MATRIX.md` 至 `0.114.0`；单测通过。 |

## 实机与离线验收证据

1. **真实火星车总装打包闭包离线核验**（`BUG-359`，针对 Creo 10 实机已保存模型 `73c9f4b55826439b8294b4a278caa7ce` / 37 顶层组件 / 50 叶零件）：
   - `assembly_bundle.create_bundle` 输出 `complete=True`、`missing=0`、`files=21`（4 `.asm`：`rover_a04_rover_main.asm`、`c_7324fc7b933f4472_6.asm`、`c_7324fc7b933f4472_9.asm`、`c_7324fc7b933f4472_27.asm` + 17 `.prt`）。
2. **定向单测与静态检查**：
   - `tests.unit.test_v0114_rover_feedback_fixes`、`test_assembly_bundle`、`test_crosscad_compiler`、`test_crosscad_surface_exchange`、`test_v0113_excavator_feedback_fixes`、`test_compact_tool_surface` 共 64/64 通过（0 失败 0 错误）。
   - `ruff check` 全部通过（0 问题）；`ruff format` 已对齐全部修改文件。
3. **发版门禁**：全量 `tools/test_unit.py`（发布提交 `952c6d1cc879a3033a5a28309f28d6eb28bb89ab`，`run_id=5f4991d5cac349b5b4dd28e8b2d30443`，源码指纹 `0b79687ff38d2369d079f9c643f22dd3beef9c43363e0e855073719018709421`，工作区因 10 项既有未跟踪 `.md` 标记 `dirty=true`，`6146` 项运行 / `14` 项跳过 / `0` 失败 / `0` 错误）与 `CLEAN_TREE_SMOKE_MODULES` 5 套件源码包解压冒烟（`tools/package.py` 内实跑）均已通过。

## 已知边界与未测范围

- 开放台账维持 `FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项。
- 本版纯 Python / Skill / 文档变更未修改 C++ 代码；`BUG-360` 跨作业 `helical_sweep` 与 `FEAT-247` 共面 `sketch_3d` `elbow 45` `sweep` 本轮已完成离线单测与编译器闭环核验，尚未单独重跑 Creo 10 新建模实机脚本（`v0.113.0` 亦含 C++ 原生变更，本机 `build/creo_worker.exe` 未重编）。
- 全量 56 场景黑盒本轮未重跑；`source.zip` 解压干净树独立 venv 全量单测（DEV-075）在发版流程内按需执行。
