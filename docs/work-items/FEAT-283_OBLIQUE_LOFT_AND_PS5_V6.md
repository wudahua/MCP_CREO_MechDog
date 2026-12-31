# FEAT-283：斜截面非平行放样等参预处理、消费电子分壳配方与 PS5 DualSense V6 实机重做

类型：功能
优先级：P1
状态：待合入发版（独立分支实机验收通过）
目标版本：0.145.0（未改 `version.py`，留待合入发版统一推进）
来源与关联：承接 [FEAT-282](FEAT-282_SURFACE_EVAL_CLEARANCE_AND_FOCUS.md)（`v0.144.0` A1 曲面法向求值 / A2 配对间隙防浮空 / A3 局部聚焦特写）与 [FEAT-281](FEAT-281_MATERIAL_FINISH_AND_PS5_V5.md)（光学材质与 `shaded_with_reflection`）；属于 PS5 V6 双轨演进方案 2 · 阶段 B。

## 问题与目标

1. V5/V5.2 沿平行 `YZ` 平面硬挤出整个半壳并在握把末端接小半径回转球帽，导致握把呈“尖角小球”观感；肩键 `L1/R1/L2/R2` 为方硬矩形轮廓；触摸板观感偏“平板浮盖”。
2. 沿 3D 空间脊线在非平行斜基准面上执行多截面 `surface_loft` 时，缺乏通用的离线等参重采样（统一 16/20 点弧长采样 + 统一绕向 + 3D 起点对齐防扭转）辅助，以及面向消费电子的分面与刀具切齐工程配方。

## 范围与交付

- [x] **B1 离线等参防扭转预处理（[section_rebuild.py](../../src/creo_mechdog/section_rebuild.py)）**：提供 `make_oblique_frame`、`validate_oblique_frame_sequence`、`normalize_section_winding`、`resample_closed_section_arc_length`、`align_oblique_sections_3d`、`split_section_for_panel_loft` 与 `periodic_bspline_from_rebuilt_section`，对退化零面积、自交多边形、重合帧与法向翻转（≥90°）严格 Fail-Closed 拒绝；补齐离线单测 [test_section_rebuild.py](../../tests/unit/test_section_rebuild.py)。
- [x] **B1 通用工程配方沉淀（[consumer_electronics_product_assembly.md](../../src/creo_mechdog/recipes/consumer_electronics_product_assembly.md)）**：新增第 3 节固化 4 条经 Creo 10 实机验证的消费电子造型规范：① 拆面不硬挤（中央机身与斜向握把分域构面）；② 等参 16–20 点统一采样 + 双 3D `curve_from_points` 侧导轨锁边防 `quilt_merge` 缝隙与放样扭转；③ 基准刀面 + 完全穿透 `solidify(mode="cut")` 切齐弧面肩键与接口；④ 放大 12° 倾斜实体刀具切出 `0.5–1.0 mm` 嵌入式灯带沉槽。
- [x] **PS5 DualSense V6 23 件实机重做（[v6_parts.py](../../examples/ps5_dualsense/v6_parts.py)）**：右半模 `X >= 0` 分域构面（中央机身 + 沿 `reference_geometry.json` `P0→P1→P2→P2b→P3` 非平行斜截面 20 点等参对齐握把与饱满收口端盖）+ 镜像合并；弧面肩键 `L1/R1/L2/R2` 走刀面 `solidify(mode="cut")` 切齐；12° 放大沉槽内嵌双冰蓝 `emissive` 光条与平齐触摸板；内凹唇边摇杆腔 + 360° 回转摇杆；PS 键双轮廓、Mute 胶囊、完全穿透顶部 USB-C / 底部充电与耳机口 / 2×5 扬声器微孔；零硬编码整数 `edge_id`/`quilt_id`。补齐离线单测 [test_ps5_v6.py](../../tests/unit/test_ps5_v6.py)。

## 实机验收与完整证据（Creo 10.0.0.0，release_numeric=42）

