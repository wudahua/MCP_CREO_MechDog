# RELEASE-0.129.0 发布记录

上一版本：0.128.10。2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚。

## FEAT-263 · CrossCAD-IR v1.3.0

升级依赖后重启 MCP 服务，检查 `creo_server_info.crosscad` 的包版本为 `1.3.0`，支持 Profile 1.3、1.2、1.1、1.0。服务声明保持 L2。此次无需重编 `creo_worker.exe`。

- Profile 1.3 的 39 种节点中，36 种可在满足前置条件时离线编译。拔模限无偏移基准面、轴向拔模和平面锚点。筋限单直线，外置折边限 90° 外尖角总高。开放偏移仅生成独立 XY 矩形平面，不保留偏移关联。
- 拉伸终止方式请写 `end`。1.3 拒绝 `end_condition`，1.0–1.2 接受合法旧值，双键冲突或枚举非法时拒绝。1.3 旋转曲面须给出二维轴线 `axis`。遇到未定位的几何引用，请在源模型重新采样。
- 使用原点定位拉伸终止面时，须确认原点在面内并标记 `origin_anchor_verified=true`。仅旧图编译保留矩形背面的自动核验，结果写入临时副本，原图不变。
- Windows x64 / Python 3.12，官方 48 项与内置 9 项对拍零差异。官方 L1、L2 各 48/48，均未调用原生程序。Creo 10 五件保存重载沿用[上游 PR #51](https://github.com/wudahua/CrossCAD-IR/pull/51) 的既有证据。本轮未重跑实机，未验收 Creo 9 SDK 编译与运行或 Creo 12.4。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.129.0

- `MCP_CREO_MechDog-0.129.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.129.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.129.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.129.0-seed-library.zip.sha256`。两次构建 SHA256 均为 `1f57164aeebbd251b8b5f08c930fb7b93cf6410c15d6603472e3705a6723d89f`。

远端核对通过。Release `501816819` 于 `2026-12-29T03:31:09Z` 正式发布。发布时远端 main、本地及远端附注标签 `v0.129.0`（对象 `ad380b7aaeea89d9821bd1ec3b442af4b822810f`）均指向 `1ba7168988946fd7efbf59f5de103d7a35f0cc2e`。

核对时间 `2026-12-29T03:31:56+00:00`（北京时间 `2026-12-29T11:31:56+08:00`）。`git ls-remote`、`gh release view`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.129.0`、`gh release download` 与 `python tools/check_release_assets.py --tag v0.129.0` 均为 exit 0。四件下载内容与本地构建逐字节相同，两份 sidecar 及正文中的 ZIP 摘要核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.129.0-seed-library.zip` | 672555 | `1f57164aeebbd251b8b5f08c930fb7b93cf6410c15d6603472e3705a6723d89f` |
| `MCP_CREO_MechDog-0.129.0-seed-library.zip.sha256` | 108 | `bbd7becf93c157266cc9a7e2e5492d4a7d39356b823b3c97d656537e99586b19` |
| `MCP_CREO_MechDog-0.129.0-source.zip` | 6876039 | `567ac057ac2c844a0a09d8bd6693c3590019ae86e316b19875b70625e9d9d07f` |
| `MCP_CREO_MechDog-0.129.0-source.zip.sha256` | 102 | `de4d007bec13fc62e840b14f875b569adbd160c0a400411c747b95dea10675ba` |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-263 | FEAT | 已完成（0.129.0 交付） | 0.129.0 | v0.129.0 | Profile 1.3 消费与依赖升锁，已归档至 BACKLOG_COMPLETED，无开放余项。 |

## 验证与前版核对

开发基线 `f91be225`。上游 `v1.3.0` 指向 `37ef674`。执行 `tools/crosscad_parity_check.py --conformance-dir <v1.3.0>` 和 `crosscad-ir conformance run`，结果见上文。全量单测通过，6382 项，跳过 15 项。解压目录独立全测 6374 项，跳过 24 项。两次均无失败或错误。使用 full 工具集运行 `tools/dev_check.py`，以受测提交的报告绑定 `tools/package.py`，解压运行五套冒烟测试。实际提交、报告与远端核验见主干 POSTCHECK。

上一正式包 `v0.128.10` 提交 `5b1279f562c953264324dfb28b76f531c883ff39`。与该包比较，`native/third_party` 两份文件原字节一致。原生源码未改，不更改注册路径或分发 DLL。当前工作目录的 loader 与前版记录一致，worker 和回调为不同的本机构建，未用于离线验收，不据此判定运行中会话身份。

| 文件 | 本机 SHA256 |
| --- | --- |
| creo_blend_loader.dll | cb7cdb450cbe5b3102d98f15a4970b50ee4ca598d35eb44da90a8ada529308b5 |
| creo_blend_sync.dll | b7a6f2d5234810df09abe29bed0f3fec430f65901b39d2266f6ef5a277b477b5 |
| creo_worker.exe | 2febdef3c41fca672c01b4d16d2367d2e4c3195bc9a59c64f4db564ded01ef3e |
