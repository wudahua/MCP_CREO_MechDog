# RELEASE-0.138.0 发布记录

上一版本：0.137.0（提交 `38fe8815ee223a3af83bf9be73a33911fa70e9a9`）。本版 **0.138.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。部分交付 `FEAT-271` 阶段 3–4（Task 3.1 / 3.2 / 3.3 / 4.1 / 4.2 / 4.3）。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.138.0

- `MCP_CREO_MechDog-0.138.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.138.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.138.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.138.0-seed-library.zip.sha256`。种子包 SHA256 为 `2c91387976a004244f08f2cc689d28ecca4928ff5f4d046e8667b845b329cb6d`。

2026-12-30 已验证 Release 503886209 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.138.0 --version 0.138.0` 为 exit 0）。官方全量单测 6679 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-271 | FEAT | 部分交付（0.135.0–0.137.0 交付阶段 1–2；0.138.0 交付阶段 3–4：Task 3.1/3.2 Creo 10 Fail-Closed 留痕、Task 3.3 公开 `surface_round` `chordal`/`conic`［G2 保持 Fail-Closed］、Task 4.1 跨作业 `as_quilt` 别名、Task 4.2 四类语义边链选择器、Task 4.3 工业曲面配方/Skill/PS5 骨架；阶段 5 及 Fail-Closed 缺口仍开放） | 0.138.0 | v0.138.0 | 部分交付阶段 3–4：Task 3.1/3.2 完成 Creo 10 实机探针并保持 Fail-Closed 留痕；Task 3.3 公开转正 `surface_round` `chordal`/`conic`（Creo 10 探针 22/23 PASS + 公开黑盒 E2E 4/4 PASS），G2 保持 `SURFACE_ROUND_G2_UNVERIFIED` Fail-Closed；Task 4.1 交付跨作业持久 Quilt 别名 `as_quilt`（Creo 10 实机 6/6 PASS）；Task 4.2 交付 4 类专用语义边链选择器与运行期审计回执（Creo 10 实机 6/6 PASS，记录纯面组 `open_edge_records` 边界）；Task 4.3 完成配方、Skill 与 PS5 骨架对齐。详见[工作卡](../work-items/FEAT-271_INDUSTRIAL_SURFACE.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.137.0` 的交付边界：合入 `codex/feat-271-task31-nonplanar-fill`、`codex/feat-271-task32-quilt-offset`、`codex/feat-271-task33-surface-round-advanced`、`codex/feat-271-task41-quilt-aliases`、`codex/feat-271-task42-semantic-edge-selectors` 与 `codex/feat-271-task43-surface-recipes-skill`。含 C++ 原生变更，须重编 `creo_worker.exe`（`worker_sha256=9684b4be16188d07cd2534b08f6ec94450892dde702cb3a41e4061f6e0f43af2`，无需重编常驻回调 DLL）。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

实机验证（Windows x64 / **Creo Parametric 10.0.0.0**）：
- **FEAT-271 Task 3.1**：`tools/live_tests/test_feat271_task31_nonplanar_fill_live.py --live --confirm-session-usable` 通过（公开 Fail-Closed 门禁 0 排队、`creo_inspect_surface_quality` 3/3 连续性预言机通过、三边/五边/四边非平面原生回滚 3/3 通过），保持 Fail-Closed；C++ 离线拓扑核 `tools/test_surface_boundary_topology.py` 42/42 PASS。
- **FEAT-271 Task 3.2**：在 R8 球面 Quilt（job `87de972e...`，`quilt_id=74`）上实测 `PRO_FEAT_OFFSET=941` H1/H2 `ProFeatureElemtreeExtract=-18`、H3 通信中断 `-11`；驱动 `--live` 按契约返回 `blocked`（退出码 2），保持 Fail-Closed。
- **FEAT-271 Task 3.3**：`tools/live_tests/test_feat271_task33_surface_round_live.py --live --confirm-session-usable` 22/23 PASS（Chordal 7.0 mm 误差 0.0 mm、Conic `rho=0.3` 回读误差 0.0；G2 66/66 站最大曲率差 `0.033761 /mm > 0.005 /mm` 保持 Fail-Closed），公开黑盒 `tools/live_tests/test_feat271_task33_public_e2e.py --live --confirm-session-usable` 4/4 PASS；C++ 离线数学核 `tools/test_surface_round_math.py` 97/97 PASS。
- **FEAT-271 Task 4.1**：`tools/live_tests/test_feat271_task41_quilt_aliases_live.py --live --confirm-session-usable` 6/6 PASS（`create+bind -> trim -> mirror -> quilt_merge 吞并作废 -> 只读 surface_group_measure -> delete_quilt + Fail-Closed`，零硬编码 `quilt_id`）。
- **FEAT-271 Task 4.2**：`tools/live_tests/test_feat271_task42_long_chain_live.py --live --confirm-session-usable` 6/6 PASS（`shared_interface_edges`、`facing_direction_edges`、`bbox_slice_edges` 实机圆角与重载、3 组 Fail-Closed 0 排队、开放面组经 `creo_measure_surface_group` `open_edge_records` 跑通 `open_loop_nearest`）。
- **未测范围**：Creo 9 与 Creo 12.4.0.0 未执行本版实机；`FEAT-271` 阶段 5（PS5 DualSense V1–V3）尚未实机执行；非平面 N 边 Fill、独立 `quilt_offset`、`surface_round` G2、Loft `normal`/`curvature` G2、原生 VSS、测地偏移、`project_curve_chain` 与 `wireframe_chain_loft` 仍未开放并保持 Fail-Closed。