- **工作树与源码基线**：独立 worktree `D:\my\mcp-worktrees\feat-283-oblique-loft-ps5-v6`，分支 `codex/feat-283-oblique-loft-ps5-v6`，基线 `origin/main`（`3154ab39`，`v0.144.0`）；未改动主检出、常驻回调 DLL、客户端配置与 `version.py`。
- **原生执行器**：独立 worktree 内构建 `build/creo_worker.exe`，`worker_sha256 = 1FB8FBDD406E1956DC17761269208F39FD8630C4E3FE911EC7D2501054D43614`。
- **斜向非平行放样与中缝 G1/G2 / 曲率体检**：
  - 白壳右半模中央机身 + 5 站斜截面 20 点等参对齐握把（双 3D `curve_from_points` 侧导轨）：`5babc36337d74fa793e3240313dff3b0` → 镜像合并 `2cd9043cd6594a3baec1f37ddf7e750e` → 实体化 `cdddbb6de4b24a89a141c40256e73c31`（`292,130.49 mm³`，`single_material_solid=true`，质心 `X=0.0`）。
  - 黑芯同构内缩 1.5 mm：`42a3f075ae264d03855007bce9c7a83f` → 镜像合并 `ba8a79d134da41c4b9d2a9627632670e` → 实体化 `58a4647c24a44a68ae11a65ce64df818`（`249,765.50 mm³`，`single_material_solid=true`，质心 `X=0.0`）。
  - 中缝 `seam_plane`（`X=0`）检查作业 `047caf015d3b4da797655278baa44fef`（模型 `4ee994be29704b3699fa09f77e1f2da5`）：`evaluated_samples=33`、`max_gap_mm=0.0`、`max_normal_angle_deg=1.207e-6°`、`angle_failures=0`；右半模 6 面曲率体检作业 `268fc10cb88846b2864bb9be7298bec8`（`wall_thickness_mm=2.2`、`pull_direction=[0,0,1]`）全部完成。
- **独立 worktree 内 23 件终态与 A1 曲面法向标架**：
  - 白壳领养 `2e6afdadf997432b9f62570ce7b67e6b` → 双色/灯带沉槽/内凹摇杆腔雕刻 `e6c999131a40452389635394d171f6ba` → **A1 曲面法向求值 `a900db49d281473eb95794f1ea264648`**（10/10 命中）→ 10 枚倾斜沉孔 `941582f66a244f23af88492fe9e38de7`（终态 `138,597.08 mm³`）。
  - 黑芯领养 `187fe3b856ee474eba9ef549e065fe35` → 避让/PS 与 Mute 沉槽/全穿透 USB-C、底口与扬声器微孔 `d48b21573be64f3692d20be3f1f1d76c`（终态 `93,821.42 mm³`）。
  - 其余 21 件独立实体作业：`l1_bumper` (`6d9f9e9f`, `2,329.31 mm³`)、`r1_bumper` (`e097b6e7`, `2,329.31 mm³`)、`l2_trigger` (`e7cf1aa6`, `4,370.75 mm³`)、`r2_trigger` (`01850207`, `4,370.75 mm³`)、`touchpad` (`cbc2272c`, `8,688.77 mm³`)、`lightbar_l` (`b392600f`, `94.66 mm³`)、`lightbar_r` (`beef0523`, `94.66 mm³`)、`stick_l` (`236901bc`, `2,812.15 mm³`)、`stick_r` (`e600ca38`, `2,812.15 mm³`)、`btn_tri` (`e1a69d1f`, `164.82 mm³`)、`btn_cir` (`a5d9de64`, `163.75 mm³`)、`btn_crs` (`849d4cf8`, `164.61 mm³`)、`btn_sqr` (`da040255`, `163.81 mm³`)、`dpad_up` (`98e61d7e`, `59.20 mm³`)、`dpad_down` (`6c6e75ba`, `59.20 mm³`)、`dpad_left` (`294f6186`, `59.20 mm³`)、`dpad_right` (`a7c56299`, `59.20 mm³`)、`btn_create` (`63491f19`, `40.05 mm³`)、`btn_options` (`4ae9c628`, `40.05 mm³`)、`btn_ps` (`2327d919`, `132.76 mm³`)、`btn_mute` (`eab917bb`, `34.19 mm³`)。23/23 全部 `single_material_solid=true` 且 `saved_file_reloaded_and_verified=true`。
