# 发布后附件核对记录（2026-11-07）

本文件补记 DEV-075 指出的缺口：`RELEASING.md` 第 7 步要求「发布后用 `gh release view` 或 `tools/check_release_assets.py --tag <tag>` 核对远端恰有四个附件、两个 sidecar 与对应远端 ZIP 摘要一致」。本文件仅保留当前版本及上一版本的发布后核对段落，`v0.95.0` 及更早历史核对记录永久归档在 Git 标签 `archive/pre-docs-cleanup-v0.96.1`。

## v0.162.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.162.0

- `MCP_CREO_MechDog-0.162.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.162.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.162.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.162.0-seed-library.zip.sha256`。种子包 SHA256 为 `3438392ead740b226617ef5874876b0138055c2139716711a1c9b73eb3551928`。

### v0.162.0 发布后核对

Release 507772153 于 `2027-01-02T15:39:46Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.162.0` 指向冻结提交 `cf8760f27ddcacec20695ba710ee24ce1eae7230`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.162.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.162.0 --version 0.162.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.162.0-seed-library.zip` | 672554 | `3438392ead740b226617ef5874876b0138055c2139716711a1c9b73eb3551928` |
| `MCP_CREO_MechDog-0.162.0-seed-library.zip.sha256` | 108 | `d26b9300bfc21db7cd14d5c01ca0355a1a0392448642190825dfaef2eb7f8c36` |
| `MCP_CREO_MechDog-0.162.0-source.zip` | 8243417 | `d7e198254c977f74d9e391e4fb76489c5b156fad397912a97c8c9d50d840745c` |
| `MCP_CREO_MechDog-0.162.0-source.zip.sha256` | 102 | `2019664d7d5ebab1366835c63231c0be0407e69160d0ba539c2358361f065e09` |

官方全量单测：`version=0.162.0`，`run_id=d5ab2cc5be9e44b189ec847c6d5f1bfb`，`source_fingerprint=a8cb0c1b0b6fca17aa20b8d1f74d519d1108bedceba4da1ca98e5751844aef70`，共 7053 项，跳过 14 项，0 失败、0 错误，耗时 113.47 秒；测试在冻结提交 `cf8760f27ddcacec20695ba710ee24ce1eae7230` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `3438392ead740b226617ef5874876b0138055c2139716711a1c9b73eb3551928`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.162.0.md)。

## v0.161.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.161.0

- `MCP_CREO_MechDog-0.161.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.161.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.161.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.161.0-seed-library.zip.sha256`。种子包 SHA256 为 `b0b301d7925cf5555c2753b0fd1de5e26bfa966ee2cf13683e5f9e173c3d0d7e`。

### v0.161.0 发布后核对

Release 507707822 于 `2027-01-02T14:33:30Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.161.0` 指向冻结提交 `b81039319ad6ae25d711d2f008a7b5d28981554d`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.161.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.161.0 --version 0.161.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.161.0-seed-library.zip` | 672555 | `b0b301d7925cf5555c2753b0fd1de5e26bfa966ee2cf13683e5f9e173c3d0d7e` |
| `MCP_CREO_MechDog-0.161.0-seed-library.zip.sha256` | 108 | `956802c863f1e8f37243bdbd564b8ef8299765c83391874a9d32aad1f76fea4f` |
| `MCP_CREO_MechDog-0.161.0-source.zip` | 8226646 | `034c47f3c5065b03c34f16dffb0078bce6b7f662fbfafdd32cfb7d46f19f1bc6` |
| `MCP_CREO_MechDog-0.161.0-source.zip.sha256` | 102 | `5619012fbf9072ba70c2da3fb0ca02e70f6b097940e405f36c19e01266dd2ef5` |

官方全量单测：`version=0.161.0`，`run_id=046e67f284ad4c22a956700c4ed59bb2`，`source_fingerprint=0ca1b32c16f9800c65a3c04a01731447a3203483a42186d94333b624baf5bae6`，共 7032 项，跳过 14 项，0 失败、0 错误，耗时 114.83 秒；测试在冻结提交 `b81039319ad6ae25d711d2f008a7b5d28981554d` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `b0b301d7925cf5555c2753b0fd1de5e26bfa966ee2cf13683e5f9e173c3d0d7e`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.161.0.md)。

## v0.160.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.160.0

- `MCP_CREO_MechDog-0.160.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.160.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.160.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.160.0-seed-library.zip.sha256`。种子包 SHA256 为 `da330e19c81e2a217bdef649fe66e851d0c97f695271ffbf411112d05a81b1af`。

### v0.160.0 发布后核对

Release 507636135 于 `2027-01-02T13:17:11Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.160.0` 指向冻结提交 `0a229596439ca611f9750048d0ac2e1715756142`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.160.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.160.0 --version 0.160.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.160.0-seed-library.zip` | 672554 | `da330e19c81e2a217bdef649fe66e851d0c97f695271ffbf411112d05a81b1af` |
| `MCP_CREO_MechDog-0.160.0-seed-library.zip.sha256` | 108 | `91cb6a050f1d2e7235bbec6788a6e1d3d65683db3135ca8c7e9b2f12e23ea809` |
| `MCP_CREO_MechDog-0.160.0-source.zip` | 8197920 | `dec6481d6b543563ffbde6e7693f6864acb11ccad27ec28198d7bce8b52acd5c` |
| `MCP_CREO_MechDog-0.160.0-source.zip.sha256` | 102 | `e72128fc92503ca1fbd480b04634e213d4ac5aebaf9687e8ec11df7b3ff354e0` |

官方全量单测：`version=0.160.0`，`run_id=e5c50a7484414d4d83161df40e423c12`，`source_fingerprint=15d084947108f2bbb1b0219f21620ec84321eafaad39fd8a13e7985a06aa713c`，共 7018 项，跳过 31 项，0 失败、0 错误，耗时 197.17 秒；测试在冻结提交 `0a229596439ca611f9750048d0ac2e1715756142` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `da330e19c81e2a217bdef649fe66e851d0c97f695271ffbf411112d05a81b1af`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.160.0.md)。

## v0.159.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.159.0

- `MCP_CREO_MechDog-0.159.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.159.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.159.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.159.0-seed-library.zip.sha256`。种子包 SHA256 为 `57c4d71addfe5e7eefb1870f3898aaa2c7ce02d6eece612ac1417bafe674816b`。

### v0.159.0 发布后核对

Release 507623267 于 `2027-01-02T13:03:57Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.159.0` 指向冻结提交 `7c758e0ab8500237bf52640b3f45979114b55e6a`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.159.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.159.0 --version 0.159.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.159.0-seed-library.zip` | 672555 | `57c4d71addfe5e7eefb1870f3898aaa2c7ce02d6eece612ac1417bafe674816b` |
| `MCP_CREO_MechDog-0.159.0-seed-library.zip.sha256` | 108 | `3c962baf025609236de1a0fdf966e6f39731964eb70a251cadd44fbce8b05a1c` |
| `MCP_CREO_MechDog-0.159.0-source.zip` | 8181686 | `a3090eb31a6d6e1c00d722a86b2e3a93dd6877afd23aaaec1fbbdd384d315acf` |
| `MCP_CREO_MechDog-0.159.0-source.zip.sha256` | 102 | `614f758f7520e17352f5cdef84edc8cc25e52a46dcdbc83c4b3ac1a0807355fc` |

官方全量单测：`version=0.159.0`，`run_id=646c073e1477498187d11caf6b0a4aed`，`source_fingerprint=430df533c7ad689d982b08f974645a5fd749def07e9e3ba2c874811f63fda318`，共 7004 项，跳过 14 项，0 失败、0 错误，耗时 102.27 秒；测试在冻结提交 `7c758e0ab8500237bf52640b3f45979114b55e6a` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `57c4d71addfe5e7eefb1870f3898aaa2c7ce02d6eece612ac1417bafe674816b`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.159.0.md)。

## v0.158.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.158.0

- `MCP_CREO_MechDog-0.158.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.158.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.158.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.158.0-seed-library.zip.sha256`。种子包 SHA256 为 `1146c5d795dee4c916f64803d63f2c7a5646a502fb4de3d831c010c7047403e4`。

### v0.158.0 发布后核对

Release 507615297 于 `2027-01-02T12:55:07Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.158.0` 指向冻结提交 `2b7bddbe479eed37606fc8e344abf8686347cd1c`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.158.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.158.0 --version 0.158.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.158.0-seed-library.zip` | 672555 | `1146c5d795dee4c916f64803d63f2c7a5646a502fb4de3d831c010c7047403e4` |
| `MCP_CREO_MechDog-0.158.0-seed-library.zip.sha256` | 108 | `a2756028d38e9044666f75d5fb63a19a9e7a17be7caa1ee95aaafea59d57de7c` |
| `MCP_CREO_MechDog-0.158.0-source.zip` | 8163066 | `0cbf5f2ce752057bc1fa0bcc817e06ea8874f1e4f0adfba76986da94e5fc03ff` |
| `MCP_CREO_MechDog-0.158.0-source.zip.sha256` | 102 | `7ac9f55e6e13222bb573c7d90cbaef0abdfa4a61f19c0f6c50fe0914f6062558` |

官方全量单测：`version=0.158.0`，`run_id=3e2380983b374e59aa3194977278eea1`，`source_fingerprint=548dde4f88328b7e0f39300db0a9f39410372b8723ab0ff9887e86e687be7196`，共 6994 项，跳过 14 项，0 失败、0 错误，耗时 112.72 秒；测试在冻结提交 `2b7bddbe479eed37606fc8e344abf8686347cd1c` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `1146c5d795dee4c916f64803d63f2c7a5646a502fb4de3d831c010c7047403e4`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.158.0.md)。

## v0.157.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.157.0

- `MCP_CREO_MechDog-0.157.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.157.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.157.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.157.0-seed-library.zip.sha256`。种子包 SHA256 为 `b0edbd9ee6bc04d029c2247885b67d330dcf6ca2a913fe45af84020b20ee7f34`。

### v0.157.0 发布后核对

Release 507424344 于 `2027-01-02T09:04:38Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.157.0` 指向冻结提交 `cfa6c2a6ecdf0507067731e4361e44ba39898554`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.157.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.157.0 --version 0.157.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.157.0-seed-library.zip` | 672555 | `b0edbd9ee6bc04d029c2247885b67d330dcf6ca2a913fe45af84020b20ee7f34` |
| `MCP_CREO_MechDog-0.157.0-seed-library.zip.sha256` | 108 | `eb6381e26c5d8c81046b4838eba97da6930d73de5b686f40cabca6925a339daa` |
| `MCP_CREO_MechDog-0.157.0-source.zip` | 8143368 | `0cc749a8e862e4c309ec597650093fbe7067a887bd4fb9cb81be9962170f6a67` |
| `MCP_CREO_MechDog-0.157.0-source.zip.sha256` | 102 | `bd2926d4f0b4a6cc1b6d125511d9147e2000541018dfc4d3cc9e9865683118db` |

官方全量单测：`version=0.157.0`，`run_id=e6e55a14108e43069bb851ebd49332fd`，`source_fingerprint=771d65dae9b28ce3889a6c31e5a8f191a26acaeff8bf7884f4c39bd4916dfc8d`，共 6985 项，跳过 14 项，0 失败、0 错误，耗时 116.64 秒；测试在冻结提交 `cfa6c2a6ecdf0507067731e4361e44ba39898554` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `b0edbd9ee6bc04d029c2247885b67d330dcf6ca2a913fe45af84020b20ee7f34`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.157.0.md)。

## v0.156.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.156.0

- `MCP_CREO_MechDog-0.156.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.156.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.156.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.156.0-seed-library.zip.sha256`。种子包 SHA256 为 `680cf2b7a97b5aabbff5f3a3fc6ed751f7e0c28827c465a9807e8ff66ca1372d`。

### v0.156.0 发布后核对

Release 507414664 于 `2027-01-02T08:51:47Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.156.0` 指向冻结提交 `7ef9a8a64e5f175e1d2df9b3c80103ebc01efab1`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.156.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.156.0 --version 0.156.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.156.0-seed-library.zip` | 672555 | `680cf2b7a97b5aabbff5f3a3fc6ed751f7e0c28827c465a9807e8ff66ca1372d` |
| `MCP_CREO_MechDog-0.156.0-seed-library.zip.sha256` | 108 | `ae5206ca5b506f89593bb19a15a7f42d95fce8b40d4059377c55c0ca1545632f` |
| `MCP_CREO_MechDog-0.156.0-source.zip` | 8132392 | `4fe704bb435ad33f4300ecfcdeb429b9908ea4f0bb1d2657111324c9cba19d65` |
| `MCP_CREO_MechDog-0.156.0-source.zip.sha256` | 102 | `8d9ca15e7a8b93d37d9d36ece3e98a23d79ce3d378660c2a2d09f08c3206724b` |

官方全量单测：`version=0.156.0`，`run_id=3608b9ae255e4879a6df9b3127f73542`，`source_fingerprint=20b852b748f705607fc143983b7f226853ce0ffdcc89fb5e209ead6255219b0b`，共 6972 项，跳过 14 项，0 失败、0 错误，耗时 110.88 秒；测试在冻结提交 `7ef9a8a64e5f175e1d2df9b3c80103ebc01efab1` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `680cf2b7a97b5aabbff5f3a3fc6ed751f7e0c28827c465a9807e8ff66ca1372d`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.156.0.md)。

## v0.155.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.155.0

- `MCP_CREO_MechDog-0.155.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.155.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.155.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.155.0-seed-library.zip.sha256`。种子包 SHA256 为 `6c8202fbc8a7537ca65ee4023ed2285650cc12e2ff6b304e869326fba1668c3b`。

### v0.155.0 发布后核对

Release 507364395 于 `2027-01-02T07:41:37Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.155.0` 指向冻结提交 `d823eaba3fedee078b8e950ef356387211c0acc1`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.155.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.155.0 --version 0.155.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.155.0-seed-library.zip` | 672555 | `6c8202fbc8a7537ca65ee4023ed2285650cc12e2ff6b304e869326fba1668c3b` |
| `MCP_CREO_MechDog-0.155.0-seed-library.zip.sha256` | 108 | `26a0520b2b949287bb04b4d879862fb7bb44053f4cb51a8bb6dd5f26f38b9279` |
| `MCP_CREO_MechDog-0.155.0-source.zip` | 8068424 | `2c76eb36499e3bd784e680ae1a085fa79a5381a5c28cdbfc862fc380b609eee9` |
| `MCP_CREO_MechDog-0.155.0-source.zip.sha256` | 102 | `50922d27403656f818fc996a8ddeec662e6f31df0a117c38ae77695c2f24974b` |

官方全量单测：`version=0.155.0`，`run_id=998aa752d6a646369e2401b56407d02f`，`source_fingerprint=1116e6a8a576712e7fe6e2fa3b3bbd781fae68d7c63b48957df7696aef21c053`，共 6950 项，跳过 14 项，0 失败、0 错误，耗时 128.17 秒；测试在冻结提交 `d823eaba3fedee078b8e950ef356387211c0acc1` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `6c8202fbc8a7537ca65ee4023ed2285650cc12e2ff6b304e869326fba1668c3b`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.155.0.md)。

## v0.154.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.154.1

- `MCP_CREO_MechDog-0.154.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.154.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.1-seed-library.zip.sha256`。种子包 SHA256 为 `d5c853429d48cc5238e0764d8c1aabda0df57c3091fd77993ce69398df70c3f0`。

### v0.154.1 发布后核对

Release 507297023 于 `2027-01-02T06:00:29Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.154.1` 指向冻结提交 `db6dca3b48c2676737e7f678eba741d0888363a8`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.154.1`（exit 0）以及 `python tools/check_release_assets.py --tag v0.154.1 --version 0.154.1`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.154.1-seed-library.zip` | 672555 | `d5c853429d48cc5238e0764d8c1aabda0df57c3091fd77993ce69398df70c3f0` |
| `MCP_CREO_MechDog-0.154.1-seed-library.zip.sha256` | 108 | `a0d38fbdbd362e459bcbf13b8586287906ee6e8d8d84de385d142a7aa230559f` |
| `MCP_CREO_MechDog-0.154.1-source.zip` | 8012629 | `9f596ddc3404cd998499085b50bf3d751363bac99a7d7180442abe9a5837a9f1` |
| `MCP_CREO_MechDog-0.154.1-source.zip.sha256` | 102 | `aa2796ccc9838f0d37b02851d75036f69a8736b3eb26de6ffa43a13e6415aae7` |

官方全量单测：`version=0.154.1`，`run_id=db95d3ccef924bf4975a2578516e4558`，`source_fingerprint=f6c635981e0b812597c39db342f82711c1048b406736ba2dea46d5b38eec9367`，共 6923 项，跳过 39 项，0 失败、0 错误，耗时 98.39 秒；测试在冻结提交 `db6dca3b48c2676737e7f678eba741d0888363a8` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `d5c853429d48cc5238e0764d8c1aabda0df57c3091fd77993ce69398df70c3f0`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.154.1.md)。

## v0.154.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.154.0

- `MCP_CREO_MechDog-0.154.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.154.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.0-seed-library.zip.sha256`。种子包 SHA256 为 `880a67e994b117a365a85c4ed72ad22a63780a37db2be494a8377892a29210a8`。

### v0.154.0 发布后核对

Release 507236111 于 `2027-01-02T04:28:25Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.154.0` 指向冻结提交 `c1cd6063a1d5736c0b499454144efae5a0a54309`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.154.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.154.0 --version 0.154.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.154.0-seed-library.zip` | 672555 | `880a67e994b117a365a85c4ed72ad22a63780a37db2be494a8377892a29210a8` |
| `MCP_CREO_MechDog-0.154.0-seed-library.zip.sha256` | 108 | `c6db4fbe4c028fc1c74983cf6b78c651f06cd484c5824324daef1cd7c5e89f73` |
| `MCP_CREO_MechDog-0.154.0-source.zip` | 7987004 | `6622c2a5a1543b6904eead0e8bd8dfcceb2c0f51263ec14b9ebbdfbb40855d23` |
| `MCP_CREO_MechDog-0.154.0-source.zip.sha256` | 102 | `34071f0e46eb87ea0c06942317b40fc4358bc5f896f2b351467298ebc0e867b6` |

官方全量单测：`version=0.154.0`，`run_id=81eeb016113c46caa6a3df1127c53e5c`，`source_fingerprint=d447b5ba19de3b1d07f18b7aab69ad1f5423c0ba7a0c6117085a5a2667f4e8ef`，共 6931 项，跳过 14 项，0 失败、0 错误，耗时 113.03 秒；测试在冻结提交 `c1cd6063a1d5736c0b499454144efae5a0a54309` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `880a67e994b117a365a85c4ed72ad22a63780a37db2be494a8377892a29210a8`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.154.0.md)。

## v0.153.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.153.1

- `MCP_CREO_MechDog-0.153.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.153.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.1-seed-library.zip.sha256`。种子包 SHA256 为 `782bc76c92b1659e015ff7ba26a0c247c5297790315a626c39852c476725b54c`。

### v0.153.1 发布后核对

Release 507134763 于 `2027-01-02T02:02:24Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.153.1` 指向冻结提交 `6a53641356adbafb4e821acd20bec1f6b6e7b012`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.153.1`（exit 0）以及 `python tools/check_release_assets.py --tag v0.153.1 --version 0.153.1`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.153.1-seed-library.zip` | 672555 | `782bc76c92b1659e015ff7ba26a0c247c5297790315a626c39852c476725b54c` |
| `MCP_CREO_MechDog-0.153.1-seed-library.zip.sha256` | 108 | `4675f56e38fb573f34ed9a923c1b7094b5925219c170706c8337c08b35334e5f` |
| `MCP_CREO_MechDog-0.153.1-source.zip` | 7965423 | `c38d7929ec2327273533bf4b005ff3829aac892d719cc7a4aa333171a64eaa06` |
| `MCP_CREO_MechDog-0.153.1-source.zip.sha256` | 102 | `5127466fdef68233e0f299f564078f9557866be7791be9f71c98c286452239be` |

官方全量单测：`version=0.153.1`，`run_id=7d1d1ac3cf4b45e9b556db75c3b32ce8`，`source_fingerprint=6a4dfe042d622ab50dec9325b670373005dcb1d18238bdd8164724c12a793ad6`，共 6925 项，跳过 14 项，0 失败、0 错误，耗时 116.91 秒；测试在冻结提交 `6a53641356adbafb4e821acd20bec1f6b6e7b012` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `782bc76c92b1659e015ff7ba26a0c247c5297790315a626c39852c476725b54c`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.153.1.md)。

## v0.153.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.153.0

- `MCP_CREO_MechDog-0.153.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.153.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.0-seed-library.zip.sha256`。种子包 SHA256 为 `f939aaed07b2cb8cd312449aa7ca027ca994ad189bef2dac3c20a5913e11d56b`。

### v0.153.0 发布后核对

Release 507082131 于 `2027-01-02T00:48:36Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.153.0` 指向冻结提交 `4b5140f8f6235dcbe39921d3364910203009885b`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.153.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.153.0 --version 0.153.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.153.0-seed-library.zip` | 672555 | `f939aaed07b2cb8cd312449aa7ca027ca994ad189bef2dac3c20a5913e11d56b` |
| `MCP_CREO_MechDog-0.153.0-seed-library.zip.sha256` | 108 | `329679bbf9667471f38ed12aa1ed8f4df1273f1bb8c91ae13db88b03e8e3e7d8` |
| `MCP_CREO_MechDog-0.153.0-source.zip` | 7959328 | `f900148f85ed6ceaa7600032f50d059624997671546409d6fc38afa6dcd04acb` |
| `MCP_CREO_MechDog-0.153.0-source.zip.sha256` | 102 | `f31011dc429ac33912b8c84b916d1aa22f68e3dc96d2ee9cd65644eaad139b42` |

官方全量单测：`version=0.153.0`，`run_id=2a85e03002d2439299cb2f5227279f51`，`source_fingerprint=93ce72eb510bd4dbd93be122c07fb3c9bec195a5fbe1caa4cb38a90c96a9cb13`，共 6924 项，跳过 14 项，0 失败、0 错误，耗时 118.25 秒；测试在冻结提交 `4b5140f8f6235dcbe39921d3364910203009885b` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `f939aaed07b2cb8cd312449aa7ca027ca994ad189bef2dac3c20a5913e11d56b`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.153.0.md)。

## v0.152.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.152.0

- `MCP_CREO_MechDog-0.152.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.152.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.152.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.152.0-seed-library.zip.sha256`。种子包 SHA256 为 `3ba84a93b28f884ee3a33e822ed183c2d5f75dae86b17b73d319bd029e529261`。

### v0.152.0 发布后核对

Release 506653909 于 `2027-01-01T16:18:04Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.152.0` 指向冻结提交 `e2a9f1ebdab9bef40a5e829bb7b10521d6f886c5`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.152.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.152.0 --version 0.152.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.152.0-seed-library.zip` | 672556 | `3ba84a93b28f884ee3a33e822ed183c2d5f75dae86b17b73d319bd029e529261` |
| `MCP_CREO_MechDog-0.152.0-seed-library.zip.sha256` | 108 | `9d8d8705b536c71a5c9b1f8b29e147102f37df5b2f1206f4635c3cedb782b5e0` |
| `MCP_CREO_MechDog-0.152.0-source.zip` | 7944208 | `3a068edb95cbd500264cc606f271c0b361023b71fd58d2c84c5f22b975b3023b` |
| `MCP_CREO_MechDog-0.152.0-source.zip.sha256` | 102 | `9e43b42f40023a14f1320eece1e129d14c19d9d458764ae1511974b40d431b08` |

官方全量单测：`version=0.152.0`，`run_id=a1f01084b2b74d1d9b3db0c7c660d394`，`source_fingerprint=5a44ced2bed135eefe0bae9564d23f47e3d9639e7fa4b13fb1e192f9a114ef66`，共 6903 项，跳过 14 项，0 失败、0 错误，耗时 106.58 秒；测试在冻结提交 `e2a9f1ebdab9bef40a5e829bb7b10521d6f886c5` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `3ba84a93b28f884ee3a33e822ed183c2d5f75dae86b17b73d319bd029e529261`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.152.0.md)。

## v0.151.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.151.0

- `MCP_CREO_MechDog-0.151.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.151.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.151.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.151.0-seed-library.zip.sha256`。种子包 SHA256 为 `2d30ecc810d5f6be431700130b5d49d9d4def35d61ebb7c4855a44595f08c835`。

### v0.151.0 发布后核对

Release 506489862 于 `2027-01-01T13:13:52Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.151.0` 指向冻结提交 `8dd48fd7ef7bc167dde17a627c6a057079f12774`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.151.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.151.0 --version 0.151.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.151.0-seed-library.zip` | 672555 | `2d30ecc810d5f6be431700130b5d49d9d4def35d61ebb7c4855a44595f08c835` |
| `MCP_CREO_MechDog-0.151.0-seed-library.zip.sha256` | 108 | `8757327c170ae8147da533098cefc7f35ffff35a348ea2ea2140a17f08bc1e06` |
| `MCP_CREO_MechDog-0.151.0-source.zip` | 7919678 | `5986a70730b2041ab2417d44af0291ed95386c38e30ca5e217ddfca94018ba11` |
| `MCP_CREO_MechDog-0.151.0-source.zip.sha256` | 102 | `018947b10c83f6dab3a8bba08798607a86d677d519db6bc5ad84beb61258a9c5` |

官方全量单测：`version=0.151.0`，`run_id=9a5d663e3eb048cc8b90e4789d546944`，`source_fingerprint=cfd0efe44609db552ac123165cfb6764d728ce3f864b92f766bf2dd462634539`，共 6869 项，跳过 14 项，0 失败、0 错误，耗时 112.84 秒；测试在冻结提交 `8dd48fd7ef7bc167dde17a627c6a057079f12774` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `2d30ecc810d5f6be431700130b5d49d9d4def35d61ebb7c4855a44595f08c835`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.151.0.md)。

## v0.150.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.150.0

- `MCP_CREO_MechDog-0.150.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.150.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.150.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.150.0-seed-library.zip.sha256`。种子包 SHA256 为 `072275b010beaa721eca1091b4e340d0c3869b5e94033e252b24ec47219a3590`。

### v0.150.0 发布后核对

