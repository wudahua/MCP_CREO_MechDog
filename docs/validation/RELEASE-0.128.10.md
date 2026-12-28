# RELEASE-0.128.10 发布记录

- **版本**：`0.128.10`（PATCH）- 上一版本：`0.128.9`（Tag `v0.128.9`，Commit `09c48f97773c22a836a51c7aaeb9fcfea5bde8c7`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.10
- **远端核对状态**：发布后执行，当前未验证。
- **原生构建**：Creo 10 SDK，已重编 `creo_worker.exe`（SHA256 `e7e8eccf58f7252628f5b53d9183bb4a0f3ebf00064b21c1d9757d528b811a12`）。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.10-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.10-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.10-seed-library.zip`（确定性 SHA256 `ea7a1397ff127760c64e628dd375eea929113f1518e810cc1e8f6aa070f7812c`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.10-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-401 | BUG | 已完成（0.128.10 交付） | 0.128.10 | v0.128.10 | 放样激活前核对窗口所属模型，保护未保存基线，重载检查释放结果，报告阻塞窗口和 IPC 通信异常。 |
| BUG-402 | BUG | 已完成（0.128.10 交付） | 0.128.10 | v0.128.10 | 闭合样条统一首尾点，坐标定位折线顶点和 B 样条接缝，填充后核验活动特征、面组与面积。 |
| BUG-403 | BUG | 已完成（0.128.10 交付） | 0.128.10 | v0.128.10 | 面板支持显式特征号和数字字符串，导出前核验修订，内存模型缺失时拒绝回退到旧文件。 |

## Creo 10.0.0.0 实机验收

- BUG-401 作业 `8cc1ef29` 保存重载后 is_current=true，`d883417e` 追加草图后故意引用缺失标签，释放目标并通过检查点比对。PID 19240 的安全警告实测归类 security_warning。trail 中正常 IPC 连接也使用 UNNAMED，不能单凭该字样归因。
- BUG-402 在同一 80 点替代轮廓上交叉测试 auto 与 autodim。省略重复点的旧 spline 开口，修复后两种输入均闭合。折线旧 autodim 求解失败，坐标定位后最大偏差 3.1e-15 mm。B 样条首点 25.0516509124、1.6005687222 舍入到 25.05、1.60 时产生整体平移，接缝定位后最大偏差 4.45e-16 mm 以内。R15 圆端盖 706.858347 mm²。双端盖两次合并后 closed=true，实体体积 13219.1731 / 13246.3932 mm³（`0e32bd11`、`ee17e2f6`）。10 个端盖对照和 2 个实体均 saved_file_reloaded_and_verified=true。
- BUG-403 方块 16000 mm³ 打孔后 15214.60184 mm³，memory 修订 2 导出 STL 和 STEP（`75e0aa6d`、`9d7968a6`），显式保存重载（`fb39470b`，saved_file_reloaded_and_verified=true）后修订 3 导出 STL（`db8e740c`），两次独立计算 STL 有向体积均 15223.60876 mm³。真实检查点配不存在的会话名，原生探针拒绝导出且输出目录为空。

离线 C++ 检查覆盖 panel_selection_state、panel_references、panel_fit、loft_precheck_core 和 surface_measure_guard。全量门禁使用 CREO_MCP_TOOL_PROFILE=full 和 tools/dev_check.py，打包绑定单测报告并执行解压冒烟。

## 相对上一正式包核对（上一版本：0.128.9）

| 项目 | 上一版（0.128.9） | 本版（0.128.10） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | SHA256 `e2dcea254fe1216c4a090e6eeee494083ca72971bdd9227ce327dbf72ca3c1ca` | 已重编，SHA256 `e7e8eccf58f7252628f5b53d9183bb4a0f3ebf00064b21c1d9757d528b811a12` | 升级方需使用新 worker 并重连 MCP |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

本轮未复现原始 Restyle 崩溃、原模型 5.26 mm 变形和 0.00413 mm 偏移。未完成纯 UI、回调、连接与提交时序的崩溃归因，以及检索恢复框和 6、8 截面回调正例。未测其他 Creo 版本。
