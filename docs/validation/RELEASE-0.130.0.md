# RELEASE-0.130.0 发布记录

上一版本：0.129.0（提交 `1ba7168988946fd7efbf59f5de103d7a35f0cc2e`）。2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇。本次含 C++ 原生变更，已重编 `creo_worker.exe` 与常驻回调 DLL。

## 交付摘要（Wave 1 Creo 10 回归修复）

- `BUG-404`（R-T01）：识别 Creo 10 崩溃恢复/安全警告弹窗并在 `compact`/`full` 返回 `blocking_dialogs`；提交新作业前实时拦截（不建作业、不调执行器、不自动点击，`busy` 优先）；运行中作业查询透出 `blocking_dialogs` 与 `ui_blocking_hint`。
- `BUG-405`（R-T02）：修复 83 点闭合周期三次 B 样条（默认尺寸与全 1 权重 `autodim`）`surface_fill` 端盖失败，Python 归一化一致正权重并按 `1e-9 mm` 对齐首尾点，原生同步容差判断。
- `BUG-406`（R-T03）：统一 Creo 10 `surface_loft` `resident_panel` 截面/导线引用（`label`/`feature_id` 整数与字符串/数字标签 + `open_confirmed:true`）及一致错误提示。
- `BUG-407`（R-T04）：Python 与原生 `write_stl()` 双层前置拒绝纯曲面 STL 导出（`STL_REQUIRES_ACTIVE_SOLID`），引导导出 STEP 或先实体化。
- `DEV-148`（R-T05）：保留原始计数并新增 `inspection_summary.single_material_solid` 及 `single_material_solid_reason`，`lump_connectivity.h` 补充边端点包络采样。
- `BUG-408`（R-T06）：清理临时 `.ibl` 文件过时能力与工具说明，明确内存 `PRO_INTF_NEUTRAL` 直建与宏展开口径。
- `DEV-149`（R-T07）：新增无警告成功 `compact` 回执压缩 `_slim_clean_success_compact()`，8 步 `21,390 B → 11,414 B`（-46.6%），12 步 `28,854 B → 15,804 B`（-45.2%）。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.0

- `MCP_CREO_MechDog-0.130.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.130.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.0-seed-library.zip.sha256`。确定性种子包两次构建 SHA256 均为 `bcf7b427a04df9ecdc1ff4d7fbab6c7d54fc5c9f34eebf86dbede3e886e7b7dc`。

远端核对通过。Release `501913923` 于 `2026-12-29T05:29:57Z` 正式发布。发布时远端 main、本地及远端附注标签 `v0.130.0`（对象 `3219c024a064a1b2b0c7fcb2a9d2f2229342ef21`）均指向 `dac8ce5a5269b041b485b972123c2512ee30917b`。

核对时间 `2026-12-29T05:30:29Z`（北京时间 `2026-12-29T13:30:29+08:00`）。`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.130.0` 与 `python tools/check_release_assets.py --tag v0.130.0` 均为 exit 0。四件下载内容与本地构建逐字节相同，两份 sidecar 及正文中的 ZIP 摘要核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.130.0-seed-library.zip` | 672554 | `bcf7b427a04df9ecdc1ff4d7fbab6c7d54fc5c9f34eebf86dbede3e886e7b7dc` |
| `MCP_CREO_MechDog-0.130.0-seed-library.zip.sha256` | 108 | `aa5f609153918bdaf1da8ed387be9064429d27d8b244ed3c7867fe62e823d367` |
| `MCP_CREO_MechDog-0.130.0-source.zip` | 6923532 | `2e29a186d1d0c768afc854ab7c26b6ad31e225af39fd84d39711162a3ff0e630` |
| `MCP_CREO_MechDog-0.130.0-source.zip.sha256` | 102 | `070e62f7bf1e8f7e4e2a1cc0f063c2bfd0f8e9f03c094df053d000beed9dab09` |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-404 | BUG | 已完成（0.130.0 交付） | 0.130.0 | v0.130.0 | 崩溃恢复/安全警告弹窗检测与提交前拦截，Creo 10 真实 `检索` 恢复框 + `s57` 通过。 |
| BUG-405 | BUG | 已完成（0.130.0 交付） | 0.130.0 | v0.130.0 | 闭合周期 B 样条 `surface_fill` 端盖修复，4 正例 + 1 反例 + `s58` 通过。 |
| BUG-406 | BUG | 已完成（0.130.0 交付） | 0.130.0 | v0.130.0 | 统一 `resident_panel` 放样截面/导线引用与错误提示，8 拒收 + 8 接受 + `s59` 通过。 |
| BUG-407 | BUG | 已完成（0.130.0 交付） | 0.130.0 | v0.130.0 | 纯曲面 STL 导出前置拒绝 `STL_REQUIRES_ACTIVE_SOLID`，4 实体正例 + `s60` 通过。 |
| DEV-148 | DEV | 已完成（0.130.0 交付） | 0.130.0 | v0.130.0 | 新增 `inspection_summary.single_material_solid` 判定，`solidify`/`thicken`/双体/纯曲面 + `s61` 通过。 |
| BUG-408 | BUG | 已完成（0.130.0 交付） | 0.130.0 | v0.130.0 | 清理临时 `.ibl` 过时说明，`test_spatial_curve_capability_docs.py` 3/3 通过。 |
| DEV-149 | DEV | 已完成（0.130.0 交付） | 0.130.0 | v0.130.0 | 无警告成功 `compact` 回执压缩 45.2%–46.6%，`test_compact_receipt_size.py` 4/4 通过。 |

## 验证与前版核对

- 开发基线：`main @ c99f0cc0a25f762fc2faeda44d6f1d68db7848b2`（`v0.129.0` tag `1ba7168988946fd7efbf59f5de103d7a35f0cc2e`）。
- 实机环境：Windows x64 / Python 3.12.10 / Creo Parametric 10.0.0.0（`release_numeric=42`）。
- 离线门禁：使用 full 工具集运行 `tools/dev_check.py`，全量单测通过，6415 项，跳过 14 项，无失败或错误，0 风格回归（`run_id='f640289cb32543b98683c80edb1ae803'`，`checked_source_sha256='13364aa61d9728131a82ee350112450e0474f348fba00722f0f7d1780fe60fb7'`，`source_fingerprint='c7bbcd1e9c7e90238500eaefebd01c5673a37470ee8035092591807a47fc1d15'`）。`tools/package.py` 通过五套解压冒烟（1519 文件）。解压目录独立虚拟环境全量单测通过，6407 项，跳过 28 项，无失败或错误（`run_id='e7523cc1b20044399e87e7417bf55abf'`）。
- 公开 MCP 黑盒新增 `s57`–`s61`（共 61 场景）：`s57`/`s59`/`s60`/`s61`（run `2a7356`）与 `s58`（run `7d6e78`）全部通过。
- 未测范围：Creo 9 / Creo 12.4 未重测。

| 文件 | 本机 SHA256 |
| --- | --- |
| creo_blend_loader.dll | 654d956e39f115860f3dc8e159a25c27f787898373ba81c9830b1ad75e665a3e |
| creo_blend_sync.dll | f6f13573d4c21d67a6977bf41f085b9187e0dcf7cd9950cfa88aab0c413b37b7 |
| creo_worker.exe | 8d50662e2008689368326e6c9022d60355d1e78e1bf9d48b0181619229f6f1e1 |
