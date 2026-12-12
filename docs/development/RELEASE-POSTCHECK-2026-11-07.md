# 发布后附件核对记录（2026-11-07）

本文件补记 DEV-075 指出的缺口：`RELEASING.md` 第 7 步要求「发布后用 `gh release view` 或 `tools/check_release_assets.py --tag <tag>` 核对远端恰有四个附件、两个 sidecar 与对应远端 ZIP 摘要一致，核对结果写入发布记录」，但此前只在各版 `RELEASE-*.md` 里记结论，没有可复核的发布后留存。原有小节记录**发布之后**对远端实际对象的重新下载与重算结果；2026-11-08新增小节另标历史索引、外部元数据和未核验事实；发布前的本地打包、CI 与验收结论仍以各版版本说明和发布记录为准。

## v0.70.0（2026-12-12，打包时点）

交付 2 张工作卡（公开工具 130，内置种子 12 枚）：无引用解析草图平面（`origin+normal/u_axis/v_axis` 直建）、多点 `datum_points` 单点名给 `through_points` 引用、`round` 统一逐边回执 `per_edge` 与 `full_round` 失败双边边距/共享面诊断、`creo_get_job` 单条超预算 op 降级摘要与 `operations_result[i]` 字段子树分页、`edge_filter` 二面角范围与共面边排除、`mirror` 跨任务已有拉伸特征 3D 镜像重放、`merged_counts.logical_edges`、允许归档 `failed` 模型、P3 易踩坑修复及 `creo-modeling` 调用端建模 skill。[版本说明](../release-notes/RELEASE_NOTES_0.70.0.md) · [发布记录](../validation/RELEASE-0.70.0.md)

- `MCP_CREO_MechDog-0.70.0-source.zip`
- `MCP_CREO_MechDog-0.70.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.70.0-seed-library.zip`
- `MCP_CREO_MechDog-0.70.0-seed-library.zip.sha256`

种子包 SHA256 为 `3faaf0ebfe61a825a45aa54a5ecc9a2dcd0a0de997aa0862985be008ea361e75`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.70.0)

### v0.70.0 发布后核对

2026-12-12（UTC `2026-12-12T15:02:30Z` / 北京时间 `2026-12-12T23:02:30+08:00`）核对 GitHub Release（Release `479564594`，发布于 `2026-12-12T15:00:32Z`，非草稿、非 Pre-release，远端附注标签 `43617228f8023d382e913fc363bf993b4f3ed695` 解引用为目标提交 `bb4abcedb948c812bc627314c48b9de2729a2d50`）：四附件与 Release 正文均已通过 `gh release download v0.70.0` / `gh api` 从远端逐个下载复核，`tools/check_release_assets.py --tag v0.70.0 --dir ... --body-file ...` 退出码 0，输出 `local_verified: four assets present; both sidecars match (version 0.70.0); release body self-proof verified`（直接运行 `urllib` 遇瞬时 SSL EOF，经 `gh` 通道核验通过）。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.70.0-source.zip` | 7,119,247 | `57a718842ec93c1485d01cbfa3e8f0fc05693afc47b6f4ad401a4fbbf4522ebf` |
| `MCP_CREO_MechDog-0.70.0-source.zip.sha256` | 101 | `4aa8836bf29a4eba4cc32c8b93c1c9e23458783dac2d3fe072d4a77f41679b07` |
| `MCP_CREO_MechDog-0.70.0-seed-library.zip` | 672,493 | `3faaf0ebfe61a825a45aa54a5ecc9a2dcd0a0de997aa0862985be008ea361e75` |
| `MCP_CREO_MechDog-0.70.0-seed-library.zip.sha256` | 107 | `70c053348ea732f769d18d4723acb12cf73ba1b8170c0bca8f9fe32c2c355786` |

- `MCP_CREO_MechDog-0.70.0-source.zip`
- `MCP_CREO_MechDog-0.70.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.70.0-seed-library.zip`
- `MCP_CREO_MechDog-0.70.0-seed-library.zip.sha256`

工作树 `bb4abced` 上 `tools/test_unit.py`（run_id `0c69924e5efa426bae7a46ba40b6a70a`）共登记 5399 项，其中 14 项跳过，失败与错误均为 0。

## v0.69.0（2026-12-12，打包时点）

交付 5 项能力增强与实建反馈修复（公开工具 126→130，内置种子 12 枚）：新增工程图 DRW 副本导入、原生尺寸公差、形位公差框、Ra 粗糙度四项工具（社区网友“笑哈哈”贡献并经 Creo 10 适配增强）及 `gtol`/`roughness` 删除，修复 ISO 毫米图逗号小数回读、Creo 10 空窗/未显示依赖窗擦除死锁与冷作业热连接释放；并交付特征局部包围盒、Body 稳定标签、跨闭环相交/椭圆面积、样条向心插值与防漂移、`cut_side="outside"` 及 `edge_filter` 全边/排除相切边。[版本说明](../release-notes/RELEASE_NOTES_0.69.0.md) · [发布记录](../validation/RELEASE-0.69.0.md)

- `MCP_CREO_MechDog-0.69.0-source.zip`
- `MCP_CREO_MechDog-0.69.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.69.0-seed-library.zip`
- `MCP_CREO_MechDog-0.69.0-seed-library.zip.sha256`

种子包 SHA256 为 `5e2d1be18e2f5e1ea4b338f759be86074a62423ccf3c2b25f63c66055579bb70`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.69.0)

### v0.69.0 发布后核对

2026-12-12（UTC `2026-12-12T10:44:17Z` / 北京时间 `2026-12-12T18:44:17+08:00`）核对 GitHub Release（Release `479385473`，发布于 `2026-12-12T10:43:51Z`，非草稿、非 Pre-release，远端附注标签 `dc4328de5d10288fef6fa94d6afeb0456742e1c5` 解引用为目标提交 `0136edc233449e2c20f53c24db2c96d2ff83fae9`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.69.0` 退出码 0，输出 `v0.69.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.69.0-source.zip` | 7,085,262 | `87ee98e097d877bfa7a8f475a2af99ab65e84a556b0a6117199073c8cdcaaccc` |
| `MCP_CREO_MechDog-0.69.0-source.zip.sha256` | 101 | `a1d9a7ba289f6a94725e05f575d86fa9dd53e010676e5763bcd1b04ac9279c8f` |
| `MCP_CREO_MechDog-0.69.0-seed-library.zip` | 672,494 | `5e2d1be18e2f5e1ea4b338f759be86074a62423ccf3c2b25f63c66055579bb70` |
| `MCP_CREO_MechDog-0.69.0-seed-library.zip.sha256` | 107 | `d0579a24dd824b5e1a97fb98590c7304da4f4b977fb3717b7ca7464d9683e7d1` |

- `MCP_CREO_MechDog-0.69.0-source.zip`
- `MCP_CREO_MechDog-0.69.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.69.0-seed-library.zip`
- `MCP_CREO_MechDog-0.69.0-seed-library.zip.sha256`

工作树 `0136edc2` 上 `tools/test_unit.py`（run_id `10b64981583f48d7b362734a6d05785a`）共登记 5390 项，其中 14 项跳过，失败与错误均为 0。

## v0.68.0（2026-12-12，打包时点）

交付 2 项越野车车轮总成跨软件 TXT-only 实建反馈修复与性能优化（公开工具 125→126，内置种子 12 枚）：修复 `check_interference` 零干涉误回退 AABB 误报与 Creo 10 跨装配缓存串读、`creo_get_job(detail="poll"/"compact")` 完整透出干涉裁决字段、新增独立只读工具 `creo_check_interference`，以及 `set_material` 纯材料变更轻量化快路径（183 特征 56.2 s→1.47 s，提速 38.3×）与改用 `ProMaterialPropertySet` 修复更新已有材料报 `-2`。[版本说明](../release-notes/RELEASE_NOTES_0.68.0.md) · [发布记录](../validation/RELEASE-0.68.0.md)

