# FEAT-304 · DualSense V9.1 贯通式双色分壳与弧形嵌入

基线 `75ad739d89a9fb98a93e8216818c77a04d3203f0`，0.157.0。本地分支开发，未发布。

## 设计与验收锚点

- [V9.1 生成器](../../examples/ps5_dualsense/v91_parts.py) 保留 X=0、12 的相同截面，将 X=28、44、53 的下缘 Y 调至 −23.2、−21.8、−16 mm。握把前三级椭圆截面与两条空间导线一起更新。
- [通用助手](../../src/creo_mechdog/parting_helpers.py) 从同一条圆角轮廓生成向外、向内各 0.19 mm 的切除。白壳保留外侧，黑色内衬保留内侧。闭合线延至 Y=−66 mm，刀具从 Z=30 切至 −55 mm。电池托筋与底部接口跟随内衬。名义刀具间距不保证全线三维实测结果。
- 肩槽与键帽共用圆心，前后键分别退让 0.38、0.86 mm。触摸板沿用 12° 倾角，底角 R4.5、顶角 R2，沿法向扩槽，曲面刀修顶。灯条平面下移 0.4 mm，法向宽约 0.55 mm。
- [定向测试](../../tests/unit/test_feat304_v91_silhouette.py) 覆盖正反绕向、凹凸角、无效参数、同源分壳、分阶段计划、装配、间隙对和视图。操作顺序见[示例说明](../../examples/ps5_dualsense/README.md)，通用方法见[消费电子配方](../../src/creo_mechdog/recipes/consumer_electronics_product_assembly.md)。

## Creo 10 验收记录

- **状态**：已完成 Creo 10.0.0.0 实机闭环验收，随 `v0.159.0` 合入 `main` 发布归档（原开发分支 `codex/feat-303-ps5-v91-silhouette`；因 `v0.158.0` 已占用 `FEAT-303`，合入时顺延编号为 `FEAT-304`）。
- **运行时基线**：`0.157.0`（commit `75ad739d89a9fb98a93e8216818c77a04d3203f0`），Creo `10.0.0.0`（`release_numeric=42`），独立启动目录 `build/creo_session`，执行器 SHA-256 `71e79ed072822274bc1b8fe2853408c73af5ba69c9ad4b4b66161f21cc00e4a4`，`resident_panel` 回调 `ready`，通道空闲无阻塞弹窗。
- 原会话曾从主工作区启动，首次只读探测由 Creo 自动追加主目录下的 `trail.txt.137`。核对无当前模型、无残留 worker 后终止该会话，改由独立目录启动。后续记录全部位于独立工作树，未改写原日志或修改原登记文件。

### 实机迭代适配与止损记录（Round 1 → Round 3）

1. **母体圆角实测适配**：
   - 肩部筛选改用实测边长 `[23.25, 23.55] mm`；`R8.0` 预检提示最窄邻面宽 `4.716 mm`（作业 `c10ab68937f74585bfa1d050b876af28` 失败并回滚），降为 `R2.2`。
   - 握把根部变半径圆角在左右两侧再生失败（`ef683982624a4db3bea4b90f50648634`、`c522f738fda54b9bb7c4b2e4c1482b08` 已回滚），按止损规则切换为恒定 `R4.0`（实测边长 `[38.3, 38.6] mm`）通过重载。
   - 触摸板横向修顶刀样条求解漂移实测 `0.001425 mm`（作业 `791610f3ae144d2d9a3c26d454cc0236` 失败），仅对该刀设 `geometry_tolerance_mm=0.003`，分色缝与装配验收阈值不变。
2. **Round 1 → Round 2（`trial1/` → `trial2/`）**：
   - Round 1（`fit` `1f37d8ca87784dc69ee2b88177292ee2`）`ProFit` 0 干涉，但 A2 有 2 项未达标：`dpad_up`–`upper_shell` `0.0 mm`、`battery_pack`–`lower_shell` `4.494 mm`；且正视肩键仍偏厚三角。
   - Round 2 缩短 `dpad_up` 隐藏裙边（保留顶面凹碟与图标高度）、新增 `v91_battery_stop_ops()` 后置电池限位筋并将肩槽内缘改为上提弧线；`fit` `b962d615e23c4d5381a18c3704359807` 通过 `33/33 ok` + `ProFit` 0 干涉。
3. **Round 2 → Round 3（最终收口）**：
   - Round 2 截面探针测得 L1 突出量在 `x=-43.0/-41.0/-39.0/-36.6` 为 `4.2105 / 3.7156 / 3.2112 / 2.6673 mm`（两端越出 `3–4 mm` 目标带）。
   - Round 3 微调肩键与上下壳共形槽外弧并复验全链；实测左右对称 4 站突出量全部落入 `3–4 mm`：

| `\|X\|` (mm) | 肩键 `max_y` (mm) | 母体 `max_y` (mm) | Round 2 突出量 (mm) | Round 3 突出量 (mm) |
| ---: | ---: | ---: | ---: | ---: |
| `43.0` | `40.6300` | `36.9959` | `4.2105` | **`3.6341`** |
| `41.0` | `42.2228` | `38.7406` | `3.7156` | **`3.4822`** |
| `39.0` | `43.6640` | `40.1382` | `3.2112` | **`3.5258`** |
| `36.6` | `44.5980` | `41.4228` | `2.6673` | **`3.1751`** |

