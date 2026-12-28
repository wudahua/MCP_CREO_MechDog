# RELEASE-0.128.9 发布记录

- **版本**：`0.128.9`（PATCH）- 上一版本：`0.128.8`（Tag `v0.128.8`，Commit `10c0ef7b42fa190ac76ea47f71dded8bb9588db3`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.9
- **远端核对状态**：已验证（`2026-12-28T13:17:21Z`，Release `500902248`，Tag `v0.128.9` -> `09c48f97773c22a836a51c7aaeb9fcfea5bde8c7`，`tools/check_release_assets.py --tag v0.128.9` 返回 `exit 0`）。
- **原生构建**：Creo 10 SDK，修改 `native/spatial_curve.cpp`、`native/spatial_curve_math.h`、`native/stl_export.h`、`native/stl_export_io.h`、`native/stl_file_check.h`、`native/generic_shell_export.cpp`，已重编 `creo_worker.exe`（SHA256 `e2dcea254fe1216c4a090e6eeee494083ca72971bdd9227ce327dbf72ca3c1ca`）。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.9-source.zip`（SHA256 `37bed8d0fe3feb46612ef15c21e1fe3466e1b797e02b3de26d3bdb7b7bb58dff`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.9-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.9-seed-library.zip`（确定性 SHA256 `68162f2f79ec61bb9437df4234dbad4d7e16b53d758c084528ef872bcffd147b`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.9-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-399 | BUG | 已完成（0.128.9 交付） | 0.128.9 | v0.128.9 | 空间曲线改用内存 `PRO_INTF_NEUTRAL` C2 三次 B 样条直建（零外部 `.ibl` 与零 ATB 链接），自动去重首尾重复点并实测端点间隙/切矢夹角，未闭合 Fail-Closed。 |
| BUG-400 | BUG | 已完成（0.128.9 交付） | 0.128.9 | v0.128.9 | 常规模型 STL 导出默认路由至 Creo 官方边共享 `ProIntfSliceFileWithOptionsMdlnameExport`；`per_surface` 补齐 `PRO_SURF_ORIENT_IN` 朝向、防宏观边界环封盖守卫与分量多数投票；`file` 输出轻量拓扑审计（欧拉数/水密/开边/非流形边）。 |

## Creo 10.0.0.0 实机验收摘要

- **`BUG-399` 空间曲线与零 ATB 外链**（离线 `SPATIAL_CURVE_MATH_OK cases=6`；实机 `saved_file_reloaded_and_verified=true`）：
  - R25 40 唯一点闭合圆（`bug399_c40`）：`curve_length_mm=157.07949911588432`、`endpoint_gap_mm=0.0`、`endpoint_tangent_angle_deg=0.0`、`max_point_error_mm=2.12e-14`、`atb_linked=false`、`external_reference=false`、`temp_ibl_removed=null`。
  - R25 41 重复起点闭合圆（`bug399_c41`）：`input_repeated_start=true`，弧长与 40 点完全一致（`157.07949911588432 mm`），`endpoint_gap_mm=0.0`、`atb_linked=false`。
  - 5 点三维开放样条（`open3d` len `50.0875 mm`）+ 下游 `sweep`（体积 `629.425 mm³` vs 理论 `629.418 mm³`）、2 点直线（`30.0 mm`、`max_point_error_mm=0.0`）、`curve_from_surface_uv(closed=true)`（len `62.8297 mm`、间隙 `0.0`、夹角 `0.0°`、`max_point_error_mm=6.94e-15`）、`helical_sweep`（`568.340 mm³`、`atb_linked=false`）、跨计划 `mirror` 回放（`1595.732 mm³`、`atb_linked=false`）全过。
  - 可移植性核查：源目录及拷贝目录 `.ibl` 文件数 `0`，重启 daemon 后重载再生成功（`inspection_source=saved_reloaded`），Creo trail 文件零 ATB/IBL/参考丢失错误。
- **`BUG-400` STL 导出、防孔洞封盖与拓扑审计**（离线 `STL_EXPORT_OK cases=31`、`STL_FILE_CHECK_OK cases=11`、`STL_MESH_CHECK_OK cases=12`）：
  - GT1（`through_all`）与 GT2（`blind depth=32`）多孔法兰默认 `official_file`（`2.995s` / `3.492s`）：`volume_check="passed"`、`vol_rel_err=0.126%`、`euler_number=-8`、`is_watertight=true`、`open_boundary_edges=0`、`non_manifold_edges=0`、Z=0/Z=30 孔内封盖三角片 `0`/`0`、中心孔壁径向点积 `-0.9994`、Z=30 朝上面积 `975.483 mm²`（理论 `977.035 mm²`）。
  - 薄壁件（`vol_rel_err=3.99e-16`、`euler=2`）、内腔件（`vol_rel_err=0.0`、`euler=4`、内腔法向点积 `-0.904534` 精确等于 `-3/√11`）、小孔板 R0.5 mm（`vol_rel_err=0.020%`、`euler=0`、封孔 `0`）、多实体 2 块（`vol_rel_err=2.27e-16`、`euler=4`）全过。

## 相对上一正式包核对（上一版本：0.128.8）

| 项目 | 上一版（0.128.8） | 本版（0.128.9） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | SHA256 `6a1082f4029b0e55909277def4350fdc621c78040874d35140aec1f711aab625` | 已重编，SHA256 `e2dcea254fe1216c4a090e6eeee494083ca72971bdd9227ce327dbf72ca3c1ca` | 升级方需使用新 worker 并重连 MCP |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

发布条件为全量单测通过，打包工具强制核验报告与源码指纹并执行解压冒烟。

未测范围：`MECHDOG_STL_PER_SURFACE=1` 未穿透 `generic_bridge` 净化环境进行 GT1 实机复跑（已通过 `test_stl_export.cpp` 离线单测覆盖）；14 m 超大船体比例路径未做本轮实机耗时回归；未测 Creo 9/12、SolidWorks 和 CATIA。
