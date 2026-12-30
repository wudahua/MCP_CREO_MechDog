# RELEASE-0.139.0 发布记录

上一版本：0.138.0（提交 `e6275a4c869768ff2a18a02440fc212de3543dc6`）。本版 **0.139.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。部分交付 `FEAT-271` Task 1.1C（合并面组中缝只读 G1/G2 连续性测量）。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.139.0

- `MCP_CREO_MechDog-0.139.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.139.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.0-seed-library.zip.sha256`。种子包 SHA256 为 `7b5f27e75e7b6af14ba080d23cab55143ea665b70869dd58e334b374b1c692a0`。

2026-12-30 已验证 Release 504139400 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.139.0 --version 0.139.0` 为 exit 0）。官方全量单测 6685 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-271 | FEAT | 部分交付（0.135.0–0.138.0 交付阶段 1–4；0.139.0 交付 Task 1.1C 合并面组中缝 `shared_edge`/`seam_plane` 只读 G1/G2 连续性测量；阶段 5 PS5 Benchmark 及既有 Fail-Closed 缺口仍开放） | 0.139.0 | v0.139.0 | 部分交付 Task 1.1C：在 `creo_inspect_surface_quality` 中新增 `shared_edge`（共享内部边）与 `seam_plane`（对称面/剖切面只读跨缝采样，支持 `seam_faces`/`seam_quilt`/持久别名），补齐位置/角度/曲率与双侧有效采样统计及 `compact` 摘要保护。Creo 10.0.0.0 实机 6/6 组全通，原 PS5 小样 2 合并后融合面复验达 33/33、G1/G2 均 passed、修订号 1→1。详见[工作卡](../work-items/FEAT-271_INDUSTRIAL_SURFACE.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.138.0` 的交付边界：合入 `codex/feat-271-task11c-merged-seam`（`e609321d`）。含 C++ 原生变更，须重编 `creo_worker.exe`（`worker_sha256=87dbd7ff919d111871bbfc6c0aed6dcc3fff3bc089863c6096652dd2468e8057`，无需重编常驻回调 DLL）。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

实机验证（Windows x64 / **Creo Parametric 10.0.0.0**）：
- **FEAT-271 Task 1.1C**：`tools/live_tests/test_feat271_task11c_merged_seam_live.py --live --confirm-session-usable --report build/t11c-live10.json` 6/6 组全通（22 个作业）：
  1. 原 PS5 小样 2 合并后融合面复制件：`seam_plane`（面组与显式单面）均 33/33 满覆盖、0° / 0 mm⁻¹、G1/G2 `passed`、`revision` 1→1；
  2. 镜像 B 样条光滑正例：`seam_plane` 与 `shared_edge` 均 33/33、0° / 0 mm⁻¹、G1/G2 `passed`、`revision` 3→3；
  3. 镜像斜面折痕反例：`seam_plane` 与 `shared_edge` 均检出 `53.130102°`、G1/G2 `failed`、曲率差 `null`；
  4. 平面相切 R20 圆柱反例：`seam_plane` 与 `shared_edge` 均检出 0° / `0.05 mm⁻¹`、G1 `passed` / G2 `failed`；
  5. Fail-Closed 负例：无交线与仅单侧有面均返回 `incomplete`，开放边误传 `shared_edge` 明确拒收；
  6. 只读与重载不变量：12/12 只读作业修订号不变，9/9 写作业 `saved_file_reloaded_and_verified=true`。
- **离线与定向验证**：C++ 离线解析几何核 `tests/native/test_surface_quality_core.cpp` 通过；Python 定向单测 45/45 通过。
- **未测范围**：Creo 9 与 Creo 12.4.0.0 未执行本版实机；闭合截线、多分支交线、跨多内部边连续链未验收；`FEAT-271` 阶段 5（PS5 DualSense V1–V3）待续跑。