探针作业：`projection_l1_bumper` `a61ccee01fe4415b89a8075780518315`、`projection_r1_bumper` `d6e8fed2086c42929c0b4ba71446cdb4`。

### Round 3 终态模型、装配与导出追溯

- **26/26 零件校验**：全部 `healthy=true`、`single_material_solid=true`、`saved_file_reloaded_and_verified=true`、磁盘文件 SHA-256 一致，零件体积合计 **`189,843.63 mm³`**（与总装体积 `189,843.63 mm³` 一致）。
  - `upper_shell`：`768b6274e54f4dd48a8d049a5969b669`（rev 4，`39,361.27 mm³`，A1 10/10 命中 `c55c30f0402e42b2a6dc5a5955b03a2c`，前键法向槽 `7ae004f88823462f95211c1bece84674`）
  - `lower_shell`：`70131b4df54844e6a6992c8e075500ce`（rev 4，`79,836.14 mm³`，`c861dd181be24aa4b0f198b742309f9f`）
  - `black_inner_core`：`5e4a63f2ee944a80abc7f9f5aeaf51d8`（rev 3，`41,870.48 mm³`，`074608eb27264ccbba3e8ff90cd5725e`）
  - `l1_bumper` / `r1_bumper`：`8c340d6d5d334ee69f774d60e096f511` / `2ebb8ac69fa44d5c85daeb90a6bfd2fa`（各 `724.03 mm³`）
  - `l2_trigger` / `r2_trigger`：`3bbf7d1b097a4c59b71b1426de5eef48` / `2e9557a7784649f6bd0ea49fd3ff919f`（各 `1,172.29 mm³`）
  - `touchpad`：`e80d0fb830754790b9463be17b3cb8c1`（`7,502.52 mm³`）；`lightbar_l/r`：`5a98d788` / `6c1cc415`（各 `44.30 mm³`）
  - `dpad_up`：`e6fa3ae8dcd3481dad1bac34a2cbb4c4`（`95.74 mm³`）；`main_pcb`：`1f244d8c`（`5,627.61 mm³`）；`battery_pack`：`530a3c1c`（`4,782.48 mm³`）
- **总装 `ps5_v91_asm`**：`524b1cc0071e44c18b31f3910142bdac`（`asm0` `0805e33ec369450bb27fded57ea9cde0`、`asm1` `fc1d2274483f4a928df6689554104531`、`asm2` `2bb2c39d74fe42f09e1ff94623ca783d`）
- **`ProFit` 精确干涉与 A2 间隙**（`fit` `a549f9ed688547f9968b57925845dfc9`）：
  - `method="pro_fit_exact"`、`pro_fit_code=0`、`interference_count=0`、`total_interference_volume_mm3=0.0`
  - **33/33 `clear/ok`**（`black_inner_core`–`upper_shell` `0.3799 mm`、`black_inner_core`–`lower_shell` `0.3793 mm`、`l1/r1_bumper`–`upper_shell` `0.3799 mm`、`l2/r2_trigger`–`lower_shell` `0.8599 mm`、`dpad_up`–`upper_shell` `0.3000 mm`、`battery_pack`–`lower_shell` `3.0000 mm`）
- **STEP 导出**：`d7c5e2b3e9a44013bc6cecf8e396933e`，`build/ps5_v91/ps5_v91_asm.stp`（`2,892,457 B`，`MANIFOLD_SOLID_BREP` = `26`）。
- **6 视角 1920×1080 渲染与目视核验**（`build/ps5_v91/`，逐张与 `jobs/` 输出字节校验一致并人工高分目视复核）：
  - `iso.jpg`（`4fe163cc78724aa7baf7ef18fe0d9937`，`55,733 B`）
  - `front.jpg`（`74e9b7fb405744d5b6f4516c9ed959f8`，`62,936 B`）
  - `right.jpg`（`d1def4f37ca84d3c9042864921d2fa8f`，`54,037 B`）
  - `grip_shoulder.jpg`（`d9befaee5302464d99f208efa5820a96`，`66,244 B`）
  - `back.jpg`（`bf2399d61a9741acbb224db76a20fb77`，`53,940 B`）
  - `touchpad_chin.jpg`（`fa357f66befd4e2cbbc96cc58be8b822`，`90,735 B`）

### 目视评估与未测/留待后续范围

- **4 项 V9.1 视觉红线全部通过**：①正/轴测/背面图均清晰可见黑色内衬沿左右握把内侧一路贯通至末端，无破面穿模；②握把根部原“肉瘤”鼓包明显消平；③正视 L1/R1 呈贴合肩线的圆润弧形黑眉（突出 `3.18–3.63 mm`）；④触摸板底角 `R4.5 mm` 圆润、冰蓝灯条纤细内嵌。
- **诚实残留瑕疵与后续规划**：
  - `right.jpg` 可见扳机底边偏直、侧面水平→斜向分型接缝有折点；
  - `front.jpg` / `touchpad_chin.jpg` 摇杆周圈、扬声器孔与触摸板下缝仍可见轻微绿色 PCB 反光；
  - 动作键配色/图标、方向键大圆角、真 PS 剪影立体徽标、摇杆改矮与内部黑色遮光背板留待 **V9.2**；
  - 原生 `PRO_FEAT_SHELL` 抽壳与止口/卡扣留待 **V9.3**；
  - 未运行 Creo 9/12.4 跨版本复验；发布状态以 `v0.159.0` 发布记录为准。
