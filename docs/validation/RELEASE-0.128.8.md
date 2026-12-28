# RELEASE-0.128.8 发布记录

- **版本**：`0.128.8`（PATCH）- 上一版本：`0.128.7`（Tag `v0.128.7`，Commit `7df6f045c755f82671c8b878aef6e32dc6407185`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.8
- **远端核对状态**：Release `500825882`，Tag `v0.128.8`（附注标签对象 `a064de9dceedd1a7c319aa6b575ba621128a5534`）指向 `10c0ef7b42fa190ac76ea47f71dded8bb9588db3`，发布时间 `2026-12-28T12:13:13Z`。四附件核验通过（`tools/check_release_assets.py --tag v0.128.8` exit 0），见 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md)。
- **原生构建**：Creo 10 SDK，修改 `native/assembly_constraints.cpp`、`native/constraint_names.h`、`native/generic_api.h`，已重编 `creo_worker.exe`（SHA256 `6a1082f4029b0e55909277def4350fdc621c78040874d35140aec1f711aab625`）。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.8-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.8-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.8-seed-library.zip`（确定性 SHA256 `a8298b65b1051a0aba304333269454bc134356b86033dfb419320691ec20c02e`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.8-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-262 | FEAT | 已完成（0.128.8 交付） | 0.128.8 | v0.128.8 | 适配 CrossCAD-IR PR #40 两套 CATIA 二期进阶装配包：方向推断原点 `datum_plane`、嵌套 `sub/leaf` 原点基准路径重写、`tangent` 柱面轴心锚点避缝壁点派生，并将原生 `angle` 切至 `PRO_ASM_ALIGN_NODEP_ANGLE`（type 30）。Creo 10 `final_reload` 均 `PASS_CORE_STRICT`。 |

## Creo 10.0.0.0 实机验收摘要

- **`catia_nested_subasm_datum_assembly`**（`model_id=1d542cfeaf5841a4ba576467b5be50d9`，零件作业 `72d402498710494c93768b04841d9b19` / `2db5da51955c4f45a5f1fef1b30fbc7f`，子装配作业 `f2495ebfc5a840a99cdc26619b86eaf3` / `3ba50e0f5fc14496ba84f987683b0e88`，顶层作业 `c6014f7c330b4a50b1ad9558253bae89` / `2841b22e6915449381406d0805c055ac`，质量作业 `a681fc6e95e040ff925510d5fced724e`）：`final_reload` **`PASS_CORE_STRICT`**，`volume_rel=2.470093122258315e-09`、`surface_area_rel=1.6658846636009295e-09`、`bbox_abs_m=0.0`、`cg_dist_m=1.030869142999713e-08`；配合 `4/4` 求解通过，位姿误差 `<= 1.41e-23 m` / `0.0°`。
- **`catia_tangent_angle_assembly`**（`model_id=e0c3a85537bf4d0f9f3d1f1faaf00ed2`，零件作业 `ec3e3159b0e64ceca55ee3b91d7e1c98` / `57e8bc52bb4946789ab2da5a0d0a3688` / `fab2c22d6512412b9849ad0688f64cda`，固定位姿作业 `9900c84ad66e42b09439fd701d0b50ce`，终态配合作业 `8e4bb0560a6e436b9b0727c8d4da41d8`，质量作业 `29064837ad4f4b9cb1ea8e1abb618708`）：`final_reload` **`PASS_CORE_STRICT`**，`volume_rel=1.1763355739475623e-09`、`surface_area_rel=7.63167968791702e-09`、`bbox_abs_m=1.0280609130872143e-06`、`cg_dist_m=3.599715406789064e-08`；配合 `7/7` 求解通过（`angle` 30° 探针实测 `29.999999999999996°`、误差 `3.55e-15°`），位姿误差 `<= 1.41e-23 m` / `0.0°`。

## 相对上一正式包核对（上一版本：0.128.7）

| 项目 | 上一版（0.128.7） | 本版（0.128.8） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | SHA256 `873f9ff77e40b29c8116f90ae085052ebebda5c74f1ecd1a68727e7a3149943d` | 已重编，SHA256 `6a1082f4029b0e55909277def4350fdc621c78040874d35140aec1f711aab625` | 升级方需使用新 worker 并重连 MCP |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

全量单测通过，6366 项，失败 0，错误 0，跳过 14，耗时 `431.078s`。源码包解压后通过 5 组冒烟测试（1489 文件）。绑定报告 `run_id=e2f958587fac41db9da46e697c20ac42`，`source_fingerprint=ca82b79e7155bee0b380a3b69bc75892a2c3fff47deacf4d3c0cea3385dcc38f`。

未测 Creo 9/12、SolidWorks 和 CATIA。
