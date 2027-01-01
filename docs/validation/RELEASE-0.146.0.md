# RELEASE-0.146.0 发布记录

上一版本：0.145.0（提交 `f6f72530bfd60b7be6f201769c2c57f437071af8`）。本版 **0.146.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/quilt_merge.cpp、native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-285`、`BUG-417`、`FEAT-286`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.146.0

- `MCP_CREO_MechDog-0.146.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.146.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.146.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.146.0-seed-library.zip.sha256`。种子包 SHA256 为 `d37cc981ecdcfb27a0de042c96b36e2f3b01fb02fc8f2266e193ed2a33358f4d`。

2027-01-01 已验证 Release 505974208 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.146.0 --version 0.146.0` 为 exit 0）。官方全量单测 6796 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-285 | FEAT | 已完成（0.146.0 交付） | 0.146.0 | v0.146.0 | 升锁 CrossCAD-IR v1.4.2，严查曲面方向、未标定连续性与显式缝合容差（原生 quilt_merge 复测间距与剩余自由边统计），并更新 SURFACE_INTEROP_PLAYBOOK.md 至 v2.0；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-417 | BUG | 已完成（0.146.0 交付） | 0.146.0 | v0.146.0 | 合入 PR #37（FEAT-201 后续）：配置读取兼容 UTF-8 BOM 并对非法类型 fail-closed 拒写，区分 preference_saved 与 registry_published 并在启动协调期/compact 视图保留 autostart_configuration，creo_session_id 与 allow_resident_callback_autostart 移出原生编译缓存指纹；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-286 | FEAT | 已完成（0.146.0 交付） | 0.146.0 | v0.146.0 | 合入 PR #38（MD02）：在默认 compact 模式暴露 creo_list_session_models、creo_adopt_current_model 与新增只读 creo_inspect_stl（compact 21→24，full 130→131），会话清单按路径/摘要/就绪修订回填 managed_revision，本地 STL 检查支持二进制与单实体 ASCII、128 MiB/200 万面上限与防 TOCTOU 分页；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.145.0` 的交付边界：合入 PR #37（BUG-417）、PR #38（FEAT-286）与本地曲面互转分支（FEAT-285）：升锁 CrossCAD-IR v1.4.2 并严查曲面方向、未标定连续性与显式缝合间距（原生 quilt_merge 复测间距并统计剩余自由边），更新 SURFACE_INTEROP_PLAYBOOK.md 至 v2.0；修复回调自动启动配置的 UTF-8 BOM 读取、注册诊断与加载器缓存复用；在默认 compact 模式暴露会话模型发现与当前模型接管并新增只读 creo_inspect_stl 工具（compact 21→24，full 130→131）。 含 C++ 原生变更（native/quilt_merge.cpp、native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
