# FEAT-306 · DualSense V9.2 中近景产品质感精修与矢量徽标/防漏光助手

基线 `ed3b06eb80e83fb30767cdf9ea8362024e43577c`（`v0.160.0`）。已合并至 `main` 并随 `v0.161.0` 发布归档（原始实机开发与 7 视角渲染归档于独立工作树 `D:/my/mcp-worktrees/feat-306-ps5-v92` / 分支 `codex/feat-306-ps5-v92-realism`）。

## 交付范围（严格纯 Python + 配方 + 单测 + 文档）

- **通用助手 [emblem_helpers.py](../../src/creo_mechdog/emblem_helpers.py)**（零硬编码拓扑 ID，严格 Fail-Closed）：
  - `vector_emblem_loops_entities`：多闭合轮廓 2D 矢量徽标/细线图标构建（支持多岛/带孔，封闭/零面积/短边/自交/跨环相交拦截，可选顶点圆角化）；
  - `staggered_micro_hole_array_entities`：居中错排扬声器/散热微孔阵（如 5+4 错排），含两两孔壁最小厚度 `min_web_mm` 拦截；
  - `light_blocker_baffle_ops`：内部防漏光遮挡板生成（圆角外轮廓 + 互斥圆形/多边形避让孔位）。
- **工程配方**：[consumer_electronics_product_assembly.md](../../src/creo_mechdog/recipes/consumer_electronics_product_assembly.md) 新增第 7 节（珠光白缎面细线双色键帽避坑 `gloss` 变暗、多轮廓矢量徽标 `kind="feature"` 分色、错排微孔阵与防漏光背板）。
- **V9.2 生成器 [v92_parts.py](../../examples/ps5_dualsense/v92_parts.py)**（保留 V6–V9.1 生成器零改动，完整继承 V9.1 流线主壳、贯通黑白分色、弧形肩键与圆角触摸板大形）：
  1. 右侧动作键 `△○×□`：回归真机珠光白缎面（`rgb=[0.94, 0.955, 0.98]`，`material="satin"`）+ 收细深冷灰哑光图标（`1.12 / 0.86` 质心缩放、`×` 臂宽收细、`○` 48 边高密圆环，`rgb=[0.20, 0.22, 0.26]`，`material="matte"`）。
  2. 左侧方向键 `▲▼◄►`：`rounded_polygon_entities` 全周圆角盾形（外尾角 `R1.25`、肩角 `R0.90`、内尖角 `R0.80`）+ `upper_shell` 同心 `+0.30 mm` 圆角异形孔 + 顶缘 `expected_count=10` 圆角，保留 `dpad_up` 隐藏裙边缩短修复（`z_base=-1.8, depth=3.45`），并统一为珠光白缎面 + 深灰图标。
  3. 中控区精细化：`btn_ps` 改为 4 环立体 3D PS 单色剪影徽标（`ps_emblem_add`，缎面银灰 `rgb=[0.84, 0.87, 0.92]` 对比钢琴黑本体）；`btn_mute` 改为清晰可见深灰缎面细长胶囊（`rgb=[0.30, 0.33, 0.38]`），正下方新增浅刻指示灯槽 `chin_mled_cut`；`black_inner_core` 扬声器升级为 **5+4 居中错排清晰黑孔**（`Ø1.16 mm`，行距 `2.2 mm`，列距 `2.55 mm`）。
  4. 摇杆 `stick_l` / `stick_r`：总高由 V9.1 `28.225 mm` 压低至实测 **`24.831 mm`**（降低 **`3.394 mm`**），短杆加粗至 `R=3.75..3.85 mm`，帽缘升级为阶梯双弧唇防滑环 + 中心凹碟。
  5. 第 27 件内部哑光黑防漏光背板 `light_blocker`（`Z ∈ [5.15, 5.90] mm`，厚 `0.75 mm`，`4× Ø6.20 mm` 螺柱避让孔，配合 `black_inner_core` `core_cavity` 顶面抬升至 `Z=6.20 mm`），彻底遮挡正面/特写所有缝隙与扬声器孔底部绿色 PCB 反光。
  6. 附带顺手低风险优化：`l2_trigger` / `r2_trigger` 底边微加 Bézier 弧形修剪（最低点 `Z=-10.955 mm`）。
