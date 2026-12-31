# RELEASE-0.140.0 发布记录

上一版本：0.139.1（提交 `13c289df30a03e9816ccc9ee594cb98f64512f5e`）。本版 **0.140.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python / 示例 / 单测 / 文档变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。正式收口并归档 `FEAT-271`（阶段 5 PS5 DualSense Benchmark V1 / V2 / V3 / V3.1 全部 Creo 10 实机闭环）。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.140.0

- `MCP_CREO_MechDog-0.140.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.140.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.140.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.140.0-seed-library.zip.sha256`。种子包 SHA256 为 `bd75f13ae436bb077d35d9ae63b15529a50d6e69a11e6b2f6b2a2de6e323abb0`。

2026-12-31 已验证 Release 504805804 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.140.0 --version 0.140.0` 为 exit 0）。官方全量单测 6718 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-271 | FEAT | 已完成（0.135.0–0.140.0 分阶段交付并归档至 `docs/BACKLOG_COMPLETED.md`） | 0.140.0 | v0.140.0 | 阶段 5 交付 PS5 DualSense Benchmark V1/V2/V3/V3.1 冻结断言、离线核验套件、单测与 Creo 10 全流程实机验收（V1 旗舰白模 `Rmin=2.590 mm` 与 `2.0 mm` 抽壳；V2 42 步零硬编码双色总装 0 干涉；V3 双摇杆/按键/分型/131 面 DFM 与 7 参 17 次同模型改参；V3.1 流线曲面融合总装、527 处中框座面 `<0.001 mm` 贴合、42° 斜面开孔与流线整壳总宽/下垂同模型改参）。Creo 10 Fail-Closed 边界均已留痕。详见[工作卡](../work-items/FEAT-271_INDUSTRIAL_SURFACE.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.139.1` 的交付边界：合入 `codex/feat-271-ps5-v31`（`0ea6b801`，包含 V1 `5f95cc02`、V2 `47d8be75`、V3 `8b27b1ac` 与 V3.1 `0ea6b801`）并归档 `FEAT-271`。纯 Python / 示例 / 单测 / 文档变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

实机验证（Windows x64 / **Creo Parametric 10.0.0.0**，`release_numeric=42`）：
- **Benchmark V1**：三前置小样全通（含 `v0.139.0` `seam_plane` 合并后中缝复验 `33/33`、`0.0°`）；完整单色流线白模 `v1_checks.complete() == True`（中缝 `1.21×10⁻⁶°`、10 面 `Rmin=2.5896 mm` 旗舰 `pass`、`2.0 mm` 抽壳与 4 点壁厚 `[2.0187, 2.0008, 2.0187, 2.0008] mm`、外包络 `160.000 × 106.166 × 65.033 mm`、四视图目视通过）。
- **Benchmark V2**：`complete_v2() == True`（42 写操作、7 次跨重载、零硬编码 ID、15/15 写作业重载通过、触摸板 `12.000°` / `62×52×36 mm`、ProFit 精确干涉 0 对、OCCT 间隙 `0.4836 / 2.8836 / 0.4000 mm`、四视图目视通过）。
- **Benchmark V3**：`complete_v3() == True`（双摇杆 `(±21, -4, 14)` `Ø19/Ø27`、右侧四动作键孔与左侧十字键、上下壳 `0.400 mm` 分型、ProFit 精确干涉 0 对、STEP 4 实体体积偏差 `<0.01%`、131 面完整 `+Z/-Z` 拔模报告、7 项核心驱动 17 次同模型改参恢复全通）。
- **Benchmark V3.1**：在 V2 流线白壳原生副本上完成流线上下分壳、布尔减曲面底座黑中框（527 处座面测点 `<0.001 mm` 贴合、220 处翼面偏差 `<0.001 mm`）、42° 斜面开孔、双套 DFM 拔模（原生 + 独立 STEP 100/100 & 42/42）及 7 项 17 次同模型改参（含流线整壳总宽 `155/165/160 mm` 与握把下垂 `34/42/38 mm`），总装 `PS5_V31_ASSEMBLY` 在 Creo 10 实机打开核对无阻塞。
- **离线定向单测**：`test_ps5_dualsense_reference.py`、`test_ps5_v1.py`、`test_ps5_v2.py`、`test_ps5_v3.py`、`test_ps5_v31.py` 共 20/20 通过。
- **未测范围**：Creo 9 与 Creo 12.4.0.0 未执行本版实机；V3/V3.1 存在拔模负角不判可直接量产开模；总装为组件快照未测源件改参后总装自动跟随；P1 中段长轴由独立截面试件验证；既有 Creo 10 Fail-Closed 能力继续保持拒绝。