- `MCP_CREO_MechDog-0.68.0-source.zip`
- `MCP_CREO_MechDog-0.68.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.68.0-seed-library.zip`
- `MCP_CREO_MechDog-0.68.0-seed-library.zip.sha256`

种子包 SHA256 为 `f1e9dfa37eac7513eafbcbd10aa41611601b86adc34923f46b4cec53b62a35d3`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.68.0)

### v0.68.0 发布后核对

2026-12-12（UTC `2026-12-12T02:44:25Z` / 北京时间 `2026-12-12T10:44:25+08:00`）核对 GitHub Release（Release `479099110`，发布于 `2026-12-12T02:43:35Z`，非草稿、非 Pre-release，远端附注标签 `ee82d9178ecb4cacde0678b292c3d898d92d3726` 解引用为目标提交 `c3179b6b6dc899908dce2e951c96b13aab1d9272`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.68.0` 退出码 0，输出 `v0.68.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.68.0-source.zip` | 7,022,515 | `9198ca10f1489bca93880997be8e5562f3cbc9386cf18c428479aea1a46fe8f5` |
| `MCP_CREO_MechDog-0.68.0-source.zip.sha256` | 101 | `3089c880695c146ec7e2c4b848bd64b54e66c67e9f030d92e201f114e95f328f` |
| `MCP_CREO_MechDog-0.68.0-seed-library.zip` | 672,494 | `f1e9dfa37eac7513eafbcbd10aa41611601b86adc34923f46b4cec53b62a35d3` |
| `MCP_CREO_MechDog-0.68.0-seed-library.zip.sha256` | 107 | `f0ced3660f4d0167feb5125df7ea0fd805c806281834ef8b7514f5f08c4ba0df` |

- `MCP_CREO_MechDog-0.68.0-source.zip`
- `MCP_CREO_MechDog-0.68.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.68.0-seed-library.zip`
- `MCP_CREO_MechDog-0.68.0-seed-library.zip.sha256`

工作树 `c3179b6b` 上 `tools/test_unit.py`（run_id `417a85abfbf24e2db072d3de7e5590c1`）共登记 5364 项，其中 14 项跳过，失败与错误均为 0。

## v0.67.0（2026-12-11，打包时点）

交付 6 项建模提速与实测反馈修复（公开工具 125，内置种子 12 枚）：常驻热连接 `creo_worker.exe daemon`（90 s 空闲休眠、跨单状态清零与无感冷启动降级）、MCP 提交 12 s 有界内联短等待与只读免截图、`creo_server_info` 版本漂移直显、`tools/mcp_gate.py` 真机几何回归与分阶段测速门禁、孔特征同计划 `feature_face`/`point_on_face` 定位、端点选择器 `nearest_candidates`、圆角/倒角 `expected_material_delta_mm3` 量级断言及回调三行排查清单。[版本说明](../release-notes/RELEASE_NOTES_0.67.0.md) · [发布记录](../validation/RELEASE-0.67.0.md)

- `MCP_CREO_MechDog-0.67.0-source.zip`
- `MCP_CREO_MechDog-0.67.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.67.0-seed-library.zip`
- `MCP_CREO_MechDog-0.67.0-seed-library.zip.sha256`

种子包 SHA256 为 `a4557bdf9d2e57228d9a50956acaac604609bbbaae67c0a332eef973d21843cc`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.67.0)

### v0.67.0 发布后核对

2026-12-11（UTC `2026-12-11T15:45:35Z` / 北京时间 `2026-12-11T23:45:35+08:00`）核对 GitHub Release（Release `478439733`，发布于 `2026-12-11T15:44:36Z`，非草稿、非 Pre-release，远端附注标签 `9be7c873e99f3d3bcdb7472af0c79009a11b8a98` 解引用为目标提交 `1a3235df006d4bb40e03a1946dbf4107c01ff81e`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.67.0` 退出码 0，输出 `v0.67.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.67.0-source.zip` | 7,007,723 | `0cf9ce14d6b79efe96e1d793284070f349307a77fb4d17d288c9ed1d5dfd0d7b` |
| `MCP_CREO_MechDog-0.67.0-source.zip.sha256` | 101 | `8e59c1ff67844dcad38787ef11cb2a7bac7b82e3d1a150b3d133fc2fad15c99b` |
| `MCP_CREO_MechDog-0.67.0-seed-library.zip` | 672,494 | `a4557bdf9d2e57228d9a50956acaac604609bbbaae67c0a332eef973d21843cc` |
| `MCP_CREO_MechDog-0.67.0-seed-library.zip.sha256` | 107 | `147af17f6c4b01b12438512ab750f2fd521c84c6a9f9bf6fc222431ef1dcf527` |

- `MCP_CREO_MechDog-0.67.0-source.zip`
- `MCP_CREO_MechDog-0.67.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.67.0-seed-library.zip`
- `MCP_CREO_MechDog-0.67.0-seed-library.zip.sha256`

工作树 `1a3235df` 上 `tools/test_unit.py`（run_id `24b558b79ffb457fbb659a8a8a540d59`）共登记 5357 项，其中 14 项跳过，失败与错误均为 0。

## v0.66.0（2026-12-11，打包时点）

交付 4 项 2026-12-11 越野车车轮 v1.8 跨软件实测反馈修复与建模能力增强（公开工具 124→125）：草图 2D 曲线链偏置实体 `type="offset"` 与薄壁 `material_side_probe`、独立材质工具 `creo_set_material`、草图提交回执默认 `compact` 瘦身与 `>180°` 大弧/自交顶层 `warnings[]`、`creo_delete_feature(purge_label=true)` 释放标签复用与墓碑冲突原因，以及 `counts.pattern_instances`/`native_feature_nodes` 拆分。[版本说明](../release-notes/RELEASE_NOTES_0.66.0.md) · [发布记录](../validation/RELEASE-0.66.0.md)

- `MCP_CREO_MechDog-0.66.0-source.zip`
- `MCP_CREO_MechDog-0.66.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.66.0-seed-library.zip`
- `MCP_CREO_MechDog-0.66.0-seed-library.zip.sha256`

种子包 SHA256 为 `7f22dfb2ff61f394184cb1806ec8f27ae3595f5506e1ec016c5bd13b32b58baf`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.66.0)

### v0.66.0 发布后核对

