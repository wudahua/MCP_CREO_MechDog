# MCP_CREO_MechDog 0.136.0

上一版本：0.135.1（提交 `16417c279ba58174c7e814ad894cf08b106f100f`）。本版 **0.136.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。**含 C++ 原生与常驻回调 DLL 变更，升级后须重编 `creo_worker.exe` 与常驻回调 DLL**。交付 `FEAT-273`，部分交付 `FEAT-271`。

## CrossCAD-IR `@v1.4.0` 升锁与 Profile 1.4 支持（`FEAT-273` / PR #34）

- **冻结契约升锁**：在 `requirements.txt`、`requirements.lock.txt` 与 `.github/workflows/checks.yml` 中将 `crosscad-ir` 正式锁定为 `crosscad-ir @ git+https://github.com/wudahua/CrossCAD-IR@v1.4.0`（`Profile 1.4.0` `frozen`）；`creo_server_info.crosscad` 声明 `profiles_supported: ["1.4", "1.3", "1.2", "1.1", "1.0"]`、`conformance_level: "L2"`。
- **离线合规与对拍**：使用 `crosscad-ir 1.4.0` 通过官方黑盒合规回归（`native_called=false`）**L1 58/58 PASS**、**L2 58/58 PASS**，以及 `tools/crosscad_parity_check.py` **67/67 零偏差**。
- **Profile 1.4 实机与编译修复**：补齐 `cosmetic_thread.surface` 同轴圆柱选面（`coaxial: "any"`）、平底盲孔螺纹（`hole.thread` + `bottom_type="flat"` 自动降级为平底孔 + 内装饰螺纹）与 `driving_radius` 圆弧近零圆心吸附及显式半径尺寸锁；在 Creo 10.0.0.0 上完成 4 套 CATIA/SW 原生 1.4 交接包 `final_reload` 回放、1 例真跨端冷启动无状态 L4 改参（`R=70 → 80 mm`），以及 2 套 Creo 10 原生 Profile 1.4.0 交接包（`creo_threaded_manifold_block_v14`、`creo_assoc_curved_mount_v14`）导出与独立 `final_reload` 自回放 `PASS_CORE_STRICT` 验真。

## FEAT-271 Task 1.2 方案 A：受限公开 `resident_panel` `control_points`（`FEAT-271` 部分交付）

- **显式边界与 Fail-Closed**：放开公开 `surface_loft` / `creo_capabilities` / 文档中的 `control_points`（基于常驻回调 `resident_panel` 路线），并硬编码受限边界——仅允许 **2 个截面、无导引线、1–2 组控制点、且常驻回调就绪**；超出任一边界（如 `>=3` 截面、带导引线、`>=3` 组、回调未就绪、参数越界/重复/逆序）在提交前返回结构化错误码，禁止静默降级。
- **多窗口动态寻址与 Creo 10 E2E**：支持多窗口并存时 `main_dlg_wN -> control_window = N - 1` 动态控件寻址、曲线基准点自动创建/配对及失败干净回滚；通过 Creo 10.0.0.0 多窗口（`N>1`）正例/回滚实机验收与公开 MCP 黑盒端到端用例（`saved_file_reloaded_and_verified=true`）。

## 升级注意与未开放/未测范围

- **原生与回调 DLL 重编**：本版包含 `native/` 与常驻回调 DLL（`blend_sync.cpp` / `panel_control_macro.h` / `panel_controls.h` / `panel_run.h` 等）源码变更，须重编 `creo_worker.exe` 与常驻回调 DLL（重编 DLL 后首次启动 Creo 需在桌面确认本地常驻回调安全提示）。
- **未开放范围**：`FEAT-271` 仍为部分交付，保留在开放台账不归档；Loft `normal`/`curvature`（G2）及阶段 2–5（VSS、非平面 Fill、独立 Quilt Offset 等）继续保持 Fail-Closed。
- **未测范围**：本次实机验收仅在 Windows x64 + Creo Parametric 10.0.0.0 执行，未在 Creo 9 与 Creo 12.4.0.0 上重跑实机；详细验证口径与边界见[发布记录](../validation/RELEASE-0.136.0.md)。
