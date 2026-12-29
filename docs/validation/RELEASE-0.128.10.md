# RELEASE-0.128.10 发布记录

- **版本**：`0.128.10`（PATCH）- 上一版本：`0.128.9`（Tag `v0.128.9`，Commit `09c48f97773c22a836a51c7aaeb9fcfea5bde8c7`）
- **发布日期**：2026-12-29
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.10
- **远端核对状态**：已验证（`2026-12-29T01:07:47Z`，Release `501696922`，Tag `v0.128.10` -> `5b1279f562c953264324dfb28b76f531c883ff39`，`tools/check_release_assets.py --tag v0.128.10` 返回 `exit 0`）。
- **原生构建**：Creo 10 SDK，已重编 `creo_worker.exe`（SHA256 `eac21d954261202d080fa5f4040201f44fe960c7843f22aca01e52e00171b87c`）。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.10-source.zip`（SHA256 `e70b07aa9ad2ec5e78b2d4c0afda0c77d9fe94d8b851316a3dd52c12223a441b`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.10-source.zip.sha256` 中（包内不记录自身 SHA256）。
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

离线 C++ 检查覆盖 panel_selection_state、panel_references、panel_fit、loft_precheck_core 和 surface_measure_guard。发布条件为全量单测通过。全量门禁使用 CREO_MCP_TOOL_PROFILE=full 和 tools/dev_check.py，冻结提交 `d4062052` 的全量门禁通过，共运行 6373 项，跳过 15 项，失败与错误均为 0。单测报告运行 ID 为 `ec4db7e494584b53b7ff2c010f917747`。打包绑定单测报告并执行解压冒烟。

## 相对上一正式包核对（上一版本：0.128.9）

| 项目 | 上一版（0.128.9） | 本版（0.128.10） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | `68d9a837814b2c11aeb289f5384b42ba6fb5ecf13199e898e3422a7a053413e1` | `7d9365d00328fb605691e380ab884fdf35c5843511a7bec7ed4ba71c6dda67eb` | 面板头文件变更，重编回调并复核实时身份 |
| `creo_worker.exe` | SHA256 `e2dcea254fe1216c4a090e6eeee494083ca72971bdd9227ce327dbf72ca3c1ca` | 已重编，SHA256 `eac21d954261202d080fa5f4040201f44fe960c7843f22aca01e52e00171b87c` | 升级方需使用新 worker 并重连 MCP |
| `protk.dat` / 注册表路径 | 取决于部署目录 | 原目录加载器指纹未变 | 迁移目录须重新核对注册路径，勿混用其他目录的 DLL |

最终 worker 对应代码 `d4062052`。本机 loader SHA256 为 `cb7cdb450cbe5b3102d98f15a4970b50ee4ca598d35eb44da90a8ada529308b5`，回调为 `9344d1ac6979be6810bd08608bae4d4f9b251e79925af8255f4cb3231a3a5e3d`。原会话装载旧回调，实时身份检查拒绝。两次正常退出前均重新核实会话清单与修改状态，未修改用户模型。最终会话 PID 19312，回调加载和初始化均返回 0，身份核对 live_identity_verified。

### 2026-12-29 冻结代码复验

- BUG-401 从主页开始，6 个标签截面作业 `393282e8` 生成 2125 mm²。激活另一模型 `82e56ffd` 后，8 截面交替传入数字字符串与 feature_id，作业 `23c3f62d` 生成 3045 mm²。两次选中数与截面数一致，单一开放面组，保存重载后 is_current=true。故意在追加草图后引用缺失标签的 `b20ea12f` 已核验检查点恢复。
- BUG-403 三条 curve_from_points 在 Creo 10 是 PRO_FEAT_IMPORT。先前作业 `c31647f2` 被错误拒绝，修复后 `61b73346` 生成 800 mm² 面组。三次放样都有 PANEL_EXIT_WAIT_TIMEOUT 的 30 秒等待，随后核对到面板已关闭，三次均 saved_file_reloaded_and_verified=true。错误类型 `9bb24a89`、同一特征的别名与 ID 重复 `c612abac` 均在面板打开前拒绝，保留模型可用状态。跨模型对象在协议层拒绝，裸数字按本模型解析。
- BUG-403 实测内存修订 2 导出 STL `96e41f7e`、STEP `352883b4`，显式保存重载 `ead0c747` 后修订 3 导出 STL `c9b13954`。两份 STL 字节一致，实算体积 15223.6087605 mm³，均未由导出触发保存。
- BUG-402 再跑 12 组全部通过。闭合样条及周期 B 样条双端盖实体化作业 `c0d7b0df`、`f044e612` 均核验保存重载。

本轮未复现原反馈中的 Restyle 退出崩溃、5.26 mm 变形和 0.00413 mm 偏移。实测覆盖安全警告、回调加载、连接和连续提交。恢复框分类以离线测试验证，未主动制造损坏或异常退出。缺少原始纯 UI 复现，无法归因 Restyle 崩溃。未测其他 Creo 版本。