2026-12-11（UTC `2026-12-11T12:50:13Z` / 北京时间 `2026-12-11T20:50:13+08:00`）核对 GitHub Release（Release `478171472`，发布于 `2026-12-11T12:49:51Z`，非草稿、非 Pre-release，远端附注标签 `6fb73bd96c46f59ab2afb7a158499746e14fc017` 解引用为目标提交 `4945b63f5b36bc0af40af8854946403ef2de499e`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.66.0` 退出码 0，输出 `v0.66.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.66.0-source.zip` | 6,966,810 | `1babf4f3304a929164e9af84aa8ca8cba98efa86e90c8c0772c7e49e54b3b0c7` |
| `MCP_CREO_MechDog-0.66.0-source.zip.sha256` | 101 | `2df1e596001b551b6ac654689071f79f469571ffc8fa0b8c7b1bde2df5649205` |
| `MCP_CREO_MechDog-0.66.0-seed-library.zip` | 672,494 | `7f22dfb2ff61f394184cb1806ec8f27ae3595f5506e1ec016c5bd13b32b58baf` |
| `MCP_CREO_MechDog-0.66.0-seed-library.zip.sha256` | 107 | `6b85ae968c2bc80846c882c4cce7a117818e792d3cb88c2b732a2effd403b1a6` |

- `MCP_CREO_MechDog-0.66.0-source.zip`
- `MCP_CREO_MechDog-0.66.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.66.0-seed-library.zip`
- `MCP_CREO_MechDog-0.66.0-seed-library.zip.sha256`

工作树 `4945b63f` 上 `tools/test_unit.py`（run_id `4d97a75c0650495fb9b752d82b2f099b`）共登记 5340 项，其中 14 项跳过，失败与错误均为 0。

## v0.65.0（2026-12-11，打包时点）

交付 9 项 2026-12-11 反馈修复与建模能力增强（公开工具 123→124）：`creo_recolor_assembly` 跨编译单元 `static` 全局变量死锁修复、`creo_revolve` `sketch_points` 零漂移守卫与 `thin_side` 单侧薄壁、独立删特征工具 `creo_delete_feature`、薄壁旋转退化圆弧诊断、`axis_pattern` 轴/实例/角度/异常体积符号回执、`shell` 圆柱几何选择器与 `surfaces` 过滤、`edge_filter.merge_same_circle`、`round`/`chamfer` `dry_run` 只读预演与零件六向 `bounding_box_extremes`。[版本说明](../release-notes/RELEASE_NOTES_0.65.0.md) · [发布记录](../validation/RELEASE-0.65.0.md)

- `MCP_CREO_MechDog-0.65.0-source.zip`
- `MCP_CREO_MechDog-0.65.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.65.0-seed-library.zip`
- `MCP_CREO_MechDog-0.65.0-seed-library.zip.sha256`

种子包 SHA256 为 `7baf58358e8550b273c708ae795d770a840769dc18a40568b138090f48964023`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.65.0)

### v0.65.0 发布后核对

2026-12-11（UTC `2026-12-11T09:48:10Z` / 北京时间 `2026-12-11T17:48:10+08:00`）核对 GitHub Release（Release `477968703`，发布于 `2026-12-11T09:47:33Z`，非草稿、非 Pre-release，远端附注标签 `93d5d69a3008960d2461da08fd21abc26bd4b89d` 解引用为目标提交 `07e1106ea7bf1adebda88ab68b032fbf05cc38d0`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.65.0` 退出码 0，输出 `v0.65.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.65.0-source.zip` | 6,932,041 | `c2d2454869b61e718f4a3c6ffb37a9860087c38aa823bd0a7e386d5202522cd3` |
| `MCP_CREO_MechDog-0.65.0-source.zip.sha256` | 101 | `800cb8075873fa707cd82d742792fee97ab68344c06137f3050fd7a089872602` |
| `MCP_CREO_MechDog-0.65.0-seed-library.zip` | 672,494 | `7baf58358e8550b273c708ae795d770a840769dc18a40568b138090f48964023` |
| `MCP_CREO_MechDog-0.65.0-seed-library.zip.sha256` | 107 | `57342a9a967f2b478ee2568c5bd4a40370aadf12a4b0741974ec545869d917c2` |

- `MCP_CREO_MechDog-0.65.0-source.zip`
- `MCP_CREO_MechDog-0.65.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.65.0-seed-library.zip`
- `MCP_CREO_MechDog-0.65.0-seed-library.zip.sha256`

工作树 `07e1106e` 上 `tools/test_unit.py`（run_id `4a8982a5f4fc4017b46a9324e72b97f8`）共登记 5330 项，其中 14 项跳过，失败与错误均为 0。

## v0.64.1（2026-12-11，打包时点）

修复 `release_integrity.validate_release_body()` 在发布说明删除全部或单一 ZIP SHA256 时仍返回 `exit 0` 的缺口（要求正文同时包含源码包与种子包各自真实 sidecar SHA256，保留陌生 64-hex 拒绝），补齐单元与 CLI 无摘要负例回归，并在 POSTCHECK 补注 `0.61.4`/`0.61.5`/`0.61.7` 历史正文无摘要说明。[版本说明](../release-notes/RELEASE_NOTES_0.64.1.md) · [发布记录](../validation/RELEASE-0.64.1.md)

- `MCP_CREO_MechDog-0.64.1-source.zip`
- `MCP_CREO_MechDog-0.64.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.64.1-seed-library.zip`
- `MCP_CREO_MechDog-0.64.1-seed-library.zip.sha256`

种子包 SHA256 为 `02dc562d699a1714b782e5f629d37a9cfee9a839584c6b8f3f2f5239b90a37bb`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.64.1)

### v0.64.1 发布后核对

2026-12-11（UTC `2026-12-11T02:42:25Z` / 北京时间 `2026-12-11T10:42:25+08:00`）核对 GitHub Release（Release `477598420`，发布于 `2026-12-11T02:42:06Z`，非草稿、非 Pre-release，远端附注标签 `d8aa07d00d3eff1bd6bd08e8ddcfe652d3e60286` 解引用为目标提交 `b501290514aea0e016a95171c53ea07bd7739339`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.64.1` 退出码 0，输出 `v0.64.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.64.1-source.zip` | 6,882,115 | `d1dd080a3c42e07c3b768c024aa6b76542d723fa87f65f16f0fe344eae976653` |
| `MCP_CREO_MechDog-0.64.1-source.zip.sha256` | 101 | `033b190798fc48d414b212398f2391732a68730f7c5a67da52c8c530ec2ca81d` |
| `MCP_CREO_MechDog-0.64.1-seed-library.zip` | 672,494 | `02dc562d699a1714b782e5f629d37a9cfee9a839584c6b8f3f2f5239b90a37bb` |
| `MCP_CREO_MechDog-0.64.1-seed-library.zip.sha256` | 107 | `45702b5b173dfd6a9d96802865ab8610e1a8cf652eba0331fa29f58100ec0b4e` |

- `MCP_CREO_MechDog-0.64.1-source.zip`
- `MCP_CREO_MechDog-0.64.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.64.1-seed-library.zip`
- `MCP_CREO_MechDog-0.64.1-seed-library.zip.sha256`

工作树 `b5012905` 上 `tools/test_unit.py`（run_id `10aa2ef985f94c1a8ea59fc8870bd697`）共登记 5312 项，其中 14 项跳过，失败与错误均为 0。

## v0.64.0（2026-12-10，打包时点）

交付三项架构重构：C++ 执行入口状态守卫（Win32 互斥锁、`ProModeCurrentGet` 草绘挂起拦截、活跃模型与句柄校验及前置拒绝保护）、独立批量特征 JSON IR 工具 `creo_execute_ir` 与 C++ `ProGeomitem` 语义解析器 `semantic_ref`（包围盒/法向/邻接法向/曲线长度与 `RESOLVED`/`AMBIGUOUS`/`UNRESOLVED` 三态），以及复杂自由曲面工艺配方懒加载工具 `creo_get_recipe`（含 MCP Resource `creo://recipes/{topic}`）与默认 System Prompt 精简。[版本说明](../release-notes/RELEASE_NOTES_0.64.0.md) · [发布记录](../validation/RELEASE-0.64.0.md)

- `MCP_CREO_MechDog-0.64.0-source.zip`
- `MCP_CREO_MechDog-0.64.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.64.0-seed-library.zip`
- `MCP_CREO_MechDog-0.64.0-seed-library.zip.sha256`

种子包 SHA256 为 `645962590f3645fa61f27f005de1b890ad922faa2447aa19c573640df5cc30d2`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.64.0)

### v0.64.0 发布后核对

