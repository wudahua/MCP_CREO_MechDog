# FEAT-128 常驻回调支持显式 opt-in 自动启动配置 `allow_resident_callback_autostart`

分类：**已有修复但待验收**（0.61.5）。P1。来源：2026-12-08 Creo 10 护卫舰第一/二轮实建反馈（冷启动 Creo 因 `protk.dat` 固定 `delay_start true` 导致常驻回调未激活、`creo_loft`/`creo_surface_loft` 阻塞）。

## 实现内容

- 默认安全策略不变：`config.json` 未设置或为 `false` 时，`allow_resident_callback_autostart=false`，`blend_callback.py` 仍生成 `delay_start true`，既有安全边界与全部单测零变更。
- 显式 opt-in：用户在 `config.json` 显式配置 `"allow_resident_callback_autostart": true` 后，`bridge_parts/native_build.py` 校验布尔值并向 `prepare_callback(..., autostart=True)` 透传，在 `protk.dat` / `blend_callback_protk.dat` 中写入 `delay_start false`，并在 `blend_callback_setup.json` 明确记录 `delay_start: false` 与 `autostart_enabled: true`。
- `callback_guidance()` 在 `delay_start=true` 时补充说明可通过显式配置 `"allow_resident_callback_autostart": true` 启用冷启动自动加载。

## 验收方式与实机记录

- 单测 `tests/unit/test_frigate_round2_fixes.py`（`CallbackAutostartOptInTests` 2 项）及既有 `test_v0500_feedback_0483.py` 全绿；
- WorkBuddy 实机黑盒验收通过：`creo_callback_status(detail="compact")` 在 `readiness="not_loaded"` 下的 `recovery_steps[0]` 同时包含 `delay_start=true` 与 `allow_resident_callback_autostart` opt-in 提示；
- 待启用 `allow_resident_callback_autostart=true` 并配置 `config.pro` 后在 Creo 10 冷启动实机链路中验收。
