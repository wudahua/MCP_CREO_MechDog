# RELEASE-0.152.0 发布记录

上一版本：0.151.0（提交 `8dd48fd7ef7bc167dde17a627c6a057079f12774`）。本版 **0.152.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-292`、`FEAT-293`、`FEAT-294`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.152.0

- `MCP_CREO_MechDog-0.152.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.152.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.152.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.152.0-seed-library.zip.sha256`。种子包 SHA256 为 `3ba84a93b28f884ee3a33e822ed183c2d5f75dae86b17b73d319bd029e529261`。

2027-01-02 已验证 Release 506653909 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.152.0 --version 0.152.0` 为 exit 0）。官方全量单测 6903 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-292 | FEAT | 已完成（0.152.0 交付） | 0.152.0 | v0.152.0 | MD06 第三批（#45）新增离线 Python 函数 build_registered_hole_group_plan，将平移/倾斜/翻转圆盘配准到局部坐标并按实测非规则孔群生成逐孔可编辑的原生孔计划，默认仅预检；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-293 | FEAT | 已完成（0.152.0 交付） | 0.152.0 | v0.152.0 | MD06 第四批（#46）新增离线函数 build_mixed_hole_plan 识别同盘通孔、平底盲孔、平底沉孔与锥形沉头孔并生成独立原生孔计划，同时修复不等分段圆环的壁面分组；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-294 | FEAT | 已完成（0.152.0 交付） | 0.152.0 | v0.152.0 | MD06 第五批（#47）新增离线函数 build_stepped_bore_plan，按双面孔与多级阶梯孔生成分级原生孔计划，支持贯穿阶梯孔、单侧盲孔与保留隔层的相对盲孔；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.151.0` 的交付边界：合入 MD06 第三至五批功能（PR #45、#46、#47），支持倾斜/翻转圆盘自动配准与非规则通孔群、同盘混合孔型（通孔/平底盲孔/平底沉孔/锥形沉头孔）及双面孔与多级阶梯孔的原生孔规划。纯 Python 变更，从 0.151.0 升级无需重编 creo_worker.exe 或回调 DLL。 纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