- **离线单测**：[test_feat306_v92_realism.py](../../tests/unit/test_feat306_v92_realism.py)（14 项，连同 V9.1 `test_feat304_v91_silhouette.py` 共 **24/24** 通过）。

## Creo 10.0.0.0 实机闭环与迭代记录

- **运行时基线**：`v0.160.0`（commit `ed3b06eb`），Creo `10.0.0.0`（`release_numeric=42`），独立工作目录 `build/creo_session`，worktree 增量编译 `build/creo_worker.exe` SHA-256 `d97ef0372c980684096eec75824806bf6b80a93a9000854f427a86a2a631e7af`（主工作区执行器 `161576f1949125f1e5db0a861857905879facef8c7ee9838d66a339ea12fd5a7` 未改动），回调 `ready`，通道空闲无阻塞弹窗。
- **失败与止损记录**：
  1. `master0`（`f34e001471b1437db9c61b10c1941536`）：worktree 自动构建的常驻回调为 `protocol 3 / loader ABI 1`，`resident_panel` 放样提示 `PANEL_DEPLOYMENT_REQUIRED`（需 `protocol 4 / ABI 2`），零特征创建。按任务授权的只读复用提速路径，只读复制 V9.1 已校验的 5 阶段母体 `v91_master_probe_015200.prt.1` 至 V9.2 worktree 增量派生 `upper_shell`、`black_inner_core`，并经 `creo_adopt_file` 接管 10 件未变 V9.1 零件（`u_app_068400` / `25b256d0edb14b72888fd4019782bc32`，全部 `adoption_verified` 且磁盘 SHA-256 校验通过）；其余 **15 件新建/修改零件全部从零直建**。
  2. **Round 1 → Round 2 视觉迭代**：Round 1 全 27 件通过 `ProFit` 0 干涉 + 38/38 间隙 + 27 BREP STEP（`3,071,351 B`），但高分目视发现 `"gloss"` 预设（`ambient=0.22, diffuse=0.48`）将珠光白键帽压暗成中灰。尝试自定义光学字典 `highlight_color=[1,1,1]`（`btn_tri1` `de7e6b9f36094a01a71970012ae358d3` 触发 `recolor_part readback exceeded tolerance` 回滚），随即切换回 V9.1 实机验证的 `"satin"` 预设（`rgb=[0.94, 0.955, 0.98]` + 图标 `rgb=[0.20, 0.22, 0.26]`），重建全部 8 枚双色键帽并重装重验，Round 2 一次通过。

### Round 2 终态 27 件校验、总装与导出追溯

- **27/27 零件校验**：全部 `healthy=true`、`single_material_solid=true`、磁盘 `.prt` SHA-256 与 `model.json` 一致，零件体积合计 **`190,168.50 mm³`**（与总装体积 **`190,168.50 mm³`** 一致）。其中 17 件在 V9.2 worktree 内直建/派生完成 `saved_file_reloaded_and_verified=true`，10 件未变 V9.1 零件经 `creo_adopt_file` 完成 `adoption_verified`。