Release 506355578 于 `2027-01-01T10:24:14Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.150.0` 指向冻结提交 `cd99d1ff08223d41624be87d8184321420821a84`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.150.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.150.0 --version 0.150.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.150.0-seed-library.zip` | 672554 | `072275b010beaa721eca1091b4e340d0c3869b5e94033e252b24ec47219a3590` |
| `MCP_CREO_MechDog-0.150.0-seed-library.zip.sha256` | 108 | `964ef5bb530596d5831dc3b5830ef8590b864910e3907e3ddbe5d1a8648460ec` |
| `MCP_CREO_MechDog-0.150.0-source.zip` | 7911852 | `46ce9f76215217099f371adcd9e59fb19a4f90567affae82b246f9c638fccc0d` |
| `MCP_CREO_MechDog-0.150.0-source.zip.sha256` | 102 | `3e483122908f3e13e38e236f6d0e150562be74b35aeb424f05e9db5effd51f20` |

官方全量单测：`version=0.150.0`，`run_id=94b0e66afc074703afdb03971b76aa32`，`source_fingerprint=37886c8a3695fc9795dd84715ecb2cb6975ca4d68c951674c2b6f3452af56d22`，共 6865 项，跳过 14 项，0 失败、0 错误，耗时 112.86 秒；测试在冻结提交 `cd99d1ff08223d41624be87d8184321420821a84` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `072275b010beaa721eca1091b4e340d0c3869b5e94033e252b24ec47219a3590`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.150.0.md)。

## v0.149.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.149.0

- `MCP_CREO_MechDog-0.149.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.149.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.149.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.149.0-seed-library.zip.sha256`。种子包 SHA256 为 `aacdccc040bce969a722977d96e1e9b94fa4e83c81698b906353409a96745dd5`。

### v0.149.0 发布后核对

Release 506153405 于 `2027-01-01T05:17:13Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.149.0` 指向冻结提交 `51700d33b592d870f0afa117162a6180dc9862a9`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.149.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.149.0 --version 0.149.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.149.0-seed-library.zip` | 672555 | `aacdccc040bce969a722977d96e1e9b94fa4e83c81698b906353409a96745dd5` |
| `MCP_CREO_MechDog-0.149.0-seed-library.zip.sha256` | 108 | `b41a4e7bf54cc20c7a650690c913d68b8cf2ad268cdbbe894e8b5a23f8b05816` |
| `MCP_CREO_MechDog-0.149.0-source.zip` | 7891131 | `715e6f0b91353c58eb01f24fe6a4a54ca47ba9123e40f096b12473bad93801d0` |
| `MCP_CREO_MechDog-0.149.0-source.zip.sha256` | 102 | `ce9443421379960093ff3fbc77c7fb5b03f0adf288d9775eedceb63a780ff7c3` |

官方全量单测：`version=0.149.0`，`run_id=92f8c549c3584a6da6ca933eef27684e`，`source_fingerprint=e2af4b3c1f23b06cb2df9f3bc1b52c7e94a06d0347a82092569ee1217bbf7c59`，共 6835 项，跳过 14 项，0 失败、0 错误，耗时 117.73 秒；测试在冻结提交 `51700d33b592d870f0afa117162a6180dc9862a9` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `aacdccc040bce969a722977d96e1e9b94fa4e83c81698b906353409a96745dd5`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.149.0.md)。

## v0.148.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.148.1

- `MCP_CREO_MechDog-0.148.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.148.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.1-seed-library.zip.sha256`。种子包 SHA256 为 `080eeb154d6f483cd9f54fa3b4396a6c9c41641190278c379c2132dedd24ae86`。

### v0.148.1 发布后核对

Release 506101071 于 `2027-01-01T03:51:09Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.148.1` 指向冻结提交 `272d52db322eb927aeacc14f2ea08c6f91083afb`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.148.1`（exit 0）以及 `python tools/check_release_assets.py --tag v0.148.1 --version 0.148.1`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.148.1-seed-library.zip` | 672555 | `080eeb154d6f483cd9f54fa3b4396a6c9c41641190278c379c2132dedd24ae86` |
| `MCP_CREO_MechDog-0.148.1-seed-library.zip.sha256` | 108 | `855810afdd280e9000115ff4f78b2eea19c8f9e0464e06152fc1dd037dbe7323` |
| `MCP_CREO_MechDog-0.148.1-source.zip` | 7880452 | `7e747c85631ebe105698e04ba8069fa4d6038dc06820c1ea203849c4018c2b31` |
| `MCP_CREO_MechDog-0.148.1-source.zip.sha256` | 102 | `6f6bccb0c061faa73cb7071b5261652db8b5b76502e37bdcd2b786803af23b74` |

官方全量单测：`version=0.148.1`，`run_id=cfb7e4b1026444ee858f8d5648cf4377`，`source_fingerprint=2374357ca94cad1527a7dc87584dc6be3a8a73461dc30f7e0585f5d774337386`，共 6831 项，跳过 14 项，0 失败、0 错误，耗时 108.69 秒；测试在冻结提交 `272d52db322eb927aeacc14f2ea08c6f91083afb` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `080eeb154d6f483cd9f54fa3b4396a6c9c41641190278c379c2132dedd24ae86`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.148.1.md)。

## v0.148.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.148.0

- `MCP_CREO_MechDog-0.148.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.148.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.148.0-seed-library.zip.sha256`。种子包 SHA256 为 `0d5f59f3ebe924fe55c5049ba2704908cc19b73474cab33a08518688ddf10099`。

### v0.148.0 发布后核对

Release 506029587 于 `2027-01-01T01:55:21Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.148.0` 指向冻结提交 `e039e8a08647d7d846d4a916b508f6509e6530a0`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.148.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.148.0 --version 0.148.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.148.0-seed-library.zip` | 672555 | `0d5f59f3ebe924fe55c5049ba2704908cc19b73474cab33a08518688ddf10099` |
| `MCP_CREO_MechDog-0.148.0-seed-library.zip.sha256` | 108 | `5b4dad73019736c952a8dc7ef8df5995275e0d983c2ac71c52a7b068bdaef354` |
| `MCP_CREO_MechDog-0.148.0-source.zip` | 7868059 | `de657b91299e6c094d275b1abdcc00103726aaf024842159a2ac70cb54af7a18` |
| `MCP_CREO_MechDog-0.148.0-source.zip.sha256` | 102 | `17c3401ede34458bf8224ea5a11e9fe809c5e2404d5fee4079e93ac449b9bb9e` |

官方全量单测：`version=0.148.0`，`run_id=a759f90aade84540b63ca15467384602`，`source_fingerprint=52cec9ca66a8ec0bd624539c967f665f5642c4ef9a840c7f9184cf6a05bc25ab`，共 6811 项，跳过 14 项，0 失败、0 错误，耗时 126.91 秒；测试在冻结提交 `e039e8a08647d7d846d4a916b508f6509e6530a0` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `0d5f59f3ebe924fe55c5049ba2704908cc19b73474cab33a08518688ddf10099`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.148.0.md)。

## v0.147.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.147.0

- `MCP_CREO_MechDog-0.147.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.147.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.147.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.147.0-seed-library.zip.sha256`。种子包 SHA256 为 `49475114a63f67458fdaca0bb2dc9a333a41c69fa1c95242516452790161c2d5`。

### v0.147.0 发布后核对

Release 506012693 于 `2027-01-01T01:29:18Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.147.0` 指向冻结提交 `e0f51e9d422813646f817b1b19ceedf626970c25`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.147.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.147.0 --version 0.147.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.147.0-seed-library.zip` | 672555 | `49475114a63f67458fdaca0bb2dc9a333a41c69fa1c95242516452790161c2d5` |
| `MCP_CREO_MechDog-0.147.0-seed-library.zip.sha256` | 108 | `5a812c7d1b425bc84920e0dfbf14a2b1f07c1f125832c1c5572ad4aa5ec9474f` |
| `MCP_CREO_MechDog-0.147.0-source.zip` | 7847917 | `8421fc1ada2851646875d64ecd945116517e39718ed70785fe01823f3b071130` |
| `MCP_CREO_MechDog-0.147.0-source.zip.sha256` | 102 | `1899a73ae37eb1d66ac7d3b8e009c0780922bd0b0e78044ec47c139b123dab26` |

官方全量单测：`version=0.147.0`，`run_id=c526371c54b744f38d3ac513dea9c459`，`source_fingerprint=717dfe434e5ff618e592a857e43cb7afd6a327cd3a73c6217a9794200f46d19d`，共 6805 项，跳过 14 项，0 失败、0 错误，耗时 101.58 秒；测试在冻结提交 `e0f51e9d422813646f817b1b19ceedf626970c25` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `49475114a63f67458fdaca0bb2dc9a333a41c69fa1c95242516452790161c2d5`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.147.0.md)。

## v0.146.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.146.0

- `MCP_CREO_MechDog-0.146.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.146.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.146.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.146.0-seed-library.zip.sha256`。种子包 SHA256 为 `d37cc981ecdcfb27a0de042c96b36e2f3b01fb02fc8f2266e193ed2a33358f4d`。

### v0.146.0 发布后核对

Release 505974208 于 `2027-01-01T00:30:46Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.146.0` 指向冻结提交 `6ba1d7d93c69b5a7c08f841d9f137521ea31b678`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.146.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.146.0 --version 0.146.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.146.0-seed-library.zip` | 672555 | `d37cc981ecdcfb27a0de042c96b36e2f3b01fb02fc8f2266e193ed2a33358f4d` |
| `MCP_CREO_MechDog-0.146.0-seed-library.zip.sha256` | 108 | `5f13aef5483580616ee9c4d8d6922151ca8a07a1762056014a1c873658af1d84` |
| `MCP_CREO_MechDog-0.146.0-source.zip` | 7777296 | `0dc97aa4ba7dd635a5251f40a78602491d86f2636a9c4569d7d014a77e8adabb` |
| `MCP_CREO_MechDog-0.146.0-source.zip.sha256` | 102 | `e48e6ad2c2a0b579bfe2a43869113ddcd229a2a3af1a6b2c6057eda03ddaca5c` |

官方全量单测：`version=0.146.0`，`run_id=fac16be439f34868ad0904aeea3750a0`，`source_fingerprint=d421c7f321062dbecb256f4502959b4009912b853605ad117ecc1bda60f4ea56`，共 6796 项，跳过 14 项，0 失败、0 错误，耗时 108.67 秒；测试在冻结提交 `6ba1d7d93c69b5a7c08f841d9f137521ea31b678` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `d37cc981ecdcfb27a0de042c96b36e2f3b01fb02fc8f2266e193ed2a33358f4d`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.146.0.md)。

## v0.145.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.145.0

- `MCP_CREO_MechDog-0.145.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.145.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.145.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.145.0-seed-library.zip.sha256`。种子包 SHA256 为 `b7294bbfa207fc0a83a792e7d1bcc035c995e88ac14149d7e9df183b2b46007b`。

### v0.145.0 发布后核对

Release 505276392 于 `2026-12-31T11:28:27Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.145.0` 指向冻结提交 `f6f72530bfd60b7be6f201769c2c57f437071af8`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.145.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.145.0 --version 0.145.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.145.0-seed-library.zip` | 672555 | `b7294bbfa207fc0a83a792e7d1bcc035c995e88ac14149d7e9df183b2b46007b` |
| `MCP_CREO_MechDog-0.145.0-seed-library.zip.sha256` | 108 | `f9635865e47e8826492c7fbadd6db25938405ddd8363a34d9603f89cf282c291` |
| `MCP_CREO_MechDog-0.145.0-source.zip` | 7754059 | `8c63c3f0b670bd7865ef0028adf5ba71bbbe153cdb265aebfe86deec8f5ca1b0` |
| `MCP_CREO_MechDog-0.145.0-source.zip.sha256` | 102 | `b282e2e21dc831609b38355ec509c2acfe96e9daef49bfd4ccdec04c8351407a` |

官方全量单测：`version=0.145.0`，`run_id=faa049ae910140bab771fd63e6d3870f`，`source_fingerprint=e124b01156891e9468a5a2de6f9b45f2e7dc37b72a62693f56dc9d7d39f7af2e`，共 6769 项，跳过 26 项，0 失败、0 错误，耗时 103.38 秒；测试在冻结提交 `f6f72530bfd60b7be6f201769c2c57f437071af8` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `b7294bbfa207fc0a83a792e7d1bcc035c995e88ac14149d7e9df183b2b46007b`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.145.0.md)。

## v0.144.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.144.0

- `MCP_CREO_MechDog-0.144.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.144.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.144.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.144.0-seed-library.zip.sha256`。种子包 SHA256 为 `1ae6536126104ad76e8505c15f0c913dbda3134639730c19e05515ce2f84ea20`。

### v0.144.0 发布后核对

Release 505147502 于 `2026-12-31T09:19:20Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.144.0` 指向冻结提交 `11f3d5579e8acfdf4fe02c9def60f29c9179a6f3`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.144.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.144.0 --version 0.144.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.144.0-seed-library.zip` | 672555 | `1ae6536126104ad76e8505c15f0c913dbda3134639730c19e05515ce2f84ea20` |
| `MCP_CREO_MechDog-0.144.0-seed-library.zip.sha256` | 108 | `97304ea4a576f6edbb95a39de222af0a2e423b82275f247d128960681762c0de` |
| `MCP_CREO_MechDog-0.144.0-source.zip` | 7734762 | `ffdf7c12f013c04e6ffb6ff316d9ad160a854bdc8a9c6d3898990fb5ca6a6107` |
| `MCP_CREO_MechDog-0.144.0-source.zip.sha256` | 102 | `35d10dfb5b8ad05afe2e7d7d77442311169c6c68e489f3b8f3dfdfe38acd201b` |

官方全量单测：`version=0.144.0`，`run_id=b455783436954e5ab9e855fa6dab9c61`，`source_fingerprint=22b23297286f015fa28b2b589827f42f3b734e9abca11d5b2e2912a9108da45d`，共 6770 项，跳过 18 项，0 失败、0 错误，耗时 112.08 秒；测试在冻结提交 `11f3d5579e8acfdf4fe02c9def60f29c9179a6f3` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `1ae6536126104ad76e8505c15f0c913dbda3134639730c19e05515ce2f84ea20`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.144.0.md)。

## v0.143.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.143.0

- `MCP_CREO_MechDog-0.143.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.143.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.143.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.143.0-seed-library.zip.sha256`。种子包 SHA256 为 `b9cce6b32ddf85ef113d3909fe064018d2ea2a97c6a0a4a831ee7c6eb6813260`。

### v0.143.0 发布后核对

Release 505018937 于 `2026-12-31T06:55:06Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.143.0` 指向冻结提交 `803c50b1de8bd2112ab84ed9f3eff68cbaada496`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.143.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.143.0 --version 0.143.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.143.0-seed-library.zip` | 672555 | `b9cce6b32ddf85ef113d3909fe064018d2ea2a97c6a0a4a831ee7c6eb6813260` |
| `MCP_CREO_MechDog-0.143.0-seed-library.zip.sha256` | 108 | `ac4b8185be71df334ff778f18043fa79fabc4d65208e275efbb6821595c91940` |
| `MCP_CREO_MechDog-0.143.0-source.zip` | 7717815 | `28cddf94dc84417555564d568631774086f962d8ccf088215f2c34975c04c260` |
| `MCP_CREO_MechDog-0.143.0-source.zip.sha256` | 102 | `8084a3a478d9075bfdc184eec81d710427e541fc112cac8db977b0f74f76dbba` |

官方全量单测：`version=0.143.0`，`run_id=a309c88a3cdc4217b3a4e929b849154c`，`source_fingerprint=b3541e836b821ec111b46fe5ec51c121c1724da80657c215f49d4950241f7440`，共 6766 项，跳过 18 项，0 失败、0 错误，耗时 108.69 秒；测试在冻结提交 `803c50b1de8bd2112ab84ed9f3eff68cbaada496` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `b9cce6b32ddf85ef113d3909fe064018d2ea2a97c6a0a4a831ee7c6eb6813260`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.143.0.md)。

## v0.142.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.142.1

- `MCP_CREO_MechDog-0.142.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.142.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.1-seed-library.zip.sha256`。种子包 SHA256 为 `fce3c0a37f83c4253eb44dbf1da097fcd1910194399cdd4cd1ca7bdf04d3cc68`。

### v0.142.1 发布后核对

Release 504993754 于 `2026-12-31T06:22:57Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.142.1` 指向冻结提交 `b634ffed9956b6ad05a934300847b33e25be4d53`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.142.1`（exit 0）以及 `python tools/check_release_assets.py --tag v0.142.1 --version 0.142.1`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.142.1-seed-library.zip` | 672554 | `fce3c0a37f83c4253eb44dbf1da097fcd1910194399cdd4cd1ca7bdf04d3cc68` |
| `MCP_CREO_MechDog-0.142.1-seed-library.zip.sha256` | 108 | `87a8502c301e26cfb2a5beb92df9282974f3ee2c7edd32395f89cc62ce2dc837` |
| `MCP_CREO_MechDog-0.142.1-source.zip` | 7707045 | `6327e483cff94ff63942a8cc63c76f5b45bf7de690b7c149fc1fe059dd90f250` |
| `MCP_CREO_MechDog-0.142.1-source.zip.sha256` | 102 | `dafab4771cf7612bfed6ff2c8d31fe07f6210370a75fbf8dc3c27c6e2d590c4a` |

官方全量单测：`version=0.142.1`，`run_id=8a6810f77d5943628ea632d6c942292f`，`source_fingerprint=b8d909f3217b336eaae3a1b2f15404408ab1507d406416d81bc428b47463699f`，共 6759 项，跳过 31 项，0 失败、0 错误，耗时 178.81 秒；测试在冻结提交 `b634ffed9956b6ad05a934300847b33e25be4d53` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `fce3c0a37f83c4253eb44dbf1da097fcd1910194399cdd4cd1ca7bdf04d3cc68`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.142.1.md)。

## v0.142.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.142.0

- `MCP_CREO_MechDog-0.142.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.142.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.142.0-seed-library.zip.sha256`。种子包 SHA256 为 `a2bad79679c7f7788e7696213f401f93c3053e31f627f1d87ce7bf8e9aca0629`。

### v0.142.0 发布后核对

Release 504974827 于 `2026-12-31T05:58:46Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.142.0` 指向冻结提交 `9cbb1494b51982cbf9cd05a8bec2f937114ebf14`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.142.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.142.0 --version 0.142.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.142.0-seed-library.zip` | 672554 | `a2bad79679c7f7788e7696213f401f93c3053e31f627f1d87ce7bf8e9aca0629` |
| `MCP_CREO_MechDog-0.142.0-seed-library.zip.sha256` | 108 | `e18ac5a79d75308753886271fe083102b02d701e5432571135504234f315bcd2` |
| `MCP_CREO_MechDog-0.142.0-source.zip` | 7699782 | `b48a56ec995142b5dadabd23366a364d8cf245a96fb03a3b7b167fa1bda563e3` |
| `MCP_CREO_MechDog-0.142.0-source.zip.sha256` | 102 | `f38edcad2308246881dd3b704662d213423eaaf152bda6cd59cd15204ae70a65` |

官方全量单测：`version=0.142.0`，`run_id=6ef6abeb951e4cc795dc6fc328660c31`，`source_fingerprint=f3a628aebc0f737efbee7d10077623539f415741eec8e4a877be9fb077156340`，共 6759 项，跳过 31 项，0 失败、0 错误，耗时 170.28 秒；测试在冻结提交 `9cbb1494b51982cbf9cd05a8bec2f937114ebf14` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `a2bad79679c7f7788e7696213f401f93c3053e31f627f1d87ce7bf8e9aca0629`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.142.0.md)。

## v0.141.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.141.1

- `MCP_CREO_MechDog-0.141.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.141.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.1-seed-library.zip.sha256`。种子包 SHA256 为 `6c2c62f18f39582ef804321f4bf8ce9e37da9562c5e7616abb0b66159f3face4`。

### v0.141.1 发布后核对

Release 504926442 于 `2026-12-31T04:56:10Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.141.1` 指向冻结提交 `5b9a5ac2b56f8005e65823a0e5814f518aafa0fa`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.141.1`（exit 0）以及 `python tools/check_release_assets.py --tag v0.141.1 --version 0.141.1`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.141.1-seed-library.zip` | 672555 | `6c2c62f18f39582ef804321f4bf8ce9e37da9562c5e7616abb0b66159f3face4` |
| `MCP_CREO_MechDog-0.141.1-seed-library.zip.sha256` | 108 | `104804dd31f74660abb1f1d27b52c83fe402ff6ee88e8db3bd4b16f4c52adc17` |
| `MCP_CREO_MechDog-0.141.1-source.zip` | 7637039 | `c80edf4849fcc3b8bc85531d1a17525f9b56674efd9ea4b2483b6fdab0644459` |
| `MCP_CREO_MechDog-0.141.1-source.zip.sha256` | 102 | `e1c1e242b3e4b2e5f8af1f29d996cd43b21e97d6942660a8fd8d1585a2955c1e` |

官方全量单测：`version=0.141.1`，`run_id=6f59889e93a04bf8b146483a82444b04`，`source_fingerprint=0a350b157a4886dc197cec052920b68f685e530da51470391e8886cea51cb2e0`，共 6747 项，跳过 14 项，0 失败、0 错误，耗时 113.72 秒；测试在冻结提交 `5b9a5ac2b56f8005e65823a0e5814f518aafa0fa` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `6c2c62f18f39582ef804321f4bf8ce9e37da9562c5e7616abb0b66159f3face4`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.141.1.md)。

## v0.141.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.141.0

- `MCP_CREO_MechDog-0.141.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.141.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.141.0-seed-library.zip.sha256`。种子包 SHA256 为 `1da8f3ef76af5fbba940bba7efe2d93e59294f97e44142d7caced0c6d7480e27`。

### v0.141.0 发布后核对

Release 504889851 于 `2026-12-31T04:07:21Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.141.0` 指向冻结提交 `40c2158721f7c29f7af0772a191c13419d9779f8`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.141.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.141.0 --version 0.141.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.141.0-seed-library.zip` | 672555 | `1da8f3ef76af5fbba940bba7efe2d93e59294f97e44142d7caced0c6d7480e27` |
| `MCP_CREO_MechDog-0.141.0-seed-library.zip.sha256` | 108 | `4cfdcade57382ae7c3dbb71585ebb56c7487f37124a8ea675715afa98d4c85ad` |
| `MCP_CREO_MechDog-0.141.0-source.zip` | 7622523 | `edcf9ae3094bba6c2fab64ec9b5934630e56d62d05bced7e69e19c41bb57073d` |
| `MCP_CREO_MechDog-0.141.0-source.zip.sha256` | 102 | `facbb7bae57d6569fc33ae545a5654406c9a00f2bb7ec6118102019540e1eb09` |

官方全量单测：`version=0.141.0`，`run_id=c2af27f617ae4dbdbcd91217dfe660ac`，`source_fingerprint=e5fb3ad23cf676f11c9eeda09666035c716d676566a8bee6ebd0a85e8d51f76e`，共 6721 项，跳过 14 项，0 失败、0 错误，耗时 106.72 秒；测试在冻结提交 `40c2158721f7c29f7af0772a191c13419d9779f8` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `1da8f3ef76af5fbba940bba7efe2d93e59294f97e44142d7caced0c6d7480e27`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.141.0.md)。

## v0.140.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.140.0

- `MCP_CREO_MechDog-0.140.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.140.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.140.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.140.0-seed-library.zip.sha256`。种子包 SHA256 为 `bd75f13ae436bb077d35d9ae63b15529a50d6e69a11e6b2f6b2a2de6e323abb0`。

### v0.140.0 发布后核对

Release 504805804 于 `2026-12-31T02:21:26Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.140.0` 指向冻结提交 `f4832466d60829fc4e0fdb9e6ad11dd77485236d`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.140.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.140.0 --version 0.140.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.140.0-seed-library.zip` | 672554 | `bd75f13ae436bb077d35d9ae63b15529a50d6e69a11e6b2f6b2a2de6e323abb0` |
| `MCP_CREO_MechDog-0.140.0-seed-library.zip.sha256` | 108 | `165e37b7f927eb6f142c0da65e4bfd84e10125f9141c40019459ab2fd1979327` |
| `MCP_CREO_MechDog-0.140.0-source.zip` | 7609080 | `386013eb25a680ac863df748b2cb4c173d4a23f719e4bd237ede8fb7fa6804fc` |
| `MCP_CREO_MechDog-0.140.0-source.zip.sha256` | 102 | `51cf40d4e0f78dec95db96d07695991d78c39032185f268d1e0280086198a863` |

官方全量单测：`version=0.140.0`，`run_id=9ab029c2b4f34d0fba8960f852094aae`，`source_fingerprint=c976190d6008c3ab90086e0d6cdcddac9913c37bc1c7a20ad668d36a0d51b114`，共 6718 项，跳过 14 项，0 失败、0 错误，耗时 104.84 秒；测试在冻结提交 `f4832466d60829fc4e0fdb9e6ad11dd77485236d` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `bd75f13ae436bb077d35d9ae63b15529a50d6e69a11e6b2f6b2a2de6e323abb0`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.140.0.md)。
## v0.139.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.139.1

- `MCP_CREO_MechDog-0.139.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.139.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.1-seed-library.zip.sha256`。种子包 SHA256 为 `8e3321bd22de806b69af3dda9ec02a9ce8f555bfac20a25bc4d946423d40ef91`。

### v0.139.1 发布后核对

Release 504704840 于 `2026-12-31T00:26:41Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.139.1` 指向冻结提交 `13c289df30a03e9816ccc9ee594cb98f64512f5e`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.139.1`（exit 0）以及 `python tools/check_release_assets.py --tag v0.139.1 --version 0.139.1`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.139.1-seed-library.zip` | 672555 | `8e3321bd22de806b69af3dda9ec02a9ce8f555bfac20a25bc4d946423d40ef91` |
| `MCP_CREO_MechDog-0.139.1-seed-library.zip.sha256` | 108 | `747d7d3225e5d433cbc6f19bfafdcab5b5bda7a5ba6dfa2783d4ded330482e75` |
| `MCP_CREO_MechDog-0.139.1-source.zip` | 7577014 | `429dc7bd27ae04790b96343822492bb2564594d46a62f251e375c9f1df4350ba` |
| `MCP_CREO_MechDog-0.139.1-source.zip.sha256` | 102 | `a1e2f7288a9600496be8f6adeaa4592ce061674a676f2209cb08f40841f59ac8` |

官方全量单测：`version=0.139.1`，`run_id=1a5fb309b5d846239e4d9288da06a565`，`source_fingerprint=c244253c772a63c985d541accfadaa3da2dc34d73abc3b9415438be8525ac929`，共 6701 项，跳过 14 项，0 失败、0 错误，耗时 108.44 秒；测试在冻结提交 `13c289df30a03e9816ccc9ee594cb98f64512f5e` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `8e3321bd22de806b69af3dda9ec02a9ce8f555bfac20a25bc4d946423d40ef91`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.139.1.md)。

## v0.139.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.139.0

- `MCP_CREO_MechDog-0.139.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.139.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.139.0-seed-library.zip.sha256`。种子包 SHA256 为 `7b5f27e75e7b6af14ba080d23cab55143ea665b70869dd58e334b374b1c692a0`。

### v0.139.0 发布后核对

Release 504139400 于 `2026-12-30T15:37:35Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.139.0` 指向冻结提交 `af7bb0b3f7a8c1898f568bb651b9888f129645fb`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.139.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.139.0 --version 0.139.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.139.0-seed-library.zip` | 672555 | `7b5f27e75e7b6af14ba080d23cab55143ea665b70869dd58e334b374b1c692a0` |
| `MCP_CREO_MechDog-0.139.0-seed-library.zip.sha256` | 108 | `42e4679930a5529a8042c5bc5b7a8a76f50a997e7266ec71ca60ace3a53d9e08` |
| `MCP_CREO_MechDog-0.139.0-source.zip` | 7561963 | `22ca63c5f9353691448ef9abbcf0accfdf95796fdacca8c52b0f229d173a1221` |
| `MCP_CREO_MechDog-0.139.0-source.zip.sha256` | 102 | `e6e5d70f9c00f8217ea70ab2f861f55d6b9ac6b9c739dca926948d443c5862ce` |