2026-12-10（UTC `2026-12-10T12:58:08Z` / 北京时间 `2026-12-10T20:58:08+08:00`）核对 GitHub Release（Release `476672037`，发布于 `2026-12-10T12:57:12Z`，非草稿、非 Pre-release，标签 `v0.64.0`，目标提交 `2169c642775324a6903327ec3fbd8ad040329a71`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.64.0` 退出码 0，输出 `v0.64.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.64.0-source.zip` | 6,873,510 | `29ca2878cfd5602958a05c96a13b65acb75e59633c7598e62fa6c910e247e226` |
| `MCP_CREO_MechDog-0.64.0-source.zip.sha256` | 101 | `e74e2e41e7abc161e05d7b47916fa0089402a6c44deb77728cd7db77fc15f415` |
| `MCP_CREO_MechDog-0.64.0-seed-library.zip` | 672,494 | `645962590f3645fa61f27f005de1b890ad922faa2447aa19c573640df5cc30d2` |
| `MCP_CREO_MechDog-0.64.0-seed-library.zip.sha256` | 107 | `8381e2230b0d5941424ee5212fc6052a7444c40d3d24773d6af00d3dd08c9194` |

- `MCP_CREO_MechDog-0.64.0-source.zip`
- `MCP_CREO_MechDog-0.64.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.64.0-seed-library.zip`
- `MCP_CREO_MechDog-0.64.0-seed-library.zip.sha256`

工作树 `2169c642` 上 `tools/test_unit.py`（run_id `0b113d79ee1043a48b22aebce3383316`）共登记 5307 项，其中 14 项跳过，失败与错误均为 0。

## v0.63.0（2026-12-10，打包时点）

交付 23 份跨软件建模规格书能力缺口补齐（Wave 1–3：草图型值点样条/多边形/旋转椭圆、拉伸双向 `to_surface`、`helical_sweep` 螺旋扫描、2D 线性阵列与 `curve_array_extrude`、`body_pattern`、放样防扭曲与 `edge_filter.feature`、3D `composite_curve`、180° 钣金折弯、`assembly_pattern`/`replace_component`/`check_interference`/`set_material` 与 `angle`/`tangent`/`perpendicular` 约束）及 2026-12-10 反馈批次（`full_round` 边对/面组全圆圆角、退化全圆诊断、包络弦高容差、`circle_policy="largest_arc"`、输入精度容差、`discard_new`、`summary` 与装配包围盒分页、引用文档补齐）。[版本说明](../release-notes/RELEASE_NOTES_0.63.0.md) · [发布记录](../validation/RELEASE-0.63.0.md)

- `MCP_CREO_MechDog-0.63.0-source.zip`
- `MCP_CREO_MechDog-0.63.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.63.0-seed-library.zip`
- `MCP_CREO_MechDog-0.63.0-seed-library.zip.sha256`

种子包 SHA256 为 `b6837b26a0873b4a7df369ba3d2fff56446730568132a385a11a30bdb33d73a5`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.63.0)

### v0.63.0 发布后核对

2026-12-10（UTC `2026-12-10T11:03:40Z` / 北京时间 `2026-12-10T19:03:40+08:00`）核对 GitHub Release（Release `476536922`，发布于 `2026-12-10T11:01:16Z`，非草稿、非 Pre-release，标签 `v0.63.0`，目标提交 `8629d1f8171125b094281baffd289ffeea88cb8d`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.63.0` 退出码 0，输出 `v0.63.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.63.0-source.zip` | 6,832,433 | `943fc508bb34d59dc0d34c444b8b94d5d899cc5fa3a981db81c3df53c00631d4` |
| `MCP_CREO_MechDog-0.63.0-source.zip.sha256` | 101 | `a9b9a0512eaf4c11841d34f1370434fc6755dde2b5ee61b313615e6a3c08ca89` |
| `MCP_CREO_MechDog-0.63.0-seed-library.zip` | 672,494 | `b6837b26a0873b4a7df369ba3d2fff56446730568132a385a11a30bdb33d73a5` |
| `MCP_CREO_MechDog-0.63.0-seed-library.zip.sha256` | 107 | `81ae66d1b28b3196e73231eb46e24f06d23b415ea630d9bb12b82dd2a383ecf4` |

- `MCP_CREO_MechDog-0.63.0-source.zip`
- `MCP_CREO_MechDog-0.63.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.63.0-seed-library.zip`
- `MCP_CREO_MechDog-0.63.0-seed-library.zip.sha256`

## v0.62.2（2026-12-09，打包时点）

增强圆角/倒角的边选择与失败诊断：`edge_filter` 新增命中数模式（`exact`/`at_least`/`closest`，配 `near_point_mm`）与命中数不符时逐边长度/端点摘要，`round`/`chamfer` 新增 `on_reference_failure="skip_failed"` 逐边降级与 sequential 失败逐 reference 探测，`reference_mode` 接受 `batch` 别名，`inspection_summary` 新增 `round_chamfer_inventory`，`creo_inspect_model(edges)` 补边长与圆弧半径，references 能力页分页预算放宽。[版本说明](../release-notes/RELEASE_NOTES_0.62.2.md) · [发布记录](../validation/RELEASE-0.62.2.md)

- `MCP_CREO_MechDog-0.62.2-source.zip`
- `MCP_CREO_MechDog-0.62.2-source.zip.sha256`
- `MCP_CREO_MechDog-0.62.2-seed-library.zip`
- `MCP_CREO_MechDog-0.62.2-seed-library.zip.sha256`

种子包 SHA256 为 `28d7defb01d61cf3eaa0d005a9b951645fa12bf2e4cf414f7b9a9af7ac22d9a0`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.2)

### v0.62.2 发布后核对

2026-12-10 核对 GitHub Release（Release `476033515`，标签 `v0.62.2`，目标提交 `2db2fb444868cbbf5649ccf9281be5d20d40bccc`）：四附件均已逐个下载复核，`tools/check_release_assets.py --tag v0.62.2` 退出码 0，两个 sidecar 与 ZIP 的 SHA256 一致（源码包 `7be22f3277d3910b3e4731b7ba849d150cf223513c53a64d019081e72cd534ee`，种子包 `28d7defb01d61cf3eaa0d005a9b951645fa12bf2e4cf414f7b9a9af7ac22d9a0`），Release 正文自校验通过。

- `MCP_CREO_MechDog-0.62.2-source.zip`
- `MCP_CREO_MechDog-0.62.2-source.zip.sha256`
- `MCP_CREO_MechDog-0.62.2-seed-library.zip`
- `MCP_CREO_MechDog-0.62.2-seed-library.zip.sha256`

## v0.62.1（2026-12-09，打包时点）

统一 `creo_session_status` 与 `creo_callback_status` 的源码变更判定源、新增 `creo_round` 失败分类与 `geometry_selector` 部分圆弧端点/空匹配最近候选边诊断，并补齐草图坐标容差提示、主轴平面三元组声明与多体并集文档对齐。[版本说明](../release-notes/RELEASE_NOTES_0.62.1.md) · [发布记录](../validation/RELEASE-0.62.1.md)

- `MCP_CREO_MechDog-0.62.1-source.zip`
- `MCP_CREO_MechDog-0.62.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.62.1-seed-library.zip`
- `MCP_CREO_MechDog-0.62.1-seed-library.zip.sha256`

种子包 SHA256 为 `41d0fd75c228e78a2055f4350d682b85ad367291b2decda900cc3195919ddc69`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.1)

