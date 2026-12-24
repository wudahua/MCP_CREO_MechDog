# 版本说明 v0.106.1

2026-12-24 PATCH，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（已重编 `creo_worker.exe`）。上一版本：0.106.0（`v0.106.0`，提交 `e8983c55381c47794e20c241f03b5ecffe6635a9`）。

## 交付内容

本版为 `0.106.0` 发布后代码审查发现的 **2** 处定向缺陷修复：`BUG-346`、`BUG-347`。

- **`BUG-346` 周期闭合 `b_spline` 携带 `weights` 修复（`FEAT-240` 后续）**：`src/creo_mechdog/bspline_periodic.py` 在 `periodic=True`（或 `closed=True`）时把控制点周期扩展到了 `N + degree` 个，但未同步扩展 `weights`，导致 `zip(ext_points, weights)` 静默截断并在 Boehm 插节点阶段越界抛出 `IndexError`。现已先校验 `weights` 长度严格等于唯一控制点数 `N` 且为有限正数，再周期扩展为 `w_vals + w_vals[:degree]` 进入齐次坐标插节点。新增回归测试验证带非均匀权重的 7 点 3 次周期有理样条在 51 个采样点上与参考周期有理曲线最大误差 `< 1e-12`、序列化幂等，且错误长度/零/负值/`NaN` 权重均正确拒收。
- **`BUG-347` JPEG 导出隐藏基准轴先查可见性（`BUG-344` 后续）**：`native/preview.h` 的 `PreviewDatumDisplayGuard::hide_axis_geomitem_cb` 先前直接调用 `ProModelitemHide` 并将返回 `PRO_TK_NO_ERROR` 的项全部加入待恢复列表；现改为先调用 `ProModelitemIsHidden`，仅对原本可见（`is_hidden == PRO_B_FALSE`）的 `PRO_AXIS` 执行隐藏并纳入 `hidden_axes`，避免导出结束后 `ProModelitemUnhide` 误打开用户原本已隐藏的基准轴。已通过 `clang-format`、`tools/check_native_layout.py` 并重编 `creo_worker.exe`。

## 已知边界与未测范围

- 当前会话此前挂接的运行中 MCP 服务进程为旧版本（`0.103.0`），因此本轮未通过旧 MCP 进程重启 Creo 做预隐藏基准轴的 JPEG 实机复测；升级后请重启 MCP 服务并重启/重连 Creo 以加载新 `creo_worker.exe`。
- 其余既有边界同 `0.106.0`（Creo 12.4/9/13 实机及 `tools/blackbox` 56 场景未在本版重跑）。

## 相关文档

- [功能能力地图](../CAPABILITY_MATRIX.md)
- [主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md)
- [发布记录](../validation/RELEASE-0.106.1.md) · [上一版版本说明](RELEASE_NOTES_0.106.0.md)