| 零件 | `model_id` | 关键 `job_id` | 来源 | 体积 (`mm³`) | Z 区间 (`mm`) | SHA-256 前 12 |
| --- | --- | --- | --- | ---: | --- | --- |
| `upper_shell` | `d6bd30d7727f421aae04c618ab5b276b` | `2d6edf0a475c464094e5a88ac0c02ef2` | V9.1 母体派生 + V9.2 圆角键槽 | `39,362.91` | `[-33.128, 18.935]` | `96bc732123d2` |
| `lower_shell` | `cf8d35d052a94fa99dc4fe857e80ec9a` | `25b256d0edb14b72888fd4019782bc32` | V9.1 只读接管 | `79,836.14` | `[-41.036, 0.850]` | `1c5e363da2fe` |
| `black_inner_core` | `6cedf2d648e74e129ddabea2c769c51a` | `ee565ca12d1749fbb1d8981eb31974c7` | V9.1 母体派生 + 5+4 孔/灯槽 | `39,753.61` | `[-39.957, 18.713]` | `6fb0f46995e6` |
| `light_blocker` | `09310c74603c4ee48b925c27a6cf0274` | `41bd287ea88f43e79262539d0aa3b3f2` | V9.2 新建（#27） | `2,536.01` | `[5.150, 5.900]` | `93fb245fcf9c` |
| `main_pcb` | `4efd690771af4484bf9131d0aa4d16b7` | `25b256d0edb14b72888fd4019782bc32` | V9.1 只读接管 | `5,627.61` | `[0.200, 4.800]` | `923caea3006b` |
| `battery_pack` | `c27b891736184143b01762868d1a0011` | `25b256d0edb14b72888fd4019782bc32` | V9.1 只读接管 | `4,782.48` | `[-6.600, -0.800]` | `a26adf5d88da` |
| `touchpad` | `66eb1d5ce4e44e3bab996d046bbd1d7c` | `25b256d0edb14b72888fd4019782bc32` | V9.1 只读接管 | `7,502.52` | `[9.086, 19.489]` | `545c441dc575` |
| `lightbar_l` / `r` | `c28f6539...` / `17f932d1...` | `25b256d0edb14b72888fd4019782bc32` | V9.1 只读接管 | `44.30` ×2 | `[10.017, 18.303]` | `3aae9fa22fb5` / `fd0ff6b902cc` |
| `l1_bumper` / `r1_bumper` | `ede3ae52...` / `a5c49fa3...` | `25b256d0edb14b72888fd4019782bc32` | V9.1 只读接管 | `724.03` ×2 | `[3.600, 12.074]` | `4fd5bb4e059e` / `541bccb2fda9` |
| `l2_trigger` / `r2_trigger` | `01ebc5c1...` / `7a64c04c...` | `6ad90095...` / `c407383e...` | V9.2 弧形底边修剪 | `1,109.17` / `1,109.16` | `[-10.955, 2.800]` | `a4319fe27d71` / `578a0ae7f4a8` |
| `stick_l` / `stick_r` | `bf96dedf...` / `1af97186...` | `86621e95...` / `4be8d300...` | V9.2 改矮双弧唇 | `2,826.25` ×2 | `[7.500, 24.831]` | `7978914dae73` / `53f8fd6df18a` |
| `btn_tri` / `cir` / `crs` / `sqr` | `cca24bc5` / `14189bb4` / `0e3f7e12` / `776d6944` | `1c0ab6d3` / `027a95d0` / `30d838bd` / `6ece2712` | V9.2 珠光白细线图标 | `171.86/171.43/171.73/171.45` | `[-3.750, 1.900]` | `4e021940` / `8bcd08f0` / `43ab4f20` / `68fbda84` |
| `dpad_up` / `down` / `left` / `right` | `04e543a9` / `d16774e0` / `47d417c3` / `e0259d11` | `7ba47e30` / `5051b20f` / `656b0082` / `5ce49f4f` | V9.2 全周大圆角盾形 | `95.71` / `107.64` ×3 | `[-1.8/-2.2, 1.650]` | `389fe84f` / `384893d9` / `070f3f6c` / `77774f82` |
| `btn_create` / `options` | `a93fcfe3...` / `4f0964e3...` | `25b256d0edb14b72888fd4019782bc32` | V9.1 只读接管 | `39.80` ×2 | `[-2.500, 1.350]` | `77ec22fd53f6` / `432eb51e1440` |
| `btn_ps` | `3a43d5998e4d4df78ee68681155a2254` | `d1ad63fec7a54963b3940bd7e971ccce` | V9.2 4 环立体 PS 徽标 | `144.17` | `[11.200, 16.320]` | `c5463904254b` |
| `btn_mute` | `2f453219aad44644a4e0ab72f0cbb059` | `17065fdc7c624dd7b42b1340652c21b5` | V9.2 深灰缎面胶囊 | `30.85` | `[11.200, 15.200]` | `f48fd680c0c6` |