### v0.62.1 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-09T07:58:11Z`（北京时间 `2026-12-09T15:58:11+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.1) 为 Release `474844726`，发布于 `2026-12-09T07:57:23Z`（北京时间 `2026-12-09T15:57:23+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `5d0b6ac4c3015a35bb677588d24d6e159d169870` 解引用为发布时远端 `main` 的提交 `ec88cc10dbe70cbe7ea42874bf860b3859a2380f`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.62.1`，退出码 0，输出 `v0.62.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.62.1-source.zip` | 6,671,059 | `f3fe9881e7930c9a03b3493c50971b90507b0d8f8da4917e14ed4a206194b1bc` |
| `MCP_CREO_MechDog-0.62.1-source.zip.sha256` | 101 | `bc0a14c21d9a78b470dc76df278b12ef7120433de7b52c749b6d51c340d2c7dd` |
| `MCP_CREO_MechDog-0.62.1-seed-library.zip` | 672,494 | `41d0fd75c228e78a2055f4350d682b85ad367291b2decda900cc3195919ddc69` |
| `MCP_CREO_MechDog-0.62.1-seed-library.zip.sha256` | 107 | `7afccd27aeba817790fb57af3e2b70a23ec73c57541d9acab552133388e90a3e` |

工作树 `ec88cc10` 上 `tools/test_unit.py`（run_id `39b82e22bc864edeb1d93f0e3f88ef2f`）共登记 5215 项，其中 14 项跳过，失败与错误均为 0。已复核 [BUG-260](../work-items/BUG-260.md)、[BUG-261](../work-items/BUG-261.md) 与 [BUG-262](../work-items/BUG-262.md) 的交付内容与本版实际能力相符（含 Creo 10 实机与 WorkBuddy 纯黑盒验收）。Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## v0.62.0（2026-12-09，打包时点）

新增只读点在实体内与射线材料区间探测工具 `creo_probe_points`（公开工具 120→121），修复 `extrude cut` 必填元素树、内核再生失败透传与对称切建议、`feature_state` 同计划新建特征操作，以及 `poll` 视图去重、section 引导、更新文案与工具描述对齐。[版本说明](../release-notes/RELEASE_NOTES_0.62.0.md) · [发布记录](../validation/RELEASE-0.62.0.md)

- `MCP_CREO_MechDog-0.62.0-source.zip`
- `MCP_CREO_MechDog-0.62.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.62.0-seed-library.zip`
- `MCP_CREO_MechDog-0.62.0-seed-library.zip.sha256`

种子包 SHA256 为 `b6ff583b15b2ddc68394bdd83f29fd37bc83e47827e28acbf9d815858ef566e2`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.0)

### v0.62.0 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-09T05:49:51Z`（北京时间 `2026-12-09T13:49:51+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.62.0) 为 Release `474739486`，发布于 `2026-12-09T05:49:28Z`（北京时间 `2026-12-09T13:49:28+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `63e4f380be4e22186502927ddf3333f59663294e` 解引用为发布时远端 `main` 的提交 `2a427c50ef01808b7d83addf3a8a90e7b7bdee80`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.62.0`，退出码 0，输出 `v0.62.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.62.0-source.zip` | 6,646,499 | `baa3c278e344130415209310cec35b3443ce72d66066d7bce1cf7606636d3212` |
| `MCP_CREO_MechDog-0.62.0-source.zip.sha256` | 101 | `07f1cd7fd6e0d12e9ac302f535cedd8e6cbdb27da294ac3456056168501d5f00` |
| `MCP_CREO_MechDog-0.62.0-seed-library.zip` | 672,494 | `b6ff583b15b2ddc68394bdd83f29fd37bc83e47827e28acbf9d815858ef566e2` |
| `MCP_CREO_MechDog-0.62.0-seed-library.zip.sha256` | 107 | `01e3a0f9157a4abab47c903a0bfd6eff339344abd4a39cb0337ceb8da3951ad1` |

工作树 `2a427c50` 上 `tools/test_unit.py`（run_id `c81ac5c9e3ab41cd83d39d263c97b544`）共登记 5210 项，其中 14 项跳过，失败与错误均为 0。已复核 [FEAT-129](../work-items/FEAT-129.md)、[BUG-257](../work-items/BUG-257.md)、[BUG-258](../work-items/BUG-258.md) 与 [BUG-259](../work-items/BUG-259.md) 的交付内容与本版实际能力相符（含 Creo 10 实机与 WorkBuddy 全套纯黑盒验收）。Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## v0.61.7（2026-12-09，打包时点）

修复 `mirror_plane` 与特征镜像二维反射未翻转 `thin_side`、放样失败缺少实测 Z 区间与 `>180°` 反绕弧诊断、`creo_capabilities` 会话已验证能力路径与家族映射，以及多操作计划校验报错附带 `[label='...']`（补齐 `v0.61.6` 标签单测快照隔离后正式发版）。[版本说明](../release-notes/RELEASE_NOTES_0.61.7.md) · [发布记录](../validation/RELEASE-0.61.7.md)

- `MCP_CREO_MechDog-0.61.7-source.zip`
- `MCP_CREO_MechDog-0.61.7-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.7-seed-library.zip`
- `MCP_CREO_MechDog-0.61.7-seed-library.zip.sha256`

种子包 SHA256 为 `8394710b484d4273004704e80eaf7c7db12a22e520278454b8e7f6df0b227368`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.7)

### v0.61.7 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-09T02:51:46Z`（北京时间 `2026-12-09T10:51:46+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.7) 为 Release `474614266`，发布于 `2026-12-09T02:51:36Z`（北京时间 `2026-12-09T10:51:36+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `edf43a5f773a0d96c449b954f29cb9e47dda53e6` 解引用为发布时远端 `main` 的提交 `ce20baa680c541a652f3bc8e0044532c82f53f37`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.61.7`，退出码 0，输出 `v0.61.7: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.61.7-source.zip` | 6,613,432 | `8c145cfa57a6a5f52098d752d69029ec4989b9e23cbbad8e01c39977bbb46572` |
| `MCP_CREO_MechDog-0.61.7-source.zip.sha256` | 101 | `cd62101f3b651ab1b6c9d7cd655134f246605971e99045b1a69c31f1ffcdeef6` |
| `MCP_CREO_MechDog-0.61.7-seed-library.zip` | 672,494 | `8394710b484d4273004704e80eaf7c7db12a22e520278454b8e7f6df0b227368` |
| `MCP_CREO_MechDog-0.61.7-seed-library.zip.sha256` | 107 | `de195343446ddb89c005d54c8e5043f79b5103553e3ec7b2f1b711f20486c34f` |

工作树 `ce20baa6` 上 `tools/test_unit.py`（run_id `2d8c60192bd7466a836ad8ced36e6c23`）共登记 5199 项，其中 14 项跳过，失败与错误均为 0。已复核 [BUG-253](../work-items/BUG-253.md)、[BUG-254](../work-items/BUG-254.md)、[BUG-255](../work-items/BUG-255.md) 与 [BUG-256](../work-items/BUG-256.md) 的交付内容与本版实际能力相符（含 Creo 10 实机与 WorkBuddy 四项纯黑盒验收）。Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

补注（2026-12-11，[BUG-270](../work-items/BUG-270.md)）：`v0.61.7` 已发布的 GitHub Release body 正文不含 64 位 SHA256 摘要（0 个 64-hex），当时门禁因未强制正文至少包含双 ZIP 摘要而输出 `release body self-proof verified`；其四附件及 sidecar 均已由实算与 GitHub API digest 独立核对通过，历史标签、Release 与附件保持冻结不回改。

## v0.61.5（2026-12-08，打包时点）

拉伸薄壁新增显式偏移侧 `thin_side`（`both`/`side_one`/`side_two`）、薄壁多条开放链预检与原生单链诊断、`[near_tolerance]` 与 `endpoint_policy="weld"` 线-弧吸附一致性、`F08_SCOPE_RESOLVE_FAILED` 回传 `available_body_ids` 及常驻回调 opt-in `allow_resident_callback_autostart`。[版本说明](../release-notes/RELEASE_NOTES_0.61.5.md) · [发布记录](../validation/RELEASE-0.61.5.md)

- `MCP_CREO_MechDog-0.61.5-source.zip`
- `MCP_CREO_MechDog-0.61.5-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.5-seed-library.zip`
- `MCP_CREO_MechDog-0.61.5-seed-library.zip.sha256`