官方全量单测：`version=0.139.0`，`run_id=127eacf79e6640b38803ed35ad7c658d`，`source_fingerprint=2ffb737709f790ba580932a42829382a938a51f97235d6f8088bb2b8ed0352d9`，共 6685 项，跳过 14 项，0 失败、0 错误，耗时 106.52 秒；测试在冻结提交 `af7bb0b3f7a8c1898f568bb651b9888f129645fb` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `7b5f27e75e7b6af14ba080d23cab55143ea665b70869dd58e334b374b1c692a0`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.139.0.md)。
## v0.138.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.138.0

- `MCP_CREO_MechDog-0.138.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.138.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.138.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.138.0-seed-library.zip.sha256`。种子包 SHA256 为 `2c91387976a004244f08f2cc689d28ecca4928ff5f4d046e8667b845b329cb6d`。

### v0.138.0 发布后核对

Release 503886209 于 `2026-12-30T12:18:40Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.138.0` 指向冻结提交 `e6275a4c869768ff2a18a02440fc212de3543dc6`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.138.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.138.0 --version 0.138.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.138.0-seed-library.zip` | 672555 | `2c91387976a004244f08f2cc689d28ecca4928ff5f4d046e8667b845b329cb6d` |
| `MCP_CREO_MechDog-0.138.0-seed-library.zip.sha256` | 108 | `9c7b0ed932d9ec9e1928eba8eaaa3fad0d4dc3af008fd927bb584ce3c8e0c676` |
| `MCP_CREO_MechDog-0.138.0-source.zip` | 7541314 | `6d0f65d647f600c8b1e25ebf68372ff4a0cfdc588a4bf870ff5121eb658a9604` |
| `MCP_CREO_MechDog-0.138.0-source.zip.sha256` | 102 | `f40b99cc78ac512eea0a6c293107e010b7c02850cae4e07ca07b5097cc7ef3ae` |

官方全量单测：`version=0.138.0`，`run_id=62022e7ee89f4ac6b36ffc4b87a7dff5`，`source_fingerprint=c366534f6bf0b0aedc851b847eeece739b63d5a847762b8cb9689f041fc3c3c8`，共 6679 项，跳过 14 项，0 失败、0 错误，耗时 103.97 秒；测试在冻结提交 `e6275a4c869768ff2a18a02440fc212de3543dc6` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `2c91387976a004244f08f2cc689d28ecca4928ff5f4d046e8667b845b329cb6d`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.138.0.md)。
## v0.137.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.137.0

- `MCP_CREO_MechDog-0.137.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.137.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.137.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.137.0-seed-library.zip.sha256`。种子包 SHA256 为 `5c8751c88d7024ce18ec2ca041f79ebe7da341eeabbb920d0027ebf4d9825516`。

### v0.137.0 发布后核对

Release 503661172 于 `2026-12-30T08:55:48Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.137.0` 指向冻结提交 `38fe8815ee223a3af83bf9be73a33911fa70e9a9`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.137.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.137.0 --version 0.137.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.137.0-seed-library.zip` | 672555 | `5c8751c88d7024ce18ec2ca041f79ebe7da341eeabbb920d0027ebf4d9825516` |
| `MCP_CREO_MechDog-0.137.0-seed-library.zip.sha256` | 108 | `ff4685a6c7cac58cd2bcf0b199137603caf9c52307ac51e4e3e4ef2cacafc2bf` |
| `MCP_CREO_MechDog-0.137.0-source.zip` | 7357348 | `155e4f4d276ac2bfc7864ec70cd757cf751fe7005645a0d62000d4c029d771d2` |
| `MCP_CREO_MechDog-0.137.0-source.zip.sha256` | 102 | `b595c52235b43996b581f73160099fd149e48db66775fd290a0fbef1925c08d6` |

官方全量单测：`version=0.137.0`，`run_id=6c9e870864394be1b27bc196f8b9b07f`，`source_fingerprint=a8ce8f8062eff52ff5218cb5018443659178e6867b60e9f33de842bc489c4b54`，共 6594 项，跳过 14 项，0 失败、0 错误，耗时 114.14 秒；测试在冻结提交 `38fe8815ee223a3af83bf9be73a33911fa70e9a9` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `5c8751c88d7024ce18ec2ca041f79ebe7da341eeabbb920d0027ebf4d9825516`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.137.0.md)。
## v0.136.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.136.0

- `MCP_CREO_MechDog-0.136.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.136.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.136.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.136.0-seed-library.zip.sha256`。种子包 SHA256 为 `8234b8d544aaa6a01e920408c27c15981afa4c3c4f9a02f5fe868cec60bc16bf`。

### v0.136.0 发布后核对

Release 503517322 于 `2026-12-30T06:26:25Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.136.0` 指向冻结提交 `2e58ca8ed2f77a3d3acd4952b195c87ff388ebea`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.136.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.136.0 --version 0.136.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.136.0-seed-library.zip` | 672555 | `8234b8d544aaa6a01e920408c27c15981afa4c3c4f9a02f5fe868cec60bc16bf` |
| `MCP_CREO_MechDog-0.136.0-seed-library.zip.sha256` | 108 | `e4bfbc4b09e09cd4efb5e4c78a4c5c6d7afd49baa6dc1c5810500506d6a2df9e` |
| `MCP_CREO_MechDog-0.136.0-source.zip` | 7251799 | `6ee485cbafcf6de6dee4ebe66a0c5b1d7098a54e23785df57583c7c97afd5923` |
| `MCP_CREO_MechDog-0.136.0-source.zip.sha256` | 102 | `99ecaf7edde4cb8d948bd9143b9e6e399a8cf28149b3ed857aea1fd0e600ad29` |

官方全量单测：`version=0.136.0`，`run_id=018c71225dd14ae8b2342d93f12546a8`，`source_fingerprint=71cc93f77d5c472f431371b2b8f608ff907902fe93947044b3b141eacc1a5df1`，共 6552 项，跳过 14 项，0 失败、0 错误，耗时 109.39 秒；测试在冻结提交 `2e58ca8ed2f77a3d3acd4952b195c87ff388ebea` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `8234b8d544aaa6a01e920408c27c15981afa4c3c4f9a02f5fe868cec60bc16bf`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.136.0.md)。

## v0.135.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.135.1

- `MCP_CREO_MechDog-0.135.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.135.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.1-seed-library.zip.sha256`。种子包 SHA256 为 `c84eceb6203ca81b563d51b96ae1999e242c23e7e805cfe5d7db72cda25bafb8`。

### v0.135.1 发布后核对

Release 503241365 于 `2026-12-30T00:49:58Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.135.1` 指向冻结提交 `16417c279ba58174c7e814ad894cf08b106f100f`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.135.1`（exit 0）以及 `python tools/check_release_assets.py --tag v0.135.1 --version 0.135.1`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.135.1-seed-library.zip` | 672555 | `c84eceb6203ca81b563d51b96ae1999e242c23e7e805cfe5d7db72cda25bafb8` |
| `MCP_CREO_MechDog-0.135.1-seed-library.zip.sha256` | 108 | `ec8a93a870bead25dad6005d78749652f8fb52ebeebf2c64618d903da1e24d0c` |
| `MCP_CREO_MechDog-0.135.1-source.zip` | 7192464 | `67a54f00c88471aeb305168cb076b6d60ae83ae1fcd2726add2382d02d5e9b58` |
| `MCP_CREO_MechDog-0.135.1-source.zip.sha256` | 102 | `cd88d87cc82853ccd9df38c0161cbd80f2688d154cd977d4be3f7119641cb1aa` |

官方全量单测：`version=0.135.1`，`run_id=3e65b8861e4b49a9855b99f912ed0bae`，`source_fingerprint=32d41f9a660d0d7549da02a3d45e93d81dab7160b2d4c92a9b99cc5befee01ef`，共 6531 项，跳过 14 项，0 失败、0 错误，耗时 108.30 秒；测试在冻结提交 `16417c279ba58174c7e814ad894cf08b106f100f` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `c84eceb6203ca81b563d51b96ae1999e242c23e7e805cfe5d7db72cda25bafb8`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.135.1.md)。

## v0.135.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.135.0

- `MCP_CREO_MechDog-0.135.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.135.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.135.0-seed-library.zip.sha256`。种子包 SHA256 为 `3dbcb5ece150eaca964d7d9860d1519a9e76d75f3534a8ffa1398842ea402d36`。

### v0.135.0 发布后核对

Release 502499674 于 `2026-12-29T14:20:28Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.135.0` 指向冻结提交 `9430e0ad0bae2504e95ef019437e8deb99041304`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.135.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.135.0 --version 0.135.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.135.0-seed-library.zip` | 672555 | `3dbcb5ece150eaca964d7d9860d1519a9e76d75f3534a8ffa1398842ea402d36` |
| `MCP_CREO_MechDog-0.135.0-seed-library.zip.sha256` | 108 | `b15ce1073418c1f339a03533b35600d23c61a73c26eb28b6d36310f6b7b370e0` |
| `MCP_CREO_MechDog-0.135.0-source.zip` | 7178861 | `ce51b7cd4c715069982fe3482d8cdb356b60f596249ab0aac9d9ef017f6946a0` |
| `MCP_CREO_MechDog-0.135.0-source.zip.sha256` | 102 | `c6958e23ffbb44f9f2a63b904b59d46fe6588e5288d6cdddc74a6d60d3e0960d` |

官方全量单测：`version=0.135.0`，`run_id=17dc36d31ea94435aa0db1afc8635ae0`，`source_fingerprint=1e7e0b017d2ed5c30e82e9d98e5cd7ef3215221bffb10290486c9b5e0e269c5a`，共 6506 项，跳过 31 项，0 失败、0 错误，耗时 239.81 秒；测试在冻结提交 `9430e0ad0bae2504e95ef019437e8deb99041304` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `3dbcb5ece150eaca964d7d9860d1519a9e76d75f3534a8ffa1398842ea402d36`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.135.0.md)。

## v0.134.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.134.0

- `MCP_CREO_MechDog-0.134.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.134.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.134.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.134.0-seed-library.zip.sha256`。种子包 SHA256 为 `fdbced89b9b9bff07354b31f333a83ab2828f4514a26e609711ab48e5b78c1a4`。

### v0.134.0 发布后核对

Release 502334583 于 `2026-12-29T12:09:57Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.134.0` 指向冻结提交 `da1c5ff9198ad5a437d57cfaf151761ec63048ec`（`git ls-remote` exit 0）。

`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.134.0`（exit 0）以及 `python tools/check_release_assets.py --tag v0.134.0 --version 0.134.0`（exit 0）核对通过：远端恰有四个附件，两份 sidecar 与本地实算一致，API digest 与本地 SHA256 一致。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.134.0-seed-library.zip` | 672555 | `fdbced89b9b9bff07354b31f333a83ab2828f4514a26e609711ab48e5b78c1a4` |
| `MCP_CREO_MechDog-0.134.0-seed-library.zip.sha256` | 108 | `5d77997e331feaa004ba3320846c4f7c53bef16561d2f767916ba9699a022a1a` |
| `MCP_CREO_MechDog-0.134.0-source.zip` | 7138580 | `f2255c9389e895eedb4fff899074ac87be1313a541a6e4cdce2f50380d527e6b` |
| `MCP_CREO_MechDog-0.134.0-source.zip.sha256` | 102 | `d961afed84fc5ce3b40e4e0251cd2ec846431ce5929918a8e848cb1a3d7cb2fa` |

官方全量单测：`version=0.134.0`，`run_id=9bb2638406eb4cf9b98a34d2b36bfd6a`，`source_fingerprint=e8d42c24cad140d2e94573c56a7934f491e1758354b5384cd95147edf9f068d2`，共 6498 项，跳过 14 项，0 失败、0 错误，耗时 105.38 秒；测试在冻结提交 `da1c5ff9198ad5a437d57cfaf151761ec63048ec` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `fdbced89b9b9bff07354b31f333a83ab2828f4514a26e609711ab48e5b78c1a4`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.134.0.md)。

## v0.133.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.133.0

- `MCP_CREO_MechDog-0.133.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.133.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.133.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.133.0-seed-library.zip.sha256`。种子包 SHA256 为 `49a6e1d6f26085c54ec98b6e6fe8e23358f7c43931fd04f8bd98a7b9f497ef3e`。

### v0.133.0 发布后核对

Release 502259089 于 `2026-12-29T11:03:58Z` 发布（wudahua/MCP_CREO_MechDog）。远端标签 `v0.133.0` 指向冻结提交 `64c9de594a7e7796d49c02721fd47d7728b52c41`（`git ls-remote` exit 0）。

流水线 Stage 9 已于 `2026-12-29T11:04:13Z`（北京时间 `2026-12-29T19:04:13`）执行 `python tools/check_release_assets.py --tag v0.133.0 --version 0.133.0`，重新下载四个附件并核对摘要与正文自证通过（exit 0，耗时 13.91 秒）。本次回填独立执行 `git ls-remote`（exit 0）与 `gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.133.0`（exit 0）核对远端标签提交、附件数量及 API size/digest，确认四个远端附件 API digest 与本地实算 SHA256 逐一一致；因回填时 GitHub 下载端两次出现 30 秒超时，回填未重复下载远端 ZIP（Stage 9 下载核验结果已确认有效，未据此覆盖任何附件）。

| 附件 | 字节 | 实算 SHA256（与远端一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.133.0-seed-library.zip` | 672555 | `49a6e1d6f26085c54ec98b6e6fe8e23358f7c43931fd04f8bd98a7b9f497ef3e` |
| `MCP_CREO_MechDog-0.133.0-seed-library.zip.sha256` | 108 | `4e1bcfaf55333fab97fc2ee28e6727f77489ff1617d18597c7b7875ceee549f4` |
| `MCP_CREO_MechDog-0.133.0-source.zip` | 7129145 | `2cb884065a49c32e388171d2378cb8ddd4e2f2843e99d9f00f1dd29bcafe7158` |
| `MCP_CREO_MechDog-0.133.0-source.zip.sha256` | 102 | `6c6038f79bacc63aa085dad6dcd76f2205d6c0d845036b21a6bae0c226a78940` |

官方全量单测：`version=0.133.0`，`run_id=e639342018a84cac8948ad2dd7c27e58`，`source_fingerprint=28ad913715ab7786aad4254910575bd788ab4b81a333cc8b9d55b310b0062938`，共 6494 项，跳过 14 项，0 失败、0 错误，耗时 126.77 秒；测试在冻结提交 `64c9de594a7e7796d49c02721fd47d7728b52c41` 上执行，报告与源码指纹绑定一致。

种子包双构建一致（SHA256 `49a6e1d6f26085c54ec98b6e6fe8e23358f7c43931fd04f8bd98a7b9f497ef3e`）；源码包解压冒烟在 `tools/package.py` 打包门禁内完成；未在解压独立虚拟环境重跑全量单测。本轮交付摘要与未测边界见[发布记录](../validation/RELEASE-0.133.0.md)。

## v0.132.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.132.0

- `MCP_CREO_MechDog-0.132.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.132.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.132.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.132.0-seed-library.zip.sha256`。种子包 SHA256 为 `c5118dc40499541e1997ed465afee4b54833a42023826c10372fccc7e5b7620e`。

### v0.132.0 发布后核对

Release `502174853` 于 `2026-12-29T09:51:54Z` 正式发布。发布时远端 main 及本地、远端标签 `v0.132.0`（轻量标签，直接指向冻结提交）均指向 `616f1de0cc7df4c615d69faabaf67e1ef528dc7f`。

流水线远端核对完成时间 `2026-12-29T09:52:07+00:00`（北京时间 `2026-12-29T17:52:07+08:00`），随后在主检出独立复跑。`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.132.0` 与 `python tools/check_release_assets.py --tag v0.132.0 --version 0.132.0` 均为 exit 0。四个附件远端 API digest 与本地构建实算 SHA256 完全一致。两份 sidecar、发布正文自证及 API digest 核对通过。

| 附件 | 字节 | API digest 与实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.132.0-seed-library.zip` | 672554 | `c5118dc40499541e1997ed465afee4b54833a42023826c10372fccc7e5b7620e` |
| `MCP_CREO_MechDog-0.132.0-seed-library.zip.sha256` | 108 | `acbea7ab1df6a68799f1738bb9160f97a19458a52c1e3f16bb3f1fa06e0d021d` |
| `MCP_CREO_MechDog-0.132.0-source.zip` | 7098311 | `c7f5f3407ab5755d8be3f8dd430c9e587cb46f2956aa1f5f897c7f45788e27b1` |
| `MCP_CREO_MechDog-0.132.0-source.zip.sha256` | 102 | `75ea74b945c9c4b11ae266b58c6330191621fd0687f9c8bc7b2a26dc7d7e4b50` |

`FEAT-269` 已归档至 `docs/BACKLOG_COMPLETED.md`（状态「已完成（0.132.0 交付）」），`docs/BACKLOG.md` 开放项仍为 3 项。Windows x64 / Python 3.12.10，在干净临时 worktree（detached HEAD `616f1de0cc7df4c615d69faabaf67e1ef528dc7f`，`dirty=False`）中通过 `tools/release_pipeline.py --version 0.132.0` 走完 9 个阶段，全部 `completed`。`full_validation` 完整执行 `tools/dev_check.py`（Ruff/clang-format 风格检查与 `test_update_check`、`test_model_reconciliation`、`test_mcp` 离线验收全部通过）；官方全量单测在普通 PowerShell 环境执行 `tools/test_unit.py`：version `0.132.0`，`run_id=f049bbe2cd3b4921b1e09f6c1d8c32c4`，`source_fingerprint=1a577b144b2f3a9fbf73d363a6061f93a87aad031e10d813853183fabf75fcfe`，共 6478 项，跳过 22 项，0 失败、0 错误，耗时 119.78 秒；测试提交即冻结提交 `616f1de0cc7df4c615d69faabaf67e1ef528dc7f`。种子包双构建一致（SHA256 `c5118dc40499541e1997ed465afee4b54833a42023826c10372fccc7e5b7620e`），源码包解压冒烟与记录自证门禁通过；未在解压独立虚拟环境重跑全量单测。本轮 `FEAT-269` 的 Creo 10.0.0.0 实机证据（MVP-10 8/8 任务 16/16 回执，6/8 两步 `task_satisfied`）与未闭合边界见[发布记录](../validation/RELEASE-0.132.0.md)。

## v0.131.2

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.131.2

- `MCP_CREO_MechDog-0.131.2-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.2-source.zip.sha256`。
- `MCP_CREO_MechDog-0.131.2-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.2-seed-library.zip.sha256`。种子包 SHA256 为 `0e96d9574b8aa8cb3ce6ddd665b1dd2560166b665400824fc6bd6307b148a508`。

### v0.131.2 发布后核对

Release `502154427` 于 `2026-12-29T09:33:48Z` 正式发布。发布时远端 main 及本地、远端附注标签 `v0.131.2`（对象 `924d672a11809e667606c8fcc22e2213da7ab582`）均指向 `d6d56fcf4dcbdeb0d9c5b84e7c38b10a381df899`。

核对时间 `2026-12-29T09:34:20+00:00`（北京时间 `2026-12-29T17:34:20+08:00`）。`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.131.2` 与 `python tools/check_release_assets.py --tag v0.131.2 --version 0.131.2` 均为 exit 0。四个附件下载后与本地构建逐字节相同。两份 sidecar、发布正文及 API digest 核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.131.2-seed-library.zip` | 672554 | `0e96d9574b8aa8cb3ce6ddd665b1dd2560166b665400824fc6bd6307b148a508` |
| `MCP_CREO_MechDog-0.131.2-seed-library.zip.sha256` | 108 | `16b5988de3ed44426d9e417517050214a7b7defa5d25d716bc0a4ded4c8490ea` |
| `MCP_CREO_MechDog-0.131.2-source.zip` | 7120564 | `fb162cbc4592861587e71d61cb4d51b0a74d2a6c2edbc4bc0c4f13e5b46846ea` |
| `MCP_CREO_MechDog-0.131.2-source.zip.sha256` | 102 | `80fbf836065e4ec26bb9abe1556c0e5da31ac22d7567e4167e8acad94312928f` |

`BUG-410`、`BUG-411`、`BUG-412`、`BUG-413`、`DEV-153` 已归档，开放项仍为 3 项。Windows x64 / Python 3.12.10，`tools/dev_check.py --skip-unit` 通过，风格诊断和未格式化文件均为 0。官方全量单测在普通 PowerShell 执行 `tools/test_unit.py`：version `0.131.2`，`run_id=46255144354e47a9a0fb21efa8e15fa8`，`source_fingerprint=4975237210442815c16efbd7b8c835e4393e6158b0b571a8a432101611f6c815`，共 6485 项，跳过 29 项，0 失败、0 错误，耗时 180.08 秒（6 进程）；测试提交 `34410793cbf414be283e6cc3ba524882c6cc74f4`，随后合入远端 v0.131.1 回填文档 `c9fe8245`（仅 3 个文档/JSON 文件，源码指纹不变）。种子包双构建一致，源码包解压冒烟 5 套通过；未在解压独立虚拟环境重跑全量单测。Creo 12.4.0.0 实机复验通过：两套装配 `tight` 包围盒 `[25.0, 25.0, 25.1492]`/`[15.6, 15.6, 18.6]` mm、宽像素占比 `0.341`/`0.342`，8 个组件 `source_model_name` 全部返回，`summary`/`compact` `preview` 一致且无重复。本轮 `DEV-153` 交付手册与实机证据见[发布记录](../validation/RELEASE-0.131.2.md)。

## v0.131.1

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.131.1

- `MCP_CREO_MechDog-0.131.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.131.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.1-seed-library.zip.sha256`。种子包 SHA256 为 `2fdda736111bb93cb7e05e1ef6de38fa42d0c5db60af1d8ca3ea6c33885a9377`。

### v0.131.1 发布后核对

2026-12-29 发布 [Release 502106258](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.131.1)。发布时 origin/main 和标签 v0.131.1 均指向 `24cc036c21c5aa95aa3420a8ef497773ac2fce74`。Windows AMD64，Python 3.12.10，dirty=false，源码指纹 `789349c99ddc36cdeeb254c0cb90358c4c366f9b3b023250ad66f30292d702cd`。

`tools/release_pipeline.py --version 0.131.1` 九阶段首次运行累计 170.45 秒。种子双构建一致，全量开发检查 125.53 秒，单机报告 6466 项，跳过 23 项，失败和错误均为 0。源码包解压冒烟通过。完成后执行 `--resume` 复用九阶段，未重复发布。本轮未模拟上传中断。

另将源码 ZIP 解压后在独立虚拟环境安装开发依赖，确认导入路径位于解压目录。全量测试 6466 项，跳过 28 项，失败和错误均为 0。解压环境缺少 Git 元数据及部分仓库专用测试素材。

`tools/check_release_assets.py --tag v0.131.1 --version 0.131.1` 退出码 0。远端恰有四个附件，重新下载校验和 Release 正文校验通过。以下 SHA256 与 GitHub 记录逐项相符。

| 附件 | SHA256 |
| --- | --- |
| `MCP_CREO_MechDog-0.131.1-seed-library.zip` | `2fdda736111bb93cb7e05e1ef6de38fa42d0c5db60af1d8ca3ea6c33885a9377` |
| `MCP_CREO_MechDog-0.131.1-seed-library.zip.sha256` | `eb6e908d67176546d1151989465cb35826f0818b00ca0631292bc4d22c770310` |
| `MCP_CREO_MechDog-0.131.1-source.zip` | `f34fd22cb252d9740dcdb7cdf3a873ca85dc070b51f073649c20abfda5a0803d` |
| `MCP_CREO_MechDog-0.131.1-source.zip.sha256` | `2efa42ffcfdd592ac56a7815ee12aa26a3e2b4be4c456024dccea6c7cff87c7f` |

## v0.131.0

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.131.0

- `MCP_CREO_MechDog-0.131.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.131.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.131.0-seed-library.zip.sha256`。种子包 SHA256 为 `6a5fc3ecfdbb3a9e8b6941a732d38e15099c2ff69065ec1832af9a4655100c35`。

远端核对将在发布后执行，当前未验证。

## v0.130.3

### v0.130.3 发布后核对

Release `502055269` 于 `2026-12-29T08:03:32Z` 正式发布。发布时远端 main 及本地、远端附注标签 `v0.130.3`（对象 `b2cfe99a49360db0b7114cd4ef11f0abcdfbfce0`）均指向 `033855b937572a538b623634fb1e055ea97293fe`。

