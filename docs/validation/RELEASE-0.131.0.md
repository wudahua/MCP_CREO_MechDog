# RELEASE-0.131.0 发布记录

上一版本：0.130.3（提交 `033855b937572a538b623634fb1e055ea97293fe`）。本版 **0.131.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 交付 `FEAT-266`、`FEAT-267`、`FEAT-268`。独立 L4 试验 `crosscad-edit-trial/0` 检查改参后原模型能否继续编辑。Pilot #0–#3 已有 Creo 10 回执 23/23，服务能力声明保持 L2。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.131.0

- `MCP_CREO_MechDog-0.131.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.131.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.0-seed-library.zip.sha256`。种子包 SHA256 为 `6a5fc3ecfdbb3a9e8b6941a732d38e15099c2ff69065ec1832af9a4655100c35`。

远端核对将在发布后执行，当前未验证。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-266 | FEAT | 已完成（0.131.0 交付） | 0.131.0 | v0.131.0 | Pilot #0 A/B 孔板 8/8。新增独立改参回执，遇到实例歧义、读回冲突、重生成结果不可靠或通孔完整性异常时拒绝写入。 |
| FEAT-267 | FEAT | 已完成（0.131.0 交付） | 0.131.0 | v0.131.0 | Pilot #1 复合安装板 10/10，Pilot #3 可调间距装配 3/3。增强编译与参数定位，通过六自由度探针检查装配的平移和转动约束。 |
| FEAT-268 | FEAT | 已完成（0.131.0 交付） | 0.131.0 | v0.131.0 | Pilot #2 弯管 2/2。弯管支持圆弧路径 `surface_sweep` 和以 `surface_planar` 为工具的 `trim_surface`。用法向确定保留侧 `keep_side`，单圆弧路径草图用 `autodim` 暴露半径尺寸，支持裁剪、加厚后修改弯曲半径与管径。 |

## 验证与前版核对

开发基线 `fc54e277` 合并 `ddb1b828`。此前实机证据见 CrossCAD-IR [PR #58](https://github.com/wudahua/CrossCAD-IR/pull/58)、[PR #61](https://github.com/wudahua/CrossCAD-IR/pull/61)、[PR #63](https://github.com/wudahua/CrossCAD-IR/pull/63)。本轮未重跑 Creo 10，未重编 `creo_worker.exe` 或常驻回调 DLL。弯管截面内联（`INLINE_SWEEP_SECTION`），不承诺任意路径或任意截面均可编辑。

发布门禁包括 full 模式 `tools/dev_check.py`、洁净检出的 `tools/test_unit.py`、绑定 build/unit_test_report.json 的 `tools/package.py` 五套解压冒烟和独立解压全测。两次种子构建摘要一致。最终统计见主干[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

原生文件沿用 0.130.0，本机 build 摘要与记录一致。

| 文件 | SHA256 |
| --- | --- |
| creo_blend_loader.dll | 654d956e39f115860f3dc8e159a25c27f787898373ba81c9830b1ad75e665a3e |
| creo_blend_sync.dll | f6f13573d4c21d67a6977bf41f085b9187e0dcf7cd9950cfa88aab0c413b37b7 |
| creo_worker.exe | 8d50662e2008689368326e6c9022d60355d1e78e1bf9d48b0181619229f6f1e1 |

首轮开发检查全测 6449 项，跳过 14 项，零失败。风格检查发现 5 个交付文件排版问题，已用 Ruff 格式化并核对语法树一致。复测仅通过进程级忽略规则排除未跟踪的 scratch/，未修改风格基线。