种子包 SHA256 为 `8d7b6fd5e8ea03f745c067eb9c63b32fc25363ceb167eaae2c5c945d32a9d1c7`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.5)

### v0.61.5 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-08T13:54:25Z`（北京时间 `2026-12-08T21:54:25+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.5) 为 Release `473809657`，发布于 `2026-12-08T13:54:00Z`（北京时间 `2026-12-08T21:54:00+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `562bd254183226bd0b060beb6c8222940a4e0d67` 解引用为发布时远端 `main` 的提交 `717c1839eab5e6d538b9626c8ce8f5073b283da5`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.61.5`，退出码 0，输出 `v0.61.5: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.61.5-source.zip` | 6,597,153 | `9e05e174d63f5b9fe8abf0304df7cf9e4ac5ea4cc668f256e80fa9173e6dd3ae` |
| `MCP_CREO_MechDog-0.61.5-source.zip.sha256` | 101 | `84acf594ad610b3d97aaa21ee3d2f36f406d4a240211a6aa3a910dca0f51a296` |
| `MCP_CREO_MechDog-0.61.5-seed-library.zip` | 672,494 | `8d7b6fd5e8ea03f745c067eb9c63b32fc25363ceb167eaae2c5c945d32a9d1c7` |
| `MCP_CREO_MechDog-0.61.5-seed-library.zip.sha256` | 107 | `affc13af6d279d47750697207e616b61edfe35b99456b555e720b4c2020dd6a0` |

工作树 `717c1839` 上 `tools/test_unit.py`（run_id `75c1631aa3954d0495909cf7e731e89f`）共登记 5189 项，其中 14 项跳过，失败与错误均为 0。已复核 [FEAT-127](../work-items/FEAT-127.md)、[FEAT-128](../work-items/FEAT-128.md)、[BUG-250](../work-items/BUG-250.md)、[BUG-251](../work-items/BUG-251.md) 与 [BUG-252](../work-items/BUG-252.md) 的交付内容与本版实际能力相符（含 Creo 10 实机与 WorkBuddy 五步纯黑盒验收）。FEAT-128 冷启动实机及 Creo 9 / Creo 12.4 实机仍按工作卡跟踪。

补注（2026-12-11，[BUG-270](../work-items/BUG-270.md)）：`v0.61.5` 已发布的 GitHub Release body 正文不含 64 位 SHA256 摘要（0 个 64-hex），当时门禁因未强制正文至少包含双 ZIP 摘要而输出 `release body self-proof verified`；其四附件及 sidecar 均已由实算与 GitHub API digest 独立核对通过，历史标签、Release 与附件保持冻结不回改。

## v0.61.4（2026-12-08，打包时点）

拉伸新增原生 `depth_type="to_next"` 与方向二 `depth2_type="to_next"`（未指定 `scope` 切除自动绑定默认实体、特征树回读与能力声明同步）及 `creo_sweep` 截面求解/自动标注失败轨迹与反绕弧诊断。[版本说明](../release-notes/RELEASE_NOTES_0.61.4.md) · [发布记录](../validation/RELEASE-0.61.4.md)

- `MCP_CREO_MechDog-0.61.4-source.zip`
- `MCP_CREO_MechDog-0.61.4-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.4-seed-library.zip`
- `MCP_CREO_MechDog-0.61.4-seed-library.zip.sha256`

种子包 SHA256 为 `12bd55c56f5d5a621a68a0edd3ee16f7414adeb9f72976394b2c1fed8348ca68`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.4)

### v0.61.4 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-08T12:15:53Z`（北京时间 `2026-12-08T20:15:53+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.4) 为 Release `473686047`，发布于 `2026-12-08T12:14:55Z`（北京时间 `2026-12-08T20:14:55+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `28d85215e96ef70cbf088a2493c544e4638be44a` 解引用为发布时远端 `main` 的提交 `5673f68a686d2b25ee93ddc95a653d6a0536e4d3`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.61.4`，退出码 0，输出 `v0.61.4: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.61.4-source.zip` | 6,578,770 | `da5f5ba0477e4e43ba6d8e930609cb17945e1943603e9bb11045cad91336339a` |
| `MCP_CREO_MechDog-0.61.4-source.zip.sha256` | 101 | `c8bf14b9e7530ded1ea62cd45be49264cafcf573ea7625419778fa742c628196` |
| `MCP_CREO_MechDog-0.61.4-seed-library.zip` | 672,494 | `12bd55c56f5d5a621a68a0edd3ee16f7414adeb9f72976394b2c1fed8348ca68` |
| `MCP_CREO_MechDog-0.61.4-seed-library.zip.sha256` | 107 | `0765fc0bd9652ae2bbc50783573bed90354bf1f04761de9f144a579596638931` |

工作树 `5673f68a` 上 `tools/test_unit.py`（run_id `eee7385296324fe0ad03495dd2346113`）共登记 5179 项，其中 14 项跳过，失败与错误均为 0。已复核 [FEAT-126](../work-items/FEAT-126.md) 与 [BUG-249](../work-items/BUG-249.md) 的交付内容与本版实际能力相符（含 Creo 10 实机与 WorkBuddy 四步纯黑盒验收）。Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

补注（2026-12-11，[BUG-270](../work-items/BUG-270.md)）：`v0.61.4` 已发布的 GitHub Release body 正文不含 64 位 SHA256 摘要（0 个 64-hex），当时门禁因未强制正文至少包含双 ZIP 摘要而输出 `release body self-proof verified`；其四附件及 sidecar 均已由实算与 GitHub API digest 独立核对通过，历史标签、Release 与附件保持冻结不回改。

## v0.61.3（2026-12-08，打包时点）

修复启动循环中途拉起新 Creo 后未顺延连接预算导致即刻 `probe_timeout`、WorkBuddy 受限宿主下同步只读通道报 `-4`、首次 `creo_new_loft_part` 窗口激活 `-8` 竞态及零去料切除 B 样条/缺失目标实体诊断。[版本说明](../release-notes/RELEASE_NOTES_0.61.3.md) · [发布记录](../validation/RELEASE-0.61.3.md)

- `MCP_CREO_MechDog-0.61.3-source.zip`
- `MCP_CREO_MechDog-0.61.3-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.3-seed-library.zip`
- `MCP_CREO_MechDog-0.61.3-seed-library.zip.sha256`

种子包 SHA256 为 `2cf9d0b5d5872842d0b01165e3b83f535bfb77a0aa57a0017f24ac96cc4785f6`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.3)

### v0.61.3 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-08T09:01:40Z`（北京时间 `2026-12-08T17:01:40+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.3) 为 Release `473462937`，发布于 `2026-12-08T09:00:56Z`（北京时间 `2026-12-08T17:00:56+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `f0e7435998883c95dabfd56fb4cba33095777fe6` 解引用为发布时远端 `main` 的提交 `7fdd058f6374f36a04f09fe63f054237a3068bd5`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.61.3`，退出码 0，输出 `v0.61.3: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.61.3-source.zip` | 6,567,851 | `66d50d1b0988c55d68b3e6840314a4310174de84f1a0b3bd5d704c533e20b8ac` |
| `MCP_CREO_MechDog-0.61.3-source.zip.sha256` | 101 | `b2abcef35ee7403a6e5a6bec921db54e3fedff111225f1a1a626f3c4f9f5c886` |
| `MCP_CREO_MechDog-0.61.3-seed-library.zip` | 672,494 | `2cf9d0b5d5872842d0b01165e3b83f535bfb77a0aa57a0017f24ac96cc4785f6` |
| `MCP_CREO_MechDog-0.61.3-seed-library.zip.sha256` | 107 | `addce250833f1c20d5bc6ce177981a8e17c44d0d6a1d48546da2a44c9a2eb7b1` |