核对时间 `2026-12-29T08:03:56+00:00`（北京时间 `2026-12-29T16:03:56+08:00`）。`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.130.3` 与 `python tools/check_release_assets.py --tag v0.130.3` 均为 exit 0。四个附件下载后与本地构建逐字节相同。两份 sidecar、发布正文及 API digest 核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.130.3-seed-library.zip` | 672555 | `f0d7f7a19f598b6c24103251063b41f765dfd805ad6209c07e6efab4d1e9944f` |
| `MCP_CREO_MechDog-0.130.3-seed-library.zip.sha256` | 108 | `31add0b1407c9c10228cf726ca970fbd358a3b6898fa75a64682833c6d27b5ea` |
| `MCP_CREO_MechDog-0.130.3-source.zip` | 6942630 | `78917cbbab6452a7303b9da2faf0c8ef75e039212e19aea3e7f1dedb7ca7d66f` |
| `MCP_CREO_MechDog-0.130.3-source.zip.sha256` | 102 | `725f848512fbf8a7b33fff2569aa44f1939d2298f52212813213bc38d66707ad` |

`DEV-151` 已归档，开放项仍为 3 项。Windows x64 / Python 3.12.10，`tools/dev_check.py` 通过，风格诊断和未格式化文件均为 0。发布提交 `dirty=false`，`run_id=ed7bddbbcba14a93b559fcf1bab66008`，`source_fingerprint=d7d4cf89cc8992bc77c6fa23c3ff55438b7a591e395f80e198f099b3e7269111`，共 6418 项，跳过 22 项，0 失败、0 错误，耗时 166.20 秒。R9 洁净，源码包解压冒烟通过，解压目录中的 5 组通知测试通过。PR #30 合入后因公共仓库触发策略及 PR 评论写权限问题修正工作流，已通过 [手动调度](https://github.com/wudahua/MCP_CREO_MechDog/actions/runs/52477462018) 验证[机器人回执](https://github.com/wudahua/MCP_CREO_MechDog/pull/30#issuecomment-8178787846)，真实 Fork、自动关闭事件及红绿切换仍待验证。未运行 Creo 实机。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.3

- `MCP_CREO_MechDog-0.130.3-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.3-source.zip.sha256`。
- `MCP_CREO_MechDog-0.130.3-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.3-seed-library.zip.sha256`。种子包 SHA256 为 `f0d7f7a19f598b6c24103251063b41f765dfd805ad6209c07e6efab4d1e9944f`。

## v0.130.2

### v0.130.2 发布后核对

Release `501993062` 于 `2026-12-29T07:02:41Z` 正式发布。发布时远端 main 及本地、远端附注标签 `v0.130.2`（对象 `53707290e248fca542ecbdc213cf1ca77b2c4249`）均指向 `01f3330601a0aa834eb74d25af88fbf870d8e345`。

核对时间 `2026-12-29T07:03:46+00:00`（北京时间 `2026-12-29T15:03:46+08:00`）。`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.130.2` 与 `python tools/check_release_assets.py --tag v0.130.2` 均为 exit 0。四个附件下载后与本地构建逐字节相同。两份 sidecar、发布正文及 API digest 核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.130.2-seed-library.zip` | 672554 | `33bde46da5aeaa2d0a85dacae003aa3df4e0a1d631854bc8ffdeb1a3cb858777` |
| `MCP_CREO_MechDog-0.130.2-seed-library.zip.sha256` | 108 | `413a25b13821f6caecf890c365871b8037c0127d50379fa937a6745410e66c11` |
| `MCP_CREO_MechDog-0.130.2-source.zip` | 6932184 | `b98e76e796130cf6f81101e2c9e4c69c50dd2ab84c6ca1db49ba3ad0f5b8e0a6` |
| `MCP_CREO_MechDog-0.130.2-source.zip.sha256` | 102 | `508462d3a2e7a43c96d0fcfc42e859f267da28f462664cd15fb93cfee4c1f340` |

`DEV-150` 已归档，开放项仍为 3 项。Windows x64 / Python 3.12.10，`tools/dev_check.py` 通过，风格诊断和未格式化文件均为 0。发布提交 `dirty=false`，`run_id=b70f496e1a524101b8abb051feb3412f`，`source_fingerprint=36dac926b1d378696946db7c15596e63e6142ab3e0d13c4a7c16c20e213a4742`，6,418 项，跳过 23 项，0 失败、0 错误，默认 8 进程耗时 99.02 秒。R9 洁净，源码包 1,529 个文件通过五套解压冒烟。未运行 Creo 实机。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.2

- `MCP_CREO_MechDog-0.130.2-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.2-source.zip.sha256`。
- `MCP_CREO_MechDog-0.130.2-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.2-seed-library.zip.sha256`。种子包 SHA256 为 `33bde46da5aeaa2d0a85dacae003aa3df4e0a1d631854bc8ffdeb1a3cb858777`。

## v0.130.1

### v0.130.1 发布后核对

Release `501950245` 于 `2026-12-29T06:13:42Z` 正式发布。发布时远端 main、本地及远端附注标签 `v0.130.1`（对象 `54d7d9f2b69adc7dd1f7172c96eb8008a6888655`）均指向 `e603a15deefdab6a5f6b3cf56c074c59cfa43891`。

核对时间 `2026-12-29T06:13:51Z`（北京时间 `2026-12-29T14:13:51+08:00`）。`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.130.1` 与 `python tools/check_release_assets.py --tag v0.130.1` 均为 exit 0。四件下载内容与本地构建逐字节相同，两份 sidecar 及正文中的 ZIP 摘要核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.130.1-seed-library.zip` | 672554 | `f75670378473c2bceb8e8e5d8b63faf3dc725e29a47c55d2f0696448177fad47` |
| `MCP_CREO_MechDog-0.130.1-seed-library.zip.sha256` | 108 | `ba0122a32b8bc396ec2dfd896ccb7aa33324c5fd365652dfc58966eff50001be` |
| `MCP_CREO_MechDog-0.130.1-source.zip` | 6921364 | `f7a175a48e55801dc905c1d42732bbe3481ed8ba24928f01f3740f7477faafa5` |
| `MCP_CREO_MechDog-0.130.1-source.zip.sha256` | 102 | `1cc474257ccf452d36f9dcca76fbecce8bffe83cf8ee67e98605834bc6f68c99` |

`FEAT-264`、`BUG-409` 已在完成档案核对，交付版本 0.130.1，开放台账维持 3 项。主工作区 full 工具集 `dev_check.py` 通过（6,423 项、跳过 14 项、0 失败 / 0 错误 / 0 风格回归，`checked_source_sha256='3369b71c6f210e0467cda2e2e4016a43081fd211fc641bb173586c2ab7e39033'`，`toolkit-channel.json` 无残留）。洁净检出（`dirty=false`）运行 `run_id='09714b699b96451fabf2ede1b9ca382d'` 共 6,415 项、跳过 26 项、0 失败 / 0 错误（`source_fingerprint='1c307431f2694fb647da38a03091716b7ffb8f74525956fbac8e5ba8617a26aa'`），`check_worktree_clean.py --include-untracked` 为 clean。`tools/package.py` 打包 1,522 个文件并通过五套解压冒烟；独立解压目录 venv 全量单测 `13cba7fe61a44c7480d90a7e0f21accb` 共 6,415 项、跳过 28 项（1 项 `test_startup_reboot.test_previous_boot_archive_is_durable_before_one_launch` 线程竞态抖动，同环境单独重跑 `test_startup_reboot` 16/16 全部通过）。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.1

## v0.130.0

### v0.130.0 发布后核对

Release `501913923` 于 `2026-12-29T05:29:57Z` 正式发布。发布时远端 main、本地及远端附注标签 `v0.130.0`（对象 `3219c024a064a1b2b0c7fcb2a9d2f2229342ef21`）均指向 `dac8ce5a5269b041b485b972123c2512ee30917b`。

核对时间 `2026-12-29T05:30:29Z`（北京时间 `2026-12-29T13:30:29+08:00`）。`git ls-remote`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.130.0` 与 `python tools/check_release_assets.py --tag v0.130.0` 均为 exit 0。四件下载内容与本地构建逐字节相同，两份 sidecar 及正文中的 ZIP 摘要核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.130.0-seed-library.zip` | 672554 | `bcf7b427a04df9ecdc1ff4d7fbab6c7d54fc5c9f34eebf86dbede3e886e7b7dc` |
| `MCP_CREO_MechDog-0.130.0-seed-library.zip.sha256` | 108 | `aa5f609153918bdaf1da8ed387be9064429d27d8b244ed3c7867fe62e823d367` |
| `MCP_CREO_MechDog-0.130.0-source.zip` | 6923532 | `2e29a186d1d0c768afc854ab7c26b6ad31e225af39fd84d39711162a3ff0e630` |
| `MCP_CREO_MechDog-0.130.0-source.zip.sha256` | 102 | `070e62f7bf1e8f7e4e2a1cc0f063c2bfd0f8e9f03c094df053d000beed9dab09` |

`BUG-404`–`BUG-408`、`DEV-148`、`DEV-149` 已在完成档案核对，交付版本 0.130.0，开放台账维持 3 项。Windows x64、Python 3.12.10、full 工具集的 `dev_check.py` 通过（`run_id='f640289cb32543b98683c80edb1ae803'`，6415 项，跳过 14 项，0 失败 / 0 错误 / 0 风格回归，受测源码指纹 `c7bbcd1e9c7e90238500eaefebd01c5673a37470ee8035092591807a47fc1d15`）。`tools/package.py` 打包 1519 个文件并通过五套解压冒烟；独立虚拟环境从解压目录运行 `e7523cc1b20044399e87e7417bf55abf` 共 6407 项，跳过 28 项，无失败或错误。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.0

## v0.129.0

### v0.129.0 发布后核对

Release `501816819` 于 `2026-12-29T03:31:09Z` 正式发布。发布时远端 main、本地及远端附注标签 `v0.129.0`（对象 `ad380b7aaeea89d9821bd1ec3b442af4b822810f`）均指向 `1ba7168988946fd7efbf59f5de103d7a35f0cc2e`。

核对时间 `2026-12-29T03:31:56+00:00`（北京时间 `2026-12-29T11:31:56+08:00`）。`git ls-remote`、`gh release view`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.129.0`、`gh release download` 与 `python tools/check_release_assets.py --tag v0.129.0` 均为 exit 0。四件下载内容与本地构建逐字节相同，两份 sidecar 及正文中的 ZIP 摘要核对通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.129.0-seed-library.zip` | 672555 | `1f57164aeebbd251b8b5f08c930fb7b93cf6410c15d6603472e3705a6723d89f` |
| `MCP_CREO_MechDog-0.129.0-seed-library.zip.sha256` | 108 | `bbd7becf93c157266cc9a7e2e5492d4a7d39356b823b3c97d656537e99586b19` |
| `MCP_CREO_MechDog-0.129.0-source.zip` | 6876039 | `567ac057ac2c844a0a09d8bd6693c3590019ae86e316b19875b70625e9d9d07f` |
| `MCP_CREO_MechDog-0.129.0-source.zip.sha256` | 102 | `de4d007bec13fc62e840b14f875b569adbd160c0a400411c747b95dea10675ba` |

FEAT-263 已在完成档案核对，交付版本 0.129.0，开放台账剩 3 项。上游 v1.3.0 对拍 48/48，内置 9/9，L1、L2 各 48/48，native_called=false。Windows x64、Python 3.12.10、full 工具集的 dev_check.py 通过。工作区含未跟踪文件（dirty=true），受测源码指纹 `2dd18dc7334c595d5bd654287442204d688584cb65bda005c7e147a1dd428f60`。运行 `3d6e1163a81a48aa83456dc7755c4ffa` 共 6382 项，跳过 15 项。独立检出同一提交打包，1505 个文件均已跟踪，五套解压冒烟通过。独立虚拟环境从解压目录运行 `2faeaddfab434e1ab8a84de883cfe5bb` 共 6374 项，跳过 24 项。两轮均无失败或错误。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.129.0

## v0.128.10

### v0.128.10 发布后核对

Release `501696922` 已于 `2026-12-29T01:07:47Z` 发布。本地与远端附注标签 `v0.128.10` 对象 `004e8914f4631f91d4be92d24dd2116c86fca2ba` 均指向 `5b1279f562c953264324dfb28b76f531c883ff39`。

核对时间为 `2026-12-29T01:08:16+00:00`（北京时间 `2026-12-29T09:08:16+08:00`）。`git ls-remote`、`gh release view`、`gh api repos/wudahua/MCP_CREO_MechDog/releases/tags/v0.128.10` 和 `tools/check_release_assets.py --tag v0.128.10` 均返回 `exit 0`。正式版公开可见，远端四件下载与两轮本地构建一致，两份 sidecar 和 Release 正文自证通过。

| 附件 | 字节 | API digest 与远端下载实算 SHA256（一致） | 正文及校验 |
| --- | ---: | --- | --- |
| `MCP_CREO_MechDog-0.128.10-seed-library.zip` | 672615 | `ea7a1397ff127760c64e628dd375eea929113f1518e810cc1e8f6aa070f7812c` | 正文、sidecar 均匹配 |
| `MCP_CREO_MechDog-0.128.10-seed-library.zip.sha256` | 109 | `adb50a6b805a8bb48d3f5397251abcd3bd3a4dc3ec8d4e573bfec419b59c7d44` | 正文列名，内容与 ZIP 匹配 |
| `MCP_CREO_MechDog-0.128.10-source.zip` | 6872051 | `e70b07aa9ad2ec5e78b2d4c0afda0c77d9fe94d8b851316a3dd52c12223a441b` | 正文、sidecar 均匹配 |
| `MCP_CREO_MechDog-0.128.10-source.zip.sha256` | 103 | `1ec376dc0ade184c2d06ad910acca86e7d29ad5491ba9dea8d625b5c245c3cf7` | 正文列名，内容与 ZIP 匹配 |

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.10

## v0.128.9

### v0.128.9 发布后核对

Release `500902248` 已于 `2026-12-28T13:17:21Z` 发布，Tag `v0.128.9`（附注标签对象 `ab8b260be3e183b9f24b2ab05885253a06c69b5b`）指向 `09c48f97773c22a836a51c7aaeb9fcfea5bde8c7`。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.9

`tools/check_release_assets.py --tag v0.128.9` 返回 `exit 0`（四附件下载校验一致、两个 sidecar 匹配、Release body 自证通过）。

- `MCP_CREO_MechDog-0.128.9-seed-library.zip`：`68162f2f79ec61bb9437df4234dbad4d7e16b53d758c084528ef872bcffd147b`
- `MCP_CREO_MechDog-0.128.9-seed-library.zip.sha256`
- `MCP_CREO_MechDog-0.128.9-source.zip`：`37bed8d0fe3feb46612ef15c21e1fe3466e1b797e02b3de26d3bdb7b7bb58dff`
- `MCP_CREO_MechDog-0.128.9-source.zip.sha256`

## v0.128.8

### v0.128.8 发布后核对

Release `500825882` 已于 `2026-12-28T12:13:13Z` 发布，Tag `v0.128.8`（附注标签对象 `a064de9dceedd1a7c319aa6b575ba621128a5534`）指向 `10c0ef7b42fa190ac76ea47f71dded8bb9588db3`。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.8

`tools/check_release_assets.py --tag v0.128.8` 返回 `exit 0`（四附件下载校验一致、两个 sidecar 匹配、Release body 自证通过）。

- `MCP_CREO_MechDog-0.128.8-seed-library.zip`：`a8298b65b1051a0aba304333269454bc134356b86033dfb419320691ec20c02e`
- `MCP_CREO_MechDog-0.128.8-seed-library.zip.sha256`
- `MCP_CREO_MechDog-0.128.8-source.zip`：`7353430da07026a31643ba8f237933873f5463f4238af4e88760587ca520cab1`
- `MCP_CREO_MechDog-0.128.8-source.zip.sha256`

## v0.128.7

### v0.128.7 发布后核对

Release `500703665` 已于 `2026-12-28T10:39:21Z` 发布，Tag `v0.128.7`（附注标签对象 `c6c5ab18795e6865bb5026be3eae40c0cbe313a9`）指向 `7df6f045c755f82671c8b878aef6e32dc6407185`。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.7

`tools/check_release_assets.py --tag v0.128.7` 返回 `exit 0`（四附件下载校验一致、两个 sidecar 匹配、Release body 自证通过）。

- `MCP_CREO_MechDog-0.128.7-seed-library.zip`：`175c5581f62a7becb15ee64aecab423fa6b4fd18e484bcdc169c8b52a07aacb3`
- `MCP_CREO_MechDog-0.128.7-seed-library.zip.sha256`
- `MCP_CREO_MechDog-0.128.7-source.zip`：`f927208a5df4b2bcd9502830362ef98e28fbdfdf32b63b1897c8631efc5356f3`
- `MCP_CREO_MechDog-0.128.7-source.zip.sha256`

## v0.128.6

### v0.128.6 发布后核对

Release `500563906`，Tag `v0.128.6`（附注标签对象 `681bd49fd43e540d1d83e1936c8561920529014c`）指向 `ea28c483c66786d8075d969ea233df49489d6347`，发布时间 `2026-12-28T08:32:40Z`。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.6

- `MCP_CREO_MechDog-0.128.6-seed-library.zip`（资产 ID `957212310`，大小 672554 字节）
- `MCP_CREO_MechDog-0.128.6-seed-library.zip.sha256`（资产 ID `957212307`，大小 108 字节）
- `MCP_CREO_MechDog-0.128.6-source.zip`（资产 ID `957212320`，大小 6809594 字节）
- `MCP_CREO_MechDog-0.128.6-source.zip.sha256`（资产 ID `957212327`，大小 102 字节）

- `MCP_CREO_MechDog-0.128.6-seed-library.zip` SHA256 `0b09c32cc91e41edecfd972a312b43bd8a56f5666d5195b81e90a614b6c64529`（附 `MCP_CREO_MechDog-0.128.6-seed-library.zip.sha256`）
- `MCP_CREO_MechDog-0.128.6-source.zip` SHA256 `e386e90e652ae8cfbefc24f50a0afe23d615c05f8831b73c93fa5c20f9c58c27`（附 `MCP_CREO_MechDog-0.128.6-source.zip.sha256`）

`python tools/check_release_assets.py --tag v0.128.6` 退出码 0（四附件下载核验通过，两个 ZIP 的 SHA256 与各自的 sidecar 和发布正文一致）。

全量单测通过，6347 项，失败 0，错误 0，跳过 22。源码包解压后通过 5 组冒烟测试（1480 文件）。报告 `run_id=6661af10d56a45ada1118cd877ac49c3`，`source_fingerprint=fe91218e8c5072a7173cd58abbc80ab46899cf41bf1cae5f940fd18fea4923f9`。

## v0.128.5

### v0.128.5 发布后核对

Release `500457795`，Tag `v0.128.5` 指向 `84f21174d943c5915d39e959ca9f64c761f7d109`，发布时间 2026-12-28T06:41:42Z。

https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.5

- `MCP_CREO_MechDog-0.128.5-seed-library.zip`（资产 ID `956726922`，大小 672555 字节）
- `MCP_CREO_MechDog-0.128.5-seed-library.zip.sha256`（资产 ID `956726933`，大小 108 字节）
- `MCP_CREO_MechDog-0.128.5-source.zip`（资产 ID `956726926`，大小 6803915 字节）
- `MCP_CREO_MechDog-0.128.5-source.zip.sha256`（资产 ID `956726919`，大小 102 字节）

- `MCP_CREO_MechDog-0.128.5-seed-library.zip` SHA256 `7104d2cbc057aa85a1a3e9976b95e4441386d44b6890c85b191f5dd085c0fd9d`（附 `MCP_CREO_MechDog-0.128.5-seed-library.zip.sha256`）
- `MCP_CREO_MechDog-0.128.5-source.zip` SHA256 `90182d0043c521df8d525c18c3046cded81e56633c96f8b66ae3e219174a9fc3`（附 `MCP_CREO_MechDog-0.128.5-source.zip.sha256`）

`python tools/check_release_assets.py --tag v0.128.5` 退出码 0。远端正文仅在末尾追加源码摘要的 sidecar 说明。四附件下载核验通过，两个 ZIP 的 SHA256 与各自的 sidecar 和发布正文一致。附注标签对象 `9f106e219a5b6097d367abe9fd47e9d38ebf87f5` 及四个附件保持不变。

全量单测通过，6347 项，失败 0，错误 0，跳过 23。源码包解压后通过 5 组冒烟测试。报告 `c07df23cf60343a9b6f3e62e92d4a5d5`。

## v0.128.4

### v0.128.4 发布后核对

- GitHub Release 已发布并完成远端核对：Release `500367928`，Tag `v0.128.4`（附注 tag 对象 `69e128231f4c59cfd17903accd041606bcbde962` 指向发布提交 `8b07641389b92e749b02e374bce4d60fec5c9f5b`），`publishedAt=2026-12-28T04:51:40Z`，`targetCommitish=main`，Release URL：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.4 。
- 四附件已逐个上传到远端资产列表（共 4 项，状态均为 `uploaded`）：
  - `MCP_CREO_MechDog-0.128.4-seed-library.zip`（资产 ID `956280539`，大小 672554 字节）
  - `MCP_CREO_MechDog-0.128.4-seed-library.zip.sha256`（资产 ID `956280561`，大小 108 字节）
  - `MCP_CREO_MechDog-0.128.4-source.zip`（资产 ID `956280536`，大小 6799083 字节）
  - `MCP_CREO_MechDog-0.128.4-source.zip.sha256`（资产 ID `956280563`，大小 102 字节）
- ZIP 本体 SHA256（由同名 sidecar 文件记录并与本地下载复核一致）：
  - `MCP_CREO_MechDog-0.128.4-source.zip`：`d92f87879f700834f93c72f850038f3094e26526da90f12ee7f7e1f9b3ae5710`（sidecar `MCP_CREO_MechDog-0.128.4-source.zip.sha256`）
  - `MCP_CREO_MechDog-0.128.4-seed-library.zip`：`71481249a014e661c2f45ed99524ef1b59607df9934da2abe7d82986db88201c`（sidecar `MCP_CREO_MechDog-0.128.4-seed-library.zip.sha256`）
- 远端门禁执行：`python tools/check_release_assets.py --tag v0.128.4` 退出码 0（`exit 0`），四附件齐全、两个 sidecar 摘要与 Release 正文摘要全部一致。
- 绑定全量单测报告（隔离工作树 `8b076413`）：`run_id=32dba7aeed4f4d06932d06143c32dc61`，`tests_run=6346`，`failures=0`，`errors=0`，`skipped=22`，`success=true`；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,473 文件）。
- 前版基线：上一版本 `0.128.3`（`v0.128.3`）。台账：`DEV-147` 已移入 `docs/BACKLOG_COMPLETED.md`，开放台账维持 `FEAT-123`、`FEAT-032`、`FEAT-257` 共 3 项。

## v0.128.3

### v0.128.3 发布后核对

- GitHub Release 已发布并完成远端核对：Release `500333452`，Tag `v0.128.3`（附注 tag 对象 `f8eec5a6755478b6f6b0083a0cc192176c6a1e52` 指向发布提交 `7751b07a16f929900587fc6049affa2221a11f8b`），`publishedAt=2026-12-28T04:05:41Z`，`targetCommitish=main`，Release URL：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.3 。
- 四附件已逐个上传到远端资产列表（共 4 项，状态均为 `uploaded`）：
  - `MCP_CREO_MechDog-0.128.3-seed-library.zip`（资产 ID `956103648`，大小 672554 字节）
  - `MCP_CREO_MechDog-0.128.3-seed-library.zip.sha256`（资产 ID `956103665`，大小 108 字节）
  - `MCP_CREO_MechDog-0.128.3-source.zip`（资产 ID `956103659`，大小 6793858 字节）
  - `MCP_CREO_MechDog-0.128.3-source.zip.sha256`（资产 ID `956103687`，大小 102 字节）
- ZIP 本体 SHA256（由同名 sidecar 文件记录并与本地下载复核一致）：
  - `MCP_CREO_MechDog-0.128.3-source.zip`：`beed135af7bd4f9fe25b109afbd64baa5fdcb7cec05bd8e9f5d3ad8eb2cb81c3`（sidecar `MCP_CREO_MechDog-0.128.3-source.zip.sha256`）
  - `MCP_CREO_MechDog-0.128.3-seed-library.zip`：`65014f1d1884a6fa995f05e250c08bfd971c24d023aaf0f492818b87c802c1ea`（sidecar `MCP_CREO_MechDog-0.128.3-seed-library.zip.sha256`）
- 远端门禁执行：`python tools/check_release_assets.py --tag v0.128.3` 退出码 0（`exit 0`），四附件齐全、两个 sidecar 摘要与 Release 正文摘要全部一致（首次正文使用英文 sidecar 措辞未命中正则，仅 via `gh release edit` 修订为中文标准措辞，未动冻结标签与四附件）。
- 绑定全量单测报告（隔离工作树 `7751b07a`）：`run_id=230c4431628c4472a5ccf23a7356c29f`，`tests_run=6345`，`failures=0`，`errors=0`，`skipped=22`，`success=true`；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,470 文件）。
- 前版基线：上一版本 `0.128.2`（`v0.128.2`）。台账：`BUG-392`、`BUG-393`、`DEV-146` 已移入 `docs/BACKLOG_COMPLETED.md`，开放台账维持 `FEAT-123`、`FEAT-032`、`FEAT-257` 共 3 项。

## v0.128.2

### v0.128.2 发布后核对

- GitHub Release 已发布并完成远端核对：Release `500258396`，Tag `v0.128.2`（附注 tag 对象 `a26208881676134bf4fb68fa749dcb9f2ac9e946` 指向发布提交 `dffd7e95574e7901829c83a8c281c4c5c3728ccf`），`publishedAt=2026-12-28T02:29:33Z`，`targetCommitish=main`，Release URL：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.2 。
- 四附件已逐个上传到远端资产列表（共 4 项，状态均为 `uploaded`）：
  - `MCP_CREO_MechDog-0.128.2-seed-library.zip`（资产 ID `955729746`，大小 672554 字节）
  - `MCP_CREO_MechDog-0.128.2-seed-library.zip.sha256`（资产 ID `955729751`，大小 108 字节）
  - `MCP_CREO_MechDog-0.128.2-source.zip`（资产 ID `955729783`，大小 6785274 字节）
  - `MCP_CREO_MechDog-0.128.2-source.zip.sha256`（资产 ID `955729754`，大小 102 字节）
- ZIP 本体 SHA256（由同名 sidecar 文件记录并与本地下载复核一致）：
  - `MCP_CREO_MechDog-0.128.2-source.zip`：`691b793df271fc3c79b5249a30ad565dfc6d0a6253b1b5380f3a4c973732e0e7`（sidecar `MCP_CREO_MechDog-0.128.2-source.zip.sha256`）
  - `MCP_CREO_MechDog-0.128.2-seed-library.zip`：`86399c61248d00d00a668cfd6852824998c9d1f5f6fde68374138e4f6a614a03`（sidecar `MCP_CREO_MechDog-0.128.2-seed-library.zip.sha256`）
- 远端门禁执行：`python tools/check_release_assets.py --tag v0.128.2` 退出码 0（`exit 0`），四附件齐全、两个 sidecar 摘要与 Release 正文摘要全部一致。
- 绑定全量单测报告（隔离工作树 `dffd7e95`）：`run_id=def0b1f9206d4bb0b243ef3b8a731715`，`tests_run=6342`，`failures=0`，`errors=0`，`skipped=22`，`success=true`；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,467 文件）。
- 前版基线：上一版本 `0.128.1`（`v0.128.1`）。台账：`BUG-389`、`BUG-390`、`BUG-391` 已移入 `docs/BACKLOG_COMPLETED.md`，开放台账维持 `FEAT-123`、`FEAT-032`、`FEAT-257` 共 3 项。

## v0.128.1

### v0.128.1 发布后核对

- GitHub Release 已发布并完成远端核对：Release `500238105`，Tag `v0.128.1`（附注 tag 对象 `5debc346654e5d6a0650c41b47adf4854d5d7ed9` 指向发布提交 `282de09daabd2a0c304bbc3976c20553f9f499ef`），`publishedAt=2026-12-28T02:03:11Z`，`targetCommitish=main`，Release URL：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.1 。
- 四附件已逐个上传到远端资产列表（共 4 项，状态均为 `uploaded`）：
  - `MCP_CREO_MechDog-0.128.1-seed-library.zip`（资产 ID `955620309`，大小 672554 字节）
  - `MCP_CREO_MechDog-0.128.1-seed-library.zip.sha256`（资产 ID `955620328`，大小 108 字节）
  - `MCP_CREO_MechDog-0.128.1-source.zip`（资产 ID `955620322`，大小 6778358 字节）
  - `MCP_CREO_MechDog-0.128.1-source.zip.sha256`（资产 ID `955620329`，大小 102 字节）
- ZIP 本体 SHA256（由同名 sidecar 文件记录并与本地下载复核一致）：
  - `MCP_CREO_MechDog-0.128.1-source.zip`：`6085cc903229eae0175a40abe7e57256cc637d975e930fa980acebf6adc130b3`（sidecar `MCP_CREO_MechDog-0.128.1-source.zip.sha256`）
  - `MCP_CREO_MechDog-0.128.1-seed-library.zip`：`9d7755e1d420038c2b8d91f1b8e4f54b957757a3ebf81ba78f836056bb37abf0`（sidecar `MCP_CREO_MechDog-0.128.1-seed-library.zip.sha256`）
- 远端门禁执行：`python tools/check_release_assets.py --tag v0.128.1` 退出码 0（`exit 0`），四附件齐全、两个 sidecar 摘要与 Release 正文摘要全部一致（首次正文漏写 source sidecar 声明短语，仅 via `gh release edit` 修订正文，未动冻结标签与四附件）。
- 绑定全量单测报告（隔离工作树 `282de09d`）：`run_id=2b903f1254ba49e8b516ff34faf269fb`，`tests_run=6340`，`failures=0`，`errors=0`，`skipped=22`，`success=true`；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,464 文件）。
- 前版基线：上一版本 `0.128.0`（`v0.128.0`）。台账：`BUG-387`、`BUG-388`、`DEV-145` 已移入 `docs/BACKLOG_COMPLETED.md`，开放台账维持 `FEAT-123`、`FEAT-032`、`FEAT-257` 共 3 项。

## v0.128.0

### v0.128.0 发布后核对

- GitHub Release 已发布并完成远端核对：Release `499590287`，Tag `v0.128.0`（附注 tag 对象 `f5bc1701c080fd54aa32a8f2f0f1aec716174934` 指向发布提交 `e9bf064d3658bd2687c0536161280fc0c2513d8b`），`publishedAt=2026-12-27T13:37:10Z`，`targetCommitish=main`，Release URL：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.0 。
- 四附件已逐个上传到远端资产列表（共 4 项，状态均为 `uploaded`）：
  - `MCP_CREO_MechDog-0.128.0-seed-library.zip`（资产 ID `952435137`，大小 672554 字节）
  - `MCP_CREO_MechDog-0.128.0-seed-library.zip.sha256`（资产 ID `952435117`，大小 108 字节）
  - `MCP_CREO_MechDog-0.128.0-source.zip`（资产 ID `952435116`，大小 6777117 字节）
  - `MCP_CREO_MechDog-0.128.0-source.zip.sha256`（资产 ID `952435121`，大小 102 字节）
- ZIP 本体 SHA256（由同名 sidecar 文件记录并与本地下载复核一致）：
  - `MCP_CREO_MechDog-0.128.0-source.zip`：`cfca9ad007162b51a211cafc35f67919b07c14e846b14c4996b73b65a2128a19`（sidecar `MCP_CREO_MechDog-0.128.0-source.zip.sha256`）
  - `MCP_CREO_MechDog-0.128.0-seed-library.zip`：`66ab54c3f70a080202eb0efc3ea690cafa10063a7526d844d09d0be321a369e5`（sidecar `MCP_CREO_MechDog-0.128.0-seed-library.zip.sha256`）
- 远端门禁执行：`python tools/check_release_assets.py --tag v0.128.0` 退出码 0（`exit 0`），四附件齐全、两个 sidecar 摘要与 Release 正文摘要全部一致。
- 前版基线：上一版本 `0.127.0`（`v0.127.0`）。台账：`BUG-380`–`BUG-386` 七项本仓侧交付已移入 `docs/BACKLOG_COMPLETED.md`（其中三项上游导出器模板/字段修正移交上游跟踪），开放台账维持 `FEAT-123`、`FEAT-032`、`FEAT-257` 共 3 项。

## v0.127.0

### v0.127.0 发布后核对

已验证（GitHub Release `499458324`，非草稿、非 Pre-release，创建于 `2026-12-27T11:06:11Z` / 北京时间 `2026-12-27T19:06:11+08:00`，发布于 `2026-12-27T11:06:27Z` / 北京时间 `2026-12-27T19:06:27+08:00`）。附注标签 `v0.127.0` 标签对象为 `94aae1789bf911e0157f26a92ecda93eeb334148`，解引用目标提交 `5e16f90f2e09f00e15b135049d70932dd21abc3a`，与本次回填前远端 `refs/heads/main` 一致。2026-12-27 运行 `tools/check_release_assets.py --tag v0.127.0`，退出码 0，输出 `v0.127.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.127.0

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.127.0-source.zip` | 6,731,375 | `f862d57ecfe60656961e91e69def628c32d928039b3ccbdc5a2c7d36fca5e77e` |
| `MCP_CREO_MechDog-0.127.0-source.zip.sha256` | 102 | `6fce09a5045d8bd6c41020e74da80970ac86d7fcbeaf89c2d26bd6c03f0298eb` |
| `MCP_CREO_MechDog-0.127.0-seed-library.zip` | 672,554 | `21f53c250aae00bdb163abb65d5775c5f26f890a09c0faa7262d39a061729b5f` |
| `MCP_CREO_MechDog-0.127.0-seed-library.zip.sha256` | 108 | `e44f83be865f26586f464c03d68b40abe140de856fd7c8d504ce2d68a309c562` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `f862d57ecfe60656961e91e69def628c32d928039b3ccbdc5a2c7d36fca5e77e`（对应 `MCP_CREO_MechDog-0.127.0-source.zip`），种子包 sidecar 记录 `21f53c250aae00bdb163abb65d5775c5f26f890a09c0faa7262d39a061729b5f`（对应 `MCP_CREO_MechDog-0.127.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `5e16f90f2e09f00e15b135049d70932dd21abc3a` 在干净 LF 隔离工作树（独立 `.venv`，远程拉装 `crosscad-ir@v1.2.0`，`dirty=false`）绑定 `tools/dev_check.py --skip-unit`（`lint_findings=0`、`unformatted_files=0`、3 项离线验收全通过）与 `tools/test_unit.py` 全量单测报告（`run_id=89643af0b2c84d2c8c51d0df773b474b`，源码指纹 `bb908da744f0c2f4592ca65c47d7e0283013dc550f2e832ccd7562875058c15f`，`source_file_count=1063`）：全量单元测试通过（`tests_run=6326`，`failures=0`，`errors=0`，`skipped=22`，耗时 `441.437s`）。`tools/package.py` 的 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,457 文件）。

