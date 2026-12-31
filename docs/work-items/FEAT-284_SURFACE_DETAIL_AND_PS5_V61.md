# FEAT-284 实体面投影、语义面光学着色与 DualSense V6.1

类型：功能
优先级：P1
状态：本地验证完成，独立本地分支
目标版本：未排期
来源与关联：[FEAT-283](FEAT-283_OBLIQUE_LOFT_AND_PS5_V6.md) · [能力地图](../CAPABILITY_MATRIX.md) · [V6.1 生成器](../../examples/ps5_dualsense/v61_parts.py)

## 问题与范围

此前投影目标只接受面组，局部上色需数字面号或覆盖整个特征。现在两个操作共用 [surface_selector](../reference/surface_and_quilt.md)，在模型锁内从当前修订的检查快照解析，确认唯一命中才写入执行请求。请求和作业记录保存原始条件、模型、修订与命中 ID。投影源可用单曲线草图标签。零件按面写色，重载后逐面比较最终 RGB 和六项光学值。保留原有面组投影与装配族表规则。

## 实机验收

Creo 10.0.0.0，基线 `origin/main@3c3202e6`（v0.145.0），分支 `codex/feat-284-surface-detail-ps5-v61`。独立目录内用 `python bridge.py build` 构建，复用校验一致的回调 DLL。运行时回执确认代码根、入口及 Python 均在独立工作树，启动时源码未漂移。以下写作业均按保存重载核验，只读检查和 JPEG 不推进修订。

### C1 与 C2

- 独立右肩键 `95ae6be4ee204bbe9cfb44fe36abc2c0` 增加草图 `9d97d29ead064d6ea9979e9c2d2dafa8`。XY 平面 Z=24 的线从 (42,32) 到 (42,43)，沿基准平面负法向投到 `b_surf_cut` 唯一类型 44 实体面。Creo 10 SDK 的 `ProDtmCrv.h` 记载了 `INTERSECT`，用源草图扫掠辅助面与所选 PRO_SURFACE 求交。作业 `88619e222b7c481b94881e98a1d02705` 回读 11.963093 mm，端点 (42,32,15.134294)、(42,43,10.883224) mm。辅助面保留为依赖，未加入最终总装。多面目标在提交前拒绝。
- 三角键建模 `dadaa7200e784f04999246a8ae193a9b`，着色 `527819f171384548b08d4f1dc4524ed7`。全件 satin (0.11,0.15,0.22)，再以 `sym_cut` 与局部 Z 平行法向选中刻槽底，赋 emissive (0.92,0.98,1.00)。四键分别 12、10、18、14 面，重载后各有两组 RGB，六项光学值和 RGB 最大绝对误差均为 0（容差 1e-6）。半径 500 mm 圆柱查询命中 0 面，仅限平面命中 8 面，两次都拒绝创建作业。

### C3 造型与装配

- 复用 V6 白壳、黑芯实体化结果的独立文件副本，领养 `f48de6ef1475422f9a1cc04d6739ee65`、`5c001e649c844a7a9b0fb521225ad41f`，未重新运行常驻放样。根部圆角 `884b20effc3a4624a6b67e915eef7e19` 按长度选中两条约 40.2783 mm 的凹边，R4.5 过渡补入 41.668 mm³。雕刻 `084adb746c3a439d91c00b525f93798b` 后 A1 `250a4f91da71436e945ade8678d41972` 的射线 10/10 命中，同一标架用于沉孔和键帽装配。沉孔作业 `03e668e151d24cadac8dcb824d46c2df`。
- 肩侧过渡试验中，单用长度窗口误选 4 条边，R4 单独倒圆又出现再生失败。改用长度 25.18–25.32 mm 的两条起始边并传播相切链，实测扩展至 6 条，按精确计数 6 做 R1.2 凸圆角。作业 `91e83f0b10864c34a198400b54d27825` 去除 3.841 mm³，保存重载成功。
- 每枚肩键 12 条边 R1.35，十字键顶缘 R0.45，胶囊键 R0.30。动作键回转截面与侧壁相切，冠顶 Z=1.90、图标底 Z=1.66 mm。首轮完整装配着色 `2c4c2a5e02de486a8f2aec9a2b8eb26e` 遮住了图标，特写 `b02d0b51a9584efc987089fac9a24a93` 未通过视觉验收，故采用分阶段装配。

### 23 件终态

每件检查 `healthy=true`、`single_material_solid=true`、`connected_lumps=1` 和 `saved_file_reloaded_and_verified=true`。