工作树 `7fdd058f` 上 `tools/test_unit.py`（run_id `ed0d3026813b4f2e9573493da54784c3`）共登记 5175 项，其中 14 项跳过，失败与错误均为 0。已复核 [BUG-247](../work-items/BUG-247.md) 与 [BUG-248](../work-items/BUG-248.md) 的交付内容与本版实际能力相符（含 Creo 10 实机与 WorkBuddy 黑盒四步复验）。Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## v0.61.2（2026-12-08，打包时点）

修复 `creo_capabilities` 会话已验证族统计 `verified_in_session_count` / `verified_in_session_families` 在分离 runner 子进程下恒为 0 与非同名族无法按 `operations` 匹配的缺陷（MCP-9）。[版本说明](../release-notes/RELEASE_NOTES_0.61.2.md) · [发布记录](../validation/RELEASE-0.61.2.md)

- `MCP_CREO_MechDog-0.61.2-source.zip`
- `MCP_CREO_MechDog-0.61.2-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.2-seed-library.zip`
- `MCP_CREO_MechDog-0.61.2-seed-library.zip.sha256`

种子包 SHA256 为 `cbcce534cc022ccd4a07b655438ddd32f32e018c485f8efcdee40bc43988f8ed`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.2)

### v0.61.2 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-08T02:59:36Z`（北京时间 `2026-12-08T10:59:36+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.2) 为 Release `473175577`，发布于 `2026-12-08T02:59:20Z`（北京时间 `2026-12-08T10:59:20+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `17d07ce03653a66012b0c638dfff34706759b185` 解引用为发布时远端 `main` 的提交 `36792ce2927a7c5fb3c8c3d8810737f8fd3f1f45`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.61.2`，退出码 0，输出 `v0.61.2: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.61.2-source.zip` | 6,551,891 | `b5dad50815ba7a278f2c23f2e0ea87cdfb753e1d4be9c96740850d573abfb83d` |
| `MCP_CREO_MechDog-0.61.2-source.zip.sha256` | 101 | `620eba44326aa09a1c0d9dd716ae15574cf3cece63a56c409a86b4bf8f892af4` |
| `MCP_CREO_MechDog-0.61.2-seed-library.zip` | 672,494 | `cbcce534cc022ccd4a07b655438ddd32f32e018c485f8efcdee40bc43988f8ed` |
| `MCP_CREO_MechDog-0.61.2-seed-library.zip.sha256` | 107 | `d98f31c11ae267ada9614c152a8f00eaca94ad696cf77a9f4c75c1d3e753db3f` |

工作树 `36792ce2` 上 `tools/test_unit.py`（run_id `a5c760125afa448b9def69e688c488d7`）共登记 5167 项，其中 14 项跳过，失败与错误均为 0。已复核 [BUG-246](../work-items/BUG-246.md) 的 MCP-9 跨进程会话统计修复与本版实际能力相符。WorkBuddy 黑盒、Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。

## v0.61.1（2026-12-08，打包时点）

交付原生 46 TU 增量编译与核心 Python 模块按域拆分、仓库与发布包再瘦身及安全清理工具、`-11` 会话重启恢复指引与面板三连验收、草图偏差拒收二次释放挂起修复、零去料前序切割诊断提示、嵌套链接门禁补齐及 `creo_create_sketch` 圆弧输入字段保真补修。[版本说明](../release-notes/RELEASE_NOTES_0.61.1.md) · [发布记录](../validation/RELEASE-0.61.1.md)

- `MCP_CREO_MechDog-0.61.1-source.zip`
- `MCP_CREO_MechDog-0.61.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.1-seed-library.zip`
- `MCP_CREO_MechDog-0.61.1-seed-library.zip.sha256`

种子包 SHA256 为 `d8b34d175286e132453786c6b03c2f3fc9669b57ba9c030c8a4920b3e0c82725`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.1)

### v0.61.1 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-08T01:48:35Z`（北京时间 `2026-12-08T09:48:35+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.1) 为 Release `473124952`，发布于 `2026-12-08T01:47:47Z`（北京时间 `2026-12-08T09:47:47+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `80c6a95e1f9939b8f31e115cede12117fc1f92b5` 解引用为发布时远端 `main` 的提交 `ed63d9fc456e7cb9d8fdb19807ed647e2e72c47e`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.61.1`，退出码 0，输出 `v0.61.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.61.1-source.zip` | 6,547,232 | `7c9b782cfb1f65078e192d324b3db5bc7b05693390e7239d579a209476052349` |
| `MCP_CREO_MechDog-0.61.1-source.zip.sha256` | 101 | `28bb0645f8f30c093374a35b24d21ea64ab218d160079f6ac3cf99775e8b57ff` |
| `MCP_CREO_MechDog-0.61.1-seed-library.zip` | 672,494 | `d8b34d175286e132453786c6b03c2f3fc9669b57ba9c030c8a4920b3e0c82725` |
| `MCP_CREO_MechDog-0.61.1-seed-library.zip.sha256` | 107 | `0e7afe7d5db2ace7f7959148438e005a473d7dd8083f5e09579249e3ac8a5f7c` |

工作树 `ed63d9fc` 上 `tools/test_unit.py`（run_id `c6abf71b453d4e648b684e4335786bcf`）共登记 5165 项，其中 14 项跳过，失败与错误均为 0。已复核 [BUG-214](../work-items/BUG-214.md)、[BUG-217](../work-items/BUG-217.md)、[BUG-220](../work-items/BUG-220.md)、[BUG-243](../work-items/BUG-243.md)、[BUG-246](../work-items/BUG-246.md)、[DEV-117](../work-items/DEV-117.md)、[DEV-118](../work-items/DEV-118.md)、[DEV-119](../work-items/DEV-119.md) 与 [DEV-120](../work-items/DEV-120.md) 的交付内容与本版实际能力相符。Creo 9/Creo 12.4 实机、FEAT-125 WorkBuddy 黑盒、BUG-246 其余子项（含 MCP-9）及 BUG-217 原 8 条栅缝轮廓复现仍按工作卡跟踪。

## v0.61.0（2026-12-06，打包时点）

交付钣金法兰原生 `bend_position`（含 `bend_outside`）、折弯 `dry_run` 试探与 `bend_effect`/`bend_allowance_mm` 回执、`sheetmetal_attached_wall` 多边形 `profile`、`round`/`chamfer` 批量几何选边 `edge_filter`，以及近共线三点圆弧退化告警与 `fallback_to_line`、开放轮廓端点差值与 `arc.dir` 诊断、会话已验证族计数和工作区历史文档瘦身。[版本说明](../release-notes/RELEASE_NOTES_0.61.0.md) · [发布记录](../validation/RELEASE-0.61.0.md)

- `MCP_CREO_MechDog-0.61.0-source.zip`
- `MCP_CREO_MechDog-0.61.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.61.0-seed-library.zip`
- `MCP_CREO_MechDog-0.61.0-seed-library.zip.sha256`

种子包 SHA256 为 `7a55c825afc56d12a4597d3cfa9a0333f56c1b75daf0c23ef79c24e082049135`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.0)