Stage 1 升锁 `crosscad-ir@v1.2.0` 与 Profile `1.2.0` 冻结收口零 C++ 改动；合入的 `codex/feat-257-reload-evidence` 含 `native/ir_source_assembly.cpp` 1 行装配 `inertia` 导出并已重编 `creo_worker.exe`（`native/third_party`、回调 DLL 与注册路径未变）。Creo 10.0.0.0 实机 **7/7** 目标 `PASS_CORE_STRICT`（BR-03 `N1~N4`、`surface_cut_var_fillet.json` 与 2 套 `catia -> creo` 原生交接包，全部 6/6 全非空指标、`verify_mode="final_reload"`），CrossCAD-IR 38 夹具对拍 47/47 零差异、L1 16/16 与 L2 14/14 通过；服务声明保持 `"L2"`。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.126.0

### v0.126.0 发布后核对

已验证（GitHub Release 499212317，非草稿、非 Pre-release，创建于 `2026-12-27T05:29:20Z` / 北京时间 `2026-12-27T13:29:20+08:00`，发布于 `2026-12-27T05:29:30Z` / 北京时间 `2026-12-27T13:29:30+08:00`）。附注标签 `v0.126.0` 标签对象为 `c29078cd545adc1a37dbbbf321d73c7eb3aead7a`，解引用目标提交 `b96d3d9ad5e7bbcaa707c1dedef2e6749cc4f6e2`，与本次回填前远端 `refs/heads/main` 一致。2026-12-27 运行 `tools/check_release_assets.py --tag v0.126.0`，退出码 0，输出 `v0.126.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.126.0

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.126.0-source.zip` | 6,710,407 | `a039eaa41f88a937a4292a7e736faac3731ce5a2ea754b90c7c6a9e7bcba0903` |
| `MCP_CREO_MechDog-0.126.0-source.zip.sha256` | 102 | `af1fc9cdf7674ee1c547a84ce4cef56f8dfe11f1d3e50f1bf964c8b4931f0d9e` |
| `MCP_CREO_MechDog-0.126.0-seed-library.zip` | 672,556 | `584a85332ec43c68bcc7f221d88f3dc8c2686c5fdceffb9b09065a6696d340b3` |
| `MCP_CREO_MechDog-0.126.0-seed-library.zip.sha256` | 108 | `393edcc592e8dc885d9a026c5ce1439f7df2cba5b4875479d5aba4d979476769` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `a039eaa41f88a937a4292a7e736faac3731ce5a2ea754b90c7c6a9e7bcba0903`（对应 `MCP_CREO_MechDog-0.126.0-source.zip`），种子包 sidecar 记录 `584a85332ec43c68bcc7f221d88f3dc8c2686c5fdceffb9b09065a6696d340b3`（对应 `MCP_CREO_MechDog-0.126.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件（`MCP_CREO_MechDog-0.126.0-source.zip.sha256` 与 `MCP_CREO_MechDog-0.126.0-seed-library.zip.sha256`）中，body 自证通过。

发布提交 `b96d3d9ad5e7bbcaa707c1dedef2e6749cc4f6e2` 在干净隔离工作树（独立 `.venv`，`dirty=false`）绑定 `tools/dev_check.py` 与 `tools/test_unit.py` 全量单测报告（`run_id=6f5863095d0a4a0ea191a9ed9bb2ca99`，源码指纹 `5d6fc3da4565d5d0d729bdfec3b5f6e60ab71b1789e45066d4dbe923c2b81ae6`，`source_file_count=1061`）：全量单元测试通过（`tests_run=6314`，`failures=0`，`errors=0`，`skipped=27`，耗时 `1094.391s`），`lint_findings=0`、`unformatted_files=0`，3 项离线验收全通过。`tools/package.py` 的 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,452 文件）。

DEV-075 独立门禁：官方 `source.zip` 解压至全新目录（无 `.git`），在外置全新 `.venv` 内于解压根目录执行 `python -m pip install -r requirements-dev.txt`（退出码 0），核对 `creo_mechdog.__file__` 位于解压目录后运行 `python tools/test_unit.py`：全量单元测试通过（`run_id=ddf7263274a44b6f828c79ad5f51dcf1`，`tests_run=6314`，`failures=0`，`errors=0`，`skipped=29`，耗时 `1135.078s`，`git_status=unavailable`、`source_scope=distributed_source`、`source_status=complete`）。

本版含 `native/surface_trim.cpp` 与 `native/mirror_draft_sweep.cpp` 改动并已重编 `creo_worker.exe`（重编后二进制实机验证通过；本版源码包为 MIT 源码归档不含二进制，升级方需重编 worker 并在客户端重连 MCP）。相对上一正式包 `v0.125.1` 身份核对：`native/third_party/json.hpp`（953,436 字节）与 `LICENSE.nlohmann-json`（1,076 字节）与 `v0.125.1` 官方源码包逐字节一致（SHA256 分别 `aaf127c04cb31c406e5b04a63f1ae89369fccde6d8fa7cdda1ed4f32dfc5de63` 与 `46a65cffd1ea955132d95a8dd921640714a8d6b537d2e4e482d31145ae95b603`）；回调 DLL 与注册路径未改动，`creo_worker.exe` 因本轮 C++ 变更重编更新。合并 `origin/main`（`v0.125.1`）后 Creo 12.4.0.0 实机 `tools/live_tests/test_v0122_feedback_quickwins_live.py` 全场景通过（`stamp=98346858`，5 组场景全部 `saved_file_reloaded_and_verified=true`）。CrossCAD-IR 对拍 36/36 零偏差，L1（9/9）与 L2（7/7）通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.125.1

### v0.125.1 发布后核对

已验证（GitHub Release `499166222`，非草稿、非 Pre-release，创建于 `2026-12-27T04:17:12Z` / 北京时间 `2026-12-27T12:17:12+08:00`，发布于 `2026-12-27T04:17:30Z` / 北京时间 `2026-12-27T12:17:30+08:00`）。附注标签 `v0.125.1` 对象 `e284b43a7bf6697cf330c6a1ff5040a085485db4`，解引用目标提交 `7740ae4f1dc5ed7f829077174080a9761cfd62f5`，与回填前远端 `refs/heads/main` 一致。2026-12-27 运行 `tools/check_release_assets.py --tag v0.125.1`，退出码 0，输出 `v0.125.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.125.1
- 源码归档 `MCP_CREO_MechDog-0.125.1-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.125.1-source.zip.sha256` 中。
- 种子库归档 `MCP_CREO_MechDog-0.125.1-seed-library.zip`（两次构建 SHA256 `84fa1c85a4598ea5fda9557c2968009337d6339bc54c0083bd12823a7583d0f2`）的摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.125.1-seed-library.zip.sha256` 中。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.125.1-source.zip` | 6,673,014 | `8c8b6e3c636a5bb9efc0fb3c95178dfc23f7eee985830f66b678fe603e357b7d` |
| `MCP_CREO_MechDog-0.125.1-source.zip.sha256` | 102 | `701efcb5357781451683ab5ff182cdc5b1a9c0ce91b5a3cf3e9df94282b5ce51` |
| `MCP_CREO_MechDog-0.125.1-seed-library.zip` | 672,554 | `84fa1c85a4598ea5fda9557c2968009337d6339bc54c0083bd12823a7583d0f2` |
| `MCP_CREO_MechDog-0.125.1-seed-library.zip.sha256` | 108 | `6bc9cb84ac64959a620588f1a564cd1174b89f559c0cd8225bc89dffdbcb756f` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致。干净隔离工作树 `7740ae4f1dc5ed7f829077174080a9761cfd62f5`（`dirty=false`），源码指纹 `f17ec74201287bbddc5fb3af81931fb2786f5459f5c4a6dc733a60c9965ea3d7`（`source_file_count=1057`），全量单元测试通过（`run_id=2f447c43a19d4683b7803a3d2a8c224f`，`tests_run=6285`，`failures=0`，`errors=0`，`skipped=23`，耗时 `408.406s`）。本段在 `main` 上回填；已发布 Tag 与四附件不重传、不移动。

## v0.125.0

### v0.125.0 发布后核对

