# MCP_CREO_MechDog 0.146.0

上一版本：0.145.0（提交 `f6f72530bfd60b7be6f201769c2c57f437071af8`）。本版 **0.146.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/quilt_merge.cpp、native/generic_inspection.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-285`、`BUG-417`、`FEAT-286`。

- 升锁 CrossCAD-IR v1.4.2，严查曲面方向、未标定连续性与显式缝合容差（原生 quilt_merge 复测间距与剩余自由边统计），并更新 SURFACE_INTEROP_PLAYBOOK.md 至 v2.0。（`FEAT-285`）。
- 合入 PR #37（FEAT-201 后续）：配置读取兼容 UTF-8 BOM 并对非法类型 fail-closed 拒写，区分 preference_saved 与 registry_published 并在启动协调期/compact 视图保留 autostart_configuration，creo_session_id 与 allow_resident_callback_autostart 移出原生编译缓存指纹。（`BUG-417`）。
- 合入 PR #38（MD02）：在默认 compact 模式暴露 creo_list_session_models、creo_adopt_current_model 与新增只读 creo_inspect_stl（compact 21→24，full 130→131），会话清单按路径/摘要/就绪修订回填 managed_revision，本地 STL 检查支持二进制与单实体 ASCII、128 MiB/200 万面上限与防 TOCTOU 分页。（`FEAT-286`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.146.0.md)。
