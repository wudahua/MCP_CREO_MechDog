# RELEASE-0.160.0 发布记录

上一版本：0.159.0（提交 `7c758e0ab8500237bf52640b3f45979114b55e6a`）。本版 **0.160.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_round.cpp、native/geometry_selectors.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-305`、`BUG-423`、`BUG-424`、`BUG-425`、`BUG-426`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.160.0

- `MCP_CREO_MechDog-0.160.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.160.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.160.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.160.0-seed-library.zip.sha256`。种子包 SHA256 为 `da330e19c81e2a217bdef649fe66e851d0c97f695271ffbf411112d05a81b1af`。

2027-01-02 已验证 Release 507636135 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.160.0 --version 0.160.0` 为 exit 0）。官方全量单测 7018 项、跳过 31 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-305 | FEAT | 已完成（0.160.0 交付） | 0.160.0 | v0.160.0 | 修复 0.153.0 履带滑板车反馈中的核心阻断与契约痛点：升级 C1 curve_pattern 支持单元素 features、开放/闭合 2D 直线+圆弧链、种子平面偏移继承与常规闭合平面种子轮廓（FEAT-305），修复原生 round/chamfer skip_failed 兜底 geometry_selector 解析歧义并增强混合面/单位误填诊断（BUG-423），新增 creo_execute_ir datum_frame_policy 与 Layer 1 迁移提示（BUG-424），修正 180° 精确半圆 ARC_MAJOR_SWEEP 误报与微短边预检告警（BUG-425），并同步更新 creo-modeling Skill 手册（BUG-426）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-423 | BUG | 已完成（0.160.0 交付） | 0.160.0 | v0.160.0 | 修复 0.153.0 履带滑板车反馈中的核心阻断与契约痛点：升级 C1 curve_pattern 支持单元素 features、开放/闭合 2D 直线+圆弧链、种子平面偏移继承与常规闭合平面种子轮廓（FEAT-305），修复原生 round/chamfer skip_failed 兜底 geometry_selector 解析歧义并增强混合面/单位误填诊断（BUG-423），新增 creo_execute_ir datum_frame_policy 与 Layer 1 迁移提示（BUG-424），修正 180° 精确半圆 ARC_MAJOR_SWEEP 误报与微短边预检告警（BUG-425），并同步更新 creo-modeling Skill 手册（BUG-426）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-424 | BUG | 已完成（0.160.0 交付） | 0.160.0 | v0.160.0 | 修复 0.153.0 履带滑板车反馈中的核心阻断与契约痛点：升级 C1 curve_pattern 支持单元素 features、开放/闭合 2D 直线+圆弧链、种子平面偏移继承与常规闭合平面种子轮廓（FEAT-305），修复原生 round/chamfer skip_failed 兜底 geometry_selector 解析歧义并增强混合面/单位误填诊断（BUG-423），新增 creo_execute_ir datum_frame_policy 与 Layer 1 迁移提示（BUG-424），修正 180° 精确半圆 ARC_MAJOR_SWEEP 误报与微短边预检告警（BUG-425），并同步更新 creo-modeling Skill 手册（BUG-426）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-425 | BUG | 已完成（0.160.0 交付） | 0.160.0 | v0.160.0 | 修复 0.153.0 履带滑板车反馈中的核心阻断与契约痛点：升级 C1 curve_pattern 支持单元素 features、开放/闭合 2D 直线+圆弧链、种子平面偏移继承与常规闭合平面种子轮廓（FEAT-305），修复原生 round/chamfer skip_failed 兜底 geometry_selector 解析歧义并增强混合面/单位误填诊断（BUG-423），新增 creo_execute_ir datum_frame_policy 与 Layer 1 迁移提示（BUG-424），修正 180° 精确半圆 ARC_MAJOR_SWEEP 误报与微短边预检告警（BUG-425），并同步更新 creo-modeling Skill 手册（BUG-426）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-426 | BUG | 已完成（0.160.0 交付） | 0.160.0 | v0.160.0 | 修复 0.153.0 履带滑板车反馈中的核心阻断与契约痛点：升级 C1 curve_pattern 支持单元素 features、开放/闭合 2D 直线+圆弧链、种子平面偏移继承与常规闭合平面种子轮廓（FEAT-305），修复原生 round/chamfer skip_failed 兜底 geometry_selector 解析歧义并增强混合面/单位误填诊断（BUG-423），新增 creo_execute_ir datum_frame_policy 与 Layer 1 迁移提示（BUG-424），修正 180° 精确半圆 ARC_MAJOR_SWEEP 误报与微短边预检告警（BUG-425），并同步更新 creo-modeling Skill 手册（BUG-426）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.159.0` 的交付边界：修复 0.153.0 履带滑板车反馈中的核心阻断与契约痛点：升级 C1 curve_pattern 支持单元素 features、开放/闭合 2D 直线+圆弧链、种子平面偏移继承与常规闭合平面种子轮廓（FEAT-305），修复原生 round/chamfer skip_failed 兜底 geometry_selector 解析歧义并增强混合面/单位误填诊断（BUG-423），新增 creo_execute_ir datum_frame_policy 与 Layer 1 迁移提示（BUG-424），修正 180° 精确半圆 ARC_MAJOR_SWEEP 误报与微短边预检告警（BUG-425），并同步更新 creo-modeling Skill 手册（BUG-426）。 含 C++ 原生变更（native/generic_round.cpp、native/geometry_selectors.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