已验证（GitHub Release `499144191`，非草稿、非 Pre-release，创建于 `2026-12-27T03:42:21Z`，发布于 `2026-12-27T03:42:37Z`）。附注标签 `v0.125.0` 对象 `9ad380d55c7e67c11b2043df665775731965b7ff` 解引用与回填前远端 main 一致。2026-12-27（北京时间）使用 `PYTHONUTF8=1` 运行 `tools/check_release_assets.py --tag v0.125.0`，退出码 0，输出 `v0.125.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.125.0
- 源码归档 `MCP_CREO_MechDog-0.125.0-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.125.0-source.zip.sha256` 中。
- 种子库归档 `MCP_CREO_MechDog-0.125.0-seed-library.zip`（两次构建 SHA256 `7c51a63d87fd6ec094acb42f2e4404e1b5f297cb66743155134f619d0f0c636d`）的摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.125.0-seed-library.zip.sha256` 中。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.125.0-seed-library.zip` | 672,554 | `7c51a63d87fd6ec094acb42f2e4404e1b5f297cb66743155134f619d0f0c636d` |
| `MCP_CREO_MechDog-0.125.0-seed-library.zip.sha256` | 108 | `a04089ca2746c1bb5b431dbfbaea3c61f53c50a0ac6b2aa598cc01ad6b01d77c` |
| `MCP_CREO_MechDog-0.125.0-source.zip` | 6,507,023 | `bce965a98df3b24c6035df20c2b5f910be7a2b4d0a3606e1992882153c14fc67` |
| `MCP_CREO_MechDog-0.125.0-source.zip.sha256` | 102 | `4c331e8bcc446d375ba079a428d6a0f119b6464659ce5e7f1c6106382685299b` |

远端 API digest 与本地实算一致。干净 LF 隔离工作树 `a1bc4d4c8d5e85e516eaccd39165b5c9c95ed7a9`（`dirty=false`），源码指纹 `1d60f1f2e52d701a7437f9f4acb3231336f97a404f1b3b27e86b0d078942fc7c`。独立虚拟环境 `dev_check.py` 通过，3 项离线验收通过。全量单元测试通过（`run_id=2c86be24eef5422f87687e4b89422ec4`，`tests_run=6285`，`failures=0`，`errors=0`，`skipped=23`）。源码 ZIP 解压后 5 套冒烟测试通过。

## v0.124.0

### v0.124.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.124.0

2026-12-27（Release 创建于 `2026-12-27T02:06:14Z` / 北京时间 `2026-12-27T10:06:14+08:00`，发布于 `2026-12-27T02:06:40Z` / 北京时间 `2026-12-27T10:06:40+08:00`）核对 GitHub Release（Release `499080629`，非草稿、非 Pre-release；附注标签 `v0.124.0` 的对象为 `2c5307123f8088de3b3eee265bf0f88805a2e22e`，解引用为目标提交 `10245994d180e81d353fbf68f26596af835e2b07`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.124.0` 从远端逐个下载复核并退出码 0，输出 `v0.124.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.124.0-source.zip` | 6,477,008 | `65c6173acb4ef2eb995379ac35fbae8151022ed74a0a7230faaff404ff19c990` |
| `MCP_CREO_MechDog-0.124.0-source.zip.sha256` | 102 | `31666167cab797006f179b9be8eae38ec61f2bef0311c82b7d23caf9a733b942` |
| `MCP_CREO_MechDog-0.124.0-seed-library.zip` | 672,554 | `83fdcf0ba90cae3b3186253f525bf43431d20c62b91053edc33c2b343a76639b` |
| `MCP_CREO_MechDog-0.124.0-seed-library.zip.sha256` | 108 | `20cc6b16ee091c859c0c8ba6400bd287dddf64826a92de05c0572948d1a5775c` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `65c6173a…c990`（对应 `MCP_CREO_MechDog-0.124.0-source.zip`），种子包 sidecar 记录 `83fdcf0b…639b`（对应 `MCP_CREO_MechDog-0.124.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件（`MCP_CREO_MechDog-0.124.0-source.zip.sha256` 与 `MCP_CREO_MechDog-0.124.0-seed-library.zip.sha256`）中，body 自证通过。

发布提交 `10245994d180e81d353fbf68f26596af835e2b07` 在干净 LF 隔离 worktree（独立 `.venv`，`dirty=false`）上绑定 `tools/test_unit.py` 全量单测报告（`run_id=88c67973419346b59789159cb7f008f6`，源码指纹 `ea241788d5c756c3b32a210fad193ab89c4c8ea25ab99212a0b0b16f56f10893`，`source_file_count=1054`）共登记 6,274 项，22 项跳过，失败与错误均为 0（耗时 `428.125s`）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（1,433 文件）。本版为纯 Python / 文档 / 测试 MINOR 变更，无需重编 `creo_worker.exe`；完成 CrossCAD-IR 阶段二 M2 Profile `1.2` 批（`CR-05` 严格 `MISSING_EXTRUDE_DIRECTION_BASIS` 与 `TOPOLOGY_INDEX_IN_EXCHANGE`、`CR-03` `extensions_used`/`extensions_required` 完整语义与告警/拒收、`CR-04` 导出器按需扩展声明与写盘前 `crosscad_ir.validate()` 硬自检及默认 `1.0` 闸门、`CR-07` `creo_server_info.crosscad` L2 能力声明；对拍 36/36 零偏差、L1 9/9、L2 7/7 全通过）。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.123.0

### v0.123.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.123.0

2026-12-27（Release 创建于 `2026-12-27T01:43:23Z` / 北京时间 `2026-12-27T09:43:23+08:00`，发布于 `2026-12-27T01:43:38Z` / 北京时间 `2026-12-27T09:43:38+08:00`）核对 GitHub Release（Release `499065567`，非草稿、非 Pre-release；附注标签 `v0.123.0` 的对象为 `3e1997884d2137f2055ccff0bbaddbc35bb2c09f`，解引用为目标提交 `a41b21b33a6b74abeee2a3d1e93ad845e16c838f`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.123.0` 从远端逐个下载复核并退出码 0，输出 `v0.123.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.123.0-source.zip` | 6,462,851 | `81306dae84ec406875674a88c0e297209555c80b196597a3fb1e7e45306d5632` |
| `MCP_CREO_MechDog-0.123.0-source.zip.sha256` | 102 | `c33a45ce30974d8d0f96f4f37c7b6e3e5c6816d83754bdeece8eb3d713dc5700` |
| `MCP_CREO_MechDog-0.123.0-seed-library.zip` | 672,554 | `8554cdfe9e972fd8d2f6c4fca9cf55944c20f1b8b625d9f3d6a2e9499f880f3d` |
| `MCP_CREO_MechDog-0.123.0-seed-library.zip.sha256` | 108 | `d8e1f74b7f01ec04bb0f75776053200fcff67f58c6ae3982e853262c2b92715b` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `81306dae…5632`（对应 `MCP_CREO_MechDog-0.123.0-source.zip`），种子包 sidecar 记录 `8554cdfe…0f3d`（对应 `MCP_CREO_MechDog-0.123.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件（`MCP_CREO_MechDog-0.123.0-source.zip.sha256` 与 `MCP_CREO_MechDog-0.123.0-seed-library.zip.sha256`）中，body 自证通过。

发布提交 `a41b21b33a6b74abeee2a3d1e93ad845e16c838f` 在干净隔离 worktree（独立 `.venv`，`dirty=false`）上绑定 `tools/test_unit.py` 全量单测报告（`run_id=498806144e53413cab80817a6213e982`，源码指纹 `d51b900c62c3bf940d970c81edf386dea692e8cfb3b54a04cd24ea02afd2421f`，`source_file_count=1053`）共登记 6,259 项，22 项跳过，失败与错误均为 0（耗时 `455.343s`）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（1,429 文件）。本版为纯 Python / 文档 / Skill / CI MINOR 变更，无需重编 `creo_worker.exe`；接入 MIT 规范源 `wudahua/CrossCAD-IR@v1.1.2` 完成 M1（`CR-01`/`CR-02`/`CR-06`/`AG-01`，对拍 32/32 零偏差、L1 9/9、L2 7/7 全通过并接入 CI），同时合入 `FEAT-257` C00–C05 离线加固与 K01–K02 开发 Skill 更新。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.122.0

### v0.122.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.122.0

2026-12-27（Release 创建于 `2026-12-27T00:12:18Z` / 北京时间 `2026-12-27T08:12:18+08:00`，发布于 `2026-12-27T00:12:38Z` / 北京时间 `2026-12-27T08:12:38+08:00`）核对 GitHub Release（Release `499002994`，非草稿、非 Pre-release；附注标签 `v0.122.0` 的对象为 `787a76671ab1d483a5dc0899cae82f277f0c7f69`，解引用为目标提交 `a44539ba4537d605b01e22429f515cf211b5eccb`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.122.0` 从远端逐个下载复核并退出码 0，输出 `v0.122.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.122.0-source.zip` | 6,437,144 | `4fce616475e73c3cf4a55e3f06ae24783520a89a4bd35c1205698f1179d8daee` |
| `MCP_CREO_MechDog-0.122.0-source.zip.sha256` | 102 | `76f13cf9dc51cd50db20fd987f77183abfb5021de9ab2657286a655ef90468b9` |
| `MCP_CREO_MechDog-0.122.0-seed-library.zip` | 672,554 | `9d71216bae75effea33f21a00b7d9e9fb6a9e881bce2dad5acc7c74ff3627541` |
| `MCP_CREO_MechDog-0.122.0-seed-library.zip.sha256` | 108 | `a580cd264b507b0b24983bcd0985be3e186684d5e7e3fa6d2cbf381d2adcc958` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `4fce6164…daee`（对应 `MCP_CREO_MechDog-0.122.0-source.zip`），种子包 sidecar 记录 `9d71216b…7541`（对应 `MCP_CREO_MechDog-0.122.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256（验收执行器 SHA256 仅记前缀 `bfb77ebd…0245`）并声明摘要记在各自同名 sidecar 文件（`MCP_CREO_MechDog-0.122.0-source.zip.sha256` 与 `MCP_CREO_MechDog-0.122.0-seed-library.zip.sha256`）中，body 自证通过。

发布提交 `a44539ba4537d605b01e22429f515cf211b5eccb` 在干净隔离 worktree（独立 `.venv`，`dirty=false`）上绑定 `tools/test_unit.py` 全量单测报告（`run_id=cea0ca6854ee400982cc0fd380c786c8`，源码指纹 `33e29c7bbf3b0360cbc78c0ff92f70ca5ca9f30897dd6be3db78a6899b40f736`，`source_file_count=1051`）共登记 6,255 项，14 项跳过，失败与错误均为 0（耗时 `465.844s`）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（1,424 文件）。本版含 C++ 原生变更，升级后需重编 `creo_worker.exe`（本机 Creo 10 验收构建 SHA256：`bfb77ebde1b01eb9d82a5edf11607f8045158cedc72c593461e85a982c390245`）；交付 `FEAT-259`（`surface_extend`、`delete_body`、`delete_quilt`、`surface_boundary_fill` 双路径探针 Fail-Closed 边界固化、`extrude(mode="surface")` 拔模与 `depth2_type="blind"/"to_surface"`、解除 `BUG-115` 同计划链路限制，以及 CrossCAD Profile `1.2.0` 38 词表 / C1 34 节点 / 级联 `trim_surface` / `surface_cut` / `var_fillet`），Creo 10 实机 `tools/live_tests/test_v0122_surface_tier1_live.py` 7/7 全通过（`41.15s`）。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.121.0

### v0.121.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.121.0

2026-12-26（Release 创建于 `2026-12-26T14:49:27Z` / 北京时间 `2026-12-26T22:49:27+08:00`，发布于 `2026-12-26T14:49:46Z` / 北京时间 `2026-12-26T22:49:46+08:00`）核对 GitHub Release（Release `498520801`，非草稿、非 Pre-release；附注标签 `v0.121.0` 的对象为 `be0588febdcb8d64f9a44ed5792b6f102353a5cf`，解引用为目标提交 `bdfbdc0f5c5e1eddf9c886752d1d393df6fefd54`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.121.0` 从远端逐个下载复核并退出码 0，输出 `v0.121.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.121.0-source.zip` | 6,407,934 | `d6f6428c6a9d70d6fd356090f460f4feb2a3dfe625bfbf6326ca52ab217769bc` |
| `MCP_CREO_MechDog-0.121.0-source.zip.sha256` | 102 | `7f9b9c666f258ea5fd4961cb294208eb90eb4b33a9b8efe7913b36523cded73a` |
| `MCP_CREO_MechDog-0.121.0-seed-library.zip` | 672,554 | `6ce3e5c4b18d3a6b9f118981d553550f244d3c189422a26edd8bd81f4818f435` |
| `MCP_CREO_MechDog-0.121.0-seed-library.zip.sha256` | 108 | `4d5a3820ce384beb510491d07a8cb09660134112e96c75ab00206d2b2e57720f` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `d6f6428c…69bc`（对应 `MCP_CREO_MechDog-0.121.0-source.zip`），种子包 sidecar 记录 `6ce3e5c4…f435`（对应 `MCP_CREO_MechDog-0.121.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件（`MCP_CREO_MechDog-0.121.0-source.zip.sha256` 与 `MCP_CREO_MechDog-0.121.0-seed-library.zip.sha256`）中，body 自证通过。

发布提交 `bdfbdc0f5c5e1eddf9c886752d1d393df6fefd54` 在干净隔离 worktree（独立 `.venv`，`dirty=false`）上绑定 `tools/test_unit.py` 全量单测报告（`run_id=be61866557d04571b933b6b405c76f0e`，源码指纹 `1d7895c41cf94f09dfb7aaedd72242696505bdfd33210f839e4455505ba4893f`，`source_file_count=1047`）共登记 6,246 项，14 项跳过，失败与错误均为 0（耗时 `454.797s`）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（1,417 文件）。本版为纯 Python / Skill / 配方 / 文档 MINOR 变更，无需重编 `creo_worker.exe`；扩展 `FEAT-257` 阶段 4B 参数联动（Creo 10 实机 `test_v0121_feat257_param_edit_live.py` 4/4 全通过、`88.99s`、4 组恢复误差均为 `0.0 mm³`），交付 `FEAT-258`（`sheetmetal_flange` 嵌套 schema 展开、180° 闭合卷边实体等效配方 `sheetmetal_closed_hem` 及 Creo 10 全量 **56/56** 公开 MCP 黑盒回归 `run_id=e21456`、`320.578s`）。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.120.1

### v0.120.1 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.120.1

2026-12-26（Release 创建于 `2026-12-26T13:52:08Z` / 北京时间 `2026-12-26T21:52:08+08:00`，发布于 `2026-12-26T13:52:36Z` / 北京时间 `2026-12-26T21:52:36+08:00`）核对 GitHub Release（Release `498465719`，非草稿、非 Pre-release；附注标签 `v0.120.1` 的对象为 `f5c18f053c328dea0323e7e03175d541faa88af2`，解引用为目标提交 `2412bbd27277f6e06b7d981de8adf54e7776c76b`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.120.1` 从远端逐个下载复核并退出码 0，输出 `v0.120.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.120.1-source.zip` | 6,370,368 | `f147ab5d819b94c4b8acc8221c57dadefe72a9928b3ed92b4a2e2977ba9c07b5` |
| `MCP_CREO_MechDog-0.120.1-source.zip.sha256` | 102 | `0ce025eed9effa72e4d8a339ffdd3633c598162f6c1188dad2b8ee39057ee783` |
| `MCP_CREO_MechDog-0.120.1-seed-library.zip` | 672,554 | `221c87b15a3d8b5b3370359fed67108de6230611e63bb51be3c85441b91a5a48` |
| `MCP_CREO_MechDog-0.120.1-seed-library.zip.sha256` | 108 | `dee3c7fa95fa853962a62dab6e11a9c539fe5fc3fad150005740d4f6549a3f02` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `f147ab5d…07b5`（对应 `MCP_CREO_MechDog-0.120.1-source.zip`），种子包 sidecar 记录 `221c87b1…5a48`（对应 `MCP_CREO_MechDog-0.120.1-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `2412bbd27277f6e06b7d981de8adf54e7776c76b` 在干净隔离 worktree（独立 `.venv`，`dirty=false`）上绑定 `tools/test_unit.py` 全量单测报告（`run_id=3f7b15842d6e4660ba718165f19cd8be`，源码指纹 `993779d35e5472094efc7cbbc803703dea7ae9b91cdfbbf40c07c8677cd82b6a`，`source_file_count=1044`）共登记 6,220 项，22 项跳过，失败与错误均为 0（耗时 `493.625s`）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（1,410 文件）。本版为纯 Python / Skill / 文档 PATCH（仅对 `v0.120.0` 遗留 4 个原生文件执行 `clang-format` 空白/换行对齐，零 C++ 逻辑变更），无需重编 `creo_worker.exe`；交付 `BUG-371`（Q-04：`creo_execute_ir` `compact`/`summary`/`poll` 离线拒收压缩与骨架识别，553 条错误样本 3,326 B）与 `BUG-372`（Q-05：配方/Skill/更新提示/能力地图对齐与漂移守卫），并清理 5 个已合入旧分支与 3 个旧 detached worktree。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.120.0

### v0.120.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.120.0

2026-12-26（Release 创建于 `2026-12-26T07:29:13Z` / 北京时间 `2026-12-26T15:29:13+08:00`，发布于 `2026-12-26T07:29:38Z`）核对 GitHub Release（Release `498156252`，非草稿、非 Pre-release；附注标签 `v0.120.0` 的对象为 `7a16e3e799ddf6db8d96b988b5aa179d9bd6b150`，解引用为目标提交 `433a6faeefe6f250e08be096c788ee8a230f912f`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.120.0` 从远端逐个下载复核并退出码 0，输出 `v0.120.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.120.0-source.zip` | 6,359,314 | `65c35ba44e472b21f8f50041b0b9ac71ea7616f7a41b1d801677484012aa4493` |
| `MCP_CREO_MechDog-0.120.0-source.zip.sha256` | 102 | `0585710387fd77dced1a99a702f78724effbc03d8c6349365cb0363f28e86e62` |
| `MCP_CREO_MechDog-0.120.0-seed-library.zip` | 672,554 | `ee7108c6560be53883b39db3c488d45ead569d7df62f99de9a3e58c05e469e02` |
| `MCP_CREO_MechDog-0.120.0-seed-library.zip.sha256` | 108 | `94df48fc6db01a57068f9e41b2a8cad3d9dad9f1749e24b911448b50a357142c` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `65c35ba4…4493`（对应 `MCP_CREO_MechDog-0.120.0-source.zip`），种子包 sidecar 记录 `ee7108c6…9e02`（对应 `MCP_CREO_MechDog-0.120.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `433a6faeefe6f250e08be096c788ee8a230f912f` 上绑定 `tools/test_unit.py` 全量单测报告（`run_id=417e73335bf24ecc93b1417b51134e61`，源码指纹 `2e0ee0914e80e29a7c8091533058a6510b3b55d6fdf1487d4255ea82d53261d4`，工作区因既有未跟踪 `.md` 文件标记 `dirty=true`）共登记 6220 项，14 项跳过，失败与错误均为 0（耗时 `455.531s`）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（1407 文件）。本版包含 C++ 原生源码变更，已重编 `build/creo_worker.exe`（本地 SHA256 `00E9181EE3E06D2869966AC84BADBBDC36C28D83438ADE093761F80AFA555BE4`，不随源码包分发）；Creo 10.0.0.0 实机 `tools/live_tests/test_v0120_native_gaps_live.py`、`test_v0119_plan_v2_live.py` 4/4 与挖掘机履带底盘第 7 节（5/5 零件 `geometry_verified` + 单文件 6 文档 `exc_undercarriage_asm` 79/79 实例重开 `max_trans=0.0 mm`/`max_rot=2e-6°`、`vol_rel_err=3.59e-6`、`cg_err=0.00827 mm`）全部通过。闭环归档 `BUG-369` 并交付 `FEAT-257` 子项，零 SolidWorks 调用。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.119.0

### v0.119.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.119.0

2026-12-26（Release 创建于 `2026-12-26T03:42:19Z` / 北京时间 `2026-12-26T11:42:19+08:00`，发布于 `2026-12-26T03:42:40Z`）核对 GitHub Release（Release `498008257`，非草稿、非 Pre-release；附注标签 `v0.119.0` 的对象为 `d896db5c9559fe95f3ef716caa056529ef72a0af`，解引用为目标提交 `785301674417ad2c1befea604fa6ee0ebdb45cf1`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.119.0` 从远端逐个下载复核并退出码 0，输出 `v0.119.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.119.0-source.zip` | 6,312,703 | `2c6661ae80add648fd8369810b9f0e574df6be9ee1a6e2446e4abc105bcf366f` |
| `MCP_CREO_MechDog-0.119.0-source.zip.sha256` | 102 | `59e5ac08b06e7e0fe1e6f7bd77573711d5dd0d0d9898c1be111f9f38b2fabb20` |
| `MCP_CREO_MechDog-0.119.0-seed-library.zip` | 672,555 | `88bf3c3460a37d8ce84d9dbeda895681280ca89037f12f235e63162ef8314094` |
| `MCP_CREO_MechDog-0.119.0-seed-library.zip.sha256` | 108 | `13cbe64964cfda3357abc487e1c82c3eb1e70878210cc2ead090c5e774a17c18` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `2c6661ae…366f`（对应 `MCP_CREO_MechDog-0.119.0-source.zip`），种子包 sidecar 记录 `88bf3c34…4094`（对应 `MCP_CREO_MechDog-0.119.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `785301674417ad2c1befea604fa6ee0ebdb45cf1` 上绑定 `tools/test_unit.py` 全量单测报告（`run_id=b62728e41bca41cebf9cb52bbe3a618d`，源码指纹 `c33d05f4e857286f5db4aa15a79842801e2c010736003e333c4097a9b5f2ff36`，工作区因既有未跟踪 `.md` 文件标记 `dirty=true`）共登记 6206 项，14 项跳过，失败与错误均为 0（耗时 `452.828s`）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（1400 文件）。本版为纯 Python / Skill / 文档与测试变更，无 C++ 原生变更，无需重编 `creo_worker.exe`；Creo 10.0.0.0 实机 `tools/live_tests/test_v0119_plan_v2_live.py` 4/4 通过、`test_v0119_real_samples_live.py` 5/5 通过、`test_v0119_live.py` 6/6（后续 Case 1 严格 3B 升级后独立复跑通过）。交付 `BUG-369`、`FEAT-257` 子项，零 SolidWorks 调用。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.118.0

### v0.118.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.118.0

2026-12-26（Release 创建于 `2026-12-26T00:50:50Z` / 北京时间 `2026-12-26T08:50:50+08:00`，发布于 `2026-12-26T00:51:15Z`）核对 GitHub Release（Release `497887005`，非草稿、非 Pre-release；附注标签 `v0.118.0` 的对象为 `66b2dc9151a2bc15a7b78f088e046ea9fa77958b`，解引用为目标提交 `2735d07db1964ca3306bb2378277e80f9532b0de`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.118.0` 从远端逐个下载复核并退出码 0，输出 `v0.118.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.118.0-source.zip` | 6,216,302 | `00aa6767033893b6a8169ce7461b7a42f95aed078ec441697b558f287f24933a` |
| `MCP_CREO_MechDog-0.118.0-source.zip.sha256` | 102 | `9c2d54ce36396ca5122f1dd0cf29a11f4ce9c6e3ed0e5ae33018855d8dd1cf86` |
| `MCP_CREO_MechDog-0.118.0-seed-library.zip` | 672,555 | `f36cb77cbd66e68ee93739d11c89fa065c9078cf2ee42d58ec1a2b3315907342` |
| `MCP_CREO_MechDog-0.118.0-seed-library.zip.sha256` | 108 | `c6eef32c7ae79cf341a195ea47239750bbce5973ce543f490abd9c3871eeb803` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `00aa6767…933a`（对应 `MCP_CREO_MechDog-0.118.0-source.zip`），种子包 sidecar 记录 `f36cb77c…7342`（对应 `MCP_CREO_MechDog-0.118.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `2735d07db1964ca3306bb2378277e80f9532b0de` 上绑定 `tools/test_unit.py` 全量单测报告（`run_id=aa0c2ed301d6412d94803530674ee41d`，源码指纹 `b0d944c95f9e9e72fc83fd27acfc6027e46cf67bbddb1d11abf1334a133cfa5f`，工作区因 10 项既有未跟踪 `.md` 文件标记 `dirty=true`）共登记 6177 项，14 项跳过，失败与错误均为 0（Ruff 0 问题、`clang-format` 0 问题）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版包含 C++ 原生变更，已重编 `build/creo_worker.exe`（本地 SHA256 `b3ee9947decec8fe2d1a8574a48e5bcc4e3a8649bffc72136f7276a51b38ca31`，不随源码包分发），Creo 10.0.0.0 实机 `tools/live_tests/test_v0118_reverse_ir_live.py` 5/5 场景通过（均 `saved_file_reloaded_and_verified=true`）。交付 `BUG-370`（已关闭）与 `BUG-369`/`FEAT-257` 原生及实机子项，零 SolidWorks 调用。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.117.0

### v0.117.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.117.0

2026-12-25（Release 创建于 `2026-12-25T14:32:02Z` / 北京时间 `2026-12-25T22:32:02+08:00`，发布于 `2026-12-25T14:32:23Z`）核对 GitHub Release（Release `497406301`，非草稿、非 Pre-release；附注标签 `v0.117.0` 的对象为 `6649b734364f687dc8fe083af67b2a25a30fea83`，解引用为目标提交 `0e645d1feb05e60bab79fae248de777d9de6e3d8`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.117.0` 从远端逐个下载复核并退出码 0，输出 `v0.117.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.117.0-source.zip` | 6,196,795 | `6a5fc55e3ec429cddeebb79402efe94ad3696ca8664914173cf43e11de28209c` |
| `MCP_CREO_MechDog-0.117.0-source.zip.sha256` | 102 | `92060a9ee33f3d02daa5b9e7990333288e140b42c928ee513d31289f8861e544` |
| `MCP_CREO_MechDog-0.117.0-seed-library.zip` | 672,555 | `8c55245930ac27dbace8ffcfbccd3be3ca110abfd9bb0d4d905c99cf24660dfc` |
| `MCP_CREO_MechDog-0.117.0-seed-library.zip.sha256` | 108 | `dc6cee74acad72d4f26430005efb66e9a1b0238d345c0f8a8bc85fa307c90943` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `6a5fc55e…209c`（对应 `MCP_CREO_MechDog-0.117.0-source.zip`），种子包 sidecar 记录 `8c552459…0dfc`（对应 `MCP_CREO_MechDog-0.117.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `0e645d1feb05e60bab79fae248de777d9de6e3d8` 上绑定 `tools/test_unit.py` 全量单测报告（`run_id=5faa580d92a544c492a2a4e8653153cb`，源码指纹 `4b04b9f54cd365cab08da1b608b5d31d26e8bcb6d7517cc490ab086c0d1f6599`，工作区因 10 项既有未跟踪 `.md` 文件标记 `dirty=true`）共登记 6175 项，14 项跳过，失败与错误均为 0（Ruff 0 问题）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；真实 `hop0` 4 样本离线回放通过（`feat235_plate`、`rt_sheet_metal`、`rt_surface_fill`、`rt_surface_revolve`）。本版为纯 Python / 文档变更，无 C++ 原生变更，零 SolidWorks 调用，无需重编 `creo_worker.exe`；交付 `BUG-369`、`BUG-370`、`FEAT-257` 离线纯 Python 子项（阶段 1B C++ 原生与 Creo 10 实机闭环保留为后续工作）。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.116.0

### v0.116.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.116.0

2026-12-25（Release 创建于 `2026-12-25T13:37:33Z` / 北京时间 `2026-12-25T21:37:33+08:00`，发布于 `2026-12-25T13:38:19Z`）核对 GitHub Release（Release `497360834`，非草稿、非 Pre-release；附注标签 `v0.116.0` 的对象为 `0892562293d64bdf77e5af26ec042751b941946d`，解引用为目标提交 `774b87d580b2e380fc45470fa050d1cc4f78078e`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.116.0` 从远端逐个下载复核并退出码 0，输出 `v0.116.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.116.0-source.zip` | 6,206,705 | `15e4069e4bfc1a2a535fd6d3729812417268027d3fc08fb229f88ac0ef10aa8f` |
| `MCP_CREO_MechDog-0.116.0-source.zip.sha256` | 102 | `bfd77536ff8d1fb6c1bba1a27055dd4224407685150e55b37d790b6d17fcba8a` |
| `MCP_CREO_MechDog-0.116.0-seed-library.zip` | 672,555 | `8f8a4a2010de32352f34dbb6cd1b78e8880862a36b672b9d4c590d867132015d` |
| `MCP_CREO_MechDog-0.116.0-seed-library.zip.sha256` | 108 | `e953b65e16c7d508bfadfefe675330e5f6ca419f9ff399747fbbc715088577d8` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `15e4069e…aa8f`（对应 `MCP_CREO_MechDog-0.116.0-source.zip`），种子包 sidecar 记录 `8f8a4a20…015d`（对应 `MCP_CREO_MechDog-0.116.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `774b87d580b2e380fc45470fa050d1cc4f78078e` 上绑定 `tools/test_unit.py` 全量单测报告（`run_id=9c4705a35de44d80afc53ebd36805a1a`，源码指纹 `89890a8b51d6d9b52a8c2e79fa520b552b5116a264f0d127db01a0a89e4cafe4`，工作区因既有未跟踪 `.md` 文件与 `tmp_plans/` 标记 `dirty=true`）共登记 6165 项，16 项跳过，失败与错误均为 0（Ruff 0 问题）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 12.4.0.0 实机 5/5 真实火星车 IR 回归全部一次通过（`motor`、`cup`、`elbow 45`、`elbow box`、`10`，均 `saved_file_reloaded_and_verified=true`），`tyre.graph.json` 通过离线全图编译（0 错误 0 GAP）。本版为纯 Python / Skill / 文档变更，无 C++ 原生变更，无需重编 `creo_worker.exe`；交付 `BUG-366`–`BUG-368`、`FEAT-254`–`FEAT-256`。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.115.0

### v0.115.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.115.0

2026-12-25（Release 创建于 `2026-12-25T12:02:02Z` / 北京时间 `2026-12-25T20:02:02+08:00`，发布于 `2026-12-25T12:02:26Z`）核对 GitHub Release（Release `497280683`，非草稿、非 Pre-release；附注标签 `v0.115.0` 的对象为 `68839fd8c4010030730f2fcb8aeb3bc5dddf3528`，解引用为目标提交 `75682529a1e2395ba2e5fa41479397a5cdf8ff2d`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.115.0` 从远端逐个下载复核并退出码 0，输出 `v0.115.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.115.0-source.zip` | 6,146,133 | `7d26d6fe2509edbd5ca2130899f8cd0782ae4ac6e64fc8b8ae3b73afc9b328df` |
| `MCP_CREO_MechDog-0.115.0-source.zip.sha256` | 102 | `a05cc3413e93c3e160ff607c518e80c0b2bb5b09f1d01fb766cc164ad1b67ae2` |
| `MCP_CREO_MechDog-0.115.0-seed-library.zip` | 672,555 | `013bfeed671e74f09be45e510f739e8c254d4d84214c42602bebbb9f57bb3d15` |
| `MCP_CREO_MechDog-0.115.0-seed-library.zip.sha256` | 108 | `80caf6e13462fc7b876abedce7e198a0f4f76a2f71d053e3710fe90b943f0939` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `7d26d6fe…28df`（对应 `MCP_CREO_MechDog-0.115.0-source.zip`），种子包 sidecar 记录 `013bfeed…3d15`（对应 `MCP_CREO_MechDog-0.115.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自同名 sidecar 文件中，body 自证通过。

发布提交 `75682529a1e2395ba2e5fa41479397a5cdf8ff2d` 上绑定 `tools/test_unit.py` 全量单测报告（`run_id=c965240b7ff845ec98298e42ea6340f9`，源码指纹 `f74ca641a27354e52f1c278274ddb653217efad9629f3922fffe9c8900ce5451`，工作区因 10 项既有未跟踪 `.md` 文件标记 `dirty=true`）共登记 6153 项，14 项跳过，失败与错误均为 0（Ruff 0 问题）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10.0.0.0 实机 `tools/live_tests/test_v0115_excavator_ir_feedback_live.py` 3/3 通过（均 `saved_file_reloaded_and_verified=true`）。本版为纯 Python / Skill / 文档变更，无 C++ 原生变更，无需重编 `creo_worker.exe`；交付 `BUG-362`–`BUG-365`、`FEAT-250`–`FEAT-253`。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.114.0

### v0.114.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.114.0

2026-12-25（Release 创建于 `2026-12-25T09:15:53Z` / 北京时间 `2026-12-25T17:15:53+08:00`，发布于 `2026-12-25T09:16:10Z`）核对 GitHub Release（Release `497145537`，非草稿、非 Pre-release；附注标签 `v0.114.0` 的对象为 `5378b73624cb4225a45170bf63d0c03ecbdfcaea`，解引用为目标提交 `952c6d1cc879a3033a5a28309f28d6eb28bb89ab`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.114.0` 从远端逐个下载复核并退出码 0，输出 `v0.114.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.114.0-source.zip` | 6,122,699 | `b7fdd6a48676a636bfd3a51ab6005275772c98fdbe819d46eed2db5be7b47c2b` |
| `MCP_CREO_MechDog-0.114.0-source.zip.sha256` | 102 | `ed873473ec940d617fb68737dbf0a813b9d97603b79b868ab1004e8fa75ab34a` |
| `MCP_CREO_MechDog-0.114.0-seed-library.zip` | 672,555 | `9418617a4a055117b7184fb26d385b36eac9b24993952ccb65917100e2226e7f` |
| `MCP_CREO_MechDog-0.114.0-seed-library.zip.sha256` | 108 | `3c5f1257460fed73bf7385c4fab0bf5bc49425a96df9791698d523ef46f4e97b` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `b7fdd6a4…7c2b`（对应 `MCP_CREO_MechDog-0.114.0-source.zip`），种子包 sidecar 记录 `9418617a…6e7f`（对应 `MCP_CREO_MechDog-0.114.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自 sidecar，body 自证通过。

发布提交 `952c6d1cc879a3033a5a28309f28d6eb28bb89ab` 上绑定 `tools/test_unit.py` 全量单测报告（`run_id=5f4991d5cac349b5b4dd28e8b2d30443`，源码指纹 `0b79687ff38d2369d079f9c643f22dd3beef9c43363e0e855073719018709421`，工作区因 10 项既有未跟踪 `.md` 文件标记 `dirty=true`）共登记 6146 项，14 项跳过，失败与错误均为 0（Ruff 0 问题、10 文件格式对齐）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过。本版为纯 Python / Skill / 文档变更，无 C++ 原生变更，无需重编 `creo_worker.exe`；交付 `BUG-359`–`BUG-361`、`FEAT-247`–`FEAT-249`。未测范围：`BUG-360` 跨作业 `helical_sweep` 与 `FEAT-247` 共面 `sketch_3d` `elbow 45` `sweep` 本轮未单独重跑 Creo 10 新建模实机脚本（全量 56 场景黑盒未重跑）。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.113.0

### v0.113.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.113.0

2026-12-25（Release 创建于 `2026-12-25T07:49:49Z` / 北京时间 `2026-12-25T15:49:49+08:00`，发布于 `2026-12-25T07:50:21Z`）核对 GitHub Release（Release `497076885`，非草稿、非 Pre-release；附注标签 `v0.113.0` 的对象为 `969e49c0f4569b703466850ff5f844ee311fbeed`，解引用为目标提交 `c74113fa2d898f5f14faef3aba27f064b46fe16d`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.113.0` 从远端逐个下载复核并退出码 0，输出 `v0.113.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.113.0-source.zip` | 6,146,700 | `3b1a126f034fc3b2aa8156fe5a668d64f017004d3637954ecc5e7f58f7477fcc` |
| `MCP_CREO_MechDog-0.113.0-source.zip.sha256` | 102 | `294760218534a6a1f6c4e361436319b194ea66185a90d248b70af50de0498174` |
| `MCP_CREO_MechDog-0.113.0-seed-library.zip` | 672,555 | `03dac692d53672c091c2a99d8460d700f674f8dfd338b5d9a258d326d1c0b4c2` |
| `MCP_CREO_MechDog-0.113.0-seed-library.zip.sha256` | 108 | `3251800ad9b4a24ef44af3a4271c3f5e5f3facb2e393b76e77e000dd0cd8e83b` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `3b1a126f…7fcc`（对应 `MCP_CREO_MechDog-0.113.0-source.zip`），种子包 sidecar 记录 `03dac692…b4c2`（对应 `MCP_CREO_MechDog-0.113.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自 sidecar，body 自证通过。

发布提交 `c74113fa2d898f5f14faef3aba27f064b46fe16d`（含合并 `origin/main` `v0.112.3` 及顺延 `BUG-356`–`BUG-358`）上绑定 `tools/test_unit.py` 全量单测报告（`run_id=07f3b833671745fa94fda0490e5e7fdd`，源码指纹 `be59d069baf7ab28204dce8e3defe2220df3c8fa59bae893cc435aa8d12b85ec`，工作区因 5 项既有未跟踪文件标记 `dirty=true`）共登记 6132 项，16 项跳过，失败与错误均为 0（Ruff 0 问题）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过。本版包含 C++ 原生变更，已重编 `build/creo_worker.exe`（SHA256 `01B9A94F23C7B09C36FE60AB0742A7E508AE03530CD1FFB5353B574511444C62`，不随源码包分发）；Creo 12.4.0.0 实机 `tools/live_tests/test_v0113_excavator_feedback_live.py` 4/4 通过，交付 `BUG-356`–`BUG-358` 与 `FEAT-244`–`FEAT-246`。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.112.3

### v0.112.3 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.3

2026-12-25（Release 创建于 `2026-12-25T05:45:40Z` / 北京时间 `2026-12-25T13:45:40+08:00`，发布于 `2026-12-25T05:46:48Z`）核对 GitHub Release（Release `496983250`，非草稿、非 Pre-release；附注标签 `v0.112.3` 的对象为 `ef5c58b51e65d2c25aa38cea23ffc327e8726d5d`，解引用为目标提交 `aad695cc63aad51d682ed7aaadfc734adf2ec64e`；随后在 `main` 无冲突合入远端纯文档提交 `ece29d5b` 并回填本段）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.112.3` 从远端逐个下载复核并退出码 0，输出 `v0.112.3: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.112.3-source.zip` | 6,076,205 | `597e9f708922dfe8b006799444020cbfec22eb1807e0eef6eefba9cb533d3d77` |
| `MCP_CREO_MechDog-0.112.3-source.zip.sha256` | 102 | `f8d21516266cba2563aafb6f154c702ea1938613fa5828424837ab6df4b8bdaf` |
| `MCP_CREO_MechDog-0.112.3-seed-library.zip` | 672,554 | `06b885fa42eb2cde76806f996151bb52fb30ff3d9840c7c9b2cffbf44dbb2efe` |
| `MCP_CREO_MechDog-0.112.3-seed-library.zip.sha256` | 108 | `d3658ac151b05329cdff01aaede6bd2e3084c17666b244e368b5ceac8f54d983` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `597e9f70…3d77`（对应 `MCP_CREO_MechDog-0.112.3-source.zip`），种子包 sidecar 记录 `06b885fa…2efe`（对应 `MCP_CREO_MechDog-0.112.3-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自 sidecar，body 自证通过。

发布提交 `aad695cc63aad51d682ed7aaadfc734adf2ec64e`（树与合入前 `65339f0ef86eb9db4ab2b5dd55f3ea2727f35cdc` 一致）上绑定 `tools/dev_check.py` 全量单测报告（`run_id=9d8edb0def0449f1994d5af18c4ebd3d`，源码指纹 `9e202638d6f93b03fa103b48ad68004beeea347547b53cf01fa3a3bab1d2b86e`）共登记 6122 项，14 项跳过，失败与错误均为 0（Ruff 0 问题、clang-format 0 未格式化）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版为纯 Python 变更，无 C++ 原生变更，无需重编 `creo_worker.exe`，交付 `BUG-353`、`BUG-354`、`BUG-355`。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.112.2

### v0.112.2 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.2

2026-12-25（Release 创建于 `2026-12-25T04:48:13Z` / 北京时间 `2026-12-25T12:48:13+08:00`，发布于 `2026-12-25T04:48:34Z`）核对 GitHub Release（Release `496942703`，非草稿、非 Pre-release；附注标签 `v0.112.2` 的对象为 `9577abcf4e71330d756a8286849456f46dcc2353`，解引用为目标提交 `bb266449d856a912c9dc77b8a47be1b7ab8e1ad0`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.112.2` 从远端逐个下载复核并退出码 0，输出 `v0.112.2: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.112.2-source.zip` | 6,068,680 | `7a06d6c9cd797466883594082678c7a87cfcb6cea3bdc39048f2d12ef02c4e41` |
| `MCP_CREO_MechDog-0.112.2-source.zip.sha256` | 102 | `0c50bb598cae5e1969724816738f223a121fca852c67de1ad4474f2c9cff149a` |
| `MCP_CREO_MechDog-0.112.2-seed-library.zip` | 672,554 | `17178cdd816a8db19e3c654d10756c8a99fbd8292b6a0a52d656e8f608e7f67c` |
| `MCP_CREO_MechDog-0.112.2-seed-library.zip.sha256` | 108 | `747958d1709206b0537bf2669b9f2e84d04df3f16a0727bb7b84b61d6820cb3a` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `7a06d6c9…4e41`（对应 `MCP_CREO_MechDog-0.112.2-source.zip`），种子包 sidecar 记录 `17178cdd…f67c`（对应 `MCP_CREO_MechDog-0.112.2-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明摘要记在各自 sidecar，body 自证通过。

发布提交 `bb266449d856a912c9dc77b8a47be1b7ab8e1ad0`（树与合入前 `5a29e16958db7a5779bd060c511989c5ccad35a5` 一致）上绑定 `tools/dev_check.py` 全量单测报告（`run_id=d8f9f85a9a4042cd82ec2a677d19c5ef`，源码指纹 `f56e7e11487f9bc50a3d6918bf54960e8902a3909043aa0ec748860fe0c1c26c`）共登记 6118 项，14 项跳过，失败与错误均为 0（Ruff 0 问题、clang-format 0 未格式化）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版为纯 Python/门禁/测试改动，无 C++ 原生变更，无需重编 `creo_worker.exe`。远端核对后 `tools/check_release_records.py --version 0.112.2 --post-release` 通过（同时校验 `RELEASING.md`、`README.md`、`seed_manifest.json`、`seed_package.json` 版本入口一致）。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.112.1

### v0.112.1 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.1

2026-12-25（Release 创建于 `2026-12-25T04:02:19Z` / 北京时间 `2026-12-25T12:02:19+08:00`，发布于 `2026-12-25T04:02:46Z`）核对 GitHub Release（Release `496911833`，非草稿、非 Pre-release；附注标签 `v0.112.1` 的对象为 `8612a955532994f868817d35d960ed5480c972b1`，解引用为目标提交 `d629651555937c7750e312f57bb51c2deccd038b`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.112.1` 从远端逐个下载复核并退出码 0，输出 `v0.112.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.112.1-source.zip` | 6,060,226 | `7e25a7f059e7f48c272002eb70219e44bb01a96d4c9822d0c31f68dfd105deb3` |
| `MCP_CREO_MechDog-0.112.1-source.zip.sha256` | 102 | `8ed7c27819f11233b5e8d8a1e0d0377e3806926db936da0ef679aba3ff31d493` |
| `MCP_CREO_MechDog-0.112.1-seed-library.zip` | 672,554 | `5ef1bbebb598bc74b4060d4735641ab08a2572c7171266b3957b9bb1651afd4e` |
| `MCP_CREO_MechDog-0.112.1-seed-library.zip.sha256` | 108 | `90ddd3f41340849f65b292b7beafad74ec72e376e76236bb8cf068281991f3bc` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `7e25a7f0…deb3`（对应 `MCP_CREO_MechDog-0.112.1-source.zip`），种子包 sidecar 记录 `5ef1bbeb…fd4e`（对应 `MCP_CREO_MechDog-0.112.1-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明源码摘要记在 sidecar，body 自证通过。

发布提交 `d629651555937c7750e312f57bb51c2deccd038b`（树与合入前 `fdefeeb01e930e89385940e5ccd07e45962ca54c` 一致）上绑定 `tools/dev_check.py` 全量单测报告（`run_id=e1a06782aeb7442c80e987c84e265141`，源码指纹 `1179f03262172262d65c978cb88884be3f15cec92be66136ce69210ce2347f7e`）共登记 6113 项，14 项跳过，失败与错误均为 0（Ruff 0 问题、clang-format 0 未格式化）；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版无 C++ 原生源码变更（实机验证期间按归一化指纹本地重编了 `creo_worker.exe` / `loader.dll` / `callback.dll`，均不随源码包分发）。远端核对后 `tools/check_release_records.py --version 0.112.1 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.112.0