| 组件 | 最后写作业 | 体积 mm³ |
| --- | --- | ---: |
| white_shell | `91e83f0b10864c34a198400b54d27825` | 138639.915 |
| black_core | `fd0e3b4fc9dc4cfb87c93932624a02fc` | 93821.421 |
| l1_bumper | `e873c517053d47ad9b182a9525c3b812` | 2272.775 |
| r1_bumper | `cd42cbd1b5b34e61b5172335a3ed5111` | 2272.775 |
| l2_trigger | `83de9dbfb1644268ab274137e1cfade7` | 4308.387 |
| r2_trigger | `0604ab9d59cb4fe180ea9da193458670` | 4308.387 |
| touchpad | `961ea5b9b7d0415c8870cf15caa3dcdd` | 8688.768 |
| lightbar_l | `370f07ab231d4adfb4c0f6ea70d742f0` | 94.656 |
| lightbar_r | `c7efa2b0a5c04ced91f4eb2b77c112a9` | 94.656 |
| stick_l | `c8e82b29ec2c4ecaa3c05fd6d042fe8d` | 2812.151 |
| stick_r | `38ee927ef8a9460ba6863fb1af0bd605` | 2812.151 |
| btn_tri | `527819f171384548b08d4f1dc4524ed7` | 171.563 |
| btn_cir | `cc1616e98d1a41fca6e350875caa0519` | 170.903 |
| btn_crs | `9d3b59539b1140139508748b51727a58` | 171.373 |
| btn_sqr | `3a082820a7c7452a91bd935978a032fe` | 170.939 |
| dpad_up | `002f5e70eb32497a9364d4669502337b` | 58.577 |
| dpad_down | `7b376828f3d444799ecd27e90cec4d95` | 58.577 |
| dpad_left | `1c3b154e09b648ab8c2d11df566924f5` | 58.577 |
| dpad_right | `41302a84eb7644d39999f4828a166ce0` | 58.577 |
| btn_create | `51bacbeafc224319b9a5041cbf4b89a4` | 39.804 |
| btn_options | `d225a5ef710e48acbcc62cf67644d1da` | 39.804 |
| btn_ps | `6aed1fa55e4e4b5c8af1e7a120d6d024` | 132.400 |
| btn_mute | `875cf32aaede44108bd9600619f33b39` | 33.963 |

### 总装与五视图

- 模型 `ec1f21c18a8c4a529188b0ad64889ada`。先装 19 件 `dd839271fff04b4e897c35795f8e68a9`，完整族表着色 `eac2b25136e148bcbef769e180c3e44b`，最后装入四枚双色键 `738706724dd64551aaca620766b3e629`。三次均保存重载成功。
- A2 `7f8e8df6ed20450b8eab8a945714f351`，ProFit 精确干涉 0 对、0.0 mm³。实际接口为 `clearances`，24/24 项 `status="clear"` 且 `clearance_status="ok"`。前面十键 0.3000 mm，L1/R1 0.4000、L2/R2 0.5000、触摸板 1.3338、灯带对壳体 0.1953、灯带对触摸板 0.3117、摇杆 0.8000、PS/Mute 对黑芯 0.4000/0.3000、黑芯对白壳 0.4340 mm。
- A3 使用 `shaded_with_reflection`，1920×1080，逐张目视并核对 `view_restored=true`。JPEG 在本地 `build/ps5_v61/`，不入 Git。

| 文件 | 作业 | 目视结果 |
| --- | --- | --- |
| iso.jpg | `fabef11bff944855b4642e5c5a74609e` | 全机轴测，双握把完整入镜，根部内侧可见圆滑过渡带，末端仍有短阴影。 |
| front.jpg | `c6d97971e8844bd29ffb135ccec5dc95` | 正视，四键按上三角、右圆、下叉、左方排列，十字键和灯带位置正常。 |
| right.jpg | `e2f6912081b84c9d9dc32a8bc56341f2` | 右视，上下肩键边角均有弧形高光，握把靠肩键侧仍可见一段明暗分界。 |
| icons.jpg | `a761d009b6fd411384ac4457d3c77f1f` | 动作键特写，深蓝色键帽的白色浅刻线条清楚，圆环在高倍率下可见显示分段。 |
| grip_shoulder.jpg | `b135dadf025047518fb1b2f9c37abec4` | 根部和肩键特写，内凹长边过渡带和肩键圆边可辨，未见破面、浮空或错位。 |

## 门禁与未测范围

- 总装建模 worker SHA-256 为 `4E4F48AB547EE2FCB636AD7982B1B8F8AB7A2FF5CBF568A907A402309C487431`。收紧数字曲线源的单段检查后，最终 worker SHA-256 为 `B37B8E7EEF1D9837B8B1B9AD13D3931E01BA7D976A05F6CE9D55327AC96948A7`，独立工具 `creo_project_curve` 复测 `522831ba4c854e5b9ba94033251b983c`，`creo_recolor_part` 复测 `a2f3006fb34744ab9eaefed2c5bc4a92`。全工具配置下 FEAT-284、投影、V6、FEAT-281、装配调色和引用契约共 59 项定向测试通过。运行 `python tools/dev_check.py --skip-unit --skip-offline`，Ruff 与 clang-format 零新增。文档链接、台账计数、文档漂移三个脚本均通过。
- 未跑全量单测、跨版本、曲面 G2 连续性或生产公差验证。投影只开放单面单分支，方向平行源草图法向。面级双色不代表真实发光仿真。未更改版本、合入主干、推送或发布。