- **A1 法向求值**：`9d3077ea3a864921a9c0aa4420049fc0`（`10/10` 命中）。
- **总装 `ps5_v92_asm`**：`35a6785fad8242518b70b23988f72de8`（`asm0` `95badb39734246f6a374d7711f932cd2`、`asm1` `ba0ecc3411f44009bc73c630bfb07126`、`asm2` `789dba43616b455498d7fe622fc624f5`）。
- **`ProFit` 精确干涉与 A2 间隙**（`4b62e3aed68e4de89f71252198201dd6`）：
  - `method="pro_fit_exact"`、`pro_fit_code=0`、`interference_count=0`、`total_interference_volume_mm3=0.0`；
  - **38/38 `clear/ok`**，新增 `light_blocker` 5 对间隙：`main_pcb` `0.3500 mm`、`black_inner_core` `0.3000 mm`、`upper_shell` `0.4000 mm`、`stick_l` / `stick_r` `1.6000 mm`；其余 `dpad_up/down/left/right` 与 `btn_tri/cir/crs/sqr` 对 `upper_shell` `0.2998–0.3000 mm`、`stick_l/r` 对 `black_inner_core` `0.8500 mm`、`btn_ps/btn_mute` 对 `black_inner_core` `0.3000 mm`、`black_inner_core` 对 `upper_shell`/`lower_shell` `0.3799/0.3793 mm`、`main_pcb` 对 `black_inner_core` `0.6000 mm`。
- **STEP 导出**：`1f97b99242bb40348f3b7c8cd060f014`，`build/ps5_v92/ps5_v92_asm.stp`（**`3,071,370 B`**，`MANIFOLD_SOLID_BREP` == **`27`**）。
- **7 视角 1920×1080 渲染**（`build/ps5_v92/`，逐张与 `jobs/` 输出字节一致并人工高分目视复核）：
  - `iso.jpg`（`95002126acd44eb4b033eabf092fc20d`，`59,102 B`）
  - `front.jpg`（`b26a210e01964ae7bbef80a46ce705db`，`67,389 B`）
  - `right.jpg`（`e0621601d9ec4132b680a4107436c509`，`56,628 B`）
  - `back.jpg`（`6255cdb714214405835c1d046cb0d808`，`57,302 B`）
  - `touchpad_chin.jpg`（`c2c59844c98d4a54bf3da5ef40e95656`，`93,276 B`）
  - `icons.jpg`（`383d1a0406964defb8f3839ec745dfd1`，`78,106 B`）
  - `dpad_closeup.jpg`（`3c6e2d41b0454460859a6382b044826e`，`73,692 B`）

## 5 条 V9.2 视觉红线核查与残留瑕疵

1. **`icons.jpg` & `front.jpg`**：✅ 四枚动作键呈珠光白缎面质感，纤细深冷灰 `△○×□` 图标线条均匀清晰，`○` 无多边形折面。
2. **`dpad_closeup.jpg`**：✅ 四枚方向键外轮廓与同心异形槽均呈柔和圆角盾形，无硬切面多边形感，且与右侧动作键统一为白色系。
3. **`touchpad_chin.jpg` & `front.jpg`**：✅ `btn_ps` 立体 PS 单色徽标（立式 `P` 带内孔 + 横展 `S` 双翼）清晰可辨；深灰缎面 `btn_mute` 清晰可见；5+4 居中错排黑色扬声器孔肉眼清晰。
4. **`touchpad_chin.jpg` / `icons.jpg` / `dpad_closeup.jpg`**：✅ 所有正面按键周圈、方向键孔、摇杆碗边、触摸板下缝与扬声器孔内均彻底消除暗绿色 PCB 反光。
5. **`right.jpg` & `iso.jpg`**：✅ 摇杆高度压低 `3.394 mm`（帽顶 `24.831 mm`），双弧唇防滑环紧凑自然；扳机底边呈现柔和弧度；V9.1 贯通握把黑白分色、弧形肩键与圆角触摸板完好无回退。

**诚实残留瑕疵与未测范围**：
- `right.jpg` 侧视水平→斜向 `0.30 mm` 分壳接缝折点仍沿用 V9.1 阶梯分型线，且该接缝内与 `back.jpg` 下腹弧边极细 1px 处仍隐约可见极微弱绿边反光（`main_pcb` 外沿）；
- `touchpad_chin.jpg` 中 `chin_mled_cut` 静音指示灯浅槽因切在纯钢琴黑面板内，反光下对比度较弱；
- Creo 实时 Phong 着色不模拟亚克力次表面折射，键帽为珠光白缎面外观而非真实透明折射水晶；
- 本轮未测 `protocol 4 / ABI 2` 常驻回调从零重建母体（直接只读复用 V9.1 已校验母体）；未跑 Creo 9/12.4 跨版本复验；原生 `PRO_FEAT_SHELL` 抽壳与止口/卡扣留待 **V9.3**。