- **23 件总装、光学材质、A2 零干涉/零浮空矩阵与 STEP**：
  - 总装 `ps5_v6_asm_final`（`model_id = c9994e83b15d4dc496251ec701f5f447`）：装配作业 `4d65d84f98af469bb936424a50c0b6c9`，光学材质着色作业 `81c20813d4e94bfb9bc889d065d98c02`（白壳 `satin`、黑芯/PS/Mute `piano_black`、触摸板/摇杆/肩键 `matte`、正面 10 键 `translucent`、双光条 `emissive`）。
  - 总装体积 `261,461.83 mm³` == 23 件体积之和 `261,461.83 mm³`（误差 `0.00 mm³`）；STEP 导出作业 `621d50d2a73b4b23b1eef1c6a7b19641`，文件 `1,393,054 bytes`。
  - **A2 间隙与干涉检查（作业 `68fbda3cd45d4d7482f93e641a5aa126`）**：`method = pro_fit_exact`，**精确干涉 `0` 对（`0.0 mm³`）**，24/24 配对全部 `clearance_status = "ok"`：
    - 正面 10 键（`btn_tri/cir/crs/sqr`、`dpad_up/down/left/right`、`btn_create/options`）↔ `white_shell`：`0.3000 mm`（`ok`）
    - `l1_bumper / r1_bumper` ↔ `white_shell`：`0.4000 mm`（`ok`）
    - `l2_trigger / r2_trigger` ↔ `white_shell`：`0.5000 mm`（`ok`）
    - `touchpad` ↔ `white_shell`：`1.3338 mm`（`ok`）
    - `lightbar_l / lightbar_r` ↔ `white_shell`：`0.1953 mm`（`ok`）；↔ `touchpad`：`0.3117 mm`（`ok`）
    - `stick_l / stick_r` ↔ `white_shell`：`0.8000 mm`（`ok`）
    - `btn_ps` ↔ `black_core`：`0.4000 mm`（`ok`）；`btn_mute` ↔ `black_core`：`0.3000 mm`（`ok`）
    - `black_core` ↔ `white_shell`：`0.4340 mm`（`ok`）
- **A3 五视角局部聚焦渲染（`shaded_with_reflection`，5/5 `focus_applied=true`、`view_restored=true`、`display_style_applied=true`，已逐张目视核验）**：
  1. 全机轴测：`e2f7d349f31948368ad29162c9e041f1`（`zoom=2.588`，`jobs/e2f7d349f31948368ad29162c9e041f1/output/ps5_v6_asm_final.jpg`）
  2. 正视：`cd93bd83d96d452d87393e4bcf03f93f`（`zoom=1.869`，`jobs/cd93bd83d96d452d87393e4bcf03f93f/output/ps5_v6_asm_final.jpg`）
  3. 右视：`e34a81b530104ffbbb4f81fe5df8692a`（`zoom=2.919`，`jobs/e34a81b530104ffbbb4f81fe5df8692a/output/ps5_v6_asm_final.jpg`）
  4. 动作键/十字键特写：`10a7c4390e6b4e399544bdde781b6a42`（`zoom=2.947`，`jobs/10a7c4390e6b4e399544bdde781b6a42/output/ps5_v6_asm_final.jpg`）
  5. 握把末端与肩键特写：`c4453f63d600421bb701af13b195a276`（`zoom=3.708`，`jobs/c4453f63d600421bb701af13b195a276/output/ps5_v6_asm_final.jpg`）

## 未测范围

- 未在 Creo 9 / 12.4 重复实机验证；
- 本轮未执行全量 6700+ 单测（仅运行定向单测与 `dev_check.py --skip-unit --skip-offline`、文档与台账门禁），且未合入 `main`、未改动 `version.py` 或发版；
- 独立 worktree 内因常驻回调 DLL 由主检出 `MCP_CREO_MechDog` 会话持有（本轮禁止修改常驻回调 DLL 与客户端配置），`white_shell`/`black_core` 的 Stage 1 `resident_panel` 放样在同机 Creo 10 会话完成后通过 `creo_adopt_file` 领养至独立 worktree 执行全部后续雕刻、中缝/曲率质检、A1/A2/A3、STEP 与 23 件总装。