### v0.112.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.0

2026-12-25（Release 创建于 `2026-12-25T01:14:58Z` / 北京时间 `2026-12-25T09:14:58+08:00`，发布于 `2026-12-25T01:15:14Z`）核对 GitHub Release（Release `496792438`，非草稿、非 Pre-release；附注标签 `v0.112.0` 的对象为 `d8083bd58a9702c337a80704af112ca2333d65c0`，解引用为目标提交 `06e741dc2e4b42c1f4d664c8420a7e55b89748b9`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.112.0` 从远端逐个下载复核并退出码 0，输出 `v0.112.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.112.0-source.zip` | 6,042,617 | `81c0e307320e329716c4bf305a4dfd774aa283c5d30ff64e6a5f382b2553b5f5` |
| `MCP_CREO_MechDog-0.112.0-source.zip.sha256` | 102 | `a68f82a92fb4d96754906f9cac4e9cef2fecca3232d65eedccc6d27f776bfb21` |
| `MCP_CREO_MechDog-0.112.0-seed-library.zip` | 672,554 | `81422978c32d0d6c37442c21a3f6a9a8195e60461235614d736dccd3f49aab1a` |
| `MCP_CREO_MechDog-0.112.0-seed-library.zip.sha256` | 108 | `c64bcf5565cadb14858c1fb4d8402e048e61f97973e13bc9befccd653f548851` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `81c0e307…b5f5`（对应 `MCP_CREO_MechDog-0.112.0-source.zip`），种子包 sidecar 记录 `81422978…ab1a`（对应 `MCP_CREO_MechDog-0.112.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明源码摘要记在 sidecar，body 自证通过。

发布提交 `06e741dc2e4b42c1f4d664c8420a7e55b89748b9` 上运行 `tools/dev_check.py`（单测报告 `run_id=23cc08a44b60449ab41b7185501bbc50`，源码指纹 `2fd8ab4a9367524bf999776a59d981df7ddb8e534114eb5e686bd91b9890393c`）共登记 6113 项，14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版无 C++ 原生变更，复用 `v0.111.0` 已编译 `creo_worker.exe`（SHA256 `4b591f6726181449fad8d2b02a2027fc76089819b05033db3702785013c44bb4`）。远端核对后 `tools/check_release_records.py --version 0.112.0 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.111.0

### v0.111.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.111.0

2026-12-25（Release 创建于 `2026-12-25T00:34:43Z` / 北京时间 `2026-12-25T08:34:43+08:00`，发布于 `2026-12-25T00:35:07Z`）核对 GitHub Release（Release `496764619`，非草稿、非 Pre-release；附注标签 `v0.111.0` 的对象为 `5c4cc80404d75a47c5cd916b806f0fbf14e683e4`，解引用为目标提交 `5a94104bf9c5b1fcc8f2ceff6174504620123dfb`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.111.0` 从远端逐个下载复核并退出码 0，输出 `v0.111.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.111.0-source.zip` | 6,027,872 | `6efce45bcd7cfab614a21a0ac7b1af8229941288352dedccd54f4db6f444724b` |
| `MCP_CREO_MechDog-0.111.0-source.zip.sha256` | 102 | `cb52fa3c2f8d818f694d80fe11cfa04706e205ac4f39ecbd73c055a1f0e6c060` |
| `MCP_CREO_MechDog-0.111.0-seed-library.zip` | 672,555 | `0dea011997f85b2ed0bfcda04908379cc1ff82bf934c9e263362cc096a5a0961` |
| `MCP_CREO_MechDog-0.111.0-seed-library.zip.sha256` | 108 | `e66ad9219cb7572c3f4f6c7950e60322b53d410f7210a492470d2cdbb04eb3c1` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `6efce45b…724b`（对应 `MCP_CREO_MechDog-0.111.0-source.zip`），种子包 sidecar 记录 `0dea0119…0961`（对应 `MCP_CREO_MechDog-0.111.0-seed-library.zip`）。Release 正文只含两个 ZIP 的 64 位 SHA256 并声明源码摘要记在 sidecar，body 自证通过。

发布提交 `5a94104bf9c5b1fcc8f2ceff6174504620123dfb` 上运行 `tools/dev_check.py`（单测报告 `run_id=8e599c0fbe1843db8276c5d46d5e13d2`，源码指纹 `b9bd1ec2fa81f9b3bc23f7d4657d8eb73f3b9984053ccc8f5491d0d4107b3946`）共登记 6107 项，14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版在 `native/generic_round.cpp`、`native/drawing.cpp`、`native/assembly_constraints.cpp`、`native/smt_flange.cpp`、`native/generic_hole.cpp`、`native/linear_pattern.cpp` 完成 Phase 3 原生变更并重编 `creo_worker.exe`（SHA256 `4b591f6726181449fad8d2b02a2027fc76089819b05033db3702785013c44bb4`），loader 与注册路径未变。远端核对后 `tools/check_release_records.py --version 0.111.0 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.110.0

### v0.110.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.110.0

2026-12-25（Release 创建于 `2026-12-24T18:39:07Z` / 北京时间 `2026-12-25T02:39:07+08:00`，发布于 `2026-12-24T18:39:22Z`；核对时间 `2026-12-24T18:39:28Z` / `2026-12-25T02:39:28+08:00`）核对 GitHub Release（Release `496484917`，非草稿、非 Pre-release；附注标签 `v0.110.0` 的对象为 `38f3a7dafa94aeb17380f6759c87d50da2701c93`，解引用为目标提交 `321becbd1efd60f5296be7bf3d9cee3d22e6e196`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.110.0` 从远端逐个下载复核并退出码 0，输出 `v0.110.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.110.0-source.zip` | 6,005,996 | `d49ab2e8a7e6b8770add60a778ec75fb71429dc60fd68c788ee687502c4932cb` |
| `MCP_CREO_MechDog-0.110.0-source.zip.sha256` | 102 | `1c70d2d58f64939efec222f63414eb943b0f0974af7b3687c21d7ed1280acf0f` |
| `MCP_CREO_MechDog-0.110.0-seed-library.zip` | 672,553 | `52c336bb80b2079188e664ece19d764a6beca9317378eb233b90dec5fc6e5977` |
| `MCP_CREO_MechDog-0.110.0-seed-library.zip.sha256` | 108 | `1c99f605eb379b263fab74069889cf006ffa91154ed666580e7bdad051e3968a` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `d49ab2e8…32cb`（对应 `MCP_CREO_MechDog-0.110.0-source.zip`），种子包 sidecar 记录 `52c336bb…5977`（对应 `MCP_CREO_MechDog-0.110.0-seed-library.zip`）。Release 正文末尾只含两个 ZIP 的 64 位 SHA256，body 自证通过。

发布提交 `321becbd1efd60f5296be7bf3d9cee3d22e6e196` 上运行 `tools/test_unit.py`（单测报告 `run_id=d54b4378de6f430186e0d84c91e7f053`，源码指纹 `ec13adc3e54544ef7f62f693d1949dcab66155a81ef245878154ce485993f4c1`）共登记 6102 项，14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版在 `native/feature_state.cpp`、`native/mirror_draft_sweep.cpp`、`native/surface_loft.cpp`、`native/import_geometry.cpp` 完成 `FEAT-114`/`FEAT-098`/`FEAT-101`/`FEAT-094` 原生变更并重编 `creo_worker.exe`（SHA256 `c09f8ab4fcbb8c8285b7928f301374858e040b092815efc1b11d8a707481ff02`），loader 与注册路径未变。远端核对后 `tools/check_release_records.py --version 0.110.0 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.109.0

### v0.109.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.109.0

2026-12-24（Release 创建于 `2026-12-24T17:14:23Z` / 北京时间 `2026-12-25T01:14:23+08:00`，发布于 `2026-12-24T17:14:49Z`；核对时间 `2026-12-24T17:15:49Z` / `2026-12-25T01:15:49+08:00`）核对 GitHub Release（Release `496401373`，非草稿、非 Pre-release；附注标签 `v0.109.0` 的对象为 `22a0a3689c3813923b461020212e6a179979becb`，解引用为目标提交 `a492bd7d4f431c8ec0474f3f990cc39e52b2340f`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.109.0` 从远端逐个下载复核并退出码 0，输出 `v0.109.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.109.0-source.zip` | 5,979,653 | `600d55545a5a269fe62dc06486ffd062e65a1cabea48d736cbe7ff622308517a` |
| `MCP_CREO_MechDog-0.109.0-source.zip.sha256` | 102 | `9a5fcb9af2eadb427c42b64b82a4ec52c6d8aac196fd065c8cc7944dc895578d` |
| `MCP_CREO_MechDog-0.109.0-seed-library.zip` | 672,555 | `7a1f12570af241c1cf8932186fea98460a723b70bcdde9a7170ae3f92edc71b6` |
| `MCP_CREO_MechDog-0.109.0-seed-library.zip.sha256` | 108 | `d070393989950bfcd34bfdd157b9c836520e858228be10d304628724838974a8` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `600d5554…517a`（对应 `MCP_CREO_MechDog-0.109.0-source.zip`），种子包 sidecar 记录 `7a1f1257…71b6`（对应 `MCP_CREO_MechDog-0.109.0-seed-library.zip`）。Release 正文末尾只含两个 ZIP 的 64 位 SHA256，body 自证通过。

发布提交 `a492bd7d4f431c8ec0474f3f990cc39e52b2340f` 上运行 `tools/test_unit.py`（单测报告 `run_id=e11e1334682c47d3ab1d5a0a0191fce9`，源码指纹 `ec371e672fa0cbbbe41a41658b5fa3686398c33c2ba2380fe7e41c98b9caea6f`）共登记 6094 项，14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版在 `native/endpoint_weld.h`、`native/generic_sketch.cpp`、`native/ir_source_section.cpp`、`native/ir_source_export.cpp` 完成 `BUG-165` 与 `FEAT-235` 原生变更并重编 `creo_worker.exe`（SHA256 `71ce7819fba6e374d4656293139d717ede3c5ad5757956464e316d149ee281b7`），loader 与注册路径未变。远端核对后 `tools/check_release_records.py --version 0.109.0 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.108.0

### v0.108.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.108.0

2026-12-24（Release 创建于 `2026-12-24T14:35:21Z` / 北京时间 `2026-12-24T22:35:21+08:00`，发布于 `2026-12-24T14:35:41Z`；核对时间 `2026-12-24T14:36:35Z` / `2026-12-24T22:36:35+08:00`）核对 GitHub Release（Release `496227871`，非草稿、非 Pre-release；附注标签 `v0.108.0` 的对象为 `40ee34278dcd2d8d45d60b93b45a9e0930750ccf`，解引用为目标提交 `e5ac68c3a6bce7415343fdb9e57a693c5a8e9e70`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.108.0` 从远端逐个下载复核并退出码 0，输出 `v0.108.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.108.0-source.zip` | 5,941,437 | `761919b6d9c2fa8b4aefb02703a3bc2e1cde01da9a8f9a493ed5dd0a429580b7` |
| `MCP_CREO_MechDog-0.108.0-source.zip.sha256` | 102 | `94158871273b3059874e6a4f28d2f5f9097ed3adf7be97dceaa5439d0a719a28` |
| `MCP_CREO_MechDog-0.108.0-seed-library.zip` | 672,555 | `4192d47dd793801f7662d4e21864b8b180c8e1622d4f15831019dddc64fed4fd` |
| `MCP_CREO_MechDog-0.108.0-seed-library.zip.sha256` | 108 | `ee0fffd88dd6f9d8551cd84e1584417f4988d8e1ffc88bf949a1a7101956e73d` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `761919b6…80b7`（对应 `MCP_CREO_MechDog-0.108.0-source.zip`），种子包 sidecar 记录 `4192d47d…d4fd`（对应 `MCP_CREO_MechDog-0.108.0-seed-library.zip`）。Release 正文末尾只含两个 ZIP 的 64 位 SHA256，body 自证通过。

发布提交 `e5ac68c3a6bce7415343fdb9e57a693c5a8e9e70`（干净 worktree `dirty=false`）上运行 `tools/test_unit.py`（单测报告 `run_id=c6037e39685844ceab0a733cee0d544c`，源码指纹 `fa264eb9421fe1ce1c95387e06590d0b0e5b4be8f11e8478f7511c6851e9abed`）共登记 6072 项，22 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版在 `native/generic_refs.cpp`、`native/geometry_selectors.cpp`、`native/mirror_draft_sweep.cpp`、`native/preview.h` 完成 `BUG-350` 修复并重编 `creo_worker.exe`（SHA256 `a0d2bfa504c408bb5f04785f344cab6482c58b926e9a7346bb310a872f2bce43`），loader 与注册路径未变。远端核对后 `tools/check_release_records.py --version 0.108.0 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.107.0

### v0.107.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.107.0

2026-12-24（Release 创建于 `2026-12-24T12:14:41Z` / 北京时间 `2026-12-24T20:14:41+08:00`，发布于 `2026-12-24T12:14:57Z`；核对时间 `2026-12-24T12:15:05Z` / `2026-12-24T20:15:05+08:00`）核对 GitHub Release（Release `496071314`，非草稿、非 Pre-release；附注标签 `v0.107.0` 的对象为 `c102349bd79e0cf24497d0fdb2e9c0c8a6b24c43`，解引用为目标提交 `aa625399b891c5577ab01db58601068abdf29dc4`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.107.0` 从远端逐个下载复核并退出码 0，输出 `v0.107.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.107.0-source.zip` | 5,918,351 | `e9a2fa7e8d38376aa5ba7851b0202995f9778ae1029ab92e28432269eca0ca70` |
| `MCP_CREO_MechDog-0.107.0-source.zip.sha256` | 102 | `a63d699fc68d4e83b28e127ec3cc35baaf43ada454d1a6aa42fbafe3268cc0bb` |
| `MCP_CREO_MechDog-0.107.0-seed-library.zip` | 672,555 | `f20a97a137d4e461ab50d3821887426cf84f51fd5a76c02ccb383d5a4df1265a` |
| `MCP_CREO_MechDog-0.107.0-seed-library.zip.sha256` | 108 | `c7b03f55f23c837f8dd00c14490c6fdd4503d9320ca44a10aa96a03735f9a820` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `e9a2fa7e…ca70`（对应 `MCP_CREO_MechDog-0.107.0-source.zip`），种子包 sidecar 记录 `f20a97a1…265a`（对应 `MCP_CREO_MechDog-0.107.0-seed-library.zip`）。Release 正文末尾只含两个 ZIP 的 64 位 SHA256，body 自证通过。

发布提交 `aa625399b891c5577ab01db58601068abdf29dc4`（干净 worktree `dirty=false`）上运行 `tools/test_unit.py`（单测报告 `run_id=f62007b987a84818a86d7e60b05395e2`）共登记 6062 项，22 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；本版在 `native/generic_api.h`、`native/generic_refs.cpp`、`native/generic_run.cpp` 新增 5 行标签清理并重编 `creo_worker.exe`（SHA256 `8b08863f186c9a82ac90d8cc91dcf20674e32be56d212ef53715ac908ad384b7`），loader 与注册路径未变。远端核对后 `tools/check_release_records.py --version 0.107.0 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.106.1

### v0.106.1 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.106.1

2026-12-24（Release 创建于 `2026-12-24T06:19:05Z` / 北京时间 `2026-12-24T14:19:05+08:00`，发布于 `2026-12-24T06:19:30Z`；核对时间 `2026-12-24T06:19:41Z` / `2026-12-24T14:19:41+08:00`）核对 GitHub Release（Release `495709175`，非草稿、非 Pre-release；附注标签 `v0.106.1` 的对象为 `90e2ae808a8063dcab339a77fab3f04793eb40a0`，解引用为目标提交 `e48754897dbe8d859519c1f0e602e2f593157a79`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.106.1` 从远端逐个下载复核并退出码 0，输出 `v0.106.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.106.1-source.zip` | 5,876,477 | `b57463b95f7740121b978e659ef39f3781b3640c374d688cdfd27ec9d7799e54` |
| `MCP_CREO_MechDog-0.106.1-source.zip.sha256` | 102 | `28662c118ca784ba807c200b7c074b10c08c7deeec43e6a482b50cce0cf174d` |
| `MCP_CREO_MechDog-0.106.1-seed-library.zip` | 672,555 | `fac3fdd9f1a9b829d49f7be097c5f843fdab1c609c5b87bc6066b6d7e6be09f0` |
| `MCP_CREO_MechDog-0.106.1-seed-library.zip.sha256` | 108 | `ab78d4a0d62ca9f033c086bf80edb836c0668c0c4cb41fb9e8a7587511166813` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `b57463b9…9e54`（对应 `MCP_CREO_MechDog-0.106.1-source.zip`），种子包 sidecar 记录 `fac3fdd9…09f0`（对应 `MCP_CREO_MechDog-0.106.1-seed-library.zip`）。Release 正文末尾只含两个 ZIP 的 64 位 SHA256，body 自证通过。

