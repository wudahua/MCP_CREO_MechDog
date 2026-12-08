# MCP_CREO_MechDog 0.61.3

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.2。

## 核心稳定性与 WorkBuddy 受限宿主修复

- **WorkBuddy 受限宿主同步只读通道 `-4` 修复**：`desktop_worker` 支持核对本机 `parametric.psf` 路径——当环境变量 `PTC_D_LICENSE_FILE` 被宿主剥离而由 `parametric.psf` 回退补齐时，放行 Explorer 桌面启动且临时 `request.json` 仅记录公共 `license_psf` 路径（不落盘任何许可明文），桌面子进程自行按 `parametric.psf` 恢复；`session_probe._desktop_probe` 传入该路径（同步覆盖 `creo_session_status`/`creo_startup_status`/`creo_callback_status`）；新增 `bridge.retry_generic_utility_via_desktop()` 并接入 `session_models`/`session_assembly`/`session_erase`，直接调用遇 `-4` 时自动经 Explorer 脱离宿主 Job 重试一次。[BUG-248](../work-items/BUG-248.md)
- **启动循环中途拉起新 Creo 后顺延连接预算**：`creo_startup.py` `_drive()` 保留进入连接阶段前的 `total_deadline`，在循环中途调用 `launch_creo()` 成功拉起新进程后将连接截止线顺延为 `min(total_deadline, max(deadline, now + settings.timeout))`，消除旧会话探测耗尽预算后刚拉起新 Creo 只剩约 1 秒即报 `probe_timeout` 诱导客户端反复重启的问题。[BUG-247](../work-items/BUG-247.md)
- **首次放样窗口激活竞态 `-8` 修复**：`native/loft_mode.cpp` `activate_blend_context()` 将 `ProMdlCurrentGet` 等待上限从 1000 ms 延长至 5000 ms，并每 500 ms 温和重试 `ProWindowCurrentSet`/`ProWindowActivate`/`ProWindowRefresh`（热路径首轮即返回，零额外耗时）。[BUG-248](../work-items/BUG-248.md)
- **零去料切除诊断增强**：`cut_geometry_context._suggestions()` 在检测到 `b_spline_entities > 0` 时置顶提示使用 `b_spline_cut_approximation_segments`（如 `48`），并补充目标区域可能无实体（前序特征未建出）的排查提示。[BUG-248](../work-items/BUG-248.md)

## 升级与适用范围

本版包含 1 处原生 C++ 改动（`native/loft_mode.cpp`），从 0.61.2 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`（或手动运行 `build_native()`）；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数为 120。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过全量单元测试、离线门禁、Creo 10 实机放样与 WorkBuddy 实机黑盒四步复验（同步通道无 `-4`、首次放样无 `-8`、带拔模拉伸保存重载通过）；Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.61.3.md)