### v0.61.0 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-06T12:20:39Z`（北京时间 `2026-12-06T20:20:39+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.61.0) 为 Release `471162698`，发布于 `2026-12-06T12:20:05Z`（北京时间 `2026-12-06T20:20:05+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `c973f07198cc9a6460d36cb964aaa5699a21f322` 解引用为发布时远端 `main` 的提交 `21777e363194031a4bfa446b0dfcff9a1cfc9faf`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.61.0`，退出码 0，输出 `v0.61.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.61.0-source.zip` | 6,428,549 | `fc88f2a718305d8e503d4c6f3f049019c8a7bb382c2f6ad0727bef9f7513a1c4` |
| `MCP_CREO_MechDog-0.61.0-source.zip.sha256` | 101 | `bd87b34c8287301b90f55e481f49d9dd70da22f88239bee20b7423769c31ae8e` |
| `MCP_CREO_MechDog-0.61.0-seed-library.zip` | 672,494 | `7a55c825afc56d12a4597d3cfa9a0333f56c1b75daf0c23ef79c24e082049135` |
| `MCP_CREO_MechDog-0.61.0-seed-library.zip.sha256` | 107 | `96428d816ca86fa5235cc7993ec38c18c67819a7b21eef80b50227972514fd05` |

工作树 `21777e36` 上 `tools/test_unit.py`（run_id `799fef5af09f440083911ff880432b29`）共登记 5142 项，其中 14 项跳过，失败与错误均为 0。已复核 [BUG-246](../work-items/BUG-246.md)、[FEAT-125](../work-items/FEAT-125.md) 与 [DEV-116](../work-items/DEV-116.md) 的交付内容与本版实际能力相符。独立解压源码包的全量单测、Creo 9/Creo 12.4 实机与 WorkBuddy 黑盒仍按工作卡跟踪。

## v0.60.1（2026-12-06，打包时点）

交付多弧刚体求解去多余 `ProSectionAutodim`、`auto` 含弧坐标求解与挂死会话强制拉起，以及多特征链式镜像、同计划圆角/倒角镜像展开、圆孔接缝点圆柱接缝边过滤与装配 `component_bounds`/`component_cylindrical_axes` 分段分页。[版本说明](../release-notes/RELEASE_NOTES_0.60.1.md) · [发布记录](../validation/RELEASE-0.60.1.md)

- `MCP_CREO_MechDog-0.60.1-source.zip`
- `MCP_CREO_MechDog-0.60.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.60.1-seed-library.zip`
- `MCP_CREO_MechDog-0.60.1-seed-library.zip.sha256`

种子包 SHA256 为 `973c85f851738154f08006d4bb04d31dbca0f6a62c05386c8f16bb2fe057131a`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.60.1)

### v0.60.1 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-06T03:53:36Z`（北京时间 `2026-12-06T11:53:36+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.60.1) 为 Release `470880156`，发布于 `2026-12-06T03:52:52Z`（北京时间 `2026-12-06T11:52:52+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `33811ddf5be8312fac22425da264ae7b356a1543` 解引用为发布时远端 `main` 的提交 `b2feba8bb31e3cd588bb5bdcb93f292d263d57dd`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.60.1`，退出码 0，输出 `v0.60.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 GitHub REST API 核对四个附件的大小与 digest，与本地发布物逐项一致。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.60.1-source.zip` | 12,735,829 | `ee5507a4151a732c61917ae722e5227c633b2cbeb11c8770d9a06afde6f7b573` |
| `MCP_CREO_MechDog-0.60.1-source.zip.sha256` | 101 | `1e2d9175c3d57ca868a3291e98a98c8e572b8e2d9df51f7b034fd843e93335f8` |
| `MCP_CREO_MechDog-0.60.1-seed-library.zip` | 672,494 | `973c85f851738154f08006d4bb04d31dbca0f6a62c05386c8f16bb2fe057131a` |
| `MCP_CREO_MechDog-0.60.1-seed-library.zip.sha256` | 107 | `51f7feef7dc036f489a210fabfdaeb3b04bcc8966088258035afa1123689a753` |

工作树 `b2feba8b` 上 `tools/test_unit.py`（run_id `bd90059e988d45b7a9ab22da73329a48`）共登记 5138 项，其中 6 项跳过，失败与错误均为 0。已复核 [BUG-244](../work-items/BUG-244.md) 与 [BUG-245](../work-items/BUG-245.md) 的交付内容与本版实际能力相符。独立解压源码包的全量单测、Creo 9/Creo 12.4 实机与 WorkBuddy 黑盒仍按工作卡跟踪。

## v0.60.0（2026-12-06，打包时点）

交付含弧坐标轮廓的刚体求解与显式重定圆心、共点弧输入诊断、插值样条标注提示与有界自动标注、可恢复的托管模型归档，以及位姿分页与 `creo_get_job(detail="poll")` 轻量轮询。[版本说明](../release-notes/RELEASE_NOTES_0.60.0.md) · [发布记录](../validation/RELEASE-0.60.0.md)

- `MCP_CREO_MechDog-0.60.0-source.zip`
- `MCP_CREO_MechDog-0.60.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.60.0-seed-library.zip`
- `MCP_CREO_MechDog-0.60.0-seed-library.zip.sha256`

种子包 SHA256 为 `43437572cc026b0daac36f8f65c6e0740e3835404d82a8ed86a0590cee8b6eed`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后执行，当前未验证。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.60.0)

### v0.60.0 发布后核对

GitHub REST API 和 `git ls-remote origin` 核对时间为 `2026-12-06T00:10:28Z`（北京时间 `2026-12-06T08:10:28+08:00`）。[正式 Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.60.0) 为 Release `470759591`，发布于 `2026-12-06T00:10:07Z`（北京时间 `2026-12-06T08:10:07+08:00`）。API 确认为公开正式版，非草稿、非 Pre-release。远端附注标签 `50d8ccbed4df80136b432c7f3a3415f46c1d3970` 解引用为发布时远端 `main` 的提交 `3d9d8e1ba8f447942d4b95ad467b4700aff45fb9`，与本地标签及源码包来源一致。

在 Windows 的 UTF-8 模式下运行 `tools/check_release_assets.py --tag v0.60.0`，退出码 0，输出 `four assets downloaded and verified; both sidecars match; release body self-proof verified`。另用 API 与 `gh release download` 核对四个附件，逐件重算 SHA256 并比对 API 的大小、digest 与本地发布物。

| 附件 | 字节数 | 下载实算及 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.60.0-source.zip` | 12,707,851 | `32172a9f9f6c362cfcc7ef40ecf1aa3cd903142431b88441716dfdded495fa97` |
| `MCP_CREO_MechDog-0.60.0-source.zip.sha256` | 101 | `4317de9c53a6ca25685470da12755bd143972a98d2dc334f92c90887f3f7d6b1` |
| `MCP_CREO_MechDog-0.60.0-seed-library.zip` | 672,493 | `43437572cc026b0daac36f8f65c6e0740e3835404d82a8ed86a0590cee8b6eed` |
| `MCP_CREO_MechDog-0.60.0-seed-library.zip.sha256` | 107 | `b20402523f5b1b55a676eb5bedb85a284d5d3c581800c260707d6caa68745bd5` |

使用实际发布源码包在仓库外新建独立 Python 3.12.10 环境，安装 `requirements-dev.txt` 并核实导入来自解压目录。运行 `tools/test_unit.py` 共登记 5121 项，其中 17 项跳过，失败与错误均为 0；分发源码指纹 `96598b4c97cf49651ccf8ae8f44213d3123644bfd913da9ce20d53adadfb2151`（无 Git 元数据）。工作树的 5129 项回归含 6 项跳过。

已复核 [BUG-242](../work-items/BUG-242.md)、[FEAT-122](../work-items/FEAT-122.md)、[FEAT-023](../work-items/FEAT-023.md) 与 [BUG-236](../work-items/BUG-236.md) 的交付内容与本版实际能力相符。Creo 9、Creo 12.4 实机与 WorkBuddy 黑盒仍按工作卡跟踪。

## 历史版本归档说明

`v0.59.0` 及更早版本的发布后核对记录已从工作区主干移出，完整历史保留在 Git 标签 `archive/pre-docs-cleanup-v0.60.1` 及对应版本的 GitHub Release。
