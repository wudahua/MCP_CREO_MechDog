# MCP_CREO_MechDog 0.131.0

上一版本：0.130.3（提交 `033855b937572a538b623634fb1e055ea97293fe`）。本版 **0.131.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 交付 `FEAT-266`、`FEAT-267`、`FEAT-268`。独立 L4 试验 `crosscad-edit-trial/0` 检查改参后原模型能否继续编辑。Pilot #0–#3 已有 Creo 10 回执 23/23，服务能力声明保持 L2。

- **FEAT-266** Pilot #0 A/B 孔板 8/8。新增独立改参回执，遇到实例歧义、读回冲突、重生成结果不可靠或通孔完整性异常时拒绝写入。
- **FEAT-267** Pilot #1 复合安装板 10/10，Pilot #3 可调间距装配 3/3。增强编译与参数定位，通过六自由度探针检查装配的平移和转动约束。
- **FEAT-268** Pilot #2 弯管 2/2。弯管支持圆弧路径 `surface_sweep` 和以 `surface_planar` 为工具的 `trim_surface`。用法向确定保留侧 `keep_side`，单圆弧路径草图用 `autodim` 暴露半径尺寸，支持裁剪、加厚后修改弯曲半径与管径。

此前实机证据见 CrossCAD-IR [PR #58](https://github.com/wudahua/CrossCAD-IR/pull/58)、[PR #61](https://github.com/wudahua/CrossCAD-IR/pull/61)、[PR #63](https://github.com/wudahua/CrossCAD-IR/pull/63)。本轮未重跑 Creo 10，未重编 `creo_worker.exe` 或常驻回调 DLL。
