# 发布记录：MCP_CREO_MechDog 0.113.0

- **版本**：`0.113.0`（MINOR）
- 上一版本：0.112.3（Tag `v0.112.3`，Commit `aad695cc63aad51d682ed7aaadfc734adf2ec64e`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.113.0
- **远端核对状态**：已验证（2026-12-25，Release `497076885`；`tools/check_release_assets.py --tag v0.113.0` 从远端逐个下载复核并退出码 0，输出 `v0.113.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`；详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版修改了 `native/generic_round.cpp`、`native/round_preview.h`、`native/generic_hole.cpp`、`native/linear_pattern.cpp`、`native/mirror_draft_sweep.cpp`，已在本机使用 `bridge.py build` 重编 `build/creo_worker.exe`（SHA256 `01B9A94F23C7B09C36FE60AB0742A7E508AE03530CD1FFB5353B574511444C62`，不随源码包分发；常驻回调 DLL 与 `protk.dat` 注册路径未变）。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.113.0-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.113.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.113.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `03dac692d53672c091c2a99d8460d700f674f8dfd338b5d9a258d326d1c0b4c2`） |
| `MCP_CREO_MechDog-0.113.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-356 | BUG | 已关闭 | 0.113.0 | v0.113.0 | `job_runner.py` 放行未落盘 `memory` 模型的只读查询（避免 `"Unexpected native output file"` 与 `unknown_outcome`），`generic_bridge.py` 为干净 `memory` 模型豁免 `validate_baseline`；单测与 Creo 12.4 实机（`dry_job_id=cd4731b7fb9e48ab987ccf39b44ac166`、`job_id=3e0f54b5b000490fa39c6866b7bc0662`、`V=28000.0 mm³`）通过。 |
| BUG-357 | BUG | 已关闭 | 0.113.0 | v0.113.0 | `native/round_preview.h` 在 `deduplicate_same_circle=false` 时跳过同圆去重不再抛 Catch-22；`native/generic_hole.cpp` 改用绑定种子的 `PRO_CURVCOLL_TAN_INSTR`；`native/generic_round.cpp` 更新开放切向链提示；Creo 12.4 实机（`job_both_no_catch22=00055eb7853640abbea91644f6444f97`、`job_dedup=4c198b55f5db428e976af02dc73ac130`、`job_chain=d2fd17999d634e2dbc92b3c5ae16e61e`，`ΔV=-105.461 mm³` 一致）通过。 |
| BUG-358 | BUG | 已关闭 | 0.113.0 | v0.113.0 | `crosscad/profile.py` 统一基准法向为 SW/Creo Y-up（消除 `FRAME_REF_CONFLICT` 误告警）并增强 `FAKE_ZERO_ANCHOR`/`MISSING_SKETCH_FRAME` 提示；`crosscad/compiler.py` 对含 `fillet`/`chamfer` 的 `circular_pattern` 离线报 `GAP_UNSUPPORTED_SUBMODE`；单测通过。 |
| FEAT-244 | FEAT | 已关闭 | 0.113.0 | v0.113.0 | 新增原生 `round.conic_rho ∈ [0.05, 0.95]`（`PRO_ROUND_CONIC_ENABLE`/`PRO_E_RNDCH_CONIC_VALUE`/`PRO_ROUND_CONIC_INDEPENDENT` 及树回读）；CrossCAD C1 编译器支持 `fillet(conic_type=1, conic_rho)`、3 单面组 `full_round`、单主体 `mirror.bodies` 与更多可镜像特征；Creo 12.4 实机（圆锥圆角 `096fa653172742d1af499e86060e9b0c` `native_conic_type=1`/`native_conic_value=0.25`/`ΔV=-457.483 mm³`；`creo_execute_ir` `4eb775aa13b741fd9c24d7564900d300` `full_round`+`mirror.bodies`）通过。 |
| FEAT-245 | FEAT | 已关闭 | 0.113.0 | v0.113.0 | `plan_mirror.py`、`native/linear_pattern.cpp`、`native/mirror_draft_sweep.cpp` 新增同计划与跨计划/任意偏移平面镜像 1D/2D `linear_pattern`；`creo_execute_ir` 新增可选 `model_name`（更新 `compact_tool_surface.json`）；`datum_plane`/`datum_axis` 支持互容单复数别名；Creo 12.4 实机（`mirror_job_id=191cd889ae8d42c6861989435cf8edfd`，`V=51000.0→54000.0 mm³`；`ir_model_name="v0113_ir_named"`）通过。 |
| FEAT-246 | FEAT | 已关闭 | 0.113.0 | v0.113.0 | 更新 `.agents/skills/creo-modeling/`（`SKILL.md`、`crosscad_interop.md`、`round.md`、`features.md`、`planes.md`）与 `docs/CAPABILITY_MATRIX.md` 至 `0.113.0`，消除 `creo-ir/1.0` 文档矛盾并补齐 SW 法向约定与新能力说明；单测通过。 |

## 实机与离线验收证据

1. **Creo 12.4.0.0（`release_numeric=44`）实机验证**（`tools/live_tests/test_v0113_excavator_feedback_live.py`，退出码 0，4/4 全通过，全部写操作 `saved_file_reloaded_and_verified=true`）：
   - `BUG-356`：`dry_job_id=cd4731b7fb9e48ab987ccf39b44ac166` → 后续 `final_reload` `job_id=3e0f54b5b000490fa39c6866b7bc0662`（`volume_mm3=28000.0`）。
   - `BUG-357`：`deduplicate_same_circle=false` `job_id=00055eb7853640abbea91644f6444f97`（不再抛 `"lie on one circle"` Catch-22）；默认去重 `job_id=4c198b55f5db428e976af02dc73ac130`（`ΔV=-105.461167 mm³`）；`propagate="chain"` `job_id=d2fd17999d634e2dbc92b3c5ae16e61e`（`ΔV=-105.461167 mm³`）。
   - `FEAT-244`：圆锥圆角 `conic_rho=0.25` `job_id=096fa653172742d1af499e86060e9b0c`（`native_conic_type=1`、`native_conic_value=0.25`、`ΔV=-457.482948 mm³`，严格介于 R6 圆弧 `-309.03` 与 45° 倒角 `-720.0` 之间）；`creo_execute_ir` `job_id=4eb775aa13b741fd9c24d7564900d300`（`full_round` 3 面组 `ΔV=-214.602 mm³` + `mirror.bodies=[0]` → `part_mirror`，`model_name="v0113_ir_named"`）。
   - `FEAT-245`：跨偏移基准面镜像 3× `linear_pattern` `job_id=191cd889ae8d42c6861989435cf8edfd`（`V=51000.0→54000.0 mm³`，使用 `datum_plane.references` 复数别名）。
2. **离线门禁与单元测试**：
   - 定向单测 `test_v0113_excavator_feedback_fixes`、`test_crosscad_profile`、`test_crosscad_compiler`、`test_feat164_bug286_drone_round2_fixes`、`test_inspection_only_admission`、`test_compact_tool_surface` 全部通过（0 失败 0 错误）。
   - 全量 `tools/test_unit.py`（发布提交 `c74113fa2d898f5f14faef3aba27f064b46fe16d`，`run_id=07f3b833671745fa94fda0490e5e7fdd`，源码指纹 `be59d069baf7ab28204dce8e3defe2220df3c8fa59bae893cc435aa8d12b85ec`，`6132` 项运行 / `16` 项跳过 / `0` 失败 / `0` 错误）与 `CLEAN_TREE_SMOKE_MODULES` 5 套件源码包解压冒烟已通过。

## 已知边界与未测范围

- 开放台账维持 `FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项。
- 挖掘机反馈中属严格 Profile 契约或 PTC SDK 硬边界的项保持原策略（不放宽 `FAKE_ZERO_ANCHOR` / `MISSING_SKETCH_FRAME` 错误，改为强化提示；`axis_pattern` 不支持 `round`/`chamfer` leader；`Wheel` `n15` 70.53° 环面交线倒圆属 Creo 几何核限制；多体 `mirror.bodies` len>1、带 `region_indices` 拉伸、`offset_from_surface` 仍保持离线 GAP；装配图仍走 `compile_assembly_fixed`）。
- 完整全量 56 场景黑盒与 Creo 9/10 本轮未重跑；`source.zip` 解压干净树独立 venv 全量单测（DEV-075）在发版流程内执行。