发布提交 `e48754897dbe8d859519c1f0e602e2f593157a79`（干净 worktree `dirty=false`）上运行 `tools/test_unit.py`（单测报告 `run_id=da8aca6e0a634b81b81077ca40ed8758`，源码指纹 `596e8447810376f554e45c7ffc2e802c27ed1f4555a01c2a2103bee4229b521d`）共登记 6034 项，22 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；DEV-075 官方 `source.zip` 在全新临时目录（无 `.git`）独立 venv 解压全量单测登记 6034 项、24 项跳过，失败与错误均为 0（`run_id=4efee820818440859e0967187541c885`）；本版仅修改 `native/preview.h` 并重编 `creo_worker.exe`（SHA256 `cf3a158f488b241c004ee37a2a1bc560fda96f3d046f64b46da455d4d77e06f9`），loader 与注册路径未变。远端核对后 `tools/check_release_records.py --version 0.106.1 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.106.0

### v0.106.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.106.0

2026-12-24（Release 创建于 `2026-12-24T05:34:57Z` / 北京时间 `2026-12-24T13:34:57+08:00`，发布于 `2026-12-24T05:35:10Z`；核对时间 `2026-12-24T05:36:35Z` / `2026-12-24T13:36:35+08:00`）核对 GitHub Release（Release `495672253`，非草稿、非 Pre-release；附注标签 `v0.106.0` 的对象为 `0049d4c1b40326ab0694e31f31e661268ef341b8`，解引用为目标提交 `e8983c55381c47794e20c241f03b5ecffe6635a9`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.106.0` 从远端逐个下载复核并退出码 0，输出 `v0.106.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。说明：首版正文误含一个非附件的 64 位源码指纹串且缺 sidecar 摘要说明短语，已通过 `gh release edit` 仅修订正文后复跑门禁通过；四个冻结附件与 Tag 均未改动或重传。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.106.0-source.zip` | 5,868,956 | `b6e253c84e22a6af9ded363a41e3a03f4d476d5bccefff95b0141dab5bd2793f` |
| `MCP_CREO_MechDog-0.106.0-source.zip.sha256` | 102 | `8be64d6b6122a42b0c2261cc04b6cc337d7c0ea18772fa5e2241181f8c86ed94` |
| `MCP_CREO_MechDog-0.106.0-seed-library.zip` | 672,555 | `80bbe47e1889c84ba4f4e6e7bdad1f86e2ab467af4ed7ccf041fba9b77706e81` |
| `MCP_CREO_MechDog-0.106.0-seed-library.zip.sha256` | 108 | `a7bb0abde32700aa2652a7f74f8a699745be1a065ff9b81de21b18737ed27c73` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 记录 `b6e253c8…2793f`（对应 `MCP_CREO_MechDog-0.106.0-source.zip`），种子包 sidecar 记录 `80bbe47e…06e81`（对应 `MCP_CREO_MechDog-0.106.0-seed-library.zip`）。Release 正文已写明源码包摘要记录在同名 sidecar 中，body 自证通过。

发布提交 `e8983c55381c47794e20c241f03b5ecffe6635a9`（干净 worktree `dirty=false`）上运行 `tools/test_unit.py`（单测报告 `run_id=4612e7b0b43e4a17a2b545ecd037684c`，源码指纹 `ca922b22bccf8a87c3b07ada4b7d7082b95d03175f083a6a714488102c887f0e`）共登记 6041 项，14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；DEV-075 官方 `source.zip` 在全新临时目录（无 `.git`）独立 venv 解压全量单测登记 6041 项、17 项跳过，失败与错误均为 0（`run_id=6cb41596dd624612bc2c73ed1229125b`）；本版重编了 `creo_worker.exe` 并在本机 Creo 10 实机验证加厚独立体、周期样条、草图裁剪、按 id 镜像与 JPEG 基准轴隐藏/恢复，loader 与注册路径未变。远端核对后 `tools/check_release_records.py --version 0.106.0 --post-release` 通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.105.0

### v0.105.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.105.0

2026-12-24（发布时间 `2026-12-24T03:21:01Z` / 北京时间 `2026-12-24T11:21:01+08:00`，Release 创建于 `2026-12-24T03:20:41Z`；核对时间 `2026-12-24T03:22:33Z` / `2026-12-24T11:22:33+08:00`）核对 GitHub Release（Release `495566063`，非草稿、非 Pre-release；附注标签 `v0.105.0` 的对象为 `b692eef3dca32226243379945743c6d028b69e39`，解引用为目标提交 `9458110cf9ab360a0e1f0ef65de3ee5b7b8ff331`，与发布推送后、本回填提交前的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.105.0` 从远端逐个下载复核并退出码 0，输出 `v0.105.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.105.0-source.zip` | 5,832,536 | `705c5437bafd4a5629a7a06ad6ee3ae14fb16ce69b66acaf8bc73d2f6cc7ca51` |
| `MCP_CREO_MechDog-0.105.0-source.zip.sha256` | 102 | `9e70acaaac43396b511bab04a96284be511ccdcc616241b7518ad3f416be6de8` |
| `MCP_CREO_MechDog-0.105.0-seed-library.zip` | 672,555 | `c2c2c49ec9f25731318ba3c633fca7931cf5da4a9fe71ddda3661237d6f374e5` |
| `MCP_CREO_MechDog-0.105.0-seed-library.zip.sha256` | 108 | `dd402050c802e23d29043597a7996cd3f40547f7261ba46fa89122a8564489f2` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 内容为 `705c5437…7ca51  MCP_CREO_MechDog-0.105.0-source.zip`，种子包 sidecar 内容为 `c2c2c49e…374e5  MCP_CREO_MechDog-0.105.0-seed-library.zip`。Release 正文末尾「附件与 SHA256」只含两个 ZIP 的 64 位摘要，body 自证通过。

发布提交 `9458110cf9ab360a0e1f0ef65de3ee5b7b8ff331` 上运行 `tools/test_unit.py`（单测报告 `run_id=f3657c16e3b94c89bea374eaeebb1d5f`，源码指纹 `0588306becb4c3ddab0c341dada2f892dc37b594bb6e1f72cda54968c97fa891`）共登记 6022 项，22 项跳过，失败与错误均为 0，`dirty=false`；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；DEV-075 官方 `source.zip` 在全新临时目录独立 venv 解压全量单测登记 6022 项、24 项跳过（无 `.git` 环境），失败与错误均为 0（`run_id=42ca2dbf06ef42afa63f8798537e85f6`）；本版 `native/` 相对 `v0.104.0` 零变更，`creo_worker.exe` SHA256 沿用 `1d7379d5ab8a3c5ab06544dc5e1bc4a37cdd70b013d714915338e7b17ed878d5`。`tools/check_release_records.py --version 0.105.0 --post-release` 通过；不带 `--post-release` 的记录与单测报告绑定核对在打包门禁阶段（打包前与 `--source-zip`）已通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.104.0

### v0.104.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.104.0

2026-12-23（发布时间 `2026-12-23T14:26:35Z` / 北京时间 `2026-12-23T22:26:35+08:00`，Release 创建于 `2026-12-23T14:26:13Z`；核对时间 `2026-12-23T14:28:07Z` / `2026-12-23T22:28:07+08:00`）核对 GitHub Release（Release `494712001`，非草稿、非 Pre-release；附注标签 `v0.104.0` 的对象为 `70299679e7055c5dfbed1cf80c3e0aa4fa36b07e`，解引用为目标提交 `f1d171812f94840aeca6808a33b2d0b7c398496c`，与推送后的远端 `refs/heads/main` 一致）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.104.0` 从远端逐个下载复核并退出码 0，输出 `v0.104.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.104.0-source.zip` | 5,770,538 | `e6074a1a50ac5efcb1d02838765e3d9e69e178b78acb195d733f5f4db33aa908` |
| `MCP_CREO_MechDog-0.104.0-source.zip.sha256` | 102 | `a3d05dfcf5242cf1be9c765d7a34e5f0383b86632f5f35faacd54d030ef08713` |
| `MCP_CREO_MechDog-0.104.0-seed-library.zip` | 672,555 | `5293868b1e1df9a4a9453a153b0a82ca4749adbb56b33b33d3c74811e244f649` |
| `MCP_CREO_MechDog-0.104.0-seed-library.zip.sha256` | 108 | `9ce6dc9dd37fc3766db58fcab436b0789887b42ea950b08c979e91541d8ef92b` |

远端 API digest 与本地实算、两个 sidecar 文本内容三方一致；源码包 sidecar 内容为 `e6074a1a…aa908  MCP_CREO_MechDog-0.104.0-source.zip`，种子包 sidecar 内容为 `5293868b…4f649  MCP_CREO_MechDog-0.104.0-seed-library.zip`。Release 正文末尾「附件与 SHA256」只含两个 ZIP 的 64 位摘要，body 自证通过。

发布提交 `f1d171812f94840aeca6808a33b2d0b7c398496c` 上运行 `tools/test_unit.py`（单测报告 `run_id=25f0aec15af94521aa13a6521bdd7bb7`）共登记 5978 项，14 项跳过，失败与错误均为 0，`dirty=false`；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；DEV-075 官方 `source.zip` 在全新临时目录独立 venv 解压全量单测登记 5970 项（无 `.git` 环境多 10 项跳过），失败与错误均为 0（`run_id=d96ec41dee28403bbb22a69eba1f498b`）；本版 `creo_worker.exe` SHA256 为 `1d7379d5ab8a3c5ab06544dc5e1bc4a37cdd70b013d714915338e7b17ed878d5`。`tools/check_release_records.py --version 0.104.0` 与 `--post-release` 均通过。

本段在 `main` 上回填；冻结源码包内的同版本段保持打包时点快照，不回改，已发布 Tag 与四附件不重传、不移动。

## v0.103.0

### v0.103.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.103.0

2026-12-22（发布时间 `2026-12-22T10:01:09Z` / 北京时间 `2026-12-22T18:01:09+08:00`；核对时间 `2026-12-22T10:02:00Z` / `2026-12-22T18:02:00+08:00`）核对 GitHub Release（Release `492592126`，非草稿、非 Pre-release；附注标签 `v0.103.0` 解引用为目标提交 `647cd6eaeee427a00f43d7f44f83d1ba9b51cf4e`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.103.0` 从远端逐个下载复核并退出码 0，输出 `v0.103.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.103.0-source.zip` | 5,441,159 | `e85d1de453b84fb5f214f6cf1a86e95f3480f5ab2527cb632e4c435933b9125d` |
| `MCP_CREO_MechDog-0.103.0-source.zip.sha256` | 102 | `af8560c9ca6d8f9912d759dd12536ef26681bb281b9347dd5e275b635849a30d` |
| `MCP_CREO_MechDog-0.103.0-seed-library.zip` | 672,555 | `8a2c7a0200877187875fc1b9b5ad1231093d97bdc0f2cec781902b2caa96c902` |
| `MCP_CREO_MechDog-0.103.0-seed-library.zip.sha256` | 108 | `b6e0fb0d3392c05a9932ab297522eaaffd399b9394162c28c8ccf3691ea4c96e` |

发布提交 `647cd6eaeee427a00f43d7f44f83d1ba9b51cf4e` 上运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`（单测报告 `run_id=258bdd78af4047e9ada2d5a05cdb7828`）共登记 5879 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 实机 `tools/live_tests/test_v0103_hummingbird_feedback_live.py` 3/3 全项通过。`tools/check_release_records.py --version 0.103.0` 与 `--post-release` 均通过。

## v0.102.0

### v0.102.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.102.0

2026-12-22（发布时间 `2026-12-22T07:51:10Z` / 北京时间 `2026-12-22T15:51:10+08:00`；核对时间 `2026-12-22T07:52:00Z` / `2026-12-22T15:52:00+08:00`）核对 GitHub Release（Release `492435897`，非草稿、非 Pre-release；附注标签 `v0.102.0` 解引用为目标提交 `5f2c38e2d66d2fafb01c805d66e3032933a73e2d`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.102.0` 从远端逐个下载复核并退出码 0，输出 `v0.102.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.102.0-source.zip` | 5,415,878 | `a5503a257a92a1d06ee3ffe261b2fa02e94e321f2da4b1b2228125181a203322` |
| `MCP_CREO_MechDog-0.102.0-source.zip.sha256` | 102 | `cfc1d215aefd6c9ae318d841966417c81ef592d5e0145ce1d0664f4cb160aa3e` |
| `MCP_CREO_MechDog-0.102.0-seed-library.zip` | 672,554 | `670993db819e1d10499387555593d70399fb67d76f2ada2dcb686e120cd6dc48` |
| `MCP_CREO_MechDog-0.102.0-seed-library.zip.sha256` | 108 | `e6a772e3964abec9ab0fcaef3ae8e7d276aaeaf6c64bc8e429ddf478c1b28abe` |

发布提交 `5f2c38e2d66d2fafb01c805d66e3032933a73e2d` 上运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`（单测报告 `run_id=e23d9d6455a84b798d560ca9f1c3e206`）共登记 5868 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 实机 `tools/live_tests/test_v0102_claw_feedback_live.py` 3/3 全项通过。`tools/check_release_records.py --version 0.102.0` 与 `--post-release` 均通过。

## v0.101.0

### v0.101.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.101.0

2026-12-22（发布时间 `2026-12-22T03:52:59Z` / 北京时间 `2026-12-22T11:52:59+08:00`；核对时间 `2026-12-22T03:53:51Z` / `2026-12-22T11:53:51+08:00`）核对 GitHub Release（Release `492224839`，非草稿、非 Pre-release；附注标签 `v0.101.0` 解引用为目标提交 `8dfc920603dd00186fed0c1366b666abe635e21f`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.101.0` 从远端逐个下载复核并退出码 0，输出 `v0.101.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.101.0-source.zip` | 5,391,093 | `2c2799eb7fc3d14b426bc14d4c019b5ed2721e819e7ed79dc9cb7ed1a011ac08` |
| `MCP_CREO_MechDog-0.101.0-source.zip.sha256` | 102 | `dac0c89989b8e34bbb32ffb1e741365253d6f492f58b87ee2cd64ebe59a85121` |
| `MCP_CREO_MechDog-0.101.0-seed-library.zip` | 672,555 | `3b2435eff44bb2d47926762098adda1227ff67b9825a6c6edfcc890a23e9831d` |
| `MCP_CREO_MechDog-0.101.0-seed-library.zip.sha256` | 108 | `7202273dc7e2eb2c440bca18fe8959ddfbb1dff9b2ba2a9f2492ce9a1a98456b` |

发布提交 `8dfc920603dd00186fed0c1366b666abe635e21f` 上运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`（单测报告 `run_id=7de231ef438b477d84c1d082085c5966`）共登记 5861 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 实机 `tools/live_tests/test_v0101_track_feedback_live.py` 全项通过。`tools/check_release_records.py --version 0.101.0` 与 `--post-release` 均通过。

## v0.100.0

### v0.100.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.100.0

2026-12-22（发布时间 `2026-12-22T01:13:14Z` / 北京时间 `2026-12-22T09:13:14+08:00`；核对时间 `2026-12-22T01:13:59Z` / `2026-12-22T09:13:59+08:00`）核对 GitHub Release（Release `492094215`，非草稿、非 Pre-release；附注标签 `v0.100.0` 解引用为目标提交 `0af14616c93bbfde048f4208eba80de992fed83f`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.100.0` 从远端逐个下载复核并退出码 0，输出 `v0.100.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.100.0-source.zip` | 5,369,914 | `95a32ccf4094fc4b36c93635935bd83e76ebb4a78b063b1c67aea5aa90d5e579` |
| `MCP_CREO_MechDog-0.100.0-source.zip.sha256` | 102 | `73d1083b7117858240387a3d9fe0f8835379e8cab6e0341054e3deededd93354` |
| `MCP_CREO_MechDog-0.100.0-seed-library.zip` | 672,554 | `f3b7c30a02b0e5be9466f6b598080b3e6039a712b1184fefaed5d463bf5dea22` |
| `MCP_CREO_MechDog-0.100.0-seed-library.zip.sha256` | 108 | `7643b616b62ffcd3647b6edffdfd1a9fb0ed22e06b211ae3bf521372e1bc56a3` |

发布提交 `0af14616c93bbfde048f4208eba80de992fed83f` 上运行 `tools/dev_check.py --skip-unit` 与 `tools/test_unit.py`（单测报告 `run_id=8c570910186842c9b8f5fb660f467681`）共登记 5855 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 实机 `tools/live_tests/test_v0100_drone_feedback_live.py` 3/3 通过。`tools/check_release_records.py --version 0.100.0` 与 `--post-release` 均通过。

## v0.99.0

### v0.99.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.99.0

2026-12-21（发布时间 `2026-12-21T11:58:47Z` / 北京时间 `2026-12-21T19:58:47+08:00`；核对时间 `2026-12-21T12:00:01Z` / `2026-12-21T20:00:01+08:00`）核对 GitHub Release（Release `491140289`，非草稿、非 Pre-release；附注标签 `v0.99.0` 解引用为目标提交 `62a331685d3d6d227373c6afa4b84ff7ee7a9fdc`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.99.0` 从远端逐个下载复核并退出码 0，输出 `v0.99.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.99.0-source.zip` | 5,349,614 | `116d27961606755f4947f3c0d83dff5990dad2b2116e35fbfec1a751498a8b69` |
| `MCP_CREO_MechDog-0.99.0-source.zip.sha256` | 101 | `5fb6ae977c9b2870e24a195fe603823103b4d929c0e3ea4d89b3b220e03e47ce` |
| `MCP_CREO_MechDog-0.99.0-seed-library.zip` | 672,494 | `6c51ece8acaee4b60b26d70c0ef2fdb4e5e06e387a8fd47487619b81fb2cc67b` |
| `MCP_CREO_MechDog-0.99.0-seed-library.zip.sha256` | 107 | `f5de12ed21b86ae438d3958c1f9d93843b16df5d5605d5bf5888d608f592bf89` |

发布提交 `62a331685d3d6d227373c6afa4b84ff7ee7a9fdc` 上运行 `tools/dev_check.py` / `tools/test_unit.py`（单测报告 `run_id=b9b3d61b4c224168b19d1369335c3371`）共登记 5849 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 实机 `tools/live_tests/test_v099_rover_feedback_live.py` 3/3 通过。`tools/check_release_records.py --version 0.99.0` 与 `--post-release` 均通过。

## v0.98.0

### v0.99.0

### v0.99.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.99.0

2026-12-21（发布时间 `2026-12-21T11:58:47Z` / 北京时间 `2026-12-21T19:58:47+08:00`；核对时间 `2026-12-21T12:00:01Z` / `2026-12-21T20:00:01+08:00`）核对 GitHub Release（Release `491140289`，非草稿、非 Pre-release；附注标签 `v0.99.0` 解引用为目标提交 `62a331685d3d6d227373c6afa4b84ff7ee7a9fdc`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.99.0` 从远端逐个下载复核并退出码 0，输出 `v0.99.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.99.0-source.zip` | 5,349,614 | `116d27961606755f4947f3c0d83dff5990dad2b2116e35fbfec1a751498a8b69` |
| `MCP_CREO_MechDog-0.99.0-source.zip.sha256` | 101 | `5fb6ae977c9b2870e24a195fe603823103b4d929c0e3ea4d89b3b220e03e47ce` |
| `MCP_CREO_MechDog-0.99.0-seed-library.zip` | 672,494 | `6c51ece8acaee4b60b26d70c0ef2fdb4e5e06e387a8fd47487619b81fb2cc67b` |
| `MCP_CREO_MechDog-0.99.0-seed-library.zip.sha256` | 107 | `f5de12ed21b86ae438d3958c1f9d93843b16df5d5605d5bf5888d608f592bf89` |

发布提交 `62a331685d3d6d227373c6afa4b84ff7ee7a9fdc` 上运行 `tools/dev_check.py` / `tools/test_unit.py`（单测报告 `run_id=b9b3d61b4c224168b19d1369335c3371`）共登记 5849 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 实机 `tools/live_tests/test_v099_rover_feedback_live.py` 3/3 通过。`tools/check_release_records.py --version 0.99.0` 与 `--post-release` 均通过。

## v0.98.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.98.0

2026-12-21（发布时间 `2026-12-21T04:48:42Z` / 北京时间 `2026-12-21T12:48:42+08:00`；核对时间 `2026-12-21T04:49:10Z` / `2026-12-21T12:49:10+08:00`）核对 GitHub Release（Release `490716937`，非草稿、非 Pre-release；附注标签 `v0.98.0` 解引用为目标提交 `4113ce67cd385918ae66cbf37f3cf57f50ffbf6b`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.98.0` 从远端逐个下载复核并退出码 0，输出 `v0.98.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.98.0-source.zip` | 5,330,460 | `afc5eed4587c1a7c80c31d166e872b9d572a28d2617f7979ac806bc2f2c9db87` |
| `MCP_CREO_MechDog-0.98.0-source.zip.sha256` | 101 | `90140145430647b296b4867517629a5a87dae026a72406b0021245d4ec4c7f01` |
| `MCP_CREO_MechDog-0.98.0-seed-library.zip` | 672,494 | `22f9fb406f0b4f819fd4d1e651120ba3c9928524e744adb0c650ab2cf09ede53` |
| `MCP_CREO_MechDog-0.98.0-seed-library.zip.sha256` | 107 | `e8b8eba25174e51a3738a62ecd92763d60743f48bca4450fe8e260baecd04b45` |

发布提交 `4113ce67cd385918ae66cbf37f3cf57f50ffbf6b` 上运行 `tools/test_unit.py`（单测报告 `run_id=d2234f81bf484dfe9754cde41d731915`）共登记 5838 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 实机 `tools/live_tests/test_v098_gearpump_feedback_live.py` 2/2 通过。`tools/check_release_records.py --version 0.98.0` 与 `--post-release` 均通过。

## v0.97.0

### v0.97.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.97.0

2026-12-21（发布时间 `2026-12-21T03:42:16Z` / 北京时间 `2026-12-21T11:42:16+08:00`；核对时间 `2026-12-21T03:43:00Z` / `2026-12-21T11:43:00+08:00`）核对 GitHub Release（Release `490671315`，非草稿、非 Pre-release；附注标签 `v0.97.0` 解引用为目标提交 `12df4fc9595b2b865a85a2dade5003e4a3e29118`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.97.0` 从远端逐个下载复核并退出码 0，输出 `v0.97.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.97.0-source.zip` | 5,316,168 | `12958d1fa21d6752bafd430446bf2eae7bf535e5b279361505003ef857be8351` |
| `MCP_CREO_MechDog-0.97.0-source.zip.sha256` | 101 | `99e6bdb657f96753cf2a97902f0ba9a832ad19b83ecc1681f9a20bc4052ea981` |
| `MCP_CREO_MechDog-0.97.0-seed-library.zip` | 672,494 | `2c1503ff49a37735b20c130c9036b907b662a2138466012e378d664dc44f46fb` |
| `MCP_CREO_MechDog-0.97.0-seed-library.zip.sha256` | 107 | `5fa33fa481f05842882e4225b618dacb2fa7d56c36d6b2ad4b69330cacb7962e` |

发布提交 `12df4fc9595b2b865a85a2dade5003e4a3e29118` 上运行 `tools/dev_check.py --work-item DEV-142`（单测报告 `run_id=6df80d0446a74d3eb2f7a75ae283f9cd`）共登记 5829 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过；Creo 10 公开 MCP 黑盒 8/8（`run_id=a2992a`）通过。`tools/check_release_records.py --version 0.97.0` 与 `--post-release` 均通过。

## v0.96.1 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.96.1

2026-12-21（发布时间 `2026-12-21T02:18:10Z` / 北京时间 `2026-12-21T10:18:10+08:00`；核对时间 `2026-12-21T02:19:15Z` / `2026-12-21T10:19:15+08:00`）核对 GitHub Release（Release `490614096`，非草稿、非 Pre-release；附注标签 `v0.96.1` 解引用为目标提交 `0ad6a3513bee936e7c2eacb81ac5090b7067c696`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.96.1` 从远端逐个下载复核并退出码 0，输出 `v0.96.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.96.1-source.zip` | 5,989,195 | `342fb16baa4206c5f26bb1aebd9ba4cd9f2ff6eca05db751e94efe62f4d1b109` |
| `MCP_CREO_MechDog-0.96.1-source.zip.sha256` | 101 | `072fe76ed068cabd51637c1a60103739a030cde420535713e5806454149ef79e` |
| `MCP_CREO_MechDog-0.96.1-seed-library.zip` | 672,494 | `57f70cef4b69b7eaead4da46260a9a207bf3426ea22c9905d460bbc3ca049507` |
| `MCP_CREO_MechDog-0.96.1-seed-library.zip.sha256` | 107 | `86f959255db8b192ec1d77a26ff800bb61f8aee3ccf95d25896d16da6b6bfce8` |

发布提交 `0ad6a3513bee936e7c2eacb81ac5090b7067c696` 上运行 `tools/test_unit.py`（run_id `a4ec338534c64d8f82388dd53306da8b`）共登记 5827 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（4 个 golden 快照套件 + `tests.unit.test_feat113_query_index`）。`tools/check_release_records.py --version 0.96.1` 与 `--post-release` 均通过。

### v0.96.0 发布后核对

- Release: https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.96.0

2026-12-20（发布时间 `2026-12-20T15:20:43Z` / 北京时间 `2026-12-20T23:20:43+08:00`；核对时间 `2026-12-20T15:21:37Z` / `2026-12-20T23:21:37+08:00`）核对 GitHub Release（Release `490139029`，非草稿、非 Pre-release；附注标签 `v0.96.0` 解引用为目标提交 `e2af9dfb05e3f8ff75bcbb700540d296243272e3`）：四附件与 Release 正文均已通过 `tools/check_release_assets.py --tag v0.96.0` 从远端逐个下载复核并退出码 0，输出 `v0.96.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`。

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.96.0-source.zip` | 5,975,635 | `d326e0f80e65f54294079b0e87bdeaa55e1849c518ff21daae4ccf9ccabb76b5` |
| `MCP_CREO_MechDog-0.96.0-source.zip.sha256` | 101 | `3b153b47bde18be8896a453ab16629c60fb5db10e0d8ac7affa7ea2e79c98e84` |
| `MCP_CREO_MechDog-0.96.0-seed-library.zip` | 672,494 | `7468f212ed98b87c3b98bd3fb86c94048bf1bcb49a43bddb240517f84f319b89` |
| `MCP_CREO_MechDog-0.96.0-seed-library.zip.sha256` | 107 | `ee378374ea2a47702ad7c43cad88c37fde39efe1b30448c81404133adacb73b9` |

发布提交 `e2af9dfb05e3f8ff75bcbb700540d296243272e3` 上运行 `tools/test_unit.py`（run_id `f9db5468583f4991b50d159efb86c9ba`）共登记 5821 项，其中 14 项跳过，失败与错误均为 0；`CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟在 `tools/package.py` 内实跑通过（4 个 golden 快照套件 + `tests.unit.test_feat113_query_index`）。`tools/check_release_records.py --version 0.96.0` 与 `--post-release` 均通过。

#
